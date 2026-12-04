# Weekend 3D Print Pack Guide (Native `.step` — PETG + TPU)

Drag-and-drop **native `.step` (AP214 B-Rep)** print manifest covering **all 4 mechanical kits** (`fsr_fingertip_puck/`, `hand_saddle/`, `camera_mast/`, `rover_cage/`). Every single printable `.step` (**`23 / 23` native STEPs**) has been independently audited in **FreeCAD 1.1.4 (`freecadcmd`)**, sliced in **PrusaSlicer 2.9.6** (`23 / 23`), and production-sliced across **7 PETG plates (`20 / 20` PETG parts)** in **`Creality Print V7.2.0.5226`** for the **Creality K2 Plus (`0.4 mm` standard nozzle)**:

- **Zero-faceting native `.step` geometry:** Drop the `.step` files straight into **Creality Print 7.2**, **PrusaSlicer**, **Bambu Studio**, or **OrcaSlicer** to slice exact analytic circles, carbon-tube clamp bores, and fillets with zero STL triangulation faceting *(enable Arc Fitting `G2/G3` if your firmware supports it)*.
- **`23 / 23` valid B-Rep solids & manifold native STEP slices:** `shape.isValid() == True`, `len(shape.Solids) >= 1` (`22` single-solid parts + `2`-piece mold+lid `fsr400b_silicone_mold.step`), PrusaSlicer 2.9.6 native STEP `manifold = yes`, **`0` errors & `0` repaired facets**.
- **`23 / 23` exported in exact print orientation (`ZMin = 0.000 mm`)** — drop straight onto the build plate, do not rotate!
- **`23 / 23` zero-support printable** (**Supports OFF** across the entire build; `21 / 23` have `0.0 mm²` overhang `> 45°`, and the 2 camera mast heads use tiny self-bridging `1.8 mm` pilot rims / `3.5 mm` arc ceiling verified at `0.0 mm` supports).
- **Single-spool PETG + tiny TPU sample:** The entire PETG build (even with every optional variant!) uses **`< 880 g` PETG** (fits on **1 × 1 kg spool**), and the 4-finger TPU sleeve set uses only **`17.3 g` TPU** (`26.7 g` with spares + standalone dome pucks).

> **Older slicer without native STEP import?** Companion `.stl` fallback files with the exact same basename (also audited `23 / 23` watertight, `ZMin = 0.000 mm`, Supports OFF) remain alongside each `.step` in `hardware/mechanical/<kit>/`.

---

## Target Printer & Slicer Baseline (`Creality K2 Plus` · `0.4 mm` Standard Nozzle · `PETG` · `Creality Print 7.2`)

All **`23 / 23` native `.step` parts** (`20` PETG + `3` TPU) fit comfortably on the **Creality K2 Plus** `350 × 350 × 350 mm` build plate with **zero splitting** and generous margins (every PETG plate stays strictly inside `[32.5, 317.5] mm` with `MINZ = 0.00 mm`).

| Parameter | Verified Reference Baseline |
|---|---|
| **Target 3D Printer** | **Creality K2 Plus** (`350 × 350 × 350 mm` build volume, `Creality K2 Plus 0.4 nozzle`, Klipper `START_PRINT`/`END_PRINT` + `EXCLUDE_OBJECT_DEFINE`) |
| **Nozzle** | Standard **`0.4 mm`** nozzle (`nozzle_diameter = 0.4`) |
| **Primary Rigid Filament** | **PETG** — `CR-PETG @Creality K2 Plus 0.4 nozzle` (**`240 °C`** nozzle · **`70 °C`** Textured PEI Plate · **`35 °C`** chamber) |
| **Compliant Fingertip Filament** | **TPU `85A–95A`** (`225 °C` nozzle · `50 °C` Textured PEI Plate — releases cleanly without glue stick) |
| **Slicer** | **`Creality Print V7.2.0.5226`** (`enable_arc_fitting = 1`, `96×96` + `300×300` PNG thumbnails) |
| **PETG Process Profile** | **`0.20 mm`** layers · **`20%` Gyroid** infill · **`5` top / `4` bottom** shells · **`3` walls** (hand/gauge/mold) or **`4` walls** (structural CF mast & rover cage) · **`enable_support = 0`** (Supports OFF, `0` support toolpath lines) · **`brim_type = no_brim`** |

### Verified 7-Plate Creality K2 Plus PETG Build Table (`Creality Print V7.2.0.5226`)

Every PETG plate below was sliced directly with **`Creality Print V7.2.0.5226`** from the native `.step` parts (`20 / 20` PETG `.step` files covered, `enable_support = 0`, `MINZ = 0.00 mm`, `240 / 70 / 35 °C` on Textured PEI, embedded `300×300` bed thumbnails verified zero overlap / zero stacking):

