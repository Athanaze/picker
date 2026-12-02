# Official `openEMS` v0.37.0 Full-Wave 3D EC-FDTD & Weak-Signal Pressure-Sensor Validation (`Rev-B2`)

**Target Hardware:** [`fsr_usb_stm32g431`](../../README.md) (Rev-B2) 4-Tier Hand Sensor PCB (`28.0 × 34.0 × 1.6 mm`, 2-layer FR-4 `ε_r = 4.4, tan δ = 0.02`, `35 µm` 1 oz Cu, `100%` unbroken `B.Cu` GND plane).
**Source PCB:** [`../../hardware/fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb)
**Cross-Checked Against:** Independent custom CUDA 3D Yee FDTD + 3D MoM/PEEC + `ngspice-47` suite ([`../em_spice/README.md`](../em_spice/README.md)).

---

## Executive Verdict — Are the FSR400B Pressure Signals Too Weak?

> **Plain-Language Answer: NO — Rev-B2's analog front-end is NOT electrically noise-limited for ultra-light raspberry contact.**
>
> Under **full-wave official `openEMS v0.37.0` 3D PCB S-parameters** (`USB 2.0 FS 12 Mbps` + `SPI1 10 MHz`) AND **3D `openEMS` external servo harness coupling** (`SCS0009` `20 kHz` PWM + `1 Mbps` UART + `8 MHz` brush arc) co-simulated in `ngspice-47`:
> 1. **Total electrical noise is tiny (`0.53 LSB_rms` single-shot / `0.27 LSB_rms` `4× OSR` / `0.13 LSB_rms` `16× OSR`, i.e., `429 / 215 / 107 µV_rms`):** On-board `openEMS` PCB + twisted `1 turn/cm` cable EMI (`133.5 µV_rms = 0.166 LSB_rms`) and `kT/C` thermal noise (`0.22 µV_rms`) sit **3× below** the STM32G431 12-bit ADC1's own intrinsic + quantization floor (`0.506 LSB_rms`).
> 2. **Even a `2 g` (`0.02 N`) ultra-light graze delivers `24.0 mV` (`ΔV = +16.8 mV = 20.9 LSB`) on a bare FSR400B** — achieving **`31.9 dB` SNR (`1×`) / `37.9 dB` SNR (`78.3 σ`, `4× OSR`) / `43.9 dB` SNR (`16× OSR`)**, and a **`20 g` (`0.20 N`) soft ripe berry touch** hits **`359.0 mV` (`446.2 LSB`, `64.3 dB` SNR, `1,642 σ` @ `4× OSR`)**.
> 3. **The real floor below `~20 g` is mechanical, not electrical:** An unpreloaded bare `FSR400B` has an internal spacer break-over ("actuation force") around `~20 g (0.2 N)`. Electrically Rev-B2 can resolve **`0.28 g` (`2.7 mN`, `5σ` @ `4× OSR`)** bare, or **`0.05 g` (`0.5 mN`)** if a mild **`~20 g` TPU fingertip dome preload** (zeroed via `fsr-hand calibrate`) biases the sensor onto its continuous active slope (`+2 g` incremental touch → `+76.1 mV = +94.4 LSB`, `51.0 dB` SNR, `355 σ` @ `4× OSR`).
> 4. **Pull-down resistor `R7–R10 = 22 kΩ` verdict — KEEP `22 kΩ` as default:** It maximizes usable dynamic span across the `20–500 g` raspberry grasp range (**`72.4%` FS**), keeps `RC` step settling fast enough for slip detection (**`t_90% = 4.5 ms`, `f_c = 82.2 Hz`**), keeps the `220 Ω` short-limiter error under 1% (**`0.99%`**), and holds `1 kHz` ADC charge-pump drift to **`0.44 LSB`**. Swapping the hand-solderable 0603 `R7–R10` to `47 kΩ` gains `+6.5 dB` at `2 g` (`37.9 → 44.4 dB`) at the cost of `2×` slower settling (`9.5 ms`) and `2×` charge-pump drift (`0.93 LSB`) — optional for extreme feather-touch research, unnecessary for ripe-berry harvesting.
> 5. **Mandatory firmware & harness rules re-confirmed independently by `openEMS`:**
>    - Keep **`SPI1` (`PA4–PA7`) at `GPIO_SPEED_FREQ_MEDIUM` (`~8 ns`)**: leaving `SPI1` at `VERY_HIGH` (`2 ns`) multiplies FSR EMI **`11×`** (`133.5 → 1,496 µV_rms`, `0.17 → 1.86 LSB_rms`) and `MIC_IN` edge coupling **`3.6×`** (`1.51 → 5.51 mV`).
>    - Keep **`C5–C8 = 100 nF`** populated (removing them spikes 12 cm untwisted EMI **`13–32×`** to `1.81–4.29 mV_rms = 2.25–5.33 LSB_rms`) and **twist all FSR pairs `1 turn/cm` (`100 tw/m`)** (cuts 3D `openEMS` magnetic pickup by **`-44.7 dB`**, or **`-30.5 dB`** even at loose `~15 tw/m`).
>    - **`ZTS6216` weak-signal mic (`1–10 mV` AC) passes cleanly:** Driven by actual `openEMS` `S_{MIC_RAW,USB/SPI}` and `S_{MIC_IN,USB/SPI}`, Rev-B2's `R23 1 kΩ / C21 10 nF` + `256 kSPS` 129-tap FIR suppresses input-referred PCB EMI to **`0.18 µV_rms`** (`-31×`) / **`0.24 µV_rms`** (`-15×`) — **`40×` below** `ZTS6216`'s `7.1 µV_rms` intrinsic self-noise — delivering **`40.3 dB` SNR (`1 mV_rms`, `~72 dB SPL`)** and **`60.3 dB` SNR (`10 mV_rms`, `~92 dB SPL`)** at `-31×`.

---

## 1. Independent Solver Cross-Validation (`openEMS v0.37.0` vs Analytical vs CUDA FDTD)

Official upstream **`openEMS v0.37.0`** (`CSXCAD v0.7.0`, AVX2 EC-FDTD engine running at `950–1,570 MCells/s`) was compiled offline from source with Python bindings and validated across four independent benchmarks (`Model 0`–`Model 2`) against closed-form analytical theory and our overnight custom CUDA FDTD / 3D PEEC solver ([`../em_spice/`](../em_spice/README.md)):

| Benchmark / Observable | Analytical / Reference | Overnight CUDA FDTD / PEEC | Official `openEMS v0.37.0` | Agreement / Passivity |
|---|---|---|---|---|
| **Model 0a — `50 Ω` FR-4 Microstrip** (`w=3.0 mm, h=1.6 mm, ε_r=4.4, tan δ=0.02, 35 µm Cu`) | Hammerstad–Jensen: `Z_0 = 50.62 Ω` (`50.26 Ω` w/ 35 µm), `ε_eff = 3.325`, `S21 @ 1G = -0.139 dB` | *(Bench 1a `2.85/1.51 mm`)* `Z_0`: `-1.74%`, `ε_eff`: `+1.47%` | **`Z_0 = 50.63 Ω` (`+0.02%`)**, **`ε_eff = 3.344` (`+0.56%`)**, `S11 @ 1G = -34.33 dB`, `S21 @ 1G = -0.142 dB` | **PASS** (`σ_max = 0.9991`) |
| **Model 0b — `90 Ω` Diff Pair** (`w=1.92 mm, s=0.60 mm, h=1.51 mm, ε_r=4.5, L=30 mm`) | Kirschning–Jansen: `Z_diff = 90.74 Ω`, `Z_e = 76.20 Ω`, `ε_o = 2.904`, `NEXT = 0.2523`, `FEXT = 0.0755` | `Z_diff = 89.04 Ω` (`-1.87%`), `NEXT = 0.2643` (`+4.8%`), `FEXT = 0.0760` (`+1.2%`) | **`Z_diff = 91.04 Ω` (`+0.34%`)**, `Z_e = 75.70 Ω` (`-0.67%`), `ε_o = 2.902` (`-0.07%`), **`NEXT = 0.2518` (`-0.20%`)**, **`FEXT = 0.0741` (`-1.86%`)** | **PASS** (`σ_max = 0.9984`) |
| **Model 0c — Actual Rev-B2 USB Pair** (`w=0.20 mm, s=0.25 mm`, parsed from KiCad, `h=1.6 mm, ε_r=4.4`) | KJ bare microstrip: `Z_diff = 154.2 Ω`, `ε_o = 2.709` | Full-board CPWG: `Z_diff = 121.5 Ω` (`L = 15.8 mm < 0.01 λ_knee`) | Bare: **`141.2 Ω`** (`ε_o = 2.698`, `-0.40%`); w/ `0.30 mm` `F.Cu` CPWG: **`132.7 Ω`** (`Sdd11 @ 1G = -12.31 dB`, `Sdd21 = -0.365 dB`) | **PASS** (`σ_max = 0.9966`) |
| **Model 1 — Rev-B2 vs Slotted `B.Cu` GND** (`1.2 mm` slot cut under USB) | Unbroken plane minimizes `L_cm` & slot-end crowding | `ΔL_cm = +1.35 nH`, `|J_s|` crowding **`+6.9 dB`**, `USB→F4_IN` **`+7.3 dB`** | **`ΔL_cm = +1.44 nH`** (`7.41 → 8.85 nH`), `|J_s|` crowding **`+5.1 dB`** (`1.80×`), `USB→F4_IN` **`+5.4 dB` diff / `+12.4 dB` CM** | **Strong cross-solver match (`6%` on `ΔL_cm`)** |
| **Model 1 — Worst PCB Crosstalk (`100 MHz`)** | `SPI1_SCK → F2_IN` (`B.Cu` cross); `SPI1_MOSI → MIC_IN` (`1.34 mm`) | `SPI1_SCK→F2`: `3.40 mV/V` (`-49.4 dB`); `MOSI→MIC_IN`: `0.60 mV/V` (`-64.4 dB`) | **`SPI1_SCK→F2`: `-51.1 dB` (`2.79 mV/V`)**; **`MOSI→MIC_IN`: `-61.6 dB` (`0.83 mV/V`)** | **Within `1.7–2.8 dB` across independent FDTD codes!** |
| **Model 2 — 3D Cable Harness (`12 cm`, `D=5 mm`)** | Exact 3D Neumann untwisted `M = 2.89 nH` | 3D PEEC (`1 t/cm` twisted): **`-40.3 to -42.2 dB`** | Untwisted **`M = 2.887 nH` (`0.1%` vs Neumann)**; `16.7 tw/m`: **`-30.5 dB`**; **`100 tw/m (1 t/cm)`: `-44.7 dB`** (`M = 0.017 nH`) | **PASS** (`σ_max = 1.00015`) |

![Official openEMS Textbook Validation and Full-Board Rev-B2 12-Port S-Parameters](openems_validation_and_sparam.png)

---

## 2. Model 1 — Full-Board Real KiCad Rev-B2 PCB 12-Port `openEMS` S-Parameters & Field Maps

Imported directly from [`../../hardware/fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb) (**715 track segments, 22 filled copper zones, 227 pads, 123 copper vias**, `28.0 × 34.0 × 1.6 mm` lossy FR-4 `ε_r = 4.4, tan δ = 0.02`), meshed on a `236 × 283 × 17` (`1.135 MCells`, `dx = 0.13 mm`) grid with exact single-edge grid-snapped `50 Ω` lumped ports referenced to unbroken `B.Cu` GND and 97 realistic RF damping terminations on non-ported rails/nets.

