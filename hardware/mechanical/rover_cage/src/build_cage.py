"""Parametric FreeCAD builder for the 3D-printable 3K carbon-fiber elevated rover cage.

Run with FreeCAD headless CLI:
    OUT=/path/to/rover_cage WORK=/tmp/cf_cage_work freecadcmd build_cage.py

Writes (in print orientation, ZMin = 0, ready for zero-support PETG slicing):
    OUT/cage_corner_foot.stl|.step
    OUT/cage_corner_top.stl|.step
    OUT/cage_top_deck.stl|.step
    OUT/cage_bottom_deck.stl|.step
    OUT/cage_tube_clevis.stl|.step
    OUT/cage_diag_brace_clip.stl|.step
    OUT/assembly/cf_rover_cage_assembly.step
and writes assembly-frame STLs, fastener stand-ins, and manifest JSON to WORK/ for verification
and Blender Cycles studio renders.
"""
import json
import math
import os
import re
import sys
import time

import FreeCAD
import MeshPart
import Part
from FreeCAD import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

OUT = os.environ.get("OUT", os.path.dirname(HERE))
WORK = os.environ.get("WORK", os.path.join("/tmp", "cf_cage_work"))
T0 = time.time()


def log(*a):
    print("[%5.1fs]" % (time.time() - T0), *a, flush=True)


def V(x, y, z):
    return Vector(float(x), float(y), float(z))


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def cyl(x, y, z0, z1, d):
    return Part.makeCylinder(d / 2.0, z1 - z0, V(x, y, z0))


def cone(x, y, z0, z1, d0, d1):
    return Part.makeCone(d0 / 2.0, d1 / 2.0, z1 - z0, V(x, y, z0))


def prism_xy(pts, z0, z1):
    w = Part.makePolygon([V(x, y, z0) for x, y in pts] + [V(pts[0][0], pts[0][1], z0)])
    return Part.Face(w).extrude(V(0, 0, z1 - z0))


def prism_xz(pts, y0, y1):
    w = Part.makePolygon([V(x, y0, z) for x, z in pts] + [V(pts[0][0], y0, pts[0][1])])
    return Part.Face(w).extrude(V(0, y1 - y0, 0))


def prism_yz(pts, x0, x1):
    w = Part.makePolygon([V(x0, y, z) for y, z in pts] + [V(x0, pts[0][0], pts[0][1])])
    return Part.Face(w).extrude(V(x1 - x0, 0, 0))


def rounded_rect_xy(x0, x1, y0, y1, r, z0, z1):
    """Exact rounded-rectangle prism in XY extruded from z0 to z1."""
    r = min(r, (x1 - x0) / 2.0 - 1e-3, (y1 - y0) / 2.0 - 1e-3)
    c_bl = V(x0 + r, y0 + r, z0)
    c_br = V(x1 - r, y0 + r, z0)
    c_tr = V(x1 - r, y1 - r, z0)
    c_tl = V(x0 + r, y1 - r, z0)
    edges = [
        Part.makeLine(V(x0 + r, y0, z0), V(x1 - r, y0, z0)),
        Part.makeCircle(r, c_br, V(0, 0, 1), 270, 360),
        Part.makeLine(V(x1, y0 + r, z0), V(x1, y1 - r, z0)),
        Part.makeCircle(r, c_tr, V(0, 0, 1), 0, 90),
        Part.makeLine(V(x1 - r, y1, z0), V(x0 + r, y1, z0)),
        Part.makeCircle(r, c_tl, V(0, 0, 1), 90, 180),
        Part.makeLine(V(x0, y1 - r, z0), V(x0, y0 + r, z0)),
        Part.makeCircle(r, c_bl, V(0, 0, 1), 180, 270),
    ]
    w = Part.Wire(edges)
    return Part.Face(w).extrude(V(0, 0, z1 - z0))


def teardrop_bore_y(cx, cz, y0, y1, d, apex_sign=+1):
    """Horizontal circular bore along Y with a 45-deg teardrop roof (0 supports)."""
    r = d / 2.0
    c = Part.makeCylinder(r, y1 - y0, V(cx, y0, cz), V(0, 1, 0))
    s = r / math.sqrt(2.0)
    apex = r * math.sqrt(2.0)
    tri = prism_xz([
        (cx - s, cz + apex_sign * s),
        (cx + s, cz + apex_sign * s),
        (cx, cz + apex_sign * apex),
    ], y0, y1)
    core = prism_xz([
        (cx - s, cz),
        (cx + s, cz),
        (cx + s, cz + apex_sign * s),
        (cx - s, cz + apex_sign * s),
    ], y0, y1)
    return c.fuse([tri, core]).removeSplitter()


def teardrop_bore_x(cy, cz, x0, x1, d, apex_sign=+1):
    """Horizontal circular bore along X with a 45-deg teardrop roof (0 supports)."""
    r = d / 2.0
    c = Part.makeCylinder(r, x1 - x0, V(x0, cy, cz), V(1, 0, 0))
    s = r / math.sqrt(2.0)
    apex = r * math.sqrt(2.0)
    tri = prism_yz([
        (cy - s, cz + apex_sign * s),
        (cy + s, cz + apex_sign * s),
        (cy, cz + apex_sign * apex),
    ], x0, x1)
    core = prism_yz([
        (cy - s, cz),
        (cy + s, cz),
        (cy + s, cz + apex_sign * s),
        (cy - s, cz + apex_sign * s),
    ], x0, x1)
    return c.fuse([tri, core]).removeSplitter()


def hex_pocket_y(cx, cz, y0, y1, af):
    """Flat-top regular hexagon prism along Y (3.3 mm bridge top, 60-deg sides -> 0 supports)."""
    r = af / math.sqrt(3.0)
    pts = [(cx + r * math.cos(math.radians(a)), cz + r * math.sin(math.radians(a)))
           for a in (0, 60, 120, 180, 240, 300)]
    return prism_xz(pts, y0, y1)


def hex_pocket_z(cx, cy, z0, z1, af):
    """Vertical regular hexagon prism along Z for top-opening captive DIN 934 M3 hex nut traps."""
    r = af / math.sqrt(3.0)
    pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
           for a in (0, 60, 120, 180, 240, 300)]
    return prism_xy(pts, z0, z1)


