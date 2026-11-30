"""The host library against the CH32X035 firmware's own protocol core, built for Linux on a pty.

``hardware/fsr_usb_ch32x035/firmware``: ``make host`` builds ``build/host/fsr_host``, the same protocol engine
and sampler as the board, with a fake ADC and a 48 MHz tick that can run fast or slow like the chip's RC
oscillator. Skipped when that binary has not been built (set FSR_HOST_FW_PTY to use another path).
"""
import os
import subprocess
import sys
import time

import pytest

from fsr_hand.boards import CH32X035
from fsr_hand.device import FsrHand

EXE = os.environ.get("FSR_HOST_FW_PTY") or os.path.join(
    os.path.dirname(__file__), "..", "..", "fsr_usb_ch32x035", "firmware", "build", "host", "fsr_host")

pytestmark = [pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs a Linux pty"),
              pytest.mark.skipif(not os.access(EXE, os.X_OK), reason="CH32 firmware host build not found (make host)")]
pytest.importorskip("serial")


def test_ch32_firmware_core_on_a_pty_with_a_fast_rc_clock():
    p = subprocess.Popen([EXE, "--drift-ppm", "12000", "--max-seconds", "20"], stdout=subprocess.PIPE, text=True)
    try:
        line = p.stdout.readline().strip()
        assert line.startswith("PTY "), line
        with FsrHand(port=line[4:], clock=time.monotonic) as h:
            assert h.read(timeout=3.0) is not None
            assert h.board is CH32X035 and h.board_name == "ch32x035f7p6"
            info = h.info()
            assert info["fw_version"].startswith("2.") and info["usb_id"] == "1a86:fe0c"
            assert h.clock_tolerance_ppm == 17000 and h.timeline.clock.max_drift_ppm == 34000
            h.clear()
            ss = list(h.iter_samples(duration=6.0))
            hs = h.host_stats()
            assert len(ss) > 1000 and hs["dropped_frames"] == 0
            assert abs(hs["clock_drift_ppm"] - (1 / 1.012 - 1) * 1e6) < 600, hs["clock_drift_ppm"]
            assert hs["clock_widened"] == 0
    finally:
        p.terminate()
        p.wait(timeout=5)
