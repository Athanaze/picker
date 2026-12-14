#!/usr/bin/env python3
"""Check the optional insulated plate against the Rev E5 PCB in FreeCAD."""
import argparse
import csv
import hashlib
from itertools import combinations
import math
from pathlib import Path
import sys

import FreeCAD
import Part

HERE = Path(__file__).resolve().parent
V = FreeCAD.Vector
# MOUNTS and PADS are local to the plate's lower left. The plate aligns with
# the barrel-jack edge. STEP and CPL use the PCB's lower-left origin.
# All XY coordinates in mm looking through the board from the component side.
# Z=0 at the PCB underside, facing the plate. Rectangles are INSTALLED envelopes.
MOUNTS = [(15,4), (94,4), (15,86), (94,86)]
PADS = {
    "U3 / L1": (65,55,90,75),
    "U4 / L2": (65,21,90,41),
    "F1": (59,77,73,82),  # Between the axial fuse leads, clear of J2.
    "Q1 side": (57,54,63,68),
    "U2": (18,10,28,19),  # Keep the pad on the U2 side of the USB area.
}
GAP = 4.0
THICK = 2.0
BORE = 3.4
SPACER_OD = 6.0
ROUND = 2.0
W, H = 98, 96
PLATE_Y = 4
BOARD_H = H + PLATE_Y


def validate(ok, message):
    if not ok:
        raise ValueError(message)


def clearance(a, b):
    return math.hypot(max(0, a[0]-b[2], b[0]-a[2]), max(0, a[1]-b[3], b[1]-a[3]))


def board_pads(design):
    """Full land rectangles bound the soldered leads more conservatively than drills."""
    sys.path.insert(0, str(design/'scripts'))
    from sexp import load, find, findall
    board = load(design/'cam_io.kicad_pcb')
    validate(find(find(board,'title_block'),'rev')[1]=='E5','Expected the Rev E5 camera PCB')
    ox,oy = find(find(board,'setup'),'aux_axis_origin')[1:]
    lands, mounts = [], []
    for fp in findall(board,'footprint'):
        ref = next(p[2] for p in findall(fp,'property') if p[1]=='Reference')
        loc = find(fp,'at')
        rot = loc[3]%360 if len(loc)>3 else 0
        for pad in findall(fp,'pad'):
            if pad[2] == 'smd':
                validate('F.Cu' in find(pad,'layers'), f'{ref} is on the back')
                continue
            at = find(pad,'at')
            a,b = at[1:3]
            dx,dy = {0:(a,b),90:(b,-a),180:(-a,-b),270:(-b,a)}[rot]
            x,y = loc[1]+dx-ox, oy-loc[2]-dy-PLATE_Y
            if pad[2]=='np_thru_hole' and find(pad,'drill')[1]==3.2:
                mounts.append((x,y))
            w,h = find(pad,'size')[1:]
            angle = at[3] if len(at)>3 else 0
            validate(angle%90==0, 'Recheck pad angle')
            if angle%180:
                w,h = h,w
            lands.append((ref+'.'+pad[1], (x-w/2,y-h/2,x+w/2,y+h/2)))
    validate(sorted(mounts)==sorted(MOUNTS),'PCB mounting holes moved')
    return lands


def models(design):
    assembly = Part.read(str(design/'production/cam_io.step'))
    children = assembly.childShapes()
    board = max(children,key=lambda x:x.BoundBox.XLength)
    children.remove(board)
    b = board.BoundBox
    validate(math.dist([b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax],[0,0,0,W,BOARD_H])<.001,
             'Check STEP output origin or board dimensions')
    with (design/'production/cpl_jlcpcb.csv').open() as f:
        refs = {row['Designator']:(float(row['Mid X'][:-2]),float(row['Mid Y'][:-2]))
                for row in csv.DictReader(f)}
    parts = {}
    for obj in children:
        p = obj.Placement.Base
        match = [r for r,xy in refs.items() if math.dist(xy,(p.x,p.y))<.001]
        validate(len(match)==1 and match[0] not in parts, 'STEP/CPL mismatch')
        parts[match[0]]=obj
    validate(parts.keys()==refs.keys(), 'Missing STEP bodies')
    for names in ('U3 / L1','U4 / L2','F1','U2'):
        x0,y0,x1,y1=PADS[names]
        for name in names.split(' / '):
            box = parts[name].BoundBox
            validate(x0<box.Center.x<x1 and y0<box.Center.y-PLATE_Y<y1,
                     f'{name} moved outside the thermal pad')
    return board,parts


