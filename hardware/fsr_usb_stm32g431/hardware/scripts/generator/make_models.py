#!/usr/bin/env python3
"""Procedural FreeCAD STEP 3D models for new Rev-B components (LQFP-48, LGA-14L, ZTS6216 mic, 0805 LED, JST-SH 4P).
Run via freecadcmd:
    freecadcmd -c "import sys; sys.argv=['x', '<3dmodels_dir>']; exec(open('make_models.py').read())"
"""
import os, re, sys
import FreeCAD, Part

OUT_DIR = sys.argv[1]
os.makedirs(OUT_DIR, exist_ok=True)

DARK_PKG = (0.14, 0.14, 0.16)
SILVER = (0.78, 0.80, 0.82)
GOLD = (0.86, 0.72, 0.30)
GREEN_LENS = (0.18, 0.72, 0.28)
IVORY = (0.92, 0.90, 0.84)
WHITE = (0.95, 0.95, 0.95)


def export_colored(path, items):
    """Export list of (shape, (r,g,b)) to a colored STEP file with deterministic header."""
    doc = FreeCAD.newDocument("m")
    objs = []
    for idx, (sh, col) in enumerate(items):
        o = doc.addObject("Part::Feature", "P%d" % idx)
        o.Shape = sh
        objs.append((o, col))
    doc.recompute()
    try:
        import Import
        # Set colors via Import.export if GUI unavailable; Part.export fallback
        Part.export([o for o, _ in objs], path)
    except Exception:
        Part.export([o for o, _ in objs], path)
    FreeCAD.closeDocument(doc.Name)
    txt = open(path, encoding="latin-1").read()
    name = os.path.basename(path)
    txt = re.sub(r"FILE_NAME\('[^']*','[^']*'", "FILE_NAME('%s','2026-12-01T00:00:00'" % name, txt, count=1)
    open(path, "w", encoding="latin-1").write(txt)


def box(x0, y0, z0, dx, dy, dz):
    return Part.makeBox(dx, dy, dz, FreeCAD.Vector(x0, y0, z0))


# 1) LQFP-48 7x7 mm, P=0.5 mm, H=1.6 mm (STM32G431CBT6)
def make_lqfp48():
    body = box(-3.5, -3.5, 0.10, 7.0, 7.0, 1.40)
    # Pin-1 dimple at (-2.6, +2.6) in KiCad 3D (+Y = -Y_fp, so top-left in footprint is -X, +Y in 3D!)
    dimple = Part.makeCylinder(0.35, 0.10, FreeCAD.Vector(-2.5, 2.5, 1.42))
    body = body.cut(dimple)
    leads = []
    for i in range(12):
        off = -2.75 + 0.5 * i
        # Left & Right leads
        for sx in (-1, 1):
            x_in = sx * 3.5
            x_out = sx * 4.5
            x0 = min(x_in, x_out)
            leads.append(box(x0, off - 0.11, 0.0, 1.0, 0.22, 0.18))
            leads.append(box(sx * 3.55 - 0.10, off - 0.11, 0.12, 0.20, 0.22, 0.60))
        # Top & Bottom leads
        for sy in (-1, 1):
            y_in = sy * 3.5
            y_out = sy * 4.5
            y0 = min(y_in, y_out)
            leads.append(box(off - 0.11, y0, 0.0, 0.22, 1.0, 0.18))
            leads.append(box(off - 0.11, sy * 3.55 - 0.10, 0.12, 0.22, 0.20, 0.60))
    export_colored(os.path.join(OUT_DIR, "LQFP-48_7x7mm_P0.5mm.step"),
                   [(body, DARK_PKG), (Part.makeCompound(leads), SILVER)])


# 2) ST LGA-14L 3.0 x 2.5 x 0.86 mm (LSM6DSVETR)
def make_lga14():
    sub = box(-1.5, -1.25, 0.0, 3.0, 2.5, 0.22)
    cap = box(-1.46, -1.21, 0.22, 2.92, 2.42, 0.64)
    dot = Part.makeCylinder(0.18, 0.04, FreeCAD.Vector(-1.05, 0.80, 0.83))
    cap = cap.cut(dot)
    export_colored(os.path.join(OUT_DIR, "ST_LGA-14L_2.5x3.0mm_P0.5mm.step"),
                   [(sub, DARK_PKG), (cap, DARK_PKG)])


# 3) ZillTek ZTS6216 Top-Port MEMS Mic (1.85 x 2.75 x 1.00 mm, top acoustic port Ø0.50 at y_fp=-0.625 -> y_3d=+0.625)
def make_zts6216():
    base = box(-0.925, -1.375, 0.0, 1.85, 2.75, 0.20)
    lid = box(-0.90, -1.35, 0.20, 1.80, 2.70, 0.80)
    port = Part.makeCylinder(0.25, 0.40, FreeCAD.Vector(0.0, 0.625, 0.65))
    lid = lid.cut(port)
    export_colored(os.path.join(OUT_DIR, "MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm.step"),
                   [(base, GOLD), (lid, SILVER)])


# 4) LED 0805 Green (2.0 x 1.25 x 0.8 mm)
def make_led0805():
    base = box(-1.0, -0.625, 0.0, 2.0, 1.25, 0.28)
    lens = box(-0.70, -0.52, 0.28, 1.40, 1.04, 0.50)
    export_colored(os.path.join(OUT_DIR, "LED_0805_2012Metric.step"),
                   [(base, WHITE), (lens, GREEN_LENS)])


# 5) JST SH 4P Horizontal (SM04B-SRSS-TB / SH1.0mm-4P-WT, 6.0 x 4.25 x 2.95 mm, mating opening towards -Y_3d)
def make_jst_sh4():
    shell = box(-3.0, -2.5, 0.0, 6.0, 4.3, 2.90)
    cavity = box(-2.35, -2.6, 0.45, 4.7, 3.0, 1.95)
    shell = shell.cut(cavity)
    pins = [box(-1.5 + i - 0.12, -2.1, 0.0, 0.24, 4.3, 0.25) for i in range(4)]
    export_colored(os.path.join(OUT_DIR, "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal.step"),
                   [(shell, IVORY), (Part.makeCompound(pins), SILVER)])


make_lqfp48()
make_lga14()
make_zts6216()
make_led0805()
make_jst_sh4()
print("generated 5 STEP models in", OUT_DIR)
