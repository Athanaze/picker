"""Camera controller. Sheet coordinates in 100 mil units, local labels per terminal."""
from pathlib import Path
import csv,json,collections
G=2.54
C=[]; WIRES=[]; LABELS=[]; POWER=[]; PWR_FLAGS=[]; FRAMES=[]; TEXTS=[]
mpn=json.loads(Path(__file__).with_name('mpn.json').read_text())
P={80488:'LQFP-48_7x7mm_P0.5mm',2765186:'USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073',
   318884:'SW_Push_1P1T_XKB_TS-1187A',5446:'SOT-23-3',20526:'SOT-23-3',7420376:'SOT-23-6',
   2297:'LED_0805_2012Metric',53151897:'JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC',
   381116:'DC005',474892:'KF350',49257:'Servo_254',93716:'SRD_A',46550402:'Al_63',2983092:'L_0605',
   16072:'SO8',57525:'Fuse_1206',910830:'PPTC_1206',19077567:'SMB',8598:'SOD123',12891:'C_1206',311983:'TPS_DDC'}
def part(ref,x,y,sym,code,nets,val=None):
    code=int(code)
    k='C'+str(code)
    fp=P[code] if code in P else sym+('_0603_1608Metric' if code in (14663,19666,28262,25803,25950,22962) else '_0402_1005Metric')
    if type(nets)==str: nets=dict(zip(map(str,range(1,60)),nets.split()))
    assert all(r['ref']!=ref for r in C)
    C.append(dict(ref=ref,at=(x,y,90 if sym in ['R','C'] else 0),sym=sym,fp=fp,lcsc=k,mpn=mpn[k],value=val or mpn[k],pins=nets))
def r(n,x,y,val,a,b='GND'):
    code={'220R':22962,'470R':25117,'1k':11702,'2k2':25879,'4k7':25900,'5k1':25905,'10k':25744,'11k':25950,'100k':25803}[val]
    part('R'+str(n),x,y,'R',code,a+' '+b,val)
def c(n,x,y,val,a,b='GND'):
    code={'100n':1525,'10n':15195,'1u':52923,'4u7':19666,'100n/50':14663,'22u/25':12891,'68p':28262}[val]
    part('C'+str(n),x,y,'C',code,a+' '+b,val)
def npn(n,x,y,base,coll,em='GND'):
    part('Q'+str(n),x,y,'NPN',20526,base+' '+em+' '+coll,'MMBT3904')
def frame(t,x,y,x1,y1,subtitle):
    FRAMES.append((t,(x,y,x1,y1)))
    TEXTS.append(((x+1,y+3),subtitle,1.3))
