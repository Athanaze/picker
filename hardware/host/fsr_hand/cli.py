"""Command line tool: ``fsr-hand`` / ``python -m fsr_hand``.

    fsr-hand list                         # connected sensors
    fsr-hand info                         # firmware version, rate, pin map, counters
    fsr-hand stream --rate 200            # print samples (Ctrl-C to stop)
    fsr-hand stream --units kohm          # FSR resistance instead of raw counts
    fsr-hand record out.csv --duration 10
    fsr-hand plot                         # live plot (needs matplotlib)
    fsr-hand calibrate --channel 1 --out cal.json            # first finger: a new file
    fsr-hand calibrate --channel 2 --update --out cal.json   # every other finger: added to it
    fsr-hand stream --units newton --cal cal.json
    fsr-hand cmd "RATE 500"               # any firmware command
    fsr-hand flash fsr_usb_ch32x035.bin   # CH32X035 board: BOOT, USB ISP, erase, write, verify
    fsr-hand flash fsr_usb.uf2            # RP2040 board: BOOT, copy onto the RPI-RP2 drive
    fsr-hand flash                        # the prebuilt firmware in this repository for the board found
    fsr-hand boot                         # reboot into the ROM bootloader
Add --fake to try any of these without hardware (with calibrate, --fake simulates a
preloaded fingertip that gets exactly the mass you type, plus a little placement error;
--fake-board ch32x035 plays the CH32X035 board; --fake flash simulates a CH32X035 board
and its bootloader).
"""
from __future__ import annotations

import argparse
import math
import os
import stat
import sys
import time
from collections import deque
from typing import Callable, List, Optional, Sequence

from . import __version__
from .calib import (DEADBAND_SIGMAS, G_STANDARD, R_PULLDOWN_DEFAULT, Calibration, ChannelCal, FitCheck,
                    check_fit, fit_channel, fsr_conductance_us, fsr_resistance)
from .boards import CH32X035, RP2040, bootloaders_present, repo_firmware
from .device import FsrError, FsrHand, find_devices
from .fake import FakeFsrSerial, SimulatedFinger
from .flash import FlashError
from .protocol import FULL_SCALE

UNITS = ("raw", "ratio", "kohm", "us", "newton")
UNIT_LABEL = {"raw": "raw (0..65520)", "ratio": "V/Vcc", "kohm": "FSR kOhm", "us": "FSR uS", "newton": "N"}


def _open(args, signal: Optional[Callable[[float], Sequence[int]]] = None) -> FsrHand:
    if args.fake:
        kw = {"signal": signal} if signal is not None else {}
        return FsrHand(serial_factory=lambda _p: FakeFsrSerial(board=args.fake_board, **kw), port="fake")
    return FsrHand(args.port, args.serial)


def _converter(args) -> Callable[[Sequence[int]], List[float]]:
    cal: Optional[Calibration] = None
    if getattr(args, "cal", None):
        cal = Calibration.load(args.cal)
        if args.units == "newton":
            for i, chk in cal.check().items():
                redo = "fsr-hand calibrate --channel %d --update --out %s" % (i + 1, args.cal)
                if chk.errors:
                    more = len(chk.errors) - 1
                    print("warning: %s, F%d is not usable: %s%s. Calibrate this finger again: %s"
                          % (args.cal, i + 1, chk.errors[0], " (and %d more)" % more if more else "", redo),
                          file=sys.stderr)
                issue = cal.channels[i].rezero_issue()
                if issue:
                    print("warning: %s, F%d was %s: it cannot be re-zeroed, so preload drift reads as force. "
                          "Recalibrate to use re-zero: %s" % (args.cal, i + 1, issue, redo), file=sys.stderr)
    elif args.units == "newton":
        raise SystemExit("--units newton needs --cal FILE (make one with: fsr-hand calibrate)")
    if cal is None:
        cal = Calibration.with_pulldown(args.rpd)
    u = args.units
    if u == "raw":
        return lambda v: list(v)
    if u == "ratio":
        return lambda v: [x / 65520 for x in v]
    if u == "kohm":
        return lambda v: [r / 1000 for r in cal.resistance_ohm(v)]
    if u == "us":
        return cal.conductance_us
    return cal.force_n


