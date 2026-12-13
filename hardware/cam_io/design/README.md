# Rev B design and manufacturing files

Open [cam_io.kicad_pro](cam_io.kicad_pro) in KiCad 10. The [schematic](cam_io.kicad_sch), [layout](cam_io.kicad_pcb), [schematic PDF](production/schematic.pdf) and [assembled STEP](production/cam_io.step) describe the same design. Start with the [wiring guide](../media/guide.png), [reference map](../media/references.png) and [order and test checklist](../BRINGUP.md).

The [downloadable kit](production/cam_io_B_JLCPCB.zip) contains three items. Upload the **inner Gerber ZIP** in PCB fabrication and the two CSV files in assembly. The board is a candidate for prototype assembly. No manufacturer has approved the files. Do not send the whole directory as the fabrication ZIP.

## Board views

[Full gallery](../media/README.md) · [Connector guide](../media/guide.png) · [Order checklist](../BRINGUP.md#before-ordering) · [Reproduce the views](#render-the-board)

| KiCad · component side | Placement file · 134 references |
|:---:|:---:|
| [![Board with the USB connector at the bottom](../media/top.png)](../media/top.png) | [![Placement map showing all references and first pads](../media/references.png)](../media/references.png) |

[![Copper from the released fabrication ZIP plotted in component-side coordinates on both layers](../media/copper.png)](../media/copper.png)

The two copper plots share an origin and orientation. Read the right panel through the board from above. Compare the wide 12 V feeds with the two separate 6 V output pours and the rear switching-node bridges. The [solder-side render](../media/back.png) shows the physical flip.

## Why Rev B changed

The PCB outline, mounting pattern, MCU, firmware and external pin assignments match [Rev A](https://github.com/Athanaze/picker/tree/9518f294d941deb8e86becc0e7f5d0848fe0c5f1/hardware/cam_io). Use the matching BOM, placement and fabrication files from **one** revision.

| Ref | Rev B choice | Reason and checks |
|---|---|---|
| J1 | GCT USB4145-03-0230-C | Vertical entry. The 16 contacts are surface-mounted. Four 2.30 mm stakes provide mechanical retention. The original cost study considered a connector with small through-hole data contacts. Its pin thickness and finished-hole fit could not be confirmed. See [GCT land pattern and slot changes](../sourcing/README.md#mechanical-checks-for-factory-review). |
| C20 | Honor 100 µF 35 V radial polymer | Same nominal capacitance and voltage. Short leads matter for [ripple and heating](../sim/power/README.md#c20-ripple-sensitivity). |
| Q1 | IRF4905PBF, upright TO-220 | Drain on pin 2 and the exposed tab, tied to FUSED. Source on pin 3 feeds VIN. Keep the tab electrically isolated. |
| D8, R54 | BZT52C12 and 2.2 kΩ | Gate protection for Q1. D8 cathode goes to VIN and its anode goes to the gate. R54 returns the gate to ground. The [isolated gate simulation](../sim/power/gate.json) tests a 21.5 V source excursion against the ±20 V gate limit. |

C20 and Q1 use factory through-hole assembly. The USB connector retains one setup charge. F1 remains the 5 A Littelfuse part. See the [manufacturing budget](../sourcing/budget.md).

### Fabrication review of the updated Rev B files

Use only the matched archive in the [artwork audit](production/artwork-audit.txt). It supersedes the earlier Rev B placement. The BOM and firmware are unchanged. This layout keeps the GCT vertical USB connector and moves R2 to (37.90, 3.25) mm from the lower-left corner.

The original KiCad project passed its enabled rules. Turning on all checks and tightening the manufacturing rules revealed six silkscreen spacing warnings, two off-centre switch-node trace ends, one mixed-mount classification warning and seven mechanical footprint filter mismatches. The generators now centre both switch traces, match the two mounting patterns to their symbol, and classify the mixed USB footprint by its plated anchors. The 16 surface contacts still have solder paste and the four through-hole shell stakes still need factory soldering. Component sourcing and assembly pricing are unchanged by that KiCad metadata.

The plot review also exposed narrow clearance on passive markings, the LED and C20. The revised library omits tiny unpolarized dashes and preserves orientation marks. The [archived Gerber check](scripts/package.py) now inspects both legends against all solder mask openings. [JLCPCB's fabrication capabilities](https://jlcpcb.com/capabilities/pcb-capabilities) and [assembly terms](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service) were reviewed on 13 December 2026.

| Feature | Minimum observed | Screen |
|---|---:|---:|
| Track width / different-net gap | 0.170 / 0.155 mm | 0.127 / 0.127 mm project minimum |
| Component PTH annular ring | 0.200 mm on J1 | 0.180 mm absolute, 0.250 mm preferred |
| Component drill to other-net track | 0.421 mm | 0.280 mm |
| NPTH to copper | 0.2005 mm | 0.200 mm |
| Copper to board edge | 0.3005 mm | 0.300 mm |
| Green mask web / mask to foreign trace | 0.200 / 0.155 mm | 0.100 / 0.090 mm |
| Legend stroke / opening gap, front | 0.150 / 0.175 mm | 0.150 / 0.150 mm |
| Legend stroke / opening gap, back | 0.150 / 0.220 mm | 0.150 / 0.150 mm |

**Open assembly items.** [FreeCAD](production/fit.txt) matched all 134 model anchors to the CPL. The 131 ordinary placements have at least 2.690 mm to the edge. J2 projects 1.920 mm out for plug access. J3 and J4 are inset just 0.850 mm. All three fall outside the 2.5 mm assembly rule. Hold the order for factory confirmation of panel tooling, these connectors, and the USB locators and shell soldering. See the [mechanical review](../sourcing/README.md#mechanical-checks-for-factory-review). No live factory DFM or assembly preview has been approved.

## Circuit and layout

- **USB domain** — J1 has separate 5.1 kΩ Rd resistors, paired data contacts, a grounded shell, D1 referenced to 3.3 V and no connection from VBUS to the actuator supply. U2 feeds only logic and current-limited switch accessories. There is no USB power negotiation. U1 uses internal HSI48 with clock recovery, a 10 kΩ BOOT pull-down and the internal reset bias with 100 nF. SW1 forces BOOT high and SW2 grounds reset. The [factory loader](../firmware/README.md) is independent of the application. The [pin assignment checks](../sourcing/pins.py) cover the two distinct supply domains on the F072 as well as the analog supply and every occupied pin.
- **12 V entry** — J2 pin 1 feeds F1, a non-resettable fast 5 A fuse. Q1 uses the PMOS body diode toward VIN for start-up and blocks reversed steady DC. D5 is a transient suppressor on protected VIN. C20 is a 100 µF 35 V polymer reservoir chosen for ripple current. D8 limits gate-to-source voltage. The body diode still conducts inrush. Use a regulated current-limited adapter, connect while off, and keep the load within the [combined budget](../sim/power/README.md). A current-limited adapter may never blow a 5 A fuse under fault.
- **Servo rails** — U3 and U4 are separate [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) converters. Each has a 10 µH inductor, two 22 µF input ceramics plus a 100 nF bypass, a 100 nF bootstrap capacitor and three 22 µF output ceramics. For each channel, 100 kΩ / 11 kΩ sets about 6.014 V and 68 pF provides feedforward. EN uses the internal bias. A short rear switching-node bridge with four vias at each end follows the layout concept in TI figure 7-16. The sense path returns separately from the output capacitor bank. Do not parallel PAN6 and TILT6.
- **Signal translation** — Q6/Q7 and Q8/Q9 translate each 3.3 V PWM signal to a non-inverting nominal 4.9 V waveform with a 220 Ω output resistor. The input stage defaults off and the second stage pulls the header low while its servo rail is present. These are logic outputs for high-impedance RC servo inputs. Q4 and Q5 pull PB13 low together when both rails are present. This detects loss of power. It does not measure 6 V accuracy, stall current, motion or cable presence.
- **Limit inputs** — J7–J14 use a 220 Ω feed from 3.3 V, ground and signal. D3/D4 protect the eight signal lines. A 1 kΩ series resistor, 10 kΩ pull-up and 100 nF filter feed each MCU input. Even with no modules connected the logic levels are defined. Each 1 mA drawn by a module drops about 0.22 V. Use a meter on the actual harness.
- **Lighting** — PB0/PB1 drive Q2/Q3 through 470 Ω for adequate coil current. Each has a 10 kΩ base pull-down. D6/D7 clamp the two relay coils. Each contact switches protected VIN through a 1 A nominal hold-current resettable fuse. The **application limit is 0.5 A per output** for resistive DC loads. The fuses respond to heating and do not regulate output current. External inductive loads would need separate suppression and load qualification.
- **Return paths** — both layers carry stitched ground. The wide 12 V trunk and local output pours stay away from the full-speed USB pair. The [DC extraction](../sim/power/copper.json) uses actual filled polygons. The [USB analysis](../sim/fields/results.md) includes the short narrow sections and reference interruptions at the connector and MCU. The two via barrels on the B7 branch are included in its length estimate.

## Mechanical interface

The PCB is 98 × 90 × 1.6 mm, with 2 mm corner radii. Looking down on the components, measure from the lower-left corner with positive Y toward J2. Four Ø3.2 mm mounting holes are at (15, 4), (94, 4), (15, 86), (94, 86) mm. The mounting pattern is **offset** to leave space for the limit harness. The Ø1.152 mm holes belong to assembly tooling. Use insulating standoffs with adequate clearance under the through-hole tails. J1 is centred at (31.5, 4.55) mm in the lower-left coordinate system. It stands 7.46 mm above the PCB before plugging in a cable. Leave clearance for the plug and bend radius, and secure the lead to the frame. Q1 rises about 19.3 mm in the nominal model, depending on seating. Keep its live tab clear of metalwork. Reserve space for the barrel plug and top access to both screws in each terminal.

KiCad's [STEP model](production/cam_io.step) uses the same lower-left datum. Connector and relay envelopes are useful for packaging. The [FreeCAD screen](production/fit.txt) checks intersection of the 134 component bodies. It excludes external harnesses, tool access, placement tolerance and connector retention. The STEP export represents the insulating core separately from the nominal finished board thickness.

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

The quick check above reruns ERC, DRC, schematic parity, supplier, Gerber, STEP and firmware checks. It verifies saved field, power and thermal results against the PCB. Set `FREECAD_LIB` and `FREECAD_PYTHON` for other FreeCAD installations.

Before a release, rerun the actual solvers. From this design directory, with the environment above active and the [TI SLVMBL9A model archive](https://www.ti.com/lit/zip/SLVMBL9) saved locally, use the following command.

```sh
bash scripts/qualify.sh /path/to/slvmbl9.zip
```

[The runner](scripts/qualify.sh) copies solver inputs into a temporary directory. It checks the TI model digest and reruns 70 ngspice cases, 32 supply ramps, single-channel startup, switch continuity, DC copper, heat flow, USB fields, openEMS harnesses and 32 pickup cases. It checks fresh results against the saved release before calling the quick verifier. Use ngspice 47, KiCad 10 with Python bindings, uv, and the [prepared openEMS environment](../sim/harness/README.md#reproduction). The model archive remains outside this repository. Run with `--help` for environment overrides.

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
bash scripts/render.sh
```

The FreeCAD line uses this workstation's library path. The release was rebuilt in a separate working directory to confirm the same PCB hash. KiCad export dates can change archive hashes. Repeat the [power](../sim/power/README.md), [USB](../sim/fields/README.md) and [openEMS harness](../sim/harness/README.md) analyses before relying on a revised board. Refresh availability with the [sourcing tools](../sourcing/README.md#reproduce-the-checks) immediately before purchase.
