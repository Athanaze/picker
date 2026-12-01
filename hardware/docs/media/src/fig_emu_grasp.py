#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Figure: a scripted raspberry grasp, streamed by the real firmware running on the CH32X035 emulator.

Reads data/emu_grasp_capture.txt (made by emu_capture.py), decodes it with the host library's
own parser (hardware/host/fsr_hand/protocol.py) and writes docs/media/data/emu_grasp{,-dark}.{svg,png}:
top, the force the script put on each fingertip; bottom, the four channels the firmware sent.

Usage: python3 fig_emu_grasp.py [out_dir]   (default: docs/media/data)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "host")))
import grasp_profile as G  # noqa: E402
import style  # noqa: E402
from fsr_hand.protocol import RawSample, StreamParser  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "data")
CAPTURE = os.path.join(HERE, "data", "emu_grasp_capture.txt")
NAMES = [f[0] for f in G.FINGERS]


def load():
    raw = open(CAPTURE, "rb").read()
    head, _, body = raw.partition(b"\n")
    t0_us = int(head.split(b"=")[1].split()[0])
    items = StreamParser().feed(body)
    samples = [s for s in items if isinstance(s, RawSample)]
    t = [(s.t_us - t0_us) * 1e-6 for s in samples]
    keep = [k for k, x in enumerate(t) if -0.05 <= x <= G.DURATION]
    seqs = [samples[k].seq for k in keep]
    assert all(b - a == 1 for a, b in zip(seqs, seqs[1:])), "lost frames in the capture"
    return [t[k] for k in keep], [[samples[k].values[i] for k in keep] for i in range(4)]


