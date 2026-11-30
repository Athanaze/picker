"""``fsr-hand flash``: put new firmware on a board over USB, without a programmer.

CH32X035 board (``.bin`` or ``.hex``), through the chip's ROM USB ISP bootloader (:mod:`fsr_hand.ch32isp`):

1. If the board runs the firmware (a CDC port "FSR Hand Sensor", USB 1a86:fe0c), send it ``BOOT``. If it
   does not show up as the bootloader within ~2.5 s, try the 1200-baud touch once, then ask for the button.
   With no board running, ask the user to **hold BOOT and plug the board in** (release BOOT after ~1 s).
2. Poll for the bootloader (USB 4348:55e0 or 1a86:55e0) every 50 ms. It gives up after a few seconds
   without a command, so the tool must already be waiting when it appears.
3. Identify the chip (CH32X035F7P6 = chip 0x57, family 0x23) and read its config.
4. If it is read- or write-protected (some parts arrive with a WCH test program and RDPR = 0xFF): remove
   the protection (this mass-erases it). Nothing else in the option bytes is ever written. A removed *read*
   protection only counts after a power-on reset (RM V2.0 §20.5.4), so the tool keeps the bootloader busy
   until the user unplugs the board, then waits for it to come back (BOOT held while plugging in). A removed
   write protection only needs a reset (§20.5.5): the tool resets the chip and waits for it to come back,
   by itself or after a re-plug.
5. Erase, program, verify, reset. Then wait for "FSR Hand Sensor" to come back: the board it sent BOOT to
   (same serial), or a board that was not running before. Show its INFO, and warn if its version is not
   one the image contains.

The bootloader has no USB serial number, so only one board may be in the bootloader at a time: the tool
refuses to go on when it sees two, and refuses ``--port``/``--serial`` while a bootloader is already
waiting (it cannot tell whether that is the board named).

RP2040 board (``.uf2``): send ``BOOT`` (or ask for BOOT + plug-in), wait for the RPI-RP2 drive to be mounted,
copy the file onto it. The board restarts into the new firmware by itself.
"""
from __future__ import annotations

import errno
import glob
import hashlib
import os
import re
import struct
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

from . import ch32isp as I
from .boards import CH32X035, RP2040, Board, bootloaders_present

_VERSION_RE = re.compile(rb"(?<![0-9A-Za-z.])(\d{1,3}\.\d{1,3}\.\d{1,3})(?![0-9A-Za-z.])")
UF2_MAGIC0 = 0x0A324655  # "UF2\n"
UF2_MAGIC1 = 0x9E5D5157
RP2040_FAMILY = 0xE48BFF56
CH32_FLASH_ALIAS = 0x08000000

PROMPT_HOLD_BOOT = ("Waiting for the bootloader. Now: hold the BOOT button, plug the board in, release BOOT "
                    "about 1 s later.")
PROMPT_REPLUG_BOOT = ("The board did not enter its bootloader: unplug it, then hold BOOT and plug it back in "
                      "(release BOOT about 1 s later).")
PROMPT_POWER_CYCLE = ("Protection removed (the flash is now erased). The chip drops the read protection only after a "
                      "power cycle: unplug the board now, then hold BOOT and plug it back in (release BOOT about 1 s "
                      "later).")
ISP_ALREADY = ("A WCH bootloader (USB %04x:%04x) is already waiting. It has no serial number, so this tool cannot tell "
               "whether it is the board you named (%s). Unplug that board, or wait ~5 s until its bootloader gives up, "
               "and run this again; or leave out --port/--serial to flash the board that is in the bootloader.")
MULTI_ISP = ("%d WCH bootloaders (USB 55e0) are connected. The bootloader has no serial number, so this tool "
             "cannot tell the boards apart: leave only one board in bootloader mode (unplug the others, or wait "
             "~5 s until their bootloaders time out) and run it again.")


class FlashError(RuntimeError):
    pass


# ---- firmware files ------------------------------------------------------------------------------------

