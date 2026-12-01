# picker hardware: fingertip touch for a raspberry-picking hand

The picker robot harvests raspberries with an SO-101 arm and a Pollen [Amazing Hand](https://github.com/pollen-robotics/AmazingHand). LLM pilots drive it from camera images. This folder holds the hardware that gives the hand a **sense of touch** — a force sensor under each fingertip, a small USB board on the hand, and the `fsr_hand` Python package — along with the **3D-printable camera mast** and **printable AprilTag calibration sheet**.

> **Quick links:** [Shopping List & No-Melt FSR Guide](SHOPPING_LIST.md) · [CH32X035 Board & JLCPCB Files](fsr_usb_ch32x035/README.md) · [`ngspice` ADC Simulation & Bench Plan](fsr_usb_ch32x035/sim/README.md) · [Amazing Hand Saddle (STLs)](fsr_usb_ch32x035/mechanical/README.md) · [Carbon-Fiber Rover Cage (STLs)](mechanical/rover_cage/README.md) · [Carbon-Fiber Camera Mast (STLs)](mechanical/camera_mast/README.md) · [Printable A4 AprilTag Sheet](apriltags/README.md) · [Corridor Buggy & `ESP32-CAM` Guide](corridor_buggy/README.md) · [`fsr-hand` Host CLI](host/README.md)

<p align="center">
  <img src="docs/media/board/board_hero.png" width="44%" alt="3D render of the CH32X035 FSR board: the microcontroller in the middle, the BOOT button, the USB-C receptacle at the rear edge, and two white side-entry JST GH connectors on each side edge.">
  <img src="docs/media/mechanical/mount_hero.png" width="52%" alt="Render of the board on its printed saddle on the back of the Amazing Hand, with the four FSR cables running to the fingers, the USB cable leaving towards the SO-101 wrist, and a hand-eye camera over the knuckles.">
</p>
<p align="center"><sub><b>Renders, not photos</b> (nothing has been built yet): the 24 × 32 mm board (KiCad), and the board on its printed saddle on the Amazing Hand with a hand-eye camera (Blender; Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).</sub></p>

## Why touch

A camera shows where a berry is, but not how hard the fingers are squeezing it. A ripe raspberry crushes easily, yet it needs a firm pull to come off the plant. People solve this by looking *and* feeling, and the robot does the same:

- **The cameras** (the robot's cameras, and optionally a "hand-eye" camera on the hand) guide the hand to the berry.
- **The fingertip sensors** report contact, squeeze force, and the moment the berry lets go.
- **A fast local loop**, not the LLM, closes the fingers until contact, squeezes to a target force, and relaxes when the force drops at detachment. The pilot sees the four forces as numbers next to the images.

## System overview

```mermaid
flowchart LR
  subgraph HAND["Amazing Hand on the SO-101 wrist"]
    F1["FSR F1"]
    F2["FSR F2"]
    F3["FSR F3"]
    F4["FSR F4"]
    BOARD["FSR board, CH32X035F7P6<br/>4 plug-in FSR connectors<br/>12-bit ADC, 200 Hz"]
    CAM["hand-eye camera<br/>(optional)"]
  end
  subgraph PC["Linux PC"]
    HOST["fsr_hand<br/>reader, clock sync, calibration"]
    LOOP["grasp loop<br/>contact, squeeze, detach"]
    PILOT["LLM pilot<br/>images + forces"]
  end
  F1 --> BOARD
  F2 --> BOARD
  F3 --> BOARD
  F4 --> BOARD
  BOARD -- "USB-C serial (CDC-ACM)" --> HOST
  CAM -- "USB video (UVC)" --> PILOT
  HOST --> LOOP
  HOST --> PILOT
  PILOT -- "goals" --> LOOP
  LOOP -- "commands" --> SERVOS["hand and arm servos"]
```

One FSR channel, from the fingertip to the ADC:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/fsr_signal_chain-dark.svg">
  <img src="docs/media/fsr_signal_chain.svg" alt="One FSR channel: the FSR on the fingertip, a 2-wire cable, a 2-pin connector, the 22 kOhm pull-down and 100 nF capacitor, and the ADC pin of the CH32X035, which uses its 3.3 V supply as the ADC reference.">
</picture>

## The boards

There are two complete designs of the same board. They speak the same USB protocol, so the host software, the calibration and everything above them work with either.

| | **FSR-USB-CH32X035** (main) | FSR-USB-RP2040 (alternative) |
|---|---|---|
| Folder | [`fsr_usb_ch32x035/`](fsr_usb_ch32x035/README.md) | [`fsr_usb_rp2040/`](fsr_usb_rp2040/README.md) |
| Microcontroller | WCH CH32X035F7P6, RISC-V, TSSOP-20 | Raspberry Pi RP2040, QFN-56, + 16 MB flash + 12 MHz crystal |
| FSR connection | one JST GH 1.25 mm latching connector per finger, pre-crimped cables | solder pads (or a 2.54 mm header) |
| Flashing, no programmer | ROM USB bootloader: `fsr-hand flash` (BOOT button for the first flash) | ROM UF2 drive: drag and drop |
| Clock | internal RC, about ±1.7 %; the host fits the drift | crystal, tens of ppm |
| Firmware testing | C unit tests and pty tests of the protocol core; the real image runs on a CH32X035 emulator (77 checks, [`firmware/test/`](fsr_usb_ch32x035/firmware/test/emu/README.md)) | the real `.uf2` runs in the [rp2040js](https://github.com/wokwi/rp2040js) emulator (36 checks) |
| Cost per JLCPCB order, 2 / 5 boards¹ | **$26.05 / $28.82** with the four connectors ([breakdown](fsr_usb_ch32x035/README.md#cost)) | $34.6–37.9 / $45.6–53.8 |
| Size, mounting | 24 × 32 mm, on a printed saddle on the back of the hand, with a hand-eye camera mount | 33 × 35 mm, 3 × M2 holes |
| Status | rev A designed; ERC, DRC, netlist and CPL checks pass; firmware tested on the emulator; not ordered yet | rev 1.0 designed, not built |

¹ Same basis in both columns: JLCPCB prices of 2026-11-30, without shipping, VAT and the optional $0.45 placement check. The RP2040 ranges are without and with an X-ray fee. The CH32 total is the board README's line-by-line cost; the first estimate, with solder pads instead of connectors, was $22.45 / $24.81 ([decisions §4–5](docs/decisions.md#4-the-microcontroller-from-esp32-to-ch32x035)). No order has been placed yet, so no JLC quote confirms either.

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/media/board/board_turntable.gif" alt="Turntable animation of the assembled CH32X035 board, turning once."></td>
    <td width="25%" align="center"><img src="docs/media/board/board_top.png" alt="Top view of the CH32X035 board: microcontroller, BOOT button, USB-C at the rear edge, F1 and F2 connectors on the left edge, F3 and F4 on the right edge."></td>
    <td width="25%" align="center"><img src="docs/media/board/board_bottom.png" alt="Bottom view of the CH32X035 board: no parts, test pads and the finger names next to each connector."></td>
  </tr>
</table>

<sub>CH32X035 board, KiCad renders (not photos): turntable ([MP4](docs/media/board/board_turntable.mp4)), top, bottom seen from below. More views, the schematic and interactive 3D/KiCanvas links: [board README](fsr_usb_ch32x035/README.md#the-board-in-3d).</sub>

**Why the CH32 is the main board:** it is the cheapest design that still flashes over USB with no programmer, needs no crystal and no flash chip, and avoids the RP2040's QFN. The RP2040 board stays as a finished alternative with a fully emulated firmware test. The whole story, with numbers, is in [Parts we chose and why](docs/decisions.md).

## On the hand

The CH32 board lies flat on the back of the Amazing Hand, on a 3D-printed saddle held by the hand's own top-shell screws (no tape, no new holes in Pollen's parts). The FSR cables run along the backs of the fingers, the USB cable leaves toward the arm, the BOOT button faces up, and the saddle's front pad carries an optional 32 × 32 mm hand-eye camera over the knuckles (25° or 45° bracket), clear of the board and cables. Printable files, fasteners, print settings and assembly: [mechanical README](fsr_usb_ch32x035/mechanical/README.md); the requirements: [mounting spec](fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md) and [sketch](fsr_usb_ch32x035/mechanical/mounting_sketch.svg).

<p align="center">
  <img src="docs/media/mechanical/mount_turntable.gif" width="46%" alt="Turntable animation of the Amazing Hand with the saddle, the board, the FSR cables and the hand-eye camera.">
  <img src="docs/media/mechanical/mount_closeup.png" width="46%" alt="Close-up render of the board on the saddle: the GH plugs in the side grooves, zip-tie anchors, the USB-C plug in its channel, the camera bracket in front of the board.">
</p>
<p align="center"><sub>Renders, not photos: the mount has not been printed yet. Amazing Hand CAD by Pollen Robotics (CC BY 4.0), SO-101 wrist from the SO-ARM100 URDF (Apache-2.0). Printable STL/STEP files, fasteners, print settings and the camera view: <a href="fsr_usb_ch32x035/README.md#mounting-on-the-hand">Mounting on the hand</a>.</sub></p>

## Host software (shared)

[`host/`](host/README.md) is the Python package **`fsr_hand`** and its command-line tool **`fsr-hand`**. It works with both boards:

- finds a board by its product string **"FSR Hand Sensor"** plus a USB VID:PID allow-list (`2e8a:000a` for the RP2040, `1a86:fe0c` for the CH32X035);
- reads the CSV and binary streams, counts lost samples, reconnects after an unplug;
- maps device time to PC time (`t_host`), including the CH32's percent-level clock drift;
- calibrates each finger against a kitchen scale and converts counts to newtons;
- flashes firmware (`fsr-hand flash`), and ships a udev rule for `/dev/fsr_hand`.

## Quick start

### 1. Order the board and parts

Upload the gerber zip, BOM and CPL from the board's `hardware/production/` folder to JLCPCB and choose **Economic** PCBA, top side, **tooling holes: Added by Customer**. Every part is assembled by JLC. The step-by-step guide, with the expected quote, is in the board README ([CH32X035](fsr_usb_ch32x035/README.md#ordering-at-jlcpcb-step-by-step), [RP2040](fsr_usb_rp2040/README.md#ordering-at-jlcpcb-step-by-step)).

For everything else to order (exact **JST GH 1.25 mm** locking cables, FSR400B sensors, zero-heat connection supplies, mount fasteners, heat-set inserts, USB-C data cable, and bench-test resistors), see the [Hardware Shopping List & Sensor Connection Guide](SHOPPING_LIST.md).

### 2. Wire the fingertips

Attach a pre-crimped 2-wire cable to each FSR400B tail (safely without melting the thin PET substrate — see [no-melt connection methods](SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely)), route it along the finger, and plug it into the board: [FSR wiring guide](docs/fsr_wiring.md).

### 3. Install the host package and the udev rule (once)

```bash
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e './host[plot,flash]'    # run from this hardware/ folder
source ~/.venvs/fsr/bin/activate
sudo cp host/70-fsr-hand.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger
```

`[flash]` adds pyusb, which `fsr-hand flash` needs for the CH32 bootloader; `[plot]` adds matplotlib.

### 4. Flash the firmware

**CH32X035 board:**

```bash
fsr-hand flash fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.bin
```

On a new board, the tool waits for the bootloader: **hold BOOT, plug the board in, release BOOT** about a second later. Later updates need no button: the tool sends `BOOT` to the running firmware.

```mermaid
flowchart TD
  START(["fsr-hand flash fw.bin"]) --> RUN{"board running<br/>FSR Hand Sensor?"}
  RUN -- yes --> CMD["send BOOT<br/>(firmware jumps to the ROM bootloader)"]
  RUN -- no --> HOLD["hold BOOT, plug the board in,<br/>release BOOT after ~1 s"]
  CMD --> ISP["ROM USB bootloader appears<br/>USB 4348:55e0 or 1a86:55e0"]
  HOLD --> ISP
  ISP --> ID["identify chip (CH32X035F7P6)<br/>and read its option bytes"]
  ID --> PROT{"read- or<br/>write-protected?"}
  PROT -- "yes (some factory parts)" --> UNP["remove protection<br/>(mass-erases the chip)"]
  UNP --> REPLUG["chip resets; if it does not come back,<br/>re-plug with BOOT held"]
  REPLUG --> ISP
  PROT -- no --> WRITE["erase, program, verify"]
  WRITE --> RESET["reset into the new firmware"]
  RESET --> DONE(["FSR Hand Sensor on /dev/ttyACM*<br/>INFO shows the new version"])
```

The bootloader gives up after a few seconds without a command, which is why the tool must already be waiting. Recovery from any firmware is the same as the first flash: hold BOOT and re-plug; the ROM bootloader cannot be erased. Fallback tool: [`wchisp`](https://github.com/ch32-rs/wchisp). Details: [evaluation §3](docs/ch32x035_evaluation.md#3-flashing-story-exact).

**RP2040 board:** plug it in, and copy `fsr_usb_rp2040/firmware/fsr_usb.uf2` onto the `RPI-RP2` drive that appears ([details](fsr_usb_rp2040/README.md#flashing-the-firmware-drag-and-drop)).

### 5. Read the data

```bash
fsr-hand list                         # connected boards: port, serial number, board type
fsr-hand info                         # firmware version, board, clock, rate
fsr-hand stream --units kohm          # live numbers; press each fingertip in turn
fsr-hand plot                         # live plot of the four fingers
cat /dev/fsr_hand                     # no software at all: "seq,t_us,f1,f2,f3,f4" lines at 200 Hz
```

```python
from fsr_hand import FsrHand

with FsrHand.open() as hand:
    s = hand.read(timeout=1.0)        # waits for the next sample (None if nothing arrives within 1 s)
    print(s.values)                   # (f1, f2, f3, f4), each 0..65520
```

`hand.latest()` returns the newest sample without waiting; it is `None` until the first sample arrives.

<p align="center"><img src="docs/media/data/fsr_hand_cli.gif" width="720" alt="Terminal recording of fsr-hand info and fsr-hand stream in kilo-ohms: open fingers read about ten megaohms, touched fingers drop to 13 to 40 kilo-ohms, and return to open at the release."></p>
<p align="center"><sub><code>fsr-hand info</code> and <code>stream</code> against the real CH32X035 firmware running on the chip emulator (a recording, not hardware; <a href="fsr_usb_ch32x035/README.md#using-it-from-the-pc">details</a>).</sub></p>

Then calibrate each finger as mounted (`fsr-hand calibrate --channel 1 --out cal.json`, then `--channel 2 --update`, ...): see [Calibration](fsr_usb_rp2040/README.md#calibration). Both boards speak the same protocol; the wire format is in each board's `firmware/PROTOCOL.md` ([CH32X035](fsr_usb_ch32x035/firmware/PROTOCOL.md), [RP2040](fsr_usb_rp2040/firmware/PROTOCOL.md)).

## Folder map

```
hardware/
  README.md               this page
  SHOPPING_LIST.md        remaining parts shopping list, JST GH cable spec and no-melt FSR connection guide
  THIRD_PARTY.md          third-party files in this folder, their sources and licences
  licenses/               licence texts that accompany the prebuilt firmware (see THIRD_PARTY.md)
  apriltags/              print-once 5-page A4 AprilTag PDF (27 tags: robot + FRONT/REAR corridor end-stops), previews & PnP guide
  corridor_buggy/         Absima 1:10 workbench-corridor rover + dual ESP32-CAM (OV2640) end-stop, watchdog & motor-swap guide
  docs/                   decision records, evaluations, wiring guide; media/: figures, renders, animations and their scripts (docs/README.md)
  mechanical/             3D-printable mechanical CAD (14x12 mm CF elevated rover cage: mechanical/rover_cage/; CF camera mast: mechanical/camera_mast/)
  fsr_usb_ch32x035/       main board: hardware/ (KiCad 10, production files), firmware/, mechanical/, sim/ (ngspice ADC simulation & bench plan)
  fsr_usb_rp2040/         alternative board: hardware/, firmware/ (+ emulator test)
  host/                   fsr_hand Python package and fsr-hand CLI, udev rule, tests
```

## Documentation

- [Hardware Shopping List & Sensor Connection Guide](SHOPPING_LIST.md): JLCPCB order checklist, exact JST GH 1.25 mm cable spec (with MX1.25 warning), safe zero-heat FSR400B connection methods, and mounting supplies
- [CH32X035 `ngspice` Analog & ADC Physics Simulation](fsr_usb_ch32x035/sim/README.md): DC sweep, transient settling, charge-pump crosstalk, RC filter dynamics, runnable `.cir` netlists, and Rev-1 bench validation plan
- [Printable 5-Page A4 AprilTag Pack & Calibration Guide](apriltags/README.md) ([direct PDF](apriltags/apriltag_sheet_a4.pdf)): 27 verified `tag36h11` / `tag25h9` tags (robot/bin/hand sheet + FRONT & REAR corridor `136 mm` singles and rigid `2×2` `56 mm` boards) and multi-tag PnP anti-pollution rules
- [Workbench Corridor Buggy & Dual `ESP32-CAM` End-Stop Guide](corridor_buggy/README.md): Absima "Hot Shot" 1:10 rover setup, dual `OV2640` MJPEG streaming & 4 critical gotchas, `150–200 ms` dead-man watchdog, `GPIO 13/14` PWM (`GPIO 12` warning), `55T/80T` crawler motor swap, and clamped physical end-chocks
- [Mechanical CAD](mechanical/README.md) · [Modular Carbon-Fiber Camera Mast Kit](mechanical/camera_mast/README.md): 3D-printable split-pinch couplers, gusseted base, `48.4°` rigid & `0°–60°` adjustable tilt camera heads (`1/4"-20` + `27 mm` M2), fit gauge, and cable clips for `14 × 12 × 500 mm` 3K carbon tubes
- [docs/README.md](docs/README.md): index of all hardware documents, and of every figure, render and animation with the script that makes it
- [Parts we chose and why](docs/decisions.md): sensors, divider, microcontroller, connectors, USB, power, assembly
- [FSR wiring guide](docs/fsr_wiring.md): cables, strain relief, routing along the finger, testing each channel
- [CH32X035F7P6 evaluation](docs/ch32x035_evaluation.md) and [MCU vs simulator comparison](docs/mcu_simulator_comparison.md)
- Board READMEs: [CH32X035](fsr_usb_ch32x035/README.md), [RP2040](fsr_usb_rp2040/README.md); host: [host/README.md](host/README.md)

## Licence

The picker project is MIT-licensed: see [`LICENSE`](../LICENSE) at the repository root. Third-party files keep their own licences. In particular, the KiCad library files in `*/hardware/lib/` stay under CC BY-SA 4.0, and the prebuilt firmware files also contain third-party code (pico-sdk, TinyUSB). The full list, with the notices, is in [THIRD_PARTY.md](THIRD_PARTY.md).
