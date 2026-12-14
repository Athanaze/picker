"""Physical design, mm relative to board top left, CCW rotations."""
import csv,math,sys
import design as D
from sexp import S,find,findall
from pcbkit import Board,Netlist
B=Board(Netlist('layout.xml'),'lib/cam_io.pretty','cam_io')
W,H=98,90  # routed electronics area
BOTTOM=H+4  # lower edge of the 98 × 100 mm blank
RIM=6
X,Y=85,55
def at(a,b):return (X+a,Y+b)
def p(ref,x,y,a=0):
    assert ref not in B.fps,ref
    B.place(ref,*at(x,y),a%360,ref_hide=True)
def pad(ref,num):
    x,y=B.pad(ref,num)
    return x-X,y-Y
def t(net,w,*pts,back=False):
    B.track('/'+net,[at(*pt) for pt in pts],w,'B.Cu' if back else 'F.Cu')
def v(net,x,y):
    B.via('/'+net,*at(x,y),.6,.3)
def gv(*pts):
    for pos in pts:v('GND',*pos)
def txt(s,x,y,a=0,size=1,back=False):
    B.text(s,*at(x,y),size,.15,'B.SilkS' if back else 'F.SilkS',a)
def zone(net,pts,layer='F.Cu',priority=2):
    B.zone('/'+net,layer,[at(*z) for z in pts],priority=priority,clearance=.17,min_thickness=.17,connect='solid')
B.outline_roundrect(X,Y-RIM,X+W,Y+BOTTOM,2)
# The outer edge stays continuous during manufacture. In front of J1 a
# closed 23 × 2.4 mm route leaves a copper-free 1.6 mm strip to remove.
B.outline_slot(X+20,Y+H,X+43,Y+H+2.4)
GND_END=H-.4
for i,(x,y) in enumerate([(15,4),(W-4,4),(15,H-4),(W-4,H-4),(3,3-RIM),(W-3,3-RIM),(10,BOTTOM-2)]):p('H'+str(i+1),x,y)
for lay in ['F.Cu','B.Cu']:zone('GND',[(0,-RIM),(W,-RIM),(W,GND_END),(0,GND_END)],lay,0)
# Internal ground references. Relief on soldered through-hole leads, solid stitching vias.
for lay in ("In1.Cu","In2.Cu"):
    B.zone('/GND',lay,[at(0,-RIM),at(W,-RIM),at(W,GND_END),at(0,GND_END)],clearance=.245,
           min_thickness=.18,thermal_gap=.24,thermal_bridge=.35)
# The side-entry mouth sits above the internal opening, 3.16 mm inside the perimeter.
p('J1',31.5,85.8)
p('U1',34.675,67.5,90)
p('D1',31.5,78.6)
p('R1',25.3,81.8,180);p('R2',38,81.8)
p('U2',22.6,78);p('C2',25.2,78,270);p('C3',19.8,78.9,90)
p('SW1',43,83)
p('R3',32.35,71.73,180)
p('R4',24.8,72,180);p('D2',21.5,72)
# Tie A7 to B7 on the MCU side of the row and A6 to B6 under the
# receptacle. Both top-layer traces face a continuous L2 return plane.
t('USB_DM',.18,pad('J1','A7'),(31.75,82.66),(31.53,82.44),(30.75,82.44))
t('USB_DP',.18,pad('J1','A6'),(31.25,84.32),(31.47,84.54),(32.25,84.54))
t('USB_DM',.18,pad('J1','B7'),(30.75,82.44),(30.75,81.9),(31.25,81.4),(31.25,81.10))
t('USB_DP',.18,(32.25,84.54),pad('J1','B6'),(32.25,81.9),(31.75,81.4),(31.75,81.10))
for side,net,cc,r,supply in [(-1,'CC1','A5','R1','A4B9'),(1,'CC2','B5','R2','B4A9')]:
    x=pad('J1',cc)[0]
    rx,ry=pad(r,1)
    t(net,.18,pad('J1',cc),(x,81.92),(x+side*.62,81.3),(rx-side*.50,81.3),(rx,ry))
    x=31.5+side*2.40
    t('VBUS',.25,pad('J1',supply),(x,82.3))
    v('VBUS',x,82.3)
    gv((31.5+side*3.53,82.30),(31.5+side*5.2,85.23),(31.5+side*5.2,86.65))
