# Raspberry Pi Headless Provisioning & Instant Rust Cross-Compilation

> **Navigation:** [Project Root README](../../README.md) · [Rust Robot Harness (`robot/`)](../README.md) · [`agy-openai-proxy` (Local `agy` OpenAI Server)](../crates/agy-openai-proxy/README.md)

Turnkey headless setup for running the Picker robot server on a **Raspberry Pi 3 Model B V1.2** (`BCM2837` quad-core `ARM64` / `aarch64`, 1 GB RAM, built-in 2.4 GHz Wi-Fi + Ethernet) — with **zero monitor, zero keyboard, zero on-Pi compilation**, offline Tailscale pre-installation, multi-Wi-Fi fallback, deterministic USB hardware symlinks, and **`< 10 s` laptop-to-Pi static Rust deploys**.

---

## Contents

| File | Purpose |
|---|---|
| [`flash_and_provision_pi.sh`](flash_and_provision_pi.sh) | Downloads & SHA-256 verifies official Raspberry Pi OS Lite + static Tailscale ARM binaries, safely flashes a removable SD card, and pre-provisions SSH, Tailscale, multi-Wi-Fi, udev rules, `config.txt`, and systemd units **offline before first boot**. |
| [`build_and_deploy_pi.sh`](build_and_deploy_pi.sh) | Cross-compiles `picker-server` into a statically linked ARM musl binary on the x86\_64 laptop (`rust-lld` + optional `zig cc`), atomically `scp`s it to `pi@picker-pi`, restarts `picker-server.service`, and probes `/health`. |
| [`99-picker-hardware.rules`](99-picker-hardware.rules) | Device symlinks and permissions for the [Rev E3 camera controller application](#camera-controller-updates-over-ssh), Rev-B2 `STM32G431` hand PCB (`/dev/picker-hand-pcb`), Feetech servo buses (`/dev/picker-so101`, `/dev/picker-hand-servos`), V4L2 MJPEG/JPEG webcams (`/dev/picker-webcam`, `/dev/picker-cam-0..3`), and Hardware PWM (`/sys/class/pwm/pwmchip*`). |
| [`picker-server.service`](picker-server.service) | Hardened, low-latency systemd service unit for `/usr/local/bin/picker-server` (`ConditionPathExists` prevents crash-loops before first deploy). |
| [`picker-tailscale-bootstrap.service`](picker-tailscale-bootstrap.service) + [`picker-tailscale-bootstrap.sh`](picker-tailscale-bootstrap.sh) | One-shot Tailscale enrollment daemon that waits for network, joins with `--ssh --hostname=picker-pi --accept-dns=true`, **securely shreds `/etc/picker/tailscale.authkey`**, and disables itself. |
| [`flash_esp32_handsfree.sh`](flash_esp32_handsfree.sh) | Zero-touch ESP32 firmware flasher on the Pi (`--mode usb-auto` for micro-USB `OV7670` DevKit, `--mode rst-pin` or `--mode power-cycle` for no-USB `ESP32-CAM OV2640`; see [corridor buggy §5](../../hardware/corridor_buggy/README.md#5-on-hand-esp32-camera-boards-ov7670--ov2640-wired-pi-3b-connection--hands-free-flashing)). |

---

## 1. Why Cross-Compile on the Laptop?

Compiling an async Rust workspace (`tokio` + `axum` + `serde`) directly on a 1 GB RAM Raspberry Pi 3B V1.2 takes **15–45 minutes**, thrashes SD-card swap, and frequently triggers the Linux OOM killer during LLVM codegen / LTO.

Cross-compiling on an x86\_64 Linux laptop to **`aarch64-unknown-linux-musl`** produces a single, zero-dependency, statically linked ARM64 ELF binary in **~2–5 seconds** incrementally using Rust's bundled **`rust-lld`** linker:

```bash
# One-time laptop Rust target setup (no sudo required):
rustup target add aarch64-unknown-linux-musl

# Optional 32-bit targets (only needed for Pi 2B V1.1 / Pi 1B+ V1.2):
rustup target add armv7-unknown-linux-musleabihf arm-unknown-linux-musleabihf
```

- **Pure-Rust binaries** link directly with rustup's bundled `rust-lld` (`-C linker-flavor=ld.lld -C target-feature=+crt-static`) — zero external cross-compilers required.
- **Crates with C/asm build scripts** (for example `ring` under `rustls`) are also supported automatically if standalone [`zig`](https://ziglang.org/download/) is on your `PATH` (e.g. `~/.local/bin/zig`): `build_and_deploy_pi.sh` auto-detects `zig` and generates `CC_<target>` / `AR_<target>` wrappers using `zig cc -target aarch64-linux-musl` while stripping Cargo's conflicting `--target=*` flags.

---

## 2. Verified Official Releases (Offline-Ready)

`flash_and_provision_pi.sh` pins and SHA-256 verifies official upstream archives (pass `--use-latest` to resolve Raspberry Pi OS Lite's `_latest` redirect live instead):

| Artifact | Target Boards | Official URL | SHA-256 |
|---|---|---|---|
| **Raspberry Pi OS Lite (`arm64`, Trixie)** | **Pi 3B V1.2** (default), Pi 2B V1.2, Pi 4, Pi 5 | `https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-04/2026-12-04-raspios-trixie-arm64-lite.img.xz` | `50496ffaac63ec8c0de8b0677ba0d6239f8525d4e3033fb87746ad7daaf85322` |
| **Raspberry Pi OS Lite (`armhf`, Trixie)** | Pi 1B+ V1.2, Pi 2B V1.1, Pi Zero | `https://downloads.raspberrypi.com/raspios_lite_armhf/images/raspios_lite_armhf-2026-12-04/2026-12-04-raspios-trixie-armhf-lite.img.xz` | `2e02975f48a646685f55cfb131585189216b54c71a271d985a16b56c64740b0f` |
| **Tailscale Static (`arm64`)** | 64-bit Pi (`aarch64`) | `https://pkgs.tailscale.com/stable/tailscale_1.106.4_arm64.tgz` | `60f9338104b1fef6cb1a9bfc2343ada46af245f31ec725851df267b8fa4d987d` |
| **Tailscale Static (`arm`)** | 32-bit Pi (`armhf`) | `https://pkgs.tailscale.com/stable/tailscale_1.106.4_arm.tgz` | `6ecc5b5f00c904fb2d43c4cde328093e7fce112f3b4a844012d455dc4671550a` |

Pre-download & verify both `arm64` archives without touching any disk:

```bash
./robot/pi-setup/flash_and_provision_pi.sh --download-only --arch arm64
```

---

## 3. Flash & Headless Offline Provisioning

### Safety Checks Built Into `flash_and_provision_pi.sh`
Before writing a single byte, the script enforces:
1. Both `--device /dev/sdX` **and** `--confirm-wipe` are required.
2. Target must be a whole disk (`TYPE=disk`, never a partition), **must have `RM=1`** (removable media), and **cannot** be an NVMe/loop/device-mapper/RAID disk or back `/`, `/home`, or `/boot`.
3. Pass `--dry-run` first to verify target detection and options safely.

### Recommended Command (Pi 3B V1.2 `arm64`)

Keep secrets out of shell history by storing your Tailscale auth key (create a one-off or reusable pre-authorized key in the Tailscale Admin Console) in a `0600` temporary file outside the repo:

```bash
# 1. Inspect block devices to confirm your SD card reader (e.g. /dev/sdX, RM=1):
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,RM,MODEL,TRAN

# 2. Dry-run safety verification (writes nothing):
./robot/pi-setup/flash_and_provision_pi.sh \
  --dry-run \
  --device /dev/sdX \
  --arch arm64 --pi-model pi3b \
  --hostname picker-pi \
  --ssh-pubkey ~/.ssh/id_ed25519.pub \
  --wifi "HomeWiFi:YourHomePassword" \
  --wifi "PhoneHotspot:YourHotspotPassword" \
  --wifi-country CH \
  --tailscale-authkey-file /tmp/tskey.txt

# 3. Flash & offline pre-provision (requires --confirm-wipe + sudo):
#    Optionally pass --binary /path/to/picker-server-aarch64 to pre-install picker-server
#    into /usr/local/bin/picker-server before first boot (architecture-verified via file(1)):
sudo ./robot/pi-setup/flash_and_provision_pi.sh \
  --device /dev/sdX --confirm-wipe \
  --arch arm64 --pi-model pi3b \
  --hostname picker-pi \
  --ssh-pubkey ~/.ssh/id_ed25519.pub \
  --wifi "HomeWiFi:YourHomePassword" \
  --wifi "PhoneHotspot:YourHotspotPassword" \
  --wifi-country CH \
  --tailscale-authkey-file /tmp/tskey.txt \
  --binary /path/to/picker-server-aarch64

# 4. Delete the temporary local key file:
shred -u /tmp/tskey.txt
```

> **Tip:** For maximum stability on wired **Ethernet only**, simply omit `--wifi` (`eth0` DHCP is always pre-configured at priority `200`). When using Wi-Fi, you can also pass `--wifi-file /tmp/wifi.txt` (one `SSID:PASSWORD` per line) so Wi-Fi credentials never appear in shell history or `ps` output.

### What Gets Pre-Provisioned Offline Before First Boot

1. **User `pi` & Hardened SSH:** Creates `pi` with hardware groups (`dialout`, `video`, `plugdev`, `gpio`, `i2c`, `spi`, `sudo`), installs `~/.ssh/authorized_keys`, enables `ssh.service`, and installs `/etc/ssh/sshd_config.d/10-picker-ssh.conf` (`PasswordAuthentication no`, `PermitRootLogin no`). Automatically supports both **Raspberry Pi OS Trixie (`cloud-init` `user-data` + `meta-data`)** and **Bookworm (`userconf.txt`)**.
2. **Offline Tailscale + Auto-Shredding Bootstrap:** Extracts official static `tailscale` (`/usr/local/bin/tailscale`) and `tailscaled` (`/usr/local/sbin/tailscaled`), installs patched `tailscaled.service`, stages `/etc/picker/tailscale.authkey` (`0600`), and enables `picker-tailscale-bootstrap.service`. On first network connection, it runs `tailscale up --ssh --hostname=picker-pi --accept-dns=true`, **shreds `/etc/picker/tailscale.authkey` immediately**, and disables itself.
3. **Prioritized NetworkManager + mDNS Fallback:**
   - Wired Ethernet (`eth0` DHCP): priority `200` (always preferred when plugged in)
   - First `--wifi` (e.g., home router): priority `100`
   - Second `--wifi` (e.g., phone hotspot): priority `90` (automatic roaming fallback!)
   - Kernel regulatory domain (`cfg80211.ieee80211_regdom=CH` in `cmdline.txt`) + `rfkill unblock wifi`
   - `avahi-daemon.service` enabled so `ssh pi@picker-pi.local` works on local LAN even before Tailscale joins.
4. **Deterministic Hardware Symlinks:** Installs [`99-picker-hardware.rules`](99-picker-hardware.rules) into `/etc/udev/rules.d/`.
5. **Pi 3B V1.2 Headless `config.txt` Tuning:** Sets `gpu_mem=16`, `max_usb_current=1`, `disable_splash=1`, `hdmi_blanking=2`, `dtparam=audio=off`, enables 2-channel hardware PWM (`dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4` on `GPIO12`/`GPIO13` for the 2-DOF camera arm), and disables unused desktop KMS/CSI/DSI overlays (`vc4-kms-v3d`, `camera_auto_detect`, `display_auto_detect`) to reclaim ~80–120 MB of RAM on the 1 GB Pi 3B.
6. **Ready-to-Deploy `picker-server.service`:** Installed and enabled with `ConditionPathExists=/usr/local/bin/picker-server` so boot stays clean until the first binary deploy — or pass `--binary PATH` to pre-install a static ARM `picker-server` binary directly into `/usr/local/bin/picker-server` so the server comes up automatically on first boot.

---

## 4. First Boot & Verification

Insert the microSD card into the Raspberry Pi 3B V1.2, plug in Ethernet (if wired) and a solid **5 V / 2.5–3 A** power supply. First boot resizes the root filesystem, runs `cloud-init`, connects to Ethernet or Wi-Fi, and joins Tailscale in **~45–90 seconds**.

> **Powered USB Hub Recommended:** The Pi 3B V1.2 shares a single `480 Mbps` USB 2.0 root hub and `1.2 A` current limit across all 4 USB-A ports. Connect multiple webcams + SO-101 + Amazing Hand + STM32 PCB through a **powered USB hub** to prevent brownouts.

Optional laptop `~/.ssh/config` shortcut so `ssh picker-pi` works without typing `pi@`:

```sshconfig
Host picker-pi
    HostName picker-pi
    User pi
    IdentityFile ~/.ssh/id_rsa
    IdentitiesOnly yes
    StrictHostKeyChecking accept-new
    ServerAliveInterval 15
    ServerAliveCountMax 3
```

```bash
# Connect over Tailscale MagicDNS (works from any network!)
ssh picker-pi
# (or ssh pi@picker-pi without ~/.ssh/config)

# Or local LAN mDNS fallback:
ssh pi@picker-pi.local

# Verify Tailscale joined AND the one-shot authkey was shredded:
tailscale status
sudo ls -la /etc/picker/tailscale.authkey   # should report "No such file or directory"

# Verify available RAM (should show ~900+ MiB total with gpu_mem=16):
free -h

# Verify deterministic hardware symlinks once USB devices are plugged in:
ls -l /dev/picker-*
```

---

## 5. Deterministic USB Hardware Symlinks (`99-picker-hardware.rules`)

| Symlink | Hardware | Matching Rule |
|---|---|---|
| `/dev/picker-hand-pcb` | Rev-B2 `STM32G431` hand sensor PCB ([hardware README](../../hardware/fsr_usb_stm32g431/README.md)) | USB CDC-ACM `0483:5740`, product `"FSR Hand Sensor"` (plus `0483:df11` DFU permissions for passwordless `dfu-util`) |
| `/dev/picker-cam-io-<UID>` | [Rev E3 camera arm controller](../../hardware/cam_io/rev_e/README.md) | USB CDC `cafe:4001`, product `Picker Cam IO`, 24-hex-digit application UID. The [WCH ISP rule](../../hardware/cam_io/rev_e/update/98-picker-cam-isp.rules) is also needed for programming. |
| `/dev/picker-so101` | SO-101 6-DOF `STS3215` Feetech servo bus | CH343/CH340/CP2102/FT232 on Pi 3B USB port `1-1.2` (or pinned by `ATTRS{serial}`) |
| `/dev/picker-hand-servos` | Amazing Hand 8-servo `SCS0009` Feetech bus | CH343/CH340/CP2102/FT232 on Pi 3B USB port `1-1.3` (or pinned by `ATTRS{serial}`) |
| `/dev/picker-webcam` | Logitech QuickCam for Notebooks (`gspca_zc3xx`, `V4L2_PIX_FMT_JPEG`) | USB VID:PID `046d:08ae`, `ATTR{index}=="0"`, `GROUP="video"`, `MODE="0660"` |
| `/dev/picker-cam-0` .. `3` | USB UVC/V4L2 MJPEG/JPEG webcams (`ATTR{index}=="0"` only) | Pi 3B USB ports `1-1.4`, `1-1.5` (and 4-port hub ports `1-1.4.1..4`) + `/dev/picker-cam-by-path-*` |
| `/sys/class/pwm/pwmchip0/pwm0..1` | Legacy direct Pi PWM only, separate from the USB controller (`Surpass Hobby S2000ML`, `GPIO12`=Pan `pwm0`, `GPIO13`=Pitch `pwm1`) | `dtoverlay=pwm-2chan,pin=12,func=4,pin2=13,func2=4` + `gpio` group write permissions on `export`, `period`, `duty_cycle`, `enable` (power servos from external 6–7.4 V UBEC + shared GND) |

### Camera controller updates over SSH

Rev E3 uses a WCH CH32X035G8R6. The [Pi rules](99-picker-hardware.rules) grant serial access to the running application. **Install the extra [`98-picker-cam-isp.rules`](../../hardware/cam_io/rev_e/update/98-picker-cam-isp.rules) on the Pi** for USB programming. It grants `plugdev` access to WCH loaders with IDs `4348:55e0` or `1a86:55e0`. Limit group membership to trusted users.

1. Follow [one-time setup](../../hardware/cam_io/rev_e/update/README.md#one-time-setup) for the laptop toolchain and Pi packages, including PyUSB and libusb. Confirm that the SSH account belongs to `dialout` and `plugdev` with `id -nG`. The provisioning script assigns both groups to the cloud-init user.
2. Complete the [isolated first installation](../../hardware/cam_io/rev_e/update/README.md#first-installation-on-an-isolated-board) with USB alone. Use BOOT at power-up and record both device identifiers. Preserve the pairing files on the Pi.
3. For a routine update, support the arm, isolate actuator power, stop the control client and keep USB connected. Run both commands from the laptop repository root, replacing `pi@picker-pi` with your SSH destination.

```sh
make -C hardware/cam_io/rev_e/firmware check check-pins
hardware/cam_io/rev_e/update/update-remote.sh pi@picker-pi
```

A paired, responsive application can enter the loader without pressing a button. Verify that the same board returns idle before starting the controller again. Keep BOOT accessible for [recovery](../../hardware/cam_io/rev_e/update/README.md#routine-update-and-recovery). Hardware qualification is pending.

### Servo adapter serial numbers

To pin your two Feetech USB-UART adapters permanently by serial number regardless of USB port:

```bash
udevadm info -a -n /dev/ttyACM0 | grep -m1 'ATTRS{serial}'
udevadm info -a -n /dev/ttyACM1 | grep -m1 'ATTRS{serial}'
# Uncomment & paste serials into /etc/udev/rules.d/99-picker-hardware.rules, then reload:
sudo udevadm control --reload-rules && sudo udevadm trigger
```

---

## 6. `< 10 s` Build & Deploy Loop

Cross-compile `picker-server` on the laptop, upload atomically, restart `picker-server.service`, and verify `/health` in one command:

```bash
# Default: aarch64-unknown-linux-musl -> pi@picker-pi (Tailscale)
./robot/pi-setup/build_and_deploy_pi.sh

# Local LAN mDNS fallback:
./robot/pi-setup/build_and_deploy_pi.sh --host pi@picker-pi.local

# Local build & static ELF verification only (no Pi connected):
./robot/pi-setup/build_and_deploy_pi.sh --build-only

# Optional 32-bit build (Pi 2B V1.1 / Pi 1B+ V1.2):
./robot/pi-setup/build_and_deploy_pi.sh --arch armv7 --build-only
./robot/pi-setup/build_and_deploy_pi.sh --arch armv6 --build-only
```

Customize server flags or environment variables (`PICKER_V4L2_CAM`, `PICKER_OV2640_CAM`, `PICKER_OV7670_CAM`, `PICKER_ESP32_CAM`, `PICKER_CAMERA_ORIENTATIONS_PATH`, `PICKER_CAM_ARM_PWM="pwmchip0:0,1"`, `PICKER_CAM_ARM_INVERT_PAN`, `PICKER_CAM_ARM_INVERT_PITCH`) on the Pi at any time via `/etc/default/picker-server` and `sudo systemctl restart picker-server.service`.


---

## 7. Hands-Free Agentic ESP32 Flashing ("Set It and Forget It")

For autonomous / agentic firmware iteration over `ssh picker-pi` with **zero physical `BOOT`/`RST` button presses** after initial wiring (full camera pinouts & bandwidth breakdown in [`hardware/corridor_buggy/README.md` §5](../../hardware/corridor_buggy/README.md#5-on-hand-esp32-camera-boards-ov7670--ov2640-wired-pi-3b-connection--hands-free-flashing)):

### Board 1 — `ESP32 DevKit` + `OV7670` (Micro-USB → Powered USB Hub)
- Uses the DevKit's onboard USB-UART `DTR`/`RTS` auto-reset circuit natively:
  ```bash
  ssh picker-pi ./flash_esp32_handsfree.sh --mode usb-auto --port /dev/ttyUSB0 --bin /tmp/ov7670.bin
  ```
- **Permanent 1-part fix if a DevKit clone ever hesitates on `Connecting...`:** put one **`10 µF` electrolytic capacitor** between **`EN` (`+`)** and **`GND` (`-`)**.

### Board 2 — Classic AI-Thinker `ESP32-CAM` + `TY-OV2640-V2.0` (No USB Port)
> **Classic `GND` Header Catch:** On classic AI-Thinker `ESP32-CAM` boards (Pin 4 on the right header labeled plain `GND`, not `GND/R`), `RST`/`EN` is **not** brought out to the 16-pin header — so a generic snap-on `ESP32-CAM-MB` USB adapter often still cannot auto-reset without pressing the rear button. Wire `U0R`/`U0T` directly to the Pi 3B's 3.3 V PL011 UART (`/dev/ttyAMA0`, `GPIO14`/`GPIO15` with `enable_uart=1` + `dtoverlay=disable-bt`) or a `$3` 3.3 V USB-UART adapter, and choose one of these three hands-free reset options:

| Option | Day-1 Setup | Unbrickable if Bad Agent Code Crashes/Hangs? | One-Line Agent Flash Command |
|---|---|---|---|
| **A. 1-Wire `RST` Tap *(Recommended — $0)*** | Solder **1 thin wire** from the non-GND pad of the rear `RST` tactile switch (beep continuity to `GND` with a multimeter to find the active pad) to Pi **`GPIO27`** (+ optional `1 kΩ` guard resistor), and jumper Pi **`GPIO17 → IO0`**. Script drives both open-drain (output-LOW to assert, input high-Z when idle). | **100% YES** — forces ROM download mode even if Flash is erased or firmware panics on line 1 | `ssh picker-pi ./flash_esp32_handsfree.sh --mode rst-pin --port /dev/ttyAMA0 --bin /tmp/ov2640.bin` |
| **B. Zero-Solder `5V` Power-Cycle *(~$1)*** | Put a `$1` logic-level **5 V relay or high-side P-MOSFET** controlled by Pi **`GPIO27`** in series with the `ESP32-CAM`'s `5V` lead, jumper **`GPIO17 → IO0`**, and put a **`1 kΩ` series resistor** on `GPIO14 → U0R` (prevents phantom powering through TX while `5V` is cut). | **100% YES** — holds `IO0` LOW across a `250 ms` hard power-cycle | `ssh picker-pi ./flash_esp32_handsfree.sh --mode power-cycle --port /dev/ttyAMA0 --bin /tmp/ov2640.bin` |
| **C. Zero-Solder Software-Only *(Touch Button Once)*** | No `GPIO27` wire or switch. Flash a base firmware **once** (temporary `IO0–GND` jumper + press `RST`) with dual OTA partitions (`ota_0`/`ota_1`), `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`, and a **5 s Hardware Task Watchdog (`TWDT`)**. | **Mostly YES** — bad builds that crash/hang before calling `esp_ota_mark_app_valid_cancel_rollback()` auto-rollback on watchdog reboot | Send framed `OTA_UPDATE` over the same UART cable (no Wi-Fi or buttons needed) |

Script: [`flash_esp32_handsfree.sh`](flash_esp32_handsfree.sh) (automatically pauses `picker-server.service` to release the serial port, flashes via `esptool`, reboots the ESP32 into the app, and restarts the server).
