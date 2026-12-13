# Camera ring light · Rev A

**150 mm clear opening · 190 mm outside diameter · 4000 K neutral white · one switched 12 V output**

[Assembly files](fabrication) · [Cost breakdown](costs.md) · [Schematic](schematic.pdf) · [Full-size mounting template](media/fit.pdf) · [Optional diffuser](diffuser) · [KiCad](ring.kicad_pro) · [STEP](ring.step)

[![KiCad render of the 72-LED ring with a keyed XT60 connector](media/assembled.png)](media/assembled.png)

**Prototype for engineering review.** The calculated load is 0.299 A at 12 V and 0.453 A in the highest intact stress case. Verify the finished ring on a current-limited supply before using a [camera controller](../cam_io/rev_e/README.md) output. No physical unit has been measured. Factory acceptance of the cutout, soldering and placement is pending.

## Light for the camera

The 20 mm band carries 72 evenly spaced [Honglitronic HR6 emitters](https://jlcpcb.com/partdetail/C516132) on a 180 mm circle. The [manufacturer sheet](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132) lists 3800–4250 K, 120° and minimum Ra 95 at 60 mA. The sheet is marked under development. At our estimated 12.45 mA per emitter, check the actual tint, colour rendering and brightness with a reference target. R9 is unspecified. This matters for red fruit.

The [bare-ring model](performance.md) estimates **349 lm** and **1040 lux** on axis 30 cm away at 12 V measured at the ring. Start with the bare board. Lock the camera exposure and white balance. Check a glossy subject for distracting individual reflections. If needed, try the [small stepped coupon](diffuser/coupon.stl) before printing [the entire diffuser](diffuser/diffuser.stl). Check the exposure and colours again with the cover installed.

| Component side | Mounting and wiring |
|---|---|
| [![Component locations](media/top.png)](media/top.png) | [![A4 1 to 1 mounting template](media/fit.svg)](media/fit.pdf) |

Use four M3 mounting points at 45° increments from the axes, 90° apart on a 161 mm circle. Leave the centre clear. Support the PCB near the plug while mating. Use strain relief and verify actual plug dimensions. The [optional diffuser](diffuser/README.md) mounts on 9 mm spacers with about 8.3 mm optical clearance. Keep air paths open on both faces.

For a moving mount, weigh the ring, cover, fasteners and suspended cable together. **Every extra 50 g at 50 cm adds 2.5 kgf·cm** of static pitch torque when horizontal. The [boom calculations](../mechanical/cam_arm_hyperboloid/README.md) use camera-only payload examples. Confirm balance and servo load before adding the ring to the arm.

## Connect one output

With power disconnected, use an **XT60 female pigtail** between the camera board and the upright [XT60PB-M](https://jlcpcb.com/partdetail/Changzhou_AmassElec-XT60PB_M_GY/C19268037). Check continuity, the moulded marks on both housings and the terminal voltage before mating. The ring has no reverse-polarity protection. Never use an unregulated battery simply because its plug fits.

| Camera board, looking at the component side with J2 at the top | Ring, looking at the LEDs with J1 at the top |
|---|---|
| J3 **or** J4 right terminal, switched +12 V | J1 pin 1, flat end on the right, marked + |
| Same output, left terminal, ground | J1 pin 2, chamfered end on the left, marked − |

Leave the other output disconnected during testing. Never parallel the relays. The 0.5 A per-output limit and shared 5 A input budget both apply. Neither board enforces the 0.5 A limit. The 24 strings each contain three series LEDs and an independent 300 Ω ballast resistor. There is no PWM controller or dimmer. Use the relay for on/off control only.

1. Inspect polarity and all 24 groups. Start with a protected supply at zero volts with the limit set below 0.5 A. Increase to 12 V. Check that all 72 emitters light evenly. Stop if current limits, a string is dark or a part heats abnormally.
2. Measure cold and thermally settled current across the intended regulated supply range, including any high-line condition up to 12.6 V. Check the voltage across each 300 Ω resistor. A typical 3.74 V indicates about 12.5 mA. Multiple shorted LEDs in a string can overheat a resistor even below the total current limit.
3. Check pad, package, connector and cover temperatures in the final mounting at 30 °C ambient. The [copper model](thermal.md) predicts hot spots under restricted airflow. Verify thermal margin on the prototype before sustained operation.
4. On Rev E2, qualify the servos first with the lights disconnected. Verify [relay pickup and release](../cam_io/rev_e/sim/relay.md) cold and hot. Add the ring only within the measured reserve. [Shared supply simulations](power.md) reach **5.14 A** at low line with two continuous 3 A servo loads and 90% assumed efficiency. That case exceeds the adapter rating. Monitor the ring voltage and image brightness through real arm movements. Cable losses and bus sag reduce light output.

## Order review

The estimate for five PCBs is **$45.35 with two populated** or **$51.11 with all five populated**, before freight and taxes. The additional three assemblies cost about $5.76 in total. See [materials, assembly, substrate and segmentation costs](costs.md). These estimates exclude a mating cable. Verify the live quote for this shape.

The [fabrication folder](fabrication) contains exactly three machine inputs. Submit as its own PCB design. The camera board uses a different stack and different files.

| Field | File | Expected preview |
|---|---|---|
| PCB fabrication | [Gerbers.zip](fabrication/Gerbers.zip) intact | 190 mm round, 150 mm centre routed out, eight Gerbers and two drills |
| Assembly BOM | [BOM.csv](fabrication/BOM.csv) | 3 codes, 97 placements, no substitutions |
| Assembly CPL | [CPL.csv](fabrication/CPL.csv) | Top, mm, lower-left datum, fractional angles |

* Use a single two-layer **1.6 mm green FR-4** PCB, 1 oz copper, lead-free HASL, white silkscreen, tented vias and full electrical test. Both metal-core options require a different design. Use Economic assembly, top only, lead-free, including wave assembly of J1. Request confirmation of production files and component placement.
* Have JLCPCB review handling of the [irregular outline](https://jlcpcb.com/help/article/pcb-dimensions), internal routing and any temporary panel supports. Confirm the three existing Ø1.152 mm [tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order) and four Ø3.2 mm mounting holes. Confirm the clear aperture in the proof. Ø150 mm is nominal. Allow manufacturing tolerance for anything that must pass through.
* Review **all LED rotations** on the [component view](media/top.png). The wide land, white bar and chamfer identify cathode 1, counterclockwise of each LED centre. D1 is just clockwise of the connector. D1–D3 form string 01 with R1. Continue clockwise in groups of three. The [HR6 drawing, p. 2](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=2) gives a 2.33 × 2.38 mm cathode land, a 1.10 × 2.38 mm anode land and 0.50 mm gap. The CPL origin is the land-pair midpoint. The housing centre is displaced 0.3075 mm toward the cathode. Confirm the assembler preserves this offset. The R1206 pad-centre pitch is 2.96 mm.
* The [Amass drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2312211037_Changzhou-Amass-Elec-XT60PB-M-G-Y_C19268037.pdf) specifies 7.2 mm pitch and Ø4.0 mm holes. Supplier CAD uses larger holes. Check actual lead fit, solder fill on both power pads, orientation, mating force and cable clearance before approving. Models are nominal envelopes.

## Reproduce

[Verification results](verification.txt) cover ERC, DRC, the independent schematic topology and supplier projections, reconstructed Gerber connectivity, ngspice operating points, nominal fit and printable meshes. [SHA-256 manifest](release.sha256) ties the three upload files, renders, source CAD and print files together. No tests require a connected device.

Run from this directory in the full repository. Use KiCad CLI 10.0.6, FreeCAD 1.1, ngspice and uv. The checks reuse the [KiCad file parser](../cam_io/rev_e/design/scripts/sexp.py).

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install shapely==2.2.0 gerbonara==1.6.3 cairosvg==2.9.1
bash verify.sh
uv run thermal.py
```

The [LED, resistor and XT60 model generator](parts/models.py) rebuilds nominal envelopes using FreeCAD. Refresh the PCB fills, schematic export, STEP, renders, template, Gerbers, placement data, analyses and manifest after CAD changes. Keep cost estimates and supplier checks tied to the same parts.
