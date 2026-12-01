# Amazing Hand Dorsal Saddle Mount & Hand-Eye Camera Brackets (`STM32G431` Rev-B)

3D-printable (FDM PETG) dorsal saddle and `25°` / `45°` hand-eye camera brackets for mounting the **`28.0 × 34.0 × 1.6 mm` `STM32G431CBT6` 4-tier sensor PCB** (`hardware/fsr_usb_stm32g431/`) on the back of the Pollen Robotics **Amazing Hand** (right hand, both **Original `17.2 mm`** and **Enhanced `22.2 mm`** wrist versions) on the **SO-101** arm.

- **Zero glue, zero tape, zero new holes in Pollen's parts:** four `Ø 4.8 mm` locator pegs drop into the top shell's `Ø 5.0 mm` screw wells (`Z = 18.5 mm`) and four `2.5 × 22 mm` screws replace Pollen's `2.5 × 8 mm` screws into the existing `Ø 2.0 mm` rigid-frame pilots.
- **Purpose-fit for the `28.0 × 34.0 mm` `STM32G431CBT6` Rev-B board:**
  - Flat `Z = 35.0 mm` seat (`92.7%` outline support, `0.000 mm³` protrusion above seat) preserving the exact **`18.0 × 26.0 mm`** M2 brass heat-set insert pattern (`H1–H3`, `0.000 mm` offset against `fsr_usb_stm32g431.step`) and wrist-roll centerline (`board x = 14.0 mm` → `hand X = 24.5 mm`).
  - Two **`0.8 mm`-deep `USB_LEG_RELIEF` pockets** shifted `-1.0 mm` in Y (`hand Y = -64.4..-56.6 mm`) clear the `J5` USB-C pin-in-paste shell legs and locating pegs so the board lies dead flat.
  - Lowered rear **`J5` USB-C plug channel** (`Z = 32.5 mm`) and open rear anchor zone (`Z = 33.8 mm`) clear straight overmolds up to **`12.5 × 8.9 mm`** of any length (`0.45 mm` margin on a `12.5 × 8.0 × 30.0 mm` overmold).
  - Widened **`J1–J4` JST-GH 1.25 mm** right-angle cable grooves and right-flank camera-cable corridor (`X = 48.2 mm`) keep every plug `2.00 mm` above the seat and every cable **`≥ 1.75 mm`** clear of all four `Ø 8 mm` GH latch fingertip zones.
  - **`MK1` (`ZTS6216`) top-port MEMS microphone acoustic port stays 100% open to air** (`0.000 mm³` obstruction across `Ø 4 mm` all-parts aperture, `Ø 6 mm` mount/plug/cable cylinder, and a `60°` upward acoustic cone!).
  - **`SW1` (`BOOT`) tactile switch stays wide open** (`Ø 10 mm` vertical finger/stylus column = `0.000 mm³` obstruction) for **ST AN2606 Pattern 15 ROM USB-DFU flashing** (hold `SW1` while plugging USB-C for both first blank-board bring-up and subsequent reflashes).
  - **Both `D2` (Green `STAT`) and `D3` (Red `FAULT`) LEDs** have clear lines of sight from above, behind (`30°` up), and left-behind (`30°` up); **bottom `TP1–TP6` SWD/UART test pads** sit `≥ 6.67 mm` from every metal fastener and brass insert (zero shorting risk).
  - **Both `25°` and `45°` hand-eye camera brackets** clear the `28.0 × 34.0 mm` Rev-B PCB (`Y = -31.0 mm`), `U3` (`LSM6DSV` IMU), `U1` (`STM32G431CBT6`), and optional `J6` Qwiic footprint cleanly (**`2.72 mm`** for `25°`, **`3.00 mm`** for `45°` trimmed at `K1` `Y = -28.0 mm`).

Everything is generated parametrically in FreeCAD from [`src/params.py`](src/params.py) and verified with FreeCAD B-rep probes, `trimesh` + `manifold3d` 3D booleans directly against `fsr_usb_stm32g431.step`, and PrusaSlicer 2.9; full automated numbers live in [`checks/fit_report.md`](checks/fit_report.md). **Nothing has been printed and test-fitted on a physical hand yet.**

