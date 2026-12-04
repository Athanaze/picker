#!/usr/bin/env python3
r"""Reproducible headless Creality Print 7.2 -> Creality K2 Plus PETG pipeline.

Slices all 20 rigid PETG native AP214 `.step` mechanical parts from
`hardware/mechanical/` into 7 verified Creality K2 Plus (`350 x 350 x 350 mm`,
`0.4 mm` standard nozzle, `CR-PETG`, Textured PEI Plate `240/70/35 C`,
Supports OFF, `0.20 mm` layers, `20%` gyroid infill, `G2/G3` arcs ON)
`.gcode` + `.3mf` build plates, audits every generated `.gcode` file, decodes
embedded `96x96` + `300x300` PNG thumbnails, renders visual verification
contact sheets, and optionally copies + SHA-256 verifies + `sync`s the plates
to a USB drive without touching existing files.

Examples:
    # Full reproducible slice + verify + contact sheets:
    python3 hardware/mechanical/scripts/slice_k2plus.py \
        --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
        --out-dir ./k2plus_petg_plates

    # Slice a subset of plates and copy + SHA-256 verify to USB:
    python3 hardware/mechanical/scripts/slice_k2plus.py \
        --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
        --plates 01,02a,03 \
        --out-dir ./k2plus_petg_plates \
        --usb-dir /run/media/$USER/<USB_LABEL>

    # Audit an existing directory of generated .gcode plates (read-only):
    python3 hardware/mechanical/scripts/slice_k2plus.py \
        --verify-only ./k2plus_petg_plates
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import glob
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

# Locate `hardware/mechanical/` relative to this script (zero hardcoded paths).
SCRIPT_DIR = Path(__file__).resolve().parent
MECH_DIR = SCRIPT_DIR.parent

BED_MIN_MM = 0.0
BED_MAX_MM = 350.0
SAFE_MARGIN_MM = 5.0

MACHINE_PRESET = "Creality K2 Plus 0.4 nozzle"
PROCESS_PRESET = "0.20mm Standard @Creality K2 Plus 0.4 nozzle"
FILAMENT_PRESET = "CR-PETG @Creality K2 Plus 0.4 nozzle"

# Exact verified Creality Print V7.2.0.5226 (Linux x86_64) GUI-only wxGetApp()
# null-pointer dereference sites triggered when Slic3r::CLI::run() initializes
# PartPlateList without a running wxApp GUI singleton. Applied ONLY to an
# extracted temporary copy (`CrealityPrint_cli`), ONLY if unmodified `--help`
# crashes AND all 4 original instruction byte sequences match verbatim.
V7205226_CLI_NULL_GUARDS: list[tuple[str, int, bytes, bytes]] = [
    (
        "Slic3r::GUI::NotifyAIChatSceneChanged() -> ret",
        0x2A8A690,
        bytes.fromhex("41565350"),
        b"\xc3",
    ),
    (
        "Slic3r::GUI::PartPlate::set_shape() wxGetApp() icon check -> false",
        0x1FB236D,
        bytes.fromhex(
            "e82e55d7ff488b80e80900000fb6888120000001c94881c9802000004989de0fb61c08"
        ),
        bytes.fromhex("4989de31db") + b"\x90" * 30,
    ),
    (
        "Slic3r::GUI::PartPlate::generate_plate_name_texture() -> ret",
        0x1F9B830,
        bytes.fromhex("55415741"),
        b"\xc3",
    ),
    (
        "Slic3r::GUI::PartPlateList::set_shapes() wxGetApp() vendor check -> 0",
        0x1FBDE1D,
        bytes.fromhex("e87e9ad6ff488bb8e8090000e81232e500"),
        bytes.fromhex("31c0") + b"\x90" * 15,
    ),
]

# All 7 logical Creality K2 Plus PETG build plates covering 20/20 PETG .step parts.
PLATES: list[dict[str, Any]] = [
    {
        "id": "01",
        "aliases": ["1", "01", "picker_01_fit_gauge_and_6x_shims_PETG"],
        "name": "picker_01_fit_gauge_and_6x_shims_PETG",
        "walls": 3,
        "desc": "1x fit gauge + 6x shims",
        "note": (
            "Test your 14x12 mm 3K carbon-fiber tubes in the +05/+15/+25/+35 bores "
            "before launching the larger mast and rover cage plates!"
        ),
        "tag": "[PRINT FIRST!]",
        "parts": [
            ("camera_mast/cf_mast_fit_gauge.step", 1),
            ("fsr_fingertip_puck/fsr400b_backing_shim.step", 6),
        ],
    },
    {
        "id": "02a",
        "aliases": ["2a", "02a", "picker_02a_hand_saddle_ORIG17mm_and_cams_PETG"],
        "name": "picker_02a_hand_saddle_ORIG17mm_and_cams_PETG",
        "walls": 3,
        "desc": "1x ORIG 17.2mm saddle + 25/45 cams",
        "note": "Original Amazing Hand (17.2 mm wrist, SCS0009).",
        "tag": "[PICK 2a OR 2b!]",
        "parts": [
            ("hand_saddle/fsr_saddle_original.step", 1),
            ("hand_saddle/camera_bracket_32mm_25deg.step", 1),
            ("hand_saddle/camera_bracket_32mm_45deg.step", 1),
        ],
    },
    {
        "id": "02b",
        "aliases": ["2b", "02b", "picker_02b_hand_saddle_ENH22mm_and_cams_PETG"],
        "name": "picker_02b_hand_saddle_ENH22mm_and_cams_PETG",
        "walls": 3,
        "desc": "1x ENH 22.2mm saddle + 25/45 cams",
        "note": "Amazing Hand Enhanced (22.2 mm wrist, STS3032).",
        "tag": "[PICK 2a OR 2b!]",
        "parts": [
            ("hand_saddle/fsr_saddle_enhanced.step", 1),
            ("hand_saddle/camera_bracket_32mm_25deg.step", 1),
            ("hand_saddle/camera_bracket_32mm_45deg.step", 1),
        ],
    },
    {
        "id": "03",
        "aliases": ["3", "03", "picker_03_camera_mast_kit_PETG"],
        "name": "picker_03_camera_mast_kit_PETG",
        "walls": 4,
        "desc": "base+coupler+head+tilt(2)+4xclip+spigot",
        "note": (
            "Includes BOTH the fixed 48.4 deg camera head and the adjustable 0-60 deg "
            "tilt clamp+plate, plus internal spigot core (print 1 extra coupler if "
            "building a 3-tube tall mast)."
        ),
        "tag": "",
        "parts": [
            ("camera_mast/cf_mast_base.step", 1),
            ("camera_mast/cf_mast_coupler.step", 1),
            ("camera_mast/cf_mast_camera_head.step", 1),
            ("camera_mast/cf_mast_camera_tilt_clamp.step", 1),
            ("camera_mast/cf_mast_camera_tilt_plate.step", 1),
            ("camera_mast/cf_mast_cable_clip.step", 4),
            ("camera_mast/cf_mast_spigot.step", 1),
        ],
    },
    {
        "id": "04a",
        "aliases": ["4a", "04a", "picker_04a_rover_cage_top_and_clamps_PETG"],
        "name": "picker_04a_rover_cage_top_and_clamps_PETG",
        "walls": 4,
        "desc": "top deck+4xfoot+4xtop+6xclevis+4xclip",
        "note": "Config A 3-diagonal bracing (6x clevis; 4x needed for Config B).",
        "tag": "",
        "parts": [
            ("rover_cage/cage_top_deck.step", 1),
            ("rover_cage/cage_corner_foot.step", 4),
            ("rover_cage/cage_corner_top.step", 4),
            ("rover_cage/cage_tube_clevis.step", 6),
            ("rover_cage/cage_diag_brace_clip.step", 4),
        ],
    },
    {
        "id": "04b",
        "aliases": ["4b", "04b", "picker_04b_rover_cage_bottom_deck_PETG"],
        "name": "picker_04b_rover_cage_bottom_deck_PETG",
        "walls": 4,
        "desc": "1x cage_bottom_deck (224x160)",
        "note": "Universal lower deck with dual ESP32-CAM tabs.",
        "tag": "",
        "parts": [
            ("rover_cage/cage_bottom_deck.step", 1),
        ],
    },
    {
        "id": "05",
        "aliases": ["5", "05", "picker_05_optional_silicone_mold_PETG"],
        "name": "picker_05_optional_silicone_mold_PETG",
        "walls": 3,
        "desc": "1x silicone mold (2 solids: base+lid)",
        "note": (
            "2-cavity dome mold base + alignment lid side-by-side at Z=0.000 mm "
            "for cast Shore 00-30/10A silicone fingertip pucks."
        ),
        "tag": "[OPTIONAL]",
        "parts": [
            ("fsr_fingertip_puck/fsr400b_silicone_mold.step", 1),
        ],
    },
]

# Compact flat-shaded Z-buffered triangle rasterizer compiled on-the-fly if gcc
# is available (used when Creality Print CLI omits OpenGL thumbnail output).
RASTERIZER_C_SOURCE = r"""
#include <stdint.h>
#include <math.h>
#include <float.h>

static inline float min3(float a, float b, float c) {
    float m = a < b ? a : b;
    return m < c ? m : c;
}
static inline float max3(float a, float b, float c) {
    float m = a > b ? a : b;
    return m > c ? m : c;
}

