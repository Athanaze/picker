#!/usr/bin/env bash
# Reproducible build of fsr_usb.uf2.
#
# Downloads (once) exactly pinned tools into $TOOLS_DIR, verifies them, builds
# the firmware and copies fsr_usb.uf2 next to this script.  Needs: bash, git,
# curl, tar/xz, cmake >= 3.13, ninja (or make), a host C/C++ compiler (for
# picotool), sha256sum.  Installs nothing system-wide, needs no root.
#
#   ./build.sh                    # tools in ~/.cache/fsr_usb_rp2040-tools
#   TOOLS_DIR=/some/dir ./build.sh
#   ./build.sh --check            # also rebuild from scratch and compare hashes
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR="${TOOLS_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/fsr_usb_rp2040-tools}"
BUILD_DIR="${BUILD_DIR:-$HERE/build}"
JOBS="${JOBS:-2}"

# ---- pinned versions (see VERSIONS.txt) -----------------------------------
ARM_GCC_VER="14.2.rel1"
ARM_GCC_TARBALL="arm-gnu-toolchain-${ARM_GCC_VER}-x86_64-arm-none-eabi.tar.xz"
ARM_GCC_URL="https://developer.arm.com/-/media/Files/downloads/gnu/${ARM_GCC_VER}/binrel/${ARM_GCC_TARBALL}"
ARM_GCC_SHA256="62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823"

PICO_SDK_TAG="2.3.1"
PICO_SDK_COMMIT="079c6f39023649b154152db30f1d781e884879bc"
TINYUSB_COMMIT="86ad6e56c1700e85f1c5678607a762cfe3aa2f47"

PICOTOOL_TAG="2.3.1"
PICOTOOL_COMMIT="2041936441b48a3cc53ae3da9e805229fe8f4e18"
# ---------------------------------------------------------------------------

case "$(uname -m)" in
    x86_64) ;;
    aarch64) ARM_GCC_TARBALL="arm-gnu-toolchain-${ARM_GCC_VER}-aarch64-arm-none-eabi.tar.xz"
             ARM_GCC_URL="https://developer.arm.com/-/media/Files/downloads/gnu/${ARM_GCC_VER}/binrel/${ARM_GCC_TARBALL}"
             ARM_GCC_SHA256="" ;;   # not pinned: verified against Arm's published .sha256asc instead
    *) echo "unsupported host $(uname -m)"; exit 1 ;;
esac

mkdir -p "$TOOLS_DIR"
GCC_DIR="$TOOLS_DIR/${ARM_GCC_TARBALL%.tar.xz}"
SDK_DIR="$TOOLS_DIR/pico-sdk-$PICO_SDK_TAG"
PT_SRC="$TOOLS_DIR/picotool-$PICOTOOL_TAG-src"
PT_BUILD="$TOOLS_DIR/picotool-$PICOTOOL_TAG-build"
PT_INST="$TOOLS_DIR/picotool-$PICOTOOL_TAG"

say() { printf '\n== %s\n' "$*"; }

# 1. Arm GNU toolchain
if [ ! -x "$GCC_DIR/bin/arm-none-eabi-gcc" ]; then
    say "downloading $ARM_GCC_TARBALL"
    mkdir -p "$TOOLS_DIR/dl"
    curl -fL -A "Mozilla/5.0" -o "$TOOLS_DIR/dl/$ARM_GCC_TARBALL" "$ARM_GCC_URL"
    if [ -z "$ARM_GCC_SHA256" ]; then
        curl -fL -A "Mozilla/5.0" -o "$TOOLS_DIR/dl/$ARM_GCC_TARBALL.sha256asc" "$ARM_GCC_URL.sha256asc"
        ARM_GCC_SHA256="$(cut -d' ' -f1 "$TOOLS_DIR/dl/$ARM_GCC_TARBALL.sha256asc")"
    fi
    echo "$ARM_GCC_SHA256  $TOOLS_DIR/dl/$ARM_GCC_TARBALL" | sha256sum -c -
    tar -xJf "$TOOLS_DIR/dl/$ARM_GCC_TARBALL" -C "$TOOLS_DIR"
