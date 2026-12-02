"""Comprehensive offline unit tests for hardware/fsr_usb_stm32g431/bringup_check.py."""

from __future__ import annotations

import io
import json
from pathlib import Path
import struct
import sys
from typing import Dict, List, Sequence

import pytest

# Allow running `pytest` from repo root or from hardware/fsr_usb_stm32g431/
MODULE_DIR = Path(__file__).resolve().parent.parent
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

import bringup_check as bc  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers & Fakes
# ---------------------------------------------------------------------------


class FakeSerial:
    """In-memory mock serial port responding to POST / STATUS / I2C_SCAN."""

    def __init__(self, responses: Dict[str, Sequence[str]]) -> None:
        self._responses: Dict[str, List[str]] = {k.upper(): list(v) for k, v in responses.items()}
        self._queue: List[bytes] = []
        self.commands_sent: List[str] = []
        self.closed = False

    def reset_input_buffer(self) -> None:
        self._queue.clear()

    def write(self, data: bytes) -> int:
        cmd = data.decode("ascii").strip().upper()
        self.commands_sent.append(cmd)
        bucket = self._responses.get(cmd)
        if bucket:
            reply = bucket.pop(0) if len(bucket) > 1 else bucket[0]
            for line in reply.splitlines():
                self._queue.append((line + "\n").encode("utf-8"))
        return len(data)

    def readline(self) -> bytes:
        if self._queue:
            return self._queue.pop(0)
        return b""

    def close(self) -> None:
        self.closed = True


def _make_valid_stm32g431_bin(path: Path, size: int = 2048) -> Path:
    """Write a minimal valid STM32G431CBT6 Cortex-M4F raw .bin with valid vector table."""
    sp = 0x20008000  # Top of 32 KB SRAM
    reset = 0x08000181  # Odd Thumb Reset_Handler inside 128 KB Flash
    buf = bytearray(size)
    struct.pack_into("<II", buf, 0, sp, reset)
    path.write_bytes(bytes(buf))
    return path


def _nominal_snapshot() -> bc.TelemetrySnapshot:
    return bc.TelemetrySnapshot(
        vdda_v=3.308,
        vbus_v=5.020,
        temp_c=31.0,
        imu_who_am_i=0x70,
        accel_g=(0.01, -0.02, 0.998),
        accel_mag_g=0.998,
        gyro_dps=(0.3, -0.2, 0.1),
        gyro_bias_dps=0.3,
        mic_rms=24.0,
        mic_saturated=False,
        mic_gain=-31,
        fsr_raw12=[12.0, 9.0, 15.0, 7.0],
        fault_fsr_short=0,
        fault_fsr_open=0,
        i2c_ok=True,
        i2c_scl_high=True,
        i2c_sda_high=True,
        i2c_addrs=[],
    )


def _verdict_map(verdicts: Sequence[bc.CheckVerdict]) -> Dict[str, bc.CheckVerdict]:
    return {v.name: v for v in verdicts}


# ---------------------------------------------------------------------------
# 1. DFU Detection & Flashing
# ---------------------------------------------------------------------------


def test_parse_lsusb_and_dfu_util_detected() -> None:
    lsusb_out = (
        "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n"
        "Bus 001 Device 019: ID 0483:df11 STMicroelectronics STM Device in DFU Mode\n"
    )
    dfu_out = (
        "dfu-util 0.11\n"
        'Found DFU: [0483:df11] ver=0200, devnum=19, cfg=1, intf=0, alt=0, name="@Internal Flash   /0x08000000/64*02Kg"\n'
        'Found DFU: [0483:df11] ver=0200, devnum=19, cfg=1, intf=0, alt=1, name="@Option Bytes  /0x1FFF7800/01*048 e"\n'
    )
    assert bc.parse_lsusb_dfu(lsusb_out) is not None
    line, perm = bc.parse_dfu_util_list(dfu_out)
    assert line is not None and "alt=0" in line
    assert perm is False


def test_check_dfu_absent_guides_sw1_boot() -> None:
    def runner(cmd: Sequence[str]) -> bc.CmdResult:
        if cmd[0] == "lsusb":
            return bc.CmdResult(0, "Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub\n")
        return bc.CmdResult(0, "dfu-util 0.11\n")

    st = bc.check_dfu(run_cmd=runner)
    assert st.detected is False
    assert "Hold SW1" in st.message
    assert "0483:df11" in st.message


