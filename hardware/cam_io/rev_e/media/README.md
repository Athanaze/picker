# Camera arm Rev E2 · Board views

[Board guide](../README.md) · [JLCPCB kit](../JLCPCB/README.md) · [Schematic](../design/production/schematic.pdf) · [STEP assembly](../design/production/cam_io.step) · [A4 mounting template](mounting.svg)

Use the barrel jack at the top as the orientation reference for the component-side drawings. Open any image at full resolution to read labels. The CAD renders show nominal envelopes. Confirm package markings and connector fit against the actual parts.

[![Assembled Rev E2 controller seen from the USB edge](assembled.png)](assembled.png)

## Wiring and inspection

[![Connector key for power, switched loads, servos, switches and USB-C](guide.png)](guide.png)

| Component side | Underside |
|:---:|:---:|
| [![Controller seen from above](top.png)](top.png) | [![Back face and pin legends](back.png)](back.png) |

[![Barrel jack, relays and screw terminals](ports.png)](ports.png)

[![Component reference map for all fitted parts](references.png)](references.png)

## Switch and mounting

[![Normally closed switch with white common and black return](switch.svg)](../../BRINGUP.md#measured-switch-cable)

Print the [A4 template](mounting.svg) at actual size. Check its 100 mm scale before using the four M3 positions. Allow clearance for the USB cable, insulated live tab, wire exits and airflow on both faces.

## Fabrication views

[![Outer copper from the manufacturing archive](copper.png)](copper.png)

[![Both inner ground planes](planes.png)](planes.png)

The copper views show the plots issued for review. Use the [plugging drawing](../sourcing/plugged-vias.png) for the order attachment and the [USB section](../fields/section.png) for the field calculation.

## Rebuild

From `hardware/cam_io/rev_e`, use the [verification environment](../README.md#reproduce) with Pillow and run `bash design/scripts/render.sh`. It checks all model paths, renders both board faces and both perspective views with KiCad, then regenerates the mounting template, connector guide, placement drawing and copper views. Regenerate the [order kit](../JLCPCB/README.md) before making copper views after a layout change.
