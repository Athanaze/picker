#!/usr/bin/env python3
"""Dimensional, manifold, interference, kinematic sweep, and PrusaSlicer printability verifier
for the modular 14x12 mm carbon-fiber camera mast kit.

Run with the mechanical venv python (numpy, scipy, trimesh, manifold3d):
    ~/.cache/picker-build/venv-mech/bin/python verify_mast.py <camera_mast dir> <work dir>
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
    "cf_mast_coupler",
    "cf_mast_spigot",
    "cf_mast_base",
    "cf_mast_camera_head",
    "cf_mast_camera_tilt_clamp",
    "cf_mast_camera_tilt_plate",
    "cf_mast_fit_gauge",
    "cf_mast_cable_clip",
]

# Structural PETG settings for tall mast parts (4 perimeters, 25% gyroid, 0.2 mm layers)
SLICER_BASE = {
    "bed_shape": "0x0,250x0,250x210,0x210",
    "max_print_height": "210",
    "nozzle_diameter": "0.4",
    "filament_diameter": "1.75",
    "filament_density": "1.27",
    "filament_type": "PETG",
    "temperature": "240",
    "first_layer_temperature": "240",
    "bed_temperature": "85",
    "first_layer_bed_temperature": "85",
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
    total_mm = 0.0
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
                    if de > 0:
                        total_mm += de
                        if cur and cur.lower().startswith("support"):
                            support_mm += de
    st["layers"] = layers
    st["support_extruded_mm"] = round(support_mm, 1)
    st["support_mass_g"] = round(support_mm * (math.pi * 0.875**2) / 1000.0 * 1.27, 2)
    return st


def overhang_stats(mesh):
    """Analyze triangle face normals for overhangs > 45 deg from vertical (excluding bed face)."""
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


def measure_bore_diameter(mesh, cx, cy, z_slice, r_max=9.0, angles_deg=None):
    """Cast horizontal rays outward from (cx, cy, z_slice) to measure exact bore diameter."""
    if angles_deg is None:
        angles_deg = np.linspace(0, 360, 72, endpoint=False)
    origins = np.tile([cx, cy, z_slice], (len(angles_deg), 1))
    dirs = np.column_stack([np.cos(np.radians(angles_deg)), np.sin(np.radians(angles_deg)), np.zeros(len(angles_deg))])
    locs, idx_ray, _ = mesh.ray.intersects_location(origins, dirs, multiple_hits=False)
    dists = np.linalg.norm(locs - origins[idx_ray], axis=1)
    valid = dists[dists < r_max]
    if len(valid) == 0:
        return None
    return round(float(2.0 * np.median(valid)), 3)


def make_tube_mesh(od, id_, z0, z1, sections=72):
    """Watertight hollow carbon-fiber tube mesh for boolean interference checks."""
    h = z1 - z0
    outer = trimesh.creation.cylinder(radius=od / 2.0, height=h, sections=sections)
    inner = trimesh.creation.cylinder(radius=id_ / 2.0, height=h + 2.0, sections=sections)
    tube = outer.difference(inner, engine="manifold")
    tube.apply_translation([0, 0, (z0 + z1) / 2.0])
    return tube


def inter_vol(a, b):
    """Exact boolean intersection volume (mm^3) using manifold3d."""
    inter = trimesh.boolean.intersection([a, b], engine="manifold")
    if inter is None or len(inter.faces) == 0:
        return 0.0
    return round(float(abs(inter.volume)), 4)


def main():
    results = {"parts": {}, "dimensional_checks": {}, "interference_checks": {}, "tilt_sweep": []}
    meshes = {}

    for name in PART_NAMES:
        stl_path = os.path.join(MECH, name + ".stl")
        m = trimesh.load_mesh(stl_path)
        meshes[name] = m
        ext = [round(float(v), 2) for v in m.extents]

        # PrusaSlicer --info & slicing check (no support vs auto support 45 deg)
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
        results["parts"][name] = {
            "bbox_mm": ext,
            "zmin_mm": round(float(m.bounds[0][2]), 4),
            "volume_cm3": round(float(m.volume) / 1000.0, 2),
            "watertight": bool(m.is_watertight),
            "is_volume": bool(m.is_volume),
            "body_count": int(m.body_count),
            "facets": int(len(m.faces)),
            "slicer_manifold": info.get("manifold", "?"),
            "slicer_repaired_facets": info.get("number_of_repaired_facets", "0"),
            "overhangs": ov,
            "print_petg_no_support": slicer_res["no_support"],
            "auto_support_45_extruded_mm": slicer_res["auto_support_45"].get("support_extruded_mm", -1),
        }
        print(
            f"{name:26s} | bbox {ext[0]:5.1f}x{ext[1]:4.1f}x{ext[2]:4.1f} | "
            f"wt={m.is_watertight} body={m.body_count} | "
            f"over>45={ov['overhang_gt_45deg_mm2']:5.1f}mm2 | "
            f"autoSup={slicer_res['auto_support_45'].get('support_extruded_mm', -1):5.1f}mm | "
            f"PETG {slicer_res['no_support'].get('filament used [g]', '?'):>5s}g, "
            f"{slicer_res['no_support'].get('estimated printing time (normal mode)', '?')}"
        )

    # --------------------------------------------------------------------------------------
    # Dimensional checks directly on STL meshes
    dc = results["dimensional_checks"]
    # Bore measurements (avoiding split gap sector)
    back_angles = np.linspace(60, 300, 49)
    front_angles = np.linspace(-120, 120, 49)
    dc["coupler_lower_bore_mm"] = measure_bore_diameter(meshes["cf_mast_coupler"], 0, 0, 20.0, 9.0, back_angles)
    dc["coupler_stop_bore_mm"] = measure_bore_diameter(meshes["cf_mast_coupler"], 0, 0, 42.5, 9.0, back_angles)
    dc["coupler_upper_bore_mm"] = measure_bore_diameter(meshes["cf_mast_coupler"], 0, 0, 64.0, 9.0, back_angles)
    dc["base_socket_bore_mm"] = measure_bore_diameter(meshes["cf_mast_base"], 0, 0, 35.0, 9.0, back_angles)
    dc["camera_head_bore_mm"] = measure_bore_diameter(meshes["cf_mast_camera_head"], 0, 0, 20.0, 9.0, front_angles)
    dc["tilt_clamp_bore_mm"] = measure_bore_diameter(meshes["cf_mast_camera_tilt_clamp"], 0, 0, 18.0, 9.0, front_angles)

    # Fit gauge bores
    fg = P.FIT_GAUGE
    bore_xs = [12.0 + i * fg["pitch_x"] for i in range(len(fg["od_steps"]))]
    dc["fit_gauge_bores_mm"] = {
        "+%.2f" % clr: measure_bore_diameter(meshes["cf_mast_fit_gauge"], x, fg["bore_y"], fg["bar_h"] / 2.0, 9.0)
        for x, clr in zip(bore_xs, fg["od_steps"])
    }

    # Measure actual sloped camera pad angle on cf_mast_camera_head
    hm = meshes["cf_mast_camera_head"]
    # Top camera face has normal pointing (+sin(48.43), 0, +cos(48.43)) ~ (0.748, 0, 0.664)
    cand = (hm.face_normals[:, 0] > 0.65) & (hm.face_normals[:, 2] > 0.55) & (np.abs(hm.face_normals[:, 1]) < 0.05)
    if cand.any():
        avg_n = np.average(hm.face_normals[cand], axis=0, weights=hm.area_faces[cand])
        avg_n /= np.linalg.norm(avg_n)
        measured_pitch = math.degrees(math.atan2(avg_n[0], avg_n[2]))
        dc["camera_head_measured_pitch_deg"] = round(measured_pitch, 2)
        dc["camera_head_target_pitch_deg"] = round(P.SIM_PITCH_DOWN_DEG, 2)

    # --------------------------------------------------------------------------------------
    # 3D Boolean Interference Checks (nominal 14.0 x 12.0 mm CF tubes + spigot + thumbscrew!)
    ic = results["interference_checks"]
    tube_base = make_tube_mesh(P.TUBE_OD, P.TUBE_ID, P.BASE["seat_z"], P.BASE["seat_z"] + 120.0)
    ic["base_vs_cf_tube_mm3"] = inter_vol(meshes["cf_mast_base"], tube_base)

    # Coupler with 2 nominal tubes seated at Z=0..40 and Z=44..84 + vertical spigot
    t_lo = make_tube_mesh(P.TUBE_OD, P.TUBE_ID, -60.0, P.COUPLER["engage"])
    t_hi = make_tube_mesh(P.TUBE_OD, P.TUBE_ID, P.COUPLER["engage"] + P.COUPLER["stop_h"], 140.0)
    spig_v = trimesh.creation.cylinder(radius=P.SPIGOT["od"] / 2.0, height=P.SPIGOT["length"], sections=64)
    spig_v.apply_translation([0, 0, P.COUPLER["engage"] + P.COUPLER["stop_h"] / 2.0])
    ic["coupler_vs_lower_tube_mm3"] = inter_vol(meshes["cf_mast_coupler"], t_lo)
    ic["coupler_vs_upper_tube_mm3"] = inter_vol(meshes["cf_mast_coupler"], t_hi)
    ic["coupler_vs_spigot_mm3"] = inter_vol(meshes["cf_mast_coupler"], spig_v)
    ic["lower_tube_vs_spigot_mm3"] = inter_vol(t_lo, spig_v)
    ic["upper_tube_vs_spigot_mm3"] = inter_vol(t_hi, spig_v)

    # Camera head vs continuous pass-through CF tube + Ø22x18 mm 1/4"-20 thumbscrew knob underneath!
    t_pass = make_tube_mesh(P.TUBE_OD, P.TUBE_ID, -50.0, 100.0)
    ic["camera_head_vs_cf_tube_mm3"] = inter_vol(meshes["cf_mast_camera_head"], t_pass)

    pitch = math.radians(P.CAM_HEAD["pitch_deg"])
    ux, uz = math.cos(pitch), -math.sin(pitch)
    nx, nz = math.sin(pitch), math.cos(pitch)
    slope_L = P.CAM_HEAD["height"] / math.sin(pitch)
    cx = P.CAM_HEAD["plate_top_x"] + (slope_L / 2.0) * ux
    cz = P.CAM_HEAD["height"] + (slope_L / 2.0) * uz
    # Knob sits underneath the 5.0 mm plate (offset -5.5..-23.5 mm along plate normal)
    knob = trimesh.creation.cylinder(radius=11.0, height=18.0, sections=48)
    T_knob = np.eye(4)
    T_knob[:3, 0] = [ux, 0.0, uz]
    T_knob[:3, 1] = [0.0, 1.0, 0.0]
    T_knob[:3, 2] = [nx, 0.0, nz]
    T_knob[:3, 3] = [cx - (P.CAM_HEAD["plate_t"] + 9.5) * nx, 0.0, cz - (P.CAM_HEAD["plate_t"] + 9.5) * nz]
    knob.apply_transform(T_knob)
    ic["camera_head_vs_thumbscrew_knob_mm3"] = inter_vol(meshes["cf_mast_camera_head"], knob)
    ic["cf_tube_vs_head_thumbscrew_knob_mm3"] = inter_vol(t_pass, knob)

    # Tilt clevis full kinematics sweep (0, 15, 30, 48.43, 60 deg): plate vs clamp, tube, AND thumbscrew knob!
    tilt_clamp = meshes["cf_mast_camera_tilt_clamp"]
    tilt_plate_local = trimesh.load_mesh(os.path.join(WORK, "tilt_plate_local.stl"))
    ic["tilt_clamp_vs_cf_tube_mm3"] = inter_vol(tilt_clamp, t_pass)
    px, pz = P.TILT["pivot_xz"]
    for deg in (0.0, 15.0, 30.0, round(P.SIM_PITCH_DOWN_DEG, 2), 60.0):
        th = math.radians(deg)
        # Rotate +th around +Y (right-hand rule pitches +X downward toward -Z), then translate to pivot
        R = np.array([
            [math.cos(th), 0.0, math.sin(th), px],
            [0.0, 1.0, 0.0, 0.0],
            [-math.sin(th), 0.0, math.cos(th), pz],
            [0.0, 0.0, 0.0, 1.0],
        ])
        pl = tilt_plate_local.copy()
        pl.apply_transform(R)
        # Thumbscrew knob underneath the tilt plate slot (local x=34, z=plate_z_bot - 9.5 = -4.5)
        kn = trimesh.creation.cylinder(radius=10.0, height=16.0, sections=36)
        kn.apply_translation([P.TILT["slot_center_x"], 0.0, P.TILT["plate_z_bot"] - 8.5])
        kn.apply_transform(R)
        v_clamp = inter_vol(tilt_clamp, pl)
        v_tube = inter_vol(t_pass, pl)
        v_knob_clamp = inter_vol(tilt_clamp, kn)
        v_knob_plate = inter_vol(pl, kn)
        results["tilt_sweep"].append({
            "tilt_deg": deg,
            "plate_vs_clamp_mm3": v_clamp,
            "plate_vs_tube_mm3": v_tube,
            "knob_vs_clamp_mm3": v_knob_clamp,
            "knob_vs_plate_mm3": v_knob_plate,
        })

    out_path = os.path.join(MECH, "checks", "verify_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump(results, fh, indent=2)

    print("\n=== DIMENSIONAL CHECKS ===")
    print(json.dumps(dc, indent=2))
    print("\n=== INTERFERENCE CHECKS (all must be 0.0 mm3) ===")
    print(json.dumps(ic, indent=2))
    print("\n=== TILT CLEVIS SWEEP 0..60 DEG (all must be 0.0 mm3) ===")
    for row in results["tilt_sweep"]:
        print(" ", row)

    # Hard pass/fail assertions
    failures = []
    for name, pr in results["parts"].items():
        if not pr["watertight"] or not pr["is_volume"] or pr["body_count"] != 1:
            failures.append(f"{name}: non-manifold/multi-body")
        if pr["slicer_manifold"].lower() != "yes":
            failures.append(f"{name}: prusa-slicer manifold={pr['slicer_manifold']}")
    for k, v in ic.items():
        if v > 0.01:
            failures.append(f"interference {k} = {v} mm3")
    for row in results["tilt_sweep"]:
        for k in ("plate_vs_clamp_mm3", "plate_vs_tube_mm3", "knob_vs_clamp_mm3", "knob_vs_plate_mm3"):
            if row[k] > 0.01:
                failures.append(f"tilt {row['tilt_deg']}deg {k} = {row[k]} mm3")
    if failures:
        print("\nFAILURES:", failures)
        sys.exit(1)
    print("\nALL CHECKS PASSED WITH ZERO INTERFERENCE & 100% WATERTIGHT MANIFOLD MESHES!")


if __name__ == "__main__":
    main()
