# Parts we chose and why

This is the decision record for the fingertip-sensing hardware of the picker robot: the sensors, the analog front end, the microcontroller, the connectors, USB, power, and how the board is ordered and flashed. Each section says what we chose, what else we looked at, and why.

The detailed evidence lives in two reports, and this page stays consistent with them:

- [`ch32x035_evaluation.md`](ch32x035_evaluation.md): is the CH32X035F7P6 good enough, and how exactly is it flashed without a programmer? (pins, circuit, flashing, risks, BOM, cost)
- [`mcu_simulator_comparison.md`](mcu_simulator_comparison.md): is there a similarly cheap chip with a full simulator, and is the CH32 really cheaper than an STM32? (cost per order for every candidate)

Prices are JLCPCB/LCSC prices of 2026-11-30 with JLC's fee schedule of Oct 22, 2026, in US$, before shipping and VAT.

## Summary

| What | Chosen | Main reason | Also considered |
|---|---|---|---|
| Touch sensor | **FSR400B Short Tail** (clone of the Interlink FSR 400 Short), 1 per fingertip | 0.3 mm thin, 5.6 mm active area, 0.2–20 N, two wires, about CHF 2 | barometric chips in silicone, capacitive pads, wrist load cell, servo load feedback |
| Front end | FSR from 3.3 V to the ADC pin, **22 kΩ** + **100 nF** to GND | puts the raspberry grip range across most of the ADC span; ratiometric | 10 k / 47 k / 100 k pull-downs, op-amp stages |
| Microcontroller | **WCH CH32X035F7P6** (TSSOP-20) | cheapest board that flashes over USB with no programmer and no crystal | ESP32, RP2040 (built as the alternative), STM32F042/F072 |
| FSR connection | **JST GH 1.25 mm, 2-pin, SMD side entry**, one per finger | latching plug-in cables, compact board, flat cable exit | solder pads (previous design), JST SH, top-entry GH, 2.54 mm headers |
| USB | **USB-C receptacle, SMD** (C2765186), cable zip-tied | cheapest USB-C JLC places by machine | micro-USB, through-hole USB-C |
| ESD | **SRV05-4** on D+, D−, VBUS | JLC "Preferred" part: no extra fee | CH412K (WCH's choice) |
| 3.3 V | **XC6206P332MR** LDO | Basic part, enough current, clean ADC reference | running the chip from 5 V |
| Assembly | **JLCPCB Economic PCBA**, top side only, 3 tooling holes | lowest setup fee; you only plug in the FSR cables | Standard PCBA, hand assembly |
| Flashing | **ROM USB bootloader + BOOT button**, `fsr-hand flash` | no programmer, ever | SWD programmer (WCH-Link) |

---

## 1. Why fingertip touch at all

The robot picks raspberries with an SO-101 arm and a Pollen [Amazing Hand](https://github.com/pollen-robotics/AmazingHand). LLM pilots drive it from camera images. A camera shows *where* the berry is, but not *how hard* the fingers squeeze it. A ripe raspberry crushes easily, yet it needs a firm pull to come off the plant.

People solve this with touch: look at the berry, then feel it in the fingertips. The robot gets the same two channels. The cameras guide the hand, and one small force sensor under each fingertip reports contact, squeeze force and the moment the berry lets go. A fast local loop (not the LLM) uses those forces: close until contact, squeeze to a target force, relax when the force drops at detachment. The pilot sees the forces as numbers next to the images.

## 2. The sensor: FSR400B Short Tail

**What we bought:** 6 × "FSR400B Short Tail" from AliExpress at about **CHF 2.01 each**. 4 go on the fingertips and 2 are spares. They are clones of the **Interlink FSR 400 Short** (Model 400 Short Tail). The clones come without a datasheet of their own, so this project uses Interlink's documents as the reference and calibrates every finger.

**Interlink's figures for the FSR 400 Short Tail** ([FSR 400 Series Data Sheet](https://www.interlinkelectronics.com/fsr-400-short), PDS-10004-C; [Integration Guide](https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf)):

| | |
|---|---|
| Active area | Ø 5.6 mm (5.62 mm), sensor 15.8 mm long, tail 6.35 mm wide |
| Thickness | 0.30 mm |
| Range | actuation about 0.2 N, sensitivity range about 0.2–20 N |
| No-load resistance | > 10 MΩ |
| Repeatability | ±2 % single part, ±6 % part to part (one batch); the Integration Guide puts the force accuracy of a whole FSR system at about ±6 % to ±50 %, depending on the mechanics (§7) |
| Hysteresis, drift | +10 % average hysteresis; drift < 5 % per decade of time at 1 kg |
| Handling | do not solder to the printed silver traces; tail bend radius ≥ about 2.5 mm; no cyanoacrylate glue |

**Why an FSR:**

- **It fits.** At 0.3 mm it sits on the palm-side pad of the Amazing Hand's fingertip shell, on a thin backing disc, without a redesign of the finger ([wiring guide §4](fsr_wiring.md#on-the-fingertip)), and the 5.6 mm active area matches a fingertip.
- **It is simple.** Two wires and one resistor per finger. No chip, no bus and no firmware at the fingertip, so nothing can lock up there.
- **It covers the range.** A raspberry grip is roughly 0.2–5 N; the FSR 400 responds from about 0.2 N to 20 N.
- **It is cheap and replaceable.** About CHF 2 each, so a crushed or torn sensor is a non-event.

**Its weaknesses, and how we live with them:** an FSR measures resistance, not force. Its curve varies from part to part, it creeps under a constant load, and a curved shell preloads it. So every finger is calibrated *as mounted* (`fsr-hand calibrate`), re-zeroed whenever the hand is open, and asked only for "contact / light / firm", not for precise newtons. The calibration procedure is in the RP2040 board README ([Calibration](../fsr_usb_rp2040/README.md#calibration)); it is the same for both boards.

**Alternatives considered:**

| Option | What it is | Why not (for now) |
|---|---|---|
| Barometric pressure chips in silicone | a MEMS barometer (the "TakkTile" idea) cast in rubber at each fingertip | Much better linearity and sensitivity, but each finger needs a tiny PCB, a 4-wire I²C bus through the moving finger, and a cast silicone tip. Much more work per finger. A good upgrade path once the FSRs show what we need. |
| Capacitive pads (FDC1004, SingleTact) | a capacitance-to-digital chip reading an electrode, or a ready-made capacitive force sensor | Needs shielded wiring and careful electrodes; reacts to wet surfaces, and raspberry juice is wet. Ready-made capacitive sensors cost far more than CHF 2 per finger. |
| Wrist load cell | one force/torque sensor between the arm and the hand | Adds mass and cost at the wrist, and cannot tell which finger touches. A one-axis cell only weighs the hand's payload. |
| Servo load feedback | the hand's Feetech SCS0009 servos report a load value | Free, and worth logging alongside, but it measures motor effort including friction in the finger linkage, not contact at the tip. |

## 3. The front end: 22 kΩ pull-down and 100 nF

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/fsr_signal_chain-dark.svg">
  <img src="media/fsr_signal_chain.svg" alt="One FSR channel: the FSR on the fingertip, a 2-wire cable, a 2-pin connector, the 22 kOhm pull-down and 100 nF capacitor to ground, and the ADC pin of the CH32X035; the FSR is fed from VDD, which is also the ADC reference.">
</picture>

Each finger is a voltage divider: the FSR from the 3.3 V rail to the ADC pin, and a 22 kΩ resistor from the pin to ground. The board reports

```
f = 65520 · 22 kΩ / (22 kΩ + R_FSR)        (0 = no touch, 65520 = FSR shorted)
```

**Ratiometric.** On the CH32X035 the ADC reference *is* VDD (there is no separate reference pin), and the FSRs hang from that same VDD. Supply tolerance and ripple therefore cancel out of `f`. The RP2040 board does the same with its filtered ADC_AVDD rail. ([evaluation §1, §4.2](ch32x035_evaluation.md#42-circuit-changes-item-by-item))

**Why 22 kΩ.** The output changes fastest where R_FSR ≈ R_pd. With the typical FSR 400 curve, 22 kΩ spreads the raspberry grip range (about 20–500 g) over most of the ADC span:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/fsr_force_curve-dark.svg">
  <img src="media/fsr_force_curve.svg" alt="Left: typical FSR 400 resistance against force on log axes, from about 180 kOhm at 26 g down to about 1.6 kOhm at 1.9 kg. Right: the resulting board output with a 22 kOhm pull-down, about 37 to 45 percent of full scale at 50 g, 56 to 59 percent at 100 g and 75 to 84 percent at 500 g.">
</picture>

The two curves are the two figures in Interlink's datasheet (the force–resistance graph, and the VOUT family converted back to resistance). They differ by up to about 1.8×, which is a fair picture of how much a "typical" curve is worth. The data and how it was digitized are in [`media/src/fsr400_data.py`](media/src/fsr400_data.py).

| R_FSR | 10 kΩ pull-down | **22 kΩ (fitted)** | 47 kΩ | 100 kΩ |
|---|---:|---:|---:|---:|
| 10 MΩ (no touch) | 65 | 144 | 307 | 649 |
| 100 kΩ | 5 956 | 11 815 | 20 949 | 32 760 |
| 10 kΩ | 32 760 | 45 045 | 54 025 | 59 564 |
| 1 kΩ | 59 564 | 62 671 | 64 155 | 64 871 |

- A larger pull-down (47 k, 100 k) is more sensitive to a light touch but saturates at a firm grip; a smaller one (10 k) does the opposite.
- The resistor is an **0603** part, so it can be swapped by hand after calibration if the mounted fingers sit at the wrong end of the curve. The rule of thumb, `R_pd ≈ √(R_light · R_firm)`, is built into `fsr_hand.calib.best_pulldown()`.

**Why 100 nF.** With the FSR open, 22 kΩ × 100 nF = 2.2 ms, a low-pass corner of about 72 Hz (faster when pressed). That is plenty for fingertip forces sampled at 200 Hz, and it removes servo PWM noise picked up on the finger wires. The capacitor also supplies the charge for the ADC's 21 pF sampling capacitor, so the high source impedance costs less than 1 LSB ([evaluation §4.2](ch32x035_evaluation.md#42-circuit-changes-item-by-item)).

**Considered and left out:**

- **An op-amp per channel:** the ADC already has headroom (16× oversampling of a 12-bit converter), and the FSR itself is the limit: ±6 % part to part within a batch (datasheet), and about ±6 % to ±50 % force accuracy depending on the mechanics (Integration Guide §7). An amplifier would not improve either.
- **A 220 Ω series resistor in each 3.3 V line:** it would stop a shorted FSR cable from pulling the whole 3.3 V rail down. Evaluation §4.2 lists it as optional hardening; it adds one Basic BOM line and is absorbed by calibration.
- **The RP2040 board's 33 Ω supply filter:** the CH32 has a single VDD pin that is also the reference, and a shared filter resistor would make one finger's reading depend on the others.

## 4. The microcontroller: from ESP32 to CH32X035

The requirements were: four ADC channels at about 200 Hz, USB to a Linux PC, every part assembled by JLCPCB, flashing over USB with **no programmer ever**, and the lowest cost per order of 2 (sometimes 5) boards over several iterations.

| Step | Chip | Outcome |
|---|---|---|
| 1 | ESP32 | **Rejected as overkill.** Wi-Fi and Bluetooth are not needed on a wrist board with a USB cable anyway; the module is large and costs about $3; the ESP32 ADC is nonlinear and only accurate up to about 2.45 V, which would also force a different divider. |
| 2 | RP2040 | **Designed first, finished, kept as the alternative.** Raspberry Pi's minimal design, drag-and-drop UF2 flashing, and a firmware fully tested in the [rp2040js](https://github.com/wokwi/rp2040js) emulator (36 checks). But it needs a QFN-56 (possible X-ray fee), a 12 MHz crystal and a 16 MB flash chip: 45 parts and 3 Extended fees. See [`../fsr_usb_rp2040/`](../fsr_usb_rp2040/README.md). |
| 3 | STM32F072 / F042 | **Considered.** Crystal-less USB (HSI48 locked to USB by the CRS) and a ROM DFU bootloader, but the chip costs $1.79–2.77, and the F042's firmware cannot jump into its bootloader, so every F042 update needs the BOOT0 button. |
| 4 | **CH32X035F7P6** | **Chosen.** TSSOP-20 (leaded, no X-ray), internal 48 MHz oscillator, USB device with internal pull-up, factory ROM USB bootloader, 12-bit ADC. **$0.505** at JLC (C56121189). Fewer parts than any alternative: no crystal, no flash chip. |

**Cost per JLCPCB order**, same board with each chip ([comparison §1–2](mcu_simulator_comparison.md#1-short-answers); solder-pad version, without the optional $0.45 placement check):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/cost_per_order-dark.svg">
  <img src="media/cost_per_order.svg" alt="Bar chart of the cost per JLCPCB order. CH32X035F7P6: 22.45 dollars for 2 boards and 24.81 for 5. STM32F042F6P6: 25.01 to 25.43 and 31.20 to 31.66. STM32F072C8T6: 27.08 to 27.50 and 36.45 to 36.88. RP2040 cheapest variant: 29.25 and 34.32, or 32.53 and 42.52 if X-rayed. RP2040 rev 1.0: 34.58 and 45.61, or 37.86 and 53.81 if X-rayed.">
</picture>

| Board | 2 boards | 5 boards | Program: 4 × 2 + 1 × 5 boards |
|---|---:|---:|---:|
| **CH32X035F7P6** | **$22.45** | **$24.81** | **$114.61** |
| STM32F042F6P6 (TSSOP-20) | $25.01–25.43 | $31.20–31.66 | +$16.6 to +$18.8 |
| STM32F072C8T6 (LQFP-48) | $27.08–27.50 | $36.45–36.88 | +$30.2 to +$32.3 |
| RP2040, cheapest variant (out-of-spec crystal, other flash) | $29.25 (X-ray $32.53) | $34.32 (X-ray $42.52) | +$36.7 (X-ray +$58.0) |
| RP2040 rev 1.0, as designed | $34.58 (X-ray $37.86) | $45.61 (X-ray $53.81) | +$69.3 (X-ray +$90.6) |

- Every CH32 and STM32 option pays the same fixed **$17.85** per order (PCB, setup, stencil, 2 Extended fees for the MCU and the USB-C). The RP2040 rows pay a third Extended fee ($3.07: rev 1.0 for the crystal, the cheapest variant for its flash chip) plus a possible X-ray fee. Beyond that, the difference is the chip price times the number of boards, plus crystals, flash and joints.
- The evaluation report's own BOM gives $22.44 / $24.68 for the CH32 board, or **$22.89 / $25.13** with the placement check ([evaluation §5.2](ch32x035_evaluation.md#52-cost-fees-jlc-pcb-assembly-cost-page-updated-oct-22-2026)). The small difference at 5 boards comes from slightly different passive parts in the independent cost scripts.
- STM32 ranges are the spread of three independently written cost scripts. The RP2040 X-ray fee depends on JLC's quote (its parts API says no X-ray, its fee page says QFN parts are X-rayed).
- The program column comes from [comparison §5](mcu_simulator_comparison.md#5-recommendation-stay-with-the-ch32x035f7p6). That report does not list the F072C8T6 program, so its row is computed here from the per-order deltas: 4 × ($4.63 to $5.05) + ($11.64 to $12.07).
- The per-finger connectors (section 5) add the same amount to every row.

**The simulator question.** The RP2040 has a free, proven emulator that runs our exact firmware; the CH32 has no ready-made emulator that covers its USB. The comparison found **no chip about as cheap as the CH32 with a full simulator**: RP2040 + rp2040js is the only full one (+$6.80 to +$15 per 2-board order), and STM32F042 + Renode is plausible but unproven (+$2.6 to +$3.0). We stayed with the CH32 because a firmware bug never costs a board here: the ROM bootloader cannot be erased by user code, so BOOT + re-plug always recovers, and board iterations are driven by hardware problems that no simulator would catch ([comparison §5](mcu_simulator_comparison.md#5-recommendation-stay-with-the-ch32x035f7p6)). How the CH32 firmware is tested is described in the board's firmware folder.

**The CH32's caveats** ([evaluation §1, §6](ch32x035_evaluation.md#6-risks-ranked)):

- **No crystal.** USB and all timers run from the internal 48 MHz RC oscillator: ±0.8 % typical, −1.7/+1.6 % worst case at 0–70 °C. USB works this way on every WCH reference board. Device timestamps get a scale error of up to about 2 %, which the host's clock sync fits out: `fsr_hand` allows at least 3 % drift for this board, or twice the clock tolerance the firmware announces in `INFO` if that is larger, at most 5 % (3.4 % with the firmware's announced ±1.7 %).
- **Thin stock.** 748 pieces at JLC/LCSC on 2026-11-30, for a part listed in September 2026. Pre-ordering 10–23 chips into the JLC parts library (about $4–9) is cheap insurance.
- **Young firmware stack.** TinyUSB's CH32X035 port was merged in September 2026 and is not in a release yet; the firmware pins a commit.
- **ADC lot erratum.** ADC channels 3, 7 and 11 do not work on some lots, so the FSRs sit on A0, A1, A4 and A5.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/ch32x035f7p6_pinout-dark.svg">
  <img src="media/ch32x035f7p6_pinout.svg" alt="CH32X035F7P6 TSSOP-20 pinout with the board's pin use: FSR F1 to F4 on PA0, PA1, PA4 and PA5; USB D- and D+ on pins 17 and 18, with the BOOT button feeding D+; VDD on pin 16 and GND on pin 15; status LED on PB12; a pull-up only on PC3; test pads on PA2, PA3, PC18 and PC19; and warning marks on PC1, PA3, PA7 and PC3.">
</picture>

## 5. FSR connectors instead of solder pads

The RP2040 board had plated solder pads for the FSR wires. The CH32 board has **one small 2-pin wire-to-board connector per finger** instead. You buy pre-crimped cables (a housing on one end, free wire ends on the other), solder or crimp the free ends to the FSR tail once, and plug the housing into the board. A sensor can then be swapped without a soldering iron near the board, and the board can be much smaller because there is no wire-soldering area.

What mattered in choosing the connector family:

| Criterion | Why it matters here |
|---|---|
| **Positive latch** | The hand vibrates (servos) and moves fast; a friction-fit plug can walk out. |
| **Small footprint** | Four connectors on a board that should be as compact as possible. |
| **Cheap pre-crimped cables** | The user does not crimp: 2-pin cables with one housing must be easy to buy in lengths of 20–30 cm (the cut lengths are 205–280 mm). |
| **JLC stock and class** | JLC's Basic and Preferred libraries contain no connector at all ([evaluation §5.1](ch32x035_evaluation.md#51-bom-sketch-12-lines-25-placements-93-solder-joints-per-board)), so this is one more **Extended fee ($3.07 per order)**. One family for all four channels keeps it to one fee. |
| **Entry direction** | Top entry (vertical) or side entry (horizontal) decides where the cables leave the board, which must suit the mount (cables toward the fingers, USB toward the arm). |

| Family | Pitch | Lock | Verdict |
|---|---|---|---|
| **JST GH** and compatibles | 1.25 mm | positive latch | **Chosen**: latching, small, the drone-industry standard (Pixhawk), so pre-crimped 2-pin cables are everywhere, and the 26–28 AWG leads are sturdy enough to solder to the FSR tabs. GH-compatible parts are in JLC's Extended library at about $0.04 each with thousands in stock. |
| JST SH and compatibles | 1.0 mm | friction fit only | Smallest, and pre-crimped cables are common (Qwiic/STEMMA QT use 4-pin), but there is no latch. |
| JST PH / ZH | 2.0 / 1.5 mm | friction lock | Larger, and weaker retention than GH. |
| 2.54 mm header + Dupont | 2.54 mm | none | Large and loose; fine on a bench, not on a moving hand. |

**Side entry, not top entry.** A vertical (top-entry) plug plus its cable bend needs about 15 mm above the board, next to the hand-eye camera's lower field of view, where it would also catch canes. Side-entry (right-angle) connectors keep the plugs and cables flat, within about 6 mm of the board, and let each cable leave toward its finger: **F1 thumb and F2 index on the left edge, F3 middle and F4 ring on the right edge** ([mounting spec §4–5](../fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md#4-cables)). Genuine JST SM02B-GHS-TB is almost out of stock at JLC (4 pieces on 2026-11-30), so the board uses a GH-compatible part: the schematic uses the Hong Cheng **HC-GH1.25-2PWT (LCSC C53151897)**, Extended, $0.042, 8,091 in stock on 2026-11-30, with the pin nearer the board's middle at 3.3 V and the other pin at the ADC input (J1, J3: pin 1 = 3.3 V; J2, J4: pin 2 = 3.3 V; marked `+` on the board). The FSR has no polarity, so this only matters when probing. The other candidates and their stock are in the mounting spec; the final part and pinout are in the board README ([`../fsr_usb_ch32x035/README.md`](../fsr_usb_ch32x035/README.md)).

The cables: pre-crimped GH 2-pin single-ended cables, 300 mm, cut to length per finger. Beware of cables sold as "Micro JST 1.25 mm", which are usually Molex PicoBlade and do not mate with GH. How to make and route them: [`fsr_wiring.md`](fsr_wiring.md).

**Cost:** the same for every MCU option: one more Extended fee ($3.07), four connectors per board, and 16 more solder joints per board (2 signal pads and 2 mounting pads per connector). With C53151897 (minimum 5 pieces, 1 spare, $0.0424) and JLC's $0.0016 per joint, that is **+$3.50 for 2 boards** (3.07 + 9 × 0.0424 + 32 × 0.0016) and **+$4.09 for 5 boards** (3.07 + 21 × 0.0424 + 80 × 0.0016).
Checked against the board README's BOM and cost table (2026-12-01): the same part, unit price and quantities. Its total for the finished design, **$26.05 / $28.82**, is $3.61 / $4.14 above the evaluation's solder-pad estimate; the connectors account for all but $0.11 / $0.05 of that ([board README, Cost](../fsr_usb_ch32x035/README.md#cost)). No JLC quote exists yet: the first order will confirm the figures.

## 6. USB-C, ESD and power

**USB-C receptacle: ShouHan TYPE-C 16PIN 2MD(073), LCSC C2765186, $0.07.** JLC has no Basic or Preferred USB-C connector, so the cheapest Extended one that JLC places by machine wins. It is SMD; the cable is zip-tied to the arm, so the connector does not carry the cable's weight. On the RP2040 board the four shell legs are soldered by "pin-in-paste" in the same reflow ([RP2040 README](../fsr_usb_rp2040/README.md#circuit-and-why-it-is-built-this-way)); the CH32 board keeps the same connector.

- **CC1 and CC2 each get their own 5.1 kΩ to GND.** Mandatory: the CH32X035 has no internal Rd, and without them a USB-C-to-C cable delivers no power ([evaluation §4.2, risk B1](ch32x035_evaluation.md#6-risks-ranked)).
- **D+/D− go straight to the chip**, no series resistors, no crystal; the internal 1.5 kΩ pull-up is enabled by the firmware. Full-speed USB over a pair of about 12 mm is electrically short, so the trace impedance is not critical.

**ESD: SRV05-4 (C7420376), a JLC "Preferred" part, so no Extended fee.** It clamps D+, D− and VBUS right behind the connector. WCH's own boards use a CH412K; the SRV05-4 is the part already proven in this project's RP2040 layout.

**3.3 V: XC6206P332MR-G (C5446, Basic), 10 µF in and out, plus 100 nF at the VDD pin.**

- The chip *could* run directly from 5 V, but VBUS (4.4–5.25 V) sits close to its 5.3 V USB limit, 3.3 V is WCH's default USB PHY mode, and a regulated rail is a better ADC reference.
- The XC6206's ±2 % tolerance keeps VDD ≥ 3.23 V. The ADC clock is set to 48/8 = 6 MHz, which is valid at any VDD.
- The load is tiny: the MCU, two LEDs at about 1.3 mA each, and the FSRs (under 1 mA all pressed).

**Buttons and LEDs.** A BOOT button (TS-1187A, Basic) pulls D+ to 3.3 V through 5.1 kΩ (the same value as the CC resistors, so no new BOM line); the ROM bootloader samples D+ at power-up. There is **no RESET button**: the bootloader is entered only at power-up or by a software reset, so re-plugging (or the `REBOOT` command) is the reset. A power LED and a status LED on PB12, both the cheapest Basic red LED.

## 7. JLCPCB Economic assembly and tooling holes

- **Economic PCBA** has the lowest setup fee ($8.18 instead of $25.56 for Standard) and covers everything on this board: one side, leaded packages, no BGA. Every part is placed by JLC; the only thing you do by hand is make the four FSR cables.
- **Top side only**, so there is one stencil and one reflow.
- **Tooling holes: 3 × 1.152 mm non-plated holes**, generated from JLC's help page *How to add tooling holes for PCB assembly order* (mask opening 1.448 mm, copper kept away). Economic assembly needs tooling holes; with our own holes in the design, choose **"Added by Customer"** when ordering, otherwise JLC adds holes wherever it likes.
- **No X-ray fee:** TSSOP-20, SOT-23 and the USB-C all have visible leads (JLC's API: `xrayFlag = false`).
- **First order:** buy the $0.45 "confirm parts placement" check. The CH32's JLC footprint needs a +270° rotation in the CPL. That value is derived from the EasyEDA footprint and must be confirmed by the board's CPL check (`hardware/scripts/generator/cpl_check.py`) before ordering; no real JLC order has confirmed it yet.
- **Orders of 5 are the better deal** unless the boards are throw-away: the fixed cost is about $21 per order with the connector fee (2.00 + 8.18 + 1.53 + 3 × 3.07 = $20.92), so 3 more assembled boards cost only about $3 (about $2.30 for the chip and passives, $0.60 for the connectors).

## 8. No programmer, ever

The CH32X035 has a factory **ROM USB bootloader** (USB ID `4348:55e0` or `1a86:55e0`) that runs at every power-up and that neither user code nor USB flashing can erase ([evaluation §3](ch32x035_evaluation.md#3-flashing-story-exact)).

- **First flash of a new board:** start `fsr-hand flash` (it waits for the bootloader), then hold BOOT while plugging the board in. A factory chip that arrives read-protected is unprotected over USB (this erases it) and needs one more re-plug.
- **Updates:** `fsr-hand flash` sends `BOOT` to the running firmware, which jumps into the ROM bootloader. No button, no unplugging.
- **Recovery from any firmware:** hold BOOT and re-plug. The ROM checks D+ before any user code runs.
- **What could break this, and is avoided in firmware:** writing option bytes (for example enabling the watchdog permanently), driving PC10/PC11 (bonded to the USB pins), or loading PC3 (it can be the reset pin).
- **Fallback tool:** [`wchisp`](https://github.com/ch32-rs/wchisp). The SDI debug pins (PC18/PC19) are on test pads, but a WCH-Link programmer is never needed.

The step-by-step flow is drawn in the [hardware README](../README.md#4-flash-the-firmware).

## 9. Mounting on the hand

The board lies flat on the **back of the hand**, on a 3D-printed "dorsal saddle" ([mounting spec](../fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md), [sketch](../fsr_usb_ch32x035/mechanical/mounting_sketch.svg)):

- **Firm, with screws, no tape:** the saddle replaces the four existing top-shell screws of the Amazing Hand (longer M2.5 screws into the same rigid PLA parts, no new holes), and the board is held by 3 × M2 screws into brass heat-set inserts.
- **Short cables that do not snag:** the back of the hand is outside the grasp zone, and the FSR cables run along the backs of the fingers, 205–280 mm each, with slack loops over the joints.
- **USB toward the arm:** the USB-C is on the rear edge; the cable is tied to the saddle and crosses the wrist-roll joint in a service loop.
- **BOOT reachable:** the button and the status LED are on the top side, pressed and seen from above with the board mounted.
- **Room for a hand-eye camera:** the saddle has a front pad with two M3 inserts for a 32 × 32 mm UVC camera over the knuckles, on a 25° bracket (looks ahead, for the approach) or a 45° bracket (watches the fingers close). The board and its cables stay out of the camera's box and field of view. (The Amazing Hand replaces the SO-101 gripper, so the standard SO-101 wrist-camera mount is gone; the saddle provides the new interface.)
- **Compact board:** 24 × 32 mm, all parts on top, at most 5 mm tall, so it adds about 4 g, plus about 22 g for the PETG saddle and 6 g for a camera bracket.

<p align="center"><img src="media/mechanical/mount_exploded.png" width="70%" alt="Exploded render: the Amazing Hand, the printed saddle with its heat-set inserts and the four shell screws, the board with three M2 screws, the camera bracket with two M3 screws and the camera module with four M2 screws."></p>
<p align="center"><sub>Render, not a photo (nothing is printed yet): the mount, exploded. Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. More views and the printable files: <a href="../fsr_usb_ch32x035/README.md#mounting-on-the-hand">board README, Mounting on the hand</a>.</sub></p>

## Sources

- Interlink Electronics, FSR 400 Series Data Sheet, PDS-10004-C, and FSR Integration Guide: https://www.interlinkelectronics.com/fsr-400-short, https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf
- WCH CH32X035 datasheet V2.3 and reference manual V2.0: https://www.wch-ic.com/download/file?id=381, https://www.wch-ic.com/download/file?id=382
- JLCPCB: [PCB assembly price](https://jlcpcb.com/help/article/pcb-assembly-price), [assembly capabilities](https://jlcpcb.com/capabilities/pcb-assembly-capabilities), part pages for [C56121189](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035F7P6/C56121189) and C2765186
- Pollen Robotics, Amazing Hand: https://github.com/pollen-robotics/AmazingHand
- This project: [`ch32x035_evaluation.md`](ch32x035_evaluation.md), [`mcu_simulator_comparison.md`](mcu_simulator_comparison.md), [`../fsr_usb_rp2040/README.md`](../fsr_usb_rp2040/README.md)
