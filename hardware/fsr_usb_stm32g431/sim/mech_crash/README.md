# Rev-B2 `fsr_usb_stm32g431` PCB Structural FEA, Modal Vibration Analysis & Coupled 32 kHz SO-101 Arm Crash Multiphysics

**System Analyzed:** [`fsr_usb_stm32g431`](../../README.md) (`STM32G431CBT6` 4-Tier Sensor PCB, `28.0 × 34.0 × 1.6 mm`) + Updated PETG Dorsal Saddle ([`hardware/mechanical/hand_saddle/`](../../../mechanical/hand_saddle/README.md), `22.58 g`) + Pollen Robotics Amazing Hand (`8× SCS0009`, `4× FSR400B`) + 5-DoF SO-101 Follower Arm (`5× STS3215`).

## Synchronized 3D Multiphysics Animations *(click either preview for full-HD MP4)*

| Coupled 32 kHz Arm Crash & 4-Tier Sensor Response | PCB Modal Shapes (Tight vs Loose M2), PdM FFT & Dynamic Microstrain |
|---|---|
| [![3D SO-101 arm crash and synchronized 4-tier sensor animation](arm_crash_4tier_sim.gif)](arm_crash_4tier_sim.mp4)<br>[**Full-HD MP4 (`arm_crash_4tier_sim.mp4`)**](arm_crash_4tier_sim.mp4) · [Hero frame](arm_crash_4tier_sim_hero.jpg) | [![3D PCB modal vibration healthy vs loose screw and microstrain animation](pcb_modal_and_pdm_sim.gif)](pcb_modal_and_pdm_sim.mp4)<br>[**Full-HD MP4 (`pcb_modal_and_pdm_sim.mp4`)**](pcb_modal_and_pdm_sim.mp4) · [Hero frame](pcb_modal_and_pdm_sim_hero.jpg) |

---

## Key Executive Verdicts

1. **Structural & Solder-Joint Survival — PASS WITH HUGE MARGIN:** Even under an extreme **`200 g` dynamic crash (`DAF = 1.65`)**, peak FR-4 von Mises stress around the 3 M2 mounting holes (`H1–H3`) is **`18.3 MPa`** vs `400 MPa` FR-4 flexural strength (**Safety Factor = `21.9×`**), and peak surface principal microstrain directly under **`U3` (`LSM6DSVETR` LGA-14L) = `132.7 µε`** (`7.5×` below IPC/JEDEC-9704 `1000 µε` shock limit) and under **`U1` (`STM32G431` LQFP-48) = `238.5 µε`** (`4.2×` below `1000 µε`).
2. **USB-C Saddle Strain-Relief Zip-Tie — QUANTITATIVELY PROVEN ESSENTIAL:** Under a worst-case unanchored **`15 N` upward peel** at `J5`'s overhang mouth (`y = -0.3 mm`), peak PCB microstrain reaches **`742.2 µε`** (`U1 = 254.1 µε`, `U3 = 92.4 µε`, `H1–H3 vM = 20.8 MPa`) — **exceeding** the `500 µε` IPC-9704 continuous limit. Engaging the dorsal saddle `USB_ANCHOR` zip-tie cuts peak strain **`8.3×` down to `89.1 µε`** (`U1 = 30.5 µε`, `U3 = 11.1 µε`, `SF = 160×`).
3. **PCB vs Dorsal Saddle IMU Transmissibility (`U3` at `(10.0, 31.1) mm`) — KEY FINDING:**
   - On rigid M2 standoffs, the populated Rev-B PCB is remarkably stiff (`f₁ = 2036.0 Hz`), and because `U3` sits right on the stiff front bridge between `H1 (5, 30)` and `H2 (23, 30)` (near a nodal line of the rear-left corner flap mode), `H(f)` at `U3` stays **`±3 dB` flat to `> 10 kHz`** (`1.18×` peak @ `2060 Hz`). **PCB drumming does NOT corrupt the `7.68 kHz` IMU.**
   - **However**, coupling the compliant **PETG dorsal saddle** (`E = 2.1 GPa`, `22.58 g` + `20 g` camera bracket spanning `~75 mm` between rear `S1/S2` and front `S3/S4` bolts) introduces a true coupled saddle-deck bounce resonance at **`f₁ = 617.2 Hz`**, amplifying `U3` vertical acceleration by **`11.18×` (`+21.0 dB`)** and narrowing `±3 dB` flat bandwidth to **`401 Hz`**.
   - **Predictive-Maintenance Bonus:** That exact `617 Hz` structural peak acts as a free screw-health indicator — loosening `H1` shifts it `-9.8%` to `556.9 Hz` (`+5.8 dB` peak jump to `21.75×`), and loosening `H3` shifts it `-30.9%` to `426.5 Hz` (PCB-only `f₁` drops `-34.2%` for loose `H1` and `-63.0%` for loose `H3`).
