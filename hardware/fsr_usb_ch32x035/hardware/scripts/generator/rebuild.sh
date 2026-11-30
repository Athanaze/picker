#!/bin/bash
# Regenerate the whole design from design.py + layout*.py and re-run every check.
#   scripts/generator/rebuild.sh            schematic -> ERC -> netlist check -> layout -> DRC/production -> CPL check
#   scripts/generator/rebuild.sh --lib      also rebuild lib/ and the project file first; needs the KiCad library
#                                           files from fetch_upstream.sh (in $FSR_UPSTREAM) and, for the switch
#                                           3D model, FreeCAD's freecadcmd
# Needs: KiCad 10 (kicad-cli) and python3. Writes into hardware/ (KiCad project files, production/).
set -e
S=$(cd "$(dirname "$0")" && pwd); H=$(cd "$S/../.." && pwd); T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
if [ "$1" = "--lib" ]; then
  "$S/fetch_upstream.sh"
  python3 "$S/build_lib.py" "$H" > /dev/null
  python3 "$S/gen_pro.py" "$H" > /dev/null
fi
python3 "$S/tooling_hole.py" "$H" > /dev/null
python3 "$S/gen_sch.py" "$H" > /dev/null
( cd "$H" && kicad-cli sch erc --exit-code-violations -o "$T/erc.rpt" fsr_usb_ch32x035.kicad_sch 2>&1 | grep -v assert | head -1 )
( cd "$H" && kicad-cli sch export netlist --format kicadxml -o "$T/net.xml" fsr_usb_ch32x035.kicad_sch > /dev/null 2>&1 )
( cd "$S" && python3 check_net.py "$T/net.xml" | head -1 )
python3 "$S/layout.py" "$H" "$T/net.xml" | tail -2
python3 "$H/scripts/make_production.py" | tail -3
( cd "$S" && python3 jlc_rot.py > "$T/rot.txt" && python3 cpl_check.py | tail -1 )
