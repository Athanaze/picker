# Rev-B2 `STM32G431CBT6` Full-System 3D EM, Cable/Antenna & `ngspice-47`/DSP Co-Simulation

**Target Hardware:** [`fsr_usb_stm32g431`](../../README.md) (Rev-B2) 4-Tier Hand Sensor PCB (`28.0 × 34.0 × 1.6 mm`, JLCPCB 2-layer `1.51 mm` FR-4 core `ε_r = 4.5, tan δ = 0.02`, `35 µm` 1 oz Cu, `100%` unbroken `B.Cu` GND plane `721–726 mm²`).
**Source PCB:** [`../../hardware/fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb)
**Independent Solver Cross-Check:** Official upstream **`openEMS v0.37.0`** 3D EC-FDTD 20-port (2-end) PCB S-parameters, 3D helical cable coupling & `2 g–10 N` FSR400B weak-signal validation ([`../openems/README.md`](../openems/README.md)).

> **Design Closure Applied (Rev-B2):** The critical `ZTS6216 → OPAMP3` anti-aliasing finding caught by this suite (`R23 = 1.0 kΩ` `C11702` + `C21 = 10 nF` `C15195`, 0402 Basic, `$0` Extended fees) **has already been applied to the production Rev-B2 PCB** (57 placed parts), and all mandatory firmware settings (`ADC2` `256 kSPS` 129-tap `8×` FIR, `SPI1` `GPIO_SPEED_FREQ_MEDIUM`, `ADC1` `SMP ≥ 24.5` cycles @ `200–1000 Hz`) are codified in [`../../firmware/board_pins.h`](../../firmware/board_pins.h).

---

## Executive Verdict

| Subsystem | Verdict | Key Quantitative Result | Production Status / Assembly Rule |
|---|---|---|---|
| **Rev-B2 PCB Layout & Unbroken `B.Cu` GND** | **PASS (GO)** | USB `Z_diff = 121.5 Ω` (electrically short `L = 15.8 mm < 0.01 λ_knee`); unbroken `B.Cu` cuts slot-edge current crowding by **`-6.9 dB`**, `DM→CM` mode conversion by **`-3.6 dB`**, `L_cm` by `1.35 nH` (`6.68 vs 8.02 nH`), and `USB→F4_IN` crosstalk by **`-7.3 dB`** vs a slotted `B.Cu` ground cut. | **Verified clean.** `100%` unbroken `B.Cu` ground under USB D+/D−. |
| **USB-C Cable Radiated EMI (FCC / CISPR 32)** | **PASS (w/ Shielded Cable)** | Full-wave 3D MoM `1.5 m` cable (`30–500 MHz`, incl. ANSI C63.4 `1.8×` ground scan): **Rev-B + Shielded USB-C = `34.6 dBµV/m @ 480 MHz` (`+11.4 dB` FCC margin, `I_CM = 0.8 µA`)**; **Slotted GND (`+1.35 nH` FDTD `ΔL_cm`) = `38.6 dBµV/m` (`+7.4 dB`, `4.0 dB` worse)**; **Unshielded USB-C = `48.5 dBµV/m @ 85 MHz` (`-8.5 dB` FAIL!)**; **+ Snap-On Ferrite = `+15.4 dB` margin**. | **Mandatory:** Use a properly braided **shielded USB-C cable** (bonded 360° to `J5`'s 4 THT shell legs); optional clip-on NiZn ferrite core adds `+4.0 dB` margin. |
| **Tier 1/4 — 4× `FSR400B` + `220 Ω` + `ADC1`** | **PASS (GO)** | Max `220 Ω` divider error = **`0.990%` (`< 1%` PASS)**; Mode A (`V33↔IN` short) = `4054/4095` (`>4000`, `0.15 mA`); Mode B (`V33↔GND` short) = **`14.95 mA` / `49.2 mW < 100 mW`**, adjacent finger crosstalk **`0.0079 LSB`**; `ADC1` settling **`0.228 LSB`** for `SMP ≥ 6.5` cyc; cable EMI drops from **`497.8 mV_pp` (`13.39 LSB` 4×-OSR, `14.1%` false alarms)** untwisted no-cap to **`0.009 mV_pp` (`0.001 LSB` SPICE; `0.40 LSB` w/ ADC quant.)** twisted + `100 nF`, and **`0.72 LSB` 4×-OSR (`ENOB = 10.68 bits`, `0.00%` false alarms)** even with worst-case `2 ns` PCB `USB + SPI1`. | **Mandatory harness practice:** Twist all 4× `28 AWG` FSR pairs **`1 turn/cm`** (cuts coplanar servo mutual inductance **`40.3–42.2 dB`**). **Firmware:** Run `ADC1` at `SMP ≥ 24.5` cycles and `200–1000 Hz` timer-triggered scan (avoid `≥50 kHz` continuous scan: `21.8 LSB` charge-pump crosstalk). |
| **Tier 2 — `LSM6DSVETR` `SPI1` (`10 MHz`)** | **PASS w/ FW Setting** | `SPI1_SCK` crosses `F2_IN` on `B.Cu` (`2.08 mV` loaded pk / `0.38 mV` RMS @ `2 ns` edge); `SPI1_MOSI` (`0.34 mm` from `MIC_BIAS`, `1.34 mm` from `MIC_IN`) injects **`10.67 mV` pk** into `MIC_IN` (`PB2`, *after* `C19`) and **`8.72 mV` pk** into `MIC_BIAS` at `2 ns` edge speed. | **Mandatory firmware setting:** Configure `PA4–PA7` (`SPI1`) to **`GPIO_SPEED_FREQ_MEDIUM`** (`~8–10 ns` rise time instead of `VERY_HIGH` `2 ns`) — cuts `>50 MHz` `SPI1→MIC_IN/MIC_BIAS/F2_IN` edge crosstalk by **`12–15 dB`** with zero impact on `10 MHz` SPI timing. |
| **Tier 3 — `ZTS6216` → `OPAMP3` → `ADC2`** | **CLOSED IN REV-B2 (OPTIMAL)** | Unfiltered `OPAMP3` (`GBW = 7.5 MHz`) had closed-loop bandwidth `502 / 252 / 126 kHz` (`-15×/-31×/-63×`) — naive `16/32 kHz` sampling folded ultrasonic `21 kHz` `SCS0009` PWM + wideband noise into audio, collapsing `55 dB SPL` SINAD to `-27.3 dB` (`94 dB SPL` Eff. SNR = `11.5 dB`). | **Applied Two-Layer Fix:**<br>1. **Hardware (Applied in Rev-B2):** `R23 = 1.0 kΩ` (`C11702`) + `C21 = 10 nF` (`C15195`, Basic 0402, `$0` Extended fee) between `MK1.1` and `C19` (`f_LP = 14.1 kHz`).<br>2. **Firmware:** Sample `ADC2` via circular DMA at **`256 kSPS`** + **129-tap Blackman FIR LPF (`f_c = 12.0 kHz`, `8× → 32 kSPS`)** → lifts `55 dB SPL` SINAD to **`+23.0 dB`** and `94 dB SPL` Eff. SNR to **`62.1 dB`**. Use `-15×` (`109.5 dB SPL` linear ceiling) for crash capture (`-31×` clips above `103.3 dB SPL`). |

---

## 1. Solver Architecture & Analytical Validation

### 1.1 Multi-Scale Computational EM Toolchain
Built and analytically validated **three first-principles EM engines**:
1. **GPU-Accelerated CUDA 3D Yee FDTD + CPML Full-Wave Maxwell Solver ([`fdtd3d_cuda.cu`](fdtd3d_cuda.cu)):** 3D staggered Yee lattice, 10-cell Roden–Gedney CPML on all 6 faces, lossy FR-4 (`ε_r = 4.5, tan δ = 0.02`, sub-cell dielectric interface averaging), PEC `F.Cu`/`B.Cu` copper + vertical via barrels, semi-implicit Crank–Nicolson lumped resistive/capacitive ports, non-invasive mid-line Ampère-loop V/I probes, and full-board peak `B.Cu` surface current `|J_s| = |z × H|` & `|E_z|` recorders.
2. **Full-Wave 3D Thin-Wire Method of Moments ([`run_cable_antenna_emi.py`](run_cable_antenna_emi.py)):** Galerkin rooftop-basis EFIE solver with exact reduced-kernel singularity extraction + far-field retarded potential integration (`30–500 MHz`, ANSI C63.4 / CISPR 32 `1.8×` ground-reflection scan).
3. **3D Filament Neumann Mutual-Inductance PEEC & MoM Maxwell Capacitance Matrix ([`run_cable_antenna_emi.py`](run_cable_antenna_emi.py)):** Exact `1 mm` 3D wire-filament integration for coplanar straight vs helical twisted-pair harnesses (`205–280 mm`, including realistic `±12%` twist pitch jitter + `10 mm` JST-GH pigtail).

### 1.2 Analytical Validation Benchmarks

| Benchmark | Physical Geometry | Analytical / Reference Theory | Solver Result | Exact Error | Status |
|---|---|---|---:|---:|---|
| **Bench 1a: `50 Ω` FR-4 Microstrip** | `w = 2.85 mm`, `h = 1.51 mm`, `ε_r = 4.5` (`dx = 0.15 mm`) | Hammerstad–Jensen (1980): `Z0 = 49.911 Ω`, `ε_eff = 3.3953` | `Z0 = 49.044 Ω`, `ε_eff = 3.4451` | **`-1.74%`** (`Z0`), **`+1.47%`** (`ε_eff`) | **PASS (`<5%`)** |
| **Bench 1b: `90 Ω` Diff Microstrip** | `w = 1.92 mm`, `s = 0.60 mm`, `h = 1.51 mm`, `ε_r = 4.5` (`dy = 0.06 mm`) | Kirschning–Jansen (1984): `Z_diff = 90.74 Ω`, `ε_o = 2.9040` | `Z_diff = 89.04 Ω`, `ε_o = 2.9956` | **`-1.87%`** (`Z_diff`), **`+3.15%`** (`ε_o`) | **PASS (`<5%`)** |
| **Bench 2: Coupled NEXT & FEXT** | Same `90 Ω` pair, `L = 30.0 mm`, `Z_ref = 58.80 Ω` | Exact 4-port modal TL: `|S31|_pk = 0.2523` (`-11.96 dB`), `|S41|_1.5G = 0.0751` (`-22.49 dB`) | `|S31|_pk = 0.2643` (`-11.56 dB`), `|S41|_1.5G = 0.0760` (`-22.38 dB`) | **`+4.77%`** (NEXT), **`+1.23%`** (FEXT) | **PASS (`<5%`)** |
| **Bench 3: 2× Mesh Convergence (Actual PCB)** | Imported USB + FSR + Mic section (`16 × 22.5 mm`), `dx = 0.10 mm` (`2.54M` cells) vs `0.05 mm` (`10.23M` cells) | Self-convergence target `<10–15%` | `Z_diff`: `144.55 → 133.42 Ω`; `F4_IN`: `0.808 → 0.865 mV`; `MIC_IN`: `0.158 → 0.142 mV` | **`+8.34%`** (`Z_diff`), **`-6.61%`** (`F4_IN`), **`+11.31%`** (`MIC_IN`) | **PASS (`<15%`)** |
| **MoM Validation: Resonant `λ/2` Dipole** | `L = 0.476 λ`, `a = 0.001 λ` @ `300 MHz` (`N = 99`) | King–Middleton / NEC2 `R_in = 71.8 Ω`; exact Poynting `P_rad = P_in` | `Z_in = 72.19 + j0.47 Ω`; `P_in = 6.9256 mW`, `P_rad = 6.9262 mW` | **`+0.55%`** (`R_in`), **`+0.008%`** (Poynting) | **PASS (`<1%`)** |

---

## 2. EM Sim A — Full `28 × 34 mm` PCB 3D FDTD & Slotted-Ground Ablation

Imported directly from [`fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb): **722 track segments, 125 vias (61 GND stitching vias), 23 filled copper zones, 223 pads**, rasterized `B.Cu` GND area = **`729.5 mm²`** vs KiCad exact `726.1 mm²` (`0.47%` fidelity), with **9/9 critical aggressor & victim nets verified 100% 3D PEC-continuous and 0 cross-net shorts**. Full-board runs executed at `dx = dy = 0.08 mm`, `nz_sub = 12` (`9.07M` cells).

