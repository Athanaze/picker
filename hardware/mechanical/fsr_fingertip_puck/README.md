# Amazing Hand Fingertip FSR400B Actuator Puck & Tail Strain-Relief Sleeve

3D-printable **soft TPU `85A–95A`** fingertip actuator pucks, a slip-on **Amazing Hand fingertip cap with integrated `Ø 4.40 mm` actuator boss & smooth `R = 7.20 mm` flex-tail strain-relief channel**, a **contoured rigid PETG backing shim**, and an optional **2-cavity PETG silicone casting mold (`Shore 00-30 / 10A`)** for the Interlink **`FSR400B Short Tail`** tactile sensors.

### Why Every Ripe-Raspberry Gripper Needs an Actuator Puck

1. **Eliminates the bare `~20 g` spacer dead-zone → `0.016 g` resolution:** Full-board `openEMS` + `ngspice-47` co-simulation ([`../../fsr_usb_stm32g431/sim/openems/README.md`](../../fsr_usb_stm32g431/sim/openems/README.md)) proved that the sensitivity floor below `~20 g` is **mechanical, not electrical** — an unpreloaded `FSR400B` has an internal spacer actuation knee around `20 g` (`GRAPH_RF` starts at `26 g = 180 kΩ`). With a mild **`~26 g` (`0.255 N`) TPU dome preload** (zeroed cleanly via `fsr-hand calibrate`), incremental touch operates 100% inside Interlink's digitized `GRAPH_RF` curve and resolves down to **`0.016 g` (`0.16 mN`) at `4×` ADC oversampling** (`+1 g → +151.5 mV = +188 LSB`, `51.4 dB` SNR).
2. **Prevents load bridging onto the outer adhesive ring:** A soft raspberry (`Ø 16–22 mm`) pressed onto a bare `FSR400B` spreads its load across the `Ø 7.62 mm` outer spacer ring, bypassing the recessed **`Ø 5.08 mm` active circle**. Both Part A and Part B concentrate 100% of the touch force through a flat concentric **`Ø 4.40 mm` inner actuator boss** (**`0.340 mm` radial margin** inside `Ø 5.08 mm`, **`0.35–0.37 mm` annular air relief** over the outer spacer ring) while presenting a gentle, wide **`Ø 9.0 mm` curved berry pad** that protects fragile drupelets from bruising.
3. **Keeps the `FSR400B` dead-flat & protects the fragile polyester flex tail:** The Amazing Hand `Distal_Shell` palmar pad has a `~11.9 mm` lateral curvature (`~0.70 mm` bow across `Ø 8 mm`), which unevenly stresses a flat `0.30 mm` PET sensor. The companion contoured rigid PETG backing shim provides a dead-flat pedestal, while Part B's sculpted **pure-developable `R = 7.20 mm` (`≥ 4.0 mm`) lateral strain-relief channel** guides the `4.1 mm` flex tail cleanly off the palmar grasping pad to an open lateral pin bay backed by an **integrated `28°`-gabled proximal zip-tie anchor** — so wire tugs never crease the tail or pull the `2.54 mm` crimped pins.

Everything is generated parametrically in FreeCAD from [`src/params.py`](src/params.py) directly against Pollen Robotics' `Amazing Hand Parts - Distal_Shell.step` (`3e82410`, CC BY 4.0) and verified with `trimesh` + `manifold3d` 3D booleans and **PrusaSlicer 2.9**; full automated numbers live in [`checks/fit_report.md`](checks/fit_report.md) and [`checks/check_results.json`](checks/check_results.json). **Nothing has been printed and test-fitted on a physical hand yet.**

<p align="center">
  <img src="media/puck_assembly_hero.png" width="98%" alt="Two-panel Blender Cycles render: left panel shows the exploded Amazing Hand fingertip tactile stack (Distal bone, Distal_Shell, contoured PETG backing shim, FSR400B Short Tail with R=7.20 mm curved tail, translucent TPU fingertip sleeve, and standalone Part A dome pucks); right panel shows the assembled translucent TPU fingertip sleeve with concentric Ø 4.40 mm boss over the active zone, twisted 28 AWG cable, and proximal zip-tie strain relief.">
