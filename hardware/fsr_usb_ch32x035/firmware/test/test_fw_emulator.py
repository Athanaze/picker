# SPDX-License-Identifier: MIT
"""The real firmware image (fsr_usb_ch32x035.elf) on the virtual CH32X035 of test/emu.

Checks what the pty tests cannot: the chip-level paths. BOOT and the 1200-baud touch must end in
the ROM bootloader through FLASH_STATR.BOOT_MODE + software reset (with the watchdog running),
REBOOT must restart the application, a power-up through the ROM must still read as power_on, the
board must come back after a USB suspend + resume (port closed or open), a sampler restart in the
middle of an ADC scan must keep the finger order, and 2 kHz binary streaming must stay gap-free with
the HSI 1.7 % fast.
(The full protocol walk-through is ch32emu_smoke.py, run by run_emulator_smoke.sh.)

Needs Unicorn from the emulator's venv (test/run_emulator_smoke.sh or test/emu/ensure_venv.sh creates
it), with any Python of the same version that has pytest, e.g. (run_host_tests.sh step 4 does this):
    PYTHONPATH=~/.cache/ch32emu-venv/lib/python3.14/site-packages python3 -m pytest -q test/test_fw_emulator.py
Skipped when Unicorn or the ELF is missing. FSR_FW_ELF selects another image.
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.dirname(HERE)
ELF = os.environ.get("FSR_FW_ELF") or os.path.join(FW, "fsr_usb_ch32x035.elf")
sys.path.insert(0, os.path.join(HERE, "emu"))
sys.path.insert(0, os.path.normpath(os.path.join(FW, "..", "..", "host")))

pytest.importorskip("unicorn")
ch32emu = pytest.importorskip("ch32emu")
if not os.path.exists(ELF):
    pytest.skip("firmware ELF not built", allow_module_level=True)

from fsr_hand import protocol as P  # noqa: E402

ADC = {0: 1000, 1: 2000, 4: 3000, 5: 4000}   # PA0, PA1, PA4, PA5 -> F1..F4
VALUES = (16000, 32000, 48000, 64000)


def machine(**kw):
    m = ch32emu.Machine(ELF, quiet_warnings=True, **kw)
    for ch, v in ADC.items():
        m.set_adc(ch, v)
    assert m.usb.wait_configured(2.0), m.usb.state
    return m


def talk(m, cdc, cmds, seconds):
    """Write each (t, bytes) at simulated time t after now, collect everything received."""
    rx = bytearray()
    t0 = m.seconds
    for at, data in cmds:
        while m.seconds - t0 < at:
            m.run_for(0.005)
            rx += cdc.read()
        cdc.write(data)
    while m.seconds - t0 < seconds and m.state == "running":
        m.run_for(0.005)
        rx += cdc.read()
    return bytes(rx)


def parse(data):
    p = P.StreamParser()
    items = []
    for i in range(0, len(data), 64):  # USB full-speed packets
        items += p.feed(data[i:i + 64])
    texts = [i.text for i in items if isinstance(i, P.TextLine)]
    samples = [i for i in items if isinstance(i, P.RawSample)]
    return p, texts, samples


def kv(line):
    return dict(t.split("=", 1) for t in line.split() if "=" in t)


def test_identity_banner_and_info():
    m = machine(uid=bytes.fromhex("0123456789ABCDEF01234567"))
    assert m.usb.vid_pid == (0x1A86, 0xFE0C)
    assert (m.usb.manufacturer, m.usb.product) == ("picker", "FSR Hand Sensor")
    serial = m.usb.serial
    assert len(serial) == 24 and all(c in "0123456789ABCDEF" for c in serial)
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.1, b"INFO\n")], 0.4))
    assert texts[0] == "# FSR Hand Sensor fw 2.0.0 serial %s board ch32x035f7p6 (type HELP)" % serial
    assert "# usb_id=1a86:fe0c" in texts and "# reset_cause=power_on" in texts and "# error=none" in texts
    assert "# usb_asserts=0" in texts
    assert ss and all(s.values == VALUES for s in ss)
    assert all(b.t_us - a.t_us == 5000 for a, b in zip(ss, ss[1:]) if b.seq == a.seq + 1)


def test_boot_command_enters_rom_bootloader_and_app_returns():
    m = machine(bootloader_exit_after=1.0)
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.2, b"BOOT\n")], 0.8))
    assert any(t.startswith("# OK BOOT entering USB ISP bootloader") for t in texts)
    assert m.state == "bootloader"          # FLASH_STATR.BOOT_MODE + PFIC system reset
    assert m.resets[-1][1].startswith("software")
    m.run_until(lambda: m.state == "running", 3.0)   # the ROM idles out, the application starts again
    assert m.usb.wait_configured(2.0)
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.1, b"INFO\n")], 0.4))
    assert "# reset_cause=software" in texts and "# error=none" in texts   # no watchdog reset


def test_1200_baud_touch_enters_bootloader():
    m = machine()
    cdc = m.usb.cdc
    cdc.open(115200)
    talk(m, cdc, [], 0.2)
    cdc.touch_1200()
    m.run_until(lambda: m.state != "running", 1.0)
    assert m.state == "bootloader"


def test_reboot_restarts_application():
    m = machine()
    cdc = m.usb.cdc
    cdc.open(115200)
    talk(m, cdc, [(0.1, b"REBOOT\n")], 0.6)
    assert m.state == "running" and len(m.resets) >= 2
    assert m.usb.wait_configured(2.0)
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.1, b"INFO\n")], 0.4))
    assert "# reset_cause=software" in texts


def test_power_up_through_rom_reports_power_on():
    """After a power-up the ROM boot code runs first and may start the application with a software
    reset (emulator GUESS, rom_handover=True). RCC_RSTSCKR then holds PORRSTF and SFTRSTF together,
    and INFO must still say power_on, not software."""
    m = machine()
    m.power_on(rom_handover=True)
    assert m.usb.wait_new_enumeration(3.0)
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.1, b"INFO\n")], 0.4))
    assert "# reset_cause=power_on" in texts and "# error=none" in texts


def test_autosuspend_and_resume_with_port_closed():
    """Linux suspends the board once its tty is closed when runtime PM is on (power/control = auto,
    e.g. TLP or powertop --auto-tune) and resumes it, without a bus reset, when a program opens the
    port again. The controller raises the same flag for the suspend and for the wake-up (RM V2.0
    18.2.1.5); TinyUSB befe85e0 reports both as a suspend, and the board used to stay silent until
    it was re-plugged."""
    m = machine()
    cdc = m.usb.cdc
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [], 0.2))
    assert ss
    cdc.close()
    talk(m, cdc, [], 0.05)
    m.usb.suspend()
    talk(m, cdc, [], 0.3)
    m.usb.resume()
    cdc.open(115200)
    p, texts, ss = parse(talk(m, cdc, [(0.1, b"INFO\n")], 0.4))
    assert texts and texts[0].startswith("# FSR Hand Sensor fw 2.0.0 serial ")
    assert "# error=none" in texts and "# usb_asserts=0" in texts
    assert len(ss) > 40 and all(s.values == VALUES for s in ss)
    assert m.usb.enumerations == 1          # the resume alone brought it back, no re-enumeration


def test_sleep_and_resume_with_port_open():
    """The PC sleeps (bus suspended) while a program keeps the port open, then wakes up without
    resetting the device: the stream comes back by itself, with a new banner, and the frames made
    while suspended are counted as no_host."""
    m = machine()
    cdc = m.usb.cdc
    cdc.open(115200)
    talk(m, cdc, [(0.1, b"CLEAR\n")], 0.2)
    m.usb.suspend()
    talk(m, cdc, [], 0.3)
    m.usb.resume()
    p, texts, ss = parse(talk(m, cdc, [(0.2, b"STATS\n")], 0.4))
    assert any(t.startswith("# FSR Hand Sensor fw 2.0.0 serial ") for t in texts)
    assert len(ss) > 40 and all(s.values == VALUES for s in ss)
    st = kv([t for t in texts if t.startswith("# STATS")][-1])
    assert int(st["no_host"]) >= 50 and st["error"] == "none"
    assert m.usb.enumerations == 1


def test_restart_mid_scan_keeps_finger_order():
    """RATE/OS changes restart the sampler wherever the ADC is in its scan. fsr_plat_sampler_start
    resets the ADC, so the next scan starts at F1 even on a chip whose sequencer resumes an aborted
    scan where it stopped (RM V2.0 does not say which; the emulator models that variant with
    rewind_on_power_down = False). Without the reset the fingers come out rotated for good."""
    m = machine()
    m.adc.rewind_on_power_down = False
    cut = []
    write32 = m.adc.write32

    def spy(off, value, mask):
        if off == 0x08 and not value & mask & 1 and m.adc.busy is not None:
            cut.append(m.adc.busy[2])   # index in the scan of the conversion cut off by ADON = 0
        write32(off, value, mask)

    m.adc.write32 = spy
    cdc = m.usb.cdc
    cdc.open(115200)
    cmds = [(0.05, b"RATE 1000\n")] + [(0.08 + 0.0123 * k, b"OS 16\n" if k % 2 else b"OS 32\n") for k in range(10)]
    p, texts, ss = parse(talk(m, cdc, cmds, 0.25))
    assert any(i > 0 for i in cut), cut       # at least one restart cut a scan after its first conversion
    assert sum(t.startswith("# OK OS") for t in texts) == 10
    assert len(ss) > 120 and [s.values for s in ss if s.values != VALUES] == []


def test_2khz_binary_stream_with_fast_hsi():
    m = machine(hsi_error_ppm=17000)
    cdc = m.usb.cdc
    cdc.open(115200)
    data = talk(m, cdc, [(0.05, b"RATE 2000\n"), (0.1, b"MODE BIN\n"), (1.1, b"MODE CSV;STATS\n")], 1.3)
    p, texts, ss = parse(data)
    assert p.bad_crc == 0 and p.garbage_bytes == 0
    b = [s for s in ss if s.binary]
    assert len(b) > 1800
    assert all(y.seq == x.seq + 1 for x, y in zip(b, b[1:]))
    assert {(y.t_us - x.t_us) % 2**32 for x, y in zip(b[5:], b[6:])} == {500}
    assert all(s.values == VALUES for s in b)
    st = kv([t for t in texts if t.startswith("# STATS")][-1])
    assert st["dma_overrun"] == "0" and st["drop_ring"] == "0" and st["error"] == "none"
    assert int(st["isr_lag_max_us"]) < 50
