# Rev E2 controller · order decision

**Hold the two assembled prototypes pending factory review and servo measurements.** The order files still specify BOM 3 and 6.99 V. A model of an abrupt 3 A load release now crosses the provisional 7.4 V servo ceiling. At sustained high loads, connector temperatures can exceed their limits even below the adapter's 5 A rating. No physical unit has been programmed or tested.

[Factory questions](JLCPCB/PCBA-remarks.txt) · [Order settings](JLCPCB/README.md) · [Pulse study](sim/phase.md) · [USB installer](update/README.md) · [First unit](../BRINGUP.md)

## Before paying

1. **Request a manufacturing review.** Use the [assembly remarks](JLCPCB/PCBA-remarks.txt) and [plugged-via map](sourcing/plugged-vias.png). Get confirmation of placement and production files. J1 needs all 16 contacts and four shell joints. Its 1.35 mm tabs end about 0.25 mm inside the 1.6 mm board. The tabs have no paste. Ask how the assembler will solder and inspect them. If the assembler cannot do it, stop and change J1 or the assembly process. Ensure the WCH factory loader and default option bytes remain intact.
2. **Confirm finished holes, pin insertion and solder fill.** [JLCPCB's general hole tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) of −0.08/+0.13 mm gives 0.97–1.18 mm on the 1.05 mm J5/J6 holes. The project's [servo header fit range](sourcing/README.md) ends at 1.07 mm. Also confirm K1/K2, J2, J3/J4 and the formed leads of F1. The nominal STEP fit cannot resolve plating or pin tolerances. Check U3/U4 split paste, mask registration and nearby ink-plugged vias. Keep all 137 exact parts.
3. **Characterize the two S2000ML servos.** Use a protected test fixture with adequate current measurement and a way to handle returned energy. Measure start, hold, fast release, reversal and braking at the plug, first unloaded and then at representative load. Record peak and RMS current, fall time, voltage and returned energy. The [servo listing](https://planet-rc.ch/sp-860010-11-surpass-brushless-hvservo-20kg-s2000ml-27kg-0-2sec-en/) gives operating voltages, leaving short transients, input current and returned energy unspecified. Obtain actual limits or leave margin. Apply [electrical and thermal checks](sim/README.md) and the [capture procedure](sim/README.md#recording-real-motion) to those measurements. The 7 A fuse and firmware cannot enforce 5 A.

### What changed in the power review

The [TI converter](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=12) uses a timed high-side pulse. The same 3 A release can leave more energy in the output when it happens early in that pulse. The [3,030 timing cases](sim/phase.md) include the following local rail peaks. Seven selected cases agreed with a separate ngspice integration within 0.1 mV.

| Assumptions | Release at turn-off | Release at turn-on |
|---|---:|---:|
| Nominal, 40 µF effective | 7.099 V | 7.185 V |
| High static voltage, 28 µF effective | 7.302 V | **7.420 V** |
| Same high static voltage, 41 µF effective | 7.247 V | 7.329 V |
| 10.5 V local bus and longer pulse, 28 µF | 7.299 V | **7.476 V** |

These are sensitivity cases with assumed effective capacitance, load slew and switching timing. A slower current fall or more capacitance can reduce the peak. Motor regeneration and cable ringing could raise it. The earlier 7.302 V result holds only for a release at switch turn-off. The fitted bank has no guaranteed measured minimum at bias. To retain 6.99 V, evaluate additional effective capacitance within TI's stability range and size any energy sink from measured braking. Verify the loop, startup and thermal performance after changes. A lower nominal rail would also need a torque check. Neither change has been made.

## Checks performed offline

| Test | Result and limit |
|---|---|
| [Upload contents](design/production/artwork-audit.txt) | Matching ZIP, BOM and CPL. Zero ERC/DRC violations. Reconstructed 90 nets, no open or short. Both USB-C orientations route correctly. Plating, solder quality and cable behaviour remain physical checks. |
| [Mechanical](design/production/fit.txt) | No nominal collisions across 137 parts. A Ø4 mm insulated tool path reaches BOOT with the assumed USB grip fitted. Ten 4.2 × 9 mm straight socket envelopes clear surrounding components together. Actual cables, crimp ratings and retention need a sample. |
| [USB and installation](firmware/tests/loopback.py) | Ran the production Python updater against a simulated ROM. Booted the decoded bytes in RV32 emulation. The Linux client exchanged packets with TinyUSB through a pseudo-terminal. First pairing, two updates, failed verification without reboot and paired recovery passed. Discovery, ROM replies and peripheral timing are synthetic. |
| [Interrupted connections](firmware/tests/test.c) | Fixed a stale status reply after a terminal closed with an outstanding transmission. Fixed a separate race accepting an ISP acknowledgement at the timeout boundary. The new tests cover late and lost acknowledgements, link loss, reconnect and successful handover. |
| [Inputs and outputs](firmware/tests/execute.py) | 256 input patterns × 256 enabled NC trip masks in the native fixture. On RV32, checked all 256 patterns, all eight individual NC trips, four relay masks, two PWM registers, loss of power-good, loss of DTR and 350 ms timeout. A register value does not prove a contact switched or a servo accepted a pulse. |
| [Relay and power](sim/relay.md) | Pin orientation and driver models checked. Hot pickup, contact opening, capacitor bias, adapter foldback, motor lead voltage and temperatures still require measurements. |

## What to prove on delivery

* Start with **USB only**. Hold SW1 during connection, release it, then use the [isolated installation procedure](update/README.md#first-installation-on-an-isolated-board). No separate programmer is intended. Verify two button-free updates, both cable orientations, idle pins, cold and warm enumeration and manual BOOT recovery. A damaged application or interrupted flash can still require local assistance. Retain access to SW1. Test actual suspend current and resume on the target USB host.
* Run the [read-only input test](../BRINGUP.md#usb-only-input-test). Then qualify the controller with the servos disconnected. Verify both PWM waveforms, the actual K1/K2 contacts and power sequencing under controlled bench loads. Scope converter and plug voltage with asynchronous load releases. Neither an interlock nor a USB disconnect removes motor rail power.
* Follow the [staged bring-up](../BRINGUP.md) before attaching the mechanism. At low line the [single ring plus two 3 A loads](../../ring_light/power.md) can reach 5.147 A. Start with the lighting disconnected.

See [reproduction commands](README.md#reproduce) to repeat all software checks. The optional emulation commands access no USB hardware.