</p>
<p align="center"><sub><b>Blender Cycles studio render (not a photo):</b> Exploded Amazing Hand fingertip tactile stack alongside standalone Part A dome pucks (left) and assembled translucent TPU sleeve with integrated <code>R = 7.20 mm</code> tail relief, <code>1 turn/cm</code> twisted <code>28 AWG</code> harness, and <code>2.5 mm</code> zip-tie collar anchor (right). Amazing Hand CAD by Pollen Robotics (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).</sub></p>

<p align="center">
  <img src="media/puck_cross_section_and_print.png" width="98%" alt="Two-panel technical studio sheet: left panel shows the Y=81.0 mm palmar cross-section proving the Ø 4.40 mm inner actuator boss sits strictly concentric inside the Ø 5.08 mm active circle with 0.34 mm radial margin and 0.37 mm annular spacer-ring air relief plus R=7.20 mm tail bend radius, alongside the Part A dome puck cutaway; right panel shows all four printable parts in exact zero-support ZMin=0.000 mm print-bed orientation with verified PrusaSlicer 2.9 mass and print time.">
</p>
<p align="center"><sub><b>Cross-section audit &amp; print bed:</b> True <code>Y = 81.0 mm</code> cutaway confirming <code>Ø 4.40 mm</code> boss &lt; <code>Ø 5.08 mm</code> active zone &lt; <code>Ø 7.62 mm</code> outer spacer ring + <code>R = 7.20 mm</code> flex-tail arc (left), and exact zero-support print orientation (<code>ZMin = 0.000 mm</code>, supports OFF) on a dark PEI plate (right).</sub></p>

---

## Files & Verified STL / STEP Inventory

All printable parts are exported in **exact print orientation (`ZMin = 0.000 mm`)**, verified **100% watertight manifold (`0` repaired facets)** with **`0.0 mm²` unsupported overhang (`> 45°` or horizontal ceilings)** and **`0.0 mm` PrusaSlicer 2.9 `45°` auto-support**.

