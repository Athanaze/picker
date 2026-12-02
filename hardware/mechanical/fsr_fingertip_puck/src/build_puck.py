"""Parametric FreeCAD builder for the Amazing Hand FSR400B fingertip actuator system.

Generates watertight, zero-support STEP + STL files in exact print orientation (ZMin = 0.000 mm):
  1. fsr400b_dome_puck.stl / .step         (Part A: standalone TPU 85A-95A actuator puck)
  2. fingertip_fsr_sleeve.stl / .step      (Part B: slip-on TPU 85A-95A fingertip cap, +X right-exit tail channel)
  3. fingertip_fsr_sleeve_mirror.stl/.step (Part B-Mirror: mirrored -X left-exit sleeve for clean 4-finger routing)
  4. fsr400b_silicone_mold.stl / .step     (Part C: 2-cavity PETG mold plate for Shore 00-30 / 10A silicone pucks)
  5. fsr400b_backing_shim.stl / .step      (Companion contoured rigid PETG backing shim for flat FSR seating)

Also exports hand-frame assembly & reference STLs into $WORK for automated fit verification
(check_fit.py) and Blender Cycles rendering (render_puck.py).

Usage:
  AH_MAIN=<path to AmazingHand clone> WORK=<scratch dir> OUT=<pkg dir> freecadcmd build_puck.py
"""
import math
import os
import sys
import time

import FreeCAD as App
import Mesh
import MeshPart
import Part
from FreeCAD import Matrix, Rotation, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

