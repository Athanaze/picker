"""Budget one complete 75-emitter ring. Check supplier prices before ordering."""
import csv
from decimal import Decimal as D, ROUND_HALF_UP
import json
from pathlib import Path
import sys

FX = D('0.87315')  # Planning conversion in the camera project's Swiss budget.
TAX = D('1.081')


def cash(x):
    return D(x).quantize(D('.01'), rounding=ROUND_HALF_UP)


def report():
    parts=json.loads(Path('parts/jlc.json').read_text())
    with open('fabrication/BOM.csv') as f:
        counts={r['LCSC Part #']:len(r['Designator'].split(',')) for r in csv.DictReader(f)}
    if counts!={'C516132':15,'C17887':5}:
        raise ValueError('Reprice the revised BOM')
    charges=[]
    feeders=surface=0
    material=D(0)
    for c,count in counts.items():
        part=parts[c]
        fitted=5*count
        q=fitted if part['tier']=='Basic' else max(part['minimum'],fitted+part['loss'])
        price=D(str(max((a,b) for a,b in part['usd'] if a<=q)[1]))
        if (q>part['stock'] or part['xray'] or part['audit'] or
                'Economic' not in part['service'] or part['process']!='SMT Assembly'):
            raise ValueError(c)
        feeders+=int(part['tier']=='Extended')
        surface+=fitted*len(part['land']['pads'])
        charges.append((q*price,c,part['url'],fitted,q,price,part['tier']))
        material+=price*q
    fees={'Economic setup':D('8.18'),'Five bare PCBs':D('5.30'),
          'LED feeder':feeders*D('3.07'),'All components':cash(material),
          'Stencil':D('1.53'),'Nitrogen allowance':D('.91'),
          'Placement confirmation':D('.45'),'SMT assembly':cash(surface*D('.0016'))}
    total=sum(fees.values())
    rows=['# Manufacturing one ring','',
          f'**Five boards, all assembled, make one ring.** Estimated USD {total:.2f} or '
          f'**CHF {cash(total*FX)}** before freight and tax, CHF {cash(total*FX-15)} above the CHF 15 goal. '
          'Budget separately for the lead, short links, mounting hardware, printing and any factory handling extras. '
          'No order or file upload was made.','',
          '## Five identical sections, descending cost','',
          '| Item | USD per ring | CHF per ring |','|---|---:|---:|']
    for label,value in sorted(fees.items(),key=lambda item:-item[1]):
        rows.append(f'| {label} | {value:.2f} | {cash(value*FX)} |')
    rows+= [f'| **Total** | **{total:.2f}** | **{cash(total*FX)}** |','',
            '## Parts included above','',
            '| Code | Tier | Fitted | Billed | Unit USD | USD |',
            '|---|---|---:|---:|---:|---:|']
    for t,c,url,n,q,price,tier in sorted(charges,reverse=True):
        rows.append(f'| [{c}]({url}) | {tier} | {n} | {q} | {price:.4f} | {t:.4f} |')
    rows+=['','Estimate dated 13 December 2026. The [calculator](https://cart.jlcpcb.com/) returned $5.30 for five '
           'green 1.6 mm two-layer FR-4 boards in an 82 × 82 mm envelope with lead-free HASL, 1 oz copper and full test. '
           'The [assembly rates](https://jlcpcb.com/help/article/pcb-assembly-price) cover Economic top-side assembly, '
           f'one Extended feeder and {surface} SMT joints at $0.0016. The LED price includes eight extra pieces. '
           'The resistor uses Basic pricing. [Supplier snapshot](parts/jlc.json) includes the stock and price breaks. '
           'Nitrogen is an allowance from a different five-board checkout. Charges are rounded per fee in USD. '
           'JLCPCB must review the [curved profile](https://jlcpcb.com/help/article/pcb-dimensions) for support, handling and final price.','',
           '## Reaching CHF 15','',
           'Setup, five boards, stencil and the single LED feeder already total $18.08 (CHF 15.79) '
           'before buying or placing a single component. Even removing all resistor and LED material cost would miss the target. '
           'Keeping the high-CRI LED and looking for an eligible assembly discount makes the largest practical difference.','',
           '| Checkout assumption | USD | CHF | CHF with 8.1% if taxed |',
           '|---|---:|---:|---:|']
    for label,discount in [('No discount',0),('Eligible $6 SMT coupon',6),('Eligible $9 SMT coupon',9)]:
        net=total-discount
        rows.append(f'| {label} | {net:.2f} | {cash(net*FX)} | {cash(net*FX*TAX)} |')
    rows+=['','Use the first line for planning a combined shipment. '
           'JLCPCB [advertises $6 and $9 assembly coupons](https://jlcpcb.com/news/free-assembly-1-6-layer-pcb-discount-8-20-layer-pcba). '
           'Its [coupon rules](https://jlcpcb.com/help/article/how-do-i-use-a-coupon-for-my-order) restrict combined and existing orders. '
           'Check eligibility and compare the extra freight before separating an order. Count a discount only where it appears at checkout. '
           'The EasyEDA-only offer does not apply to this KiCad package.','',
           'CHF uses the [camera budget](../cam_io/sourcing/switzerland.md) assumption of CHF 0.87315 per USD. '
           'The last column illustrates [Swiss VAT](https://www.bazg.admin.ch/en/import-taxes-vat-on-imported-goods) on the goods alone. '
           'Actual import tax depends on the shipment, applicable exchange rate, assessable shipping and other charges. '
           'These are incremental hardware estimates. Freight and carrier fees require checkout.','',
           'A second LED type or an assembled connector would add cost. Bare solder pads allow one optional cable-mounted XT60 for the entire ring. '
           'No through-hole assembly is needed. The quoted process needs both copper layers and plated vias. '
           'Metal-core and single-sided processes would need new routing and a new quote.','',
           'Run `python3 costs.py` to check the saved budget. Update inputs and use `--write` to regenerate.','']
    return '\n'.join(rows)


if __name__=='__main__':
    target=Path('costs.md')
    data=report()
    if '--write' in sys.argv: target.write_text(data)
    if data!=target.read_text():raise SystemExit('Cost report is stale')
    print('Validated five-board estimate with the two BOM codes, 100 components and one SMT feeder fee.')
