#!/usr/bin/env bash
# Rebuild all 8 PETG parts + assembly STEP of the 2-DOF 50 cm 3-Rod Ruled-Hyperboloid
# Carbon-Fiber Camera Arm, run trimesh/manifold3d/PrusaSlicer verification, and render
# 4 studio Blender Cycles views + compressed 1200px WebP copies.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
MECH="$(cd "$SRC/.." && pwd)"
WORK="${WORK:-/tmp/hyper_arm_work}"
PYTHON="${PYTHON:-$HOME/.cache/picker-build/venv-mech/bin/python}"

mkdir -p "$WORK"

echo "=== 1. FreeCAD parametric build (8 parts STEP + STL + assembly STEP) ==="
OUT="$MECH" WORK="$WORK" freecadcmd "$SRC/build_arm.py"

echo "=== 2. Dimensional, manifold, zero-overhang & full pan/pitch sweep verification ==="
"$PYTHON" "$SRC/verify_arm.py" "$MECH" "$WORK"

if command -v blender >/dev/null 2>&1 && [[ "${SKIP_RENDER:-0}" != "1" ]]; then
  echo "=== 3. Blender Cycles studio renders + 1200px WebP export ==="
  blender -b --factory-startup -P "$SRC/render_arm.py" -- \
    --mech "$MECH" --work "$WORK" --out "$MECH/media" --samples "${SAMPLES:-64}" --res "${RES:-1600x1200}"
  python3 "$SRC/export_webp.py" "$MECH/media"
fi

echo "Done! Outputs written to $MECH"