| Plate | G-code Filename | Included Native `.step` Parts & Qty | Est. Print Time | PETG (`g`) | Layers | Walls | Extrusion Bounds (`mm`) | Temps (Noz/Bed/Ch) |
|---|---|---|---:|---:|---:|---:|---|---|
| **1** | `picker_01_fit_gauge_and_6x_shims_PETG.gcode` | `1×` [`cf_mast_fit_gauge.step`](camera_mast/cf_mast_fit_gauge.step), `6×` [`fsr400b_backing_shim.step`](fsr_fingertip_puck/fsr400b_backing_shim.step) *(7 pcs — print first!)* | `26m 17s` | `10.21` | `55` | `3` | `X[153.3, 196.7] Y[117.0, 233.0] Z[0.0, 11.0]` | `240 / 70 / 35 °C` |
| **2a** | `picker_02a_hand_saddle_ORIG17mm_and_cams_PETG.gcode` | `1×` [`fsr_saddle_original.step`](hand_saddle/fsr_saddle_original.step) (`17.2 mm`), `1×` [`camera_bracket_32mm_25deg.step`](hand_saddle/camera_bracket_32mm_25deg.step), `1×` [`camera_bracket_32mm_45deg.step`](hand_saddle/camera_bracket_32mm_45deg.step) *(3 pcs)* | `1h 36m 28s` | `31.33` | `300` | `3` | `X[124.1, 225.9] Y[116.9, 233.1] Z[0.0, 60.0]` | `240 / 70 / 35 °C` |
| **2b** | `picker_02b_hand_saddle_ENH22mm_and_cams_PETG.gcode` | `1×` [`fsr_saddle_enhanced.step`](hand_saddle/fsr_saddle_enhanced.step) (`22.2 mm`), `1×` [`camera_bracket_32mm_25deg.step`](hand_saddle/camera_bracket_32mm_25deg.step), `1×` [`camera_bracket_32mm_45deg.step`](hand_saddle/camera_bracket_32mm_45deg.step) *(3 pcs)* | `1h 36m 24s` | `31.20` | `300` | `3` | `X[124.2, 225.8] Y[116.8, 233.2] Z[0.0, 60.0]` | `240 / 70 / 35 °C` |
| **3** | `picker_03_camera_mast_kit_PETG.gcode` | `1×` [`cf_mast_base.step`](camera_mast/cf_mast_base.step), `1×` [`cf_mast_coupler.step`](camera_mast/cf_mast_coupler.step), `1×` [`cf_mast_camera_head.step`](camera_mast/cf_mast_camera_head.step) (`48.4°`), `1×` [`cf_mast_camera_tilt_clamp.step`](camera_mast/cf_mast_camera_tilt_clamp.step), `1×` [`cf_mast_camera_tilt_plate.step`](camera_mast/cf_mast_camera_tilt_plate.step), `4×` [`cf_mast_cable_clip.step`](camera_mast/cf_mast_cable_clip.step), `1×` [`cf_mast_spigot.step`](camera_mast/cf_mast_spigot.step) *(10 pcs)* | `4h 19m 11s` | `136.26` | `420` | `4` | `X[102.7, 247.3] Y[113.5, 236.5] Z[0.0, 84.0]` | `240 / 70 / 35 °C` |
| **4a** | `picker_04a_rover_cage_top_and_clamps_PETG.gcode` | `1×` [`cage_top_deck.step`](rover_cage/cage_top_deck.step) (`220×190`), `4×` [`cage_corner_foot.step`](rover_cage/cage_corner_foot.step), `4×` [`cage_corner_top.step`](rover_cage/cage_corner_top.step), `6×` [`cage_tube_clevis.step`](rover_cage/cage_tube_clevis.step) (Cfg A), `4×` [`cage_diag_brace_clip.step`](rover_cage/cage_diag_brace_clip.step) *(19 pcs)* | `12h 59m 27s` | `457.54` | `230` | `4` | `X[34.0, 316.0] Y[32.5, 317.5] Z[0.0, 46.0]` | `240 / 70 / 35 °C` |
| **4b** | `picker_04b_rover_cage_bottom_deck_PETG.gcode` | `1×` [`cage_bottom_deck.step`](rover_cage/cage_bottom_deck.step) (`224×160`) *(1 pc)* | `2h 52m 37s` | `116.50` | `30` | `4` | `X[63.0, 287.0] Y[95.0, 255.0] Z[0.0, 6.0]` | `240 / 70 / 35 °C` |
| **5** | `picker_05_optional_silicone_mold_PETG.gcode` | `1×` [`fsr400b_silicone_mold.step`](fsr_fingertip_puck/fsr400b_silicone_mold.step) *(2-cavity mold: 2 solids side-by-side, base + lid)* | `17m 56s` | `9.56` | `46` | `3` | `X[152.0, 198.0] Y[150.0, 200.0] Z[0.0, 9.2]` | `240 / 70 / 35 °C` |

- **Core Full PETG Build (Plates `1 + 2a + 3 + 4a + 4b` — Original `17.2 mm` Saddle, `40` pcs):** **`751.84 g`** PETG · **`22h 14m 00s`** *(with Plate `2b` Enhanced `22.2 mm` Saddle: **`751.71 g`** · **`22h 13m 56s`** — comfortably under one `1 kg` PETG spool!)*
- **Core Full PETG + Optional Silicone Mold (`+ Plate 5`):** **`761.40 g`** PETG · **`22h 31m 56s`** *(with `2b`: `761.27 g` · `22h 31m 52s`)*
- **Benchtop-Only PETG Subset (Plates `1 + 2a + 3`, skip Rover Cage):** **`177.80 g`** PETG · **`6h 21m 56s`** *(with `2b`: `177.67 g` · `6h 21m 52s`)*
- **All 7 Sliced Plates Combined (both saddles `2a + 2b` + optional mold `5`):** **`792.60 g`** PETG · **`24h 08m 20s`**

### Reproducible Headless G-Code Generation (`Creality Print 7.2` CLI → K2 Plus)

Every `.gcode` plate in the table above can be reproduced deterministically from the repository's native `.step` files on Linux using [`scripts/slice_k2plus.py`](scripts/slice_k2plus.py) (zero hardcoded paths; auto-discovers all 20 PETG `.step` files under `hardware/mechanical/`).

#### Why Headless `Creality Print 7.2` AppImage Slicing Needs 3 Specific Tricks on Linux

1. **Extract the AppImage and run `CrealityPrint_cli` directly (`--appimage-extract`):**
   - Invoking the raw `.AppImage` (`AppRun`) in CLI mode fails before slicing: without an isolated `--datadir`, it attempts to create `/log` or triggers cross-device Google Breakpad dump renames (`EXDEV`) when `$TMPDIR` and `~/.config` live on different mounts. In addition, `Creality Print V7.2.0.5226`'s `Slic3r::CLI::run()` instantiates `PartPlateList`, which hits 4 unguarded GUI-only `wxGetApp()` null-pointer dereferences (`NotifyAIChatSceneChanged()`, `PartPlate::set_shape()` icon check, `PartPlate::generate_plate_name_texture()`, and `PartPlateList::set_shapes()` vendor-texture check).
   - Extracting the AppImage into a temporary workspace lets [`scripts/slice_k2plus.py`](scripts/slice_k2plus.py) probe unmodified `bin/CrealityPrint --help` first (so future upstream CLI-fixed releases run untouched) and, on `V7.2.0.5226`, run a temporary GUI-null-guarded copy (`CrealityPrint_cli`) against an isolated `--datadir` without ever modifying your `.AppImage` or `~/.config/Creality`.
