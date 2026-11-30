#!/bin/bash
# Regenerate the whole design from design.py (single source of truth) and re-run every check.
#   scripts/generator/rebuild.sh            schematic -> ERC -> netlist check -> layout -> DRC/production -> CPL check
#   FSR_UPSTREAM=/path/to/downloads scripts/generator/rebuild.sh --lib
#        also rebuilds lib/ and the .kicad_pro from the upstream sources (Raspberry Pi minimal design,
#        KiCad symbol/footprint/3D libraries, EasyEDA models) found in $FSR_UPSTREAM/dl_*.
# Needs: KiCad 10 (kicad-cli) and python3. Writes into hardware/ (the KiCad project files and production/).
set -e
S=$(cd "$(dirname "$0")" && pwd); H=$(cd "$S/../.." && pwd); T=$(mktemp -d)
if [ "$1" = "--lib" ]; then python3 $S/build_lib.py $H > /dev/null; python3 $S/gen_pro.py $H > /dev/null; fi
python3 $S/tooling_hole.py $H > /dev/null
python3 $S/gen_sch.py $H > /dev/null
( cd $H && kicad-cli sch erc --exit-code-violations -o $T/erc.rpt fsr_usb_rp2040.kicad_sch 2>&1 | grep -v assert | head -1 )
( cd $H && kicad-cli sch export netlist --format kicadxml -o $T/net.xml fsr_usb_rp2040.kicad_sch > /dev/null 2>&1 )
python3 $S/check_net.py $T/net.xml | head -1
python3 $S/layout.py $H $T/net.xml | tail -1
python3 $H/scripts/make_production.py | tail -2
python3 $S/cpl_check.py | tail -1
rm -rf $T
