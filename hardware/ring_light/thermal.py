# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","pyamg==5.4.1","shapely==2.2.0","gerbonara==1.6.3"]
# ///
"""Two-sheet finite-volume check of the actual ring artwork. Run from the ring directory."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
sys.dont_write_bytecode = True

import numpy as np
import scipy.sparse as sp
import shapely as shp
import pyamg

import analyze as light
import check_artwork as art

PITCHES = (.15, .10)
COOLING = ((10, 10), (5, 5), (2, 10))
LOADS = ((12., light.R, 0.), (12.6, light.R_LOW, light.LOW))
CU, FR4 = 390., .30
CORE, FOIL = .00151, .000035


def mesh(pitch):
    data = art.archive()
    drills = shp.unary_union(data['PTH'] + data['NPTH'])
    profile = art.profile(data['Edge_Cuts'])
    expected = light.AREA * 1e6 / light.SEGMENTS
    art.check(abs(profile.area-expected)<.15, 'Segment area')
    a,b,c,d = profile.bounds
    x = np.arange(a+pitch/2, c, pitch)
    y = np.arange(b+pitch/2, d, pitch)
    valid = shp.contains_xy(profile, x, y[:,None])
    def cells(poly):
        a,b,c,d = poly.bounds
        sl = (slice(*y.searchsorted([b,d])), slice(*x.searchsorted([a,c])))
        return sl, shp.contains_xy(poly, x[sl[1]], y[sl[0], None])
    for bore in shp.get_parts(drills):
        sl, inside = cells(bore)
        valid[sl][inside] = False
    count = int(valid.sum())
    area = profile.difference(drills).area
    art.check(abs(count*pitch**2/area - 1)<.002, 'Discretised area')
    ids = np.full(valid.shape, -1, dtype=np.int32)
    ids[valid] = np.arange(count)

    # Every disconnected copper island receives its own label on each face.
    labels = np.zeros((2,*valid.shape), dtype=np.int16)
    for side, key in enumerate(('F_Cu','B_Cu')):
        sheet = shp.unary_union([art.plotted(p) for obj in data[key] for p in obj.to_primitives()])
        for n, poly in enumerate(shp.get_parts(sheet.difference(drills)), 1):
            sl, inside = cells(poly)
            labels[side][sl][inside] = n

    pads = {}
    for name, (area, _) in art.design()[0].items():
        if not name.startswith(('D','R')):
            continue
        sl, inside = cells(area)
        pixels = ids[sl][inside]
        art.check(pixels.size > 0 and min(pixels) >= 0 and labels[0][sl][inside].all(), name)
        pads[name] = pixels
    art.check(len(pads) == 2*(light.PER_BOARD+light.STRINGS), 'Loaded pad count')
    # Vertical links through laminate and assumed copper barrels on drilled walls.
    vertical = np.full(count, FR4 * (pitch*.001)**2 / CORE)
    for bore in data['PTH']:
        sl, inside = cells(bore.buffer(.22))
        rim = inside & valid[sl] & (labels[0][sl]>0) & (labels[1][sl]>0)
        art.check(rim.any(), 'Unresolved plated wall')
        vertical[ids[sl][rim]] += CU * 18e-6 * bore.length * .001 / CORE / rim.sum()

    first = np.arange(count, dtype=np.int32)
    rows, cols, conductance = [first], [first+count], [vertical]
    for axis in (0,1):
        other = np.roll(ids,-1,axis)
        linked = valid & (other >= 0)
        np.swapaxes(linked, 0, axis)[-1] = False  # no wraparound at outer edge
        for side, foil in enumerate(labels):
            joined = (foil > 0) & (foil == np.roll(foil,-1,axis))
            rows.append(ids[linked] + side*count)
            cols.append(other[linked] + side*count)
            conductance.append(FR4 * CORE/2 + CU * FOIL * joined[linked])
    i,j,k = map(np.concatenate, (rows, cols, conductance))
    edges = sp.csr_matrix((k, (i,j)), shape=(2*count, 2*count))
    edges = edges + edges.T
    matrix = sp.diags(np.asarray(edges.sum(axis=1)).ravel(), format='csr') - edges
    art.check(np.max(abs(matrix @ np.ones(2*count))) < 1e-12, 'Uniform field energy imbalance')
    return matrix, pads


def solve(pitch):
    base, pads = mesh(pitch)
    nodes = base.shape[0]
    print(f'{pitch:g} mm grid, {nodes} nodes', flush=True)
    results = {}
    for front, rear in COOLING:
        cooling = np.repeat([front,rear], nodes//2) * (pitch*.001)**2
        matrix = base + sp.diags(cooling, format='csr')
        solver = pyamg.ruge_stuben_solver(matrix, max_coarse=50)
        for volts, resistance, shift in LOADS:
            current, resistor, _ = light.solve(volts, resistance, shift)
            power = current*volts*light.STRINGS
            led = (current*volts-resistor)/light.SERIES
            rhs = np.zeros(nodes)
            for name, indices in pads.items():
                watts = led if name.startswith('D') else resistor
                rhs[indices] += watts / (2*indices.size)
            art.check(abs(rhs.sum()-power) < 1e-9, 'Power budget')
            rise = solver.solve(rhs, tol=1e-8, maxiter=120, accel='cg')
            residual = np.linalg.norm(matrix @ rise - rhs) / np.linalg.norm(rhs)
            balance = abs(cooling @ rise - power) / power
            art.check(rise.min()>0 and residual<1e-6 and balance<1e-6, 'Failed thermal balance')
            def hottest(prefix):
                return light.ROOM + max(rise[p].mean() for name,p in pads.items() if name.startswith(prefix))
            result = (hottest('D'), hottest('R'), light.ROOM+rise.max(), power, residual, balance)
            results[front,rear,volts] = result
            print(front, rear, volts, *(f'{v:.5g}' for v in result),flush=True)
        del solver
    return nodes,results


def report(solutions):
    (n1, low), (n2, fine) = solutions
    delta = np.max(np.abs([np.subtract(low[k][:3], fine[k][:3]) for k in fine]), axis=0)
    art.check(max(delta) < 2, 'Review mesh sensitivity')
    residual = max(v[-2] for _, cases in solutions for v in cases.values())
    balance = max(v[-1] for _, cases in solutions for v in cases.values())
    rows = [f"""# Local temperatures on the FR-4 ring

