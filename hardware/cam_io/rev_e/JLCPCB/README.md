# JLCPCB upload kit · Camera arm Rev E5

**[Download the three uploads](Rev-E5-BOM5-UNPACK-FIRST.zip)** · [Factory checklist](START-HERE.txt) · [Placement drawing](../media/E5-references.png) · [Board guide](../README.md) · [Costs](../sourcing/budget.md)

**[Hold fabrication pending these checks](../PREORDER.md).** The kit contains the files for a factory review. Check motor current, braking voltage and [temperature](../sim/thermal.md#both-servos-at-3-a-with-the-lights-off) first. Check the profile preview, J5/J6 bores and U3/U4 assembly before approving production. No order or factory acceptance is recorded.

## Upload in this order

Extract the download once to get exactly three files. Replace all three in any existing quote. Keep the smaller Gerber ZIP closed. The three machine files below belong in separate fields. The placement drawing, schematic, STEP and KiCad sources stay out of those fields.

| JLCPCB field | File inside the kit | Check after import |
|---|---|---|
| **PCB → Add Gerber file** | [Gerbers.zip](../design/production/cam_io_E5_gerbers.zip) | 98 × 100 mm, four copper layers, 10 Gerbers and two drill files |
| **Assembly → BOM** | [BOM.csv](../design/production/bom_jlcpcb.csv) | 38 unique JLCPCB codes, 141 fitted references |
| **Assembly → CPL** | [CPL.csv](../design/production/cpl_jlcpcb.csv) | 141 unique positions on Top, millimetres, lower-left datum |

Use the original CSV files. Opening and saving them in a spreadsheet can alter part numbers or the list of references. JLCPCB publishes [BOM](https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly) and [CPL](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly) formats.

### Check the quantity before payment

A batch of two has **282 fitted components**, including four TPS56837H regulators, four inductors, two MCUs and four relays. All 141 placements still appear in the single-board preview. If the parts export says five assembled or shows ten regulators, return to assembly options and change the PCBA quantity. The [estimate for two](../sourcing/budget.md) is $67.11 before freight. Keep the approval checks even if JLCPCB charges separately.

## Fabrication

| Setting | Selection |
|---|---|
| Delivery format | Single PCB with a closed internal slot in the profile layer. |
| Material and size | FR-4 TG135, 1.6 mm, 98 × 100 mm |
| Stack | JLC04161H-7628, four layers, 1 oz outside, 0.5 oz inside. Both internal layers are ground. No controlled impedance service. |
| Finish | Green solder mask, white legend, OSP with lead-free assembly. Confirm availability for this exact stack and service. |
| Via covering | **Plugged** with solder mask ink on both sides, 342 × Ø0.300 mm |
| Tooling | Use the [three existing tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order). Each is Ø1.152 mm NPTH with Ø1.448 mm mask opening. |
| Review | Enable **Confirm production files**. Check the drill map and both mask layers in the proof. |

JLCPCB describes [OSP for Economic assembly](https://jlcpcb.com/news/jlcpcb-lead-free-osp-upgrade), while its [assembly capability table](https://jlcpcb.com/capabilities/pcb-assembly-capabilities) lists HASL or ENIG for green 1.6 mm four-layer boards. Confirm OSP in the actual quote. If unavailable, request the price of flat ENIG and review the finish before releasing the board.

Paste [PCB-remarks.txt](PCB-remarks.txt) into the PCB remarks and attach [plugged-vias.png](../sourcing/plugged-vias.png). The [manufacturer requests a highlighted drawing and hole diameter for Gerber orders](https://jlcpcb.com/help/article/pcb-via-covering). If the order form lacks an attachment field, supply the drawing to the factory reviewer before approving the proof.

[![Plug only red vias. Keep all plated component holes and unplated holes open.](../sourcing/plugged-vias.png)](../sourcing/plugged-vias.png)

## Assembly and approval

Choose **Economic PCBA, top side, lead-free**. Include through-hole assembly. **Set PCB quantity to 5 and PCBA quantity to 2.** This leaves three boards bare. Keep one complete per-board BOM and CPL. Never multiply the references by the batch size. Request **placement confirmation** separately from production file confirmation. Give the assembler [PCBA-remarks.txt](PCBA-remarks.txt). Keep all three references with the quote.

- [ ] Verify **120 SMT + 21 through-hole** placements and all 38 exact part numbers against the [parts list](../sourcing/budget.md). Check stock, feeder charges, any X-ray fee and shipping. Stop if parts are skipped, substituted or rotated unexpectedly.
- [ ] Check SMT orientation in 2D and through-hole parts in 3D per the [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service). Use this [reference drawing](../media/E5-references.png) with the barrel jack at the top. The factory rotations already account for supplier footprints.
- [ ] Confirm C45/C46 at J5 and C47/C48 at J6. Each servo output has six 22 µF MLCCs. All twenty C12891 parts on the board must be fitted.
- [ ] J1 is **SHOU HAN C5187472**, centred at X 31.50, Y 8.20 mm from the lower left. Check the single row of 12 pads faces U1 with A1/B12 at left. Four flat shield feet receive paste on top. Both Ø0.70 mm holes are unplated guides. Verify the shell faces the internal opening. See the [USB-C detail](../media/E5-usb.svg).
- [ ] Check the **98 × 100 mm perimeter** and **one closed, rounded 23 × 2.4 mm cutout** at the USB end. In the lower-left frame the opening runs from X 20 to 43 and Y 1.6 to 4 mm. The outer strip stays in place for assembly. The [profile and drill audit](../design/production/artwork-audit.txt) checks the opening directly from the upload. The [mechanical check](../design/production/fit.txt) tests the 2.5 mm clearance to the outer perimeter for all parts. See [JLCPCB’s assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) and [non-plated slot limits](https://jlcpcb.com/capabilities/pcb-capabilities).
- [ ] U1, U3 and U4 have pin 1 at lower left. Verify the converter input lands, split paste on pads 6 and 9 and thermal copper. Confirm polarity at D8 (stripe towards the bottom), C20/C60 (positive right) and the input protection.
- [ ] Verify 12.00 mm lead pitch and wave soldering at F1. Confirm [K1 and K2](../sim/relay.md) at 90° in the CPL with the normally open contacts towards the terminal blocks.
- [ ] Check both relays, terminal blocks, fuses, jack and ten headers. Confirm the J5/J6 finished bore and solder fill. Confirm factory boot access on U1, fit and fill at J3/J4 and K1/K2, and solder mask at U3/U4. Inspect the [engineering notes](../sourcing/README.md#fabrication-details).
- [ ] Release only after the [load qualification](../README.md#qualification-sequence) and factory review. Archive the approved proofs with the final order.

[![Reference locations for all 141 parts](../media/E5-references.png)](../media/E5-references.png)

## Before first use

Follow the [two marked cuts](../../BRINGUP.md#open-the-usb-port) on the unpowered board. The strip blocks a standard cable until removed.

## Integrity

The [artwork audit](../design/production/artwork-audit.txt) includes SHA-256 hashes of the download, each individual upload and the separate review references. On Linux, run `sha256sum Gerbers.zip BOM.csv CPL.csv` in the extracted folder. Compare against the entries for `cam_io_E5_gerbers.zip`, `bom_jlcpcb.csv` and `cpl_jlcpcb.csv`, respectively. The [verifier](../design/scripts/verify.sh) checks the upload contents against KiCad and the copper, mask and drill plots.