| File (`.stl` / `.step`) | Material &amp; Profile | Print Size `X × Y × Z` (`mm`) | `ZMin` (`mm`) | Watertight / Repaired / Overhang | Mass &amp; Time¹ | Purpose |
|---|---|---|---:|---|---:|---|
| [`fsr400b_dome_puck.stl`](fsr400b_dome_puck.stl) / [`.step`](fsr400b_dome_puck.step) | **TPU `85A–95A`** (`0.20 mm`, supports OFF) | `9.0 × 9.0 × 3.55` | `0.000` | `Yes` / `0` / **`0.0 mm²`** | **`0.18 g`** · `2m 5s` | **Part A:** Standalone actuator puck (`Ø 4.40 mm` boss, `Ø 7.90 mm × 0.35 mm` recessed alignment skirt + `4.8 mm` tail notch, `Ø 9.0 mm` berry pad — rotate `180°` for left/right exit) |
| [`fingertip_fsr_sleeve.stl`](fingertip_fsr_sleeve.stl) / [`.step`](fingertip_fsr_sleeve.step) | **TPU `85A–95A`** (`0.20 mm`, supports OFF) | `26.8 × 27.4 × 30.8` | `0.000` | `Yes` / `0` / **`0.0 mm²`** | **`4.33 g`** · `37m 35s` | **Part B (`+X` right-exit):** Slip-on Amazing Hand fingertip cap (`Distal_Shell` exact fit, integrated `Ø 4.40 mm` boss, `R = 7.20 mm` tail channel &amp; `28°`-gabled zip-tie anchor). **Right Hand: `3×` (`F1` Thumb, `F3` Middle, `F4` Ring)** |
| [`fingertip_fsr_sleeve_mirror.stl`](fingertip_fsr_sleeve_mirror.stl) / [`.step`](fingertip_fsr_sleeve_mirror.step) | **TPU `85A–95A`** (`0.20 mm`, supports OFF) | `26.8 × 27.4 × 30.8` | `0.000` | `Yes` / `0` / **`0.0 mm²`** | **`4.32 g`** · `38m 27s` | **Part B-Mirror (`-X` left-exit):** Exact `X = 0` mirror of Part B for outward left-flank routing. **Right Hand: `1×` (`F2` Index)** *(Left Hand: `3×` mirror + `1×` standard)* |
| [`fsr400b_silicone_mold.stl`](fsr400b_silicone_mold.stl) / [`.step`](fsr400b_silicone_mold.step) | **PETG** (`0.20 mm`, supports OFF) | `46.0 × 50.0 × 9.2` | `0.000` | `Yes` / `0` / **`0.0 mm²`** | **`9.42 g`** · `50m 26s` | **Part C:** 2-cavity zero-support mold plate (true spherical berry-dome base + core lid w/ diagonal dowels &amp; vents) for **`Shore 00-30 / 10A`** silicone pucks |
| [`fsr400b_backing_shim.stl`](fsr400b_backing_shim.stl) / [`.step`](fsr400b_backing_shim.step) | **PETG** (`0.20 mm`, supports OFF) | `8.4 × 8.4 × 1.3` | `0.000` | `Yes` / `0` / **`0.0 mm²`** | **`0.06 g`** · `42s` | **Companion:** Contoured rigid backing pedestal matching `Distal_Shell` curvature (`0.42 mm` center, `X`-symmetric — fits all 4 fingers!) so the `FSR400B` mounts dead-flat |
| [`checks/fit_report.md`](checks/fit_report.md) / [`check_results.json`](checks/check_results.json) | — | — | — | **`0` failed criteria** | — | Full `trimesh`, `manifold3d`, boss concentricity &amp; PrusaSlicer 2.9 verification (`5/5` STLs, `14/14` boolean pairs) |
| [`src/`](src/) | — | — | — | Parametric FreeCAD source | — | `params.py`, `build_puck.py`, `check_fit.py`, `render_puck.py`, `fetch_cad.sh`, `make_all.sh` |

¹ Conservative PrusaSlicer 2.9.6 estimates (`20–25 mm/s` TPU external perimeters, `800 mm/s²` accel for TPU; `25–45 mm/s`, `1250 mm/s²` for PETG). A full 4-finger Right-Hand set (`3×` standard + `1×` mirrored sleeve + `4×` backing shims) uses **`17.31 g` TPU (`2h 31m`) + `0.24 g` PETG (`2m 48s`)**.

---

## Amazing Hand 4-Finger Symmetry &amp; Exact Sleeve Quantities (`F1–F4`)

Verified directly against Pollen Robotics' `AmazingHand` (`3e82410`), `AmazingHand-Enhanced` (`31bfc54`), and official MuJoCo assemblies (`AH_Right/mjcf/robot.xml` &amp; `AH_Left/mjcf/robot.xml`):

- **All 4 fingers share identical fingertip hardware:** Thumb (`F1`), Index (`F2`), Middle (`F3`), and Ring (`F4`) all use the **exact same single** `Amazing Hand Parts - Distal_Shell.step` and `Distal.step` across both Original (`17.2 mm`) and Enhanced (`22.2 mm`) versions, and both Right and Left hands.
- **Exact `X = 0` bilateral symmetry:** `Distal_Shell` (`max_err = 0.0053 mm`, `mean = 0.0002 mm`) and `Distal` (`0.0000 mm`) are mirror-symmetric across `X = 0`, so `fsr400b_backing_shim` fits all 4 fingers identically and `fingertip_fsr_sleeve_mirror.stl` matches `Distal_Shell` with the same `0.000 mm³` interference and `0.28 mm` slip-fit clearance.
- **Why pairing Standard (`+X`) + Mirrored (`-X`) sleeves matters for wire routing (`J1–J4`):**

