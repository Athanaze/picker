# Camera arm USB controller · Rev C

**[Camera Rev E · power review and renders](rev_e/README.md)** · [12 V budget](rev_e/sim/README.md) · [Temperature study](rev_e/sim/thermal.md) · [Ranked costs](rev_e/sourcing/budget.md)

**Hold fabrication for the two red S2000ML servos.** Rev C and D supply 6 V. Rev E uses separate 6.99 V converters and buffered PWM. Simultaneous peak current, braking voltage and temperature still need measurement before any full-torque claim. The 12 V adapter is rated for 5 A total.

**[Rev D cost prototype and renders](rev_d/README.md)** · [Ranked costs](rev_d/sourcing/budget.md) · [WCH programming](rev_d/update/README.md)

The newer design saves an estimated $6.84 for two assembled boards. JLCPCB still needs to confirm soldering of the shorter USB shell stakes. The STM32 files, renders and instructions below apply only to Rev C.

The [50 cm camera arm](../mechanical/cam_arm_hyperboloid/README.md) has two red S2000ML servos. This 98 × 96 mm board lets a Linux computer control pan, tilt and two lights over USB-C. The STM32F072 generates the servo pulses and monitors up to eight end switches.

[**Full render gallery**](media/README.md) · [Wiring](#what-plugs-in) · [USB setup](firmware/README.md) · [Ordering](#order-and-cost) · [Bench checklist](BRINGUP.md) · [Verification](#what-the-checks-establish)

| USB-C and recovery buttons | Barrel jack and lighting terminals |
|:---:|:---:|
| [![Component side from the USB-C edge with BOOT and RESET in front](media/assembled.png)](media/assembled.png) | [![Opposite edge showing the DC jack, green terminals and blue relays](media/ports.png)](media/ports.png) |

**Rev C is ready for prototype review.** The [redesign](design/README.md#why-rev-c-changed) clears all 134 component bodies from the board edge and reduces the modeled peak regulator temperature by about 23 °C in open air. Allow 6 mm of extra space at the power connector edge. For [30 °C air at the board](sim/thermal/board-cooling.md), mount it on insulating spacers with open airflow across both faces. Blocking cooling on both sides can put the regulators above their recommended limit at 1.5 A per servo with both lights on.

The renders show the proposed assembly. Confirm [factory setup](sourcing/README.md) before payment and use the [first-board checklist](BRINGUP.md) before connecting any servo. **Insulate the exposed Q1 tab. It carries fused input voltage. Turn the adapter off before inserting or removing the barrel plug.**

| I want to… | Start here |
|---|---|
| Inspect the circuit or mount the board | [Schematic PDF](design/production/schematic.pdf) · [KiCad project](design/README.md) · [3D STEP](design/production/cam_io.step) · [Mounting dimensions](design/README.md#mechanical-interface) · [A4 template](media/mounting.svg) |
| Review the JLCPCB order | [Download assembly kit](https://raw.githubusercontent.com/Athanaze/picker/main/hardware/cam_io/design/production/cam_io_C_JLCPCB.zip) · [Placement map](media/references.png) · [Estimated cost](sourcing/budget.md) · [Factory checklist](sourcing/README.md) |
| Connect a switch | [Two-wire diagram](media/switch.svg) · [Measured wire pairs](BRINGUP.md#measured-switch-cable) · [Test the stop response](firmware/README.md#bench-checks) |
| Flash and control the board | [Remote updates](firmware/README.md#unattended-updates) · [USB recovery](firmware/README.md#first-installation-and-recovery) · [Firmware image](firmware/release/cam_io.bin) · [Python client](host/cam_io.py) · [Command reference](firmware/README.md#wire-protocol-cam1) |

## What plugs in

Read the pin orders **from the component side, with USB-C at the bottom**. Open the drawing for the full-resolution view.

[![Connector guide with the eight switches at left, both servos at right, power at top and USB-C below](media/guide.png)](media/guide.png)

| Port | Connection | How to use it |
|---|---|---|
| J1 | Vertical USB-C data and logic power | Insert the plug from above and secure the cable to the frame. USB alone powers the controller for programming, status and switch tests. It cannot run the servos or relays. |
| J2 | 12 V centre positive, 5.5 × 2.1 mm target | The photographed adapter is 12 V, 5 A, 60 W. Confirm plug size against the [SO-101 style jack](https://docs.waveshare.com/Bus_Servo_Adapter_A). No hot plugging. |
| J3, J4 | Two green screw terminals | **Left terminal GND, right terminal switched +12 V** on each block. Normally open. Limit each to 0.5 A resistive DC. Check lighting inrush. No mains, dry-contact use or separate supply. |
| J5, J6 | Pan at the base (J5), tilt at the yoke (J6) | Each has a separate nominal 6.0 V regulator and 50 Hz PWM. From top to bottom in the guide, the pins are ground, +6 V and signal. |
| J7–J14 | S1–S8 limit modules | From top to bottom, the pins are 3.3 V through 220 Ω, ground and signal. Use ground and signal only for a passive contact. Unused ports can stay empty. |

**The servo and switch headers have different power pin orders.** Rev C provides both power and PWM to each servo. Keep an external UBEC and direct Pi PWM disconnected from these leads. The [legacy Pi wiring](../mechanical/cam_arm_hyperboloid/README.md#7-servo-wiring) is a separate configuration.

### First switch on J7

On the [measured sample](BRINGUP.md#measured-switch-cable), the white and black wires have continuity when the switch is released. Connect **white to signal** and **black to ground**. Insulate the red wire separately. With just S1 installed, the USB monitor should show `closed=1` at rest and `closed=0` when pressed or unplugged. Repeat the continuity check on other cables before wiring. The headers are unkeyed, with 2.54 mm pin pitch and 11 mm between ports. [Check plug fit](sourcing/README.md#connector-and-harness-checks) before insertion.

[![Two-wire S1 connection with black on G, white on S, V unused and red isolated](media/switch.svg)](media/switch.svg)

## USB recovery and control

U1 is an [STM32F072C8T6](https://www.st.com/en/microcontrollers-microprocessors/stm32f072c8.html) in LQFP48, JLCPCB C80488. The catalog snapshot lists it at $2.756 per unit. It combines hardware PWM, USB FS and a [factory DFU loader](https://www.st.com/resource/en/application_note/an2606-stm32microcontroller-system-memory-boot-mode-stmicroelectronics.pdf#page=114). There is no external programmer, USB bridge, application bootloader or crystal to install.

**Routine firmware updates need no button presses.** The robot computer can use USB-C for both programming and control. Park and support the arm, close the control client and keep USB power stable. Use one of the following commands from a repository checkout.

| Where you are | Command from the repository root |
|---|---|
| Laptop with SSH to the robot | `hardware/cam_io/firmware/update-remote.sh pi@picker-pi` |
| Linux host connected to J1 | `python3 hardware/cam_io/firmware/flash.py --update` |

The [update procedure](firmware/README.md#unattended-updates) checks the controller’s silicon ID, verifies the programmed pages, restarts the application and confirms all commands are off. The 6 V rails stay live if J2 has power.

**First installation and recovery** use the buttons. On a blank board or the older 1.00 firmware, hold BOOT while connecting **USB only**, release it and follow the [first installation guide](firmware/README.md#first-installation-and-recovery). If already connected, hold BOOT, tap RESET and release BOOT. Keep both buttons accessible in case damaged firmware can no longer accept USB commands. See [interrupted updates](firmware/README.md#interrupted-updates) before cycling power.

After installing the firmware, run the following from `hardware/cam_io/` with only USB and the tested S1 contact connected. Exit `watch` with Ctrl+C before starting any other client.

```sh
python3 host/cam_io.py status
python3 host/cam_io.py watch
```

The [Linux Python API and CLI](firmware/README.md#central-computer) control both axes and both relays in one command. The CLI defaults to **no switch trips**. For the measured S1 alone, use `--enabled 0x01 --nc 0x01 --trip 0x01` in the [powered, unloaded test](firmware/README.md#bench-checks). On a selected trip, loss of host communication, loss of either monitored supply or a 350 ms command timeout, both PWM outputs and both relay commands turn off. Reconfiguration and re-arming are explicit. The servo rails remain live while J2 is powered. These controls cannot guarantee a mechanical stop.

## Power limits to verify

**Use the four-layer PCB as the first heat spreader.** Copper covers [96.3% of the usable underside](sim/thermal/board-cooling.md#what-the-board-already-does) and 98.5% below each converter. Leave the rear solder mask intact and the space beneath the board open. An ideal continuous rear sheet changes the modeled peak by less than 1 °C. Start without the [optional 51 g aluminium plate](cooling/README.md).

At **30 °C local air**, each servo draws 1.5 A continuously in this test and each light draws 0.5 A. The component loss model gives **103–105 °C** inside the hotter regulator with both faces open and **127–130 °C** with both faces restricted. The [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4) recommended junction limit is 125 °C.

[![Cooling options and estimated regulator junction temperatures at 30 °C](sim/thermal/cooling-30.svg)](sim/thermal/board-cooling.md)

**There is no verified continuous servo current rating yet.** At the high output voltage tolerance and 90% conversion efficiency, even the open board reaches an estimated **126.5–129.6 °C**. At nominal voltage and the same efficiency, the estimate is **123–126 °C**. Doubling the assumed surface heat transfer reduces the equal-pin estimate to **111 °C**. Check actual losses and temperatures with the final mounting and cable routing. See the [30 °C load and mounting tables](sim/thermal/temperatures-30.md) and [40 °C stress-test heat maps](sim/thermal/README.md).

| Test | Start here | What to verify |
|---|---|---|
| First power-up | No servos or accessories, then 0.25 A and 0.50 A dummy loads per channel at room temperature | Check the [scope and temperature checklist](BRINGUP.md#2-controlled-12-v-tests) before increasing either load. |
| Sustained use | Measure RMS current, conversion efficiency, braking and local temperature | At 1 A per servo with accessories and both faces open to 30 °C air, the hotter converter is estimated at 76 °C or 94 °C at 90% efficiency. Check the relays and 3.3 V regulator too. F1 allows 3.75 A at 25 °C local air and 3 A at 70 °C. |
| Peaks | Keep the total input below 5 A, including accessories | The [electrical stress tests](sim/power/README.md#loading-to-test) establish no safe peak duration. A 3 A demand on each servo with both lights on can require over 5.5 A at the jack. |

The S2000ML stall current and braking energy are unknown. There is no dedicated braking clamp. Measure both rails during cold startup, load changes and braking. A [ripple sweep](sim/power/README.md#c20-ripple-sensitivity) found short intervals above C20's continuous current rating. Keep loaded motion on hold until the hardware checks pass.

## Order and cost

Use the matched Rev C files. Compare the [package hashes](design/production/artwork-audit.txt). Unpack [**cam_io_C_JLCPCB.zip**](design/production/cam_io_C_JLCPCB.zip) once. The five files include the marked drill image and the note for JLCPCB. The assembled MCU needs a first flash over USB.

| File in the kit | Where to use it |
|---|---|
| [`cam_io_C_gerbers.zip`](design/production/cam_io_C_gerbers.zip) | Upload intact for fabrication. Check 98 × 96 mm, four layers, 1.6 mm FR-4, **JLC04161H-7628** without controlled impedance, lead-free OSP, plugged vias and plated USB slots. |
| [`bom_jlcpcb.csv`](design/production/bom_jlcpcb.csv) | Match all 36 part codes in Economic PCBA, including the relays and connectors. |
| [`cpl_jlcpcb.csv`](design/production/cpl_jlcpcb.csv) | Check all 134 top-side placements against the [reference map](media/references.png). Expect 115 surface-mount and 19 through-hole parts plus four USB shell joints. |
| [`plugged-vias.png`](sourcing/plugged-vias.png) | Attach separately for fabrication review. Only the 299 red vias should be plugged. |
| [`order-note.txt`](sourcing/order-note.txt) | Paste the plugging instructions and use the checklist to review the quote. |

| Component side · compare with the placement preview | Underside · check labels and through-hole joints |
|:---:|:---:|
| [![Component-side render showing U1 and the two regulator sections](media/top.png)](media/top.png) | [![KiCad underside view with printed connector and programming instructions](media/back.png)](media/back.png) |

All 36 part codes were in stock for both quantities in the [13 December 2026 catalogue check](sourcing/budget.md). The [manufacturing estimate](sourcing/README.md#what-the-budget-covers) includes five lead-free PCBs, all 134 parts per assembled board, assembly and placement confirmation. Freight, taxes and coupons are separate.

| Assembled boards | Manufacturing total | Per assembled board |
|---|---:|---:|
| 2 | USD 64.26 | USD 32.13 |
| 5 | USD 94.58 | USD 18.92 |

**Swiss prototype order** — Two assemblies cost an estimated **USD 64.26** before freight. A USD 9 invoice discount and USD 13.12 freight would give USD 68.38, approximately **CHF 59.71**. At the sample exchange rate only USD 0.33 remains under the CHF 60 planning target. Freight is a weight-based example. Verify the [actual invoice, exchange rate and shipping](sourcing/switzerland.md) before payment.

Confirm the stack and lead-free OSP finish are offered together with Economic assembly. Check all 134 placements, the three tooling holes, both staggered F2/F3 lead patterns, J1 locator holes and factory soldering of the four 2.30 mm USB shell stakes. The [factory checklist](sourcing/README.md) covers the changes and remaining checks.

## What the checks establish

[![Front and back copper plotted from the fabrication archive, viewed through the component side](media/copper.png)](media/copper.png)

[![Inner ground planes and thermal spoke examples from the Gerber files](media/planes.png)](media/planes.png)

All four copper layers use the **same component-side orientation**. Orange traces carry 12 V and the switched outputs. Green traces carry the two 6 V rails. The [artwork audit](design/production/artwork-audit.txt) independently checks all four copper plots, drilled positions, legend, mask, paste, inner connections and USB routing.

| [USB differential pair](sim/fields/results.md) | [Servo and switch harnesses](sim/harness/results.md) |
|:---:|:---:|
| [![USB electric potential and differential impedance along the routed traces](sim/fields/section.png)](sim/fields/section.png) | [![Modelled coupling for four different servo and switch cable layouts](sim/harness/pickup.png)](sim/harness/pickup.png) |
| 90.0 Ω mean on the longest 4 mm parallel run. | Twisting the switch pair reduced pickup in the model. |

| Check | Result and boundary |
|---|---|
| [KiCad ERC](design/erc.txt) and [DRC](design/drc.txt) | All KiCad checks enabled. Zero errors, warnings, unconnected pads, exclusions or schematic mismatches. A clean rebuild produced the same PCB hash. |
| [Parts and placement](sourcing/README.md) | 374 schematic pin assignments and 134 component placements checked against explicit expectations and supplier pad geometry. The assembler still needs to confirm its own rotations. |
| [Fabrication artwork](design/production/artwork-audit.txt) | Reopened the archive and reconstructed 99 nets from copper and drill files, including unused pads. Zero opens or shorts. Seven plated slots and nine non-plated holes. Both J1 orientations traced through the copper to the MCU. |
| [STEP fit](design/production/fit.txt) | 134 placements matched with no intersections. Minimum body-to-edge clearance 2.690 mm. Nominal straight barrel plug, terminal wire and screwdriver paths clear. Check the actual adapter and enclosure. |
| [Heat map and loss model](sim/thermal/README.md) | [63 solves at 30 °C](sim/thermal/board-cooling.md), including 10 grid refinements, plus the original 36 cases and two grid checks. Several cases exceed the recommended junction temperature. |
| [Power and signals](sim/power/README.md) | The two TI models reached 5.359–6.284 V at the servo ends across the completed load tests. The [high-input case](sim/power/extra/README.md) required alternate solver settings. The [simultaneous cold start](sim/power/cold_pair/README.md) with two 12 Ω loads gave 6.039 V mean on both outputs over the final 0.5 ms. Three exact-endpoint readings were unavailable. Confirm with the actual adapter and servos. The live-insertion model drew up to 89 A. The [adapter ramp sweep](sim/power/README.md#adapter-rise-time) also shows why cold startup needs a bench capture. |
| [Hot relay restart](sim/power/relay_pickup/README.md) | Eight supply, contact and load cases. Low input voltage, high contact resistance and a warm winding can prevent the second output switching on. Test after heat soak with the [bench helper](sim/power/relay_pickup/README.md#run-both-restart-sequences). |
| [DC copper](sim/power/copper.json) | At 4.70 A modeled input, the fine grid gave 23 and 31 mV drop to the two converters. External cables and component losses are additional. |
| [USB field solver](sim/fields/results.md) | 90.45 Ω on the fine mesh at the centre. Shorter sections reach 107.6 Ω locally. Maximum estimated skew about 32 ps. This 2-D model needs follow-up with a real host, a data cable, both orientations and full firmware transfers. |
| [3-D openEMS and ngspice](sim/harness/results.md) | Four harness geometries and 32 passive-switch cases. Twisting signal and return reduced coupling in the modeled geometry. Actual wired modules, common-ground noise and emissions need measurement. |
| [Firmware tests](firmware/README.md#build-and-verification) | Host integration, all 256 polarity masks, fault handling, binary checks, simulated USB updates and Cortex-M0 execution with modeled peripherals passed. Physical DFU transfers, recovery and motion still need testing. |

See [design details and reproduction](design/README.md) for the generation scripts, verification commands and model assumptions. The previous hand board supplied design conventions. Its operation is still unverified and was not used as experimental evidence.
