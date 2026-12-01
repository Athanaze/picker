#!/bin/bash
# Regenerate the light figures in docs/media: the plots and diagrams (light and dark theme, SVG and PNG),
# the emulator-grasp figure (from the stored capture in data/) and the terminal GIFs (from the stored
# sessions in data/).
# Needs: python3 with matplotlib and Pillow, the "Noto Sans" font, rsvg-convert, and Inkscape
# (Inkscape turns the text of the hand-drawn SVGs into outlines; without it they keep live text).
#
# The heavier pipelines are separate:
#   render_board.sh          KiCad renders, turntable, schematic SVG/PNG and board.stl of the CH32X035 board
#   render_mount.sh          Blender renders of the mount (after fsr_usb_ch32x035/mechanical/src/make_all.sh)
#   emu_capture.py           re-run the firmware on the emulator to refresh data/emu_grasp_capture.txt
#                            (emulator venv: fsr_usb_ch32x035/firmware/test/emu/ensure_venv.sh)
#   term_demo.py record      re-record the terminal sessions (emulator venv + fsr-hand)
set -euo pipefail
cd "$(dirname "$0")"
for f in fig_fsr_curve.py fig_cost.py fig_pinout.py fig_signal_chain.py fig_emu_grasp.py; do
  nice -n 10 python3 -B "$f"
done
nice -n 10 python3 -B term_demo.py render
