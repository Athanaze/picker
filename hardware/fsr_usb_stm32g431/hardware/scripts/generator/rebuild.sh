#!/bin/bash
# Regenerate the entire fsr_usb_stm32g431 (Rev-B) design from design.py + layout*.py and run all verifiers.
#   scripts/generator/rebuild.sh            schematic -> ERC -> netlist -> layout -> DRC/production -> CPL & copper checks
#   scripts/generator/rebuild.sh --lib      also rebuild lib/ (symbols, footprints, 3D STEP models) and project files first
# Needs: KiCad 10 (kicad-cli) and python3 (plus freecadcmd if --lib is passed).
set -euo pipefail
S=$(cd "$(dirname "$0")" && pwd); H=$(cd "$S/../.." && pwd); T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
if [ "${1:-}" = "--lib" ]; then
  python3 "$S/build_lib.py" "$H" > /dev/null
  python3 "$S/gen_pro.py" "$H" > /dev/null
fi
python3 "$S/tooling_hole.py" "$H" > /dev/null
python3 "$S/gen_sch.py" "$H" > /dev/null
( cd "$H" && kicad-cli sch erc --severity-all --exit-code-violations -o "$T/erc.rpt" fsr_usb_stm32g431.kicad_sch 2>&1 | { grep -v assert || true; } | head -1 )
( cd "$H" && kicad-cli sch export netlist --format kicadxml -o "$T/net.xml" fsr_usb_stm32g431.kicad_sch > /dev/null 2>&1 )
( cd "$S" && python3 check_net.py "$T/net.xml" | head -1 )
python3 "$S/layout.py" "$H" "$T/net.xml" | tail -2
python3 "$H/scripts/make_production.py"
python3 "$S/check_copper_continuity.py" "$H/fsr_usb_stm32g431.kicad_pcb" | tail -4
( cd "$S" && python3 jlc_rot.py > "$T/rot.txt" && python3 cpl_check.py | tail -2 )
python3 "$H/scripts/verify_pinouts_and_polarity.py" | tail -3