4. **Hard-Crash Latency & Zero False Positives — VERIFIED (`0.001%–0.004%` Impulse-Momentum Closure):**
   - **Hard trellis post crash (`0.35 m/s`):** Hardware `LSM6DSVETR` `INT1` (`EXTI0_IRQn`, `4.0 g` threshold, 2-sample glitch filter) latches in **`0.940 ms`** (fingertip-first, `15.3 g` peak) and **`0.451 ms`** (direct palm/dorsal hit, **`55.2 g` peak — saturates `±16 g` ceiling**) — **`23.9×` to `48.9×` faster** than `50 Hz` `STS3215` bus telemetry (`22.1–22.4 ms` phase-averaged mean, `12.3–32.2 ms` range).
   - **Direct palm hit proves Tier 2 IMU is mandatory:** All 4 fingertip FSRs read **`0.0 N`** during a palm/dorsal post strike while `INT1` still fires in `0.451 ms`.
   - **Benign raspberry pick + stem snap:** Peak dynamic acceleration is **`0.63 g` (`<< 4.0 g` threshold)** → **0 false crash triggers**, while `ZTS6216` captures the crisp `4.2 kHz` organic pedicel-snap click (`0.243 Vpp`) and `F1–F3` FSRs track the gentle `0.56–1.17 N` cup grasp.
5. **Tier 4 Short-Circuit Protection (KVL-Exact Mode A + Mode B) & Non-Circular Predictive Maintenance — VERIFIED:**
   - **Mode A (`F2_V33 ↔ F2_IN` wire-to-wire pinch @ `170 ms`):** `F2` jumps to **`64,889` counts** (`> 64,000` → **`FAULT_FSR_SHORT` flagged in `5.0 ms`**, 1 exact frame), `I_F2 = 0.149 mA` (`3.3 V / 22,220.5 Ω`).
   - **Mode B (`F4_V33 ↔ GND` supply-to-GND dead short @ `225 ms`):** `R14 (220 Ω)` instantaneously caps fault current at **`14.97 mA`** (`P_R14 = 49.28 mW < 100 mW`), `XC6206` LDO current rises smoothly to **`50.26 mA`** (`< 200 mA`), `VBUS = 4.9824 V` (**zero brownout**), `F4` drops to `28` counts (`~0 V`), and unshorted `F1` crosstalk drift stays **`0.005%`**.
   - **Non-circular PdM separation** (pure broadband mechanical tooth-skip impulses with zero `560 Hz` tonal injection): **`+19.5 dB`** IMU vibration (`50–3000 Hz`, Pearson kurtosis `2.59 → 4.91`), **`-67.5 Hz`** structural peak shift purely from FEA `H_u3(f)`, **`+11.3 dB`** mic (`2–8 kHz`, Pearson kurtosis `2.90 → 5.18`), **`+34.3%`** servo load, and **`+18.9 °C`** thermal rise (`34.3 → 53.2 °C`).

---

## 1. Layer 1A — Complete PCB + PETG Saddle Mechanical Database

Extracted directly from `bom_jlcpcb.csv`, `cpl_jlcpcb.csv`, `fsr_usb_stm32g431.kicad_pcb`, and `fsr_saddle_enhanced.stl` via [`pcb_component_db.py`](pcb_component_db.py) → [`component_db.json`](component_db.json) & [`component_db.csv`](component_db.csv). *(Rev-B2 added two 0402 passives `R23`/`C21`, `+1.2 mg` total, leaving board mass and modal frequencies invariant to `<0.02%`.)*

