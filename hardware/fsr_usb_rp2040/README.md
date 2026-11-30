# FSR-USB RP2040: 4 fingertip force sensors → USB

> **This is the alternative design.** The project's main board is now the cheaper [CH32X035 board](../fsr_usb_ch32x035/README.md) (why: [Parts we chose and why](../docs/decisions.md)). This RP2040 board stays complete and usable: same USB protocol, same host software, and its firmware is fully tested in the rp2040js emulator. The overview of all the hardware is in the [hardware README](../README.md).

This is a small board for the Pollen **Amazing Hand** on the SO-101 arm. It reads four FSR400-type force sensors (F1..F4) and streams them to a Linux PC over USB-C.

- JLCPCB assembles every part. You only solder the FSR wires and plug in a cable.
- No programmer is needed, ever: the RP2040 has a USB bootloader in ROM, so you flash it by dragging a file onto a USB drive.

```
hardware/   KiCad project, production/ (gerbers, BOM, CPL for JLCPCB), renders/
firmware/   Pico-SDK firmware, prebuilt fsr_usb.uf2, build script, protocol spec, emulator test
../host/    Python reader library + CLI (fsr-hand), udev rule, tests (shared by both boards)
```

Commands in this README are run from this folder (`hardware/fsr_usb_rp2040/`).

<!-- ===================== HARDWARE SECTIONS (written by the hardware agent) ===================== -->
<!-- BEGIN HARDWARE -->
## Hardware

<p>
<img src="hardware/renders/top.png" width="32%" alt="top side">
<img src="hardware/renders/3d.png" width="34%" alt="3D view">
<img src="hardware/renders/bottom.png" width="32%" alt="bottom side (seen from below, mirrored)">
</p>

| | |
|---|---|
| Board | 33 × 35 mm, 2 layers, 1.6 mm FR-4, 1 oz copper, green, 3 × M2 mounting holes with no copper within 2.8 mm, 3 × 1.152 mm JLC tooling holes |
| Assembly | All 45 parts are SMD on the **top side**: JLCPCB "Economic" assembly. The USB-C shell legs are soldered in the same reflow (pin-in-paste, see USB-C below). You solder only the FSR wires. |
| Bottom side | The 3 SWD test pads, and labels: **F1..F4 with `IN` / `3V3`** at every FSR pad pair, the board name and the pin map |
| Edges (top view) | USB-C at the top edge, BOOT and RESET buttons on the left edge, FSR pads **F1..F4** on the right edge (F1 at the bottom, F4 at the top), mounting hole H3 on the right edge above F4 |
| Design files | `hardware/fsr_usb_rp2040.kicad_pro` (KiCad 10). All symbols, footprints and 3D models are inside `hardware/lib/`, so the project opens on any machine without setup. |
| Production files | `hardware/production/`: gerber zip, `bom_jlcpcb.csv`, `cpl_jlcpcb.csv`, the rotation table, the DRC report, and the schematic as a PDF (`fsr_usb_rp2040_schematic.pdf`) |

### Pin map (the firmware depends on it)

| Function | RP2040 | On the board |
|---|---|---|
| FSR F1, F2, F3, F4 | GPIO26, 27, 28, 29 = ADC0..3 | Pad pairs F1..F4, right edge |
| Status LED | GPIO25, active high | D3, red, label `GP25` |
| BOOT button | QSPI_SS, pulled to GND through 1 kΩ | SW1 `BOOT` |
| RESET button | RUN pulled to GND (10 kΩ pull-up R7) | SW2 `RESET` |
| SWD | SWCLK, SWDIO | Bottom pads TP1 `CLK`, TP2 `DIO`, TP3 `GND` (not populated) |
| Power LED | always on with 3.3 V | D2, red, label `PWR` |

### Circuit, and why it is built this way

- **RP2040 core = the Raspberry Pi "Minimal RP2040" reference design** (RPI-RP2040-MINIMAL R3, from the RP2040 hardware design guide, MIT licence). The **circuit** is the same, except that ADC_AVDD (pin 43) has its own filtered supply (see "ADC supply" below):
  - RP2040, W25Q128JVSIQ 16 MB QSPI flash, 12 MHz ABM8-272-T3 crystal with 2 × 15 pF and a 1 kΩ series resistor.
  - One 100 nF per IOVDD/DVDD pin, 1 µF on VREG_VIN and VREG_VOUT.
  - **Copied from the official board:** the copper inside the pin ring (the 3.3 V and 1.1 V areas, the two 1.1 V jumpers, the 9 vias in the exposed pad) and the crystal layout.
  - **Changed: the decoupling at the top-right corner.** On this board pin 43 is on the filtered +3V3A rail instead of +3V3, and the 27 Ω resistors are 0603 instead of 0402, so the corner was rearranged:

    | Capacitor | Pin | Centre-to-centre distance here | In the reference |
    |---|---|---:|---:|
    | C12, 1 µF on VREG_VIN, on its own 3.8 mm trace (RP2040 datasheet §2.9: "close to the chip's VREG_VIN pin") | 44 | 3.2 mm | 3.2 mm |
    | C11, 1 µF on VREG_VOUT | 45 | 2.8 mm | 2.9 mm |
    | C13, 100 nF on ADC_AVDD (+3V3A), at the chip corner | 43 | 1.1 mm | (pin 43 is plain 3.3 V there) |
    | C7, 100 nF on IOVDD | 42 | 3.2 mm | 3.0 mm |

    The other IOVDD/DVDD capacitors are 1.0–3.2 mm from their pins (C8 is shared by pins 48/49, as in the reference).
- **Crystal**: ABM8-272-T3 (12 MHz, 10 pF load, ≤50 Ω ESR), the crystal from the guide. JLC's only Basic 12 MHz crystal (C9002) has a 20 pF load and 80 Ω ESR. That is outside the guide's specification, so the oscillator might not start reliably. Keeping the right crystal costs the $3.07 Extended-part fee.
- **Flash**: the W25Q128JVSIQ is the only QSPI flash in JLC's Basic library, and the firmware's board file expects 16 MB.
- **USB-C**: a 16-pin USB 2.0 receptacle (C2765186, $0.07).
  - JLC has no Basic or Preferred USB-C connector. This is the cheapest Extended one that JLC places by machine, so there is no hand-soldering fee.
  - CC1 and CC2 each have their **own** 5.1 kΩ to GND (R1, R2). Type-C needs separate resistors, so C-to-C cables and chargers deliver 5 V; A-to-C cables work too.
  - 27 Ω series resistors on D+ and D− (R3, R4), as in the guide.
  - An **SRV05-4** ESD array (D1, Preferred part) sits right behind the connector. D+ and D− pass straight through between its pads, and VBUS goes to its clamp pin.
  - **Shell legs (mechanical strength):** the maker's recommended layout is for a 0.8 mm board, and the four shell legs are only about 1 mm long. On this 1.6 mm board they end inside their plated slots, so nobody can solder them from below.
    - The four slots therefore have openings in the **solder-paste stencil** (pin-in-paste, opening 0.1 mm larger than the pad).
    - JLC's top-side reflow solders the legs together with the 16 signal pins. Without this, the connector would hang on its 0.3/0.6 mm signal pads alone.
    - The slot pads are widened to a 0.25 mm copper ring around the 0.6 mm slots.
    - Step 3 of the ordering guide adds a one-line remark so JLC's engineer does not remove that paste.
