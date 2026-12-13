"""Render the 30 °C comparison from saved thermal results. No GUI dependencies."""
import argparse
from html import escape
import json
import math
from pathlib import Path
import board_cooling as study
from sensitivity import loss, probes
from thermal import budget

HERE = Path(__file__).resolve().parent
CHART = HERE / "cooling-30.svg"
INK = "#132d48"
SLATE = "#475e73"
TEAL = "#006f64"
RUST = "#b44b19"
RED = "#a43129"


def draw(results):
    rows = results["cases"]
    labels = [
        ("rev_c","Rev C, both faces open"),
        ("rear_plane","Rear ground plane model"),
        ("continuous","Ideal continuous underside"),
        ("inner_2x","Twice the inner copper"),
        ("outer_2x","Twice the outer copper"),
        ("plate","Optional insulated plate"),
        ("rear_half","Reduced cooling below"),
        ("rear_blocked","Insulated underside"),
        ("restricted","Both faces restricted, h = 5"),
        ("air_12","More airflow, h = 12"),
        ("air_15","More airflow, h = 15"),
        ("air_20","More airflow, h = 20"),
    ]
    limit = 125
    lo = 75
    hi = max(150, 5*math.ceil(max(study.peak(rows[k][t]) for k,_ in labels
                                for t in ("estimate","eff90"))/5))
    def axis(t):
        if not lo <= t <= hi:
            raise ValueError("Check chart range")
        return 385 + (t-lo)/(hi-lo)*580
    bottom = 217 + 52*len(labels)
    height = bottom + 123
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="{height}" viewBox="0 0 1240 {height}">',
           '<title>Rev C cooling options at 30 °C ambient</title>',
           '<desc>Estimated regulator junction temperatures. Adding rear copper has little effect. '
           'Both surfaces need to reject heat.</desc>',
           f'<rect width="1240" height="{height}" fill="white"/>',
           '<g font-family="DejaVu Sans, sans-serif">']
    def label(x,y,value,size=19,colour=INK,bold=False,anchor="start"):
        out.append(f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{700 if bold else 400}" '
                   f'fill="{colour}" text-anchor="{anchor}">{escape(str(value))}</text>')
    def line(x,y,x2,y2,col,width=1):
        out.append(f'<path d="M{x:g} {y:g} L{x2:g} {y2:g}" stroke="{col}" stroke-width="{width}"/>')
    label(36,56,"How much does more copper help?",37,INK,True)
    label(37,98,"Rev C   /   30 °C local air   /   1.5 A per servo   /   two 0.5 A accessories",23,SLATE)
    label(37,150,"Hotter regulator junction estimate (°C)",22,INK,True)
    label(1202,149,"125 °C recommended maximum",20,RED,True,"end")
    line(36,167,1204,167,"#ccdae4",2)
    label(37,201,"Cooling option",18,SLATE,True)
    label(1041,201,"Model",18,TEAL,True,"middle")
    label(1152,201,"At 90%",18,RUST,True,"middle")
    out.append('<rect x="23" y="217" width="1192" height="52" rx="6" fill="#e7f7f3"/>')
    out.append(f'<rect x="{axis(limit):g}" y="217" width="{axis(hi)-axis(limit):g}" height="{bottom-217}" fill="#fff1ed"/>')
    for t in range(lo,hi+1,5):
        if t==125 or t%10==0 and abs(t-limit)>5:
            col = RED if t==125 else SLATE
            label(axis(t),201,t,16,col,t==125,"middle")
            line(axis(t),217,axis(t),bottom, RED if t==125 else "#d9e1e8",2 if t==125 else 1)
    for i,(key,title) in enumerate(labels):
        y = 243+i*52
        label(37,y+7,title,20,INK,i==0)
        a,b = [study.peak(rows[key][k]) for k in ("estimate","eff90")]
        line(axis(a),y,axis(b),y,"#8ca5b3",4)
        out.append(f'<circle cx="{axis(a):g}" cy="{y}" r="7.6" fill="{TEAL}"/>')
        out.append(f'<rect x="{axis(b)-7:g}" y="{y-7}" width="14" height="14" fill="{RUST}"/>')
        for x,t,col in ((1041,a,TEAL),(1152,b,RUST)):
            label(x,y+7,f"{t:.1f}",21,col,True,"middle")
        line(36,y+26,1204,y+26,"#dbe2e9")
    label(37,bottom+43,"●  Component loss model",19,TEAL,True)
    label(365,bottom+43,"■  90% efficiency at the upper output tolerance (6.278 V)",19,RUST,True)
    label(37,bottom+80,"Surface heat transfer h in W/(m²·K). Open faces use h = 10. Copper changes are thermal studies only.",18,SLATE)
    out.append('</g></svg>\n')
    return "\n".join(out)


