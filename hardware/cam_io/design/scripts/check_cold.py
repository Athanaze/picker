"""Require a complete single-rail startup probe separately from the supply ramps."""
from pathlib import Path
import sys
import json
import math

power = Path(__file__).resolve().parents[2]/"sim/power"
sys.path.insert(0, str(power/"cold"))
import probe

probe.deck("trapezoid")
report = json.loads((power/"cold/results.json").read_text())
startup = report["trapezoid"]
m = startup["measurements"]
if (startup["status"] != "completed" or not 0 < m["ramp_to_90"] < .008
        or not 5.4 <= m["ramp_high"] < 7.4 or not all(map(math.isfinite, m.values()))):
    raise SystemExit("Missing or out-of-range startup data")
probe.check("fault", {"trapezoid":m})
print("Single-rail startup probe checked. Dual-rail startup requires bench verification.")
