#!/bin/bash
# Opt-in release qualification. Keep the licensed TI model outside the tree.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: bash design/scripts/qualify.sh /path/to/slvmbl9.zip
Run the full simulation regression and then design/scripts/verify.sh.
Supply the TI TPS54302 archive locally. run.py verifies the library SHA-256.
uv can install pinned Python dependencies. Set UV_OFFLINE=1 for a warm cache.
Overrides: KICAD_PYTHON, OPENEMS_PYTHON, COPPER_PYTHON, SPICE_JOBS (3),
           EM_JOBS (4), EM_THREADS (2 per job), THERMAL_JOBS (2 or 3 per study).
EOF
}
if [[ ${1:-} == -h || ${1:-} == --help ]]; then
    usage
    exit 0
fi
if [[ $# != 1 || ! -f $1 || ! -r $1 ]]; then
    usage >&2
    exit 2
fi
archive=$(realpath -- "$1")
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset THERMAL_CACHE  # Always recalculate each layout in a new qualification.
unset PYTHONOPTIMIZE  # Some solvers check their results with Python assertions.
# Resolve relative paths before moving to scratch. Preserve venv symlinks.
resolve_interpreter() {
    if [[ $1 == */* ]]; then
        realpath -s -- "$1"
    else
        printf '%s\n' "$1"
    fi
}
KICAD_PYTHON=$(resolve_interpreter "${KICAD_PYTHON:-/usr/bin/python3}")
export KICAD_PYTHON
em=$(resolve_interpreter "${OPENEMS_PYTHON:-$HOME/.local/openems-venv/bin/python}")
export EM_THREADS=${EM_THREADS:-2}
if [[ -n ${COPPER_PYTHON:-} ]]; then
    grid=("$(resolve_interpreter "$COPPER_PYTHON")")
else
    grid=(uv run --no-project --python 3.13 --with numpy==2.5.5 --with scipy==1.18.1
          --with shapely==2.2.0 --with pyamg==5.4.1 python)
fi
for cmd in python3 uv ngspice kicad-cli "$KICAD_PYTHON" "$em" "${grid[0]}"; do
    command -v "$cmd" >/dev/null || { echo "Missing executable: $cmd" >&2; exit 2; }
done
"$KICAD_PYTHON" -c 'import pcbnew'
"$em" -c 'import CSXCAD, openEMS, skrf, matplotlib'

# Copy inputs only. Do not seed the solvers with stored results or field caches.
TMPDIR=$(realpath -- "${TMPDIR:-/tmp}")
export TMPDIR
work=$(mktemp -d "$TMPDIR/cam_io.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work"/{design/scripts,sim/{power/extra,power/cold,power/cold_pair,fields,harness,thermal}}
cd "$root"
mkdir -p "$work/cooling"
cp cooling/spreader.py "$work/cooling/"
cp design/cam_io.kicad_{pcb,pro,dru} "$work/design/"
cp design/scripts/{design.py,mpn.json} "$work/design/scripts/"
for part in power fields harness thermal; do
    cp sim/"$part"/*.py "$work/sim/$part/"
done
cp sim/power/cold_pair/{probe.py,pair.cir} "$work/sim/power/cold_pair/"
cp sim/power/cold/probe.py "$work/sim/power/cold/"
cp sim/power/*.cir "$work/sim/power/"
cp sim/power/extra/*.cir "$work/sim/power/extra/"
cp sim/harness/pickup.cir "$work/sim/harness/"

cd "$work/sim/power"
echo 'Running ngspice including TI switching cases, ramps and switch contacts'
python3 run.py --ti "$archive" --jobs "${SPICE_JOBS:-3}" --write
python3 startup.py
python3 budget.py >budget.json
python3 - <<'PY'
from run import read_log
from pathlib import Path
import subprocess

deck = Path("changeover.cir")
result = subprocess.run(["ngspice", "-b", deck], check=True, text=True, stdout=subprocess.PIPE)
v = read_log(result.stdout, deck.read_text())
for n in ("2", "3"):
    if max(v["rest"+n], v["return"+n]) >= .94 or min(v["press"+n], v["unplug"+n]) <= 2.42:
        raise SystemExit(f"Unexpected {n}-wire switch logic: {v}")
PY
echo 'Checking the single-rail TI cold start with damped trapezoidal integration'
python3 cold/probe.py --ti "$archive" --case trapezoid >cold/results.json

echo 'Replaying each complete simultaneous startup from the verified solver set'
pair_args=()
while IFS= read -r solver; do
    pair_args+=(--case "$solver")
done < <(python3 -c 'import json,sys
for k,v in json.load(open(sys.argv[1])).items():
    if v["status"] == "completed":
        print(k)' "$root/sim/power/cold_pair/results.json")
((${#pair_args[@]})) || { echo 'No complete dual startup'; exit 1; }
python3 cold_pair/probe.py --ti "$archive" "${pair_args[@]}" >cold_pair/results.json

echo 'Solving copper at all three pitches and auditing the new measurements'
"${grid[@]}" copper_test.py
"${grid[@]}" copper.py --kicad-python "$KICAD_PYTHON" --pitch .125 .10 .075 --output copper.json
python3 run.py --audit

echo 'Solving board thermal and USB field models'
(cd ../thermal && uv run thermal.py && uv run coverage.py && uv run board_cooling.py)
(cd ../fields && uv run analyze.py)

echo 'Solving four openEMS harnesses and their ngspice responses'
cd ../harness
"$em" solve.py --jobs "${EM_JOBS:-4}"
"$em" report.py

echo 'Comparing the new results with the saved release'
cd "$work"
diff -u "$root/sim/fields/results.md" sim/fields/results.md
diff -u "$root/sim/harness/results.md" sim/harness/results.md
for harness in close spaced twisted tail; do
    cmp "$root/sim/harness/$harness.s4p" "sim/harness/$harness.s4p"
done
python3 - "$root" <<'PY'
from pathlib import Path
import hashlib
import json
import math
import sys

root = Path(sys.argv[1])

def compare(saved, fresh, key, atol):
    if type(saved) is type(fresh):
        if isinstance(saved, dict) and saved.keys() == fresh.keys():
            for name in saved:
                compare(saved[name], fresh[name], f"{key}.{name}", atol)
            return
        if isinstance(saved, list) and len(saved) == len(fresh):
            for i, (a, b) in enumerate(zip(saved, fresh)):
                compare(a, b, f"{key}[{i}]", atol)
            return
        if isinstance(saved, float):
            if math.isfinite(fresh) and math.isclose(saved, fresh, rel_tol=1e-6, abs_tol=atol):
                return
        elif saved == fresh:
            return
    raise SystemExit(f"{key} differs. Expected {str(saved)[:120]}, obtained {str(fresh)[:120]}")

from_power = {p.relative_to(root) for sub in ("power", "power/extra")
              for p in (root / "sim" / sub).glob("*.json")}
cold = Path("sim/power/cold/results.json")
pair = Path("sim/power/cold_pair/results.json")
board_heat = {Path("sim/thermal/results.json"), Path("sim/thermal/board_cooling.json")}
outputs = from_power | board_heat | {cold, pair, Path("sim/harness/results.json"), Path("sim/thermal/coverage.json")}
actual = set(Path("sim").rglob("*.json"))
if actual != outputs:
    raise SystemExit(f"Unexpected or missing simulation outputs: {sorted(actual ^ outputs)}")
for path in sorted(outputs):
    saved, fresh = json.loads((root / path).read_text()), json.loads(path.read_text())
    if path == cold:
        # Other attempted solvers, including incomplete traces, are recorded
        # separately. This run must complete the whole 8.5 ms startup deck.
        saved = {"trapezoid": saved["trapezoid"]}
    if path == pair:
        saved = {k:v for k,v in saved.items() if v["status"] == "completed"}
    atol = 1e-12
    if path.name == "copper.json":
        atol = .000101  # One least-significant digit in the grid residuals (µA).
    if path in board_heat:
        atol = 1e-5
        # A rounding difference in an upstream solver changes the input digest.
        # Verify both digests separately. Their numerical data are compared above.
        for base, report in ((root, saved), (Path.cwd(), fresh)):
            for source in ("sim/power/copper.json", "sim/power/ripple.json"):
                if report["sha256"].pop(source) != hashlib.sha256((base / source).read_bytes()).hexdigest():
                    raise SystemExit(f"Stale thermal input: {base / source}")
    compare(saved, fresh, str(path), atol)
PY

cd "$root"
bash design/scripts/verify.sh
echo 'Regression matched. Review thermal limits and factory holds before ordering.'
