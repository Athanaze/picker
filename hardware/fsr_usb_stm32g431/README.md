# `fsr_usb_stm32g431` (Rev-B) — 4-Tier Hand-Mounted Crash Detection & Predictive Maintenance PCB

Hand-mounted 2-layer USB-C sensor PCB (`28.0 × 34.0 × 1.6 mm`, **100% JLCPCB Economic PCBA `PT=0`**, **58 placed top-side SMD parts, 0 DNP, zero hand soldering**, **no external programmer required**) built around the **`STM32G431CBT6`** (`LQFP-48`, 170 MHz Cortex-M4F, crystal-less USB 2.0 FS + ROM USB-DFU).

Implements **all 4 tiers** of robotic crash detection and predictive maintenance — plus a **JLCPCB-populated `J6` Qwiic / STEMMA-QT I2C expansion port** (`SH1.0mm-4P-WT`, `C53055320`) — on one affordable dorsal-saddle board (**`54.19 / 56.10 CHF`** landed for 2 assembled boards with `LSM6DSVETR`, or **`51.50 / 53.32 CHF`** landed with drop-in `LSM6DSVQTR` — safely below the `CHF 61.73` Swiss VAT cliff).

> **Turnkey Day-1 Stack:** [JLCPCB Order & Bring-Up Checklist](BRINGUP_AND_ORDER_CHECKLIST.md) · [Automated Bring-Up & Scale Cal CLI (`bringup_check.py`)](bringup_check.py) · [Bare-Metal `STM32G431` Firmware (`22.6 KB` Flash, `196/196` tests)](firmware/README.md) · [Pinout/Polarity & MEMS Keepout Audit (`497/497` PASS)](hardware/scripts/verify_pinouts_and_polarity.py) · [TPU Amazing Hand Fingertip FSR Puck & Sleeve](../mechanical/fsr_fingertip_puck/README.md)

<p align="center">
  <img src="media/top_annotated.png" width="98%" alt="High-level annotated top-view component guide of fsr_usb_stm32g431 Rev-B2 showing all 58 populated top-side SMD parts including J6 Qwiic">
</p>
<p align="center">
  <img src="media/3d.png" width="54%" alt="3D assembled render of fsr_usb_stm32g431 Rev-B with populated J6 Qwiic connector">
  <img src="media/top.png" width="38%" alt="Top render of fsr_usb_stm32g431 Rev-B with populated J6 Qwiic connector">
</p>
<p align="center">
  <img src="media/copper_top_bottom.png" width="94%" alt="Matching-scale F.Cu and B.Cu filled copper showing 100% unbroken B.Cu ground under USB D+/D-">
</p>
<p align="center">
  <img src="media/board_map.png" width="46%" alt="Component reference designator board map">
  <img src="media/bottom.png" width="44%" alt="Bottom render with SWD/UART test pads and silkscreen">
</p>

---

## 1. 4-Tier Predictive Maintenance & Crash Detection Architecture

| Tier | Subsystem | Hardware on Rev-B | Primary Capability |
|---|---|---|---|
| **Tier 1** | **4× Fingertip FSR400B + Bus Telemetry Fusion** | `J1–J4` (`HC-GH1.25-2PWT`), `R7–R10` `22 kΩ ±1%` + `C5–C8` `100 nF` (0603, hand-swappable) → `ADC1_IN1..IN4`, unified CRS-locked 32-bit `TIM2` (1 MHz / 1 µs) | Real-time contact force, fingertip slip/drop detection, and µs-aligned host fusion with STS3215 / SCS0009 servo bus telemetry |
| **Tier 2** | **6-Axis High-Bandwidth IMU** | ST **`LSM6DSVETR`** (`C41785564`, LGA-14L `2.5×3.0 mm`, ±16g / ±4000 dps, up to 7.68 kHz ODR; drop-in budget alt **`LSM6DSVQTR`** `C17496470`) on dedicated `SPI1` (10 MHz, `GPIO_SPEED_FREQ_MEDIUM`) + `PF0/PF1` (`EXTI0/1`) | **`< 1 ms` hardware crash/impact interrupt stop latch** (`INT1` `4.0 g`, `DUR = 2`), structural vibration FFT (`460–750 Hz` loose-M2-screw band + bearing/gearbox wear), and quasi-static arm-sag gravity tilt |
| **Tier 3** | **Top-Port Acoustic Monitoring** | ZillTek **`ZTS6216`** (`C481302`, 65 dBA SNR, top acoustic port, **zero PCB acoustic hole**) → **`R23 1.0 kΩ` + `C21 10 nF`** RC anti-aliasing LPF (`f_LP ≈ 14.1 kHz`) → AC-coupled `C19 1 µF` → internal **`OPAMP3` Inverting PGA** (`-15×/-31×/-63×`) → independent **`ADC2_IN18`** circular DMA (`256 kSPS` → 129-tap `8×` FIR → `32 kHz`) | Continuous anti-aliased acoustic signature capture (`62.1 dB` Eff. SNR, `+23.0 dB` `55 dB SPL` whine SINAD) for gear-tooth chipping, dry-bearing whine, and cable scrape with **zero ADC1 contention** |
| **Tier 4** | **Electrical Protection & Self-Diagnostics** | `R11–R14` `220 Ω` 0603 per-finger `+3V3` short-circuit limiters + `R15/R16/C14` `VBUS/2` divider (`PB11`, `FT_a` 5V-tolerant `ADC1_IN14`) + MCU internal `VREFINT` (`ADC1_IN18`) & die temp `V_TS` (`ADC1_IN16`) + `D2` Green `STAT` / `D3` Red `FAULT` | Caps pinched finger-cable shorts at `15.0 mA` (zero USB brownout or inter-finger crosstalk), detects `FAULT_FSR_SHORT` & `FAULT_FSR_OPEN`, monitors USB sag & thermal drift |
| **Expansion** | **Qwiic / STEMMA-QT I2C1** | `J6` (`SH1.0mm-4P-WT`, `C53055320`, **populated by JLCPCB**, `PT=0` Economic) on `PA15` (`I2C1_SCL`) + `PB7` (`I2C1_SDA`) with Basic `4.7 kΩ` pull-ups `R21/R22` populated | Plug-and-play I2C expansion (e.g. ToF rangefinder or gripper sensor) with **zero hand soldering** |

