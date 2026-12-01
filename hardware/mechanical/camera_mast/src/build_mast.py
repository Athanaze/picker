"""Parametric FreeCAD builder for the modular 3K carbon-fiber camera mast kit.

Run with FreeCAD headless CLI:
    OUT=/path/to/camera_mast WORK=/tmp/mast_work freecadcmd build_mast.py

Writes (in print orientation, ZMin = 0, ready for slicing with zero supports):
    OUT/cf_mast_coupler.stl|.step
    OUT/cf_mast_spigot.stl|.step
    OUT/cf_mast_base.stl|.step
    OUT/cf_mast_camera_head.stl|.step
    OUT/cf_mast_camera_tilt_clamp.stl|.step
    OUT/cf_mast_camera_tilt_plate.stl|.step
    OUT/cf_mast_fit_gauge.stl|.step
    OUT/cf_mast_cable_clip.stl|.step
    OUT/assembly/cf_mast_assembly_2tube.step
and writes assembly-frame STLs + manifest JSON to WORK/ for Blender renders & automated checks.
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
WORK = os.environ.get("WORK", os.path.join("/tmp", "cf_mast_work"))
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
    """Horizontal circular bore along Y with a 45-deg teardrop roof (apex toward apex_sign * Z)."""
    r = d / 2.0
    c = Part.makeCylinder(r, y1 - y0, V(cx, y0, cz), V(0, 1, 0))
    s = r / math.sqrt(2.0)
    apex = r * math.sqrt(2.0)
    tri = prism_xz([
        (cx - s, cz + apex_sign * s),
        (cx + s, cz + apex_sign * s),
        (cx, cz + apex_sign * apex),
    ], y0, y1)
    # Overlap slightly into center so union is crisp
    core = prism_xz([
        (cx - s, cz),
        (cx + s, cz),
        (cx + s, cz + apex_sign * s),
        (cx - s, cz + apex_sign * s),
    ], y0, y1)
    return c.fuse([tri, core]).removeSplitter()


def hex_pocket_y(cx, cz, y0, y1, af):
    """Flat-top regular hexagon prism along Y (top flat is 3.3 mm bridge, sides 60 deg -> 0 supports)."""
    r = af / math.sqrt(3.0)
    pts = [(cx + r * math.cos(math.radians(a)), cz + r * math.sin(math.radians(a)))
           for a in (0, 60, 120, 180, 240, 300)]
    return prism_xz(pts, y0, y1)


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
# Shared split pinch-clamp body builder
def make_split_collar_solid(z0, z1, sleeve_r, ear_outer_x, ear_half_y, ear_dir=+1):
    """Outer unbored solid of cylindrical sleeve + pinch ears with smooth vertical fillets."""
    sleeve = cyl(0, 0, z0, z1, 2.0 * sleeve_r)
    if ear_dir > 0:
        ear_raw = rounded_rect_xy(0.0, ear_outer_x, -ear_half_y, ear_half_y, P.EAR_FILLET_R, z0, z1)
    else:
        ear_raw = rounded_rect_xy(-ear_outer_x, 0.0, -ear_half_y, ear_half_y, P.EAR_FILLET_R, z0, z1)
    body = sleeve.fuse(ear_raw).removeSplitter()
    # Add smooth concave root fillets at the 2 vertical edges where ear sides meet sleeve circle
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

    # Longitudinal pinch split slot
    if ear_dir > 0:
        cuts.append(box(0.0, ear_outer_x + 2.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, sz0, z1 + 1.0))
    else:
        cuts.append(box(-ear_outer_x - 2.0, 0.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, sz0, z1 + 1.0))

    # Horizontal M3 teardrop bores + captive DIN 934 hex nut traps
    bx = ear_dir * ear_bolt_x
    for bz in bolt_zs:
        cuts.append(teardrop_bore_y(bx, bz, -ear_half_y - 1.0, ear_half_y + 1.0, P.M3_CLEAR_D, apex_sign=+1))
        if nut_side < 0:
            cuts.append(hex_pocket_y(bx, bz, -ear_half_y - 1.0, -ear_half_y + P.M3_NUT_DEPTH, P.M3_NUT_AF))
        else:
            cuts.append(hex_pocket_y(bx, bz, ear_half_y - P.M3_NUT_DEPTH, ear_half_y + 1.0, P.M3_NUT_AF))

    return body.cut(cuts).removeSplitter()


# ------------------------------------------------------------------------------------------
# Part 1: Inline dual split-pinch coupler (cf_mast_coupler)
def build_coupler():
    H = P.COUPLER_TOTAL_H
    eng = P.COUPLER["engage"]
    stop_h = P.COUPLER["stop_h"]
    stop_d = P.COUPLER["stop_bore_d"]

    body = make_split_collar_solid(0.0, H, P.SLEEVE_R, P.EAR_OUTER_X, P.EAR_HALF_Y, ear_dir=+1)

    # Subtractive bores: lower socket (48-deg self-supporting taper into central stop -> 0 overhangs > 45 deg),
    # upper socket, full center pass-through bore, and split-side 120-deg relief so the
    # 240-deg back-arc stop ring never restricts split clamping!
    bevel_h = (P.CLAMP_BORE_D - stop_d) / 2.0 * 1.12  # 1.23 mm -> 48.2-deg slope (41.8 deg from vertical!)
    cuts = [
        cyl(0, 0, -0.5, eng, P.CLAMP_BORE_D),
        cone(0, 0, eng, eng + bevel_h, P.CLAMP_BORE_D, stop_d),
        cyl(0, 0, -0.5, H + 0.5, stop_d),
        cyl(0, 0, eng + stop_h, H + 0.5, P.CLAMP_BORE_D),
        # Lead-in chamfers on bottom & top mouths
        cone(0, 0, -0.01, P.RIM_CHAMFER, P.CLAMP_BORE_D + 2.0 * P.RIM_CHAMFER, P.CLAMP_BORE_D),
        cone(0, 0, H - P.RIM_CHAMFER, H + 0.01, P.CLAMP_BORE_D, P.CLAMP_BORE_D + 2.0 * P.RIM_CHAMFER),
    ]
    # Split-side 120-deg relief sector through the stop ring (-60 deg to +60 deg around +X)
    r_rel = P.BORE_R
    sector_pts = [(0.0, 0.0)]
    for deg in range(-60, 61, 10):
        rad = math.radians(deg)
        sector_pts.append((r_rel * math.cos(rad), r_rel * math.sin(rad)))
    cuts.append(prism_xy(sector_pts, eng - 0.1, eng + stop_h + 0.1))

    # Split slot + 4 M3 bolts & captive hex nuts
    cuts.append(box(0.0, P.EAR_OUTER_X + 2.0, -P.SPLIT_GAP / 2.0, P.SPLIT_GAP / 2.0, -0.5, H + 0.5))
    for bz in P.COUPLER["bolt_zs"]:
        cuts.append(teardrop_bore_y(P.EAR_BOLT_X, bz, -P.EAR_HALF_Y - 1.0, P.EAR_HALF_Y + 1.0, P.M3_CLEAR_D))
        cuts.append(hex_pocket_y(P.EAR_BOLT_X, bz, -P.EAR_HALF_Y - 1.0, -P.EAR_HALF_Y + P.M3_NUT_DEPTH, P.M3_NUT_AF))

    # Pure 45-deg V-chevron ear-decoupling notch at mid-height (0 supports, 0 overhangs > 45 deg)
    nz = P.COUPLER["notch_z"]
    nx0 = P.SLEEVE_R + 0.8
    nx1 = P.EAR_OUTER_X + 1.0
    dx_n = nx1 - nx0
    notch_poly = [
        (nx0, nz),
        (nx1, nz + dx_n),
        (nx1, nz - dx_n),
    ]
    cuts.append(prism_xz(notch_poly, -P.EAR_HALF_Y - 1.0, P.EAR_HALF_Y + 1.0))

    shape = body.cut(cuts).removeSplitter()
    return normalize_bed(shape)


# ------------------------------------------------------------------------------------------
# Part 1b: Optional horizontal-printed axial internal alignment spigot (cf_mast_spigot)
def build_spigot():
    od = P.SPIGOT["od"]
    id_ = P.SPIGOT["id"]
    L = P.SPIGOT["length"]
    ch = P.SPIGOT["chamfer"]
    r = od / 2.0
    ir = id_ / 2.0

    # Built vertically along Z first (tapered noses on both ends), then laid flat along +X
    s = cyl(0, 0, ch, L - ch, od).fuse([
        cone(0, 0, 0.0, ch, od - 2.0 * ch, od),
        cone(0, 0, L - ch, L, od, od - 2.0 * ch),
    ]).removeSplitter()
    s.rotate(V(0, 0, 0), V(0, 1, 0), 90.0)

    # Horizontal teardrop axial bore along X (45-deg roof -> 0 overhangs > 45 deg inside)
    bore_c = Part.makeCylinder(ir, L + 2.0, V(-1.0, 0, 0), V(1, 0, 0))
    sq = ir / math.sqrt(2.0)
    apex = ir * math.sqrt(2.0)
    w_tri = Part.makePolygon([V(-1, -sq, 0), V(-1, sq, 0), V(-1, sq, sq), V(-1, 0, apex), V(-1, -sq, sq), V(-1, -sq, 0)])
    bore_t = Part.Face(w_tri).extrude(V(L + 2.0, 0, 0))
    s = s.cut(bore_c.fuse(bore_t).removeSplitter()).removeSplitter()

    # Shave bottom chord at z = -0.68 * r so outer flank tangent is <= 43 deg from vertical -> 0 supports!
    z_cut = -0.68 * r
    s = s.cut(box(-2.0, L + 2.0, -r - 2.0, r + 2.0, -r - 2.0, z_cut)).removeSplitter()
    return normalize_bed(s)


# ------------------------------------------------------------------------------------------
# Part 2: Heavy-duty gusseted mast base mount (cf_mast_base)
def build_base():
    fw = P.BASE["flange_w"]
    ft = P.BASE["flange_t"]
    H = P.BASE_TOTAL_H
    sr = P.BORE_R + P.BASE["sleeve_wall"]          # 10.80 mm (OD 21.6 mm)
    ear_bolt_x = sr + P.EAR_BOLT_OFFSET            # 15.00 mm
    ear_outer_x = ear_bolt_x + 5.0                 # 20.00 mm

    flange = rounded_rect_xy(-fw / 2.0, fw / 2.0, -fw / 2.0, fw / 2.0, P.BASE["flange_r"], 0.0, ft)
    collar = make_split_collar_solid(0.0, H, sr, ear_outer_x, P.EAR_HALF_Y, ear_dir=+1)

    # 3 heavy triangular buttress gussets on solid back side (120, 180, 240 deg)
    gussets = []
    gt = P.BASE["gusset_thick"]
    r_out = P.BASE["gusset_outer_r"]
    z_top = P.BASE["gusset_top_z"]
    for ang in P.BASE["gusset_angles"]:
        # Gusset profile in local XZ, extruded +/- gt/2 in Y, then rotated around Z
        g = prism_xz([
            (sr - 2.5, ft - 1.0),
            (r_out, ft - 1.0),
            (r_out, ft + 3.0),
            (sr - 0.3, z_top),
            (sr - 2.5, z_top),
        ], -gt / 2.0, gt / 2.0)
        g.rotate(V(0, 0, 0), V(0, 0, 1), ang)
        gussets.append(g)

    body = flange.fuse([collar] + gussets).removeSplitter()

    # Cut socket bore (Z = seat_z..H), bottom drain/wire hole, split clamp (Z = split_start_z..H), bolts & hex nuts
    body = cut_clamp_features(
        body, 0.0, H, P.CLAMP_BORE_D, ear_outer_x, P.EAR_HALF_Y, ear_bolt_x,
        P.BASE["bolt_zs"], ear_dir=+1, split_z0=P.BASE["split_start_z"], nut_side=-1,
        bore_z0=P.BASE["seat_z"], bore_z1=H, chamfer_bottom=False, chamfer_top=True,
    )
    cuts = [cyl(0, 0, -0.5, P.BASE["seat_z"] + 0.5, P.BASE["drain_d"])]
    for hx, hy in P.BASE["mount_holes"]:
        cuts.append(cyl(hx, hy, -0.5, ft + 1.0, P.BASE["mount_hole_d"]))
    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 3: Rigid simulator-matched 48.43 deg camera head (cf_mast_camera_head)
def build_camera_head():
    H = P.CAM_HEAD["height"]
    pitch = math.radians(P.CAM_HEAD["pitch_deg"])
    w = P.CAM_HEAD["plate_w"]
    t = P.CAM_HEAD["plate_t"]
    cheek_t = P.CAM_HEAD["cheek_t"]

    # Plane geometry of the sloped top camera face:
    #   Top-rear edge at (x_top, Z = H), sloping down toward +X at angle `pitch` below horizontal.
    #   Down-slope unit vector u_s = (+cos(pitch), 0, -sin(pitch))
    #   Outward normal unit vector n_p = (+sin(pitch), 0, +cos(pitch))
    x_top = P.CAM_HEAD["plate_top_x"]
    x_bot = x_top + H / math.tan(pitch)          # ~55.48 mm at Z = 0
    dx_t = t / math.sin(pitch)                   # horizontal width of 5.0 mm slab (~6.68 mm)
    ux, uz = math.cos(pitch), -math.sin(pitch)
    nx, nz = math.sin(pitch), math.cos(pitch)

    # 1. Pass-through split pinch collar (ears on -X rear side)
    collar = make_split_collar_solid(0.0, H, P.SLEEVE_R, P.EAR_OUTER_X, P.EAR_HALF_Y, ear_dir=-1)

    # 2. Sloped 48.43 deg camera platform slab (trimmed cleanly at Z = 0 and Z = H)
    #    Its underside slopes at 41.57 deg from vertical (< 45 deg -> 0 supports!).
    plate_xz = [
        (x_top - dx_t, H),
        (x_top, H),
        (x_bot, 0.0),
        (x_bot - dx_t, 0.0),
    ]
    plate = prism_xz(plate_xz, -w / 2.0, w / 2.0)

    # 3. Two swept vertical side-cheek gussets joining the sleeve to the plate edges (Y = +/-14.5..+/-19.0)
    #    Built as vertical XY sweep intersected with the space below the sloped camera top face!
    #    Leaves a 29 mm wide open center bay underneath for a 1/4"-20 thumbscrew knob + fingers.
    under_plate = prism_xz([
        (-2.0, 0.0),
        (x_bot, 0.0),
        (x_top, H),
        (-2.0, H),
    ], -w / 2.0 - 1.0, w / 2.0 + 1.0)

    cheeks = []
    y_in = w / 2.0 - cheek_t  # 14.5 mm
    y_out = w / 2.0           # 19.0 mm
    for sgn in (-1.0, 1.0):
        # Swept wall from sleeve side (X=2, Y=sgn*7..10.3) out to plate side (X=18..x_bot, Y=sgn*14.5..19.0)
        poly = [
            (2.0, sgn * 6.5),
            (x_top - dx_t + 1.0, sgn * y_in),
            (x_bot - 1.0, sgn * y_in),
            (x_bot - 1.0, sgn * y_out),
            (x_top - dx_t, sgn * y_out),
            (2.0, sgn * (P.SLEEVE_R - 0.1)),
        ]
        if sgn < 0:
            poly = list(reversed(poly))
        cheek = prism_xy(poly, 0.0, H).common(under_plate)
        cheeks.append(cheek)

    # 4. Rear top steep (>52 deg) arch web connecting collar to top of sloped plate -> 0 overhangs > 45 deg!
    #    Slope from (X = 6.0, Z = 22.0) up to (X = 16.0, Z = 36.0) is atan2(14, 10) = 54.5 deg from horizontal
    top_web = prism_xz([
        (2.0, 22.0),
        (6.0, 22.0),
        (x_top - dx_t + 3.0, H - 3.5),
        (x_top, H),
        (2.0, H),
    ], -y_out, y_out).common(under_plate)
    # Trim top_web width smoothly to follow outer cheek boundary in XY so it never pokes out past the cheeks
    outer_env = prism_xy([
        (2.0, -(P.SLEEVE_R - 0.1)),
        (x_top - dx_t, -y_out),
        (x_bot + 1.0, -y_out),
        (x_bot + 1.0, y_out),
        (x_top - dx_t, y_out),
        (2.0, (P.SLEEVE_R - 0.1)),
    ], 0.0, H)
    top_web = top_web.common(outer_env)

    body = collar.fuse([plate, top_web] + cheeks).removeSplitter()

    # Cut clamp features on rear (-X) collar
    body = cut_clamp_features(
        body, 0.0, H, P.CLAMP_BORE_D, P.EAR_OUTER_X, P.EAR_HALF_Y, P.EAR_BOLT_X,
        P.CAM_HEAD["bolt_zs"], ear_dir=-1, split_z0=0.0, nut_side=-1,
    )

    # 5. Cut 1/4"-20 slotted camera mount + 27 mm M2 square (32x32 UVC module) perpendicular to sloped face
    slope_L = H / math.sin(pitch)  # 53.47 mm
    cx = x_top + (slope_L / 2.0) * ux
    cz = H + (slope_L / 2.0) * uz

    def plate_to_world(shape_local):
        """Map local frame (x=down-slope, y=width, z=normal out of plate) to world."""
        m = Matrix(
            ux, 0.0, nx, cx,
            0.0, 1.0, 0.0, 0.0,
            uz, 0.0, nz, cz,
            0.0, 0.0, 0.0, 1.0,
        )
        s = shape_local.copy()
        s.transformShape(m)
        return s

    # 1/4"-20 elongated slot (width 6.8 mm, length 14 mm along slope) with 45-deg chevron top end
    sw = P.TRIPOD_SLOT_W
    sr = sw / 2.0
    half_l = (P.TRIPOD_SLOT_L - sw) / 2.0
    slot_local = capsule_xy(-half_l, 0.0, half_l, 0.0, sw, -t - 4.0, 3.0)
    chev = prism_xy([
        (-half_l, -sr),
        (-half_l, sr),
        (-half_l - sr * 1.45, 0.0),
    ], -t - 4.0, 3.0)
    plate_cuts = [plate_to_world(slot_local.fuse(chev).removeSplitter())]

    # 4 x M2 pilot holes (27 mm square) for 32x32 mm WitMotion / UVC camera modules
    hs = P.UVC_M2_SQ / 2.0
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            plate_cuts.append(plate_to_world(cyl(sx, sy, -t - 3.0, 3.0, P.UVC_M2_PILOT_D)))

    # USB cable zip-tie pass-through slot on the left cheek (with 45-deg pointed roof -> 0 overhangs!)
    tw, th = P.CAM_HEAD["tie_slot"]
    tx0, tx1, tz0, tz1 = 11.0, 11.0 + tw, 12.0, 12.0 + th + 1.6
    tie_roof = prism_xz([
        (tx0, tz0),
        (tx1, tz0),
        (tx1, tz1),
        ((tx0 + tx1) / 2.0, tz1 + tw / 2.0),
        (tx0, tz1),
    ], y_in - 2.0, y_out + 2.0)
    plate_cuts.append(tie_roof)

    body = body.cut(plate_cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 4a: Adjustable 0-60 deg dual-M3 tilt clevis clamp (cf_mast_camera_tilt_clamp)
def build_tilt_clamp():
    H = P.TILT["clamp_h"]
    gap = P.TILT["ear_gap"]
    et = P.TILT["ear_t"]
    px, pz = P.TILT["pivot_xz"]
    lx, lz = P.TILT["lock_local_xz"]
    ro = P.TILT["ear_outer_r"]
    t_min = math.radians(P.TILT["tilt_min_deg"])
    t_max = math.radians(P.TILT["tilt_max_deg"])

    def lock_world(th):
        return (px + lx * math.cos(th) + lz * math.sin(th),
                pz - lx * math.sin(th) + lz * math.cos(th))

    collar = make_split_collar_solid(0.0, H, P.SLEEVE_R, P.EAR_OUTER_X, P.EAR_HALF_Y, ear_dir=-1)

    # Clevis ear silhouette in XZ:
    #   Sits flat on Z=0 from collar out to X=25.5, rises at 47 deg (43 deg from vertical -> 0 overhangs!)
    #   to clear a bulky Ø20 mm 1/4"-20 thumbscrew knob at 60 deg tilt, rounds over the 0-deg boss
    #   and pivot boss (27, 27), and sweeps back to the collar top.
    ax0, az0 = lock_world(t_min)            # (31.0, 13.6)
    ear_pts = [
        (2.0, 0.0),
        (25.5, 0.0),                        # flat bed base
        (ax0 + ro, (ax0 + ro - 25.5) * 1.08),  # (36.6, 12.0) -> 47.2-deg ramp (0 overhangs > 45 deg!)
        (ax0 + ro, az0),                    # (36.6, 13.6)
    ]
    # Round front-top of 0-deg boss up toward pivot boss
    for deg in range(0, 75, 10):
        rad = math.radians(deg)
        ear_pts.append((ax0 + ro * math.cos(rad), az0 + ro * math.sin(rad)))
    # Round pivot boss top from 0 deg to 110 deg
    for deg in range(0, 105, 10):
        rad = math.radians(deg)
        ear_pts.append((px + ro * math.cos(rad), pz + ro * math.sin(rad)))
    ear_pts.append((2.0, pz + ro))

    ears = []
    for y0, y1 in ((gap / 2.0, gap / 2.0 + et), (-gap / 2.0 - et, -gap / 2.0)):
        ears.append(prism_xz(ear_pts, y0, y1))

    body = collar.fuse(ears).removeSplitter()
    body = cut_clamp_features(
        body, 0.0, H, P.CLAMP_BORE_D, P.EAR_OUTER_X, P.EAR_HALF_Y, P.EAR_BOLT_X,
        P.TILT["clamp_bolt_zs"], ear_dir=-1, split_z0=0.0, nut_side=-1,
    )

    y_span = gap / 2.0 + et + 1.0
    cuts = [
        # Pivot M3 teardrop bore + captive hex nut pocket on outer -Y ear
        teardrop_bore_y(px, pz, -y_span, y_span, P.M3_CLEAR_D, apex_sign=+1),
        hex_pocket_y(px, pz, -gap / 2.0 - et - 1.0, -gap / 2.0 - et + P.M3_NUT_DEPTH, P.M3_NUT_AF),
    ]

    # Curved below-pivot arc-lock slot (3.5 mm wide along R=13.98 mm from 0 deg to 60 deg)
    sw = P.TILT["arc_slot_w"]
    arc_r = P.TILT["arc_r"]
    r_in = arc_r - sw / 2.0
    r_out = arc_r + sw / 2.0
    a0 = math.atan2(lz, lx)  # angle of lock point at 0 deg (~ -73.4 deg)
    n_seg = 24
    outer_arc, inner_arc = [], []
    for i in range(n_seg + 1):
        ang = a0 - (t_max - t_min) * i / n_seg
        outer_arc.append((px + r_out * math.cos(ang), pz + r_out * math.sin(ang)))
        inner_arc.append((px + r_in * math.cos(ang), pz + r_in * math.sin(ang)))
    arc_slot = prism_xz(outer_arc + list(reversed(inner_arc)), -y_span, y_span)
    c0 = teardrop_bore_y(ax0, az0, -y_span, y_span, sw, apex_sign=+1)
    ax1, az1 = lock_world(t_max)
    c1 = teardrop_bore_y(ax1, az1, -y_span, y_span, sw, apex_sign=+1)
    cuts.append(arc_slot.fuse([c0, c1]).removeSplitter())

    # Subtle visual 48.4-deg simulator index tick on both outer ear faces
    sim_ang = a0 - math.radians(P.SIM_PITCH_DOWN_DEG)
    tx0, tz0 = px + (arc_r + 2.4) * math.cos(sim_ang), pz + (arc_r + 2.4) * math.sin(sim_ang)
    tx1, tz1 = px + (arc_r + ro + 1.0) * math.cos(sim_ang), pz + (arc_r + ro + 1.0) * math.sin(sim_ang)
    dx, dz = tx1 - tx0, tz1 - tz0
    L = math.hypot(dx, dz)
    nx, nz = -dz / L * 0.55, dx / L * 0.55
    tick_xz = [(tx0 + nx, tz0 + nz), (tx1 + nx, tz1 + nz), (tx1 - nx, tz1 - nz), (tx0 - nx, tz0 - nz)]
    cuts.append(prism_xz(tick_xz, gap / 2.0 + et - 0.8, gap / 2.0 + et + 0.5))
    cuts.append(prism_xz(tick_xz, -gap / 2.0 - et - 0.5, -gap / 2.0 - et + 0.8))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 4b: Adjustable tilt camera plate (cf_mast_camera_tilt_plate)
def build_tilt_plate(print_orientation=True):
    """Built in local assembly frame (pivot at (0,0,0), top face at Z=+12.5), optionally flipped
    flat onto the build plate (top face on Z=0, clevis tongue pointing +Z) for zero-support printing."""
    tw = P.TILT["tongue_w"]
    x0, x1 = P.TILT["plate_x0"], P.TILT["plate_x1"]
    zb = P.TILT["plate_z_bot"]
    zt = zb + P.TILT["plate_t"]
    pw = P.CAM_PLATE_W
    lx, lz = P.TILT["lock_local_xz"]

    # Flat camera platform with R=3 mm rounded corners
    plat = rounded_rect_xy(x0, x1, -pw / 2.0, pw / 2.0, 3.0, zb, zt)

    # Central clevis tongue: wraps pivot (0,0) and below-pivot lock boss (lx, lz) = (+4.0, -13.4)
    # Every slope in flipped print orientation (top face on Z=0, tongue pointing +Z) is >= 60 deg -> 0 supports!
    r_b = 5.4
    tongue = prism_xz([
        (-r_b, 0.0),
        (-r_b, zb + 0.5),
        (lx + r_b + 3.5, zb + 0.5),   # subtle fillet base into platform (clear of thumbscrew at X=28!)
        (lx + r_b, 0.0),
        (lx + r_b, lz),
        (lx - r_b, lz),
    ], -tw / 2.0, tw / 2.0)
    c_piv = Part.makeCylinder(r_b, tw, V(0.0, -tw / 2.0, 0.0), V(0, 1, 0))
    c_lck = Part.makeCylinder(r_b, tw, V(lx, -tw / 2.0, lz), V(0, 1, 0))
    tongue = tongue.fuse([c_piv, c_lck]).removeSplitter()

    body = plat.fuse(tongue).removeSplitter()

    # Horizontal M3 pivot & lock bores: teardrop apex points toward -Z in local frame
    # so when flipped 180 deg onto the bed for printing, the teardrop apex points straight UP (+Z)!
    cuts = [
        teardrop_bore_y(0.0, 0.0, -tw / 2.0 - 1.0, tw / 2.0 + 1.0, P.M3_CLEAR_D, apex_sign=-1),
        teardrop_bore_y(lx, lz, -tw / 2.0 - 1.0, tw / 2.0 + 1.0, P.M3_CLEAR_D, apex_sign=-1),
    ]

    # 1/4"-20 mounting slot in cantilevered front half (X=22..34, >10 mm clear of tongue & clevis ears!)
    scx = P.TILT["slot_center_x"]
    half_s = (12.0 - P.TRIPOD_SLOT_W) / 2.0
    cuts.append(capsule_xy(scx - half_s, 0.0, scx + half_s, 0.0, P.TRIPOD_SLOT_W, zb - 1.0, zt + 1.0))

    # 4 x M2 pilot holes on 27 mm square for 32x32 mm UVC modules
    ux = P.TILT["uvc_center_x"]
    hs = P.UVC_M2_SQ / 2.0
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            cuts.append(cyl(ux + sx, sy, zb - 1.0, zt + 1.0, P.UVC_M2_PILOT_D))

    body = body.cut(cuts).removeSplitter()

    if print_orientation:
        body.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
        return normalize_bed(body)
    return body


# ------------------------------------------------------------------------------------------
# Part 5: Fast calibration fit gauge (cf_mast_fit_gauge) with crisp vector-stroke labels
_FONT_SEGS = {
    "0": [((0, 0), (1, 0)), ((1, 0), (1, 2)), ((1, 2), (0, 2)), ((0, 2), (0, 0))],
    "1": [((0.6, 0), (0.6, 2))],
    "2": [((0, 2), (1, 2)), ((1, 2), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0)), ((0, 0), (1, 0))],
    "3": [((0, 2), (1, 2)), ((1, 2), (1, 0)), ((0, 1), (1, 1)), ((0, 0), (1, 0))],
    "5": [((1, 2), (0, 2)), ((0, 2), (0, 1)), ((0, 1), (1, 1)), ((1, 1), (1, 0)), ((1, 0), (0, 0))],
    "6": [((1, 2), (0, 2)), ((0, 2), (0, 0)), ((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1))],
    "8": [((0, 0), (1, 0)), ((1, 0), (1, 2)), ((1, 2), (0, 2)), ((0, 2), (0, 0)), ((0, 1), (1, 1))],
    "+": [((0.5, 0.4), (0.5, 1.6)), ((0.0, 1.0), (1.0, 1.0))],
    "-": [((0.1, 1.0), (0.9, 1.0))],
    ".": [((0.45, 0.0), (0.55, 0.0))],
}


def make_label_cut(text, cx, cy, z_top, depth, char_h=5.2, stroke=0.95):
    """Build deterministic debossed vector-stroke text solids (zero external font dependency)."""
    char_w = char_h * 0.50
    step = char_w + stroke * 1.45
    total_w = len(text) * step - stroke * 1.45
    x_start = cx - total_w / 2.0
    y_start = cy - char_h / 2.0
    parts = []
    for idx, ch in enumerate(text):
        ox = x_start + idx * step
        for (ax, ay), (bx, by) in _FONT_SEGS.get(ch, []):
            p0x, p0y = ox + ax * char_w, y_start + ay * (char_h / 2.0)
            p1x, p1y = ox + bx * char_w, y_start + by * (char_h / 2.0)
            parts.append(capsule_xy(p0x, p0y, p1x, p1y, stroke, z_top - depth, z_top + 0.5))
    return parts


def build_fit_gauge():
    fg = P.FIT_GAUGE
    steps = fg["od_steps"]
    pegs = fg["id_pegs"]
    bh = fg["bar_h"]
    bw = fg["bar_w"]
    by = fg["bore_y"]
    ly = fg["label_y"]
    px = fg["pitch_x"]
    ppx = fg["peg_pitch_x"]

    bore_xs = [12.0 + i * px for i in range(len(steps))]        # 12.0, 31.5, 51.0, 70.5
    peg_xs = [bore_xs[-1] + 19.0 + i * ppx for i in range(len(pegs))]  # 89.5, 105.5
    bar_len = peg_xs[-1] + 10.5                                 # 116.0 mm

    bar = rounded_rect_xy(0.0, bar_len, -bw / 2.0, bw / 2.0, 4.5, 0.0, bh)

    # Add 2 hollow vertical ID spigot test pegs with 0.8 mm lead-in chamfers (fast print!)
    peg_solids = []
    for x, d in zip(peg_xs, pegs):
        ph = fg["peg_h"]
        ch = 0.8
        p = cyl(x, by, bh - 0.5, bh + ph - ch, d).fuse(
            cone(x, by, bh + ph - ch, bh + ph, d, d - 2.0 * ch)
        ).removeSplitter()
        peg_solids.append(p)
    body = bar.fuse(peg_solids).removeSplitter()

    # Cut 4 calibrated OD test bores + chamfers + crisp debossed labels + hollow peg bores
    cuts = []
    for x, clr in zip(bore_xs, steps):
        d = P.TUBE_OD + clr
        cuts.append(cyl(x, by, -0.5, bh + 0.5, d))
        cuts.append(cone(x, by, -0.01, 0.45, d + 0.9, d))
        cuts.append(cone(x, by, bh - 0.45, bh + 0.01, d, d + 0.9))
        lbl = "+%02d" % int(round(clr * 100))
        cuts.extend(make_label_cut(lbl, x, ly, bh, fg["label_depth"], char_h=4.0, stroke=0.82))

    # Labels for the two ID pegs ("-35" = 11.65 mm, "-20" = 11.80 mm) + hollow bore
    for x, d in zip(peg_xs, pegs):
        cuts.append(cyl(x, by, -0.5, bh + fg["peg_h"] + 0.5, fg["peg_bore_d"]))
        diff = int(round((P.TUBE_ID - d) * 100))
        cuts.extend(make_label_cut("-%02d" % diff, x, ly, bh, fg["label_depth"], char_h=4.0, stroke=0.82))

    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Part 6: Snap-on USB cable routing clip (cf_mast_cable_clip)
def build_cable_clip():
    cc = P.CABLE_CLIP
    H = cc["height"]
    ri = cc["bore_d"] / 2.0               # 6.95 mm
    ro = ri + cc["wall"]                  # 9.35 mm
    half_open = (360.0 - cc["wrap_deg"]) / 2.0   # 57.5 deg opening on +X

    # Main C-clip ring with smooth rounded flared lead-in lips
    ring = cyl(0, 0, 0.0, H, 2.0 * ro)
    # Build cable-holder housing on -X side
    cr_i = cc["cable_d"] / 2.0            # 2.60 mm
    cr_o = cr_i + cc["cable_wall"]        # 4.80 mm
    bridge_len = 5.4                      # bridge for optional zip-tie slot
    cab_cx = -(ro + bridge_len + cr_i - 1.2)
    bridge = box(cab_cx, -ri + 1.0, -cr_o, cr_o, 0.0, H)
    cab_ring = cyl(cab_cx, 0.0, 0.0, H, 2.0 * cr_o)

    # Flared lip pads at the two C-clip opening tips so it snaps on smoothly without scratching CF
    lips = []
    for sgn in (-1.0, 1.0):
        ang = math.radians(sgn * half_open)
        rm = (ri + ro) / 2.0
        tx, ty = rm * math.cos(ang), rm * math.sin(ang)
        # Outward flare bead
        fx = tx + 1.4 * math.cos(ang + sgn * 0.55)
        fy = ty + 1.4 * math.sin(ang + sgn * 0.55)
        lips.append(capsule_xy(tx, ty, fx, fy, cc["wall"], 0.0, H))

    body = ring.fuse([bridge, cab_ring] + lips).removeSplitter()

    # Cut tube bore + opening sector + cable channel + side cable snap gate + zip-tie slot
    sec_pts = [(0.0, 0.0)]
    steps = 16
    for i in range(steps + 1):
        ang = math.radians(-half_open + (2.0 * half_open) * i / steps)
        sec_pts.append((25.0 * math.cos(ang), 25.0 * math.sin(ang)))

    tw, th = cc["tie_slot"]
    tie_x = -(ro + bridge_len / 2.0 - 0.5)
    cuts = [
        cyl(0, 0, -0.5, H + 0.5, cc["bore_d"]),
        prism_xy(sec_pts, -0.5, H + 0.5),
        cyl(cab_cx, 0.0, -0.5, H + 0.5, cc["cable_d"]),
        # Side snap-entry slot into cable hook (on +Y side, width cable_slot)
        box(cab_cx - cc["cable_slot"] / 2.0, cab_cx + cc["cable_slot"] / 2.0, 0.0, cr_o + 2.0, -0.5, H + 0.5),
        # Flared chamfered entry mouth on cable slot
        prism_xy([
            (cab_cx - cc["cable_slot"] / 2.0, cr_o - 1.2),
            (cab_cx + cc["cable_slot"] / 2.0, cr_o - 1.2),
            (cab_cx + cc["cable_slot"] / 2.0 + 1.4, cr_o + 0.8),
            (cab_cx - cc["cable_slot"] / 2.0 - 1.4, cr_o + 0.8),
        ], -0.5, H + 0.5),
        # Optional vertical zip-tie pass-through slot through bridge
        rounded_rect_xy(tie_x - th / 2.0, tie_x + th / 2.0, -tw / 2.0, tw / 2.0, 0.4, -0.5, H + 0.5),
    ]
    body = body.cut(cuts).removeSplitter()
    return normalize_bed(body)


# ------------------------------------------------------------------------------------------
# Reference hardware stand-ins for assembly STEP & Blender studio renders
def build_m3_screw(length=16.0):
    """ISO 4762 M3 socket-head cap screw along +Y (head at Y=0..3, shank along -Y)."""
    head = Part.makeCylinder(2.75, 3.0, V(0, 0, 0), V(0, 1, 0))
    shank = Part.makeCylinder(1.5, length, V(0, -length, 0), V(0, 1, 0))
    return head.fuse(shank).removeSplitter()


def build_m3_nut():
    """DIN 934 M3 hex nut (5.5 AF x 2.4 mm thick) along Y."""
    return hex_pocket_y(0.0, 0.0, 0.0, 2.4, 5.5).cut(
        Part.makeCylinder(1.5, 4.0, V(0, -1.0, 0), V(0, 1, 0))
    ).removeSplitter()


def build_cf_tube(length=P.TUBE_LEN):
    return cyl(0, 0, 0.0, length, P.TUBE_OD).cut(cyl(0, 0, -0.5, length + 0.5, P.TUBE_ID)).removeSplitter()


def make_fasteners_for_clamp(bolt_zs, ear_bolt_x, ear_half_y, ear_dir=+1, screw_len=P.M3_SCREW_LEN):
    screws, nuts = [], []
    bx = ear_dir * ear_bolt_x
    for bz in bolt_zs:
        sc = build_m3_screw(screw_len)
        sc.translate(V(bx, ear_half_y, bz))
        screws.append(sc)
        nu = build_m3_nut()
        nu.translate(V(bx, -ear_half_y + 0.2, bz))
        nuts.append(nu)
    return Part.makeCompound(screws), Part.makeCompound(nuts)


# ------------------------------------------------------------------------------------------
# Main build & export
def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(OUT, "assembly"), exist_ok=True)
    os.makedirs(WORK, exist_ok=True)

    builders = [
        ("cf_mast_coupler", build_coupler,
         "Inline dual split-pinch carbon-fiber mast coupler for 14x12 mm 3K CF tubes (40 mm/side engagement)."),
        ("cf_mast_spigot", build_spigot,
         "Optional horizontally printed axial internal alignment spigot (OD 11.65 x 64 mm) for 14x12 mm CF tubes."),
        ("cf_mast_base", build_base,
         "Heavy-duty gusseted 62x62 mm flanged mast base mount for 14 mm CF tube (deck, bench, or 2020 extrusion)."),
        ("cf_mast_camera_head", build_camera_head,
         "Rigid 48.4-deg simulator-matched mast camera head with 1/4-20 tripod slot and 27 mm M2 UVC pattern."),
        ("cf_mast_camera_tilt_clamp", build_tilt_clamp,
         "Adjustable 0-60 deg dual-M3 locking tilt clevis clamp for 14 mm CF camera mast."),
        ("cf_mast_camera_tilt_plate", lambda: build_tilt_plate(print_orientation=True),
         "Adjustable tilt clevis camera plate with 1/4-20 tripod slot and 27 mm M2 UVC pattern (print orientation)."),
        ("cf_mast_fit_gauge", build_fit_gauge,
         "Fast calibration fit gauge (+0.05..+0.35 mm OD bores and 11.65/11.80 mm ID spigot pegs) for 14x12 mm CF tubes."),
        ("cf_mast_cable_clip", build_cable_clip,
         "Snap-on 14 mm carbon-fiber tube USB cable routing clip with optional zip-tie slot."),
    ]

    shapes = {}
    manifest = {"parts": {}, "mast_stacks": P.mast_stack_summary(), "sim_pitch_deg": round(P.SIM_PITCH_DOWN_DEG, 2)}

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
        m = write_stl(s, stl_path, header="picker %s (MIT) 14x12mm CF camera mast" % name)
        s.exportBrep(os.path.join(WORK, name + ".brep"))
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

    # Also export tilt_plate in assembly-local frame (pivot at origin, top at Z=+10) for sweep verification & renders
    tilt_plate_local = build_tilt_plate(print_orientation=False)
    tilt_plate_local.exportBrep(os.path.join(WORK, "tilt_plate_local.brep"))
    write_stl(tilt_plate_local, os.path.join(WORK, "tilt_plate_local.stl"))

    # Export fastener stand-ins for Blender studio renders
    sr_base = P.BORE_R + P.BASE["sleeve_wall"]
    fast_base_sc, fast_base_nu = make_fasteners_for_clamp(P.BASE["bolt_zs"], sr_base + P.EAR_BOLT_OFFSET, P.EAR_HALF_Y, +1)
    fast_coup_sc, fast_coup_nu = make_fasteners_for_clamp(P.COUPLER["bolt_zs"], P.EAR_BOLT_X, P.EAR_HALF_Y, +1)
    fast_head_sc, fast_head_nu = make_fasteners_for_clamp(P.CAM_HEAD["bolt_zs"], P.EAR_BOLT_X, P.EAR_HALF_Y, -1)
    fast_tilt_sc, fast_tilt_nu = make_fasteners_for_clamp(P.TILT["clamp_bolt_zs"], P.EAR_BOLT_X, P.EAR_HALF_Y, -1)
    write_stl(fast_base_sc, os.path.join(WORK, "fast_base_screws.stl"), 0.05, 0.25)
    write_stl(fast_base_nu, os.path.join(WORK, "fast_base_nuts.stl"), 0.05, 0.25)
    write_stl(fast_coup_sc, os.path.join(WORK, "fast_coupler_screws.stl"), 0.05, 0.25)
    write_stl(fast_coup_nu, os.path.join(WORK, "fast_coupler_nuts.stl"), 0.05, 0.25)
    write_stl(fast_head_sc, os.path.join(WORK, "fast_head_screws.stl"), 0.05, 0.25)
    write_stl(fast_head_nu, os.path.join(WORK, "fast_head_nuts.stl"), 0.05, 0.25)
    write_stl(fast_tilt_sc, os.path.join(WORK, "fast_tilt_screws.stl"), 0.05, 0.25)
    write_stl(fast_tilt_nu, os.path.join(WORK, "fast_tilt_nuts.stl"), 0.05, 0.25)

    # Clevis pivot & arc-lock M3x25 bolts at 48.43 deg
    px, pz = P.TILT["pivot_xz"]
    lx, lz = P.TILT["lock_local_xz"]
    sim_th = math.radians(P.SIM_PITCH_DOWN_DEG)
    ear_outer_y = P.TILT["ear_gap"] / 2.0 + P.TILT["ear_t"]
    clevis_sc, clevis_nu = [], []
    lock_x = px + lx * math.cos(sim_th) + lz * math.sin(sim_th)
    lock_z = pz - lx * math.sin(sim_th) + lz * math.cos(sim_th)
    for cx_, cz_ in ((px, pz), (lock_x, lock_z)):
        sc = build_m3_screw(P.TILT["clevis_bolt_len"])
        sc.translate(V(cx_, ear_outer_y, cz_))
        clevis_sc.append(sc)
        nu = build_m3_nut()
        nu.translate(V(cx_, -ear_outer_y + 0.2, cz_))
        clevis_nu.append(nu)
    write_stl(Part.makeCompound(clevis_sc), os.path.join(WORK, "fast_clevis_screws.stl"), 0.05, 0.25)
    write_stl(Part.makeCompound(clevis_nu), os.path.join(WORK, "fast_clevis_nuts.stl"), 0.05, 0.25)

    # Full 2-tube coupled mast assembly STEP (Z = 0 to ~1012 mm tube top, head positioned at 935 mm AgriPup-Q12 target)
    log("Building 2-tube coupled assembly STEP...")
    z_t1 = P.BASE["seat_z"]                                # 8.0
    z_coup = z_t1 + P.TUBE_LEN - P.COUPLER["engage"]       # 468.0
    z_t2 = z_t1 + P.TUBE_LEN + P.COUPLER["stop_h"]         # 512.0
    z_head = 915.0 - P.CAM_HEAD["height"] / 2.0            # 895.0 (lens center ~916-935 mm)

    t1 = build_cf_tube(P.TUBE_LEN)
    t1.translate(V(0, 0, z_t1))
    t2 = build_cf_tube(P.TUBE_LEN)
    t2.translate(V(0, 0, z_t2))
    coup_a = shapes["cf_mast_coupler"].copy()
    coup_a.translate(V(0, 0, z_coup))
    spig_a = build_spigot()
    # Stand spigot upright coaxially across the coupler joint (Z = 478..542)
    spig_v = cyl(0, 0, P.SPIGOT["chamfer"], P.SPIGOT["length"] - P.SPIGOT["chamfer"], P.SPIGOT["od"]).fuse([
        cone(0, 0, 0.0, P.SPIGOT["chamfer"], P.SPIGOT["od"] - 2.0 * P.SPIGOT["chamfer"], P.SPIGOT["od"]),
        cone(0, 0, P.SPIGOT["length"] - P.SPIGOT["chamfer"], P.SPIGOT["length"], P.SPIGOT["od"], P.SPIGOT["od"] - 2.0 * P.SPIGOT["chamfer"]),
    ]).cut(cyl(0, 0, -1.0, P.SPIGOT["length"] + 1.0, P.SPIGOT["id"])).removeSplitter()
    spig_v.translate(V(0, 0, z_t1 + P.TUBE_LEN + P.COUPLER["stop_h"] / 2.0 - P.SPIGOT["length"] / 2.0))
    head_a = shapes["cf_mast_camera_head"].copy()
    head_a.translate(V(0, 0, z_head))
    clips_a = []
    for cz in (220.0, 410.0, 680.0, 840.0):
        cl = shapes["cf_mast_cable_clip"].copy()
        cl.translate(V(0, 0, cz))
        clips_a.append(cl)
    f_coup_sc = fast_coup_sc.copy()
    f_coup_sc.translate(V(0, 0, z_coup))
    f_coup_nu = fast_coup_nu.copy()
    f_coup_nu.translate(V(0, 0, z_coup))
    f_head_sc = fast_head_sc.copy()
    f_head_sc.translate(V(0, 0, z_head))
    f_head_nu = fast_head_nu.copy()
    f_head_nu.translate(V(0, 0, z_head))

    asm = Part.makeCompound([
        shapes["cf_mast_base"], t1, coup_a, spig_v, t2, head_a,
        fast_base_sc, fast_base_nu, f_coup_sc, f_coup_nu, f_head_sc, f_head_nu,
    ] + clips_a)
    write_step(asm, os.path.join(OUT, "assembly", "cf_mast_assembly_2tube.step"),
               "cf_mast_assembly_2tube",
               "2-tube modular 14x12 mm 3K carbon-fiber camera mast assembly (1012 mm tube top, "
               "base + 2x500 mm tubes + inline coupler + spigot + 48.4 deg camera head + cable clips). picker project.")

    with open(os.path.join(WORK, "build_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)
    log("All %d parts + 2-tube assembly built successfully!" % len(builders))


main()