def _fmt(x: float) -> str:
    if isinstance(x, int):
        return str(x)
    if math.isinf(x):
        return "inf"
    return "%.4g" % x


def _configure(hand: FsrHand, args) -> None:
    if getattr(args, "mode", None):
        hand.set_mode(args.mode)
    if getattr(args, "os", None):
        hand.set_oversample(args.os)
    if getattr(args, "rate", None):
        cfg = hand.set_rate(args.rate)
        print("# rate %s Hz, oversample %s" % (cfg.get("rate_actual_hz"), cfg.get("oversample")), file=sys.stderr)


def cmd_list(args) -> int:
    if args.fake:
        with _open(args) as h:
            info = h.info()
            board = h.board.key if h.board else "?"
        print("fake  serial=%s  board=%s  simulated %s" % (info.get("usb_serial", "?"), board,
                                                         info.get("product", "FSR Hand Sensor")))
        return 0
    devs = find_devices()
    for d in devs:
        print("%s  serial=%s  board=%s  %s / %s" % (d.port, d.serial_number, d.board.key if d.board else "?",
                                                   d.manufacturer, d.product))
    for b, (vid, pid) in bootloaders_present():
        print("# in bootloader mode: USB %04x:%04x, %s (%s board)%s"
              % (vid, pid, b.bootloader_name, b.key, ": flash it with fsr-hand flash" if b is CH32X035 else ""),
              file=sys.stderr)
    if not devs:
        print("no FSR Hand Sensor found", file=sys.stderr)
        return 1
    return 0


def cmd_info(args) -> int:
    with _open(args) as h:
        for k, v in h.info().items():
            if k == "stats":
                for k2, v2 in v.items():
                    print("stats.%-18s %s" % (k2, v2))
            else:
                print("%-24s %s" % (k, v))
        print("%-24s %s" % ("port", h.port))
        print("%-24s %s" % ("host.board", h.board.key if h.board else "unknown"))
        print("%-24s %s" % ("host.clock_max_drift_ppm", h.timeline.clock.max_drift_ppm))
    return 0


def cmd_stats(args) -> int:
    with _open(args) as h:
        time.sleep(args.seconds)
        for k, v in h.stats().items():
            print("device.%-18s %s" % (k, v))
        for k, v in h.host_stats().items():
            print("host.%-20s %s" % (k, v))
    return 0


def cmd_stream(args) -> int:
    conv = _converter(args)
    with _open(args) as h:
        _configure(h, args)
        h.clear()
        print("t_host,seq,f1,f2,f3,f4  # %s" % UNIT_LABEL[args.units])
        try:
            for i, s in enumerate(h.iter_samples(duration=args.duration, count=args.count)):
                if s.dropped:
                    print("# %d frame(s) dropped" % s.dropped)
                if i % args.every == 0:
                    print("%.6f,%d,%s" % (s.t_host, s.seq, ",".join(_fmt(x) for x in conv(s.values))), flush=True)
        except KeyboardInterrupt:
            pass
        except BrokenPipeError:
            return 0
    return 0


def cmd_record(args) -> int:
    conv = _converter(args) if args.units != "raw" else None
    with _open(args) as h:
        _configure(h, args)
        h.clear()
        n = 0
        t0 = time.monotonic()
        with open(args.file, "w") as f:
            hdr = "t_host_s,t_dev_us,seq,dropped,f1,f2,f3,f4"
            if conv:
                hdr += "," + ",".join("f%d_%s" % (i + 1, args.units) for i in range(4))
            f.write(hdr + "\n")
            try:
                for s in h.iter_samples(duration=args.duration):
                    row = "%.6f,%d,%d,%d,%d,%d,%d,%d" % (s.t_host, s.t_dev_us, s.seq, s.dropped, *s.values)
                    if conv:
                        row += "," + ",".join(_fmt(x) for x in conv(s.values))
                    f.write(row + "\n")
                    n += 1
            except KeyboardInterrupt:
                pass
        hs = h.host_stats()
        print("wrote %d samples in %.1f s to %s (dropped %d, clock drift %.1f ppm)"
              % (n, time.monotonic() - t0, args.file, hs["dropped_frames"], hs["clock_drift_ppm"]), file=sys.stderr)
    return 0