---

## 2. Schematic & Verified Pinout (`firmware/board_pins.h`)

Full PDF reference: [`hardware/production/fsr_usb_stm32g431_schematic.pdf`](hardware/production/fsr_usb_stm32g431_schematic.pdf) — verified **0 ERC errors, 0 warnings** (`kicad-cli sch erc --severity-all`) and **206/206 netlist pins** checked 1:1 against [`hardware/scripts/generator/design.py`](hardware/scripts/generator/design.py) and [`firmware/board_pins.h`](firmware/board_pins.h).

<p align="center">
  <img src="media/schematic.png" width="98%" alt="Full A3 schematic of fsr_usb_stm32g431 Rev-B">
</p>

| LQFP-48 Pin | STM32G431 Pin | Net | Peripheral / AF / Notes |
|---:|---|---|---|
| 5 | `PF0-OSC_IN` | `IMU_INT1` | `EXTI0` (`SYSCFG_EXTICR1 = 0b0101`), dedicated `EXTI0_IRQn` (`< 1 ms` crash latch, `4.0 g`, `DUR = 2`) |
| 6 | `PF1-OSC_OUT` | `IMU_INT2` | `EXTI1` (`SYSCFG_EXTICR1 = 0b0101`), dedicated `EXTI1_IRQn` (FIFO watermark) |
| 7 | `PG10-NRST` | `NRST` | `C4` `100 nF` to `GND` (permanent internal ~40 kΩ pull-up, DS12589 Fig. 27), `TP3` |
| 8 | `PA0` | `F3_IN` | `ADC1_IN1` — Finger 3 (Middle, `J3`) FSR divider (`22 kΩ / 100 nF`) |
| 9 | `PA1` | `F4_IN` | `ADC1_IN2` — Finger 4 (Ring, `J4`) FSR divider (`22 kΩ / 100 nF`) |
| 10 | `PA2` | `F1_IN` | `ADC1_IN3` — Finger 1 (Thumb, `J1`) FSR divider (`22 kΩ / 100 nF`) |
| 11 | `PA3` | `F2_IN` | `ADC1_IN4` — Finger 2 (Index, `J2`) FSR divider (`22 kΩ / 100 nF`) |
| 12 | `PA4` | `IMU_CS` | GPIO Output PP (`U3.12 CS`, `R17` `10 kΩ` pull-up) |
| 13 | `PA5` | `SPI1_SCK` | `AF5 = SPI1_SCK` (`U3.13 SCL/SPC`, up to 10 MHz) |
| 14 | `PA6` | `SPI1_MISO` | `AF5 = SPI1_MISO` (`U3.1 SDO/SA0`) |
| 15 | `PA7` | `SPI1_MOSI` | `AF5 = SPI1_MOSI` (`U3.14 SDA/SDI`) |
| 16 | `PB0` | `MIC_BIAS` | `OPAMP3_VINP0` (`1.65 V` mid-rail bias via `R19/R20 100 kΩ` + `C20 1 µF`) |
| 18 | `PB2` | `MIC_IN` | `OPAMP3_VINM0` (`MK1.1 MIC_RAW` → `R23 1.0 kΩ` + `C21 10 nF` RC AA LPF → `C19 1 µF` AC-coupling; `OPAMP3_VOUT` internal → `ADC2_IN18`) |
| 20, 21 | `VREF+`, `VDDA` | `+3V3` | Tied together with `C12 100 nF` + `C13 1 µF` right beside pins 19–21 (100% ratiometric FSRs) |
| 25 | `PB11` | `VBUS_DIV` | `ADC12_IN14` (`FT_a` 5V-tolerant; `R15/R16 10 kΩ` + `C14 100 nF` = `VBUS / 2`) |
| 26 | `PB12` | `LED_FAULT` | Active-HIGH Red Fault/Crash LED (`D3 KT-0603R` Basic, `R6 1 kΩ` ≈ `1.3 mA`) |
| 27 | `PB13` | `LED_STAT` | Active-HIGH Green Status LED (`D2 KT-0805G` Basic, `R5 220 Ω` ≈ `2.0 mA`) |
| 33 | `PA11` | `USB_DM` | USB 2.0 FS `D−` (crystal-less `HSI48 + CRS`, `SRV05-4` ESD `D1.1`) |
| 34 | `PA12` | `USB_DP` | USB 2.0 FS `D+` (internal `1.5 kΩ` pull-up, `SRV05-4` ESD `D1.6`) |
| 37, 38 | `PA13`, `PA14` | `SWDIO`, `SWCLK` | Bottom test pads `TP1`, `TP2` (optional SWD debugging) |
| 39 | `PA15` | `I2C1_SCL` | `AF4 = I2C1_SCL` → `J6.4` Qwiic + `R21 4.7 kΩ` pull-up *(Note: `PB6` does NOT support `I2C1_SCL` on STM32G431!)* |
| 43 | `PB6` | `UART1_TX` | `AF7 = USART1_TX` → bottom test pad `TP4` |
| 44 | `PB7` | `I2C1_SDA` | `AF4 = I2C1_SDA` → `J6.3` Qwiic + `R22 4.7 kΩ` pull-up |
| 45 | `PB8-BOOT0` | `BOOT0` | `SW1` → `R4 1 kΩ` → `BOOT0` → `R3 10 kΩ` → `GND` (ROM USB-DFU) |
| 1, 24, 36, 48 | `VBAT`, `VDD×3` | `+3V3` | Dedicated `100 nF` (`C9–C11`) `< 2.1 mm` from each pin + `10 µF` bulk (`C3`) |
| 19, 23, 35, 47 | `VSSA`, `VSS×3` | `GND` | Direct local ties to decoupling cap GND pads + vias into unbroken `B.Cu` plane |
| 31, 32 | `PA9`, `PA10` | `NC` | Intentionally left unconnected so `UCPD1` dead-battery `5.1 kΩ` pull-downs on `PB4/PB6` (DS12589 Footnote 6) never engage |

