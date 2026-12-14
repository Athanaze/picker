# Camera arm controller · Rev E5

**[Board and wiring guide](rev_e/README.md)** · **[JLCPCB files and upload order](rev_e/JLCPCB/README.md)** · [Gallery](rev_e/media/README.md) · [Schematic](rev_e/design/production/schematic.pdf) · [Parts and cost](rev_e/sourcing/budget.md)

**Rev E5 · Assembly BOM 5 · 141 fitted parts**

This 98 × 100 mm four-layer board uses a CH32X035G8R6, USB-C data and two independent 6.99 V converters for pan and tilt. It supports eight optional end switches and two 12 V switched accessory outputs.

**[Order decision and test results](rev_e/PREORDER.md).** Keep fabrication on hold pending motor current and braking measurements, [thermal qualification](rev_e/sim/thermal.md) and review of the production preview, servo headers and regulator assembly.

[![Rev E5 camera arm controller](rev_e/media/E5-assembled.png)](rev_e/media/README.md)

## Identify the board

With J2 at the top, look for **CAMERA / E5** near the centre. The [side-entry USB-C port](rev_e/media/E5-usb.svg) faces the closed slot beside BOOT. [Remove the marked strip](BRINGUP.md#open-the-usb-port) on the unpowered board before connecting a cable. The two relays sit to the left of the barrel jack. On the right, each inductor has four output capacitors below it and two beside it. Use the [141-part assembly drawing](rev_e/media/E5-references.png) to locate C45–C48.

| Component side | Solder side |
|:---:|:---:|
| [![Rev E5 component side](rev_e/media/E5-top.png)](rev_e/media/E5-top.png) | [![Rev E5 solder side](rev_e/media/E5-back.png)](rev_e/media/E5-back.png) |

## Using the project

1. Review the [JLCPCB package](rev_e/JLCPCB/README.md) and [assembly requirements](rev_e/sourcing/README.md). Extract the outer ZIP once. Upload the Gerber ZIP, BOM and CPL in their separate fields when the design is cleared.
2. Check the [connector key](rev_e/media/E5-guide.png), [pin orientation](rev_e/media/E5-references.png) and [A4 mounting drawing](rev_e/media/E5-mounting.svg) against the mechanism.
3. Follow the [first-board checklist](BRINGUP.md). Power the logic by USB alone for [first installation and recovery](rev_e/update/README.md). Use the [WCH firmware](rev_e/firmware/README.md) for this board.
4. Run the [central computer client](firmware/README.md) and check all trips and outputs on the bench. Use the [routine update command](rev_e/update/README.md#routine-update-and-recovery) only after pairing.

[![Camera controller ports and wiring](rev_e/media/E5-guide.png)](rev_e/media/E5-guide.png)
