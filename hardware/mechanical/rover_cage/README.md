# 3K Carbon-Fiber Elevated Rover Cage (`14 × 12 mm` Tubes, SO-101 + Absima Hot Shot)

3D-printable (FDM PETG, **zero supports**) carbon-fiber space-frame cage that bolts onto an **Absima "Hot Shot" 1:10 4WD RC buggy** and elevates the **LeRobot SO-101 arm** (`+ Amazing Hand`) to **`~373 mm` above the ground** — matching the simulator's `LeRover-4WD` (`385 mm`) raspberry-picking height — while using the **exact same `6 ×` `Ø 14.0 × Ø 12.0 × 500 mm` 3K carbon-fiber tube stock** and **`M3 × 16` + DIN 934 hex nut** hardware as [`../camera_mast/`](../camera_mast/README.md).

Every carbon-fiber joint uses a **full-circumference split pinch collar** (`Ø 14.20 mm` bore, printed vertically for continuous XY perimeter hoop strength — never point-loading thin carbon walls with set screws). All 6 parts fit cleanly on **both standard `250 × 210 mm` beds and large `350 × 350 mm` beds**, are generated parametrically in FreeCAD from [`src/params.py`](src/params.py), and are verified watertight, zero-overhang (`0.0 mm² > 45°`), and `0.0 mm³` interference-free against the companion camera mast and official `base_so101_v2.stl`.

<p align="center">
  <img src="media/cage_assembly_hero.png" width="49%" alt="Full assembled 3K carbon-fiber elevated rover cage on an Absima Hot Shot 1:10 4WD buggy chassis carrying an SO-101 robotic arm at ~373 mm above ground, dual front/rear ESP32-CAM corridor cameras, and a dual-braced 2-tube carbon-fiber overhead camera mast.">
  <img src="media/cage_detail_closeup.png" width="49%" alt="Close-up studio view of the carbon-fiber rover cage showing the four 250 mm vertical corner pillars, triangulated diagonal carbon-fiber truss struts, orange PETG split pinch clamps, 4-way SO-101 M4 mounting arc-slots, coaxial rear mast base, and slotted Absima Hot Shot lower deck.">
</p>
<p align="center"><sub><b>Blender Cycles renders (not photos):</b> Full rover cage on Absima Hot Shot 1:10 chassis with SO-101 arm &amp; dual-braced 2-tube camera mast (left), and close-up of the triangulated carbon-fiber truss frame &amp; split pinch clamps (right).</sub></p>

---

## 6-Tube Stock Budget & Cut List (`6 × 14 × 12 × 500 mm` = `3,000 mm`)

Using your **`6` stock `500 mm` carbon-fiber tubes**, the cage leaves **2 or 3 full uncut `500 mm` tubes** completely free for the vertical overhead camera mast (anchored at **two points `229 mm` apart**: `cf_mast_base` on the bottom deck + the integrated `38 mm` pinch collar built into `cage_top_deck`!).

| Configuration | Vertical Pillars | Cage Diagonal / Truss Bracing | Camera Mast (Uncut Tubes) | Total Saw Cuts | SO-101 Base Height¹ | Camera Mast Top¹ | Verdict |
|---|---:|---|---|---:|---:|---:|---|
| **A. Recommended 4-Pillar Truss + 2-Tube Mast** | **2 tubes** → `4 × 250.0 mm` | **1 tube** → `2 × 248.7 mm` L/R side CF diagonals (`59.5°`) + **1 tube** → `1 × 224.3 mm` rear CF diagonal (`71.1°`) + `275 mm` spare | **2 tubes** (`1,018 mm` above cage) | **4** | **`~373 mm`** *(matches `LeRover-4WD` `385 mm`!)* | **`~1,118 mm`** *(slide head to `915 mm` sim height!)* | **Best overall** — zero sway, low CoG, exact simulator arm &amp; camera heights |
| **B. Tall 3-Tube Mast + 4-Pillar Truss** | **2 tubes** → `4 × 250.0 mm` | **1 tube** → `2 × 248.7 mm` L/R side CF diagonals + paracord / M3-rod rear X-tie | **3 tubes** (`1,522 mm` above cage) | **3** *(zero waste!)* | **`~373 mm`** | **`~1,622 mm`** | Best if you need a `1.5+ m` tall overhead orchard/bench mast |
| **C. Zero-Cut 4-Pillar + 2-Tube Mast** *(caution)* | **4 tubes** → `4 × 500.0 mm` uncut | Paracord / M3-rod X-braces via `cage_diag_brace_clip` | **2 tubes** (`1,018 mm` above cage) | **0** | `~623 mm` | `~1,118 mm` | **Benchtop / slow-crawl only!** High CoG on a `255 mm`-wide buggy requires `≥ 1.5 kg` low ballast |

