"""Ramp sensitivity screen for board bring-up. Does not run the TI control model."""
from pathlib import Path
from run import GATE
import itertools, re, subprocess, tempfile, json
ROOT=Path(__file__).resolve().parent
def case(rise_ms, load_ohm, cout, ramp_ms):
    # Reuse the actual protection model and add average energy demand of two assumed ramps.
    # A constant resistor represents a dummy load during startup, not a servo.
    deck=(ROOT/'entry.cir').read_text().split('.tran ')[0]
    deck=deck.replace('Camera board entry, no servos or relay contacts closed','Cold ramp, two matched dummy loads')
    deck=deck.replace('.include corner.inc',f'.param lead=.1 ind=1u vs=12 rise={rise_ms}m cin=45u bulk_esr=.038{GATE}')
    deck+=f"""
.param tr={ramp_ms}m vr=6.014 cap={cout}u rload={load_ohm}
* Enable the assumed ramps while protected VIN exceeds 4.5 V.
Cstart timer 0 1 ic=0
Btime 0 timer I={{(.5+.5*tanh((v(bus)-4.5)/.05))}}
Bvo vo 0 V={{vr*min(1,max(0,v(timer)/tr))}}
Bcharge charging 0 V={{(.5+.5*tanh((tr-v(timer))/2u))*cap*vr/tr}}
Bpair bus 0 I={{(.5+.5*tanh((v(bus)-4.5)/.05))*(0.005+2*v(vo)*(v(vo)/rload+v(charging))/(.85*max(v(bus),4.5)))}}
.tran 100n 14m 0 200n uic
.meas tran peak MAX i(Llead) FROM=0 TO=14m
.meas tran bus_hi MAX v(bus) FROM=0 TO=14m
.meas tran total_i2t INTEG v(i2) FROM=0 TO=14m
.meas tran final_vo FIND v(vo) AT=14m
.meas tran final_in AVG i(Llead) FROM=13m TO=14m
.end
"""
    with tempfile.TemporaryDirectory() as work:
        f=Path(work)/'ramp.cir';f.write_text(deck)
        run=subprocess.run(['ngspice','-b',f.name],cwd=work,capture_output=True,text=True)
        out={k:float(v) for k,v in re.findall(r'^(peak|bus_hi|total_i2t|final_vo|final_in)\s*=\s*([\de.E+-]+)',run.stdout,re.M)}
        assert run.returncode==0 and len(out)==5 and abs(out['final_vo']-6.014)<1e-3,(run.stdout[-800:],run.stderr[-600:])
        return dict(supply_rise_ms=rise_ms,load_ohm=load_ohm,rail_cap_uF=cout,assumed_soft_start_ms=ramp_ms,**out)
if __name__=='__main__':
    data=[case(*p) for p in itertools.product([.25,1,2,5],[100000,12],[43,66],[3,5])]
    (ROOT/'startup.json').write_text(json.dumps(data,indent=2)+'\n')
    for rise in (.25,1,2,5):
        a=[d for d in data if d['supply_rise_ms']==rise]
        print(rise,*(round(max(d[k] for d in a),5) for k in ['peak','bus_hi','total_i2t']))
