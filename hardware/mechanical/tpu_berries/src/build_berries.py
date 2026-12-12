#!/usr/bin/env python3
"""Generate 6 distinct 3D-printable TPU Christmas-tree harvestable raspberries
using the EXACT procedural 62-drupelet simulator geometries (`RaspberryFruit.ts`)
and an analytically calibrated, zero-support compliant TPU wishbone branch hook.

Usage:
    ~/.cache/picker-build/venv-mech/bin/python hardware/mechanical/tpu_berries/src/build_berries.py
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh

SRC_DIR = Path(__file__).resolve().parent
KIT_DIR = SRC_DIR.parent

GOLDEN_ANGLE = 2.399963229728653

# Verbatim `tiers` table from `simulator/src/plants/RaspberryFruit.ts` (meters -> converted to mm)
SIM_TIERS = [
    {"count": 9,  "y": -0.0016, "ringR": 0.0067, "dRadius": 0.00248, "yScale": 0.94, "angleOffset": 0.0},
    {"count": 12, "y": -0.0040, "ringR": 0.0074, "dRadius": 0.00256, "yScale": 0.98, "angleOffset": GOLDEN_ANGLE * 1},
    {"count": 12, "y": -0.0068, "ringR": 0.0075, "dRadius": 0.00260, "yScale": 1.00, "angleOffset": GOLDEN_ANGLE * 2},
    {"count": 11, "y": -0.0096, "ringR": 0.0069, "dRadius": 0.00258, "yScale": 0.98, "angleOffset": GOLDEN_ANGLE * 3},
    {"count": 9,  "y": -0.0121, "ringR": 0.0056, "dRadius": 0.00252, "yScale": 0.96, "angleOffset": GOLDEN_ANGLE * 4},
    {"count": 6,  "y": -0.0142, "ringR": 0.0036, "dRadius": 0.00245, "yScale": 0.95, "angleOffset": GOLDEN_ANGLE * 5},
    {"count": 3,  "y": -0.0155, "ringR": 0.0014, "dRadius": 0.00238, "yScale": 0.93, "angleOffset": GOLDEN_ANGLE * 6},
]

# Nominal mechanical calibration constants for Creality CR-TPU 95A (2-wall, 0.4 mm nozzle)
TPU_E_EFF_MPA = 28.0       # Effective flexural modulus of 2-perimeter TPU 95A (MPa = N/mm^2)
TPU_FRICTION_MU = 0.40     # TPU against PVC/coated wire branch twig
BRANCH_NOM_DIAM_MM = 3.2   # Typical compressed artificial pine branchlet twig diameter (mm)
HOOK_WIDTH_MM = 4.6        # Y extrusion depth of wishbone hook
HOOK_EFF_LEN_MM = 10.5     # Effective cantilever bending span from base to pinch throat
RAMP_ANGLE_DEG = 32.0      # Underside release ramp angle from vertical (< 45 deg, non-locking)


@dataclass(frozen=True)
class BerrySpec:
    name: str
    variant_index: int
    scale: float
    tier_code: str          # "R" (ripe), "M" (mid), "U" (unripe tug)
    label: str
    hook_arm_h_mm: float    # In-plane wishbone arm thickness (mm)
    throat_gap_mm: float    # Rest gap at pinch waist (mm)
    pips: int               # 1 = Ripe, 2 = Mid, 3 = Unripe (tactile mark on hook spine)
    calyx_scale: float = 1.0


BERRY_SPECS: list[BerrySpec] = [
    BerrySpec(
        name="berry_01_ripe_v0",
        variant_index=0,
        scale=1.02,
        tier_code="R",
        label="Ripe Berry A (Sim Variant 0, Light Release ~0.6 N)",
        hook_arm_h_mm=2.15,
        throat_gap_mm=1.60,
        pips=1,
        calyx_scale=1.04,
    ),
    BerrySpec(
        name="berry_02_ripe_v1",
        variant_index=1,
        scale=1.08,
        tier_code="R",
        label="Ripe Berry B (Sim Variant 1, Light Release ~0.6 N)",
        hook_arm_h_mm=2.15,
        throat_gap_mm=1.60,
        pips=1,
        calyx_scale=1.04,
    ),
    BerrySpec(
        name="berry_03_hero_xl_v2",
        variant_index=2,
        scale=1.16,
        tier_code="R",
        label="XL Hero Ripe Berry (Sim Variant 2, Easy Grasp Target ~0.6 N)",
        hook_arm_h_mm=2.20,
        throat_gap_mm=1.60,
        pips=1,
        calyx_scale=1.02,
    ),
    BerrySpec(
        name="berry_04_mid_v0",
        variant_index=0,
        scale=0.98,
        tier_code="M",
        label="Mid-Ripe Berry A (Sim Variant 0, Moderate Resistance ~1.4 N)",
        hook_arm_h_mm=2.65,
        throat_gap_mm=1.30,
        pips=2,
        calyx_scale=1.10,
    ),
    BerrySpec(
        name="berry_05_mid_v2",
        variant_index=2,
        scale=1.04,
        tier_code="M",
        label="Mid-Ripe Berry B (Sim Variant 2, Moderate Resistance ~1.4 N)",
        hook_arm_h_mm=2.65,
        throat_gap_mm=1.30,
        pips=2,
        calyx_scale=1.10,
    ),
    BerrySpec(
        name="berry_06_unripe_tug_v1",
        variant_index=1,
        scale=0.88,
        tier_code="U",
        label="Unripe Tug-Test Berry (Sim Variant 1, High Resistance ~2.8 N)",
        hook_arm_h_mm=3.20,
        throat_gap_mm=1.00,
        pips=3,
        calyx_scale=1.22,
    ),
]


def create_sim_rng(seed: int):
    """Exact bit-for-bit Python port of `FoliageTextures.ts::createRng` (Mulberry32)."""
    mask = 0xFFFFFFFF

    def i32(x: int) -> int:
        x &= mask
        return x - 0x100000000 if (x & 0x80000000) else x

    def imul(x: int, y: int) -> int:
        return i32(i32(x) * i32(y))

    a = seed & mask

    def next_rand() -> float:
        nonlocal a
        a = (a + 0x6D2B79F5) & mask
        t = imul(a ^ (a >> 15), 1 | a)
        t = (t + imul(t ^ ((t & mask) >> 7), 61 | t)) ^ t
        return (((t ^ ((t & mask) >> 14)) & mask) / 4294967296.0)

    return next_rand


def compute_hook_release_force_n(spec: BerrySpec, branch_d_mm: float = BRANCH_NOM_DIAM_MM) -> dict:
    """Euler-Bernoulli dual-cantilever wishbone pull-off force estimate."""
    b = HOOK_WIDTH_MM
    h = spec.hook_arm_h_mm
    L = HOOK_EFF_LEN_MM
    I = (b * (h ** 3)) / 12.0
    k_arm = (3.0 * TPU_E_EFF_MPA * I) / (L ** 3)  # N/mm per wishbone arm
    delta_1 = max(0.0, (branch_d_mm - spec.throat_gap_mm) * 0.5)
    alpha = math.radians(RAMP_ANGLE_DEG)
    rho = math.atan(TPU_FRICTION_MU)
    wedge_factor = math.tan(alpha + rho)
    pull_n = 2.0 * k_arm * delta_1 * wedge_factor
    max_strain = (1.5 * h * delta_1) / (L ** 2)
    return {
        "k_arm_n_per_mm": round(k_arm, 4),
        "deflection_per_arm_mm": round(delta_1, 3),
        "wedge_factor": round(wedge_factor, 3),
        "predicted_release_N": round(pull_n, 3),
        "predicted_release_gf": round(pull_n * 101.97, 1),
        "max_bending_strain_pct": round(max_strain * 100.0, 2),
    }


def make_sim_drupelets(variant_index: int) -> list[dict]:
    """Return exact 62 drupelet placements in simulator coordinates (mm)."""
    rng = create_sim_rng(7401 + variant_index * 919)
    drupelets = []
    for tier in SIM_TIERS:
        count = tier["count"]
        for i in range(count):
            base_ang = tier["angleOffset"] + (i / count) * math.pi * 2.0
            ang = base_ang + (rng() - 0.5) * 0.12
            r_jit = 1.0 + (rng() - 0.5) * 0.055
            y_jit = (rng() - 0.5) * 0.0005
            s_jit = 0.95 + rng() * 0.12

            rr = tier["ringR"] * r_jit
            dr = tier["dRadius"] * s_jit

            drupelets.append({
                "x": math.cos(ang) * rr * 1000.0,
                "y_sim": (tier["y"] + y_jit) * 1000.0,
                "z": math.sin(ang) * rr * 1000.0,
                "rx": dr * (0.98 + rng() * 0.08) * 1000.0,
                "ry": dr * tier["yScale"] * (0.96 + rng() * 0.08) * 1000.0,
                "rz": dr * (0.98 + rng() * 0.08) * 1000.0,
            })
    return drupelets


def build_uv_ellipsoid(rx: float, ry: float, rz: float, lon_segs: int = 12, lat_segs: int = 8) -> m3d.Manifold:
    """Clean manifold ellipsoid aligned to XYZ (print frame: X=simX, Y=simZ, Z=simY)."""
    verts = [[0.0, 0.0, rz]]  # north pole
    for iy in range(1, lat_segs):
        phi = (iy / lat_segs) * math.pi
        sp, cp = math.sin(phi), math.cos(phi)
        for ix in range(lon_segs):
            th = (ix / lon_segs) * math.pi * 2.0
            verts.append([rx * sp * math.cos(th), ry * sp * math.sin(th), rz * cp])
    verts.append([0.0, 0.0, -rz])  # south pole

    tris = []
    south_idx = len(verts) - 1
    # Top cap
    for ix in range(lon_segs):
        nxt = (ix + 1) % lon_segs
        tris.append([0, 1 + ix, 1 + nxt])
    # Middle quads
    for iy in range(lat_segs - 2):
        r0 = 1 + iy * lon_segs
        r1 = 1 + (iy + 1) * lon_segs
        for ix in range(lon_segs):
            nxt = (ix + 1) % lon_segs
            a, b = r0 + ix, r0 + nxt
            c, d = r1 + ix, r1 + nxt
            tris.append([a, c, d])
            tris.append([a, d, b])
    # Bottom cap
    last_ring = 1 + (lat_segs - 2) * lon_segs
    for ix in range(lon_segs):
        nxt = (ix + 1) % lon_segs
        tris.append([south_idx, last_ring + nxt, last_ring + ix])

    mesh = m3d.Mesh(
        vert_properties=np.array(verts, dtype=np.float32),
        tri_verts=np.array(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


def ensure_ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Ensure 2D polygon vertices are strictly counter-clockwise (positive area) for Clipper2/manifold3d."""
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return list(reversed(pts)) if area < 0.0 else list(pts)


