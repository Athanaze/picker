# picker

**A raspberry-harvesting robot with a 3D browser simulator.** An SO-101 arm carries a Pollen Robotics [Amazing Hand](https://github.com/pollen-robotics/AmazingHand) on a carbon-fibre frame above an Absima 1:10 rover. The hand board measures grip, impact and vibration. A separate USB controller drives the overhead camera arm.

[Simulator](#try-the-3d-simulator-2-minutes-no-hardware-needed) · [Hardware](hardware/README.md) · [Robot software](robot/) · [Project status](#project-status) · [Repository map](#repository-map)

## Camera arm USB controller

**[Camera Rev E · power review and renders](hardware/cam_io/rev_e/README.md)** · [12 V budget](hardware/cam_io/rev_e/sim/README.md) · [Temperature study](hardware/cam_io/rev_e/sim/thermal.md) · [Ranked costs](hardware/cam_io/rev_e/sourcing/budget.md)

**Hold fabrication for the two red S2000ML servos.** Rev C and D supply 6 V. Rev E uses separate 6.99 V converters and buffered PWM. Simultaneous peak current, braking voltage and temperature still need measurement before any full-torque claim. The 12 V adapter is rated for 5 A total.

[![Rev E camera arm controller showing the independent pan and tilt stages](hardware/cam_io/rev_e/media/assembled.png)](hardware/cam_io/rev_e/README.md)

### Earlier revisions

**[Rev D cost prototype and renders](hardware/cam_io/rev_d/README.md)** · [Ranked costs](hardware/cam_io/rev_d/sourcing/budget.md) · [WCH USB updates](hardware/cam_io/rev_d/update/README.md)

Rev D uses a $0.54 WCH MCU and a $0.23 vertical USB-C receptacle. Two assembled boards are estimated at $57.42 before shipping. Confirm all four USB shell joints with JLCPCB before ordering. The STM32 instructions below are for Rev C.

[**Rev C board guide**](hardware/cam_io/README.md) · [All renders](hardware/cam_io/media/README.md) · [Schematic](hardware/cam_io/design/production/schematic.pdf) · [JLCPCB files](hardware/cam_io/README.md#order-and-cost) · [First power-up](hardware/cam_io/BRINGUP.md) · [First flash](hardware/cam_io/firmware/README.md#first-installation-and-recovery) · [Remote updates](hardware/cam_io/firmware/README.md#unattended-updates)

<table>
  <tr>
    <td width="50%" align="center">
      <a href="hardware/cam_io/media/assembled.png"><img src="hardware/cam_io/media/assembled.png" width="100%" alt="KiCad render of the camera controller from the USB-C edge, with the two relays and servo headers"></a><br/>
      <b>Rev C · 98 × 96 mm · Four layers</b><br/>
      <sub><a href="hardware/cam_io/media/ports.png">Power connectors</a> · <a href="hardware/cam_io/media/back.png">Underside</a> · <a href="hardware/cam_io/media/copper.png">Outer copper</a> · <a href="hardware/cam_io/media/planes.png">Ground planes</a></sub>
    </td>
    <td width="50%" align="center">
      <a href="hardware/cam_io/media/guide.png"><img src="hardware/cam_io/media/guide.png" width="100%" alt="Annotated connector map with the pan, tilt, end switch and lighting pin orders"></a><br/>
      <b>Connector guide</b><br/>
      <sub><a href="hardware/cam_io/BRINGUP.md#measured-switch-cable">Switch wiring</a> · <a href="hardware/mechanical/cam_arm_hyperboloid/README.md">Arm assembly</a></sub>
    </td>
  </tr>
</table>

The STM32F072 controls two S2000ML servos and two 12 V lighting outputs. It can also monitor eight end switches. After the first installation, the robot computer can update the firmware through the same USB cable without pressing BOOT or RESET. **Rev C is a prototype awaiting bench tests.** The vertical USB-C port takes a cable from above. Keep the live metal tab on the IRF4905 isolated from the chassis. The PCB spreads heat through all four copper layers. The [30 °C cooling study](hardware/cam_io/sim/thermal/board-cooling.md) shows why both faces need room for air to circulate. See the [Swiss order estimate](hardware/cam_io/sourcing/switzerland.md). See the [simulation results and open tests](hardware/cam_io/README.md#what-the-checks-establish) before connecting the arm.

---

## Start Here — Quick Links

### 1. Order, Build & Verify Hardware
- **[Camera controller · Rev C](hardware/cam_io/README.md)** · [KiCad and STEP](hardware/cam_io/design/README.md) · [Assembly cost](hardware/cam_io/sourcing/budget.md) · [Host commands](hardware/cam_io/firmware/README.md#central-computer)
- **[Hand Board Shopping List & No-Melt FSR400B Wiring Guide](hardware/SHOPPING_LIST.md)** · **[One-Stop Day-1 Bring-Up & Order Checklist](hardware/fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)** — **`fsr_usb_stm32g431` Rev-B2 PCB ordered at JLCPCB** (pre-power multimeter check, DFU flash, self-test, kitchen-scale cal & future Economic reorder notes); remaining items to buy are `JST GH 1.25 mm` locking cables (`NOT MX1.25`), zero-heat Dupont/mounting supplies, and optional crawler motor / TPU upgrades · **[Finger Routing Guide](hardware/docs/fsr_wiring.md)**
- **[`STM32G431CBT6` Rev-B2 4-Tier Sensor PCB & JLCPCB Production Files](hardware/fsr_usb_stm32g431/README.md)** — `28 × 34 mm` MEMS-hardened Economic PCBA (`PT=0`, `xrayFlag=False`, **`0` vias / `0` stray copper under `U3` IMU & `MK1` mic**, **[`497/497` pinout & polarity audit](hardware/fsr_usb_stm32g431/hardware/scripts/verify_pinouts_and_polarity.py)**), `LSM6DSVETR` IMU, `ZTS6216` mic + `R23 1 kΩ / C21 10 nF` AA filter, JLCPCB-populated `J6` Qwiic I²C (`C53055320`), AN2606 Pattern 15 ROM USB-DFU, **[High-Level Component Guide](hardware/fsr_usb_stm32g431/media/top_annotated.png)**, and ready-to-upload [`production/`](hardware/fsr_usb_stm32g431/hardware/production/) Gerbers/BOM/CPL
- **[Bare-Metal `STM32G431` 4-Tier Bring-Up & Production Firmware](hardware/fsr_usb_stm32g431/firmware/README.md)** & **[Day-1 Bring-Up / Scale Calibration CLI (`bringup_check.py`)](hardware/fsr_usb_stm32g431/bringup_check.py)** — zero-SDK C11 Cortex-M4F firmware (`22.6 KB` Flash, `196/196` host unit tests, `< 1 ms` `INT1` crash latch, `256 → 32 kSPS` 129-tap FIR, USB CDC `POST`/`STATUS`) + automated DFU flasher, rail/sensor self-test, and 60-second kitchen-scale LUT calibrator (`37/37` tests)
- **[Multiphysics Verification Suites](hardware/fsr_usb_stm32g431/sim/em_spice/README.md):**
  - **[3D FDTD EM, USB/Servo Cable EMI & `ngspice-47`/DSP Co-Simulation](hardware/fsr_usb_stm32g431/sim/em_spice/README.md)** — full-board CUDA Maxwell solver, FCC Class B cable antenna (`+11.4 dB` margin), `1 turn/cm` FSR twist (`-40 to -42 dB`), and `62.1 dB` anti-aliased acoustic SNR
  - **[Official `openEMS v0.37.0` 3D EC-FDTD & `2 g–10 N` FSR400B Weak-Signal Validation](hardware/fsr_usb_stm32g431/sim/openems/README.md)** — independent upstream `openEMS` 20-port (2-end) Rev-B2 PCB Touchstone S-parameters (`σ_max = 1.0007`), 3D helical twist harness (`-44.7 dB`, `-2.2%` vs exact Neumann), `R7–R10 = 22 kΩ` trade study, and `2 g` / `26 g` touch (`32.3 / 58.7 dB` @ `4× OSR`) & `ZTS6216` mic aliasing verification
  - **[PCB Structural FEA, Loose-Screw Modal Vibration & 32 kHz Arm Crash Multiphysics](hardware/fsr_usb_stm32g431/sim/mech_crash/README.md)** — Q9-SRI Mindlin FEA (`21.9×` SF @ `200 g` crash), `8.3×` USB-C zip-tie peel relief, `< 1 ms` `INT1` crash stop (`24–49×` faster than 50 Hz servo telemetry), and synchronized 3D animations
- **[Hardware Overview](hardware/README.md)** · **[Engineering Decisions Record](hardware/docs/decisions.md)** · **[`fsr-hand` Host CLI & Python Package](hardware/host/README.md)**

### 2. 3D-Printed CAD Kits & Corridor Vision
> **Target 3D Printer Baseline:** **Creality K2 Plus** (`350 × 350 mm` Textured PEI bed, standard `0.4 mm` nozzle, **PETG** `240 °C / 70 °C` + **TPU `85A–95A`**, sliced in `Creality Print V7.2.0.5226` with Supports OFF — all `23 / 23` `.step` parts fit with zero splitting).

- **[Weekend 3D Print Pack Guide (`23/23` Verified Native STEPs, PETG + TPU)](hardware/mechanical/WEEKEND_PRINT_GUIDE.md)** — drag-and-drop native `.step` print queue (exact analytic curves in Creality Print 7.2 / PrusaSlicer / Bambu Studio / OrcaSlicer, `.stl` fallback, `ZMin = 0.000 mm`, Supports OFF, `17.3 g` TPU **`3×` std + `1×` mirrored** sleeves + **`751.8 g` PETG / `22h 14m`** verified on Creality K2 Plus `< 1 kg` spool, copy-paste slicer profiles & bed-fit checks)
- **[Amazing Hand Dorsal Saddle & `25°` / `45°` Hand-Eye Camera Brackets (STLs / STEP)](hardware/mechanical/hand_saddle/README.md)** — updated `28 × 34 mm` zero-support PETG saddle (`original` `17.2 mm` & `enhanced` `22.2 mm` wrists), open `MK1` `60°` acoustic cone & `SW1` DFU access, K1-trimmed `45°` bracket
- **[TPU Amazing Hand Fingertip `FSR400B` Actuator Puck & Flex-Tail Sleeves (STLs / STEP)](hardware/mechanical/fsr_fingertip_puck/README.md)** — `5/5` watertight zero-support TPU/PETG parts (`Ø 4.40 mm` concentric boss inside `Ø 5.08 mm` active zone, eliminates bare `~20 g` dead-zone → `0.016 g` preloaded resolution, paired `+X`/`-X` `R = 7.20 mm` flex-tail sleeves — **`3×` std + `1×` mirror** for clean Right-Hand routing, 2-cavity `Shore 00-30 / 10A` silicone mold, `14/14` pairs `0.000 mm³` interference)
- **[3K Carbon-Fiber Elevated Rover Cage for SO-101 (STLs / STEP)](hardware/mechanical/rover_cage/README.md)** — zero-support PETG truss clamps, 4-way SO-101 deck (`~373 mm` elevation), dual-braced rear mast collar, and universal Absima Hot Shot lower deck (`14 × 12 mm` tubes)
- **[Modular 3K Carbon-Fiber Camera Mast Kit (STLs / STEP)](hardware/mechanical/camera_mast/README.md)** — split-pinch couplers, gusseted base, rigid `48.4°` & adjustable `0°–60°` tilt heads, fit gauge, and cable clips
- **[2-DOF `50 cm` 3-Rod Ruled-Hyperboloid `S2000ML` Camera Arm (STLs / STEP)](hardware/mechanical/cam_arm_hyperboloid/README.md)** — `3×` uncut `Ø 2.5 × 500 mm` CF rods (`18.4×` Euler buckling boost), dual-supported pan/pitch servos with [USB or direct Pi control](hardware/mechanical/cam_arm_hyperboloid/README.md#7-servo-wiring), `0.000 mm³` interference across `85/85` checks (`184 g` single K2 Plus PETG plate)
- **[Simulator-Exact TPU Christmas-Tree Harvestable Raspberries (6 STLs)](hardware/mechanical/tpu_berries/README.md)** — exact 62-drupelet `RaspberryFruit.ts` hollow vented shells across variants `0/1/2` with calibrated wishbone tree-branch snap-hooks (`~0.60 / 1.34 / 2.74 N`, `16.3 g` `CR-TPU` single K2 Plus plate)
- **[Printable 6-Page A4 AprilTag & Checkerboard Pack (PDF)](hardware/apriltags/apriltag_sheet_a4.pdf)** & **[Calibration Guide](hardware/apriltags/README.md)** — 27 verified `tag36h11` / `tag25h9` tags (robot/bin/hand + FRONT & REAR corridor `136 mm` singles and rigid `2×2` `56 mm` boards) + **Page 6 `9×6` (`25.0 mm`) camera calibration checkerboard**
- **[Workbench Corridor Buggy & `ESP32` Camera Guide (`OV2640` + `OV7670`)](hardware/corridor_buggy/README.md)** — Absima "Hot Shot" 1:10 architecture, on-hand **`ESP32-CAM` (`OV2640`) + `ESP32 DevKit` (`OV7670`)** wired Pi 3B setup & **[hands-free agentic flashing](hardware/corridor_buggy/README.md#5-on-hand-esp32-camera-boards-ov7670--ov2640-wired-pi-3b-connection--hands-free-flashing)**, turnkey [`calibrate_esp32cam.py`](hardware/corridor_buggy/calibrate_esp32cam.py) + [`checkerboard_a4_25mm.pdf`](hardware/corridor_buggy/checkerboard_a4_25mm.pdf), `150–200 ms` watchdog, `55T/80T` crawler swap & physical end-chock safety

### 3. 3D Browser Harvest Simulator
- **[Simulator Quickstart, Controls & Engine Details](simulator/README.md)** — run the Three.js + Rapier simulator locally in your browser (`npm ci && npm run dev`)
- **[Sensor-Realistic Proxy, CLI & MCP Server](simulator/proxy/README.md)** · **[Optional Neural Image Filter](simulator/neural-server/README.md)** — drive the virtual robot from onboard cameras under `--sensor-profile realistic`

### 4. Rust Robot Harness, Local `agy` Proxy & Raspberry Pi 3B Setup (`robot/`)
- **[Pure-Rust Robot Harness Workspace (`robot/`)](robot/README.md)** — 7-crate zero-C-dependency Rust runtime (`picker-core`, `picker-pcb`, `picker-safety`, `picker-cam`, `picker-servos`, `picker-server`, `agy-openai-proxy`) with `< 1 ms` Rev-B2 crash E-STOP (`HTTP 423 Locked` until human `/estop/clear`), zero-copy V4L2/ESP32 MJPEG cameras, Feetech `STS3215`/`SCS0009` buses, and static `aarch64-unknown-linux-musl` Pi builds
- **[`agy-openai-proxy` — Local `agy` CLI OpenAI HTTP Proxy](robot/crates/agy-openai-proxy/README.md)** — warm persistent `stream-json` worker pool, `/dev/shm` RAII multimodal frame staging, strict `--sandbox` read-only policy, and structured `json_schema` support for `$0` API-billing closed-loop control
- **[Raspberry Pi 3B V1.2 Headless Provisioning, Cross-Deploy & Hands-Free ESP32 Flashing (`robot/pi-setup/`)](robot/pi-setup/README.md)** — offline SD flasher ([`flash_and_provision_pi.sh`](robot/pi-setup/flash_and_provision_pi.sh)) with Tailscale auto-shredding bootstrap, deterministic udev rules, 1-command static musl cross-deploy ([`build_and_deploy_pi.sh`](robot/pi-setup/build_and_deploy_pi.sh)), and **[zero-touch agentic ESP32 flashing](robot/pi-setup/README.md#7-hands-free-agentic-esp32-flashing-set-it-and-forget-it)** ([`flash_esp32_handsfree.sh`](robot/pi-setup/flash_esp32_handsfree.sh))

---

## Visual Hardware & Multiphysics Showcase

### Hand sensor board · Rev-B2 component guide *(58 Placed Parts, 0 DNP, 100% JLCPCB Economic PCBA)*

<p align="center">
  <a href="hardware/fsr_usb_stm32g431/README.md">
    <img src="hardware/fsr_usb_stm32g431/media/top_annotated.png" width="98%" alt="High-level annotated top-view component guide of the 28x34 mm STM32G431CBT6 Rev-B2 PCB showing the crystal-less MCU, LSM6DSVETR 6-axis IMU, ZTS6216 top-port mic + R23/C21 AA filter, 4x FSR400B connectors, USB-C, BOOT button, status/fault LEDs, and JLCPCB-populated J6 Qwiic I2C connector">
  </a>
</p>
<p align="center"><sub><b>At-a-glance Rev-B2 component map:</b> crystal-less <code>STM32G431CBT6</code> (internal <code>48 MHz HSI48 + USB CRS</code>), <code>LSM6DSVETR</code> IMU, <code>ZTS6216</code> top-port acoustic mic + <code>R23/C21</code> AA filter, 4× <code>FSR400B</code> connectors with <code>220 Ω</code> limiters, <code>USB-C</code> + <code>SRV05-4</code> ESD, <code>SW1</code> DFU button, <code>D2/D3</code> LEDs, and JLCPCB-populated <code>J6</code> Qwiic I²C (<code>C53055320</code>) — <b>58/58 top-side SMD parts, zero hand soldering</b> (<a href="hardware/fsr_usb_stm32g431/README.md">Full PCB README &amp; BOM</a>).</sub></p>

### Final Unified Hardware Renders *(KiCad & Blender Cycles — Rev-B2 PCB Ordered; Mechanical Kits Ready to Print)*

<table>
  <tr>
    <td width="50%" align="center">
      <a href="hardware/fsr_usb_stm32g431/README.md"><img src="hardware/fsr_usb_stm32g431/media/3d.png" width="100%" alt="3D render of the 28x34 mm STM32G431CBT6 Rev-B2 4-tier sensor PCB with populated J6 Qwiic connector"></a><br/>
      <sub><b><code>STM32G431CBT6</code> Rev-B2 4-Tier PCB</b> — <code>28 × 34 mm</code>, 58 top-side parts (0 DNP), 100% JLCPCB Economic <code>PT=0</code>, unbroken <code>B.Cu</code> GND, <code>LSM6DSVETR</code> IMU + <code>ZTS6216</code> mic + <code>R23/C21</code> AA filter + populated <code>J6</code> Qwiic I²C (<a href="hardware/fsr_usb_stm32g431/README.md">BOM &amp; Gerbers</a> · <a href="hardware/fsr_usb_stm32g431/media/top_annotated.png">Component Guide</a> · <a href="hardware/fsr_usb_stm32g431/media/copper_top_bottom.png">Copper</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="hardware/mechanical/hand_saddle/README.md"><img src="hardware/mechanical/hand_saddle/media/saddle_hero.png" width="100%" alt="Blender Cycles render of the Amazing Hand on SO-101 wrist with updated 28x34 mm dorsal saddle, STM32G431 Rev-B2 PCB, twisted FSR cables, and 25 degree hand-eye camera bracket"></a><br/>
      <sub><b><code>28 × 34 mm</code> Amazing Hand Dorsal Saddle</b> — zero-support PETG, <code>0.000 mm³</code> interference against PCB STEP, open <code>MK1</code> 60° acoustic cone &amp; <code>SW1</code> DFU, <code>25°</code> / K1-trimmed <code>45°</code> camera brackets (<a href="hardware/mechanical/hand_saddle/README.md">STLs</a>; Amazing Hand CAD <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="hardware/mechanical/rover_cage/README.md"><img src="hardware/mechanical/rover_cage/media/cage_assembly_hero.png" width="100%" alt="Blender Cycles render of the elevated 3K carbon-fiber SO-101 rover cage on an Absima Hot Shot 1:10 buggy with dual-braced camera mast and ESP32-CAM corridor cameras"></a><br/>
      <sub><b>3K CF Elevated SO-101 Rover Cage</b> — 4-pillar triangulated truss (<code>~373 mm</code> arm elevation), 4-way SO-101 arc-slots, dual-braced rear mast collar &amp; dual <code>ESP32-CAM</code> corridor mounts (<a href="hardware/mechanical/rover_cage/README.md">6 STLs</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="hardware/mechanical/camera_mast/README.md"><img src="hardware/mechanical/camera_mast/media/mast_assembly_hero.png" width="100%" alt="Blender Cycles render of the modular 3K carbon-fiber camera mast kit with split-pinch couplers and rigid and tilt camera heads"></a><br/>
      <sub><b>Modular 3K CF Camera Mast Kit</b> — full-circumference split-pinch couplers, gusseted base, rigid <code>48.4°</code> &amp; <code>0°–60°</code> tilt heads, fit gauge &amp; cable clips (<a href="hardware/mechanical/camera_mast/README.md">8 STLs</a>)</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <a href="hardware/mechanical/fsr_fingertip_puck/README.md"><img src="hardware/mechanical/fsr_fingertip_puck/media/puck_assembly_hero.png" width="94%" alt="Blender Cycles render of the 3D-printable TPU Amazing Hand fingertip FSR400B actuator puck and slip-on strain-relief sleeve with R=7.20 mm tail channel"></a><br/>
      <sub><b>TPU Amazing Hand Fingertip <code>FSR400B</code> Actuator Puck &amp; Strain-Relief Sleeve</b> — concentric <code>Ø 4.40 mm</code> boss (<code>0.34 mm</code> margin inside <code>Ø 5.08 mm</code> active circle, eliminates bare <code>~20 g</code> dead-zone → <code>0.016 g</code> preloaded resolution), <code>R = 7.20 mm</code> flex-tail channel, PETG backing shim &amp; 2-cavity <code>Shore 00-30 / 10A</code> silicone mold, <code>0.000 mm³</code> interference (<a href="hardware/mechanical/fsr_fingertip_puck/README.md">4 zero-support STLs</a> · <a href="hardware/mechanical/fsr_fingertip_puck/media/puck_cross_section_and_print.png">Cross-Section &amp; Print Bed</a>; Amazing Hand CAD <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="hardware/mechanical/cam_arm_hyperboloid/README.md"><img src="hardware/mechanical/cam_arm_hyperboloid/media/hyper_arm_hero.png" width="100%" alt="Blender Cycles render of the 2-DOF 50 cm 3-rod ruled-hyperboloid S2000ML camera boom arm"></a><br/>
      <sub><b>2-DOF <code>50 cm</code> 3-Rod Ruled-Hyperboloid Camera Arm</b> — <code>3×</code> uncut <code>Ø 2.5 × 500 mm</code> rods (<code>174.4 N</code> / <code>9.9×</code> buckling SF), dual-supported <code>S2000ML</code> servos with <a href="hardware/cam_io/README.md">Rev C USB control</a> or direct Pi PWM, <code>0.183 mm</code> tip droop (<a href="hardware/mechanical/cam_arm_hyperboloid/README.md">8 STLs/STEPs</a> · <a href="hardware/mechanical/cam_arm_hyperboloid/media/hyper_arm_exploded_base.png">Exploded Base</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="hardware/mechanical/tpu_berries/README.md"><img src="hardware/mechanical/tpu_berries/media/tpu_berries_cutaway_and_branch.png" width="100%" alt="Blender Cycles render of simulator-exact TPU Christmas-tree raspberries showing hollow interior cutaway and compliant wishbone snap-hook clipped to a branch"></a><br/>
      <sub><b>Simulator-Exact TPU Christmas-Tree Raspberries</b> — exact 62-drupelet <code>RaspberryFruit.ts</code> shells + vented hollow core + calibrated <code>0.60 / 1.34 / 2.74 N</code> wishbone tree-branch hooks (<a href="hardware/mechanical/tpu_berries/README.md">6 CR-TPU STLs</a> · <a href="hardware/mechanical/tpu_berries/media/tpu_berries_lineup.png">6-Berry Lineup</a> · <a href="hardware/mechanical/tpu_berries/media/tpu_berries_hooks_detail.png">Hook Pips</a>)</sub>
    </td>
  </tr>
</table>

### Multiphysics Validation: Crash Dynamics, PCB FEA & Full-Wave EM / SPICE *(click animations for full-HD MP4)*

<table>
  <tr>
    <td width="50%" align="center">
      <a href="hardware/fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.mp4">
        <img src="hardware/fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.gif" width="100%" alt="Synchronized 3D SO-101 arm crash and vibrating Rev-B PCB 4-tier sensor animation">
      </a><br/>
      <sub><b>32 kHz SO-101 Arm Crash &amp; 4-Tier Sensor Response</b> — hardware <code>LSM6DSV INT1</code> latches in <b>0.45–0.94 ms</b> (<b>24–49× faster</b> than 50 Hz servo bus) with <b>0 false triggers</b> on benign berry picks (<a href="hardware/fsr_usb_stm32g431/sim/mech_crash/arm_crash_4tier_sim.mp4">MP4</a> · <a href="hardware/fsr_usb_stm32g431/sim/mech_crash/README.md">Report</a>)</sub>
    </td>
    <td width="50%" align="center">
      <a href="hardware/fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.mp4">
        <img src="hardware/fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.gif" width="100%" alt="3D Rev-B PCB healthy vs loose screw modal vibration, PdM FFT, and dynamic crash microstrain heatmap animation">
      </a><br/>
      <sub><b>PCB Structural FEA, Loose-Screw PdM &amp; Microstrain</b> — <b>21.9× FR-4 SF</b> at <code>200 g</code> dynamic crash, <b>8.3×</b> strain cut via saddle <code>USB_ANCHOR</code> zip-tie (<code>742 → 89 µε</code>), and <code>617 → 557/427 Hz</code> loose-screw FFT detection (<a href="hardware/fsr_usb_stm32g431/sim/mech_crash/pcb_modal_and_pdm_sim.mp4">MP4</a>)</sub>
    </td>
  </tr>
</table>

<p align="center">
  <a href="hardware/fsr_usb_stm32g431/sim/em_spice/README.md">
    <img src="hardware/fsr_usb_stm32g431/sim/em_spice/revb_spice_fsr_and_mic_cosim.png" width="96%" alt="ngspice-47 and Python DSP co-simulation of Rev-B2 4x FSR400B short protection, twisted-pair EMI rejection, and ZTS6216/OPAMP3 anti-aliased acoustic pipeline">
  </a>
</p>
<p align="center"><sub><b>Full-System 3D EM + <code>ngspice-47</code> + DSP Verification:</b> Rev-B2's <code>R23 1 kΩ / C21 10 nF</code> + <code>256 kSPS</code> 129-tap FIR recovers <b>62.1 dB</b> Eff. SNR (<code>+23.0 dB</code> 55 dB SPL gear-whine SINAD), <code>1 turn/cm</code> twisted FSR pairs cut servo EMI <b>-40 to -42 dB</b> (<code>0.00%</code> false alarms), <code>220 Ω</code> limiters cap dead shorts at <b>15.0 mA / 49.3 mW</b>, and unbroken <code>B.Cu</code> GND + shielded USB-C clears FCC Class B by <b>+11.4 dB</b> (<a href="hardware/fsr_usb_stm32g431/sim/em_spice/README.md">Full EM/SPICE Report</a> · <a href="hardware/fsr_usb_stm32g431/sim/em_spice/em_validation_and_pcb_fields.png">FDTD Field Maps</a> · <a href="hardware/fsr_usb_stm32g431/sim/em_spice/em_cable_antenna_and_emi.png">Cable EMI Plots</a>).</sub></p>

```mermaid
flowchart LR
  CAM["Cameras<br/>(3K CF mast + hand-eye)"] --> PILOT["LLM / Vision Pilot"]
  SENS["Rev-B2 STM32G431 Board<br/>4x FSR400B · 7.68 kHz IMU<br/>32 kHz Mic · 220R Limiters"] --> HOST["Host Telemetry & PdM<br/>fsr_hand · TIM2 1 us sync"]
  ESP["Dual ESP32-CAM<br/>FRONT/REAR AprilTags<br/>+ 150-200 ms Watchdog"] --> LOOP["Fast Grasp & E-Stop Loop<br/>< 1 ms INT1 · contact/detach"]
  HOST --> LOOP
  HOST --> PILOT
  PILOT -- "goals" --> LOOP
  LOOP --> ROBOT["SO-101 Arm + Amazing Hand<br/>+ Absima 1:10 Rover"]
  SIM["3D Browser Simulator<br/>(Three.js + Rapier)"] -. "validates pilots &<br/>sensor realism" .-> PILOT
```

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
      <sub><b>3D turbulent wind gusts</b> — calm morning → 8 m/s rolling gusts (38 cm coherent cane deflection) → elastic settle (<a href="simulator/media/wind-simulation.mp4">11.5 s MP4</a>)</sub>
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

## Project Status

| Subsystem | State | Where |
|---|---|---|
| **Camera arm · WCH Rev E** | Power prototype on hold for motor characterization and factory review. | [Power and thermal study](hardware/cam_io/rev_e/sim/thermal.md) |
| **Camera arm · STM32F072 Rev C** | KiCad checks, Gerber connectivity and firmware tests passed. Physical USB recovery, power-up and loaded motion still need testing. | [Board and renders](hardware/cam_io/README.md) · [Test plan](hardware/cam_io/BRINGUP.md) |
| **`STM32G431CBT6` Rev-B2 4-Tier PCB (MEMS-Hardened)** | Complete & verified: 0 ERC / 0 DRC, `206/206` netlist parity, **`497/497` pinout/polarity & MEMS keepout audit (`0` vias & `0` stray copper under `U3` IMU / `MK1` mic)**, `100%` unbroken `B.Cu` GND under USB, **58/58 placed CPL parts `< 0.10 mm` (`0 DNP`, incl. populated `J6` Qwiic I²C `C53055320` at `0.0001 mm`)**, `PT=0` Economic PCBA (`$53.75` JLC / `~54.2–56.1 CHF` landed for 2 pcs, safely `< CHF 61.73` VAT cliff). **Ordered — ready for Day-1 bring-up.** | [`hardware/fsr_usb_stm32g431/`](hardware/fsr_usb_stm32g431/README.md) · [`BRINGUP_AND_ORDER_CHECKLIST.md`](hardware/fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md) |
| **Bare-Metal `STM32G431` Firmware & Day-1 `bringup_check.py`** | Cross-compiled zero-SDK C11 firmware (`22.6 KB` Flash = `17.2%`, `2.9 KB` static SRAM, **`196/196` host unit tests PASS**, `< 1 ms` `INT1` crash latch, `256 → 32 kSPS` 129-tap FIR, USB CDC `POST`/`STATUS`) + turnkey Day-1 DFU flasher, self-test & kitchen-scale LUT calibrator (**`37/37` `pytest` PASS**). | [`firmware/`](hardware/fsr_usb_stm32g431/firmware/README.md) · [`bringup_check.py`](hardware/fsr_usb_stm32g431/bringup_check.py) |
| **Multiphysics EM + SPICE/DSP, `openEMS` & FEA/Crash Suites** | Analytically validated CUDA 3D FDTD, official upstream `openEMS v0.37.0` 20-port (2-end) PCB + `2 g–10 N` FSR weak-signal suite, 3D MoM/PEEC, `ngspice-47`, Q9-SRI Mindlin FEA, and 32 kHz SO-101 crash dynamics with Rev-B2 `R23/C21` AA filter applied. | [`sim/em_spice/`](hardware/fsr_usb_stm32g431/sim/em_spice/README.md) · [`sim/openems/`](hardware/fsr_usb_stm32g431/sim/openems/README.md) · [`sim/mech_crash/`](hardware/fsr_usb_stm32g431/sim/mech_crash/README.md) |
| **`28 × 34 mm` Amazing Hand Dorsal Saddle** | `4/4` watertight zero-support PETG STLs (`original` + `enhanced`, `25°` + K1-trimmed `45°` brackets), `0.000 mm³` interference against PCB STEP & `0` failed fit criteria. **Ready to print.** | [`hardware/mechanical/hand_saddle/`](hardware/mechanical/hand_saddle/README.md) |
| **TPU Amazing Hand Fingertip `FSR400B` Puck & Sleeves** | `5/5` watertight zero-support TPU/PETG STLs (standalone dome puck, paired `+X`/`-X` slip-on fingertip caps — **`3×` std + `1×` mirror** w/ `Ø 4.40 mm` boss & `R = 7.20 mm` tail relief, 2-cavity silicone mold, contoured backing shim), `14/14` pairs **`0.000 mm³`** interference. **Ready to print ([Weekend Print Guide](hardware/mechanical/WEEKEND_PRINT_GUIDE.md)).** | [`hardware/mechanical/fsr_fingertip_puck/`](hardware/mechanical/fsr_fingertip_puck/README.md) |
| **3K CF Elevated SO-101 Rover Cage** | `6/6` watertight zero-support PETG STLs (`0.0 mm²` overhang `>45°`, `0.0 mm³` across 32 assembly + 16 4-way SO-101 checks; fits `250×210` & `350×350` beds). **Ready to print.** | [`hardware/mechanical/rover_cage/`](hardware/mechanical/rover_cage/README.md) |
| **3K CF Overhead Camera Mast Kit** | `8/8` watertight zero-support PETG STLs with `0.0 mm³` interference (`48.4°` rigid + `0°–60°` tilt heads). **Ready to print.** | [`hardware/mechanical/camera_mast/`](hardware/mechanical/camera_mast/README.md) |
| **6-Page A4 AprilTag & Checkerboard Pack** | Pure-vector 6-page Portrait A4 PDF (`27/27` tags on Pages 1–5 + `9×6` `25.0 mm` calibration checkerboard on Page 6/6, all verified at 300 DPI) + multi-tag PnP guide. | [`hardware/apriltags/`](hardware/apriltags/README.md) |
| **Workbench Corridor Buggy & `ESP32-CAM` Calibration** | Absima "Hot Shot" 1:10 + dual `ESP32-CAM` (`OV2640`) end-stop architecture, turnkey [`calibrate_esp32cam.py`](hardware/corridor_buggy/calibrate_esp32cam.py) (zero-reprint `2×2`, checkerboard, quick-focal & tape-verify), standalone [`checkerboard_a4_25mm.pdf`](hardware/corridor_buggy/checkerboard_a4_25mm.pdf), `150–200 ms` watchdog, GPIO & `55T/80T` crawler motor guide. | [`hardware/corridor_buggy/`](hardware/corridor_buggy/README.md) |
| **Host Package `fsr_hand`** | 240+ offline unit tests passing (protocol, drift/stall-tolerant `ClockSync`, scale calibration, CLI). | [`hardware/host/`](hardware/host/README.md) |
| **Pure-Rust Robot Harness, `agy-openai-proxy` & Pi 3B Setup** | Unified 7-crate pure-Rust workspace (`40/40` `cargo test` PASS, `0` clippy warnings, `0` OpenSSL/libv4l deps): `< 1 ms` Rev-B2 crash E-STOP supervisor (`HTTP 423 Locked`), static `aarch64-unknown-linux-musl` Pi binary (`~4.1 MB`), warm `agy-openai-proxy` OpenAI server, and offline headless Pi 3B SD flasher + `< 10 s` deploy script. | [`robot/`](robot/README.md) · [`agy-openai-proxy`](robot/crates/agy-openai-proxy/README.md) · [`pi-setup/`](robot/pi-setup/README.md) |
| **3D Browser Harvest Simulator** | Verified integrated physics (`1,941` gate PASS, `0` hard-gate failures, `≤ 0.80 mm` moving-bin foam containment, `41/41` sensor unit tests, `0.745–0.974×` faster CPU), recording proxy, MCP server & re-shot showcase clips. | [`simulator/`](simulator/README.md) |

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

### Camera controller · Rev C

Start with the [connector guide](hardware/cam_io/media/guide.png) and [inspection checklist](hardware/cam_io/BRINGUP.md). Leave 12 V and all loads disconnected for [USB installation](hardware/cam_io/firmware/README.md#first-installation-and-recovery). After flashing, check the idle state from the repository root on Linux.

```sh
python3 hardware/cam_io/host/cam_io.py status
```

With USB alone, expect `power`, `armed`, `pan_us`, `tilt_us` and `relays` to be zero. Use the [unloaded tests](hardware/cam_io/firmware/README.md#bench-checks) before attaching the mechanism.

**Later updates from the laptop** use the [SSH installer](hardware/cam_io/firmware/README.md#unattended-updates). Park and secure the arm and release the control port first. Replace `pi@picker-pi` with the robot computer’s SSH destination.

```sh
hardware/cam_io/firmware/update-remote.sh pi@picker-pi
```

The installer checks the chip identity and flash contents, then confirms disarmed outputs. Keep the buttons accessible for first installation and recovery if the application can no longer respond.

### Build & Bring Up the Rev-B2 Hand Sensor Board

1. **Order the remaining unbought parts ([`hardware/SHOPPING_LIST.md`](hardware/SHOPPING_LIST.md)):** The `fsr_usb_stm32g431` Rev-B2 PCB is **already ordered at JLCPCB** (see [`BRINGUP_AND_ORDER_CHECKLIST.md`](hardware/fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md) for Day-1 bring-up & future reorder notes); remaining required parts are `10 × JST GH 1.25 mm 2-pin` locking cables (`NOT MX1.25`) + no-melt Dupont/mounting supplies (`~CHF 8–16`), plus optional `55T/80T` crawler motor or `TPU` / silicone upgrades.
2. **Print the mechanical kits & AprilTag PDF:** Print [`hand_saddle/`](hardware/mechanical/hand_saddle/README.md), [`fsr_fingertip_puck/`](hardware/mechanical/fsr_fingertip_puck/README.md) (TPU `85A–95A` + PETG shim/mold), [`rover_cage/`](hardware/mechanical/rover_cage/README.md), and [`camera_mast/`](hardware/mechanical/camera_mast/README.md) (`0.20 mm`, zero supports), plus print [`apriltag_sheet_a4.pdf`](hardware/apriltags/apriltag_sheet_a4.pdf) at 100% scale.
3. **Wire the four FSR400B fingertips cleanly:** Follow the [no-melt Dupont guide](hardware/SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) & [finger routing guide](hardware/docs/fsr_wiring.md) — **twist every pair `1 turn/cm`**, use a **braided shielded USB-C cable**, and **zip-tie USB-C at the saddle `USB_ANCHOR`**.
4. **Build firmware, flash via ST ROM USB-DFU (hold `SW1` while plugging USB-C, AN2606 Pattern 15) & run automated Day-1 bring-up:**

```bash
# Build bare-metal STM32G431 firmware (clang/ld.lld or TOOLCHAIN=gcc) & flash via USB-DFU:
make -C hardware/fsr_usb_stm32g431/firmware
python3 hardware/fsr_usb_stm32g431/bringup_check.py --check-dfu --flash hardware/fsr_usb_stm32g431/firmware/build/picker_revb.bin

# Run full rail/IMU/mic/FSR/I2C self-test & 60-second kitchen-scale calibration:
python3 hardware/fsr_usb_stm32g431/bringup_check.py --selftest --port /dev/ttyACM0
python3 hardware/fsr_usb_stm32g431/bringup_check.py --calibrate-scale --port /dev/ttyACM0 --out fsr_cal.json

# Install host CLI & stream/plot:
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[plot]'
source ~/.venvs/fsr/bin/activate
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger

fsr-hand stream --units kohm       # press F1..F4 in turn (or try --fake without hardware)
fsr-hand plot                      # live plot of the four fingers
```

### Calibrating the Buggy's Front & Rear `ESP32-CAM`s (No Datasheet Focal Length Needed)

You do **not** need to know your `OV2640` lens focal length beforehand — [`hardware/corridor_buggy/calibrate_esp32cam.py`](hardware/corridor_buggy/calibrate_esp32cam.py) measures each camera's real focal length (`fx`, `fy`), optical center (`cx`, `cy`), and lens distortion once from a ruler-verified flat target, then converts AprilTag pixel width directly into exact millimeter distance (`Z = f_px × tag_size_mm / tag_width_px`).

> [!TIP]
> **Already printed the 5-page `apriltag_sheet_a4.pdf`? Use Page 3 or Page 5 right now — zero extra printing needed!**
> Run `--calibrate-from-2x2` directly against your already-printed **Page 3 (FRONT `2×2`)** or **Page 5 (REAR `2×2`)** board (`16` exact coplanar corners). Printing fresh? The updated 6-page [`apriltag_sheet_a4.pdf`](hardware/apriltags/apriltag_sheet_a4.pdf) includes the `9×6` checkerboard as **Page 6/6**, or print only [`hardware/corridor_buggy/checkerboard_a4_25mm.pdf`](hardware/corridor_buggy/checkerboard_a4_25mm.pdf) at **`100% Actual Size`**.

1. **Lock resolution & focus first:** Set both `ESP32-CAM`s to your final streaming resolution (`640×480` VGA or `800×600` SVGA), focus sharply at `~1.0 m`, lock the lens ring, and verify your printed `100.0 mm` ruler bar.
2. **Calibrate Front and Rear separately (`~2 min` each):**

```bash
pip install opencv-contrib-python numpy matplotlib
cd hardware/corridor_buggy

# Option A1 (Zero reprint!): calibrate directly from already-printed Page 3 / Page 5 2x2 board (~1-2 mm accuracy):
python3 calibrate_esp32cam.py --calibrate-from-2x2 --board front \
  --source http://192.168.1.50:81/stream --out cam_front.json --bumper-offset-mm 45
python3 calibrate_esp32cam.py --calibrate-from-2x2 --board rear \
  --source http://192.168.1.51:81/stream --out cam_rear.json  --bumper-offset-mm 45

# Option A2 (Checkerboard): use Page 6 of apriltag_sheet_a4.pdf or checkerboard_a4_25mm.pdf (~1-2 mm accuracy):
python3 calibrate_esp32cam.py --calibrate \
  --source http://192.168.1.50:81/stream --out cam_front.json --bumper-offset-mm 45

# Option B (30-second starter): single tape-measured 136 mm tag at 1000 mm (~1-2 cm accuracy):
python3 calibrate_esp32cam.py --quick-focal \
  --source http://192.168.1.50/capture --known-distance-mm 1000 --tag-size-mm 136.0 --tag-id 20 --out cam_front.json
```

3. **Verify against a tape measure (`0.50 m`, `1.00 m`, `1.50 m`) & check bumper clearance:**

```bash
python3 calibrate_esp32cam.py --verify-tag \
  --calib cam_front.json --source http://192.168.1.50:81/stream --known-distance-mm 1000
```

Confirm reported `Z` agrees within `±5–10 mm` and `Z_bumper = Z - d_bumper_mm` leaves clean margin before the clamped end-chocks. See the full **[Front & Rear `ESP32-CAM` Distance Calibration Guide](hardware/corridor_buggy/README.md#gotcha-4--2-minute-opencv-checkerboard-calibration)** (4 golden rules, capture tips, RMS targets, and troubleshooting table) · **[Standalone Checkerboard PDF](hardware/corridor_buggy/checkerboard_a4_25mm.pdf)** · **[Calibration Script](hardware/corridor_buggy/calibrate_esp32cam.py)**.

---

## Repository Map

| Path | What's Inside |
|---|---|
| [`hardware/`](hardware/README.md) | Hardware landing page, 4-tier architecture overview, visual gallery & quick start |
| [`hardware/cam_io/`](hardware/cam_io/README.md) | **Rev C camera controller** · [Renders and wiring](hardware/cam_io/media/README.md) · [PCB and order files](hardware/cam_io/design/README.md) · [USB firmware and Python control](hardware/cam_io/firmware/README.md) · [Verification](hardware/cam_io/README.md#what-the-checks-establish) |
| [`hardware/SHOPPING_LIST.md`](hardware/SHOPPING_LIST.md) | Remaining unbought parts (`JST GH 1.25 mm` cables, no-melt supplies, optional upgrades) & zero-heat FSR400B wiring guide *(Rev-B2 PCB ordered)* |
| [`hardware/fsr_usb_stm32g431/`](hardware/fsr_usb_stm32g431/README.md) | **Rev-B2 `STM32G431CBT6` 4-Tier Sensor PCB (MEMS-Hardened):** |
| └ [`BRINGUP_AND_ORDER_CHECKLIST.md`](hardware/fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md) | One-stop JLCPCB order remarks (`J5` + `MK1`), 6-point preview, pre-power multimeter check & Day-1 bring-up guide |
| └ [`bringup_check.py`](hardware/fsr_usb_stm32g431/bringup_check.py) | Turnkey Day-1 USB-DFU flasher, rail/sensor self-test & kitchen-scale monotone LUT calibrator (`37/37` `pytest` tests) |
| └ [`hardware/`](hardware/fsr_usb_stm32g431/hardware/) | KiCad 10 schematic/PCB, local libraries, generators, [`verify_pinouts_and_polarity.py`](hardware/fsr_usb_stm32g431/hardware/scripts/verify_pinouts_and_polarity.py) (`497/497`) & JLCPCB [`production/`](hardware/fsr_usb_stm32g431/hardware/production/) |
| └ [`firmware/`](hardware/fsr_usb_stm32g431/firmware/README.md) | Zero-SDK bare-metal `STM32G431CBT6` 4-tier firmware (`22.6 KB` Flash, `196/196` host tests, [`board_pins.h`](hardware/fsr_usb_stm32g431/firmware/board_pins.h)) |
| └ [`media/`](hardware/fsr_usb_stm32g431/media/) | High-level annotated component guide (`top_annotated.png`), 3D, top, bottom, filled-copper, schematic & board-map renders |
| └ [`sim/em_spice/`](hardware/fsr_usb_stm32g431/sim/em_spice/README.md) | CUDA 3D FDTD solver, 3D MoM/PEEC cable EMI, 5 runnable `ngspice-47` `.cir` netlists, DSP pipeline & plots |
| └ [`sim/openems/`](hardware/fsr_usb_stm32g431/sim/openems/README.md) | Official `openEMS v0.37.0` 20-port (2-end) PCB S-params (`.s20p`), 3D helical cable harness, `2 g–10 N` FSR400B weak-signal & mic `ngspice-47` co-sim |
| └ [`sim/mech_crash/`](hardware/fsr_usb_stm32g431/sim/mech_crash/README.md) | Q9-SRI Mindlin PCB/saddle FEA, 32 kHz SO-101 arm crash & PdM solvers, static plots & synchronized `.mp4`/`.gif` animations |
| [`hardware/mechanical/`](hardware/mechanical/README.md) | **3D-Printable Zero-Support PETG / TPU CAD Kits (`23/23` Verified STLs):** |
| └ [`WEEKEND_PRINT_GUIDE.md`](hardware/mechanical/WEEKEND_PRINT_GUIDE.md) | One-stop drag-and-drop weekend print queue (`3×` std + `1×` mirror TPU sleeves, PETG slicer profiles, bed-fit & filament/time totals) |
| └ [`hand_saddle/`](hardware/mechanical/hand_saddle/README.md) | `28 × 34 mm` Amazing Hand dorsal saddle (`original` & `enhanced`), `25°` / K1-trimmed `45°` camera brackets, STLs/STEP, fit report & renders |
| └ [`fsr_fingertip_puck/`](hardware/mechanical/fsr_fingertip_puck/README.md) | TPU Amazing Hand `FSR400B` actuator puck, paired `+X`/`-X` `R = 7.20 mm` tail-relief fingertip sleeves (`3×` std + `1×` mirror), 2-cavity silicone mold & backing shim (`5` STLs/STEP, Cycles renders) |
| └ [`rover_cage/`](hardware/mechanical/rover_cage/README.md) | `14 × 12 mm` 3K CF elevated SO-101 rover cage (`~373 mm` height) for Absima Hot Shot, 6 STLs/STEP & renders |
| └ [`camera_mast/`](hardware/mechanical/camera_mast/README.md) | Modular `14 × 12 mm` 3K CF overhead camera mast (`48.4°` rigid & `0°–60°` tilt heads), 8 STLs/STEP & renders |
| [`hardware/apriltags/`](hardware/apriltags/README.md) | Print-once 6-page A4 AprilTag + checkerboard PDF ([`apriltag_sheet_a4.pdf`](hardware/apriltags/apriltag_sheet_a4.pdf)), previews, pole-camera POV study & PnP guide |
| [`hardware/corridor_buggy/`](hardware/corridor_buggy/README.md) | Absima "Hot Shot" 1:10 workbench-corridor rover guide: dual `ESP32-CAM` (`OV2640`) end-stops, [`calibrate_esp32cam.py`](hardware/corridor_buggy/calibrate_esp32cam.py), [`checkerboard_a4_25mm.pdf`](hardware/corridor_buggy/checkerboard_a4_25mm.pdf), `150–200 ms` watchdog, crawler motor swap & safety |
| [`hardware/host/`](hardware/host/README.md) | Shared `fsr_hand` Python package, `fsr-hand` CLI, udev rule (`70-fsr-hand.rules`), and 240+ offline tests |
| [`hardware/docs/`](hardware/docs/README.md) | Engineering decisions ([`decisions.md`](hardware/docs/decisions.md)), FSR wiring guide ([`fsr_wiring.md`](hardware/docs/fsr_wiring.md)), and FSR force-curve figures |
| [`hardware/THIRD_PARTY.md`](hardware/THIRD_PARTY.md) | Third-party KiCad library, CAD & test-vector licence inventory |
| [`robot/`](robot/README.md) | **Pure-Rust Robot Harness Workspace, Local `agy` Proxy & Raspberry Pi 3B Setup:** |
| └ [`crates/`](robot/crates/) | `picker-core`, `picker-pcb`, `picker-safety` (`< 1 ms` E-STOP), `picker-cam` (V4L2 + ESP32 MJPEG), `picker-servos` (`STS3215` + `SCS0009`), and `picker-server` (HTTP/MJPEG + OpenAI closed-loop runner) |
| └ [`crates/agy-openai-proxy/`](robot/crates/agy-openai-proxy/README.md) | OpenAI-compatible HTTP proxy for the local `agy` CLI (`stream-json` warm pool, `/dev/shm` RAII frames, `--sandbox`) |
| └ [`pi-setup/`](robot/pi-setup/README.md) | Headless Pi 3B V1.2 SD flasher/provisioner (`flash_and_provision_pi.sh`), static musl cross-deploy (`build_and_deploy_pi.sh`), udev rules & systemd units |
| [`simulator/`](simulator/README.md) | **Browser-Based Three.js + Rapier Raspberry Harvest Simulator:** |
| └ [`src/`](simulator/src/) | Core engine: procedural farm field, flexible canes, viscoelastic berries, wind, SO-101 + Amazing Hand, rover & quadruped |
| └ [`proxy/`](simulator/proxy/README.md) | Recording proxy, hardware-realistic sensor profiles (`--sensor-profile realistic`), CLI & MCP server |
| └ [`neural-server/`](simulator/neural-server/README.md) | Optional Python sim-to-real neural camera filter service |
| └ [`media/`](simulator/media/) | True-1.00× 30 fps showcase MP4s, inline animated GIFs, and poster JPGs |
| └ [`tests/`](simulator/tests/) | Physics penetration audits, sensor-leak tests, and [`record_showcase.mjs`](simulator/tests/record_showcase.mjs) recorder |
| └ [`public/`](simulator/public/) & [`server/`](simulator/server/) | Robot CAD meshes (SO-101 & Amazing Hand), trace fixtures, and local Vite bridge plugin |
| └ [`licenses/`](simulator/licenses/README.md) | Upstream CAD model credits and Apache-2.0 / CC BY 4.0 licences |

---

## Licence

The picker project is released under the [MIT licence](LICENSE). Third-party files retain their upstream licences: KiCad library files in `hardware/fsr_usb_stm32g431/hardware/lib/` stay under CC BY-SA 4.0, and mount files/renders derived from the Amazing Hand CAD carry Pollen Robotics' CC BY 4.0 attribution. See [hardware/THIRD_PARTY.md](hardware/THIRD_PARTY.md) and [simulator/licenses/README.md](simulator/licenses/README.md) for the full inventory.
