import json
import math
from dataclasses import asdict

import pytest

from fsr_hand import calib as C


def test_divider_formulas():
    assert C.fsr_resistance(32760) == pytest.approx(22_000)        # half scale: R_fsr == R_pd
    assert C.fsr_resistance(0) == math.inf                          # unloaded FSR (open)
    assert C.fsr_resistance(65520) == 0.0
    assert C.value_for_resistance(22_000) == pytest.approx(32760)
    for r in (500, 3_000, 22_000, 250_000):
        v = C.value_for_resistance(r)
        assert C.fsr_resistance(v) == pytest.approx(r)
        assert C.fsr_conductance_us(v) == pytest.approx(1e6 / r)
    assert C.fsr_resistance(32760, r_pd=10_000) == pytest.approx(10_000)
    assert C.best_pulldown(2_000, 200_000) == pytest.approx(20_000)


def test_fit_linear_recovers_model():
    k, g0 = 0.05, 2.0  # N per uS, no-load conductance
    pts = [(g0, 0.0)] + [(g, k * (g - g0)) for g in (20, 60, 120)]
    c = C.fit_channel(pts, "linear")
    assert c.k == pytest.approx(k) and c.g0_us == pytest.approx(g0)
    assert c.force(100) == pytest.approx(k * 98)
    assert c.force(0.5) == 0.0 and c.force(g0) == 0.0  # at and below the no-load reading
    assert g0 < c.threshold_us < 20  # the dead band ends below the lightest calibration point


def test_fit_linear_without_no_load_point_fits_the_offset():
    k, g0 = 0.05, 2.0
    c = C.fit_channel([(g, k * (g - g0)) for g in (20, 60, 120)], "linear")
    assert c.k == pytest.approx(k) and c.g0_us == pytest.approx(g0) and c.threshold_us == 0.0


def test_fit_power_recovers_model():
    a, b, g0 = 0.02, 1.15, 0.3
    pts = [(g0, 0.0)] + [(g0 + d, a * d ** b) for d in (5, 30, 90, 300)]
    c = C.fit_channel(pts)  # auto -> power with >= 3 loaded points
    assert c.model == "power"
    assert c.a == pytest.approx(a) and c.b == pytest.approx(b) and c.g0_us == pytest.approx(g0)
    assert C.check_fit(c).ok


# The case of the bug report: a fingertip shell preloads the FSR, so the no-load conductance is high and the
# calibration weights only add a little to it. The old fit (threshold 1.5 x G0, power law on absolute G) saved
# a = 2.4e-22, b = 13.15, threshold 63.45 uS and reported 0 N at every calibration point.
PRELOADED = [(42.30, 0.0), (44.12, 0.980665), (46.05, 1.96133), (47.97, 2.941995)]


@pytest.mark.parametrize("model", ["auto", "linear", "power"])
def test_fit_preloaded_sensor_reproduces_every_calibration_point(model):
    c = C.fit_channel(PRELOADED, model, noise_us=0.02)
    assert c.g0_us == pytest.approx(42.30)
    assert 42.30 < c.threshold_us < 44.12
    for g, f in PRELOADED[1:]:
        assert c.force(g) == pytest.approx(f, rel=0.05)
    assert c.force(42.30) == 0.0 and c.force(42.31) == 0.0  # inside the dead band
    chk = C.check_fit(c)
    assert chk.ok and len(chk.rows) == 3


def test_fit_mild_preload_keeps_the_lightest_contact_force():
    pts = [(3.33, 0.0), (4.5, 0.2), (10, 1.0), (25, 3.0), (40, 5.0)]  # 0.2 N = contact detection
    c = C.fit_channel(pts)
    assert c.threshold_us < 4.5
    for g, f in pts[1:]:
        assert c.force(g) == pytest.approx(f, rel=0.05)


def test_dead_band_follows_noise_but_never_reaches_the_lightest_point():
    pts = [(10.0, 0.0), (20.0, 1.0), (40.0, 3.0)]
    assert C.fit_channel(pts, noise_us=0.5).threshold_us == pytest.approx(10.0 + 1.5)   # 3 sigma
    assert C.fit_channel(pts, noise_us=0.0).threshold_us == pytest.approx(10.0 + 0.5)   # 5 % of 10 uS
    assert C.fit_channel(pts, noise_us=50.0).threshold_us == pytest.approx(10.0 + 2.0)  # capped at 20 %