2. **Deterministic headless X11/OpenGL & locale environment (`xvfb-run` + `LIBGL_ALWAYS_SOFTWARE=1` + `LD_LIBRARY_PATH` + `LC_ALL=C`):**
   - Wrapping CLI execution in `xvfb-run -a -s "-screen 0 1280x1024x24"` with `LIBGL_ALWAYS_SOFTWARE=1`, `WAYLAND_DISPLAY` unset, `LD_LIBRARY_PATH=<extract>/bin:<extract>/usr/lib`, and `LC_ALL=C` guarantees clean software GL/X11 startup and locale-independent floating-point G-code output even on headless servers or Wayland desktops.
   - Because pure CLI mode in `V7.2.0.5226` omits OpenGL preview thumbnails, the script verifies whether `96×96` and `300×300` PNG blocks are present and, if omitted, renders crisp supersampled isometric `#56DF3D` PNG thumbnails straight from Creality Print's own arranged `.3mf` world transforms (cross-checked to `< 1.5 mm` against the `.gcode` `MINX..MAXZ` header) and embeds them cleanly into both `.gcode` and `.3mf`.
3. **Flatten JSON preset `inherits` chains + `0.003 mm` OCCT B-Rep STEP tessellation + `G2/G3` arc fitting:**
   - Creality Print's `--load-settings` and `--load-filaments` CLI flags expect flattened JSON files rather than resolving `"inherits"` parent chains automatically (`fdm_machine_common` → `fdm_creality_common` → `Creality K2 Plus 0.4 nozzle`, `fdm_process_common` → `fdm_process_creality_common` → `0.20mm Standard @Creality K2 Plus 0.4 nozzle`, `fdm_filament_petg` → `CR-PETG @Creality K2 Plus 0.4 nozzle`). Flattening the chains before applying overrides (`enable_support = 0`, `layer_height = 0.2`, `wall_loops = 3/4`, `top_shell_layers = 5`, `bottom_shell_layers = 4`, `20%` gyroid, `no_brim`, `enable_arc_fitting = 1`, `Textured PEI Plate`) matches GUI-sliced G-code key-for-key.
   - Because `CrealityPrint` CLI accepts mesh files (`.stl`/`.3mf`) rather than raw `.step` arguments, the script tessellates all 20 native AP214 `.step` files with FreeCAD/OpenCASCADE (`LinearDeflection = 0.003 mm`, `AngularDeflection = 0.1 rad`, `Relative = False`), preserving exact `ZMin = 0.000 mm` orientation and multi-solid layouts (keeping both halves of `fsr400b_silicone_mold.step` side-by-side at `Z = 0.000 mm` without stacking). Passing `--clone-objects ... --arrange 1 --orient 0 --slice 0 --export-3mf ...` with `enable_arc_fitting = 1` reconstructs smooth native `G2/G3` circular arcs directly into the K2 Plus G-code.

#### One-Command Reproduction

> **Prerequisites (Linux `x86_64`):** `CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage`, FreeCAD Python bindings or `freecadcmd` *(or pass `--use-stl-fallback` to slice the audited companion `.stl` files)*, `xvfb-run`, Python 3 with `numpy`, `pillow`, and `matplotlib` *(optional `gcc` accelerates 3MF thumbnail rasterization)*.

```bash
# 1. Slice all 7 K2 Plus PETG plates from native .step, verify 7/7, render contact sheets,
#    and copy + SHA-256 verify + sync directly to a mounted USB stick (existing USB files untouched):
python3 hardware/mechanical/scripts/slice_k2plus.py \
  --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
  --out-dir ./k2plus_petg_plates \
  --usb-dir /run/media/$USER/<USB_LABEL>

# 2. Slice a subset of plates (e.g., benchtop-only Plates 01, 02a, 03):
python3 hardware/mechanical/scripts/slice_k2plus.py \
  --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
  --plates 01,02a,03 \
  --out-dir ./k2plus_petg_plates

# 3. Audit an existing directory of generated K2 Plus .gcode plates (read-only verification):
python3 hardware/mechanical/scripts/slice_k2plus.py \
  --verify-only ./k2plus_petg_plates
```

#### What the Automated G-Code Verifier Checks Before Touching the USB Stick

Before copying a single byte to `--usb-dir`, [`scripts/slice_k2plus.py`](scripts/slice_k2plus.py) asserts **every** check below on every plate (`7 / 7 PASS`):

- **Slicer & Profile Identity:** `; generated by Creality_Print V7.2...`, `printer_model = Creality K2 Plus`, `printer_settings_id = Creality K2 Plus 0.4 nozzle`, `nozzle_diameter = 0.4`, `filament_type = PETG`, `CR-PETG @Creality K2 Plus 0.4 nozzle`, `curr_bed_type = Textured PEI Plate`.
- **Thermal & Klipper Safety:** `nozzle_temperature = 240`, `textured_plate_temp = 70`, `chamber_temperature = 35` (`240 / 70 / 35 °C`), `START_PRINT EXTRUDER_TEMP=240 BED_TEMP=70` and `END_PRINT` present.
- **Zero Supports & Structural Process:** `enable_support = 0` **and** `0` `;TYPE:Support` toolpath lines across the entire G-code, `layer_height = 0.2`, `wall_loops = 3` or `4`, `top_shell_layers = 5`, `bottom_shell_layers = 4`, `sparse_infill_density = 20%`, `sparse_infill_pattern = gyroid`, `brim_type = no_brim`, `enable_arc_fitting = 1` (verified active `G2/G3` arc moves).
- **Bed Bounds & Zero Overlap:** `MINZ = 0.00 mm`, header bounds and actual parsed `G1/G2/G3` extrusion XY coordinates strictly inside `[0, 350] mm` (with `≥ 5 mm` edge clearance), exact `EXCLUDE_OBJECT_DEFINE` piece count per plate (`7, 3, 3, 10, 19, 1, 1`), and **`0` pairwise 2D SAT polygon overlaps**.
- **Embedded Thumbnails & Atomic USB Integrity:** Decodes and dimension-checks both `96×96` and `300×300` embedded PNG blocks (validating base64 lengths & PNG headers), then copies verified `.gcode` plates + `PICKER_PLATES_README.txt` to `--usb-dir` without modifying or deleting any pre-existing USB files, verifies 1:1 `sha256sum` match on every copied file, and flushes with `os.sync()`.

