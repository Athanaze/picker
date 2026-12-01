#!/usr/bin/env python3
"""Dimensioned mounting sketch for the CH32X035 FSR board on the Amazing Hand.

Usage:  python3 -I make_sketch.py <mesh dir from export_hand_meshes.py> <output dir>

Writes mounting_sketch.svg / .png (hand frame top + side view, PCB drawing) and prints the
FSR cable route lengths used in MOUNTING_SPEC.md.  All numbers here are the spec's numbers;
if you change one, change MOUNTING_SPEC.md too.
"""
import math
import os
import struct
import sys

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.collections import PolyCollection  # noqa: E402
from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: E402

MESH, OUT = sys.argv[1], sys.argv[2]
plt.rcParams.update({"svg.fonttype": "none", "font.size": 7, "svg.hashsalt": "picker-mounting-sketch"})

# ---------------------------------------------------------------- spec numbers (hand frame, mm)
ROLL_X, ROLL_Z = 24.5, -11.5            # SO-101 wrist-roll axis (parallel to Y)
WRIST_FACE_Y, HORN_FACE_Y = -102.2, -114.2
SCREWS = {"S1": (4.00, -91.00), "S2": (46.00, -91.00), "S3": (16.13, -11.65), "S4": (47.54, -20.08)}
SEAT_Z = 35.0                           # saddle top = PCB bottom face
PCB_T = 1.6
BW, BL = 24.0, 32.0                     # board width (X) x length (Y)
B0 = (ROLL_X - BW / 2, -64.0)           # board-local origin (rear-left corner) in hand frame
HOLES = {"H1": (3.0, 29.0), "H2": (21.0, 29.0), "H3": (21.0, 3.0)}
CONN = {"F1 thumb": ("L", 10.5), "F2 index": ("L", 21.5), "F3 middle": ("R", 21.5), "F4 ring": ("R", 10.5)}
CONN_ALONG, CONN_DEPTH, CONN_H = 7.2, 6.0, 4.4   # envelope incl. pads
USB_W, USB_D = 9.0, 7.4
BOOT = (12.0, 13.0)
LED = (4.0, 3.5)
TOOL = {"TH1": (12.0, 30.4), "TH2": (1.6, 16.0), "TH3": (22.4, 16.0)}
CAM_PAD = (6.5, -28.0, 42.5, 2.0)       # x0, y0, x1, y1 on the saddle top
CAM_INSERTS = [(24.5, -24.0), (24.5, -8.0)]
K1 = (4.5, -28.0, 44.5, 12.0, SEAT_Z, 70.0)   # camera + bracket keep-out box
LENS = (24.5, 2.0, 50.0)
PITCH = 25.0
VFOV_HALF = 40.0
SADDLE = [(-1, -97.5), (51, -97.5), (51, -60), (52.5, -26), (52.5, -14), (45, 2), (0, 2), (-1, -40)]
FLEX_ALLOW = 14.5 * math.radians(86) + 14.0 * math.radians(80)   # dorsal path growth, MCP + PIP
MARGIN = 15.0


def bl(x, y):
    """board-local -> hand frame XY"""
    return B0[0] + x, B0[1] + y


def fing(o, ang_deg, yf, z):
    a = math.radians(ang_deg)
    return (o[0] + yf * math.sin(a), o[1] + yf * math.cos(a), z)


def thumb(yf, zoff=14.5):
    o, d = np.array([0.0, -72.5, -39.6]), np.array([-0.342, 0.0, -0.940])
    p = o + d * yf + np.array([0.0, -1.0, 0.0]) * zoff
    return tuple(p)


ZC = SEAT_Z + PCB_T + 2.0     # connector centre height
ROUTES = {
    "F1 thumb": [(*bl(0, 10.5), ZC), (*bl(-8, 10.5), ZC), (0.0, -62.0, 33.0), (-14.0, -72.0, 22.0),
                 (-21.0, -80.0, 0.0), (-21.0, -82.0, -25.0)] + [thumb(y) for y in (10, 30, 52, 70, 80)],
    "F2 index": [(*bl(0, 21.5), ZC), (*bl(-8, 21.5), ZC), (3.0, -38.0, 33.5), (2.0, 2.0, 28.5), (0.5, 8.0, 16.0)]
                + [fing((0, 0), 0, y, 14.5 if y < 60 else 13.0) for y in (30, 52, 70, 80)],
    "F3 middle": [(*bl(BW, 21.5), ZC), (*bl(BW + 8, 21.5), ZC), (46.0, -38.0, 33.5), (45.5, -2.0, 30.0), (37.0, 4.0, 20.0)]
                 + [fing((32.80, -6.04), 6, y, 14.5 if y < 60 else 13.0) for y in (10, 30, 52, 70, 80)],
    "F4 ring": [(*bl(BW, 10.5), ZC), (*bl(BW + 8, 10.5), ZC), (48.0, -48.0, 33.0), (60.0, -22.0, 29.0)]
               + [fing((65.0, -17.06), 13.5, y, 14.5 if y < 60 else 13.0) for y in (10, 30, 52, 70, 80)],
}
COLORS = {"F1 thumb": "#d62728", "F2 index": "#1f77b4", "F3 middle": "#2ca02c", "F4 ring": "#9467bd"}


