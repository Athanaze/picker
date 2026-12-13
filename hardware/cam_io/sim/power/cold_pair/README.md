# Simultaneous cold start of PAN and TILT

The [switching circuit](pair.cir) tests a 12 V supply turning on with the barrel plug seated. Both regulators start discharged and supply separate **12 Ω resistors at the header pads**. Each load draws 0.50 A at 6 V and draws less during the rise. The relay coils are off and both accessory outputs are open.

## Result

**Both rails reached 5.4 V at 5.964 ms.** The [completed Gear run](results.json) met the checks below with the two resistive loads. The matching outputs reflect the symmetric simulation. Real regulators may start and switch at different times.

| Measured quantity | PAN | TILT |
| --- | ---: | ---: |
| Maximum output over 7 ms | 6.083 V | 6.083 V |
| Mean output, 6.5–7 ms | 6.039 V | 6.039 V |
| Minimum output, 6.5–7 ms | 5.918 V | 5.918 V |
| Peak-to-peak ripple, 6.5–7 ms | 164.6 mV | 164.6 mV |
| Maximum inductor current | 1.210 A | 1.210 A |

From 2.1 ms onward, the shared protected supply stayed between 11.885 and 11.998 V. Peak supply current was 1.295 A and the final half-millisecond averaged 0.531 A. C20 current ranged from −0.738 to +0.994 A.

### Evidence of completion

ngspice 47 returned success after 488,212 solution rows. The output reports `from=  6.50000e-03 to=  7.00000e-03` for **all three** final averages, `avg1`, `avg2` and `line_end_avg`. Their reported intervals are preserved in [the results](results.json). The runner requires all three intervals and 18 finite measurements.

In the original run, ngspice reported “out of interval” for three extra `FIND AT=7m` point queries on the input bus (`bus_end`), PAN (`end1`) and TILT (`end2`). There are no values for those individual instants. The published deck omits those three redundant queries. The circuit, integration settings, time steps and retained measurement statements are unchanged. Checks use the full integration windows and extrema instead of a sample at the boundary.

The alternative `sweep_trap` solver stopped on a timestep failure. Five exploratory runs were stopped to free computing resources. The three remaining alternatives were stopped after the first full run passed. Incomplete cases have only a status and input fingerprint. Only one solver completed, so the result lacks independent numerical corroboration.

## What the circuit represents

The source holds zero for 10 µs, then rises linearly to 12 V in 2 ms. Both converters share one electrical path.

| Section | Assumptions |
| --- | --- |
| Cable and J2 | 80 mΩ and 1 µH in the supply loop, plus 20 mΩ at the mated jack. This splits the 100 mΩ series resistance used in the [entry test](../entry.cir). Measure both values on the actual harness. |
| F1, Q1, D8 and D5 | 11 mΩ fuse. The entry test supplies Q1's body diode, voltage-dependent channel and gate capacitances, 2.2 kΩ R54, 12 V gate clamp and input suppressor. The channel reaches 20 mΩ at 10 V gate drive. |
| C20 | One 100 µF reservoir, with 38 mΩ ESR and 10 nH installed inductance. |
| Each buck | 10 mΩ feed, 15.1 µF effective input, 43 µF effective output and 3 mΩ ESR per bank. Each 10 µH winding has 57 mΩ DC resistance. The divider is 100 kΩ over 11 kΩ with 68 pF feedforward. The bootstrap has 100 nF and the switch node has 100 pF assumed parasitic capacitance. |

Both U3 and U4 use the same unmodified [TI TPS54302 SLVMBL9A archive](https://www.ti.com/lit/zip/SLVMBL9) with `STEADY_STATE=0`. The [runner](probe.py) verifies the vendor library against the SHA-256 in [run.py](../run.py) before extraction into a temporary directory. The archive and extracted model stay outside the tracked files. The two external EN nodes have explicit zero initial conditions. This compensates for ngspice ignoring the library's local `x1.en` and `x2.en` initial conditions. Both pins remain floating after initialization, as on the board.

## Interpreting the measurements

The run ends at 7 ms. The first 5.4 V crossing is timed from simulation start. Peak supply, capacitor and inductor currents and peak output voltages cover the entire run. The shared bus minimum covers 2.1–7 ms. Averages, output ripple and output minima use the final 6.5–7 ms window. Each recorded voltage is in volts, current in amperes and time in seconds. The positive C20 direction charges the capacitor. A peak current does not establish its RMS rating.

The screening checks require both rails to cross 5.4 V before 6.5 ms, average between 5.7 and 6.3 V at the end, stay above 4.8 V in that window, and remain below 7.4 V throughout. Peak source and inductor current checks use 5 A and 8 A respectively. The shared bus must stay above 11.4 V from 2.1 ms onward and below 12.6 V throughout. These bounds are engineering checks for this specific startup experiment.

## Limitations

The source has no current-limit or foldback model. The MOSFET, clamps and harness are approximations. The switching models share ideal ground and omit temperature effects. Identical channel values can correlate switching edges. Real tolerances, servo electronics, wiring transients, contact bounce and motor regeneration can change the result. The simulated resistors draw no current at zero voltage. Servo startup and constant-current load behavior can differ substantially.

Follow the [first-board procedure](../../../BRINGUP.md) before testing hardware. With accessories and servos disconnected, capture the shared bus, supply current and both rails together during a controlled power-up. Repeat with incremental dummy loads. Check the actual adapter for current limiting and repeated restarts. Retain the [thermal limits](../../thermal/README.md) until measurements on a real board support a higher load.

## Reproduce the screen

Use Python 3 and ngspice 47 with KLU and XSPICE. From this directory, verify the saved results offline or run the switching models with a local copy of TI's archive.

```sh
python3 probe.py --audit
curl --fail --location https://www.ti.com/lit/zip/SLVMBL9 --output /tmp/slvmbl9.zip
python3 probe.py --ti /tmp/slvmbl9.zip --case sweep_gear
```

Repeat `--case` to compare settings in parallel. Each invocation prints JSON to standard output. A solver failure produces a nonzero exit status. The runner checks the circuit against J2 and the board parts, and checks the protection network against [entry.cir](../entry.cir). The stored SHA-256 for each case covers the netlist, solver settings and TI library digest. The offline check rejects stale fingerprints, missing measurements, nonfinite results and electrical values attached to failed or interrupted cases.

The default case is `sweep_gear`. The regular cases limit the timestep to 20 ns. The two `sweep` cases allow up to 100 ns and set XSPICE's truncation-error multiplier to 7. The `sweep_gear` case uses Gear integration with KLU, 0.7% relative tolerance and a numerical 100 MΩ shunt. All solvers take adaptive timesteps. Switching extrema are sensitive to integration settings. The full run took about 14 minutes on the test laptop.
