#!/usr/bin/env python3
"""Figure: cost of one JLCPCB order (2 or 5 assembled boards) for each MCU option.

Numbers: docs/mcu_simulator_comparison.md, section 1 and 2 (JLC parts API 2026-11-30, JLC fee page
of Oct 22, 2026). Same fee model for every chip; no shipping/VAT; without the optional $0.45
placement confirmation. All rows are the solder-pad version of the board: per-finger connectors
add the same amount to every row (one more Extended fee plus the connector parts).

Writes docs/media/cost_per_order{,-dark}.{svg,png}.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import style

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

# name, sub-label, (2 boards low, high), (5 boards low, high), kind of the high value
ROWS = [
    ("CH32X035F7P6", "TSSOP-20 · chosen", (22.45, 22.45), (24.81, 24.81), None),
    ("STM32F042F6P6", "TSSOP-20", (25.01, 25.43), (31.20, 31.66), "range"),
    ("STM32F072C8T6", "LQFP-48 · earlier runner-up", (27.08, 27.50), (36.45, 36.88), "range"),
    ("RP2040, cheapest variant", "out-of-spec crystal + other flash", (29.25, 32.53), (34.32, 42.52), "xray"),
    ("RP2040 rev 1.0", "as designed · alternative board", (34.58, 37.86), (45.61, 53.81), "xray"),
]


def money(v):
    return "$%.2f" % v


def draw(theme):
    t = style.mpl_setup(theme)
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    c2 = t["series"][style.BLUE]
    c5 = t["series"][style.ORANGE]
    n = len(ROWS)
    fig, ax = plt.subplots(figsize=(10.5, 5.8))
    fig.subplots_adjust(left=0.235, right=0.975, top=0.81, bottom=0.2)
    h = 0.32
    base2, base5 = ROWS[0][2][0], ROWS[0][3][0]
    for i, (name, sub, (a2, b2), (a5, b5), kind) in enumerate(ROWS):
        y = n - 1 - i
        for (lo, hi), col, dy, base in (((a2, b2), c2, +h / 2 + 0.02, base2), ((a5, b5), c5, -h / 2 - 0.02, base5)):
            ax.barh(y + dy, lo, height=h, color=col, zorder=3, lw=0)
            if hi > lo:
                ax.barh(y + dy, hi - lo, left=lo, height=h, color=style.mix(col, t["surface"], 0.65),
                        hatch="////", edgecolor=col, lw=0, zorder=3)
            if kind is None:
                txt = money(lo)
            elif kind == "range":
                txt = "%s–%.2f   +%.1f–%.1f" % (money(lo), hi, lo - base, hi - base)
            else:
                txt = "%s   +%.2f   (X-ray: %s)" % (money(lo), lo - base, money(hi))
            ax.text(hi + 0.6, y + dy, txt, va="center", ha="left", fontsize=9.2, color=t["ink"], zorder=4)
    ax.set_yticks(range(n))
    ax.set_yticklabels([])
    for i, (name, sub, *_ ) in enumerate(ROWS):
        y = n - 1 - i
        ax.text(-0.012, y + 0.12, name, transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontsize=10.5, color=t["ink"], fontweight="bold" if i == 0 else "normal")
        ax.text(-0.012, y - 0.2, sub, transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontsize=8.6, color=t["ink2"])
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, 76)
    ax.set_xticks(range(0, 71, 10))
    ax.set_xticklabels(["$%d" % v for v in range(0, 71, 10)])
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("total per order, US$ (PCB + Economic PCBA + parts + fees)")
    ax.set_ylim(-0.6, n - 0.4)

    handles = [Patch(color=c2, lw=0), Patch(color=c5, lw=0),
               Patch(facecolor=style.mix(t["ink2"], t["surface"], 0.65), hatch="////", edgecolor=t["ink2"], lw=0)]
    fig.legend(handles, ["2 assembled boards", "5 assembled boards",
                         "upper estimate (STM32: spread of 3 cost scripts; RP2040: if JLC X-rays the QFN)"],
               loc="upper left", bbox_to_anchor=(0.012, 0.895), ncol=3, fontsize=9.2, handlelength=1.6,
               columnspacing=1.6)
    fig.text(0.015, 0.965, "Cost of one JLCPCB order, by microcontroller", fontsize=13.5, fontweight="bold",
             color=t["ink"], va="top")
    fig.text(0.975, 0.965, "+x = extra over the CH32 board", fontsize=9, color=t["ink2"], va="top", ha="right")
    fig.text(0.015, 0.02, "Same 4-FSR board with each chip (solder-pad version). JLC parts API 2026-11-30, fee page of "
             "Oct 22, 2026. Excludes shipping, VAT and the optional $0.45 placement check.\n"
             "Source: docs/mcu_simulator_comparison.md. Per-finger connectors add the same fee and parts to every row.",
             fontsize=8, color=t["muted"], va="bottom", linespacing=1.4)
    style.mpl_save(fig, os.path.join(OUT, "cost_per_order"), theme)
    plt.close(fig)


if __name__ == "__main__":
    for th in ("light", "dark"):
        draw(th)
    print("cost_per_order: ok")