void rasterize_triangles(
    int W, int H,
    const float *verts,
    const uint8_t *cols,
    int n_tris,
    uint8_t *rgba,
    float *zbuf
) {
    for (int t = 0; t < n_tris; t++) {
        const float *v = verts + t * 9;
        float x0 = v[0], y0 = v[1], z0 = v[2];
        float x1 = v[3], y1 = v[4], z1 = v[5];
        float x2 = v[6], y2 = v[7], z2 = v[8];

        float area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0);
        if (fabsf(area) < 1e-6f) continue;
        float inv_area = 1.0f / area;

        int minx = (int)floorf(min3(x0, x1, x2));
        int maxx = (int)ceilf(max3(x0, x1, x2));
        int miny = (int)floorf(min3(y0, y1, y2));
        int maxy = (int)ceilf(max3(y0, y1, y2));

        if (minx < 0) minx = 0;
        if (miny < 0) miny = 0;
        if (maxx >= W) maxx = W - 1;
        if (maxy >= H) maxy = H - 1;
        if (minx > maxx || miny > maxy) continue;

        uint8_t r = cols[t * 3 + 0];
        uint8_t g = cols[t * 3 + 1];
        uint8_t b = cols[t * 3 + 2];

        for (int py = miny; py <= maxy; py++) {
            float cy = (float)py + 0.5f;
            for (int px = minx; px <= maxx; px++) {
                float cx = (float)px + 0.5f;
                float w0 = ((x1 - cx) * (y2 - cy) - (y1 - cy) * (x2 - cx)) * inv_area;
                float w1 = ((x2 - cx) * (y0 - cy) - (y2 - cy) * (x0 - cx)) * inv_area;
                float w2 = 1.0f - w0 - w1;
                if (w0 >= -1e-4f && w1 >= -1e-4f && w2 >= -1e-4f) {
                    float z = w0 * z0 + w1 * z1 + w2 * z2;
                    int idx = py * W + px;
                    if (z > zbuf[idx]) {
                        zbuf[idx] = z;
                        rgba[idx * 4 + 0] = r;
                        rgba[idx * 4 + 1] = g;
                        rgba[idx * 4 + 2] = b;
                        rgba[idx * 4 + 3] = 255;
                    }
                }
            }
        }
    }
}
"""


def select_plates(spec: str) -> list[dict[str, Any]]:
    """Resolve `--plates` selector (`all` or comma-separated IDs/names)."""
    if spec.strip().lower() == "all":
        return list(PLATES)
    wanted = [tok.strip().lower() for tok in spec.split(",") if tok.strip()]
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for tok in wanted:
        matched = None
        for plate in PLATES:
            aliases = [a.lower() for a in plate["aliases"]]
            if tok in aliases or tok == f"{plate['name'].lower()}.gcode":
                matched = plate
                break
        if matched is None:
            valid = ", ".join(p["id"] for p in PLATES)
            raise ValueError(f"Unknown plate selector '{tok}'. Valid IDs: {valid} (or 'all')")
        if matched["id"] not in seen_ids:
            selected.append(matched)
            seen_ids.add(matched["id"])
    return selected


def parse_duration_seconds(text: str) -> int:
    """Parse Creality Print duration strings like '12h 59m 27s' or '26m 17s'."""
    total = 0
    for val, unit in re.findall(r"(\d+)\s*([dhms])", text.lower()):
        n = int(val)
        if unit == "d":
            total += n * 86400
        elif unit == "h":
            total += n * 3600
        elif unit == "m":
            total += n * 60
        elif unit == "s":
            total += n
    return total


def format_duration(seconds: int) -> str:
    """Format total seconds as 'Hh Mm Ss' or 'Mm Ss'."""
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file using streaming reads."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 1. AppImage Extraction & Headless CLI Binary Preparation
# ---------------------------------------------------------------------------


def build_cli_env(squashfs_root: Path, temp_home: Path) -> dict[str, str]:
    """Build deterministic headless execution environment for CrealityPrint CLI."""
    env = os.environ.copy()
    env["HOME"] = str(temp_home)
    env["LD_LIBRARY_PATH"] = f"{squashfs_root / 'bin'}:{squashfs_root / 'usr' / 'lib'}"
    env["LC_ALL"] = "C"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    # Force X11/Xvfb path rather than probing an ambient Wayland compositor socket.
    env.pop("WAYLAND_DISPLAY", None)
    return env


def wrap_xvfb(cmd: list[str]) -> list[str]:
    """Wrap command in xvfb-run when available for deterministic headless GL/X11."""
    xvfb = shutil.which("xvfb-run")
    if xvfb:
        return [xvfb, "-a", "-s", "-screen 0 1280x1024x24"] + cmd
    return cmd


def extract_and_prepare_cli(
    appimage: Path, work_root: Path
) -> tuple[Path, Path, dict[str, str]]:
    """Extract AppImage into a temp directory and prepare `CrealityPrint_cli`.

    Never modifies the user's original `.AppImage` file. First tests whether the
    unmodified extracted binary runs `--help` cleanly (forward-compatible with
    newer releases); if it crashes with the known Creality Print V7.2.0.5226
    GUI-singleton null-dereference bug, applies the 4 verified GUI-only guards
    to a temporary copy (`CrealityPrint_cli`).
    """
    appimage = appimage.expanduser().resolve()
    if not appimage.is_file():
        raise FileNotFoundError(f"AppImage not found: {appimage}")
    if not os.access(appimage, os.X_OK):
        raise PermissionError(f"AppImage is not executable (run `chmod +x`): {appimage}")

    extract_dir = work_root / "cp_extract"
    extract_dir.mkdir(parents=True, exist_ok=True)
    print(f"[1/6] Extracting AppImage: {appimage.name} ...")
    res = subprocess.run(
        [str(appimage), "--appimage-extract"],
        cwd=str(extract_dir),
        capture_output=True,
        text=True,
    )
    squashfs_root = extract_dir / "squashfs-root"
    orig_bin = squashfs_root / "bin" / "CrealityPrint"
    if res.returncode != 0 or not orig_bin.is_file():
        raise RuntimeError(
            f"AppImage extraction failed (rc={res.returncode}):\n"
            f"{res.stderr[-1000:]}"
        )

    temp_home = work_root / "cp_home"
    temp_home.mkdir(parents=True, exist_ok=True)
    env = build_cli_env(squashfs_root, temp_home)

    # Probe unmodified binary first (in case a newer Creality Print fixes CLI mode).
    probe_dir = work_root / "cp_probe_datadir"
    probe_dir.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [str(orig_bin), "--datadir", str(probe_dir), "--help"],
        env=env,
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0 and "Usage: CrealityPrint" in (probe.stdout + probe.stderr):
        print("  Unmodified CrealityPrint CLI --help succeeded natively.")
        return orig_bin, squashfs_root, env

    # Otherwise prepare temporary CLI-guarded copy `CrealityPrint_cli` for V7.2.0.5226.
    cli_bin = squashfs_root / "bin" / "CrealityPrint_cli"
    shutil.copy2(orig_bin, cli_bin)
    with cli_bin.open("r+b") as f:
        for label, offset, expected_orig, replacement in V7205226_CLI_NULL_GUARDS:
            f.seek(offset)
            actual = f.read(len(expected_orig))
            if actual != expected_orig:
                raise RuntimeError(
                    f"CrealityPrint binary crashed on --help (rc={probe.returncode}) "
                    f"and signature mismatch at {hex(offset)} ({label}): "
                    f"expected {expected_orig.hex()}, got {actual.hex()}. "
                    "This headless CLI guard targets CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage."
                )
        for label, offset, _expected_orig, replacement in V7205226_CLI_NULL_GUARDS:
            f.seek(offset)
            f.write(replacement)
            print(f"  Applied CLI GUI-null guard @ {hex(offset)}: {label}")

    reprobe = subprocess.run(
        [str(cli_bin), "--datadir", str(probe_dir), "--help"],
        env=env,
        capture_output=True,
        text=True,
    )
    if reprobe.returncode != 0 or "Usage: CrealityPrint" not in (
        reprobe.stdout + reprobe.stderr
    ):
        raise RuntimeError(
            f"CrealityPrint_cli --help still failed (rc={reprobe.returncode}):\n"
            f"{(reprobe.stdout + reprobe.stderr)[-1000:]}"
        )
    print("  CrealityPrint_cli --help verified OK.")
    return cli_bin, squashfs_root, env


# ---------------------------------------------------------------------------
# 2. Creality Print JSON Preset Inheritance Resolution
# ---------------------------------------------------------------------------


def locate_creality_profiles_root(
    config_dir: Path, squashfs_root: Path
) -> tuple[Path, Path | None]:
    """Locate `system/Creality` (or bundled `resources/profiles/Creality`).

    Returns `(profiles_root, config_parent_for_datadir)`.
    """
    cfg = config_dir.expanduser().resolve()
    candidates = [
        (cfg / "system" / "Creality", cfg.parent.parent if cfg.name == "7.0" else cfg),
        (cfg / "Creality Print" / "7.0" / "system" / "Creality", cfg),
        (squashfs_root / "resources" / "profiles" / "Creality", None),
    ]
    for prof_root, datadir_src in candidates:
        if (prof_root / "machine").is_dir() and (prof_root / "process").is_dir():
            return prof_root, datadir_src
    raise FileNotFoundError(
        "Could not locate Creality Print K2 Plus preset JSONs under "
        f"{config_dir} or extracted AppImage resources/profiles/Creality."
    )


def load_flattened_preset(profiles_root: Path, kind: str, name: str) -> tuple[dict[str, Any], list[str]]:
    """Resolve Creality Print's JSON `inherits` parent chain root -> leaf."""
    folder = profiles_root / kind
    by_name: dict[str, dict[str, Any]] = {}
    for p in glob.glob(str(folder / "**" / "*.json"), recursive=True):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "name" in data:
                by_name[data["name"]] = data
        except Exception:
            continue

    if name not in by_name:
        raise KeyError(f"Preset '{name}' not found under {folder}")

    chain: list[dict[str, Any]] = []
    cur: str | None = name
    seen: set[str] = set()
    while cur and cur not in seen and cur in by_name:
        seen.add(cur)
        entry = by_name[cur]
        chain.append(entry)
        cur = entry.get("inherits") or None

    merged: dict[str, Any] = {}
    for entry in reversed(chain):
        merged.update(entry)
    merged["name"] = name
    return merged, [c.get("name", "") for c in reversed(chain)]