- **3.3 V regulator**: XC6206P332MR-G (U3, Basic part), with 10 µF in and out. The guide uses a 1 A NCP1117, but this board needs far less current:

  | Load | Current |
  |---|---|
  | RP2040 (core + I/O + USB) | about 20–45 mA |
  | Flash, while writing | up to 25 mA |
  | 2 LEDs at 1.3 mA | 3 mA |
  | 4 FSRs, fully pressed | 0.6 mA |
  | **Total** | **about 30–60 mA typical, under 110 mA worst case** (rated 200 mA) |

  - **Dropout** is 250 mV at 100 mA, so 3.3 V holds down to VBUS ≈ 3.6 V. USB guarantees at least 4.4 V.
  - **Heat** is (5 V − 3.3 V) × 50 mA ≈ 0.09 W typical, about 0.2 W at the worst case; a SOT-23 can dissipate about 0.25 W.
  - The maximum input is 6 V, which covers USB's 5.25 V.
- **ADC supply (ratiometric)**: +3V3 → 33 Ω (R8) → **+3V3A**, with 4.7 µF (C14) next to R8 and 100 nF (C13) right at the ADC_AVDD pin. This RC filter has a corner at about 1 kHz.
  - The top of every FSR is fed from the same **+3V3A** node that is the ADC reference. Supply ripple and the regulator tolerance therefore cancel: the reading is `f/65520 = 22k / (22k + R_FSR)`.
  - At most about 1 mA flows through R8, so ADC_AVDD stays above 3.25 V. The ADC needs at least 2.97 V for full performance.
- **FSR channels** (×4): the FSR sits between +3V3A and IN_n.
  - **22 kΩ 1 % 0603** from IN_n to GND (R11..R14).
  - **100 nF X7R 0603** from IN_n to GND (C18..C21), placed at the RP2040 end of the trace.
  - The 100 nF also serves as a charge reservoir for the ADC's sampling capacitor, so the high source impedance causes no error.
  - It makes a low-pass filter of at least 72 Hz (22k × 100 nF = 2.2 ms with the FSR open; faster when pressed). That is plenty for fingertip forces and removes servo PWM noise picked up on the wires.
  - An unconnected channel reads about 0.
- **Buttons and LEDs**: BOOT (SW1) pulls QSPI_SS low through 1 kΩ (R6). RESET (SW2) pulls RUN low; RUN also has a 10 kΩ pull-up (R7). Both LEDs are red 0603 parts with 1 kΩ, about 1.3 mA each. The power LED costs only 2 solder joints extra, because its LED and resistor are already on the BOM.
- **Mounting holes: 3 × M2** (2.2 mm, non-plated, **not** connected to anything).
  - **Copper keep-out:** each hole has no copper within **2.8 mm of its centre, on both layers**. No track, via or ground pour of any net is there. Measured on the board file, the ground pour starts at r = 2.8 mm and the nearest track or via at r ≥ 2.96 mm.
  - **What that means for the screw:** an M2 pan head (ISO 7045, Ø 4.0 mm) or an M2 washer (ISO 7089, Ø 5.0 mm) only touches solder mask over bare FR-4. A metal screw therefore cannot connect the robot frame or servo ground to the USB ground, even if the mask wears through.
    - Do not use washers, standoffs or nuts larger than Ø 5.6 mm against the board. If you need larger ones, make them nylon.
    - The keep-out is part of the hole footprint, so it moves with the hole if you edit the board.
  - **Positions** in mm from the bottom-left corner (top view):
    - H1 (2.4, 32.2), top-left;
    - H2 (2.6, 2.1), bottom-left;
    - H3 (29.8, 21.9), on the right edge between the PWR LED and the F4 pads.
  - **Why M2, not M3:** an M3 screw head needs a free circle of about 6.5 mm, which costs too much of a 33 × 35 mm board.
  - **Why three:** three points define a plane and easily hold a 5 g board. The fourth corner is taken by the regulator (top-right) and the F1 pads (bottom-right). H3 uses the free strip on the right edge between the PWR LED and the F4 pads, so the three holes span the board.
  - **Fixing:** use M2 screws into heat-set inserts, or self-tapping screws into a 1.6–1.8 mm hole in the printed part.
- **Tooling holes: 3 × 1.152 mm** (TH1–TH3, non-plated, not connected). JLC's Economic assembly requires tooling holes. These follow JLC's help page *How to add tooling holes for PCB assembly order*:
  - a 1.152 mm round non-plated hole with 0.148 mm solder-mask expansion, so the mask opening is 1.448 mm on both sides;
  - in corners, as far apart as practical, in empty space away from traces.
  - **Positions** in mm from the bottom-left corner (top view), each 1.6 mm from the nearest edge:
    - TH1 (6.0, 33.4), top-left, right of H1;
    - TH2 (31.4, 33.4), top-right corner;
    - TH3 (20.6, 1.6), bottom edge, between the RUN and F1 traces.
  - The top-left and bottom-left corners are taken by the M2 holes. TH1 therefore sits right of H1, and TH3 uses the free strip on the bottom edge. The three holes span the board: TH1–TH3 are 35.0 mm apart (the diagonal pair), TH2–TH3 33.6 mm and TH1–TH2 25.4 mm.
  - **Copper keep-out:** r = 1.0 mm on both layers. The nearest copper is 0.42 mm from the hole edge; JLC's drawing asks for at least 0.248 mm. The footprint is generated by `scripts/generator/tooling_hole.py`.

**USB trace impedance, honestly:**
- On a 2-layer 1.6 mm board the ground plane is 1.5 mm away, so the D+/D− pair behaves as coplanar lines.
- The coupled sections (0.25 mm traces, 0.15 mm gap, GND pour beside them) come out at about **110 Ω differential** in a 2-D field solve, not 90 Ω. A real 90 Ω pair would need about 0.45 mm traces, which do not fit between the 0.4 mm-pitch RP2040 pins or the ESD pads.
- This board runs USB **full speed** (12 Mbit/s, rise times of 4–20 ns), and the whole pair is only 11–12 mm long (D+ 10.9 mm, D− 11.8 mm, a skew of about 6 ps). The pair is therefore electrically short and the mismatch does not matter. The RPi guide says the same about full-speed USB on thick 2-layer boards.

### Checks that were run

- **ERC:** 0 violations (`kicad-cli sch erc`).
- **DRC:** 0 violations, 0 unconnected pads, 0 schematic-parity issues, with zones refilled (`kicad-cli pcb drc --schematic-parity --severity-all`, report in `production/drc_report.txt`).
  - The design rules are JLC's 2-layer limits: 0.127 mm minimum track and gap, vias of at least 0.3/0.5 mm (most are 0.3/0.6 mm), and copper at least 0.3 mm from the edge.
  - `fsr_usb_rp2040.kicad_dru` adds JLC's rules: PTH hole to copper 0.28 mm, pad hole to hole 0.45 mm, SMD pad to pad 0.15 mm, NPTH to copper 0.2 mm, and silkscreen text at least 1.0 mm tall with 0.15 mm lines.
- **Netlist:** all 184 pins checked against the intended design.
- **CPL check:** every part's JLC library footprint was placed at the CPL position and rotation and compared with the board pads. All 45 parts land within 0.1 mm, with pin 1 and polarity correct.
  - Rotation corrections applied: SOT-23-3 +180°, SOT-23-6 +270°, SOIC-8 +270°, all others 0. See `production/jlc_rotation_table.csv`.
