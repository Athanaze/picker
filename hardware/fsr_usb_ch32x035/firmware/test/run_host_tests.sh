#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Firmware tests that need no hardware and no cross toolchain:
#   1. C unit tests of the portable core (src/core), host gcc with AddressSanitizer/UBSan
#   2. the core built for Linux (build/host/fsr_host: pty + fake ADC) driven by the shared host
#      library through pyserial: test/test_host_pty.py
#   3. the shared host package's own test suite (hardware/host/tests), which also runs its
#      CH32 pty test against build/host/fsr_host
#   4. the prebuilt firmware image on the CH32X035 emulator: test/test_fw_emulator.py (BOOT and
#      1200-baud touch -> ROM bootloader, REBOOT, power-up through the ROM, USB suspend/resume,
#      restarts mid-scan, 2 kHz streaming) and the smoke
#      test test/ch32emu_smoke.py (the RP2040 board's emulator schedule), whose captured stream is
#      then read by the host parser test; skipped unless the emulator's venv exists
#      (test/run_emulator_smoke.sh creates it; CH32EMU_VENV=... to point elsewhere)
# Needs: make, cc, python3 with pyserial and pytest (e.g. the host package's venv: PYTHON=...).
#
#   test/run_host_tests.sh
#   PYTHON=~/.venvs/fsr/bin/python test/run_host_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="$(dirname "$HERE")"
HOST="$(cd "$FW/../../host" && pwd)"
PY="${PYTHON:-python3}"

echo "== 1. unit tests of the core"
make -C "$FW" --no-print-directory unit host

echo "== 2. firmware core on a pty vs. the host library"
"$PY" -m pytest -q -p no:cacheprovider "$HERE/test_host_pty.py"

echo "== 3. shared host test suite"
(cd "$HOST" && "$PY" -m pytest -q -p no:cacheprovider)

echo "== 4. firmware image on the CH32X035 emulator"
VENV="${CH32EMU_VENV:-${XDG_CACHE_HOME:-$HOME/.cache}/ch32emu-venv}"
SP="$(ls -d "$VENV"/lib/python3*/site-packages 2>/dev/null | head -n 1 || true)"
if [ -n "$SP" ]; then
    PYTHONPATH="$SP" "$PY" -m pytest -q -p no:cacheprovider "$HERE/test_fw_emulator.py"
    mkdir -p "$FW/build/emu"
    LOG="$FW/build/emu/smoke.log"
    if "$VENV/bin/python" "$HERE/ch32emu_smoke.py" "$FW/fsr_usb_ch32x035.elf" "$FW/build/emu/stream_dump.bin" \
        > "$LOG" 2>&1; then
        echo "ch32emu_smoke.py: $(grep -c '^PASS' "$LOG") checks passed, $(tail -n 2 "$LOG" | head -n 1)"
    else
        grep -E '^FAIL' "$LOG" || tail -n 20 "$LOG"
        echo "ch32emu_smoke.py failed, full log: $LOG"
        exit 1
    fi
    (cd "$HOST" && FSR_EMU_DUMP="$FW/build/emu/stream_dump.bin" "$PY" -m pytest -q -p no:cacheprovider \
        tests/test_protocol.py -k real_firmware_stream)
else
    echo "skipped: no emulator venv at $VENV (create it with test/run_emulator_smoke.sh)"
fi
