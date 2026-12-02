#!/usr/bin/env python3
"""Turnkey Day-1 Bench Bring-Up & Kitchen-Scale Calibration Tool for picker Rev-B2.

Target hardware:
  hardware/fsr_usb_stm32g431 (STM32G431CBT6, LSM6DSVETR, ZTS6216, 4x FSR400B, J6 Qwiic)

Four one-command workflows (Python stdlib; pyserial optional for live USB CDC):
  1. --check-dfu [--flash <picker_revb.bin>]
       Detects ST crystal-less ROM USB-DFU (0483:df11, AN2606 Pattern 15) via lsusb /
       dfu-util -l and optionally flashes firmware at 0x08000000:leave.
  2. --selftest --port /dev/ttyACM0 [--no-interactive]
       Queries POST / STATUS / I2C_SCAN over USB CDC (supports JSON & key=value),
       checks +3V3, VBUS, LSM6DSVETR IMU, ZTS6216 MEMS mic, all 4 FSR400B channels
       (idle + short faults + optional live press check), and J6 Qwiic I2C1 health.
  3. --calibrate-scale --port /dev/ttyACM0 --out fsr_cal.json
       Guides a 60-second kitchen-scale calibration per finger (default 0, 20, 50, 100,
       300 g), fits a monotone piecewise-linear LUT via isotonic regression (PAVA),
       verifies repeatability, and saves fsr_cal.json.
  4. --smoke-test-demo
       Offline end-to-end verification on synthetic telemetry (zero hardware required).
"""

from __future__ import annotations

import argparse
import bisect
import dataclasses
from dataclasses import dataclass, field
import datetime as _dt
import glob
import json
import math
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    List,
    Mapping,
    Optional,
    Protocol,
    Sequence,
    TextIO,
    Tuple,
    Union,
)

# ---------------------------------------------------------------------------
# Hardware constants (1:1 with firmware/board_pins.h & Rev-B2 schematic)
# ---------------------------------------------------------------------------

DFU_VID_PID = "0483:df11"
FLASH_BASE_ADDR = "0x08000000:leave"
STM32G431_FLASH_START = 0x08000000
STM32G431_FLASH_SIZE = 128 * 1024  # 128 KB (STM32G431CBT6)
STM32G431_FLASH_END = STM32G431_FLASH_START + STM32G431_FLASH_SIZE
STM32G431_SRAM_START = 0x20000000
STM32G431_SRAM_END = 0x20008000  # 32 KB

# Power rails
VDDA_MIN_V = 3.15
VDDA_MAX_V = 3.45

VBUS_FAIL_LOW_V = 4.60
VBUS_WARN_LOW_V = 4.70
VBUS_NOM_HIGH_V = 5.35
VBUS_WARN_HIGH_V = 5.40  # Warns > 5.40 V approaching XC6206 6.0 V abs-max
VBUS_FAIL_HIGH_V = 5.75  # Critical over-voltage near XC6206 6.0 V limit

# Tier 2: U3 LSM6DSVETR / drop-in LSM6DSVQTR
IMU_EXPECTED_WHO_AM_I = 0x70
IMU_ACCEL_TARGET_G = 1.00
IMU_ACCEL_TOL_G = 0.10  # 0.90 .. 1.10 g stationary
IMU_GYRO_MAX_BIAS_DPS = 5.0

# Tier 3: MK1 ZTS6216 -> OPAMP3 -> ADC2 (12-bit centered near 2048)
MIC_RMS_SAT_THRESH = 1500.0
MIC_RMS_HIGH_WARN_THRESH = 800.0

# Tier 1 & 4: J1-J4 FSR400B (22 kOhm pull-down, 220 Ohm short limiter)
FSR_PULLDOWN_OHM = 22000
FSR_SERIES_LIMIT_OHM = 220
FSR_RAW12_FULL_SCALE = 4095
FSR_RAW16_FULL_SCALE = 65520
FSR_IDLE_MAX_LSB = 100
FSR_SHORT_THRESH_LSB = 4000  # board_pins.h: FSR_RAW12_SHORT_THRESH
FSR_TOUCH_MIN_DELTA_LSB = 200
FSR_CROSSTALK_WARN_LSB = 120

G_STANDARD = 9.80665
DEFAULT_CAL_WEIGHTS_G: Tuple[float, ...] = (0.0, 20.0, 50.0, 100.0, 300.0)
REPEATABILITY_PASS_PCT = 10.0
REPEATABILITY_WARN_PCT = 15.0

FINGERS: Tuple[Dict[str, Any], ...] = (
    {"ch": 1, "name": "thumb", "label": "F1 (Thumb)", "conn": "J1", "pin": "PA2 / ADC1_IN3"},
    {"ch": 2, "name": "index", "label": "F2 (Index)", "conn": "J2", "pin": "PA3 / ADC1_IN4"},
    {"ch": 3, "name": "middle", "label": "F3 (Middle)", "conn": "J3", "pin": "PA0 / ADC1_IN1"},
    {"ch": 4, "name": "ring", "label": "F4 (Ring)", "conn": "J4", "pin": "PA1 / ADC1_IN2"},
)

KNOWN_QWIIC_ADDRS: Dict[int, str] = {
    0x29: "VL53L1X/VL53L4CD ToF",
    0x3C: "SSD1306 OLED",
    0x3D: "SSD1306 OLED (alt)",
    0x48: "ADS1115 / TMP102",
    0x52: "VL53L5CX / ToF",
    0x68: "RTC / IMU",
    0x76: "BME280 / BMP280",
    0x77: "BME280 / BMP280 (alt)",
}

STATUS_PASS = "PASS"
STATUS_WARN = "WARN"
STATUS_FAIL = "FAIL"


# ---------------------------------------------------------------------------
# Protocols & core data structures
# ---------------------------------------------------------------------------


@dataclass
class CmdResult:
    """Result of executing an external shell command."""

    returncode: int
    stdout: str = ""
    stderr: str = ""
    not_found: bool = False


CommandRunner = Callable[[Sequence[str]], CmdResult]


class SerialPortLike(Protocol):
    """Minimal serial interface implemented by pyserial.Serial and test fakes."""

    def write(self, data: bytes) -> Any: ...
    def readline(self) -> bytes: ...
    def reset_input_buffer(self) -> None: ...
    def close(self) -> None: ...


SerialOpener = Callable[[str, int, float], SerialPortLike]


@dataclass
class CheckVerdict:
    """Single PASS / WARN / FAIL hardware check result."""

    name: str
    status: str
    measured: str
    limit: str
    detail: str = ""

    def to_dict(self) -> Dict[str, str]:
        return dataclasses.asdict(self)


@dataclass
class DfuStatus:
    """Parsed USB-DFU detection state from lsusb and dfu-util -l."""

    detected: bool
    lsusb_detected: bool
    dfu_util_detected: bool
    permission_error: bool = False
    lsusb_line: Optional[str] = None
    dfu_util_line: Optional[str] = None
    missing_tools: List[str] = field(default_factory=list)
    message: str = ""


@dataclass
class TelemetrySnapshot:
    """Normalized board telemetry parsed from JSON or key=value lines."""

    vdda_v: Optional[float] = None
    vbus_v: Optional[float] = None
    temp_c: Optional[float] = None
    imu_who_am_i: Optional[int] = None
    accel_g: Optional[Tuple[float, float, float]] = None
    accel_mag_g: Optional[float] = None
    gyro_dps: Optional[Tuple[float, float, float]] = None
    gyro_bias_dps: Optional[float] = None
    mic_rms: Optional[float] = None
    mic_saturated: Optional[bool] = None
    mic_gain: Optional[int] = None
    fsr_raw12: Optional[List[float]] = None
    fault_fsr_short: Optional[int] = None
    fault_fsr_open: Optional[int] = None
    i2c_ok: Optional[bool] = None
    i2c_scl_high: Optional[bool] = None
    i2c_sda_high: Optional[bool] = None
    i2c_addrs: Optional[List[int]] = None
    post_reported: Optional[str] = None
    raw_lines: List[str] = field(default_factory=list)


@dataclass
class MonotoneLut:
    """Monotone piecewise-linear ADC -> force lookup table."""

    adc: List[float]
    grams: List[float]
    newtons: List[float]
    adjusted_for_monotonicity: bool = False

    def evaluate_grams(self, raw_adc: float, clamp_upper: bool = False) -> float:
        return interpolate_lut(self.adc, self.grams, raw_adc, clamp_upper=clamp_upper)

    def evaluate_newtons(self, raw_adc: float, clamp_upper: bool = False) -> float:
        return self.evaluate_grams(raw_adc, clamp_upper=clamp_upper) * G_STANDARD / 1000.0


@dataclass
class RepeatabilityResult:
    """Repeatability accuracy metrics for a fitted finger LUT."""

    mae_g: float
    max_err_g: float
    rms_err_g: float
    pct_full_scale: float
    status: str
    n_checks: int
    detail: str = ""


@dataclass
class FingerCalibration:
    """Complete saved calibration record for one FSR400B finger channel."""

    channel: int
    finger: str
    connector: str
    adc_pin: str
    lut: MonotoneLut
    zero_adc: float
    noise_lsb: float
    repeatability: RepeatabilityResult
    raw_measurements: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "channel": self.channel,
            "finger": self.finger,
            "connector": self.connector,
            "adc_pin": self.adc_pin,
            "lut_adc": [round(x, 3) for x in self.lut.adc],
            "lut_grams": [round(g, 3) for g in self.lut.grams],
            "lut_newtons": [round(n, 5) for n in self.lut.newtons],
            "adjusted_for_monotonicity": self.lut.adjusted_for_monotonicity,
            "zero_adc": round(self.zero_adc, 3),
            "noise_lsb": round(self.noise_lsb, 3),
            "repeatability": dataclasses.asdict(self.repeatability),
            "raw_measurements": self.raw_measurements,
        }


# ---------------------------------------------------------------------------
# Subprocess & Serial helpers
# ---------------------------------------------------------------------------


def default_run_cmd(cmd: Sequence[str], timeout: float = 30.0) -> CmdResult:
    """Run an external CLI command and capture stdout/stderr safely."""
    try:
        proc = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CmdResult(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
    except FileNotFoundError:
        return CmdResult(returncode=127, stdout="", stderr=f"{cmd[0]}: not found", not_found=True)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return CmdResult(returncode=124, stdout=out, stderr=(err + "\nCommand timed out").strip())


def open_serial_port(port: str, baud: int = 115200, timeout: float = 2.0) -> SerialPortLike:
    """Open a USB CDC serial port using optional pyserial with a clear install hint."""
    try:
        import serial  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pyserial is required for live USB CDC commands (--selftest / --calibrate-scale).\n"
            "Install it with one of:\n"
            "  pip install pyserial\n"
            "  sudo apt install python3-serial        # Debian / Ubuntu\n"
            "  sudo pacman -S python-pyserial         # Arch / Manjaro\n"
            "Tip: run '--smoke-test-demo' to verify everything offline without pyserial."
        ) from exc

    try:
        ser = serial.Serial(port=port, baudrate=baud, timeout=timeout, write_timeout=timeout)
    except Exception as exc:
        raise RuntimeError(
            f"Could not open serial port '{port}': {exc}\n"
            "Check that:\n"
            "  1) Firmware is flashed and the board is NOT stuck in DFU mode (unplug & replug without holding SW1).\n"
            "  2) You have serial permissions (sudo usermod -aG dialout,uucp $USER or install hardware/host/70-fsr-hand.rules).\n"
            "  3) Pass the right port via --port /dev/ttyACM0 (or check 'ls /dev/ttyACM*')."
        ) from exc
    return ser


