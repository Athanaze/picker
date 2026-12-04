#!/usr/bin/env bash
# 1-command x86_64 -> Raspberry Pi Rust static cross-compile & atomic deploy (< 10s incremental!)
#
# Default target: aarch64-unknown-linux-musl (Raspberry Pi 3 Model B V1.2 / 2B V1.2 / Pi 4 / Pi 5)
# Also supports:  armv7-unknown-linux-musleabihf (Pi 2B V1.1 / 32-bit Pi 3B)
#                 arm-unknown-linux-musleabihf   (Pi 1B+ V1.2 / Pi Zero ARMv6)
#
# Linking uses rustup's bundled `rust-lld` (`-C linker-flavor=ld.lld`) with ZERO
# external cross-compiler required for pure-Rust binaries. If `zig` is available
# in PATH, `CC_<target>` / `AR_<target>` wrappers are also configured automatically
# so crates containing C/asm build scripts (e.g. ring / aws-lc-rs) cross-compile too.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROBOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

TARGET="aarch64-unknown-linux-musl"
HOST="pi@picker-pi"
PACKAGE="picker-server"
BIN_NAME="picker-server"
SERVICE="picker-server.service"
REMOTE_BIN_DIR="/usr/local/bin"
MANIFEST_PATH="${ROBOT_DIR}/Cargo.toml"
PROFILE="release"
HEALTH_URL="http://127.0.0.1:8080/health"
SSH_PORT=""
SSH_IDENTITY=""
BUILD_ONLY=false
DEPLOY_ONLY=false
NO_RESTART=false
NO_HEALTH_CHECK=false
USE_ZIG="auto"
STRIP_BIN=true
EXTRA_CARGO_ARGS=()