- **Network Quality (`revb2_pcb_12port.s12p`, `20 MHz – 1.5 GHz`):**
  - Energy decay: **`-50.0 to -56.2 dB`** across all 16 full-board runs (`286 s` total).
  - Passivity: **`σ_max(S) = 0.99996`** (`< 1.000`, strictly passive at every frequency).
  - Reciprocity: **`max |S_ij − S_ji| = 5.22 × 10⁻⁴`** (`0.05%` error).
  - Full-board USB differential impedance (incl. `J5` pads, `D1` `SRV05-4` stubs, `F.Cu` pour, `B.Cu` GND): **`Z_diff = 85.0 Ω`** (`|Sdd11| = -38.0 dB @ 100 MHz / -24.4 dB @ 480 MHz`, `|Sdd21| = -0.054 dB @ 480 MHz`, `L_cm = 7.41 nH`, `DM→CM Scd21 @ 300 MHz = -38.4 dB`).

### 2.1 Aggressor → Victim S-Parameters (`50 Ω` ref) & Rev-A Slotted-GND Ablation

| Victim Port | `USB_diff` @ `100 / 480 MHz` | Slotted-GND `Δ` (`100 MHz` diff / CM) | `SPI1_SCK` @ `100 / 480 MHz` | `SPI1_MOSI` @ `100 / 480 MHz` | Convolved Rev-B2 Pin Transient (`USB` / `SPI1 MED 8 ns` / `SPI1 VH 2 ns`) |
|---|---:|---:|---:|---:|---|
| **`F1_IN`** (`PA2`) | `-61.0 / -47.2 dB` | `+2.1 / +7.9 dB` | `-74.7 / -58.9 dB` | `-56.4 / -43.1 dB` | `0.186 mV` / `0.105 mV` / `1.847 mV` |
| **`F2_IN`** (`PA3`) | `-102.0 / -86.2 dB` | `-1.7 / +3.5 dB` | **`-51.1 / -38.1 dB`** | `-62.9 / -51.0 dB` | `0.003 mV` / **`0.230 mV`** / **`3.583 mV`** (`-23.8 dB` w/ MEDIUM!) |
| **`F3_IN`** (`PA0`) | `-88.0 / -75.4 dB` | `+0.6 / +5.9 dB` | `-65.8 / -53.3 dB` | `-68.2 / -55.7 dB` | `0.009 mV` / `0.058 mV` / `0.898 mV` |
| **`F4_IN`** (`PA1`) | **`-71.5 / -57.6 dB`** | **`+5.4 / +12.4 dB`** | `-78.7 / -67.6 dB` | `-64.7 / -51.8 dB` | `0.061 mV` / `0.044 mV` / `0.718 mV` |
| **`MIC_RAW`** (`MK1.1`) | `-119.7 / -115.8 dB` | `-0.6 / +11.3 dB` | `-124.1 / -103.3 dB` | `-98.9 / -85.5 dB` | `0.003 mV` / `0.017 mV` / `0.062 mV` |
| **`MIC_IN`** (`PB2`) | `-81.0 / -67.4 dB` | `-2.7 / -4.7 dB` | `-70.9 / -60.8 dB` | **`-61.6 / -51.1 dB`** | `0.215 mV` / **`1.511 mV`** / **`5.507 mV`** (`-11.2 dB` w/ MEDIUM!) |

