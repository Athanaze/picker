# SPDX-License-Identifier: MIT
"""Run the real firmware (fsr_usb_ch32x035.elf) on the virtual CH32X035 and capture a grasp.

  <emulator venv python> -I emu_capture.py [OUT]       (default: data/emu_grasp_capture.txt here)

The four FSR inputs follow the scripted grasp of grasp_profile.py (ADC channels 0, 1, 4, 5 =
PA0/PA1/PA4/PA5 = F1..F4), with 1 LSB of Gaussian ADC noise. The device clock (HSI) runs 0.8 %
fast against the USB host, as a real chip may. Everything the firmware sends on its USB serial
port is written to OUT, after a first line "# scenario_t0_us=<device microseconds at t = 0>".
fig_emu_grasp.py turns it into the figure. The same ELF gives the same file on every run.

The emulator venv: hardware/fsr_usb_ch32x035/firmware/test/emu/ensure_venv.sh prints its python.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
FW = os.path.join(HW, "fsr_usb_ch32x035", "firmware")
sys.path.insert(0, os.path.join(FW, "test", "emu"))
sys.path.insert(0, HERE)
from ch32emu import Machine  # noqa: E402
from ch32emu.machine import HSI_HZ  # noqa: E402

import grasp_profile as G  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data", "emu_grasp_capture.txt")
CHANNELS = (0, 1, 4, 5)     # F1..F4

m = Machine(os.path.join(FW, "fsr_usb_ch32x035.elf"), uid=bytes.fromhex("3a7c1e0590b24d6f81c2e3a4"),
            hsi_error_ppm=+8000, quiet_warnings=True, seed=7)
m.adc_noise_lsb = 1.0
for ch in CHANNELS:
    m.set_adc(ch, 0)
assert m.usb.wait_configured(1.0), "no USB enumeration"
cdc = m.usb.cdc
cdc.open(115200)
m.run_for(0.3)
t0 = m.seconds + 0.2                      # the scenario starts 0.2 s after the port is open
for i, ch in enumerate(CHANNELS):
    m.set_adc(ch, G.adc_function(i, t0))
rx = bytearray(cdc.read())
while m.seconds < t0 + G.DURATION + 0.3:
    m.run_for(0.05)
    rx += cdc.read()
assert not m.faults and m.state == "running", (m.faults, m.state)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "wb") as f:
    # the firmware's t_us counts from the moment it started SysTick (as in ch32emu_smoke.py)
    systick_zero = (m.now() - m.systick.count() * m.hdiv) / HSI_HZ
    f.write(b"# scenario_t0_us=%d (firmware t_us at t = 0; ch32emu, HSI +8000 ppm, ADC noise 1 LSB)\n"
            % round((t0 - systick_zero) * 1e6))
    f.write(bytes(rx))
print(f"{OUT}: {len(rx)} bytes, device time {m.seconds:.2f} s")
