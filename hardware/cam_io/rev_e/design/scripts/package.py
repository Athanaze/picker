"""Produce the handoff, then re-read the archived copper and reconstruct its connectivity."""
import csv,hashlib,math,os,sys,zipfile,warnings,tempfile,collections
from dataclasses import replace
from itertools import combinations
from pathlib import Path
import gerbonara as gn
from gerbonara import graphic_objects as go
from gerbonara import graphic_primitives as gp
from shapely.geometry import Polygon,Point,LineString,box
from shapely.ops import unary_union
from shapely.strtree import STRtree
from sexp import find,findall,load
from pcbkit import rot

if not __debug__:
    raise SystemExit("Enable Python assertions when checking artwork")
prod=Path('production')
board=Path('cam_io.kicad_pcb')
foils=['F_Cu','In1_Cu','In2_Cu','B_Cu']
layers=foils+['F_Paste','F_Mask','B_Mask','F_Silkscreen','B_Silkscreen','Edge_Cuts']
files=[prod/'gerbers'/('cam_io-'+l+'.gbr') for l in layers]+[prod/'gerbers'/('cam_io-'+l+'.drl') for l in ['PTH','NPTH']]
fab=prod/'cam_io_E5_gerbers.zip'
review=Path('../JLCPCB')
kit=review/'Rev-E5-BOM5-UNPACK-FIRST.zip'
csvs=[prod/(p+'_jlcpcb.csv') for p in ('bom','cpl')]

uploads = {"Gerbers.zip": fab, "BOM.csv": csvs[0], "CPL.csv": csvs[1]}


def package_kit(folder, write):
    """The extracted kit contains just the three uploads. Verify before inspecting."""
    data = {name: path.read_bytes() for name, path in uploads.items()}
    if write:
        with zipfile.ZipFile(kit, 'w') as z:
            for name, content in data.items():
                info = zipfile.ZipInfo(name, (2026,12,14,0,0,0))
                info.external_attr = 0o644 << 16
                z.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(kit) as z:
        assert z.testzip() is None and z.namelist() == list(data), 'Unexpected upload tree'
        for name, content in data.items():
            stored = z.read(name)
            assert stored == content, f'Stale file in review kit: {name}'
            (folder/uploads[name].name).write_bytes(stored)


def pack(out,inputs):
    with zipfile.ZipFile(out,'w') as z:
        for f in inputs:
            info=zipfile.ZipInfo(f.name,(2026,12,14,0,0,0))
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
def copper(d,k,quad_segs=32):
    return unary_union([shape(p,quad_segs) for o in layer(d,k).objects for p in o.to_primitives()])

def plugged_vias(vias, plated, masks, x0, y0):
    """Check the archived drills and both mask plots for JLC soldermask plugging."""
    # https://jlcpcb.com/capabilities/pcb-capabilities (Plugged vias)
    # Use actual drill coordinates, not nominal KiCad centres. Deduct the exact
    # drill radius to avoid a polygon chord overstating the clearance.
    index = STRtree(plated)
    seen = set()
    closest = {side:math.inf for side in masks}
    problems = []
    for via in vias:
        x,y = find(via,'at')[1:]
        pt = Point(x-x0,y0-y)
        h = index.nearest(pt)
        xmin,ymin,xmax,ymax = plated[h].bounds
        centre = Point((xmin+xmax)/2,(ymin+ymax)/2)
        diameter = xmax-xmin
        if h in seen or centre.distance(pt) > .001:
            raise ValueError(f'Missing unique via drill near {pt}')
        seen.add(h)
        if (diameter > .5000001 or abs(diameter-.30) > 1e-7
                or abs(ymax-ymin-diameter) > 1e-7):
            raise ValueError(f'Expected round 0.30 mm via at {centre}, maximum plugged drill 0.50 mm')
        for side, openings in masks.items():
            gap = centre.distance(openings) - diameter/2
            closest[side] = min(closest[side],gap)
            if gap < .35-.0008:  # less than 1 µm including mask curve discretization
                kind = 'exposed' if gap <= 0 else 'too close'
                problems.append(f'{side} ({centre.x:.3f}, {centre.y:.3f}) {kind} {gap:.4f} mm')
    if problems or not seen or not all(math.isfinite(v) for v in closest.values()):
        raise ValueError(f'Plugged via audit: {len(problems)} violations of 0.350 mm mask clearance. '
                         + ' | '.join(problems))
    return (f'{len(seen)} plugged Ø0.300 mm vias covered on both sides. Minimum drill to mask opening '
            + ', '.join(f'{side} {gap:.4f} mm' for side,gap in closest.items()) + '.')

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

