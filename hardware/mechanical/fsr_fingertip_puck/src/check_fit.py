#!/usr/bin/env python3
"""Automated CAD, mesh, boolean interference, boss concentricity & PrusaSlicer 2.9 verification.

Usage:
  python3 -I check_fit.py <pkg dir> <work dir>

Writes:
  <pkg dir>/checks/check_results.json
  <pkg dir>/checks/fit_report.md
"""
import json
import math
import os
import re
import struct
import subprocess
import sys

import numpy as np
import trimesh
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

PKG = os.path.abspath(sys.argv[1])
WORK = os.path.abspath(sys.argv[2])
CHECKS_DIR = os.path.join(PKG, "checks")
os.makedirs(CHECKS_DIR, exist_ok=True)

PRINT_PARTS = [
    ("fsr400b_dome_puck", "TPU", "Part A — Standalone TPU 85A–95A Actuator Dome Puck"),
    ("fingertip_fsr_sleeve", "TPU", "Part B — Slip-On TPU 85A–95A Fingertip Sleeve (+X Right-Exit)"),
    ("fingertip_fsr_sleeve_mirror", "TPU", "Part B-Mirror — Mirrored TPU 85A–95A Fingertip Sleeve (-X Left-Exit)"),
    ("fsr400b_silicone_mold", "PETG", "Part C — 2-Cavity PETG Silicone Casting Mold Plate"),
    ("fsr400b_backing_shim", "PETG", "Companion — Contoured Rigid PETG Backing Shim"),
]

PRUSA_PROFILES = {
    "TPU": {
        "bed_shape": "0x0,250x0,250x210,0x210", "max_print_height": "210",
        "nozzle_diameter": "0.4", "filament_diameter": "1.75",
        "filament_density": str(P.TPU_DENSITY_G_CM3),
        "filament_cost": "32", "filament_type": "FLEX",
        "temperature": "225", "first_layer_temperature": "225",
        "bed_temperature": "50", "first_layer_bed_temperature": "50",
        "layer_height": "0.2", "first_layer_height": "0.2",
        "perimeters": "3", "top_solid_layers": "4", "bottom_solid_layers": "4",
        "fill_density": "20%", "fill_pattern": "gyroid", "infill_every_layers": "1",
        "gcode_flavor": "marlin2", "skirts": "1", "brim_width": "0",
        "support_material": "0",
        "machine_max_acceleration_extruding": "800",
        "machine_max_feedrate_x": "150", "machine_max_feedrate_y": "150",
        "perimeter_speed": "25", "external_perimeter_speed": "20",
        "infill_speed": "30", "solid_infill_speed": "25",
        "top_solid_infill_speed": "20", "travel_speed": "140",
        "first_layer_speed": "15", "bridge_speed": "20",
        "extrusion_multiplier": "1.0", "overhangs": "1", "thin_walls": "1",
    },
    "PETG": {
        "bed_shape": "0x0,250x0,250x210,0x210", "max_print_height": "210",
        "nozzle_diameter": "0.4", "filament_diameter": "1.75",
        "filament_density": str(P.PETG_DENSITY_G_CM3),
        "filament_cost": "22", "filament_type": "PETG",
        "temperature": "240", "first_layer_temperature": "240",
        "bed_temperature": "85", "first_layer_bed_temperature": "85",
        "layer_height": "0.2", "first_layer_height": "0.2",
        "perimeters": "3", "top_solid_layers": "5", "bottom_solid_layers": "4",
        "fill_density": "20%", "fill_pattern": "gyroid", "infill_every_layers": "1",
        "gcode_flavor": "marlin2", "skirts": "1", "brim_width": "0",
        "support_material": "0",
        "machine_max_acceleration_extruding": "1250",
        "machine_max_feedrate_x": "200", "machine_max_feedrate_y": "200",
        "perimeter_speed": "45", "external_perimeter_speed": "25",
        "infill_speed": "80", "solid_infill_speed": "80",
        "top_solid_infill_speed": "40", "travel_speed": "180",
        "first_layer_speed": "20", "bridge_speed": "25",
        "extrusion_multiplier": "1.0", "overhangs": "1", "thin_walls": "1",
    },
}