<p align="center">
  <img src="media/saddle_hero.png" width="49%" alt="Amazing Hand on SO-101 wrist with orange PETG dorsal saddle, 28x34 mm STM32G431 Rev-B sensor PCB, color-coded FSR cables, USB-C cable, and 25 degree hand-eye camera bracket.">
  <img src="media/saddle_closeup.png" width="49%" alt="Close-up dorsal view of the 28x34 mm STM32G431CBT6 PCB seated on the updated saddle showing open MK1 ZTS6216 top-port mic, SW1 BOOT button, LSM6DSV IMU, GH1.25 plugs and grooves, USB-C channel, and D2/D3 LEDs.">
</p>
<p align="center"><sub><b>Blender Cycles renders (not photos):</b> Full Amazing Hand + SO-101 wrist assembly with the updated dorsal saddle and 28 × 34 mm STM32G431 Rev-B PCB (left; Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>; SO-101 wrist Apache-2.0), and close-up of the board, connectors, MK1 mic, SW1 BOOT, and widened cable routing (right).</sub></p>

<p align="center">
  <img src="media/saddle_underside_cutaway.png" width="96%" alt="Two-panel technical view: left panel shows the conformal top-shell underside with 4 locator pegs and pocketed ribs alongside the top seat with USB-C shell-leg reliefs and M2/M3 brass heat-set inserts; right panel shows the STM32G431 PCB seated on the saddle with USB-C overmold clearance, GH1.25 plug clearance, unobstructed cyan MK1 top-port acoustic cone, and amber SW1 BOOT access column.">
</p>
<p align="center"><sub><b>Underside &amp; clearance detail:</b> Conformal underside ribs/pegs &amp; top-seat features including the -1.0 mm Y-shifted USB-C shell-leg reliefs (left), and isolated PCB-on-saddle clearance showing USB-C channel, GH1.25 plug clearance, open MK1 acoustic cone (cyan), and SW1 BOOT access column (amber) (right).</sub></p>

---

## Files & Verified STL / STEP Inventory

All printable STLs and STEPs are exported in **exact print orientation (`ZMin = 0.000 mm`)**. Metrics below come from [`checks/fit_report.md`](checks/fit_report.md) and [`checks/check_results.json`](checks/check_results.json) (PrusaSlicer 2.9 conservative PETG profile: `0.4 mm` nozzle, `0.20 mm` layers, `3` perimeters, `5` top / `4` bottom layers, `20%` gyroid, **supports OFF**).