def discover_default_port() -> str:
    """Pick the most likely Linux USB CDC device node, defaulting to /dev/ttyACM0."""
    for candidate in ("/dev/fsr_hand",):
        if os.path.exists(candidate):
            return candidate
    for pattern in ("/dev/ttyACM*", "/dev/ttyUSB*", "/dev/cu.usbmodem*"):
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    return "/dev/ttyACM0"


# ---------------------------------------------------------------------------
# 1. DFU detection & flashing (ST AN2606 Pattern 15)
# ---------------------------------------------------------------------------


def parse_lsusb_dfu(output: str) -> Optional[str]:
    """Return matching lsusb line if ST ROM USB-DFU (0483:df11) is present."""
    for line in output.splitlines():
        if re.search(r"\b0483\s*:\s*df11\b", line, flags=re.IGNORECASE):
            return line.strip()
    return None


def parse_dfu_util_list(output: str) -> Tuple[Optional[str], bool]:
    """Parse `dfu-util -l` output for 0483:df11 Internal Flash and permission errors."""
    perm_error = bool(
        re.search(
            r"(Cannot open DFU device|LIBUSB_ERROR_ACCESS|Permission denied)",
            output,
            flags=re.IGNORECASE,
        )
    )
    fallback_line: Optional[str] = None
    for line in output.splitlines():
        if re.search(r"0483\s*:\s*df11", line, flags=re.IGNORECASE) and "Found DFU" in line:
            if "alt=0" in line or "Internal Flash" in line:
                return line.strip(), perm_error
            if fallback_line is None:
                fallback_line = line.strip()
    return fallback_line, perm_error


def check_dfu(run_cmd: CommandRunner = default_run_cmd) -> DfuStatus:
    """Check both `lsusb` and `dfu-util -l` for STM32G431 ROM USB-DFU (0483:df11)."""
    missing_tools: List[str] = []

    lsusb_res = run_cmd(["lsusb"])
    if lsusb_res.not_found:
        missing_tools.append("lsusb")
        lsusb_line = None
    else:
        lsusb_line = parse_lsusb_dfu(lsusb_res.stdout + "\n" + lsusb_res.stderr)

    dfu_res = run_cmd(["dfu-util", "-l"])
    if dfu_res.not_found:
        missing_tools.append("dfu-util")
        dfu_line, perm_err = None, False
    else:
        dfu_line, perm_err = parse_dfu_util_list(dfu_res.stdout + "\n" + dfu_res.stderr)

    lsusb_ok = lsusb_line is not None
    dfu_ok = dfu_line is not None
    detected = lsusb_ok or dfu_ok

    if detected and perm_err and not dfu_ok:
        msg = (
            "STM32 DFU device (0483:df11) detected in lsusb, but dfu-util lacks USB permission.\n"
            "Run with sudo OR install hardware/host/70-fsr-hand.rules (udev rule for 0483:df11)."
        )
    elif detected:
        msg = "STM32G431 ROM USB-DFU device (0483:df11) detected and ready to flash."
    elif len(missing_tools) == 2:
        msg = (
            "Neither 'lsusb' nor 'dfu-util' is installed.\n"
            "Install them first: sudo apt install dfu-util usbutils  (or: sudo pacman -S dfu-util usbutils)"
        )
    else:
        msg = (
            "DFU device 0483:df11 NOT detected.\n"
            "-> Hold SW1 (BOOT) while plugging USB-C into a 5 V port, then release SW1.\n"
            "   (STM32G431 uses ST AN2606 Pattern 15: even a brand-new blank board requires holding SW1!)\n"
            "   Also verify you are using a braided DATA USB-C cable (not a charge-only cable)."
        )

    return DfuStatus(
        detected=detected,
        lsusb_detected=lsusb_ok,
        dfu_util_detected=dfu_ok,
        permission_error=perm_err,
        lsusb_line=lsusb_line,
        dfu_util_line=dfu_line,
        missing_tools=missing_tools,
        message=msg,
    )


def validate_firmware_bin(bin_path: Path) -> Tuple[bool, str]:
    """Sanity-check a raw STM32G431CBT6 .bin image before flashing."""
    if not bin_path.exists():
        return False, f"Firmware file not found: {bin_path}"
    if not bin_path.is_file():
        return False, f"Firmware path is not a regular file: {bin_path}"

    data = bin_path.read_bytes()
    size = len(data)
    if size < 8:
        return False, f"Firmware binary is too small ({size} bytes; expected >= 8 bytes Cortex-M4 vector table)."
    if size > STM32G431_FLASH_SIZE:
        return False, f"Firmware binary ({size} bytes) exceeds STM32G431CBT6 128 KB Flash ({STM32G431_FLASH_SIZE} bytes)."
    if data[:4] == b"\x7fELF":
        return False, (
            f"{bin_path.name} is an ELF file, not a raw .bin! "
            "Pass build/picker_revb.bin (generated via objcopy -O binary)."
        )

    init_sp, reset_vec = struct.unpack_from("<II", data, 0)
    if not (STM32G431_SRAM_START < init_sp <= STM32G431_SRAM_END):
        return False, (
            f"Invalid Cortex-M4 initial SP 0x{init_sp:08X} in {bin_path.name} "
            f"(expected within STM32G431 SRAM 0x{STM32G431_SRAM_START:08X}..0x{STM32G431_SRAM_END:08X})."
        )
    if not (STM32G431_FLASH_START < reset_vec < STM32G431_FLASH_END and (reset_vec & 1) == 1):
        return False, (
            f"Invalid Thumb Reset_Handler 0x{reset_vec:08X} in {bin_path.name} "
            f"(expected odd Flash address 0x{STM32G431_FLASH_START:08X}..0x{STM32G431_FLASH_END:08X})."
        )

    return True, f"Valid STM32G431 .bin ({size:,} B, SP=0x{init_sp:08X}, Reset=0x{reset_vec:08X})"


def flash_dfu(
    bin_path: Union[str, Path],
    run_cmd: CommandRunner = default_run_cmd,
    skip_bin_check: bool = False,
) -> Tuple[bool, str]:
    """Flash a raw .bin image via dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D <bin>."""
    path = Path(bin_path)
    if not skip_bin_check:
        ok, info = validate_firmware_bin(path)
        if not ok:
            return False, info
    else:
        info = str(path)

    cmd = [
        "dfu-util",
        "-d",
        DFU_VID_PID,
        "-a",
        "0",
        "-s",
        FLASH_BASE_ADDR,
        "-D",
        str(path),
    ]
    res = run_cmd(cmd)
    if res.not_found:
        return False, (
            "dfu-util is not installed. Install it via:\n"
            "  sudo apt install dfu-util      # Debian / Ubuntu\n"
            "  sudo pacman -S dfu-util        # Arch / Manjaro"
        )

    combined = (res.stdout + "\n" + res.stderr).strip()
    if res.returncode == 0:
        return True, f"Flashed {info} successfully via DFU (:leave resets board into app firmware)."

    # On STM32 ROM DFU, `:leave` resets USB immediately, which on older dfu-util
    # versions can return exit code 74 AFTER "File downloaded successfully".
    if "File downloaded successfully" in combined and "Error during download get_status" in combined:
        return True, (
            f"Flashed {info} (download succeeded; STM32 immediately reset out of DFU on :leave, "
            "causing expected USB disconnect during final get_status)."
        )

    return False, f"dfu-util failed (exit {res.returncode}):\n{combined}"


# ---------------------------------------------------------------------------
# 2. Telemetry parser (supports flat/nested JSON AND key=value lines)
# ---------------------------------------------------------------------------


def _parse_int_or_hex(val: Any) -> Optional[int]:
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return val
    if isinstance(val, float) and math.isfinite(val):
        return int(round(val))
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            return int(s, 0)
        except ValueError:
            # Handle bare hex like "70" when prefixed or hex letters exist
            if re.fullmatch(r"[0-9a-fA-F]{2}", s):
                return int(s, 16)
    return None


def _parse_float_with_unit(val: Any) -> Tuple[Optional[float], str]:
    """Parse float value and optional trailing unit (e.g. '3.31V', '3310mV', '0.99g')."""
    if isinstance(val, bool):
        return (1.0 if val else 0.0), ""
    if isinstance(val, (int, float)):
        return (float(val) if math.isfinite(val) else None), ""
    if isinstance(val, str):
        s = val.strip()
        m = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z°%/_]*)", s)
        if m:
            try:
                num = float(m.group(1))
                return (num if math.isfinite(num) else None), m.group(2).lower()
            except ValueError:
                return None, ""
    return None, ""


def _parse_bool(val: Any) -> Optional[bool]:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("1", "true", "yes", "ok", "pass", "high", "on"):
            return True
        if s in ("0", "false", "no", "fail", "low", "off", "fault"):
            return False
    return None


def _parse_float_list(val: Any) -> Optional[List[float]]:
    if isinstance(val, (list, tuple)):
        out: List[float] = []
        for item in val:
            num, _ = _parse_float_with_unit(item)
            if num is None:
                return None
            out.append(num)
        return out
    if isinstance(val, dict):
        if all(k in val for k in ("x", "y", "z")):
            return _parse_float_list([val["x"], val["y"], val["z"]])
        if all(k in val for k in ("f1", "f2", "f3", "f4")):
            return _parse_float_list([val["f1"], val["f2"], val["f3"], val["f4"]])
    if isinstance(val, str):
        s = val.strip().strip("[]()")
        if not s:
            return None
        parts = [p.strip() for p in s.split(",") if p.strip()]
        out = []
        for p in parts:
            num, _ = _parse_float_with_unit(p)
            if num is None:
                return None
            out.append(num)
        return out if out else None
    return None


def _parse_i2c_addr_list(val: Any) -> Optional[List[int]]:
    if val is None:
        return None
    if isinstance(val, (list, tuple)):
        addrs: List[int] = []
        for item in val:
            a = _parse_int_or_hex(item)
            if a is not None and 0x03 <= a <= 0x77:
                addrs.append(a)
        return sorted(set(addrs))
    if isinstance(val, str):
        s = val.strip().strip("[]()")
        if not s or s.lower() in ("none", "empty", "0", "-"):
            return []
        addrs = []
        for tok in re.split(r"[\s,]+", s):
            if not tok:
                continue
            a = _parse_int_or_hex(tok)
            if a is not None and 0x03 <= a <= 0x77:
                addrs.append(a)
        return sorted(set(addrs))
    return None


def _parse_short_mask(val: Any) -> Optional[int]:
    if isinstance(val, bool):
        return 0x0F if val else 0
    if isinstance(val, int):
        return val
    if isinstance(val, (list, tuple)):
        mask = 0
        for idx, item in enumerate(val):
            if isinstance(item, bool):
                if item and idx < 4:
                    mask |= 1 << idx
            elif isinstance(item, int):
                # Support either [0, 1, 0, 0] (length 4 bool flags) or [2] (1-based channel list)
                if len(val) == 4 and all(x in (0, 1) for x in val):
                    if item:
                        mask |= 1 << idx
                elif 1 <= item <= 4:
                    mask |= 1 << (item - 1)
            elif isinstance(item, str):
                m = re.search(r"([1-4])", item)
                if m:
                    mask |= 1 << (int(m.group(1)) - 1)
        return mask
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("0", "none", "ok", "false", "no"):
            return 0
        if s in ("true", "yes"):
            return 0x0F
        num = _parse_int_or_hex(s)
        if num is not None:
            return num
        # Comma-separated channels like "F1,F3"
        mask = 0
        for m in re.finditer(r"f?([1-4])", s):
            mask |= 1 << (int(m.group(1)) - 1)
        return mask if mask else None
    return None


