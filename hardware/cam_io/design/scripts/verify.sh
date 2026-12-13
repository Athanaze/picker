#!/bin/bash
# Read-only with respect to the PCB and the order kit. Uses local catalogue snapshots.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
python3 scripts/rules.py
kicad-cli sch erc --severity-all --exit-code-violations -o "$scratch/erc" cam_io.kicad_sch
kicad-cli pcb drc --all-track-errors --schematic-parity --severity-all --exit-code-violations --refill-zones -o "$scratch/drc" cam_io.kicad_pcb
(cd ../sourcing && python3 check.py --schematic && python3 -m unittest test_checks)
python3 scripts/package.py --verify | tee "$scratch/artwork"
diff -u production/artwork-audit.txt "$scratch/artwork"
PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}" "${FREECAD_PYTHON:-/usr/bin/python3}" scripts/fit.py > "$scratch/fit"
diff -u production/fit.txt "$scratch/fit"
grep -Fq "$(sha256sum cam_io.kicad_pcb | cut -d ' ' -f1)" ../sim/fields/results.md || {
    echo 'Stale USB field report. Rerun sim/fields/analyze.py.' >&2
    exit 1
}
python3 ../sim/thermal/thermal.py --audit
python3 scripts/check_cold.py
(cd ../sim/power && python3 run.py --audit)
(cd ../firmware && make check && cmp build/cam_io.bin release/cam_io.bin && cd release && sha256sum -c SHA256SUMS)