def stl(p):
    d = open(p, "rb").read()
    if d[:5] == b"solid" and b"facet" in d[:400]:
        v = [list(map(float, ln.split()[1:4])) for ln in d.decode("latin1").splitlines()
             if ln.strip().startswith("vertex")]
        return np.array(v).reshape(-1, 3, 3)
    n = struct.unpack("<I", d[80:84])[0]
    a = np.frombuffer(d[84:84 + 50 * n], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
    return a["v"].reshape(-1, 3, 3).astype(float)


def silhouette(ax, files, h, v, color):
    polys = []
    for f in files:
        t = stl(os.path.join(MESH, f + ".stl"))
        polys += [tri[:, [h, v]] for tri in t]
    ax.add_collection(PolyCollection(polys, facecolors=color, edgecolors="none", zorder=1,
                                 rasterized=True))


def dim(ax, p0, p1, text, off=(0, 0), color="k"):
    ax.annotate("", xy=p1, xytext=p0, arrowprops=dict(arrowstyle="<->", lw=0.6, color=color), zorder=9)
    ax.text((p0[0] + p1[0]) / 2 + off[0], (p0[1] + p1[1]) / 2 + off[1], text, ha="center", va="center",
            fontsize=6.5, color=color, zorder=10, bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85))


def route_len(r):
    return sum(math.dist(r[i], r[i + 1]) for i in range(len(r) - 1))


fig = plt.figure(figsize=(16.5, 11.7))
axT = fig.add_axes([0.045, 0.05, 0.395, 0.88])   # left margin keeps the Y label inside the image
axS = fig.add_axes([0.46, 0.43, 0.52, 0.50])
axP = fig.add_axes([0.50, 0.04, 0.24, 0.36])
axN = fig.add_axes([0.76, 0.04, 0.23, 0.36])

body = ["hand_Palm_Shell", "hand_Wrist_Interface", "hand_Hand_Plate", "soarm_interface", "hand_Top_Shell"]
fingers_open = ["finger_%s_open" % f for f in ("index", "middle", "ring", "thumb")]

# ---------------------------------------------------------------- top view (dorsal)
ax = axT
silhouette(ax, fingers_open, 0, 1, "#f3dcb8")
silhouette(ax, body, 0, 1, "#e4e4e4")
ax.add_patch(Polygon(SADDLE, closed=True, fc="#9ecae1", ec="#08519c", lw=0.8, alpha=0.55, zorder=3))
ax.add_patch(Polygon([(-1, -86), (-1, -72), (-23, -74), (-23, -84)], closed=True, fc="#9ecae1", ec="#08519c",
                     lw=0.6, ls="--", alpha=0.55, zorder=3))
ax.text(-24, -90, "thumb-cable\nguide arm\n(down radial wall\nto Z=-25)", fontsize=5.5, color="#08519c", ha="right")
x0, y0 = B0
ax.add_patch(Rectangle((x0, y0), BW, BL, fc="#41ab5d", ec="#00441b", lw=0.8, zorder=5))
ax.add_patch(Rectangle((K1[0], K1[1]), K1[2] - K1[0], K1[3] - K1[1], fc="#fcbba1", ec="#cb181d", hatch="////",
                       lw=0.8, alpha=0.6, zorder=4))
ax.text(24.5, 14.0, "K1 camera keep-out (above Z=35)", ha="center", fontsize=6, color="#cb181d", zorder=10)
for (cx, cy) in CAM_INSERTS:
    ax.add_patch(Circle((cx, cy), 2.0, fc="white", ec="#cb181d", lw=0.8, zorder=6))
ax.text(27.5, -16, "C1,C2: M3 inserts", fontsize=5.5, color="#cb181d", zorder=10)
for n, (sx, sy) in SCREWS.items():
    ax.add_patch(Circle((sx, sy), 2.5, fc="#fdae6b", ec="#7f2704", lw=0.8, zorder=6))
    ax.text(sx + 3, sy - 4, n, fontsize=6.5, color="#7f2704", zorder=10)