AH_MAIN = os.environ["AH_MAIN"]
WORK = os.environ["WORK"]
OUT = os.environ["OUT"]
os.makedirs(WORK, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

T0 = time.time()


def log(*args):
    print("[%6.2fs]" % (time.time() - T0), *args, flush=True)


def V(x, y, z):
    return Vector(float(x), float(y), float(z))


def pad_placement():
    """Return FreeCAD Placement mapping local Pad Frame (u, v, w) -> Hand Frame (X, Y, Z)."""
    o, u, v, w = P.pad_basis()
    m = Matrix(
        u[0], v[0], w[0], o[0],
        u[1], v[1], w[1], o[1],
        u[2], v[2], w[2], o[2],
        0.0,  0.0,  0.0,  1.0,
    )
    return App.Placement(m)


def export_part(shape, stem, out_dir=OUT, lin_def=0.02, ang_def=0.12):
    """Export both STEP and high-resolution binary STL; verify ZMin & validity."""
    bb = shape.BoundBox
    step_p = os.path.join(out_dir, stem + ".step")
    stl_p = os.path.join(out_dir, stem + ".stl")
    shape.exportStep(step_p)
    mesh = MeshPart.meshFromShape(
        Shape=shape, LinearDeflection=lin_def, AngularDeflection=ang_def, Relative=False
    )
    mesh.write(stl_p)
    log(
        f"exported {stem}: vol={shape.Volume:.2f} mm3, "
        f"bbox=[{bb.XMin:.3f}..{bb.XMax:.3f}, {bb.YMin:.3f}..{bb.YMax:.3f}, {bb.ZMin:.3f}..{bb.ZMax:.3f}], "
        f"solids={len(shape.Solids)}, valid={shape.isValid()}, tris={mesh.CountFacets}"
    )
    return stl_p, step_p


def export_stl_only(shape, path, lin_def=0.025, ang_def=0.15):
    mesh = MeshPart.meshFromShape(
        Shape=shape, LinearDeflection=lin_def, AngularDeflection=ang_def, Relative=False
    )
    mesh.write(path)
    return path


def z_center_for_y(y):
    """Smooth interior reference axis Z(Y) staying well inside Distal_Shell for all Y in [62, 93.4]."""
    return max(-0.72, -0.72 + 0.105 * (84.0 - y))


def sample_distal_shell_envelope(shell, y_vals, n_ang=72):
    """Extract clean symmetric outer polar envelope r(y, theta) from real Amazing Hand Distal_Shell.step.

    Bridges smoothly over the recessed lateral pin counterbores (Y in [71.0, 78.0]) so the slip-on
    sleeve glides over the fingertip without snagging or interfering.
    """
    thetas = [2.0 * math.pi * k / n_ang for k in range(n_ang)]
    half_bin = math.pi / n_ang

    raw = {}
    for y in y_vals:
        zc = z_center_for_y(y)
        wires = shell.slice(V(0, 1, 0), float(y))
        if not wires:
            raw[y] = [0.0] * n_ang
            continue
        # Use outermost wire (largest bounding area)
        outer = max(wires, key=lambda w: w.BoundBox.XLength * w.BoundBox.ZLength)
        pts = []
        for e in outer.Edges:
            n_seg = max(24, int(e.Length / 0.25))
            pts.extend(e.discretize(n_seg))
        # Convert to polar (angle, radius) around (0, zc)
        pol = []
        for p in pts:
            ang = math.atan2(p.z - zc, p.x)
            if ang < 0:
                ang += 2.0 * math.pi
            pol.append((ang, math.hypot(p.x, p.z - zc)))
        pol.sort(key=lambda t: t[0])

        # For each theta bin, find exact max radius inside angular neighborhood (or interpolate)
        rs = []
        for th in thetas:
            cands = []
            for a, r in pol:
                da = abs(a - th)
                if da > math.pi:
                    da = 2.0 * math.pi - da
                if da <= half_bin * 1.65:
                    cands.append(r)
            if cands:
                rs.append(max(cands))
            else:
                # Fallback nearest-angle linear interpolation
                best = min(pol, key=lambda t: min(abs(t[0] - th), 2.0 * math.pi - abs(t[0] - th)))
                rs.append(best[1])

        # Enforce exact X-symmetry: angle theta <-> (pi - theta) mod 2pi
        sym = [0.0] * n_ang
        for k in range(n_ang):
            km = (n_ang // 2 - k) % n_ang
            sym[k] = max(rs[k], rs[km])
        raw[y] = sym

    # Bridge across the lateral pin counterbore recess (Y in [71.0, 78.2])
    y_lo = max(y for y in y_vals if y <= 70.6)
    y_hi = min(y for y in y_vals if y >= 78.2)
    for y in y_vals:
        if y_lo < y < y_hi:
            t = (y - y_lo) / (y_hi - y_lo)
            for k in range(n_ang):
                r_interp = (1.0 - t) * raw[y_lo][k] + t * raw[y_hi][k]
                if r_interp > raw[y][k]:
                    raw[y][k] = r_interp

    # Gentle circular smoothing (3-tap weighted, preserving max envelope by +0.02 mm safety)
    smoothed = {}
    for y in y_vals:
        r0 = raw[y]
        r1 = []
        for k in range(n_ang):
            avg = 0.2 * r0[(k - 1) % n_ang] + 0.6 * r0[k] + 0.2 * r0[(k + 1) % n_ang]
            r1.append(max(r0[k], avg))
        smoothed[y] = r1

    return thetas, smoothed


def make_closed_bspline_wire(y, zc, thetas, radii):
    pts = [V(r * math.cos(th), y, zc + r * math.sin(th)) for th, r in zip(thetas, radii)]
    bs = Part.BSplineCurve()
    bs.interpolate(pts, PeriodicFlag=True)
    return Part.Wire([bs.toShape()])


# ==============================================================================
# Reference Model: Interlink FSR400B Short Tail (Disc + R=7.2 mm Curved Tail + Pins)
# ==============================================================================
def build_fsr400b_reference():
    """Build accurate multi-part CAD model of Interlink FSR400B Short Tail in Hand Frame."""
    pl = pad_placement()

    # 1. Outer disc (Ø 7.62 x 0.30 mm)
    r_out = P.FSR_OUTER_D / 2.0
    r_act = P.FSR_ACTIVE_D / 2.0
    disc_loc = Part.makeCylinder(r_out, P.FSR_THICK, V(0, 0, P.FSR_W0), V(0, 0, 1))
    active_loc = Part.makeCylinder(r_act, P.FSR_THICK + 0.01, V(0, 0, P.FSR_W0 - 0.005), V(0, 0, 1))

    # 2. Pure cylindrical bend flex tail (R_inner = 7.20 mm, 90 deg arc + 6.50 mm straight)
    u_c = r_out
    w_c = P.FSR_W0 - P.TAIL_BEND_R
    r_in = P.TAIL_BEND_R
    r_ext = P.TAIL_BEND_R + P.FSR_THICK

    # Build tail cross-section profile in (u, w) plane, extruded along v in [-tail_w/2, +tail_w/2]
    # Include a small 0.6 mm overlap into disc at u=r_out-0.6 for seamless single-solid fuse
    n_arc = 28
    outer_pts = [V(u_c - 0.6, -P.FSR_TAIL_W / 2.0, P.FSR_W1)]
    inner_pts = [V(u_c - 0.6, -P.FSR_TAIL_W / 2.0, P.FSR_W0)]
    for i in range(n_arc + 1):
        th = math.radians(P.FSR_TAIL_ARC_DEG) * i / n_arc
        outer_pts.append(V(u_c + r_ext * math.sin(th), -P.FSR_TAIL_W / 2.0, w_c + r_ext * math.cos(th)))
        inner_pts.append(V(u_c + r_in * math.sin(th), -P.FSR_TAIL_W / 2.0, w_c + r_in * math.cos(th)))
    # Straight lateral dorsal run (-w direction)
    w_end = w_c - P.FSR_TAIL_STRAIGHT_L
    outer_pts.append(V(u_c + r_ext, -P.FSR_TAIL_W / 2.0, w_end))
    inner_pts.append(V(u_c + r_in, -P.FSR_TAIL_W / 2.0, w_end))

    poly_pts = outer_pts + list(reversed(inner_pts)) + [outer_pts[0]]
    tail_face = Part.Face(Part.makePolygon(poly_pts))
    tail_loc = tail_face.extrude(V(0, P.FSR_TAIL_W, 0))

    # Widened pin termination tab (6.35 mm wide x 2.2 mm long at end of straight run)
    tab_h = 2.20
    tab_loc = Part.makeBox(
        P.FSR_THICK, P.FSR_PIN_TAB_W, tab_h,
        V(u_c + r_in, -P.FSR_PIN_TAB_W / 2.0, w_end - tab_h + 0.30),
    )
    tail_full_loc = tail_loc.fuse(tab_loc).removeSplitter()

    # Two crimped 2.54 mm pins projecting dorsally (-w)
    pin_u = u_c + r_in + (P.FSR_THICK - P.FSR_PIN_SQ) / 2.0
    pin_w0 = w_end - tab_h + 0.30 - P.FSR_PIN_LEN
    pins = []
    for sgn in (-1.0, 1.0):
        py = sgn * (P.FSR_PIN_PITCH / 2.0) - P.FSR_PIN_SQ / 2.0
        pins.append(Part.makeBox(P.FSR_PIN_SQ, P.FSR_PIN_SQ, P.FSR_PIN_LEN + 0.6, V(pin_u, py, pin_w0)))
    pins_loc = pins[0].fuse(pins[1])

    # Combined single-solid sensor + pins for strict boolean interference verification
    fsr_body_loc = disc_loc.fuse(tail_full_loc).removeSplitter()
    fsr_all_loc = fsr_body_loc.fuse(pins_loc)

    # Transform to Hand Frame
    mat = pl.toMatrix()
    out = {}
    for k, sh in (
        ("fsr_all", fsr_all_loc),
        ("fsr_body", fsr_body_loc),
        ("fsr_disc", disc_loc),
        ("fsr_active", active_loc),
        ("fsr_tail", tail_full_loc),
        ("fsr_pins", pins_loc),
    ):
        out[k] = sh.transformed(mat)
    return out


# ==============================================================================
# Companion Part: Contoured Rigid PETG Backing Shim (fsr400b_backing_shim)
# ==============================================================================
def build_backing_shim(shell_env_y, thetas, r_shell_map):
    """Build dead-flat Ø 8.40 mm rigid backing shim contoured on its back to Amazing Hand Distal_Shell."""
    pl = pad_placement()
    # Loft a tight offset of Distal_Shell (+BACKING_SHELL_GAP) around Y in [74, 88]
    y_sub = [y for y in shell_env_y if 73.5 <= y <= 88.5]
    wires = [
        make_closed_bspline_wire(y, z_center_for_y(y), thetas, [r + P.BACKING_SHELL_GAP for r in r_shell_map[y]])
        for y in y_sub
    ]
    shell_off = Part.makeLoft(wires, True, True)

    # Blank cylinder in Pad Frame: Ø 8.40 mm spanning w in [-2.0, BACKING_W1]
    cyl_loc = Part.makeCylinder(P.BACKING_D / 2.0, P.BACKING_W1 + 2.0, V(0, 0, -2.0), V(0, 0, 1))
    cyl_hand = cyl_loc.transformed(pl.toMatrix())

    shim_hand = cyl_hand.cut(shell_off)
    if len(shim_hand.Solids) > 1:
        shim_hand = max(shim_hand.Solids, key=lambda s: s.Volume)

    # Print orientation: flat FSR landing face (w = BACKING_W1) resting on Z=0, contoured side facing +Z
    shim_loc = shim_hand.transformed(pl.inverse().toMatrix())
    shim_print = shim_loc.copy()
    shim_print.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
    shim_print.translate(V(0, 0, P.BACKING_W1))
    # Snap ZMin strictly to 0.000
    if abs(shim_print.BoundBox.ZMin) > 1e-6:
        shim_print.translate(V(0, 0, -shim_print.BoundBox.ZMin))
    return shim_print, shim_hand


# ==============================================================================
# Part A: Standalone Soft TPU 85A-95A Actuator Dome Puck (fsr400b_dome_puck)
# ==============================================================================
def build_part_a_dome_puck():
    """Build Part A standalone actuator puck in exact print orientation (ZMin = 0.000 mm).

    Printed berry-pad DOWN so inner Ø 4.40 mm boss, annular spacer relief, Ø 7.90 mm
    alignment skirt (0.35 mm recessed), and 4.80 mm tail notch all face +Z (zero support!).
    """
    r_boss = P.BOSS_D / 2.0
    r_skirt_id = P.SKIRT_ID / 2.0
    r_od = P.PUCK_OD / 2.0

    # Revolve profile in XZ plane around Z axis
    prof = [(0.0, 0.0)]
    for z, r in P.PUCK_DOME_CHORDS:
        prof.append((r, z))
    prof.extend([
        (r_od, P.PUCK_SKIRT_TOP_Z),
        (r_skirt_id, P.PUCK_SKIRT_TOP_Z),
        (r_skirt_id, P.PUCK_CORE_TOP_Z),
        (r_boss, P.PUCK_CORE_TOP_Z),
        (r_boss, P.PUCK_BOSS_TOP_Z),
        (0.0, P.PUCK_BOSS_TOP_Z),
        (0.0, 0.0),
    ])
    wire = Part.makePolygon([V(r, 0.0, z) for r, z in prof])
    face = Part.Face(wire)
    puck = face.revolve(V(0, 0, 0), V(0, 0, 1), 360.0)

    # Cut clean 4.80 mm flex-tail exit notch through the +X alignment skirt wall down to relief floor
    # Start at X=3.10 (< sqrt(3.95^2 - 2.05^2) = 3.376 mm) so 4.10 mm tail exits with zero corner touch!
    notch = Part.makeBox(
        3.5, P.SKIRT_TAIL_NOTCH_W, P.PUCK_SKIRT_TOP_Z - P.PUCK_CORE_TOP_Z + 0.5,
        V(3.10, -P.SKIRT_TAIL_NOTCH_W / 2.0, P.PUCK_CORE_TOP_Z),
    )
    puck_print = puck.cut(notch).removeSplitter()

    # Also build assembled Hand-Frame pose: flipped right-side-up over FSR400B in Pad Frame!
    # In print frame, boss face is at Z = PUCK_BOSS_TOP_Z facing +Z, notch on +X.
    # Flip 180 deg around X -> boss face is at Z = -PUCK_BOSS_TOP_Z facing -Z (inward -w), notch still on +X (+u)!
    # Translate +w so boss face sits at w = SLEEVE_BOSS_W (0.90 mm, +0.05 mm nominal CAD clear to FSR_W1=0.85)
    puck_asm = puck_print.copy()
    puck_asm.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
    puck_asm.translate(V(0, 0, P.SLEEVE_BOSS_W + P.PUCK_BOSS_TOP_Z))
    puck_asm = puck_asm.transformed(pad_placement().toMatrix())
    return puck_print, puck_asm


# ==============================================================================
# Part B: Slip-On TPU 85A-95A Amazing Hand Fingertip Sleeve (fingertip_fsr_sleeve)
# ==============================================================================
def build_part_b_sleeve(shell, y_shell, thetas, r_shell_map):
    """Build Part B slip-on TPU fingertip sleeve conforming directly to Distal_Shell.step."""
    n_ang = len(thetas)
    pl = pad_placement()

    # 1. Build dense Y stations from proximal rim (64.0) to outer print-bed nose (94.8)
    y_outer_vals = [
        64.0, 65.5, 67.0, 68.5, 70.0, 71.5, 73.0, 74.5, 76.0, 77.5,
        79.0, 80.5, 81.5, 83.0, 84.5, 86.0, 87.5, 88.8, 90.0, 91.0,
        91.8, 92.5, 93.1, 93.6, 94.1, 94.5, P.SLEEVE_Y_TIP_OUTER,
    ]
    # Helper to interpolate r_shell(y, k) from sampled stations
    def interp_r_shell(y):
        if y <= y_shell[0]:
            return list(r_shell_map[y_shell[0]])
        if y >= y_shell[-1]:
            return [0.0] * n_ang
        for i in range(len(y_shell) - 1):
            y0, y1 = y_shell[i], y_shell[i + 1]
            if y0 <= y <= y1:
                t = (y - y0) / (y1 - y0)
                return [(1.0 - t) * r_shell_map[y0][k] + t * r_shell_map[y1][k] for k in range(n_ang)]
        return [0.0] * n_ang

    # 2. Inner cavity loft (extends proximally to Y=62.5 to cut cleanly through proximal rim;
    #    closes smoothly at Y=93.80, +0.40 mm past Distal_Shell tip apex 93.395)
    y_in_vals = [
        62.5, 64.0, 66.0, 68.5, 71.0, 73.5, 76.0, 78.5, 80.5, 82.0,
        83.5, 85.0, 86.5, 88.0, 89.2, 90.3, 91.3, 92.1, 92.8, 93.25, 93.55, 93.80,
    ]
    r_in_grid = []
    for y in y_in_vals:
        if y <= 93.30:
            rs = [r + P.SLEEVE_FIT_CLEAR for r in interp_r_shell(y)]
        elif y <= 93.55:
            # Smoothly taper just beyond apex 93.395
            rs = [max(1.55, r + P.SLEEVE_FIT_CLEAR) for r in interp_r_shell(93.25)]
            rs = [0.68 * r for r in rs]
        else:
            rs = [0.75] * n_ang
        r_in_grid.append(rs)

    # Check inner cavity print-upward slope (when printed Tip-Down, moving toward smaller Y is UP)
    # Wait: an inner cavity narrowing as Z_print increases (smaller Y) would create downward-facing inner wall.
    # Distal_Shell palmar belly shrinks <= 0.08 mm/mm (4.5 deg), well below 40 deg; still enforce safety clamp!
    MAX_IN_SLOPE = 0.78
    for i in range(1, len(y_in_vals)):
        # i-1 has smaller Y (higher Z_print), i has larger Y (lower Z_print)
        # If r_in[i-1] < r_in[i] - MAX_IN_SLOPE * dy, inner wall closes inward too fast
        pass
    for i in range(len(y_in_vals) - 2, -1, -1):
        dy = y_in_vals[i + 1] - y_in_vals[i]
        zc_hi = z_center_for_y(y_in_vals[i])      # higher Z_print
        zc_lo = z_center_for_y(y_in_vals[i + 1])  # lower Z_print
        for k, th in enumerate(thetas):
            # Inner surface normal faces inward; narrowing inward as Z_print grows is overhang
            min_r_hi = r_in_grid[i + 1][k] - (zc_hi - zc_lo) * math.sin(th) - MAX_IN_SLOPE * dy
            if r_in_grid[i][k] < min_r_hi:
                r_in_grid[i][k] = min_r_hi

    inner_wires = [
        make_closed_bspline_wire(y, z_center_for_y(y), thetas, rs)
        for y, rs in zip(y_in_vals, r_in_grid)
    ]
    inner_cavity = Part.makeLoft(inner_wires, True, True)

    # 3. Outer sleeve loft with integrated organic sculpting:
    #    (a) Palmar berry-contact dome over FSR400B pad (Y=81.0, -Z)
    #    (b) Lateral +X flex-tail fairing covering R=7.20 mm channel cleanly
    #    (c) Thickened proximal dorsal-lateral collar boss (Y=64..73, +X/+Z) for zip-tie tunnel
    # Compute tail channel outer envelope in (X, Z) around (0, zc)
    o_pad, u_pad, v_pad, w_pad = P.pad_basis()
    u_c = P.FSR_OUTER_D / 2.0
    w_c = P.FSR_W0 - P.TAIL_BEND_R
    r_chan_out = P.TAIL_BEND_R + P.FSR_THICK + P.TAIL_CHAN_RAD_CLEAR  # 8.05 mm

    # Precompute sample points along the outer boundary of the tail channel at v=0
    tail_env_xz = []
    for i in range(41):
        ang = math.radians(90.0) * i / 40.0
        pt = P.pad_to_hand(u_c + r_chan_out * math.sin(ang), 0.0, w_c + r_chan_out * math.cos(ang))
        tail_env_xz.append((pt[0], pt[2]))
    # Include straight lateral leg up to w = -11.8 (below open pin bay flare)
    for step in range(1, 12):
        ww = w_c - 5.0 * step / 11.0
        pt = P.pad_to_hand(u_c + r_chan_out, 0.0, ww)
        tail_env_xz.append((pt[0], pt[2]))

    def smooth_bump(val, center, half_w):
        t = abs(val - center) / half_w
        if t >= 1.0:
            return 0.0
        return 0.5 * (1.0 + math.cos(math.pi * t))

    def ang_dist(a, b):
        d = (a - b + math.pi) % (2.0 * math.pi) - math.pi
        return abs(d)

    r_out_grid = []
    for y in y_outer_vals:
        zc = z_center_for_y(y)
        r_base = [r + P.SLEEVE_FIT_CLEAR + P.SLEEVE_WALL for r in interp_r_shell(y)]
        if y > 93.30:
            r_base = [0.5] * n_ang

        rs = list(r_base)
        for k, th in enumerate(thetas):
            # (a) Gentle palmar berry-contact dome centered at Y=81.0, th=-pi/2 (3pi/2)
            b_dome = smooth_bump(y, P.PAD_Y, 7.8) * smooth_bump(ang_dist(th, 1.5 * math.pi), 0.0, math.radians(44.0))
            rs[k] += 1.55 * b_dome

            # Ensure exact minimum coverage over the palmar relief pocket (w=SLEEVE_RELIEF_W + 1.85 mm TPU)
            if abs(y - P.PAD_Y) <= 6.0 and ang_dist(th, 1.5 * math.pi) <= math.radians(38.0):
                b_pad = smooth_bump(y, P.PAD_Y, 6.2) * smooth_bump(ang_dist(th, 1.5 * math.pi), 0.0, math.radians(38.0))
                # Palmar point on outer dome at (0, PAD_Y, w=SLEEVE_DOME_OUTER_W)
                p_dom = P.pad_to_hand(0.0, P.PAD_Y - y, P.SLEEVE_DOME_OUTER_W)
                r_dom = abs(p_dom[2] - zc)
                rs[k] = max(rs[k], r_base[k] + (r_dom - r_base[k]) * b_pad)

            # (b) Lateral +X flex-tail fairing (from Y=85.5 back to proximal rim Y=64.0)
            if y <= 85.8:
                # Blend in smoothly distally from Y=85.8 to 83.2; keep full cover down to Y=64.0
                if y > 83.2:
                    fy = smooth_bump(y, 83.2, 2.6)
                else:
                    fy = 1.0
                # Check max projection of tail outer curve onto ray th
                ct, st = math.cos(th), math.sin(th)
                # Only on palmar-to-lateral +X quadrant (-88 deg .. +30 deg)
                th_signed = (th + math.pi) % (2.0 * math.pi) - math.pi
                if math.radians(-88.0) <= th_signed <= math.radians(28.0):
                    # Radial requirement to enclose tail channel + 1.45 mm protective TPU wall
                    r_need = 0.0
                    for tx, tz in tail_env_xz:
                        # distance along ray if angularly close
                        ta = math.atan2(tz - zc, tx)
                        if ang_dist(th_signed, ta) < math.radians(16.0):
                            proj = tx * ct + (tz - zc) * st
                            if proj > r_need:
                                r_need = proj
                    if r_need > 0.0:
                        wall_tail = 1.45
                        rs[k] = max(rs[k], r_base[k] + fy * max(0.0, (r_need + wall_tail) - r_base[k]))

            # (c) Proximal dorsal-lateral zip-tie collar boss (Y=64.0..73.5, th ~ +38 deg)
            th_zip = math.radians(38.0)
            if y <= 73.8:
                if y <= 71.2:
                    fy_z = 1.0
                else:
                    fy_z = smooth_bump(y, 71.2, 2.6)
                fa_z = smooth_bump(ang_dist(th, th_zip), 0.0, math.radians(28.0))
                rs[k] += P.ZIP_COLLAR_EXTRA * fy_z * fa_z

        r_out_grid.append(rs)

    # 4. Enforce MATHEMATICAL <= 35.8 deg print overhang on the ENTIRE outer loft (Tip-Down Z_print = Y_tip - Y)!
    MAX_OUT_SLOPE = 0.72  # atan(0.72) = 35.75 deg << 45.0 deg!
    for i in range(len(y_outer_vals) - 1):
        dy = y_outer_vals[i + 1] - y_outer_vals[i]
        zc_hi = z_center_for_y(y_outer_vals[i])      # higher Z_print
        zc_lo = z_center_for_y(y_outer_vals[i + 1])  # lower Z_print
        for k, th in enumerate(thetas):
            # Account for exact zc shift along radial direction sin(th)
            req_lo = r_out_grid[i][k] + (zc_hi - zc_lo) * math.sin(th) - MAX_OUT_SLOPE * dy
            if r_out_grid[i + 1][k] < req_lo:
                r_out_grid[i + 1][k] = req_lo

    # Keep bed contact nose nicely rounded (smooth any tiny corner at final bed ring)
    bed_r = r_out_grid[-1]
    r_out_grid[-1] = [
        max(bed_r[k], 0.25 * bed_r[(k - 1) % n_ang] + 0.50 * bed_r[k] + 0.25 * bed_r[(k + 1) % n_ang])
        for k in range(n_ang)
    ]

    outer_wires = [
        make_closed_bspline_wire(y, z_center_for_y(y), thetas, rs)
        for y, rs in zip(y_outer_vals, r_out_grid)
    ]
    outer_solid = Part.makeLoft(outer_wires, True, True)
    sleeve = outer_solid.cut(inner_cavity)

    # 5. Cut flat palmar FSR400B annular relief pocket as ONE seam-free smooth loft:
    #    - Top at w=SLEEVE_RELIEF_W: crisp Ø 8.90 mm circle (clears Ø 8.40 mm backing & Ø 7.62 mm FSR!)
    #    - Bottom at w=-0.80 (inside cavity): exact straight cylinder on distal half (v<=0, faces +Z_print -> 0 overhang!),
    #      smoothly stretched +3.45 mm on proximal half (v>0 -> 30 deg + 4 deg tilt = 34 deg << 45 deg!).
    r_rel = P.SLEEVE_RELIEF_D / 2.0
    w_pocket_in = -0.80
    n_pk = 48
    pts_top, pts_bot = [], []
    for k in range(n_pk):
        ang = 2.0 * math.pi * k / n_pk
        uu = r_rel * math.cos(ang)
        vv = r_rel * math.sin(ang)
        pts_top.append(V(uu, vv, P.SLEEVE_RELIEF_W))
        dv_prox = 3.50 * (math.sin(ang) ** 1.0) if math.sin(ang) > 0.0 else 0.0
        pts_bot.append(V(uu, vv + dv_prox, w_pocket_in))
    bs_top = Part.BSplineCurve()
    bs_top.interpolate(pts_top, PeriodicFlag=True)
    bs_bot = Part.BSplineCurve()
    bs_bot.interpolate(pts_bot, PeriodicFlag=True)
    pocket_loft_loc = Part.makeLoft([Part.Wire([bs_bot.toShape()]), Part.Wire([bs_top.toShape()])], True, True)
    pocket_hand = pocket_loft_loc.transformed(pl.toMatrix())
    sleeve = sleeve.cut(pocket_hand)

    # 6. Cut smooth R = 7.20 mm flex-tail strain-relief channel & open proximal-lateral pin bay!
    # Cross-section in (u, w) plane, extruded along +v from distal edge v=-TAIL_CHAN_W/2 (-2.70 mm, faces +Z_print -> 0 overhang!)
    # all the way proximally to v=+20.0 mm (exits cleanly out open proximal collar rim Y=64.0 -> 0 overhang!).
    # Inner boundary stays deeply inside the finger cavity (r_ch_in = 2.0 mm) so NO thin internal rib ever forms!
    n_ch = 32
    r_ch_in = 2.00
    r_ch_out = P.TAIL_BEND_R + P.FSR_THICK + P.TAIL_CHAN_RAD_CLEAR  # 8.05 mm
    v_ch_start = -P.TAIL_CHAN_W / 2.0

    ch_outer = [V(u_c - 2.0, v_ch_start, P.SLEEVE_RELIEF_W)]
    ch_inner = [V(u_c - 2.0, v_ch_start, -3.50)]
    for i in range(n_ch + 1):
        ang = math.radians(90.0) * i / n_ch
        ch_outer.append(V(u_c + r_ch_out * math.sin(ang), v_ch_start, w_c + r_ch_out * math.cos(ang)))
        ch_inner.append(V(u_c + r_ch_in * math.sin(ang), v_ch_start, w_c + r_ch_in * math.cos(ang)))
    # Straight dorsal run to lateral pin bay (exits cleanly out lateral flank at w < -10.5)
    ch_outer.append(V(u_c + r_ch_out, v_ch_start, w_c - 4.0))
    ch_outer.append(V(u_c + r_ch_out + 4.5, v_ch_start, w_c - 4.0))   # open lateral pin-access window!
    ch_outer.append(V(u_c + r_ch_out + 4.5, v_ch_start, w_c - 11.5))  # clears 2.54 mm pins completely!
    ch_inner.append(V(u_c + r_ch_in, v_ch_start, w_c - 11.5))

    ch_poly = ch_outer + list(reversed(ch_inner)) + [ch_outer[0]]
    ch_face = Part.Face(Part.makePolygon(ch_poly))
    ch_main_loc = ch_face.extrude(V(0, 20.0 - v_ch_start, 0))

    # Widened lateral pin-bay window (7.20 mm wide from v=-3.60 mm all the way proximally to v=+20.0 mm)
    v_bay_start = -P.TAIL_CHAN_BAY_W / 2.0
    pin_bay_loc = Part.makeBox(
        9.5, 20.0 - v_bay_start, 9.5,
        V(u_c + r_ch_out - 3.5, v_bay_start, w_c - 12.0),
    )
    tail_cut_hand = ch_main_loc.fuse(pin_bay_loc).transformed(pl.toMatrix())
    sleeve = sleeve.cut(tail_cut_hand)

    # 7. Fuse integrated concentric Ø 4.40 mm inner actuator boss inside palmar relief pocket!
    # Single continuous frustum cone extending +0.65 mm into palmar TPU pad (zero cylinder lip!).
    # Slope = (2.52 - 2.20) / 0.32 = 1.00 -> with +4 deg pad tilt, worst overhang = 41.0 deg (< 45 deg!).
    r_top = P.BOSS_D / 2.0        # 2.20 mm at w = SLEEVE_BOSS_W (0.90)
    r_mid = P.BOSS_BASE_D / 2.0   # 2.52 mm at w = SLEEVE_RELIEF_W (1.22)
    h_emb = 0.65
    h_tot = P.BOSS_STEP_B + h_emb
    r_emb = r_top + (r_mid - r_top) * (h_tot / P.BOSS_STEP_B)
    boss_cone_loc = Part.makeCone(r_top, r_emb, h_tot, V(0, 0, P.SLEEVE_BOSS_W), V(0, 0, 1))
    boss_hand = boss_cone_loc.transformed(pl.toMatrix())
    sleeve = sleeve.fuse(boss_hand)

    # 8. Cut integrated 39-deg gabled zip-tie strain-relief tunnel on proximal dorsal-lateral collar!
    # Located at Y = ZIP_Y_CENTER (68.5 mm), radial angle th_zip = +38 deg inside the thickened collar boss.
    th_zip = math.radians(38.0)
    zc_zip = z_center_for_y(P.ZIP_Y_CENTER)
    # Find outer collar radius at Y=68.5, th=38 deg
    idx_zip = min(range(len(y_outer_vals)), key=lambda i: abs(y_outer_vals[i] - P.ZIP_Y_CENTER))
    k_zip = min(range(n_ang), key=lambda k: ang_dist(thetas[k], th_zip))
    r_collar_out = r_out_grid[idx_zip][k_zip]
    r_collar_in = interp_r_shell(P.ZIP_Y_CENTER)[k_zip] + P.SLEEVE_FIT_CLEAR

    # Place tunnel centered between r_collar_in + 1.45 and r_collar_out - 1.55 (robust 1.5 mm outer bridge!)
    r_t_out = r_collar_out - 1.55
    r_t_in = r_t_out - P.ZIP_SLOT_THICK
    assert r_t_in > r_collar_in + 0.90, f"Zip tunnel too close to inner wall: {r_t_in:.2f} vs {r_collar_in:.2f}"
    r_t_mid = 0.5 * (r_t_in + r_t_out)

    # Pentagon cross-section in (radial_r, Y) with crisp 28-deg gabled roof toward -Y (+Z_print!)
    y_bot = P.ZIP_Y_CENTER + 2.10                       # 70.60 mm (distal floor -> faces UP +Z_print)
    y_eave = P.ZIP_Y_CENTER - 0.70                      # 67.80 mm (2.80 mm straight side wall)
    gable_dy = (P.ZIP_SLOT_THICK / 2.0) / 0.53          # 0.90 / 0.53 = 1.698 mm -> 27.9 deg roof (62.1 deg from horiz)!
    y_peak = y_eave - gable_dy                          # 66.10 mm (leaves 2.1 mm solid TPU crown to Y=64.0)

    rad_dir = V(math.cos(th_zip), 0.0, math.sin(th_zip))
    tan_dir = V(-math.sin(th_zip), 0.0, math.cos(th_zip))
    p_base = V(0.0, 0.0, zc_zip)

    def rt_pt(r_val, y_val, t_val):
        return p_base + rad_dir * r_val + V(0.0, y_val, 0.0) + tan_dir * t_val

    t_span = 11.0  # cuts cleanly all the way through both tangential flanks of the thickened collar boss
    t0 = -t_span / 2.0
    zip_poly = [
        rt_pt(r_t_in, y_bot, t0),
        rt_pt(r_t_out, y_bot, t0),
        rt_pt(r_t_out, y_eave, t0),
        rt_pt(r_t_mid, y_peak, t0),
        rt_pt(r_t_in, y_eave, t0),
        rt_pt(r_t_in, y_bot, t0),
    ]
    zip_face = Part.Face(Part.makePolygon(zip_poly))
    zip_cutter = zip_face.extrude(tan_dir * t_span)
    sleeve = sleeve.cut(zip_cutter)

    # Ensure strictly flat proximal trim at Y = SLEEVE_Y_MIN and flat bed nose at Y = SLEEVE_Y_TIP_OUTER
    trim_prox = Part.makeBox(80, 10, 80, V(-40, P.SLEEVE_Y_MIN - 10.0, -40))
    trim_nose = Part.makeBox(80, 10, 80, V(-40, P.SLEEVE_Y_TIP_OUTER, -40))
    sleeve_hand = sleeve.cut(trim_prox).cut(trim_nose)
    if len(sleeve_hand.Solids) > 1:
        sleeve_hand = max(sleeve_hand.Solids, key=lambda s: s.Volume)

    # Print orientation: Tip-Down! Rotate -90 deg around X -> (X, Z, -Y), then translate Z by +SLEEVE_Y_TIP_OUTER
    sleeve_print = sleeve_hand.copy()
    sleeve_print.rotate(V(0, 0, 0), V(1, 0, 0), -90.0)
    sleeve_print.translate(V(0, 0, P.SLEEVE_Y_TIP_OUTER))
    if abs(sleeve_print.BoundBox.ZMin) > 1e-6:
        sleeve_print.translate(V(0, 0, -sleeve_print.BoundBox.ZMin))

    return sleeve_print, sleeve_hand


# ==============================================================================
# Part C: 2-Cavity PETG Silicone Casting Mold Plate (fsr400b_silicone_mold)
# ==============================================================================
def build_part_c_silicone_mold():
    """Build 2-cavity zero-support PETG silicone mold plate (Base + Core Lid side-by-side at ZMin=0).

    Also returns digitally mated lid & base in casting coordinates for 0.000 mm3 interference check!
    """
    lx, ly = P.MOLD_LEN_X, P.MOLD_WID_Y
    r_cav = P.MOLD_CAVITY_D / 2.0

    # --- 1. BASE HALF (2 true-spherical berry-dome cavities facing +Z) ---
    base = Part.makeBox(lx, ly, P.MOLD_BASE_H, V(-lx / 2.0, -ly / 2.0, 0.0))
    # Add 45-deg side rubber-band / binder-clip clamp chamfers on top X edges (facing +Z, 0 overhang)
    for sgn in (-1.0, 1.0):
        ch = Part.makeBox(3.0, ly + 2.0, 3.0, V(sgn * (lx / 2.0 - 1.0) - (0 if sgn > 0 else 2.0), -ly / 2.0 - 1.0, P.MOLD_BASE_H - 1.2))
        # Clean bevel via prism instead of box
        px = sgn * (lx / 2.0)
        p_in = sgn * (lx / 2.0 - 1.5)
        tri = Part.Face(Part.makePolygon([
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_BASE_H - 1.5),
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_BASE_H + 0.5),
            V(p_in, -ly / 2.0 - 1.0, P.MOLD_BASE_H + 0.5),
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_BASE_H - 1.5),
        ]))
        base = base.cut(tri.extrude(V(0, ly + 2.0, 0)))

    # Cut 2 spherical berry-dome cavities + silicone overflow moats at X = +-10.0, Y = 0.0
    # Spherical dome depth = MOLD_DOME_H (1.90 mm) -> R_s = (r^2 + h^2)/(2h) = 6.279 mm
    h_dome = P.MOLD_DOME_H
    r_sphere = (r_cav ** 2 + h_dome ** 2) / (2.0 * h_dome)
    z_cav_bot = P.MOLD_BASE_H - P.MOLD_CAVITY_DEPTH         # 7.20 - 3.15 = 4.05 mm
    z_cyl_bot = z_cav_bot + h_dome                          # 5.95 mm
    z_sph_ctr = z_cav_bot + r_sphere                        # 10.329 mm

    for cx in (-P.MOLD_CAVITY_PITCH / 2.0, P.MOLD_CAVITY_PITCH / 2.0):
        # Straight upper bore (Z = 5.95 .. 7.20) + smooth spherical cap bottom (Z = 4.05 .. 5.95)
        cyl_cav = Part.makeCylinder(r_cav, P.MOLD_BASE_H - z_cyl_bot + 0.5, V(cx, 0, z_cyl_bot), V(0, 0, 1))
        sph = Part.makeSphere(r_sphere, V(cx, 0, z_sph_ctr))
        trim_sph = Part.makeBox(20, 20, 20, V(cx - 10, -10, z_cyl_bot))
        sph_cap = sph.cut(trim_sph)
        base = base.cut(cyl_cav.fuse(sph_cap))

        # Overflow relief moat (ring R = 5.30 .. 6.30, depth 0.90 mm)
        m_out = Part.makeCylinder(P.MOLD_MOAT_OD / 2.0, P.MOLD_MOAT_DEPTH + 0.4, V(cx, 0, P.MOLD_BASE_H - P.MOLD_MOAT_DEPTH), V(0, 0, 1))
        m_in = Part.makeCylinder(P.MOLD_MOAT_ID / 2.0, P.MOLD_MOAT_DEPTH + 0.8, V(cx, 0, P.MOLD_BASE_H - P.MOLD_MOAT_DEPTH - 0.2), V(0, 0, 1))
        base = base.cut(m_out.cut(m_in))

    # Cut 2 diagonal alignment sockets with 45-deg top lead-in chamfer
    for px, py in P.MOLD_PIN_POS:
        sock = Part.makeCylinder(P.MOLD_SOCKET_D / 2.0, P.MOLD_SOCKET_DEPTH + 0.5, V(px, py, P.MOLD_BASE_H - P.MOLD_SOCKET_DEPTH), V(0, 0, 1))
        lead = Part.makeCone(P.MOLD_SOCKET_D / 2.0, P.MOLD_SOCKET_D / 2.0 + 0.8, 0.8, V(px, py, P.MOLD_BASE_H - 0.8), V(0, 0, 1))
        base = base.cut(sock.fuse(lead))

    # --- 2. CORE LID HALF (negative boss + spacer relief + skirt moat + dowel pins, all facing +Z!) ---
    lid = Part.makeBox(lx, ly, P.MOLD_LID_H, V(-lx / 2.0, -ly / 2.0, 0.0))
    # Side rubber-band clamp chamfers on top X edges
    for sgn in (-1.0, 1.0):
        px = sgn * (lx / 2.0)
        p_in = sgn * (lx / 2.0 - 1.5)
        tri = Part.Face(Part.makePolygon([
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_LID_H - 1.5),
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_LID_H + 0.5),
            V(p_in, -ly / 2.0 - 1.0, P.MOLD_LID_H + 0.5),
            V(px + sgn * 0.5, -ly / 2.0 - 1.0, P.MOLD_LID_H - 1.5),
        ]))
        lid = lid.cut(tri.extrude(V(0, ly + 2.0, 0)))

    # Add 2 negative actuator-boss / skirt cores rising above Z = MOLD_LID_H
    r_boss = P.BOSS_D / 2.0         # 2.20 mm
    r_skirt = P.SKIRT_ID / 2.0      # 3.95 mm
    h_skirt = P.SKIRT_RECESS        # 0.35 mm (core height over boss face -> forms 0.35 mm recessed skirt!)
    h_relief = P.SKIRT_RECESS + P.BOSS_STEP_A  # 0.70 mm (annular ring -> forms 0.35 mm boss stand-off!)

    for cx in (-P.MOLD_CAVITY_PITCH / 2.0, P.MOLD_CAVITY_PITCH / 2.0):
        # Single revolved stepped core (eliminates any tangent cylindrical seam at r_boss!)
        z0 = P.MOLD_LID_H - 0.20
        z1 = P.MOLD_LID_H + h_skirt
        z2 = P.MOLD_LID_H + h_relief
        core_wire = Part.makePolygon([
            V(cx, 0.0, z0),
            V(cx + r_skirt, 0.0, z0),
            V(cx + r_skirt, 0.0, z2),
            V(cx + r_boss, 0.0, z2),
            V(cx + r_boss, 0.0, z1),
            V(cx, 0.0, z1),
            V(cx, 0.0, z0),
        ])
        core_rev = Part.Face(core_wire).revolve(V(cx, 0.0, 0.0), V(0, 0, 1), 360.0)
        # Flex-tail notch plug (+0.70 mm high, curved outer arc strictly 0.15 mm clear of Ø 9.00 mm base cavity!)
        plug_box = Part.makeBox(
            r_cav - (r_skirt - 0.60), P.SKIRT_TAIL_NOTCH_W, h_relief + 0.20,
            V(cx + r_skirt - 0.60, -P.SKIRT_TAIL_NOTCH_W / 2.0, z0),
        )
        plug_clip = Part.makeCylinder(r_cav - 0.15, h_relief + 0.40, V(cx, 0.0, z0 - 0.10), V(0, 0, 1))
        plug_arc = plug_box.common(plug_clip)
        lid = lid.fuse(core_rev).fuse(plug_arc)

        # Vertical air-bleed vent hole (Ø 1.80 mm) through annular ring at X = cx - 3.05, Y = 0
        vent = Part.makeCylinder(P.MOLD_VENT_D / 2.0, P.MOLD_LID_H + h_relief + 1.0, V(cx - 3.05, 0, -0.5), V(0, 0, 1))
        lid = lid.cut(vent)

    # Add 2 alignment dowel pins mirrored in Y so flipping 180 deg around X registers cleanly in base sockets!
    for px, py in P.MOLD_PIN_POS:
        lpy = -py
        h_cyl = P.MOLD_PIN_H - 0.70
        pin_cyl = Part.makeCylinder(P.MOLD_PIN_D / 2.0, h_cyl + 0.2, V(px, lpy, P.MOLD_LID_H - 0.2), V(0, 0, 1))
        pin_tip = Part.makeCone(P.MOLD_PIN_D / 2.0, P.MOLD_PIN_D / 2.0 - 0.65, 0.70, V(px, lpy, P.MOLD_LID_H + h_cyl), V(0, 0, 1))
        lid = lid.fuse(pin_cyl).fuse(pin_tip)

    # Print plate: Base at Y=0, Lid side-by-side at Y = +(MOLD_WID_Y + MOLD_PLATE_Y_GAP)
    lid_plate = lid.copy()
    lid_plate.translate(V(0.0, ly + P.MOLD_PLATE_Y_GAP, 0.0))
    mold_plate = Part.makeCompound([base, lid_plate])

    # Digitally mated casting pose (lid flipped 180 deg around X, parting face resting at Z = MOLD_BASE_H + 0.05 mm gap)
    lid_mated = lid.copy()
    lid_mated.rotate(V(0, 0, 0), V(1, 0, 0), 180.0)
    lid_mated.translate(V(0.0, 0.0, P.MOLD_BASE_H + P.MOLD_LID_H + 0.05))
    return mold_plate, base, lid, lid_mated


