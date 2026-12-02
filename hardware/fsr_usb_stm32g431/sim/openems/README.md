# Official `openEMS` v0.37.0 Full-Wave 3D EC-FDTD & Weak-Signal Pressure-Sensor Validation (`Rev-B2`)

**Target Hardware:** [`fsr_usb_stm32g431`](../../README.md) (Rev-B2) 4-Tier Hand Sensor PCB (`28.0 × 34.0 × 1.6 mm`, 2-layer FR-4 `ε_r = 4.4, tan δ = 0.02`, `35 µm` 1 oz Cu, `100%` unbroken `B.Cu` GND plane).
**Source PCB:** [`../../hardware/fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb)
**Cross-Checked Against:** Independent custom CUDA 3D Yee FDTD + 3D MoM/PEEC + `ngspice-47` suite ([`../em_spice/README.md`](../em_spice/README.md)).

---

## Executive Verdict — Are the FSR400B Pressure Signals Too Weak?

> **Plain-Language Answer: NO — Rev-B2's analog front-end cleanly resolves ultra-light raspberry contact across all 4 fingers.**
>
> Under **full-wave official `openEMS v0.37.0` 20-port (2-end) PCB S-parameters** converted via **exact multi-port admittance loading** (`S → Y → V = -(Y + Y_L)⁻¹ I_src`, ZERO baked-in `50 Ω` far-end loads, true **`6.6 V` USB 2.0 FS `J↔K` differential swing + `400 ps` skew**, real **`5 pF` CMOS `SPI1`**, real `88 nF || 22 kΩ` `C5–C8`, real `4 pF` `ADC1` pins, real `300 Ω` `MK1` → `R23/C21/C19` → `10 kΩ || 4 pF` `PB2`) AND **3D `openEMS` external servo harness coupling** (`SCS0009` `20 kHz` PWM + `1 Mbps` UART + `8 MHz` brush arc with exact `0.98 / 0.72 pF` 28 AWG PVC single-ended capacitance) co-simulated in `ngspice-47`:
> 1. **Honest Worst-Channel vs Quiet-Channel Noise Budget (`R7–R10 = 22 kΩ || C5–C8 = 100 nF`, Twisted `1 t/cm`, `SPI1 MEDIUM`):**
>    - On the **worst-case FSR channel (`F1_IN`, routed beside `USB_DM`) during continuous active `12 Mbps` USB traffic**, exact 20-port loaded PCB + harness EMI is **`710.1 µV_rms` (`0.88 LSB_rms`, `8.31 mV_pp`)** — giving total noise of **`1.02 LSB_rms`** (`819 µV_rms`) single-shot (`1×`), dropping to **`0.51 LSB_rms` (`410 µV_rms`) with `4×` hardware oversampling** and **`0.25 LSB_rms` (`205 µV_rms`) with `16×` hardware oversampling**!
>    - On **`F2_IN` / `F3_IN` / `F4_IN`** (and on `F1_IN` during the `>90%` idle time between `200 Hz` USB telemetry packets), PCB USB coupling drops `6–80×` (`0.269 mV_rms` on `F4_IN`, `0.035 mV_rms` on `F3_IN`, `0.009 mV_rms` on `F2_IN`), leaving total noise at **`0.54 / 0.27 / 0.14 LSB_rms`** (`1× / 4× / 16×`, cable-only EMI = `153 µV_rms = 0.19 LSB_rms`, `kT/C = 0.22 µV_rms`).
> 2. **High SNR from Ultra-Light Touch to Max Grip (Even on Continuous-USB Worst-Case `F1_IN`):**
>    - **`2 g` (`0.02 N`, sub-actuation extrapolated `< 20 g` break-over):** `V_out = 24.0 mV` (`ΔV = +16.8 mV = +20.9 LSB`) → **`26.2 dB` (`1×`) / `32.3 dB` (`41.0 σ`, `4× OSR`) / `38.3 dB` (`16× OSR`)**!
>    - **`26 g` (`0.255 N`, exact Interlink `PDS-10004-C` `GRAPH_RF` anchor — soft ripe berry):** `V_out = 359.0 mV` (`ΔV = +351.8 mV = +437.2 LSB`) → **`52.7 dB` (`1×`) / `58.7 dB` (`860 σ`, `4× OSR`) / `64.7 dB` (`16× OSR`)**!
>    - **`50 g` (`0.49 N`, typical berry grasp):** `V_out = 1,211.6 mV` (`1,506 LSB`) → **`69.4 dB` (`2,948 σ`, `4× OSR`)**!
> 3. **The Real Floor Below `~20 g` is Mechanical, Not Electrical:** An unpreloaded bare `FSR400B` has an internal spacer actuation knee around `ACTUATION_G = 20 g` (`GRAPH_RF` starts at `26 g = 180 kΩ`). Electrically, Rev-B2 resolves **`0.66 / 0.40 / 0.20 g`** (`1× / 4× / 16×`, `5σ` worst-channel bare extrapolation) — and with a mild **`26 g` TPU fingertip dome preload** (zeroed via `fsr-hand calibrate`, operating 100% inside the digitized `GRAPH_RF` curve with zero extrapolation!), incremental touch resolves down to **`0.031 / 0.016 / 0.008 g`** (`0.16 mN` @ `4× OSR`; `+1 g` → `+151.5 mV = +188 LSB`, `51.4 dB` @ `4× OSR`).
> 4. **Pull-Down Resistor `R7–R10 = 22 kΩ` Verdict — KEEP `22 kΩ` as Default:** Maximizes dynamic span across the `26–500 g` ripe-raspberry grasp range (**`72.4%` FS**), keeps `RC` settling fast for slip detection (**`t_90% = 4.5 ms`, `f_c = 82.2 Hz`**), keeps the `220 Ω` short-limiter shift `< 1%` (**`0.99%`**), and holds `1 kHz` ADC1 charge-pump crosstalk to **`0.44 LSB`**. Swapping the hand-solderable 0603 `R7–R10` to `47 kΩ` gains `+6.4 dB` at `2 g` (`32.3 → 38.7 dB`) at `2×` slower settling (`9.5 ms`) and `2×` charge-pump drift (`0.93 LSB`).
> 5. **Mandatory Hardware & Firmware Rules Independently Confirmed by `openEMS`:**
>    - **Populate `C5–C8 = 100 nF`:** Removing `C5–C8` collapses `2 g` SNR from `+32.3 dB` to **`-6.3 dB` FAIL** (`69.6 mV_rms = 541 mV_pp = 86.5 LSB_rms` on untwisted 12 cm cable + no-cap PCB; `5σ` min force degrades `27×` from `0.40 g` to `10.9 g` @ `4× OSR`).
>    - **Set `SPI1` (`PA4–PA7`) to `GPIO_SPEED_FREQ_MEDIUM` (`~8 ns`):** Cuts exact 20-port `5 pF`-loaded `SPI1_SCK → F2_IN` from `4.89 mV` (`2 ns`) to **`0.185 mV` (`-28.4 dB`)**, `SPI1_MOSI → F1_IN` from `4.52 mV` to **`0.108 mV` (`-32.4 dB`)**, and `SPI1_MOSI → MIC_IN` from `1.43 mV` to **`0.076 mV` (`-25.5 dB`)**.
>    - **Twist FSR pairs `1 turn/cm` (`100 tw/m`)** (`-44.7 dB` magnetic rejection in 3D `openEMS`, or `-30.5 dB` even at loose `~15 tw/m`) and use **`4×` (or `16×`) `ADC1` hardware oversampling** to keep worst-channel continuous-USB noise `≤ 0.51 LSB_rms`.
>    - **`ZTS6216` Weak-Signal Mic (`1–10 mV` AC) Passes Even Under Worst-Case In-Band Aliasing:** Driven in `ngspice-47` (`TMAX = 1 ns`) by true `5 pF`-loaded 20-port `openEMS` coupling + broadband PRBS-7 `12 Mbps` USB, Rev-B2's `R23 1 kΩ / C21 10 nF` + `256 kSPS` 129-tap FIR keeps input-referred PCB EMI to **`0.20 µV_rms`** at real STM32G431 `SPI1 = 10.625 MHz` (`-31×`, `40.3 / 60.3 dB` SNR at `1 / 10 mV_rms`) — and **`0.33 µV_rms`** (`SPI1 MED`) / **`0.82 µV_rms`** (`SPI1 VH`) even when intentionally tuned to the worst-case **`10.244 MHz` (`40 × 256 kHz + 4.0 kHz`)** frequency that aliases straight inside the `12 kHz` audio passband (`9–21×` below `ZTS6216`'s `7.1 µV_rms` intrinsic self-noise!).

---

## 1. Independent Solver Cross-Validation (`openEMS v0.37.0` vs Analytical vs CUDA FDTD)

Official upstream **`openEMS v0.37.0`** (`CSXCAD v0.7.0`, AVX2 EC-FDTD CPU engine at `950–1,570 MCells/s`) was compiled offline from source with Python bindings and validated across four independent benchmarks (`Model 0`–`Model 2`) against closed-form analytical theory and our overnight custom CUDA FDTD / 3D PEEC solver ([`../em_spice/`](../em_spice/README.md)):

| Benchmark / Observable | Analytical / Reference | Overnight CUDA FDTD / PEEC | Official `openEMS v0.37.0` | Agreement / Passivity |
|---|---|---|---|---|
| **Model 0a — `50 Ω` FR-4 Microstrip** (`w=3.0 mm, h=1.6 mm, ε_r=4.4, tan δ=0.02, 35 µm Cu`) | Hammerstad–Jensen: `Z_0 = 50.62 Ω` (`50.26 Ω` w/ 35 µm), `ε_eff = 3.325`, `S21 @ 1G = -0.139 dB` | *(Bench 1a `2.85/1.51 mm`)* `Z_0`: `-1.74%`, `ε_eff`: `+1.47%` | **`Z_0 = 50.63 Ω` (`+0.02%`)**, **`ε_eff = 3.344` (`+0.56%`)**, `S11 @ 1G = -34.33 dB`, `S21 @ 1G = -0.142 dB` | **PASS** (`σ_max = 0.9991`) |
| **Model 0b — `90 Ω` Diff Pair** (`w=1.92 mm, s=0.60 mm, h=1.51 mm, ε_r=4.5, L=30 mm`) | Kirschning–Jansen: `Z_diff = 90.74 Ω`, `Z_e = 76.20 Ω`, `ε_o = 2.904`, `NEXT = 0.2523`, `FEXT = 0.0755` | `Z_diff = 89.04 Ω` (`-1.87%`), `NEXT = 0.2643` (`+4.8%`), `FEXT = 0.0760` (`+1.2%`) | **`Z_diff = 91.04 Ω` (`+0.34%`)**, `Z_e = 75.70 Ω` (`-0.67%`), `ε_o = 2.902` (`-0.07%`), **`NEXT = 0.2518` (`-0.20%`)**, **`FEXT = 0.0741` (`-1.86%`)** | **PASS** (`σ_max = 0.9984`) |
| **Model 0c — Actual Rev-B2 USB Pair** (`w=0.20 mm, s=0.25 mm`, parsed from KiCad, `h=1.6 mm, ε_r=4.4`) | KJ bare microstrip: `Z_diff = 154.2 Ω`, `ε_o = 2.709` | Full-board CPWG: `Z_diff = 121.5 Ω` (`L = 15.8 mm < 0.01 λ_knee`) | Bare: **`141.2 Ω`** (`ε_o = 2.698`, `-0.40%`); w/ `0.30 mm` `F.Cu` CPWG: **`132.7 Ω`** (`Sdd11 @ 1G = -12.31 dB`, `Sdd21 = -0.365 dB`) | **PASS** (`σ_max = 0.9966`) |
| **Model 1 — Rev-B2 vs Slotted `B.Cu` GND** (`1.2 mm` slot cut under USB) | Unbroken plane minimizes `L_cm` & slot-end crowding | `ΔL_cm = +1.35 nH`, `|J_s|` crowding **`+6.9 dB`**, `USB→F4_IN` **`+7.3 dB`** | **`ΔL_cm = +1.44 nH`** (`7.41 → 8.85 nH`), `|J_s|` crowding **`+5.1 dB`** (`1.80×`), `USB→F4_IN` **`+5.4 dB` diff / `+12.4 dB` CM** | **Strong match (`6%` on `ΔL_cm`)** |
| **Model 1 — Worst PCB Crosstalk (`100 MHz`, `50 Ω` ref)** | `SPI1_SCK → F2_IN` (`B.Cu` cross); `SPI1_MOSI → MIC_IN` (`1.34 mm`) | `SPI1_SCK→F2`: `3.40 mV/V` (`-49.4 dB`); `MOSI→MIC_IN`: `0.60 mV/V` (`-64.4 dB`) | **`SPI1_SCK→F2`: `-51.1 dB` (`2.79 mV/V`)**; **`MOSI→MIC_IN`: `-61.6 dB` (`0.83 mV/V`)** | **Within `1.7–2.8 dB` across FDTD codes** |
| **Model 2 — 3D Cable Harness (`12 cm`, `D=5 mm`)** | **Exact 3D Neumann filament integral: `M = 3.074 nH`** | 3D PEEC (`1 t/cm` twisted): **`-40.3 to -42.2 dB`** | Z-matrix untwisted **`M = 3.006 nH` (`-2.19%` vs exact Neumann)**; `16.7 tw/m`: **`-30.5 dB`**; **`100 tw/m (1 t/cm)`: `-44.7 dB`** (`0.017 nH`) | **PASS** (`σ_max = 1.00015`, recip `≤ 3e-5`) |

![Official openEMS Textbook Validation and Full-Board Rev-B2 20-Port S-Parameters](openems_validation_and_sparam.png)

---

## 2. Model 1 — Full-Board Real KiCad Rev-B2 PCB 20-Port (2-End) `openEMS` S-Parameters & Field Maps

Imported directly from [`../../hardware/fsr_usb_stm32g431.kicad_pcb`](../../hardware/fsr_usb_stm32g431.kicad_pcb) (**715 track segments, 22 filled copper zones, 227 pads, 123 copper vias**, `28.0 × 34.0 × 1.6 mm` lossy FR-4 `ε_r = 4.4, tan δ = 0.02`), meshed on a `236 × 283 × 17` (`1.135 MCells`, `dx = 0.13 mm`) grid with **20 genuine 2-end `openEMS` lumped ports** (BOTH ends of `USB_DP/DM`, `SPI1_SCK/MOSI`, `F1..F4`, `MIC_RAW`, and `MIC_IN` ported — **zero baked-in `50 Ω` far-end loads**!) plus 97 realistic RF damping terminations on non-ported rails/nets.

- **Network Quality (`revb2_pcb_20port.s20p`, `20 MHz – 1.5 GHz`, 149 pts):**
  - Energy decay: **`-50.0 to -56.2 dB`** across all 24 full-board runs (`432 s` total).
  - Passivity: **`σ_max(S_20) = 1.00071`** (`PASS ≤ 1.005`).
  - Reciprocity: **`max |S_ij − S_ji| = 7.11 × 10⁻⁴`** (`0.07%` error).
  - Full-board USB differential impedance (incl. `J5` pads, `D1` `SRV05-4` stubs, `F.Cu` pour, `B.Cu` GND): `Z_diff = 85.0 Ω` (`L_cm = 7.41 nH`, `DM→CM Scd21 @ 300 MHz = -38.4 dB`).

### 2.1 Aggressor → Victim `50 Ω` S-Parameters, Slotted-GND Ablation & Exact 20-Port Real-Load Transients

Real-load transients below are computed by converting `revb2_pcb_20port.s20p` to `Y_pcb(f)` and solving `(Y_pcb + Y_L)_rr · V_r = −Y_rd · V_d` with exact physical Rev-B2 loads (`USB` `45 Ω/line`, true **`6.6 V` `J↔K` diff swing + `400 ps` skew**; `SPI1` `35 Ω` → **`5 pF` CMOS** at `U3`; `FSR` `4 pF` at `U1` ↔ `22 kΩ || 88 nF` at `C5–C8`; `MIC` `300 Ω` `MK1` → `R23 1 kΩ / C21 10 nF / C19 0.85 µF` → `10 kΩ || 4 pF` `PB2`):

| Victim Port | `50 Ω` `USB_diff` (`100/480M`) | Slotted-GND `Δ` (`100M` diff / CM) | `50 Ω` `SPI1_SCK` / `MOSI` (`100M`) | Exact 20-Port Loaded `USB` (`6.6 V + 400 ps`, pk / RMS) | Exact 20-Port Loaded `SPI1` (`5 pF` CMOS, `MED 8 ns` / `VH 2 ns` pk) |
|---|---:|---:|---:|---:|---:|
| **`F1_IN`** (`PA2`) | `-61.0 / -47.2 dB` | `+2.1 / +7.9 dB` | `-74.7 / -56.4 dB` | **`4.087 mV` / `0.706 mV_rms`** | `0.122 mV` / **`5.365 mV`** |
| **`F2_IN`** (`PA3`) | `-102.0 / -86.2 dB` | `-1.7 / +3.5 dB` | **`-51.1`** / `-62.9 dB` | `0.049 mV` / `0.009 mV_rms` | **`0.217 mV`** / **`5.619 mV`** *(SCK `4.89 mV`)* |
| **`F3_IN`** (`PA0`) | `-88.0 / -75.4 dB` | `+0.6 / +5.9 dB` | `-65.8 / -68.2 dB` | `0.209 mV` / `0.035 mV_rms` | `0.067 mV` / `2.035 mV` |
| **`F4_IN`** (`PA1`) | **`-71.5 / -57.6 dB`** | **`+5.4 / +12.4 dB`** | `-78.7 / -64.7 dB` | `1.639 mV` / `0.269 mV_rms` | `0.033 mV` / `2.333 mV` |
| **`MIC_RAW`** (`MK1.1`) | `-119.7 / -115.8 dB` | `-0.6 / +11.3 dB` | `-124.1 / -98.9 dB` | `0.001 mV` / `<0.001 mV_rms` | `0.005 mV` / `0.029 mV` |
| **`MIC_IN`** (`PB2`) | `-81.0 / -67.4 dB` | `-2.7 / -4.7 dB` | `-70.9` / **`-61.6 dB`** | `0.450 mV` / `0.077 mV_rms` | **`0.098 mV`** / **`1.939 mV`** *(MOSI `1.43 mV`)* |

### 2.2 Inter-FSR Channel Isolation (`S_{Fi,Fj}`)

| Finger Pair | `50 Ω` `|S_{Fi,Fj}|` (`100 / 480 MHz`) | Exact 20-Port Loaded Bleed (`0 → 3.0 V` in `10 µs` shock / `1 ms` press) |
|---|---:|---|
| `F1_IN ↔ F2_IN` | `-42.8 / -29.8 dB` | `0.255 µV` (`0.00032 LSB`) / `< 0.000004 LSB` |
| `F1_IN ↔ F3_IN` | `-42.6 / -30.4 dB` | `0.313 µV` (`0.00039 LSB`) / `< 0.000004 LSB` |
| `F1_IN ↔ F4_IN` | **`-35.4 / -23.2 dB`** | `0.531 µV` (`0.00066 LSB`) / `< 0.000007 LSB` |
| `F2_IN ↔ F3_IN` | `-52.1 / -39.4 dB` | `0.124 µV` (`0.00015 LSB`) / `< 0.000002 LSB` |
| `F2_IN ↔ F4_IN` | `-48.8 / -36.4 dB` | `0.174 µV` (`0.00022 LSB`) / `< 0.000003 LSB` |
| `F3_IN ↔ F4_IN` | `-35.7 / -23.3 dB` | **`0.634 µV` (`0.00079 LSB`)** / **`< 0.000008 LSB`** |

---

## 3. Model 2 — 3D `openEMS` External Cable Harness (`12 cm` FSR400B vs `SCS0009` Servo)

Full 4-port 3D `openEMS` FDTD simulation of a `12 cm` FSR400B pair (`d_fsr = 1.5 mm`) parallel at `D = 5.0 mm` beside an `SCS0009` servo pair (`d_srv = 2.0 mm`), exciting **BOTH P1 (servo) AND P3 (helical FSR; plus P2/P4 for the asymmetric pigtail)** so all `.s4p` files carry genuine 3D helical FSR-pair `S33/S43` parameters (`L_fsr` increases smoothly `145.9 → 174.9 nH` with twist helix length!). Effective mutual inductance `M_eff` is extracted from the exact 4-port `Z`-matrix shorted-far-end Schur complement (`Z_loop = Z_aa − Z_ab Z_bb⁻¹ Z_ba`, `40–100 MHz`), cross-checked against the **exact closed-form 3D Neumann filament integral (`3.0737 nH`)** — NOT the far-field dipole approximation (`2.88 nH`):

| 3D `openEMS` Harness Geometry (`L = 120 mm, D = 5 mm`) | Extracted Z-Matrix `M_eff` (`L_fsr`) | `M` Reduction vs Untwisted | `|S_{31}|` @ `10 / 100 / 300 MHz` | Passivity `σ_max` / Recip. |
|---|---:|---:|---:|---:|
| **Untwisted Parallel (`0 tw/m`)** | **`3.006 nH`** *(`-2.19%` vs exact Neumann `3.074 nH`; `145.9 nH`)* | `0.0 dB` (ref) | `-52.6 / -39.8 / -45.2 dB` | `1.00014` / `3.0e-5` |
| **Helical Twisted (`16.7 tw/m ≈ 15 tw/m`, 2 turns)** | **`0.090 nH`** *(`150.5 nH`)* | **`-30.5 dB`** | `-82.0 / -69.2 / -70.7 dB` | `1.00014` / `3.5e-6` |
| **Helical Twisted (`50 tw/m`, 6 turns)** | `0.041 nH` *(`159.3 nH`)* | **`-37.3 dB`** | `-88.9 / -76.9 / -80.3 dB` | `1.00015` / `4.8e-6` |
| **Helical Twisted (`100 tw/m = 1 turn/cm`, 12 turns — Rev-B2 Target)** | **`0.017 nH`** *(`174.9 nH`)* | **`-44.7 dB`** | `-99.0 / -85.6 / -87.0 dB` | `1.00015` / `7.4e-6` |
| **100 tw/m + `6 mm` Untwisted JST-GH Pigtail** | `0.100 nH` *(`175.2 nH`)* | **`-29.6 dB`** | `-82.0 / -70.7 / -76.1 dB` | `1.00014` / `2.6e-5` |

- **28 AWG PVC Single-Ended Maxwell Capacitance (`L = 120 mm, D = 5 mm, h_gnd = 15 mm, ε_r = 2.2`):** **`C_m,se = 0.978 pF`** (untwisted near-wire) / **`0.715 pF`** (twisted wire average), wired directly into Model 3 `ngspice-47` for single-ended `SCS0009` `0–6 V` PWM & `0–5 V` UART pickup into asymmetric `Fn_IN`.

![openEMS HDF5 PCB Field Maps (Rev-B2 vs Rev-A Slotted GND) and 3D Cable Harness Coupling](openems_pcb_fields_and_cable.png)

---

## 4. Model 3 — End-to-End FSR400B Weak-Signal Pressure Reception & `ZTS6216` Mic (`ngspice-47`)

### 4.1 Full Force Sweep (`0 g – 1000 g` / `0 – 9.8 N`, Rev-B2 Default `R7–R10 = 22 kΩ || C5–C8 = 100 nF`, Twisted `1 t/cm`, `SPI1 MEDIUM`, Continuous-USB Worst Channel `F1_IN`)

Exact `ngspice-47` co-simulation ([`revb2_fsr_weak_signal.cir`](revb2_fsr_weak_signal.cir)) driven simultaneously by the `XC6206` `+3.3 V` LDO, exact 20-port impulse-matched `openEMS` `PWL` transients (`6.6 V` USB + `5 pF` SPI1), and Model 2 `openEMS` servo harness coupling (`M_eff` + `0.978 / 0.715 pF` `C_m,se`), combined with `STM32G431` 12-bit `ADC1` quantization (`0.289 LSB`) + intrinsic noise (`0.416 LSB`, `11.2-bit` ENOB) + `kT/C` (`0.22 µV_rms`). Interlink `PDS-10004-C` `GRAPH_RF` anchors (`≥ 26 g`) are imported verbatim from [`../../../docs/media/src/fsr400_data.py`](../../../docs/media/src/fsr400_data.py):

| Force (`g` / `N`) | Curve Source | `R_FSR` | `V_out` (`ΔV` vs `0 g`) | `ADC1` Counts (`ΔLSB`) | Worst-Ch `F1_IN` EMI (`µV_rms` / `mV_pp` / `LSB_rms`) | Total Noise `1× / 4× / 16×` (`LSB_rms`) | SNR `1× / 4× / 16×` (`dB`) | `4× OSR` Margin |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`0 g` (`0.00 N`)** Idle | Datasheet open | `10.0 MΩ` | `7.2 mV` (`0.0`) | `9.0` (`0.0`) | `710.1 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | — | `0.0 σ` |
| **`2 g` (`0.02 N`)** Ultra-light | Sub-`20 g` extrap. | `3.0 MΩ` | `24.0 mV` (`+16.8`) | `29.9` (`+20.9`) | `710.1 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`26.2 / 32.3 / 38.3 dB`** | **`41.0 σ`** |
| **`5 g` (`0.05 N`)** Feather | Sub-`20 g` extrap. | `1.0 MΩ` | `71.0 mV` (`+63.8`) | `88.3` (`+79.3`) | `710.0 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`37.8 / 43.9 / 49.9 dB`** | **`155.8 σ`** |
| **`10 g` (`0.10 N`)** Light brush | Sub-`20 g` extrap. | `400 kΩ` | `171.9 mV` (`+164.7`) | `213.7` (`+204.7`) | `709.9 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`46.1 / 52.1 / 58.1 dB`** | **`402.5 σ`** |
| **`20 g` (`0.20 N`)** Actuation | `ACTUATION_G` knee | `250 kΩ` | `266.7 mV` (`+259.5`) | `331.5` (`+322.5`) | `709.8 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`50.0 / 56.0 / 62.1 dB`** | **`634.2 σ`** |
| **`26 g` (`0.26 N`)** Soft berry | **Exact `GRAPH_RF`** | **`180 kΩ`** | **`359.0 mV` (`+351.8`)** | **`446.2` (`+437.2`)** | `709.7 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`52.7 / 58.7 / 64.7 dB`** | **`859.9 σ`** |
| **`50 g` (`0.49 N`)** Grasp | **Exact `GRAPH_RF`** | `37.7 kΩ` | `1,211.6 mV` (`+1,204`) | `1,505.9` (`+1,497`) | `708.5 µV` / `8.31 mV` / `0.88 LSB` | `1.02 / 0.51 / 0.25 LSB` | **`63.4 / 69.4 / 75.4 dB`** | **`2,948 σ`** |
| **`200 g` (`1.96 N`)** Firm pick | **Exact `GRAPH_RF`** | `8.7 kΩ` | `2,347.8 mV` (`+2,341`) | `2,918.2` (`+2,909`) | `705.4 µV` / `8.32 mV` / `0.88 LSB` | `1.01 / 0.51 / 0.25 LSB` | **`69.2 / 75.2 / 81.2 dB`** | **`5,748 σ`** |
| **`1000 g` (`9.81 N`)** Max grip | **Exact `GRAPH_RF`** | `2.6 kΩ` | `2,924.4 mV` (`+2,917`) | `3,634.9` (`+3,626`) | `701.5 µV` / `8.32 mV` / `0.87 LSB` | `1.01 / 0.50 / 0.25 LSB` | **`71.1 / 77.1 / 83.2 dB`** | **`7,194 σ`** |

- **STM32G431 `ADC1` S&H Settling (`ngspice-47`, `C_ADC = 5 pF`, `R_AIN = 1.2 kΩ`, `3.20 V → 0.024 V` adjacent switch):** `+0.2232 LSB (+179.9 µV)` at `247.5` cyc (`5.82 µs`) and `+0.2221 LSB` at `640.5` cyc (`15.07 µs`), decaying across `τ = 1.94 ms` to `< 0.09 LSB` @ `200 Hz` (`0.44 LSB @ 1 kHz`).
- **Configuration Sensitivity (`2 g` Point & `5σ` Minimum Reliably Detectable Force, Grid Floor `0.005 g`):**

| Harness & Firmware Configuration (`R7–R10 = 22 kΩ`) | `openEMS` + SPICE EMI (`µV_rms` / `mV_pp` @ `2 g`) | Total Noise `1× / 4× / 16×` (`LSB`) | `5σ` Min Force — Bare Extrap. (`1× / 4× / 16×`) | `5σ` Min Force — `26 g` TPU Preload (`1× / 4× / 16×`) |
|---|---:|---:|---:|---:|
| **Rev-B2 Production (Twisted `1 t/cm`, `100 nF`, `SPI1 MED`, Worst `F1_IN`)** | **`710.1 µV` / `8.31 mV`** | **`1.02 / 0.51 / 0.25`** | **`0.66 / 0.40 / 0.20 g`** | **`0.031 / 0.016 / 0.008 g`** (`0.16 mN` @ `4×`) |
| Twisted `16.7 tw/m` (`~15 tw/m`) + `100 nF` + `SPI1 MED` | `710.1 µV` / `8.31 mV` | `1.02 / 0.51 / 0.25` | `0.66 / 0.40 / 0.20 g` | `0.031 / 0.016 / 0.008 g` |
| Untwisted `12 cm` + `100 nF` + `SPI1 MED` (`Cm_se = 0.98 pF`) | `725.4 µV` / `8.33 mV` | `1.03 / 0.52 / 0.26` | `0.67 / 0.41 / 0.20 g` | `0.031 / 0.016 / 0.008 g` |
| Loose `28 cm` Untwisted Loop + `100 nF` + `SPI1 MED` | `844.1 µV` / `12.63 mV` | `1.16 / 0.58 / 0.29` | `0.72 / 0.48 / 0.22 g` | `0.035 / 0.018 / 0.009 g` |
| **Twisted `1 t/cm` + `100 nF`, `SPI1 VERY_HIGH (2 ns)`** | **`980.3 µV` / `14.65 mV`** | `1.32 / 0.66 / 0.33` | `0.79 / 0.52 / 0.25 g` | `0.040 / 0.020 / 0.010 g` |
| **Untwisted `12 cm` + No-Cap PCB, NO `100 nF` Cap (`B_P6` incl.)** | **`69,589 µV` / `541.0 mV`** *(FAIL!)* | **`86.5 / 43.3 / 21.6`** | **`25.86 / 10.90 / 6.25 g`** | **`2.518 / 1.146 / 0.608 g`** |
| Quiet-Board / USB-Idle Read (Twisted `1 t/cm` + `100 nF`, Cable-Only) | **`153.4 µV` / `6.79 mV`** | **`0.54 / 0.27 / 0.14`** | `0.43 / 0.21 / 0.14 g` | `0.016 / 0.008 / 0.005 g` |

*(With a mild `26 g` TPU fingertip dome preload — 100% inside Interlink's digitized `GRAPH_RF` curve — `+1 g` delivers `+151.5 mV = +188 LSB` [`51.4 dB`, `370 σ` @ `4×`] and `+2 g` delivers `+324.5 mV = +403 LSB` [`58.0 dB`, `792 σ` @ `4×`]!)*

### 4.2 Hand-Swappable 0603 Pull-Down Trade Study (`R7–R10`: `10 kΩ / 22 kΩ / 47 kΩ / 100 kΩ`)

| `R7–R10` | `V(2 g / 26 g / 50 g / 200 g)` | `26–500 g` Span (`% FS`) | `RC` Settling `t_90%` (`f_c`) | `ADC1` Charge-Pump @ `1 kHz` | `220 Ω` Short-Limiter Error | `SNR (2 g, 4×)` | Verdict |
|---:|---|---:|---:|---:|---:|---:|---|
| `10 kΩ` | `11.0 / 173.5 / 688.6 / 1744 mV` | `64.1%` | `2.0 ms` (`180.9 Hz`) | `0.20 LSB` | `2.15%` (`> 2%`) | `25.5 dB` | Wastes light-touch gain; `> 2%` limiter shift |
| **`22 kΩ` (Rev-B2 Default)** | **`24.0 / 359.0 / 1212 / 2348 mV`** | **`72.4%` (Best)** | **`4.5 ms` (`82.2 Hz`)** | **`0.44 LSB`** | **`0.99%` (`< 1%`)** | **`32.3 dB`** | **OPTIMAL DEFAULT** — best berry grasp span, fast slip tracking, `< 1%` limiter error |
| `47 kΩ` | `50.9 / 682.6 / 1826 / 2773 mV` | `70.7%` | `9.5 ms` (`38.5 Hz`) | `0.93 LSB` | `0.47%` | `38.7 dB` | Optional hand-swap (`+6.4 dB` @ `2 g`), `2×` slower slip & `2×` CP drift |
| `100 kΩ` | `106.4 / 1178 / 2393 / 3030 mV` | `60.1%` (compresses) | `20.3 ms` (`18.1 Hz`) | `1.99 LSB` | `0.22%` | `45.1 dB` | Too slow (`20.3 ms`) for slip control; saturates above `200 g` |

### 4.3 Tier-3 `ZTS6216` Weak-Signal Mic (`1–10 mV` AC) Under Exact 20-Port `5 pF` `openEMS` Coupling + Honest Aliasing (`TMAX = 1 ns`)

Driven in `ngspice-47` ([`revb2_mic_openems_emi.cir`](revb2_mic_openems_emi.cir), exact `TMAX = 1 ns`, exact `256 kSPS` sampling + 129-tap `12 kHz` Blackman FIR, exact SPICE-measured `2 kHz` gains `-27.41×` / `-13.29×`) by true 20-port `5 pF`-loaded `openEMS` `MIC_RAW` (`300 Ω`) + `MIC_IN` (`10 kΩ || 4 pF`) transients under **broadband PRBS-7 NRZI `12 Mbps` USB** AND BOTH **real STM32G431 `SPI1 = 10.625 MHz`** AND **worst-case in-band aliasing `SPI1 = 10.244 MHz`** (`40 × 256 kHz + 4.0 kHz`, aliasing straight into the `12 kHz` passband!):

| `OPAMP3` Mode & `SPI1` Clock / Slew | Raw Wideband `OPAMP3` EMI | Post-`256 kSPS` FIR EMI (Input-Ref.) | Total Input Noise (incl. `7.1 µV` Mic + `3.8 µV` OPAMP + `ADC2`) | `1 mV_rms` (`~72 dB SPL`) SNR | `10 mV_rms` (`~92 dB SPL`) SNR |
|---|---:|---:|---:|---:|---:|
| **`-31×`, Real `10.625 MHz` `SPI1 MED (8 ns)` + PRBS-7 USB** | `0.0231 mV_rms` | **`0.20 µV_rms`** | `9.61 µV_rms` | **`40.3 dB`** | **`60.3 dB`** |
| **`-15×`, Real `10.625 MHz` `SPI1 MED (8 ns)` + PRBS-7 USB** | `0.0216 mV_rms` | **`0.39 µV_rms`** | `13.51 µV_rms` | **`37.4 dB`** | **`57.4 dB`** |
| **`-31×`, Worst-Case In-Band Alias `10.244 MHz` (`SPI1 MED`)** | `0.0230 mV_rms` | **`0.33 µV_rms`** | `9.62 µV_rms` | **`40.3 dB`** | **`60.3 dB`** |
| **`-15×`, Worst-Case In-Band Alias `10.244 MHz` (`SPI1 MED`)** | `0.0215 mV_rms` | **`0.66 µV_rms`** | `13.52 µV_rms` | **`37.4 dB`** | **`57.4 dB`** |
| `-31×`, Worst-Case In-Band Alias `10.244 MHz` (`SPI1 VH 2 ns`) | `0.0350 mV_rms` | `0.82 µV_rms` (`2.5×` worse) | `9.64 µV_rms` | `40.3 dB` | `60.3 dB` |

![Rev-B2 Weak-Signal FSR400B Reception, R7-R10 Trade Study, and ZTS6216 Mic Verification](openems_fsr_weak_signal_snr.png)

---

## 5. Reproducing the `openEMS` Suite Offline

Requires official `openEMS` + `CSXCAD` (built with Python bindings), `numpy`, `scipy`, `matplotlib`, `h5py`, `scikit-rf`, `shapely`, and `ngspice` (tested on `openEMS v0.37.0`, `CSXCAD v0.7.0`, `ngspice-47`):

```bash
cd hardware/fsr_usb_stm32g431/sim/openems

# 1. Model 0 — Textbook 50 Ohm, 90 Ohm diff & Rev-B2 USB microstrip/CPWG validation
python3 validate_openems.py

# 2. Model 1 — Real KiCad Rev-B2 20-port (2-end) full-board 3D openEMS S-parameters, slotted-GND ablation & HDF5 fields
python3 sim_revb_pcb_openems.py

# 3. Model 2 — 3D openEMS 12 cm FSR400B vs SCS0009 servo untwisted & helical twisted-pair harness (P1+P3 excited)
python3 sim_harness_openems.py

# 4. Model 3 — End-to-end 20-port Y-matrix FSR400B weak-signal (0 g - 10 N), R7-R10 trade, ADC1 S&H & ZTS6216 mic co-sim
python3 sim_fsr_weak_signal.py

# 5. Regenerate all 3 engineering plots
python3 make_openems_plots.py
```

### Artifact Index
- **Python Simulation & Plot Scripts:** [`validate_openems.py`](validate_openems.py), [`sim_revb_pcb_openems.py`](sim_revb_pcb_openems.py), [`sim_harness_openems.py`](sim_harness_openems.py), [`sim_fsr_weak_signal.py`](sim_fsr_weak_signal.py), [`make_openems_plots.py`](make_openems_plots.py)
- **Passive Touchstone S-Parameter Files:** [`model0_50ohm_msl.s2p`](model0_50ohm_msl.s2p), [`model0_90ohm_diff.s4p`](model0_90ohm_diff.s4p), [`model0_revb_usb_pair.s4p`](model0_revb_usb_pair.s4p), [`model0_revb_usb_cpwg.s4p`](model0_revb_usb_cpwg.s4p), [`revb2_pcb_20port.s20p`](revb2_pcb_20port.s20p), [`model2_harness_untwisted.s4p`](model2_harness_untwisted.s4p), [`model2_harness_twisted_17tpm.s4p`](model2_harness_twisted_17tpm.s4p), [`model2_harness_twisted_100tpm.s4p`](model2_harness_twisted_100tpm.s4p)
- **Standalone Runnable `ngspice-47` Netlists:** [`revb2_fsr_weak_signal.cir`](revb2_fsr_weak_signal.cir), [`revb2_mic_openems_emi.cir`](revb2_mic_openems_emi.cir)
- **Quantitative Results & HDF5 Field Maps:** [`openems_validation_results.json`](openems_validation_results.json), [`openems_pcb_results.json`](openems_pcb_results.json), [`openems_pcb_fields.npz`](openems_pcb_fields.npz), [`openems_harness_results.json`](openems_harness_results.json), [`openems_fsr_weak_signal_results.json`](openems_fsr_weak_signal_results.json)
- **Engineering Plots:** [`openems_validation_and_sparam.png`](openems_validation_and_sparam.png), [`openems_pcb_fields_and_cable.png`](openems_pcb_fields_and_cable.png), [`openems_fsr_weak_signal_snr.png`](openems_fsr_weak_signal_snr.png)
