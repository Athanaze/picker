"""Check STEP fit from nominal component bodies in the exported board assembly."""
import csv
import math
import itertools
import FreeCAD
import Part
from FreeCAD import Vector


def require(p,msg):
    if not p:
        raise ValueError(msg)


with open('fabrication/CPL.csv') as f:
    poses={r['Designator']:(float(r['Mid X'][:-2]),float(r['Mid Y'][:-2])) for r in csv.DictReader(f)}
items=Part.read('ring.step').childShapes()
board=max(items,key=lambda x:x.BoundBox.XLength)
items.remove(board)
require(len(items)==97 and board.isValid(),'Invalid assembly')
parts={}
for obj in items:
    at=obj.Placement.Base
    labels=[ref for ref,p in poses.items() if math.dist((at.x,at.y),p)<.001]
    require(len(labels)==1 and obj.isValid(),'Position or shape')
    parts[labels[0]]=obj
require(parts.keys()==poses.keys(),'STEP contents')
for (a,b),(c,d) in itertools.combinations(parts.items(),2):
    if b.BoundBox.intersect(d.BoundBox):
        require(b.common(d).Volume<1e-6, f'{a} hits {c}')
jack=parts['J1']
require(jack.common(board).Volume<1e-6,'XT60 tail hits board')
section=jack.common(Part.makeBox(20,11,.1,Vector(85,171.5,.7)))
gap=section.distToShape(board)[0]
require(len(section.Solids)==2 and gap>.32,'Revisit drill sizes')
# Compare all parts to the 2.5 mm body clearance on the outside and centre edges.
centre=Part.makeCylinder(75,32,Vector(95,95,-5))
sleeve=Part.makeCylinder(100,32,Vector(95,95,-5)).cut(Part.makeCylinder(95,32,Vector(95,95,-5)))
for region,name in [(centre,'Inner'),(sleeve,'Outer')]:
    gap,code=min((p.distToShape(region)[0],n) for n,p in parts.items())
    print(f'{name} edge nominal component clearance {gap:.3f} mm at {code}.')
    require(gap>2.5,code+' too close to edge')
print('97 nominal component models. Zero volume collisions between components or between XT60 and substrate.')
