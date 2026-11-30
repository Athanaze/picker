import time

import pytest

from fsr_hand.device import FsrError, FsrHand, parse_kv
from fsr_hand.fake import FakeFsrSerial, VirtualClock


def _hand(**fake_kw):
    clk = VirtualClock(t0=5000.0)
    made = []

    def factory(_port):
        f = FakeFsrSerial(clk, **fake_kw)
        made.append(f)
        return f

    h = FsrHand(port="fake", serial_factory=factory, clock=clk, sync_timeout=0.5)
    return h, clk, made


def _take(h, n, timeout=5.0):
    out = []
    end = time.monotonic() + timeout
    while len(out) < n and time.monotonic() < end:
        s = h.read(timeout=0.2)
        if s is not None:
            out.append(s)
    assert len(out) == n, "only %d samples" % len(out)
    return out


def test_stream_banner_sync_wrap_and_host_time():
    h, clk, made = _hand()
    try:
        ss = _take(h, 1500)
        dev = made[0]
        assert h.banner.startswith("# FSR Hand Sensor fw")
        assert h.serial_number == dev.serial_number
        assert h.discarded_before_sync == 1  # the stale line left in the endpoint buffer
        assert [b.seq - a.seq for a, b in zip(ss, ss[1:])] == [1] * (len(ss) - 1)
        assert ss[0].seq < 2**32 < ss[-1].seq  # the fake starts 300 frames before the u32 wrap
        assert all(b.t_dev_us - a.t_dev_us == 5000 for a, b in zip(ss, ss[1:]))
        assert sum(s.dropped for s in ss) == 0
        # host-time estimate vs the fake's true host time of each sample centre
        errs = [s.t_host - dev.host_of_dev(s.t_dev_us) for s in ss[400:]]
        assert max(abs(e) for e in errs) < 0.003
    finally:
        h.close()


def test_commands_info_rate_mode():
    h, clk, made = _hand()
    try:
        _take(h, 5)
        info = h.info()
        assert info["product"] == "FSR Hand Sensor" and info["rate_hz"] == 200
        assert info["stats"]["error"] == "none"
        cfg = h.set_rate(1000)
        assert cfg == {"rate_hz": 1000, "oversample": 16, "rate_actual_hz": 1000.0}
        h.set_mode("bin")
        h.clear()
        ss = _take(h, 200)
        tail = [s for s in ss if s.binary]
        assert len(tail) > 150
        assert all(b.t_dev_us - a.t_dev_us == 1000 for a, b in zip(tail, tail[1:]))
        assert h.stats()["error"] == "none"
        with pytest.raises(FsrError):
            h.command("RATE 99999")
        with pytest.raises(FsrError):
            h.command("NOPE")
        h.set_mode("csv")
        h.clear()
        ss = _take(h, 50)
        assert not ss[-1].binary
    finally:
        h.close()


def test_callback_and_latest():
    h, clk, made = _hand()
    got = []
    h.add_callback(got.append)
    try:
        h.clear()
        _take(h, 20)
        assert len(got) >= 20 and h.latest().seq >= got[19].seq
    finally:
        h.close()


def test_reconnect_after_boot_or_unplug():
    h, clk, made = _hand()
    try:
        _take(h, 10)
        made[0]._die_at = clk() + 0.01  # simulate unplug / reset
        end = time.monotonic() + 10
        while h.reconnects == 0 and time.monotonic() < end:
            time.sleep(0.05)
        assert h.reconnects == 1 and len(made) == 2
        h.clear()
        ss = _take(h, 20)
        assert ss[-1].epoch >= 1 or any(s.restart for s in ss)
    finally:
        h.close()


def test_enter_bootloader_closes():
    h, clk, made = _hand()
    _take(h, 3)
    h.enter_bootloader()
    assert h.closed
    assert any(b"BOOT" in w for w in made[0].written)


def test_parse_kv():
    assert parse_kv("# STATS frames=10 sent=9 error=none") == {"frames": "10", "sent": "9", "error": "none"}


def test_close_restores_csv_mode():
    h, clk, made = _hand()
    _take(h, 3)
    h.set_mode("bin")
    h.close()
    assert made[0].written[-1] == b"MODE CSV\n"


@pytest.mark.parametrize("banner_newline", [False, True])
def test_stale_partial_packet_before_banner_costs_no_samples(banner_newline):
    # firmware 1.0.0 (no newline) glued the banner to a cut sample line; the reader must still sync on
    # it at once instead of waiting sync_timeout (0.5 s = 100 samples at 200 Hz)
    h, clk, made = _hand(stale_bytes=b"40211,20101,0,1834,40211,65520\n40212,20106",
                         banner_newline=banner_newline)
    try:
        ss = _take(h, 120)
        assert h.banner.startswith("# FSR Hand Sensor fw") and h.serial_number == made[0].serial_number
        assert h.discarded_before_sync == 1  # only the complete stale line before the banner
        assert h.parser.bad_lines == 1       # the cut one
        assert ss[0].seq == 0xFFFFFFFF - 300   # the fake's very first frame: nothing was thrown away
    finally:
        h.close()


# ---- both boards ---------------------------------------------------------------------------------

