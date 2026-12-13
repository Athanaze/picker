"""Compose the connector guide and manufacturing reference chart from the final KiCad render and CPL."""
import base64,csv,html,math
from pathlib import Path
import cairosvg
from sexp import load,find,findall
from pcbkit import rot
media=Path('../media')
ink='#102e3b';muted='#486372';blue='#135997';teal='#006a60';amber='#9e4423'
def start(w,h):
    global svg
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="DejaVu Sans"><rect width="100%" height="100%" fill="#f8faf9"/>']
def text(x,y,s,size=20,col=ink,b=False,anchor='start',ang=0):
    svg.append(f'<text transform="translate({x} {y}) rotate({ang})" text-anchor="{anchor}" font-weight="{700 if b else 400}" font-size="{size}" fill="{col}">{html.escape(s)}</text>')
def path(points,color=muted,width=2,dot=False):
    pp=' '.join(f'{x},{y}' for x,y in points)
    svg.append(f'<polyline points="{pp}" stroke="{color}" fill="none" stroke-width="{width}" stroke-linejoin="round"/>')
    if dot:
        x,y=points[-1]
        svg.append(f'<circle cx="{x}" cy="{y}" r="7" fill="{color}" stroke="#fff" stroke-width="3"/>')
def save(n,scale=1):
    data=(''.join(svg)+'</svg>').encode()
    cairosvg.svg2png(bytestring=data,write_to=str(media/(n+'.png')),scale=scale)
start(1800,1500)
text(52,63,'Camera arm  /  Connector guide',43,ink,True)
text(1744,57,'PICKER     •     REV C     /     TOP VIEW',20,teal,True,'end')
path([(52,93),(1744,93)],ink,3)
# Top picture is KiCad 10 orthographic 1800 x 1650 at 0.9, centred on Edge.Cuts.
unit=10.7; ox=900-49*unit;oy=750-42*unit
def board(x,y):return ox+x*unit,oy+y*unit
k=unit/14.885
png=base64.b64encode((media/'top.png').read_bytes()).decode()
svg.append(f'<image x="{900-900*k}" y="{750-825*k}" width="{1800*k}" height="{1650*k}" xlink:href="data:image/png;base64,{png}"/>')
for x,lab,net in [(26.25,'J3   OUT 1','K1'),(44.25,'J4   OUT 2','K2')]:
    cx=board(x,0)[0]
    text(cx,149,lab,22,teal,True,'middle')
    text(cx,183,'GND    +12 V',19,ink,False,'middle')
    path([(cx,202),board(x,.8)],teal,3,True)
text(1184,148,'J2   DC input',25,amber,True)
text(1184,183,'Centre positive   /   12 V, 5 A',21)
text(1184,216,'Insert with the adapter off.',20,muted)
path([(1160,160),(1000,160),board(54.7,-2.1)],amber,3,True)
text(55,148,'J3 and J4',24,teal,True)
text(55,181,'Switched 12 V outputs',21)
text(55,215,'0.5 A per load   /   DC only',20,muted)
text(55,306,'J7 – J14',24,blue,True)
text(55,339,'End stops',31,ink,True)
text(55,383,'S1 at top, S8 at bottom',20,muted)
y1=board(0,2)[1];y2=board(0,88)[1]
path([(366,y1),(344,y1),(344,y2),(366,y2)],blue,3)
for i in range(8):path([(344,board(0,6.5+11*i)[1]),(366,board(0,6.5+11*i)[1])],blue,3)
def labels(x,y,lines,color):
    text(x,y,'PINS FROM TOP',17,color,True)
    for j,(a,b) in enumerate(lines):
        y1=y+42+j*48
        svg.append(f'<rect x="{x}" y="{y1-24}" rx="5" width="32" height="32" fill="{color}"/>')
        text(x+16,y1,a,20,'#fff',True,'middle')
        text(x+48,y1,b,20)
