# CH32X035F7P6 4-Channel FSR-to-USB Board — Analog & ADC Physics Simulation (`ngspice`)

Standalone, reproducible **`ngspice`** circuit simulation suite and analytical verification for the [`fsr_usb_ch32x035`](../README.md) Rev-A fingertip-sensor board and [Firmware v2.0.0](../firmware/PROTOCOL.md).

**Overall analog verdict: PASS — no Rev-A schematic or BOM changes required.**

---

## Quick Run (Reproduce or Plug In Your Own Multimeter Readings)

Requires `ngspice` and Python 3 with `numpy` and `matplotlib`:

```bash
cd hardware/fsr_usb_ch32x035/sim
./run_all.sh
```

**To re-simulate with your own real FSR400B multimeter readings:**
Measure one FSR400B with a multimeter at (1) unpressed, (2) typical ~100 g grip, and (3) hardest fingertip squeeze, edit the top 3 `.param` lines in [`params.inc`](params.inc) (`R_FSR_UNPRESSED`, `R_FSR_TYPICAL`, `R_FSR_HARDEST`), and re-run `./run_all.sh`.

---

## 1. Executive Summary

- **Scope note:** Rev A ([`fsr_usb_ch32x035.kicad_sch`](../hardware/fsr_usb_ch32x035.kicad_sch), [`bom_jlcpcb.csv`](../hardware/production/bom_jlcpcb.csv)) is a dedicated 4-channel FSR400B pressure-sensor board (no laser/ToF sensors or I²C bus). Active-disturbance bench checks therefore target the real on-hand disturbers: USB CDC traffic, the 4 Hz `PB12` status LED, and nearby Feetech SCS0009 finger servos.
- **DC dynamic range (`R_pd = 22 kΩ`):** Spreads the raspberry-grip window (`50 g → 500 g`, `~38 kΩ → 4.2 kΩ`) across **47% of the 12-bit span** (`1510 → 3439` counts; `24.2k → 55.0k` firmware 16× raw) with **91 LSB headroom** against clipping even at `500 Ω`, and **exact ratiometric supply cancellation** (`0.000 LSB` drift across the XC6206's ±2% `VDD` tolerance).
- **Single-window ADC settling (`C_filt = 100 nF`, `t_acq = 1.833 µs`):** The `100 nF` charge reservoir (`C_filt / C_samp = 4762:1`) is **essential**. Without `C_filt`, worst-case `3.3 V → open` channel switching leaves **+178 LSB** error on a bare PCB and **+352 to +375 LSB** with a 25–80 cm cable — even at the CH32X035's maximum 11-cycle sample time. With `100 nF`, single-window settling drops to **+0.86 LSB (+0.69 mV)** High→Low and **−0.81 LSB (−0.65 mV)** Low→High (`58×` switch time-constant margin; `< 0.001 LSB` sensitivity to `10–80 pF` cable capacitance).
- **Multi-scan charge-pump crosstalk:** Because `τ_RC = 22 kΩ × 100 nF = 2.20 ms` exceeds the scan trigger interval (`T_scan = 1.25 ms` at default `200 Hz, OS=16, group=4`), repeated switches pump a steady-state crosstalk offset of **+1.97 LSB (+1.59 mV, +32 FW raw counts)** — **3.3× lower** than ungrouped round-robin scanning (`+6.45 LSB`), validating the firmware's `group = 4` sequencer. *Operating caveat:* pushing `RATE 2000, OS 16` (`f_scan = 8 kHz`) raises worst-case open-channel crosstalk to **+15.4 LSB (+12.4 mV)** (and **+66.6 LSB** if `R_pd` is swapped to `100 kΩ`).
- **RC filter & detachment dynamics (`100 nF`):** Corner frequency shifts **12×** from **72.5 Hz** (open, `−42.8 dB` at 10 kHz servo PWM) to **868 Hz** (firm 2 kΩ press, `−21.3 dB` at 10 kHz). Step response is correspondingly asymmetric: crisp **0.40 ms** press rise (`10–90%`) vs **4.82 ms** abrupt-release fall (`90–10%`) — matching one `5.0 ms` frame at `200 Hz`. Larger caps (`220–470 nF`) delay berry detachment by 2–5 frames (`10.6–22.7 ms`); `10 nF` worsens ADC settling `10×` (`8.47 LSB`) and loses `20 dB` of EMI rejection.

---

## 2. Extracted Ground Truth (Schematic, Firmware v2.0.0 & Silicon)

| Subsystem / Parameter | Ground-Truth Value | Source |
|---|---|---|
| MCU & ADC | WCH **CH32X035F7P6** (`U1`, LCSC `C56121189`); `VREF = VDD`, channels `PA0/PA1/PA4/PA5` (`A0, A1, A4, A5`) | [`fsr_usb_ch32x035.kicad_sch`](../hardware/fsr_usb_ch32x035.kicad_sch) |
| 3.3 V LDO & decoupling | Torex **XC6206P332MR-G** (`U2`, `3.3 V ±2%`), `3× 10 µF` (`C1/C2/C9`) + `100 nF` (`C3` at VDD/GND) | [`bom_jlcpcb.csv`](../hardware/production/bom_jlcpcb.csv) |
| Divider & filter (`×4`) | `R7–R10` = **22 kΩ ±1%** (`0603`), `C5–C8` = **100 nF** `50 V X7R` (`0603`), direct `+3V3` feed (strictly ratiometric, no series resistor) | [`bom_jlcpcb.csv`](../hardware/production/bom_jlcpcb.csv) |
| Finger harness | `J1–J4` JST GH 1.25 mm latching (`HC-GH1.25-2PWT`), 28 AWG twisted pair (`205–280 mm`) | [`fsr_wiring.md`](../../docs/fsr_wiring.md) |
| Firmware ADC timing | `HCLK = 48 MHz`, `ADCCLK = 6.0 MHz` (`/8`), `SAMPTR = 11 cycles` → **`t_acq = 1.833 µs`**, `T_CONV = 4.000 µs` | [`sampler_hw.c`](../firmware/src/port_ch32x035/sampler_hw.c) |
| Scan & USB rate | Default **`200 Hz`** (`5.0 ms` frame), **`OS = 16`**, `group = 4` (`[F1×4, F2×4, F3×4, F4×4]` every `1.25 ms`, `f_scan = 800 Hz`) | [`fsr_plan.c`](../firmware/src/core/fsr_plan.c) |
| Silicon ADC parasitics | `C_samp = 21 pF` typ, `R_sw = 0.6 kΩ` typ / **`1.5 kΩ` max**, `C_pin = 5 pF`, `I_lkg = ±2 µA` max | CH32X035DS0 V2.3 Tables 3-13, 3-23 |
| FSR400B curve | Digitized Interlink PDS-10004-C (`>10 MΩ` open, `37.7 kΩ` @ 50 g, `15.5 kΩ` @ 100 g, `4.2 kΩ` @ 500 g, `1.6 kΩ` @ 1.9 kg) | [`fsr400_data.py`](../../docs/media/src/fsr400_data.py) |

*Note on 3D full-wave EM (`openEMS` / `hyp2mat`):* The board's fastest edge is Full-Speed USB (`12 Mbit/s`, `λ/10 ≈ 17 cm` vs `16–18 mm` traces — electrically short by `~10×`), and the analog channels are DC–100 Hz lumped RC physics. Full-wave 3D EM adds near-zero decision value for Rev 1 compared to this `ngspice` suite + DRC + the bench validation plan below.

---

## 3. Analysis (a): DC Sweep, Sensitivity & Error Margins (`sim1_dc_sweep.cir`)

![DC sweep and sensitivity](fig1_dc_sweep.png)

| Sensor State | `R_FSR` | `R_pd = 10 kΩ` (V / 12b) | **`R_pd = 22 kΩ` Rev A** (V / 12b / 16× raw) | `R_pd = 47 kΩ` (V / 12b) | `R_pd = 100 kΩ` (V / 12b) |
|---|---:|---:|---:|---:|---:|
| Unpressed | `10 MΩ` | 0.0033 V / `4` | **0.0072 V / `9` / `144`** | 0.0154 V / `19` | 0.0327 V / `41` |
| Light touch (~27 g) | `100 kΩ` | 0.300 V / `372` | **0.595 V / `738` / `11 815`** | 1.055 V / `1309` | 1.650 V / `2048` |
| Typical grip (~100 g) | `15 kΩ` | 1.320 V / `1638` | **1.962 V / `2435` / `38 958`** | 2.502 V / `3104` | 2.870 V / `3561` |
| Firm press (~1.4 kg) | `2 kΩ` | 2.750 V / `3412` | **3.025 V / `3754` / `60 060`** | 3.165 V / `3928` | 3.235 V / `4015` |
| Hardest squeeze | `500 Ω` | 3.143 V / `3900` | **3.227 V / `4004` / `64 063`** | 3.265 V / `4052` | 3.284 V / `4075` |

- **Peak sensitivity:** `|d(code)/d(log10 R_FSR)|` peaks at `R_FSR = R_pd`; the geometric mean of light contact (`100 kΩ`) to firm grip (`4.2 kΩ`) is `20.5 kΩ` — right on `22 kΩ`.
- **Ratiometric immunity:** Sweeping `VDD` across `3.234–3.366 V` (±2%) shifts `V_ADC / VDD` by **`0.000 LSB`**.
- **Worst-case pin leakage (`±2 µA`):** Shifts open-FSR idle by `±43.9 mV` (`±54.5 LSB` / `±872` FW raw), cleanly removed by per-finger tare/calibration.

---

## 4. Analysis (b): Transient Channel-Switching Settling & Charge-Pump Crosstalk (`sim2a`, `sim2b`)

![Transient settling and charge pump](fig2_transient_settling.png)

Settling occurs inside **`t_acq = 1.833 µs`**, *not* the `5.0 ms` USB report interval.

### Single-Window Settling Error (`sim2a_transient_settling.cir`, `R_sw = 1.5 kΩ` max)

| Scenario | Direction | `R_pd` | `C_filt` | `C_cable` | Error @ FW `1.833 µs` | Status |
|---|---|---:|---:|---:|---:|---|
| **Rev A (worst H→L)** | `3.3 V → open` | `22 kΩ` | **`100 nF`** | `25 pF` | **+0.691 mV (+0.86 LSB)** | **PASS (< 1 LSB)** |
| **Rev A (worst L→H)** | `0 V → 500 Ω` | `22 kΩ` | **`100 nF`** | `25 pF` | **−0.653 mV (−0.81 LSB)** | **PASS (< 1 LSB)** |
| Rev A (`10–80 pF` cable sweep) | `3.3 V → open` | `22 kΩ` | `100 nF` | `10–80 pF` | **+0.690–0.691 mV (+0.86 LSB)** | **PASS (cable-immune)** |
| Candidate `C_filt = 47 nF` | `3.3 V → open` | `22 kΩ` | `47 nF` | `25 pF` | +1.467 mV (+1.82 LSB) | Marginal |
| Candidate `C_filt = 10 nF` | `3.3 V → open` | `22 kΩ` | `10 nF` | `25 pF` | +6.823 mV (+8.47 LSB) | **WARN** |
| **No filter cap (bare PCB)** | `3.3 V → open` | `22 kΩ` | `0` | `0 pF` | +143.5 mV (**+178.0 LSB**) | **FAIL** |
| **No filter cap (25 cm cable)** | `3.3 V → open` | `22 kΩ` | `0` | `25 pF` | +283.7 mV (**+352.0 LSB**) | **FAIL** |
| **No filter cap (80 cm cable)** | `3.3 V → open` | `22 kΩ` | `0` | `80 pF` | +302.5 mV (**+375.4 LSB**) | **FAIL** |

### Multi-Scan Steady-State Charge-Pump Crosstalk (`sim2b_charge_pump.cir`)

| Firmware Mode / Hardware Config | `T_scan` | `f_scan` | `R_pd` | `C_filt` | Steady-State `ΔV` | **12-bit LSBs** | FW 16× Raw |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Default `200 Hz, OS=16, group=4` (Rev A)** | **1.25 ms** | **800 Hz** | `22 kΩ` | `100 nF` | **+1.590 mV** | **+1.97 LSB** | **+32** (0.05% FS) |
| Ungrouped `200 Hz, OS=16, group=1` | 312.5 µs | 3.2 kHz | `22 kΩ` | `100 nF` | +5.198 mV | +6.45 LSB | +103 (0.16% FS) |
| Smaller cap `C_filt = 10 nF` (`200 Hz, g=4`) | 1.25 ms | 800 Hz | `22 kΩ` | `10 nF` | +6.846 mV | +8.49 LSB | +136 (0.21% FS) |
| **Max-rate `2000 Hz, OS=16, group=4`** | **125 µs** | **8.0 kHz** | `22 kΩ` | `100 nF` | **+12.43 mV** | **+15.43 LSB** | **+247** (0.38% FS) |
| Max-rate + `R_pd = 100 kΩ` (`2000 Hz, g=4`) | 125 µs | 8.0 kHz | `100 kΩ` | `100 nF` | +53.67 mV | +66.60 LSB | +1066 (1.63% FS) |

---

## 5. Analysis (c): RC Filter AC Response & Asymmetric Step Response (`sim3_filter_ac_step.cir`)

![RC filter AC and step response](fig3_filter_ac_step.png)

| `C_filt` | `f_c` Open (`10 MΩ`) | `f_c` Firm (`2 kΩ`) | 10 kHz Atten (Open / Firm) | Press `t_r` (`10M→2k`) | **Release `t_f` (`2k→10M`)** | Single-Shot ADC Err |
|---|---:|---:|---:|---:|---:|---:|
| `10 nF` | 723 Hz | 8.65 kHz | −22.8 / −3.7 dB | 0.04 ms | 0.48 ms | 8.47 LSB (WARN) |
| `47 nF` | 154 Hz | 1.85 kHz | −36.2 / −14.8 dB | 0.19 ms | 2.27 ms | 1.82 LSB |
| **`100 nF` (Rev A)** | **72.5 Hz** | **868 Hz** | **−42.8 / −21.3 dB** | **0.40 ms** | **4.82 ms** | **0.86 LSB (PASS)** |
| `220 nF` | 33.0 Hz | 395 Hz | −49.6 / −28.1 dB | 0.89 ms | 10.61 ms | 0.39 LSB |
| `470 nF` | 15.5 Hz | 185 Hz | −56.2 / −34.7 dB | 1.89 ms | 22.67 ms | 0.18 LSB |

Because `f_c` rises `12×` under a firm press (`72.5 Hz → 868 Hz`), servo PWM attenuation at 10 kHz drops by `21.5 dB` during squeezing — keep the 28 AWG finger wires tightly twisted (`~1 turn/cm`) and routed away from servo power leads.

**Analytical cross-check (`analyze_and_plot.py`):** Every `ngspice` curve matches its closed-form ODE / switched-capacitor fixed point (`< 5 µV` DC, `< 0.11%` transient settling, `< 0.01%` charge-pump steady state, `< 0.42%` AC corners, `< 0.1%` nonlinear step times).

---

## 6. Rev-1 Bench Validation Test Plan (`J1–J4` & `fsr-hand` CLI)

Prepare four 2-pin JST GH 1.25 mm test plugs with 1% resistors (`1 kΩ`, `15 kΩ`, `22 kΩ`, `100 kΩ`), plus an open plug and a shorted (`0 Ω`) plug. First verify `VDD` on bottom pads `TP5 (3V3)` vs `TP6 (GND)` (`3.234–3.366 V`).

1. **Test 1 — Fixed-Resistor Accuracy (Connector vs Far End of 280 mm Cable):**
   - Plug `22 kΩ` → `J1`, `15 kΩ` → `J2`, `100 kΩ` → `J3`, `1 kΩ` → `J4` directly at the board and run:
     ```bash
     fsr-hand info
     fsr-hand record bench_t1_short.csv --rate 200 --os 16 --duration 5 --units kohm
     ```
   - Expected raw means: `f1 = 32 760 ± 650`, `f2 = 38 958 ± 700`, `f3 = 11 815 ± 500`, `f4 = 62 671 ± 500`, RMS noise `< 30` raw (`< 2` LSBs), zero USB/ring/DMA drops (`fsr-hand stats`).
   - Move `100 kΩ` and `1 kΩ` to the far end of a `280 mm` twisted GH cable and re-record: mean must shift **`< 16` raw counts (`< 1` LSB)**.
2. **Test 2 — Crosstalk Swap & Charge-Pump Slope (`F1 → F2`):**
   - Leave `J2, J3, J4` **OPEN**. Record `f2` with `J1` OPEN, then swap `J1` to `1 kΩ` (or `0 Ω`) without touching `J2`:
     ```bash
     fsr-hand record bench_t2_def.csv --rate 200 --os 16 --duration 3     # expect |Δf2| <= 64 raw (~+32 sim)
     fsr-hand record bench_t2_2k.csv  --rate 2000 --os 16 --duration 3    # stress test (~+247 sim)
     ```
   - Scaling from `200 Hz` to `2000 Hz` directly verifies your real silicon's `C_samp` against the `21 pF` model.
3. **Test 3 — Idle vs Active Disturbance (USB, Status LED & Hand Servos):**
   - Compare `--mode csv` vs `--mode bin` for any 4 Hz ripple from the `PB12` status LED (`expect < 16` raw).
   - Mounted on the Amazing Hand with a `280 mm` twisted finger cable, record `10 s` with servos **unpowered** vs **powered & holding/oscillating** at both `100 kΩ` and `2 kΩ`: active RMS noise must stay `< 100` raw (`< 6` LSBs) with zero DC shift.
4. **Test 4 — Real FSR400B 3-Point DMM Check:**
   - Measure one real FSR400B (unpressed / ~100 g / hardest squeeze), plug the 3 numbers into [`params.inc`](params.inc), and re-run `./run_all.sh` to verify whether `22 kΩ` stays optimal for your batch.

---

## 7. Files in This Folder

| File | Purpose |
|---|---|
| [`params.inc`](params.inc) | Shared Rev-A circuit & silicon parameters (top 3 lines = user multimeter drop-in block) |
| [`sim1_dc_sweep.cir`](sim1_dc_sweep.cir) | Analysis (a): DC sweep (`R_pd = 10/22/47/100 kΩ`), ±2% `VDD` ratiometric check, ±2 µA leakage |
| [`sim2a_transient_settling.cir`](sim2a_transient_settling.cir) | Analysis (b1): Single-window switched-capacitor settling (`t_acq = 1.833 µs`, cable & cap sweeps) |
| [`sim2b_charge_pump.cir`](sim2b_charge_pump.cir) | Analysis (b2): Multi-scan steady-state charge-pump crosstalk (`200 Hz` vs `2000 Hz`, `group=4` vs `group=1`) |
| [`sim3_filter_ac_step.cir`](sim3_filter_ac_step.cir) | Analysis (c): AC Bode response (`1 Hz–100 MHz`) & nonlinear press/release step |
| [`analyze_and_plot.py`](analyze_and_plot.py) | Closed-form analytical cross-checks + PNG figure renderer |
| [`run_all.sh`](run_all.sh) | Single-command runner (`./run_all.sh`) |
| `fig1_dc_sweep.png`, `fig2_transient_settling.png`, `fig3_filter_ac_step.png` | Pre-rendered simulation plots |
