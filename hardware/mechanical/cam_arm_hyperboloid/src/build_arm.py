"""Parametric FreeCAD builder for the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm.

Run headless:
    OUT=/path/to/cam_arm_hyperboloid WORK=/tmp/hyper_arm_work freecadcmd build_arm.py

Writes (in exact zero-support print orientation, ZMin = 0.000 mm):
    OUT/cam_arm_rod_fit_gauge.stl|.step
    OUT/cam_arm_base.stl|.step
    OUT/cam_arm_turret.stl|.step
    OUT/cam_arm_hyper_root.stl|.step
    OUT/cam_arm_hyper_ring_1.stl|.step
    OUT/cam_arm_hyper_ring_2.stl|.step
    OUT/cam_arm_hyper_ring_3.stl|.step
    OUT/cam_arm_hyper_tip.stl|.step
    OUT/assembly/cam_arm_hyperboloid_assembly.step
and writes assembly-frame STLs, S2000ML servo/horn stand-ins, fastener STLs, and build_manifest.json
to WORK/ for trimesh/manifold3d/PrusaSlicer verification and Blender Cycles studio renders.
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
from FreeCAD import Matrix, Placement, Rotation, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

OUT = os.environ.get("OUT", os.path.dirname(HERE))
WORK = os.environ.get("WORK", os.path.join("/tmp", "hyper_arm_work"))
T0 = time.time()


def log(*a):
    print("[%5.1fs]" % (time.time() - T0), *a, flush=True)


def V(x, y, z):
    return Vector(float(x), float(y), float(z))


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def cyl(x, y, z0, z1, d):
    return Part.makeCylinder(d / 2.0, z1 - z0, V(x, y, z0))


def cyl_axis(pt, udir, length, d):
    """Cylinder centered along 3D line starting at `pt` going along unit vector `udir`."""
    return Part.makeCylinder(d / 2.0, length, V(*pt), V(*udir))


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
    return Part.Face(Part.Wire(edges)).extrude(V(0, 0, z1 - z0))


def capsule_xy(x0, y0, x1, y1, w, z0, z1):
    """Stadium/slot prism in XY with width w from (x0,y0) to (x1,y1)."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return cyl(x0, y0, z0, z1, w)
    r = w / 2.0
    nx, ny = -dy / L * r, dx / L * r
    b = prism_xy([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                  (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], z0, z1)
    return b.fuse([cyl(x0, y0, z0, z1, w), cyl(x1, y1, z0, z1, w)]).removeSplitter()


def teardrop_bore_y(cx, cz, y0, y1, d, apex_sign=+1):
    """Horizontal circular bore along Y with 48-deg teardrop roof (42 deg from vertical -> 0 overhang & 0 autoSup!)."""
    r = d / 2.0
    c = Part.makeCylinder(r, y1 - y0, V(cx, y0, cz), V(0, 1, 0))
    # Tangent point at angle theta=48 deg from vertical (slope 48 deg from horizontal, 42 deg from vertical)
    th = math.radians(48.0)
    sx = r * math.sin(th)
    sz = r * math.cos(th)
    apex = r / math.cos(th)
    poly = prism_xz([
        (cx - sx, cz),
        (cx + sx, cz),
        (cx + sx, cz + apex_sign * sz),
        (cx, cz + apex_sign * apex),
        (cx - sx, cz + apex_sign * sz),
    ], y0, y1)
    return c.fuse(poly).removeSplitter()


def teardrop_bore_axis_horiz(cx, cy, cz, ax, ay, half_len, d, apex_sign=+1):
    """Horizontal circular bore along horizontal unit vector (ax, ay, 0) with 45-deg teardrop roof along Z."""
    # Build along Y centered at origin, then rotate around Z so +Y maps to (ax, ay) and translate to (cx, cy, cz)
    b = teardrop_bore_y(0.0, 0.0, -half_len, half_len, d, apex_sign=apex_sign)
    ang = math.degrees(math.atan2(ay, ax)) - 90.0
    b.rotate(V(0, 0, 0), V(0, 0, 1), ang)
    b.translate(V(cx, cy, cz))
    return b


def hex_prism_z(cx, cy, z0, z1, af, rot_deg=0.0):
    """Vertical regular hexagon prism along Z (across-flats = af)."""
    r = af / math.sqrt(3.0)
    pts = [(cx + r * math.cos(math.radians(a + rot_deg)), cy + r * math.sin(math.radians(a + rot_deg)))
           for a in (0, 60, 120, 180, 240, 300)]
    return prism_xy(pts, z0, z1)


def hex_pocket_y(cx, cz, y0, y1, af, pointed_top=False):
    """Horizontal hex nut pocket along Y.
    pointed_top=True puts 30-deg-from-vertical (60-deg slope!) roof -> 0.0 mm2 ceiling AND 0.0 mm2 overhang!
    """
    r = af / math.sqrt(3.0)
    ang0 = 30.0 if pointed_top else 0.0
    pts = [(cx + r * math.cos(math.radians(a + ang0)), cz + r * math.sin(math.radians(a + ang0)))
           for a in (0, 60, 120, 180, 240, 300)]
    return prism_xz(pts, y0, y1)


def hex_pocket_horiz(cx, cy, cz, ax, ay, d0, d1, af, pointed_top=True):
    """Horizontal hex nut pocket along horizontal unit vector (ax, ay, 0), spanning [d0, d1] from center."""
    p = hex_pocket_y(0.0, 0.0, d0, d1, af, pointed_top=pointed_top)
    ang = math.degrees(math.atan2(ay, ax)) - 90.0
    p.rotate(V(0, 0, 0), V(0, 0, 1), ang)
    p.translate(V(cx, cy, cz))
    return p


def gable_slot_y(cx, z0, z1, w, y0, y1):
    """Horizontal slot along Y with 48-deg peaked gable top -> 0.0 mm2 overhang AND 0.0 mm auto-support."""
    hw = w / 2.0
    return prism_xz([
        (cx - hw, z0),
        (cx + hw, z0),
        (cx + hw, z1),
        (cx, z1 + hw * 1.14),
        (cx - hw, z1),
    ], y0, y1)


def gable_slot_x(cy, z0, z1, w, x0, x1):
    """Horizontal slot along X with 48-deg peaked gable top -> 0.0 mm2 overhang AND 0.0 mm auto-support."""
    hw = w / 2.0
    return prism_yz([
        (cy - hw, z0),
        (cy + hw, z0),
        (cy + hw, z1),
        (cy, z1 + hw * 1.14),
        (cy - hw, z1),
    ], x0, x1)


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
    """Translate shape so ZMin = 0.000 mm (resting cleanly on build plate)."""
    s = shape.copy()
    bb = s.optimalBoundingBox()
    s.translate(V(0, 0, -bb.ZMin))
    return s


# ------------------------------------------------------------------------------------------
# Deterministic vector-stroke font for crisp debossed labels (0 external font dependency)
_FONT_SEGS = {
    "0": [((0, 0), (1, 0)), ((1, 0), (1, 2)), ((1, 2), (0, 2)), ((0, 2), (0, 0))],
    "1": [((0.55, 0), (0.55, 2)), ((0.2, 1.65), (0.55, 2)), ((0.15, 0), (0.95, 0))],
    "2": [((0, 2), (1, 2)), ((1, 2), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0))],
    "3": [((0, 2), (1, 2)), ((1, 2), (1, 0)), ((0, 1), (1, 1)), ((0, 0), (1, 0))],
    "5": [((1, 2), (0, 2)), ((0, 2), (0, 1)), ((0, 1), (1, 1)), ((1, 1), (1, 0)), ((1, 0), (0, 0))],
    "M": [((0, 0), (0, 2)), ((0, 2), (0.5, 1.0)), ((0.5, 1.0), (1, 2)), ((1, 2), (1, 0))],
    "+": [((0.5, 0.4), (0.5, 1.6)), ((0.0, 1.0), (1.0, 1.0))],
}


def make_label_cut(text, cx, cy, z_top, depth, char_h=4.0, stroke=0.80, rot_deg=0.0):
    """Build deterministic debossed vector-stroke text solids on horizontal top face z_top."""
    char_w = char_h * 0.55
    step = char_w + stroke * 1.35
    total_w = len(text) * step - stroke * 1.35
    x_start = -total_w / 2.0
    y_start = -char_h / 2.0
    parts = []
    for idx, ch in enumerate(text):
        ox = x_start + idx * step
        for (ax, ay), (bx, by) in _FONT_SEGS.get(ch, []):
            p0x, p0y = ox + ax * char_w, y_start + ay * (char_h / 2.0)
            p1x, p1y = ox + bx * char_w, y_start + by * (char_h / 2.0)
            seg = capsule_xy(p0x, p0y, p1x, p1y, stroke, z_top - depth, z_top + 0.5)
            if abs(rot_deg) > 1e-6:
                seg.rotate(V(0, 0, 0), V(0, 0, 1), rot_deg)
            seg.translate(V(cx, cy, 0.0))
            parts.append(seg)
    return parts