t('VBUS',.25,(33.9,82.3),(29.1,82.3),(26.1,79.30),(26.1,77.52),back=True)
v('VBUS',26.1,77.52)
t('VBUS',.25,(26.1,77.52),pad('C2',1))
for side,net,pin,esd in [(-1,'USB_DM',2,1),(1,'USB_DP',3,6)]:
    x=31.5+side*.25
    t(net,.235,(x,81.10),(x-side*.05,81.05),(x-side*.05,77.05),(x,77))
    t(net,.20,(x-side*.05,77.65),pad('D1',esd))
    t(net,.27,(x,77),(x,73.4),(x+side*.0675,73.3325),pad('U1',pin))
t('USB_DP',.18,pad('U1',3),(31.8175,71.7075),pad('R3',2))
gv((29.18,78.6),(30.55,76.45),(32.45,76.45),(30.55,73.45),(32.45,73.45))
# Decouple pins 6/7 with a short surface connection and local ground stitches.
p('C4',34.32,72.03)
p('C5',34.5,73.5)
t('+3V3',.30,pad('U1',6),pad('C4',1),pad('C5',1))
t('GND',.30,pad('U1',7),(34.3575,71.19),pad('C4',2))
# Limit harnesses. Wide spacing for a latched three-position plug.
for i in range(8):
    y=6.5+11*i
    p('J'+str(7+i),4.5,y,270)
    p('R'+str(46+i),9.3,y-2.54,180)
    t('VSW'+str(i+1),.24,(4.5,y-2.54),pad('R'+str(46+i),2))
    txt('V',2,y-2.54);txt('G',2,y);txt('S',2,y+2.54);txt('S'+str(i+1),7.62,y)
    x=17.5 if i<4 else 15.2
    b=42.4+i*2.35 if i<4 else 68.65-(i-4)*2.5
    p('R'+str(5+i*2),x,b)
    p('R'+str(6+i*2),x+2.8,b)
    p('C'+str(12+i),x+5.6,b)
for ref,y in [('D3',23.4),('D4',72.5)]:p(ref,10.5,y)
# Entry and relay banks
p('J2',52.30,8.705,270)
p('F1',62.5,10.2,270);p('Q1',53.35,25.15)
p('D8',49.7,25.15,90);p('R54',49.7,21.12,90)
p('D5',61.25,30.4);p('C20',49.25,34.6,180)
p('C60',49.25,44.1,180)
# Both faces share input current through the jack, formed fuse leads and drain.
# Keep +12 V clear of J2's switched return. Tie the pours together near each bend.
for side in ('F.Cu','B.Cu'):
    zone('JACK',[(51.7,9),(57.2,9),(57.2,2),(66.5,2),(66.5,11.7),(63.7,14.5),(51.7,14.5)],side)
    zone('FUSED',[(51.5,14.95),(66.5,14.95),(66.5,19.15),(57.1,19.15),(57.1,25),(55.8,26.25),(52,26.25),(52,24.1),(54.8,24.1),(54.8,20.1),(51.5,20.1)],side)
    t('JACK',2.2,pad('J2',1),(58.8,11.83),(62.5,8.13),pad('F1',1),back=side=='B.Cu')
    t('FUSED',1.8,pad('F1',2),(57.2,16.2),(55.9,17.5),(55.9,24.2),(54.95,25.15),pad('Q1',2),back=side=='B.Cu')
for x in (58.5,60.5):
    for y,net in ((10.2,'JACK'),(13.3,'JACK'),(16.2,'FUSED'),(18.1,'FUSED')):
        v(net,x,y)
# Spread jack return heat into the two inner references near the sleeve.
gv((48,7.5),(50,6.28),(52,7.5),(48,10.25),(50,11.5),(52,10.25),
   (53,3.95),(55,3.95),(56.4,3.95),(56.4,7.1))