fi
"$GCC_DIR/bin/arm-none-eabi-gcc" --version | head -1

# 2. pico-sdk (+ tinyusb submodule only)
if [ ! -d "$SDK_DIR/.git" ]; then
    say "cloning pico-sdk $PICO_SDK_TAG"
    git -c advice.detachedHead=false clone --depth 1 --branch "$PICO_SDK_TAG" \
        https://github.com/raspberrypi/pico-sdk.git "$SDK_DIR"
    git -C "$SDK_DIR" submodule update --init --depth 1 lib/tinyusb
fi
[ "$(git -C "$SDK_DIR" rev-parse HEAD)" = "$PICO_SDK_COMMIT" ] || { echo "pico-sdk commit mismatch"; exit 1; }
[ "$(git -C "$SDK_DIR/lib/tinyusb" rev-parse HEAD)" = "$TINYUSB_COMMIT" ] || { echo "tinyusb commit mismatch"; exit 1; }
echo "pico-sdk $PICO_SDK_TAG @ $PICO_SDK_COMMIT, tinyusb @ $TINYUSB_COMMIT"

# 3. picotool (host tool the SDK uses to turn the ELF into a UF2)
if [ ! -x "$PT_INST/picotool/picotool" ]; then
    say "building picotool $PICOTOOL_TAG"
    if [ ! -d "$PT_SRC/.git" ]; then
        git -c advice.detachedHead=false clone --depth 1 --branch "$PICOTOOL_TAG" \
            https://github.com/raspberrypi/picotool.git "$PT_SRC"
    fi
    [ "$(git -C "$PT_SRC" rev-parse HEAD)" = "$PICOTOOL_COMMIT" ] || { echo "picotool commit mismatch"; exit 1; }
    cmake -S "$PT_SRC" -B "$PT_BUILD" -DPICO_SDK_PATH="$SDK_DIR" -DPICOTOOL_FLAT_INSTALL=1 \
        -DCMAKE_INSTALL_PREFIX="$PT_INST" -DCMAKE_BUILD_TYPE=Release
    cmake --build "$PT_BUILD" -j "$JOBS"
    cmake --install "$PT_BUILD"
fi
"$PT_INST/picotool/picotool" version

build_once() {
    local bdir="$1"
    cmake -S "$HERE" -B "$bdir" -DCMAKE_BUILD_TYPE=Release \
        -DPICO_SDK_PATH="$SDK_DIR" -DPICO_TOOLCHAIN_PATH="$GCC_DIR" \
        -Dpicotool_DIR="$PT_INST/picotool" $(command -v ninja >/dev/null && echo -G Ninja)
    cmake --build "$bdir" -j "$JOBS"
}

say "building firmware"
build_once "$BUILD_DIR"
cp "$BUILD_DIR/fsr_usb.uf2" "$HERE/fsr_usb.uf2"
cp "$BUILD_DIR/fsr_usb.elf" "$HERE/fsr_usb.elf"
( cd "$HERE" && sha256sum fsr_usb.uf2 fsr_usb.elf > fsr_usb.sha256 )
"$GCC_DIR/bin/arm-none-eabi-size" "$HERE/fsr_usb.elf"
"$PT_INST/picotool/picotool" info -a "$HERE/fsr_usb.uf2" || true

if [ "${1:-}" = "--check" ]; then
    say "reproducibility check: clean rebuild in a different directory"
    tmp="$(mktemp -d)"
    build_once "$tmp/b"
    a="$(sha256sum < "$HERE/fsr_usb.uf2")"; b="$(sha256sum < "$tmp/b/fsr_usb.uf2")"
    rm -rf "$tmp"
    if [ "$a" = "$b" ]; then echo "REPRODUCIBLE: identical fsr_usb.uf2"; else echo "NOT reproducible"; exit 1; fi
fi

say "done"
cat "$HERE/fsr_usb.sha256"
