#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Reproducible build of the CH32X035F7P6 FSR firmware (fsr_usb_ch32x035.elf/.bin/.hex).
#
# Downloads (once) exactly pinned tools and sources into $TOOLS_DIR, verifies them (sha256 of the
# toolchain tarball, recorded in the extracted tree and checked on every build; git commit and clean
# tree of each source), builds, runs the static image checks, copies the artifacts next to this
# script, and then runs the C unit tests of the portable core (with ASan/UBSan when the host
# compiler has them).
# Needs: bash, git, curl, tar, make, sha256sum, a host C compiler (unit tests / pty build).
# Installs nothing system-wide, needs no root.
#
#   ./build.sh                    # tools in ~/.cache/fsr_usb_ch32x035-tools
#   TOOLS_DIR=/some/dir ./build.sh
#   ./build.sh --check            # also rebuild from a copy in another directory and compare hashes
#   JOBS=4 ./build.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR="${TOOLS_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/fsr_usb_ch32x035-tools}"
JOBS="${JOBS:-2}"
NAME=fsr_usb_ch32x035

# ---- pinned versions (see VERSIONS.txt) -----------------------------------------------------
XPACK_VER="15.2.0-1"
XPACK_TARBALL="xpack-riscv-none-elf-gcc-${XPACK_VER}-linux-x64.tar.gz"
XPACK_URL="https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/releases/download/v${XPACK_VER}/${XPACK_TARBALL}"
XPACK_SHA256="aaaa8060c914851a3e5ee1ba82cc3d6f80972f90638a05c6e823a37557a33758"

# TinyUSB master with the CH32X035 port (PR #3703, merged 2026-09-27) and the USBFS driver
# regrouping of 2026-11-15; not in a release yet.
TINYUSB_URL="https://github.com/hathach/tinyusb.git"
TINYUSB_COMMIT="befe85e0e07afc0c87ca78598821c461d4229bc5"   # 2026-11-29
# WCH CH32X035 EVT SDK: NOT compiled into the firmware. The firmware uses its own register header
# (src/port_ch32x035/regs/ch32x035.h, written from the reference manual); WCH's ch32x035.h and
# core_riscv.h are only used by `make regcheck`, which builds the image a second time against them and
# requires it to be byte-identical. Commit = the one TinyUSB's tools/get_deps.py pins for this family.
WCH_URL="https://github.com/openwch/ch32x035.git"
WCH_COMMIT="c6253942b29ff2a3f5e2829182a874afffa45881"
# ---------------------------------------------------------------------------------------------

case "$(uname -m)" in
    x86_64) ;;
    aarch64) XPACK_TARBALL="xpack-riscv-none-elf-gcc-${XPACK_VER}-linux-arm64.tar.gz"
             XPACK_URL="${XPACK_URL%/*}/${XPACK_TARBALL}"
             XPACK_SHA256="" ;; # not pinned: checked against xPack's published .sha instead
    *) echo "unsupported host $(uname -m)"; exit 1 ;;
esac

say() { printf '\n== %s\n' "$*"; }
mkdir -p "$TOOLS_DIR/dl"
GCC_DIR="$TOOLS_DIR/xpack-riscv-none-elf-gcc-${XPACK_VER}"
TUSB_DIR="$TOOLS_DIR/tinyusb-${TINYUSB_COMMIT:0:12}"
WCH_DIR="$TOOLS_DIR/ch32x035-${WCH_COMMIT:0:12}"

# 1. toolchain: only ever extracted from a tarball whose sha256 was checked. The extracted tree
# records that sha256 (MARK); a tree without the record (or with another one) is not used as is.
TARBALL="$TOOLS_DIR/dl/$XPACK_TARBALL"
MARK="$GCC_DIR/.fsr-verified-tarball-sha256"
if [ -z "$XPACK_SHA256" ]; then
    [ -s "$TARBALL.sha" ] || curl -fL -o "$TARBALL.sha" "$XPACK_URL.sha"
    XPACK_SHA256="$(cut -d' ' -f1 "$TARBALL.sha")"
fi
tarball_ok() { [ -f "$TARBALL" ] && echo "$XPACK_SHA256  $TARBALL" | sha256sum -c --quiet - >/dev/null 2>&1; }
need_gcc=0
if [ ! -x "$GCC_DIR/bin/riscv-none-elf-gcc" ]; then
    need_gcc=1