@dataclass
class Firmware:
    path: str
    kind: str          # "bin" (CH32 image, from .bin or .hex) or "uf2"
    data: bytes
    sha256: str
    notes: List[str] = field(default_factory=list)

    @property
    def looks_like_ours(self) -> bool:
        return b"FSR Hand Sensor" in self.data or "FSR Hand Sensor".encode("utf-16-le") in self.data

    @property
    def versions(self) -> List[str]:
        """Version-like strings (``2.0.0``) in the image: the firmware's own version is one of them."""
        data = self.data
        if self.kind == "uf2":  # the payloads only (256 bytes of each 512-byte block)
            data = b"".join(data[o + 32:o + 32 + min(476, struct.unpack_from("<I", data, o + 16)[0])]
                            for o in range(0, len(data) - 511, 512))
        return sorted({m.decode() for m in _VERSION_RE.findall(data)})


def parse_intel_hex(text: str) -> bytes:
    """Intel HEX -> flat image starting at flash offset 0 (0x08000000 is the same flash on the CH32)."""
    mem: Dict[int, int] = {}
    base = 0
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise FlashError("line %d of the HEX file does not start with ':'" % n)
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError:
            raise FlashError("line %d of the HEX file is not hex" % n) from None
        if len(rec) < 5 or len(rec) != rec[0] + 5 or sum(rec) & 0xFF:
            raise FlashError("line %d of the HEX file is damaged (length or checksum)" % n)
        addr, rtype, data = (rec[1] << 8) | rec[2], rec[3], rec[4:-1]
        if rtype == 0x00:
            for i, b in enumerate(data):
                mem[base + addr + i] = b
        elif rtype == 0x01:
            break
        elif rtype == 0x02:
            base = ((data[0] << 8) | data[1]) << 4
        elif rtype == 0x04:
            base = ((data[0] << 8) | data[1]) << 16
        elif rtype in (0x03, 0x05):
            continue
        else:
            raise FlashError("line %d of the HEX file has unknown record type %02x" % (n, rtype))
    if not mem:
        raise FlashError("the HEX file holds no data")
    lo = min(mem)
    if lo >= CH32_FLASH_ALIAS:
        mem = {a - CH32_FLASH_ALIAS: b for a, b in mem.items()}
        lo -= CH32_FLASH_ALIAS
    if lo != 0:
        raise FlashError("the HEX file starts at 0x%08x, not at the start of flash (0 or 0x08000000)" % lo)
    out = bytearray(b"\xff" * (max(mem) + 1))
    for a, b in mem.items():
        out[a] = b
    return bytes(out)


def check_uf2(data: bytes) -> None:
    if len(data) < 512 or len(data) % 512:
        raise FlashError("not a UF2 file (size is not a multiple of 512 bytes)")
    for off in range(0, len(data), 512):
        m0, m1, flags, _addr, _size, _blk, _nblk, fam = struct.unpack_from("<8I", data, off)
        end = struct.unpack_from("<I", data, off + 508)[0]
        if m0 != UF2_MAGIC0 or m1 != UF2_MAGIC1 or end != 0x0AB16F30:
            raise FlashError("not a UF2 file (bad magic in block %d)" % (off // 512))
        if flags & 0x2000 and fam != RP2040_FAMILY:
            raise FlashError("this UF2 is for another chip (family 0x%08x), not the RP2040" % fam)


def sha256_sidecar_note(path: str, digest: str) -> Optional[str]:
    """Compare with a ``*.sha256`` list next to the file (as the firmware folders ship them)."""
    name = os.path.basename(path)
    for side in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(path)), "*.sha256"))):
        try:
            with open(side) as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for ln in lines:
            parts = ln.split()
            if len(parts) == 2 and parts[1].lstrip("*") == name:
                if parts[0].lower() == digest:
                    return "sha256 matches %s" % os.path.basename(side)
                return ("WARNING: sha256 does NOT match %s (a rebuilt or damaged file?)" % os.path.basename(side))
    return None


