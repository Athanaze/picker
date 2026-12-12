"""FreeCAD mechanical screen. Run from design/ with PYTHONPATH=/usr/lib/freecad/lib."""
import FreeCAD, Part, itertools, csv
s=Part.read('production/cam_io.step')
items=s.childShapes()
assert len(items)==133
board=max(items,key=lambda obj:obj.BoundBox.XLength)
items.remove(board)
assert board.BoundBox.XLength>97.99 and board.BoundBox.YLength>89.99
refs=[(r['Designator'],float(r['Mid X'][:-2]),float(r['Mid Y'][:-2])) for r in csv.DictReader(open('production/cpl_jlcpcb.csv'))]
def identify(obj):
    c=obj.BoundBox.Center
    return min(refs,key=lambda p:(p[1]-c.x)**2+(p[2]-c.y)**2)[0]
print('KiCad STEP • nominal component envelopes. Units mm.')
print('Board',board.BoundBox)
print('Assembly',s.BoundBox)
n=0
for a,b in itertools.combinations(items,2):
    if not a.BoundBox.intersect(b.BoundBox):continue
    vol=a.common(b).Volume
    if vol>1e-5:
        print('Collision',identify(a),identify(b),vol);n+=1
print(len(items),'parts,',n,'pairwise volume intersections above 0.00001 mm³.')
print('Excludes contact with the PCB, tolerances, external plugs, wiring and tool access.')
assert not n
