# Workbench Corridor Buggy & Dual `ESP32-CAM` AprilTag End-Stop Guide

Practical hardware, vision, and safety guide for running an **Absima "Hot Shot" 1:10 4WD RC buggy** along a **1-axis workbench corridor (`2–3 m`)** using **front and rear AI-Thinker `ESP32-CAM` (`OV2640`) cameras** watching the printable AprilTag end-stops from [`../apriltags/apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf) ([full tag & PnP guide](../apriltags/README.md)).

> **Quick links:** [Printable 6-Page A4 AprilTag + Checkerboard Pack (`apriltag_sheet_a4.pdf`)](../apriltags/apriltag_sheet_a4.pdf) · [Standalone `9×6` Checkerboard PDF (`checkerboard_a4_25mm.pdf`)](checkerboard_a4_25mm.pdf) · [Turnkey Calibration Script (`calibrate_esp32cam.py`)](calibrate_esp32cam.py) · [Front & Rear Camera Calibration Guide](#gotcha-4--2-minute-opencv-checkerboard-calibration) · [On-Hand ESP32 Boards (`OV7670` + `OV2640`) & Hands-Free Pi Flashing](#5-on-hand-esp32-camera-boards-ov7670--ov2640-wired-pi-3b-connection--hands-free-flashing) · [Corridor Range Table & Multi-Tag PnP Rules](../apriltags/README.md#3-workbench-corridor-viewing-range-03-m--30-m) · [Hardware Overview](../README.md) · [Repository Root](../../README.md)

---

## 1. Architecture Overview — 1-Axis Workbench Corridor

Instead of trusting open-loop wheel odometry or a single camera that goes blind in reverse, the buggy carries **one forward-facing and one rear-facing AI-Thinker `ESP32-CAM` (`OV2640`)**. Each camera watches a dedicated end-stop wall printed from **Pages 2–5** of [`apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf), giving continuous distance `Z`, lateral offset `X`, and yaw `θ` in **both** travel directions.

```mermaid
flowchart LR
  FRONT_WALL["FRONT Wall<br/>Pages 2–3: ID 20 (136 mm)<br/>+ 2×2 IDs 21–24 (56 mm)"] --> CAM_F["Front ESP32-CAM<br/>OV2640, 66° lens<br/>MJPEG 15–25 FPS"]
  REAR_WALL["REAR Wall<br/>Pages 4–5: ID 30 (136 mm)<br/>+ 2×2 IDs 31–34 (56 mm)"] --> CAM_R["Rear ESP32-CAM<br/>OV2640, 66° lens<br/>MJPEG 15–25 FPS"]
  CAM_F -- "Wi-Fi MJPEG<br/>VGA / SVGA" --> PC["Linux PC<br/>OpenCV 5 ArucoDetector<br/>solvePnPRansac + Trim Loop"]
  CAM_R -- "Wi-Fi MJPEG<br/>VGA / SVGA" --> PC
  PC -- "UDP heartbeat (20–50 Hz)<br/>fresh tag under 150 ms<br/>and Z above D_stop" --> WDG["ESP32 Hardware Watchdog<br/>150–200 ms timeout → 1500 µs"]
  WDG -- "50 Hz PWM<br/>GPIO 14 (ESC) / GPIO 13 (Steer)" --> BUGGY["Absima Hot Shot 1:10<br/>ESC + Steering Servo"]
  CHOCKS["Clamped Physical End-Chocks<br/>(both workbench ends)"] -. "Layer 3 zero-trust<br/>mechanical stop" .-> BUGGY
```

### Platform Baseline — Absima "Hot Shot" 1:10 4WD Buggy