# Local Vgs clamp returns to source. The gate resistor limits zener current.
t('GATE',.35,pad('Q1',1),(50.605,22.61),pad('D8',2),pad('R54',1))
t('VIN',.55,pad('D8',1),(50.605,27.69),pad('Q1',3))
zone('VIN',[(52.05,26.62),(55.55,26.62),(57.8,28.87),(58.6,28.87),(58.6,31.85),(55.65,31.85),(55.65,37.9),(51.7,37.9),(51.7,35.75),(49.45,35.75),(49.45,33.45),(52.05,33.45)])
# Parallel the long VIN trunk back to the source lead. No switched copper on the rear.
zone('VIN',[(51.9,26.65),(56.5,26.65),(56.5,46.5),(53.5,49.5),
            (51.8,49.5),(51.8,45.4),
            (49.75,45.4),(49.75,33.48),(51.9,33.48)],'B.Cu')
for row in (29.35,31.4,36.5,42.3,47.5):
    for col in (52.9,54.55):v('VIN',col,row)
t('VIN',1.95,pad('Q1',3),(53.35,29.65),(53.7,30))
t('VIN',1.85,pad('C20',1),(53.7,34.6))
t('VIN',1.85,pad('C60',1),(53.7,44.1))
gv((46.1,41.7),(46.1,44.1))
t('VIN',3.4,(53.7,30),(53.7,54.4),(71.4,54.4))
t('VIN',1.98,(53.7,30),(58.03,30),(58.03,22.15),(59.48,20.7),(71.4,20.7))
t('VIN',1.5,(53.7,37),(21,37))
gv((49.7,19.7),(63.9,32.3),(65.5,30.4),(46.1,32.2),(46.1,34.6))
for i,x in enumerate((22,40)):
    z=str(i+1)
    p('K'+z,x,20,270);p('J'+str(3+i),x+4.25,4.25,180)
    p('D'+str(6+i),x-3.2,31.5,180);p('F'+str(2+i),x+1.85,33.5,90)
    p('Q'+str(2+i),x-6.5,34.8)
    p('R'+str(22+i*2),x-7.65,32.15,90)
    p('R'+str(23+i*2),x-9.15,34.65,90)
    t('OUT'+z,1,(x+6,4.25),(x+6,12.9))
    t('AUX'+z,1,(x,27.1),(x,28.5),pad('F'+str(2+i),2))
    t('VIN',1,pad('F'+str(2+i),1),(x+1.25,37))
    t('VIN',.5,(x+6,25.1),(x+4.7,23.8),(x-.3,23.8),(x-1.9,25.4),(x-1.9,31.1),(x-1.5,31.5))
    t('VIN',.5,(x-1.5,31.5),(x-1.5,37))
    t('COIL'+z,.42,(x-6,25.1),(x-6,30.4),(x-4.9,31.5),(x-4.9,34.3375),(x-5.3625,34.8))
