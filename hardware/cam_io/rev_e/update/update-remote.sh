#!/usr/bin/env bash
# Run from a trusted local build. No compiler or checkout is required on the Pi.
set -euo pipefail
usage() {
    echo "Usage: $0 [user@]host [--port /dev/... | --resume APP_UID | --inspect | --install ISP_UID]" >&2
    exit 2
}
(( $# >= 1 && $# <= 3 )) || usage
[[ -n $1 && $1 != -* ]] || usage
args=--update
if (( $# == 2 )); then
    [[ $2 == --inspect ]] || usage
    args=
elif (( $# == 3 )); then
    # Only interpolate validated arguments into the remote POSIX shell.
    if [[ $2 == --port && $3 =~ ^/dev/[a-zA-Z0-9_./:+-]+$ ]]; then
        args="--update --port $3"
    elif [[ $2 == --resume && $3 =~ ^[a-fA-F0-9]{24}$ ]]; then
        args="--resume $3"
    elif [[ $2 == --install && $3 =~ ^[a-fA-F0-9]{16}$ ]]; then
        args="--install $3"
    else
        usage
    fi
fi
cd "$(dirname "$0")/../.."
files=(host/cam_io.py rev_e/update/flash.py)
if [[ -n $args ]]; then
    python3 -BI rev_e/update/flash.py --check-image
    files+=(rev_e/firmware/build/{cam_io_d.bin,SHA256SUMS})
fi
# Receive the complete bundle before opening USB. Keep the log off the SSH
# channel while programming so a dropped connection cannot send SIGPIPE.
tar -cf - "${files[@]}" |
    ssh -T -o BatchMode=yes -o ConnectTimeout=10 -- "$1" '
        set -eu
        work=$(mktemp -d)
        trap '\''rm -rf -- "$work"'\'' EXIT
        cd "$work"
        tar -xf -
        trap "" HUP
        result=0
        python3 -BI rev_e/update/flash.py '"$args"' </dev/null >log 2>&1 || result=$?
        cat log
        exit "$result"
    '