def hardware():
    plate = Part.makeBox(W,H,THICK,V(0,0,-GAP-THICK))
    plate = plate.makeFillet(ROUND,[e for e in plate.Edges if e.BoundBox.ZLength>1])
    pieces = {}
    for i,(x,y) in enumerate(MOUNTS,1):
        bore = Part.makeCylinder(BORE/2,THICK+GAP+2,V(x,y,-GAP-THICK-1))
        plate = plate.cut(bore)
        pieces['Spacer '+str(i)] = Part.makeCylinder(SPACER_OD/2,GAP,V(x,y,-GAP)).cut(bore)
    for name,(x0,y0,x1,y1) in PADS.items():
        pieces[name] = Part.makeBox(x1-x0,y1-y0,GAP,V(x0,y0,-GAP))
    pieces['Plate']=plate
    for obj in pieces.values():
        obj.translate(V(0,PLATE_Y,0))
    return pieces


def usb_access(board, socket, pieces):
    """Screen straight insertion against the plate, gap pads and spacers."""
    j = socket.Placement.Base
    mouth = socket.BoundBox.YMin
    validate(math.dist([j.x,j.y,mouth], [31.5,8.2,3.16])<.001,
             'Recheck J1 position and USB opening')
    axis = j.z + 1.58
    # Bound the plug by a solid prism to include the whole mating travel.
    # The grip reaches the front lip. The shell goes 6.65 mm into J1.
    shell = Part.makeBox(8.25,6.65,2.40,V(j.x-4.125,mouth,axis-1.20))
    grip = Part.makeBox(14,25,9,V(j.x-7,mouth-25,axis-4.5))
    # Check the same cuts as design/scripts/fit.py, including tool travel.
    trim = Part.makeBox(19,3.8,board.BoundBox.ZLength+2,V(22,-1,-1))
    bridge = board.common(trim)
    validate(grip.common(bridge).Volume>1, 'Expected the as-built USB bridge')
    plate = pieces['Plate']
    gap_y = plate.BoundBox.YMin-bridge.BoundBox.YMax
    gap_z = bridge.BoundBox.ZMin-plate.BoundBox.ZMax
    validate(math.dist([gap_y,gap_z],[2.4,GAP])<.001, 'Recheck strip and plate geometry')
    tools = [Part.makeBox(2,3.8,40,V(x-1,-1,-10)) for x in (22,41)]
    tool_gap = min(tool.distToShape(piece)[0] for tool in tools for piece in pieces.values())
    validate(tool_gap>1, 'Cutting tool fouls the plate or its hardware')
    opened = board.cut(trim)
    validate(opened.isValid() and len(opened.Solids)==1, 'Invalid opened PCB')
    log = [f'Intact strip to plate, gap along Y {gap_y:.3f}, gap along Z {gap_z:.3f}.',
           f'Both 2 mm tool paths clear the plate assembly by at least {tool_gap:.3f}.',
           'The strip blocks the USB grip. Cut at X = 22 and 41 before plugging in USB-C.']
    for lab, envelope in [('8.25 × 2.40 × 6.65 plug',shell),('14 × 9 × 25 grip',grip)]:
        gap = envelope.distToShape(opened)[0]
        validate(gap>.05, f'J1 {lab} fouls the trimmed board')
        distance,name = min((envelope.distToShape(obj)[0],name)
                            for name,obj in pieces.items() if name!='Plate')
        plate_gap = envelope.distToShape(plate)[0]
        validate(min(distance,plate_gap)>1, f'J1 {lab} fouls plate or {name}')
        log.append(f'J1 {lab} clears the opened PCB by {gap:.3f}, the plate by '
                   f'{plate_gap:.3f} and the nearest pad or spacer ({name}) by {distance:.3f}.')
    return log


