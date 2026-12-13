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
# USB. Port coordinates measured inwards from the lower edge. Short front pair.
def usb(x,y):return (x+17,H-y)
for ref,x,y,a in [('J1',14.5,4.55,0),('U1',14.5,22.4,270),('D1',14.5,10.15,0),('R1',8.3,7.2,180),('R2',20.9,3.25,0)]:
    p(ref,*usb(x,y),a)
def u(net,w,*pts):t(net,w,*[usb(*q) for q in pts])
def port(net,w,*pts,back=False):
    t(net,w,*[usb(14.5+x,4.55+y) for x,y in pts],back=back)
def pv(net,x,y):
    v(net,*usb(14.5+x,4.55+y))
# GCT USB4145. Both sides share a top-layer D+ tee. The B7 branch
# crosses it on the rear through two plugged vias between contact rows.
# Keep the longer front escape on D+ to offset the two D- via barrels.
port('USB_DP',.18,(.25,-1.485),(.25,-.21),(-.25,.29),(-.25,1.485))
port('USB_DM',.18,(-.25,-1.485),(-.25,-.85),(-.77,-.33))
port('USB_DM',.18,(.25,1.485),(.25,.77),(.59,.38))
pv('USB_DM',-.77,-.33);pv('USB_DM',.59,.38)
port('USB_DM',.18,(-.77,-.33),(.59,.38),back=True)
port('USB_DM',.18,(.25,1.485),(.25,2.35),(-.25,2.85),(-.25,3.85))
port('USB_DP',.18,(.25,-.21),(1.57,-.21),(2.02,.24),(2.02,2.08),(.25,3.85))
# CC pull-downs leave from the outer ends of the contacts.
port('CC1',.19,(-.75,1.485),(-.75,2.22),(-1.18,2.65),(-5.69,2.65))
port('CC2',.19,(.75,-1.485),(.75,-2.18),(1.07,-2.5),(5.15,-2.5),(5.89,-1.76),(5.89,-1.30))
# Tie all VBUS contacts. The rear feed stays clear of the pair to D1.
port('VBUS',.22,(-1.25,1.485),(-1.25,.87),(-1.65,.47),(-1.65,-.47),(-1.25,-.87),(-1.25,-1.485))
port('VBUS',.22,(1.25,1.485),(1.25,.575),(1.395,.38))
port('VBUS',.22,(1.25,-1.485),(1.25,-.81),(1.36,-.70),(1.92,-.70),(2.2,-.42))
for x,y in [(-1.65,0),(1.395,.38),(2.2,-.42),(-5.4,7.03)]:pv('VBUS',x,y)
port('VBUS',.25,(1.395,.38),(2.2,-.42),(2.2,-.95),(1.65,-1.5),(-1.15,-1.5),(-1.65,-1),(-1.65,0),(-2.0,.35),(-2.,2.68),(-5.4,6.08),(-5.4,7.03),back=True)
for net,x,breakout,esd in [('USB_DP',14.75,16.05,15.6375),('USB_DM',14.25,16.3,13.3625)]:
    u(net,.27,(x,12.05),(x,breakout))
    off=.05 if net=='USB_DM' else -.05
    u(net,.245,(x,8.4),(x+off,8.45),(x+off,11.95),(x,12.0),(x,12.05))
    u(net,.215,(x,breakout),(x+1,breakout+1),(x+1,18.15))
    u(net,.20,(x+off,11.1),(esd,11.1))
gv(usb(12.12,10.15),usb(13.55,12.5),usb(15.45,12.5),usb(13.55,15.4),usb(15.45,15.4))
p('U2',22.6,78);p('C2',25.2,78,270);p('C3',19.8,78.9,90)
t('VBUS',.25,(26.1,78.42),pad('C2',1))
p('SW1',43,83);p('SW2',53,83)
p('R3',38.3,67,180);p('C1',31.7,61.1,90)
p('R4',24.8,72,180);p('D2',21.5,72)
# Decouplers in pad order at VBAT, VDD24, VDD48, VDDIO2, VDDA.
for k,x,y,a in [(4,34.25,61.1,90),(5,24.9,70.35,180),(6,38.15,64.85,0),(7,34.25,74.1,270),(8,38.5,63.2,0),(9,36.05,74.4,270),(10,30.4,61.1,90),(11,30.25,58,270)]:
    p('C'+str(k),x,y,a)