### Conflict-Free DMA Map (`RM0440` Rev 9 Table 93)
- `DMA1_CH1` (`DMAMUX1 = 5`): `ADC1` (4× FSR + `VBUS_DIV` + `V_TS` + `VREFINT`)
- `DMA1_CH2 / CH3` (`DMAMUX1 = 10 / 11`): `SPI1_RX / SPI1_TX` (`LSM6DSV` burst FIFO reads)
- `DMA1_CH4` (`DMAMUX1 = 36`): `ADC2` (`OPAMP3` → `ADC2_IN18` circular audio DMA)
- `DMA1_CH5 / CH6` (`DMAMUX1 = 16 / 17`): `I2C1_RX / TX` (optional Qwiic)
- `DMA2_CH1` (`DMAMUX1 = 25`): `USART1_TX` (optional debug trace)

---

## 3. Crystal-Less ROM USB-DFU Flashing (Zero Programmer Needed)

Verified directly against ST **`AN2606` Rev 71** (§52.1 Pattern 15 & Table 116) and ST **`RM0440` Rev 9** (Table 5 & §5.7.8):
- **Boot Pattern 15 (no flash `EMPTY` check on `STM32G431`):**
  - Factory Option Bytes (`FLASH_OPTR` @ `0x1FFF 7800` = `0xFFEF F8AA`): `nSWBOOT0 = 1` (`BOOT0` sampled from pin 45 `PB8-BOOT0`), `nBOOT1 = 1`, `BOOT_LOCK = 0`, `NRST_MODE = 11` (bidirectional `NRST` with permanent internal `~40 kΩ` pull-up).
  - Unlike STM32G0/C0/L4, **`STM32G431` has NO automatic blank-flash `EMPTY` bit**; plugging in a brand-new blank board *without* holding `SW1` executes erased Main Flash (`0xFFFFFFFF`) and will **not** enumerate USB-DFU.
- **Procedure for BOTH first blank-board bring-up AND subsequent reflashes:**
  1. Hold **`SW1` (`BOOT`)** while plugging in USB-C. `SW1` drives `+3V3` through `R4 (1 kΩ)` into `R3 (10 kΩ)` pull-down → `V(PB8-BOOT0) = 3.3 × 10 / 11 = 3.00 V > V_IH (2.31 V)`, satisfying Pattern 15 and booting ST's crystal-less ROM USB-DFU (`0483:df11`, `HSI48 + CRS` on `PA11/PA12`, no `PA9` VBUS sense needed). Meanwhile `R17 (10 kΩ)` on `PA4` holds `LSM6DSV` `CS ≥ 2.48 V > 2.31 V` even against the ROM bootloader's internal `~40 kΩ` pull-down on `PA4` (`AN2606` Table 116), preventing `SPI1` contention.
  2. Release `SW1` once `0483:df11` appears in `lsusb`.
  3. Flash directly from Linux:
     ```bash
     dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D build/picker_revb.bin
     ```
- **Caution for firmware authors:** Keep `nSWBOOT0 = 1` and `BOOT_LOCK = 0` in `FLASH_OPTR` so `SW1` hardware DFU recovery always remains active even if application firmware crashes.

---

## 4. Key Circuit Design Verification

### 4.1 Per-Finger `220 Ω` Short-Circuit Protection (`R11–R14`)
- A pinched/shorted finger cable (`Fn_V33` shorted to `GND` or `Fn_IN`) is instantly limited to:
  $$I_{\text{short}} = \frac{3.3\,\text{V}}{220\,\Omega} = 15.0\,\text{mA}, \quad P_{\text{R}} = I^2 R = 49.5\,\text{mW} < 100\,\text{mW}\text{ (0603 rating)}$$
- Even with **all 4 finger cables dead-shorted simultaneously**: `4 × 15 mA + 35 mA (MCU + IMU + mic) = 95 mA` (`< 200 mA` `XC6206` limit; `P_LDO = (5.0 - 3.3) × 0.095 = 162 mW < 250 mW` SOT-23 limit) — zero USB brownout and zero crosstalk to unshorted fingers.
- **Worst-case FSR divider error** (at full load `R_FSR → 0 Ω`): `220 / (22000 + 220) = 0.99%` (`< 1%`), giving a predictable hard-short signature (`> 4000 / 4095` raw 12-bit = `FAULT_FSR_SHORT`).

