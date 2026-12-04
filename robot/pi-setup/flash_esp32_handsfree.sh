#!/usr/bin/env bash
# ==============================================================================
# flash_esp32_handsfree.sh
#
# "Set-it-and-forget-it" zero-touch firmware flasher for ESP32 camera boards
# connected to Raspberry Pi 3 Model B V1.2 (for autonomous/agentic dev loops).
#
# Supports three wiring modes:
#   1. --mode usb-auto     ESP32 DevKit (OV7670) plugged via micro-USB: uses
#                          built-in DTR/RTS auto-reset (add a 10 uF EN-GND cap
#                          if a clone ever hesitates).
#   2. --mode rst-pin      AI-Thinker ESP32-CAM (OV2640, no USB) with:
#                            Pi GPIO17 -> ESP32-CAM IO0 (boot strap)
#                            Pi GPIO27 -> ESP32-CAM RST switch active pad
#                          Drives both open-drain style (output-LOW to assert,
#                          input/high-Z when idle) so it never fights pull-ups.
#   3. --mode power-cycle  Zero-solder AI-Thinker ESP32-CAM (OV2640) with:
#                            Pi GPIO17 -> ESP32-CAM IO0 (boot strap)
#                            Pi GPIO27 -> 5V relay / high-side MOSFET switch
#                          Holds IO0 LOW across a 250 ms 5V power cycle to enter
#                          ROM download mode without soldering the RST pad.
#
# Usage examples (run on Raspberry Pi, or remotely via `ssh picker-pi ...`):
#   ./flash_esp32_handsfree.sh --mode usb-auto --port /dev/ttyUSB0 --bin build/ov7670.bin
#   ./flash_esp32_handsfree.sh --mode rst-pin --port /dev/ttyAMA0 --bin build/ov2640.bin
#   ./flash_esp32_handsfree.sh --mode power-cycle --port /dev/ttyAMA0 --bin build/ov2640.bin --active-low-power
# ==============================================================================
set -euo pipefail

MODE="rst-pin"
PORT="/dev/ttyAMA0"
BAUD="921600"
CHIP="esp32"
FLASH_ADDR="0x10000"
BIN_PATH=""
IO0_GPIO="17"
RST_GPIO="27"
ACTIVE_LOW_POWER="false"
SERVICE_NAME="picker-server.service"
MANAGE_SERVICE="true"
DRY_RUN="false"

log()  { printf '[esp32-flash] %s\n' "$*"; }
die()  { printf '[esp32-flash] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: flash_esp32_handsfree.sh --bin FILE [OPTIONS]

Required:
  --bin FILE              Firmware image (.bin) to flash

Options:
  --mode MODE             rst-pin (default) | power-cycle | usb-auto
  --port DEV              Serial port (default: /dev/ttyAMA0; e.g. /dev/ttyUSB0)
  --baud RATE             Flash baud rate (default: 921600)
  --chip CHIP             esptool chip (default: esp32)
  --addr HEX              Flash offset (default: 0x10000 for app; use 0x0 for merged bin)
  --io0-gpio BCM          Raspberry Pi BCM GPIO wired to ESP32 IO0 (default: 17)
  --rst-gpio BCM          Raspberry Pi BCM GPIO wired to RST pad or 5V switch (default: 27)
  --active-low-power      For --mode power-cycle: relay/MOSFET turns 5V OFF when GPIO is HIGH
                          (default assumes HIGH=5V ON, LOW=5V OFF; invert with this flag)
  --keep-service          Do not stop/restart picker-server.service around flashing
  --dry-run               Print GPIO & esptool sequence without touching hardware
  -h, --help              Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)             MODE="${2:-}"; shift 2 ;;
    --port)             PORT="${2:-}"; shift 2 ;;
    --baud)             BAUD="${2:-}"; shift 2 ;;
    --chip)             CHIP="${2:-}"; shift 2 ;;
    --addr)             FLASH_ADDR="${2:-}"; shift 2 ;;
    --bin)              BIN_PATH="${2:-}"; shift 2 ;;
    --io0-gpio)         IO0_GPIO="${2:-}"; shift 2 ;;
    --rst-gpio)         RST_GPIO="${2:-}"; shift 2 ;;
    --active-low-power) ACTIVE_LOW_POWER="true"; shift ;;
    --keep-service)     MANAGE_SERVICE="false"; shift ;;
    --dry-run)          DRY_RUN="true"; shift ;;
    -h|--help)          usage; exit 0 ;;
    *)                  die "Unknown option: $1 (try --help)" ;;
  esac