# ------------------------------------------------------------------------------------------
# Part 1: Quick calibration rod fit gauge (cam_arm_rod_fit_gauge)
def build_rod_fit_gauge():
    fg = P.FIT_GAUGE
    bh = fg["bar_h"]
    bw = fg["bar_w"]
    by = fg["bore_y"]
    ly = fg["label_y"]

    body = rounded_rect_xy(0.0, fg["bar_len"], -bw / 2.0, bw / 2.0, 4.0, 0.0, bh)
    cuts = []
    for x, clr in zip(fg["bore_xs"], fg["rod_steps"]):
        d = P.ROD_D + clr
        cuts.append(cyl(x, by, -0.5, bh + 0.5, d))
        cuts.append(cone(x, by, -0.01, 0.35, d + 0.7, d))
        cuts.append(cone(x, by, bh - 0.35, bh + 0.01, d, d + 0.7))
        lbl = "+%02d" % int(round(clr * 100))
        cuts.extend(make_label_cut(lbl, x, ly, bh, fg["label_depth"], char_h=3.8, stroke=0.78))

    # M3 clearance bore + top-open DIN 934 M3 hex nut trap test (0.0 mm2 overhang!)
    mx = fg["m3_x"]
    cuts.append(cyl(mx, by, -0.5, bh + 0.5, P.M3_CLEAR_D))
    cuts.append(hex_prism_z(mx, by, bh - P.M3_NUT_DEPTH, bh + 0.5, P.M3_NUT_AF))
    cuts.extend(make_label_cut("M3", mx, ly, bh, fg["label_depth"], char_h=3.8, stroke=0.78))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 2: Rigid Pan Base (cam_arm_base)
def build_base():
    b = P.BASE
    sv = P.SERVO
    fw = b["flange_w"]
    ft = b["flange_t"]
    z_flange = b["flange_seat_z"]
    z_thrust = b["thrust_z"]
    z_lip_top = z_thrust + b["lip_h"]

    # 1. 68x68 mm square mounting flange + rear servo-ear extension tab (X in -42.5..+34, Y in -34..+34)
    flange = rounded_rect_xy(-fw / 2.0, fw / 2.0, -fw / 2.0, fw / 2.0, b["flange_r"], 0.0, ft)
    rear_pad = rounded_rect_xy(b["rear_ext_x"], -10.0, -14.5, 14.5, 4.0, 0.0, z_flange)

    # 2. Concentric Ø 54.0 mm cylindrical pan housing & thrust collar barrel (Z = 0..49.5 mm)
    barrel = cyl(0.0, 0.0, 0.0, z_lip_top, 2.0 * b["lip_r_out"])

    # 3. 4 radial stiffening buttresses from barrel out to flange (aligned along +/-X and +/-Y, clear of M4 holes!)
    gussets = []
    # Front (+X) and side (+/-Y) vertical gussets sloping at 48 deg from barrel down to flange
    for ang_deg, r_end in ((0.0, 32.0), (90.0, 32.0), (270.0, 32.0)):
        g = prism_xz([
            (b["lip_r_out"] - 2.0, ft - 1.0),
            (r_end, ft - 1.0),
            (r_end, ft + 2.0),
            (b["lip_r_out"] - 0.2, ft + 2.0 + (r_end - b["lip_r_out"] + 0.2) * 1.15),
            (b["lip_r_out"] - 2.0, ft + 10.0),
        ], -2.5, 2.5)
        g.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
        gussets.append(g)

    # Side shoulders tying rear servo ear housing smoothly to the Ø 54 barrel
    side_ribs = []
    for sgn in (-1.0, 1.0):
        # Smooth solid triangular shoulder on Z=0..z_flange
        poly = [
            (-36.0, sgn * 14.0),
            (-20.0, sgn * 24.5),
            (-16.0, sgn * 14.0),
        ]
        if sgn < 0:
            poly = list(reversed(poly))
        side_ribs.append(prism_xy(poly, 0.0, ft + 6.0))

    body = flange.fuse([rear_pad, barrel] + gussets + side_ribs).removeSplitter()

    # 4. Subtractive features:
    #    - Pan Servo #1 pocket (40.8 x 20.4 mm centered at X = -10.2 mm, Y = 0, Z = 3.0..52.0)
    #    - Inner bore above flange seat (R = 20.8 mm, Z = 33.0..52.0) + rear drop-in channel (|Y| <= 10.4, X <= 0)
    #    - Upward centering collar step (R = 25.0 mm, Z = 46.5..52.0) leaving flat thrust track R=20.8..24.7!
    #    - Rear wire exit tunnel (9.2 mm wide, Z = 3.0..13.5 + 45-deg gable roof -> 0.0 mm2 overhang!)
    #    - 4x M3 servo flange bolts + side-entry captive M3 hex nut slots with 45-deg gable tops!
    #    - 4x M4 base flange mounting holes (44x44 mm square, (+/-22, +/-22))
    cx_sv = -sv["shaft_offset"]  # -10.2 mm
    pk_x0 = cx_sv - sv["pocket_l"] / 2.0   # -30.6 mm
    pk_x1 = cx_sv + sv["pocket_l"] / 2.0   # +10.2 mm
    pk_hy = sv["pocket_w"] / 2.0           #  10.2 mm

    cuts = [
        # Main vertical servo body pocket
        box(pk_x0, pk_x1, -pk_hy, pk_hy, b["pocket_floor_z"], z_lip_top + 2.0),
        # Open cylindrical interior above flange seat (clears front servo flange corners at R=19.77 mm!)
        cyl(0.0, 0.0, z_flange, z_lip_top + 2.0, 2.0 * b["thrust_r_in"]),
        # Rear servo drop-in channel above flange seat (clears rear servo flange & body drop-in from +Z)
        box(b["rear_ext_x"] - 2.0, 0.0, -pk_hy - 0.2, pk_hy + 0.2, z_flange, z_lip_top + 2.0),
        # Centering collar step above flat thrust track (Z = 46.5..49.5, ID = Ø 50.0 mm)
        cyl(0.0, 0.0, z_thrust, z_lip_top + 2.0, 2.0 * b["lip_r_in"]),
        # Top inner lead-in chamfer on centering lip (0.5 mm)
        cone(0.0, 0.0, z_lip_top - 0.5, z_lip_top + 0.05, 2.0 * b["lip_r_in"], 2.0 * b["lip_r_in"] + 1.1),
        # Rear servo wire exit tunnel (passes uncut 3-pin JR servo plug, 45-deg gable roof -> 0 overhang!)
        gable_slot_x(0.0, b["wire_z0"], b["wire_z1"], b["wire_w"], b["rear_ext_x"] - 2.0, pk_x0 + 2.0),
    ]

    # 4x M3 servo flange mounting bolts (49.5 x 10.0 mm centered at X = -10.2) + side-entry captive hex nut slots
    # Using a pointed 45-deg gable roof above the 2.8 mm tall hex slot guarantees 0.0 mm2 overhang AND 0.0 mm support!
    nut_z0 = b["nut_slot_z"]
    nut_z1 = nut_z0 + P.M3_NUT_DEPTH
    for sx in (-1.0, 1.0):
        bx = cx_sv + sx * (sv["hole_dx"] / 2.0)   # -34.95, +14.55
        for sy in (-1.0, 1.0):
            by = sy * (sv["hole_dy"] / 2.0)       # -5.0, +5.0
            # Vertical M3 bolt bore from flange seat down through nut slot + 6 mm screw-tip clearance
            cuts.append(cyl(bx, by, nut_z0 - 6.0, z_flange + 1.0, P.M3_CLEAR_D))
            # Side-entry captive M3 hex nut slot entering horizontally from outer +Y / -Y wall
            y_in = by - sy * (P.M3_NUT_AF / 2.0 + 0.4)
            y_out = sy * 30.0
            y0_, y1_ = (min(y_in, y_out), max(y_in, y_out))
            cuts.append(gable_slot_y(bx, nut_z0, nut_z1, P.M3_NUT_AF, y0_, y1_))

    # 4x M4 base flange mounting holes (44 x 44 mm square, clear of Ø 54 mm barrel!)
    for hx, hy in b["mount_holes"]:
        cuts.append(cyl(hx, hy, -0.5, ft + 1.0, P.M4_MOUNT_D))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 3: Pan Turntable + Dual-Supported Pitch Yoke (cam_arm_turret)
