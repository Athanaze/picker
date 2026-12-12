# Camera arm USB controller · Rev A

A 98 × 90 mm, two-layer controller for the [camera arm](../mechanical/cam_arm_hyperboloid/README.md). The central computer sends pan, tilt and lighting commands over one USB cable. The board generates both servo waveforms, reads eight optional limit switches and shuts down commands if the host stops responding.

**Prototype status** · Design and simulation checks complete. No PCB has been purchased, assembled, flashed or tested on a bench. **Connect the barrel plug with the adapter switched off.** Read the [first-article checklist](BRINGUP.md) before ordering.

[Download the three-file JLCPCB kit](design/production/cam_io_A_JLCPCB.zip) · [Order and test](BRINGUP.md) · [Schematic PDF](design/production/schematic.pdf) · [KiCad project](design) · [STEP](design/production/cam_io.step) · [Firmware and USB recovery](firmware/README.md) · [Host control](host/cam_io.py)

[![Annotated top view of the camera controller with numbered ports and both pin orders](media/guide.png)](media/guide.png)

[Assembled view](media/assembled.png) · [Front](media/top.png) · [Back](media/back.png) · [Placement references](media/references.png)

## What plugs in

| Port | Connection | How to use it |
|---|---|---|
| J1 | USB-C data and logic power | USB alone powers the controller for programming, status and switch tests. It cannot run the servos or relays. |
| J2 | 12 V centre positive, 5.5 × 2.1 mm target | The photographed adapter is 12 V, 5 A, 60 W. Confirm plug size against the [SO-101 style jack](https://docs.waveshare.com/Bus_Servo_Adapter_A). No hot plugging. |
| J3, J4 | Two green screw terminals | Each supplies switched positive 12 V and common ground. Normally open. Limit each to 0.5 A resistive DC. Check lighting inrush. No mains, dry-contact use or separate supply. |
| J5, J6 | Red S2000ML servos, pan and tilt | Each has a separate nominal 6.0 V regulator and 50 Hz PWM. From top to bottom in the guide, the pins are ground, +6 V and signal. |
| J7–J14 | S1–S8 limit modules | From top to bottom, the pins are 3.3 V through 220 Ω, ground and signal. Use ground and signal only for a passive contact. Unused ports can stay empty. |

**The servo and limit headers have different power pin orders.** The limit ports use unkeyed 2.54 mm pins with 11 mm spacing between ports. Reported continuity on the photographed sample is consistent with a changeover switch. **White is common (S), black normally closed (G), red normally open (V if used)**. Start with black and white alone and the red lead insulated. Follow the [contact checks](BRINGUP.md#measured-switch-cable) before using all three wires. Plug fit and powered module behaviour remain unverified. The [wiring notes](sourcing/README.md#connector-and-harness-checks) cover adapter options.

## USB recovery and control

U1 is an [STM32F072C8T6](https://www.st.com/en/microcontrollers-microprocessors/stm32f072c8.html) in LQFP48, JLCPCB C80488. The catalog snapshot lists it at $2.756 per unit. It combines hardware PWM, USB FS and a [factory DFU loader](https://www.st.com/resource/en/application_note/an2606-stm32microcontroller-system-memory-boot-mode-stmicroelectronics.pdf#page=114). There is no external programmer, USB bridge, application bootloader or crystal to install.

With **only USB connected**, isolate this board from other STM32 DFU devices. Hold BOOT, tap RESET and release BOOT. Use the [USB installation guide](firmware/README.md#first-installation-and-recovery) and [prebuilt image](firmware/release/cam_io.bin). The same sequence re-enters ROM after a broken application flash, assuming intact hardware and factory option bytes. The installer checks the flash map and verifies readback. It leaves option bytes alone.

The [Linux Python API and CLI](firmware/README.md#central-computer) control both axes and both relays in one command. Switch masks configure which channels are installed, their polarity and which trigger a stop. On a selected trip, loss of host communication, loss of either monitored supply or a 350 ms command timeout, both PWM outputs and both relay commands turn off. Reconfiguration and re-arming are explicit. The servo rails remain live while J2 is powered. These controls cannot guarantee a mechanical stop.

## Power limits to verify

The design uses independent 3 A [TPS54302](https://www.ti.com/product/TPS54302) converters. The 3 A figure is a component rating. For the pictured adapter, use these provisional combined limits until the actual arm has been measured.

| Operating condition | Per servo | Total input ceiling |
|---|---:|---:|
| Initial sustained test target | 1.5 A average | 3.75 A continuous |
| Both 0.5 A outputs in use | 2.5 A brief peak | 5 A peak |
| Both outputs off | 3 A brief peak | 5 A peak |

Worst-case budget calculations give **5.44 A at the jack** if both servos pull 3 A while both lights draw 0.5 A. The S2000ML stall current and energy returned under braking were not established. No dedicated braking clamp is fitted. Verify loaded travel, rail overshoot and temperature before prolonged operation.

## Order and cost

Unpack [the kit](design/production/cam_io_A_JLCPCB.zip) once. It contains the [fabrication ZIP](design/production/cam_io_A_gerbers.zip), [BOM](design/production/bom_jlcpcb.csv) and [placement CSV](design/production/cpl_jlcpcb.csv). The files specify **132 installed parts** on top, including all through-hole connectors and both relays. There are no optional unpopulated components. The MCU still needs its first USB flash.

All 35 exact codes were available for JLCPCB Economic assembly in the 12 December 2026 [catalog check](sourcing/budget.md). Estimated parts and assembly are **$63.26 for two** or **$88.21 for five**. Allow another $12.28 per batch if the through-hole feeder fees apply. Add bare boards, freight, taxes and any services selected at checkout. The quoted stock is a snapshot. Before payment confirm all 132 placements, existing tooling holes and soldering of the four short USB shell tabs in the 1.6 mm board. See the [factory review](sourcing/README.md).

## What the checks establish

| Check | Result and boundary |
|---|---|
| [KiCad ERC](design/erc.txt) and [DRC](design/drc.txt) | Zero violations, unconnected pads or schematic mismatches on the saved design. A clean rebuild produced the same PCB hash. |
| [Parts and placement](sourcing/README.md) | 375 schematic pin assignments and 132 component placements checked against explicit expectations and supplier pad geometry. The assembler still needs to confirm its own rotations. |
| [Fabrication artwork](design/production/artwork-audit.txt) | Reopened the archive and reconstructed 98 nets from copper and drill files, including unused pads. Zero opens or shorts. Seven plated slots and nine non-plated holes. |
| [STEP fit](design/production/fit.txt) | No intersections between component models. Actual cable fit and housing tolerances need inspection. |
| [Power, signals and thermal estimates](sim/power/README.md) | Two TI model instances in ngspice stayed within 5.748–6.330 V at the board during nominal and low-input stress pulses. The [high-input case](sim/power/extra/README.md) completed after changing solver settings. The TI cold-start case still did not converge. A low-impedance hot-plug model exceeded Q1’s pulse rating. The [adapter ramp sweep](sim/power/README.md#adapter-rise-time) also shows why cold startup needs a bench capture. |
| [DC copper](sim/power/copper.json) | At 4.70 A modeled input, the fine grid gave 27 and 35 mV drop to the two converters. External cables and component losses are additional. |
| [USB field solver](sim/fields/results.md) | About 92 Ω at the centre of the longest parallel region. Some short escapes exceed 120 Ω locally. This is a 2-D field estimate. USB interoperability needs a real host and cable. |
| [3-D openEMS and ngspice](sim/harness/results.md) | Four harness geometries and 32 passive-switch cases. Twisting signal and return reduced coupling in the modeled geometry. Actual wired modules, common-ground noise and emissions need measurement. |
| [Firmware tests](firmware/README.md#build-and-verification) | Host integration, all 256 polarity masks, fault handling, binary checks and Cortex-M0 execution with modeled peripherals passed. Physical DFU and motion have not been tested. |

See [design details and reproduction](design/README.md) for the generation scripts, verification commands and model assumptions. The previous hand board supplied design conventions. Its operation is still unverified and was not used as experimental evidence.