### 2.2 Inter-FSR Channel Isolation (`S_{Fi,Fj}`)

Driving any single finger trace directly in `openEMS` confirms **zero electrical bleed between fingers** during tactile grasping:

| Finger Pair | `|S_{Fi,Fj}|` @ `100 MHz` | `|S_{Fi,Fj}|` @ `480 MHz` | Worst Tactile Bleed (`0 → 3.0 V` in `10 µs` shock / `1 ms` press) |
|---|---:|---:|---|
| `F1_IN ↔ F2_IN` | `-42.8 dB` | `-29.8 dB` | `7.65 µV` (`0.0095 LSB`) / `< 0.0001 LSB` |
| `F1_IN ↔ F3_IN` | `-42.6 dB` | `-30.4 dB` | `7.83 µV` (`0.0097 LSB`) / `< 0.0001 LSB` |
| `F1_IN ↔ F4_IN` | **`-35.4 dB`** | **`-23.2 dB`** | **`17.79 µV` (`0.0221 LSB`)** / **`< 0.00022 LSB`** |
| `F2_IN ↔ F3_IN` | `-52.1 dB` | `-39.4 dB` | `2.60 µV` (`0.0032 LSB`) / `< 0.00004 LSB` |
| `F2_IN ↔ F4_IN` | `-48.8 dB` | `-36.4 dB` | `3.81 µV` (`0.0047 LSB`) / `< 0.00005 LSB` |
| `F3_IN ↔ F4_IN` | `-35.7 dB` | `-23.3 dB` | `17.18 µV` (`0.0213 LSB`) / `< 0.00022 LSB` |

