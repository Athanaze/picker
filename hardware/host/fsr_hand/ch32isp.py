"""Client for the WCH ROM USB ISP bootloader of the CH32X035 (USB 4348:55e0 or 1a86:55e0).

Used by ``fsr-hand flash`` (:mod:`fsr_hand.flash`). This module only speaks the protocol over a
*transport* (anything with ``transfer(packet, timeout_s) -> reply`` and ``close()``): the pyusb
transport is in :mod:`fsr_hand.flash`, a device emulator for tests in :mod:`fsr_hand.fake_isp`.

Where the protocol knowledge comes from (this file is an independent implementation; no code was
copied from either tool):

* wagiminator, MCU-Flash-Tools ``chprog.py`` v2.7 (MIT licence),
  https://github.com/wagiminator/MCU-Flash-Tools
* ch32-rs/wchisp (GPL-2.0), https://github.com/ch32-rs/wchisp, read only for protocol facts
  (packet layouts, the X03x config register map, the trailing empty write).
* Real USB sessions logged in wchisp issues #38, #43 and #68 (CH32X035 G8U6/F8U6, bootloader 2.40
  and 2.60). ``tests/test_ch32isp.py`` replays them byte for byte.

Protocol summary
----------------
Bulk OUT endpoint 0x02, bulk IN 0x82, 64-byte packets, one reply per command.

Request: ``cmd, len_lo, len_hi, payload``. Reply: ``cmd, status, len_lo, len_hi, payload``
(status 0x00 = accepted; wchisp also treats 0x82 as accepted).

======  ==============  ==========================================  ===============================
cmd     name            request payload                              reply payload
======  ==============  ==========================================  ===============================
0xA1    identify        0x00 0x00 "MCU ISP & WCH.CN"                 chip_id, family (0x57 0x23 = F7P6)
0xA7    read config     mask (0x1f = all), 0x00                      mask(2) cfg(12) btver(4) uid(8)
0xA3    set key         30 seed bytes (all zero here)                 key checksum, 0x00
0xA4    erase code      sectors (u32 LE, 1 KiB each, minimum 8)       0x00 0x00
0xA5    program         addr (u32 LE), pad byte, data (<= 56, XOR)    status, 0x00
0xA6    verify          same as program                               0x00 0x00 = match (0xF5 = not)
0xA8    write config    mask 0x07, 0x00, cfg(12)                      status
0xA2    ISP end         reason (1 = reset)                            (may not answer: it resets)
======  ==============  ==========================================  ===============================

* ``cfg`` = RDPR nRDPR USER nUSER | DATA0 nDATA0 DATA1 nDATA1 | WRPR0..3. RDPR = 0xA5 means not
  read-protected; WRPR = FF FF FF FF means no sector is write-protected.
* XOR key, for an all-zero seed: ``s = sum(uid[0:8]) & 0xFF``; key = ``[s] * 7 + [(s + chip_id) & 0xFF]``.
  The ``set key`` reply carries ``sum(key) & 0xFF``, which checks that both sides agree.
* Program/verify data is XORed with ``key[i % 8]``; chunks of 56 bytes keep that aligned.
  After the last chunk, an empty program packet at the end address flushes the last page.
* A read-protected chip accepts erase and program with status 0 but programs nothing; verify then
  fails (0xF5). Removing the protection (write config with RDPR = 0xA5) mass-erases the flash and
  takes effect after a reset.

Option bytes: this client writes the config **only** to remove read/write protection, and then
changes only RDPR/nRDPR (to A5 5A) and WRPR (to FF FF FF FF). USER (watchdog, reset pin) and DATA
are written back exactly as read.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

ISP_VIDS = (0x4348, 0x1A86)
ISP_PID = 0x55E0
EP_OUT = 0x02
EP_IN = 0x82
PACKET = 64

CMD_IDENTIFY = 0xA1
CMD_ISP_END = 0xA2
CMD_ISP_KEY = 0xA3
CMD_ERASE = 0xA4
CMD_PROGRAM = 0xA5
CMD_VERIFY = 0xA6
CMD_READ_CONFIG = 0xA7
CMD_WRITE_CONFIG = 0xA8

CFG_MASK_RDPR_USER_DATA_WPR = 0x07
CFG_MASK_ALL = 0x1F
IDENTIFY_MAGIC = b"MCU ISP & WCH.CN"

CHUNK = 56          # data bytes per program/verify packet (7 x the 8-byte key)
SECTOR = 1024       # erase unit
MIN_ERASE_SECTORS = 8
KEY_SEED_LEN = 0x1E
RDPR_UNPROTECTED = 0xA5

FAMILY_CH32X03X = 0x23


@dataclass(frozen=True)
class Chip:
    name: str
    chip_id: int
    family: int
    flash_size: int
    same_pinout_as_target: bool = False


# CH32X03x family (0x23); flash sizes as wchisp/chprog use them. The F7P6 datasheet table says 62K but the
# part-number rule, wchisp and chprog say 48K: we stay with 48K (the firmware is far smaller anyway).
CH32X03X_CHIPS = {
    0x50: Chip("CH32X035R8T6", 0x50, FAMILY_CH32X03X, 62 * 1024),
    0x51: Chip("CH32X035C8T6", 0x51, FAMILY_CH32X03X, 62 * 1024),
    0x56: Chip("CH32X035G8U6", 0x56, FAMILY_CH32X03X, 62 * 1024),
    0x57: Chip("CH32X035F7P6", 0x57, FAMILY_CH32X03X, 48 * 1024, True),
    0x5A: Chip("CH32X033F8P6", 0x5A, FAMILY_CH32X03X, 62 * 1024),
    0x5B: Chip("CH32X035G8R6", 0x5B, FAMILY_CH32X03X, 62 * 1024),
    0x5E: Chip("CH32X035F8U6", 0x5E, FAMILY_CH32X03X, 62 * 1024),
}
TARGET_CHIP_ID = 0x57  # the board's CH32X035F7P6


class IspError(Exception):
    """Anything that went wrong while talking to the bootloader."""


class IspTimeout(IspError):
    """The bootloader did not answer in time."""


class IspGone(IspError):
    """The USB device disappeared (unplugged, or the bootloader timed out and started the firmware)."""


class WrongChipError(IspError):
    pass


class VerifyError(IspError):
    def __init__(self, address: int, status: int, write_statuses: Sequence[Tuple[int, int]] = ()) -> None:
        self.address = address
        self.status = status
        self.write_statuses = list(write_statuses)
        msg = "verify failed at 0x%08x (bootloader status 0x%02x)" % (address, status)
        if self.write_statuses:
            msg += "; %d program packet(s) had a non-zero status, first at 0x%08x (0x%02x)" % (
                len(self.write_statuses), self.write_statuses[0][0], self.write_statuses[0][1])
        super().__init__(msg)


# ---- packets ---------------------------------------------------------------------------------------

def _packet(cmd: int, payload: bytes) -> bytes:
    if len(payload) > PACKET - 3:
        raise ValueError("payload too long for one packet")
    return bytes((cmd,)) + struct.pack("<H", len(payload)) + payload


def pkt_identify(chip_id: int = 0, family: int = 0) -> bytes:
    return _packet(CMD_IDENTIFY, bytes((chip_id, family)) + IDENTIFY_MAGIC)


def pkt_read_config(mask: int = CFG_MASK_ALL) -> bytes:
    return _packet(CMD_READ_CONFIG, bytes((mask, 0)))


def pkt_isp_key(seed: bytes = bytes(KEY_SEED_LEN)) -> bytes:
    return _packet(CMD_ISP_KEY, bytes(seed))


def pkt_erase(sectors: int) -> bytes:
    return _packet(CMD_ERASE, struct.pack("<I", sectors))


def pkt_data(cmd: int, address: int, pad: int, data: bytes) -> bytes:
    """Program (0xA5) or verify (0xA6) packet; ``data`` is already XORed."""
    return _packet(cmd, struct.pack("<IB", address, pad & 0xFF) + bytes(data))


def pkt_write_config(cfg12: bytes, mask: int = CFG_MASK_RDPR_USER_DATA_WPR) -> bytes:
    if len(cfg12) != 12:
        raise ValueError("config must be 12 bytes")
    return _packet(CMD_WRITE_CONFIG, bytes((mask, 0)) + bytes(cfg12))


def pkt_isp_end(reason: int = 1) -> bytes:
    return _packet(CMD_ISP_END, bytes((reason,)))


def parse_reply(cmd: int, raw: bytes) -> bytes:
    """Check a reply's header and return its payload."""
    raw = bytes(raw)
    if len(raw) < 4:
        raise IspError("short reply to command 0x%02x: %s" % (cmd, raw.hex()))
    if raw[0] != cmd:
        raise IspError("reply to command 0x%02x has command 0x%02x: %s" % (cmd, raw[0], raw.hex()))
    n = struct.unpack_from("<H", raw, 2)[0]
    payload = raw[4:]
    if len(payload) != n:
        raise IspError("reply to command 0x%02x: length %d, payload %d bytes: %s" % (cmd, n, len(payload), raw.hex()))
    if raw[1] not in (0x00, 0x82):
        raise IspError("bootloader refused command 0x%02x (status 0x%02x)" % (cmd, raw[1]))
    return payload