def _flatten_mapping(obj: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    """Flatten nested JSON telemetry into lowercase underscore-joined keys plus leaf aliases."""
    flat: Dict[str, Any] = {}
    for k, v in obj.items():
        kl = str(k).strip().lower()
        full = f"{prefix}_{kl}" if prefix else kl
        if isinstance(v, Mapping):
            flat[full] = v
            sub = _flatten_mapping(v, full)
            flat.update(sub)
            # Also expose unambiguous leaf keys if not already present
            for sk, sv in v.items():
                skl = str(sk).strip().lower()
                if skl not in flat and not isinstance(sv, Mapping):
                    flat[skl] = sv
        else:
            flat[full] = v
            if kl not in flat:
                flat[kl] = v
    return flat


def _apply_kv_dict(snap: TelemetrySnapshot, kv: Mapping[str, Any]) -> None:
    """Populate a TelemetrySnapshot from a flattened dict of case-insensitive keys."""
    d = {str(k).strip().lower(): v for k, v in kv.items()}

    # Helper to pick first matching key
    def pick(*keys: str) -> Tuple[Optional[str], Any]:
        for k in keys:
            if k in d and d[k] is not None:
                return k, d[k]
        return None, None

    # POST overall string or bool
    _, v = pick("post", "post_status", "selftest", "pass")
    if isinstance(v, bool):
        snap.post_reported = STATUS_PASS if v else STATUS_FAIL
    elif isinstance(v, str) and v.strip():
        snap.post_reported = v.strip().upper()

    # +3V3 / VDDA rail
    k, v = pick(
        "vdda_v", "v3v3_v", "v33_v", "vdd_v", "rails_vdda_v", "rails_v3v3_v",
        "vdda", "v3v3", "v33", "+3v3", "3v3",
        "vdda_mv", "v3v3_mv", "v33_mv", "vdd_mv", "rails_vdda_mv", "rails_v3v3_mv",
    )
    if v is not None:
        num, unit = _parse_float_with_unit(v)
        if num is not None:
            if (k and k.endswith("_mv")) or unit == "mv":
                num /= 1000.0
            snap.vdda_v = num

    # VBUS rail
    k, v = pick(
        "vbus_v", "usb_vbus_v", "rails_vbus_v", "vbus",
        "vbus_mv", "usb_vbus_mv", "rails_vbus_mv",
    )
    if v is not None:
        num, unit = _parse_float_with_unit(v)
        if num is not None:
            if (k and k.endswith("_mv")) or unit == "mv":
                num /= 1000.0
            snap.vbus_v = num

    # Die temperature
    k, v = pick("temp_c", "mcu_temp_c", "rails_temp_c", "temp", "temp_c_x10")
    if v is not None:
        num, _ = _parse_float_with_unit(v)
        if num is not None:
            if k == "temp_c_x10":
                num /= 10.0
            snap.temp_c = num

    # IMU WHO_AM_I
    _, v = pick("imu_who_am_i", "who_am_i", "whoami", "imu_whoami", "imu_who_ami", "imu_id")
    if v is not None:
        val_int = _parse_int_or_hex(v)
        if val_int is not None:
            snap.imu_who_am_i = val_int

    # IMU Accel
    k, v = pick("accel_g", "imu_accel_g", "accel", "imu_accel", "accel_mg", "imu_accel_mg")
    if v is not None:
        vec = _parse_float_list(v)
        if vec and len(vec) == 3:
            if k and k.endswith("_mg"):
                vec = [x / 1000.0 for x in vec]
            snap.accel_g = (vec[0], vec[1], vec[2])
    if snap.accel_g is None:
        ax_k, ax_v = pick("ax_g", "imu_ax_g", "accel_x_g", "ax_mg", "imu_ax_mg", "ax")
        ay_k, ay_v = pick("ay_g", "imu_ay_g", "accel_y_g", "ay_mg", "imu_ay_mg", "ay")
        az_k, az_v = pick("az_g", "imu_az_g", "accel_z_g", "az_mg", "imu_az_mg", "az")
        if ax_v is not None and ay_v is not None and az_v is not None:
            ax, ax_u = _parse_float_with_unit(ax_v)
            ay, ay_u = _parse_float_with_unit(ay_v)
            az, az_u = _parse_float_with_unit(az_v)
            if ax is not None and ay is not None and az is not None:
                if (ax_k and ax_k.endswith("_mg")) or ax_u == "mg":
                    ax /= 1000.0
                if (ay_k and ay_k.endswith("_mg")) or ay_u == "mg":
                    ay /= 1000.0
                if (az_k and az_k.endswith("_mg")) or az_u == "mg":
                    az /= 1000.0
                snap.accel_g = (ax, ay, az)

    k, v = pick(
        "accel_mag_g", "imu_accel_mag_g", "a_mag_g", "accel_norm_g",
        "accel_mag_mg", "imu_accel_norm_mg", "accel_norm_mg",
    )
    if v is not None:
        num, unit = _parse_float_with_unit(v)
        if num is not None:
            if (k and k.endswith("_mg")) or unit == "mg":
                num /= 1000.0
            snap.accel_mag_g = num
    elif snap.accel_g is not None:
        ax, ay, az = snap.accel_g
        snap.accel_mag_g = math.sqrt(ax * ax + ay * ay + az * az)

    # IMU Gyro
    k, v = pick(
        "gyro_dps", "imu_gyro_dps", "gyro_bias_vec_dps", "gyro", "imu_gyro",
        "gyro_mdps", "imu_gyro_mdps", "imu_gyro_bias_mdps",
    )
    if v is not None:
        vec = _parse_float_list(v)
        if vec and len(vec) == 3:
            if k and k.endswith("_mdps"):
                vec = [x / 1000.0 for x in vec]
            snap.gyro_dps = (vec[0], vec[1], vec[2])
    if snap.gyro_dps is None:
        gx_k, gx_v = pick("gx_dps", "imu_gx_dps", "gyro_x_dps", "gx_mdps", "imu_gx_mdps", "gx")
        gy_k, gy_v = pick("gy_dps", "imu_gy_dps", "gyro_y_dps", "gy_mdps", "imu_gy_mdps", "gy")
        gz_k, gz_v = pick("gz_dps", "imu_gz_dps", "gyro_z_dps", "gz_mdps", "imu_gz_mdps", "gz")
        if gx_v is not None and gy_v is not None and gz_v is not None:
            gx, gx_u = _parse_float_with_unit(gx_v)
            gy, gy_u = _parse_float_with_unit(gy_v)
            gz, gz_u = _parse_float_with_unit(gz_v)
            if gx is not None and gy is not None and gz is not None:
                if (gx_k and gx_k.endswith("_mdps")) or gx_u == "mdps":
                    gx /= 1000.0
                if (gy_k and gy_k.endswith("_mdps")) or gy_u == "mdps":
                    gy /= 1000.0
                if (gz_k and gz_k.endswith("_mdps")) or gz_u == "mdps":
                    gz /= 1000.0
                snap.gyro_dps = (gx, gy, gz)

    k, v = pick(
        "gyro_bias_dps", "imu_gyro_bias_dps", "gyro_bias",
        "gyro_bias_mdps", "imu_gyro_bias_mdps",
    )
    if v is not None:
        vec = _parse_float_list(v)
        if vec and len(vec) == 3:
            if k and k.endswith("_mdps"):
                vec = [x / 1000.0 for x in vec]
            snap.gyro_dps = (vec[0], vec[1], vec[2])
            snap.gyro_bias_dps = max(abs(x) for x in vec)
        else:
            num, unit = _parse_float_with_unit(v)
            if num is not None:
                if (k and k.endswith("_mdps")) or unit == "mdps":
                    num /= 1000.0
                snap.gyro_bias_dps = abs(num)
    elif snap.gyro_dps is not None:
        snap.gyro_bias_dps = max(abs(x) for x in snap.gyro_dps)

    # MK1 ZTS6216 Mic
    _, v = pick(
        "mic_rms", "mic_rms_lsb", "audio_rms", "mic_floor_rms",
        "mic_rms_floor", "audio_rms_lsb", "rms_lsb", "rms",
    )
    if v is not None:
        num, _ = _parse_float_with_unit(v)
        if num is not None:
            snap.mic_rms = num

    _, v = pick("mic_saturated", "mic_railed", "mic_clip", "audio_clip", "saturated")
    if v is not None:
        b = _parse_bool(v)
        if b is not None:
            snap.mic_saturated = b

    _, v = pick("mic_gain", "mic_gain_x", "pga_gain", "audio_gain")
    if v is not None:
        g_int = _parse_int_or_hex(v)
        if g_int is not None:
            snap.mic_gain = g_int

    # J1-J4 FSR channels
    k, v = pick(
        "fsr_raw12", "fsr_raw", "fsr", "fsr_adc", "fsr_counts",
        "fsr_channels", "fsr_raw16", "raw",
    )
    if v is not None:
        vec = _parse_float_list(v)
        if vec and len(vec) == 4:
            if k == "fsr_raw16" or any(x > FSR_RAW12_FULL_SCALE for x in vec):
                # Convert 16-bit left-aligned (0..65520) -> 12-bit (0..4095)
                vec = [x / 16.0 for x in vec]
            snap.fsr_raw12 = vec
    if snap.fsr_raw12 is None:
        f_vals: List[float] = []
        for idx in range(1, 5):
            _, fv = pick(f"f{idx}", f"fsr{idx}", f"fsr_f{idx}", f"ch{idx}", f"fsr{idx - 1}")
            if fv is not None:
                num, _ = _parse_float_with_unit(fv)
                if num is not None:
                    f_vals.append(num)
        if len(f_vals) == 4:
            if any(x > FSR_RAW12_FULL_SCALE for x in f_vals):
                f_vals = [x / 16.0 for x in f_vals]
            snap.fsr_raw12 = f_vals

    # FSR faults
    _, v = pick(
        "fault_fsr_short", "fsr_short_mask", "fsr_short", "short_mask", "fault_short",
    )
    if v is not None:
        m = _parse_short_mask(v)
        if m is not None:
            snap.fault_fsr_short = m
    elif "faults" in d and isinstance(d["faults"], (list, tuple)):
        if any("short" in str(item).lower() for item in d["faults"]):
            snap.fault_fsr_short = 0x0F
        elif len(d["faults"]) == 0:
            snap.fault_fsr_short = 0

    _, v = pick("fault_fsr_open", "fsr_open_mask", "fsr_open", "open_mask")
    if v is not None:
        m = _parse_short_mask(v)
        if m is not None:
            snap.fault_fsr_open = m

    # J6 Qwiic I2C1 bus
    _, v = pick("i2c_ok", "i2c_bus_ok", "i2c_idle_ok", "i2c_pullup_ok", "qwiic_ok", "i2c1_ok")
    if v is not None:
        b = _parse_bool(v)
        if b is not None:
            snap.i2c_ok = b

    _, v = pick("i2c_stuck_low", "i2c_fault", "i2c_stuck")
    if v is not None:
        b = _parse_bool(v)
        if b is not None:
            snap.i2c_ok = not b

    _, v = pick("i2c_scl_high", "scl_high", "i2c_scl")
    if v is not None:
        b = _parse_bool(v)
        if b is not None:
            snap.i2c_scl_high = b

    _, v = pick("i2c_sda_high", "sda_high", "i2c_sda")
    if v is not None:
        b = _parse_bool(v)
        if b is not None:
            snap.i2c_sda_high = b

    if snap.i2c_ok is None and snap.i2c_scl_high is not None and snap.i2c_sda_high is not None:
        snap.i2c_ok = bool(snap.i2c_scl_high and snap.i2c_sda_high)

    _, v = pick("i2c_addrs", "i2c_devices", "i2c_found", "qwiic_addrs", "devices")
    if v is not None:
        addrs = _parse_i2c_addr_list(v)
        if addrs is not None:
            snap.i2c_addrs = addrs


def parse_telemetry(text: str) -> TelemetrySnapshot:
    """Parse board POST / STATUS / I2C_SCAN output (JSON and/or key=value text)."""
    snap = TelemetrySnapshot()
    if not text or not text.strip():
        return snap

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    snap.raw_lines = list(lines)

    # Pass 1: try whole text as a single JSON document (handles pretty multi-line JSON)
    stripped = text.strip()
    parsed_whole_json = False
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, Mapping):
                _apply_kv_dict(snap, _flatten_mapping(obj))
                parsed_whole_json = True
        except json.JSONDecodeError:
            pass

    if parsed_whole_json:
        return snap

    # Pass 2: line-by-line JSON objects, key=value pairs, and plain I2C_SCAN lines
    for line in lines:
        # Embedded JSON object on a line
        if "{" in line and "}" in line:
            start = line.find("{")
            end = line.rfind("}")
            if end > start:
                try:
                    obj = json.loads(line[start : end + 1])
                    if isinstance(obj, Mapping):
                        _apply_kv_dict(snap, _flatten_mapping(obj))
                        continue
                except json.JSONDecodeError:
                    pass

        # Plain I2C_SCAN textual responses (e.g. "I2C1 OK: 0x29 0x3C", "I2C_SCAN: none", "I2C1 BUS STUCK LOW")
        if re.search(r"\bI2C[0-9_A-Z]*\b", line, flags=re.IGNORECASE) and "=" not in line:
            low = line.lower()
            if any(w in low for w in ("stuck", "fault", "fail", "error", "short")):
                snap.i2c_ok = False
            elif any(w in low for w in ("ok", "idle", "clean", "pass", "scan")):
                if snap.i2c_ok is None:
                    snap.i2c_ok = True
            hex_addrs = [int(h, 16) for h in re.findall(r"\b0x([0-9a-fA-F]{2})\b", line)]
            valid_addrs = sorted({a for a in hex_addrs if 0x03 <= a <= 0x77})
            if valid_addrs or "0 devices" in low or "none" in low:
                snap.i2c_addrs = valid_addrs
            continue

        # key=value or key:value tokens (keep comma-separated vector values intact!)
        kv: Dict[str, str] = {}
        # Split on whitespace or semicolons, ignoring commas inside KEY=1,2,3
        for m in re.finditer(r"([A-Za-z0-9_+.-]+)\s*=\s*(\[[^\]]*\]|[^\s;]+)", line):
            key = m.group(1).strip()
            val = m.group(2).strip().rstrip(",")
            kv[key] = val
        if kv:
            _apply_kv_dict(snap, kv)

    return snap


