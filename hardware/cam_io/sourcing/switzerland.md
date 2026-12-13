# Swiss delivery budget for Rev C

**Start with two assembled boards.** The [manufacturing estimate](budget.md) is USD 64.26 for the full five-PCB fabrication lot and two complete assemblies, including the USB shell joints. With a USD 9 invoice discount and USD 13.12 freight, the sample shipment costs **USD 68.38, approximately CHF 59.71**. The first batch still needs [physical acceptance tests](../BRINGUP.md).

At the sample exchange rate, keep the total assessable invoice amount **at or below USD 68.71** to stay within the CHF 60 planning target. After a USD 9 invoice discount, that leaves **USD 13.45 for freight and extras**. The example has only USD 0.33 of headroom. Without the discount, the corresponding freight allowance is USD 4.45. These are planning limits. The actual assessment depends on the invoice and customs exchange rate when the shipment enters Switzerland.

## Checkout examples

On 13 December 2026 the [JLCPCB calculator](https://cart.jlcpcb.com/) showed the following freight to Switzerland for different **bare board lots**. The larger lots illustrate how the price changes with weight. The examples below still budget for the five-board fabrication lot.

| Bare boards used for freight comparison | Shown weight | Global Standard Direct Line USD | DHL Express USD |
|---:|---:|---:|---:|
| 5 | 0.28 kg | 9.41 | 18.00 |
| 10 | 0.45 kg | 13.12 | 18.00 |
| 15 | 0.61 kg | 15.60 | 25.90 |

**The assembled shipment has no confirmed freight price.** Two populated boards with tall connectors and relays plus three bare boards may need a different package. The sample Direct Line option had a USD 65 order limit and 1.5 kg maximum. The gross USD 64.26 estimate is only USD 0.74 below that order limit. Check packed weight, route eligibility, order value and all charges at assembly checkout. A change from OSP to lead-free HASL alone would raise gross manufacturing to USD 69.46 at the [sample fabrication prices](README.md#what-the-budget-covers).

| Assembled | Manufacturing USD | Invoice discount USD | Freight USD | Delivered USD | Basis CHF | Calculated VAT CHF | Planning result |
|---:|---:|---:|---:|---:|---:|---:|---|
| 2 | 64.26 | 9.00 | 13.12 | **68.38** | **59.71** | 4.8362 | Within CHF 60 target |
| 2 | 64.26 | 9.00 | 15.60 | 70.86 | 61.87 | 5.0116 | Marginally above CHF 5 before rounding |
| 2 | 64.26 | 9.00 | 18.00 | 73.26 | 63.97 | 5.1813 | Above CHF 5 tax |
| 2 | 64.26 | 0.00 | 13.12 | 77.38 | 67.56 | 5.4727 | Above CHF 5 tax |
| 5 | 94.58 | 9.00 | 0.00 | 85.58 | 74.72 | 6.0527 | Above CHF 5 tax even before freight |

Check the [JLCPCB coupon centre](https://jlcpcb.com/coupon-center) for a qualifying [USD 9 assembly coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba). The USD 13.12 shipping example needs at least USD 8.67 off the assessable invoice to reach the CHF 60 target. Count only the discount actually reflected in the goods value on the commercial invoice. A payment credit may leave the declared value unchanged. If in doubt, use the undiscounted price. Keep the accurate invoice and proof of payment. Include other goods, insurance, delivery and all assessable charges. Check whether the seller already collects Swiss tax.

## How to repeat the check

[Swiss customs](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) includes freight to the Swiss destination and uses the selling rate on the last trading day before import tax liability arises. At the standard 8.1% rate, import VAT up to CHF 5 is waived. The authority gives CHF 62 as an approximate basis. Dividing CHF 5 by 0.081 gives CHF 61.728… before customs rounding. The CHF 60 target allows a small buffer. Courier clearance services may have separate fees.

The [official rate file dated 11 December 2026](https://www.backend-rates.bazg.admin.ch/api/xmldaily?d=2026-12-11&locale=en) gave **CHF 0.87315 per USD** for 12–14 December. Refresh the [customs selling rate](https://www.bazg.admin.ch/en/exchange-rates-sell) near import. Using only that sample rate, USD 55.26 in net goods leaves USD 15.43 for freight and extras before the unrounded VAT calculation would exceed CHF 5. The tighter USD 13.45 allowance keeps the planned basis below CHF 60.

Run this in the sourcing directory with the net goods value after invoice discounts, total assessable extras including freight, and the CHF-per-USD rate. A nonzero exit status warns that the planning target has been exceeded.

```sh
python3 swiss_budget.py 55.26 13.12 0.87315
```

## Cost decision

The [Rev B estimate](https://github.com/Athanaze/picker/blob/095784d0a68ae5972d174b280f6f81701b39deb7/hardware/cam_io/sourcing/budget.md) was USD 64.68 for two assembled boards or USD 94.83 for five. Rev C adds USD 2.70 to the five-board fabrication allowance. The two radial A30-110 branch fuses remove one USD 3.07 feeder charge, and the parts and soldering totals also change. Overall Rev C costs **USD 0.42 less for two** and USD 0.25 less for five at the recorded prices. The same vertical GCT USB-C connector remains in the BOM. Confirm [lead-free OSP, stackup and assembly details](README.md#before-payment) and recalculate before paying if any quoted price changes.