# TPS56837H, RPA0010A rotated to mirror the orientation of TI Fig 7-16.
# 12 V left, SW on top going right, controls at the bottom.
for i,my in enumerate((24,58)):
    mx=72; z=str(i+1); s='SW'+z;axis=('PAN','TILT')[i];rail=axis+'7'
    def loc(x,y):return mx+x,my+y
    def pt(x,y):return at(*loc(x,y))
    def pp(ref,x,y,a=0):p(ref,*loc(x,y),a)
    def path(n,w,*pts,back=False):t(n,w,*[loc(*m) for m in pts],back=back)
    def vz(n,*pts):
        for q in pts:v(n,*loc(*q))
    def fill(n,*pts):zone(n,[loc(*m) for m in pts])
    C=lambda k:'C'+str(21+8*i+k)
    A=lambda k:'C'+str(37+4*i+k)
    R=lambda k:'R'+str(30+8*i+k)
    u='U'+str(3+i);md='R'+str(55+i)
    pp(u,0,0,90);pp('L'+z,11.55,-2.2)
    pp(C(0),-3.05,-1.76,270)
    for j,cn in enumerate([C(1),C(2),A(0),A(1)]):pp(cn,-4.88-j*2.32,-1.14,270)
    pp(C(3),2.74,-1.30,270)
    pp(R(1),.05,2.75);pp(C(7),0,4.38,180);pp(R(0),.05,6.05,180)
    pp(A(3),2.95,2.65,270);pp(md,-2.83,2.66,270)
    for j,cn in enumerate([C(4),C(5),C(6),A(2)]):pp(cn,6.7+j*2.46,5.9,270)
    # Add one pair immediately beside the inductor output. Both returns
    # face outwards with their own paths to the buried ground planes.
    for j,x in enumerate((19.79,22.25)):
        pp('C'+str(45+2*i+j),x,-3.72,90)
        vz('GND',(x,-6.92),(x,-8.02))
        vz(rail,(x,-.48),(x,.68))
    pp('J'+str(i+5),21.5,6.4,270)
    # Input plane, parallel via array, local ceramic loop.
    fill('VIN',(-13.4,-4.95),(.61,-4.95),(.61,-.71),(-3.52,-.71),(-3.52,-1.39),(-13.4,-1.39))
    path('VIN',.40,(-.65,-.95),(-.65,-2.19),(-1.15,-2.69),(-11.9,-2.69))
    path('VIN',.38,(-.65,-.95),(-1.95,-.95),(-1.95,-1.8),(-2.685,-2.535),(-3.05,-2.535))
    # Rear VIN spreaders extend beyond the input bank. Stay clear of
    # F1 on pan and keep the second ground plane intact underneath.
    top = -4.95 if i == 0 else -7.75
    zone('VIN',[loc(*m) for m in [(-13.38,top),(-4.9,top),(-4.9,-8.2),
                     (1.30,-8.2),(1.30,-2.05),(-13.38,-2.05)]],'B.Cu')
    for x in (-12.8,-10.84,-8.30,-5.89,-3.5,-2.25,-1,.10):
        vz('VIN',(x,-4.38))
    vz('VIN',(-1.15,-2.69),(.03,-2.61))
    path('GND',.4,(-.65,.21),(-2.26,.21),(-3.05,-.985))
    vz('GND',(-2.26,.21),(1.18,.28),(-4.69,2.02),(-7.02,2.02),(-9.35,2.02),(-11.68,2.02))
    # Bootstrap and switch node. No layer change in the switching path.
    path(s,.32,(.85,-.37),(2.155,-.37),(2.57,-.525),(3.7,-.525))
    fill(s,(.21,-.54),(1.84,-.54),(2.23,-.93),(3.42,-.93),(3.95,-1.46),(3.95,-4.36),(8.98,-4.36),(8.98,.06),(5.6,.06),(5.13,.53),(1.84,.53),(1.5,-.18),(.21,-.18))
    path('BST'+z,.20,(1.4,-.87),(1.89,-.87),(1.92,-.90),(1.92,-1.70),(2.295,-2.075),(2.74,-2.075))
    # Quiet analog returns meet pin 9 only at pin 3. Keep plane pours outside.
    B.zone('', 'F.Cu',[pt(*q) for q in [(-3.9,.98),(3.92,.98),(3.92,7.62),(-3.9,7.62)]],keepout={'copperpour':'not_allowed'})
    path('GND',.25,(.25,.21),(.25,1.87),(.56,2.18),(.56,2.75))
    path('GND',.20,(.56,2.75),(.56,3.28),(.70,3.42),(2.66,3.42),(2.95,3.13))
    path('GND',.28,(-2.83,3.17),(-2.83,6.35),(-2.1,7.08),(2.2,7.08),(2.95,6.33),(2.95,3.13))
    path('MODE'+z,.18,(-1.4,.93),(-2.24,.93),(-2.83,1.52),(-2.83,2.15))
    path('SS'+z,.18,(1.4,.93),(2.22,.93),(2.95,1.66),(2.95,2.17))
    path('FB'+z,.18,(-.25,1.4),(-.25,1.95),(-.46,2.16),(-.46,2.75),(-.775,3.065),(-.775,4.38),(-.775,5.735),(-.46,6.05))
    path(rail,.20,(.775,4.38),(.775,5.835),(.56,6.05),(1.60,6.05))
    vz(rail,(1.60,6.05),(6.70,2.72))
    path(rail,.22,(1.60,6.05),(3.37,6.05),(6.70,2.72),back=True)
    path('PWR'+z,.18,(.75,1.40),(.75,1.8),(1.57,2.62))
    vz('PWR'+z,(1.57,2.62),(-5,9.0))
    path('PWR'+z,.18,(1.57,2.62),(-4.81,9.0),(-5,9.0),back=True)
    # Output capacitor bank and direct connection from inductor to servo.
    fill(rail,(5.12,2.10),(10.02,2.10),(14.0,-.64),(14,-4.43),(18.65,-4.43),(18.65,-3.23),(23.58,-3.23),(23.58,1.44),(18.65,1.44),(18.65,3.64),(19.11,5.55),(22.44,5.55),(22.44,7.33),(19.33,7.33),(16.29,10.37),(14.36,10.37),(14.36,5.70),(5.12,5.70))
    path(rail,2.35,(16.30,-2.2),(16.3,5.86),(16.84,6.4),(20,6.4))
    path(rail,1.48,(20,6.4),(21.5,6.4))
    path(rail,.45,(6.7,2.72),(6.7,4.31))
    path(rail,.4,(18.9,6.4),(18.9,8.98),(18.28,9.6),(15,9.6))
    for x in (5.2,6.7,9.16,11.62,14.08):
        vz('GND',(x,9.06),(x,10.15))
    # Tie the local rail to the header on both faces. Do not bridge
    # the rear sense trace back to the load or cut either inner plane.
    zone(rail,[loc(*m) for m in [(12.4,-4.3),(18.2,-4.3),(19.4,-3.1),
                (23.58,-3.1),(23.58,1.55),(19.42,1.55),(19.42,5.36),
                (22.55,5.36),(22.55,7.39),(17.65,7.39),(15.2,5.30),
                (12.4,5.30)]],'B.Cu')
    for x in (15.92,17.68):
        vz(rail,(x,.69),(x,2.24),(x,3.8),(x,5.69))
    vz('GND',(19.99,3.86),(23.08,3.86),(21.5,2.28))
    # PWM driver and rail monitor
    p('Q'+str(6+2*i),75,my+16);p('Q'+str(7+2*i),83,my+16)
    for k,x,y,a in [(2,71.15,15,0),(3,71.15,17,0),(4,79.2,14,90),(5,86.8,14,90),(6,86.8,17,90),(7,90,15.5,0)]:
        p(R(k),x,my+y,a)
    p('Q'+str(4+i),63,my+16)
    p('R'+str(26+2*i),59.6,my+15,0);p('R'+str(27+2*i),59.6,my+17,180)
    for a,j in enumerate(('G','+','S')):txt(j,96.15,my+3.86+a*2.54)
