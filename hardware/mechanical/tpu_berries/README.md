# Simulator-Exact TPU Christmas-Tree Harvestable Raspberries

Six distinct 3D-printable (`CR-TPU`, `0.4 mm` nozzle, **zero supports**) harvestable raspberries built directly from the **exact procedural 62-drupelet geometry and detachment biomechanics in [`simulator/src/plants/RaspberryFruit.ts`](../../../simulator/src/plants/RaspberryFruit.ts)** (`variantIndex = 0, 1, 2`), fitted with a compact 5-sepal starry calyx, compliant pedicel neck, and an **upright wishbone TPU branch snap-hook** calibrated to match real natural detachment forces (`~0.60 N`, `~1.34 N`, `~2.74 N`) on artificial plastic Christmas tree branches (`Ø 1.8–4.5 mm` wire / needle twigs).

<p align="center">
  <img src="media/tpu_berries_lineup.png" width="49%" alt="All 6 simulator-exact TPU Christmas-tree raspberries across simulator drupelet variants 0, 1, and 2.">
  <img src="media/tpu_berries_cutaway_and_branch.png" width="49%" alt="Cross-section cutaway proving hollow conical interior with bottom Z=0 breather vent and 42-degree self-supporting roof (left), alongside berries clipped onto a Christmas-tree branch (right).">
</p>
<p align="center"><sub><b>Blender Cycles renders (not photos):</b> All 6 distinct berries across simulator variants <code>0 / 1 / 2</code> (left), and internal hollow cutaway + live Christmas-tree branch clip engagement (right).</sub></p>

<p align="center">
  <img src="media/tpu_berries_hooks_detail.png" width="49%" alt="Close-up of the three calibrated TPU wishbone branch hooks showing tactile 1-pip (Ripe), 2-pip (Mid), and 3-pip (Unripe) arm thicknesses and pinch throat gaps.">
  <img src="media/tpu_berries_print_layout.png" width="49%" alt="Zero-support ZMin=0.000 single-plate layout of all 6 TPU raspberries on a Textured PEI bed.">
</p>
<p align="center"><sub><b>Hook resistance tiers &amp; single-plate print layout:</b> Close-up of the tactile <code>1 / 2 / 3</code> pip markings and escalating wishbone beam thicknesses (left), and all 6 berries ready to print zero-support on Textured PEI (right).</sub></p>

---

## Why Each Engineering Choice Matters

1. **Exact Simulator Drupelets (`RaspberryFruit.ts`, Zero Reinvented Shapes):**
   - [`src/build_berries.py`](src/build_berries.py) executes the exact `createRng(7401 + variant * 919)` Mulberry32 generator and 7-tier `SIM_TIERS` layout from [`simulator/src/plants/RaspberryFruit.ts`](../../../simulator/src/plants/RaspberryFruit.ts), fusing all **62 plump drupelets + core envelope** via exact `manifold3d` CSG across all 3 simulator variants (`v0`, `v1`, `v2`).
2. **Hollow Vented Compliance (Squishes Like a Real Berry, Not a Solid Rubber Ball):**
   - Preserves the simulator's conical hollow interior (`r = 4.65 mm` max) beneath a self-supporting `42°` conical dome roof (`0.000 mm²` overhang on stem, cavity, calyx, or hook), and opens cleanly at the bottom contact ring (`Z = 0`) with a **`Ø 2.6 mm` breather vent**.
   - When gripped by the **SO-101** gripper or **Amazing Hand** fingertips, air escapes freely out the bottom vent so the `~2.3–4.2 mm` hollow drupelet walls dimple inward cleanly under light touch and rebound instantly upon release.
3. **Upright Wishbone Compliant TPU Branch Clip (`Zero Floating Overhangs`):**
   - Rising from a slim **`8 mm` flexible TPU pedicel neck** (which bends gently under incidental finger brushes like `stemSwing`), two symmetric wishbone arms grow cleanly upward at `≤ 40°` around a **`4.6 × 5.4 mm`** teardrop pocket topped by a calibrated pinch throat (`1.00–1.60 mm`) and flared V-entry mouth:
     - **Hanging on the tree:** Press the top V-funnel over any bare wire twig or needle-wrapped Christmas-tree branchlet (`Ø 1.8–4.5 mm`) — the TPU arms spread elastically and snap shut.
     - **Robot picking (`-Z` / angled pull):** Pulling the berry pulls the twig against symmetric **`32°` internal release cams**, prying both arms open smoothly at **`~0.60 N` (Ripe)**, **`~1.34 N` (Mid-Ripe)**, or **`~2.74 N` (Unripe Tug-Test)** without damaging the tree or rebounding violently:
     $$F_{\text{pull}} = 2 \left(\frac{3 E_{\text{eff}} I}{L^3}\right)\left(\frac{d_{\text{branch}} - g}{2}\right)\tan(\alpha + \arctan\mu)$$
     *(with $E_{\text{eff}} = 28\text{ MPa}$, $b = 4.6\text{ mm}$, $L = 10.5\text{ mm}$, $\alpha = 32^\circ$, $\mu = 0.40$ at nominal $d = 3.2\text{ mm}$ twig).*

---