def test_check_dfu_permission_error_hint() -> None:
    def runner(cmd: Sequence[str]) -> bc.CmdResult:
        if cmd[0] == "lsusb":
            return bc.CmdResult(0, "Bus 001 Device 009: ID 0483:df11 STMicroelectronics STM Device in DFU Mode\n")
        return bc.CmdResult(0, "", "dfu-util: Cannot open DFU device 0483:df11 (LIBUSB_ERROR_ACCESS)\n")

    st = bc.check_dfu(run_cmd=runner)
    assert st.detected is True
    assert st.lsusb_detected is True
    assert st.dfu_util_detected is False
    assert st.permission_error is True
    assert "udev" in st.message.lower() or "sudo" in st.message.lower()


def test_check_dfu_missing_tools() -> None:
    def runner(cmd: Sequence[str]) -> bc.CmdResult:
        return bc.CmdResult(127, "", f"{cmd[0]}: not found", not_found=True)

    st = bc.check_dfu(run_cmd=runner)
    assert st.detected is False
    assert set(st.missing_tools) == {"lsusb", "dfu-util"}


def test_validate_firmware_bin_cases(tmp_path: Path) -> None:
    valid = _make_valid_stm32g431_bin(tmp_path / "picker_revb.bin")
    ok, msg = bc.validate_firmware_bin(valid)
    assert ok is True and "Valid STM32G431" in msg

    # ELF mistakenly passed instead of .bin
    elf = tmp_path / "picker_revb.elf"
    elf.write_bytes(b"\x7fELF" + b"\x00" * 64)
    ok_elf, msg_elf = bc.validate_firmware_bin(elf)
    assert ok_elf is False and "ELF" in msg_elf

    # Oversized > 128 KB
    big = _make_valid_stm32g431_bin(tmp_path / "too_big.bin", size=bc.STM32G431_FLASH_SIZE + 16)
    ok_big, msg_big = bc.validate_firmware_bin(big)
    assert ok_big is False and "128 KB" in msg_big

    # Bad initial SP
    bad_sp = tmp_path / "bad_sp.bin"
    bad_sp.write_bytes(struct.pack("<II", 0xDEADBEEF, 0x08000101) + b"\x00" * 32)
    ok_sp, _ = bc.validate_firmware_bin(bad_sp)
    assert ok_sp is False

    # Missing file
    ok_miss, _ = bc.validate_firmware_bin(tmp_path / "nonexistent.bin")
    assert ok_miss is False


def test_flash_dfu_exact_command_and_leave_disconnect(tmp_path: Path) -> None:
    fw = _make_valid_stm32g431_bin(tmp_path / "picker_revb.bin")
    seen_cmds: List[List[str]] = []

    def runner_ok(cmd: Sequence[str]) -> bc.CmdResult:
        seen_cmds.append(list(cmd))
        return bc.CmdResult(0, "File downloaded successfully\n")

    ok, msg = bc.flash_dfu(fw, run_cmd=runner_ok)
    assert ok is True
    assert seen_cmds[0] == [
        "dfu-util",
        "-d",
        "0483:df11",
        "-a",
        "0",
        "-s",
        "0x08000000:leave",
        "-D",
        str(fw),
    ]
    assert "successfully" in msg.lower()

    # Known STM32 :leave disconnect quirk after download completes
    def runner_leave_disconnect(cmd: Sequence[str]) -> bc.CmdResult:
        return bc.CmdResult(
            74,
            "File downloaded successfully\nTransitioning to dfuMANIFEST state\n",
            "dfu-util: Error during download get_status\n",
        )

    ok2, _ = bc.flash_dfu(fw, run_cmd=runner_leave_disconnect)
    assert ok2 is True

    # Real flash failure
    def runner_fail(cmd: Sequence[str]) -> bc.CmdResult:
        return bc.CmdResult(74, "", "dfu-util: No DFU capable USB device available\n")

    ok3, _ = bc.flash_dfu(fw, run_cmd=runner_fail)
    assert ok3 is False


