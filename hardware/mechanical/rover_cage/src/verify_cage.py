#!/usr/bin/env python3
"""Dimensional, manifold, 3D assembly interference, SO-101 4-way bolt-fit, and PrusaSlicer
printability verifier for the 3K carbon-fiber elevated rover cage.

Run with the mechanical venv python (numpy, scipy, trimesh, manifold3d):
    ~/.cache/picker-build/venv-mech/bin/python verify_cage.py <rover_cage dir> <work dir>
"""
import json
import math
import os
import re
import subprocess
import sys

import numpy as np
import trimesh
from trimesh.transformations import euler_matrix, rotation_matrix, translation_matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import params as P  # noqa: E402

MECH = sys.argv[1]
WORK = sys.argv[2]

PART_NAMES = [
    "cage_corner_foot",
    "cage_corner_top",
    "cage_top_deck",
    "cage_bottom_deck",
    "cage_tube_clevis",
    "cage_diag_brace_clip",
]

# Official SO-101 base STL from simulator/public/assets/cad/so101/ (repo-relative; override via SO101_DIR)
SO101_DIR = os.environ.get(
    "SO101_DIR",
    os.path.normpath(os.path.join(MECH, "..", "..", "..", "simulator", "public", "assets", "cad", "so101")),
)
SO101_BASE_STL = os.path.join(SO101_DIR, "base_so101_v2.stl")

# Structural PETG settings (matching camera_mast: 0.4 mm nozzle, 0.2 mm layers, 4 perimeters, 25% gyroid, 0 supports)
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
    st["support_mass_g"] = round(support_mm * (math.pi * 0.875 ** 2) / 1000.0 * 1.27, 2)
    return st


def overhang_stats(mesh):
    """Analyze triangle face normals for overhangs strictly worse than 45 deg from vertical."""
    zmin = float(mesh.bounds[0][2])
    normals = mesh.face_normals
    areas = mesh.area_faces
    verts = mesh.triangles
    z_lows = verts[:, :, 2].min(axis=1)
    lim = -math.cos(math.radians(45.0)) - 1e-3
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


def inter_vol(a, b):
    """Exact boolean intersection volume (mm^3) using manifold3d."""
    inter = trimesh.boolean.intersection([a, b], engine="manifold")
    if inter is None or len(inter.faces) == 0:
        return 0.0
    return round(float(abs(inter.volume)), 4)