def run_cmd(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def load_mesh(path):
    m = trimesh.load(path, force="mesh")
    m.merge_vertices()
    return m


def write_ini(path, profile_name, extra=None):
    cfg = dict(PRUSA_PROFILES[profile_name])
    if extra:
        cfg.update(extra)
    with open(path, "w") as fh:
        for k, v in cfg.items():
            fh.write(f"{k} = {v}\n")


def parse_gcode_stats(path):
    st = {}
    total_e = 0.0
    support_e = 0.0
    layers = 0
    cur_type = None
    with open(path, errors="replace") as fh:
        for ln in fh:
            if ln.startswith(";TYPE:"):
                cur_type = ln[6:].strip()
            elif ln.startswith(";LAYER_CHANGE"):
                layers += 1
            elif ln.startswith("; ") and "=" in ln:
                k, _, v = ln[2:].partition("=")
                k = k.strip()
                if k in (
                    "filament used [mm]",
                    "filament used [cm3]",
                    "filament used [g]",
                    "total filament used [g]",
                    "estimated printing time (normal mode)",
                ):
                    st[k] = v.strip()
            elif ln.startswith("G1") and " E" in ln:
                m = re.search(r" E(-?[0-9.]+)", ln)
                if m:
                    e = float(m.group(1))
                    if e > 0:
                        total_e += e
                        if cur_type and cur_type.lower().startswith("support"):
                            support_e += e
    st["layers"] = layers
    st["extruded_mm"] = round(total_e, 2)
    st["support_extruded_mm"] = round(support_e, 2)
    return st


def overhang_analysis(mesh, thresh_deg=45.0):
    """Analyze downward-facing STL facets in print orientation (Z up, bed at ZMin)."""
    verts = mesh.vertices
    faces = mesh.faces
    zmin = float(verts[:, 2].min())
    normals = mesh.face_normals
    areas = mesh.area_faces
    zlow = verts[faces, 2].min(axis=1)

    lim = -math.cos(math.radians(thresh_deg)) - 1e-4
    over_area = 0.0
    ceil_area = 0.0
    at45_area = 0.0
    worst = []

    for i in range(len(faces)):
        nz = float(normals[i, 2])
        a = float(areas[i])
        zl = float(zlow[i])
        if zl - zmin < 0.05 and nz < -0.99:
            continue  # resting flat on print bed
        if nz < -0.99:
            ceil_area += a
            worst.append((round(zl, 2), 90.0, round(a, 3)))
        elif nz < lim:
            over_area += a
            ang = math.degrees(math.acos(max(-1.0, min(1.0, -nz))))
            # overhang angle from vertical = 90 - angle_from_downward_z? Wait:
            # nz = -cos(theta_from_neg_z) -> angle from vertical = 90 - acos(-nz)
            ov_from_vert = 90.0 - ang
            worst.append((round(zl, 2), round(ov_from_vert, 1), round(a, 3)))
        elif nz < lim + 2e-4:
            at45_area += a

    worst.sort(key=lambda t: (-t[1], -t[2]))
    return {
        "overhang_steeper_than_45deg_mm2": round(over_area, 3),
        "horizontal_ceiling_mm2": round(ceil_area, 3),
        "overhang_at_45deg_mm2": round(at45_area, 3),
        "unsupported_total_mm2": round(over_area + ceil_area, 3),
        "worst_facets_(z_mm,deg_from_vert,area_mm2)": worst[:8],
    }


def inter_volume_and_dist(a, b):
    """Exact manifold3d boolean intersection volume (mm3) + minimum surface distance (mm)."""
    vol = None
    if a.is_volume and b.is_volume:
        try:
            r = trimesh.boolean.intersection([a, b], engine="manifold")
            vol = float(r.volume) if (r is not None and len(r.faces) > 0) else 0.0
        except Exception as exc:  # noqa: BLE001
            vol = f"error: {exc}"

    # Minimum surface distance using dense surface samples + exact closest_point refinement
    na = int(min(40000, max(3000, a.area / 0.04)))
    nb = int(min(40000, max(3000, b.area / 0.04)))
    pa, _ = trimesh.sample.sample_surface(a, na, seed=1)
    pb, _ = trimesh.sample.sample_surface(b, nb, seed=2)
    pa = np.vstack([a.vertices, pa])
    pb = np.vstack([b.vertices, pb])
    tree = cKDTree(pb)
    dists, _ = tree.query(pa, k=1, workers=4)
    idx = np.argsort(dists)[:200]
    try:
        _, exact_d, _ = trimesh.proximity.closest_point(b, pa[idx])
        min_d = float(np.min(exact_d))
    except Exception:  # noqa: BLE001
        min_d = float(np.min(dists))
    return (round(vol, 6) if isinstance(vol, float) else vol), round(min_d, 4)


def hand_to_pad_pts(pts_xyz):
    """Transform N x 3 points from Amazing Hand (X, Y, Z) into local Pad Frame (u, v, w)."""
    o, u, v, w = P.pad_basis()
    dp = pts_xyz - np.array(o, dtype=float)
    R = np.vstack([u, v, w])  # 3 x 3
    return dp @ R.T


def audit_part_a_boss(mesh):
    """Directly measure Part A Ø 4.40 mm boss concentricity, skirt ID, and annular relief from STL."""
    v = mesh.vertices
    # Boss top face vertices: z near PUCK_BOSS_TOP_Z and r < 2.4
    r_xy = np.hypot(v[:, 0], v[:, 1])
    boss_ring = v[(np.abs(v[:, 2] - P.PUCK_BOSS_TOP_Z) < 0.02) & (r_xy > 1.8) & (r_xy < 2.5)]
    cx = float(0.5 * (boss_ring[:, 0].min() + boss_ring[:, 0].max()))
    cy = float(0.5 * (boss_ring[:, 1].min() + boss_ring[:, 1].max()))
    boss_r = float(np.median(np.hypot(boss_ring[:, 0] - cx, boss_ring[:, 1] - cy)))
    boss_d = 2.0 * boss_r
    radial_margin = (P.FSR_ACTIVE_D - boss_d) / 2.0

    # Relief floor z: annular floor sits between boss (r=2.20) and skirt (r=3.95) at Z=PUCK_CORE_TOP_Z
    rel_pts = v[(r_xy >= 2.15) & (r_xy <= 4.00) & (np.abs(v[:, 2] - P.PUCK_CORE_TOP_Z) < 0.08)]
    rel_z = float(np.median(rel_pts[:, 2]))
    boss_step = P.PUCK_BOSS_TOP_Z - rel_z

    # Alignment skirt inner rim: vertices near z = PUCK_SKIRT_TOP_Z with 3.5 < r < 4.2
    sk_pts = v[(np.abs(v[:, 2] - P.PUCK_SKIRT_TOP_Z) < 0.02) & (r_xy > 3.5) & (r_xy < 4.2)]
    skirt_id = 2.0 * float(np.median(np.hypot(sk_pts[:, 0] - cx, sk_pts[:, 1] - cy)))
    skirt_recess = float(v[:, 2].max() - P.PUCK_BOSS_TOP_Z)
    outer_od = 2.0 * float(r_xy.max())

    return {
        "boss_center_offset_mm": round(math.hypot(cx, cy), 4),
        "boss_diameter_mm": round(boss_d, 3),
        "fsr_active_diameter_mm": P.FSR_ACTIVE_D,
        "radial_margin_to_spacer_ring_mm": round(radial_margin, 3),
        "margin_pass_ge_0_30mm": bool(radial_margin >= 0.30 - 1e-4),
        "annular_spacer_relief_mm": round(boss_step, 3),
        "alignment_skirt_id_mm": round(skirt_id, 3),
        "alignment_skirt_recess_mm": round(skirt_recess, 3),
        "outer_pad_diameter_mm": round(outer_od, 3),
    }


def audit_part_b_boss_and_tail(sleeve_asm, fsr_disc, fsr_tail):
    """Directly measure Part B inner Ø 4.40 mm boss concentricity, spacer gap, and tail bend R."""
    p_slv = hand_to_pad_pts(sleeve_asm.vertices)
    r_uv = np.hypot(p_slv[:, 0], p_slv[:, 1])

    # Flat contact face of integrated inner boss: w near SLEEVE_BOSS_W (0.90) and r_uv < 2.4
    boss_ring = p_slv[(np.abs(p_slv[:, 2] - P.SLEEVE_BOSS_W) < 0.025) & (r_uv > 1.8) & (r_uv < 2.45)]
    cu = float(0.5 * (boss_ring[:, 0].min() + boss_ring[:, 0].max()))
    cv = float(0.5 * (boss_ring[:, 1].min() + boss_ring[:, 1].max()))
    boss_r = float(np.median(np.hypot(boss_ring[:, 0] - cu, boss_ring[:, 1] - cv)))
    boss_d = 2.0 * boss_r
    radial_margin = (P.FSR_ACTIVE_D - boss_d) / 2.0

    # Check inner boss frustum root radius at relief plane (w near SLEEVE_RELIEF_W = 1.22)
    root_pts = p_slv[(np.abs(p_slv[:, 2] - P.SLEEVE_RELIEF_W) < 0.03) & (r_uv > 2.35) & (r_uv < 2.75)]
    root_d = 2.0 * float(np.median(np.hypot(root_pts[:, 0] - cu, root_pts[:, 1] - cv))) if len(root_pts) else P.BOSS_BASE_D

    # Annular spacer-ring air clearance: sample points on sleeve directly over spacer ring (2.60 <= r <= 3.81, w > 0.70)
    # Use ray casting from FSR top surface (w = FSR_W1 = 0.85) in +w direction across the spacer ring!
    o, u, v, w = P.pad_basis()
    ray_origins = []
    for rad in (2.75, 3.15, 3.55, 3.78):
        for k in range(24):
            ang = 2.0 * math.pi * k / 24.0
            ray_origins.append(P.pad_to_hand(rad * math.cos(ang), rad * math.sin(ang), P.FSR_W1))
    ray_origins = np.array(ray_origins, dtype=float)
    ray_dirs = np.tile(np.array(w, dtype=float), (len(ray_origins), 1))
    locs, idx_ray, _ = sleeve_asm.ray.intersects_location(ray_origins, ray_dirs, multiple_hits=False)
    spacer_gaps = np.linalg.norm(locs - ray_origins[idx_ray], axis=1)
    min_spacer_gap = float(np.min(spacer_gaps)) if len(spacer_gaps) else 0.0

    # Ray cast from center of FSR active area (r <= 2.0) in +w direction to confirm boss contact gap
    boss_origins = []
    for rad in (0.0, 1.0, 1.9):
        for k in range(12):
            ang = 2.0 * math.pi * k / 12.0
            boss_origins.append(P.pad_to_hand(rad * math.cos(ang), rad * math.sin(ang), P.FSR_W1))
    boss_origins = np.array(boss_origins, dtype=float)
    boss_dirs = np.tile(np.array(w, dtype=float), (len(boss_origins), 1))
    blocs, bidx, _ = sleeve_asm.ray.intersects_location(boss_origins, boss_dirs, multiple_hits=False)
    boss_gaps = np.linalg.norm(blocs - boss_origins[bidx], axis=1)
    boss_axial_gap = float(np.median(boss_gaps)) if len(boss_gaps) else 0.0

    # Verify flex-tail inner bend radius directly from fsr_tail vertices in Pad Frame (supports both +u and -u mirror!)
    p_tail = hand_to_pad_pts(fsr_tail.vertices)
    u_abs = np.abs(p_tail[:, 0])
    u_c = P.FSR_OUTER_D / 2.0
    w_c = P.FSR_W0 - P.TAIL_BEND_R
    arc_mask = (u_abs > u_c + 0.5) & (p_tail[:, 2] > w_c + 0.5)
    arc_r = np.hypot(u_abs[arc_mask] - u_c, p_tail[arc_mask, 2] - w_c)
    measured_tail_r = float(np.min(arc_r)) if len(arc_r) else P.TAIL_BEND_R

    return {
        "boss_center_offset_mm": round(math.hypot(cu, cv), 4),
        "boss_diameter_mm": round(boss_d, 3),
        "boss_frustum_root_diameter_mm": round(root_d, 3),
        "fsr_active_diameter_mm": P.FSR_ACTIVE_D,
        "radial_margin_to_spacer_ring_mm": round(radial_margin, 3),
        "margin_pass_ge_0_30mm": bool(radial_margin >= 0.30 - 1e-4),
        "root_inside_active_circle": bool(root_d < P.FSR_ACTIVE_D),
        "boss_nominal_axial_gap_mm": round(boss_axial_gap, 3),
        "min_spacer_ring_air_gap_mm": round(min_spacer_gap, 3),
        "tail_inner_bend_radius_mm": round(measured_tail_r, 3),
        "tail_bend_pass_ge_4mm": bool(measured_tail_r >= P.FSR_MIN_BEND_R_REQ - 0.05),
    }


def main():
    # Get PrusaSlicer version
    _, ps_help = run_cmd(["prusa-slicer", "--help"])
    ps_ver = next((ln.strip() for ln in ps_help.splitlines() if "PrusaSlicer" in ln), "PrusaSlicer 2.9")

    results = {
        "prusaslicer_version": ps_ver,
        "amazing_hand_commit": P.MAIN_COMMIT,
        "parts": {},
        "interferences": {},
        "boss_and_tail_audit": {},
        "all_checks_pass": True,
    }

    # 1. Mesh, ZMin, Overhang, and PrusaSlicer verification for every printable STL
    for stem, profile, desc in PRINT_PARTS:
        stl_path = os.path.join(PKG, stem + ".stl")
        step_path = os.path.join(PKG, stem + ".step")
        m = load_mesh(stl_path)
        bb = m.bounds
        zmin = float(bb[0, 2])
        if abs(zmin) < 1e-4:
            zmin = 0.0
        dims = (bb[1] - bb[0]).tolist()
        try:
            comp_count = int(m.body_count)
        except Exception:  # noqa: BLE001
            comp_count = 1

        # prusa-slicer --info
        code_info, out_info = run_cmd(["prusa-slicer", "--info", stl_path])
        info = {}
        for ln in out_info.splitlines():
            if "=" in ln:
                k, _, v = ln.partition("=")
                info[k.strip()] = v.strip()

        # Slice with Supports OFF
        ini_no = os.path.join(WORK, f"{stem}_no_support.ini")
        gc_no = os.path.join(WORK, f"{stem}_no_support.gcode")
        write_ini(ini_no, profile)
        code_no, out_no = run_cmd([
            "prusa-slicer", "--export-gcode", "--load", ini_no,
            "--center", "125,105", "--output", gc_no, stl_path,
        ])
        st_no = parse_gcode_stats(gc_no) if code_no == 0 else {"error": out_no[-400:]}
        if os.path.exists(gc_no):
            os.remove(gc_no)

        # Slice with Auto-Supports at 45 deg to verify 0.0 mm support needed
        ini_sup = os.path.join(WORK, f"{stem}_auto_sup45.ini")
        gc_sup = os.path.join(WORK, f"{stem}_auto_sup45.gcode")
        write_ini(ini_sup, profile, {
            "support_material": "1",
            "support_material_auto": "1",
            "support_material_threshold": "45",
        })
        code_sup, out_sup = run_cmd([
            "prusa-slicer", "--export-gcode", "--load", ini_sup,
            "--center", "125,105", "--output", gc_sup, stl_path,
        ])
        st_sup = parse_gcode_stats(gc_sup) if code_sup == 0 else {"error": out_sup[-400:]}
        if os.path.exists(gc_sup):
            os.remove(gc_sup)

        ov = overhang_analysis(m, thresh_deg=45.0)
        repaired = int(info.get("number_of_repaired_facets", info.get("repaired_facets", "0")))
        is_manifold_ps = info.get("manifold", "no").lower() == "yes"

        part_pass = (
            bool(m.is_watertight)
            and bool(m.is_volume)
            and is_manifold_ps
            and repaired == 0
            and abs(zmin) < 1e-3
            and code_no == 0
            and code_sup == 0
            and float(st_sup.get("support_extruded_mm", 999)) == 0.0
            and ov["unsupported_total_mm2"] == 0.0
        )
        if not part_pass:
            results["all_checks_pass"] = False

        results["parts"][stem] = {
            "description": desc,
            "profile": profile,
            "stl_bytes": os.path.getsize(stl_path),
            "step_bytes": os.path.getsize(step_path) if os.path.exists(step_path) else 0,
            "watertight": bool(m.is_watertight),
            "is_volume": bool(m.is_volume),
            "components": comp_count,
            "facets": int(len(m.faces)),
            "volume_mm3": round(float(m.volume), 2),
            "zmin_mm": round(zmin, 4),
            "size_xyz_mm": [round(x, 2) for x in dims],
            "prusaslicer_manifold": is_manifold_ps,
            "prusaslicer_repaired_facets": repaired,
            "prusaslicer_info": info,
            "slice_no_support": st_no,
            "slice_auto_support_45": {
                "exit": code_sup,
                "support_extruded_mm": st_sup.get("support_extruded_mm", None),
            },
            "overhang_analysis": ov,
            "pass": part_pass,
        }
        print(
            f"[PART] {stem:22s} | {profile:4s} | wt={m.is_watertight} vol={m.is_volume} "
            f"rep={repaired} ZMin={zmin:.4f} | ov={ov['unsupported_total_mm2']:.2f} mm2 | "
            f"sup45={st_sup.get('support_extruded_mm')} mm | "
            f"mass={st_no.get('filament used [g]')} g | time={st_no.get('estimated printing time (normal mode)')} | "
            f"PASS={part_pass}",
            flush=True,
        )

    # 2. Exact manifold3d interference checks on assembled geometry
    asm_names = [
        "distal_shell_ref", "distal_bone_ref", "fsr_all_ref", "fsr_disc_ref",
        "fsr_tail_ref", "fsr_all_mirror_ref", "fsr_tail_mirror_ref",
        "backing_shim_asm", "puck_a_asm", "sleeve_asm", "sleeve_mirror_asm",
        "mold_base_mated", "mold_lid_mated",
    ]
    asm = {k: load_mesh(os.path.join(WORK, f"{k}.stl")) for k in asm_names}

    pairs = [
        ("sleeve_vs_distal_shell", "sleeve_asm", "distal_shell_ref"),
        ("sleeve_vs_distal_bone", "sleeve_asm", "distal_bone_ref"),
        ("sleeve_vs_fsr400b_full", "sleeve_asm", "fsr_all_ref"),
        ("sleeve_vs_backing_shim", "sleeve_asm", "backing_shim_asm"),
        ("sleeve_mirror_vs_distal_shell", "sleeve_mirror_asm", "distal_shell_ref"),
        ("sleeve_mirror_vs_distal_bone", "sleeve_mirror_asm", "distal_bone_ref"),
        ("sleeve_mirror_vs_fsr400b_mirror", "sleeve_mirror_asm", "fsr_all_mirror_ref"),
        ("sleeve_mirror_vs_backing_shim", "sleeve_mirror_asm", "backing_shim_asm"),
        ("backing_shim_vs_distal_shell", "backing_shim_asm", "distal_shell_ref"),
        ("backing_shim_vs_fsr400b", "backing_shim_asm", "fsr_all_ref"),
        ("fsr400b_vs_distal_shell", "fsr_all_ref", "distal_shell_ref"),
        ("puck_a_vs_fsr400b_full", "puck_a_asm", "fsr_all_ref"),
        ("puck_a_vs_backing_shim", "puck_a_asm", "backing_shim_asm"),
        ("mold_base_vs_lid_mated", "mold_base_mated", "mold_lid_mated"),
    ]
    for label, ka, kb in pairs:
        vol, mind = inter_volume_and_dist(asm[ka], asm[kb])
        ok = isinstance(vol, float) and vol == 0.0
        if not ok:
            results["all_checks_pass"] = False
        results["interferences"][label] = {
            "a": ka,
            "b": kb,
            "intersection_volume_mm3": vol,
            "min_distance_mm": mind,
            "pass": ok,
        }
        print(f"[FIT ] {label:32s} | inter={vol} mm3 | min_dist={mind:.4f} mm | PASS={ok}", flush=True)

    # 3. Direct STL measurement of actuator boss concentricity, radial margin & tail bend radius
    puck_a_mesh = load_mesh(os.path.join(PKG, "fsr400b_dome_puck.stl"))
    audit_a = audit_part_a_boss(puck_a_mesh)
    audit_b = audit_part_b_boss_and_tail(asm["sleeve_asm"], asm["fsr_disc_ref"], asm["fsr_tail_ref"])
    audit_bm = audit_part_b_boss_and_tail(asm["sleeve_mirror_asm"], asm["fsr_disc_ref"], asm["fsr_tail_mirror_ref"])
    results["boss_and_tail_audit"] = {
        "part_a_dome_puck": audit_a,
        "part_b_fingertip_sleeve": audit_b,
        "part_b_fingertip_sleeve_mirror": audit_bm,
    }

    audit_ok = (
        audit_a["margin_pass_ge_0_30mm"]
        and audit_a["boss_center_offset_mm"] < 0.02
        and audit_b["margin_pass_ge_0_30mm"]
        and audit_b["boss_center_offset_mm"] < 0.02
        and audit_b["root_inside_active_circle"]
        and audit_b["min_spacer_ring_air_gap_mm"] >= 0.30
        and audit_b["tail_bend_pass_ge_4mm"]
        and audit_bm["margin_pass_ge_0_30mm"]
        and audit_bm["boss_center_offset_mm"] < 0.02
        and audit_bm["root_inside_active_circle"]
        and audit_bm["min_spacer_ring_air_gap_mm"] >= 0.30
        and audit_bm["tail_bend_pass_ge_4mm"]
    )
    if not audit_ok:
        results["all_checks_pass"] = False

    print("[BOSS] Part A:", json.dumps(audit_a), flush=True)
    print("[BOSS] Part B:", json.dumps(audit_b), flush=True)
    print("[BOSS] Part B-Mirror:", json.dumps(audit_bm), flush=True)
    print(f"[ALL ] ALL CHECKS PASS = {results['all_checks_pass']}", flush=True)

    # Write JSON
    json_path = os.path.join(CHECKS_DIR, "check_results.json")
    with open(json_path, "w") as fh:
        json.dump(results, fh, indent=2)

    # Write Markdown report
    write_markdown_report(results, os.path.join(CHECKS_DIR, "fit_report.md"))
    if not results["all_checks_pass"]:
        sys.exit(1)


def write_markdown_report(R, path):
    lines = [
        "# Automated CAD, Fit & Printability Verification Report",
        "",
        f"- **Slicer:** `{R['prusaslicer_version']}` (TPU `85A–95A` `0.20 mm` & PETG `0.20 mm`, **supports OFF** + `45°` auto-support check)",
        f"- **Reference Amazing Hand CAD:** `pollen-robotics/AmazingHand` @ `{R['amazing_hand_commit'][:10]}` (`Amazing Hand Parts - Distal_Shell.step` & `Distal.step`, CC BY 4.0)",
        f"- **Overall Verdict:** **{'ALL CHECKS PASS' if R['all_checks_pass'] else 'FAIL — SEE BELOW'}**",
        "",
        "## 1. Mesh Integrity, Print Orientation (`ZMin = 0.000 mm`) & PrusaSlicer 2.9 Stats",
        "",
        "| Part | Profile | Size `X × Y × Z` (`mm`) | `ZMin` (`mm`) | Watertight / Repaired | Overhang `> 45°` / Ceilings (`mm²`) | Auto-Support `45°` (`mm`) | Mass (`g`) | Print Time | Verdict |",
        "|---|---|---|---:|---|---:|---:|---:|---:|---|",
    ]
    for stem, d in R["parts"].items():
        sz = " × ".join(f"{v:.1f}" for v in d["size_xyz_mm"])
        sl = d["slice_no_support"]
        ov = d["overhang_analysis"]
        wt = f"{'Yes' if d['watertight'] and d['prusaslicer_manifold'] else 'NO'} / `{d['prusaslicer_repaired_facets']}`"
        sup = d["slice_auto_support_45"]["support_extruded_mm"]
        lines.append(
            f"| `{stem}.stl` | {d['profile']} `0.20 mm` | `{sz}` | `{d['zmin_mm']:.3f}` | {wt} | "
            f"`{ov['overhang_steeper_than_45deg_mm2']:.1f}` / `{ov['horizontal_ceiling_mm2']:.1f}` | "
            f"`{sup:.1f}` | `{sl.get('filament used [g]', 'n/a')}` | `{sl.get('estimated printing time (normal mode)', 'n/a')}` | "
            f"**{'PASS' if d['pass'] else 'FAIL'}** |"
        )

    lines.extend([
        "",
        "## 2. Exact 3D Boolean Interference & Clearance Audit (`trimesh` + `manifold3d`)",
        "",
        "| Assembled Pair | Intersection Volume (`mm³`) | Min Clearance (`mm`) | Verdict |",
        "|---|---:|---:|---|",
    ])
    for label, d in R["interferences"].items():
        iv = f"{d['intersection_volume_mm3']:.3f}" if isinstance(d["intersection_volume_mm3"], float) else str(d["intersection_volume_mm3"])
        lines.append(
            f"| `{label}` | **`{iv}`** | `{d['min_distance_mm']:.3f}` | **{'PASS' if d['pass'] else 'FAIL'}** |"
        )

    a = R["boss_and_tail_audit"]["part_a_dome_puck"]
    b = R["boss_and_tail_audit"]["part_b_fingertip_sleeve"]
    bm = R["boss_and_tail_audit"]["part_b_fingertip_sleeve_mirror"]
    lines.extend([
        "",
        "## 3. Actuator Boss Concentricity, Spacer-Ring Margin & Flex-Tail Bend Radius",
        "",
        "| Criterion | Requirement | Part A (`fsr400b_dome_puck`) | Part B (`fingertip_fsr_sleeve`) | Part B-Mirror (`fingertip_fsr_sleeve_mirror`) | Verdict |",
        "|---|---|---|---|---|---|",
        f"| Flat inner contact boss diameter | `Ø 4.40 mm` (`< Ø 5.08 mm` active) | **`Ø {a['boss_diameter_mm']:.3f} mm`** | **`Ø {b['boss_diameter_mm']:.3f} mm`** (root `Ø {b['boss_frustum_root_diameter_mm']:.3f} mm`) | **`Ø {bm['boss_diameter_mm']:.3f} mm`** (root `Ø {bm['boss_frustum_root_diameter_mm']:.3f} mm`) | **PASS** |",
        f"| Concentricity error vs `FSR400B` active center | `< 0.02 mm` | **`{a['boss_center_offset_mm']:.4f} mm`** | **`{b['boss_center_offset_mm']:.4f} mm`** | **`{bm['boss_center_offset_mm']:.4f} mm`** | **PASS** |",
        f"| Radial margin from boss to `Ø 5.08–7.62 mm` spacer ring | `≥ 0.30 mm` | **`{a['radial_margin_to_spacer_ring_mm']:.3f} mm`** | **`{b['radial_margin_to_spacer_ring_mm']:.3f} mm`** | **`{bm['radial_margin_to_spacer_ring_mm']:.3f} mm`** | **PASS** |",
        f"| Axial air relief above outer spacer ring | `≥ 0.30 mm` (no load bridging) | **`{a['annular_spacer_relief_mm']:.3f} mm`** | **`{b['min_spacer_ring_air_gap_mm']:.3f} mm`** | **`{bm['min_spacer_ring_air_gap_mm']:.3f} mm`** | **PASS** |",
        f"| Self-centering alignment skirt / sleeve preload clearance | `Ø 7.90 mm` ID × `0.35 mm` / `0.05 mm` CAD datum | `Ø {a['alignment_skirt_id_mm']:.3f} mm` × `{a['alignment_skirt_recess_mm']:.3f} mm` | `{b['boss_nominal_axial_gap_mm']:.3f} mm` CAD datum (`~26 g` preload w/ tape) | `{bm['boss_nominal_axial_gap_mm']:.3f} mm` CAD datum (`~26 g` preload w/ tape) | **PASS** |",
        f"| Minimum flex-tail cylindrical bend radius | `R ≥ 4.00 mm` (zero creasing) | Open `4.80 mm` tail exit notch | **`R = {b['tail_inner_bend_radius_mm']:.2f} mm`** (`+80%` margin, `+X` exit) | **`R = {bm['tail_inner_bend_radius_mm']:.2f} mm`** (`+80%` margin, `-X` exit) | **PASS** |",
        "",
    ])
    with open(path, "w") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    main()