def test_fit_rejects_a_loaded_point_below_the_no_load_reading():
    with pytest.raises(ValueError, match="not above the no-load"):
        C.fit_channel([(50.0, 0.0), (49.0, 1.0), (60.0, 2.0)])


def test_check_fit_flags_the_old_saved_file():
    old = C.ChannelCal("power", a=2.4e-22, b=13.15, threshold_us=63.45, points=[list(p) for p in PRELOADED],
                       zero="absolute")  # a host 1.0.0 law: power law on G itself
    chk = C.check_fit(old)
    assert len(chk.errors) == 3 and all("comes out as 0 N" in e for e in chk.errors)
    assert [fit for _, _, fit in chk.rows] == [0.0, 0.0, 0.0]
    assert any("made before host 1.1.0" in w for w in chk.warnings)


def test_check_fit_flags_inconsistent_points():
    c = C.fit_channel([(10.0, 0.0), (40.0, 1.0), (30.0, 2.0), (20.0, 3.0)])  # heavier weights read lower
    chk = C.check_fit(c)
    assert c.b < 0 and any("falls as the conductance rises" in e for e in chk.errors)
    c = C.fit_channel([(10.0, 0.0), (20.0, 1.0), (30.0, 2.0), (40.0, 3.0), (50.0, 4.0), (52.0, 8.0)])  # last one way off
    chk = C.check_fit(c)
    assert not chk.errors and any("%" in w for w in chk.warnings)


def test_rezero_moves_the_zero_and_keeps_the_sensitivity():
    cal = C.Calibration()
    cal.channels[1] = C.fit_channel(PRELOADED, "linear")
    k, band = cal.channels[1].k, cal.channels[1].threshold_us - cal.channels[1].g0_us
    drifted = 45.0  # the shell relaxed/tightened: new no-load conductance
    v = C.value_for_resistance(1e6 / drifted)
    assert cal.force_n([0, v, 0, 0])[1] > 1.0  # before: the drift reads as > 1 N
    shift = cal.rezero([0, v, 0, 0])
    assert shift[1] == pytest.approx(45.0 - 42.30) and shift[0] == 0.0
    assert cal.force_n([0, v, 0, 0])[1] == 0.0
    c = cal.channels[1]
    assert c.k == k and c.threshold_us - c.g0_us == pytest.approx(band)
    assert c.force(45.0 + 1.82) == pytest.approx(0.980665, rel=0.05)


def test_load_accepts_old_files_and_ignores_unknown_keys(tmp_path):
    p = tmp_path / "old.json"
    p.write_text('{"r_pulldown_ohm": [22000, 22000, 22000, 22000], "channels": [{"model": "power", "a": 0.02, '
                 '"b": 1.0, "threshold_us": 1.0, "points": [], "future_field": 1}]}')
    cal = C.Calibration.load(str(p))
    assert cal.channels[0].noise_us == 0.0 and cal.channels[0].g0_us == 0.0
    assert cal.channels[0].force(100.0) == pytest.approx(2.0)  # old power files (g0 = 0) mean the same


def test_calibration_save_load(tmp_path):
    cal = C.Calibration.with_pulldown(10_000)
    cal.channels[2] = C.fit_channel([(0.2, 0), (50, 1.0), (150, 3.0)], "linear")
    p = tmp_path / "cal.json"
    cal.save(str(p))
    cal2 = C.Calibration.load(str(p))
    assert cal2.r_pulldown_ohm == [10_000.0] * 4
    v = C.value_for_resistance(1e6 / 100, r_pd=10_000)  # 100 uS on F3
    f = cal2.force_n([0, 0, v, 0])
    assert f[0] == f[1] == f[3] == 0.0
    assert f[2] == pytest.approx(cal.channels[2].force(100))


# --- re-zeroing and the file format ---------------------------------------------------------------------------