# ---------------------------------------------------------------------------
# 2. Telemetry Parsing (JSON + key=value + I2C_SCAN + Merging)
# ---------------------------------------------------------------------------


def test_parse_exact_firmware_bringup_json_contract() -> None:
    """Verify exact 1:1 compatibility with Rev-B2 bare-metal firmware POST/STATUS JSON."""
    fw_post = (
        '{"cmd":"POST","pass":true,"vdda_mv":3300,"vbus_mv":5000,"temp_c_x10":305,'
        '"imu_ok":true,"imu_who_am_i":112,"imu_who_am_i_hex":"0x70",'
        '"imu_accel_mg":[0,0,1000],"imu_accel_norm_mg":1000,'
        '"imu_gyro_bias_mdps":[250,-180,90],"imu_crash_latched":false,'
        '"mic_ok":true,"mic_gain_x":-15,"mic_rms_lsb":16,"mic_band_rms":10,'
        '"fsr_raw12":[12,8,15,6],"fsr_force_mn":[0,0,0,0],'
        '"fsr_short_mask":0,"fsr_open_mask":0,"i2c_ok":true,"i2c_addrs":[],"uptime_us":123456}'
    )
    snap = bc.parse_telemetry(fw_post)
    assert snap.post_reported == bc.STATUS_PASS
    assert snap.vdda_v == pytest.approx(3.300)
    assert snap.vbus_v == pytest.approx(5.000)
    assert snap.temp_c == pytest.approx(30.5)
    assert snap.imu_who_am_i == 0x70
    assert snap.accel_mag_g == pytest.approx(1.000)
    assert snap.gyro_bias_dps == pytest.approx(0.250)
    assert snap.mic_gain == -15
    assert snap.mic_rms == pytest.approx(16.0)
    assert snap.fsr_raw12 == [12.0, 8.0, 15.0, 6.0]
    assert snap.fault_fsr_short == 0
    assert snap.i2c_ok is True
    assert snap.i2c_addrs == []

    verdicts = bc.evaluate_selftest(snap)
    assert len(verdicts) == 8
    assert all(v.status == bc.STATUS_PASS for v in verdicts)


def test_parse_telemetry_nested_json_millivolts() -> None:
    payload = json.dumps(
        {
            "post": "PASS",
            "rails": {"vdda_mv": 3312, "vbus_mv": 5010, "temp_c": 28.5},
            "imu": {
                "who_am_i": 112,
                "accel_mg": [12, -18, 1002],
                "gyro_mdps": [400, -300, 150],
            },
            "mic": {"rms_lsb": 19.5, "saturated": False, "gain": -31},
            "fsr": {"raw": [14, 10, 8, 11], "short_mask": 0},
            "i2c": {"ok": True, "scl_high": 1, "sda_high": 1, "devices": ["0x29", "0x3c"]},
        }
    )
    snap = bc.parse_telemetry(payload)
    assert snap.vdda_v == pytest.approx(3.312)
    assert snap.vbus_v == pytest.approx(5.010)
    assert snap.imu_who_am_i == 0x70
    assert snap.accel_mag_g == pytest.approx(1.00223, abs=1e-3)
    assert snap.gyro_bias_dps == pytest.approx(0.4)
    assert snap.mic_rms == pytest.approx(19.5)
    assert snap.fsr_raw12 == [14.0, 10.0, 8.0, 11.0]
    assert snap.fault_fsr_short == 0
    assert snap.i2c_ok is True
    assert snap.i2c_addrs == [0x29, 0x3C]


def test_parse_telemetry_key_value_and_i2c_scan() -> None:
    text = (
        "VDDA=3305mV VBUS=4.98V TEMP=32.1C\n"
        "IMU_WHO_AM_I=0x70 ACCEL=0.02,-0.01,1.01 GYRO=0.5,-0.6,0.2\n"
        "MIC_RMS=31.2 FSR=15,11,9,18 FAULT_FSR_SHORT=0\n"
        "I2C_SCAN: OK 0x29\n"
    )
    snap = bc.parse_telemetry(text)
    assert snap.vdda_v == pytest.approx(3.305)
    assert snap.vbus_v == pytest.approx(4.98)
    assert snap.imu_who_am_i == 0x70
    assert snap.accel_mag_g == pytest.approx(1.01025, abs=1e-3)
    assert snap.gyro_bias_dps == pytest.approx(0.6)
    assert snap.mic_rms == pytest.approx(31.2)
    assert snap.fsr_raw12 == [15.0, 11.0, 9.0, 18.0]
    assert snap.fault_fsr_short == 0
    assert snap.i2c_ok is True
    assert snap.i2c_addrs == [0x29]