def cmd_plot(args) -> int:
    try:
        import matplotlib.pyplot as plt
        from matplotlib.animation import FuncAnimation
    except ImportError:
        raise SystemExit("plot needs matplotlib: in the venv run  pip install matplotlib  "
                         "(Arch/Manjaro system Python: sudo pacman -S python-matplotlib; "
                         "Debian/Ubuntu: sudo apt install python3-matplotlib)")
    conv = _converter(args)
    h = _open(args)
    _configure(h, args)
    maxlen = int(args.window * 2100)
    ts: deque = deque(maxlen=maxlen)
    ys = [deque(maxlen=maxlen) for _ in range(4)]

    def on_sample(s):
        ts.append(s.t_host)
        for i, v in enumerate(conv(s.values)):
            ys[i].append(v if math.isfinite(v) else float("nan"))

    h.add_callback(on_sample)
    fig, ax = plt.subplots(figsize=(9, 4.5))
    lines = [ax.plot([], [], label="F%d" % (i + 1))[0] for i in range(4)]
    ax.set_xlabel("time (s)")
    ax.set_ylabel(UNIT_LABEL[args.units])
    ax.legend(loc="upper left")
    ax.grid(alpha=0.3)
    title = ax.set_title("FSR Hand Sensor")

    def update(_frame):
        if not ts:
            return lines
        t = list(ts)
        step = max(1, len(t) // 4000)  # keep redraws cheap at high rates
        t_end = t[-1]
        x = [ti - t_end for ti in t[::step]]
        for i, ln in enumerate(lines):
            y = list(ys[i])[-len(t):]
            ln.set_data(x, y[::step][:len(x)])
        ax.set_xlim(-args.window, 0)
        if args.units == "raw":
            ax.set_ylim(0, 66000)
        elif args.units == "ratio":
            ax.set_ylim(0, 1)
        else:
            ax.relim()
            ax.autoscale_view(scalex=False)
        hs = h.host_stats()
        title.set_text("FSR Hand Sensor  %s  dropped %d" % (h.port, hs["dropped_frames"]))
        return lines

    _anim = FuncAnimation(fig, update, interval=50, cache_frame_data=False)  # noqa: F841 (keep a reference)
    try:
        plt.show()
    finally:
        h.close()
    return 0


def cmd_cmd(args) -> int:
    with _open(args) as h:
        line = " ".join(args.text)
        u = line.strip().upper()
        if u.startswith("INFO") or u.startswith("HELP"):
            end = "# INFO end" if u.startswith("INFO") else "# HELP end"
            for t in h._transact(line, lambda t: t == end, 1.0):
                print(t)
        elif u.startswith("STATS"):
            print(h._transact(line, lambda t: t.startswith("# STATS"), 1.0)[-1])
        else:
            print(h.command(line))
    return 0


def cmd_boot(args) -> int:
    with _open(args) as h:
        port = h.port
        h.enter_bootloader()  # waits for the "# OK BOOT" reply, so the banner (board name) has been read by now
        board = h.board
    if board is CH32X035:
        print("%s rebooted into the WCH USB bootloader (USB 1a86:55e0 or 4348:55e0). It waits only a few seconds, "
              "then starts the firmware again: use `fsr-hand flash FILE.bin`, which does this step itself." % port)
    else:
        print("%s rebooted into the UF2 bootloader: copy fsr_usb.uf2 onto the RPI-RP2 drive, or run "
              "`fsr-hand flash fsr_usb.uf2` (or, if you have picotool: picotool load -x fsr_usb.uf2)" % port)
    return 0


def cmd_flash(args) -> int:
    from . import flash as F
    fake_env = None
    if args.fake:
        from .fake_isp import virtual_env
        fake_env, _vt = virtual_env({}, echo=True)
        fake_env.bootloaders = lambda: []
    path = args.firmware
    if path is None:
        probe = fake_env or F.Env(cdc=F.SerialCdc())
        board = F.default_firmware(probe)
        if board is None:
            print("error: boards of both kinds are connected: name the firmware file (.bin for the CH32X035 board, "
                  ".uf2 for the RP2040 board)", file=sys.stderr)
            return 2
        path = repo_firmware(board)
        if not os.path.exists(path):
            print("error: no prebuilt firmware for the %s at %s: build it (firmware/build.sh) or name the file"
                  % (board.title, path), file=sys.stderr)
            return 2
        print("firmware: %s (prebuilt, %s)" % (path, board.title))
    fw = F.load_firmware(path)
    if fake_env is not None:
        if fw.kind != "bin":
            print("error: --fake flash simulates the CH32X035 board only (a .bin or .hex)", file=sys.stderr)
            return 2
        env = fake_env
    else:
        env = F.Env.real(need_isp=fw.kind == "bin")
    if fw.kind == "uf2":
        F.flash_uf2(fw, env, port=args.port, serial=args.serial, drive=args.drive, wait_s=args.wait)
    else:
        F.flash_ch32(fw, env, port=args.port, serial=args.serial, wait_s=args.wait, allow_variant=args.allow_variant)
    print("done: %s flashed" % os.path.basename(path))
    return 0


def _measure(h: FsrHand, seconds: float, ch: int, r_pd: float):
    """Average one channel for ``seconds``.

    Returns (mean raw value, conductance of that mean in uS, standard deviation of single readings in uS).
    """
    h.clear()
    time.sleep(seconds)
    ss = h.read_all()
    if len(ss) < 3:
        raise FsrError("not enough samples")
    raw = [s.values[ch] for s in ss]
    v = sum(raw) / len(raw)
    gs = [fsr_conductance_us(x, r_pd) for x in raw]
    if all(math.isfinite(g) for g in gs):
        mg = sum(gs) / len(gs)
        sd = math.sqrt(sum((g - mg) ** 2 for g in gs) / (len(gs) - 1))
    else:
        sd = math.inf
    return v, fsr_conductance_us(v, r_pd), sd


def _ask(prompt: str) -> Optional[str]:
    """input() that returns None on Ctrl-D instead of raising."""
    try:
        return input(prompt)
    except EOFError:
        print()
        return None


def _grams(f_n: float) -> float:
    return f_n / G_STANDARD * 1e3


def _write_problem(path: str) -> str:
    """Why open(path, "w") would fail ("" if it should work), so calibrate can refuse before any measuring."""
    if not path or path.endswith(os.sep) or (os.altsep and path.endswith(os.altsep)):
        return "no file name"
    if os.path.isdir(path):
        return "it is a directory"
    if os.path.exists(path):
        return "" if os.access(path, os.W_OK) else "no write permission, or a read-only file system"
    folder = os.path.dirname(os.path.realpath(path))  # where open() creates it (the target, for a dangling link)
    try:
        st = os.stat(folder)
    except OSError as e:  # missing folder, or a parent that cannot be searched
        return "folder %s: %s" % (folder, e.strerror or e)
    if not stat.S_ISDIR(st.st_mode):
        return "%s is not a folder" % folder
    if not os.access(folder, os.W_OK | os.X_OK):
        return "no permission to create files in %s, or a read-only file system" % folder
    if not os.path.lexists(path):  # try creating it: also catches a name too long, a full disk or quota
        try:
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
            os.unlink(path)
        except OSError as e:
            return e.strerror or str(e)
    return ""


def _print_fit(channel: int, c: ChannelCal, chk: FitCheck) -> None:
    print("fit F%d: %s" % (channel, c.describe()))
    print("    mass g   force N      G uS   G-G0 uS     fit N    error")
    for g, f, fit in chk.rows:
        print("  %8.1f  %8.3f  %8.3f  %8.3f  %8.3f  %+6.1f %%"
              % (_grams(f), f, g, g - c.g0_us, fit, 100.0 * (fit / f - 1.0)))


def cmd_calibrate(args) -> int:
    ch = args.channel - 1
    # refuse before any measuring, so no work is lost
    why = _write_problem(args.out)
    if why:
        print("error: cannot write %s (%s): use another --out" % (args.out, why), file=sys.stderr)
        return 2
    exists = os.path.exists(args.out)
    old: Optional[Calibration] = None
    if exists and not args.force:
        try:
            old = Calibration.load(args.out)
        except ValueError as e:  # not a calibration file, or a newer format: --force can replace it
            print("error: %s. calibrate cannot add F%d to it: use another --out, or --force to replace it "
                  "(that discards what is in it)." % (e, args.channel), file=sys.stderr)
            return 2
        except OSError as e:  # writable but not readable, an I/O error ...: no --force advice for what we cannot see
            print("error: cannot read %s (%s), so calibrate cannot add F%d to it: use another --out"
                  % (args.out, e.strerror or e, args.channel), file=sys.stderr)
            return 2
    if old is not None and not args.update:
        done = [i + 1 for i, c in enumerate(old.channels) if c.model != "none"]
        print("error: %s exists: use --update to add/replace F%d in it, or --force to start a new file (that "
              "drops the other fingers' calibrations).%s" % (args.out, args.channel, " It has %s calibrated."
                                                            % ", ".join("F%d" % i for i in done) if done else ""),
              file=sys.stderr)
        return 2
    if old is not None:
        cal = old
        for i, c in enumerate(cal.channels):
            issue = c.rezero_issue()
            if i != ch and issue:
                print("note: F%d in %s was %s: it cannot be re-zeroed. Recalibrate it too (--channel %d --update)."
                      % (i + 1, args.out, issue, i + 1))
    else:
        if args.update:
            print("%s does not exist yet: starting a new calibration file" % args.out)
        cal = Calibration.with_pulldown(args.rpd)
    cal.r_pulldown_ohm[ch] = args.rpd
    need = 3 if args.model == "power" else 1
    finger = SimulatedFinger(ch, r_pd=args.rpd) if args.fake else None  # --fake: a preloaded FSR under the typed load

    def abort() -> int:
        print("calibration aborted, nothing saved")
        return 1

    with _open(args, finger) as h:
        if _ask("F%d: remove every load from the sensor, then press Enter " % args.channel) is None:
            return abort()
        v0, g0, sd0 = _measure(h, args.seconds, ch, args.rpd)
        if v0 >= FULL_SCALE - 0.5 or not (math.isfinite(g0) and math.isfinite(sd0)):
            print("  F%d reads %.0f with no load: the FSR or its pads are shorted (or the pull-down is far too "
                  "large)." % (args.channel, v0))
            return abort()
        r0 = fsr_resistance(v0, args.rpd)
        print("  no load: raw %.0f -> %s, %.3f uS (noise %.3f uS)"
              % (v0, "open" if math.isinf(r0) else "%.1f kOhm" % (r0 / 1000), g0, sd0))
        if g0 > 1.0:
            print("  The sensor is preloaded (pressed with no load, e.g. by the fingertip shell). That is fine: "
                  "forces are measured from this reading.")
        min_rise = DEADBAND_SIGMAS * sd0
        pts = [[g0, 0.0]]
        while True:
            s = _ask("Put a known weight on F%d and type its mass in grams (Enter = done, u = drop the last "
                     "point): " % args.channel)
            if s is None:
                return abort()
            s = s.strip()
            if s.lower() in ("u", "undo"):
                if len(pts) > 1:
                    print("  dropped the %.1f g point" % _grams(pts.pop()[1]))
                else:
                    print("  no weight recorded yet")
                continue
            if not s:
                loaded = len(pts) - 1
                if loaded < need:
                    print("  need at least %d loaded point%s for the %s model (have %d): add a weight, "
                          "or press Ctrl-D to quit without saving"
                          % (need, "s" if need > 1 else "", args.model, loaded))
                    continue
                try:
                    c = fit_channel(pts, args.model, noise_us=sd0)
                except ValueError as e:
                    print("  cannot fit yet (%s): add another weight" % e)
                    continue
                chk = check_fit(c)
                _print_fit(args.channel, c, chk)
                if chk.errors:
                    for e in chk.errors:
                        print("  NOT SAVED: %s." % e)
                    print("  Add weights, drop a bad point with u, or press Ctrl-D to quit without saving.")
                    continue
                if chk.warnings:
                    for w in chk.warnings:
                        print("  warning: %s." % w)
                    a = _ask("  Save anyway? [y/N] ")
                    if a is None:
                        return abort()
                    if a.strip().lower() not in ("y", "yes"):
                        print("  Not saved yet. Add weights, drop a bad point with u, or press Ctrl-D to quit.")
                        continue
                cal.channels[ch] = c
                break
            try:
                grams = float(s)
            except ValueError:
                print("  not a number")
                continue
            if not grams > 0 or not math.isfinite(grams):
                print("  the mass must be > 0 g (the no-load point is already recorded)")
                continue
            f = grams * 1e-3 * G_STANDARD
            if finger is not None:
                finger.load_n = f
            v, g, _sd = _measure(h, args.seconds, ch, args.rpd)
            if not (g > 0 and math.isfinite(g)) or v >= FULL_SCALE:
                print("  F%d reads raw %.0f under %.1f g: %s. Point ignored."
                      % (args.channel, v, grams, "no contact (open FSR or wire)" if v < 1 else
                         "saturated (FSR shorted or the pull-down is too large)"))
                continue
            if g <= g0 + min_rise:
                print("  F%d reads %.3f uS under %.1f g, not above the no-load %.3f uS (noise %.3f uS): the weight "
                      "is not pressing on the sensor, or the sensor was loaded during the no-load step. Point "
                      "ignored." % (args.channel, g, grams, g0, sd0))
                continue
            for gp, fp in pts[1:]:
                if (fp < f and gp >= g) or (fp > f and gp <= g):
                    print("  warning: %.1f g gives %.3f uS but %.1f g gave %.3f uS. Force and conductance should "
                          "rise together: check that the weight sits centred on the sensor (u drops this point)."
                          % (grams, g, _grams(fp), gp))
                    break
            pts.append([g, f])
            print("  %.1f g = %.3f N: raw %.0f -> %.2f kOhm, %.3f uS (%+.3f uS over no load)"
                  % (grams, f, v, fsr_resistance(v, args.rpd) / 1000, g, g - g0))
    cal.save(args.out)
    print("saved %s" % args.out)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="fsr-hand", description="FSR Hand Sensor (4 x FSR over USB) tools")
    ap.add_argument("--version", action="version", version="fsr_hand " + __version__)
    ap.add_argument("--port", help="serial port (default: auto-detect, then /dev/fsr_hand)")
    ap.add_argument("--serial", help="USB serial number of the board to use")
    ap.add_argument("--fake", action="store_true", help="use a simulated device (no hardware)")
    ap.add_argument("--fake-board", choices=(RP2040.key, CH32X035.key), default=RP2040.key,
                    help="which board --fake plays (default rp2040)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def units(p):
        p.add_argument("--units", choices=UNITS, default="raw")
        p.add_argument("--rpd", type=float, default=R_PULLDOWN_DEFAULT, help="pull-down resistor, ohm (default 22000)")
        p.add_argument("--cal", help="calibration JSON from 'calibrate' (needed for --units newton)")

    def cfg(p):
        p.add_argument("--rate", type=int, help="output rate, Hz (1..2000)")
        p.add_argument("--os", type=int, help="oversampling 1,2,4..256")
        p.add_argument("--mode", choices=("csv", "bin"), help="wire format (the reader handles both)")

    sub.add_parser("list", help="list connected sensors").set_defaults(fn=cmd_list)
    sub.add_parser("info", help="firmware info").set_defaults(fn=cmd_info)
    p = sub.add_parser("stats", help="device and host counters")
    p.add_argument("--seconds", type=float, default=1.0)
    p.set_defaults(fn=cmd_stats)
    p = sub.add_parser("stream", help="print samples")
    cfg(p)
    units(p)
    p.add_argument("--duration", type=float)
    p.add_argument("--count", type=int)
    p.add_argument("--every", type=int, default=1, help="print every Nth sample")
    p.set_defaults(fn=cmd_stream)
    p = sub.add_parser("record", help="record to CSV")
    p.add_argument("file")
    cfg(p)
    units(p)
    p.add_argument("--duration", type=float, default=10.0)
    p.set_defaults(fn=cmd_record)
    p = sub.add_parser("plot", help="live plot")
    cfg(p)
    units(p)
    p.add_argument("--window", type=float, default=10.0, help="seconds shown")
    p.set_defaults(fn=cmd_plot)
    p = sub.add_parser("cmd", help="send a raw firmware command, e.g. 'RATE 500'")
    p.add_argument("text", nargs="+")
    p.set_defaults(fn=cmd_cmd)
    sub.add_parser("boot", help="reboot into the ROM bootloader (to flash: use 'flash')").set_defaults(fn=cmd_boot)
    p = sub.add_parser("flash", help="flash firmware over USB (CH32X035: .bin/.hex, RP2040: .uf2)",
                       description="CH32X035 board: sends BOOT to the running board (or waits while you hold BOOT and "
                                   "plug it in), then erases, writes and verifies the firmware through the chip's ROM "
                                   "USB bootloader and restarts it. A read-protected chip is unprotected first (this "
                                   "erases it; you may be asked to re-plug it). Needs pyusb (pip install "
                                   "'.[flash]'). RP2040 board: sends BOOT and copies the .uf2 onto the RPI-RP2 drive. "
                                   "Only one board may be in bootloader mode at a time.")
    p.add_argument("firmware", nargs="?", help=".bin or .hex (CH32X035 board) or .uf2 (RP2040 board); default: the "
                                               "prebuilt firmware in this repository for the board that is connected")
    p.add_argument("--wait", type=float, default=60.0, help="seconds to wait for the bootloader (default 60)")
    p.add_argument("--allow-variant", action="store_true", help="also flash other CH32X035 packages (dev boards); "
                                                                "never the CH32X033")
    p.add_argument("--drive", help="RP2040: mount point of the RPI-RP2 drive (default: search /run/media, /media, /mnt)")
    # also accepted after "flash" (SUPPRESS: an absent option does not reset the global one to None)
    p.add_argument("--port", default=argparse.SUPPRESS, help="serial port of the running board to send BOOT to")
    p.add_argument("--serial", default=argparse.SUPPRESS, help="USB serial number of the running board to flash")
    p.set_defaults(fn=cmd_flash)
    p = sub.add_parser("calibrate", help="interactive force calibration of one finger",
                       description="Records the no-load reading, then known weights. Fits force against FSR "
                                   "conductance relative to the no-load reading and shows the fit at every point. "
                                   "It refuses to save a fit that puts a loaded point at 0 N or has force falling "
                                   "with conductance, and asks first if a point is more than 30 % off.")
    p.add_argument("--channel", type=int, choices=(1, 2, 3, 4), required=True)
    p.add_argument("--out", required=True, help="calibration JSON to write; if it exists, --update or --force "
                                                "is required")
    new = p.add_mutually_exclusive_group()
    new.add_argument("--update", action="store_true", help="add/replace this finger in --out and keep the others "
                                                           "(use it for every finger after the first)")
    new.add_argument("--force", action="store_true", help="start a new file even if --out exists (drops the "
                                                          "other fingers)")
    p.add_argument("--rpd", type=float, default=R_PULLDOWN_DEFAULT)
    p.add_argument("--model", choices=("auto", "linear", "power"), default="auto")
    p.add_argument("--seconds", type=float, default=2.0, help="averaging time per point")
    p.set_defaults(fn=cmd_calibrate)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (FsrError, FlashError, ValueError, OSError) as e:  # bad file, bad JSON, port gone ...: no traceback
        print("error: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