#### Visual Verification Contact Sheets (All 7 Plates — `7 / 7 PASS`)

![Creality K2 Plus 7-plate decoded 300x300 G-code thumbnail contact sheet](media/k2plus_7plates_contact_sheet.png)

![Creality K2 Plus 7-plate parsed G-code extrusion toolpaths and EXCLUDE_OBJECT footprints](media/k2plus_7plates_bed_toolpaths.png)

---

## Filament & Weekend Time Summary

Times show **PrusaSlicer 2.9.6 conservative baseline** (`25 mm/s` PETG / `20 mm/s` TPU external perimeters, `1250 / 800 mm/s²` accel) alongside realistic **modern input-shaper** speed (`~2.8×` faster on Prusa MK4 / Bambu P1·X1·A1 / Voron / Klipper).

| Batch / Scope | Material | Piece Count | Total Mass | Conservative Time | Modern Printer (~2.8×) |
|---|---|---:|---:|---:|---:|
| **Batch 1 — TPU Core** (`3×` std + `1×` mirror fingertip sleeves) | **TPU `85A–95A`** | `4` | **`17.31 g`** | `2h 31m` | `~55 min` |
| *Batch 1 — TPU Full (+1 spare each sleeve + `4×` Part A pucks)* | **TPU `85A–95A`** | `10` | **`26.68 g`** | `3h 55m` | `~1h 25m` |
| **Batch 2A — Hand & FSR Core** (1 saddle + **both** `25°`/`45°` cams + `6×` shims) | **PETG** (`3p / 20%`) | `9` | **`35.11 g`**¹ | `4h 30m` | `~1h 35m` |
| **Batch 2B — Camera Mast Core** (fit gauge + base + coupler + `48.4°` head + `4×` clips) | **PETG** (`4p / 25%`) | `8` | **`126.60 g`** | `10h 53m` | `~3h 55m` |
| **Batch 2C — Rover Cage Core** (Config A: `2` decks + `4` feet + `4` tops + `6` clevises) | **PETG** (`4p / 25%`) | `16` | **`627.65 g`** | `50h 21m` | `~18h 00m` |
| **GRAND TOTAL — Core Build (Both `25°`+`45°` Cams)** | **TPU + PETG** | **`37`** | **`17.31 g` TPU + `789.36 g` PETG** | **`68h 16m`** | **`~24h 25m`** |
| *GRAND TOTAL — Everything (+ TPU spares/pucks, mold, spigot, tilt clevis, 4 brace clips)* | **TPU + PETG** | `51` | `26.68 g` TPU + `878.82 g` PETG | `77h 15m` | `~27h 35m` |
| *Benchtop-Only Subset (Hand + Mast, skip Rover Cage)* | **TPU + PETG** | `21` | `17.31 g` TPU + `161.71 g` PETG | `17h 55m` | `~6h 25m` |

¹ `35.11 g` with `fsr_saddle_original.step` (`17.2 mm` wrist); `34.96 g` with `fsr_saddle_enhanced.step` (`22.2 mm` wrist).

---

## 3 Quick Checks Before Hitting Print

### 1. Measure Your Amazing Hand Wrist Interface (Pick One Saddle)
Measure the wrist interface thickness along the arm axis before slicing the dorsal saddle:
- **`17.2 mm` deep (Original Amazing Hand, SCS0009)** → print [`hand_saddle/fsr_saddle_original.step`](hand_saddle/fsr_saddle_original.step) (`22.63 g`, `3h 06m`)
- **`22.2 mm` deep (Amazing Hand Enhanced, STS3032)** → print [`hand_saddle/fsr_saddle_enhanced.step`](hand_saddle/fsr_saddle_enhanced.step) (`22.48 g`, `3h 05m`)
- *Fingertip sleeves are identical across both!* Verified directly on Pollen Robotics' `AmazingHand` (`3e82410`) and `AmazingHand-Enhanced` (`31bfc54`) CAD & MuJoCo assemblies: all 4 fingers (`Thumb / Index / Middle / Ring`) share the exact same X-symmetric `Distal_Shell` and `Distal` bone.

### 2. Hand-Eye Camera Angle (`25°` vs `45°`) — Print Both!
- [`camera_bracket_32mm_25deg.step`](hand_saddle/camera_bracket_32mm_25deg.step) (`5.99 g`, `39m 43s`) — wider approach view ahead of open fingers.
- [`camera_bracket_32mm_45deg.step`](hand_saddle/camera_bracket_32mm_45deg.step) (`6.13 g`, `40m 42s`) — steeper close-grasp view keeping fingertips framed through half-closure.
- Both bolt to the exact same `C1/C2` `M3` inserts and take only `12.1 g` / `~30 min` modern combined, so printing both lets you A/B test on the bench.

### 3. Printer Bed Size & Carbon-Tube Fit Test
- **Print [`camera_mast/cf_mast_fit_gauge.step`](camera_mast/cf_mast_fit_gauge.step) FIRST** (`10.85 g`, `~15–20 min` on a modern printer) and slide your real `Ø 14 × 12 mm` 3K carbon-fiber tubes through the `+05 / +15 / +25 / +35` bores before running the large cage/mast plates. Nominal clamps use `+0.20 mm` (`Ø 14.20 mm`).
- **Bed fit across all 23 `.step` parts:**
  - **`350 × 350 mm`** (**Creality K2 Plus** target baseline), **`250 × 210 mm`** (Prusa MK3/MK4), **`256 × 256 mm`** (Bambu P1/X1/A1), **`235 × 235 mm`** (Ender-3 physical bed): **ALL `23 / 23` `.step` parts fit** straight on the bed with zero splitting (on the Creality K2 Plus, the full rover cage fits across just 2 plates `4a + 4b` with `≥ 32.5 mm` edge clearance; `3` plates on `250 × 210 mm`).
  - **Strict `220 × 220 mm` bed:** **`22 / 23` `.step` parts fit.** `cage_top_deck.step` (`220.0 × 190.0 × 38.0 mm`) fits at `0°` with **Skirt OFF**; **`cage_bottom_deck.step` (`224.0 × 160.0 × 6.0 mm`)** is `4.0 mm` wider than `220 mm` due to its front/rear `ESP32-CAM` tabs (needs `≥ 225 mm` bed, or shorten the tabs by `2.5 mm`/end in `rover_cage/src/params.py`).
  - **`180 × 180 mm` mini bed:** **`21 / 23` `.step` parts fit** (everything except `cage_top_deck.step` and `cage_bottom_deck.step`).

