"""Read the final ring plots, match drills and lands, and reconstruct one of five identical sectors."""
import csv
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
from math import atan2, ceil, cos, degrees, dist, radians, sin
from pathlib import Path
import sys
import warnings
from zipfile import ZipFile

import gerbonara as gn
from gerbonara import graphic_objects as go, graphic_primitives as gp
from shapely import LineString, Point, Polygon, STRtree, box, get_parts, unary_union
from shapely.affinity import rotate

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path('../cam_io/rev_e/design/scripts').resolve()))
from sexp import find, findall, load

FAB = Path('fabrication')
PCB = Path('ring.kicad_pcb')
LAYERS = {'F_Cu': 'Copper,L1,Top', 'B_Cu': 'Copper,L2,Bot',
          'F_Mask': 'Soldermask,Top', 'B_Mask': 'Soldermask,Bot',
          'F_Paste': 'Paste,Top', 'Edge_Cuts': 'Profile,NP',
          'F_Silkscreen': 'Legend,Top', 'B_Silkscreen': 'Legend,Bot'}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def plotted(p):
    check(p.polarity_dark, 'Unexpected clear copper, mask or paste primitive')
    if isinstance(p, gp.Circle):
        return Point(p.x, p.y).buffer(p.r, quad_segs=96)
    if isinstance(p, gp.Line):
        return LineString([(p.x1, p.y1), (p.x2, p.y2)]).buffer(p.width / 2, quad_segs=96)
    if isinstance(p, gp.Rectangle):
        # Gerbonara 1.6.3 Rectangle.to_arc_poly loses the width at oblique angles.
        # Apply the positive Gerber macro rotation around each flash centre.
        return rotate(box(p.x-p.w/2, p.y-p.h/2, p.x+p.w/2, p.y+p.h/2),
                      p.rotation, origin=(p.x, p.y), use_radians=True)
    check(isinstance(p, gp.ArcPoly) and not any(p.arc_centers), 'Review curved region')
    # Gerber regions can contain a zero-width cut-in for their holes.
    return Polygon(p.outline).buffer(0)


def archive():
    plots = {}
    expected = {f'ring-{k}.gbr' for k in LAYERS} | {'ring-PTH.drl', 'ring-NPTH.drl'}
    with ZipFile(FAB / 'Gerbers.zip') as z:
        check(z.testzip() is None and Counter(z.namelist()) == Counter(expected), 'Archive contents')
        for key, function in LAYERS.items():
            raw = z.read(f'ring-{key}.gbr').decode()
            check(f'TF.FileFunction,{function}*' in raw, key)
            if key != 'Edge_Cuts':
                polarity = 'Negative' if key.endswith('Mask') else 'Positive'
                check(f'TF.FilePolarity,{polarity}*' in raw, f'{key} polarity')
            objects = gn.GerberFile.from_string(raw).objects
            check(objects and all(o.unit == gn.utils.MM for o in objects), f'{key} units')
            plots[key] = objects
        for key, plating in [('PTH', 'Plated'), ('NPTH', 'NonPlated')]:
            raw = z.read(f'ring-{key}.drl').decode()
            check(f'TF.FileFunction,{plating},1,2,{key}' in raw, f'{key} plating')
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore', message='.*G90 header statement found after end of header.*',
                                        category=SyntaxWarning)
                holes = gn.ExcellonFile.from_string(raw).objects
            check(all(isinstance(h, go.Flash) and h.unit == gn.utils.MM for h in holes), key)
            plots[key] = [plotted(p) for h in holes for p in h.to_primitives()]
    profile(plots['Edge_Cuts'])
    return plots


def polar(centre, r, angle):
    a = radians(angle)
    return centre[0]+r*sin(a), centre[1]+r*cos(a)


def origin(edges):
    """Recover the ring centre in CAM coordinates, independent of plotting datum."""
    arcs = [e for e in edges if isinstance(e, go.Arc)]
    check(len(arcs) == 2 and len(edges) == 4, 'Expect inner and outer arcs and two radial cuts')
    check(dist(arcs[0].center, arcs[1].center) < .002, 'Non-concentric profile')
    return tuple((a+b)/2 for a,b in zip(arcs[0].center,arcs[1].center))


