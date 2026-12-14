# Camera arm Rev E3 · Assembly BOM 4

[Board guide](../README.md) · [JLCPCB kit](../JLCPCB/README.md) · [Schematic](../design/production/schematic.pdf) · [STEP assembly](../design/production/cam_io.step) · [A4 mounting template](E3-mounting.svg)

Use J2, the barrel jack, at the top of each component-side drawing. Check the **CAMERA / E3** legend near the centre. The board measures 98 × 96 mm and carries 141 parts. Open any image at full resolution to read labels. The CAD renders show nominal envelopes. Confirm package markings and connector fit against the actual parts.

[![Assembled Rev E3 controller seen from the USB edge](E3-assembled.png)](E3-assembled.png)

## Wiring and inspection

[![Connector key for power, switched loads, servos, switches and USB-C](E3-guide.png)](E3-guide.png)

| Component side | Underside |
|:---:|:---:|
| [![Controller seen from above](E3-top.png)](E3-top.png) | [![Back face and pin legends](E3-back.png)](E3-back.png) |

[![Barrel jack, relays and screw terminals](E3-ports.png)](E3-ports.png)

[![Component reference map for all fitted parts](E3-references.png)](E3-references.png)

## Switch and mounting

[![Normally closed switch with white common and black return](E3-switch.svg)](../../BRINGUP.md#measured-switch-cable)

Print the [A4 template](E3-mounting.svg) at actual size. Check its 100 mm scale before using the four M3 positions. Allow clearance for the USB cable, insulated live tab, wire exits and airflow on both faces.

## Optional insulated plate

[![Rev E3 plate and pad placement, looking through the PCB from the component side](../../cooling/layout.svg)](../../cooling/layout.svg)

[Plate DXF](../../cooling/plate.dxf) · [Assembly STEP](../../cooling/spreader.step) · [Mechanical fit checks](../../cooling/fit.txt)

The plate is a separate mechanical option. The [thermal results](../sim/thermal.md) assume no cooling from it. Keep the plate insulated from leads and solder joints. Check the installed pad compression, lead clearance and board deflection on the physical assembly.

## Fabrication views

[![Outer copper from the manufacturing archive](E3-copper.png)](E3-copper.png)

[![Both inner ground planes](E3-planes.png)](E3-planes.png)

The copper views show the plots issued for review. Use the [plugging drawing](../sourcing/plugged-vias.png) for the order attachment and the [USB section](../fields/section.png) for the field calculation.

## Rebuild

From `hardware/cam_io/rev_e`, use the [verification environment](../README.md#reproduce) with Pillow and run `bash design/scripts/render.sh`. It checks all model paths, renders both board faces and both perspective views with KiCad, then regenerates the mounting template, connector guide, placement drawing and copper views. Regenerate the [order kit](../JLCPCB/README.md) before making copper views after a layout change.

Use `bash design/scripts/verify.sh` from the full checkout in `hardware/cam_io/rev_e` to verify the release. The [drawing manifest](render-inputs.sha256) ties the gallery to the board, models, schematic, placement files and fabrication archive. [Documentation checks](../design/scripts/docs.py) compare the revision labels and local links with the order kit. FreeCAD checks the optional plate against the same board and placement file.
