import os
import random
import re

import pytest

from fsr_hand import protocol as P
from fsr_hand.protocol import RawSample, StreamParser, TextLine
from fsr_hand.timesync import Timeline

DATA = os.path.join(os.path.dirname(__file__), "data")


def test_crc_matches_ccitt_false_check_value():
    assert P.crc16(b"123456789") == 0x29B1


def test_csv_roundtrip():
    p = StreamParser()
    items = p.feed(P.encode_csv(7, 123456, (1, 2, 3, 65520)))
    assert items == [RawSample(7, 123456, (1, 2, 3, 65520), 0, False)]


def test_binary_roundtrip():
    p = StreamParser()
    fr = P.encode_sample_frame(0xFFFFFFFF, 0xFFFFFFF0, (0, 100, 65520, 32768), P.FLAG_RESTART)
    assert len(fr) == 24
    assert p.feed(fr) == [RawSample(0xFFFFFFFF, 0xFFFFFFF0, (0, 100, 65520, 32768), P.FLAG_RESTART, True)]


def _mixed_stream():
    parts, expected = [], []
    parts.append(b"# FSR Hand Sensor fw 1.0.0 serial E66 board X (type HELP)\n")
    expected.append(TextLine("# FSR Hand Sensor fw 1.0.0 serial E66 board X (type HELP)", False))
    for k in range(50):
        v = (k, 2 * k, 3 * k, 65520 - k)
        parts.append(P.encode_csv(k, 5000 * k, v))
        expected.append(RawSample(k, 5000 * k, v, 0, False))
    parts.append(P.encode_text_frame("# OK MODE BIN"))
    expected.append(TextLine("# OK MODE BIN", True))
    for k in range(50, 100):
        v = (k, 7, 0, 65520)
        parts.append(P.encode_sample_frame(k, 5000 * k, v))
        expected.append(RawSample(k, 5000 * k, v, 0, True))
    parts.append(b"# OK MODE CSV\r\n")
    expected.append(TextLine("# OK MODE CSV", False))
    parts.append(P.encode_csv(100, 500000, (1, 1, 1, 1)))
    expected.append(RawSample(100, 500000, (1, 1, 1, 1), 0, False))
    return b"".join(parts), expected


def test_mixed_stream_any_chunking():
    data, expected = _mixed_stream()
    rng = random.Random(3)
    for trial in range(30):
        p = StreamParser()
        out, i = [], 0
        while i < len(data):
            n = 1 if trial == 0 else rng.randint(1, 80)
            out += p.feed(data[i:i + n])
            i += n
        assert out == expected
        assert p.bad_crc == p.bad_lines == p.garbage_bytes == 0


def test_corrupted_frames_are_skipped_and_parser_resyncs():
    good = [P.encode_sample_frame(k, k * 1000, (k, k, k, k)) for k in range(20)]
    bad = bytearray(good[5])
    bad[10] ^= 0xFF  # payload corruption -> CRC fails
    data = b"".join(good[:5]) + bytes(bad) + b"\x00\x13garbage" + b"".join(good[6:])
    p = StreamParser()
    out = p.feed(data)
    assert [s.seq for s in out] == [0, 1, 2, 3, 4] + list(range(6, 20))
    assert p.bad_crc >= 1


def test_line_cut_by_binary_frame_is_rejected():
    # e.g. host opened the port mid-line, or a mode switch: "...,200,30" then a frame
    p = StreamParser()
    out = p.feed(b"45,200,30" + P.encode_sample_frame(1, 2, (3, 4, 5, 6)))
    assert out == [RawSample(1, 2, (3, 4, 5, 6), 0, True)]
    assert p.bad_lines == 1


def test_invalid_csv_lines():
    p = StreamParser()
    out = p.feed(b"1,2,3\nhello\n1,2,3,4,5,70000\n-1,2,3,4,5,6\n\n9,9,9,9,9,9\n")
    assert out == [RawSample(9, 9, (9, 9, 9, 9), 0, False)]
    assert p.bad_lines == 4


def test_overlong_garbage_line_is_dropped():
    p = StreamParser()
    assert p.feed(b"x" * 2000) == []
    assert p.garbage_bytes == 2000
    assert p.feed(b"\n1,2,3,4,5,6\n") == [RawSample(1, 2, (3, 4, 5, 6), 0, False)]


def test_unknown_frame_type_is_skipped():
    p = StreamParser()
    out = p.feed(P.encode_frame(0x7E, b"future") + P.encode_csv(1, 2, (3, 4, 5, 6)))
    assert out == [RawSample(1, 2, (3, 4, 5, 6), 0, False)]
    assert p.unknown_frames == 1