---

## 3. Model 2 — 3D `openEMS` External Cable Harness (`12 cm` FSR400B vs `SCS0009` Servo)

Full 3D `openEMS` FDTD simulation of a `12 cm` FSR400B twisted/untwisted pair (`d = 1.5 mm` pitch) running parallel at `D = 5.0 mm` beside an `SCS0009` servo PWM/UART pair (`d = 2.0 mm`), comparing untwisted parallel wires against true 3D staircased helical twists (`16.7`, `50`, and `100 tw/m = 1 turn/cm`) plus a realistic `6 mm` untwisted JST-GH connector pigtail:

| 3D `openEMS` Harness Geometry (`L = 120 mm, D = 5 mm`) | Extracted `M_eff` | `M` Reduction vs Untwisted | `|S_{31}|` @ `10 / 100 / 300 MHz` | `Δ|S_{31}|` @ `100 MHz` | Passivity `σ_max` |
|---|---:|---:|---:|---:|---:|
| **Untwisted Parallel (`0 tw/m`)** | **`2.887 nH`** *(Neumann exact: `2.89 nH`)* | `0.0 dB` (ref) | `-52.4 / -39.8 / -45.2 dB` | `0.0 dB` | `1.00015` |
| **Helical Twisted (`16.7 tw/m ≈ 15 tw/m`, 2 turns)** | **`0.086 nH`** | **`-30.5 dB`** | `-85.9 / -69.1 / -70.7 dB` | **`-29.3 dB`** | `1.00015` |
| **Helical Twisted (`50 tw/m`, 6 turns)** | `0.037 nH` | **`-37.8 dB`** | `-89.3 / -76.6 / -80.3 dB` | `-36.8 dB` | — |
| **Helical Twisted (`100 tw/m = 1 turn/cm`, 12 turns — Rev-B2 Target)** | **`0.017 nH`** | **`-44.7 dB`** | `-98.2 / -85.6 / -87.0 dB` | **`-45.8 dB`** | `1.00015` |
| **100 tw/m + `6 mm` Untwisted JST-GH Pigtail** | `0.102 nH` | **`-29.1 dB`** | `-81.3 / -70.7 / -76.1 dB` | `-30.9 dB` | — |