### 4.2 Analog MEMS Mic + RC Anti-Aliasing Filter + `OPAMP3` Inverting PGA → Independent `ADC2`
- **`ZTS6216`** (`C481302`, 65 dBA SNR, `-38 dBV`, `120 µA`, `2.75 × 1.85 mm` top-port SMD) requires **zero PCB acoustic through-hole** and runs off an RC-filtered `MIC_VDD` rail (`R18 220 Ω` + `C18 1 µF` + `C17 100 nF`, `f_c = 720 Hz`, `26 mV` drop; total input-referred PSRR `55.9 / 78.8 / 84.7 dB` at `1 / 10 / 100 kHz`).
- **Pre-PGA RC Anti-Aliasing Filter (`R23 1.0 kΩ` `C11702` + `C21 10 nF` `C15195`, 0402 Basic, 0 Extended fees):** Inserted between `MK1.1` (`MIC_RAW`) and `C19` (`MIC_LPF`, with dedicated `< 0.85 mm` local `GND` return via) to suppress `21 kHz` servo PWM harmonics and `8 MHz` brushed-motor commutator arc spikes **before** `OPAMP3` (`R_out(ZTS6216) + 1.0 kΩ` with `10 nF` → `f_LP ≈ 13.3–15.9 kHz`, `14.1 kHz` nominal with `Z_out = 300 Ω`; `< 1 dB` loss across `20 Hz–8 kHz` audio/PdM band, `-30 dB` at `500 kHz`).
- Why **Inverting PGA on `OPAMP3`** (`RM0440` Fig. 85 & Fig. 177 right):
  1. On STM32G431, `OPAMP1` routes internally only to `ADC1_IN13` (blocking FSR scans), whereas **`OPAMP3` (`OPAINTOEN = 1`) routes directly to `ADC2_IN18`** — giving 100% independent audio DMA on `ADC2` while freeing `PB1` and `PB10`.
  2. Standard non-inverting internal PGA references `R1` to `GND`, so a `1.65 V` bias at `×16` gain would rail immediately to `3.3 V`. In **Inverting PGA** (`VM_SEL = 10`, `VP_SEL = 00` → `PB0 = 1.65 V`, `C19 = 1 µF` into `PB2 = OPAMP3_VINM0` with internal `R1 = 10 kΩ`), DC gain is **exactly 0** (output stays centered at `1.65 V` across `-15×`, `-31×`, and `-63×`), and the high-pass corner is $f_{HP} \approx 14.2\text{–}16.8\,\text{Hz}$. Use **`-15×`** (`109.5 dB SPL` linear ceiling) during high-speed arm motion / crash capture and **`-31×`** (`103.3 dB SPL` ceiling) for quiet predictive-maintenance diagnostics.

### 4.3 `LSM6DSVETR` Mode 1 SPI & Drop-In `LSM6DSVQTR` Compatibility
- Both ST **`LSM6DSVETR`** (`C41785564`) and **`LSM6DSVQTR`** (`C17496470`) share the **exact same `2.5 × 3.0 mm` LGA-14L footprint** (`0.0001 mm` pad match), identical pinout (`DS13476` Table 2), and identical `WHO_AM_I = 0x70`.
- `SDx` (pin 2) and `SCx` (pin 3) are tied directly to `GND` (Mode 1 4-wire SPI); `OCS_Aux` (10) and `SDO_Aux` (11) are soldered pads left electrically NC per ST datasheet.

### 4.4 MEMS Keepout Hardening (ST `TN1383` & Top-Port Mic) & Live LDO Audit (`U2`)
- **Zero Vias & Zero Stray Copper Under Both MEMS Packages (`U3 LSM6DSVETR` & `MK1 ZTS6216`):**
  - Enforced by both KiCad DRC keepout zones (`mems_u3_body_keepout`, `mems_u3_center_keepout`, `mems_mk1_body_keepout`, `mems_mk1_center_keepout`) and independent audit [`hardware/scripts/verify_pinouts_and_polarity.py`](hardware/scripts/verify_pinouts_and_polarity.py): **0 vias** (copper-ring inclusive) inside `U3`'s full body (`±1.55 × ±1.30 mm`) and `MK1`'s full body (`±1.45 × ±1.00 mm` rotated / `±1.00 × ±1.45 mm` unrotated), **0 `F.Cu` tracks** and **0 `F.Cu` copper pour** inside either package center (outward pad fan-out traces only), and **0 `B.Cu` non-GND tracks** under either center, while maintaining **1 unbroken `B.Cu` ground plane (`707.9 / 952.0 mm² = 74.4%`)** and **`329/329 (100.0%)` continuous `B.Cu` ground under `USB_DP`/`USB_DM`**.
  - All 14 mechanical coordinates (`28.0 × 34.0 mm` outline, `H1–H3`, `J1–J6`, `SW1`, `MK1`, `U3`, `D2`, `D3`) remain `0.0000 mm` unchanged (`0.0000 mm³` FreeCAD OCC B-rep interference against both PETG saddles and both `25°`/`45°` camera brackets).
