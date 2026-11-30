# picker hardware: fingertip touch for a raspberry-picking hand

The picker robot harvests raspberries with an SO-101 arm and a Pollen [Amazing Hand](https://github.com/pollen-robotics/AmazingHand). LLM pilots drive it from camera images. This folder holds the hardware that gives the hand a **sense of touch**: a force sensor under each of the four fingertips, a small USB board on the hand that reads them, and the Python package that turns the readings into forces on the robot's PC.

<!-- MEDIA:hero (no board has been built yet: use only a render or diagram of the board and the FSR fingertips on the Amazing Hand, captioned "render, not a photo"; replace with a real photo once one exists) -->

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
| Firmware testing | C unit tests and a pty test of the protocol core, plus a CH32X035 emulator (`firmware/test/`) | the real `.uf2` runs in the [rp2040js](https://github.com/wokwi/rp2040js) emulator (36 checks) |
| Cost per JLCPCB order, 2 / 5 boards¹ | about $26 / $29 with the four connectors ($22.45 / $24.81 as first costed with solder pads) | $34.6–37.9 / $45.6–53.8 |
| Size, mounting | 24 × 32 mm, on a printed saddle on the back of the hand, with a hand-eye camera mount | 33 × 35 mm, 3 × M2 holes |
| Status | not built yet (design status: board README) | rev 1.0 designed, not built |

¹ Same basis in both columns: JLCPCB prices of 2026-11-30, without shipping, VAT and the optional $0.45 placement check. The RP2040 ranges are without and with an X-ray fee. The CH32 figure adds the connectors' Extended fee, parts and joints (about +$3.50 / +$4.09) to the solder-pad estimate in [decisions §4–5](docs/decisions.md#4-the-microcontroller-from-esp32-to-ch32x035).

<!-- FILL (assembly step): exact CH32 order totals and the board status from fsr_usb_ch32x035/README.md -->
<!-- MEDIA:board_renders (KiCad renders, top / bottom / 3D of the CH32 board, captioned as renders) -->

**Why the CH32 is the main board:** it is the cheapest design that still flashes over USB with no programmer, needs no crystal and no flash chip, and avoids the RP2040's QFN. The RP2040 board stays as a finished alternative with a fully emulated firmware test. The whole story, with numbers, is in [Parts we chose and why](docs/decisions.md).

## On the hand

The CH32 board lies flat on the back of the Amazing Hand, on a 3D-printed saddle held by the hand's own top-shell screws (no tape, no new holes in Pollen's parts). The FSR cables run along the backs of the fingers, the USB cable leaves toward the arm, the BOOT button faces up, and the saddle's front pad carries an optional 32 × 32 mm hand-eye camera over the knuckles, clear of the board and cables. Details: [mounting spec](fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md) and [sketch](fsr_usb_ch32x035/mechanical/mounting_sketch.svg).

<!-- MEDIA:mount (render only until a mount is printed, captioned "render, not a photo": saddle, board, cables and camera on the hand) -->

## Host software (shared)

[`host/`](host/README.md) is the Python package **`fsr_hand`** and its command-line tool **`fsr-hand`**. It works with both boards:

- finds a board by its product string **"FSR Hand Sensor"** plus a USB VID:PID allow-list (`2e8a:000a` for the RP2040, `1a86:fe0c` for the CH32X035);
- reads the CSV and binary streams, counts lost samples, reconnects after an unplug;
- maps device time to PC time (`t_host`), including the CH32's percent-level clock drift;
- calibrates each finger against a kitchen scale and converts counts to newtons;
- flashes firmware (`fsr-hand flash`), and ships a udev rule for `/dev/fsr_hand`.

## Quick start

### 1. Order the board

Upload the gerber zip, BOM and CPL from the board's `hardware/production/` folder to JLCPCB and choose **Economic** PCBA, top side, **tooling holes: Added by Customer**. Every part is assembled by JLC. The step-by-step guide, with the expected quote, is in the board README ([CH32X035](fsr_usb_ch32x035/README.md), [RP2040](fsr_usb_rp2040/README.md#ordering-at-jlcpcb-step-by-step)).

### 2. Wire the fingertips

Attach a pre-crimped 2-wire cable to each FSR400B tail, route it along the finger, and plug it into the board: [FSR wiring guide](docs/fsr_wiring.md).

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

Then calibrate each finger as mounted (`fsr-hand calibrate --channel 1 --out cal.json`, then `--channel 2 --update`, ...): see [Calibration](fsr_usb_rp2040/README.md#calibration). Both boards speak the same protocol; the wire format is in each board's `firmware/PROTOCOL.md` ([CH32X035](fsr_usb_ch32x035/firmware/PROTOCOL.md), [RP2040](fsr_usb_rp2040/firmware/PROTOCOL.md)).

## Folder map

```
hardware/
  README.md               this page
  THIRD_PARTY.md          third-party files in this folder, their sources and licences
  licenses/               licence texts that accompany the prebuilt firmware (see THIRD_PARTY.md)
  docs/                   decision records, evaluations, wiring guide, figures (docs/README.md)
  fsr_usb_ch32x035/       main board: hardware/ (KiCad 10, production files), firmware/, mechanical/
  fsr_usb_rp2040/         alternative board: hardware/, firmware/ (+ emulator test)
  host/                   fsr_hand Python package and fsr-hand CLI, udev rule, tests
```

## Documentation

- [docs/README.md](docs/README.md): index of all hardware documents
- [Parts we chose and why](docs/decisions.md): sensors, divider, microcontroller, connectors, USB, power, assembly
- [FSR wiring guide](docs/fsr_wiring.md): cables, strain relief, routing along the finger, testing each channel
- [CH32X035F7P6 evaluation](docs/ch32x035_evaluation.md) and [MCU vs simulator comparison](docs/mcu_simulator_comparison.md)
- Board READMEs: [CH32X035](fsr_usb_ch32x035/README.md), [RP2040](fsr_usb_rp2040/README.md); host: [host/README.md](host/README.md)

## Licence

The picker project is MIT-licensed: see [`LICENSE`](../LICENSE) at the repository root. Third-party files keep their own licences. In particular, the KiCad library files in `*/hardware/lib/` stay under CC BY-SA 4.0, and the prebuilt firmware files also contain third-party code (pico-sdk, TinyUSB). The full list, with the notices, is in [THIRD_PARTY.md](THIRD_PARTY.md).
