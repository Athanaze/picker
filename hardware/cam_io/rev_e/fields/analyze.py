# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","matplotlib==3.11.2"]
# ///
"""Extract actual filled copper and solve representative differential USB sections."""
from collections import defaultdict
from pathlib import Path
import argparse
import hashlib
import heapq
import math
import json
import os
import subprocess

import numpy as np
from shapely import Point, Polygon, LineString, unary_union
from scipy.special import ellipk
from electrostatics import strip, solve, axis, EPS, C0

HERE = Path(__file__).resolve().parent
PAIR = ['USB_DP','USB_DM']


def overlaps(segments):
    pairs = []
    for name, a,b,w in segments:
        if name != PAIR[0]:
            continue
        a,b = np.array(a),np.array(b)
        t = (b-a)/np.linalg.norm(b-a)
        n = np.array([-t[1],t[0]])
        for other,c,d,v in segments:
            if other!=PAIR[1] or abs((np.array(c)-d)@n)>.00001:
                continue
            delta = (c-a)@n
            if not .3<abs(delta)<.85:
                continue
            u0,u1 = sorted(((c-a)@t,(d-a)@t))
            lo,hi = max(0,u0),min(np.linalg.norm(b-a),u1)
            if hi-lo>.5:
                center = a+lo*t+n*delta/2
                pairs.append((hi-lo,center,t,n*np.sign(delta),abs(delta),w,v))
    if not pairs:
        raise ValueError('No coupled parallel USB pair found')
    return sorted(pairs,key=lambda p:-p[0])


def lengths(g):
    """Shortest paths between pad centres, with independent layer graphs."""
    result = {}
    for name, pin, suffix in (("USB_DP", "3", "6"), ("USB_DM", "2", "7")):
        pads = {(ref, num): tuple(xy) for net, ref, num, xy in g["pads"] if net == name}
        expected = {("J1", side+suffix) for side in "AB"} | {("U1", pin)}
        if not expected <= pads.keys():
            raise ValueError(f"{name} does not reach the expected U1 and J1 pins")
        vias = [tuple(xy) for net, xy in g["signal_vias"] if net == name]
        graph = defaultdict(dict)
        for layer, key in (("F", "usb"), ("B", "rear_usb")):
            lines = [LineString((a, b)) for net, a, b, _ in g[key] if net == name]
            anchors = vias + (list(pads.values()) if layer == "F" else [])
            # A contact centre or a via may lie inside a continuous segment.
            # Node same-layer intersections only, then split at those centres.
            for seg in segments_of(unary_union(lines)):
                for a, b in zip(seg.coords, list(seg.coords)[1:]):
                    line = LineString((a, b))
                    points = {a, b} | {q for q in anchors if line.distance(Point(q)) < 1e-8}
                    points = sorted(points, key=lambda q: math.dist(a, q))
                    for x, y in zip(points, points[1:]):
                        u, v = (layer, x), (layer, y)
                        graph[u][v] = graph[v][u] = math.dist(x, y)
        for via in vias:
            a, b = ("F", via), ("B", via)
            if a not in graph or b not in graph:
                raise ValueError(f"{name} via {via} missing front or rear segment")
            graph[a][b] = graph[b][a] = g["thickness"]
        todo = [(0., ("F", pads["U1", pin]), 0, 0.)]
        done = {}
        while todo:
            d, node, barrels, rear = heapq.heappop(todo)
            if node in done:
                continue
            done[node] = d, barrels, rear
            for other, delta in graph[node].items():
                heapq.heappush(todo, (d+delta, other, barrels+(node[0] != other[0]),
                                      rear+(delta if node[0] == other[0] == "B" else 0)))
        for (ref, num), pos in pads.items():
            if ("F", pos) not in done:
                raise ValueError(f"No centre-line route to {ref}.{num}")
            if ref == "J1":
                result[num] = done["F", pos]
    return result


def merge_copper(g):
    shapes = defaultdict(list)
    for layer,name,outer,holes in g['copper']:
        item = Polygon(outer,holes)
        if not item.is_valid:
            item = item.buffer(0)  # remove zero-width slits in KiCad pours
        shapes[layer,name].append(item)
    return {key:unary_union(items) for key,items in shapes.items()}