for n, (side, yb) in CONN.items():
    xb = 0 if side == "L" else BW
    xa = xb - CONN_DEPTH if side == "R" else xb
    ax.add_patch(Rectangle(bl(xa if side == "R" else 0, yb - CONN_ALONG / 2), CONN_DEPTH, CONN_ALONG,
                           fc="#f7f7f7", ec="k", lw=0.5, zorder=6))
ax.add_patch(Rectangle(bl(BW / 2 - USB_W / 2, 0), USB_W, USB_D, fc="#bdbdbd", ec="k", lw=0.5, zorder=6))
ax.add_patch(Rectangle((ROLL_X - 6.5, y0 - 26), 13, 26, fc="none", ec="#636363", ls="--", lw=0.6, zorder=6))
ax.text(ROLL_X + 7.5, y0 - 18, "USB-C plug\nkeep-out", fontsize=5.5, color="#636363", zorder=10)
ax.add_patch(Rectangle((ROLL_X - 5, -94.5), 10, 3, fc="#636363", ec="none", zorder=6))
ax.text(ROLL_X + 6, -97, "tie anchor", fontsize=5.5, color="#636363", zorder=10)
for n, r in ROUTES.items():
    a = np.array(r)
    ax.plot(a[:, 0], a[:, 1], color=COLORS[n], lw=1.2, zorder=7)
    ax.text(a[-1, 0] + 2, a[-1, 1], n.split()[0], color=COLORS[n], fontsize=7, zorder=10, weight="bold")
ax.axvline(ROLL_X, color="k", lw=0.5, ls="-.", zorder=2)
ax.text(ROLL_X + 0.8, 128, "wrist-roll axis X=24.5", fontsize=6, rotation=90, va="top")
dim(ax, (x0, y0 - 4), (x0 + BW, y0 - 4), "24.0", off=(0, -2.5))
dim(ax, (x0 - 4, y0), (x0 - 4, y0 + BL), "32.0", off=(-3, 0))
ax.text(x0 + 1, y0 + BL / 2, "PCB", fontsize=7, color="white", weight="bold", zorder=10)
ax.text(x0 + BW + 1, y0 - 9, "PCB rear-left corner\n= (12.5, -64.0, 35.0)", fontsize=5.5, zorder=10)
ax.set_xlim(-70, 105)
ax.set_ylim(-120, 130)
ax.set_aspect("equal")
ax.grid(True, lw=0.25)
ax.set_xlabel("X (mm)  -> ring finger")
ax.set_ylabel("Y (mm)  -> fingertips")
ax.set_title("TOP (dorsal) view, right hand, fingers open. Hand frame origin = index MCP centre", fontsize=8)

# ---------------------------------------------------------------- side view (from the radial side)
ax = axS
silhouette(ax, ["finger_%s_closed" % f for f in ("index", "middle", "ring", "thumb")], 1, 2, "#fbe9d0")
silhouette(ax, fingers_open, 1, 2, "#f3dcb8")
silhouette(ax, body, 1, 2, "#e4e4e4")
ax.add_patch(Rectangle((-97.5, 28.0), 99.5, SEAT_Z - 28.0, fc="#9ecae1", ec="#08519c", lw=0.6, alpha=0.6, zorder=3))
ax.add_patch(Rectangle((y0, SEAT_Z), BL, PCB_T, fc="#41ab5d", ec="#00441b", lw=0.6, zorder=5))
ax.add_patch(Rectangle((y0 + 6.9, SEAT_Z + PCB_T), 7.2, CONN_H, fc="#f7f7f7", ec="k", lw=0.5, zorder=6))
ax.add_patch(Rectangle((y0 + 17.9, SEAT_Z + PCB_T), 7.2, CONN_H, fc="#f7f7f7", ec="k", lw=0.5, zorder=6))
ax.add_patch(Rectangle((y0 - 26, SEAT_Z + PCB_T - 1.4), 26, 7.0, fc="none", ec="#636363", ls="--", lw=0.6, zorder=6))
ax.add_patch(Rectangle((K1[1], K1[4]), K1[3] - K1[1], K1[5] - K1[4], fc="#fcbba1", ec="#cb181d", hatch="////",
                       lw=0.6, alpha=0.5, zorder=4))
