#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run fsr_usb_ch32x035.elf on the CH32X035 emulator (emu/, Unicorn-based, hash-pinned) and check
# its USB output with ch32emu_smoke.py; the raw byte stream is saved for the Python host tests.
# The CH32X035 counterpart of the RP2040 board's firmware/test/run_emulator_smoke.sh.
#
#   test/run_emulator_smoke.sh                     # uses ../fsr_usb_ch32x035.elf
#   test/run_emulator_smoke.sh path/to/other.elf
#   test/run_emulator_smoke.sh --model             # first validate the emulator itself
#                                                  # (emu/run_emulator_smoke.sh: self-test + TinyUSB example)
#   UPDATE_HOST_DATA=1 test/run_emulator_smoke.sh  # also refresh hardware/host/tests/data/ch32emu_stream.bin
#   CH32EMU_VENV=/dir EMU_DIR=/dir test/run_emulator_smoke.sh
# Needs: python3 >= 3.10 with venv and a C compiler (cc) for the emulator's instruction counter.
# Nothing is installed system-wide. Takes 30-60 s (about 5 s of simulated time).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${1:-}" = "--model" ]; then
    "$HERE/emu/run_emulator_smoke.sh"
    shift
fi
ELF="${1:-$HERE/../fsr_usb_ch32x035.elf}"
EMU_DIR="${EMU_DIR:-$(cd "$HERE/.." && pwd)/build/emu}"
PY="$("$HERE/emu/ensure_venv.sh")"

mkdir -p "$EMU_DIR"
DUMP="$EMU_DIR/stream_dump.bin"
echo "== $(basename "$ELF") on the CH32X035 emulator"
nice -n 10 "$PY" "$HERE/ch32emu_smoke.py" "$ELF" "$DUMP"
echo "raw USB stream saved to $DUMP"
HOST="$(cd "$HERE/../../../host" && pwd)"
if [ "${UPDATE_HOST_DATA:-0}" = 1 ]; then
    cp "$DUMP" "$HOST/tests/data/ch32emu_stream.bin"
    echo "copied to $HOST/tests/data/ch32emu_stream.bin"
fi
echo "check it with the host parser:  (cd $HOST && FSR_EMU_DUMP=$DUMP python3 -m pytest -q tests/test_protocol.py)"
