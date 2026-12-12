#!/usr/bin/env bash
# Run from a trusted checkout. The remote computer needs Python and dfu-util,
# not a compiler, Git, a clone, or a persistent network service.
set -euo pipefail
usage() {
    echo "Usage: $0 [user@]host [--port /dev/… | --resume 24_HEX_DIGIT_CAM_UID]" >&2
    exit 2
}
[[ $# == 1 || $# == 3 ]] || usage
[[ -n $1 && $1 != -* ]] || usage
args=--update
if [[ $# == 3 ]]; then
    # Only interpolate validated values in the remote POSIX shell command.
    if [[ $2 == --port && $3 =~ ^/dev/[a-zA-Z0-9_./:+-]+$ ]]; then
        args="--update --port $3"
    elif [[ $2 == --resume && $3 =~ ^[a-fA-F0-9]{24}$ ]]; then
        args="--resume $3"
    else
        usage
    fi
fi
cd "$(dirname "$0")/.."
# Acquire the complete bundle before any USB access. Keep the updater's
# stdio local during programming so a lost SSH connection cannot break a
# flash write via SIGPIPE. Return the installer's status and remove the copy.
tar -cf - firmware/flash.py firmware/tests/check_image.py host/cam_io.py \
    firmware/release/{cam_io.bin,SHA256SUMS} |
    ssh -T -o BatchMode=yes -o ConnectTimeout=10 -- "$1" '
        set -eu
        work=$(mktemp -d)
        trap '\''rm -rf -- "$work"'\'' EXIT
        cd "$work"
        tar -xf -
        trap "" HUP
        result=0
        python3 -I firmware/flash.py '"$args"' </dev/null >log 2>&1 || result=$?
        cat log
        exit "$result"
    '