def load_firmware(path: str) -> Firmware:
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise FlashError("cannot read %s: %s" % (path, e.strerror or e)) from None
    if not raw:
        raise FlashError("%s is empty" % path)
    digest = hashlib.sha256(raw).hexdigest()
    if raw[:4] == b"\x7fELF":
        raise FlashError("%s is an ELF file: flash the .bin (or .hex) next to it" % path)
    if raw[:4] == b"UF2\n" or path.lower().endswith(".uf2"):
        check_uf2(raw)
        fw = Firmware(path, "uf2", raw, digest)
    elif path.lower().endswith((".hex", ".ihex", ".ihx")) or raw[:1] == b":":
        try:
            fw = Firmware(path, "bin", parse_intel_hex(raw.decode("ascii")), digest)
        except UnicodeDecodeError:
            raise FlashError("%s is not a text HEX file" % path) from None
    else:
        fw = Firmware(path, "bin", raw, digest)
    if fw.kind == "bin":
        if fw.data[:4] in (b"\xff\xff\xff\xff", b"\x00\x00\x00\x00"):
            raise FlashError("%s does not start with code (first word %s): not a CH32 firmware image"
                             % (path, fw.data[:4].hex()))
        if not fw.looks_like_ours:
            fw.notes.append("note: %s does not contain 'FSR Hand Sensor': it is not this project's firmware "
                            "(flashing it anyway)" % os.path.basename(path))
    note = sha256_sidecar_note(path, digest)
    if note:
        fw.notes.append(note)
    return fw


# ---- real backends ---------------------------------------------------------------------------------------

class IspAccessError(I.IspError):
    pass


@dataclass
class IspRef:
    vid: int
    pid: int
    where: str
    handle: object


class PyUsbTransport:
    def __init__(self, usb, dev) -> None:
        self.usb = usb
        self.dev = dev
        try:
            try:
                if dev.is_kernel_driver_active(0):
                    dev.detach_kernel_driver(0)
            except (NotImplementedError, usb.core.USBError):
                pass
            try:
                dev.set_configuration()
            except usb.core.USBError as e:
                if e.errno in (errno.EACCES, errno.EPERM, errno.ENODEV):
                    raise
                # EBUSY: already configured, fine
            usb.util.claim_interface(dev, 0)
        except usb.core.USBError as e:
            raise self._map(e, "open") from None
        try:  # drop a reply left over from an earlier, interrupted session
            dev.read(I.EP_IN, I.PACKET, 5)
        except usb.core.USBError:
            pass

    def _map(self, e: Exception, what: str) -> I.IspError:
        no = getattr(e, "errno", None)
        timeout_cls = getattr(self.usb.core, "USBTimeoutError", ())
        if (timeout_cls and isinstance(e, timeout_cls)) or no == errno.ETIMEDOUT:
            return I.IspTimeout("the bootloader did not answer (%s)" % what)
        if no in (errno.EACCES, errno.EPERM):
            return IspAccessError("permission denied on the bootloader's USB device")
        if no in (errno.ENODEV, errno.ENOENT, errno.EIO, errno.EPIPE) or "No such device" in str(e):
            return I.IspGone("the bootloader's USB device disappeared (%s)" % what)
        return I.IspError("USB error during %s: %s" % (what, e))

    def transfer(self, packet: bytes, timeout_s: float) -> bytes:
        ms = max(1, int(timeout_s * 1000))
        try:
            self.dev.write(I.EP_OUT, packet, ms)
            return bytes(self.dev.read(I.EP_IN, I.PACKET, ms))
        except self.usb.core.USBError as e:
            raise self._map(e, "command 0x%02x" % packet[0]) from None

    def close(self) -> None:
        try:
            self.usb.util.release_interface(self.dev, 0)
        except Exception:
            pass
        try:
            self.usb.util.dispose_resources(self.dev)
        except Exception:
            pass


class PyUsbIspBackend:
    """Finds and opens WCH ISP bootloaders with pyusb (libusb-1.0)."""

    def __init__(self) -> None:
        try:
            import usb.core  # noqa: F401
            import usb.util  # noqa: F401
        except ImportError:
            raise FlashError("flashing the CH32X035 board needs pyusb: pip install -e 'hardware/host[flash]' in your "
                             "venv (Arch/Manjaro system Python: sudo pacman -S python-pyusb; Debian/Ubuntu: "
                             "sudo apt install python3-usb)") from None
        import usb
        self.usb = usb

    def find(self) -> List[IspRef]:
        usb = self.usb
        try:
            devs = list(usb.core.find(find_all=True, custom_match=lambda d: d.idVendor in I.ISP_VIDS
                                      and d.idProduct == I.ISP_PID))
        except usb.core.NoBackendError:
            raise FlashError("libusb-1.0 was not found (Arch/Manjaro: sudo pacman -S libusb; Debian/Ubuntu: "
                             "sudo apt install libusb-1.0-0)") from None
        return [IspRef(d.idVendor, d.idProduct, "bus %s address %s" % (d.bus, d.address), d) for d in devs]

    def open(self, ref: IspRef) -> PyUsbTransport:
        return PyUsbTransport(self.usb, ref.handle)