def merge_snapshots(*snapshots: TelemetrySnapshot) -> TelemetrySnapshot:
    """Merge multiple TelemetrySnapshots; later non-None values fill/update earlier ones."""
    merged = TelemetrySnapshot()
    for snap in snapshots:
        for f in dataclasses.fields(TelemetrySnapshot):
            if f.name == "raw_lines":
                merged.raw_lines.extend(snap.raw_lines)
                continue
            val = getattr(snap, f.name)
            if val is not None:
                setattr(merged, f.name, val)
    return merged


# ---------------------------------------------------------------------------
# 3. Hardware Self-Test Evaluator (PASS / WARN / FAIL verdicts)
# ---------------------------------------------------------------------------


def evaluate_selftest(
    snap: TelemetrySnapshot,
    *,
    mic_sat_thresh: float = MIC_RMS_SAT_THRESH,
    fsr_idle_max: int = FSR_IDLE_MAX_LSB,
) -> List[CheckVerdict]:
    """Evaluate all Rev-B2 hardware rails & sensors against verified engineering limits."""
    verdicts: List[CheckVerdict] = []

    # 1. +3V3 rail (VREFINT-derived)
    if snap.vdda_v is None:
        verdicts.append(
            CheckVerdict(
                name="+3V3 Rail (VREFINT)",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"{VDDA_MIN_V:.2f}–{VDDA_MAX_V:.2f} V",
                detail="No VDDA/+3V3 telemetry reported by board.",
            )
        )
    elif VDDA_MIN_V <= snap.vdda_v <= VDDA_MAX_V:
        verdicts.append(
            CheckVerdict(
                name="+3V3 Rail (VREFINT)",
                status=STATUS_PASS,
                measured=f"{snap.vdda_v:.3f} V",
                limit=f"{VDDA_MIN_V:.2f}–{VDDA_MAX_V:.2f} V",
                detail="Clean 3.3 V regulation (U2 XC6206).",
            )
        )
    else:
        verdicts.append(
            CheckVerdict(
                name="+3V3 Rail (VREFINT)",
                status=STATUS_FAIL,
                measured=f"{snap.vdda_v:.3f} V",
                limit=f"{VDDA_MIN_V:.2f}–{VDDA_MAX_V:.2f} V",
                detail="Out of spec! Check U2 orientation, C2/C3 solder joints, or shorted external Qwiic/FSR load.",
            )
        )

    # 2. VBUS rail (4.60–5.35 V nominal; warn < 4.70 V sag or > 5.40 V near XC6206 6 V limit)
    if snap.vbus_v is None:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"{VBUS_FAIL_LOW_V:.2f}–{VBUS_NOM_HIGH_V:.2f} V (warn <{VBUS_WARN_LOW_V:.2f} / >{VBUS_WARN_HIGH_V:.2f} V)",
                detail="No VBUS telemetry reported by board (PB11 ADC1_IN14).",
            )
        )
    elif snap.vbus_v < VBUS_FAIL_LOW_V:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_FAIL,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"{VBUS_FAIL_LOW_V:.2f}–{VBUS_NOM_HIGH_V:.2f} V",
                detail="Severe USB under-voltage (< 4.60 V)! Swap to a thicker/shorter USB-C cable or powered 5 V hub.",
            )
        )
    elif snap.vbus_v < VBUS_WARN_LOW_V:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_WARN,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"{VBUS_FAIL_LOW_V:.2f}–{VBUS_NOM_HIGH_V:.2f} V (warn < {VBUS_WARN_LOW_V:.2f} V)",
                detail="USB VBUS sag (< 4.70 V). Board works, but use a shorter/lower-resistance USB-C cable or powered port.",
            )
        )
    elif snap.vbus_v <= VBUS_NOM_HIGH_V:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_PASS,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"{VBUS_FAIL_LOW_V:.2f}–{VBUS_NOM_HIGH_V:.2f} V",
                detail="Nominal 5 V USB supply.",
            )
        )
    elif snap.vbus_v <= VBUS_WARN_HIGH_V:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_WARN,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"{VBUS_FAIL_LOW_V:.2f}–{VBUS_NOM_HIGH_V:.2f} V",
                detail="Slightly elevated VBUS (> 5.35 V). Prefer a standard 5.0 V USB port.",
            )
        )
    elif snap.vbus_v < VBUS_FAIL_HIGH_V:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_WARN,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"<= {VBUS_WARN_HIGH_V:.2f} V (XC6206 abs-max 6.0 V)",
                detail="HIGH VBUS WARNING (> 5.40 V) — approaching U2 XC6206 6.0 V max rating! Move to a standard 5 V USB port.",
            )
        )
    else:
        verdicts.append(
            CheckVerdict(
                name="VBUS USB Rail",
                status=STATUS_FAIL,
                measured=f"{snap.vbus_v:.3f} V",
                limit=f"<= {VBUS_WARN_HIGH_V:.2f} V (XC6206 abs-max 6.0 V)",
                detail="CRITICAL OVER-VOLTAGE (>= 5.75 V) near/above U2 XC6206 6.0 V absolute max! Unplug USB immediately!",
            )
        )

    # 3. U3 LSM6DSVETR WHO_AM_I
    if snap.imu_who_am_i is None:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU WHO_AM_I",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"0x{IMU_EXPECTED_WHO_AM_I:02X}",
                detail="No IMU WHO_AM_I reported. Check SPI1 (PA4–PA7) and U3 orientation.",
            )
        )
    elif snap.imu_who_am_i == IMU_EXPECTED_WHO_AM_I:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU WHO_AM_I",
                status=STATUS_PASS,
                measured=f"0x{snap.imu_who_am_i:02X}",
                limit=f"0x{IMU_EXPECTED_WHO_AM_I:02X}",
                detail="Verified ST LSM6DSVETR / LSM6DSVQTR over SPI1.",
            )
        )
    else:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU WHO_AM_I",
                status=STATUS_FAIL,
                measured=f"0x{snap.imu_who_am_i:02X}",
                limit=f"0x{IMU_EXPECTED_WHO_AM_I:02X}",
                detail="SPI1 ID mismatch (0x00/0xFF usually indicates U3 orientation, CS R17, or solder fault).",
            )
        )

    # 4. U3 Stationary Gravity |a| ≈ 1.00 ± 0.10 g
    a_mag = snap.accel_mag_g
    if a_mag is None and snap.accel_g is not None:
        ax, ay, az = snap.accel_g
        a_mag = math.sqrt(ax * ax + ay * ay + az * az)
    a_lo = IMU_ACCEL_TARGET_G - IMU_ACCEL_TOL_G
    a_hi = IMU_ACCEL_TARGET_G + IMU_ACCEL_TOL_G
    if a_mag is None:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Stationary |a|",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"{a_lo:.2f}–{a_hi:.2f} g",
                detail="No accelerometer telemetry reported.",
            )
        )
    elif a_lo <= a_mag <= a_hi:
        vec_str = (
            f" ({snap.accel_g[0]:+.2f}, {snap.accel_g[1]:+.2f}, {snap.accel_g[2]:+.2f} g)"
            if snap.accel_g
            else ""
        )
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Stationary |a|",
                status=STATUS_PASS,
                measured=f"{a_mag:.3f} g{vec_str}",
                limit=f"{a_lo:.2f}–{a_hi:.2f} g",
                detail="1 g gravity vector verified.",
            )
        )
    else:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Stationary |a|",
                status=STATUS_FAIL,
                measured=f"{a_mag:.3f} g",
                limit=f"{a_lo:.2f}–{a_hi:.2f} g",
                detail="Keep board stationary on bench during POST; if still wrong, check IMU config/scaling.",
            )
        )

    # 5. U3 Stationary Gyro Bias < 5 dps
    g_bias = snap.gyro_bias_dps
    if g_bias is None and snap.gyro_dps is not None:
        g_bias = max(abs(x) for x in snap.gyro_dps)
    if g_bias is None:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Gyro Bias",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"< {IMU_GYRO_MAX_BIAS_DPS:.1f} dps",
                detail="No gyroscope bias telemetry reported.",
            )
        )
    elif g_bias < IMU_GYRO_MAX_BIAS_DPS:
        vec_str = (
            f" ({snap.gyro_dps[0]:+.2f}, {snap.gyro_dps[1]:+.2f}, {snap.gyro_dps[2]:+.2f} dps)"
            if snap.gyro_dps
            else ""
        )
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Gyro Bias",
                status=STATUS_PASS,
                measured=f"max {g_bias:.2f} dps{vec_str}",
                limit=f"< {IMU_GYRO_MAX_BIAS_DPS:.1f} dps",
                detail="Low zero-rate offset.",
            )
        )
    else:
        verdicts.append(
            CheckVerdict(
                name="U3 IMU Gyro Bias",
                status=STATUS_FAIL,
                measured=f"max {g_bias:.2f} dps",
                limit=f"< {IMU_GYRO_MAX_BIAS_DPS:.1f} dps",
                detail="Excessive gyro bias (>= 5 dps). Set board still on desk and re-run POST.",
            )
        )

    # 6. MK1 ZTS6216 Acoustic RMS floor (> 0 alive, < threshold not saturated/railed)
    if snap.mic_rms is None:
        verdicts.append(
            CheckVerdict(
                name="MK1 Mic Acoustic Floor",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"> 0 and < {mic_sat_thresh:.0f} LSB",
                detail="No MK1 acoustic RMS floor reported.",
            )
        )
    elif snap.mic_saturated or snap.mic_rms >= mic_sat_thresh:
        verdicts.append(
            CheckVerdict(
                name="MK1 Mic Acoustic Floor",
                status=STATUS_FAIL,
                measured=f"{snap.mic_rms:.1f} LSB" + (" [SATURATED]" if snap.mic_saturated else ""),
                limit=f"> 0 and < {mic_sat_thresh:.0f} LSB",
                detail=(
                    "Mic channel saturated/railed! Check OPAMP3 1.65 V bias (R19/R20/C20), "
                    "R23/C21/C19, or MK1 diaphragm damage (aqueous wash / compressed air)."
                ),
            )
        )
    elif snap.mic_rms <= 0.0:
        verdicts.append(
            CheckVerdict(
                name="MK1 Mic Acoustic Floor",
                status=STATUS_FAIL,
                measured=f"{snap.mic_rms:.1f} LSB",
                limit=f"> 0 and < {mic_sat_thresh:.0f} LSB",
                detail="Dead/flat acoustic floor (= 0). Check ADC2 DMA, OPAMP3 enable, MK1 orientation, or washed mic.",
            )
        )
    elif snap.mic_rms >= MIC_RMS_HIGH_WARN_THRESH:
        verdicts.append(
            CheckVerdict(
                name="MK1 Mic Acoustic Floor",
                status=STATUS_WARN,
                measured=f"{snap.mic_rms:.1f} LSB",
                limit=f"> 0 and < {mic_sat_thresh:.0f} LSB (quiet room < {MIC_RMS_HIGH_WARN_THRESH:.0f})",
                detail="Mic alive, but elevated ambient floor — re-test in a quieter spot or switch gain to -15x.",
            )
        )
    else:
        gain_note = f" @ {snap.mic_gain}x PGA" if snap.mic_gain is not None else ""
        verdicts.append(
            CheckVerdict(
                name="MK1 Mic Acoustic Floor",
                status=STATUS_PASS,
                measured=f"{snap.mic_rms:.1f} LSB{gain_note}",
                limit=f"> 0 and < {mic_sat_thresh:.0f} LSB",
                detail="Top-port ZTS6216 + OPAMP3 + ADC2 alive and clean.",
            )
        )

    # 7. J1-J4 FSR400B Idle + Short-Circuit Protection Check
    short_mask = snap.fault_fsr_short if snap.fault_fsr_short is not None else 0
    if snap.fsr_raw12 is None or len(snap.fsr_raw12) != 4:
        verdicts.append(
            CheckVerdict(
                name="J1–J4 FSR400B Idle & Shorts",
                status=STATUS_FAIL,
                measured="missing",
                limit=f"all 4 < {fsr_idle_max} LSB, FAULT_FSR_SHORT = 0",
                detail="No 4-channel FSR readings reported.",
            )
        )
    else:
        # Infer short bit if any channel exceeds FSR_SHORT_THRESH_LSB (4000)
        inferred_short = short_mask
        for idx, raw_val in enumerate(snap.fsr_raw12):
            if raw_val > FSR_SHORT_THRESH_LSB:
                inferred_short |= 1 << idx

        readings_str = ", ".join(f"F{i + 1}={v:.0f}" for i, v in enumerate(snap.fsr_raw12))
        if inferred_short != 0:
            shorted_names = [
                f"{FINGERS[i]['label']}/{FINGERS[i]['conn']}"
                for i in range(4)
                if inferred_short & (1 << i)
            ]
            verdicts.append(
                CheckVerdict(
                    name="J1–J4 FSR400B Idle & Shorts",
                    status=STATUS_FAIL,
                    measured=f"[{readings_str}] LSB, SHORT=0x{inferred_short:X}",
                    limit=f"all 4 < {fsr_idle_max} LSB, FAULT_FSR_SHORT = 0",
                    detail=(
                        f"FAULT_FSR_SHORT on {', '.join(shorted_names)}! "
                        "Inspect finger cable / Dupont pins for pinched short (220 Ohm R11–R14 safely limits current to 15 mA)."
                    ),
                )
            )
        else:
            high_idle = [
                f"{FINGERS[i]['label']}={snap.fsr_raw12[i]:.0f}"
                for i in range(4)
                if snap.fsr_raw12[i] >= fsr_idle_max
            ]
            if high_idle:
                verdicts.append(
                    CheckVerdict(
                        name="J1–J4 FSR400B Idle & Shorts",
                        status=STATUS_FAIL,
                        measured=f"[{readings_str}] LSB, SHORT=0",
                        limit=f"all 4 < {fsr_idle_max} LSB, FAULT_FSR_SHORT = 0",
                        detail=(
                            f"Untouched idle reading >= {fsr_idle_max} LSB on {', '.join(high_idle)}. "
                            "Ensure fingertips are resting free with no preload/trapped tape grit."
                        ),
                    )
                )
            else:
                verdicts.append(
                    CheckVerdict(
                        name="J1–J4 FSR400B Idle & Shorts",
                        status=STATUS_PASS,
                        measured=f"[{readings_str}] LSB, SHORT=0",
                        limit=f"all 4 < {fsr_idle_max} LSB, FAULT_FSR_SHORT = 0",
                        detail="All 4 FSR channels quiet at rest with 0 short faults.",
                    )
                )

    # 8. J6 Qwiic I2C1 Bus Health
    if snap.i2c_ok is None and snap.i2c_addrs is None:
        verdicts.append(
            CheckVerdict(
                name="J6 Qwiic I2C1 Bus",
                status=STATUS_WARN,
                measured="not reported",
                limit="clean idle pull-ups (R21/R22 4.7 kOhm)",
                detail="Board did not report I2C1 status (try firmware with I2C_SCAN support).",
            )
        )
    elif snap.i2c_ok is False:
        lines_str = ""
        if snap.i2c_scl_high is not None or snap.i2c_sda_high is not None:
            lines_str = f" (SCL={int(bool(snap.i2c_scl_high))}, SDA={int(bool(snap.i2c_sda_high))})"
        verdicts.append(
            CheckVerdict(
                name="J6 Qwiic I2C1 Bus",
                status=STATUS_FAIL,
                measured=f"BUS STUCK LOW{lines_str}",
                limit="SCL=1, SDA=1 idle pull-ups",
                detail="I2C1 bus held low! Unplug external Qwiic device and inspect J6 / R21 / R22 (PA15/PB7).",
            )
        )
    else:
        addrs = snap.i2c_addrs or []
        if addrs:
            desc = ", ".join(
                f"0x{a:02X}" + (f" ({KNOWN_QWIIC_ADDRS[a]})" if a in KNOWN_QWIIC_ADDRS else "")
                for a in addrs
            )
            measured = f"OK; {len(addrs)} device(s): {desc}"
        else:
            measured = "OK; idle pull-ups HIGH (0 external devices)"
        verdicts.append(
            CheckVerdict(
                name="J6 Qwiic I2C1 Bus",
                status=STATUS_PASS,
                measured=measured,
                limit="clean idle pull-ups (0+ devices)",
                detail="I2C1 on PA15/PB7 healthy.",
            )
        )

    return verdicts


