# Factory review and cost · Rev E5

**Estimated cost per assembled board is $33.56 for two prototypes or $20.10 for five.** Both figures include fabrication of five PCBs. Shipping and import charges are extra.

**Hold payment and production until the [pre-order checks](../PREORDER.md) are complete.** All 38 [catalog codes](catalog.json) passed the stock, process and Economic PCBA checks on the recorded dates. Confirm the new price, lead forming, connector assembly and [qualification plan](../README.md#qualification-sequence). Servo current, braking, converter and connector temperatures still require measurements.

[Costs ranked for two assemblies](budget.md#cost-by-component-for-two-assemblies) · [Excel calculator](Rev-E5-costs-BOM-5.xlsx) · [Upload kit and checklist](../JLCPCB/README.md) · [Art and drill checks](../design/production/artwork-audit.txt) · [Power testing](../README.md#qualification-sequence)

## Assembly BOM 5

The prototype order fabricates five boards and populates two. The [itemized budget](budget.md) uses 38 part numbers and 141 placements per assembled board.

| Assembled | Bare boards | Parts and assembly | Fabrication | Estimated order | Each assembled |
|---:|---:|---:|---:|---:|---:|
| 2 | 3 | $59.11 | $8.00 | **$67.11** | **$33.56** |
| 5 | 0 | $92.50 | $8.00 | **$100.50** | **$20.10** |

* **Population.** Each board has 120 surface-mount and 21 through-hole parts. The 319 surface joints include 12 USB contact lands and four shell feet. The 58 through-hole joints are separate.
* **Servo banks.** Each axis uses four C12891 input capacitors and six C12891 output capacitors. Order all 20 per board. Check the [placement map](../media/E5-references.png) for the two groups around each inductor.
* **Allowances.** Two prototypes use 282 parts and the estimate bills 332, with $21.7650 for fitted components and $1.9660 for minimums and loss. Five assemblies use 705 parts and the estimate bills 743.

### Fuse and relay inspection

F1 uses 2.00 mm lands with 1.20 mm plated holes on a **12.00 mm pitch**. Ask the assembler to confirm axial lead forming at that pitch, body seating, solder fill and clearance to the jack. The [7 A fuse](https://www.littelfuse.com/assetdocs/littelfuse_fuse_251_253_datasheet.pdf?assetguid=f47a0bb7-8ede-4679-9646-7114c3787688#page=2) has 10.7 mΩ nominal cold resistance. At 5 A that gives a 53.5 mV drop and about 0.268 W dissipation before heating. Measure temperature and voltage drop on the prototype. Keep the [5 A input ceiling and short-circuit protected supply](../entry/README.md). A fault limited to 5 A can persist without opening this fuse.

The [G3F drawing](https://datasheet.lcsc.com/lcsc/2009241438_STEIPU-G3F-12MV3_C771743.pdf) shows the terminals from below. The supplier footprint is rotated 180° relative to the local symbol and footprint. **Both relays use 90° in the CPL and 270° on the KiCad PCB.** Check these terminals in JLCPCB's preview before approving placement.

| Supplier pin | KiCad pin | Function | K1 | K2 |
|---:|---:|---|---|---|
| 3 | 1 | Normally open contact | OUT1 | OUT2 |
| 5 | 2 | Coil to transistor | COIL1 | COIL2 |
| 1 | 3 | Common contact | AUX1 | AUX2 |
| 2 | 4 | Coil supply | VIN | VIN |

Each relay uses four 2.20 mm lands and 1.40 mm plated holes. Confirm lead fit, finished diameter and solder fill with JLCPCB. Check the normally open state and hot pickup at low supply voltage. Keep the **12 V, 0.5 A resistive load limit per output** within the shared current budget. Check inrush separately before connecting any lighting.

## Power and USB components

* **Feedback.** R31 and R39 use [Vishay C844262](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262), 2.00 kΩ, 0.1%, 25 ppm/°C, 0402. The 21.3 kΩ upper resistors set the [6.99 V target](../sim/filter.md#setpoint-startup-and-supervision). Check the exact codes. A 1% tolerance would consume voltage headroom during braking.
* **Input.** The [BZT52B12 gate clamp](../entry/README.md#gate-protection) is C22395569. Check marking 2WH and the cathode stripe at pin 1. The KiCad STEP model uses the nominal SOD-123 envelope.
* **Power.** Keep the two 8 A TPS56837H stages, inductors, full capacitor banks, 4 A male headers and four copper layers. Review [voltage and load release margins](../sim/filter.md) before connecting the motors.
* **Verification.** The [regression tests](test_checks.py) check the approved codes and reject changes to the relay pin map, CPL angles, hole diameters, pad geometry, feedback, connector polarity and gate clamp. The [artwork audit](../design/production/artwork-audit.txt) checks ten Gerbers, two drill files and the upload kit.

## Fabrication details

* **U3 and U4.** Use the [TI RPA0010A land and stencil drawings](https://www.ti.com/lit/ds/symlink/tps56837h.pdf), including the three fingers on VIN and two paste openings on each of SW and PGND. The EasyEDA VIN centre differs by 0.4001 mm because it describes a different land shape. [Placement checks](placement.py) guard actual dimensions, custom copper and paste. Confirm the final mask expansion, dam widths, paste, component orientation and inspection with JLCPCB.
* **L1 and L2.** The FXL1050 drawing specifies 4.1 mm square pads at ±4.75 mm. The supplier library uses smaller pads farther apart. See the [converter notes](../sim/filter.md).
* **J2.** Verify the DC-005H-D020 center contact is 1 and sleeve contacts 2 and 3 return to ground. Confirm fit, contact resistance, polarity and current capability of the specific plug.
* **J5 and J6.** Verify 1.70 mm lands and 1.05 mm finished plated holes against Molex SD-42375-001. The drawing recommends 1.02 ±0.05 mm. The [factory standard tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) allows a larger maximum. Require review of fit and solder fill before production. A 4 A header does not qualify the female crimps or cable.
* **Drilling.** Of 400 plated positions, plug only the [342 vias](plugged-vias.png). Leave all 58 component holes including three slots at J2, plus the nine unplated holes, open.
* **Geometry.** [Hole checks](holes.py) found 0.250 mm minimum annulus, 0.421 mm minimum hole clearance to an unrelated trace and a 0.200 mm mask bridge. [FreeCAD](../design/production/fit.txt) found no nominal collisions. Check physical cable retention, keying, strain relief and polarity.

## USB-C connector

The supplied board measures **98 × 100 mm**. The front of J1 sits 3.16 mm inside the lower board edge and its mouth extends over a closed, unplated **23 × 2.40 mm** opening. Check the opening in the outline preview and leave the strip in place through fabrication, assembly and shipping. The rounded ends have a 1.20 mm radius. The slot runs from X20 to X43 and Y1.60 to Y4.00 mm from the lower left. This opening is routed from the profile layer and counted separately from the nine unplated drill holes.

**Before plugging in USB for the first time**, disconnect all power and support the board. Remove the 19 × 1.60 mm copper-free strip in front of J1 with two cuts at the marked lines, X22 and X41 mm. Cut only from the outer edge into the slot. Keep tools clear of the connector and avoid flexing the PCB. Clear any debris and check plug clearance before applying power. The [fit model](../design/production/fit.txt) leaves 2.50 mm on each side of a 14 mm wide plug grip after removal.

Use the side-entry [SHOU HAN TYPE-C 16P QTWT, C5187472](https://jlcpcb.com/partdetail/SHOUHAN-TYPE_C_16PQTWT/C5187472). The [drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209291730_SHOU-HAN-TYPE-C-16P-QTWT_C5187472.pdf) shows a single solder row with shared power and ground lands. Verify a top-side position of 31.50 × 8.20 mm from the lower left, rotation 0°, opening toward the edge. In the assembly preview, check all 12 contact lands and four grounded surface-mount shell feet for registration and paste. Check both plug orientations for USB enumeration, programming and communication on receipt. Provide cable strain relief.

The [placement check](placement.py) verifies 0.30 × 1.10 mm inner lands. The four outer lands are 0.60 × 1.05 mm, shortened by 0.05 mm on the locator side to maintain at least 0.22 mm of nominal copper clearance to the holes. The two Ø0.70 mm unplated locator holes are 5.78 mm apart. Confirm the actual peg fit and seating with JLCPCB. At a 0.60 mm maximum peg diameter and 0.62 mm minimum hole diameter, just 0.02 mm of diametral clearance remains before position tolerances. The [mechanical fit check](../design/production/fit.txt) uses nominal dimensions. Verify all four shell joints and retention on the delivered boards.

## Before payment

Use the [upload sequence and review checklist](../JLCPCB/README.md). The checklist identifies every file and includes the via instructions, production proof review and assembly questions.

## What the budget covers

The [estimate](check.py) uses JLCPCB Economic unit prices, feeder charges and assembly rates recorded on 13 December 2026, with J1 pricing and stock checked on 14 December. Both quantities need a fresh quote. Basic parts are charged at fitted count. Other components are billed at the larger of the supplier minimum and the fitted count plus the loss allowance.

Six distinct Extended SMT codes incur the recorded $3.09 per feeder. The nine Extended through-hole types have no feeder fee in this estimate. The [public fee schedule](https://jlcpcb.com/help/article/pcb-assembly-price) can differ from the checkout. Confirm that JLCPCB classifies F1, K1 and K2 as Wave Soldering and includes their assembly.

| Charge | Calculation |
|---|---|
| Fixed per batch | $8.00 fabrication, $8.24 setup, $1.55 stencil, $3.61 hand-soldering labor |
| SMT | $2.82 per 1,565 joints × 319 joints per board × assembled quantity |
| Manual | $4.98 per 300 joints × 58 joints per board × assembled quantity |
| Nitrogen | $0.91 × assembled quantity/5 |

Round each fee once after scaling.

The estimate excludes any extra fee for edge routing, inspection or placement confirmation. Keep the [review steps](../JLCPCB/README.md#assembly-and-approval). Recheck all fees, stock, shipping and the final invoice before ordering.

### Switzerland

The [workbook](Rev-E5-costs-BOM-5.xlsx) keeps freight and discounts separate. Obtain shipping for the actual lot of two assembled and three bare boards.

At the [sample exchange rate](../../sourcing/switzerland.md) of CHF 0.87315 per USD, $67.11 leaves **$1.60** for freight and other assessable costs under the CHF 60 planning target. If a $9 discount appears in full on the commercial invoice, $58.11 of goods leaves **$10.60**. Recheck freight, the [applicable exchange rate](https://www.bazg.admin.ch/en/exchange-rates-sell), [import VAT](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) and any carrier fees before payment.

## Repeat

Run these commands from this directory with Gerbonara 1.6.3 installed. The checks cover the component data, schematic, placements, drilled holes and board profile. The tests deliberately move the USB connector, shift its slot and sever the delivery strip in temporary copies.

```sh
python3 check.py --schematic
python3 via_map.py
python3 -m unittest test_checks
```

To refresh market data, run `python3 catalog.py` then review the changes and run `python3 check.py --write --schematic`. Add `--pads` to the catalog command only when reviewing the supplier footprints as well. Update prices, inventory and charges from a live quote before ordering.