# --- real firmware output, captured by the emulator smoke tests (same command schedule) ---------
#   rp2040js_stream.bin  RP2040 board, fw 1.1.0:   fsr_usb_rp2040/firmware/test/run_emulator_smoke.sh
#   ch32emu_stream.bin   CH32X035 board, fw 2.0.0: fsr_usb_ch32x035/firmware/test/run_emulator_smoke.sh
# FSR_EMU_DUMP=<file> checks a fresh dump from either script instead.
EMU_DUMPS = ([os.environ["FSR_EMU_DUMP"]] if os.environ.get("FSR_EMU_DUMP")
             else [os.path.join(DATA, n) for n in ("rp2040js_stream.bin", "ch32emu_stream.bin")])


@pytest.mark.parametrize("path", EMU_DUMPS, ids=os.path.basename)
def test_real_firmware_stream_from_emulator(path):
    if not os.path.exists(path):
        pytest.skip("no emulator dump")
    data = open(path, "rb").read()
    p = StreamParser()
    items = []
    for i in range(0, len(data), 64):  # USB full-speed packet size
        items += p.feed(data[i:i + 64])
    assert p.bad_crc == 0 and p.garbage_bytes == 0
    assert p.bad_lines <= 1  # at most a cut stale packet in front of a banner after a reopen
    assert isinstance(items[0], TextLine) and items[0].text.startswith("# FSR Hand Sensor fw")
    banner = re.match(r"# FSR Hand Sensor fw (\d+\.\d+\.\d+) serial ([0-9A-F]+) board (\S+) \(type HELP\)$",
                      items[0].text)
    assert banner, items[0].text
    texts = [it.text for it in items if isinstance(it, TextLine)]
    samples = [it for it in items if isinstance(it, RawSample)]
    assert "# INFO begin" in texts and "# INFO end" in texts
    assert "# fw_version=" + banner.group(1) in texts and "# board=" + banner.group(3) in texts
    assert texts.count(items[0].text) == 3  # boot + two reopens
    assert any(t.startswith("# ERR reply overflow") for t in texts)        # the smoke test's reply flood
    assert "reply_overflow=0" not in [t for t in texts if t.startswith("# STATS")][-1]
    assert any(t.startswith("# OK MODE BIN") for t in texts)
    assert any(s.binary for s in samples) and any(not s.binary for s in samples)
    # sample spacing is exact: 200 Hz, 1 kHz, 2 kHz phases of the smoke test
    dts = [(b.t_us - a.t_us) % 2**32 for a, b in zip(samples, samples[1:]) if b.seq == a.seq + 1]
    assert {5000, 1000, 500} <= set(dts)
    odd = [d for d in dts if d not in (5000, 1000, 500)]
    assert len(odd) <= 4  # only at the RATE / OS changes (sampler restart)
    # seq gaps: the DTR-off period (~200 frames at 1 kHz), the reopen after a stalled host, and a few
    # frames that yielded to the reply flood
    gaps = [b.seq - a.seq - 1 for a, b in zip(samples, samples[1:]) if b.seq != a.seq + 1]
    assert len(gaps) >= 2 and 150 < gaps[0] < 260
    tl = Timeline()
    out = [tl.push(s, t_rx=1000.0 + k * 1e-3) for k, s in enumerate(samples)]
    assert tl.dropped == sum(gaps) and tl.restarts == 0
    assert all(b.t_dev_us > a.t_dev_us for a, b in zip(out, out[1:]))
    # scaling: emulator ADC codes 1000,2000,3000,4000 -> x16
    assert samples[5].values == (16000, 32000, 48000, 64000)


def test_banner_glued_to_a_cut_sample_line_is_still_a_banner():
    # the one USB packet in flight when the port was opened ended mid-line (firmware 1.0.0 had no
    # newline before the banner): the fragment is dropped, the banner survives
    p = StreamParser()
    items = p.feed(b"40211,20101,0,1834,40211,65520\n40212,20106# FSR Hand Sensor fw 1.0.0 serial E66 "
                   b"board X (type HELP)\n# seq,t_us,f1,f2,f3,f4\n" + P.encode_csv(1, 5000, (1, 2, 3, 4)))
    assert [type(i).__name__ for i in items] == ["RawSample", "TextLine", "TextLine", "RawSample"]
    assert items[1].text.startswith("# FSR Hand Sensor fw 1.0.0 serial E66")
    assert p.bad_lines == 1


def test_newline_before_banner_is_harmless():
    p = StreamParser()
    items = p.feed(b"40212,20106\n# FSR Hand Sensor fw 1.1.0 serial E66 board X (type HELP)\n")
    assert [i.text for i in items if isinstance(i, TextLine)] == ["# FSR Hand Sensor fw 1.1.0 serial E66 board X (type HELP)"]
    assert p.bad_lines == 1  # the cut sample line
