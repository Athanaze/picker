#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build TinyUSB's UNMODIFIED examples/device/cdc_msc for the CH32X035 (BSP ch32x035,
# board weact_ch32x035_core_board) - the upstream firmware the emulator is validated with.
#
# Everything is pinned and fetched into $TOOLS_DIR (nothing is installed system-wide), the same
# directory and toolchain as ../../build.sh (the toolchain is downloaded only once):
#   xPack riscv-none-elf-gcc 15.2.0-1 (sha256 checked), TinyUSB and the WCH ch32x035 SDK
#   at the commits below (the SDK commit is the one TinyUSB's tools/get_deps.py pins).
# The same toolchain/TinyUSB/SDK pins are used by the FSR firmware (../../Makefile).
#
#   ./build_tinyusb_example.sh            # prints the path of cdc_msc.elf on the last line
#   TOOLS_DIR=/some/dir ./build_tinyusb_example.sh
# Needs: bash, git, curl, tar, make, sha256sum.
set -euo pipefail

TOOLS_DIR="${TOOLS_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/fsr_usb_ch32x035-tools}"
JOBS="${JOBS:-4}"

GCC_VER="15.2.0-1"
GCC_TARBALL="xpack-riscv-none-elf-gcc-${GCC_VER}-linux-x64.tar.gz"
GCC_URL="https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/releases/download/v${GCC_VER}/${GCC_TARBALL}"
GCC_SHA256="aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"

TINYUSB_URL="https://github.com/hathach/tinyusb.git"
TINYUSB_COMMIT="befe85e0e07afc0c87ca78598821c461d4229bc5"   # master, 2026-11-29
WCH_SDK_URL="https://github.com/openwch/ch32x035.git"
WCH_SDK_COMMIT="c6253942b29ff2a3f5e2829182a874afffa45881"   # pinned by TinyUSB tools/get_deps.py

[ "$(uname -m)" = "x86_64" ] || { echo "only x86_64 Linux hosts are pinned here"; exit 1; }
mkdir -p "$TOOLS_DIR"
GCC_DIR="$TOOLS_DIR/xpack-riscv-none-elf-gcc-${GCC_VER}"
# a separate full TinyUSB tree (examples + BSP + the SDK inside it, as TinyUSB's make expects);
# the firmware build keeps its own checkout
TUSB_DIR="$TOOLS_DIR/emu-tinyusb-${TINYUSB_COMMIT:0:12}"
OUT_DIR="$TOOLS_DIR/emu-example-cdc_msc"

say() { printf '\n== %s\n' "$*" >&2; }

# 1. toolchain
if [ ! -x "$GCC_DIR/bin/riscv-none-elf-gcc" ]; then
    say "downloading $GCC_TARBALL"
    dl="$TOOLS_DIR/dl-xpack-riscv-${GCC_VER}"
    mkdir -p "$dl"
    [ -f "$dl/$GCC_TARBALL" ] || curl -fL -o "$dl/$GCC_TARBALL" "$GCC_URL"
    echo "$GCC_SHA256  $dl/$GCC_TARBALL" | sha256sum -c - >&2
    tar -xzf "$dl/$GCC_TARBALL" -C "$TOOLS_DIR"
fi
"$GCC_DIR/bin/riscv-none-elf-gcc" --version | head -1 >&2

# 2. TinyUSB + WCH SDK at pinned commits (shallow fetch of exactly that commit)
fetch() {  # url commit dir [sparse paths...]
    local url="$1" commit="$2" dir="$3"; shift 3
    if [ ! -d "$dir/.git" ]; then
        git init -q "$dir"
        git -C "$dir" remote add origin "$url"
        if [ $# -gt 0 ]; then git -C "$dir" sparse-checkout set --no-cone "$@"; fi
        git -C "$dir" fetch -q --depth 1 --filter=blob:none origin "$commit"
        git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
    fi
    [ "$(git -C "$dir" rev-parse HEAD)" = "$commit" ] || { echo "$dir: commit mismatch"; exit 1; }
    # "unmodified upstream": no local change and no stray file in the tree (ignored files are fine)
    [ -z "$(git -C "$dir" status --porcelain)" ] || { echo "$dir: modified (git status not clean)"; exit 1; }
}
say "TinyUSB @ $TINYUSB_COMMIT, ch32x035 SDK @ $WCH_SDK_COMMIT"
fetch "$TINYUSB_URL" "$TINYUSB_COMMIT" "$TUSB_DIR"
fetch "$WCH_SDK_URL" "$WCH_SDK_COMMIT" "$TUSB_DIR/hw/mcu/wch/ch32x035" '/EVT/EXAM/SRC/*'

# 3. build (TinyUSB's own make system, unmodified)
say "building examples/device/cdc_msc"
nice -n 10 make -s -C "$TUSB_DIR/examples/device/cdc_msc" -j"$JOBS" \
    BOARD=weact_ch32x035_core_board BUILD="$OUT_DIR" \
    CROSS_COMPILE="$GCC_DIR/bin/riscv-none-elf-" all >&2
ELF="$OUT_DIR/cdc_msc.elf"
[ -f "$ELF" ] || { echo "build failed: no $ELF"; exit 1; }
"$GCC_DIR/bin/riscv-none-elf-size" "$ELF" >&2
echo "$ELF"