| File (`.stl` / `.step`) | Print Size (mm) | Manifold / Overhang `> 45°` | PETG Mass &amp; Time¹ | What it fits |
|---|---|---|---:|---|
| [`fsr_saddle_original.stl`](fsr_saddle_original.stl) / [`.step`](fsr_saddle_original.step) | `78.7 × 99.5 × 60.0` | `yes` (`0` repaired) / **`0.0 mm²`** | `22.63 g` · `3h 06m` | **Original** Amazing Hand (`17.2 mm` wrist interface) + `28 × 34 mm` `STM32G431` PCB |
| [`fsr_saddle_enhanced.stl`](fsr_saddle_enhanced.stl) / [`.step`](fsr_saddle_enhanced.step) | `79.2 × 99.5 × 60.0` | `yes` (`0` repaired) / **`0.0 mm²`** | `22.48 g` · `3h 05m` | **Amazing Hand Enhanced** (`22.2 mm` wrist interface) + `28 × 34 mm` `STM32G431` PCB |
| [`camera_bracket_32mm_25deg.stl`](camera_bracket_32mm_25deg.stl) / [`.step`](camera_bracket_32mm_25deg.step) | `33.0 × 42.9 × 22.9` | `yes` (`0` repaired) / **`0.0 mm²`** | `5.99 g` · `39m 43s` | `32 × 32 mm` UVC module, `25°` pitch (approach view), `2.72 mm` clear of Rev-B PCB |
| [`camera_bracket_32mm_45deg.stl`](camera_bracket_32mm_45deg.stl) / [`.step`](camera_bracket_32mm_45deg.step) | `33.0 × 50.3 × 19.7` | `yes` (`0` repaired) / **`0.0 mm²`** | `6.13 g` · `40m 42s` | `32 × 32 mm` UVC module, `45°` pitch (grasp view), K1-trimmed **`3.00 mm`** clear of Rev-B PCB |
| [`assembly/fsr_mount_original_handframe.step`](assembly/fsr_mount_original_handframe.step) | Hand frame | Multi-solid CAD assembly | — | Saddle + `25°` bracket + populated `fsr_usb_stm32g431.step` + camera dummy + fasteners |
| [`assembly/fsr_mount_enhanced_handframe.step`](assembly/fsr_mount_enhanced_handframe.step) | Hand frame | Multi-solid CAD assembly | — | Enhanced-hand assembly with populated `fsr_usb_stm32g431.step` |
| [`checks/fit_report.md`](checks/fit_report.md) / [`check_results.json`](checks/check_results.json) | — | **`0` failed criteria** | — | Full B-rep, `manifold3d`, kinematic sweep, acoustic, access &amp; slicer verification |
| [`src/`](src/) | — | Parametric FreeCAD source | — | `params.py`, `build_mount.py`, `check_fit.py`, `check_mesh.py`, `slice_check.py`, `report.py`, `render_saddle.py` |

¹ Conservative PrusaSlicer 2.9 estimates (`25 mm/s` external perimeter, `1250 mm/s²` acceleration); modern input-shaper printers (MK4 / Bambu / Voron / Klipper) print `~2.5–3×` faster.

**Which hand variant do you have?** Measure the wrist interface along the arm axis: **`17.2 mm` deep = Original**, **`22.2 mm` deep = Enhanced**. The two saddles match each version's front peg coordinates (`S3/S4`, up to `0.8 mm` difference) and top-shell curvature.

---

## Exploded Assembly & Zero-Support Print Layout

<p align="center">
  <img src="media/saddle_exploded.png" width="49%" alt="Exploded assembly showing Amazing Hand, dorsal saddle, 5 brass heat-set inserts, 4 shell screws, 28x34 mm STM32G431 Rev-B PCB, 3 M2x4 screws, 25 degree camera bracket, 2 M3x8 screws, and 32x32 camera module.">
  <img src="media/saddle_print_layout.png" width="49%" alt="Zero-support print layout on a 250x210 mm bed showing the inverted seat-down dorsal saddle alongside both the 25 degree and K1-trimmed 45 degree hand-eye camera brackets.">
</p>
<p align="center"><sub><b>Assembly &amp; print bed:</b> Exploded hardware stack (left; Amazing Hand CAD CC BY 4.0) and zero-support print orientation on a 250 × 210 mm bed (right).</sub></p>

### Print Settings
- **Material:** **PETG strongly recommended** (stronger Z-layer bonding for the upright `60 mm` thumb-cable U-channel arm and resists creep near warm servos); PLA works indoors.
- **Nozzle / layers / walls:** `0.4 mm` nozzle, **`0.20 mm` layer height**, **`3` perimeters**, `5` top / `4` bottom solid layers, **`20%` gyroid infill**.
- **Orientation:** Print every `.stl` **exactly as exported** (`ZMin = 0`): saddle **seat-face down** (pegs and thumb arm pointing up); camera brackets **plate rear-face down**.
- **Supports:**
  - **Saddle (`original` / `enhanced`): OFF.** All underside pockets print open-upwards, and every recessed feature near the bed (`2.8 / 4.4 mm` cable grooves, `3.0 mm` zip-tie tunnels, two-layer sacrificial counterbore bridges, `15 mm` USB channel, and `3.4 mm` USB-leg reliefs) is a short anchored bridge. Ignore PrusaSlicer's generic bridge-anchor stability notice (`0.0 mm²` overhang facets `> 45°`).
  - **`25°` bracket: OFF** (`0.0 g` auto-support, `0.0 mm²` overhang `≥ 45°`, teardrop screw holes).
  - **`45°` bracket: OFF** on well-cooled printers (`0.0 mm²` overhang `> 45°`; its base top and K1 rear trim face the bed at exactly `45°`), or **ON (automatic)** (`+0.2 g`) for extra-clean base underside surfaces.