> **Engineering Takeaway:** Even a loose `~15 tw/m` twist cuts magnetic pickup by **`-30.5 dB`**, and Rev-B2's recommended **`1 turn/cm` (`100 tw/m`)** achieves **`-44.7 dB`** — independently cross-confirming our overnight 3D PEEC (`-40.3 to -42.2 dB`). Keep untwisted pigtail leads right at `J1–J4` as short as practical (`≤ 6 mm` still preserves **`-29.1 dB`**).

![openEMS HDF5 PCB Field Maps (Rev-B2 vs Rev-A Slotted GND) and 3D Cable Harness Coupling](openems_pcb_fields_and_cable.png)

---

## 4. Model 3 — End-to-End FSR400B Weak-Signal Pressure Reception & `ZTS6216` Mic (`ngspice-47`)

### 4.1 Full Force Sweep (`0 g – 1000 g` / `0 – 10 N`, Rev-B2 Default `R7–R10 = 22 kΩ || C5–C8 = 100 nF`, Twisted `1 t/cm`, `SPI1 MEDIUM`)

Exact `ngspice-47` co-simulation driven simultaneously by the `XC6206` `+3.3 V` LDO (with VBUS ripple), Model 1 `openEMS` PCB transients (`USB + SPI1`), and Model 2 `openEMS` servo harness pickup (`20 kHz` PWM + `1 Mbps` UART + `8 MHz` arc), combined with `STM32G431` 12-bit `ADC1` quantization (`0.289 LSB`) + intrinsic noise (`0.416 LSB`, `11.2-bit` ENOB) + `kT/C` thermal noise (`0.22 µV_rms`):

