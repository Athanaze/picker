#!/usr/bin/env bash
# Regenerate all STEP + STL parts, run mesh/interference/PrusaSlicer checks, and render Blender figures.
#
#   src/make_all.sh
#
# Environment (optional):
#   CAD     where fetch_cad.sh puts pinned Pollen Robotics AmazingHand CAD
#   AH_MAIN existing AmazingHand checkout at params.MAIN_COMMIT
#   WORK    scratch directory (default $CAD/puck-work)
#   PYTHON  Python interpreter with trimesh, manifold3d, numpy, scipy
#   SKIP_RENDER=1  skip Blender Cycles renders
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PKG=$(dirname "$HERE")
CAD=${CAD:-${XDG_CACHE_HOME:-$HOME/.cache}/picker-cad}
if [ -z "${AH_MAIN:-}" ]; then
  "$HERE/fetch_cad.sh" "$CAD"
  export AH_MAIN="$CAD/AmazingHand"
fi
export WORK=${WORK:-$CAD/puck-work}
export OUT="$PKG"
PYTHON=${PYTHON:-python3}
mkdir -p "$WORK"

echo "== 1/3 Building STEP + STL parts in FreeCAD"
freecadcmd "$HERE/build_puck.py" > "$WORK/build.log" 2>&1 || true
tr '\r\t' '\n\n' < "$WORK/build.log" | grep -a '^\[\|Error\|Exception\|Traceback' || true
if grep -aq "Exception while processing\|Traceback" "$WORK/build.log"; then
  echo "build_puck.py failed — see $WORK/build.log" >&2
  exit 1
fi

echo "== 2/3 Running trimesh + manifold3d + PrusaSlicer 2.9 checks"
"$PYTHON" -I "$HERE/check_fit.py" "$PKG" "$WORK"

if [ "${SKIP_RENDER:-0}" != "1" ]; then
  echo "== 3/3 Rendering Blender Cycles studio figures"
  blender -b --factory-startup -P "$HERE/render_puck.py" -- --pkg "$PKG" --work "$WORK" --samples 96
fi