class SerialCdc:
    """The running firmware's CDC port, through :class:`fsr_hand.FsrHand` / pyserial."""

    def find(self):
        from .device import find_devices
        return find_devices()

    def boot(self, dev) -> None:
        from .device import FsrHand
        FsrHand(port=dev.port, auto_reconnect=False).enter_bootloader()

    def touch1200(self, dev) -> None:
        import serial  # type: ignore
        s = serial.Serial()
        s.port = dev.port
        s.baudrate = 1200
        s.open()
        s.close()

    def info(self, dev) -> Dict[str, object]:
        from .device import FsrHand
        with FsrHand(port=dev.port, auto_reconnect=False) as h:
            return h.info(timeout=2.0)


def find_uf2_drives(roots: Sequence[str] = ("/run/media", "/media", "/mnt")) -> List[str]:
    """Mounted RPI-RP2 drives (folders with INFO_UF2.TXT naming the RP2 bootloader)."""
    out = []
    for root in roots:
        for d in sorted(glob.glob(os.path.join(root, "RPI-RP2*")) + glob.glob(os.path.join(root, "*", "RPI-RP2*"))):
            info = os.path.join(d, "INFO_UF2.TXT")
            try:
                with open(info, errors="replace") as f:
                    if "RPI-RP2" in f.read(4096):
                        out.append(d)
            except OSError:
                continue
    return out


def copy_uf2(data: bytes, drive: str, name: str) -> str:
    dst = os.path.join(drive, os.path.basename(name))
    with open(dst, "wb") as f:
        f.write(data)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass  # the RP2040 may already be rebooting: the data has been written
    return dst


@dataclass
class Env:
    """Everything the flash flow touches; tests swap in fakes (:mod:`fsr_hand.fake_isp`)."""

    isp: object = None                      # .find() -> refs, .open(ref) -> transport
    cdc: object = None                      # .find(), .boot(dev), .touch1200(dev), .info(dev)
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    out: Callable[[str], None] = print
    uf2_drives: Callable[[], List[str]] = find_uf2_drives
    copy_uf2: Callable[[bytes, str, str], str] = copy_uf2
    bootloaders: Callable[[], list] = bootloaders_present

    @classmethod
    def real(cls, need_isp: bool) -> "Env":
        return cls(isp=PyUsbIspBackend() if need_isp else None, cdc=SerialCdc(),
                   out=lambda s: print(s, flush=True))


# ---- CH32X035 ---------------------------------------------------------------------------------------------

@dataclass
class FlashReport:
    chip: str = ""
    bootloader: str = ""
    uid: str = ""
    unprotected: bool = False
    nbytes: int = 0
    info: Optional[Dict[str, object]] = None


def _select(devs, port: Optional[str], serial: Optional[str]):
    out = []
    for d in devs:
        if port and d.port != port and os.path.realpath(port) != d.port:
            continue
        if serial and (d.serial_number or "").upper() != serial.upper():
            continue
        out.append(d)
    return out


def _bar(out: Callable[[str], None]):
    last: Dict[str, int] = {}

    def progress(phase: str, done: int, total: int) -> None:
        pct = 100 * done // max(1, total)
        if last.get(phase) != pct // 25:  # a line at 0, 25, 50, 75 and 100 %
            last[phase] = pct // 25
            out("  %-6s %3d %%  (%d / %d bytes)" % (phase, pct, done, total))
    return progress


