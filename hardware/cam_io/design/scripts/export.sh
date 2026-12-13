#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/rules.py
kicad-cli sch erc --severity-all --exit-code-violations -o erc.txt cam_io.kicad_sch
kicad-cli pcb drc --all-track-errors --schematic-parity --severity-all --exit-code-violations --refill-zones -o drc.txt cam_io.kicad_pcb
kicad-cli pcb export gerbers -o production/gerbers/ --layers F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts --subtract-soldermask --no-x2 --use-drill-file-origin --no-protel-ext cam_io.kicad_pcb
kicad-cli pcb export drill -o production/gerbers/ --format excellon --drill-origin plot --excellon-units mm --excellon-zeros-format decimal --excellon-oval-format alternate --excellon-separate-th cam_io.kicad_pcb
kicad-cli sch export pdf -o production/schematic.pdf cam_io.kicad_sch
kicad-cli pcb export step --force --drill-origin -o production/cam_io.step cam_io.kicad_pcb
