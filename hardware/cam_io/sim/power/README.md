# Camera arm power and I/O verification · Rev C

**Switch off and discharge the 12 V supply before inserting or removing the centre-positive barrel plug.** Check [plug fit and polarity](../../sourcing/README.md#connector-and-harness-checks) before [first power-up](../../BRINGUP.md#2-controlled-12-v-tests). Use regulated 12 V with current limiting, a 5 A ceiling and short leads. Keep the two servo supply pins separate. USB powers the logic and shares ground with the 12 V circuit. Disconnecting USB or updating firmware leaves both 6 V rails powered while 12 V is present. A PC ground, a mounting screw or a shield must never be the intended motor return.

The photographed red servos have S2000ML and 27 kgf·cm markings. A [matching retail listing](https://planet-rc.ch/sp-860010-11-surpass-brushless-hvservo-20kg-s2000ml-27kg-0-2sec-en/) gives 4.8–7.4 V. Use this range as a provisional check. The precise part revision, stall and braking currents, input impedance, allowable signal levels and travel limits need confirmation on the actual pair. Torque at 6 V may be substantially lower than the advertised maximum.

## Loading to test

**Rev C has no verified continuous current rating or peak duration.** The [installation study](../thermal/board-cooling.md) uses 30 °C local air, 1.5 A steady on each servo rail and two 0.5 A accessories. The [40 °C cases](../thermal/README.md) add a hotter stress condition. Cooling, mated plug resistance and duty cycle need measurement in the intended installation.

Start unloaded in open air at room temperature with the accessories off. Apply a **0.25 A electronic load** to one servo rail at a time, then both. Confirm stable temperature and regulation at each step before repeating at 0.50 A. Log RMS current for conduction losses and capture startup peaks and braking voltage separately. Keep the servos disconnected during these tests.

The table below describes **electrical stress cases**. The jack and supply have a 5 A ceiling. F1's derated continuous allowance is 3.75 A at 25 °C local air, falling to 3.0 A at 70 °C. The power stages, plugs and cables can impose lower limits. Never use intentional stalls for acceptance testing.

| Load on each servo | Each accessory | 12.0 V, 0.10 Ω cable | 11.4 V, 0.20 Ω cable |
| --- | --- | ---: | ---: |
| 1.5 A | 0.5 A | 3.01 A | 3.18 A |
| 2.5 A | 0.5 A | 4.35 A | 4.70 A |
| 3 A | Off | 3.91 A | 4.33 A |
| 3 A | 0.5 A | **5.04 A, outside budget** | **5.51 A, outside budget** |

[Calculation](budget.py) and [results](budget.json) use 6.278 V at both outputs, 85% efficiency, a 30 mA reserve, 11 mΩ for F1, 30 mΩ for warm Q1, 10 mΩ for board copper and two 360 Ω coils when lights are on. The cable resistance is for the pair of wires. The calculation solves for the input current including voltage drop. The Q1 resistance is an estimate of 1.5 times its specified maximum at room temperature. At 4.70 A the board allowance is 47 mV. The [copper check](#heat-and-copper) verifies this allowance against both regulator inputs. The table excludes contact resistance and adapter dynamics. The [thermal calculation](../thermal/thermal.py) includes 15 mΩ for a warmer F1 and a 50 or 100 mΩ mated jack loop. Its predicted input current can therefore be higher.

## Servo converter

Each [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) is fed independently from protected VIN. Each EN pin uses the internal bias and connects only to an isolated, masked copper area through a via. In the [Rev C layout](../../design/scripts/layout.py) the switch node runs on the back with four vias at each end of the main path. Ground vias connect the local returns to both internal planes. The 100 nF bootstrap capacitor connects BOOT to SW. The 100 kΩ and 11 kΩ divider gives 6.014 V at 596 mV reference. Simultaneous opposing 1% resistor errors and the 581–611 mV reference range give 5.758–6.278 V before layout and load errors.

- [Samsung CL31A226KAHNNNE characterization](https://www.components-store.kr/datasheets/54/CL31A226KAHNNNE.pdf) indicates typical capacitance loss of roughly a third at 6 V and two thirds at 12 V. Two nominal 22 µF input parts and three 22 µF output parts per converter are modeled as 15 µF and 43 µF. The reduced values of 10 and 30 µF test additional margin. Verify actual biased capacitance if substituting parts.
- TI equations 14 and 16 give a no-feedforward crossover estimate of 19.7 kHz at 43 µF and an 81 pF feedforward estimate. The fitted 68 pF corresponds to about 36 µF and places a zero at 23.4 kHz. An effective capacitance above 22.1 µF is needed for the 40 kHz criterion at the low voltage corner. Actual phase margin requires a bench measurement.
- At 12 V, 10 µH and 400 kHz the calculated inductor ripple is 0.750 A peak to peak. At 12.6 V, 8 µH and 290 kHz the upper estimate is 1.358 A. At 3 A load that gives about 3.68 A peak versus 4 A minimum high-side current limit. The [inductor listing](https://jlcpcb.com/partdetail/C2983092) gives 4 A and 8 A saturation. Current limit tolerance and saturation with temperature still need checking.
- The input reservoir is [Honor Elec RYHG35V100UF6×8](https://datasheet.lcsc.com/datasheet/pdf/e43c4cd6aca07bed47cd761db6d42a22.pdf), a radial 100 µF, 35 V polymer capacitor. The datasheet gives 38 mΩ **maximum** ESR at 20 °C and 100 kHz and 2.25 A RMS at 105 °C and 100 kHz. Its [frequency table](https://datasheet.lcsc.com/datasheet/pdf/e43c4cd6aca07bed47cd761db6d42a22.pdf#page=8) applies factors of 1.00 for 100–500 kHz, 0.70 for 10–100 kHz, 0.30 for 1–10 kHz and 0.05 for 120 Hz–1 kHz, with exclusive upper endpoints. No coefficient is assumed beyond that table. Fit C20 close to the PCB, observe polarity, and keep its leads short.
- The [harmonic calculation](budget.py) distributes synchronized 50% duty pulses at 1.5 A per channel among both ceramic banks, C20 and the supply lead through harmonic 81. The model assumes 0.4 nH and 13 mΩ per ceramic path, 10 nH installed C20 inductance and 1 µH for the cable. At the 38 mΩ ESR limit this predicts 0.431 A RMS nominal and 0.814 A at 290 kHz with 10 µF per input. At 15 mΩ the latter rises to 1.457 A. Lower impedance can route more of the pulsed current through C20.

- Regeneration is a concern. Charging 43 µF from 6.014 to 7.4 V absorbs only **0.40 mJ**. The margin falls to 0.23 mJ with 30 µF at 6.278 V. No dedicated 6 V braking-energy clamp is fitted. Scope both servo rails on abrupt deceleration, reversal, gravity-driven motion and power removal before operating under load. Revise the power stage if excursions exceed the confirmed servo rating.

### C20 ripple sensitivity

The [independent ngspice pulse test](ripple.cir) uses 51–60% input duty ratios. It steps each channel from 1.5 A to 3 A for 225 µs. [Results](ripple.json) include the RMS current in C20 before the step (120–245 µs) and during its flat portion (350–475 µs). At 38 mΩ and 10 nH the nominal figures are 0.382 and 0.764 A. At 290 kHz with 10 µF of effective input capacitance per converter they are 0.758 and 1.516 A.

These are the highest RMS currents over nine capacitance and inductance pairs per ESR at the 290 kHz corner. The sensitivity grid uses 80, 100 and 120 µF and 3, 10 and 20 nH. Neither the installed lead inductance nor minimum ESR is known.

| Assumed C20 ESR | Both 1.5 A | Both 3 A during pulse |
| --- | ---: | ---: |
| 38 mΩ | 0.790 A | 1.584 A |
| 25 mΩ | 1.110 A | 2.225 A |
| 15 mΩ | 1.612 A | **3.233 A** |
| 10 mΩ | 2.083 A | **4.178 A** |

**Measure C20 before qualifying loaded operation.** The two bold results exceed the continuous 100 kHz rating in a short window. Their severity depends on repetition rate, actual lead inductance and impedance, phase, spectrum and heating. The short pulse simulation cannot assign a safe repetition rate. Verify ripple and temperature at the intended load cycle, including lower-frequency servo modulation. Reduce the load or revise the input network if margin is inadequate. These deliberately severe simultaneous steps include accessory loads and do not override the jack limits above.

### Switching tests

The [supplemental high-input runs](extra/README.md) vary solver settings, switch-node capacitance and pulse duration. All use the same 38 mΩ and 10 nH C20 model.

[Dual converter netlist](dual.cir) and [measurements](dual.json) use two instances of TI's [SLVMBL9A unencrypted PSpice model](https://www.ti.com/lit/zip/SLVMBL9). Each step rises to 3 A over 10 µs, holds 225 µs, then falls over 10 µs. Two 24 Ω accessory loads and both 400 Ω coils remain energized as a stress test. This deck omits relay contact resistance and F2/F3 heating and trip dynamics. The linear source can exceed the real adapter rating. The separate conservative budget above governs operation.

| Case | Source, loop resistance | L, effective input / output C | Initial current per channel | Servo lead | Delay of second step |
| --- | --- | --- | --- | --- | --- |
| Nominal | 12 V, 100 mΩ | 10 µH, 15 / 43 µF | 1.5 A | 80 mΩ | 0 |
| Low input | 11.4 V, 200 mΩ | 8 µH, 10 / 30 µF | 0.75 A | 130 mΩ | 0 |
| Staggered | 12.6 V, 50 mΩ | 12 µH, 10 / 30 µF | 0.75 A | 80 mΩ | 75 µs |

The circuit treats Q1 as fully enhanced at 20 mΩ, with 11 mΩ for the input fuse. C20 uses its 38 mΩ maximum ESR and an assumed 10 nH installed inductance. Each channel includes an assumed 10 mΩ feed. All cases use 1 µH adapter cable inductance and 400 nH per servo loop. The nominal and low-input results combine both channels over 350–1000 µs. The first 350 µs are excluded because the library starts from precharged capacitors and an initial controller state. The C20 RMS measurement covers 610–675 µs while both outputs carry the full load.

The staggered case hit a solver timestep error at 756 µs with these numerical settings. Both [alternate runs](extra/long_results.json) completed the full 225 µs hold with an earlier step. The staggered row reports the envelope across both runs, measured from 205 to 735 µs with C20 RMS over 417–482 µs. No measurements from the aborted run enter this table.

| Case | Output pads | Servo end of lead | Peak inductor | Peak source | C20 RMS during overlap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nominal | 5.850–6.232 V | 5.610–6.112 V | 3.461 A | 4.444 A | 0.827 A |
| Low input | 5.749–6.329 V | 5.359–6.232 V | 3.502 A | 4.735 A | 1.181 A |
| Staggered | 5.730–6.334 V | 5.480–6.284 V | 3.428 A | 4.387 A | 1.288 A |

TI's library uses a 600 mV internal reference in steady-state mode. It omits temperature effects and ties internal ground to zero. Explicit EN initial conditions on both external nodes compensate for ngspice warnings about the library's local EN names. Small SW parasitics and Gear integration help numerical convergence. The [single-converter startup circuit](start.cir) has a 12 Ω load, a 2 ms ideal ramp to 12 V on the protected side and a 100 mΩ simulated fault at 8 ms. The [alternate integration probe](cold/probe.py) retains the original component values and pinned TI library. Damped trapezoidal integration and revised numerical shunts completed all 8.5 ms. The output crossed 5.4 V at 5.846 ms and peaked at 6.147 V. From 7.5 to 8 ms it averaged 6.062 V with 152 mV peak-to-peak ripple. The fault peaked at 5.040 A in the inductor and the last 100 µs averaged 0.457 V on the rail.

The [solver record](cold/results.json) preserves the two timestep failures at 2.912 and 0.701 ms and an interrupted alternate Gear run. No partial trace was accepted. This probe is separate from the 70 regression cases. **Capture both rails starting together on the real adapter.** The single-rail deck omits the adapter limit, Q1 turn-on and the other regulator.

The [simultaneous cold-start test](cold_pair/README.md) adds both discharged converters, the shared cable, J2, F1, Q1, clamps and C20. A 2 ms ramp to 12 V with two 12 Ω loads and both relays off reached 5.4 V on each rail after 5.964 ms. Both averaged 6.039 V over the last 0.5 ms, with a 6.083 V peak over the run. The modeled supply current peaked at 1.295 A. These are results for matched resistors and converters. Three individual end-of-run point requests could not be interpolated. The [solver record](cold_pair/results.json) distinguishes interval values from failed or interrupted attempts. Verify the real adapter, actual servo loads and current limiting on the bench.

A separate [fault run](fault.cir) with [measured results](fault.json) adds a 100 mΩ shunt across one loaded rail. Inductor current reached 5.012 A and averaged 4.670 A over the last 100 µs of a 500 µs fault. The output averaged 0.455 V over that interval. This is an early current-limit check. It excludes initial capacitor discharge current from the inductor measurement. It covers neither the full hiccup cycle nor fault endurance. The 3 A header can see excess current until shutdown. Do not short the prototype.

### Heat and copper

Use the [Rev C thermal study](../thermal/README.md) to plan load tests on the [98 × 96 mm four-layer board](../../design/cam_io.kicad_pcb). It includes nearby heat sources, mated contacts, lead heat flow and restricted cooling. The optional heat spreader is a separate model case. Validate actual cooling before increasing current.

For comparison, the isolated package screen in [budget.py](budget.py) assumes 40 °C ambient, 1.5 times the mean room-temperature switch resistance, 30 ns combined transitions at 510 kHz, a fixed 50 mW term and 75 mΩ winding resistance. At 1.5 A per channel the estimate is 0.42 W per IC plus 0.18 W per inductor. TI gives 57.2 °C/W for the evaluation board and 118.9 °C/W for the generic package test. Those produce junction estimates of 64 and 90 °C. At 3 A continuously the estimates rise to 108 and 182 °C. The latter exceeds TI's 125 °C recommended junction limit. Neither reference board represents this PCB. Copper losses, enclosure heating and adjacent components require a temperature survey.

The [DC solver](copper.py) reads the filled KiCad polygons through the [extractor](copper_extract.py). The [results](copper.json) record the board SHA-256, stack and mesh pitches. They estimate warmed copper losses at a resistivity of 2.03 × 10⁻⁸ Ω·m (about 65 °C). Component, solder, contact and harness resistance are excluded, as are inductance, skin effect and switching ripple.

- The [JLC04161H-7628 stack](https://jlcpcb.com/features/4-layer-pcb) has two inner ground planes. The square mesh uses 30 µm effective copper on each external layer and 15.2 µm on each internal layer. Adjacent cells on a layer share its sheet conductance.
- Current crosses layers only through plated drills. Each barrel uses its perimeter, assumed 18 µm wall plating and successive foil centre distances of 0.2355, 1.0802 and 0.2355 mm. The [artwork audit](../../design/production/artwork-audit.txt) counts 183 solid GND via connections and 18 GND pads with thermal spokes per inner plane. Other nets retain isolated annuli. The [solder mask plugs](../fields/README.md#vias-under-j1) contribute no electrical conductance.
- The solver distributes terminal current over a top contact area for SMT or the front annulus for through-hole parts. It rejects disconnected terminals and a maximum node current imbalance above 10 µA. The [reference tests](copper_test.py) include a known nine-square strip on each of the four layers and isolated annuli that must remain disconnected.

In this **4.70 A stress calculation** each converter draws 1.82 A and delivers 2.50 A. The remaining 0.68 A per output flows from ground into the converter to close the average current loop. Each relay coil draws 30 mA and each accessory draws 0.50 A. The input current flows from F1.2 to Q1.2 (drain) and leaves Q1.3 (source) for VIN. C20 and D8 are zero-current probes. The extractor verifies Q1 and C20 pin assignments and the protected gate net.

The jack-to-regulator drop includes supply and ground copper. The feedback measurement compares voltage at the divider connections with voltage across each header’s supply and return pins. The first value in each pair is PAN, the second TILT.

| Grid | Total copper loss | J2 to U3 / U4 | Feedback sense to J5 / J6 |
| --- | ---: | ---: | ---: |
| 125 µm | 213.84 mW | 22.93 / 30.70 mV | 3.54 / 3.51 mV |
| 100 µm | 214.35 mW | 22.99 / 30.75 mV | 3.60 / 3.57 mV |
| 75 µm | 212.67 mW | 23.09 / 30.79 mV | 3.63 / 3.49 mV |

On the finest grid both regulator input drops stay below the **47 mV** copper allowance. Servo return pins sit 1.05 and 1.32 mV above U1 pin 23. Each SW path dissipates about 26.3 mW. From F1.2 to Q1.2 alone the estimate is 6.72 mV and 31.60 mW. Grid variation indicates numerical sensitivity. The DC results cannot predict switching ground bounce, EMC or permissible continuous loads.

For Q1 at a 3.75 A reference current, 20 mΩ gives 0.281 W and the warm 30 mΩ estimate gives 0.422 W. At the latter value, applying the datasheet's 62 °C/W junction-to-ambient figure to 40 °C ambient yields roughly 66 °C. At 4.70 A the same screen gives 0.663 W and 81 °C. The higher current is a stress calculation. Confirm actual body, lead and pad temperatures and the voltage drop across the device.

## Entry protection

The barrel pin feeds a [5 A 1206 fuse](https://datasheet.lcsc.com/datasheet/pdf/0bcfbc78ab5946639ddffe2b4625af7e.pdf), then the drain of [IRF4905PbF Q1](https://www.infineon.com/assets/row/public/documents/24/49/infineon-irf4905-datasheet-en.pdf). **The exposed TO-220 tab is connected to FUSED. Insulate it from chassis, screws and other conductors.** Pin 1 is gate, pin 2 drain and pin 3 source. The body diode allows startup and blocks a reversed cold supply. The PMOS can conduct in either direction while enhanced. Do not assume reverse-current or hot-swap protection.

[SMBJ13A D5](https://jlcpcb.com/partdetail/C19077567) shunts VIN. Its specified 21.5 V at 27.91 A exceeds the ±20 V gate-to-source limit with a grounded gate. [BZT52C12 D8](https://datasheet.lcsc.com/datasheet/pdf/02a7f2c734d5d8407bcaa05ee2a504ab.pdf) has its cathode at Q1 source and anode at the gate. [R54](https://datasheet.lcsc.com/datasheet/pdf/0a975aaa49b7c97f38a963127be4a823.pdf) pulls the gate down through 2.2 kΩ. D8 limits the gate differential. Always use regulated 12 V. The TVS cannot absorb a sustained overvoltage.

The [isolated gate stress circuit](gate.cir) imposes a 1 ms, 21.5 V pulse with 1 µs edges on the source and assumes the enhanced drain follows. It compares the original grounded-gate concept with the D8/R54 circuit. [Five runs](gate.json) cover ±1% resistor limits, the 11.4–12.6 V Zener range at 5 mA, and estimates of 10.75 and 13.6 V using the upper 10 mV/°C coefficient at −40 and 125 °C. The largest modeled magnitude of VGS is 13.55 V versus 21.5 V for a direct ground. The highest plateau loads are 53.1 mW on R54 and 53.1 mW on D8. The room-temperature ratings are 62.5 and 350 mW, respectively. Ratings derate with temperature. These pulse calculations exclude loop inductance, destructive surge testing, clamping tolerances on D5 and actual protection timing. Measure gate-to-source voltage at the leads.

The [entry circuit](entry.cir) uses a simplified body diode, channel conductance rising from a 2–4 V threshold to 50 S at 10 V drive (20 mΩ), a piecewise-linear TVS and an ideal supply behind a cable. The gate model uses 2.76 nF gate-to-source and 640 pF gate-to-drain from the datasheet's capacitances at 25 V drain bias. An alternate 18 nF case explores slower gate charging from the 180 nC gate-charge figure. This is an approximation of nonlinear capacitances. D8 uses a 25 Ω series slope and an assumed 100 pF junction. It omits the detailed low-current knee.

[Results](entry.json) for an unloaded 2 ms rise with 100 mΩ and 1 µH gave 1.25–1.30 A peak. Reversing the cold supply kept the modeled bus within 1 mV of ground. With an energized 12.6 V source, 100 ns edge, 50 mΩ and 0.5 µH, the model drew **85 A** at 38 mΩ C20 ESR and **89 A** at 15 mΩ. The latter produced 0.132 A²s, below the 2.5 A²s nominal melting integral. The fuse cannot be counted on to prevent this surge. The calculation excludes MOSFET safe operating area, contact bounce, connector arc energy and source current limiting. Gate delay still permits charging through the body diode.

Connect and disconnect the barrel only with the source switched off and discharged. Do not rely on a 5 A adapter to blow a 5 A fuse.

### Accessory protection

F2 and F3 are [JDT A30-110 resettable fuses, C135409](../../sourcing/README.md#f2-and-f3-branch-protection). The [electrical table](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf#page=3) gives 1.10 A hold and 2.20 A trip at 25 °C in still air. The maximum 6.60 s trip time applies at 5.50 A, above the adapter rating. Lower fault currents can persist much longer. The [hold-current table](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf#page=5) falls to 0.78 A at 60 °C and 0.62 A at 85 °C. Check local air temperature. The thermal model assumes 0.260 Ω per device (the one-hour post-reflow maximum), or 65 mW at 0.50 A.

Limit each output to a **12 V DC resistive load of at most 0.50 A**. Check LED driver inrush separately. Remove power and clear any fault before allowing the fuse to cool and reconnecting. Keep mains, external voltage sources and unsuppressed inductive loads off these outputs.

**Test relay pickup after warm-up.** In the [eight-case relay screen](relay_pickup/README.md) the second contact can miss pickup at the low supply corner. Confirm each output independently at the actual minimum voltage, under the measured servo and accessory load. Use short supply leads and log the mated jack drop.

### Adapter rise time

[Additional supply screen](startup.py) and [32 ngspice cases](startup.json) apply the same protective components to a 12 V source with 0.1 Ω and 1 µH in the lead, 100 µF bulk and 45 µF combined effective ceramics. The source is deliberately ideal before the lead so the current estimates show demand without assuming how a particular adapter limits current. The circuit draws the average energy required to charge two 43 or 66 µF outputs into 100 kΩ or 12 Ω per channel, assuming 85% conversion efficiency, 5 mA background and a 3 or 5 ms linear soft start above approximately 4.5 V. TI specifies [5 ms typical soft start](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=14). The 3 ms case tests sensitivity. Reproduce with `python3 startup.py`.

| Assumed 12 V rise time | Highest modeled initial current |
|---|---:|
| 0.25 ms | 7.95 A |
| 1 ms | 2.38 A |
| 2 ms | 1.40 A |
| 5 ms | 1.12 A |

The behavioral model **imposes** the output ramp. It estimates source current and cannot establish closed-loop startup, overshoot, regulator UVLO recovery or adapter foldback. A fast source could enter current limit even with the cable connected before AC is applied. Measure actual inrush, supply ramp and rail startup without mechanical loads before using this adapter. A supply that cycles or causes overshoot needs a different supply or input protection design.

## Measured contact arrangement

The [sample continuity observations](../../BRINGUP.md#measured-switch-cable) support testing a changeover contact in addition to the illustrative powered module below. Run `ngspice -b changeover.cir` from this directory. [This deck](changeover.cir) includes the switch input filter, a nominal 40 kΩ internal pull-up and a 1 Ω closed contact. It excludes the module's unknown LED and passive circuitry.

| Modeled MCU voltage | Released | Pressed | Released again | Unplugged |
|---|---:|---:|---:|---:|
| Red connected to V through the board feed | 0.367 V | 3.300 V | 0.367 V | 3.294 V |
| Red isolated | 0.367 V | 3.280 V | 0.367 V | 3.294 V |

The two-wire arrangement uses the board pull-up and leaves the red lead unused. Check the actual logic levels on USB alone. The contact model cannot certify the module's wiring, indicator operation or supply rating.

## Signals and power states

### USB logic supply

The [GCT USB4145-03-0230-C](https://jlcpcb.com/partdetail/6035042-USB4145_03_0230C/C5291559) feeds VBUS to the 3.3 V logic regulator. Both CC contacts have separate 5.1 kΩ pull-downs. A6 and B6 connect to PA12 (D+), A7 and B7 to PA11 (D−). The two SBU contacts are unused. See the [USB field analysis and limitations](../fields/README.md) and [firmware recovery procedure](../../firmware/README.md#first-installation-and-recovery).

Check attachment in both plug orientations on the intended host. C2 is 1 µF on VBUS and C3 through C11 total 15.51 µF nominal on the regulator output. The regulator startup behavior and ceramic DC bias affect the actual input current. Capture VBUS, 3.3 V and attach current, then check enumeration and a full DFU write and readback. The [application descriptor](../../firmware/src/usb.c) requests 100 mA for the whole board including attached switch modules. Verify consumption with the intended modules fitted. The [5.5 V thermal cases](../thermal/README.md#check-the-other-hot-spots) flag U2 heating at the full current budget. Measure U2, local air temperature, and actual USB current with all installed modules active. The power simulations do not establish USB inrush or suspend-current compliance.

### Control and sensing

[Signal netlist](signals.cir) and [measurements](signals.json) sweep an approximate NPN model over gain 60–300, GPIO high 2.75–3.4 V, output 5.75–6.28 V, receiver 10 kΩ–1 MΩ and 100 pF–2 nF. Pulse width is measured at 2.5 V. The models represent plausible operating conditions. They are generic approximations of the [MMBT3904](https://datasheet.lcsc.com/datasheet/pdf/9335632bcfa83df8351353eab379720e.pdf) and [flyback diode](https://datasheet.lcsc.com/datasheet/pdf/4ac2c059be7c462694ab0715ce987a85.pdf).

- The double inverter produces 4.29–5.17 V high and less than 36 mV low. A commanded 1,500 µs pulse differs by under 1 µs across the four runs. Check levels and calibration at each real servo.
- The [relay coil](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf) uses 360–440 Ω with assumed inductance 0.1–1 H. A 470 Ω base resistor gives 4.06–5.40 mA GPIO current. Coil current is 23.0–34.8 mA, transistor drop below 0.10 V and peak collector voltage below 13 V. Current fell to 3 mA within 6.3 ms. Mechanical release, bounce and contact arcing require separate measurement.
- With USB powered, SENSE_N is high when either servo supply is absent and low when both are up. On simultaneous ramps the modeled input passes 0.99 V around 3.7 V on each rail. This is only an indication of power presence. Brownouts and servo voltage tolerance require separate checks.
- A two-wire switch connects GND to signal. The 1 kΩ series resistor, 10 kΩ pullup and nominal 100 nF give 0.30 V closed. The model takes 134 µs to fall through 0.99 V and 1.11 ms to rise through 2.31 V. Actual contact bounce adds uncertainty to both times. Software filtering and raw stop logic should be tested at the highest intended speed.

[Three-wire model](module.cir) and [measurements](module.json) assume a passive module with a 1 kΩ LED resistor, 10 kΩ pullup and 100 nF signal capacitor. Each header has pin 1 from 3V3 through 220 Ω, pin 2 ground and pin 3 signal. At 3.3 V the model draws 1.51 mA through the protected branch when closed, leaving 2.97 V at the module. The MCU reads 0.302 / 3.299 V and the RC delays are 0.134 / 0.877 ms. Sweeping the remote pullup from 1 to 100 kΩ and capacitor to 220 nF gave valid high and low levels with delays below 2 ms. A single short of the power pin draws about 15 mA and heats the resistor by about 50 mW. Multiple shorts can overload the logic supply. The connector and LED in a photograph cannot establish the circuit or cable order. Verify pin functions by continuity, then measure actual voltage and logic states. Never inject 5 V or 12 V.

[Power-state checks](modes.cir) and [measurements](modes.json) hold the unpowered rail at zero and include a hypothetical clamp. With both servo rails present and USB absent, PWM is 34 mV and monitor current into the logic rail is 1.44 µA. With only PAN6 alive the estimate rises to 39.5 µA. USB alone and GPIO high feeds about 1.2 µA into the grounded servo rail. Positive feed readings indicate current entering the indicated supply. Actual floating off-state voltages and USB backfeed require measurements. The decks omit the LDO control loop, USB PHY, MCU protection details, ESD strikes and harness coupling.

## Reproduction

Run from this directory. The quick cases require Python 3 and ngspice. They check the relevant pins, component codes and values against the [design source](../../design/scripts/design.py). They leave the saved results alone unless passed `--write`. The hot insertion and C20 pulse warnings are expected. The audit checks measurement fields, acceptance criteria, all 32 dummy-load ramp cases, the PCB hash and the DC voltage-drop allowance. The switching runs use ngspice 47 in PSpice compatibility mode and a SHA-256 pinned library from Texas Instruments. The vendor library stays outside the repository.

```sh
python3 budget.py
python3 run.py --audit
python3 run.py
curl --fail --location https://www.ti.com/lit/zip/SLVMBL9 --output /tmp/slvmbl9.zip
python3 run.py --ti /tmp/slvmbl9.zip --jobs 3
```

To update the saved results after a circuit edit, run the TI command above with `--write`, run `python3 startup.py`, and write `python3 budget.py` output to `budget.json`. After board edits, rerun all three grid pitches below with `--output copper.json`, repeat the audit, and regenerate the [thermal analysis](../thermal/README.md#reproduce) and [USB report](../fields/README.md#repeat-after-changing-copper). The TI command also covers both durations of the supplemental high-input runs.

Run `python3 cold/probe.py --ti /tmp/slvmbl9.zip --case trapezoid` for the completed single-converter start and fault. To explore every solver variant omit `--case trapezoid`. Incomplete variants produce a nonzero exit code. The original failure can also be investigated separately. In an empty temporary directory copy `start.cir`, extract `TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB` from the same archive as `model.lib`, and set `set ngbehavior=ps` in a local `.spiceinit`. Run `ngspice -b start.cir` there. A timestep failure is inconclusive for the hardware.

Use KiCad 10 with its Python bindings for copper extraction. The sparse solver runs in a separate Python 3.13 environment. The extraction step reads the board and fills zones in memory if needed. It never saves the PCB. Compare the report hash with the board being reviewed.

```sh
uv venv --python 3.13 /tmp/cam-io-grid
uv pip install --python /tmp/cam-io-grid/bin/python numpy==2.5.5 scipy==1.18.1 shapely==2.2.0 pyamg==5.4.1
/tmp/cam-io-grid/bin/python -B copper_test.py
/tmp/cam-io-grid/bin/python copper.py --kicad-python /usr/bin/python3 --pitch .125 .10 .075 --output /tmp/copper.json
sha256sum ../../design/cam_io.kicad_pcb
```

## Bench checks before loaded motion

1. Start with no servos, switches or lights. Check assembly, polarity and resistance to ground unpowered. Confirm that the exposed Q1 tab has clearance and continuity only to FUSED, that D8’s band faces VIN and that C20’s negative marking faces GND. Exercise USB alone, including boot recovery. Confirm that relay coils and servo power stay off. Measure both supply domains with each powered alone.
2. Use a current-limited bench supply with a slow rise. Capture VIN, Q1 gate-to-source voltage, both 6 V rails and SENSE_N through startup, shutdown and brownout. Verify default PWM low and open contacts. Reject unexplained heating, oscillation, excessive off-state current or output outside the confirmed servo range.
3. Start at 0.25 A with electronic loads on each channel separately and together, lights off. Use the [staged thermal tests](../thermal/README.md#first-board-validation) and check both the jack budget and component limits. Log input current, C20 ripple current, ground shift, header ripple and temperature after thermal equilibrium. Keep the junction safely below 125 °C with margin for enclosure and nearby heating. Confirm the resettable fuses, connectors and inductor are within their ratings.
4. Test all eight switch inputs and both relay outputs with small known loads. Scope the level shifter at the cable ends. Check switch polarity, cable disconnect behavior and loss of USB control. A software stop cannot substitute for independent power isolation.
5. Fit one unloaded servo with linkages clear, then the other. Measure startup and motion current, limit travel in software, then introduce the mechanical load gradually. Record braking overshoot and any USB resets when commanding both channels and switching the lights. Revisit the supply and energy absorption design if any margin is lost.