---

## Copy-Paste Slicer Settings

Every `.step` is pre-oriented with **`ZMin = 0.000 mm`** and **Supports OFF**. Drag directly into **Creality Print 7.2 / PrusaSlicer / Bambu Studio / OrcaSlicer** (keep **Arc Fitting** on where supported).

### Batch 1 — Soft TPU `85A–95A` (Fingertip Sleeves & Dome Pucks)
> **Dry your TPU first!** Bake at `50 °C` for `4 h` before printing to prevent stringing inside the `Ø 4.40 mm` concentric actuator boss relief. On smooth PEI sheets, apply a thin layer of PVA glue stick as a **release agent** (textured PEI releases cleanly).

```ini
Nozzle:                 0.4 mm
Layer height:           0.20 mm (first layer 0.20 mm)
Perimeters / walls:     2–3 (verified at 3 perimeters)
Top / bottom layers:    4 top / 4 bottom
Infill:                 15–20% Gyroid (verified at 20%)
Supports:               OFF (0.0 mm² overhang > 45°)
Brim:                   OFF (skirt 1 loop only)
Temperatures:           225 °C nozzle / 50 °C bed (check spool label)
Print speed:            20–30 mm/s (20 mm/s outer wall, 25 mm/s inner, 15 mm/s first layer)
Retraction:             Low or zero — 0.4–0.8 mm @ 20 mm/s direct-drive (0 mm for ultra-soft 85A/Bowden)
Part cooling fan:       50–80% after layer 2
```

### Batch 2 — Rigid PETG (Hand Saddle, Brackets, Shims, Mast & Rover Cage)

```ini
Nozzle:                 0.4 mm
Layer height:           0.20 mm (first layer 0.20 mm)
Perimeters / walls:     3 perimeters (Hand Saddle, Brackets, Shims, Mold)
                        4 perimeters (Rover Cage & Camera Mast — makes 3.2–3.6 mm CF clamp sleeves 100% solid hoop rings!)
Top / bottom layers:    5 top / 4 bottom
Infill:                 20% Gyroid (Hand & FSR) / 25% Gyroid (Rover Cage & Camera Mast)
Supports:               OFF for every part! (Optional: automatic support on 45° camera bracket adds +0.2 g for extra-clean base underside)
Brim:                   OFF (optional 5 mm brim on tall narrow cf_mast_coupler.step if bed adhesion is marginal)
Temperatures:           240 °C nozzle / 70 °C Textured PEI Plate (Creality K2 Plus CR-PETG baseline; up to 80–85 °C on open-frame printers — check spool label)
Cooling:                30–50% normal, 70–100% bridges
```

---

## Batch 1: TPU `85A–95A` Print Manifest

### Amazing Hand 4-Finger Routing Assignment (Right Hand)
`Distal_Shell` is identical and `X`-symmetric (`≤ 0.005 mm`) on all 4 fingers. Mixing **Standard (`+X` right-exit)** and **Mirrored (`-X` left-exit)** sleeves keeps **every outer flank (`Thumb`, `Index`, `Ring`)** carrying its flex-tail fairing outward and leaves the **Index–Middle pinch gap 100% clear of wires and pin bays**:

| Finger | Saddle Jack | Sleeve STEP | Exit Side |
|---|---|---|---|
| **`F1` Thumb** | `J1` (left-rear thumb arm) | [`fingertip_fsr_sleeve.step`](fsr_fingertip_puck/fingertip_fsr_sleeve.step) (`+X`) | Outer radial-dorsal (`7.1 mm` closer to thumb arm, away from palm) |
| **`F2` Index** | `J2` (left-front) | [`fingertip_fsr_sleeve_mirror.step`](fsr_fingertip_puck/fingertip_fsr_sleeve_mirror.step) (`-X`) | Outer radial left (away from Middle, straight to `J2`) |
| **`F3` Middle** | `J3` (right-front) | [`fingertip_fsr_sleeve.step`](fsr_fingertip_puck/fingertip_fsr_sleeve.step) (`+X`) | Right flank toward `J3` (smooth blank wall faces Index) |
| **`F4` Ring** | `J4` (right-rear) | [`fingertip_fsr_sleeve.step`](fsr_fingertip_puck/fingertip_fsr_sleeve.step) (`+X`) | Outer ulnar right straight to `J4` (smooth blank wall faces Middle) |

*(For a **Left Amazing Hand**, invert sleeve counts: `3×` mirrored + `1×` standard.)*

### TPU Parts Table

| Priority | Native STEP File | Qty | Size `X×Y×Z` (`mm`) | Unit Mass & Time | Total Mass & Time | Notes |
|---|---|---:|---|---:|---:|---|
| **MUST-PRINT CORE** | [`fsr_fingertip_puck/fingertip_fsr_sleeve.step`](fsr_fingertip_puck/fingertip_fsr_sleeve.step) | **3** *(+1 spare)* | `26.8 × 27.4 × 30.8` | `4.33 g` · `37m 35s` | **`12.99 g` · `1h 53m`** | `+X` right-exit tip-down (`F1` Thumb, `F3` Middle, `F4` Ring) |
| **MUST-PRINT CORE** | [`fsr_fingertip_puck/fingertip_fsr_sleeve_mirror.step`](fsr_fingertip_puck/fingertip_fsr_sleeve_mirror.step) | **1** *(+1 spare)* | `26.8 × 27.4 × 30.8` | `4.32 g` · `38m 27s` | **`4.32 g` · `38m 27s`** | `-X` left-exit tip-down (`F2` Index on Right Hand) |
| *Optional retrofit* | [`fsr_fingertip_puck/fsr400b_dome_puck.step`](fsr_fingertip_puck/fsr400b_dome_puck.step) | *4* | `9.0 × 9.0 × 3.5` | `0.18 g` · `2m 5s` | *`0.72 g` · `8m 20s`* | Standalone Part A puck (only if skipping slip-on sleeves; rotate `180°` for `-X`) |

---

## Batch 2: PETG Print Manifest