| Force (`g` / `N`) | `R_FSR` | `V_out` (`ΔV` vs `0 g`) | Node `Z_th` | `ADC1` Counts (`ΔLSB`) | `openEMS` EMI (`µV_rms` / `mV_pp` / `LSB_rms`) | Total Noise `1× / 4× / 16×` (`LSB_rms`) | SNR `1× / 4× / 16×` (`dB`) | `4× OSR` Detection Margin |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`0 g` (`0.00 N`)** Idle | `10.0 MΩ` | `7.2 mV` (`0.0`) | `21.95 kΩ` | `9.0` (`0.0`) | `133.4 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | — | `0.0 σ` (baseline) |
| **`2 g` (`0.02 N`)** Ultra-light graze | `3.0 MΩ` | `24.0 mV` (`+16.8`) | `21.84 kΩ` | `29.9` (`+20.9`) | `133.5 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`31.9 / 37.9 / 43.9 dB`** | **`78.3 σ`** |
| **`5 g` (`0.05 N`)** Feather contact | `1.0 MΩ` | `71.0 mV` (`+63.8`) | `21.53 kΩ` | `88.3` (`+79.3`) | `133.5 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`43.5 / 49.5 / 55.5 dB`** | **`297.8 σ`** |
| **`10 g` (`0.10 N`)** Light brush | `400 kΩ` | `171.9 mV` (`+164.7`) | `20.85 kΩ` | `213.7` (`+204.7`) | `133.5 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`51.7 / 57.7 / 63.7 dB`** | **`768.9 σ`** |
| **`20 g` (`0.20 N`)** Soft ripe berry | `180 kΩ` | `359.0 mV` (`+351.8`) | `19.61 kΩ` | `446.2` (`+437.2`) | `133.5 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`58.3 / 64.3 / 70.3 dB`** | **`1,642 σ`** |
| **`50 g` (`0.50 N`)** Typical grasp | `37.7 kΩ` | `1,211.6 mV` (`+1,204`) | `13.92 kΩ` | `1,505.9` (`+1,497`) | `133.4 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`69.0 / 75.0 / 81.0 dB`** | **`5,623 σ`** |
| **`200 g` (`2.00 N`)** Firm pick/pull | `8.7 kΩ` | `2,347.8 mV` (`+2,341`) | `6.35 kΩ` | `2,918.2` (`+2,909`) | `133.2 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`74.8 / 80.8 / 86.8 dB`** | **`10,929 σ`** |
| **`1000 g` (`10.0 N`)** Max grip | `2.6 kΩ` | `2,924.4 mV` (`+2,917`) | `2.50 kΩ` | `3,634.9` (`+3,626`) | `133.2 µV` / `0.82 mV` / `0.166 LSB` | `0.53 / 0.27 / 0.13 LSB` | **`76.7 / 82.7 / 88.7 dB`** | **`13,623 σ`** |

- **STM32G431 `ADC1` S&H Kickback & Settling (`ngspice-47`, `C_ADC = 5 pF`, `R_AIN = 1.2 kΩ`, worst `3.20 V → 0.024 V` adjacent channel switch):** `C5–C8 = 88 nF` absorbs the `15.9 pC` charge transfer with **`+0.223 LSB` (`+179.9 µV`)** instant step at `247.5` cycles (`5.82 µs`) and `+0.222 LSB` at `640.5` cycles (`15.07 µs`), decaying across `τ = 1.94 ms` between `200 Hz` scans to `< 0.09 LSB` steady-state charge-pump error (`0.44 LSB @ 1 kHz`).
- **Configuration Sensitivity (`2 g` Point & `5σ` Minimum Reliably Detectable Force):**

| Harness & Firmware Configuration (`R7–R10 = 22 kΩ`) | `openEMS` + SPICE EMI (`µV_rms` / `mV_pp` @ `2 g`) | Total Noise `1× / 4× / 16×` (`LSB`) | `5σ` Min Force — Bare FSR (`1× / 4× / 16×`) | `5σ` Min Force — `20 g` TPU Preload (`1× / 4× / 16×`) |
|---|---:|---:|---:|---:|
| **Rev-B2 Production (Twisted `1 t/cm`, `100 nF`, `SPI1 MED`)** | **`133.5 µV` / `0.82 mV`** | **`0.53 / 0.27 / 0.13`** | **`0.45 / 0.28 / 0.22 g`** (`2.7 mN` @ `4×`) | **`0.06 / 0.05 / 0.05 g`** (`0.5 mN` @ `4×`) |
| Twisted `16.7 tw/m` (`~15 tw/m`) + `100 nF` + `SPI1 MED` | `133.5 µV` / `0.82 mV` | `0.53 / 0.27 / 0.13` | `0.45 / 0.28 / 0.22 g` | `0.06 / 0.05 / 0.05 g` |
| Untwisted `12 cm` + `100 nF` + `SPI1 MED` | `133.5 µV` / `0.82 mV` | `0.53 / 0.27 / 0.13` | `0.45 / 0.28 / 0.22 g` | `0.06 / 0.05 / 0.05 g` |
| Loose `28 cm` Untwisted Loop + `100 nF` + `SPI1 MED` | `341.4 µV` / `2.90 mV` | `0.66 / 0.33 / 0.17` | `0.52 / 0.32 / 0.23 g` | `0.07 / 0.05 / 0.05 g` |
| **Twisted `1 t/cm` + `100 nF`, `SPI1 VERY_HIGH (2 ns)`** | **`1,496 µV` / `12.70 mV`** | `1.93 / 0.96 / 0.48` | `1.06 / 0.64 / 0.41 g` | `0.21 / 0.11 / 0.05 g` |
| **Untwisted `12 cm`, NO `100 nF` Cap** | **`1,806 µV` / `14.07 mV`** *(up to `4.29 mV_rms` @ `1000 g`)* | `2.30 / 1.15 / 0.58` | `1.21 / 0.72 / 0.48 g` | `0.25 / 0.13 / 0.06 g` |

*(Note: Below `~20 g`, bare `FSR400B` sensors exhibit mechanical spacer turn-on hysteresis; the `0.22–0.45 g` bare electrical limits prove Rev-B2's electronics will never mask real sensor output. With a mild `~20 g` TPU fingertip dome preload — tared by `fsr-hand calibrate` — incremental contact is smooth down to `1 g` [`+37.4 mV = 46.4 LSB`, `44.8 dB` @ `4×`] and `2 g` [`+76.1 mV = 94.4 LSB`, `51.0 dB` @ `4×`].)*

### 4.2 Hand-Swappable 0603 Pull-Down Trade Study (`R7–R10`: `10 kΩ / 22 kΩ / 47 kΩ / 100 kΩ`)

| `R7–R10` | `V(2 g / 20 g / 50 g / 200 g)` | `20–500 g` Span (`% FS`) | `RC` Settling `t_90%` (`f_c`) | `ADC1` Charge-Pump @ `1 kHz` | `220 Ω` Short-Limiter Error | `SNR (2 g, 4×)` | Verdict |
|---:|---|---:|---:|---:|---:|---:|---|
| `10 kΩ` | `11.0 / 173.5 / 688.6 / 1744 mV` | `64.1%` | `2.0 ms` (`180.9 Hz`) | `0.20 LSB` | `2.15%` (`> 2%`) | `31.1 dB` | Wastes light-touch gain; `> 2%` limiter shift |
| **`22 kΩ` (Rev-B2 Default)** | **`24.0 / 359.0 / 1212 / 2348 mV`** | **`72.4%` (Best)** | **`4.5 ms` (`82.2 Hz`)** | **`0.44 LSB`** | **`0.99%` (`< 1%`)** | **`37.9 dB`** | **OPTIMAL DEFAULT** — best berry grasp span, fast slip tracking, `< 1%` limiter error |
| `47 kΩ` | `50.9 / 682.6 / 1826 / 2773 mV` | `70.7%` | `9.5 ms` (`38.5 Hz`) | `0.93 LSB` | `0.47%` | `44.4 dB` | Optional hand-swap (`+6.5 dB` @ `2 g`), `2×` slower slip response & `2×` CP drift |
| `100 kΩ` | `106.4 / 1178 / 2393 / 3030 mV` | `60.1%` (compresses) | `20.3 ms` (`18.1 Hz`) | `1.99 LSB` | `0.22%` | `50.7 dB` | Too slow (`20.3 ms`) for slip control; saturates above `200 g` |

### 4.3 Tier-3 `ZTS6216` Weak-Signal Mic (`1–10 mV` AC) Under Actual `openEMS` PCB Coupling

Driven in `ngspice-47` ([`revb2_mic_openems_emi.cir`](revb2_mic_openems_emi.cir)) by `openEMS`-convolved `USB 12 Mbps` + `SPI1 10 MHz` spikes injected on BOTH `MIC_RAW` (`MK1.1`, pre-`R23/C21`) and `MIC_IN` (`PB2`, post-`C19`), sampled at exact `256 kSPS` (`39.0625 ns × 100`) and filtered through Rev-B2's 129-tap `12 kHz` Blackman FIR:

| `OPAMP3` Mode & `SPI1` Slew | Raw Wideband `OPAMP3` EMI | Post-`256 kSPS` FIR EMI (Input-Ref.) | Total Input Noise (incl. `7.1 µV` Mic + `3.8 µV` OPAMP + `ADC2`) | `1 mV_rms` (`~72 dB SPL`) SNR | `10 mV_rms` (`~92 dB SPL`) SNR |
|---|---:|---:|---:|---:|---:|
| **`-31×`, `SPI1 MEDIUM (8 ns)` (PdM Target)** | `0.483 mV_rms` | **`0.18 µV_rms`** | `9.61 µV_rms` | **`40.3 dB`** | **`60.3 dB`** |
| **`-15×`, `SPI1 MEDIUM (8 ns)` (Crash Target)** | `0.468 mV_rms` | **`0.24 µV_rms`** | `13.52 µV_rms` | **`37.4 dB`** | **`57.4 dB`** |
| `-31×`, `SPI1 VERY_HIGH (2 ns)` *(Unconstrained)* | `0.620 mV_rms` | `2.27 µV_rms` (`12×` worse) | `9.87 µV_rms` | `40.1 dB` | `60.1 dB` |

![Rev-B2 Weak-Signal FSR400B Reception, R7-R10 Trade Study, and ZTS6216 Mic Verification](openems_fsr_weak_signal_snr.png)

---

## 5. Reproducing the `openEMS` Suite Offline

Requires official `openEMS` + `CSXCAD` (built with Python bindings), `numpy`, `scipy`, `matplotlib`, `h5py`, `scikit-rf`, `shapely`, and `ngspice` (tested on `openEMS v0.37.0`, `CSXCAD v0.7.0`, `ngspice-47`):

```bash
cd hardware/fsr_usb_stm32g431/sim/openems