def profile(edges):
    """Validate exact CAM arcs, then sample for distances with chord error below 0.00004 mm."""
    centre = origin(edges)
    lo, hi = 9.24, 80.76
    remaining = {}
    for r in (75,95):
        remaining[r] = [polar(centre, r, a) for a in (lo,hi)]
    for a in (lo,hi):
        remaining[a] = [polar(centre, r, a) for r in (75,95)]
    segments = []
    for obj in edges:
        check(obj.polarity_dark and abs(obj.aperture.diameter-.1)<1e-6, 'Edge stroke or polarity')
        start, end = (obj.x1,obj.y1), (obj.x2,obj.y2)
        if isinstance(obj,go.Arc):
            span = obj.sweep_angle()
            check(abs(degrees(span)-(hi-lo)) < .002, 'Wrong arc sweep')
            cx, cy = obj.center
            r = dist(obj.center,start)
            n = ceil(degrees(span)*10)
            a = atan2(obj.y1-cy,obj.x1-cx)
            da = span / n * (-1 if obj.clockwise else 1)
            pts = [(cx+r*cos(a+i*da), cy+r*sin(a+i*da)) for i in range(1,n)]
            valid = (75,95)
        else:
            check(isinstance(obj,go.Line), 'Unexpected profile object')
            pts, valid = [], (lo,hi)
        match = [k for k, pair in remaining.items() if k in valid and
                 any(max(dist(start,a),dist(end,b)) < .002 for a,b in (pair,pair[::-1]))]
        check(len(match)==1, f'Unexpected profile edge {start} to {end} around {centre}')
        del remaining[match[0]]
        segments.append([start,*pts,end])
    points = segments.pop()
    while segments:
        for i,s in enumerate(segments):
            if points[-1] in (s[0],s[-1]):
                if points[-1] == s[-1]:
                    s.reverse()
                points.extend(s[1:])
                del segments[i]
                break
        else:
            raise ValueError('Open profile')
    sector = Polygon(points)
    check(points[0]==points[-1] and sector.is_valid and
          abs(sector.area - radians(hi-lo)*(95**2-75**2)/2)<.03, 'Sector area or closure')
    return sector


def design():
    board = load(PCB)
    x0, y0 = find(find(board, 'setup'), 'aux_axis_origin')[1:]
    lands, plated, bare = {}, {}, {}
    for fp in findall(board, 'footprint'):
        ref = find(fp, 'property')[2]
        _, x, y, *angle = find(fp, 'at')
        a = radians(angle[0] if angle else 0)
        for pad in findall(fp, 'pad'):
            key = ref + '.' + pad[1]
            _, dx, dy, *turn = find(pad, 'at')
            px = x - x0 + dx*cos(a) + dy*sin(a)
            py = y0 - y + dx*sin(a) - dy*cos(a)
            w,h = find(pad, 'size')[1:]
            if pad[2] == 'smd':
                rear = ref.startswith('J')
                layers = {'B.Cu','B.Mask'} if rear else {'F.Cu','F.Mask','F.Paste'}
                check(set(find(pad,'layers')[1:]) == layers, f'{key} layer or paste')
                check(pad[3]==('roundrect' if rear else 'rect'), f'{key} shape')
                r = min(w,h)*find(pad,'roundrect_rratio')[1] if rear else 0
                area = box(px-w/2+r,py-h/2+r,px+w/2-r,py+h/2-r)
                if rear:
                    area = area.buffer(r, quad_segs=96)
                area = rotate(area, turn[0] if turn else 0, origin=(px,py))
                check(key not in lands, f'Duplicate pad {key}')
                lands[key] = (area, find(pad, 'net')[1])
            else:
                check(pad[2]=='np_thru_hole' and pad[3]=='circle' and w==h, f'{key} bore')
                bare[key] = (Point(px,py),find(pad,'drill')[1])
    for i, via in enumerate(findall(board, 'via')):
        _, x, y = find(via, 'at')
        net = find(via, 'net')[1]
        check(find(via,'drill')[1] == .3 and find(via,'size')[1] >= .6, 'Via size')
        plated[f'V{i}'] = (Point(x-x0,y0-y), .3, net)
    check(len(lands)==44 and sum(ref.startswith('J') for ref in lands)==4, 'SMT or rear land count')
    check(Counter(net for _,_,net in plated.values())=={'/VIN':4, '/GND':5}, 'Via nets')
    check(Counter(d for _, d in bare.values()) == {1.152: 3, 3.4:2}, 'Tooling or M3 holes')
    return lands, plated, bare