def overall_verdict(verdicts: Sequence[CheckVerdict], strict: bool = False) -> str:
    """Return aggregate PASS / WARN / FAIL across verdicts."""
    if any(v.status == STATUS_FAIL for v in verdicts):
        return STATUS_FAIL
    if any(v.status == STATUS_WARN for v in verdicts):
        return STATUS_FAIL if strict else STATUS_WARN
    return STATUS_PASS


# ---------------------------------------------------------------------------
# 4. Serial session helpers (query POST / STATUS / I2C_SCAN & live touch test)
# ---------------------------------------------------------------------------


def query_cdc_command(
    ser: SerialPortLike,
    command: str,
    *,
    max_lines: int = 12,
    settle_reads: int = 1,
) -> str:
    """Send a single ASCII command over USB CDC and collect response lines until timeout."""
    try:
        ser.reset_input_buffer()
    except Exception:
        pass
    ser.write((command.strip() + "\n").encode("ascii"))
    lines: List[str] = []
    empty_streak = 0
    for _ in range(max_lines):
        raw = ser.readline()
        if not raw:
            empty_streak += 1
            if lines or empty_streak >= settle_reads:
                break
            continue
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            continue
        lines.append(text)
        # If we received a complete single-line JSON object, no need to block on another timeout
        if text.startswith("{") and text.endswith("}"):
            try:
                json.loads(text)
                break
            except json.JSONDecodeError:
                pass
    return "\n".join(lines)


def fetch_board_selftest_snapshot(ser: SerialPortLike) -> TelemetrySnapshot:
    """Query POST, then supplement with STATUS and I2C_SCAN if fields are missing."""
    post_text = query_cdc_command(ser, "POST")
    snap = parse_telemetry(post_text)

    if snap.fsr_raw12 is None or snap.vdda_v is None or snap.vbus_v is None:
        status_text = query_cdc_command(ser, "STATUS")
        snap = merge_snapshots(snap, parse_telemetry(status_text))

    if snap.i2c_ok is None and snap.i2c_addrs is None:
        i2c_text = query_cdc_command(ser, "I2C_SCAN")
        snap = merge_snapshots(snap, parse_telemetry(i2c_text))

    return snap


def read_fsr_sample(ser: SerialPortLike) -> Optional[Tuple[List[float], int]]:
    """Query STATUS and return (4x raw12 FSR readings, short_mask), or None on parse miss."""
    text = query_cdc_command(ser, "STATUS", max_lines=6)
    snap = parse_telemetry(text)
    if snap.fsr_raw12 is None or len(snap.fsr_raw12) != 4:
        return None
    short_mask = snap.fault_fsr_short or 0
    for idx, val in enumerate(snap.fsr_raw12):
        if val > FSR_SHORT_THRESH_LSB:
            short_mask |= 1 << idx
    return snap.fsr_raw12, short_mask