def revolve_profile(pts_rz: list[tuple[float, float]], segs: int = 36) -> m3d.Manifold:
    """Revolve an open or closed `(r, z)` radial profile around Z using manifold3d.revolve."""
    cs = m3d.CrossSection([ensure_ccw(pts_rz)])
    return m3d.Manifold.revolve(cs, circular_segments=segs)


def build_core_manifold(scale: float, z_shift: float) -> m3d.Manifold:
    """Replicate `core` inner flesh envelope from `RaspberryFruit.ts` (lines 240-267)."""
    pts: list[tuple[float, float]] = []
    n = 18
    for i in range(n + 1):
        t = i / n
        y_sim = (-0.0014 - t * 0.0144) * 1000.0
        r_mm = (
            math.pow(math.sin(math.pow(max(0.0, 1.0 - t), 0.58) * math.pi * 0.84), 0.72)
            * 7.4
            * (0.92 if t < 0.1 else 1.0)
        )
        pts.append((max(0.0, r_mm * scale), y_sim * scale + z_shift))
    # Close down along axis Z = 0..top
    pts_closed = [(0.0, pts[0][1])] + pts + [(0.0, pts[-1][1])]
    # Ensure CCW order for CrossSection (going top->bottom on right needs CW unless reversed)
    pts_closed.reverse()
    return revolve_profile(pts_closed, segs=32)


