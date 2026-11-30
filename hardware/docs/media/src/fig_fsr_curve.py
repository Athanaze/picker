#!/usr/bin/env python3
"""Figure: typical FSR 400 force -> resistance -> pin voltage / ADC counts with the 22 kOhm divider.

Writes docs/media/fsr_force_curve{,-dark}.{svg,png}.
Usage: python3 fig_fsr_curve.py [out_dir]   (default: the media folder above this script)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import style
from fsr400_data import GRAPH_RF, VOUT_RF, ACTUATION_G, FULL_SCALE, VDD, R_PD, counts

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
GRIP = (20, 500)   # raspberry grip range used in the calibration guide (about 0.2-5 N)


def interp_loglog(data, g):
    import math
    for (g0, r0), (g1, r1) in zip(data, data[1:]):
        if g0 <= g <= g1:
            t = (math.log(g) - math.log(g0)) / (math.log(g1) - math.log(g0))
            return math.exp(math.log(r0) + t * (math.log(r1) - math.log(r0)))
    raise ValueError(g)


def gram_label(g):
    n = g * 9.80665e-3
    return "%d g\n%s N" % (g, ("%.1f" % n).rstrip("0").rstrip(".") if n < 10 else "%.0f" % n)


def draw(theme):
    t = style.mpl_setup(theme)
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FixedLocator, NullLocator, FuncFormatter

    c_graph = t["series"][style.BLUE]
    c_vout = t["series"][style.ORANGE]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 5.2))
    fig.subplots_adjust(left=0.075, right=0.985, top=0.75, bottom=0.2, wspace=0.27)

    xt = [20, 50, 100, 200, 500, 1000, 2000]
    for ax in (ax1, ax2):
        ax.set_xscale("log")
        ax.set_xlim(14, 2200)
        ax.xaxis.set_major_locator(FixedLocator(xt))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: gram_label(int(round(v)))))
        ax.tick_params(axis="x", labelsize=9)
        ax.axvspan(GRIP[0], GRIP[1], color=t["wash"], zorder=0, lw=0)
        ax.axvline(ACTUATION_G, color=t["axis"], lw=1, zorder=1)
        ax.set_xlabel("force on the 5.6 mm active area", labelpad=6)

    # ---- panel 1: resistance
    gx, gr = zip(*GRAPH_RF)
    vx, vr = zip(*VOUT_RF)
    ax1.set_yscale("log")
    ax1.set_ylim(1_000, 1_000_000)
    ax1.yaxis.set_major_locator(FixedLocator([1e3, 3e3, 1e4, 3e4, 1e5, 3e5, 1e6]))
    ax1.yaxis.set_minor_locator(NullLocator())
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda v, _: ("%d k" % (v / 1e3)) if v < 1e6 else "1 M"))
    ax1.set_ylabel("FSR resistance (Ω)")
    ax1.plot(gx, gr, color=c_graph, zorder=3)
    ax1.plot(vx, vr, color=c_vout, zorder=3, marker="o", ms=4.5, mec=t["surface"], mew=1.2)
    ax1.set_title("1 · Force → FSR resistance")
    ax1.text(15.5, 900_000, "< 0.2 N: open,\n> 10 MΩ", fontsize=8.5, color=t["ink2"],
             va="top", ha="left", linespacing=1.25)
    ax1.text((GRIP[0] * GRIP[1]) ** 0.5, 1_250, "raspberry grip range", fontsize=8.5,
             color=t["ink2"], ha="center", va="bottom")

    # ---- panel 2: counts and voltage, 22 k
    ax2.set_ylim(0, FULL_SCALE * 1.04)
    yt = [0, 16380, 32760, 49140, 65520]
    ax2.yaxis.set_major_locator(FixedLocator(yt))
    ax2.yaxis.set_major_formatter(FuncFormatter(
        lambda v, _: "{:,}".format(int(v)).replace(",", " ") + "\n%.2f V" % (v / FULL_SCALE * VDD)))
    ax2.tick_params(axis="y", labelsize=8.5)
    ax2.set_ylabel("board output f (counts) and pin voltage", labelpad=4)
    gc = [counts(r) for r in gr]
    vc = [counts(r) for r in vr]
    import math
    bx = [math.exp(math.log(26) + i / 80 * (math.log(1000) - math.log(26))) for i in range(81)]
    ax2.fill_between(bx, [counts(interp_loglog(GRAPH_RF, x)) for x in bx],
                     [counts(interp_loglog(VOUT_RF, x)) for x in bx],
                     color=c_graph, alpha=0.10, lw=0, zorder=2)
    ax2.plot(gx, gc, color=c_graph, zorder=3)
    ax2.plot(vx, vc, color=c_vout, zorder=3, marker="o", ms=4.5, mec=t["surface"], mew=1.2)
    ax2.set_title("2 · → board output with the 22 kΩ pull-down")
    ax2.axhline(FULL_SCALE, color=t["axis"], lw=1, zorder=1)

    # annotate 3 forces with the range between the two curves
    for g, dy in ((50, -0.0), (100, 0.0), (500, 0.0)):
        a = counts(interp_loglog(GRAPH_RF, g))
        b = counts(interp_loglog(VOUT_RF, g))
        lo, hi = sorted((a, b))
        ax2.plot([g, g], [lo, hi], color=t["ink2"], lw=1.2, zorder=4)
        ax2.text(g * 1.08, lo - 2600, "%s g: %d–%d %%" % (g, round(lo / FULL_SCALE * 100), round(hi / FULL_SCALE * 100)),
                 fontsize=8.5, color=t["ink"], va="top", ha="left", zorder=5)
    ax2.text(15.5, 2600, "no touch ≈ 0", fontsize=8.5, color=t["ink2"], va="bottom")

    # shared legend + title + source line
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=c_graph, lw=2),
               Line2D([], [], color=c_vout, lw=2, marker="o", ms=4.5, mec=t["surface"], mew=1.2)]
    fig.legend(handles, ["datasheet force–resistance graph",
                         "datasheet VOUT curves, converted to resistance"],
               loc="upper left", bbox_to_anchor=(0.068, 0.905), ncol=2, fontsize=9.5, handlelength=2.2,
               columnspacing=2.0)
    fig.text(0.075, 0.965, "FSR 400: typical force → resistance → ADC counts", fontsize=13.5,
             fontweight="bold", color=t["ink"], va="top")
    fig.text(0.985, 0.965, "typical curves, reference only — calibrate each mounted finger",
             fontsize=9, color=t["ink2"], va="top", ha="right")
    fig.text(0.075, 0.018, "Source: Interlink FSR 400 Series Data Sheet (PDS-10004-C) p. 3, digitized. "
             "f = 65520 · 22 kΩ / (22 kΩ + R_FSR); pin voltage = 3.3 V · f / 65520. Shaded: 20–500 g.",
             fontsize=8, color=t["muted"], va="bottom")
    style.mpl_save(fig, os.path.join(OUT, "fsr_force_curve"), theme)
    plt.close(fig)


if __name__ == "__main__":
    for th in ("light", "dark"):
        draw(th)
    print("fsr_force_curve: ok")
