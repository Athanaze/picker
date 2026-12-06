#!/usr/bin/env bash
# Headless Raspberry Pi OS Lite + Tailscale + SSH + Multi-Wi-Fi SD-Card Flasher & Provisioner
#
# Primary target: Raspberry Pi 3 Model B V1.2 (BCM2837, ARM64 / aarch64)
# Also supports:  Raspberry Pi 2B V1.2 (arm64), Pi 2B V1.1 / Pi 1B+ V1.2 (armhf)
#
# Features:
#   - Downloads & SHA-256 verifies official Raspberry Pi OS Lite (.img.xz) +
#     official Tailscale static ARM binaries (.tgz) for 100% offline pre-install.
#   - Strict removable block-device safety guards (requires --device AND --confirm-wipe,
#     requires RM=1, rejects NVMe, partitions, loop/dm/md, and host root/home disks).
#   - Offline pre-provisioning on mounted bootfs + rootfs BEFORE first boot:
#       1. User creation (`pi`), SSH key auth (`~/.ssh/authorized_keys`), sshd hardening
#          (supports both Trixie cloud-init user-data AND Bookworm legacy userconf.txt).
#       2. Official Tailscale static binary install + patched tailscaled.service +
#          hardened one-shot picker-tailscale-bootstrap.service (auto-shreds authkey!).
#       3. NetworkManager profiles: wired eth0 DHCP (priority 200) + any number of
#          prioritized --wifi "SSID:PASSWORD" profiles (100, 90, 80, ...) +
#          avahi-daemon mDNS (`<hostname>.local`) + kernel Wi-Fi regulatory domain.
#       4. Deterministic udev rules (`99-picker-hardware.rules`) for Rev-B2 STM32G431
#          hand PCB, Feetech servo USB-UART adapters, and UVC webcams.
#       5. Headless Pi 3B V1.2 `config.txt` RAM & USB power tuning (`gpu_mem=16`,
#          `max_usb_current=1`, unused HDMI/audio overhead disabled).
#       6. `picker-server.service` systemd unit ready for < 10s binary deployment.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ------------------------------------------------------------------------------
# Verified official release pins (2026-12-04 Raspberry Pi OS Trixie Lite + Tailscale 1.106.4)
# Override with --use-latest to query upstream latest redirects & checksums dynamically.
# ------------------------------------------------------------------------------
PIOS_ARM64_FILE="2026-12-04-raspios-trixie-arm64-lite.img.xz"
PIOS_ARM64_URL="https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-04/${PIOS_ARM64_FILE}"
PIOS_ARM64_SHA256="50496ffaac63ec8c0de8b0677ba0d6239f8525d4e3033fb87746ad7daaf85322"

PIOS_ARMHF_FILE="2026-12-04-raspios-trixie-armhf-lite.img.xz"
PIOS_ARMHF_URL="https://downloads.raspberrypi.com/raspios_lite_armhf/images/raspios_lite_armhf-2026-12-04/${PIOS_ARMHF_FILE}"
PIOS_ARMHF_SHA256="2e02975f48a646685f55cfb131585189216b54c71a271d985a16b56c64740b0f"

TS_VERSION="1.106.4"
TS_ARM64_FILE="tailscale_${TS_VERSION}_arm64.tgz"
TS_ARM64_URL="https://pkgs.tailscale.com/stable/${TS_ARM64_FILE}"
TS_ARM64_SHA256="60f9338104b1fef6cb1a9bfc2343ada46af245f31ec725851df267b8fa4d987d"

TS_ARM_FILE="tailscale_${TS_VERSION}_arm.tgz"
TS_ARM_URL="https://pkgs.tailscale.com/stable/${TS_ARM_FILE}"
TS_ARM_SHA256="6ecc5b5f00c904fb2d43c4cde328093e7fce112f3b4a844012d455dc4671550a"

# Resolve invoking user's home cleanly even when invoked via sudo
INVOKING_HOME="${HOME}"
if [[ "${EUID}" -eq 0 && -n "${SUDO_USER:-}" ]]; then
  SUDO_HOME="$(getent passwd "${SUDO_USER}" 2>/dev/null | cut -d: -f6 || true)"
  if [[ -n "${SUDO_HOME}" ]]; then
    INVOKING_HOME="${SUDO_HOME}"
  fi
fi

# Defaults
ARCH="arm64"
PI_MODEL="pi3b"
DEVICE=""
CONFIRM_WIPE=false
DOWNLOAD_ONLY=false
DRY_RUN=false
USE_LATEST=false
SKIP_FLASH=false
CACHE_DIR="${XDG_CACHE_HOME:-${INVOKING_HOME}/.cache}/pi-images"
HOSTNAME_VAL="picker-pi"
USERNAME="pi"
SSH_PUBKEY_PATH=""
ALLOW_PASSWORD_SSH=false
PASSWORD_HASH=""
PASSWORD_FILE=""
WIFI_COUNTRY="CH"
DISABLE_BT=false
TAILSCALE_AUTHKEY_FILE=""
TAILSCALE_AUTHKEY_VAL="${TAILSCALE_AUTHKEY:-}"
PICKER_BINARY_PATH=""
PROVISION_BOOT_DIR=""
PROVISION_ROOT_DIR=""
declare -a WIFI_ENTRIES=()