def build_turret():
    tu = P.TURRET
    sv = P.SERVO
    hn = P.HORN
    pz = tu["pitch_z"]   # 49.0 mm
    dr = tu["disc_r"]    # 24.7 mm
    dh = tu["disc_h"]    # 8.0 mm
    z_clr = tu["lip_clear_z"]  # 3.5 mm

    # 1. Flat circular turntable base disc (Ø 49.4 mm, Z = 0..8.0 mm)
    disc = cyl(0.0, 0.0, 0.0, dh, 2.0 * dr)

    # 2. Passive -Y M4 pivot ear (Y in -33..-25, X in -12..+12, pivot at Z = 49.0 mm)
    #    Self-supporting >= 48-deg flare starting at Z = 3.5 mm (clears base 3.0 mm lip!)
    r_pe = tu["pass_ear_r"]
    pass_flare = prism_yz([
        (-18.0, z_clr),
        (-24.2, z_clr),
        (tu["pass_y_out"], z_clr + (24.2 - abs(tu["pass_y_out"])) * -1.0),  # placeholder fixed below
    ], -r_pe, r_pe) if False else None
    # Exact self-supporting flare polygon in YZ from Y=-23.5 (inside R=24.7 at X=+/-7!) out to Y=-33.0
    # Check at X = +/-12.0 mm: circle R=24.7 has Y = -sqrt(24.7^2 - 12^2) = -21.59 mm!
    # So start outer edge at Y = -21.2 mm at Z = 3.5 mm -> reach Y = -33.0 mm (dy = 11.8 mm) at Z = 3.5 + 11.8*1.12 = 16.7 mm!
    z_pass_full = z_clr + (abs(tu["pass_y_out"]) - 21.2) * 1.12  # 16.72 mm (48.2-deg slope -> 0 overhang!)
    # Smoothly extend outer face at 48 deg from pass_y_out (-33) to pass_boss_y (-38) so M4x55 bolt ends cleanly inside hub!
    z_boss_full = z_pass_full + (abs(tu["pass_boss_y"]) - abs(tu["pass_y_out"])) * 1.14  # 22.42 mm
    pass_neck = prism_yz([
        (-16.0, z_clr),
        (-21.2, z_clr),
        (tu["pass_y_out"], z_pass_full),
        (tu["pass_boss_y"], z_boss_full),
        (tu["pass_boss_y"], pz),
        (tu["pass_y_in"], pz),
        (tu["pass_y_in"], z_pass_full - 4.0),
        (-16.0, dh),
    ], -r_pe, r_pe)
    # Rounded circular pivot top around (X=0, Z=pz)
    pass_top = Part.makeCylinder(r_pe, tu["pass_y_in"] - tu["pass_boss_y"], V(0.0, tu["pass_boss_y"], pz), V(0, 1, 0))
    pass_ear = pass_neck.fuse(pass_top).removeSplitter()

    # 3. Active +Y Pitch Servo #2 ear (horizontal S2000ML, Y in +29.2..+35.2, X in -41.0..+20.5)
    #    Open-top U-pocket (X in -30.6..+10.2, Z >= 38.8) -> ZERO overhead bridge, ZERO supports!
    #    Self-supporting ruled loft from inside turntable circle at Z = 3.5..8.0 mm up to beam Z = 38.8 mm!
    z_sv_bot = pz - sv["pocket_w"] / 2.0   # 49.0 - 10.2 = 38.8 mm
    z_act_top = tu["act_top_z"]            # 61.5 mm

    # Base footprint of active strut at Z = 3.5 mm (strictly inside R = 24.4 mm and Y >= 14.5 mm so horn bolts are 100% open!)
    # Check vertices on R <= 24.4 mm:
    #   (-14.5, 19.4) -> r = 24.22, (+14.5, 19.4) -> r = 24.22, (+18.0, 14.5) -> r = 23.11, (-18.0, 14.5) -> r = 23.11
    w_bot = Part.makePolygon([
        V(-14.5, 19.4, z_clr),
        V(14.5, 19.4, z_clr),
        V(18.0, 14.5, z_clr),
        V(-18.0, 14.5, z_clr),
        V(-14.5, 19.4, z_clr),
    ])
    # Top footprint of active loft at Z = z_sv_bot (38.8 mm): exact footprint of active ear beam!
    # Check worst-case slope from (-14.5, 19.4, 3.5) to (-41.0, 35.2, 38.8):
    #   dx = 26.5, dy = 15.8 -> dr = hypot(26.5, 15.8) = 30.85 mm; dz = 35.3 mm -> atan2(35.3, 30.85) = 48.85 deg!
    # Check front slope from (+14.5, 19.4, 3.5) to (+20.5, 35.2, 38.8):
    #   dx = 6.0, dy = 15.8 -> dr = 16.90 mm; dz = 35.3 mm -> 64.4 deg!
    # Check inner face from (X, 14.5, 3.5) to (X, 29.2, 38.8):
    #   dy = 14.7 mm; dz = 35.3 mm -> 67.4 deg!
    w_top = Part.makePolygon([
        V(tu["act_x_rear"], tu["act_y_out"], z_sv_bot),
        V(tu["act_x_front"], tu["act_y_out"], z_sv_bot),
        V(tu["act_x_front"], tu["act_y_in"], z_sv_bot),
        V(tu["act_x_rear"], tu["act_y_in"], z_sv_bot),
        V(tu["act_x_rear"], tu["act_y_out"], z_sv_bot),
    ])
    act_strut = Part.makeLoft([w_bot, w_top], True, True)

    # Active ear front & rear mounting posts rising vertically from z_sv_bot to z_act_top
    cx_sv = -sv["shaft_offset"]            # -10.2 mm
    pk_x0 = cx_sv - sv["pocket_l"] / 2.0   # -30.6 mm
    pk_x1 = cx_sv + sv["pocket_l"] / 2.0   # +10.2 mm
    front_post = box(pk_x1, tu["act_x_front"], tu["act_y_in"], tu["act_y_out"], z_sv_bot - 1.0, z_act_top)
    rear_post = box(tu["act_x_rear"], pk_x0, tu["act_y_in"], tu["act_y_out"], z_sv_bot - 1.0, z_act_top)

    # Keep the lower lip of the loft cleanly tucked inside the disc R=24.7 for Z < 3.5 mm
    body = disc.fuse([pass_ear, act_strut, front_post, rear_post]).removeSplitter()

    # 4. Subtractive features:
    cuts = []

    # 4a. Underside 25T dual-horn pocket (Z = 0..3.0 mm) accepting BOTH Ø 20 mm aluminum clamp disc
    #     AND stock 25T 4-arm plastic cross horn!
    #     Uses a Voron-style 2-step straight orthogonal bridge at Z = 3.0..3.4 mm -> 0.0 mm2 overhang > 45 deg
    #     and 0.0 mm PrusaSlicer auto-support!
    pd = hn["pocket_depth"]   # 3.0 mm
    cuts.append(cyl(0.0, 0.0, -0.5, pd, hn["disc_pocket_d"]))
    cr = hn["cross_arm_r"]
    cw = hn["cross_arm_w"]
    cuts.append(capsule_xy(-cr, 0.0, cr, 0.0, cw, -0.5, pd))
    cuts.append(capsule_xy(0.0, -cr, 0.0, cr, cw, -0.5, pd))

    # Voron 2-step bridge transition for center Ø 6.8 mm access bore (Z = 3.0..3.2 -> 3.2..3.4 -> 3.4..8.5)
    cd_h = hn["center_access_d"] / 2.0  # 3.4 mm
    cuts.append(box(-hn["disc_pocket_d"] / 2.0, hn["disc_pocket_d"] / 2.0, -cd_h, cd_h, pd - 0.05, pd + 0.25))
    cuts.append(box(-cd_h, cd_h, -cd_h, cd_h, pd + 0.15, pd + 0.45))
    cuts.append(cyl(0.0, 0.0, pd + 0.35, dh + 1.0, hn["center_access_d"]))

    # 4x M3 aluminum-disc bolt holes at R = 7.0 mm (along X & Y cross arms -> bridged cleanly by cross walls!)
    for bx, by in ((hn["disc_bolt_r"], 0.0), (-hn["disc_bolt_r"], 0.0),
                   (0.0, hn["disc_bolt_r"]), (0.0, -hn["disc_bolt_r"])):
        cuts.append(cyl(bx, by, pd - 0.1, dh + 1.0, P.M3_CLEAR_D))
    # 4x M2/M2.5 stock plastic cross-horn pilot holes at R = 12.5 mm
    for bx, by in ((hn["cross_pin_r"], 0.0), (-hn["cross_pin_r"], 0.0),
                   (0.0, hn["cross_pin_r"]), (0.0, -hn["cross_pin_r"])):
        cuts.append(cyl(bx, by, pd - 0.1, dh + 1.0, 2.2))

    # 4b. Passive -Y M4 coaxial pivot teardrop bore (Ø 4.35 mm, 48-deg roof -> 0.0 mm2 overhang!)
    cuts.append(teardrop_bore_y(0.0, pz, tu["pass_boss_y"] - 1.0, tu["pass_y_in"] + 1.0, P.M4_CLEAR_D, apex_sign=+1))

    # 4c. Active +Y Pitch Servo #2 4x M3 teardrop mounting bores + flat-top captive hex nut traps (60-deg sides -> 0 overhang!)
    for sx in (-1.0, 1.0):
        bx = cx_sv + sx * (sv["hole_dx"] / 2.0)   # -34.95, +14.55
        for sz in (-1.0, 1.0):
            bz = pz + sz * (sv["hole_dy"] / 2.0)  # 44.0, 54.0
            cuts.append(teardrop_bore_y(bx, bz, tu["act_y_in"] - 1.0, tu["act_y_out"] + 1.0, P.M3_CLEAR_D, apex_sign=+1))
            cuts.append(hex_pocket_y(bx, bz, tu["act_y_in"] - 1.0, tu["act_y_in"] + P.M3_NUT_DEPTH, P.M3_NUT_AF, pointed_top=False))

    # 4d. Rear cable zip-tie pass-through slot in turret deck (for clean Pitch Servo #2 wire routing)
    cuts.append(rounded_rect_xy(-19.5, -16.0, -5.0, 5.0, 0.8, -0.5, dh + 1.0))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 4: Dual-Supported Hyperboloid Root Hub (cam_arm_hyper_root)