### 2.1 USB 2.0 FS (`12 Mbps`, `4 ns` Edge, `10%` = `400 ps` Skew) & Unbroken vs Slotted `B.Cu` Ground Ablation
- **Actual USB Differential Impedance:** Bare 2-layer `w = 0.20 mm, s = 0.25 mm` over `1.51 mm` FR-4 predicts `Z_diff = 152.7 Ω`; actual `F.Cu` coplanar GND pour + unbroken `B.Cu` lowers it to **`Z_diff = 121.5 Ω`** (`123.2 Ω` slotted). Because the USB trace length is only **`15.8 mm`** (`t_pd ≈ 95 ps ≪ 4000 ps` edge time, `L / λ_knee < 1%`), impedance mismatch reflections are negligible for USB 2.0 FS (`12 Mbps`).
- **Counterfactual Ablation (Slotted `1.2 mm` `B.Cu` Routing Cut `x = 9.5..22.5 mm, y = 11.9..13.1 mm` Under USB):**
  - **`B.Cu` Slot-Edge Return-Current Crowding:** `0.41 A/m` (unbroken) → **`0.92 A/m` (`+6.9 dB` higher)** as return current detours around the slot ends.
  - **Common-Mode Return Inductance (`100 MHz`):** `6.68 nH` → `8.02 nH` (**`ΔL_cm = +1.35 nH`**, `1.20×`), directly fed into EM Sim B's USB cable antenna.
  - **Differential-to-Common-Mode Conversion (`300 MHz`):** `-58.9 dB` → **`-55.3 dB` (`+3.6 dB` worse)**.
  - **`USB → F4_IN` Crosstalk (routed on `B.Cu` across slot end):** `0.791 mV` → **`1.836 mV` (`+7.3 dB` worse at `50 Ω`)**, or `0.342 mV` → **`0.701 mV` (`+6.2 dB` worse loaded)**.

