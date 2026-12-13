"""Physical design, mm relative to board top left, CCW rotations."""
import csv,math,sys
import design as D
from sexp import S,find,findall
from pcbkit import Board,Netlist
B=Board(Netlist('layout.xml'),'lib/cam_io.pretty','cam_io')
W,H=98,90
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
B.outline_roundrect(X,Y-RIM,X+W,Y+H,2)
for i,(x,y) in enumerate([(15,4),(W-4,4),(15,H-4),(W-4,H-4),(3,3-RIM),(W-3,3-RIM),(10,H-2)]):p('H'+str(i+1),x,y)
for lay in ['F.Cu','B.Cu']:zone('GND',[(0,-RIM),(W,-RIM),(W,H),(0,H)],lay,0)
# Internal ground references. Relief on soldered through-hole leads, solid stitching vias.
for lay in ("In1.Cu","In2.Cu"):
    B.zone('/GND',lay,[at(0,-RIM),at(W,-RIM),at(W,H),at(0,H)],clearance=.245,
           min_thickness=.18,thermal_gap=.24,thermal_bridge=.35)
# HRO TYPE-C-31-D-06A. Positive port-local Y points into the board.
p('J1',31.5,84.4)
p('U1',34.675,67.5,90)
p('D1',31.5,78.6)
p('R1',25.3,81.8,180);p('R2',38,86.4)
p('U2',22.6,78);p('C2',25.2,78,270);p('C3',19.8,78.9,90)
p('SW1',43,83)
p('R3',32.35,71.73,180)
p('R4',24.8,72,180);p('D2',21.5,72)
def port(net,w,*pts,back=False):
    t(net,w,*[(31.5+x,84.4-y) for x,y in pts],back=back)
def pv(net,x,y):
    v(net,31.5+x,84.4-y)
# Tie opposing D+ contacts on top. D- crosses on the back, surrounded by returns.
port('USB_DP',.18,(.25,-.865),(.25,-.25),(-.25,.25),(-.25,1.85),(.25,2.35),(.25,3.30))
port('USB_DM',.18,(-.25,-.865),(-.25,-2.0))
port('USB_DM',.18,(.25,.865),(.25,1.45),(.72,1.92))
for x,y in [(-.25,-2),(.72,1.92),(-.41,2.68)]:pv('USB_DM',x,y)
port('USB_DM',.18,(-.25,-2),(-.25,-1.33),(.72,-.36),(.72,1.92),(-.04,2.68),(-.41,2.68),back=True)
port('USB_DM',.18,(-.41,2.68),(-.25,2.84),(-.25,3.30))
port('CC1',.18,(-.75,.865),(-.75,1.5),(-1,1.75),(-1,2.93),(-1.37,3.30),(-5.01,3.30),(-5.71,2.60))
port('CC2',.18,(.75,-.865),(.75,-2.72),(1.30,-3.27),(4.74,-3.27),(6.01,-2))
for side in (-1,1):
    x=side*1.25
    port('VBUS',.2,(x,.865),(x,.34),(x+side*.34,0),(x,-.34),(x,-.865))
    port('VBUS',.2,(x+side*.34,0),(side*2.02,0))
    pv('VBUS',side*2.02,0)
port('VBUS',.25,(2.02,0),(2.02,-.53),(1.15,-1.4),(1.15,-2.44),(.59,-3),(-1.06,-3),(-1.25,-2.81),(-1.25,-.77),(-2.02,0),(-2.70,0),(-3.16,.46),(-3.16,.8),(-4.98,2.62),(-4.98,3.45),(-5.4,3.87),(-5.4,6.88),back=True)
pv('VBUS',-5.4,6.88)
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
p('J2',52.35,8.68,270)
p('F1',54.7,16.35,270);p('Q1',53.35,25.15)
p('D8',49.7,25.15,90);p('R54',49.7,21.12,90)
p('D5',61.25,30.4);p('C20',49.25,34.6,180)
t('JACK',1.72,pad('J2',1),pad('F1',1))
# Parallel the feed on the back and share current with the plated jack and drain.
for x in (53.22,56.18):
    for y,net in ((13.35,'JACK'),(14.7,'JACK'),(17.96,'FUSED'),(19.10,'FUSED')):
        v(net,x,y)
for side in ('F.Cu','B.Cu'):
    zone('JACK',[(52.1,10.05),(57.2,10.05),(57.2,15.74),(52.1,15.74)],side)