- **Live JLCPCB Basic 3.3 V LDO Audit (`U2`, `XC6206P332MR-G` `C5446` Kept):**
  - Exhaustive query of JLCPCB's live SMT catalog (`Power Management (PMIC)` → `Voltage Regulators - Linear, Low Drop Out (LDO) Regulators`) found **only 6 Basic (`PT=0`, `$0` Extended fee) LDOs total** (3 at `3.3 V`) and **0 Preferred 3.3 V LDOs**:
    - **`XC6206P332MR-G` (`C5446`, Basic, `PT=0`, stock `676,244`, SOT-23-3):** `V_IN_max = 6.0 V`, `I_out = 200 mA`, `V_drop ≈ 250 mV @ 100 mA` — **kept** (survives `4.5 V` USB sag with `> 0.95 V` headroom, `> 2×` worst-case `95 mA` all-4-finger-short budget, `$0` Extended fee, `0.0000 mm³` saddle clearance; protected against USB hot-plug/ESD transients on `VBUS` by `D1 SRV05-4` `C7420376` TVS `V_RWM = 5.0 V / 12 A` clamp on pin 5 + `C1 10 µF` MLCC right at `U2.3`).
    - **`AMS1117-3.3` (`C6186`, Basic, stock `1,065,053`, SOT-223):** `V_IN_max = 15 V`, `1 A`, **rejected** — `1.1–1.3 V` dropout fails the `≤ 0.6 V @ 100 mA` USB `4.5 V` sag criterion and requires a much larger SOT-223 footprint.
    - **`HT7533-1` (`C14289`, Basic, stock `282,463`, SOT-89-3):** `V_IN_max = 30 V`, **rejected** — `I_max = 100 mA` fails the `≥ 200 mA` requirement (near zero margin over `95 mA` fault budget and high dropout at `100 mA`).
    - All other checked low-dropout / higher-`V_IN_max` parts (`HT7333-A` `C21583`, `UMW HT7333-A` `C347191`, `ME6206A33M3G` `C35259`, `ME6211C33M5G-N` `C82942`, `RT9193-33GB` `C15651`, `RT9013-33GB` `C47773`, `AP2112K-3.3` `C51118`, `SE8533K2/X2` `C115013`/`C115016`) are **`Extended` (`+$3.07` feeder fee)** (`C21584`/`C51003` not active in JLCPCB SMT).

### 4.5 Verified Multiphysics Firmware & Assembly Checklist
Derived from full-board 3D CUDA FDTD + 3D MoM/PEEC cable EMI + `ngspice-47`/DSP co-simulation ([`sim/em_spice/`](sim/em_spice/README.md)), independent official **`openEMS v0.37.0`** 3D EC-FDTD + FSR400B weak-signal (`2 g–10 N`) validation ([`sim/openems/`](sim/openems/README.md)), and coupled Q9-SRI Mindlin FEA / 32 kHz crash simulation ([`sim/mech_crash/`](sim/mech_crash/README.md)); all firmware constants are defined in [`firmware/board_pins.h`](firmware/board_pins.h):

- **Firmware Configuration (Mandatory):**
  - **`ADC2` Audio Anti-Aliasing (`OPAMP3 → ADC2_IN18`):** Sample at **`256 kSPS` circular DMA** → **129-tap `12 kHz` Blackman `8×` decimation FIR** → **`32 kHz`** stream (`+23.0 dB` `55 dB SPL` gear-whine SINAD, **`62.1 dB`** `94 dB SPL` Eff. SNR vs `-27.3 dB` / `11.5 dB` fail at naive `32 kSPS`; cross-confirmed in 20-port `openEMS` at `0.20 µV_rms` real `10.625 MHz` / `0.33 µV_rms` worst-case `10.244 MHz` in-band alias EMI, `40.3 / 60.3 dB` SNR at `1 / 10 mV_rms` AC).
  - **`SPI1` Slew-Rate Limiting (`PA4–PA7`):** Configure `GPIO_SPEED_FREQ_MEDIUM` (`OSPEEDR = 0b01`, `~8–10 ns` edges) — cuts exact 20-port `5 pF`-loaded `SPI1 → F1/F2/MIC_IN` edge crosstalk cleanly (`25–32 dB` in `openEMS`, `12–15 dB` in CUDA FDTD) with full `10 MHz` SPI timing margin.
  - **`ADC1` FSR Scan (`PA0–PA3`):** Set **`SMP ≥ 24.5` cycles** (`ADC_SMPR = 0b011`) at **`200–1000 Hz`** timer-triggered scan with `4×` (or `16×`) hardware oversampling (`0.087–0.437 LSB` charge-pump crosstalk vs `21.8 LSB @ 50 kHz`; `0.22–0.23 LSB` mux settling; **`0.51 / 0.25 LSB_rms`** worst-channel `F1_IN` `4× / 16×` total noise under exact 20-port continuous `6.6 V` USB + twisted harness EMI → `32.3 dB` / `41 σ` at `2 g` extrap. and `58.7 dB` / `860 σ` at `26 g` datasheet touch, keeping `R7–R10 = 22 kΩ` optimal for `26–500 g` raspberry grasp).
  - **`LSM6DSVETR` `INT1` Crash Latch & Screw PdM (`PF0`):** Configure **`4.0 g`, `DUR = 2`** (`< 1 ms` crash latch: `0.94 ms` fingertip / `0.45 ms` palm, `0` false positives on benign berry pick `0.63 g` and glancing wire snag `1.2 g`), log the `±16 g` saturation bit on hard impacts, and track the **`460–750 Hz`** IMU FFT band for loose M2 mounting screw PdM (coupled saddle `f_1` shifts `617 → 557 / 427 Hz`).
