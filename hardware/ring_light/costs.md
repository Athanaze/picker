# Manufacturing one ring

**Five boards, all assembled, make one ring.** Estimated USD 21.65 or **CHF 18.90** before freight and tax, CHF 3.90 above the CHF 15 goal. Budget separately for the lead, short links, mounting hardware, printing and any factory handling extras. No order or file upload was made.

## Five identical sections, descending cost

| Item | USD per ring | CHF per ring |
|---|---:|---:|
| Economic setup | 8.18 | 7.14 |
| Five bare PCBs | 5.30 | 4.63 |
| LED feeder | 3.07 | 2.68 |
| All components | 1.89 | 1.65 |
| Stencil | 1.53 | 1.34 |
| Nitrogen allowance | 0.91 | 0.79 |
| Placement confirmation | 0.45 | 0.39 |
| SMT assembly | 0.32 | 0.28 |
| **Total** | **21.65** | **18.90** |

## Parts included above

| Code | Tier | Fitted | Billed | Unit USD | USD |
|---|---|---:|---:|---:|---:|
| [C516132](https://jlcpcb.com/partdetail/C516132) | Extended | 75 | 83 | 0.0215 | 1.7845 |
| [C17887](https://jlcpcb.com/partdetail/18575-1206W4F3000T5E/C17887) | Basic | 25 | 25 | 0.0043 | 0.1075 |

Estimate dated 13 December 2026. The [calculator](https://cart.jlcpcb.com/) returned $5.30 for five green 1.6 mm two-layer FR-4 boards in an 82 × 82 mm envelope with lead-free HASL, 1 oz copper and full test. The [assembly rates](https://jlcpcb.com/help/article/pcb-assembly-price) cover Economic top-side assembly, one Extended feeder and 200 SMT joints at $0.0016. The LED price includes eight extra pieces. The resistor uses Basic pricing. [Supplier snapshot](parts/jlc.json) includes the stock and price breaks. Nitrogen is an allowance from a different five-board checkout. Charges are rounded per fee in USD. JLCPCB must review the [curved profile](https://jlcpcb.com/help/article/pcb-dimensions) for support, handling and final price.

## Reaching CHF 15

Setup, five boards, stencil and the single LED feeder already total $18.08 (CHF 15.79) before buying or placing a single component. Even removing all resistor and LED material cost would miss the target. Keeping the high-CRI LED and looking for an eligible assembly discount makes the largest practical difference.

| Checkout assumption | USD | CHF | CHF with 8.1% if taxed |
|---|---:|---:|---:|
| No discount | 21.65 | 18.90 | 20.43 |
| Eligible $6 SMT coupon | 15.65 | 13.66 | 14.77 |
| Eligible $9 SMT coupon | 12.65 | 11.05 | 11.94 |

Use the first line for planning a combined shipment. JLCPCB [advertises $6 and $9 assembly coupons](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba). Its [coupon rules](https://jlcpcb.com/help/article/how-do-i-use-a-coupon-for-my-order) restrict combined and existing orders. Check eligibility and compare the extra freight before separating an order. Count a discount only where it appears at checkout. The EasyEDA-only offer does not apply to this KiCad package.

CHF uses the [camera budget](../cam_io/sourcing/switzerland.md) assumption of CHF 0.87315 per USD. The last column illustrates [Swiss VAT](https://www.bazg.admin.ch/en/import-taxes-vat-on-imported-goods) on the goods alone. Actual import tax depends on the shipment, applicable exchange rate, assessable shipping and other charges. These are incremental hardware estimates. Freight and carrier fees require checkout.

A second LED type or an assembled connector would add cost. Bare solder pads allow one optional cable-mounted XT60 for the entire ring. No through-hole assembly is needed. The quoted process needs both copper layers and plated vias. Metal-core and single-sided processes would need new routing and a new quote.

Run `python3 costs.py` to check the saved budget. Update inputs and use `--write` to regenerate.