def nominal_voltage(cases):
    """Interpolate each of 12 pin-based estimates in dissipated watts at fixed h."""
    lo = cases["estimate"]
    p = budget.NOM * lo["servo_A"] * (1/.90-1)

    def at(w, suffix):
        a,b = cases["estimate"+suffix],cases["eff90"+suffix]
        ratio = (w-loss(a))/(loss(b)-loss(a))
        if not 0 < ratio < 1:
            raise ValueError("Outside the solved power range")
        return [x+ratio*(y-x) for x,y in zip(probes(a),probes(b),strict=True)]

    test = cases["eff92"]
    predicted = at(loss(test),"")
    if len(predicted)!=12 or any(abs(t-y)>.001 for t,y in zip(predicted,probes(test),strict=True)):
        raise ValueError("Check loss interpolation against 92% solve")
    return [max(at(p,s)) for s in ("","_pins123")]


def table(results):
    groups = results["cases"]
    raw = [
        "# Rev C regulator temperatures at 30 °C",
        "",
        "Regulator tables report the hotter of U3 and U4 in °C. Both servo channels carry 1.5 A and both switched outputs "
        "carry 0.5 A unless stated. Bold results reach or exceed the 125 °C recommendation. Treat these as warnings. Thermal shutdown and changing losses can invalidate extreme temperatures. "
        "See the [installation guidance](board-cooling.md) and [machine-readable results](board_cooling.json).",
        "",
        "## Mounting and copper",
        "",
        "The model column uses the component loss estimate. The other columns impose converter efficiency. "
        "All three assume equal heat flow to the six regulator pins. Surface coefficients include radiation. "
        "For the plate, the second coefficient is for its outside face.",
        "",
        "| Configuration | Top / rear h in W/(m²·K) | Model | At 92% | At 90% |",
        "|---|---:|---:|---:|---:|",
    ]

    def value(c):
        t = study.peak(c)
        return f"**{t:.1f}**" if t>=125 else f"{t:.1f}"

    labels = {"rev_c":"Rev C reference", "rear_plane":"In2 pattern on rear", "continuous":"Ideal rear continuity",
              "outer_2x":"Double outer foil", "inner_2x":"Double inner foil", "plate":"Optional aluminium plate",
              "rear_half":"Reduced cooling below", "rear_blocked":"Insulated underside",
              "restricted":"Both faces restricted", "air_12":"More airflow", "air_15":"More airflow",
              "air_20":"More airflow"}
    for key,title in labels.items():
        c = groups[key]
        h = c["estimate"]["h_W_m2K"]
        rear = results["geometry"][key].get("rear_h",h)
        raw.append(f"| {title} | {h} / {rear} | "+" | ".join(value(c[t]) for t in study.STAGES)+" |")

    raw += [
        "", "## Pin distribution", "",
        "These cases repeat the equal-pin estimates with all regulator heat split among GND, SW and VIN.",
        "",
        "| Configuration | Model, all six | Model, three pins | 90%, all six | 90%, three pins |",
        "|---|---:|---:|---:|---:|",
    ]
    for key,c in groups.items():
        if "eff90_pins123" in c:
            title = "More airflow, h = 15" if key=="air_15" else labels[key]
            raw.append(f"| {title} | "+" | ".join(value(c[t]) for t in
                       ("estimate","estimate_pins123","eff90","eff90_pins123"))+" |")
    raw += [
        "", "## Load changes on Rev C", "",
        "Open faces with h = 10 and equal pin heat. The relay coils are off in the accessories-off case.",
        "",
        "| Amps per servo | Two accessories | Model | At 90% |",
        "|---:|---|---:|---:|",
    ]
    c = groups["rev_c"]
    nominal = nominal_voltage(c)
    for tag,e90 in (("light","light_eff90"),("medium","medium_eff90"),("estimate","eff90"),("motion","motion_eff90")):
        row=c[tag]
        raw.append(f"| {row['servo_A']:.2f} | {'On' if row['accessories'] else 'Off'} | {value(row)} | {value(c[e90])} |")
    raw += [
        "", f"At 1.50 A with both lights on, increasing the jack loop resistance from 50 to 100 mΩ "
        f"raises the hottest J2 pad from {c['estimate']['max_pad_mean_C']['J2']:.1f} to "
        f"{c['bad_contact']['max_pad_mean_C']['J2']:.1f} °C. The hotter converter reaches {value(c['bad_contact'])} °C "
        "under the component loss estimate.",
        "", "## Effect of output voltage", "",
        f"At 1.5 A per servo and 90% efficiency, the tables use the upper output tolerance of {budget.MAX:.3f} V. "
        f"With both lights on, open faces and the nominal {budget.NOM:.3f} V instead, the model gives "
        f"{nominal[0]:.1f} °C with six pins or {nominal[1]:.1f} °C with three pins. "
        "That leaves little or no margin. This calculation varies both stages’ losses together in watts, "
        "with the same heat split and other sources unchanged. Interpolation of all 12 lead estimates "
        "in the equal-pin model reproduces the independent 92% solve within 0.001 °C.",
        "", "## Other hot spots", "",
        "Hottest mean pad temperatures in °C under the component loss model, at 1.5 A per servo and "
        "two 0.5 A accessories. These are copper temperatures. Measure local air for fuse derating and "
        "check the components themselves, including relay pickup after warmup.",
        "",
        "| Configuration | J2 | F1 | Q1 | U2 | K1 or K2 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key in ("rev_c","plate","rear_half","rear_blocked","restricted","air_20"):
        pads = groups[key]["estimate"]["max_pad_mean_C"]
        temps = [pads[ref] for ref in ("J2","F1","Q1","U2")] + [max(pads["K1"],pads["K2"])]
        title = "More airflow, h = 20" if key=="air_20" else labels[key]
        raw.append(f"| {title} | "+" | ".join(f"{t:.1f}" for t in temps)+" |")
    raw += [
        "", "## Grid refinement", "",
        "Both grid pitches use the same input powers. The differences measure numerical sensitivity to rasterization.",
        "",
        "| Configuration | Model, 125 µm | Model, 100 µm | 90%, 125 µm | 90%, 100 µm |",
        "|---|---:|---:|---:|---:|",
    ]
    for key,fine in results["refinement"].items():
        raw.append(f"| {labels[key]} | "+" | ".join(value(c[t]) for t in ("estimate","eff90")
                                                    for c in (groups[key],fine))+" |")
    return "\n".join(raw)+"\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write",action="store_true")
    args = cli.parse_args()
    results = json.loads(study.REPORT.read_text())
    for path,data in ((CHART,draw(results)), (HERE/"temperatures-30.md",table(results))):
        if args.write:
            path.write_text(data)
        elif data != path.read_text():
            raise SystemExit(f"Refresh {path.name}")
    print("Verified cooling chart and comparison tables")