| Mechanical Property | Value | Source / Method |
|---|---|---|
| Board Outline & Net FR-4 Area | `28.0 × 34.0 × 1.60 mm` (`932.42 mm²` net) | Exact `Edge.Cuts` minus `H1–H3`, `TH1–TH3`, `J5` slots |
| Copper Fill Fractions (`1 oz` = `35 µm`) | `B.Cu GND = 76.3%` (`80.4%` tot), `F.Cu = 61.4%` tot | Parsed from KiCad filled zones, tracks & pads |
| Substrate Elastic Constants (FR-4) | `E_x = E_y = 22.0 GPa`, `E_z = 10.0 GPa`, `G_xy = 4.5 GPa`, `ν = 0.14`, `ρ = 1850 kg/m³` | Orthotropic FR-4 (`IPC-4101/21`, `σ_flex ≈ 400 MPa`) |
| **Composite Flexural Modulus (CLT w/ Cu)** | **`28.88 GPa` (`+31.3%` flexural stiffening)** | Classical Lamination Theory on `1.53 mm` core + `2× 35 µm` Cu |
| Bare PCB Mass (FR-4 + Cu + Mask/HASL) | **`3.159 g`** | `2.639 g` FR-4 + `0.409 g` Cu + `0.111 g` mask/HASL |
| Populated Components + Solder Joints | **`1.553 g`** | Full datasheet mass + SAC305 joint table |
| **Total Populated PCB (Unplugged)** | **`4.712 g`** (`COM = (13.85, 15.58) mm`) | Exact sum of bare board + components |
| **Operational Mated Mass (w/ Plugs & Tethers)** | **`6.282 g`** (`+0.85 g` USB-C + `4× 0.18 g` JST-GH) | Lumped effective plug/tether span to saddle zip-ties |
| Mounting Holes (`H1–H3`, `18 × 26 mm` triangle) | `H1 (5, 30)`, `H2 (23, 30)`, `H3 (23, 4)` (`Ø2.2 mm` NPTH) | Asymmetric right-triangle; rear-left `(0, 0)` unsupported |
| PETG Dorsal Saddle (`fsr_saddle_enhanced.stl`) | **`22.575 g`** (`17,775.7 mm³`, `E = 2.1 GPa`, `ρ = 1270 kg/m³`) | Watertight STL mesh bolted at `S1–S4`, `0.4 mm` shell gap |

### Top Heaviest Components & Key Sensor Coordinates
| Ref | Part / Role | Exact `(x, y)` mm | Footprint (`W × L × H` mm) | Mass w/ Solder | Stiff. Factor | Solder Joint Type |
|---|---|---:|---|---:|---:|---|
| `J5` | `USB-C 16P` Receptacle | `(14.00, 4.67)` | `9.74 × 7.35 × 3.26` | `603.0 mg` | `2.60×` | 16-pin SMD + 4× THT PiP shell legs |
| `U1` | `STM32G431CBT6` MCU | `(14.00, 22.40)` | `10.00 × 10.00 × 1.60` | `196.8 mg` | `1.45×` | LQFP-48 gull-wing (`0.5 mm` pitch) |
| `J1–J4` | `4× HC-GH1.25-2PWT` FSR | `(3.25/24.75, 11.5/22.5)` | `5.75 × 5.95 × 4.05` (ea.) | `465.6 mg` (tot) | `1.40×` | 2-pin SMD + 2× SMD retention tabs |
| `SW1` | `TS-1187A` BOOT Switch | `(14.00, 14.55)` | `7.00 × 5.10 × 1.50` | `96.4 mg` | `1.40×` | 4-pad gull-wing SMD |
| `U3` | **`LSM6DSVETR` 6-Axis IMU** | **`(10.00, 31.10)`** | `3.20 × 2.70 × 0.86` | `22.9 mg` | `1.65×` | **LGA-14L leadless (`0.5 mm` pitch)** |
| `MK1` | **`ZTS6216` Top-Port Mic** | **`(2.20, 17.00)`** | `2.59 × 2.75 × 1.00` | `15.4 mg` | `1.55×` | LGA-4 perimeter solder ring |

---

## 2. Layer 1B — Validated Q9-SRI Mindlin-Reissner Plate + Coupled Saddle FEA

Implemented in [`pcb_fea_solver.py`](pcb_fea_solver.py) using **9-node biquadratic Mindlin-Reissner plate elements with selective reduced shear integration (`Q9-SRI`)** (3×3 Gauss bending + consistent mass/rotary-inertia, 2×2 Gauss shear — zero shear locking, `O(h⁴)` convergence) and explicit `H1–H3` hole cutouts.

