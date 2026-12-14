# Factory review and cost · Rev E3

**Estimated cost per assembled board is $33.68 for two prototypes or $20.32 for five.** Both figures include fabrication of five PCBs. Shipping and import charges are extra.

**Hold fabrication.** The 38 [catalog codes](catalog.json) passed stock, process and Economic PCBA checks at the recorded time. Confirm the new price, lead forming, connector assembly and [qualification plan](../README.md#qualification-sequence). Servo current, braking, converter and connector temperatures still require measurements.

[Costs ranked for two assemblies](budget.md#cost-by-component-for-two-assemblies) · [Excel calculator](Rev-E3-costs-BOM-4.xlsx) · [Upload kit and checklist](../JLCPCB/README.md) · [Art and drill checks](../design/production/artwork-audit.txt) · [Power testing](../README.md#qualification-sequence)

## Assembly BOM 4

The cost comparison holds the assembly quantity fixed. The prototype order is **five PCBs, two assembled and three bare**. The five-assembly comparison checks whether the redesign still saves money when spread across more units.

| USD | Two assembled | Five assembled |
|---|---:|---:|
| Reference manufacturing cost | 72.60 estimated | 106.57 quoted |
| Rev E3 manufacturing estimate | 67.36 | 101.58 |
| Savings per order | 5.24 | 4.99 |
| **Savings per assembled board** | **2.62** | **1.00** |

Savings per board use the lot difference before rounding. The [itemized budget](budget.md) lists components, feeder charges, assembly, overhead and fabrication.

### Where the savings come from

* **F1.** The [Littelfuse 0251007.NRT1L](https://jlcpcb.com/partdetail/Littelfuse-0251007NRT1L/C178931) uses two through-hole leads. The new layout removes one $3.09 SMT feeder fee. The supplier minimum is two fuses, with no additional loss allowance. The fuse line, including the avoided fee, saves $5.6863 on two assemblies or $5.1940 on five.
* **K1 and K2.** The [STEIPU G3F-12MV3](https://jlcpcb.com/partdetail/STEIPU-G3F12MV3/C771743) costs $0.4460 each for four and $0.3545 each for ten. The pair saves $0.2288 on a two-board order or $1.4870 on five. Each relay has four through-hole joints.
* **Servo banks.** Four additional CL31A226KAHNNNE capacitors add $0.5896 for two assemblies or $1.4740 for five at the snapshot price. The same feeder serves all twenty on each board.
* **Assembly.** The axial fuse moves two joints to manual soldering. The extra capacitors add eight SMT joints. At the quoted rates these changes together add $0.09 to the combined SMT and manual charge for two boards and $0.22 for five.
* **Allowances.** Two prototypes use 282 parts and the estimate bills 329, with $22.0904 for fitted components and $1.7638 for minimums and loss. Five assemblies use 705 parts and the estimate bills 742.

### Inspect the new footprints

F1 uses 2.00 mm lands with 1.20 mm plated holes on a **12.00 mm pitch**. Ask the assembler to confirm axial lead forming at that pitch, body seating, solder fill and clearance to the jack. The [7 A fuse](https://www.littelfuse.com/assetdocs/littelfuse_fuse_251_253_datasheet.pdf?assetguid=f47a0bb7-8ede-4679-9646-7114c3787688#page=2) has 10.7 mΩ nominal cold resistance. At 5 A that gives a 53.5 mV drop and about 0.268 W dissipation before heating. Measure temperature and voltage drop on the prototype. Keep the [5 A input ceiling and short-circuit protected supply](../entry/README.md). A fault limited to 5 A can persist without opening this fuse.

The [G3F drawing](https://datasheet.lcsc.com/lcsc/2009241438_STEIPU-G3F-12MV3_C771743.pdf) shows the terminals from below. The supplier footprint is rotated 180° relative to the local symbol and footprint. **Both relays use 90° in the CPL and 270° on the KiCad PCB.** Check these terminals in JLCPCB's preview before approving placement.

| Supplier pin | KiCad pin | Function | K1 | K2 |
|---:|---:|---|---|---|
| 3 | 1 | Normally open contact | OUT1 | OUT2 |
| 5 | 2 | Coil to transistor | COIL1 | COIL2 |
| 1 | 3 | Common contact | AUX1 | AUX2 |
| 2 | 4 | Coil supply | VIN | VIN |

Each relay uses four 2.20 mm lands and 1.40 mm plated holes. Confirm lead fit, finished diameter and solder fill with JLCPCB. Check the normally open state and hot pickup at low supply voltage. Keep the **12 V, 0.5 A resistive load limit per output** within the shared current budget. Check inrush separately before connecting any lighting.

## Parts retained for power and USB operation

* **Feedback.** R31 and R39 use [Vishay C844262](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262), 2.00 kΩ, 0.1%, 25 ppm/°C, 0402. The 21.3 kΩ upper resistors set the [6.99 V target](../sim/filter.md#setpoint-startup-and-supervision). Check the exact codes. A 1% tolerance would consume voltage headroom during braking.
* **Input.** The [BZT52B12 gate clamp](../entry/README.md#gate-protection) is C22395569. Check marking 2WH and the cathode stripe at pin 1. The KiCad STEP model uses the nominal SOD-123 envelope.
* **Power.** Keep the two 8 A TPS56837H stages, inductors, full capacitor banks, 4 A male headers and four copper layers. These choices preserve the existing [voltage and load release margins](../sim/filter.md).
* **Verification.** The [regression tests](test_checks.py) check the approved codes and reject changes to the relay pin map, CPL angles, hole diameters, pad geometry, feedback, connector polarity and gate clamp. The [artwork audit](../design/production/artwork-audit.txt) checks ten Gerbers, two drill files and the upload kit.

| Parts | Decision for two prototypes |
|---|---|
| U3/U4, $10.99 with feeder | Keep [TPS56837H](https://www.ti.com/lit/ds/symlink/tps56837h.pdf). Four parts cost $1.9751 each. Ten reach the $1.6631 tier. The cheaper [SY8368QNC](https://jlcpcb.com/partdetail/SilergyCorp-SY8368QNC/C125897) uses a different pinout and switching frequency. |
| L1/L2, $4.44 with feeder | The [lower-cost 4.7 µH alternative](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209161100_SOREDE-SRYH-1040C-YF4R7MT00_C5123007.pdf) has 16.5 mΩ winding resistance and a 9 A current rating. Keep the 14 mΩ, 11 A part. |
| U1 and J1, $7.72 with feeders | The MCU itself costs $0.5408 and the socket $0.2301. The two feeder setups account for $6.18. Keep the verified WCH pin assignment and the upright connector. |
| R30/R38 and R31/R39, $6.95 with feeders | A [21 kΩ precision upper](https://jlcpcb.com/partdetail/YAGEO-RT0402BRD0721KL/C852638) and [2 kΩ Basic lower](https://jlcpcb.com/partdetail/4516-0402WGF2001TCE/C4109) save about $3.31 but change 6.99 V to 6.90 V. Using the [same tolerance calculation](../sim/filter.md#setpoint-startup-and-supervision), the low limit falls from 6.854 to 6.684 V. Keep both precision parts. |
| 22 µF capacitors, $2.95 | All 40 are Basic parts already. An Extended substitute adds a feeder that costs more than this entire line. Preserve the [DC bias and load release margins](../sim/filter.md). |

## Fabrication details

* **U3 and U4.** Use the [TI RPA0010A land and stencil drawings](https://www.ti.com/lit/ds/symlink/tps56837h.pdf), including the three fingers on VIN and two paste openings on each of SW and PGND. The EasyEDA VIN centre differs by 0.4001 mm because it describes a different land shape. [Placement checks](placement.py) guard actual dimensions, custom copper and paste. Confirm the final mask expansion, dam widths, paste, component orientation and inspection with JLCPCB.
* **L1 and L2.** The FXL1050 drawing specifies 4.1 mm square pads at ±4.75 mm. The supplier library uses smaller pads farther apart. See the [converter notes](../sim/filter.md).
* **J2.** Verify the DC-005H-D020 center contact is 1 and sleeve contacts 2 and 3 return to ground. Confirm fit, contact resistance, polarity and current capability of the specific plug.
* **J5 and J6.** Verify 1.70 mm lands and 1.05 mm finished plated holes against Molex SD-42375-001. The drawing recommends 1.02 ±0.05 mm. The [factory standard tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) allows a larger maximum. Require review of fit and solder fill before production. A 4 A header does not qualify the female crimps or cable.
* **Drilling.** Of 398 plated positions, plug only the [336 vias](plugged-vias.png). Leave all 62 component holes including seven slots, plus the nine unplated holes, open.
* **Geometry.** [Hole checks](holes.py) found 0.250 mm minimum annulus, 0.421 mm minimum hole clearance to an unrelated trace and a 0.200 mm mask bridge. [FreeCAD](../design/production/fit.txt) found no nominal collisions. Check physical cable retention, keying, strain relief and polarity.

## USB-C connector

The HRO TYPE-C-31-D-06A has two rows of USB 2.0 contacts, an upright socket, four metal anchors and a [dimensioned drawing](https://datasheet.lcsc.com/datasheet/pdf/72623e6cda424318df1be1921e450779.pdf). Use C22464422 only. The ground connection on each shell stake uses 0.35 mm spokes across a 0.24 mm isolation gap to reduce heat flow during soldering. The [Gerber audit](../design/production/artwork-audit.txt) checks the actual annulus and spokes on each of the four layers. The 1.35 ±0.15 mm tabs still end inside the nominal 1.6 mm board. Confirm all four shell joints separately from the contact rows.

**J1 needs explicit assembly review.** Its 1.35 mm stakes end about 0.25 mm inside a nominal 1.60 mm board. The pad centers follow the HRO drawing. Slots are lengthened from 0.95 to 1.20 mm for the 2:1 plated-slot minimum. Width is 0.60 mm and the lands are 1.70 × 1.10 mm. No stencil paste is assigned to the slots. Confirm solder fill, inspection and retention on **all four** through-hole joints in addition to the 16 SMT contacts. Ask the assembler to confirm both 0.50 mm unplated locator holes and seating tolerances. The supplier library uses the older -06 pattern. The [audit](placement.py) uses the -06A drawing for the final contact centers and dimensions. A nominal [mechanical fit check](../design/production/fit.txt) cannot establish retention or solder quality.

**Why keep the USB feeder fee?** The [SHOU HAN through-hole socket](https://jlcpcb.com/partdetail/SHOUHAN-TYPE_C_16PLC_H65/C56359768) calls for 0.70 mm holes on a 1.10 mm pitch. Its 0.40 mm wall-to-wall spacing falls below this board’s [0.45 mm minimum](../design/cam_io.kicad_dru). The [HH Y385](https://jlcpcb.com/partdetail/HH-HH_16P_TYPE_C_Y385/C52209107) still needs an SMT feeder and has even shorter anchors for a 1.0–1.2 mm board. Keep the HRO socket pending assembly review.

## Before payment

Use the [upload sequence and review checklist](../JLCPCB/README.md). The checklist identifies every file and includes the via instructions, production proof review and assembly questions.

## What the budget covers

The [estimate](check.py) uses the 13 December 2026 JLCPCB Economic checkout to price a five-PCB lot. The reference checkout showed $8.00 fabrication plus $98.57 for five assemblies, including $54.8295 of parts before rounding. The two-assembly reference was a projection from the same data. **Both Rev E3 columns require a fresh checkout.** Basic parts are charged at fitted count. For other parts the model uses the greater of catalog minimum and fitted count plus loss.

Six distinct Extended SMT codes incur the recorded $3.09 per feeder. The nine Extended through-hole types have no feeder fee in this estimate. The [public fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) can differ from the checkout. Confirm that JLCPCB classifies both new parts as Wave Soldering and includes their assembly.

| Charge | Calculation |
|---|---|
| Fixed per batch | $8.00 fabrication, $8.24 setup, $1.55 stencil, $3.61 hand-soldering labor |
| SMT | $2.82 × 319/313 joints × assembled quantity/5 |
| Manual | $4.98 × 62/60 joints × assembled quantity/5, including four USB shell joints |
| Nitrogen | $0.91 × assembled quantity/5 |

Round each fee once after scaling.

No separate shell-joint, inspection or placement confirmation fee was visible. Keep the [review steps](../JLCPCB/README.md#assembly-and-approval). Recheck all fees, stock, shipping and the final invoice before ordering.

### Switzerland

The [workbook](Rev-E3-costs-BOM-4.xlsx) keeps freight and discounts separate. Obtain shipping for the actual lot of two assembled and three bare boards. The reference weight of 1.38 kg was for five assemblies.

At the [sample exchange rate](../../sourcing/switzerland.md) of CHF 0.87315 per USD, $67.36 leaves **$1.35** for freight and other assessable costs under the CHF 60 planning target. If a $9 discount appears in full on the commercial invoice, $58.36 of goods leaves **$10.35**. Recheck freight, the [applicable exchange rate](https://www.bazg.admin.ch/en/exchange-rates-sell), [import VAT](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) and any carrier fees before payment.

## Repeat

Run these commands from this directory to check the saved inputs, including deliberate faults in temporary copies.

```sh
python3 check.py --schematic
python3 via_map.py
python3 -m unittest test_checks
```

To refresh market data, run `python3 catalog.py` then review the changes and run `python3 check.py --write --schematic`. Add `--pads` to the catalog command only when reviewing the supplier footprints as well. Update prices, inventory and charges from a live quote before ordering.
