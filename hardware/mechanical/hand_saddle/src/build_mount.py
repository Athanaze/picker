# Build the FSR-board saddle and the hand-eye camera bracket (FreeCAD, run with freecadcmd).
#
#   AH_MAIN=<AmazingHand clone @ MAIN_COMMIT> AH_ENH=<clone @ ENH_COMMIT> \
#   WORK=<scratch dir> OUT=<mechanical dir> freecadcmd build_mount.py
#
# (make_all.sh sets these.) Everything is generated from params.py and from Pollen's
# top-shell STEP: the saddle underside is the top-shell surface + GAP, so the saddle is a
# derived work of the Amazing Hand CAD (CC BY 4.0, Pollen Robotics; see ../README.md).
#
# Writes, per hand version V in params.VARIANTS:
#   OUT/fsr_saddle_V.step|.stl        print orientation (seat face on the bed)
#   OUT/assembly/fsr_mount_V_handframe.step   saddle + bracket + camera dummy + PCB + fasteners
#                                     (with the default camera, params.CAMERA)
#   WORK/V/*.stl, WORK/V/*.brep       hand-frame parts for fit checks and renders; the parts that
#                                     depend on the camera pose carry a "_<camera>" suffix for the
#                                     cameras other than the default one
# and once per camera pose C in params.CAMERAS:
#   OUT/camera_bracket_32mm_C.step|.stl  print orientation (back face on the bed)
import json
import math
import os
import re
import sys
import time

import FreeCAD
import Mesh
import MeshPart
import Part
from FreeCAD import Matrix, Placement, Rotation, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

import numpy as np  # noqa: E402  (FreeCAD ships numpy)

WORK = os.environ["WORK"]
OUT = os.environ.get("OUT", os.path.dirname(HERE))
PCB_STEP = os.environ.get(
    "PCB_STEP",
    os.path.normpath(os.path.join(HERE, "..", "..", "..", "fsr_usb_stm32g431", "hardware", "production", "fsr_usb_stm32g431.step")),
)
VARIANTS = os.environ.get("VARIANTS", " ".join(P.VARIANTS)).split()
T0 = time.time()


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


def V(*a):
    return Vector(*a)


def load_step(path):
    s = Part.Shape()
    s.read(path)
    return s


def hand_file(variant, key):
    hv = P.HAND_VERSIONS[variant]
    return os.path.join(os.environ[hv["root"]], hv["files"][key])


# ------------------------------------------------------------------------------ helpers
def prism(poly, z0, z1):
    w = Part.makePolygon([V(x, y, z0) for x, y in poly] + [V(poly[0][0], poly[0][1], z0)])
    return Part.Face(w).extrude(V(0, 0, z1 - z0))


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def cyl(x, y, z0, z1, d):
    return Part.makeCylinder(d / 2.0, z1 - z0, V(x, y, z0))


def oriented_box(cx, cy, ang_deg, along, across, z0, z1):
    """Box centred on (cx, cy), `along` measured in direction ang_deg (from +X)."""
    b = Part.makeBox(along, across, z1 - z0, V(-along / 2.0, -across / 2.0, z0))
    b.rotate(V(0, 0, 0), V(0, 0, 1), ang_deg)
    b.translate(V(cx, cy, 0))
    return b


def polyline_band(pts, width, z0, z1, caps=False):
    """Union of boxes + round joints (and optional round end caps) along a 2-D polyline."""
    parts = []
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        parts.append(oriented_box((x0 + x1) / 2, (y0 + y1) / 2, a, L, width, z0, z1))
    for x, y in (pts if caps else pts[1:-1]):
        parts.append(cyl(x, y, z0, z1, width))
    s = parts[0]
    return s.fuse(parts[1:]).removeSplitter() if len(parts) > 1 else s


def mesh_np(shape, lin=0.15, ang=0.3):
    m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=lin, AngularDeflection=ang)
    pts, fac = m.Topology
    pts = np.array([[p.x, p.y, p.z] for p in pts])
    return pts[np.array(fac)]


def write_stl(shape, path, lin=0.03, ang=0.15, header=None):
    m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=lin, AngularDeflection=ang)
    m.write(path)
    if header:                                   # binary STL: 80-byte free-text header
        with open(path, "r+b") as fh:
            if fh.read(5) != b"solid":
                fh.seek(0)
                fh.write(header.encode("ascii")[:80].ljust(80, b" "))
    return m


def write_step(shape, path, name, description):
    """STEP with a descriptive header and a fixed date, so that rebuilds are reproducible."""
    shape.exportStep(path)
    with open(path, encoding="latin-1") as fh:
        txt = fh.read()
    esc = lambda t: t.replace("'", "''")           # noqa: E731
    head, sep, rest = txt.partition("ENDSEC;")
    head = re.sub(r"FILE_DESCRIPTION\(\(.*?\),'2;1'\);", lambda _: "FILE_DESCRIPTION(('%s'),'2;1');" % esc(description),
                  head, flags=re.S)
    head = re.sub(r"FILE_NAME\(.*?\);", lambda _: "FILE_NAME('%s','%sT00:00:00',('picker project'),"
                  "('https://github.com/Athanaze/picker'),'Open CASCADE STEP processor','FreeCAD','');"
                  % (esc(name), P.DESIGN_DATE), head, flags=re.S)
    # OCC names the product "Open CASCADE STEP translator 7.x N", N counting the exports of the session:
    # use the part name, so that a file does not depend on what else the same run exported
    rest = re.sub(r"PRODUCT\('Open CASCADE STEP translator [^']*',\s*'Open CASCADE STEP translator [^']*'",
                  lambda _: "PRODUCT('%s','%s'" % (esc(name), esc(name)), rest)
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(head + sep + rest)


