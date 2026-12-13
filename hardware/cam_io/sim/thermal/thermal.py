# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","matplotlib==3.11.2","pyamg==5.4.1"]
# ///
"""Steady-state screening of the two copper skins and plated barrels. See README."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
os.environ["MPLBACKEND"] = "Agg"
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
POWER = HERE.parent / "power"
PCB = HERE.parents[1] / "design/cam_io.kicad_pcb"
sys.path.insert(0, str(POWER))
import budget

# RMS A per output, both auxiliaries energized, deg C, combined h, jack loop ohms,
# impose 85% conversion efficiency as additional heat in the power stages.
CASES = {
    "first": (.25, False, 25, 10, .05, False),
    "bench": (.50, False, 25, 10, .05, False),
    "one_amp": (1., True, 40, 10, .05, False),
    "room": (1.25, True, 25, 10, .05, False),
    "both": (1.25, True, 40, 10, .05, False),
    "motion": (1.50, False, 40, 10, .05, False),
    "old_target": (1.50, True, 40, 10, .05, False),
    "warm_jack": (1.25, True, 40, 10, .10, False),
    "restricted": (1.25, True, 40, 5, .05, False),
    "low_efficiency": (1.25, True, 40, 10, .05, True),
    "stress": (2.50, True, 40, 10, .05, False),
    "combined": (1.25, True, 40, 5, .10, True),
    "light_load": (.50, True, 40, 10, .05, False),
}
# Sensitivity to unknown heat-sharing inside the SOT-23 package.
POWER_LEADS = ("both", "restricted", "old_target", "motion")
for case in POWER_LEADS:
    CASES[case+"_pins123"] = CASES[case]
REPORT = HERE / "results.json"


def hashes():
    files = [PCB, Path(__file__).resolve(), HERE / "extract.py", HERE.parent / "fields/extract.py",
             POWER / "budget.py", POWER / "copper.json", POWER / "ripple.json"]
    return {str(p.relative_to(HERE.parents[1])): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def losses(i, lights, ambient, h, jack, floor):
    ident = json.loads((POWER / "copper.json").read_text())
    if ident["sha256"] != hashes()["design/cam_io.kicad_pcb"]:
        raise ValueError("Stale DC extraction")
    total = 0
    for _ in range(50):
        vin = 11.4 - total * (.2 + jack + .015 + .030 + .010)
        total = 2 * budget.MAX * i / (.85 * vin) + .03 + lights * (1 + 2 * vin / 360)
    if vin < 8 or abs(total - (11.4-vin)/(.255+jack)) > 1e-6:
        raise ValueError("Input power balance failed")
    rip = budget.ripple(12.6, 6.3, 8e-6, 290e3)
    rms2 = i**2 + rip**2 / 12
    ic = 1.5 * (.65*.085 + .35*.040) * rms2 + .5 * 12.6 * i * 30e-9 * 510e3 + .05
    coil = .080 * rms2 + .10
    if floor:
        factor = max(1., budget.MAX * i * (1/.85 - 1) / (ic + coil))
        ic, coil = ic * factor, coil * factor
    waves = json.loads((POWER / "ripple.json").read_text())
    bulk = max(float(k.split("mohm")[0]) * .001 * (v["rms_idle"] * i / 1.5)**2
               for k, v in waves.items() if "mohm" in k)
    parts = {"J2": jack*total**2, "F1": .015*total**2, "Q1": .030*total**2,
             "C20": bulk, "U1": .323, "U2": .202}
    for n in (1, 2):
        parts.update({f"U{n+2}": ic, f"L{n}": coil, f"J{n+4}": .040*i**2,
                      f"K{n}": lights*(12.6**2/360 + .100*.5**2),
                      f"F{n+1}": lights*.30*.5**2})
    # Allocate copper heat at the endpoints of the matching DC paths.
    dc = ident["0.075"]["nets"]
    allocations = {}
    for net, row in dc.items():
        if net in ("JACK","FUSED","VIN","GND"):
            scale = (total/4.70)**2
        elif net.startswith(("SW","PAN","TILT")):
            scale = (i/2.50)**2
        else:
            scale = float(lights)
        ends = list(row["mV"])
        for pin in ends:
            allocations[pin] = allocations.get(pin, 0) + .001*row["loss_mW"]*scale/len(ends)
    return total, vin, parts, allocations


def raster(data, pitch):
    board = shp.Polygon(data["edge"])
    x0, y0, x1, y1 = board.bounds
    if not np.allclose([x1-x0,y1-y0,data["thickness"]], [98,90,1.6]):
        raise ValueError("Recheck grid and stack for this board")
    x = np.arange(x0+pitch/2, x1, pitch)
    y = np.arange(y0+pitch/2, y1, pitch)
    mask = shp.contains_xy(board, x, y[:, None])
    labels = np.zeros((2,len(y),len(x)), dtype=np.int16)
    nets = {}

    def region(poly):
        a,b,c,d = poly.bounds
        left,right = x.searchsorted([a,c])
        top,bottom = y.searchsorted([b,d])
        sl = (slice(top,bottom), slice(left,right))
        return sl, shp.contains_xy(poly, x[sl[1]], y[sl[0],None])

    for layer,net,edge,voids in data["copper"]:
        s, keep = region(shp.Polygon(edge, voids))
        a = labels[int(layer=="B")][s]
        num = nets.setdefault(net, len(nets)+1)
        if np.any(keep & (a!=0) & (a!=num)):
            raise ValueError("Overlapping copper")
        a[keep] = num
    barrels = np.zeros_like(mask,dtype=float)
    count = 0
    for (cx,cy),w,d,plated in data["holes"]:
        u, v = max(0,w-d)/2, max(0,d-w)/2
        path = shp.LineString([(cx-u,cy-v),(cx+u,cy+v)]) if u+v else shp.Point(cx,cy)
        bore = path.buffer(min(w,d)/2, quad_segs=24)
        s, inside = region(bore)
        mask[s][inside] = False
        if plated:
            count += 1
            s, ring = region(bore.buffer(.16))
            ring &= mask[s] & (labels[0][s]>0) & (labels[0][s]==labels[1][s])
            if not ring.any():
                raise ValueError(f"Unresolved plated wall at {cx},{cy}")
            barrels[s][ring] += 385 * 18e-6 * bore.length / data["thickness"] / ring.sum()
    idx = np.full(mask.shape,-1,dtype=np.int32)
    idx[mask] = np.arange(mask.sum())
    n = int(mask.sum())
    pads = {}
    for name,edge in data["pads"].items():
        s, keep = region(shp.Polygon(edge))
        pads[name] = idx[s][keep & mask[s]]
    # Lateral conductance = k * thickness for a square. A net boundary cuts
    # the copper path, leaving half of the FR-4 on each face.
    base = .30 * data["thickness"] * 1e-3 / 2
    starts, ends, weights = [], [], []
    for ax in (0,1):
        valid = mask & np.roll(mask, -1, ax)
        if ax == 0:
            valid[-1,:] = False
        else:
            valid[:,-1] = False
        for side, face in enumerate(labels):
            same = (face>0) & (face==np.roll(face,-1,ax))
            starts.append(idx[valid] + side*n)
            ends.append(np.roll(idx,-1,ax)[valid] + side*n)
            weights.append(base + same[valid]*(385*30e-6))
    starts.append(np.arange(n))
    ends.append(np.arange(n)+n)
    weights.append(.30*(pitch*1e-3)**2/(data["thickness"]*1e-3) + barrels[mask])
    row, col, g = map(np.concatenate, (starts,ends,weights))
    adj = sp.csr_matrix((g,(row,col)), shape=(2*n,2*n))
    adj = adj + adj.T
    lap = sp.diags(np.asarray(adj.sum(axis=1)).ravel()) - adj
    if abs(lap @ np.ones(2*n)).max() > 1e-12:
        raise ValueError("Uniform plate does not balance")
    return lap, mask, pads, count


def solve(data, pitch, names):
    lap, mask, pads, plated = raster(data, pitch)
    n = lap.shape[0] // 2
    case_results = {}
    fields = {}
    print(f"{pitch} mm, {2*n} nodes, {plated} plated holes", flush=True)
    for h in sorted({CASES[name][3] for name in names}):
        sink = h*(pitch*1e-3)**2
        matrix = lap + sp.eye(2*n,format='csr')*sink
        solver = pyamg.ruge_stuben_solver(matrix, max_coarse=50)
        for name in names:
            i, lights, ambient, cooling, jack, floor = CASES[name]
            if h != cooling:
                continue
            amps, vin, parts, allocations = losses(*CASES[name])
            rhs = np.zeros(2*n)
            def heat(p, wat):
                nodes = pads[p]
                if not len(nodes):
                    raise ValueError(f"Unresolved pad {p}")
                rhs[nodes] += wat / len(nodes)
            groups = {ref:[p for p in pads if p.startswith(ref+".")] for ref in parts}
            for ref,w in parts.items():
                pins = groups[ref]
                if ref in ("J2","J5","J6"):
                    pins = [ref+".1", ref+".2"]
                if ref in ("U3","U4") and name.endswith("_pins123"):
                    pins = [ref+".1",ref+".2",ref+".3"]
                if ref == "Q1":
                    pins = ["Q1.2","Q1.3"]
                if ref in ("K1","K2"):
                    pins = [ref+".2",ref+".4"]
                for pin in pins:
                    heat(pin,w/len(pins))
            for pin,w in allocations.items():
                heat(pin,w)
            q = sum(parts.values()) + sum(allocations.values())
            if abs(rhs.sum()-q)>1e-10:
                raise ValueError("Missing heat source")
            rise = solver.solve(rhs, tol=1e-8, maxiter=120, accel="cg")
            residual = np.linalg.norm(matrix@rise-rhs)/np.linalg.norm(rhs)
            error = abs(sink*rise.sum()-q)/q
            if not np.isfinite(rise).all() or rise.min()<0 or residual>1e-6 or error>1e-6:
                raise ValueError(f"Bad heat balance {error} or residual {residual}")
            temp = rise + ambient
            hottest = {ref:float(max(temp[pads[p]].mean() for p in pins)) for ref,pins in groups.items()}
            leads = {ref: [float(temp[pads[p]].mean()) for p in sorted(groups[ref])]
                     for ref in ("U3","U4")}
            tj = {ref:hottest[ref] + parts[ref]*34.8 for ref in ("U3","U4")}
            rec = dict(nodes=2*n, plated=plated, servo_A=i, accessories=lights, ambient_C=ambient,
                       h_W_m2K=h, jack_ohm=jack, efficiency_stress=floor,
                       input_A=amps, protected_V=vin, heat_W=q, copper_W=sum(allocations.values()),
                       part_W=parts, front_max_C=float(temp[:n].max()), back_max_C=float(temp[n:].max()),
                       power_pins_only=name.endswith("_pins123"), max_pad_mean_C=hottest,
                       buck_pads_C=leads, junction_proxy_C=tj, residual=float(residual),
                       heat_error=float(error))
            case_results[name] = rec
            front = np.full(mask.shape,np.nan)
            front[mask] = temp[:n]
            fields[name] = front
            print(f"{name:16} {amps:4.2f} A  {q:5.2f} W   max PCB {front[mask].max():.1f} C  "
                  f"Tj proxy {max(tj.values()):.1f} C",flush=True)
    return case_results, fields


def audit(results):
    if results["sha256"] != hashes() or set(results["cases"]) != set(CASES):
        raise ValueError("Stale thermal inputs or missing cases. Rerun thermal.py.")
    for case in [*results["cases"].values(), *results["refinement"].values()]:
        if not (0 <= case["heat_error"] < 1e-6 and 0 <= case["residual"] < 1e-6):
            raise ValueError("Solver error")
        q = sum(case["part_W"].values()) + case["copper_W"]
        if abs(q - case["heat_W"]) > 1e-8 or case["plated"] != 320:
            raise ValueError("Power or geometry mismatch")
        for ref in ("U3","U4"):
            tj = max(case["buck_pads_C"][ref]) + case["part_W"][ref]*34.8
            if not math.isclose(case["junction_proxy_C"][ref], tj):
                raise ValueError("Junction calculation mismatch")
    values = results["cases"]
    key = lambda case: max(case["junction_proxy_C"].values())
    if not math.isclose(key(values["both"])-key(values["room"]),15.,abs_tol=1e-5):
        raise ValueError("Ambient shift failed")
    if not key(values["first"]) < key(values["bench"]) < key(values["both"]) < key(values["restricted"]):
        raise ValueError("Load or cooling response failed")
    if set(results["refinement"]) != {"0.100","0.080"}:
        raise ValueError("Missing grid comparison")
    peaks = [key(values["both"])] + [key(c) for c in results["refinement"].values()]
    if max(peaks)-min(peaks)>7:
        raise ValueError("Revisit grid sensitivity before accepting results")
    flagged = [name for name, c in values.items() if key(c) >= 125]
    print(f"Thermal checks complete. Cases at or above 125 °C junction proxy: {', '.join(flagged)}")


def run():
    raw = subprocess.run([os.getenv("KICAD_PYTHON","/usr/bin/python3"), "-B", str(HERE/"extract.py")],
                         check=True, stdout=subprocess.PIPE)
    data = json.loads(raw.stdout)
    if data["refill"] or data["sha256"] != hashes()["design/cam_io.kicad_pcb"]:
        raise ValueError("Save the filled board before running the thermal model")
    cases, maps = solve(data, .125, CASES)
    result = {"sha256":hashes(), "pitch_mm":.125, "cases":cases, "refinement":{}}
    for step in (.10, .08):
        checks,_ = solve(data,step,["both"])
        result["refinement"][f"{step:.3f}"] = checks["both"]
    audit(result)
    REPORT.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    from plot import draw
    draw(maps, cases)


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit(json.loads(REPORT.read_text()))
    elif not sys.argv[1:]:
        import numpy as np
        import scipy.sparse as sp
        import shapely as shp
        import pyamg
        run()
    else:
        sys.exit("Usage: thermal.py [--audit]")
