# Camera ring light · Rev B

**Order five identical boards and have JLCPCB populate all five. Together they make one light.**

150 mm opening · 190 mm outside diameter · 75 neutral white LEDs · one switched 12 V output

[Soldering setup](#hold-the-boards-for-soldering) · [Wire connections](#join-the-five-sections) · [Order files](fabrication) · [Cost](costs.md) · [Wiring template](media/fit.pdf) · [Mount and diffuser](diffuser) · [Schematic](schematic.pdf) · [KiCad](ring.kicad_pro) · [One sector in STEP](ring.step)

[![LED side of the assembled ring with its printed hoop and ten nylon screws](media/assembled.png)](media/assembled.png)

*CAD view from the LED side. The teal hoop, gold spacers and white fasteners are colour-coded for assembly. Wire shapes and hardware are illustrative.*

The [manufacturing estimate](costs.md) is **CHF 18.90 for the complete set** before freight and taxes. An eligible $6 assembly coupon brings it to CHF 13.66. JLCPCB [restricts coupons on combined orders](https://jlcpcb.com/help/article/how-do-i-use-a-coupon-for-my-order). The soldering required at home is eight short wires and one power lead.

**Prototype awaiting bench tests and factory review.** The calculated current is 0.311 A at 12 V and 0.472 A in the high-draw case. The light uses resistors to set the current. It has no hard 0.5 A limiter or reverse-polarity protection. Measure it on a protected bench supply before connecting the controller.

## Order one section five times

Use the three files in [fabrication](fabrication) together in one job. The uploaded artwork, BOM and placements describe **one** section. Set **PCB quantity 5, assembly quantity 5, one design, single PCB, top-side Economic assembly**. Let the factory arrange the boards for production.

| Input | Expected preview for one PCB |
|---|---|
| [Gerbers.zip](fabrication/Gerbers.zip) | One curved board, about 81.73 × 81.73 mm across the file axes, eight Gerbers and two drill files |
| [BOM.csv](fabrication/BOM.csv) | 15 × [C516132](https://jlcpcb.com/partdetail/C516132) and 5 × [C17887](https://jlcpcb.com/partdetail/18575-1206W4F3000T5E/C17887) |
| [CPL.csv](fabrication/CPL.csv) | 20 top-side placements, mm from lower left, fractional angles |

Choose **1.6 mm two-layer green FR-4**, 1 oz copper, lead-free HASL, white legend, tented vias and full electrical test. Both copper layers and plated vias are used. The [drill and copper check](verification.txt) measures 0.29986 mm minimum clearance at the mounting holes against [JLCPCB’s 0.20 mm minimum](https://jlcpcb.com/capabilities/pcb-capabilities). The four back pads take wires after delivery. They have no paste or component placements. There is no through-hole assembly.

| Top · parts fitted by JLCPCB | Rear · wire pads at both ends |
|---|---|
| [![Sector with fifteen LEDs and five resistors](media/top.png)](media/top.png) | [![Outside pads marked plus and inside pads marked minus](media/rear.png)](media/rear.png) |

Request placement confirmation. Check the following before releasing production.

* Review the [curved board outline](https://jlcpcb.com/help/article/pcb-dimensions), temporary supports and final price. Keep two Ø3.4 mm mounting holes and three Ø1.152 mm [tooling holes](https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order) per section. The closest component body is at least 2.90 mm from an edge in the artwork check. JLCPCB [requires 2.5 mm](https://jlcpcb.com/help/article/terms-and-conditions-of-jlcpcb-assembly-service).
* Verify **all 15 LED rotations** against the top view. D1 is at the left, next to the 01 group. The wide land, white bar and housing chamfer mark cathode 1, counterclockwise of each LED centre. D1–D3 share R1. Continue clockwise in groups of three.
* The [HR6 drawing, page 2](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=2) gives 2.33 × 2.38 mm and 1.10 × 2.38 mm lands with a 0.50 mm gap. CPL positions are land-pair midpoints. The housing centre is 0.3075 mm closer to the cathode. Confirm this offset in the proof. Match the exact LED code and avoid substitutions.

## Hold the boards for soldering

**Use the printed hoop as the fixture.** Leave the power disconnected. Set the screw heads on a flat, heat-resistant, nonslip mat. The LEDs face the mat and all twenty wire pads face up. Fit the diffuser only after soldering and testing.

[Print the hoop](diffuser/alignment.stl) · [Print ten short spacers](diffuser/spacer-3.stl) · [Fasteners and print settings](diffuser/README.md) · [A4 positioning template](media/fit.pdf)

| 1 · Set up the hoop | 2 · Fit the boards |
|---|---|
| [![Ten screws stand upright through the teal hoop with gold spacers on top](media/fixture.jpg)](media/fixture.jpg) | [![Two sections loosely secured, with six posts still free for the other three boards](media/first-boards.jpg)](media/first-boards.jpg) |
| Fit a washer under each screw head. Pass ten M3 × 12 mm nylon screws up through the hoop. Slide one **3 mm spacer** onto each screw. | Lower each PCB over a **wide pair** of screws, 57.7 mm apart. Each notch on the hoop marks a seam. Add a washer and nut at each hole and leave them loose. |

[![Two arrows show the fifth board sliding down over its screws, with the solder pads facing up](media/lower-board.jpg)](media/lower-board.jpg)

**3 · Align and steady the ring.** Centre each gap over a notch. Leave about 0.63 mm between boards at the inner edge and 0.80 mm at the outer edge. Finger-tighten opposite nuts in turn. Check that the ring sits flat without rocking, the LEDs clear the mat and all spacers sit flat. The hoop supports the boards while the wires flex.

[![Fastener cross-section with pads up, showing the 3 mm spacers for soldering and 12 mm spacers for the optional diffuser](media/fasteners.svg)](media/fasteners.svg)

Use the left-hand stack for soldering. The right-hand stack shows the optional cover. Check screw engagement with the actual washers and nuts.

## Join the five sections

Rotate the assembly so the power cable exits at the top. **A–E are positions in this rear view.** All five boards are identical. The [full-size wiring guide](media/fit.pdf) uses the same orientation. Print it on A4 at 100% and check its 100 mm scale.

[![Rear view of the ring on the hoop. A at upper left takes power. Four pairs of jumpers lead through B, C and D to E at upper right. Tape holds the cable to the mat.](media/wired-ring.jpg)](media/wired-ring.jpg)

| Four seams · bridge both rails | Top seam · feed A only |
|---|---|
| [![Red wire joins the outer plus pads, black wire joins the inner minus pads](media/bridge.jpg)](media/bridge.jpg) | [![The two feed wires terminate on the left board. Both right-hand pads are unused.](media/feed.jpg)](media/feed.jpg) |
| Join **A–B, B–C, C–D and D–E**. On each seam connect outer **+ to +** in red and inner **− to −** in black. | **Leave E–A open.** Solder the cable to A on the left. Insulate the two exposed pads on E after inspection. They are live when powered. |

1. Cut eight flexible insulated jumpers to suit the roughly 7.5 mm pad-centre spacing. Leave a small arch in each wire. Keep the hot tip clear of the plastic and avoid pressing on the unsupported board edges.
2. Tape the insulated feed cable to the mat with a little slack while soldering. Add permanent strain relief on the mount before removing the tape. For a detachable lead, fit one keyed XT60 pair inline with recessed contacts on the powered side.
3. With the supply disconnected, check continuity from A to E on each rail. Make sure the rails are isolated from each other and inspect every joint for bridges. Verify the cable polarity before connecting one controller output. Never parallel the outputs.

| [Rev E5 controller](../cam_io/rev_e/README.md), component side, J2 at top | Board A, rear |
|---|---|
| J3 **or** J4 right terminal, switched +12 V | Outer pad, marked +, pin 1 |
| Same output, left terminal, ground | Inner pad, marked −, pin 2 |

The two conductors carry power down the chain. Electrically all five sections are in parallel. Each section has five strings, each with three series LEDs and a 300 Ω resistor. Use the relay for on/off control. The [wiring model](power.md) includes both rails, the four seams and the first jumper’s higher current.

## Check the prototype

* **Power.** Start with a current-limited supply at zero volts and the limit below 0.5 A. Ramp up to a regulated 12 V. One sector typically draws 62 mA and the full set about 311 mA. Check that all 25 groups light evenly. Stop on a current limit, hot joint or dark group. Measure current after warm-up and check voltage at the last board. Low-current LED voltage has no guaranteed minimum in the supplier sheet. The [0.472 A stress result](performance.md) leaves just 28 mA of calculated margin.
* **Temperature.** Leave both faces ventilated. At 30 °C ambient the [thermal model](thermal.md) puts the hottest board spot at 52 °C with typical power and open airflow. High draw with weak cooling reaches 97 °C. Verify pad, package and plastic temperatures under sustained load in the final mount. The model does not qualify LED junction temperature.
* **Shared supply.** Qualify the servos with the light disconnected first. Verify [relay pickup and release](../cam_io/rev_e/sim/relay.md) cold and hot. The [combined model](power.md) reaches **5.147 A** at low line with two continuous 3 A servo loads and 90% efficiency. This exceeds a 5 A adapter. Add the light only with measured headroom for movement and braking. Check for brightness variation during motion.
* **Balance.** [Estimated moving mass](mass.md) is 67 g exposed or 78 g with diffuser including fasteners and a cable allowance, excluding the camera and attachment bracket. At 50 cm horizontal reach that adds about 3.33 or 3.91 kgf·cm to the [camera arm](../mechanical/cam_arm_hyperboloid/README.md). Weigh the finished assembly and verify balance before mounting.

## Decide whether to diffuse

The [LED data sheet](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132) lists 3800–4250 K, 120° and minimum Ra 95 at 60 mA. The sheet is marked under development. R9 is unspecified. Our typical current is 12.45 mA per emitter. The [optical model](performance.md) estimates **364 lm** bare and about **1080 lux** on axis at 30 cm with 12 V at the ring.

Start with exposed LEDs. Lock exposure and white balance and photograph a colour target and a glossy subject. If points of light appear in reflections, try the [stepped ABS sample](diffuser/coupon.stl) about 11 mm above the LEDs. For the full [diffuser](diffuser/diffuser.stl), change to **12 mm spacers** and retest colour, exposure and temperature. Keep the perimeter open.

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

The [LED and resistor model generator](parts/models.py) rebuilds nominal envelopes using FreeCAD. Refresh the PCB fills, schematic export, STEP, renders, template, Gerbers, placement data, analyses and manifest after CAD changes. Keep cost estimates and supplier checks tied to the same parts.
