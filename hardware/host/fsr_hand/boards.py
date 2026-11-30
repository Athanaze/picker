"""The FSR Hand Sensor boards this package knows: USB identities, clocks, and how each one is flashed.

Two boards run the same text/binary protocol (``firmware/PROTOCOL.md`` of each board):

* ``rp2040``: FSR-USB-RP2040 (``hardware/fsr_usb_rp2040``). 12 MHz crystal, so device time is
  accurate to tens of ppm. Flashed by drag and drop: the ROM bootloader is the RPI-RP2 UF2 drive.
* ``ch32x035``: FSR-USB-CH32X035 (``hardware/fsr_usb_ch32x035``), WCH CH32X035F7P6. No crystal:
  everything runs from the internal 48 MHz RC oscillator (HSI), about +-0.8 % typical and
  -1.7/+1.6 % worst case over 0-70 C. Device timestamps therefore have a scale error of up to
  about 2 %, which the host's clock sync must track (see :mod:`fsr_hand.timesync`). Flashed over
  USB with the chip's ROM ISP bootloader (USB 4348:55e0 or 1a86:55e0) by ``fsr-hand flash``.

The host finds a board by its USB VID:PID (an allow-list, :data:`USB_IDS`) *and* the product
string ``FSR Hand Sensor``. The CH32 firmware uses VID:PID 1a86:fe0c, which is WCH's own CDC example
ID and not unique to this project (a private-use choice, see the board README), so the product
string is what really identifies it.
"""
from __future__ import annotations

import glob
import os
import re
from dataclasses import dataclass
from typing import Iterable, List, Mapping, Optional, Tuple

UsbId = Tuple[int, int]


@dataclass(frozen=True)
class Board:
    key: str                          # short name used by the CLI and the API
    title: str                        # human readable
    names: Tuple[str, ...]            # substrings of the firmware's "board" name (INFO board=..., banner "board X")
    usb_ids: Tuple[UsbId, ...]        # VID:PID of the running firmware (CDC-ACM)
    clock: str                        # what paces device time
    clock_tolerance_ppm: float        # worst-case device clock error the firmware/datasheet admits
    max_drift_ppm: float              # ClockSync clamp for this board (device/host clock ratio error)
    min_bins_for_drift: int           # ClockSync: closed 1 s bins before a drift is fitted
    flash_method: str                 # "uf2" (drive) or "wch-isp" (fsr-hand flash over USB)
    firmware_file: str                # file name of the prebuilt firmware in the repository
    firmware_dir: str                 # its folder, relative to hardware/
    bootloader_ids: Tuple[UsbId, ...]  # USB IDs of the ROM bootloader
    bootloader_name: str


RP2040 = Board(
    key="rp2040",
    title="FSR-USB-RP2040 (RP2040, 12 MHz crystal)",
    names=("RP2040",),
    usb_ids=((0x2E8A, 0x000A),),
    clock="12 MHz crystal",
    clock_tolerance_ppm=50.0,
    max_drift_ppm=500.0,
    min_bins_for_drift=5,
    flash_method="uf2",
    firmware_file="fsr_usb.uf2",
    firmware_dir="fsr_usb_rp2040/firmware",
    bootloader_ids=((0x2E8A, 0x0003),),
    bootloader_name="RP2040 ROM bootloader (RPI-RP2 drive)",
)

CH32X035 = Board(
    key="ch32x035",
    title="FSR-USB-CH32X035 (CH32X035F7P6, internal RC clock)",
    names=("CH32X035",),
    usb_ids=((0x1A86, 0xFE0C),),
    clock="internal 48 MHz RC (HSI), no crystal, about +-1.7 %",
    clock_tolerance_ppm=17000.0,
    # the device/host clock ratio can be off by up to ~2 % (HSI) plus whatever the host clock does:
    # 3 % leaves margin and is still far below anything a real clock pair produces by accident
    max_drift_ppm=30000.0,
    # a 1-2 % slope is 10-20 ms per second: fit it from the 2nd closed 1 s bin on instead of the 5th
    # (fit noise from two bin minima is ~0.1 %, refined by every further bin)
    min_bins_for_drift=2,
    flash_method="wch-isp",
    firmware_file="fsr_usb_ch32x035.bin",
    firmware_dir="fsr_usb_ch32x035/firmware",
    bootloader_ids=((0x4348, 0x55E0), (0x1A86, 0x55E0)),
    bootloader_name="WCH ROM USB ISP bootloader",
)

