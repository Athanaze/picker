# Swiss delivery budget for Rev B

**Start with two assembled boards.** The [manufacturing estimate](budget.md) includes the entire five-PCB fabrication lot. It allows for every component, including the four shell stakes on the vertical GCT USB-C connector. The first batch needs physical acceptance tests.

At the sample exchange rate, **aim for USD 68.71 or less on the invoice including freight and other assessable costs**. With a USD 9 discount that leaves USD 13.03 for freight and extras. The CHF 60 planning target gives a small buffer. It cannot guarantee the import assessment or exclude separate carrier fees.

## Checkout examples

The [JLCPCB calculator](https://cart.jlcpcb.com/) for Switzerland on 13 December 2026 showed Global Standard Direct Line at USD 12.68 and DHL Express at USD 18.00 for a 0.43 kg example. This was a weight comparison with bare PCBs. The assembled parcel weight, eligibility and freight depend on checkout. The calculator listed a USD 65 order limit and 1.5 kg maximum for Direct Line. The USD 64.68 manufacturing estimate leaves just USD 0.32 below that order limit before discounts. Check the offered carrier and the reviewed price.

| Assembled | Manufacturing | Invoice discount | Freight | Delivered USD | Example CHF | Import VAT screen |
|---:|---:|---:|---:|---:|---:|---|
| 2 | 64.68 | 9.00 | 12.68 | **68.36** | **59.69** | Within planning target |
| 2 | 64.68 | 9.00 | 18.00 | 73.68 | 64.33 | Above threshold |
| 2 | 64.68 | 0.00 | 12.68 | 77.36 | 67.55 | Above threshold |
| 5 | 94.83 | 9.00 | 0.00 | 85.83 | 74.94 | Above threshold even before freight |

Use the [SMT coupon](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba) only if eligible. Check that the discount reduces the goods value on the commercial invoice. A payment credit may leave the declared value unchanged. If in doubt, calculate with zero discount. Keep the accurate invoice and proof of payment. Include any other goods, delivery charges, insurance or other assessable costs. Check whether Swiss tax is already collected by the seller.

## How to repeat the check

[Swiss customs](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels) includes freight to the Swiss destination and uses the last trading day's selling rate before liability arises. At 8.1%, import VAT up to CHF 5 is waived. The published approximate basis is CHF 62. A conservative calculation using the unrounded tax gives CHF 61.728… before any customs rounding. Courier clearance services can have their own fees.

The [official rate file dated 11 December 2026](https://www.backend-rates.bazg.admin.ch/api/xmldaily?d=2026-12-11&locale=en) gave **CHF 0.87315 per USD** for 12–14 December. Refresh the [customs rate](https://www.bazg.admin.ch/en/exchange-rates-sell) near import. The examples use only that rate and assume the stated price is the actual assessable amount. At that rate the mathematical freight allowance after a USD 9 invoice discount is USD 15.01 before reaching CHF 5 tax. The tighter USD 13.03 plan leaves room for small changes.

Run this from the sourcing directory with the actual invoice figures. Use the net goods amount after any invoice discount. Include all assessable USD extras in the second number. A nonzero exit status warns that the planning target has been exceeded.

```sh
python3 swiss_budget.py 55.68 12.68 0.87315
```

## Cost decision

[Rev A](https://github.com/Athanaze/picker/blob/9518f294d941deb8e86becc0e7f5d0848fe0c5f1/hardware/cam_io/sourcing/budget.md) cost an estimated USD 68.56 for two or USD 93.51 for five. The two through-hole substitutions remove USD 6.14 of feeder charges. The protected gate, assembly labour and more expensive GCT connector reduce the net saving to **USD 3.88 for two**. At five boards the new estimate is USD 1.32 higher. The cheaper vertical connector would have saved about USD 5.04 per two-board lot versus GCT but introduced an unverified fit for its data contacts. See [factory acceptance](README.md#mechanical-checks-for-factory-review).
