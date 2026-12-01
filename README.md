# picker

**A raspberry-harvesting robot.** An SO-101 arm with a Pollen Robotics [Amazing Hand](https://github.com/pollen-robotics/AmazingHand), on a small quadruped or rover, picks raspberries. LLM pilots drive it from camera images, and a force sensor under each fingertip tells the hand how hard it is squeezing: enough to pull the berry off the plant, not enough to crush it.

<p align="center">
  <img src="hardware/docs/media/mechanical/mount_hero.png" width="56%" alt="Render of the Amazing Hand on the SO-101 wrist, with the fingertip-sensor board on a printed saddle on the back of the hand, four sensor cables running to the fingertips, and a hand-eye camera over the knuckles.">
  <img src="hardware/docs/media/board/board_hero.png" width="40%" alt="3D render of the fingertip-sensor board: a CH32X035 microcontroller, a BOOT button, a USB-C receptacle and four white latching sensor connectors on a 24 by 32 mm board.">
</p>
<p align="center"><sub><b>Renders, not photos</b>: the hand with the sensor board and the hand-eye camera mount (Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>), and the sensor board (KiCad). Nothing has been built yet.</sub></p>

```mermaid
flowchart LR
  CAM["cameras<br/>(robot + hand-eye)"] --> PILOT["LLM pilot<br/>decides from images"]
  FSR["4 fingertip FSRs"] --> BOARD["FSR board<br/>CH32X035, USB"]
  BOARD --> HOST["fsr_hand<br/>forces at 200 Hz"]
  HOST --> LOOP["grasp loop<br/>contact, squeeze, detach"]
  HOST --> PILOT
  PILOT -- "goals" --> LOOP
  LOOP --> ROBOT["arm + hand servos"]
  SIM["raspberry simulator"] -. "tests pilots and<br/>hardware choices" .-> PILOT
```

## What is in this repository

Today: **the fingertip-sensor hardware** of the hand (from sensor to Python API; start with the [hardware README](hardware/README.md)) and **the browser harvest simulator** for testing pilots and sensor choices (start with the [simulator README](simulator/README.md)).

| | What | Where |
|---|---|---|
| Sensor board | 4 FSR fingertip sensors to USB. WCH CH32X035F7P6, 24 × 32 mm, one latching JST GH connector per finger, USB-C, 200 Hz. Assembled entirely by JLCPCB (about $26 for 2 boards, $29 for 5) and flashed over USB, never with a programmer. KiCad 10 project, production files, renders, schematic. | [`hardware/fsr_usb_ch32x035/`](hardware/fsr_usb_ch32x035/README.md) |
| Firmware | USB CDC serial stream (CSV or CRC-checked binary), commands, ROM-bootloader updates. Tested on the PC and on a CH32X035 emulator that runs the real firmware image. | [`hardware/fsr_usb_ch32x035/firmware/`](hardware/fsr_usb_ch32x035/firmware/PROTOCOL.md) |
| Mount on the hand | A printed saddle held by the hand's own screws, carrying the board, the cable runs and a 25° or 45° hand-eye camera bracket. STL and STEP, fit-checked against the hand's CAD. | [`hardware/fsr_usb_ch32x035/mechanical/`](hardware/fsr_usb_ch32x035/mechanical/README.md) |
| PC software | `fsr_hand` Python package and `fsr-hand` tool: find, stream, record, plot, calibrate to newtons, map device time to PC time, flash. | [`hardware/host/`](hardware/host/README.md) |
| Alternative board | The same sensor board with a Raspberry Pi RP2040 (drag-and-drop flashing), same protocol. | [`hardware/fsr_usb_rp2040/`](hardware/fsr_usb_rp2040/README.md) |
| Decisions | Which sensor, divider, microcontroller, connectors and assembly options, and why; the wiring guide. | [`hardware/docs/`](hardware/docs/README.md) |
| Simulator | Browser Three.js and Rapier simulator of the SO-101 and Amazing Hand on a rover or quadruped, with a built-in harvest demo, recording proxy, MCP server and hardware-realistic sensor profiles. | [`simulator/`](simulator/README.md) |

## Status

| Part | State (2026-12-01) |
|---|---|
| CH32X035 sensor board, rev A | Designed. ERC, DRC, netlist and placement (CPL) checks pass; JLCPCB production files ready. **Not ordered yet.** |
| Firmware 2.0.0 | Reproducible build; C unit tests, pty tests and 77 emulator checks pass on the real image. **Not run on a chip yet.** |
| Printed mount and camera brackets | Generated from parameters; fit, finger sweep, wrist roll and camera view computed against the hand's CAD. **Not printed yet.** |
| Host package `fsr_hand` | 241 tests pass (simulated boards, the emulator's captured stream, recorded bootloader sessions). |
| RP2040 board (alternative) | Rev 1.0 designed; firmware tested in the rp2040js emulator. Not built. |
| Simulator | [Run the browser simulator](simulator/README.md) or [watch a rover harvest](simulator/media/rover-harvest.mp4). |

## Quick start: the fingertip sensors

1. **Order the boards** from JLCPCB: three files from [`production/`](hardware/fsr_usb_ch32x035/hardware/production/), Economic PCBA, every part assembled by JLC ([step by step](hardware/fsr_usb_ch32x035/README.md#ordering-at-jlcpcb-step-by-step)).
2. **Print the saddle** and a camera bracket, melt in the inserts, screw it onto the hand ([mechanical README](hardware/fsr_usb_ch32x035/mechanical/README.md)).
3. **Make the four sensor cables**: pre-crimped JST GH cables soldered to the FSR tails ([wiring guide](hardware/docs/fsr_wiring.md)).
4. **Install the PC tool, flash, read**:

```bash
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[flash,plot]'
source ~/.venvs/fsr/bin/activate
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger

fsr-hand flash                     # new board: start this, then hold BOOT while plugging the board in
fsr-hand stream --units kohm       # press each fingertip in turn
fsr-hand plot                      # live plot of the four fingers
```

No board yet? `fsr-hand --fake --fake-board ch32x035 stream` plays a simulated board, and [`firmware/test/run_emulator_smoke.sh`](hardware/fsr_usb_ch32x035/firmware/test/run_emulator_smoke.sh) runs the real firmware on the emulator.

<p align="center"><img src="hardware/docs/media/data/fsr_hand_cli.gif" width="720" alt="Terminal recording of fsr-hand info and fsr-hand stream: the board reports itself as ch32x035f7p6 firmware 2.0.0, then the four FSR resistances drop from about ten megaohms to tens of kilo-ohms as the fingers touch a berry, and return to open at the release."></p>
<p align="center"><sub>The real firmware on the chip emulator, a recording, not hardware (<a href="hardware/fsr_usb_ch32x035/README.md#using-it-from-the-pc">how it was made</a>).</sub></p>

## Simulator

The Three.js and Rapier simulator runs the SO-101 and Amazing Hand on a rover or quadruped. A built-in policy demonstrates harvesting. The recording proxy lets an external pilot drive from onboard camera images and compare full simulated telemetry with a hardware-realistic sensor profile. [Run the simulator](simulator/README.md) · [Watch a harvest](simulator/media/rover-harvest.mp4)

## Repository map

```
README.md                 this page
LICENSE                   MIT
simulator/                browser app, robot models, recording proxy and sensor tests
hardware/
  README.md               the fingertip-sensor hardware: overview, quick start, both boards
  fsr_usb_ch32x035/       main board
    hardware/             KiCad 10 project, library, generator scripts, production files (gerbers, BOM, CPL, STEP)
    firmware/             C firmware, prebuilt .bin/.hex/.elf, PROTOCOL.md, tests and the CH32X035 emulator
    mechanical/           printed saddle and camera brackets (STL, STEP), parametric source, fit report
  fsr_usb_rp2040/         alternative board (RP2040): hardware/, firmware/
  host/                   fsr_hand Python package, fsr-hand CLI, udev rule, tests
  docs/                   decisions, evaluations, wiring guide; media/ (figures, renders, animations, and their scripts)
  THIRD_PARTY.md          third-party files and their licences
  licenses/               licence texts shipped with the prebuilt firmware
```

## Licence

The picker project is released under the [MIT licence](LICENSE). Some third-party files keep their own licences: the KiCad library files in `*/hardware/lib/` stay under CC BY-SA 4.0, the prebuilt firmware files also contain third-party code (pico-sdk, TinyUSB, newlib-nano and libgcc helpers), and the mount files and renders derived from the Amazing Hand CAD carry Pollen Robotics' CC BY 4.0 attribution. The full inventory, with the licence notices, is [hardware/THIRD_PARTY.md](hardware/THIRD_PARTY.md).

Simulated robot models retain their upstream licences. [Simulator model credits](simulator/licenses/README.md)