| Finger (Right Hand) | PCB Jack | Recommended Sleeve | Tail Exit Direction (Hand Frame) | Routing &amp; Inter-Finger Clearance Benefit |
|---|---|---|---|---|
| **`F1` Thumb** | `J1` (left-rear, down thumb arm) | **`fingertip_fsr_sleeve.stl`** (`+X`) | Outer radial-dorsal (`-X_hand, +Z_hand`) | Keeps pin bay &amp; zip-tie outside the palm/berry pinch cavity (`7.1 mm` closer straight to thumb guide arm) |
| **`F2` Index** | `J2` (left-front) | **`fingertip_fsr_sleeve_mirror.stl`** (`-X`) | Outer radial left (`-X_hand`) | Exits cleanly away from Middle finger straight to `J2` — **leaves Index–Middle pinch gap 100% clear!** |
| **`F3` Middle** | `J3` (right-front) | **`fingertip_fsr_sleeve.stl`** (`+X`) | Right flank (`+X_hand`) | Aligns with right-side `J3` (`2.6 mm` shorter); pairs smooth blank wall against Index (`0` fairings in Index–Middle gap) |
| **`F4` Ring** | `J4` (right-rear) | **`fingertip_fsr_sleeve.stl`** (`+X`) | Outer ulnar right (`+X_hand`) | Exits cleanly on outer right flank straight to `J4`; pairs smooth blank wall against Middle (never two fairings face-to-face) |

- **Exact print quantities for one Right Amazing Hand:** **`3×` `fingertip_fsr_sleeve.stl`** + **`1×` `fingertip_fsr_sleeve_mirror.stl`** + **`4×` `fsr400b_backing_shim.stl`** *(tip: print `+1` spare of each sleeve &amp; `+2` spare backing shims while TPU/PETG is loaded — adds only `~8.7 g` TPU! For a **Left Amazing Hand**, invert the count: `3×` mirrored + `1×` standard).*

---

## Print Settings

### Parts A & B — Soft TPU `85A–95A` (`fsr400b_dome_puck.stl`, `fingertip_fsr_sleeve.stl`, `fingertip_fsr_sleeve_mirror.stl`)
- **Filament:** Shore **85A** (extra berry-gentle) or **95A** TPU (easiest on direct-drive extruders; dry thoroughly at `50 °C` for `4 h` to avoid stringing inside the `Ø 4.4 mm` boss relief).
- **Nozzle / layers / walls:** `0.4 mm` nozzle, **`0.20 mm` layer height**, **`3` perimeters**, `4` top / `4` bottom layers, **`20%` gyroid infill**, **`225 °C`** nozzle / **`50 °C`** textured PEI bed (use glue stick as a release agent on smooth PEI!).
- **Speed / retraction:** `20–25 mm/s` perimeters, `15 mm/s` first layer, minimal retraction (`0.4–0.8 mm` direct drive) to avoid buckling soft filament.
- **Orientation & supports:** Print **exactly as exported (`ZMin = 0.000 mm`)**, **Supports OFF**, **Brim OFF**:
  - `fsr400b_dome_puck.stl`: berry contact pad down (`Ø 5.2 mm` flat crest, `≤ 41°` crowned dome), `Ø 4.40 mm` boss & recessed `Ø 7.90 mm` skirt facing UP.
  - `fingertip_fsr_sleeve.stl` & `fingertip_fsr_sleeve_mirror.stl`: **Tip-Down** (`Ø 9 mm` rounded nose pad on bed, `≤ 36°` outer walls, `41.0°` inner boss frustum, `28°`-gabled zip-tie tunnel roof, open proximal collar facing UP).

### Part C & Backing Shim — Rigid PETG (`fsr400b_silicone_mold.stl`, `fsr400b_backing_shim.stl`)
- **Filament:** PETG (smooth mold release, zero creep under clamping pressure; PLA also works).
- **Settings:** `0.4 mm` nozzle, **`0.20 mm` layer height** (or `0.12 mm` for an even silkier cast-silicone dome surface), `3` perimeters, `5` top / `4` bottom layers, `20%` gyroid, **`240 °C` / `85 °C`**, **Supports OFF**.

---

## Step-by-Step Assembly