done

case "$MODE" in
  rst-pin|power-cycle|usb-auto) ;;
  *) die "Unsupported --mode '${MODE}' (expected rst-pin, power-cycle, or usb-auto)" ;;
esac

[[ -n "$BIN_PATH" ]] || die "Missing required --bin FILE"
if [[ "$DRY_RUN" != "true" ]]; then
  [[ -f "$BIN_PATH" ]] || die "Firmware file not found: ${BIN_PATH}"
  [[ -e "$PORT" ]] || die "Serial port not found: ${PORT}"
fi

# ------------------------------------------------------------------------------
# Raspberry Pi GPIO helpers (prefers Trixie/Bookworm `pinctrl`, falls back to `raspi-gpio`)
# ------------------------------------------------------------------------------
GPIO_TOOL=""
detect_gpio_tool() {
  if [[ "$DRY_RUN" == "true" ]]; then
    GPIO_TOOL="dry-run"
    return
  fi
  if command -v pinctrl >/dev/null 2>&1; then
    GPIO_TOOL="pinctrl"
  elif command -v raspi-gpio >/dev/null 2>&1; then
    GPIO_TOOL="raspi-gpio"
  else
    die "Neither 'pinctrl' nor 'raspi-gpio' found. Install with: sudo apt install -y raspi-utils"
  fi
}

gpio_drive_low() {
  local pin="$1"
  if [[ "$DRY_RUN" == "true" ]]; then
    log "[dry-run] GPIO${pin} -> OUTPUT LOW"
    return
  fi
  if [[ "$GPIO_TOOL" == "pinctrl" ]]; then
    pinctrl set "$pin" op dl
  else
    raspi-gpio set "$pin" op dl
  fi
}

gpio_drive_high() {
  local pin="$1"
  if [[ "$DRY_RUN" == "true" ]]; then
    log "[dry-run] GPIO${pin} -> OUTPUT HIGH"
    return
  fi
  if [[ "$GPIO_TOOL" == "pinctrl" ]]; then
    pinctrl set "$pin" op dh
  else
    raspi-gpio set "$pin" op dh
  fi
}

gpio_release_hiz() {
  local pin="$1"
  if [[ "$DRY_RUN" == "true" ]]; then
    log "[dry-run] GPIO${pin} -> INPUT (high-Z, no pull)"
    return
  fi
  if [[ "$GPIO_TOOL" == "pinctrl" ]]; then
    pinctrl set "$pin" ip pn
  else
    raspi-gpio set "$pin" ip pn
  fi
}

power_off() {
  if [[ "$ACTIVE_LOW_POWER" == "true" ]]; then
    gpio_drive_high "$RST_GPIO"
  else
    gpio_drive_low "$RST_GPIO"
  fi
}

power_on() {
  if [[ "$ACTIVE_LOW_POWER" == "true" ]]; then
    gpio_drive_low "$RST_GPIO"
  else
    gpio_drive_high "$RST_GPIO"
  fi
}

enter_bootloader() {
  case "$MODE" in
    rst-pin)
      log "Entering ROM bootloader via GPIO${IO0_GPIO} (IO0) + GPIO${RST_GPIO} (RST open-drain)..."
      gpio_drive_low "$IO0_GPIO"
      sleep 0.05
      gpio_drive_low "$RST_GPIO"
      sleep 0.08
      gpio_release_hiz "$RST_GPIO"
      sleep 0.15
      gpio_release_hiz "$IO0_GPIO"
      ;;
    power-cycle)
      log "Entering ROM bootloader via GPIO${IO0_GPIO} (IO0) + GPIO${RST_GPIO} (5V power-cycle)..."
      gpio_drive_low "$IO0_GPIO"
      power_off
      sleep 0.25
      power_on
      sleep 0.20
      gpio_release_hiz "$IO0_GPIO"
      ;;
    usb-auto)
      log "Using built-in USB-UART DTR/RTS auto-reset on ${PORT}."
      ;;
  esac
}

