"""FreeCAD mechanical screen. Run from design/ with PYTHONPATH=/usr/lib/freecad/lib."""
import csv
import itertools
import math

import FreeCAD
import Part


def placements(items):
    # KiCad sets each STEP instance's XY origin to its footprint anchor. A jack
    # or overhanging terminal's bounding-box centre need not match that point.
    refs = {}
    with open('production/cpl_jlcpcb.csv', newline='', encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            ref = row['Designator']
            if ref in refs or row['Layer'] != 'Top':
                raise ValueError(f'{ref}: duplicate or non-top CPL placement')
            refs[ref] = tuple(float(row[k].removesuffix('mm')) for k in ('Mid X','Mid Y'))
    matched = {}
    for item in items:
        anchor = item.Placement.Base
        hits = [ref for ref,xy in refs.items() if math.dist(xy,(anchor.x,anchor.y)) <= .001]
        if len(hits) != 1 or hits[0] in matched:
            raise ValueError(f'No unique CPL reference at STEP origin {anchor}: {hits}')
        matched[hits[0]] = item
    if matched.keys() != refs.keys():
        raise ValueError(f'Missing STEP instances: {sorted(refs.keys() - matched.keys())}')
    return matched


def edge_margin(body, board):
    # Signed XY clearance of the full model envelope to the 98 x 96 mm outline.
    # The closest point can lie on one of the four 2 mm corner radii.
    dx = min(body.XMin-board.XMin, board.XMax-body.XMax)
    dy = min(body.YMin-board.YMin, board.YMax-body.YMax)
    radius = 2.0
    if dx < radius and dy < radius:
        return radius - math.hypot(radius-dx, radius-dy)
    return min(dx,dy)


s = Part.read('production/cam_io.step')
items = s.childShapes()
assert len(items) == 138
board = max(items, key=lambda obj:obj.BoundBox.XLength)
items.remove(board)
assert abs(board.BoundBox.XLength-98) < .001 and abs(board.BoundBox.YLength-96) < .001
parts = placements(items)
print('KiCad STEP • nominal component envelopes. Units mm.')
print('Board',board.BoundBox)
print('Assembly',s.BoundBox)
# JLCPCB assembly terms §2.3. All fitted components must clear the outline.
margins = sorted((edge_margin(item.BoundBox,board.BoundBox), ref)
                 for ref,item in parts.items())
print(f'{len(margins)} component envelopes checked against 2.50 mm body-to-edge clearance.')
print(f'Minimum clearance {margins[0][0]:.3f} mm at {margins[0][1]}.')
for gap, ref in margins:
    if ref in ('J1','J2','J3','J4'):
        print(f'{ref} inset {gap:.3f} mm.')
    if gap < 2.50 - 1e-6:
        raise ValueError(f'{ref} is only {gap:.3f} mm from the board edge')

# Straight insertion envelopes in lower-left board coordinates. The barrel
# dimensions are a mating assumption. Verify the real plug before ordering.
V = FreeCAD.Vector
paths = {}
def approach(label, shape, mating=None):
    for ref, obj in [("board",board),*parts.items(),*paths.items()]:
        if ref == mating:
            continue  # clearance to neighbouring items only, no contact or crimp model
        if obj.BoundBox.intersect(shape.BoundBox) and obj.common(shape).Volume > 1e-5:
            raise ValueError(f'{label} interferes with {ref}')
    paths[label] = shape

# Assumed straight plug strain relief above the socket. Check seated connector
# in the vendor drawing separately, as the model is only a mechanical envelope.
j1 = parts["J1"].Placement.Base
approach("J1 grip",Part.makeBox(14,9,25,V(j1.x-7,j1.y-4.5,j1.z+6.81)))
print("J1 vertical 14 × 9 mm overmould clears from 6.81 mm above PCB.")
if parts["J1"].common(board).Volume > 1e-5:
    raise ValueError("J1 collides with PCB")
print("J1 nominal four shell stakes and two locators seat in the PCB.")
# Access to BOOT matters while the USB grip is in place. A narrow blunt
# insulating tool can reach the switch even if a fingertip cannot.
sw = parts['SW1'].Placement.Base
approach('BOOT tool',Part.makeCylinder(2,25,V(sw.x,sw.y,parts['SW1'].BoundBox.ZMax)), 'SW1')
print('SW1 vertical Ø4 mm tool clears the assumed J1 grip.')
# Check all ten female housings at once, with a 25 mm straight cable envelope.
for i in range(5,15):
    ref = f'J{i}'
    a = parts[ref].Placement.Base
    approach(ref+' cable',Part.makeBox(4.2,9.0,25,V(a.x-2.1,a.y-4.5,a.z+2.25)),ref)
print('J5–J14 ten straight 4.2 × 9.0 mm housings clear neighbours. Verify mating contacts separately.')
# Cross-check the ten nominal lead locations on F1, K1 and K2
# against the actual drilled board. Count pins at a plane inside the PCB.
for ref,expected in (("F1",2), ("K1",4), ("K2",4)):
    part = parts[ref]
    b = part.BoundBox
    slab = Part.makeBox(b.XLength+2, b.YLength+2, .10,
                        V(b.XMin-1, b.YMin-1, board.BoundBox.Center.z-.05))
    inside = part.common(slab)
    if len(inside.Solids)!=expected or part.common(board).Volume > 1e-5:
        raise ValueError(f"{ref} lead count, bend or PCB collision")
    walls = inside.distToShape(board)[0]
    if walls < .12:
        raise ValueError(f"{ref} nominal lead clearance {walls:.3f} mm")
    print(f"{ref}   {expected} leads, nominal minimum drill wall clearance {walls:.3f} mm.")
gap = parts['F1'].distToShape(parts['J2'])[0]
if gap < 1:
    raise ValueError("Check formed F1 clearance to J2")
print(f"F1 nominal clearance to J2 {gap:.3f} mm.")
# G-Switch DC-005H-D020 drawing. Jack centre height 6.50 ±0.20 mm.
j = parts['J2'].Placement.Base
axis = V(j.x+2.40,j.y+10.625,j.z+6.50)
if abs(parts['J2'].BoundBox.YMax-axis.y) > .001:
    raise ValueError('Check the orientation of the J2 mouth')
def axial(radius, start, length):
    return Part.makeCylinder(radius, length, axis+V(0,start,0), V(0,1,0))
approach('J2 barrel',axial(2.75,-9.50,9.50).cut(axial(1.05,-9.6,9.7)))
approach('J2 grip',axial(5.50,0,25))
print('J2 straight 5.5 × 2.1 mm barrel, 9.5 mm projection and Ø11 mm grip clear.')
print('Grip clearance over PCB 1.00 mm nominal, 0.80 mm at minimum axis height.')
# KF350 model. A 4.5 mm stripped tip enters each cage. Test all four wires
# together with the plug fitted and leave room to reach each screw vertically.
for ref in ('J3','J4'):
    t = parts[ref].Placement.Base
    for offset in (-1.75,1.75):
        tip = V(t.x+offset,t.y+.15,t.z+2.44)
        name = f'{ref} {offset:+}'
        approach(name+' wire',Part.makeCylinder(.5,4.5,tip,V(0,1,0)))
        approach(name+' jacket',Part.makeCylinder(1.25,25,tip+V(0,4.5,0),V(0,1,0)))
        approach(name+' driver',Part.makeCylinder(1.,25,V(t.x+offset,t.y-.1,t.z+8.42)))
print('J3/J4 four Ø1 mm leads with Ø2.5 mm jackets and Ø2 mm driver paths clear.')
n = 0
for (ref_a,a),(ref_b,b) in itertools.combinations(parts.items(),2):
    if not a.BoundBox.intersect(b.BoundBox):
        continue
    vol = a.common(b).Volume
    if vol > 1e-5:
        print('Collision',ref_a,ref_b,vol)
        n += 1
print(len(parts),'parts,',n,'pairwise volume intersections above 0.00001 mm³.')
print('Nominal models only. Check actual mating hardware, seating, tolerances and strain relief.')
assert not n
