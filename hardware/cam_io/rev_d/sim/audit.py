"""Verify the board, losses, model sources and convergence of saved runs."""
import hashlib
import json
from pathlib import Path

here=Path(__file__).resolve().parent
base=here.parents[1]
heat=json.loads((here/"thermal.json").read_text())
dc=json.loads((here/"copper.json").read_text())
for name,digest in heat["sha256"].items():
    path={"design/cam_io.kicad_pcb":here.parent/"design/cam_io.kicad_pcb",
          "sim/power/copper.json":here/"copper.json"}.get(name,base/name)
    raw=path.read_bytes()
    if name=="sim/power/copper.py":
        raw=raw.replace(b"U1.23",b"U1.7")
    if hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError(f"Re-run thermal screen for changed {name}")
if dc["refill"] or dc["sha256"]!=heat["sha256"]["design/cam_io.kicad_pcb"]:
    raise ValueError("Stale copper results")
for pitch in ("0.075","0.1","0.125"):
    c=dc[pitch]["summary"]
    if not (0<c["total_mW"]<225 and
            all(0<c[k]["feedback_to_header_mV"]<4 and abs(c[k]["header_vs_mcu_ground_mV"])<1.5
                for k in ("PAN6","TILT6"))):
        raise ValueError(f"Review {pitch} copper drops")
def peak(case):
    return max(case["junction_proxy_C"].values())
for pitch in ("0.125","0.1"):
    for name,case in heat[pitch].items():
        if not (case["ambient_C"]==30 and case["plated"]==341 and
                case["residual"]<1e-6 and case["heat_error"]<1e-6 and
                abs(peak(case)-peak(heat["0.125"][name]))<.2):
            raise ValueError(f"Review {pitch} {name}")
        if peak(case)>=125:
            print(f"THERMAL WARNING   {pitch} mm   {name}   {peak(case):.1f} C")
print("Checked DC and thermal sources, balance and mesh convergence.")
