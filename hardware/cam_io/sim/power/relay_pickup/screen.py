"""Rev C relay hot restart. Standard library only. Assumptions in README.md."""
import argparse
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
POWER = HERE.parent
ROOT = POWER.parents[1]
RESULTS = HERE / "results.md"
V20 = 12 * .75
SLOPE = V20 * .004  # V/°C, sensitivity for a fixed pull-in current


def bus(source, jack, servo, lights, vmax):
    # High-voltage solution of V = Vs - R*(Isteady + 2*V/360 + P/V).
    series = .200 + jack + .015 + .030 + .010
    steady = .030 + lights
    watts = 2 * vmax * servo / .85
    a = 1 + series * 2 / 360
    b = source - series * steady
    v = (b + math.sqrt(b*b - 4*a*series*watts)) / (2*a)
    if abs(v + series * (steady + 2*v/360 + watts/v) - source) > 1e-9:
        raise ValueError("Input power balance")
    return v


def report():
    with (ROOT / "design/production/bom_jlcpcb.csv").open(newline="") as f:
        parts = {ref: row["LCSC Part #"] for row in csv.DictReader(f)
                 for ref in row["Designator"].split(",")}
    for refs, code in [("K1 K2", "C93716"), ("Q2 Q3", "C20526"), ("D6 D7", "C8598"),
                       ("R22 R24", "C25117"), ("R23 R25", "C25744"), ("J2", "C381116")]:
        if any(parts.get(ref) != code for ref in refs.split()):
            raise ValueError(f"Review changed BOM for {refs}")
    vmax = json.loads((POWER / "budget.json").read_text())["divider_V"][2]
    cases = json.loads((POWER / "signals.json").read_text())
    drop = max(c["vce"] for c in cases.values())
    gpio = [abs(c["gpio_rel"]) * 1000 for c in cases.values()]
    if drop > .10 or len(cases) != 4:
        raise ValueError("Review driver voltage allowance against signals.json")
    thermal = json.loads((POWER.parent / "thermal/results.json").read_text())["cases"]
    for servo, jack, key in [(.5, .05, "light_load"), (1.5, .05, "target"), (1.5, .10, "target_jack")]:
        if abs(bus(11.4, jack, servo, 1., vmax) - thermal[key]["protected_V"]) > 1e-6:
            raise ValueError(f"Reconcile both-closed bus with thermal case {key}")
    lines = [
        "# K1 and K2 hot restart sensitivity", "",
        f"The supply calculation uses {vmax:.3f} V per servo rail. The [driver sweep](../signals.json) "
        f"covers {min(gpio):.2f}–{max(gpio):.2f} mA at the GPIO and up to "
        f"{drop*1000:.1f} mV across Q2 or Q3 in its on state.", "",
        "Pairs use 0.10 / 0.30 V transistor drops. Margin compares the coil voltage "
        "just before the second contact closes with 10.44 V at a 60 °C winding. "
        "Negative values flag possible missed pickup. The crossing temperature is "
        "a sensitivity estimate. See [assumptions and bench checks](README.md).", "",
        "| Adapter V | A per servo | J2 loop mΩ | VIN before V | VIN after V | Margin mV | Crossing °C |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for source in (11.4, 12.0):
        for servo in (.5, 1.5):
            for jack in (.05, .10):
                before = bus(source, jack, servo, .5, vmax)
                after = bus(source, jack, servo, 1., vmax)
                headroom = [before - vce - V20 for vce in (.10, .30)]
                margins = " / ".join(f"{1000*(h - 40*SLOPE):+.0f}" for h in headroom)
                crossing = " / ".join(f"{20 + h/SLOPE:.1f}" for h in headroom)
                lines.append(f"| {source:.1f} | {servo:.1f} | {jack*1000:.0f} | {before:.3f} | "
                             f"{after:.3f} | {margins} | {crossing} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify saved table without writing")
    text = report()
    if parser.parse_args().check:
        if RESULTS.read_text() != text:
            raise SystemExit("Stale relay pickup table. Run screen.py and review changes.")
        print("Relay pickup table matches all eight cases. Hot restart needs a bench test.")
    else:
        RESULTS.write_text(text)