def prepare_flattened_profiles(
    config_dir: Path, squashfs_root: Path, work_root: Path
) -> tuple[Path, Path]:
    """Create isolated temp `--datadir` and flattened K2 Plus PETG profile JSONs."""
    profiles_root, datadir_src = locate_creality_profiles_root(config_dir, squashfs_root)
    print(f"[2/6] Flattening Creality Print preset inheritance chains from {profiles_root} ...")

    # Build an isolated copy of Creality config so CLI never mutates ~/.config/Creality.
    cp_datadir = work_root / "cp_cfg"
    if datadir_src is not None and datadir_src.is_dir():
        shutil.copytree(datadir_src, cp_datadir, dirs_exist_ok=True)
    else:
        cp_datadir.mkdir(parents=True, exist_ok=True)

    profiles_dir = work_root / "cp_profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)

    mach, mach_chain = load_flattened_preset(profiles_root, "machine", MACHINE_PRESET)
    proc, proc_chain = load_flattened_preset(profiles_root, "process", PROCESS_PRESET)
    fila, fila_chain = load_flattened_preset(profiles_root, "filament", FILAMENT_PRESET)

    print(f"  Machine chain : {' -> '.join(mach_chain)}")
    print(f"  Process chain : {' -> '.join(proc_chain)}")
    print(f"  Filament chain: {' -> '.join(fila_chain)}")

    mach["curr_bed_type"] = "Textured PEI Plate"
    with (profiles_dir / "machine.json").open("w", encoding="utf-8") as f:
        json.dump(mach, f, indent=4)

    fila["default_filament_colour"] = "#56DF3D"
    fila["filament_colour"] = ["#56DF3D"]
    with (profiles_dir / "filament.json").open("w", encoding="utf-8") as f:
        json.dump(fila, f, indent=4)

    for walls in (3, 4):
        pr = dict(proc)
        pr["enable_support"] = "0"
        pr["layer_height"] = "0.2"
        pr["initial_layer_print_height"] = "0.2"
        pr["wall_loops"] = str(walls)
        pr["top_shell_layers"] = "5"
        pr["bottom_shell_layers"] = "4"
        pr["sparse_infill_density"] = "20%"
        pr["sparse_infill_pattern"] = "gyroid"
        pr["brim_type"] = "no_brim"
        pr["skirt_loops"] = "0"
        pr["enable_arc_fitting"] = "1"
        pr["curr_bed_type"] = "Textured PEI Plate"
        with (profiles_dir / f"process_{walls}walls.json").open("w", encoding="utf-8") as f:
            json.dump(pr, f, indent=4)

    return cp_datadir, profiles_dir


# ---------------------------------------------------------------------------
# 3. High-Resolution OCCT B-Rep STEP -> Mesh Tessellation (0.003 mm)
# ---------------------------------------------------------------------------


def import_freecad_modules(freecad_lib: str | None) -> tuple[Any, Any] | None:
    """Try importing FreeCAD `Part` and `MeshPart` in-process."""
    candidate_paths = []
    if freecad_lib:
        candidate_paths.append(freecad_lib)
    candidate_paths.extend(
        [
            "/usr/lib/freecad/lib",
            "/usr/lib/freecad-python3/lib",
            "/usr/lib64/freecad/lib",
        ]
    )
    for p in candidate_paths:
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)
    try:
        import FreeCAD  # noqa: F401
        import MeshPart
        import Part

        return Part, MeshPart
    except Exception:
        return None


def tessellate_steps(
    selected_plates: list[dict[str, Any]],
    work_root: Path,
    linear_deflection: float,
    angular_deflection: float,
    freecad_lib: str | None,
    use_stl_fallback: bool,
) -> dict[str, Path]:
    """Tessellate all unique native `.step` files at `0.003 mm` OCCT accuracy.

    Preserves exact multi-solid placement at `ZMin = 0.000 mm` (critical for
    `fsr400b_silicone_mold.step`, whose 2 solids stay side-by-side at Z=0).
    """
    unique_rels: list[str] = []
    seen: set[str] = set()
    for plate in selected_plates:
        for rel, _qty in plate["parts"]:
            if rel not in seen:
                seen.add(rel)
                unique_rels.append(rel)

    mesh_dir = work_root / "occt_meshes"
    mesh_dir.mkdir(parents=True, exist_ok=True)
    mesh_map: dict[str, Path] = {}

    if use_stl_fallback:
        print(f"[3/6] Using audited companion .stl fallback for {len(unique_rels)} parts ...")
        for rel in unique_rels:
            stl_src = MECH_DIR / Path(rel).with_suffix(".stl")
            if not stl_src.is_file():
                raise FileNotFoundError(f"Missing companion STL fallback: {stl_src}")
            mesh_map[rel] = stl_src
        return mesh_map

    print(
        f"[3/6] Tessellating {len(unique_rels)} native .step B-Rep files via OCCT "
        f"(linear={linear_deflection} mm, angular={angular_deflection} rad) ..."
    )
    fc_mods = import_freecad_modules(freecad_lib)
    if fc_mods is not None:
        Part, MeshPart = fc_mods
        for rel in unique_rels:
            step_path = MECH_DIR / rel
            if not step_path.is_file():
                raise FileNotFoundError(f"Missing native STEP file: {step_path}")
            shape = Part.read(str(step_path))
            mesh = MeshPart.meshFromShape(
                Shape=shape,
                LinearDeflection=linear_deflection,
                AngularDeflection=angular_deflection,
                Relative=False,
            )
            bb = mesh.BoundBox
            if abs(bb.ZMin) > 0.05:
                raise ValueError(
                    f"{rel}: expected ZMin=0.000 mm after tessellation, got {bb.ZMin:.4f} mm"
                )
            out_stl = mesh_dir / f"{step_path.stem}.stl"
            mesh.write(str(out_stl))
            mesh_map[rel] = out_stl
            print(
                f"  {step_path.name:36s} | solids={len(shape.Solids)} | "
                f"tris={mesh.CountFacets:6d} | solid={mesh.isSolid()} | "
                f"Z=[{bb.ZMin:.4f},{bb.ZMax:.2f}]"
            )
        return mesh_map

    # Fallback to `freecadcmd` subprocess if Python bindings aren't on this interpreter.
    freecadcmd = shutil.which("freecadcmd") or shutil.which("FreeCADCmd")
    if freecadcmd is None:
        raise RuntimeError(
            "FreeCAD Python bindings (Part/MeshPart) and `freecadcmd` were not found. "
            "Install FreeCAD, pass `--freecad-lib /path/to/freecad/lib`, or pass "
            "`--use-stl-fallback` to slice the repo's companion `.stl` files."
        )

    jobs = []
    for rel in unique_rels:
        step_path = MECH_DIR / rel
        if not step_path.is_file():
            raise FileNotFoundError(f"Missing native STEP file: {step_path}")
        out_stl = mesh_dir / f"{step_path.stem}.stl"
        jobs.append((rel, str(step_path), str(out_stl)))
        mesh_map[rel] = out_stl

    helper = work_root / "occt_tessellate.py"
    helper.write_text(
        "import json, sys, Part, MeshPart\n"
        f"jobs = {json.dumps(jobs)}\n"
        f"lin_def = {linear_deflection!r}\n"
        f"ang_def = {angular_deflection!r}\n"
        "for rel, src, dst in jobs:\n"
        "    s = Part.read(src)\n"
        "    m = MeshPart.meshFromShape(Shape=s, LinearDeflection=lin_def, AngularDeflection=ang_def, Relative=False)\n"
        "    bb = m.BoundBox\n"
        "    assert abs(bb.ZMin) <= 0.05, f'{rel}: ZMin={bb.ZMin}'\n"
        "    m.write(dst)\n"
        "    print(f'  {rel:48s} | solids={len(s.Solids)} | tris={m.CountFacets:6d} | Z=[{bb.ZMin:.4f},{bb.ZMax:.2f}]')\n",
        encoding="utf-8",
    )
    fc_env = os.environ.copy()
    fc_env["HOME"] = str(work_root / "fc_home")
    Path(fc_env["HOME"]).mkdir(parents=True, exist_ok=True)
    res = subprocess.run([freecadcmd, str(helper)], env=fc_env, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"freecadcmd tessellation failed:\n{res.stdout}\n{res.stderr}")
    for line in res.stdout.splitlines():
        if line.startswith("  "):
            print(line)
    return mesh_map


