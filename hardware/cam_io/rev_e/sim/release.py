"""Run the passive ngspice deck and guard the five load-release cases in filter.md."""
from pathlib import Path
import math
import re
import subprocess
import tempfile

def run():
    notes = Path(__file__).with_name("filter.md").read_text()
    source = notes.split("```spice\n")[1].split("```")[0]
    rows = notes.split("## Load release")[1].splitlines()
    rows = [l for l in rows if l.startswith("| ")][1:]
    initial = [6.99, 7.1273605, 7.3516526, 7.4, 7.5455965]
    with tempfile.TemporaryDirectory() as tmp:
        deck = Path(tmp) / "release.cir"
        for i, (start, line) in enumerate(zip(initial, rows, strict=True)):
            name, *values = line.strip("| ").split(" | ")
            ref, vin, uH, uF, peak, spice, usec = [float(v.split()[0]) for v in values]
            assert abs(ref-start) < .00051
            params = f".param v0={start} vin={vin} lval={uH}u cval={uF}u freq=500k load=3"
            deck.write_text(re.sub(r"^\.param v0=.*$", params, source, flags=re.M))
            result = subprocess.run(["ngspice", "-b", str(deck)], cwd=tmp,
                                    capture_output=True, text=True, check=True)
            def measured(key):
                return float(re.search(rf"^{key}\s*=\s*(\S+)",result.stdout,re.M)[1])
            v = measured("v_free")
            t = measured("t_zero") * 1e6
            ipk = 3 + start*(1-start/vin)/uH
            bound = math.sqrt(start**2 + uH/uF*ipk**2)
            assert abs(v-spice) < .001 and abs(t-usec) < .001 and abs(bound-peak) < .001, name
            assert (v < 7.4) == (i < 2), name
            print(f"{name}   {v:.4f} V   {t:.4f} µs   {0.5*uF*(7.4**2-v**2):+.2f} µJ to ceiling")

if __name__ == "__main__":
    run()
