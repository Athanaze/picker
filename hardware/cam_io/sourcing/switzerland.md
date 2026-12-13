# Delivery to Switzerland · Rev E

[Manufacturing costs](../rev_e/sourcing/budget.md) · [Editable workbook](../rev_e/sourcing/Rev-E-costs-BOM-2.xlsx) · [Delivery scenarios](../rev_e/sourcing/README.md#switzerland)

The engineering estimate for two assembled boards and three bare boards is **USD 75.96 before freight**. The [JLCPCB calculator](https://cart.jlcpcb.com/) showed DHL Express at USD 18 for five bare boards (0.28 kg) on 13 December 2026. The populated boards and packaging may change the rate. Use the assembled order quote when available.

The example uses the [customs selling rate dated 11 December 2026](https://www.backend-rates.bazg.admin.ch/api/xmldaily?d=2026-12-11&locale=en) of CHF 0.87315 per USD. USD 93.96 gives about CHF 82.04 for goods and freight. Including an assumed [DHL Express Worldwide disbursement fee](https://ebilling.dhl.com/gpp/web/faq/ch/) of CHF 19 and budgeting for 8.1% tax on that fee as well gives **CHF 109.23**. Verify the actual service and any prepaid fees first.

## How to repeat the check

1. Use the final invoice after any commercial discount and the actual shipping cost. Include other assessable charges. Check the [customs selling rate](https://www.bazg.admin.ch/en/exchange-rates-sell) applicable at import.
2. Check [Swiss import VAT rules](https://www.bazg.admin.ch/en/receipt-of-letters-and-parcels). The CHF 60 planning target leaves a small margin against the CHF 5 tax collection limit at 8.1%. It is a budget target.
3. Run the following from this directory for a goods and freight check. The script flags the example as over budget and returns a nonzero exit code. It excludes clearance and disbursement fees. Use the workbook for full delivered costs.

```sh
python3 swiss_budget.py 75.96 18.00 0.87315
```
