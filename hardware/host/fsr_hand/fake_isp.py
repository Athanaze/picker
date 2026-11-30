"""A simulated CH32X035 board for ``fsr-hand flash`` tests and ``fsr-hand --fake flash``.

:class:`FakeCh32Board` behaves like the board as the PC sees it: it runs the firmware (a CDC port
"FSR Hand Sensor", if the flash holds our firmware), it can be sent to the ROM bootloader (BOOT command,
1200-baud touch, or BOOT button + plug-in), and in the bootloader it answers the WCH ISP protocol the
way the real logs show (wchisp issues #38/#43/#68):

* it derives the XOR key from its own UID and chip id and decrypts program/verify data with it;
* a read-protected chip accepts erase and program with status 0 but changes nothing, and verify
  fails with 0xF5 (exactly what issue #68 shows);
* writing the config with RDPR = 0xA5 mass-erases the flash. The new write protection (WRPR) counts after
  any reset, the new RDPR only after a power cycle (``plug``), as RM V2.0 §20.5.4/§20.5.5 say; with
  ``rdpr_needs_por=False`` any reset loads it (the optimistic case);
* the bootloader gives up after ``isp_idle_s`` without a command and starts the firmware;
* ISP end resets the chip: back into the bootloader if BOOT is held (or ``reenter_isp_after_unprotect``
  after a protection removal), otherwise into the firmware. ``reset_after_config_write`` makes the
  bootloader reset itself (back into the bootloader, no power cycle) right after a config write.

Time is injected (``clock``), so tests run on a :class:`VirtualTime` whose ``sleep`` only advances it.
:class:`FakeEnv` bundles one or more boards into the backends :mod:`fsr_hand.flash` expects.
"""
from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import ch32isp as I
from .boards import CH32X035
from .device import DeviceInfo

MARKER = b"FSR Hand Sensor"
FACTORY_TEST_FW = b"\x6f\x00\x00\x0e" + b"this is a test\x00" * 20  # WCH test program: UART only, no USB

# Real values from wchisp issue #43 (a CH32X035F8U6 that came read-protected with WCH's test program)
PROTECTED_CONFIG = bytes.fromhex("ff0007f800ff00ffffffffff")
UNPROTECTED_CONFIG = bytes.fromhex("a55affffffffffffffffffff")
WRITE_PROTECTED_CONFIG = bytes.fromhex("a55a07f800ff00ff00000000")  # readable, but every 2 KiB block write-protected
DEFAULT_UID = bytes.fromhex("cdab703848bc85a0")  # issue #38; its checksum is valid


class VirtualTime:
    """Virtual monotonic clock; ``sleep`` advances it instantly."""

    def __init__(self, t0: float = 100.0) -> None:
        self.t = t0

    def __call__(self) -> float:
        return self.t

    def sleep(self, dt: float) -> None:
        self.t += max(0.0, dt)