def drill_primitives(d,k):
    # KiCad emits an explicit absolute mode G90 after the Excellon header.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='.*G90 header statement found after end of header.*',category=SyntaxWarning)
        g=gn.ExcellonFile.open(d/('cam_io-'+k+'.drl'))
    return [p for o in g.objects for p in o.to_primitives(unit=gn.utils.MM)]

def check_drill_spacing(plated,bare):
    """Exact wall distances from the two Excellon files, before polygonisation."""
    # https://jlcpcb.com/capabilities/pcb-capabilities lists 0.20 mm via
    # spacing and 0.45 mm pad holes. Use the project's stricter 0.25 mm
    # via minimum and extend 0.45 mm to mixed pairs and NPTH as a margin.
    # The only 0.30 mm plated tool is the via drill, checked by plugged_vias.
    bores=[]
    for group,tools in [('PTH',plated),('NPTH',bare)]:
        for p in tools:
            if isinstance(p,gp.Circle):
                kind='via' if group=='PTH' and abs(p.r-.15)<1e-8 else group
                bores.append((kind,Point(p.x,p.y),p.r))
            else:
                assert isinstance(p,gp.Line),p
                # G85 endpoints describe the tool axis. Keep the complete
                # segment so a via near a slot's flank or rounded end is seen.
                axis=LineString([(p.x1,p.y1),(p.x2,p.y2)])
                bores.append(('slot' if group=='PTH' else group,axis,p.width/2))
    minima={}
    for (a,x,r),(b,y,s) in combinations(bores,2):
        gap=x.distance(y)-r-s
        limit=.25 if a==b=='via' else .45
        if gap<limit-1e-9:
            raise ValueError(f'Drill gap {gap:.6f} mm below {limit:.2f} mm: '
                             f'{a} {x} Ø{2*r:.3f} and {b} {y} Ø{2*s:.3f}')
        pair='–'.join(sorted((a,b)))
        minima[pair]=min(gap,minima.get(pair,math.inf))
    return ('Minimum drill wall gaps (mm)   '
            + ', '.join(f'{k} {v:.4f}' for k,v in sorted(minima.items())) + '.')

def check_profile(d,stack,holes,paste):
    """Verify both closed contours, including the direction of each milled arc."""
    profile=layer(d,'Edge_Cuts')
    assert 'TF.FileFunction,Profile,NP*' in (d/'cam_io-Edge_Cuts.gbr').read_text()
    assert profile.bounding_box()==((-.05,-.05),(98.05,100.05))
    # All arcs are listed clockwise, start, end, absolute centre. A reversed
    # bulge would have the right endpoints but cut into the bridge or board.
    lines=[(0,2,0,98),(2,100,96,100),(98,2,98,98),(2,0,96,0),
           (21.2,1.6,41.8,1.6),(21.2,4,41.8,4)]
    arcs=[(0,98,2,100,2,98),(96,100,98,98,96,98),
          (98,2,96,0,96,2),(2,0,0,2,2,2),
          (21.2,1.6,21.2,4,21.2,2.8),(41.8,4,41.8,1.6,41.8,2.8)]
    for obj in profile.objects:
        assert obj.unit==gn.utils.MM and obj.polarity_dark and obj.aperture.diameter==.1
        start,end=(obj.x1,obj.y1),(obj.x2,obj.y2)
        if isinstance(obj,go.Arc):
            if not obj.clockwise:
                start,end=end,start
            arcs.remove(tuple(round(c,5) for c in (*start,*end,*obj.center)))
        else:
            assert isinstance(obj,go.Line)
            lines.remove((*min(start,end),*max(start,end)))
    assert not lines and not arcs,('Missing profile segments',lines,arcs)
    axis=LineString([(21.2,2.8),(41.8,2.8)])
    # The rectangular bridge to be removed after delivery lies wholly in
    # the 4 mm copper-free band. Include all buried copper and plated drills.
    bridge=box(22,0,41,1.6)
    assert holes.distance(bridge)>.45 and holes.distance(axis)-1.2>.45
    assert paste.distance(bridge)>0 and paste.distance(axis)>1.2
    for side in ('F','B'):
        marks=sorted(obj.x1 for obj in layer(d,side+'_Silkscreen').objects
                     if isinstance(obj,go.Line) and obj.polarity_dark
                     and obj.x1==obj.x2 and sorted((obj.y1,obj.y2))==[.38,1.22]
                     and obj.aperture.diameter==.25)
        assert marks==[22,41],(side,'Check USB strip cut marks',marks)
    margins=[]
    for name,sheet in zip(foils,stack,strict=True):
        gap=sheet.distance(axis)-1.2
        assert sheet.bounds[1]>=4 and gap>=.30-1e-6,(name,sheet.bounds,gap)
        margins.append(sheet.distance(bridge))
    return (f'Closed unplated 23.00 × 2.40 mm J1 slot in fabrication profile. '
            f'Minimum copper clearance {min(s.distance(axis) for s in stack)-1.2:.3f} mm.\n'
            f'All four layers clear of lower 4 mm. Removable 19.00 × 1.60 mm strip '
            f'at X22–41 mm is {min(margins):.3f} mm from copper.\n'
            'Cut marks verified on both faces. Remove the strip after delivery.')