### 2.2 Complete On-Board Aggressor → Victim Coupling Table (`EM Sim A1 & A3`)

| Aggressor (Excitation) | Victim Net | Min Spacing (Layer) | 3D FDTD `50 Ω` Peak | `|H_50|` @ `100 MHz` | Circuit-Loaded Peak (RMS) | Engineering Assessment |
|---|---|---|---:|---:|---:|---|
| **USB 2.0 FS** (`4 ns`, `10%` skew) | `/F1_IN` (`PA2`) | `1.33 mm` (same/B.Cu) | `3.95 mV` | `1.79 mV/V` | **`1.065 mV`** (`0.14 mV` RMS) | Clean (`C5 = 100 nF` shunts RF) |
| **USB 2.0 FS** (`4 ns`, `10%` skew) | `/F4_IN` (`PA1`) | `1.57 mm` (B.Cu) | `0.79 mV` *(slot: `1.84 mV`)* | `0.21 mV/V` | **`0.342 mV`** *(slot: `0.701 mV`)* | **`+6.2/+7.3 dB` quieter** thanks to unbroken `B.Cu` |
| **USB 2.0 FS** (`4 ns`, `10%` skew) | `/MIC_IN` (`PB2`) | `4.44 mm` (F.Cu) | `0.44 mV` | `0.13 mV/V` | **`4.267 mV`** (`0.61 mV` RMS) | Out-of-band (`>20 MHz`), rejected by `256 kSPS` FIR |
| **`SPI1_SCK`** (`10 MHz`, `2 ns`) | **`/F2_IN`** (`PA3`) | **`0.00 mm` (B.Cu cross)** | **`8.39 mV`** | **`3.40 mV/V`** | **`2.081 mV`** (`0.38 mV` RMS) | Largest FSR aggressor — cut `~4×` by `GPIO_SPEED_MEDIUM` |
| **`SPI1_MOSI`** (`10 MHz`, `2 ns`) | **`/MIC_IN`** (`PB2`) | **`1.34 mm` (F.Cu)** | `1.59 mV` | `0.60 mV/V` | **`10.673 mV`** (`2.41 mV` RMS) | Highest mic aggressor (injects at `PB2`, after `C19`); cut `-12 dB` by `GPIO_SPEED_MEDIUM` |
| **`SPI1_MOSI`** (`10 MHz`, `2 ns`) | **`/MIC_BIAS`** (`PB0`) | **`0.34 mm` (adj. pins)** | **`13.41 mV`** | **`5.28 mV/V`** | **`8.722 mV`** (`1.50 mV` RMS) | `C20 = 1 µF` sits `17 mm` from `U1.16`; cut `-12 dB` by `GPIO_SPEED_MEDIUM` |

