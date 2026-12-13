# Camera arm controller · Rev C render gallery

[Board guide](../README.md) · [Wiring](#connector-guide) · [Switch cable](#two-wire-limit-switch) · [Assembly map](#assembly-map) · [Copper](#copper-layers) · [Simulation plots](#simulation-plots) · [STEP model](../design/production/cam_io.step)

The four board views come from the [KiCad layout](../design/cam_io.kicad_pcb). These are CAD renders of the proposed assembly. Select any image for the full-size file.

## USB and programming edge

The vertical GCT USB-C socket at the front takes its plug from above. It supplies logic power and data. The raised black component beside the blue relays is Q1. Its metal tab is electrically live when 12 V is connected. Keep the tab insulated. BOOT and RESET sit beside it for [first installation and recovery](../firmware/README.md#first-installation-and-recovery). [Routine updates](../firmware/README.md#unattended-updates) use only the USB connection.

[![Controller viewed from J1, with BOOT and RESET in the foreground](assembled.png)](assembled.png)

## Power and relay edge

Viewed from the opposite side, J2 is the black 12 V jack. The two green screw terminals face the cable entry side. Leave clearance above both blocks for a screwdriver. Read polarity from the [connector guide](#connector-guide) below.

[![Controller rotated to show the barrel opening and wire entries on both terminal blocks](ports.png)](ports.png)

## Front and back

The underside view flips the board left to right. USB-C stays at the bottom. Compare the mounting holes with the [offset mounting pattern](../design/README.md#mechanical-interface).

| Component side | Solder side |
|:---:|:---:|
| [![Top view with switches on the left and servo headers on the right](top.png)](top.png) | [![Underside with wiring legend, through-hole pads and USB recovery instructions](back.png)](back.png) |

## Mounting template

Use the [A4 drawing at actual size](mounting.svg) to check the extension at the power connector edge and the four M3 fixing points. Verify the printed 100 mm line and both outline dimensions. The dashed line marks the old edge.

## Connector guide

Keep USB-C at the bottom when reading this drawing. The servo centre pin carries 6 V. The switch centre pin is ground.

[![All 14 connectors, status LED, programming buttons and header pin order](guide.png)](guide.png)

## Two-wire limit switch

The [continuity readings](../BRINGUP.md#measured-switch-cable) identify white as common and black as normally closed on the sample. Leave the red lead insulated. Use [USB monitoring](../firmware/README.md#bench-checks) to check the released and pressed states before a powered test.

[![S1 normally closed contact across G and S, leaving V disconnected](switch.svg)](switch.svg)

## Assembly map

Compare pin 1, polarity and connector orientation against the [placement CSV](../design/production/cpl_jlcpcb.csv) and [schematic](../design/production/schematic.pdf). The map shows all 134 component locations. Orange marks pin 1 or A1.

[![Top placement drawing with reference designators and pad-one markers](references.png)](references.png)

## Copper layers

The outer layers use [fabrication data](../design/production/cam_io_C_gerbers.zip) and share a component-side coordinate system. The right panel looks through the board, so a via stays in the same position across both views.

[![Front and back Gerber copper with ground, 12 V, 6 V, switch nodes, logic power and drill locations](copper.png)](copper.png)

The inner ground planes connect to 183 ground vias each. Insets show a terminal, a USB shield stake and the converter vias. Zoom in to compare the thermal spokes and the copper clearances. The [via drawing](../sourcing/plugged-vias.svg) distinguishes plugged holes from soldered joints and mechanical holes.

[![Inner plane plots and detailed views of the thermal spokes and antipads](planes.png)](planes.png)

## Simulation plots

| [USB electric field and impedance](../sim/fields/results.md) | [openEMS harness coupling](../sim/harness/results.md) |
|:---:|:---:|
| [![Cross section of the routed USB pair and impedance by position](../sim/fields/section.png)](../sim/fields/section.png) | [![Near-end coupling versus frequency for four harness arrangements](../sim/harness/pickup.png)](../sim/harness/pickup.png) |

### Thermal comparison

[![Effect of rear fill, heavier copper and airflow at 30 °C](../sim/thermal/cooling-30.svg)](../sim/thermal/board-cooling.md)

The [30 °C installation study](../sim/thermal/board-cooling.md) compares bare Rev C with alternatives. The original 40 °C stress maps follow.

[![Temperature map of the same controller with two cooling assumptions](../sim/thermal/heat.png)](../sim/thermal/README.md)

[![Restricted airflow comparison at the same power](../sim/thermal/restricted.png)](../sim/thermal/restricted.png)

The maps compare the bare underside and the [optional insulated plate](../cooling/README.md) in open air and with restricted cooling. All use 1.50 A per servo and two 0.5 A accessories at 40 °C ambient. The [thermal report](../sim/thermal/README.md) explains the cooling assumptions, estimated junction temperatures and the reduced initial bench loads.

[Recreate the views](../design/README.md#render-the-board) · [Review the simulation limits](../README.md#what-the-checks-establish) · [Check the first board](../BRINGUP.md) · [Assemble the arm](../../mechanical/cam_arm_hyperboloid/README.md)