**Keep both faces ventilated.** A two-layer FR-4 prototype looks plausible at the typical load with open airflow. The high-power stress with weak cooling requires a thermal test before continuous use. Temperatures below describe copper and board surfaces, leaving the LED junction and resistor film unqualified.

The model assumes 30 °C air around the ring. Each pair of coefficients describes front and rear heat loss in W/(m²·K), including convection and radiation. A front coefficient of 2 represents restricted cooling under a cover. All coefficients are scenarios. Check the actual mount and diffuser after thermal soak.

| Front / rear | Load | Board W | Ring W | Hottest LED pad °C | Hottest resistor pad °C | Peak sheet °C |
|---|---|---:|---:|---:|---:|---:|"""]
    for (top, bottom, volts), (led, res, peak, watts, _, _) in fine.items():
        name = 'Typical' if volts == 12 else 'High'
        rows.append(f'| {top} / {bottom} | {name} | {watts:.3f} | {light.SEGMENTS*watts:.2f} | {led:.1f} | {res:.1f} | {peak:.1f} |')
    rows.append(f"""
Each pad column shows the highest mean over an individual solder land. The peak column includes both faces. Keep LED local ambient below 85 °C, establish junction margin to 110 °C separately and check resistor derating when its ambient exceeds 70 °C. See the [electrical assumptions and component data](performance.md).

## Calculation

The model uses the [plotted outline, copper and drills](fabrication/Gerbers.zip) of one {light.SPAN:.2f}° segment cut between radii 75 and 95 mm. Five identical boards share the load equally and exchange no heat across their gaps.

The model represents each board with two sheets. Each square cell conducts laterally through half the 1.51 mm FR-4 core plus 35 µm copper where neighbouring cells share a copper island. Conductivities are 0.30 and 390 W/(m·K). Through-board conductance is core conductivity times cell area divided by thickness. Plated holes add an assumed 18 µm copper wall over the core thickness, distributed around each bore. Edges and hole walls lose no heat to air.

Each of five [branches per board](analyze.py) uses its calculated current. LED heat is I × Vf per device and resistor heat is I²R. All input power becomes heat, split equally between the two lands of each part. This omits optical escape, detailed package paths, nearby heat sources, wire conduction and local thermal feedback. The higher load uses a fixed adverse voltage shift. No heat sink or metal backing is credited.

## Checks

The {PITCHES[0]} and {PITCHES[1]} mm grids contain {n1:,} and {n2:,} nodes. Refinement changed the hottest LED pad by at most {delta[0]:.2f} °C, the hottest resistor pad by {delta[1]:.2f} °C and the peak sheet by {delta[2]:.2f} °C across the six cases. Results above use the finer grid. The largest relative solver residual was {residual:.1e}. The largest relative difference between input and rejected heat was {balance:.1e}. Both checks require errors below 10⁻⁶. These checks do not bound material or airflow uncertainty.

Run `uv run thermal.py` from the ring directory. The console shows front and rear coefficients, supply, three temperatures, board power, residual and heat error. Use `uv run thermal.py --write` to refresh the table after review.

Gerber ZIP SHA-256 `{sha256((art.FAB / 'Gerbers.zip').read_bytes()).hexdigest()}`""")
    return '\n'.join(rows) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    art.inspect()
    result = report([solve(p) for p in PITCHES])
    target = Path(__file__).with_name('thermal.md')
    if args.write:
        target.write_text(result, encoding='utf-8')
    elif target.read_text(encoding='utf-8') != result:
        raise SystemExit('Stale thermal report')
    print('Checked both ring grids and all six load and cooling scenarios.')
