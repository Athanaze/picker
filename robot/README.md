# Picker Rust Robot Harness (`robot/`)

> **Navigation:** [Project Root README](../README.md) · [`agy-openai-proxy` (Local `agy` OpenAI Server)](crates/agy-openai-proxy/README.md) · [Raspberry Pi 3B V1.2 Headless Setup & Cross-Deploy](pi-setup/README.md)

Ultra-low-latency, safety-first pure-Rust runtime unifying the **STM32G431 Rev-B2 4-tier hand PCB**, **multi-camera native hardware MJPEG V4L2 + ESP32-CAM streams**, **Feetech `STS3215` (SO-101 arm) + `SCS0009` (Amazing Hand) servos**, the **corridor rover ESC watchdog**, an **unoverridable `< 1 ms` crash E-STOP supervisor**, an **OpenAI-compatible closed-loop agent runner**, and a **local `agy` CLI OpenAI HTTP proxy**.

Built with **zero system C library dependencies** (`rustls` + `webpki-roots`, pure-Rust Linux V4L2 `ioctl`/`mmap` via `libc`, pure-Rust `termios` serial via `libc`) for effortless static cross-compilation to **Raspberry Pi 3 Model B V1.2 (`aarch64-unknown-linux-musl`)** and **ARMv7 (`armv7-unknown-linux-musleabihf`)**.

---

## Workspace Crates

| Crate | Role | Key Guarantees |
|---|---|---|
| [`picker-core`](crates/picker-core/) | Shared telemetry, state, actions, monotonic clock, lock-free seqlock ring | `PcbTelemetry`, `ArmHandState`, `CrashEvent`, `CrashReason` are strictly `Copy` (zero heap alloc on hot path); `CapturedFrame` wraps `Arc<Vec<u8>>` for zero-copy fan-out |
| [`picker-pcb`](crates/picker-pcb/) | Rev-B2 `STM32G431` serial reader (`termios`), CRC-16/CCITT-FALSE & JSON parser, `MockPcbSource` | Exact wire parity with `hardware/fsr_usb_stm32g431/firmware/src/protocol.c` (`0x01` 24 B, `0x02` text, `0x03` 42 B 4-tier binary, CSV, and `POST`/`STATUS` JSON); zero heap alloc on binary/CSV RX; direct synchronous hook into `picker-safety` |
| [`picker-safety`](crates/picker-safety/) | Unoverridable `< 1 ms` crash & staleness E-STOP supervisor | Guards all 6 crash triggers (`INT1` hardware latch, `\|a\| > 3.5 g` or `\|Δa\| > 2.5 g`, acoustic mic spike, FSR over-force / short-circuit, `> 100 ms` PCB or `> 150 ms` corridor tag staleness, manual `/estop`); blocks ALL actions until explicit human `clear_estop(confirm_token)` |
| [`picker-cam`](crates/picker-cam/) | Pure-Rust V4L2 MMAP hardware MJPEG/JPEG + ESP32-CAM HTTP MJPEG + wired UART `OV2640` / USB-Serial `OV7670` + `MockCamera` + on-demand 90° CW JPEG rotation | Dedicated OS thread per camera draining frames into a drop-oldest `LatestFrameSlot` (**zero frame queuing latency**) with live `CameraControl`, canonical `rotation_deg`, and rolling FPS/wire-ms telemetry; zero `libv4l`/OpenCV deps |
| [`picker-servos`](crates/picker-servos/) | Feetech `STS3215` (LE) + `SCS0009` (BE) 1 Mbps half-duplex UART + rover UDP sink | Implements `PING`, `READ`, `WRITE`, `SYNC_READ`, `SYNC_WRITE`, `WritePosEx`, 12 Hz background `ArmPoller`, `[350..=3750]` + `> 900 mA` overcurrent soft-hold guard, and compile-time pre-encoded `ESTOP_BROADCAST_TORQUE_OFF` (`0xFE`) |
| [`picker-ui`](crates/picker-ui/) | Zero-dependency embedded Mission Control Web UI (`/` + `/ui/*`) + 24-byte `PKJF` binary frame codec | 100% offline-capable dark telemetry dashboard compiled directly into `picker-server` via `include_str!` (`createImageBitmap` 1-slot camera canvases, 6-DOF SO-101 sliders, Rev-B2 sensor meters, E-STOP bar, LLM panel) |
| [`picker-server`](crates/picker-server/) | Axum HTTP/JSON/MJPEG/WebSocket robot server + embedded Mission Control UI + unified OpenAI closed-loop controller | Serves Mission Control at `/`, binary `WS /ws/cam/{name}` (`PKJF`), ~15 Hz `WS /ws/telemetry` (instant E-STOP wakeup), `POST /cameras/{name}/control`, `POST /agent/{config,step}`, `POST /action` (`423 Locked` on E-STOP), and `--remote-pi` mode |
| [`agy-openai-proxy`](crates/agy-openai-proxy/README.md) | Pure-Rust OpenAI-compatible HTTP proxy wrapping local `agy` CLI | Warm persistent `stream-json` worker pool, `/dev/shm` RAII base64 frame staging, strict `--sandbox` read-only rules, `json_schema` structured outputs, and SSE streaming |