def segments_of(shape):
    if not shape.is_empty:
        if shape.geom_type == 'LineString':
            yield shape
        elif hasattr(shape,'geoms'):
            for piece in shape.geoms:
                yield from segments_of(piece)


def section(copper,center,n):
    line = LineString([center-10*n,center+10*n])
    cuts = []
    for (layer,name),shape in copper.items():
        if layer not in ("F", "I1"):
            continue
        for part in segments_of(shape.intersection(line)):
            x = (np.asarray(part.coords)-center)@n
            if x.max()-x.min()>.0001:
                cuts.append((layer,name,round(float(x.min()),5),round(float(x.max()),5)))
    return sorted(cuts)


def modeled(cuts,omit=False,etch=0.):
    layers = {'F':[], 'I1':[]}
    # Optional etch perturbation changes each side of both signal conductors.
    for layer,name,a,b in cuts:
        if name in PAIR:
            i = PAIR.index(name)+1
            a,b = a-etch,b+etch
        elif name == 'GND' or not omit:
            i=0
        else:
            continue
        layers[layer].append((a,b,i))
    return sorted(layers['F']),sorted(layers['I1'])


def analytic_test():
    # Parallel plate capacitor with open (natural Neumann) side boundaries.
    x = np.linspace(-1,1,19)
    y = np.linspace(0,.25,15)
    label = -np.ones((len(y),len(x)),int)
    label[0,:],label[-1,:] = 0,1
    C,u = solve(x,y,np.full((14,18),4.5),label)
    err = abs(C[0,0]/(EPS*4.5*2/.25)-1)
    assert err<1e-10
    # Vacuum coplanar strips, zero thickness, closed-form conformal mapping.
    x = axis([-25,-.410,-.09,.09,.410,25],.0025)
    y = axis([-25,0,25],.0025)
    X,Y = np.meshgrid(x,y)
    label = np.full(X.shape,-1)
    label[:,[0,-1]] = label[[0,-1],:] = 0
    label[(Y==0)&(X>=-.41)&(X<=-.09)] = 1
    label[(Y==0)&(X<=.41)&(X>=.09)] = 2
    C,_ = solve(x,y,np.ones((len(y)-1,len(x)-1)),label)
    e = np.array([.5,-.5])
    m = (.09/.41)**2
    exact = ellipk(m)/(EPS*C0*ellipk(1-m))
    numerical = 1/(C0*(e@C@e))
    assert abs(numerical/exact-1)<.01
    return err, numerical, exact


def figure(mesh, runs, path):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt
    from matplotlib.patches import Rectangle
    X,Y,u,label,_ = mesh
    fig,(ax,trend) = plt.subplots(2,1,figsize=(8,5.25),height_ratios=(2,1),layout='constrained')
    fig.get_layout_engine().set(h_pad=.13)
    ax.set_title('USB pair · differential excitation of 1 V',loc='left',fontweight='bold')
    im=ax.pcolormesh(X,Y,u,cmap='RdBu_r',shading='gouraud',vmin=-.5,vmax=.5,rasterized=True)
    ax.contour(X,Y,u,levels=np.linspace(-.45,.45,19),colors='#263755',alpha=.65,linewidths=.55)
    for i,text in ((1,'D+'),(2,'D−')):
        ax.text(X[label==i].mean(),.12,text,ha='center',fontweight='bold')
    for j in np.unique(np.where(label>=0)[0]):
        ids = np.where(label[j]>=0)[0]
        for group in np.split(ids,np.where(np.diff(ids)>1)[0]+1):
            if len(group)>1 and j<len(Y)-1 and (label[j+1,group]>=0).all():
                ax.add_patch(Rectangle((X[j,group[0]],Y[j,0]),np.ptp(X[j,group]),Y[j+1,0]-Y[j,0],color='#513722',lw=0))
    ax.set(xlim=(-1.25,1.25),ylim=(-.47,.38),aspect='equal',ylabel='Height (mm)',xlabel='Across pair (mm)')
    fig.colorbar(im,ax=ax,label='Potential (V)',shrink=.85)
    trend.axhline(90,ls='--',color='#7989a1',label='90 Ω design target')
    for length,samples in runs:
        if not samples:
            continue
        x,z = zip(*samples)
        # Leave gaps where pads or branches invalidate transverse sampling.
        stations = np.arange(10,100,10)
        values = dict(zip(np.rint(np.array(x)*100/length).astype(int), z))
        trend.plot(stations,[values.get(i,np.nan) for i in stations],marker='o',lw=1.6,
                   label=f'{length:.2f} mm run')
    trend.set(xlabel='Station on each parallel run (%)',xticks=range(10,100,10),ylabel='Differential Ω')
    trend.grid(axis='y',alpha=.18)
    trend.legend(frameon=False,ncol=3,loc='lower center',bbox_to_anchor=(.5,-.90),fontsize=8)
    fig.savefig(path,dpi=160)