def test_ch32_board_recognised_from_banner_and_its_rc_clock_tracked():
    h, clk, made = _hand(board="ch32x035")  # the fake's device clock runs 1.2 % fast
    try:
        ss = _take(h, 1600)
        dev = made[0]
        assert h.board.key == "ch32x035" and h.board_name == "ch32x035f7p6"
        assert h.serial_number == dev.serial_number and len(dev.serial_number) == 24  # 96-bit UID as hex
        hs = h.host_stats()
        assert hs["board"] == "ch32x035" and hs["clock_max_drift_ppm"] == 30000 and hs["clock_widened"] == 0
        assert abs(hs["clock_drift_ppm"] - (1 / 1.012 - 1) * 1e6) < 300
        errs = [s.t_host - dev.host_of_dev(s.t_dev_us) for s in ss[600:]]  # from 3 s on
        assert max(abs(e) for e in errs) < 0.003
        assert all(b.t_dev_us - a.t_dev_us == 5000 for a, b in zip(ss, ss[1:]))  # device time stays jitter-free
    finally:
        h.close()


def test_ch32_info_fields_and_announced_clock_tolerance():
    h, clk, made = _hand(board="ch32x035")
    try:
        _take(h, 5)
        info = h.info()
        assert info["board"] == "ch32x035f7p6" and info["fw_version"] == "2.0.0" and info["usb_id"] == "1a86:fe0c"
        assert info["clock_tolerance_ppm"] == 17000 and "HSI" in info["clock"] and info["flash_kb"] == 48
        assert h.clock_tolerance_ppm == 17000
        assert h.timeline.clock.max_drift_ppm == 34000  # 2 x the announced tolerance beats the 3 % default
    finally:
        h.close()


def test_rp2040_board_keeps_the_crystal_clamp():
    h, clk, made = _hand()
    try:
        _take(h, 5)
        assert h.board.key == "rp2040" and h.timeline.clock.max_drift_ppm == 500
        assert h.info()["board"] == "FSR-USB-RP2040" and h.timeline.clock.max_drift_ppm == 500
    finally:
        h.close()


def test_a_clock_sync_passed_in_keeps_its_settings():
    from fsr_hand.timesync import ClockSync
    clk = VirtualClock(t0=5000.0)
    cs = ClockSync(max_drift_ppm=123.0, auto_widen=False)
    h = FsrHand(port="fake", serial_factory=lambda _p: FakeFsrSerial(clk, board="ch32x035", drift_ppm=50),
                clock=clk, clock_sync=cs)
    try:
        _take(h, 50)
        assert h.board.key == "ch32x035" and cs.max_drift_ppm == 123.0
    finally:
        h.close()


class _Port:
    def __init__(self, device, vid, pid, product, serial, manufacturer="picker"):
        self.device, self.vid, self.pid, self.product = device, vid, pid, product
        self.serial_number, self.manufacturer, self.location = serial, manufacturer, "1-1"


def test_find_devices_matches_both_boards_and_nothing_else(monkeypatch):
    from fsr_hand import device as D
    ports = [
        _Port("/dev/ttyACM0", 0x2E8A, 0x000A, "FSR Hand Sensor", "E6614103E7452D2F", "fsr_usb_rp2040"),
        _Port("/dev/ttyACM1", 0x1A86, 0xFE0C, "FSR Hand Sensor", "0123456789ABCDEF01234567"),
        _Port("/dev/ttyACM2", 0x1A86, 0xFE0C, "Some other WCH CDC gadget", "X"),  # same WCH example ID
        _Port("/dev/ttyUSB0", 0x1A86, 0x7523, "USB Serial", None),                # a CH340 adapter
        _Port("/dev/ttyACM3", 0x2E8A, 0x000A, "Pico", "E1"),                      # another Pico-SDK device
    ]
    monkeypatch.setattr(D.list_ports, "comports", lambda: ports)
    devs = D.find_devices()
    assert [(d.port, d.board.key) for d in devs] == [("/dev/ttyACM0", "rp2040"), ("/dev/ttyACM1", "ch32x035")]
    from fsr_hand.boards import CH32X035
    assert [d.port for d in D.find_devices(board=CH32X035)] == ["/dev/ttyACM1"]
    assert [d.port for d in D.find_devices(vid=0x2E8A, pid=0x000A)] == ["/dev/ttyACM0"]
    assert [d.port for d in D.find_devices("0123456789abcdef01234567")] == ["/dev/ttyACM1"]
    with pytest.raises(FsrError, match="several FSR Hand Sensors"):
        D.resolve_port()


def test_no_board_error_points_at_a_board_in_its_bootloader(monkeypatch):
    from fsr_hand import device as D
    from fsr_hand.boards import CH32X035
    monkeypatch.setattr(D.list_ports, "comports", lambda: [])
    monkeypatch.setattr(D, "UDEV_LINK", "/nonexistent/fsr_hand")
    monkeypatch.setattr(D, "bootloaders_present", lambda: [(CH32X035, (0x1A86, 0x55E0))])
    with pytest.raises(FsrError, match=r"2e8a:000a or 1a86:fe0c.*1a86:55e0.*fsr-hand flash"):
        D.resolve_port()