---

## Fasteners, Cables & Hardware BOM (One Hand)

| Qty | Part | Where | Notes |
|---:|---|---|---|
| 4 | **`2.5 × 22 mm` pan-head thread-forming screw for plastics** (PT / WN 1411, head `Ø ≤ 5.0`) or `M2.5 × 22` | Saddle → hand (`S1–S4`) | Replaces Pollen's `2.5 × 8` screws; `5.5 mm` thread engagement, tip `1.7 mm` above pilot bottom (`2.5 × 20` also fits; `25 mm` bottoms out). Snug by hand! |
| 3 | **M2 heat-set insert**, length `≤ 3.2 mm`, OD `3.5–3.6 mm` | Saddle PCB seat (`H1–H3`) | Hole `Ø 3.2 × 3.2 mm` (set `INSERT_M2_HOLE_D = 2.9` for OD `3.2 mm` inserts) |
| 3 | **`M2 × 4 mm` screw**, head `Ø ≤ 4.0 mm` | `STM32G431` PCB → saddle | **`M2 × 4` only** (`2.4 mm` thread in insert; `M2 × 5` bottoms out!) |
| 2 | **M3 heat-set insert**, length `≤ 4.5 mm`, OD `4.2–4.6 mm` | Saddle camera pad (`C1, C2`) | Hole `Ø 4.0 × 4.5 mm` |
| 2 | **`M3 × 8 mm` SHCS** (ISO 4762) | Camera bracket → saddle | Fit `C2` (front) before mounting the camera module |
| 4 | **`M2 × 6 mm` self-tapping** (Feetech servo screws) | Camera module → bracket | `Ø 1.8 mm` pilots on `27 mm` square (`CAM_HOLE_SQ = 28` if yours is `28 mm`) |
| ~16 | **`2.5 × 100 mm` zip ties** | 7 saddle anchors + 2 thumb-arm slots + 1 bracket tie + fingers | Thread down one slot, through tunnel, up opposite slot |
| 1 | **`3.6 × 150 mm` zip tie** (`≤ 1.3 mm` thick) | Rear USB anchor | Bundles board USB-C + camera USB cables |
| 5 | **JST GH 1.25 mm 2-pin pre-crimped cable**, single-ended, 28 AWG, `300 mm` (1 spare) | FSR400B → `J1–J4` | Must be latching **JST GH** (not Molex PicoBlade). Cut lengths below; see [`../../docs/fsr_wiring.md`](../../docs/fsr_wiring.md) |
| 1 | **Silicone-jacket USB-C cable** (straight plug) | `J5` → host PC | Overmold up to `12.5 mm` wide × `8.9 mm` thick, any length |
| 1 | `32 × 32 mm` UVC hand-eye camera module *(optional)* | `25°` or `45°` bracket | `27 mm` M2 hole square |

**Verified FSR cable cut lengths** (connector face to fingertip solder joint: open route + `41.3 mm` MCP/PIP flex allowance + `15 mm` margin; [`checks/fit_report.md`](checks/fit_report.md) §9):

| `J1` (`F1` Thumb) | `J2` (`F2` Index) | `J3` (`F3` Middle) | `J4` (`F4` Ring) |
|---:|---:|---:|---:|
| **`280 mm`** | **`205 mm`** | **`210 mm`** | **`205 mm`** |

---

## Step-by-Step Assembly