def _wait_isp(env: Env, deadline: float, poll_s: float, booted=None, prompt_after: Optional[float] = None,
              prompt: str = PROMPT_HOLD_BOOT, wait_s: float = 0.0):
    """Poll for exactly one bootloader. ``booted``: the CDC board we sent BOOT to (for the fallbacks)."""
    t0 = env.clock()
    touched = False
    prompted = prompt_after is None and booted is None
    while True:
        devs = env.isp.find()
        if len(devs) > 1:
            raise FlashError(MULTI_ISP % len(devs))
        if len(devs) == 1:
            return devs[0]
        now = env.clock()
        if booted is not None and not touched and now - t0 > 2.5:
            touched = True
            again = _select(env.cdc.find(), None, booted.serial_number)
            if again:
                env.out("The board did not enter its bootloader after BOOT; trying the 1200-baud touch.")
                try:
                    env.cdc.touch1200(again[0])
                except Exception as e:  # pragma: no cover - port vanished meanwhile
                    env.out("  (1200-baud touch failed: %s)" % e)
            t0 = now
        elif not prompted and (booted is None or touched) and now - t0 > (prompt_after or 2.5):
            prompted = True
            env.out(PROMPT_REPLUG_BOOT if booted is not None else prompt)
        if now >= deadline:
            raise FlashError("no WCH bootloader (USB 4348:55e0 / 1a86:55e0) appeared within %.0f s. Hold BOOT while "
                             "plugging the board in, and start this command first (the bootloader only waits a few "
                             "seconds). If `lsusb` shows 55e0 but this tool does not, install the udev rule "
                             "(hardware/host/70-fsr-hand.rules)." % wait_s)
        env.sleep(poll_s)


def _wait_gone(env: Env, max_s: float, poll_s: float) -> bool:
    """After ISP end: wait until the bootloader has left the bus (it resets right after the command)."""
    t_end = env.clock() + max_s
    env.sleep(poll_s)
    while env.isp.find():
        if env.clock() >= t_end:
            return False
        env.sleep(poll_s)
    return True


def _open(env: Env, ref, deadline_s: float = 1.5):
    """Open the bootloader; right after enumeration udev may not have applied the permissions yet."""
    t_end = env.clock() + deadline_s
    while True:
        try:
            return env.isp.open(ref)
        except IspAccessError:
            if env.clock() >= t_end:
                raise FlashError("permission denied on the bootloader's USB device (%04x:%04x). Install the udev rule "
                                 "once: sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm "
                                 "control --reload-rules, then re-plug (or run this command with sudo)."
                                 % (ref.vid, ref.pid)) from None
            env.sleep(0.05)


def _wait_unplug(env: Env, session, max_s: float, poll_s: float, keepalive_s: float = 1.0) -> bool:
    """Wait until the bootloader leaves USB because the user unplugged the board.

    The bootloader starts the firmware by itself after a few idle seconds, which is a reset but not a power
    cycle. Sending it a harmless command every ``keepalive_s`` keeps it in place, so that its disappearance
    really means the cable was pulled.
    """
    t_end = env.clock() + max_s
    next_ping = env.clock() + keepalive_s
    while True:
        env.sleep(poll_s)
        if not env.isp.find():
            return True
        now = env.clock()
        if now >= t_end:
            return False
        if now >= next_ping:
            next_ping = now + keepalive_s
            try:  # identify: harmless; short timeout, no retry, so the polling goes on
                session.t.transfer(I.pkt_identify(), 0.5)
            except I.IspError:
                pass  # gone (find() will tell) or busy: just keep polling