elif [ "$(cat "$MARK" 2>/dev/null)" != "$XPACK_SHA256" ]; then
    if tarball_ok; then
        echo "$XPACK_SHA256" > "$MARK" # extracted by an earlier build.sh, which checked this tarball first
    else
        echo "$GCC_DIR has no record of a verified tarball: fetching and extracting it again"
        need_gcc=1
    fi
fi
if [ "$need_gcc" = 1 ]; then
    if ! tarball_ok; then
        say "downloading $XPACK_TARBALL"
        rm -f "$TARBALL"
        for i in 1 2 3 4 5; do
            curl -fL --http1.1 --retry 5 -C - -o "$TARBALL" "$XPACK_URL" && break
            echo "download interrupted, resuming ($i)"
        done
    fi
    echo "$XPACK_SHA256  $TARBALL" | sha256sum -c -
    tar -xzf "$TARBALL" -C "$TOOLS_DIR"
    echo "$XPACK_SHA256" > "$MARK"
fi
"$GCC_DIR/bin/riscv-none-elf-gcc" --version | head -1

# 2. sources at pinned commits (blob-less clones; the WCH repo sparse: EVT/EXAM/SRC only)
fetch() { # dir url commit [sparse paths...]
    local dir="$1" url="$2" commit="$3"; shift 3
    if [ ! -d "$dir/.git" ]; then
        say "cloning $url @ ${commit:0:12}"
        if [ $# -gt 0 ]; then
            git clone --filter=blob:none --no-checkout --sparse "$url" "$dir"
            git -C "$dir" sparse-checkout set "$@"
        else
            git clone --filter=blob:none --no-checkout "$url" "$dir"
        fi
        git -c advice.detachedHead=false -C "$dir" checkout -q "$commit"
    fi
    [ "$(git -C "$dir" rev-parse HEAD)" = "$commit" ] || { echo "$dir: commit mismatch"; exit 1; }
    [ -z "$(git -C "$dir" status --porcelain)" ] || { echo "$dir: local modifications"; exit 1; }
    echo "$(basename "$dir") @ $commit"
}
fetch "$TUSB_DIR" "$TINYUSB_URL" "$TINYUSB_COMMIT"
fetch "$WCH_DIR" "$WCH_URL" "$WCH_COMMIT" EVT/EXAM/SRC

MAKEVARS=(TOOLCHAIN="$GCC_DIR" TINYUSB="$TUSB_DIR" WCH_SDK="$WCH_DIR")

# 3. build + checks
say "building firmware"
rm -rf "$HERE/build/fw"
make -C "$HERE" -j "$JOBS" "${MAKEVARS[@]}" fw
make -C "$HERE" "${MAKEVARS[@]}" fwcheck
make -C "$HERE" "${MAKEVARS[@]}" regcheck

# the firmware is done: copy it before the host-compiler steps, which cannot affect it
cp "$HERE/build/fw/$NAME.elf" "$HERE/build/fw/$NAME.bin" "$HERE/build/fw/$NAME.hex" "$HERE/"
( cd "$HERE" && sha256sum "$NAME.bin" "$NAME.hex" "$NAME.elf" > "$NAME.sha256" )

say "unit tests of the portable core (host compiler)"
if ! make -C "$HERE" unit host; then
    echo "unit tests or the pty build failed with the host compiler (the firmware files above are already"
    echo "built, checked and copied); see the messages above"
    exit 1
fi

if [ "${1:-}" = "--check" ]; then
    say "reproducibility check: clean rebuild from a copy in another directory"
    r="$HERE/build/repro"
    rm -rf "$r"
    mkdir -p "$r/src"
    cp -r "$HERE/src" "$HERE/tools" "$HERE/test" "$HERE/Makefile" "$r/src/"
    make -C "$r/src" -j "$JOBS" "${MAKEVARS[@]}" fw >/dev/null
    ok=1
    for f in "$NAME.bin" "$NAME.elf"; do
        a="$(sha256sum < "$HERE/$f")"; b="$(sha256sum < "$r/src/build/fw/$f")"
        if [ "$a" = "$b" ]; then echo "REPRODUCIBLE: identical $f"; else echo "NOT reproducible: $f"; ok=0; fi
    done
    rm -rf "$r"
    [ "$ok" = 1 ] || exit 1
fi

say "done"
cat "$HERE/$NAME.sha256"
