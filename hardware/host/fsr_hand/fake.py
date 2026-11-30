"""A simulated FSR Hand Sensor that looks like a pyserial port.

Used by the unit tests and by ``fsr-hand --fake ...`` to try the tools without
hardware. It mimics the firmware: banner on open, CSV or binary frames at the
configured rate, 32-bit counters (optionally starting just before a wrap),
the same command replies, a device clock that drifts against the host, USB
latency and optional corruption / stalls.

Time can be real (``clock=None``) or virtual (pass a :class:`VirtualClock`;
every ``read()`` then advances it by ``step_s`` instead of sleeping).

``board="rp2040"`` (default) plays firmware 1.1.0 on the RP2040 board (crystal,
40 ppm drift); ``board="ch32x035"`` plays firmware 2.0.0 on the CH32X035 board
(internal RC clock: 1.2 % drift by default, its own INFO fields and pin map).
"""
from __future__ import annotations

import math
import random
import threading
import time
from collections import deque
from typing import Callable, Deque, List, Optional, Sequence, Tuple

from . import protocol as P


class VirtualClock:
    def __init__(self, t0: float = 1000.0) -> None:
        self.t = t0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class SerialException(OSError):
    """Raised by the fake port after BOOT/REBOOT (the real device disappears)."""


def default_signal(t: float) -> Tuple[int, int, int, int]:
    """Four fingers squeezing with different periods (raw 0..65520 units)."""
    out = []
    for i in range(4):
        x = 0.5 + 0.45 * math.sin(2 * math.pi * (0.3 + 0.17 * i) * t + i)
        out.append(int(round(x * P.FULL_SCALE)))
    return tuple(out)


class SimulatedFinger:
    """Signal for ``fsr-hand --fake calibrate``: four preloaded FSRs, one of them under a known load.

    The CLI sets ``load_n`` when a mass is typed. Each FSR has conductance
    G = preload_us + sens_us_per_n * F**p (the shape of the FSR 400 curve over 0.2-10 N) plus
    Gaussian noise. Every new load is applied with a small random placement error (``placement``,
    relative), as a weight that does not sit exactly in the middle of the pad.
    """

    def __init__(self, channel: int, *, preload_us: float = 40.0, sens_us_per_n: float = 90.0, p: float = 0.95,
                 noise_us: float = 0.05, placement: float = 0.03, r_pd: float = 22_000.0, seed: int = 2) -> None:
        self.channel = channel
        self.preload_us = preload_us
        self.sens_us_per_n = sens_us_per_n
        self.p = p
        self.noise_us = noise_us
        self.placement = placement
        self.r_pd = r_pd
        self._noise = random.Random(seed)
        self._place = random.Random(seed + 1)  # separate stream: the same placement errors on every run
        self._load_n = 0.0
        self._effective_n = 0.0

    @property
    def load_n(self) -> float:
        return self._load_n

    @load_n.setter
    def load_n(self, f: float) -> None:
        self._load_n = f
        self._effective_n = f * (1.0 + self._place.gauss(0.0, self.placement)) if f > 0 else 0.0

    def conductance_us(self, f: float) -> float:
        return self.preload_us + (self.sens_us_per_n * f ** self.p if f > 0 else 0.0)

    def __call__(self, t: float) -> Tuple[int, int, int, int]:
        out = []
        for i in range(4):
            g = self.conductance_us(self._effective_n if i == self.channel else 0.0)
            g = max(0.0, g + self._noise.gauss(0.0, self.noise_us)) * 1e-6
            out.append(int(round(P.FULL_SCALE * g * self.r_pd / (1.0 + g * self.r_pd))))
        return tuple(out)


FAKE_BOARDS = {
    # banner board name, fw version, serial, default drift, INFO lines that differ between the boards
    "rp2040": dict(name="FSR-USB-RP2040", fw="1.1.0", serial="FAKE0123456789AB", drift_ppm=40.0,
                   info=("usb_id=2e8a:000a",
                         "pins=F1:GPIO26/ADC0 F2:GPIO27/ADC1 F3:GPIO28/ADC2 F4:GPIO29/ADC3 LED:GPIO25"),
                   boot="OK BOOT entering UF2 bootloader"),
    "ch32x035": dict(name="ch32x035f7p6", fw="2.0.0", serial="FAKE00112233445566778899", drift_ppm=12000.0,
                     info=("usb_id=1a86:fe0c",
                           "clock=HSI 48 MHz internal RC, no crystal, about +-1.7 % (t_us scale uncalibrated)",
                           "clock_tolerance_ppm=17000",
                           "flash_kb=48",
                           "pins=F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12"),
                     boot="OK BOOT entering USB ISP bootloader"),
}