def check(design):
    board,parts = models(design)
    lands = board_pads(design)
    pieces = hardware()
    log = ['Camera controller Rev E5 | Optional insulated plate | Component-side coordinates, mm.',
           'Align plate with the barrel-jack edge. Plate origin (0,4) on the 98 × 100 PCB.',
           'DXF, pad and hole positions use plate origin. STEP uses PCB origin.',
           'Pad C sits between the F1 leads. Pad E sits under U2.',
           f'{len(parts)} STEP components matched to the placement file. Four M3 hole positions verified.',
           'Plate 98 × 96 × 2, R2 corners, Ø3.4 bores. Insulating spacers Ø6 × 4 with Ø3.4 bores.']
    log.extend(usb_access(board,parts['J1'],pieces))
    closest = min((GAP+obj.BoundBox.ZMin,r) for r,obj in parts.items())
    validate(closest[0]>=1.,f'Lead near plate: {closest}')
    log.append(f'Plate clearance to lowest modeled lead {closest[0]:.3f} at {closest[1]}.')
    # Split the solids at Z=0 so that top-side bodies do not constrain pad placement.
    underside = Part.makeBox(W,BOARD_H,10,V(0,0,-10.0001))
    leads = []
    for ref,obj in parts.items():
        if obj.BoundBox.ZMin < -.001:
            for solid in obj.common(underside).Solids:
                b=solid.BoundBox
                leads.append((ref,(b.XMin,b.YMin-PLATE_Y,b.XMax,b.YMax-PLATE_Y)))
    validate(leads,'No protruding STEP leads')
    log.append(f'{len(leads)} below-board solids and {len(lands)} hole/pad boxes screened in XY.')
    for letter,(name,rect) in zip('ABCDE',PADS.items(),strict=True):
        x0,y0,x1,y1 = rect
        validate(0<x0<x1<W and 0<y0<y1<H,f'{name} exceeds the outline')
        gap,ref = min((clearance(rect,bb),r) for r,bb in leads)
        land,tag = min((clearance(rect,bb),r) for r,bb in lands)
        validate(min(gap,land)>=1., f'{name}: check spaces to {ref}, {tag}')
        log.append(f'Pad {letter} ({name}) installed {x1-x0} × {y1-y0} at ({x0},{y0}), '
                   f'nearest lead {ref} {gap:.3f}, nearest land/hole {tag} {land:.3f}.')
    checks=list(combinations(pieces.items(),2))
    for item in pieces.items():
        validate(item[1].isValid(),f'Invalid shape: {item[0]}')
        checks.extend((item,p) for p in [('PCB',board),*parts.items()])
    for (ra,a),(rb,b) in checks:
        if a.BoundBox.intersect(b.BoundBox):
            validate(a.common(b).Volume<1e-5,f'{ra} collides with {rb}')
    area = sum((x1-x0)*(y1-y0) for x0,y0,x1,y1 in PADS.values())
    log += [f'{len(checks)} pair checks. No intersections above 0.00001 mm³.',
            f'Installed pad footprint {area} mm². Each 10 kPa pressure adds {area*.01:.2f} N total.',
            'Nominal dimensions only. Inspect actual leads, solder, insulation, compression, bulge and board deflection.']
    for name in ('cam_io.kicad_pcb','production/cam_io.step','production/cpl_jlcpcb.csv'):
        log.append(hashlib.sha256((design/name).read_bytes()).hexdigest()+'  '+name)
    return pieces,'\n'.join(log)+'\n'