zone('FUSED',[(51.5,16.97),(57.5,16.97),(57.5,26.28),(51.5,26.28)],'B.Cu')
# Fused drain (also exposed tab). Widen around the isolated gate pad.
t('FUSED',1.72,pad('F1',2),(54.7,18.8),(55.75,19.85),(55.75,24.35),(54.95,25.15),pad('Q1',2))
zone('FUSED',[(52.25,16.97),(57.05,16.97),(57.05,18.45),(57.05,19.7),(57.05,24.95),(55.8,26.2),(52.05,26.2),(52.05,24.1),(54.9,24.1),(54.9,20.25),(52.25,20.25)])
# Local Vgs clamp returns to source. The gate resistor limits zener current.
t('GATE',.35,pad('Q1',1),(50.605,22.61),pad('D8',2),pad('R54',1))
t('VIN',.55,pad('D8',1),(50.605,27.69),pad('Q1',3))
zone('VIN',[(52.05,26.62),(55.55,26.62),(57.8,28.87),(58.6,28.87),(58.6,31.85),(55.65,31.85),(55.65,37.9),(51.7,37.9),(51.7,35.75),(49.45,35.75),(49.45,33.45),(52.05,33.45)])
t('VIN',1.95,pad('Q1',3),(53.35,29.65),(53.7,30))
t('VIN',1.85,pad('C20',1),(53.7,34.6))
t('VIN',3.4,(53.7,30),(53.7,54.4),(74,54.4))
t('VIN',3.15,(53.7,30),(60,30),(60,24.7),(64,20.7),(74,20.7))
t('VIN',1.5,(53.7,37),(21,37))
gv((49.7,19.7),(57.6,26.65),(63.9,28.5),(63.9,32.3),(65.5,30.4),(46.1,32.2),(46.1,34.6))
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
# Two replicated power stages, coordinates referred to the TI drawing with SW at left.
for i,my in enumerate((24,58)):
    mx=74; z=str(i+1); s='SW'+z;axis=('PAN','TILT')[i];rail=axis+'6'
    def pt(x,y):return mx-x,my-y
    def pp(ref,x,y,a=0):p(ref,*pt(x,y),180+a)
    def path(n,w,*pts,back=False):t(n,w,*[pt(*m) for m in pts],back=back)
    def vz(n,*pts):
        for q in pts:v(n,*pt(*q))
    def fill(n,*pts):zone(n,[pt(*m) for m in pts])
    C=lambda k:'C'+str(21+8*i+k)
    R=lambda k:'R'+str(30+8*i+k)
    pp('U'+str(3+i),0,0)
    pp(C(0),-4.55,0,90);pp(C(1),-6.35,0,90);pp(C(2),-7.15,6.25,180)
    pp(C(3),.75,-2.6,180);pp('L'+z,-13.50,1.35,180)
    pp(R(1),3.3,.3,90);pp(R(0),4.95,.3,270);pp(C(7),6.6,.3,270)
    for j in range(3):pp(C(4+j),-7.65,-4.3-j*2.5)
    pp('J'+str(i+5),-19.5,-6.4,90)
    fill('VIN',(-7.50,.4),(-4,.4),(-3.65,.75),(-1.03,.75),(-1.03,1.55),(-2,2.55),(1,2.55),(1,4.9),(-4.45,4.9),(-4.45,7.30),(-6.75,7.30),(-6.75,4.9),(-7.5,4.9))
    path('VIN',.5,(-1.35,.95),(-4.55,.95))
    path('VIN',2.75,(0,3.3),(-6.,3.3))
    # Small SW island on rear as in SLVSDG6C fig 7-16, four vias per end.
    path(s,.78,(-1.35,0),(-2.75,0))
    path(s,1.12,(-2.65,-.10),(-2.85,-.10))
    path(s,2.45,(-2.7,0),(-7.90,0),back=True)
    for x in (-2.45,-3.15,-7.57,-8.23):
        vz(s,(x,-.54),(x,.18))
    path(s,1.7,(-8.,-.12),(-8.9,-.12),(-10.30,1.28),(-10.30,1.35))
    path('BST'+z,.52,(1.35,-.95),(1.525,-1.125),(1.525,-2.6))
    path(s,.35,(-.025,-2.6),(-1.12,-2.6));vz(s,(-1.12,-2.6))
    path(s,.38,(-1.12,-2.6),(-2.45,-1.27),(-2.45,.18),back=True)
    path('GND',.3,(-1.35,-.95),(-1.35,-1.48),(-1.92,-2.05),(-1.92,-3.3),(-1.3,-3.92),(2.7,-3.92),(3.3,-3.32),(3.3,-.475))
    # Wider power return, tight stitching, and ground fence beside feedback.
    vz('GND',(-.28,-1.13),(-.25,-.20),(-.26,.69),(-2.74,-2.48),
       (2.48,-1.34),(.60,-3.97),
       (2.7,-3.92),(4.55,-2.05),(6.00,-2.05))
    vz('VIN',(-2.80,1.94),(-3.80,1.94),(-5.42,3.10),(-6.96,3.10))
    zone('VIN',[pt(x,y) for x,y in [(-7.55,1.45),(-2.05,1.45),(-2.05,3.9),(-7.55,3.9)]],'B.Cu')
    # Masked local isolated EN landing. It makes no external connection.
    en=B.padnet('U'+str(3+i),5)
    B.track(en,[at(*pt(1.35,0)),at(*pt(2.425,.06))],.56)
    B.via(en,*at(*pt(2.425,.06)),.6,.3)
    B.zone(en,'B.Cu',[at(*pt(x,y)) for x,y in [(1.70,-.65),(3.50,-.65),(3.50,.65),(1.70,.65)]],
           priority=2,clearance=.17,min_thickness=.17,connect='solid')
    path('FB'+z,.40,(1.35,.95),(1.475,1.075),(6.6,1.075))
    path(rail,.25,(4.95,-.475),(6.6,-.475),(6.6,-10.45),(5.6,-11.45),(-8.6,-11.45),(-9.59,-10.46),(-9.59,-9.3))
    fill(rail,(-10.7,-10.25),(-8.6,-10.25),(-8.6,-3.3),(-10.7,-3.3),(-14.85,-4.8),(-14.85,2.7),(-18.55,2.7),(-18.55,-4.8),(-18.6,-5.8),(-19.7,-5.8),(-19.7,-7),(-18.6,-7),(-17.6,-8),(-12.2,-8))
    path(rail,1.45,(-16.7,1.35),(-16.7,-6.4),(-19.5,-6.4))
    vz('GND',(-3.4,-1.75),(-4.55,-1.95),(-5.22,-2.86),(-7.77,-1.9),(-10.33,5.05),(-10.33,5.96),(-8.75,4.72),(-6.45,-2.86),(-4.65,-4.3),(-4.65,-6.8),(-4.65,-9.3),(-6.45,-10.75))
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
txt('CAMERA   /   D',38,48.3,size=1.45)
line(27,41,49,41,.3);line(27,51.2,49,51.2,.3)
txt('CH32X035',38,53.75)
txt('USB-C',31,89,back=True)
txt('STATUS',21.5,74.75)
txt('BOOT',43,77.9)
txt('ISP',42.9,87.6)
txt('J1   USB',22.15,86)
txt('3V3',21.2,82.3)
txt('12V DC',66.8,4,size=1.5)
txt('5A MAX',66.8,7)
txt('CENTRE +',66.8,9.7)
txt('F1  5A',60.7,16.4)
txt('Q1',58.35,22.1)
txt('D8',49.55,28.75)
txt('TVS',61.4,33.6)
txt('C20',49.3,39.35)
txt('OUT1',20.6,4,90);txt('OUT2',33.1,4,90)
for j,x in enumerate((26.25,44.25)):
    txt('G',x-1.75,8.59);txt('+',x+1.75,8.59)
    txt('K'+str(j+1),x-5.6,8.2)
    txt('G',x-1.75,1.5,back=True);txt('+',x+1.75,1.5,back=True)
    txt('12V  OUT '+str(j+1),x,8.7,back=True)
    txt('0.5A',x,11,back=True)
    txt('F'+str(j+2),x-5.5,37.7)