class FakeCh32Board:
    def __init__(self, clock: Callable[[], float], *, chip_id: int = 0x57, uid: bytes = DEFAULT_UID,
                 btver: bytes = b"\x00\x02\x06\x00", config: bytes = UNPROTECTED_CONFIG,
                 flash: Optional[bytes] = None, state: str = "app", isp_vid: int = 0x1A86,
                 serial: str = "0123456789ABCDEF01234567", app_version: str = "1.9.0",
                 boot_jump_works: bool = True, touch_works: bool = True, isp_idle_s: float = 4.0,
                 enumerate_s: float = 0.3, reenter_isp_after_unprotect: bool = False,
                 corrupt_at: Optional[int] = None, silent: bool = False,
                 vanish_after_packets: Optional[int] = None, config_write_works: bool = True,
                 flashed_version: str = "2.0.0", reset_on_isp_end: bool = True, info_failures: int = 0,
                 rdpr_needs_por: bool = True, reset_after_config_write: bool = False,
                 name: str = "board") -> None:
        self.clock = clock
        self.chip_id = chip_id
        self.uid = bytes(uid)
        self.btver = bytes(btver)
        self.config = bytes(config)          # active (since the last reset)
        self.pending_config = bytes(config)  # what read_config returns / what counts after a reset
        size = I.CH32X03X_CHIPS[chip_id].flash_size if chip_id in I.CH32X03X_CHIPS else 64 * 1024
        self.flash = bytearray(b"\xff" * size)
        img = (b"\x6f\x00\x00\x0e" + MARKER + b"\x00 old firmware") if flash is None else flash
        self.flash[:len(img)] = img
        self.state = state                  # "app", "isp" or "off"
        self.isp_vid = isp_vid
        self.serial = serial
        self.app_version = app_version
        self.boot_jump_works = boot_jump_works
        self.touch_works = touch_works
        self.isp_idle_s = isp_idle_s
        self.enumerate_s = enumerate_s
        self.reenter_isp_after_unprotect = reenter_isp_after_unprotect
        self.corrupt_at = corrupt_at
        self.silent = silent
        self.vanish_after_packets = vanish_after_packets
        self.config_write_works = config_write_works
        self.flashed_version = flashed_version
        self.reset_on_isp_end = reset_on_isp_end
        self.info_failures = info_failures  # INFO calls that fail first (port not accessible yet)
        self.rdpr_needs_por = rdpr_needs_por
        self.reset_after_config_write = reset_after_config_write
        self.power_cycles = 0
        self.name = name
        self.boot_held = False
        self.key: Optional[bytes] = None
        self.unprotected = False
        self.last_cmd_t = clock()
        self.events: List[Tuple[float, Callable[[], None], bool]] = []  # (time, action, internal)
        self.log: List[Tuple[bytes, Optional[bytes]]] = []
        self.config_writes: List[bytes] = []
        self.boot_commands = 0
        self.touches = 0
        self.resets = 0
        self.isp_entries = 0

    # ---- time ----------------------------------------------------------------------------------------
    def at(self, t: float, fn: Callable[[], None], internal: bool = False) -> None:
        """Schedule an action: the user's (plug, press) or, with ``internal``, the chip's own (enumeration)."""
        self.events.append((t, fn, internal))
        self.events.sort(key=lambda e: e[0])

    def after(self, dt: float, fn: Callable[[], None], internal: bool = False) -> None:
        self.at(self.clock() + dt, fn, internal)

    def _later(self, dt: float, fn: Callable[[], None]) -> None:
        self.after(dt, fn, internal=True)

    def tick(self) -> None:
        now = self.clock()
        while self.events and self.events[0][0] <= now:
            fn = self.events.pop(0)[1]
            fn()
        if self.state == "isp" and now - self.last_cmd_t > self.isp_idle_s and not self.boot_held:
            self._reset(to_isp=False)

    # ---- what the PC sees ----------------------------------------------------------------------------
    @property
    def our_firmware(self) -> bool:
        return MARKER in self.flash and self.flash[:4] != b"\xff\xff\xff\xff"

    def isp_present(self) -> bool:
        self.tick()
        return self.state == "isp"

    def cdc_present(self) -> bool:
        self.tick()
        return self.state == "app" and self.our_firmware

    def device_info(self) -> DeviceInfo:
        return DeviceInfo("/dev/fake-%s" % self.name, self.serial, "FSR Hand Sensor", "picker", "1-1",
                          CH32X035.usb_ids[0][0], CH32X035.usb_ids[0][1])

    def info(self) -> Dict[str, object]:
        if self.info_failures > 0:
            self.info_failures -= 1
            raise OSError("[Errno 13] Permission denied: '/dev/fake-%s'" % self.name)
        return {"product": "FSR Hand Sensor", "board": "ch32x035f7p6", "fw_version": self.app_version,
                "usb_serial": self.serial}

    # ---- board events ----------------------------------------------------------------------------------
    def _enter_isp(self) -> None:
        self.state = "isp"
        self.key = None
        self.last_cmd_t = self.clock()
        self.isp_entries += 1

    def _reset(self, to_isp: bool) -> None:
        """A system reset: it reloads the option bytes, but a new RDPR only takes effect at power-on."""
        self.resets += 1
        self.config = (self.config[:2] + self.pending_config[2:]) if self.rdpr_needs_por else self.pending_config
        self.state = "off"
        self.key = None
        self._later(self.enumerate_s, (lambda: self._enter_isp()) if to_isp else (lambda: setattr(self, "state", "app")))

    def boot_command(self) -> None:
        """The firmware got BOOT: BOOT_MODE + software reset (if that path works on this chip)."""
        self.boot_commands += 1
        if self.state != "app":
            return
        self._reset(to_isp=self.boot_jump_works)

    def touch1200(self) -> None:
        self.touches += 1
        if self.state != "app":
            return
        self._reset(to_isp=self.touch_works)

    def unplug(self) -> None:
        self.state = "off"
        self.boot_held = False
        self.events = [e for e in self.events if not e[2]]  # the chip's pending transitions die with the power

    def plug(self, boot_held: bool = False, release_after_s: float = 1.0) -> None:
        """Plug in; with ``boot_held`` the user holds BOOT and lets go ``release_after_s`` later."""
        self.boot_held = boot_held
        self.config = self.pending_config  # power-on reset: every option byte counts now
        self.power_cycles += 1
        if boot_held:
            self._later(self.enumerate_s, self._enter_isp)
            self.after(release_after_s, lambda: setattr(self, "boot_held", False))
        else:
            self.state = "off"
            self._later(self.enumerate_s, lambda: setattr(self, "state", "app"))

    def replug_with_boot(self) -> None:
        self.unplug()
        self.plug(boot_held=True)

    # ---- the bootloader ------------------------------------------------------------------------------
    @property
    def read_protected(self) -> bool:
        return self.config[0] != I.RDPR_UNPROTECTED or self.config[8:12] != b"\xff\xff\xff\xff"

    def _key(self) -> bytes:
        s = 0
        for b in self.uid[:8]:
            s = (s + b) & 0xFF
        return bytes([s] * 7 + [(s + self.chip_id) & 0xFF])

    def transfer(self, packet: bytes, timeout_s: float) -> bytes:
        self.tick()
        if self.state != "isp":
            raise I.IspGone("device gone")
        if self.vanish_after_packets is not None and len(self.log) >= self.vanish_after_packets:
            self.state = "off"
            raise I.IspGone("device gone")
        if self.silent:
            raise I.IspTimeout("no reply")
        self.last_cmd_t = self.clock()
        reply = self._handle(bytes(packet))
        self.log.append((bytes(packet), reply))
        if reply is None:
            raise I.IspTimeout("no reply")
        return reply

    @staticmethod
    def _reply(cmd: int, payload: bytes, status: int = 0) -> bytes:
        return bytes((cmd, status)) + struct.pack("<H", len(payload)) + payload

    def _handle(self, p: bytes) -> Optional[bytes]:
        cmd = p[0]
        n = struct.unpack_from("<H", p, 1)[0]
        body = p[3:]
        if len(body) != n:
            return self._reply(cmd, b"\xfe\x00", status=0xFE)
        if cmd == I.CMD_IDENTIFY:
            return self._reply(cmd, bytes((self.chip_id, I.FAMILY_CH32X03X)))
        if cmd == I.CMD_READ_CONFIG:
            return self._reply(cmd, bytes((body[0], 0)) + self.pending_config + self.btver + self.uid)
        if cmd == I.CMD_ISP_KEY:
            self.key = self._key()  # all-zero seed assumed (the only one the host uses)
            return self._reply(cmd, bytes((sum(self.key) & 0xFF, 0)))
        if cmd == I.CMD_ERASE:
            sectors = struct.unpack_from("<I", body)[0]
            if not self.read_protected:
                end = min(len(self.flash), sectors * I.SECTOR)
                self.flash[:end] = b"\xff" * end
            return self._reply(cmd, b"\x00\x00")
        if cmd in (I.CMD_PROGRAM, I.CMD_VERIFY):
            addr = struct.unpack_from("<I", body)[0]
            data = body[5:]
            key = self.key or bytes(8)
            plain = bytes(b ^ key[i % 8] for i, b in enumerate(data))
            if cmd == I.CMD_PROGRAM:
                if not self.read_protected and data:
                    for i, b in enumerate(plain):
                        self.flash[addr + i] &= b  # NOR flash: programming only clears bits
                if not data:  # the flush after the last chunk
                    if not self.read_protected:
                        self.app_version = self.flashed_version
                    if self.corrupt_at is not None:  # ... and then a flash cell fails
                        self.flash[self.corrupt_at] ^= 0x10
                return self._reply(cmd, b"\x00\x00")
            ok = (not self.read_protected) and bytes(self.flash[addr:addr + len(plain)]) == plain
            return self._reply(cmd, b"\x00\x00" if ok else b"\xf5\x00")
        if cmd == I.CMD_WRITE_CONFIG:
            cfg = body[2:14]
            self.config_writes.append(bytes(cfg))
            if not self.config_write_works:
                return self._reply(cmd, b"\x00\x00")
            if cfg[0] == I.RDPR_UNPROTECTED and self.config[0] != I.RDPR_UNPROTECTED:
                self.flash[:] = b"\xff" * len(self.flash)  # removing read protection mass-erases
            if self.read_protected and cfg[0] == I.RDPR_UNPROTECTED and cfg[8:12] == b"\xff\xff\xff\xff":
                self.unprotected = True
            self.pending_config = bytes(cfg)
            if self.reset_after_config_write:
                self._later(0.01, lambda: self._reset(to_isp=True))
            return self._reply(cmd, b"\x00\x00")
        if cmd == I.CMD_ISP_END:
            to_isp = self.boot_held or (self.reenter_isp_after_unprotect and self.unprotected)
            if self.reset_on_isp_end:
                self._later(0.01, lambda: self._reset(to_isp=to_isp))
            return self._reply(cmd, b"\x00\x00")
        return self._reply(cmd, b"\xfe\x00", status=0xFE)