## Slicing Strategy (`CR-TPU @Creality K2 Plus 0.4 nozzle`)

<p align="center">
  <img src="media/k2plus_plate07_thumb.png" width="260" alt="Verified Creality Print V7.2.0.5226 Plate 07 CR-TPU bed preview containing all 6 raspberries.">
</p>

| Setting | Verified Value | Engineering Rationale |
|---|---|---|
| **Filament & Temps** | **`CR-TPU`** (`220 °C` noz · `40 °C` Textured PEI · `35 °C` ch.) | Standard Creality K2 Plus TPU profile; **`2.0 mm³/s`** max volumetric cap prevents soft-filament buckling/extruder jams and Textured PEI releases TPU cleanly without glue. |
| **Layer Height** | **`0.16 mm`** (`0.20 mm` first layer) | Renders crisp round `~5 mm` drupelets and tiny `< 0.15 mm` step-overs so curved drupelet bellies bridge cleanly without supports. |
| **Walls (`perimeters`)** | **`2` walls** (`~0.84 mm` skin) | Thin enough on the hollow berry walls (`2.3–4.2 mm`) to dimple under `1–3 N` pinch, while filling the narrow `2.15–3.20 mm` wishbone hook arms predominantly with solid concentric TPU loops for consistent release stiffness. |
| **Infill & Shells** | **`8%` Gyroid** (`4` top / `3` bottom shells) | Isotropic open cushion inside the berry flesh prevents drupelet-crown pinholes (`0%` risks holes) without turning the berries rock-hard (`20%+` feels like a bouncy ball). |
| **Supports & Brim** | **Supports OFF (`0` lines)** · **`4 mm` outer brim (`0.15 mm` gap)** | Eliminates impossible support removal between 62 drupelets while keeping tall stems planted during printing (brim peels off in 2 s). |

---

## 6-Berry Calibrated Set (`picker_07_tpu_christmas_raspberries_TPU.gcode`)

| File (`.stl`) | Sim Variant | Scale | Berry Ø (mm) | Size `X×Y×Z` (mm) | Tactile Pips | Hook Arm / Throat | Calibrated Pull Force | Demo Role |
|---|---|---:|---:|---|---:|---|---:|---|
| [`berry_01_ripe_v0.stl`](berry_01_ripe_v0.stl) | `v0` | `1.02×` | `21.1` | `20.3 × 20.8 × 36.4` | **1 pip** | `2.15 mm` / `1.60 mm` | **`0.60 N`** (`~62 gf`) | Standard ripe harvest target |
| [`berry_02_ripe_v1.stl`](berry_02_ripe_v1.stl) | `v1` | `1.08×` | `22.7` | `22.0 × 21.6 × 37.5` | **1 pip** | `2.15 mm` / `1.60 mm` | **`0.60 N`** (`~62 gf`) | Second ripe harvest target |
| [`berry_03_hero_xl_v2.stl`](berry_03_hero_xl_v2.stl) | `v2` | `1.16×` | `24.2` | `23.9 × 23.6 × 39.0` | **1 pip** | `2.20 mm` / `1.60 mm` | **`0.65 N`** (`~66 gf`) | Plump XL vision & first-grasp hero |
| [`berry_04_mid_v0.stl`](berry_04_mid_v0.stl) | `v0` | `0.98×` | `20.2` | `19.5 × 19.9 × 35.7` | **2 pips** | `2.65 mm` / `1.30 mm` | **`1.34 N`** (`~137 gf`) | Mid-ripe moderate branch tug |
| [`berry_05_mid_v2.stl`](berry_05_mid_v2.stl) | `v2` | `1.04×` | `21.7` | `21.4 × 21.2 × 36.9` | **2 pips** | `2.65 mm` / `1.30 mm` | **`1.34 N`** (`~137 gf`) | Mid-ripe cluster companion |
| [`berry_06_unripe_tug_v1.stl`](berry_06_unripe_tug_v1.stl) | `v1` | `0.88×` | `18.5` | `17.9 × 17.6 × 34.0` | **3 pips** | `3.20 mm` / `1.00 mm` | **`2.74 N`** (`~279 gf`) | Unripe cane-tug resistance test |

**Verified K2 Plus Slice (`Creality_Print V7.2.0.5226`, [`checks/berry_specs.json`](checks/berry_specs.json)):** **`2h 35m 02s`** · **`16.3 g` CR-TPU** (`220 / 40 / 35 °C`) · `244` layers · **`0` supports** · **`0` bed overlaps** · `15,716` `G2/G3` arcs · `6/6` watertight manifold · `Z10` hollow equator (`2` loops) · `0.000 mm²` overhang on all stems, calyxes, and hooks.

---

## Reproducing From Source

```bash
# 1. Regenerate all 6 manifold STLs + mechanical specs from exact simulator geometry:
~/.cache/picker-build/venv-mech/bin/python hardware/mechanical/tpu_berries/src/build_berries.py

# 2. Slice & audit the single K2 Plus CR-TPU plate (requires Creality Print 7.2 AppImage):
/usr/bin/python3 hardware/mechanical/tpu_berries/src/slice_k2plus_berries.py \
  --appimage ~/soft/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
  --out-dir ./k2plus_petg_plates
```
