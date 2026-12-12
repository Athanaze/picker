#!/usr/bin/env bash
# Test the exact transport, payload and remote shell locally. No network or USB.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/work"
export TMPDIR="$tmp/work" PYTHON
PYTHON=$(command -v python3)
cat >"$tmp/ssh" <<'SH'
#!/bin/sh
set -eu
test "$1 $2 $3 $4 $5 $6 $7" = "-T -o BatchMode=yes -o ConnectTimeout=10 -- pi@test"
exec sh -c "$8"
SH
cat >"$tmp/python3" <<'SH'
#!/bin/sh
set -eu
test "$1 $2" = "-I firmware/flash.py"
shift 2
test "$*" = "$EXPECTED"
"$PYTHON" -I -c 'import sys; sys.path.insert(0,"firmware"); import flash; flash.image()'
exit "$RESULT"
SH
chmod +x "$tmp/ssh" "$tmp/python3"
export PATH="$tmp:$PATH"
check() {
    export EXPECTED="$1" RESULT="$2"
    shift 2
    local rc=0
    ./update-remote.sh pi@test "$@" >"$tmp/log" || rc=$?
    [[ $rc == "$RESULT" ]]
    grep -q 'valid Cortex-M0' "$tmp/log"
    [[ -z $(ls -A "$TMPDIR") ]]
}
check '--update' 0
check '--update --port /dev/serial/by-id/camera' 17 --port /dev/serial/by-id/camera
check '--resume 12345678ABCDEF0012345678' 0 --resume 12345678ABCDEF0012345678
if ./update-remote.sh pi@test --port '/dev/fake; exit 0' 2>/dev/null; then exit 1; fi
if ./update-remote.sh pi@test --write 2>/dev/null; then exit 1; fi
echo 'OK SSH payload, port selection, resume, argument checks, exit status and cleanup'
