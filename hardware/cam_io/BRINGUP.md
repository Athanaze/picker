# Camera controller Rev E5 · First-board checklist

## Open the USB port

[![J1 and the two cut marks on the copper-free strip](rev_e/media/E5-usb.svg)](rev_e/media/E5-usb.svg)

1. Disconnect USB, 12 V and all other wiring. Place the board on a clean support with the USB edge towards you. The slot should be open and **REMOVE** printed on the narrow strip below it. If the slot is missing, stop.
2. Wear eye protection. Support the board close to each cut. Use a PCB nibbling tool or shears rated for 1.6 mm FR-4, with a jaw that fits the 2.4 mm slot. Cut only the strip at the two **CUT** lines, from the outer edge into the slot. The marks are 22 mm and 41 mm from the left edge in the component view. Keep the tool clear of J1. Do not bend or twist the strip off.
3. Remove the loose piece and collect debris. Check for cracks, loose fibres and damage to J1. The gap should be 19 mm wide. A straight USB plug should seat without forcing it or touching the board. Secure the cable to the frame with slack at J1.

## Inspect the assembly

**Before applying power**, check the E5 silkscreen, C45/C46 beside the pan inductor and C47/C48 beside the tilt inductor. Confirm six 22 µF output ceramics per axis. Inspect the [single row of 12 J1 pads and four flat shell feet](rev_e/media/E5-usb.svg). Confirm the mouth faces the opening and the connector sits flat. The two guide holes stay free of solder. Reject missing or bridged joints. Arrange strain relief so the USB lead cannot lever the socket.

During [load-release testing](rev_e/sim/phase.md), trigger repeatedly at different switching phases and check both ends of each servo lead. Verify the actual switching frequency at low input voltage and the largest reverse-energy pulse. Disconnect power if the verified limits are exceeded. Keep both servos off the mechanism until the actual braking, cooling and load tests pass.