p('R21',42.7,70)
# Function-first legend. No assembler needs to read through a fitted component.
def line(x,y,u,v,w=.15,back=False):
    B.line(at(x,y),at(u,v),'B.SilkS' if back else 'F.SilkS',w)
txt('PICKER',37.9,44,size=2.35)
txt('CAMERA   /   E5',38,48.3,size=1.45)
line(27,41,45,41,.3);line(27,51.2,49,51.2,.3)
txt('CH32X035',38,53.75)
txt('USB-C',31,89,back=True)
txt('STATUS',21.5,74.75)
txt('BOOT',43,77.9)
txt('ISP',42.9,87.6)
txt('J1   USB',22.15,86)
for back in (False,True):
    for x,sign in ((22,-1),(41,1)):
        line(x,92.78,x,93.62,.25,back)
        line(x+sign*1.2,93.2,x+sign*3.6,93.2,.18,back)
        for j in (-1,1):
            line(x+sign*1.2,93.2,x+sign*1.9,93.2+j*.36,.18,back)
        txt('CUT',x+sign*5.9,93.1,back=back)
    txt('REMOVE',31.5,93.2,back=back)
txt('3V3',21.2,82.3)
txt('12V DC',72.2,4,size=1.5)
txt('5A MAX',72.2,7)
txt('CENTRE +',72.2,9.7)
txt('F1  7A',68.6,14.1)
txt('Q1',58.35,22.1)
txt('D8',49.55,28.75)
txt('TVS',61.4,33.6)
txt('C20',49.3,39.35);txt('C60',49.3,48.8)
txt('OUT1',20.6,4,90);txt('OUT2',33.1,4,90)
for j,x in enumerate((26.25,44.25)):
    txt('G',x-1.75,8.59);txt('+',x+1.75,8.59)
    txt('K'+str(j+1),x-5.6,8.2)
    txt('G',x-1.75,1.5,back=True);txt('+',x+1.75,1.5,back=True)
    txt('12V  OUT '+str(j+1),x,8.7,back=True)
    txt('0.5A',x,11,back=True)
    txt('F'+str(j+2),x-5.5,37.7)