def match_holes(holes, expected):
    tree = STRtree(holes)
    result = {}
    for name, (p, d, *_) in expected.items():
        hole = holes[tree.nearest(p)]
        check(p.distance(hole.centroid) < .001 and abs(hole.bounds[2]-hole.bounds[0]-d) < 1e-6, name)
        result[name] = hole
    check(len(set(result.values())) == len(holes) == len(expected), 'Missing, duplicate or extra holes')
    return result


def gap(items):
    return min(a.distance(b) for a,b in combinations(items,2))


def registration(centre, sector, holes, lands):
    # Compare finished drill centres and actual copper lands to the ring geometry.
    expected = {f'M{i}': (Point(polar(centre,80.5,t)),3.4) for i,t in enumerate((24,66))}
    expected.update({f'T{i}': (Point(polar(centre,78.6,t)),1.152) for i,t in enumerate((14.5,45,75.5))})
    match_holes(list(holes.values()),expected)
    for j in ('J1','J2'):
        for pin, radius in [(1,89),(2,81)]:
            area = lands[f'{j}.{pin}'][0]
            # The bus pads sit 3.4 mm along the tangent inward from the seam.
            angle, dx = (9.24,3.4) if j=='J1' else (80.76,-3.4)
            location = polar(polar(centre,radius,angle),dx,angle+90)
            check(Point(location).distance(area.centroid)<.002, f'{j}.{pin} registration')
    # CPL uses the lands' midpoint, with the optical centre shifted to the cathode.
    with (FAB/'CPL.csv').open(newline='') as f:
        cpl = list(csv.DictReader(f))
    poses = {row['Designator']:row for row in cpl}
    check(len(poses)==len(cpl)==20 and all(r['Layer']=='Top' for r in cpl), 'CPL count or layer')
    bodies, lights = [], []
    for i in range(15):
        angle = 12.25+i*65.5/14
        x, y = polar(centre,90,angle)
        for pin, shift, width in [(1,-.8,2.33),(2,1.415,1.10)]:
            expected = rotate(box(x+shift-width/2,y-1.19,x+shift+width/2,y+1.19),-angle,origin=(x,y))
            area = lands[f'D{i+1}.{pin}'][0]
            check(expected.hausdorff_distance(area)<.002, f'D{i+1} centre, orientation or pad geometry')
        row = poses[f'D{i+1}']
        origin_xy = tuple(float(row['Mid '+axis].removesuffix('mm')) for axis in 'XY')
        turn = float(row['Rotation'])
        check(abs((turn+angle+180)%360-180)<.001, f'D{i+1} CPL rotation')
        optical = polar(origin_xy, -.3075, 90-turn)
        check(dist(optical,(x,y))<.002, f'D{i+1} optical registration')
        lights.append(Point(x,y))
        bodies.append(rotate(box(x-1.75,y-1.40,x+1.75,y+1.40),-angle))
    for i in range(1,6):
        a,b = [lands[f'R{i}.{pin}'][0].centroid for pin in (1,2)]
        mid = LineString([a,b]).centroid
        angle = atan2(b.y-a.y,b.x-a.x)
        bodies.append(rotate(box(mid.x-1.60,mid.y-.8,mid.x+1.60,mid.y+.8),angle,use_radians=True))
    body_gap = min(p.distance(sector.boundary) for p in bodies)
    check(body_gap>=2.499 and all(sector.contains(p) for p in bodies),f'Assembly inset {body_gap:.4f} mm')
    check(gap(bodies)>.25, 'Component bodies interfere')
    adjacent = rotate(sector,-72,origin=centre)
    seam = sector.distance(adjacent)
    jumpers = [lands[f'J2.{pin}'][0].centroid.distance(
        rotate(lands[f'J1.{pin}'][0].centroid,-72,origin=centre)) for pin in (1,2)]
    check(all(7.4 < length < 7.6 for length in jumpers), 'Link registration at seam')
    lens_gap = lights[-1].distance(rotate(lights[0],-72,origin=centre))
    check(abs(seam-150*sin(radians(.24))) < .002, f'Seam clearance {seam:.4f} mm')
    check(abs(lens_gap-180*sin(radians(3.25))) < .002, 'LED centre spacing across seam')
    for n in range(1,5):
        check(sector.disjoint(rotate(sector,-72*n,origin=centre)), 'Sector overlap')
    print(f'Nominal sector {sector.bounds[2]-sector.bounds[0]:.3f} × {sector.bounds[3]-sector.bounds[1]:.3f} mm. '
          f'Assembled ID 150 mm, OD 190 mm. Component inset ≥ {body_gap:.3f} mm.')
    print(f'Rear jumper pad centre spacing across seam. VIN {jumpers[0]:.3f} mm, GND {jumpers[1]:.3f} mm.')
    print(f'Five pieces on 72° centres. Minimum seam {seam:.3f} mm. LED pitch {gap(lights):.3f} mm '
          f'within each piece and {lens_gap:.3f} mm across the seam.')