### 2A. Hand Saddle & FSR Tactile Parts (`3` perimeters, `20%` gyroid, Supports OFF)

| Priority | Native STEP File | Qty | Size `X×Y×Z` (`mm`) | Unit Mass & Time | Total Mass & Time | Notes |
|---|---|---:|---|---:|---:|---|
| **MUST-PRINT CORE** | [`fsr_fingertip_puck/fsr400b_backing_shim.step`](fsr_fingertip_puck/fsr400b_backing_shim.step) | **4** *(print **6**)* | `8.4 × 8.4 × 1.3` | `0.06 g` · `42s` | **`0.36 g` · `4m 12s`** *(6×)* | Contoured flat pedestal for all 4 fingers (`X`-symmetric; tiny — print 2 spares!) |
| **PICK ONE (17.2 mm)** | [`hand_saddle/fsr_saddle_original.step`](hand_saddle/fsr_saddle_original.step) | **1** | `78.7 × 99.5 × 60.0` | `22.63 g` · `3h 06m` | **`22.63 g` · `3h 06m`** | **Original** Amazing Hand (`17.2 mm` wrist) + `STM32G431` Rev-B2 PCB |
| **PICK ONE (22.2 mm)** | [`hand_saddle/fsr_saddle_enhanced.step`](hand_saddle/fsr_saddle_enhanced.step) | **1** | `79.2 × 99.5 × 60.0` | `22.48 g` · `3h 05m` | **`22.48 g` · `3h 05m`** | **Enhanced** Amazing Hand (`22.2 mm` wrist) + `STM32G431` Rev-B2 PCB |
| **PICK ONE / BOTH** | [`hand_saddle/camera_bracket_32mm_25deg.step`](hand_saddle/camera_bracket_32mm_25deg.step) | **1** | `33.0 × 42.9 × 22.9` | `5.99 g` · `39m 43s` | **`5.99 g` · `39m 43s`** | `32 × 32 mm` hand-eye camera, `25°` approach view |
| **PICK ONE / BOTH** | [`hand_saddle/camera_bracket_32mm_45deg.step`](hand_saddle/camera_bracket_32mm_45deg.step) | **1** | `33.0 × 48.3 × 19.7` | `6.13 g` · `40m 42s` | **`6.13 g` · `40m 42s`** | `32 × 32 mm` hand-eye camera, `45°` close grasp view (K1-trimmed `3.0 mm` clear) |
| *Optional silicone cast* | [`fsr_fingertip_puck/fsr400b_silicone_mold.step`](fsr_fingertip_puck/fsr400b_silicone_mold.step) | *1* | `46.0 × 50.0 × 9.2` | `9.42 g` · `50m 26s` | *`9.42 g` · `50m 26s`* | 2-piece cavity+lid mold plate for ultra-soft `Shore 00-30 / 10A` cast silicone pucks |

### 2B. Overhead Carbon-Fiber Camera Mast (`4` perimeters, `25%` gyroid, Supports OFF)

| Priority | Native STEP File | Qty | Size `X×Y×Z` (`mm`) | Unit Mass & Time | Total Mass & Time | Notes |
|---|---|---:|---|---:|---:|---|
| **PRINT FIRST!** | [`camera_mast/cf_mast_fit_gauge.step`](camera_mast/cf_mast_fit_gauge.step) | **1** | `116.0 × 24.0 × 11.0` | `10.85 g` · `1h 06m` | **`10.85 g` · `1h 06m`** | Test real `14 × 12 mm` CF tubes first (`~15–20 min` modern)! |
| **MUST-PRINT CORE** | [`camera_mast/cf_mast_base.step`](camera_mast/cf_mast_base.step) | **1** | `62.0 × 62.0 × 58.0` | `39.94 g` · `3h 25m` | **`39.94 g` · `3h 25m`** | Bolts coaxially onto `cage_bottom_deck` or workbench (`44 × 44 mm` M4) |
| **MUST-PRINT CORE** | [`camera_mast/cf_mast_coupler.step`](camera_mast/cf_mast_coupler.step) | **1** *(2 for 3-tube)* | `29.8 × 20.6 × 84.0` | `29.31 g` · `2h 22m` | **`29.31 g` · `2h 22m`** | Dual-pinch inline joiner for 2-tube (`1,012 mm`) mast |
| **PICK ONE (Fixed)** | [`camera_mast/cf_mast_camera_head.step`](camera_mast/cf_mast_camera_head.step) | **1** | `75.0 × 38.0 × 40.0` | `36.78 g` · `2h 57m` | **`36.78 g` · `2h 57m`** | Rigid zero-droop `48.4°` simulator-matched head (`1/4"-20` + `27 mm` M2) |
| **MUST-PRINT CORE** | [`camera_mast/cf_mast_cable_clip.step`](camera_mast/cf_mast_cable_clip.step) | **4** | `26.5 × 18.9 × 12.0` | `2.43 g` · `16m 08s` | **`9.72 g` · `1h 05m`** | Snap-on `Ø 14 mm` USB cable clips along the mast |
| *Optional alt head* | [`camera_mast/cf_mast_camera_tilt_clamp.step`](camera_mast/cf_mast_camera_tilt_clamp.step) | *1* | `56.1 × 23.0 × 36.0` | `23.82 g` · `1h 59m` | *`23.82 g` · `1h 59m`* | Adjustable `0°–60°` dual-M3 tilt clevis clamp (ideal for `0°` PIXY 2K gimbal) |
| *Optional alt head* | [`camera_mast/cf_mast_camera_tilt_plate.step`](camera_mast/cf_mast_camera_tilt_plate.step) | *1* | `55.0 × 38.0 × 31.3` | `11.87 g` · `1h 08m` | *`11.87 g` · `1h 08m`* | Matching camera plate for `cf_mast_camera_tilt_clamp.step` |
| *Optional stiffener* | [`camera_mast/cf_mast_spigot.step`](camera_mast/cf_mast_spigot.step) | *1* | `64.0 × 11.6 × 9.8` | `6.07 g` · `26m 11s` | *`6.07 g` · `26m 11s`* | Horizontal cross-ply internal tube core inside coupler |

### 2C. 3K Carbon-Fiber Elevated Rover Cage (`4` perimeters, `25%` gyroid, Supports OFF)