p, a = math.radians(PITCH), np.array([math.cos(math.radians(PITCH)), -math.sin(math.radians(PITCH))])
u = np.array([math.sin(p), math.cos(p)])
L = np.array(LENS[1:])
back = L - a * 9.0
mod = [back - u * 16, back + u * 16, back + u * 16 + a * 2, back - u * 16 + a * 2]
ax.add_patch(Polygon(mod, closed=True, fc="#525252", ec="k", lw=0.5, zorder=7))
lens = [L - u * 7 - a * 7, L + u * 7 - a * 7, L + u * 7, L - u * 7]
ax.add_patch(Polygon(lens, closed=True, fc="#252525", ec="k", lw=0.5, zorder=7))
for s in (-1, 1):
    ang = -PITCH + s * VFOV_HALF
    d = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
    ax.plot([L[0], L[0] + d[0] * 150], [L[1], L[1] + d[1] * 150], color="#cb181d", lw=0.6, ls="--", zorder=8)
ax.plot([L[0], L[0] + a[0] * 150], [L[1], L[1] + a[1] * 150], color="#cb181d", lw=0.8, zorder=8)
ax.text(L[0] + 3, L[1] + 5, "lens C=(24.5, +2, 50)\npitch 25 deg down\nK2: +-40 deg (dashed)", fontsize=6,
        color="#cb181d", zorder=10)
ax.axhline(ROLL_Z, color="k", lw=0.5, ls="-.")
ax.text(60, ROLL_Z + 1.5, "wrist-roll axis Z=-11.5", fontsize=6)
ax.axvline(WRIST_FACE_Y, color="#636363", lw=0.5, ls=":")
ax.axvline(HORN_FACE_Y, color="#636363", lw=0.5, ls=":")
ax.text(WRIST_FACE_Y + 0.5, -125, "hand wrist face\nY=-102.2", fontsize=5.5, rotation=90)
ax.text(HORN_FACE_Y + 0.5, -125, "servo-horn face\nY=-114.2", fontsize=5.5, rotation=90)
for n, r in ROUTES.items():
    arr = np.array(r)
    ax.plot(arr[:, 1], arr[:, 2], color=COLORS[n], lw=1.0, zorder=8)
dim(ax, (y0 - 3, 30.1), (y0 - 3, SEAT_Z), "", color="#08519c")
ax.text(-128, 40.0, "saddle: shell crown Z<=30.1,\nflat seat Z=35.0", fontsize=6, color="#08519c")
ax.text(y0 - 40, SEAT_Z + 14, "PCB Z 35.0-36.6, connectors <= 41.0", fontsize=6, color="#00441b")
ax.set_xlim(-130, 150)
ax.set_ylim(-135, 80)
ax.set_aspect("equal")
ax.grid(True, lw=0.25)
ax.set_xlabel("Y (mm)  -> fingertips")
ax.set_ylabel("Z (mm)  -> dorsal")
ax.set_title("SIDE view from the radial (thumb) side; pale = fingers fully closed (86/80 deg)", fontsize=8)

# ---------------------------------------------------------------- PCB drawing (board-local, top view)
ax = axP
ax.add_patch(Rectangle((0, 0), BW, BL, fc="#c7e9c0", ec="#00441b", lw=1.0))
for n, (hx, hy) in HOLES.items():
    ax.add_patch(Circle((hx, hy), 2.8, fc="white", ec="#525252", lw=0.5, ls="--"))
    ax.add_patch(Circle((hx, hy), 1.1, fc="#525252", ec="k", lw=0.5))
    ax.text(hx, hy - 4.0 if hy > 16 else hy + 3.4, "%s\n(%.1f, %.1f)" % (n, hx, hy), ha="center", fontsize=5.5)
for n, (tx, ty) in TOOL.items():
    ax.add_patch(Circle((tx, ty), 0.576, fc="k"))
    ax.text(tx, ty + 1.2, n, ha="center", fontsize=4.5)
for n, (side, yb) in CONN.items():
    if side == "L":
        ax.add_patch(Rectangle((0, yb - CONN_ALONG / 2), CONN_DEPTH, CONN_ALONG, fc="white", ec="k", lw=0.6))
        ax.annotate("", xy=(0.2, yb), xytext=(-5, yb), arrowprops=dict(arrowstyle="->", lw=0.8))
        ax.text(-5.5, yb + 1.2, n, ha="right", fontsize=6)
        ax.text(-5.5, yb - 2.2, "y=%.1f" % yb, ha="right", fontsize=5.5)
    else:
        ax.add_patch(Rectangle((BW - CONN_DEPTH, yb - CONN_ALONG / 2), CONN_DEPTH, CONN_ALONG, fc="white", ec="k",
                               lw=0.6))
        ax.annotate("", xy=(BW - 0.2, yb), xytext=(BW + 5, yb), arrowprops=dict(arrowstyle="->", lw=0.8))
        ax.text(BW + 5.5, yb + 1.2, n, ha="left", fontsize=6)
        ax.text(BW + 5.5, yb - 2.2, "y=%.1f" % yb, ha="left", fontsize=5.5)
