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


def _inject_step_ap214_colors(txt, solid_colors):
    """Add standard ISO 10303-214 STYLED_ITEM + COLOUR_RGB entries per MANIFOLD_SOLID_BREP."""
    brep_ids = re.findall(r"#(\d+)\s*=\s*MANIFOLD_SOLID_BREP\(", txt)
    ctx_m = re.search(r"#(\d+)\s*=\s*\(\s*GEOMETRIC_REPRESENTATION_CONTEXT\(", txt)
    if not brep_ids or not ctx_m or len(brep_ids) != len(solid_colors):
        return txt
    max_id = max(int(n) for n in re.findall(r"#(\d+)\s*=", txt))
    nid = max_id + 1
    ctx_id = ctx_m.group(1)
    extra = []
    col_cache = {}
    styled_ids = []
    for bid, col in zip(brep_ids, solid_colors):
        if col not in col_cache:
            cid = nid; nid += 1
            extra.append("#%d = COLOUR_RGB('',%.6f,%.6f,%.6f);" % (cid, col[0], col[1], col[2]))
            col_cache[col] = cid
        cid = col_cache[col]
        fac = nid; nid += 1
        fas = nid; nid += 1
        sfa = nid; nid += 1
        ss = nid; nid += 1
        ssu = nid; nid += 1
        psa = nid; nid += 1
        si = nid; nid += 1
        extra.append("#%d = FILL_AREA_STYLE_COLOUR('',#%d);" % (fac, cid))
        extra.append("#%d = FILL_AREA_STYLE('',(#%d));" % (fas, fac))
        extra.append("#%d = SURFACE_STYLE_FILL_AREA(#%d);" % (sfa, fas))
        extra.append("#%d = SURFACE_SIDE_STYLE('',(#%d));" % (ss, sfa))
        extra.append("#%d = SURFACE_STYLE_USAGE(.BOTH.,#%d);" % (ssu, ss))
        extra.append("#%d = PRESENTATION_STYLE_ASSIGNMENT((#%d));" % (psa, ssu))
        extra.append("#%d = STYLED_ITEM('color',(#%d),#%s);" % (si, psa, bid))
        styled_ids.append("#%d" % si)
    mdgpr = nid
    extra.append("#%d = MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(%s),#%s);" % (
        mdgpr, ",".join(styled_ids), ctx_id))
    return txt.replace("ENDSEC;\nEND-ISO-10303-21;", "\n".join(extra) + "\nENDSEC;\nEND-ISO-10303-21;", 1)


def export_colored(path, items):
    """Export list of (shape, (r,g,b)) to a colored AP214 STEP file with deterministic header."""
    doc = FreeCAD.newDocument("m")
    objs = []
    solid_colors = []
    for idx, (sh, col) in enumerate(items):
        o = doc.addObject("Part::Feature", "P%d" % idx)
        o.Shape = sh
        objs.append((o, col))
        solid_colors.extend([col] * len(sh.Solids))
    doc.recompute()
    Part.export([o for o, _ in objs], path)
    FreeCAD.closeDocument(doc.Name)
    txt = open(path, encoding="latin-1").read()
    txt = _inject_step_ap214_colors(txt, solid_colors)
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


# 5) JST SH 4P Horizontal (SH1.0mm-4P-WT C53055320 / SM04B-SRSS-TB, 6.2 x 4.30 x 2.95 mm, mating opening towards -Y_3d)
def make_jst_sh4():
    shell = box(-3.0, -2.66, 0.0, 6.0, 4.30, 2.95)
    # Subtle side ears around mounting anchor pockets (matching SH1.0mm-4P-WT)
    shell = shell.fuse(box(-3.12, -2.50, 0.0, 6.24, 1.05, 2.65))
    # Deep front mating cavity opening toward -Y_3d (front PCB edge at rot=180)
    cavity = box(-2.35, -2.75, 0.45, 4.70, 3.15, 2.05)
    # Top front mating cutout / keying recess (makes opening direction unmistakable from top view)
    top_slot = box(-2.05, -2.75, 2.35, 4.10, 1.55, 0.70)
    shell = shell.cut(cavity).cut(top_slot)
    # 4 signal contacts (horizontal blades inside cavity + rear SMD solder feet on pads 1-4)
    metal = []
    for i in range(4):
        px = -1.5 + i
        blade = box(px - 0.14, -2.10, 0.95, 0.28, 3.74, 0.28)
        riser = box(px - 0.14, 1.56, 0.0, 0.28, 0.28, 1.23)
        foot = box(px - 0.14, 1.56, 0.0, 0.28, 0.80, 0.22)
        metal.append(blade.fuse(riser).fuse(foot))
    # 2 side mounting anchor tabs landing on pads 5 & 6 (y_fp = +1.9874 -> y_3d = -1.9874)
    for sx in (-2.60, 2.60):
        tab_foot = box(sx - 0.25, -2.55, 0.0, 0.50, 1.15, 0.22)
        tab_post = box(sx - 0.20, -2.35, 0.0, 0.40, 0.70, 1.75)
        metal.append(tab_foot.fuse(tab_post))
    export_colored(os.path.join(OUT_DIR, "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal.step"),
                   [(shell, (0.94, 0.93, 0.89)), (Part.makeCompound(metal), SILVER)])


if __name__ == "__main__":
    only = sys.argv[2] if len(sys.argv) > 2 else "all"
    if only == "jst_sh4":
        make_jst_sh4()
        print("generated JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal.step in", OUT_DIR)
    else:
        make_lqfp48()
        make_lga14()
        make_zts6216()
        make_led0805()
        make_jst_sh4()
        print("generated 5 STEP models in", OUT_DIR)
