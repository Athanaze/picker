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


# Orient the unjoined seam at twelve o'clock. Mirror X to show the solder side.
def polar(radius,deg):
    angle=math.radians(deg)
    return c[0]-radius*math.sin(angle),c[1]-radius*math.cos(angle)


def xy(x,y,k):
    theta=math.radians(72*k-9)
    dx,dy=x-148,y-105
    return (c[0]-dx*math.cos(theta)+dy*math.sin(theta),
            c[1]+dx*math.sin(theta)+dy*math.cos(theta))


text(12,14,'PICKER    /    CAMERA LIGHT      •      REV B',3.4,'start',1,'#087565')
text(198,14,'A4   /   mm   /   Actual size',3.2,'end',1)
text(12,25,'Wiring and mounting',7,'start',1)
text(198,25,'Rear view   •   LEDs face down',3.6,'end')
links={}
rails={'1':'#cd3525','2':'#173859'}
for k in range(5):
    outline=[]
    for r,steps in ((95,range(151)),(75,reversed(range(151)))):
        outline.extend(polar(r,72*k+.24+71.52*i/150) for i in steps)
    path([*outline,outline[0]],'#367769',.22,'#e7f3ef')
    x,y=polar(67,36+72*k)
    circle(x,y,4.2,'#087565','none')
    text(x,y+1.4,'ABCDE'[k],4.0,bold=1,color='white')
    for f in findall(b,'footprint'):
        ref=find(f,'property')[2]
        fx,fy,*angles=find(f,'at')[1:]
        x,y=xy(fx,fy,k)
        if ref.startswith('H'):
            r=find(find(f,'pad'),'drill')[1]/2
            circle(x,y,r,'white')
            if r>1:
                assert abs(math.hypot(x-c[0],y-c[1])-80.5)<.001
                path([(x-3.5,y),(x+3.5,y)])
                path([(x,y-3.5),(x,y+3.5)])
                circle(x,y,3,'none','#819c9e',.14)
        elif ref.startswith('J'):
            for p in findall(f,'pad'):
                px,py=find(p,'at')[1:3]
                angle=math.radians(-angles[0])
                u,v=xy(fx+px*math.cos(angle)-py*math.sin(angle),
                       fy+px*math.sin(angle)+py*math.cos(angle),k)
                pin=p[1]
                links[k,ref,pin]=(u,v)
                w,h=find(p,'size')[1:3]
                a.append(f'<rect x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" transform="translate({u} {v}) rotate({angles[0]+9-72*k})" fill="#fff" rx=".42" stroke="{rails[pin]}" stroke-width=".38"/>')
for pin,col in rails.items():
    for k in range(4):
        p,q=links[k,'J2',pin],links[k+1,'J1',pin]
        assert 7.47<math.dist(p,q)<7.56
        path([p,q],col,1.3)
        for v in [p,q]:
            circle(*v,1.08,col,'none')
    x,y=links[0,'J1',pin]
    u,v=(77,70) if pin=='1' else (89,76)
    path([(x,y),(u,y),(u,v)],col,1.2)
    circle(x,y,1.12,col,'none')
    text(u,v+4,'+12 V' if pin=='1' else 'GND',3.3,'middle',1,col)
path([(109,49),(126,61),(144,61)],'#637776',.33)
text(129,70,'Leave open',3.1,bold=1)
text(105,92,'One feed   /   Four links per rail',4.5,bold=1)
text(105,100,'Join A to B to C to D to E. Leave E to A open.',3.38)
text(105,108,'Outer pads    +12 V',3.6,bold=1,color=rails['1'])
text(105,115,'Inner pads    GND',3.6,bold=1,color=rails['2'])
for p in [[(30,134),(101,134)],[(109,134),(180,134)],[(105,130),(105,138)],[(103,134),(107,134)]]:
    path(p,'#778e8b',.21)
text(105,149,'Ø150 opening',5.5,bold=1)
text(105,158,'Ø190 outside    /    Ø161 bolt circle',3.4)
text(105,166,'Use the ten Ø3.4 holes with crosshairs for M3 screws.',3.15)
text(105,172,'Leave the small tooling holes empty.',3.15)
text(105,187,'One switched 12 V output   •   0.5 A maximum',3.18,bold=1)
text(12,244,'Before applying power',4.4,'start',1)
text(12,252,'Check continuity along each rail, isolate the two rails and secure the feed cable.',3.13,'start')
text(12,259,'Start with current limiting. Confirm polarity on the real boards and cable.',3.13,'start')
path([(12,273),(112,273)],width=.33)
for i in range(11):
    x=12+i*10
    path([(x,273),(x,267 if i%5==0 else 270)],width=.32)
    if i%5==0:text(x,279,str(i*10),2.8)
text(120,274,'100 mm   /   Print at 100%',3.3,'start',1)
text(12,287,'Rear view only. Do not scale to fit the page. Verify the ruler before drilling.',3.05,'start')
a.append('</g></svg>')
svg='\n'.join(a)+'\n'
dest=Path('media/fit.svg')
if '--write' in sys.argv:
    dest.write_text(svg)
    cairosvg.svg2pdf(bytestring=svg.encode(),write_to='media/fit.pdf')
if dest.read_text()!=svg:raise ValueError('Stale template')
print('Verified 1:1 template, ten mounting positions and eight jumper spans against routed positions.')
