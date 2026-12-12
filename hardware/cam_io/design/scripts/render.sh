#!/bin/bash
set -euo pipefail
mkdir -p ../media
render_board() {
    local name=$1 w=$2 h=$3 zoom=$4
    shift 4
    kicad-cli pcb render --quality high --width "$w" --height "$h" --zoom "$zoom" --use-board-stackup-colors --output "../media/$name.png" "$@" cam_io.kicad_pcb
}
render_board top 1800 1650 .9
render_board back 1600 1430 .9 --side bottom
render_board assembled 1780 1260 .91 --rotate '-33,0,-24'
render_board ports 1780 1260 1.10 --rotate '-57,0,-161'
python3 scripts/illustrate.py
python3 scripts/copper_preview.py