![3D FDTD Validation and PCB Return-Current Maps](em_validation_and_pcb_fields.png)

---

## 3. EM Sim B — Full 3D System Cables & Radiated Emissions (`30–500 MHz` + Servo Harness)

### 3.1 `1.5 m` USB-C Cable Antenna vs FCC Part 15 Class B & CISPR 32 (`30–500 MHz`)
Modeled as a `1.534 m` thin-wire antenna (`a = 2.0 mm`, `N = 120` segments, PC chassis `50 Ω` return, `22.5 Ω` driver CM impedance, ANSI C63.4 `1.8×` ground-plane reflection scan) driven by `10%` (`400 ps`) USB 2.0 FS D+/D− skew across `30–500 MHz` — coupling the exact FDTD slotted-ground inductance penalty **`ΔL_cm = +1.35 nH`** (`L_gnd: 0.60 → 1.95 nH`):

| USB-C Cable & PCB Ground Configuration | Peak `I_CM` | Worst Radiated `E @ 3 m` | Worst Freq | FCC Class B Limit | Min FCC Margin | Verdict |
|---|---:|---:|---:|---:|---:|---|
| **Rev-B2 Unbroken `B.Cu` + Shielded USB-C** | **`0.8 µA`** | **`34.6 dBµV/m`** | `480 MHz` | `46.0 dBµV/m` | **`+11.4 dB`** | **PASS** |
| **Slotted `B.Cu` (`+1.35 nH` FDTD) + Shielded** | **`1.3 µA`** | **`38.6 dBµV/m`** | `480 MHz` | `46.0 dBµV/m` | **`+7.4 dB`** (`-4.0 dB` worse) | PASS (degraded) |
| **Unshielded / Broken-Shield USB-C Cable** | **`11.0 µA`** | **`48.5 dBµV/m`** | **`85 MHz`** | `40.0 dBµV/m` | **`-8.5 dB`** | **FAIL** |
| **Rev-B2 Shielded USB-C + Snap-On Ferrite** | **`0.5 µA`** | **`30.6 dBµV/m`** | `490 MHz` | `46.0 dBµV/m` | **`+15.4 dB`** | **PASS (+4 dB extra)** |

