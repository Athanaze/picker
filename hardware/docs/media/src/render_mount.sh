#!/usr/bin/env bash
# Render the mechanical figures into docs/media/mechanical/: hero, close-up, front, exploded view,
# print layout, hand-eye camera views (both brackets; fingers open / 30 % / 50 % closed) and a
# turntable (MP4 + GIF).
#
# Run after fsr_usb_ch32x035/mechanical/src/make_all.sh, with the same environment:
#   CAD / WORK / SOARM   as for make_all.sh (WORK holds the hand-frame meshes)
#   PYTHON               python with numpy + trimesh (for export_context.py)
#   VARIANT              hand version to show (default original)
#   FRAMES               turntable frames (default 96), SAMPLES (default 64 stills / 24 turntable)
# Needs blender (Cycles; uses an NVIDIA/AMD GPU when present, else 4 CPU threads), kicad-cli,
# ffmpeg and ImageMagick; optipng (optional) for the lossless PNG squeeze at the end.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
HW=$(cd "$HERE/../../.." && pwd)
MECH=$HW/fsr_usb_ch32x035/mechanical
CAD=${CAD:-${XDG_CACHE_HOME:-$HOME/.cache}/picker-cad}
WORK=${WORK:-$CAD/work}
SOARM=${SOARM:-$CAD/SO-ARM100}
PYTHON=${PYTHON:-python3}
VARIANT=${VARIANT:-original}
FRAMES=${FRAMES:-96}
SAMPLES=${SAMPLES:-64}
OUT=$HW/docs/media/mechanical
M=$WORK/$VARIANT
mkdir -p "$OUT" "$WORK/turntable"
nice -n 10 kicad-cli pcb export glb --drill-origin --subst-models --include-tracks --include-pads \
  --include-zones --include-silkscreen --include-soldermask -f -o "$WORK/pcb.glb" \
  "$HW/fsr_usb_ch32x035/hardware/fsr_usb_ch32x035.kicad_pcb" > /dev/null
# SO-101 wrist and forearm for context: roll 90 deg (back of the hand up), wrist flexed 25 deg
OMP_NUM_THREADS=2 "$PYTHON" -I "$MECH/src/export_context.py" "$SOARM" "$M" 90 -25
B() { nice -n 15 blender -b --factory-startup -P "$HERE/render_mount.py" -- --work "$M" --glb "$WORK/pcb.glb" "$@" \
        2>&1 | grep -a "Cycles device\|render done\|Error\|Traceback" || true; }
B --out "$OUT" --mode hero --res 1600x1200 --samples "$SAMPLES"
B --out "$OUT" --mode closeup --res 1600x1200 --samples "$SAMPLES"
B --out "$OUT" --mode front --res 1600x1200 --samples "$SAMPLES"
B --out "$OUT" --mode exploded --res 1600x1200 --samples "$SAMPLES"
B --out "$OUT" --mode print --mech "$MECH" --res 1600x1000 --samples "$SAMPLES"
# hand-eye camera views: one row per camera bracket (params.CAMERAS), fingers open / 30 % / 50 % closed
rows=()
for C in $("$PYTHON" -I -c "import sys; sys.path.insert(0, '$MECH/src'); import params; print(' '.join(params.CAMERAS))"); do
  for F in 0 3 5; do
    B --out "$WORK" --mode camview --cam "$C" --res 960x720 --samples "$SAMPLES" --name "camview_${C}_$F.png" --finger_pose "$F"
    if [ "$F" = 0 ]; then L="fingers open"; else L="fingers $((F * 10)) %% closed"; fi    # %% : magick escapes %
    magick "$WORK/camview_${C}_$F.png" -gravity NorthWest -fill white -undercolor '#00000099' -font Adwaita-Sans \
      -pointsize 30 -annotate +14+12 " ${C/deg/°} bracket, $L " "$WORK/camview_${C}_${F}_l.png"
  done
  magick "$WORK/camview_${C}_0_l.png" "$WORK/camview_${C}_3_l.png" "$WORK/camview_${C}_5_l.png" +append "$WORK/camrow_$C.png"
  rows+=("$WORK/camrow_$C.png")
done
magick "${rows[@]}" -append -resize 1920x "$OUT/camera_view.png"
rm -f "$WORK"/turntable/frames/f*.png
B --out "$WORK/turntable" --mode turntable --res 960x720 --samples "${TT_SAMPLES:-24}" --frames "$FRAMES"
nice -n 10 ffmpeg -loglevel error -y -framerate 24 -i "$WORK/turntable/frames/f%03d.png" \
  -c:v libx264 -pix_fmt yuv420p -crf 23 -movflags +faststart "$OUT/mount_turntable.mp4"
nice -n 10 ffmpeg -loglevel error -y -framerate 12 -i "$WORK/turntable/frames/f%03d.png" \
  -vf "select='not(mod(n\,2))',setpts=N/12/TB,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" \
  "$OUT/mount_turntable.gif"
# keep every PNG under 1.5 MB (README budget): lossless squeeze (optipng), then shrink the few still too big
for f in "$OUT"/*.png; do
  if command -v optipng > /dev/null; then nice -n 10 optipng -quiet -o2 -strip all "$f"; fi
  while [ "$(stat -c %s "$f")" -gt 1500000 ]; do
    magick "$f" -resize 92% "$f"
    if command -v optipng > /dev/null; then nice -n 10 optipng -quiet -o2 -strip all "$f"; fi
  done
done
ls -la "$OUT"
