"""Rev E3 symbols and footprints, adapted from the hand controller and manufacturer drawings."""
from pathlib import Path
import math,sexp,design
from sexp import S,Sym,find,findall
old=Path('../../../fsr_usb_stm32g431/hardware/lib')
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
names='PC19_DCK PC16_UDM PC17_UDP_BOOT PA12_PC14 PA13_PC15 VDD GND PC3_RST PA0_TIM2_CH1 PA1_TIM2_CH2 PA2_TX2 PA3_RX2 PA6 PB0 PA4 PA5 PA7 PB3 PB4 PB1_PB5 PB6 PB7 PB8 PB9 PB10_TX1 PB11_RX1 PB12 PC18_DIO'.split()
pins=list(enumerate(names,1))
block('X035','U',pins[:14],pins[14:][::-1],8,{i:'power_in' if i in (6,7) else 'bidirectional' for i,k in pins},1)
block('NPN','Q',[(1,'B')],[(3,'C'),(2,'E')],2)
block('Jack','J',[(1,'TIP')],[(2,'SLEEVE'),(3,'SW')])
block('Buck','U',[(8,'VIN'),(1,'EN'),(10,'MODE'),(5,'SS'),(3,'AGND'),(9,'PGND')],
      [(7,'BOOT'),(6,'SW'),(2,'FB'),(4,'PG')],5,{8:'power_in',9:'power_in',3:'power_in',2:'input',4:'open_collector',6:'power_out'})
block('PMOS_GDS','Q',[(2,'D/TAB')],[(3,'S'),(1,'G')],3)
block('USB_C_16P','J',
      [('A1','GND'),('A4','VBUS'),('A5','CC1'),('A6','D+'),('A7','D−'),('A8','SBU1'),('A9','VBUS'),('A12','GND'),('SH','SHELL')],
      [('B1','GND'),('B4','VBUS'),('B5','CC2'),('B6','D+'),('B7','D−'),('B8','SBU2'),('B9','VBUS'),('B12','GND')],
      pin_length=2)
block('Zener','D',[(1,'K')],[(2,'A')],1.5)
block('Relay','K',[(4,'COIL+'),(2,'COIL-')],[(3,'COM'),(1,'NO')])
block('Terminal','J',[(1,'+12V'),(2,'GND')],[],2)
block('Servo','J',[(1,'GND'),(2,'+6.99V'),(3,'PWM')],[],2)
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
        m[1]=m[1].replace('${KIPRJMOD}/lib','${KIPRJMOD}/../../../fsr_usb_stm32g431/hardware/lib')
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
            # J1's shell stakes stop inside the board. Limit heat loss to
            # the outer pours and retain the same spokes as the inner planes.
            if code==22464422 and n=='SH':
                fp[-1].extend([S(':zone_connect',1),S(':thermal_gap',.24),S(':thermal_bridge_width',.35)])
        else:
            fp.append(S(':pad',str(n),':smd',':roundrect',S(':at',x,y),S(':size',w,h),S(':layers','F.Cu','F.Paste','F.Mask'),S(':roundrect_rratio',.12)))
    box(x1-.25,y1-.25,x2+.25,y2+.25,'F.CrtYd',.05)
    for m in marks:fp.append(line(*m))
    if code:
        # D8 uses the same SOD-123 envelope and stripe position as the original 12 V zener.
        envelope = 19077410 if code == 22395569 else code
        fp.append(S(':model','${KIPRJMOD}/'+('' if code in (49118551,22464422,22445513,5359261,178931,771743,5155559,587036) else '../../design/')+'lib/3dmodels/C%d.step'%envelope,S(':offset',S(':xyz',0,0,0)),S(':scale',S(':xyz',1,1,1)),S(':rotate',S(':xyz',0,0,0))))
    else:
        fp.append(S(':fp_circle',S(':center',0,0),S(':end',3.1,0),S(':stroke',S(':width',.15),S(':type',':default')),S(':fill',':no'),S(':layer','F.SilkS')))
    if code==22445513:ti_rpa(fp)
    save(fp)
