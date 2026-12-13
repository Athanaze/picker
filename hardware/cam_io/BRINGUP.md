# Order and first power-up

**Rev B prototype.** Keep a copy of the assembled board photographs, JLCPCB placement preview, actual BOM, adapter label and measurements for each serial number. The [wiring guide](media/guide.png) shows the component side. [Assembly references](media/references.png) and the [electrical drawing](design/production/schematic.pdf) identify probe points.

[Board guide](README.md) · [Render gallery](media/README.md) · [Measured switch](#measured-switch-cable) · [USB checks](#1-inspection-and-isolated-usb) · [Power tests](#2-controlled-12-v-tests) · [Motion tests](#3-motion-and-acceptance)

## Before ordering

- [ ] **Check the operating load before placing an order.** Review the [heat map and sensitivity cases](sim/thermal/README.md). If a sustained 1.5 A per axis with accessories at 40 °C is required, revise the cooling or power stages first. If servo duty is unknown, plan an instrumented prototype and avoid assuming a continuous rating.
- [ ] Match the archive to the [latest artwork audit](design/production/artwork-audit.txt). R2 now sits at X 37.90 mm, Y 3.25 mm from the lower left. A CSV with the previous Y 2.05 mm is incompatible.
- [ ] Check the actual 12 V plug against a 5.5 mm OD / 2.1 mm ID jack. The supplied image confirms 12.0 V, 5.0 A, 60 W and the centre-positive symbol. It cannot establish plug diameter, supply ramp, short-circuit protection or cable resistance.
- [ ] Check the switch plug against 0.64 mm square pins on 2.54 mm pitch. A three-position XH-style shell may fit loosely or need an adapter. A straight 2.54 mm female tail is an alternative if the free end differs. Verify continuity at the module. Treat colours as clues. Check 3.3 V operation with a series 220 Ω resistor before relying on the onboard indicator or connecting multiple modules.
- [ ] Verify the intended travel, servo input pin order and current. The S2000ML label identifies the model but provides no usable stall-current guarantee. Confirm the loads can be supplied within the [power budget](sim/power/README.md). For equipment that must be hot-pluggable or has large braking currents, revise the power entry or braking protection first.
- [ ] Confirm mechanical fit with the [STEP](design/production/cam_io.step). Allow a clear approach from the top edge for the DC plug and light wires, and from above the board for USB, servo and limit plugs. Allow for cable bend radius and strain relief. The IRF4905 rises about 19.3 mm above the board in the STEP model. Keep its live drain tab insulated from all hardware. Preserve screwdriver access. The M3 pattern is offset.
- [ ] Unpack [cam_io_B_JLCPCB.zip](design/production/cam_io_B_JLCPCB.zip) once. Upload **cam_io_B_gerbers.zip** intact. Expect 98 × 90 mm, two layers, 1.6 mm FR-4, 1 oz, green solder mask, white legend and lead-free HASL. Request top-side Economic PCBA. Upload **bom_jlcpcb.csv** and **cpl_jlcpcb.csv** in assembly. Inspect the drill view for all seven plated slots, including four USB shell slots.
- [ ] Select factory assembly of all through-hole parts and placement confirmation. Require all 134 fitted references across 36 codes. Check the [supplier review](sourcing/README.md), especially the exact USB4145-03-0230-C part, its two locator holes and soldering of all four through-hole shell stakes in addition to the 16 surface contacts. Confirm J2–J4 fit the factory tooling. Stop for missing lines, substitutions, connector angle changes, incorrect holes or clipped outline. The catalog snapshot cannot confirm the live quote.
- [ ] For Swiss delivery start with [two assembled boards and the delivered-price check](sourcing/switzerland.md). The [estimate](sourcing/budget.md) separates known fees from uncertain charges. Check the final amount including bare boards, shipping and taxes before paying. No parts need to be bought separately if all placements are accepted. The MCU ships blank.

## What to have on hand

Use the existing 12 V adapter after checking its plug, the two S2000ML leads and the optional limit modules. Supply one data-capable USB-C cable matching the computer. Use insulated mounting hardware, strain relief, and suitable stranded wire for each optional light. For the KF350 terminals use the [supplier's strip length and wire limits](sourcing/README.md#connector-and-harness-checks). For initial testing use a multimeter, current-limited adjustable supply, oscilloscope and controllable dummy loads. USB programming needs only the data cable and host software.

## Measured switch cable

Continuity tests on the sample match a changeover switch with white as common. The drawing shows the two-wire connection for S1. Repeat the checks on each additional cable with all power disconnected.

[![Normally closed two-wire connection on S1 with a separate insulated red lead](media/switch.svg)](media/switch.svg)

| Pair | Released | Pressed |
|---|---|---|
| White–black | Beep | Silent |
| White–red | Silent¹ | Beep |
| Red–black | Silent | Silent |

¹ The white–red report is interpreted as open at rest. The red–black test found no continuity in either steady position. The indicator circuit may pass current below the meter’s continuity threshold. Check plug fit and the powered logic levels separately.

| Cable | Contact | Rev B header |
|---|---|---|
| White | Common | S, pin 3 |
| Black | Normally closed | G, pin 2 |
| Red | Normally open | Leave insulated for two-wire use. For verified three-wire use, V, pin 1 through 220 Ω |

For the first check use a two-wire adapter with white and black only. The board pulls S high when the contact opens. With only S1 fitted and USB alone, run `python3 host/cam_io.py watch`. Expect `closed=1` released and `closed=0` pressed or unplugged. Confirm this with the real switch. The [changeover simulation](sim/power/changeover.cir) covers ideal contacts. The module's indicator and other circuitry can affect actual readings.

For S1 alone use `io.configure(enabled=0x01, nc=0x01, trip=0x01)`. Use 0x03 for all three masks if S1 and S2 are the only installed switches and both should stop motion. Exclude empty headers. A break in the white wire or isolated black return should trigger the same response as pressing the switch. A short from S to G can hide a press. A broken red lead is undetectable. The default CLI trip mask is zero. Verify the [interlock behaviour](firmware/README.md#bench-checks) before attaching the arm.

## 1. Inspection and isolated USB

[![Component-side inspection guide with power, return and signal pins labelled](media/guide.png)](media/guide.png)

1. Leave all connectors empty. Check for reversed components, bridges at U1 and J1, polarity at D2 and D5–D8, C20 negative to GND, the gate end of Q1 at pin 1 and the tab facing the servo headers. Verify solder on all through-hole leads and shell anchors. Check D8 band to VIN. With both supplies disconnected verify Q1 tab to F1 output, Q1 source to C20 positive and no tab contact with the chassis. Check continuity between J2 centre and F1, sleeve and ground with an **unpowered** mating plug. Verify no persistent shorts from VBUS, 3V3, VIN or either servo rail to ground or between rails. Capacitors can cause a transient reading.
2. Connect USB alone through a current-monitored port. Capture VBUS and 3.3 V during attachment. Verify the complete application stays within its 100 mA USB budget including the switch modules when fitted. Measure about 3.3 V at S1 V relative to S1 G with no module attached. Verify zero usable power at J5/J6 centre pins and at the screw terminals. Disconnect for unexpected current, heating or rail voltage.
3. Perform the [one-time installation](firmware/README.md#first-installation-and-recovery) with BOOT held during USB insertion. Release BOOT before flashing. Save the camera’s full 24-digit application UID. Verify automatic restart after readback. Use a USB-C to USB-C data cable and test both plug orientations at J1. Repeat a full write, readback and return to the application in each orientation on the actual robot host. Save the UID and verify it remains unchanged. Enumeration alone can miss [ROM transfer errors](firmware/README.md#what-the-update-checks). Leave option bytes and read protection unchanged.
4. Run `python3 host/cam_io.py status` from this directory. Expect disarmed outputs, zero commanded pulse widths and no actuator power. Run `python3 host/cam_io.py watch`. Short **G to S** briefly on one empty input at a time. Never jumper V. Verify the corresponding closed bit, then attach one electrically verified switch at a time with power off. Record the rest and pressed states. Choose the normally closed mask from those observations. For the two-wire sample, check that unplugging gives the same open reading as pressing it. Exit `watch` with Ctrl+C. This verifies the contact state only. The stop test requires a configured, armed board and both rails in step 2 below.

### Qualify the remote update path

Keep 12 V disconnected for these checks. Use the intended robot host, account, cable and hub. Log each result with the board UID.

- [ ] Close `watch` and run the [SSH update](firmware/README.md#unattended-updates) from the laptop twice. Leave BOOT and RESET untouched. Confirm a verified readback each time, the same application UID on the same physical port and idle status even if Linux changes the tty number.
- [ ] Repeat with the hand running its normal firmware. Confirm that hand telemetry remains available. Do not update two STM32 boards at once.
- [ ] Check physical recovery separately. Hold BOOT, tap RESET and release BOOT. Without disconnecting USB, use [`--resume` with the saved camera UID](firmware/README.md#interrupted-updates). The application must return disarmed. Avoid deliberate power interruptions during writes.

## 2. Controlled 12 V tests

1. Support the arm independently and keep both servos and loads disconnected. **Turn the supply off before connecting or removing J2.** The input is reverse-polarity protected but has no controlled hot-swap or braking clamp. The low-impedance live insertion model drew up to 89 A. The clamp limits the gate voltage. Inrush still flows through the body diode. The fuse cannot guarantee protection against that pulse. Even a connected adapter with a fast rise can enter current limit. See the [adapter ramp sweep](sim/power/README.md#adapter-rise-time).
2. Start with the adjustable supply and a slow ramp, a conservative current limit and no external load. Scope C20 positive to ground and each servo centre pin to its own return. Measure Q1 gate relative to source with a differential probe. Never ground a scope lead to the live tab or VIN. Check for overshoot, repeated restarts, excessive current or heating. Expect approximately 6.0 V on both outputs when regulated. The calculated steady-state reference and divider range is 5.76–6.28 V, before wiring losses. Reject abnormal startup or readings outside the actual servo specification. With USB absent verify that PWM stays low, contacts are open and USB VBUS stays unpowered.
3. Connect USB. Confirm `power=1` after both rails rise. A coarse transistor monitor can assert below 6 V. Use the scope to judge regulation. Verify both relay outputs and both pulse lines remain off before the first command. With servos and accessories still disconnected, repeat the remote update while scoping both PWM lines and checking both relay outputs. Reject any spurious pulse, contact closure or spontaneous re-arming during the transition to ROM or the restart. The 6 V rails stay powered.
4. Follow the [unloaded command tests](firmware/README.md#bench-checks). Verify 50 Hz on each PWM pin, positive pulses at the requested widths and a high level around 4.9 V into a high-impedance probe. With both servos still disconnected, use the S1 normally closed example. Start released, press S1 during the pulse train and check both outputs stop. Repeat by unplugging the S1 contact while both pulses are present. Verify neither output restarts on its own. Exercise one relay at a time with a small known 12 V resistive load. Verify GND on the left and switched positive on the right looking down as in the guide. Verify that the other output stays off.
5. Force a trip, stop commands, unplug USB and cycle actuator power separately, using dummy loads. Confirm pulse and relay commands clear on each fault, including host silence beyond 350 ms. Check that power restoration alone cannot restart a move. Mechanical release and servo response have their own delays. A servo that loses pulses may hold or release. A welded contact cannot be detected by this board.
6. At room temperature in open air with the lights off, use 0.25 A electronic loads on one channel at a time and then both. Confirm startup, regulation and thermal stabilization before trying 0.50 A. Repeat with small accessory loads and log the [measurement points](sim/thermal/README.md#first-board-validation), mated barrel plug voltage drop, C20 ripple, and both RMS and peak currents. The [ripple sweep](sim/power/README.md#c20-ripple-sensitivity) includes brief overloads. Do not deliberately stall a servo or short an output.
7. Do not resume the old 1.5 A continuous target. Check each part against its temperature-dependent rating. Use F1's local air temperature and the resettable fuses' hot hold currents. Keep converter junction estimates comfortably below 125 °C. Repeat unloaded startup with the actual adapter connected before applying AC power. Check both rails together and repeat thermal qualification in the intended housing.

## 3. Motion and acceptance

Fit one unloaded servo at a time with horns or linkages clear. Find each safe pulse range in small steps and set software limits inside that range. Verify direction and interlocks before fitting the mechanism. Progress to one axis under load and then both, with an independent way to cut actuator power. Record scope traces during reversal, deceleration, shutdown and simultaneous light switching. The calculated nominal energy margin from 6.014 V to 7.4 V is only 0.40 mJ in the effective output capacitors. Stop if there is overshoot, unexplained motion, a false switch, USB reset, excessive temperature or a current-budget violation.

Route each servo supply next to its return. Separate servo wiring from end switches. Twist switch signal and return where practical. The [harness results](sim/harness/results.md) motivate this routing but cannot predict the complete assembled robot.

Keep the first board out of unattended service until these checks pass. Switch inputs, USB commands and software shutdown are operational controls. Provide independent protection wherever motion, force or a falling load could injure someone.
