"""Check and tabulate Rev C heat results. All temperatures in °C."""
from pathlib import Path
import argparse
import json
import math
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "power"))
import budget

REPORT = HERE / "cases.md"

def loss(c):
    p = c["part_W"]
    if (p["U3"],p["L1"]) != (p["U4"],p["L2"]):
        raise ValueError("Expect equal losses in the two converter stages")
    return p["U3"] + p["L1"]

def probes(c):
    return [t + 34.8*c["part_W"][chip] for chip in ("U3","U4") for t in c["buck_pads_C"][chip]]

def interpolate(cases, name):
    """Find the first of 12 lead-based estimates to reach 125, varying both stages."""
    low, high = [cases[name+s] for s in ("","_low_efficiency")]
    a, b = probes(low), probes(high)
    if max(a) >= 125 or max(b) < 125 or any(y <= x for x,y in zip(a,b)):
        raise ValueError("Need increasing junction estimates straddling the limit")
    # Interpolate in W rather than efficiency. Check against independent solves.
    for suffix in ("_eff90","_eff92"):
        test = cases[name+suffix]
        weight = (loss(test)-loss(low))/(loss(high)-loss(low))
        if not 0 < weight < 1 or any(abs(x + weight*(y-x)-t) > .001
                                     for x,y,t in zip(a,b,probes(test))):
            raise ValueError(f"Review linearity at {name+suffix}")
    crossing = min((125-x)/(y-x) for x,y in zip(a,b))
    max_loss = loss(low) + crossing * (loss(high)-loss(low))
    power = budget.MAX * low["servo_A"]
    return max_loss, 100*power/(power+max_loss)

def report():
    cases = json.loads((HERE/"results.json").read_text())["cases"]
    rows = [
        "# Rev C heat sensitivity",
        "",
        "## Converter losses at the test point",
        "",
        "Both converters supply 1.5 A, each accessory draws 0.5 A and air is 40 °C. "
        "Both stages dissipate the same power. The 50 mΩ jack and all upstream heat sources "
        "are held constant. The estimates below distribute each regulator’s heat equally "
        "across its six pins. See [model and limits](README.md).",
        "",
        "| Stage assumption | Loss per IC + inductor (W) | Hotter junction at h = 10 (°C) | At h = 20 (°C) |",
        "|---|---:|---:|---:|",
    ]
    for title,suffix in (("Component loss model",""),("92% efficiency","_eff92"),
                         ("90% efficiency","_eff90"),("85% efficiency","_low_efficiency")):
        c,d = [cases[k+suffix] for k in ("target","airflow")]
        if not math.isclose(loss(c),loss(d)):
            raise ValueError("Stage assumptions differ")
        rows.append(f"| {title} | {loss(c):.3f} | {max(probes(c)):.1f} | {max(probes(d)):.1f} |")
    rows += ["", "### Where this model crosses 125 °C", ""]
    for name in ("target","airflow"):
        w,e = interpolate(cases,name)
        h = cases[name]["h_W_m2K"]
        rows.append(f"- At h = {h} W/(m²·K) the crossing occurs at **{w:.3f} W per stage**, "
                    f"equivalent to **{e:.1f}%** at {budget.MAX:.3f} V output.")
    rows += [
        "",
        "The calculation interpolates in dissipated watts between the component and 85% models. "
        "It keeps the IC share of the losses fixed and checks all 12 lead estimates against separate 90% and "
        "92% solves within 0.001 °C. Real efficiency changes the input current, temperature, switching "
        "and loss distribution. The crossings have zero design margin. Do not use them as acceptance ratings.",
        "",
        "## All thermal cases",
        "",
        "The two accessories are both on or both off. The h column is effective surface heat transfer "
        "in W/(m²·K). Cases with a plate include its external face. The PCB column is the hottest front cell. "
        "U2, J2 and relay columns show the warmest mean pad of each part or pair. Only the last two columns "
        "estimate junction temperature. Bold readings reach or exceed the 125 °C recommendation.",
        "",
        "| Case | A/axis | Lights | Air °C | h | Input A | Heat W | PCB °C | U2 | J2 | K1/2 | U3 °C | U4 °C |",
        "|---|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    def tj(t):
        return f"**{t:.1f}**" if t>=125 else f"{t:.1f}"
    for k,c in sorted(cases.items()):
        t,j = c["max_pad_mean_C"],c["junction_proxy_C"]
        rows.append(f"| `{k}` | {c['servo_A']:.2f} | {'On' if c['accessories'] else 'Off'} | "
                    f"{c['ambient_C']} | {c['h_W_m2K']} | {c['input_A']:.2f} | {c['heat_W']:.2f} | "
                    f"{c['front_max_C']:.1f} | {t['U2']:.1f} | {t['J2']:.1f} | {max(t['K1'],t['K2']):.1f} | "
                    f"{tj(j['U3'])} | {tj(j['U4'])} |")
    rows += ["", "The suffix `pins123` concentrates chip heat into the three power pins. "
             "`jack` doubles the assumed contact loop resistance to 100 mΩ. `usb55` raises VBUS from 5.25 to 5.5 V. "
             "`low_efficiency` imposes 85% stage efficiency. "
             "See [numerical results](results.json) for each source, sink, mesh and heat balance.", ""]
    return "\n".join(rows)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    result = report()
    if args.write:
        REPORT.write_text(result)
    elif result!=REPORT.read_text():
        raise SystemExit("Thermal tables changed, review and regenerate")
    print("Verified loss interpolation, independent solves and thermal tables")
