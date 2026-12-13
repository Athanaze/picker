"""Rev C symbols and footprints, adapted from the hand controller and manufacturer drawings."""
from pathlib import Path
import math,sexp,design
from sexp import S,Sym,find,findall
old=Path('../../fsr_usb_stm32g431/hardware/lib')
pretty=Path('lib/cam_io.pretty')
G=2.54
def font(size=1.27):
    return S(":effects", S(":font", S(":size", size, size)))


def sprop(name, val, x, y, hide=False, justify=None):
    p = S(":property", name, val, S(":at", x, y, 0), S(":show_name", ":no"), S(":do_not_autoplace", ":no"))
    if hide:
        p.append(S(":hide", ":yes"))
    eff = font()
    if justify:
        eff.append(S(":justify", Sym(justify)))
    p.append(eff)
    return p


def spin(etype, x, y, ang, name, num, length=2.54):
    return S(":pin", Sym(etype), ":line", S(":at", x, y, ang), S(":length", length),
             S(":name", name, font()), S(":number", num, font()))


# ====================================================================== 1. SYMBOLS
base={s[1]:s for s in findall(sexp.load(next(old.glob('*.kicad_sym'))),'symbol')}
needed={c['sym'] for c in design.C}|{'PWR_FLAG'}
syms=[base[k] for k in sorted(needed & base.keys())]
# Match only the two mechanical patterns this symbol can actually use.
for prop in findall(base['MountingHole'],'property'):
    if prop[1]=='ki_fp_filters':prop[2]='M3 ToolingHole_JLC_1.152mm_NPTH'
def block(name,ref,left,right,w=3,types=None,step=2,pin_length=1):
    items=[]
    h=(max(len(left),len(right))-1)*step/2+1
    for side,pins in enumerate([left,right]):
        for i,(n,s) in enumerate(pins):
            items.append(spin((types or {}).get(n,'passive'), G*(w+pin_length)*(1 if side else -1),
                              G*((len(pins)-1)/2-i)*step,180*side,s,str(n),G*pin_length))
    syms.append(S(":symbol",name,S(":pin_names",S(":offset",0.7)),S(":exclude_from_sim",":no"),S(":in_bom",":yes"),
        S(":on_board",":yes"),S(":in_pos_files",":yes"),S(":duplicate_pin_numbers_are_jumpers",":no"),
        sprop("Reference",ref,0,(h+1.5)*G),sprop("Value",name,0,(h+.65)*G),
        *[sprop(k,'',0,0,hide=True) for k in ('Footprint','Datasheet','Description')],
        S(":symbol",name+"_0_1",S(":rectangle",S(":start",-w*G,h*G),S(":end",w*G,-h*G),
        S(":stroke",S(":width",0.254),S(":type",":default")),S(":fill",S(":type",":background")))),
        S(":symbol",name+"_1_1",*items),S(":embedded_fonts",":no")))
names='VBAT PC13 PC14 PC15 PF0 PF1 NRST VSSA VDDA PA0 PA1 PA2 PA3 PA4 PA5 PA6_TIM3_CH1 PA7_TIM3_CH2 PB0 PB1 PB2 PB10 PB11 VSS VDD PB12 PB13 PB14 PB15 PA8 PA9 PA10 PA11_DM PA12_DP PA13_SWDIO VSS VDDIO2 PA14_SWCLK PA15 PB3 PB4 PB5 PB6 PB7 BOOT0 PB8 PB9 VSS VDD'.split()
pins=list(enumerate(names,1))
block('F072','U',pins[:24],pins[24:][::-1],8,{i:'power_in' if k.startswith('V') else 'input' if i in (7,44) else 'bidirectional' for i,k in pins},1)
block('NPN','Q',[(1,'B')],[(3,'C'),(2,'E')],2)
block('Jack','J',[(1,'TIP')],[(2,'SLEEVE'),(3,'SW')])
block('Buck','U',[(3,'VIN'),(5,'EN'),(1,'GND')],[(6,'BOOT'),(2,'SW'),(4,'FB')],3,{1:'power_in',2:'power_out',3:'power_in',4:'input',5:'input'})
block('PMOS_GDS','Q',[(2,'D/TAB')],[(3,'S'),(1,'G')],3)
block('USB_C_16P','J',
      [('A1','GND'),('A4','VBUS'),('A5','CC1'),('A6','D+'),('A7','D−'),('A8','SBU1'),('A9','VBUS'),('A12','GND'),('SH','SHELL')],
      [('B1','GND'),('B4','VBUS'),('B5','CC2'),('B6','D+'),('B7','D−'),('B8','SBU2'),('B9','VBUS'),('B12','GND')],
      pin_length=2)
