"""Camera controller, Rev E3. Sheet coordinates in 100 mil units, local labels per terminal."""
from pathlib import Path
import csv,json,collections
G=2.54
C=[]; WIRES=[]; LABELS=[]; POWER=[]; PWR_FLAGS=[]; FRAMES=[]; TEXTS=[]
mpn=json.loads(Path(__file__).with_name('mpn.json').read_text())
P={49118551:'QSOP-28_WCH_P0.635mm',22464422:'USB_C_HRO_TYPE-C-31-D-06A_Vertical',
   318884:'SW_Push_1P1T_XKB_TS-1187A',5446:'SOT-23-3',20526:'SOT-23-3',7420376:'SOT-23-6',
   2297:'LED_0805_2012Metric',53151897:'JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC',
   5155559:'DC005H',474892:'KF350',49257:'Servo_254',587036:'Molex_22284030',771743:'Relay_G3F_M',48970442:'RYHG_D6.3_P2.5',5359261:'L_FXL1050',
   2564:'TO-220AB_Vertical',178931:'Fuse_PICO_II_P12',135409:'PPTC_A30_110_P5.1',19077567:'SMB',8598:'SOD123',
   22395569:'SOD123_BZT52',12891:'C_1206',22445513:'TI_RPA0010A'}
def part(ref,x,y,sym,code,nets,val=None):
    code=int(code)
    k='C'+str(code)
    fp=P[code] if code in P else sym+('_0603_1608Metric' if code in (14663,19666,28262,25803,25950,22962,1594) else '_0402_1005Metric')
    if type(nets)==str: nets=dict(zip(map(str,range(1,60)),nets.split()))
    assert all(r['ref']!=ref for r in C)
    C.append(dict(ref=ref,at=(x,y,90 if sym in ['R','C'] else 0),sym=sym,fp=fp,lcsc=k,mpn=mpn[k],value=val or mpn[k],pins=nets))
def r(n,x,y,val,a,b='GND'):
    code={'220R':22962,'470R':25117,'1k':11702,'2k2':25879,'4k7':25900,'5k1':25905,'10k':25744,'11k':25950,'100k':25803,'21k3/0.1%':852635,'2k/0.1%':844262,'1k5':25867,'3k3':25890}[val]
    part('R'+str(n),x,y,'R',code,a+' '+b,val)
def c(n,x,y,val,a,b='GND'):
    code={'100n':1525,'10n':15195,'1u':52923,'4u7':19666,'100n/50':14663,'22u/25':12891,'150p':1594}[val]
    part('C'+str(n),x,y,'C',code,a+' '+b,val)
def npn(n,x,y,base,coll,em='GND'):
    part('Q'+str(n),x,y,'NPN',20526,base+' '+em+' '+coll,'MMBT3904')
def frame(t,x,y,x1,y1,subtitle):
    FRAMES.append((t,(x,y,x1,y1)))
    TEXTS.append(((x+1,y+3),subtitle,1.3))
frame('01     USB  /  ROM recovery and control',6,11,110,90,'USB FS   •   VBUS only feeds logic   •   hold BOOT during USB connection for ISP')
part('U1',65,33,'X035',49118551,'NC USB_DM USB_DP NC NC +3V3 GND NC PAN TILT NC NC LIM1 LIM2 LIM3 LIM4 LIM5 LIM6 LIM7 NC LIM8 REL1 REL2 LED NC NC SENSE_N NC')
part('J1',19,28,'USB_C_16P',22464422,
     dict(A1='GND', A4='VBUS', A5='CC1', A6='USB_DP', A7='USB_DM', A8='NC', A9='VBUS', A12='GND',
          B1='GND', B4='VBUS', B5='CC2', B6='USB_DP', B7='USB_DM', B8='NC', B9='VBUS', B12='GND',
          SH='GND'),'USB-C vertical')
