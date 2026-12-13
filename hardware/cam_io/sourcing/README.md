# Factory assembly review

Use the [component and cost report](budget.md) for this revision. The [BOM](../design/production/bom_jlcpcb.csv) and [placement file](../design/production/cpl_jlcpcb.csv) include the relays, barrel jack, screw terminals and all ten three-pin headers. The estimate assumes the factory populates every one of them. The JLCPCB library check does not reserve inventory or confirm the checkout quote.

## Before payment

1. Select one 98 × 90 mm PCB design, two layers, 1.6 mm FR-4, 1 oz copper, green mask, lead-free HASL and **Economic assembly on top**. JLCPCB lists [mixed SMT and through-hole assembly](https://jlcpcb.com/capabilities/pcb-assembly-capabilities) and Economic assembly quantities of 2–50. The design has three dedicated [tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order). Select existing holes and confirm JLC accepts them.
2. Check **35 matched codes and 132 populated references**. Expect 117 SMT and 15 through-hole components. JLC calls its through-hole service *Wave Soldering* and describes [manual installation in its FAQ](https://jlcpcb.com/help/article/pcb-assembly-faqs). Resolve any skipped lines or substitutions before paying.
3. Choose placement confirmation. Check U1 pin 1, the two regulator pin 1 marks, Q1 gate corner, D2 cathode, D5–D7 bands, C20 polarity, K1/K2 four-pin pattern, J2 opening and both screw-terminal wire entries. Verify the USB opening faces the lower edge and the barrel jack and screw-terminal openings face the upper edge.
4. **Ask JLCPCB to confirm soldering of all four USB shield tabs.** The [Shouhan drawing, page 6](https://jlcpcb.com/api/file/downloadByFileSystemAccessId/8588920841703079936) gives a 0.8 mm PCB reference. This top-mounted connector uses paste apertures over plated slots in a 1.6 mm board. The short tabs need sound joints in the slots even if they do not protrude. Review first articles for shell retention and provide cable strain relief.
5. Confirm through-hole fit and polarity before applying power to a first article. Verify J2 with a disconnected mating plug and a continuity meter. Keep servo and accessory loads unplugged for the initial checks.

## What the budget covers

The [JLCPCB web calculator](https://cart.jlcpcb.com/) showed **USD 5.30 for five bare boards** on 13 December 2026, including USD 4.00 for fabrication and USD 1.30 for lead-free HASL. This uses the Rev A dimensions and stackup above, a 0.30 mm minimum via drill, tented vias and regular build time. The [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) allow selecting two for assembly in a five-board run. Both estimates include the full lot of five.

The [JLCPCB fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) supplies the batch setup ($8.18), stencil ($1.53), placement confirmation ($0.45), hand assembly setup ($3.58), SMT ($0.0016/joint), hand soldering ($0.0164/joint) and Extended feeder ($3.07/type) rates. Rates are in USD and can change. Basic and [Preferred Extended](https://jlcpcb.com/help/article/pcb-assembly-faqs) parts incur no Economic feeder charge in this estimate. JLCPCB’s [cost guide](https://jlcpcb.com/blog/reduce-pcb-assembly-cost-prototype) excludes through-hole parts from feeder fees. Eight Extended SMT types cost USD 24.56 to load, and the four Extended through-hole types incur only manual assembly charges in addition to their component cost. Shield tabs are budgeted at the hand-joint rate.

Each part uses the JLCPCB unit-price tier for an estimated purchase quantity of `max(fitted quantity, leastPatchNumber) + lossNumber`, rounded to cents per part type. This conservative approximation accounts for [minimums and attrition](https://jlcpcb.com/help/article/pcb-assembly-faqs-part-2). The checkout may apply different rounding, loss or minimum rules. [Freight](https://jlcpcb.com/shipping), import charges, taxes, external accessories and optional services beyond placement confirmation are excluded. No coupon is assumed. Check for an eligible [USD 9 SMT coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba) at checkout. No fabrication files were sent to JLCPCB for this estimate.

## Connector and harness checks

- **J2** uses the [XKB DC-005-5A-2.0](https://www.lcsc.com/datasheet/lcsc_datasheet_2110151630_XKB-Connection-DC-005-5A-2-0_C381116.pdf). Pin 1 is centre positive, pin 2 sleeve return, and pin 3 is the unused switched contact. Target a regulated 12 V, 5.5 × 2.1 mm centre-positive plug as used on [SO-101 kits](https://komatachi.com/support/so101). The jack's 2.0 mm dimension describes its centre pin. Check the actual plug and supply label.
- **J3 and J4** are [green KF350 screw terminals](https://www.lcsc.com/datasheet/lcsc_datasheet_2303171000_Cixi-Kefa-Elec-KF350-3-5-2P_C474892.pdf). Strip 4.5–5.0 mm, use 18–24 AWG within the terminal's limits and tighten up to 0.2 N·m. Pin 1 is switched positive DC. Pin 2 is common ground. These are powered outputs for small 12 V loads. The board's load rating governs.
- **J5 and J6** take servo leads in ground, regulated servo power, PWM order. **J7–J14 have a different pin order**, with resistor-fed 3.3 V, ground and signal. A dry switch uses ground and signal only. The [three-pin headers](https://www.lcsc.com/datasheet/lcsc_datasheet_2212121130_BOOMELE-Boom-Precision-Elec-2-54-1-3P_C49257.pdf) use 2.54 mm spacing and 0.64 mm square pins. The connectors are unkeyed.
- The photographed endstop resembles the [MKS Endstop2](https://3do.dk/en/endstops-switches/206-limit-switch-with-1m-cable.html) and a [three-wire XH-style module](https://www.amazon.com/dp/B0CP8XXDK4). This is a visual identification. See the [reported contact measurements](../BRINGUP.md#measured-switch-cable) for the sample. Photographs alone cannot establish voltage ratings or electrical functions. A [JST XHP-3](https://www.jst-mfg.com/product/pdf/eng/eXH.pdf#page=4) is nominally 2.50 mm pitch, 9.8 mm wide. The board leaves 11 mm between headers. A bare header offers no latch and fit cannot be guaranteed for an XH housing. Check the free end without force and use a short 2.54 mm female adapter if necessary. Establish ground, supply and signal by continuity and verify switching levels under current-limited 3.3 V before connecting. Never apply 5 V or 12 V to a limit input.

## Evidence behind the placement check

The independent check projects supplier pads into the board coordinate system from the submitted placement coordinates and rotation, with the auxiliary origin at the lower left. It matches pin numbers, including shared USB contacts, [XKB switch contact pairs](https://www.lcsc.com/datasheet/lcsc_datasheet_2304140030_XKB-Connection-TS-1187A-B-A-B_C318884.pdf) and the LED library's swapped pad names. It enforces a 0.001 mm origin agreement and a 0.100 mm pad-centre difference limit except for the documented cases below. These limits compare **different library drawings**. They do not specify manufacturing tolerances.

| Reference | Difference from EasyEDA | Independent check |
|---|---:|---|
| U3/U4 | 0.2009 mm | [TI DDC0006A](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=30) specifies 1.1 × 0.6 mm lands, 2.70 mm across rows and 0.95 mm pitch. All six centres and sizes checked. |
| Q2–Q9 | 0.1375 mm | [Jiangsu Changjing MMBT3904](https://www.lcsc.com/datasheet/lcsc_datasheet_2207041900_Jiangsu-Changjing-Electronics-Technology-Co---Ltd--MMBT3904-RANGE-100-300_C20526.pdf) has a 2.25–2.55 mm lead span and 0.95 mm pitch. The 1.325 mm long KiCad lands extend from 0.475 to 1.800 mm either side of the origin. |
| J2 | 0.1000 mm | XKB drawing revision A1 moves the sleeve contact to 7.70 mm from the front. All three slot centres and 1.00 × 3.50 mm slot sizes checked. |

The [STM32F072 LQFP48 pinout](https://www.st.com/resource/en/datasheet/stm32f072c8.pdf), [Torex SOT-23 assignment](https://www.torexsemi.com/file/en/products/shortform/2020shortform.pdf#page=133), [SRV05-4 diagram](https://datasheet.lcsc.com/datasheet/pdf/1c8725e4ffeaa7a7e8f53faf60864635.pdf), [AO4407A](https://www.lcsc.com/datasheet/lcsc_datasheet_1811021926_Alpha---Omega-Semicon-AO4407A_C16072.pdf), [SRD-A bottom view](https://www.lcsc.com/datasheet/lcsc_datasheet_2304140030_Ningbo-Songle-Relay-SRD-12VDC-SL-A_C93716.pdf) and [KNSCHA 149EC0055](https://datasheet.lcsc.com/datasheet/pdf/eeac5faee23f988e39a66879d10c3a56.pdf#page=3) inform the electrical checks. U2's EasyEDA symbol labels disagree with Torex. The board follows the SOT-23 drawing with ground on 1, output on 2, input on 3. D1's clamp reference uses 3.3 V because the array is specified for 5.0 V working voltage and [USB VBUS can reach 5.5 V](https://compliance.usb.org/index.asp?UpdateFile=Electrical). C20 is a 35 V polymer part with a 1.516 A ripple rating at 100 kHz.

## Reproduce the checks

From this directory, use Python 3.10 or newer. The basic check works offline. The schematic option also requires KiCad 10 on PATH.

```sh
python3 check.py
python3 check.py --schematic
python3 -m unittest -v test_checks
```

To refresh availability and prices, run `python3 catalog.py` with curl and internet access. Add `--pads` to fetch EasyEDA package geometry as well. The requests use individual public part codes. Review snapshot changes, then run `python3 check.py --schematic --write` to refresh the report. Recheck the linked fee schedule and the five-board web calculator separately. The catalogue refresh only retrieves component prices and stock.

- [catalog.json](catalog.json) retains the exact part code, MPN, brand, package, service, stock, assembly process, review flags, quantity breaks and link to each JLCPCB listing. Each USD tier is a minimum quantity followed by a unit price.
- [easyeda_pads_cache.json](easyeda_pads_cache.json) contains package names and pad tuples in mm. Fields are pin, X right, Y down, width and height at nominal rotation. Drill entries give zero-based pad index, width and length. The public source is the [EasyEDA product endpoint](https://easyeda.com/api/products/C80488/components?version=6.4.19.5) with each respective code.
- [models.py](../design/scripts/models.py) generates simplified STEP envelopes. FreeCAD reimports each model and checks its solids. Use manufacturer drawings for enclosure design.
