#!/usr/bin/env bash
# Offline checks of the release files. The thermal mesh rerun is separate.
set -euo pipefail
cd "$(dirname "$0")"
unset PYTHONOPTIMIZE
export PYTHONDONTWRITEBYTECODE=1
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
kicad-cli sch erc --severity-all --exit-code-violations -o "$scratch/erc" ring.kicad_sch >/dev/null
kicad-cli pcb drc --refill-zones --all-track-errors --schematic-parity --severity-all --exit-code-violations -o "$scratch/drc" ring.kicad_pcb >/dev/null
echo "KiCad $(kicad-cli version) passed ERC and DRC with schematic parity and zone refill."
python3 verify.py
python3 check_artwork.py
python3 costs.py
python3 analyze.py
python3 power.py
python3 mass.py
python3 template.py
export PYTHONPATH="${FREECAD_LIB:-/usr/lib/freecad/lib}"
"${FREECAD_PYTHON:-/usr/bin/python3}" fit.py
(cd diffuser && "${FREECAD_PYTHON:-/usr/bin/python3}" build.py --check --assembly ../ring.step)
sha256sum -c release.sha256 --quiet
echo "Release hashes match the exported board, schematic, models, renders and machine files."
