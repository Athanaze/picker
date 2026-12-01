#!/usr/bin/env bash
# Regenerate the printable parts (STEP + STL), the fit checks and the printability check.
#
#   src/make_all.sh            (from hardware/mechanical/hand_saddle)
#
# Needs: FreeCAD 1.x (freecadcmd), PrusaSlicer 2.6+ (prusa-slicer), git, python3, and for the
# mesh checks a Python with numpy, scipy, trimesh, manifold3d and rtree (set PYTHON=..., e.g. a
# venv: python3 -m venv ~/.cache/picker-mech && ~/.cache/picker-mech/bin/pip install numpy scipy
# trimesh manifold3d rtree).
#
# Environment (all optional):
#   CAD      where fetch_cad.sh puts the pinned Pollen / SO-ARM100 CAD
#            (default ${XDG_CACHE_HOME:-$HOME/.cache}/picker-cad)
#   AH_MAIN, AH_ENH, SOARM   use existing checkouts instead of fetching
#   PCB_STEP override path to fsr_usb_stm32g431.step
#   WORK     scratch directory (default $CAD/work)
#   VARIANTS hand versions to build (default "original enhanced")
#   PYTHON   interpreter for check_mesh.py (default python3)
#   SKIP_CHECKS=1  only build the parts
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MECH=$(dirname "$HERE")
CAD=${CAD:-${XDG_CACHE_HOME:-$HOME/.cache}/picker-cad}
if [ -z "${AH_MAIN:-}" ] || [ -z "${AH_ENH:-}" ] || [ -z "${SOARM:-}" ]; then
  "$HERE/fetch_cad.sh" "$CAD"
fi
export AH_MAIN=${AH_MAIN:-$CAD/AmazingHand}
export AH_ENH=${AH_ENH:-$CAD/AmazingHand-Enhanced}
SOARM=${SOARM:-$CAD/SO-ARM100}
export WORK=${WORK:-$CAD/work}
export OUT=$MECH
export VARIANTS=${VARIANTS:-"original enhanced"}
PYTHON=${PYTHON:-python3}
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-4} OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-4}
mkdir -p "$WORK"
run() { echo "== $*"; nice -n 10 "$@"; }
log() { tr '\r\t' '\n\n' < "$1" | grep -a '^\[\|^(\[\|Error\|Exception\|Traceback\|WARN' || true; }
fc() {   # freecadcmd exits 0 even when the script raised; look at the log as well
  local script=$1 logf=$2
  run freecadcmd "$script" > "$logf" 2>&1 || true
  log "$logf"
  if grep -aq "Exception while processing\|Traceback" "$logf"; then echo "failed: $script" >&2; exit 1; fi
}

fc "$HERE/build_mount.py" "$WORK/build.log"
[ "${SKIP_CHECKS:-0}" = 1 ] && exit 0
fc "$HERE/check_fit.py" "$WORK/check_fit.log"
run "$PYTHON" -I "$HERE/check_mesh.py" "$WORK" "$SOARM"
run python3 -I "$HERE/slice_check.py" "$MECH" "$WORK" > "$WORK/slice.log"
run python3 -I "$HERE/report.py" "$WORK" "$MECH/checks"
