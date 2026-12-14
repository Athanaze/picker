"""Stress-test the input of the Rev E4 12 V camera PCB with two bulk capacitors."""
import concurrent.futures
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "sim/power"))
import run as shared


def simulate(case):
    group, name, params = case
    deck = shared.deck(group, name)
    if group == "entry":
        deck = deck.replace("BZT52C12", "BZT52B12")
        deck = deck.replace("Rfuse jack fused 11m","Rfuse jack fused 10.7m")
        deck = deck.replace("C20 bulk 0 100u","""C20 bulk 0 100u
Rextra bus extra {bulk_esr}
Lextra extra bulk2 10n
C60 bulk2 0 100u""")
    if group == "ripple":
        deck = (deck.replace("lead+.031","lead+.030+.018+.010+.050")
                .replace("includes two 22 uF", "includes four 22 uF")
                .replace("C20 b 0 {bulk}","""C20 b 0 {bulk}
Rextra bus a2 {esr2}
Lextra a2 b2 {esl2}
C60 b2 0 {bulk2}
.meas tran extra_idle RMS i(Lextra) FROM=120u TO=245u
.meas tran extra_peak RMS i(Lextra) FROM=350u TO=475u"""))
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder)/"test.cir").write_text(deck)
        (Path(folder)/"corner.inc").write_text(".param "+params+"\n")
        p = subprocess.run(["ngspice","-b","test.cir"],cwd=folder,check=True,
                           text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        values = shared.read_log(p.stdout,deck)
    shared.check(group, {name:values})
    if group == "ripple" and values["extra_idle"] >= 2.25:
        raise ValueError(f"Review C60 steady ripple current {name}")
    if group == "ripple" and values["input_min"] < 8:
        raise ValueError(f"Review converter headroom {name}")
    return name,values


def run():
    results = {}
    for group in ("entry","gate","ripple"):
        if group == "ripple":
            tests = {}
            for a,b,esl,esl2 in [(38,38,10,10),(15,15,10,10),(10,38,3,20),(38,10,20,3)]:
                for c, period, offset in itertools.product((16,22,32), (2,2.5), (0,.5)):
                    phase = period * offset
                    tests[f"{a}_{b}mohm_{c}uF_{period}us_{phase}us"] = (
                        f"vs=11.4 lead=.20 esr={a}m esl={esl}n bulk=80u "
                        f"esr2={b}m esl2={esl2}n bulk2=120u cin={c}u period={period}u on=.75 phase={phase}u")
        else:
            tests = shared.CASES[group].copy()
            # Supplement the deliberately wide stress envelope with the actual
            # BZT52B12 limits at the datasheet test current of 5 mA.
            if group == "gate":
                for side, vz in (("min", 11.76), ("max", 12.24)):
                    for r in (2178, 2222):
                        tests[f"b12_{side}_{r}"] = f"rgate={r} vz={vz} cg=2760p"
            if group == "entry":
                for side, vz in (("min", 11.76), ("max", 12.24)):
                    tests["b12_cold_" + side] = tests["cold"].replace("vz=12 ", f"vz={vz} ")
                tests = {k:v.replace("cin=30u","cin=100u").replace("cin=60u","cin=176u")
                         for k,v in tests.items()}
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            rows = dict(pool.map(simulate,[(group,k,v) for k,v in tests.items()]))
        results[group] = rows
        print(group,len(rows),"cases")
        if group == "ripple":
            for key in ("rms_idle","extra_idle","rms_peak","extra_peak","jack_max"):
                peak = max(row[key] for row in rows.values())
                print(key,peak,"A")
            if any(v["jack_max"] > 5 for v in rows.values()):
                print("WARNING stress pulse exceeds 5 A. Unconstrained source in simulation only.")
            if any(max(v["rms_peak"],v["extra_peak"]) > 2.25 for v in rows.values()):
                print("WARNING peak-window RMS exceeds the continuous capacitor rating.")
    return results


if __name__ == "__main__":
    data=run()
    path=HERE/"transients.json"
    if "--write" in sys.argv:
        path.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    else:
        old=json.loads(path.read_text())
        for group,rows in data.items():
            if rows.keys()!=old[group].keys():
                raise ValueError(f"Changed cases in {group}")
            for case,values in rows.items():
                for key,value in values.items():
                    if abs(value-old[group][case][key]) > max(abs(value)*.001,1e-8):
                        raise ValueError((group,case,key,value))