BOARDS: Tuple[Board, ...] = (RP2040, CH32X035)
USB_IDS: Tuple[UsbId, ...] = tuple(i for b in BOARDS for i in b.usb_ids)
USB_PRODUCT = "FSR Hand Sensor"

# Upper limit for any ClockSync clamp (auto-widening included): a 5 % clock error is no real clock pair.
DRIFT_LIMIT_PPM = 50000.0


def board_by_key(key: str) -> Board:
    for b in BOARDS:
        if b.key == key.lower():
            return b
    raise ValueError("unknown board %r (known: %s)" % (key, ", ".join(b.key for b in BOARDS)))


def board_for_usb(vid: Optional[int], pid: Optional[int]) -> Optional[Board]:
    for b in BOARDS:
        if (vid, pid) in b.usb_ids:
            return b
    return None


def board_for_bootloader(vid: int, pid: int) -> Optional[Board]:
    for b in BOARDS:
        if (vid, pid) in b.bootloader_ids:
            return b
    return None


def board_for_name(name: Optional[str]) -> Optional[Board]:
    """Board from the firmware's board name (``board=`` in INFO, ``board X`` in the banner).

    Matched case-insensitively on a substring, so ``ch32x035f7p6``, ``FSR-USB-CH32X035`` and
    ``FSR-USB-RP2040`` all work.
    """
    if not name:
        return None
    up = str(name).upper()
    for b in BOARDS:
        if any(n in up for n in b.names):
            return b
    return None


_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_PPM = re.compile(r"(\d+(?:\.\d+)?)\s*ppm", re.IGNORECASE)


def clock_tolerance_ppm(info: Mapping[str, object]) -> Optional[float]:
    """Device clock tolerance announced in an INFO reply, in ppm (None if it says nothing).

    Reads any ``clock*`` key: a number in a key ending in ``_ppm`` (``clock_tolerance_ppm=17000``),
    or a percentage / ppm figure inside a text value (``clock=HSI 48 MHz internal RC, +-1.7 %``).
    The largest figure wins.
    """
    found: List[float] = []
    for k, v in info.items():
        k = str(k).lower()
        if not k.startswith("clock"):
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if k.endswith("_ppm"):
                found.append(float(v))
            elif k.endswith("_pct") or k.endswith("_percent"):
                found.append(float(v) * 1e4)
            continue
        s = str(v)
        found += [float(x) * 1e4 for x in _PCT.findall(s)]
        found += [float(x) for x in _PPM.findall(s)]
    found = [f for f in found if f > 0]
    return max(found) if found else None


def drift_clamp_ppm(board: Optional[Board], tolerance_ppm: Optional[float] = None) -> float:
    """ClockSync clamp for a board, widened if INFO announces a looser clock than expected."""
    base = board.max_drift_ppm if board is not None else RP2040.max_drift_ppm
    if tolerance_ppm:
        base = max(base, 2.0 * tolerance_ppm)
    return min(base, DRIFT_LIMIT_PPM)


def usb_devices_present(sysfs: str = "/sys/bus/usb/devices") -> List[UsbId]:
    """VID:PID of every USB device the kernel sees (Linux sysfs; [] elsewhere). Needs no libusb."""
    out: List[UsbId] = []
    for d in glob.glob(os.path.join(sysfs, "*")):
        try:
            with open(os.path.join(d, "idVendor")) as f:
                vid = int(f.read().strip(), 16)
            with open(os.path.join(d, "idProduct")) as f:
                pid = int(f.read().strip(), 16)
        except (OSError, ValueError):
            continue
        out.append((vid, pid))
    return out


def bootloaders_present(ids: Optional[Iterable[UsbId]] = None) -> List[Tuple[Board, UsbId]]:
    """Boards currently sitting in their ROM bootloader, as (board, VID:PID)."""
    out = []
    for vid, pid in (usb_devices_present() if ids is None else ids):
        b = board_for_bootloader(vid, pid)
        if b is not None:
            out.append((b, (vid, pid)))
    return out


def repo_firmware(board: Board) -> str:
    """Path of the board's prebuilt firmware in this repository (it may not exist)."""
    hardware = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(hardware, board.firmware_dir, board.firmware_file)