# ---------------------------------------------------------------------------
# 4. Headless Creality Print 7.2 Slicing + 3MF Thumbnail Embedding
# ---------------------------------------------------------------------------


def slice_selected_plates(
    selected_plates: list[dict[str, Any]],
    cli_bin: Path,
    env: dict[str, str],
    cp_datadir: Path,
    profiles_dir: Path,
    mesh_map: dict[str, Path],
    out_dir: Path,
    work_root: Path,
) -> None:
    """Slice each selected plate via CrealityPrint CLI and save `.gcode` + `.3mf`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[4/6] Slicing {len(selected_plates)} plate(s) with Creality Print CLI ...")

    for idx, plate in enumerate(selected_plates, 1):
        name = plate["name"]
        walls = plate["walls"]
        plate_work = work_root / "slice_work" / name
        if plate_work.exists():
            shutil.rmtree(plate_work)
        plate_work.mkdir(parents=True, exist_ok=True)

        meshes = [str(mesh_map[rel]) for rel, _qty in plate["parts"]]
        clones = ",".join(str(qty) for _rel, qty in plate["parts"])
        total_pcs = sum(qty for _rel, qty in plate["parts"])

        cmd = wrap_xvfb(
            [
                str(cli_bin),
                "--datadir",
                str(cp_datadir),
                "--load-settings",
                f"{profiles_dir / 'machine.json'};{profiles_dir / f'process_{walls}walls.json'}",
                "--load-filaments",
                str(profiles_dir / "filament.json"),
                "--clone-objects",
                clones,
                "--arrange",
                "1",
                "--orient",
                "0",
                "--slice",
                "0",
                "--export-3mf",
                f"{name}.3mf",
                "--outputdir",
                str(plate_work),
                *meshes,
            ]
        )

        print(
            f"  [{idx}/{len(selected_plates)}] {name} (walls={walls}, pcs={total_pcs}) ...",
            flush=True,
        )
        res = subprocess.run(cmd, env=env, capture_output=True, text=True)
        res_json = plate_work / "result.json"
        if res.returncode != 0 or not res_json.is_file():
            raise RuntimeError(
                f"Slicing failed on {name} (rc={res.returncode}):\n"
                f"STDOUT:\n{res.stdout[-1500:]}\nSTDERR:\n{res.stderr[-1500:]}"
            )

        rj = json.loads(res_json.read_text(encoding="utf-8"))
        sliced_plates = rj.get("sliced_plates", [])
        if len(sliced_plates) != 1:
            raise RuntimeError(
                f"Plate {name} produced {len(sliced_plates)} plates instead of 1 "
                f"(result.json: {rj})"
            )

        src_gcode = plate_work / "plate_1.gcode"
        src_3mf = plate_work / f"{name}.3mf"
        dst_gcode = out_dir / f"{name}.gcode"
        dst_3mf = out_dir / f"{name}.3mf"
        shutil.copy2(src_gcode, dst_gcode)
        shutil.copy2(src_3mf, dst_3mf)

        ensure_embedded_thumbnails(dst_gcode, dst_3mf, work_root)


def _compile_rasterizer(work_root: Path) -> Any | None:
    """Compile small C Z-buffer rasterizer for fast supersampled 3MF thumbnails."""
    gcc = shutil.which("gcc")
    if not gcc:
        return None
    so_path = work_root / "librast.so"
    if not so_path.is_file():
        c_path = work_root / "rasterizer.c"
        c_path.write_text(RASTERIZER_C_SOURCE, encoding="utf-8")
        res = subprocess.run(
            [gcc, "-O3", "-shared", "-fPIC", str(c_path), "-o", str(so_path), "-lm"],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            return None
    lib = ctypes.CDLL(str(so_path))
    lib.rasterize_triangles.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_float),
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.POINTER(ctypes.c_float),
    ]
    lib.rasterize_triangles.restype = None
    return lib


def _load_3mf_triangles(path_3mf: Path) -> Any:
    """Extract world-space triangles (N, 3, 3) from a Creality Print `.3mf` archive."""
    import numpy as np

    ns_core = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    ns_prod = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"

    def parse_transform(tstr: str | None) -> Any:
        if not tstr:
            return np.eye(4, dtype=np.float64)
        vals = [float(x) for x in tstr.strip().split()]
        M = np.eye(4, dtype=np.float64)
        M[0, :3] = vals[0:3]
        M[1, :3] = vals[3:6]
        M[2, :3] = vals[6:9]
        M[3, :3] = vals[9:12]
        return M

    mesh_cache: dict[str, dict[str, tuple[Any, Any]]] = {}
    with zipfile.ZipFile(path_3mf, "r") as z:
        def load_submodel(subpath: str) -> dict[str, tuple[Any, Any]]:
            key = subpath.lstrip("/")
            if key in mesh_cache:
                return mesh_cache[key]
            root = ET.fromstring(z.read(key))
            objs: dict[str, tuple[Any, Any]] = {}
            for obj in root.findall(f".//{ns_core}object"):
                oid = obj.attrib["id"]
                mesh = obj.find(f"{ns_core}mesh")
                if mesh is None:
                    continue
                v_el = mesh.find(f"{ns_core}vertices")
                t_el = mesh.find(f"{ns_core}triangles")
                verts = np.array(
                    [
                        [float(v.attrib["x"]), float(v.attrib["y"]), float(v.attrib["z"])]
                        for v in v_el.findall(f"{ns_core}vertex")
                    ],
                    dtype=np.float64,
                )
                tris = np.array(
                    [
                        [int(t.attrib["v1"]), int(t.attrib["v2"]), int(t.attrib["v3"])]
                        for t in t_el.findall(f"{ns_core}triangle")
                    ],
                    dtype=np.int32,
                )
                objs[oid] = (verts, tris)
            mesh_cache[key] = objs
            return objs

        main_root = ET.fromstring(z.read("3D/3dmodel.model"))
        obj_defs: dict[str, list[tuple[str, str, Any]]] = {}
        for obj in main_root.findall(f".//{ns_core}resources/{ns_core}object"):
            oid = obj.attrib["id"]
            comps: list[tuple[str, str, Any]] = []
            c_parent = obj.find(f"{ns_core}components")
            if c_parent is not None:
                for c in c_parent.findall(f"{ns_core}component"):
                    cpath = c.attrib.get(f"{ns_prod}path", "3D/3dmodel.model")
                    coid = c.attrib["objectid"]
                    cmat = parse_transform(c.attrib.get("transform"))
                    comps.append((cpath, coid, cmat))
            obj_defs[oid] = comps

        all_tris = []
        for item in main_root.findall(f".//{ns_core}build/{ns_core}item"):
            oid = item.attrib["objectid"]
            imat = parse_transform(item.attrib.get("transform"))
            for cpath, coid, cmat in obj_defs.get(oid, []):
                verts, tris = load_submodel(cpath)[coid]
                M = cmat @ imat
                ones = np.ones((verts.shape[0], 1), dtype=np.float64)
                wverts = (np.hstack([verts, ones]) @ M)[:, :3]
                all_tris.append(wverts[tris])
    return np.concatenate(all_tris, axis=0)


def _render_isometric_thumbnails(tris: Any, work_root: Path) -> tuple[bytes, bytes]:
    """Render 96x96 and 300x300 transparent RGBA isometric thumbnails (#56DF3D)."""
    import numpy as np
    from PIL import Image, ImageDraw

    v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
    normals = np.cross(v1 - v0, v2 - v0)
    nlen = np.linalg.norm(normals, axis=1, keepdims=True)
    valid = nlen[:, 0] > 1e-12
    tris = tris[valid]
    normals = normals[valid] / nlen[valid]

    azim = math.radians(-130.0)
    elev = math.radians(34.0)
    cam_dir = np.array(
        [math.cos(elev) * math.cos(azim), math.cos(elev) * math.sin(azim), math.sin(elev)],
        dtype=np.float64,
    )
    cam_dir /= np.linalg.norm(cam_dir)
    right = np.cross(np.array([0.0, 0.0, 1.0]), cam_dir)
    right /= np.linalg.norm(right)
    up = np.cross(cam_dir, right)
    up /= np.linalg.norm(up)

    front = (normals @ cam_dir) > -0.05
    tris = tris[front]
    normals = normals[front]

    pts = tris.reshape(-1, 3)
    u = pts @ right
    v = pts @ up
    d = pts @ cam_dir
    uc = 0.5 * (float(u.min()) + float(u.max()))
    vc = 0.5 * (float(v.min()) + float(v.max()))
    span = max(float(u.max() - u.min()), float(v.max() - v.min()), 1e-3)

    key_l = np.array([-0.45, -0.55, 0.70])
    key_l /= np.linalg.norm(key_l)
    fill_l = np.array([0.65, -0.25, 0.45])
    fill_l /= np.linalg.norm(fill_l)
    half_v = key_l + cam_dir
    half_v /= np.linalg.norm(half_v)

    diff1 = np.clip(normals @ key_l, 0.0, 1.0)
    diff2 = np.clip(normals @ fill_l, 0.0, 1.0)
    spec = np.power(np.clip(normals @ half_v, 0.0, 1.0), 28.0) * 0.16
    z_mean = tris[:, :, 2].mean(axis=1)
    z_norm = (z_mean - z_mean.min()) / max(float(z_mean.max() - z_mean.min()), 1.0)
    intensity = 0.30 + 0.54 * diff1 + 0.18 * diff2 + 0.04 * z_norm
    base_rgb = np.array([86.0, 223.0, 61.0])
    rgb = np.clip(intensity[:, None] * base_rgb[None, :] + spec[:, None] * 255.0, 0, 255).astype(
        np.uint8
    )

    lib = _compile_rasterizer(work_root)
    if lib is not None:
        size, ss = 300, 3
        W = H = size * ss
        scale = (W * 0.88) / span
        px = (u - uc) * scale + 0.5 * W
        py = 0.5 * H - (v - vc) * scale
        proj = np.ascontiguousarray(
            np.stack([px, py, d], axis=1).reshape(-1, 3, 3).astype(np.float32)
        )
        rgb_c = np.ascontiguousarray(rgb)
        rgba = np.zeros((H, W, 4), dtype=np.uint8)
        zbuf = np.full((H, W), -1e30, dtype=np.float32)
        lib.rasterize_triangles(
            W,
            H,
            proj.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
            rgb_c.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
            proj.shape[0],
            rgba.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
            zbuf.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        )
        img_hi = Image.fromarray(rgba, mode="RGBA")
    else:
        # Pure-Python painter's-algorithm fallback if gcc is not installed.
        W = H = 600
        scale = (W * 0.88) / span
        px = (u - uc) * scale + 0.5 * W
        py = 0.5 * H - (v - vc) * scale
        tri_xy = np.stack([px, py], axis=1).reshape(-1, 3, 2)
        tri_depth = d.reshape(-1, 3).mean(axis=1)
        order = np.argsort(tri_depth)
        img_hi = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img_hi)
        for idx in order:
            p = tri_xy[idx]
            c = tuple(int(x) for x in rgb[idx]) + (255,)
            draw.polygon([(p[0, 0], p[0, 1]), (p[1, 0], p[1, 1]), (p[2, 0], p[2, 1])], fill=c)

    def to_png(im: Any) -> bytes:
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    png_300 = to_png(img_hi.resize((300, 300), Image.Resampling.LANCZOS))
    png_96 = to_png(img_hi.resize((96, 96), Image.Resampling.LANCZOS))
    return png_96, png_300


