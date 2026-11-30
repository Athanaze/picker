"""Real pyserial code path against a pseudo-terminal that plays the board."""
import os
import sys
import threading
import time

import pytest

from fsr_hand import protocol as P
from fsr_hand.device import FsrHand

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs a Linux pty")
serial = pytest.importorskip("serial")


def _board(master_fd, stop, rate_box):
    time.sleep(0.3)  # the real board greets when the port is opened (pyserial flushes older input)
    os.write(master_fd, b"23,4567,100,200,300,400\n# FSR Hand Sensor fw 1.0.0 serial PTY0000000000001 board X (type HELP)\n"
                        b"# seq,t_us,f1,f2,f3,f4\n")
    seq, t_us, buf = 0, 1_000_000, b""
    next_t = time.monotonic()
    while not stop.is_set():
        per = 1.0 / rate_box[0]
        now = time.monotonic()
        while next_t <= now:
            os.write(master_fd, P.encode_csv(seq, t_us, (seq % 65521, 1000, 2000, 3000)))
            seq += 1
            t_us += int(round(per * 1e6))
            next_t += per
        try:
            import select
            r, _, _ = select.select([master_fd], [], [], 0.002)
            if r:
                buf += os.read(master_fd, 1024)
        except OSError:
            break
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = line.strip().upper()
            if line.startswith(b"RATE"):
                rate_box[0] = int(line.split()[1])
                os.write(master_fd, b"# OK RATE rate_hz=%d oversample=16 rate_actual_hz=%d.000\n"
                         % (rate_box[0], rate_box[0]))


def test_pyserial_on_pty():
    import tty
    master, slave = os.openpty()
    tty.setraw(slave)
    stop = threading.Event()
    rate = [200]
    th = threading.Thread(target=_board, args=(master, stop, rate), daemon=True)
    th.start()
    try:
        with FsrHand(port=os.ttyname(slave), clock=time.monotonic) as h:
            ss = [h.read(timeout=2.0) for _ in range(40)]
            assert all(s is not None for s in ss)
            assert h.banner.startswith("# FSR Hand Sensor fw") and h.serial_number == "PTY0000000000001"
            assert h.discarded_before_sync == 1  # the stale partial line before the banner
            assert [b.seq - a.seq for a, b in zip(ss, ss[1:])] == [1] * 39
            assert h.set_rate(1000)["rate_hz"] == 1000
            h.clear()
            ss = [h.read(timeout=2.0) for _ in range(300)]
            assert all(b.t_dev_us - a.t_dev_us == 1000 for a, b in zip(ss[5:], ss[6:]))
            # host time tracks arrival closely on a local pty
            assert abs(ss[-1].t_host - ss[-1].t_rx) < 0.05
    finally:
        stop.set()
        th.join(timeout=2)
        os.close(slave)
        os.close(master)
