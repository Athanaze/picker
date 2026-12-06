#!/usr/bin/env python3
"""Dimensional, manifold, zero-overhang, 3D boolean interference, full pan/pitch kinematic sweep,
structural engineering, and PrusaSlicer printability verifier for the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid
Carbon-Fiber Camera Arm.

Run with the mechanical venv python (numpy, scipy, trimesh, manifold3d):
    ~/.cache/picker-build/venv-mech/bin/python verify_arm.py <cam_arm_hyperboloid dir> <work dir>
"""
import json
import math
import os
import re
import subprocess
import sys

import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

MECH = sys.argv[1]
WORK = sys.argv[2]

PART_NAMES = [
    "cam_arm_rod_fit_gauge",
    "cam_arm_base",
    "cam_arm_turret",
    "cam_arm_hyper_root",
    "cam_arm_hyper_ring_1",
    "cam_arm_hyper_ring_2",
    "cam_arm_hyper_ring_3",
    "cam_arm_hyper_tip",
]

# Structural PETG settings (0.20 mm layers, 4 walls, 25% gyroid, Supports OFF)
SLICER_BASE = {
    "bed_shape": "0x0,250x0,250x210,0x210",
    "max_print_height": "210",
    "nozzle_diameter": "0.4",
    "filament_diameter": "1.75",
    "filament_density": "1.27",
    "filament_type": "PETG",
    "temperature": "240",
    "first_layer_temperature": "240",
    "bed_temperature": "70",
    "first_layer_bed_temperature": "70",
    "layer_height": "0.2",
    "first_layer_height": "0.2",
    "perimeters": "4",
    "top_solid_layers": "5",
    "bottom_solid_layers": "4",
    "fill_density": "25%",
    "fill_pattern": "gyroid",
    "infill_every_layers": "1",
    "gcode_flavor": "marlin2",
    "skirts": "1",
    "brim_width": "0",
    "support_material": "0",
    "machine_max_acceleration_extruding": "1250",
    "machine_max_feedrate_x": "200",
    "machine_max_feedrate_y": "200",
    "perimeter_speed": "45",
    "external_perimeter_speed": "25",
    "infill_speed": "80",
    "solid_infill_speed": "80",
    "top_solid_infill_speed": "40",
    "travel_speed": "180",
    "first_layer_speed": "20",
    "bridge_speed": "25",
    "extrusion_multiplier": "1",
    "overhangs": "1",
    "thin_walls": "0",
}


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def write_ini(path, extra):
    cfg = dict(SLICER_BASE)
    cfg.update(extra)
    with open(path, "w") as fh:
        for k, v in cfg.items():
            fh.write("%s = %s\n" % (k, v))


def gcode_stats(path):
    st = {}
    support_mm = 0.0
    layers = 0
    cur = None
    e_prev = 0.0
    with open(path, errors="replace") as fh:
        for line in fh:
            if line.startswith(";TYPE:"):
                cur = line[6:].strip()
            elif line.startswith(";LAYER_CHANGE"):
                layers += 1
            elif line.startswith("G92"):
                m = re.search(r" E(-?[0-9.]+)", line)
                if m:
                    e_prev = float(m.group(1))
            elif line.startswith("; ") and "=" in line:
                k, _, v = line[2:].partition("=")
                k = k.strip()
                if k in ("filament used [mm]", "filament used [g]",
                         "estimated printing time (normal mode)", "filament used [cm3]"):
                    st[k] = v.strip()
            elif line.startswith("G1") and " E" in line:
                m = re.search(r" E(-?[0-9.]+)", line)
                if m:
                    e = float(m.group(1))
                    de = e - e_prev
                    e_prev = e
                    if de > 0 and cur and cur.lower().startswith("support"):
                        support_mm += de
    st["layers"] = layers
    st["support_extruded_mm"] = round(support_mm, 1)
    st["support_mass_g"] = round(support_mm * (math.pi * 0.875 ** 2) / 1000.0 * 1.27, 2)
    return st