def build_hollow_cavity_manifold(scale: float, z_shift: float) -> m3d.Manifold:
    """Simulator conical hollow interior with bottom breather port + self-supporting <=42 deg roof.

    Keeps the authentic simulator wall thickness (~2.3-4.2 mm at the finger-grasp equator),
    opens softly at Z=0 with a Ø2.6 mm breather bore so squeezed air escapes (true soft compliance!),
    and closes smoothly at 42 deg under the pedicel base (`0.0 mm^2` internal overhang!).
    """
    r_vent = 1.30 * scale
    z_bot = -1.0  # cuts cleanly through Z=0.000 bottom pad!
    z_max_r = 13.6 * scale
    r_max = 4.65 * scale
    z_apex = z_max_r + r_max * 1.12  # ~41.8 deg roof angle from vertical!
    pts = [
        (0.0, z_bot),
        (r_vent, z_bot),
        (r_vent, 1.8 * scale),
        (2.40 * scale, (3.2 + 0.35 * 10.4) * scale),
        (3.85 * scale, (3.2 + 0.70 * 10.4) * scale),
        (r_max, z_max_r),
        (0.0, z_apex),
    ]
    return revolve_profile(pts, segs=32)


def build_calyx_manifold(scale: float, calyx_scale: float, z_crown: float) -> m3d.Manifold:
    """Compact, natural 5-sepal starry calyx cupping the upper berry shoulder (no tall spikes)."""
    cs_base = scale * calyx_scale
    parts: list[m3d.Manifold] = []
    # Central calyx collar seated cleanly into the berry crown
    collar = m3d.Manifold.cylinder(
        height=3.2 * scale,
        radius_low=3.6 * cs_base,
        radius_high=2.0 * cs_base,
        circular_segments=24,
    ).translate([0.0, 0.0, z_crown - 1.8 * scale])
    parts.append(collar)

    # 5 compact upturned calyx leaves (~5.8 mm span, <=43 deg print overhang from vertical)
    for s in range(5):
        ang = (s / 5.0) * math.pi * 2.0 + 0.18
        sepal_len = (5.4 + (s % 2) * 0.7) * cs_base
        rise_z = sepal_len * 0.92
        base_r = 2.0 * cs_base
        n_seg = 5
        segs_hull = []
        for k in range(n_seg):
            t = k / (n_seg - 1)
            r_center = base_r + t * sepal_len * 0.75
            z_center = (z_crown - 1.4 * scale) + math.pow(t, 0.95) * rise_z
            w = max(0.7, 3.2 * cs_base * math.sin(math.pow(max(0.05, 1.0 - t * 0.85), 0.72) * math.pi * 0.78) * (1.0 - 0.72 * t))
            thick = max(0.85, 1.45 - 0.45 * t)
            box = m3d.Manifold.cube([thick, w, thick], center=True).rotate([0.0, -40.0, 0.0]).translate([r_center, 0.0, z_center])
            segs_hull.append(box)
        leaf = m3d.Manifold.batch_boolean(
            [m3d.Manifold.hull(segs_hull[k] + segs_hull[k + 1]) for k in range(len(segs_hull) - 1)],
            m3d.OpType.Add,
        )
        parts.append(leaf.rotate([0.0, 0.0, math.degrees(ang)]))

    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def build_pedicel_and_hook(spec: BerrySpec, z_crown: float) -> tuple[m3d.Manifold, dict]:
    """Build flexible TPU pedicel neck + upright compliant wishbone Christmas-tree snap hook.

    Zero overhangs > 45 deg: every arm rises cleanly at <= 42 deg from vertical with a top
    entry V-funnel (`40 deg`) trapping branches cleanly inside an oval pocket (`4.4 x 5.4 mm`).
    Pulling downward forces the branch smoothly against `32 deg` angled release cams,
    flexing both wishbone arms open symmetrically at the calibrated pull force.
    """
    z_ped_start = z_crown - 1.2
    ped_h = 8.0
    z_hook_base = z_ped_start + ped_h

    # Flexible compliant pedicel neck (subtle S-waist 3.4 -> 2.7 mm -> 3.4 mm)
    ped_pts = [
        (0.0, z_ped_start - 1.0),
        (1.85, z_ped_start - 1.0),
        (1.45, z_ped_start + 2.5),
        (1.32, z_ped_start + 5.0),
        (1.55, z_ped_start + 7.5),
        (1.85, z_hook_base + 1.2),
        (0.0, z_hook_base + 1.2),
    ]
    pedicel = revolve_profile(ped_pts, segs=24)

    # Wishbone compliant branch snap hook (XZ extrusion along Y centered at Y=0)
    h = spec.hook_arm_h_mm
    g = spec.throat_gap_mm
    w = HOOK_WIDTH_MM
    r_half_g = g * 0.5

    # Teardrop pocket inner half-widths vs height `u` from base of hook pocket (`z_p0`)
    z_p0 = z_hook_base + 0.8
    z_mid = z_p0 + 3.0       # Widest branch cradle (R_in = 2.3 mm -> 4.6 mm pocket)
    z_throat = z_p0 + 8.3    # Calibrated pinch waist (`r_half_g`)
    z_top = z_p0 + 11.1      # Compact flared V-funnel mouth (`4.5 mm` open mouth)

    inner_pts = [
        (0.0, z_p0),
        (1.30, z_p0 + 0.5),
        (2.30, z_mid),           # Main 4.6 mm branch cradle belly
        (2.15, z_p0 + 5.1),
        (1.55, z_p0 + 6.9),      # ~32 deg downward-facing cam ramp right below throat
        (r_half_g, z_throat),    # Pinch retention waist (gap = g)
        (r_half_g + 0.40, z_throat + 0.8),
        (2.25, z_top),           # Open V-funnel top mouth (4.5 mm across tips)
    ]
    outer_pts = [
        (2.25 + 0.68 * h, z_top),            # Tapered rounded-look entry tip
        (r_half_g + h * 0.90, z_throat + 0.35),
        (1.55 + h, z_p0 + 6.7),
        (2.20 + h, z_p0 + 5.1),
        (2.35 + h, z_mid),
        (1.75 + h * 0.55, z_p0 + 0.4),
        (1.45, z_hook_base - 0.8),
        (0.0, z_hook_base - 0.8),
    ]
    right_arm_poly = ensure_ccw(inner_pts + outer_pts)
    right_cs = m3d.CrossSection([right_arm_poly])
    # Extrude in +Z by w, center on Z=0, then rotate +90 around X -> arm lies in XZ plane centered at Y=0!
    right_3d = m3d.Manifold.extrude(right_cs, w).translate([0.0, 0.0, -w * 0.5]).rotate([90.0, 0.0, 0.0])
    # Wait: rotate([90,0,0]) maps (x, y_poly, z_extrude) -> (x, -z_extrude, y_poly) -> exact XZ upright!
    left_3d = right_3d.mirror([1.0, 0.0, 0.0])

    # Smooth 3D convex hull loft from Ø 2.7 mm round pedicel -> 4.6 mm wide hook base (0.000 mm^2 flat shelf!)
    ped_disc = m3d.Manifold.cylinder(height=0.4, radius_low=1.32, radius_high=1.32, circular_segments=24).translate([0.0, 0.0, z_hook_base - 3.4])
    hook_seat = m3d.Manifold.cube([3.2 + h * 0.25, w, 0.4], center=True).translate([0.0, 0.0, z_hook_base - 0.8])
    hub_blend = m3d.Manifold.hull(ped_disc + hook_seat)

    hook = right_3d + left_3d + hub_blend

    # Tactile ripeness code pips (`1` = R, `2` = M, `3` = U) along the hook front/back flank (+Y)
    # Tiny rounded ridges extruded only +0.45 mm on +Y face (with 45 deg bottom bevel -> 0 overhangs!)
    pip_parts = []
    for p_idx in range(spec.pips):
        pz = z_p0 + 1.8 + p_idx * 1.9
        px = 2.30 + h * 0.65
        # Small 45-deg diamond ridge so it's legible by sight & touch with zero overhang!
        pip_poly = [
            (0.0, -0.55),
            (0.55, 0.0),
            (0.0, 0.55),
            (-0.55, 0.0),
        ]
        pip_cs = m3d.CrossSection([pip_poly])
        # Extrude slightly into Y wall on both +/- Y flanks
        pip_y = m3d.Manifold.extrude(pip_cs, 0.55).rotate([90.0, 0.0, 0.0]).translate([px, w * 0.5 + 0.10, pz])
        pip_y_neg = pip_y.mirror([0.0, 1.0, 0.0])
        pip_parts.extend([pip_y, pip_y_neg])
        pip_parts.extend([pip_y.mirror([1.0, 0.0, 0.0]), pip_y_neg.mirror([1.0, 0.0, 0.0])])

    if pip_parts:
        hook = m3d.Manifold.batch_boolean([hook, *pip_parts], m3d.OpType.Add)

    force_info = compute_hook_release_force_n(spec)
    force_info.update({
        "z_crown_mm": round(z_crown, 2),
        "z_top_mm": round(z_top, 2),
        "pocket_width_mm": 4.6,
        "pocket_height_mm": round(z_throat - z_p0, 2),
        "throat_gap_mm": g,
        "hook_arm_h_mm": h,
    })
    return pedicel + hook, force_info