def xor_key(uid: bytes, chip_id: int) -> bytes:
    """8-byte XOR key for an all-zero key seed."""
    s = sum(uid[:8]) & 0xFF
    return bytes([s] * 7 + [(s + chip_id) & 0xFF])


def xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % 8] for i, b in enumerate(data))


def uid_checksum_ok(uid: bytes) -> bool:
    """The 8-byte ISP UID ends with the 16-bit sum of its first three 16-bit words."""
    if len(uid) < 8:
        return False
    w = struct.unpack_from("<4H", uid)
    return (w[0] + w[1] + w[2]) & 0xFFFF == w[3]


@dataclass(frozen=True)
class Config:
    raw: bytes   # the 12 config bytes
    btver: bytes  # 4 bytes, e.g. 00 02 06 00 = 2.60
    uid: bytes

    @property
    def rdpr(self) -> int:
        return self.raw[0]

    @property
    def user(self) -> int:
        return self.raw[2]

    @property
    def wrpr(self) -> bytes:
        return self.raw[8:12]

    @property
    def read_protected(self) -> bool:
        return self.rdpr != RDPR_UNPROTECTED

    @property
    def write_protected(self) -> bool:
        return self.wrpr != b"\xff\xff\xff\xff"

    @property
    def rst_pin_enabled(self) -> bool:
        return (self.user >> 3) & 0x3 == 0  # RST_MODE = 00: PC3 is the reset pin

    @property
    def bootloader_version(self) -> str:
        b = self.btver
        return "%x%x.%x%x" % (b[0], b[1], b[2], b[3])

    def unprotected(self) -> bytes:
        """The config to write to remove read and write protection; everything else unchanged."""
        return bytes((RDPR_UNPROTECTED, 0x5A)) + self.raw[2:8] + b"\xff\xff\xff\xff"

    def describe(self) -> str:
        return ("RDPR=0x%02x (%s), USER=0x%02x (RST pin %s), WRPR=%s, bootloader %s"
                % (self.rdpr, "read-protected" if self.read_protected else "not protected", self.user,
                   "enabled" if self.rst_pin_enabled else "off", self.wrpr.hex(), self.bootloader_version))