usage() {
  cat <<'EOF'
Usage: flash_and_provision_pi.sh [OPTIONS]

Required for flashing an SD card:
  --device /dev/sdX              Target removable SD block device (whole disk, NOT a partition)
  --confirm-wipe                 Explicit acknowledgement that --device will be completely overwritten

Alternative non-flashing modes:
  --download-only                Download & SHA-256 verify official OS + Tailscale archives into --cache-dir and exit
  --dry-run                      Validate arguments & device safety checks without writing anything
  --skip-flash                   Skip dd flashing and only mount + provision an already-flashed --device
  --provision-dirs BOOT ROOT     Provision already-mounted bootfs & rootfs directories (useful for offline testing)

Hardware & OS options:
  --arch arm64|armhf             OS & Tailscale arch (default: arm64 for Pi 3B V1.2 / 2B V1.2; armhf for Pi 1B+ / 2B V1.1)
  --pi-model pi3b|pi2b|pi1b|generic
                                 Board-specific config.txt tuning (default: pi3b)
  --cache-dir DIR                Download cache directory (default: ${XDG_CACHE_HOME:-~/.cache}/pi-images)
  --use-latest                   Resolve latest upstream Raspberry Pi OS Lite URL + .sha256 instead of pinned release
  --disable-bt                   Also add dtoverlay=disable-bt to config.txt (optional; frees PL011 UART)

Identity & SSH options:
  --hostname NAME                Pi hostname & Tailscale/mDNS name (default: picker-pi)
  --user NAME                    Primary Linux user to create (default: pi)
  --ssh-pubkey PATH              SSH public key file (e.g. ~/.ssh/id_ed25519.pub); disables SSH password auth by default
  --allow-password-ssh           Keep SSH password authentication enabled even when --ssh-pubkey is provided
  --password-hash HASH           Pre-hashed SHA-512 password ($6$...) for the user
  --password-file PATH           Read plaintext password from file (hashed locally via openssl/python3; avoids shell history)

Networking & Tailscale options:
  --wifi "SSID:PASSWORD"         Add a prioritized Wi-Fi profile (repeatable; 1st=prio 100, 2nd=90, ...; eth0=200)
                                 Use "SSID:" (empty after colon) for open networks.
  --wifi-file PATH               Read additional "SSID:PASSWORD" lines from a file (comments # and blank lines ignored)
  --wifi-country CC              2-letter ISO Wi-Fi regulatory domain (default: CH)
  --tailscale-authkey-file PATH  Read Tailscale auth key (tskey-auth-...) from file (recommended over env/CLI)
  --tailscale-authkey KEY        Provide Tailscale auth key directly (or set TAILSCALE_AUTHKEY env var)

Robot runtime options:
  --binary PATH                  Pre-install a pre-built static ARM picker-server binary to /usr/local/bin/picker-server
                                 (verified against --arch via file(1) before flashing; starts automatically on first boot)

  -h, --help                     Show this help message and exit

Examples:
  # 1. Pre-download & SHA-256 verify arm64 OS + Tailscale static tarball (safe, touches no disk):
  ./flash_and_provision_pi.sh --download-only --arch arm64

  # 2. Flash & fully pre-provision a Raspberry Pi 3 Model B V1.2 SD card:
  sudo ./flash_and_provision_pi.sh \
    --device /dev/sdX --confirm-wipe \
    --arch arm64 --pi-model pi3b \
    --hostname picker-pi \
    --ssh-pubkey ~/.ssh/id_ed25519.pub \
    --wifi "HomeWiFi:HomePass" \
    --wifi "PhoneHotspot:HotspotPass" \
    --wifi-country CH \
    --tailscale-authkey-file /path/to/tskey.txt
EOF
}

log() {
  printf '[pi-setup] %s\n' "$*"
}

warn() {
  printf '[pi-setup] WARNING: %s\n' "$*" >&2
}

die() {
  printf '[pi-setup] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Required command '$1' not found in PATH"
}

# ------------------------------------------------------------------------------
# Parse CLI arguments
# ------------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --arch)
      [[ $# -ge 2 ]] || die "--arch requires a value"
      ARCH="$2"; shift 2 ;;
    --pi-model)
      [[ $# -ge 2 ]] || die "--pi-model requires a value"
      PI_MODEL="$2"; shift 2 ;;
    --device)
      [[ $# -ge 2 ]] || die "--device requires a value"
      DEVICE="$2"; shift 2 ;;
    --confirm-wipe)
      CONFIRM_WIPE=true; shift ;;
    --download-only)
      DOWNLOAD_ONLY=true; shift ;;
    --dry-run)
      DRY_RUN=true; shift ;;
    --use-latest)
      USE_LATEST=true; shift ;;
    --skip-flash)
      SKIP_FLASH=true; shift ;;
    --cache-dir)
      [[ $# -ge 2 ]] || die "--cache-dir requires a value"
      CACHE_DIR="$2"; shift 2 ;;
    --hostname)
      [[ $# -ge 2 ]] || die "--hostname requires a value"
      HOSTNAME_VAL="$2"; shift 2 ;;
    --user)
      [[ $# -ge 2 ]] || die "--user requires a value"
      USERNAME="$2"; shift 2 ;;
    --ssh-pubkey)
      [[ $# -ge 2 ]] || die "--ssh-pubkey requires a value"
      SSH_PUBKEY_PATH="$2"; shift 2 ;;
    --allow-password-ssh)
      ALLOW_PASSWORD_SSH=true; shift ;;
    --password-hash)
      set +x
      [[ $# -ge 2 ]] || die "--password-hash requires a value"
      PASSWORD_HASH="$2"; shift 2 ;;
    --password-file)
      set +x
      [[ $# -ge 2 ]] || die "--password-file requires a value"
      PASSWORD_FILE="$2"; shift 2 ;;
    --wifi)
      set +x
      [[ $# -ge 2 ]] || die "--wifi requires 'SSID:PASSWORD'"
      WIFI_ENTRIES+=("$2"); shift 2 ;;
    --wifi-file)
      set +x
      [[ $# -ge 2 ]] || die "--wifi-file requires a path"
      [[ -f "$2" ]] || die "Wi-Fi file not found: $2"
      while IFS= read -r line || [[ -n "$line" ]]; do
        line="${line%$'\r'}"
        [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
        WIFI_ENTRIES+=("$line")
      done < "$2"
      shift 2 ;;
    --wifi-country)
      [[ $# -ge 2 ]] || die "--wifi-country requires a 2-letter country code"
      WIFI_COUNTRY="${2^^}"; shift 2 ;;
    --disable-bt)
      DISABLE_BT=true; shift ;;
    --tailscale-authkey-file)
      set +x
      [[ $# -ge 2 ]] || die "--tailscale-authkey-file requires a path"
      TAILSCALE_AUTHKEY_FILE="$2"; shift 2 ;;
    --tailscale-authkey)
      set +x
      [[ $# -ge 2 ]] || die "--tailscale-authkey requires a value"
      TAILSCALE_AUTHKEY_VAL="$2"; shift 2 ;;
    --binary)
      [[ $# -ge 2 ]] || die "--binary requires a path to a pre-built ARM picker-server binary"
      PICKER_BINARY_PATH="$2"; shift 2 ;;
    --provision-dirs)
      [[ $# -ge 3 ]] || die "--provision-dirs requires BOOT_DIR ROOT_DIR"
      PROVISION_BOOT_DIR="$2"
      PROVISION_ROOT_DIR="$3"
      shift 3 ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      die "Unknown argument: $1 (run with --help for usage)" ;;
  esac
done

# ------------------------------------------------------------------------------
# Validate parameters
# ------------------------------------------------------------------------------
case "$ARCH" in
  arm64)
    OS_FILE="$PIOS_ARM64_FILE"
    OS_URL="$PIOS_ARM64_URL"
    OS_SHA256="$PIOS_ARM64_SHA256"
    TS_FILE="$TS_ARM64_FILE"
    TS_URL="$TS_ARM64_URL"
    TS_SHA256="$TS_ARM64_SHA256"
    TS_ARCH="arm64"
    ;;
  armhf)
    OS_FILE="$PIOS_ARMHF_FILE"
    OS_URL="$PIOS_ARMHF_URL"
    OS_SHA256="$PIOS_ARMHF_SHA256"
    TS_FILE="$TS_ARM_FILE"
    TS_URL="$TS_ARM_URL"
    TS_SHA256="$TS_ARM_SHA256"
    TS_ARCH="arm"
    ;;
  *)
    die "Unsupported --arch '${ARCH}' (expected 'arm64' or 'armhf')" ;;
esac

case "$PI_MODEL" in
  pi3b|pi2b|pi1b|generic) ;;
  *) die "Unsupported --pi-model '${PI_MODEL}' (expected pi3b, pi2b, pi1b, or generic)" ;;
esac

[[ "$HOSTNAME_VAL" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]] \
  || die "Invalid hostname '${HOSTNAME_VAL}'"
[[ "$USERNAME" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] \
  || die "Invalid username '${USERNAME}'"
[[ "$WIFI_COUNTRY" =~ ^[A-Z]{2}$ ]] \
  || die "Invalid --wifi-country '${WIFI_COUNTRY}' (expected 2-letter ISO code like CH, US, GB, DE)"

if [[ -n "$SSH_PUBKEY_PATH" ]]; then
  [[ -f "$SSH_PUBKEY_PATH" ]] || die "SSH public key file not found: ${SSH_PUBKEY_PATH}"
  SSH_PUBKEY_CONTENT="$(tr -d '\r\n' < "$SSH_PUBKEY_PATH")"
  [[ "$SSH_PUBKEY_CONTENT" =~ ^(ssh-|ecdsa-|sk-) ]] \
    || die "File '${SSH_PUBKEY_PATH}' does not look like an SSH public key (NEVER pass a private key!)"
else
  SSH_PUBKEY_CONTENT=""
fi

if [[ -n "$PASSWORD_FILE" ]]; then
  [[ -f "$PASSWORD_FILE" ]] || die "Password file not found: ${PASSWORD_FILE}"
  [[ -z "$PASSWORD_HASH" ]] || die "Specify either --password-file or --password-hash, not both"
  set +x
  RAW_PW="$(tr -d '\r\n' < "$PASSWORD_FILE")"
  [[ -n "$RAW_PW" ]] || die "Password file is empty: ${PASSWORD_FILE}"
  if command -v openssl >/dev/null 2>&1; then
    PASSWORD_HASH="$(printf '%s' "$RAW_PW" | openssl passwd -6 -stdin)"
  else
    require_cmd python3
    PASSWORD_HASH="$(RAW_PW="$RAW_PW" python3 -c 'import crypt, os; print(crypt.crypt(os.environ["RAW_PW"], crypt.mksalt(crypt.METHOD_SHA512)))')"
  fi
  unset RAW_PW
fi

if [[ -n "$TAILSCALE_AUTHKEY_FILE" ]]; then
  [[ -f "$TAILSCALE_AUTHKEY_FILE" ]] || die "Tailscale authkey file not found: ${TAILSCALE_AUTHKEY_FILE}"
  set +x
  TAILSCALE_AUTHKEY_VAL="$(tr -d '\r\n ' < "$TAILSCALE_AUTHKEY_FILE")"
fi

if [[ -n "$TAILSCALE_AUTHKEY_VAL" && ! "$TAILSCALE_AUTHKEY_VAL" =~ ^tskey-auth- ]]; then
  warn "Tailscale authkey does not start with 'tskey-auth-'; double-check key type before booting."
fi

if [[ -n "$PICKER_BINARY_PATH" ]]; then
  [[ -f "$PICKER_BINARY_PATH" ]] || die "Picker binary not found: ${PICKER_BINARY_PATH}"
  if command -v file >/dev/null 2>&1; then
    BIN_FILE_DESC="$(file -b "$PICKER_BINARY_PATH")"
    if [[ "$ARCH" == "arm64" ]] && ! printf '%s' "$BIN_FILE_DESC" | grep -qE 'ELF 64-bit.*ARM aarch64'; then
      die "--binary '${PICKER_BINARY_PATH}' is not an ARM64 ELF binary (got: ${BIN_FILE_DESC})"
    elif [[ "$ARCH" == "armhf" ]] && ! printf '%s' "$BIN_FILE_DESC" | grep -qE 'ELF 32-bit.*ARM'; then
      die "--binary '${PICKER_BINARY_PATH}' is not a 32-bit ARM ELF binary (got: ${BIN_FILE_DESC})"
    fi
  fi
fi

if (( ${#WIFI_ENTRIES[@]} > 0 )); then
  for entry in "${WIFI_ENTRIES[@]}"; do
    [[ "$entry" == *:* ]] || die "Invalid --wifi entry (missing ':' separator; expected 'SSID:PASSWORD')"
    ssid="${entry%%:*}"
    [[ -n "$ssid" ]] || die "Invalid --wifi entry: SSID cannot be empty"
  done
fi

# ------------------------------------------------------------------------------
# Download & SHA-256 verification helpers
# ------------------------------------------------------------------------------
resolve_latest_os() {
  require_cmd curl
  local slug="raspios_lite_${ARCH}"
  local sha_line
  sha_line="$(curl -fsSL "https://downloads.raspberrypi.com/${slug}_latest.sha256")"
  OS_SHA256="$(awk '{print $1}' <<< "$sha_line")"
  OS_FILE="$(awk '{print $2}' <<< "$sha_line")"
  OS_URL="$(curl -fsSI "https://downloads.raspberrypi.com/${slug}_latest" | awk -F': ' 'tolower($1)=="location" {gsub(/\r/,"",$2); print $2}' | tail -n 1)"
  [[ -n "$OS_SHA256" && -n "$OS_FILE" && -n "$OS_URL" ]] \
    || die "Failed to resolve latest Raspberry Pi OS Lite release for ${ARCH}"
  log "Resolved latest Raspberry Pi OS Lite (${ARCH}): ${OS_FILE}"
}

download_and_verify() {
  local url="$1"
  local dest="$2"
  local expected_sha="$3"
  local label="$4"

  mkdir -p "$(dirname "$dest")"
  require_cmd sha256sum

  if [[ -f "$dest" ]]; then
    local actual
    actual="$(sha256sum "$dest" | awk '{print $1}')"
    if [[ "$actual" == "$expected_sha" ]]; then
      log "Cached ${label} verified OK: ${dest}"
      return 0
    fi
    warn "Cached ${label} checksum mismatch (${actual} != ${expected_sha}); re-downloading."
    rm -f "$dest"
  fi

  require_cmd curl
  log "Downloading ${label}: ${url}"
  local tmp="${dest}.part"
  curl -fL --progress-bar -C - "$url" -o "$tmp"
  local actual
  actual="$(sha256sum "$tmp" | awk '{print $1}')"
  if [[ "$actual" != "$expected_sha" ]]; then
    rm -f "$tmp"
    die "SHA-256 mismatch for ${label}! Expected ${expected_sha}, got ${actual}"
  fi
  mv "$tmp" "$dest"
  log "Downloaded & SHA-256 verified ${label}: ${dest}"
}

ensure_archives() {
  if [[ "$USE_LATEST" == "true" ]]; then
    resolve_latest_os
  fi
  OS_ARCHIVE="${CACHE_DIR}/${OS_FILE}"
  TS_ARCHIVE="${CACHE_DIR}/${TS_FILE}"
  if [[ "$SKIP_FLASH" != "true" && -z "$PROVISION_BOOT_DIR" ]]; then
    download_and_verify "$OS_URL" "$OS_ARCHIVE" "$OS_SHA256" "Raspberry Pi OS Lite (${ARCH})"
  fi
  download_and_verify "$TS_URL" "$TS_ARCHIVE" "$TS_SHA256" "Tailscale static (${TS_ARCH})"
}

# ------------------------------------------------------------------------------
# Strict removable block-device safety checks
# ------------------------------------------------------------------------------
validate_target_device() {
  local dev="$1"
  require_cmd lsblk
  require_cmd findmnt

  [[ -n "$dev" ]] || die "Missing --device /dev/sdX (or use --download-only)"
  [[ -b "$dev" ]] || die "Target '${dev}' is not a block device"

  local real_dev
  real_dev="$(readlink -f "$dev")"
  local dev_name="${real_dev#/dev/}"

  # Hard reject NVMe, loop, device-mapper, mdraid, zram, sr, and obvious partitions
  case "$dev_name" in
    nvme*|loop*|dm-*|md*|zram*|sr*)
      die "REFUSING to touch non-SD/internal device: ${real_dev}" ;;
  esac

  local dev_type dev_rm dev_tran dev_size dev_model
  dev_type="$(lsblk -dn -o TYPE "$real_dev" | tr -d '[:space:]')"
  dev_rm="$(lsblk -dn -o RM "$real_dev" | tr -d '[:space:]')"
  dev_tran="$(lsblk -dn -o TRAN "$real_dev" | tr -d '[:space:]')"
  dev_size="$(lsblk -dn -o SIZE "$real_dev" | tr -d '[:space:]')"
  dev_model="$(lsblk -dn -o MODEL "$real_dev" | xargs)"

  [[ "$dev_type" == "disk" ]] || die "Target '${real_dev}' has TYPE='${dev_type}'; specify the whole disk (e.g. /dev/sda), NOT a partition!"
  [[ "$dev_rm" == "1" ]] || die "REFUSING to touch '${real_dev}': RM=${dev_rm} (device is NOT removable!)"

  # Ensure target disk is NOT backing / or /home or /boot
  local mp src pkname
  for mp in / /home /boot /boot/efi; do
    src="$(findmnt -n -o SOURCE "$mp" 2>/dev/null || true)"
    [[ -n "$src" ]] || continue
    pkname="$(lsblk -no PKNAME "$src" 2>/dev/null | head -n 1 | tr -d '[:space:]' || true)"
    if [[ "/dev/${pkname}" == "$real_dev" || "$src" == "$real_dev"* ]]; then
      die "REFUSING to touch '${real_dev}': backs active host mountpoint '${mp}' (${src})!"
    fi
  done

  log "Target device passed all safety checks:"
  log "  Device:    ${real_dev} (TYPE=${dev_type}, RM=${dev_rm}, TRAN=${dev_tran:-unknown})"
  log "  Size:      ${dev_size} | Model: ${dev_model:-unknown}"
  lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS "$real_dev"
}

partition_path() {
  local dev="$1"
  local num="$2"
  if [[ "$dev" =~ [0-9]$ ]]; then
    printf '%sp%s' "$dev" "$num"
  else
    printf '%s%s' "$dev" "$num"
  fi
}

unmount_device_partitions() {
  local dev="$1"
  local part mp
  while IFS= read -r part; do
    [[ -n "$part" ]] || continue
    mp="$(lsblk -no MOUNTPOINT "$part" 2>/dev/null | head -n 1 || true)"
    if [[ -n "$mp" ]]; then
      log "Unmounting existing mount ${part} (${mp})..."
      umount "$part"
    fi
  done < <(lsblk -ln -o PATH "$dev" | tail -n +2)
}

# ------------------------------------------------------------------------------
# Offline Provisioning (operates on bootfs + rootfs mount directories)
# ------------------------------------------------------------------------------
deterministic_uuid() {
  # Generate a valid RFC-4122-formatted deterministic UUID from a seed string
  local seed="$1"
  local hex
  hex="$(printf '%s' "$seed" | sha256sum | awk '{print $1}')"
  printf '%s-%s-4%s-a%s-%s' \
    "${hex:0:8}" "${hex:8:4}" "${hex:13:3}" "${hex:17:3}" "${hex:20:12}"
}

yaml_single_quote() {
  # Safely single-quote a string for YAML (escape ' as '')
  local s="$1"
  printf "'%s'" "${s//\'/\'\'}"
}

enable_systemd_unit() {
  local root_mnt="$1"
  local unit="$2"
  local target="${3:-multi-user.target}"
  local unit_target=""

  if [[ -f "${root_mnt}/etc/systemd/system/${unit}" ]]; then
    unit_target="/etc/systemd/system/${unit}"
  elif [[ -f "${root_mnt}/usr/lib/systemd/system/${unit}" ]]; then
    unit_target="/usr/lib/systemd/system/${unit}"
  elif [[ -f "${root_mnt}/lib/systemd/system/${unit}" ]]; then
    unit_target="/lib/systemd/system/${unit}"
  else
    return 1
  fi

  mkdir -p "${root_mnt}/etc/systemd/system/${target}.wants"
  ln -sfn "$unit_target" "${root_mnt}/etc/systemd/system/${target}.wants/${unit}"
  return 0
}

provision_mounted_fs() {
  local boot_mnt="$1"
  local root_mnt="$2"
  local ts_archive="$3"

  [[ -d "$boot_mnt" ]] || die "bootfs directory missing: ${boot_mnt}"
  [[ -d "$root_mnt" ]] || die "rootfs directory missing: ${root_mnt}"
  [[ -f "$ts_archive" ]] || die "Tailscale archive missing: ${ts_archive}"

  # 1. Hostname & /etc/hosts
  log "1/6 Configuring hostname (${HOSTNAME_VAL}), user (${USERNAME}), and SSH..."
  mkdir -p "${root_mnt}/etc"
  printf '%s\n' "$HOSTNAME_VAL" > "${root_mnt}/etc/hostname"
  if [[ -f "${root_mnt}/etc/hosts" ]]; then
    if grep -qE '^127\.0\.1\.1[[:space:]]' "${root_mnt}/etc/hosts"; then
      sed -i -E "s|^127\.0\.1\.1[[:space:]].*|127.0.1.1\t${HOSTNAME_VAL}|" "${root_mnt}/etc/hosts"
    else
      printf '127.0.1.1\t%s\n' "$HOSTNAME_VAL" >> "${root_mnt}/etc/hosts"
    fi
  else
    cat > "${root_mnt}/etc/hosts" <<EOF
127.0.0.1	localhost
::1		localhost ip6-localhost ip6-loopback
127.0.1.1	${HOSTNAME_VAL}
EOF
  fi

  # Enable SSH on boot (marker on bootfs + systemd symlink + hardened sshd_config.d drop-in)
  : > "${boot_mnt}/ssh"
  enable_systemd_unit "$root_mnt" "ssh.service" "multi-user.target" || true

  mkdir -p "${root_mnt}/etc/ssh/sshd_config.d"
  local pw_auth_sshd="yes"
  if [[ -n "$SSH_PUBKEY_CONTENT" && "$ALLOW_PASSWORD_SSH" != "true" ]]; then
    pw_auth_sshd="no"
  fi
  # OpenSSH uses first-match-wins across sshd_config.d/*.conf; prefix 10- overrides 50-cloud-init.conf
  cat > "${root_mnt}/etc/ssh/sshd_config.d/10-picker-ssh.conf" <<EOF
# Managed by picker flash_and_provision_pi.sh
PubkeyAuthentication yes
PasswordAuthentication ${pw_auth_sshd}
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
  chmod 0644 "${root_mnt}/etc/ssh/sshd_config.d/10-picker-ssh.conf"

  # Detect Trixie (cloud-init) vs Bookworm (legacy userconf.txt)
  if [[ -d "${root_mnt}/etc/cloud" || -f "${boot_mnt}/meta-data" ]]; then
    log "  Detected Raspberry Pi OS cloud-init (Trixie); writing bootfs/user-data & bootfs/meta-data..."
    local instance_id
    instance_id="picker-${HOSTNAME_VAL}-$(deterministic_uuid "${HOSTNAME_VAL}-${USERNAME}" | cut -c1-8)"
    cat > "${boot_mnt}/meta-data" <<EOF
dsmode: local
instance_id: ${instance_id}
local-hostname: ${HOSTNAME_VAL}
EOF

    local lock_passwd_yaml="true"
    local pw_line=""
    if [[ -n "$PASSWORD_HASH" ]]; then
      lock_passwd_yaml="false"
      pw_line="    passwd: $(yaml_single_quote "$PASSWORD_HASH")"
    fi

    local ssh_pwauth_yaml="true"
    if [[ -n "$SSH_PUBKEY_CONTENT" && "$ALLOW_PASSWORD_SSH" != "true" ]]; then
      ssh_pwauth_yaml="false"
    fi

    {
      cat <<EOF
#cloud-config
# Generated by picker robot/pi-setup/flash_and_provision_pi.sh
hostname: $(yaml_single_quote "$HOSTNAME_VAL")
manage_etc_hosts: true
enable_ssh: true
ssh_pwauth: ${ssh_pwauth_yaml}

users:
  - name: $(yaml_single_quote "$USERNAME")
    gecos: Picker Robot Operator
    groups: [adm, dialout, cdrom, sudo, audio, video, plugdev, games, users, input, render, netdev, gpio, i2c, spi]
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    shell: /bin/bash
    lock_passwd: ${lock_passwd_yaml}
EOF
      if [[ -n "$pw_line" ]]; then
        printf '%s\n' "$pw_line"
      fi
      if [[ -n "$SSH_PUBKEY_CONTENT" ]]; then
        printf '    ssh_authorized_keys:\n'
        printf '      - %s\n' "$(yaml_single_quote "$SSH_PUBKEY_CONTENT")"
      fi
      cat <<EOF

runcmd:
  - [rfkill, unblock, wifi]
  - [iw, reg, set, $(yaml_single_quote "$WIFI_COUNTRY")]
EOF
    } > "${boot_mnt}/user-data"

    # Disable cloud-init network overwrite so our prioritized NetworkManager keyfiles stay authoritative
    mkdir -p "${root_mnt}/etc/cloud/cloud.cfg.d"
    cat > "${root_mnt}/etc/cloud/cloud.cfg.d/99-picker-network.cfg" <<'EOF'
# Picker manages prioritized eth0 + multi-Wi-Fi profiles directly via NetworkManager keyfiles.
network: {config: disabled}
EOF
    chmod 0644 "${root_mnt}/etc/cloud/cloud.cfg.d/99-picker-network.cfg"
  else
    log "  No cloud-init detected (Bookworm legacy mode); writing bootfs/userconf.txt..."
    local effective_hash="$PASSWORD_HASH"
    if [[ -z "$effective_hash" ]]; then
      # Locked account marker when key-only SSH is used
      effective_hash='!'
    fi
    printf '%s:%s\n' "$USERNAME" "$effective_hash" > "${boot_mnt}/userconf.txt"

    if [[ -n "$SSH_PUBKEY_CONTENT" ]]; then
      mkdir -p "${root_mnt}/etc/picker" "${root_mnt}/etc/systemd/system"
      printf '%s\n' "$SSH_PUBKEY_CONTENT" > "${root_mnt}/etc/picker/authorized_keys.seed"
      chmod 0644 "${root_mnt}/etc/picker/authorized_keys.seed"
      cat > "${root_mnt}/etc/systemd/system/picker-ssh-seed.service" <<EOF
[Unit]
Description=Install seeded SSH authorized_keys for ${USERNAME}
After=userconfig.service local-fs.target
ConditionPathExists=/etc/picker/authorized_keys.seed

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'u="${USERNAME}"; h=\$(getent passwd "\$u" | cut -d: -f6); [ -n "\$h" ] && install -d -m 0700 -o "\$u" -g "\$u" "\$h/.ssh" && install -m 0600 -o "\$u" -g "\$u" /etc/picker/authorized_keys.seed "\$h/.ssh/authorized_keys" && rm -f /etc/picker/authorized_keys.seed'

[Install]
WantedBy=multi-user.target
EOF
      enable_systemd_unit "$root_mnt" "picker-ssh-seed.service" "multi-user.target" || true
    fi
  fi

  # 2. Pre-install Official Tailscale Static ARM Binaries + Bootstrap Service
  log "2/6 Pre-installing official Tailscale (${TS_ARCH}) static binaries offline..."
  local ts_stage
  ts_stage="$(mktemp -d)"
  tar -xzf "$ts_archive" -C "$ts_stage"
  local ts_top
  ts_top="$(find "$ts_stage" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  [[ -n "$ts_top" && -f "${ts_top}/tailscale" && -f "${ts_top}/tailscaled" ]] \
    || die "Unexpected Tailscale archive structure in ${ts_archive}"

  install -d -m 0755 \
    "${root_mnt}/usr/local/bin" \
    "${root_mnt}/usr/local/sbin" \
    "${root_mnt}/etc/default" \
    "${root_mnt}/etc/systemd/system" \
    "${root_mnt}/etc/picker" \
    "${root_mnt}/var/lib/tailscale"

  install -m 0755 "${ts_top}/tailscale" "${root_mnt}/usr/local/bin/tailscale"
  install -m 0755 "${ts_top}/tailscaled" "${root_mnt}/usr/local/sbin/tailscaled"
  if [[ -f "${ts_top}/systemd/tailscaled.defaults" ]]; then
    install -m 0644 "${ts_top}/systemd/tailscaled.defaults" "${root_mnt}/etc/default/tailscaled"
  fi
  if [[ -f "${ts_top}/systemd/tailscaled.service" ]]; then
    sed \
      -e 's|/usr/sbin/tailscaled|/usr/local/sbin/tailscaled|g' \
      -e 's|/usr/bin/tailscale|/usr/local/bin/tailscale|g' \
      "${ts_top}/systemd/tailscaled.service" > "${root_mnt}/etc/systemd/system/tailscaled.service"
    chmod 0644 "${root_mnt}/etc/systemd/system/tailscaled.service"
  fi
  if [[ -f "${ts_top}/systemd/tailscale-online.target" ]]; then
    install -m 0644 "${ts_top}/systemd/tailscale-online.target" "${root_mnt}/etc/systemd/system/tailscale-online.target"
  fi
  if [[ -f "${ts_top}/systemd/tailscale-wait-online.service" ]]; then
    sed 's|/usr/bin/tailscale|/usr/local/bin/tailscale|g' \
      "${ts_top}/systemd/tailscale-wait-online.service" > "${root_mnt}/etc/systemd/system/tailscale-wait-online.service"
    chmod 0644 "${root_mnt}/etc/systemd/system/tailscale-wait-online.service"
  fi
  rm -rf "$ts_stage"

  enable_systemd_unit "$root_mnt" "tailscaled.service" "multi-user.target" || true

  # Install hardened one-shot Tailscale enrollment bootstrapper
  install -m 0755 "${SCRIPT_DIR}/picker-tailscale-bootstrap.sh" \
    "${root_mnt}/usr/local/sbin/picker-tailscale-bootstrap.sh"
  install -m 0644 "${SCRIPT_DIR}/picker-tailscale-bootstrap.service" \
    "${root_mnt}/etc/systemd/system/picker-tailscale-bootstrap.service"

  cat > "${root_mnt}/etc/picker/tailscale-bootstrap.env" <<EOF
TS_HOSTNAME="${HOSTNAME_VAL}"
TS_ACCEPT_DNS="true"
TS_ENABLE_SSH="true"
TS_EXTRA_ARGS=""
EOF
  chmod 0644 "${root_mnt}/etc/picker/tailscale-bootstrap.env"

  if [[ -n "$TAILSCALE_AUTHKEY_VAL" ]]; then
    set +x
    (
      umask 077
      printf '%s\n' "$TAILSCALE_AUTHKEY_VAL" > "${root_mnt}/etc/picker/tailscale.authkey"
    )
    chmod 0600 "${root_mnt}/etc/picker/tailscale.authkey"
    if [[ "$EUID" -eq 0 ]]; then
      chown 0:0 "${root_mnt}/etc/picker/tailscale.authkey"
    fi
    enable_systemd_unit "$root_mnt" "picker-tailscale-bootstrap.service" "multi-user.target" || true
    log "  Staged Tailscale authkey (0600, auto-shredded on first join) & enabled bootstrap unit."
  else
    warn "No Tailscale authkey provided; Tailscale is pre-installed offline — run 'sudo tailscale up --ssh --hostname=${HOSTNAME_VAL}' after first login."
  fi

  # 3. NetworkManager Profiles (eth0 DHCP + prioritized Multi-Wi-Fi) + mDNS + Wi-Fi country
  log "3/6 Configuring NetworkManager (eth0 + ${#WIFI_ENTRIES[@]} Wi-Fi profile(s)), mDNS, and regdom=${WIFI_COUNTRY}..."
  mkdir -p "${root_mnt}/etc/NetworkManager/system-connections"
  chmod 0755 "${root_mnt}/etc/NetworkManager/system-connections"

  local eth_uuid
  eth_uuid="$(deterministic_uuid "picker-eth0-${HOSTNAME_VAL}")"
  (
    umask 077
    cat > "${root_mnt}/etc/NetworkManager/system-connections/picker-eth0.nmconnection" <<EOF
[connection]
id=picker-eth0
uuid=${eth_uuid}
type=ethernet
interface-name=eth0
autoconnect=true
autoconnect-priority=200

[ethernet]

[ipv4]
method=auto

[ipv6]
addr-gen-mode=default
method=auto
EOF
  )
  chmod 0600 "${root_mnt}/etc/NetworkManager/system-connections/picker-eth0.nmconnection"
  if [[ "$EUID" -eq 0 ]]; then
    chown 0:0 "${root_mnt}/etc/NetworkManager/system-connections/picker-eth0.nmconnection"
  fi

  local idx=0
  if (( ${#WIFI_ENTRIES[@]} > 0 )); then
  for entry in "${WIFI_ENTRIES[@]}"; do
    set +x
    local ssid="${entry%%:*}"
    local psk="${entry#*:}"
    local prio=$((100 - idx * 10))
    if (( prio < 10 )); then prio=10; fi
    idx=$((idx + 1))

    local slug
    slug="$(printf '%s' "$ssid" | tr -cs 'A-Za-z0-9._-' '-' | sed 's/^-//;s/-$//' | cut -c1-32)"
    [[ -n "$slug" ]] || slug="net"
    local nm_id
    nm_id="$(printf 'picker-wifi-%02d-%s' "$idx" "$slug")"
    local nm_file="${root_mnt}/etc/NetworkManager/system-connections/${nm_id}.nmconnection"
    local nm_uuid
    nm_uuid="$(deterministic_uuid "${nm_id}-${ssid}")"

    (
      umask 077
      {
        printf '[connection]\n'
        printf 'id=%s\n' "$nm_id"
        printf 'uuid=%s\n' "$nm_uuid"
        printf 'type=wifi\n'
        printf 'autoconnect=true\n'
        printf 'autoconnect-priority=%d\n' "$prio"
        printf '\n[wifi]\n'
        printf 'mode=infrastructure\n'
        printf 'ssid=%s\n' "$ssid"
        if [[ -n "$psk" ]]; then
          printf '\n[wifi-security]\n'
          printf 'key-mgmt=wpa-psk\n'
          printf 'psk=%s\n' "$psk"
        fi
        printf '\n[ipv4]\nmethod=auto\n\n[ipv6]\naddr-gen-mode=default\nmethod=auto\n'
      } > "$nm_file"
    )
    chmod 0600 "$nm_file"
    if [[ "$EUID" -eq 0 ]]; then
      chown 0:0 "$nm_file"
    fi
    log "  Added Wi-Fi profile #${idx}: '${ssid}' (priority=${prio})"
  done
  fi

  # Set kernel Wi-Fi regulatory domain cleanly on cmdline.txt (idempotent single-line)
  if [[ -f "${boot_mnt}/cmdline.txt" ]]; then
    local cmdline
    cmdline="$(tr -d '\r\n' < "${boot_mnt}/cmdline.txt")"
    cmdline="$(printf '%s' "$cmdline" | sed -E 's/(^| )cfg80211\.ieee80211_regdom=[^ ]+//g' | xargs)"
    if [[ "$DISABLE_BT" == "true" ]]; then
      # Free GPIO14/15 PL011 UART (/dev/ttyAMA0) from Linux serial console / getty for ESP32-CAM
      cmdline="$(printf '%s' "$cmdline" | sed -E 's/(^| )console=(serial0|ttyAMA0),[^ ]+//g' | xargs)"
    fi
    printf '%s cfg80211.ieee80211_regdom=%s\n' "$cmdline" "$WIFI_COUNTRY" > "${boot_mnt}/cmdline.txt"
  fi

  # Unblock any pre-seeded systemd rfkill wifi state
  if [[ -d "${root_mnt}/var/lib/systemd/rfkill" ]]; then
    local rf
    for rf in "${root_mnt}/var/lib/systemd/rfkill"/*wlan* "${root_mnt}/var/lib/systemd/rfkill"/*wifi*; do
      [[ -f "$rf" ]] && printf '0\n' > "$rf"
    done
  fi

  # Enable NetworkManager-wait-online & avahi-daemon (mDNS <hostname>.local fallback)
  enable_systemd_unit "$root_mnt" "NetworkManager-wait-online.service" "network-online.target" || true
  enable_systemd_unit "$root_mnt" "avahi-daemon.service" "multi-user.target" || true

  # 4. Deterministic Hardware udev Rules
  log "4/6 Installing 99-picker-hardware.rules..."
  mkdir -p "${root_mnt}/etc/udev/rules.d"
  install -m 0644 "${SCRIPT_DIR}/99-picker-hardware.rules" \
    "${root_mnt}/etc/udev/rules.d/99-picker-hardware.rules"

  # 5. Headless Pi 3B V1.2 boot/config.txt tuning
  log "5/6 Tuning boot/config.txt for headless ${PI_MODEL}..."
  if [[ -f "${boot_mnt}/config.txt" ]]; then
    # Remove any prior managed block so re-runs are idempotent
    sed -i '/^# >>> picker-pi-setup >>>$/,/^# <<< picker-pi-setup <<<$/d' "${boot_mnt}/config.txt"

    if [[ "$PI_MODEL" == "pi3b" || "$PI_MODEL" == "pi2b" || "$PI_MODEL" == "pi1b" ]]; then
      # Comment out heavy desktop/CSI/audio overlays so gpu_mem=16 actually frees ~80-120 MB RAM
      sed -i \
        -e 's|^dtoverlay=vc4-kms-v3d$|#dtoverlay=vc4-kms-v3d # disabled by picker headless tuning|' \
        -e 's|^camera_auto_detect=1$|#camera_auto_detect=1 # USB UVC cameras used instead of CSI|' \
        -e 's|^display_auto_detect=1$|#display_auto_detect=1 # headless Pi|' \
        -e 's|^dtparam=audio=on$|#dtparam=audio=on # disabled by picker headless tuning|' \
        "${boot_mnt}/config.txt"
    fi

    {
      cat <<'EOF'

# >>> picker-pi-setup >>>
[all]
# Headless low-RAM / USB reliability tuning for Picker robot host
gpu_mem=16
max_usb_current=1
disable_splash=1
hdmi_blanking=2
dtparam=audio=off
# Hardware 2-channel PWM (GPIO12=PWM0 Pan, GPIO13=PWM1 Pitch) for 2-DOF Camera Arm
dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4
EOF
      if [[ "$DISABLE_BT" == "true" ]]; then
        printf 'enable_uart=1\ndtoverlay=disable-bt\ndtparam=i2c_arm=on\n'
      fi
      printf '# <<< picker-pi-setup <<<\n'
    } >> "${boot_mnt}/config.txt"
  fi

  if [[ "$DISABLE_BT" == "true" ]]; then
    mkdir -p "${root_mnt}/etc/systemd/system"
    ln -sfn /dev/null "${root_mnt}/etc/systemd/system/hciuart.service"
    ln -sfn /dev/null "${root_mnt}/etc/systemd/system/serial-getty@ttyAMA0.service"
    ln -sfn /dev/null "${root_mnt}/etc/systemd/system/serial-getty@serial0.service"
  fi

  # 6. Install picker-server.service ready for instant binary deployment
  log "6/6 Installing picker-server.service..."
  sed -e "s|^User=pi$|User=${USERNAME}|" -e "s|^Group=pi$|Group=${USERNAME}|" \
    -e "s|^ReadWritePaths=-/home/pi$|ReadWritePaths=-/home/${USERNAME}|" \
    "${SCRIPT_DIR}/picker-server.service" > "${root_mnt}/etc/systemd/system/picker-server.service"
  chmod 0644 "${root_mnt}/etc/systemd/system/picker-server.service"

  cat > "${root_mnt}/etc/default/picker-server" <<'EOF'
# Runtime environment & CLI arguments for /usr/local/bin/picker-server
PICKER_LISTEN="0.0.0.0:8080"
PICKER_PCB_PORT="/dev/picker-hand-pcb"
# Uncomment once servo adapters & cameras are plugged in:
# PICKER_ARM_PORT="/dev/picker-so101"
# PICKER_HAND_PORT="/dev/picker-hand-servos"
# PICKER_OV2640_CAM="ov2640=/dev/ttyAMA0:2000000"
# PICKER_OV7670_CAM="ov7670=/dev/ttyUSB0:921600"
# PICKER_V4L2_CAM="webcam=/dev/picker-webcam:640x480@30"
# PICKER_ESP32_CAM="front=http://cam-front.local:81/stream"
# PICKER_UPRIGHT_POSE_PATH="/home/pi/so101_upright_pose.json"
# PICKER_CAMERA_ORIENTATIONS_PATH="/home/pi/camera_orientations.json"
# PICKER_CAM_ARM_PWM="pwmchip0:0,1"
# PICKER_CAM_ARM_INVERT_PAN="false"
# PICKER_CAM_ARM_INVERT_PITCH="false"
PICKER_SERVER_ARGS=""
RUST_LOG=info
EOF
  chmod 0644 "${root_mnt}/etc/default/picker-server"

  mkdir -p "${root_mnt}/var/lib/picker"
  if [[ -n "$PICKER_BINARY_PATH" ]]; then
    install -d -m 0755 "${root_mnt}/usr/local/bin"
    install -m 0755 "$PICKER_BINARY_PATH" "${root_mnt}/usr/local/bin/picker-server"
    if [[ "$EUID" -eq 0 ]]; then
      chown 0:0 "${root_mnt}/usr/local/bin/picker-server"
    fi
    local bin_size
    bin_size="$(ls -lh "$PICKER_BINARY_PATH" | awk '{print $5}')"
    log "  Pre-installed picker-server binary (${bin_size}) -> /usr/local/bin/picker-server"
  fi
  enable_systemd_unit "$root_mnt" "picker-server.service" "multi-user.target" || true

  log "Offline provisioning complete!"
}

# ------------------------------------------------------------------------------
# Main execution flow
# ------------------------------------------------------------------------------
if [[ "$DOWNLOAD_ONLY" == "true" ]]; then
  ensure_archives
  log "Download-only mode complete. Cached files in: ${CACHE_DIR}"
  exit 0
fi

if [[ -n "$PROVISION_BOOT_DIR" ]]; then
  if [[ "$DRY_RUN" == "true" ]]; then
    log "[DRY RUN] Would provision boot='${PROVISION_BOOT_DIR}' root='${PROVISION_ROOT_DIR}' (arch=${ARCH}, hostname=${HOSTNAME_VAL}, user=${USERNAME}, wifi=${#WIFI_ENTRIES[@]}, binary=$( [[ -n "$PICKER_BINARY_PATH" ]] && echo yes || echo no ))"
    exit 0
  fi
  ensure_archives
  provision_mounted_fs "$PROVISION_BOOT_DIR" "$PROVISION_ROOT_DIR" "$TS_ARCHIVE"
  exit 0
fi

# Block-device mode
validate_target_device "$DEVICE"

if [[ "$DRY_RUN" == "true" ]]; then
  log "[DRY RUN] All safety checks passed. Would flash '${DEVICE}' (arch=${ARCH}, model=${PI_MODEL}, hostname=${HOSTNAME_VAL}, user=${USERNAME}, wifi=${#WIFI_ENTRIES[@]}, tailscale_key=$( [[ -n "$TAILSCALE_AUTHKEY_VAL" ]] && echo yes || echo no ), binary=$( [[ -n "$PICKER_BINARY_PATH" ]] && echo yes || echo no ))."
  exit 0
fi

if [[ "$SKIP_FLASH" != "true" && "$CONFIRM_WIPE" != "true" ]]; then
  die "Safety lock: pass --confirm-wipe to confirm completely erasing ${DEVICE}!"
fi

if [[ "$EUID" -ne 0 ]]; then
  die "Flashing and mounting block devices requires root privileges (re-run with sudo)."
fi

require_cmd dd
require_cmd xz
require_cmd mount
require_cmd umount
require_cmd tar

ensure_archives

REAL_DEV="$(readlink -f "$DEVICE")"
unmount_device_partitions "$REAL_DEV"

if [[ "$SKIP_FLASH" != "true" ]]; then
  log "Flashing ${OS_ARCHIVE} -> ${REAL_DEV} (this takes ~1-2 min depending on SD card speed)..."
  xz -dc "$OS_ARCHIVE" | dd of="$REAL_DEV" bs=4M conv=fsync status=progress
  sync
  if command -v partprobe >/dev/null 2>&1; then
    partprobe "$REAL_DEV" || true
  fi
  if command -v udevadm >/dev/null 2>&1; then
    udevadm settle || true
  fi
  sleep 2
fi

BOOT_PART="$(partition_path "$REAL_DEV" 1)"
ROOT_PART="$(partition_path "$REAL_DEV" 2)"
for _ in $(seq 1 10); do
  [[ -b "$BOOT_PART" && -b "$ROOT_PART" ]] && break
  sleep 1
done
[[ -b "$BOOT_PART" && -b "$ROOT_PART" ]] \
  || die "Expected partitions ${BOOT_PART} and ${ROOT_PART} did not appear after flashing"

MNT_ROOT="$(mktemp -d)"
BOOT_MNT="${MNT_ROOT}/bootfs"
ROOT_MNT="${MNT_ROOT}/rootfs"
mkdir -p "$BOOT_MNT" "$ROOT_MNT"

cleanup() {
  local rc=$?
  sync || true
  if mountpoint -q "$BOOT_MNT" 2>/dev/null; then
    umount "$BOOT_MNT" || true
  fi
  if mountpoint -q "$ROOT_MNT" 2>/dev/null; then
    umount "$ROOT_MNT" || true
  fi
  rmdir "$BOOT_MNT" "$ROOT_MNT" "$MNT_ROOT" 2>/dev/null || true
  sync || true
  exit "$rc"
}
trap cleanup EXIT

log "Mounting ${BOOT_PART} (bootfs) and ${ROOT_PART} (rootfs)..."
mount "$BOOT_PART" "$BOOT_MNT"
mount "$ROOT_PART" "$ROOT_MNT"

provision_mounted_fs "$BOOT_MNT" "$ROOT_MNT" "$TS_ARCHIVE"

sync
log "Unmounting & syncing SD card cleanly..."
# cleanup trap handles umount + final sync

log "==================================================================="
log "SD CARD READY! Insert into Raspberry Pi (${PI_MODEL}, ${ARCH}) and power on."
log "Connect in ~45-90s via:"
log "  Tailscale: ssh ${USERNAME}@${HOSTNAME_VAL}"
log "  mDNS LAN:  ssh ${USERNAME}@${HOSTNAME_VAL}.local"
if [[ -n "$PICKER_BINARY_PATH" ]]; then
  log "picker-server was pre-installed to /usr/local/bin/picker-server and will start on first boot!"
  log "Update anytime in < 10s via:"
else
  log "Then deploy picker-server in < 10s:"
fi
log "  ./robot/pi-setup/build_and_deploy_pi.sh --host ${USERNAME}@${HOSTNAME_VAL}"
log "==================================================================="