def ensure_embedded_thumbnails(gcode_path: Path, path_3mf: Path, work_root: Path) -> None:
    """Embed 96x96 + 300x300 PNG thumbnails from `.3mf` if CLI omitted them."""
    head = gcode_path.read_text(encoding="utf-8", errors="replace")[:16384]
    existing = set(re.findall(r"; thumbnail begin (\d+x\d+) \d+", head))
    if {"96x96", "300x300"}.issubset(existing):
        return

    gb = {}
    for k in ("MINX", "MAXX", "MINY", "MAXY", "MINZ", "MAXZ"):
        m = re.search(rf"; {k} = ([-\d.]+)", head)
        if not m:
            raise ValueError(f"Missing {k} header in {gcode_path.name}")
        gb[k] = float(m.group(1))

    tris = _load_3mf_triangles(path_3mf)
    pts = tris.reshape(-1, 3)
    mx0, my0, mz0 = pts.min(axis=0)
    mx1, my1, mz1 = pts.max(axis=0)
    dx = max(abs(mx0 - gb["MINX"]), abs(mx1 - gb["MAXX"]))
    dy = max(abs(my0 - gb["MINY"]), abs(my1 - gb["MAXY"]))
    dz = max(abs(mz0 - gb["MINZ"]), abs(mz1 - gb["MAXZ"]))
    if dx >= 1.5 or dy >= 1.5 or dz >= 1.0:
        raise ValueError(
            f"3MF vs G-code bbox mismatch on {gcode_path.name}: "
            f"dx={dx:.2f}, dy={dy:.2f}, dz={dz:.2f}"
        )

    png_96, png_300 = _render_isometric_thumbnails(tris, work_root)

    def fmt_block(png_bytes: bytes, w: int, h: int) -> str:
        b64 = base64.b64encode(png_bytes).decode("ascii")
        lines = [
            "; THUMBNAIL_BLOCK_START",
            "",
            ";",
            f"; thumbnail begin {w}x{h} {len(b64)}",
        ]
        for i in range(0, len(b64), 78):
            lines.append("; " + b64[i : i + 78])
        lines.append("; thumbnail end")
        lines.append("; THUMBNAIL_BLOCK_END")
        return "\n".join(lines)

    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(
        r"\n*; THUMBNAIL_BLOCK_START.*?; THUMBNAIL_BLOCK_END\n*", "\n", text, flags=re.S
    )
    marker = "; multicolor_method = 1"
    idx = text.find(marker)
    if idx == -1:
        raise ValueError(f"Missing '{marker}' marker in {gcode_path.name}")
    eol = text.find("\n", idx)
    inserted = (
        text[: eol + 1]
        + fmt_block(png_96, 96, 96)
        + "\n\n"
        + fmt_block(png_300, 300, 300)
        + "\n\n"
        + text[eol + 1 :].lstrip("\n")
    )
    gcode_bytes = inserted.encode("utf-8")
    gcode_path.write_bytes(gcode_bytes)

    # Sync updated `.gcode`, its `.md5`, and PNG previews into `.3mf` archive.
    tmp_3mf = path_3mf.with_suffix(".3mf.tmp")
    md5_hex = hashlib.md5(gcode_bytes).hexdigest().encode("ascii")
    with zipfile.ZipFile(path_3mf, "r") as zin, zipfile.ZipFile(
        tmp_3mf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        skip = {
            "Metadata/plate_1.gcode",
            "Metadata/plate_1.gcode.md5",
            "Metadata/plate_1.png",
            "Metadata/plate_1_small.png",
        }
        for item in zin.infolist():
            if item.filename not in skip:
                zout.writestr(item, zin.read(item.filename))
        zout.writestr("Metadata/plate_1.gcode", gcode_bytes)
        zout.writestr("Metadata/plate_1.gcode.md5", md5_hex)
        zout.writestr("Metadata/plate_1.png", png_300)
        zout.writestr("Metadata/plate_1_small.png", png_96)
    os.replace(tmp_3mf, path_3mf)


# ---------------------------------------------------------------------------
# 5. Automated G-Code Verifier, Thumbnail Decoder & Contact-Sheet Renderer
# ---------------------------------------------------------------------------


def _polygons_overlap_sat(poly_a: list[list[float]], poly_b: list[list[float]], eps: float = 1e-4) -> bool:
    """Separating Axis Theorem overlap test for two 2D convex polygons."""
    for poly in (poly_a, poly_b):
        n = len(poly)
        for i in range(n):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % n]
            nx, ny = -(y2 - y1), (x2 - x1)
            norm = math.hypot(nx, ny)
            if norm < 1e-12:
                continue
            nx /= norm
            ny /= norm
            proj_a = [p[0] * nx + p[1] * ny for p in poly_a]
            proj_b = [p[0] * nx + p[1] * ny for p in poly_b]
            if max(proj_a) <= min(proj_b) + eps or max(proj_b) <= min(proj_a) + eps:
                return False
    return True


def _decode_and_check_png(raw: bytes, expected_w: int, expected_h: int, label: str) -> Any:
    """Validate PNG header/dimensions (and full Pillow decode when Pillow is installed)."""
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise AssertionError(f"{label}: invalid PNG signature/IHDR")
    w, h = struct.unpack(">II", raw[16:24])
    if (w, h) != (expected_w, expected_h):
        raise AssertionError(f"{label}: PNG dimensions {w}x{h} != expected {expected_w}x{expected_h}")
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(raw))
        im.verify()
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
        if im.size != (expected_w, expected_h):
            raise AssertionError(f"{label}: Pillow size {im.size} != {(expected_w, expected_h)}")
        return im
    except ImportError:
        return None