def ti_rpa(fp):
    # TI RPA0010A. Split PGND and SW stencil, VIN comb uses a single pad.
    for land in findall(fp,'pad'):
        n=int(land[1])
        if n in (6,9):
            find(land,'layers').remove('F.Paste')
            x,y=find(land,'at')[1:3]
            w,h=(.25,.75) if n==6 else (.40,.95)
            for sign in (-1,1):
                mid=y+sign*(h+.2)/2
                fp.append(S(':fp_rect',S(':start',x-w/2,mid-h/2),S(':end',x+w/2,mid+h/2),S(':stroke',S(':width',0),S(':type',':default')),S(':fill',':yes'),S(':layer','F.Paste')))
        if n==8:
            land[3]=sexp.Sym('custom')
            land.remove(find(land,'roundrect_rratio'))
            land.append(S(':options',S(':clearance',':outline'),S(':anchor',':rect')))
            land.append(S(':primitives',*[S(':gr_rect',S(':start',.1,y-.125),S(':end',.75,y+.125),S(':width',0),S(':fill',':yes')) for y in (-.1,.4,.9)]))
new(22445513,(-1.5,-1.5,1.5,1.5),[(n,-1.40,(n-2.5)*.50,.60,.25) for n in range(1,5)]+[
    (5,-.93,1.4,.25,.60),(6,.37,.85,.25,1.70),(7,.87,1.4,.25,.60),
    (8,.95,-.65,.40,2.10),(9,-.21,-.65,.40,2.10),(10,-.93,-1.4,.25,.60)],
    [(-1.75,-1.38,-1.50,-1.38)])
new(None,(-3,-3,3,3),[('',0,0,3.2,3.2,3.2)])
# JDT A30-110, fig 2. 7.4 x 3.0 mm max. Use C135409 supplier land
# centres and plated drills, with 0.40 mm nominal rings. Leads are flexible.
new(135409,(-3.7,-1.5,3.7,1.5),[(1,-2.55,-.60,2,2,1.2),(2,2.55,.60,2,2,1.2)],
    [(-3.95,-1.55,-3.95,1.55),(3.95,-1.55,3.95,1.55),(-1.1,-1.75,1.1,-1.75),(-1.1,1.75,1.1,1.75)])
# G-Switch DC-005H-D020. Top-view 5.5 × 2.1 mm mating plug. Pins 2 and 3
# are both marked negative. Pad 2 bore is 0.9 mm from the supplier library
# rather than 0.8 mm on the drawing, with identical centres and larger rings.
new(5155559,(-10.625,-6.90,3.875,2.1),[(1,3.125,-2.4,1.8,4.3,1,3.5),
    (2,-3.125,-2.4,1.7,3.8,.9,3),(3,.175,2.4,3.8,1.6,3,.8)],
    [(-8,-7.05,3.9,-7.05),(-8,2.30,-2.5,2.30)])
# Littelfuse 251 axial. The supplier lands measure 12.00 mm pitch.
new(178931,(-3.56,-1.4,3.56,1.4),[(1,-6,0,2,2,1.2),(2,6,0,2,2,1.2)],
    [(-3.7,-1.55,3.7,-1.55),(-3.7,1.55,3.7,1.55),(-3.7,-1.55,-3.7,1.55),(3.7,-1.55,3.7,1.55)])