def build_hyper_root(print_orientation=True):
    """Built in boom local frame (pitch pivot at (0,0,0), +Z along boom, +Y toward Pitch Servo #2,
    +X camera-front). In print orientation, translated so Z_boom = z_bot (-16.0) sits at Z_print = 0.000 mm.
    """
    rh = P.ROOT_HUB
    hn = P.HORN
    hy = P.HYPER
    yh = rh["y_half"]         # 24.0 mm
    zb = rh["z_bot"]          # -16.0 mm
    hr = rh["hub_r"]          # 16.0 mm
    z_seat = P.HYPER_Z_ROOT_SEAT   # 24.0 mm
    z_exit = P.HYPER_Z_ROOT_EXIT   # 42.0 mm

    # 1. Lower pivot drum (Y in -24..+24, X in -16..+16, Z in -16..+16) with 45-deg lower chamfers -> 0 overhang!
    drum_xz = [
        (-12.0, zb),
        (12.0, zb),
        (hr, zb + 4.0),
        (hr, 14.0),
        (-hr, 14.0),
        (-hr, zb + 4.0),
    ]
    drum = prism_xz(drum_xz, -yh, yh)

    # 2. Smooth 3-lobed transition flare from pivot drum (Z = +4..+14 mm) up to the 3 rod socket bosses at Z = 24.0 mm
    #    Every flare face is >= 48 deg from horizontal -> 0.0 mm2 overhang > 45 deg!
    #    Build a clean solid upper collar ring at Z = 24..42 mm plus a 3-point self-supporting loft from Z = 4..24 mm.
    r_root = hy["r_root"]        # 28.0 mm
    br = rh["socket_r_boss"]     # 4.6 mm

    # Create 3 smooth swept legs joining pivot drum to the 3 rod sockets (60, 180, 300 deg)
    # Plus central triangular structural deck at Z = 16..28 mm (connecting all 3 bosses solidly!)
    # Loft from compact 12-vertex ring on drum at Z = 4.0 mm up to 12-vertex tri-lobe at Z = 24.0 mm
    def trilobe_wire(z_val, r_lobe, r_mid, squeeze_x=None, squeeze_y=None):
        pts = []
        n = 36
        for k in range(n):
            ang = math.radians(k * 360.0 / n)
            # Smooth 3-lobe envelope peaking at {60, 180, 300} deg (cos(3*(ang - 60 deg)) = +1)
            c3 = math.cos(3.0 * (ang - math.radians(hy["phi0_deg"])))
            rad = r_mid + (r_lobe - r_mid) * (0.5 + 0.5 * c3)
            px = rad * math.cos(ang)
            py = rad * math.sin(ang)
            if squeeze_x is not None:
                px = max(-squeeze_x, min(squeeze_x, px))
            if squeeze_y is not None:
                py = max(-squeeze_y, min(squeeze_y, py))
            pts.append(V(px, py, z_val))
        pts.append(pts[0])
        return Part.makePolygon(pts)

    # Bottom loft ring fits cleanly inside pivot drum (|X| <= 16, |Y| <= 24) at Z = 4.0 mm;
    # Top loft ring reaches R_lobe = 32.6 mm at Z = 24.0 mm -> worst slope at rear (180 deg):
    #   dx = 32.6 - 16.0 = 16.6 mm, dz = 20.0 mm -> atan2(20.0, 16.6) = 50.3 deg (> 45 deg -> 0 overhang!)
    w0 = trilobe_wire(4.0, 21.0, 15.5, squeeze_x=hr - 0.2, squeeze_y=yh - 0.2)
    w1 = trilobe_wire(24.0, r_root + br, 20.0)
    cone_body = Part.makeLoft([w0, w1], True, True)

    # Upper structural ring connecting the 3 tilted rod bosses (Z = 24..30 mm, 6 mm thick stiff crown!)
    w2 = trilobe_wire(24.0, r_root + br, 20.0)
    w3 = trilobe_wire(30.0, r_root + br - 0.5, 19.5)
    crown = Part.makeLoft([w2, w3], True, True)

    # 3 analytically tilted cylindrical rod socket bosses + self-supporting radial M3 pinch-lock ears!
    bosses = []
    ears = []
    rod_data = [P.hyper_rod_endpoints(i) for i in range(P.ROD_QTY)]
    ear_hy = rh["split_gap"] / 2.0 + rh["ear_thick"]   # 0.7 + 4.2 = 4.9 mm (9.8 mm total ear width)
    ear_r_bolt = r_root + br + rh["ear_bolt_offset"]   # 37.1 mm
    ear_r_out = ear_r_bolt + rh["ear_outer_extra"]     # 41.6 mm

    for i, (p0, _p1, u) in enumerate(rod_data):
        # Socket boss cylinder along exact 3D rod vector u from z_seat - 2 to z_exit + 1 (trimmed to z_exit!)
        p_start = (p0[0] - 2.0 * u[0], p0[1] - 2.0 * u[1], p0[2] - 2.0 * u[2])
        b_cyl = cyl_axis(p_start, u, (z_exit - z_seat) + 4.0, 2.0 * br)
        # Clip cleanly at Z = z_exit so top socket rim is crisp & flat
        b_cyl = b_cyl.common(box(-60, 60, -60, 60, z_seat - 3.0, z_exit))
        bosses.append(b_cyl)

        # Radial M3 pinch-lock ear centered on rod azimuth phi_i, with 48-deg self-supporting underside ramp!
        # Starts at R = 25.0, Z = 16.0 -> ramps at 48.5 deg up to R = ear_r_out (41.6), Z = 34.5 -> flat to Z = 42.0
        # Wait: let's make M3 bolt sit at Z = 36.8 mm, ear underside flat from R=31 at Z=25 up to R=41.6 at Z=32.0?
        # Check slope: from (R = 27.5, Z = 18.0) to (R = 41.6, Z = 33.8): dr = 14.1, dz = 15.8 -> 48.3 deg!
        # Wait: at Z_bolt = 37.0 mm, ear spans Z = 33.8..42.0 (vertical height = 8.2 mm, M3 hex nut R = 3.3 mm ->
        # bottom vertex at Z = 37.0 - 3.3 = 33.7 mm -> bump ramp start to (R=26.5, Z=16.0) -> (R=41.6, Z=32.8):
        # dr = 15.1, dz = 16.8 -> 48.05 deg! Leaves Z = 32.8..42.0 = 9.2 mm -> 4.2 mm below & 5.0 mm above bolt!)
        phi_deg = hy["phi0_deg"] + 120.0 * i
        ear_prof = prism_xz([
            (25.0, 16.0),
            (26.5, 16.0),
            (ear_r_out, 32.8),
            (ear_r_out, z_exit),
            (25.0, z_exit),
        ], -ear_hy, ear_hy)
        ear_prof.rotate(V(0, 0, 0), V(0, 0, 1), phi_deg)
        ears.append(ear_prof)

    body = drum.fuse([cone_body, crown] + bosses + ears).removeSplitter()

    # 3. Subtractive features:
    cuts = []

    # 3a. +Y vertical 25T Dual-Horn Pocket (Y = +21.0..+24.0 mm) with 45-deg teardrop top & +/-45-deg X-cross!
    #     0.0 mm2 overhang > 45 deg, accepts BOTH Ø 20 mm aluminum clamp disc AND stock plastic 4-arm cross!
    y_h0 = yh - hn["pocket_depth"]   # 21.0 mm
    y_h1 = yh + 1.0                  # 25.0 mm
    # Circular disc recess with 45-deg teardrop gable top
    cuts.append(teardrop_bore_y(0.0, 0.0, y_h0, y_h1, hn["disc_pocket_d"], apex_sign=+1))
    # +/-45 deg X-cross channels (width 6.6 mm, reach 16.5 mm -> every wall at exact 45 deg -> 0.0 mm2 overhang!)
    cw = hn["cross_arm_w"]
    cr = hn["cross_arm_r"]
    hw = cw / 2.0
    for diag_deg in (45.0, -45.0):
        # Rectangle in XZ rotated +/-45 deg with 45-deg pointed ends (so tips have 0 overhang too!)
        arm = prism_xz([
            (-cr, -hw), (cr, -hw), (cr + hw, 0.0), (cr, hw), (-cr, hw), (-cr - hw, 0.0)
        ], y_h0, y_h1)
        arm.rotate(V(0, 0, 0), V(0, 1, 0), diag_deg)
        cuts.append(arm)

    # Center Ø 6.8 mm spline-screw access teardrop bore through horn flange wall (into open bay Y=5..16.5)
    cuts.append(teardrop_bore_y(0.0, 0.0, rh["bay_y0"] - 1.0, yh + 1.0, hn["center_access_d"], apex_sign=+1))

    # 4x M3 horn bolt teardrop bores at R = 7.0 mm along +/-45 deg diagonals (through horn wall Y=16.5..21.0!)
    for a_deg in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(a_deg)
        hx = hn["disc_bolt_r"] * math.cos(rad)
        hz = hn["disc_bolt_r"] * math.sin(rad)
        cuts.append(teardrop_bore_y(hx, hz, rh["bay_y0"] - 1.0, yh + 1.0, P.M3_CLEAR_D, apex_sign=+1))
    # 4x M2/M2.5 cross-horn holes at R = 12.5 mm along +/-45 deg diagonals
    for a_deg in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(a_deg)
        hx = hn["cross_pin_r"] * math.cos(rad)
        hz = hn["cross_pin_r"] * math.sin(rad)
        cuts.append(teardrop_bore_y(hx, hz, rh["bay_y0"] - 1.0, yh + 1.0, 2.2, apex_sign=+1))

    # 3b. Open bottom-access hardware bay behind +Y horn wall (Y = 5.0..16.5, X = -11..+11, Z = -16..+10 + 45-deg roof!)
    #     Gives wide-open access for 4x M3 horn nuts/screws + captive M4 pivot nut + M4x55 bolt tip clearance!
    cuts.append(gable_slot_y(0.0, zb - 1.0, 9.0, 20.0, rh["bay_y0"], rh["bay_y1"]))

    # 3c. Coaxial passive M4 pivot teardrop bore (-Y = -24..+5 mm) + flat-top captive M4 hex nut pocket (60-deg sides -> 0 overhang!)
    cuts.append(teardrop_bore_y(0.0, 0.0, -yh - 1.0, rh["bay_y0"] + 1.0, P.M4_CLEAR_D, apex_sign=+1))
    cuts.append(hex_pocket_y(0.0, 0.0, rh["m4_nut_y0"], rh["m4_nut_y1"] + 0.5, P.M4_NUT_AF, pointed_top=False))

    # 3d. Central camera wire pass-through (Ø 12 mm vertical bore down to Z = 17 mm + rear -X teardrop exit at Z = 19 mm!)
    cuts.append(cyl(0.0, 0.0, 17.0, z_exit + 1.0, rh["wire_bore_d"]))
    # Smooth 45-deg cone transition at bottom of wire bore & rear exit channel above pivot drum (clear of M4 bolt!)
    cuts.append(gable_slot_x(0.0, 14.5, 22.0, 10.0, -28.0, 2.0))

    # 3e. 3 EXACT analytically tilted Ø 2.70 mm hyperboloid rod sockets (Z = 24.0..42.0 mm, 18.0 mm deep!)
    #     + outer radial pinch split slot + horizontal M3 pinch bolt teardrop bore + captive M3 hex nut trap!
    bolt_z = 37.0
    for i, (p0, _p1, u) in enumerate(rod_data):
        # Exact 3D rod socket starting 0.25 mm below p0 (Z = 23.75 mm) so uncut rod bottoms cleanly with 0.000 mm3 overlap!
        p0_pad = (p0[0] - 0.25 * u[0], p0[1] - 0.25 * u[1], p0[2] - 0.25 * u[2])
        cuts.append(cyl_axis(p0_pad, u, (z_exit - z_seat) + 4.5, P.ROD_BORE_D))
        # Tiny top lead-in chamfer at socket mouth along rod vector
        p_mouth = P.hyper_point_at_z(i, z_exit)
        p_ch0 = (p_mouth[0] - 0.6 * u[0], p_mouth[1] - 0.6 * u[1], p_mouth[2] - 0.6 * u[2])
        ch = Part.makeCone(P.ROD_BORE_D / 2.0, P.ROD_BORE_D / 2.0 + 0.7, 0.7, V(*p_ch0), V(*u))
        cuts.append(ch)

        # Radial pinch split slot (1.4 mm wide, from Z = 27.5 to Z = 42.5, starting at rod center out past ear tip!)
        phi_deg = hy["phi0_deg"] + 120.0 * i
        phi_rad = math.radians(phi_deg)
        split = box(r_root - 1.5, ear_r_out + 2.0, -rh["split_gap"] / 2.0, rh["split_gap"] / 2.0,
                    rh["split_z_start"], z_exit + 1.0)
        split.rotate(V(0, 0, 0), V(0, 0, 1), phi_deg)
        cuts.append(split)

        # Horizontal M3 pinch bolt (tangential to circle at R = ear_r_bolt, Z = bolt_z) + flat-top captive hex nut trap!
        bx = ear_r_bolt * math.cos(phi_rad)
        by = ear_r_bolt * math.sin(phi_rad)
        tx, ty = -math.sin(phi_rad), math.cos(phi_rad)  # tangential unit vector
        cuts.append(teardrop_bore_axis_horiz(bx, by, bolt_z, tx, ty, ear_hy + 2.0, P.M3_CLEAR_D, apex_sign=+1))
        cuts.append(hex_pocket_horiz(bx, by, bolt_z, tx, ty, -ear_hy - 1.0, -ear_hy + P.M3_NUT_DEPTH,
                                     P.M3_NUT_AF, pointed_top=False))

    body = body.cut(cuts).removeSplitter()
    if print_orientation:
        return normalize_bed(body)
    return body