def capsule_xy(x0, y0, x1, y1, w, z0, z1):
    """Stadium/slot prism in XY with width w from (x0,y0) to (x1,y1)."""
    r = w / 2.0
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return cyl(x0, y0, z0, z1, w)
    nx, ny = -dy / L * r, dx / L * r
    b = prism_xy([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                  (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], z0, z1)
    return b.fuse([cyl(x0, y0, z0, z1, w), cyl(x1, y1, z0, z1, w)]).removeSplitter()


def arc_slot_xy(cx, cy, radius, ang0_deg, ang1_deg, width, z0, z1):
    """Curved stadium slot centered at (cx, cy) along radius from ang0_deg to ang1_deg."""
    r_in = radius - width / 2.0
    r_out = radius + width / 2.0
    a0 = math.radians(ang0_deg)
    a1 = math.radians(ang1_deg)
    p0_in = V(cx + r_in * math.cos(a0), cy + r_in * math.sin(a0), z0)
    p1_in = V(cx + r_in * math.cos(a1), cy + r_in * math.sin(a1), z0)
    p0_out = V(cx + r_out * math.cos(a0), cy + r_out * math.sin(a0), z0)
    p1_out = V(cx + r_out * math.cos(a1), cy + r_out * math.sin(a1), z0)
    am = (a0 + a1) / 2.0
    pm_out = V(cx + r_out * math.cos(am), cy + r_out * math.sin(am), z0)
    pm_in = V(cx + r_in * math.cos(am), cy + r_in * math.sin(am), z0)

    c0 = V(cx + radius * math.cos(a0), cy + radius * math.sin(a0), z0)
    c1 = V(cx + radius * math.cos(a1), cy + radius * math.sin(a1), z0)
    # Semicircle midpoints extending outward along tangent at ends
    t0 = V(math.sin(a0), -math.cos(a0), 0)  # tangent toward decreasing angle
    t1 = V(-math.sin(a1), math.cos(a1), 0)  # tangent toward increasing angle
    e0_mid = c0 + t0 * (width / 2.0)
    e1_mid = c1 + t1 * (width / 2.0)

    edges = [
        Part.Arc(p0_out, pm_out, p1_out).toShape(),
        Part.Arc(p1_out, e1_mid, p1_in).toShape(),
        Part.Arc(p1_in, pm_in, p0_in).toShape(),
        Part.Arc(p0_in, e0_mid, p0_out).toShape(),
    ]
    w = Part.Wire(edges)
    return Part.Face(w).extrude(V(0, 0, z1 - z0))


def write_stl(shape, path, lin=0.025, ang=0.12, header=None):
    m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=lin, AngularDeflection=ang)
    m.write(path)
    if header:
        with open(path, "r+b") as fh:
            if fh.read(5) != b"solid":
                fh.seek(0)
                fh.write(header.encode("ascii")[:80].ljust(80, b" "))
    return m


def write_step(shape, path, name, description):
    """Reproducible STEP export with fixed design date and clean product name."""
    shape.exportStep(path)
    with open(path, encoding="latin-1") as fh:
        txt = fh.read()
    esc = lambda t: t.replace("'", "''")  # noqa: E731
    head, sep, rest = txt.partition("ENDSEC;")
    head = re.sub(r"FILE_DESCRIPTION\(\(.*?\),'2;1'\);",
                  lambda _: "FILE_DESCRIPTION(('%s'),'2;1');" % esc(description), head, flags=re.S)
    head = re.sub(r"FILE_NAME\(.*?\);",
                  lambda _: "FILE_NAME('%s','%sT00:00:00',('picker project'),"
                            "('https://github.com/Athanaze/picker'),'Open CASCADE STEP processor','FreeCAD','');"
                            % (esc(name), P.DESIGN_DATE), head, flags=re.S)
    rest = re.sub(r"PRODUCT\('Open CASCADE STEP translator [^']*',\s*'Open CASCADE STEP translator [^']*'",
                  lambda _: "PRODUCT('%s','%s'" % (esc(name), esc(name)), rest)
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(head + sep + rest)


def normalize_bed(shape):
    """Translate shape so ZMin = 0.0 (resting cleanly on build plate)."""
    s = shape.copy()
    bb = s.optimalBoundingBox()
    s.translate(V(0, 0, -bb.ZMin))
    return s


# ------------------------------------------------------------------------------------------
# Shared split pinch-clamp body builder (identical hoop-strength geometry to camera_mast!)
def make_split_collar_solid(z0, z1, sleeve_r, ear_outer_x, ear_half_y, ear_dir=+1):
    """Outer unbored solid of cylindrical sleeve + pinch ears with smooth vertical root fillets."""
    sleeve = cyl(0, 0, z0, z1, 2.0 * sleeve_r)
    if ear_dir > 0:
        ear_raw = rounded_rect_xy(0.0, ear_outer_x, -ear_half_y, ear_half_y, P.EAR_FILLET_R, z0, z1)
    else:
        ear_raw = rounded_rect_xy(-ear_outer_x, 0.0, -ear_half_y, ear_half_y, P.EAR_FILLET_R, z0, z1)
    body = sleeve.fuse(ear_raw).removeSplitter()
    x_join = ear_dir * math.sqrt(max(1.0, sleeve_r * sleeve_r - ear_half_y * ear_half_y))
    root_edges = []
    for e in body.Edges:
        if len(e.Vertexes) == 2:
            p0, p1 = e.Vertexes[0].Point, e.Vertexes[1].Point
            if abs(p0.x - p1.x) < 1e-3 and abs(p0.y - p1.y) < 1e-3 and abs(abs(p0.z - p1.z) - (z1 - z0)) < 1e-2:
                if abs(p0.x - x_join) < 0.8 and abs(abs(p0.y) - ear_half_y) < 0.8:
                    root_edges.append(e)
    if root_edges:
        try:
            body = body.makeFillet(2.0, root_edges)
        except Exception as exc:
            log("  (fillet fallback:", exc, ")")
    return body


def cut_clamp_features(body, z0, z1, bore_d, ear_outer_x, ear_half_y, ear_bolt_x,
                       bolt_zs, ear_dir=+1, split_z0=None, nut_side=-1,
                       bore_z0=None, bore_z1=None, chamfer_bottom=True, chamfer_top=True):
    """Cut central bore, lead-in chamfers, vertical split slot, and M3 bolt/hex-nut features."""
    bz0 = z0 if bore_z0 is None else bore_z0
    bz1 = z1 if bore_z1 is None else bore_z1
    sz0 = z0 if split_z0 is None else split_z0

    cuts = [cyl(0, 0, bz0 - 0.5, bz1 + 0.5, bore_d)]
    c = P.RIM_CHAMFER
    if chamfer_bottom:
        cuts.append(cone(0, 0, bz0 - 0.01, bz0 + c, bore_d + 2.0 * c, bore_d))
    if chamfer_top:
        cuts.append(cone(0, 0, bz1 - c, bz1 + 0.01, bore_d, bore_d + 2.0 * c))

    if ear_dir > 0:
        cuts.append(box(0.0, ear_outer_x + 2.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, sz0, z1 + 1.0))
    else:
        cuts.append(box(-ear_outer_x - 2.0, 0.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, sz0, z1 + 1.0))

    bx = ear_dir * ear_bolt_x
    for bz in bolt_zs:
        cuts.append(teardrop_bore_y(bx, bz, -ear_half_y - 1.0, ear_half_y + 1.0, P.M3_CLEAR_D, apex_sign=+1))
        if nut_side < 0:
            cuts.append(hex_pocket_y(bx, bz, -ear_half_y - 1.0, -ear_half_y + P.M3_NUT_DEPTH, P.M3_NUT_AF))
        else:
            cuts.append(hex_pocket_y(bx, bz, ear_half_y - P.M3_NUT_DEPTH, ear_half_y + 1.0, P.M3_NUT_AF))

    return body.cut(cuts).removeSplitter()