def drawing():
    """2D DXF, model space, millimetres. Cut geometries only."""
    lines=['0','SECTION','2','HEADER','9','$INSUNITS','70','4','0','ENDSEC','0','SECTION','2','ENTITIES']
    def add(kind,*pairs):
        lines.extend(('0',kind,'8','CUT'))
        for code,value in pairs:
            lines.extend((str(code),str(value)))
    r=ROUND
    # Order the cut entities as one continuous counterclockwise perimeter.
    for a,b,c,d,x,y,angle in [
            (r,0,W-r,0,W-r,r,270), (W,r,W,H-r,W-r,H-r,0),
            (W-r,H,r,H,r,H-r,90), (0,H-r,0,r,r,r,180)]:
        add('LINE',(10,a),(20,b),(11,c),(21,d))
        add('ARC',(10,x),(20,y),(40,r),(50,angle),(51,angle+90))
    for x,y in MOUNTS:
        add('CIRCLE',(10,x),(20,y),(40,BORE/2))
    lines.extend(('0','ENDSEC','0','EOF'))
    return '\n'.join(lines)+'\n'


def layout_svg():
    """Dimensions are measured from the lower-left of the plate."""
    ink, teal, slate = '#102e3b', '#006a60', '#486372'
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="1380" height="954" '
             'viewBox="0 0 1380 954" font-family="DejaVu Sans,sans-serif">',
             '<title>Rev E5 camera controller optional plate and insulating pad positions</title>',
             '<desc>Component-side view in millimetres. The USB-C edge is at the bottom. '
             'The board extends 4 mm beyond the lower plate edge. Remove the strip at J1 before use.</desc>',
             '<rect width="1380" height="954" fill="#f7faf9"/>']
    def label(x,y,s,n=18,col=ink,w=400,anc='start'):
        lines.append(f'<text x="{x}" y="{y}" font-size="{n}" font-weight="{w}" '
                     f'text-anchor="{anc}" fill="{col}">{s}</text>')
    def rule(x,y,u,v):
        lines.append(f'<path stroke="#70939b" stroke-width="1.5" d="M{x} {y} L{u} {v}"/>')
    def rect(x,y,a,b,fill,r=0,stroke='none'):
        lines.append(f'<rect x="{x}" y="{y}" width="{a}" height="{b}" rx="{r}" '
                     f'fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>')
    label(54,58,'Rev E5 camera controller  /  Optional plate',34,ink,700)
    label(1326,54,'MECHANICAL ACCESSORY    /    mm',17,teal,700,'end')
    rule(54,85,1326,85)
    def xy(x,y):
        return (88+x*7,834-y*7)
    # Component-side projection after cutting the 19 mm strip. The board
    # edge is 4 mm below the plate edge, except at the J1 access slot.
    lines.append('<path fill="#c1d8cb" stroke="#486372" stroke-width="1.8" '
                 'd="M 88 817 V 848 a 14 14 0 0 0 14 14 H 242 V 850.8 H 236.4 '
                 'a 8.4 8.4 0 0 1 0 -16.8 H 380.6 a 8.4 8.4 0 0 1 0 16.8 '
                 'H 375 V 862 H 760 a 14 14 0 0 0 14 -14 V 817 z"/>')
    lines.append('<circle cx="158" cy="848" r="4.032" fill="#fff" stroke="#486372"/>')
    label(308.5,856,'J1 USB-C',16,teal,700,'middle')
    rect(88,162,W*7,H*7,'#d7e3e7',ROUND*7,ink)
    for x,y in MOUNTS:
        a,b = xy(x,y)
        for d,c in [(SPACER_OD,slate),(BORE,'#fff')]:
            lines.append(f'<circle cx="{a}" cy="{b}" r="{d*3.5}" fill="{c}"/>')
        rule(a-6,b,a+6,b)
        rule(a,b-6,a,b+6)
    for i,(x0,y0,x1,y1) in enumerate(PADS.values()):
        a,b=xy(x0,y1)
        rect(a,b,7*(x1-x0),7*(y1-y0),teal)
        cx,cy=xy((x0+x1)/2,(y0+y1)/2)
        label(cx,cy+7,chr(65+i),20,'#fff',700,'middle')
    rule(88,153,88,118);rule(774,153,774,118);rule(88,132,404,132);rule(458,132,774,132)
    label(431,139,'98',19,ink,700,'middle')
    rule(82,162,42,162);rule(82,834,42,834);rule(56,162,56,476);rule(56,520,56,834)
    label(56,505,'96',19,ink,700,'middle')
    label(88,892,'Plate origin at PCB (0, 4)',18,slate,700)
    label(774,892,'Align the top edge with the J2 edge.',18,slate,400,'end')
    label(88,925,'Component-side view. Measure all positions from the plate’s lower left.',17)
    label(837,148,'Aluminium plate',24,ink,700)
    label(837,186,'2 thick    /    R2 corners    /    4 × Ø3.4 through')
    label(837,219,'Hole centres from plate lower left',18,slate)
    label(837,251,'(15, 4)    (94, 4)    (15, 86)    (94, 86)',18,ink,700)
    rule(837,277,1326,277)
    label(837,321,'Pad positions after installation',24,ink,700)
    for x,t in [(882,'Zone'),(1050,'Lower left'),(1200,'W × H')]:
        label(x,360,t,17,slate,700)
    for i,(name,(x0,y0,x1,y1)) in enumerate(PADS.items()):
        y=404+i*45
        rect(837,y-23,30,30,teal,4)
        label(852,y,chr(65+i),18,'white',700,'middle')
        label(882,y,name,18,ink,700)
        label(1050,y,f'({x0}, {y0})')
        label(1200,y,f'{x1-x0} × {y1-y0}')
    rule(837,618,1326,618)
    label(837,667,'Side view',24,ink,700)
    label(1326,665,'Schematic only',17,slate,400,'end')
    rect(838,705,175,24,'#183e47')
    rect(854,729,30,60,slate)
    rect(941,729,57,60,teal)
    rect(838,789,175,30,'#d7e3e7',0,ink)
    label(1035,724,'PCB underside at Z = 0')
    label(1035,764,'4 mm gap with insulating pads')
    label(1035,812,'Plate from Z = −6 to −4')
    label(837,875,'Insulating spacers    Ø6 × 4    /    Ø3.4 bore',18,ink,700)
    label(837,914,'Use insulating hardware. Check clamping force.',18,slate)
    lines.append('</svg>')
    return '\n'.join(lines)+'\n'


