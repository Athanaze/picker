"""Produce the 3-file handoff, then re-read the archived copper and reconstruct its connectivity."""
import csv,hashlib,math,os,sys,zipfile,warnings,tempfile,collections
from dataclasses import replace
from pathlib import Path
import gerbonara as gn
from gerbonara import graphic_objects as go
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
fab=prod/'cam_io_B_gerbers.zip'
kit=prod/'cam_io_B_JLCPCB.zip'
csvs=[prod/(p+'_jlcpcb.csv') for p in ('bom','cpl')]

def pack(out,inputs):
    with zipfile.ZipFile(out,'w') as z:
        for f in inputs:
            info=zipfile.ZipInfo(f.name,(2026,12,13,0,0,0))
            info.external_attr=0o644<<16
            z.writestr(info,f.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
def unpack(path,expected,folder):
    with zipfile.ZipFile(path) as z:
        assert not z.testzip() and z.namelist()==[f.name for f in expected]
        for f in expected:
            data=z.read(f.name)
            if f.exists():assert f.read_bytes()==data,f
            (folder/f.name).write_bytes(data)
def shape(p,quad_segs=32):
    assert p.polarity_dark
    if isinstance(p,gp.Circle):return Point(p.x,p.y).buffer(p.r,quad_segs=quad_segs)
    if isinstance(p,gp.Line):return LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,quad_segs=quad_segs)
    if isinstance(p,gp.Rectangle):p=p.to_arc_poly()
    assert isinstance(p,gp.ArcPoly) and not any(p.arc_centers)
    return Polygon(p.outline).buffer(0)
def layer(d,k):
    return gn.GerberFile.open(d/('cam_io-'+k+'.gbr'))
def copper(d,k):
    return unary_union([shape(p) for o in layer(d,k).objects for p in o.to_primitives()])

def silk_audit(d,side):
    """Check JLCPCB legend rules on plotted ink, including text, arcs and filled marks."""
    limit = .150  # mm, both line width and distance to the edge of a mask opening
    silk = layer(d,side+'_Silkscreen').objects
    mask = layer(d,side+'_Mask').objects
    assert silk and mask and all(o.unit == gn.utils.MM for o in (*silk,*mask))
    # KiCad subtracts exactly the mask flashes from the legend. A clipped stroke
    # would leave zero clearance. Measure the original stroke and flag it too.
    clear = [replace(o,polarity_dark=True) for o in silk if not o.polarity_dark]
    if clear and clear != mask:
        raise ValueError(f'{side}: unexpected negative legend geometry, review plot polarity')
    openings = [unary_union([shape(p,128) for p in o.to_primitives()]) for o in mask]
    tree = STRtree(openings)
    issues = []
    min_width = min_gap = math.inf
    for o in silk:
        if not o.polarity_dark:
            continue
        if isinstance(o,(go.Line,go.Arc)):
            # KiCad stroke fonts plot as lines. Measure from the path, then
            # deduct the aperture radius for round-ended strokes and curves.
            if not hasattr(o.aperture,'diameter'):
                raise ValueError(f'{side}: unsupported legend stroke aperture {o.aperture}')
            width = o.aperture.diameter
            min_width = min(min_width,width)
            if width < limit-1e-9:
                issues.append(f'{width:.4f} mm stroke at ({o.x1:.3f}, {o.y1:.3f})')
            segments = o.approximate(max_error=.00003) if isinstance(o,go.Arc) else [o]
            path = LineString([(o.x1,o.y1),*((s.x2,s.y2) for s in segments)])
            radius = width/2
        elif isinstance(o,(go.Region,go.Flash)):
            # Filled pin-one triangles taper to a point. Require space for a
            # printable dot inside the mark and test its entire outline.
            path = unary_union([shape(p,128) for p in o.to_primitives()])
            if path.buffer(-limit/2+.0001).is_empty:
                issues.append(f'undersized filled mark at {path.bounds}')
            radius = 0
        else:
            raise ValueError(f'{side}: unsupported legend object {type(o).__name__}')
        opening = openings[tree.nearest(path)]
        gap = path.distance(opening) - radius
        min_gap = min(min_gap,gap)
        if gap < limit-.0001:  # 0.1 µm allowance for arc and round-pad tessellation
            pt = opening.centroid
            issues.append(f'{max(gap,0):.4f} mm gap near opening ({pt.x:.3f}, {pt.y:.3f})')
    if issues:
        raise ValueError(f'{side} legend: {len(issues)} violations of 0.150 mm rule. '
                         + ' | '.join(dict.fromkeys(issues))[:1200])
    assert math.isfinite(min_width) and math.isfinite(min_gap)
    return f'{side} legend minimum stroke {min_width:.3f} mm, minimum mask clearance {min_gap:.3f} mm.'

def drills(d,k):
    # KiCad emits an explicit absolute mode G90 after the Excellon header.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='.*G90 header statement found after end of header.*',category=SyntaxWarning)
        g=gn.ExcellonFile.open(d/('cam_io-'+k+'.drl'))
    return [shape(p) for o in g.objects for p in o.to_primitives(unit=gn.utils.MM)]
