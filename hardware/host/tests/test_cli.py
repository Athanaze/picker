import os

import pytest
from fsr_hand.cli import main


def test_cli_stream_fake(capsys):
    assert main(["--fake", "stream", "--count", "5", "--units", "kohm"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out[0].startswith("t_host,seq,f1,f2,f3,f4")
    rows = [r.split(",") for r in out[1:]]
    assert len(rows) == 5 and all(len(r) == 6 for r in rows)


def test_cli_record_fake(tmp_path, capsys):
    f = tmp_path / "rec.csv"
    assert main(["--fake", "record", str(f), "--duration", "0.4", "--rate", "500", "--mode", "bin"]) == 0
    lines = f.read_text().splitlines()
    assert lines[0] == "t_host_s,t_dev_us,seq,dropped,f1,f2,f3,f4"
    assert len(lines) > 50
    seqs = [int(l.split(",")[2]) for l in lines[1:]]
    assert all(b - a == 1 for a, b in zip(seqs, seqs[1:]))


def test_cli_info_and_cmd_fake(capsys):
    assert main(["--fake", "info"]) == 0
    assert "fw_version" in capsys.readouterr().out
    assert main(["--fake", "cmd", "RATE", "100"]) == 0
    assert "OK RATE rate_hz=100" in capsys.readouterr().out
    assert main(["--fake", "cmd", "BOGUS"]) == 2


def test_cli_list_fake(capsys):
    # --fake applies to every command, list included (it must not scan the real USB bus)
    assert main(["--fake", "--fake-board", "ch32x035", "list"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("fake  serial=") and "board=ch32x035" in out
    assert main(["--fake", "list"]) == 0
    assert "board=rp2040" in capsys.readouterr().out


def _feed_input(monkeypatch, answers):
    it = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError

    monkeypatch.setattr("builtins.input", fake_input)


def test_cli_calibrate_needs_a_loaded_point_and_never_tracebacks(tmp_path, monkeypatch, capsys):
    out = tmp_path / "cal.json"
    # Enter at the first weight prompt: re-prompted instead of a ValueError; Ctrl-D then quits cleanly
    _feed_input(monkeypatch, ["", ""])
    assert main(["--fake", "calibrate", "--channel", "1", "--out", str(out), "--seconds", "0.1"]) == 1
    assert "need at least 1 loaded point" in capsys.readouterr().out
    assert not out.exists()


def test_cli_calibrate_update_creates_missing_file(tmp_path, monkeypatch, capsys):
    out = tmp_path / "new.json"
    _feed_input(monkeypatch, ["", "100", ""])
    assert main(["--fake", "calibrate", "--channel", "2", "--out", str(out), "--update", "--seconds", "0.1"]) == 0
    assert "does not exist yet" in capsys.readouterr().out
    from fsr_hand.calib import Calibration
    assert Calibration.load(str(out)).channels[1].model == "linear"


def _finger_with(real_grams):
    """A SimulatedFinger (no placement error) that gets real_grams[typed] instead of the typed mass."""
    from fsr_hand.fake import SimulatedFinger

    class Finger(SimulatedFinger):
        @property
        def load_n(self):
            return self._load_n

        @load_n.setter
        def load_n(self, f):
            self._load_n = f
            typed = round(f / 9.80665e-3)
            self._effective_n = real_grams.get(typed, typed) * 9.80665e-3

    return lambda ch, **kw: Finger(ch, placement=0.0, **kw)


def test_cli_calibrate_preloaded_sensor_saves_a_fit_that_reproduces_its_points(tmp_path, monkeypatch, capsys):
    # the bug report's session: the fake finger is preloaded (40 uS with no load, like a fingertip shell)
    out = tmp_path / "new.json"
    _feed_input(monkeypatch, ["", "100", "abc", "-5", "200", "300", ""])
    assert main(["--fake", "calibrate", "--channel", "2", "--out", str(out), "--update", "--seconds", "0.1"]) == 0
    text = capsys.readouterr().out
    assert "preloaded" in text and "fit N" in text and "saved" in text
    from fsr_hand.calib import Calibration
    c = Calibration.load(str(out)).channels[1]
    assert c.model == "power" and 39 < c.g0_us < 41 and c.g0_us < c.threshold_us
    loaded = c.loaded_points()
    assert len(loaded) == 3 and c.threshold_us < loaded[0][0]
    for g, f in loaded:
        assert c.force(g) == pytest.approx(f, rel=0.15)
    assert c.force(c.g0_us) == 0.0


def test_cli_calibrate_refuses_inconsistent_points_and_saves_nothing(tmp_path, monkeypatch, capsys):
    # weights off-centre: heavier ones read lower
    monkeypatch.setattr("fsr_hand.cli.SimulatedFinger", _finger_with({200: 60, 300: 30}))
    out = tmp_path / "cal.json"
    _feed_input(monkeypatch, ["", "100", "200", "300", ""])  # then Ctrl-D
    assert main(["--fake", "calibrate", "--channel", "1", "--out", str(out), "--seconds", "0.1"]) == 1
    text = capsys.readouterr().out
    assert "Force and conductance should rise together" in text
    assert "NOT SAVED" in text and "nothing saved" in text
    assert not out.exists()


def test_cli_calibrate_asks_before_saving_a_poor_fit_and_undo_recovers(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("fsr_hand.cli.SimulatedFinger", _finger_with({400: 4000}))  # e.g. a mistyped mass
    out = tmp_path / "cal.json"
    _feed_input(monkeypatch, ["", "100", "200", "300", "400", "", "n", "u", ""])
    assert main(["--fake", "calibrate", "--channel", "3", "--out", str(out), "--seconds", "0.1"]) == 0
    text = capsys.readouterr().out
    assert "warning: unusual exponent" in text and "warning: the 0.981 N point comes out as" in text
    assert "Not saved yet" in text
    assert "dropped the 400.0 g point" in text and "saved" in text
    from fsr_hand.calib import Calibration, check_fit
    c = Calibration.load(str(out)).channels[2]
    assert len(c.loaded_points()) == 3 and check_fit(c).ok


def test_cli_warns_about_a_calibration_file_that_maps_its_points_to_zero(tmp_path, capsys):
    import json
    # F2 as host 1.0.0 saved it for the bug report's preloaded sensor (no "format", no "zero", no "noise_us")
    f2 = {"model": "power", "k": 0.0, "g0_us": 0.0, "a": 2.4e-22, "b": 13.15, "threshold_us": 63.45,
          "points": [[42.30, 0.0], [44.12, 0.980665], [46.05, 1.96133], [47.97, 2.941995]]}
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"r_pulldown_ohm": [22000.0] * 4, "channels": [OLD_NONE, f2, OLD_NONE, OLD_NONE],
                             "note": ""}))
    assert main(["--fake", "stream", "--count", "1", "--units", "newton", "--cal", str(p)]) == 0
    err = capsys.readouterr().err
    assert "F2 is not usable" in err and "comes out as 0 N" in err and "--channel 2" in err
    assert "F2 was made before host 1.1.0" in err and "cannot be re-zeroed" in err


def test_cli_bad_calibration_file_is_an_error_not_a_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert main(["--fake", "stream", "--count", "1", "--units", "newton", "--cal", str(bad)]) == 2
    assert capsys.readouterr().err.startswith("error:")


# Channels as host 1.0.0 saved them (no "format"): F2 is F = a * G^b on absolute G (same as in test_calib.py)
OLD_POWER = {"model": "power", "k": 0.0, "g0_us": 0.0, "a": 0.013968191257855719, "b": 1.4363062177667483,
             "threshold_us": 15.0, "points": [[10.0, 0.0], [20.0, 1.0], [40.0, 3.0], [70.0, 6.0]]}
OLD_NONE = {"model": "none", "k": 0.0, "g0_us": 0.0, "a": 0.0, "b": 1.0, "threshold_us": 0.0, "points": []}


def _cal_file(tmp_path, channels=None):
    """cal.json with F1 calibrated by this version, or with the given channel dicts as an unmarked old file."""
    import json
    from fsr_hand.calib import Calibration, fit_channel
    p = tmp_path / "cal.json"
    if channels is None:
        cal = Calibration()
        cal.channels[0] = fit_channel([(40.0, 0.0), (60.0, 0.2), (130.0, 1.0), (460.0, 4.9)])
        cal.save(str(p))
    else:
        p.write_text(json.dumps({"r_pulldown_ohm": [22000.0] * 4, "channels": channels, "note": ""}))
    return p


def test_cli_calibrate_refuses_to_overwrite_an_existing_file(tmp_path, monkeypatch, capsys):
    p = _cal_file(tmp_path)
    before = p.read_bytes()
    asked = []

    def no_input(prompt=""):  # Ctrl-D at once, so a version that does not refuse ends instead of looping
        asked.append(prompt)
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)
    assert main(["--fake", "calibrate", "--channel", "2", "--out", str(p), "--seconds", "0.1"]) == 2
    err = capsys.readouterr().err
    assert "cal.json exists: use --update to add/replace F2 in it, or --force to start a new file" in err
    assert "It has F1 calibrated." in err
    assert asked == [] and p.read_bytes() == before  # refused before the first prompt, file untouched


def test_cli_calibrate_update_adds_a_finger_and_keeps_the_others(tmp_path, monkeypatch, capsys):
    from fsr_hand.calib import Calibration
    p = _cal_file(tmp_path, [OLD_NONE, OLD_POWER, OLD_NONE, OLD_NONE])  # F2 from host 1.0.0
    f2 = Calibration.load(str(p)).channels[1]
    _feed_input(monkeypatch, ["", "100", ""])
    assert main(["--fake", "calibrate", "--channel", "1", "--update", "--out", str(p), "--seconds", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "note: F2 in %s was made before host 1.1.0" % p in out and "saved" in out
    cal = Calibration.load(str(p))
    assert cal.channels[0].model == "linear" and cal.channels[0].zero == "relative"
    assert cal.channels[1] == f2 and f2.zero == "absolute"  # kept, and still known to be old


def test_cli_calibrate_force_starts_a_new_file(tmp_path, monkeypatch, capsys):
    from fsr_hand.calib import Calibration
    p = _cal_file(tmp_path)
    _feed_input(monkeypatch, ["", "100", ""])
    assert main(["--fake", "calibrate", "--channel", "2", "--force", "--out", str(p), "--seconds", "0.1"]) == 0
    cal = Calibration.load(str(p))
    assert cal.channels[0].model == "none" and cal.channels[1].model == "linear"


def test_cli_calibrate_update_and_force_exclude_each_other(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main(["--fake", "calibrate", "--channel", "1", "--update", "--force", "--out", str(tmp_path / "c.json")])
    assert e.value.code == 2 and "not allowed with argument" in capsys.readouterr().err


def test_cli_newton_warns_that_a_file_made_before_1_1_0_cannot_be_rezeroed(tmp_path, capsys):
    p = _cal_file(tmp_path, [OLD_NONE, OLD_POWER, OLD_NONE, OLD_NONE])
    assert main(["--fake", "stream", "--count", "1", "--units", "newton", "--cal", str(p)]) == 0
    err = capsys.readouterr().err
    assert "F2 was made before host 1.1.0" in err and "Recalibrate to use re-zero" in err
    assert "fsr-hand calibrate --channel 2 --update --out %s" % p in err and "F2 is not usable" not in err
    p = _cal_file(tmp_path)  # a file of this version: no warning
    assert main(["--fake", "stream", "--count", "1", "--units", "newton", "--cal", str(p)]) == 0
    assert "warning" not in capsys.readouterr().err


@pytest.mark.parametrize("text", ["{not json", '{"format": 3, "channels": []}', '{"channels": [1, 2]}'])
def test_cli_calibrate_on_a_file_it_cannot_read_offers_only_force(tmp_path, monkeypatch, capsys, text):
    p = tmp_path / "other.json"
    p.write_text(text)
    asked = []

    def no_input(prompt=""):
        asked.append(prompt)
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)
    for extra in ([], ["--update"]):
        assert main(["--fake", "calibrate", "--channel", "1", "--out", str(p), "--seconds", "0.1"] + extra) == 2
        err = capsys.readouterr().err
        assert err.startswith("error: %s" % p) and "--update" not in err
        assert "calibrate cannot add F1 to it: use another --out, or --force to replace it" in err
    assert asked == [] and p.read_text() == text  # refused before the first prompt, file untouched
    assert main(["--fake", "stream", "--count", "1", "--units", "newton", "--cal", str(p)]) == 2
    assert capsys.readouterr().err.startswith("error: %s" % p)  # no traceback
    _feed_input(monkeypatch, ["", "100", ""])
    assert main(["--fake", "calibrate", "--channel", "1", "--force", "--out", str(p), "--seconds", "0.1"]) == 0
    from fsr_hand.calib import Calibration
    assert Calibration.load(str(p)).channels[0].model == "linear"


def test_cli_calibrate_out_is_a_directory(tmp_path, capsys):
    for extra in ([], ["--update"], ["--force"]):
        assert main(["--fake", "calibrate", "--channel", "1", "--out", str(tmp_path)] + extra) == 2
        assert "is a directory" in capsys.readouterr().err


def _record_prompts(monkeypatch):
    """Prompts input() was called with; Ctrl-D at once, so a version that does not refuse ends quickly."""
    asked = []

    def no_input(prompt=""):
        asked.append(prompt)
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)
    return asked


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # root may write anything: permission tests are moot


@pytest.mark.skipif(AS_ROOT or os.name != "posix", reason="needs POSIX permissions and a non-root user")
@pytest.mark.parametrize("case", ["mode-000 file", "read-only folder"])
def test_cli_calibrate_refuses_an_out_it_cannot_write_before_measuring(tmp_path, monkeypatch, capsys, case):
    if case == "mode-000 file":
        p = locked = tmp_path / "noperm.json"
        p.write_text("{}")
        p.chmod(0)
    else:
        locked = tmp_path / "ro"
        locked.mkdir()
        locked.chmod(0o555)
        p = locked / "cal.json"
    asked = _record_prompts(monkeypatch)
    try:
        for extra in ([], ["--update"], ["--force"]):
            assert main(["--fake", "calibrate", "--channel", "1", "--out", str(p), "--seconds", "0.1"] + extra) == 2
            err = capsys.readouterr().err
            assert err.startswith("error: cannot write %s (" % p) and err.rstrip().endswith("use another --out")
            assert "--force" not in err and "--update" not in err  # neither would help
        assert asked == []  # refused before the first prompt: nothing measured, nothing lost
    finally:
        locked.chmod(0o700)  # so tmp_path can be read and cleaned up
    if case == "mode-000 file":
        assert p.read_text() == "{}"  # untouched
    else:
        assert not p.exists()


def test_cli_calibrate_refuses_an_out_in_a_missing_folder_before_measuring(tmp_path, monkeypatch, capsys):
    (tmp_path / "afile").write_text("x")
    asked = _record_prompts(monkeypatch)
    for out, why in ((tmp_path / "missing" / "cal.json", "folder %s: " % (tmp_path / "missing")),
                     (tmp_path / "afile" / "cal.json", "%s is not a folder" % (tmp_path / "afile"))):
        for extra in ([], ["--update"], ["--force"]):
            assert main(["--fake", "calibrate", "--channel", "1", "--out", str(out), "--seconds", "0.1"] + extra) == 2
            err = capsys.readouterr().err
            assert err.startswith("error: cannot write %s (%s" % (out, why)) and "use another --out" in err
            assert "--force" not in err
    assert asked == [] and not (tmp_path / "missing").exists()


def test_cli_calibrate_refuses_an_out_without_a_usable_file_name_before_measuring(tmp_path, monkeypatch, capsys):
    asked = _record_prompts(monkeypatch)
    for out, why in (("", "no file name"), (str(tmp_path / "cal.json") + os.sep, "no file name"),
                     (str(tmp_path / ("x" * 300 + ".json")), "File name too long")):
        for extra in ([], ["--update"], ["--force"]):
            assert main(["--fake", "calibrate", "--channel", "1", "--out", out, "--seconds", "0.1"] + extra) == 2
            err = capsys.readouterr().err
            assert err.startswith("error: cannot write %s (%s" % (out, why)) and "use another --out" in err
    assert asked == [] and list(tmp_path.iterdir()) == []


@pytest.mark.skipif(AS_ROOT or os.name != "posix", reason="needs POSIX permissions and a non-root user")
def test_cli_calibrate_on_a_file_it_can_write_but_not_read(tmp_path, monkeypatch, capsys):
    p = tmp_path / "wo.json"
    p.write_text("{}")
    p.chmod(0o200)
    asked = _record_prompts(monkeypatch)
    for extra in ([], ["--update"]):
        assert main(["--fake", "calibrate", "--channel", "1", "--out", str(p), "--seconds", "0.1"] + extra) == 2
        err = capsys.readouterr().err
        assert err.startswith("error: cannot read %s" % p) and "use another --out" in err and "--force" not in err
    assert asked == []
    _feed_input(monkeypatch, ["", "100", ""])  # --force does not read it, and it can be written
    assert main(["--fake", "calibrate", "--channel", "1", "--force", "--out", str(p), "--seconds", "0.1"]) == 0
    p.chmod(0o600)
    from fsr_hand.calib import Calibration
    assert Calibration.load(str(p)).channels[0].model == "linear"


# ---- CH32X035 board, flashing ------------------------------------------------------------------------

def test_cli_fake_ch32_info_and_stats(capsys):
    assert main(["--fake", "--fake-board", "ch32x035", "info"]) == 0
    out = capsys.readouterr().out
    assert "ch32x035f7p6" in out and "clock_tolerance_ppm" in out and "1a86:fe0c" in out
    assert main(["--fake", "--fake-board", "ch32x035", "stats", "--seconds", "0.2"]) == 0
    out = capsys.readouterr().out
    assert "host.board" in out and "ch32x035" in out and "host.clock_max_drift_ppm" in out


def test_cli_boot_messages_name_the_right_bootloader(capsys):
    assert main(["--fake", "--fake-board", "ch32x035", "boot"]) == 0
    assert "WCH USB bootloader" in capsys.readouterr().out
    assert main(["--fake", "boot"]) == 0
    assert "UF2 bootloader" in capsys.readouterr().out


def test_cli_fake_flash(tmp_path, capsys):
    fw = tmp_path / "fsr_usb_ch32x035.bin"
    fw.write_bytes(b"\x6f\x00\x00\x0e" + bytes(3000) + b"FSR Hand Sensor\x00")
    assert main(["--fake", "flash", str(fw)]) == 0
    out = capsys.readouterr().out
    assert "Verified" in out and "The board is back" in out and "done: fsr_usb_ch32x035.bin flashed" in out


def test_cli_flash_refuses_bad_files_without_traceback(tmp_path, capsys):
    elf = tmp_path / "fsr_usb_ch32x035.elf"
    elf.write_bytes(b"\x7fELF" + bytes(100))
    assert main(["--fake", "flash", str(elf)]) == 2
    assert "ELF file: flash the .bin" in capsys.readouterr().err
    assert main(["--fake", "flash", str(tmp_path / "missing.bin")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_cli_flash_accepts_serial_before_or_after_the_subcommand(tmp_path, capsys):
    fw = tmp_path / "fw.bin"
    fw.write_bytes(b"\x6f\x00\x00\x0e" + bytes(100) + b"FSR Hand Sensor\x00")
    serial = "000000000000000000ABC000"  # the --fake board
    assert main(["--fake", "flash", "--serial", serial, str(fw)]) == 0
    assert main(["--fake", "--serial", serial, "flash", str(fw)]) == 0
    assert main(["--fake", "flash", "--serial", "NOPE", str(fw)]) == 2
    assert "no running CH32X035 board at serial NOPE" in capsys.readouterr().err