| Priority | Native STEP File | Qty | Size `X×Y×Z` (`mm`) | Unit Mass & Time | Total Mass & Time | Bed Fit & Notes |
|---|---|---:|---|---:|---:|---|
| **MUST-PRINT CORE** | [`rover_cage/cage_top_deck.step`](rover_cage/cage_top_deck.step) | **1** | `220.0 × 190.0 × 38.0` | `209.13 g` · `15h 40m` | **`209.13 g` · `15h 40m`** | `250×210` YES · `220×220` YES (`skirt=0`). Already inverted (`Z=0` PEI top)! |
| **MUST-PRINT CORE** | [`rover_cage/cage_bottom_deck.step`](rover_cage/cage_bottom_deck.step) | **1** | `224.0 × 160.0 × 6.0` | `131.98 g` · `10h 06m` | **`131.98 g` · `10h 06m`** | **`250×210` / `235×235` / `256×256` YES · strict `220×220` NO (`+4 mm` tabs)** |
| **MUST-PRINT CORE** | [`rover_cage/cage_corner_foot.step`](rover_cage/cage_corner_foot.step) | **4** | `45.5 × 45.5 × 46.0` | `26.94 g` · `2h 13m` | **`107.76 g` · `8h 52m`** | `+45°` symmetric — 1 STEP fits all 4 corners! |
| **MUST-PRINT CORE** | [`rover_cage/cage_corner_top.step`](rover_cage/cage_corner_top.step) | **4** | `45.5 × 45.5 × 44.0` | `26.20 g` · `2h 11m` | **`104.80 g` · `8h 42m`** | Already inverted with upward captive DIN 934 M3 hex traps |
| **MUST-PRINT CORE** | [`rover_cage/cage_tube_clevis.step`](rover_cage/cage_tube_clevis.step) | **6** *(4 for Config B)* | `29.8 × 20.6 × 45.0` | `12.33 g` · `1h 10m` | **`73.98 g` · `7h 02m`** | Axial CF strut clevises (`2×` per diagonal tube; `6×` = 3-diagonal Config A) |
| *Optional extra bracing* | [`rover_cage/cage_diag_brace_clip.step`](rover_cage/cage_diag_brace_clip.step) | *2–4* | `42.0 × 20.6 × 22.0` | `9.57 g` · `47m 41s` | *`38.28 g` · `3h 11m`* *(4×)* | Mid-pillar clamp-on clevis lug for paracord / M3-rod X-ties |

---

## Suggested Weekend Print Queue (Modern MK4 / Bambu / Klipper Schedule)

1. **Friday Evening (Warm-up & Calibration — ~2.5 h PETG):**
   - **Plate 1:** `cf_mast_fit_gauge.step` (`~18 min`) — test-fit your `14 × 12 mm` carbon tubes immediately!
   - **Plate 2:** Chosen `fsr_saddle_*.step` + both `camera_bracket_32mm_25deg.step` & `45deg.step` + `6× fsr400b_backing_shim.step` (`35.1 g`, `~1h 35m`).
2. **Friday Overnight (PETG — ~5.5 h):**
   - **Plate 3:** `cage_top_deck.step` (`209.1 g`, `~5h 35m`).
3. **Saturday Morning (Quick Spool Swap → TPU `85A–95A` — ~1.5 h):**
   - **Plate 4 (TPU):** `3× fingertip_fsr_sleeve.step` + `1× fingertip_fsr_sleeve_mirror.step` (+ optional `1×` spare each + `4× fsr400b_dome_puck.step`: `17.3–26.7 g`, `~55 min – 1h 25m`).
4. **Saturday Afternoon (Back to PETG — ~4 h):**
   - **Plate 5:** Camera mast core (`cf_mast_base.step` + `cf_mast_coupler.step` + `cf_mast_camera_head.step` + `4× cf_mast_cable_clip.step`, `115.8 g`, `~3h 35m`).
5. **Saturday Overnight (PETG — ~8.8 h):**
   - **Plate 6:** All `14` Rover Cage nodes (`4× cage_corner_foot.step` + `4× cage_corner_top.step` + `6× cage_tube_clevis.step`, `286.5 g`, `~8h 45m` — fits on one `250 × 210 mm` bed!).
6. **Sunday Morning (PETG — ~3.6 h):**
   - **Plate 7:** `cage_bottom_deck.step` (`132.0 g`, `~3h 35m`) — plus any optional extras (tilt clevis, silicone mold, brace clips, spigot).

---

## Complete Automated 23 / 23 Native STEP Verification Table

Audited directly across all 4 kits using **FreeCAD 1.1.4 (`freecadcmd`)** (`shape.isValid()`, `len(shape.Solids)`, `optimalBoundingBox().ZMin`) + **PrusaSlicer 2.9.6 native STEP slicing** (`--info` + `--export-gcode --no-support-material`, kit-specific TPU/PETG profiles; companion `.stl` fallbacks also `23/23` watertight with `0` repaired facets):

