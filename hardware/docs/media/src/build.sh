#!/bin/bash
# Regenerate every figure in docs/media: light and dark theme, SVG and PNG.
# Needs: python3 with matplotlib and Pillow, the "Noto Sans" font, rsvg-convert, and Inkscape
# (Inkscape turns the text of the hand-drawn SVGs into outlines; without it they keep live text).
set -euo pipefail
cd "$(dirname "$0")"
for f in fig_fsr_curve.py fig_cost.py fig_pinout.py fig_signal_chain.py; do
  nice -n 10 python3 -B "$f"
done