### 3.2 `4 ×` `28 AWG` FSR Finger Harness (`205–280 mm`) vs Adjacent `SCS0009` Servo PWM & Brushed Arcs
Exact 3D Neumann filament mutual inductance `M` (coplanar servo & untwisted pairs) and 3D MoM Maxwell capacitance `C` against an adjacent `SCS0009` servo pair (`6 V / 0.5 A` `16 kHz` PWM `100 ns` edges + `8 MHz` `1.8 V_pp / 0.25 A` brushed DC commutator arc bursts):

| Finger (`L`) | Separation `D` | `M_eff` Untwisted (`5 mm`, coplanar) | `M_eff` Twisted (`1 t/cm` ±12% + `10 mm` pigtail) | `M` Reduction | Unfiltered `V_pp` (Untw → Twst) | `100 nF` Filtered (Untw → Twst) |
|---|---:|---:|---:|---:|---:|---:|
| `F1` Thumb (`205 mm`) | `5 mm` | `36.18 nH` | `0.35 nH` | **`-40.3 dB`** | `1493.9 → 75.4 mV` (`-25.9 dB`) | `0.469 → 0.068 mV` |
| `F2` Index (`240 mm`) | `5 mm` | `42.42 nH` | `0.36 nH` | **`-41.3 dB`** | `1747.3 → 77.9 mV` (`-27.0 dB`) | `0.550 → 0.078 mV` |
| `F3` Middle (`260 mm`) | `5 mm` | `45.98 nH` | `0.40 nH` | **`-41.2 dB`** | `1859.6 → 22.1 mV` (`-38.5 dB`) | `0.590 → 0.090 mV` |
| **`F4` Ring (`280 mm`)** | **`5 mm`** | **`49.54 nH`** | **`0.39 nH`** | **`-42.2 dB`** | **`2003.5 → 22.5 mV` (`-39.0 dB`)** | **`0.636 → 0.096 mV`** |
| `F4` Ring (`280 mm`) | `15 mm` | `8.53 nH` | `0.07 nH` | **`-41.6 dB`** | `488.6 → 3.8 mV` (`-42.1 dB`) | `0.134 → 0.035 mV` |