| Parameter | Spec / Range | Why It Matters on a Workbench |
|---|---|---|
| **Chassis** | Absima "Hot Shot" (`AB2.4` / `AB3.4` 1:10 4WD buggy) | Cheap, sturdy 4WD donor chassis with standard hobby RC ESC/servo signals (`50 Hz`, `1000–2000 µs`, `1500 µs` neutral) |
| **Footprint (`L × W`)** | `~380–400 × 255–276 mm` | Fits comfortably inside a `60–80 cm` wide workbench corridor with room for steering correction |
| **Wheelbase** | `270–293 mm` | Sets minimum turning radius and caps future outdoor wheel OD at `160–200 mm` ([§3](#3-rc-buggy-speed-motor-swap--workbench-physical-safety)) |
| **Wheel Hubs / Stock Tires** | `12 mm` RC hex, `Ø ~85 mm` stock tires | Standard `12 mm` hex accepts off-the-shelf crawler wheels or planetary hub adapters |
| **Corridor End-Stops** | Pages 2–5 of [`apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf) | **FRONT:** `tag36h11` ID `20` (`136 mm`) + rigid `2×2` IDs `21–24` (`56 mm`); **REAR:** ID `30` (`136 mm`) + rigid `2×2` IDs `31–34` (`56 mm`) |

### Corridor Tag Sizing & Verified `ESP32-CAM OV2640` Range

Numbers below match [`../apriltags/README.md`](../apriltags/README.md#3-workbench-corridor-viewing-range-03-m--30-m) exactly for the standard **AI-Thinker `ESP32-CAM` (`OV2640`, `66°` DFOV / `54.9°` HFOV, 4:3)**: `640×480` VGA (`fx = 615.9 px`) and `800×600` SVGA (`fx = 769.9 px`). Reliable real-world OpenCV 5 `tag36h11` decoding starts at **`~22–25 px` (`2.8–3.1 px/cell`)**, shown in **bold**.

| Target (`apriltag_sheet_a4.pdf`, `tag36h11`) | Distance `Z` | `ESP32-CAM` VGA `640×480` (`66°` lens) | `ESP32-CAM` SVGA `800×600` (`66°` lens) | Role in the Corridor |
|---|---:|---|---|---|
| **Single Giant `136.0 mm`** (Page 2 FRONT ID `20` / Page 4 REAR ID `30`) | `0.3 m` | **`279.2 px`** (`34.9 px/cell`) | **`349.0 px`** (`43.6 px/cell`) | Close stop (fits inside `480 px` VGA height) |
| **Single Giant `136.0 mm`** (ID `20` / `30`) | `1.0 m` | **`83.8 px`** (`10.5 px/cell`) | **`104.7 px`** (`13.1 px/cell`) | Mid-corridor cruise |
| **Single Giant `136.0 mm`** (ID `20` / `30`) | `2.0 m` | **`41.9 px`** (`5.2 px/cell`) | **`52.4 px`** (`6.5 px/cell`) | Far corridor approach |
| **Single Giant `136.0 mm`** (ID `20` / `30`) | `3.0 m` | **`27.9 px`** (`3.5 px/cell`) | **`34.9 px`** (`4.4 px/cell`) | **Full `3 m` end-to-end lock (even on VGA)** |
| **Rigid `2×2 × 56.0 mm` Board** (Page 3 FRONT IDs `21–24` / Page 5 REAR IDs `31–34`, `72.00 mm` pitch) | `0.3 m` | **`115.0 px`** (`14.4 px/cell`) | **`143.7 px`** (`18.0 px/cell`) | **Sub-mm 6-DOF docking** (all 4 tags fit cleanly in VGA) |
| **Rigid `2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `1.0 m` | **`34.5 px`** (`4.3 px/cell`) | **`43.1 px`** (`5.4 px/cell`) | **High-precision 4-tag PnP lock** |
| **Rigid `2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `2.0 m` | `17.2 px` (`2.2 px/cell`) | `21.6 px` (`2.7 px/cell`) | Handoff band (SVGA near threshold; VGA falls back to `136 mm`) |
| **Rigid `2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `3.0 m` | `11.5 px` (`1.4 px/cell`) | `14.4 px` (`1.8 px/cell`) | Use `136 mm` single on VGA/SVGA |

**How both targets work together on each wall:**
- Tape or spray-mount the **uncut** `136.0 mm` sheet and the **uncut** rigid `2×2 × 56.0 mm` board side-by-side (or stacked) squarely on each end-stop wall at camera lens height, preserving all white quiet zones (`25.5 mm` on the singles, `14.0 mm` outer / `16.0 mm` inner on the `2×2` boards).
- **Far range (`1.5–3.0 m`):** ID `20` (FRONT) or ID `30` (REAR) stays `28–52 px` wide and guarantees immediate lock from the opposite end of the table.
- **Close range (`0.25–1.5 m`):** The uncut `2×2` board (`markerLength = 0.056 m`, `markerSeparation = 0.016 m`, `72.00 mm` pitch, centers at `(±0.036, ±0.036) m` from `+`) locks all 4 tags simultaneously, cutting PnP translation RMSE by ~20× and eliminating single-tag planar yaw flip right before the end-stop.

### Keeping Centered on the Workbench — Lateral `X` & Yaw `θ` Steering Trim

The exact same `solvePnP` pose that gives wall distance `Z` also gives **lateral offset `X`** (how far right of the corridor centerline the buggy sits) and **heading yaw `θ`** (how far right the buggy nose is angled relative to the wall normal):

```text
steer = clamp(-k_x * X - k_theta * theta, -steer_max, +steer_max)
```

- **Coordinate convention:** In the corridor frame (positive `X` = buggy right of center, positive `θ` = nose pointed right), both positive `X` and positive `θ` require steering **left** (negative `steer`).
- **Reverse gear sign flip:** On an Ackermann-steered RC buggy, driving in reverse flips the yaw-rate response to front-wheel steering — negate the steering command (`steer_cmd = -steer`) whenever driving backward toward the REAR tag.
- **Limit trim authority:** Clamp `steer_max` to `~15–25%` of full servo travel on a narrow workbench so a transient detection glitch cannot steer the buggy sideways off the edge.
- **Avoid single-tag yaw flip at far range:** When only the `136 mm` single tag is visible (`Z > 1.5 m`), single-tag PnP can suffer planar yaw flip near `θ ≈ 0°`; either prefer the `2×2` board for `θ` once inside `1.5 m`, or fall back to pure image-centroid bearing `(u_tag - c_x) / fx` at far range.

---

## 2. Dual AI-Thinker `ESP32-CAM` (`OV2640`) Setup & 4 Critical Gotchas

### Recommended Architecture: Stream MJPEG to Linux PC (Not On-Chip Detection)

Run lightweight MJPEG HTTP streaming firmware on both `ESP32-CAM` boards (`640×480` VGA or `800×600` SVGA at **`~15–25 FPS`**) and run OpenCV 5 AprilTag detection (`cv2.aruco.ArucoDetector`, `DICT_APRILTAG_36h11`, `CORNER_REFINE_APRILTAG` + `solvePnPRansac`) on the Linux PC.

| Approach | Typical Resolution | Frame Rate | Max `136 mm` Range | Latency / Blind Travel at `0.5 m/s` | Verdict |
|---|---|---|---|---|---|
| **MJPEG stream → Linux OpenCV (Recommended)** | `640×480` VGA or `800×600` SVGA | **`15–25 FPS`** | **`3.0+ m`** (`28–35 px`) | `~50–80 ms` (`2.5–4 cm`) | **Use this** — fast, accurate, full `2×2` PnP |
| **On-chip ESP32 AprilTag detection** | `320×240` QVGA (RAM-limited) | `~1–3 FPS` | `~1.5 m` (`21 px` at `2 m`) | `330–1000 ms` (`17–50 cm` blind!) | **Too slow & low-res** for stopping a moving buggy |

**Streamer firmware settings that matter:**
- Set `config.fb_count = 2` (with PSRAM enabled) and `config.grab_mode = CAMERA_GRAB_LATEST` so OpenCV always receives the **newest** frame instead of draining stale frames queued `200 ms` ago.
- Assign static DHCP leases or static IPs (e.g. `cam-front.local`, `cam-rear.local`) on a clean dedicated 2.4 GHz AP near the workbench.

---

### Gotcha 1 — Standard `~66°` Lens ONLY (Never `120°–160°` Fisheye!)

AI-Thinker `ESP32-CAM` modules ship with either the stock **`~66°` DFOV** (`54.9°` HFOV) `OV2640` lens or aftermarket **`120°–160°` wide-angle / fisheye** lenses. **Only buy and use the standard `~66°` lens** for corridor tracking:

- **~2.5–3× pixel shrinkage:** A `120°–160°` fisheye compresses the central scene by `~2.5–3×` in linear pixels — collapsing even the `136 mm` single tag down to **`~11–16 px` at `2.0 m`** (below the `~22 px` reliable decode floor → unreadable) and shrinking the `56 mm` `2×2` tags to `< 8 px` at `2.0 m`.
- **Heavy barrel distortion:** Unmodeled fisheye curvature bends tag edges (breaking OpenCV quad detection) and severely skews `solvePnP` depth `Z`, causing premature or dangerously late end-stops.

### Gotcha 2 — Anti-Motion-Blur (`OV2640` Rolling Shutter)

The `OV2640` uses a CMOS rolling shutter. Under default auto-exposure (`aec=1`) in a dim shop, it slows shutter speed to `30–60 ms`, smearing sharp tag borders by `15–30 mm` even at a slow crawl and killing detections right when the buggy is moving:

1. **Bright, even workbench lighting:** Illuminate both end-stop walls evenly from above; avoid strong windows or lamps directly behind the tags.
2. **Matte uncoated paper tags:** Never laminate or print on glossy photo paper (specular glare blooms white pixels into black borders).
3. **Lock short manual exposure:** Disable auto-exposure (`aec=0`, `aec2=0`) via `esp_camera` / HTTP `/control`, set a low manual `aec_value` (start around `80–250` depending on lighting), and compensate brightness with modest manual gain (`agc=0`, moderate `agc_gain`) rather than longer exposure.
4. **JPEG quality `12–15`:** In `esp_camera`, lower `jpeg_quality` = higher image quality. `12–15` keeps tag edges crisp without ballooning frame size (`< 10` stalls Wi-Fi FPS; `> 20` introduces DCT ringing that degrades sub-pixel corner refinement).

### Gotcha 3 — Clean 5 V Power, Wi-Fi Dropout Fail-Safe & Safe ESP32-CAM GPIOs

#### A. Clean 5 V Power (Never Use the RC ESC BEC)
- An `ESP32-CAM` draws `~180–310 mA` average with **`~500 mA` Wi-Fi TX bursts** and triggers brownout resets if `5 V` sags below `~4.6–4.7 V`.
- **Never power `ESP32-CAM` modules from the RC ESC's linear BEC:** Steering servo surges and brushed motor brush noise pull the BEC rail down and reboot the ESP32 mid-run.
- **Do this instead:** Power both `ESP32-CAM` boards from a **dedicated clean `5 V` supply** — either a small USB power bank or a dedicated `5 V / 2–3 A` buck converter off the main pack with a `470–1000 µF` low-ESR capacitor across each module's `5V` and `GND` pins.
- **Share `GND` ONLY with the ESC:** When wiring the ESC 3-pin servo plug to the ESP32, **disconnect/depin the red `+5 V` wire** on the ESC signal plug so the ESC BEC never fights your clean `5 V` supply. Connect only `Signal` and `GND`.

#### B. Strict `150–200 ms` Directional Dead-Man Stop
Enforce **two independent fail-safe layers** (host directional gate + on-MCU hardware watchdog):

| Requested Motion | Linux Host Directional Gate (Required to Send Non-Neutral PWM) | On Failure / Stale Frame / Wi-Fi Drop |
|---|---|---|
| **Forward** (`> 1500 µs`) | Valid **FRONT** tag (`ID 20` or `21–24`) age **`< 150 ms`** **AND** `Z_front > D_stop` | Send **`1500 µs` neutral** immediately |
| **Reverse** (`< 1500 µs`) | Valid **REAR** tag (`ID 30` or `31–34`) age **`< 150 ms`** **AND** `Z_rear > D_stop` | Send **`1500 µs` neutral** immediately |
| **Any motion** | ESP32 receives valid UDP heartbeat packet within **`150–200 ms`** | **ESP32 hardware watchdog forces `1500 µs` neutral** (`throttle = 1500 µs`) until fresh valid commands resume |

- **Hardware-watchdog ESC PWM pattern:** The Linux PC sends compact UDP command packets `{seq, throttle_us, steer_us}` at `20–50 Hz`. The ESP32 drives `50 Hz` RC PWM via hardware LEDC timers and checks `millis() - last_valid_pkt_ms` on every `10–20 ms` tick (plus an ESP-IDF hardware task watchdog `esp_task_wdt` to catch firmware hangs). If **`> 150–200 ms`** passes without a fresh packet, the ESP32 immediately writes **`1500 µs` neutral** to the ESC.
- Remember to hold `1500 µs` neutral for `~2 s` at boot so the RC ESC arms cleanly and never sees stray PWM pulses during reset.

#### C. Verified AI-Thinker `ESP32-CAM` Free GPIOs (When microSD Slot Is Unused)

If you generate ESC + steering PWM directly from one of the `ESP32-CAM` boards (with no microSD card inserted), pin selection is critical because most pins are tied to the camera, PSRAM, flash LED, or boot strapping:

| AI-Thinker Header Pin | Normal Onboard Function | Safe for ESC / Servo PWM? | Notes & Warnings |
|---|---|---|---|
| **`GPIO 14`** | `HS2_CLK` (microSD) | **YES — Best choice (ESC throttle PWM)** | Clean free I/O when SD is unused; no boot-strapping conflict; hardware LEDC PWM capable |
| **`GPIO 13`** | `HS2_DATA3` (microSD) | **YES — Best choice (Steering servo PWM)** | Clean free I/O when SD is unused; no boot-strapping conflict; hardware LEDC PWM capable |
| **`GPIO 12`** | `HS2_DATA2` (microSD) | **DO NOT USE (Danger!)** | **ESP32 boot-strapping pin (`MTDI`)!** Selects internal flash voltage (`VDD_SDIO`): LOW = `3.3 V`, **HIGH = `1.8 V` → board refuses to boot / brownout-loops!** Never connect external pull-ups or ESC/servo inputs to `GPIO 12` |
| **`GPIO 16`** | `U2RXD` / **PSRAM `CS`** | **NO** | Actively used by onboard PSRAM (required for VGA/SVGA camera frame buffers) |
| **`GPIO 4`** | `HS2_DATA1` + Flash LED | **NO** | Drives the high-power white onboard flash LED transistor |
| **`GPIO 0` / `GPIO 2`** | Camera `XCLK` / `HS2_DATA0` | **NO** | Boot-mode strapping pins (`GPIO 0` is also camera clock) |
| **`GPIO 15`** | `HS2_CMD` (microSD) | Avoid (last resort only) | Boot-strapping pin (`MTDO`, controls ROM boot log) with onboard `10 kΩ` pull-up |

*(Prefer zero pin sharing? A dedicated `$3` ESP32 / RP2040 board just for UDP-to-ESC watchdog PWM keeps the two `ESP32-CAM` boards pure camera streamers — either way, keep the `150–200 ms` watchdog and common-GND-only wiring.)*

### Gotcha 4 — 2-Minute OpenCV Checkerboard Calibration

Clone `OV2640` modules ship with **`±10%` focal-length (`fx`, `fy`) tolerance**, off-center optical axes `(cx, cy)`, and subtle radial lens distortion (`k1 ≈ -0.10` to `-0.20`). An uncalibrated `±10%` focal error becomes a **`±20–30 cm` depth error at `2–3 m`**, and differs between your front and rear cameras.

> [!TIP]
> **Already printed the 5-page `apriltag_sheet_a4.pdf`? Zero extra printing needed!**
> Your already-printed **Page 3 (FRONT `2×2`, IDs `21–24`)** or **Page 5 (REAR `2×2`, IDs `31–34`)** gives 16 exact coplanar corners (`4 tags × 4 corners`, `72.00 mm` pitch) and calibrates full `fx, fy, cx, cy` + lens distortion directly via **`calibrate_esp32cam.py --calibrate-from-2x2`** ([Method A1](#method-a1--zero-reprint-2-minute-calibration-using-page-3-or-page-5-22-board)). Printing fresh? The updated 6-page [`../apriltags/apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf) now includes the `9×6` checkerboard as **Page 6/6**, or print the standalone 1-page [`checkerboard_a4_25mm.pdf`](checkerboard_a4_25mm.pdf).

#### How Does It Know the Distance If I Don't Know the Focal Length?

Every pinhole camera follows one simple equation:

```text
Z_mm = (f_px × tag_size_mm) / tag_width_px
```

- **`tag_size_mm`** is the physical black square width of your printed sticker (which **you** verify directly with a ruler: `136.0 mm` for the giant singles, `56.0 mm` for the `2×2` boards).
- **`tag_width_px`** is how wide the sticker appears in the camera image in pixels.
- **`f_px`** is the camera's true focal length in pixels — **you never need to look up or trust the `OV2640` datasheet!** During a 2-minute calibration, [`calibrate_esp32cam.py`](calibrate_esp32cam.py) watches a known flat target (your already-printed `2×2` board or the `25.0 mm` checkerboard) tilted at 15–25 angles, solves for that exact module's real `fx`, `fy`, optical center `(cx, cy)`, and lens distortion `dist_coeffs`, and saves them to `cam_front.json` / `cam_rear.json`.

#### 4 Golden Rules Before Calibrating (So Calibration Never Drifts)

1. **Calibrate Front (`cam_front.json`) and Rear (`cam_rear.json`) separately:** Clone `OV2640` lenses vary by `±10%` module-to-module — never copy one camera's calibration onto the other.
2. **Lock your exact streaming resolution first:** Pick either **`VGA 640×480`** or **`SVGA 800×600`** in your `ESP32-CAM` firmware and keep it identical during calibration and driving. (Switching from VGA to SVGA shifts `fx` by `1.25×` and breaks distance readings.)
3. **Focus sharply at `~1.0 m` and lock the lens ring:** Twist the tiny threaded `OV2640` lens until an AprilTag at `1.0 m` looks razor-sharp, then put a tiny dab of nail polish or hot glue on the threads so vibration never shifts focus (moving the lens even `0.1 mm` changes `f_px`).
4. **Verify your printed target with a physical ruler:** Check the **`100.0 mm` scale bar** on every sheet (`100.0 ± 0.3 mm`), and verify `136.0 mm` (single tags), `56.0 mm` / `72.00 mm` pitch (`2×2` boards), or `25.0 mm` squares (`4 squares = 100.0 mm`). **Never use "Fit to Page" or "Shrink to Fit"!**

#### Setup (One-Time on Linux PC)

```bash
pip install opencv-contrib-python numpy matplotlib
cd hardware/corridor_buggy
```

*(Compatible with both OpenCV 4.x and OpenCV 5.x `cv2.aruco.ArucoDetector`. `--source` accepts live `ESP32-CAM` MJPEG URLs like `http://192.168.1.50:81/stream`, single-snapshot URLs like `http://192.168.1.50/capture`, webcam indices like `0`, or a local folder/glob of saved JPEGs for headless runs.)*

#### Method A1 — Zero-Reprint 2-Minute Calibration Using Page 3 or Page 5 `2×2` Board

If you already printed [`../apriltags/apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf), tape **Page 3 (FRONT IDs `21–24`)** or **Page 5 (REAR IDs `31–34`)** flat onto rigid cardboard/foamcore — no checkerboard print needed! All 4 tags (`16` exact coplanar corners, `56.0 mm` tags on `72.00 mm` pitch) solve full `fx, fy, cx, cy` + lens distortion with `~1–2 mm` accuracy:

```bash
# FRONT ESP32-CAM (using already-printed Page 3 FRONT 2x2 board; press SPACE or pass --auto-capture):
python3 calibrate_esp32cam.py --calibrate-from-2x2 --board front \
  --source http://192.168.1.50:81/stream --out cam_front.json --bumper-offset-mm 45

# REAR ESP32-CAM (using Page 5 REAR 2x2 board, or --board auto for either):
python3 calibrate_esp32cam.py --calibrate-from-2x2 --board rear \
  --source http://192.168.1.51:81/stream --out cam_rear.json --bumper-offset-mm 45
```

- **Capture 15–25 diverse views** at `0.25–0.70 m` from the lens: center, all 4 frame corners, and `±20–35°` left/right/up/down tilts so all 4 tags stay crisp inside the frame.
- **Headless / saved photos:** Save 15–25 sharp JPEGs to `./front_2x2/` and pass `--source ./front_2x2/`. Add `--yaml cam_front.yaml` if your C++/Python stack prefers OpenCV FileStorage YAML.

#### Method A2 — Full 2-Minute Checkerboard Calibration (Recommended When Printing Fresh, `~1–2 mm` Accuracy)

1. **Print at `100% / Actual Size`** on matte uncoated paper: either **Page 6/6** of [`../apriltags/apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf) or the standalone 1-page [`checkerboard_a4_25mm.pdf`](checkerboard_a4_25mm.pdf) (you can also regenerate it anytime via `python3 calibrate_esp32cam.py --make-checkerboard checkerboard_a4_25mm.pdf`).
2. **Verify scale with a ruler:** Confirm the `100.0 mm` bar measures `100.0 ± 0.3 mm` (`4 squares = 100.0 mm`, `1 square = 25.0 mm`), then tape or glue the sheet completely flat onto a rigid clipboard, acrylic plate, or stiff cardboard.
3. **Capture 15–25 diverse views per camera** (`0.35–0.85 m` away, covering the center, all 4 corners/edges, and `±20–35°` pitch/yaw/roll tilts; hold still for a split second at each pose to prevent rolling-shutter blur):

```bash
# FRONT ESP32-CAM (live MJPEG stream; add --auto-capture for hands-free snapping):
python3 calibrate_esp32cam.py --calibrate \
  --source http://192.168.1.50:81/stream --out cam_front.json \
  --cols 9 --rows 6 --square-mm 25.0 --bumper-offset-mm 45

# REAR ESP32-CAM (separate calibration file!):
python3 calibrate_esp32cam.py --calibrate \
  --source http://192.168.1.51:81/stream --out cam_rear.json \
  --cols 9 --rows 6 --square-mm 25.0 --bumper-offset-mm 45

# Headless alternative (from a folder or glob of saved JPEGs, plus optional OpenCV YAML):
python3 calibrate_esp32cam.py --calibrate \
  --source ./front_frames/ --out cam_front.json --yaml cam_front.yaml --bumper-offset-mm 45
```

- **What good numbers look like:**
  - **RMS reprojection error `< 0.5 px`** = **PASS / EXCELLENT** (`0.5–1.0 px` = acceptable; `> 1.0 px` = recapture sharper views on a stiffer board).
  - **Standard `~66°` `OV2640` sanity check:** Expect `HFOV ≈ 50–58°`, `DFOV ≈ 62–70°`, `fx ≈ 560–670 px` at `640×480` VGA (`700–840 px` at `800×600` SVGA). If the script flags `DFOV > 95°`, you accidentally have a fisheye lens ([Gotcha 1](#gotcha-1--standard-66-lens-only-never-120160-fisheye)).

#### Method B — 30-Second Tape-Measure Quick Calibration (`--quick-focal`, `~1–2 cm` Accuracy)

Want to sanity-check distance in 30 seconds before doing a full multi-angle calibration? Place your camera squarely facing the mounted **`136.0 mm` AprilTag** (FRONT ID `20` or REAR ID `30`) at an exact tape-measured **`1000 mm` (`1.00 m`)**, centered in the frame and parallel to the wall:

```bash
# FRONT starter calibration (uses f_px = w_px * Z_mm / S_mm, zero distortion):
python3 calibrate_esp32cam.py --quick-focal \
  --source http://192.168.1.50/capture --known-distance-mm 1000 \
  --tag-size-mm 136.0 --tag-id 20 --bumper-offset-mm 45 --out cam_front.json

# REAR starter calibration:
python3 calibrate_esp32cam.py --quick-focal \
  --source http://192.168.1.51/capture --known-distance-mm 1000 \
  --tag-size-mm 136.0 --tag-id 30 --bumper-offset-mm 45 --out cam_rear.json
```

> [!NOTE]
> `--quick-focal` flags the JSON as `"method": "quick_focal_zero_distortion"` (zero lens-curvature correction: `~1–2 cm` accuracy near the frame center, drifting near the frame edges). Always upgrade to **Method A1 (`--calibrate-from-2x2`)** or **Method A2 (`--calibrate`)** for `~1–2 mm` full-frame accuracy before tightening `D_stop`.

#### Mandatory Tape-Measure Verification & Bumper Offset (`d_bumper_mm`)

Never trust a calibration blindly — verify **both** cameras against a physical tape measure at **`0.50 m` (`500 mm`), `1.00 m` (`1000 mm`), and `1.50 m` (`1500 mm`)** from each end-stop wall:

```bash
# Repeat at 500, 1000, and 1500 mm (works with both the 136 mm single AND 2x2 x 56 mm board):
python3 calibrate_esp32cam.py --verify-tag \
  --calib cam_front.json --source http://192.168.1.50:81/stream --known-distance-mm 1000

python3 calibrate_esp32cam.py --verify-tag \
  --calib cam_rear.json  --source http://192.168.1.51:81/stream --known-distance-mm 1000
```

- **Pass criterion:** `Z` agrees with the tape measure within **`±5–10 mm`** across `0.50 m`, `1.00 m`, and `1.50 m` (and the `136 mm` single tag and `2×2 × 56 mm` board agree with each other).
- **Measure your bumper offset (`d_bumper_mm`):** `solvePnP` measures distance `Z` to the **camera lens**, NOT the nose/tail of the buggy! Measure the horizontal distance from the front face of each `ESP32-CAM` lens forward to the outermost edge of that bumper (`d_bumper_mm`, typically `30–70 mm` on the Absima Hot Shot) and store it via `--bumper-offset-mm <mm>`. Your stopping check then uses:

  ```text
  Z_bumper = Z - d_bumper_mm     (stop when Z_bumper <= D_stop_clearance)
  ```

  So `D_stop` always stops the **bumper** cleanly in front of the clamped end-chocks!

#### Calibration Troubleshooting Table

| Symptom During `--verify-tag` | Most Likely Root Cause | Exact Fix |
|---|---|---|
| **Reads consistently `+5%` to `+10%` too far** (e.g. `1080 mm` at true `1000 mm`) | Printer scaled the tag down ("Fit to Page" shrunk `136 mm → 126 mm`), or wrong `fx` / swapped front & rear JSON | Measure the printed `100.0 mm` bar & black tag width with a ruler; reprint at `100% Actual Size` (or pass true measured `--single-size-mm` / `--board-tag-mm` & recalibrate) |
| **Off by `~25%` everywhere** (e.g. `1250 mm` or `800 mm` at true `1000 mm`) | **Resolution mismatch** (`cam_front.json` calibrated at `640×480` VGA but stream changed to `800×600` SVGA, or vice versa) | Lock `ESP32-CAM` resolution to match `resolution` inside `cam_front.json` (script prints a `RESOLUTION MISMATCH` warning), or recalibrate at the new resolution |
| **Accurate at center, error grows sharply near frame edges** | Unmodeled barrel distortion (`--quick-focal` zero-distortion starter, or accidental `120°–160°` fisheye lens) | Run full `--calibrate-from-2x2` or `--calibrate` covering all 4 frame corners; confirm `DFOV ≈ 66°` (replace lens if `DFOV > 95°`) |
| **RMS reprojection error `> 1.0 px`** | Floppy/curved paper, rolling-shutter motion blur (`aec=1`), blurry focus, or wrong `--square-mm` | Tape sheet flat onto rigid cardboard, focus sharply at `~1.0 m`, set short manual exposure (`aec=0`), and recapture still poses |
| **Front camera dead-on, Rear camera off by `8–12%`** | Reused `cam_front.json` on the rear `ESP32-CAM` | Calibrate the rear camera separately into `cam_rear.json` (clone `OV2640` focal lengths vary `±10%`) |
| **Distance right, but buggy bumps chock slightly early/late** | `d_bumper_mm` omitted or measured to wheel axle instead of outermost bumper edge | Measure lens front → outermost bumper edge in mm and pass `--bumper-offset-mm <mm>` |

---

## 3. RC Buggy Speed, Motor Swap & Workbench Physical Safety

### Testing Stock at Slow PWM First (`0 CHF`) vs. Why Racing Motors Struggle Under Load

A stock Absima "Hot Shot" ships with either a **540 `15T` brushed racing motor (`~40 km/h`)** or a **sensorless `3300KV` brushless motor (`60+ km/h`)**.

- **Day-1 flat workbench bring-up (`0 CHF`):** On a smooth, flat table with an unloaded chassis, you *can* test the entire dual-camera AprilTag loop first by restricting PWM to a tight band just outside the ESC neutral deadband (`1500 µs`). Do the first test with **wheels off the bench on a stand** to verify throttle direction, steering trim sign, and `150 ms` watchdog cutoff before ever touching the tabletop.
- **Why stock racing motors fail as soon as you add weight (SO-101 arm + battery + bin), move to grass, or fit larger tires:**
  1. **Stiction deadband lurch:** Fast `15T` brushed and sensorless `3300KV` brushless motors have low starting torque and abrupt breakaway — creeping past static friction causes the buggy to jump forward instead of crawling smoothly, eating your stopping margin.
  2. **Low-PWM overheating (zero fan airflow):** Running a high-speed racing motor near stall at low duty cycle dumps `I²R` heat into the windings while its rotor-mounted cooling fan barely turns.
  3. **Coasting without drag brake:** Basher ESCs typically freewheel at `1500 µs` (or require a brake-neutral-reverse double-tap), so cutting throttle lets a loaded rover coast tens of centimeters past `D_stop`.

### Cheapest Upgrade Path: Confirm Motor Type, Then Swap to a `55T` or `80T` Crawler Motor

1. **Check brushed vs. brushless on arrival:** Count the motor power leads — **2 wires = brushed** (with a `40A` brushed ESC); **3 wires = brushless**.
2. **If brushed (best value upgrade):** Replace the stock `15T` motor directly with a standard **540-size `55T` or `80T` brushed crawler motor (`~CHF 4.50–8.50`)** on the **existing stock `40A` brushed ESC**:
   - Winding turns scale speed down and torque constant up (`Kv ∝ 1/N`, `K_t ∝ N`): going from `15T → 55T/80T` delivers **`~4–5×` slower crawl speed** and **`~4–5×` more torque per amp**, eliminating deadband lurch and cutting heat dramatically.
   - **Optional extra reduction (`~CHF 2–3`):** Drop to a smaller steel pinion gear (match the stock spur gear pitch — verify `48DP` vs `Mod 0.6` before ordering).
   - **Optional drag-brake upgrade later:** A crawler-capable brushed ESC (e.g. Hobbywing QuicRun `1060` / `1080` in crawler mode) actively holds the wheels at `1500 µs` neutral so the buggy stops dead with near-zero coasting.
3. **If brushless:** A sensorless `3300KV` motor cog-stutters badly at crawl speeds under arm payload; either swap in a low-KV sensored brushless system or drop in a cheap brushed crawler ESC + `55T/80T` 540 motor.

### Brief Physics Note — Bigger Field Wheels for Grass & Orchard Alleys

When transitioning from the workbench (`Ø ~85 mm` stock tires) to uneven grass alleys:

- **Why a stock tire rolling inside a hollow outer drum does NOT slow the buggy down:**
  If a stock tire (spinning at rim speed `v_stock`) drives the inside wall of a larger hollow outer drum of inner radius `R_inner` and outer radius `R_outer` without slip, the drum rotates at `ω_drum = v_stock / R_inner` and rolls across the ground at:

  ```text
  v_ground = ω_drum · R_outer = v_stock · (R_outer / R_inner)
  ```

  Because any physical drum wall has `R_outer > R_inner`, `v_ground` is strictly **faster** than `v_stock` (not geared down at all — the stock tire radius cancels out!). Bolting a bigger tire straight onto the `12 mm` hex is even faster (`v_ground = v_stock · D_new / D_stock`) and cuts wheel torque by the same ratio.
- **Wheelbase caps field wheel OD at `160–200 mm`:** With a **`270–293 mm` wheelbase**, front and rear tires need clearance for suspension travel and front steering swing; anything larger than **`Ø 160–200 mm`** fouls the opposite tires or chassis arms at full lock.
- **How to run `160–200 mm` wheels properly:** Pair them with real mechanical/electrical reduction — a **`55T–80T` crawler motor + smallest practical pinion** and/or **internal-gear planetary reduction hubs** on the `12 mm` hexes.

### Non-Negotiable Zero-Trust Backup — Clamped Physical End-Chocks

> [!CAUTION]
> **Never rely on Wi-Fi, OpenCV, or firmware watchdogs alone to keep a 1:10 RC buggy on a workbench.** Always clamp rigid **wooden blocks or 3D-printed end-chocks** (secured with F-clamps / G-clamps, tall enough to catch the bumper or block wheel climb) at **both ends of the workbench** before powering the ESC.

Even if Linux crashes, Wi-Fi drops, a camera unplugs, or an ESC MOSFET shorts full-throttle, clamped physical end-chocks guarantee the buggy cannot launch off the table.

---

## 4. Quick Bench Bring-Up Checklist

1. **Print & verify Pages 2–5** (plus **Page 6/6** checkerboard if calibrating fresh) of [`../apriltags/apriltag_sheet_a4.pdf`](../apriltags/apriltag_sheet_a4.pdf) at `100%` scale on matte paper; verify the `100 mm` ruler check and mount **FRONT** (`ID 20` + `21–24`) and **REAR** (`ID 30` + `31–34`) flat at camera height.
2. **Clamp physical end-chocks** securely to both ends of the workbench.
3. **Verify lenses & power:** Confirm both `ESP32-CAM` boards have standard `~66°` lenses (not fisheye), clean dedicated `5 V` power (NOT the ESC BEC), and common `GND` only (ESC red `+5 V` wire disconnected).
4. **Calibrate & tape-verify both cameras (`2 min`):** Run [`calibrate_esp32cam.py`](calibrate_esp32cam.py) separately for Front and Rear (`--calibrate-from-2x2` using already-printed Page 3/5, or `--calibrate` using Page 6 / [`checkerboard_a4_25mm.pdf`](checkerboard_a4_25mm.pdf)) at your locked VGA/SVGA resolution with short manual exposure (`aec=0`) and JPEG quality `12–15`; save `cam_front.json` & `cam_rear.json` (plus optional `--yaml`) with your measured `--bumper-offset-mm`, and confirm `--verify-tag` agrees within `±5–10 mm` at `0.50 m / 1.00 m / 1.50 m`.
5. **Wheels-off-bench safety check:** Prop the buggy up on a block so all 4 tires spin freely; verify `GPIO 14` (ESC) and `GPIO 13` (steering) arm cleanly at `1500 µs`, kill the Linux script mid-throttle and confirm the ESP32 watchdog snaps back to `1500 µs` within `200 ms`, and block the front tag with your hand to verify forward throttle locks out immediately.
6. **Verify sign conventions:** Check `X`, `θ`, and reverse steering trim signs (`steer = -k_x·X - k_θ·θ`, flipped in reverse) with wheels up before placing the buggy on the bench.
7. **First corridor crawl:** Start with conservative `D_stop` (`≥ 0.40–0.50 m` in front of the clamped end-chocks) and tiny throttle limits; tighten `D_stop` only after confirming repeatable stops.
8. **Upgrade drivetrain when adding payload:** Confirm brushed vs. brushless and swap to a `55T/80T` 540 crawler motor (~CHF 4.50–8.50) before mounting the SO-101 arm or moving outdoors.


---

## 5. On-Hand ESP32 Camera Boards (`OV7670` + `OV2640`), Wired Pi 3B Connection & Hands-Free Flashing

### 5.1 Actual On-Hand Hardware Inventory

Our two on-hand ESP32 camera setups are **asymmetric** — keeping their sensor capabilities and wiring documented here prevents mismatched firmware assumptions:

| Role | Board & Sensor | Interface & Memory | Recommended Wired Mode to Pi 3B V1.2 | Hands-Free Flashing? |
|---|---|---|---|---|
| **Primary / Long-Range Corridor Cam** | **AI-Thinker `ESP32-CAM`** (`ESP32-S` module + `4 MB` PSRAM + **`TY-OV2640-V2.0`** camera + microSD slot; **no USB port**) | 16-pin header (`U0R`/`U0T`, `IO0`, `5V`, `GND` — **classic header with plain `GND`, no `EN`/`RST` pin brought out**) | **Direct Pi 3B 40-pin GPIO PL011 UART (`/dev/ttyAMA0`, `2–3 Mbaud`)** or `$3` 3.3 V USB-UART (`CP2102`/`FT232RL`) → **hardware JPEG `640×480` at `10–18 FPS` (`320×240` at `25–30 FPS`), `< 10 ms` latency, zero Wi-Fi jitter** | **Yes** via Pi `GPIO17` (`IO0`) + `GPIO27` (`RST` pad or `5V` switch), or dual-slot serial OTA + rollback (see §5.3) |
| **Secondary / Short-Range Corridor Cam** | **Standard ESP32 DevKit** (built-in **micro-USB**) wired via DuPont jumpers to a blue **18-pin `OV7670` (no-FIFO)** parallel DVP breakout (`3.3V`, `GND`, `SCL`, `SDA`, `VS`, `HS`, `PCLK`, `MCLK`, `D7..D0`, `RESET`, `PWDN`) | Micro-USB (`CP2102`/`CH340` UART0); **no hardware JPEG encoder**, **no PSRAM** (~320 KB usable SRAM) | Plug micro-USB into Pi 3B's **powered USB hub** → stream **8-bit grayscale (`Y`-only from `YUV422`)** or software JPEG at **`160×120`–`320×240`** over `921,600`–`2,000,000` baud (`~10–20 FPS`; grayscale is ideal for AprilTag detection and cuts bandwidth in half!) | **Yes** out of the box via onboard `DTR`/`RTS` auto-reset (`+ 10 µF` cap across `EN–GND` only if a clone hesitates) |

> **Why `OV7670` goes on the shorter-range end:** The `OV7670` has no hardware JPEG engine and no PSRAM on a plain ESP32 DevKit, so `320×240` QVGA grayscale (`76.8 KB` raw / `~6–12 KB` software-JPEG) is its practical sweet spot (~`1.5 m` reliable `136 mm` AprilTag range), whereas the `ESP32-CAM` (`OV2640` + 4 MB PSRAM) streams `640×480`–`800×600` hardware JPEG smoothly out to `3.0+ m`.

---

### 5.2 Wiring the No-USB `ESP32-CAM` (`OV2640`) Directly to the Raspberry Pi 3B V1.2 (Power + Video + Flashing — Zero USB Adapter Required)

Because the Raspberry Pi 3B V1.2 already sits right next to the cameras with a **native 3.3 V 40-pin GPIO header**, you do **not** need a USB-to-TTL adapter (though a `$3` `3.3 V` `CP2102`/`FT232RL` works identically on `/dev/ttyUSB*`):

1. **Free the Pi 3B's fast hardware `PL011` UART (`/dev/ttyAMA0`, rock-solid at `2–3 Mbaud`):**
   ```bash
   # On picker-pi (one-time, then reboot):
   # 1. Add enable_uart=1 and dtoverlay=disable-bt to /boot/firmware/config.txt
   # 2. Remove any `console=serial0,115200` from /boot/firmware/cmdline.txt
   # 3. Install esptool + GPIO utility:
   sudo apt update && sudo apt install -y raspi-utils python3-pip pipx
   pipx install esptool
   ```
2. **Wire 5–6 female-to-female DuPont jumpers (both Pi and ESP32 are 3.3 V logic — no level shifter needed!):**

| Raspberry Pi 3B Pin | Pi Signal | → `ESP32-CAM` Pin | Function |
|---|---|---|---|
| **Pin 2 or 4** *(or powered 5V rail)* | `5V` *(put `470–1000 µF` cap across `5V`–`GND`)* | `5V` | Clean power (`~200–350 mA` wired; no Wi-Fi TX spikes) |
| **Pin 6** | `GND` | `GND` | Common ground |
| **Pin 8** (`GPIO14`) | `TXD` (`3.3 V`) | `U0R` | Pi → ESP32 commands & `esptool` firmware upload |
| **Pin 10** (`GPIO15`) | `RXD` (`3.3 V`) | `U0T` | ESP32 → Pi framed hardware-JPEG video stream (`2–3 Mbaud`) |
| **Pin 11** (`GPIO17`) | `3.3 V` GPIO | `IO0` | **Hands-free bootloader select** (`LOW` during reset = flash mode, high-Z = normal boot) |
| **Pin 13** (`GPIO27`) | `3.3 V` GPIO | **Auto-Reset (see §5.3)** | **Hands-free hard reset / power-cycle** (never touch `RST` button again) |

> **Warning about `ESP32-CAM-MB` snap-on USB boards:** Classic AI-Thinker `ESP32-CAM` boards (like ours, where Pin 4 on the right header is labeled plain **`GND`**, not `GND/R`) do **not** expose `EN`/`RST` on the 16-pin header. A generic snap-on `ESP32-CAM-MB` often still cannot auto-reset classic `GND` boards without pressing the rear `RST` button. Using the Pi's own `GPIO17` + `GPIO27` is both **$0** and **100% reliable**.

---

### 5.3 "Set It and Forget It" Hands-Free Agentic Flashing (Never Touch `BOOT` / `RST` Again)

For autonomous/agentic firmware iteration over `ssh picker-pi`, we want the agent to compile, flash, test, and recover even if a test build panics or deadlocks — with **zero physical button presses** after day-1 wiring:

#### Board 1 (`ESP32 DevKit` + `OV7670` via Micro-USB)
- Plugged straight into the Pi's powered USB hub (`/dev/ttyUSB*`).
- Onboard `CP2102`/`CH340` `DTR`/`RTS` handles auto-reset natively via `esptool` / `espflash`:
  ```bash
  ssh picker-pi ./flash_esp32_handsfree.sh --mode usb-auto --port /dev/ttyUSB0 --bin /tmp/ov7670.bin
  ```
- **Permanent 1-part fix if a DevKit clone ever asks you to hold `BOOT`:** place a single **`10 µF` electrolytic capacitor** between **`EN`** (`+` leg) and **`GND`** (`-` leg). It stretches the reset pulse by ~10 ms so `IO0` is always sampled LOW cleanly.

#### Board 2 (`ESP32-CAM` + `OV2640` — No USB Port)

Pick **Option A** (gold standard, 100% unbrickable) or **Option B** (zero soldering, hardware unbrickable) — and optionally layer **Option C** (watchdog + OTA rollback) on top:

| Option | Day-1 Hardware Setup | Unbrickable if Bad Firmware Hangs? | Flash Command from Laptop (`ssh picker-pi`) |
|---|---|---|---|
| **A. 1-Wire `RST` Tap *(Recommended — $0)*** | Solder **1 thin wire** from the active side of the rear `RST` tactile switch (the non-GND pad, check with multimeter continuity to `GND`) to Pi **`GPIO27`** (optionally via a `1 kΩ` guard resistor), plus jumper Pi **`GPIO17 → IO0`**. Script drives both pins **open-drain** (output-LOW to assert, input high-Z when idle). | **100% YES** — forces ROM bootloader even if Flash is wiped or firmware crashes on line 1 | `ssh picker-pi ./flash_esp32_handsfree.sh --mode rst-pin --port /dev/ttyAMA0 --bin /tmp/ov2640.bin` |
| **B. Zero-Solder `5V` Power-Cycle Switch *(~$1)*** | Put a `$1` logic-level **5 V relay / high-side P-MOSFET switch** controlled by Pi **`GPIO27`** in series with the `ESP32-CAM`'s `5V` wire, plus jumper **`GPIO17 → IO0`**, plus a **`1 kΩ` series resistor** on `GPIO14 → U0R` (prevents phantom powering through TX while `5V` is off). | **100% YES** — holds `IO0` LOW across a `250 ms` hard power-cycle | `ssh picker-pi ./flash_esp32_handsfree.sh --mode power-cycle --port /dev/ttyAMA0 --bin /tmp/ov2640.bin` |
| **C. Zero-Solder Software-Only *(Touch Button Once on Day 1)*** | No `GPIO27` wire or switch needed. Flash a base firmware **one single time** (temporary `IO0–GND` jumper + press `RST`) with **dual OTA partitions (`ota_0` + `ota_1`)**, **`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`**, and a **5 s Hardware Task Watchdog (`TWDT`)**. | **Mostly YES** — if new firmware crashes/hangs before calling `esp_ota_mark_app_valid_cancel_rollback()`, the watchdog reboots and automatically rolls back to the last known-good firmware! *(Only fails if bootloader/partition table itself is corrupted.)* | Send framed `OTA_UPDATE` packet over the same UART cable (no Wi-Fi or buttons needed!) |

See the ready-to-run Pi flashing helper at [`../../robot/pi-setup/flash_esp32_handsfree.sh`](../../robot/pi-setup/flash_esp32_handsfree.sh) (handles `pinctrl`/`raspi-gpio`, temporarily pauses `picker-server.service` to release the serial port, runs `esptool`, reboots into the app, and restarts the server automatically).
