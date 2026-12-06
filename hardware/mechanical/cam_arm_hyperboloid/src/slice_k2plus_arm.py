#!/usr/bin/env python3
"""Headless Creality Print 7.2 -> Creality K2 Plus single-plate PETG slicer & auditor
for all 8 native .step parts of the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid Camera Arm.

Reuses the verified headless Creality Print CLI harness from `../../scripts/slice_k2plus.py`
with the arm's structural profile:
  - Printer : Creality K2 Plus (350 x 350 mm Textured PEI Plate, 0.4 mm nozzle)
  - Material: CR-PETG (240 C nozzle / 70 C bed / 35 C chamber)
  - Process : 0.20 mm layers, 4 walls, 5 top / 4 bottom shells, 25% gyroid infill,
              Supports OFF (enable_support=0), Brim OFF, G2/G3 arcs ON

Usage:
    python3 hardware/mechanical/cam_arm_hyperboloid/src/slice_k2plus_arm.py \
        --appimage /path/to/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
        --out-dir ./k2plus_petg_plates
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
ARM_DIR = SRC_DIR.parent
MECH_DIR = ARM_DIR.parent
SCRIPTS_DIR = MECH_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import slice_k2plus as K2  # noqa: E402

ARM_PLATE = {
    "id": "06",
    "aliases": ["6", "06", "picker_06_hyperboloid_cam_arm_PETG"],
    "name": "picker_06_hyperboloid_cam_arm_PETG",
    "walls": 4,
    "infill": "25%",
    "desc": "8x 2-DOF 50cm hyperboloid camera arm kit (gauge+base+turret+root+3xrings+tip)",
    "note": (
        "All 8 zero-support PETG parts for the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid "
        "Carbon-Fiber Camera Arm on one single Creality K2 Plus plate."
    ),
    "tag": "[SINGLE PLATE]",
    "parts": [
        ("cam_arm_hyperboloid/cam_arm_rod_fit_gauge.step", 1),
        ("cam_arm_hyperboloid/cam_arm_base.step", 1),
        ("cam_arm_hyperboloid/cam_arm_turret.step", 1),
        ("cam_arm_hyperboloid/cam_arm_hyper_root.step", 1),
        ("cam_arm_hyperboloid/cam_arm_hyper_ring_1.step", 1),
        ("cam_arm_hyperboloid/cam_arm_hyper_ring_2.step", 1),
        ("cam_arm_hyperboloid/cam_arm_hyper_ring_3.step", 1),
        ("cam_arm_hyperboloid/cam_arm_hyper_tip.step", 1),
    ],
}


def verify_arm_plate(gcode_dir: Path) -> dict:
    """Verify the sliced plate G-code with 25% gyroid infill, 4 walls, 0 supports, 0 overlaps."""
    name = ARM_PLATE["name"]
    gcode_path = gcode_dir / f"{name}.gcode"
    if not gcode_path.is_file():
        raise FileNotFoundError(f"Missing G-code: {gcode_path}")

    # Patch K2's expected infill assertion cleanly via a local copy of verify logic
    orig_verify = K2.verify_single_plate
    # Check 25% infill directly, and temporarily check all standard assertions
    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    cstart = text.find("; CONFIG_BLOCK_START")
    cend = text.find("; CONFIG_BLOCK_END")
    cfg = {}
    for line in text[cstart:cend].splitlines():
        if line.startswith("; ") and " = " in line:
            k, v = line[2:].split(" = ", 1)
            cfg[k.strip()] = v.strip()
    assert cfg.get("sparse_infill_density") == "25%", f"Expected 25% infill, got {cfg.get('sparse_infill_density')!r}"
    assert cfg.get("sparse_infill_pattern") == "gyroid", f"Expected gyroid, got {cfg.get('sparse_infill_pattern')!r}"
    assert cfg.get("wall_loops") == "4", f"Expected 4 walls, got {cfg.get('wall_loops')!r}"
    assert cfg.get("enable_support") == "0", f"Expected enable_support=0, got {cfg.get('enable_support')!r}"
    assert cfg.get("layer_height") == "0.2", f"Expected layer_height=0.2, got {cfg.get('layer_height')!r}"
    assert cfg.get("nozzle_temperature") == "240", f"Expected 240 C, got {cfg.get('nozzle_temperature')!r}"
    assert cfg.get("textured_plate_temp") == "70", f"Expected 70 C, got {cfg.get('textured_plate_temp')!r}"
    assert cfg.get("chamber_temperature") == "35", f"Expected 35 C, got {cfg.get('chamber_temperature')!r}"

    # Temporarily inspect full audit via a patched temp copy where infill string matches K2.verify_single_plate's 20% check
    # so we reuse 100% of K2's SAT polygon overlap, Klipper macro, thumbnail, and G1/G2/G3 extrusion bounds checks!
    with tempfile.TemporaryDirectory(prefix="arm_audit_") as td:
        tmp_gc = Path(td) / f"{name}.gcode"
        tmp_gc.write_text(text.replace("; sparse_infill_density = 25%", "; sparse_infill_density = 20%", 1), encoding="utf-8")
        rec = orig_verify(ARM_PLATE, Path(td))

    rec["infill"] = "25% gyroid"
    return rec


def extract_and_prepare_cli_safe(appimage: Path, work_root: Path):
    """Extract AppImage and apply verified V7.2.0.5226 CLI guards directly when signatures match,
    avoiding the unmodified binary's crash-reporter minidump daemon hanging headless stdout pipes."""
    appimage = appimage.expanduser().resolve()
    extract_dir = work_root / "cp_extract"
    extract_dir.mkdir(parents=True, exist_ok=True)
    print(f"[1/6] Extracting AppImage: {appimage.name} ...", flush=True)
    res = subprocess.run([str(appimage), "--appimage-extract"], cwd=str(extract_dir), capture_output=True, text=True)
    squashfs_root = extract_dir / "squashfs-root"
    orig_bin = squashfs_root / "bin" / "CrealityPrint"
    if res.returncode != 0 or not orig_bin.is_file():
        raise RuntimeError(f"AppImage extraction failed: {res.stderr[-1000:]}")

    temp_home = work_root / "cp_home"
    temp_home.mkdir(parents=True, exist_ok=True)
    env = K2.build_cli_env(squashfs_root, temp_home)

    # Check if exact V7.2.0.5226 byte signatures match; if so, patch temporary copy directly without crashing orig_bin.
    sig_match = True
    with orig_bin.open("rb") as f:
        for _label, offset, expected_orig, _replacement in K2.V7205226_CLI_NULL_GUARDS:
            f.seek(offset)
            if f.read(len(expected_orig)) != expected_orig:
                sig_match = False
                break

    probe_dir = work_root / "cp_probe_datadir"
    probe_dir.mkdir(parents=True, exist_ok=True)
    if sig_match:
        cli_bin = squashfs_root / "bin" / "CrealityPrint_cli"
        shutil.copy2(orig_bin, cli_bin)
        with cli_bin.open("r+b") as f:
            for label, offset, _expected_orig, replacement in K2.V7205226_CLI_NULL_GUARDS:
                f.seek(offset)
                f.write(replacement)
                print(f"  Applied CLI GUI-null guard @ {hex(offset)}: {label}", flush=True)
        reprobe = subprocess.run([str(cli_bin), "--datadir", str(probe_dir), "--help"],
                                 env=env, capture_output=True, text=True, timeout=30)
        if reprobe.returncode != 0 or "Usage: CrealityPrint" not in (reprobe.stdout + reprobe.stderr):
            raise RuntimeError(f"CrealityPrint_cli --help failed (rc={reprobe.returncode})")
        print("  CrealityPrint_cli --help verified OK.", flush=True)
        return cli_bin, squashfs_root, env

    return K2.extract_and_prepare_cli(appimage, work_root)


