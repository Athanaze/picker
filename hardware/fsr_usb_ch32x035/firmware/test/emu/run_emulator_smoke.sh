#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Validation of the virtual CH32X035 itself: the negative controls of the model's own checks
# (selftest_model_checks.py, no build needed), then build TinyUSB's unmodified cdc_msc example
# (pinned, see build_tinyusb_example.sh) and the bare-metal peripheral self-test, run both in the
# emulator: peripheral model checks, then enumeration + CDC echo of the TinyUSB example.
# (The FSR firmware's own smoke test on this emulator is ../run_emulator_smoke.sh.)
#
#   ./run_emulator_smoke.sh                  # all of it: model checks, selftest_periph.py, smoke_tinyusb_cdc.py
#   ./run_emulator_smoke.sh path/to/app.elf  # run the smoke test on another TinyUSB cdc_msc ELF
#   CH32EMU_VENV=/dir TOOLS_DIR=/dir ./run_emulator_smoke.sh
# Needs: python3 >= 3.10 with venv, a C compiler (cc) for the instruction-counter hook,
# and what build_tinyusb_example.sh needs.  Nothing is installed system-wide.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$("$HERE/ensure_venv.sh")"

ELF="${1:-}"
if [ -z "$ELF" ]; then
    echo "== model checks (negative controls)"
    nice -n 10 "$PY" "$HERE/selftest_model_checks.py"
    ELF="$("$HERE/build_tinyusb_example.sh" | tail -n 1)"
    SELFTEST="$("$HERE/selftest/build_selftest.sh" | tail -n 1)"
    echo "== peripheral model self-test"
    nice -n 10 "$PY" "$HERE/selftest_periph.py" "$SELFTEST"
fi
echo "== TinyUSB cdc_msc example"
exec nice -n 10 "$PY" "$HERE/smoke_tinyusb_cdc.py" "$ELF"