[Upload kit](rev_e/JLCPCB/README.md) · [Connector key](rev_e/media/E5-guide.png) · [Placement drawing](rev_e/media/E5-references.png) · [USB installation](rev_e/update/README.md) · [Measurement procedure](rev_e/sim/README.md#recording-real-motion)

**Fabrication is on hold.** Resolve the [pre-order qualification](rev_e/README.md#qualification-sequence) and [factory review](rev_e/JLCPCB/README.md#assembly-and-approval) before commissioning a board. Record the approved plots, actual parts, board photographs, device identifiers and measurements per unit.

## Inspection and isolated USB

- [ ] With both supplies removed, check the [component positions](rev_e/media/E5-references.png), polarities, solder bridges, screw terminals and the USB-C feet and contact row. Verify the jack and mating plug fit. Insulate Q1’s exposed live tab and support both faces clear of obstructions.
- [ ] Check for shorts and unexpected continuity among USB VBUS, 3.3 V, 12 V, the two servo rails and ground. The boards share a ground return. Never connect either servo directly to 12 V.
- [ ] Leave J2, motors and accessories disconnected. Follow the [WCH USB installer](rev_e/update/README.md#first-installation-on-an-isolated-board) with a data cable. Verify both plug orientations, idle outputs, two paired updates without pressing BOOT and manual recovery.
- [ ] Check [USB-only behavior](rev_e/firmware/README.md#usb-only) including a switch press, broken cable, host disconnect, command timeout and reset. Confirm a power-good fault inhibits motion.

[![Connector guide](rev_e/media/E5-guide.png)](rev_e/media/E5-guide.png)

## USB-only input test

After installing the application, disconnect USB and keep the barrel supply, motors and accessories physically disconnected. Start with all switch ports empty. Reconnect USB normally with SW1 released. Run these commands from `hardware/cam_io` on the Linux USB host. Replace `APP_UID` with the 24 hexadecimal digits printed after installation.

```sh
python3 host/usb_bench.py --uid APP_UID
```

Repeat with the other USB-C plug orientation. Then unplug USB, attach **one released NC switch** to S1 using [the wiring below](#measured-switch-cable), restore USB and run

```sh
python3 host/usb_bench.py --uid APP_UID --switch 1
```

Follow the press and release prompts. Repeat with `--switch 2` through `--switch 8`, removing USB power before moving the switch each time. The [test](host/usb_bench.py) issues only status requests. It checks five consecutive samples per state and rejects a reported fault, power-good, active output or unexpected closed input. It cannot detect voltage on a rail that has failed to assert power-good. A pass verifies only what the MCU reports. For actual motion, explicitly set the enabled, NC and trip masks for every protected input. The host default trip mask is zero.

## Measured switch cable

Continuity tests on the sample match a changeover switch with white as common. The drawing shows the two-wire connection for S1. Repeat the checks on each additional cable with all power disconnected.

[![Normally closed two-wire connection on S1 with a separate insulated red lead](rev_e/media/E5-switch.svg)](rev_e/media/E5-switch.svg)

| Pair | Released | Pressed |
|---|---|---|
| White–black | Beep | Silent |
| White–red | Silent¹ | Beep |
| Red–black | Silent | Silent |

¹ The white–red report is interpreted as open at rest. The red–black test found no continuity in either steady position. The indicator circuit may pass current below the meter’s continuity threshold. Check plug fit and the powered logic levels separately.

| Cable | Contact | J7–J14 header |
|---|---|---|
| White | Common | S, pin 3 |
| Black | Normally closed | G, pin 2 |
| Red | Normally open | Insulate separately and leave V disconnected |

For the first check use a two-wire adapter with white and black only. The board pulls S high when the contact opens. With only S1 fitted and USB alone, run `python3 host/cam_io.py watch`. Expect `closed=1` released and `closed=0` pressed or unplugged. Confirm this with the real switch. The [changeover simulation](sim/power/changeover.cir) covers ideal contacts. The module's indicator and other circuitry can affect actual readings.

For S1 alone use `io.configure(enabled=0x01, nc=0x01, trip=0x01)`. Use 0x03 for all three masks if S1 and S2 are the only installed switches and both should stop motion. Exclude empty headers. A break in the white wire or isolated black return should trigger the same response as pressing the switch. A short from S to G can hide a press. A broken red lead is undetectable. The default CLI trip mask is zero. Verify the [interlock behaviour](rev_e/firmware/README.md#bench-checks) before attaching the arm.

## Powered checks

- [ ] Support the mechanism independently. Start with USB and no motors. Use a protected, current-limited 12 V supply and a verified 5.5 × 2.1 mm center-positive plug. Switch the source **off** before inserting or removing it. Keep the 5 A total input limit. The 7 A fuse cannot reliably clear a fault on a 5 A source. Check [F1 lead forming, voltage drop and local ambient derating](rev_e/entry/README.md#input-fuse) on the fitted board.
- [ ] With J3 and J4 unloaded, follow the [converter tests](rev_e/sim/filter.md#before-connecting-the-servos) and [firmware tests](rev_e/firmware/README.md#powered-tests-with-servos-disconnected) using electronic loads and a scope. Confirm both 6.99 V targets, power sequencing, load steps, ripple, release transients and safe PWM. Stop on an abnormal rail, unexpected motion command, missed trip or excessive temperature.
- [ ] Qualify one unloaded servo at a time before any combined test. Confirm PWM thresholds, lead polarity and motion limits at the servo. Record voltage, input and motor currents, returned energy on braking and jack, header and converter temperatures. Stop before crossing any component or cable limit. Avoid forced stalls.
- [ ] Review the [30 °C thermal study](rev_e/sim/thermal.md) and [load measurements](rev_e/sim/README.md#recording-real-motion) before increasing load. At 3 A continuous per axis the simulated header temperature can exceed 80 °C even with both lights off. A larger adapter alone cannot resolve this.

## Accessories

J3 and J4 are normally open switched 12 V outputs, ground left and positive right in component view. Verify with a small resistive test load. Check [cold and hot pickup](rev_e/sim/relay.md) at the lowest qualified VIN, release, reset and loss of USB. Verify both physical contact voltages. The MCU reads back only its commands. Stop on chatter, missed pickup or supply dips. Use at most 0.5 A per output within the shared budget. Check lamp inrush before combining lighting with motion. Never connect mains or an external feed.

A stop command disables PWM and relay drive. Servo supplies can remain live. Isolate 12 V before changing connections.