¹ Assumes `~100 mm` Absima Hot Shot upper chassis deck / standoff height above ground (`95–110 mm` range). The cage itself adds **`273.0 mm`** with `250 mm` vertical pillars (`6.0 mm` bottom deck + `6.0 mm` foot floor + `250.0 mm` leg + `6.0 mm` top roof + `5.0 mm` top deck).

> **Cutting tip (carbon fiber safety):** Wrap masking tape tightly around each cut line, cut wet/outdoors (or with vacuum extraction + N95 dust mask — never inhale carbon dust), and lightly deburr cut ends with 400-grit sandpaper. A `~1.0–1.3 mm` fine hacksaw or Dremel cut right down the center of a `500 mm` tube yields two **`248.7–249.5 mm`** halves — exact fit for both the `250 mm` vertical legs and the `248.7 mm` left/right diagonal struts!

---

## Parts Inventory & Verified Dimensions

Every `.stl` and `.step` is exported in **exact zero-support print orientation (`ZMin = 0`)**, alongside a complete assembled CAD model in [`assembly/cf_rover_cage_assembly.step`](assembly/cf_rover_cage_assembly.step). All metrics below come directly from [`checks/verify_results.json`](checks/verify_results.json) (PrusaSlicer 2.9 conservative PETG profile: `0.4 mm` nozzle, `0.20 mm` layers, `4` perimeters, `25%` gyroid, **supports OFF**).

| Part (`.stl` / `.step`) | Bounding box (mm) | Print Orientation &amp; Key Verified Features | Overhang `> 45°` | PETG mass &amp; time¹ | Qty (Config A) |
|---|---|---|---:|---:|---:|
| [`cage_corner_foot.stl`](cage_corner_foot.stl) / [`.step`](cage_corner_foot.step) | `45.5 × 45.5 × 46.0` | **Upright (`+45°` symmetric — 1 STL fits all 4 corners at `0/90/180/270°`!):** `40 mm` deep `Ø 14.20 mm` split pinch clamp (`3.6 mm` wall, `2× M3 × 16` + captive hex nuts), `44 × 44 × 6 mm` flanged foot (`3× M3`), back buttress, and **2 orthogonal `M3` truss clevis lugs** | **`0.0 mm²`** | `26.9 g` · `2h 13m` | **4** |
| [`cage_corner_top.stl`](cage_corner_top.stl) / [`.step`](cage_corner_top.step) | `45.5 × 45.5 × 44.0` | **Inverted (`Z = 0` = top deck mating face):** `38 mm` deep `Ø 14.20 mm` split pinch clamp, `3×` **upward-facing captive DIN 934 M3 hex nut traps** (so top deck bolts cleanly from above!), and 2 orthogonal truss clevis lugs | **`0.0 mm²`** | `26.2 g` · `2h 11m` | **4** |
| [`cage_top_deck.stl`](cage_top_deck.stl) / [`.step`](cage_top_deck.step) | `220.0 × 190.0 × 38.0` | **Inverted (`Z = 0` = smooth PEI SO-101 face; fits `250 × 210 mm` bed!):** `5 mm` deck + `11 mm` deep torsion ribs (`16 mm` section), **4-orientation (`0° / ±90° / 180°`) official SO-101 M4 arc-slots**, C-clamp ledges, cable pass-through, M3 accessory grid, and **integrated `38 mm` rear `Ø 14.20 mm` pass-through mast pinch collar** | **`0.0 mm²`** | `209.1 g` · `15h 40m` | **1** |
| [`cage_bottom_deck.stl`](cage_bottom_deck.stl) / [`.step`](cage_bottom_deck.step) | `224.0 × 160.0 × 6.0` | **Flat (`160 mm` width clears Absima Hot Shot front tires at full steering lock!):** `8×` universal M3/M4 chassis slots, coaxial `44 × 44 mm` `cf_mast_base` pattern, `4×` `22 mm` Velcro battery/ballast strap slots, weight-relief cutouts, and **front (`+X`) &amp; rear (`-X`) `ESP32-CAM` corridor-camera tabs** | **`0.0 mm²`** | `132.0 g` · `10h 06m` | **1** |
| [`cage_tube_clevis.stl`](cage_tube_clevis.stl) / [`.step`](cage_tube_clevis.step) | `29.8 × 20.6 × 45.0` | **Upright (`Z = 0` = clevis fork tip):** Axial `28 mm` `Ø 14.20 mm` split pinch socket (`1× M3 × 16` + captive hex nut) with `45°`-gabled twin-ear `M3` clevis fork (`48°` ear ramp → zero supports!). Pins real `Ø 14 mm` CF diagonal struts or horizontal rails at any angle `0°–80°` | **`0.0 mm²`** | `12.3 g` · `1h 10m` | **6** *(4 for Config B)* |
| [`cage_diag_brace_clip.stl`](cage_diag_brace_clip.stl) / [`.step`](cage_diag_brace_clip.step) | `42.0 × 20.6 × 22.0` | **Upright:** Clamp-on pass-through `Ø 14.20 mm` split collar (`1× M3 × 16` + captive hex nut) with chamfered `M3` clevis lug. Slide anywhere on the vertical pillars for M3 threaded-rod / paracord X-bracing or mid-height CF rails | **`0.0 mm²`** | `9.6 g` · `48m` | **2–4** *(optional)* |

