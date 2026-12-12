# High-input staggered load at 80 mΩ

This supplements the [main switching tests](../README.md#switching-tests) for the selected 100 µF, 35 V C20. The original 225 µs hold at the 12.6 V input corner hit a timestep error. This **shorter 160 µs hold** uses the same unmodified TI library in steady-state mode and a 10 ns maximum step. A subsequent run restored the longer hold with both alternate solver settings. Cold startup remains unverified.

Two independent TPS54302 models share a 12.6 V source through 50 mΩ and 1 µH, plus 11 mΩ fuse and 13 mΩ reverse protection. Both coils and two 24 Ω loads are present. Each converter uses 12 µH and effective 10 µF input plus 30 µF output. Each servo cable has 80 mΩ and 400 nH. Outputs step from 0.75 A to 3 A at 255 and 330 µs, with 10 µs rise and fall times. Both channels demand 3 A together for 85 µs. The interval is deliberately outside the recommended combined load budget.

| SW node capacitances | Solver relative tolerance | Both rails | Servo ends | Peak inductor | Peak source |
| --- | ---: | ---: | ---: | ---: | ---: |
| [110 / 115 pF](staggered_110p.cir) | 0.7% | 5.730–6.317 V | 5.480–6.266 V | 3.429 A | 4.315 A |
| [75 / 80 pF](staggered_75p.cir) | 1.0% | 5.738–6.318 V | 5.489–6.266 V | 3.429 A | 4.315 A |

[Raw measurements](results.json) use SI units. The first 205 µs are discarded while the steady-state controller initializes. The load overlap averages use 390–422 µs, and recovery averages use 575–625 µs. Each deck declares its solver options and its assumed switch-node parasitics. The parasitics assist numerical convergence. They have not been measured. The averages at 575–625 µs capture the recovery transient. They do not establish final settling time. Two additional attempts at 0.5% solver tolerance stopped with timestep errors. No additional safety or thermal margin follows from this test.

## Restoring the 225 µs hold

Both alternate settings also completed the original 225 µs stress duration. The load at 3 A now overlaps for 150 µs. The simulation runs to 735 µs. The summary uses 417–482 µs during overlap and 685–735 µs during recovery. See the [full-duration measurements](long_results.json). Agreement between two numerical settings does not validate the assumed switching-node capacitance or actual servo current.

| SW node capacitances | Solver relative tolerance | Both rails | Servo ends | Peak inductor | Peak source |
| --- | ---: | ---: | ---: | ---: | ---: |
| [110 / 115 pF](staggered_110p_225us.cir) | 0.7% | 5.730–6.334 V | 5.480–6.281 V | 3.429 A | 4.315 A |
| [75 / 80 pF](staggered_75p_225us.cir) | 1.0% | 5.738–6.334 V | 5.489–6.283 V | 3.429 A | 4.315 A |

## Reproduction

Run from this directory with ngspice 47. The library SHA-256 matches the one pinned in [run.py](../run.py). Within the temporary directory ngspice reads the local PSpice compatibility setting.

```sh
tmpdir=$(mktemp -d)
curl --fail --location https://www.ti.com/lit/zip/SLVMBL9 --output "$tmpdir/ti.zip"
unzip -p "$tmpdir/ti.zip" TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB > "$tmpdir/model.lib"
printf 'set ngbehavior=ps\n' > "$tmpdir/.spiceinit"
cp staggered_*.cir "$tmpdir/"
(cd "$tmpdir" && for deck in staggered_*.cir; do ngspice -b "$deck"; done)
```
