#!/usr/bin/env bash
# One-shot headless Tailscale enrollment for Raspberry Pi.
# Installed to: /usr/local/sbin/picker-tailscale-bootstrap.sh
# Triggered by: /etc/systemd/system/picker-tailscale-bootstrap.service
#
# Security guarantees:
# - Never prints or logs the authkey.
# - Securely overwrites & removes /etc/picker/tailscale.authkey immediately
#   after successfully joining the tailnet, then disables its own systemd unit.
# - Exits non-zero if offline so systemd retries cleanly every 15s until Wi-Fi
#   or Ethernet gains internet connectivity.

set -euo pipefail
umask 077

KEY_FILE="/etc/picker/tailscale.authkey"
ENV_FILE="/etc/picker/tailscale-bootstrap.env"
TS_BIN="/usr/local/bin/tailscale"
SOCK_PATH="/run/tailscale/tailscaled.sock"

if [[ ! -x "$TS_BIN" ]]; then
  TS_BIN="$(command -v tailscale || true)"
fi
if [[ -z "$TS_BIN" ]]; then
  echo "picker-tailscale-bootstrap: tailscale binary not found" >&2
  exit 1
fi

shred_authkey() {
  if [[ -f "$KEY_FILE" ]]; then
    if command -v shred >/dev/null 2>&1; then
      shred -fuz -n 3 "$KEY_FILE"
    else
      local size
      size="$(wc -c < "$KEY_FILE" 2>/dev/null || echo 128)"
      dd if=/dev/zero of="$KEY_FILE" bs=1 count="$size" conv=notrunc status=none 2>/dev/null || true
      sync "$KEY_FILE" 2>/dev/null || true
      rm -f "$KEY_FILE"
    fi
  fi
}

disable_self() {
  systemctl disable picker-tailscale-bootstrap.service >/dev/null 2>&1 || true
}

if [[ ! -f "$KEY_FILE" ]]; then
  echo "picker-tailscale-bootstrap: no authkey file present; disabling unit"
  disable_self
  exit 0
fi

# Load optional hostname & extra flags
TS_HOSTNAME="$(hostname -s 2>/dev/null || echo picker-pi)"
TS_ACCEPT_DNS="true"
TS_ENABLE_SSH="true"
TS_EXTRA_ARGS=""
if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$ENV_FILE"
fi

# Wait up to 30 seconds for tailscaled socket to become ready
for _ in $(seq 1 30); do
  if [[ -S "$SOCK_PATH" ]]; then
    break
  fi
  sleep 1
done

if [[ ! -S "$SOCK_PATH" ]]; then
  echo "picker-tailscale-bootstrap: tailscaled socket $SOCK_PATH not ready yet; will retry" >&2
  exit 1
fi

# If node is already authenticated and running, shred key and exit cleanly
if "$TS_BIN" status --json 2>/dev/null | grep -q '"BackendState"[[:space:]]*:[[:space:]]*"Running"'; then
  echo "picker-tailscale-bootstrap: already connected to Tailscale; shredding authkey"
  shred_authkey
  disable_self
  exit 0
fi

# Read authkey safely without tracing or logging
set +x
AUTHKEY="$(tr -d '\r\n ' < "$KEY_FILE")"
if [[ -z "$AUTHKEY" ]]; then
  echo "picker-tailscale-bootstrap: authkey file is empty; removing and disabling" >&2
  shred_authkey
  disable_self
  exit 0
fi

UP_ARGS=(
  "--hostname=${TS_HOSTNAME}"
  "--accept-dns=${TS_ACCEPT_DNS}"
)
if [[ "${TS_ENABLE_SSH}" == "true" ]]; then
  UP_ARGS+=("--ssh")
fi
if [[ -n "${TS_EXTRA_ARGS}" ]]; then
  # shellcheck disable=SC2206
  EXTRA_ARR=( ${TS_EXTRA_ARGS} )
  UP_ARGS+=("${EXTRA_ARR[@]}")
fi

echo "picker-tailscale-bootstrap: enrolling '${TS_HOSTNAME}' on Tailscale..."
if "$TS_BIN" up --authkey="${AUTHKEY}" "${UP_ARGS[@]}"; then
  unset AUTHKEY
  shred_authkey
  disable_self
  echo "picker-tailscale-bootstrap: joined Tailscale successfully; authkey securely deleted."
  exit 0
else
  unset AUTHKEY
  echo "picker-tailscale-bootstrap: tailscale up failed (network may still be coming up); will retry." >&2
  exit 1
fi
