#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Board figures for the READMEs, from the KiCad 10 project of the CH32X035 board:
#   docs/media/board/board_{hero,top,bottom,connectors,closeup,edges}.png   KiCad raytracer stills
#   docs/media/board/board_turntable.{mp4,gif}                             turntable (72 frames)
#   docs/media/board/schematic.{svg,png}                                   the schematic
#   docs/media/board/board.stl                                             light 3D model for GitHub's STL viewer
#
#   bash hardware/docs/media/src/render_board.sh [stills] [turntable] [schematic] [model]   (default: all)
#
# Environment: WORK (scratch dir, default ${XDG_CACHE_HOME:-~/.cache}/picker-media/board),
#   FRAMES (turntable frames, default 72), CPUS (e.g. "0-3": pin the raytracer to these cores; default all),
#   REUSE=1 (turntable: re-use the raw frames already in WORK, only re-compose and re-encode).
# Needs kicad-cli 10, ImageMagick 7 (magick), ffmpeg; optipng (optional, lossless PNG squeeze);
# blender (only for "model": it decimates the STL).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
HW=$(cd "$HERE/../../.." && pwd)
PRJ=$HW/fsr_usb_ch32x035/hardware
PCB=$PRJ/fsr_usb_ch32x035.kicad_pcb
SCH=$PRJ/fsr_usb_ch32x035.kicad_sch
OUT=$HW/docs/media/board
WORK=${WORK:-${XDG_CACHE_HOME:-$HOME/.cache}/picker-media/board}
FRAMES=${FRAMES:-72}
mkdir -p "$OUT" "$WORK"
WHAT=${*:-stills turntable schematic model}

PIN=()
if [ -n "${CPUS:-}" ] && command -v taskset > /dev/null; then PIN=(taskset -c "$CPUS"); fi
# one raytraced render; transparent background, so the board sits on GitHub's light or dark page
render() { "${PIN[@]}" nice -n 15 kicad-cli pcb render --quality high --background transparent --use-board-stackup-colors "$@" "$PCB" \
             2>&1 | grep -E "rror" || true; }
# crop to the board (+ its shadow), add a transparent margin, squeeze losslessly
finish() { magick "$1" -trim +repage -bordercolor none -border "${3:-24}" ${4:-} "$2"
           if command -v optipng > /dev/null; then nice -n 10 optipng -quiet -o2 -strip all "$2"; fi; }

if [[ " $WHAT " == *" stills "* ]]; then
  echo "stills"
  render --perspective --rotate "-50,0,-35" --zoom 0.8 -w 2000 -h 1500 -o "$WORK/hero.png"
  finish "$WORK/hero.png" "$OUT/board_hero.png" 24 "-resize 1400x"
  render --side top --zoom 1.0 -w 1200 -h 1500 -o "$WORK/top.png"
  finish "$WORK/top.png" "$OUT/board_top.png" 20 "-resize x900"
  render --side bottom --zoom 1.0 -w 1200 -h 1500 -o "$WORK/bottom.png"
  finish "$WORK/bottom.png" "$OUT/board_bottom.png" 20 "-resize x900"
  # low angle from the rear-right: side-entry GH openings of F3/F4 and the USB-C receptacle
  render --rotate "-70,0,-40" --zoom 1.05 -w 1800 -h 1100 -o "$WORK/connectors.png"
  finish "$WORK/connectors.png" "$OUT/board_connectors.png" 24 "-resize 1400x"
  # close-up of the CH32X035, the BOOT button and the ESD array
  render --rotate "-48,0,-30" --zoom 2.3 -w 1600 -h 1200 -o "$WORK/closeup.png"
  finish "$WORK/closeup.png" "$OUT/board_closeup.png" 0 "-resize 1200x"
  # edge views (orthographic): rear edge (USB-C) above, left edge (F1, F2 openings) below
  render --side front --zoom 2.4 -w 2400 -h 900 -o "$WORK/edge_rear.png"
  render --side left --zoom 2.4 -w 2400 -h 900 -o "$WORK/edge_left.png"
  magick \( "$WORK/edge_rear.png" -trim +repage \) \( "$WORK/edge_left.png" -trim +repage \) \
    -background none -gravity center -splice 0x40 -append "$WORK/edges.png"
  finish "$WORK/edges.png" "$OUT/board_edges.png" 20 "-resize 1200x>"
fi

if [[ " $WHAT " == *" turntable "* ]]; then
  echo "turntable: $FRAMES frames"
  F=$WORK/turntable
  mkdir -p "$F"
  rm -f "$F"/f*.png
  for ((i = 0; i < FRAMES; i++)); do
    r=$(printf '%s/r%03d.png' "$F" "$i")       # transparent raw frame, kept: REUSE=1 only re-composes
    if [ "${REUSE:-0}" != 1 ] || [ ! -s "$r" ]; then
      a=$(( (i * 360 + FRAMES / 2) / FRAMES ))
      render --perspective --rotate "-58,0,$((a - 30))" --zoom 0.95 -w 1280 -h 960 -o "$r"
    fi
    # flat light-grey backdrop: reads on GitHub's light and dark pages, and keeps the GIF small
    magick -size 1280x960 xc:'#e8eaed' \( "$r" -gravity center -background none -extent 1280x960 \) -composite \
      "$(printf '%s/f%03d.png' "$F" "$i")"
  done
  # MP4: two turns, 18 frames/s (4 s per turn); GIF: one turn, 560 px, 14 frames/s, 96-colour palette
  nice -n 10 ffmpeg -loglevel error -y -stream_loop 1 -framerate 18 -i "$F/f%03d.png" \
    -c:v libx264 -preset slow -crf 22 -pix_fmt yuv420p -movflags +faststart "$OUT/board_turntable.mp4"
  nice -n 10 ffmpeg -loglevel error -y -framerate 14 -i "$F/f%03d.png" \
    -vf "scale=560:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" \
    "$OUT/board_turntable.gif"
fi

if [[ " $WHAT " == *" schematic "* ]]; then
  echo "schematic"
  S=$WORK/sch
  rm -rf "$S"; mkdir -p "$S"
  kicad-cli sch export svg --exclude-drawing-sheet -o "$S" "$SCH" > /dev/null 2>&1
  # fixed title instead of KiCad's export timestamp, so a re-export of an unchanged schematic is byte-identical
  sed -E 's|<title>SVG Image created as [^<]*</title>|<title>picker FSR hand sensor (CH32X035F7P6) schematic</title>|' "$S"/*.svg > "$OUT/schematic.svg"
  magick -density 220 "$OUT/schematic.svg" -background white -flatten -trim +repage -bordercolor white -border 30 \
    -resize '2400x>' "$OUT/schematic.png" 2> /dev/null
  if command -v optipng > /dev/null; then nice -n 10 optipng -quiet -o2 -strip all "$OUT/schematic.png"; fi
fi

if [[ " $WHAT " == *" model "* ]]; then
  echo "model"
  nice -n 10 kicad-cli pcb export stl --drill-origin --subst-models -f -o "$WORK/board_full.stl" "$PCB" > /dev/null
  # decimate to < 2 MB (GitHub shows STL files in a 3D viewer); board frame: origin at the rear-left corner, mm
  nice -n 15 blender -b --factory-startup -P "$HERE/decimate_stl.py" -- "$WORK/board_full.stl" "$OUT/board.stl" 36000 \
    2>&1 | grep -a -E "faces|Error|Traceback" || true
fi
ls -la "$OUT"
