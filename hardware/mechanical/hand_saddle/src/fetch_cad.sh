#!/usr/bin/env bash
# Fetch the third-party CAD the mount scripts read, pinned to the commits in params.py.
# Nothing of it is stored in this repository.
#
#   fetch_cad.sh <cad dir>
#
#   <cad dir>/AmazingHand           pollen-robotics/AmazingHand, main     (cad/step only)
#   <cad dir>/AmazingHand-Enhanced  pollen-robotics/AmazingHand, branch Amazing-Hand-Enhanced
#                                   (AmazingHand_Enhanced/cad/Step only)
#   <cad dir>/SO-ARM100             TheRobotStudio/SO-ARM100 (Simulation/SO101 only)
#
# Licences: Amazing Hand mechanical design CC BY 4.0 and code Apache-2.0 (Pollen Robotics);
# SO-ARM100 Apache-2.0 (TheRobotStudio). Needs git >= 2.27 (sparse checkout, partial clone).
set -euo pipefail
CAD=${1:?usage: fetch_cad.sh <cad dir>}
HERE=$(cd "$(dirname "$0")" && pwd)
commit() { python3 -I -c "import sys; sys.path.insert(0, '$HERE'); import params; print(params.$1)"; }

fetch() {   # dir url commit sparse-path
  local dir=$1 url=$2 sha=$3 path=$4
  if [ -e "$dir" ] && [ ! -d "$dir/.git" ]; then
    echo "error: $dir exists and is not a git checkout; move it away or pass another <cad dir>" >&2
    exit 1
  fi
  if [ -d "$dir/.git" ] && [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" = "$sha" ]; then
    echo "ok   $dir @ ${sha:0:9}"
    return
  fi
  if [ ! -d "$dir/.git" ]; then
    git init -q "$dir"
    git -C "$dir" remote add origin "$url"
  fi
  git -C "$dir" sparse-checkout set --no-cone "$path"
  git -C "$dir" fetch -q --depth 1 --filter=blob:none origin "$sha"
  git -C "$dir" checkout -q --detach FETCH_HEAD
  test "$(git -C "$dir" rev-parse HEAD)" = "$sha"
  echo "got  $dir @ ${sha:0:9}"
}

mkdir -p "$CAD"
fetch "$CAD/AmazingHand" https://github.com/pollen-robotics/AmazingHand.git "$(commit MAIN_COMMIT)" "/cad/step/"
fetch "$CAD/AmazingHand-Enhanced" https://github.com/pollen-robotics/AmazingHand.git "$(commit ENH_COMMIT)" "/AmazingHand_Enhanced/cad/Step/"
fetch "$CAD/SO-ARM100" https://github.com/TheRobotStudio/SO-ARM100.git "$(commit SOARM_COMMIT)" "/Simulation/SO101/"