# Channels as host 1.0.0 saved them (no "format" in the file, no noise_us, no zero). OLD_POWER is the power law
# on absolute G, F = a * G^b, fitted to (10, 0), (20, 1), (40, 3), (70, 6) with the old 0 N threshold 1.5 x G0.
OLD_POWER = {"model": "power", "k": 0.0, "g0_us": 0.0, "a": 0.013968191257855719, "b": 1.4363062177667483,
             "threshold_us": 15.0, "points": [[10.0, 0.0], [20.0, 1.0], [40.0, 3.0], [70.0, 6.0]]}
OLD_LINE = {"model": "linear", "k": 0.075, "g0_us": 6.666666666666664, "a": 0.0, "b": 1.0,  # fitted intercept
            "threshold_us": 7.5, "points": [[5.0, 0.0], [20.0, 1.0], [40.0, 2.5]]}
OLD_LINE_1PT = {"model": "linear", "k": 0.06666666666666667, "g0_us": 5.0, "a": 0.0, "b": 1.0,  # g0 = no-load
                "threshold_us": 7.5, "points": [[5.0, 0.0], [20.0, 1.0]]}
OLD_NONE = {"model": "none", "k": 0.0, "g0_us": 0.0, "a": 0.0, "b": 1.0, "threshold_us": 0.0, "points": []}
REPRO = [(10.0, 0.0), (20.0, 1.0), (40.0, 3.0), (70.0, 6.0)]


def _write(tmp_path, channels, **extra):
    p = tmp_path / "cal.json"
    p.write_text(json.dumps(dict({"r_pulldown_ohm": [22000.0] * 4, "channels": channels, "note": ""}, **extra)))
    return str(p)


def _raw(*g_us):
    """Raw values that read the given conductances (uS) with the 22k pull-down; 0 uS -> 0."""
    return [C.value_for_resistance(1e6 / g) if g else 0 for g in g_us]


def test_rezero_refuses_a_file_made_before_1_1_0(tmp_path):
    cal = C.Calibration.load(_write(tmp_path, [OLD_NONE, OLD_POWER, OLD_NONE, OLD_NONE]))
    c = cal.channels[1]
    before = [round(c.force(g), 3) for g in (20, 40, 70)]
    assert before == [1.032, 2.794, 6.241]  # F = a * G^b, as made
    for chans in (None, [1]):
        try:  # the same no-load reading as at calibration (10 uS): a correct re-zero changes nothing
            cal.rezero(_raw(0, 10.0, 0, 0), chans)
            msg = ""
        except ValueError as e:
            msg = str(e)
        # host 1.1.0 moved g0 to 10 uS here and then read 0.000 / 1.848 / 5.002 N, with 0 N up to 25 uS
        assert [round(c.force(g), 3) for g in (20, 40, 70)] == before
        assert (c.g0_us, c.threshold_us) == (0.0, 15.0)
        assert msg.startswith("cannot re-zero F2, nothing changed. F2 was made before host 1.1.0")
        assert "Recalibrate it to use re-zero (fsr-hand calibrate --channel 2 --update --out FILE)" in msg
    assert c.zero == "absolute"
    chk = cal.check()[1]
    assert not chk.errors and any("made before host 1.1.0" in w and "recalibrate to use re-zero" in w
                                  for w in chk.warnings)


def test_rezero_on_a_new_format_file(tmp_path):
    cal = C.Calibration()
    cal.channels[1] = C.fit_channel(REPRO, noise_us=0.2)
    p = tmp_path / "cal.json"
    cal.save(str(p))
    d = json.loads(p.read_text())
    assert d["format"] == C.FILE_FORMAT == 2 and [c["zero"] for c in d["channels"]] == ["relative"] * 4
    cal = C.Calibration.load(str(p))
    c = cal.channels[1]
    assert c.zero == "relative" and C.check_fit(c).ok
    before = [c.force(g) for g in (20, 40, 70)]
    band = c.threshold_us - c.g0_us
    assert cal.rezero(_raw(0, 10.0, 0, 0))[1] == pytest.approx(0.0, abs=1e-9)  # same zero: nothing moves
    assert [c.force(g) for g in (20, 40, 70)] == pytest.approx(before)
    assert cal.rezero(_raw(0, 12.5, 0, 0))[1] == pytest.approx(2.5)  # the preload went up by 2.5 uS
    assert [c.force(g + 2.5) for g in (20, 40, 70)] == pytest.approx(before)
    assert c.threshold_us - c.g0_us == pytest.approx(band) and c.force(12.5) == 0.0