**Reused from [`../camera_mast/`](../camera_mast/README.md) (zero modification):** `cf_mast_fit_gauge.stl` (print first!), `cf_mast_base.stl` (bolts coaxially onto `cage_bottom_deck` at `X = -68 mm, Y = 0`), `cf_mast_coupler.stl` (1 for 2-tube mast, 2 for 3-tube), `cf_mast_camera_head.stl` (or tilt clevis), and `cf_mast_cable_clip.stl` (`3–4×`).

**Total cage PETG filament (Config A full 3-diagonal build):** **`~647 g`** (fits comfortably on a **single `1 kg` PETG spool** together with the entire `camera_mast` kit!).
¹ Times are conservative PrusaSlicer 2.9 estimates at `25 mm/s` external perimeter / `1250 mm/s²` acceleration; modern input-shaper printers (MK4 / Bambu / Voron / Klipper) print roughly `2.5–3.5×` faster.

---

## Mechanical Details, Exploded Joint & Bed Layout

### Exploded corner joint, axial CF strut clevis & under-deck torsion ribs

<p align="center">
  <img src="media/cage_exploded_detail.png" width="56%" alt="Exploded view of the corner foot split clamp, diagonal carbon-fiber strut rod-end clevis, mid-pillar brace clip, M3 socket screws and hex nuts, inverted corner top with captive hex nut traps, and the inverted ribbed top deck showing the integrated 38 mm rear camera mast collar and 4-way SO-101 arc-slots.">
</p>

