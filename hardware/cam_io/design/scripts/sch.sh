#!/bin/bash
set -e
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/design.py
python3 scripts/library.py
python3 scripts/gen_pro.py .
python3 scripts/gen_sch.py .
kicad-cli sch erc --severity-all --exit-code-violations -o erc.txt cam_io.kicad_sch
kicad-cli sch export netlist --format kicadxml -o layout.xml cam_io.kicad_sch