block('Zener','D',[(1,'K')],[(2,'A')],1.5)
block('Relay','K',[(4,'COIL+'),(2,'COIL-')],[(3,'COM'),(1,'NO')])
block('Terminal','J',[(1,'+12V'),(2,'GND')],[],2)
block('Servo','J',[(1,'GND'),(2,'+6V'),(3,'PWM')],[],2)
block('Stop','J',[(1,'V'),(2,'G'),(3,'S')],[],1)
for k,ref,l,r in [('Diode','D','K','A'),('Polar','C','+','-'),('Inductor','L','L','L'),('Fuse','F','F','F')]:
    block(k,ref,[(1,l)],[(2,r)],1.5)
sexp.save(S(':kicad_symbol_lib',S(':version',20251024),S(':generator','cam_io'),*syms),'lib/cam_io.kicad_sym')
def save(fp):
    sexp.save(fp,pretty/(fp[1]+'.kicad_mod'))
for f in next(old.glob('*.pretty')).glob('*.kicad_mod'):
    if f.stem not in {c['fp'] for c in design.C}:continue
    fp=sexp.load(f)
    # Omit tiny non-polarized mid-body dashes too close to pad openings.
    if f.stem.startswith(('C_0402','R_0402','C_0603','R_0603')):
        for e in findall(fp,'fp_line'):
            if find(e,'layer')[1]=='F.SilkS':fp.remove(e)
    if f.stem.startswith('LED_0805'):
        for e in findall(fp,'fp_line'):
            if find(e,'layer')[1]!='F.SilkS':continue
            for k in ('start','end'):
                a=find(e,k)
                if a[1]==-1.75:a[1]=-1.88
                a[2]=math.copysign(.98,a[2])
    for m in findall(fp,'model'):
        m[1]=m[1].replace('${KIPRJMOD}/lib','${KIPRJMOD}/../../fsr_usb_stm32g431/hardware/lib')
    save(fp)
    if f.stem=='SOT-23-6':
        fp[1]='TPS_DDC'
        for p in findall(fp,'pad'):
            a=find(p,'at');a[1]=math.copysign(1.35,a[1]);find(p,'size')[1]=1.1
        for e in findall(fp,'fp_line'):
            if find(e,'layer')[1]=='F.CrtYd':
                for k in ['start','end']:
                    a=find(e,k);a[1]=math.copysign(2.15,a[1])
        for e in findall(fp,'fp_rect'):
            if find(e,'layer')[1]=='F.CrtYd':
                find(e,'start')[1]=-2.15;find(e,'end')[1]=2.15
        save(fp)
def line(x,y,u,v,layer='F.SilkS',thick=.15):
    return S(':fp_line',S(':start',x,y),S(':end',u,v),S(':stroke',S(':width',thick),S(':type',':default')),S(':layer',layer))
