# Rev E5 controller · order decision

**Hold payment pending factory review and servo measurements.** The prototype order covers two assembled boards and three bare boards. Use Rev E5, assembly BOM 5, with 141 placements per assembly.

The checks below cover design files, simulation and emulated USB sessions. Initial programming, button-free updates, PWM, relay operation and temperature still require tests on the actual hardware.

[Factory questions](JLCPCB/PCBA-remarks.txt) · [Order settings](JLCPCB/README.md) · [Pulse study](sim/phase.md) · [USB installer](update/README.md) · [First unit](../BRINGUP.md)

## Before paying

1. **Check the production files and placement preview.** Verify that the 98 × 100 mm outline includes the closed slot at J1 and the [342-via mask map](sourcing/plugged-vias.png) matches the drills. The [side-entry USB-C socket](media/E5-usb.svg) sits 3.16 mm inside the external perimeter. Its 12 contact lands and four shield feet have matching mask and paste openings. The closed slot and the intact strip are in the Gerber profile. No separate panel change is requested. Check the [assembly list](JLCPCB/README.md#assembly-and-approval) and keep the WCH factory loader and default option bytes intact.
2. **Confirm finished holes, pin insertion and solder fill.** [JLCPCB's general hole tolerance](https://jlcpcb.com/capabilities/pcb-capabilities) of −0.08/+0.13 mm gives 0.97–1.18 mm on the 1.05 mm J5/J6 holes. The project's [servo header fit range](sourcing/README.md) ends at 1.07 mm. Also confirm K1/K2, J2, J3/J4 and the formed leads of F1. The nominal STEP fit cannot resolve plating or pin tolerances. Check U3/U4 split paste, mask registration and nearby ink-plugged vias. Keep all 141 exact parts.
3. **Characterize the two S2000ML servos.** Use a protected test fixture with adequate current measurement and a way to handle returned energy. Measure start, hold, fast release, reversal and braking at the plug, first unloaded and then at representative load. Record peak and RMS current, fall time, voltage and returned energy. The [servo listing](https://planet-rc.ch/sp-860010-11-surpass-brushless-hvservo-20kg-s2000ml-27kg-0-2sec-en/) gives operating voltages, leaving short transients, input current and returned energy unspecified. Obtain actual limits or leave margin. Apply [electrical and thermal checks](sim/README.md) and the [capture procedure](sim/README.md#recording-real-motion) to those measurements. The 7 A fuse and firmware cannot enforce 5 A.

## USB-C clearances

The [Gerbers](design/production/artwork-audit.txt) place both the outside profile and a separate rounded slot on the non-plated route layer. No copper enters the lower 4 mm. In the [STEP check](design/production/fit.txt) the closest component to the outside edge is C46 at 2.95 mm. J1 sits 3.16 mm inside that edge. The slot lies under the lip and stays separated from the perimeter until the two marked cuts are made on delivery. Check that the slot appears in the factory preview.

As a sensitivity check, combine 0.20 mm routing error, 0.15 mm placement shift, 0.15 mm depth variation, 1° yaw and 0.50 mm error at each cut. With a 14 mm grip, the calculated clearances remain above 2.58 mm to the outside edge for J1, 0.21 mm from the plug grip to the board and 1.32 mm on each side of the grip. These are design assumptions. Inspect the actual cut and plug fit. The test does not establish the assembler’s acceptance of internal cutouts, locator fit, solder quality or resistance to cable pulls.

## Power delivery and remaining limits

**Each output has six 22 µF capacitors.** C45/C46 sit beside L1 and C47/C48 beside L2. The parts are identical to the four at the feedback end of each output. The nominal total is 132 µF per rail. The [bias study](sim/filter.md#capacitance-under-bias) uses 42–102 µF effective. Adding more without measuring the loop and the servo input capacitance risks exceeding the [TI filter recommendations](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=18).

A [sweep of 21,816 load releases](sim/phase.md) varied the bus voltage, inductance, capacitance, switching frequency, fall time and release position. A sudden release at the beginning of the last high-side pulse produced the largest rise. Eleven selected integrations agreed with ngspice within 0.1 mV under the same assumptions.

| Release case | Peak at the converter | Margin to 7.4 V |
|---|---:|---:|
| Nominal 3 A, 12 V, 500 kHz, 60 µF | 7.121 V | 279 mV |
| 3 A, high static voltage, 12.6 V, 500 kHz, 42 µF | 7.324 V | 76 mV |
| Worst 3 A in the 400–500 kHz sweep, 9.9 V, 42 µF | **7.365 V** | **35 mV** |
| Extra sensitivity at 3 A, 9.9 V, 300 kHz, 42 µF | 7.417 V | −17 mV |
| Extra sensitivity at 4 A, 9.9 V, 400 kHz, 42 µF | 7.477 V | −77 mV |

**Braking remains unqualified.** In the worst 3 A sweep case the remaining energy is only 10.9 µJ, about 100 mA returned for 15 µs. This excludes cable ringing and motor regeneration. The converter cannot reliably sink braking energy. Its protection threshold is above 7.4 V. An ordinary TVS diode cannot hold this tight window. Use [synchronized voltage and current measurements](sim/README.md#recording-real-motion) to size a sink if needed. A larger adapter cannot absorb this energy on the isolated servo rails.

**Copper and cooling.** Both outer faces share the protected supply trunk from Q1 to the bulk capacitors and the local power path into each servo header. Stitching vias tie the faces together and connect the jack and header returns to the two inner ground planes. The [fine-grid 5 A comparison](sim/thermal.md#dc-copper-stress) predicts 239 mW total copper loss and 5.1 mV between feedback and each loaded header. These numbers exclude connector contact loss. At 30 °C ambient, sustained high current can still overheat the contacts. Leave room for airflow on both faces, measure the mating crimps and the barrel plug and reduce sustained demand if temperatures climb. Monitor the converters even when the 5 A input budget is respected.

| Thermal sensitivity at 30 °C, two continuous 3 A loads, lights off | J2 pad | Hotter J5/J6 pad | Hotter converter junction estimate |
|---|---:|---:|---:|
| 12 V input, 6.99 V, 95% efficiency, middle cooling | 79.7 °C | **83.2 °C** | 121.4 °C |
| Same load and efficiency, twice the cooling coefficient | 63.0 °C | 65.2 °C | 103.5 °C |
| Same improved cooling, 90% efficiency | 73.4 °C | 76.2 °C | **185.1 °C** |

The [thermal model](sim/thermal.md#both-servos-at-3-a-with-the-lights-off) uses 10 and 20 W/(m²·K) on both faces and finite package coupling in this comparison. [Molex](https://www.molex.com/en-us/products/part-detail/22284030) lists 80 °C as the upper operating temperature. A pad estimate is only a warning about the contact. Test the enclosure with a separately powered fan moving air over the converters and both sides of the board. No fan or duty cycle has been qualified. A temperature beyond the IC rating indicates an unusable case, even if protection later shuts the converter down.

## Checks performed offline

| Test | Result and limit |
|---|---|
| [Upload contents](design/production/artwork-audit.txt) | Matching ZIP, BOM and CPL. Zero ERC/DRC violations. Checked 83,436 drill pairs including slots and the mask clearance of 342 plugged vias. Reconstructed 90 nets, no open or short. Both USB-C orientations route correctly. Plating, solder quality and cable behaviour remain physical checks. |
| [Mechanical](design/production/fit.txt) | No nominal collisions across 141 parts. After removal of the marked strip, a Ø4 mm insulated tool path reaches BOOT with the assumed USB grip fitted. Ten 4.2 × 9 mm straight socket envelopes clear surrounding components together. Actual cables, crimp ratings and retention need a sample. |
| [USB and installation](firmware/tests/loopback.py) | Ran the production Python updater against a simulated ROM. Booted the decoded bytes in RV32 emulation. The Linux client exchanged packets with TinyUSB through a pseudo-terminal. First pairing, two updates, failed verification without reboot and paired recovery passed. Discovery, ROM replies and peripheral timing are synthetic. |
| [Interrupted connections](firmware/tests/test.c) | The tests cover outstanding replies on terminal close, late and lost ISP acknowledgements, link loss, reconnect and successful handover. |
| [Inputs and outputs](firmware/tests/execute.py) | 256 input patterns × 256 enabled NC trip masks in the native fixture. On RV32, checked all 256 patterns, all eight individual NC trips, four relay masks, two PWM registers, loss of power-good, loss of DTR and 350 ms timeout. A register value does not prove a contact switched or a servo accepted a pulse. |
| [Relay and power](sim/relay.md) | Pin orientation and driver models checked. Hot pickup, contact opening, capacitor bias, adapter foldback, motor lead voltage and temperatures still require measurements. |

## What to prove on delivery

* [Open the USB port](../BRINGUP.md#open-the-usb-port) while the board is unpowered. Start with **USB only**. Hold SW1 during connection, release it, then use the [isolated installation procedure](update/README.md#first-installation-on-an-isolated-board). No separate programmer is intended. Verify two button-free updates, both cable orientations, idle pins, cold and warm enumeration and manual BOOT recovery. A damaged application or interrupted flash can still require local assistance. Retain access to SW1. Test actual suspend current and resume on the target USB host.
* Run the [read-only input test](../BRINGUP.md#usb-only-input-test). Then qualify the controller with the servos disconnected. Verify both PWM waveforms, the actual K1/K2 contacts and power sequencing under controlled bench loads. Scope converter and plug voltage with asynchronous load releases. Neither an interlock nor a USB disconnect removes motor rail power.
* Follow the [staged bring-up](../BRINGUP.md) before attaching the mechanism. At low line the [single ring plus two 3 A loads](../../ring_light/power.md) can reach 5.147 A. Start with the lighting disconnected.

See [reproduction commands](README.md#reproduce) to repeat all software checks. The optional emulation commands access no USB hardware.