1. **Heat-set inserts:** Melt the `3 × M2` inserts (`H1–H3`) and `2 × M3` inserts (`C1, C2`) straight down flush with the flat top face (`~230 °C` for PETG). Verify nothing stands proud of `Z = 35.0 mm`.
2. **Mount saddle on the Amazing Hand:** Remove Pollen's four `2.5 × 8 mm` top-shell screws (leave the top shell seated), drop the saddle's four `Ø 4.8 mm` pegs into `S1–S4`, verify zero rock, and snug down `4 × 2.5 × 22 mm` screws through the counterbores.
3. **Mount the `28.0 × 34.0 mm` `STM32G431` Rev-B PCB:** Seat the board flat onto the saddle with `J5` USB-C facing the wrist/arm and `J1/J2` (`F1/F2`) on the left (thumb) side. Confirm the `J5` through-hole shell legs drop cleanly into the two `0.8 mm` relief pockets, then tighten `3 × M2 × 4 mm` screws at `H1–H3`.
4. **DFU flash & bring-up check:** Hold **`SW1` (`BOOT`)** through the open top access zone while plugging in USB-C to enter ST ROM USB-DFU (`0483:df11`, AN2606 Pattern 15 — required for both brand-new blank boards and subsequent reflashes). Verify both `D2` (Green `STAT`) and `D3` (Red `FAULT`) LEDs are clearly visible from above and behind, and confirm **`MK1` (`ZTS6216`)** top acoustic port between `J1` and `J2` is completely unobstructed.
5. **Plug and route FSR cables (`J1–J4`):** Click each latching JST GH plug into `J1–J4` (leaving `2–3 mm` slack before the first tie), press into the saddle grooves, tie at each anchor (`F1` down the left U-channel arm with two arm ties; `F2` left-front; `F3` right-front; `F4` right-rear), and route dorsally onto each finger with **flat-folded** `≥ 22 mm` MCP and `≥ 20 mm` PIP slack loops (see [`../../docs/fsr_wiring.md`](../../docs/fsr_wiring.md)).
6. **USB-C strain relief:** Seat the straight USB-C plug into `J5` and tie the cable at the rear anchor (`3.6 mm` tie) with a `~120 mm` service loop across the SO-101 wrist-roll joint.
7. **Hand-eye camera bracket *(optional)*:** Bolt either `25°` or `45°` bracket onto `C1/C2` with `2 × M3 × 8 mm` (**`C2` front first**, then `C1` through the leg slot), attach the `32 × 32 mm` module (`4 × M2 × 6 mm`), tie the camera USB cable to the bracket's right leg, run it along the `X = 48.2 mm` right-flank groove (shared zip tie at `F4` anchor, then `CAM` anchor, then rear USB anchor), and confirm it stays clear of the `F3`/`F4` latches and `MK1`.

---

## Automated Verification Summary (`0` Failed Criteria)

From [`checks/fit_report.md`](checks/fit_report.md) across **both hand versions** (`original` `17.2 mm` + `enhanced` `22.2 mm`) and **both camera brackets** (`25°` + `45°`):

