# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","matplotlib==3.11.2","pyamg==5.4.1"]
# ///
"""Steady-state screening of four copper layers and plated barrels. See README."""
import hashlib
import ast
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
# impose the specified converter efficiency as heat in the power stages, or
# use the component loss estimate when no efficiency is specified.
CASES = {
    "first": (.25, False, 25, 10, .05, None),
    "bench": (.50, False, 25, 10, .05, None),
    "one_amp": (1., True, 40, 10, .05, None),
    "room": (1.25, True, 25, 10, .05, None),
    "both": (1.25, True, 40, 10, .05, None),
    "plate": (1.50, True, 40, 10, .05, None),
    "restricted_plate": (1.50, True, 40, 5, .05, None),
    "plate_light": (1.00, True, 40, 5, .05, None),
    "enclosed_half": (.50, True, 40, 5, .05, None),
    "enclosed_motion": (1., False, 40, 5, .05, None),
    "airflow": (1.50, True, 40, 20, .05, None),
    "airflow_jack": (1.50, True, 40, 20, .10, None),
    "airflow_low_efficiency": (1.50, True, 40, 20, .05, .85),
    "target_low_efficiency": (1.50, True, 40, 10, .05, .85),
    "enclosed_light": (1.00, True, 40, 5, .05, None),
    "motion": (1.50, False, 40, 10, .05, None),
    "restricted_target": (1.50, True, 40, 5, .05, None),
    "target": (1.50, True, 40, 10, .05, None),
    "warm_jack": (1.25, True, 40, 10, .10, None),
    "restricted": (1.25, True, 40, 5, .05, None),
    "low_efficiency": (1.25, True, 40, 10, .05, .85),
    "stress": (2.50, True, 40, 10, .05, None),
    "target_jack": (1.50, True, 40, 10, .10, None),
    "light_load": (.50, True, 40, 10, .05, None),
}
# Hold the upstream loss assumptions constant when sweeping stage efficiency.
for h,case in [(10,"target"),(20,"airflow")]:
    for percent in (90,92):
        CASES[f"{case}_eff{percent}"] = (1.50, True, 40, h, .05, percent/100)
for case in ("target","restricted_target","airflow"):
    CASES[case+"_usb55"] = CASES[case]
# Sensitivity to unknown heat-sharing inside the SOT-23 package.
POWER_LEADS = ("target", "restricted_target", "plate", "restricted_plate", "airflow")
for case in POWER_LEADS:
    CASES[case+"_pins123"] = CASES[case]
REPORT = HERE / "results.json"
PLATE = HERE.parents[1] / "cooling/spreader.py"