for n,k in [(1,4),(24,5),(48,6),(36,7),(9,10),(7,1)]:
    t('NRST' if n==7 else '+3V3',.24,pad('U1',n),*([(31.25,62.2)] if n==7 else [(30.25,62.25)] if n==9 else []),pad('C'+str(k),1))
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
txt('CAMERA   /   C',38,48.3,size=1.45)
line(27,41,49,41,.3);line(27,51.2,49,51.2,.3)
txt('STM32F072',38,53.75)
txt('USB-C',31,89,back=True)
txt('STATUS',21.5,74.75)
txt('BOOT',43,77.9);txt('RESET',53,77.9)
txt('DFU',42.9,87.6);txt('RST',53,87.6)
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
txt('F072',40.7,61.3)
txt('USB DFU',69.8,81.2,size=1.4)
txt('HOLD BOOT',69.8,84.2);txt('TAP RESET',69.8,86.7)
line(60.8,79,60.8,88,.3)
txt('PICKER   /   CAMERA ARM     C',51,43,size=2.35,back=True)
line(24,46.5,78,46.5,.25,True)
for j,lab in enumerate(['S1 - S8     V = 3V3 VIA 220R','G = GND     S = SIGNAL','DRY SWITCH ACROSS G AND S','','PAN / TILT     6V SERVOS','OUT1 / OUT2     12V DC ONLY','0.5A EACH   /   NO MAINS','','CONNECT BEFORE POWER ON','12V   5A   /   CENTRE POSITIVE']):
    if lab:txt(lab,51,50+j*3.2,size=1.28,back=True)
txt('BOOT',43,82,back=True);txt('RESET',53,82,back=True)
txt('github.com/Athanaze/picker',70.8,86.8,back=True)
assert B.fps.keys()==B.nl.comps.keys(),B.nl.comps.keys()-B.fps.keys()
# Preserve one escape per tight-pitch MCU signal.
fanouts={}
for num in [10,11,12,13,14,15,16,17,18,19,21,22]:
    x,y=pad('U1',num)
    end=(x,61.9) if num<13 else (25.3 if num<20 else 25.9,y)
    t(B.padnet('U1',num)[1:],.17,(x,y),end)
    fanouts[str(num)]=end
for r in D.C:
    for pn,n in r['pins'].items():
        got=B.padnet(r['ref'],pn)
        assert got=='/'+n if n!='NC' else got.startswith('unconnected-'),(r,pn,got)
gv((30.75,64.68),(28.6,69.85),(33.75,70.45),(34.4,65.35),(31.7,59.7),(29.45,60.15),(30.25,56.6),(34.25,59.7),(39.5,64.85),(40.33,63.2),(34.25,75.45),(36.05,76.2),(23.45,70.35),(19.8,77.15),(25.2,79.4),(8.15,23.4),(8.15,72.5))
gv((23.58,46.1),(23.58,48.45),(21.28,67.2))
gv((37.79,67.88))
if '--route' in sys.argv:
    import router
    router.route(B,X,Y,W,H,fanouts)
B.write('cam_io.kicad_pcb',S(':title_block',S(':title','Picker • Camera arm USB controller'),S(':company','Athanaze / picker'),S(':rev','C'),S(':date','2026-12-13')),aux_origin=(X,Y+H))
with open('production/cpl_jlcpcb.csv','w',newline='') as f:
    out=csv.writer(f,lineterminator='\n')
    out.writerow(['Designator','Mid X','Mid Y','Layer','Rotation'])
    for ref,fp in B.fps.items():
        if ref.startswith('H'):continue
        code=B.nl.comps[ref]['fields']['LCSC']
        offset={'C80488':-90,'C7420376':-90,'C311983':-90,'C5446':180,'C20526':180}.get(code,0)
        out.writerow([ref,'%.4fmm'%(fp['x']-X),'%.4fmm'%(H+Y-fp['y']),'Top',(fp['rot']+offset)%360])