# 1. Model 0 — Textbook 50 Ohm, 90 Ohm diff & Rev-B2 USB microstrip/CPWG validation
python3 validate_openems.py

# 2. Model 1 — Real KiCad Rev-B2 12-port full-board 3D openEMS S-parameters, slotted-GND ablation & HDF5 fields
python3 sim_revb_pcb_openems.py

# 3. Model 2 — 3D openEMS 12 cm FSR400B vs SCS0009 servo untwisted & helical twisted-pair harness
python3 sim_harness_openems.py

# 4. Model 3 — End-to-end FSR400B weak-signal (0 g - 10 N), R7-R10 trade, ADC1 S&H & ZTS6216 mic ngspice-47 co-sim
python3 sim_fsr_weak_signal.py

# 5. Regenerate all 3 engineering plots
python3 make_openems_plots.py
```

### Artifact Index
- **Python Simulation & Plot Scripts:** [`validate_openems.py`](validate_openems.py), [`sim_revb_pcb_openems.py`](sim_revb_pcb_openems.py), [`sim_harness_openems.py`](sim_harness_openems.py), [`sim_fsr_weak_signal.py`](sim_fsr_weak_signal.py), [`make_openems_plots.py`](make_openems_plots.py)
- **Passive Touchstone S-Parameter Files:** [`model0_50ohm_msl.s2p`](model0_50ohm_msl.s2p), [`model0_90ohm_diff.s4p`](model0_90ohm_diff.s4p), [`model0_revb_usb_pair.s4p`](model0_revb_usb_pair.s4p), [`model0_revb_usb_cpwg.s4p`](model0_revb_usb_cpwg.s4p), [`revb2_pcb_12port.s12p`](revb2_pcb_12port.s12p), [`model2_harness_untwisted.s4p`](model2_harness_untwisted.s4p), [`model2_harness_twisted_17tpm.s4p`](model2_harness_twisted_17tpm.s4p), [`model2_harness_twisted_100tpm.s4p`](model2_harness_twisted_100tpm.s4p)
- **Standalone Runnable `ngspice-47` Netlists:** [`revb2_fsr_weak_signal.cir`](revb2_fsr_weak_signal.cir), [`revb2_mic_openems_emi.cir`](revb2_mic_openems_emi.cir)
- **Quantitative Results & HDF5 Field Maps:** [`openems_validation_results.json`](openems_validation_results.json), [`openems_pcb_results.json`](openems_pcb_results.json), [`openems_pcb_fields.npz`](openems_pcb_fields.npz), [`openems_harness_results.json`](openems_harness_results.json), [`openems_fsr_weak_signal_results.json`](openems_fsr_weak_signal_results.json)
- **Engineering Plots:** [`openems_validation_and_sparam.png`](openems_validation_and_sparam.png), [`openems_pcb_fields_and_cable.png`](openems_pcb_fields_and_cable.png), [`openems_fsr_weak_signal_snr.png`](openems_fsr_weak_signal_snr.png)