def hashes():
    files = [PCB, PLATE, Path(__file__).resolve(), HERE / "extract.py", HERE.parent / "fields/extract.py",
             POWER / "budget.py", POWER / "copper.json", POWER / "ripple.json"]
    return {str(p.relative_to(HERE.parents[1])): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def losses(i, lights, ambient, h, jack, floor, *, usb55):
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
        factor = max(1., budget.MAX * i * (1/floor - 1) / (ic + coil))
        ic, coil = ic * factor, coil * factor
    waves = json.loads((POWER / "ripple.json").read_text())
    bulk = max(float(k.split("mohm")[0]) * .001 * (v["rms_idle"] * i / 1.5)**2
               for k, v in waves.items() if "mohm" in k)
    parts = {"J2": jack*total**2, "F1": .015*total**2, "Q1": .030*total**2,
             "C20": bulk, "U1": .323, "U2": .227 if usb55 else .202}
    for n in (1, 2):
        parts.update({f"U{n+2}": ic, f"L{n}": coil, f"J{n+4}": .040*i**2,
                      f"K{n}": lights*(12.6**2/360 + .100*.5**2),
                      f"F{n+1}": lights*.26*.5**2})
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


def raster(data, pitch, *, outer_um=30., inner_um=15.2, ideal_rear=False, board_mm=(98,96)):
    # For thermal comparisons only. Drill walls and interlayer paths are held fixed.
    if min(outer_um, inner_um) <= 0:
        raise ValueError("Invalid copper thickness")
    outer = outer_um / 1e6
    inner = inner_um / 1e6
    board = shp.Polygon(data["edge"],data.get("cutouts",[]))
    if not board.is_valid:
        raise ValueError("Invalid board outline or cutouts")
    x0, y0, x1, y1 = board.bounds
    if not np.allclose([x1-x0,y1-y0,data["thickness"]], [*board_mm,1.6]):
        raise ValueError("Recheck grid and stack for this board")
    x = np.arange(x0+pitch/2, x1, pitch)
    y = np.arange(y0+pitch/2, y1, pitch)
    mask = shp.contains_xy(board, x, y[:, None])
    labels = np.zeros((4,len(y),len(x)), dtype=np.int16)
    nets = {}

    def region(poly):
        a,b,c,d = poly.bounds
        left,right = x.searchsorted([a,c])
        top,bottom = y.searchsorted([b,d])
        sl = (slice(top,bottom), slice(left,right))
        return sl, shp.contains_xy(poly, x[sl[1]], y[sl[0],None])

    for layer,net,edge,voids in data["copper"]:
        s, keep = region(shp.Polygon(edge, voids))
        a = labels[("F","I1","I2","B").index(layer)][s]
        num = nets.setdefault(net, len(nets)+1)
        if np.any(keep & (a!=0) & (a!=num)):
            raise ValueError("Overlapping copper")
        a[keep] = num
    barrels = np.zeros((3,len(y),len(x)))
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
            ring &= mask[s] & (labels[0][s]>0) & (labels[:,s[0],s[1]]==labels[0][s]).all(axis=0)
            if not ring.any():
                raise ValueError(f"Unresolved plated wall at {cx},{cy}")
            for j, sep in enumerate((.2355,1.0802,.2355)):
                barrels[j][s][ring] += 385 * 18e-6 * bore.length / sep / ring.sum()
    idx = np.full(mask.shape,-1,dtype=np.int32)
    idx[mask] = np.arange(mask.sum())
    n = int(mask.sum())
    pads = {}
    for name,edge in data["pads"].items():
        s, keep = region(shp.Polygon(edge))
        pads[name] = idx[s][keep & mask[s]]
    # Lateral conductance = k * thickness for a square. A net boundary cuts
    # the copper path. Apportion half each insulating sheet to either face.
    base = .30e-3 * np.array([.2104,1.2754,1.2754,.2104]) / 2
    starts, ends, weights = [], [], []
    for ax in (0,1):
        valid = mask & np.roll(mask, -1, ax)
        if ax == 0:
            valid[-1,:] = False
        else:
            valid[:,-1] = False
        for side, face in enumerate(labels):
            same = (face>0) & (face==np.roll(face,-1,ax))
            # Idealized upper limit on lateral connectivity only. The holes stay open.
            if side == 3 and ideal_rear:
                same = valid
            starts.append(idx[valid] + side*n)
            ends.append(np.roll(idx,-1,ax)[valid] + side*n)
            weights.append(base[side] + same[valid]*(385*(outer if side in (0,3) else inner)))
    for j, sep in enumerate((.2104,1.065,.2104)):
        starts.append(np.arange(n,dtype=np.int32) + j*n)
        ends.append(np.arange(n,dtype=np.int32) + (j+1)*n)
        weights.append(.30*(pitch*1e-3)**2/(sep*1e-3) + barrels[j][mask])
    row, col, g = map(np.concatenate, (starts,ends,weights))
    adj = sp.csr_matrix((g,(row,col)), shape=(4*n,4*n))
    adj = adj + adj.T
    lap = sp.diags(np.asarray(adj.sum(axis=1)).ravel()) - adj
    if abs(lap @ np.ones(4*n)).max() > 1e-12:
        raise ValueError("Uniform plate does not balance")
    return lap, mask, pads, count


def backing(lap, mask, pitch, h):
    """Insulated gap pads to a finite aluminium sheet. Only its outer face rejects heat."""
    # Read constants without importing the CAD engine.
    dim = {item.targets[0].id:ast.literal_eval(item.value)
           for item in ast.parse(PLATE.read_text()).body if isinstance(item,ast.Assign)
           and isinstance(item.targets[0],ast.Name)
           and item.targets[0].id in ("PADS","THICK","GAP","MOUNTS","BORE","ROUND")}
    x, y = np.meshgrid(np.arange(98)+.5,np.arange(96)+.5)
    valid = np.ones(x.shape,bool)
    for cx,cy in dim["MOUNTS"]:
        valid &= np.hypot(x-cx,y-cy)>dim["BORE"]/2
    r = dim["ROUND"]
    valid &= np.hypot(np.maximum(0,abs(x-49)-49+r),np.maximum(0,abs(y-48)-48+r))<=r
    num = int(valid.sum())
    ids = np.full(valid.shape,-1,int)
    ids[valid] = np.arange(num)
    edges = []
    # Sheet k = 160 W/m.K. In-plane unit squares have side 1 mm.
    for a,b in ((ids[1:],ids[:-1]), (ids[:,1:],ids[:,:-1])):
        keep = (a>=0)&(b>=0)
        edges.append((a[keep], b[keep], np.full(keep.sum(),160*dim["THICK"]*1e-3)))
    i,j,val = (np.concatenate(part) for part in zip(*edges))
    mat = sp.csr_matrix((val,(i,j)),shape=(num,num))
    plate = sp.csgraph.laplacian(mat + mat.T).tocsr()
    # Contact resistance included in effective k=2 W/m.K, allowing for silicone
    # rated at least 3 W/m.K. No extra paths through the insulating spacers.
    yy,xx = np.nonzero(mask)
    x,y = (xx+.5)*pitch,96-(yy+.5)*pitch
    on_pad = np.zeros(x.shape,bool)
    for x0,y0,x1,y1 in dim["PADS"].values():
        on_pad |= (x>x0)&(x<x1)&(y>y0)&(y<y1)
    n = x.size
    i = np.flatnonzero(on_pad) + 3*n
    j = ids[y[on_pad].astype(int),x[on_pad].astype(int)]
    if (j<0).any() or not len(i):
        raise ValueError("Invalid backing plate contact")
    g = 2*(pitch*1e-3)**2/(dim["GAP"]*1e-3)
    j += 4*n
    extra = sp.csr_matrix((np.tile([g,g,-g,-g],(len(i),1)).T.ravel(),
                          (np.r_[i,j,i,j],np.r_[i,j,j,i])),shape=(4*n+num,4*n+num))
    boundary = np.zeros(4*n+num)
    boundary[:n] = h*(pitch*1e-3)**2
    boundary[4*n:] = h*1e-6
    return sp.block_diag([lap,plate],format="csr")+extra, boundary


def solve(data, pitch, names, *, scenarios=None, rear_h=None, **geometry):
    cases = CASES if scenarios is None else scenarios
    lap, mask, pads, plated = raster(data, pitch, **geometry)
    n = lap.shape[0] // 4
    case_results = {}
    fields = {}
    print(f"{pitch} mm, {4*n} nodes, {plated} plated holes", flush=True)
    for h,attached in sorted({(cases[k][3],"plate" in k) for k in names}):
        if attached:
            if rear_h is not None:
                raise ValueError("No independent rear air boundary with a plate")
            system, boundary = backing(lap,mask,pitch,h)
        else:
            system = lap
            boundary = np.zeros(4*n)
            boundary[:n] = h*(pitch*1e-3)**2
            boundary[-n:] = (h if rear_h is None else rear_h)*(pitch*1e-3)**2
        matrix = system + sp.diags(boundary,format="csr")
        solver = pyamg.ruge_stuben_solver(matrix, max_coarse=50)
        for name in names:
            i, lights, ambient, cooling, jack, floor = cases[name]
            if h != cooling or attached != ("plate" in name):
                continue
            amps, vin, parts, allocations = losses(*cases[name],usb55=name.endswith("_usb55"))
            rhs = np.zeros(matrix.shape[0])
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
            error = abs(boundary@rise-q)/q
            if not np.isfinite(rise).all() or rise.min()<0 or residual>1e-6 or error>1e-6:
                raise ValueError(f"Bad heat balance {error} or residual {residual}")
            temp = rise + ambient
            hottest = {ref:float(max(temp[pads[p]].mean() for p in pins)) for ref,pins in groups.items()}
            leads = {ref: [float(temp[pads[p]].mean()) for p in sorted(groups[ref])]
                     for ref in ("U3","U4")}
            tj = {ref:hottest[ref] + parts[ref]*34.8 for ref in ("U3","U4")}
            rec = dict(nodes=len(rhs), plated=plated, servo_A=i, accessories=lights, ambient_C=ambient,
                       h_W_m2K=h, jack_ohm=jack, imposed_efficiency=floor, usb_V=5.5 if name.endswith("_usb55") else 5.25,
                       input_A=amps, protected_V=vin, heat_W=q, copper_W=sum(allocations.values()),
                       part_W=parts, front_max_C=float(temp[:n].max()), back_max_C=float(temp[3*n:4*n].max()),
                       plate_max_C=float(temp[4*n:].max()) if attached else None,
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
        if abs(q - case["heat_W"]) > 1e-8 or case["plated"] != 357:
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
    peaks = [key(values["target"])] + [key(c) for c in results["refinement"].values()]
    if max(peaks)-min(peaks)>7:
        raise ValueError("Revisit grid sensitivity before accepting results")
    for k in ("target","target_pins123","plate","plate_pins123"):
        if key(values[k]) >= 125:
            raise ValueError(f"Rev C target exceeds the TI limit for {k}")
    for base in ("airflow","target"):
        ordered = [key(values[base+k]) for k in ("","_eff92","_eff90","_low_efficiency")]
        if any(a>=b for a,b in zip(ordered,ordered[1:])):
            raise ValueError("Expected rising temperature with increasing converter loss")
    for base in ("target","restricted_target","airflow"):
        if values[base]["max_pad_mean_C"]["U2"] >= values[base+"_usb55"]["max_pad_mean_C"]["U2"]:
            raise ValueError("Missing U2 temperature rise at 5.5 V")
    if not key(values["airflow"]) < key(values["target"]) < key(values["restricted_target"]):
        raise ValueError("Expected increasing temperature with less cooling")
    if not key(values["plate"]) < key(values["target"]):
        raise ValueError("Check plate coupling")
    flagged = [name for name, c in values.items() if key(c) >= 125]
    print(f"Thermal checks complete. Cases at or above 125 °C junction proxy: {', '.join(flagged)}")


def run():
    raw = subprocess.run([os.getenv("KICAD_PYTHON","/usr/bin/python3"), "-B", str(HERE/"extract.py")],
                         check=True, stdout=subprocess.PIPE)
    data = json.loads(raw.stdout)
    if data["refill"] or data["sha256"] != hashes()["design/cam_io.kicad_pcb"]:
        raise ValueError("Save the filled board before running the thermal model")
    # Use disjoint workers for thermal boundaries. Keep high-resolution reruns serial.
    groups = [[k for k in CASES if "plate" not in k and CASES[k][3] == h] for h in (10,5,20)]
    groups.append([k for k in CASES if "plate" in k])
    if set().union(*groups) != set(CASES):
        raise ValueError("Missing thermal boundary")
    from multiprocessing import get_context
    cases, maps = {}, {}
    with get_context("fork").Pool(int(os.getenv("THERMAL_JOBS","2"))) as pool:
        for values, fields in pool.starmap(solve,[(data,.125,g) for g in groups]):
            cases.update(values)
            maps.update(fields)
    result = {"sha256":hashes(), "pitch_mm":.125, "cases":cases, "refinement":{}}
    for step in (.10, .08):
        checks,_ = solve(data,step,["target"])
        result["refinement"][f"{step:.3f}"] = checks["target"]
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