labels(55,458,[('V','3.3 V via 220 Ω'),('G','Ground'),('S','Switch signal')],blue)
for i,s in enumerate(['Use G and S alone','for a dry contact.','','Check wire order and','plug fit before power.']):text(55,689+i*31,s,20,muted)
text(55,944,'Status LED',22,blue,True)
for i,s in enumerate(['Slow blink   Idle','Solid            Armed','Fast blink    Fault']):text(55,985+i*32,s,19,muted)
path([(255,942),(307,942),(307,1272),(board(21.5,72)[0],1272),board(21.5,72)],blue,2.5,True)
text(1471,318,'PWM SERVOS',18,teal,True)
for j,(name,y) in enumerate([('J5   Pan',30.4),('J6   Tilt',64.4)]):
    cy=board(0,y)[1]
    text(1471,cy-25,name,27,teal,True)
    path([(1710,cy),(1435,cy)],teal,3,True)
    labels(1471,cy+50,[('G','Ground'),('+','6 V supply'),('S','PWM signal')],teal)
for j,s in enumerate(['Servo and switch','pin orders differ.']):text(1471,381+31*j,s,21,amber,True)
for x,label,xx in [(31.5,'J1  USB-C ↑',31.5),(43,'BOOT',43),(53,'RESET',53)]:
    cx=board(x,90)[0]
    path([(cx,1291),board(x,86.8 if x==31.5 else 87.2)],teal,2.5,True)
    text(cx,1324,label,21,teal,True,'middle')
text(1055,1300,'USB recovery',22,ink,True)
text(1055,1334,'Hold BOOT, tap RESET, then release BOOT.',20,muted)
path([(52,1386),(1744,1386)],ink,2)
text(55,1442,'FIRST POWER-UP',19,amber,True)
text(288,1442,'Start on USB alone. Leave servos, switches and lights disconnected until the rails and pin order are verified.',21)
save('guide',1.4)

# Absolute board coordinates, independent of viewpoint. Show each pad and component centre.
start(2160,2220)
text(95,80,'Assembly map  /  Top side',46,ink,True)
text(2055,70,'PICKER   •   REV C     /     98 × 96 mm',23,teal,True,'end')
svg.append('<rect x="100" y="155" width="1960" height="1920" rx="40" fill="#e0ebe6" stroke="#466c63" stroke-width="4"/>')
b=load('cam_io.kicad_pcb')
x0,y0=find(find(b,'setup'),'aux_axis_origin')[1:]
def conv(x,y):return (100+20*(x-x0),155+20*(y-y0+96))
for fp in findall(b,'footprint'):
    a=find(fp,'at');x,y=conv(*a[1:3]);theta=a[3] if len(a)>3 else 0
    r=find(fp,'property')[2]
    pads=findall(fp,'pad')
    svg.append(f'<g transform="translate({x} {y}) rotate({-theta})">')
    for pad in pads:
        xx,yy=[20*v for v in find(pad,'at')[1:3]]
        w,h=[v*20 for v in find(pad,'size')[1:3]]
        col='#e7a064' if pad[1] in ['1','A1'] else '#a7bbb1'
        if pad[2]=='np_thru_hole':col='#ffffff'
        corner=w/2 if pad[3]=='circle' else 2
        svg.append(f'<rect x="{xx-w/2}" y="{yy-h/2}" width="{w}" height="{h}" rx="{corner}" fill="{col}" stroke="#ffffff"/>')
    svg.append('</g>')
    size=14 if r[0] in 'RC' else 17
    if r[0]=='J' or r[0]=='K' or r in ['U1','Q1','L1','L2','C20']:size=23
    if r[0]=='H':size=12
    text(x,y+size*.32,r,size,ink,True,'middle',-90 if theta%180 else 0)
text(100,2144,'Orange indicates pin 1 or A1. Match the reference, pin pattern and polarity against the placement preview.',25,ink)
text(100,2182,'The map shows pad locations and references. Use the STEP file for nominal body envelopes.',21,muted)
save('references',1.25)
