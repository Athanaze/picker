# Factory review and landed cost · Rev D

**Hold the order pending the USB-C joint review.** JLCPCB lists all 35 codes for Economic assembly. That confirms catalog eligibility. The factory still needs to approve the specific board and connector combination. No quote, production approval or purchase is implied.

[Ranked component costs](budget.md#cost-by-component-for-two-assemblies) · [Catalog snapshot](catalog.json) · [Placement audit](../design/production/artwork-audit.txt) · [Factory note](order-note.txt)

## What changed

Prices in USD from the December 13, 2026 snapshots. The manufacturing estimate covers five bare boards and full assembly on two or five. These two changes account for nearly all the reduction.

| Two assemblies | Rev C | Rev D | Saved |
|---|---:|---:|---:|
| MCU, two parts | 5.51 | 1.08 | 4.43 |
| Vertical USB-C, two parts | 2.63 | 0.46 | 2.17 |
| Other parts including purchase allowances | 16.10 | 15.98 | 0.12 |
| SMT joints | 1.03 | 0.91 | 0.12 |
| Five Extended SMT feeders | 15.35 | 15.35 | 0.00 |
| Fabrication, setup, stencil, through-hole work and confirmation | 23.64 | 23.64 | 0.00 |
| **Total** | **64.26** | **57.42** | **6.84** |

Both alternatives remain Extended SMT. Each code needs one feeder per order. For two populated boards the [WCH MCU](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035G8R6/C49118551) costs $4.15 with its feeder and the [HRO receptacle](https://jlcpcb.com/partdetail/Korean_HropartsElec-Type_C/C22464422) costs $3.53. The other feeders are the two TPS54302 converters, their two inductors and the input fuse. Those three groups cost $12.07 including $9.21 of feeders. Their electrical and protection requirements make the actual fee tier important when comparing replacements.

## Why this USB-C part

The HRO TYPE-C-31-D-06A has two rows of USB 2.0 contacts, an upright socket, four metal anchors and a [dimensioned drawing](https://datasheet.lcsc.com/datasheet/pdf/72623e6cda424318df1be1921e450779.pdf). Lower sticker prices were screened out for specific reasons.

| Alternative | Decision |
|---|---|
| [C2765186](https://jlcpcb.com/partdetail/C2765186), side entry | Requires edge access and changes cable direction. The price after small-order allowance was within ten cents of the selected parts for two boards. |
| [C48887156](https://jlcpcb.com/partdetail/C48887156), vertical through-hole | At 0.90 mm pitch, 0.50 mm holes and 0.20 mm copper rings leave zero clearance between adjacent lands. |
| [C49261584](https://jlcpcb.com/partdetail/C49261584), vertical through-hole | Avoids an SMT feeder. The drawing uses 0.40 mm holes. The estimated pin diagonal is 0.335 mm. At the [factory hole tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) a 0.40 mm hole can finish as small as 0.32 mm. Even a 0.45 mm hole would have very little assembly margin across 16 pins. |
| [Rev C GCT](../../sourcing/README.md#mechanical-checks-for-factory-review) | Longer 2.30 mm anchors are preferable if the factory cannot reliably solder the HRO stakes. Different footprint and routing. Never substitute this part on Rev D copper. |

**J1 is the main open assembly question.** Its 1.35 mm stakes end about 0.25 mm inside a nominal 1.60 mm board. The pad centers follow the HRO drawing. Slots are lengthened from 0.95 to 1.20 mm for the 2:1 plated-slot minimum. Width is 0.60 mm and the lands are 1.70 × 1.10 mm. No stencil paste is assigned to the slots. Confirm solder fill, inspection and retention on **all four** through-hole joints in addition to the 16 SMT contacts. Ask the assembler to confirm both 0.50 mm unplated locator holes and seating tolerances. The supplier library uses the older -06 pattern. The [audit](placement.py) uses the -06A drawing for the final contact centers and dimensions. A nominal [mechanical fit check](../design/production/fit.txt) cannot establish retention or solder quality.

## Before payment

1. Use only the [matched Rev D prototype kit](../design/production/cam_io_D_JLCPCB.zip). Unpack once. Select its inner Gerber ZIP and check 98 × 96 mm, four layers, JLC04161H-7628, 1.6 mm FR-4 TG135, 1 oz outer, 0.5 oz inner, green mask, white legend, lead-free OSP. Both inner planes are ground.
2. Select **Plugged**. Attach the [via map](plugged-vias.png) and [note](order-note.txt). Plug all 283 Ø0.30 mm vias, leave 58 plated component holes and all nine NPTH open. Select the existing three tooling holes. Check the [Gerber hash](../design/production/artwork-audit.txt).
3. Select top-side Economic assembly, lead-free solder and placement confirmation. Check **126 placements, 107 SMT and 19 through-hole**, including all ten headers, both relays, screw terminals, jack, radial fuses, Q1 and C20. Check bands, polarities, Q1 tab location and pin 1. U1 pin 1 is at the lower left in the top view. J1 A1 is upper left. The [placement CSV](../design/production/cpl_jlcpcb.csv) uses supplier rotation conventions.
4. Confirm J1 in writing before approving production. If any contact, anchor, process or part is rejected, pause and review. Do not accept silent substitutions. Check [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service), final price, invoice discounts, freight and taxes.

## What the budget covers

The [budget](budget.md) uses the [same public fabrication calculation](../../sourcing/README.md#what-the-budget-covers) as Rev C because the board outline, layer stack, via treatment and finish are unchanged. Five bare boards cost an estimated $8.00. Lead-free HASL would add $5.20 at the recorded price. The [assembly rates](https://jlcpcb.com/help/article/pcb-assembly-price) and catalog stock, loss, minimums and tiers feed [check.py](check.py). The estimate assumes JLCPCB accepts all parts, OSP and four separately soldered USB shell joints. Checkout can change these assumptions.

### Switzerland

The following examples reuse the [earlier freight and exchange-rate scenarios](../../sourcing/switzerland.md). Actual assembled shipping and coupon eligibility are unknown. The 0.87315 CHF/USD selling rate is illustrative. Only count a discount reflected on the commercial invoice.

| Two assembled | Goods | Freight example | Before import charges | CHF equivalent |
|---|---:|---:|---:|---:|
| No discount | $57.42 | $13.12 | $70.54 | CHF 61.59 |
| $9 invoice discount | $48.42 | $13.12 | $61.54 | CHF 53.73 |

[Swiss customs](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) includes freight and applies the relevant selling rate at import. Calculated VAT in the first example is CHF 4.989 at 8.1%, uncomfortably close to CHF 5. For the project's CHF 60 planning target, allow **$11.29** for freight and extras without a discount, or **$20.29** with the full $9 discount. Carrier fees may be separate. Recheck using the actual net invoice, extras and exchange rate.

```sh
python3 ../../sourcing/swiss_budget.py 57.42 13.12 0.87315
```

The calculator returns a warning status above the planning target. Refresh the component prices from this directory with `python3 catalog.py`, review changes, then run `python3 check.py --write --schematic`. Keep the matching [land snapshot](easyeda_pads_cache.json) under review when ordering.