# ------------------------------------------------------------------------------------------
# Part 1 & 2: Symmetric Corner Pillar Nodes (cage_corner_foot & cage_corner_top)
# Built with +45 deg mirror symmetry so ONE STL fits all 4 corners (0/90/180/270 deg),
# and flipping cage_corner_top 180 deg around the (1,1,0) axis maps every feature onto itself!
def build_corner_node(is_top=False):
    C = P.CORNER
    fw = C["flange_w"]
    ft = C["flange_t"]
    H = C["top_h"] if is_top else C["foot_h"]
    bolt_zs = C["top_bolt_zs"] if is_top else C["foot_bolt_zs"]
    sr = P.CORNER_SLEEVE_R                         # 10.70 mm (OD 21.40 mm)
    ear_bolt_x = sr + P.EAR_BOLT_OFFSET            # 14.90 mm
    ear_outer_x = ear_bolt_x + 5.0                 # 19.90 mm

    # 1. Square mounting flange (44 x 44 x 6.0 mm)
    flange = rounded_rect_xy(-fw / 2.0, fw / 2.0, -fw / 2.0, fw / 2.0, C["flange_r"], 0.0, ft)

    # 2. Vertical split collar (built along +X first, then rotated +45 deg around Z!)
    collar = make_split_collar_solid(0.0, H, sr, ear_outer_x, P.EAR_HALF_Y, ear_dir=+1)
    collar.rotate(V(0, 0, 0), V(0, 0, 1), 45.0)

    # 3. Diagonal back-side structural buttress at -135 deg (clears (-16, -16) M3 SHCS head!)
    bt = C["buttress_t"]
    r_out = C["buttress_r"]
    z_top = min(C["buttress_top_z"], H - 4.0)
    buttress = prism_xz([
        (sr - 2.5, ft - 1.0),
        (r_out, ft - 1.0),
        (r_out, ft + 2.5),
        (sr - 0.3, z_top),
        (sr - 2.5, z_top),
    ], -bt / 2.0, bt / 2.0)
    buttress.rotate(V(0, 0, 0), V(0, 0, 1), -135.0)

    # 4. Two orthogonal M3 clevis lugs at -X and -Y (flat down to Z=0 -> 0.0 mm2 overhangs!)
    lt = C["lug_thick"]
    lp = C["lug_pin_offset"]       # 18.0 mm
    lz = C["lug_pin_z"]            # 14.0 mm
    lr = C["lug_cap_r"]            # 5.5 mm

    # -X lug: vertical stem Z=0..lz extending to X=-(lp+lr), topped by clean R=lr semi-cylinder along Y
    # (no upper web above R=lr so cage_tube_clevis swings cleanly 0..80 deg with >= 1.0 mm radial clearance!)
    lug_x_stem = box(-(lp + lr), -sr + 2.5, -lt / 2.0, lt / 2.0, 0.0, lz)
    lug_x_cap = Part.makeCylinder(lr, lt, V(-lp, -lt / 2.0, lz), V(0, 1, 0))
    lug_x_root = box(-lp, -sr + 2.5, -lt / 2.0, lt / 2.0, lz - 1.0, lz + lr)
    lug_x = lug_x_stem.fuse([lug_x_cap, lug_x_root]).removeSplitter()

    # -Y lug: exact 90-deg copy of -X lug rotated +90 deg around Z -> points along -Y!
    lug_y = lug_x.copy()
    lug_y.rotate(V(0, 0, 0), V(0, 0, 1), 90.0)

    body = flange.fuse([collar, buttress, lug_x, lug_y]).removeSplitter()

    # 5. Cut rotated split-clamp bore, split slot, and 2x M3 pinch bolt/hex-nut features
    #    (build all clamp cuts in +X frame, then rotate +45 deg to match collar!)
    clamp_cuts = [
        cyl(0, 0, ft, H + 0.5, P.CLAMP_BORE_D),
        cone(0, 0, H - P.RIM_CHAMFER, H + 0.01, P.CLAMP_BORE_D, P.CLAMP_BORE_D + 2.0 * P.RIM_CHAMFER),
        box(0.0, ear_outer_x + 2.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, C["split_start_z"], H + 1.0),
    ]
    for bz in bolt_zs:
        clamp_cuts.append(teardrop_bore_y(ear_bolt_x, bz, -P.EAR_HALF_Y - 1.0, P.EAR_HALF_Y + 1.0,
                                          P.M3_CLEAR_D, apex_sign=+1))
        clamp_cuts.append(hex_pocket_y(ear_bolt_x, bz, -P.EAR_HALF_Y - 1.0, -P.EAR_HALF_Y + P.M3_NUT_DEPTH,
                                       P.M3_NUT_AF))
    for cc in clamp_cuts:
        cc.rotate(V(0, 0, 0), V(0, 0, 1), 45.0)

    # 6. Cut center drain/vent hole, 3x flange M3 holes (+ upward-facing captive hex traps on corner_top!),
    #    and 2x horizontal teardrop M3 clevis pin holes!
    cuts = clamp_cuts + [
        cyl(0, 0, -0.5, ft + 0.5, C["drain_d"]),
        teardrop_bore_y(-lp, lz, -lt / 2.0 - 1.0, lt / 2.0 + 1.0, P.M3_CLEAR_D, apex_sign=+1),
        teardrop_bore_x(-lp, lz, -lt / 2.0 - 1.0, lt / 2.0 + 1.0, P.M3_CLEAR_D, apex_sign=+1),
    ]
    for hx, hy in C["mount_holes"]:
        cuts.append(cyl(hx, hy, -0.5, ft + 1.0, P.M3_CLEAR_D))
        if is_top:
            # Printed inverted (Z=0 = deck mating face): captive hex pockets open UPWARD at Z=3.2..6.0 (0 overhang!)
            cuts.append(hex_pocket_z(hx, hy, ft - P.M3_NUT_DEPTH, ft + 1.0, P.M3_NUT_AF))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 3: Structural Top SO-101 Deck Platform (cage_top_deck)