def test_parse_telemetry_16bit_fsr_normalization_and_merge() -> None:
    s1 = bc.parse_telemetry('{"vdda_v": 3.30, "vbus_v": 5.00}')
    s2 = bc.parse_telemetry("FSR_RAW16=160,320,240,128 FAULT_FSR_SHORT=0")
    s3 = bc.parse_telemetry("I2C1 BUS STUCK LOW")
    merged = bc.merge_snapshots(s1, s2, s3)
    assert merged.vdda_v == pytest.approx(3.30)
    assert merged.fsr_raw12 == [10.0, 20.0, 15.0, 8.0]
    assert merged.i2c_ok is False


# ---------------------------------------------------------------------------
# 3. Rail & Sensor Verdicts (PASS / WARN / FAIL)
# ---------------------------------------------------------------------------


def test_evaluate_selftest_all_pass() -> None:
    verdicts = bc.evaluate_selftest(_nominal_snapshot())
    assert len(verdicts) == 8
    assert all(v.status == bc.STATUS_PASS for v in verdicts)
    assert bc.overall_verdict(verdicts) == bc.STATUS_PASS


@pytest.mark.parametrize(
    ("vdda_v", "expected"),
    [
        (3.14, bc.STATUS_FAIL),
        (3.15, bc.STATUS_PASS),
        (3.30, bc.STATUS_PASS),
        (3.45, bc.STATUS_PASS),
        (3.46, bc.STATUS_FAIL),
    ],
)
def test_vdda_thresholds(vdda_v: float, expected: str) -> None:
    snap = _nominal_snapshot()
    snap.vdda_v = vdda_v
    vm = _verdict_map(bc.evaluate_selftest(snap))
    assert vm["+3V3 Rail (VREFINT)"].status == expected


@pytest.mark.parametrize(
    ("vbus_v", "expected", "substr"),
    [
        (4.45, bc.STATUS_FAIL, "under-voltage"),
        (4.65, bc.STATUS_WARN, "sag"),
        (4.70, bc.STATUS_PASS, "nominal"),
        (5.00, bc.STATUS_PASS, "nominal"),
        (5.35, bc.STATUS_PASS, "nominal"),
        (5.38, bc.STATUS_WARN, "elevated"),
        (5.48, bc.STATUS_WARN, "xc6206"),
        (5.85, bc.STATUS_FAIL, "xc6206"),
    ],
)
def test_vbus_thresholds_and_xc6206_warnings(vbus_v: float, expected: str, substr: str) -> None:
    snap = _nominal_snapshot()
    snap.vbus_v = vbus_v
    vm = _verdict_map(bc.evaluate_selftest(snap))
    v = vm["VBUS USB Rail"]
    assert v.status == expected
    assert substr in v.detail.lower()


def test_imu_fault_verdicts() -> None:
    snap = _nominal_snapshot()
    snap.imu_who_am_i = 0xFF
    snap.accel_g = (0.0, 0.0, 1.35)
    snap.accel_mag_g = 1.35
    snap.gyro_dps = (0.1, -6.2, 0.3)
    snap.gyro_bias_dps = 6.2
    vm = _verdict_map(bc.evaluate_selftest(snap))
    assert vm["U3 IMU WHO_AM_I"].status == bc.STATUS_FAIL
    assert vm["U3 IMU Stationary |a|"].status == bc.STATUS_FAIL
    assert vm["U3 IMU Gyro Bias"].status == bc.STATUS_FAIL


