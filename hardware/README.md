# Picker hardware

Complete electronics, multiphysics simulations, 3D-printable PETG / 3K carbon-fiber mechanical kits, printable AprilTag calibration targets, corridor buggy guide, and host CLI for the **picker** raspberry-harvesting robot (SO-101 arm + Pollen Robotics [Amazing Hand](https://github.com/pollen-robotics/AmazingHand) on an Absima "Hot Shot" 1:10 4WD rover).

## Camera arm USB controller

**[Camera Rev E · power review and renders](cam_io/rev_e/README.md)** · [12 V budget](cam_io/rev_e/sim/README.md) · [Temperature study](cam_io/rev_e/sim/thermal.md) · [Ranked costs](cam_io/rev_e/sourcing/budget.md)

**Hold fabrication for the two red S2000ML servos.** Rev C and D supply 6 V. Rev E uses separate 6.99 V converters and buffered PWM. Simultaneous peak current, braking voltage and temperature still need measurement before any full-torque claim. The 12 V adapter is rated for 5 A total.

### Earlier revisions

The [Rev D cost prototype](cam_io/rev_d/README.md) has the same mounting holes and servo connections. It uses a different USB-C footprint, WCH firmware and [USB updater](cam_io/rev_d/update/README.md). Check the [factory review](cam_io/rev_d/sourcing/README.md) before choosing a revision.

The [50 cm arm](mechanical/cam_arm_hyperboloid/README.md) uses one red S2000ML at the base for pan and another at the yoke for pitch. The 98 × 96 mm [Rev C PCB](cam_io/README.md) supplies a separate 6 V rail and a 50 Hz PWM signal to each servo. The Linux host sends commands through a vertical USB-C socket. Leave room above the PCB for the cable and insulate the live metal tab of Q1. Eight switches and two light outputs are optional.

<table>
  <tr>
    <td width="50%" align="center">
      <a href="cam_io/media/ports.png"><img src="cam_io/media/ports.png" width="100%" alt="DC input and the two green switched 12 V output terminals beside the relays"></a><br/>
      <b>Controller · power edge</b><br/>
      <sub><a href="cam_io/media/README.md">Render gallery</a> · <a href="cam_io/media/guide.png">Connector map</a> · <a href="cam_io/media/switch.svg">NC switch wiring</a></sub>
    </td>
    <td width="50%" align="center">
      <a href="mechanical/cam_arm_hyperboloid/README.md"><img src="mechanical/cam_arm_hyperboloid/media/hyper_arm_hero.png" width="100%" alt="Mechanical render of the carbon-fibre camera arm at two pitch angles"></a><br/>
      <b>Pan and tilt mechanism</b><br/>
      <sub><a href="mechanical/cam_arm_hyperboloid/media/hyper_arm_assembly_order.png">Bracket order and servo orientation</a> · <a href="mechanical/cam_arm_hyperboloid/README.md#7-servo-wiring">Wiring options</a></sub>
    </td>
  </tr>
</table>

| Task | Rev C files |
|---|---|
| Inspect the design | [Schematic PDF](cam_io/design/production/schematic.pdf) · [KiCad](cam_io/design/README.md) · [STEP](cam_io/design/production/cam_io.step) · [Outer copper](cam_io/media/copper.png) · [Inner planes](cam_io/media/planes.png) |
| Review an assembly order | [JLCPCB kit](cam_io/design/production/cam_io_C_JLCPCB.zip) · [Parts and pricing](cam_io/sourcing/budget.md) · [Placement map](cam_io/media/references.png) · [Order checklist](cam_io/BRINGUP.md#before-ordering) |
| Check the first board | [Power-up procedure](cam_io/BRINGUP.md) · [USB flash and recovery](cam_io/firmware/README.md#first-installation-and-recovery) · [Bench tests](cam_io/firmware/README.md#bench-checks) |
| Update over USB or SSH | [One-command updates](cam_io/firmware/README.md#unattended-updates) · [SSH installer](cam_io/firmware/update-remote.sh) · [Recovery](cam_io/firmware/README.md#interrupted-updates) |
| Control it from Linux | [Python API](cam_io/firmware/README.md#central-computer) · [USB protocol](cam_io/firmware/README.md#wire-protocol-cam1) · [CLI](cam_io/host/cam_io.py) |
| Review the models | [Mounting at 30 °C](cam_io/sim/thermal/board-cooling.md) · [Thermal stress tests](cam_io/sim/thermal/README.md) · [Optional spreader](cam_io/cooling/README.md) · [Power budget](cam_io/sim/power/README.md) · [USB fields](cam_io/sim/fields/results.md) · [Switch harness coupling](cam_io/sim/harness/results.md) |

**Prototype awaiting bench tests.** Start with USB alone. Connect or remove the barrel plug only with the adapter switched off. The [measured switch cable](cam_io/BRINGUP.md#measured-switch-cable) needs a different pin order from the servo leads.

## Hand sensor board and mechanical kits

[Rev-B2 hand board](fsr_usb_stm32g431/README.md) · [Hand parts and FSR wiring](SHOPPING_LIST.md) · [Day-one checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md) · [STM32G431 firmware](fsr_usb_stm32g431/firmware/README.md) · [Host CLI](host/README.md) · [EM and SPICE](fsr_usb_stm32g431/sim/em_spice/README.md) · [Crash simulation](fsr_usb_stm32g431/sim/mech_crash/README.md)

[Print pack](mechanical/WEEKEND_PRINT_GUIDE.md) · [Hand saddle](mechanical/hand_saddle/README.md) · [Fingertips](mechanical/fsr_fingertip_puck/README.md) · [Rover cage](mechanical/rover_cage/README.md) · [Camera mast](mechanical/camera_mast/README.md) · [AprilTags](apriltags/README.md) · [Corridor buggy](corridor_buggy/README.md)

<table>
  <tr>
    <td width="50%" align="center">
      <a href="fsr_usb_stm32g431/README.md"><img src="fsr_usb_stm32g431/media/3d.png" width="100%" alt="3D render of the 28x34 mm STM32G431CBT6 Rev-B2 4-tier sensor PCB"></a><br/>
      <sub><b><code>STM32G431CBT6</code> Rev-B2 4-Tier PCB</b> — <code>28 × 34 mm</code>, <code>LSM6DSVETR</code> IMU + <code>ZTS6216</code> mic + <code>R23/C21</code> AA filter + 4× <code>FSR400B</code> w/ <code>220 Ω</code> limiters + populated <code>J6</code> Qwiic I2C (58 parts, 0 DNP), 100% JLCPCB Economic <code>PT=0</code> (<a href="fsr_usb_stm32g431/README.md">Board README</a> · <a href="fsr_usb_stm32g431/media/top_annotated.png">Component Guide</a> · <a href="fsr_usb_stm32g431/media/copper_top_bottom.png">Copper</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="mechanical/hand_saddle/README.md"><img src="mechanical/hand_saddle/media/saddle_hero.png" width="100%" alt="Blender Cycles render of the Amazing Hand on SO-101 wrist with 28x34 mm dorsal saddle, STM32G431 Rev-B2 PCB, twisted FSR cables and 25 degree hand-eye camera bracket"></a><br/>
      <sub><b><code>28 × 34 mm</code> Amazing Hand Dorsal Saddle</b> — zero-support PETG (<code>original</code> &amp; <code>enhanced</code>), open <code>MK1</code> 60° acoustic cone &amp; <code>SW1</code> DFU, <code>25°</code> / K1-trimmed <code>45°</code> camera brackets (<a href="mechanical/hand_saddle/README.md">STLs &amp; fit report</a>; Amazing Hand CAD <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="mechanical/rover_cage/README.md"><img src="mechanical/rover_cage/media/cage_assembly_hero.png" width="100%" alt="Blender Cycles render of the 3K carbon-fiber elevated SO-101 rover cage on an Absima Hot Shot 1:10 buggy with dual-braced camera mast and ESP32-CAM corridor cameras"></a><br/>
      <sub><b>3K CF Elevated SO-101 Rover Cage</b> — <code>Ø 14 × 12 mm</code> 4-pillar truss (<code>~373 mm</code> arm elevation), 4-way SO-101 deck, dual-braced rear mast collar &amp; dual <code>ESP32-CAM</code> tabs (<a href="mechanical/rover_cage/README.md">6 zero-support STLs</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="mechanical/camera_mast/README.md"><img src="mechanical/camera_mast/media/mast_assembly_hero.png" width="100%" alt="Blender Cycles render of the modular 3K carbon-fiber overhead camera mast kit with split-pinch couplers and rigid/adjustable camera heads"></a><br/>
      <sub><b>Modular 3K CF Camera Mast Kit</b> — full-hoop vertical split-pinch couplers, gusseted base, rigid <code>48.4°</code> &amp; adjustable <code>0°–60°</code> tilt heads &amp; fit gauge (<a href="mechanical/camera_mast/README.md">8 zero-support STLs</a>)</sub>
    </td>
  </tr>
</table>

---

## System Architecture (4-Tier Sensing + Vision + Corridor Safety)

```mermaid
flowchart LR
  subgraph HAND["Amazing Hand on SO-101 Wrist (28x34 mm Dorsal Saddle)"]
    FSR["Tier 1: 4x FSR400B<br/>1 turn/cm twisted GH1.25<br/>220R limiters + 22k/100n"]
    IMU["Tier 2: LSM6DSVETR<br/>7.68 kHz SPI1 + EXTI0 INT1<br/>< 1 ms crash stop"]
    MIC["Tier 3: ZTS6216 Top-Port Mic<br/>R23 1k / C21 10n AA -> OPAMP3<br/>ADC2 256 kSPS -> 32 kHz FIR"]
    MCU["STM32G431CBT6 (Rev-B2)<br/>170 MHz M4F · ROM USB-DFU<br/>Tier 4: 220R limits + VBUS/2"]
    CAM_H["Hand-Eye UVC Cam<br/>25° / 45° bracket"]
  end
  subgraph ROVER["Absima 1:10 Rover + 3K CF Cage & Mast"]
    CAM_M["Overhead Mast Cam<br/>48.4° / 0-60° head"]
    ESP["Dual ESP32-CAM (OV2640)<br/>FRONT/REAR AprilTag<br/>+ 150-200 ms Watchdog"]
  end
  subgraph ARM["Camera arm · Rev C prototype"]
    CTRL["STM32F072"]
    LIMIT["Up to 8 end switches"] --> CTRL
    DC["12 V input"] --> REG["Two 6 V converters"]
    DC --> REL["Two relay outputs"]
    CTRL -- "PWM" --> AXES["S2000ML pan and tilt"]
    REG --> AXES
    CTRL -- "Coil drivers" --> REL
  end
  subgraph PC["Linux Host PC"]
    CAMCTL["cam_io.py"]
    HOST["fsr_hand / Telemetry Fusion<br/>TIM2 1 us clock sync · PdM FFT"]
    LOOP["Fast Grasp & E-Stop Loop"]
    PILOT["LLM / Vision Pilot"]
  end
  CAMCTL <-->|USB-C| CTRL
  FSR --> MCU
  IMU --> MCU
  MIC --> MCU
  MCU -- "Shielded USB-C (zip-tied)" --> HOST
  CAM_H & CAM_M --> PILOT
  ESP --> LOOP
  HOST --> LOOP & PILOT
  PILOT -- "goals" --> LOOP
  LOOP --> SERVOS["SO-101 STS3215 + Amazing Hand SCS0009 + Rover ESC"]
```

---

## 1. Rev-B2 `STM32G431CBT6` 4-Tier Sensor PCB & Multiphysics Verification

Full design, schematic, pinout, and live JLCPCB `PT=0` BOM: **[`fsr_usb_stm32g431/README.md`](fsr_usb_stm32g431/README.md)** · **[Pinout/Polarity & MEMS Keepout Audit (`497/497` PASS, `0` vias under `U3`/`MK1`)](fsr_usb_stm32g431/hardware/scripts/verify_pinouts_and_polarity.py)** · **[Bare-Metal `STM32G431` Firmware (`22.6 KB` Flash, `196/196` tests)](fsr_usb_stm32g431/firmware/README.md)** · **[Day-1 Order & Bring-Up Checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)** · **[`bringup_check.py`](fsr_usb_stm32g431/bringup_check.py)**.

| Tier / Subsystem | Hardware on Rev-B2 | Verified Multiphysics Performance |
|---|---|---|
| **Tier 1 — Tactile Grasp** | `4× FSR400B` (`J1–J4` `HC-GH1.25-2PWT`), `22 kΩ` + `100 nF` → `ADC1_IN1..IN4`, `TIM2` `1 µs` | `0.23 LSB` mux settling (`SMP ≥ 6.5` cyc); **`1 turn/cm`** twist cuts servo EMI **`-40.3 to -42.2 dB`** → `0.40 LSB` cable-only / `0.72 LSB` worst-case PCB (`0.00%` false alarms) |
| **Tier 2 — Crash & Vibration** | ST **`LSM6DSVETR`** (`SPI1` `10 MHz` `GPIO_SPEED_MEDIUM`, `INT1` `PF0/EXTI0`, drop-in alt `LSM6DSVQTR`) | **`0.45–0.94 ms` hardware crash stop** (**`24–49×` faster** than `50 Hz` `STS3215` bus!), **`0` false positives** on benign berry picking (`0.63 g` vs `4.0 g` latch); `460–750 Hz` FFT tracks loose M2 screws (`617 → 557 / 427 Hz`) |
| **Tier 3 — Acoustic PdM** | **`ZTS6216`** top-port mic → **`R23 1 kΩ / C21 10 nF`** AA LPF → internal `OPAMP3` → `ADC2` (`256 kSPS` 129-tap `8×` FIR → `32 kHz`) | **`62.1 dB`** `94 dB SPL` Eff. SNR, **`+23.0 dB`** `55 dB SPL` gear-whine SINAD (`+11.3 dB` RMS / `1.79×` kurtosis separation on chipped `SCS0009` gears, zero `ADC1` contention) |
| **Tier 4 — Protection & EMI** | `R11–R14` `220 Ω` per-finger limiters, `VBUS/2` (`PB11`), `100%` unbroken `B.Cu` GND, `SRV05-4` ESD, `D2/D3` LEDs | Dead short capped at **`15.0 mA / 49.3 mW`** (zero USB brownout, `0.005%` crosstalk); **`+11.4 dB` FCC Class B margin** w/ shielded USB-C; **`21.9×` FR-4 SF @ `200 g` crash**; `USB_ANCHOR` zip-tie cuts `15 N` peel strain **`8.3×`** (`742 → 89 µε`) |

### Multiphysics Simulation Suites *(click previews for full-HD MP4s)*

<table>
  <tr>
    <td width="50%" align="center">
      <a href="fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.mp4"><img src="fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.gif" width="100%" alt="Synchronized 3D SO-101 arm crash and vibrating Rev-B PCB 4-tier sensor animation"></a><br/>
      <sub><b>Coupled 32 kHz Arm Crash &amp; 4-Tier Response</b> — <code>0.94 ms</code> fingertip / <code>0.45 ms</code> palm <code>INT1</code> vs <code>22 ms</code> 50 Hz servo lag (<a href="fsr_usb_stm32g431/sim/mech_crash/README.md">FEA &amp; Crash Report</a> · <a href="fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.mp4">MP4</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.mp4"><img src="fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.gif" width="100%" alt="3D Rev-B PCB healthy vs loose screw modal shapes, PdM vibration FFT and dynamic crash microstrain animation"></a><br/>
      <sub><b>Q9-SRI Mindlin FEA Modes, Loose-Screw FFT &amp; Strain</b> — tight vs loose <code>H1/H3</code> shifts + <code>200 g</code> crash &amp; <code>15 N</code> USB-C peel maps (<a href="fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.mp4">MP4</a> · <a href="fsr_usb_stm32g431/sim/em_spice/README.md">3D EM &amp; SPICE Report</a>)</sub>
    </td>
  </tr>
</table>

---

## 2. Mechanical CAD, Vision Targets & Corridor Buggy

> **Target 3D Printer Baseline:** **Creality K2 Plus** (`350 × 350 mm` Textured PEI bed, standard `0.4 mm` nozzle, **PETG** `240 °C / 70 °C` + **TPU `85A–95A`**, sliced in `Creality Print V7.2.0.5226` with Supports OFF — all `23 / 23` `.step` parts fit with zero splitting; see [`WEEKEND_PRINT_GUIDE.md`](mechanical/WEEKEND_PRINT_GUIDE.md)).

- **[`mechanical/WEEKEND_PRINT_GUIDE.md`](mechanical/WEEKEND_PRINT_GUIDE.md):** One-stop drag-and-drop weekend print queue across all **`23 / 23` verified zero-support native `.step` files** (zero-faceting curves in Creality Print 7.2 / PrusaSlicer / Bambu Studio / OrcaSlicer; `.stl` fallback included; `17.3 g` TPU **`3×` std + `1×` mirror** sleeves + **`751.8 g` PETG / `22h 14m`** verified on Creality K2 Plus `< 1 kg` spool, exact slicer settings, bed-fit notes, and time budgets).
- **[`mechanical/hand_saddle/`](mechanical/hand_saddle/README.md):** Zero-support PETG dorsal saddles (`original` `17.2 mm` / `enhanced` `22.2 mm` wrist) + `25°` & K1-trimmed `45°` `32 × 32 mm` hand-eye camera brackets, verified `0.000 mm³` interference against `fsr_usb_stm32g431.step`.
- **[`mechanical/fsr_fingertip_puck/`](mechanical/fsr_fingertip_puck/README.md):** Zero-support TPU `85A–95A` Amazing Hand fingertip `FSR400B` actuator puck (`Ø 4.40 mm` concentric boss inside `Ø 5.08 mm` active zone), paired `+X`/`-X` slip-on fingertip caps (**`3×` std + `1×` mirror** for clean Right-Hand routing, `R = 7.20 mm` flex-tail channel & zip-tie anchor), contoured PETG backing shim, and 2-cavity PETG silicone mold (`5/5` watertight STLs, `14/14` pairs `0.000 mm³` interference).
- **[`mechanical/rover_cage/`](mechanical/rover_cage/README.md):** Zero-support PETG + `14 × 12 mm` 3K carbon-fiber elevated SO-101 truss cage (`~373 mm` arm base, 4-way SO-101 M4 arc-slots, dual-point `229 mm` rear camera mast collar, universal Absima Hot Shot lower deck with dual `ESP32-CAM` tabs).
- **[`mechanical/camera_mast/`](mechanical/camera_mast/README.md):** Modular `14 × 12 × 500 mm` 3K carbon-fiber overhead camera mast (`48.4°` rigid + `0°–60°` adjustable tilt heads, split-pinch couplers, base, cable clips, fit gauge).
- **[`apriltags/`](apriltags/README.md):** Print-once **5-page pure-vector A4 PDF** ([`apriltag_sheet_a4.pdf`](apriltags/apriltag_sheet_a4.pdf), 27 verified `tag36h11` / `tag25h9` tags: robot/bin/hand sheet + FRONT & REAR `136 mm` singles and rigid `2×2` `56 mm` boards) + multi-tag PnP anti-pollution guide.
- **[`corridor_buggy/`](corridor_buggy/README.md):** Absima "Hot Shot" 1:10 workbench-corridor rover architecture, dual `ESP32-CAM` (`OV2640`) setup & 4 critical gotchas, `150–200 ms` hardware-watchdog ESC PWM, `55T/80T` crawler motor swap, and clamped physical end-chock safety.

---

## 3. Hand board and rover quick start

The steps below use the **STM32G431 hand board**. For the **STM32F072 camera controller**, follow the [Rev C checklist](cam_io/BRINGUP.md) and use [its own USB installer](cam_io/firmware/README.md).

1. **Order the remaining unbought parts ([`SHOPPING_LIST.md`](SHOPPING_LIST.md)):** The `fsr_usb_stm32g431` Rev-B2 PCB is **already ordered at JLCPCB** (see [`BRINGUP_AND_ORDER_CHECKLIST.md`](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md) for Day-1 bench bring-up & future reorder notes); remaining required parts are `10 × JST GH 1.25 mm 2-pin` locking cables (`NOT MX1.25`) + no-melt Dupont/mounting supplies (`~CHF 8–16`), plus optional `55T/80T` crawler motor or `TPU` / silicone upgrades.
2. **Print the PETG/TPU kits & AprilTag PDF:** Print [`hand_saddle/`](mechanical/hand_saddle/README.md), [`fsr_fingertip_puck/`](mechanical/fsr_fingertip_puck/README.md) (TPU `85A–95A` + PETG backing shim/mold), [`rover_cage/`](mechanical/rover_cage/README.md), and [`camera_mast/`](mechanical/camera_mast/README.md) (`0.20 mm`, zero supports), and print [`apriltags/apriltag_sheet_a4.pdf`](apriltags/apriltag_sheet_a4.pdf) at 100% scale.
3. **Wire the 4× `FSR400B` fingertips without melting them:** Follow [`SHOPPING_LIST.md` §3](SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) and [`docs/fsr_wiring.md`](docs/fsr_wiring.md) — **twist every FSR pair `1 turn/cm`**, use a **braided shielded USB-C cable**, and **zip-tie the USB-C cable at the saddle `USB_ANCHOR`**.
4. **Build, flash & self-test Rev-B2 on Day 1 ([`firmware/README.md`](fsr_usb_stm32g431/firmware/README.md) · [`bringup_check.py`](fsr_usb_stm32g431/bringup_check.py)):** Hold **`SW1` (`BOOT`)** while plugging in USB-C (ST AN2606 Pattern 15 — required on brand-new blank boards too), release once `0483:df11` appears, and run:
   ```bash
   make -C hardware/fsr_usb_stm32g431/firmware
   python3 hardware/fsr_usb_stm32g431/bringup_check.py --check-dfu --flash hardware/fsr_usb_stm32g431/firmware/build/picker_revb.bin
   python3 hardware/fsr_usb_stm32g431/bringup_check.py --selftest --port /dev/ttyACM0
   python3 hardware/fsr_usb_stm32g431/bringup_check.py --calibrate-scale --port /dev/ttyACM0 --out fsr_cal.json
   ```
5. **Install the `fsr_hand` host CLI & calibrate each finger ([`host/README.md`](host/README.md)):**
   ```bash
   python3 -m venv ~/.venvs/fsr
   ~/.venvs/fsr/bin/pip install -e 'hardware/host[plot]'
   source ~/.venvs/fsr/bin/activate
   sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger

   fsr-hand stream --units kohm          # press F1..F4 in turn
   fsr-hand calibrate --channel 1 --out cal.json
   ```

---

## Folder Map

```text
hardware/
  README.md                 this hardware overview
  SHOPPING_LIST.md          remaining parts to buy (GH1.25 cables, no-melt supplies, optional upgrades) & FSR400B guide
  THIRD_PARTY.md            third-party KiCad, CAD & test-vector licence inventory
  cam_io/                   Rev C STM32F072 USB camera controller
    media/                  renders, wiring diagrams and placement map
    design/production/      JLCPCB kit, schematic PDF, STEP and artwork audit
    firmware/               MCU source, tests, USB installer and release binary
    host/                   Linux Python controller and udev rule
    sourcing/               component checks, placement review and assembly estimate
    sim/                    power, USB fields and openEMS harness simulations
    BRINGUP.md              order checks, first power-up and unloaded tests
  fsr_usb_stm32g431/        Rev-B2 STM32G431CBT6 4-tier sensor PCB:
    BRINGUP_AND_ORDER_CHECKLIST.md  one-stop JLCPCB order, 6-point check & Day-1 bench bring-up guide
    bringup_check.py        turnkey DFU flasher, rail/sensor POST self-tester & kitchen-scale calibrator
    hardware/               KiCad 10 schematic/PCB, local libraries, generators, pinout/MEMS verifier & production/
    firmware/               bare-metal STM32G431CBT6 4-tier firmware (clang/gcc, board_pins.h, 196 host tests)
    media/                  3D/top/bottom/copper/schematic/board-map/top_annotated renders
    sim/em_spice/           CUDA 3D Yee FDTD, 3D MoM/PEEC cable EMI, ngspice-47 netlists & DSP co-sim
    sim/openems/            official openEMS v0.37.0 20-port PCB & 2 g-10 N FSR weak-signal suite
    sim/mech_crash/         Q9-SRI Mindlin FEA, loose-screw PdM & 32 kHz crash animations (.mp4/.gif)
  mechanical/               3D-printable zero-support PETG/TPU CAD kits (STLs, STEP, FreeCAD src, renders):
    hand_saddle/            28x34 mm Amazing Hand dorsal saddle (original/enhanced) & 25°/45° cam brackets
    fsr_fingertip_puck/     TPU Amazing Hand FSR400B actuator puck, R=7.2 mm tail sleeve, shim & silicone mold
    rover_cage/             3K CF elevated SO-101 rover cage for Absima Hot Shot (~373 mm arm height)
    camera_mast/            modular 14x12 mm 3K CF overhead camera mast (48.4° rigid & 0-60° tilt heads)
  apriltags/                6-page print-once A4 AprilTag & Page 6 checkerboard PDF (27 tags + 9x6 board)
  corridor_buggy/           Absima 1:10 corridor buggy + dual ESP32-CAM end-stop, watchdog & motor guide
  host/                     fsr_hand Python package, fsr-hand CLI, udev rule & 240+ offline tests
  docs/                     engineering decisions (decisions.md), FSR wiring guide (fsr_wiring.md) & plots
```

## Licence

The picker project is MIT-licensed ([`LICENSE`](../LICENSE)). Third-party files retain their upstream licences (KiCad library files under CC BY-SA 4.0; derived Amazing Hand saddle meshes/renders carry Pollen Robotics' CC BY 4.0 attribution; SO-101 reference meshes Apache-2.0). Full inventory: [`THIRD_PARTY.md`](THIRD_PARTY.md).
