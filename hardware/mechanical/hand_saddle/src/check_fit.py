# Exact (B-rep) fit probes in FreeCAD: pegs in the wells, screw length against the real pilot-hole
# depth, PCB holes / connectors read back from the board STEP, seat support, section thicknesses.
# The pairwise interference, clearance, access, keep-out, camera-view and sweep checks are mesh
# based (check_mesh.py), because B-rep distance queries on these parts take far too long.
#
#   WORK=<build_mount.py scratch dir> freecadcmd check_fit.py
#
# Writes WORK/<variant>/fit_exact.json.
import json
import math
import os
import sys
import time

import FreeCAD
import Part
from FreeCAD import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

WORK = os.environ["WORK"]
VARIANTS = os.environ.get("VARIANTS", " ".join(P.VARIANTS)).split()
PCB_STEP = os.environ.get(
    "PCB_STEP",
    os.path.normpath(os.path.join(HERE, "..", "..", "..", "fsr_usb_stm32g431", "hardware", "production", "fsr_usb_stm32g431.step")),
)
T0 = time.time()


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


def V(*a):
    return Vector(*a)


def brep(path):
    s = Part.Shape()
    s.read(path)
    return s


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def cyl(x, y, z0, z1, d):
    return Part.makeCylinder(d / 2.0, z1 - z0, V(x, y, z0))


def tube(pts, r):
    segs = []
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = V(*a), V(*b)
        L = (b - a).Length
        if L < 1e-6:
            continue
        segs.append(Part.makeCylinder(r, L, a, b - a))
    for p in pts[1:-1]:
        segs.append(Part.makeSphere(r, V(*p)))
    return segs[0].fuse(segs[1:]) if len(segs) > 1 else segs[0]


def inter(a, b):
    """(intersection volume mm3, minimum distance mm)."""
    try:
        v = a.common(b).Volume
    except Exception:          # noqa: BLE001
        v = float("nan")
    try:
        d = a.distToShape(b)[0]
    except Exception:          # noqa: BLE001
        d = float("nan")
    return round(v, 3), round(d, 3)


def r3(v):
    return [round(c, 2) for c in v]