for i,y in enumerate((24,58)):
    txt(('PAN','TILT')[i],93.45,y+.95,size=1.15)
    txt('7V',93.5,y+11.4)
    txt('U'+str(3+i),72,y-6.6)
    txt('L'+str(i+1),83,y-9.50)
    txt('J'+str(i+5),93.5,y+13.8)
    txt(('PAN','TILT')[i],87.7,y+1.5,back=True)
    for k,label in enumerate(('GND','+7V','PWM')):txt(label,88.5,y+3.86+2.54*k,back=True)
for i in range(8):
    y=6.5+11*i
    txt('S'+str(i+1),8,y,back=True)
    for k,label in enumerate(('V','G','S')):txt(label,2,y-2.54+2.54*k,back=True)
txt('LIMITS',18,54.3)
txt('3V3',17.9,57)
txt('X035',40.7,61.3)
txt('USB ISP',69.8,81.2,size=1.4)
txt('HOLD BOOT',69.8,84.2);txt('PLUG USB',69.8,86.7)
line(60.8,79,60.8,88,.3)
txt('PICKER   /   CAMERA ARM     E5',51,40.8,size=2.35,back=True)
line(24,46.5,78,46.5,.25,True)
for j,lab in enumerate(['S1 - S8     V = 3V3 VIA 220R','G = GND     S = SIGNAL','DRY SWITCH ACROSS G AND S','','PAN / TILT     7V SERVOS','OUT1 / OUT2     12V DC ONLY','0.5A EACH   /   NO MAINS','','CONNECT BEFORE POWER ON','12V   5A   /   CENTRE POSITIVE']):
    if lab:txt(lab,51,50+j*3.2,size=1.28,back=True)
txt('BOOT',43,82,back=True)
txt('github.com/Athanaze/picker',70.8,86.8,back=True)
assert B.fps.keys()==B.nl.comps.keys(),B.nl.comps.keys()-B.fps.keys()
fanouts={}
for r in D.C:
    for pn,n in r['pins'].items():
        got=B.padnet(r['ref'],pn)
        assert got=='/'+n if n!='NC' else got.startswith('unconnected-'),(r,pn,got)
gv((34.3575,68.63),(35.69,72.03),(36.32,73.5),(19.8,77.15),(25.2,79.4),(8.15,23.4),(8.15,72.5))
gv((23.58,46.1),(23.58,48.45),(21.28,67.2))
if '--route' in sys.argv:
    import router
    router.route(B,X,Y,W,H,fanouts)
B.write('cam_io.kicad_pcb',S(':title_block',S(':title','Picker • Camera arm USB controller'),S(':company','Athanaze / picker'),S(':rev','E5'),S(':date','2026-12-14')),aux_origin=(X,Y+BOTTOM))
with open('production/cpl_jlcpcb.csv','w',newline='') as f:
    out=csv.writer(f,lineterminator='\n')
    out.writerow(['Designator','Mid X','Mid Y','Layer','Rotation'])
    for ref,fp in B.fps.items():
        if ref.startswith('H'):continue
        code=B.nl.comps[ref]['fields']['LCSC']
        offset={'C49118551':-90,'C7420376':-90,'C5446':180,'C20526':180,'C771743':180}.get(code,0)
        out.writerow([ref,'%.4fmm'%(fp['x']-X),'%.4fmm'%(BOTTOM+Y-fp['y']),'Top',(fp['rot']+offset)%360])
