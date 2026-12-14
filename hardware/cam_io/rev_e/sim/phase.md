# Rev E5 servo voltage after a sudden load release

**Keep loaded motion on hold until the physical board and servos have been tested.** With six output capacitors per axis and a 6.99 V target, the highest simulated 3 A peak in the 400–500 kHz sweep is 7.365 V. This leaves only 10.9 µJ to the provisional 7.4 V ceiling. Slower switching or a larger load can cross it even before a motor returns energy.

## Last pulse on either axis

A load can disappear just as the high-side switch turns **on**, leaving the whole pulse feeding the bank. At 12.6 V and 500 kHz the high-static case then reaches 7.324 V. A release at [turn-off](filter.md#load-release-at-peak-inductor-current) gives only 7.244 V.

The [TI TPS56837H data sheet, §§6.3.1, 6.3.7 and 6.3.12](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=12) describes a timed high-side pulse, possible frequency reduction above 62% duty and overvoltage protection near 125% of target. That protection cannot enforce 7.4 V. Assume the active pulse finishes and no subsequent pulse starts. The 500 kHz frequency is typical. The 400 and 300 kHz cases explore longer pulses. Neither is a measured operating point or a guaranteed lower bound.

The total load is 3 A unless specified. It drops to 3 mA. **End** assumes abrupt release at high-side turn-off. Each of the next three columns gives the maximum across 101 release times from turn-on through turn-off, for the indicated linear fall duration. Every sweep peaked at turn-on. The last columns give voltage and stored energy remaining to 7.4 V for the abrupt sweep. Negative values indicate overshoot.

| Case | Local V | kHz | µF | On µs | End V | Abrupt V | 0.2 µs V | 1 µs V | mV left | µJ left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Nominal | 12 | 500 | 60 | 1.180 | 7.063 | 7.121 | 7.116 | 7.096 | +279 | +121.6 |
| High static | 12.6 | 500 | 42 | 1.145 | 7.244 | 7.324 | 7.317 | 7.289 | +76 | +23.5 |
| High static, 2019 curve | 12.6 | 500 | 61 | 1.145 | 7.208 | 7.263 | 7.259 | 7.239 | +137 | +61.1 |
| High static, 2016 curve | 12.6 | 500 | 79 | 1.145 | 7.190 | 7.233 | 7.229 | 7.214 | +167 | +96.7 |
| Longer pulse | 10.5 | 400 | 42 | 1.719 | 7.242 | 7.362 | 7.355 | 7.327 | +38 | +11.8 |
| Low bus, 2 A | 9.9 | 400 | 42 | 1.816 | 7.185 | 7.269 | 7.265 | 7.246 | +131 | +40.2 |
| Low bus, 2.5 A | 9.9 | 400 | 42 | 1.820 | 7.209 | 7.315 | 7.309 | 7.286 | +85 | +26.3 |
| Low bus, 3 A | 9.9 | 400 | 42 | 1.824 | 7.238 | 7.365 | 7.358 | 7.331 | +35 | +10.9 |
| Low bus, upper capacitance | 9.9 | 400 | 102 | 1.824 | 7.173 | 7.226 | 7.223 | 7.212 | +174 | +129.6 |
| Sensitivity, slower switching | 9.9 | 300 | 42 | 2.432 | 7.249 | 7.417 | 7.410 | 7.383 | -17 | -5.2 |
| Sensitivity, 4 A | 9.9 | 400 | 42 | 1.832 | 7.310 | 7.477 | 7.468 | 7.432 | -77 | -24.1 |

The full 3 A sweep evaluates 21,816 combinations at 7.12736 V high static. It covers local inputs of 9.9, 10.5, 12 and 12.6 V, switching at 400 and 500 kHz, 3.76, 4.70 and 5.64 µH, and 42, 60 and 102 µF. The low bus comes from the [adverse 5 A input calculation](thermal.md#where-the-adapter-reaches-5-a). The table gives selected cases and extra sensitivities. Nominal uses 6.99 V and 4.7 µH. Other rows use 5.64 µH and the [high feedback estimate](filter.md#setpoint-startup-and-supervision). The [biased bank values](filter.md#capacitance-under-bias) are estimates. The sweep varies them independently to test sensitivity. No minimum capacitance or servo current limit has been established.

## How little braking energy fits

At the 9.9 V, 400 kHz, 3 A crest, the 42 µF bank has about **1.47 µC** of charge headroom. Treat the crest as the voltage of a fixed, isolated capacitor. Then ΔQ = C × (7.4 − Vpeak) and ΔE = ½ C × (7.4² − Vpeak²). A net current into the bank of 100 mA would use that headroom in 14.7 µs. At 500 mA it takes 2.9 µs. A 100 mA return lasting 20 µs would reach approximately 7.413 V.

These are illustrative post-crest calculations. They do not predict S2000ML braking waveforms or establish a safe energy allowance. Harness inductance, capacitor bias, simultaneous current return during the active pulse and other losses can change the plug voltage. The two rails are independent. There is no dedicated braking sink.

## Model checks and bench decision

[phase.py](phase.py) solves the linear series LC equations within each switch state and load interval. It calculates periodic initial current and voltage, adjusts duty for the target mean voltage, then finds the first output crest during freewheel. The model uses 20.4 and 9.5 mΩ high and low switches, 14 mΩ winding resistance and 1 mΩ bank ESR. It omits the control loop, extra pulses, harness, contact inductance, servo capacitance, regeneration and switching spikes.

Run `python3 sim/phase.py` from Rev E5 with ngspice on PATH. The script checks 11 independent ngspice integrations of the same circuit and timings to 0.1 mV, checks the nominal and high-static turn-off benchmarks to 2 mV and verifies this report. Run `python3 sim/release.py` to compare all five [passive cases](filter.md#load-release-at-peak-inductor-current) against the timing model. Use `python3 sim/phase.py --write` to regenerate this report. Agreement tests the calculations only.

1. Start with electronic loads, lights off and servos disconnected. Measure the actual switch on-time and converter input. Sweep asynchronous releases at several slew rates, starting with low current. Check the bank and distal plug at once at high and low line and on a warm board. Stop on overshoot, dropout, excessive heating or oscillation.
2. Confirm the servo limits and [verify stability](filter.md#before-connecting-the-servos). Only then test unloaded reversals on a restrained fixture. Record synchronized plug voltage and bidirectional current. [capture.py](capture.py) integrates negative power and reports `largest_reverse_event` per port. Review the [event warnings](README.md#recording-real-motion) and check the raw traces for clipping, noise, probe bandwidth, polarity and channel alignment.
3. Compare the plug peaks including measurement uncertainty to the verified servo limits. Do not proceed to loaded use until the voltage, current and thermal limits hold at both axes under representative motion. If braking pushes voltage too high, measure returned pulse energy, size a sink or clamp and repeat the stability, thermal and fault checks.