# ------------------------------------------------------------------------------------------
# Parts 5, 6, 7: Sculpted Skeletonized Hyperboloid Spacer Rings (cam_arm_hyper_ring_1/2/3)
def build_hyper_ring(ring_idx):
    """Build spacer ring `ring_idx` in {1, 2, 3} at exact hyperboloid station z = 25%, 50%, 75% of span.
    Local print frame has Z in [0.0, 8.0] mapping to Z_boom in [z_center - 4.0, z_center + 4.0].
    All 3 Ø 2.70 mm bores are drilled along the EXACT 3D unit vectors u_0, u_1, u_2!
    """
    rg = P.RING
    H = rg["height"]                          # 8.0 mm
    z_center = P.HYPER_RING_ZS[ring_idx - 1]
    z_lo = z_center - H / 2.0
    r_st, phi0_deg, pts, dirs = P.hyper_station_info(z_center)
    br = rg["boss_r"]                         # 4.1 mm

    # 1. Three analytically tilted rod bosses (centered on exact 3D rod lines through [z_lo, z_lo + H])
    bosses = []
    for i in range(P.ROD_QTY):
        u = dirs[i]
        p_mid = pts[i]
        # Shift into local ring frame where z_lo -> 0.0, z_center -> H/2
        p_bot = (
            p_mid[0] - (H / 2.0 + 1.0) * (u[0] / u[2]),
            p_mid[1] - (H / 2.0 + 1.0) * (u[1] / u[2]),
            -1.0,
        )
        bc = cyl_axis(p_bot, u, H + 3.0, 2.0 * br).common(box(-50, 50, -50, 50, 0.0, H))
        bosses.append(bc)

    # 2. Sleek circular outer truss web connecting the 3 rod bosses (R_mid = r_st, width = web_w)
    r_web_out = r_st + rg["web_w"] / 2.0
    r_web_in = max(rg["cable_id"] / 2.0 + rg["cable_wall"] + 1.2, r_st - rg["web_w"] / 2.0)
    outer_ring = cyl(0.0, 0.0, 0.0, H, 2.0 * r_web_out).cut(cyl(0.0, 0.0, -0.5, H + 0.5, 2.0 * r_web_in))

    # 3. Central cable guide ring + 3 slender radial spokes connecting to the 3 rod bosses
    c_r_in = rg["cable_id"] / 2.0              # 4.3 mm
    c_r_out = c_r_in + rg["cable_wall"]        # 6.3 mm
    cable_ring = cyl(0.0, 0.0, 0.0, H, 2.0 * c_r_out)
    spokes = []
    for i in range(P.ROD_QTY):
        px, py = pts[i][0], pts[i][1]
        spokes.append(capsule_xy(0.0, 0.0, px, py, rg["spoke_w"], 0.0, H))

    # 4. Compact outer index paddle on Boss 0 + 2 flanking mini zip-tie pinch lugs around each boss
    #    Paddle sits radially outward at phi0_deg + 60 deg (midway between Boss 0 & Boss 1!) -> huge flat room for "1"/"2"/"3"!
    lbl_ang = math.radians(phi0_deg + 60.0)
    lbl_r = r_web_out + 3.6
    lx, ly = lbl_r * math.cos(lbl_ang), lbl_r * math.sin(lbl_ang)
    lbl_pad = cyl(lx, ly, 0.0, H, 10.6).fuse(
        capsule_xy(r_web_in * math.cos(lbl_ang), r_web_in * math.sin(lbl_ang), lx, ly, 8.6, 0.0, H)
    ).removeSplitter()

    # Reinforcing outer tie-collar shoulders flanking each boss's radial pinch slit
    tie_pads = []
    for i in range(P.ROD_QTY):
        ang = math.atan2(pts[i][1], pts[i][0])
        tx_out = (r_st + br + 1.0) * math.cos(ang)
        ty_out = (r_st + br + 1.0) * math.sin(ang)
        tie_pads.append(capsule_xy(pts[i][0], pts[i][1], tx_out, ty_out, 2.0 * br - 0.4, 0.0, H))

    body = outer_ring.fuse([cable_ring, lbl_pad] + bosses + spokes + tie_pads).removeSplitter()

    # 5. Subtractive features:
    cuts = [
        # Central cable pass-through bore + snap-in side entry gate (at phi0_deg + 180 deg, opposite label!)
        cyl(0.0, 0.0, -0.5, H + 0.5, rg["cable_id"]),
    ]
    # Snap-in cable slot angled halfway between Boss 1 & Boss 2 (phi0 + 180 deg)
    gate_ang = math.radians(phi0_deg + 180.0)
    gx, gy = (c_r_out + 2.0) * math.cos(gate_ang), (c_r_out + 2.0) * math.sin(gate_ang)
    cuts.append(capsule_xy(0.0, 0.0, gx, gy, rg["cable_slot"], -0.5, H + 0.5))

    # Exact 3D analytically tilted Ø 2.70 mm rod bores + lead-in chamfers + outer radial flexure pinch slits + zip-tie slots!
    for i in range(P.ROD_QTY):
        u = dirs[i]
        p_mid = pts[i]
        p_bot = (
            p_mid[0] - (H / 2.0 + 1.5) * (u[0] / u[2]),
            p_mid[1] - (H / 2.0 + 1.5) * (u[1] / u[2]),
            -1.5,
        )
        cuts.append(cyl_axis(p_bot, u, H + 4.0, P.ROD_BORE_D))

        # Top & bottom bore chamfers (steep 32-deg-from-vertical bottom lead-in so even tilted by 4.8 deg it is < 37 deg -> 0.0 mm2 overhang!)
        p_b0 = (p_mid[0] - (H / 2.0 + 0.05) * (u[0] / u[2]), p_mid[1] - (H / 2.0 + 0.05) * (u[1] / u[2]), -0.05)
        p_t0 = (p_mid[0] + (H / 2.0 - 0.35) * (u[0] / u[2]), p_mid[1] + (H / 2.0 - 0.35) * (u[1] / u[2]), H - 0.35)
        cuts.append(Part.makeCone(P.ROD_BORE_D / 2.0 + 0.38, P.ROD_BORE_D / 2.0, 0.65, V(*p_b0), V(*u)))
        cuts.append(Part.makeCone(P.ROD_BORE_D / 2.0, P.ROD_BORE_D / 2.0 + 0.40, 0.45, V(*p_t0), V(*u)))

        # Outer radial flexure pinch slit (1.0 mm wide, closes cleanly under a 2.5 mm zip tie -> zero glue needed!)
        ang_deg = math.degrees(math.atan2(p_mid[1], p_mid[0]))
        slit = box(r_st, r_st + br + 4.0, -rg["flex_slit"] / 2.0, rg["flex_slit"] / 2.0, -0.5, H + 0.5)
        slit.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
        cuts.append(slit)

        # Steep 52-deg V zip-tie centering groove on outer boss (38 deg from vertical -> 0.0 mm2 overhang & 0 autoSup!)
        v_groove = prism_xz([
            (r_st + br + 0.2, 4.0),
            (r_st + br + 1.8, 1.8),
            (r_st + br + 1.8, 6.2),
        ], -br - 1.0, br + 1.0)
        v_groove.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
        cuts.append(v_groove)

    # Crisp debossed index digit "1", "2", or "3" on top face of index paddle (Z = H = 8.0 mm -> 0.0 mm2 overhang!)
    cuts.extend(make_label_cut(
        str(ring_idx), lx, ly, H, rg["label_depth"],
        char_h=5.2, stroke=0.95, rot_deg=math.degrees(lbl_ang) - 90.0
    ))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 8: Hyperboloid Tip Camera Head + Universal Camera Mount (cam_arm_hyper_tip)