def test_mic_dead_saturated_and_warn_verdicts() -> None:
    snap_dead = _nominal_snapshot()
    snap_dead.mic_rms = 0.0
    assert _verdict_map(bc.evaluate_selftest(snap_dead))["MK1 Mic Acoustic Floor"].status == bc.STATUS_FAIL

    snap_sat = _nominal_snapshot()
    snap_sat.mic_rms = 1750.0
    assert _verdict_map(bc.evaluate_selftest(snap_sat))["MK1 Mic Acoustic Floor"].status == bc.STATUS_FAIL

    snap_flag = _nominal_snapshot()
    snap_flag.mic_rms = 120.0
    snap_flag.mic_saturated = True
    assert _verdict_map(bc.evaluate_selftest(snap_flag))["MK1 Mic Acoustic Floor"].status == bc.STATUS_FAIL

    snap_loud = _nominal_snapshot()
    snap_loud.mic_rms = 950.0
    assert _verdict_map(bc.evaluate_selftest(snap_loud))["MK1 Mic Acoustic Floor"].status == bc.STATUS_WARN


def test_fsr_short_circuit_and_idle_faults() -> None:
    # Explicit FAULT_FSR_SHORT bitmask on finger 2
    snap_short = _nominal_snapshot()
    snap_short.fault_fsr_short = 0b0010
    v = _verdict_map(bc.evaluate_selftest(snap_short))["J1–J4 FSR400B Idle & Shorts"]
    assert v.status == bc.STATUS_FAIL
    assert "F2 (Index)" in v.detail

    # Inferred short from raw > 4000 LSB on finger 4 even when fault_fsr_short == 0
    snap_inferred = _nominal_snapshot()
    snap_inferred.fsr_raw12 = [10.0, 12.0, 11.0, 4055.0]
    snap_inferred.fault_fsr_short = 0
    v2 = _verdict_map(bc.evaluate_selftest(snap_inferred))["J1–J4 FSR400B Idle & Shorts"]
    assert v2.status == bc.STATUS_FAIL
    assert "F4 (Ring)" in v2.detail

    # Elevated idle >= 100 LSB
    snap_idle = _nominal_snapshot()
    snap_idle.fsr_raw12 = [10.0, 165.0, 12.0, 9.0]
    v3 = _verdict_map(bc.evaluate_selftest(snap_idle))["J1–J4 FSR400B Idle & Shorts"]
    assert v3.status == bc.STATUS_FAIL
    assert "F2 (Index)" in v3.detail


def test_i2c_qwiic_verdicts() -> None:
    snap_ok = _nominal_snapshot()
    snap_ok.i2c_ok = True
    snap_ok.i2c_addrs = [0x29]
    v_ok = _verdict_map(bc.evaluate_selftest(snap_ok))["J6 Qwiic I2C1 Bus"]
    assert v_ok.status == bc.STATUS_PASS
    assert "0x29" in v_ok.measured

    snap_stuck = _nominal_snapshot()
    snap_stuck.i2c_ok = False
    snap_stuck.i2c_scl_high = True
    snap_stuck.i2c_sda_high = False
    v_bad = _verdict_map(bc.evaluate_selftest(snap_stuck))["J6 Qwiic I2C1 Bus"]
    assert v_bad.status == bc.STATUS_FAIL


def test_interactive_touch_check_pass_and_short() -> None:
    fake_ser = FakeSerial(
        {
            "STATUS": [
                "FSR=620,10,12,8 FAULT_FSR_SHORT=0",
                "FSR=10,740,12,8 FAULT_FSR_SHORT=0",
                "FSR=10,11,810,8 FAULT_FSR_SHORT=0",
                "FSR=10,11,12,920 FAULT_FSR_SHORT=0",
            ]
        }
    )
    buf = io.StringIO()
    res = bc.run_interactive_touch_check(
        fake_ser,
        [10.0, 10.0, 10.0, 10.0],
        out=buf,
        sleep_fn=lambda _: None,
    )
    assert len(res) == 4
    assert all(v.status == bc.STATUS_PASS for v in res)

    # Finger 1 triggers short-circuit when pressed
    fake_short = FakeSerial({"STATUS": ["FSR=4060,10,10,10 FAULT_FSR_SHORT=1"]})
    t_now = [0.0]

    def tick_monotonic() -> float:
        t_now[0] += 1.0
        return t_now[0]

    res2 = bc.run_interactive_touch_check(
        fake_short,
        [10.0, 10.0, 10.0, 10.0],
        timeout_s=1.5,
        out=io.StringIO(),
        sleep_fn=lambda _: None,
        monotonic_fn=tick_monotonic,
    )
    assert res2[0].status == bc.STATUS_FAIL
    assert "SHORT" in res2[0].measured

    # Crosstalk warning when another finger rises alongside target finger
    fake_xtalk = FakeSerial(
        {
            "STATUS": [
                "FSR=700,650,10,10 FAULT_FSR_SHORT=0",
                "FSR=10,700,10,10 FAULT_FSR_SHORT=0",
                "FSR=10,10,700,10 FAULT_FSR_SHORT=0",
                "FSR=10,10,10,700 FAULT_FSR_SHORT=0",
            ]
        }
    )
    res3 = bc.run_interactive_touch_check(
        fake_xtalk,
        [10.0, 10.0, 10.0, 10.0],
        out=io.StringIO(),
        sleep_fn=lambda _: None,
    )
    assert res3[0].status == bc.STATUS_WARN
    assert "F2 (Index)" in res3[0].detail