- **Servo Harness → `MK1` (`ZTS6216`) Mic Pickup (`D = 22 mm`, PCB loop area `18.7 mm²`):** `M = 54.16 pH` → **`270.8 µV_pk`** at `16 kHz` PWM edges and **`680.6 µV_pk`** during `8 MHz` brush-arc bursts (`95×` above `ZTS6216`'s `7.1 µV_rms` noise floor, attenuated before `OPAMP3` by Rev-B2's `R23 1 kΩ / C21 10 nF` RC filter).

![USB Cable Antenna Emissions and Servo Harness Pickup](em_cable_antenna_and_emi.png)

---

## 4. `ngspice-47` & End-to-End Python DSP Co-Simulation

All five standalone `.cir` netlists run cleanly in `ngspice-47` (KLU) with exact BOM values (including 0402/0603 X5R/X7R DC-bias derating, ESR/ESL, `XC6206` LDO `0.15 Ω` output impedance + `C2/C3/C13` decoupling, and `STM32G431` `DS12589` `ADC1/ADC2` & `OPAMP3` models):

### 4.1 4× `FSR400B` Front-End ([`fsr_4ch_dc_fault.cir`](fsr_4ch_dc_fault.cir), [`fsr_4ch_adc_mux.cir`](fsr_4ch_adc_mux.cir), [`fsr_4ch_emi_cosim.cir`](fsr_4ch_emi_cosim.cir))
- **DC Sweep & Tier-4 Faults:**
  - Exact maximum divider shift from `220 Ω` short-limiter (`R_FSR → 0.1 Ω`) = **`0.9901%` (`< 1%` PASS)**.
  - **Mode A (`F3_V33 ↔ F3_IN` wire-to-wire pinched short):** `V(F3_IN) = 3.2598 V` → **`4054.4 / 4095`** (`>4000` `FAULT_FSR_SHORT`), `I_R13 = 0.148 mA`.
  - **Mode B (`F4_V33 ↔ GND` pinched supply-to-ground short):** `V(F4_IN) = 0.0021 V` (`2.6 / 4095`), **`I_R14 = 14.95 mA`**, **`P_R14 = 49.2 mW < 100 mW`** 0603 rating; `I_LDO = 50.3 mA < 200 mA` (`95 mA / 161.5 mW` if all 4 fingers dead-shorted simultaneously); ratiometric crosstalk on healthy `F2` = **`0.0079 LSB`**.
- **`ADC1` Multiplexer Settling (`f_ADC = 42.5 MHz`, `C_ADC = 5.0 pF`, `R_ADC = 1.2 kΩ` max, `C_filt = 88 nF` X7R):**
  - Worst-case `3.20 V → 0.00 V` step: `SMP = 2.5` cyc (`58.8 ns`) = `0.490 LSB`; **`SMP ≥ 6.5` cyc (`≥ 153 ns`) = `0.228 LSB`**.
  - **Charge-pump DC crosstalk into open `22 kΩ` finger:** **`0.087 LSB @ 200 Hz`**, `0.437 LSB @ 1 kHz`, rising to **`21.8 LSB @ 50 kHz`** → firmware MUST use timer-triggered `200–1000 Hz` scans.
- **`1 ns`-Step `ngspice-47` EMI + `10,000`-Frame Monte Carlo DSP Results (`F4` Ring `280 mm`, `D = 5 mm`):**

