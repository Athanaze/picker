#!/bin/bash
# Re-create hardware/renders/{top,bottom,3d}.png (KiCad 10 raytracer), schematic.png (kicad-cli + ImageMagick) and
# board_map.png (make_board_map.py: KiCad's Python module + matplotlib).
#   bash hardware/scripts/make_renders.sh
# Each board render takes some seconds on all cores; they run one after the other.
set -e
H=$(cd "$(dirname "$0")/.." && pwd)
PCB="$H/fsr_usb_ch32x035.kicad_pcb"
OUT="$H/renders"
mkdir -p "$OUT"
r() { kicad-cli pcb render --quality high --background opaque "$@" "$PCB" 2>&1 | grep -E "^Successfully|rror" || true; }
r --side top    --width 1500 --height 1900 --zoom 1.0 -o "$OUT/top.png"
r --side bottom --width 1500 --height 1900 --zoom 1.0 -o "$OUT/bottom.png"
r --side top    --width 1900 --height 1500 --perspective --rotate "-50,0,-20" --zoom 0.9 -o "$OUT/3d.png"
# schematic as a picture for the README (the PDF in production/ is the reference)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
kicad-cli sch export svg -o "$T" "$H/fsr_usb_ch32x035.kicad_sch" > /dev/null 2>&1
magick -density 160 "$T"/*.svg -background white -flatten -trim +repage -bordercolor white -border 20 "$OUT/schematic.png"
# board map with reference designators (the silkscreen has no room for them)
python3 "$H/scripts/make_board_map.py" 2>&1 | grep -v assert || true
ls -l "$OUT"