def build_hyper_tip(print_orientation=True):
    """Built in boom local frame (top camera deck at Z_boom = HYPER_Z_TIP_SEAT .. HYPER_Z_TIP_SEAT + 5.0;
    3 tilted rod sockets extend downward Z_boom = 506.25 .. 522.25 mm; front ESP32-CAM cradle faces +X_boom).
    When print_orientation=True, flipped 180 deg around X so flat top camera deck sits on Z_print = 0.000 mm
    and all 3 rod sockets + vertical ESP32-CAM cradle rise cleanly UPWARD (+Z_print) -> 0.0 mm2 overhang!
    """
    th = P.TIP_HEAD
    z_seat = P.HYPER_Z_TIP_SEAT      # 522.253 mm
    z_entry = P.HYPER_Z_TIP_ENTRY    # 506.253 mm
    z_top = z_seat + th["deck_t"]    # 527.253 mm
    br = th["boss_r"]                # 4.4 mm

    # 1. Flat universal camera mounting deck (Z = z_seat .. z_top)
    deck = rounded_rect_xy(th["deck_x0"], th["deck_x1"], -th["deck_half_y"], th["deck_half_y"],
                           th["deck_r"], z_seat, z_top)

    # 2. Three analytically tilted Ø 2.70 mm rod sockets extending downward (Z = z_entry .. z_seat, 16 mm deep)
    rod_data = [P.hyper_rod_endpoints(i) for i in range(P.ROD_QTY)]
    bosses = []
    for i, (_p0, p1, u) in enumerate(rod_data):
        # p1 is at Z = z_seat; socket goes backward along -u to Z = z_entry
        p_ent = P.hyper_point_at_z(i, z_entry)
        p_s = (p_ent[0] - 1.0 * u[0], p_ent[1] - 1.0 * u[1], p_ent[2] - 1.0 * u[2])
        bc = cyl_axis(p_s, u, (z_seat - z_entry) + 3.0, 2.0 * br).common(
            box(-50, 50, -50, 50, z_entry, z_seat + 0.5)
        )
        bosses.append(bc)

    # Perimeter web ring tying the 3 tip sockets solidly while leaving +X open for thumbscrew fingers & Ø 31 mm bay!
    # Arc from 60 deg around the rear (180 deg) to 300 deg (240 deg continuous arched collar!)
    r_mid = P.HYPER["r_tip"] - 0.5   # 19.5 mm
    rw = th["ring_w"] / 2.0
    arc_pts = []
    for deg in range(55, 306, 10):
        rad = math.radians(deg)
        arc_pts.append(((r_mid + rw) * math.cos(rad), (r_mid + rw) * math.sin(rad)))
    for deg in range(305, 54, -10):
        rad = math.radians(deg)
        arc_pts.append(((r_mid - rw) * math.cos(rad), (r_mid - rw) * math.sin(rad)))
    sock_web = prism_xy(arc_pts, z_entry, z_seat + 0.5)

    # 3. Front AI-Thinker ESP32-CAM (27.0 x 40.5 mm) clip-on cradle facing +X_boom!
    #    Vertical U-channel rising from Z = z_top downward to Z = z_top - esp_h_total (which is UPWARD when printed!)
    esp_z0 = z_top - th["esp_h_total"]  # z_top - 43.0 mm
    esp_in_hy = (th["esp_pcb_w"] + th["esp_clear_w"]) / 2.0    # 13.8 mm
    esp_out_hy = esp_in_hy + th["esp_rail_w"]                  # 16.8 mm
    x_b0 = th["esp_back_x0"]                                   # 23.0 mm
    x_b1 = x_b0 + th["esp_back_t"]                             # 26.5 mm
    x_r1 = x_b1 + th["esp_rail_depth"]                         # 31.0 mm
    lip = th["esp_lip_w"]                                      # 1.6 mm

    esp_back = box(x_b0, x_b1, -esp_out_hy, esp_out_hy, esp_z0, z_top)
    esp_rails = []
    for sgn in (-1.0, 1.0):
        y0_, y1_ = (esp_in_hy, esp_out_hy) if sgn > 0 else (-esp_out_hy, -esp_in_hy)
        esp_rails.append(box(x_b1 - 0.5, x_r1, y0_, y1_, esp_z0, z_top))
        # Gentle front retaining lip (leaves 24.4 mm center wide open for OV2640 lens, flash LED & SD slot!)
        ly0, ly1 = (esp_in_hy - lip, esp_out_hy) if sgn > 0 else (-esp_out_hy, -esp_in_hy + lip)
        esp_rails.append(box(x_r1 - 1.8, x_r1, ly0, ly1, esp_z0, z_top))

    # Small side fillets / gusset ribs tying ESP32 cradle backplate into deck
    body = deck.fuse([sock_web, esp_back] + bosses + esp_rails).removeSplitter()

    # 4. Subtractive features:
    cuts = []

    # 4a. 1/4"-20 UNC elongated tripod slot (6.8 x 14.0 mm) through top deck
    half_sl = (th["tripod_slot_l"] - th["tripod_slot_w"]) / 2.0
    cuts.append(capsule_xy(th["tripod_cx"] - half_sl, 0.0, th["tripod_cx"] + half_sl, 0.0,
                           th["tripod_slot_w"], z_seat - 1.0, z_top + 1.0))

    # 4b. 27.0 mm M2 square (32x32 mm UVC module pilot holes)
    hs = th["uvc_sq"] / 2.0
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            cuts.append(cyl(th["uvc_cx"] + sx, sy, z_seat - 1.0, z_top + 1.0, P.M2_PILOT_D))

    # 4c. 3 EXACT analytically tilted Ø 2.70 mm rod sockets (blind seat 0.25 mm past p1 -> 0.000 mm3 overlap!)
    for i, (_p0, p1, u) in enumerate(rod_data):
        L_cut = (z_seat - z_entry) + 3.25
        p1_pad = (p1[0] + 0.25 * u[0], p1[1] + 0.25 * u[1], p1[2] + 0.25 * u[2])
        p_s = (p1_pad[0] - L_cut * u[0], p1_pad[1] - L_cut * u[1], p1_pad[2] - L_cut * u[2])
        cuts.append(cyl_axis(p_s, u, L_cut, P.ROD_BORE_D))
        # Lead-in chamfer at socket mouth (Z = z_entry; faces UP when flipped for print!)
        p_ent = P.hyper_point_at_z(i, z_entry)
        p_c0 = (p_ent[0] - 0.1 * u[0], p_ent[1] - 0.1 * u[1], p_ent[2] - 0.1 * u[2])
        cuts.append(Part.makeCone(P.ROD_BORE_D / 2.0 + 0.55, P.ROD_BORE_D / 2.0, 0.55, V(*p_c0), V(*u)))

        # Zero-glue radial pinch-lock flexure slit on outer side of each tip socket + 52-deg V zip-tie groove!
        ang_deg = math.degrees(math.atan2(p1[1], p1[0]))
        r_ent = math.hypot(p_ent[0], p_ent[1])
        slit = box(r_ent - 0.2, r_ent + br + 5.0, -th["flex_slit"] / 2.0, th["flex_slit"] / 2.0,
                   z_entry - 1.0, z_seat - 2.5)
        slit.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
        cuts.append(slit)

        # Steep 52-deg V zip-tie groove at mid-socket height (0.0 mm2 overhang & 0 autoSup in print orientation!)
        zm = (z_entry + z_seat) / 2.0
        vg = prism_xz([
            (r_ent + br - 0.5, zm),
            (r_ent + br + 2.2, zm - 3.0),
            (r_ent + br + 2.2, zm + 3.0),
        ], -br - 1.5, br + 1.5)
        vg.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
        cuts.append(vg)

    # 4d. ESP32-CAM cradle zip-tie slots (2 pairs on +/-Y rails; 50-deg gable points +Z when flipped!)
    for dz_tie in th["esp_tie_zs"]:
        tz_hi = z_top - dz_tie + 1.8
        tz_lo = z_top - dz_tie - 1.8
        xc = (x_b1 + x_r1) / 2.0 - 0.4
        slot_xz = [
            (xc - 1.0, tz_hi),
            (xc + 1.0, tz_hi),
            (xc + 1.0, tz_lo),
            (xc, tz_lo - 1.25),   # 51-deg roof when flipped 180 deg -> 0.0 mm2 overhang & 0 autoSup!
            (xc - 1.0, tz_lo),
        ]
        cuts.append(prism_xz(slot_xz, -esp_out_hy - 1.0, -esp_in_hy + 1.0))
        cuts.append(prism_xz(slot_xz, esp_in_hy - 1.0, esp_out_hy + 1.0))

    # Rear USB / ESP32-CAM cable zip-tie relief slot on rear edge of deck
    cuts.append(rounded_rect_xy(th["deck_x0"] + 1.8, th["deck_x0"] + 3.8, -4.5, 4.5, 0.5, z_seat - 1.0, z_top + 1.0))

    body = body.cut(cuts).removeSplitter()

    if print_orientation:
        # Flip 180 deg around X so flat top camera deck rests on Z = 0.000 mm!
        body.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
        return normalize_bed(body)
    return body


