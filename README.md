# picker

**A raspberry-harvesting robot.** An SO-101 arm with a Pollen Robotics [Amazing Hand](https://github.com/pollen-robotics/AmazingHand), mounted on a small wheeled rover or quadruped, picks raspberries. LLM pilots drive it from onboard cameras, and four fingertip force sensors tell the hand how hard it is squeezing — enough to slip a ripe berry off its receptacle without crushing it.

---

## Start Here — Quick Links

Lost in the repo? Jump straight to what you need:

### 1. Build & Order Hardware
- **[Shopping List — What's Left to Buy](hardware/SHOPPING_LIST.md)** — JLCPCB board order, exact `JST GH 1.25 mm` locking cables (`NOT MX1.25`), and sensor mounting supplies
- **[No-Melt FSR400B Wiring Guide](hardware/SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely)** · **[Finger Cable Routing Guide](hardware/docs/fsr_wiring.md)** — zero-heat Dupont plug-in method, exact finger cut lengths, and strain relief
- **[JLCPCB Gerber / BOM / CPL Production Folder](hardware/fsr_usb_ch32x035/hardware/production/)** — ready-to-upload files ([step-by-step JLCPCB checkout walkthrough](hardware/fsr_usb_ch32x035/README.md#ordering-at-jlcpcb-step-by-step))
- **[CH32X035 Sensor Board & Firmware](hardware/fsr_usb_ch32x035/README.md)** — KiCad 10 schematic/PCB, USB-flashed firmware v2.0.0 ([`PROTOCOL.md`](hardware/fsr_usb_ch32x035/firmware/PROTOCOL.md)), and [`fsr-hand` Python CLI](hardware/host/README.md)
- **[Standalone `ngspice` ADC Simulation & Rev-1 Bench Plan](hardware/fsr_usb_ch32x035/sim/README.md)** — DC sweep, channel-switching settling, charge-pump crosstalk, filter dynamics, and fixed-resistor bring-up tests

### 2. 3D-Printed Parts & Vision Calibration
- **[Amazing Hand Dorsal Saddle Mount & Hand-Eye Camera Brackets (STLs / STEP)](hardware/fsr_usb_ch32x035/mechanical/README.md)** — holds the CH32X035 board + 25°/45° hand-eye camera using the hand's own screws
- **[3K Carbon-Fiber Elevated Rover Cage for SO-101 (STLs, STEP & Renders)](hardware/mechanical/rover_cage/README.md)** — support-free PETG truss clamps, ribbed 4-way SO-101 deck with dual-braced rear mast collar, and universal Absima Hot Shot adapter plate (`14 × 12 mm` tubes, `~373 mm` arm elevation)
- **[3K Carbon-Fiber Camera Mast Kit (STLs, STEP & Renders)](hardware/mechanical/camera_mast/README.md)** — support-free PETG split-pinch couplers, gusseted base, rigid `48.4°` & adjustable `0°–60°` tilt heads, fit gauge, and cable clips for `14 × 12 mm` tubes
- **[Printable 5-Page A4 AprilTag Pack (PDF)](hardware/apriltags/apriltag_sheet_a4.pdf)** & **[Corridor & Pole-Camera Calibration Guide](hardware/apriltags/README.md)** — print-once 5-page PDF with 27 verified `tag36h11` / `tag25h9` tags (robot/bin/hand sheet + FRONT & REAR workbench corridor `136 mm` singles and rigid `2×2` `56 mm` boards), `100 mm` ruler check, and multi-tag PnP anti-pollution rules
- **[Workbench Corridor Buggy & Dual `ESP32-CAM` End-Stop Guide](hardware/corridor_buggy/README.md)** — Absima "Hot Shot" 1:10 rover architecture, dual `OV2640` MJPEG setup & 4 critical gotchas, `150–200 ms` hardware-watchdog ESC PWM, `55T/80T` crawler motor swap, and physical end-chock safety

### 3. 3D Browser Harvest Simulator
- **[Simulator Quickstart, Controls & Engine Details](simulator/README.md)** — run the Three.js + Rapier simulator locally in your browser (`npm ci && npm run dev`)
- **[Sensor-Realistic Proxy, CLI & MCP Server](simulator/proxy/README.md)** · **[Optional Neural Image Filter](simulator/neural-server/README.md)** — drive the virtual robot from onboard cameras under `--sensor-profile realistic`

---

## Simulator Physics & Field Showcase

The Three.js + Rapier simulator runs the SO-101 arm and Amazing Hand on a wheeled rover or quadruped inside a procedural raspberry field, with flexible multi-segment canes, viscoelastic drupelet fruit, 3D turbulent wind gusts, and hardware-realistic sensor profiles. All clips below were captured at **1.00× simulation speed** — **click any animation to open the full 30 fps MP4**.

<table>
  <tr>
    <td width="50%" align="center">
      <a href="simulator/media/hand-play-and-flex.mp4">
        <img src="simulator/media/hand-play-and-flex.gif" width="100%" alt="Macro view of the Amazing Hand playfully nudging a sunlit raspberry cluster, detaching a ripe crimson berry off its creamy-white conical receptacle, then pulling an unripe green berry so the arching cane flexes and springs back.">
      </a><br/>
      <sub><b>Tactile play, receptacle slip-off &amp; cane flex</b> — playful finger sweep, compliant ripe pick revealing the white receptacle, and 5.4 cm elastic cane bend &amp; rebound (<a href="simulator/media/hand-play-and-flex.mp4">12.3 s MP4</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="simulator/media/wind-simulation.mp4">
        <img src="simulator/media/wind-simulation.gif" width="100%" alt="Lush trellised raspberry bushes swaying as a simulated wind field ramps from calm morning air through two strong gusts and relaxes back upright.">
      </a><br/>
      <sub><b>3D turbulent wind gusts</b> — calm morning → 8 m/s rolling gusts (29 cm coherent cane deflection) → elastic settle (<a href="simulator/media/wind-simulation.mp4">11.5 s MP4</a>)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="simulator/media/field-and-engine.mp4">
        <img src="simulator/media/field-and-engine.gif" width="100%" alt="Wide orbiting view of the sunlit multi-row raspberry farm with cedar trellises, rolling hills, procedural clouds, and the AgriPup-Q12 quadruped walking down the grass alley to pick a berry into its rear crate.">
      </a><br/>
      <sub><b>Full farm engine &amp; quadruped walk-in</b> — multi-row trellises, procedural sky/Post-FX, and AgriPup-Q12 walking down the aisle to harvest (<a href="simulator/media/field-and-engine.mp4">9.8 s MP4</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="simulator/media/rover-and-bin-harvest.mp4">
        <img src="simulator/media/rover-and-bin-harvest.gif" width="100%" alt="LeRover-4WD rolling beside a raspberry row under midday sun, picking crimson berries from the canopy, dropping them into the cushioned green harvest bin, and driving forward down the aisle.">
      </a><br/>
      <sub><b>Rover roll-in &amp; harvest bin drops</b> — LeRover-4WD approaching the row, binning crimson berries onto the EVA foam liner, and rolling forward (<a href="simulator/media/rover-and-bin-harvest.mp4">9.8 s MP4</a>)</sub>
    </td>
  </tr>
</table>

[Run the browser simulator](simulator/README.md) · [Proxy, MCP server & sensor profiles](simulator/proxy/README.md) · [Showcase recorder script](simulator/tests/record_showcase.mjs)

---

## Hardware at a Glance

<p align="center">
  <img src="hardware/docs/media/mechanical/mount_hero.png" width="52%" alt="Render of the Amazing Hand on the SO-101 wrist, with the fingertip-sensor board on a printed saddle on the back of the hand, four sensor cables running to the fingertips, and a hand-eye camera over the knuckles.">
  <img src="hardware/docs/media/board/board_hero.png" width="42%" alt="3D render of the fingertip-sensor board: a CH32X035 microcontroller, a BOOT button, a USB-C receptacle and four white latching sensor connectors on a 24 by 32 mm board.">
</p>
<p align="center"><sub><b>Renders, not photos</b>: Amazing Hand dorsal saddle + hand-eye camera bracket (Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>) and the 24 × 32 mm CH32X035 sensor board (KiCad). Also see the <a href="hardware/mechanical/camera_mast/README.md">carbon-fiber camera mast renders</a> and <a href="hardware/apriltags/README.md">printable A4 AprilTag sheet</a>.</sub></p>

```mermaid
flowchart LR
  CAM["cameras<br/>(pole mast + hand-eye)"] --> PILOT["LLM pilot<br/>decides from images"]
  FSR["4 fingertip FSRs"] --> BOARD["FSR board<br/>CH32X035, USB"]
  BOARD --> HOST["fsr_hand<br/>forces at 200 Hz"]
  HOST --> LOOP["grasp loop<br/>contact, squeeze, detach"]
  HOST --> PILOT
  PILOT -- "goals" --> LOOP
  LOOP --> ROBOT["arm + hand servos"]
  SIM["raspberry simulator"] -. "tests pilots and<br/>hardware choices" .-> PILOT
```

---

## Status

| Part | State (2026-12-01) | Where |
|---|---|---|
| **CH32X035 sensor board (Rev A)** | Designed; ERC, DRC, netlist, CPL & `ngspice` analog/ADC physics checks pass; JLCPCB production files ready. **Not ordered yet.** | [`hardware/fsr_usb_ch32x035/`](hardware/fsr_usb_ch32x035/README.md) · [`sim/`](hardware/fsr_usb_ch32x035/sim/README.md) |
| **Firmware 2.0.0** | Reproducible build; C unit tests, pty tests & 77 emulator checks pass on the real image. **Not run on silicon yet.** | [`hardware/fsr_usb_ch32x035/firmware/`](hardware/fsr_usb_ch32x035/firmware/PROTOCOL.md) |
| **Host package `fsr_hand`** | 241 tests pass (simulated boards, emulator stream, recorded bootloader sessions). | [`hardware/host/`](hardware/host/README.md) |
| **Amazing Hand saddle & brackets** | Parametric STL/STEP verified against Amazing Hand & SO-101 CAD. **Not printed yet.** | [`hardware/fsr_usb_ch32x035/mechanical/`](hardware/fsr_usb_ch32x035/mechanical/README.md) |
| **3K carbon-fiber rover cage** | 6/6 support-free STLs & STEP verified watertight (`0.0 mm²` overhang `>45°`, `0.0 mm³` interference across 32 assembly + 16 four-way SO-101 fit checks; fits `250×210` & `350×350` beds). | [`hardware/mechanical/rover_cage/`](hardware/mechanical/rover_cage/README.md) |
| **3K carbon-fiber camera mast** | 8/8 support-free STLs & STEP verified watertight with `0.0 mm³` interference (`48.4°` rigid + `0°–60°` tilt heads). | [`hardware/mechanical/camera_mast/`](hardware/mechanical/camera_mast/README.md) |
| **A4 AprilTag calibration pack** | Print-once 5-page pure-vector A4 PDF (`27/27` tags verified at 300 DPI: robot/bin/hand + FRONT & REAR corridor end-stops) + range & PnP guide. | [`hardware/apriltags/`](hardware/apriltags/README.md) |
| **Workbench corridor buggy guide** | Absima "Hot Shot" 1:10 rover + dual `ESP32-CAM` (`OV2640`) AprilTag end-stop architecture, `150–200 ms` watchdog, GPIO & crawler-motor setup. | [`hardware/corridor_buggy/`](hardware/corridor_buggy/README.md) |
| **RP2040 board (alternative)** | Rev 1.0 designed; firmware verified in `rp2040js` emulator. Not built. | [`hardware/fsr_usb_rp2040/`](hardware/fsr_usb_rp2040/README.md) |
| **3D browser harvest simulator** | Ready to run locally (`Three.js` + `Rapier`), with recording proxy, MCP server, realistic sensor profile & 4 showcase clips. | [`simulator/`](simulator/README.md) |

---

## Quick Start

### Try the 3D Simulator (2 minutes, no hardware needed)

Requires Node.js 22.12+ and a WebGL 2 browser:

```bash
cd simulator
npm ci
npm run dev
```

Open the printed local URL and click **Run Demo Policy** in the harness controls. See [`simulator/README.md`](simulator/README.md) for type-checking, headless tests, and [`simulator/proxy/README.md`](simulator/proxy/README.md) for external LLM pilots / MCP.

### Build & Bring Up the Fingertip Sensors

1. **Order the remaining parts:** upload the 3 files in [`production/`](hardware/fsr_usb_ch32x035/hardware/production/) to JLCPCB Economic PCBA ([step-by-step guide](hardware/fsr_usb_ch32x035/README.md#ordering-at-jlcpcb-step-by-step)) and order the `JST GH 1.25 mm` cables + supplies from the [Shopping List](hardware/SHOPPING_LIST.md).
2. **Print the mechanical kits:** the [Amazing Hand saddle + camera bracket](hardware/fsr_usb_ch32x035/mechanical/README.md) and the [carbon-fiber camera mast](hardware/mechanical/camera_mast/README.md), plus print the [A4 AprilTag sheet](hardware/apriltags/apriltag_sheet_a4.pdf) at 100% scale.
3. **Wire the four FSR400B fingertips** without melting the PET film ([no-melt connection guide](hardware/SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) & [finger routing guide](hardware/docs/fsr_wiring.md)).
4. **Install `fsr-hand`, flash over USB, and verify on the bench** ([Rev-1 bench test plan](hardware/fsr_usb_ch32x035/sim/README.md#6-rev-1-bench-validation-test-plan-j1j4--fsr-hand-cli)):

```bash
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[flash,plot]'
source ~/.venvs/fsr/bin/activate
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger

fsr-hand flash                     # new board: start this, then hold BOOT while plugging in
fsr-hand stream --units kohm       # press each fingertip in turn
fsr-hand plot                      # live plot of the four fingers
```

No board yet? Run `fsr-hand --fake --fake-board ch32x035 stream`, execute [`firmware/test/run_emulator_smoke.sh`](hardware/fsr_usb_ch32x035/firmware/test/run_emulator_smoke.sh) on the chip emulator, or run `./run_all.sh` inside [`hardware/fsr_usb_ch32x035/sim/`](hardware/fsr_usb_ch32x035/sim/README.md).

<p align="center"><img src="hardware/docs/media/data/fsr_hand_cli.gif" width="720" alt="Terminal recording of fsr-hand info and fsr-hand stream: the board reports itself as ch32x035f7p6 firmware 2.0.0, then the four FSR resistances drop from about ten megaohms to tens of kilo-ohms as the fingers touch a berry, and return to open at the release."></p>
<p align="center"><sub>Real CH32X035 firmware running on the chip emulator (<a href="hardware/fsr_usb_ch32x035/README.md#using-it-from-the-pc">how it was made</a>).</sub></p>

---

## Repository Map

Every folder in `hardware/` and `simulator/` at a glance:

| Path | What's Inside |
|---|---|
| [`hardware/`](hardware/README.md) | Hardware landing page, architecture overview, quick start, and board comparison |
| [`hardware/SHOPPING_LIST.md`](hardware/SHOPPING_LIST.md) | Remaining parts to order, `JST GH 1.25 mm` vs `MX1.25` guide, and zero-heat FSR400B connection methods |
| [`hardware/apriltags/`](hardware/apriltags/README.md) | Printable A4 AprilTag PDF ([`apriltag_sheet_a4.pdf`](hardware/apriltags/apriltag_sheet_a4.pdf)), previews, pole-camera POV study & multi-tag PnP guide |
| [`hardware/corridor_buggy/`](hardware/corridor_buggy/README.md) | Absima "Hot Shot" 1:10 workbench-corridor rover guide: dual `ESP32-CAM` (`OV2640`) end-stops, `150–200 ms` watchdog, crawler motor swap & safety |
| [`hardware/mechanical/`](hardware/mechanical/README.md) | 3D-printable structural CAD index ([`rover_cage/`](hardware/mechanical/rover_cage/README.md): elevated SO-101 carbon-fiber rover cage; [`camera_mast/`](hardware/mechanical/camera_mast/README.md): modular `14 × 12 mm` 3K carbon-fiber mast STLs, STEP, FreeCAD source & renders) |
| [`hardware/fsr_usb_ch32x035/`](hardware/fsr_usb_ch32x035/README.md) | Main 4-channel FSR-to-USB board (CH32X035F7P6): |
| └ [`hardware/`](hardware/fsr_usb_ch32x035/hardware/) | KiCad 10 schematic/PCB, local libraries, generator scripts, and JLCPCB [`production/`](hardware/fsr_usb_ch32x035/hardware/production/) files (Gerbers, BOM, CPL, STEP) |
| └ [`firmware/`](hardware/fsr_usb_ch32x035/firmware/PROTOCOL.md) | C firmware v2.0.0, prebuilt `.bin`/`.hex`/`.elf`, wire protocol spec, host tests & CH32X035 emulator |
| └ [`mechanical/`](hardware/fsr_usb_ch32x035/mechanical/README.md) | Printed Amazing Hand dorsal saddle & 25°/45° hand-eye camera brackets (STL, STEP, fit checks) |
| └ [`sim/`](hardware/fsr_usb_ch32x035/sim/README.md) | Standalone `ngspice` analog/ADC simulation suite, plots, and Rev-1 bench validation plan |
| [`hardware/fsr_usb_rp2040/`](hardware/fsr_usb_rp2040/README.md) | Alternative RP2040 sensor board (drag-and-drop UF2, same USB protocol, `rp2040js` emulator tests) |
| [`hardware/host/`](hardware/host/README.md) | Shared `fsr_hand` Python package, `fsr-hand` CLI, udev rule (`70-fsr-hand.rules`), and 241 tests |
| [`hardware/docs/`](hardware/docs/README.md) | Engineering decision records, MCU evaluation, finger wiring guide, and media render scripts |
| [`hardware/THIRD_PARTY.md`](hardware/THIRD_PARTY.md) | Third-party hardware/firmware licences & [`hardware/licenses/`](hardware/licenses/) texts |
| [`simulator/`](simulator/README.md) | Browser-based Three.js + Rapier raspberry harvest simulator: |
| └ [`src/`](simulator/src/) | Core engine: procedural farm field, flexible canes, viscoelastic berries, wind, SO-101 + Amazing Hand, rover & quadruped |
| └ [`proxy/`](simulator/proxy/README.md) | Recording proxy, hardware-realistic sensor profiles (`--sensor-profile realistic`), CLI & MCP server |
| └ [`neural-server/`](simulator/neural-server/README.md) | Optional Python sim-to-real neural camera filter service |
| └ [`media/`](simulator/media/) | True-1.00× 30 fps showcase MP4s, inline animated GIFs, and poster JPGs |
| └ [`tests/`](simulator/tests/) | Physics penetration audits, sensor-leak tests, and [`record_showcase.mjs`](simulator/tests/record_showcase.mjs) recorder |
| └ [`public/`](simulator/public/) & [`server/`](simulator/server/) | Robot CAD meshes (SO-101 & Amazing Hand), trace fixtures, and local Vite bridge plugin |
| └ [`licenses/`](simulator/licenses/README.md) | Upstream CAD model credits and Apache-2.0 / CC BY 4.0 licences |

---

## Licence

The picker project is released under the [MIT licence](LICENSE). Third-party files retain their upstream licences: KiCad library files in `*/hardware/lib/` stay under CC BY-SA 4.0, prebuilt firmware binaries include third-party code (pico-sdk, TinyUSB, newlib-nano, libgcc helpers), and mount files/renders derived from the Amazing Hand CAD carry Pollen Robotics' CC BY 4.0 attribution. See [hardware/THIRD_PARTY.md](hardware/THIRD_PARTY.md) and [simulator/licenses/README.md](simulator/licenses/README.md) for the full inventory.