@dataclass
class _Ref:
    vid: int
    pid: int
    where: str
    board: FakeCh32Board


class _FakeTransport:
    def __init__(self, board: FakeCh32Board) -> None:
        self.board = board
        self.closed = False

    def transfer(self, packet: bytes, timeout_s: float) -> bytes:
        return self.board.transfer(packet, timeout_s)

    def close(self) -> None:
        self.closed = True


class FakeIspBackend:
    def __init__(self, boards: List[FakeCh32Board]) -> None:
        self.boards = boards
        self.finds = 0

    def find(self) -> List[_Ref]:
        self.finds += 1
        return [_Ref(b.isp_vid, I.ISP_PID, "fake %s" % b.name, b) for b in self.boards if b.isp_present()]

    def open(self, ref: _Ref) -> _FakeTransport:
        if not ref.board.isp_present():
            raise I.IspGone("device gone")
        return _FakeTransport(ref.board)


class FakeCdcBackend:
    def __init__(self, boards: List[FakeCh32Board], others: Optional[List[DeviceInfo]] = None) -> None:
        self.boards = boards
        self.others = others or []

    def _board(self, dev: DeviceInfo) -> FakeCh32Board:
        for b in self.boards:
            if b.serial == dev.serial_number:
                return b
        raise OSError("no such port %s" % dev.port)

    def find(self) -> List[DeviceInfo]:
        return [b.device_info() for b in self.boards if b.cdc_present()] + list(self.others)

    def boot(self, dev: DeviceInfo) -> None:
        self._board(dev).boot_command()

    def touch1200(self, dev: DeviceInfo) -> None:
        self._board(dev).touch1200()

    def info(self, dev: DeviceInfo) -> Dict[str, object]:
        return self._board(dev).info()


@dataclass
class FakeEnv:
    """Backends for :func:`fsr_hand.flash.flash_ch32` around simulated boards."""

    boards: List[FakeCh32Board]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    out_lines: List[str] = field(default_factory=list)
    echo: bool = False
    on_output: Optional[Callable[[str], None]] = None

    def __post_init__(self) -> None:
        self.isp = FakeIspBackend(self.boards)
        self.cdc = FakeCdcBackend(self.boards)

    def out(self, text: str) -> None:
        self.out_lines.append(text)
        if self.echo:
            print(text)
        if self.on_output is not None:
            self.on_output(text)

    @property
    def text(self) -> str:
        return "\n".join(self.out_lines)


def virtual_env(*boards_kw: dict, t0: float = 100.0, **env_kw) -> Tuple[FakeEnv, VirtualTime]:
    """A FakeEnv on virtual time with one board per keyword dict."""
    vt = VirtualTime(t0)
    boards = [FakeCh32Board(vt, name="board%d" % i, serial="%024X" % (0xABC000 + i), **kw)
              for i, kw in enumerate(boards_kw or ({},))]
    return FakeEnv(boards, clock=vt, sleep=vt.sleep, **env_kw), vt
