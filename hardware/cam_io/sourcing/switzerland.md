# Delivery to Switzerland · Rev E2

[Manufacturing costs](../rev_e/sourcing/budget.md) · [Editable workbook](../rev_e/sourcing/Rev-E2-costs-BOM-3.xlsx) · [Delivery scenarios](../rev_e/sourcing/README.md#switzerland)

For five PCBs and two fully assembled prototypes, the estimate is **USD 66.74** before freight. The 1.38 kg quote applies to five assembled boards. Use the carrier quote for the final order.

At the [11 December 2026 customs rate](https://www.backend-rates.bazg.admin.ch/api/xmldaily?d=2026-12-11&locale=en) of CHF 0.87315 per USD, the goods alone reach CHF 58.27. Only USD 1.97 remains for freight and extras under the CHF 60 planning target. If a USD 9 discount appears on the commercial invoice, USD 57.74 converts to CHF 50.42 and leaves USD 10.97. Verify the actual invoice and whether taxes and [clearance fees](https://ebilling.dhl.com/gpp/web/faq/ch/) are prepaid.

## How to repeat the check

1. Use the final invoice after any commercial discount and the actual shipping cost. Include other assessable charges. Check the [customs selling rate](https://www.bazg.admin.ch/en/exchange-rates-sell) applicable at import.
2. Check [Swiss import VAT rules](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels). The CHF 60 planning target leaves a small margin against the CHF 5 tax collection limit at 8.1%. It is a budget target.
3. Run the following from this directory for a goods and freight check. These scenarios start at zero freight so the script reports how much headroom remains. Replace zero with the shipping quote. The script returns a nonzero exit code above the planning target. It excludes clearance and disbursement fees. Use the workbook for full delivered costs.

```sh
python3 swiss_budget.py 57.74 0 0.87315
python3 swiss_budget.py 66.74 0 0.87315
```