- **Mechanical & Harness Assembly (Mandatory):**
  - **Twisted `1 turn/cm` FSR pairs (`28 AWG`):** Cuts coplanar `SCS0009` servo PWM/arc magnetic pickup by **`-40.3 to -42.2 dB`** in 3D PEEC and **`-44.7 dB`** in 3D `openEMS` (`-30.5 dB` even at loose `~15 tw/m`), driving false contact alarms from `14.1%` to **`0.00%`**.
  - **Braided shielded USB-C cable** bonded 360° to `J5`'s 4 THT shell legs: achieves **`+11.4 dB` FCC Part 15 Class B / CISPR 32 margin** (`34.6 dBµV/m @ 480 MHz`) vs **`-8.5 dB` FAIL** (`48.5 dBµV/m @ 85 MHz`) unshielded; optional snap-on NiZn ferrite adds `+4.0 dB` (`+15.4 dB` margin).
  - **Mandatory `USB_ANCHOR` saddle zip-tie:** Reduces `15 N` USB-C cable peel PCB strain by **`8.3×` (`742 → 89 µε`)**, keeping continuous board strain safely below the `500 µε` IPC limit (`SF = 160×`).

---

## 5. Mechanical & Dorsal-Saddle Compatibility

- **Board size:** `28.0 × 34.0 × 1.6 mm` (`0.8 mm` corner radii, 2-layer FR4).
- **Purpose-fit Amazing Hand dorsal saddle ([`../mechanical/hand_saddle/`](../mechanical/hand_saddle/README.md)) & TPU fingertip FSR puck ([`../mechanical/fsr_fingertip_puck/`](../mechanical/fsr_fingertip_puck/README.md)):**
  - Dedicated PETG dorsal saddles (`fsr_saddle_original.stl` for `17.2 mm` wrist, `fsr_saddle_enhanced.stl` for `22.2 mm` wrist) and `25°` / K1-trimmed `45°` hand-eye camera brackets are verified directly against `hardware/production/fsr_usb_stm32g431.step` (**`0.000 mm³` interference across all 205 OCC B-rep solids including populated `J6`**).
  - **Exact M2 mounting-hole pattern:** `18.0 × 26.0 mm` (`H1 = (5.0, 30.0)`, `H2 = (23.0, 30.0)`, `H3 = (23.0, 4.0)`, `2.2 mm` NPTH + `r = 2.8 mm` copper keep-out) aligned with the wrist-roll centerline (`board x = 14.0 mm` → `hand X = 24.5 mm`), with `-1.0 mm` Y-shifted `USB_LEG_RELIEF` pockets, open `MK1` (`ZTS6216`) `60°` upward acoustic cone, unobstructed `SW1` DFU access, and `≥ 2.72 mm` (`25°`) / `3.00 mm` (`45°`) board-to-bracket clearance (**`J6` front-face clearance: `3.814 mm` to `25°` bracket, `3.740 mm` to `45°` bracket**, `1.300 mm` to `H2` M2 screw head).
- **JLCPCB Tooling Holes (`TH1–TH3`):** `1.152 mm` NPTH at `(1.3, 32.7)`, `(26.7, 32.7)`, `(26.7, 1.3)` — completely clear of `H1–H3`.

---

## 6. Verification Results (Automated, Reproducible)

| Check | Command | Result |
|---|---|---|
| **Schematic ERC** | `kicad-cli sch erc --severity-all` | **0 errors, 0 warnings** ([`erc_report.txt`](hardware/production/erc_report.txt)) |
| **Netlist Cross-Check** | `scripts/generator/check_net.py` | **206 / 206 pins** verified 1:1 against `design.py` |
| **PCB DRC + Parity** | `kicad-cli pcb drc --refill-zones --schematic-parity --all-track-errors --severity-all` | **0 violations, 0 unconnected pads, 0 schematic parity issues, 0 footprint errors** ([`drc_report.txt`](hardware/production/drc_report.txt)) |
| **Copper Ground Continuity** | `scripts/generator/check_copper_continuity.py` | **1 unbroken `B.Cu` GND plane (`707.9 / 952.0 mm² = 74.4%`)**, **0 `B.Cu` cuts under USB**, **0 vias in USB shadow**, **329/329 (`100.0%`) continuous `B.Cu` ground beneath USB D+/D−** |
| **Pinout, Polarity & MEMS Audit** | [`hardware/scripts/verify_pinouts_and_polarity.py`](hardware/scripts/verify_pinouts_and_polarity.py) | **497 / 497 checks PASS** (`STM32G431` 48 pins, `LSM6DSV` 14 pins, `ZTS6216` 4 pins, `XC6206` 3 pins, `SRV05-4` 6 pins, USB-C separate `5.1 kΩ` CC1/CC2, 4× FSR `220 Ω`/`22 kΩ`/`100 nF`, Qwiic `1=GND..4=SCL`, BOOT0 divider, `D2/D3` EasyEDA CPL polarity, **`0` vias & `0` stray `F.Cu` copper under `U3` and `MK1`**, `0.0000 mm` mechanical lock) |
| **CPL Rotation & Pad Match** | `scripts/generator/jlc_rot.py` + `cpl_check.py` | **All 58 placed parts `< 0.10 mm` max pad offset** (worst `0.0976 mm`; `U1 = 0.0001 mm`, `U3 = 0.0001 mm`, `MK1 = 0.0000 mm`, `J6 = 0.0001 mm`, `R23 = 0.0772 mm`, `C21 = 0.0599 mm`); `0 DNP` (`TP/H/TH` non-BOM pads/holes only) |
| **Header Parity** | `firmware/board_pins.h` vs schematic/PCB | **24 / 24 active signal pins** exact 1:1 match (checked by `verify_pinouts_and_polarity.py`) |

---

## 7. Live JLCPCB Economic-PCBA (`PT=0`) BOM & Cost Breakdown

