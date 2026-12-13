# Factory review and cost · Rev E

**Hold fabrication.** The 38 [catalog codes](catalog.json) met Economic assembly, process and stock checks at the recorded time. Servo current, braking, converter and connector heat, assembly and price remain open. No order has been placed.

[Costs ranked for two assemblies](budget.md#cost-by-component-for-two-assemblies) · [Excel calculator](Rev-E-costs-BOM-2.xlsx) · [Upload kit and checklist](../JLCPCB/README.md) · [Art and drill checks](../design/production/artwork-audit.txt) · [Power testing](../README.md#qualification-sequence)

## Assembly BOM 2

**Order target · five PCBs, two fully assembled, three bare.** At the [estimated $72.60](budget.md), each populated prototype carries half the cost of setup, assembly and all five PCBs. The 13 December 2026 reference checkout was **$106.57 for five populated units**. Reducing the assembly count saves an estimated $33.97 per batch while increasing the cost per working unit. No component or placement change is required.

| Cost driver | Two assemblies, USD | Five assemblies, USD | What changes |
|---|---:|---:|---|
| Components | 26.09 | 54.83 | 274 fitted and 324 billed vs. 685 fitted and 722 billed |
| Assembly labor that scales with board count and nitrogen reflow | 3.48 | 8.71 | Projected pro rata for two |
| Seven SMT feeder charges | 21.63 | 21.63 | Same seven distinct codes |
| Bare boards, setup, stencil and hand-solder setup | 21.40 | 21.40 | Same production lot |
| **Total before shipping** | **72.60** | **106.57** | **33.97 less for the prototype batch** |

* **Feedback.** R31 and R39 use [Vishay C844262](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262), 2.00 kΩ, 0.1%, 25 ppm/°C, 0402. The 21.3 kΩ upper resistors set the [6.99 V target](../sim/filter.md#setpoint-startup-and-supervision). Check the exact codes. A 1% tolerance would consume voltage headroom during braking.
* **Input.** The [BZT52B12 gate clamp](../entry/README.md#gate-protection) is C22395569. Check marking 2WH and the cathode stripe at pin 1. The KiCad STEP model uses the nominal SOD-123 envelope.
* **Power.** Keep the two 8 A TPS56837H stages, inductors, full capacitor banks, 4 A male headers and four copper layers. The [input fuse](../entry/README.md) has 5.8 mΩ nominal cold resistance and a five-second maximum opening time at 20 A. A 5 A source needs its own short-circuit protection.
* **Verification.** The [regression tests](test_checks.py) check the approved code assignments, feedback, connector polarity and gate clamp. The [artwork audit](../design/production/artwork-audit.txt) checks all 12 fabrication plots and the exact files in the upload kit.

## Component savings reviewed

The [ranked BOM](budget.md#cost-by-component-for-two-assemblies) includes the $3.09 feeder charge for each applicable part type. The 274 parts physically fitted to two boards account for $22.5712. Minimums and loss allowances add $3.5185. Keep these specifications until both motor loads are measured.

| Parts | Decision for two prototypes |
|---|---|
| U3/U4, $10.99 with feeder | Keep [TPS56837H](https://www.ti.com/lit/ds/symlink/tps56837h.pdf). Four parts cost $1.9751 each. Ten reach the $1.6631 tier. The cheaper [SY8368QNC](https://jlcpcb.com/partdetail/SilergyCorp-SY8368QNC/C125897) uses a different pinout and switching frequency. |
| F1, $6.01 with feeder | The supplier bills five fuses for the two-board lot. The [8 A fuse](../entry/README.md) has 5.8 mΩ nominal cold resistance. An 8.4 mΩ alternative raises cold loss at 5 A from 0.145 to 0.210 W. Retain the low-loss fuse and check source protection. |
| L1/L2, $4.44 with feeder | The [lower-cost 4.7 µH alternative](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209161100_SOREDE-SRYH-1040C-YF4R7MT00_C5123007.pdf) has 16.5 mΩ winding resistance and a 9 A current rating. Keep the 14 mΩ, 11 A part. |
| U1 and J1, $7.72 with feeders | The MCU itself costs $0.5408 and the socket $0.2301. The two feeder setups account for $6.18. Keep the verified WCH pin assignment and the upright connector. |
| R30/R38 and R31/R39, $6.95 with feeders | A [21 kΩ precision upper](https://jlcpcb.com/partdetail/YAGEO-RT0402BRD0721KL/C852638) and [2 kΩ Basic lower](https://jlcpcb.com/partdetail/4516-0402WGF2001TCE/C4109) save about $3.31 but change 6.99 V to 6.90 V. Using the [same tolerance calculation](../sim/filter.md#setpoint-startup-and-supervision), the low limit falls from 6.854 to 6.684 V. Keep both precision parts. |
| 22 µF capacitors, $2.36 | All 32 are Basic parts already. An Extended substitute adds a feeder that costs more than this entire line. Preserve the [DC bias and load release margins](../sim/filter.md). |
| K1/K2, $2.01 | The [less expensive relay](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2309121625_JIEYING-RELAY-JY3FF-S-DC12V-A_C17702443.pdf) requires a different factory pin map and hole review. Confirm lead fit and fill at the existing 1.5 mm plated holes. |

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

The 13 December 2026 JLCPCB Economic checkout shows $8.00 for the five bare boards and $98.57 for populating all five. The component export lists five assemblies and $54.8295 of parts. All 38 order codes and 137 per-board placements matched. The [estimate](check.py) reproduces all 38 exported quantities and amounts before rounding. Basic parts are charged at fitted count. For other parts, the model takes the larger of the catalog minimum and fitted quantity plus loss. Verify this assumption for a fresh order.

The reference shows seven feeder fees totaling $21.63. Their assignment follows the [Economic SMT fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) and the saved Basic, Preferred and Extended tiers. The quote also includes $8.24 setup, $1.55 stencil and $3.61 hand-soldering labor. These are held fixed. For two assemblies only the $2.82 SMT, $4.98 manual assembly and $0.91 nitrogen charges scale by 2/5, rounded per line. Use the resulting $72.60 as a planning figure.

No separate shell-joint, inspection or placement confirmation fee was visible. Keep the [review steps](../JLCPCB/README.md#assembly-and-approval). If separately charged, allow about $0.45 for placement confirmation and check the cost of any X-ray inspection. Recheck all fees, stock, shipping and the final invoice before ordering.

### Switzerland

The [workbook](Rev-E-costs-BOM-2.xlsx) keeps freight and discounts separate. The five-assembly checkout showed **1.38 kg**. Get the shipping quote for the selected two-assembly lot. The sample freight for a bare-board shipment does not establish the cost of shipping populated boards.

If JLCPCB accepts a [USD 9 SMT coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba) in full, the $72.60 manufacturing estimate falls to **$63.60**. At the [sample exchange rate](../../sourcing/switzerland.md), that leaves only $5.11 for freight and assessable extras under the CHF 60 planning target. Check the actual invoice and budget for VAT and carrier charges.

## Repeat

Run these commands from this directory to check the saved inputs, including deliberate faults in temporary copies.

```sh
python3 check.py --schematic
python3 via_map.py
python3 -m unittest test_checks
```

To refresh market data, run `python3 catalog.py` then review the changes and run `python3 check.py --write --schematic`. Add `--pads` to the catalog command only when reviewing the supplier footprints as well. Update prices, inventory and charges from a live quote before ordering.