usage() {
  cat <<'EOF'
Usage: build_and_deploy_pi.sh [OPTIONS] [-- EXTRA_CARGO_ARGS...]

Build & Target options:
  --target TRIPLE           Rust target triple (default: aarch64-unknown-linux-musl)
  --arch arm64|armv7|armv6  Shorthand for aarch64-unknown-linux-musl /
                            armv7-unknown-linux-musleabihf / arm-unknown-linux-musleabihf
  --manifest-path PATH      Cargo.toml path (default: <repo>/robot/Cargo.toml)
  --package NAME            Cargo package to build (default: picker-server)
  --bin NAME                Binary name to deploy (default: picker-server)
  --profile NAME            Cargo profile (default: release)
  --no-strip                Do not strip symbols from binary
  --no-zig                  Disable automatic zig cc C-cross-compiler wrappers

Deployment options:
  --host USER@HOST          SSH destination (default: pi@picker-pi; works over Tailscale or .local)
  --port PORT               SSH port (optional)
  -i, --identity PATH       SSH private key path (optional)
  --service NAME            systemd unit to restart (default: picker-server.service)
  --health-url URL          Remote loopback health URL to probe after restart (default: http://127.0.0.1:8080/health)
  --build-only              Cross-compile and verify ARM static ELF locally; do not scp/ssh
  --deploy-only             Skip cargo build and deploy the existing compiled binary
  --no-restart              Upload binary only without restarting systemd service
  --no-health-check         Skip post-restart /health probe

  -h, --help                Show this help message and exit

Examples:
  # Standard Pi 3B V1.2 (arm64) cross-compile + deploy over Tailscale:
  ./robot/pi-setup/build_and_deploy_pi.sh

  # Deploy over local mDNS LAN fallback:
  ./robot/pi-setup/build_and_deploy_pi.sh --host pi@picker-pi.local

  # Build-only verification (no Pi required):
  ./robot/pi-setup/build_and_deploy_pi.sh --build-only
EOF
}

log() {
  printf '[pi-deploy] %s\n' "$*"
}

die() {
  printf '[pi-deploy] ERROR: %s\n' "$*" >&2
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      [[ $# -ge 2 ]] || die "--target requires a value"
      TARGET="$2"; shift 2 ;;
    --arch)
      [[ $# -ge 2 ]] || die "--arch requires a value"
      case "$2" in
        arm64|aarch64) TARGET="aarch64-unknown-linux-musl" ;;
        armv7|armhf)   TARGET="armv7-unknown-linux-musleabihf" ;;
        armv6|arm)     TARGET="arm-unknown-linux-musleabihf" ;;
        *) die "Unsupported --arch '$2' (expected arm64, armv7, or armv6)" ;;
      esac
      shift 2 ;;
    --manifest-path)
      [[ $# -ge 2 ]] || die "--manifest-path requires a value"
      MANIFEST_PATH="$2"; shift 2 ;;
    --package)
      [[ $# -ge 2 ]] || die "--package requires a value"
      PACKAGE="$2"; shift 2 ;;
    --bin)
      [[ $# -ge 2 ]] || die "--bin requires a value"
      BIN_NAME="$2"; shift 2 ;;
    --profile)
      [[ $# -ge 2 ]] || die "--profile requires a value"
      PROFILE="$2"; shift 2 ;;
    --host)
      [[ $# -ge 2 ]] || die "--host requires a value"
      HOST="$2"; shift 2 ;;
    --port)
      [[ $# -ge 2 ]] || die "--port requires a value"
      SSH_PORT="$2"; shift 2 ;;
    -i|--identity)
      [[ $# -ge 2 ]] || die "--identity requires a path"
      SSH_IDENTITY="$2"; shift 2 ;;
    --service)
      [[ $# -ge 2 ]] || die "--service requires a unit name"
      SERVICE="$2"; shift 2 ;;
    --health-url)
      [[ $# -ge 2 ]] || die "--health-url requires a URL"
      HEALTH_URL="$2"; shift 2 ;;
    --build-only)
      BUILD_ONLY=true; shift ;;
    --deploy-only)
      DEPLOY_ONLY=true; shift ;;
    --no-restart)
      NO_RESTART=true; shift ;;
    --no-health-check)
      NO_HEALTH_CHECK=true; shift ;;
    --no-strip)
      STRIP_BIN=false; shift ;;
    --no-zig)
      USE_ZIG="off"; shift ;;
    -h|--help)
      usage; exit 0 ;;
    --)
      shift
      EXTRA_CARGO_ARGS+=("$@")
      break ;;
    *)
      die "Unknown argument: $1 (run with --help for usage)" ;;
  esac
done

case "$TARGET" in
  aarch64-unknown-linux-musl)
    ZIG_TARGET="aarch64-linux-musl"
    ZIG_CPU_FLAG=""
    EXPECTED_ELF_REGEX="ELF 64-bit.*ARM aarch64"
    ;;
  armv7-unknown-linux-musleabihf)
    ZIG_TARGET="arm-linux-musleabihf"
    ZIG_CPU_FLAG="-mcpu=cortex_a7"
    EXPECTED_ELF_REGEX="ELF 32-bit.*ARM"
    ;;
  arm-unknown-linux-musleabihf)
    ZIG_TARGET="arm-linux-musleabihf"
    ZIG_CPU_FLAG="-mcpu=arm1176jzf_s"
    EXPECTED_ELF_REGEX="ELF 32-bit.*ARM"
    ;;
  *)
    ZIG_TARGET=""
    ZIG_CPU_FLAG=""
    EXPECTED_ELF_REGEX="ELF"
    ;;
esac

TARGET_UPPER="$(printf '%s' "$TARGET" | tr '[:lower:]-' '[:upper:]_')"
TARGET_LOWER="$(printf '%s' "$TARGET" | tr '-' '_')"

now_ms() {
  date +%s%3N
}

T_START_MS="$(now_ms)"
BUILD_MS=0
DEPLOY_MS=0

# Locate compiled artifact path
MANIFEST_DIR="$(cd "$(dirname "$MANIFEST_PATH")" && pwd)"
TARGET_DIR="${CARGO_TARGET_DIR:-${MANIFEST_DIR}/target}"
PROFILE_DIR="$PROFILE"
if [[ "$PROFILE" == "dev" ]]; then
  PROFILE_DIR="debug"
fi
BIN_PATH="${TARGET_DIR}/${TARGET}/${PROFILE_DIR}/${BIN_NAME}"