- **Mounting holes:** measured on the board. There is no copper within r = 2.8 mm of any hole, on either layer. The nearest track or via edge is at r ≥ 2.96 mm.
- **Tooling holes:** the NPTH drill file has the three 1.152 mm holes at the positions above. Both solder-mask gerbers have 1.448 mm openings there. The nearest copper is 0.42 mm from each hole edge, on both layers.
- **Silkscreen:** no label is closer than 0.15 mm to another silkscreen item or 0.28 mm to an assembled part. No via lies under any label: the generator keeps the GND stitching vias out of text areas.
- **USB-C shell legs:** the `F_Paste` gerber has openings over all four shell slots (1.3 × 2.4 mm and 1.3 × 2.1 mm).
- **Parts:** every part was checked twice on JLC's parts API on 2026-11-30 for stock, Basic/Preferred/Extended type and price. The BOM table below shows the later check.
- **Renders:** made with `hardware/scripts/make_renders.sh` and inspected visually. They are in `hardware/renders/`. The USB-C 3D model is LCSC/EasyEDA's model for this part, with its offset corrected. It is the body of the 6-pin variant; only the hidden rear pins differ. The body sits on the board, and its front face is 0.3 mm past the board edge, as in the drawing.

### Ordering at JLCPCB, step by step

Files to upload, all in `hardware/production/`:

