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
    # Signed XY clearance of the full model envelope to the 98 x 90 mm outline.
    # The closest point can lie on one of the four 2 mm corner radii.
    dx = min(body.XMin-board.XMin, board.XMax-body.XMax)
    dy = min(body.YMin-board.YMin, board.YMax-body.YMax)
    radius = 2.0
    if dx < radius and dy < radius:
        return radius - math.hypot(radius-dx, radius-dy)
    return min(dx,dy)


s = Part.read('production/cam_io.step')
items = s.childShapes()
assert len(items) == 135
board = max(items, key=lambda obj:obj.BoundBox.XLength)
items.remove(board)
assert abs(board.BoundBox.XLength-98) < .001 and abs(board.BoundBox.YLength-90) < .001
parts = placements(items)
print('KiCad STEP • nominal component envelopes. Units mm.')
print('Board',board.BoundBox)
print('Assembly',s.BoundBox)
# JLCPCB Assembly Terms, section 2.3. Only the three edge connectors are
# queued for a factory review of the through-hole placement and panel tooling.
edge_connectors = ('J2','J3','J4')
margins = {ref:edge_margin(item.BoundBox,board.BoundBox) for ref,item in parts.items()}
ordinary = sorted((gap,ref) for ref,gap in margins.items() if ref not in edge_connectors)
print(f'{len(ordinary)} component envelopes checked against 2.50 mm body-to-edge clearance.')
print(f'Minimum clearance {ordinary[0][0]:.3f} mm at {ordinary[0][1]}.')
for ref in edge_connectors:
    gap = margins[ref]
    direction = 'overhang' if gap < 0 else 'inset'
    print(f'{ref} {abs(gap):.3f} mm {direction}. Factory confirmation required for edge placement.')
violations = [(ref,round(gap,4)) for gap,ref in ordinary if gap < 2.50 - 1e-6]
if violations:
    raise ValueError(f'Component envelope below 2.50 mm edge clearance: {violations}')
n = 0
for (ref_a,a),(ref_b,b) in itertools.combinations(parts.items(),2):
    if not a.BoundBox.intersect(b.BoundBox):
        continue
    vol = a.common(b).Volume
    if vol > 1e-5:
        print('Collision',ref_a,ref_b,vol)
        n += 1
print(len(parts),'parts,',n,'pairwise volume intersections above 0.00001 mm³.')
print('Excludes contact with the PCB, tolerances, external plugs, wiring and tool access.')
assert not n
