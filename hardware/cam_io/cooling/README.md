# Optional insulated heat spreader

This accessory adds a separate aluminium heat spreader below the camera PCB using its existing four M3 mounting points. It adds 6 mm below the PCB before fastener heads and about 51 g of aluminium, assuming 2.7 g/cm³. Budget the weight of the pads and hardware separately. The JLCPCB order covers the controller. Order the optional mechanical parts separately only after checking clearance, pressure and the [thermal assumptions](../sim/thermal/README.md).

[![Plate and installed pad envelopes, viewed from the component side](layout.svg)](layout.svg)

[Plate DXF](plate.dxf) · [Plate STEP](plate.step) · [Plate, spacers and installed pads STEP](spreader.step) · [Fit report](fit.txt) · [PCB STEP](../design/production/cam_io.step)

**Prefer airflow for the first prototype.** Use the [30 °C installation comparison](../sim/thermal/board-cooling.md) before adding mass to the robot. At the hotter 40 °C stress point with 1.5 A per servo and with both accessories on, the plate lowers the [open-air junction estimate](../sim/thermal/README.md) from about 113–115 °C to 108 °C. With restricted cooling it still reaches about 131 °C, above the recommended regulator limit. Some parts get warmer with a plate. Recheck local temperatures and relay restart after installation.

## Construction

- Cut a flat 98 × 96 × 2 mm aluminium sheet with R2 corners and four Ø3.4 mm clearance holes. The DXF is in millimetres at 1:1. Deburr all edges, remove chips and check flatness.
- Use four **electrically insulating** Ø6 mm spacers with Ø3.4 mm bores, 4 mm long, and insulating M3 hardware. Select fastener length for the actual washers, mounting structure and nut engagement. The CAD includes the spacer envelopes. It omits screws, nuts, washers and the chassis.
- Both STEP files share the PCB's lower-left XY origin. With the top of the PCB facing you and the USB-C edge at the bottom, place the pads on the upper face of the plate as shown. The plate top sits 4 mm below the board underside. Keep metal away from the live Q1 drain tab and all solder joints. The pad beside Q1 covers the adjacent PCB copper.
- Use electrically insulating, very soft silicone gap filler with specified through-plane thermal conductivity of at least 3 W/(m·K). The modeled pads span 4 mm. A nominal 5 mm starting thickness would require 20% compression. The rectangles are **installed contact envelopes**. Use the chosen supplier's force, thickness tolerance and lateral expansion data to size test pieces. The [Laird HD700 datasheet](https://www.laird.com/sites/default/files/2022-03/A17758-00%20Tflex%20HD700_03-15-22.pdf) illustrates why the pressure curve and thickness tolerance matter. No particular pad product is qualified.
- Keep the exposed plate face free to reject heat. If installing against the chassis, reevaluate electrical isolation, the heat path, fasteners and mechanical clearance. A plate surrounded by hot air can remain hot.

## Verify before use

1. Inspect the underside and measure the longest protruding soldered lead. Keep at least 1 mm clear vertically to the plate and 1 mm laterally between each installed pad and exposed metal through all tolerances, board flex and pad bulge. Measure actual spacing during fitting. Avoid covering leads or sharp solder joints.
2. Test compression on a separate fixture first. Combined contact area is 1,244 mm², so even 10 kPa would apply 12.44 N. A 5 mm sheet with ±10% thickness tolerance would compress by 11–27% into a 4 mm gap. Verify the reaction force, full contact, spacer seating, insulation and PCB deflection. **Do not draw a bowed PCB down with the screws.** Use a softer grade or revise the stack if it does not seat flat. Reassess heat transfer after any material or geometry change.
3. With all power disconnected, verify electrical isolation of the plate from ground, the supply rails, USB shell and fasteners. Recheck after vibration and thermal cycling. Validate thermal performance with the [controlled dummy loads](../BRINGUP.md#2-controlled-12-v-tests) in the actual enclosure. The CAD collision check alone cannot verify thermal contact, electrical isolation or clamping force.

## Regenerate and verify

Run from this directory using FreeCAD's Python modules. Adjust the module path for the installation.

```sh
PYTHONPATH=/usr/lib/freecad/lib /usr/bin/python3 -B spreader.py
PYTHONPATH=/usr/lib/freecad/lib /usr/bin/python3 -B spreader.py --check
```

The script consumes the adjacent KiCad PCB, placement file and STEP assembly, checks the installed clearances, and reads both generated STEP files back to verify solid volumes and positions. The fit report records the exact input hashes. Refresh it when the board or STEP export changes.