# ---------------------------------------------------------------------------
# 4. Monotone LUT Fitting, Interpolation Accuracy & Calibration JSON
# ---------------------------------------------------------------------------


def test_fit_monotone_lut_exact_knots_and_midpoints() -> None:
    pts = [(10.0, 0.0), (740.0, 20.0), (1500.0, 50.0), (2300.0, 100.0), (3250.0, 300.0)]
    lut = bc.fit_monotone_lut(pts)
    assert lut.adjusted_for_monotonicity is False
    for adc, mass_g in pts:
        assert lut.evaluate_grams(adc) == pytest.approx(mass_g, abs=1e-9)

    # Exact midpoint linear interpolation
    mid_adc = 0.5 * (1500.0 + 2300.0)
    assert lut.evaluate_grams(mid_adc) == pytest.approx(75.0, abs=1e-9)
    assert lut.evaluate_newtons(mid_adc) == pytest.approx(75.0 * bc.G_STANDARD / 1000.0, abs=1e-9)

    # Clamping at/below zero knot and clamp_upper option
    assert lut.evaluate_grams(0.0) == pytest.approx(0.0)
    assert lut.evaluate_grams(3500.0, clamp_upper=True) == pytest.approx(300.0)
    assert lut.evaluate_grams(3500.0, clamp_upper=False) > 300.0


def test_fit_monotone_lut_pava_fixes_non_monotone_noise() -> None:
    # Slight sensor inversion between 20 g (ADC=820) and 50 g (ADC=800)
    noisy_pts = [(12.0, 0.0), (820.0, 20.0), (800.0, 50.0), (2200.0, 100.0), (3200.0, 300.0)]
    lut = bc.fit_monotone_lut(noisy_pts)
    assert lut.adjusted_for_monotonicity is True

    # Strictly increasing ADC knots and non-decreasing masses
    for a, b in zip(lut.adc, lut.adc[1:]):
        assert a < b
    for g0, g1 in zip(lut.grams, lut.grams[1:]):
        assert g0 <= g1

    # Verify monotonicity everywhere on [0, 4095]
    samples = [lut.evaluate_grams(float(x)) for x in range(0, 4096, 17)]
    assert all(samples[i] <= samples[i + 1] + 1e-12 for i in range(len(samples) - 1))


def test_fit_monotone_lut_rejects_degenerate_inputs() -> None:
    with pytest.raises(ValueError):
        bc.fit_monotone_lut([(10.0, 0.0)])
    with pytest.raises(ValueError):
        bc.fit_monotone_lut([(10.0, 0.0), (10.0, 50.0)])  # Unresponsive sensor
    with pytest.raises(ValueError):
        bc.fit_monotone_lut([(10.0, -5.0), (500.0, 20.0)])


def test_verify_repeatability_bands() -> None:
    pts = [(10.0, 0.0), (1010.0, 100.0), (3010.0, 300.0)]
    lut = bc.fit_monotone_lut(pts)

    r_pass = bc.verify_repeatability(lut, [(1030.0, 100.0), (990.0, 100.0)], full_scale_g=300.0)
    assert r_pass.status == bc.STATUS_PASS
    assert r_pass.pct_full_scale < 10.0

    r_warn = bc.verify_repeatability(lut, [(1390.0, 100.0)], full_scale_g=300.0)  # 38 g = 12.7% FS
    assert r_warn.status == bc.STATUS_WARN

    r_fail = bc.verify_repeatability(lut, [(1610.0, 100.0)], full_scale_g=300.0)  # 60 g = 20% FS
    assert r_fail.status == bc.STATUS_FAIL