def usb_artwork(d,pads,islands,paste,mask,plated,bare,top):
    """Check SHOU HAN C5187472 p. 1 against the archived copper, mask and stencil.

    The single row combines both VBUS pairs and both ground pairs. D+/D−
    must each reach the correct MCU pin from both sides of the plug.
    """
    with (d/csvs[0].name).open() as f:
        parts = {ref: row['LCSC Part #'] for row in csv.DictReader(f)
                 for ref in row['Designator'].split(',')}
    assert parts['J1']=='C5187472' and parts['R1']==parts['R2']=='C25905'
    assert parts['U1']=='C49118551' and parts['R3']=='C25900'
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
    assert math.dist((x,y),(31.50,8.20))<.001,(x,y)
    area=box(x-6.10,0,x+6.10,y+2.91)
    assert len(paste.intersection(area).geoms)==16,'Unexpected J1 stencil apertures'
    assert len(mask.intersection(area).geoms)==18,'Unexpected J1 mask openings'
    def surface(pt,width,height):
        # The sixteen 1:1 rounded stencil apertures must be distinct and
        # entirely backed by exposed copper. Do not infer paste from KiCad.
        stencil=probe(paste.geoms,pt)
        opening=probe(mask.geoms,pt)
        for face in (stencil,opening):
            dimension(face,pt,width,height)
            assert face.area>.985*width*height,(pt,face.area)
        core=stencil.buffer(-.001)
        actual=probe(islands,pt)
        assert top.covers(core) and opening.covers(core) and actual.covers(core),pt
        assert all(stencil.distance(h)>.15 for h in plated+bare),pt
        return actual

    # Component view with the socket facing down the page. The four
    # outboard signal lands each receive two tails on the actual part.
    pattern=[('A1B12',-3.20,'U1.7'),('A4B9',-2.40,'U2.3'),
             ('B8',-1.75,None),('A5',-1.25,'R1.1'),
             ('B7',-.75,'U1.2'),('A6',-.25,'U1.3'),
             ('A7',.25,'U1.2'),('B6',.75,'U1.3'),
             ('A8',1.25,None),('B5',1.75,'R2.1'),
             ('B4A9',2.40,'U2.3'),('B1A12',3.20,'U1.7')]
    for pin,dx,target in pattern:
        # Keep the rear edge of the wider lands fixed. Trim 0.05 mm
        # beside the enlarged locator holes for nominal 0.22 mm clearance.
        outer=abs(dx)>2
        pt=Point(x+dx,y+(2.335 if outer else 2.31))
        actual=surface(pt,.60 if outer else .30,1.05 if outer else 1.10)
        assert pads['J1.'+pin].distance(pt)<.001,pin
        if target:
            assert actual.contains(pads[target]),(pin,target)
        else:
            assert sum(actual.contains(p) for p in pads.values())==1,pin
    assert not probe(islands,pads['R1.1']).contains(pads['R2.1'])
    for a,b in [('R1.2','U1.7'),('R2.2','U1.7'),('D1.1','U1.2'),('D1.6','U1.3'),
                ('U2.2','U1.6'),('R3.1','SW1.2'),('R3.2','U1.3'),
                ('SW1.1','U2.2')]:
        assert probe(islands,pads[a]).contains(pads[b]),(a,b)
    # Verify all four shell feet independently, even though they share
    # one schematic pin. Only the two locating holes should be unplated.
    for side in (-1,1):
        peg=Point(x+side*2.89,y+1.24)
        dimension(probe(bare,peg),peg,.70,.70)
        for dy,height in ((1.89,1.20),(-2.31,1.50)):
            pt=Point(x+side*5.20,y+dy)
            actual=surface(pt,1.70,height)
            assert actual.contains(pads['U1.7']),('J1 shell ground',pt)