Audited via [`hardware/scripts/jlc_cost.py`](hardware/scripts/jlc_cost.py) against JLCPCB's live SMT catalog API (**2026-12-02**): **23 BOM lines, 58 placed parts (0 DNP, zero hand soldering), 6 Extended parts, 209 solder joints (4 THT pin-in-paste USB-C shell legs), 100% `PT=0` Economic PCBA, `xrayFlag=False`, all 23 SKUs in stock (min stock 1,428 pcs)**.

### 7.1 Complete BOM (`hardware/production/bom_jlcpcb.csv`)

| Designators | Qty | Comment / MPN | Footprint | LCSC | Type | PT | Stock |
|---|---:|---|---|---|---|---:|---:|
| `U1` | 1 | `STM32G431CBT6` | `LQFP-48_7x7mm_P0.5mm` | `C529355` | **Extended** | 0 | 5,644 |
| `U3` | 1 | `LSM6DSVETR` *(drop-in alt: `LSM6DSVQTR` `C17496470`)* | `ST_LGA-14L_2.5x3.0mm_P0.5mm` | `C41785564` | **Extended** | 0 | 1,428 |
| `MK1` | 1 | `ZTS6216` (top-port analog MEMS mic) | `MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm` | `C481302` | **Extended** | 0 | 12,223 |
| `J5` | 1 | `USB-C 16P TYPE-C 16PIN 2MD(073)` | `USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073` | `C2765186` | **Extended** | 0 | 1,108,517 |
| `J1–J4` | 4 | `HC-GH1.25-2PWT` (4× FSR connectors) | `JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC` | `C53151897` | **Extended** | 0 | 8,041 |
| `J6` | 1 | `Qwiic I2C SH1.0mm-4P-WT` (I2C1 expansion) | `JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC` | `C53055320` | **Extended** | 0 | 10,851 |
| `D1` | 1 | `SRV05-4` (USB ESD TVS) | `SOT-23-6` | `C7420376` | Preferred | 0 | 524,386 |
| `U2` | 1 | `XC6206P332MR-G` (3.3 V LDO) | `SOT-23-3` | `C5446` | Basic | 0 | 676,244 |
| `SW1` | 1 | `BOOT TS-1187A-B-A-B` | `SW_Push_1P1T_XKB_TS-1187A` | `C318884` | Basic | 0 | 543,532 |
| `D2` | 1 | `green, STAT KT-0805G` | `LED_0805_2012Metric` | `C2297` | Basic | 0 | 2,679,085 |
| `D3` | 1 | `red, FAULT KT-0603R` | `LED_0603_1608Metric` | `C2286` | Basic | 0 | 8,017,225 |
| `C1–C3` | 3 | `10u CL10A106KP8NNNC` | `C_0603_1608Metric` | `C19702` | Basic | 0 | 11.1M |
| `C5–C8` | 4 | `100n CC0603KRX7R9BB104` (FSR filter) | `C_0603_1608Metric` | `C14663` | Basic | 0 | 34.6M |
| `C4,C9–C12,C14–C17` | 9 | `100n CL05B104KO5NNNC` | `C_0402_1005Metric` | `C1525` | Basic | 0 | 36.1M |
| `C13,C18–C20` | 4 | `1u CL05A105KA5NQNC` | `C_0402_1005Metric` | `C52923` | Basic | 0 | 9.8M |
| `C21` | 1 | `10n CL05B103KB5NNNC` (mic RC AA LPF) | `C_0402_1005Metric` | `C15195` | Basic | 0 | 7.3M |
| `R1,R2` | 2 | `5.1k 0402WGF5101TCE` (USB-C CC) | `R_0402_1005Metric` | `C25905` | Basic | 0 | 4.5M |
| `R3,R15–R17` | 4 | `10k 0402WGF1002TCE` | `R_0402_1005Metric` | `C25744` | Basic | 0 | 27.3M |
| `R4,R6,R23` | 3 | `1k 0402WGF1001TCE` (BOOT0 + FAULT + mic AA) | `R_0402_1005Metric` | `C11702` | Basic | 0 | 25.8M |
| `R5,R11–R14,R18` | 6 | `220R 0603WAF2200T5E` (FSR limits + LED + mic RC) | `R_0603_1608Metric` | `C22962` | Basic | 0 | 3.8M |
| `R7–R10` | 4 | `22k 0603WAF2202T5E` (FSR pull-downs) | `R_0603_1608Metric` | `C31850` | Basic | 0 | 1.7M |
| `R19,R20` | 2 | `100k 0402WGF1003TCE` (mic bias) | `R_0402_1005Metric` | `C25741` | Basic | 0 | 10.1M |
| `R21,R22` | 2 | `4.7k 0402WGF4701TCE` (I2C1 pull-ups) | `R_0402_1005Metric` | `C25900` | Basic | 0 | 14.3M |

### 7.2 Itemized 2-Board & 5-Board Order Totals (USD & CHF)

| Cost Line | Primary (`LSM6DSVETR` `C41785564`) — **2 boards** | Primary — **5 boards** | Drop-in Budget Alt (`LSM6DSVQTR` `C17496470`, 11,971 stk) — **2 boards** | Drop-in Alt — **5 boards** |
|---|---:|---:|---:|---:|
| PCB (5 pcs, 2-layer, `28×34 mm`, green HASL) | `$2.00` | `$2.00` | `$2.00` | `$2.00` |
| Economic PCBA setup + Stencil | `$9.71` | `$9.71` | `$9.71` | `$9.71` |
| Extended feeder fees (`6 × $3.07`) | `$18.42` | `$18.42` | `$18.42` | `$18.42` |
| Solder joints (`209 × N × $0.0016`) | `$0.67` | `$1.67` | `$0.67` | `$1.67` |
| Components (live tier pricing + attrition) | `$22.50` | `$49.69` | `$19.34` | `$41.81` |
| Placement confirmation check | `$0.45` | `$0.45` | `$0.45` | `$0.45` |
| **JLCPCB Order Subtotal** | **`$53.75`** | **`$81.94`** | **`$50.59`** | **`$74.06`** |
| Estimated Shipping (Global Standard) | `$10.00` | `$10.00` | `$10.00` | `$10.00` |
| **Total Landed (USD)** | **`$63.75`** | **`$91.94`** | **`$60.59`** | **`$84.06`** |
| **Total Landed (CHF @ 0.85 / 0.88)** | **`54.19 / 56.10 CHF`** | **`78.15 / 80.91 CHF`** | **`51.50 / 53.32 CHF`** | **`71.45 / 73.97 CHF`** |