### 2.1 Analytical Benchmarks (All `< 1.2%` vs Kirchhoff; `+0.000%` vs Exact Mindlin)
| Analytical Benchmark (`E = 22 GPa`, `ν = 0.14`, `ρ = 1850 kg/m³`) | Q9-SRI FEM | Analytical (Navier / Leissa / Timoshenko) | Error |
|---|---:|---:|---:|
| **SSSS `28 × 34 × 1.6 mm` FR-4** — Fundamental `f₁₁` | `5363.35 Hz` | `5408.80 Hz` (Kirchhoff) / `5363.33 Hz` (exact Mindlin) | **`-0.84%`** / **`+0.000%`** |
| **SSSS `28 × 34 × 1.6 mm` FR-4** — Center deflection `w_c` (`1 kPa`) | `0.4675 µm` | `0.4622 µm` (Navier series) | **`+1.16%`** |
| **CFFF Cantilever `28 × 34 × 1.6 mm` FR-4** — Fundamental `f₁` | `774.78 Hz` | `774.04 Hz` (Leissa `λ₁=3.495`) | **`+0.10%`** |
| **CFFF Cantilever `28 × 34 × 1.6 mm` FR-4** — Tip deflection `w_tip` | `22.044 µm` | `22.245 µm` (Beam/plate formula) | **`-0.90%`** |
| **CCCC Square `34 × 34 × 0.8 mm` FR-4** — Fundamental `f₁₁` | `3963.37 Hz` | `3984.80 Hz` (Leissa `λ₁₁=35.985`) | **`-0.54%`** |
| **CCCC Square `34 × 34 × 0.8 mm` FR-4** — Center deflection `w_c` | `1.7820 µm` | `1.7660 µm` (Timoshenko `α=0.001265`) | **`+0.90%`** |

### 2.2 3-Level Mesh-Refinement Convergence (Populated PCB on Rigid M2)
| Mesh | Active Q9 Elements | Total DOFs | `f₁` (Hz) | `f₂` (Hz) | `f₃` (Hz) | `f₄` (Hz) | `100 g` `U3` (`µε`) | `100 g` `U1` (`µε`) | Solve Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Coarse `14×17` | 232 | 3,045 | 2026.8 | 4892.4 | 6760.3 | 7574.5 | 12.82 | 24.75 | `0.16 s` |
| Medium `21×26` | 540 | 6,837 | 2019.4 | 4949.8 | 6553.7 | 7597.8 | 15.29 | 26.48 | `0.45 s` |
| **Fine `28×34`** | **940** | **11,799** | **2036.0** | **4875.3** | **6640.7** | **7550.1** | **14.68** | **25.17** | **`0.90 s`** |
| *Convergence `med → fine`* | — | — | **`0.82%`** | `1.53%` | `1.31%` | `0.63%` | `4.0%` | `4.9%` | — |

### 2.3 First 8 Vibration Natural Frequencies (`f₁..f₈`) & Loose-Screw Fault Shifts
| Configuration | `f₁` | `f₂` | `f₃` | `f₄` | `f₅` | `f₆` | `f₇` | `f₈` | `Δf₁` vs Healthy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Bare FR-4 (no Cu/parts, rigid M2) | `2510.3` | `6954.4` | `8873.9` | `10881.0` | `13723.7` | `16987.2` | `20140.3` | `22351.2` | — |
| **Populated PCB (rigid M2)** | **`2036.0`** | **`4875.3`** | **`6640.7`** | **`7550.1`** | `8585.5` | `12276.5` | `12886.8` | `13871.9` | Baseline (PCB) |
| PCB-only **FAULT: Loose `H1`** | `1339.8` | `2477.0` | `4983.1` | `6527.3` | `7377.0` | `7988.4` | `11025.8` | `12254.6` | **`-34.2%`** |
| PCB-only **FAULT: Loose `H3`** | `754.3` | `1857.0` | `4137.2` | `6655.5` | `7005.2` | `8806.8` | `11961.4` | `12263.3` | **`-63.0%`** |
| **Coupled PCB + PETG Saddle (Healthy)** | **`617.2`** | **`1139.5`** | **`1326.3`** | **`1783.3`** | `1939.0` | `2124.4` | `2624.6` | `2934.5` | Baseline (Sys) |
| Coupled **FAULT: Loose `H1`** (near `U3`) | **`556.9`** | `959.6` | `1147.7` | `1526.1` | `1927.7` | `2083.0` | `2166.2` | `2624.2` | **`-9.8%` (`-60.3 Hz`)** |
| Coupled **FAULT: Loose `H3`** (rear-right) | **`426.5`** | `928.0` | `1116.8` | `1512.7` | `1771.8` | `1938.6` | `2084.8` | `2635.5` | **`-30.9%` (`-190.7 Hz`)** |

