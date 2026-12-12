#!/bin/bash
# Read-only with respect to the PCB and the order kit. Uses local catalogue snapshots.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
kicad-cli sch erc --severity-all --exit-code-violations -o "$scratch/erc" cam_io.kicad_sch
kicad-cli pcb drc --all-track-errors --schematic-parity --severity-all --exit-code-violations --refill-zones -o "$scratch/drc" cam_io.kicad_pcb
(cd ../sourcing && python3 check.py --schematic && python3 -m unittest test_checks)
python3 scripts/package.py --verify | tee "$scratch/artwork"
diff -u production/artwork-audit.txt "$scratch/artwork"
(cd ../sim/power && python3 run.py --audit)
(cd ../firmware && make check && cmp build/cam_io.bin release/cam_io.bin && cd release && sha256sum -c SHA256SUMS)