def test_rezero_is_all_or_nothing_and_can_skip_an_old_finger(tmp_path):
    cal = C.Calibration.load(_write(tmp_path, [OLD_NONE, OLD_POWER, OLD_NONE, OLD_NONE]))
    cal.channels[0] = C.fit_channel(REPRO)  # F1 recalibrated with the new software, F2 still old
    with pytest.raises(ValueError, match=r"--channel 2 --update.*channels=\[0\]"):
        cal.rezero(_raw(12.0, 10.0, 0, 0))
    assert cal.channels[0].g0_us == pytest.approx(10.0)  # F1 not moved either
    assert cal.rezero(_raw(12.0, 10.0, 0, 0), channels=[0])[0] == pytest.approx(2.0)


def test_load_tells_unmarked_1_0_0_and_1_1_0_channels_apart(tmp_path):
    def as_1_1_0(c):  # what host 1.1.0 saved: every field except zero, no "format"
        d = asdict(c)
        del d["zero"]
        return d

    chans = [as_1_1_0(C.fit_channel(REPRO, noise_us=0.3)),           # 1.1.0 fit: g0 = the no-load reading
             dict(OLD_POWER, noise_us=0.0),                          # 1.0.0 channel kept by a 1.1.0 --update
             as_1_1_0(C.fit_channel(REPRO[1:], "linear")),           # 1.1.0 fit without a no-load point
             OLD_LINE]                                               # 1.0.0 line: fitted intercept
    cal = C.Calibration.load(_write(tmp_path, chans))
    assert [c.zero for c in cal.channels] == ["relative", "absolute", "absolute", "absolute"]
    assert C.Calibration.load(_write(tmp_path, [OLD_LINE_1PT, OLD_NONE])).channels[0].zero == "relative"
    issues = [c.rezero_issue() for c in cal.channels]
    assert issues[0] == "" and issues[1].startswith("made before host 1.1.0") and issues[3] == issues[1]
    assert issues[2].startswith("fitted without a no-load (0 N) point")


def test_load_keeps_a_1_1_0_channel_relative_after_a_1_1_0_rezero(tmp_path):
    d = asdict(C.fit_channel(REPRO, noise_us=0.3))
    del d["zero"]
    d["g0_us"] += 2.5  # what host 1.1.0 rezero() did before the user saved the file: g0 no longer = the no-load point
    d["threshold_us"] += 2.5
    broken = dict(OLD_POWER, g0_us=10.0, threshold_us=25.0)  # a 1.0.0 channel after a 1.1.0 rezero(): corrupted
    zero_g0 = dict(OLD_POWER, points=[[0.0, 0.0], [20.0, 1.0], [40.0, 3.0], [70.0, 6.0]], threshold_us=0.0)
    cal = C.Calibration.load(_write(tmp_path, [d, broken, zero_g0, OLD_NONE]))
    assert [c.zero for c in cal.channels] == ["relative", "absolute", "relative", "relative"]
    assert cal.channels[0].g0_us == pytest.approx(12.5)
    assert cal.rezero(_raw(10.0, 0, 0, 0), channels=[0])[0] == pytest.approx(-2.5)
    assert C.check_fit(cal.channels[0]).ok
    assert C.check_fit(cal.channels[1]).errors  # the 1 N point reads 0 N: check() and --units newton say so
    assert C.fit_channel(zero_g0["points"]).b == pytest.approx(OLD_POWER["b"])  # G0 = 0: 1.0.0 = 1.1.0 law


def test_resaving_an_old_file_keeps_its_old_fingers_marked(tmp_path):
    p = _write(tmp_path, [OLD_NONE, OLD_POWER, OLD_NONE, OLD_NONE])
    cal = C.Calibration.load(p)
    cal.channels[0] = C.fit_channel(REPRO)  # what calibrate --update does
    cal.save(p)
    d = json.loads(open(p).read())
    assert d["format"] == 2 and [c["zero"] for c in d["channels"][:2]] == ["relative", "absolute"]
    cal2 = C.Calibration.load(p)
    assert cal2.channels == cal.channels and cal2.channels[1].zero == "absolute"


