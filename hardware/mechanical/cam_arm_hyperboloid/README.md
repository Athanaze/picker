# 2-DOF `50 cm` 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm

Ultra-rigid, featherweight **2-DOF motorized `50 cm` overhead camera boom** (**Option A: Base Pan `±90°` + Base Pitch `0°–85°`**) powered by **`2× Surpass Hobby S2000ML`** 20 kg digital metal-gear servos (`40.4 × 20.0 × 43.5 mm`, 25T spline, `≥ 27 kgf·cm` @ `7.4 V`) and **`3×` straight, UNCUT `Ø 2.5 × 500 mm` pultruded carbon-fiber rods** (leaving **1 spare** from a standard 4-pack — **ZERO carbon-fiber cuts required!**).

**Electronics** · [Rev E3 USB controller](../../cam_io/rev_e/README.md) · [Board renders](../../cam_io/rev_e/media/README.md) · [Servo wiring](#7-servo-wiring) · [First power-up](../../cam_io/BRINGUP.md)

Every part is generated parametrically in FreeCAD (`freecadcmd`) from [`src/params.py`](src/params.py), prints **100 % support-free (`0.0 mm²` overhang `> 45°`, `ZMin = 0.000 mm`)** on **one single Creality K2 Plus PETG plate**, and passes **`85 / 85` `manifold3d` 3D boolean interference checks at `0.000 mm³`** across the full pan (`-90°..+90°`) and pitch (`0°..85°`) workspace.

<p align="center">
  <img src="media/hyper_arm_assembly_order.png" width="96%" alt="Visual bracket order (Root -> Ring 1 -> Ring 2 -> Ring 3 -> Tip) with carved digits 1/2/3 facing UP toward camera tip, plus both red S2000ML servo orientations.">
</p>
<p align="center"><sub><b>Quick-Start Visual Order &amp; Servo Orientation Cheat-Sheet:</b> Slide brackets strictly <code>Root → 1 → 2 → 3 → Tip</code> (carved digits <code>1 / 2 / 3</code> always face UP toward the camera); Servo #1 spline UP in base, Servo #2 spline INWARD with cable exiting rear.</sub></p>

<p align="center">
  <img src="media/hyper_arm_hero.png" width="49%" alt="Assembled 2-DOF 50 cm 3-Rod Ruled-Hyperboloid Carbon-Fiber Camera Arm in Home (45 deg) pose with USB webcam and Overhead (78 deg) pose with AI-Thinker ESP32-CAM.">
  <img src="media/hyper_arm_lattice_closeup.png" width="49%" alt="Macro close-up of the sculpted 3-rod twisted ruled-hyperboloid waist passing straight through numbered spacer rings 1, 2, and 3 into the universal camera tip head.">
</p>
<p align="center"><sub><b>Blender Cycles studio renders (not photos):</b> Full 2-DOF arm in <code>Home (45°)</code> with <code>1/4"-20</code> webcam &amp; <code>Overhead (78°)</code> with <code>ESP32-CAM</code> (left), and macro view of the twisted 3-rod hyperboloid waist &amp; tip head (right).</sub></p>

---

## 1. Analytic 3-Rod Ruled-Hyperboloid Geometry & Buckling Math

Three straight uncut `Ø 2.50 × 500.0 mm` carbon-fiber rods spaced `120°` apart connect the root circle **`R_root = 28.0 mm`** to the tip circle **`R_tip = 20.0 mm`** with a **`Δφ = 120°`** helical twist:

$$P_i(t) = (1 - t)\,P_{\text{root}}(i) + t\,P_{\text{tip}}(i), \qquad t \in [0, 1], \qquad \|P_{\text{tip}}(i) - P_{\text{root}}(i)\| \equiv 500.000\text{ mm}$$

Because **`Δφ = 120° = 360° / 3`**, the tip sockets land on the exact same 3-fold symmetry (`60°, 180°, 300°`) as the root sockets:
- **Halved root compressive buckling stress:** At worst-case horizontal pitch (`pitch = 0°`), **two rods** (`60°` & `300°`) share the compressive bending load while **one rod** (`180°`) takes pure tension.
- **Wide-open front (`0°` / `+X`) bay at the tip:** Leaves clean unobstructed clearance for both the **`1/4"-20` thumbscrew finger bay** and the front **`ESP32-CAM` clip-on cradle**.
- **Zero rod bending:** Every single `Ø 2.70 mm` rod bore across all 5 plates (`root → ring 1 → ring 2 → ring 3 → tip`) is drilled along the **exact 3D unit direction vector `u_i`** (`α = 4.791°` tilt from the boom axis), so all three straight `500 mm` rods slide effortlessly through every plate with **`0.000 mm³`** interference.

### Axial Station Table (`0` Rod Cuts)

| Station | Boom `Z` (mm) | Circle Radius `R` (mm) | Rod Azimuths `φ` | Socket / Ring Role |
|---|---:|---:|---|---|
| **Root seat (`t = 0`)** | `24.00` | **`28.00`** | `60.0°, 180.0°, 300.0°` | Blind rod stop inside `cam_arm_hyper_root` (`18.0 mm` socket + `3× M3` pinch locks) |
| **Root exit face** | `42.00` | `26.63` | `61.4°, 181.4°, 301.4°` | Start of `464.25 mm` exposed hyperboloid span |
| **Ring `1` (`25 %` span)** | `158.06` | **`18.38`** | `74.7°, 194.7°, 314.7°` | Bay 1/2 anti-buckling node (converging toward waist) |
| **Ring `2` (`50 %` span)** | `274.13` | **`12.46`** | `104.3°, 224.3°, 344.3°` | Hourglass waist node (`r_min = 11.61 mm` at `Z = 328.0 mm`) |
| **Ring `3` (`75 %` span)** | `390.19` | **`12.73`** | `149.7°, 269.7°, 29.7°` | Bay 3/4 anti-buckling node (flaring outward toward tip) |
| **Tip entry face** | `506.25` | `18.92` | `177.6°, 297.6°, 57.6°` | End of `464.25 mm` exposed span |
| **Tip seat (`t = 1`)** | `522.25` | **`20.00`** | `180.0°, 300.0°, 60.0°` | Blind rod stop inside `cam_arm_hyper_tip` (`16.0 mm` socket); camera deck at `Z = 527.25 mm` |

### Verified Structural & Torque Engineering Metrics

All metrics below are computed directly from the actual sliced PETG masses and exact geometry in [`checks/verify_results.json`](checks/verify_results.json) (conservative pultruded CF modulus `E = 125 GPa`, `ρ = 1.55 g/cm³`, pin-pin Euler `K = 1.0`):

| Metric | Value | Notes |
|---|---:|---|
| **3× Uncut `Ø 2.5 × 500 mm` CF rods mass** | **`11.41 g`** | Featherweight carbon backbone (1 spare rod left from 4-pack) |
| **Total printed PETG (`7` build parts / all `8` w/ gauge)** | **`192.4 g`** / **`198.9 g`** | `183.95 g` on Creality K2 Plus single plate (`25 %` gyroid, `4` walls) |
| **Moving boom mass (excl. camera)** | **`117.4 g`** | Root hub + 3 rods + 3 rings + tip head + fasteners |
| **Complete arm mass (w/ `2× S2000ML`, excl. camera)** | **`362.8 g`** | Includes both 62 g metal-gear servos + hardware |
| **Single-rod Euler buckling (unbraced `500 mm`)** | `9.46 N` | Fails (`SF = 0.54×`) under horizontal `90 g` webcam (`17.67 N` peak rod compression!) |
| **Single-rod Euler buckling (`116.5 mm` braced bay)** | **`174.39 N`** | **`18.4×` buckling strength boost** from the 3 hyperboloid spacer rings! |
| **Buckling safety factor (`90 g` webcam @ horizontal `0°`)** | **`9.9×`** | Peak single-rod compression `17.67 N` near `Z = 204 mm` vs `174.39 N` critical |
| **Cantilever tip bending deflection (`90 g` webcam @ `0°`)** | **`0.183 mm`** | Integrated along exact `I(z) = 1.5 A R(z)² + 3 I_rod` over `498.3 mm` |
| **Worst-case horizontal pitch torque (`90 g` USB webcam)** | **`7.09 kgf·cm`** (`0.696 N·m`) | Static torque ratio of **`3.81×`** at an assumed `27 kgf·cm` maximum, or **`2.82×`** at `20 kgf·cm` |
| **Worst-case horizontal pitch torque (`15 g` `ESP32-CAM`)** | **`3.15 kgf·cm`** | Static torque ratio of **`8.56×`** at an assumed `27 kgf·cm` maximum |

---

## 2. Mechanical Architecture: Zero-Cantilever 2-DOF Gimbal

<p align="center">
  <img src="media/hyper_arm_exploded_base.png" width="58%" alt="Exploded view of the 2-DOF pan/pitch gimbal showing cam_arm_base, red Surpass Hobby S2000ML pan and pitch servos, aluminum 25T clamp discs, cam_arm_turret, coaxial M4 x 55 passive pivot bolt, cam_arm_hyper_root, and 3 tilted carbon-fiber rods.">
</p>
<p align="center"><sub><b>Exploded 2-DOF gimbal:</b> Wide <code>Ø 54 mm</code> base thrust collar + coaxial <code>M4 × 55 mm</code> passive pitch axle isolate BOTH red <code>S2000ML</code> servo splines from cantilever bending loads.</sub></p>

- **Zero fragile 3D-printed 25T teeth:** Both `cam_arm_turret` (underside pan pocket) and `cam_arm_hyper_root` (`+Y` pitch pocket) have recessed dual-compatibility interfaces accepting **either** a standard **`Ø 20 mm` aluminum 25T clamp disc** (`4× M3` holes at `R = 7.0 mm`) **or** the **stock plastic 25T 4-arm cross horn** bundled with `S2000ML`.
- **Pan overturning load carried by the base collar:** `cam_arm_base` surrounds Pan Servo #1 with a **`Ø 54.0 mm`** OD (`Ø 50.0 mm` ID) concentric thrust track & `3.0 mm` centering collar (`0.30 mm` glide clearance), plus a rear `9.2 × 13.5 mm` `48°`-gabled tunnel passing an uncut 3-pin JR servo plug. Its `68 × 68 mm` flange carries the exact **`44 × 44 mm` M4 square** matching `rover_cage` (`cage_bottom_deck` / `cage_top_deck`) and `camera_mast`, or C-clamps directly to a workbench.
- **Pitch bending load carried by the coaxial `M4` axle:** Pitch Servo #2 sits horizontally in an open-top U-pocket on the `+Y` turret ear (`50.7 mm` clear ear/servo span), while a **coaxial `M4 × 55 mm` stainless bolt** passes through the `13 mm`-thick `-Y` passive ear and `29 mm` into `cam_arm_hyper_root`'s internal axle boss into a captive M4 hex nut. The servo output spline carries pure torsion — never cantilever boom bending.
- **Zero-glue assembly:** The root hub clamps each rod with an `M3 × 16` split pinch ear (`18 mm` deep); Rings `1`, `2`, `3` and the `16 mm`-deep tip sockets feature integral radial flexure slits + `52°` V-grooves that lock tightly onto the `Ø 2.5 mm` rods with mini `2.5 mm` zip ties (CA glue optional).

---

## 3. Parts Inventory & Verified Print Specs

All **8 parts** are exported in **exact zero-support print orientation (`ZMin = 0.000 mm`)** as both native B-rep `.step` and watertight binary `.stl`, plus a full Home-pose (`0°, 45°`) assembly in [`assembly/cam_arm_hyperboloid_assembly.step`](assembly/cam_arm_hyperboloid_assembly.step).

| Part (`.step` / `.stl`) | Bounding Box (mm) | Key Verified Features | Overhang `> 45°` | PETG Mass¹ | Qty |
|---|---|---|---:|---:|---:|
| [`cam_arm_rod_fit_gauge.step`](cam_arm_rod_fit_gauge.step) / [`.stl`](cam_arm_rod_fit_gauge.stl) | `74.0 × 20.0 × 5.0` | **Print first (~8 min on K2 Plus)!** 4 labeled `Ø 2.5 mm` rod bores (`+05, +15, +25, +35` → `Ø 2.55–2.85 mm`) + top-open DIN 934 M3 hex nut trap test | **`0.0 mm²`** | `6.5 g` | **1** |
| [`cam_arm_base.step`](cam_arm_base.step) / [`.stl`](cam_arm_base.stl) | `76.5 × 68.0 × 49.5` | `68 × 68 mm` flange (`44 × 44 mm` M4 bolt square), `40.8 × 20.4 mm` `S2000ML` pocket, `4× M3` side-entry captive hex nut traps (`49.5 × 10 mm`), rear JR-plug wire tunnel, `Ø 54.0 mm` thrust collar | **`0.0 mm²`** | `65.1 g` | **1** |
| [`cam_arm_turret.step`](cam_arm_turret.step) / [`.stl`](cam_arm_turret.stl) | `65.7 × 73.6 × 61.5` | `Ø 49.4 mm` turntable w/ Voron-bridged underside 25T disc + cross-horn pocket, open-top horizontal `S2000ML` `+Y` ear (`4× M3` nut traps) + coaxial `-Y` `M4` pivot ear (`50.7 mm` clear span) | **`0.0 mm²`** | `33.4 g` | **1** |
| [`cam_arm_hyper_root.step`](cam_arm_hyper_root.step) / [`.stl`](cam_arm_hyper_root.stl) | `66.6 × 77.0 × 58.0` | Dual-supported pitch hub (`48°`-teardrop 25T disc + `±45°` X-cross pocket on `+Y`, `Ø 4.35 mm` coaxial M4 bore + captive nut on `-Y`, bottom access bay), central `Ø 12 mm` cable tunnel, `3×` tilted `Ø 2.70 mm` (`18 mm` deep) M3 pinch-lock sockets | **`0.0 mm²`** | `50.5 g` | **1** |
| [`cam_arm_hyper_ring_1.step`](cam_arm_hyper_ring_1.step) / [`.stl`](cam_arm_hyper_ring_1.stl) | `47.0 × 47.1 × 8.0` | Skeletonized hyperboloid spacer ring **`1`** (`25 %` span, `R = 18.38 mm`), tilted `Ø 2.70 mm` bores, radial flexure zip-tie locks, central `Ø 8.6 mm` snap-in cable loop | **`0.0 mm²`** | `7.4 g` | **1** |
| [`cam_arm_hyper_ring_2.step`](cam_arm_hyper_ring_2.step) / [`.stl`](cam_arm_hyper_ring_2.stl) | `43.2 × 37.1 × 8.0` | Skeletonized hyperboloid spacer ring **`2`** (`50 %` span waist, `R = 12.46 mm`), tilted `Ø 2.70 mm` bores, radial flexure zip-tie locks, central snap-in cable loop | **`0.0 mm²`** | `5.6 g` | **1** |
| [`cam_arm_hyper_ring_3.step`](cam_arm_hyper_ring_3.step) / [`.stl`](cam_arm_hyper_ring_3.stl) | `40.4 × 36.2 × 8.0` | Skeletonized hyperboloid spacer ring **`3`** (`75 %` span, `R = 12.73 mm`), tilted `Ø 2.70 mm` bores, radial flexure zip-tie locks, central snap-in cable loop | **`0.0 mm²`** | `5.7 g` | **1** |
| [`cam_arm_hyper_tip.step`](cam_arm_hyper_tip.step) / [`.stl`](cam_arm_hyper_tip.stl) | `57.0 × 50.0 × 43.0` | Prints camera-deck-down (`0.0 mm²` overhang): `3×` tilted `Ø 2.70 mm` (`16 mm` deep) flexure sockets + `1/4"-20` tripod slot (`Ø 31 mm` thumbscrew bay) + `27 mm` M2 UVC square + front **`ESP32-CAM` (`27 × 40.5 mm`) clip-on cradle** w/ zip-tie slots | **`0.0 mm²`** | `24.8 g` | **1** |

¹ Individual masses are PrusaSlicer 2.9 (`0.20 mm`, `4` walls, `25 %` gyroid, Supports OFF); total single-plate Creality K2 Plus CR-PETG budget is **`183.95 g` in `6h 1m 52s`**.

---

## 4. Creality K2 Plus Single-Plate Print Profile (Zero Supports)

<p align="center">
  <img src="media/hyper_arm_print_layout.png" width="62%" alt="All 8 zero-support PETG parts arranged in exact print orientation on a 350 x 350 mm Creality K2 Plus Textured PEI build plate.">
</p>

All 8 native `.step` parts fit comfortably on **one single Creality K2 Plus plate** (`picker_06_hyperboloid_cam_arm_PETG.gcode`, verified with `Creality_Print V7.2.0.5226` headless CLI via [`src/slice_k2plus_arm.py`](src/slice_k2plus_arm.py)):

- **Printer & Bed:** Creality K2 Plus (`350 × 350 mm` Textured PEI Plate, `0.4 mm` nozzle)
- **Filament & Temps:** `CR-PETG` — **`240 °C`** nozzle / **`70 °C`** bed / **`35 °C`** chamber
- **Process:** **`0.20 mm`** layers · **`4` walls** · `5` top / `4` bottom shells · **`25 %` gyroid infill** · **`enable_support = 0`** · **Brim OFF** · `G2/G3` arc fitting ON (`247,986` arcs)
- **Verified Single-Plate Stats:** **`8 / 8` objects** · **`0` support lines** · **`0` bed polygon overlaps** · **`MINZ = 0.00 mm`** · **`307` layers** · **`183.95 g` PETG** · **`6h 1m 52s`** · footprint `X[68.6, 281.4] Y[92.1, 257.9] Z[0.0, 61.5] mm` (`> 68 mm` safety margin on all 4 sides!).

---

## 5. Fasteners & Hardware BOM

| Qty | Item | Where | Notes |
|---:|---|---|---|
| **3** | **`Ø 2.5 mm × 500 mm` pultruded carbon-fiber rods** | Full hyperboloid lattice (`root → 1 → 2 → 3 → tip`) | **ZERO cuts!** Leaves `1` spare rod from a 4-pack |
| **2** | **Surpass Hobby `S2000ML` 20 kg digital metal-gear servo** | Pan Servo #1 (`cam_arm_base`) + Pitch Servo #2 (`cam_arm_turret`) | `40.4 × 20.0 × 43.5 mm`, 25T spline, `≥ 27 kgf·cm` @ `7.4 V` |
| **2** | **`Ø 20 mm` aluminum 25T clamp disc** *(or stock 25T cross horn)* | Turret pan recess + Root hub pitch recess | Both interfaces built in; aluminum disc strongly recommended for zero backlash |
| **11** | **`M3 × 16 mm` SHCS** + **`11×` DIN 934 `M3` hex nuts** | `4×` Pan servo + `4×` Pitch servo + `3×` Root hub rod pinch clamps | Single standard M3 fastener length across the entire arm! |
| **8** | **`M3 × 10–12 mm` screws** *(or `M2/M2.5` for plastic cross horn)* | `4×` Pan 25T disc + `4×` Pitch 25T disc (`R = 7.0 mm` BCD) | Plus `2× M3` spline retention screws included with `S2000ML` |
| **1** | **`M4 × 55 mm` (or `M4 × 60 mm`) bolt** + **`1× M4` nut** + **`2× M4` washers** | Coaxial passive pitch pivot (`-Y` turret ear → root hub) | Use `1` washer under head (`Y = -38`) + `1` thrust washer between ear & root (`Y = -24.5`); add extra washers under head if using `M4 × 60` |
| **4** | **`M4` bolts** *(or workbench C-clamp)* | `cam_arm_base` `44 × 44 mm` flange square | Bolts straight onto `rover_cage` decks or a bench plate |
| **12–14** | **Mini `2.5 × 100 mm` nylon zip ties** | `9×` Rings `1–3` flexure locks + `3×` Tip socket locks + `2×` `ESP32-CAM` / cable | Zero glue required (thin CA glue optional) |
| **1** | **Servo controller and supply** | [Rev E3 USB controller](../../cam_io/rev_e/README.md) with a protected 12 V supply, or direct Pi PWM with a dedicated servo UBEC | [Choose one wiring configuration](#7-servo-wiring). Rev E3 targets 6.99 V per axis and remains under review. |

---

## 6. Step-by-Step Assembly

1. **Print and test `cam_arm_rod_fit_gauge` first (~8 min on K2 Plus):**
   - Test your actual `Ø 2.5 mm` carbon rods in the `+05`, `+15`, `+25`, `+35` bores (`2.55–2.85 mm`) and check an M3 nut in the `M3` trap.
   - Aim for a smooth zero-wobble slip fit (default `ROD_CLEARANCE = 0.20 mm` → `Ø 2.70 mm`). If your rods or printer run tighter/looser, adjust `ROD_CLEARANCE` in [`src/params.py`](src/params.py) and re-run `./src/make_all.sh`.
2. **Prepare captive nuts & mount Pan Servo #1 (`cam_arm_base`):**
   - Slide `4× M3` hex nuts into the side-entry gabled traps on `cam_arm_base`.
   - Thread Pan Servo #1's 3-pin JR plug straight out the rear wire tunnel, drop the servo into the `40.8 × 20.4 mm` pocket (output shaft centered in the `Ø 54 mm` collar!), and tighten `4× M3 × 16` screws evenly.
   - Centre the unloaded pan servo at its measured forward position before installing the horn. Verify the centre pulse on the individual servo.
3. **Assemble the Pan Turntable (`cam_arm_turret`) & Pitch Servo #2:**
   - Seat your aluminum 25T clamp disc (or stock 4-arm cross horn) into `cam_arm_turret`'s underside recess and fasten with `4× M3 × 10` screws from above.
   - Press `4× M3` hex nuts into the inner hex traps of the `+Y` active pitch ear, slide Pitch Servo #2 horizontally into the open-top U-pocket from `+Y` (shaft pointing `-Y` toward center, wire exiting rearward `-X`), and fasten with `4× M3 × 16` screws.
   - Slip `cam_arm_turret` onto Pan Servo #1's 25T spline (resting smoothly on the `Ø 54 mm` thrust track — a tiny smear of PTFE/silicone grease makes pan silky-smooth!) and tighten the center M3 spline screw through the `Ø 6.8 mm` center access hole.
   - **Set Pitch Servo #2 to `45°` (`Home`)** before attaching the root hub!
4. **Install the Dual-Supported Root Hub (`cam_arm_hyper_root`):**
   - Bolt the second 25T aluminum clamp disc (or `±45°`-rotated 4-arm cross horn) into `cam_arm_hyper_root`'s `+Y` pocket (`4× M3` screws accessed via the bottom window).
   - Drop `1× M4` hex nut (or nyloc) into the internal M4 trap behind the passive axle bore, and seat `3× M3` hex nuts + loose `M3 × 16` screws into the 3 upper rod pinch ears.
   - Slip `cam_arm_hyper_root` onto Pitch Servo #2's 25T spline (boom angled at `45°`), reach through the empty `-Y` passive ear hole with a `2.5 mm` hex driver to tighten the M3 spline screw, then slide the **`M4 × 55 mm`** bolt + washer through the `-Y` ear, through a `1.0 mm` thrust washer between ear & hub, and thread into the internal M4 nut until snug with zero axial play while pitching freely.
5. **Thread the 3-Rod Ruled-Hyperboloid Boom (ZERO cuts, ZERO glue!):**
   - Wipe all 3 `Ø 2.5 × 500 mm` carbon rods clean with isopropyl alcohol.
   - Insert all 3 rods into `cam_arm_hyper_root`'s angled sockets until they bottom squarely (`18 mm` deep) and snug the `3× M3` pinch ears evenly (just firm enough that rods cannot slide or twist).
   - Slide **`cam_arm_hyper_ring_1`** (`1` facing UP toward the tip!) down the 3 rods to `~116 mm` above the root exit face, then **`cam_arm_hyper_ring_2`** (`2` facing UP, right at the tight `R = 12.5 mm` hourglass waist!), then **`cam_arm_hyper_ring_3`** (`3` facing UP!). Notice how the 3 straight rods naturally guide each ring to its exact axial station!
   - Press **`cam_arm_hyper_tip`** squarely onto all 3 rod tips (`16 mm` deep until bottomed).
   - Cinch mini `2.5 mm` zip ties into the V-grooves of Rings `1`, `2`, `3` and the 3 tip sockets (closing each radial flexure slit cleanly onto the carbon rods!).
6. **Mount your camera & route the cable:**
   - Attach a **Logitech QuickCam / EMEET C960 / PIXY 2K** via a `1/4"-20` thumbscrew from inside the open `Ø 31 mm` tip bay, a **`32 × 32 mm` UVC module** via `4× M2 × 6` screws, and/or snap an **AI-Thinker `ESP32-CAM`** into the front cradle with 2 zip ties.
   - Snap the camera USB/power cable through the central cable guide loops in Rings `3 → 2 → 1`, down through `cam_arm_hyper_root`'s `Ø 12 mm` center bore, and out the rear `-X` exit with a gentle service loop across the pitch pivot.

---

## 7. Servo wiring

Use one power and control arrangement at a time. **Never connect an external UBEC or a Pi PWM output in parallel with J5 or J6.** Support the boom independently and disconnect power before changing cables.

### Rev E3 USB controller

**Hold fabrication and full-load use.** The [Rev E3 controller](../../cam_io/rev_e/README.md) targets **6.99 V** on each independent servo rail. The torque figures above are mechanical sizing assumptions. Available torque, simultaneous current, braking voltage and temperature still require measurements with these servos.

| Arm connection | Port | Pins from top to bottom in the [connector guide](../../cam_io/rev_e/media/E3-guide.png) |
|---|---|---|
| Base pan servo | J5 · PAN | GND, +6.99 V, buffered PWM |
| Yoke pitch servo | J6 · TILT | GND, +6.99 V, buffered PWM |
| Optional switches | J7–J14 · S1–S8 | Resistor-fed 3.3 V, GND, signal. [Two-wire example](../../cam_io/rev_e/media/E3-switch.svg) |

Verify each plug and wire against the [component view](../../cam_io/rev_e/media/E3-top.png). Supply J2 with protected 12 V DC, center positive, **5 A maximum total**. Switch the source off before connecting or removing the barrel plug. Never connect a servo directly to 12 V. Leave both accessory outputs unloaded for motor tests.

Connect J1 to the Linux computer for [USB programming](../../cam_io/rev_e/update/README.md) and [CAM1 commands](../../cam_io/firmware/README.md#central-computer). The camera itself needs its own power and data connection. Complete [bench qualification](../../cam_io/BRINGUP.md) and establish travel limits for each axis before attaching the arm. A software stop can leave the servo supplies energized.

### Legacy direct Raspberry Pi PWM

The existing Rust `picker-servos` driver (`pwm_cam_arm.rs`) uses the Pi pins below at 50 Hz. Its 500–2500 µs software range requires calibration for each axis. The presets in this table belong to that driver.

| Axis | Pi Pin / PWM Channel | Mechanical Range | Mission Control Presets |
|---|---|---|---|
| **Pan Servo #1** (Base) | **`GPIO12`** (`Pin 32`, `pwmchip0/pwm0`, ALT0) | **`-90° .. +90°`** | `0°` forward |
| **Pitch Servo #2** (Yoke) | **`GPIO13`** (`Pin 33`, `pwmchip0/pwm1`, ALT0) | **`0° .. 85°`** | `Forward = 20°` · `Home = 45°` · `Overhead = 75°` |

> [!CAUTION]
> For direct Pi PWM, power both servos from a dedicated regulated UBEC within the servo voltage rating. Size it for measured simultaneous peaks. Never use the Pi 5 V header for servo power. Connect only the common ground and the two PWM signals to the Pi (`dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4`). Leave J5 and J6 on the Rev E3 board disconnected in this configuration.

---

## 8. Automated Verification Summary

From [`checks/verify_results.json`](checks/verify_results.json):
- **FreeCAD B-rep & mesh validity:** `8 / 8` parts pass `isValid() == True`, `len(Solids) == 1`, `ZMin == 0.000 mm`, `trimesh.is_watertight == True`, `body_count == 1`, and `prusa-slicer --info` `manifold = yes` (`0` repaired facets).
- **Zero-support overhang audit:** **`8 / 8` parts have `0.0 mm²` overhang `> 45°`** (verified both geometrically and via single-plate Creality Print 7.2 slicing with `0` `;TYPE:Support` lines).
- **Measured STL bore accuracy:** Fit gauge `2.549 / 2.649 / 2.749 / 2.849 mm`; all **15 / 15** analytically tilted rod bores (`root`, `ring 1–3`, `tip`) measure **`2.699 mm`** vs `2.700 mm` nominal (`0.001 mm` error).
- **3D boolean interference (`manifold3d`):** **`0.000 mm³` across all `85 / 85` checks** (`15` rod×plate pairs, `9` tip webcam/thumbscrew/ESP32-CAM checks, `2` base/pan-servo checks, `27` pan-sweep checks at `-90°, 0°, +90°`, and `32` pitch-sweep checks at `0°, 30°, 60°, 85°`).

---

## 9. Regenerating CAD, Renders & K2 Plus Plate

```bash
# Rebuild all 8 STEP/STL parts + assembly STEP, run full verification, and render 4 Cycles PNGs + WebPs:
cd hardware/mechanical/cam_arm_hyperboloid
./src/make_all.sh

# Headlessly slice & audit the single-plate Creality K2 Plus PETG G-code:
python3 ./src/slice_k2plus_arm.py \
    --appimage /path/to/CrealityPrint-V7.2.0.5226-x86_64-Release.AppImage \
    --out-dir ./k2plus_petg_plates
```