| File | Where it goes |
|---|---|
| `fsr_usb_rp2040_jlcpcb_gerbers.zip` | "Add gerber file" (gerbers + drill, origin bottom-left) |
| `bom_jlcpcb.csv` | PCBA step, "BOM file" (Comment, Designator, Footprint, LCSC Part #) |
| `cpl_jlcpcb.csv` | PCBA step, "CPL file" (Designator, Mid X, Mid Y, Layer, Rotation; rotations already in JLC's convention) |

1. Log in at **jlcpcb.com**, click "Order now", then "Add gerber file" and choose the zip. JLC should detect **2 layers, 33 × 35 mm**.

2. **PCB options**. The defaults are right unless noted:

   | Option | Choose |
   |---|---|
   | Base material | FR-4 |
   | Layers | 2 |
   | Dimensions | 33 × 35 mm (detected) |
   | PCB qty | **5** (minimum; 2 or 5 of them get assembled, the rest come bare) |
   | Product type | Industrial/Consumer electronics |
   | Different design | 1 |
   | Delivery format | Single PCB (no panel needed for Economic assembly) |
   | PCB thickness | **1.6 mm** |
   | PCB color | **Green**. Other colours cost more and restrict Economic quantities. |
   | Silkscreen | White |
   | Material type | FR4 Standard TG 135–140 (default) |
   | Surface finish | **HASL (with lead)**, the cheapest. LeadFree HASL also works for a small extra charge. |
   | Outer copper weight | 1 oz |
   | Via covering | Tented |
   | Min via hole size/diameter | Keep the default **0.3 mm/(0.4/0.45 mm)** (see note below) |
   | Board outline tolerance | ±0.2 mm (default) |
   | Mark on PCB | Default (order number). JLC prints a small number in a free spot. Removing it costs extra. |
   | Electrical test | Flying probe (default) |
   | Gold fingers, castellated holes, edge plating | No |

   About the via option: the only holes smaller than 0.3 mm are the nine 0.25 mm vias in the RP2040 pad, on 0.6 mm copper. JLC only charges extra for 0.2–0.25 mm holes when the via diameter is below 0.45 mm.

3. Switch on **PCB Assembly**:

   | Option | Choose |
   |---|---|
   | PCBA type | **Economic** |
   | Assembly side | **Top side** |
   | PCBA qty | **2** or **5** |
   | Tooling holes | **Added by Customer**. Economic assembly requires tooling holes, and the board already has three to JLC's specification (TH1–TH3, see "Tooling holes" above); otherwise JLC adds its own wherever it chooses. No rails or fiducials are needed. |
   | Confirm parts placement | **Yes** ($0.45, recommended for the first order) |
   | Remark / order notes | Paste this: `J1 (USB-C): please keep the solder paste on the 4 shell-leg slots (pin-in-paste) so the shell legs are soldered in reflow.` |
   | Everything else | Default (no depanelling, no conformal coating, no extra photos) |

4. Click Next, upload **`bom_jlcpcb.csv`** and **`cpl_jlcpcb.csv`**, then click "Process BOM & CPL". Expect:
   - **20 BOM lines and 45 parts**, all matched to their LCSC numbers.
   - **3 marked Extended**: RP2040, crystal, USB-C. The SRV05-4 and the 27 Ω resistors show as "Preferred", which has no fee. Everything else is Basic.
   - J2–J5 (FSR pads), TP1–TP3 (SWD pads), H1–H3 (M2 holes) and TH1–TH3 (tooling holes) are left out on purpose. They are not assembled.
   - If a line shows a shortage, see the stock column of the BOM table below. The crystal has the smallest stock.

5. **Placement preview.** The CPL is already checked, but look at these before confirming:

   | Part | What to check |
   |---|---|
   | **U1** RP2040 | Pin-1 dot at the top-left corner, next to the "U1" label |
   | **U2** flash | Pin 1 at the top-left, at the silkscreen triangle |
   | **D1** SRV05-4 (below the USB-C) | Pin 1 at the top-left, at the silkscreen triangle |
   | **U3** regulator (top-right) | One pin at the top (VIN), two at the bottom. Pin 1 (GND) is the bottom-left one, at the triangle. |
   | **D2/D3** LEDs | The cathode (−) is on the side where the silkscreen bracket is closed: **D2 on the right, D3 at the bottom** |
   | **J1** USB-C | Opening facing the top board edge. The four shell legs sit in the four slots. |

   If a part shows up rotated, fix it in JLC's viewer and tell them in the order notes. Do not edit the CPL by hand without re-running the check.

6. Check the quote's fee lines against the cost table below. Expect an X-ray inspection line of $1.64 per RP2040. Add to cart and pay. PCB fabrication plus Economic assembly (1–3 days) typically take a few days, then shipping. On arrival, plug the board in. It shows up as the RPI-RP2 drive, then flash it as described in [Flashing the firmware](#flashing-the-firmware-drag-and-drop).

### Cost (JLCPCB fee schedule of Oct 22, 2026; part prices from JLC's API, 2026-11-30)

| Item | 2 boards | 5 boards |
|---|---:|---:|
| PCB: 5 pcs, 2 layers, 33 × 35 mm, 1.6 mm, green, HASL | $2.00 | $2.00 |
| Economic PCBA setup fee | $8.18 | $8.18 |
| Stencil | $1.53 | $1.53 |
| Extended-part fee: 3 × $3.07 (RP2040, crystal, USB-C) | $9.21 | $9.21 |
| Components, at JLC's minimum order quantities + attrition | $12.99 | $23.11 |
| SMT joints: 180 per board × $0.0016 | $0.58 | $1.44 |
| Confirm parts placement (optional) | $0.45 | $0.45 |
| X-ray inspection of the RP2040 (a QFN): $1.64 per RP2040 | $3.28 | $8.20 |
| **Total before shipping and import tax** | **$38.22** | **$54.12** |
| **Per assembled board** | **$19.11** | **$10.82** |
| Total if the quote leaves X-ray out | $34.94 | $45.92 |
| Total if the quote also X-rays the crystal (+$1.64 per board) | $41.50 | $62.32 |

- **What is not included:** shipping and VAT/customs, which depend on the country.
- **Without the placement check**, subtract $0.45: $37.77 and $53.67.
- **Why X-ray is in the total:** the RP2040 is a QFN (LQFN-56), and JLC's own pages say QFN parts are X-rayed:
  - The fee page this table uses (*PCB Assembly Cost*, last updated Oct 22, 2026) says: "X-ray inspection is required for components such as BGA, QFN, and other leadless packages whose solder joints are not visible after SMT assembly."
  - The FAQ on JLC's PCBA capabilities page says: "If such components are detected in your BOM, X-ray inspection is automatically applied by the system during production."
  - The fee is per X-rayed part, $1.64 each for 1–10 parts. That makes it $1.64 per board here.
  - The 3225 crystal is leadless too (four pads under the body), so the quote may X-ray it as well: see the last row.
  - Against this, on 2026-11-30 JLC's part data has its X-ray flag (`xrayFlag`) off for every part on this BOM, the RP2040 included. JLC's capability table also says X-ray is done "only for certain parts, such as BGA". If the quote leaves X-ray out, the "leaves X-ray out" row applies.
  - The quote lists the X-ray fee before you pay.
- **Components line:** it adds JLC's attrition (spare) count on top of the minimum order quantity. If JLC counts the spares toward the minimum instead, the line is $1.26 lower at 2 boards ($11.73 instead of $12.99) and $0.60 lower at 5 boards. Prices are from JLC's API on 2026-11-30 and move by a few tenths of a cent per part with the exchange rate. Each total is the sum of the cent-rounded lines.
- **Fixed costs:** setup, stencil and Extended fees add up to $18.92 per order. That is why 5 boards cost only about $16 more than 2.
- **Biggest part costs:** the flash ($2.15 each), the RP2040 ($1.09), and the crystal (5 pcs minimum, $1.99 per order).
- **Savings considered and rejected:**
  - A Basic 12 MHz crystal (outside the guide's specification).
  - A smaller Extended flash, such as the W25Q80 (C98163, $0.92). It adds the $3.07 fee, saves about $3 only at 5 boards, and needs a firmware change.

**BOM** (stock and unit price from JLC, 2026-11-30):

| Ref | Part | MPN | LCSC | JLC type | Stock | $/pc |
|---|---|---|---|---|---:|---:|
| U1 | RP2040 MCU, LQFN-56 7×7 | RP2040 | C2040 | Extended | 87 055 | 1.089 |
| U2 | 16 MB QSPI flash, SOIC-8 208 mil | W25Q128JVSIQ | C97521 | Basic | 112 040 | 2.149 |
| U3 | 3.3 V 200 mA LDO, SOT-23 | XC6206P332MR-G | C5446 | Basic | 460 150 | 0.132 |
| Y1 | 12 MHz crystal, 10 pF, 3225 | ABM8-272-T3 | C20625731 | Extended | 14 644 | 0.397 |
| J1 | USB-C receptacle, 16-pin | TYPE-C 16PIN 2MD(073) | C2765186 | Extended | 960 561 | 0.073 |
| D1 | 4-ch ESD array, SOT-23-6 | SRV05-4 | C7420376 | Preferred | 534 268 | 0.085 |
| D2, D3 | Red LED 0603 | KT-0603R | C2286 | Basic | 8.3 M | 0.008 |
| SW1, SW2 | Tact switch 5.1 × 5.1 mm SMD | TS-1187A-B-A-B | C318884 | Basic | 602 756 | 0.020 |
| C1, C2 | 10 µF 25 V X5R 0805 | CL21A106KAYNNNE | C15850 | Basic | 9.7 M | 0.030 |
| C3–C10, C13, C15 | 100 nF 16 V X7R 0402 | CL05B104KO5NNNC | C1525 | Basic | 27 M | 0.003 |
| C11, C12 | 1 µF 25 V X5R 0402 | CL05A105KA5NQNC | C52923 | Basic | 10.7 M | 0.005 |
| C14 | 4.7 µF 10 V X5R 0402 | CL05A475MP5NRNC | C23733 | Basic | 5.0 M | 0.010 |
| C16, C17 | 15 pF C0G 0402 | 0402CG150J500NT | C1548 | Basic | 1.27 M | 0.002 |
| C18–C21 | 100 nF 50 V X7R 0603 (FSR filter) | CC0603KRX7R9BB104 | C14663 | Basic | 47 M | 0.005 |
| R1, R2 | 5.1 kΩ 1 % 0402 (CC1, CC2) | 0402WGF5101TCE | C25905 | Basic | 5.0 M | 0.001 |
| R3, R4 | 27 Ω 0603 (USB series) | 0603WAF270JT5E | C25190 | Preferred | 669 614 | 0.002 |
| R5, R6, R9, R10 | 1 kΩ 1 % 0402 | 0402WGF1001TCE | C11702 | Basic | 25 M | 0.001 |
| R7 | 10 kΩ 1 % 0402 (RUN pull-up) | 0402WGF1002TCE | C25744 | Basic | 31 M | 0.001 |
| R8 | 33 Ω 1 % 0402 (ADC supply filter) | 0402WGF330JTCE | C25105 | Basic | 3.7 M | 0.001 |
| R11–R14 | 22 kΩ 1 % 0603 (FSR pull-downs F1..F4) | 0603WAF2202T5E | C31850 | Basic | 1.9 M | 0.004 |
| J2–J5, TP1–TP3, H1–H3, TH1–TH3 | FSR pads, SWD pads, M2 holes, tooling holes | not assembled | | | | |

**Ordering with a different pull-down value:** in `bom_jlcpcb.csv`, change the LCSC number on the `R11,R12,R13,R14` line. Basic 0603 1 % options:

| Value | LCSC |
|---|---|
| 10 kΩ | C25804 |
| 18 kΩ | C25810 |
| 47 kΩ | C25819 |
| 100 kΩ | C25803 |

To use a different value per finger, split the line. How to choose the value, and how to swap it later by hand (R11 = F1 … R14 = F4), is described in [Changing the 22 kΩ pull-down resistors](#changing-the-22-kω-pull-down-resistors).

### Soldering the FSRs

Each finger has a pad pair on the right edge: **F1** (bottom) … **F4** (top). In each pair:
- the **square outer pad is `3V3`**;
- the **round inner pad is `IN`**.

Both sides are labelled:
- **Top:** the finger number is printed above the round `IN` pad, and `3V3` above the square pad.
- **Bottom** (where you solder): `F1`..`F4` beside each pair, and `IN` / `3V3` above the pads.

The pads have 1.0 mm holes at 2.54 mm pitch. The pairs are 5.08 mm apart.

1. **Polarity:** an FSR has no polarity. Its two leads go to the two pads of **one** pair, either way round.
2. **Wire:** use 2-core, 28–30 AWG stranded silicone wire, twisted, and as short as practical. Route it away from the servo motor cables. These are 22 kΩ nodes, so they pick up noise like an antenna.
3. **At the FSR:** the FSR 400 tail is plastic.
   - Solder to its tabs quickly, with little solder, and keep the iron off the tail itself.
   - Or use crimp connectors (Amphenol "Clincher" or DuPont-style), which need no heat.
   - The [FSR wiring guide](../docs/fsr_wiring.md) covers the tail joint, strain relief and routing along the finger in detail (written for the CH32 board's plug-in cables, but the sensor end is the same).
4. **At the board:**
   - Push the stripped wire through from the top and solder it on the **bottom**. That keeps the iron away from the small resistor and capacitor next to each pad.
   - **Pluggable instead:** a 2-pin 2.54 mm pin header fits each pair, and a 2-pin Dupont housing plugs onto it.
   - **Board-mounted JST-XH sockets do not fit.** Their 7.4 × 5.75 mm housings are wider than the 5.08 mm pair spacing, so neighbours overlap. They would also overhang the right board edge and sit on the 22 kΩ resistors.
   - **For JST-XH**, use a short pigtail instead: solder two wires to the pads, and crimp the JST-XH housing onto their ends.
5. **Strain relief:** put a dab of hot glue or silicone where the wires enter on the top side, or tie them to a mounting screw. Otherwise flexing breaks the strands at the joint.
6. **Insulate:** the `3V3` pads are the filtered ADC supply. A short to GND or to the robot frame overloads the 33 Ω resistor R8 (it may burn open, after which all readings are wrong). Cover the joints with heat-shrink or glue.
7. **Test:**
   - With a multimeter, an untouched FSR reads over 1 MΩ between the two pads of its pair, and the value drops when you press it.
   - Then run `fsr-hand stream`: the pressed finger rises, and an unused channel stays near 0.

### SWD debugging (optional)

The bottom side has three 1.0 mm pads: **TP1 = SWCLK, TP2 = SWDIO, TP3 = GND**, 2.6 mm apart. They are meant for pogo pins or three soldered wires to a Raspberry Pi Debug Probe or any CMSIS-DAP probe:

```bash
openocd -f interface/cmsis-dap.cfg -f target/rp2040.cfg -c "adapter speed 5000"
```

The board is powered from USB while debugging. Normal use and flashing never need SWD.

### Editing the design

- **To edit:** open `hardware/fsr_usb_rp2040.kicad_pro` in KiCad 10 or newer.
- **After editing the board in KiCad**, regenerate the production files:
  ```bash
  python3 hardware/scripts/make_production.py
  ```
  It runs DRC (and stops unless there are 0 errors and 0 unconnected items), then writes the gerbers, drill files, zip, BOM and CPL, applying the JLC rotation table.
- **Renders:** `bash hardware/scripts/make_renders.sh` re-creates `hardware/renders/` (top, bottom, 3D) with KiCad's raytracer.
- **How the design was made:** a generator in `hardware/scripts/generator/`. `design.py` lists every part, LCSC number and net; `layout_place.py` and `layout_route.py` hold the placement and routing.
  - `hardware/scripts/generator/rebuild.sh` rebuilds the schematic and board from these files. The result is deterministic, and the script re-runs ERC, the netlist check, DRC/production and the CPL check.
  - Use it **or** hand-editing in KiCad, not both: rebuilding overwrites `.kicad_sch` and `.kicad_pcb`.
  - With `--lib` it also rebuilds `lib/` and the project file from the upstream sources (the Raspberry Pi minimal design, the KiCad libraries and the EasyEDA models). That needs those downloads in `$FSR_UPSTREAM/dl_*`.

### Known limitations and risks

- **This is revision 1.0 and has not been built yet.** The circuit core is the Raspberry Pi reference design, and all checks above pass, but no board has been tested.
- **USB pair impedance is about 110 Ω, not 90 Ω.** This is harmless at full speed over 12 mm (see above).
- **No VBUS fuse.** As in the RPi reference design, the PC's port limits the current. The CC pins are not on the ESD array; D+, D− and VBUS are.
- **The `3V3` FSR pads are unprotected.** A hard short to GND overheats R8 (33 Ω, 0402). The board keeps running, but the readings are wrong until R8 is replaced.
- **Crystal stock is the smallest** (about 14.6 k at JLC). If it runs out, use another 12 MHz 3225 crystal with about 10 pF load and ≤50 Ω ESR, and keep the 15 pF capacitors.
- **The X-ray fee is decided by JLC's quote.** The totals above include $1.64 per board for the RP2040, because JLC's fee page and FAQ say QFN parts are X-rayed. If the quote also X-rays the crystal, it is $3.28 per board. If it X-rays nothing, it is $0.
- **The USB-C shell legs depend on the pin-in-paste openings.** If JLC's engineer removes that paste, the connector is held only by its 16 SMD pins. The zip ties then carry the cable load.
  - On arrival, try to rock the connector gently with a fingernail. It should not move.
  - If it does, you can still flow some solder into the four slots from the bottom with a fine tip. It reaches the leg ends 0.6 mm in.
  - The ordering remark in step 3 asks JLC to keep the paste.
- **Both LEDs are red.** They are the cheapest Basic LED, and a second colour would add a BOM line but no fee. Tell them apart by position: PWR at the top-right, GP25 next to the RP2040.
<!-- END HARDWARE -->

<!-- ===================== FIRMWARE / USAGE SECTIONS (written by the firmware agent) ===================== -->
<!-- BEGIN FIRMWARE -->
## Flashing the firmware (drag and drop)

A board fresh from JLCPCB has empty flash. The RP2040 then **starts in its ROM bootloader by itself**.

1. Plug the board into the PC with a USB-C cable (C-to-C or A-to-C both work).
2. A USB drive called **`RPI-RP2`** appears. On a desktop it mounts by itself, usually at `/run/media/$USER/RPI-RP2` or `/media/$USER/RPI-RP2`.
3. Copy **`firmware/fsr_usb.uf2`** onto it, either with the file manager or from a terminal:
   ```bash
   cp firmware/fsr_usb.uf2 /run/media/$USER/RPI-RP2/
   ```
4. The drive disappears and the board restarts as the sensor. Its LED gives a short flash every 2 s.

**Headless PC (no auto-mount):** mount the drive yourself:

```bash
lsblk                       # find the ~128 MB "RPI-RP2" disk, e.g. sda
sudo mount /dev/sda1 /mnt && sudo cp firmware/fsr_usb.uf2 /mnt/ && sudo umount /mnt
```

Alternatively, if you have **picotool** (optional, never needed): `picotool load -x firmware/fsr_usb.uf2`. Where to get it:
- `firmware/build.sh` builds it, as `~/.cache/fsr_usb_rp2040-tools/picotool-2.3.1/picotool/picotool`;
- it is in the AUR (package `picotool`, version 2.3.1 on 2026-11-30), not in the Manjaro/Arch repositories;
- or build it from <https://github.com/raspberrypi/picotool>.

For `picotool` without sudo, install the udev rule (below); it covers the bootloader's USB ID too.

**Updating later: no button needed.** The running firmware can be told to jump back into the bootloader. Any of these works, then repeat step 3:

```bash
fsr-hand boot                 # Python tool (../host/), or:
echo BOOT > /dev/fsr_hand     # (or /dev/ttyACM0)
stty -F /dev/ttyACM0 1200     # "1200-baud touch", the Arduino convention
picotool load -f -x firmware/fsr_usb.uf2   # optional picotool (see above): reboots, flashes and starts it
```

**If the firmware is ever broken** (for example, it does not appear over USB): hold **BOOT**, press and release **RESET**, then release BOOT. Re-plugging the cable while holding BOOT also works. The RPI-RP2 drive comes back; the ROM bootloader cannot be erased.

> Status: `fsr_usb.uf2` (firmware 1.1.0) builds reproducibly and passes an automated test in the **rp2040js** RP2040 emulator (36 checks, see [Tests](#tests)). It has **not yet run on a real board**: the board does not exist yet. Two things the emulator cannot show are the real ADC noise and the flash unique ID (the emulator reports `0000000000000000`).

## What the PC sees

| | |
|---|---|
| USB device | `2e8a:000a`, manufacturer `fsr_usb_rp2040`, product **`FSR Hand Sensor`**, serial number = the flash chip's unique ID (16 hex digits, different on every board) |
| Driver | Linux's built-in `cdc_acm`: **`/dev/ttyACM0`** (or ACM1, …). No driver to install. |
| Stable names (always) | `/dev/serial/by-id/usb-fsr_usb_rp2040_FSR_Hand_Sensor_<SERIAL>-if00` |
| With the udev rule | **`/dev/fsr_hand`**, plus `/dev/fsr_hand_<SERIAL>` for each board |
| Second interface | The Raspberry Pi "reset" interface, so `picotool` can reboot it |
| In bootloader mode | `2e8a:0003` "RP2 Boot": the RPI-RP2 drive plus picotool's PICOBOOT interface |

Check with `dmesg -w` while plugging in. It should show `Product: FSR Hand Sensor`, `SerialNumber: …` and `cdc_acm …: ttyACM0: USB ACM device`.

Install the udev rule once. It creates `/dev/fsr_hand`, makes the port readable without being in the `dialout`/`uucp` group, and tells ModemManager to leave the port alone:

```bash
sudo cp ../host/70-fsr-hand.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger    # then re-plug the board
```

## Reading the data

### Quick look, no software

```bash
cat /dev/fsr_hand          # Ctrl-C to stop
```

```

# FSR Hand Sensor fw 1.1.0 serial E6614103E7452D2F board FSR-USB-RP2040 (type HELP)
# seq,t_us,f1,f2,f3,f4
40211,201060000,0,1834,40211,65520
40212,201065000,0,1840,40190,65520
```

- There is one line per sample, 200 per second by default: `seq,t_us,f1,f2,f3,f4`. All lines that are not data start with `#`.
- **`f1..f4`** are raw counts from **0 to 65520**:
  - 0 means no force (open FSR).
  - 65520 means the pin is at 3.3 V (FSR shorted).
  - The reading is **ratiometric**: `f/65520 = 22k / (22k + R_FSR)`. The ADC reference and the FSR supply are the same 3.3 V node, so supply noise and tolerance cancel out.
- **`seq`** counts frames. It goes up by exactly 1, so **a jump means samples were lost**. That happens while no program has the port open, or when the PC reads too slowly.
- **`t_us`** is the board's clock in µs at the middle of the sample. It is exactly 5000 µs apart at 200 Hz and wraps every 71.6 min.
- The board **only sends while a program has the port open**. Every time a program opens the port, the board starts with an empty line and the `#` banner.
  - It throws away anything it had queued, even if the previous program had stopped reading before it exited.
  - At most one USB packet (≤ 64 bytes, often a cut-off sample line) that was already on its way can arrive before the banner. The Python reader skips it.
- If `cat` shows odd extra lines, run `stty -F /dev/fsr_hand raw -echo` once per plug-in. By default Linux echoes everything back to the board. The firmware ignores the echo, but `raw -echo` is cleaner.

**Settings** are sent as text lines. They are not saved: every power-up starts at 200 Hz CSV.

```bash
echo "RATE 500" > /dev/fsr_hand       # 1..2000 Hz
echo "INFO"     > /dev/fsr_hand       # reply appears in the cat window
picocom --echo /dev/fsr_hand          # interactive: type HELP, INFO, RATE 100 ... (Ctrl-A Ctrl-X quits)
```

| command | what it does |
|---|---|
| `INFO` | Firmware version, USB serial, rate, oversampling, pin map, counters |
| `STATS` | Counters on one line: frames, sent, dropped (`drop_usb`, `no_host`), internal errors, `reply_overflow` |
| `RATE <hz>` | Output rate, 1–2000 Hz (default 200) |
| `OS <n>` | ADC samples averaged per finger per output sample: 1, 2, 4 … 256 (default 16). Adjusted automatically if the rate needs it. The output scale stays 0..65520. |
| `MODE CSV` / `MODE BIN` | Text (default) or compact binary frames with a CRC |
| `STOP` / `START` | Pause or resume streaming |
| `CLEAR` | Clear the error LED and counters |
| `BOOT` | Reboot into the UF2 bootloader (the RPI-RP2 drive) |
| `REBOOT` | Normal restart |

Send one command at a time. If a single write holds so many commands that their replies exceed 3 kB, for example six `HELP`s and an `INFO`, the board cuts the replies. It then sends `# ERR reply overflow: output truncated ...` and counts the dropped lines in `STATS` (`reply_overflow`).

The byte-level format (including binary mode) is in [`firmware/PROTOCOL.md`](firmware/PROTOCOL.md).

### Python (recommended)

[`../host/`](../host/README.md) contains the **`fsr_hand`** package, shared by both boards. It needs Python ≥ 3.8 and `pyserial`, plus `matplotlib` for plotting.

**Install.** Manjaro/Arch (and Debian 12+, Ubuntu 23.04+) refuse a plain `pip install` into the system Python, with `error: externally-managed-environment`. Use a virtual environment, which keeps everything in one folder:

```bash
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e '../host[plot]'    # from this folder; [plot] adds matplotlib
source ~/.venvs/fsr/bin/activate                    # in each new terminal; or call ~/.venvs/fsr/bin/fsr-hand directly
```

**Without installing anything:** use the distribution's packages and run the package from `../host/`.

```bash
sudo pacman -S python-pyserial python-matplotlib    # Debian/Ubuntu: sudo apt install python3-serial python3-matplotlib
cd ../host && python3 -m fsr_hand list              # "fsr-hand X" becomes "python3 -m fsr_hand X"
```

Both ways were tested on Manjaro with Python 3.14. Then:

```bash
fsr-hand list                       # connected boards: port + serial number
fsr-hand info
fsr-hand stream                     # print samples, raw counts
fsr-hand stream --units kohm        # FSR resistance (assumes the 22 k pull-downs; --rpd to change)
fsr-hand record grip.csv --duration 30 --rate 500
fsr-hand plot                       # live plot of the 4 fingers
fsr-hand --fake plot                # same without hardware (simulated board)
```

The library finds the board by its USB VID/PID and product string, or by serial number when several are plugged in, and falls back to `/dev/fsr_hand`. A background thread reads continuously, so the board never has to drop data because your control loop was busy.

```python
from fsr_hand import FsrHand

with FsrHand.open() as hand:                    # or FsrHand.open(serial_number="E6614103E7452D2F")
    print(hand.info()["fw_version"], hand.serial_number)
    hand.set_rate(200)

    # control loop: just take the newest sample
    s = hand.latest()                           # None until the first sample arrives
    if s is not None:
        f1, f2, f3, f4 = s.values               # raw 0..65520
        print(s.t_host, s.ratio)

    # logging: every sample, in order, with loss detection
    for s in hand.iter_samples(duration=5.0):
        if s.dropped:
            print("lost", s.dropped, "samples")
        print(s.seq, s.t_dev_us, s.t_host, s.values)
```

The reader:

- handles CSV and binary, even mixed in one stream;
- unwraps the 32-bit `seq`/`t_us` counters;
- counts lost samples;
- detects a board reboot and reconnects by itself after an unplug or a `BOOT`.

`hand.host_stats()` shows its counters.

### Timestamps

Each `Sample` carries two timestamps:

- **`t_dev_us`** is the board's own clock. The ADC is paced by the crystal, so the spacing is exact with zero jitter. Use it for anything that depends on the time between samples, such as derivatives or filters.
- **`t_host`** is the same moment translated to the PC clock (`time.time()` by default; pass `clock=time.monotonic` to `FsrHand` for monotonic time). Use it to line the forces up with camera frames or motor commands.

How `t_host` is estimated:

- USB can only delay data, never deliver it early. The reader therefore tracks the *lower envelope* of "arrival time − device time" over a 30 s window.
- It fits a line through that envelope, which also follows the crystal drift between the two clocks (typically tens of ppm). It shifts by the known half-window so that `t_host` marks the middle of the sample.
- It recovers by itself from jumps of the PC clock (NTP, suspend).

In the tests (simulated USB with 1 ms polling and 2 ms random delay), `t_host` lands **0.05–1.3 ms late** after the first ~10 s. Timestamping on arrival instead is 4–12 ms late, with jitter. Over the first seconds the estimate is coarser (about 1 ms) while drift is still unknown.

## LED

| status LED (GPIO25) | meaning |
|---|---|
| short flash every 2 s | Firmware running, no program has the port open |
| fast blink (4 Hz) | Streaming to a program |
| **solid on** | Error latched (USB data loss inside the board, ADC/DMA fault, or a watchdog reset after a firmware hang). See `fsr-hand stats`; `CLEAR` resets it. |
| off | No power, or in the bootloader before any USB activity |
| flickers in bootloader mode | Reached via `BOOT`/`fsr-hand boot` |

The power LED (if fitted) is on whenever the board has 3.3 V.

## Calibration

The board measures **resistance**, not force. An FSR's force→resistance curve varies from part to part (Interlink's datasheet: ±6 % within one batch; its Integration Guide puts the force accuracy of an FSR system at about ±6 % to ±50 %, depending on the mechanics). It also depends strongly on how the sensor is mounted: the curvature and the preload of the TPU fingertip shell shift the zero and shrink the range. So calibrate **each finger as mounted in the hand**.

**Conversions** (in `fsr_hand.calib`, R_pd = 22 kΩ):

```
ratio   = f / 65520                    = R_pd / (R_pd + R_FSR)
R_FSR   = R_pd * (65520/f - 1)         # ohm, infinite when f = 0
G_FSR   = 1/R_FSR                      # conductance; roughly proportional to force over the useful range
```

Interlink's [Integration Guide](https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf) notes that "the FSR resistance is roughly inversely proportional to applied force" (§7, step 4), so the conductance rises roughly in proportion to the force. This is why the calibration fits force against conductance.

**The model.** A fingertip shell usually presses on its FSR even when nothing touches it (preload). The no-load conductance G0 is then far above 0, for example 40 µS (25 kΩ), and on a stiff shell a 100 g weight may add only a few µS. So the calibration works relative to G0:

- It fits a power law `F = a·(G − G0)^b` when you give 3 or more weights, otherwise a line `F = k·(G − G0)`. Either way F(G0) = 0.
- It reports 0 N up to G0 plus a small dead band. The band is 3 × the noise of single no-load readings, but at least 5 % and at most 20 % of the lightest weight's rise (G − G0). So the lightest weight never reads 0 N.

**Procedure** (about 5 minutes per finger, with a kitchen scale, ideally 0.1 g resolution):

1. Mount the FSRs exactly as they will be used. Open the hand.
2. Run `fsr-hand calibrate --channel 1 --out cal.json` for the first finger. For every other finger add `--update`: `fsr-hand calibrate --channel 2 --update --out cal.json` (see step 6).
3. With no load, press Enter. The tool averages 2 s and records the zero (preload) reading G0 and its noise.
4. Press the fingertip onto the scale and hold it steady. Type the gram reading and press Enter; the tool averages 2 s of data. Repeat for about 5 forces across the range you care about. For raspberries that is roughly 20–500 g (0.2–5 N). Include a light one (about 20 g), so that contact detection is calibrated too.
   - A point that is not above the no-load reading is rejected. Either the weight is not pressing on the sensor, or something was pressing on it during step 3.
   - A reading of 0 (no contact) or 65520 (saturated) is rejected with a hint.
   - If a heavier weight reads lower than a lighter one, the tool warns. Type `u` to drop the last point.
5. Press Enter on an empty line to finish. The tool fits the model and prints the force it gives back for every weight (here from a `--fake` run):
   ```
   fit F1: F = 0.008887 * (G - 40 uS)^1.048, 0 N up to 40.96 uS
       mass g   force N      G uS   G-G0 uS     fit N    error
         20.0     0.196    59.139    19.139     0.196    -0.1 %
        100.0     0.981   131.190    91.189     1.006    +2.6 %
        200.0     1.961   205.875   165.874     1.884    -3.9 %
        500.0     4.903   459.089   419.088     4.977    +1.5 %
   saved cal.json
   ```
   - It **does not save** a fit that gives 0 N for any weight, or whose force falls as the conductance rises. Add weights, drop a bad point with `u`, or quit with Ctrl-D.
   - It asks `Save anyway? [y/N]` if a weight comes out more than 30 % off, or if the exponent b is outside 0.5–2 (an FSR is close to 1). The usual causes are a weight that is not centred, a mistyped mass, or a finger that moved.
   - If there are not enough loaded points yet, it asks for another weight. Ctrl-D quits without saving.
6. Repeat for `--channel 2..4` with `--update`, so each finger is added to the same `cal.json` and the others are kept. If that file does not exist yet, it is created. Without `--update`, `calibrate` refuses to touch an existing file, before any measuring (`error: cal.json exists: use --update to add/replace F2 in it, or --force to start a new file ...`), so a forgotten `--update` cannot wipe the fingers already done. `--force` starts a new file and drops them. An `--out` that cannot be written (a read-only file, a missing or read-only folder) is also refused before any measuring.
7. Use it with `fsr-hand stream --units newton --cal cal.json`, or in Python:
   ```python
   from fsr_hand import Calibration
   cal = Calibration.load("cal.json")
   forces_N = cal.force_n(sample.values)
   ```

To try the procedure without hardware, run `fsr-hand --fake calibrate --channel 1 --out test.json`. It simulates a preloaded fingertip that gets the mass you type.

**Files made before host software 1.1.0** used a 0 N threshold of 1.5 × G0 and a power law on G itself. With a preloaded sensor, such a file can report 0 N at every calibrated load. `--units newton` prints a warning for each finger whose file maps its own calibration weights to 0 N. Its power laws (and lines with a fitted intercept, from 2 or more weights) also **cannot be re-zeroed**: such a law has no measured G0 to move, so `cal.rezero()` refuses it with a `ValueError` and changes nothing (host 1.1.0 moved it anyway and silently changed the forces). `cal.check()`, `--units newton` and `calibrate --update` warn "made before host 1.1.0 ... recalibrate to use re-zero". Calibrate that finger again with `--update`. Since host 1.2.0, `cal.json` has `"format": 2` and a `"zero"` per finger (`relative`: can be re-zeroed; `absolute`: a pre-1.1.0 finger, or a fit made in Python without a no-load point). Older files are still read, and each finger is classified from its stored points. A `ChannelCal` made in Python without `zero=` is classified the same way (a law with no stored points is `absolute`), so `rezero()` never moves a law that is not relative to a no-load reading.

**What to expect:**

- FSRs give contact detection from about 0.2–0.5 N and force to roughly ±20–30 % after calibration.
- They also have hysteresis (about 10 %) and creep (drift of a few % under a constant load) (FSR 400 datasheet).
- **Re-zero whenever the hand is open.** The preload drifts with temperature and as the shell creeps. With nothing touching the fingertips, average about 0.2 s of samples and pass the result to `cal.rezero()`. It moves G0 and the 0 N band to the current reading and keeps the fitted sensitivity. It raises `ValueError` and changes nothing if a finger it should move was made before host 1.1.0 (see above):
  ```python
  import time
  from fsr_hand.calib import mean_values
  hand.clear(); time.sleep(0.2)
  cal.rezero(mean_values(hand.read_all()))   # all calibrated fingers; channels=[0] for F1 only
  ```
- Don't ask the FSRs for more than "contact / light / firm".

## Changing the 22 kΩ pull-down resistors

The 22 k resistors set where the sensors are most sensitive.

- **Which part:** each finger has one 0603 resistor from its input to GND: **R11 (F1), R12 (F2), R13 (F3), R14 (F4)**, next to the F1..F4 pads. The 100 nF next to each one (C18–C21) stays.
- **Rule of thumb:** the output changes fastest when `R_FSR ≈ R_pd`. Measure the FSR resistance at the lightest and at the firmest force you care about (`fsr-hand stream --units kohm`), then use the geometric mean: `R_pd ≈ √(R_light × R_firm)` (`fsr_hand.calib.best_pulldown()`).
  - **Larger R_pd** (47 k, 100 k) gives more sensitivity at light touch but saturates earlier.
  - **Smaller R_pd** (10 k) gives more range at high force.

Raw value for a given FSR resistance (`fsr_hand.calib.value_for_resistance`):

| R_FSR | 10 kΩ pull-down | **22 kΩ (fitted)** | 47 kΩ | 100 kΩ |
|---|---|---|---|---|
| 10 MΩ (no touch) | 65 | 144 | 307 | 649 |
| 1 MΩ | 649 | 1 410 | 2 941 | 5 956 |
| 100 kΩ | 5 956 | 11 815 | 20 949 | 32 760 |
| 30 kΩ | 16 380 | 27 720 | 39 993 | 50 400 |
| 10 kΩ | 32 760 | 45 045 | 54 025 | 59 564 |
| 3 kΩ | 50 400 | 57 658 | 61 589 | 63 612 |
| 1 kΩ | 59 564 | 62 671 | 64 155 | 64 871 |

- **Swapping a resistor:** any 0603 1 % thick-film resistor works. Use two soldering irons, or one iron with a blob of solder on both pads, to lift the old one, then solder the new one. No firmware change is needed.
- **Tell the PC software:** pass `--rpd 47000` to `fsr-hand ... --units kohm|us`, or use `Calibration.with_pulldown(47000)`. `calibrate --rpd` stores the value per finger in `cal.json`.
- **Re-calibrate** that finger afterwards.

## Building the firmware yourself (optional)

The prebuilt `firmware/fsr_usb.uf2` is all you need. To change the code:

```bash
cd firmware && ./build.sh          # downloads pinned tools into ~/.cache/fsr_usb_rp2040-tools (≈1.2 GB), no root needed
./build.sh --check                 # also rebuilds in another directory and checks the .uf2 is bit-identical
```

`build.sh` downloads exactly these versions and checks their SHA-256 or git commit:

- Arm GNU Toolchain 14.2.rel1
- pico-sdk 2.3.1, with its TinyUSB 0.18 submodule
- picotool 2.3.1

The pinned versions and the hash of the shipped UF2 are in `firmware/VERSIONS.txt`. A ready-to-use picotool is left at `~/.cache/fsr_usb_rp2040-tools/picotool-2.3.1/picotool/picotool`. Set `TOOLS_DIR=...` to keep the tools somewhere else.

Source layout:

| file | what it does |
|---|---|
| `src/sampler.c` | ADC round-robin plus two chained DMA channels, a boxcar average over each frame, computed timestamps |
| `src/main.c` | USB output, commands, LED, watchdog |
| `src/usb_descriptors.c` | Product string and serial number = flash ID |
| `boards/fsr_hand_rp2040.h` | 16 MB W25Q128 flash, LED on GPIO25 |

Pins: F1..F4 = GPIO26..29 = ADC0..3; LED = GPIO25; SWD on the SWCLK/SWDIO/GND test pads (only needed for debugging with a probe).

## Tests

- **Host:** `cd ../host && python3 -m pytest -q` runs the host test suite: protocol, clock sync, reconnect, calibration (including preloaded sensors, the fit check and re-zeroing), and the CLI, including its error handling. (In the venv: `~/.venvs/fsr/bin/pip install pytest`, then `~/.venvs/fsr/bin/python -m pytest -q`.) The tests use:
  - synthetic data;
  - a simulated board, which can also put a stale, cut-off USB packet in front of the banner;
  - a simulated preloaded fingertip that drives the whole `calibrate` dialogue, including a refused and a questionable fit;
  - a pseudo-terminal that exercises the real pyserial code path;
  - a real USB byte stream from the 1.1.0 firmware, captured in the emulator.
- **Firmware in an emulator:** `firmware/test/run_emulator_smoke.sh` runs the actual `fsr_usb.uf2` in [rp2040js](https://github.com/wokwi/rp2040js) (pinned v1.4.3; needs node + npm). It checks:
  - USB enumeration and the banner;
  - F1..F4 = ADC0..3 and the ×16 scaling;
  - exact 5000/1000/500 µs spacing at 200/1000/2000 Hz;
  - timestamps within 2 µs of the CPU clock;
  - `INFO`/`STATS`/`RATE`/`OS`/`MODE BIN` (CRC-checked)/`MODE CSV`;
  - no data while the port is closed, and a counted gap afterwards;
  - a program that stops reading and is then killed, and a reopen: at most one 64-byte packet before the new banner (33 bytes in this test; firmware 1.0.0 delivered 2080 bytes of old samples in the same test);
  - a reply flood: an explicit `# ERR reply overflow` line, counted in `STATS`;
  - error replies, and the tty echo being ignored;
  - that `BOOT` reboots into the ROM UF2 bootloader with GPIO25 as its LED.

  The run uses two small, documented workarounds for rp2040js bugs (ADC round-robin channel mask, DMA abort register).

## Troubleshooting

| symptom | fix |
|---|---|
| No `/dev/ttyACM*`, but an `RPI-RP2` drive | The board is in the bootloader: flash `fsr_usb.uf2` (see above) |
| Nothing at all in `dmesg` | Use a data cable, not a charge-only one. Press RESET. |
| `Permission denied` | Install the udev rule, or add yourself to the `uucp` (Arch/Manjaro) or `dialout` (Debian/Ubuntu) group and log in again |
| `cat` prints nothing | Another program may already hold the port, or the stream is stopped. Try `echo START > /dev/fsr_hand`. |
| A strange first line | That is a leftover packet (at most 64 bytes) from before you opened the port; the Python reader skips it |
| `error: externally-managed-environment` from `pip` | Your distribution protects its Python: use the venv commands in [Python](#python-recommended), or `sudo pacman -S python-pyserial` and `python3 -m fsr_hand` |
| `# ERR reply overflow` | You sent many commands in one write; send them one at a time |
| `seq` jumps | Samples were lost. The PC read too slowly (`STATS` → `drop_usb`) or the port was closed (`no_host`). |
| LED solid | `fsr-hand stats` shows `error=…`; `fsr-hand cmd CLEAR` |
| Values stuck at about 0 | FSR wire open, or the FSR is not pressed. Values stuck at 65520: FSR shorted, or a solder bridge between the 3V3 and IN pads. |
| Several boards | `fsr-hand list`, then `FsrHand.open(serial_number=...)` or `/dev/fsr_hand_<SERIAL>` |
<!-- END FIRMWARE -->
