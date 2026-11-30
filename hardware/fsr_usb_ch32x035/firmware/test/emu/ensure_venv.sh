#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Create (once) the emulator's private venv with the hash-pinned Unicorn wheel (requirements.txt)
# and print the path of its python. Used by run_emulator_smoke.sh here and in ../.
#
#   PY="$(emu/ensure_venv.sh)"           # venv in ~/.cache/ch32emu-venv
#   CH32EMU_VENV=/some/dir emu/ensure_venv.sh
# Needs python3 >= 3.10 with venv. Nothing is installed system-wide.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${CH32EMU_VENV:-${XDG_CACHE_HOME:-$HOME/.cache}/ch32emu-venv}"

if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV" >&2
fi
if ! "$VENV/bin/python" -c "import unicorn, sys; sys.exit(unicorn.__version__ != '2.1.4')" 2>/dev/null; then
    "$VENV/bin/pip" install -q --require-hashes --only-binary=:all: -r "$HERE/requirements.txt" >&2
fi
echo "$VENV/bin/python"
