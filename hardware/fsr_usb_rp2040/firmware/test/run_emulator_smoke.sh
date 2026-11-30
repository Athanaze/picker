#!/usr/bin/env bash
# Run fsr_usb.uf2 in the rp2040js emulator (pinned v1.4.3) and check its USB
# output; optionally feed the captured byte stream to the Python host tests.
#
#   ./run_emulator_smoke.sh                 # uses ../fsr_usb.uf2
#   EMU_DIR=/some/dir ./run_emulator_smoke.sh path/to/other.uf2
# Needs: git, node >= 18, npm.  Nothing is installed globally.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UF2="${1:-$HERE/../fsr_usb.uf2}"
EMU_DIR="${EMU_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/fsr_usb_rp2040-tools/emu}"
RPJS_TAG="v1.4.3"
RPJS_COMMIT="a4068f7b65aafd313a9bf41c1256252f7a0df0c6"
RPJS="$EMU_DIR/rp2040js-${RPJS_TAG#v}"

mkdir -p "$EMU_DIR"
if [ ! -d "$RPJS/.git" ]; then
    git -c advice.detachedHead=false clone --depth 1 --branch "$RPJS_TAG" https://github.com/wokwi/rp2040js.git "$RPJS"
fi
[ "$(git -C "$RPJS" rev-parse HEAD)" = "$RPJS_COMMIT" ] || { echo "rp2040js commit mismatch"; exit 1; }
if [ ! -x "$RPJS/node_modules/.bin/tsx" ]; then
    (cd "$RPJS" && npm ci --ignore-scripts --no-audit --no-fund)
fi

DUMP="$EMU_DIR/stream_dump.bin"
(cd "$RPJS" && TSX_TSCONFIG_PATH="$RPJS/tsconfig.json" "$RPJS/node_modules/.bin/tsx" \
    "$HERE/rp2040js_smoke.mts" "$RPJS" "$UF2" "$DUMP")
echo "raw USB stream saved to $DUMP"
echo "check it with the host parser:  (cd $(cd "$HERE/../../../host" && pwd) && FSR_EMU_DUMP=$DUMP python3 -m pytest -q)"
