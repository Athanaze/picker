#!/bin/bash
# Render all Rev-B visual previews into hardware/fsr_usb_stm32g431/media/:
#   top.png, bottom.png, 3d.png, schematic.png, board_map.png, copper_top_bottom.png, top_annotated.png
set -e
H=$(cd "$(dirname "$0")/.." && pwd)
PCB="$H/fsr_usb_stm32g431.kicad_pcb"
OUT=$(cd "$H/.." && pwd)/media
mkdir -p "$OUT"
r() { kicad-cli pcb render --quality high --background opaque "$@" "$PCB" 2>&1 | grep -E "^Successfully|rror" || true; }
r --side top    --width 1500 --height 1800 --zoom 1.0 -o "$OUT/top.png"
r --side bottom --width 1500 --height 1800 --zoom 1.0 -o "$OUT/bottom.png"
r --side top    --width 1900 --height 1500 --perspective --rotate "-50,0,-20" --zoom 0.9 -o "$OUT/3d.png"
# Schematic preview (A3 landscape)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
kicad-cli sch export svg -o "$T" "$H/fsr_usb_stm32g431.kicad_sch" > /dev/null 2>&1
magick -density 160 "$T"/*.svg -background white -flatten -trim +repage -bordercolor white -border 20 "$OUT/schematic.png"
# Board map, matching-scale filled copper preview & high-level annotated top guide
python3 "$H/scripts/make_board_map.py" 2>&1 | grep -v assert || true
python3 "$H/scripts/make_copper_preview.py"
python3 "$H/scripts/make_top_annotated.py"
ls -lh "$OUT"