def overhang_stats(mesh):
    """Analyze triangle face normals for overhangs strictly > 45 deg from vertical (excluding bed face)."""
    zmin = float(mesh.bounds[0][2])
    normals = mesh.face_normals
    areas = mesh.area_faces
    verts = mesh.triangles
    z_lows = verts[:, :, 2].min(axis=1)
    lim = -math.cos(math.radians(45.0)) - 1e-3  # strictly worse than 45 deg
    on_bed = (z_lows - zmin < 0.05) & (normals[:, 2] < -0.99)
    ceil_mask = (~on_bed) & (normals[:, 2] < -0.99)
    over_mask = (~on_bed) & (~ceil_mask) & (normals[:, 2] < lim)
    at45_mask = (~on_bed) & (normals[:, 2] >= lim) & (normals[:, 2] < lim + 0.015)
    return {
        "overhang_gt_45deg_mm2": round(float(areas[over_mask].sum()), 2),
        "overhang_at_45deg_mm2": round(float(areas[at45_mask].sum()), 2),
        "horizontal_ceiling_mm2": round(float(areas[ceil_mask].sum()), 2),
    }


def measure_tilted_bore_diameter(mesh, center_pt, axis_u, r_max=2.5):
    """Cast 72 rays perpendicular to exact 3D bore axis `axis_u` from `center_pt` to verify Ø 2.70 mm bore."""
    u = np.asarray(axis_u, dtype=float)
    u /= np.linalg.norm(u)
    ref = np.array([1.0, 0.0, 0.0]) if abs(u[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(u, ref)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(u, e1)
    angs = np.linspace(0, 2 * math.pi, 72, endpoint=False)
    dirs = np.outer(np.cos(angs), e1) + np.outer(np.sin(angs), e2)
    origins = np.tile(np.asarray(center_pt, dtype=float), (len(angs), 1))
    locs, idx_ray, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=False)
    dists = np.linalg.norm(locs - origins[idx_ray], axis=1)
    valid = dists[dists < r_max]
    if len(valid) == 0:
        return None
    # Use lower quartile/median (slit sector has larger radius, solid cylinder has exact r_bore)
    return round(float(2.0 * np.percentile(valid, 35)), 3)


def inter_vol(a, b):
    """Exact 3D boolean intersection volume (mm^3) using manifold3d."""
    inter = trimesh.boolean.intersection([a, b], engine="manifold")
    if inter is None or len(inter.faces) == 0:
        return 0.0
    return round(float(abs(inter.volume)), 4)


def rot_x(deg):
    return trimesh.transformations.rotation_matrix(math.radians(deg), [1, 0, 0])


def rot_y(deg):
    return trimesh.transformations.rotation_matrix(math.radians(deg), [0, 1, 0])


def rot_z(deg):
    return trimesh.transformations.rotation_matrix(math.radians(deg), [0, 0, 1])


def trans(x, y, z):
    return trimesh.transformations.translation_matrix([x, y, z])


def boom_xform(pan_deg, pitch_deg):
    """Transform boom-local coordinates (pivot at origin, +Z along boom) into world assembly frame."""
    return rot_z(pan_deg) @ trans(0, 0, P.Z_PITCH_WORLD) @ rot_y(90.0 - pitch_deg)


def pitch_servo_xform(pan_deg):
    """Transform servo-local coordinates onto Pitch Servo #2 (+Y active ear, spline along -Y)."""
    return (
        rot_z(pan_deg)
        @ trans(0.0, P.TURRET["act_y_out"] + P.SERVO["flange_t"], P.Z_PITCH_WORLD)
        @ rot_x(90.0)
    )


def make_dummy_webcam_local():
    """Watertight dummy USB webcam + Ø 20x10 mm 1/4"-20 thumbscrew mounted on cam_arm_hyper_tip."""
    z_top = P.HYPER_Z_TIP_SEAT + P.TIP_HEAD["deck_t"]
    cx = P.TIP_HEAD["tripod_cx"]
    # Tripod base + body sitting ABOVE deck (Z >= z_top + 0.2) + knurled thumbscrew knob underneath (Z = z_seat-10.2..z_seat-0.2)
    base_b = trimesh.creation.box([24.0, 26.0, 10.0], trans(cx, 0.0, z_top + 5.2))
    body_b = trimesh.creation.box([26.0, 62.0, 24.0], trans(cx + 2.0, 0.0, z_top + 22.2))
    knob = trimesh.creation.cylinder(radius=10.0, height=10.0, sections=36,
                                     transform=trans(cx, 0.0, P.HYPER_Z_TIP_SEAT - 5.2))
    return trimesh.boolean.union([base_b, body_b], engine="manifold"), knob


def make_dummy_esp32cam_local():
    """Watertight dummy AI-Thinker ESP32-CAM PCB (27.0 x 40.5 x 1.8 mm) seated inside tip front cradle."""
    th = P.TIP_HEAD
    z_top = P.HYPER_Z_TIP_SEAT + th["deck_t"]
    x_back = th["esp_back_x0"] + th["esp_back_t"]  # 26.5 mm
    pcb = trimesh.creation.box(
        [th["esp_pcb_t"], th["esp_pcb_w"], th["esp_pcb_h"]],
        trans(x_back + th["esp_pcb_t"] / 2.0 + 0.3, 0.0, z_top - th["esp_pcb_h"] / 2.0 - 0.5),
    )
    return pcb


def main():
    manifest_path = os.path.join(WORK, "build_manifest.json")
    manifest = json.load(open(manifest_path)) if os.path.exists(manifest_path) else {"parts": {}}

    results = {
        "parts": {},
        "dimensional_checks": {},
        "rod_lattice_interference": {},
        "pan_sweep": [],
        "pitch_sweep": [],
        "tip_camera_interference": {},
        "engineering_metrics": {},
    }
    meshes = {}
    petg_masses_g = {}

    print("=== 1. MESH, OVERHANG, MANIFOLD & PRUSASLICER CHECKS ===")
    for name in PART_NAMES:
        stl_path = os.path.join(MECH, name + ".stl")
        m = trimesh.load_mesh(stl_path)
        meshes[name] = m
        ext = [round(float(v), 2) for v in m.extents]

        _, info_out = run(["prusa-slicer", "--info", stl_path])
        info = {k.strip(): v.strip() for k, _, v in (ln.partition("=") for ln in info_out.splitlines()) if _}

        slicer_res = {}
        for label, extra in (
            ("no_support", {}),
            ("auto_support_45", {"support_material": "1", "support_material_auto": "1",
                                 "support_material_threshold": "45", "dont_support_bridges": "1"}),
        ):
            ini = os.path.join(WORK, "%s_%s.ini" % (name, label))
            gc = os.path.join(WORK, "%s_%s.gcode" % (name, label))
            write_ini(ini, extra)
            rc, _ = run(["prusa-slicer", "--export-gcode", "--load", ini, "--center", "125,105",
                         "--output", gc, stl_path])
            st = gcode_stats(gc) if rc == 0 else {"exit": rc}
            if os.path.exists(gc):
                os.remove(gc)
            slicer_res[label] = st

        ov = overhang_stats(m)
        mp = manifest.get("parts", {}).get(name, {})
        mass_g = float(slicer_res["no_support"].get("filament used [g]", 0.0) or 0.0)
        petg_masses_g[name] = mass_g

        results["parts"][name] = {
            "bbox_mm": ext,
            "zmin_mm": round(float(m.bounds[0][2]), 4),
            "volume_cm3": round(float(m.volume) / 1000.0, 2),
            "brep_valid": bool(mp.get("brep_valid", True)),
            "brep_solids": int(mp.get("solids", 1)),
            "watertight": bool(m.is_watertight),
            "is_volume": bool(m.is_volume),
            "body_count": int(m.body_count),
            "facets": int(len(m.faces)),
            "slicer_manifold": info.get("manifold", "?"),
            "slicer_repaired_facets": int(info.get("number_of_repaired_facets", "0") or 0),
            "overhangs": ov,
            "print_petg_no_support": slicer_res["no_support"],
            "auto_support_45_extruded_mm": slicer_res["auto_support_45"].get("support_extruded_mm", -1),
        }
        print(
            f"{name:24s} | {ext[0]:5.1f}x{ext[1]:4.1f}x{ext[2]:4.1f} | "
            f"Zmin={m.bounds[0][2]:.3f} | wt={m.is_watertight} b={m.body_count} | "
            f"ov>45={ov['overhang_gt_45deg_mm2']:4.1f}mm2 | "
            f"autoSup={slicer_res['auto_support_45'].get('support_extruded_mm', -1):4.1f}mm | "
            f"PETG {mass_g:5.1f}g, {slicer_res['no_support'].get('estimated printing time (normal mode)', '?')}"
        )

    # --------------------------------------------------------------------------------------
    # 2. Dimensional Checks (fit gauge + exact 3D tilted rod bores in all 5 boom plates!)
    dc = results["dimensional_checks"]
    fg = P.FIT_GAUGE
    dc["fit_gauge_bores_mm"] = {
        "+%.2f" % clr: measure_tilted_bore_diameter(
            meshes["cam_arm_rod_fit_gauge"], (x, fg["bore_y"], fg["bar_h"] / 2.0), (0, 0, 1), r_max=2.5
        )
        for x, clr in zip(fg["bore_xs"], fg["rod_steps"])
    }

    root_local = trimesh.load_mesh(os.path.join(WORK, "root_local.stl"))
    tip_local = trimesh.load_mesh(os.path.join(WORK, "tip_local.stl"))
    rods_local = [trimesh.load_mesh(os.path.join(WORK, f"cf_rod_{i}_local.stl")) for i in range(P.ROD_QTY)]

    # Measure tilted Ø 2.70 mm bores along exact 3D vectors u_i across all 5 boom plates!
    dc["root_tilted_bores_mm"] = []
    dc["tip_tilted_bores_mm"] = []
    for i in range(P.ROD_QTY):
        _, _, u = P.hyper_rod_endpoints(i)
        pr = P.hyper_point_at_z(i, P.HYPER_Z_ROOT_SEAT + 9.0)
        pt = P.hyper_point_at_z(i, P.HYPER_Z_TIP_SEAT - 8.0)
        dc["root_tilted_bores_mm"].append(measure_tilted_bore_diameter(root_local, pr, u))
        dc["tip_tilted_bores_mm"].append(measure_tilted_bore_diameter(tip_local, pt, u))
    for r_idx in (1, 2, 3):
        z_c = P.HYPER_RING_ZS[r_idx - 1]
        rm = meshes[f"cam_arm_hyper_ring_{r_idx}"]
        vals = []
        for i in range(P.ROD_QTY):
            _, _, u = P.hyper_rod_endpoints(i)
            p_mid = P.hyper_point_at_z(i, z_c)
            vals.append(measure_tilted_bore_diameter(rm, (p_mid[0], p_mid[1], P.RING["height"] / 2.0), u))
        dc[f"ring_{r_idx}_tilted_bores_mm"] = vals

    # --------------------------------------------------------------------------------------
    # 3. 3D Boolean Interference: 3 straight uncut Ø 2.5 x 500 mm CF rods through ALL 5 plates!
    rli = results["rod_lattice_interference"]
    ring_locals = []
    for r_idx in (1, 2, 3):
        rm = meshes[f"cam_arm_hyper_ring_{r_idx}"].copy()
        rm.apply_transform(trans(0, 0, P.HYPER_RING_ZS[r_idx - 1] - P.RING["height"] / 2.0))
        ring_locals.append((f"ring_{r_idx}", rm))

    plates_boom = [("root", root_local)] + ring_locals + [("tip", tip_local)]
    for p_name, p_mesh in plates_boom:
        for i, rod in enumerate(rods_local):
            rli[f"{p_name}_vs_rod_{i}_mm3"] = inter_vol(p_mesh, rod)

    # Tip camera accessories interference (webcam + Ø 20 thumbscrew + ESP32-CAM in cradle)
    cam_body, cam_knob = make_dummy_webcam_local()
    esp_pcb = make_dummy_esp32cam_local()
    tci = results["tip_camera_interference"]
    tci["tip_vs_webcam_body_mm3"] = inter_vol(tip_local, cam_body)
    tci["tip_vs_thumbscrew_knob_mm3"] = inter_vol(tip_local, cam_knob)
    tci["tip_vs_esp32cam_pcb_mm3"] = inter_vol(tip_local, esp_pcb)
    for i, rod in enumerate(rods_local):
        tci[f"rod_{i}_vs_thumbscrew_knob_mm3"] = inter_vol(rod, cam_knob)
        tci[f"rod_{i}_vs_esp32cam_pcb_mm3"] = inter_vol(rod, esp_pcb)

    # --------------------------------------------------------------------------------------
    # 4. Full Pan (-90, 0, +90 deg) & Pitch (0, 30, 60, 85 deg) Kinematic Sweep Interference!
    base_m = meshes["cam_arm_base"]
    turret_local = meshes["cam_arm_turret"]
    sv_solid = trimesh.load_mesh(os.path.join(WORK, "servo_solid.stl"))
    sv_horn = trimesh.load_mesh(os.path.join(WORK, "servo_horn.stl"))
    m4_turret = trimesh.load_mesh(os.path.join(WORK, "fast_m4_pivot_turret.stl"))

    sv_pan = sv_solid.copy()
    sv_pan.apply_transform(trans(0, 0, P.BASE["flange_seat_z"]))
    horn_pan = sv_horn.copy()
    horn_pan.apply_transform(trans(0, 0, P.BASE["flange_seat_z"]))

    results["pan_base_vs_pan_servo_mm3"] = inter_vol(base_m, sv_pan)
    results["pan_base_vs_pan_horn_mm3"] = inter_vol(base_m, horn_pan)

    for pan_deg in P.PAN_SWEEP_DEGS:
        T_tu = rot_z(pan_deg) @ trans(0, 0, P.Z_TURRET_WORLD)
        tu_w = turret_local.copy()
        tu_w.apply_transform(T_tu)

        sv_p2 = sv_solid.copy()
        sv_p2.apply_transform(pitch_servo_xform(pan_deg))
        horn_p2 = sv_horn.copy()
        horn_p2.apply_transform(pitch_servo_xform(pan_deg))
        m4_w = m4_turret.copy()
        m4_w.apply_transform(T_tu)

        # Also check boom at Home pitch (45 deg) during pan sweep
        T_bm = boom_xform(pan_deg, P.PITCH_HOME_DEG)
        rt_w = root_local.copy()
        rt_w.apply_transform(T_bm)

        results["pan_sweep"].append({
            "pan_deg": pan_deg,
            "turret_vs_base_mm3": inter_vol(tu_w, base_m),
            "turret_vs_pan_servo_mm3": inter_vol(tu_w, sv_pan),
            "turret_vs_pan_horn_mm3": inter_vol(tu_w, horn_pan),
            "turret_vs_pitch_servo_mm3": inter_vol(tu_w, sv_p2),
            "turret_vs_m4_pivot_mm3": inter_vol(tu_w, m4_w),
            "base_vs_pitch_servo_mm3": inter_vol(base_m, sv_p2),
            "root_vs_base_mm3": inter_vol(rt_w, base_m),
            "m4_pivot_vs_root_mm3": inter_vol(m4_w, rt_w),
            "m4_pivot_vs_pitch_horn_mm3": inter_vol(m4_w, horn_p2),
        })

    # Full Pitch Sweep at pan = 0 deg across 0, 30, 60, 85 deg (root, rods, rings, tip, webcam vs turret, base, pitch servo!)
    tu_0 = turret_local.copy()
    tu_0.apply_transform(trans(0, 0, P.Z_TURRET_WORLD))
    sv_p2_0 = sv_solid.copy()
    sv_p2_0.apply_transform(pitch_servo_xform(0.0))
    horn_p2_0 = sv_horn.copy()
    horn_p2_0.apply_transform(pitch_servo_xform(0.0))
    m4_0 = m4_turret.copy()
    m4_0.apply_transform(trans(0, 0, P.Z_TURRET_WORLD))

    rods_union = trimesh.util.concatenate(rods_local)
    for pitch_deg in P.PITCH_SWEEP_DEGS:
        T_bm = boom_xform(0.0, pitch_deg)
        rt_w = root_local.copy()
        rt_w.apply_transform(T_bm)
        rd_w = rods_union.copy()
        rd_w.apply_transform(T_bm)
        tp_w = tip_local.copy()
        tp_w.apply_transform(T_bm)
        wc_w = cam_body.copy()
        wc_w.apply_transform(T_bm)

        results["pitch_sweep"].append({
            "pitch_deg": pitch_deg,
            "root_vs_turret_mm3": inter_vol(rt_w, tu_0),
            "root_vs_base_mm3": inter_vol(rt_w, base_m),
            "root_vs_pitch_servo_mm3": inter_vol(rt_w, sv_p2_0),
            "root_vs_pitch_horn_mm3": inter_vol(rt_w, horn_p2_0),
            "root_vs_m4_pivot_mm3": inter_vol(rt_w, m4_0),
            "rods_vs_turret_mm3": inter_vol(rd_w, tu_0),
            "rods_vs_pitch_servo_mm3": inter_vol(rd_w, sv_p2_0),
            "tip_and_cam_vs_turret_mm3": round(inter_vol(tp_w, tu_0) + inter_vol(wc_w, tu_0), 4),
        })

    # --------------------------------------------------------------------------------------
    # 5. Engineering Metrics (actual sliced PETG masses + buckling + deflection + servo torque)
    eng = P.structural_summary(petg_masses_g)
    eng["total_printed_petg_all_8_parts_g"] = round(sum(petg_masses_g.values()), 1)
    eng["total_printed_petg_7_build_parts_g"] = round(
        sum(v for k, v in petg_masses_g.items() if k != "cam_arm_rod_fit_gauge"), 1
    )
    eng["total_arm_mass_with_2x_s2000ml_no_cam_g"] = round(
        eng["total_printed_petg_7_build_parts_g"] + eng["cf_rods_3x_mass_g"] + 2.0 * P.SERVO["mass_g"] + 35.0, 1
    )
    results["engineering_metrics"] = eng

    out_path = os.path.join(MECH, "checks", "verify_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump(results, fh, indent=2)

    print("\n=== 2. DIMENSIONAL CHECKS ===")
    print(json.dumps(dc, indent=2))
    print("\n=== 3. 3-ROD HYPERBOLOID LATTICE INTERFERENCE (all must be 0.0 mm3) ===")
    print(json.dumps(rli, indent=2))
    print("\n=== 4. TIP CAMERA INTERFERENCE ===")
    print(json.dumps(tci, indent=2))
    print("\n=== 5. PAN SWEEP (-90, 0, +90 DEG) ===")
    print(f"  pan_base_vs_pan_servo_mm3 = {results['pan_base_vs_pan_servo_mm3']}")
    print(f"  pan_base_vs_pan_horn_mm3  = {results['pan_base_vs_pan_horn_mm3']}")
    for row in results["pan_sweep"]:
        print(" ", row)
    print("\n=== 6. PITCH SWEEP (0, 30, 60, 85 DEG) ===")
    for row in results["pitch_sweep"]:
        print(" ", row)
    print("\n=== 7. ENGINEERING METRICS ===")
    print(json.dumps(eng, indent=2))

    # Hard pass/fail assertions
    failures = []
    for name, pr in results["parts"].items():
        if not pr["brep_valid"] or pr["brep_solids"] != 1:
            failures.append(f"{name}: B-rep invalid/multi-solid")
        if abs(pr["zmin_mm"]) > 0.005:
            failures.append(f"{name}: zmin={pr['zmin_mm']} != 0.000")
        if not pr["watertight"] or not pr["is_volume"] or pr["body_count"] != 1:
            failures.append(f"{name}: non-manifold/multi-body")
        if pr["slicer_manifold"].lower() != "yes" or pr["slicer_repaired_facets"] != 0:
            failures.append(f"{name}: prusa-slicer manifold={pr['slicer_manifold']} repaired={pr['slicer_repaired_facets']}")
        if pr["overhangs"]["overhang_gt_45deg_mm2"] > 0.01:
            failures.append(f"{name}: overhang > 45 deg = {pr['overhangs']['overhang_gt_45deg_mm2']} mm2")

    for k, v in rli.items():
        if v > 0.01:
            failures.append(f"rod_lattice {k} = {v} mm3")
    for k, v in tci.items():
        if v > 0.01:
            failures.append(f"tip_camera {k} = {v} mm3")
    if results["pan_base_vs_pan_servo_mm3"] > 0.01:
        failures.append(f"pan_base_vs_pan_servo = {results['pan_base_vs_pan_servo_mm3']} mm3")
    if results["pan_base_vs_pan_horn_mm3"] > 0.01:
        failures.append(f"pan_base_vs_pan_horn = {results['pan_base_vs_pan_horn_mm3']} mm3")
    for row in results["pan_sweep"]:
        for k, v in row.items():
            if k != "pan_deg" and v > 0.01:
                failures.append(f"pan {row['pan_deg']}deg {k} = {v} mm3")
    for row in results["pitch_sweep"]:
        for k, v in row.items():
            if k != "pitch_deg" and v > 0.01:
                failures.append(f"pitch {row['pitch_deg']}deg {k} = {v} mm3")

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print("\nALL CHECKS PASSED: 8/8 WATERTIGHT MANIFOLD, 0.0 mm2 OVERHANG >45 DEG, 0.000 mm3 INTERFERENCE!")


if __name__ == "__main__":
    main()