- **Zero-overhang axial carbon-fiber truss (`cage_tube_clevis.stl`):** Instead of fragile horizontal-bore 3-way corner blocks (which print poorly across Z-layers and droop inside horizontal bores), every vertical and diagonal carbon tube clamps inside a **vertically printed circular hoop collar**. Each diagonal strut terminates in `cage_tube_clevis` (`45°` V-gable fork + `48°` pinch-ear ramp → `0.0 mm²` overhang) and pins directly onto the `5.4 mm` orthogonal clevis lugs on `cage_corner_foot` / `cage_corner_top` with an `M3 × 16` bolt — taking both tension and compression straight down the carbon-fiber axis and killing 100% of parallelogram sway under SO-101 arm acceleration!
- **Universal 4-orientation SO-101 mounting (`0° / +90° / -90° / 180°`):** Measured directly from the official `base_so101_v2.stl` URDF mesh (`87.0 × 110.9 mm`, mounting holes at `(-34.47, ±31.75)` and `(+35.31, ±27.78)` mm from geometric center). All four `90°` orientations land inside the exact same four curved `6.2 mm` M4 arc-slots (`R = 45.9 mm`, `θ = 37°–53°`), letting you aim the arm **sideways toward a berry row (`±90°`)** or **forward (`0°`)** with `4× M4 × 30` bolts + washers — or clamp it anywhere on the clear outer ledges using standard SO-101 table C-clamps.
- **Dual-point vertical camera mast bracing (`229 mm` vertical clamp span):** The bottom of Mast Tube 1 seats in `cf_mast_base` (`Z = 14..64 mm`) bolted to `cage_bottom_deck`, and passes straight up through `cage_top_deck`'s integrated `38 mm` split pinch collar (`Z = 235..273 mm`). Clamping the mast at two points `229 mm` apart cuts tip deflection by `~4×` compared to a single deck mount and keeps the `1.0–1.5 m` mast rock-steady when the buggy drives.
- **Seamless `corridor_buggy` integration:** Front (`+X`) and rear (`-X`) tabs on `cage_bottom_deck` (`X = ±105 mm`, `28 mm` M3 spacing + zip-tie slots) hold the forward and rear **AI-Thinker `ESP32-CAM` (`OV2640`)** AprilTag end-stop cameras from [`../../corridor_buggy/README.md`](../../corridor_buggy/README.md) clear of the mast base and steering wheels.

### Zero-support print bed layout (`250 × 210 mm` & `350 × 350 mm`)

<p align="center">
  <img src="media/cage_print_layout.png" width="76%" alt="Complete 20-piece rover cage kit arranged cleanly in exact zero-support print orientation across three standard 250x210 mm PEI print beds: inverted top deck on Plate 1, bottom deck on Plate 2, and all 18 corner nodes, clevises, and brace clips on Plate 3.">
</p>

- **Fits standard `250 × 210 mm` printers in 3 clean plates** (Plate 1: `cage_top_deck` `220 × 190 mm`; Plate 2: `cage_bottom_deck` `224 × 160 mm`; Plate 3: all `18` corner nodes, clevises & brace clips together on one plate) — and fits `350 × 350 mm` printers in just **2 plates** (`top_deck + clamps` on Plate 1, `bottom_deck` on Plate 2).
- **Recommended PETG settings:** `0.4 mm` nozzle, **`0.20 mm` layer height**, **`4` perimeters** (`1.6 mm` wall — makes every `3.2–3.6 mm` pinch sleeve 100% solid concentric hoop walls!), `5` top / `4` bottom solid layers, **`25%` gyroid infill**, **supports OFF**. Print every `.stl` **exactly as exported** (`cage_top_deck` and `cage_corner_top` are already inverted with `ZMin = 0`!).

---

## Static Stability, CoG & Ballast Recommendation

