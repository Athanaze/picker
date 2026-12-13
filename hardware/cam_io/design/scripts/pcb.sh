#!/bin/bash
set -e
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/layout.py "$@"
kicad-cli pcb drc --all-track-errors --exit-code-violations --schematic-parity --severity-all --refill-zones --save-board --output drc.txt cam_io.kicad_pcb