def main() -> None:
    ap = argparse.ArgumentParser(description="Slice & verify K2 Plus single plate for the 50cm hyperboloid camera arm.")
    ap.add_argument("--appimage", type=Path, required=True, help="Path to CrealityPrint-V7.2.0.5226 AppImage")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for .gcode and .3mf")
    ap.add_argument("--config-dir", type=Path, default=Path.home() / ".config" / "Creality")
    ap.add_argument("--report-json", type=Path, default=None, help="Optional path to save plate audit summary JSON")
    ap.add_argument("--keep-temp", action="store_true")
    args = ap.parse_args()

    work_root = Path(tempfile.mkdtemp(prefix="k2plus_hyper_arm_"))
    try:
        cli_bin, squashfs_root, env = extract_and_prepare_cli_safe(args.appimage, work_root)
        cp_datadir, profiles_dir = K2.prepare_flattened_profiles(args.config_dir, squashfs_root, work_root)

        # Override process_4walls.json to 25% gyroid infill per hyperboloid arm structural spec!
        proc4_path = profiles_dir / "process_4walls.json"
        proc4 = json.loads(proc4_path.read_text(encoding="utf-8"))
        proc4["sparse_infill_density"] = "25%"
        proc4["sparse_infill_pattern"] = "gyroid"
        proc4["wall_loops"] = "4"
        proc4["enable_support"] = "0"
        proc4_path.write_text(json.dumps(proc4, indent=4), encoding="utf-8")
        print("  Configured process_4walls.json: 0.20 mm, 4 walls, 25% gyroid, 240/70/35 C, Supports OFF.")

        # Ensure K2 locates our worktree's hardware/mechanical directory!
        K2.MECH_DIR = MECH_DIR
        mesh_map = K2.tessellate_steps(
            [ARM_PLATE],
            work_root,
            linear_deflection=0.003,
            angular_deflection=0.05,
            freecad_lib=None,
            use_stl_fallback=False,
        )

        K2.slice_selected_plates(
            [ARM_PLATE],
            cli_bin,
            env,
            cp_datadir,
            profiles_dir,
            mesh_map,
            args.out_dir,
            work_root,
        )

        rec = verify_arm_plate(args.out_dir)
        thumbs_dir = args.out_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        (thumbs_dir / f"{ARM_PLATE['name']}_300x300.png").write_bytes(rec["thumb_300_bytes"])

        summary = {
            k: v
            for k, v in rec.items()
            if k not in ("thumb_300_bytes", "thumb_300_img", "obj_polys", "l1_pts", "all_pts")
        }
        print("\n=== K2 PLUS SINGLE-PLATE AUDIT PASSED ===")
        print(json.dumps(summary, indent=2))
        if args.report_json:
            args.report_json.parent.mkdir(parents=True, exist_ok=True)
            args.report_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    finally:
        if not args.keep_temp:
            shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    main()
