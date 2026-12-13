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
require(len(items)==20 and board.isValid(),'Invalid assembly')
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
# Extrude the four individual profile curves into test surfaces.
origin=-75*math.sin(math.radians(9.24))
def radial(radius,theta):
    a=math.radians(theta)
    return Vector(origin+radius*math.sin(a),origin+radius*math.cos(a),-2)
edges={}
for label,radius in (('Inner',75),('Outer',95)):
    edges[label]=Part.Arc(*[radial(radius,t) for t in (9.24,45,80.76)]).toShape()
for label,t in (('Start',9.24),('End',80.76)):
    edges[label]=Part.makeLine(radial(75,t),radial(95,t))
for name,line in edges.items():
    wall=line.extrude(Vector(0,0,8))
    gap,code=min((p.distToShape(wall)[0],n) for n,p in parts.items())
    print(f'{name} edge nominal component clearance {gap:.3f} mm at {code}.')
    require(gap>2.5,code+' too close to edge')
for ref,obj in parts.items():
    require(obj.BoundBox.ZMin>=board.BoundBox.ZMax-.0001,ref+' penetrates substrate')
    require(abs(obj.BoundBox.ZMin-1.595)<.001,ref+' expected 1.51 mm core plus 0.085 mm KiCad mounting offset')
print('20 components match STEP poses. Zero nominal component or substrate collisions.')
