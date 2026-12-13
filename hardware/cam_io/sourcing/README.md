# Rev C factory assembly review

**Use the [Rev C manufacturing kit](../design/production/cam_io_C_JLCPCB.zip) as a matched set.** It contains one fabrication ZIP, a [BOM](../design/production/bom_jlcpcb.csv), a [placement file](../design/production/cpl_jlcpcb.csv), the [via image](plugged-vias.png) and [order instructions](order-note.txt). The outline, copper layers, component positions and F2/F3 footprints have changed since Rev B. Check the filenames and SHA-256 values in the [artwork audit](../design/production/artwork-audit.txt) before selecting files.

The [component and cost report](budget.md) estimates **USD 64.26 for two assembled boards** or **USD 94.58 for five**, including the entire five-PCB fabrication lot. Both assume factory installation of every component. See the [Swiss delivery budget](switzerland.md) before choosing shipping. Component availability, finish eligibility and the final price still need confirmation at checkout.

## Before payment

1. Unpack the kit once. Upload the intact **cam_io_C_gerbers.zip** for fabrication. Check 98 × 96 mm, four copper layers, 1.6 mm FR-4, 1 oz outer and 0.5 oz inner copper, green mask, white legend, **Plugged** via covering and the [JLC04161H-7628 stackup](https://jlcpcb.com/features/4-layer-pcb). The two inner layers are both ground. Check for all ten Gerbers and two drill files. Attach the [plugging map and note](#via-plugging) separately. Do not accept a two-layer interpretation or a different stack without reviewing the layout and simulations.
2. Select **lead-free OSP** and **Economic assembly on top**. Confirm this finish and price again at the PCBA step, including lead-free assembly, subsequent through-hole soldering and the four USB shell joints. [JLCPCB describes its organic solderability preservative](https://jlcpcb.com/news/jlcpcb-lead-free-osp-upgrade) and its use with later connector soldering. That description alone cannot confirm eligibility for this order. Recalculate costs if the finish, service or assembly process changes.
3. Select the board's three existing [tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order). They are Ø1.152 mm unplated holes with Ø1.448 mm mask openings. Check the seven plated slots, including the four on J1. Preserve both USB locator holes as unplated.
4. Upload the two CSVs in assembly. Check **36 matched codes and 134 populated references**, including J1, Q1, C20, F2/F3, both relays, the barrel jack, screw terminals and all ten three-pin headers. Expect 115 SMT and 19 through-hole parts. JLCPCB lists [mixed assembly](https://jlcpcb.com/capabilities/pcb-assembly-capabilities), calls its through-hole process *Wave Soldering* and describes [manual installation in its FAQ](https://jlcpcb.com/help/article/pcb-assembly-faqs). Resolve skipped parts or substitutions before paying.
5. Select placement confirmation. Inspect SMT parts in the factory 2D preview and through-hole parts in 3D. Check U1 and regulator pin 1, D2 cathode, D5–D8 bands, Q1 gate end and tab, C20 positive mark, both A30-110 fuse bodies and the K1/K2 four-pin patterns. J1 takes the cable perpendicular to the board. J2 and the screw terminals open toward the top edge. Confirm the [USB stake and connector checks](#mechanical-checks-for-factory-review).
6. Review [thermal limits](../sim/thermal/README.md) and plan the [first-board checks](../BRINGUP.md). JLCPCB's [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) exclude routine functional testing. On receipt check fit, polarity and J2 continuity with the supply disconnected. Keep servos and accessories unplugged for initial power tests.

## Via plugging

[JLCPCB’s via covering guide](https://jlcpcb.com/help/article/pcb-via-covering) requests a marked image and drill diameter when ordering plugged vias with Gerbers. Attach the included [Rev C PNG](plugged-vias.png) separately from the fabrication ZIP. Select **Confirm production files** and compare the proposed via treatment with the image. Use this order note.

> Plug all 299 Ø0.300 mm vias with solder mask ink and cover both sides. Keep all 58 plated component holes and slots open, including the four USB-C shell slots. Leave all nine unplated holes open.

[![Rev C top view with plugged vias in red and a detail of J1](plugged-vias.svg)](plugged-vias.svg)

The [artwork audit](../design/production/artwork-audit.txt) checks the actual drill and mask plots against [JLCPCB’s plugged via limits](https://jlcpcb.com/capabilities/pcb-capabilities). All 299 drills are under the 0.50 mm diameter limit and covered on both sides. The minimum drill-edge clearance to mask openings is 0.3629 mm on top and 0.6358 mm below, against 0.35 mm required. Check the map’s ZIP hash matches the submitted archive. An [editable SVG](plugged-vias.svg) is also available.

## Mechanical checks for factory review

J1 uses the [GCT USB4145-03-0230-C](https://jlcpcb.com/partdetail/6035042-USB4145_03_0230C/C5291559). GCT offers [multiple stake lengths](https://gct.co/connector/usb4145). **Keep the 0230 variant.** Its four 2.30 mm shell stakes extend about 0.70 mm past a nominal 1.6 mm board before soldering. Confirm the assembler includes these four through-hole joints. Only the 16 surface contacts have paste apertures.

The [GCT drawing A2, pages 1–2](https://datasheet.lcsc.com/datasheet/pdf/c1dec92031ffeb04e3b9c692a9e731b4.pdf#page=2) defines the contact positions, pin functions and mechanical envelope. The following dimensions are in mm, viewed from the component side with the connector unrotated. The origin is the centre of J1, with X right and Y down.

| Feature | GCT drawing | Rev C footprint | Reason |
|---|---|---|---|
| 16 SMT contacts | 0.30 × 1.15, 1.82 row gap | Same, centred at Y = ±1.485 | Follow GCT over the 0.25-wide EasyEDA lands. Adjacent pads have a 0.20 gap. |
| 4 shield stakes at X = ±4, Y = ±1.43 | 1.60 × 1.10 lands, 1.10 × 0.60 slots | Same lands, 1.20 × 0.60 plated slots | Meet JLCPCB’s 2:1 slot length rule. The nominal minimum copper ring is 0.20. |
| Left locator at X = −4, Y = 0 | Ø0.71 | Ø0.71 unplated | GCT specifies a round alignment hole. |
| Right locator at X = +4, Y = 0 | 1.01 × 0.71 unplated slot | Ø1.01 unplated | Encloses the specified opening. The original slot is narrower than JLCPCB’s 1.00 minimum for unplated slots. |

[JLCPCB’s fabrication limits](https://jlcpcb.com/capabilities/pcb-capabilities) give 0.15 mm as the absolute minimum plated-hole ring for multilayer boards with 1 oz copper and recommend 0.20 mm or more. Rev C enforces the 0.20 mm recommendation. Confirm that both locator holes stay unplated, all four stakes are soldered and the 16 SMT contacts are aligned in the placement preview. The larger right locator allows additional movement perpendicular to the original slot. Inspect the connector seating and both contact rows on the first article. Provide cable strain relief. Verify data and power in both plug orientations.

A5 and B5 connect to separate 5.1 kΩ pull-downs. A6/B6 share D+, A7/B7 share D− and A8/B8 remain individually unconnected. A1/A12 and B1/B12 return to ground with the shell. A4/A9 and B4/B9 supply VBUS.

[JLCPCB’s assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) require 2.5 mm between component bodies and the board edge. Rev C extends the board by 6 mm. All 134 envelopes pass the [STEP check](../design/production/fit.txt), with a minimum clearance of 2.690 mm. J2 is inset 4.080 mm and J3/J4 are inset 6.850 mm.

The model clears a straight 5.5 × 2.1 mm plug with 9.5 mm of barrel projection and an 11 mm diameter grip. The grip has 1.00 mm nominal clearance above the board, or 0.85 mm at minimum jack axis height. Four 1 mm wire ends with 2.5 mm jackets and 2 mm screwdriver paths also clear the model. Verify the actual plug, wire bend radius, enclosure and strain relief. Larger or angled grips can foul the board even if the barrel fits.

## What the budget covers

The [JLCPCB web calculator](https://cart.jlcpcb.com/) estimate on 13 December 2026 was **USD 8.00 for five bare boards** with lead-free OSP. The estimate uses the Rev C dimensions above, FR-4 TG135, 0.30 mm plugged vias, no controlled impedance service and regular build time. The same calculator showed USD 13.20 with lead-free HASL. Changing to that finish adds USD 5.20 before freight. The [PCBA capabilities table](https://jlcpcb.com/capabilities/pcb-assembly-capabilities) omits OSP even though the [OSP announcement](https://jlcpcb.com/news/jlcpcb-lead-free-osp-upgrade) discusses its use. Confirm eligibility for this exact board and assembly service before payment. Check that the selected four-layer stack agrees with the [published stack parameters](https://jlcpcb.com/impedance) and the KiCad project. The nominal dielectric thicknesses are 0.2104 mm, 1.065 mm and 0.2104 mm. The [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) allow selecting two for assembly in a five-board run. The three spare boards may have gone through reflow. Keep them sealed until needed and inspect the finish before soldering.

The [JLCPCB fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) supplies the batch setup ($8.18), stencil ($1.53), placement confirmation ($0.45), hand assembly setup ($3.58), SMT ($0.0016/joint), hand soldering ($0.0164/joint) and Extended feeder ($3.07/type) rates. Rates are in USD and can change. Basic and [Preferred Extended](https://jlcpcb.com/help/article/pcb-assembly-faqs) parts incur no Economic feeder charge in this estimate. JLCPCB’s [cost guide](https://jlcpcb.com/blog/reduce-pcb-assembly-cost-prototype) excludes through-hole parts from feeder fees.

Five Extended SMT codes for U1, J1, F1, U3/U4 and L1/L2 cost **USD 15.35** to load per order. All seven Extended through-hole types are exempt from this feeder fee in the estimate. Changing both branch fuses to the same radial type removes one USD 3.07 feeder charge. Each board has 323 surface joints including the 16 USB contacts. The 54 through-hole component joints and four additional J1 shell joints use the manual rate with one setup fee per order. This yields an estimated USD 56.26 for components and assembly of two boards or USD 86.58 for five before adding the USD 8.00 fabrication lot.

Each part uses the JLCPCB unit-price tier for an estimated purchase quantity of `max(fitted quantity, leastPatchNumber) + lossNumber`, rounded to cents per part type. This conservative approximation accounts for [minimums and attrition](https://jlcpcb.com/help/article/pcb-assembly-faqs-part-2). The checkout may apply different rounding, loss or minimum rules. [Freight](https://jlcpcb.com/shipping), import charges, taxes, external accessories and optional services beyond placement confirmation are excluded. No coupon is assumed. Check for an eligible [USD 9 SMT coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba) at checkout. No fabrication files were sent to JLCPCB for this estimate.

## Connector and harness checks

- **J2** uses the [XKB DC-005-5A-2.0](https://datasheet.lcsc.com/datasheet/pdf/781816078c0f2c3415b95730e83b719f.pdf). Pin 1 is centre positive, pin 2 sleeve return, and pin 3 is the unused switched contact. Target a regulated 12 V, 5.5 × 2.1 mm centre-positive plug as used on [SO-101 kits](https://komatachi.com/support/so101). The jack's 2.0 mm dimension describes its centre pin. Check the actual plug and supply label.
- **J3 and J4** are [green KF350 screw terminals](https://datasheet.lcsc.com/datasheet/pdf/ccb82b2c509eee845ba86da34686681d.pdf). Strip 4.5–5.0 mm, use 18–24 AWG within the terminal's limits and tighten up to 0.2 N·m. Pin 1 is switched positive DC. Pin 2 is common ground. These are powered outputs for small 12 V loads. The board's load rating governs.
- **J5 and J6** take servo leads in ground, regulated servo power, PWM order. **J7–J14 have a different pin order**, with resistor-fed 3.3 V, ground and signal. A dry switch uses ground and signal only. The [three-pin headers](https://datasheet.lcsc.com/datasheet/pdf/d52c83a07830c4e9e9a614accc55f5cd.pdf) use 2.54 mm spacing and 0.64 mm square pins. The connectors are unkeyed.
- The photographed endstop resembles the [MKS Endstop2](https://3do.dk/en/endstops-switches/206-limit-switch-with-1m-cable.html) and a [three-wire XH-style module](https://www.amazon.com/dp/B0CP8XXDK4). This is a visual identification. See the [reported contact measurements](../BRINGUP.md#measured-switch-cable) for the sample. Photographs alone cannot establish voltage ratings or electrical functions. A [JST XHP-3](https://www.jst-mfg.com/product/pdf/eng/eXH.pdf#page=4) is nominally 2.50 mm pitch, 9.8 mm wide. The board leaves 11 mm between headers. A bare header offers no latch and fit cannot be guaranteed for an XH housing. Check the free end without force and use a short 2.54 mm female adapter if necessary. Establish ground, supply and signal by continuity and verify switching levels under current-limited 3.3 V before connecting. Never apply 5 V or 12 V to a limit input.

## Evidence behind the placement check

The independent check projects supplier pads into the board coordinate system from the submitted placement coordinates and rotation, with the auxiliary origin at the lower left. It matches pin numbers, including all 16 USB contacts and the four shared shell lands, [XKB switch contact pairs](https://datasheet.lcsc.com/datasheet/pdf/56c8799ae5193945a16a1ffbe378246a.pdf) and the LED library's swapped pad names. It enforces a 0.001 mm origin agreement and a 0.100 mm pad-centre difference limit except for the documented cases below. These limits compare **different library drawings**. They do not specify manufacturing tolerances.

| Reference | Difference from EasyEDA | Independent check |
|---|---:|---|
| U3/U4 | 0.2009 mm | [TI DDC0006A](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=30) specifies 1.1 × 0.6 mm lands, 2.70 mm across rows and 0.95 mm pitch. All six centres and sizes checked. |
| Q2–Q9 | 0.1375 mm | [Jiangsu Changjing MMBT3904](https://datasheet.lcsc.com/datasheet/pdf/9335632bcfa83df8351353eab379720e.pdf) has a 2.25–2.55 mm lead span and 0.95 mm pitch. The 1.325 mm long KiCad lands extend from 0.475 to 1.800 mm either side of the origin. |
| J2 | 0.1000 mm | XKB drawing revision A1 moves the sleeve contact to 7.70 mm from the front. All three slot centres and 1.00 × 3.50 mm slot sizes checked. |

The [hole audit](holes.py) checks all 58 plated component holes, including the four USB stakes, in the KiCad board and the two unplated J1 locators. It checks plated slot lengths and widths, a minimum 0.20 mm copper ring, 0.45 mm drill spacing, a 0.10 mm green mask bridge between component pads and 0.15 mm separation between different-net surface pads. Minimum separation from other nets’ track segments is 0.30 mm for plated holes and 0.20 mm for locators. Rev C’s smallest nominal ring and mask bridge are both 0.20 mm. These layout checks cannot certify plating, lead fit, solder quality or factory panelization.

### F2 and F3 branch protection

Both switched outputs use the [JDT A30-110, JLCPCB C135409](https://jlcpcb.com/partdetail/Shenzhen_JDTFuse-A30110/C135409). The [JDT drawing, figure 2](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf#page=6) specifies 5.10 ± 0.50 mm lead pitch and 0.51 mm leads. The maximum body envelope is 7.4 × 3.0 mm with 18.5 mm maximum height. Check both upright parts for seating and room above the board. Confirm that the assembler can form and insert the leads in the staggered holes.

The [supplier placement data](easyeda_pads_cache.json) use 5.10 mm X pitch with 1.20 mm Y stagger. Rev C retains these lead centres and Ø1.20 mm plated drills. The 2.00 mm lands increase nominal annular copper from the supplier pattern's 0.30 mm to 0.40 mm. [The placement check](placement.py) verifies these dimensions, the drill centres and the absence of surface paste on both pins.

Keep each switched accessory at or below **0.5 A resistive DC** and check inrush. The [JDT hold-current table](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf#page=5) gives 1.10 A at 25 °C, 0.78 A at 60 °C and 0.62 A at 85 °C. The fuse responds to heating, so verify local temperature and steady load in the intended housing. It cannot regulate the output at 0.5 A.

### Electrical and mechanical references

- [IRF4905PbF, page 8](https://datasheet.lcsc.com/datasheet/pdf/d425166591a04605a1c3bb16ef89697a.pdf#page=8) shows Q1's TO-220AB pins in gate, drain, source order, 2.54 mm apart. Pin 2 and the exposed tab are both on `FUSED`. Keep the tab clear of conductive mounting hardware and the chassis. Pin 3 is on `VIN`. R54 pulls the gate toward ground.
- [Hongjiacheng BZT52C12, pages 1–2 and 4](https://datasheet.lcsc.com/datasheet/pdf/02a7f2c734d5d8407bcaa05ee2a504ab.pdf) specifies 11.4–12.6 V at 5 mA and 25 °C. D8's banded cathode goes to `VIN` and its anode to `GATE`. The dedicated lands are 0.91 × 1.22 mm, separated by a 2.36 mm gap.
- [Honor RYHG, pages 1 and 7](https://datasheet.lcsc.com/datasheet/pdf/e43c4cd6aca07bed47cd761db6d42a22.pdf) lists C20 as `RYHG35V100UF6*8`, a 100 µF, 35 V polymer capacitor. The 6.3 × 8 mm version has a maximum ESR of 38 mΩ at 100 kHz and 20 °C and a ripple rating of 2.25 A RMS at 100 kHz and 105 °C. The leads have 2.5 mm pitch and diameter 0.5 or 0.6 mm. Pin 1 is positive on `VIN`. Pin 2 returns to ground.
- The [STM32F072 LQFP48 pinout](https://www.st.com/resource/en/datasheet/stm32f072c8.pdf), [Torex SOT-23 assignment](https://www.torexsemi.com/file/en/products/shortform/2020shortform.pdf#page=133), [SRV05-4 diagram](https://datasheet.lcsc.com/datasheet/pdf/1c8725e4ffeaa7a7e8f53faf60864635.pdf) and [SRD-A bottom view](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf) inform the remaining electrical checks. U2's EasyEDA symbol labels disagree with Torex. The board follows the SOT-23 drawing with ground on 1, output on 2, input on 3. D1's clamp reference uses 3.3 V because the array is specified for 5.0 V working voltage and [USB VBUS can reach 5.5 V](https://compliance.usb.org/index.asp?UpdateFile=Electrical).

## Reproduce the checks

From this directory, use Python 3.10 or newer. The basic check works offline. The schematic option also requires KiCad 10 on PATH.

```sh
python3 check.py
python3 via_map.py
python3 check.py --schematic
python3 -m unittest -v test_checks
```

[The map generator](via_map.py) reads both drill files from the fabrication ZIP and checks its digest against the artwork audit. The [package builder](../design/scripts/package.py) renders both the SVG and the 3072-pixel-wide PNG from the current drills and includes the PNG in the kit. Check the preview after any fabrication change.

To refresh availability and prices, run `python3 catalog.py` with curl and internet access. Add `--pads` to fetch EasyEDA package geometry as well. The requests use individual public part codes. Review snapshot changes, then run `python3 check.py --schematic --write` to refresh the report. Recheck the linked fee schedule and the five-board web calculator separately. The catalogue refresh does not update fabrication or assembly service rates.

- [catalog.json](catalog.json) retains the exact part code, MPN, brand, package, service, stock, assembly process, review flags, quantity breaks and link to each JLCPCB listing. Each USD tier is a minimum quantity followed by a unit price.
- [easyeda_pads_cache.json](easyeda_pads_cache.json) contains package names and pad tuples in mm. Fields are pin, X right, Y down, width and height at nominal rotation. Drill entries give zero-based pad index, width and length. The public source is the [EasyEDA product endpoint](https://easyeda.com/api/products/C80488/components?version=6.4.19.5) with each respective code.
- [models.py](../design/scripts/models.py) generates simplified STEP envelopes. FreeCAD reimports each model and checks its solids. Use manufacturer drawings for enclosure design.
