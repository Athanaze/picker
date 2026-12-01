# Hardware Architecture & Engineering Decisions

This decision record summarizes the final, unified hardware architecture of the **picker** raspberry-harvesting robot — what was chosen for each subsystem, why earlier iterations were retired, and the multiphysics simulations that validated every critical design choice.

---

## 1. System-Wide Decisions at a Glance

| Subsystem | Final Choice | Key Engineering Rationale | Primary Folder |
|---|---|---|---|
| **Hand Sensor Board (Rev-B2)** | **`STM32G431CBT6`** (`LQFP-48`, 170 MHz M4F) + **`LSM6DSVETR`** (`7.68 kHz` IMU) + **`ZTS6216`** (top-port mic + **`R23 1 kΩ / C21 10 nF`** AA filter + internal `OPAMP3 → ADC2`) + `4×` **`FSR400B`** w/ **`220 Ω`** short limiters (`28 × 34 mm`, 100% JLCPCB Economic PCBA `PT=0`) | Consolidates all **4 tiers** (tactile grasp, `< 1 ms` IMU crash stop, `32 kHz` acoustic PdM, per-finger short protection) on one programmer-free ROM USB-DFU board for **`~51.4–53.3 CHF`** landed (2 pcs, safely under `CHF 61.73` Swiss VAT cliff). Supersedes earlier FSR-only `RP2040` and `CH32X035` designs. | [`../fsr_usb_stm32g431/`](../fsr_usb_stm32g431/README.md) |
| **Fingertip Tactile Sensors** | `4×` **`FSR400B` Short Tail** (`22 kΩ` pull-down, `100 nF` filter, `220 Ω` series limiter, **`1 turn/cm`** twisted `28 AWG` `JST GH 1.25 mm` latching cables) | `0.3 mm` thin, `0.2–20 N` range, non-polarized, ~2 CHF replaceable; `22 kΩ` spreads raspberry grasp forces (`20–500 g`) over the 12-bit ratiometric ADC span; `1 turn/cm` twist cuts servo EMI **`-40 to -42 dB`**. | [`fsr_wiring.md`](fsr_wiring.md) · [`../SHOPPING_LIST.md`](../SHOPPING_LIST.md) |
| **Amazing Hand Dorsal Saddle** | Support-free PETG dorsal saddle (`original` `17.2 mm` / `enhanced` `22.2 mm` wrist) + `25°` & K1-trimmed `45°` `32 × 32 mm` hand-eye camera brackets | Uses the hand's own 4 top-shell screws (zero glue/drilling), seats the `28 × 34 mm` Rev-B2 PCB flat with `-1.0 mm` USB-C leg reliefs, leaves `MK1` `60°` acoustic cone & `SW1` DFU wide open, and `USB_ANCHOR` zip-tie cuts `15 N` peel strain **`8.3×`**. | [`../mechanical/hand_saddle/`](../mechanical/hand_saddle/README.md) |
| **Elevated Rover Cage** | `Ø 14 × 12 mm` 3K carbon-fiber 4-pillar triangulated truss + support-free PETG split pinch clamps (`~373 mm` SO-101 base height) | Matches simulator `LeRover-4WD` (`385 mm`) arm height using the same `6× 500 mm` CF tube stock & `M3 × 16` hardware as the camera mast; universal 4-way (`0/±90/180°`) SO-101 deck + dual-point `229 mm` rear mast collar + dual `ESP32-CAM` tabs. | [`../mechanical/rover_cage/`](../mechanical/rover_cage/README.md) |
| **Overhead Camera Mast** | Modular `Ø 14 × 12 × 500 mm` 3K carbon-fiber tubes + support-free PETG split-pinch couplers, base, `48.4°` rigid & `0°–60°` tilt heads | Full-circumference vertical-hoop pinch clamps (never point-load thin carbon walls with set screws); matches simulator overhead pole-camera view & pitch. | [`../mechanical/camera_mast/`](../mechanical/camera_mast/README.md) |
| **Vision Calibration & Corridor End-Stops** | Print-once **5-page pure-vector A4 AprilTag PDF** (`27` tags: `tag36h11` + `tag25h9`, robot/bin/hand + FRONT `20–24` & REAR `30–34` corridor `136 mm` & `2×2 56 mm` boards) + **Absima "Hot Shot" 1:10 + dual `ESP32-CAM` (`OV2640`)** | Enables sub-mm 6-DOF docking PnP across `0.25–3.0 m` with zero ID overlap; `150–200 ms` hardware-watchdog ESC PWM + `55T/80T` crawler motor swap + clamped physical end-chocks prevent workbench runaways. | [`../apriltags/`](../apriltags/README.md) · [`../corridor_buggy/`](../corridor_buggy/README.md) |