def test_run_scale_calibration_and_json_roundtrip(tmp_path: Path) -> None:
    weights = [0.0, 20.0, 50.0, 100.0, 300.0]
    status_seq: List[str] = []
    # Calibrate 2 fingers (1 and 2), 2 samples/point + 2 repeat samples at default mid-weight (100 g)
    for ch in (1, 2):
        for w in weights:
            adc = int(round(bc.simulate_fsr400b_adc(w, offset_lsb=10.0)))
            vals = [10, 10, 10, 10]
            vals[ch - 1] = adc
            line = f"FSR={vals[0]},{vals[1]},{vals[2]},{vals[3]} FAULT_FSR_SHORT=0"
            status_seq.extend([line, line])
        # Repeatability pass at default repeat weight (100 g)
        adc_rep = int(round(bc.simulate_fsr400b_adc(100.0, offset_lsb=10.0) + 5))
        vals = [10, 10, 10, 10]
        vals[ch - 1] = adc_rep
        line_rep = f"FSR={vals[0]},{vals[1]},{vals[2]},{vals[3]} FAULT_FSR_SHORT=0"
        status_seq.extend([line_rep, line_rep])

    fake_ser = FakeSerial({"STATUS": status_seq})
    out_file = tmp_path / "fsr_cal.json"
    cals, saved = bc.run_scale_calibration(
        fake_ser,
        weights_g=weights,
        fingers=(1, 2),
        samples_per_point=2,
        out_path=out_file,
        input_fn=lambda _: "",
        out=io.StringIO(),
        sleep_fn=lambda _: None,
    )
    assert saved == out_file and out_file.exists()
    assert len(cals) == 2
    assert all(c.repeatability.status == bc.STATUS_PASS for c in cals)

    reloaded = bc.load_calibration_json(out_file)
    assert set(reloaded.keys()) == {1, 2}
    assert reloaded[1].evaluate_grams(bc.simulate_fsr400b_adc(100.0, offset_lsb=10.0)) == pytest.approx(100.0, abs=1.0)


def test_cli_calibrate_scale_exit_code(tmp_path: Path) -> None:
    weights = [0.0, 50.0, 200.0]
    status_seq: List[str] = []
    for w in weights:
        adc = int(round(bc.simulate_fsr400b_adc(w, offset_lsb=10.0)))
        status_seq.append(f"FSR={adc},10,10,10 FAULT_FSR_SHORT=0")
    # Default repeat weight for [0, 50, 200] is 200 g (nonzero=[50, 200], index 1)
    adc_rep = int(round(bc.simulate_fsr400b_adc(200.0, offset_lsb=10.0)))
    status_seq.append(f"FSR={adc_rep},10,10,10 FAULT_FSR_SHORT=0")

    out_file = tmp_path / "cli_cal.json"
    rc = bc.main(
        [
            "--calibrate-scale",
            "--port",
            "/dev/ttyACM0",
            "--fingers",
            "1",
            "--weights",
            "0,50,200",
            "--samples",
            "1",
            "--out",
            str(out_file),
        ],
        serial_opener=lambda p, b, t: FakeSerial({"STATUS": status_seq}),
        input_fn=lambda _: "",
        out=io.StringIO(),
        err=io.StringIO(),
    )
    assert rc == 0
    assert out_file.exists()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["schema"] == "picker_revb_fsr_lut_v1"
    assert "1" in data["channels"]


# ---------------------------------------------------------------------------
# 5. CLI Entry Point & Exit Codes
# ---------------------------------------------------------------------------


