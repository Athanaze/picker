# Simulator-Exact TPU Christmas-Tree Harvestable Raspberries

Six distinct 3D-printable (`CR-TPU`, `0.4 mm` nozzle, **zero supports**) harvestable raspberries built directly from the **exact procedural 62-drupelet geometry and biomechanics in [`simulator/src/plants/RaspberryFruit.ts`](../../../simulator/src/plants/RaspberryFruit.ts)** (`variantIndex = 0, 1, 2`), fitted with a compact 5-sepal calyx, compliant pedicel neck, and an **upright wishbone TPU branch snap-hook** calibrated to match real natural detachment forces (`~0.6 N`, `~1.3 N`, `~2.7 N`) on artificial Christmas tree branches (`Ø 1.8–4.5 mm` wire / needle twigs).

<p align="center">
  <img src="media/tpu_berries_lineup.png" width="49%" alt="All 6 simulator-exact TPU Christmas-tree raspberries showing variants 0/1/2 and tactile 1/2/3 pip hook resistance markings.">
  <img src="media/tpu_berries_cutaway_and_branch.png" width="49%" alt="Cross-section showing hollow simulator interior cavity with Z=0 breather vent and 42-degree conical crown roof (left), plus berries clipped onto a Christmas-tree branch twig (right).">
</p>

## Why Each Engineering Choice Matters

1. **Hollow Simulator Cavity + Bottom Breather Port (`Ø 2.6 mm`):** Preserves the exact conical interior pocket (`r = 4.65 mm` max) while adding a `Ø 2.6 mm` vent through the bed contact pad and a `42°` conical internal dome roof (`0.000 mm²` overhang on stem/hook/cavity). When gripped by the **SO-101** or **Amazing Hand**, the hollow drupelet wall dimples inward effortlessly into the vented chamber and rebounds cleanly.
2. **Compliant Wishbone Branch Snap-Hook (`Zero Floating Overhangs`):** Growing symmetrically upward from the flexible TPU pedicel, both arms form a **`4.6 × 5.4 mm`** teardrop branch pocket topped by a calibrated pinch throat and V-entry funnel (`32°` underside release cam):
   - **Attaching:** Press the top V-funnel over any Christmas tree wire twig; both TPU arms spread and snap shut.
   - **Picking:** Pulling downward (`-Z`) wedges the twig symmetrically out through the `32°` release cams at calibrated peel resistance without jerking or damaging the tree branch.
3. **Slicing Strategy (`CR-TPU @Creality K2 Plus 0.4 nozzle`):**
   - **`0.16 mm` layers** (`0.20 mm` 1st layer) for smooth round `~5 mm` drupelets and clean tiny curved overhangs (`0` supports).
   - **`2` walls** (`~0.84 mm` skin) + **`8%` Gyroid infill** (`4` top / `3` bottom shells): keeps the hollow berry shell soft and compliant under `1–3 N` robot finger pinch, while making the narrow `2.15–3.20 mm` wishbone hook arms solid concentric TPU perimeters for repeatable release force.
   - **`4 mm` outer brim (`0.15 mm` gap)** around each `~6 mm` bottom contact ring keeps tall stems stable on `40 °C` Textured PEI and peels off cleanly by hand.

## 6-Berry Calibrated Set (`picker_07_tpu_christmas_raspberries_TPU.gcode`)

| File (`.stl`) | Sim Variant | Scale | Berry Ø (mm) | Size `X×Y×Z` (mm) | Pip Mark | Hook Arm / Throat | Calibrated Pull Force | Demo Role |
|---|---|---:|---:|---|---:|---|---:|---|
| `berry_01_ripe_v0.stl` | `v0` | `1.02×` | `21.1` | `20.3 × 20.8 × 36.4` | **1 pip** | `2.15 mm` / `1.60 mm` | **`0.60 N`** (`~62 gf`) | Standard ripe berry |
| `berry_02_ripe_v1.stl` | `v1` | `1.08×` | `22.7` | `22.0 × 21.6 × 37.5` | **1 pip** | `2.15 mm` / `1.60 mm` | **`0.60 N`** (`~62 gf`) | Second ripe harvest target |
| `berry_03_hero_xl_v2.stl` | `v2` | `1.16×` | `24.2` | `23.9 × 23.6 × 39.0` | **1 pip** | `2.20 mm` / `1.60 mm` | **`0.65 N`** (`~66 gf`) | Plump XL vision/first-grasp hero |
| `berry_04_mid_v0.stl` | `v0` | `0.98×` | `20.2` | `19.5 × 19.9 × 35.7` | **2 pips** | `2.65 mm` / `1.30 mm` | **`1.34 N`** (`~137 gf`) | Mid-ripe moderate branch tug |
| `berry_05_mid_v2.stl` | `v2` | `1.04×` | `21.7` | `21.4 × 21.2 × 36.9` | **2 pips** | `2.65 mm` / `1.30 mm` | **`1.34 N`** (`~137 gf`) | Mid-ripe cluster companion |
| `berry_06_unripe_tug_v1.stl` | `v1` | `0.88×` | `18.5` | `17.9 × 17.6 × 34.0` | **3 pips** | `3.20 mm` / `1.00 mm` | **`2.74 N`** (`~279 gf`) | Unripe cane-tug resistance test |

**Verified K2 Plus Slice (`Creality_Print V7.2.0.5226`):** **`2h 35m 02s`** · **`16.3 g` CR-TPU** (`220 / 40 / 35 °C`) · `244` layers · `0` supports · `0` overlaps · `15,716` G2/G3 arcs.

## Reproducing From Source

```bash
~/.cache/picker-build/venv-mech/bin/python hardware/mechanical/tpu_berries/src/build_berries.py
/usr/bin/python3 hardware/mechanical/tpu_berries/src/slice_k2plus_berries.py \
  --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
  --out-dir ./k2plus_petg_plates
```