for i,y in enumerate((24,58)):
    txt(('PAN','TILT')[i],94.20,y+.3,size=1.15)
    txt('6V',93.5,y+11.4)
    txt('U'+str(3+i),74,y-6.5)
    txt('L'+str(i+1),88,y-6.00)
    txt('J'+str(i+5),93.5,y+13.8)
    txt(('PAN','TILT')[i],87.7,y+1.5,back=True)
    for k,label in enumerate(('GND','+6V','PWM')):txt(label,88.5,y+3.86+2.54*k,back=True)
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
txt('PICKER   /   CAMERA ARM     D',51,43,size=2.35,back=True)
line(24,46.5,78,46.5,.25,True)
for j,lab in enumerate(['S1 - S8     V = 3V3 VIA 220R','G = GND     S = SIGNAL','DRY SWITCH ACROSS G AND S','','PAN / TILT     6V SERVOS','OUT1 / OUT2     12V DC ONLY','0.5A EACH   /   NO MAINS','','CONNECT BEFORE POWER ON','12V   5A   /   CENTRE POSITIVE']):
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
B.write('cam_io.kicad_pcb',S(':title_block',S(':title','Picker • Camera arm USB controller'),S(':company','Athanaze / picker'),S(':rev','D'),S(':date','2026-12-13')),aux_origin=(X,Y+H))
with open('production/cpl_jlcpcb.csv','w',newline='') as f:
    out=csv.writer(f,lineterminator='\n')
    out.writerow(['Designator','Mid X','Mid Y','Layer','Rotation'])
    for ref,fp in B.fps.items():
        if ref.startswith('H'):continue
        code=B.nl.comps[ref]['fields']['LCSC']
        offset={'C49118551':-90,'C7420376':-90,'C311983':-90,'C5446':180,'C20526':180}.get(code,0)
        out.writerow([ref,'%.4fmm'%(fp['x']-X),'%.4fmm'%(H+Y-fp['y']),'Top',(fp['rot']+offset)%360])
