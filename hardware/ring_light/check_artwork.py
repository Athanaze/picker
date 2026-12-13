"""Read the final ring plots, match drills and lands, and reconstruct all 24 strings."""
from collections import Counter, defaultdict
from hashlib import sha256
from math import cos, sin, radians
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
    arcs = plots['Edge_Cuts']
    check(all(isinstance(o, go.Arc) and o.center == (95, 95) and o.clockwise and o.polarity_dark
              and o.aperture.diameter == .1 for o in arcs), 'Profile centre, direction or stroke')
    check(Counter((o.x1, o.y1, o.x2, o.y2) for o in arcs)
          == Counter((95+r, 95, 95-r, 95) for r in (-95, -75, 75, 95)), 'Incomplete annulus')
    return plots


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
            w, h = find(pad, 'size')[1:]
            if pad[2] == 'smd':
                check(pad[3] == 'rect', key)
                area = rotate(box(px-w/2, py-h/2, px+w/2, py+h/2), turn[0] if turn else 0)
                lands[key] = (area, find(pad, 'net')[1])
            else:
                check(pad[3] == 'circle' and w == h, key)
                d = find(pad, 'drill')[1]
                if pad[2] == 'np_thru_hole':
                    bare[key] = (Point(px, py), d)
                else:
                    check(pad[2] == 'thru_hole' and (w, d) == (5.5, 4.), key)
                    plated[key] = (Point(px, py), d, find(pad, 'net')[1])
    for i, via in enumerate(findall(board, 'via')):
        _, x, y = find(via, 'at')
        check(find(via, 'drill')[1] == .3 and find(via, 'net')[1] == '/GND', 'Via net or drill')
        plated[f'V{i}'] = (Point(x-x0, y0-y), .3, '/GND')
    check(len(lands) == 192 and len(plated) == 26, 'Land or via count')
    check(Counter(d for _, d in bare.values()) == {1.152: 3, 3.2: 4}, 'Tooling or M3 holes')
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


def inspect():
    plots = archive()
    lands, plated, bare = design()
    barrels = match_holes(plots['PTH'], plated)
    holes = match_holes(plots['NPTH'], bare)
    cut = unary_union([*barrels.values(), *holes.values()])
    def shapes(k):
        return [plotted(p) for obj in plots[k] for p in obj.to_primitives()]
    copper = [unary_union(shapes(k)) for k in ('F_Cu', 'B_Cu')]
    centre = Point(95, 95)
    edge = min(min(foil.distance(centre)-75, 95-foil.hausdorff_distance(centre)) for foil in copper)
    check(edge >= .299, f'Copper at board edge, gap {edge:g} mm')
    np_gap = min(h.distance(sheet) for h in holes.values() for sheet in copper)
    check(np_gap >= .199, f'NPTH to copper {np_gap:g} mm')
    back = {k: p.buffer(d/2+(.148 if d == 1.152 else 0), quad_segs=96) for k,(p,d) in bare.items()}
    back.update({k: p.buffer(2.75, quad_segs=96) for k,(p,d,_) in plated.items() if d == 4})
    stencil = {k: area for k,(area,_) in lands.items()}
    masks = []
    for layer, expected in [('F_Paste', stencil), ('F_Mask', back | stencil), ('B_Mask', back)]:
        windows = shapes(layer)
        index = STRtree(windows)
        seen = set()
        for ref, area in expected.items():
            i = index.nearest(area.centroid)
            check(windows[i].hausdorff_distance(area) < .001 and abs(windows[i].area-area.area) < .002,
                  f'{layer} size or position at {ref}')
            seen.add(i)
        check(len(seen) == len(expected) == len(windows), f'{layer} missing or extra windows')
        if layer.endswith('Mask'):
            masks.append(unary_union(windows))
    via_gap = min(h.distance(mask) for k,h in barrels.items() if k.startswith('V') for mask in masks)
    check(via_gap > 0, 'Via intersects mask opening')
    check(not cut.intersects(unary_union(list(stencil.values()))), 'Drill in paste')
    front = copper[0].buffer(.001)
    for ref, area in stencil.items():
        check(front.covers(area), f'Incomplete copper at {ref}')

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
            annulus = .20 if k.startswith('J') else .15
            check(copper[side].covers(hole.buffer(annulus-.001)), f'{k} insufficient annulus')
            ids.append((side, int(matches[0])))
        a,b = ids
        graph[a].add(b)
        graph[b].add(a)
        labels[a].add(plated[k][2])
        pins[k] = a
    for k, (area, net) in lands.items():
        hits = trees[0].query(area.centroid, predicate='intersects')
        check(len(hits) == 1, f'Open pad {k}')
        pins[k] = (0, int(hits[0]))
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
    check(len(set(seen.values())) == 74 and net('J1.1') == '/VIN' and net('J1.2') == '/GND', 'Input nets')
    for n in range(1, 25):
        chain = ['J1.1'] + [f'D{j}.{pin}' for j in (3*n, 3*n-1, 3*n-2) for pin in (2, 1)]
        chain += [f'R{n}.1', f'R{n}.2', 'J1.2']
        check(all(net(a)==net(b) for a,b in zip(chain[::2],chain[1::2])), f'Incorrect string {n}')
    print('190 / 150 mm concentric outlines. Two copper layers. Nominal Gerber and drill geometry.')
    print('192 SMT lands on mask and paste, two connector bores, 24 tented vias, four M3 and three tooling holes.')
    print(f'Minimum clearances in mm. Edge {edge:.3f}, NPTH to copper {np_gap:.3f}, via bore to mask opening {via_gap:.3f}.')
    print('74 nets, 24 series strings. Zero opens, shorts or floating islands assuming conductive plated barrels.')
    for path in (PCB, FAB/'Gerbers.zip', FAB/'BOM.csv', FAB/'CPL.csv'):
        print(sha256(path.read_bytes()).hexdigest(), path)


if __name__ == '__main__':
    inspect()
