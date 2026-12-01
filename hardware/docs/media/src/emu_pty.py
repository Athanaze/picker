# SPDX-License-Identifier: MIT
"""The real firmware on the virtual CH32X035, its USB serial port bridged to a pty, the four
fingers following the scripted grasp of grasp_profile.py in a loop (one grasp every 5 s).

  <emulator venv python> -I emu_pty.py LINK      e.g. emu_pty.py ./ttyEMU
  fsr-hand --port ./ttyEMU info                  (in another terminal)

Used by term_demo.py to record the fsr-hand session shown in docs/media/data/fsr_hand_cli.gif.
The emulator runs slower than real time (about 3x on a desktop CPU), so the stream arrives slower
than from a real board; term_demo.py plays it back at the board's pace.
"""
import os
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.normpath(os.path.join(HERE, "..", "..", "..", "fsr_usb_ch32x035", "firmware"))
sys.path.insert(0, os.path.join(FW, "test", "emu"))
sys.path.insert(0, HERE)
from ch32emu import Machine  # noqa: E402
from ch32emu.__main__ import _pty_bridge  # noqa: E402

import grasp_profile as G  # noqa: E402

m = Machine(os.path.join(FW, "fsr_usb_ch32x035.elf"), uid=bytes.fromhex("3a7c1e0590b24d6f81c2e3a4"),
            hsi_error_ppm=+8000, quiet_warnings=True, seed=11)
m.adc_noise_lsb = 1.0
for i, ch in enumerate((0, 1, 4, 5)):
    m.set_adc(ch, G.adc_function(i, t0=0.0, loop=G.DURATION + 1.0))
assert m.usb.wait_configured(1.0), "no USB enumeration"
sys.exit(_pty_bridge(m, SimpleNamespace(pty=sys.argv[1], open=115200, seconds=None, no_realtime=False)))