### Option 1 — Full Protection & Tail Strain Relief (Recommended: Part B Sleeve + Backing Shim)
1. **Seat the rigid backing shim:** Wipe the palmar pad of the Amazing Hand `Distal_Shell` (~`12 mm` from tip, centered at `Y = 81.0 mm`) with IPA. Bond one PETG `fsr400b_backing_shim` (curved side against `Distal_Shell`, dead-flat `Ø 8.4 mm` face outward) with a drop of flexible silicone adhesive or thin non-foam double-sided film tape (`≤ 0.10 mm`). Verify zero rock.
2. **Mount the `FSR400B Short Tail`:** Center the `Ø 7.62 mm` sensor disc flat onto the `Ø 8.4 mm` backing shim using `≤ 0.10 mm` non-foam double-sided film tape (no air bubbles or grit; **never seal the tail's end air vent**). Orient the `4.1 mm` flex tail laterally (**`+X`** on `F1` Thumb / `F3` Middle / `F4` Ring for `fingertip_fsr_sleeve.stl`, **`-X`** on `F2` Index for `fingertip_fsr_sleeve_mirror.stl`) and curve it gently around the finger flank (`R ≈ 7.2 mm`).
3. **Terminate the `2.54 mm` pins:** Attach the `1 turn/cm` twisted `28 AWG` `JST GH 1.25 mm` harness using **Method 1 zero-heat `2.54 mm` female Dupont pigtails** (see [`../../SHOPPING_LIST.md` §3](../../SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) and [`../../docs/fsr_wiring.md`](../../docs/fsr_wiring.md)) and insulate cleanly with plain (non-adhesive) heat-shrink.
4. **Slip on `fingertip_fsr_sleeve` / `fingertip_fsr_sleeve_mirror`:** Align the sleeve's open proximal-lateral tail channel with the curved FSR tail and slide the TPU sleeve smoothly onto `Distal_Shell` until seated gently at the tip. Confirm the `2.54 mm` pin joint sits cleanly inside the open lateral pin bay (off the palmar grasping face) and the `Ø 4.40 mm` inner boss rests over the active zone.
5. **Lock strain relief with a `2.5 mm` zip tie:** Route the twisted `28 AWG` pair straight back from the pin bay along the dorsal-lateral shoulder, thread one `2.5 × 100 mm` zip tie through the sleeve's **`28°`-gabled collar tunnel**, and cinch snugly (without crushing the insulation). Tug-test lightly: force must pull into the TPU sleeve collar, never the FSR pins.
6. **Zero preload & calibrate:** Run `fsr-hand stream --units kohm` (check mild steady baseline preload `~20–35 g` and smooth monotonic drop on light feather touch), then calibrate each finger in place:
   ```bash
   fsr-hand calibrate --channel 1 --out cal.json
   ```

### Option 2 — Minimal Retrofit (Part A Standalone TPU Dome Puck or Cast Silicone Puck)
1. Mount `fsr400b_backing_shim` + `FSR400B Short Tail` flat on the fingertip per steps 1–3 above, and secure the twisted wire with a `2.5 mm` zip tie around the distal phalanx.
2. Place a tiny `Ø 3.5 mm` dot of thin double-sided film tape (`≤ 0.10 mm`) or soft silicone adhesive ONLY on the center of the `Ø 4.40 mm` boss face (never in the annular spacer relief groove!).
3. Align the `4.80 mm` skirt notch with the exiting flex tail and press `fsr400b_dome_puck` concentrically onto the `Ø 7.62 mm` FSR400B disc — the `Ø 7.90 mm × 0.35 mm` recessed alignment skirt self-centers it to `< 0.15 mm` while keeping `0.05 mm` bottom clearance to the backing shim so the skirt never shunts load.

### Casting Ultra-Soft `Shore 00-30 / 10A` Silicone Pucks (Part C Mold)
1. Lightly spray both printed PETG halves of `fsr400b_silicone_mold` with silicone mold release (or brush a whisper-thin film of petroleum jelly / IPA-thinned dish soap).
2. Mix two-part platinum-cure silicone (e.g., Smooth-On **Ecoflex 00-30** or **Dragon Skin 10A**), degas if available, and overfill both spherical base cavities slightly into the overflow moats.
3. Flip the core lid `180°`, register the two asymmetric diagonal `Ø 4.0 mm` dowel pins into the `Ø 4.35 mm` base sockets, press slowly until excess silicone & air bleed cleanly through the `Ø 1.40 mm` top vents, and clamp lightly with two rubber bands or binder clips seated in the `45°` side chamfers.
4. Cure per silicone datasheet, demold, trim the tiny `Ø 1.4 mm` vent sprue flush inside the annular relief groove, and install exactly like Part A!

---

## Automated Verification Summary (`0` Failed Criteria)

Full machine-readable audit in [`checks/check_results.json`](checks/check_results.json) and human-readable tables in [`checks/fit_report.md`](checks/fit_report.md):

| Check Category | Verified Result |
|---|---|
| **Watertight manifold & `ZMin`** | **`5 / 5` STLs:** `watertight=True`, `is_volume=True`, PrusaSlicer `manifold=yes`, **`0` repaired facets**, **`ZMin = 0.000 mm`** |
| **Zero-support printability (PrusaSlicer 2.9.6)** | **`5 / 5` STLs:** **`0.0 mm²`** overhang `> 45°`, **`0.0 mm²`** horizontal ceilings, **`0.0 mm`** extruded auto-support at `45°` (worst facet anywhere on standard/mirrored sleeve = `41.6°` from vertical) |
| **`manifold3d` 3D boolean interference** | **`14 / 14` assembled pairs = `0.000 mm³`** (`sleeve` & `sleeve_mirror` vs `Distal_Shell`, `Distal` bone, `FSR400B` disc+tail+pins, `backing_shim`; `backing_shim` vs `Distal_Shell` & `FSR400B`; `FSR400B` vs `Distal_Shell`; `Part A` vs `FSR400B` & `backing_shim`; digitally mated `Part C` mold base vs lid) |
| **Boss concentricity & spacer-ring margin** | **Part A, Part B & Part B-Mirror:** `Ø 4.400 mm` flat boss (`0.0000 / 0.0005 mm` center offset), **`0.340 mm`** radial margin inside `Ø 5.08 mm` active circle (`≥ 0.30 mm`), Part B/B-Mirror frustum root `Ø 5.040 mm < Ø 5.08 mm`, **`0.350 / 0.370 mm`** axial air relief over outer spacer ring |
| **Flex-tail bend radius** | **`R = 7.20 mm`** pure cylindrical developable bend (`+80%` above `R ≥ 4.00 mm` floor; `0.55 mm` radial channel clearance — zero creasing, unblocked air vent; verified on both `+X` and `-X` exits) |

---

## Regenerating From Source

```bash
cd hardware/mechanical/fsr_fingertip_puck
PYTHON=~/.cache/picker-build/venv-mech/bin/python src/make_all.sh
```

Requires FreeCAD 1.x (`freecadcmd`), PrusaSlicer 2.9 (`prusa-slicer`), a Python environment with `numpy scipy trimesh manifold3d`, and Blender 4+/5+ with system `PIL` for `src/render_puck.py`. `src/fetch_cad.sh` fetches Pollen Robotics' `AmazingHand` STEP files at pinned commit `3e8241074d` into `~/.cache/picker-cad`.

---

## Licence & Attribution

The parametric CAD scripts in [`src/`](src/), Part A (`fsr400b_dome_puck`), Part C (`fsr400b_silicone_mold`), verification reports, and renders are the picker project's own work under the MIT licence ([`LICENSE`](../../../LICENSE)).

**Derived fingertip geometry attribution (CC BY 4.0):** The inner cavity of `fingertip_fsr_sleeve.stl/.step` and `fingertip_fsr_sleeve_mirror.stl/.step`, plus the contoured back face of `fsr400b_backing_shim.stl/.step`, are computed directly from Pollen Robotics' `Amazing Hand Parts - Distal_Shell.step` (`3e8241074df3436a3044ced4881e3bb2133aa725`), so those derived files carry this notice:

> Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, licensed CC BY 4.0, https://creativecommons.org/licenses/by/4.0/; changes were made.
