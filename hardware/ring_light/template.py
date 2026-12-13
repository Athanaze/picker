"""A4 mounting and orientation check with coordinates from the routed KiCad board."""
import math
from pathlib import Path
import sys
import cairosvg

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'cam_io/rev_e/design/scripts'))
from sexp import load,find,findall

b=load('ring.kicad_pcb')
ox,oy=find(find(b,'setup'),'aux_axis_origin')[1:3]
c=(105,134)
a=['<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">',
   '<rect width="210" height="297" fill="white"/>',
   '<g font-family="DejaVu Sans" fill="#163143">']


def text(x,y,label,size=3.15,anchor='middle',bold=0,color='#163143'):
    a.append(f'<text x="{x}" y="{y}" font-weight="{700 if bold else 400}" font-size="{size}" fill="{color}" text-anchor="{anchor}">{label}</text>')


def circle(x,y,r,fill,stroke='#163143',width=.2):
    a.append(f'<circle cx="{x}" cy="{y}" r="{r}" stroke="{stroke}" stroke-width="{width}" fill="{fill}"/>')


def path(points,stroke='#163143',width=.2,fill='none'):
    a.append(f'<path d="M{" L".join(str(x)+" "+str(y) for x,y in points)}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')


text(12,14,'PICKER    /    CAMERA LIGHT      •      REV A',3.4,'start',1,'#087565')
text(198,14,'1 : 1     /     A4     /     mm',3.2,'end',1)
text(12,25,'Ring mounting template',7,'start',1)
text(198,25,'Component side',3.6,'end')
circle(*c,95,'#e7f3ef')
circle(*c,75,'white')
circle(*c,80.5,'none','#819c9e',.14)
for f in findall(b,'footprint'):
    ref=find(f,'property')[2]
    x,y,*ang=find(f,'at')[1:]
    x,y=x-ox+10,y-oy+229
    deg=-(ang[0] if ang else 0)
    if ref.startswith('H'):
        r=find(find(f,'pad'),'drill')[1]/2
        circle(x,y,r,'white')
        if r>1:
            path([(x-3.5,y),(x+3.5,y)])
            path([(x,y-3.5),(x,y+3.5)])
            circle(x,y,3,'none','#819c9e',.14)
    if ref.startswith(('D','R')):
        a.append(f'<g transform="translate({x} {y}) rotate({deg})">')
        if ref[0]=='D':
            a.append('<rect x="-2.0575" y="-1.4" width="3.5" height="2.8" rx=".35" fill="#f9c856" stroke="#835900" stroke-width=".15"/>')
            path([(-2.7,-1.5),(-2.7,1.5)],'#5f675f',.32)
        else:
            a.append('<rect x="-1.6" y="-.8" width="3.2" height="1.6" fill="#546676"/>')
        a.append('</g>')
    if ref=='J1':
        assert (x,y)==(105,52)
        path([(x-8,y-1.5),(x-5.4,y-4.05),(x+8,y-4.05),(x+8,y+4.05),(x-5.4,y+4.05),(x-8,y+1.5),(x-8,y-1.5)],fill='#f9c856')
        for i,t in [(-1,'−'),(1,'+')]:
            circle(x+i*3.6,y,2,'white')
            text(x+i*3.6,y+1.2,t,3.5,bold=1)
for x,s,label in [(101.4,-1,'GND   /   pin 2'),(108.6,1,'+12 V   /   pin 1')]:
    path([(x,55),(x,62),(x+4*s,66),(x+15*s,66)])
    text(x+16*s,67,label,3.2,'start' if s==1 else 'end',1)
text(105,80,'XT60PB-M     •     mate with XT60-F',3.6,bold=1)
text(105,90,'Match the moulded polarity marks before connecting power.')
text(105,116,'Ø150 opening',6,bold=1)
text(105,124,'Ø190 outside    /    20 wide')
for p in [[(30,134),(101,134)],[(109,134),(180,134)],[(105,130),(105,138)],[(103,134),(107,134)]]:
    path(p,'#087565',.25)
for x,s in [(30,1),(180,-1)]:
    path([(x+3*s,133),(x,134),(x+3*s,135)],'#087565',.35)
text(105,151,'4 × Ø3.2 on Ø161 bolt circle',4.15,bold=1)
text(105,160,'Hole centres ±56.922 horizontally and vertically')
text(105,168,'Use Ø6 max nylon spacers. The three small holes are for tooling.')
text(105,182,'72 × 4000 K     /     LED pitch 5°     /     Ø180 optical circle',3.1,bold=1,color='#087565')
path([(12,238),(198,238)],'#087565',.35)
text(12,247,'Print at actual size. Disable all page scaling.',3.55,'start',1)
text(12,255,'Confirm 100 mm between the end ticks before using the template.',3.2,'start')
path([(12,265),(112,265)],width=.32)
for i in range(11):
    x=12+i*10
    path([(x,265),(x,259 if i%5==0 else 262)],width=.32)
    if i%5==0:text(x,271,str(i*10),2.8)
text(12,284,'Verify control cable clearance and camera field of view on the mechanism.',3.05,'start')
a.append('</g></svg>')
svg='\n'.join(a)+'\n'
dest=Path('media/fit.svg')
if '--write' in sys.argv:
    dest.write_text(svg)
    cairosvg.svg2pdf(bytestring=svg.encode(),write_to='media/fit.pdf')
if dest.read_text()!=svg:raise ValueError('Stale template')
print('Verified mounting template against the routed positions.')