def check_tooling(bare, mask, rear, paste, top, bottom):
    """Read JLC tooling drill sizes and mask relief from the actual archive."""
    for x,y in [(3,97),(95,97),(10,2)]:
        centre = Point(x,y)
        for items, diameter in ((bare,1.152),(mask.geoms,1.448),(rear.geoms,1.448)):
            hits = [g for g in items if g.contains(centre)]
            assert len(hits)==1,(x,y,diameter)
            shape = hits[0]
            a,b,c,d = shape.bounds
            assert centre.distance(shape.centroid)<.001 and abs(c-a-diameter)<.001
            assert abs(d-b-diameter)<.001 and abs(shape.area-math.pi*(diameter/2)**2)<.001
        assert min(top.distance(centre),bottom.distance(centre))>.99
        assert paste.distance(centre)>.724

def check_plane(d, layer_name, islands, plated, identity, hole_islands):
    """Check the local connection to this inner plane before joining the barrels."""
    objs = layer(d,layer_name).objects
    assert all(isinstance(o,(go.Flash,go.Region)) for o in objs),layer_name
    pads = [shape(p) for o in objs if isinstance(o,go.Flash) for p in o.to_primitives()]
    zone = unary_union([shape(p) for o in objs if isinstance(o,go.Region) for p in o.to_primitives()])
    assert len(pads)==len(plated)
    index=STRtree(pads)
    # A ground via must land on this plane itself. A return path through
    # some other layer would hide a cut plane or a detached relief here.
    main = max(islands,key=lambda i:islands[i].area)
    # The 4 mm bottom band is deliberately clear of copper on all layers.
    assert islands[main].area > .90*98*(100-4),layer_name
    assert set(islands)==set(hole_islands),layer_name
    net_of_pad={}
    closest={'via':math.inf,'PTH':math.inf}
    spokes=[]
    solids=0
    for h,hole in enumerate(plated):
        net,kind=identity[h]
        centre=hole.centroid
        hits=index.query(centre,predicate='intersects')
        assert len(hits)==1,(layer_name,net,hole.bounds)
        i=hits[0];pad=pads[i]
        assert i not in net_of_pad and pad.contains(hole),hole.bounds
        net_of_pad[i]=net
        # Width allowance covers drill coordinate rounding and round-pad tessellation.
        ring=hole.distance(pad.boundary)
        assert ring>=(.149 if kind=='via' else .199),(layer_name,net,hole.bounds,ring)
        assert (hole_islands[h]==main)==(net=='/GND'),(layer_name,net,hole.bounds)
        if net!='/GND':
            closest[kind]=min(closest[kind],hole.distance(zone))
        elif kind=='via':
            assert zone.contains(centre),(layer_name,net,hole.bounds)
            solids+=1
        else:
            # Midway across the relief gap, count the copper spokes rather
            # than relying on the thermal settings in the KiCad zone.
            cut=pad.buffer(.10).boundary.intersection(zone)
            widths=[line.length for line in getattr(cut,'geoms',[cut])]
            assert 3<=len(widths)<=4 and min(widths)>.30,(layer_name,hole.bounds,widths)
            spokes.append(len(widths))
    for h,hole in enumerate(plated):
        net,kind=identity[h]
        for i in index.query(hole,predicate='dwithin',distance=1.0):
            if net_of_pad[i]!=net:
                closest[kind]=min(closest[kind],hole.distance(pads[i]))
    assert closest['via']>=.199 and closest['PTH']>=.299,(layer_name,closest)
    count=str(min(spokes)) if min(spokes)==max(spokes) else f"{min(spokes)}–{max(spokes)}"
    return (f"{layer_name}: {solids} solid GND vias, {len(spokes)} GND pads with "
            f"{count} spokes. Minimum via / PTH drill to other copper "
            f"{closest['via']:.3f} / {closest['PTH']:.3f} mm.")