def new(code,body,lands,marks=()):
    name=design.P[code] if code else 'M3'
    # Mixed USB receptacle has SMT contacts, plated stakes and NPTH locators.
    hole=any(len(p)>5 and p[0]!='' for p in lands)
    fp=S(':footprint',name,S(':version',20260206),S(':generator','cam_io'),S(':layer','F.Cu'))
    for n,val,y,lay in [('Reference','REF**',body[1]-1.5,'F.SilkS'),('Value',name,body[3]+1.5,'F.Fab')]:
        fp.append(S(':property',n,val,S(':at',0,y,0),S(':layer',lay),S(':effects',S(':font',S(':size',1,1),S(':thickness',.15)))))
    if code:fp.append(S(':attr',':through_hole' if hole else ':smd'))
    else:fp.append(S(':attr',':exclude_from_pos_files',':exclude_from_bom'))
    x1,y1,x2,y2=body
    def box(x,y,u,v,lay,t):
        fp.append(S(':fp_rect',S(':start',x,y),S(':end',u,v),S(':stroke',S(':width',t),S(':type',':default')),S(':fill',':no'),S(':layer',lay)))
    if code==48970442:
        for r,lay in ((3.15,'F.Fab'),(3.5,'F.SilkS')):
            fp.append(S(':fp_circle',S(':center',0,0),S(':end',r,0),S(':stroke',S(':width',.15),S(':type',':default')),S(':fill',':no'),S(':layer',lay)))
    elif code:box(*body,'F.Fab',.1)
    for p in lands:
        n,x,y,w,h=p[:5]
        x1=min(x1,x-w/2);x2=max(x2,x+w/2);y1=min(y1,y-h/2);y2=max(y2,y+h/2)
        if len(p)>5:
            dr=S(':drill',p[5]) if len(p)==6 else S(':drill',':oval',*p[5:])
            shape=':oval' if len(p)==7 else ':rect' if n==1 else ':oval' if w!=h else ':circle'
            fp.append(S(':pad',str(n),':thru_hole' if n!='' else ':np_thru_hole',shape,S(':at',x,y),S(':size',w,h),dr,S(':layers','*.Cu','*.Mask')))
        else:
            fp.append(S(':pad',str(n),':smd',':roundrect',S(':at',x,y),S(':size',w,h),S(':layers','F.Cu','F.Paste','F.Mask'),S(':roundrect_rratio',.12)))
    box(x1-.25,y1-.25,x2+.25,y2+.25,'F.CrtYd',.05)
    for m in marks:fp.append(line(*m))
    if code:
        fp.append(S(':model','${KIPRJMOD}/lib/3dmodels/C%d.step'%code,S(':offset',S(':xyz',0,0,0)),S(':scale',S(':xyz',1,1,1)),S(':rotate',S(':xyz',0,0,0))))
    else:
        fp.append(S(':fp_circle',S(':center',0,0),S(':end',3.1,0),S(':stroke',S(':width',.15),S(':type',':default')),S(':fill',':no'),S(':layer','F.SilkS')))
    save(fp)
new(None,(-3,-3,3,3),[('',0,0,3.2,3.2,3.2)])
# JDT A30-110, fig 2. 7.4 x 3.0 mm max. Use C135409 supplier land
# centres and plated drills, with 0.40 mm nominal rings. Leads are flexible.
new(135409,(-3.7,-1.5,3.7,1.5),[(1,-2.55,-.60,2,2,1.2),(2,2.55,.60,2,2,1.2)],
    [(-3.95,-1.55,-3.95,1.55),(3.95,-1.55,3.95,1.55),(-1.1,-1.75,1.1,-1.75),(-1.1,1.75,1.1,1.75)])
