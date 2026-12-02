# FSR Wiring Guide: From the Fingertip to the Board

This guide covers the only hand-assembly step on the hand sensor harness: connecting the four **FSR400B Short Tail** force sensors to the [`fsr_usb_stm32g431`](../fsr_usb_stm32g431/README.md) (Rev-B2) dorsal sensor PCB. Each sensor uses a pre-crimped 2-wire **JST GH 1.25 mm** latching cable — one end clicks straight into `J1–J4` on the board, and you attach the free end to the sensor tail once (zero-heat Dupont plug-in recommended; see [`SHOPPING_LIST.md` §3](../SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely)).

<p align="center">
  <img src="../fsr_usb_stm32g431/media/3d.png" width="46%" alt="3D render of the 28x34 mm STM32G431 Rev-B2 sensor board showing side-entry JST GH 1.25 mm connectors J1-J4 and rear USB-C J5.">
  <img src="../mechanical/hand_saddle/media/saddle_closeup.png" width="49%" alt="Close-up Blender render of the STM32G431 Rev-B2 board seated on the PETG dorsal saddle with the four GH1.25 plugs seated in the widened side grooves and strain-relieved with zip ties.">
</p>
<p align="center"><sub><b>Renders, not photos:</b> Side-entry JST GH 1.25 mm connectors <code>J1–J4</code> on the <code>STM32G431</code> Rev-B2 board (left, KiCad) and cable grooves + zip-tie anchors on the dorsal saddle (right, Blender; Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).</sub></p>

---

## What You Need