def usb_artwork(d, pads, islands, paste, plated, bare):
    """Probe finished Gerber islands at the GCT A2 drawing's contact centres.

    Take the part and position from the packaged CSVs. Check dimensional
    tolerances against the exported artwork, independent of the KiCad pad names.
    """
    with (d/csvs[0].name).open() as f:
        parts = {ref: row['LCSC Part #'] for row in csv.DictReader(f)
                 for ref in row['Designator'].split(',')}
    assert parts['J1']=='C5291559' and parts['R1']==parts['R2']=='C25905'
    assert parts['U1']=='C80488' and parts['R3']=='C25744'
    with (d/csvs[1].name).open() as f:
        j1 = next(row for row in csv.DictReader(f) if row['Designator']=='J1')
    assert j1['Layer']=='Top' and float(j1['Rotation'])%360==0
    x,y=(float(j1[k].removesuffix('mm')) for k in ('Mid X','Mid Y'))
    def probe(polys, pt):
        hits = [p for p in polys if p.contains(pt)]
        assert len(hits)==1,(pt,len(hits))
        return hits[0]
    def dimension(poly, pt, width, height):
        x0,y0,x1,y1=poly.bounds
        assert math.dist((pt.x,pt.y),poly.centroid.coords[0])<.002,(pt,poly.bounds)
        assert math.dist((x1-x0,y1-y0),(width,height))<.002,(pt,poly.bounds)
    # Pins listed as viewed from the mating face with A1 at upper left.
    pattern = [(1,-2.75),(4,-1.25),(5,-.75),(6,-.25),
               (7,.25),(8,.75),(9,1.25),(12,2.75)]
    endpoints = {1:'U1.8',4:'U2.3',6:'U1.33',7:'U1.32',9:'U2.3',12:'U1.8'}
    for row,sign,cc in [('A',1,'R1.1'),('B',-1,'R2.1')]:
        for num,dx in pattern:
            pt=Point(x+sign*dx,y+sign*1.485)
            dimension(probe(paste.geoms,pt),pt,.30,1.15)
            actual=probe(islands,pt)
            assert actual.contains(pads[f'J1.{row}{num}'])
            target=cc if num==5 else endpoints.get(num)
            if target:
                assert actual.contains(pads[target]),(pt,target)
            else:
                assert num==8 and sum(actual.contains(p) for p in pads.values())==1
    for a,b in [('R1.2','U1.8'),('R2.2','U1.8'),('D1.1','U1.32'),('D1.6','U1.33'),
                ('U2.2','U1.36'),('R3.1','U1.44'),('R3.2','U1.8'),
                ('SW1.1','U2.2'),('SW1.2','U1.44'),('SW2.1','U1.8'),('SW2.2','U1.7')]:
        assert probe(islands,pads[a]).contains(pads[b]),(a,b)
    for side,hole in [(-1,.71),(1,1.01)]:
        center=Point(x+side*4,y)
        dimension(probe(bare,center),center,hole,hole)
        for end in [-1,1]:
            stake=Point(center.x,y+end*1.43)
            dimension(probe(plated,stake),stake,1.2,.6)
            assert not paste.intersects(stake.buffer(.65))

def inspect(d):
    b=load(board)
    x0,y0=find(find(b,'setup'),'aux_axis_origin')[1:]
    assert layer(d,'Edge_Cuts').bounding_box()==((-.05,-.05),(98.05,90.05))
    assert all(layer(d,k).objects for k in layers)
    legends = [silk_audit(d,side) for side in ('F','B')]
    top=copper(d,'F_Cu');bottom=copper(d,'B_Cu')
    mask=copper(d,'F_Mask');rear=copper(d,'B_Mask');paste=copper(d,'F_Paste')
    plated=drills(d,'PTH');bare=drills(d,'NPTH')
    assert len(bare)==9 and len(plated)==len(findall(b,'via'))+54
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
                assert rear.contains(point) and not paste.contains(point),desc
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
    contacts={}
    for ref,pin,point,net,kind in ss:
        pt=plated[idx.nearest(point)].buffer(.003) if kind=='thru_hole' else point
        hits={root(i) for i in tree.query(pt,predicate='intersects') if i<n}
        assert len(hits)==1,(ref,pin,net,point)
        # Record nominal pin centres for a second, physical contact check.
        contacts[ref+'.'+pin]=point
        nets[net].update(hits);pieces[next(iter(hits))].add(net)
    shorts=[sorted(z) for z in pieces.values() if len(z)>1]
    opens=[net for net,ids in nets.items() if len(ids)>1]
    assert not shorts and not opens,(shorts,opens)
    joined=collections.defaultdict(list)
    for i in range(n):
        joined[root(i)].append(comps[i])
    for hole in plated:
        hit=next(i for i in tree.query(hole.buffer(.003),predicate='intersects') if i<n)
        joined[root(hit)].append(hole)
    usb_artwork(d,contacts,[unary_union(g) for g in joined.values()],paste,plated,bare)
    print('Cam IO B  |  Independent artwork audit')
    print('Outer package  3 files    •    Inner fabrication ZIP  8 Gerbers + 2 drill files')
    print('Board  98 x 90 mm   |   datum lower left   |   0.10 mm outline stroke')
    print(f'{len(plated)} plated positions including 7 slots and {len(plated)-54} vias. {len(bare)} non-plated holes.')
    print(f'{smt} SMT pad records on mask and paste.')
    for result in legends: print(result)
    print(f'{len(ss)} pad records on {len(nets)} nets including no-connects. Zero opens and zero shorts.')
    print('GCT USB4145 • 16 paste lands, 4 stake slots without paste and 2 locators match. Both plug orientations checked.')
    print('D+ → PA12, D− → PA11, separate 5.1k CC returns, VBUS → U2, ESD, BOOT and RESET copper checked.')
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
