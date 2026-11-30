# SPDX-License-Identifier: MIT
"""Protocol compatibility of the CH32X035 firmware core with the shared host library.

Runs build/host/fsr_host -- the firmware's portable core (src/core: command parser, CSV/binary
framing, reply queue, sampler bookkeeping, timestamps) with a fake ADC, served on a Linux pty --
and drives it with the real ``fsr_hand`` package from ``hardware/host`` (pyserial code path,
FsrHand, StreamParser, Timeline/ClockSync), exactly as a user's program would drive the board.

Run with test/run_host_tests.sh (builds fsr_host first), or:
    make host && python3 -m pytest -q test/test_host_pty.py
"""
import os
import select
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.dirname(HERE)
HOST_PKG = os.path.normpath(os.path.join(FW, "..", "..", "host"))
FSR_HOST = os.environ.get("FSR_HOST_BIN") or os.path.join(FW, "build", "host", "fsr_host")
sys.path.insert(0, HOST_PKG)

serial = pytest.importorskip("serial")
pytestmark = [
    pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs a Linux pty"),
    pytest.mark.skipif(not os.path.exists(FSR_HOST), reason="build/host/fsr_host missing (make host)"),
]

from fsr_hand import protocol as P  # noqa: E402
from fsr_hand.device import FsrError, FsrHand  # noqa: E402

SERIAL = "0123456789ABCDEF01234567"
ADC = (1000, 2000, 3000, 4000)   # fake ADC codes -> values x16
VALUES = tuple(16 * a for a in ADC)


