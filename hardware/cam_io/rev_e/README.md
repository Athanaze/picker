# Camera arm USB controller · Rev E5

**Assembly BOM 5 · 98 × 100 mm · four layers · 141 parts**

[**Pre-order checks and remaining risks**](PREORDER.md) · [**JLCPCB upload kit and instructions**](JLCPCB/README.md) · [Renders and drawings](media/README.md) · [Wiring](#wiring) · [Bring-up](../BRINGUP.md) · [USB updates](update/README.md)

**Hold payment pending factory review and servo measurements.** Each S2000ML has a 6.99 V supply and buffered PWM. The two converters share a 12 V, 5 A input. The [3 A load-release sweep](sim/phase.md) peaks at 7.365 V for 400–500 kHz. A larger pulse or motor braking can still raise it above 7.4 V. At a sustained 3 A per servo, 95% efficiency and 30 °C ambient, [one modeled case](PREORDER.md#power-delivery-and-remaining-limits) reaches 83.2 °C at a header pad, above the 80 °C screening threshold.

Each axis has six output capacitors. Copper on both faces carries current along the protected supply trunk and from each converter to its servo plug. The [SHOU HAN USB-C socket](https://jlcpcb.com/partdetail/SHOUHAN-TYPE_C_16PQTWT/C5187472) takes the cable through the bottom edge beside BOOT. The 12 contact pads and four metal feet use the same top-side reflow pass. Its two plastic locating posts need no solder.

**Before first use, remove the marked strip.** J1 sits 3.16 mm inside the lower edge. The board profile includes a closed 23 × 2.4 mm slot under the socket opening and an intact 1.6 mm wide strip outside it. With both supplies disconnected, [cut at the two marks](../BRINGUP.md#open-the-usb-port). The resulting 19 mm gap accepts the [modeled 14 × 9 × 25 mm grip](design/production/fit.txt). Leave space for the cable bend and secure the lead to the chassis.

[![J1 solder pads, clearance slot and the two cuts before plugging in USB](media/E5-usb.svg)](media/E5-usb.svg)

| USB-C and BOOT | Barrel jack and switched outputs |
|:---:|:---:|
| [![USB edge and pan and tilt converters](media/E5-assembled.png)](media/E5-assembled.png) | [![12 V power entry, relays and screw terminals](media/E5-ports.png)](media/E5-ports.png) |

| What to review | Current files |
|---|---|
| Electrical and mechanical design | [Schematic PDF](design/production/schematic.pdf) · [KiCad project](design/cam_io.kicad_pro) · [PCB](design/cam_io.kicad_pcb) · [STEP](design/production/cam_io.step) · [A4 template](media/E5-mounting.svg) |
| Assembly and cost | [Upload ZIP](JLCPCB/Rev-E5-BOM5-UNPACK-FIRST.zip) · [Part placements](media/E5-references.png) · [Factory checks](sourcing/README.md) · [Ranked parts](sourcing/budget.md) · [Excel calculator](sourcing/Rev-E5-costs-BOM-5.xlsx) |
| Analysis | [Supply budget](sim/README.md) · [Heat at 30 °C](sim/thermal.md) · [Input protection](entry/README.md) · [Servo regulation](sim/filter.md) · [PWM and switches](sim/interfaces.md) · [USB fields](fields/README.md) |
| Control | [WCH firmware](firmware/README.md) · [USB installation and recovery](update/README.md) · [Python API and CAM1 commands](../firmware/README.md) |

## What the photos establish

The two servo photos show **S2000ML**, 20 KG and a maximum torque marking of at least 27 kgf·cm. The [matching standalone listing](https://www.rcwarehouse.nl/shop/1939211-surpass-hobby-s2000ml-20kg-7-4v-digital-servo-metal-gear-waterproof-cnc-for-rc-car-models-quadcopter-helicopter-robot-intelligent-robot-arm-6404) distinguishes 20 kgf·cm rated from 27 kgf·cm maximum and lists 7.4 V. [Planet RC](https://planet-rc.ch/sp-860010-11-surpass-brushless-hvservo-20kg-s2000ml-27kg-0-2sec-en/) gives a 4.8–7.4 V range. Treat **7.4 V as a provisional upper limit**. The listings do not establish a continuous torque duty cycle, stall or acceleration current, PWM input characteristics or tolerance for energy returned while braking. The current rating of a bundled motor controller cannot fill those gaps.

The [product photograph](https://imgaz2.staticbg.com/thumb/large/oaupload/banggood/images/68/84/73da3e14-3347-4d60-af79-b75510d98f99.jpg.webp) matches the model and torque markings. An [archived AliExpress title](https://ms.pricearchive.org/aliexpress.com/item/1005009140889840) also identifies S2000ML but adds no usable electrical limits.

The adapter photo shows **XSI-1205000DEX, 12.0 V DC, 5.0 A, 60.0 W**, center positive. Check the plug dimensions, lead resistance and fault protection. No private photographs are included.

## Where the power goes

```text
J2  12 V DC → F1 → Q1 → protected bus ┬→ U3 + L1 → J5 pan power
                                     ├→ U4 + L2 → J6 tilt power
                                     └→ F2 and F3 → relays → J3 and J4 lights

J1  USB-C → 3.3 V → CH32X035 → two buffered PWM signals → J5 and J6
```

* **Motor power.** Each [TI TPS56837H](https://www.ti.com/lit/ds/symlink/tps56837h.pdf) has its own inductor, capacitor banks, feedback and soft start. The 8 A chip rating exceeds the capability of the whole system. The 7 A barrel jack and 4 A male headers have separate ratings from their mating plugs. **Never wire a servo to 12 V.**
* **Voltage margin.** At high static voltage the [end-of-pulse example](sim/filter.md#load-release-at-peak-inductor-current) reaches 7.244 V. A release at the start of that pulse gives 7.324 V. The worst of [21,816 cases](sim/phase.md) leaves 35 mV and about 10.9 µJ to the provisional 7.4 V limit. Separate sensitivity runs at 300 kHz or 4 A exceed it. The circuit has no dedicated braking energy sink. Scope both the converter and the servo end of the cable.
* **Logic.** The 3.3 V MCU drives two transistor buffers. At the 6.99 V target, ordinary [simulated PWM highs](sim/interfaces.md) span 4.27–4.80 V. A low-impedance servo input or internal clamp could change those values. Both converter power-good signals feed the monitor. It cannot measure current or guarantee safe voltage.
* **Shared power.** At a hypothetical 3 A per servo and the fitted 6.99 V, [modeled 12 V demand](sim/README.md) is 3.98–4.22 A with lights off and 5.13–5.37 A with both 0.5 A loads on. At low line and high output tolerance, demand with lights can reach 6.07 A. Keep the lights disconnected for motor tests. Firmware cannot enforce this budget or detect a missed [relay pickup](sim/relay.md).

**A 6 A power supply alone is insufficient.** In the [heat study](sim/README.md#stronger-supply), a sustained 3 A load on each axis can overheat the header even with lights off. The fitted design keeps the 5 A input ceiling. The [scope capture tool](sim/README.md#recording-real-motion) summarizes real current, voltage and returned energy when bench data are available.

## Wiring

[![Port locations and pin order](media/E5-guide.png)](media/E5-guide.png)

Use the [component view](media/E5-top.png) with J2 at the top. The PCB is 98 × 100 mm with four M3 positions. Check the [A4 mounting template](media/E5-mounting.svg) at actual size. Leave both faces open to airflow. Insulate Q1’s live tab and secure cables independently.

| Port | Connection |
|---|---|
| J1 | Side-entry USB-C for data, logic power and updates. Removing USB can leave both motor supplies live. |
| J2 | Regulated, protected 12 V DC, 5.5 × 2.1 mm center positive. The board is marked 5 A maximum. Turn the source off before inserting or removing the plug. The 7 A fuse will not reliably clear a fault from a 5 A supply. [Entry checks](entry/README.md). |
| J3, J4 | Green screw terminals. From the component side, left ground and right switched positive. Normally open, powered outputs up to 0.5 A each for resistive 12 V loads within the total budget. No mains or external power feed. |
| J5, J6 | Pan and tilt. Top to bottom GND, local +6.99 V, PWM. Verify the actual cable order. Never parallel outputs or connect another regulator to either rail. |
| J7–J14 | S1–S8. Top to bottom 3.3 V through 220 Ω, ground, signal. For the [measured switch](../BRINGUP.md#measured-switch-cable), white goes to S, black to G, red insulated separately. Check continuity on each switch. Leave unused ports disabled. |

## USB installation

Use the [CH32X035G8R6 firmware](firmware/README.md), [WCH USB updater](update/README.md) and [CAM1 client](../host/cam_io.py). Identify and pair the physical unit individually. The [USB-only receipt test](../BRINGUP.md#usb-only-input-test) checks each input after installation. The [pin test](firmware/tests/netlist.py) checks all 28 MCU contacts against this schematic.

First installation uses BOOT while attaching USB. Routine updates are designed to run from the central computer without touching the board. With an intact application and pairing complete, follow the [remote update procedure](update/README.md#routine-update-and-recovery). Keep BOOT accessible for recovery after a failed update. A physical loader and data cable still need testing.

## Qualification sequence

1. **Before ordering**, determine the real peak, duration, RMS current and returned energy of each servo with its actual lead on a protected, instrumented test fixture. Start unloaded within the verified voltage range. Support the arm independently and keep clear of its travel. Record startup, simultaneous reversals, loaded holding and braking. Do not force a stall. Resolve [fabrication, price and connector questions](sourcing/README.md) and re-evaluate the budget against those measurements.
2. **On a first article**, inspect polarity, rail isolation, orientation, USB shell feet and connector solder fill. Start with USB only. Test both cable orientations, two remote updates, BOOT recovery, trips on all eight disconnected and pressed switches, host timeout, relays off and PWM disabled at reset.
3. **Use electronic loads before motors.** Bring up J2 with a current-limited source and open accessory outputs. Check converter startup, PG, unloaded voltage, ripple, both load steps and releases, USB backfeed and power sequencing. Follow the [loop and load procedure](sim/filter.md#before-connecting-the-servos). Stop before any source, contact or component limit is reached.
4. **Test one servo, then both** after the unloaded tests pass. Scope the voltage and PWM at each servo plug. Log input current and temperature at 30 °C ambient until stable for the real duty cycle. Include the jack, fuse, MOSFET, power ICs, inductors, ceramics, headers, female contacts and cables. Treat any overshoot above verified limits, sag, loss of control, unexpected movement, thermal limit, USB reset or shutdown as a failed test. Revisit the input and cooling or add a measured-energy clamp before retrying.
5. **Add lights last** within the measured reserve. The [optional camera ring](../../ring_light/README.md) uses a single output. Read the [combined power results](../../ring_light/power.md) before connecting it. Verify hot relay pickup and lamp inrush. If the adapter or board cannot support the combined case, leave J3/J4 unloaded. A separate light supply requires its own switching arrangement.

## Evidence and cost

[ERC](design/erc.txt) and [DRC](design/drc.txt) report zero violations with no waivers. The [artwork reconstruction](design/production/artwork-audit.txt) found no opens or shorts across 90 nets. The [placement checks](sourcing/README.md) reconcile 141 parts and 372 unique schematic pins. [Nominal fit](design/production/fit.txt) found zero collisions. [USB cross sections](fields/README.md) and the [power simulations](sim/README.md) document the limits of these predictions. The [thermal study](sim/thermal.md) identifies combinations that exceed temperature limits even below the 5 A input ceiling.

**Cost per populated board in USD** · [Components and fees](sourcing/budget.md) · [Calculator](sourcing/Rev-E5-costs-BOM-5.xlsx)

| Five PCBs fabricated | Estimated order | Per assembled board |
|---|---:|---:|
| Two assembled, three bare | $67.11 | **$33.56** |
| Five assembled | $100.50 | **$20.10** |

The prototype plan is two assembled boards and three bare spares. Both estimates include five boards and exclude [freight, taxes and discounts](sourcing/README.md#switzerland). Quote all three [upload files](JLCPCB/README.md) together. Confirm [F1 lead forming](entry/README.md), [K1/K2 orientation](sim/relay.md), and the closed slot in the board preview before authorizing assembly.

## Reproduce

Run from `hardware/cam_io/rev_e` in a full checkout with KiCad CLI 10.0.6, FreeCAD’s Python module, ngspice, uv and the [firmware toolchain](firmware/README.md#build-and-test). The verifier uses the checked-in fabrication files and makes no connection to hardware.

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install shapely==2.2.0 gerbonara==1.6.3 cairosvg==2.9.1 pillow==13.0.0
bash design/scripts/verify.sh
(cd firmware && uv run --no-project --python 3.12 --with unicorn==2.1.4 python tests/execute.py)
(cd firmware && uv run --no-project --python 3.12 --with unicorn==2.1.4 python tests/loopback.py)
```

From a clean worktree in `design/`, run `bash scripts/sch.sh`, `bash scripts/pcb.sh --route`, `bash scripts/export.sh`, `python3 scripts/package.py > production/artwork-audit.txt` and `bash scripts/render.sh`. Review the [plugging map](sourcing/via_map.py), rerun FreeCAD fit, [USB fields](fields/README.md#repeat-after-changing-copper), [thermal solve](sim/thermal.md#repeat) and [factory checks](sourcing/README.md#repeat) after routing changes. The [FreeCAD generator](design/scripts/models.py) rebuilds the eight local part envelopes.
