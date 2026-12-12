# Servo power cable coupling into a limit switch

[Field and circuit results](results.md) · [all 32 circuit runs](results.json)

**Wiring recommendation.** Keep the servo supply and return together. Separate that pair from switch wiring. Twist a passive switch signal with its return and keep the flat breakout short. The runs below estimate the effect of routing choices on one 160 mm overlap. Actual cable geometry is unknown. The model covers two wires from each harness, with no third power or PWM conductor.

## Field model

[solve.py](solve.py) adapts the [hand board's harness geometry](../../../fsr_usb_stm32g431/sim/openems/sim_harness_openems.py) for this board. Four new openEMS 3-D FDTD models use 2 mm pitch within each pair. The conductors are grid-aligned ideal metal lines in air. Twist turns have four stepped quarter turns. These dimensions are test assumptions, independent of connector pitch.

| Case | Pair centres | Limit wire routing |
| --- | ---: | --- |
| close | 5 mm | Straight, coplanar |
| spaced | 10 mm | Straight, coplanar |
| twisted | 5 mm | Four complete turns |
| tail | 5 mm | First 16 mm flat followed by four turns |

The four differential ports are servo near, servo far, limit near and limit far. Each has a 50 Ω reference. The three end-symmetric cases excite ports 1 and 3 and use the symmetry under x and z reversal to obtain the other two columns. The flat-tail case excites all four independently. S31 measures coupling under those test terminations. The operating switch impedance is different.

The mesh has 0.5 mm transverse spacing in the cable region and ≤2.5 mm along the cable, with expanding exterior intervals and six-cell absorbing boundaries. The Gaussian excitation spans 0–3 GHz. We evaluate 5–500 MHz by Fourier transform of the first 400 voltage and current samples, retaining their different timestamps. This common window spans about 16.4 ns. Runs were stopped after capturing the window. The reproduction script uses 14,800 steps to cover it. A residual-energy warning at this fixed time is expected. Limited duration, mesh size, nearby boundaries and the stepped conductors constrain accuracy.

[report.py](report.py) converts each Touchstone file to admittance, fixes far-end voltages to zero and inverts the remaining two-port block. The loop inductances and absolute mutual inductance M come from the median imaginary impedance divided by angular frequency over 30–70 MHz. See the JSON for the spread across that band. The straight-wire Neumann reference sums the four mutual terms for the parallel filaments, excluding end connections. Differences of roughly 11–17% indicate the scale of model uncertainty. Predictions for small residuals after twisting are particularly sensitive. The report checks reciprocity and singular values. Values of max σ just above one indicate small numerical passivity errors. No passivity correction was applied. Treat the S-parameters as screening data.

## Circuit model

[pickup.cir](pickup.cir) uses the extracted inductances in ngspice. The single-ended pickup capacitance is a separate image-charge estimate using 0.16 mm radius wires 15 mm above a reference with effective relative permittivity 2.2. Twisted cases average both wire positions with the flat tail weighted separately. The frequency-domain model is reduced to lumped elements for these electrically short pulses.

- One closed or open mechanical contact terminates the signal/return pair. The switch input includes the board's 1 kΩ series resistor, 10 kΩ pull-up and 100 nF filter. The model adds a 40 kΩ internal pull-up, 5 pF pad, estimated 3 pF ESD capacitance, 22 pF wire and contact capacitance, 0.2 Ω loop resistance, 30 mΩ capacitor ESR and 1 nH ESL.
- A 3 A differential current step with a 10 µs rise accompanies a separate 0.5 V step for capacitive coupling. A deliberately severe case uses 3 A and 6 V steps in 100 ns with 70 nF effective capacitance and a 25 kΩ internal pull-up. Both relative polarities are applied. These imposed waveforms are hypothetical test stimuli. The 100 ns case does not predict what a real servo will draw.
- The static low and high comparison levels are 0.99 V and 2.31 V at 3.3 V, based on [ST DS9826 table 53](https://www.st.com/resource/en/datasheet/stm32f072cb.pdf). The MCU test uses raw pin voltages before firmware debounce. Neither active switch modules nor transients on the shared ground were simulated here.

Before trusting the installation, scope both EXT and LIM relative to local ground with the actual harness and repeat with loaded servos and relay switching. Check both contact states and trip telemetry. The models do not establish immunity to ESD, common-mode currents, ground bounce or radiated interference.

## Reproduction

Run from this directory with the prepared openEMS Python environment and ngspice on PATH.

```sh
export OPENBLAS_NUM_THREADS=1
~/.local/openems-venv/bin/python solve.py --jobs 4
~/.local/openems-venv/bin/python report.py
```

The report can be regenerated from the four included Touchstone files alone with the second command. The recorded environment used openEMS ccb4472, CSXCAD 7a24c75, Python 3.14, scikit-rf 2.3.0, NumPy 2.5.3, Matplotlib 3.11.2 and ngspice 47. Set `EM_THREADS` to change the two solver threads per job. Temporary excitation arrays remain under the ignored `cache/` directory.
