"""Independently check the circuit topology, fitted parts, X/Y/rotation and supplier pads."""
import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'cam_io/rev_e/design/scripts'))
from sexp import load, find, findall


def check(value, message):
    if not value:
        raise ValueError(message)


def geo(x,y,angle):
    a=math.radians(angle)
    return x*math.cos(a)+y*math.sin(a), y*math.cos(a)-x*math.sin(a)


def main():
    with tempfile.TemporaryDirectory() as t:
        xml=Path(t)/'sch.xml'
        subprocess.run(['kicad-cli','sch','export','netlist','--format','kicadxml','-o',str(xml),'ring.kicad_sch'],check=True)
        tree=ET.parse(xml)
    nets=[frozenset(n.get('ref')+'.'+n.get('pin') for n in net.findall('node')) for net in tree.findall('nets/net')]
    expected=[{'J1.1','J2.1'} | {f'D{3*k+3}.2' for k in range(5)}, {'J1.2','J2.2'} | {f'R{k+1}.2' for k in range(5)}]
    for i in range(5):
        a,b,c=3*i+1,3*i+2,3*i+3
        expected += [{f'D{c}.1',f'D{b}.2'}, {f'D{b}.1',f'D{a}.2'}, {f'D{a}.1',f'R{i+1}.1'}]
    check(len(nets)==17 and set(nets)==set(map(frozenset,expected)), 'Series wiring or polarity')
    parts=json.loads(Path('parts/jlc.json').read_text())
    refs={'D'+str(i+1):'C516132' for i in range(15)}
    refs.update({'R'+str(i+1):'C17887' for i in range(5)})
    with open('fabrication/BOM.csv') as f:
        bom=list(csv.DictReader(f))
    listed=[(r,row['LCSC Part #']) for row in bom for r in row['Designator'].split(',')]
    check(len(listed)==len(refs) and dict(listed)==refs and len(bom)==2, 'Part assignments')
    for row in bom:
        c=row['LCSC Part #']
        p=parts[c]
        check(row['Comment']==p['mpn'] and 'Economic' in p['service'] and p['stock']>=5*row['Designator'].count(',')+5+p['loss'], c)
    with open('fabrication/CPL.csv') as f:
        rows=list(csv.DictReader(f))
    poses={r['Designator']:(float(r['Mid X'].removesuffix('mm')),float(r['Mid Y'].removesuffix('mm')),float(r['Rotation'])) for r in rows}
    check(poses.keys()==refs.keys() and len(rows)==20 and all(r['Layer']=='Top' for r in rows),'CPL coverage')
    board=load('ring.kicad_pcb')
    ox,oy=find(find(board,'setup'),'aux_axis_origin')[1:3]
    seen=set()
    holes=[]
    links=set()
    corner=75*math.sin(math.radians(9.24))
    worst=0
    for fp in findall(board,'footprint'):
        fields={p[1]:p[2] for p in findall(fp,'property')}
        ref=fields['Reference']
        x,y,*a=find(fp,'at')[1:]
        x,y=x-ox,oy-y
        angle=a[0] if a else 0
        pads={p[1]:p for p in findall(fp,'pad')}
        if ref.startswith('H'):
            holes.append(find(pads[''],'drill')[1])
            continue
        if ref in ('J1','J2'):
            links.add(ref)
            check(find(fp,'layer')[1]=='B.Cu' and set(pads)=={'1','2'},ref+' placement')
            for pin,net,r in [('1','/VIN',89),('2','/GND',81)]:
                p=pads[pin]
                check(find(p,'net')[1]==net and set(find(p,'layers')[1:])=={'B.Cu','B.Mask'},ref+' wire polarity or paste')
                u,v=geo(*find(p,'at')[1:3],angle)
                check(abs(math.hypot(x+u+corner,y-v+corner)-math.hypot(r,3.4))<.001,ref+' pad radius')
            continue
        c=refs[ref]
        check(ref not in seen and fields['LCSC']==c and fields['MPN']==parts[c]['mpn'],ref)
        seen.add(ref)
        cx,cy,ca=poses[ref]
        check(abs((ca-angle+180)%360-180)<1e-5 and math.dist((cx,cy),(x,y))<.001,ref+' pose')
        check(set(pads)=={'1','2'},ref+' pin count')
        for pin,sx,sy,w,h in parts[c]['land']['pads']:
            p=pads[pin]
            px,py=find(p,'at')[1:3]
            du,dv=geo(px,py,angle)
            u,v=geo(sx,sy,ca)
            offset=math.dist((cx+u,cy-v),(x+du,y-dv))
            worst=max(worst,offset)
            check(offset<.045, ref+' projected pad '+pin)
            check(abs((find(p,'at')[3:]+[0])[0]-angle)%180<.001,ref+' copper angle')
            if ref[0]=='D':
                check([round(px,4),round(py,4),*find(p,'size')[1:]]==([-1.1075,0,2.33,2.38] if pin=='1' else [1.1075,0,1.1,2.38]),ref+' HR6 lands')
            elif ref[0]=='R':
                check(find(p,'size')[1:]==[1.21,1.7],ref+' R lands')
        if ref[0]=='D':
            deg=65.5/14*(int(ref[1:])-1)+12.25
            t=math.radians(deg)
            dx,dy=geo(-.3075,0,ca)
            check(abs((ca+deg+180)%360-180)<.001 and math.dist((cx+dx,cy-dy),(-corner+90*math.sin(t),-corner+90*math.cos(t)))<.001,ref+' optical centre')
    check(links=={'J1','J2'} and seen==set(refs),'Connector orientation or missing parts')
    check(sorted(holes)==[1.152]*3+[3.4]*2 and len(findall(board,'via'))==9,'Drill count')
    print('Verified 17 nets including each series path and LED polarity. 20 CPL positions on the top side.')
    print(f'40 projected lands, largest supplier-centre difference {worst:.4f} mm. 15 optical centres at R90 mm.')


if __name__=='__main__':
    main()