def verify_single_plate(plate: dict[str, Any], gcode_dir: Path) -> dict[str, Any]:
    """Run full safety, metadata, toolpath, overlap, and thumbnail audit on one `.gcode`."""
    name = plate["name"]
    expected_walls = plate["walls"]
    expected_objs = sum(qty for _rel, qty in plate["parts"])
    gcode_path = gcode_dir / f"{name}.gcode"
    if not gcode_path.is_file():
        raise FileNotFoundError(f"Missing G-code file: {gcode_path}")

    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    # 1. Slicer header
    gen_line = next((l for l in lines[:12] if l.startswith("; generated by Creality_Print")), "")
    if not gen_line.startswith("; generated by Creality_Print V7.2"):
        raise AssertionError(f"{name}: unexpected slicer header: {gen_line!r}")

    def get_header_val(prefix: str) -> str:
        for l in lines:
            if l.startswith(prefix):
                return l[len(prefix) :].strip()
        raise AssertionError(f"{name}: missing header field '{prefix}'")

    layers = int(get_header_val("; total layer number:"))
    minx = float(get_header_val("; MINX ="))
    maxx = float(get_header_val("; MAXX ="))
    miny = float(get_header_val("; MINY ="))
    maxy = float(get_header_val("; MAXY ="))
    minz = float(get_header_val("; MINZ ="))
    maxz = float(get_header_val("; MAXZ ="))
    grams = float(get_header_val("; filament used [g] ="))
    est_time = get_header_val("; estimated printing time (normal mode) =")

    # 2. CONFIG_BLOCK assertions
    cstart = text.find("; CONFIG_BLOCK_START")
    cend = text.find("; CONFIG_BLOCK_END")
    if cstart == -1 or cend == -1:
        raise AssertionError(f"{name}: missing CONFIG_BLOCK_START/END")
    cfg: dict[str, str] = {}
    for l in text[cstart:cend].splitlines():
        if l.startswith("; ") and " = " in l:
            k, v = l[2:].split(" = ", 1)
            cfg[k.strip()] = v.strip()

    required_exact = {
        "printer_model": "Creality K2 Plus",
        "printer_settings_id": MACHINE_PRESET,
        "nozzle_diameter": "0.4",
        "filament_type": "PETG",
        "curr_bed_type": "Textured PEI Plate",
        "nozzle_temperature": "240",
        "nozzle_temperature_initial_layer": "240",
        "textured_plate_temp": "70",
        "textured_plate_temp_initial_layer": "70",
        "chamber_temperature": "35",
        "enable_support": "0",
        "layer_height": "0.2",
        "initial_layer_print_height": "0.2",
        "top_shell_layers": "5",
        "bottom_shell_layers": "4",
        "sparse_infill_density": "20%",
        "sparse_infill_pattern": "gyroid",
        "brim_type": "no_brim",
        "enable_arc_fitting": "1",
    }
    for key, expected in required_exact.items():
        actual = cfg.get(key)
        if actual != expected:
            raise AssertionError(f"{name}: {key}={actual!r} != expected {expected!r}")
    if FILAMENT_PRESET not in cfg.get("filament_settings_id", ""):
        raise AssertionError(
            f"{name}: filament_settings_id={cfg.get('filament_settings_id')!r}"
        )
    if int(cfg.get("wall_loops", "-1")) != expected_walls:
        raise AssertionError(
            f"{name}: wall_loops={cfg.get('wall_loops')!r} != {expected_walls}"
        )

    # 3. Klipper lifecycle macros & ZERO support extrusion toolpaths
    if "START_PRINT EXTRUDER_TEMP=240 BED_TEMP=70" not in text:
        raise AssertionError(f"{name}: missing Klipper START_PRINT EXTRUDER_TEMP=240 BED_TEMP=70")
    if not any(l.strip() == "END_PRINT" for l in lines):
        raise AssertionError(f"{name}: missing Klipper END_PRINT")
    support_hits = sum(1 for l in lines if l.startswith(";TYPE:Support"))
    if support_hits != 0:
        raise AssertionError(f"{name}: found {support_hits} ';TYPE:Support' lines (expected 0)")

    # 4. Bed bounds [0, 350] mm (with >= 5 mm safety margin) and MINZ == 0.00 mm
    if abs(minz) > 1e-6:
        raise AssertionError(f"{name}: MINZ={minz:.4f} != 0.00")
    if not (BED_MIN_MM + SAFE_MARGIN_MM <= minx < maxx <= BED_MAX_MM - SAFE_MARGIN_MM):
        raise AssertionError(f"{name}: header X bounds [{minx}, {maxx}] outside [5, 345] mm")
    if not (BED_MIN_MM + SAFE_MARGIN_MM <= miny < maxy <= BED_MAX_MM - SAFE_MARGIN_MM):
        raise AssertionError(f"{name}: header Y bounds [{miny}, {maxy}] outside [5, 345] mm")

    # 5. EXCLUDE_OBJECT_DEFINE count & SAT polygon overlap check
    obj_polys: list[tuple[str, list[list[float]]]] = []
    for l in lines:
        if l.startswith("EXCLUDE_OBJECT_DEFINE "):
            m_name = re.search(r"NAME=(\S+)", l)
            m_poly = re.search(r"POLYGON=(\[\[.*?\]\])", l)
            if m_name and m_poly:
                obj_polys.append((m_name.group(1), json.loads(m_poly.group(1))))
    if len(obj_polys) != expected_objs:
        raise AssertionError(
            f"{name}: expected {expected_objs} EXCLUDE_OBJECT_DEFINE entries, got {len(obj_polys)}"
        )
    overlaps = 0
    for i in range(len(obj_polys)):
        for j in range(i + 1, len(obj_polys)):
            if _polygons_overlap_sat(obj_polys[i][1], obj_polys[j][1]):
                overlaps += 1
    if overlaps != 0:
        raise AssertionError(f"{name}: detected {overlaps} overlapping EXCLUDE_OBJECT footprints")

    # 6. Embedded 96x96 & 300x300 PNG thumbnails
    thumbs = re.findall(r"; thumbnail begin (\d+x\d+) (\d+)\n(.*?); thumbnail end", text, re.S)
    thumb_bytes: dict[str, bytes] = {}
    thumb_imgs: dict[str, Any] = {}
    for sz, hdr_len_s, body in thumbs:
        b64 = "".join(line.lstrip("; ").strip() for line in body.splitlines())
        if len(b64) != int(hdr_len_s):
            raise AssertionError(f"{name} {sz}: base64 length {len(b64)} != header {hdr_len_s}")
        raw = base64.b64decode(b64)
        ew, eh = map(int, sz.split("x"))
        im = _decode_and_check_png(raw, ew, eh, f"{name} {sz}")
        thumb_bytes[sz] = raw
        thumb_imgs[sz] = im
    if "96x96" not in thumb_bytes or "300x300" not in thumb_bytes:
        raise AssertionError(f"{name}: missing 96x96 or 300x300 thumbnail (found {sorted(thumb_bytes)})")

    # 7. Parse actual G1/G2/G3 extrusion toolpath coordinates inside [0, 350] mm
    in_print = False
    cur_z = 0.0
    cur_x: float | None = None
    cur_y: float | None = None
    ex_minx, ex_maxx, ex_miny, ex_maxy = 1e9, -1e9, 1e9, -1e9
    l1_pts_x: list[float] = []
    l1_pts_y: list[float] = []
    all_pts_x: list[float] = []
    all_pts_y: list[float] = []
    g2g3_count = 0
    decim = 0
    for l in lines:
        if l.startswith(";BEFORE_LAYER_CHANGE"):
            in_print = True
            continue
        if l.strip() == "END_PRINT":
            break
        if not in_print:
            continue
        if l.startswith("G1 ") or l.startswith("G2 ") or l.startswith("G3 "):
            if l.startswith("G2 ") or l.startswith("G3 "):
                g2g3_count += 1
            mx = re.search(r" X([-\d.]+)", l)
            my = re.search(r" Y([-\d.]+)", l)
            mz = re.search(r" Z([-\d.]+)", l)
            me = re.search(r" E([-\d.]+)", l)
            if mz:
                cur_z = float(mz.group(1))
            if mx:
                cur_x = float(mx.group(1))
            if my:
                cur_y = float(my.group(1))
            if me and float(me.group(1)) > 0.0 and cur_x is not None and cur_y is not None:
                if cur_x < ex_minx:
                    ex_minx = cur_x
                if cur_x > ex_maxx:
                    ex_maxx = cur_x
                if cur_y < ex_miny:
                    ex_miny = cur_y
                if cur_y > ex_maxy:
                    ex_maxy = cur_y
                if cur_z <= 0.25:
                    l1_pts_x.append(cur_x)
                    l1_pts_y.append(cur_y)
                else:
                    decim += 1
                    if decim % 12 == 0:
                        all_pts_x.append(cur_x)
                        all_pts_y.append(cur_y)

    if not (BED_MIN_MM <= ex_minx < ex_maxx <= BED_MAX_MM):
        raise AssertionError(
            f"{name}: extrusion X [{ex_minx:.2f}, {ex_maxx:.2f}] outside [0, 350] mm"
        )
    if not (BED_MIN_MM <= ex_miny < ex_maxy <= BED_MAX_MM):
        raise AssertionError(
            f"{name}: extrusion Y [{ex_miny:.2f}, {ex_maxy:.2f}] outside [0, 350] mm"
        )
    if len(l1_pts_x) <= 50:
        raise AssertionError(f"{name}: too few layer-1 extrusion moves ({len(l1_pts_x)})")

    return {
        "id": plate["id"],
        "name": name,
        "filename": f"{name}.gcode",
        "desc": plate["desc"],
        "slicer": gen_line.replace("; generated by ", "").split(" on ")[0].strip(),
        "objs": len(obj_polys),
        "overlaps": overlaps,
        "support_lines": support_hits,
        "walls": expected_walls,
        "time": est_time,
        "time_s": parse_duration_seconds(est_time),
        "grams": grams,
        "layers": layers,
        "minz": minz,
        "bbox": f"X[{minx:.1f},{maxx:.1f}] Y[{miny:.1f},{maxy:.1f}] Z[0.0,{maxz:.1f}]",
        "ex_bbox": [round(ex_minx, 3), round(ex_maxx, 3), round(ex_miny, 3), round(ex_maxy, 3)],
        "g2g3_arcs": g2g3_count,
        "size_mb": round(gcode_path.stat().st_size / 1e6, 3),
        "thumb_300_bytes": thumb_bytes["300x300"],
        "thumb_300_img": thumb_imgs["300x300"],
        "obj_polys": obj_polys,
        "l1_pts": (l1_pts_x, l1_pts_y),
        "all_pts": (all_pts_x, all_pts_y),
    }


