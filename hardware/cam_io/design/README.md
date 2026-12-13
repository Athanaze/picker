# Rev C design and manufacturing files

Open [cam_io.kicad_pro](cam_io.kicad_pro) in KiCad 10. The [schematic](cam_io.kicad_sch), [layout](cam_io.kicad_pcb), [schematic PDF](production/schematic.pdf) and [assembled STEP](production/cam_io.step) describe the same design. Start with the [wiring guide](../media/guide.png), [reference map](../media/references.png) and [order and test checklist](../BRINGUP.md).

The [downloadable kit](production/cam_io_C_JLCPCB.zip) contains five items. Upload the **inner Gerber ZIP** in PCB fabrication and the two CSV files in assembly. Attach the [via map](../sourcing/plugged-vias.png) as a reference and copy the instructions from [order-note.txt](../sourcing/order-note.txt). The board is a candidate for prototype assembly. No manufacturer has approved the files. Do not send the whole directory as the fabrication ZIP.

## Board views

[Full gallery](../media/README.md) · [Connector guide](../media/guide.png) · [Order checklist](../BRINGUP.md#before-ordering) · [Reproduce the views](#render-the-board)

| KiCad · component side | Placement file · 134 references |
|:---:|:---:|
| [![Board with the USB connector at the bottom](../media/top.png)](../media/top.png) | [![Placement map showing all references and first pads](../media/references.png)](../media/references.png) |

[![Copper from the released fabrication ZIP plotted in component-side coordinates on both layers](../media/copper.png)](../media/copper.png)

The outer copper plots share an origin and orientation. Read the right panel through the board from above. Compare the wide 12 V feeds with the two separate 6 V output pours and the rear switching-node bridges. The [solder-side render](../media/back.png) shows the physical flip.

[![Both inner planes with magnified examples of spoke and via geometry](../media/planes.png)](../media/planes.png)

## Why Rev C changed

[Rev B](https://github.com/Athanaze/picker/tree/095784d0a68ae5972d174b280f6f81701b39deb7/hardware/cam_io) failed the 1.5 A per channel thermal screen and the 2.5 mm component clearance rule at three connectors. The MCU, firmware, external pinout and mounting holes are unchanged. **The board now extends 6 mm farther at the power connector edge.** Use the matched Rev C PCB, BOM and placement file.

| Area | Change | Verification |
|---|---|---|
| Stack | JLC04161H-7628, two outer routing layers and two dedicated ground planes. Nominal copper is 35 / 15.2 / 15.2 / 35 µm. The two 0.2104 mm prepregs have nominal Dk 4.4 and the 1.065 mm core Dk 4.5. | [Stack guard](scripts/rules.py) checks layer order, thickness, Dk and OSP. The [USB solver](../sim/fields/results.md) gives 90.0 Ω mean along the longest 4 mm pair, with 0.270 mm tracks and 0.230 mm gap. |
| U3 / U4 | Rotated the inductors, moved capacitors and shortened each rear switching bridge from 8.55 to 5.20 mm while widening it from 1.75 to 2.45 mm. Each internally biased EN lead has a small isolated rear copper island. | [Thermal screen](../sim/thermal/README.md) at 40 °C with both servos at 1.5 A and both lights at 0.5 A gives about 113–115 °C on the hotter regulator under the open-air assumption. Restricted cooling fails. Verify startup, ripple and immunity at the real load. |
| Power entry | More parallel vias for JACK and FUSED and denser return stitching. Kept F1, the 100 µF 35 V radial polymer C20, IRF4905PBF Q1 and its BZT52C12 gate clamp. | At 4.70 A the [DC copper model](../sim/power/copper.json) gives 213 mW total copper loss, down from 300 mW. Keep the live Q1 tab isolated. Connect J2 with power off. |
| Connector access | J2 now sits 4.080 mm inside the outline. Both terminal blocks sit 6.850 mm inside. | [FreeCAD fit report](production/fit.txt) checks the 134 bodies, a straight plug, four insulated wires and screwdriver access. The closest body is J14 at 2.690 mm. |
| F2 / F3 | JDT A30-110 C135409, 30 V radial resettable fuses. The [manufacturer table](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf) gives 0.62 A hold at 85 °C. | This removes one feeder charge. Verify lead forming, hot operation and inrush. Keep the 0.5 A per accessory limit. |

### Fabrication and assembly

Use the [factory checklist](../sourcing/README.md) and the [via map](../sourcing/plugged-vias.svg). The [KiCad rules](cam_io.kicad_dru) enforce the 0.20 mm component ring, 0.30 mm plated component hole clearance to other copper, 0.45 mm component hole separation and 0.15 mm SMD pad spacing. These rules supplement the [JLCPCB fabrication limits](https://jlcpcb.com/capabilities/pcb-capabilities). The [archived artwork audit](production/artwork-audit.txt) checks the actual plots.

| Fabrication feature | Verified in the files |
|---|---|
| 357 plated positions | 299 Ø0.30 mm vias and 58 component positions including seven plated slots |
| Plugged vias | Both faces covered. Minimum drill-edge distance to a mask opening is 0.3629 mm front and 0.6358 mm rear against a 0.35 mm requirement. |
| Inner layers | Each has 183 solid ground vias and 18 grounded component pads with three or four spokes. Minimum spacing from via and component drills to unrelated copper is 0.355 and 0.495 mm respectively. |
| Nine unplated holes | Four mounts, two USB locators and three Ø1.152 mm tooling holes with Ø1.448 mm mask openings |
| Legend | Minimum 0.15 mm stroke. Minimum gap to mask openings is 0.175 mm front and 0.220 mm rear. |

**J1 stays the vertical GCT USB4145-03-0230-C.** The sixteen signal and power contacts use SMT lands matching the GCT drawing. The four mechanical stakes use 1.20 × 0.60 mm plated slots with a minimum 0.20 mm ring. The right alignment opening is round to fit the unplated routing process. See the [dimension comparison](../sourcing/README.md#mechanical-checks-for-factory-review). Require all four shell joints and review locator tolerances and placement with JLCPCB. Test USB transfers with both cable orientations.

## Circuit and layout

- **USB domain** — J1 has separate 5.1 kΩ Rd resistors, paired data contacts, a grounded shell, D1 referenced to 3.3 V and no connection from VBUS to the actuator supply. U2 feeds only logic and current-limited switch accessories. There is no USB power negotiation. U1 uses internal HSI48 with clock recovery, a 10 kΩ BOOT pull-down and the internal reset bias with 100 nF. SW1 forces BOOT high and SW2 grounds reset. The [factory loader](../firmware/README.md) is independent of the application. The [pin assignment checks](../sourcing/pins.py) cover the two distinct supply domains on the F072 as well as the analog supply and every occupied pin.
- **12 V entry** — J2 pin 1 feeds F1, a non-resettable fast 5 A fuse. Q1 uses the PMOS body diode toward VIN for start-up and blocks reversed steady DC. D5 is a transient suppressor on protected VIN. C20 is a 100 µF 35 V polymer reservoir chosen for ripple current. D8 limits gate-to-source voltage. The body diode still conducts inrush. Use a regulated current-limited adapter, connect while off, and keep the load within the [combined budget](../sim/power/README.md). A current-limited adapter may never blow a 5 A fuse under fault.
- **Servo rails** — U3 and U4 are separate [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) converters. Each has a 10 µH inductor, two 22 µF input ceramics plus a 100 nF bypass, a 100 nF bootstrap capacitor and three 22 µF output ceramics. For each channel, 100 kΩ / 11 kΩ sets about 6.014 V and 68 pF provides feedforward. EN uses the internal bias. A short rear switching-node bridge with four vias at each end follows the layout concept in TI figure 7-16. The sense path returns separately from the output capacitor bank. Do not parallel PAN6 and TILT6.
- **Signal translation** — Q6/Q7 and Q8/Q9 translate each 3.3 V PWM signal to a non-inverting nominal 4.9 V waveform with a 220 Ω output resistor. The input stage defaults off and the second stage pulls the header low while its servo rail is present. These are logic outputs for high-impedance RC servo inputs. Q4 and Q5 pull PB13 low together when both rails are present. This detects loss of power. It does not measure 6 V accuracy, stall current, motion or cable presence.
- **Limit inputs** — J7–J14 use a 220 Ω feed from 3.3 V, ground and signal. D3/D4 protect the eight signal lines. A 1 kΩ series resistor, 10 kΩ pull-up and 100 nF filter feed each MCU input. Even with no modules connected the logic levels are defined. Each 1 mA drawn by a module drops about 0.22 V. Use a meter on the actual harness.
- **Lighting** — PB0/PB1 drive Q2/Q3 through 470 Ω. Check [hot pickup](../sim/power/relay_pickup/README.md) at the lowest intended voltage. Each has a 10 kΩ base pull-down. D6/D7 clamp the two relay coils. Each contact switches protected VIN through a 1.1 A nominal hold-current resettable fuse. The **application limit is 0.5 A per output** for resistive DC loads. The fuses respond to heating and do not regulate output current. External inductive loads would need separate suppression and load qualification.
- **Return paths** — both outer pours connect to the two inner ground planes. The wide 12 V trunk and local output pours stay away from the full-speed USB pair. The [DC extraction](../sim/power/copper.json) uses actual filled polygons. The [USB analysis](../sim/fields/results.md) includes the short narrow sections and reference interruptions at the connector and MCU. The two via barrels on the B7 branch are included in its length estimate.

## Mechanical interface

Download the [1:1 mounting template](../media/mounting.svg) for a paper fit check. Print the SVG at 100% on A4 and verify the 100 mm scale bar and both board dimensions. The drawing reads the four M3 positions from the fabrication drills and the connector locations from the placement file.

The PCB is 98 × 96 × 1.6 mm, with 2 mm corner radii. Looking down on the components, measure from the lower-left corner with positive Y toward J2. Four Ø3.2 mm mounting holes are at (15, 4), (94, 4), (15, 86), (94, 86) mm. The mounting pattern is **offset** to leave space for the limit harness. The Ø1.152 mm holes belong to assembly tooling. Use insulating standoffs with adequate clearance under the through-hole tails. J1 is centred at (31.5, 4.55) mm in the lower-left coordinate system. It stands 7.46 mm above the PCB before plugging in a cable. Leave clearance for the plug and bend radius, and secure the lead to the frame. Q1 rises about 19.3 mm in the nominal model, depending on seating. Keep its live tab clear of metalwork. Reserve space for the barrel plug and top access to both screws in each terminal.

KiCad's [STEP model](production/cam_io.step) uses the same lower-left datum. Connector and relay envelopes are useful for packaging. The [FreeCAD screen](production/fit.txt) checks intersection of the 134 component bodies. A second pass checks a straight 9.5 mm plug with Ø11 mm grip, four Ø2.5 mm wire jackets and Ø2 mm driver paths. Allow for actual plug dimensions, harness routing, tolerances and retention. The [optional insulated plate](../cooling/README.md) needs an additional 6 mm below the underside before fasteners. The STEP export represents the insulating core separately from the nominal finished board thickness.

## Reproduce and inspect

Work in this directory in a complete checkout of the repository. The checked-in KiCad files and order kit are ready to inspect. No regeneration is required to open them. The generator reuses the adjacent hand project's symbol/footprint library and established KiCad writers. Common model paths are relative to that library. See [KiCad library terms](lib/KICAD_LIBRARY_LICENSE.md) and [model credits](../../fsr_usb_stm32g431/hardware/lib/3dmodels/LICENSES.md). [models.py](scripts/models.py) creates the additional nominal STEP bodies.

The following checks use KiCad CLI 10.0.6, Bash, Python 3.12, uv, FreeCAD with its Python module, and the [firmware toolchain](../firmware/README.md#build-and-verification). The first firmware build retrieves pinned dependencies. The JLCPCB checks use a dated snapshot.

```sh
uv venv --python 3.12 /tmp/camera-tools
source /tmp/camera-tools/bin/activate
uv pip install shapely==2.2.0 gerbonara==1.6.3 cairosvg
bash scripts/verify.sh
(cd ../firmware && uv run tests/arm_smoke.py)
```

[ERC](erc.txt) and [DRC](drc.txt) have no ignored checks or individual exclusions. [The rule guard](scripts/rules.py) runs before export and verification. It rejects disabled checks, exclusions, weakened board minimums and drift from the generated custom rules. The [artwork audit](production/artwork-audit.txt) independently reconstructs connectivity from the archived Gerbers, removes the Excellon holes and joins plated barrels. Pad centres identify the resulting copper islands. It also checks mask and paste presence, drill dimensions, the outline and alignment. An independent check projects the GCT contact pattern from the archived placement CSV onto the Gerbers and probes connections to PA11, PA12, the ESD array, CC pull-downs, regulator, BOOT and RESET. It checks the 16 solder paste openings, four plated slots without paste and two unplated locators. A second [supplier check](../sourcing/README.md) compares numbered pad centres with the placement file and checks both the exported schematic netlist and fitted codes. None of these tests predicts a solder defect.

### Release checks for every revision

The quick check above reruns ERC, DRC, schematic parity, supplier, Gerber, STEP and firmware checks. It verifies saved field, power and thermal results against the PCB. It also verifies the via drawing, spreader fit, thermal tables and relay pickup calculations. The [30 °C cooling study](../sim/thermal/board-cooling.md) checks actual copper area, alternative foil thicknesses, both exposed faces and the optional backing plate. The assembly kit retains the original Rev C copper and solder mask. Set `FREECAD_LIB` and `FREECAD_PYTHON` for other FreeCAD installations.

Before a release, rerun the actual solvers. From this design directory, with the environment above active and the [TI SLVMBL9A model archive](https://www.ti.com/lit/zip/SLVMBL9) saved locally, use the following command.

```sh
bash scripts/qualify.sh /path/to/slvmbl9.zip
```

[The runner](scripts/qualify.sh) copies solver inputs into a temporary directory. It checks the TI model digest and reruns 70 ngspice cases, 32 supply ramps, single and simultaneous converter startup, switch continuity, DC copper, heat flow, USB fields, openEMS harnesses and 32 pickup cases. It checks fresh results against the saved release before calling the quick verifier. Use ngspice 47, KiCad 10 with Python bindings, uv, and the [prepared openEMS environment](../sim/harness/README.md#reproduction). The model archive remains outside this repository. Run with `--help` for environment overrides.

When a design change intentionally alters the results, regenerate and review the [power](../sim/power/README.md#reproduction), [thermal](../sim/thermal/README.md#reproduce), [field](../sim/fields/README.md) and [harness](../sim/harness/README.md#reproduction) reports before rerunning the comparison. Matching the regression preserves known warnings. Review the [thermal limits](../sim/thermal/README.md) and [ordering holds](../BRINGUP.md#before-ordering) separately.

### Render the board

From `hardware/cam_io/design/` with the environment above active, use the checked-in PCB and fabrication archive. The following command updates only the generated images in [`../media/`](../media/README.md).

```sh
bash scripts/render.sh
```

[KiCad CLI](scripts/render.sh) renders both sides and two oblique views. [illustrate.py](scripts/illustrate.py) draws the connector guide and reference map. [copper_preview.py](scripts/copper_preview.py) reads the exported Gerber and drill files directly. Run `python3 scripts/copper_preview.py` on its own to update only the copper plot. The [switch diagram](../media/switch.svg) is an editable SVG based on the measured cable.

### Regeneration

Use a clean working copy for regeneration. The Python sources are the editable generation inputs. Rebuilding overwrites manually edited KiCad outputs. Run in the order below with a C++17 compiler for the signal routing helper. Power, USB and local escape geometry are defined in [layout.py](scripts/layout.py). [router.py](scripts/router.py) and [grid.cpp](scripts/grid.cpp) complete the small-signal routes around those obstacles. Changes require a new design review.

```sh
bash scripts/sch.sh
bash scripts/pcb.sh --route
python3 ../sourcing/check.py --schematic
bash scripts/export.sh
python3 scripts/package.py | tee production/artwork-audit.txt
PYTHONPATH=/usr/lib/freecad/lib /usr/bin/python3 scripts/fit.py | tee production/fit.txt
python3 scripts/template.py --write
PYTHONPATH=/usr/lib/freecad/lib /usr/bin/python3 ../cooling/spreader.py
bash scripts/render.sh
```

The FreeCAD line uses this workstation's library path. The release was rebuilt in a separate working directory to confirm the same PCB hash. KiCad export dates can change archive hashes. Repeat the [power](../sim/power/README.md), [USB](../sim/fields/README.md) and [openEMS harness](../sim/harness/README.md) analyses before relying on a revised board. Refresh availability with the [sourcing tools](../sourcing/README.md#reproduce-the-checks) immediately before purchase.
