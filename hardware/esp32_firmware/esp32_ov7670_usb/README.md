# ESP32 DevKit + OV7670 (No-FIFO) USB-Serial Camera Firmware

USB-serial streaming firmware (`921600` baud 8N1) for an ESP32 DevKit (`ESP32-D0WD`, 4 MB flash, no PSRAM) wired directly to a parallel OmniVision OV7670 camera module (no FIFO).

## Verified 14-Wire GPIO Pinout

Reverse-engineered and live-verified against the OV7670 SCCB ID registers (`0x21`: `PID = 0x76`, `VER = 0x73`, `MIDH = 0x7F`, `MIDL = 0xA2`):

| OV7670 Signal | ESP32 GPIO | Notes |
|---------------|-----------:|-------|
| `SIOD` (SDA) | `GPIO 21` | Bit-banged ~25 kHz open-drain SCCB (`sccb_ov7670.c`) |
| `SIOC` (SCL) | `GPIO 22` | Bit-banged ~25 kHz open-drain SCCB (`sccb_ov7670.c`) |
| `VSYNC` | `GPIO 34` | Input-only pin |
| `HREF` | `GPIO 35` | Input-only pin |
| `XCLK` (MCLK) | `GPIO 32` | LEDC 10 MHz clock output |
| `PCLK` | `GPIO 33` | Pixel clock |
| `D0` | `GPIO 27` | Parallel data bit 0 |
| `D1` | `GPIO 17` | Parallel data bit 1 |
| `D2` | `GPIO 16` | Parallel data bit 2 |
| `D3` | `GPIO 15` | Parallel data bit 3 |
| `D4` | `GPIO 14` | Parallel data bit 4 |
| `D5` | `GPIO 13` | Parallel data bit 5 |
| `D6` | `GPIO 12` | **Boot strapping pin (`MTDI`) — see note below!** |
| `D7` | `GPIO 4` | Parallel data bit 7 |
| `PWDN` / `RESET` | `-1` (NC) | Tied directly on module |

## Hardware Quirks Handled in Software

1. **OV7670 No-Repeated-Start SCCB (`sccb_ov7670.c`):** ESP-IDF 5.x `sccb-ng` uses I2C Repeated Start, which OV7670 NACKs. `sccb_ov7670.c` provides an open-drain ~25 kHz bit-banged SCCB implementation with an explicit STOP condition between register-write and register-read phases.
2. **`D6 = GPIO12 (MTDI)` Boot-Strap Caution:** If the host toggles RTS to reset the ESP32 while the OV7670 happens to drive `D6 = HIGH`, the ESP32 latches `VDD_SDIO = 1.8 V` and fails to read its 3.3 V flash.
   - Host drivers MUST open `/dev/ttyUSB0` with **`DTR = false, RTS = false`** (`TIOCMBIC` + `HUPCL` cleared) so opening the port does not reset the board.
   - Before an intentional reset, send `'z'` to put the OV7670 into soft-sleep (`COM2 = 0x10`, tristating `D0..D7`).
   - If the board is already stuck in a boot loop, `capture_ov7670.py`'s `unstick_gpio12()` clocks `XCLK (GPIO32)` via ROM bootloader registers until `GPIO12 == 0`, then performs a hard reset.

## Wire Protocol (`"OV76"`)

Default serial settings: `/dev/ttyUSB0` @ `921600` baud, 8N1, `DTR=false, RTS=false`.

### Host -> ESP32 (Single-Byte Commands, No Newline)

- `'p'` -> replies `PONG\r\n`
- `'i'` -> prints sensor/heap/pinout `INFO ...` line
- `'g'` -> captures & sends 1 QVGA `GRAY8` frame
- `'j'` -> captures & sends 1 QVGA `JPEG` frame (`frame2jpg_cb`, quality 82, 32 KB static DRAM buffer)
- `'s'` -> continuous `GRAY8` stream (stopped by sending any byte, e.g. `'x'`, replies `STREAM_STOP`)
- `'S'` -> continuous `JPEG` stream (stopped by sending any byte, e.g. `'x'`, replies `STREAM_STOP`)
- `'z'` -> OV7670 soft-sleep (`COM2 = 0x10`), replies `SLEEP_OK`
- `'q'` / `'r'` / `'v'` -> switch capture mode (`QVGA GRAY8` / `QQVGA RGB565` / `QQVGA GRAY8`)
- `'1'` / `'2'` -> switch `XCLK` to `10 MHz` / `20 MHz`
- `'C'` / `'c'` -> enable/disable sensor test colorbar

### ESP32 -> Host (Framed Binary Frame)

| Offset | Size | Field | Description |
|-------:|-----:|-------|-------------|
| 0 | 4 | `magic` | ASCII `"OV76"` |
| 4 | 2 | `width` | Frame width (`u16` LE, e.g. `320`) |
| 6 | 2 | `height` | Frame height (`u16` LE, e.g. `240`) |
| 8 | 1 | `fmt` | `1 = GRAY8`, `2 = RGB565`, `3 = JPEG`, `4 = YUV422` |
| 9 | 1 | `flags` | Reserved (`0`) |
| 10 | 4 | `length` | Payload byte length (`u32` LE) |
| 14 | `length` | `payload` | Raw pixel or JPEG bytes |
| `14 + length` | 4 | `crc32` | IEEE 802.3 CRC-32 of `payload` (`u32` LE) |

## Measured Performance (`/dev/ttyUSB0` @ `921600`)

- `320x240` QVGA JPEG (`qual=82`): ~11.6 KB/frame, ~4.17 FPS continuous stream, 0 CRC errors.
- `320x240` QVGA GRAY8 (lossless): 76,800 B/frame, ~1.11 FPS continuous stream, 0 CRC errors.

## Host CLI Usage

```bash
# Query sensor info
./capture_ov7670.py --port /dev/ttyUSB0 --info

# Capture a single QVGA JPEG frame
./capture_ov7670.py --port /dev/ttyUSB0 --jpg /tmp/ov7670.jpg
```

In production, `picker-cam`'s pure-Rust `SerialOv7670Handle` (`robot/crates/picker-cam/src/serial_ov7670.rs`) implements this exact protocol with `DTR=false, RTS=false` and automatic 3-second stall recovery.
