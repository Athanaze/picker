#!/usr/bin/env bash
# Fetch the pinned Pollen Robotics Amazing Hand STEP files read by build_puck.py.
# Third-party CAD (CC BY 4.0) is cached locally and never committed to this repo.
#
#   fetch_cad.sh <cad dir>
set -euo pipefail
CAD=${1:?usage: fetch_cad.sh <cad dir>}
HERE=$(cd "$(dirname "$0")" && pwd)
SHA=$(python3 -I -c "import sys; sys.path.insert(0, '$HERE'); import params; print(params.MAIN_COMMIT)")
DIR="$CAD/AmazingHand"

if [ -d "$DIR/.git" ] && [ "$(git -C "$DIR" rev-parse HEAD 2>/dev/null)" = "$SHA" ]; then
  echo "ok   $DIR @ ${SHA:0:9}"
  exit 0
fi

mkdir -p "$CAD"
if [ ! -d "$DIR/.git" ]; then
  git init -q "$DIR"
  git -C "$DIR" remote add origin https://github.com/pollen-robotics/AmazingHand.git
fi
git -C "$DIR" sparse-checkout set --no-cone "/cad/step/"
git -C "$DIR" fetch -q --depth 1 --filter=blob:none origin "$SHA"
git -C "$DIR" checkout -q --detach FETCH_HEAD
test "$(git -C "$DIR" rev-parse HEAD)" = "$SHA"
echo "got  $DIR @ ${SHA:0:9}"