| Verification Check | Result (Original / Enhanced) |
|---|---|
| **STL watertightness &amp; PrusaSlicer `--info`** | **`4 / 4` STLs:** `watertight=True`, `is_volume=True`, `bodies=1`, `manifold=yes`, `repaired=0`, **`0.0 mm²`** overhang `> 45°`, `ZMin = 0.000 mm` |
| **Exact OCC B-rep (`fsr_usb_stm32g431.step`, all 196 solids)** | **`0.000 mm³`** vs. saddle (`0.000 mm` M2 hole-to-insert offset, `92.7%` seat support, `0.000 mm³` above seat); **`2.724 mm`** clear of `25°` bracket; **`3.000 mm`** clear of `45°` bracket |
| **`manifold3d` 3D boolean (17/17 watertight PCB component solids)** | **`0.000 mm³`** solid interference for `board`, `J1–J4`, `J5` (4 solids), `SW1` (3 solids), `U1`, `MK1` (2 solids), and `U3` (2 solids) vs. saddle, `25°`/`45°` brackets, cameras, and all hand/finger parts |
| **`MK1` (`ZTS6216`) top-port acoustic port clearance** | **`0.000 mm³`** obstruction across `Ø 4 mm` vertical aperture (incl. PCB), `Ø 6 mm` vertical cylinder (mount/plugs/cables), and `60°` (`h = 30 mm`) upward acoustic cone |
| **`SW1` (`BOOT`, AN2606 Pattern 15) &amp; `J1–J4` latch access** | **`0.000 mm³`** blocked (`Ø 10 mm` BOOT, `Ø 8 mm` latches, all PCB &amp; accessible shell screws); `CAM`/`USB` cables **`≥ 1.75 mm`** clear of all latch, BOOT &amp; MK1 zones |
| **`D2` (Green `STAT`) &amp; `D3` (Red `FAULT`) LED visibility** | **`6 / 6` CLEAR** (above, behind `30°` up, left-behind `30°` up) with both brackets |
| **Bottom `TP1–TP6` test-pad metal fastener isolation** | **`≥ 6.67 mm`** insulating PETG gap (`6.67–9.89 mm`) from every M2/M3 brass insert and screw |
| **Plug &amp; shell-leg clearances** | `J1–J4` GH plugs **`2.00 mm`** above seat; `12.5 × 8.0 × 30 mm` `J5` USB-C overmold **`0.45 mm`** clear of anchor zone (`1.75 mm` above channel); `3.74–3.87 mm` floor under `USB_LEG_RELIEF` |
| **Pegs, screws &amp; peg necks** | `0.10 mm` peg/well play, `5.5 mm` thread engagement (`1.7 mm` tip clearance), peg necks **`≥ 1.85 mm`** (Original) / **`≥ 1.70 mm`** (Enhanced) (`≥ 1.50 mm` criterion) |
| **Finger sweeps (flexion, extension, `±30°` abduction)** | **`≥ 7.2 mm`** / **`≥ 6.9 mm`** to saddle, **`≥ 16.3 mm`** to PCB/plugs/brackets/cables |
| **Camera keep-outs `K1`/`K2` &amp; SO-101 wrist sweeps** | **`0.000 mm³`** violations in `K1`/`K2`; SO-101 `360°` roll **`≥ 14.9 mm`** / **`≥ 15.1 mm`**, **`0`** mount-only flex collisions (`-95°..+90°`) |

---

## Regenerating From Source

```bash
cd hardware/mechanical/hand_saddle
PYTHON=~/.cache/picker-mech/bin/python src/make_all.sh
```

Requires FreeCAD 1.x (`freecadcmd`), PrusaSlicer 2.6+ (`prusa-slicer`), and a Python environment with `numpy scipy trimesh manifold3d rtree` (plus Blender + `kicad-cli` + ImageMagick for `src/render_saddle.py`). Override `PCB_STEP=/path/to/fsr_usb_stm32g431.step` if building outside a merged checkout. `src/fetch_cad.sh` fetches Pollen Robotics' Amazing Hand (`3e82410` / `31bfc54`) and TheRobotStudio's SO-ARM100 (`141aea7`) at pinned commits into `~/.cache/picker-cad`.

---

## Licence & Attribution

The parametric CAD scripts in [`src/`](src/), the camera brackets, and the verification reports are the picker project's own work under the MIT licence ([`LICENSE`](../../../LICENSE)).

**Derived saddle geometry attribution (CC BY 4.0):** The saddle underside and locator pegs are computed directly from Pollen Robotics' `R-Top_Shell` STEP files, so `fsr_saddle_*.stl/.step` and `assembly/*.step` carry this notice:

> Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, licensed CC BY 4.0, https://creativecommons.org/licenses/by/4.0/; changes were made.

See [`../../THIRD_PARTY.md`](../../THIRD_PARTY.md) for full third-party credits (Pollen Amazing Hand CC BY 4.0, SO-ARM100 Apache-2.0, KiCad 3D component models CC BY-SA 4.0). The legacy Rev-A `24 × 32 mm` CH32X035 saddle archive remains in [`../../fsr_usb_ch32x035/mechanical/`](../../fsr_usb_ch32x035/mechanical/README.md).