| Harness & Filter Case (`1 ns` SPICE step) | Pure `ngspice` EMI (`mV_pp` / RMS LSB) | 12-bit Single Sample (RMS / Peak LSB) | 4× HW-OSR Output (RMS / Peak LSB) | Effective ENOB | False Contact Rate (`>8 LSB`) |
|---|---:|---:|---:|---:|---:|
| 1. Untwisted `5 mm`, **NO `100 nF`** *(cable only)* | **`497.76 mV_pp` / `26.13 LSB`** | `27.94 / 329.2 LSB` | `13.39 / 121.0 LSB` | `6.46 bits` | **`14.08%` (FAIL)** |
| 2. **Twisted `1 t/cm`, NO `100 nF`** *(cable only)* | **`2.65 mV_pp` (`-45.5 dB`) / `0.37 LSB`** | `0.74 / 3.2 LSB` | **`0.37 / 1.5 LSB`** | **`11.64 bits`** | **`0.00%` (PASS)** |
| 3. Untwisted + `100 nF` *(cable only)* | `1.824 mV_pp` / `0.105 LSB` | `0.79 / 3.2 LSB` | `0.40 / 1.5 LSB` | `11.53 bits` | `0.00%` (PASS) |
| 4. **Twisted + `100 nF`** *(cable only)* | **`0.009 mV_pp` / `0.001 LSB`** | **`0.79 / 2.8 LSB`** | **`0.40 / 1.5 LSB`** | **`11.54 bits`** | **`0.00%` (PASS)** |
| 5. **Twisted + `100 nF` + Worst-Case PCB `USB+SPI1` (`2 ns`)** | **`9.051 mV_pp` / `1.225 LSB`** | **`1.46 / 6.2 LSB`** | **`0.72 / 3.5 LSB`** | **`10.68 bits`** | **`0.00%` (PASS)** |

### 4.2 Tier-3 Analog Mic ([`mic_opamp3_ac_psrr_noise.cir`](mic_opamp3_ac_psrr_noise.cir), [`mic_opamp3_tran_alias.cir`](mic_opamp3_tran_alias.cir)) & Anti-Aliasing
- **Exact AC Transfer (`C19 = 0.85 µF` X5R derated + `Z_out = 300 Ω`, `OPAMP3` Normal Mode `GBW = 7.5 MHz`):**
  - **`-15×` Unfiltered:** Midband gain = `14.54×` (`23.3 dB`), `f_HP = 18.8 Hz`, `f_LP = 502.1 kHz`, linear clip = **`109.5 dB SPL`** (`0.788 V_pk` clean on `106 dB SPL` crash).
  - **`-31×` Unfiltered:** Gain = `30.00×` (`29.5 dB`), `f_HP = 18.8 Hz`, `f_LP = 251.6 kHz`, linear clip = **`103.3 dB SPL`**.
  - **`-63×` Unfiltered:** Gain = `60.78×` (`35.7 dB`), `f_HP = 18.8 Hz`, `f_LP = 126.1 kHz`, linear clip = **`97.1 dB SPL`**.
  - **`-31×` + Rev-B2 `R23 1 kΩ + C21 10 nF` `RC_AA`:** Gain = `27.28×` (`28.7 dB`, only `-0.8 dB` loss), `f_HP = 16.8 Hz`, **`f_LP = 14.14 kHz`**.
- **Total Input-Referred PSRR (`MIC_VDD` `220 Ω + 1 µF + 100 nF` + `MIC_BIAS` `100k/100k + 1 µF`, `@ -31×`):** **`55.9 dB @ 1 kHz`**, **`78.8 dB @ 10 kHz`**, **`84.7 dB @ 100 kHz`**.
- **Parseval-Verified Noise Floor & Wideband Aliasing Fold-Back (`55 dB SPL` `2.2 kHz` Gear Whine + `78 dB SPL` `21 kHz` Ultrasonic PWM + `42/83 kHz` `680 µV` Brush Arc + `PB2`-Side `105 kHz` `SPI1`):**

