# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","pyamg==5.4.1"]
# ///
"""Rev E5 fixed-load screens, using the project's shared four-layer sheet solvers."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
BOARD = HERE.parent / "design/cam_io.kicad_pcb"
KPY = os.getenv("KICAD_PYTHON", "/usr/bin/python3")
MODEL = BASE / 'sim'
GRIDS = (.125, .1, .075)
# Resolve the narrow diagonals between the output pours and sense pads.
LOCAL_GRIDS = {.125:.075, .1:.060, .075:.050}
RAILS = ('PAN7', 'TILT7')
CORNERS = {'bench': (12., .1, 6.99), 'bench_high': (11.4, .2, 7.13),
           'nominal': (12., .1, 7.40), 'adverse': (11.4, .2, 7.40)}
# Vsource, cable loop resistance, regulated servo voltage. Per-path resistances in ohms.
JACK, FUSE, FET, FOIL = .050, .018, .030, .010
R_JB = 17.6  # illustrative effective resistance when three power pads are at the same temperature
PSI_JB = 17.2  # TI SLVSHH7A section 5.4, TPS56837H
PARTS = {'K1':'C771743','K2':'C771743','D8': 'C22395569', 'J2': 'C5155559', 'F1': 'C178931', 'Q1':'C2564',
         'U3': 'C22445513','U4': 'C22445513','L1':'C5359261','L2':'C5359261',
         'C20':'C48970442','C60':'C48970442','J5':'C587036','J6':'C587036',
         'R30':'C852635','R38':'C852635','R31':'C844262','R39':'C844262'}
X5R = tuple(f'C{n}' for n in (22,23,25,26,27,37,38,39,30,31,33,34,35,41,42,43,45,46,47,48))
PARTS.update({ref:'C12891' for ref in X5R})
SHARED = ['power/copper.py', 'power/copper_extract.py', 'fields/extract.py',
          'thermal/thermal.py', 'thermal/extract.py']
BOM = HERE.parent / 'design/production/bom_jlcpcb.csv'
RIPPLE = HERE.parent / 'entry/transients.json'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sources():
    files = [BOARD, BOM, RIPPLE, Path(__file__).resolve(), *(MODEL / name for name in SHARED)]
    return {str(p.relative_to(BASE)):sha(p) for p in files}


def check_parts():
    import csv
    with BOM.open(newline='') as f:
        actual = {ref:line['LCSC Part #'] for line in csv.DictReader(f)
                  for ref in line['Designator'].split(',')}
    for ref, code in PARTS.items():
        if actual.get(ref) != code:
            raise ValueError(f"Recheck {ref} and loss assumptions, expected {code}")


def electrical(i, lights, eff, corner):
    v, cable, out = CORNERS[corner]
    series = cable + JACK + FUSE + FET + FOIL
    amps = 0.
    for _ in range(60):
        bus = v - amps*series
        amps = .03 + 2*out*i/(eff*bus) + lights*(1. + 2*bus/360)
    if bus <= out or abs(bus-(v-amps*series)) > 1e-8:
        raise ValueError("No operating solution")
    return dict(input_A=amps, protected_V=bus, input_W=v*amps, output_V=out,
                load_W=2*i*out, over_5A=amps>5., fet_below_10V=bus<10.)


def test_cases():
    cases = {}
    for i in (1., 2., 2.5, 3.):
        for lights in (False,True):
            for e in (.90,.95):
                name = f"{i:g}A_{'on' if lights else 'off'}_{e*100:.0f}"
                cases[name] = (i,lights,e,10)
    for h in (5,20):
        for e in (.90,.95):
            for i in (2.,2.5):
                cases[f'{i:g}A_on_{e*100:.0f}_h{h}']=(i,True,e,h)
    for key,inputs in list(cases.items()):
        if inputs[3]==10:
            cases['bench_'+key]=(*inputs,'bench_high')
    for h in (10,20):
        for e in (.90,.95):
            for corner in CORNERS:
                if h==10 and corner in ('bench_high','adverse'):
                    continue  # already included above
                cases[f'compare_{corner}_3A_off_{e*100:.0f}_h{h}']=(3.,False,e,h,corner)
    return cases


def loading():
    """Geometry comparison at the jack ceiling. This is not a supply operating point."""
    out, lamp, coil = 3., .50, .030
    total = 5.
    conv = total/2 - lamp - coil
    nets = {
        'JACK': {'J2.1':total,'F1.1':-total},
        'FUSED': {'F1.2':total,'Q1.2':-total},
        'VIN': {'Q1.3':total,'C20.1':0.,'C60.1':0.,'D8.1':0.},
        'GND': {'J2.2':-total,'U1.7':0.,'C20.2':0.,'C60.2':0.,'R54.2':0.},
    }
    for i, rail in enumerate(RAILS):
        u,j,k,f,s = f'U{i+3}',f'J{i+3}',f'K{i+1}',f'F{i+2}',f'J{i+5}'
        nets['VIN'].update({u+'.8':-conv,f+'.1':-lamp,k+'.4':-coil})
        nets['GND'].update({s+'.1':out,j+'.2':lamp,f'Q{i+2}.2':coil,
                            u+'.9':conv-out,u+'.3':0.,f'R{31+8*i}.2':0.})
        nets[f'SW{i+1}'] = {u+'.6':out,f'L{i+1}.1':-out}
        nets[rail] = {f'L{i+1}.2':out,s+'.2':-out,f'R{30+8*i}.1':0.}
        nets[f'AUX{i+1}'] = {f+'.2':lamp,k+'.3':-lamp}
        nets[f'OUT{i+1}'] = {k+'.1':lamp,j+'.1':-lamp}
        nets[f'COIL{i+1}'] = {k+'.2':coil,f'Q{i+2}.3':-coil}
    return nets


def summary(nets):
    g = nets['GND']['mV']
    vin = nets['VIN']['mV']
    entry = -nets['JACK']['mV']['F1.1'] - nets['FUSED']['mV']['Q1.2']
    values = {'total_mW':round(sum(n['loss_mW'] for n in nets.values()),3),
              'jack_to_drain_mV':round(entry,3)}
    for i,rail in enumerate(RAILS):
        u,j = f'U{i+3}',f'J{i+5}'
        output = nets[rail]['mV']
        values[rail] = dict(
            jack_to_regulator_copper_mV=round(entry-vin[u+'.8']+g[u+'.9'],3),
            feedback_to_header_mV=round(output[f'R{30+8*i}.1']-output[j+'.2']+
                                          g[j+'.1']-g[f'R{31+8*i}.2'],3),
            header_vs_mcu_ground_mV=round(g[j+'.1']-g['U1.7'],3),
            analog_vs_power_ground_mV=round(g[u+'.3']-g[u+'.9'],3))
    return values


def read_kicad(*args):
    return json.loads(subprocess.check_output([KPY,'-B',*args]))


def parallel(fn, jobs):
    from multiprocessing import get_context
    workers=min(len(jobs),int(os.getenv('THERMAL_JOBS','2')))
    if workers==1:
        return [fn(*args) for args in jobs]
    with get_context('fork').Pool(workers) as pool:
        return pool.starmap(fn,jobs,chunksize=1)


def mesh_electrical(data,pitch):
    import copper
    nets = {}
    for n,q in loading().items():
        step = LOCAL_GRIDS[pitch] if n in RAILS or n.startswith("SW") else pitch
        nets[n] = dict(copper.solve(data,n,q,step),pitch_mm=step)
    print(f"DC {pitch} mm",summary(nets),flush=True)
    return pitch,nets


def dc_screen():
    import copper
    data=read_kicad(MODEL / 'power/copper_extract.py', BOARD)
    layers,sheets,spans=copper.stack(data)
    if layers!=copper.LAYERS or data['refill'] or data['thickness']!=1.6:
        raise ValueError("Check four-layer board and zone fills")
    dc = {k:data[k] for k in ('sha256','kicad','refill','thickness')}
    dc['stack'] = dict(layers=layers,effective_copper_um=[round(1e6*copper.RHO/s,2) for s in sheets],
                       barrel_spans_mm=spans)
    dc['currents_A'] = loading()
    for pitch, nets in parallel(mesh_electrical,[(data,p) for p in GRIDS[::-1]]):
        dc[str(pitch)]=dict(nets=nets,summary=summary(nets))
    return dc


def copper_heat(dc, i, lights, adverse):
    # Approximate redistribution of the fine-grid stress losses for other loads.
    allocations = {}
    vin,amps = adverse["protected_V"],adverse["input_A"]
    converter = i*adverse["output_V"]/(vin*adverse["efficiency"])
    for net,row in dc['0.075']['nets'].items():
        if net in ('JACK','FUSED'):
            ratio = amps/5
        elif net in ('VIN','GND'):
            ratio = max(amps/5,converter/1.97,i/3)
        elif net in RAILS or net.startswith('SW'):
            ratio = i/3
        else:
            ratio = float(lights)
        # Keep dissipation on current-carrying pads, excluding Kelvin probes.
        pins = [p for p,a in dc['currents_A'][net].items() if a]
        for p in pins:
            allocations[p]=allocations.get(p,0.) + .001*row['loss_mW']*ratio**2/len(pins)
    return allocations


def heat_sources(dc, i, lights, eff, h, heat_input='adverse'):
    records = {k:electrical(i,lights,eff,k) for k in CORNERS}
    x = records[heat_input]
    amps,vin,out = x["input_A"],x["protected_V"],x["output_V"]
    # Use each part's own largest imposed peak-window current at 38 mΩ
    # max ESR. This is an envelope rather than a matched waveform.
    waves=json.loads(RIPPLE.read_text())['ripple']
    def bulk(field):
        return .038*(max(k[field] for k in waves.values())*(i/3))**2
    parts = {'J2':JACK*amps**2, 'Q1':FET*amps**2, 'F1':FUSE*amps**2,
             'U1':.323,'U2':.202,'C20':bulk('rms_peak'),'C60':bulk('extra_peak')}
    # Split the imposed total converter loss into assumed warm winding and
    # core losses plus the remaining loss assigned to the QFN.
    ripple = 12.6/(4*4.7e-6*.8*500e3)
    winding = .014*1.35*(i*i + ripple*ripple/12) + .060
    chip = out*i*(1/eff-1) - winding
    if chip <= 0:
        raise ValueError("Incompatible loss assumptions")
    for n in (1,2):
        parts.update({f'U{n+2}':chip, f'L{n}':winding, f'J{n+4}':.040*i*i,
                      f'K{n}':lights*(12.6**2/360+.100*.5**2),
                      f'F{n+1}':lights*.26*.5**2,f'J{n+2}':lights*.040*.5**2})
    allocations = copper_heat(dc,i,lights,dict(x,efficiency=eff))
    return dict(servo_A=i, accessories=lights, ambient_C=30, efficiency=eff, h_W_m2K=h,
                heat_input=heat_input, part_W=parts, copper_W=sum(allocations.values()),
                heat_W=sum(parts.values())+sum(allocations.values()), **records), allocations


def extract_thermal():
    # Stage only the board and the two read-only extractors to retain the
    # relative paths expected by the common KiCad thermal extractor.
    with tempfile.TemporaryDirectory() as work:
        dest = Path(work)
        for source in ('thermal/extract.py','fields/extract.py'):
            (dest/'sim'/source).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(MODEL/source,dest/'sim'/source)
        (dest/'design').mkdir()
        shutil.copy(BOARD,dest/'design')
        data=read_kicad(dest/'sim/thermal/extract.py','--cutouts')
    # Simulate operation with the USB opening accessible. The milled
    # slot runs from X20 to 43, 1.6 to 4.0 mm above the lower edge.
    import shapely as sh
    outline=sh.Polygon(data['edge'])
    left,_,_,bottom=outline.bounds
    slot,=map(sh.Polygon,data['cutouts'])
    expected=sh.LineString([(left+21.2,bottom-2.8),(left+41.8,bottom-2.8)]).buffer(1.2)
    if slot.hausdorff_distance(expected)>.03:
        raise ValueError('Unexpected J1 window in the board profile')
    trim=sh.box(left+22,bottom-2.8,left+41,bottom+1)
    clipped=outline.difference(slot.union(trim))
    if clipped.geom_type!='Polygon' or not clipped.is_valid or clipped.interiors:
        raise ValueError('Check the two marked USB cuts')
    data['edge']=list(clipped.exterior.coords)
    data['cutouts']=[]
    return data


def deposit(case, allocations, groups):
    watts=allocations.copy()
    for ref,power in case['part_W'].items():
        pins=groups[ref]
        if ref in ('U3','U4'):
            pins=[ref+'.'+n for n in ('6','8','9')]
        elif ref in ('K1','K2'):
            pins=[ref+'.2',ref+'.4']
        elif ref=='Q1':
            pins=[ref+'.2',ref+'.3']
        elif ref in ('J2','J5','J6'):
            pins=[ref+'.1',ref+'.2']
        for pin in pins:
            watts[pin]=watts.get(pin,0.)+power/len(pins)
    return watts


def solve(data,dc,pitch,cases):
    """Factor the low-rank sources. Check each reconstructed field independently."""
    import numpy as np
    import scipy.sparse as sp
    import pyamg
    import thermal
    lap,mask,pads,plated=thermal.raster(data,pitch,board_mm=(98,100))
    count=lap.shape[0]
    n=count//4
    groups={}
    for pin in pads:
        groups.setdefault(pin.split('.')[0],[]).append(pin)
    results={}
    print(f'Thermal {pitch} mm, {count} nodes, {plated} plated holes',flush=True)
    for h in sorted({args[3] for args in cases.values()},reverse=True):
        names=[name for name,c in cases.items() if c[3]==h]
        heating={}
        for name in names:
            case,allocations=heat_sources(dc,*cases[name])
            results[name]=case
            heating[name]=deposit(case,allocations,groups)
        pins=sorted(set().union(*(set(p) for p in heating.values())))
        watts=np.array([[heating[name].get(p,0.) for name in names] for p in pins])
        def power_vector(weights):
            vector=np.zeros(count)
            for p,w in zip(pins,weights,strict=True):
                idx=pads[p]
                if not len(idx):
                    raise ValueError(f"Unresolved pad {p}")
                vector[idx]+=w/len(idx)
            return vector
        boundary=np.zeros(count)
        boundary[:n]=boundary[-n:]=h*(pitch*1e-3)**2
        system=lap+sp.diags(boundary,format='csr')
        solver=pyamg.ruge_stuben_solver(system,max_coarse=50)
        # The equations are linear at fixed geometry and surface conductance.
        # Solve once per independent combination of the pad sources.
        # Four additional zero-net sources transfer heat between each
        # converter's SW, VIN and PGND. They let us solve the package
        # coupling for both converters together, including cross-heating.
        power_pins=[f'{u}.{p}' for u in ('U3','U4') for p in (6,8,9)]
        swap=np.kron(np.eye(2),np.array([[1.,0.],[0.,1.],[-1.,-1.]]))
        exchanges=np.zeros((len(pins),4))
        exchanges[[pins.index(p) for p in power_pins],:]=swap
        sources=np.column_stack((watts,exchanges))
        u,s,v=np.linalg.svd(sources,full_matrices=False)
        rank=int(np.sum(s>s[0]*1e-12))
        responses=np.empty((rank,count))
        for k in range(rank):
            responses[k]=solver.solve(power_vector(u[:,k]),tol=1e-9,maxiter=150,accel="cg")
        del solver
        factors=s[:rank,None]*v[:rank]
        temperatures=np.array([responses[:,pads[p]].mean(axis=1) for p in power_pins])
        transfer=temperatures@factors[:,len(names):]
        for k,name in enumerate(names):
            case=results[name]
            ambient=case['ambient_C']
            loss=np.array([case['part_W'][u] for u in ('U3','U4')])
            start=temperatures@factors[:,k]+ambient
            balanced=np.repeat(loss/3,3)
            def spread(r):
                # Choose the four independent heat transfers needed to
                # equalize Tpad + Rlead * Qlead at each junction node.
                adjust=np.linalg.solve(swap.T@(transfer+r*swap),-swap.T@start)
                power=balanced+swap@adjust
                pad=start+transfer@adjust
                junction=pad+power*r
                if (abs(swap.T@junction).max()>1e-7 or
                        abs(power.reshape(2,3).sum(1)-loss).max()>1e-8):
                    raise ValueError('Package node balance failure')
                return adjust,power,pad,junction[::3]
            _,ideal_power,_,ideal_temp=spread(0.)
            shift,power,pad,junction=spread(3*R_JB)
            rhs=power_vector(watts[:,k]+exchanges@shift)
            rise=(factors[:,k]+factors[:,len(names):]@shift)@responses
            res=float(np.linalg.norm(system@rise-rhs)/np.linalg.norm(rhs))
            err=abs(float(boundary@rise)/case['heat_W']-1)
            if not (np.isfinite(rise).all() and rise.min()>=0 and res<1e-6 and err<1e-6
                    and abs(rhs.sum()-case['heat_W'])<1e-10):
                raise ValueError(f"Review {name} convergence and heat balance: {res} {err}")
            temp=rise+case['ambient_C']
            pad_t={ref:float(max(temp[pads[p]].mean() for p in groups[ref]))
                   for ref in (*case['part_W'], *X5R)}
            per_reg=lambda vals:dict(zip(('U3','U4'),map(float,vals),strict=True))
            per_pad=lambda vals:dict(zip(power_pins,map(float,vals),strict=True))
            actual=np.array([temp[pads[p]].mean() for p in power_pins])
            if abs(actual-pad).max()>1e-6:
                raise ValueError('Reconstructed temperatures disagree')
            tj=per_reg(junction)
            case.update(
                power_pad_C=per_pad(pad),power_pad_W=per_pad(power),
                isothermal_pad_W=per_pad(ideal_power),
                isothermal_pad_C=per_reg(ideal_temp),
                isothermal_proxy_C=per_reg(ideal_temp+PSI_JB*loss),
                uncoupled_pad_C=per_pad(start),
                uncoupled_proxy_C=per_reg(start.reshape(2,3).max(axis=1)+PSI_JB*loss))
            case.update(nodes=count,plated=plated,max_pad_mean_C=pad_t,
                        front_max_C=float(temp[:n].max()),back_max_C=float(temp[-n:].max()),
                        junction_proxy_C=tj,residual=res,heat_error=err)
            print(f'{name:22} {case[case["heat_input"]]["input_A"]:.2f} A   '
                  f'{case["heat_W"]:.2f} W    Tj proxy {max(tj.values()):.1f} C',flush=True)
        del responses,system
    return results


def main():
    import numpy as np
    import scipy.sparse as sp
    import shapely
    import pyamg
    sys.path[:0]=[str(MODEL/'power'),str(MODEL/'thermal')]
    import thermal
    thermal.np,thermal.sp,thermal.shp,thermal.pyamg=np,sp,shapely,pyamg
    check_parts()
    hashes=sources()
    dc=dc_screen()
    mesh=extract_thermal()
    if mesh['refill'] or mesh['sha256']!=dc['sha256'] or dc['sha256']!=sha(BOARD):
        raise ValueError('Changed board or missing saved fills')
    cases=test_cases()
    refined={key:cases[key] for key in ('2.5A_on_95','3A_off_90','3A_off_95')}
    jobs = [(mesh,dc,.125,{k:c for k,c in cases.items() if c[3]==h}) for h in (10,20,5)]
    jobs.insert(1,(mesh,dc,.10,refined))
    baseline,fine,airflow,restricted=parallel(solve,jobs)
    report={'sha256':hashes,'0.125':baseline|restricted|airflow,'0.1':fine}
    if hashes!=sources():
        raise ValueError('Inputs changed during calculation. Rerun after saving.')
    output=HERE/'copper.json'
    output.write_text(json.dumps(dc,indent=2,allow_nan=False)+'\n')
    hashes['rev_e/sim/copper.json']=sha(output)
    (HERE/'thermal.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    main()