part('D1',41,25,'SRV05-4',7420376,'USB_DM GND NC NC +3V3 USB_DP')
r(1,41,36,'5k1','CC1');r(2,41,42,'5k1','CC2')
part('U2',29,53,'XC6206PxxxMR',5446,'GND +3V3 VBUS')
part('SW1',94,22,'SW_Push',318884,'+3V3 BOOT','BOOT')
r(3,94,28,'4k7','BOOT','USB_DP')
r(4,94,52,'1k','LED','AN');part('D2',94,59,'LED',2297,'GND AN','STAT')
c(2,15,53,'1u','VBUS');c(3,44,53,'4u7','+3V3')
for i,v in enumerate(('100n','4u7')):
    c(4+i,16+i%4*19,68+i//4*10,v,'+3V3')
PWR_FLAGS.extend([('VBUS',(88,72)),('GND',(100,72)),('VIN',(89,82))])
TEXTS.extend([((9,61),'C4, C5   VDD   •   PC17 / D+ sampled at startup   •   BOOT for local recovery only',1.35),((9,84),'GPIO pins with no function are left open. Keep ROM serial inputs free of external drive.',1.35)])
frame('02     End switches  /  optional, active low',112,11,212,90,'1   limited 3V3    •    2   ground    •    3   signal    •    close 2 to 3 for passive switches')
for i in range(8):
    y=21+i*8.5
    j=str(i+1);ext='EXT'+j;lim='LIM'+j
    part('J'+str(i+7),122,y,'Stop',49257,'VSW'+j+' GND '+ext,'S'+j)
    r(46+i,202,y,'220R','+3V3','VSW'+j)
    r(5+2*i,133,y,'1k',ext,lim); r(6+2*i,150,y,'10k',lim,'+3V3'); c(12+i,166,y,'100n',lim)
part('D3',183,33,'SRV05-4',7420376,'EXT1 GND EXT2 EXT3 +3V3 EXT4')
part('D4',183,66,'SRV05-4',7420376,'EXT5 GND EXT6 EXT7 +3V3 EXT8')
frame('03     DC power entry  /  common return',214,11,325,49,'Regulated 12 V DC, 5 A max   •   5.5 × 2.1 mm centre positive   •   insert before energising')
part('J2',227,26,'Jack',5155559,'JACK GND GND','DC-005H')
part('F1',248,26,'Fuse',178931,'JACK FUSED','7A fast')
part('Q1',272,26,'PMOS_GDS',2564,'GATE FUSED VIN')
part('D8',284,31,'Zener',22395569,'VIN GATE')
r(54,284,36,'2k2','GATE')
part('D5',304,22,'Diode',19077567,'VIN GND')
part('C60',304,29,'Polar',48970442,'VIN GND','100u/35')
part('C20',304,36,'Polar',48970442,'VIN GND','100u/35')
TEXTS.append(((216,41),'Q1 drain and exposed tab are on FUSED. Keep the tab insulated from the chassis. D5 protects VIN.',1.35))
frame('04     Lighting  /  normally open, powered outputs',214,51,325,123,'12 V DC resistive load up to 0.5 A each   •   shared ground   •   contact feed via resettable fuse')
frame('05     Servo supply monitor',214,125,325,171,'PG pins pull the bases low on a fault. Both rails must be present for SENSE_N to fall.')
r(21,308,145,'10k','SENSE_N','+3V3')
for i,axis in enumerate(('PAN','TILT')):
    j=str(i+1);v=axis+'7'; y=65+32*i;low='COIL'+j;b='RB'+j;p='AUX'+j;out='OUT'+j
    r(22+i*2,226,y,'470R','REL'+j,b);r(23+i*2,226,y+9,'10k',b);npn(2+i,246,y,b,low)
    part('D'+str(6+i),268,y,'Diode',8598,'VIN '+low,'B5819W')
    part('F'+str(2+i),267,y+10,'Fuse',135409,'VIN '+p,'PPTC 1.1A')
    part('K'+j,290,y,'Relay',771743,f'{out} {low} {p} VIN','G3F-12MV3')
    part('J'+str(3+i),314,y,'Terminal',474892,out+' GND','12V '+j)
    y=139+16*i;b='PWR'+j
    r(26+2*i,228,y,'10k',v,b);r(27+2*i,250,y,'2k2',b)
    npn(4+i,276,y,b,'SENSE_N' if i==0 else 'LINK','LINK' if i==0 else 'GND')
    y=92+63*i
    frame('0'+str(6+i)+'     '+axis+'  /  independent 6.99 V converter and buffer',6,y,212,y+61,'TPS56837H    •    0.6 V × (1 + 21.3k / 2k)    •    PG inhibits the rail monitor during startup or faults')
    sw='SW'+j;bt='BST'+j;fb='FB'+j;nb='BASE'+j;inv='INV'+j;sig='SIG'+j;pw='PWM'+j
    q=21+8*i; t=30+8*i
    for a,val in enumerate(['100n/50','22u/25','22u/25']): c(q+a,19,y+12+a*8,val,'VIN')
    part('U'+str(i+3),45,y+19,'Buck',22445513,f'NC {fb} GND PWR{j} SS{j} {sw} {bt} VIN GND MODE{j}')
    c(q+3,68,y+12,'100n/50',bt,sw)
    part('L'+j,90,y+12,'Inductor',5359261,sw+' '+v,'4u7H')
    for a in range(3):c(q+4+a,113,y+12+a*8,'22u/25',v)
    c(q+7,90,y+20,'150p',v,fb); r(t,90,y+28,'21k3/0.1%',v,fb);r(t+1,68,y+28,'2k/0.1%',fb)
    for off,net in enumerate(('VIN','VIN',v)):c(37+i*4+off,136,y+12+8*off,'22u/25',net)
    for off in (0,1):c(45+i*2+off,159+off*24,y+30,'22u/25',v)
    c(40+i*4,159,y+12,'100n','SS'+j)
    r(55+i,159,y+20,'10k','MODE'+j)
    r(t+2,19,y+41,'2k2',axis,nb);r(t+3,19,y+51,'10k',nb);npn(6+2*i,45,y+46,nb,inv)
    r(t+4,68,y+44,'4k7',v,inv);npn(7+2*i,93,y+46,inv,sig)
    r(t+5,115,y+41,'1k5',v,sig);r(t+6,115,y+51,'3k3',sig);r(t+7,138,y+46,'220R',sig,pw)
    part('J'+str(5+i),173,y+46,'Servo',587036,'GND '+v+' '+pw,axis)
    TEXTS.extend([((173,y+12),'Connector order',1.8),((173,y+17),'1    GND',1.4),((173,y+21),'2    +6.99 V',1.4),((173,y+25),'3    PWM',1.4),((152,y+36),'Confirm servo pinout before insertion.',1.3)])
frame('08     Mechanical',214,173,325,201,'Four 3.2 mm mounting holes   •   three 1.152 mm tooling holes   •   no components fitted here')
for i in range(7):
    C.append(dict(ref='H'+str(i+1),at=(222+15*i,189,0),sym='MountingHole',fp='M3' if i<4 else 'ToolingHole_JLC_1.152mm_NPTH',pins={},value='M3' if i<4 else 'Tool',lcsc='',mpn='',bom=False))
TEXTS.append(((7,6),'PICKER      /      CAMERA ARM                                        USB • PWM • 12 V DC                                          01     ELECTRICAL DESIGN',2.3))
# Connect the functional chains explicitly. Labels identify the test nodes.
byref={a['ref']:a for a in C}
def move(ref,x,y,angle=0,flip=False):
    byref[ref].update(at=(x,y,angle),mirror=flip)
def wire(*taps):
    for t in taps:
        if isinstance(t,str):
            ref,num=t.split('.')
            byref[ref].setdefault('wired',set()).add(num)
    WIRES.append(taps)
def label(n,x,y,theta=0):LABELS.append((n,(x,y),theta))
for k in ('D1','D3','D4'):
    byref[k].update(rp=(-17,-16),vp=(-17,-13.6))
byref['U2'].update(rp=(-6,-8),vp=(-8,-5.25))
for k in ('C2','C3'):
    x,y,_=byref[k]['at']
    move(k,x,y+1.5,90)
wire('C2.1',(11,54.5),(11,49),(22,49),(22,53),'U2.3')
label('VBUS',11,49,180)
wire('U2.2',(38,53),(38,54.5),'C3.1')
label('+3V3',38,53)
move('J2',227,26,0,True)
wire('J2.1','F1.1');label('JACK',235,26)
wire('F1.2','Q1.2');label('FUSED',254,26)
wire('Q1.3',(292,25));wire((292,22),(292,36))
label('VIN',285,25)
move('D8',284,31,0,True)
wire('D8.1',(292,31))
wire('Q1.1',(278,27),(278,36),'R54.1')
wire((278,31),'D8.2');label('GATE',278,29)
wire('D5.1',(292,22));wire('C60.1',(292,29));wire('C20.1',(292,36))
for i in range(8):
    y=21+i*8.5; j='J'+str(7+i); m='R'+str(5+2*i); u='R'+str(6+2*i); cap='C'+str(12+i)
    move(j,117,y,0,True);move(cap,150,y+3.5,90);move('R'+str(46+i),168,y,90)
    wire(j+'.3',(127,y+2),(127,y),m+'.1')
    label('EXT'+str(i+1),127,y)
    wire(m+'.2',u+'.1');label('LIM'+str(i+1),138,y)
    wire((142,y),(142,y+3.5),cap+'.1')
for i,axis in enumerate(['PAN','TILT']):
    y=92+63*i;idx=str(i+1)
    cap=lambda j:'C'+str(21+8*i+j)
    res=lambda j:'R'+str(30+8*i+j)
    u='U'+str(3+i);l='L'+idx;v=axis+'7'
    for a in range(3):
        wire(cap(a)+'.1',(12,y+12+a*8));wire(cap(a)+'.2',(26,y+12+a*8))
        wire(cap(a+4)+'.1',(104,y+12+a*8));wire(cap(a+4)+'.2',(121,y+12+a*8))
    for x in [12,26,104,121]:wire((x,y+12),(x,y+28))
    label('GND',26,y+20);label('VIN',12,y+20,180);label('GND',121,y+20)
    move(l,84,y+19)
    wire(u+'.7',(58,y+16),(58,y+12),cap(3)+'.1');label('BST'+idx,59,y+12)
    wire(u+'.6',(59,y+18),(59,y+19),l+'.1');label('SW'+idx,63,y+19)
    wire(cap(3)+'.2',(75,y+12),(75,y+19))
    wire(l+'.2',(104,y+19));label(v,96,y+19)
    move(cap(7),90,y+26,270);move(res(0),90,y+33,270);move(res(1),68,y+33,270)
    wire(u+'.2',(56,y+20),(56,y+26),cap(7)+'.2')
    label('FB'+idx,63,y+26)
    wire((79,y+26),(79,y+33))
    wire(res(1)+'.1',res(0)+'.2')
    wire(cap(7)+'.1',(98,y+26));wire(res(0)+'.1',(98,y+33),(98,y+19))
    q='Q'+str(6+2*i);qq='Q'+str(7+2*i)
    move(res(3),19,y+51,270)
    wire(res(2)+'.2',(33,y+41),(33,y+51),res(3)+'.1')
    wire(q+'.1',(33,y+46));label('BASE'+idx,33,y+46)
    wire(q+'.3',(54,y+45),(54,y+48),(77,y+48),(77,y+44),res(4)+'.2')
    wire(qq+'.1',(77,y+46));label('INV'+idx,77,y+46)
    wire(qq+'.3',(101,y+45),(101,y+46),res(7)+'.1');label('SIG'+idx,110,y+46)
    wire(res(5)+'.2',(123,y+41),(123,y+46))
    wire(res(6)+'.1',(107,y+51),(107,y+46))
    wire(res(7)+'.2',(153,y+46),(153,y+48),'J'+str(5+i)+'.3');label('PWM'+idx,154,y+48)
    y=65+i*32; relay='K'+idx; tr='Q'+str(2+i)
    a='R'+str(22+i*2);b='R'+str(23+i*2)
    move(b,226,y+9,270)
    wire(a+'.2',tr+'.1');wire(b+'.1',(234,y+9),(234,y));label('RB'+idx,232,y)
    wire(relay+'.1',(303,y+1),(303,y-1),'J'+str(3+i)+'.1');label('OUT'+idx,297,y+1)
if __name__=='__main__':
    groups=collections.defaultdict(list)
    for row in C:
        if row['lcsc']: groups[row['lcsc']].append(row)
    with open('production/bom_jlcpcb.csv','w',newline='') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(['Comment','Designator','Footprint','LCSC Part #'])
        for code,rs in groups.items():
            out.writerow([mpn[code],','.join(r['ref'] for r in rs),rs[0]['fp'],code])
    print(len(C)-7,'fitted,',len(groups),'types')