def top_heightmap(tris, xs, ys):
    """Highest intersection of vertical rays with a triangle soup; NaN where none."""
    out = np.full((len(ys), len(xs)), np.nan)
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    ymin = np.minimum(np.minimum(v0[:, 1], v1[:, 1]), v2[:, 1])
    ymax = np.maximum(np.maximum(v0[:, 1], v1[:, 1]), v2[:, 1])
    X = np.asarray(xs)[None, :]
    for j, y in enumerate(ys):
        t = tris[(ymin <= y) & (ymax >= y)]
        if not len(t):
            continue
        a, b, c = t[:, 0][:, None, :], t[:, 1][:, None, :], t[:, 2][:, None, :]
        d = (b[..., 1] - c[..., 1]) * (a[..., 0] - c[..., 0]) + (c[..., 0] - b[..., 0]) * (a[..., 1] - c[..., 1])
        ok = np.abs(d) > 1e-12
        d = np.where(ok, d, 1.0)
        l1 = ((b[..., 1] - c[..., 1]) * (X - c[..., 0]) + (c[..., 0] - b[..., 0]) * (y - c[..., 1])) / d
        l2 = ((c[..., 1] - a[..., 1]) * (X - c[..., 0]) + (a[..., 0] - c[..., 0]) * (y - c[..., 1])) / d
        l3 = 1.0 - l1 - l2
        inside = ok & (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        z = np.where(inside, l1 * a[..., 2] + l2 * b[..., 2] + l3 * c[..., 2], -np.inf)
        zm = z.max(axis=0)
        out[j] = np.where(np.isfinite(zm), zm, np.nan)
    return out


def inpaint(h, mask):
    """Fill cells where mask is True by repeated neighbour averaging (Laplace)."""
    h = h.copy()
    h[mask] = np.nan
    known = ~np.isnan(h)
    h[~known] = np.nanmean(h)
    for _ in range(6000):
        p = np.pad(h, 1, mode="edge")
        avg = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4.0
        new = np.where(known, h, avg)
        if np.abs(new - h).max() < 1e-4:
            h = new
            break
        h = new
    return h


# ------------------------------------------------------------------------------ saddle
def build_saddle(variant, hand):
    top = hand["Top_Shell"]
    screws = P.HAND_VERSIONS[variant]["screws"]
    log(variant, "height map of the top shell")
    # 0.5 mm height map -> fill the screw wells and the outside -> +/-1 mm max filter (so the
    # spline, fitted on a 1.5 mm grid, never cuts under convex edges such as the rear fillet)
    fine, step, k = 0.5, 1.5, 3
    xs_f = np.arange(-4.5, 56.0 + 1e-9, fine)
    ys_f = np.arange(-100.5, 5.0 + 1e-9, fine)
    h = top_heightmap(mesh_np(top, 0.03, 0.15), xs_f, ys_f)
    gx, gy = np.meshgrid(xs_f, ys_f)
    wells = np.zeros_like(h, dtype=bool)
    for (sx, sy) in screws.values():
        wells |= np.hypot(gx - sx, gy - sy) < 3.6
    holes_or_outside = np.isnan(h) | wells | (h < 20.0)
    hf = inpaint(h, holes_or_outside)
    hm = hf.copy()
    p = np.pad(hf, 2, mode="edge")
    for dj in range(-2, 3):
        for di in range(-2, 3):
            if di * di + dj * dj <= 4:
                hm = np.maximum(hm, p[2 + dj:2 + dj + hf.shape[0], 2 + di:2 + di + hf.shape[1]])
    np.save(os.path.join(WORK, variant, "top_shell_heightmap.npy"), np.stack([gx, gy, hf]))
    xs, ys = xs_f[::k], ys_f[::k]
    under = hm[::k, ::k] + P.GAP
    log(variant, "underside surface: %d x %d poles, shell Z %.2f..%.2f under the footprint"
        % (len(xs), len(ys), np.nanmin(h[~holes_or_outside]), np.nanmax(h[~holes_or_outside])))
    bs = Part.BSplineSurface()
    # interpolate(zpoints, X0, dX, Y0, dY): zpoints[i][j] at (X0 + i dX, Y0 + j dY)
    bs.interpolate(under.T.tolist(), float(xs[0]), step, float(ys[0]), step)
    below = bs.toShape().extrude(V(0, 0, -60.0))

    log(variant, "body")
    body = prism(P.FOOTPRINT, 10.0, P.SEAT_Z).cut(below)

    # ---- underside pockets (open towards the shell), leaving skin, walls, ribs, bosses
    fp_face = Part.Face(Part.makePolygon([V(x, y, 0) for x, y in P.FOOTPRINT] + [V(*P.FOOTPRINT[0], 0)]))
    inner = fp_face.makeOffset2D(-P.WALL, join=2)
    pocket = inner.extrude(V(0, 0, P.SEAT_Z - P.SKIN))
    keep = []                                   # solid over the full height
    for (sx, sy) in screws.values():
        keep.append(cyl(sx, sy, 0, P.SEAT_Z, P.BOSS_D))
    for (hx, hy) in P.PCB_HOLES.values():
        x, y, _ = P.board_to_hand(hx, hy)
        keep.append(cyl(x, y, 0, P.SEAT_Z, P.INSERT_M2_BOSS_D))
    for (cx, cy) in P.CAM_INSERTS.values():
        keep.append(cyl(cx, cy, 0, P.SEAT_Z, P.INSERT_M3_BOSS_D))
    ua = P.USB_ANCHOR
    keep.append(box(ua["xc"] - ua["span"] / 2 - ua["slot_w"] - 1.6, ua["xc"] + ua["span"] / 2 + ua["slot_w"] + 1.6,
                    -98.0, ua["yc"] + ua["slot_l"] / 2 + 1.4, 0, P.SEAT_Z))
    keep.append(box(-2.0, 6.0, P.ARM["y0"] - 1.5, P.ARM["y1"] + 1.5, 0, P.SEAT_Z))   # arm root
    for yy in RIBS_Y:
        keep.append(box(-5, 60, yy - P.RIB / 2, yy + P.RIB / 2, 0, P.SEAT_Z))
    for xx in RIBS_X:
        keep.append(box(xx - P.RIB / 2, xx + P.RIB / 2, -100, 6, 0, P.SEAT_Z))
    # solid only near the top: under grooves, tie anchors and the USB channel floor
    t = P.TIE
    tunnel_top = P.SEAT_Z - P.GROOVE_D - t["tunnel_gap"]
    zc = P.SEAT_Z - P.GROOVE_D - P.CORRIDOR_FLOOR
    for name, pts in P.GROOVES.items():
        keep.append(polyline_band(pts, groove_w(name) + 2 * P.RIB, zc, P.SEAT_Z, caps=True))
    for name, (ax, ay, aa) in P.ANCHORS.items():
        s_ = groove_w(name) / 2 + t["web"] + t["slot_w"]
        keep.append(oriented_box(ax, ay, aa, t["slot_l"] + 2 * P.RIB, 2 * s_ + 2 * P.RIB,
                                 tunnel_top - t["tunnel_h"] - P.CORRIDOR_FLOOR, P.SEAT_Z))
    uc = P.USB_CHANNEL
    keep.append(box(uc["x0"] - P.RIB, uc["x1"] + P.RIB, uc["y0"], uc["y1"] + 0.5, uc["z"] - P.SKIN, P.SEAT_Z))
    for r in usb_relief_rects():     # solid skin under the USB-leg reliefs
        keep.append(box(r[0] - P.RIB, r[1] + P.RIB, r[2] - P.RIB, r[3] + P.RIB,
                        P.SEAT_Z - P.USB_LEG_RELIEF["depth"] - P.SKIN, P.SEAT_Z))
    keep_s = keep[0].fuse(keep[1:])
    pocket = pocket.cut(keep_s)
    body = body.cut(pocket)
    for (wx0, wx1, wy0, wy1) in P.WINDOWS:
        body = body.cut(box(wx0, wx1, wy0, wy1, 0.0, P.SEAT_Z + 1).cut(keep_s))

    # ---- pegs into the four screw wells, with a 0.4 mm lead-in chamfer
    pegs = []
    for (sx, sy) in screws.values():
        c = Part.makeCone(P.PEG_D / 2 - 0.4, P.PEG_D / 2, 0.4, V(sx, sy, P.WELL_FLOOR_Z))
        pegs.append(c.fuse(cyl(sx, sy, P.WELL_FLOOR_Z + 0.4, 33.0, P.PEG_D)))
    body = body.fuse(pegs)

    # ---- the thumb-cable guide arm
    body = body.fuse(build_arm(hand))

    cuts = []
    # screw holes and counterbores
    for (sx, sy) in screws.values():
        # counterbore, then a two-layer "sacrificial bridge" transition (slot, then square) so
        # that every layer above the counterbore is a bridge anchored at both ends when the
        # saddle prints seat-down; then the round clearance hole
        lay = P.BRIDGE_LAYER
        d = P.SCREW_CLEAR_D
        cuts.append(cyl(sx, sy, P.WELL_FLOOR_Z - 1, P.CBORE_FLOOR_Z - 2 * lay + 0.01, d))
        cuts.append(box(sx - d / 2, sx + d / 2, sy - d / 2, sy + d / 2, P.CBORE_FLOOR_Z - 2 * lay, P.CBORE_FLOOR_Z))
        cuts.append(box(sx - P.CBORE_D / 2 - 0.2, sx + P.CBORE_D / 2 + 0.2, sy - d / 2, sy + d / 2,
                        P.CBORE_FLOOR_Z - lay, P.CBORE_FLOOR_Z + 0.01).common(cyl(sx, sy, 0, 40, P.CBORE_D)))
        cuts.append(cyl(sx, sy, P.CBORE_FLOOR_Z, P.SEAT_Z + 1, P.CBORE_D))
    # M2 inserts for the PCB
    for (hx, hy) in P.PCB_HOLES.values():
        x, y, _ = P.board_to_hand(hx, hy)
        cuts.append(cyl(x, y, P.SEAT_Z - P.INSERT_M2_DEPTH, P.SEAT_Z + 1, P.INSERT_M2_HOLE_D))
    # M3 inserts for the camera bracket
    for (cx, cy) in P.CAM_INSERTS.values():
        cuts.append(cyl(cx, cy, P.SEAT_Z - P.INSERT_M3_DEPTH, P.SEAT_Z + 1, P.INSERT_M3_HOLE_D))
    # USB plug channel, and behind it the lowered anchor zone (open at the rear edge)
    cuts.append(box(uc["x0"], uc["x1"], uc["y0"], uc["y1"], uc["z"], P.SEAT_Z + 1))
    cuts.append(box(uc["x0"], uc["x1"], uc["y_end"], uc["y0"] + 0.01, uc["anchor_z"], P.SEAT_Z + 1))
    # relief under the USB-C shell legs and pegs (THT on the board's bottom face)
    for r in usb_relief_rects():
        cuts.append(box(r[0], r[1], r[2], r[3], P.SEAT_Z - P.USB_LEG_RELIEF["depth"], P.SEAT_Z + 1))
    # USB zip-tie anchor: two slots joined by a tunnel under the cable
    for sxc in (ua["xc"] - ua["span"] / 2, ua["xc"] + ua["span"] / 2):
        cuts.append(box(sxc - ua["slot_w"] / 2, sxc + ua["slot_w"] / 2, ua["yc"] - ua["slot_l"] / 2,
                        ua["yc"] + ua["slot_l"] / 2, ua["tunnel_top"] - ua["tunnel_h"], P.SEAT_Z + 1))
    cuts.append(box(ua["xc"] - ua["span"] / 2 - ua["slot_w"] / 2, ua["xc"] + ua["span"] / 2 + ua["slot_w"] / 2,
                    ua["yc"] - ua["slot_l"] / 2, ua["yc"] + ua["slot_l"] / 2,
                    ua["tunnel_top"] - ua["tunnel_h"], ua["tunnel_top"]))
    # cable grooves
    for name, pts in P.GROOVES.items():
        cuts.append(polyline_band(pts, groove_w(name), P.SEAT_Z - P.GROOVE_D, P.SEAT_Z + 1))
    # zip-tie anchors across the grooves
    for name, (ax, ay, aa) in P.ANCHORS.items():
        s = groove_w(name) / 2 + t["web"] + t["slot_w"] / 2
        nx, ny = -math.sin(math.radians(aa)), math.cos(math.radians(aa))
        for sg in (-1, 1):
            cuts.append(oriented_box(ax + sg * s * nx, ay + sg * s * ny, aa, t["slot_l"], t["slot_w"],
                                     tunnel_top - t["tunnel_h"], P.SEAT_Z + 1))
        cuts.append(oriented_box(ax, ay, aa, t["slot_l"], 2 * s + t["slot_w"], tunnel_top - t["tunnel_h"], tunnel_top))
    body = body.cut(cuts)
    body = body.removeSplitter()
    sol = body.Solids
    if len(sol) != 1:
        log("WARNING: saddle has %d solids, volumes %s" % (len(sol), [round(s.Volume, 1) for s in sol]))
        body = max(sol, key=lambda s: s.Volume)
    log(variant, "saddle volume %.2f cm3, valid=%s" % (body.Volume / 1000.0, body.isValid()))
    return body


def build_arm(hand):
    """Thumb-cable guide arm: flat strip over the radial edge, then a strip down the radial wall."""
    a = P.ARM

    def hand_xmin(z0, z1):
        """Leftmost (-X) point of the hand next to the arm between z0 and z1. optimalBoundingBox:
        the plain BoundBox of curved B-rep faces is loose by up to a few mm."""
        probe = box(-70.0, 0.0, a["y0"] - 1.5, a["y1"] + 1.5, z0, z1)
        xm = 0.0
        for k in ("Top_Shell", "Palm_Shell", "Wrist_Interface", "Hand_Plate"):
            c = hand[k].common(probe)
            if c.Volume > 1e-6:
                xm = min(xm, c.optimalBoundingBox().XMin)
        return xm
    xmin = hand_xmin(a["z_tip"] - 3.0, P.SEAT_Z - a["t"])
    x_in = xmin - a["gap"]
    x_out = x_in - a["t"]
    log("arm: hand radial extent X=%.2f in Y %.0f..%.0f, Z %.0f..%.0f -> strip X %.2f..%.2f"
        % (xmin, a["y0"], a["y1"], a["z_tip"], P.SEAT_Z, x_out, x_in))
    ARM_INFO.update({"hand_xmin": xmin, "x_in": x_in, "x_out": x_out})
    # the hand next to the tip, for the foot: its face runs parallel to the hand's surface there
    ft = a["foot"]
    xa = hand_xmin(a["z_tip"], a["z_tip"] + 0.4)
    xb = hand_xmin(a["z_tip"] + ft["h"] - 0.4, a["z_tip"] + ft["h"])
    xfa, xfb = xa - ft["gap"], xb - ft["gap"]
    ARM_INFO.update({"hand_x_at_foot": [xa, xb], "foot_face_x": [xfa, xfb]})
    flat = box(x_out, 1.0, a["y0"], a["y1"], P.SEAT_Z - a["t"], P.SEAT_Z)
    drop = box(x_out, x_in, a["y0"], a["y1"], a["z_tip"], P.SEAT_Z)
    # foot: stops ft["gap"] short of the hand; its top (hand +Z, the downward face when printing)
    # is a 45-degree chamfer
    if min(xfa, xfb) > x_in + 0.2:
        zf0 = a["z_tip"] + ft["h"]
        w = Part.makePolygon([V(x_in - 0.5, a["y0"], a["z_tip"]), V(xfa, a["y0"], a["z_tip"]), V(xfb, a["y0"], zf0),
                              V(x_in - 0.5, a["y0"], zf0 + (xfb - x_in + 0.5)), V(x_in - 0.5, a["y0"], a["z_tip"])])
        drop = drop.fuse(Part.Face(w).extrude(V(0, a["y1"] - a["y0"], 0)))
        ARM_INFO["foot_top_z"] = zf0 + (xfb - x_in)
    # flanges along both edges turn the strip into a U channel (opening outwards, -X) that
    # holds the thumb cable and makes the 60 mm tall arm stiff enough to print and use
    fl = a["flange"]
    for yy0, yy1 in ((a["y0"], a["y0"] + fl[1]), (a["y1"] - fl[1], a["y1"])):
        drop = drop.fuse(box(x_out - fl[0], x_in, yy0, yy1, a["z_tip"], P.SEAT_Z))
    g = a["gusset"]
    w = Part.makePolygon([V(x_in, a["y0"], P.SEAT_Z - a["t"]), V(x_in + g, a["y0"], P.SEAT_Z - a["t"]),
                          V(x_in, a["y0"], P.SEAT_Z - a["t"] - g), V(x_in, a["y0"], P.SEAT_Z - a["t"])])
    gusset = Part.Face(w).extrude(V(0, a["y1"] - a["y0"], 0))
    arm = flat.fuse([drop, gusset])
    # tie slots through the strip (a tie passes behind the strip, in the gap to the hand wall).
    # The 45-degree roof points to hand -Z, which is "up" when the saddle prints upside down.
    ym = (a["y0"] + a["y1"]) / 2
    sw, sh = a["slot"]
    cuts = []
    for z in a["tie_z"]:
        for sg in (-1, 1):
            cuts.append(teardrop_x(x_out - 1, x_in + 1, ym + sg * 2.6, z, sw, sh, -1))
    arm = arm.cut(cuts)
    return arm


ARM_INFO = {}


def groove_w(name):
    return P.GROOVE_W_CAM if name.startswith("CAM") else P.GROOVE_W


def usb_relief_rects():
    """USB-leg relief rectangles (x0, x1, y0, y1) in the hand frame."""
    ox, oy, _ = P.PCB_ORIGIN
    return [(ox + x0, ox + x1, oy + y0, oy + y1) for x0, x1, y0, y1 in P.USB_LEG_RELIEF["rects"]]
RIBS_Y = [-91.0, -61.0, -35.0, -23.0, -10.0]                 # ribs along X at these Y
RIBS_X = [4.0, 15.5, 33.5, 46.0]                             # ribs along Y at these X


def teardrop_x(x0, x1, yc, zc, w, h, up):
    """Slot along X with a 45-degree roof on the side `up` (+1: +Z, -1: -Z)."""
    hw, hh = w / 2.0, h / 2.0
    pts = [(yc - hw, zc - up * hh), (yc + hw, zc - up * hh), (yc + hw, zc + up * hh),
           (yc, zc + up * (hh + hw)), (yc - hw, zc + up * hh)]
    wire = Part.makePolygon([V(x0, y, z) for y, z in pts] + [V(x0, pts[0][0], pts[0][1])])
    return Part.Face(wire).extrude(V(x1 - x0, 0, 0))


def teardrop_z(xc, yc, z0, z1, d, ang_deg, roof_deg=45.0):
    """Vertical round hole with a pointed roof towards direction ang_deg (in XY). The roof sides
    are tangent to the circle and make roof_deg with the hole's cross direction."""
    r = d / 2.0
    c = Part.makeCylinder(r, z1 - z0, V(xc, yc, z0))
    a = math.radians(ang_deg)
    g = math.radians(roof_deg)
    tip = V(xc + r / math.cos(g) * math.cos(a), yc + r / math.cos(g) * math.sin(a), z0)
    p1 = V(xc + r * math.cos(a + g), yc + r * math.sin(a + g), z0)
    p2 = V(xc + r * math.cos(a - g), yc + r * math.sin(a - g), z0)
    tri = Part.Face(Part.makePolygon([V(xc, yc, z0), p1, tip, p2, V(xc, yc, z0)])).extrude(V(0, 0, z1 - z0))
    return c.fuse(tri)


# ------------------------------------------------------------------------------ camera bracket
def cam_matrix():
    r, u, d = P.cam_axes()
    o = P.cam_board_origin()
    return Matrix(r[0], u[0], d[0], o[0], r[1], u[1], d[1], o[1], r[2], u[2], d[2], o[2], 0, 0, 0, 1)


def in_cam(shape):
    s = shape.copy()
    s.transformShape(cam_matrix())
    return s


def cam_box(x0, x1, y0, y1, z0, z1):
    return in_cam(box(x0, x1, y0, y1, z0, z1))


def build_bracket():
    """Camera bracket: a plate behind the module (4 standoffs, central window for the module's
    cable), continued down into a flat base that bolts onto the saddle's camera pad with 2 x M3.
    Everything lies in front of the plate's rear plane, which is the print bed."""
    b = P.BRK
    z_front = -P.CAM_BOARD_T - b["standoff"]          # plate front face (camera frame)
    z_rear = z_front - b["plate_t"]                   # plate rear face = print bed
    hp, hw = b["plate"] / 2, b["window"] / 2
    x0, x1 = b["base_x"]
    zt = P.SEAT_Z + b["base_t"]
    # plate, extended downwards (in its own plane) over the base width until it meets the pad
    plate = cam_box(-hp, hp, -hp, hp, z_rear, z_front)
    # two legs continue the plate down (in its own plane) to the base; the gap between them and
    # a notch in the plate's lower edge leave a straight vertical path to the C1 screw head
    xc0, xc1 = x0 - P.LENS_C[0], x1 - P.LENS_C[0]
    lg = b["leg_gap"] / 2
    legs = [cam_box(xc0, -lg, -hp - 30.0, -hp + 1.0, z_rear, z_front), cam_box(lg, xc1, -hp - 30.0, -hp + 1.0, z_rear, z_front)]
    nw, ny = b["notch"]
    plate = plate.fuse(legs).cut([cam_box(-hw, hw, -hw, hw, z_rear - 1, z_front + 1),
                                  cam_box(-nw / 2, nw / 2, -hp - 1.0, ny, z_rear - 1, z_front + 1)])
    so = []
    hs = P.CAM_HOLE_SQ / 2
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            so.append(in_cam(cyl(sx, sy, z_front - 0.5, -P.CAM_BOARD_T, b["standoff_d"])))
    base = box(x0, x1, -45.0, b["base_front_y"], P.SEAT_Z, zt)
    r, u, d = P.cam_axes()
    o = P.cam_board_origin()

    def front_plane_y(z):   # Y of the plate front plane at height z (x-independent)
        return o[1] + (z_front - (z - o[2]) * d[2]) / d[1]
    f0 = P.cam_to_hand(0, -hp, z_front)
    gus = []
    for gx0, gx1 in b["gusset_x"]:
        poly = [(front_plane_y(zt) - 0.5, zt - 0.5), (f0[1], f0[2]), (b["gusset_front_y"], zt - 0.5)]
        w = Part.makePolygon([V(gx0, y, z) for y, z in poly] + [V(gx0, poly[0][0], poly[0][1])])
        gus.append(Part.Face(w).extrude(V(gx1 - gx0, 0, 0)))
    br = plate.fuse(so + [base] + gus)
    # keep everything in front of the rear plane (flat print bed) and above the pad;
    # for steep (>= 45 deg) brackets, also clip at the K1 rear boundary (Y = -28.0, exact 45 deg
    # overhang in print orientation -> 0.0 mm² > 45 deg) so the bracket stays 3.0 mm clear of the
    # 34.0 mm STM32G431 Rev-B PCB front edge (Y = -31.0).
    ymin_clip = -28.0 if P.CAM_PITCH >= 45.0 else -100.0
    br = br.common(cam_box(-200, 200, -200, 200, z_rear, 200)).common(box(-100, 100, ymin_clip, 100, P.SEAT_Z, 200))
    cuts = []
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            cuts.append(in_cam(cyl(sx, sy, z_rear - 1, 0.5, b["pilot_d"])))
    for (cx, cy) in P.CAM_INSERTS.values():
        cuts.append(teardrop_z(cx, cy, P.SEAT_Z - 1, zt + 1, b["screw_d"], 90.0, 60.0))
    # camera-cable tie point: two slots through the plate below the window (vertical when printed)
    tw, tl = b["tie_slot"]
    ty = P.tie_y()
    for tx in b["tie_x"]:
        cuts.append(cam_box(tx - tw / 2, tx + tw / 2, ty - tl / 2, ty + tl / 2, z_rear - 1, z_front + 1))
    br = br.cut(cuts).removeSplitter()
    log("bracket %s volume %.2f cm3, solids %d, valid=%s" % (P.CAMERA, br.Volume / 1000, len(br.Solids), br.isValid()))
    return br


def build_camera_dummy():
    """32 x 32 UVC module stand-in: board, back parts, connector, M12 holder and lens."""
    hb = P.CAM_BOARD / 2
    parts = {
        "cam_board": cam_box(-hb, hb, -hb, hb, -P.CAM_BOARD_T, 0),
        "cam_back": cam_box(-11, 11, -11, 11, -P.CAM_BOARD_T - 2.5, -P.CAM_BOARD_T),
        "cam_conn": cam_box(-4.0, 4.0, -2.5, 2.5, -P.CAM_BOARD_T - 4.4, -P.CAM_BOARD_T),
        "cam_holder": cam_box(-7.5, 7.5, -7.5, 7.5, 0, 7.0),
        "cam_lens": in_cam(cyl(0, 0, 7.0, P.CAM_LENS_L, 12.0)),
        "cam_glass": in_cam(cyl(0, 0, P.CAM_LENS_L - 0.6, P.CAM_LENS_L, 8.0)),
    }
    hole = []
    hs = P.CAM_HOLE_SQ / 2
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            hole.append(in_cam(cyl(sx, sy, -3, 1, 2.2)))
    parts["cam_board"] = parts["cam_board"].cut(hole)
    parts["cam_lens"] = parts["cam_lens"].cut(parts["cam_glass"])
    return parts


# ------------------------------------------------------------------------------ fasteners
def screw(x, y, z_head_seat, length, d, head_d, head_h, axis=None):
    """Pan-head screw: head above z_head_seat, shank below (hand frame, axis -Z)."""
    s = cyl(x, y, z_head_seat - length, z_head_seat, d).fuse(cyl(x, y, z_head_seat, z_head_seat + head_h, head_d))
    return s


def build_fasteners(variant):
    """Fasteners that do not depend on the camera pose (the module screws: module_screws())."""
    f = {}
    sc = []
    for (sx, sy) in P.HAND_VERSIONS[variant]["screws"].values():
        sc.append(screw(sx, sy, P.CBORE_FLOOR_Z, P.SCREW_LEN, 2.5, 4.9, 1.7))
    f["screws_shell"] = sc[0].fuse(sc[1:])
    pb, ins = [], []
    for (hx, hy) in P.PCB_HOLES.values():
        x, y, _ = P.board_to_hand(hx, hy)
        pb.append(screw(x, y, P.SEAT_Z + P.PCB_T, 4.0, 2.0, 3.8, 1.3))
        ins.append(cyl(x, y, P.SEAT_Z - 3.0, P.SEAT_Z, 3.5).cut(cyl(x, y, P.SEAT_Z - 4, P.SEAT_Z + 1, 2.0)))
    f["screws_pcb"] = pb[0].fuse(pb[1:])
    cs, cins = [], []
    zt = P.SEAT_Z + P.BRK["base_t"]
    for (cx, cy) in P.CAM_INSERTS.values():
        cs.append(screw(cx, cy, zt, 8.0, 3.0, 5.5, 3.0))
        cins.append(cyl(cx, cy, P.SEAT_Z - 4.0, P.SEAT_Z, 4.4).cut(cyl(cx, cy, P.SEAT_Z - 5, P.SEAT_Z + 1, 3.0)))
    f["screws_cam"] = cs[0].fuse(cs[1:])
    f["inserts"] = ins[0].fuse(ins[1:] + cins)
    return f


def module_screws():
    ms = []
    hs = P.CAM_HOLE_SQ / 2
    for sx in (-hs, hs):
        for sy in (-hs, hs):
            ms.append(in_cam(cyl(sx, sy, -6.0, 0, 2.0).fuse(cyl(sx, sy, 0, 1.3, 3.8))))
    return ms[0].fuse(ms[1:])


# ------------------------------------------------------------------------------ hand parts
def load_hand(variant):
    hand = {k: load_step(hand_file(variant, k)) for k in P.HAND_VERSIONS[variant]["files"]}
    so = load_step(os.path.join(os.environ["AH_MAIN"], P.SOARM_INTERFACE_FILE))
    so.transformShape(Matrix(1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1))   # (x,y,z)->(x,-z,y)
    hand["SO_ARM_Interface"] = so
    return hand


def finger_parts():
    return {k: load_step(os.path.join(os.environ["AH_MAIN"], f)) for k, f in P.FINGER_FILES.items()}


def finger_shapes(fp, name, t1, t2, ab=0.0):
    o, yd, zd = P.FINGERS[name]
    y = V(*yd).normalize()
    z = V(*zd).normalize()
    x = y.cross(z)
    m = Matrix(x.x, y.x, z.x, o[0], x.y, y.y, z.y, o[1], x.z, y.z, z.z, o[2], 0, 0, 0, 1)
    r1 = Placement(V(0, 0, 0), Rotation(V(1, 0, 0), -t1), V(0, P.MCP_Y, 0)).toMatrix()
    r2 = Placement(V(0, 0, 0), Rotation(V(1, 0, 0), -t2), V(0, P.PIP_Y, 0)).toMatrix()
    ra = Placement(V(0, 0, 0), Rotation(V(0, 0, 1), ab), V(0, 0, 0)).toMatrix()   # abduction (finger z)
    r1 = ra.multiply(r1)
    out = []
    for k, mm in (("Gimbal", ra), ("Finger_Frame-1", Matrix()), ("Finger_Frame-2", Matrix()),
                  ("Proximal", r1), ("Proximal_Shell", r1), ("Link", r1),
                  ("Distal", r1.multiply(r2)), ("Distal_Shell", r1.multiply(r2))):
        s = fp[k].copy()
        s.transformShape(m.multiply(mm))
        out.append(s)
    return Part.makeCompound(out)


# ------------------------------------------------------------------------------ main
def to_print_saddle(shape):
    s = shape.copy()
    s.transformShape(Matrix(1, 0, 0, 0, 0, -1, 0, 0, 0, 0, -1, P.SEAT_Z, 0, 0, 0, 1))   # flip about X
    bb = s.optimalBoundingBox()
    s.translate(V(-bb.XMin, -bb.YMin, -bb.ZMin))
    return s


def to_print_bracket(shape):
    s = shape.copy()
    s.transformShape(cam_matrix().inverse())
    bb = s.optimalBoundingBox()
    s.translate(V(-bb.XMin, -bb.YMin, -bb.ZMin))
    return s


def cam_suffix(name):
    return "" if name == P.CAMERA else "_" + name


def extract_pcb_parts(pcb_hand):
    """Extract named watertight component shapes from the Rev-B PCB STEP (already in hand frame)
    for per-component manifold3d boolean interference checks."""
    ox, oy, oz = P.PCB_ORIGIN
    sols = pcb_hand.Solids
    board = max(sols, key=lambda s: s.Volume)
    parts = {"board": [board]}
    for s in sols:
        if s.Volume == board.Volume:
            continue
        bb = s.BoundBox
        cx = (bb.XMin + bb.XMax) / 2.0 - ox
        cy = (bb.YMin + bb.YMax) / 2.0 - oy
        zmax = bb.ZMax - oz
        if 63.0 < s.Volume < 66.0 and zmax > 5.0:
            if cx < 10.0 and cy < 16.0:
                parts.setdefault("J1", []).append(s)
            elif cx < 10.0 and cy >= 16.0:
                parts.setdefault("J2", []).append(s)
            elif cx > 18.0 and cy >= 16.0:
                parts.setdefault("J3", []).append(s)
            elif cx > 18.0 and cy < 16.0:
                parts.setdefault("J4", []).append(s)
        elif (bb.YMin - oy) < 1.0 and 8.0 < cx < 20.0 and s.Volume > 10.0:
            parts.setdefault("J5", []).append(s)
        elif 10.5 < cx < 17.5 and 11.5 < cy < 17.6 and s.Volume > 2.0:
            parts.setdefault("SW1", []).append(s)
        elif 10.0 < cx < 18.0 and 18.5 < cy < 26.5 and s.Volume > 50.0:
            parts.setdefault("U1", []).append(s)
        elif 0.5 < cx < 4.0 and 15.5 < cy < 18.5 and s.Volume > 1.0:
            parts.setdefault("MK1", []).append(s)
        elif 8.0 < cx < 12.0 and 29.0 < cy < 33.0 and s.Volume > 1.0:
            parts.setdefault("U3", []).append(s)
    return parts


def main():
    os.makedirs(os.path.join(OUT, "assembly"), exist_ok=True)
    info = {"arm": {}, "volumes_cm3": {}, "cameras": {}}
    pcb = load_step(PCB_STEP)
    pcb.translate(V(*P.PCB_ORIGIN))
    pcb_parts = extract_pcb_parts(pcb)
    log("extracted PCB solids for manifold3d:", {k: len(v) for k, v in pcb_parts.items()})
    default_cam = P.CAMERA
    brackets, cams, mscrews = {}, {}, {}
    for c in P.CAMERAS:
        P.use_camera(c)
        brackets[c] = build_bracket()
        cams[c] = build_camera_dummy()
        mscrews[c] = module_screws()
        info["cameras"][c] = {"lens": P.LENS_C, "pitch": P.CAM_PITCH, "tie_y": round(P.tie_y(), 3),
                              "bracket_volume_cm3": brackets[c].Volume / 1000.0}
    P.use_camera(default_cam)
    fp = finger_parts()
    for variant in VARIANTS:
        wd = os.path.join(WORK, variant)
        os.makedirs(wd, exist_ok=True)
        hand = load_hand(variant)
        saddle = build_saddle(variant, hand)
        info["arm"][variant] = dict(ARM_INFO)
        info["volumes_cm3"]["saddle_" + variant] = saddle.Volume / 1000.0
        fast = build_fasteners(variant)
        # committed outputs
        ps = to_print_saddle(saddle)
        desc = ("STM32G431 Rev-B (28x34 mm) dorsal sensor-board saddle for the Pollen Amazing Hand (%s), "
                "print orientation (seat face on the bed). picker project, MIT licence. Underside shaped from "
                "the hand's top shell: %s." % (variant, P.ATTRIBUTION))
        write_step(ps, os.path.join(OUT, "fsr_saddle_%s.step" % variant), "fsr_saddle_%s" % variant, desc)
        write_stl(ps, os.path.join(OUT, "fsr_saddle_%s.stl" % variant),
                  header="picker fsr_saddle_%s STM32G431 (MIT). Shape: Pollen Amazing Hand CC BY 4.0" % variant)
        bracket, cam = brackets[default_cam], cams[default_cam]
        asm = [saddle, bracket, pcb] + list(cam.values()) + list(fast.values()) + [mscrews[default_cam]]
        write_step(Part.makeCompound(asm), os.path.join(OUT, "assembly", "fsr_mount_%s_handframe.step" % variant),
                   "fsr_mount_%s_handframe" % variant,
                   "Saddle, %s camera bracket, populated STM32G431 28x34 mm 4-tier sensor PCB (KiCad 3D models, "
                   "CC BY-SA 4.0), 32 mm camera stand-in and fasteners, in the Amazing Hand frame. picker project. "
                   "Saddle: %s." % (default_cam, P.ATTRIBUTION))
        # work outputs (hand frame) for checks and renders
        saddle.exportBrep(os.path.join(wd, "saddle.brep"))
        pcb.exportBrep(os.path.join(wd, "pcb.brep"))
        for k, s in fast.items():
            s.exportBrep(os.path.join(wd, k + ".brep"))
        write_stl(saddle, os.path.join(wd, "saddle.stl"))
        write_stl(pcb, os.path.join(wd, "pcb.stl"), 0.05, 0.3)
        pdir = os.path.join(wd, "pcb_parts")
        os.makedirs(pdir, exist_ok=True)
        for pk, psols in pcb_parts.items():
            for idx, ps_ in enumerate(psols):
                fname = "%s.stl" % pk if len(psols) == 1 else "%s_%d.stl" % (pk, idx)
                write_stl(ps_, os.path.join(pdir, fname), 0.04, 0.25)
        for k, s in fast.items():
            write_stl(s, os.path.join(wd, k + ".stl"), 0.05, 0.3)
        for c in P.CAMERAS:
            sfx = cam_suffix(c)
            brackets[c].exportBrep(os.path.join(wd, "bracket%s.brep" % sfx))
            Part.makeCompound(list(cams[c].values())).exportBrep(os.path.join(wd, "camera%s.brep" % sfx))
            write_stl(brackets[c], os.path.join(wd, "bracket%s.stl" % sfx))
            for k, s in cams[c].items():
                write_stl(s, os.path.join(wd, k + sfx + ".stl"), 0.05, 0.3)
            write_stl(mscrews[c], os.path.join(wd, "screws_module%s.stl" % sfx), 0.05, 0.3)
        for k, s in hand.items():
            s.exportBrep(os.path.join(wd, "hand_%s.brep" % k))
            write_stl(s, os.path.join(wd, "hand_%s.stl" % k), 0.2, 0.35)
        log(variant, "done")
    # brackets (same for both hand versions)
    for c in P.CAMERAS:
        P.use_camera(c)
        pb = to_print_bracket(brackets[c])
        fn = P.CAMERAS[c]["file"]
        write_step(pb, os.path.join(OUT, fn + ".step"), fn,
                   "Hand-eye camera bracket for a 32 x 32 mm UVC module on the FSR-board saddle, lens at %s in the "
                   "hand frame, pitched %.0f deg; print orientation (back face on the bed). picker project, MIT licence."
                   % (str(P.LENS_C), P.CAM_PITCH))
        write_stl(pb, os.path.join(OUT, fn + ".stl"), header="picker %s (MIT)" % fn)
        info["volumes_cm3"]["bracket_" + c] = brackets[c].Volume / 1000.0
    P.use_camera(default_cam)
    # fingers: open, closed and a flexion sweep for the checks, plus abduction / extension poses
    fd = os.path.join(WORK, "fingers")
    os.makedirs(fd, exist_ok=True)
    for name in P.FINGERS:
        for i in range(0, 11):
            f = i / 10.0
            sh = finger_shapes(fp, name, f * P.CLOSED[0], f * P.CLOSED[1])
            if i in (0, 10):
                sh.exportBrep(os.path.join(fd, "%s_%02d.brep" % (name, i)))
            write_stl(sh, os.path.join(fd, "%s_%02d.stl" % (name, i)), 0.25, 0.4)
        for lab, t1, t2, ab in P.FINGER_POSES_EXTRA:
            sh = finger_shapes(fp, name, t1, t2, ab)
            write_stl(sh, os.path.join(fd, "%s_%s.stl" % (name, lab)), 0.25, 0.4)
    with open(os.path.join(WORK, "build_info.json"), "w") as fh:
        json.dump(info, fh, indent=1)
    log("all done")


main()