def build_single_berry(spec: BerrySpec) -> tuple[trimesh.Trimesh, dict]:
    """Assemble exact simulator drupelets + core + hollow cavity + calyx + pedicel + snap hook."""
    drups = make_sim_drupelets(spec.variant_index)
    # Find min sim Y across drupelets so we trim just 0.50 mm off bottom apex -> solid PEI anchor pad
    y_sim_min = min(d["y_sim"] - d["ry"] for d in drups) * spec.scale
    z_shift = -y_sim_min - 0.50  # bottom sits cleanly at Z = -0.50 .. trimmed at Z = 0.000!
    z_crown = z_shift

    # 1. Exact 62 simulator drupelets + core shell
    solids: list[m3d.Manifold] = []
    for d in drups:
        ell = build_uv_ellipsoid(
            d["rx"] * spec.scale,
            d["rz"] * spec.scale,  # Y_print = Z_sim
            d["ry"] * spec.scale,  # Z_print = Y_sim
            lon_segs=16,
            lat_segs=10,
        ).translate([d["x"] * spec.scale, d["z"] * spec.scale, d["y_sim"] * spec.scale + z_shift])
        solids.append(ell)

    core = build_core_manifold(spec.scale, z_shift)
    solids.append(core)
    berry_outer = m3d.Manifold.batch_boolean(solids, m3d.OpType.Add)

    # 2. Subtract hollow simulator receptacle cavity + flatten bottom apex at Z = 0.000 mm
    cavity = build_hollow_cavity_manifold(spec.scale, z_shift)
    # Also ensure Z < 0 is cleanly sliced flat for Textured PEI adhesion pad (Ø ~6 mm)
    bed_trim = m3d.Manifold.cube([60.0, 60.0, 10.0], center=True).translate([0.0, 0.0, -5.0])
    berry_hollow = berry_outer - cavity - bed_trim

    # 3. Union starry 5-sepal calyx crown + flexible TPU pedicel & wishbone hook
    calyx = build_calyx_manifold(spec.scale, spec.calyx_scale, z_crown)
    ped_hook, hook_meta = build_pedicel_and_hook(spec, z_crown)

    full = m3d.Manifold.batch_boolean([berry_hollow, calyx, ped_hook], m3d.OpType.Add)
    # Keep largest component cleanly (drop any stray disconnected micro-island < 1 mm^3)
    comps = full.decompose()
    if len(comps) > 1:
        comps.sort(key=lambda c: c.volume(), reverse=True)
        full = comps[0]

    # Snap ZMin strictly to 0.000 mm
    bb = full.bounding_box()
    if abs(bb[2]) > 1e-4:
        full = full.translate([0.0, 0.0, -bb[2]])
        bb = full.bounding_box()

    raw_mesh = full.to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.asarray(raw_mesh.vert_properties[:, :3], dtype=np.float64),
        faces=np.asarray(raw_mesh.tri_verts, dtype=np.uint32),
        process=False,
    )
    if tm.volume < 0:
        tm.invert()

    dims = [round(float(bb[3] - bb[0]), 2), round(float(bb[4] - bb[1]), 2), round(float(bb[5] - bb[2]), 2)]
    # Equatorial outer diameter (excluding wider calyx sepals at top)
    mask_eq = (tm.vertices[:, 2] >= 3.0) & (tm.vertices[:, 2] <= 15.0 * spec.scale)
    r_eq = float(np.max(np.hypot(tm.vertices[mask_eq, 0], tm.vertices[mask_eq, 1]))) if np.any(mask_eq) else float(dims[0] * 0.5)

    meta = {
        "name": spec.name,
        "variant_index": spec.variant_index,
        "scale": spec.scale,
        "tier_code": spec.tier_code,
        "label": spec.label,
        "pips": spec.pips,
        "watertight": bool(tm.is_watertight),
        "is_volume": bool(tm.is_volume),
        "volume_mm3": round(float(abs(tm.volume)), 1),
        "est_solid_mass_tpu_g": round(float(abs(tm.volume)) * 0.00112, 2),
        "triangles": int(len(tm.faces)),
        "bbox_mm": dims,
        "berry_equator_od_mm": round(2.0 * r_eq, 2),
        "z_min_mm": round(float(bb[2]), 4),
        "z_max_mm": round(float(bb[5]), 2),
        **hook_meta,
    }
    return tm, meta


