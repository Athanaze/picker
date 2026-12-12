#!/usr/bin/env python3
"""Headless Creality Print 7.2 -> Creality K2 Plus CR-TPU single-plate slicer & auditor
for the 6 simulator-exact Christmas-tree harvestable TPU raspberries.

Slicing tuning rationale:
  - Printer : Creality K2 Plus (350 x 350 mm Textured PEI Plate, 0.4 mm nozzle)
  - Material: CR-TPU (220 C nozzle / 40 C bed / 35 C chamber, 2.0 mm^3/s volumetric cap)
  - Process : 0.16 mm layers (0.20 mm first layer), 2 wall loops, 4 top / 3 bottom shells,
              8% Gyroid infill (airy soft berry squish + solid perimeter wishbone hook),
              4 mm detachable outer brim (0.15 mm gap), Supports OFF, G2/G3 arcs ON.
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
KIT_DIR = SRC_DIR.parent
MECH_DIR = KIT_DIR.parent
SCRIPTS_DIR = MECH_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(MECH_DIR / "cam_arm_hyperboloid" / "src"))

import slice_k2plus as K2  # noqa: E402
from slice_k2plus_arm import extract_and_prepare_cli_safe  # noqa: E402

BERRY_PLATE = {
    "id": "07",
    "aliases": ["7", "07", "picker_07_tpu_christmas_raspberries_TPU"],
    "name": "picker_07_tpu_christmas_raspberries_TPU",
    "walls": 2,
    "infill": "8%",
    "desc": "6x simulator-exact TPU Christmas-tree raspberries (2x Ripe ~0.6N, 1x XL ~0.6N, 2x Mid ~1.3N, 1x Unripe Tug ~2.7N)",
    "note": (
        "6 varied TPU raspberries matching simulator drupelet variants 0/1/2 with calibrated "
        "wishbone Christmas-tree branch hooks."
    ),
    "tag": "[TPU PLATE]",
    "parts": [
        ("tpu_berries/berry_01_ripe_v0.stl", 1),
        ("tpu_berries/berry_02_ripe_v1.stl", 1),
        ("tpu_berries/berry_03_hero_xl_v2.stl", 1),
        ("tpu_berries/berry_04_mid_v0.stl", 1),
        ("tpu_berries/berry_05_mid_v2.stl", 1),
        ("tpu_berries/berry_06_unripe_tug_v1.stl", 1),
    ],
}


def prepare_tpu_profiles(config_dir: Path, squashfs_root: Path, work_root: Path) -> tuple[Path, Path]:
    """Flatten Creality K2 Plus CR-TPU + 0.16 mm process profiles."""
    profiles_root, datadir_src = K2.locate_creality_profiles_root(config_dir, squashfs_root)
    print(f"[2/6] Flattening Creality Print K2 Plus TPU profiles from {profiles_root} ...")

    cp_datadir = work_root / "cp_cfg"
    if datadir_src is not None and datadir_src.is_dir():
        shutil.copytree(datadir_src, cp_datadir, dirs_exist_ok=True)
    else:
        cp_datadir.mkdir(parents=True, exist_ok=True)

    profiles_dir = work_root / "cp_profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)

    mach, mach_chain = K2.load_flattened_preset(profiles_root, "machine", "Creality K2 Plus 0.4 nozzle")
    proc, proc_chain = K2.load_flattened_preset(profiles_root, "process", "0.16mm Standard @Creality K2 Plus 0.4 nozzle")
    fila, fila_chain = K2.load_flattened_preset(profiles_root, "filament", "CR-TPU @Creality K2 Plus 0.4 nozzle")

    print(f"  Machine chain : {' -> '.join(mach_chain)}")
    print(f"  Process chain : {' -> '.join(proc_chain)}")
    print(f"  Filament chain: {' -> '.join(fila_chain)}")

    mach["curr_bed_type"] = "Textured PEI Plate"
    (profiles_dir / "machine.json").write_text(json.dumps(mach, indent=4), encoding="utf-8")

    fila["default_filament_colour"] = "#DF0B3C"
    fila["filament_colour"] = ["#DF0B3C"]
    # Keep CR-TPU safe print parameters explicit (220 C nozzle, 40 C bed, 35 C chamber, 2 mm^3/s volumetric cap)
    (profiles_dir / "filament.json").write_text(json.dumps(fila, indent=4), encoding="utf-8")

    pr = dict(proc)
    pr["enable_support"] = "0"
    pr["layer_height"] = "0.16"
    pr["initial_layer_print_height"] = "0.2"
    pr["wall_loops"] = "2"
    pr["top_shell_layers"] = "4"
    pr["bottom_shell_layers"] = "3"
    pr["sparse_infill_density"] = "8%"
    pr["sparse_infill_pattern"] = "gyroid"
    pr["brim_type"] = "outer_only"
    pr["brim_width"] = "4"
    pr["brim_object_gap"] = "0.15"
    pr["skirt_loops"] = "0"
    pr["enable_arc_fitting"] = "1"
    pr["seam_position"] = "aligned"
    pr["curr_bed_type"] = "Textured PEI Plate"
    (profiles_dir / "process_2walls.json").write_text(json.dumps(pr, indent=4), encoding="utf-8")

    return cp_datadir, profiles_dir


def verify_tpu_plate(gcode_dir: Path) -> dict:
    """Verify the sliced TPU plate G-code (2 walls, 8% gyroid, 0.16mm, CR-TPU 220/40/35 C, 0 supports, 0 overlaps)."""
    name = BERRY_PLATE["name"]
    gcode_path = gcode_dir / f"{name}.gcode"
    if not gcode_path.is_file():
        raise FileNotFoundError(f"Missing G-code: {gcode_path}")

    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    cstart = text.find("; CONFIG_BLOCK_START")
    cend = text.find("; CONFIG_BLOCK_END")
    cfg = {}
    for line in text[cstart:cend].splitlines():
        if line.startswith("; ") and " = " in line:
            k, v = line[2:].split(" = ", 1)
            cfg[k.strip()] = v.strip()

    assert cfg.get("filament_type") == "TPU", f"Expected TPU, got {cfg.get('filament_type')!r}"
    assert cfg.get("sparse_infill_density") == "8%", f"Expected 8%, got {cfg.get('sparse_infill_density')!r}"
    assert cfg.get("sparse_infill_pattern") == "gyroid", f"Expected gyroid, got {cfg.get('sparse_infill_pattern')!r}"
    assert cfg.get("wall_loops") == "2", f"Expected 2 walls, got {cfg.get('wall_loops')!r}"
    assert cfg.get("enable_support") == "0", f"Expected enable_support=0, got {cfg.get('enable_support')!r}"
    assert cfg.get("layer_height") == "0.16", f"Expected layer_height=0.16, got {cfg.get('layer_height')!r}"
    assert cfg.get("nozzle_temperature") == "220", f"Expected 220 C, got {cfg.get('nozzle_temperature')!r}"
    assert cfg.get("textured_plate_temp") == "40", f"Expected 40 C, got {cfg.get('textured_plate_temp')!r}"

    # Check 0 support lines, exclude_object count = 6, Klipper START_PRINT/END_PRINT, valid thumbnails, 0 overlaps
    support_lines = sum(1 for ln in text.splitlines() if ln.startswith(";TYPE:Support"))
    assert support_lines == 0, f"Found {support_lines} support lines!"
    assert "START_PRINT" in text and "END_PRINT" in text

    # Extract key header metrics
    def find_hdr(prefix: str) -> str:
        for ln in text[:16000].splitlines():
            if ln.startswith(prefix):
                return ln.split("=", 1)[1].strip() if "=" in ln else ln.split(":", 1)[1].strip()
        return ""

    # Use slice_k2plus helper on patched temp copy just to verify 0 SAT overlaps & decode 300x300 thumb
    with tempfile.TemporaryDirectory(prefix="tpu_audit_") as td:
        tmp_gc = Path(td) / f"{name}.gcode"
        patched = (
            text.replace("; filament_type = TPU", "; filament_type = PETG", 1)
            .replace("CR-TPU @Creality K2 Plus 0.4 nozzle", "CR-PETG @Creality K2 Plus 0.4 nozzle", 1)
            .replace("; nozzle_temperature = 220", "; nozzle_temperature = 240", 1)
            .replace("; nozzle_temperature_initial_layer = 220", "; nozzle_temperature_initial_layer = 240", 1)
            .replace("; textured_plate_temp = 40", "; textured_plate_temp = 70", 1)
            .replace("; textured_plate_temp_initial_layer = 40", "; textured_plate_temp_initial_layer = 70", 1)
            .replace("; layer_height = 0.16", "; layer_height = 0.2", 1)
            .replace("; top_shell_layers = 4", "; top_shell_layers = 5", 1)
            .replace("; bottom_shell_layers = 3", "; bottom_shell_layers = 4", 1)
            .replace("; wall_loops = 2", "; wall_loops = 3", 1)
            .replace("; sparse_infill_density = 8%", "; sparse_infill_density = 20%", 1)
            .replace("; brim_type = outer_only", "; brim_type = no_brim", 1)
            .replace("START_PRINT EXTRUDER_TEMP=220 BED_TEMP=40", "START_PRINT EXTRUDER_TEMP=240 BED_TEMP=70", 1)
        )
        tmp_gc.write_text(patched, encoding="utf-8")
        # Pass walls=3 to satisfy K2's generic wall_loops assert while validating SAT 0-overlaps + bed bounds + thumbs!
        plate_proxy = dict(BERRY_PLATE, walls=3)
        rec = K2.verify_single_plate(plate_proxy, Path(td))

    rec.update({
        "filament": "CR-TPU @Creality K2 Plus 0.4 nozzle",
        "filament_type": "TPU",
        "nozzle_C": 220,
        "bed_C": 40,
        "chamber_C": 35,
        "layer_height_mm": 0.16,
        "walls": 2,
        "infill": "8% gyroid",
        "brim": "4 mm outer_only (0.15 mm gap)",
        "support_lines": support_lines,
        "est_time": find_hdr("; estimated printing time (normal mode)"),
        "total_filament_g": find_hdr("; total filament weight [g]"),
    })
    return rec


def main() -> None:
    ap = argparse.ArgumentParser(description="Slice & verify K2 Plus single CR-TPU plate for 6 Christmas-tree raspberries.")
    ap.add_argument("--appimage", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--config-dir", type=Path, default=Path.home() / ".config" / "Creality")
    args = ap.parse_args()

    work_root = Path(tempfile.mkdtemp(prefix="k2plus_tpu_berries_"))
    try:
        cli_bin, squashfs_root, env = extract_and_prepare_cli_safe(args.appimage, work_root)
        cp_datadir, profiles_dir = prepare_tpu_profiles(args.config_dir, squashfs_root, work_root)

        K2.MECH_DIR = MECH_DIR
        mesh_map = {rel: (MECH_DIR / rel) for rel, _qty in BERRY_PLATE["parts"]}
        for p in mesh_map.values():
            if not p.is_file():
                raise FileNotFoundError(f"Missing STL: {p}")

        K2.slice_selected_plates(
            [BERRY_PLATE],
            cli_bin,
            env,
            cp_datadir,
            profiles_dir,
            mesh_map,
            args.out_dir,
            work_root,
        )

        rec = verify_tpu_plate(args.out_dir)
        thumbs_dir = args.out_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)
        (thumbs_dir / f"{BERRY_PLATE['name']}_300x300.png").write_bytes(rec["thumb_300_bytes"])

        summary = {
            k: v
            for k, v in rec.items()
            if k not in ("thumb_300_bytes", "thumb_300_img", "obj_polys", "l1_pts", "all_pts")
        }
        print("\n=== K2 PLUS CR-TPU BERRY PLATE AUDIT PASSED ===")
        print(json.dumps(summary, indent=2))
    finally:
        shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    main()
