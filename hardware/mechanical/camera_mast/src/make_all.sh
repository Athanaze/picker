#!/usr/bin/env bash
# Rebuild all 14x12 mm carbon-fiber camera mast CAD files (STEP + STL + assembly),
# run trimesh/manifold3d/PrusaSlicer verification, and render Blender Cycles previews.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
MECH="$(cd "$SRC/.." && pwd)"
WORK="${WORK:-/tmp/cf_mast_work}"
PYTHON="${PYTHON:-$HOME/.cache/picker-build/venv-mech/bin/python}"

mkdir -p "$WORK"

echo "=== 1. FreeCAD parametric build (STEP + STL + 2-tube assembly) ==="
OUT="$MECH" WORK="$WORK" freecadcmd "$SRC/build_mast.py"

echo "=== 2. Dimensional, manifold, kinematic sweep & PrusaSlicer verification ==="
"$PYTHON" "$SRC/verify_mast.py" "$MECH" "$WORK"

if command -v blender >/dev/null 2>&1 && [[ "${SKIP_RENDER:-0}" != "1" ]]; then
  echo "=== 3. Blender Cycles studio renders ==="
  blender -b --factory-startup -P "$SRC/render_mast.py" -- \
    --mech "$MECH" --work "$WORK" --out "$MECH/media" --samples "${SAMPLES:-64}" --res "${RES:-1600x1200}"
fi

echo "Done! Outputs written to $MECH"
