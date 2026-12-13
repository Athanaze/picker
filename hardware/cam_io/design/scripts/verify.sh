#!/bin/bash
# Read-only with respect to the PCB and the order kit. Uses local catalogue snapshots.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE  # Enable assertions in the geometry and simulation checks.
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
python3 scripts/rules.py
python3 scripts/template.py
kicad-cli sch erc --severity-all --exit-code-violations -o "$scratch/erc" cam_io.kicad_sch
kicad-cli pcb drc --all-track-errors --schematic-parity --severity-all --exit-code-violations --refill-zones -o "$scratch/drc" cam_io.kicad_pcb
(cd ../sourcing && python3 check.py --schematic && python3 via_map.py && python3 -m unittest test_checks)
python3 scripts/package.py --verify | tee "$scratch/artwork"
diff -u production/artwork-audit.txt "$scratch/artwork"
PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}" "${FREECAD_PYTHON:-/usr/bin/python3}" scripts/fit.py > "$scratch/fit"
diff -u production/fit.txt "$scratch/fit"
PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}" "${FREECAD_PYTHON:-/usr/bin/python3}" ../cooling/spreader.py --check
grep -Fq "$(sha256sum cam_io.kicad_pcb | cut -d ' ' -f1)" ../sim/fields/results.md || {
    echo 'Stale USB field report. Rerun sim/fields/analyze.py.' >&2
    exit 1
}
python3 ../sim/thermal/thermal.py --audit
python3 ../sim/thermal/sensitivity.py
python3 ../sim/thermal/coverage.py --audit
python3 ../sim/thermal/board_cooling.py --audit
python3 ../sim/thermal/cooling_chart.py
python3 ../sim/power/relay_pickup/screen.py --check
python3 scripts/check_cold.py
python3 ../sim/power/cold_pair/probe.py --audit
(cd ../sim/power && python3 run.py --audit)
(cd ../firmware && make check && cmp build/cam_io.bin release/cam_io.bin && cd release && sha256sum -c SHA256SUMS)