def main() -> None:
    KIT_DIR.mkdir(parents=True, exist_ok=True)
    checks_dir = KIT_DIR / "checks"
    checks_dir.mkdir(parents=True, exist_ok=True)

    results = []
    print(f"Building {len(BERRY_SPECS)} simulator-exact TPU Christmas-tree raspberries into {KIT_DIR} ...")
    for spec in BERRY_SPECS:
        tm, meta = build_single_berry(spec)
        stl_path = KIT_DIR / f"{spec.name}.stl"
        tm.export(str(stl_path))
        results.append(meta)
        print(
            f"  {spec.name:24s} | {spec.tier_code} ({spec.pips} pip) | "
            f"berry OD={meta['berry_equator_od_mm']:5.2f} mm | "
            f"bbox={meta['bbox_mm'][0]:.1f}x{meta['bbox_mm'][1]:.1f}x{meta['bbox_mm'][2]:.1f} mm | "
            f"pull~{meta['predicted_release_N']:.2f} N ({meta['predicted_release_gf']:.0f} gf) | "
            f"watertight={meta['watertight']} | tris={meta['triangles']}"
        )

    out_json = checks_dir / "berry_specs.json"
    out_json.write_text(json.dumps({"berries": results}, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved specs -> {out_json}")


if __name__ == "__main__":
    main()