def render_contact_sheets(records: list[dict[str, Any]], thumbs_dir: Path) -> tuple[Path, Path]:
    """Save decoded 300x300 PNGs + thumbnail contact sheet + bed toolpath map."""
    from PIL import Image, ImageDraw

    os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "mpl_cache"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.patches as patches
    import matplotlib.pyplot as plt

    thumbs_dir.mkdir(parents=True, exist_ok=True)
    for rec in records:
        (thumbs_dir / f"{rec['name']}_300x300.png").write_bytes(rec["thumb_300_bytes"])

    # 1. Decoded 300x300 PNG thumbnail contact sheet
    cols = 4
    rows = max(1, math.ceil((len(records) + 1) / cols))
    cell_w, cell_h = 340, 390
    sheet = Image.new("RGB", (cols * cell_w + 20, rows * cell_h + 60), (24, 28, 34))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (20, 18),
        "Creality K2 Plus (350x350mm, 0.4mm, CR-PETG 240C/70C, Supports OFF) - Decoded 300x300 G-code Thumbnails",
        fill=(235, 240, 245),
    )

    for idx, rec in enumerate(records):
        r, c = divmod(idx, cols)
        x0 = 10 + c * cell_w
        y0 = 55 + r * cell_h
        draw.rectangle(
            [x0 + 6, y0 + 6, x0 + cell_w - 6, y0 + cell_h - 6],
            fill=(38, 43, 52),
            outline=(80, 92, 108),
            width=2,
        )
        card = Image.new("RGBA", (300, 300), (38, 43, 52, 255))
        card.alpha_composite(rec["thumb_300_img"])
        sheet.paste(card.convert("RGB"), (x0 + 20, y0 + 14))
        short = rec["name"].replace("picker_", "").replace("_PETG", "")
        draw.text((x0 + 14, y0 + 320), f"{idx + 1}. {short}", fill=(120, 245, 130))
        draw.text(
            (x0 + 14, y0 + 338),
            f"{rec['time']} | {rec['grams']:.1f}g | {rec['layers']}L | {rec['walls']}W | {rec['objs']} obj",
            fill=(220, 225, 232),
        )
        draw.text((x0 + 14, y0 + 356), rec["bbox"], fill=(175, 185, 198))

    # Summary card in the final slot
    s_idx = len(records)
    sr, sc = divmod(s_idx, cols)
    x0 = 10 + sc * cell_w
    y0 = 55 + sr * cell_h
    draw.rectangle(
        [x0 + 6, y0 + 6, x0 + cell_w - 6, y0 + cell_h - 6],
        fill=(30, 36, 44),
        outline=(86, 223, 61),
        width=2,
    )
    summary_lines = [
        records[0]["slicer"].replace("_", " ").upper() if records else "CREALITY PRINT 7.2",
        "Printer: Creality K2 Plus",
        "Bed: 350x350mm Textured PEI",
        "Nozzle: 0.4 mm | CR-PETG",
        "Temps: 240 C / 70 C (35 C ch)",
        "Layer: 0.20 mm | Gyroid 20%",
        "Shells: 5 top / 4 bot / 3-4W",
        "Supports: OFF | Brim: OFF",
        "Arc Fitting (G2/G3): ON",
        "",
        f"ALL {len(records)}/{len(records)} PLATES VERIFIED PASS",
        "0 supports | 0 overlaps",
        "MINZ = 0.00 mm",
    ]
    for li, txt in enumerate(summary_lines):
        col = (120, 245, 130) if li in (0, 10) else (220, 226, 234)
        draw.text((x0 + 22, y0 + 26 + li * 25), txt, fill=col)

    contact_path = thumbs_dir / "k2plus_7plates_contact_sheet.png"
    sheet.save(contact_path)

    # 2. Parsed G-code extrusion toolpaths + EXCLUDE_OBJECT footprints
    fig, axes = plt.subplots(rows, cols, figsize=(18, 4.75 * rows), facecolor="#181c22")
    fig.suptitle(
        "Creality K2 Plus (350x350 mm Bed) — Actual Parsed G-code Extrusion Toolpaths & EXCLUDE_OBJECT Footprints",
        color="#eef2f6",
        fontsize=14,
        fontweight="bold",
    )
    axes_list = list(axes.flat) if hasattr(axes, "flat") else [axes]
    for idx, ax in enumerate(axes_list):
        ax.set_facecolor("#222832")
        if idx >= len(records):
            ax.axis("off")
            continue
        rec = records[idx]
        ax.set_xlim(BED_MIN_MM, BED_MAX_MM)
        ax.set_ylim(BED_MIN_MM, BED_MAX_MM)
        ax.set_aspect("equal")
        ax.grid(True, color="#333c4a", linewidth=0.5)
        ax.add_patch(
            patches.Rectangle(
                (SAFE_MARGIN_MM, SAFE_MARGIN_MM),
                BED_MAX_MM - 2 * SAFE_MARGIN_MM,
                BED_MAX_MM - 2 * SAFE_MARGIN_MM,
                fill=False,
                edgecolor="#4d5c70",
                linestyle="--",
                linewidth=0.9,
            )
        )
        if rec["all_pts"][0]:
            ax.scatter(
                rec["all_pts"][0], rec["all_pts"][1], s=0.35, c="#38bdf8", alpha=0.35, rasterized=True
            )
        ax.scatter(
            rec["l1_pts"][0], rec["l1_pts"][1], s=0.5, c="#56df3d", alpha=0.85, rasterized=True
        )
        for _oname, poly_pts in rec["obj_polys"]:
            ax.add_patch(
                patches.Polygon(poly_pts, closed=True, fill=False, edgecolor="#facc15", linewidth=0.85)
            )
        short = rec["name"].replace("picker_", "").replace("_PETG", "")
        ax.set_title(
            f"{idx + 1}. {short}\n{rec['time']} | {rec['grams']:.1f}g | {rec['objs']} obj",
            color="#e5ebf2",
            fontsize=9,
        )
        ax.tick_params(colors="#9aa7b8", labelsize=7)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    bed_path = thumbs_dir / "k2plus_7plates_bed_toolpaths.png"
    plt.savefig(bed_path, dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)
    return contact_path, bed_path


def write_plates_readme(records: list[dict[str, Any]], out_dir: Path) -> Path:
    """Write human-readable `PICKER_PLATES_README.txt` summarizing verified plates."""
    by_id = {r["id"]: r for r in records}
    lines = [
        "=" * 80,
        "PICKER ROBOT — CREALITY K2 PLUS PETG PRINT PLATES (READY TO PRINT)",
        "=" * 80,
        "Printer:  Creality K2 Plus (350 x 350 x 350 mm, Textured PEI Plate)",
        "Nozzle:   0.4 mm standard brass/hardened nozzle",
        f"Filament: {FILAMENT_PRESET} (240 C nozzle / 70 C bed / 35 C chamber)",
        f"Slicer:   {records[0]['slicer'] if records else 'Creality_Print V7.2.0.5226'} (native AP214 .step source geometry, G2/G3 arcs ON)",
        "Settings: 0.20 mm layers | 20% Gyroid infill | 5 top / 4 bottom shells |",
        "          3 walls (Hand/FSR/Gauge/Mold) or 4 walls (CF Mast & Rover Cage clamps) |",
        "          SUPPORTS OFF | BRIM OFF | SKIRT OFF | Klipper EXCLUDE_OBJECT enabled",
        "",
        "-" * 80,
        f"VERIFIED PRINT PLATES ({len(records)} PLATES)",
        "-" * 80,
    ]
    plate_meta = {p["id"]: p for p in PLATES}
    for r in records:
        pm = plate_meta[r["id"]]
        tag = f"  {pm['tag']}" if pm["tag"] else ""
        lines.append(f"{r['id']}. {r['filename']}{tag}")
        lines.append(
            f"   - Parts ({r['objs']} pcs): {r['desc']}"
        )
        lines.append(
            f"   - Est. Time: {r['time']} | PETG: {r['grams']:.2f} g | "
            f"Layers: {r['layers']} | Walls: {r['walls']} | Bounds: {r['bbox']}"
        )
        if pm["note"]:
            lines.append(f"   - Note: {pm['note']}")
        lines.append("")

    def subset_totals(ids: list[str]) -> tuple[float, str] | None:
        if all(i in by_id for i in ids):
            g = sum(by_id[i]["grams"] for i in ids)
            s = sum(by_id[i]["time_s"] for i in ids)
            return g, format_duration(s)
        return None

    core_orig = subset_totals(["01", "02a", "03", "04a", "04b"])
    core_enh = subset_totals(["01", "02b", "03", "04a", "04b"])
    core_mold = subset_totals(["01", "02a", "03", "04a", "04b", "05"])
    bench = subset_totals(["01", "02a", "03"])
    if core_orig or bench:
        lines.extend(
            [
                "-" * 80,
                "TOTAL PETG FILAMENT & TIME (CREALITY K2 PLUS, 0.4 mm NOZZLE, CR-PETG)",
                "-" * 80,
            ]
        )
        if core_orig:
            lines.append(
                f"* Core Full Build (01 + 02a + 03 + 04a + 04b): "
                f"{core_orig[0]:.2f} g PETG | {core_orig[1]}"
            )
        if core_enh:
            lines.append(
                f"  (With 02b Enhanced instead of 02a Original: "
                f"{core_enh[0]:.2f} g PETG | {core_enh[1]})"
            )
        if core_mold:
            lines.append(
                f"* Core + Optional Silicone Mold (+ 05): "
                f"{core_mold[0]:.2f} g PETG | {core_mold[1]}"
            )
        if bench:
            lines.append(
                f"* Benchtop-Only Subset (01 + 02a + 03): "
                f"{bench[0]:.2f} g PETG | {bench[1]}"
            )
        lines.append("")
    lines.append("=" * 80)

    readme_path = out_dir / "PICKER_PLATES_README.txt"
    readme_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return readme_path