class Board:
    """One fsr_host process; .link is the stable path of its pty (like /dev/fsr_hand)."""

    def __init__(self, tmp_path, *args):
        self.link = str(tmp_path / "ttyFSR")
        self.proc = subprocess.Popen([FSR_HOST, "--link", self.link, "--serial", SERIAL,
                                      "--adc", ",".join(map(str, ADC))] + list(args),
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.lines = []
        self.wait_for("PTY ", 5.0)

    def wait_for(self, prefix, timeout):
        end = time.monotonic() + timeout
        for ln in self.lines:
            if ln.startswith(prefix):
                self.lines.remove(ln)
                return ln
        while time.monotonic() < end:
            r, _, _ = select.select([self.proc.stdout], [], [], 0.05)
            if r:
                raw = self.proc.stdout.readline()
                if not raw:
                    break
                ln = raw.decode().strip()
                if ln.startswith(prefix):
                    return ln
                self.lines.append(ln)
        raise AssertionError("no %r from fsr_host within %.1f s (got %r)" % (prefix, timeout, self.lines))

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


@pytest.fixture
def board(tmp_path):
    b = Board(tmp_path)
    yield b
    b.close()


def take(h, n, timeout=5.0):
    out = []
    end = time.monotonic() + timeout
    while len(out) < n and time.monotonic() < end:
        s = h.read(timeout=0.2)
        if s is not None:
            out.append(s)
    assert len(out) == n, "only %d of %d samples" % (len(out), n)
    return out


def test_banner_info_stream(board):
    with FsrHand(port=board.link, clock=time.monotonic) as h:
        ss = take(h, 60)
        assert h.banner.startswith("# FSR Hand Sensor fw 2.0.0 serial %s board ch32x035f7p6" % SERIAL)
        assert h.serial_number == SERIAL
        assert h.discarded_before_sync == 0
        assert [b.seq - a.seq for a, b in zip(ss, ss[1:])] == [1] * 59
        assert all(b.t_dev_us - a.t_dev_us == 5000 for a, b in zip(ss, ss[1:]))
        assert all(s.values == VALUES for s in ss)
        assert not any(s.binary for s in ss)
        info = h.info()
        assert info["product"] == "FSR Hand Sensor"
        assert info["board"] == "ch32x035f7p6"
        assert info["fw_version"] == "2.0.0"
        assert info["usb_serial"] == SERIAL
        assert info["usb_id"] == "1a86:fe0c"
        assert info["rate_hz"] == 200 and info["rate_actual_hz"] == 200.0
        assert info["oversample"] == 16 and info["oversample_requested"] == 16
        assert info["adc_rate_hz"] == 12800.0
        assert info["full_scale"] == 65520
        assert info["clock_tolerance_ppm"] == 17000
        assert "+-1.7 %" in info["clock"]
        assert info["pins"] == "F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12"
        assert info["columns"] == "seq,t_us,f1,f2,f3,f4"
        assert info["reset_cause"] == "power_on"
        assert info["stats"]["error"] == "none"
        assert info["stats"]["dma_overrun"] == 0 and info["stats"]["drop_ring"] == 0
        # the host library recognises the board from the banner / INFO
        board_obj = getattr(h, "board", None)
        if board_obj is not None:
            assert board_obj.key == "ch32x035"
        st = h.stats()
        assert st["error"] == "none" and st["frames"] >= 60 and st["sent"] >= 60


def test_rate_oversampling_modes_errors(board):
    with FsrHand(port=board.link, clock=time.monotonic) as h:
        take(h, 5)
        assert h.set_rate(1000) == {"rate_hz": 1000, "oversample": 16, "rate_actual_hz": 1000.0}
        h.clear()
        ss = take(h, 400)
        tail = ss[10:]
        assert all(b.t_dev_us - a.t_dev_us == 1000 for a, b in zip(tail, tail[1:]))
        assert all(s.values == VALUES for s in tail)
        h.set_mode("bin")
        h.clear()
        ss = take(h, 300)
        tail = [s for s in ss if s.binary]
        assert len(tail) > 250
        assert all(b.t_dev_us - a.t_dev_us == 1000 for a, b in zip(tail, tail[1:]))
        assert all(s.values == VALUES for s in tail)
        # the ADC limit (200 kS/s): 2 kHz x 256 is lowered to 16
        assert h.set_rate(2000) == {"rate_hz": 2000, "oversample": 16, "rate_actual_hz": 2000.0}
        assert h.set_oversample(256)["oversample"] == 16
        h.clear()
        ss = take(h, 600)
        tail = [s for s in ss[20:] if s.binary]
        assert all(b.t_dev_us - a.t_dev_us == 500 for a, b in zip(tail, tail[1:]) if b.seq == a.seq + 1)
        assert h.set_rate(3)["rate_actual_hz"] == 3.0
        assert h.set_oversample(1) == {"rate_hz": 3, "oversample": 1, "rate_actual_hz": 3.0}
        with pytest.raises(FsrError):
            h.command("RATE 99999")
        with pytest.raises(FsrError):
            h.command("OS 3")
        with pytest.raises(FsrError):
            h.command("NOPE")
        assert h.set_rate(200)["oversample"] == 1
        assert h.set_oversample(16)["oversample"] == 16
        h.set_mode("csv")
        h.clear()
        ss = take(h, 30)
        assert not ss[-1].binary
        st = h.stats()
        assert st["error"] == "none" and st["dma_overrun"] == 0


def _raw_open(path):
    s = serial.Serial(path, 115200, timeout=0.1)
    time.sleep(0.15)
    return s


def _read_for(s, seconds):
    data = b""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        data += s.read(4096)
    return data


def test_reply_overflow_echo_and_reopen_after_stall(board):
    # a burst of replies bigger than the 3 kB queue is cut, never silently
    s = _raw_open(board.link)
    s.write(b"HELP;HELP;HELP;HELP;HELP;HELP;HELP;INFO\n")
    data = _read_for(s, 0.6)
    p = P.StreamParser()
    items = p.feed(data)
    texts = [i.text for i in items if isinstance(i, P.TextLine)]
    assert sum(t.startswith("# ERR reply overflow: output truncated") for t in texts) == 1
    assert p.bad_crc == 0
    # echoed data lines and replies (a tty echo) get no reply
    s.write(b"12,34,5,6,7,8\n# OK RATE\n\n;;\r\n")
    data = _read_for(s, 0.4)
    assert b"# ERR" not in data and b"# OK" not in data
    s.write(b"STATS\n")
    data = _read_for(s, 0.4)
    stats = [ln for ln in data.split(b"\n") if ln.startswith(b"# STATS")]
    assert stats and b"reply_overflow=0 " not in stats[-1]
    # stop reading for a second while the board streams at 2 kHz: its 2 kB buffer and the pty fill up
    s.write(b"RATE 2000\n")
    time.sleep(1.5)
    s.close()
    time.sleep(0.2)
    with FsrHand(port=board.link, clock=time.monotonic) as h:
        ss = take(h, 50)
        assert h.banner.startswith("# FSR Hand Sensor fw 2.0.0")
        assert h.discarded_before_sync <= 1   # at most one stale piece ahead of the banner
        assert [b.seq - a.seq for a, b in zip(ss, ss[1:])] == [1] * 49
        st = h.stats()
        assert st["drop_usb"] > 0          # frames the stalled reader could not take
        assert st["reply_overflow"] > 0
        assert st["error"] == "none"       # neither is an internal error
        h.set_rate(200)
        h.clear_errors()
        assert h.stats()["reply_overflow"] == 0


def test_boot_command(tmp_path):
    b = Board(tmp_path, "--boot-exit")
    try:
        h = FsrHand(port=b.link, clock=time.monotonic, auto_reconnect=False)
        take(h, 5)
        lines = h._transact("BOOT", lambda t: t.startswith("# OK"), 1.0)
        assert lines[-1].startswith("# OK BOOT entering USB ISP bootloader")
        b.wait_for("EVENT boot", 2.0)
        assert b.proc.wait(timeout=2) == 42
        h.close()
    finally:
        b.close()


def test_enter_bootloader_api(tmp_path):
    b = Board(tmp_path, "--boot-exit")
    try:
        with FsrHand(port=b.link, clock=time.monotonic) as h:
            take(h, 3)
            h.enter_bootloader()
            assert h.closed
        b.wait_for("EVENT boot", 2.0)
        assert b.proc.wait(timeout=2) == 42
    finally:
        b.close()


def test_1200_baud_touch(tmp_path):
    b = Board(tmp_path, "--boot-exit")
    try:
        s = _raw_open(b.link)
        s.baudrate = 1200   # what `stty -F /dev/ttyACM0 1200` does
        b.wait_for("EVENT boot", 2.0)
        assert b.proc.wait(timeout=2) == 42
        s.close()
    finally:
        b.close()


def test_reboot_and_bootloader_round_trip_reconnect(tmp_path):
    # REBOOT: the port disappears and comes back; the reader reconnects by itself and the
    # device's frame counter starts again from 0. BOOT without --boot-exit: the pty stays gone
    # for --boot-ms (the ISP bootloader idling out), then the application is back.
    b = Board(tmp_path, "--reboot-ms", "300", "--boot-ms", "1500")
    try:
        with FsrHand(port=b.link, clock=time.monotonic) as h:
            ss = take(h, 20)
            h._write(b"REBOOT\n")
            b.wait_for("EVENT reboot", 2.0)
            end = time.monotonic() + 8
            while h.reconnects < 1 and time.monotonic() < end:
                time.sleep(0.05)
            assert h.reconnects == 1
            h.clear()
            ss = take(h, 20)
            assert ss[-1].seq - ss[0].seq == 19
            assert h.info()["reset_cause"] == "software"
            h._write(b"BOOT\n")
            b.wait_for("EVENT boot", 2.0)
            end = time.monotonic() + 10
            while h.reconnects < 2 and time.monotonic() < end:
                time.sleep(0.05)
            assert h.reconnects == 2
            take(h, 10)
            assert h.info()["fw_version"] == "2.0.0"
    finally:
        b.close()


def test_hsi_clock_error_is_tracked_by_host(tmp_path):
    # The CH32X035 runs from its internal RC oscillator: device time can be off by ~1-2 %.
    # Simulate a device clock 1.5 % fast; the host's clock sync must follow it.
    b = Board(tmp_path, "--drift-ppm", "15000")
    try:
        with FsrHand(port=b.link, clock=time.monotonic) as h:
            h.set_rate(500)
            h.clear()
            take(h, 2600, timeout=10)   # > 5 s of 500 Hz
            hs = h.host_stats()
            if "clock_drift_ppm" not in hs:
                pytest.skip("host library has no drift estimate")
            # host seconds per device second, minus 1 (fsr_hand.timesync convention)
            assert abs(hs["clock_drift_ppm"] - (1 / 1.015 - 1) * 1e6) < 1000, hs
            s = h.read(timeout=1.0)
            # mapped host time of the newest sample close to its arrival (local pty, ~ms latency)
            assert abs(s.t_host - s.t_rx) < 0.05
    finally:
        b.close()
