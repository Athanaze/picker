# Camera arm Rev E5 · Assembly BOM 5

[Board guide](../README.md) · [JLCPCB kit](../JLCPCB/README.md) · [Schematic](../design/production/schematic.pdf) · [STEP assembly](../design/production/cam_io.step) · [A4 mounting template](E5-mounting.svg)

Use J2, the barrel jack, at the top of each component-side drawing. Check the **CAMERA / E5** legend near the centre. The board measures 98 × 100 mm and carries 141 parts. Open any image at full resolution to read labels. The CAD renders show nominal envelopes. Confirm package markings and connector fit against the actual parts.

[![Assembled Rev E5 controller seen from the USB edge](E5-assembled.png)](E5-assembled.png)

## USB-C assembly

[![J1 before and after the two marked cuts for USB access](E5-usb.svg)](E5-usb.svg)

The [manufacturer drawing](https://jlc-prod-smt.oss-eu-central-1.aliyuncs.com/smtDataManualFile/8756268740004990976-C5187472.pdf) shows the shared ground and power contacts. See the [first-use instructions](../../BRINGUP.md#open-the-usb-port) for removing the strip and the [factory checklist](../JLCPCB/README.md#assembly-and-approval) for the profile preview and the [artwork audit](../design/production/artwork-audit.txt) for copper, mask, paste and both cable orientations.

## Wiring and inspection

[![Connector key for power, switched loads, servos, switches and USB-C](E5-guide.png)](E5-guide.png)

| Component side | Underside |
|:---:|:---:|
| [![Controller seen from above](E5-top.png)](E5-top.png) | [![Back face and pin legends](E5-back.png)](E5-back.png) |

[![Barrel jack, relays and screw terminals](E5-ports.png)](E5-ports.png)

[![Component reference map for all fitted parts](E5-references.png)](E5-references.png)

## Switch and mounting

[![Normally closed switch with white common and black return](E5-switch.svg)](../../BRINGUP.md#measured-switch-cable)

Print the [A4 template](E5-mounting.svg) at actual size. Check its 100 mm scale before using the four M3 positions. Allow clearance for the USB cable, insulated live tab, wire exits and airflow on both faces.

## Optional insulated plate

[![Rev E5 plate and pad placement, looking through the PCB from the component side](../../cooling/layout.svg)](../../cooling/layout.svg)

[Plate DXF](../../cooling/plate.dxf) · [Assembly STEP](../../cooling/spreader.step) · [Mechanical fit checks](../../cooling/fit.txt)

The optional 98 × 96 mm plate lines up with the barrel-jack edge of the 98 × 100 mm PCB. Its lower edge sits 4 mm above the USB edge in the drawing. The [thermal results](../sim/thermal.md) assume no cooling from it. Keep the plate insulated from leads and solder joints. Check the installed pad compression, lead clearance and board deflection on the physical assembly.

## Fabrication views

[![Outer copper from the manufacturing archive](E5-copper.png)](E5-copper.png)

[![Both inner ground planes](E5-planes.png)](E5-planes.png)

The copper views show the plots issued for review. Use the [plugging drawing](../sourcing/plugged-vias.png) for the order attachment and the [USB section](../fields/section.png) for the field calculation.

## Rebuild

From `hardware/cam_io/rev_e`, use the [verification environment](../README.md#reproduce) with Pillow and run `bash design/scripts/render.sh`. It checks all model paths, renders both board faces and both perspective views with KiCad, then regenerates the mounting template, connector guide, placement drawing and copper views. Regenerate the [order kit](../JLCPCB/README.md) before making copper views after a layout change.

Use `bash design/scripts/verify.sh` from the full checkout in `hardware/cam_io/rev_e` to verify the release. The [drawing manifest](render-inputs.sha256) ties the gallery to the board, models, schematic, placement files and fabrication archive. [Documentation checks](../design/scripts/docs.py) compare the revision labels and local links with the order kit. FreeCAD checks the optional plate against the same board and placement file.
