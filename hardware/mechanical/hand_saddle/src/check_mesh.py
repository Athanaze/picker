#!/usr/bin/env python3
"""Mesh-based fit checks (run with the venv python: numpy, scipy, trimesh, manifold3d, rtree).

    python -I check_mesh.py <work dir> [<SO-ARM100 clone>]

Reads the hand-frame STL files that build_mount.py wrote to <work dir>, and the SO-101 URDF
meshes from the SO-ARM100 clone (Simulation/SO101). Writes <work dir>/<variant>/fit_mesh.json
with the results for the default camera pose (params.CAMERA) at the top level and, under
"cameras", the camera-dependent results for every camera pose in params.CAMERAS:

  neck           saddle material between its underside and each counterbore floor, in the ring
                 between the peg and the counterbore wall (what holds the body on its pegs)
  interference   intersection volume (manifold3d booleans) and minimum distance for every
                 pair of {our parts} x {hand parts, fingers open/closed} and between our parts
  finger_sweep   minimum clearance of every finger over 11 flexion steps (open -> closed),
                 10 degrees of extension and +-30 degrees of abduction at 4 flexion levels,
                 against the mount, PCB, plugs, camera and the cables fixed on the saddle
  access         tool / finger access cylinders above every screw, the BOOT button and latches
  latch_zones    the camera and USB cables against the space next to each GH plug and BOOT
  keepouts       K1 box and K2 optical pyramid against our parts and cables
  camera_view    angles of fingertip points from the lens, and what blocks each ray
  mcp_loops      the >= 22 mm slack loop over each knuckle if it is left standing up
  wrist          SO-101 wrist roll / wrist flex sweeps: contact between the arm and the hand
                 with and without the mount + camera
  cables         route lengths and cut lengths
"""
import json
import math
import os
import sys
import time
import xml.etree.ElementTree as ET

import numpy as np
import trimesh
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

WORK = sys.argv[1] if len(sys.argv) > 1 else None
SOARM = sys.argv[2] if len(sys.argv) > 2 else None
VARIANTS = os.environ.get("VARIANTS", " ".join(P.VARIANTS)).split()
T0 = time.time()
RNG = np.random.default_rng(1)


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


def load(path):
    m = trimesh.load(path, force="mesh")
    m.merge_vertices()
    return m


def concat(ms):
    return trimesh.util.concatenate([m for m in ms if m is not None])


_SAMPLES = {}


def samples(m, spacing):
    """Vertices + area-uniform surface samples (about one per spacing^2), cached per mesh."""
    key = (id(m), spacing)
    if key not in _SAMPLES:
        n = int(min(150000, max(2000, m.area / spacing ** 2)))
        pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
        _SAMPLES[key] = (m, np.vstack([m.vertices, pts]))
    return _SAMPLES[key][1]


def inter_volume(a, b):
    """Intersection volume via manifold3d; None if either mesh is not a closed volume."""
    if not (a.is_volume and b.is_volume):
        return None
    try:
        r = trimesh.boolean.intersection([a, b], engine="manifold")
        return float(r.volume) if r is not None and len(r.faces) else 0.0
    except Exception:          # noqa: BLE001
        return None


class Dist:
    """Minimum surface distance from many query meshes to one target mesh (KD-tree on dense
    samples, then exact closest points for the best candidates)."""

    def __init__(self, target, spacing=0.35):
        self.m = target
        self.tree = cKDTree(samples(target, spacing))

    def min_dist(self, query, spacing=0.35):
        q = samples(query, spacing)
        d, _ = self.tree.query(q, k=1, workers=4)
        idx = np.argsort(d)[:300]
        try:
            _, dd, _ = trimesh.proximity.closest_point(self.m, q[idx])
            return float(min(dd.min(), d.min()))
        except Exception:      # noqa: BLE001
            return float(d.min())


def bbox_gap(a, b):
    lo = np.maximum(a.bounds[0], b.bounds[0])
    hi = np.minimum(a.bounds[1], b.bounds[1])
    gap = np.maximum(lo - hi, 0.0)
    return float(np.linalg.norm(gap))


def pair(a, b, dist_cache=None, far=25.0):
    g = bbox_gap(a, b)
    if g > far:
        return {"volume_mm3": 0.0, "min_dist_mm": ">%.0f" % far}
    v = inter_volume(a, b)
    d = (dist_cache or Dist(b)).min_dist(a)
    if v is not None and v > 0.001:
        d = 0.0
    return {"volume_mm3": None if v is None else round(v, 3), "min_dist_mm": round(d, 3)}