def check_variant(variant):
    wd = os.path.join(WORK, variant)
    R = {"variant": variant}
    S = {k: brep(os.path.join(wd, k + ".brep")) for k in ("saddle", "bracket", "pcb", "camera")}
    hand = {k: brep(os.path.join(wd, "hand_%s.brep" % k)) for k in
            ("Top_Shell", "Hand_Plate", "Wrist_Interface", "Palm_Shell", "SO_ARM_Interface")}
    screws = P.HAND_VERSIONS[variant]["screws"]

    ours = {"saddle": S["saddle"], "bracket": S["bracket"]}
    # ---------------------------------------------------------------- B. pegs in the wells
    log(variant, "pegs and screws")
    top = hand["Top_Shell"]
    B = {}
    sad = S["saddle"]
    for k, (sx, sy) in screws.items():
        peg = sad.common(cyl(sx, sy, P.WELL_FLOOR_Z - 1, 26.0, 7.0))
        # the well in the top shell, read from its B-rep faces: Z-axis cylinders near (sx, sy)
        wells, floors = [], []
        for f in top.Faces:
            srf = f.Surface
            bb = f.BoundBox
            if isinstance(srf, Part.Cylinder) and abs(abs(srf.Axis.z) - 1) < 1e-6:
                c = srf.Center
                if math.hypot(c.x - sx, c.y - sy) < 1.0 and 2.0 < srf.Radius < 3.5:
                    wells.append((round(srf.Radius, 3), round(c.x, 3), round(c.y, 3), round(bb.ZMin, 2), round(bb.ZMax, 2)))
            elif isinstance(srf, Part.Plane) and abs(abs(srf.Axis.z) - 1) < 1e-6:
                if bb.XMin < sx < bb.XMax and bb.YMin < sy < bb.YMax and 15.0 < bb.ZMin < 22.0:
                    floors.append(round(bb.ZMin, 3))
        main = max(wells, key=lambda w: w[4] - w[3]) if wells else None
        B[k] = {"peg_bottom_z": round(peg.BoundBox.ZMin, 3), "peg_d": P.PEG_D,
                "well_cylinders_(r,x,y,z0,z1)": wells, "well_floor_z": floors,
                "radial_gap_mm": None if not main else round(main[0] - P.PEG_D / 2, 3),
                "peg_axis_offset_mm": None if not main else round(math.hypot(main[1] - sx, main[2] - sy), 3),
                "peg_bottom_minus_floor_mm": round(peg.BoundBox.ZMin - max(floors), 3) if floors else None}
    R["pegs"] = B

    # ---------------------------------------------------------------- C. screws in the pilots
    C = {}
    for k, (sx, sy) in screws.items():
        rigid = hand["Wrist_Interface"] if k in ("S1", "S2") else hand["Hand_Plate"]
        # the Ø2.0 pilot read from the B-rep: vertical cylindrical faces of radius 1.0 on the axis
        cyl_faces = []
        for f in rigid.Faces:
            srf = f.Surface
            if isinstance(srf, Part.Cylinder) and abs(abs(srf.Axis.z) - 1) < 1e-6 and abs(srf.Radius - 1.0) < 0.05 \
                    and math.hypot(srf.Center.x - sx, srf.Center.y - sy) < 0.2:
                cyl_faces.append((round(f.BoundBox.ZMin, 2), round(f.BoundBox.ZMax, 2)))
        cyl_bottom = min(z0 for z0, _ in cyl_faces) if cyl_faces else None
        # depth of the pilot hole: walk down the axis until we are inside material
        z_top = None
        z_bot = None
        z = 18.0
        inside_prev = rigid.isInside(V(sx, sy, z), 0.01, True)
        while z > -5.0:
            ins = rigid.isInside(V(sx, sy, z), 0.01, True)
            # entering the rigid part's surface (pilot top): material around the axis at r=1.3
            if z_top is None and rigid.isInside(V(sx + 1.3, sy, z), 0.01, True):
                z_top = z
            if ins and not inside_prev and z_bot is None and z < 15.0:
                z_bot = z
            inside_prev = ins
            if z_bot is not None:
                break
            z -= 0.05
        shank = cyl(sx, sy, P.CBORE_FLOOR_Z - P.SCREW_LEN, P.CBORE_FLOOR_Z, 2.5)
        tip = P.CBORE_FLOOR_Z - P.SCREW_LEN
        C[k] = {"rigid_part": "Wrist_Interface" if k in ("S1", "S2") else "Hand_Plate",
                "pilot_top_z": None if z_top is None else round(z_top, 2),
                "pilot_bottom_z": None if z_bot is None else round(z_bot, 2),
                "pilot_cylinder_faces_z": cyl_faces,
                "pilot_cylinder_bottom_z": cyl_bottom,
                "screw_tip_z": round(tip, 2),
                "tip_to_cylinder_bottom_mm": None if cyl_bottom is None else round(tip - cyl_bottom, 2),
                "alt_screw": {"length": P.SCREW_LEN_ALT, "tip_z": round(P.CBORE_FLOOR_Z - P.SCREW_LEN_ALT, 2),
                              "thread_engagement_mm": None if z_top is None else round(z_top - (P.CBORE_FLOOR_Z - P.SCREW_LEN_ALT), 2)},
                "thread_engagement_mm": None if z_top is None else round(z_top - tip, 2),
                "tip_to_pilot_bottom_mm": None if z_bot is None else round(tip - z_bot, 2),
                "shank_vs_top_shell": inter(shank, top.common(cyl(sx, sy, 0.0, 32.0, 10.0))),
                "shank_vs_rigid_part_mm3": round(shank.common(rigid).Volume, 2)}
    R["screws"] = C

    # ---------------------------------------------------------------- D. PCB against the STEP and the seat
    log(variant, "PCB interface")
    pcb_raw = brep(os.path.join(wd, "pcb.brep"))
    D = {}
    board = max(pcb_raw.Solids, key=lambda s: s.Volume)
    holes = []
    for f in board.Faces:
        if isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - 1.1) < 0.05:
            c = f.Surface.Center
            holes.append((round(c.x, 3), round(c.y, 3)))
    holes = sorted(set(holes))
    want = sorted(tuple(round(c, 3) for c in P.board_to_hand(x, y)[:2]) for x, y in P.PCB_HOLES.values())
    D["board_bbox"] = r3([board.BoundBox.XMin, board.BoundBox.XMax, board.BoundBox.YMin, board.BoundBox.YMax,
                         board.BoundBox.ZMin, board.BoundBox.ZMax])
    D["m2_holes_in_step"] = holes
    D["m2_inserts_in_saddle"] = want
    D["hole_to_insert_max_offset"] = round(max(min(math.dist(h, w) for h in holes) for w in want), 4) if holes else None
    seat_above = sad.common(box(P.PCB_ORIGIN[0], P.PCB_ORIGIN[0] + P.PCB_W, P.PCB_ORIGIN[1], P.PCB_ORIGIN[1] + P.PCB_L,
                                P.SEAT_Z, P.SEAT_Z + 20)).Volume
    # support under the board: fraction of the outline with saddle material in the 0.3 mm below the seat
    n_in = n_tot = 0
    nx, ny = int(round(P.PCB_W)) + 1, int(round(P.PCB_L)) + 1
    dx, dy = (P.PCB_W - 1.0) / (nx - 1), (P.PCB_L - 1.0) / (ny - 1)
    for i in range(nx):
        for j in range(ny):
            x, y = P.PCB_ORIGIN[0] + 0.5 + i * dx, P.PCB_ORIGIN[1] + 0.5 + j * dy
            n_tot += 1
            n_in += sad.isInside(V(x, y, P.SEAT_Z - 0.2), 0.01, True)
    D["saddle_material_above_seat_mm3"] = round(seat_above, 3)
    D["board_area_supported_pct"] = round(100.0 * n_in / n_tot, 1)
    # exact OCC B-rep interference between ALL solids of fsr_usb_stm32g431.step and saddle / brackets / cameras
    D["brep_pcb_vs_saddle_mm3"] = round(sum(s.common(sad).Volume for s in pcb_raw.Solids), 4)
    for c in P.CAMERAS:
        sfx = "" if c == P.CAMERA else "_" + c
        br_c = brep(os.path.join(wd, "bracket%s.brep" % sfx))
        ca_c = brep(os.path.join(wd, "camera%s.brep" % sfx))
        D["brep_pcb_vs_bracket_%s" % c] = inter(pcb_raw, br_c)
        D["brep_pcb_vs_camera_%s" % c] = inter(pcb_raw, ca_c)
    # connectors and USB from the STEP (filtered cleanly so LQFP-48 U1 does not collide with GH)
    gh = [s for s in pcb_raw.Solids if 63.0 < s.Volume < 66.0 and s.BoundBox.ZMax > P.SEAT_Z + P.PCB_T + 3.5]
    D["gh_bodies"] = [r3([s.BoundBox.XMin, s.BoundBox.XMax, s.BoundBox.YMin, s.BoundBox.YMax, s.BoundBox.ZMax]) for s in gh]
    usb = [s for s in pcb_raw.Solids if s.BoundBox.YMin < P.PCB_ORIGIN[1] + 0.1 and s.BoundBox.XLength > 4]
    D["usb_parts_ymin"] = sorted(round(s.BoundBox.YMin, 2) for s in usb)
    D["pcb_top_z_max"] = round(pcb_raw.BoundBox.ZMax, 2)
    # Bottom test pads TP1-TP6 metal-fastener isolation (exact B-rep distance to all metal parts)
    metal = {k: brep(os.path.join(wd, k + ".brep")) for k in ("inserts", "screws_pcb", "screws_shell", "screws_cam")}
    tp_res = {}
    for ref, (tx, ty) in sorted(P.BOTTOM_TEST_PADS.items()):
        hx, hy, hz = P.board_to_hand(tx, ty, 0.0)
        pad_disc = cyl(hx, hy, hz - 0.05, hz + 0.05, 1.0)
        dists = {mk: round(pad_disc.distToShape(ms)[0], 2) for mk, ms in metal.items()}
        tp_res[ref] = {"hand_xy": [round(hx, 2), round(hy, 2)], "min_dist_mm": min(dists.values()), "per_metal_mm": dists}
    D["bottom_test_pads_isolation"] = tp_res
    R["pcb"] = D

    # ---------------------------------------------------------------- I. section thickness at anchors
    import numpy as np
    hm = np.load(os.path.join(wd, "top_shell_heightmap.npy"))
    gx, gy, gz = hm

    def shell_z(x, y):
        i = np.argmin(np.abs(gx[0] - x))
        j = np.argmin(np.abs(gy[:, 0] - y))
        return float(gz[j, i])
    I = {}
    tunnel_bottom = P.SEAT_Z - P.GROOVE_D - P.TIE["tunnel_gap"] - P.TIE["tunnel_h"]
    for k, (ax, ay, aa) in P.ANCHORS.items():
        gw = P.GROOVE_W_CAM if k.startswith("CAM") else P.GROOVE_W
        s = gw / 2 + P.TIE["web"] + P.TIE["slot_w"] / 2
        nx, ny = -math.sin(math.radians(aa)), math.cos(math.radians(aa))
        zs = [shell_z(ax + sg * s * nx, ay + sg * s * ny) for sg in (-1, 0, 1)]
        I[k] = {"tunnel_floor_mm": round(tunnel_bottom - (max(zs) + P.GAP), 2)}
    ua = P.USB_ANCHOR
    I["USB"] = {"tunnel_floor_mm": round(ua["tunnel_top"] - ua["tunnel_h"] - (max(shell_z(ua["xc"] + dx, ua["yc"]) for dx in
                                                                                 (-ua["span"] / 2, 0, ua["span"] / 2)) + P.GAP), 2)}
    I["USB anchor bridge"] = {"bridge_thickness_mm": round(P.USB_CHANNEL["anchor_z"] - ua["tunnel_top"], 2)}
    for i_, (x0, x1, y0, y1) in enumerate(P.USB_LEG_RELIEF["rects"]):
        xs_ = [P.PCB_ORIGIN[0] + x for x in (x0, (x0 + x1) / 2, x1)]
        ys_ = [P.PCB_ORIGIN[1] + y for y in (y0, (y0 + y1) / 2, y1)]
        I["USB leg relief %d" % (i_ + 1)] = {"floor_below_relief_mm": round(
            P.SEAT_Z - P.USB_LEG_RELIEF["depth"] - (max(shell_z(x, y) for x in xs_ for y in ys_) + P.GAP), 2)}
    for k, (cx, cy) in P.CAM_INSERTS.items():
        I["insert " + k] = {"floor_below_insert_hole_mm": round(P.SEAT_Z - P.INSERT_M3_DEPTH - (shell_z(cx, cy) + P.GAP), 2)}
    for k, (hx, hy) in P.PCB_HOLES.items():
        x, y, _ = P.board_to_hand(hx, hy)
        I["insert " + k] = {"floor_below_insert_hole_mm": round(P.SEAT_Z - P.INSERT_M2_DEPTH - (shell_z(x, y) + P.GAP), 2)}
    uc = P.USB_CHANNEL
    I["usb channel floor"] = {"min_thickness_mm": round(uc["z"] - (max(shell_z(x, y) for x in (uc["x0"], (uc["x0"] + uc["x1"]) / 2, uc["x1"]) for y in (uc["y0"], uc["y1"], -77)) + P.GAP), 2)}
    R["sections"] = I
    R["volumes_cm3"] = {"saddle": round(ours["saddle"].Volume / 1000.0, 3)}
    for c in P.CAMERAS:
        sfx = "" if c == P.CAMERA else "_" + c
        R["volumes_cm3"]["bracket_" + c] = round(brep(os.path.join(wd, "bracket%s.brep" % sfx)).Volume / 1000.0, 3)
    with open(os.path.join(wd, "fit_exact.json"), "w") as fh:
        json.dump(R, fh, indent=1)
    log(variant, "exact probes written")


for v in VARIANTS:
    check_variant(v)
log("done")