> **Swiss VAT note:** At 2 assembled boards (with **all 58 parts including `J6` Qwiic populated**), **both** primary (`54.19–56.10 CHF`) and drop-in `LSM6DSVQTR` (`51.50–53.32 CHF`) sit safely below the **CHF 61.73** Swiss import VAT threshold (even if JLCPCB adds optional `+$0.13` pre-reflow paste-in-hole). Swapping `C41785564 → C17496470` in `bom_jlcpcb.csv` requires **zero PCB or CPL changes** (exact same `ST_LGA-14L` footprint and rotation).

---

## 8. JLCPCB Ordering & Human `$0.45` Placement Preview Checklist

1. **Upload files from `hardware/production/`:**
   - Gerbers: [`fsr_usb_stm32g431_jlcpcb_gerbers.zip`](hardware/production/fsr_usb_stm32g431_jlcpcb_gerbers.zip) (`2 layers`, `1.6 mm`, `HASL lead-free`, `Green`).
   - PCBA: **Economic**, **Top Side**, **2 pcs** (or 5 pcs), **`Confirm Parts Placement = Yes ($0.45)`**, tooling holes `Added by Customer`.
   - BOM: [`bom_jlcpcb.csv`](hardware/production/bom_jlcpcb.csv) · CPL: [`cpl_jlcpcb.csv`](hardware/production/cpl_jlcpcb.csv).
   - Order remarks (verbatim copy-paste box + future Economic reorder notes in [`BRINGUP_AND_ORDER_CHECKLIST.md` §1.1–1.2](BRINGUP_AND_ORDER_CHECKLIST.md#12-copy-paste-jlcpcb-checkout-remark-verbatim)): confirm paste-in-hole / wave-solder on `J5`'s 4 through-hole shell mounting legs **AND** for `MK1` (`ZTS6216`, `C481302`) specify **no aqueous wash / no ultrasonic cleaning** (no-clean solder paste only) + pick-and-place vacuum nozzle offset off the top acoustic port. *(Switch `Surface Finish` from default `OSP` to `LeadFree HASL` to unlock `Economic PCBA`; see [Future Reorder Notes](BRINGUP_AND_ORDER_CHECKLIST.md#future-reorder-notes-jlcpcb-economic-pcba--docs-only) for drop-in `MK1` `C50275774`.)*
2. **Mandatory Human Verification in JLCPCB 3D Placement Preview before paying:**
   - [ ] **`U1` (`STM32G431CBT6`, LQFP-48):** Pin-1 circle at **front-right corner** (nearest `C9` / `J6`, facing the silkscreen dot).
   - [ ] **`U3` (`LSM6DSVETR`, LGA-14L):** Pin-1 dot at **bottom-right corner** (facing `U1` / `C4`, matching the silkscreen dot).
   - [ ] **`MK1` (`ZTS6216`, MEMS Mic):** Circular acoustic port on **top metal lid** facing upward, pin-1 corner toward `R23`/`C21`/`C19` (right-top).
   - [ ] **`D1` (`SRV05-4`, SOT-23-6):** Pin-1 dot at **top-left** (toward `SW1` / `USB_DM`), `VBUS` pin 5 on **middle-right**.
   - [ ] **`U2` (`XC6206P332MR`, SOT-23-3):** Single pin 3 (`VBUS`) facing **right** (toward `C1`), pins 1/2 facing left.
   - [ ] **`D2` (Green `STAT`, 0805) & `D3` (Red `FAULT`, 0603):** Cathode mark facing **left** (board outer edge, `GND`), anode facing right toward `R5`/`R6`.
   - [ ] **`J1–J4` (`HC-GH1.25-2PWT`):** Cable openings facing **outward** off left/right board edges; `J5` USB-C mouth overhanging rear edge (`y = 0`).
   - [ ] **`J6` (`SH1.0mm-4P-WT`, Qwiic):** White 4-pin JST-SH housing populated in the front-right slot, **mating opening facing the front edge (`+Y` toward fingers)** and **pin 1 (`GND`) at the rear-right pad** (matching the silkscreen dot).

---

## 9. Reproducing Everything From Source

```bash
# Full deterministic rebuild (schematic -> ERC -> netlist -> layout -> DRC -> gerbers/BOM/CPL/STEP -> copper, CPL & pinout/MEMS checks)
bash hardware/scripts/generator/rebuild.sh

# Standalone independent pin-by-pin datasheet, polarity & MEMS keepout audit
python3 hardware/scripts/verify_pinouts_and_polarity.py

# Live JLCPCB Economic-PCBA (PT=0) stock & USD/CHF cost audit
python3 hardware/scripts/jlc_cost.py 2 5

# Regenerate all visual previews under media/ (incl. high-level top_annotated.png)
bash hardware/scripts/make_renders.sh
```