# ------------------------------------------------------------------------------ simple solids
def box(x0, x1, y0, y1, z0, z1):
    m = trimesh.creation.box(extents=[x1 - x0, y1 - y0, z1 - z0])
    m.apply_translation([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    return m


def zcyl(x, y, z0, z1, d, sections=32):
    m = trimesh.creation.cylinder(radius=d / 2, height=z1 - z0, sections=sections)
    m.apply_translation([x, y, (z0 + z1) / 2])
    return m


def tube(pts, r):
    parts = []
    for a, b in zip(pts[:-1], pts[1:]):
        if np.linalg.norm(np.subtract(b, a)) < 1e-6:
            continue
        parts.append(trimesh.creation.cylinder(radius=r, segment=[a, b], sections=12))
    for p in pts[1:-1]:
        s = trimesh.creation.icosphere(subdivisions=1, radius=r)
        s.apply_translation(p)
        parts.append(s)
    try:
        return trimesh.boolean.union(parts, engine="manifold")
    except Exception:          # noqa: BLE001
        return concat(parts)


def k2_pyramid(L=250.0):
    r, u, d = (np.array(a) for a in P.cam_axes())
    c = np.array(P.LENS_C)
    th, tv = math.tan(math.radians(P.CAM_HFOV / 2)), math.tan(math.radians(P.CAM_VFOV / 2))
    pts = [c] + [c + d * L + r * (sx * th * L) + u * (sy * tv * L) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return trimesh.convex.convex_hull(np.array(pts))


def plug_envelopes():
    zc = P.PCB_ORIGIN[2] + P.PCB_T + P.GH_PLUG["zc"]
    g = P.GH_PLUG
    out = {}
    for k, (side, yb) in P.GH_CENTRES_Y.items():
        fx = P.PCB_ORIGIN[0] + P.GH_FACE_X[side]
        y = P.PCB_ORIGIN[1] + yb
        x0, x1 = (fx - g["out"], fx) if side == "L" else (fx, fx + g["out"])
        out[k] = box(x0, x1, y - g["w"] / 2, y + g["w"] / 2, zc - g["h"] / 2, zc + g["h"] / 2)
    u = P.USB_PLUG
    ux = P.PCB_ORIGIN[0] + P.USB_CX
    uy = P.PCB_ORIGIN[1] + P.USB_FACE_Y
    uz = P.PCB_ORIGIN[2] + P.PCB_T + u["zc"]
    out["USB"] = box(ux - u["w"] / 2, ux + u["w"] / 2, uy - u["len"], uy - 0.3, uz - u["t"] / 2, uz + u["t"] / 2)
    return out


# Portions of the cable routes that are fixed to the saddle / bracket (route point index ranges)
FIXED = {"F1": 12, "F2": 6, "F3": 6, "F4": 6, "USB": 3, "CAM": 15}
CAM_TIE = 2          # index of the camera cable's tie point on the bracket


def cable_r(k):
    return P.CABLE_R["F"] if k.startswith("F") else P.CABLE_R[k]


def cable_meshes(fixed_only):
    out = {}
    for k, pts in P.cable_routes().items():
        if fixed_only:
            pts = pts[:FIXED[k]]
        out[k] = tube(pts, cable_r(k))
    return out


def neck_thickness(saddle, sx, sy):
    """Saddle material (mm) along vertical lines in the ring PEG_D/2 < r < CBORE_D/2 around a
    screw axis, from below the saddle up to the counterbore floor: min / 5th percentile / median."""
    rr = np.arange(P.PEG_D / 2 + 0.05, P.CBORE_D / 2 - 0.02, 0.1)
    aa = np.radians(np.arange(0.0, 360.0, 2.0))
    R_, A_ = np.meshgrid(rr, aa)
    o = np.c_[sx + R_.ravel() * np.cos(A_.ravel()), sy + R_.ravel() * np.sin(A_.ravel()),
              np.full(R_.size, P.WELL_FLOOR_Z + 0.2)]
    d = np.tile([0.0, 0.0, 1.0], (len(o), 1))
    loc, idx, _ = saddle.ray.intersects_location(o, d, multiple_hits=True)
    top = P.CBORE_FLOOR_Z + 0.05
    th = np.zeros(len(o))
    for i in range(len(o)):
        zs = np.sort(loc[idx == i][:, 2])
        for zin, zout in zip(zs[0::2], zs[1::2]):      # rays start outside the saddle
            hi = min(zout, top)
            if hi > zin:
                th[i] += hi - zin
    return {"min_mm": round(float(th.min()), 2), "p5_mm": round(float(np.percentile(th, 5)), 2),
            "median_mm": round(float(np.median(th)), 2), "rays": int(len(o)),
            "ring_r_mm": [round(float(rr[0]), 2), round(float(rr[-1]), 2)]}


def arc_points(a, b, extra, up, n=24):
    """Circular arc from a to b, extra mm longer than the chord, bulging towards `up`."""
    a, b, up = np.asarray(a, float), np.asarray(b, float), np.asarray(up, float)
    c = np.linalg.norm(b - a)
    s = c + extra
    lo, hi = 1e-6, math.pi - 1e-6            # half angle: s / c = th / sin(th)
    for _ in range(80):
        m = (lo + hi) / 2
        if m / math.sin(m) < s / c:
            lo = m
        else:
            hi = m
    th = (lo + hi) / 2
    R = c / (2 * math.sin(th))
    e = (b - a) / c
    n_ = up - (up @ e) * e
    n_ /= np.linalg.norm(n_)
    mid = (a + b) / 2
    centre = mid - n_ * R * math.cos(th)
    pts = []
    for t_ in np.linspace(-th, th, n):
        pts.append(centre + R * (math.sin(t_) * e + math.cos(t_) * n_))
    return np.array(pts), R * (1 - math.cos(th))


# ------------------------------------------------------------------------------ SO-101 URDF
def rpy_xyz(rpy, xyz):
    r, p, y = rpy
    Rx = np.array([[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]])
    Ry = np.array([[math.cos(p), 0, math.sin(p)], [0, 1, 0], [-math.sin(p), 0, math.cos(p)]])
    Rz = np.array([[math.cos(y), -math.sin(y), 0], [math.sin(y), math.cos(y), 0], [0, 0, 1]])
    T = np.eye(4)
    T[:3, :3] = Rz @ Ry @ Rx
    T[:3, 3] = xyz
    return T


def rotz(a):
    T = np.eye(4)
    T[:2, :2] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
    return T


class SO101:
    """Wrist chain of the SO-101 follower from the SO-ARM100 URDF (mm)."""

    def __init__(self, root):
        d = os.path.join(root, "Simulation", "SO101")
        x = ET.parse(os.path.join(d, "so101_new_calib.urdf")).getroot()

        def org(e):
            o = e.find("origin")
            return rpy_xyz([float(v) for v in o.get("rpy", "0 0 0").split()],
                           [float(v) * 1000 for v in o.get("xyz", "0 0 0").split()])
        self.links = {}
        for ln in x.findall("link"):
            ms = []
            for v in ln.findall("visual"):
                m = load(os.path.join(d, v.find("geometry/mesh").get("filename")))
                m.apply_scale(1000.0)
                m.apply_transform(org(v))
                ms.append(m)
            self.links[ln.get("name")] = ms
        self.j = {jn.get("name"): org(jn) for jn in x.findall("joint")}
        self.limits = {jn.get("name"): (float(jn.find("limit").get("lower")), float(jn.find("limit").get("upper")))
                       for jn in x.findall("joint") if jn.find("limit") is not None}
        # hand frame -> gripper_link frame: roll axis (X 24.5, Z -11.5) = gripper z axis,
        # hand +Y = gripper -z, SO-ARM interface horn face (hand Y -114.2) = follower horn face (z +1.0)
        M = np.eye(4)
        M[:3, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        Tt = np.eye(4)
        Tt[:3, 3] = [-24.5, 114.2, 11.5]
        Tz = np.eye(4)
        Tz[2, 3] = 1.0
        self.hand_to_grip = Tz @ M @ Tt

    def grip_from_wrist(self, q_roll):
        return np.linalg.inv(self.j["wrist_roll"] @ rotz(q_roll))

    def grip_from_lower(self, q_roll, q_flex):
        return self.grip_from_wrist(q_roll) @ np.linalg.inv(self.j["wrist_flex"] @ rotz(q_flex))


# ------------------------------------------------------------------------------ main checks
def finger_poses(fdir, name):
    """(label, mesh) of every pose of one finger: 11 flexion steps, then the extra poses."""
    out = [("flex %d%%" % (i * 10), load(os.path.join(fdir, "%s_%02d.stl" % (name, i)))) for i in range(11)]
    for lab, _, _, _ in P.FINGER_POSES_EXTRA:
        out.append((lab, load(os.path.join(fdir, "%s_%s.stl" % (name, lab)))))
    return out


def check_variant(variant):
    wd = os.path.join(WORK, variant)
    st = lambda n: load(os.path.join(wd, n + ".stl"))      # noqa: E731
    saddle, pcb = st("saddle"), st("pcb")
    fast_common = {k: st(k) for k in ("screws_shell", "screws_pcb", "screws_cam", "inserts")}
    hand = {k: st("hand_" + k) for k in ("Top_Shell", "Hand_Plate", "Wrist_Interface", "Palm_Shell", "SO_ARM_Interface")}
    fdir = os.path.join(WORK, "fingers")
    poses = {n: finger_poses(fdir, n) for n in P.FINGERS}
    fingers = {n: [m for _, m in poses[n][:11]] for n in P.FINGERS}
    plugs = plug_envelopes()
    others = dict(hand)
    for n in P.FINGERS:
        others[n + "_open"] = fingers[n][0]
        others[n + "_closed"] = fingers[n][10]
    dc = {k: Dist(v) for k, v in others.items()}
    default = P.CAMERA
    R = {"variant": variant, "camera": default, "cameras": {}}
    # ---------------------------------------------------------------- camera-independent checks
    log(variant, "necks, camera-independent interference")
    R["neck"] = {k: neck_thickness(saddle, sx, sy) for k, (sx, sy) in P.HAND_VERSIONS[variant]["screws"].items()}
    R["neck_criterion_mm"] = P.NECK_MIN
    for c in P.CAMERAS:
        P.use_camera(c)
        sfx = "" if c == default else "_" + c
        C = check_camera(variant, c, sfx, wd, st, saddle, pcb, fast_common, hand, poses, fingers, plugs, others, dc,
                         full=(c == default))
        if c == default:
            R.update(C)
        R["cameras"][c] = {k: v for k, v in C.items() if k in CAMERA_KEYS}
        R["cameras"][c]["lens"] = list(P.LENS_C)
        R["cameras"][c]["pitch"] = P.CAM_PITCH
    P.use_camera(default)
    with open(os.path.join(wd, "fit_mesh.json"), "w") as fh:
        json.dump(R, fh, indent=1)
    log(variant, "mesh checks written")


CAMERA_KEYS = ("interference_camera", "pcb_manifold_camera", "finger_sweep_camera", "access", "mk1_acoustic",
               "led_line_of_sight", "latch_zones", "keepouts", "camera_view", "mcp_loops", "wrist", "cam_cable")


def load_pcb_parts(wd):
    """Load watertight individual PCB solid STLs exported by build_mount.py."""
    pdir = os.path.join(wd, "pcb_parts")
    if not os.path.isdir(pdir):
        return {}
    out = {}
    for fn in sorted(os.listdir(pdir)):
        if fn.endswith(".stl"):
            out[fn[:-4]] = load(os.path.join(pdir, fn))
    return out


def zcone_frustum(x, y, z0, z1, d0, d1, sections=36):
    """Vertical truncated cone (frustum) from z0 (diam d0) to z1 (diam d1), closed watertight mesh."""
    r0, r1 = d0 / 2.0, d1 / 2.0
    ang = np.linspace(0.0, 2.0 * math.pi, sections, endpoint=False)
    v_bot = np.c_[x + r0 * np.cos(ang), y + r0 * np.sin(ang), np.full(sections, z0)]
    v_top = np.c_[x + r1 * np.cos(ang), y + r1 * np.sin(ang), np.full(sections, z1)]
    c_bot = np.array([[x, y, z0]])
    c_top = np.array([[x, y, z1]])
    verts = np.vstack([v_bot, v_top, c_bot, c_top])
    ib, it = 2 * sections, 2 * sections + 1
    faces = []
    for i in range(sections):
        j = (i + 1) % sections
        faces.append([i, j, sections + j])
        faces.append([i, sections + j, sections + i])
        faces.append([ib, j, i])
        faces.append([it, sections + i, sections + j])
    m = trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)
    trimesh.repair.fix_normals(m)
    return m


def check_camera(variant, cam, sfx, wd, st, saddle, pcb, fast_common, hand, poses, fingers, plugs, others, dc, full):
    """All checks for one camera pose. With full=False only the camera-dependent ones."""
    R = {}
    bracket = st("bracket" + sfx)
    camera = concat([st(k + sfx) for k in ("cam_board", "cam_back", "cam_conn", "cam_holder", "cam_lens")])
    fast = dict(fast_common)
    fast["screws_module"] = st("screws_module" + sfx)
    cables_fixed = cable_meshes(True)
    cables_all = cable_meshes(False)
    if full:
        R["mesh_closed"] = {k: bool(m.is_volume) for k, m in
                            list({"saddle": saddle, "bracket": bracket, "pcb": pcb, "camera": camera}.items()) +
                            list(hand.items())}

    ours = {"saddle": saddle, "bracket": bracket, "camera": camera, "pcb": pcb}
    ours.update({"plug_" + k: v for k, v in plugs.items()})
    ours.update({"cable_" + k: v for k, v in cables_fixed.items()})
    cam_parts = ("bracket", "camera", "cable_CAM")

    # ---------------------------------------------------------------- interference matrix
    log(variant, cam, "interference matrix")
    A = {}
    for on, o in ours.items():
        if not full and on not in cam_parts:
            continue
        for hn, h in others.items():
            A["%s | %s" % (on, hn)] = pair(o, h, dc[hn])
    internal = [("saddle", "pcb"), ("saddle", "bracket"), ("saddle", "camera"), ("bracket", "camera"),
                ("bracket", "pcb"), ("camera", "pcb")]
    for k in plugs:
        internal += [("plug_" + k, "saddle"), ("plug_" + k, "bracket"), ("plug_" + k, "camera")]
    for k in cables_fixed:
        if k != "CAM":
            internal += [("cable_" + k, "bracket"), ("cable_" + k, "camera"), ("cable_" + k, "pcb")]
    internal += [("cable_CAM", "pcb")] + [("cable_CAM", "plug_" + k) for k in plugs if k != "USB"]
    for a, b in internal:
        if not full and a not in cam_parts and b not in cam_parts:
            continue
        A["%s | %s" % (a, b)] = pair(ours[a], ours[b])
    for fn, f in fast.items():
        if not full and fn != "screws_module":
            for on in ("bracket", "camera"):
                A["%s | %s" % (fn, on)] = pair(f, ours[on])
            continue
        for on in ("saddle", "bracket", "pcb", "camera"):
            A["%s | %s" % (fn, on)] = pair(f, ours[on])
        for hn in ("Top_Shell", "Hand_Plate", "Wrist_Interface"):
            A["%s | %s" % (fn, hn)] = pair(f, hand[hn], dc[hn])
    R["interference" if full else "interference_camera"] = A
    if full:
        R["interference_camera"] = {k: v for k, v in A.items() if any(p in k.split(" | ") for p in cam_parts)
                                    or k.startswith("screws_module")}

    # ---------------------------------------------------------------- per-component manifold3d PCB interference
    pcb_parts = load_pcb_parts(wd)
    PM = {}
    for pk, pm in pcb_parts.items():
        row = {"is_volume": bool(pm.is_volume),
               "vs_bracket": pair(pm, bracket),
               "vs_camera": pair(pm, camera)}
        if full:
            row["vs_saddle"] = pair(pm, saddle)
            h_vols, h_dists = [], []
            for hn, hm in others.items():
                pr = pair(pm, hm, dc[hn])
                if pr["volume_mm3"] is not None:
                    h_vols.append(pr["volume_mm3"])
                if isinstance(pr["min_dist_mm"], (int, float)):
                    h_dists.append(pr["min_dist_mm"])
            row["vs_hand_max_vol_mm3"] = round(max(h_vols), 3) if h_vols else None
            row["vs_hand_min_dist_mm"] = round(min(h_dists), 3) if h_dists else ">25"
        PM[pk] = row
    if full:
        R["pcb_manifold"] = PM
    R["pcb_manifold_camera"] = {pk: {"is_volume": v["is_volume"], "vs_bracket": v["vs_bracket"],
                                     "vs_camera": v["vs_camera"]} for pk, v in PM.items()}

    # camera cable against the bracket from its tie point on (it starts inside the module connector)
    cam_pts = P.cable_routes()["CAM"]
    tube_after_tie = tube(cam_pts[CAM_TIE:FIXED["CAM"]], P.CABLE_R["CAM"])
    R["cam_cable"] = {"vs_bracket_after_tie": pair(tube_after_tie, bracket),
                      "vs_camera_after_tie": pair(tube_after_tie, camera),
                      "tie_point_hand": [round(v, 2) for v in cam_pts[CAM_TIE]],
                      "lowest_free_point_z": round(min(p[2] for p in cam_pts[CAM_TIE:FIXED["CAM"]]), 2)}

    # ---------------------------------------------------------------- finger sweep (flexion, extension, abduction)
    log(variant, cam, "finger sweep")
    targets = {"bracket": bracket, "camera": camera}
    if full:
        targets.update({"saddle": saddle, "pcb": pcb, "plugs": concat(list(plugs.values())),
                        "cables_on_saddle": concat(list(cables_fixed.values()))})
    trees = {k: cKDTree(samples(v, 0.35)) for k, v in targets.items()}
    FS = {}
    for n, plist in poses.items():
        row = {}
        for tn in targets:
            best = (1e9, None)
            for lab, fm in plist:
                if bbox_gap(fm, targets[tn]) > 40:
                    continue
                dd = float(trees[tn].query(samples(fm, 0.7), k=1, distance_upper_bound=best[0], workers=4)[0].min())
                if dd < best[0]:
                    best = (dd, lab)
            row[tn] = {"min_clearance_mm": None if best[1] is None else round(best[0], 1), "at_pose": best[1]}
        FS[n] = row
    R["finger_sweep" if full else "finger_sweep_camera"] = FS
    if full:
        R["finger_sweep_camera"] = {n: {k: v for k, v in row.items() if k in ("bracket", "camera")} for n, row in FS.items()}
    R["finger_poses"] = ["flex 0..100%% (MCP 0..%.0f, PIP 0..%.0f)" % P.CLOSED] + [
        "%s: MCP %.0f, PIP %.0f, abduction %+.0f" % p for p in P.FINGER_POSES_EXTRA]

    # ---------------------------------------------------------------- access from above
    log(variant, cam, "access, keep-outs, camera view")
    blockers = {"bracket": bracket, "camera": camera, "pcb": pcb}
    blockers.update({"cable_" + k: v for k, v in cables_fixed.items()})
    acc = {}
    screws = P.HAND_VERSIONS[variant]["screws"]
    for k, (sx, sy) in screws.items():
        acc["screw %s (driver d=6)" % k] = zcyl(sx, sy, P.CBORE_FLOOR_Z + 1.8, 160, 6.0)
    for k, (hx, hy) in P.PCB_HOLES.items():
        x, y, _ = P.board_to_hand(hx, hy)
        acc["PCB screw %s (driver d=4.5)" % k] = zcyl(x, y, P.SEAT_Z + P.PCB_T + 1.4, 160, 4.5)
    for k, (cx, cy) in P.CAM_INSERTS.items():
        acc["bracket screw %s (hex key d=6)" % k] = zcyl(cx, cy, P.SEAT_Z + P.BRK["base_t"] + 3.1, 160, 6.0)
    bx, by, _ = P.board_to_hand(*P.BOOT_XY)
    acc["BOOT button SW1 (fingertip d=10)"] = zcyl(bx, by, P.SEAT_Z + P.PCB_T + 1.6, 160, 10.0)
    mx, my, _ = P.board_to_hand(*P.MK1_XY)
    mk_z0 = P.SEAT_Z + P.PCB_T + P.MK1_TOP_Z + 0.05
    # Ø4.0 mm vertical acoustic aperture (8x the Ø0.50 mm ZTS6216 port, fits inside the 5.25 mm J1-J2 gap)
    acc["MK1 top-port mic (acoustic d=4)"] = zcyl(mx, my, mk_z0, 160, 4.0)
    latch_xy = {}
    for k, (side, yb) in P.GH_CENTRES_Y.items():
        fx = P.PCB_ORIGIN[0] + (P.GH_FACE_X[side] - 2.5 if side == "L" else P.GH_FACE_X[side] + 2.5)
        latch_xy[k] = (fx, P.PCB_ORIGIN[1] + yb)
        acc["latch %s (fingertip d=8)" % k] = zcyl(fx, P.PCB_ORIGIN[1] + yb, P.PCB_ORIGIN[2] + P.PCB_T + 4.6, 160, 8.0)
    AC = {}
    for k, c in acc.items():
        hits = {}
        for bn, b in blockers.items():
            if bbox_gap(c, b) > 0:
                continue
            v = inter_volume(c, b)
            if v is None:
                v = float(c.contains(samples(b, 0.5)).sum())
            if v and v > 0.01:
                hits[bn] = round(v, 2)
        AC[k] = hits
    R["access"] = AC
    # MK1 top-port MEMS mic open-air clearance vs mount/camera/plugs/cables:
    # both a Ø6 mm vertical cylinder (12x the Ø0.50 mm ZTS6216 port) AND a 60-deg upward acoustic cone
    # (d0=3 mm -> d1=37.6 mm at +30 mm height)
    mk_cyl6 = zcyl(mx, my, mk_z0, 160, 6.0)
    mk_cone = zcone_frustum(mx, my, mk_z0, mk_z0 + 30.0, 3.0, 3.0 + 2.0 * 30.0 * math.tan(math.radians(30.0)))
    mk_blockers = {"saddle": saddle, "bracket": bracket, "camera": camera}
    mk_blockers.update({"plug_" + k: v for k, v in plugs.items()})
    mk_blockers.update({"cable_" + k: v for k, v in cables_fixed.items()})
    mk_cyl_hits, mk_cone_hits = {}, {}
    for bn, bm in mk_blockers.items():
        pr_c = pair(mk_cyl6, bm)
        if (pr_c["volume_mm3"] or 0.0) > 0.001:
            mk_cyl_hits[bn] = pr_c["volume_mm3"]
        pr_k = pair(mk_cone, bm)
        if (pr_k["volume_mm3"] or 0.0) > 0.001:
            mk_cone_hits[bn] = pr_k["volume_mm3"]
    R["mk1_acoustic"] = {
        "hand_xyz": [round(mx, 2), round(my, 2), round(mk_z0, 2)],
        "cylinder_d4_all_hits": AC["MK1 top-port mic (acoustic d=4)"],
        "cylinder_d6_mount_hits_mm3": mk_cyl_hits,
        "cone_60deg_h30_hits_mm3": mk_cone_hits,
    }
    # latch zones: the Ø8 cylinder over each latch, Ø10 over BOOT, and Ø8 over MK1, extended down to
    # the seat, against the camera and USB cables (neither may lie on or next to a plug, BOOT, or MK1)
    LZ = {}
    zones = {"latch " + k: zcyl(x, y, P.SEAT_Z, 160, 8.0) for k, (x, y) in latch_xy.items()}
    zones["BOOT"] = zcyl(bx, by, P.SEAT_Z, 160, 10.0)
    zones["MK1"] = zcyl(mx, my, P.SEAT_Z, 160, 8.0)
    for zn, z in zones.items():
        for cn in ("CAM", "USB"):
            c = cables_fixed[cn]
            v = inter_volume(c, z) or 0.0
            d = Dist(z).min_dist(c)
            LZ["%s | cable %s" % (zn, cn)] = {"volume_mm3": round(v, 3), "min_dist_mm": round(0.0 if v > 0.001 else d, 2)}
    R["latch_zones"] = LZ
    los = {}
    scene = concat([saddle, bracket, camera, plugs["USB"]] + list(cables_fixed.values()))
    lz = P.SEAT_Z + P.PCB_T + 0.6
    for led_name, lxy in (("D2_STAT", P.LED_STATUS_XY), ("D3_FAULT", P.LED_FAULT_XY)):
        lx, ly, _ = P.board_to_hand(*lxy)
        for name, dv in (("above", (0, 0, 1)), ("behind_30deg_up", (0, -math.cos(math.radians(30)), math.sin(math.radians(30)))),
                         ("left_behind_30deg_up", (-0.5, -0.75, 0.43))):
            dv = np.array(dv) / np.linalg.norm(dv)
            hit = scene.ray.intersects_any([[lx, ly, lz + 0.3]], [dv])[0]
            los["%s_%s" % (led_name, name)] = "blocked" if hit else "clear"
    R["led_line_of_sight"] = los

    # ---------------------------------------------------------------- keep-outs
    G = {}
    k1 = box(4.5, 44.5, -28.0, 12.0, P.SEAT_Z + 0.01, 70.0)
    for on in ("saddle", "pcb"):
        G["K1 | " + on] = round(inter_volume(ours[on], k1) or 0.0, 3)
    for k, c in cables_fixed.items():
        if k != "CAM":
            G["K1 | cable " + k] = round(inter_volume(c, k1) or 0.0, 3)
    for k, env in plugs.items():
        G["K1 | plug " + k] = round(inter_volume(env, k1) or 0.0, 3)
    bb = np.vstack([bracket.bounds, camera.bounds])
    G["bracket+camera bbox (x0,y0,z0,x1,y1,z1)"] = [round(v, 1) for v in list(bb.min(0)) + list(bb.max(0))]
    k2 = k2_pyramid()
    for on in ("saddle", "pcb", "bracket"):
        G["K2 | " + on] = round(inter_volume(ours[on], k2) or 0.0, 3)
    for k, env in plugs.items():
        G["K2 | plug " + k] = round(inter_volume(env, k2) or 0.0, 3)
    for k, c in cables_all.items():
        G["K2 | cable %s (whole route)" % k] = round(inter_volume(c, k2) or 0.0, 2)
    for k, c in cables_fixed.items():
        G["K2 | cable %s (part fixed on the saddle)" % k] = round(inter_volume(c, k2) or 0.0, 3)
    for hn in ("Top_Shell", "Hand_Plate", "Wrist_Interface", "Palm_Shell"):
        G["K2 | hand " + hn] = round(inter_volume(hand[hn], k2) or 0.0, 1)
    R["keepouts"] = G

    # ---------------------------------------------------------------- camera view of the fingers
    H = {}
    r, u, d = (np.array(a) for a in P.cam_axes())
    C0 = np.array(P.LENS_C)
    occ_ours = {"saddle": saddle, "bracket": bracket, "pcb": pcb, "cables": concat(list(cables_all.values()))}
    for pose, idx in (("open", 0), ("30%", 3), ("half", 5), ("closed", 10)):
        f = P.CLOSED[0] * idx / 10.0, P.CLOSED[1] * idx / 10.0
        hand_scene = concat(list(hand.values()) + [fingers[n][idx] for n in P.FINGERS])
        for n in P.FINGERS:
            for lab, (yf, zf) in (("tip", (P.TIP_Y + 0.5, 2.0)), ("nail", (80.0, 14.0)), ("pad", (82.0, -10.5)),
                                  ("pip", (P.PIP_Y, 14.0))):
                p = np.array(P.finger_point(n, yf, zf, f[0], f[1]))
                v = p - C0
                dist = float(np.linalg.norm(v))
                vx, vy, vz = v @ r, v @ u, v @ d
                h_ang = math.degrees(math.atan2(vx, vz))
                v_ang = math.degrees(math.atan2(vy, vz))
                dirn = v / dist
                blocked_ours = []
                for on, om in occ_ours.items():
                    loc, _, _ = om.ray.intersects_location([C0], [dirn])
                    if len(loc) and np.min(np.linalg.norm(loc - C0, axis=1)) < dist - 2.0:
                        blocked_ours.append(on)
                # visible = the first hand surface the ray meets lies within 3 mm of the point (the points sit
                # 0.5 mm under the finger's surface, so a grazing ray meets that surface just before them)
                loc, _, _ = hand_scene.ray.intersects_location([C0], [dirn])
                first = loc[np.argmin(np.linalg.norm(loc - C0, axis=1))] if len(loc) else None
                # inside the image of a typical module (IMG_HFOV x IMG_VFOV, rectilinear)
                in_img = bool(vz > 0 and abs(vx / vz) <= math.tan(math.radians(P.IMG_HFOV / 2))
                              and abs(vy / vz) <= math.tan(math.radians(P.IMG_VFOV / 2)))
                H["%s %s %s" % (pose, n, lab)] = {
                    "h_deg": round(h_ang, 1), "v_deg": round(v_ang, 1), "dist_mm": round(dist, 1),
                    "inside_k2": bool(vz > 0 and abs(h_ang) <= P.CAM_HFOV / 2 and abs(v_ang) <= P.CAM_VFOV / 2),
                    "in_image": in_img,
                    "blocked_by_mount_or_cables": blocked_ours,
                    "visible": bool(first is None or np.linalg.norm(first - p) < 3.0)}
    R["camera_view"] = H

    # ---------------------------------------------------------------- MCP slack loops left standing up
    ML = {}
    routes = P.cable_routes()
    for k, n, a_idx in (("F2", "index", 5), ("F3", "middle", 6), ("F4", "ring", 6)):
        a = routes[k][a_idx]                                 # last point on the saddle
        b = P.finger_point(n, 30.0, 15.5)                    # first fixing on the proximal phalanx
        pts, hump = arc_points(a, b, 22.0, (0.0, 0.0, 1.0))
        loop = tube([tuple(p) for p in pts], P.CABLE_R["F"])
        v = inter_volume(loop, k2) or 0.0
        rel = pts - C0
        vz_ = rel @ d
        ok_ = vz_ > 0
        img = ok_ & (np.abs((rel @ r) / np.where(ok_, vz_, 1)) <= math.tan(math.radians(P.IMG_HFOV / 2))) & \
            (np.abs((rel @ u) / np.where(ok_, vz_, 1)) <= math.tan(math.radians(P.IMG_VFOV / 2)))
        ML[k] = {"from": [round(c_, 1) for c_ in a], "to": [round(c_, 1) for c_ in b], "hump_mm": round(hump, 1),
                 "top_z": round(float(pts[:, 2].max()), 1), "in_k2_mm3": round(v, 2),
                 "share_of_loop_in_image_pct": round(100.0 * float(img.mean()), 0)}
    R["mcp_loops"] = ML

    # ---------------------------------------------------------------- cables
    if full:
        CB = {}
        flex = 14.5 * math.radians(P.CLOSED[0]) + 14.0 * math.radians(P.CLOSED[1])
        for k, pts in P.cable_routes().items():
            L = sum(math.dist(a, b) for a, b in zip(pts[:-1], pts[1:]))
            if k.startswith("F"):
                CB[k] = {"route_open_mm": round(L, 1), "flex_allowance_mm": round(flex, 1),
                         "cut_length_mm": int(5 * math.ceil((L + flex + 15.0) / 5.0))}
            else:
                CB[k] = {"route_to_arm_mm": round(L, 1)}
        R["cables"] = CB

    # ---------------------------------------------------------------- SO-101 wrist sweeps
    if SOARM:
        R["wrist"] = wrist_sweeps(saddle, bracket, camera, pcb, plugs, cables_fixed, hand, fingers)
    return R


def xf(pts, T):
    return pts @ T[:3, :3].T + T[:3, 3]


def wrist_sweeps(saddle, bracket, camera, pcb, plugs, cables_fixed, hand, fingers):
    log("wrist sweeps")
    arm = SO101(SOARM)
    sp = 1.2
    mount_pts = np.vstack([samples(m, sp) for m in [saddle, bracket, camera, pcb] + list(plugs.values()) +
                           [cables_fixed[k] for k in ("F1", "F2", "F3", "F4")]])
    hand_pts = np.vstack([samples(m, sp) for m in list(hand.values()) + [fingers[n][0] for n in P.FINGERS]
                          + [fingers[n][10] for n in P.FINGERS]])
    Hm = arm.hand_to_grip
    mount_g = xf(mount_pts, Hm)
    hand_g = xf(hand_pts, Hm)
    wrist_tree = cKDTree(np.vstack([samples(m, sp) for m in arm.links["wrist_link"]]))
    lower_tree = cKDTree(np.vstack([samples(m, sp) for m in arm.links["lower_arm_link"]]))
    out = {"method": "surface samples every ~%.1f mm; contact = closest samples < 1.5 mm" % sp,
           "hand_to_gripper_frame": "roll axis = gripper z, hand +Y = gripper -z, SO-ARM interface horn face "
                                    "(hand Y -114.2) = follower horn face (z +1.0); roll angle measured from "
                                    "hand +Z (dorsal) = gripper +y"}
    # 1) roll only: hand + mount against the wrist link (roll servo + wrist_roll_pitch)
    roll = {}
    for deg in range(0, 360, 10):
        T = arm.grip_from_wrist(0.0)          # wrist link fixed, hand turned instead
        Rh = rotz(math.radians(deg))
        dm = wrist_tree.query(xf(xf(mount_g, Rh), np.linalg.inv(T)), k=1, workers=4)[0].min()
        dh = wrist_tree.query(xf(xf(hand_g, Rh), np.linalg.inv(T)), k=1, workers=4)[0].min()
        roll[deg] = (round(float(dm), 1), round(float(dh), 1))
    out["roll_vs_wrist_link_min_clearance_mm"] = {"mount_min": min(v[0] for v in roll.values()),
                                                  "hand_min": min(v[1] for v in roll.values()),
                                                  "per_10deg_(mount,hand)": roll}
    # 2) flex x roll: against the lower arm (under_arm, wrist motor holder, wrist-flex servo)
    lo, hi = arm.limits["wrist_flex"]
    flexes = np.arange(lo, hi + 1e-9, math.radians(5.0))
    table = {}
    worst_new = []
    for deg in range(0, 360, 15):
        Rh = rotz(math.radians(deg))
        mg = xf(mount_g, Rh)
        hg = xf(hand_g, Rh)
        free_m, free_h = [], []
        for qf in flexes:
            T = np.linalg.inv(arm.grip_from_lower(0.0, qf))   # gripper -> lower arm
            dm = lower_tree.query(xf(mg, T), k=1, distance_upper_bound=3.0, workers=4)[0].min()
            dh = lower_tree.query(xf(hg, T), k=1, distance_upper_bound=3.0, workers=4)[0].min()
            free_m.append(dm >= 1.5)
            free_h.append(dh >= 1.5)
            if dm < 1.5 and dh >= 1.5:
                worst_new.append((deg, round(math.degrees(qf), 1)))

        def rng(free):
            fr = [round(math.degrees(q), 1) for q, f in zip(flexes, free) if f]
            return [min(fr), max(fr)] if fr else None
        table[deg] = {"hand_only_free_flex_deg": rng(free_h),
                      "hand_with_mount_free_flex_deg": rng([a and b for a, b in zip(free_m, free_h)]),
                      "n_poses_mount_contact_hand_free": int(sum((not a) and b for a, b in zip(free_m, free_h)))}
    out["flex_range_vs_lower_arm"] = {"flex_limits_deg": [round(math.degrees(lo), 1), round(math.degrees(hi), 1)],
                                      "per_roll_15deg": table,
                                      "poses_where_only_the_mount_or_camera_collides": worst_new}
    return out


if __name__ == "__main__":
    for v in VARIANTS:
        check_variant(v)
    log("done")