def inspect():
    plots = archive()
    sector = profile(plots['Edge_Cuts'])
    centre = origin(plots['Edge_Cuts'])
    lands, plated, bare = design()
    barrels = match_holes(plots['PTH'], plated)
    holes = match_holes(plots['NPTH'], bare)
    registration(centre, sector, holes, lands)
    bores = [*barrels.values(), *holes.values()]
    cut = unary_union(bores)
    hole_gap = gap(bores)
    edge_bore = cut.distance(sector.boundary)
    check(sector.contains(cut) and edge_bore>=.299 and hole_gap>=.249, 'Drill edge or hole clearance')

    def shapes(k):
        return [plotted(p) for obj in plots[k] for p in obj.to_primitives()]
    copper = [unary_union(shapes(k)) for k in ('F_Cu', 'B_Cu')]
    edge = min(foil.distance(sector.boundary) for foil in copper)
    check(edge >= .299 and all(sector.contains(foil) for foil in copper), f'Copper to profile {edge:g} mm')
    # Use the exported drill centres and true radii. Approximating the drill by
    # an inscribed polygon can hide a small violation after Excellon rounding.
    np_gap = min(h.centroid.distance(sheet) - bare[ref][1] / 2
                 for ref, h in holes.items() for sheet in copper)
    check(np_gap >= .200, f'NPTH to copper {np_gap:g} mm')
    drill_windows = {k:p.buffer(d/2+(.148 if d == 1.152 else 0), quad_segs=96) for k,(p,d) in bare.items()}
    stencil = {k:area for k,(area,_) in lands.items() if not k.startswith('J')}
    rear = {k:area for k,(area,_) in lands.items() if k.startswith('J')}
    masks = []
    for layer, expected in [('F_Paste', stencil), ('F_Mask', drill_windows | stencil),
                            ('B_Mask', drill_windows | rear)]:
        windows = [unary_union([plotted(p) for p in obj.to_primitives()]) for obj in plots[layer]]
        index = STRtree(windows)
        seen = set()
        for ref, area in expected.items():
            i = index.nearest(area.centroid)
            check(windows[i].hausdorff_distance(area)<.001 and abs(windows[i].area-area.area)<.002,
                  f'{layer} size or position at {ref}')
            seen.add(i)
        check(len(seen)==len(expected)==len(windows), f'{layer} missing or extra windows')
        check(gap(windows)>=.149, f'{layer} spacing')
        if layer.endswith('Mask'):
            masks.append(unary_union(windows))
    via_gap = min(h.distance(mask) for h in barrels.values() for mask in masks)
    check(via_gap >= .099, f'Via to exposed land {via_gap:.4f} mm')
    check(not cut.intersects(unary_union(list(stencil.values())+list(rear.values()))), 'Drill in land')
    for i,(side,pads) in enumerate([('F',stencil),('B',rear)]):
        for ref, area in pads.items():
            check(copper[i].buffer(.001).covers(area), f'Incomplete copper at {ref}')
        silk = side+'_Silkscreen'
        strokes = [obj.aperture.diameter for obj in plots[silk] if isinstance(obj,(go.Line,go.Arc))]
        clear = [replace(o,polarity_dark=True) for o in plots[silk] if not o.polarity_dark]
        check(clear==plots[side+'_Mask'], f'{side} unexpected negative artwork')
        ink_parts = []
        for obj in plots[silk]:
            if obj.polarity_dark:
                check(isinstance(obj, (go.Line,go.Arc)), 'Expected line or arc in legend')
                pieces = obj.approximate(max_error=.00003) if isinstance(obj,go.Arc) else [obj]
                path = LineString([(obj.x1,obj.y1), *((s.x2,s.y2) for s in pieces)])
                ink_parts.append(path.buffer(obj.aperture.diameter/2,quad_segs=24))
        ink = unary_union(ink_parts)
        ink_mask = ink.distance(masks[i])
        ink_edge = ink.distance(sector.boundary)
        check(strokes and min(strokes)>=.149, f'{side} thin legend')
        check(ink_mask>=.149 and sector.contains(ink) and ink_edge>=.149,
              f'{side} legend gap to mask {ink_mask:.4f} mm, edge {ink_edge:.4f} mm')
        print(f'{side} legend stroke ≥ {min(strokes):.3f} mm, mask clearance {ink_mask:.3f} mm, '
              f'profile clearance {ink_edge:.3f} mm.')
    # Drill both foils first. Only plated holes join the two layers.
    islands = [list(get_parts(foil.difference(cut))) for foil in copper]
    trees = [STRtree(parts) for parts in islands]
    graph = defaultdict(set)
    labels = defaultdict(set)
    pins = {}
    for k, hole in barrels.items():
        ids = []
        for side, tree in enumerate(trees):
            matches = tree.query(hole.buffer(.002), predicate='intersects')
            check(len(matches) == 1, f'{k} does not touch exactly one island on side {side}')
            annulus = .15
            check(copper[side].covers(hole.buffer(annulus-.001)), f'{k} insufficient annulus')
            ids.append((side, int(matches[0])))
        a,b = ids
        graph[a].add(b)
        graph[b].add(a)
        labels[a].add(plated[k][2])
        pins[k] = a
    for k, (area, net) in lands.items():
        side = int(k.startswith('J'))
        hits = trees[side].query(area.centroid, predicate='intersects')
        check(len(hits) == 1, f'Open pad {k}')
        pins[k] = (side, int(hits[0]))
        labels[pins[k]].add(net)
    seen = {}
    for side, pieces in enumerate(islands):
        for i in range(len(pieces)):
            node = (side, i)
            if node in seen:
                continue
            stack, nets, group = [node], set(), set()
            while stack:
                cur = stack.pop()
                if cur not in group:
                    group.add(cur)
                    nets.update(labels[cur])
                    stack.extend(graph[cur])
            check(len(nets) == 1, f'Floating copper or short at {node}, nets {nets}')
            net = next(iter(nets))
            check(net not in seen.values(), f'Open on {net}')
            seen.update(dict.fromkeys(group, net))

    def net(pin):
        return seen[pins[pin]]
    check(len(set(seen.values()))==17, 'Net count')
    for j in ('J1','J2'):
        check(net(j+'.1')=='/VIN' and net(j+'.2')=='/GND', f'{j} rear polarity')
    for n in range(1,6):
        chain = ['J1.1']+[f'D{j}.{pin}' for j in (3*n,3*n-1,3*n-2) for pin in (2,1)]
        chain += [f'R{n}.1', f'R{n}.2', 'J1.2']
        check(all(net(a)==net(b) for a,b in zip(chain[::2],chain[1::2])),f'Incorrect string {n}')
    copper_gap = min(a.distance(b) for side,pieces in enumerate(islands)
                     for (i,a),(j,b) in combinations(enumerate(pieces),2)
                     if seen[(side,i)]!=seen[(side,j)])
    check(copper_gap >= .126, f'Copper spacing {copper_gap:.4f} mm')
    print('40 front SMT lands matched to mask and paste. Four rear wire pads with mask only.')
    print('Nine tented vias, two M3 clearance holes and three tooling holes.')
    print(f'Minimum copper gaps in mm. Other net {copper_gap:.3f}, profile {edge:.3f}, NPTH {np_gap:.5f}.')
    print(f'Minimum drill gaps in mm. Bore to bore {hole_gap:.3f}, bore to profile {edge_bore:.3f}, '
          f'via bore to mask opening {via_gap:.3f}.')
    print('17 nets and five series strings. Zero opens, shorts or floating islands assuming conductive barrels.')
    for path in (PCB, FAB/'Gerbers.zip', FAB/'BOM.csv', FAB/'CPL.csv'):
        print(sha256(path.read_bytes()).hexdigest(), path)


if __name__ == '__main__':
    inspect()
