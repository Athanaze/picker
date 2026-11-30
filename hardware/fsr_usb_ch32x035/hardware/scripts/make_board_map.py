#!/usr/bin/env python3
"""Board map: every part's reference designator and value at its place on the board (top view), in the
board frame of mechanical/MOUNTING_SPEC.md section 5 (mm from the rear-left corner, y towards the fingers).
The silkscreen has no room for reference designators, so this picture stands in for them.

    python3 hardware/scripts/make_board_map.py          writes hardware/renders/board_map.png

Needs KiCad's Python module (pcbnew) and matplotlib. Reads the .kicad_pcb only.
"""
import math, os, sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
import pcbnew

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PCB = os.path.join(HW, "fsr_usb_ch32x035.kicad_pcb")
OUT = os.path.join(HW, "renders", "board_map.png")
BW, BH = 24.0, 32.0
mm = pcbnew.ToMM

board = pcbnew.LoadBoard(PCB)
_ao = board.GetDesignSettings().GetAuxOrigin()                       # aux origin = rear-left corner
ox, oy = mm(_ao.x), mm(_ao.y)


def bxy(p):
    return mm(p.x) - ox, oy - mm(p.y)


# label offsets (mm, board frame) where the part centre is too crowded or covered
OFFSET = {"R4": (-0.15, -1.35), "C4": (0.35, -1.35), "R1": (0, -0.8), "R2": (0, -0.8), "D1": (0, 0),
          "C3": (0, 0.8), "R3": (0, 0.8), "R6": (0, 0), "C1": (0.9, 0), "SW1": (0, 1.4)}
# names printed with the value instead of the bare value
NAME = {"U1": "CH32X035F7P6", "U2": "3.3 V LDO", "J5": "USB-C", "D1": "ESD", "SW1": "BOOT",
        "D2": "power LED", "D3": "status LED"}
SWAP = {"R7", "R8", "R9", "R10", "C5", "C6", "C7", "C8"}      # FSR front end, hand-swappable 0603

fig = plt.figure(figsize=(6.4, 8.0), dpi=200)
ax = fig.add_axes([0.07, 0.09, 0.9, 0.855])
ax.set_xlim(-2.0, BW + 2.0); ax.set_ylim(-2.6, BH + 2.4); ax.set_aspect("equal")
ax.add_patch(FancyBboxPatch((0, 0), BW, BH, boxstyle="round,pad=0,rounding_size=0.8", fc="#e7efe2", ec="#3d5a35", lw=1.2))
for v in range(0, 25, 4):
    ax.axvline(v, color="#c9d6c2", lw=0.4, zorder=0.5)
for v in range(0, 33, 4):
    ax.axhline(v, color="#c9d6c2", lw=0.4, zorder=0.5)
ax.set_xticks(range(0, 25, 4)); ax.set_yticks(range(0, 33, 4))
ax.tick_params(labelsize=7, length=2)
ax.set_xlabel("x (mm), board frame", fontsize=7); ax.set_ylabel("y (mm), towards the fingers", fontsize=7)
for s in ax.spines.values():
    s.set_visible(False)
ax.text(BW / 2, -1.5, "rear edge: USB-C, towards the arm", ha="center", va="center", fontsize=7, color="#555")
ax.text(BW / 2, BH + 1.7, "front edge: towards the fingers and the camera", ha="center", va="center", fontsize=7,
        color="#555")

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
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="#c8a464", ec="none", alpha=0.75, zorder=2))
        else:
            ax.add_patch(Circle(((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2, fc="none", ec="#4a6fb5", lw=0.8,
                                ls="--", zorder=2))
    cx, cy = bxy(fp.GetPosition())
    if ref.startswith("TH"):                                         # tooling holes: label outside the board
        labels.append((cx + (1.25 if cx > BW / 2 else -1.25), cy, ref, "", "hole"))
        continue
    if ref.startswith("H"):
        labels.append((cx, cy + (1.9 if cy < BH / 2 else -1.9), ref, "", "hole"))
        continue
    if ref in ("J1", "J2", "J3", "J4"):                              # "+" at the 3.3 V pin, as on the silkscreen
        for p in fp.Pads():
            if p.GetNetname() == "+3V3":
                px, py = bxy(p.GetPosition())
                ax.text(px + (1.25 if cx < BW / 2 else -1.25), py, "+", ha="center", va="center", fontsize=9,
                        fontweight="bold", color="#b02020", zorder=5)
    if not top:                                                      # test pads (bottom side)
        labels.append((cx + 1.35, cy, ref, val, "bottom"))
        continue
    c = fp.GetCourtyard(pcbnew.F_Cu)
    if c.OutlineCount():
        bb = c.BBox()
        x0, y1 = bxy(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
        x1, y0 = bxy(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec="#7a7a7a", lw=0.4, zorder=2.5))
    dx, dy = OFFSET.get(ref, (0, 0))
    labels.append((cx + dx, cy + dy, ref, NAME.get(ref, val), "swap" if ref in SWAP else "part"))

style = {"part": ("#1d1d1d", "white"), "swap": ("#8a1c1c", "#fff1d6"), "hole": ("#555555", None),
         "bottom": ("#2d4f93", None)}
for x, y, ref, val, kind in labels:
    col, bg = style[kind]
    txt = ref if not val else "%s\n%s" % (ref, val)
    size = 7.5 if ref in ("U1", "J5", "SW1") else 5.6
    if kind == "bottom":
        txt = "%s %s" % (ref, val)
    bbox = dict(boxstyle="round,pad=0.12", fc=bg, ec="none", alpha=0.85) if bg else None
    ax.text(x, y, txt, ha="left" if kind == "bottom" else "center", va="center", fontsize=size, color=col,
            fontweight="bold" if kind in ("part", "swap") else "normal", linespacing=0.95, bbox=bbox, zorder=5)

fig.text(0.5, 0.008, "brown: top-side pads (all parts)    dashed blue: bottom-side test pads\n"
         "red labels: FSR front end (22k + 100n, 0603, swappable by hand)    red +: 3.3 V pin of each FSR connector",
         ha="center", va="bottom", fontsize=6, color="#444", linespacing=1.4)
fig.suptitle("fsr_usb_ch32x035 rev A: board map, top view", fontsize=9, y=0.985)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
fig.savefig(OUT, metadata={"Software": None})
print("wrote", OUT)