def verify_step(path, pieces):
    reopened=Part.read(str(path))
    solids=list(reopened.Solids)
    validate(len(solids)==len(pieces) and reopened.isValid(),f'Invalid STEP: {path}')
    for expected in pieces:
        rebuilt=min(solids,key=lambda s:(s.BoundBox.Center-expected.BoundBox.Center).Length)
        validate(abs(rebuilt.Volume-expected.Volume)<1e-5 and
                 abs(rebuilt.common(expected).Volume-expected.Volume)<1e-5,
                 f'STEP changed: {path}')
        solids.remove(rebuilt)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--design',type=Path,default=HERE.parent/'rev_e'/'design')
    cli.add_argument('--output',type=Path,default=HERE)
    cli.add_argument('--check',action='store_true')
    opt=cli.parse_args()
    pieces,log = check(opt.design.resolve())
    print(log,end='')
    out=opt.output
    if opt.check:
        validate((out/'plate.dxf').read_text()==drawing(),'Regenerate the cut geometry')
        validate((out/'layout.svg').read_text()==layout_svg(),'Regenerate the pad map')
        verify_step(out/'plate.step',[pieces['Plate']])
        verify_step(out/'spreader.step',list(pieces.values()))
        validate((out/'fit.txt').read_text()==log,'Regenerate the spreader fit report')
        return
    out.mkdir(parents=True,exist_ok=True)
    pieces['Plate'].exportStep(str(out/'plate.step'))
    Part.makeCompound(list(pieces.values())).exportStep(str(out/'spreader.step'))
    verify_step(out/'plate.step',[pieces['Plate']])
    verify_step(out/'spreader.step',list(pieces.values()))
    (out/'plate.dxf').write_text(drawing())
    (out/'layout.svg').write_text(layout_svg())
    (out/'fit.txt').write_text(log)


if __name__=='__main__':
    main()