def parse_config(payload: bytes) -> Config:
    if len(payload) < 26:
        raise IspError("config reply too short (%d bytes): %s" % (len(payload), bytes(payload).hex()))
    return Config(raw=bytes(payload[2:14]), btver=bytes(payload[14:18]), uid=bytes(payload[18:26]))


def erase_sectors(nbytes: int) -> int:
    return max(MIN_ERASE_SECTORS, (nbytes + SECTOR - 1) // SECTOR)


def pad_image(image: bytes) -> bytes:
    """Pad with 0xFF to a multiple of 8 bytes (whole key periods; chprog does the same)."""
    image = bytes(image)
    return image + b"\xff" * (-len(image) % 8)


# ---- session -----------------------------------------------------------------------------------------

Progress = Callable[[str, int, int], None]  # (phase, done bytes, total bytes)


class IspSession:
    """One bootloader session. Call :meth:`identify` and :meth:`read_config` first.

    ``pad_byte`` picks the "padding" byte of program/verify packets. The bootloader ignores it (wchisp
    sends a random byte, chprog the low byte of the remaining length); the default copies chprog so the
    packets are reproducible.
    """

    TIMEOUT_S = 2.0
    ERASE_TIMEOUT_S = 10.0
    END_TIMEOUT_S = 0.5

    def __init__(self, transport, *, pad_byte: Optional[Callable[[int, int], int]] = None) -> None:
        self.t = transport
        self.pad_byte = pad_byte or (lambda address, remaining: remaining & 0xFF)
        self.chip: Optional[Chip] = None
        self.chip_id: Optional[int] = None
        self.family: Optional[int] = None
        self.config: Optional[Config] = None
        self.key: Optional[bytes] = None
        self.write_statuses: List[Tuple[int, int]] = []

    def _xfer(self, packet: bytes, timeout: Optional[float] = None) -> bytes:
        return parse_reply(packet[0], self.t.transfer(packet, self.TIMEOUT_S if timeout is None else timeout))

    def identify(self) -> Tuple[int, int]:
        """(chip_id, family). Sent once, and once more only if the reply times out (the first command after
        enumeration can be lost). wchisp always sends it twice; the logged bootloaders answer both."""
        try:
            p = self._xfer(pkt_identify())
        except IspTimeout:
            p = self._xfer(pkt_identify())
        if len(p) < 2:
            raise IspError("identify reply too short: %s" % p.hex())
        self.chip_id, self.family = p[0], p[1]
        self.chip = CH32X03X_CHIPS.get(self.chip_id) if self.family == FAMILY_CH32X03X else None
        return self.chip_id, self.family

    def check_chip(self, allow_variant: bool = False) -> Chip:
        """Accept the board's CH32X035F7P6; with ``allow_variant`` any other CH32X035 (not the X033)."""
        cid, fam = self.chip_id, self.family
        if fam != FAMILY_CH32X03X or self.chip is None:
            raise WrongChipError("this bootloader reports chip 0x%02x family 0x%02x, not a CH32X035: this tool only "
                                 "flashes the FSR-USB-CH32X035 board (use wchisp for other WCH chips)" % (cid, fam))
        if cid != TARGET_CHIP_ID:
            if not allow_variant or self.chip.name.startswith("CH32X033"):
                raise WrongChipError(
                    "found a %s (chip 0x%02x), but the board has a CH32X035F7P6 (0x%02x)%s"
                    % (self.chip.name, cid, TARGET_CHIP_ID,
                       ": the CH32X033 has a different pinout, refusing" if self.chip.name.startswith("CH32X033")
                       else ". It is another CH32X035 package (e.g. a dev board): pass --allow-variant to flash it "
                            "anyway; the firmware uses PA0/PA1/PA4/PA5, PB12 and USB on PC16/PC17"))
        return self.chip

    def read_config(self) -> Config:
        # always read with mask 0x1f: wchisp notes that X03x chips do not honour a partial mask on reads
        cfg = parse_config(self._xfer(pkt_read_config(CFG_MASK_ALL)))
        if not uid_checksum_ok(cfg.uid):
            raise IspError("chip UID %s fails its checksum (garbled USB transfer?): re-plug and try again"
                           % cfg.uid.hex())
        self.config = cfg
        return cfg

    def set_key(self) -> bytes:
        if self.config is None or self.chip_id is None:
            raise IspError("identify and read_config first")
        key = xor_key(self.config.uid, self.chip_id)
        p = self._xfer(pkt_isp_key())
        if not p or p[0] != sum(key) & 0xFF:
            raise IspError("key checksum mismatch (bootloader 0x%02x, expected 0x%02x)"
                           % (p[0] if p else -1, sum(key) & 0xFF))
        self.key = key
        return key

    def erase(self, nbytes: int) -> int:
        n = erase_sectors(nbytes)
        p = self._xfer(pkt_erase(n), self.ERASE_TIMEOUT_S)
        if p[:1] != b"\x00":
            raise IspError("erase of %d KiB failed (status %s)" % (n, p.hex()))
        return n

    def _data(self, cmd: int, image: bytes, progress: Optional[Progress], phase: str) -> None:
        if self.key is None:
            raise IspError("set_key first")
        data = xor(pad_image(image), self.key)
        total = len(data)
        for off in range(0, total, CHUNK):
            chunk = data[off:off + CHUNK]
            p = self._xfer(pkt_data(cmd, off, self.pad_byte(off, total - off), chunk))
            status = p[0] if p else 0xFF
            if cmd == CMD_VERIFY:
                if status != 0x00:
                    raise VerifyError(off, status, self.write_statuses)
            elif status != 0x00:
                self.write_statuses.append((off, status))
            if progress:
                progress(phase, min(off + CHUNK, total), total)
        if cmd == CMD_PROGRAM:
            # flush: an empty program packet at the end address (needed by the X03x, see wchisp/chprog)
            p = self._xfer(pkt_data(cmd, total, self.pad_byte(total, 0), b""))
            if p[:1] not in (b"\x00",):
                self.write_statuses.append((total, p[0] if p else 0xFF))

    def program(self, image: bytes, progress: Optional[Progress] = None) -> None:
        self.write_statuses = []
        self._data(CMD_PROGRAM, image, progress, "write")

    def verify(self, image: bytes, progress: Optional[Progress] = None) -> None:
        self._data(CMD_VERIFY, image, progress, "verify")

    def remove_protection(self) -> bytes:
        """Write RDPR = A5 and WRPR = FF..FF (USER and DATA unchanged). Removing RDPR mass-erases the flash.

        The new WRPR counts after a reset, the new RDPR only after a power-on reset (RM V2.0 20.5.4/20.5.5).
        """
        if self.config is None:
            raise IspError("read_config first")
        new = self.config.unprotected()
        self._xfer(pkt_write_config(new))
        return new

    def end(self, reason: int = 1) -> None:
        """Leave the bootloader: the chip resets. It may reset before it answers, so errors are ignored."""
        try:
            self.t.transfer(pkt_isp_end(reason), self.END_TIMEOUT_S)
        except IspError:
            pass
