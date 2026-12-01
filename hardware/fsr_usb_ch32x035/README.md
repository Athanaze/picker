# FSR-USB-CH32X035: fingertip-sensor USB board

Four FSR fingertip sensors to USB for the picker robot hand. A 24 × 32 mm board with the WCH **CH32X035F7P6** microcontroller, assembled completely by JLCPCB, flashed over USB without a programmer, and screwed onto the back of the Pollen [Amazing Hand](https://github.com/pollen-robotics/AmazingHand), with room left for a hand-eye camera.

<p align="center">
  <img src="../docs/media/board/board_hero.png" width="48%" alt="3D render of the assembled board: the CH32X035F7P6 in the middle, the BOOT button below it, the USB-C receptacle at the rear edge, and two white side-entry JST GH connectors on each side edge.">
  <img src="../docs/media/mechanical/mount_hero.png" width="48%" alt="Render of the board on its orange printed saddle on the back of the Amazing Hand, the four FSR cables running in grooves to the fingers, the USB cable leaving towards the SO-101 wrist, and a 32 mm camera on a bracket over the knuckles.">
</p>
<p align="center"><sub><b>Renders, not photos</b>: no board has been built yet. Left: KiCad raytracer. Right: Blender; Amazing Hand CAD by Pollen Robotics (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>), SO-101 wrist from the SO-ARM100 URDF (Apache-2.0), generic 32 mm camera.</sub></p>

| | |
|---|---|
| **Status** | Revision A is designed and passes every design check (ERC, DRC, netlist, CPL against JLC's footprints). The firmware passes its unit, pty and emulator tests. **Not ordered, built or printed yet.** |
| Microcontroller | WCH CH32X035F7P6: RISC-V, TSSOP-20, internal 48 MHz RC (no crystal), 12-bit ADC, ROM USB bootloader. $0.51. |
| Sensors | 4 × FSR400B, each on its own latching **JST GH 1.25 mm 2-pin** connector. Pre-crimped plug-in cables; the only soldering is at the sensor. |
| Output | USB-C, CDC serial (`/dev/ttyACM*`), 4 channels at 200 Hz (1–2000 Hz), 16× oversampled, the same protocol as the RP2040 board |
| Flashing | `fsr-hand flash` through the chip's ROM USB bootloader. BOOT button for the first flash and for recovery. Never a programmer. |
| Assembly | JLCPCB **Economic** PCBA, top side only, 30 parts, all placed by JLC |
| Cost per JLCPCB order | **$26.05 for 2 boards, $28.82 for 5** (JLC prices of 2026-11-30, before shipping and VAT; [details](#cost)) |
| On the hand | 3 × M2 screws onto a printed saddle, which the hand's own 4 top-shell screws hold; the hand-eye camera bracket bolts onto the same saddle |

**Contents:** [3D views](#the-board-in-3d) · [Hardware](#hardware) · [Schematic](#schematic) · [Pin map](#pin-map-the-firmware-depends-on-it) · [Connectors and cables](#fsr-connectors-and-cables) · [Mounting on the hand](#mounting-on-the-hand) · [Wiring the FSRs](#wiring-the-fsrs) · [Parts](#parts-we-chose-and-why) · [Cost](#cost) · [Ordering](#ordering-at-jlcpcb-step-by-step) · [Firmware and flashing](#firmware) · [Protocol](#protocol) · [Using it from the PC](#using-it-from-the-pc) · [Tests without hardware](#tests-without-hardware) · [Analog & ADC `ngspice` simulation](sim/README.md) · [Known limitations](#known-limitations-and-risks)

## The board in 3D

<p align="center">
  <img src="../docs/media/board/board_turntable.gif" width="560" alt="Turntable animation of the assembled board, seen from 32 degrees above, turning once: the USB-C receptacle, the four side-entry GH connectors with their openings facing outwards, the CH32X035 and the BOOT button.">
</p>
<p align="center"><sub>KiCad raytracer render, not a photo. Larger and smoother: <a href="../docs/media/board/board_turntable.mp4">MP4, 1280 × 960</a>.</sub></p>

**Look at it yourself, interactively:**

- **The assembled board with colours, in the browser:** [open `fsr_usb_ch32x035.step` in 3dviewer.net](https://3dviewer.net/#model=https://raw.githubusercontent.com/Athanaze/picker/main/hardware/fsr_usb_ch32x035/hardware/production/fsr_usb_ch32x035.step). 3dviewer.net is a third-party open-source viewer; it loads the 2.7 MB STEP file straight from this repository.
- **On GitHub:** [`board.stl`](../docs/media/board/board.stl) opens in GitHub's built-in 3D viewer (geometry only, 17 k triangles, millimetres, board frame of the [mounting interface](#mounting-interface-for-the-printed-saddle)). So do the printed parts in [`mechanical/`](mechanical/README.md#files).
- **Schematic and layout, zoomable, with net highlighting:** [open the KiCad project in KiCanvas](https://kicanvas.org/?repo=https://github.com/Athanaze/picker/tree/main/hardware/fsr_usb_ch32x035/hardware), a third-party browser viewer for KiCad files. Its parser (commit `b031159`, April 2026) reads both KiCad 10 files of this board, with warnings only for settings it does not draw (pad tenting, `in_pos_files` and the like). Its rendering was not checked from here.

<table>
  <tr>
    <th width="50%">Top</th>
    <th width="50%">Bottom, seen from below</th>
  </tr>
  <tr>
    <td align="center"><img src="../docs/media/board/board_top.png" width="300" alt="Top view of the board: CH32X035F7P6 at the top centre, BOOT button in the middle, USB-C at the bottom (rear) edge, J2 and J1 on the left edge labelled F2 and F1, J3 and J4 on the right edge labelled F3 and F4, a + next to each connector's 3.3 V pin, three M2 holes in three corners."></td>
    <td align="center"><img src="../docs/media/board/board_bottom.png" width="300" alt="Bottom view of the board: no parts; test pads 3V3, TX, RX, GND, DCK and DIO; the finger names F1 THUMB, F2 INDEX, F3 MIDDLE and F4 RING next to their connectors; picker FSR hand sensor rev A; github.com/Athanaze/picker."></td>
  </tr>
  <tr>
    <th>Side-entry FSR connectors and the USB-C</th>
    <th>CH32X035, BOOT button and ESD array</th>
  </tr>
  <tr>
    <td align="center"><img src="../docs/media/board/board_connectors.png" alt="Low view from the rear-right: the USB-C opening in front, and the openings of the two right-hand GH connectors facing outwards over the board edge."></td>
    <td align="center"><img src="../docs/media/board/board_closeup.png" alt="Close-up: the TSSOP-20 CH32X035F7P6 with its pin-1 dot, the 5.1 mm BOOT button, the SOT-23-6 SRV05-4 ESD array between the button and the USB-C, and the 0402 and 0603 passives around them."></td>
  </tr>
  <tr>
    <th colspan="2">Edges: rear (USB-C) above, left (F1 and F2 openings) below. The tallest parts are the GH connectors, 4.25 mm above the board.</th>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="../docs/media/board/board_edges.png" width="80%" alt="Two orthographic edge views. Rear edge: the USB-C receptacle in the middle between two GH connectors seen from behind. Left edge: the openings of the two left-hand GH connectors."></td>
  </tr>
</table>

<sub>All renders are made from the KiCad 10 project by [`docs/media/src/render_board.sh`](../docs/media/src/render_board.sh) (KiCad raytracer, board stack-up colours). JLC's green solder mask will look brighter.</sub>

<!-- BEGIN HARDWARE -->

## Hardware

| | |
|---|---|
| Board | **24.0 × 32.0 mm**, 2 layers, 1.6 mm FR-4, 1 oz copper, corner radius 0.8 mm. 3 × M2 holes with no copper within 2.8 mm, 3 × 1.152 mm JLC tooling holes in three corners. |
| Assembly | All **30 parts are SMD on the top side** (14 BOM lines, 107 solder joints): JLCPCB **Economic** PCBA. The USB-C shell legs are soldered in the same reflow (pin-in-paste). The only hand work is making the four FSR cables. |
| FSR connection | **One JST GH 1.25 mm, 2-pin, latching, side-entry connector per finger** (J1–J4, Hong Cheng HC-GH1.25-2PWT, a GH-compatible part). Plug-in pre-crimped cables, no soldering on the board. |
| Edges (top view) | **Rear** (bottom edge): USB-C, centred. **Left**: F1 thumb (rear), F2 index (front). **Right**: F3 middle (front), F4 ring (rear). **Front**: free, faces the fingers and the hand-eye camera. |
| Bottom side | Flat: no parts, only 6 test pads, tented vias and labels (finger names, test pads, board name, `github.com/Athanaze/picker`). It rests on the printed saddle. |
| Tallest part | GH connectors, 4.25 mm above the board. USB-C about 3.2 mm, everything else 1.5 mm or less. |
| Design files | `hardware/fsr_usb_ch32x035.kicad_pro` (KiCad 10). All symbols, footprints and 3D models are in `hardware/lib/`, so the project opens on any machine without setup. |
| Production files | `hardware/production/`: gerber zip, `bom_jlcpcb.csv`, `cpl_jlcpcb.csv`, the rotation table, ERC/DRC reports, the schematic PDF, and `fsr_usb_ch32x035.step` (the assembled board, for the mount design). |

### Schematic

<a href="../docs/media/board/schematic.svg"><img src="../docs/media/board/schematic.png" alt="Schematic: USB-C with CC pull-downs and SRV05-4 ESD; XC6206 3.3 V regulator with power LED; BOOT button pulling D+ high through 5.1 kOhm; CH32X035F7P6 with its 100 nF and 10 uF; four FSR channels, each a JST GH connector with 22 kOhm and 100 nF to ground; status LED on PB12; bottom test pads; holes."></a>

One A4 sheet. As vector graphics: [SVG](../docs/media/board/schematic.svg) (click the picture) or [PDF](hardware/production/fsr_usb_ch32x035_schematic.pdf); interactive: [KiCanvas](https://kicanvas.org/?repo=https://github.com/Athanaze/picker/tree/main/hardware/fsr_usb_ch32x035/hardware). The schematic is generated from the design table in `hardware/scripts/generator/design.py`, like the board (see [Editing the design](#editing-the-design)).

### Circuit, and why it is built this way

- **CH32X035F7P6** (U1, TSSOP-20). Chosen in [the evaluation](../docs/ch32x035_evaluation.md): ROM USB bootloader (no programmer, ever), USB without a crystal, 12-bit ADC, $0.51. No crystal and no flash chip on the board.
  - **FSR pins avoid the ADC lot erratum** (channels 3, 7, 11 do not work on some lots): F1–F4 use channels 0, 1, 4, 5.
  - **PC3 carries only a pull-up and a capacitor.** Depending on a factory option byte it is the reset pin; a 22 kΩ FSR pull-down there would hold the chip in reset.
  - PC10/PC11 are bonded to the USB pins inside this package: they are left alone (the firmware never drives them).
- **USB-C** (J5, SHOU HAN TYPE-C 16PIN 2MD(073), the same part and footprint as the RP2040 board).
  - **CC1 and CC2 each have their own 5.1 kΩ to GND** (R1, R2). The CH32X035 has no internal Rd; without them a C-to-C cable gives no power.
  - **D+/D− go straight to the chip**: no series resistors (the chip's USB PHY needs none), the 1.5 kΩ D+ pull-up is inside the chip.
  - **SRV05-4 ESD array** (D1) right behind the receptacle on D+, D− and VBUS. The pair runs straight between its two pad columns, so the clamps sit on the lines without stubs.
  - The pair is 0.2 mm wide with a 0.25 mm gap, 16–18 mm long (D− 16.0 mm, D+ 17.6 mm), all on the top layer, routed together under the BOOT button. Three bottom-layer runs cross under it: VBUS at the receptacle, F4 at a right angle, and the 3.3 V feed next to U1. Full-speed USB (12 Mbit/s, about 4 ns edges) over that length is electrically short, so neither the crossings nor the impedance matter (same reasoning as on the RP2040 board).
  - **Shell legs, pin-in-paste:** the four legs end inside their plated slots on a 1.6 mm board, so the slots get paste in the stencil and are soldered in the top-side reflow (see the order remark below).
- **BOOT button** (SW1, TS-1187A): 3.3 V → button → 5.1 kΩ (R3) → D+. The ROM bootloader samples D+ at power-up: hold BOOT while plugging in and the chip stays in its USB bootloader. Pressed, D+ sits at about 3.3 V × 15k / (15k + 5.1k) = 2.5 V against the host's 15 kΩ pull-down. R3's pad lies on the D+ trace right next to pin 18, so the open button adds no stub to the USB line.
- **No RESET button.** The bootloader only runs at power-up (or after a software reset from the firmware's `BOOT` command), so a reset button would not help: re-plugging is the reset.
- **3.3 V: XC6206P332MR-G** (U2, Basic), 200 mA, ±2 %, so VDD ≥ 3.23 V. Running the chip from 5 V would put VBUS close to its USB limit and give the ADC a worse reference.
  - C1 (10 µF) at its input and C2 (10 µF) at its output, both next to it in the rear-left corner.
  - **At the chip:** C3 (100 nF) sits right at VDD/GND (pins 16/15, 1.6 mm pad centre to pad centre), and C9 (10 µF) where 3.3 V enters the chip's area, about 9 mm of trace and two vias from pin 16 (C9 → via → bottom layer → via → C3 → pin 16): a layout compromise of the 24 × 32 mm, 2-layer board, harmless for a chip that draws a few tens of mA. The datasheet asks for 4.7 µF + 100 nF on VDD; the regulator is 25 mm away, so its own capacitor does not count for that. C9 is the same part as C1/C2, so it adds no BOM line.
- **FSR channels** (×4): the FSR sits between 3.3 V and the input; **22 kΩ 1 % (R7–R10) + 100 nF (C5–C8) to GND**, both 0603 and placed right behind each connector.
  - The output is `f/65520 = 22k / (22k + R_FSR)`. The CH32's ADC reference *is* VDD, and the FSRs are fed from that same VDD, so supply tolerance and ripple cancel out: the reading is ratiometric.
  - 22 kΩ × 100 nF is a low-pass of at least 72 Hz (2.2 ms with the FSR open). It removes servo noise picked up on the cables, and the 100 nF also supplies the charge for the ADC's sampling capacitor, so the high source impedance costs less than 1 LSB. Placing the capacitor at the connector stops noise and ESD from the cable before it crosses the board.
  - **The FSRs connect directly to the 3.3 V rail; there is no 33 Ω filter as on the RP2040 board.** On the RP2040 the 33 Ω + 4.7 µF filtered a separate ADC_AVDD pin. The CH32 has a single VDD pin that is both supply and ADC reference, so a resistor between it and the FSRs would make each reading depend on the current drawn by the other three fingers, and the reference would no longer be the voltage across the dividers. Directly connected, every divider sees exactly the reference voltage.
  - Consequence: a cable whose 3.3 V wire shorts to ground pulls the whole rail down (the board resets and USB drops until the short is gone; the regulator limits the current, nothing burns). Insulate the joints ([wiring guide](../docs/fsr_wiring.md)). A 220 Ω series resistor per channel would prevent this but was left out (see [decisions §3](../docs/decisions.md#3-the-front-end-22-kω-pull-down-and-100-nf)).
  - The 22 kΩ resistors are 0603 so they can be swapped by hand after calibration (other Basic values: 10 k C25804, 18 k C25810, 47 k C25819, 100 k C25803).
- **LEDs:** red KT-0603R (Basic) with 1 kΩ, about 1.3 mA each. D3 (status, PB12) is in the rear-left corner, where it is visible from above and from behind next to the USB plug ([mounting spec P10](mechanical/MOUNTING_SPEC.md#5-pcb-constraints-binding-for-the-pcb-designer)); D2 (power) is on the left edge between `F1` and `F2`.
- **Test pads** (bottom, not assembled): SDI debug `DIO`, `DCK`, `GND` in a column (TP1, TP2, TP6), UART2 `TX`, `RX` (TP3, TP4) for debug output or the ROM's UART bootloader, and `3V3` (TP5). Flashing never needs them.
- **Mounting holes: 3 × M2** (2.2 mm, non-plated) at **H1 (3.0, 29.0), H2 (21.0, 29.0), H3 (21.0, 3.0)** (mm from the rear-left corner, top view; [mounting spec P7](mechanical/MOUNTING_SPEC.md#5-pcb-constraints-binding-for-the-pcb-designer)). Each has **no copper of any net within 2.8 mm of its centre on either layer**, so an M2 screw head (Ø 4 mm), a washer (Ø 5 mm) or the brass insert in the saddle cannot touch GND or 3.3 V. The keep-out is part of the hole footprint.
- **Tooling holes: 3 × 1.152 mm** non-plated, mask opening 1.448 mm, no copper within 1.0 mm, **in three corners** (JLC's help page "How to add tooling holes for PCB assembly order": two or three holes "in opposite corners of the PCB and as far apart from one another as practical"; holes that do not follow this are not used and JLC drills its own): TH1 (1.3, 30.7) front-left, TH2 (22.7, 30.7) front-right, TH3 (22.7, 1.3) rear-right. TH1 and TH3 are the diagonal pair, 36.4 mm apart on a board whose diagonal is 40 mm. Each sits between an M2 hole and the board corner, inside the M2 hole's copper keep-out: 0.72 mm of laminate to both board edges and 0.73 mm to the M2 hole (JLC's minimum hole to hole is 0.45 mm). The fourth corner holds the status LED.
- **GND:** both layers are GND pours, tied together by 22 stitching vias, the USB shell legs and the via of every GND pad. The bottom carries the longer runs that have to cross (F1, F2, F4, the status LED line, VBUS and the 3.3 V feeds) and no parts.

### Pin map (the firmware depends on it)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/media/ch32x035f7p6_pinout-dark.svg">
  <img src="../docs/media/ch32x035f7p6_pinout.svg" alt="CH32X035F7P6 TSSOP-20 pinout with the board's pin use: FSR F1 to F4 on PA0, PA1, PA4 and PA5; USB D- and D+ on pins 17 and 18, with the BOOT button feeding D+; VDD on pin 16 and GND on pin 15; status LED on PB12; a pull-up only on PC3; test pads on PA2, PA3, PC18 and PC19; and warning marks on PC1, PA3, PA7 and PC3.">
</picture>

| Function | CH32X035F7P6 pin | On the board |
|---|---|---|
| FSR F1, F2, F3, F4 | PA0, PA1, PA4, PA5 (pins 6, 7, 10, 11) = ADC channels 0, 1, 4, 5 | J1 (thumb), J2 (index), J3 (middle), J4 (ring) |
| USB D−, D+ | PC16/UDM, PC17/UDP (pins 17, 18) | J5 (USB-C), via the SRV05-4 |
| BOOT | D+ (pin 18) pulled to 3.3 V through 5.1 kΩ (R3) while SW1 is pressed | SW1 `BOOT`, top side |
| Status LED | PB12 (pin 1), active high, 1 kΩ (R6) | D3, red, rear-left corner |
| Power LED | always on with 3.3 V, 1 kΩ (R5) | D2, red, left edge between the `F1` and `F2` labels |
| PC3 (pin 4) | 10 kΩ to 3.3 V (R4) + 100 nF (C4), nothing else: it may be the RST pin | — |
| SDI debug | PC18/DIO, PC19/DCK (pins 19, 20) | bottom pads `DIO`, `DCK`, `GND` (TP1, TP2, TP6) |
| UART2 | PA2/TX2, PA3/RX2 (pins 8, 9) | bottom pads `TX`, `RX` (TP3, TP4); `3V3` is TP5 |
| Spare | PA6, PA7, PB1, PC1, PC14/CC1, PC15/CC2 | not connected |

### FSR connectors and cables

**Which connector family** (JLC parts API, 2026-11-30; all connectors are Extended at JLC, so the four channels share one $3.07 fee only if they use one part):

| Family | Pitch | Holds the plug by | 2-pin SMD side-entry part at JLC | Stock | $ each | Height | Verdict |
|---|---|---|---|---:|---:|---:|---|
| **JST GH compatible** | 1.25 mm | **positive latch** | **Hong Cheng HC-GH1.25-2PWT, C53151897** | 8 091 | 0.042 | 4.25 mm | **chosen** |
| JST GH, genuine | 1.25 mm | positive latch | JST SM02B-GHS-TB(LF)(SN), C189893 | 4 | 0.433 | 4.25 mm | not in stock |
| JST GH, top entry | 1.25 mm | positive latch | JST BM02B-GHS-TBT(LF)(SN), C161690 | 58 088 | 0.156 | 4.2 mm + plug | rejected: a vertical plug and its cable bend need about 15 mm above the board, next to the camera's view, where it catches canes |
| JST SH compatible | 1.0 mm | friction only | Megastar ZX-SH1.0-2PWT, C7430444 | 30 775 | 0.049 | 2.96 mm | no latch |
| JST SH, genuine | 1.0 mm | friction only | JST SM02B-SRSS-TB(LF)(SN), C160402 | 17 260 | 0.120 | 2.96 mm | no latch |
| JST PH / ZH, 2.54 mm headers | 2.0 / 1.5 / 2.54 mm | friction lock / none | not checked | | | | larger, weaker retention |

Why GH: the hand vibrates (servos) and moves fast, so the plug must **latch**; GH is small, takes sturdier 26–28 AWG wire than SH, and pre-crimped GH cables are a standard drone/Pixhawk item. **Side entry** keeps the plugs and cables flat, within about 6 mm of the board, leaving towards the fingers along the saddle's side channels ([mounting spec §4](mechanical/MOUNTING_SPEC.md#4-cables)). Heights are from KiCad's 3D models of the JST parts.

**Footprint:** KiCad's JST SM02B-GHS-TB land pattern (from JST's drawing). JLC's own footprint for HC-GH1.25-2PWT is identical (pad centres within 0.000 mm, origin and orientation the same; checked by `scripts/generator/jlc_rot.py`). If C53151897 runs out, these fit the same land pattern (JLC footprints within 0.15 mm, same orientation; change the LCSC number in `bom_jlcpcb.csv`):

| Alternate | LCSC | Stock | $ each | Land pattern vs ours |
|---|---|---:|---:|---|
| SHOU HAN SH-GH1.25-2PWB | C42372468 | 8 435 | 0.043 | within 0.06 mm |
| Lingqiang LQ-GH1.25-2PWT | C54618741 | 3 895 | 0.039 | within 0.02 mm |
| XYECONN XY-SM02B-GHS-TB | C54582897 | 6 763 | 0.040 | within 0.08 mm |
| XUNPU WAFER-GH1.25-2PWB | C3029377 | 38 309 | 0.108 | within 0.15 mm (pad rows 0.3 mm closer) |

**Pinout:** the FSR has no polarity, so a cable can go either way round and the two wires go to the two tabs of the sensor in any order. On each connector **the pin nearer the board's middle is 3.3 V and the outer pin is the input**: J1 pin 1, J2 pin 2, J3 pin 1, J4 pin 2 are 3.3 V, marked with a `+` on the silkscreen. This is not the "pin 1 = 3.3 V everywhere" convention on purpose: with it, one straight trace per side feeds both connectors of that side, which the 2-layer, 24 × 32 mm layout needs. The plug's mating face is 0.525 mm inside the board edge (the connector's mounting pads reach 0.225 mm past its face and copper must stay 0.3 mm from the edge).

**Which cables to buy:** **JST GH 1.25 mm, 2-pin, pre-crimped, single-ended** (a GH housing with latch on one end, free tinned wires on the other), **28 AWG (UL1007 or UL1571), 300 mm**, 5 pieces (one spare). As routed on the printed saddle, F1 (thumb) is cut to 280 mm and F2–F4 to 205–210 mm ([cut lengths](mechanical/README.md#fasteners-and-parts)).

- Search terms: "GH1.25 2P single head cable 300mm 28AWG", "JST GH 2 pin pre-crimped cable 30cm", "GH 1.25 2pin cable with housing, one end tinned".
- **Not** "Micro JST 1.25 mm": that is usually Molex PicoBlade, which neither mates with GH nor latches. Not double-ended cables either (cut in half they are too short).
- From LCSC (shipped with an LCSC order, not assembled by JLC): Lingqiang ZJLQ-GH1.25-2P-SN2.0-UL1571-28AWG-L200mm, **C55264997** (single-ended, 200 mm, 265 in stock, $0.065), 5–10 mm shorter than the F2–F4 cut lengths above, which include a 15 mm margin: usable for F2–F4 with less margin, too short for F1; the only 300 mm GH cable listed (C54308445) had 15 in stock on 2026-11-30.
- How to join the cable to the sensor's tail: [FSR wiring guide](../docs/fsr_wiring.md).

### Board map

The silkscreen has no room for reference designators, so here they are (generated from the board file by `scripts/make_board_map.py`). The FSR filter parts R7–R10 (22 kΩ) and C5–C8 (100 nF) are 0603 and sit right behind their connector, so they can be swapped by hand after calibration. The red `+` marks the 3.3 V pin of each FSR connector, as on the board.

<img src="hardware/renders/board_map.png" width="62%" alt="Board map, top view in the board frame (mm from the rear-left corner): every part with its reference designator and value. Left edge: J1 F1 thumb (rear) with R7 22k and C5 100n next to it, J2 F2 index (front) with R8 22k and C6 100n. Right edge: J3 F3 middle (front) with R9 22k and C7 100n, J4 F4 ring (rear) with R10 22k and C8 100n. Middle: U1 CH32X035F7P6, SW1 BOOT below it, D1 ESD, J5 USB-C at the rear edge. Rear-left corner: U2 3.3 V LDO, C1, C2, D3 status LED, R6. R5 and D2 power LED on the left between J1 and J2. R4 and C4 in front of U1, C3 and R3 behind it, C9 to its right. Bottom-side test pads TP1 DIO, TP2 DCK, TP6 GND right of U1, TP3 TX, TP4 RX, TP5 3V3 at the front. M2 holes H1, H2, H3 and tooling holes TH1, TH2, TH3 in the corners.">

## Mounting on the hand

The board lies flat on the back of the Amazing Hand (right hand, SO-101 wrist), on a 3D-printed **saddle**. The saddle replaces nothing of Pollen's design: it drops onto the hand's top shell, four pegs locate it in the shell's four screw wells, and the hand's own four top-shell screws, swapped for 22 mm ones, clamp it into the hand's rigid frame. The board is held by three M2 screws in brass heat-set inserts. A **hand-eye camera bracket** (25° or 45°) bolts onto the saddle's front pad, in front of the board, with two M3 screws. No glue, no tape, no new holes.

<p align="center">
  <img src="../docs/media/mechanical/mount_turntable.gif" width="480" alt="Turntable animation of the Amazing Hand with the saddle, the board, the FSR cables, the USB cable and the hand-eye camera.">
  <img src="../docs/media/mechanical/mount_exploded.png" width="45%" alt="Exploded view: hand, saddle with its heat-set inserts and four shell screws, board with three M2 screws, camera bracket with two M3 screws, camera module with four M2 screws.">
</p>
<p align="center"><sub>Renders, not photos (nothing is printed yet). Amazing Hand CAD by Pollen Robotics (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>), SO-101 wrist from the SO-ARM100 URDF (Apache-2.0). <a href="../docs/media/mechanical/mount_turntable.mp4">Turntable MP4</a>, <a href="../docs/media/mechanical/mount_closeup.png">close-up</a>, <a href="../docs/media/mechanical/mount_front.png">front view</a>.</sub></p>

How the whole arrangement meets the requirements:

| Requirement | How |
|---|---|
| **Firm, with screws** | Saddle: 4 pegs in the shell's screw wells + the 4 shell screws (2.5 × 22 mm) into the wrist interface and hand plate. Board: 3 × M2 × 4 into heat-set inserts, flat on the seat (90 % of its outline supported; reliefs under the USB-C shell legs). Why three screws are enough with the USB-C outside their triangle: [Fastening](#mounting-interface-for-the-printed-saddle). |
| **Short FSR cables that do not snag** | Side-entry connectors: plugs and cables stay within about 6 mm of the board. Each cable lies flush in a 1.8 mm groove and is zip-tied 10–25 mm from its plug, so a pull never reaches a latch. F2–F4 run along the saddle's edges onto the backs of the fingers; F1 goes down a U-channel arm on the thumb side, clear of the thumb's sweep. Cut lengths: thumb 280 mm, index 210, middle 210, ring 205. |
| **USB towards the arm** | USB-C on the board's rear edge, plug in a lowered channel, cable tied at the rear anchor, service loop across the wrist-roll joint. |
| **BOOT reachable, LED visible** | Both on the top side, reachable and visible from above with either camera bracket fitted. |
| **Room for a hand-eye camera** | Front pad with 2 × M3 inserts for a 32 × 32 mm UVC module over the knuckles, looking along the fingers. The board, the plugs and the cables stay out of the camera's field of view; its cable is held on the saddle all the way to the USB anchor. |

<p align="center">
  <img src="../docs/media/mechanical/camera_view.png" width="90%" alt="Six simulated hand-eye camera images: top row with the 25 degree bracket, bottom row with the 45 degree bracket; fingers open, 30 percent closed and 50 percent closed.">
</p>
<p align="center"><sub>What the hand-eye camera would see (simulated, 86° lens): top row 25° bracket, bottom row 45° bracket; fingers open, 30 % and 50 % closed. The 25° bracket looks ahead for the approach, the 45° bracket watches the fingers close. Render of Pollen Robotics' Amazing Hand CAD (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>); generic camera.</sub></p>

**Printable files** (in [`mechanical/`](mechanical/README.md#files), STL in print orientation and STEP):

| Part | Files | Print |
|---|---|---|
| Saddle, original Amazing Hand | [`fsr_saddle_original.stl`](mechanical/fsr_saddle_original.stl) / [`.step`](mechanical/fsr_saddle_original.step) | PETG, 0.2 mm layers, 3 perimeters, 20 % gyroid, supports **off**; 22 g, about 3 h |
| Saddle, Amazing Hand Enhanced | [`fsr_saddle_enhanced.stl`](mechanical/fsr_saddle_enhanced.stl) / [`.step`](mechanical/fsr_saddle_enhanced.step) | same |
| Camera bracket, 25° | [`camera_bracket_32mm_25deg.stl`](mechanical/camera_bracket_32mm_25deg.stl) / [`.step`](mechanical/camera_bracket_32mm_25deg.step) | PETG or PLA, supports off; 6 g |
| Camera bracket, 45° | [`camera_bracket_32mm_45deg.stl`](mechanical/camera_bracket_32mm_45deg.stl) / [`.step`](mechanical/camera_bracket_32mm_45deg.step) | PETG or PLA, supports on (automatic); 6 g |
| Whole assembly, for your CAD | [`assembly/`](mechanical/assembly/) (one STEP per hand version) | – |

GitHub shows each STL in its 3D viewer. **Which hand do you have?** The wrist interface is 17.2 mm deep on the original hand, 22.2 mm on the Enhanced one.

**Fasteners for one hand:** 4 × 2.5 × 22 mm pan-head screws for plastic (2.5 × 20 also fits), 3 × M2 heat-set inserts + 3 × **M2 × 4** screws (M2 × 5 would bottom out), 2 × M3 inserts + 2 × M3 × 8, 4 × M2 × 6 self-tapping for the camera module, about 16 zip ties 2.5 × 100 mm and one 3.6 × 150 mm. Full list, print notes, the 11-step assembly and every fit check (computed against Pollen's and the SO-101's CAD): [mechanical README](mechanical/README.md). The binding requirements are in the [mounting spec](mechanical/MOUNTING_SPEC.md).

### Mounting interface (for the printed saddle)

All in mm, **board frame of the [mounting spec §5](mechanical/MOUNTING_SPEC.md#5-pcb-constraints-binding-for-the-pcb-designer)**: origin at the rear-left corner, x to the right, y towards the front (fingers), top view. The STEP file `hardware/production/fsr_usb_ch32x035.step` uses the same frame (z = 0 at the bottom face, top face at z = 1.6).

| Item | As built |
|---|---|
| Outline | 24.0 × 32.0, corner radius 0.8 (unchanged from the spec) |
| M2 holes | H1 (3.0, 29.0), H2 (21.0, 29.0), H3 (21.0, 3.0), Ø 2.2, no copper within r = 2.8 |
| FSR connectors | centres at y = 10.5 (J1, J4) and 21.5 (J2, J3); body 5.75 along the edge, 4.25 tall; **mating faces at x = 0.525 (left) and x = 23.475 (right)**, 0.525 inside the edge instead of flush; bodies reach x = 4.6 / 19.4 |
| USB-C | centred at x = 12.0, receptacle face at y = −0.30 (0.30 past the rear edge), body 8.94 wide (x 7.53–16.47), about 3.2 tall |
| BOOT button | centre (12.0, 14.8), 5.1 × 5.1 body, 1.5 tall; 4.9 mm from the nearest GH body, 5.2 mm from the USB-C body |
| LEDs | status D3 (2.4, 1.0), power D2 (6.6, 15.4) |
| Tooling holes | TH1 (1.3, 30.7), TH2 (22.7, 30.7), TH3 (22.7, 1.3), Ø 1.152, in the corners next to H1, H2, H3 (not used by the mount; they lie under an M2 screw head or washer, which is fine) |
| Free strip for a hold-down | left edge, x 0–1.0, y 1.8–7.2 on the top face: solder mask over copper and one tented via at (1.0, 3.6), no parts; the parts next to it (U2, C2) are 1.1 mm tall or less. See "Fastening" below. |
| Bottom | flat: no parts; test pads Ø 1.0 at DIO (16.1, 18.6), DCK (16.1, 20.6), GND (16.1, 22.6), RX (8.3, 28.7), TX (8.3, 30.7), 3V3 (15.15, 28.6). The USB-C shell legs (through-hole, pin-in-paste) and locating pegs at x 7.7 / 9.1 / 14.9 / 16.3, y 2.3–6.5 stand slightly proud of the bottom face; the saddle has 0.8 mm reliefs under them |

**Fastening.** Three M2 screws into heat-set inserts in the saddle, the board lying flat on the saddle's seat. The USB-C lies outside the triangle H1–H2–H3, and its plug takes 0.5–2.0 kgf to insert and 0.8–2.0 kgf to remove (SHOU HAN drawing). That is still firm: a board screwed down at three points onto a flat seat cannot tip as a whole, because tipping the rear-left corner up would press the H2 side into the seat. All that is left is bending of the 1.6 mm board between the H1–H3 line and the receptacle (about 7 mm): roughly 0.03 mm at 20 N. Insertion and removal forces lie in the board plane and are carried by the three screws. The USB cable is zip-tied to the saddle 29 mm behind the board ([mounting spec §4](mechanical/MOUNTING_SPEC.md#4-cables)), so pulls on the cable do not reach the receptacle. The free strip on the left edge (table above) was kept for a hold-down lip, but the printed saddle does not use one: a lip above the seat cannot be printed seat-down without supports, and the three screws hold the board on their own ([mechanical README](mechanical/README.md#how-it-mounts)). A fourth screw was not added: the rear-left corner holds the regulator and the status LED, and a fourth M2 keep-out (Ø 5.6 mm) does not fit there without moving them.

## Wiring the FSRs

The only hand work in the project. For each finger:

1. Buy **JST GH 1.25 mm 2-pin pre-crimped single-ended cables**, 28 AWG, 300 mm ([which ones](#fsr-connectors-and-cables)).
2. Cut each cable to its length (thumb 280 mm, index and middle 210 mm, ring 205 mm).
3. Join the free ends to the FSR400B tail: low-temperature or leaded solder (the sensor's substrate is damaged at 215 °C), heat-shrink, and keep the tail's air vent open. The FSR has no polarity.
4. Mount the sensor on a small rigid disc on the palm-side pad of the fingertip, route the cable along the back of the finger with slack loops over the joints, and plug it into its connector until the latch clicks.
5. Check each channel with `fsr-hand stream --units kohm`: press each fingertip in turn.

Step by step, with the tail types, strain relief and tests: [FSR wiring guide](../docs/fsr_wiring.md).

## Parts we chose and why

Class, stock and price from JLC's parts API on 2026-11-30 (price at quantity 1).

| Ref | Part | LCSC | JLC class | Stock | $ each | Why this part |
|---|---|---|---|---:|---:|---|
| U1 | WCH CH32X035F7P6, TSSOP-20 | C56121189 | Extended | 748 | 0.5054 | the cheapest chip with a ROM USB bootloader, crystal-less USB and a 12-bit ADC; leaded package, so no X-ray fee ([evaluation](../docs/ch32x035_evaluation.md)) |
| U2 | Torex XC6206P332MR-G, 3.3 V LDO, SOT-23 | C5446 | Basic | 444 877 | 0.1320 | Basic part, 200 mA, ±2 %, stable with ceramic capacitors |
| J5 | SHOU HAN TYPE-C 16PIN 2MD(073) | C2765186 | Extended | 948 501 | 0.0726 | JLC has no Basic or Preferred USB-C; the cheapest machine-placed one; proven footprint from the RP2040 board |
| J1–J4 | Hong Cheng HC-GH1.25-2PWT, JST GH compatible, 2-pin, SMD right angle | C53151897 | Extended | 8 091 | 0.0424 | latching, small, cheap pre-crimped cables; JLC's footprint equals JST's land pattern |
| D1 | SRV05-4, 4-line ESD array, SOT-23-6 | C7420376 | Preferred | 532 900 | 0.0854 | ESD on D+, D−, VBUS; Preferred, so no fee |
| SW1 | XKB TS-1187A-B-A-B, 5.1 × 5.1 × 1.5 mm | C318884 | Basic | 578 145 | 0.0197 | Basic, flat, pressed from above with the board mounted |
| D2, D3 | Hubei KENTO KT-0603R, red LED 0603 | C2286 | Basic | 8.2 M | 0.0077 | cheapest Basic LED |
| C1, C2, C9 | Samsung CL10A106KP8NNNC, 10 µF 10 V X5R 0603 | C19702 | Basic | 11.9 M | 0.0111 | regulator input/output, VDD bulk; one BOM line |
| C3, C4 | Samsung CL05B104KO5NNNC, 100 nF 16 V X7R 0402 | C1525 | Basic | 26.5 M | 0.0035 | VDD decoupling at the pin, PC3 |
| C5–C8 | Yageo CC0603KRX7R9BB104, 100 nF 50 V X7R 0603 | C14663 | Basic | 46.4 M | 0.0055 | FSR filter and ADC charge reservoir (same as the RP2040 board) |
| R1–R3 | UNI-ROYAL 0402WGF5101TCE, 5.1 kΩ 1 % | C25905 | Basic | 4.8 M | 0.0008 | CC1, CC2 pull-downs and the BOOT resistor: one line |
| R4 | UNI-ROYAL 0402WGF1002TCE, 10 kΩ 1 % | C25744 | Basic | 30.0 M | 0.0010 | PC3 pull-up |
| R5, R6 | UNI-ROYAL 0402WGF1001TCE, 1 kΩ 1 % | C11702 | Basic | 24.6 M | 0.0011 | LED current about 1.3 mA |
| R7–R10 | UNI-ROYAL 0603WAF2202T5E, 22 kΩ 1 % 0603 | C31850 | Basic | 1.88 M | 0.0039 | FSR pull-down; 0603 so it can be swapped by hand |
| TP1–TP6, H1–H3, TH1–TH3 | test pads, M2 holes, tooling holes | — | not assembled | | | |

Three Extended part types (MCU, USB-C, GH connector) is the floor for this design: JLC's Basic and Preferred libraries contain no USB-bootloader MCU and no connector at all.

## Cost

JLCPCB fee schedule of Oct 22, 2026; part prices from JLC's parts API, 2026-11-30.

| Item | 2 boards | 5 boards |
|---|---:|---:|
| PCB: 5 pcs, 2 layers, 24 × 32 mm, 1.6 mm, green, HASL | $2.00 | $2.00 |
| Economic PCBA setup fee | $8.18 | $8.18 |
| Stencil | $1.53 | $1.53 |
| Extended-part fee: 3 × $3.07 (MCU, USB-C, GH connector) | $9.21 | $9.21 |
| Components, at JLC's minimum quantities + attrition (breakdown below) | $4.79 | $7.04 |
| SMT joints: 107 per board × $0.0016 (the USB-C counts 16: 12 pad positions + 4 shell legs) | $0.34 | $0.86 |
| X-ray inspection | $0 | $0 |
| **Total before shipping and import tax** | **$26.05** | **$28.82** |
| + confirm parts placement (recommended on the first order) | $26.50 | $29.27 |
| **Per assembled board** (with the placement check) | **$13.25** | **$5.85** |
| Possible extra for the 4 USB-C shell legs, if JLC bills them as "pre-reflow soldering" ($0.016 per joint) | +$0.13 | +$0.32 |
| … or instead, if JLC hand-solders them ("hand-soldering labor" $3.58 per order + $0.0164 per joint) | +$3.71 | +$3.91 |

- **Fixed per order:** $20.92 (PCB, setup, stencil, three Extended fees), so 3 more assembled boards cost only about $2.80: **order 5** unless the boards are throw-away.
- **USB-C shell legs:** JLC's price page lists "Pre-reflow Soldering $0.016/joint" and "Hand-soldering Labor $3.58 per order"; whether the four pin-in-paste legs of the USB-C trigger either is only known from a real quote, so the two lines above are not in the total.
- **Connectors vs solder pads:** the evaluation's solder-pad version came to $22.44 / $24.68. The connectors cost one more Extended fee ($3.07) plus about $0.4–0.9 of parts and joints; C9 adds about $0.01. In total **+$3.61 (2 boards) / +$4.14 (5 boards)** per order.
- **Not included:** shipping and VAT/customs (shown in the quote), the optional MCU pre-order, and the FSR cables (about $0.05–0.10 each from LCSC, more from drone shops).
- If JLC counts the attrition spares towards its minimum quantity instead of on top, the components line is slightly lower. Re-run `python3 hardware/scripts/jlc_cost.py 2 5` for today's prices.

Components line (buy quantity × unit price):

| Part | 2 boards | 5 boards |
|---|---|---|
| CH32X035F7P6 (C56121189) | 2 × 0.5054 = 1.01 | 5 × 0.5054 = 2.53 |
| XC6206 (C5446) | 7 × 0.1320 = 0.92 | same |
| SRV05-4 (C7420376) | 9 × 0.0854 = 0.77 | same |
| GH connector (C53151897) | 9 × 0.0424 = 0.38 | 21 × 0.0424 = 0.89 |
| USB-C (C2765186) | 5 × 0.0726 = 0.36 | 8 × 0.0726 = 0.58 |
| 10 µF (C19702) | 30 × 0.0111 = 0.33 | same |
| TS-1187A (C318884) | 13 × 0.0197 = 0.26 | same |
| LED (C2286) | 30 × 0.0077 = 0.23 | same |
| 100 nF 0603 (C14663) | 35 × 0.0055 = 0.19 | same |
| 100 nF 0402 (C1525) | 35 × 0.0035 = 0.12 | same |
| 22 kΩ (C31850) | 30 × 0.0039 = 0.12 | same |
| 10 kΩ, 5.1 kΩ, 1 kΩ (C25744, C25905, C11702) | 0.04 + 0.03 + 0.03 | same |
| **Total** | **4.79** | **7.04** |

## Ordering at JLCPCB, step by step

Files, all in `hardware/production/`:

| File | Where it goes |
|---|---|
| `fsr_usb_ch32x035_jlcpcb_gerbers.zip` | "Add gerber file" (gerbers + drill, origin = rear-left corner) |
| `bom_jlcpcb.csv` | PCBA step, "BOM file" (Comment, Designator, Footprint, LCSC Part #) |
| `cpl_jlcpcb.csv` | PCBA step, "CPL file" (Designator, Mid X, Mid Y, Layer, Rotation; rotations already in JLC's convention) |

0. **Optional, but recommended once: pre-order the MCU.** Only 748 CH32X035F7P6 were in JLC's shared stock on 2026-11-30. In JLC's parts manager ("Order parts" / "My parts library"), buy 10–25 of **C56121189** into your private library (about $4–9; JLC listed a pre-order minimum of 23 on 2026-11-30, check at checkout). They are then reserved for your orders. JLC does not say whether the $3.07 Extended fee still applies to library parts; assume it does.
1. Log in at jlcpcb.com, "Order now", "Add gerber file", choose the zip. JLC should detect **2 layers, 24 × 32 mm**.
2. **PCB options:** base material FR-4; 2 layers; PCB qty **5** (the minimum; 2 or 5 get assembled); delivery format single PCB; thickness **1.6 mm**; colour **green** (other colours cost more and limit Economic assembly); silkscreen white; surface finish **HASL (with lead)** (LeadFree HASL also works, for a small extra; the gerber job file says "HAL SnPb", but the order form decides); 1 oz outer copper; via covering **tented**; min via hole 0.3 mm (the default); everything else default ("Mark on PCB": JLC prints its order number in a free spot unless you pay to remove it).
3. Switch on **PCB Assembly**:

   | Option | Choose |
   |---|---|
   | PCBA type | **Economic** |
   | Assembly side | **Top side** |
   | PCBA qty | **2** or **5** |
   | Tooling holes | **Added by Customer**. Economic assembly requires tooling holes, and the board has three in its corners as JLC asks (TH1–TH3 above); otherwise JLC adds its own wherever it chooses. No rails or fiducials needed. |
   | Confirm parts placement | **Yes** ($0.45) on the first order: the CH32's footprint rotation is checked by script but not yet by a real order |
   | Remark | `J5 (USB-C): please keep the solder paste on the 4 shell-leg slots (pin-in-paste) so the shell legs are soldered in reflow.` |

4. Upload `bom_jlcpcb.csv` and `cpl_jlcpcb.csv`, "Process BOM & CPL". Expect **14 BOM lines and 30 parts**, all matched. **3 Extended** (C56121189 MCU, C2765186 USB-C, C53151897 GH connector); SRV05-4 shows as Preferred (no fee); the rest Basic. TP1–TP6, H1–H3 and TH1–TH3 are left out on purpose.
5. **Placement preview**, check before confirming:

   | Part | What to check |
   |---|---|
   | **U1** CH32X035F7P6 | pin-1 dot at the corner next to the silkscreen triangle, front-right of the chip (towards J3); the pin rows face the front and rear edges |
   | **D1** SRV05-4 (between the USB-C and the BOOT button) | pin 1 at the silkscreen dot, front-left |
   | **U2** regulator (rear-left) | the single pin (VIN) on the right, towards C1 |
   | **J1–J4** GH connectors | openings facing **outwards**, over the board edge; the two small contact pads on the inner side |
   | **J5** USB-C | opening facing the rear edge, shell legs in the four slots |
   | **D2/D3** LEDs | cathode on the **left** (towards the left board edge) for both, at the closed side of the silkscreen bracket |

   If a part shows up rotated, fix it in JLC's viewer and say so in the order notes. Do not edit the CPL by hand without re-running the check.
6. Check the quote against the cost table below (3 Extended fees, no X-ray line), pay. Economic assembly takes 1–3 days plus fabrication and shipping. Flash the boards as described under [Firmware](#firmware).

## Design checks

- **ERC:** 0 violations (`kicad-cli sch erc --severity-all`, report in `production/erc_report.txt`).
- **Netlist:** the exported netlist matches the design table pin by pin (42 symbols, 104 pins, 0 mismatches; `scripts/generator/check_net.py`).
- **DRC:** 0 violations, 0 unconnected pads, 0 footprint errors, schematic parity included, zones refilled (`kicad-cli pcb drc --schematic-parity --severity-all`, report in `production/drc_report.txt`). The rules are JLC's 2-layer limits, as on the RP2040 board: 0.127 mm track and gap (this board uses ≥ 0.2 mm tracks, ≥ 0.15 mm gaps), vias 0.5/0.3 and 0.6/0.3 mm, copper ≥ 0.3 mm from the edge, plus `fsr_usb_ch32x035.kicad_dru` (PTH hole to copper 0.28, pad hole to hole 0.45, SMD pad to pad 0.15, NPTH to copper 0.2, silkscreen text ≥ 1.0 mm / 0.15 mm, and a tooling hole may lie in an M2 hole's courtyard).
- **CPL check:** each part's **JLC library footprint** (pad tables from JLC/EasyEDA, `scripts/generator/easyeda_pads_cache.json`) was placed at its CPL position and rotation, as JLC does, and compared with the board's pads: **all 30 parts land within 0.10 mm**, matched by pad number (by geometry for the switch, USB-C and GH connectors; the LED by function, so its polarity is checked). The rotation offsets were derived the same way, not assumed (`scripts/generator/jlc_rot.py`): **TSSOP-20 (CH32X035F7P6) +270°** (pin-by-pin, 0.009 mm), SOT-23-6 +270°, SOT-23-3 +180°, everything else 0° (`production/jlc_rotation_table.csv`).
- **Mounting interface:** hole and connector positions read back from the board and the STEP file (table above). No copper within 2.8 mm of the M2 holes or 1.0 mm of the tooling holes (rule-area keep-outs, checked by DRC). The NPTH drill file has the tooling holes at the corner positions above; both solder-mask layers have 1.448 mm openings there; the paste layer has none. A tooling hole overlapping an M2 hole's courtyard is allowed by one DRC rule (`kicad_dru`) that applies to that pair only.
- **No via in a pad:** every via was checked against every pad (pad rectangles from KiCad): none has its drill inside a pad or paste opening; the closest is 0.07 mm outside a pad edge (R4); only the bottom test pads TP1/TP2 have a via in the pad, on purpose (they get no paste).
- **Reproducible:** `scripts/generator/rebuild.sh` regenerates the schematic, board and production files; two runs gave byte-identical schematic, board, gerber zip, BOM, CPL and PDF (the STEP's internal order varies).
- **Renders** (`renders/`, including the board map) made with `scripts/make_renders.sh` and looked at.

## Editing the design

- **Open** `hardware/fsr_usb_ch32x035.kicad_pro` in KiCad 10 or newer.
- **The design is generated** by `hardware/scripts/generator/`: `design.py` lists every part, LCSC number, net and schematic position; `layout_place.py` and `layout_route.py` hold the placement and routing in the mounting spec's board frame. `rebuild.sh` regenerates the schematic and the board from them and re-runs ERC, the netlist check, DRC, the production files and the CPL check. Use it **or** edit in KiCad, not both: a rebuild overwrites `.kicad_sch` and `.kicad_pcb`.
  - `rebuild.sh --lib` also rebuilds `lib/` from the RP2040 board's library and KiCad 10.0.8 library files (downloaded and sha256-checked by `fetch_upstream.sh`); the switch's 3D model needs FreeCAD's `freecadcmd`. Sources and licences: [`hardware/lib/3dmodels/LICENSES.md`](hardware/lib/3dmodels/LICENSES.md).
- **After editing in KiCad**, regenerate the production files: `python3 hardware/scripts/make_production.py` (stops unless ERC and DRC are clean), then `python3 hardware/scripts/generator/cpl_check.py`.
- **Renders:** `bash hardware/scripts/make_renders.sh` (the quick renders and the board map in `hardware/renders/`). The README figures (3D stills, turntable, schematic SVG/PNG, `board.stl`) come from [`../docs/media/src/render_board.sh`](../docs/media/src/render_board.sh); the mount renders from [`render_mount.sh`](../docs/media/src/render_mount.sh) after the mount build; the emulator figure and the terminal recordings from [`fig_emu_grasp.py`](../docs/media/src/fig_emu_grasp.py) and [`term_demo.py`](../docs/media/src/term_demo.py) (see [`docs/README.md`](../docs/README.md#figures-renders-and-animations)).
- **Cost:** `python3 hardware/scripts/jlc_cost.py 2 5`.

<!-- END HARDWARE -->

<!-- BEGIN FIRMWARE -->

## Firmware

The firmware is in [`firmware/`](firmware/): a USB CDC serial device (`/dev/ttyACM*`, `/dev/fsr_hand` with the udev rule) that streams the four fingers at 200 Hz by default. It speaks the **same protocol as the RP2040 board**, so `fsr-hand` and the `fsr_hand` Python library work unchanged; the few differences (USB ID, clock accuracy, bootloader) are listed at the end of [`firmware/PROTOCOL.md`](firmware/PROTOCOL.md).

| | |
|---|---|
| Version | 2.0.0 (`fsr_usb_ch32x035.bin` / `.hex` / `.elf`, hashes in `fsr_usb_ch32x035.sha256`) |
| USB | `1a86:fe0c`, manufacturer `picker`, product `FSR Hand Sensor`, serial = chip UID (24 hex digits) |
| Stack | TinyUSB (pinned master commit with the CH32X035 port), own start-up code, linker script and register header |
| Size | 25.2 KB of 48 KB flash, 10.2 KB RAM + 4 KB stack of 20 KB |
| Clock | internal 48 MHz RC (HSI), no crystal: `t_us` is jitter-free but its scale can be off by up to ~2 %; the host corrects it |

### Flashing (no programmer, ever)

The chip has a factory ROM USB bootloader that cannot be erased. One-time PC setup: the udev rule `hardware/host/70-fsr-hand.rules` and the host package with its flash extra (`pip install -e 'hardware/host[flash]'`, see `hardware/host/README.md`).

```bash
fsr-hand flash                                   # the prebuilt firmware from this folder, for the board found
fsr-hand flash firmware/fsr_usb_ch32x035.bin     # or a file of your choice (.bin or .hex)
```

| Situation | What you do | What happens |
|---|---|---|
| **First flash of a new board** | Start `fsr-hand flash`, then **hold BOOT, plug the board in, release BOOT** about 1 s later. | The ROM checks D+ (pulled high by BOOT) at power-up and stays in its USB bootloader (`4348:55e0` or `1a86:55e0`); the tool, already waiting, erases, writes, verifies and starts the firmware. A chip that arrives read-protected (WCH test firmware) is unprotected first, which erases it; the tool then asks for one more re-plug with BOOT held. |
| **Update** (board running this firmware) | `fsr-hand flash`. Nothing to press. | The tool sends `BOOT`; the firmware restarts into the ROM bootloader; erase, write, verify, restart. The tool waits for `FSR Hand Sensor` to come back and prints its version. |
| **Recovery** (any broken firmware) | Same as the first flash: hold BOOT while plugging in. | The ROM bootloader runs before any firmware and cannot be erased, so this always works. |
| Restart | Unplug and plug in, or `fsr-hand cmd REBOOT`. | There is no RESET button: the bootloader only runs at power-up, so re-plugging is the reset. |

The bootloader gives up after a few seconds without a command, which is why the tool must already be waiting when you plug the board in. Fallback tool: [`wchisp`](https://github.com/ch32-rs/wchisp) (`wchisp flash fsr_usb_ch32x035.bin` while the board is in the bootloader). Every message and what to do about it: [host README, Flashing](../host/README.md#ch32x035-board).

<p align="center">
  <img src="../docs/media/data/fsr_hand_flash.gif" width="760" alt="Terminal recording of fsr-hand --fake flash: sha256 matches, the board is asked to start its USB bootloader, bootloader found (USB 1a86:55e0), chip CH32X035F7P6 not protected, 25 KiB erased, write and verify progress from 0 to 100 percent, the board is back with firmware 2.0.0, done.">
</p>
<p align="center"><sub>The update path, recorded with <code>fsr-hand --fake flash</code>: the host's simulated board and ROM bootloader, not hardware (the same code path the host tests use; replayed at a readable pace). Made by <a href="../docs/media/src/term_demo.py"><code>term_demo.py</code></a>.</sub></p>

### Building

```bash
cd firmware
./build.sh            # downloads the pinned toolchain and sources once (~420 MB, into ~/.cache/fsr_usb_ch32x035-tools)
./build.sh --check    # also proves the build is reproducible (rebuild from a copy elsewhere, compare hashes)
```

`build.sh` needs bash, git, curl, tar, make and a host C compiler; it installs nothing system-wide. It pins and verifies:

- xPack `riscv-none-elf-gcc` 15.2.0-1 (sha256 of the tarball);
- TinyUSB at a fixed master commit (the CH32X035 port is not in a release yet);
- WCH's CH32X035 EVT SDK at the commit TinyUSB pins, **only** for a cross-check: the firmware uses its own register header written from the reference manual, and `make regcheck` rebuilds the image against WCH's `ch32x035.h` and requires it to be byte-identical. No WCH code is compiled into the firmware.

The exact versions and the resulting hashes are in [`firmware/VERSIONS.txt`](firmware/VERSIONS.txt). The toolchain is only ever unpacked from the checked tarball, and the unpacked tree keeps a record of that check, which every build verifies. `build.sh` then runs the image checks (`tools/check_fw.sh`: flash/RAM limits, vector table, every interrupt handler a standard `__attribute__((interrupt))` function, no `WCH-Interrupt-fast`, no option-byte access, no absolute paths), copies the artifacts next to the script, and finally runs the unit tests with the host compiler (with ASan/UBSan when that compiler has them).

Source layout:

| folder | what |
|---|---|
| `src/core/` | chip-independent: command parser, CSV/binary framing, CRC, reply queue, rate/oversampling plan, frame summing and timestamps, LED patterns, error latch. Ported from the RP2040 firmware. |
| `src/port_ch32x035/` | the board: clock (HSI 48 MHz), GPIO, SysTick time base, TIM2 → ADC → DMA sampler, USB descriptors and TinyUSB glue, watchdog, reboot into the bootloader, start-up code, linker script, register header (`regs/`) |
| `src/port_host/` | the same core on a Linux pseudo-terminal with a fake ADC (`build/host/fsr_host`), for tests |
| `test/` | C unit tests, the pty tests, and the CH32X035 emulator (`test/emu/`) |

Pins: FSR F1..F4 = PA0, PA1, PA4, PA5 (ADC channels 0, 1, 4, 5; pins 6, 7, 10, 11), status LED = PB12 (pin 1), USB D−/D+ = PC16/PC17 (pins 17/18, no series resistors, internal 1.5 kΩ pull-up in 3.3 V mode). PC3 is left alone (it may be the reset pin), PC10/PC11 (bonded to the USB pins inside the package) are never touched, and the option bytes are never written.

### How it samples

TIM2 starts an ADC scan at fixed intervals from the 48 MHz clock; each scan converts every finger up to 4 times in a row (fewer cross-talk charges from the neighbouring finger), DMA collects the results, and an interrupt per half-buffer sums them into frames: 16 conversions per finger per frame at 200 Hz (12.8 kS/s), up to 2 kHz output and 200 kS/s in total. Timestamps are computed from the timer schedule, so they have no jitter.

## Protocol

The same protocol as the RP2040 board, specified in [`firmware/PROTOCOL.md`](firmware/PROTOCOL.md). In short:

- **CSV by default**, one line per frame: `seq,t_us,f1,f2,f3,f4`, for example `12345,61712345,0,1834,40211,65520`. `seq` counts frames (a gap means lost frames); `t_us` is device time at the centre of the averaging window; `f1..f4` run from 0 to 65520, and `value/65520 = R_pd/(R_pd + R_FSR)`. Lines that are not data start with `# `.
- **Binary mode** (`MODE BIN`): little-endian frames with a CRC-16, for logging at high rates.
- **Commands** (ASCII lines): `INFO`, `STATS`, `RATE <hz>` (1–2000), `OS <n>` (oversampling 1–256), `MODE CSV|BIN`, `START`/`STOP`, `CLEAR`, `BOOT` (into the ROM bootloader), `REBOOT`, `HELP`.
- The board only sends while a program has the port open (DTR), starting with a banner; setting **1200 baud** reboots it into the bootloader.
- `INFO` identifies the board: `board=ch32x035f7p6`, `fw_version=2.0.0`, `usb_id=1a86:fe0c`, the chip's unique ID as serial, `clock=HSI 48 MHz internal RC, no crystal, about +-1.7 %`, `flash_kb`, the pins, the reset cause.

USB identity: `1a86:fe0c` is WCH's own CDC example ID, used here as a private-use ID; the host also checks the product string `FSR Hand Sensor`. Bootloader: `4348:55e0` or `1a86:55e0`. The [differences from the RP2040 board](firmware/PROTOCOL.md#differences-from-the-rp2040-board) are the USB IDs, the clock accuracy, the bootloader and a few new `INFO` keys.

## Using it from the PC

The shared host package [`hardware/host`](../host/README.md) (`fsr_hand`, CLI `fsr-hand`) works with this board unchanged. Install it once in a venv, plus the udev rule:

```bash
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[flash,plot]'     # from the repository root
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger
```

```bash
fsr-hand list                      # boards found: port, serial, board type
fsr-hand info                      # firmware version, board, clock, rate
fsr-hand stream --units kohm       # live values (raw, ratio, kohm, us, or newton after calibration)
fsr-hand plot                      # live plot of the four fingers
fsr-hand record grasp.csv          # log to CSV, with PC timestamps
fsr-hand calibrate --channel 1 --out cal.json   # kitchen-scale calibration, one finger at a time
```

<p align="center">
  <img src="../docs/media/data/fsr_hand_cli.gif" width="760" alt="Terminal recording: fsr-hand info shows product FSR Hand Sensor, board ch32x035f7p6, firmware 2.0.0, USB ID 1a86:fe0c, HSI clock about plus-minus 1.7 percent; then fsr-hand stream in kilo-ohms: about ten megaohms (open) on all fingers, then the fingers touch one by one and drop to 13 to 40 kilo-ohms, fall further during the pull, jump back at the detach, and return to open at the release.">
</p>
<p align="center"><sub>A recorded session, not a real board: <code>fsr-hand</code> talking to the <b>real firmware</b> (<code>fsr_usb_ch32x035.elf</code>) on the virtual CH32X035 of <a href="firmware/test/emu/README.md">ch32emu</a>, whose USB serial port is bridged to <code>./ttyEMU</code>; the four FSRs follow a scripted grasp. Played at the pace of a real board (the emulator is slower). Made by <a href="../docs/media/src/term_demo.py"><code>term_demo.py</code></a>.</sub></p>

From Python:

```python
from fsr_hand import FsrHand

with FsrHand.open() as hand:          # finds the board by its product string "FSR Hand Sensor"
    s = hand.read(timeout=1.0)        # next sample: s.values = (f1, f2, f3, f4), 0..65520
    print(s.values, s.t_host)         # t_host: device time mapped to PC time (drift of the RC clock removed)
```

`cat /dev/fsr_hand` works too: plain CSV lines at 200 Hz. The library maps the board's timestamps to PC time and removes the RC clock's percent-level drift; see [Device time and PC time](../host/README.md#device-time-and-pc-time).

## Tests without hardware

Everything here runs without a board. The firmware's protocol core is the RP2040 firmware's, moved into chip-independent C, and is tested on the PC; the real firmware image is then run instruction by instruction on a model of the chip.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/media/data/emu_grasp-dark.svg">
  <img src="../docs/media/data/emu_grasp.svg" alt="Two panels over 4 seconds. Top: the scripted fingertip forces; index, middle, thumb and ring touch between 0.55 and 0.8 s, squeeze to 1.2, 1.0, 0.8 and 0.5 newton, hold with a small ripple, rise during the pull to up to 1.9 newton, drop within about 15 ms at the detach at 2.7 s, and fall to zero at the release around 3.4 s. Bottom: the four channels the firmware streamed, from near 0 before contact to 24000 to 47000 counts, following the same phases; full scale 65520 is never reached.">
</picture>

<sub>A raspberry grasp through the real firmware on the virtual CH32X035: scripted forces → typical FSR 400 curve → 22 kΩ divider → emulated ADC → `fsr_usb_ch32x035.elf` → USB → the host library's parser. Simulation, not a measurement. Made by [`emu_capture.py`](../docs/media/src/emu_capture.py) and [`fig_emu_grasp.py`](../docs/media/src/fig_emu_grasp.py).</sub>

### Test scripts

```bash
cd firmware
test/run_host_tests.sh    # 1. C unit tests of src/core (ASan/UBSan)
                          # 2. the core on a pty, driven by the real fsr_hand library through pyserial
                          #    (banner, INFO, RATE/OS/MODE, overflow, reopen after a stall, BOOT,
                          #    1200-baud touch, REBOOT/BOOT reconnect, a 1.5 % fast device clock)
                          # 3. the shared host test suite
                          # 4. the prebuilt image on the CH32X035 emulator (if its venv exists):
                          #    test_fw_emulator.py (BOOT, 1200-baud touch, REBOOT, power-up through
                          #    the ROM, USB suspend/resume, ...) and the smoke test below, whose
                          #    captured stream is then read by the host parser test
make check TOOLCHAIN=… TINYUSB=… WCH_SDK=…   # unit tests + image checks + register cross-check
```

### Emulator test

```bash
cd firmware
test/run_emulator_smoke.sh            # the prebuilt image on the virtual CH32X035: 77 checks, 20-60 s
test/run_emulator_smoke.sh --model    # validate the emulator itself first (self-test + TinyUSB example)
```

The emulator in [`firmware/test/emu/`](firmware/test/emu/) runs the real `fsr_usb_ch32x035.elf` instruction by instruction on a model of the chip, with a virtual Linux-like USB host. The smoke test is the counterpart of the RP2040 board's emulator test: the same commands at the same times, with the chip's clock 1.2 % fast against the host. It covers enumeration (`1a86:fe0c`, strings, UID serial, the CDC descriptors as Linux `cdc_acm` reads them, the EP0 STALL of Linux's `DEVICE_QUALIFIER` request), DTR → banner, 200/1000/2000 Hz with exact `dt` in device microseconds, F1..F4 = PA0/PA1/PA4/PA5 with value = code × 16 (and no other ADC channel ever converted), every command, binary mode with CRC, port close/reopen, reply overflow, `BOOT` and the 1200-baud touch (USB detach, `FLASH_STATR.BOOT_MODE`, software reset), `REBOOT`, and a ramp input that shows `t_us` is the centre of the averaging window. The captured stream also feeds the host library's parser test (`hardware/host/tests/data/ch32emu_stream.bin`). All checks pass; details and the full list are in [`firmware/test/emu/README.md`](firmware/test/emu/README.md#the-fsr-firmware-on-the-emulator).

What it found:

- TinyUSB needs `-fno-strict-aliasing`; without it the USB port would have been dead. Fixed.
- A restart of the sampler (`RATE`, `OS`) can stop the ADC in the middle of a scan. The reference manual does not say whether the next scan then starts at F1 again; if it does not, every later frame has its fingers rotated. The firmware now resets the ADC before each start, which is correct either way; a test runs it against both behaviours.
- (found in review, then modelled) A USB suspend followed by a resume left the board silent until it was re-plugged. This happens when Linux autosuspends the board after the port is closed (`power/control` = `auto`, e.g. with TLP or `powertop --auto-tune`), or when the PC sleeps. The USB controller raises the same flag for the suspend and for the wake-up, and TinyUSB reports both as a suspend on this chip. The firmware now compares TinyUSB's state with the bus state itself. The emulator models suspend/resume, and tests cover it with the port closed and with the port open.

The model is written from the same reference manual as the firmware, so it cannot catch a misreading of the manual that both share: the first boards remain the real test.

### Not yet verified on hardware

Everything above runs without a board. To check on the first boards:

- **USB enumeration** with the RC clock on the robot PC: 50+ re-plugs, also through the hub.
- **`BOOT`** reaching the USB bootloader on this package and bootloader version; the bootloader's idle timeout; whether the watchdog survives a software reset.
- **Streaming**: sustained 200 Hz–2 kHz (`seq` gaps, `STATS`).
- **ADC**: noise and cross-talk with real FSRs — see the standalone [`ngspice` analog & ADC physics simulation and 4-part Rev-1 bench validation plan](sim/README.md#6-rev-1-bench-validation-test-plan-j1j4--fsr-hand-cli).
- **Suspend/resume.**
  - Autosuspend: `echo auto | sudo tee /sys/bus/usb/devices/<board>/power/control`, close the port, and wait until `power/runtime_status` reads `suspended`. Open the port again: the banner and the data must come back without a re-plug.
  - PC sleep: the same across `systemctl suspend` with the port left open.
- **Reset flags as the ROM hands over.** `INFO` must report `reset_cause=power_on` after a power-up (not `software`), `software` after `REBOOT`, and `watchdog` plus `error=watchdog_reset` after a watchdog reset. For the last one, use a test build without the `fsr_plat_watchdog_feed()` call in the main loop (`src/port_ch32x035/main.c`).
- **EP0 while streaming.** TinyUSB has a workaround for an SIE quirk that silences EP0 when a bulk IN completes during a host-to-device control request. It is enabled only for the CH32V203; on the X035 it is untested.
  - Test: stream at 2 kHz (`RATE 2000`). For a few minutes, in a loop, open and close the port, change the baud rate (`stty -F /dev/fsr_hand 9600`, then `115200`), and send `RATE`/`OS` changes. Also do a few 1200-baud touches, each followed by waiting for the bootloader to time out. `dmesg` must show no `cdc_acm` control-request errors (`failed to set dtr/rts`, timeouts).
  - If it does: `EXTRA_CFLAGS=-DCH32_USBFS_H2D_IN_HOLD=1 ./build.sh` builds the firmware with the workaround. The driver tests the macro with `#ifdef`, so TinyUSB needs no patch. That build passes all emulator tests (+444 bytes).

<!-- END FIRMWARE -->

## Known limitations and risks

- **Revision A has not been built.** All checks above pass, but no board exists yet. The first order should buy the $0.45 placement check.
- **MCU stock:** 748 pieces in JLC's shared pool on 2026-11-30 (a part listed in September 2026). Pre-order some (step 0). The pin-compatible fallback inside the family is none: the CH32X033F8P6 has the same package but a different pinout, the CH32X035G8U6 is a QFN-28 (new layout, X-ray fee).
- **The GH connectors are a GH-compatible clone**, not JST. JLC's footprint matches JST's land pattern exactly, but the fit and latch with your cables are only proven once the boards arrive; plug a cable into each connector on arrival.
- **Mating faces 0.525 mm inside the edge** instead of flush (mounting spec P5 asked for 0 to +0.5 mm overhang): the plug still goes in fully, and the saddle was designed from the as-built STEP file, so its grooves allow for it.
- **Tooling holes in three corners** instead of the positions suggested in [mounting spec P8](mechanical/MOUNTING_SPEC.md#5-pcb-constraints-binding-for-the-pcb-designer) (front centre and between the connectors): JLC ignores tooling holes that are not in opposite corners and then drills its own. The mount does not use them.
- **Status LED position:** (2.4, 1.0) in the rear-left corner instead of the suggested (4.0, 3.5), because the regulator shares that corner. It is still outside the USB plug's overmold and visible from above and behind.
- **Silkscreen:** the top shows `F1`–`F4` with a small arrow head pointing at each label's own connector (both labels of a side share the gap between that side's two connectors), a `+` at the 3.3 V pin of each connector, and `BOOT` beside the button. The finger names (`F1 THUMB` …) are on the bottom, next to each connector, because the top has no free space for the longer names. There are **no reference designators** on the board (no room at 1.0 mm text height): use the [board map](#board-map).
- **USB-C shell legs depend on the pin-in-paste remark** (as on the RP2040 board). On arrival, rock the connector gently: it must not move.
- **The 3.3 V pin of every FSR connector is the bare 3.3 V rail.** A shorted cable resets the board (see "FSR channels" above).
- **USB pair impedance** is not controlled (about 100–110 Ω differential on a 2-layer 1.6 mm board instead of 90 Ω). Harmless at full speed over 16–18 mm.
- **No VBUS fuse**, as on the reference designs: the PC's port limits the current.
- **Both LEDs are red**; tell them apart by position (status in the rear-left corner, power on the left edge).
- **The mount is not printed yet.** Every fit (pegs, screws, plugs, finger sweep, wrist roll, camera view) was computed against Pollen's and the SO-101's CAD ([fit report](mechanical/checks/fit_report.md)), not tried on a real hand. Peg diameter and insert holes may need a 0.1 mm tweak for your printer (`mechanical/src/params.py`).
- **The hand-eye camera loses the fingertips past about 30 % closure.** Above the knuckles, no pitch sees them once the hand is half closed: they curl under the backs of the fingers. The 45° bracket keeps the backs of the fingers in view; from there on the FSRs report the contact ([camera](mechanical/README.md#camera)).

Firmware items that only real boards can confirm are listed under [Not yet verified on hardware](#not-yet-verified-on-hardware).

## Licences

The board design (KiCad project, generator scripts, production files), the firmware sources, the mount and the documentation are MIT-licensed, like the rest of the picker project ([`LICENSE`](../../LICENSE)). Exceptions, with their notices in [`hardware/THIRD_PARTY.md`](../THIRD_PARTY.md):

- the KiCad library files in `hardware/lib/` stay under CC BY-SA 4.0 (KiCad's exception covers designs and files generated from them, such as the gerbers, the STEP file and the renders);
- the mount files are derived from Pollen Robotics' Amazing Hand CAD and carry its CC BY 4.0 attribution;
- the prebuilt firmware binaries also contain third-party code: TinyUSB (MIT), five newlib-nano string functions (SiFive, 2-clause BSD) and libgcc helpers (GCC Runtime Library Exception); the notices are in `hardware/THIRD_PARTY.md`.

The firmware contains no WCH code: its register header `src/port_ch32x035/regs/ch32x035.h` is written from WCH's reference manual.
