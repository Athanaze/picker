"""Produce the 3-file handoff, then re-read the archived copper and reconstruct its connectivity."""
import csv,hashlib,math,os,sys,zipfile,warnings,tempfile,collections
from pathlib import Path
import gerbonara as gn
from gerbonara import graphic_primitives as gp
from shapely.geometry import Polygon,Point,LineString
from shapely.ops import unary_union
from shapely.strtree import STRtree
from sexp import find,findall,load
from pcbkit import rot

prod=Path('production')
board=Path('cam_io.kicad_pcb')
layers=['F_Cu','B_Cu','F_Paste','F_Mask','B_Mask','F_Silkscreen','B_Silkscreen','Edge_Cuts']
files=[prod/'gerbers'/('cam_io-'+l+'.gbr') for l in layers]+[prod/'gerbers'/('cam_io-'+l+'.drl') for l in ['PTH','NPTH']]
fab=prod/'cam_io_A_gerbers.zip'
kit=prod/'cam_io_A_JLCPCB.zip'
csvs=[prod/(p+'_jlcpcb.csv') for p in ('bom','cpl')]

def pack(out,inputs):
    with zipfile.ZipFile(out,'w') as z:
        for f in inputs:
            info=zipfile.ZipInfo(f.name,(2026,12,12,0,0,0))
            info.external_attr=0o644<<16
            z.writestr(info,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
def unpack(path,expected,folder):
    with zipfile.ZipFile(path) as z:
        assert not z.testzip() and z.namelist()==[f.name for f in expected]
        for f in expected:
            data=z.read(f.name)
            if f.exists():assert f.read_bytes()==data,f
            (folder/f.name).write_bytes(data)
def shape(p):
    assert p.polarity_dark
    if isinstance(p,gp.Circle):return Point(p.x,p.y).buffer(p.r,quad_segs=32)
    if isinstance(p,gp.Line):return LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,quad_segs=32)
    if isinstance(p,gp.Rectangle):p=p.to_arc_poly()
    assert isinstance(p,gp.ArcPoly) and not any(p.arc_centers)
    return Polygon(p.outline).buffer(0)
def layer(d,k):
    return gn.GerberFile.open(d/('cam_io-'+k+'.gbr'))
def copper(d,k):
    return unary_union([shape(p) for o in layer(d,k).objects for p in o.to_primitives()])
def drills(d,k):
    # KiCad emits an explicit absolute mode G90 after the Excellon header.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='.*G90 header statement found after end of header.*',category=SyntaxWarning)
        g=gn.ExcellonFile.open(d/('cam_io-'+k+'.drl'))
    return [shape(p) for o in g.objects for p in o.to_primitives(unit=gn.utils.MM)]
def inspect(d):
    b=load(board)
    x0,y0=find(find(b,'setup'),'aux_axis_origin')[1:]
    assert layer(d,'Edge_Cuts').bounding_box()==((-.05,-.05),(98.05,90.05))
    assert all(layer(d,k).objects for k in layers)
    top=copper(d,'F_Cu');bottom=copper(d,'B_Cu')
    mask=copper(d,'F_Mask');rear=copper(d,'B_Mask');paste=copper(d,'F_Paste')
    plated=drills(d,'PTH');bare=drills(d,'NPTH')
    assert len(bare)==9 and len(plated)==len(findall(b,'via'))+49
    assert sum(abs(g.bounds[2]-g.bounds[0]-g.bounds[3]+g.bounds[1])>.01 for g in plated)==7
    assert all(min(top.distance(g),bottom.distance(g))>.199 for g in bare)
    all_holes=unary_union(plated+bare)
    expected=[];ss=[];smt=0
    for fp in findall(b,'footprint'):
        name=find(fp,'property')[2];a=find(fp,'at')
        for p in findall(fp,'pad'):
            o=find(p,'at');dx,dy=rot(o[1],o[2],a[3] if len(a)>3 else 0)
            point=Point(a[1]+dx-x0,y0-a[2]-dy)
            desc=(name,p[1],point)
            if p[2]=='np_thru_hole':
                assert any(h.contains(point) for h in bare),desc
                continue
            assert mask.contains(point),desc
            if p[2]=='thru_hole':
                assert rear.contains(point),desc
                expected.append((point,find(p,'drill')[-2:] if len(find(p,'drill'))==4 else [find(p,'drill')[1]]*2))
            else:
                assert paste.contains(point) and all_holes.distance(point)>.15,desc
                smt+=1
            ss.append((name,p[1],point,find(p,'net')[1],p[2]))
    for v in findall(b,'via'):
        x,y=find(v,'at')[1:]
        expected.append((Point(x-x0,y0-y),[find(v,'drill')[1]]*2))
    idx=STRtree(plated)
    assert len({idx.nearest(p) for p,sz in expected})==len(plated)==len(expected)
    for p,sz in expected:
        g=plated[idx.nearest(p)]
        a,c,e,f=g.bounds
        assert p.distance(g.centroid)<.001 and math.dist(sorted(sz),sorted([e-a,f-c]))<.001,(p,g.bounds,sz)
    # Rebuild the connectivity graph from etched and drilled polygons with plated barrels.
    tc=top.difference(all_holes);bc=bottom.difference(all_holes)
    comps=list(tc.geoms)+list(bc.geoms);n=len(tc.geoms)
    tree=STRtree(comps);parent=list(range(len(comps)))
    def root(i):
        if parent[i]!=i:parent[i]=root(parent[i])
        return parent[i]
    for g in plated:
        touches=list(tree.query(g.buffer(.003),predicate='intersects'))
        assert min(touches)<n<=max(touches),g.bounds
        for i in touches:parent[root(i)]=root(touches[0])
    nets=collections.defaultdict(set);pieces=collections.defaultdict(set)
    for ref,pin,point,net,kind in ss:
        pt=plated[idx.nearest(point)].buffer(.003) if kind=='thru_hole' else point
        hits={root(i) for i in tree.query(pt,predicate='intersects') if i<n}
        assert len(hits)==1,(ref,pin,net,point)
        nets[net].update(hits);pieces[next(iter(hits))].add(net)
    shorts=[sorted(z) for z in pieces.values() if len(z)>1]
    opens=[net for net,ids in nets.items() if len(ids)>1]
    assert not shorts and not opens,(shorts,opens)
    print('Cam IO A  |  Independent artwork audit')
    print('Outer package  3 files    •    Inner fabrication ZIP  8 Gerbers + 2 drill files')
    print('Board  98 x 90 mm   |   datum lower left   |   0.10 mm outline stroke')
    print(f'{len(plated)} plated positions including 7 slots and {len(plated)-49} vias. {len(bare)} non-plated holes.')
    print(f'{smt} SMT pad records on mask and paste including duplicate USB pin names.')
    print(f'{len(ss)} pad records on {len(nets)} nets including no-connects. Zero opens and zero shorts.')
    print('Reconstructed from Gerbonara 1.6.3 copper contours, drilled voids and assumed conductive PTH barrels.')
    print('KiCad pad centres label the resulting islands. This checks plot geometry, not plating or assembly quality.')
    for f in [board,*csvs,fab,kit]:print(hashlib.sha256(f.read_bytes()).hexdigest(),f.name)
if __name__=='__main__':
    if '--verify' not in sys.argv:
        pack(fab,files);pack(kit,[fab,*csvs])
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        unpack(kit,[fab,*csvs],d)
        unpack(d/fab.name,files,d)
        inspect(d)