# Printed INVERTED: Z_print = 0 is the silky-smooth top SO-101 mounting face!
# Ribs (Z=6..16) and rear mast pinch collar (Z=6..38) grow UPWARD -> 0.0 mm2 overhangs!
# Assembly transform: rotate 180 deg around X (Y -> -Y, Z -> -Z), then translate Z by +Z_TOP_DECK_TOP (274 mm).
# Because the deck is 100% mirror-symmetric in Y, flipping around X preserves every XY coordinate!
def build_top_deck():
    TD = P.TOP_DECK
    L = TD["length"]
    W = TD["width"]
    pt = TD["plate_t"]           # 6.0 mm
    rh = TD["rib_h"]             # 10.0 mm
    rt = TD["rib_t"]             # 4.0 mm
    rz1 = pt + rh                # 16.0 mm

    # 1. Main 6 mm solid top platform (Z = 0..6 mm)
    plate = rounded_rect_xy(-L / 2.0, L / 2.0, -W / 2.0, W / 2.0, TD["corner_r"], 0.0, pt)

    # 2. Under-deck structural torsion ribs (Z = 5..16 mm) — 100% clear of all 4 corner pads,
    #    all 4 SO-101 M4 arc-slots, cable pass-through slot, and outer C-clamp ledges!
    ribs = [
        # Longitudinal inner spines along Y = +/-20 mm (X = -56..+102 mm)
        box(-56.0, 102.0, 20.0 - rt / 2.0, 20.0 + rt / 2.0, pt - 1.0, rz1),
        box(-56.0, 102.0, -20.0 - rt / 2.0, -20.0 + rt / 2.0, pt - 1.0, rz1),
        # Longitudinal pillar-line beams along Y = +/-58 mm between corner towers (X = -58..+58 mm)
        box(-58.0, 58.0, 58.0 - rt / 2.0, 58.0 + rt / 2.0, pt - 1.0, rz1),
        box(-58.0, 58.0, -58.0 - rt / 2.0, -58.0 + rt / 2.0, pt - 1.0, rz1),
        # Transverse front tie between front corner towers (X = +87 mm, Y = -30..+30 mm)
        box(87.0 - rt / 2.0, 87.0 + rt / 2.0, -30.0, 30.0, pt - 1.0, rz1),
        # Transverse center spine directly under SO-101 turret (X = +30 mm, Y = -84..+84 mm)
        box(30.0 - rt / 2.0, 30.0 + rt / 2.0, -84.0, 84.0, pt - 1.0, rz1),
        # Transverse rear spine between cable slot & mast collar (X = -32 mm, Y = -84..+84 mm)
        box(-32.0 - rt / 2.0, -32.0 + rt / 2.0, -84.0, 84.0, pt - 1.0, rz1),
        # Mast collar tie ribs (connect collar at X=-68, Y=0 to transverse & side spines!)
        box(-58.0, -32.0, -rt / 2.0, rt / 2.0, pt - 1.0, rz1),
        box(-68.0 - rt / 2.0, -68.0 + rt / 2.0, -30.0, 30.0, pt - 1.0, rz1),
    ]

    # 3. Integrated rear Ø14.20 mm pass-through camera mast split pinch collar at (MAST_X, 0)
    mh = TD["mast_collar_h"]     # 38.0 mm
    mr = P.MAST_COLLAR_R         # 10.50 mm
    m_bolt_x = mr + P.EAR_BOLT_OFFSET   # 14.70 mm
    m_outer_x = m_bolt_x + 5.0          # 19.70 mm

    m_collar = make_split_collar_solid(0.0, mh, mr, m_outer_x, P.EAR_HALF_Y, ear_dir=-1)
    # Add 3 smooth triangular buttress gussets on the solid +X / +Y / -Y sides of mast collar (0 overhangs!)
    m_gussets = []
    for ang, r_g in ((0.0, 24.0), (90.0, 24.0), (-90.0, 24.0)):
        g = prism_xz([
            (mr - 2.0, pt - 1.0),
            (r_g, pt - 1.0),
            (r_g, pt + 4.0),
            (mr - 0.3, mh - 5.0),
            (mr - 2.0, mh - 5.0),
        ], -2.0, 2.0)
        g.rotate(V(0, 0, 0), V(0, 0, 1), ang)
        m_gussets.append(g)
    m_collar = m_collar.fuse(m_gussets).removeSplitter()
    m_collar.translate(V(P.MAST_X, P.MAST_Y, 0.0))

    body = plate.fuse(ribs + [m_collar]).removeSplitter()

    # 4. Cut rear mast collar features (bore through full Z=0..38, split Z=8..38, 2x M3 + hex nuts!)
    m_cuts = [
        cyl(0, 0, -0.5, mh + 0.5, P.CLAMP_BORE_D),
        cone(0, 0, -0.01, P.RIM_CHAMFER, P.CLAMP_BORE_D + 2.0 * P.RIM_CHAMFER, P.CLAMP_BORE_D),
        cone(0, 0, mh - P.RIM_CHAMFER, mh + 0.01, P.CLAMP_BORE_D, P.CLAMP_BORE_D + 2.0 * P.RIM_CHAMFER),
        box(-m_outer_x - 2.0, 0.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, TD["mast_split_z"], mh + 1.0),
    ]
    for bz in TD["mast_bolt_zs"]:
        m_cuts.append(teardrop_bore_y(-m_bolt_x, bz, -P.EAR_HALF_Y - 1.0, P.EAR_HALF_Y + 1.0,
                                      P.M3_CLEAR_D, apex_sign=+1))
        m_cuts.append(hex_pocket_y(-m_bolt_x, bz, -P.EAR_HALF_Y - 1.0, -P.EAR_HALF_Y + P.M3_NUT_DEPTH,
                                   P.M3_NUT_AF))
    for mc in m_cuts:
        mc.translate(V(P.MAST_X, P.MAST_Y, 0.0))

    cuts = list(m_cuts)

    # 5. Cut exact 4-orientation (0, +/-90, 180 deg) SO-101 M4 mounting arc-slots!
    for base_ang in (0.0, 90.0, 180.0, 270.0):
        cuts.append(arc_slot_xy(
            P.SO101_CENTER_X, P.SO101_CENTER_Y,
            P.SO101_SLOT_R,
            base_ang + P.SO101_SLOT_ANG0,
            base_ang + P.SO101_SLOT_ANG1,
            P.SO101_SLOT_W, -0.5, rz1 + 1.0,
        ))

    # 6. Cut SO-101 rear cable pass-through slot
    cs_x = TD["cable_slot_x"]
    cs_w = TD["cable_slot_w"]
    cs_l = TD["cable_slot_l"]
    cuts.append(rounded_rect_xy(cs_x - cs_l / 2.0, cs_x + cs_l / 2.0,
                                -cs_w / 2.0, cs_w / 2.0, 3.0, -0.5, rz1 + 1.0))

    # 7. Cut 12x M3 corner-tower bolt holes (exact match to rotated cage_corner_top!)
    for _, cx, cy, rot_deg in P.CORNER_PLACEMENTS:
        rad = math.radians(rot_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        for lx, ly in P.CORNER["mount_holes"]:
            gx = cx + lx * ca - ly * sa
            gy = cy + lx * sa + ly * ca
            cuts.append(cyl(gx, gy, -0.5, pt + 2.0, P.M3_CLEAR_D))

    # 8. Cut accessory / harvest-bin M3 grid + perimeter zip-tie slots
    for ax, ay in TD["acc_holes"]:
        cuts.append(cyl(ax, ay, -0.5, rz1 + 1.0, P.M3_CLEAR_D))
    for tx, ty, sl, sw in TD["tie_slots"]:
        cuts.append(rounded_rect_xy(tx - sl / 2.0, tx + sl / 2.0, ty - sw / 2.0, ty + sw / 2.0,
                                    0.8, -0.5, rz1 + 1.0))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 4: Universal Absima Hot Shot Lower Adapter Baseplate (cage_bottom_deck)
def build_bottom_deck():
    BD = P.BOTTOM_DECK
    L = BD["length"]
    W = BD["width"]
    pt = BD["plate_t"]           # 6.0 mm

    plate = rounded_rect_xy(-L / 2.0, L / 2.0, -W / 2.0, W / 2.0, BD["corner_r"], 0.0, pt)

    cuts = []

    # 1. 12x M3 corner-foot bolt holes (exact match to rotated cage_corner_foot!)
    for _, cx, cy, rot_deg in P.CORNER_PLACEMENTS:
        rad = math.radians(rot_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        for lx, ly in P.CORNER["mount_holes"]:
            gx = cx + lx * ca - ly * sa
            gy = cy + lx * sa + ly * ca
            cuts.append(cyl(gx, gy, -0.5, pt + 1.0, P.M3_CLEAR_D))

    # 2. Coaxial rear cf_mast_base mount (exact 44x44 mm M4 square + Y-centerline + drain hole!)
    for hx, hy in P.CF_MAST_BASE_HOLES:
        cuts.append(cyl(P.MAST_X + hx, P.MAST_Y + hy, -0.5, pt + 1.0, P.M4_CLEAR_D))
    cuts.append(cyl(P.MAST_X, P.MAST_Y, -0.5, pt + 1.0, 8.0))

    # 3. Universal Absima Hot Shot chassis M3/M4 mounting slots
    for x0, y0, x1, y1, sw in BD["chassis_slots"]:
        cuts.append(capsule_xy(x0, y0, x1, y1, sw, -0.5, pt + 1.0))

    # 4. Central Velcro battery / ballast strap slots
    for sx, sy, sl, sw in BD["strap_slots"]:
        cuts.append(rounded_rect_xy(sx - sl / 2.0, sx + sl / 2.0, sy - sw / 2.0, sy + sw / 2.0,
                                    1.2, -0.5, pt + 1.0))

    # 5. Front & rear AI-Thinker ESP32-CAM (OV2640) corridor-camera M3 holes & zip-tie slots
    for ex, ey in BD["esp32_cam_holes"]:
        cuts.append(cyl(ex, ey, -0.5, pt + 1.0, P.M3_CLEAR_D))
    for tx, ty, sl, sw in BD["esp32_cam_tie_slots"]:
        cuts.append(rounded_rect_xy(tx - sl / 2.0, tx + sl / 2.0, ty - sw / 2.0, ty + sw / 2.0,
                                    0.8, -0.5, pt + 1.0))

    # 6. Clean side-bay weight-relief & cable-routing windows (saves ~22 g PETG, 100% clear of all holes/slots)
    for wy in (-63.0, +63.0):
        cuts.append(rounded_rect_xy(-46.0, 46.0, wy - 8.0, wy + 8.0, 5.0, -0.5, pt + 1.0))

    body = plate.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 5: Axial Carbon-Fiber Strut Rod-End Clevis Clamp (cage_tube_clevis)
# Prints vertically (Z=0 = fork tip): 0.0 mm2 overhangs > 45 deg, 100% hoop strength!
def build_tube_clevis():
    TC = P.TUBE_CLEVIS
    H = P.TUBE_CLEVIS_TOTAL_H    # 44.0 mm
    fg = TC["fork_gap"]          # 6.0 mm
    fet = TC["fork_ear_t"]       # 5.0 mm
    fy_out = fg / 2.0 + fet      # 8.0 mm
    fx = TC["fork_half_x"]       # 5.5 mm
    pz = TC["pin_z"]             # 5.5 mm
    ch = TC["tip_chamfer"]       # 2.0 mm
    gz0 = TC["gable_start_z"]    # 11.0 mm
    sz = TC["seat_z"]            # 16.0 mm

    sr = P.SLEEVE_R              # 10.30 mm
    ear_bolt_x = sr + P.EAR_BOLT_OFFSET  # 14.50 mm
    ear_outer_x = ear_bolt_x + 5.0       # 19.50 mm

    # 1. Clevis base block with 45-deg bottom corner bevels (clears flange cleanly & 0 overhangs!)
    fork_xz = [
        (-fx + ch, 0.0),
        (fx - ch, 0.0),
        (fx, ch),
        (fx, sz),
        (-fx, sz),
        (-fx, ch),
    ]
    fork_block = prism_xz(fork_xz, -fy_out, fy_out)

    # 2. Tapered transition frustum from fork to cylindrical sleeve (angle = 48.9 deg -> 0 overhangs!)
    trans = cone(0, 0, gz0 - 0.5, sz, 2.0 * fx, 2.0 * sr)

    # 3. Upper cylindrical sleeve + +X split pinch ears (Z = sz..H), with 48-deg self-supporting ramp
    #    from fork +X edge (fx, gz0-0.5) up to ear outer tip (ear_outer_x, z_ramp_top)!
    collar = make_split_collar_solid(sz, H, sr, ear_outer_x, P.EAR_HALF_Y, ear_dir=+1)
    # Trim lower corner of pinch ear cleanly at 48 deg from horizontal so ear underside never overhangs!
    ramp_tan = math.tan(math.radians(TC["ear_ramp_deg"]))
    z_ramp_start = gz0 - 0.5                     # 10.5 mm at X = fx (5.5 mm)
    z_ramp_end = z_ramp_start + (ear_outer_x - fx) * ramp_tan  # ~26.05 mm at X = 19.5 mm
    # Build ear ramp support wedge below sz..z_ramp_end and cut everything outside the ramp on +X!
    ear_support_xz = [
        (fx - 1.0, z_ramp_start),
        (fx, z_ramp_start),
        (ear_outer_x + 0.5, z_ramp_end),
        (ear_outer_x + 0.5, H),
        (fx - 1.0, H),
    ]
    # Intersect the +X pinch ear extension with the 48-deg ramp envelope (keep sleeve cylinder untouched!)
    ear_keep = prism_xz(ear_support_xz, -P.EAR_HALF_Y - 1.0, P.EAR_HALF_Y + 1.0)
    sleeve_only = cyl(0, 0, sz, H, 2.0 * sr)
    collar_ramped = collar.common(ear_keep.fuse(sleeve_only).removeSplitter()).removeSplitter()
    # Also fuse the sloped ramp wedge under the ear between z_ramp_start and sz (from X=fx to sr)
    ramp_wedge = prism_xz([
        (fx - 1.0, z_ramp_start),
        (fx, z_ramp_start),
        (ear_outer_x, z_ramp_end),
        (fx - 1.0, z_ramp_end),
    ], -P.EAR_HALF_Y, P.EAR_HALF_Y).common(
        rounded_rect_xy(-sr, ear_outer_x, -P.EAR_HALF_Y, P.EAR_HALF_Y, P.EAR_FILLET_R, 0.0, H)
    )

    body = fork_block.fuse([trans, collar_ramped, ramp_wedge]).removeSplitter()

    # 4. Cut clevis fork slot with pure 45-deg V-gable roof (Z=gz0..gz0+fg/2 = 11..14 mm -> 0 overhangs!),
    #    M3 pin teardrop bore + captive hex nut trap on -Y ear, AND upper split pinch socket + M3 clamp!
    gable_apex = gz0 + fg / 2.0  # 14.0 mm (2.0 mm below tube seat Z=16.0!)
    fork_slot_yz = [
        (-fg / 2.0, -0.5),
        (fg / 2.0, -0.5),
        (fg / 2.0, gz0),
        (0.0, gable_apex),
        (-fg / 2.0, gz0),
    ]
    cuts = [
        prism_yz(fork_slot_yz, -sr - 2.0, sr + 2.0),
        teardrop_bore_y(0.0, pz, -fy_out - 1.0, fy_out + 1.0, P.M3_CLEAR_D, apex_sign=+1),
        hex_pocket_y(0.0, pz, -fy_out - 1.0, -fy_out + 2.5, P.M3_NUT_AF),
    ]
    body = body.cut(cuts).removeSplitter()

    body = cut_clamp_features(
        body, sz, H, P.CLAMP_BORE_D, ear_outer_x, P.EAR_HALF_Y, ear_bolt_x,
        (TC["bolt_z"],), ear_dir=+1, split_z0=TC["split_start_z"], nut_side=-1,
        bore_z0=sz, bore_z1=H, chamfer_bottom=False, chamfer_top=True,
    )
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 6: Universal Mid-Pillar Diagonal Brace / Rail Clip (cage_diag_brace_clip)
def build_diag_brace_clip():
    DC = P.DIAG_CLIP
    H = DC["height"]             # 22.0 mm
    sr = P.SLEEVE_R              # 10.30 mm
    ear_bolt_x = sr + P.EAR_BOLT_OFFSET  # 14.50 mm
    ear_outer_x = ear_bolt_x + 5.0       # 19.50 mm
    lt = DC["lug_thick"]         # 5.4 mm
    lx = DC["lug_pin_x"]         # -17.0 mm
    lr = DC["lug_cap_r"]         # 5.5 mm
    lz = H / 2.0                 # 11.0 mm

    collar = make_split_collar_solid(0.0, H, sr, ear_outer_x, P.EAR_HALF_Y, ear_dir=+1)
    # Chamfered octagonal clevis lug on -X side (45-deg top & bottom chamfers -> 0 overhangs + full swing!)
    lug_xz = [
        (-sr + 2.0, 0.0),
        (lx, 0.0),
        (lx - lr, lr),
        (lx - lr, H - lr),
        (lx, H),
        (-sr + 2.0, H),
    ]
    lug = prism_xz(lug_xz, -lt / 2.0, lt / 2.0)

    body = collar.fuse(lug).removeSplitter()
    body = cut_clamp_features(
        body, 0.0, H, P.CLAMP_BORE_D, ear_outer_x, P.EAR_HALF_Y, ear_bolt_x,
        (DC["bolt_z"],), ear_dir=+1, split_z0=0.0, nut_side=-1,
        bore_z0=0.0, bore_z1=H, chamfer_bottom=True, chamfer_top=True,
    )
    # Horizontal M3 teardrop bore in clevis lug
    body = body.cut(teardrop_bore_y(lx, lz, -lt / 2.0 - 1.0, lt / 2.0 + 1.0, P.M3_CLEAR_D, apex_sign=+1)).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Assembly placement & reference hardware helpers
def build_m3_screw(length=16.0):
    head = Part.makeCylinder(2.75, 3.0, V(0, 0, 0), V(0, 1, 0))
    shank = Part.makeCylinder(1.5, length, V(0, -length, 0), V(0, 1, 0))
    return head.fuse(shank).removeSplitter()


def build_m3_nut():
    return hex_pocket_y(0.0, 0.0, 0.0, 2.4, 5.5).cut(
        Part.makeCylinder(1.5, 4.0, V(0, -1.0, 0), V(0, 1, 0))
    ).removeSplitter()


def build_cf_tube(length):
    return cyl(0, 0, 0.0, length, P.TUBE_OD).cut(cyl(0, 0, -0.5, length + 0.5, P.TUBE_ID)).removeSplitter()


def place_corner_top(shape, cx, cy, rot_deg):
    """Flip inverted corner_top upright (180 deg around +45 deg axis (1,1,0) preserves ALL features!),
    rotate to corner orientation, and seat top face at Z = Z_TOP_NODE_TOP (268.0 mm)."""
    s = shape.copy()
    s.rotate(V(0, 0, 0), V(1, 1, 0), 180.0)
    s.rotate(V(0, 0, 0), V(0, 0, 1), rot_deg)
    s.translate(V(cx, cy, P.Z_TOP_NODE_TOP))
    return s


def place_top_deck(shape):
    """Flip inverted top_deck upright (180 deg around X) and seat top face at Z = Z_TOP_DECK_TOP (274.0 mm)."""
    s = shape.copy()
    s.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
    s.translate(V(0, 0, P.Z_TOP_DECK_TOP))
    return s


def place_diagonal_strut(clevis_shape, p_bot, p_top, pinch_dir_sign=+1):
    """Build & place a complete diagonal CF strut (2x cage_tube_clevis + exact cut CF tube)
    spanning p_bot -> p_top. Works for side (XZ plane) or rear (YZ plane) bays!"""
    dx = p_top[0] - p_bot[0]
    dy = p_top[1] - p_bot[1]
    dz = p_top[2] - p_bot[2]
    span = math.sqrt(dx * dx + dy * dy + dz * dz)
    tube_len = span - 2.0 * P.TUBE_CLEVIS_PIN_TO_SEAT

    # Strut unit axis u (from p_bot to p_top)
    ux, uy, uz = dx / span, dy / span, dz / span

    # Fork pin axis in local clevis frame is +Y; local +Z is strut axis; local +X is pinch ear direction.
    # For a side strut (dy == 0), pin axis is along Y; for an end strut (dx == 0), pin axis is along X.
    in_xz = abs(dy) < 1e-3
    if in_xz:
        # Local +Y -> world +Y (or -Y if pinch_dir_sign < 0)
        # Pitch in XZ plane: angle from +Z toward +X is atan2(ux, uz)
        theta_deg = math.degrees(math.atan2(ux, uz))

        def orient_end(base_shape, pin_pt, flip_end=False):
            s = base_shape.copy()
            s.translate(V(0, 0, -P.TUBE_CLEVIS["pin_z"]))  # move pin center to origin
            if flip_end:
                # Point local +Z downward along -u, keep pinch ear pointing cleanly outward!
                s.rotate(V(0, 0, 0), V(0, 1, 0), 180.0)
                if pinch_dir_sign < 0:
                    s.rotate(V(0, 0, 0), V(0, 0, 1), 180.0)
            else:
                if pinch_dir_sign < 0:
                    s.rotate(V(0, 0, 0), V(0, 0, 1), 180.0)
            s.rotate(V(0, 0, 0), V(0, 1, 0), theta_deg)
            s.translate(V(*pin_pt))
            return s

        c_bot = orient_end(clevis_shape, p_bot, flip_end=False)
        c_top = orient_end(clevis_shape, p_top, flip_end=True)
        tube = build_cf_tube(tube_len)
        tube.translate(V(0, 0, P.TUBE_CLEVIS_PIN_TO_SEAT))
        tube.rotate(V(0, 0, 0), V(0, 1, 0), theta_deg)
        tube.translate(V(*p_bot))
        return c_bot, c_top, tube, round(tube_len, 2)
    else:
        # Rear/front bay strut in YZ plane (dx == 0): rotate +90 deg around Z first so fork pin is along X
        theta_deg = math.degrees(math.atan2(uy, uz))

        def orient_end_yz(base_shape, pin_pt, flip_end=False):
            s = base_shape.copy()
            s.translate(V(0, 0, -P.TUBE_CLEVIS["pin_z"]))
            if flip_end:
                s.rotate(V(0, 0, 0), V(0, 1, 0), 180.0)
            if pinch_dir_sign < 0:
                s.rotate(V(0, 0, 0), V(0, 0, 1), 180.0)
            s.rotate(V(0, 0, 0), V(0, 0, 1), 90.0)      # fork pin Y -> -X, pinch ear X -> +Y
            s.rotate(V(0, 0, 0), V(1, 0, 0), -theta_deg)  # tilt +Z toward +Y by theta_deg
            s.translate(V(*pin_pt))
            return s

        c_bot = orient_end_yz(clevis_shape, p_bot, flip_end=False)
        c_top = orient_end_yz(clevis_shape, p_top, flip_end=True)
        tube = build_cf_tube(tube_len)
        tube.translate(V(0, 0, P.TUBE_CLEVIS_PIN_TO_SEAT))
        tube.rotate(V(0, 0, 0), V(1, 0, 0), -theta_deg)
        tube.translate(V(*p_bot))
        return c_bot, c_top, tube, round(tube_len, 2)


# ------------------------------------------------------------------------------------------
# Main build & export
def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(OUT, "assembly"), exist_ok=True)
    os.makedirs(WORK, exist_ok=True)

    builders = [
        ("cage_corner_foot", lambda: build_corner_node(is_top=False),
         "Bottom 14 mm CF pillar corner foot with 40 mm split pinch clamp, 3x M3 deck flange, and orthogonal M3 truss clevis lugs."),
        ("cage_corner_top", lambda: build_corner_node(is_top=True),
         "Top 14 mm CF pillar corner node (inverted print orientation) with 38 mm split pinch clamp, captive M3 hex nut traps, and orthogonal truss lugs."),
        ("cage_top_deck", build_top_deck,
         "Ribbed 220x190 mm PETG SO-101 arm platform (inverted print orientation) with 4-way SO-101 M4 arc-slots and integrated 38 mm rear camera mast pinch collar."),
        ("cage_bottom_deck", build_bottom_deck,
         "Universal 224x160 mm Absima Hot Shot RC buggy adapter deck with chassis slots, Velcro ballast slots, rear cf_mast_base mount, and dual ESP32-CAM tabs."),
        ("cage_tube_clevis", build_tube_clevis,
         "Zero-support axial 14 mm CF strut rod-end clevis clamp (28 mm split pinch socket + M3 twin-ear clevis fork) for diagonal CF bracing or horizontal rails."),
        ("cage_diag_brace_clip", build_diag_brace_clip,
         "Clamp-on 14 mm CF vertical pillar clevis collar for mid-height M3 threaded-rod/paracord diagonal X-bracing or horizontal rail attachments."),
    ]

    shapes = {}
    manifest = {
        "parts": {},
        "truss_geometry": P.truss_geometry(),
        "stability": P.stability_summary(),
    }

    for name, fn, desc in builders:
        log("Building", name)
        s = fn()
        assert s.isValid(), "%s invalid B-rep shape!" % name
        assert len(s.Solids) == 1, "%s expected 1 solid, got %d!" % (name, len(s.Solids))
        shapes[name] = s
        bb = s.optimalBoundingBox()
        stl_path = os.path.join(OUT, name + ".stl")
        step_path = os.path.join(OUT, name + ".step")
        write_step(s, step_path, name, desc + " picker project, MIT licence.")
        m = write_stl(s, stl_path, header="picker %s (MIT) 14x12mm CF rover cage" % name)
        manifest["parts"][name] = {
            "bbox_mm": [round(bb.XLength, 2), round(bb.YLength, 2), round(bb.ZLength, 2)],
            "xmin_xmax": [round(bb.XMin, 2), round(bb.XMax, 2)],
            "ymin_ymax": [round(bb.YMin, 2), round(bb.YMax, 2)],
            "zmin_zmax": [round(bb.ZMin, 2), round(bb.ZMax, 2)],
            "volume_cm3": round(s.Volume / 1000.0, 2),
            "est_mass_petg_g": round(s.Volume / 1000.0 * 1.27, 1),
            "stl_facets": m.CountFacets,
            "brep_valid": bool(s.isValid()),
            "solids": len(s.Solids),
        }
        log("  -> bbox %.1f x %.1f x %.1f mm, vol %.2f cm3, %d facets" % (
            bb.XLength, bb.YLength, bb.ZLength, s.Volume / 1000.0, m.CountFacets))

    # --------------------------------------------------------------------------------------
    # Build complete assembled rover cage (assembly-frame STLs for verify_cage.py & Blender + STEP!)
    log("Building full assembled rover cage (4x 250 mm pillars + 2x 250 mm side diagonals + 2-tube mast)...")
    asm_solids = []

    bot_deck = shapes["cage_bottom_deck"].copy()
    top_deck_asm = place_top_deck(shapes["cage_top_deck"])
    asm_solids.extend([bot_deck, top_deck_asm])
    write_stl(top_deck_asm, os.path.join(WORK, "asm_top_deck.stl"))

    feet_asm, tops_asm, pillars_asm = [], [], []
    for tag, cx, cy, rot_deg in P.CORNER_PLACEMENTS:
        ft = shapes["cage_corner_foot"].copy()
        ft.rotate(V(0, 0, 0), V(0, 0, 1), rot_deg)
        ft.translate(V(cx, cy, P.BOTTOM_DECK_T))
        feet_asm.append(ft)

        tp = place_corner_top(shapes["cage_corner_top"], cx, cy, rot_deg)
        tops_asm.append(tp)

        leg = build_cf_tube(P.PILLAR_LEN)
        leg.translate(V(cx, cy, P.Z_LEG_BOT))
        pillars_asm.append(leg)

        write_stl(ft, os.path.join(WORK, "asm_foot_%s.stl" % tag))
        write_stl(tp, os.path.join(WORK, "asm_top_%s.stl" % tag))
        write_stl(leg, os.path.join(WORK, "asm_pillar_%s.stl" % tag))

    asm_solids.extend(feet_asm + tops_asm + pillars_asm)

    # Diagonal CF truss struts (left & right sides: exact 249.65 mm half-tube length!)
    tg = P.truss_geometry()
    pin_zb = tg["pin_z_bot_mm"]   # 20.0 mm
    pin_zt = tg["pin_z_top_mm"]   # 254.0 mm
    px_in = P.PILLAR_X - P.CORNER["lug_pin_offset"]  # 68.0 mm
    py_in = P.PILLAR_Y - P.CORNER["lug_pin_offset"]  # 40.0 mm

    # Left side (+Y): bottom-rear (-68, +58, 20) -> top-front (+68, +58, 254); pinch ear pointing away from pillar!
    c_l_bot, c_l_top, t_l_diag, l_len = place_diagonal_strut(
        shapes["cage_tube_clevis"], (-px_in, +P.PILLAR_Y, pin_zb), (+px_in, +P.PILLAR_Y, pin_zt), pinch_dir_sign=+1
    )
    # Right side (-Y): bottom-rear (-68, -58, 20) -> top-front (+68, -58, 254)
    c_r_bot, c_r_top, t_r_diag, r_len = place_diagonal_strut(
        shapes["cage_tube_clevis"], (-px_in, -P.PILLAR_Y, pin_zb), (+px_in, -P.PILLAR_Y, pin_zt), pinch_dir_sign=+1
    )
    # Optional rear diagonal CF strut (X = -86): bottom-right (-86, -40, 20) -> top-left (-86, +40, 254)
    c_b_bot, c_b_top, t_b_diag, b_len = place_diagonal_strut(
        shapes["cage_tube_clevis"], (-P.PILLAR_X, -py_in, pin_zb), (-P.PILLAR_X, +py_in, pin_zt), pinch_dir_sign=+1
    )
    log("  Side diagonal CF strut length = %.2f mm (exact 1/2 of 500 mm!); rear diagonal = %.2f mm" % (l_len, b_len))

    for nm, sh in (
        ("asm_clevis_l_bot", c_l_bot), ("asm_clevis_l_top", c_l_top), ("asm_diag_tube_l", t_l_diag),
        ("asm_clevis_r_bot", c_r_bot), ("asm_clevis_r_top", c_r_top), ("asm_diag_tube_r", t_r_diag),
        ("asm_clevis_rear_bot", c_b_bot), ("asm_clevis_rear_top", c_b_top), ("asm_diag_tube_rear", t_b_diag),
    ):
        write_stl(sh, os.path.join(WORK, nm + ".stl"))
    asm_solids.extend([c_l_bot, c_l_top, t_l_diag, c_r_bot, c_r_top, t_r_diag, c_b_bot, c_b_top, t_b_diag])

    # Mid-pillar diagonal brace clips (mounted cleanly at Z = 135 mm on front pillars for optional front X-tie)
    clips_asm = []
    for tag, cx, cy, ang in (("FL", P.PILLAR_X, P.PILLAR_Y, 90.0), ("FR", P.PILLAR_X, -P.PILLAR_Y, -90.0)):
        cl = shapes["cage_diag_brace_clip"].copy()
        cl.rotate(V(0, 0, 0), V(0, 0, 1), ang)
        cl.translate(V(cx, cy, 126.0))
        clips_asm.append(cl)
        write_stl(cl, os.path.join(WORK, "asm_diag_clip_%s.stl" % tag))
    asm_solids.extend(clips_asm)

    # Dual-point vertical camera mast (2x 500 mm CF tubes starting at Z = 6 + 8 = 14 mm in cf_mast_base!)
    mast_z0 = P.BOTTOM_DECK_T + P.CF_MAST_BASE_SEAT_Z  # 14.0 mm
    mast_t1 = build_cf_tube(P.TUBE_LEN)
    mast_t1.translate(V(P.MAST_X, P.MAST_Y, mast_z0))
    mast_t2 = build_cf_tube(P.TUBE_LEN)
    mast_t2.translate(V(P.MAST_X, P.MAST_Y, mast_z0 + P.TUBE_LEN + P.CF_MAST_COUPLER_STOP_H))
    write_stl(mast_t1, os.path.join(WORK, "asm_mast_t1.stl"))
    write_stl(mast_t2, os.path.join(WORK, "asm_mast_t2.stl"))
    asm_solids.extend([mast_t1, mast_t2])

    # Export fastener stand-ins (screws & hex nuts) for corner foot + tube clevis + top deck mast collar
    sr_c = P.CORNER_SLEEVE_R
    ear_bx_c = sr_c + P.EAR_BOLT_OFFSET
    sc_foot, nu_foot = [], []
    for bz in P.CORNER["foot_bolt_zs"]:
        sc = build_m3_screw(P.M3_SCREW_LEN)
        sc.translate(V(ear_bx_c, P.EAR_HALF_Y, bz))
        sc.rotate(V(0, 0, 0), V(0, 0, 1), 45.0)
        sc_foot.append(sc)
        nu = build_m3_nut()
        nu.translate(V(ear_bx_c, -P.EAR_HALF_Y + 0.2, bz))
        nu.rotate(V(0, 0, 0), V(0, 0, 1), 45.0)
        nu_foot.append(nu)
    write_stl(Part.makeCompound(sc_foot), os.path.join(WORK, "fast_foot_screws.stl"), 0.05, 0.25)
    write_stl(Part.makeCompound(nu_foot), os.path.join(WORK, "fast_foot_nuts.stl"), 0.05, 0.25)

    # Clevis fastener stand-ins (1x pinch bolt + 1x clevis pin bolt)
    ear_bx_s = P.SLEEVE_R + P.EAR_BOLT_OFFSET
    sc_cl = [
        build_m3_screw(P.M3_SCREW_LEN),
        build_m3_screw(P.M3_SCREW_LEN),
    ]
    sc_cl[0].translate(V(ear_bx_s, P.EAR_HALF_Y, P.TUBE_CLEVIS["bolt_z"]))
    sc_cl[1].translate(V(0.0, P.TUBE_CLEVIS["fork_gap"] / 2.0 + P.TUBE_CLEVIS["fork_ear_t"], P.TUBE_CLEVIS["pin_z"]))
    nu_cl = [build_m3_nut(), build_m3_nut()]
    nu_cl[0].translate(V(ear_bx_s, -P.EAR_HALF_Y + 0.2, P.TUBE_CLEVIS["bolt_z"]))
    nu_cl[1].translate(V(0.0, -(P.TUBE_CLEVIS["fork_gap"] / 2.0 + P.TUBE_CLEVIS["fork_ear_t"]) + 0.1, P.TUBE_CLEVIS["pin_z"]))
    write_stl(Part.makeCompound(sc_cl), os.path.join(WORK, "fast_clevis_screws.stl"), 0.05, 0.25)
    write_stl(Part.makeCompound(nu_cl), os.path.join(WORK, "fast_clevis_nuts.stl"), 0.05, 0.25)

    # Full assembly STEP (including companion cf_mast_base / coupler / head if present in ../camera_mast/)
    cam_mast_dir = os.path.normpath(os.path.join(OUT, "..", "camera_mast"))
    for cname, tx, ty, tz, rotz in (
        ("cf_mast_base.step", P.MAST_X, P.MAST_Y, P.BOTTOM_DECK_T, 0.0),
        ("cf_mast_coupler.step", P.MAST_X, P.MAST_Y, mast_z0 + P.TUBE_LEN - P.CF_MAST_COUPLER_ENGAGE, 180.0),
        ("cf_mast_camera_head.step", P.MAST_X, P.MAST_Y, 815.0 - 20.0, 0.0),
    ):
        cp = os.path.join(cam_mast_dir, cname)
        if os.path.exists(cp):
            sh = Part.read(cp)
            if rotz:
                sh.rotate(V(0, 0, 0), V(0, 0, 1), rotz)
            sh.translate(V(tx, ty, tz))
            asm_solids.append(sh)

    asm = Part.makeCompound(asm_solids)
    write_step(asm, os.path.join(OUT, "assembly", "cf_rover_cage_assembly.step"),
               "cf_rover_cage_assembly",
               "3K 14x12 mm carbon-fiber elevated SO-101 rover cage (274 mm tall, ~374 mm arm base above ground) "
               "with 4x 250 mm vertical pillars, diagonal CF truss braces, dual-point rear camera mast, and "
               "Absima Hot Shot lower adapter deck. picker project, MIT licence.")

    with open(os.path.join(WORK, "build_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    log("All %d parts + full rover cage assembly built successfully!" % len(builders))


main()