*Direct-vs-modal transmissibility verification at `500 Hz`: modal superposition (24 modes, `88.9%` effective mass) gives `H_U3(500 Hz) = 2.0395×` vs direct complex sparse solve `2.0496×` (**`0.49%` difference**).*

### 2.4 Shock (`50 g`, `100 g`, `200 g`) & `15 N` USB-C Cable-Yank Stress / Microstrain Margins
| Load Case (Coupled PCB + PETG Saddle) | `w_max` (`µm`) | Peak `H1–H3` vM (`MPa`, w/ `K_t`) | FR-4 SF (`400 MPa`) | **`U3` LGA-14L (`µε`)** | **`U1` LQFP-48 (`µε`)** | Board Max (`µε`) | IPC Shock Margin (`1000 µε`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `50 g` Shock (quasi-static / `DAF 1.65`) | `66.6` / `109.9` | `2.8` / `4.6` | `144×` / `87.5×` | `20.1` / `33.2` | `36.1` / `59.6` | `94.4` / `155.8` | **`30.1×` (`U3`) / `16.8×` (`U1`)** |
| `100 g` Shock (quasi-static / `DAF 1.65`) | `133.2` / `219.7` | `5.5` / `9.1` | `72×` / `43.7×` | `40.2` / `66.4` | `72.3` / `119.3` | `188.9` / `311.6` | **`15.1×` (`U3`) / `8.4×` (`U1`)** |
| **`200 g` Shock (quasi-static / `DAF 1.65`)** | `266.3` / `439.4`* | `11.1` / **`18.3`** | `36×` / **`21.9×`** | `80.4` / **`132.7`** | `144.5` / **`238.5`** | `377.7` / **`623.2`** | **`7.5×` (`U3`) / `4.2×` (`U1`)** |
| `15 N` USB-C Axial Pull (unanchored) | `21.4` | `2.4` | `166×` | `8.6` | `36.0` | `125.3` | `116×` / `27.8×` |
| `15 N` USB-C Peel **WITHOUT Saddle Zip-Tie** | `299.4` | `20.8` | `19.3×` | `92.4` | `254.1` | **`742.2`** *(EXCEEDS `500 µε` cont)* | `10.8×` / `3.9×` |
| **`15 N` USB-C Peel WITH Saddle Zip-Tie** | **`35.9`** | **`2.5`** | **`160.4×`** | **`11.1`** | **`30.5`** | **`89.1`** (`-88%`) | **`90.1×` (`U3`) / `32.8×` (`U1`)** |

*\*Note: In `hardware/mechanical/hand_saddle/src/params.py`, the PETG saddle underside sits `GAP = 0.40 mm` above the rigid Amazing Hand top shell — during an extreme `200 g` downward shock (`w_max = 0.439 mm`), the saddle softly bottoms out on the rigid shell, acting as a natural over-travel limiter.*

![PCB FEA Mode Shapes, IMU Transmissibility & Crash/Cable-Yank Microstrain](pcb_fea_modes_and_strain.png)

---

## 3. Layer 2 — Coupled 32 kHz SO-101 Arm + Amazing Hand + 4-Tier Sensor Scenarios

Executed via [`arm_crash_multiphysics.py`](arm_crash_multiphysics.py) using exact SO-101 URDF geometry, link-indexed 5-DoF inertia, velocity-feedforward `STS3215` PID + `0.45°` backlash + `2.45 N·m` stall limits, Hertz/Hunt-Crossley contact, coupled 8-mode FEA PCB coordinates from [`fea_results.json`](fea_results.json), and exact `TIM2` `1 µs` synchronized sensor sampling (`7.68 kHz` `LSM6DSV`, `32 kHz` `ZTS6216 → OPAMP3 -31× → ADC2`, `200 Hz` `4× FSR400B` `220 Ω/22 kΩ/100 nF`, `50 Hz` servo bus).

| Scenario | Peak Force (`N`) | Impulse Closure Err | Peak `U3` `|a_dyn|` (`g`) | `±16 g` Sat? | **Tier 2 `INT1` Latency** | **50 Hz Servo Latency (Phase Avg)** | **Speedup** | Peak Mic (`Vpp`) | Peak FSR (`N`) | Live PCB Strain `U3 / U1` (`µε`) |
|---|---:|---:|---:|:---:|---:|---:|---:|---:|---|---:|
| **1a. Hard Crash — Fingertip (`0.35 m/s`)** | `59.3` | **`0.001%`** | `15.27` | No | **`0.940 ms`** | `22.44 ms` *(12.7–32.2, run 31.7)* | **`23.9×`** | `0.56` | `F2:32.3, F3:26.4` | `4.0 / 8.1` |
| **1b. Hard Crash — Palm/Dorsal (`0.35 m/s`)** | `175.6` | **`0.004%`** | **`55.22`** | **YES** | **`0.451 ms`** | `22.06 ms` *(12.3–31.8, run 15.3)* | **`48.9×`** | `3.20` *(clip)* | **`0.0` (ALL 4)** | `23.6 / 47.6` |
| **2. Glancing Trellis Wire (`0.25 m/s`)** | `4.3` | **`0.001%`** | `1.19` | No | None *(0 E-stop)* | `96.41 ms` *(86.7–106.2)* | — | `0.32` *(twang)* | `F4:2.66, F3:1.43` | `0.1 / 0.3` |
| **3. Benign Raspberry Pick + Stem Snap** | `1.45` | — | `0.63` | No | **None (0 FP)** | None | — | `0.24` *(4.2 kHz)* | `F1:1.17, F2:1.00, F3:0.56` | `0.4 / 0.8` |
| **5. Tier 4 Shorts (Mode A W2W + Mode B GND)** | `1.45` | — | `0.63` | No | None | None | — | `0.24` | Mode A: `F2=64,889` (`5 ms`, `0.149 mA`); Mode B: `I_R14=14.97 mA`, `49.3 mW`, `F4→28 cnt`, `VBUS=4.982 V` | `0.4 / 0.8` |

![Coupled 32 kHz 4-Tier Crash & Fault Waveforms](crash_4tier_waveforms.png)

### Scenario 4 — Non-Circular Predictive Maintenance Separation (`1.0 s` Active Cycle + `10 min` Thermal)
*Pure broadband short tooth-skip impulses (`0.25 ms` width, zero `560 Hz` carrier injected) — the `-67.5 Hz` resonance shift emerges purely from the Layer-1 FEA loose-`H1` transfer function `H_u3(f)`.*

| Diagnostic Feature (Sensor Tier) | Healthy Baseline | Degraded (`Chipped SCS0009 Gear + Binding + Loose H1`) | Anomaly Separation |
|---|---:|---:|---:|
| `LSM6DSVETR` `50–3000 Hz` RMS (Tier 2) | `0.038 g` | `0.357 g` | **`+19.5 dB`** |
| `LSM6DSVETR` Pearson Kurtosis (Tier 2) | `2.59` | `4.91` | **`1.90×`** |
| Structural Modal Peak Tracking (Tier 2) | `622.5 Hz` | `555.0 Hz` | **`-67.5 Hz` (`-10.8%`)** |
| `ZTS6216` `2–8 kHz` Acoustic RMS (Tier 3) | `3.82 mV` | `14.00 mV` | **`+11.3 dB`** |
| `ZTS6216` Pearson Kurtosis (Tier 3) | `2.90` | `5.18` | **`1.79×`** |
| `SCS0009` Mean `Present_Load` (Tier 4) | `28.9%` | `63.2%` | **`+34.3%`** (`2.19×`) |
| `SCS0009` 10-Min Steady Temp (Tier 4) | `34.3 °C` | `53.2 °C` | **`+18.9 °C`** |

![Non-Circular Predictive Maintenance Vibration, Acoustic & Thermal Spectra](pdm_degradation_spectra.png)

---

## 4. Concrete Mechanical, PCB & Firmware Guidelines

1. **Structural survival verified:** Placement of `U3` (`LSM6DSVETR`) on the front `H1–H2` bridge is structurally ideal (`±3 dB` flat `> 10 kHz` on rigid M2, `132.7 µε` @ `200 g` dynamic crash = `7.5×` IPC margin).
2. **Always zip-tie the USB-C cable into the dorsal saddle `USB_ANCHOR`:** Unanchored `15 N` peel (`742.2 µε`) exceeds the `500 µε` IPC continuous limit; the saddle zip-tie cuts strain **`8.3×`** down to **`89.1 µε`** (`U1 = 30.5 µε`, `U3 = 11.1 µε`).
3. **Optional Dorsal Saddle Stiffening Upgrade (for >1 kHz flat IMU):** Adding a `0.4 mm` silicone compression bumper pad beneath the `H1/H2` saddle deck (filling the `0.4 mm` gap to the Amazing Hand top shell) or printing the saddle in CF-PETG (`E ≈ 5.5 GPa`) pushes the `617 Hz` saddle drum mode up to `~1.0–1.6 kHz`.
4. **Firmware (`LSM6DSVETR` & Tier 4):**
   - Set hardware `INT1` wake-up/shock latch at **`4.0 g` (`DUR = 2` @ `7.68 kHz`)** → guarantees **`< 1.0 ms`** hard-crash stop with **`6.3×`** margin above benign raspberry picking (`0.63 g`).
   - Record a **saturation bit (`IMU_SAT_16G`)** whenever any axis clips `±16 g` (direct rigid palm hits reach `45–55 g` true peak).
   - Track the **`460–750 Hz` structural spectral peak** during startup self-test: a `> 40 Hz` downward shift + `+5 dB` rise immediately flags a loosening M2 standoff screw (`H1` or `H3`).
   - Distinguish **Mode A (`>64,000` counts → `FAULT_FSR_SHORT`, wire-to-wire)** from **Mode B (`0` counts during commanded grasp → `FAULT_FSR_OPEN / V33_GND_SHORT`)**.

---

## 5. Reproducing the Suite

```bash
cd hardware/fsr_usb_stm32g431/sim/mech_crash

# Full deterministic pipeline (requires numpy, scipy, matplotlib, Pillow, ffmpeg)
OMP_NUM_THREADS=4 python3 pcb_component_db.py
OMP_NUM_THREADS=4 python3 pcb_fea_solver.py
OMP_NUM_THREADS=4 python3 arm_crash_multiphysics.py
python3 make_static_plots.py
python3 render_arm_crash_video.py
python3 render_pcb_modal_pdm_video.py
```

### Artifact Index
- **Scripts:** [`pcb_component_db.py`](pcb_component_db.py), [`pcb_fea_solver.py`](pcb_fea_solver.py), [`arm_crash_multiphysics.py`](arm_crash_multiphysics.py), [`make_static_plots.py`](make_static_plots.py), [`render_arm_crash_video.py`](render_arm_crash_video.py), [`render_pcb_modal_pdm_video.py`](render_pcb_modal_pdm_video.py)
- **Quantitative Data:** [`component_db.json`](component_db.json), [`component_db.csv`](component_db.csv), [`fea_results.json`](fea_results.json), [`crash_sim_results.json`](crash_sim_results.json)
- **Static Plots:** [`pcb_fea_modes_and_strain.png`](pcb_fea_modes_and_strain.png), [`crash_4tier_waveforms.png`](crash_4tier_waveforms.png), [`pdm_degradation_spectra.png`](pdm_degradation_spectra.png)
- **Animations & Hero Frames:** [`arm_crash_4tier_sim.mp4`](arm_crash_4tier_sim.mp4), [`arm_crash_4tier_sim.gif`](arm_crash_4tier_sim.gif), [`arm_crash_4tier_sim_hero.jpg`](arm_crash_4tier_sim_hero.jpg), [`pcb_modal_and_pdm_sim.mp4`](pcb_modal_and_pdm_sim.mp4), [`pcb_modal_and_pdm_sim.gif`](pcb_modal_and_pdm_sim.gif), [`pcb_modal_and_pdm_sim_hero.jpg`](pcb_modal_and_pdm_sim_hero.jpg)
