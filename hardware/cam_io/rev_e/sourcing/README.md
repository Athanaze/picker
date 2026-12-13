# Factory review and cost · Rev E

**Hold fabrication.** The 38 [catalog codes](catalog.json) met Economic assembly, process and stock checks at the recorded time. Servo current, braking, converter and connector heat, assembly and price remain open. No order has been placed.

[Costs ranked for two assemblies](budget.md#cost-by-component-for-two-assemblies) · [Assembly note](order-note.txt) · [Art and drill checks](../design/production/artwork-audit.txt) · [Power testing](../README.md#qualification-sequence)

## Why the cost increased

| Batch of two, USD | [Rev D](../../rev_d/sourcing/budget.md) | [Rev E](budget.md) |
|---|---:|---:|
| Parts with small-order allowances | 17.52 | 30.26 |
| Extended SMT feeders | 15.35 | 21.49 |
| Other manufacturing charges, including five bare PCBs | 24.55 | 24.71 |
| **Total before freight** | **57.42** | **76.46** |

The two-stage power redesign drives the increase. The four converters across two boards cost $10.97 including one feeder. The input fuses add $5.99 and the inductors $4.42 including their feeders. The two precision feedback resistor values each add a feeder. The WCH microcontroller and HRO USB connector are unchanged. The two servo headers use a [4 A male contact](https://www.molex.com/en-us/products/part-detail/0022284030) with wave soldering. J7–J14 keep the inexpensive switch headers. A cheaper combination must pass the voltage, heat and assembly checks again.

## Fabrication details

* **U3 and U4.** Use the [TI RPA0010A land and stencil drawings](https://www.ti.com/lit/ds/symlink/tps56837h.pdf), including the three fingers on VIN and two paste openings on each of SW and PGND. The EasyEDA VIN centre differs by 0.4001 mm because it describes a different land shape. [Placement checks](placement.py) guard actual dimensions, custom copper and paste. Confirm the final mask expansion, dam widths, paste, component orientation and inspection with JLCPCB.
* **L1 and L2.** The FXL1050 drawing specifies 4.1 mm square pads at ±4.75 mm. The library uses smaller pads farther apart. **F1** follows the Littelfuse land pattern. See the [entry drawings](../entry/README.md) and [converter notes](../sim/filter.md).
* **J2.** Verify the DC-005H-D020 center contact is 1 and sleeve contacts 2 and 3 return to ground. Confirm fit, contact resistance, polarity and current capability of the specific plug.
* **J5 and J6.** Verify 1.70 mm lands and 1.05 mm finished plated holes against Molex SD-42375-001. The drawing recommends 1.02 ±0.05 mm. The [factory standard tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) allows a larger maximum. Require review of fit and solder fill before production. A 4 A header does not qualify the female crimps or cable.
* **Geometry.** [Hole checks](holes.py) found 0.250 mm minimum annulus, 0.421 mm minimum hole clearance to an unrelated trace and a 0.200 mm mask bridge. [FreeCAD](../design/production/fit.txt) found no nominal collisions. Check physical cable retention, keying, strain relief and polarity.

## Why this USB-C part

The HRO TYPE-C-31-D-06A has two rows of USB 2.0 contacts, an upright socket, four metal anchors and a [dimensioned drawing](https://datasheet.lcsc.com/datasheet/pdf/72623e6cda424318df1be1921e450779.pdf). Lower sticker prices were screened out for specific reasons.

| Alternative | Decision |
|---|---|
| [C2765186](https://jlcpcb.com/partdetail/C2765186), side entry | Requires edge access and changes cable direction. The price after small-order allowance was within ten cents of the selected parts for two boards. |
| [C48887156](https://jlcpcb.com/partdetail/C48887156), vertical through-hole | At 0.90 mm pitch, 0.50 mm holes and 0.20 mm copper rings leave zero clearance between adjacent lands. |
| [C49261584](https://jlcpcb.com/partdetail/C49261584), vertical through-hole | Avoids an SMT feeder. The drawing uses 0.40 mm holes. The estimated pin diagonal is 0.335 mm. At the [factory hole tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) a 0.40 mm hole can finish as small as 0.32 mm. Even a 0.45 mm hole would have very little assembly margin across 16 pins. |
| [Rev C GCT](../../sourcing/README.md#mechanical-checks-for-factory-review) | Longer 2.30 mm anchors are preferable if the factory cannot reliably solder the HRO stakes. Different footprint and routing. Never substitute this part on Rev E copper. |

**J1 needs explicit assembly review.** Its 1.35 mm stakes end about 0.25 mm inside a nominal 1.60 mm board. The pad centers follow the HRO drawing. Slots are lengthened from 0.95 to 1.20 mm for the 2:1 plated-slot minimum. Width is 0.60 mm and the lands are 1.70 × 1.10 mm. No stencil paste is assigned to the slots. Confirm solder fill, inspection and retention on **all four** through-hole joints in addition to the 16 SMT contacts. Ask the assembler to confirm both 0.50 mm unplated locator holes and seating tolerances. The supplier library uses the older -06 pattern. The [audit](placement.py) uses the -06A drawing for the final contact centers and dimensions. A nominal [mechanical fit check](../design/production/fit.txt) cannot establish retention or solder quality.

## Before payment

1. Use only the [Rev E factory review kit](../design/production/cam_io_E_JLCPCB.zip). Unpack once. Select its inner Gerber ZIP and check 98 × 96 mm, four layers, JLC04161H-7628, 1.6 mm FR-4 TG135, 1 oz outer, 0.5 oz inner, green mask, white legend, lead-free OSP. Both inner planes are ground.
2. Select **Plugged**. Attach the [via map](plugged-vias.png) and [note](order-note.txt). Plug all 280 Ø0.30 mm vias, leave 60 plated component holes and all nine NPTH open. Select the existing three tooling holes. Check the [Gerber hash](../design/production/artwork-audit.txt).
3. Select top-side Economic assembly, lead-free solder and placement confirmation. Check **137 placements, 117 SMT and 20 through-hole**, including all ten headers, both relays, screw terminals, jack, radial fuses, Q1, C20 and C60. Check bands, polarities, Q1 tab location and pin 1. U1 pin 1 is at the lower left in the top view. J1 A1 is upper left. The [placement CSV](../design/production/cpl_jlcpcb.csv) uses supplier rotation conventions.
4. Confirm J1, J5/J6 and the TI package in writing before approving production. If any contact, anchor, process or part is rejected, pause and review. Do not accept silent substitutions. Check [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service), final price, invoice discounts, freight and taxes.

## What the budget covers

The [budget](budget.md) uses the [same public fabrication calculation](../../sourcing/README.md#what-the-budget-covers) as Rev C because the board outline, layer stack, via treatment and finish are unchanged. Five bare boards cost an estimated $8.00. Lead-free HASL would add $5.20 at the recorded price. The [assembly rates](https://jlcpcb.com/help/article/pcb-assembly-price) and catalog stock, loss, minimums and tiers feed [check.py](check.py). The estimate assumes JLCPCB accepts all parts, OSP and four separately soldered USB shell joints. Checkout can change these assumptions.

### Switzerland

The [previous freight and rate examples](../../sourcing/switzerland.md) used 0.87315 CHF per USD and a CHF 60 planning target. Rev E already reaches CHF 66.76 before transport at that rate. Adding the illustrative $13.12 freight produces $89.58 or CHF 78.22 before any import charges. Recheck the actual commercial invoice, freight, applicable rate and clearance terms before proceeding. There is no confirmed freight quote for the assembled lot.

## Repeat

Run these commands from this directory to check the saved inputs, including deliberate faults in temporary copies.

```sh
python3 check.py --schematic
python3 via_map.py
python3 -m unittest test_checks
```

To refresh market data, run `python3 catalog.py` then review the changes and run `python3 check.py --write --schematic`. Add `--pads` to the catalog command only when reviewing the supplier footprints as well. Update prices, inventory and charges from a live quote before ordering.
