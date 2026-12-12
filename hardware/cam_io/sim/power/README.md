# Camera arm power and I/O verification

**Prototype limits pending bench measurements.** Insert the centre-positive barrel plug with its supply switched off. Use regulated 12 V with current limiting, a 5 A ceiling and short leads. Keep the two servo supply pins separate. USB powers the logic and shares ground with the 12 V circuit. A PC ground, a mounting screw or a shield must never be the intended motor return.

The photographed red servos have S2000ML and 27 kgf·cm markings. A [matching retail listing](https://planet-rc.ch/sp-860010-11-surpass-brushless-hvservo-20kg-s2000ml-27kg-0-2sec-en/) gives 4.8–7.4 V. Use this range as a provisional check. The precise part revision, stall and braking currents, input impedance, allowable signal levels and travel limits need confirmation on the actual pair. Torque at 6 V may be substantially lower than the advertised maximum.

## Loading to test

Allow **1.5 A average per servo** as the initial sustained test target. With two accessories, aim below 2.5 A per servo even during simultaneous peaks. Test brief 3 A peaks only with the accessories off. No allowable peak duration has been established in hardware. Stay below 3.75 A sustained at the jack, a design derating to 75% of F1, and 5 A peak. The jack, the adapter and the servo contacts also limit the usable current. Never use intentional stalls for acceptance testing.

| Load on each servo | Each accessory | 12.0 V, 0.10 Ω cable | 11.4 V, 0.20 Ω cable |
| --- | --- | ---: | ---: |
| 1.5 A | 0.5 A | 3.00 A | 3.16 A |
| 2.5 A | 0.5 A | 4.31 A | 4.65 A |
| 3 A | Off | 3.88 A | 4.27 A |
| 3 A | 0.5 A | 4.99 A | **5.44 A, outside budget** |

[Calculation](budget.py) and [results](budget.json) use 6.278 V at both outputs, 85% efficiency, a 30 mA reserve, 11 mΩ for F1, 13 mΩ for Q1, and two 360 Ω coils when lights are on. The cable resistance is for the pair of wires. The calculation includes voltage drop and solves for the resulting input current. Additional PCB, jack and contact drops, adapter transient response and individual component tolerances can reduce available margin.

## Servo converter

Each [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) is fed independently from protected VIN. Its EN pin uses the internal bias. The 100 nF bootstrap capacitor connects BOOT to SW. The 100 kΩ and 11 kΩ divider gives 6.014 V at 596 mV reference. Simultaneous opposing 1% resistor errors and the 581–611 mV reference range give 5.758–6.278 V before layout and load errors.

- [Samsung CL31A226KAHNNNE characterization](https://www.components-store.kr/datasheets/54/CL31A226KAHNNNE.pdf) indicates typical capacitance loss of roughly a third at 6 V and two thirds at 12 V. Two nominal 22 µF input parts and three 22 µF output parts per converter are modeled as 15 µF and 43 µF. The reduced values of 10 and 30 µF test additional margin. Verify actual biased capacitance if substituting parts.
- TI equations 14 and 16 give a no-feedforward crossover estimate of 19.7 kHz at 43 µF and an 81 pF feedforward estimate. The fitted 68 pF corresponds to about 36 µF and places a zero at 23.4 kHz. An effective capacitance above 22.1 µF is needed for the 40 kHz criterion at the low voltage corner. Actual phase margin requires a bench measurement.
- At 12 V, 10 µH and 400 kHz the calculated inductor ripple is 0.750 A peak to peak. At 12.6 V, 8 µH and 290 kHz the upper estimate is 1.358 A. At 3 A load that gives about 3.68 A peak versus 4 A minimum high-side current limit. The [inductor listing](https://jlcpcb.com/partdetail/C2983092) gives 4 A and 8 A saturation. Current limit tolerance and saturation with temperature still need checking.
- The regulator's input pulses also load [C20, a 100 µF 35 V part](https://datasheet.lcsc.com/datasheet/pdf/eeac5faee23f988e39a66879d10c3a56.pdf). The harmonic calculation partitions synchronous 50% duty pulses from two 1.5 A channels between both local ceramic banks, C20 and the supply lead. At 80 mΩ bulk ESR this predicts 0.228 A RMS nominal and 0.424 A at 290 kHz with 10 µF per input. At 40 mΩ the latter increases to 0.713 A. The ripple rating is 1.516 A from 100 kHz to just below 500 kHz. The manufacturer derates it to 70% from 10–100 kHz, 30% from 1–10 kHz and 5% from 120 Hz to 1 kHz. Verify the lower-frequency spectrum as well as the switching component. Assumptions include 0.4 nH and 13 mΩ per ceramic path, 3 nH bulk ESL and a 1 µH lead. Harmonics through order 81 are included. Servo load modulation, actual capacitor impedances and board resonances can change these estimates.
- Regeneration is a concern. Charging 43 µF from 6.014 to 7.4 V absorbs only **0.40 mJ**. The margin falls to 0.23 mJ with 30 µF at 6.278 V. No dedicated 6 V braking-energy clamp is fitted. Scope both servo rails on abrupt deceleration, reversal, gravity-driven motion and power removal before operating under load. Revise the power stage if excursions exceed the confirmed servo rating.

[An independent ngspice pulse test](ripple.cir) drives the fitted 80 mΩ bulk network at assumed duty ratios of 51–60% without using the TI control model. [Measured C20 RMS currents](ripple.json) were 0.200 A nominal and 0.395 A at 290 kHz with 10 µF per channel, reaching 0.789 A during a simultaneous 3 A step. The 40 mΩ sensitivity case reached 1.327 A during that pulse. Actual phase, duty and current waveforms will vary.

### Switching tests

The [supplemental high-input runs](extra/README.md) use the C20 target of 80 mΩ and explicitly record the test durations and numerical settings.

[Dual converter netlist](dual.cir) and [measurements](dual.json) use two instances of TI's [SLVMBL9A unencrypted PSpice model](https://www.ti.com/lit/zip/SLVMBL9). Each step rises to 3 A over 10 µs, holds 225 µs, then falls over 10 µs. Two 24 Ω accessory loads and both 400 Ω coils remain energized as a stress test. The linear source can exceed the real adapter rating. The separate conservative budget above governs operation.

| Case | Source, loop resistance | L, effective input / output C | Initial current per channel | Servo lead | Delay of second step |
| --- | --- | --- | --- | --- | --- |
| Nominal | 12 V, 100 mΩ | 10 µH, 15 / 43 µF | 1.5 A | 80 mΩ | 0 |
| Low input | 11.4 V, 200 mΩ | 8 µH, 10 / 30 µF | 0.75 A | 130 mΩ | 0 |
| Staggered | 12.6 V, 50 mΩ | 12 µH, 10 / 30 µF | 0.75 A | 80 mΩ | 75 µs |

The nominal and low-input runs use the selected 80 mΩ bulk ESR. The high-input staggered sensitivity run uses 100 mΩ effective bulk resistance, the original solver tolerances and no added switch-node capacitance. The 80 mΩ staggered rerun encountered a timestep error at 505 µs, and later completed with [two alternate numerical settings](extra/README.md) for the full 225 µs. All cases use 1 µH adapter cable inductance and 400 nH per servo loop. Results combine both channels over 350–1000 µs. The first 350 µs are excluded because the library's steady-state initialization assumes precharged capacitors and imposes an initial controller state. These runs test load steps from an operating supply.

| Case | Output pads | Servo end of lead | Peak inductor | Peak source |
| --- | ---: | ---: | ---: | ---: |
| Nominal | 5.849–6.232 V | 5.609–6.112 V | 3.464 A | 4.425 A |
| Low input | 5.748–6.330 V | 5.358–6.232 V | 3.506 A | 4.718 A |
| Staggered | 5.747–6.334 V | 5.496–6.287 V | 3.438 A | 4.288 A |

TI's library uses a 600 mV internal reference in steady-state mode. It omits temperature effects and ties internal ground to zero. Explicit EN initial conditions on both external nodes compensate for ngspice warnings about the library's local EN names. Small SW parasitics and Gear integration help numerical convergence. The [separate cold-start attempt](start.cir) stopped with a timestep error at about 2.91 ms. Changing solver settings also failed to produce a full startup trace. **Cold startup remains unverified** and is excluded from the regression suite. The entry-only simulation below does not exercise the converter controller.

A separate [fault run](fault.cir) with [measured results](fault.json) adds a 100 mΩ shunt across one loaded rail. Inductor current reached 5.012 A and averaged 4.670 A over the last 100 µs of a 500 µs fault. The output averaged 0.455 V over that interval. This is an early current-limit check. It excludes initial capacitor discharge current from the inductor measurement. It covers neither the full hiccup cycle nor fault endurance. The 3 A header can see excess current until shutdown. Do not short the prototype.

### Heat and copper

The thermal screen assumes 40 °C ambient, 1.5 times the mean room-temperature switch resistance, 30 ns combined transitions at 510 kHz, a fixed 50 mW term and 75 mΩ winding resistance. At 1.5 A per channel the estimate is 0.42 W per IC plus 0.18 W per inductor. TI gives 57.2 °C/W for the evaluation board and 118.9 °C/W for the generic package test. Those produce junction estimates of 64 and 90 °C. At 3 A continuously the estimates rise to 108 and 182 °C. The latter exceeds TI's 125 °C recommended junction limit. Neither reference board represents this PCB. Copper losses, enclosure heating and adjacent components require a temperature survey.

[DC copper model](copper.py) reads the filled KiCad polygons through [the extractor](copper_extract.py). [Results keyed by the PCB SHA-256](copper.json) use 2.03 × 10⁻⁸ Ω·m, 30 µm effective copper, 18 µm barrel plating and the file's 1.6 mm board thickness. This is a resistance estimate for warmed copper. It excludes component, solder, header and wire resistance. It also excludes inductive and skin effects.

For the 4.70 A input case each regulator draws 1.82 A and supplies 2.5 A. Each relay coil takes 30 mA and each accessory 0.5 A. At the converter return, 0.68 A flows from ground into each IC to close the average buck current loop. The spatial solver joins adjacent square cells by the copper sheet conductance. Plated drills link both copper layers using the drill perimeter and plating thickness. Pad current is distributed over the top contact area. Q1 source and drain currents split evenly across like pins. The model checks terminal connectivity and rejects a nodal residual above 10 µA.

| Grid | Total copper loss | Jack to U3 / U4 | Feedback sense to J5 / J6 |
| --- | ---: | ---: | ---: |
| 125 µm | 259 mW | 26.57 / 34.58 mV | 5.49 / 5.45 mV |
| 100 µm | 253 mW | 26.56 / 34.52 mV | 5.55 / 5.51 mV |
| 75 µm | 259 mW | 27.15 / 35.06 mV | 5.56 / 5.41 mV |

The finest grid estimates 1.29 and 1.81 mV DC ground offset from the servo headers to MCU pad 23. The SW paths dissipate roughly 41 mW each. The coarse-to-fine variation shows the limits of the square mesh. The distributed measurements do not predict switching ground bounce or EMC compliance.

## Entry protection

The barrel pin feeds a [5 A 1206 fuse](https://datasheet.lcsc.com/datasheet/pdf/0bcfbc78ab5946639ddffe2b4625af7e.pdf), followed by the drain of [Q1](https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf). The body diode starts forward conduction until the gate at ground turns the P-channel device on. In reverse polarity the body diode blocks. [D5](https://jlcpcb.com/partdetail/C19077567) is a unidirectional SMBJ13A at the protected bus. Its 21.5 V clamp at 27.91 A is below Q1's ±25 V gate rating. Trace inductance can add overshoot. The TVS handles transients only. Always use 12 V, never a 24 V supply.

[Input netlist](entry.cir) and [results](entry.json) use an unloaded capacitor bank, a simplified body diode, a smooth conductance curve, a piecewise-linear TVS and an ideal source behind a cable. A 2 ms supply rise with 100 mΩ and 1 µH gave 2.22 A peak. Reversed cold polarity kept the bus within 1 mV of zero in the approximation. A pre-energized 12.6 V source, 100 ns edge, 50 mΩ, 0.5 µH and 40 mΩ bulk ESR gave **94.8 A**. This deliberately severe case exceeds Q1's 60 A pulse rating even though the 0.14 A²s estimate is below F1's nominal melting integral of 2.5 A²s. No MOSFET safe operating area or source current-limit model is included. The adapter's output capacitor can discharge before its current limit responds. A gate delay on Q1 alone still leaves its body diode conducting.

Connect and disconnect the barrel only with the source switched off and discharged. Do not rely on a 5 A adapter to blow a 5 A fuse. The [branch resettable fuses](https://datasheet.lcsc.com/datasheet/pdf/536516336d784fb8e1d4d3f7dabf668c.pdf) are 1 A hold, 1.8 A trip at room temperature. Their 0.3 s figure applies at 8 A, above the adapter rating. At lower current the trip can be much slower. Use small 12 V DC resistive loads of at most 0.5 A each. Check LED driver inrush before use. No mains, external voltage source or unsuppressed inductive load belongs on these outputs.

### Adapter rise time

[Additional supply screen](startup.py) and [32 ngspice cases](startup.json) apply the same protective components to a 12 V source with 0.1 Ω and 1 µH in the lead, 100 µF bulk and 45 µF combined effective ceramics. The source is deliberately ideal before the lead so the current estimates show demand without assuming how a particular adapter limits current. The circuit draws the average energy required to charge two 43 or 66 µF outputs into 100 kΩ or 12 Ω per channel, assuming 85% conversion efficiency, 5 mA background and a 3 or 5 ms linear soft start above approximately 4.5 V. TI specifies [5 ms typical soft start](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=14). The 3 ms case tests sensitivity. Reproduce with `python3 startup.py`.

| Assumed 12 V rise time | Highest modeled initial current |
|---|---:|
| 0.25 ms | 9.60 A |
| 1 ms | 3.71 A |
| 2 ms | 2.41 A |
| 5 ms | 1.33 A |

The behavioral model **imposes** the output ramp. It estimates source current and cannot establish closed-loop startup, overshoot, regulator UVLO recovery or adapter foldback. A fast source could enter current limit even with the cable connected before AC is applied. Measure actual inrush, supply ramp and rail startup without mechanical loads before using this adapter. A supply that cycles or causes overshoot needs a different supply or input protection design.

## Measured contact arrangement

The [sample continuity observations](../../BRINGUP.md#measured-switch-cable) support testing a changeover contact in addition to the illustrative powered module below. Run `ngspice -b changeover.cir` from this directory. [This deck](changeover.cir) includes the Rev A filter, a nominal 40 kΩ internal pull-up and a 1 Ω closed contact. It excludes the module's unknown LED and passive circuitry.

| Modeled MCU voltage | Released | Pressed | Released again | Unplugged |
|---|---:|---:|---:|---:|
| Red connected to V through the board feed | 0.367 V | 3.300 V | 0.367 V | 3.294 V |
| Red isolated | 0.367 V | 3.280 V | 0.367 V | 3.294 V |

The two-wire arrangement uses the board pull-up and leaves the red lead unused. Check the actual logic levels on USB alone. The contact model cannot certify the module's wiring, indicator operation or supply rating.

## Signals and power states

[Signal netlist](signals.cir) and [measurements](signals.json) sweep an approximate NPN model over gain 60–300, GPIO high 2.75–3.4 V, output 5.75–6.28 V, receiver 10 kΩ–1 MΩ and 100 pF–2 nF. Pulse width is measured at 2.5 V. The models represent plausible operating conditions. They are generic approximations of the [MMBT3904](https://datasheet.lcsc.com/datasheet/pdf/9335632bcfa83df8351353eab379720e.pdf) and [flyback diode](https://datasheet.lcsc.com/datasheet/pdf/4ac2c059be7c462694ab0715ce987a85.pdf).

- The double inverter produces 4.29–5.17 V high and less than 36 mV low. A commanded 1,500 µs pulse differs by under 1 µs across the four runs. Check levels and calibration at each real servo.
- The [relay coil](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf) uses 360–440 Ω with assumed inductance 0.1–1 H. A 470 Ω base resistor gives 4.06–5.40 mA GPIO current. Coil current is 23.0–34.8 mA, transistor drop below 0.10 V and peak collector voltage below 13 V. Current fell to 3 mA within 6.3 ms. Mechanical release, bounce and contact arcing require separate measurement.
- With USB powered, SENSE_N is high when either servo supply is absent and low when both are up. On simultaneous ramps the modeled input passes 0.99 V around 3.7 V on each rail. This is only an indication of power presence. Brownouts and servo voltage tolerance require separate checks.
- A two-wire switch connects GND to signal. The 1 kΩ series resistor, 10 kΩ pullup and nominal 100 nF give 0.30 V closed. The model takes 134 µs to fall through 0.99 V and 1.11 ms to rise through 2.31 V. Actual contact bounce adds uncertainty to both times. Software filtering and raw stop logic should be tested at the highest intended speed.

[Three-wire model](module.cir) and [measurements](module.json) assume a passive module with a 1 kΩ LED resistor, 10 kΩ pullup and 100 nF signal capacitor. Each header has pin 1 from 3V3 through 220 Ω, pin 2 ground and pin 3 signal. At 3.3 V the model draws 1.51 mA through the protected branch when closed, leaving 2.97 V at the module. The MCU reads 0.302 / 3.299 V and the RC delays are 0.134 / 0.877 ms. Sweeping the remote pullup from 1 to 100 kΩ and capacitor to 220 nF gave valid high and low levels with delays below 2 ms. A single short of the power pin draws about 15 mA and heats the resistor by about 50 mW. Multiple shorts can overload the logic supply. The connector and LED in a photograph cannot establish the circuit or cable order. Verify pin functions by continuity, then measure actual voltage and logic states. Never inject 5 V or 12 V.

[Power-state checks](modes.cir) and [measurements](modes.json) hold the unpowered rail at zero and include a hypothetical clamp. With both servo rails present and USB absent, PWM is 34 mV and monitor current into the logic rail is 1.44 µA. With only PAN6 alive the estimate rises to 39.5 µA. USB alone and GPIO high feeds about 1.2 µA into the grounded servo rail. Positive feed readings indicate current entering the indicated supply. Actual floating off-state voltages and USB backfeed require measurements. The decks omit the LDO control loop, USB PHY, MCU protection details, ESD strikes and harness coupling.

## Reproduction

Run from this directory. The quick cases require Python 3 and ngspice. They check the relevant pins, component codes and values against the [design source](../../design/scripts/design.py). They leave the saved results alone unless passed `--write`. The hot insertion warning is expected. The switching runs use ngspice 47 in PSpice compatibility mode and a SHA-256 pinned library from Texas Instruments. The vendor library stays outside the repository.

```sh
python3 budget.py
python3 run.py --audit
python3 run.py
curl --fail --location https://www.ti.com/lit/zip/SLVMBL9 --output /tmp/slvmbl9.zip
python3 run.py --ti /tmp/slvmbl9.zip --jobs 3
```

The archived cold-start failure can be investigated separately. In an empty temporary directory copy `start.cir`, extract `TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB` from the same archive as `model.lib`, and set `set ngbehavior=ps` in a local `.spiceinit`. Run `ngspice -b start.cir` there. A timestep failure is inconclusive for the hardware.

Use KiCad 10 with its Python bindings for copper extraction. The sparse solver runs in a separate Python 3.13 environment. The extraction step reads the board and fills zones in memory if needed. It never saves the PCB. Compare the report hash with the board being reviewed.

```sh
uv venv --python 3.13 /tmp/cam-io-grid
uv pip install --python /tmp/cam-io-grid/bin/python numpy==2.5.5 scipy==1.18.1 shapely==2.2.0 pyamg==5.4.1
/tmp/cam-io-grid/bin/python -B copper_test.py
/tmp/cam-io-grid/bin/python copper.py --kicad-python /usr/bin/python3 --pitch .125 .10 .075 --output /tmp/copper.json
sha256sum ../../design/cam_io.kicad_pcb
```

## Bench checks before loaded motion

1. Start with no servos, switches or lights. Check assembly, polarity and resistance to ground unpowered. Exercise USB alone, including boot recovery. Confirm that relay coils and servo power stay off. Measure both supply domains with each powered alone.
2. Use a current-limited bench supply with a slow rise. Capture VIN, both 6 V rails and SENSE_N through startup, shutdown and brownout. Verify default PWM low and open contacts. Reject unexplained heating, oscillation, excessive off-state current or output outside the confirmed servo range.
3. Apply electronic loads to each channel separately and together. Begin at a low load, move toward 1.5 A and test limited pulses only within the adapter budget. Log input current, ground shift, header ripple and temperature after thermal equilibrium. Keep the junction safely below 125 °C with margin for enclosure and nearby heating. Confirm the resettable fuses, connectors and inductor are within their ratings.
4. Test all eight switch inputs and both relay outputs with small known loads. Scope the level shifter at the cable ends. Check switch polarity, cable disconnect behavior and loss of USB control. A software stop cannot substitute for independent power isolation.
5. Fit one unloaded servo with linkages clear, then the other. Measure startup and motion current, limit travel in software, then introduce the mechanical load gradually. Record braking overshoot and any USB resets when commanding both channels and switching the lights. Revisit the supply and energy absorption design if any margin is lost.