def flash_ch32(fw: Firmware, env: Env, *, port: Optional[str] = None, serial: Optional[str] = None,
               wait_s: float = 60.0, poll_s: float = 0.05, allow_variant: bool = False,
               cdc_wait_s: float = 10.0) -> FlashReport:
    image = fw.data
    rep = FlashReport(nbytes=len(image))
    for n in fw.notes:
        env.out(n)
    deadline = env.clock() + wait_s
    isp = env.isp.find()
    if len(isp) > 1:
        raise FlashError(MULTI_ISP % len(isp))
    if isp and (port or serial):
        raise FlashError(ISP_ALREADY % (isp[0].vid, isp[0].pid, "port %s" % port if port else "serial %s" % serial))
    try:
        cdc_devs = env.cdc.find()
    except Exception:
        if not isp:
            raise
        cdc_devs = []  # only needed to recognise the flashed board afterwards
    booted = None
    if not isp:
        boards = _select(cdc_devs, port, serial)
        ch32 = [d for d in boards if d.board is CH32X035]
        if (port or serial) and not ch32:
            what = "port %s" % port if port else "serial %s" % serial
            if boards:
                raise FlashError("the board at %s is the %s, not the CH32X035 board: flash it with its .uf2"
                                 % (what, boards[0].board.title if boards[0].board else "?"))
            raise FlashError("no running CH32X035 board at %s (to flash a board that is not running: leave out "
                             "--port/--serial, hold BOOT and plug it in)" % what)
        if len(ch32) > 1:
            raise FlashError("%d CH32X035 boards are running: pick one with --serial (%s). Only one board can be in "
                             "the bootloader at a time." % (len(ch32), ", ".join(d.serial_number or "?" for d in ch32)))
        if ch32:
            booted = ch32[0]
            env.out("Asking the board on %s (serial %s) to start its USB bootloader ..."
                    % (booted.port, booted.serial_number))
            try:
                env.cdc.boot(booted)
            except Exception as e:
                raise FlashError("cannot send BOOT to %s: %s. If another program has the port open, stop it; or hold "
                                 "BOOT and re-plug the board while this command waits." % (booted.port, e)) from None
        else:
            env.out(PROMPT_HOLD_BOOT)
    # which board must come back afterwards: the one we sent BOOT to, else one that was not running before
    expect = booted.serial_number if booted is not None else None
    others = {d.serial_number for d in cdc_devs if d.board is CH32X035 and d.serial_number} - {expect}
    ref = isp[0] if isp else _wait_isp(env, deadline, poll_s, booted=booted, wait_s=wait_s)
    for attempt in (1, 2):
        env.out("Bootloader found (USB %04x:%04x, %s)." % (ref.vid, ref.pid, ref.where))
        tr = _open(env, ref)
        phase = "identify"
        try:
            s = I.IspSession(tr)
            s.identify()
            chip = s.check_chip(allow_variant)
            phase = "read config"
            cfg = s.read_config()
            rep.chip, rep.bootloader, rep.uid = chip.name, cfg.bootloader_version, cfg.uid.hex()
            env.out("Chip %s, UID %s, %s." % (chip.name, cfg.uid.hex(), cfg.describe()))
            if len(image) > chip.flash_size:
                raise FlashError("the firmware is %d bytes, the %s holds %d" % (len(image), chip.name, chip.flash_size))
            if cfg.read_protected or cfg.write_protected:
                if attempt == 2:
                    raise FlashError("the chip is still protected after removing the protection (%s). Try `wchisp "
                                     "config reset`, or a WCH-LinkE (`wlink unprotect`)." % cfg.describe())
                env.out("The chip is %s: removing the protection. This erases its whole flash (for example WCH's "
                        "factory test program); the other option bytes stay as they are."
                        % ("read-protected" if cfg.read_protected else "write-protected"))
                phase = "remove protection"
                s.remove_protection()
                rep.unprotected = True
                long_wait = max(wait_s, 30.0)
                if cfg.read_protected:
                    # RM V2.0 20.5.4: the new RDPR is loaded by a power-on reset only. A reset from the bootloader
                    # (ISP end, or its idle timeout) would leave the chip protected: programming would silently do
                    # nothing and verify would fail. So: keep the bootloader busy until the user pulls the cable.
                    env.out(PROMPT_POWER_CYCLE)
                    if not _wait_unplug(env, s, long_wait, poll_s):
                        raise FlashError("the board was not unplugged: the protection change needs a power cycle. Run "
                                         "`fsr-hand flash` again after re-plugging it with BOOT held.")
                    tr.close()
                    ref = _wait_isp(env, env.clock() + long_wait, poll_s, wait_s=long_wait)
                    continue
                s.end(1)  # write protection only: a system reset reloads WRPR (RM V2.0 20.5.5)
                tr.close()
                env.out("Protection removed; the chip restarts.")
                if not _wait_gone(env, 2.0, poll_s):  # never grab the old bootloader before it has reset
                    env.out("It did not restart by itself: unplug the board, then hold BOOT and plug it in again "
                            "(release BOOT after ~1 s).")
                    if not _wait_gone(env, long_wait, poll_s):
                        raise FlashError("the board was not unplugged: the protection change needs a restart. Run "
                                         "`fsr-hand flash` again after re-plugging it with BOOT held.")
                ref = _wait_isp(env, env.clock() + long_wait, poll_s, prompt_after=5.0, wait_s=long_wait,
                                prompt="It did not come back in the bootloader by itself: hold BOOT and re-plug the "
                                       "board now (release BOOT after ~1 s).")
                continue
            phase = "erase"
            sectors = s.erase(len(image))
            env.out("Erased %d KiB. Writing %d bytes ..." % (sectors, len(image)))
            phase = "write"
            s.set_key()
            s.program(image, _bar(env.out))
            phase = "verify"
            s.set_key()
            s.verify(image, _bar(env.out))
            if s.write_statuses:
                env.out("note: %d write packet(s) returned a non-zero status, but the flash verified."
                        % len(s.write_statuses))
            env.out("Verified. Starting the firmware.")
            s.end(1)
        except I.VerifyError as e:
            if rep.unprotected:
                raise FlashError("%s. The protection was removed in this run, and the chip still ignores writes: it "
                                 "needs a power cycle. Unplug the board, hold BOOT, plug it back in (release BOOT after "
                                 "~1 s), and run `fsr-hand flash` again." % e) from None
            raise FlashError("%s. Nothing is wrong with the file; run `fsr-hand flash` again. If it keeps failing, "
                             "the chip may still be protected." % e) from None
        except I.IspGone:
            raise FlashError("lost the bootloader during %s (it gives up after a few seconds without a command, or "
                             "the cable moved). Run `fsr-hand flash` again; if the board does not show up, hold BOOT and "
                             "re-plug it while the command waits." % phase) from None
        except I.IspError as e:
            raise FlashError("%s: %s" % (phase, e)) from None
        finally:
            tr.close()
        break
    if fw.looks_like_ours:
        rep.info = _wait_cdc(env, CH32X035, cdc_wait_s, poll_s, expect=expect, others=others, versions=fw.versions)
    return rep