ax.add_patch(Rectangle((BW / 2 - USB_W / 2, 0), USB_W, USB_D, fc="#d9d9d9", ec="k", lw=0.6))
ax.text(BW / 2, 3.2, "USB-C", ha="center", fontsize=6)
ax.annotate("", xy=(BW / 2, 0.2), xytext=(BW / 2, -5), arrowprops=dict(arrowstyle="->", lw=0.8))
ax.add_patch(Rectangle((BOOT[0] - 2.55, BOOT[1] - 2.55), 5.1, 5.1, fc="#fee391", ec="k", lw=0.6))
ax.text(BOOT[0], BOOT[1] - 0.6, "BOOT", ha="center", fontsize=5.5)
ax.add_patch(Rectangle((LED[0] - 0.8, LED[1] - 0.4), 1.6, 0.8, fc="#ef3b2c", ec="k", lw=0.4))
ax.text(LED[0], LED[1] + 1.0, "LED", ha="center", fontsize=5)
ax.text(BW / 2, 22.0, "MCU +\npassives\n(top side only)", ha="center", fontsize=5.5, color="#00441b")
ax.text(BW / 2, BL + 1.5, "FRONT edge (fingers)", ha="center", fontsize=6)
ax.text(BW / 2, -7.5, "REAR edge (arm, USB cable)", ha="center", fontsize=6)
dim(ax, (0, BL + 4.5), (BW, BL + 4.5), "24.0")
dim(ax, (BW + 15, 0), (BW + 15, BL), "32.0")
ax.set_xlim(-22, BW + 22)
ax.set_ylim(-11, BL + 8)
ax.set_aspect("equal")
ax.axis("off")
ax.set_title("PCB, board-local frame, KiCad top view (origin = rear-left corner)", fontsize=8)

# ---------------------------------------------------------------- notes + route lengths
lines = ["FSR cable length, connector face -> solder joint", "(route + 41 mm flex allowance + 15 mm margin):"]
for n, r in ROUTES.items():
    lr = route_len(r)
    lines.append("  %-9s route %5.0f  ->  cut to %3.0f mm" % (n, lr, 5 * math.ceil((lr + FLEX_ALLOW + MARGIN) / 5)))
lines += ["", "Saddle: 4 pegs dia 4.8 into the top-shell wells,",
          "M2.5x20 screws replace the 2.5x8 ones (S1-S4).",
          "PCB: 3x M2x5 into M2 heat-set inserts; bottom flat,",
          "no parts; top side parts <= 5.0 mm.",
          "Connectors: JST GH 1.25 mm 2-pin, SMD side entry,",
          "latching; plug enters from outside the edge.",
          "Not to scale for the PCB panel vs. the hand panels."]
axN.axis("off")
axN.text(0, 1, "\n".join(lines), va="top", ha="left", family="monospace", fontsize=6.5, transform=axN.transAxes)
for n, r in ROUTES.items():
    lr = route_len(r)
    print("%-10s route %.1f mm  + flex %.1f + margin %.0f = %.1f mm" % (n, lr, FLEX_ALLOW, MARGIN, lr + FLEX_ALLOW + MARGIN))

fig.suptitle("CH32X035 FSR board on the Pollen Amazing Hand (right) + SO-101: mounting sketch, all dimensions mm, "
             "hand frame", fontsize=10)
# CC BY 4.0 attribution for the hand outlines (THIRD_PARTY.md section 6)
fig.text(0.5, 0.004, "Hand, finger and wrist-interface outlines: based on the Amazing Hand by Pollen Robotics, "
         "https://github.com/pollen-robotics/AmazingHand (commit 3e82410), licensed CC BY 4.0, "
         "https://creativecommons.org/licenses/by/4.0/\n"
         "Changes: parts posed in the hand frame, projected to 2-D silhouettes, dimensions and annotations added.\n"
         "This drawing is the mounting spec (rev 1). The printed parts differ in details (screw-head seat Z 31.2 and "
         "2.5 x 22 screws, M2 x 4 board screws, camera inserts at Y -23 / -7, longer cable cuts, a second camera "
         "bracket at 45 deg): see mechanical/README.md.", ha="center", va="bottom", fontsize=7,
         color="#444444", linespacing=1.4)
os.makedirs(OUT, exist_ok=True)
fig.savefig(os.path.join(OUT, "mounting_sketch.svg"), metadata={"Date": None}, dpi=130)
fig.savefig(os.path.join(OUT, "mounting_sketch.png"), dpi=110)
print("wrote", OUT)
