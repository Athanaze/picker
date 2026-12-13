# JLCPCB upload kit · Camera arm Rev E

**[Download the complete review kit](Rev-E-BOM2-UNPACK-FIRST.zip)** · [Factory checklist](START-HERE.txt) · [Placement drawing](../media/references.png) · [Board guide](../README.md) · [Costs](../sourcing/budget.md)

**Hold fabrication.** The kit contains the files for a factory review. Check motor current, braking voltage and [temperature](../sim/thermal.md#both-servos-at-3-a-with-the-lights-off) first. Get written confirmation on J1, J5/J6 and U3/U4 before approving production. No order or factory acceptance is recorded.

## Upload in this order

Extract the outer ZIP once. Keep the smaller Gerber ZIP closed. The three machine files below belong in separate fields. The placement drawing, schematic, STEP and KiCad sources stay out of those fields.

| JLCPCB field | File inside the kit | Check after import |
|---|---|---|
| **PCB → Add Gerber file** | [01-PCB/cam_io_E_gerbers.zip](../design/production/cam_io_E_gerbers.zip) | 98 × 96 mm, four copper layers, 10 Gerbers and two drill files |
| **Assembly → BOM** | [02-PCBA/bom_jlcpcb.csv](../design/production/bom_jlcpcb.csv) | 38 unique JLCPCB codes, 137 fitted references |
| **Assembly → CPL** | [02-PCBA/cpl_jlcpcb.csv](../design/production/cpl_jlcpcb.csv) | 137 unique positions on Top, millimetres, lower-left datum |

Use the original CSV files. Opening and saving them in a spreadsheet can alter part numbers or the list of references. JLCPCB publishes [BOM](https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly) and [CPL](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly) formats.

### Check the quantity before payment

A batch of two has **274 fitted components**, including four TPS56837H regulators, four inductors, two MCUs and four relays. All 137 placements still appear in the single-board preview. If the parts export says five assembled or shows ten regulators, return to assembly options and change the PCBA quantity. The [estimate for two](../sourcing/budget.md) is $72.60 before freight. Keep the approval checks even if JLCPCB charges separately.

## Fabrication

| Setting | Selection |
|---|---|
| Delivery format | Single PCB, no customer panel or added edge rails |
| Material and size | FR-4 TG135, 1.6 mm, 98 × 96 mm |
| Stack | JLC04161H-7628, four layers, 1 oz outside, 0.5 oz inside. Both internal layers are ground. No controlled impedance service. |
| Finish | Green solder mask, white legend, lead-free OSP |
| Via covering | **Plugged** with solder mask ink on both sides, 280 × Ø0.300 mm |
| Tooling | Use the [three existing tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order). Each is Ø1.152 mm NPTH with Ø1.448 mm mask opening. |
| Review | Enable **Confirm production files**. Check the drill map and both mask layers in the proof. |

Paste [PCB-remarks.txt](PCB-remarks.txt) into the PCB remarks and attach [plugged-vias.png](../sourcing/plugged-vias.png) from `03-Review`. The [manufacturer requests a highlighted drawing and hole diameter for Gerber orders](https://jlcpcb.com/help/article/pcb-via-covering). If the order form lacks an attachment field, supply the drawing to the factory reviewer before approving the proof.

[![Plug only red vias. Keep all plated component holes and unplated holes open.](../sourcing/plugged-vias.png)](../sourcing/plugged-vias.png)

## Assembly and approval

Choose **Economic PCBA, top side, lead-free**. Include through-hole assembly. **Set PCB quantity to 5 and PCBA quantity to 2.** This leaves three boards bare. Keep one complete per-board BOM and CPL. Never multiply the references by the batch size. Request **placement confirmation** separately from production file confirmation. Give the assembler [PCBA-remarks.txt](PCBA-remarks.txt) from `03-Review`. Keep all three references with the quote.

- [ ] Verify **117 SMT + 20 through-hole** placements and all 38 exact part numbers against the [parts list](../sourcing/budget.md). Check stock, feeder charges, any X-ray fee and shipping. Stop if parts are skipped, substituted or rotated unexpectedly.
- [ ] Check SMT orientation in 2D and through-hole parts in 3D per the [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service). Use this [reference drawing](../media/references.png) with the barrel jack at the top. The factory rotations already account for supplier footprints.
- [ ] J1 A1 sits at upper left. Confirm **16 USB-C contacts plus four recessed shell joints**. The 1.35 mm stakes end inside the 1.6 mm board. Confirm seating and inspection. Check both unplated USB locators.
- [ ] U1, U3 and U4 have pin 1 at lower left. Verify the converter input lands, split paste on pads 6 and 9 and thermal copper. Confirm polarity at D8 (stripe towards the bottom), C20/C60 (positive right) and the input protection.
- [ ] Check both relays, terminal blocks, fuses, jack and ten headers. Confirm the J5/J6 finished bore and solder fill. Inspect the [engineering notes](../sourcing/README.md#fabrication-details).
- [ ] Release only after the [load qualification](../README.md#qualification-sequence) and factory review. Archive the approved proofs with the final order.

[![Reference locations for all 137 parts](../media/references.png)](../media/references.png)

## Integrity

On Linux run `sha256sum -c SHA256SUMS` from the extracted kit. All seven entries must pass. The [artwork audit](../design/production/artwork-audit.txt) records the outer ZIP hash and checks actual copper connectivity, tooling, slots, masks and paste. The [full verifier](../README.md#reproduce) also checks the netlist, footprints and placement. The electrical and mechanical checks cannot establish actual plating, solder fill or motor performance.