def _wait_cdc(env: Env, board: Board, wait_s: float, poll_s: float, expect: Optional[str] = None,
              others: Optional[set] = None, versions: Sequence[str] = ()) -> Optional[Dict[str, object]]:
    """Wait for the flashed board's CDC port and show its INFO.

    ``expect``: its serial number, if known (the board we sent BOOT to). Otherwise any board of that type
    whose serial is not in ``others`` (the boards that were running, untouched, before we started).
    """
    t_end = env.clock() + wait_s
    others = others or set()
    while env.clock() < t_end:
        devs = [d for d in env.cdc.find() if d.board is board]
        if expect:
            devs = [d for d in devs if (d.serial_number or "").upper() == expect.upper()]
        else:
            devs = [d for d in devs if not d.serial_number or d.serial_number not in others]
        if len(devs) == 1:
            try:
                info = env.cdc.info(devs[0])
            except Exception as e:  # e.g. udev has not set the permissions yet: retry for a while
                if env.clock() + 0.5 < t_end:
                    env.sleep(0.5)
                    continue
                env.out("The board is back on %s, but INFO failed: %s" % (devs[0].port, e))
                return None
            env.out("The board is back: %s, %s fw %s, serial %s." % (devs[0].port, info.get("board", "?"),
                                                                     info.get("fw_version", "?"),
                                                                     info.get("usb_serial", devs[0].serial_number)))
            got = str(info.get("fw_version", ""))
            if versions and got not in versions:
                env.out("WARNING: the board reports firmware %s, but the file you flashed contains version %s. Is "
                        "this the board you flashed? Re-plug it and check with `fsr-hand info`."
                        % (got or "?", " / ".join(versions)))
            return info
        env.sleep(max(poll_s, 0.2))
    try:
        in_isp = bool(env.isp is not None and env.isp.find())
    except Exception:
        in_isp = False
    if in_isp:
        env.out("Flashed and verified, but the board restarted into the bootloader again (BOOT still held?). "
                "Release BOOT and re-plug it; the new firmware is in place.")
    else:
        env.out("Flashed and verified, but no FSR Hand Sensor came back within %.0f s: re-plug the board "
                "(and check `dmesg`)." % wait_s)
    return None


