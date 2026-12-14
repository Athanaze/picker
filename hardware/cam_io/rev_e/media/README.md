# Camera arm Rev E4 · Assembly BOM 5

[Board guide](../README.md) · [JLCPCB kit](../JLCPCB/README.md) · [Schematic](../design/production/schematic.pdf) · [STEP assembly](../design/production/cam_io.step) · [A4 mounting template](E4-mounting.svg)

Use J2, the barrel jack, at the top of each component-side drawing. Check the **CAMERA / E4** legend near the centre. The board measures 98 × 96 mm and carries 141 parts. Open any image at full resolution to read labels. The CAD renders show nominal envelopes. Confirm package markings and connector fit against the actual parts.

[![Assembled Rev E4 controller seen from the USB edge](E4-assembled.png)](E4-assembled.png)

## USB-C assembly

[![Front side of J1 with four surface-mount feet, two unplated locating holes and a single row of 12 pads](E4-usb.svg)](E4-usb.svg)

The [manufacturer drawing](https://jlc-prod-smt.oss-eu-central-1.aliyuncs.com/smtDataManualFile/8756268740004990976-C5187472.pdf) shows the shared ground and power contacts. Use the [factory checklist](../JLCPCB/README.md#assembly-and-approval) for panel clearance and the [artwork audit](../design/production/artwork-audit.txt) for copper, mask, paste and both cable orientations.

## Wiring and inspection

[![Connector key for power, switched loads, servos, switches and USB-C](E4-guide.png)](E4-guide.png)

| Component side | Underside |
|:---:|:---:|
| [![Controller seen from above](E4-top.png)](E4-top.png) | [![Back face and pin legends](E4-back.png)](E4-back.png) |

[![Barrel jack, relays and screw terminals](E4-ports.png)](E4-ports.png)

[![Component reference map for all fitted parts](E4-references.png)](E4-references.png)

## Switch and mounting

[![Normally closed switch with white common and black return](E4-switch.svg)](../../BRINGUP.md#measured-switch-cable)

Print the [A4 template](E4-mounting.svg) at actual size. Check its 100 mm scale before using the four M3 positions. Allow clearance for the USB cable, insulated live tab, wire exits and airflow on both faces.

## Optional insulated plate

[![Rev E4 plate and pad placement, looking through the PCB from the component side](../../cooling/layout.svg)](../../cooling/layout.svg)

[Plate DXF](../../cooling/plate.dxf) · [Assembly STEP](../../cooling/spreader.step) · [Mechanical fit checks](../../cooling/fit.txt)

The plate is a separate mechanical option. The [thermal results](../sim/thermal.md) assume no cooling from it. Keep the plate insulated from leads and solder joints. Check the installed pad compression, lead clearance and board deflection on the physical assembly.

## Fabrication views

[![Outer copper from the manufacturing archive](E4-copper.png)](E4-copper.png)

[![Both inner ground planes](E4-planes.png)](E4-planes.png)

The copper views show the plots issued for review. Use the [plugging drawing](../sourcing/plugged-vias.png) for the order attachment and the [USB section](../fields/section.png) for the field calculation.

## Rebuild

From `hardware/cam_io/rev_e`, use the [verification environment](../README.md#reproduce) with Pillow and run `bash design/scripts/render.sh`. It checks all model paths, renders both board faces and both perspective views with KiCad, then regenerates the mounting template, connector guide, placement drawing and copper views. Regenerate the [order kit](../JLCPCB/README.md) before making copper views after a layout change.

Use `bash design/scripts/verify.sh` from the full checkout in `hardware/cam_io/rev_e` to verify the release. The [drawing manifest](render-inputs.sha256) ties the gallery to the board, models, schematic, placement files and fabrication archive. [Documentation checks](../design/scripts/docs.py) compare the revision labels and local links with the order kit. FreeCAD checks the optional plate against the same board and placement file.
