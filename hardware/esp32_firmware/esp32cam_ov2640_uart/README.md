# AI-Thinker ESP32-CAM (OV2640) UART Camera + Serial-OTA Firmware

Zero-touch wired UART camera streaming, live runtime tuning, and dual-partition Serial-OTA firmware with 5-second Task Watchdog (TWDT) + automatic OTA boot self-test rollback.

## Hardware Target & Wiring

- **Board:** AI-Thinker ESP32-CAM (`esp32:esp32:esp32cam`, 4 MB Flash DIO 80 MHz, 4 MB PSRAM, `min_spiffs` dual-OTA partition scheme)
- **Sensor:** OmniVision OV2640 (`XCLK = 20 MHz`, hardware JPEG output in PSRAM, `CAMERA_GRAB_LATEST`)
- **UART Link:** ESP32 UART0 (`GPIO1 U0TXD` / `GPIO3 U0RXD`) wired to Raspberry Pi PL011 UART (`/dev/ttyAMA0`, 8N1, default `921600` baud, live upgradeable up to `2000000` baud)
- **Flash LED:** `GPIO4` (held LOW on boot; controlled via `FLASH 0|1`)

## Wire Protocol (`"CAM1"`)

### ESP32 -> Host (Framed Binary Packets)

Every packet begins with a 24-byte little-endian header (`<4sBBHIIII`), followed by `len` payload bytes:

| Offset | Size | Field | Description |
|-------:|-----:|-------|-------------|
| 0 | 4 | `magic` | ASCII `"CAM1"` |
| 4 | 1 | `type` | `0x01` JPEG, `0x02` RESP, `0x03` BOOT, `0x04` OTA_ACK, `0x05` OTA_ERR |
| 5 | 1 | `flags` | `MSG_JPEG`: `framesize_t`; `MSG_RESP`: `0 = OK`, `1 = ERR` |
| 6 | 2 | `meta` | `MSG_JPEG`: sensor capture duration (`ms`) |
| 8 | 4 | `seq` | Monotonic packet sequence number |
| 12 | 4 | `len` | Payload byte length (max `262144`) |
| 16 | 4 | `crc32` | IEEE 802.3 CRC-32 of payload (`0` when `len == 0`) |
| 20 | 4 | `hdr_crc32` | IEEE 802.3 CRC-32 of header bytes `[0..20]` |

### Host -> ESP32 (ASCII Commands, `\n`-terminated)

- `PING` / `INFO` — returns firmware version, active OTA partition, PSRAM/heap, resolution, quality, baud, frame count
- `SNAP` — captures and sends a single JPEG frame
- `STREAM_ON` / `STREAM_OFF` — starts/stops continuous JPEG streaming
- `SET_RES <QQVGA|QVGA|CIF|HVGA|VGA|SVGA|XGA|SXGA|UXGA>` — changes resolution live
- `SET_QUAL <4..63>` — changes JPEG quality live (lower = higher quality)
- `SET_FLIP <0|1> <0|1>` — sets horizontal mirror and vertical flip
- `SET_FPS <0..60>` — optional FPS limiter (`0` = unlimited)
- `SET_BAUD <115200|460800|921600|1500000|2000000>` — switches UART baud rate after sending `MSG_RESP`
- `FLASH <0|1>` — toggles `GPIO4` flash LED
- `CAM_REINIT`, `REBOOT`, `RTC_RESET`
- `OTA_BEGIN <len_dec> <crc32_hex>`, `OTA_CHUNK <offset> <len> <crc32_hex>` (+ raw binary chunk), `OTA_END`, `OTA_ABORT`

## Measured Performance (Wired `/dev/ttyAMA0`)

- `2000000` baud: ~18.8 FPS VGA (`640x480`), ~50.8 FPS QVGA (`320x240`), 0 CRC errors.

## Host CLI Usage

```bash
# Check camera health and OTA partition status
./esp32cam_client.py --port /dev/ttyAMA0 --baud 921600 ping

# Capture a single VGA JPEG frame
./esp32cam_client.py --port /dev/ttyAMA0 snap /tmp/ov2640.jpg --res VGA --qual 12

# Benchmark continuous streaming at 2 Mbaud
./esp32cam_client.py --port /dev/ttyAMA0 stream --count 30 --res VGA --qual 12 --test-baud 2000000
```

In production, `picker-cam`'s pure-Rust `SerialOv2640Handle` (`robot/crates/picker-cam/src/serial_ov2640.rs`) speaks this exact protocol natively with zero Python or C library dependencies.
