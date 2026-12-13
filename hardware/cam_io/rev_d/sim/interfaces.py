"""Check the shared interfaces using the X035 logic thresholds and weak pull-ups."""
import concurrent.futures
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0,str(BASE / "sim/power"))
import run as common

def unchanged():
    def parts(design):
        return {p["ref"]:(p["lcsc"],p["pins"]) for p in runpy.run_path(str(design / "scripts/design.py"))["C"]}
    old, new = parts(BASE/"design"), parts(HERE.parent/"design")
    changed = {ref for ref in old.keys() | new.keys() if old.get(ref) != new.get(ref)}
    if changed != {"J1","U1","SW2","R3","C1","C5","C6","C7","C8","C9","C10","C11"}:
        raise ValueError(f"Re-evaluate shared circuits. Delta is {changed}")
    common.check_design()

def run(pair):
    case, ua = pair
    params = common.CASES["signals"][case]
    # Bounded current source rolled off within 100 mV of the positive rail.
    # Table 3-13, VDD = 3.3 V. Use the two guaranteed logic thresholds.
    circuit = common.deck("signals",case).replace("PA6/PA7","PA0/PA1").replace("PB0/PB1","PB7/PB8")
    circuit = circuit.replace("VAL=.99","VAL=.7").replace("VAL=2.31","VAL=1.8")
    pulls = "".join(f"B{n} io {n} I={ua}u*min(1,max(0,(v(io)-v({n}))/.1))\n"
                    for n in ["lim","sense_n"])
    with tempfile.TemporaryDirectory() as t:
        (Path(t)/"corner.inc").write_text(".param " + params + "\n" + pulls)
        (Path(t)/"test.cir").write_text(circuit)
        out = subprocess.run(["ngspice","-b","test.cir"],cwd=t,text=True,stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT,check=True)
    v = common.read_log(out.stdout,circuit)
    common.check("signals",{case:v})
    if not (max(v["lim_lo"],v["both"]) < .7 and
            min(v["neither"],v["pan_only"],v["tilt_only"],v["lim_hi"]) > 1.8 and
            0 < -v["gpio_rel"] < .006 and 0 < -v["gpio_pwm"] < .003):
        raise ValueError((case,ua,v))
    return f"{case}_{ua}uA",v

unchanged()
with concurrent.futures.ThreadPoolExecutor(3) as pool:
    data = dict(pool.map(run,[(key,ua) for key in common.CASES["signals"] for ua in (12,30,65)]))
path = HERE/"interfaces.json"
if "--write" in sys.argv:
    path.write_text(json.dumps(data,indent=2)+"\n")
else:
    ref = json.loads(path.read_text())
    for k,r in data.items():
        for key,v in r.items():
            if abs(v-ref[k][key])>max(abs(v)*.001,1e-9):
                raise ValueError(f"Review changed result {k} {key}")
for key in ("lim_lo","lim_hi","gpio_pwm","gpio_rel","pwm_width","pwm_hi","vce","both","close","release"):
    values = [v[key] for v in data.values()]
    print(key,min(values),max(values))