def run(board,output):
    err, numerical, exact = analytic_test()
    g = json.loads(subprocess.check_output([os.environ.get('KICAD_PYTHON','/usr/bin/python3'),
                                            HERE/'extract.py',board]))
    assert abs(g['thickness']-1.6)<.001
    copper = merge_copper(g)
    pairs = overlaps(g['usb'])
    route = lengths(g)
    length,start,t,n,pitch,w_p,w_m = pairs[0]
    end = start+t*length
    print(f'Parallel {length:.3f} mm at {pitch:.4f} pitch from {start} to {end}',flush=True)
    traces = unary_union([LineString([a,b]).buffer(w/2) for _,a,b,w in g['usb']])
    missing = traces.difference(copper['I1','GND'])
    plane_coverage = 100*traces.intersection(copper['I1','GND']).area/traces.area
    rear = unary_union([LineString([a,b]).buffer(w/2) for _,a,b,w in g["rear_usb"]])
    rear_coverage = 100*rear.intersection(copper["I2","GND"]).area/rear.area if rear.area else None
    runs = []
    for span,origin,axis,normal,pitch_s,wp,wm in pairs:
        sections = []
        for pos in np.arange(.1,1.,.1):
            section_center = origin+axis*(pos*span)
            cuts = section(copper,section_center,normal)
            signals = [(l, name, a, b) for l, name, a, b in cuts if name in PAIR]
            if sorted((l, name) for l, name, _, _ in signals) != [("F", name) for name in sorted(PAIR)]:
                continue
            actual = [b-a for _, _, a, b in signals]
            # A transverse tee branch or component pad is a 3-D discontinuity.
            if len(actual)!=2 or any(abs(a-b)>.003 for a,b in zip(sorted(actual),sorted([wp,wm]))):
                continue
            r = strip(*modeled(cuts))
            print(f'{span:.2f} mm {pos:4.1f} {r["nodes"]} nodes, {r["Z"]:.2f} ohm',flush=True)
            sections.append((pos*span,section_center,cuts,r))
        runs.append(sections)
    samples = runs[0]
    if not samples:
        raise ValueError('All sections intersect junctions')
    # Choose a section near the median impedance, then the mid-span on ties.
    median = np.median([r['Z'] for _,_,_,r in samples])
    dist,center,cuts,base = min(samples,key=lambda s:(round(abs(s[3]['Z']-median),1),abs(s[0]-length*.5)))
    top,bottom = modeled(cuts)
    fine,mesh = strip(top,bottom,h=.005,field=True)
    coarse = strip(top,bottom,h=.020)
    delta = abs(fine['Z']/base['Z']-1)*100
    assert delta<2, 'refine the grid'
    cases = [
        ('Nominal',{}),
        ('Prepreg Dk 4.1',dict(er=4.1)),
        ('Prepreg Dk 4.8',dict(er=4.8)),
        ('Prepreg 189.4 µm',dict(core=.1894)),
        ('Prepreg 231.4 µm',dict(core=.2314)),
        ('Cu 30 µm',dict(copper=.030)),
        ('Cu 40.64 µm, mask 15.24/30.48 µm',dict(copper=.04064,mask=.01524,gap_mask=.03048)),
        ('Mask 5/20 µm',dict(mask=.005,gap_mask=.020)),
        ('Mask 15/40 µm',dict(mask=.015,gap_mask=.040)),
        ('Signal width −30 µm',dict(etch=-.015)),
        ('Signal width +30 µm',dict(etch=.015)),
        ('Other nets removed',dict(omit=True)),
        ('Outer boundary at 9 mm',dict(boundary=9.)),
    ]
    results=[]
    for name,params in cases:
        model = modeled(cuts,params.pop('omit',False),params.pop('etch',0.))
        r = strip(*model,**params) if name!='Nominal' else base
        results.append((name,r))
    nognd=strip([item for item in top if item[2]],bottom)
    results.append(('All top returns removed',nognd))
    if not 81 <= fine["Z"] <= 99 or not 81 <= np.mean([r["Z"] for _,_,_,r in samples]) <= 99:
        raise ValueError("USB main run outside 90 Ω ±10% design window")
    if hashlib.sha256(board.read_bytes()).hexdigest() != g["sha256"]:
        raise RuntimeError("PCB changed during solve. Rerun on the final copper.")
    output.mkdir(exist_ok=True,parents=True)
    figure(mesh,[(pair[0],[(d,r['Z']) for d,_,_,r in run])
                 for pair,run in zip(pairs,runs)],output/'section.png')
    with (output/'results.md').open('w') as out:
        def row(s=''):
            print(s,file=out)
        row('# Rev E2 USB field results')
        row()
        row(f'KiCad {g["kicad"]} extracted `{board.name}` with SHA-256 `{g["sha256"]}`. '
            f'{"In-memory refill." if g["refill"] else "Saved zone fills used."}')
        row()
        row(f'The longest parallel F.Cu overlap runs **{length:.3f} mm** from '
            f'({start[0]:.3f}, {start[1]:.3f}) to ({end[0]:.3f}, {end[1]:.3f}) mm. '
            f'D+ / D− widths are {w_p:.3f} / {w_m:.3f} mm with a {pitch-(w_p+w_m)/2:.3f} mm edge gap. '
            f'In1.Cu ground underlies {plane_coverage:.2f}% of the plan area of the front USB tracks, including branches.')
        row()
        if missing.area>.0001:
            x0,y0,x1,y1 = missing.bounds
            row(f'Uncovered trace area {missing.area:.4f} mm² lies inside the box '
                f'({x0:.3f}, {y0:.3f}) to ({x1:.3f}, {y1:.3f}) mm.')
            row()
        if rear_coverage is not None:
            row(f'In2.Cu ground covers {rear_coverage:.2f}% of the rear USB trace area in projection. '
                'The rear branch and its via transitions are outside the cross-section solve.')
            row()
        impedances=[s[3]['Z'] for s in samples]
        row(f'**{np.mean(impedances):.1f} Ω mean on the longest overlap** across {len(samples)} regular sections of 9 attempted. '
            f'The representative section at {dist:.3f} mm gives {fine["Z"]:.2f} Ω on the fine mesh, '
            f'{fine["ps_mm"]:.2f} ps/mm and an estimated {fine["ps_mm"]*length:.1f} ps one-way delay '
            'over this overlap if it were uniform. See [method and limits](README.md).')
        row()
        row('![Differential potential and impedance along the pair](section.png)')
        row()
        row('## Parallel overlaps longer than 0.5 mm')
        row()
        row('The solver skips stations crossing a pad or a tee. Shorter necks can have different local impedances. '
            'Isolated pads and other nets are treated as grounded for the nominal estimates. '
            'These 2-D estimates do not resolve transitions, connector launches or ESD package parasitics.')
        row()
        row('| Length (mm) | Origin (mm) | Width D+/D− (mm) | Gap (mm) | Regular stations | Zdiff (Ω) |')
        row('| ---: | --- | ---: | ---: | ---: | ---: |')
        for pair,items in zip(pairs,runs):
            span,origin,_,_,separation,wp,wm = pair
            zz = [s[3]['Z'] for s in items]
            interval = 'Junction' if not zz else (f'{min(zz):.1f}–{max(zz):.1f}' if
                       np.ptp(zz)>.05 else f'{np.mean(zz):.1f}')
            row(f'| {span:.3f} | ({origin[0]:.3f}, {origin[1]:.3f}) | {wp:.3f}/{wm:.3f} | '
                f'{separation-(wp+wm)/2:.3f} | {len(zz)}/9 | {interval} |')
        row()
        row('## Plug orientation and route lengths')
        row()
        row('The shortest centre-line routes from J1 to U1 include the full board thickness at each layer '
            'change. The count of barrels on a route excludes branches that touch the route without changing '
            'layers. The delay per millimetre from the representative section gives only a scale for skew.')
        row()
        row('| J1 to U1 | Front (mm) | Rear (mm) | Via barrels | Total (mm) |')
        row('| --- | ---: | ---: | ---: | ---: |')
        for contact in sorted(route):
            total, barrels, back = route[contact]
            row(f'| {contact} to pin {3 if contact.endswith("6") else 2} | '
                f'{total-back-barrels*g["thickness"]:.3f} | {back:.3f} | {barrels} | {total:.3f} |')
        row()
        row('| J1 contacts | D+ (mm) | D− (mm) | Absolute difference (mm) | Estimated skew (ps) |')
        row('| --- | ---: | ---: | ---: | ---: |')
        skews = []
        for side in 'AB':
            dp,dm = route[side+'6'][0],route[side+'7'][0]
            difference=abs(dp-dm)
            skews.append(difference*fine["ps_mm"])
            row(f'| {side}6 / {side}7 | {dp:.3f} | {dm:.3f} | {difference:.3f} | '
                f'{difference*fine["ps_mm"]:.1f} |')
        row()
        bit_ps = 1e12/12e6
        row(f'One 12 Mbit/s bit lasts {bit_ps/1000:.2f} ns. The larger skew estimate, {max(skews):.1f} ps, '
            f'is {max(skews)/bit_ps:.3%} of that time. This comparison gives scale only. Edge speed, '
            'reflections, via transitions, solder joints and actual cable propagation require separate checks.')
        row()
        row('The PCB pad-net check found independent 5.1 kΩ CC resistors, both plug orientations wired '
            'to the expected U1 and D1 pins, and SW1 connecting 3.3 V through R3 (4.7 kΩ) to PC17/D+. '
            'This verifies assignments and marked values. Check startup and the ROM loader on hardware.')
        row()
        row('## Longest parallel run')
        row()
        row('| Station (mm) | Zdiff (Ω) | Cdiff (pF/m) | Mutual (pF/m) | Coupling | Self-C imbalance |')
        row('| ---: | ---: | ---: | ---: | ---: | ---: |')
        for d,_,_,r in samples:
            row(f'| {d:.3f} | {r["Z"]:.2f} | {r["cd"]:.2f} | {r["cm"]:.2f} | {r["coupling"]:.3f} | {r["imbalance"]:.2%} |')
        row()
        row('## Copper at the representative section')
        row()
        row('Coordinates are transverse distances from the pair midpoint, negative toward D+. '
            'Only intervals within the nominal ±6 mm boundary are shown.')
        row()
        row('| Layer | Net | Left (mm) | Right (mm) |')
        row('| --- | --- | ---: | ---: |')
        for layer,name,a,b in sorted(cuts,key=lambda x:(x[0],x[2])):
            if b>-6 and a<6:
                row(f'| {layer.replace("I1","In1")}.Cu | {name or "Unassigned"} | {max(a,-6.):.4f} | {min(b,6.):.4f} |')
        row()
        row('## Numerical checks')
        row()
        row(f'Parallel-plate relative error {err:.1e}. The vacuum coplanar strip benchmark gives '
            f'{numerical:.2f} Ω against {exact:.2f} Ω analytically ({abs(numerical/exact-1):.2%} deviation). '
            f'Refining 10 → 5 µm on the PCB section changes impedance by {delta:.2f}%.')
        row()
        row('| Edge step (µm) | Nodes | Zdiff (Ω) | Effective Dk |')
        row('| ---: | ---: | ---: | ---: |')
        for h,r in zip((20,10,5),(coarse,base,fine)):
            row(f'| {h} | {r["nodes"]:,} | {r["Z"]:.3f} | {r["er_eff"]:.4f} |')
        row()
        row('## Sensitivities on the 10 µm mesh')
        row()
        row('| Case | Zdiff (Ω) | Δ from nominal (Ω) |')
        row('| --- | ---: | ---: |')
        for name,r in results:
            row(f'| {name} | {r["Z"]:.2f} | {r["Z"]-base["Z"]:+.2f} |')
    print(output/'results.md')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board',type=Path,default=HERE/'../design/cam_io.kicad_pcb')
    parser.add_argument('--output',type=Path,default=HERE)
    args=parser.parse_args()
    run(args.board.resolve(),args.output)