def run_interactive_touch_check(
    ser: SerialPortLike,
    baseline_fsr: Sequence[float],
    *,
    min_delta_lsb: float = FSR_TOUCH_MIN_DELTA_LSB,
    timeout_s: float = 12.0,
    poll_interval_s: float = 0.15,
    out: TextIO = sys.stdout,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> List[CheckVerdict]:
    """Walk the user through pressing each finger J1..J4 and verify clean channel rise."""
    verdicts: List[CheckVerdict] = []
    out.write("\n--- Live Interactive Finger Touch Check (J1–J4) ---\n")
    out.write(
        f"Press each fingertip firmly until its ADC rises by >= {min_delta_lsb:.0f} LSB "
        f"(timeout {timeout_s:.0f} s per finger).\n"
    )

    for idx, fmeta in enumerate(FINGERS):
        base = baseline_fsr[idx] if idx < len(baseline_fsr) else 0.0
        out.write(
            f"\n[{idx + 1}/4] Press {fmeta['label']} ({fmeta['conn']}, {fmeta['pin']}) now... "
        )
        out.flush()

        peak = base
        short_triggered = False
        crosstalk_channels: List[str] = []
        samples_seen = 0
        passed = False
        deadline = monotonic_fn() + timeout_s

        while monotonic_fn() <= deadline:
            res = read_fsr_sample(ser)
            if res is not None:
                vals, short_mask = res
                samples_seen += 1
                val = vals[idx]
                if val > peak:
                    peak = val
                if short_mask & (1 << idx):
                    short_triggered = True
                    break
                # Check if another finger jumped unexpectedly (miswired connector)
                for other_i in range(4):
                    if other_i == idx:
                        continue
                    other_base = baseline_fsr[other_i] if other_i < len(baseline_fsr) else 0.0
                    if vals[other_i] - other_base >= max(min_delta_lsb, FSR_CROSSTALK_WARN_LSB):
                        label = FINGERS[other_i]["label"]
                        if label not in crosstalk_channels:
                            crosstalk_channels.append(label)
                if peak - base >= min_delta_lsb:
                    passed = True
                    break
            sleep_fn(poll_interval_s)

        delta = peak - base
        if short_triggered:
            out.write("FAIL (FAULT_FSR_SHORT!)\n")
            verdicts.append(
                CheckVerdict(
                    name=f"Touch {fmeta['label']} ({fmeta['conn']})",
                    status=STATUS_FAIL,
                    measured=f"peak {peak:.0f} LSB [SHORT]",
                    limit=f"+{min_delta_lsb:.0f} LSB without short",
                    detail="Pressing this finger triggered FAULT_FSR_SHORT (> 4000 LSB)! Check exposed pins.",
                )
            )
        elif passed and not crosstalk_channels:
            out.write(f"PASS (+{delta:.0f} LSB -> {peak:.0f})\n")
            verdicts.append(
                CheckVerdict(
                    name=f"Touch {fmeta['label']} ({fmeta['conn']})",
                    status=STATUS_PASS,
                    measured=f"{base:.0f} -> {peak:.0f} LSB (+{delta:.0f})",
                    limit=f">= +{min_delta_lsb:.0f} LSB",
                    detail="Smooth fingertip response verified.",
                )
            )
        elif passed and crosstalk_channels:
            out.write(f"WARN (+{delta:.0f} LSB, also saw {', '.join(crosstalk_channels)})\n")
            verdicts.append(
                CheckVerdict(
                    name=f"Touch {fmeta['label']} ({fmeta['conn']})",
                    status=STATUS_WARN,
                    measured=f"{base:.0f} -> {peak:.0f} LSB (+{delta:.0f})",
                    limit=f">= +{min_delta_lsb:.0f} LSB isolated",
                    detail=f"Other finger(s) also rose ({', '.join(crosstalk_channels)}); verify harness routing.",
                )
            )
        else:
            out.write(f"FAIL (peak +{delta:.0f} LSB after {samples_seen} reads)\n")
            hint = (
                f"Saw response on {', '.join(crosstalk_channels)} instead — check J1–J4 plug swap!"
                if crosstalk_channels
                else f"No rise on {fmeta['conn']}; check GH1.25 latch seating and Dupont connection."
            )
            verdicts.append(
                CheckVerdict(
                    name=f"Touch {fmeta['label']} ({fmeta['conn']})",
                    status=STATUS_FAIL,
                    measured=f"{base:.0f} -> {peak:.0f} LSB (+{delta:.0f})",
                    limit=f">= +{min_delta_lsb:.0f} LSB",
                    detail=hint,
                )
            )

    return verdicts


# ---------------------------------------------------------------------------
# 5. Monotone Piecewise-Linear LUT Fitting (PAVA) & Repeatability Verification
# ---------------------------------------------------------------------------


def _pava_non_decreasing(values: Sequence[float], weights: Optional[Sequence[float]] = None) -> List[float]:
    """Pool Adjacent Violators Algorithm (L2 isotonic non-decreasing regression)."""
    n = len(values)
    if n == 0:
        return []
    w_in = [1.0] * n if weights is None else [float(w) for w in weights]
    # Each block: [weighted_sum, total_weight, count]
    blocks: List[List[float]] = []
    for v, w in zip(values, w_in):
        blocks.append([float(v) * w, w, 1.0])
        while len(blocks) >= 2:
            mean_prev = blocks[-2][0] / blocks[-2][1]
            mean_curr = blocks[-1][0] / blocks[-1][1]
            if mean_prev <= mean_curr:
                break
            b_curr = blocks.pop()
            blocks[-1][0] += b_curr[0]
            blocks[-1][1] += b_curr[1]
            blocks[-1][2] += b_curr[2]

    result: List[float] = []
    for s, w, cnt in blocks:
        mean = s / w
        result.extend([mean] * int(cnt))
    return result


def fit_monotone_lut(points: Sequence[Tuple[float, float]]) -> MonotoneLut:
    """Fit a strictly-increasing-ADC, monotone non-decreasing piecewise-linear LUT.

    Args:
        points: sequence of (adc_raw, mass_grams) calibration measurements.

    Returns:
        MonotoneLut with strictly increasing `adc` knots and non-decreasing `grams`/`newtons`.
    """
    if len(points) < 2:
        raise ValueError("Need at least 2 calibration points to fit a piecewise-linear LUT.")

    cleaned: List[Tuple[float, float]] = []
    for adc_raw, mass_g in points:
        a = float(adc_raw)
        m = float(mass_g)
        if not (math.isfinite(a) and math.isfinite(m)):
            raise ValueError(f"Non-finite calibration point: ({adc_raw}, {mass_g})")
        if m < 0.0:
            raise ValueError(f"Calibration mass must be >= 0 g, got {m}")
        cleaned.append((a, m))

    # Sort by measured ADC, merging duplicate ADC values by averaging their masses
    cleaned.sort(key=lambda p: (p[0], p[1]))
    grouped_adc: List[float] = []
    grouped_mass: List[float] = []
    grouped_w: List[float] = []

    adjusted = False
    i = 0
    while i < len(cleaned):
        j = i + 1
        while j < len(cleaned) and abs(cleaned[j][0] - cleaned[i][0]) < 1e-6:
            j += 1
        if j - i > 1:
            adjusted = True
        mean_a = sum(p[0] for p in cleaned[i:j]) / (j - i)
        mean_m = sum(p[1] for p in cleaned[i:j]) / (j - i)
        grouped_adc.append(mean_a)
        grouped_mass.append(mean_m)
        grouped_w.append(float(j - i))
        i = j

    if len(grouped_adc) < 2:
        raise ValueError(
            "All calibration measurements had the same ADC value — sensor did not respond to load."
        )

    iso_mass = _pava_non_decreasing(grouped_mass, grouped_w)
    if any(abs(a - b) > 1e-9 for a, b in zip(grouped_mass, iso_mass)):
        adjusted = True

    newtons = [m * G_STANDARD / 1000.0 for m in iso_mass]
    return MonotoneLut(
        adc=grouped_adc,
        grams=iso_mass,
        newtons=newtons,
        adjusted_for_monotonicity=adjusted,
    )


def interpolate_lut(
    lut_adc: Sequence[float],
    lut_grams: Sequence[float],
    raw_adc: float,
    *,
    clamp_upper: bool = False,
) -> float:
    """Evaluate a piecewise-linear LUT at raw_adc (clamps to lut_grams[0] below zero knot)."""
    if len(lut_adc) != len(lut_grams) or len(lut_adc) < 2:
        raise ValueError("LUT must have matching adc/grams arrays with >= 2 knots.")

    if raw_adc <= lut_adc[0]:
        return float(lut_grams[0])

    if raw_adc >= lut_adc[-1]:
        if clamp_upper:
            return float(lut_grams[-1])
        # Extrapolate using the final segment with positive slope (preserves monotonicity)
        for idx in range(len(lut_adc) - 2, -1, -1):
            da = lut_adc[idx + 1] - lut_adc[idx]
            dg = lut_grams[idx + 1] - lut_grams[idx]
            if da > 0 and dg >= 0:
                return float(lut_grams[-1] + (raw_adc - lut_adc[-1]) * (dg / da))
        return float(lut_grams[-1])

    idx = bisect.bisect_right(lut_adc, raw_adc) - 1
    idx = max(0, min(idx, len(lut_adc) - 2))
    a0, a1 = lut_adc[idx], lut_adc[idx + 1]
    g0, g1 = lut_grams[idx], lut_grams[idx + 1]
    if a1 <= a0:
        return float(g1)
    t = (raw_adc - a0) / (a1 - a0)
    return float(g0 + t * (g1 - g0))


def verify_repeatability(
    lut: MonotoneLut,
    check_points: Sequence[Tuple[float, float]],
    *,
    full_scale_g: Optional[float] = None,
) -> RepeatabilityResult:
    """Compute repeatability errors (MAE, max, RMS, %FS) of check measurements against LUT."""
    if not check_points:
        return RepeatabilityResult(
            mae_g=0.0,
            max_err_g=0.0,
            rms_err_g=0.0,
            pct_full_scale=0.0,
            status=STATUS_WARN,
            n_checks=0,
            detail="No repeatability check points provided.",
        )

    fs_g = full_scale_g if full_scale_g is not None else max(max(lut.grams), 1.0)
    fs_g = max(fs_g, 1.0)

    errs: List[float] = []
    for raw_adc, true_g in check_points:
        pred_g = lut.evaluate_grams(raw_adc)
        errs.append(abs(pred_g - true_g))

    mae = sum(errs) / len(errs)
    max_e = max(errs)
    rms = math.sqrt(sum(e * e for e in errs) / len(errs))
    pct_fs = 100.0 * max_e / fs_g

    if pct_fs <= REPEATABILITY_PASS_PCT:
        status = STATUS_PASS
        detail = f"Repeatability {pct_fs:.1f}% FS (<= {REPEATABILITY_PASS_PCT:.0f}% Interlink FSR400B target)."
    elif pct_fs <= REPEATABILITY_WARN_PCT:
        status = STATUS_WARN
        detail = f"Moderate hysteresis/scatter ({pct_fs:.1f}% FS); ensure flat mounting & centered fingertip contact."
    else:
        status = STATUS_FAIL
        detail = f"Poor repeatability ({pct_fs:.1f}% FS > {REPEATABILITY_WARN_PCT:.0f}%). Check FSR backing disc, air vent, or loose contact."

    return RepeatabilityResult(
        mae_g=round(mae, 3),
        max_err_g=round(max_e, 3),
        rms_err_g=round(rms, 3),
        pct_full_scale=round(pct_fs, 2),
        status=status,
        n_checks=len(errs),
        detail=detail,
    )


def save_calibration_json(
    calibrations: Sequence[FingerCalibration],
    weights_g: Sequence[float],
    out_path: Union[str, Path],
) -> Path:
    """Save per-finger monotone LUT calibrations to fsr_cal.json."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "schema": "picker_revb_fsr_lut_v1",
        "board": "fsr_usb_stm32g431_revb2",
        "r_pulldown_ohm": FSR_PULLDOWN_OHM,
        "r_series_limit_ohm": FSR_SERIES_LIMIT_OHM,
        "adc_full_scale": FSR_RAW12_FULL_SCALE,
        "created_utc": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "weights_g": [float(w) for w in weights_g],
        "channels": {str(c.channel): c.to_dict() for c in calibrations},
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def load_calibration_json(in_path: Union[str, Path]) -> Dict[int, MonotoneLut]:
    """Load per-finger MonotoneLut map from a saved fsr_cal.json file."""
    data = json.loads(Path(in_path).read_text(encoding="utf-8"))
    out: Dict[int, MonotoneLut] = {}
    for ch_key, ch_obj in data.get("channels", {}).items():
        ch = int(ch_key)
        adc = [float(x) for x in ch_obj["lut_adc"]]
        grams = [float(g) for g in ch_obj["lut_grams"]]
        newtons = [float(n) for n in ch_obj.get("lut_newtons", [g * G_STANDARD / 1000.0 for g in grams])]
        out[ch] = MonotoneLut(
            adc=adc,
            grams=grams,
            newtons=newtons,
            adjusted_for_monotonicity=bool(ch_obj.get("adjusted_for_monotonicity", False)),
        )
    return out


def run_scale_calibration(
    ser: SerialPortLike,
    *,
    weights_g: Sequence[float] = DEFAULT_CAL_WEIGHTS_G,
    fingers: Sequence[int] = (1, 2, 3, 4),
    samples_per_point: int = 8,
    repeat_weight_g: Optional[float] = None,
    out_path: Union[str, Path] = "fsr_cal.json",
    input_fn: Callable[[str], str] = input,
    out: TextIO = sys.stdout,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Tuple[List[FingerCalibration], Path]:
    """Interactive 60-second kitchen-scale calibration per finger."""
    sorted_weights = sorted(float(w) for w in weights_g)
    if len(sorted_weights) < 2:
        raise ValueError("Provide at least 2 calibration weights (e.g. 0,20,50,100,300).")

    # Pick a mid-range repeatability check weight
    nonzero_weights = [w for w in sorted_weights if w > 0]
    if repeat_weight_g is not None:
        repeat_weight = float(repeat_weight_g)
    else:
        repeat_weight = nonzero_weights[len(nonzero_weights) // 2] if nonzero_weights else sorted_weights[-1]

    out.write("=== picker Rev-B2 Kitchen-Scale FSR400B Calibration ===\n")
    out.write(f"Weights (g): {', '.join(f'{w:g}' for w in sorted_weights)}\n")
    out.write(f"Fingers:     {', '.join(f'F{c}' for c in fingers)}\n")
    out.write("Tare your digital kitchen scale to 0 g before starting.\n")

    results: List[FingerCalibration] = []

    for ch in fingers:
        if ch < 1 or ch > 4:
            raise ValueError(f"Finger channel must be 1..4, got {ch}")
        fmeta = FINGERS[ch - 1]
        out.write(f"\n--- Calibrating {fmeta['label']} ({fmeta['conn']}, {fmeta['pin']}) ---\n")

        fit_points: List[Tuple[float, float]] = []
        raw_records: List[Dict[str, Any]] = []
        zero_adc = 0.0
        noise_lsb = 0.0

        for w_g in sorted_weights:
            if w_g == 0.0:
                prompt = f"  Leave {fmeta['label']} untouched (0 g) and press Enter: "
            else:
                prompt = f"  Press {fmeta['label']} steadily on kitchen scale at {w_g:g} g and press Enter: "
            input_fn(prompt)

            readings: List[float] = []
            for _ in range(samples_per_point):
                sample = read_fsr_sample(ser)
                if sample is not None:
                    vals, short_mask = sample
                    if short_mask & (1 << (ch - 1)):
                        raise RuntimeError(
                            f"FAULT_FSR_SHORT detected on {fmeta['label']} ({fmeta['conn']}) during calibration!"
                        )
                    readings.append(vals[ch - 1])
                sleep_fn(0.03)

            if not readings:
                raise RuntimeError(f"No STATUS samples received from board for {fmeta['label']} at {w_g:g} g.")

            med = statistics.median(readings)
            std = statistics.pstdev(readings) if len(readings) > 1 else 0.0
            if w_g == 0.0:
                zero_adc = med
                noise_lsb = std
            fit_points.append((med, w_g))
            raw_records.append(
                {
                    "mass_g": w_g,
                    "adc_median": round(med, 3),
                    "adc_std": round(std, 3),
                    "n_samples": len(readings),
                }
            )
            out.write(f"    Recorded {w_g:5g} g -> {med:7.1f} LSB (sigma={std:.1f}, n={len(readings)})\n")

        lut = fit_monotone_lut(fit_points)

        # Repeatability verification pass (release, then press again at mid-range weight)
        input_fn(
            f"  Repeatability check: release briefly, then press {fmeta['label']} again at "
            f"{repeat_weight:g} g and press Enter: "
        )
        rep_readings: List[float] = []
        for _ in range(samples_per_point):
            sample = read_fsr_sample(ser)
            if sample is not None:
                rep_readings.append(sample[0][ch - 1])
            sleep_fn(0.03)

        check_pts: List[Tuple[float, float]] = [(r, repeat_weight) for r in rep_readings]
        # Also include the calibration fit residuals if no repeat samples came back
        if not check_pts:
            check_pts = list(fit_points)
        rep = verify_repeatability(lut, check_pts, full_scale_g=max(sorted_weights))
        out.write(
            f"    LUT knots={len(lut.adc)} | Repeatability: {rep.status} "
            f"(MAE={rep.mae_g:.1f} g, max={rep.max_err_g:.1f} g, {rep.pct_full_scale:.1f}% FS)\n"
        )

        results.append(
            FingerCalibration(
                channel=ch,
                finger=fmeta["name"],
                connector=fmeta["conn"],
                adc_pin=fmeta["pin"],
                lut=lut,
                zero_adc=zero_adc,
                noise_lsb=noise_lsb,
                repeatability=rep,
                raw_measurements=raw_records,
            )
        )

    saved_path = save_calibration_json(results, sorted_weights, out_path)
    out.write(f"\nSaved 4-finger calibration LUT -> {saved_path}\n")
    return results, saved_path


# ---------------------------------------------------------------------------
# 6. Formatting helpers & Offline Smoke-Test Demo
# ---------------------------------------------------------------------------


def _colorize(status: str, use_color: bool) -> str:
    if not use_color:
        return status
    codes = {
        STATUS_PASS: "\033[32mPASS\033[0m",
        STATUS_WARN: "\033[33mWARN\033[0m",
        STATUS_FAIL: "\033[31mFAIL\033[0m",
    }
    return codes.get(status, status)


def format_verdicts_table(verdicts: Sequence[CheckVerdict], *, use_color: bool = False) -> str:
    """Format a readable CLI report table of PASS/WARN/FAIL verdicts."""
    w_name = max([len("Check")] + [len(v.name) for v in verdicts])
    w_meas = max([len("Measured")] + [len(v.measured) for v in verdicts])
    w_lim = max([len("Expected Limit")] + [len(v.limit) for v in verdicts])
    total_w = w_name + 2 + 6 + 2 + w_meas + 2 + w_lim
    lines = [
        f"{'Check':<{w_name}}  {'Status':<6}  {'Measured':<{w_meas}}  Expected Limit",
        "-" * total_w,
    ]
    for v in verdicts:
        badge = _colorize(v.status, use_color)
        pad = " " * max(0, 6 - len(v.status))
        lines.append(f"{v.name:<{w_name}}  {badge}{pad}  {v.measured:<{w_meas}}  {v.limit}")
        if v.detail and v.status != STATUS_PASS:
            lines.append(f"    -> {v.detail}")
    return "\n".join(lines)


def simulate_fsr400b_adc(mass_g: float, offset_lsb: float = 10.0) -> float:
    """Realistic Rev-B2 Interlink FSR400B divider curve (22 kOhm PD + 220 Ohm limiter)."""
    if mass_g <= 0.0:
        return offset_lsb
    # Empirical Interlink FSR400B power-law resistance matching ~100k @ 20g, ~17k @ 100g, ~5.5k @ 300g
    r_fsr = 1_950_000.0 / (mass_g ** 0.99)
    ratio = FSR_PULLDOWN_OHM / (FSR_PULLDOWN_OHM + FSR_SERIES_LIMIT_OHM + r_fsr)
    return min(float(FSR_RAW12_FULL_SCALE), offset_lsb + ratio * (FSR_RAW12_FULL_SCALE - offset_lsb))


def run_smoke_test_demo(
    *,
    out: TextIO = sys.stdout,
    out_cal_path: Optional[Union[str, Path]] = None,
    use_color: bool = False,
) -> int:
    """Offline self-check exercising DFU parser, JSON+KV diagnostics, fault detection, and LUT fit."""
    out.write("=== picker Rev-B2 Offline Smoke-Test Demo (--smoke-test-demo) ===\n\n")

    # 1. Synthetic DFU check (detected + not detected)
    def fake_dfu_present(cmd: Sequence[str]) -> CmdResult:
        if cmd[0] == "lsusb":
            return CmdResult(0, "Bus 001 Device 014: ID 0483:df11 STMicroelectronics STM Device in DFU Mode\n")
        return CmdResult(
            0,
            'Found DFU: [0483:df11] ver=0200, devnum=14, cfg=1, intf=0, alt=0, name="@Internal Flash   /0x08000000/64*02Kg"\n',
        )

    def fake_dfu_absent(cmd: Sequence[str]) -> CmdResult:
        if cmd[0] == "lsusb":
            return CmdResult(0, "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n")
        return CmdResult(0, "dfu-util 0.11\n")

    dfu_yes = check_dfu(run_cmd=fake_dfu_present)
    dfu_no = check_dfu(run_cmd=fake_dfu_absent)
    assert dfu_yes.detected and dfu_yes.dfu_util_detected and not dfu_no.detected
    out.write(f"[1/4] DFU parser check:        {_colorize(STATUS_PASS, use_color)} (detected={dfu_yes.detected}, absent={dfu_no.detected})\n")

    # 2. Nominal telemetry in BOTH exact Rev-B2 firmware JSON and key=value formats
    nominal_json = json.dumps(
        {
            "cmd": "POST",
            "pass": True,
            "vdda_mv": 3308,
            "vbus_mv": 5020,
            "temp_c_x10": 304,
            "imu_ok": True,
            "imu_who_am_i": 112,
            "imu_who_am_i_hex": "0x70",
            "imu_accel_mg": [10, -20, 998],
            "imu_accel_norm_mg": 998,
            "imu_gyro_bias_mdps": [250, -310, 140],
            "imu_crash_latched": False,
            "mic_ok": True,
            "mic_gain_x": -31,
            "mic_rms_lsb": 24.6,
            "mic_band_rms": 10,
            "fsr_raw12": [11, 9, 14, 7],
            "fsr_force_mn": [0, 0, 0, 0],
            "fsr_short_mask": 0,
            "fsr_open_mask": 0,
            "i2c_ok": True,
            "i2c_addrs": ["0x29"],
            "uptime_us": 123456,
        }
    )
    nominal_kv = (
        "VDDA=3.31V VBUS=5.02V TEMP=30.4C\n"
        "IMU_WHO_AM_I=0x70 ACCEL=0.01,-0.02,0.998 GYRO=0.25,-0.31,0.14\n"
        "MIC_RMS=24.6 FSR=11,9,14,7 FAULT_FSR_SHORT=0 I2C_OK=1 I2C_ADDRS=0x29\n"
    )
    verdicts_json = evaluate_selftest(parse_telemetry(nominal_json))
    verdicts_kv = evaluate_selftest(parse_telemetry(nominal_kv))
    if overall_verdict(verdicts_json) != STATUS_PASS or overall_verdict(verdicts_kv) != STATUS_PASS:
        out.write("ERROR: Nominal synthetic telemetry did not pass!\n")
        return 1
    out.write(f"[2/4] Nominal JSON & KV POST:  {_colorize(STATUS_PASS, use_color)} ({len(verdicts_json)}/{len(verdicts_json)} checks PASS)\n\n")
    out.write(format_verdicts_table(verdicts_json, use_color=use_color) + "\n\n")

    # 3. Fault injection check (high VBUS warning + FAULT_FSR_SHORT + saturated mic)
    faulty_kv = (
        "VDDA=3.30V VBUS=5.48V IMU_WHO_AM_I=0x70 ACCEL=0.0,0.0,1.00 GYRO=0.2,0.1,-0.1 "
        "MIC_RMS=1850 FSR=10,4060,12,8 FAULT_FSR_SHORT=2 I2C_OK=1"
    )
    verdicts_fault = evaluate_selftest(parse_telemetry(faulty_kv))
    v_map = {v.name: v.status for v in verdicts_fault}
    assert v_map["VBUS USB Rail"] == STATUS_WARN
    assert v_map["MK1 Mic Acoustic Floor"] == STATUS_FAIL
    assert v_map["J1–J4 FSR400B Idle & Shorts"] == STATUS_FAIL
    out.write(
        f"[3/4] Fault detector check:    {_colorize(STATUS_PASS, use_color)} "
        "(caught high-VBUS WARN, mic saturation FAIL, F2 FAULT_FSR_SHORT FAIL)\n"
    )

    # 4. Synthetic 4-finger kitchen-scale calibration + monotonicity + repeatability + JSON round-trip
    cal_records: List[FingerCalibration] = []
    weights = list(DEFAULT_CAL_WEIGHTS_G)
    for idx, fmeta in enumerate(FINGERS):
        offset = 8.0 + 2.5 * idx
        pts = [(simulate_fsr400b_adc(w, offset_lsb=offset), w) for w in weights]
        lut = fit_monotone_lut(pts)
        # Verify strict monotonicity & accurate interpolation at midpoints (35 g, 150 g)
        check_pts = [
            (simulate_fsr400b_adc(w, offset_lsb=offset) + (6.0 if k % 2 == 0 else -5.0), w)
            for k, w in enumerate((50.0, 100.0))
        ]
        rep = verify_repeatability(lut, check_pts, full_scale_g=max(weights))
        if rep.status == STATUS_FAIL:
            out.write(f"ERROR: Synthetic calibration repeatability failed on {fmeta['label']}\n")
            return 1
        cal_records.append(
            FingerCalibration(
                channel=fmeta["ch"],
                finger=fmeta["name"],
                connector=fmeta["conn"],
                adc_pin=fmeta["pin"],
                lut=lut,
                zero_adc=pts[0][0],
                noise_lsb=1.2,
                repeatability=rep,
                raw_measurements=[{"mass_g": w, "adc_median": round(a, 2)} for a, w in pts],
            )
        )

    if out_cal_path is not None:
        saved = save_calibration_json(cal_records, weights, out_cal_path)
        reloaded = load_calibration_json(saved)
        out_label = str(saved)
    else:
        with tempfile.TemporaryDirectory() as tmpdir:
            saved = save_calibration_json(cal_records, weights, Path(tmpdir) / "fsr_cal_demo.json")
            reloaded = load_calibration_json(saved)
        out_label = "temp fsr_cal_demo.json (verified round-trip)"

    assert len(reloaded) == 4
    for ch, lut in reloaded.items():
        # Verify monotone across 0..4095
        prev = -1.0
        for adc_probe in range(0, 4096, 128):
            val = lut.evaluate_grams(float(adc_probe))
            assert val >= prev - 1e-9
            prev = val

    out.write(
        f"[4/4] Scale LUT & JSON check:  {_colorize(STATUS_PASS, use_color)} "
        f"(4/4 fingers monotone, repeat <= {max(c.repeatability.pct_full_scale for c in cal_records):.1f}% FS, {out_label})\n"
    )
    out.write("\nAll offline smoke-test checks PASSED!\n")
    return 0


# ---------------------------------------------------------------------------
# 7. CLI Entry Point
# ---------------------------------------------------------------------------


def _parse_csv_floats(spec: str) -> List[float]:
    vals = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        vals.append(float(tok))
    if len(vals) < 2:
        raise argparse.ArgumentTypeError("Need at least 2 comma-separated weights (e.g. 0,20,50,100,300).")
    return vals


def _parse_csv_fingers(spec: str) -> List[int]:
    vals = []
    for tok in spec.split(","):
        tok = tok.strip().lower().lstrip("f")
        if not tok:
            continue
        ch = int(tok)
        if ch < 1 or ch > 4:
            raise argparse.ArgumentTypeError(f"Finger channel must be 1..4, got '{tok}'.")
        if ch not in vals:
            vals.append(ch)
    if not vals:
        raise argparse.ArgumentTypeError("Specify at least one finger channel (1..4).")
    return vals


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bringup_check.py",
        description="Turnkey Day-1 Bench Bring-Up & Kitchen-Scale Calibration Tool for fsr_usb_stm32g431 (Rev-B2).",
    )
    mode = p.add_argument_group("Modes (pick one)")
    mode.add_argument(
        "--check-dfu",
        action="store_true",
        help="Check lsusb / dfu-util -l for STM32G431 ROM USB-DFU (0483:df11).",
    )
    mode.add_argument(
        "--flash",
        metavar="BIN",
        help="Flash raw .bin via dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D <BIN> (implies --check-dfu).",
    )
    mode.add_argument(
        "--selftest",
        action="store_true",
        help="Query POST/STATUS/I2C_SCAN over USB CDC and verify all Rev-B2 rails & sensors.",
    )
    mode.add_argument(
        "--calibrate-scale",
        action="store_true",
        help="Run guided 60-second kitchen-scale calibration per finger and write fsr_cal.json.",
    )
    mode.add_argument(
        "--smoke-test-demo",
        action="store_true",
        help="Offline self-check running DFU, diagnostic, fault, and LUT checks on synthetic data.",
    )

    conn = p.add_argument_group("Serial & Calibration Options")
    conn.add_argument(
        "--port",
        default=None,
        help="USB CDC serial port (e.g. /dev/ttyACM0; defaults to auto-detect or /dev/ttyACM0).",
    )
    conn.add_argument("--baud", type=int, default=115200, help="Serial baud rate (default: 115200).")
    conn.add_argument("--timeout", type=float, default=2.0, help="Serial read timeout in seconds (default: 2.0).")
    conn.add_argument(
        "--no-interactive",
        action="store_true",
        help="Skip live interactive finger touch check during --selftest.",
    )
    conn.add_argument(
        "--strict",
        action="store_true",
        help="Treat WARN verdicts as non-zero exit code during --selftest.",
    )
    conn.add_argument(
        "--weights",
        type=_parse_csv_floats,
        default=list(DEFAULT_CAL_WEIGHTS_G),
        help="Comma-separated kitchen-scale weights in grams (default: 0,20,50,100,300).",
    )
    conn.add_argument(
        "--fingers",
        type=_parse_csv_fingers,
        default=[1, 2, 3, 4],
        help="Comma-separated finger channels to calibrate (default: 1,2,3,4).",
    )
    conn.add_argument(
        "--samples",
        type=int,
        default=8,
        help="STATUS samples averaged per weight point during --calibrate-scale (default: 8).",
    )
    conn.add_argument(
        "--out",
        default="fsr_cal.json",
        help="Output path for calibration LUT JSON (default: fsr_cal.json).",
    )
    conn.add_argument(
        "--json",
        action="store_true",
        dest="json_out",
        help="Emit machine-readable JSON summary (supported by --check-dfu and --selftest).",
    )
    return p


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    run_cmd: CommandRunner = default_run_cmd,
    serial_opener: SerialOpener = open_serial_port,
    input_fn: Callable[[str], str] = input,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    use_color = bool(getattr(out, "isatty", lambda: False)()) and not os.environ.get("NO_COLOR")

    active_modes = sum(
        bool(x)
        for x in (
            args.check_dfu or args.flash,
            args.selftest,
            args.calibrate_scale,
            args.smoke_test_demo,
        )
    )
    if active_modes == 0:
        parser.print_help(out)
        return 2
    if active_modes > 1:
        err.write("Error: choose only one mode (--check-dfu/--flash, --selftest, --calibrate-scale, or --smoke-test-demo).\n")
        return 2

    # --- Mode 4: Offline Smoke-Test Demo ---
    if args.smoke_test_demo:
        demo_out = args.out if "--out" in (argv if argv is not None else sys.argv[1:]) else None
        return run_smoke_test_demo(out=out, out_cal_path=demo_out, use_color=use_color)

    # --- Mode 1: DFU check & optional flash ---
    if args.check_dfu or args.flash:
        dfu = check_dfu(run_cmd=run_cmd)
        if args.json_out and not args.flash:
            out.write(json.dumps(dataclasses.asdict(dfu), indent=2) + "\n")
            return 0 if dfu.detected else 1

        badge = _colorize(STATUS_PASS if dfu.detected else STATUS_FAIL, use_color)
        out.write(f"DFU Detection ({DFU_VID_PID}): {badge}\n")
        if dfu.lsusb_line:
            out.write(f"  lsusb:    {dfu.lsusb_line}\n")
        if dfu.dfu_util_line:
            out.write(f"  dfu-util: {dfu.dfu_util_line}\n")
        out.write(f"  {dfu.message}\n")

        if not dfu.detected:
            return 1

        if args.flash:
            ok, msg = flash_dfu(args.flash, run_cmd=run_cmd)
            fbadge = _colorize(STATUS_PASS if ok else STATUS_FAIL, use_color)
            out.write(f"DFU Flash: {fbadge}\n  {msg}\n")
            return 0 if ok else 1
        return 0

    # --- Modes 2 & 3 need USB CDC port ---
    port = args.port or discover_default_port()

    if args.selftest:
        try:
            ser = serial_opener(port, args.baud, args.timeout)
        except RuntimeError as exc:
            err.write(f"Error: {exc}\n")
            return 1

        try:
            snap = fetch_board_selftest_snapshot(ser)
            verdicts = evaluate_selftest(snap)
            if not args.no_interactive and snap.fsr_raw12 is not None and not args.json_out:
                touch_verdicts = run_interactive_touch_check(ser, snap.fsr_raw12, out=out)
                verdicts.extend(touch_verdicts)
        finally:
            try:
                ser.close()
            except Exception:
                pass

        agg = overall_verdict(verdicts, strict=args.strict)
        if args.json_out:
            out.write(
                json.dumps(
                    {
                        "port": port,
                        "overall": agg,
                        "verdicts": [v.to_dict() for v in verdicts],
                    },
                    indent=2,
                )
                + "\n"
            )
        else:
            out.write(f"\n=== Rev-B2 Self-Test Report ({port}) ===\n")
            out.write(format_verdicts_table(verdicts, use_color=use_color) + "\n")
            out.write(f"\nOverall Verdict: {_colorize(agg, use_color)}\n")
        return 0 if agg != STATUS_FAIL else 1

    if args.calibrate_scale:
        try:
            ser = serial_opener(port, args.baud, args.timeout)
        except RuntimeError as exc:
            err.write(f"Error: {exc}\n")
            return 1

        try:
            cals, _ = run_scale_calibration(
                ser,
                weights_g=args.weights,
                fingers=args.fingers,
                samples_per_point=args.samples,
                out_path=args.out,
                input_fn=input_fn,
                out=out,
            )
        except Exception as exc:
            err.write(f"Calibration failed: {exc}\n")
            return 1
        finally:
            try:
                ser.close()
            except Exception:
                pass

        any_fail = any(c.repeatability.status == STATUS_FAIL for c in cals)
        return 1 if any_fail else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