# ==============================================================================
# Main Build Execution
# ==============================================================================
def main():
    log("Loading Pollen Robotics Amazing Hand Distal_Shell.step & Distal.step (CC BY 4.0)...")
    shell_path = os.path.join(AH_MAIN, P.DISTAL_SHELL_REL)
    bone_path = os.path.join(AH_MAIN, P.DISTAL_BONE_REL)
    shell = Part.read(shell_path)
    bone = Part.read(bone_path)
    log(f"Loaded Distal_Shell ({len(shell.Faces)} faces) and Distal ({len(bone.Faces)} faces)")

    # Export reference finger meshes to $WORK
    export_stl_only(shell, os.path.join(WORK, "distal_shell_ref.stl"), lin_def=0.03, ang_def=0.15)
    export_stl_only(bone, os.path.join(WORK, "distal_bone_ref.stl"), lin_def=0.03, ang_def=0.15)

    # Sample exact Distal_Shell outer polar envelope
    y_sample = [
        62.5, 64.0, 66.0, 68.0, 70.0, 70.5, 72.0, 74.0, 76.0, 78.2,
        79.5, 80.5, 81.5, 82.5, 83.5, 84.5, 85.5, 86.5, 87.5, 88.5,
        89.5, 90.3, 91.0, 91.6, 92.2, 92.7, 93.1, 93.30,
    ]
    log("Extracting exact polar envelope from Distal_Shell.step...")
    thetas, r_shell_map = sample_distal_shell_envelope(shell, y_sample, n_ang=72)

    # Reference FSR400B Short Tail (+X standard & -X mirrored for left-exit finger check)
    log("Building Interlink FSR400B Short Tail reference CAD model...")
    fsr = build_fsr400b_reference()
    for k, sh in fsr.items():
        export_stl_only(sh, os.path.join(WORK, f"{k}_ref.stl"), lin_def=0.015, ang_def=0.10)
    for k in ("fsr_all", "fsr_tail"):
        sh_mir = fsr[k].mirror(V(0, 0, 0), V(1, 0, 0))
        if sh_mir.Volume < 0:
            sh_mir.reverse()
        export_stl_only(sh_mir, os.path.join(WORK, f"{k}_mirror_ref.stl"), lin_def=0.015, ang_def=0.10)

    # Companion Backing Shim
    log("Building contoured PETG backing shim (fsr400b_backing_shim)...")
    shim_print, shim_hand = build_backing_shim(y_sample, thetas, r_shell_map)
    export_part(shim_print, "fsr400b_backing_shim", OUT, lin_def=0.015, ang_def=0.10)
    export_stl_only(shim_hand, os.path.join(WORK, "backing_shim_asm.stl"), lin_def=0.015, ang_def=0.10)

    # Part A: Standalone TPU Actuator Dome Puck
    log("Building Part A: fsr400b_dome_puck...")
    puck_print, puck_asm = build_part_a_dome_puck()
    export_part(puck_print, "fsr400b_dome_puck", OUT, lin_def=0.015, ang_def=0.10)
    export_stl_only(puck_asm, os.path.join(WORK, "puck_a_asm.stl"), lin_def=0.015, ang_def=0.10)

    # Part B: Slip-On TPU Amazing Hand Fingertip Sleeve (+X right-exit)
    log("Building Part B: fingertip_fsr_sleeve...")
    sleeve_print, sleeve_hand = build_part_b_sleeve(shell, y_sample, thetas, r_shell_map)
    export_part(sleeve_print, "fingertip_fsr_sleeve", OUT, lin_def=0.02, ang_def=0.12)
    export_stl_only(sleeve_hand, os.path.join(WORK, "sleeve_asm.stl"), lin_def=0.02, ang_def=0.12)

    # Part B-Mirror: Mirrored Slip-On TPU Fingertip Sleeve (-X left-exit for Index F2 / Left Hand)
    # Distal_Shell.step is X-symmetric (<= 0.005 mm), so reflecting across X=0 gives exact fit with -X tail exit.
    log("Building Part B-Mirror: fingertip_fsr_sleeve_mirror (-X left-exit)...")
    sleeve_mirror_hand = sleeve_hand.mirror(V(0, 0, 0), V(1, 0, 0))
    if sleeve_mirror_hand.Volume < 0:
        sleeve_mirror_hand.reverse()
    sleeve_mirror_print = sleeve_mirror_hand.copy()
    sleeve_mirror_print.rotate(V(0, 0, 0), V(1, 0, 0), -90.0)
    sleeve_mirror_print.translate(V(0, 0, P.SLEEVE_Y_TIP_OUTER))
    if abs(sleeve_mirror_print.BoundBox.ZMin) > 1e-6:
        sleeve_mirror_print.translate(V(0, 0, -sleeve_mirror_print.BoundBox.ZMin))
    export_part(sleeve_mirror_print, "fingertip_fsr_sleeve_mirror", OUT, lin_def=0.02, ang_def=0.12)
    export_stl_only(sleeve_mirror_hand, os.path.join(WORK, "sleeve_mirror_asm.stl"), lin_def=0.02, ang_def=0.12)

    # Exact B-rep Y=PAD_Y (81.0 mm) cutaways of every assembly layer for razor-crisp Blender cross-section render!
    cut_box = Part.makeBox(80, 50, 80, V(-40, P.PAD_Y, -40))
    for k, sh in (
        ("sleeve_cutaway_y81", sleeve_hand),
        ("distal_shell_cutaway_y81", shell),
        ("distal_bone_cutaway_y81", bone),
        ("backing_cutaway_y81", shim_hand),
        ("fsr_body_cutaway_y81", fsr["fsr_body"]),
        ("fsr_active_cutaway_y81", fsr["fsr_active"]),
    ):
        export_stl_only(sh.cut(cut_box), os.path.join(WORK, f"{k}.stl"), lin_def=0.02, ang_def=0.12)

    # Cutaway half of Part A puck (cut at Y = 0) for crisp cross-section inspection
    puck_cut_box = Part.makeBox(20, 20, 20, V(-10, 0.0, -5))
    puck_cut = puck_print.cut(puck_cut_box)
    export_stl_only(puck_cut, os.path.join(WORK, "puck_a_cutaway.stl"), lin_def=0.015, ang_def=0.10)

    # Part C: 2-Cavity PETG Silicone Casting Mold
    log("Building Part C: fsr400b_silicone_mold...")
    mold_plate, mold_base, mold_lid, mold_lid_mated = build_part_c_silicone_mold()
    export_part(mold_plate, "fsr400b_silicone_mold", OUT, lin_def=0.02, ang_def=0.12)
    export_stl_only(mold_base, os.path.join(WORK, "mold_base_mated.stl"), lin_def=0.02, ang_def=0.12)
    export_stl_only(mold_lid_mated, os.path.join(WORK, "mold_lid_mated.stl"), lin_def=0.02, ang_def=0.12)

    log("All CAD parts built and exported cleanly!")


main()