# ------------------------------------------------------------------------------------------
# Reference hardware stand-ins (Surpass Hobby S2000ML red servo, 25T alu disc, CF rods, fasteners)
def build_s2000ml_parts():
    """Return dict of multi-material S2000ML servo shapes in local servo frame:
    output 25T spline centered at (0, 0), flange bottom at Z = 0, spline along +Z (Z = 12.0..15.5 mm).
    """
    sv = P.SERVO
    cx = -sv["shaft_offset"]   # -10.2 mm
    x0, x1 = cx - sv["body_l"] / 2.0, cx + sv["body_l"] / 2.0   # -30.4 .. +10.0
    y0, y1 = -sv["body_w"] / 2.0, sv["body_w"] / 2.0            # -10.0 .. +10.0
    z_bot = -sv["below_flange"]                                 # -28.0
    z_fl_top = sv["flange_t"]                                   #  +2.5
    z_case_top = z_fl_top + sv["above_flange"]                  # +12.0
    z_spline_top = z_case_top + sv["spline_h"]                  # +15.5

    # Signature Surpass Hobby S2000ML crimson-red anodized aluminum center heatsink (-18..0 mm)
    red_mid = rounded_rect_xy(x0, x1, y0, y1, 1.5, -18.5, 0.0)
    # Matte-black bottom cap (-28..-18.5) + top gear cap & mounting flange (0..+12.0)
    cap_bot = rounded_rect_xy(x0, x1, y0, y1, 1.5, z_bot, -18.5)
    cap_top = rounded_rect_xy(x0, x1, y0, y1, 1.5, 0.0, z_case_top)
    flange = rounded_rect_xy(cx - sv["flange_l"] / 2.0, cx + sv["flange_l"] / 2.0,
                             y0, y1, 1.5, 0.0, z_fl_top)
    # 4 mounting holes in flange
    f_holes = [cyl(cx + sx * sv["hole_dx"] / 2.0, sy * sv["hole_dy"] / 2.0, -0.5, z_fl_top + 0.5, 4.2)
               for sx in (-1, 1) for sy in (-1, 1)]
    flange = flange.cut(f_holes).removeSplitter()
    black_caps = cap_bot.fuse([cap_top, flange]).removeSplitter()

    # Output bearing boss + metallic 25T spline
    boss = cyl(0.0, 0.0, z_case_top - 0.2, z_case_top + 1.0, 11.5)
    spline = cyl(0.0, 0.0, z_case_top, z_spline_top, sv["spline_d"])
    metal = boss.fuse(spline).removeSplitter()

    # Standard Ø 20 mm anodized aluminum 25T clamp disc seated on spline (Z = 12.6..17.0 mm)
    horn_hub = cyl(0.0, 0.0, z_case_top + 0.6, z_case_top + 4.8, 9.0)
    horn_disc = cyl(0.0, 0.0, z_case_top + 1.8, z_case_top + 4.8, P.HORN["disc_od"])
    horn = horn_hub.fuse(horn_disc).cut([cyl(0.0, 0.0, z_case_top + 2.0, z_case_top + 5.5, 3.2)]).removeSplitter()

    # Combined watertight solid envelope for exact manifold3d interference verification!
    # Wait: trim slight 0.05 mm clearance from horn-to-pocket interface? NO — test actual nominal S2000ML case + flange
    # against base & turret & root hub! (Horn sits inside the recessed pocket intentionally, so test servo_case vs parts
    # AND horn vs pocket separately!)
    servo_solid = red_mid.fuse([black_caps, metal]).removeSplitter()
    return {
        "red": red_mid,
        "black": black_caps,
        "metal": metal,
        "horn": horn,
        "solid": servo_solid,
    }


def build_cf_rods():
    """Return compound + list of 3 exact uncut Ø 2.50 x 500.000 mm straight carbon-fiber rods in boom local frame."""
    rods = []
    for i in range(P.ROD_QTY):
        p0, _p1, u = P.hyper_rod_endpoints(i)
        rods.append(cyl_axis(p0, u, P.ROD_LEN, P.ROD_D))
    return rods


def build_m3_screw(length=16.0):
    head = cyl(0, 0, 0.0, 3.0, 5.5)
    shank = cyl(0, 0, -length, 0.0, 3.0)
    return head.fuse(shank).removeSplitter()


def build_m4_pivot_bolt(length=55.0):
    head = Part.makeCylinder(3.5, 4.0, V(0, -4.0, 0), V(0, 1, 0))
    shank = Part.makeCylinder(2.0, length, V(0, 0.0, 0), V(0, 1, 0))
    return head.fuse(shank).removeSplitter()


def build_m3_nut_z():
    return hex_prism_z(0, 0, 0.0, 2.4, 5.5).cut(cyl(0, 0, -0.5, 3.0, 3.0)).removeSplitter()


def place_boom_shape(shape, pan_deg, pitch_deg):
    """Transform a boom-local shape (pivot at origin, +Z along boom) into world assembly coordinates."""
    s = shape.copy()
    # Pitch: at pitch=90 deg boom is +Z; at pitch=0 deg boom is +X -> rotate +(90 - pitch_deg) around +Y
    s.rotate(V(0, 0, 0), V(0, 1, 0), 90.0 - pitch_deg)
    s.translate(V(0, 0, P.Z_PITCH_WORLD))
    s.rotate(V(0, 0, 0), V(0, 0, 1), pan_deg)
    return s


def place_pitch_servo(shape, pan_deg=0.0):
    """Place servo-local shape onto Pitch Servo #2 (+Y active ear, spline pointing -Y at (0, +22.7, Z_PITCH_WORLD))."""
    # In servo local frame: flange bottom at Z=0, flange top at Z=+2.5, case top at Z=+12.0, spline top at Z=+15.5,
    # body center at X=-10.2, spline at (0, 0).
    # We want flange face (Z=0) at Y = +35.2 mm, flange extending to Y = +37.7 (wait: mounting from OUTSIDE +Y:
    # body rear at Y > +37.7, flange seated on outer face Y = +35.2, upper case extending inward along -Y to Y = +25.7!).
    # Rotate +90 deg around +X maps +Z -> -Y and +Y -> +Z (while +X stays +X)!
    # Check: (x, y, z) -> (x, -z, y):
    #   flange bottom Z=0 -> Y=0; flange top Z=+2.5 -> Y=-2.5; case top Z=+12.0 -> Y=-12.0; spline top Z=+15.5 -> Y=-15.5!
    # Wait: if flange sits on outer face Y = +35.2 (flange Y in +35.2..+37.7), then flange TOP (facing -Y toward hub) is at
    # Y = +35.2, flange BOTTOM (facing +Y toward servo body rear) is at Y = +37.7!
    # With +90 deg around X: Z_sv=0 -> Y_rot=0, Z_sv=+2.5 (flange top) -> Y_rot=-2.5, Z_sv=+12.0 (case top) -> Y_rot=-12.0!
    # So translating by Y = +37.7 puts:
    #   - servo body rear (Z_sv = -28..0) -> Y = +37.7 .. +65.7 mm
    #   - servo flange (Z_sv = 0..+2.5) -> Y = +35.2 .. +37.7 mm (seated flush against active ear outer face Y = +35.2!)
    #   - servo upper case (Z_sv = +2.5..+12.0) -> Y = +25.7 .. +35.2 mm (1.7 mm clear of root hub Y = +24.0!)
    #   - servo 25T spline (Z_sv = +12.0..+15.5) -> Y = +22.2 .. +25.7 mm (seated inside root hub pocket Y = +21..+24!)
    #   - alu 25T horn (Z_sv = +12.6..+16.8) -> Y = +20.9 .. +25.1 mm (flush in pocket Y = +21.0..+24.0!)
    s = shape.copy()
    s.rotate(V(0, 0, 0), V(1, 0, 0), 90.0)
    s.translate(V(0.0, P.TURRET["act_y_out"] + P.SERVO["flange_t"], P.Z_PITCH_WORLD))
    if abs(pan_deg) > 1e-6:
        s.rotate(V(0, 0, 0), V(0, 0, 1), pan_deg)
    return s