# ---------------------------------------------------------------------------
# 6. Safe USB Copy + SHA-256 Verification + os.sync()
# ---------------------------------------------------------------------------


def export_to_usb(records: list[dict[str, Any]], src_dir: Path, usb_dir: Path) -> None:
    """Copy verified `.gcode` files + `PICKER_PLATES_README.txt` to USB safely.

    Never deletes or alters any unrelated existing files on `--usb-dir`.
    Verifies every copied file's SHA-256 1:1 against source and calls `os.sync()`.
    """
    usb_dir = usb_dir.expanduser().resolve()
    if not usb_dir.is_dir():
        raise FileNotFoundError(f"USB directory does not exist or is not mounted: {usb_dir}")

    to_copy: list[Path] = [src_dir / r["filename"] for r in records]
    readme = src_dir / "PICKER_PLATES_README.txt"
    if readme.is_file():
        to_copy.append(readme)

    print(f"[6/6] Exporting {len(to_copy)} verified file(s) to {usb_dir} (existing USB files untouched) ...")
    for src in to_copy:
        dst = usb_dir / src.name
        src_hash = sha256_file(src)
        shutil.copy2(src, dst)
        dst_hash = sha256_file(dst)
        if src_hash != dst_hash:
            raise IOError(f"SHA-256 mismatch copying {src.name}: src={src_hash} dst={dst_hash}")
        print(f"  OK {dst.name:54s} sha256={dst_hash[:16]}...")

    os.sync()
    print("  os.sync() completed — safe to unmount USB drive.")


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slice_k2plus.py",
        description=(
            "Headless Creality Print 7.2 -> Creality K2 Plus (0.4 mm, CR-PETG, "
            "Supports OFF) slicing, verification, thumbnail decoding, and SHA-256 "
            "USB export pipeline for all 20 picker PETG native .step parts."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--appimage",
        type=Path,
        help="Path to CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage (required unless --verify-only).",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=Path("~/.config/Creality/Creality Print/7.0"),
        help="Creality Print config directory containing system/Creality presets (default: %(default)s).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("./k2plus_petg_plates"),
        help="Output directory for .gcode, .3mf, thumbnails, and summary files (default: %(default)s).",
    )
    parser.add_argument(
        "--usb-dir",
        type=Path,
        help=(
            "Optional mounted USB destination directory. Copies verified .gcode files + "
            "PICKER_PLATES_README.txt, asserts 1:1 SHA-256 match, and calls os.sync() "
            "without touching existing files on the USB drive."
        ),
    )
    parser.add_argument(
        "--plates",
        default="all",
        help=(
            "Comma-separated subset of plate IDs (01,02a,02b,03,04a,04b,05) or 'all' "
            "(default: all)."
        ),
    )
    parser.add_argument(
        "--verify-only",
        type=Path,
        metavar="DIR",
        help=(
            "Audit an existing directory of generated K2 Plus .gcode files (read-only by "
            "default: checks headers, temps, enable_support=0, 0 support lines, MINZ=0.00, "
            "bounds inside [0, 350] mm, 0 EXCLUDE_OBJECT overlaps, and decodes 96x96 + "
            "300x300 PNG thumbnails)."
        ),
    )
    parser.add_argument(
        "--render-sheets",
        action="store_true",
        help="In --verify-only mode, also write decoded 300x300 PNGs and contact sheets.",
    )
    parser.add_argument(
        "--thumbs-dir",
        type=Path,
        help="Optional directory for decoded PNG thumbnails and contact sheets.",
    )
    parser.add_argument(
        "--no-sheets",
        action="store_true",
        help="Skip rendering contact-sheet PNGs after slicing.",
    )
    parser.add_argument(
        "--freecad-lib",
        type=str,
        default=None,
        help="Optional directory containing FreeCAD Python bindings (Part.so / MeshPart.so).",
    )
    parser.add_argument(
        "--linear-deflection",
        type=float,
        default=0.003,
        help="OCCT STEP tessellation linear deflection in mm (default: %(default)s).",
    )
    parser.add_argument(
        "--angular-deflection",
        type=float,
        default=0.1,
        help="OCCT STEP tessellation angular deflection in radians (default: %(default)s).",
    )
    parser.add_argument(
        "--use-stl-fallback",
        action="store_true",
        help="Slice audited companion .stl files instead of tessellating native .step via FreeCAD/OCCT.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Preserve temporary AppImage extraction and intermediate meshes for debugging.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    selected_plates = select_plates(args.plates)

    if args.verify_only is not None:
        target_dir = args.verify_only.expanduser().resolve()
        if not target_dir.is_dir():
            parser.error(f"--verify-only directory does not exist: {target_dir}")
        print(f"[verify-only] Auditing {len(selected_plates)} plate(s) in {target_dir} ...")
        records: list[dict[str, Any]] = []
        failed = 0
        for plate in selected_plates:
            try:
                rec = verify_single_plate(plate, target_dir)
                records.append(rec)
                print(
                    f"  PASS {rec['filename']:50s} | {rec['time']:>10s} | "
                    f"{rec['grams']:6.2f} g | {rec['layers']:3d}L | W={rec['walls']} | "
                    f"objs={rec['objs']:2d} (overlaps={rec['overlaps']}) | "
                    f"sup={rec['support_lines']} | {rec['bbox']} | arcs={rec['g2g3_arcs']}"
                )
            except Exception as exc:
                failed += 1
                print(f"  FAIL {plate['name']}.gcode -> {exc}", file=sys.stderr)

        passed = len(records)
        total = len(selected_plates)
        print(f"\nVerification summary: {passed}/{total} plates PASS")
        if failed:
            return 1

        if args.render_sheets:
            thumbs_dir = (
                args.thumbs_dir.expanduser().resolve()
                if args.thumbs_dir
                else target_dir / "thumbs"
            )
            contact_p, bed_p = render_contact_sheets(records, thumbs_dir)
            print(f"  Rendered contact sheet : {contact_p}")
            print(f"  Rendered bed toolpaths : {bed_p}")

        if args.usb_dir is not None:
            export_to_usb(records, target_dir, args.usb_dir)
        return 0

    if args.appimage is None:
        parser.error("--appimage is required unless --verify-only is specified.")

    out_dir = args.out_dir.expanduser().resolve()
    tmp_ctx = (
        tempfile.TemporaryDirectory(prefix="k2plus_slice_")
        if not args.keep_temp
        else None
    )
    work_root = Path(tmp_ctx.name) if tmp_ctx is not None else Path(tempfile.mkdtemp(prefix="k2plus_slice_"))
    if args.keep_temp:
        print(f"[info] Keeping temporary workspace at: {work_root}")

    try:
        cli_bin, squashfs_root, env = extract_and_prepare_cli(args.appimage, work_root)
        cp_datadir, profiles_dir = prepare_flattened_profiles(
            args.config_dir, squashfs_root, work_root
        )
        mesh_map = tessellate_steps(
            selected_plates,
            work_root,
            args.linear_deflection,
            args.angular_deflection,
            args.freecad_lib,
            args.use_stl_fallback,
        )
        slice_selected_plates(
            selected_plates,
            cli_bin,
            env,
            cp_datadir,
            profiles_dir,
            mesh_map,
            out_dir,
            work_root,
        )

        print(f"[5/6] Verifying {len(selected_plates)} generated plate(s) ...")
        records = []
        for plate in selected_plates:
            rec = verify_single_plate(plate, out_dir)
            records.append(rec)
            print(
                f"  PASS {rec['filename']:50s} | {rec['time']:>10s} | "
                f"{rec['grams']:6.2f} g | {rec['layers']:3d}L | W={rec['walls']} | "
                f"objs={rec['objs']:2d} | {rec['bbox']} | arcs={rec['g2g3_arcs']}"
            )

        summary_out = [
            {
                k: v
                for k, v in r.items()
                if k not in ("thumb_300_bytes", "thumb_300_img", "obj_polys", "l1_pts", "all_pts")
            }
            for r in records
        ]
        (out_dir / "plates_verified_summary.json").write_text(
            json.dumps(summary_out, indent=2) + "\n", encoding="utf-8"
        )
        readme_path = write_plates_readme(records, out_dir)
        print(f"  Wrote {readme_path}")

        if not args.no_sheets:
            thumbs_dir = (
                args.thumbs_dir.expanduser().resolve()
                if args.thumbs_dir
                else out_dir / "thumbs"
            )
            contact_p, bed_p = render_contact_sheets(records, thumbs_dir)
            print(f"  Wrote {contact_p}")
            print(f"  Wrote {bed_p}")

        print(f"\nALL {len(records)}/{len(selected_plates)} PLATES SLICED & VERIFIED PASS!")

        if args.usb_dir is not None:
            export_to_usb(records, out_dir, args.usb_dir)
        return 0
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