def place_labels(fig, ax, series, t, xs=tuple(1.35 + 0.025 * k for k in range(22)) + tuple(2.75 + 0.025 * k for k in range(22))):
    """Put NAMES[i] above or below line i at the first candidate x where its box clears every line by 4 px."""
    import numpy as np
    r = fig.canvas.get_renderer()
    pts = np.vstack([ax.transData.transform(np.column_stack(xy)) for xy in series])
    boxes = []
    for i, (x, y) in enumerate(series):
        done = False
        for xc in xs:
            k = int(np.argmin(np.abs(np.asarray(x) - xc)))
            for up in (True, False):
                txt = ax.annotate(NAMES[i], (x[k], y[k]), xytext=(0, 4 if up else -4), textcoords="offset points",
                                  ha="center", va="bottom" if up else "top", fontsize=8.5, color=t["ink2"])
                bb = txt.get_window_extent(r).expanded(1.0, 1.0)
                x0, y0, x1, y1 = bb.x0 - 3, bb.y0 - 2, bb.x1 + 3, bb.y1 + 2
                inside = (pts[:, 0] > x0) & (pts[:, 0] < x1) & (pts[:, 1] > y0) & (pts[:, 1] < y1)
                ax_bb = ax.get_window_extent(r)
                clash = any(not (x1 < b[0] or x0 > b[2] or y1 < b[1] or y0 > b[3]) for b in boxes)
                if not inside.any() and not clash and bb.y1 < ax_bb.y1 and bb.y0 > ax_bb.y0:
                    boxes.append((x0, y0, x1, y1))
                    done = True
                    break
                txt.remove()
            if done:
                break
        if not done:
            # fallback: left of the line's first rise (the contact), half-way up the step
            ya = np.asarray(y, float)
            k = int(np.argmax(ya > 0.1 * ya.max()))
            k2 = min(len(ya) - 1, k + max(2, len(ya) // 150))
            txt = ax.annotate(NAMES[i], (x[k], 0.55 * ya[k2]), xytext=(-7, 0), textcoords="offset points",
                              ha="right", va="center", fontsize=8.5, color=t["ink2"])
            bb = txt.get_window_extent(r)
            inside = (pts[:, 0] > bb.x0 - 3) & (pts[:, 0] < bb.x1 + 3) & (pts[:, 1] > bb.y0 - 2) & (pts[:, 1] < bb.y1 + 2)
            if inside.any():
                print(f"warning: the label {NAMES[i]} touches a line")


def draw(theme, t_out, f_out):
    t = style.mpl_setup(theme)
    import matplotlib.pyplot as plt

    col = [t["series"][k] for k in (style.BLUE, style.ORANGE, style.AQUA, style.YELLOW)]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.0, 8.4), sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1.35], "hspace": 0.16})
    fig.subplots_adjust(left=0.085, right=0.985, top=0.835, bottom=0.07)
    n = 1200
    t_in = [G.DURATION * k / n for k in range(n + 1)]

    for ax in (ax1, ax2):
        for k, (a, b, _) in enumerate(G.PHASES):
            if k % 2:
                ax.axvspan(a, b, color=t["wash"], lw=0, zorder=0)
        ax.axvline(G.DETACH, color=t["axis"], lw=1, ls=(0, (3, 3)), zorder=1)
        ax.set_xlim(-0.05, G.DURATION)
    for a, b, label in G.PHASES:
        ax1.text((a + b) / 2, 1.025, label.replace(",\n", " + "), transform=ax1.get_xaxis_transform(),
                 ha="center", va="bottom", color=t["ink2"], fontsize=9.5)

    lines = []
    for i in range(4):
        lines += ax1.plot(t_in, [G.force(i, x) for x in t_in], color=col[i], lw=1.8, zorder=3, label=NAMES[i])
        ax2.plot(t_out, f_out[i], color=col[i], lw=1.6, zorder=3)
    ax1.set_ylabel("force, N")
    ax1.set_ylim(0, 2.2)
    ax1.set_title("Input: the force the script puts on each fingertip", fontsize=10.5, loc="left", pad=24,
                  color=t["ink"], fontweight="bold")
    ax2.set_ylabel("value (0 … 65520)")
    ax2.set_ylim(0, 70000)
    ax2.axhline(65520, color=t["axis"], lw=1, ls=(0, (3, 3)), zorder=1)
    ax2.text(-0.03, 65520, "full scale 65 520", ha="left", va="bottom", fontsize=9, color=t["muted"])
    ax2.set_xlabel("time, s (firmware t_us)")
    ax2.set_title("Output: what the firmware streamed over USB, 200 Hz, 16× oversampled", fontsize=10.5,
                  loc="left", color=t["ink"], fontweight="bold")
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", " ")))

    # direct labels: each next to its own line, where it touches no line and no other label
    fig.canvas.draw()
    place_labels(fig, ax1, [(t_in, [G.force(i, x) for x in t_in]) for i in range(4)], t)
    place_labels(fig, ax2, [(t_out, f_out[i]) for i in range(4)], t)
    k_det = min(range(len(t_out)), key=lambda k: abs(t_out[k] - (G.DETACH + 0.012)))
    ax2.annotate("detach: the berry lets go of the plant,\nthe force drops in about 15 ms",
                 (t_out[k_det], f_out[0][k_det]), xytext=(2.80, 55000), textcoords="data", ha="left", va="center",
                 fontsize=9, color=t["ink2"],
                 arrowprops=dict(arrowstyle="-", color=t["muted"], lw=0.8, shrinkA=2, shrinkB=2))
    noise = max(max(f_out[i][k] for k in range(len(t_out)) if t_out[k] < 0.5) for i in range(4))
    ax2.annotate(f"no contact: {noise} or less\n(FSR open, modelled as 10 MΩ,\nplus ADC noise)", (0.25, noise), xytext=(0, 110),
                 textcoords="offset points", ha="center", va="bottom", fontsize=9, color=t["ink2"],
                 arrowprops=dict(arrowstyle="-", color=t["muted"], lw=0.8, shrinkA=0, shrinkB=2))

    ax1.legend(handles=lines, labels=NAMES, loc="upper left", ncol=2, handlelength=1.6, columnspacing=1.2,
               fontsize=9.5, bbox_to_anchor=(0.0, 1.0))
    fig.text(0.085, 0.972, "A raspberry grasp through the real firmware, on the virtual CH32X035",
             fontsize=12.5, fontweight="bold", color=t["ink"], ha="left", va="top")
    fig.text(0.085, 0.94, "Scripted forces → typical FSR 400 curve → 22 kΩ divider → emulated 12-bit ADC "
             "(1 LSB noise) → fsr_usb_ch32x035.elf → USB → fsr_hand parser. Simulation, not a measurement.",
             fontsize=9, color=t["muted"], ha="left", va="top")
    os.makedirs(OUT, exist_ok=True)
    style.mpl_save(fig, os.path.join(OUT, "emu_grasp"), theme)
    plt.close(fig)


def main():
    t_out, f_out = load()
    print(f"{len(t_out)} frames, {t_out[0]:.3f} .. {t_out[-1]:.3f} s")
    for theme in ("light", "dark"):
        draw(theme, t_out, f_out)


if __name__ == "__main__":
    main()
