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
python3 scripts/view_manifest.py
python3 scripts/docs.py
python3 scripts/illustrate.py --check
python3 scripts/copper_preview.py --output "$scratch/copper.png" --planes "$scratch/planes.png"
cmp "$scratch/copper.png" ../media/E3-copper.png
cmp "$scratch/planes.png" ../media/E3-planes.png
kicad-cli sch erc --severity-all --exit-code-violations -o "$scratch/erc" cam_io.kicad_sch
kicad-cli pcb drc --all-track-errors --schematic-parity --severity-all --exit-code-violations --refill-zones -o "$scratch/drc" cam_io.kicad_pcb
(cd ../sourcing && python3 check.py --schematic && python3 via_map.py && python3 -m unittest test_checks)
python3 scripts/package.py --verify | tee "$scratch/artwork"
diff -u production/artwork-audit.txt "$scratch/artwork"
PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}" "${FREECAD_PYTHON:-/usr/bin/python3}" scripts/fit.py > "$scratch/fit"
diff -u production/fit.txt "$scratch/fit"
PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}" "${FREECAD_PYTHON:-/usr/bin/python3}" ../../cooling/spreader.py --check
grep -Fq "$(sha256sum cam_io.kicad_pcb | cut -d ' ' -f1)" ../fields/results.md || {
    echo 'Stale Rev E3 USB field report' >&2
    exit 1
}
python3 ../sim/audit.py
python3 ../sim/interfaces.py
python3 ../sim/relay.py
python3 ../entry/transients.py
python3 ../sim/release.py
python3 ../sim/phase.py
(cd ../sim && python3 -m unittest test_capture)
(cd ../firmware && make check)
kicad-cli sch export netlist --format kicadxml -o "$scratch/pins.xml" cam_io.kicad_sch
python3 ../firmware/tests/netlist.py "$scratch/pins.xml"
(cd ../update && python3 -BI flash.py --check-image && python3 -B -m unittest && ./test_remote.sh)
