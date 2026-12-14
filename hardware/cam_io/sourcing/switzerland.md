# Delivery to Switzerland · Rev E5

[Manufacturing costs](../rev_e/sourcing/budget.md) · [Editable workbook](../rev_e/sourcing/Rev-E5-costs-BOM-5.xlsx) · [Delivery scenarios](../rev_e/sourcing/README.md#switzerland)

For five PCBs and two fully assembled prototypes, the estimate is **USD 67.11** before freight. Use the carrier quote for the final order.

At the [11 December 2026 customs rate](https://www.backend-rates.bazg.admin.ch/api/xmldaily?d=2026-12-11&locale=en) of CHF 0.87315 per USD, the goods alone reach CHF 58.60. Only USD 1.60 remains for freight and extras under the CHF 60 planning target. If a USD 9 discount appears on the commercial invoice, USD 58.11 converts to CHF 50.74 and leaves USD 10.60. Verify the actual invoice and whether taxes and [clearance fees](https://ebilling.dhl.com/gpp/web/faq/ch/) are prepaid.

## How to repeat the check

1. Use the final invoice after any commercial discount and the actual shipping cost. Include other assessable charges. Check the [customs selling rate](https://www.bazg.admin.ch/en/exchange-rates-sell) applicable at import.
2. Check [Swiss import VAT rules](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels). The CHF 60 planning target leaves a small margin against the CHF 5 tax collection limit at 8.1%. It is a budget target.
3. Run the following from this directory for a goods and freight check. These scenarios start at zero freight so the script reports how much headroom remains. Replace zero with the shipping quote. The script returns a nonzero exit code above the planning target. It excludes clearance and disbursement fees. Use the workbook for full delivered costs.

```sh
python3 swiss_budget.py 58.11 0 0.87315
python3 swiss_budget.py 67.11 0 0.87315
```