new(381116,(-10.6,-6.85,3.4,2.15),[(1,3,-2.35,1.8,4.3,1,3.5),(2,-2.90,-2.35,1.8,4.3,1,3.5),(3,0,2.35,4.3,1.8,3.5,1)],[(-8,-7,3.5,-7),(-8,2.35,-2.6,2.35)])
new(474892,(-3.5,-3.5,3.5,3.4),[(1,-1.75,0,2,2,1),(2,1.75,0,2,2,1)],[(-3.5,-3.45,3.5,-3.45),(-3.5,-3.45,-3.5,2.8),(3.5,-3.45,3.5,2.8)])
new(49257,(-3.81,-1.27,3.81,1.27),[(i+2,i*2.54,0,1.6,1.6,1.1) for i in (-1,0,1)],[(-3.9,-1.35,3.9,-1.35),(-3.9,1.35,3.9,1.35),(-3.9,-1.35,-3.9,1.35)])
new(93716,(-10.5,-7.8,8.8,7.8),[(n,x,y,2.3,2.3,1.5) for n,x,y in [(3,7.1,0),(2,5.1,6),(1,-7.1,-6),(4,5.1,-6)]],[(-10.6,-7.9,8.9,-7.9),(-10.6,7.9,8.9,7.9),(-10.6,-7.9,-10.6,7.9),(8.9,-7.9,8.9,7.9)])
# GCT USB4145 drawing A2 p.2, viewed from the component side.
# Contact centres are (1.82 + 1.15)/2 from the origin. B is A rotated 180°.
usb_row=[('1',-2.75),('4',-1.25),('5',-.75),('6',-.25),('7',.25),('8',.75),('9',1.25),('12',2.75)]
usb_pads=[(row+n,sign*x,-sign*1.485,.30,1.15)
          for row,sign in [('A',1),('B',-1)] for n,x in usb_row]
# Keep the GCT shell lands, lengthen the 1.10 mm plated slots to meet
# JLCPCB's 2:1 rule, and keep paste off the manually soldered stakes.
usb_pads.extend(('SH',x,y,1.60,1.10,1.20,.60) for x in (-4,4) for y in (-1.43,1.43))
# Use a round hole enclosing the right 1.01 x .71 locator slot because
# JLCPCB's minimum non-plated slot width is 1.0 mm.
usb_pads.extend([('',-4,0,.71,.71,.71),('',4,0,1.01,1.01,1.01)])
new(5291559,(-4.47,-1.845,4.47,1.845),usb_pads,
    [(-5.05,-1.9,-5.05,1.9),(5.05,-1.9,5.05,1.9),(-3.05,-2.35,-2.45,-2.35)])
# Infineon IRF4905PbF p.8, pin 1 gate, pin 2 and exposed tab drain, pin 3 source.
new(2564,(-1.85,-5.27,3.2,5.27),[(n,0,(n-2)*2.54,2.5,2,1.3) for n in (1,2,3)],
    [(-1.95,-5.37,3.3,-5.37),(-1.95,5.37,3.3,5.37),(-1.95,-5.37,-1.95,5.37),
     (3.3,-5.37,3.3,5.37),(1.8,-5.37,1.8,5.37),(-1.5,-4.2,-.55,-4.2)])
# Honor RYHG D6.3 ±0.5, 2.5 pitch, leads Ø0.5 or Ø0.6. Mark pin 1 positive.
new(48970442,(-3.4,-3.4,3.4,3.4),[(1,-1.25,0,1.75,1.75,1.1),(2,1.25,0,1.75,1.75,1.1)],
    [(-2.75,-1.4,-1.85,-1.4),(-2.3,-1.78,-2.3,-1.14)])
for code,x,y,p,w,h in [(2983092,3.55,3.3,3.2,3,3.5),(57525,1.65,.85,1.445,1.2,1.73),(19077567,2.3,1.8,2.59,2.05,2.25),(8598,1.4,.85,1.7,1.2,.95),(19077410,1.425,.90,1.635,.91,1.22),(12891,1.6,.85,1.59,1.48,1.73)]:
    marks=[]
    if code in (19077410,19077567,8598):
        edge=-p-w*.5-.3
        marks=[(edge,-y,edge,y),(edge,-y,-x+.25,-y),(edge,y,-x+.25,y)]
    new(code,(-x,-y,x,y),[(1,-p,0,w,h),(2,p,0,w,h)],marks)