# ---- RP2040 ---------------------------------------------------------------------------------------------

def flash_uf2(fw: Firmware, env: Env, *, port: Optional[str] = None, serial: Optional[str] = None,
              drive: Optional[str] = None, wait_s: float = 60.0, poll_s: float = 0.2,
              cdc_wait_s: float = 15.0) -> FlashReport:
    for n in fw.notes:
        env.out(n)
    rep = FlashReport(chip="RP2040", nbytes=len(fw.data))
    drives = [drive] if drive else env.uf2_drives()
    if drive and not os.path.isdir(drive):
        drives = []
    if drives and not drive and (port or serial):
        raise FlashError("an RPI-RP2 drive is already mounted (%s); this tool cannot tell whether it is the board you "
                         "named (%s). Pass --drive to flash it, or unplug that board and run this again."
                         % (", ".join(drives), "port %s" % port if port else "serial %s" % serial))
    try:
        cdc_devs = env.cdc.find()
    except Exception:
        if not drives:
            raise
        cdc_devs = []
    expect = None
    if not drives:
        boards = _select(cdc_devs, port, serial)
        rp = [d for d in boards if d.board is RP2040]
        if (port or serial) and not rp:
            raise FlashError("no running RP2040 board at %s" % (port or serial))
        if len(rp) > 1:
            raise FlashError("%d RP2040 boards are running: pick one with --serial" % len(rp))
        if rp:
            env.out("Asking the board on %s (serial %s) to reboot into the UF2 bootloader ..."
                    % (rp[0].port, rp[0].serial_number))
            env.cdc.boot(rp[0])
            expect = rp[0].serial_number
        else:
            env.out("Waiting for the RPI-RP2 drive: hold BOOT and plug the board in (or hold BOOT and press RESET).")
        t_end = env.clock() + wait_s
        hinted = False
        t0 = env.clock()
        while True:
            drives = [drive] if drive and os.path.isdir(drive) else ([] if drive else env.uf2_drives())
            if drives:
                break
            if not hinted and env.clock() - t0 > 5.0 and any(b is RP2040 for b, _ in env.bootloaders()):
                hinted = True
                env.out("The RP2040 bootloader is on USB but its drive is not mounted (headless PC?). Mount it, e.g. "
                        "`lsblk` then `sudo mount /dev/sdX1 /mnt`, and run again with --drive /mnt, or copy the .uf2 "
                        "yourself.")
            if env.clock() >= t_end:
                raise FlashError("no RPI-RP2 drive appeared within %.0f s" % wait_s)
            env.sleep(poll_s)
    if len(drives) > 1:
        raise FlashError("several RPI-RP2 drives are mounted (%s): pass --drive" % ", ".join(drives))
    dst = env.copy_uf2(fw.data, drives[0], os.path.basename(fw.path))
    env.out("Copied to %s; the board restarts into the new firmware." % dst)
    others = {d.serial_number for d in cdc_devs if d.board is RP2040 and d.serial_number} - {expect}
    rep.info = _wait_cdc(env, RP2040, cdc_wait_s, poll_s, expect=expect, others=others, versions=fw.versions)
    return rep


def default_firmware(env: Env) -> Optional[Board]:
    """Which board's prebuilt firmware ``fsr-hand flash`` (no file) should use, or None if unclear."""
    try:
        boards = {d.board for d in env.cdc.find() if d.board is not None}
    except Exception:
        boards = set()
    try:
        boards |= {b for b, _ in env.bootloaders()}
    except Exception:
        pass
    if len(boards) == 1:
        return boards.pop()
    if not boards:
        return CH32X035  # nothing connected: the first flash of a new board (BOOT + plug in)
    return None


__all__ = ["Env", "FlashError", "FlashReport", "Firmware", "flash_ch32", "flash_uf2", "load_firmware",
           "parse_intel_hex", "find_uf2_drives", "default_firmware"]
