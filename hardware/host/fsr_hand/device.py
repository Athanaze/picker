"""Find, open and read the FSR Hand Sensor.

Example::

    from fsr_hand import FsrHand
    with FsrHand.open() as hand:          # finds it by USB VID:PID allow-list + product string
        print(hand.board, hand.info()["fw_version"])   # board: fsr_hand.boards.RP2040 / CH32X035 / None
        hand.set_rate(500)
        for s in hand.iter_samples(duration=2.0):
            print(s.t_host, s.values)

A background thread reads the port continuously (so the device never has to
drop data because the PC was busy), parses CSV or binary, unwraps counters
and maps device time to host time. Samples go into a bounded queue
(:meth:`read`, :meth:`read_all`, :meth:`iter_samples`), :meth:`latest` gives
the newest one, and callbacks can be attached.

Both boards are supported (:mod:`fsr_hand.boards`): the RP2040 board (2e8a:000a) and the CH32X035
board (1a86:fe0c), both with the product string "FSR Hand Sensor". The board is recognised from the
USB ID, the banner and INFO; it sets how much clock drift the host-time mapping accepts (the CH32
board has no crystal, so its device time can be ~2 % off).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, Iterator, List, Optional, Tuple

from .boards import (USB_IDS, USB_PRODUCT, Board, board_for_name, board_for_usb, bootloaders_present,
                     clock_tolerance_ppm, drift_clamp_ppm)
from .protocol import StreamParser, TextLine
from .timesync import ClockSync, Sample, Timeline

USB_VID = 0x2E8A  # RP2040 board (kept for compatibility; see boards.USB_IDS for all boards)
USB_PID = 0x000A
UDEV_LINK = "/dev/fsr_hand"
BANNER_PREFIX = "# FSR Hand Sensor fw"

try:  # pyserial is only needed for real hardware
    import serial  # type: ignore
    from serial.tools import list_ports  # type: ignore

    _SERIAL_ERRORS: Tuple[type, ...] = (serial.SerialException, OSError)
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None
    _SERIAL_ERRORS = (OSError,)


class FsrError(RuntimeError):
    pass


@dataclass(frozen=True)
class DeviceInfo:
    port: str
    serial_number: Optional[str]
    product: Optional[str]
    manufacturer: Optional[str]
    location: Optional[str]
    vid: Optional[int] = None
    pid: Optional[int] = None

    @property
    def board(self) -> Optional[Board]:
        return board_for_usb(self.vid, self.pid)


def find_devices(serial_number: Optional[str] = None, vid: Optional[int] = None, pid: Optional[int] = None,
                 product: Optional[str] = USB_PRODUCT, board: Optional[Board] = None) -> List[DeviceInfo]:
    """All connected FSR Hand Sensors.

    Matched by USB VID:PID (any known board, or only ``vid``/``pid``/``board`` if given), the product
    string and, if given, the serial number.
    """
    if list_ports is None:
        raise FsrError("pyserial is not installed (see host/README.md: venv + pip install -e ., "
                           "or sudo pacman -S python-pyserial / sudo apt install python3-serial)")
    ids = board.usb_ids if board is not None else USB_IDS
    out = []
    for p in list_ports.comports():
        if (p.vid, p.pid) not in ids:
            continue
        if (vid is not None and p.vid != vid) or (pid is not None and p.pid != pid):
            continue
        if product is not None and (p.product or "") != product:
            continue
        if serial_number is not None and (p.serial_number or "").upper() != serial_number.upper():
            continue
        out.append(DeviceInfo(p.device, p.serial_number, p.product, p.manufacturer, p.location, p.vid, p.pid))
    return sorted(out, key=lambda d: d.port)


def _bootloader_hint() -> str:
    try:
        found = bootloaders_present()
    except Exception:  # pragma: no cover - sysfs oddities must never hide the real error
        found = []
    if not found:
        return ""
    b, (vid, pid) = found[0]
    if b.flash_method == "uf2":
        return (" A board is in its bootloader (%04x:%04x, %s): copy the .uf2 onto the RPI-RP2 drive, "
                "or re-plug it to run the firmware." % (vid, pid, b.bootloader_name))
    return (" A board is in its bootloader (%04x:%04x, %s): flash it with `fsr-hand flash`, or re-plug it "
            "(without holding BOOT) to run the firmware." % (vid, pid, b.bootloader_name))


def resolve_port(port: Optional[str] = None, serial_number: Optional[str] = None) -> str:
    if port:
        return port
    devs = find_devices(serial_number)
    if len(devs) == 1:
        return devs[0].port
    if len(devs) > 1:
        raise FsrError("several FSR Hand Sensors found, pass serial_number= (CLI: --serial): " +
                       ", ".join("%s (%s)" % (d.port, d.serial_number) for d in devs))
    if serial_number is None and os.path.exists(UDEV_LINK):
        return UDEV_LINK
    raise FsrError("no FSR Hand Sensor found (USB %s, product '%s'%s). Is it plugged in?%s"
                   % (" or ".join("%04x:%04x" % i for i in USB_IDS), USB_PRODUCT,
                      ", serial " + serial_number if serial_number else "", _bootloader_hint()))


def parse_kv(text: str) -> Dict[str, str]:
    """'# STATS a=1 b=2' -> {'a': '1', 'b': '2'}"""
    out = {}
    for tok in text.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def _num(v: str):
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


class FsrHand:
    """Connection to one FSR Hand Sensor. Thread-safe; use as a context manager."""

    def __init__(self, port: Optional[str] = None, serial_number: Optional[str] = None, *,
                 clock: Callable[[], float] = time.time, queue_size: int = 100_000,
                 auto_reconnect: bool = True, sync_timeout: float = 0.5,
                 clock_sync: Optional[ClockSync] = None,
                 serial_factory: Optional[Callable[[str], object]] = None) -> None:
        self._factory = serial_factory
        self._want_serial = serial_number
        self._port_arg = port
        self.port = port if serial_factory else resolve_port(port, serial_number)
        self.serial_number = serial_number
        self.clock = clock
        self.auto_reconnect = auto_reconnect
        self.sync_timeout = sync_timeout
        self.parser = StreamParser()
        self.timeline = Timeline(clock_sync or ClockSync())
        self._auto_clock = clock_sync is None  # a ClockSync passed in by the caller keeps its settings
        self.board: Optional[Board] = None      # from the USB ID, the banner or INFO
        self.board_name: Optional[str] = None   # the firmware's own name for the board
        self.clock_tolerance_ppm: Optional[float] = None  # from INFO, if the firmware states it
        self.banner: Optional[str] = None
        self.discarded_before_sync = 0
        self.queue_overflows = 0
        self.reconnects = 0
        self.last_error: Optional[BaseException] = None
        self._samples: Deque[Sample] = deque(maxlen=queue_size)
        self._latest: Optional[Sample] = None
        self._text: Deque[Tuple[int, TextLine]] = deque(maxlen=4000)
        self._text_count = 0
        self._cond = threading.Condition()
        self._cmd_lock = threading.Lock()
        self._callbacks: List[Callable[[Sample], None]] = []
        self._stop = threading.Event()
        self._ser = None
        self._restore_csv = False
        self._open_port()
        self._thread = threading.Thread(target=self._run, name="fsr_hand-reader", daemon=True)
        self._thread.start()

    # ---- lifecycle ---------------------------------------------------------------
    @classmethod
    def open(cls, port: Optional[str] = None, serial_number: Optional[str] = None, **kw) -> "FsrHand":
        return cls(port, serial_number, **kw)

    def __enter__(self) -> "FsrHand":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._restore_csv and self._ser is not None and not self._stop.is_set():
            try:  # leave the board in its default text mode for the next program (e.g. `cat`)
                self._write(b"MODE CSV\n")
            except Exception:
                pass
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)
        self._close_port()
        with self._cond:
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._stop.is_set()

    def _open_port(self) -> None:
        if self._factory is not None:
            self._ser = self._factory(self.port)
        else:
            if serial is None:
                raise FsrError("pyserial is not installed (see host/README.md: venv + pip install -e ., "
                               "or sudo pacman -S python-pyserial / sudo apt install python3-serial)")
            # baud rate is ignored by USB CDC -- but never use 1200: that reboots into the bootloader.
            # exclusive: two readers on one tty would each get a random half of the bytes.
            try:
                self._ser = serial.Serial(self.port, 115200, timeout=0.05, exclusive=True)
            except serial.SerialException as e:
                raise FsrError("cannot open %s: %s (is another program using it?)" % (self.port, e)) from e
        self._opened_at = self.clock()
        self._synced = False
        self.parser.reset()
        self.timeline.reset()
        if self._factory is None and list_ports is not None:
            for p in list_ports.comports():
                if p.device == os.path.realpath(self.port) or p.device == self.port:
                    if self.serial_number is None:
                        self.serial_number = p.serial_number
                    b = board_for_usb(p.vid, p.pid)
                    if b is not None and self.board_name is None:
                        self._set_board(b)

    def _set_board(self, board: Optional[Board], name: Optional[str] = None) -> None:
        """Remember the board and give the clock sync the drift range its clock needs."""
        if name:
            self.board_name = name
        if board is not None:
            self.board = board
        if self._auto_clock and self.board is not None:
            with self._cond:  # the reader thread feeds the same ClockSync
                cs = self.timeline.clock
                cs.configure(max_drift_ppm=max(cs.max_drift_ppm,  # never undo an auto-widening
                                               drift_clamp_ppm(self.board, self.clock_tolerance_ppm)),
                             min_bins_for_drift=self.board.min_bins_for_drift)

    def _close_port(self) -> None:
        ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass

    # ---- reader thread -------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            ser = self._ser
            if ser is None:
                if not self._try_reconnect():
                    return
                continue
            try:
                n = ser.in_waiting
                data = ser.read(n if n > 0 else 1)
                t_rx = self.clock()
            except Exception as e:  # SerialException/OSError on unplug; some pyserial versions raise others
                self.last_error = e
                self._close_port()
                with self._cond:
                    self._cond.notify_all()
                if not self.auto_reconnect:
                    self._stop.set()
                    return
                continue
            if data:
                try:
                    self._handle(data, t_rx)
                except Exception as e:  # a parser bug must not kill the reader
                    self.last_error = e
                    self.parser.reset()

    def _try_reconnect(self) -> bool:
        while not self._stop.is_set():
            time.sleep(0.5)
            if self._stop.is_set():
                break
            try:
                if self._factory is None:
                    self.port = resolve_port(self._port_arg, self.serial_number or self._want_serial)
                self._open_port()
                self.reconnects += 1
                return True
            except (FsrError,) + _SERIAL_ERRORS as e:
                self.last_error = e
        return False

    def _handle(self, data: bytes, t_rx: float) -> None:
        items = self.parser.feed(data)
        new_samples = []
        with self._cond:
            for it in items:
                if isinstance(it, TextLine):
                    k = it.text.find(BANNER_PREFIX[2:])  # tolerate anything glued in front of it
                    if k >= 0:
                        self.banner = "# " + it.text[k:]
                        self._synced = True
                        parts = self.banner.split()
                        if "serial" in parts and self.serial_number is None and parts.index("serial") + 1 < len(parts):
                            self.serial_number = parts[parts.index("serial") + 1]
                        if "board" in parts and parts.index("board") + 1 < len(parts):
                            name = parts[parts.index("board") + 1]
                            self._set_board(board_for_name(name), name)
                    self._text.append((self._text_count, it))
                    self._text_count += 1
                    continue
                if not self._synced:
                    if t_rx - self._opened_at < self.sync_timeout:
                        self.discarded_before_sync += 1  # stale bytes from before we opened the port
                        continue
                    self._synced = True  # port was already open elsewhere: no banner coming
                s = self.timeline.push(it, t_rx)
                if len(self._samples) == self._samples.maxlen:
                    self.queue_overflows += 1
                self._samples.append(s)
                self._latest = s
                new_samples.append(s)
            self._cond.notify_all()
        for s in new_samples:
            for cb in list(self._callbacks):
                try:
                    cb(s)
                except Exception as e:  # never kill the reader
                    self.last_error = e

    # ---- samples --------------------------------------------------------------------
    def add_callback(self, fn: Callable[[Sample], None]) -> None:
        """fn(sample) is called from the reader thread for every sample. Keep it fast."""
        self._callbacks.append(fn)

    def remove_callback(self, fn: Callable[[Sample], None]) -> None:
        self._callbacks.remove(fn)

    def latest(self) -> Optional[Sample]:
        return self._latest

    def read(self, timeout: Optional[float] = None) -> Optional[Sample]:
        """Oldest unread sample; waits up to timeout (None = forever). None on timeout/close."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while not self._samples:
                if self._stop.is_set():
                    return None
                rem = None if deadline is None else deadline - time.monotonic()
                if rem is not None and rem <= 0:
                    return None
                self._cond.wait(rem if rem is not None else 0.5)
            return self._samples.popleft()

    def read_all(self) -> List[Sample]:
        """All unread samples (does not wait)."""
        with self._cond:
            out = list(self._samples)
            self._samples.clear()
            return out

    def clear(self) -> None:
        self.read_all()

    def iter_samples(self, duration: Optional[float] = None, count: Optional[int] = None) -> Iterator[Sample]:
        """Yield samples as they arrive, for `duration` seconds and/or `count` samples."""
        end = None if duration is None else time.monotonic() + duration
        n = 0
        while not self._stop.is_set():
            if count is not None and n >= count:
                return
            rem = None if end is None else end - time.monotonic()
            if rem is not None and rem <= 0:
                return
            s = self.read(timeout=0.5 if rem is None else min(0.5, rem))
            if s is not None:
                n += 1
                yield s

    __iter__ = iter_samples

    # ---- commands --------------------------------------------------------------------
    def _write(self, data: bytes) -> None:
        ser = self._ser
        if ser is None:
            raise FsrError("device not connected")
        ser.write(data)

    def _transact(self, cmd: str, done: Callable[[str], bool], timeout: float) -> List[str]:
        with self._cmd_lock:
            with self._cond:
                start = self._text_count
            self._write((cmd.strip() + "\n").encode("ascii"))
            deadline = time.monotonic() + timeout
            lines: List[str] = []
            with self._cond:
                seen = start
                while True:
                    for idx, tl in list(self._text):
                        if idx < seen:
                            continue
                        seen = idx + 1
                        lines.append(tl.text)
                        if tl.text.startswith("# ERR"):
                            raise FsrError("%s -> %s" % (cmd, tl.text[2:]))
                        if done(tl.text):
                            return lines
                    rem = deadline - time.monotonic()
                    if rem <= 0 or self._stop.is_set():
                        raise FsrError("no reply to %r within %.1f s" % (cmd, timeout))
                    self._cond.wait(min(rem, 0.1))

    def command(self, cmd: str, timeout: float = 1.0) -> str:
        """Send a command line, return its '# OK ...' reply (without '# '). Raises FsrError on ERR."""
        lines = self._transact(cmd, lambda t: t.startswith("# OK"), timeout)
        return lines[-1][2:]

    def info(self, timeout: float = 1.0) -> Dict[str, object]:
        lines = self._transact("INFO", lambda t: t == "# INFO end", timeout)
        try:
            lines = lines[[i for i, t in enumerate(lines) if t == "# INFO begin"][-1] + 1:-1]
        except IndexError:
            pass
        out: Dict[str, object] = {}
        for t in lines:
            body = t[2:]
            if body.startswith("STATS "):
                out["stats"] = {k: _num(v) for k, v in parse_kv(body).items()}
            elif "=" in body:
                k, v = body.split("=", 1)
                out[k] = _num(v)
        tol = clock_tolerance_ppm(out)
        if tol is not None:
            self.clock_tolerance_ppm = tol
        name = out.get("board")
        self._set_board(board_for_name(str(name)) if name is not None else None,
                        str(name) if name is not None else None)
        return out

    def stats(self, timeout: float = 1.0) -> Dict[str, object]:
        lines = self._transact("STATS", lambda t: t.startswith("# STATS"), timeout)
        return {k: _num(v) for k, v in parse_kv(lines[-1]).items()}

    def _cfg(self, reply: str) -> Dict[str, object]:
        return {k: _num(v) for k, v in parse_kv(reply).items()}

    def set_rate(self, hz: int) -> Dict[str, object]:
        """Output rate 1..2000 Hz. Returns the effective config (oversampling may be adapted)."""
        return self._cfg(self.command("RATE %d" % int(hz)))

    def set_oversample(self, n: int) -> Dict[str, object]:
        """ADC samples averaged per channel per frame: 1, 2, 4 ... 256."""
        return self._cfg(self.command("OS %d" % int(n)))

    def set_mode(self, mode: str) -> None:
        """'csv' (human readable, default) or 'bin' (CRC-checked frames, ~20 % less USB traffic)."""
        m = mode.lower()
        if m not in ("csv", "bin"):
            raise ValueError("mode must be 'csv' or 'bin'")
        self.command("MODE " + m.upper())
        self._restore_csv = m == "bin"

    def start(self) -> None:
        self.command("START")

    def stop(self) -> None:
        self.command("STOP")

    def clear_errors(self) -> None:
        self.command("CLEAR")

    def enter_bootloader(self) -> None:
        """Reboot into the ROM bootloader and close.

        RP2040 board: the RPI-RP2 drive appears (copy a .uf2 onto it). CH32X035 board: the WCH USB ISP
        bootloader (1a86:55e0 or 4348:55e0) appears for a few seconds; ``fsr-hand flash`` does this step
        itself and flashes at once (see :mod:`fsr_hand.flash`).
        """
        self.auto_reconnect = False
        try:
            self.command("BOOT", timeout=1.0)
        except FsrError:
            pass
        self.close()

    # ---- host side counters ---------------------------------------------------------
    def host_stats(self) -> Dict[str, object]:
        cs = self.timeline.clock
        return {
            "samples": self.timeline.total,
            "dropped_frames": self.timeline.dropped,
            "device_restarts": self.timeline.restarts,
            "reconnects": self.reconnects,
            "bad_crc": self.parser.bad_crc,
            "bad_lines": self.parser.bad_lines,
            "garbage_bytes": self.parser.garbage_bytes,
            "discarded_before_sync": self.discarded_before_sync,
            "queue_overflows": self.queue_overflows,
            "clock_offset_s": cs.offset,
            "clock_drift_ppm": cs.drift_ppm,
            "clock_max_drift_ppm": cs.max_drift_ppm,
            "clock_widened": cs.widened,
            "clock_steps": cs.steps,            # host clock steps seen (NTP, suspend) since the timeline began
            "clock_stall_bins": cs.stall_bins,  # 1 s bins left out because the reader was stalled / behind
            "frame_period_us": self.timeline.frame_period_us,
            "board": self.board.key if self.board is not None else None,
        }