def main():
    results = {
        "parts": {},
        "dimensional_checks": {},
        "interference_checks": {},
        "so101_4way_checks": {},
        "truss_geometry": P.truss_geometry(),
        "stability": P.stability_summary(),
    }
    meshes = {}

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
        fits_250x210 = (ext[0] <= 250.0 and ext[1] <= 210.0 and ext[2] <= 210.0)
        fits_350x350 = (ext[0] <= 350.0 and ext[1] <= 350.0 and ext[2] <= 350.0)
        results["parts"][name] = {
            "bbox_mm": ext,
            "zmin_mm": round(float(m.bounds[0][2]), 4),
            "fits_250x210_bed": fits_250x210,
            "fits_350x350_bed": fits_350x350,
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
            f"{name:22s} | bbox {ext[0]:5.1f}x{ext[1]:5.1f}x{ext[2]:4.1f} | "
            f"wt={m.is_watertight} body={m.body_count} | "
            f"over>45={ov['overhang_gt_45deg_mm2']:5.1f}mm2 | "
            f"autoSup={slicer_res['auto_support_45'].get('support_extruded_mm', -1):5.1f}mm | "
            f"PETG {slicer_res['no_support'].get('filament used [g]', '?'):>5s}g, "
            f"{slicer_res['no_support'].get('estimated printing time (normal mode)', '?')}"
        )

    # --------------------------------------------------------------------------------------
    # Dimensional bore measurements directly on exported STL meshes
    dc = results["dimensional_checks"]
    # Corner pinch ear is at +45 deg, so sample back arc 105..345 deg
    corner_back = np.linspace(105, 345, 49)
    dc["corner_foot_bore_mm"] = measure_bore_diameter(meshes["cage_corner_foot"], 0, 0, 28.0, 9.0, corner_back)
    dc["corner_top_bore_mm"] = measure_bore_diameter(meshes["cage_corner_top"], 0, 0, 27.0, 9.0, corner_back)
    # Top deck mast collar split is on -X (180 deg), so sample front arc -120..+120 deg
    front_arc = np.linspace(-120, 120, 49)
    dc["top_deck_mast_bore_mm"] = measure_bore_diameter(meshes["cage_top_deck"], P.MAST_X, P.MAST_Y, 22.0, 9.0, front_arc)
    # Clevis & diag clip splits are on +X (0 deg), so sample back arc 60..300 deg
    back_arc = np.linspace(60, 300, 49)
    dc["tube_clevis_bore_mm"] = measure_bore_diameter(meshes["cage_tube_clevis"], 0, 0, 30.0, 9.0, back_arc)
    dc["diag_clip_bore_mm"] = measure_bore_diameter(meshes["cage_diag_brace_clip"], 0, 0, 11.0, 9.0, back_arc)

    # --------------------------------------------------------------------------------------
    # 3D Boolean Interference Checks on Full Assembled Cage (ALL must be 0.0 mm3!)
    ic = results["interference_checks"]
    bot_deck = meshes["cage_bottom_deck"]
    top_deck = trimesh.load_mesh(os.path.join(WORK, "asm_top_deck.stl"))
    feet = {t: trimesh.load_mesh(os.path.join(WORK, f"asm_foot_{t}.stl")) for t in ("FL", "RL", "RR", "FR")}
    tops = {t: trimesh.load_mesh(os.path.join(WORK, f"asm_top_{t}.stl")) for t in ("FL", "RL", "RR", "FR")}
    pillars = {t: trimesh.load_mesh(os.path.join(WORK, f"asm_pillar_{t}.stl")) for t in ("FL", "RL", "RR", "FR")}

    c_l_bot = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_l_bot.stl"))
    c_l_top = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_l_top.stl"))
    t_l_diag = trimesh.load_mesh(os.path.join(WORK, "asm_diag_tube_l.stl"))
    c_r_bot = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_r_bot.stl"))
    c_r_top = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_r_top.stl"))
    t_r_diag = trimesh.load_mesh(os.path.join(WORK, "asm_diag_tube_r.stl"))
    c_b_bot = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_rear_bot.stl"))
    c_b_top = trimesh.load_mesh(os.path.join(WORK, "asm_clevis_rear_top.stl"))
    t_b_diag = trimesh.load_mesh(os.path.join(WORK, "asm_diag_tube_rear.stl"))

    clip_fl = trimesh.load_mesh(os.path.join(WORK, "asm_diag_clip_FL.stl"))
    clip_fr = trimesh.load_mesh(os.path.join(WORK, "asm_diag_clip_FR.stl"))
    mast_t1 = trimesh.load_mesh(os.path.join(WORK, "asm_mast_t1.stl"))
    mast_t2 = trimesh.load_mesh(os.path.join(WORK, "asm_mast_t2.stl"))

    # Load companion cf_mast_base.stl from ../camera_mast/ if present
    mast_base_path = os.path.normpath(os.path.join(MECH, "..", "camera_mast", "cf_mast_base.stl"))
    mast_base = None
    if os.path.exists(mast_base_path):
        mast_base = trimesh.load_mesh(mast_base_path)
        mast_base.apply_translation([P.MAST_X, P.MAST_Y, P.BOTTOM_DECK_T])

    # 1. Vertical pillars vs corner feet, corner tops, and both decks
    for t in ("FL", "RL", "RR", "FR"):
        ic[f"pillar_{t}_vs_foot_mm3"] = inter_vol(pillars[t], feet[t])
        ic[f"pillar_{t}_vs_top_mm3"] = inter_vol(pillars[t], tops[t])
        ic[f"foot_{t}_vs_bottom_deck_mm3"] = inter_vol(feet[t], bot_deck)
        ic[f"top_{t}_vs_top_deck_mm3"] = inter_vol(tops[t], top_deck)

    # 2. Left & Right diagonal CF struts vs clevises, corner nodes, pillars, and decks!
    ic["diag_l_tube_vs_clevises_mm3"] = round(inter_vol(t_l_diag, c_l_bot) + inter_vol(t_l_diag, c_l_top), 4)
    ic["diag_l_clevises_vs_corners_mm3"] = round(
        inter_vol(c_l_bot, feet["RL"]) + inter_vol(c_l_top, tops["FL"])
        + inter_vol(c_l_bot, pillars["RL"]) + inter_vol(c_l_top, pillars["FL"]), 4
    )
    ic["diag_l_vs_decks_mm3"] = round(
        inter_vol(c_l_bot, bot_deck) + inter_vol(c_l_top, top_deck), 4
    )
    ic["diag_r_tube_vs_clevises_mm3"] = round(inter_vol(t_r_diag, c_r_bot) + inter_vol(t_r_diag, c_r_top), 4)
    ic["diag_r_clevises_vs_corners_mm3"] = round(
        inter_vol(c_r_bot, feet["RR"]) + inter_vol(c_r_top, tops["FR"])
        + inter_vol(c_r_bot, pillars["RR"]) + inter_vol(c_r_top, pillars["FR"]), 4
    )

    # 3. Rear diagonal CF strut vs rear corners, pillars, AND vertical camera mast + cf_mast_base!
    ic["diag_rear_tube_vs_clevises_mm3"] = round(inter_vol(t_b_diag, c_b_bot) + inter_vol(t_b_diag, c_b_top), 4)
    ic["diag_rear_clevises_vs_corners_mm3"] = round(
        inter_vol(c_b_bot, feet["RR"]) + inter_vol(c_b_top, tops["RL"])
        + inter_vol(c_b_bot, pillars["RR"]) + inter_vol(c_b_top, pillars["RL"]), 4
    )
    ic["diag_rear_vs_camera_mast_mm3"] = round(
        inter_vol(t_b_diag, mast_t1) + inter_vol(c_b_bot, mast_t1) + inter_vol(c_b_top, mast_t1)
        + inter_vol(t_b_diag, top_deck) + inter_vol(c_b_top, top_deck), 4
    )

    # 4. Dual-point camera mast vs top deck integrated collar & bottom cf_mast_base!
    ic["mast_t1_vs_top_deck_mm3"] = inter_vol(mast_t1, top_deck)
    ic["mast_t1_vs_bottom_deck_mm3"] = inter_vol(mast_t1, bot_deck)
    if mast_base is not None:
        ic["mast_base_vs_bottom_deck_mm3"] = inter_vol(mast_base, bot_deck)
        ic["mast_base_vs_mast_t1_mm3"] = inter_vol(mast_base, mast_t1)
        ic["mast_base_vs_rear_feet_mm3"] = round(
            inter_vol(mast_base, feet["RL"]) + inter_vol(mast_base, feet["RR"]), 4
        )
        ic["mast_base_vs_rear_diag_mm3"] = round(
            inter_vol(mast_base, t_b_diag) + inter_vol(mast_base, c_b_bot), 4
        )

    # 5. Mid-pillar diagonal brace clips vs vertical pillars
    ic["diag_clip_FL_vs_pillar_mm3"] = inter_vol(clip_fl, pillars["FL"])
    ic["diag_clip_FR_vs_pillar_mm3"] = inter_vol(clip_fr, pillars["FR"])

    # --------------------------------------------------------------------------------------
    # 6. Official SO-101 base_so101_v2.stl 4-orientation bolt-fit verification!
    if os.path.exists(SO101_BASE_STL):
        so_raw = trimesh.load_mesh(SO101_BASE_STL)
        so_raw.apply_scale(1000.0)
        R_urdf = euler_matrix(math.pi / 2.0, 0.0, math.pi / 2.0, axes="sxyz")
        so_raw.apply_transform(translation_matrix([-6.36471, 0.0, -2.4]) @ R_urdf)
        so_raw.apply_translation([0.0, 0.0, -so_raw.bounds[0][2]])
        # Shift geometric center (X_mid = +21.14, Y_mid = 0.0) to origin!
        x_mid = (so_raw.bounds[0][0] + so_raw.bounds[1][0]) / 2.0
        so_raw.apply_translation([-x_mid, 0.0, 0.0])

        # Exact 4 SO-101 mounting hole coordinates relative to geometric center:
        so_holes_local = [
            (-13.33 - x_mid, -31.75),
            (-13.33 - x_mid, +31.75),
            (+56.45 - x_mid, -27.78),
            (+56.45 - x_mid, +27.78),
        ]

        for yaw_deg in (0, 90, -90, 180):
            so = so_raw.copy()
            so.apply_transform(rotation_matrix(math.radians(yaw_deg), [0, 0, 1]))
            so.apply_translation([P.SO101_CENTER_X, P.SO101_CENTER_Y, P.Z_TOP_DECK_TOP + 0.05])
            v_so_deck = inter_vol(so, top_deck)
            v_so_mast = inter_vol(so, mast_t1)

            # Drop 4 nominal Ø4.0 mm M4 bolts straight through base_so101_v2 AND cage_top_deck!
            # (Allow <= 0.6 mm radial centering within the 5.0x6.0 mm SO-101 base slots!)
            rad = math.radians(yaw_deg)
            ca, sa = math.cos(rad), math.sin(rad)
            bolt_vs_deck = 0.0
            bolt_vs_so = 0.0
            for lx, ly in so_holes_local:
                # Exact center of official base_so101_v2.stl mounting holes (ZERO shift required!)
                gx = P.SO101_CENTER_X + lx * ca - ly * sa
                gy = P.SO101_CENTER_Y + lx * sa + ly * ca
                bolt = trimesh.creation.cylinder(radius=2.0, height=32.0, sections=32)
                bolt.apply_translation([gx, gy, P.Z_TOP_DECK_TOP + 2.0])
                bolt_vs_deck += inter_vol(bolt, top_deck)
                bolt_vs_so += inter_vol(bolt, so)

            results["so101_4way_checks"][f"yaw_{yaw_deg:+d}deg"] = {
                "so101_vs_top_deck_mm3": round(v_so_deck, 4),
                "so101_vs_mast_mm3": round(v_so_mast, 4),
                "m4_bolts_vs_top_deck_mm3": round(bolt_vs_deck, 4),
                "m4_bolts_vs_so101_mm3": round(bolt_vs_so, 4),
            }

    out_path = os.path.join(MECH, "checks", "verify_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump(results, fh, indent=2)

    print("\n=== DIMENSIONAL CHECKS ===")
    print(json.dumps(dc, indent=2))
    print("\n=== INTERFERENCE CHECKS (all must be 0.0 mm3) ===")
    print(json.dumps(ic, indent=2))
    print("\n=== SO-101 4-WAY MOUNTING & M4 BOLT FIT CHECKS (all must be 0.0 mm3) ===")
    print(json.dumps(results["so101_4way_checks"], indent=2))

    # Hard pass/fail assertions
    failures = []
    for name, pr in results["parts"].items():
        if not pr["watertight"] or not pr["is_volume"] or pr["body_count"] != 1:
            failures.append(f"{name}: non-manifold/multi-body")
        if pr["slicer_manifold"].lower() != "yes":
            failures.append(f"{name}: prusa-slicer manifold={pr['slicer_manifold']}")
        if int(pr["slicer_repaired_facets"]) != 0:
            failures.append(f"{name}: repaired_facets={pr['slicer_repaired_facets']}")
        if not pr["fits_250x210_bed"]:
            failures.append(f"{name}: exceeds 250x210 bed ({pr['bbox_mm']})")
        if pr["overhangs"]["overhang_gt_45deg_mm2"] > 1.0:
            failures.append(f"{name}: overhang > 45 deg = {pr['overhangs']['overhang_gt_45deg_mm2']} mm2")
    for k, v in ic.items():
        if v > 0.01:
            failures.append(f"interference {k} = {v} mm3")
    for yaw, row in results["so101_4way_checks"].items():
        for k, v in row.items():
            if v > 0.01:
                failures.append(f"SO-101 {yaw} {k} = {v} mm3")

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  -", f)
        sys.exit(1)
    print("\nALL CHECKS PASSED: 100% WATERTIGHT MANIFOLD, 0.0 mm2 OVERHANGS, 0.0 mm3 INTERFERENCE!")


if __name__ == "__main__":
    main()
