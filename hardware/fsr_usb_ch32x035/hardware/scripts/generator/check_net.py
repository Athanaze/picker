import sys, xml.etree.ElementTree as ET
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import design as D
t=ET.parse(sys.argv[1]).getroot()
got={}
for n in t.find('nets'):
    name=n.get('name').lstrip('/')
    for nd in n.findall('node'):
        got[(nd.get('ref'),nd.get('pin'))]=name
bad=0; cnt=0
for c in D.C:
    for p,net in c['pins'].items():
        cnt+=1
        g=got.get((c['ref'],p))
        if net=='NC':
            if g and not g.startswith('unconnected-'): print('NC mismatch',c['ref'],p,g); bad+=1
            continue
        if g!=net: print('MISMATCH',c['ref'],p,'want',net,'got',g); bad+=1
comps=[x.get('ref') for x in t.find('components')]
print('components',len(comps),'pins checked',cnt,'mismatches',bad)
nets={}
for (r,p),n in got.items(): nets.setdefault(n,[]).append(r+'.'+p)
for n in sorted(nets):
    if not n.startswith('unconnected'): print(' %-12s %s'%(n,' '.join(sorted(nets[n]))[:160]))