def test_cli_exit_codes(tmp_path: Path) -> None:
    # No mode -> exit 2
    assert bc.main([], out=io.StringIO(), err=io.StringIO()) == 2

    # Conflicting modes -> exit 2
    assert bc.main(["--check-dfu", "--selftest"], out=io.StringIO(), err=io.StringIO()) == 2

    # Smoke test demo -> exit 0
    demo_buf = io.StringIO()
    assert bc.main(["--smoke-test-demo"], out=demo_buf, err=io.StringIO()) == 0
    assert "All offline smoke-test checks PASSED" in demo_buf.getvalue()

    # --check-dfu absent -> exit 1
    def no_dfu(cmd: Sequence[str]) -> bc.CmdResult:
        return bc.CmdResult(0, "")

    assert bc.main(["--check-dfu"], run_cmd=no_dfu, out=io.StringIO(), err=io.StringIO()) == 1

    # --check-dfu --flash <valid.bin> -> exit 0
    fw = _make_valid_stm32g431_bin(tmp_path / "picker_revb.bin")

    def ok_dfu(cmd: Sequence[str]) -> bc.CmdResult:
        if cmd[0] == "lsusb":
            return bc.CmdResult(0, "Bus 001 Device 014: ID 0483:df11 STMicroelectronics STM Device in DFU Mode\n")
        if cmd[:2] == ["dfu-util", "-l"]:
            return bc.CmdResult(0, 'Found DFU: [0483:df11] alt=0, name="@Internal Flash"\n')
        return bc.CmdResult(0, "File downloaded successfully\n")

    assert bc.main(["--check-dfu", "--flash", str(fw)], run_cmd=ok_dfu, out=io.StringIO(), err=io.StringIO()) == 0


def test_cli_selftest_exit_codes_and_json() -> None:
    nominal_post = json.dumps(
        {
            "vdda_v": 3.31,
            "vbus_v": 5.01,
            "imu_who_am_i": "0x70",
            "accel_g": [0.0, 0.0, 1.0],
            "gyro_dps": [0.1, -0.2, 0.1],
            "mic_rms": 20.0,
            "fsr": [10, 12, 8, 9],
            "fault_fsr_short": 0,
            "i2c_ok": True,
            "i2c_addrs": [],
        }
    )
    out_json = io.StringIO()
    rc_ok = bc.main(
        ["--selftest", "--port", "/dev/ttyACM0", "--no-interactive", "--json"],
        serial_opener=lambda p, b, t: FakeSerial({"POST": [nominal_post]}),
        out=out_json,
        err=io.StringIO(),
    )
    assert rc_ok == 0
    parsed = json.loads(out_json.getvalue())
    assert parsed["overall"] == bc.STATUS_PASS
    assert len(parsed["verdicts"]) == 8

    # High VBUS warning (5.48 V): exit 0 normally, exit 1 under --strict
    warn_post = nominal_post.replace("5.01", "5.48")
    rc_warn = bc.main(
        ["--selftest", "--port", "/dev/ttyACM0", "--no-interactive"],
        serial_opener=lambda p, b, t: FakeSerial({"POST": [warn_post]}),
        out=io.StringIO(),
        err=io.StringIO(),
    )
    assert rc_warn == 0
    rc_strict = bc.main(
        ["--selftest", "--port", "/dev/ttyACM0", "--no-interactive", "--strict"],
        serial_opener=lambda p, b, t: FakeSerial({"POST": [warn_post]}),
        out=io.StringIO(),
        err=io.StringIO(),
    )
    assert rc_strict == 1

    # Short circuit fault -> exit 1
    fail_post = nominal_post.replace('"fault_fsr_short": 0', '"fault_fsr_short": 4')
    rc_fail = bc.main(
        ["--selftest", "--port", "/dev/ttyACM0", "--no-interactive"],
        serial_opener=lambda p, b, t: FakeSerial({"POST": [fail_post]}),
        out=io.StringIO(),
        err=io.StringIO(),
    )
    assert rc_fail == 1

    # Missing pyserial / serial open error -> exit 1 with friendly stderr
    err_buf = io.StringIO()

    def failing_opener(p: str, b: int, t: float) -> bc.SerialPortLike:
        raise RuntimeError("pyserial is required")

    rc_err = bc.main(
        ["--selftest", "--port", "/dev/ttyACM0", "--no-interactive"],
        serial_opener=failing_opener,
        out=io.StringIO(),
        err=err_buf,
    )
    assert rc_err == 1
    assert "pyserial" in err_buf.getvalue()