def inspect(d):
    b=load(board)
    x0,y0=find(find(b,'setup'),'aux_axis_origin')[1:]
    assert all(layer(d,k).objects for k in layers)
    legends = [silk_audit(d,side) for side in ('F','B')]
    for name,position in zip(foils,('L1,Top','L2,Inr','L3,Inr','L4,Bot')):
        source=(d/('cam_io-'+name+'.gbr')).read_text()
        assert f'TF.FileFunction,Copper,{position}*' in source,name
    stack=[copper(d,name) for name in foils]
    mask=copper(d,'F_Mask',256);rear=copper(d,'B_Mask',256);paste=copper(d,'F_Paste')
    pth=drill_primitives(d,'PTH');npth=drill_primitives(d,'NPTH')
    spacing=check_drill_spacing(pth,npth)
    plated=[shape(p) for p in pth];bare=[shape(p) for p in npth]
    assert len(bare)==9 and len(plated)==len(findall(b,'via'))+58
    plug_report = plugged_vias(findall(b,'via'),plated,{'F':mask,'B':rear},x0,y0)
    assert sum(abs(g.bounds[2]-g.bounds[0]-g.bounds[3]+g.bounds[1])>.01 for g in plated)==3
    assert all(sheet.distance(g)>.199 for g in bare for sheet in stack)
    check_tooling(bare,mask,rear,paste,stack[0],stack[-1])
    all_holes=unary_union(plated+bare)
    profile=check_profile(d,stack,all_holes,paste)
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
                expected.append((point,find(p,'drill')[-2:] if len(find(p,'drill'))==4 else [find(p,'drill')[1]]*2,
                                 find(p,'net')[1], 'PTH'))
            else:
                assert all_holes.distance(point)>.15,desc
                if name in ('U3','U4') and p[1] in ('6','9'):
                    # TI RPA0010A rotated 90 degrees. Probe both stencil windows.
                    assert a[3]==90 and not paste.contains(point),desc
                    length,width=(.75,.25) if p[1]=='6' else (.95,.40)
                    for side in [-1,1]:
                        opening=Point(point.x+side*(length+.2)/2,point.y)
                        hits=[poly for poly in paste.geoms if poly.contains(opening)]
                        assert len(hits)==1 and mask.contains(opening),desc
                        aa,bb,cc,dd=hits[0].bounds
                        assert abs(cc-aa-length)<.002 and abs(dd-bb-width)<.002,desc
                else:
                    assert paste.contains(point),desc
                if name in ('U3','U4') and p[1]=='8':
                    for offset in (-.1,.4,.9):
                        tooth=Point(point.x+offset,point.y+.47)
                        assert mask.contains(tooth) and paste.contains(tooth) and stack[0].contains(tooth),desc
                smt+=1
            ss.append((name,p[1],point,find(p,'net')[1],p[2]))
    for v in findall(b,'via'):
        x,y=find(v,'at')[1:]
        expected.append((Point(x-x0,y0-y),[find(v,'drill')[1]]*2,find(v,'net')[1],'via'))
    idx=STRtree(plated)
    assert len({idx.nearest(p) for p,sz,net,kind in expected})==len(plated)==len(expected)
    identity={}
    for p,sz,net,kind in expected:
        h=idx.nearest(p)
        g=plated[h]
        identity[h]=(net,kind)
        a,c,e,f=g.bounds
        assert p.distance(g.centroid)<.001 and math.dist(sorted(sz),sorted([e-a,f-c]))<.001,(p,g.bounds,sz)
    # Rebuild the connectivity graph from etched and drilled polygons with plated barrels.
    comps=[];side=[];by_layer=[];contacts_per_layer=[]
    for name,foil in zip(foils,stack):
        shapes=list(foil.difference(all_holes).geoms)
        by_layer.append(dict(enumerate(shapes,start=len(comps))))
        contacts_per_layer.append([])
        comps.extend(shapes)
        side.extend([name]*len(shapes))
    n=len(by_layer[0])
    tree=STRtree(comps);parent=list(range(len(comps)))
    def root(i):
        if parent[i]!=i:parent[i]=root(parent[i])
        return parent[i]
    for g in plated:
        touches=list(tree.query(g.buffer(.003),predicate='intersects'))
        assert sorted(side[i] for i in touches)==sorted(foils),g.bounds
        for k,name in enumerate(foils):
            contacts_per_layer[k].append(next(i for i in touches if side[i]==name))
        for i in touches:parent[root(i)]=root(touches[0])
    planes=[check_plane(d,foils[k],by_layer[k],plated,identity,contacts_per_layer[k])
            for k in (1,2)]
    nets=collections.defaultdict(set);pieces=collections.defaultdict(set)
    for h,(net,kind) in identity.items():
        island=root(contacts_per_layer[0][h])
        nets[net].add(island)
        pieces[island].add(net)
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
    usb_artwork(d,contacts,[unary_union(g) for g in joined.values()],paste,mask,plated,bare,stack[0])
    print('Cam IO E5  |  Independent artwork audit')
    print('Order kit   Gerbers.zip, BOM.csv, CPL.csv. Factory references kept separately.')
    print('Fabrication ZIP   10 Gerbers + 2 drill files. Assembly   BOM + CPL CSV.')
    print('Board  98 x 100 mm   |   datum lower left   |   0.10 mm outline stroke')
    print(profile)
    print(f'{len(plated)} plated positions including 3 slots and {len(plated)-58} vias. {len(bare)} non-plated holes.')
    print(spacing)
    print(plug_report)
    print('3 tooling holes verified at Ø1.152 mm NPTH with Ø1.448 mm front/back mask openings.')
    print(f'{smt} SMT pad records on mask and paste.')
    for result in legends+planes: print(result)
    print(f'{len(ss)} pad records on {len(nets)} nets including no-connects. Zero opens and zero shorts.')
    print('SHOU HAN C5187472 • 16 contacts on 12 signal and power lands. Both plug orientations checked.')
    print('J1 • all four SMT shell feet grounded. 16 matching copper, mask and paste positions. Two Ø0.70 mm unplated locators.')
    print('D+ → PC17, D− → PC16, separate 5.1k CC returns, VBUS → U2, ESD, BOOT copper checked.')
    print('Reconstructed from Gerbonara 1.6.3 copper contours, drilled voids and assumed conductive PTH barrels.')
    print('KiCad pad and via centres label the resulting islands. This checks plot geometry, not plating or assembly quality.')
    for f in [board,*csvs,*extras,review/'START-HERE.txt',fab,kit]:print(hashlib.sha256(f.read_bytes()).hexdigest(),f.name)
if __name__=='__main__':
    sys.path.insert(0,str(Path("../sourcing").resolve()))
    import via_map
    extras = [review/'PCB-remarks.txt', review/'PCBA-remarks.txt', via_map.HERE/'plugged-vias.png']
    write = '--verify' not in sys.argv
    if write and '--reuse-fab' not in sys.argv:
        pack(fab,files)
    import cairosvg
    drawing = via_map.render(check_audit=False)
    raster = cairosvg.svg2png(bytestring=drawing.encode(),output_width=3072,output_height=2544)
    if write:
        via_map.OUTPUT.write_text(drawing, encoding='utf-8')
        extras[-1].write_bytes(raster)
    if via_map.OUTPUT.read_text() != drawing or extras[-1].read_bytes() != raster:
        raise SystemExit("Archived drill map differs from the current Excellon output")
    with tempfile.TemporaryDirectory() as folder:
        d=Path(folder)
        package_kit(d, write)
        unpack(d/fab.name,files,d)
        inspect(d)