class FakeFsrSerial:
    port = "fake://fsr_hand"

    def __init__(self, clock: Optional[VirtualClock] = None, *, board: str = "rp2040", rate_hz: int = 200,
                 oversample: int = 16, mode: str = "csv", drift_ppm: Optional[float] = None,
                 dev_t0_us: int = 0xFFFFFFFF - 2_000_000,
                 seq0: int = 0xFFFFFFFF - 300, offset_s: float = 0.0, latency_s: float = 0.0004,
                 jitter_s: float = 0.0015, step_s: float = 0.001, corrupt_prob: float = 0.0,
                 stale_bytes: bytes = b"23,4567,100,200,300,400\n", banner_newline: bool = True,
                 signal: Callable[[float], Sequence[int]] = default_signal, seed: int = 1,
                 timeout: float = 0.05) -> None:
        self.board = board
        self._b = FAKE_BOARDS[board]
        self.serial_number = self._b["serial"]
        if drift_ppm is None:
            drift_ppm = self._b["drift_ppm"]
        self._virtual = clock
        self._clock = clock if clock is not None else time.monotonic
        self.rng = random.Random(seed)
        self.rate_hz = rate_hz
        self.oversample = oversample
        self.mode = mode
        self.drift = drift_ppm * 1e-6
        self.latency_s = latency_s
        self.jitter_s = jitter_s
        self.step_s = step_s
        self.corrupt_prob = corrupt_prob
        self.signal = signal
        self.timeout = timeout
        self.banner_newline = banner_newline  # firmware >= 1.1.0 sends "\n" before the banner (CSV mode)
        self.streaming = True
        self.is_open = True
        self.dtr = True
        self.dead = False
        self.host_t0 = self._clock() + offset_s  # host time at device "boot"
        self.dev_t0_us = dev_t0_us                # device time at boot (near a wrap to test unwrapping)
        self.seq = seq0
        self.frames_made = 0
        self.stalls: List[Tuple[float, float]] = []  # (host start, duration): device sends nothing
        self._lock = threading.RLock()  # pyserial allows read and write from different threads
        self._out: Deque[Tuple[float, bytes]] = deque()  # (deliver at host time, bytes)
        self._last_deliver = 0.0
        self._rx = b""
        self._next_frame_dev_us = float(dev_t0_us)
        self.written: List[bytes] = []
        now = self._clock()
        if stale_bytes:
            # what was left in the USB endpoint buffer; may end mid-line (pass e.g. b"40212,20106")
            self._queue(stale_bytes, now)
        self._banner(now)

    # ---- device clock --------------------------------------------------------
    def dev_us(self, host_t: float) -> float:
        return self.dev_t0_us + (host_t - self.host_t0) * (1.0 + self.drift) * 1e6

    def host_of_dev(self, dev_us: float) -> float:
        return self.host_t0 + (dev_us - self.dev_t0_us) / ((1.0 + self.drift) * 1e6)

    # ---- output --------------------------------------------------------------
    def _queue(self, data: bytes, ready_host_t: float) -> None:
        lat = self.latency_s + self.rng.expovariate(1.0 / self.jitter_s) if self.jitter_s else self.latency_s
        t = max(ready_host_t + lat, self._last_deliver)  # USB keeps order
        for s0, d in self.stalls:
            if s0 <= t < s0 + d:
                t = s0 + d
        self._last_deliver = t
        if self.corrupt_prob and self.rng.random() < self.corrupt_prob:
            b = bytearray(data)
            b[self.rng.randrange(len(b))] ^= 0x10
            data = bytes(b)
        self._out.append((t, data))

    def _reply(self, text: str, now: float) -> None:
        line = "# " + text
        if self.mode == "csv":
            self._queue((line + "\n").encode(), now)
        else:
            self._queue(P.encode_text_frame(line), now)

    def _banner(self, now: float) -> None:
        if self.banner_newline and self.mode == "csv":
            self._queue(b"\n", now)
        self._reply("FSR Hand Sensor fw %s serial %s board %s (type HELP)"
                    % (self._b["fw"], self.serial_number, self._b["name"]), now)
        self._reply("seq,t_us,f1,f2,f3,f4", now)

    def _period_us(self) -> float:
        return 1e6 / self.rate_hz

    def _produce(self, until_host: float) -> None:
        dev_now = self.dev_us(until_host)
        per = self._period_us()
        while self._next_frame_dev_us + per <= dev_now:
            centre = self._next_frame_dev_us + per / 2
            end_host = self.host_of_dev(self._next_frame_dev_us + per)
            self._next_frame_dev_us += per
            vals = tuple(min(P.FULL_SCALE, max(0, int(v))) for v in self.signal(self.host_of_dev(centre)))
            seq, t_us = self.seq & 0xFFFFFFFF, int(round(centre)) & 0xFFFFFFFF
            self.seq += 1
            self.frames_made += 1
            if not (self.streaming and self.dtr):
                continue
            if self.mode == "csv":
                self._queue(P.encode_csv(seq, t_us, vals), end_host)
            else:
                self._queue(P.encode_sample_frame(seq, t_us, vals), end_host)

    # ---- commands -------------------------------------------------------------
    def _command(self, line: str, now: float) -> None:
        tok = line.strip().upper().replace("=", " ").split()
        if not tok:
            return
        c = tok[0]
        if c == "INFO":
            for kv in ("INFO begin", "product=FSR Hand Sensor", "board=%s" % self._b["name"],
                       "fw_version=%s" % self._b["fw"], "usb_serial=%s" % self.serial_number) + self._b["info"] + (
                       "mode=%s" % self.mode, "streaming=%d" % self.streaming, "rate_hz=%d" % self.rate_hz,
                       "rate_actual_hz=%.3f" % self.rate_hz, "oversample=%d" % self.oversample, "full_scale=65520",
                       "STATS frames=%d sent=%d drop_usb=0 reply_overflow=0 error=none" % (self.frames_made,
                                                                                            self.frames_made),
                       "INFO end"):
                self._reply(kv, now)
        elif c == "STATS":
            self._reply("STATS frames=%d sent=%d drop_usb=0 reply_overflow=0 error=none"
                        % (self.frames_made, self.frames_made), now)
        elif c in ("RATE", "OS"):
            try:
                v = int(tok[1])
            except (IndexError, ValueError):
                self._reply("ERR %s: not a number" % c, now)
                return
            if c == "RATE":
                if not 1 <= v <= 2000:
                    self._reply("ERR RATE: rate must be 1..2000 and oversample a power of two 1..256", now)
                    return
                self.rate_hz = v
            else:
                if v < 1 or v > 256 or v & (v - 1):
                    self._reply("ERR OS: rate must be 1..2000 and oversample a power of two 1..256", now)
                    return
                self.oversample = v
            self._next_frame_dev_us = self.dev_us(now)
            self._reply("OK %s rate_hz=%d oversample=%d rate_actual_hz=%.3f" % (c, self.rate_hz, self.oversample,
                                                                                   self.rate_hz), now)
        elif c == "MODE":
            m = tok[1] if len(tok) > 1 else ""
            if m in ("CSV", "TEXT"):
                self.mode = "csv"
                self._reply("OK MODE CSV", now)
                self._reply("seq,t_us,f1,f2,f3,f4", now)
            elif m in ("BIN", "BINARY"):
                self.mode = "bin"
                self._reply("OK MODE BIN", now)
            else:
                self._reply("ERR MODE: use CSV or BIN", now)
        elif c in ("START", "STOP"):
            self.streaming = c == "START"
            self._reply("OK " + c, now)
        elif c == "CLEAR":
            self._reply("OK CLEAR", now)
        elif c in ("BOOT", "BOOTSEL", "UF2", "REBOOT", "RESET"):
            self._reply(self._b["boot"] if c not in ("REBOOT", "RESET") else "OK REBOOT", now)
            self._die_at = now + 0.2
        else:
            self._reply("ERR unknown command '%s' (try HELP)" % c[:24], now)

    # ---- pyserial-like API ----------------------------------------------------
    _die_at: Optional[float] = None

    def _tick(self) -> float:
        now = self._clock()
        if self._die_at is not None and now >= self._die_at:
            self.dead = True
        if self.dead:
            raise SerialException("device disconnected")
        self._produce(now)
        return now

    @property
    def in_waiting(self) -> int:
        with self._lock:
            now = self._tick()
            return sum(len(d) for t, d in self._out if t <= now)

    def read(self, size: int = 1) -> bytes:
        deadline = self._clock() + (self.timeout or 0)
        while True:
            out = bytearray()
            with self._lock:
                now = self._tick()
                while self._out and self._out[0][0] <= now and len(out) < size:
                    t, d = self._out.popleft()
                    take = d[: size - len(out)]
                    out += take
                    if len(take) < len(d):
                        self._out.appendleft((t, d[len(take):]))
            if out:
                return bytes(out)
            if self._virtual is not None:
                self._virtual.advance(self.step_s)
                if self._clock() > deadline:
                    return b""
            else:
                if now >= deadline:
                    return b""
                time.sleep(min(self.step_s, max(0.0, deadline - now)))

    def write(self, data: bytes) -> int:
        with self._lock:
            return self._write_locked(data)

    def _write_locked(self, data: bytes) -> int:
        now = self._tick()
        self.written.append(bytes(data))
        self._rx += data
        while True:
            idx = min([i for i in (self._rx.find(b"\n"), self._rx.find(b"\r"), self._rx.find(b";")) if i >= 0],
                      default=-1)
            if idx < 0:
                break
            line, self._rx = self._rx[:idx], self._rx[idx + 1:]
            self._command(line.decode("ascii", "replace"), now)
        return len(data)

    def flush(self) -> None:
        pass

    def reset_input_buffer(self) -> None:
        with self._lock:
            now = self._clock()
            while self._out and self._out[0][0] <= now:
                self._out.popleft()

    def close(self) -> None:
        self.is_open = False