frame('01     USB  /  ROM recovery and control',6,11,110,90,'USB FS   •   VBUS only feeds logic   •   BOOT held during RESET selects the factory loader')
part('U1',65,33,'F072',80488,'+3V3 NC NC NC NC NC NRST GND +3V3 LIM1 LIM2 LIM3 LIM4 LIM5 LIM6 PAN TILT REL1 REL2 NC LIM7 LIM8 GND +3V3 LED SENSE_N NC NC NC NC NC USB_DM USB_DP NC GND +3V3 NC NC NC NC NC NC NC BOOT NC NC GND +3V3')
part('J1',19,28,'USB_C_Receptacle_USB2.0_16P',2765186,dict(zip('A1 A4 A5 A6 A7 A8 A9 A12 B1 B4 B5 B6 B7 B8 B9 B12 SH'.split(),'GND VBUS CC1 USB_DP USB_DM NC VBUS GND GND VBUS CC2 USB_DP USB_DM NC VBUS GND GND'.split())),'USB-C')
part('D1',41,25,'SRV05-4',7420376,'USB_DM GND NC NC VBUS USB_DP')
r(1,41,36,'5k1','CC1');r(2,41,42,'5k1','CC2')
part('U2',29,53,'XC6206PxxxMR',5446,'GND +3V3 VBUS')
part('SW1',94,22,'SW_Push',318884,'+3V3 BOOT','BOOT')
part('SW2',94,36,'SW_Push',318884,'GND NRST','RESET')
r(3,94,28,'10k','BOOT');c(1,94,42,'100n','NRST')
r(4,94,52,'1k','LED','AN');part('D2',94,59,'LED',2297,'GND AN','STAT')
c(2,15,53,'1u','VBUS');c(3,44,53,'4u7','+3V3')
for i,v in enumerate(('100n','100n','100n','100n','4u7','4u7','10n','1u')):
    c(4+i,16+i%4*19,68+i//4*10,v,'+3V3')
PWR_FLAGS.extend([('VBUS',(88,72)),('GND',(100,72)),('VIN',(89,82))])
TEXTS.extend([((9,61),'C4–C7   VBAT / VDD24 / VDD48 / VDDIO2     •     C8–C9   bulk     •     C10–C11   VDDA',1.35),((9,84),'GPIO pins with no function are left open. Keep ROM serial inputs free of external drive.',1.35)])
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
part('J2',227,26,'Jack',381116,'JACK GND NC','DC-005')
part('F1',248,26,'Fuse',57525,'JACK FUSED','5A fast')
part('Q1',272,26,'PMOS',16072,'VIN VIN VIN GND FUSED FUSED FUSED FUSED')
part('D5',304,22,'Diode',19077567,'VIN GND')
part('C20',304,34,'Polar',46550402,'VIN GND','100u/25')
TEXTS.append(((216,41),'Q1 drain faces the fuse. The body diode starts conduction. D5 shunts positive transients on VIN.',1.35))
frame('04     Lighting  /  normally open, powered outputs',214,51,325,123,'12 V DC resistive load up to 0.5 A each   •   shared ground   •   contact feed via resettable fuse')
frame('05     Servo supply monitor',214,125,325,171,'Both transistors must conduct to report power. This coarse indicator is not a precision supervisor.')
r(21,308,145,'10k','SENSE_N','+3V3')
for i,axis in enumerate(('PAN','TILT')):
    j=str(i+1);v=axis+'6'; y=65+32*i;low='COIL'+j;b='RB'+j;p='AUX'+j;out='OUT'+j
    r(22+i*2,226,y,'470R','REL'+j,b);r(23+i*2,226,y+9,'10k',b);npn(2+i,246,y,b,low)
    part('D'+str(6+i),268,y,'Diode',8598,'VIN '+low,'B5819W')
    part('F'+str(2+i),267,y+10,'Fuse',910830,'VIN '+p,'PPTC 1A')
    part('K'+j,290,y,'Relay',93716,f'{out} {low} {p} VIN','SRD-12V-A')
    part('J'+str(3+i),314,y,'Terminal',474892,out+' GND','12V '+j)
    y=139+16*i;b='PWR'+j
    r(26+2*i,228,y,'10k',v,b);r(27+2*i,250,y,'2k2',b)
    npn(4+i,276,y,b,'SENSE_N' if i==0 else 'LINK','LINK' if i==0 else 'GND')
    y=92+63*i
    frame('0'+str(6+i)+'     '+axis+'  /  independent 6 V converter and buffer',6,y,212,y+61,'TPS54302   •   EN internally biased   •   0.596 V × (1 + 100k / 11k)   •   signal defaults low without USB')
    sw='SW'+j;bt='BST'+j;fb='FB'+j;nb='BASE'+j;inv='INV'+j;sig='SIG'+j;pw='PWM'+j
    q=21+8*i; t=30+8*i
    for a,val in enumerate(['100n/50','22u/25','22u/25']): c(q+a,19,y+12+a*8,val,'VIN')
    part('U'+str(i+3),45,y+19,'Buck',311983,f'GND {sw} VIN {fb} NC {bt}')
    c(q+3,68,y+12,'100n/50',bt,sw)
    part('L'+j,90,y+12,'Inductor',2983092,sw+' '+v,'10uH')
    for a in range(3):c(q+4+a,113,y+12+a*8,'22u/25',v)
    c(q+7,90,y+20,'68p',v,fb); r(t,90,y+28,'100k',v,fb);r(t+1,68,y+28,'11k',fb)
    r(t+2,19,y+41,'2k2',axis,nb);r(t+3,19,y+51,'10k',nb);npn(6+2*i,45,y+46,nb,inv)
    r(t+4,68,y+44,'4k7',v,inv);npn(7+2*i,93,y+46,inv,sig)
    r(t+5,115,y+41,'1k',v,sig);r(t+6,115,y+51,'4k7',sig);r(t+7,138,y+46,'220R',sig,pw)
    part('J'+str(5+i),173,y+46,'Servo',49257,'GND '+v+' '+pw,axis)
    TEXTS.extend([((136,y+12),'Connector order',1.8),((136,y+17),'1    GND         brown or black',1.4),((136,y+21),'2    +6 V         red',1.4),((136,y+25),'3    PWM        orange, yellow or white',1.4),((136,y+30),'Check pin order on the servo before insertion.',1.3)])
frame('08     Mechanical',214,173,325,201,'Four 3.2 mm mounting holes   •   three 1.152 mm tooling holes   •   no components fitted here')
for i in range(7):
    C.append(dict(ref='H'+str(i+1),at=(222+15*i,189,0),sym='MountingHole',fp='M3' if i<4 else 'ToolingHole_JLC_1.152mm_NPTH',pins={},value='M3' if i<4 else 'Tool',lcsc='',mpn='',bom=False))
TEXTS.append(((7,6),'PICKER      /      CAMERA ARM                                        USB • PWM • 12 V DC                                          01     ELECTRICAL DESIGN',2.3))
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