def test_fit_without_a_no_load_point_cannot_be_rezeroed():
    for model in ("linear", "power"):
        c = C.fit_channel(REPRO[1:], model)
        assert c.zero == "absolute" and "no re-zero" in c.describe()
        assert any(w.startswith("fitted without a no-load (0 N) point") for w in C.check_fit(c).warnings)
        cal = C.Calibration()
        cal.channels[0] = c
        with pytest.raises(ValueError, match="cannot re-zero F1"):
            cal.rezero(_raw(10.0, 0, 0, 0))
    c = C.fit_channel(REPRO)
    assert c.zero == "relative" and "no re-zero" not in c.describe() and C.check_fit(c).ok


def test_load_rejects_an_unknown_format_or_zero(tmp_path):
    with pytest.raises(ValueError, match="newer than this fsr_hand"):
        C.Calibration.load(_write(tmp_path, [OLD_NONE], format=3))
    with pytest.raises(ValueError, match="F1: zero must be one of"):
        C.Calibration.load(_write(tmp_path, [dict(OLD_POWER, zero="sideways")], format=2))


def test_a_channel_cal_made_without_zero_gets_it_from_its_points():
    # a law typed in by hand: F = a * G^b on absolute G, no points. Before, it defaulted to relative, and
    # rezero() at 10 uS moved g0 and changed 1.032 / 2.794 / 6.241 N into 0.000 / 1.848 / 5.001 N
    cal = C.Calibration()
    c = cal.channels[0] = C.ChannelCal("power", a=0.013968, b=1.4363, threshold_us=15.0)
    before = [c.force(g) for g in (20, 40, 70)]
    assert c.zero == "absolute" and "no re-zero" in c.describe()
    with pytest.raises(ValueError, match="cannot re-zero F1, nothing changed"):
        cal.rezero(_raw(10.0, 0, 0, 0))
    assert [c.force(g) for g in (20, 40, 70)] == before and (c.g0_us, c.threshold_us) == (0.0, 15.0)
    old = C.ChannelCal(**{k: v for k, v in OLD_POWER.items()})  # 1.0.0 law with its points
    assert old.zero == "absolute" and old.rezero_issue().startswith("made before host 1.1.0")
    d = asdict(C.fit_channel(REPRO))
    del d["zero"]
    assert C.ChannelCal(**d).zero == "relative"  # the law of a fit on G - G0, from its points
    assert C.ChannelCal("power", a=0.013968, b=1.4363, zero="relative").zero == "relative"  # said explicitly
    assert C.ChannelCal().zero == "relative" and C.Calibration().channels[3].rezero_issue() == ""
    with pytest.raises(ValueError, match="zero must be one of"):
        C.ChannelCal("linear", k=0.1, zero="sideways")


@pytest.mark.parametrize("text", [
    "{not json", b"\x89PNG\r\n\x1a\n\xff", "[]", '"cal"', "{}", '{"model": "power"}', '{"channels": {}}', '{"channels": [1, 2]}',
    '{"channels": [null]}', '{"channels": [{}, {}, {}, {}, {}]}', '{"channels": [{"model": "spline"}]}',
    '{"channels": [{"model": "power", "a": "x"}]}', '{"channels": [{"model": "linear", "k": true}]}',
    '{"channels": [{"model": "linear", "k": 0.1, "points": [[1, 2, 3]]}]}',
    '{"channels": [{"model": "linear", "k": 0.1, "points": 5}]}',
    '{"channels": [], "r_pulldown_ohm": [22000]}', '{"channels": [], "r_pulldown_ohm": [0, 1, 1, 1]}',
])
def test_load_rejects_what_is_not_a_calibration_file(tmp_path, text):
    p = tmp_path / "x.json"
    p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text)
    with pytest.raises(ValueError, match=r"x\.json is not a calibration file \("):
        C.Calibration.load(str(p))


def test_load_rejects_a_bool_format(tmp_path):
    with pytest.raises(ValueError, match="bad calibration file format True"):
        C.Calibration.load(_write(tmp_path, [], format=True))
