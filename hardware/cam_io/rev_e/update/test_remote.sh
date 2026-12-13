#!/usr/bin/env bash
# Exercise both shells, staging, and error propagation with no SSH or USB access.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export PATH="$tmp:$PATH"
export TMPDIR="$tmp"
cat > "$tmp/ssh" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ $1 == -T && $6 == -- && $7 == pi@offline ]]
# Substitute a harmless checker on the simulated robot for the USB command.
command=$8
command=$(printf '%s\n' "$command" | sed 's|python3 -BI rev_e/update/flash.py|mock-pi|')
[[ $command != "$8" && $command != *flash.py* ]] || exit 97
sh -c "$command"
MOCK
cat > "$tmp/mock-pi" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ -r host/cam_io.py && -r rev_e/update/flash.py ]]
[[ $* == "$EXPECTED" ]]
if [[ -n $* ]]; then
    python3 -BI rev_e/update/flash.py --check-image
else
    [[ ! -e rev_e/firmware/build/cam_io_d.bin ]]
fi
echo "Mock arguments $*"
exit "$RESULT"
MOCK
chmod +x "$tmp/ssh" "$tmp/mock-pi"
export RESULT=0
EXPECTED='' ./update-remote.sh pi@offline --inspect
EXPECTED=--update ./update-remote.sh pi@offline
EXPECTED='--update --port /dev/ttyACM0' ./update-remote.sh pi@offline --port /dev/ttyACM0
EXPECTED='--install 0011223344556677' ./update-remote.sh pi@offline --install 0011223344556677
EXPECTED='--resume 00112233445566778899aabb' ./update-remote.sh pi@offline --resume 00112233445566778899aabb
status=0
RESULT=9 EXPECTED=--update ./update-remote.sh pi@offline || status=$?
[[ $status == 9 ]]
status=0
./update-remote.sh pi@offline --port '/dev/foo$(exit 1)' 2>/dev/null || status=$?
[[ $status == 2 ]]
[[ -z $(find "$tmp" -mindepth 1 -type d) ]]
echo "SSH wrapper checks passed"