| Audio Architecture (`-31×` PGA, `32 kHz` Output Stream) | `.noise` Wideband Penalty | `55 dB SPL` Gear-Whine SINAD | Worst Aliased Spur | `94 dB SPL` Eff. SNR | Verdict |
|---|---:|---:|---:|---:|---|
| Unfiltered @ `16 kHz` Fs | `-16.7 dB` | **`-27.4 dB`** | `95.08 mV @ 5.0 kHz` (`-26.9 dBc`) | **`11.5 dB`** | **FAIL (severe aliasing)** |
| Unfiltered @ `32 kHz` Fs | `-13.7 dB` | **`-27.3 dB`** | `95.13 mV @ 11.0 kHz` (`-26.8 dBc`) | **`11.5 dB`** | **FAIL (severe aliasing)** |
| Unfiltered @ `256 kHz` + 129-tap `8×` FIR (`12 kHz`) → `32 kHz` | `~-3.3 dB` | **`+21.7 dB`** | `0.05 mV @ 4.9 kHz` (`+38.7 dBc`) | **`60.7 dB`** | **PASS** |
| Rev-B2 `R23 1 kΩ / C21 10 nF` @ `32 kHz` Fs | `-11.2 dB` | `-22.0 dB` | `48.02 mV @ 11.0 kHz` (`-21.9 dBc`) | `16.9 dB` | Marginal (needs oversampling) |
| **Rev-B2 `R23 1 kΩ / C21 10 nF` @ `256 kHz` + 129-tap `8×` FIR → `32 kHz`** *(Production Target)* | **`-1.9 dB`** | **`+23.0 dB`** | **`0.05 mV @ 8.0 kHz` (`+37.3 dBc`)** | **`62.1 dB`** | **OPTIMAL (`ZTS6216 + OPAMP3 + 12b ADC2` floor)** |

![ngspice-47 and DSP Co-Simulation of FSR400B and ZTS6216/OPAMP3](revb_spice_fsr_and_mic_cosim.png)

---

## 5. Reproducing the Suite

```bash
cd hardware/fsr_usb_stm32g431/sim/em_spice

# 1. Compile the CUDA 3D Yee FDTD + CPML solver (requires nvcc / CUDA GPU)
nvcc -O3 -arch=native fdtd3d_cuda.cu -o fdtd3d_cuda

# 2. Run analytical validation benchmarks & full-board 3D FDTD
python3 run_em_benchmarks.py
python3 run_revb_em_sim_a.py

# 3. Run 3D Thin-Wire MoM USB cable emissions & PEEC/MoM FSR harness EMI
python3 run_cable_antenna_emi.py

# 4. Run ngspice-47 co-simulation & end-to-end Python DSP pipeline (requires ngspice)
python3 run_spice_cosim.py
python3 run_dsp_pipeline.py

# 5. Regenerate all 3 engineering plots (requires revb_em_field_maps.npz from step 2)
python3 make_em_spice_plots.py
```

### Artifact Index
- **Solvers & Scripts:** [`fdtd3d_cuda.cu`](fdtd3d_cuda.cu), [`analytical_em.py`](analytical_em.py), [`run_em_benchmarks.py`](run_em_benchmarks.py), [`pcb_importer.py`](pcb_importer.py), [`run_revb_em_sim_a.py`](run_revb_em_sim_a.py), [`run_cable_antenna_emi.py`](run_cable_antenna_emi.py), [`run_spice_cosim.py`](run_spice_cosim.py), [`run_dsp_pipeline.py`](run_dsp_pipeline.py), [`make_em_spice_plots.py`](make_em_spice_plots.py)
- **Standalone Runnable `ngspice-47` Netlists:** [`fsr_4ch_dc_fault.cir`](fsr_4ch_dc_fault.cir), [`fsr_4ch_adc_mux.cir`](fsr_4ch_adc_mux.cir), [`fsr_4ch_emi_cosim.cir`](fsr_4ch_emi_cosim.cir), [`mic_opamp3_ac_psrr_noise.cir`](mic_opamp3_ac_psrr_noise.cir), [`mic_opamp3_tran_alias.cir`](mic_opamp3_tran_alias.cir)
- **Quantitative Results:** [`em_benchmarks_1_2.json`](em_benchmarks_1_2.json), [`em_benchmark_3_convergence.json`](em_benchmark_3_convergence.json), [`em_sim_a_results.json`](em_sim_a_results.json), [`em_sim_b_results.json`](em_sim_b_results.json), [`spice_cosim_results.json`](spice_cosim_results.json), [`dsp_cosim_results.json`](dsp_cosim_results.json)
- **Figures:** [`em_validation_and_pcb_fields.png`](em_validation_and_pcb_fields.png), [`em_cable_antenna_and_emi.png`](em_cable_antenna_and_emi.png), [`revb_spice_fsr_and_mic_cosim.png`](revb_spice_fsr_and_mic_cosim.png)