# ------------------------------------------------------------------------------
# Step 1: Cross-compile on laptop
# ------------------------------------------------------------------------------
if [[ "$DEPLOY_ONLY" != "true" ]]; then
  command -v cargo >/dev/null 2>&1 || die "cargo not found in PATH"
  command -v rustup >/dev/null 2>&1 || die "rustup not found in PATH"
  [[ -f "$MANIFEST_PATH" ]] || die "Cargo manifest not found: ${MANIFEST_PATH}"

  if ! rustup target list --installed | grep -qx "$TARGET"; then
    log "Installing missing Rust target '${TARGET}' via rustup..."
    rustup target add "$TARGET"
  fi

  # Configure per-target rust-lld linker (keeps host proc-macros on native cc)
  RUSTFLAGS_VAL="-C linker-flavor=ld.lld -C target-feature=+crt-static"
  if [[ "$STRIP_BIN" == "true" ]]; then
    RUSTFLAGS_VAL="${RUSTFLAGS_VAL} -C strip=symbols"
  fi
  export "CARGO_TARGET_${TARGET_UPPER}_LINKER=rust-lld"
  export "CARGO_TARGET_${TARGET_UPPER}_RUSTFLAGS=${RUSTFLAGS_VAL}"

  # Optional C/asm cross-compiler support via standalone `zig cc` (for crates like ring).
  # Cargo's `cc` crate passes `--target=<rust-triple>` (e.g. aarch64-unknown-linux-musl),
  # which zig cc rejects alongside `-target <zig-triple>`, so the wrapper strips it cleanly.
  if [[ "$USE_ZIG" != "off" && -n "$ZIG_TARGET" ]] && command -v zig >/dev/null 2>&1; then
    WRAP_DIR="${TMPDIR:-/tmp}/picker-cross-wrappers"
    mkdir -p "$WRAP_DIR"
    CC_WRAP="${WRAP_DIR}/zig-cc-${TARGET}"
    AR_WRAP="${WRAP_DIR}/zig-ar-${TARGET}"
    cat > "$CC_WRAP" <<EOF
#!/usr/bin/env bash
set -euo pipefail
args=()
skip_next=0
for a in "\$@"; do
  if [[ "\$skip_next" -eq 1 ]]; then
    skip_next=0
    continue
  fi
  case "\$a" in
    --target=*) continue ;;
    -target|--target) skip_next=1; continue ;;
    *) args+=("\$a") ;;
  esac
done
exec zig cc -target ${ZIG_TARGET} ${ZIG_CPU_FLAG} "\${args[@]}"
EOF
    cat > "$AR_WRAP" <<'EOF'
