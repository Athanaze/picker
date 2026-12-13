# Servo voltage after a sudden load release

**The present circuit can cross the provisional 7.4 V test ceiling in the model even without motor regeneration.** The [earlier 7.302 V result](filter.md#load-release-at-peak-inductor-current) starts at high-side turn-off. A load that disappears just after turn-on leaves the rest of that pulse feeding the output. At the same high-static corner the calculated peak reaches 7.420 V. These are stress cases. The actual servo waveform and acceptable short-pulse voltage are unknown.

## Last pulse on either axis

The [TI TPS56837H data sheet, §§6.3.1, 6.3.7 and 6.3.12](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=12) describes a timed high-side pulse, a possible frequency reduction above 62% duty, and overvoltage protection near 125% of target. That protection is too high to enforce 7.4 V. Assume the active pulse completes and no subsequent pulse starts. Use 500 kHz nominal. The 400 kHz case explores a longer pulse at 10.5 V local input. Neither timing is a guaranteed limit.

A 3 A total load, except where noted, falls linearly to 3 mA. **End** reproduces an abrupt release when the high side turns off. The next three columns give the highest rail voltage in a sweep of 101 release times across the on-time for each fall duration. The largest peak in each sweep occurred at turn-on. The last two columns are signed voltage and capacitor energy remaining to 7.4 V for the abrupt sweep. Negative values indicate overshoot.

| Case | Local V | kHz | µF | On µs | End V | Abrupt V | 0.2 µs V | 1 µs V | mV left | µJ left |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Nominal | 12 | 500 | 40 | 1.180 | 7.099 | 7.185 | 7.178 | 7.149 | +215 | +63 |
| High static | 12.6 | 500 | 28 | 1.145 | 7.302 | 7.420 | 7.410 | 7.369 | -20 | -4 |
| High static, 2019 curve | 12.6 | 500 | 41 | 1.145 | 7.247 | 7.329 | 7.322 | 7.293 | +71 | +21 |
| High static, 2016 curve | 12.6 | 500 | 52 | 1.145 | 7.222 | 7.287 | 7.281 | 7.259 | +113 | +43 |
| High static, low bus | 10.5 | 500 | 28 | 1.375 | 7.289 | 7.431 | 7.421 | 7.380 | -31 | -6 |
| High static, longer pulse | 10.5 | 400 | 28 | 1.719 | 7.299 | 7.476 | 7.466 | 7.425 | -76 | -16 |
| Longer pulse, 2.5 A | 10.5 | 400 | 28 | 1.715 | 7.255 | 7.403 | 7.395 | 7.360 | -3 | -1 |
| Longer pulse, 35 µF | 10.5 | 400 | 35 | 1.719 | 7.265 | 7.408 | 7.400 | 7.367 | -8 | -2 |
| Longer pulse, 42 µF | 10.5 | 400 | 42 | 1.719 | 7.242 | 7.362 | 7.355 | 7.327 | +38 | +12 |
| Longer pulse, lower divider | 10.5 | 400 | 28 | 1.661 | 7.062 | 7.232 | 7.222 | 7.182 | +168 | +34 |

## What the component values mean

* Nominal uses 6.99 V and 4.7 µH. Other cases use 5.64 µH and a 7.12736 V high static target unless the divider changes. This combines the [feedback and temperature assumptions](filter.md#setpoint-startup-and-supervision) with the high inductance tolerance. The 0.609 V feedback limit comes from TI's 5 V continuous-conduction test. Its use here is an extrapolation.
* C25–C27 and C39 on pan, C33–C35 and C43 on tilt are four 22 µF Samsung CL31A226KAHNNNE per rail. Graph 3 of the [2016 sheet](https://www.components-store.kr/datasheets/54/CL31A226KAHNNNE.pdf) and [2019 sheet](https://datasheet.octopart.com/CL31A226KAHNNNE-Samsung-Electro-Mechanics-datasheet-182024232.pdf) suggests about 52 and 41 µF respectively at 7 V. The later graph suggests about 38 µF at 7.4 V. Applying 0.90 × 0.85 and rounding down gives the 28 µF stress point. The graphs use 120 Hz and 0.5 V RMS. Bias, temperature, ageing, frequency and lot variation need measurement. No minimum effective capacitance is established.
* **Options for review.** Five or six equivalent ceramics scale that assumed low point to 35 or 42 µF. A hypothetical 20.5 kΩ / 2 kΩ divider gives 6.75 V nominal and 6.883 V high static. Neither change is assumed fitted. Check real effective capacitance, the upper limit in TI Table 7-2, layout, startup and loop response before changing the bank. Lower voltage also reduces available torque. Neither change provides a sustained braking sink.

## Model checks and bench decision

[phase.py](phase.py) solves the linear series LC equations exactly within each switch state and linear load interval. It finds the continuous periodic starting current and capacitor voltage, adjusts duty for the target mean voltage, then locates the first output crest during freewheel. It assumes 20.4 and 9.5 mΩ high and low switches, 14 mΩ winding resistance and 1 mΩ bank ESR. There is no controller model, extra pulse, harness, contact inductance, servo capacitance, regeneration or switching spike. Signed energy is ½ C (7.4² − Vpeak²). The result is local to one converter.

Run `python3 sim/phase.py` from Rev E2 with ngspice on PATH. Seven independent ngspice integrations of the same circuit and timings must agree within 0.1 mV. The two end-of-pulse checks must match [the passive calculation](filter.md#load-release-at-peak-inductor-current) within 2 mV. Use `--write` to regenerate this file. Agreement checks arithmetic only.

Before connecting either servo, test asynchronously timed electronic-load releases at increasing current and several slew rates. Scope SW and the voltage across the output bank and at the actual plug. Check low and high bus voltage and hot operation. Separately characterize returned charge and energy during braking on an instrumented fixture. Keep full-load use blocked until the voltage envelope is verified. If necessary, size a clamp or braking sink from the measured data and repeat stability, thermal and fault tests.