On the **Absima "Hot Shot" 1:10 4WD buggy** (`~255 mm` outer wheel width, `~38 mm` tire width → **`108.5 mm` effective half-track**), elevating the `~0.75 kg` SO-101 arm + Amazing Hand to `373 mm` is statically stable even unballasted — and becomes rock-solid with **`1.0 kg` low ballast** (a `3S/4S LiPo`, `20,000 mAh` USB power bank, or flat steel bar strapped into `cage_bottom_deck`'s central Velcro slots!):

| Configuration (`~1.60 kg` buggy + `~0.85 kg` cage/hardware + `0.28 kg` 2-tube mast + `0.75 kg` SO-101/Hand) | Total Mass | Combined CoG Height | Stowed Tilt-Over Angle | Lateral CoG Shift (Arm Extended `250 mm` Sideways¹) | Extended-Arm Tilt-Over Angle | Static Tip-Over Safety Factor |
|---|---:|---:|---:|---:|---:|---:|
| **Unballasted** *(flat workbench)* | `3.23–3.48 kg` | `251.7 mm` | **`22.4°`** | `38.7 mm` | **`15.5°`** | **`2.80×`** |
| **With `1.0 kg` low ballast on `cage_bottom_deck`** *(recommended for driving & outdoor grass!)* | `4.23–4.48 kg` | **`219.4 mm`** | **`25.6°`** | `29.6 mm` | **`19.8°`** | **`3.67×`** |

¹ Models `0.50 kg` of moving arm links + Amazing Hand + FSR board reaching `250 mm` laterally from rover centerline (fingertips at `~380 mm` outreach) while the `0.25 kg` base remains centered. Numbers from `params.stability_summary()` in [`checks/verify_results.json`](checks/verify_results.json).
> **Note on buggy suspension & speed:** With `~4 kg` total mass on soft stock 1:10 RC coil shocks, add clip-on shock preload spacers (or stiffer springs) to prevent body roll during arm swings, and follow the [`55T/80T` crawler motor swap & clamped workbench end-chock safety guide](../../corridor_buggy/README.md#3-rc-buggy-speed-motor-swap--workbench-physical-safety) before driving under load.

---

## Fasteners & Hardware BOM (Config A — Full 3-Diagonal Cage)

All clamp & frame fasteners use the exact same **M3 × 16 mm SHCS + DIN 934 M3 hex nuts** as [`../camera_mast/`](../camera_mast/README.md):

| Qty | Fastener | Where | Notes |
|---:|---|---|---|
| **52–54** | **M3 × 16 mm** socket-head cap screw (ISO 4762) | `16×` corner pillar clamps + `24×` top/bottom corner flanges + `2×` top-deck mast collar + `12×` for `6× cage_tube_clevis` (`+2–4×` optional `diag_brace_clip`) | `M3 × 14 mm` also fits cleanly on clamps; `M3 × 16 mm` gives ~2 mm thread engagement margin everywhere |
| **52–54** | **M3 hex nut** (DIN 934, `5.5 mm` AF) | Captive hex pockets in all pinch ears, `cage_corner_top` flanges, clevis forks & underside of `cage_bottom_deck` | Press-fit squarely into the recessed `5.75 mm AF` traps before assembly |
| **4** | **M4 × 30 mm** SHCS + **4× M4 nut** + **8× M4 washers** (`Ø 9–12 mm` OD) | `base_so101_v2` → `cage_top_deck` 4-way arc-slots | Bolts SO-101 squarely in `0°`, `+90°`, `-90°`, or `180°` orientation (or use standard SO-101 table C-clamps) |
| **4** | **M4 × 16 mm** bolts + **4× M4 nuts** | `cf_mast_base` → `cage_bottom_deck` (`44 × 44 mm` rear square) | Coaxial with top-deck mast pinch collar |
| **4** | **M4** (or **M3 + washer**) bolts &amp; standoffs | `cage_bottom_deck` chassis slots → Absima Hot Shot upper chassis deck / body posts | Adjust along the `8` universal slots for `AB2.4` / `AB3.4` standoffs |
| **2** | **20 mm Velcro battery straps** | `cage_bottom_deck` central strap slots | Secures LiPo / USB power bank / `1 kg` ballast right on the low centerline |

---

## Step-by-Step Assembly

1. **Test tube fit first (`~15 min`):** Print [`../camera_mast/cf_mast_fit_gauge.stl`](../camera_mast/cf_mast_fit_gauge.stl) and confirm your real `14 × 12 mm` carbon tubes slide smoothly into the `+0.20 mm` (`Ø 14.20 mm`) nominal bore. If tighter/looser, edit `CLAMP_BORE_CLEARANCE` in [`src/params.py`](src/params.py) and run `./src/make_all.sh`.
2. **Cut carbon tubes cleanly:** Cut **2 tubes** in half (`4 × 250.0 mm` vertical legs), **1 tube** in half (`2 × 248.7 mm` L/R side diagonals), and optionally **1 tube** to `224.3 mm` (rear diagonal). Leave **2 (or 3) tubes uncut** for the overhead camera mast. Wipe all tube ends with isopropyl alcohol to remove glossy mold-release wax!
3. **Seat captive DIN 934 M3 hex nuts:** Press M3 nuts into all split-ear traps (`cage_corner_foot`, `cage_corner_top`, `cage_top_deck` mast collar, `cage_tube_clevis`) and into the 3 upward-facing flange pockets on each `cage_corner_top`. Start all `M3 × 16` pinch screws loosely (`2–3` turns) without closing the split gaps yet.
4. **Build lower deck sub-assembly:** Bolt `cf_mast_base` onto `cage_bottom_deck` at the rear `44 × 44 mm` M4 pattern (pinch ears facing `+X` forward), and bolt all `4 × cage_corner_foot` onto the four corners (`+45°` pinch ears facing outward at each corner; orthogonal clevis lugs facing inward along the cage perimeter).
5. **Install the 4 vertical pillars & diagonal CF struts:**
   - Seat all `4 × 250 mm` vertical legs fully to the bottom of each `cage_corner_foot` (`40 mm` engagement) and lightly snug the foot clamp bolts.
   - Slide `cage_tube_clevis` clamps onto both ends of each diagonal CF strut (`248.7 mm` sides, `224.3 mm` rear), pin the lower clevises to `cage_corner_foot` lugs with `M3 × 16` bolts, seat the `4 × cage_corner_top` nodes onto the vertical pillars, and pin the upper clevises to `cage_corner_top` lugs.
6. **Bolt down `cage_top_deck` & lock clamps:** Drop `cage_top_deck` smoothly onto the `4 × cage_corner_top` flanges (integrated rear mast collar aligns coaxially above `cf_mast_base`!) and drive `12 × M3 × 16` screws straight down into the captive nuts. With the frame sitting flat on a table, tighten all vertical and diagonal split-clamp screws alternating evenly until zero twist remains (**never** over-tighten until the split closes completely).
7. **Drop in the dual-braced camera mast & mount the SO-101:**
   - Slide Mast Tube 1 straight down through `cage_top_deck`'s rear pinch collar into `cf_mast_base` (`50 mm` deep), snug both bottom and top-deck mast clamps, couple Mast Tube 2 with `cf_mast_coupler`, and clamp your camera head at `~815 mm` above the bottom deck (`~915 mm` above ground).
   - Bolt the SO-101 base onto `cage_top_deck` (`4 × M4 × 30` + washers) in your chosen orientation (`0°` forward or `±90°` sideways toward the berry row), drop its power/USB cables through the rear cable slot into the lower bay, strap your battery/ballast onto `cage_bottom_deck`, and bolt `cage_bottom_deck` onto the Absima Hot Shot standoffs!

---

## Automated Verification Summary

From [`checks/verify_results.json`](checks/verify_results.json):

- **Watertight & manifold:** **`6 / 6`** STLs pass `trimesh.is_watertight == True`, `is_volume == True`, `body_count == 1`, `ZMin = 0.0 mm`, `fits_250x210_bed == True`, `fits_350x350_bed == True`, and `prusa-slicer --info` `manifold = yes` (`0` repaired facets).
- **Zero supports required:** **`0.0 mm²`** overhang `> 45°` across all 6 parts.
- **Measured STL bores vs. `14.200 mm` nominal:** `cage_corner_foot = 14.197 mm`, `cage_corner_top = 14.197 mm`, `cage_top_deck` mast collar `= 14.196 mm`, `cage_tube_clevis = 14.197 mm`, `cage_diag_brace_clip = 14.195 mm` (all within `0.005 mm`).
- **3D boolean interference (`manifold3d`):** **`0.0 mm³`** across all **32** full-assembly interference checks (4 vertical pillars, 4 feet, 4 corner tops, top & bottom decks, left/right/rear diagonal CF struts + clevises, coaxial rear `cf_mast_base` + 2-tube mast, and mid-pillar clips).
- **Official SO-101 4-way bolt-fit verification (`manifold3d`):** **`0.0 mm³`** across all **16** checks dropping `4 × Ø 4.0 mm` M4 bolts straight through the official `base_so101_v2.stl` mesh and `cage_top_deck.stl` at `0°`, `+90°`, `-90°`, and `180°` yaw (and `0.0 mm³` collision with the rear camera mast!).

---

## Regenerating from Source

```bash
cd hardware/mechanical/rover_cage
./src/make_all.sh
```

Requires FreeCAD 1.x (`freecadcmd`), Python with `numpy trimesh manifold3d`, `prusa-slicer`, and optionally `blender` (set `SKIP_RENDER=1` to skip Blender Cycles renders). All tuneable dimensions live in [`src/params.py`](src/params.py).