new(474892,(-3.5,-3.5,3.5,3.4),[(1,-1.75,0,2,2,1),(2,1.75,0,2,2,1)],[(-3.5,-3.45,3.5,-3.45),(-3.5,-3.45,-3.5,2.8),(3.5,-3.45,3.5,2.8)])
new(49257,(-3.81,-1.27,3.81,1.27),[(i+2,i*2.54,0,1.6,1.6,1.1) for i in (-1,0,1)],[(-3.9,-1.35,3.9,-1.35),(-3.9,1.35,3.9,1.35),(-3.9,-1.35,-3.9,1.35)])
new(587036,(-3.81,-1.27,3.81,1.27),[(i+2,i*2.54,0,1.7,1.7,1.05) for i in (-1,0,1)],[(-3.9,-1.35,3.9,-1.35),(-3.9,1.35,3.9,1.35),(-3.9,-1.35,-3.9,1.35)])
# STEIPU G3F-12MV3. Remap the manufacturer's bottom view to the existing
# NO, coil low, COM and coil high symbol. Supplier CAD is rotated 180°.
new(771743,(-10.5,-7.75,8.7,7.75),[(n,x,y,2.2,2.2,1.4) for n,x,y in [(3,7.1,0),(2,5.1,6),(1,-7.1,-6),(4,5.1,-6)]],[(-10.6,-7.9,8.9,-7.9),(-10.6,7.9,8.9,7.9),(-10.6,-7.9,-10.6,7.9),(8.9,-7.9,8.9,7.9)])
# WCH G8R6 QSOP-28, dimensions per WCH package drawing and C49118551 land pattern.
new(49118551,(-1.95,-4.95,1.95,4.95),
    [(i,-s*2.57,s*(j-7.5)*.635,1.64,.3556) for s in (1,-1)
        for j in range(1,15) for i in [j if s==1 else j+14]],
    [(-3.4,-4.78,-2.5,-4.78),(-1.95,-5.12,1.95,-5.12),(-1.95,5.12,1.95,5.12)])
# HRO TYPE-C-31-D-06A drawing, top view. Nominal 0.95 slot length increased
# to 1.20 to meet the 2:1 rule. Retain 0.25 annular copper on every side.
usb_row=[('1',-2.75),('4',-1.25),('5',-.75),('6',-.25),('7',.25),('8',.75),('9',1.25),('12',2.75)]
usb_pads=[(row+n,sign*x,-sign*.865,.30,.87)
          for row,sign in [('A',1),('B',-1)] for n,x in usb_row]
usb_pads.extend(('SH',x,y,1.70,1.10,1.20,.60) for x in (-2.4,2.4) for y in (-2.15,2.15))
usb_pads.extend(('',x,0,.50,.50,.50) for x in (-3.75,3.75))
new(22464422,(-4.47,-1.80,4.47,1.80),usb_pads,
    [(-4.62,-1.9,-4.62,1.9),(4.62,-1.9,4.62,1.9),(-4.3,-2.35,-3.65,-2.35)])
# Infineon IRF4905PbF p.8, pin 1 gate, pin 2 and exposed tab drain, pin 3 source.
new(2564,(-1.85,-5.27,3.2,5.27),[(n,0,(n-2)*2.54,2.5,2,1.3) for n in (1,2,3)],
    [(-1.95,-5.37,3.3,-5.37),(-1.95,5.37,3.3,5.37),(-1.95,-5.37,-1.95,5.37),
     (3.3,-5.37,3.3,5.37),(1.8,-5.37,1.8,5.37),(-1.5,-4.2,-.55,-4.2)])
# Honor RYHG D6.3 ±0.5, 2.5 pitch, leads Ø0.5 or Ø0.6. Mark pin 1 positive.
new(48970442,(-3.4,-3.4,3.4,3.4),[(1,-1.25,0,1.75,1.75,1.1),(2,1.25,0,1.75,1.75,1.1)],
    [(-2.75,-1.4,-1.85,-1.4),(-2.3,-1.78,-2.3,-1.14)])
for code,x,y,p,w,h in [(5359261,5.75,5,4.75,4.10,4.10),(19077567,2.3,1.8,2.59,2.05,2.25),(8598,1.4,.85,1.7,1.2,.95),(22395569,1.425,.90,1.635,.91,1.22),(12891,1.6,.85,1.59,1.48,1.73)]:
    marks=[]
    if code in (22395569,19077567,8598):
        edge=-p-w*.5-.3
        marks=[(edge,-y,edge,y),(edge,-y,-x+.25,-y),(edge,y,-x+.25,y)]
    new(code,(-x,-y,x,y),[(1,-p,0,w,h),(2,p,0,w,h)],marks)
