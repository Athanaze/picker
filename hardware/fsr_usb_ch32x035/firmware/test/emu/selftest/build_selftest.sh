#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build the emulator self-test with the pinned xPack toolchain (fetched by ../build_tinyusb_example.sh).
#   ./build_selftest.sh [out_dir]      -> prints the ELF path on the last line
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR="${TOOLS_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/fsr_usb_ch32x035-tools}"
GCC="$TOOLS_DIR/xpack-riscv-none-elf-gcc-15.2.0-1/bin/riscv-none-elf-gcc"
[ -x "$GCC" ] || "$HERE/../build_tinyusb_example.sh" >/dev/null
OUT="${1:-$TOOLS_DIR/emu-selftest}"
mkdir -p "$OUT"
"$GCC" -march=rv32imac_zicsr -mabi=ilp32 -Os -g -std=gnu11 -Wall -Wextra -Wno-override-init -Werror \
    -ffreestanding -fno-strict-aliasing -msmall-data-limit=0 -nostdlib -nostartfiles \
    -T "$HERE/selftest.ld" -Wl,--gc-sections -Wl,--no-warn-rwx-segments \
    -o "$OUT/periph_selftest.elf" "$HERE/start.S" "$HERE/periph_selftest.c" -lgcc
echo "$OUT/periph_selftest.elf"
