#!/usr/bin/env python3
"""Board map for fsr_usb_stm32g431 (Rev-B): top view with refdes, values, and functional callouts.

    python3 hardware/scripts/make_board_map.py     writes ../media/board_map.png
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
import pcbnew

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PCB = os.path.join(HW, "fsr_usb_stm32g431.kicad_pcb")
OUT = os.path.abspath(os.path.join(HW, "..", "media", "board_map.png"))
BW, BH = 28.0, 34.0
mm = pcbnew.ToMM

board = pcbnew.LoadBoard(PCB)
_ao = board.GetDesignSettings().GetAuxOrigin()
ox, oy = mm(_ao.x), mm(_ao.y)


def bxy(p):
    return mm(p.x) - ox, oy - mm(p.y)


OFFSET = {
    "U1": (0, 0.35),
    "R1": (0, -0.9), "R2": (0, -0.9), "SW1": (0, 0.2), "D1": (0, 0),
    "C1": (0.8, 0.2), "C2": (0.9, -0.2), "U2": (0.1, 0),
    "R5": (0.2, 0.55), "R6": (0.2, 0.55), "D2": (0, -0.45), "D3": (0, 0.55),
    "C4": (0, 0.55), "R17": (-0.2, -0.55), "C15": (0, 0.55), "C16": (0.5, 0),
    "R21": (0.3, -0.3), "R22": (0.3, 0.3), "C9": (0.3, 0.4), "C3": (0.2, 0.55),
    "R4": (-0.35, -0.4), "R3": (0.45, 0.4), "C11": (0, -0.55),
    "C10": (-0.2, -0.2), "C12": (-0.2, 0), "C13": (-0.2, 0.2),
    "R15": (0.35, -0.2), "R16": (0.35, 0), "C14": (0.35, 0.3),
    "R18": (0, -0.55), "C18": (0, 0), "C17": (0, 0.45),
    "R23": (-0.15, 0.55), "C21": (0.0, -0.45), "C19": (0.2, 0.45),
    "R19": (-0.15, 0.2), "R20": (0.15, -0.2), "C20": (0.1, -0.55),
}
NAME = {
    "U1": "STM32G431CBT6\n(LQFP-48)", "U2": "XC6206\n3.3V", "U3": "LSM6DSVETR\n6-axis IMU",
    "MK1": "ZTS6216\nMic", "J5": "USB-C 16P", "J6": "Qwiic I2C\n(DNP)", "D1": "SRV05-4",
    "SW1": "BOOT (DFU)", "D2": "STAT\n(G)", "D3": "FAULT\n(R)",
}
SWAP = {"R7", "R8", "R9", "R10", "C5", "C6", "C7", "C8", "R11", "R12", "R13", "R14"}

fig = plt.figure(figsize=(7.2, 8.6), dpi=200)
ax = fig.add_axes([0.07, 0.09, 0.90, 0.855])
ax.set_xlim(-2.2, BW + 2.2)
ax.set_ylim(-2.6, BH + 2.4)
ax.set_aspect("equal")
ax.add_patch(FancyBboxPatch((0, 0), BW, BH, boxstyle="round,pad=0,rounding_size=0.8",
                            fc="#e7efe2", ec="#3d5a35", lw=1.2))
for v in range(0, 29, 4):
    ax.axvline(v, color="#c9d6c2", lw=0.4, zorder=0.5)
for v in range(0, 35, 4):
    ax.axhline(v, color="#c9d6c2", lw=0.4, zorder=0.5)
ax.set_xticks(range(0, 29, 4))
ax.set_yticks(range(0, 35, 4))
ax.tick_params(labelsize=7, length=2)
ax.set_xlabel("x (mm), board frame (28.0 mm wide)", fontsize=7.5)
ax.set_ylabel("y (mm), towards the fingers (34.0 mm long)", fontsize=7.5)
for s in ax.spines.values():
    s.set_visible(False)
ax.text(BW / 2, -1.55, "rear edge: USB-C, towards wrist/arm", ha="center", va="center", fontsize=7.5, color="#555")
ax.text(BW / 2, BH + 1.65, "front edge: IMU + Qwiic (DNP), towards fingers & camera", ha="center", va="center",
        fontsize=7.5, color="#555")

labels = []
for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
    ref, val = fp.GetReference(), fp.GetValue()
    top = fp.GetLayer() == pcbnew.F_Cu
    for p in fp.Pads():
        bb = p.GetBoundingBox()
        x0, y1 = bxy(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
        x1, y0 = bxy(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            ax.add_patch(Circle(((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2, fc="white", ec="#333", lw=0.6, zorder=3))
        elif top:
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="#c8a464", ec="none", alpha=0.78, zorder=2))
        else:
            ax.add_patch(Circle(((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2, fc="none", ec="#4a6fb5", lw=0.8,
                                ls="--", zorder=2))
    cx, cy = bxy(fp.GetPosition())
    if ref.startswith("TH"):
        labels.append((cx + (1.3 if cx > BW / 2 else -1.3), cy, ref, "", "hole"))
        continue
    if ref.startswith("H"):
        labels.append((cx, cy + (2.0 if cy < BH / 2 else -2.0), ref, "", "hole"))
        continue
    if ref in ("J1", "J2", "J3", "J4"):
        for p in fp.Pads():
            if "_V33" in p.GetNetname():
                px, py = bxy(p.GetPosition())
                ax.text(px + (1.1 if cx < BW / 2 else -1.1), py, "+", ha="center", va="center", fontsize=8.5,
                        fontweight="bold", color="#b02020", zorder=6)
    if not top:
        if ref == "TP6":
            labels.append((cx - 1.1, cy - 0.95, ref, val, "bottom"))
        elif ref in ("TP3", "TP5"):
            labels.append((cx - 0.85, cy + 0.95, ref, val, "bottom"))
        else:
            labels.append((cx + 0.8, cy, ref, val, "bottom"))
        continue
    c = fp.GetCourtyard(pcbnew.F_Cu)
    if c.OutlineCount():
        bb = c.BBox()
        x0, y1 = bxy(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
        x1, y0 = bxy(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
        ec = "#8a1c1c" if ref == "J6" else "#7a7a7a"
        ls = "--" if ref == "J6" else "-"
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec=ec, lw=0.5, ls=ls, zorder=2.5))
    dx, dy = OFFSET.get(ref, (0, 0))
    kind = "dnp" if ref == "J6" else ("swap" if ref in SWAP else "part")
    labels.append((cx + dx, cy + dy, ref, NAME.get(ref, val), kind))

style = {
    "part": ("#1d1d1d", "white"),
    "swap": ("#8a1c1c", "#fff1d6"),
    "dnp":  ("#6e3b00", "#ffe8cc"),
    "hole": ("#555555", None),
    "bottom": ("#2d4f93", None),
}
for x, y, ref, val, kind in labels:
    col, bg = style[kind]
    txt = ref if not val else "%s\n%s" % (ref, val)
    size = 6.8 if ref in ("U1", "J5", "SW1", "U3", "MK1", "J6") else 4.9
    if kind == "bottom":
        txt = "%s %s" % (ref, val)
        size = 5.0
    bbox = dict(boxstyle="round,pad=0.10", fc=bg, ec="none", alpha=0.84) if bg else None
    ax.text(x, y, txt, ha="left" if kind == "bottom" else "center", va="center", fontsize=size, color=col,
            fontweight="bold" if kind in ("part", "swap", "dnp") else "normal", linespacing=0.95, bbox=bbox, zorder=5)

fig.text(0.5, 0.008,
         "brown: top SMD pads (57 placed parts, 100% Economic PT=0)    dashed blue: bottom SWD/UART test pads\n"
         "red boxes: FSR400B front ends (220R short limit + 22k + 100n, 0603)    red +: 220R-protected +3V3 pin    J6: DNP",
         ha="center", va="bottom", fontsize=6.2, color="#444", linespacing=1.4)
fig.suptitle("fsr_usb_stm32g431 (Rev-B): 28 x 34 mm board map (top view)", fontsize=9.5, fontweight="bold", y=0.982)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
fig.savefig(OUT, metadata={"Software": None})
print("wrote", OUT)