#!/usr/bin/env sh
exec zig ar "$@"
EOF
    chmod 0755 "$CC_WRAP" "$AR_WRAP"
    export "CC_${TARGET_LOWER}=${CC_WRAP}"
    export "AR_${TARGET_LOWER}=${AR_WRAP}"
    log "Toolchain: rust-lld (static musl linker) + zig $(zig version) (CC=${ZIG_TARGET})"
  else
    log "Toolchain: rust-lld (bundled self-contained static musl linker)"
  fi

  CARGO_CMD=(cargo build --manifest-path "$MANIFEST_PATH" --target "$TARGET" --profile "$PROFILE")
  if [[ -n "$PACKAGE" ]]; then
    CARGO_CMD+=(--package "$PACKAGE")
  fi
  if [[ -n "$BIN_NAME" ]]; then
    CARGO_CMD+=(--bin "$BIN_NAME")
  fi
  if (( ${#EXTRA_CARGO_ARGS[@]} > 0 )); then
    CARGO_CMD+=("${EXTRA_CARGO_ARGS[@]}")
  fi

  log "Building ${BIN_NAME} for ${TARGET} (${PROFILE})..."
  T_BUILD_0="$(now_ms)"
  "${CARGO_CMD[@]}"
  T_BUILD_1="$(now_ms)"
  BUILD_MS=$((T_BUILD_1 - T_BUILD_0))
fi

[[ -f "$BIN_PATH" ]] || die "Expected compiled binary not found at: ${BIN_PATH}"

BIN_SIZE="$(ls -lh "$BIN_PATH" | awk '{print $5}')"
if command -v file >/dev/null 2>&1; then
  FILE_DESC="$(file -b "$BIN_PATH")"
  log "Artifact: ${BIN_PATH} (${BIN_SIZE})"
  log "ELF info: ${FILE_DESC}"
  if ! printf '%s' "$FILE_DESC" | grep -qE "$EXPECTED_ELF_REGEX"; then
    die "Binary architecture mismatch! Expected '${EXPECTED_ELF_REGEX}', got: ${FILE_DESC}"
  fi
  if [[ "$TARGET" == *-musl* ]] && ! printf '%s' "$FILE_DESC" | grep -qi "statically linked"; then
    die "Expected statically linked musl binary, got: ${FILE_DESC}"
  fi
else
  log "Artifact: ${BIN_PATH} (${BIN_SIZE})"
fi

if [[ "$BUILD_ONLY" == "true" ]]; then
  printf '[pi-deploy] Build-only complete in %.2fs.\n' "$(awk "BEGIN {printf \"%.2f\", ${BUILD_MS}/1000}")"
  exit 0
fi

# ------------------------------------------------------------------------------
# Step 2: Atomic upload & systemd restart on Raspberry Pi
# ------------------------------------------------------------------------------
command -v scp >/dev/null 2>&1 || die "scp not found in PATH"
command -v ssh >/dev/null 2>&1 || die "ssh not found in PATH"

SSH_OPTS=(-o ConnectTimeout=10 -o BatchMode=yes)
SCP_OPTS=(-o ConnectTimeout=10 -o BatchMode=yes)
if [[ -n "$SSH_PORT" ]]; then
  SSH_OPTS+=(-p "$SSH_PORT")
  SCP_OPTS+=(-P "$SSH_PORT")
fi
if [[ -n "$SSH_IDENTITY" ]]; then
  SSH_OPTS+=(-i "$SSH_IDENTITY")
  SCP_OPTS+=(-i "$SSH_IDENTITY")
fi

REMOTE_TMP="/tmp/${BIN_NAME}.new.$$"
REMOTE_DST="${REMOTE_BIN_DIR}/${BIN_NAME}"

T_DEPLOY_0="$(now_ms)"
log "Uploading ${BIN_NAME} (${BIN_SIZE}) -> ${HOST}:${REMOTE_DST}..."
scp "${SCP_OPTS[@]}" "$BIN_PATH" "${HOST}:${REMOTE_TMP}"

if [[ "$NO_RESTART" == "true" ]]; then
  ssh "${SSH_OPTS[@]}" "$HOST" \
    "sudo install -m 0755 '${REMOTE_TMP}' '${REMOTE_DST}' && rm -f '${REMOTE_TMP}'"
  log "Installed ${REMOTE_DST} (--no-restart set)."
else
  log "Atomically installing & restarting ${SERVICE} on ${HOST}..."
  ssh "${SSH_OPTS[@]}" "$HOST" \
    "sudo install -m 0755 '${REMOTE_TMP}' '${REMOTE_DST}' && rm -f '${REMOTE_TMP}' && sudo systemctl daemon-reload && sudo systemctl restart '${SERVICE}' && sudo systemctl is-active --quiet '${SERVICE}'"

  if [[ "$NO_HEALTH_CHECK" != "true" && -n "$HEALTH_URL" ]]; then
    log "Probing ${HEALTH_URL} on ${HOST}..."
    if HEALTH_OUT="$(ssh "${SSH_OPTS[@]}" "$HOST" "for _ in 1 2 3 4 5; do curl -fsS --max-time 2 '${HEALTH_URL}' && exit 0; sleep 0.4; done; exit 1" 2>/dev/null)"; then
      log "Health OK: ${HEALTH_OUT}"
    else
      log "WARNING: service is active, but ${HEALTH_URL} did not answer within 2s (check: ssh ${HOST} journalctl -u ${SERVICE} -n 30)"
    fi
  fi
fi
T_DEPLOY_1="$(now_ms)"
DEPLOY_MS=$((T_DEPLOY_1 - T_DEPLOY_0))
TOTAL_MS=$((T_DEPLOY_1 - T_START_MS))

printf '[pi-deploy] DONE! build=%.2fs deploy=%.2fs total=%.2fs (%s -> %s:%s)\n' \
  "$(awk "BEGIN {printf \"%.2f\", ${BUILD_MS}/1000}")" \
  "$(awk "BEGIN {printf \"%.2f\", ${DEPLOY_MS}/1000}")" \
  "$(awk "BEGIN {printf \"%.2f\", ${TOTAL_MS}/1000}")" \
  "$BIN_SIZE" "$HOST" "$REMOTE_DST"
