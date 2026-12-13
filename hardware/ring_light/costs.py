"""Offline budget in USD. The bare-board calculator and PCBA prices are separate."""
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
import csv
import json
import sys


def usd(x):
    return D(x).quantize(D('.01'),rounding=ROUND_HALF_UP)


def cost(n):
    parts=json.loads(Path('parts/jlc.json').read_text())
    with open('fabrication/BOM.csv') as f:
        counts={r['LCSC Part #']:len(r['Designator'].split(',')) for r in csv.DictReader(f)}
    charges={}
    feeders=manual=surface=0
    material=D(0)
    for c,count in counts.items():
        part=parts[c]
        fitted=n*count
        q=fitted if part['tier']=='Basic' else max(part['minimum'],fitted+part['loss'])
        price=D(str(max((a,b) for a,b in part['usd'] if a<=q)[1]))
        if q>part['stock'] or part['xray'] or part['audit'] or 'Economic' not in part['service']:
            raise ValueError(c)
        if part['process']=='SMT Assembly':
            feeders+=int(part['tier']=='Extended')
            surface+=fitted*len(part['land']['pads'])
        elif part['process']=='Wave Soldering':
            manual+=fitted*len(part['land']['pads'])
        else:
            raise ValueError(c)
        charges[c]=(part['url'],q,price,q*price)
        material+=price*q
    fees={'Five bare PCBs':'23.30','Economic setup':'8.18','Parts including purchase allowances':usd(material),
          'Hand-soldering labour':'3.58' if manual else '0','Extended SMT feeders':feeders*D('3.07'),
          'Stencil':'1.53','SMT joints':surface*D('.0016'),'Nitrogen allowance':n*D('.91')/5,
          'Placement confirmation':'.45','Manual joints':manual*D('.0164')}
    fees={k:usd(v) for k,v in fees.items()}
    total=sum(fees.values())
    fees['**Order total**']=total
    fees['**Per assembled ring**']=usd(total/n)
    return charges,fees


def report():
    a,f=cost(2)
    b,g=cost(5)
    rows=['# Ring manufacturing estimate','',
          '13 December 2026, USD. Five green 1.6 mm two-layer FR-4 boards with 1 oz copper, lead-free HASL, full electrical test and top-side Economic assembly. '
          'Two assemblies leave three bare boards. Both projections exclude shipping, VAT, customs charges, coupons, cables, diffuser and unquoted factory extras. '
          'The [public calculator](https://cart.jlcpcb.com/) priced a 190 × 190 mm envelope, without a file upload. '
          'The annular outline may require supports or a price adjustment after engineering review.','',
          '| Cost | 2 assembled | 5 assembled |','|---|---:|---:|']
    rows.extend(f'| {k} | {f[k]:.2f} | {g[k]:.2f} |' for k in f)
    rows+=['','## Parts, highest cost first','',
           '| Part | Qty for 2 | Unit | Parts for 2 | Qty for 5 | Unit | Parts for 5 |',
           '|---|---:|---:|---:|---:|---:|---:|']
    for c in sorted(a,key=lambda c:-a[c][-1]):
        url,n,p,t=a[c]
        _,m,q,u=b[c]
        rows.append(f'| [{c}]({url}) | {n} | {p:.4f} | {t:.4f} | {m} | {q:.4f} | {u:.4f} |')
    rows+=['','The [catalogue snapshot](parts/jlc.json) includes the supplier land data and all price breaks. '
           'The LED purchase includes eight extra pieces. The resistor is Basic. The XT60 is Extended through-hole, with no SMT feeder charge. '
           'The assembly estimate uses [JLCPCB’s fee table](https://jlcpcb.com/help/article/pcb-assembly-price) with 192 surface joints and two wave joints per unit. '
           'Nitrogen is a rough allowance scaled from a separate five-assembly checkout, where it cost $0.91. Each fee is rounded independently.',
           '', '## Substrate and outline comparison','',
           '| Five bare boards, same bounding box and full test | USD |',
           '|---|---:|','| 2-layer green FR-4 | 23.30 |','| 1-layer white aluminum | 29.10 |','| 1-layer white copper core, OSP | 122.80 |','',
           'The [metal-core options](https://jlcpcb.com/pcb-fabrication/metal-core-pcb) have different electrical, drilling and assembly constraints. '
           'This design needs plated holes for the XT60 and the ground returns. Do not order the FR-4 plots on metal core. '
           'The [Economic service](https://jlcpcb.com/capabilities/pcb-assembly-capabilities) lists green with lead-free HASL for this stack. '
           'White solder mask has different quantity and finish limits.','',
           'Four identical 95 × 95 mm quarter boards could bring the bare-board calculator subtotal to $6.50 for ten pieces, enough for two rings and two spare quarters. '
           'Twenty quarter boards for five rings cost $23.30 before assembly. A segmented design would need a new PCB, interconnects and mechanical alignment. '
           'This revision keeps a single piece to avoid that assembly work.','',
           'Run `python3 costs.py` to check the saved estimate. Update component data and calculator inputs before using `--write` to publish new prices.','']
    return '\n'.join(rows)


if __name__=='__main__':
    target=Path('costs.md')
    data=report()
    if '--write' in sys.argv: target.write_text(data)
    if data!=target.read_text():raise SystemExit('Cost report is stale')
    print('Cost calculations checked against the three supplier codes.')