See [`pi-setup/README.md`](pi-setup/README.md) for headless Raspberry Pi 3B V1.2 SD-card provisioning (Tailscale auto-shred bootstrap, Ethernet/Wi-Fi, deterministic udev symlinks), 1-command static musl cross-deployment, and **[hands-free agentic ESP32 flashing (`OV7670` + `OV2640`)](pi-setup/README.md#7-hands-free-agentic-esp32-flashing-set-it-and-forget-it)**.

---

## Quick Start (Laptop Mock Mode)

Run the entire robot harness locally with deterministic 500 Hz CRC-16 mock PCB telemetry, mock SO-101 + Amazing Hand buses, 2× valid JPEG mock cameras, and the live `< 1 ms` crash supervisor:

```bash
cd robot
cargo run -p picker-server -- --mock-hardware --listen 127.0.0.1:8080
# (`--mock` is an equivalent shorthand for `--mock-hardware`)
```

Open **Mission Control Web UI** directly in your browser at **`http://127.0.0.1:8080/`** (or **`http://picker-pi:8080/`** over Tailscale on the Pi) for live zero-backlog binary camera streams (`WS /ws/cam/{name}`), ~15 Hz pushed telemetry (`WS /ws/telemetry` with instant E-STOP wakeup), 6-DOF SO-101 arm tick sliders & presets, Rev-B2 hand sensor meters, and unified LLM closed-loop controls (`POST /agent/config`, `POST /agent/step`).

Test the live endpoints:

```bash
# Health & full sensor/latency/safety telemetry
curl -s http://127.0.0.1:8080/health | jq
curl -s http://127.0.0.1:8080/state | jq

# Grab zero-copy latest JPEG camera frame
curl -s http://127.0.0.1:8080/cameras/cam0/latest.jpg -o frame.jpg

# Execute a bounded arm delta action
curl -s -X POST http://127.0.0.1:8080/action \
  -H 'content-type: application/json' \
  -d '{"type":"move_arm_delta","delta_rad":[0.05,0,0,0,0,0],"speed_fraction":0.3}' | jq

# Inject a Rev-B2 hardware INT1 crash -> triggers < 1 ms E-STOP!
curl -s -X POST http://127.0.0.1:8080/mock/crash \
  -H 'content-type: application/json' \
  -d '{"kind":"hardware_int1"}' | jq

# Subsequent LLM actions are unoverridably blocked with HTTP 423 Locked
curl -i -X POST http://127.0.0.1:8080/action \
  -H 'content-type: application/json' \
  -d '{"type":"stop"}'

# Explicit human reset with confirmation token
curl -s -X POST http://127.0.0.1:8080/estop/clear \
  -H 'content-type: application/json' \
  -d '{"confirm_token":"HUMAN_CLEAR_OK"}' | jq
```

---

## Hardware Deployment (Raspberry Pi 3B V1.2 + Tailscale)

### 1. Boot, Connect & Deploy Updates Over Tailscale

Insert the provisioned microSD card (see [`pi-setup/README.md`](pi-setup/README.md)), plug in **Ethernet** and a **5 V / 2.5–3 A** power supply, wait **~45–90 seconds** for first-boot `cloud-init` + Tailscale join (which auto-shreds the staged auth key on the Pi), and connect:

```bash
ssh picker-pi
# (or LAN mDNS fallback: ssh pi@picker-pi.local)
```

> **Pi 3B V1.2 USB Power Note:** All four USB-A ports share a single `480 Mbps` USB 2.0 root hub and `1.2 A` total current budget. Plug multiple webcams + SO-101 + Amazing Hand + STM32 Rev-B2 PCB through a **powered USB hub** so the Pi never browns out.

Push updated Rust code from your x86_64 laptop anytime (`~2–5 s` incremental static `aarch64-unknown-linux-musl` cross-compile + atomic `scp` + systemd restart):

```bash
./pi-setup/build_and_deploy_pi.sh --host picker-pi
```

### 2. Run `picker-server` on the Raspberry Pi

`picker-server.service` starts `/usr/local/bin/picker-server` automatically on boot (configured via `/etc/default/picker-server`). To run manually with explicit hardware ports:

```bash
picker-server \
  --listen 0.0.0.0:8080 \
  --pcb-port /dev/picker-hand-pcb \
  --pcb-baud 921600 \
  --arm-port /dev/picker-so101 \
  --upright-pose-path /home/pi/so101_upright_pose.json \
  --hand-port /dev/picker-hand-servos \
  --servo-baud 1000000 \
  --ov2640-cam ov2640=/dev/ttyAMA0:2000000 \
  --ov7670-cam ov7670=/dev/ttyUSB0:921600 \
  --v4l2-cam webcam=/dev/picker-webcam:640x480@30 \
  --esp32-cam front=http://cam-front.local:81/stream \
  --camera-orientations-path /home/pi/camera_orientations.json \
  --rover-udp 192.168.4.1:4210
```

> **Wired Cameras, V4L2 JPEG & Unified 90° Orientation:**
> - `--ov2640-cam name=/dev/ttyAMA0[:2000000]` (`PICKER_OV2640_CAM`) spawns the pure-Rust UART `OV2640` driver (with live mid-stream `POST /cameras/{name}/control` resolution/quality/flash tuning).
> - `--ov7670-cam name=/dev/ttyUSB0[:921600]` (`PICKER_OV7670_CAM`) spawns the `DTR=false, RTS=false` USB-Serial `OV7670` driver.
> - `--v4l2-cam name=/dev/picker-webcam:640x480@30` (`PICKER_V4L2_CAM`) supports both UVC `MJPG` and JFIF `JPEG` (`V4L2_PIX_FMT_JPEG`, e.g. `gspca_zc3xx` Logitech QuickCam).
> - `--esp32-cam name=http://host/stream` (`PICKER_ESP32_CAM`) connects to Wi-Fi HTTP MJPEG cameras.
> - **Synced Orientation:** `POST /cameras/{name}/control` accepts `{"rotation_deg": 0|90|180|270}` for **all** cameras (persisted via `--camera-orientations-path` / `PICKER_CAMERA_ORIENTATIONS_PATH`). Live `/ws/cam/{name}` stays zero-copy raw JPEG (rotated on browser `<canvas>`), while `GET /cameras/{name}/snapshot.jpg` (pass `?raw=1` for unrotated bytes) and the LLM harness deliver pixel-rotated JPEGs in the exact same orientation.
> - Open **`http://picker-pi:8080/`** in any browser over Tailscale for Mission Control (`/ws/cam/{name}` + `/ws/telemetry`).
> - Pass `--allow-no-pcb` only when benchtesting the SO-101 arm before the STM32 hand PCB is connected (manual E-STOP, action bounds, and `> 900 mA` servo overcurrent protection remain enforced).

### 3. Run the `$0`-Cost `agy` OpenAI Proxy + Split-Mode LLM Loop on Your Laptop

Run LLM inference on your fast laptop over Tailscale while keeping the low-latency sensor/camera daemon and `< 1 ms` crash supervisor on the Pi:

```bash
# Terminal 1 (laptop): start warm sandboxed OpenAI-compatible agy proxy on port 8787
cd robot
cargo run --release -p agy-openai-proxy -- --prewarm

# Terminal 2 (laptop): run OpenAI closed-loop agent talking to picker-server on the Pi
cd robot
cargo run --release -p picker-server -- \
  --remote-pi http://picker-pi:8080 \
  --llm-endpoint http://127.0.0.1:8787/v1 \
  --llm-model gemini-4-hydrogen-low \
  --loop-hz 2.0
```

The crash supervisor runs locally on the Pi in dedicated OS threads (`picker-pcb-rx` and `picker-safety-wdg`), so even if Tailscale drops or the LLM requests an unsafe move, the Pi dispatches hardware E-STOP in `< 1 ms` and rejects subsequent `/action` calls with HTTP `423 Locked`.

---

## Testing & Cross-Compilation

```bash
# Run full workspace unit + HTTP/OpenAI integration tests
cargo test --workspace -- --nocapture

# Verify zero compiler / clippy warnings
cargo clippy --workspace --all-targets -- -D warnings

# 1-command static cross-compile for Raspberry Pi 3B V1.2 (aarch64-unknown-linux-musl, ~5.2 MB static binary with embedded Mission Control UI):
# Automatically configures rust-lld (-C linker-flavor=ld.lld -C target-feature=+crt-static) and
# a zig-cc wrapper (stripping --target=*) for ring C/asm cross-compilation:
./pi-setup/build_and_deploy_pi.sh --build-only

# Or deploy directly over Tailscale in < 10s incremental:
./pi-setup/build_and_deploy_pi.sh --host pi@picker-pi
```
