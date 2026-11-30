#!/bin/bash
# Re-create hardware/renders/{top,bottom,3d}.png with KiCad 10's raytracer (kicad-cli only).
#   bash hardware/scripts/make_renders.sh
# Each render takes ~15 s on all cores; they run one after the other.
set -e
H=$(cd "$(dirname "$0")/.." && pwd)
PCB="$H/fsr_usb_rp2040.kicad_pcb"
OUT="$H/renders"
mkdir -p "$OUT"
r() { kicad-cli pcb render --quality high --background opaque "$@" "$PCB" 2>&1 | grep -E "^Successfully|rror" || true; }
r --side top    --width 1768 --height 1880 -o "$OUT/top.png"
r --side bottom --width 1768 --height 1880 -o "$OUT/bottom.png"
r --side top    --width 1992 --height 1568 --perspective --rotate "-50,0,-20" --zoom 0.85 -o "$OUT/3d.png"
ls -l "$OUT"
