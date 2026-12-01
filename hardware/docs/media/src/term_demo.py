#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Animated terminal demos of the fsr-hand command-line tool (GIF), from recorded sessions.

  python3 term_demo.py record     run the sessions, write data/term_*.json (needs the emulator venv
                                  and fsr-hand, see below)
  python3 term_demo.py render     turn data/term_*.json into docs/media/data/fsr_hand_*.gif
                                  (needs only Pillow and matplotlib's DejaVu Sans Mono)

Two sessions:
  cli    `fsr-hand info` and `fsr-hand stream`, talking to the real firmware (fsr_usb_ch32x035.elf)
         on the virtual CH32X035 (emu_pty.py bridges its USB serial port to a pty, ./ttyEMU), the
         fingers following the scripted grasp of grasp_profile.py. The emulator runs slower than
         real time, so the stream lines are timed by their sequence numbers (200 Hz device clock),
         i.e. at the pace of a real board.
  flash  `fsr-hand --fake flash ...`: the host's simulated board and ROM bootloader (no hardware,
         no emulator). The fake runs on a virtual clock, so its lines are played at a fixed pace.

Record environment: EMU_PY (python of the emulator venv; default: the one ensure_venv.sh prints),
FSR_HAND (default: fsr-hand on PATH), WORK (scratch dir, default ~/.cache/picker-media/term).
"""
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "..", "data")
COLS, ROWS = 92, 25
PERIOD = 5.0           # emu_pty.py: one grasp every 5 s of device time

# --------------------------------------------------------------------------------------------- record


def _run_lines(cmd, cwd, env=None):
    """Run cmd, return [(seconds since start, line)] as the lines arrive."""
    env = dict(os.environ, PYTHONUNBUFFERED="1", COLUMNS=str(COLS), **(env or {}))
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = [(time.monotonic() - t0, line.rstrip("\n")) for line in p.stdout]
    if p.wait() != 0:
        raise SystemExit(f"{cmd}: exit {p.returncode}\n" + "\n".join(x for _, x in out))
    return out


def record():
    fsr = os.environ.get("FSR_HAND", "fsr-hand")
    emu_py = os.environ.get("EMU_PY") or subprocess.check_output(
        [os.path.join(HW, "fsr_usb_ch32x035", "firmware", "test", "emu", "ensure_venv.sh")], text=True).strip()
    work = os.environ.get("WORK") or os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
                                                  "picker-media", "term")
    os.makedirs(work, exist_ok=True)
    os.makedirs(DATA, exist_ok=True)

    # session "cli": the emulator on ./ttyEMU
    link = os.path.join(work, "ttyEMU")
    emu = subprocess.Popen([emu_py, "-I", os.path.join(HERE, "emu_pty.py"), "./ttyEMU"], cwd=work,
                           stdout=subprocess.PIPE, text=True)
    try:
        if not emu.stdout.readline().startswith("PTY"):
            raise SystemExit("emulator bridge did not start")
        info = _run_lines([fsr, "--port", "./ttyEMU", "info"], work)
        stream = _run_lines([fsr, "--port", "./ttyEMU", "stream", "--units", "kohm", "--every", "20",
                             "--count", "2400"], work)
    finally:
        emu.send_signal(signal.SIGINT)
        emu.wait(10)
        if os.path.lexists(link):
            os.unlink(link)
    info_lines = [x for _, x in info]
    head, rows = stream[0][1], [x for _, x in stream[1:]]
    # play back from just before a grasp's first contact (0.55 s into the loop) to the release
    seqs = [int(r.split(",")[1]) for r in rows]
    start = next(k for k, s in enumerate(seqs) if (s * 0.005) % PERIOD > 0.25 and k + 40 < len(rows))
    rows, seqs = rows[start:start + 40], seqs[start:start + 40]
    cli = {"title": "fsr-hand and the real firmware on the virtual CH32X035 (ch32emu, its USB port on ./ttyEMU)",
           "events": [
               {"cmd": "fsr-hand --port ./ttyEMU info | head -20"},
               {"out": info_lines[:20], "after": 0.25},
               {"pause": 3.5},
               {"clear": True},
               {"cmd": "fsr-hand --port ./ttyEMU stream --units kohm --every 20   # FSR resistance, kOhm"},
               {"out": [head], "after": 0.3},
               {"stream": rows, "dt": [(b - a) * 0.005 for a, b in zip(seqs, seqs[1:])] + [0.1]},
               {"out": ["^C"], "after": 0.2},
               {"pause": 3.0}]}
    # session "flash": the host's simulated board and bootloader
    flash = _run_lines([fsr, "--fake", "flash", "fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.bin"], HW)
    fl = {"title": "fsr-hand --fake flash: the host's simulated board and ROM bootloader (no hardware)",
          "events": [{"cmd": "fsr-hand --fake flash fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.bin"},
                     # the fake runs on a virtual clock (all lines within ~0.1 s): play it at a readable pace
                     {"stream": [x for _, x in flash],
                      "dt": [0.2 if x.startswith("  ") else 0.8 for _, x in flash]},
                     {"pause": 4.0}]}
    for name, sess in (("cli", cli), ("flash", fl)):
        with open(os.path.join(DATA, f"term_{name}.json"), "w") as f:
            json.dump(sess, f, indent=1, ensure_ascii=False)
            f.write("\n")
        print(f"data/term_{name}.json")

# --------------------------------------------------------------------------------------------- render


BG, BAR, FG, DIM, PROMPT, CMD, EDGE = "#0d1117", "#161b22", "#c9d1d9", "#8b949e", "#7ee787", "#f0f6fc", "#30363d"


def _font(size, bold=False):
    import matplotlib
    from PIL import ImageFont
    name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
    return ImageFont.truetype(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name), size)


class Term:
    """A tiny terminal: a list of (text, colour) rows, wrapped at COLS, scrolled at ROWS."""

    def __init__(self, title):
        self.title = title
        self.rows = []
        self.frames = []          # (image, duration ms)
        self.f = _font(15)
        self.fb = _font(15, bold=True)
        self.ft = _font(13)
        self.cw = round(self.f.getlength("M"))
        self.lh = 20
        self.pad = 16
        self.top = 34
        self.w = self.pad * 2 + COLS * self.cw
        self.h = self.top + self.pad + ROWS * self.lh + 8

    def add(self, text, colour=FG, prompt=False):
        first = True
        while True:
            chunk, text = text[:COLS], text[COLS:]
            self.rows.append((chunk, colour, prompt and first))
            first = False
            if not text:
                break

    def snap(self, ms, cursor=False):
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (self.w, self.h), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, self.w, self.top - 8], fill=BAR)
        d.line([0, self.top - 8, self.w, self.top - 8], fill=EDGE)
        for k, c in enumerate(DOTS):
            d.ellipse([12 + 20 * k, 7, 24 + 20 * k, 19], fill=c)
        d.text((80, 6), self.title, font=self.ft, fill=DIM)
        vis = self.rows[-ROWS:]
        for r, (text, colour, prompt) in enumerate(vis):
            y = self.top + r * self.lh
            x = self.pad
            if prompt:
                d.text((x, y), "$", font=self.fb, fill=PROMPT)
                x += 2 * self.cw
                text = text[2:]
            if "   # " in text:
                a, b = text.split("   # ", 1)
                d.text((x, y), a, font=self.fb if prompt else self.f, fill=colour)
                d.text((x + (len(a) + 3) * self.cw, y), "# " + b, font=self.f, fill=DIM)
            else:
                d.text((x, y), text, font=self.fb if prompt else self.f, fill=colour)
        if cursor:
            text, _, prompt = vis[-1] if vis else ("", FG, False)
            y = self.top + (len(vis) - 1) * self.lh
            x = self.pad + len(text) * self.cw
            d.rectangle([x, y + 2, x + self.cw - 1, y + self.lh - 3], fill=FG)
        self.frames.append((img, int(ms)))

    def type_cmd(self, cmd):
        text = "$ " + cmd
        assert len(text) <= COLS, "commands must fit on one row"
        self.rows.append(("$ ", CMD, True))
        self.snap(600, cursor=True)
        k = 2
        while k < len(text):
            k += 1 if text[k] == " " else 2
            self.rows[-1] = (text[:k], CMD, True)
            self.snap(45, cursor=True)
        self.snap(350, cursor=False)


def render():
    for name in ("cli", "flash"):
        with open(os.path.join(DATA, f"term_{name}.json")) as f:
            sess = json.load(f)
        t = Term(sess["title"])
        for ev in sess["events"]:
            if "cmd" in ev:
                t.type_cmd(ev["cmd"])
            elif "out" in ev:
                if t.frames:
                    t.frames[-1] = (t.frames[-1][0], t.frames[-1][1] + int(ev.get("after", 0) * 1000))
                for line in ev["out"]:
                    t.add(line)
                t.snap(100)
            elif "stream" in ev:
                for line, dt in zip(ev["stream"], ev["dt"]):
                    t.add(line)
                    t.snap(dt * 1000)
            elif "pause" in ev:
                t.frames[-1] = (t.frames[-1][0], t.frames[-1][1] + int(ev["pause"] * 1000))
            elif "clear" in ev:
                t.rows = []
        save_gif(t, os.path.join(OUT, f"fsr_hand_{name}.gif"))


DOTS = ("#ff5f56", "#ffbd2e", "#27c93f")


def _palette():
    """Fixed palette: the UI colours and the anti-aliasing ramps of each text colour on its background."""
    from PIL import Image

    def rgb(h):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    cols = [rgb(c) for c in (BG, BAR, EDGE) + DOTS]
    for bg, fg in ((BG, FG), (BG, DIM), (BG, PROMPT), (BG, CMD), (BAR, DIM)):
        a, b = rgb(bg), rgb(fg)
        cols += [tuple(round(x + (y - x) * k / 9) for x, y in zip(a, b)) for k in range(1, 10)]
    for d in DOTS:      # dot edges on the bar
        a, b = rgb(BAR), rgb(d)
        cols += [tuple(round(x + (y - x) * k / 4) for x, y in zip(a, b)) for k in (1, 2, 3)]
    flat = [v for c in cols for v in c]
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat + flat[:3] * (256 - len(cols)))
    return pal


def save_gif(t, path):
    pal = _palette()
    frames = [im.quantize(palette=pal, dither=0) for im, _ in t.frames]
    durs = [max(20, round(ms / 10) * 10) for _, ms in t.frames]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durs, loop=0, optimize=False,
                   disposal=1)
    print(f"{os.path.relpath(path, HW)}: {len(frames)} frames, {sum(durs) / 1000:.1f} s, "
          f"{os.path.getsize(path) / 1e6:.2f} MB")


if __name__ == "__main__":
    {"record": record, "render": render}[sys.argv[1] if len(sys.argv) > 1 else "render"]()