reboot_to_app() {
  case "$MODE" in
    rst-pin)
      log "Resetting ESP32-CAM into application firmware..."
      gpio_release_hiz "$IO0_GPIO"
      sleep 0.05
      gpio_drive_low "$RST_GPIO"
      sleep 0.08
      gpio_release_hiz "$RST_GPIO"
      ;;
    power-cycle)
      log "Power-cycling ESP32-CAM into application firmware..."
      gpio_release_hiz "$IO0_GPIO"
      power_off
      sleep 0.25
      power_on
      ;;
    usb-auto)
      ;;
  esac
}

# Detect esptool command
ESPTOOL_CMD=()
detect_esptool() {
  if [[ "$DRY_RUN" == "true" ]]; then
    ESPTOOL_CMD=(esptool.py)
    return
  fi
  if command -v esptool.py >/dev/null 2>&1; then
    ESPTOOL_CMD=(esptool.py)
  elif command -v esptool >/dev/null 2>&1; then
    ESPTOOL_CMD=(esptool)
  elif python3 -c 'import esptool' >/dev/null 2>&1; then
    ESPTOOL_CMD=(python3 -m esptool)
  else
    die "esptool not installed. Install once on the Pi: pipx install esptool  (or python3 -m pip install --user esptool)"
  fi
}

SERVICE_WAS_ACTIVE="false"
cleanup() {
  if [[ "$MODE" == "rst-pin" ]]; then
    gpio_release_hiz "$IO0_GPIO" || true
    gpio_release_hiz "$RST_GPIO" || true
  elif [[ "$MODE" == "power-cycle" ]]; then
    gpio_release_hiz "$IO0_GPIO" || true
    power_on || true
  fi
  if [[ "$SERVICE_WAS_ACTIVE" == "true" && "$DRY_RUN" != "true" ]]; then
    log "Restarting ${SERVICE_NAME}..."
    sudo systemctl start "$SERVICE_NAME" || true
  fi
}
trap cleanup EXIT

if [[ "$MODE" != "usb-auto" ]]; then
  detect_gpio_tool
fi
detect_esptool

if [[ "$MANAGE_SERVICE" == "true" && "$DRY_RUN" != "true" ]]; then
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$SERVICE_NAME"; then
    SERVICE_WAS_ACTIVE="true"
    log "Temporarily stopping ${SERVICE_NAME} to release ${PORT}..."
    sudo systemctl stop "$SERVICE_NAME"
    sleep 0.3
  fi
fi

enter_bootloader

if [[ "$MODE" == "usb-auto" ]]; then
  FLASH_ARGS=(
    --chip "$CHIP"
    --port "$PORT"
    --baud "$BAUD"
    --before default_reset
    --after hard_reset
    write_flash -z "$FLASH_ADDR" "$BIN_PATH"
  )
else
  FLASH_ARGS=(
    --chip "$CHIP"
    --port "$PORT"
    --baud "$BAUD"
    --before no_reset
    --after no_reset
    write_flash -z "$FLASH_ADDR" "$BIN_PATH"
  )
fi

if [[ "$DRY_RUN" == "true" ]]; then
  log "[dry-run] Would run: ${ESPTOOL_CMD[*]} ${FLASH_ARGS[*]}"
else
  log "Flashing ${BIN_PATH} -> ${PORT} @ ${BAUD} baud (addr ${FLASH_ADDR})..."
  "${ESPTOOL_CMD[@]}" "${FLASH_ARGS[@]}"
fi

reboot_to_app
log "Done! ESP32 flashed and rebooted cleanly with zero manual button presses."