| # | Kit | Native STEP | Profile | Size `X×Y×Z` (`mm`) | `ZMin` | B-Rep Valid / Solids / Manifold | Overhang `> 45°` | Mass (`g`) | Time (Conserv.) | `220×220` | `250×210` | Verdict |
|---:|---|---|---|---|---:|---|---:|---:|---:|---|---|---|
| 1 | `fsr_fingertip_puck` | [`fingertip_fsr_sleeve.step`](fsr_fingertip_puck/fingertip_fsr_sleeve.step) | TPU | `26.8×27.4×30.8` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `4.33` | `37m 35s` | Yes | Yes | **PASS** |
| 2 | `fsr_fingertip_puck` | [`fingertip_fsr_sleeve_mirror.step`](fsr_fingertip_puck/fingertip_fsr_sleeve_mirror.step) | TPU | `26.8×27.4×30.8` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `4.32` | `38m 27s` | Yes | Yes | **PASS** |
| 3 | `fsr_fingertip_puck` | [`fsr400b_dome_puck.step`](fsr_fingertip_puck/fsr400b_dome_puck.step) | TPU | `9.0×9.0×3.5` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `0.18` | `2m 05s` | Yes | Yes | **PASS** |
| 4 | `fsr_fingertip_puck` | [`fsr400b_backing_shim.step`](fsr_fingertip_puck/fsr400b_backing_shim.step) | PETG 3p | `8.4×8.4×1.3` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `0.06` | `42s` | Yes | Yes | **PASS** |
| 5 | `fsr_fingertip_puck` | [`fsr400b_silicone_mold.step`](fsr_fingertip_puck/fsr400b_silicone_mold.step) | PETG 3p | `46.0×50.0×9.2` | `0.000` | Valid / `2`⁵ / Yes (`0` err) | `0.0 mm²` | `9.42` | `50m 26s` | Yes | Yes | **PASS** |
| 6 | `hand_saddle` | [`fsr_saddle_original.step`](hand_saddle/fsr_saddle_original.step) | PETG 3p | `78.7×99.5×60.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `22.63` | `3h 06m 08s` | Yes | Yes | **PASS** |
| 7 | `hand_saddle` | [`fsr_saddle_enhanced.step`](hand_saddle/fsr_saddle_enhanced.step) | PETG 3p | `79.2×99.5×60.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `22.48` | `3h 04m 48s` | Yes | Yes | **PASS** |
| 8 | `hand_saddle` | [`camera_bracket_32mm_25deg.step`](hand_saddle/camera_bracket_32mm_25deg.step) | PETG 3p | `33.0×42.9×22.9` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `5.99` | `39m 43s` | Yes | Yes | **PASS** |
| 9 | `hand_saddle` | [`camera_bracket_32mm_45deg.step`](hand_saddle/camera_bracket_32mm_45deg.step) | PETG 3p | `33.0×48.3×19.7` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `6.13` | `40m 42s` | Yes | Yes | **PASS** |
| 10 | `camera_mast` | [`cf_mast_fit_gauge.step`](camera_mast/cf_mast_fit_gauge.step) | PETG 4p | `116.0×24.0×11.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `10.85` | `1h 05m 49s` | Yes | Yes | **PASS** |
| 11 | `camera_mast` | [`cf_mast_base.step`](camera_mast/cf_mast_base.step) | PETG 4p | `62.0×62.0×58.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `39.94` | `3h 24m 38s` | Yes | Yes | **PASS** |
| 12 | `camera_mast` | [`cf_mast_coupler.step`](camera_mast/cf_mast_coupler.step) | PETG 4p | `29.8×20.6×84.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `29.31` | `2h 21m 42s` | Yes | Yes | **PASS** |
| 13 | `camera_mast` | [`cf_mast_spigot.step`](camera_mast/cf_mast_spigot.step) | PETG 4p | `64.0×11.6×9.8` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `6.07` | `26m 11s` | Yes | Yes | **PASS** |
| 14 | `camera_mast` | [`cf_mast_camera_head.step`](camera_mast/cf_mast_camera_head.step) | PETG 4p | `75.0×38.0×40.0` | `0.000` | Valid / `1` / Yes (`0` err) | `14.1 mm²`¹ | `36.78` | `2h 57m 14s` | Yes | Yes | **PASS** |
| 15 | `camera_mast` | [`cf_mast_camera_tilt_clamp.step`](camera_mast/cf_mast_camera_tilt_clamp.step) | PETG 4p | `56.1×23.0×36.0` | `0.000` | Valid / `1` / Yes (`0` err) | `88.1 mm²`² | `23.82` | `1h 59m 22s` | Yes | Yes | **PASS** |
| 16 | `camera_mast` | [`cf_mast_camera_tilt_plate.step`](camera_mast/cf_mast_camera_tilt_plate.step) | PETG 4p | `55.0×38.0×31.3` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `11.87` | `1h 08m 15s` | Yes | Yes | **PASS** |
| 17 | `camera_mast` | [`cf_mast_cable_clip.step`](camera_mast/cf_mast_cable_clip.step) | PETG 4p | `26.5×18.9×12.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `2.43` | `16m 08s` | Yes | Yes | **PASS** |
| 18 | `rover_cage` | [`cage_top_deck.step`](rover_cage/cage_top_deck.step) | PETG 4p | `220.0×190.0×38.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `209.13` | `15h 39m 32s` | Yes³ | Yes | **PASS** |
| 19 | `rover_cage` | [`cage_bottom_deck.step`](rover_cage/cage_bottom_deck.step) | PETG 4p | `224.0×160.0×6.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `131.98` | `10h 06m 08s` | **No**⁴ | Yes | **PASS** |
| 20 | `rover_cage` | [`cage_corner_foot.step`](rover_cage/cage_corner_foot.step) | PETG 4p | `45.5×45.5×46.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `26.94` | `2h 12m 57s` | Yes | Yes | **PASS** |
| 21 | `rover_cage` | [`cage_corner_top.step`](rover_cage/cage_corner_top.step) | PETG 4p | `45.5×45.5×44.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `26.20` | `2h 10m 32s` | Yes | Yes | **PASS** |
| 22 | `rover_cage` | [`cage_tube_clevis.step`](rover_cage/cage_tube_clevis.step) | PETG 4p | `29.8×20.6×45.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `12.33` | `1h 10m 15s` | Yes | Yes | **PASS** |
| 23 | `rover_cage` | [`cage_diag_brace_clip.step`](rover_cage/cage_diag_brace_clip.step) | PETG 4p | `42.0×20.6×22.0` | `0.000` | Valid / `1` / Yes (`0` err) | `0.0 mm²` | `9.57` | `47m 41s` | Yes | Yes | **PASS** |

¹ `Ø 1.8 mm` self-tapping M2 camera pilot hole rims on the `48.4°` face (prints cleanly with supports OFF).
² `3.5 mm`-wide curved M3 arc-lock slot ceiling (prints as a short self-supporting bridge with supports OFF).
³ Fits a `220 × 220 mm` bed at `0°` with **Skirt OFF**; generous margin on `235×235`, `250×210`, and `256×256 mm` beds.
⁴ Exceeds a strict `220 × 220 mm` bed by `4.0 mm` along X due to front/rear `ESP32-CAM` tabs; fits `235×235`, `250×210`, `256×256`, and `350×350 mm` beds straight.
⁵ 2-piece side-by-side mold (cavity base plate + top lid plate, both valid B-Rep solids resting flat at `ZMin = 0.000 mm`).
