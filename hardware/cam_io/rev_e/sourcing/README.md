# Factory review and cost · Rev E

**Hold fabrication.** The 38 [catalog codes](catalog.json) met Economic assembly, process and stock checks at the recorded time. Servo current, braking, converter and connector heat, assembly and price remain open. No order has been placed.

[Costs ranked for two assemblies](budget.md#cost-by-component-for-two-assemblies) · [Excel calculator](Rev-E-costs-BOM-2.xlsx) · [Upload kit and checklist](../JLCPCB/README.md) · [Art and drill checks](../design/production/artwork-audit.txt) · [Power testing](../README.md#qualification-sequence)

## Assembly BOM 2

The [two-board estimate](budget.md) is **$75.96** before freight. It covers two populated boards and three spare bare boards. The fitted parts cost approximately $22.57. Purchase minimums, loss allowances and rounding add $7.19. Seven feeder charges cost $21.49. Other manufacturing costs are $24.71.

* **Feedback.** R31 and R39 use [Vishay C844262](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262), 2.00 kΩ, 0.1%, 25 ppm/°C, 0402. The 21.3 kΩ upper resistors set the [6.99 V target](../sim/filter.md#setpoint-startup-and-supervision). Check the exact codes. A 1% tolerance would consume voltage headroom during braking.
* **Input.** The [BZT52B12 gate clamp](../entry/README.md#gate-protection) is C22395569. Check marking 2WH and the cathode stripe at pin 1. The KiCad STEP model uses the nominal SOD-123 envelope.
* **Power.** Keep the two 8 A TPS56837H stages, inductors, full capacitor banks, 4 A male headers and four copper layers. The [input fuse](../entry/README.md) has 5.8 mΩ nominal cold resistance and a five-second maximum opening time at 20 A. A 5 A source needs its own short-circuit protection.
* **Verification.** The [regression tests](test_checks.py) check the approved code assignments, feedback, connector polarity and gate clamp. The [artwork audit](../design/production/artwork-audit.txt) checks all 12 fabrication plots and the exact files in the upload kit.

## Fabrication details

* **U3 and U4.** Use the [TI RPA0010A land and stencil drawings](https://www.ti.com/lit/ds/symlink/tps56837h.pdf), including the three fingers on VIN and two paste openings on each of SW and PGND. The EasyEDA VIN centre differs by 0.4001 mm because it describes a different land shape. [Placement checks](placement.py) guard actual dimensions, custom copper and paste. Confirm the final mask expansion, dam widths, paste, component orientation and inspection with JLCPCB.
* **L1 and L2.** The FXL1050 drawing specifies 4.1 mm square pads at ±4.75 mm. The library uses smaller pads farther apart. **F1** follows the Littelfuse land pattern. See the [entry drawings](../entry/README.md) and [converter notes](../sim/filter.md).
* **J2.** Verify the DC-005H-D020 center contact is 1 and sleeve contacts 2 and 3 return to ground. Confirm fit, contact resistance, polarity and current capability of the specific plug.
* **J5 and J6.** Verify 1.70 mm lands and 1.05 mm finished plated holes against Molex SD-42375-001. The drawing recommends 1.02 ±0.05 mm. The [factory standard tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) allows a larger maximum. Require review of fit and solder fill before production. A 4 A header does not qualify the female crimps or cable.
* **Geometry.** [Hole checks](holes.py) found 0.250 mm minimum annulus, 0.421 mm minimum hole clearance to an unrelated trace and a 0.200 mm mask bridge. [FreeCAD](../design/production/fit.txt) found no nominal collisions. Check physical cable retention, keying, strain relief and polarity.

## USB-C connector

The HRO TYPE-C-31-D-06A has two rows of USB 2.0 contacts, an upright socket, four metal anchors and a [dimensioned drawing](https://datasheet.lcsc.com/datasheet/pdf/72623e6cda424318df1be1921e450779.pdf). Use C22464422 only. Confirm all four shell joints separately from the contact rows.

**J1 needs explicit assembly review.** Its 1.35 mm stakes end about 0.25 mm inside a nominal 1.60 mm board. The pad centers follow the HRO drawing. Slots are lengthened from 0.95 to 1.20 mm for the 2:1 plated-slot minimum. Width is 0.60 mm and the lands are 1.70 × 1.10 mm. No stencil paste is assigned to the slots. Confirm solder fill, inspection and retention on **all four** through-hole joints in addition to the 16 SMT contacts. Ask the assembler to confirm both 0.50 mm unplated locator holes and seating tolerances. The supplier library uses the older -06 pattern. The [audit](placement.py) uses the -06A drawing for the final contact centers and dimensions. A nominal [mechanical fit check](../design/production/fit.txt) cannot establish retention or solder quality.

## Before payment

Use the [upload sequence and review checklist](../JLCPCB/README.md). The checklist identifies every file and includes the via instructions, production proof review and assembly questions.

## What the budget covers

The [budget](budget.md) uses the [JLCPCB calculator](https://cart.jlcpcb.com/) for a 98 × 96 mm four-layer board, 1.6 mm FR-4 TG135, plugged vias and no impedance service. Five bare boards cost an estimated $8.00. Lead-free HASL would add $5.20 at the recorded price. The [assembly rates](https://jlcpcb.com/help/article/pcb-assembly-price) and catalog stock, loss, minimums and tiers feed [check.py](check.py). The estimate assumes JLCPCB accepts all parts, OSP and four separately soldered USB shell joints. Checkout can change these assumptions.

The saved catalog has no X-ray flag for either regulator. The [factory fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) covers inspection of leadless packages. If JLCPCB requires it for all four regulators, allow another **$6.56** at $1.64 each. Confirm this before payment.

### Switzerland

The [Excel calculator](Rev-E-costs-BOM-2.xlsx) lists all 38 component codes. Enter any confirmed invoice discount in `Order!C33`. It defaults to zero.

Treat these as planning cases. The [sample freight](../../sourcing/switzerland.md) of $18 is a DHL price for five bare boards. Assembled freight, the actual exchange rate and the invoice are unconfirmed. The examples assume 0.87315 CHF per USD, [DHL Express Worldwide](https://ebilling.dhl.com/gpp/web/faq/ch/) advancing the tax without a deferment account, CHF 19 for that service and [8.1% VAT](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) on the converted shipment plus that fee. Totals use unrounded amounts.

| Two assembled, three bare | Manufacturing USD | Freight USD | Goods + freight CHF | Service CHF | VAT CHF | Delivered CHF | Per assembled CHF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Base | 75.96 | 18.00 | 82.04 | 19.00 | 8.18 | **109.23** | **54.61** |
| If $9 comes off the invoice | 66.96 | 18.00 | 74.18 | 19.00 | 7.55 | **100.73** | **50.37** |

Count the [JLCPCB assembly coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba) only if the account qualifies and the commercial invoice reflects it. Both examples exceed the CHF 60 planning target and the CHF 5 import VAT collection threshold. Check whether the delivery price already includes taxes and clearance before adding fees.

## Repeat

Run these commands from this directory to check the saved inputs, including deliberate faults in temporary copies.

```sh
python3 check.py --schematic
python3 via_map.py
python3 -m unittest test_checks
```

To refresh market data, run `python3 catalog.py` then review the changes and run `python3 check.py --write --schematic`. Add `--pads` to the catalog command only when reviewing the supplier footprints as well. Update prices, inventory and charges from a live quote before ordering.