---

## 2. Fingertip Touch: `FSR400B` + `22 kΩ` / `100 nF` + `220 Ω` Limiters

A camera shows where a raspberry hangs, not how hard the fingers squeeze it. Ripe berries crush easily yet require a firm pull to slip cleanly off their conical receptacle.

- **Why `FSR400B`:** At `0.30 mm` thick (`Ø 5.6 mm` active area, `0.2–20 N`), it mounts flat on a rigid `Ø 8 mm` disc glued to each TPU fingertip shell with zero finger redesign, no chips/buses at the fingertip, and ~2 CHF replacement cost. Each finger is calibrated as mounted (`fsr-hand calibrate`) and re-zeroed when open.
- **Why `22 kΩ` pull-down (ratiometric):** With `VREF+` tied to `+3V3`, supply ripple cancels out completely (`f = 65520 · 22 kΩ / (22 kΩ + R_FSR)`), spreading the `20–500 g` raspberry grip range cleanly across the 12-bit ADC span:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/fsr_force_curve-dark.svg">
  <img src="media/fsr_force_curve.svg" alt="Interlink FSR 400 resistance vs force (left) and resulting ratiometric board output with a 22 kOhm pull-down (right): ~37-45% full scale at 50 g, ~56-59% at 100 g, ~75-84% at 500 g.">
</picture>

- **Why `220 Ω` series short limiters (`R11–R14`):** Earlier FSR-only boards routed `+3V3` straight out to moving finger cables, meaning a pinched wire shorted the entire 3.3 V rail and dropped USB. Adding `220 Ω` 0603 Basic resistors (`$0` Extended fee) caps dead shorts to **`15.0 mA` / `49.3 mW`** (`< 100 mW` rating, zero USB brownout, `0.0079 LSB` crosstalk to healthy fingers) while shifting full-scale readings by only **`0.99%` (`< 1%`)**.
- **Why `100 nF` + `1 turn/cm` twisted pairs + `JST GH 1.25 mm`:** Side-entry latching JST GH plugs make finger swaps tool-free; `100 nF` (`C5–C8`) supplies charge for `ADC1`'s `5 pF` sample-and-hold (`0.23 LSB` settling for `SMP ≥ 6.5` cyc) and works with `1 turn/cm` twisted pairs (`-40.3 to -42.2 dB` mutual-inductance reduction against adjacent `SCS0009` servos) to hold total noise to `0.40 LSB` cable-only (`0.72 LSB` worst-case PCB, `0.00%` false alarms).

---

## 3. Why `STM32G431CBT6` Rev-B2 Superseded FSR-Only Boards

Early explorations built FSR-only `RP2040` and `CH32X035F7P6` boards (`24 × 32 mm`), which verified the `22 kΩ` divider, `JST GH` connectors, and USB CDC workflow — but lacked three critical capabilities needed on a real harvesting robot:

1. **Sub-millisecond hardware crash detection (Tier 2):** `50 Hz` servo bus telemetry (`STS3215`) lags impacts by `12–32 ms` (`~22 ms` mean), and a direct palm/dorsal collision with a trellis post registers **`0.0 N` on all four fingertip FSRs**. Adding **`LSM6DSVETR`** (`7.68 kHz` ODR, dedicated `SPI1`, `INT1` on `PF0/EXTI0`) latches impacts in **`0.45–0.94 ms`** (**`24–49×` faster**) with **`0` false triggers** on benign berry picking (`0.63 g` vs `4.0 g` threshold).
2. **Continuous acoustic predictive maintenance (Tier 3):** Adding top-port **`ZTS6216`** (zero PCB acoustic hole) into `STM32G431`'s internal **`OPAMP3` Inverting PGA → independent `ADC2_IN18` circular DMA** records continuous `32 kHz` audio (`+11.3 dB` acoustic RMS / `1.79×` kurtosis jump on chipped `SCS0009` gears, plus `4.2 kHz` organic berry-stem snap clicks) with **zero contention** against `ADC1` FSR scans.
3. **Crystal-less ROM USB-DFU + 100% Economic PCBA (`PT=0`) under the Swiss VAT cliff:** `STM32G431CBT6` (`LQFP-48`, `HSI48 + CRS`) needs no crystal, no external flash, no X-ray (`xrayFlag=False`), and no programmer (ST AN2606 Pattern 15 DFU via `SW1`), landing 2 fully assembled boards at **`~51.4–53.3 CHF`** (safely under `CHF 61.73`).

---

## 4. Critical Multiphysics Findings Applied Before Production

Running first-principles 3D electromagnetic + SPICE/DSP ([`../fsr_usb_stm32g431/sim/em_spice/`](../fsr_usb_stm32g431/sim/em_spice/README.md)) and Q9-SRI Mindlin FEA + 32 kHz crash dynamics ([`../fsr_usb_stm32g431/sim/mech_crash/`](../fsr_usb_stm32g431/sim/mech_crash/README.md)) caught and closed three real engineering issues **before** ordering boards:

1. **Rev-B2 Mic Anti-Aliasing Filter (`R23 1.0 kΩ` + `C21 10 nF`, `$0` Extended fee):** `OPAMP3`'s `126–502 kHz` closed-loop bandwidth folded `21 kHz` servo PWM + wideband noise into naive `32 kSPS` audio (`-27.3 dB` SINAD fail). Adding Basic 0402 `R23/C21` (`f_LP = 14.1 kHz`) + `256 kSPS` 129-tap `8×` FIR decimation lifted `55 dB SPL` gear-whine SINAD to **`+23.0 dB`** and `94 dB SPL` Eff. SNR to **`62.1 dB`**.
2. **`SPI1` Slew-Rate Limiting & Unbroken `B.Cu` Ground:** Setting `PA4–PA7` to `GPIO_SPEED_FREQ_MEDIUM` cuts `SPI1 → MIC_IN/MIC_BIAS/F2_IN` crosstalk by `12–15 dB`; keeping `B.Cu` 100% unbroken under USB D+/D− cuts `USB → F4_IN` crosstalk by `7.3 dB` and achieves **`+11.4 dB` FCC Part 15 Class B margin** with a braided shielded USB-C cable (vs `-8.5 dB` fail unshielded).
3. **Saddle `USB_ANCHOR` Strain Relief & Loose-Screw PdM Band:** Unanchored `15 N` USB-C cable peel reached `742 µε` (exceeding `500 µε` IPC continuous limit); zip-tying at `USB_ANCHOR` drops strain **`8.3×` to `89 µε`**. Meanwhile, the PETG saddle's `617 Hz` coupled bounce resonance doubles as a free loose-screw detector (`H1` loose → `557 Hz`, `H3` loose → `427 Hz`), while `200 g` dynamic crash stress stays **`21.9×`** below FR-4 flexural failure (`U3 = 133 µε`, `7.5×` IPC shock margin).