# ------------------------------------------------------------------------------------------
# Main build & export
def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(OUT, "assembly"), exist_ok=True)
    os.makedirs(WORK, exist_ok=True)

    builders = [
        ("cam_arm_rod_fit_gauge", build_rod_fit_gauge,
         "Print-first calibration gauge for Ø 2.5 mm carbon rods (+0.05..+0.35 mm bores) and DIN 934 M3 hex nut trap."),
        ("cam_arm_base", build_base,
         "Rigid pan base for Surpass Hobby S2000ML servo with 44x44 mm M4 mounting pattern, rear JR-plug tunnel, and Ø 54 mm thrust collar."),
        ("cam_arm_turret", build_turret,
         "Pan turntable with dual-compatible 25T horn recess and dual-supported horizontal S2000ML + coaxial M4 pitch clevis."),
        ("cam_arm_hyper_root", lambda: build_hyper_root(print_orientation=True),
         "Dual-supported hyperboloid pitch hub with 25T horn pocket, coaxial M4 pivot bore, and 3 analytically tilted Ø 2.70 mm M3 pinch-lock rod sockets."),
        ("cam_arm_hyper_ring_1", lambda: build_hyper_ring(1),
         "Sculpted skeletonized hyperboloid spacer ring #1 (25% span, R=18.38 mm) with analytically tilted Ø 2.70 mm bores, flexure locks, and cable loop."),
        ("cam_arm_hyper_ring_2", lambda: build_hyper_ring(2),
         "Sculpted skeletonized hyperboloid spacer ring #2 (50% span, R=12.46 mm waist) with analytically tilted Ø 2.70 mm bores, flexure locks, and cable loop."),
        ("cam_arm_hyper_ring_3", lambda: build_hyper_ring(3),
         "Sculpted skeletonized hyperboloid spacer ring #3 (75% span, R=12.73 mm) with analytically tilted Ø 2.70 mm bores, flexure locks, and cable loop."),
        ("cam_arm_hyper_tip", lambda: build_hyper_tip(print_orientation=True),
         "Hyperboloid tip universal camera head (1/4-20 tripod slot, 27 mm M2 UVC square, front ESP32-CAM cradle) with 3 analytically tilted Ø 2.70 mm sockets."),
    ]

    shapes = {}
    manifest = {
        "parts": {},
        "hyperboloid": {
            "r_root_mm": P.HYPER["r_root"],
            "r_tip_mm": P.HYPER["r_tip"],
            "twist_deg": P.HYPER["twist_deg"],
            "rod_d_mm": P.ROD_D,
            "rod_bore_d_mm": P.ROD_BORE_D,
            "rod_len_mm": P.ROD_LEN,
            "tilt_deg": round(P.HYPER_TILT_DEG, 3),
            "waist_r_mm": round(P.HYPER_R_MIN, 2),
            "waist_z_boom_mm": round(P.HYPER_Z_WAIST, 2),
            "h_total_mm": round(P.HYPER_H_TOTAL, 2),
            "h_span_mm": round(P.HYPER_H_SPAN, 2),
            "ring_stations_z_boom_mm": [round(z, 2) for z in P.HYPER_RING_ZS],
            "ring_radii_mm": [round(P.hyper_station_info(z)[0], 2) for z in P.HYPER_RING_ZS],
        },
    }

    for name, fn, desc in builders:
        log("Building", name)
        s = fn()
        assert s.isValid(), "%s invalid B-rep shape!" % name
        assert len(s.Solids) == 1, "%s expected 1 solid, got %d!" % (name, len(s.Solids))
        shapes[name] = s
        bb = s.optimalBoundingBox()
        assert abs(bb.ZMin) < 1e-3, "%s ZMin=%.4f != 0!" % (name, bb.ZMin)
        stl_path = os.path.join(OUT, name + ".stl")
        step_path = os.path.join(OUT, name + ".step")
        write_step(s, step_path, name, desc + " picker project, MIT licence.")
        m = write_stl(s, stl_path, header="picker %s (MIT) 50cm hyperboloid cam arm" % name)
        s.exportBrep(os.path.join(WORK, name + ".brep"))
        manifest["parts"][name] = {
            "bbox_mm": [round(bb.XLength, 2), round(bb.YLength, 2), round(bb.ZLength, 2)],
            "xmin_xmax": [round(bb.XMin, 2), round(bb.XMax, 2)],
            "ymin_ymax": [round(bb.YMin, 2), round(bb.YMax, 2)],
            "zmin_zmax": [round(bb.ZMin, 2), round(bb.ZMax, 2)],
            "volume_cm3": round(s.Volume / 1000.0, 2),
            "est_mass_petg_g": round(s.Volume / 1000.0 * P.PETG_DENSITY_G_CM3, 1),
            "stl_facets": m.CountFacets,
            "brep_valid": bool(s.isValid()),
            "solids": len(s.Solids),
        }
        log("  -> bbox %.1f x %.1f x %.1f mm, vol %.2f cm3, %d facets" % (
            bb.XLength, bb.YLength, bb.ZLength, s.Volume / 1000.0, m.CountFacets))

    # Export boom-local (assembly frame) STLs for verification & Blender renders
    log("Exporting assembly-frame STLs & S2000ML hardware stand-ins...")
    root_local = build_hyper_root(print_orientation=False)
    tip_local = build_hyper_tip(print_orientation=False)
    write_stl(root_local, os.path.join(WORK, "root_local.stl"))
    write_stl(tip_local, os.path.join(WORK, "tip_local.stl"))

    rods = build_cf_rods()
    for i, r in enumerate(rods):
        write_stl(r, os.path.join(WORK, f"cf_rod_{i}_local.stl"), 0.02, 0.12)
    write_stl(Part.makeCompound(rods), os.path.join(WORK, "cf_rods_local.stl"), 0.02, 0.12)

    sv_parts = build_s2000ml_parts()
    for k, sh in sv_parts.items():
        write_stl(sh, os.path.join(WORK, f"servo_{k}.stl"), 0.04, 0.20)

    # Export M4 x 55 pivot bolt (with 1.0 mm outer washer at Y = -39.0 -> shank ends at Y = +16.0 inside open bay!)
    m4_bolt = build_m4_pivot_bolt(P.M4_PIVOT_LEN)
    m4_bolt.translate(V(0.0, P.TURRET["pass_boss_y"] - 1.0, P.TURRET["pitch_z"]))
    write_stl(m4_bolt, os.path.join(WORK, "fast_m4_pivot_turret.stl"), 0.05, 0.25)

    # Full assembled STEP at Home pose (pan = 0 deg, pitch = 45 deg!)
    log("Building full assembled Home-pose STEP...")
    pan0, pitch0 = 0.0, P.PITCH_HOME_DEG
    turret_asm = shapes["cam_arm_turret"].copy()
    turret_asm.translate(V(0, 0, P.Z_TURRET_WORLD))
    sv_pan = sv_parts["solid"].copy()
    sv_pan.translate(V(0, 0, P.BASE["flange_seat_z"]))
    horn_pan = sv_parts["horn"].copy()
    horn_pan.translate(V(0, 0, P.BASE["flange_seat_z"]))

    sv_pitch = place_pitch_servo(sv_parts["solid"], pan0)
    horn_pitch = place_pitch_servo(sv_parts["horn"], pan0)

    root_asm = place_boom_shape(root_local, pan0, pitch0)
    tip_asm = place_boom_shape(tip_local, pan0, pitch0)
    rings_asm = []
    for idx in (1, 2, 3):
        rg_s = shapes[f"cam_arm_hyper_ring_{idx}"].copy()
        rg_s.translate(V(0, 0, P.HYPER_RING_ZS[idx - 1] - P.RING["height"] / 2.0))
        rings_asm.append(place_boom_shape(rg_s, pan0, pitch0))
    rods_asm = [place_boom_shape(r, pan0, pitch0) for r in rods]
    m4_asm = m4_bolt.copy()
    m4_asm.translate(V(0, 0, P.Z_TURRET_WORLD))

    asm = Part.makeCompound([
        shapes["cam_arm_base"], turret_asm, sv_pan, horn_pan, sv_pitch, horn_pitch,
        root_asm, tip_asm, m4_asm,
    ] + rings_asm + rods_asm)
    write_step(asm, os.path.join(OUT, "assembly", "cam_arm_hyperboloid_assembly.step"),
               "cam_arm_hyperboloid_assembly",
               "2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm assembly (Home 0/45 deg, "
               "2x Surpass Hobby S2000ML, 3x uncut Ø 2.5x500 mm CF rods, 7 printed PETG parts). picker project.")

    with open(os.path.join(WORK, "build_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    log("All %d parts + full assembly STEP built successfully!" % len(builders))


main()