| Item | Notes |
|---|---|
| 4 × `FSR400B` Short Tail (+ spares) | 4 mounted on fingertips, 2 spares |
| 5+ × pre-crimped **JST GH 1.25 mm** 2-pin cables, single-ended, `300 mm`, `28 AWG`, **with top locking latch** | Mates with `HC-GH1.25-2PWT` (`J1–J4`). **Do NOT buy `MX1.25` / "Micro JST 1.25 mm" (Molex PicoBlade)** — it has no latch and will not fit! See [`SHOPPING_LIST.md` §1.1](../SHOPPING_LIST.md#11-pre-wired-jst-gh-125-mm-2-pin-cables). |
| `2.54 mm` female Dupont pigtails *(Recommended Method 1)* | Zero-heat plug-in onto crimped FSR pins — zero melt risk and 30-second sensor swaps ([no-melt guide](../SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely)) |
| Plain (NON-adhesive) heat-shrink tubing | `Ø 1.5 mm` for individual pins/wires, `Ø 3.5–4.0 mm` over-sleeve. Never use adhesive-lined tubing at the tail edge (blocks the air vent). |
| Kapton tape & thin `≤ 0.1 mm` non-foam double-sided film tape + `Ø 8 mm` rigid backing discs | Mounts the FSR flat on the soft TPU fingertip shell |
| `2.5 mm` zip ties (or thin waxed lacing cord) | Anchors cables on saddle and phalanges; never use super glue on TPU or near PET sensors |
| Multimeter | Verifies `> 1 MΩ` untouched and smooth drop to a few `kΩ` when pressed before plugging into the PCB |

Not needed: a JST crimping tool (the board end comes factory-crimped).

---

## 1. Check Your Sensor's Tail First

The Interlink FSR 400 Short Tail is `15.8 mm` long (`Ø 7.6 mm` head, `Ø 5.6 mm` active area, `6.35 mm` tail; [datasheet](https://www.interlinkelectronics.com/fsr-400-short)). Check the tail termination before connecting:

| Tail termination | Recommended method |
|---|---|
| **Two crimped `2.54 mm` metal pins/tabs** *(standard `FSR400B Short Tail`)* | **Method 1 (zero heat, recommended):** slide on a `2.54 mm` female Dupont pigtail spliced to the GH1.25 cable away from the sensor ([step-by-step in Shopping List §3](../SHOPPING_LIST.md#method-1-recommended-zero-heat-plug-in-using-254-mm-female-dupont-contacts)). Or **Method 2:** heat-sinked `1–2 s` low-temp `Sn42/Bi58` (`138 °C`) / leaded `Sn63/Pb37` (`183 °C`) soldering on the outer pin tip only ([Shopping List §3](../SHOPPING_LIST.md#method-2-slimmest--permanent-quick-heat-sinked-soldering-onto-the-crimped-metal-pins)). |
| **Bare PET tail** (printed silver ink, no metal pins) | **Never touch an iron to bare PET!** Use an Amphenol FCI 2-pin `2.54 mm` "Clincher" crimp connector or silver-filled conductive epoxy ([Shopping List §3](../SHOPPING_LIST.md#method-3-fallback-only-if-sensors-arrive-with-bare-pet-tails--no-metal-pins)). |

FSRs have **no polarity**: either wire can connect to either pin.

---

## 2. Prepare & Twist the Cables (**Mandatory `1 turn/cm`**)

1. Test-fit each JST GH plug into `J1–J4` once so you feel the top latch click and release (always press the latch; never pull the wires).
2. Cut to length from the connector face to the fingertip joint (verified against [`mechanical/hand_saddle/checks/fit_report.md`](../mechanical/hand_saddle/checks/fit_report.md) §9, including `41.3 mm` MCP+PIP joint-flex allowance + `15 mm` margin; do final trim with each finger **fully closed**):

   | Channel | Finger | Board edge (top view) | Cut length |
   |---|---|---|---:|
   | `F1` (`J1`) | Thumb | Left, rear | **`280 mm`** |
   | `F2` (`J2`) | Index | Left, front | **`205 mm`** |
   | `F3` (`J3`) | Middle | Right, front | **`210 mm`** |
   | `F4` (`J4`) | Ring | Right, rear | **`205 mm`** |

3. **Twist every pair at `~1 turn/cm` along its entire length:** 3D PEEC/MoM + `ngspice-47` co-simulation ([`sim/em_spice/`](../fsr_usb_stm32g431/sim/em_spice/README.md)) proved that twisting `28 AWG` pairs `1 turn/cm` cuts coplanar `SCS0009` servo PWM & brush-arc magnetic pickup by **`-40.3 to -42.2 dB`** (`M_eff: 49.5 → 0.39 nH`), eliminating false contact alarms (`14.1% → 0.00%`).
4. Label each plug (`F1`–`F4`) with a small tape flag.

---

## 3. Mount the Sensor & Route Along the Fingers

The `28.0 × 34.0 mm` `STM32G431` Rev-B2 board sits flat on the PETG dorsal saddle ([`mechanical/hand_saddle/README.md`](../mechanical/hand_saddle/README.md)), with **`F1` (Thumb) & `F2` (Index) on the left edge** and **`F3` (Middle) & `F4` (Ring) on the right edge**.

<p align="center">
  <img src="../mechanical/hand_saddle/media/saddle_hero.png" width="52%" alt="Full Amazing Hand on SO-101 wrist showing dorsal saddle, STM32G431 Rev-B2 board, color-coded twisted FSR cables routed dorsally along all four fingers, USB-C cable anchored at the rear, and 25 degree hand-eye camera bracket.">
</p>
<p align="center"><sub><b>Render, not a photo:</b> Complete dorsal cable routing on the updated <code>28 × 34 mm</code> saddle (Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>; SO-101 wrist Apache-2.0).</sub></p>

### On the Fingertip
- Stick a rigid **`Ø 8 mm` flat backing disc** (`0.5–1 mm` PET/PLA) onto the palmar pad of the soft TPU fingertip shell (~`11 mm` from tip), then mount the FSR flat on the disc with thin `≤ 0.1 mm` non-foam double-sided tape (no trapped grit or air bubbles).
- Keep the tail bend radius **≥ 2.5 mm**; never crease the tail or seal the tail's end air vent.
- Place the wire/Dupont joint on the **dorsal or lateral side of the distal phalanx**, never on the palmar grasping face.

### Strain Relief & Knuckle Slack Loops
- **Right behind the sensor joint:** Secure the wire to the distal phalanx with a `2.5 mm` zip tie so finger flex never pulls the pins.
- **On each phalanx:** Anchor at the rigid mid-point of the proximal (~`30 mm` from knuckle) and distal (~`70 mm`) phalanges — never tie across a joint.
- **Flat-folded knuckle loops:** Leave **`≥ 22 mm` slack over the MCP knuckle** and **`≥ 20 mm` over the PIP middle joint**. **Lay the MCP knuckle loop flat** (as a ~`7 mm` wide U on the proximal phalanx) so it stays out of the hand-eye camera's field of view and doesn't snag on raspberry canes.
- **At the saddle (`J1–J4` & `USB_ANCHOR`):** Press each cable into its widened saddle groove and tie at each saddle anchor (`F1` runs down the left thumb U-channel arm with two arm ties). **Always zip-tie the shielded USB-C cable into the rear `USB_ANCHOR` slot** — FEA proved this cuts `15 N` cable-peel PCB strain **`8.3×`** (`742 → 89 µε`, [`sim/mech_crash/`](../fsr_usb_stm32g431/sim/mech_crash/README.md)).
- Keep the dorsal top of **`MK1` (`ZTS6216` acoustic port)** and **`SW1` (`BOOT` button)** completely clear of loose wires.

---

## 4. Electrical Protection & Safety (Rev-B2 Tier 4)

Unlike unprotected 3.3 V sensor boards, Rev-B2 includes per-finger **`220 Ω` (`R11–R14`, 0603) `+3V3` short-circuit limiters** on every channel:
- A pinched wire-to-GND short (`Mode B`) is instantaneously capped at **`15.0 mA` / `49.3 mW`** (`< 100 mW` resistor rating, **zero USB brownout** and `0.005%` crosstalk on healthy fingers).
- A pinched wire-to-wire short (`Mode A`, `Fn_V33 ↔ Fn_IN`) reads **`> 64,000` scaled counts (`> 4000 / 4095` 12-bit)** so firmware flags `FAULT_FSR_SHORT` immediately.
- Still insulate every joint cleanly with plain heat-shrink or Kapton tape so exposed pins never short during harvesting!

---

## 5. Bench Check & Calibration

**Before plugging into the PCB** (multimeter across the two GH plug contacts):
- Untouched: **`> 1 MΩ`** (`OL` on most meters).
- Light fingertip press: drops smoothly to a few `kΩ`; zero erratic jumps while wiggling the cable.

**Live check with `fsr-hand` ([`host/README.md`](../host/README.md)):**

```bash
fsr-hand list
fsr-hand stream --units kohm          # press F1 thumb -> F2 index -> F3 middle -> F4 ring
fsr-hand plot                         # watch all 4 channels simultaneously
```

1. **Mapping:** Verify only the pressed finger responds (`F1` thumb, `F2` index, `F3` middle, `F4` ring).
2. **Expected counts** (`22 kΩ` pull-down curve in [`decisions.md`](decisions.md#2-fingertip-touch-fsr400b--22-kω--100-nf--220-ω-limiters)): untouched ~`0–1,500`, `50 g` light touch ~`24,000–29,000`, `500 g` firm press ~`49,000–55,000`.
3. **Full-range flex check:** Open, close, and abduct all four fingers with zero fingertip touch — readings must stay flat (a rise means the cable is pulling tight across a joint).
4. **Calibrate each finger as mounted:** `fsr-hand calibrate --channel 1 --out cal.json`, then `--channel 2 --update`, etc. ([`host/README.md#calibration`](../host/README.md#calibration)).

### Quick Troubleshooting

| Symptom | Likely cause |
|---|---|
| Channel stays near `0` when pressed | Open joint, unlatched GH plug, or `Fn_V33 ↔ GND` pinched short (Mode B — inspect insulation; board stays online) |
| Channel reads `> 64,000` continuously | Wire-to-wire short (`Mode A`) / solder bridge across tabs, or damaged sensor |
| High reading with nothing touching | Curved-shell preload, air bubble/grit under sensor, or cable pulling tail |
| Reading shifts when flexing finger | Insufficient knuckle/PIP slack loop or zip tie placed across a joint |
| Noisy readings | Untwisted wire pair (twist `1 turn/cm`) or loose Dupont barrel contact |

---

## Sources
- Interlink Electronics, FSR 400 Series Data Sheet (`PDS-10004-C`): https://www.interlinkelectronics.com/fsr-400-short
- Interlink Electronics, FSR Integration Guide (§9 Do's & Don'ts): https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf
- SparkFun Force Sensitive Resistor Hookup Guide: https://learn.sparkfun.com/tutorials/force-sensitive-resistor-hookup-guide
