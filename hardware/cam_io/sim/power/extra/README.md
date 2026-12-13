# High-input staggered load

These [switching tests](../README.md#switching-tests) exercise the 12.6 V corner with both independent TPS54302 models. Q1 is fully enhanced at 20 mΩ. The 100 µF radial C20 includes 38 mΩ ESR and an assumed 10 nH installed inductance. The shared cable has 50 mΩ and 1 µH, F1 adds 11 mΩ and the load includes two coils and two 24 Ω accessories. Each converter uses 12 µH and effective 10 µF input plus 30 µF output. Each servo lead has 80 mΩ and 400 nH.

Each load rises from 0.75 A to 3 A over 10 µs, remains at 3 A for the indicated duration, then falls over 10 µs. The steps start at 255 and 330 µs. The supply is ideal behind the lead and can exceed the real adapter rating. The simultaneous full-load interval is a stress test outside the [combined operating budget](../README.md#loading-to-test).

## 225 µs hold

Both independent numerical settings completed this full-duration test. The loads overlap at 3 A for 150 µs. The summary combines both channels from 205 to 735 µs. C20 current and output averages use the overlap interval from 417 to 482 µs. The recovery measurement covers 685–735 µs. [Full-duration results](long_results.json) use SI units.

| SW node capacitances | Relative tolerance | Both rails | Servo ends | Peak inductor | Peak source | C20 RMS during overlap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [110 / 115 pF](staggered_110p_225us.cir) | 0.7% | 5.730–6.334 V | 5.480–6.281 V | 3.428 A | 4.387 A | 1.284 A |
| [75 / 80 pF](staggered_75p_225us.cir) | 1.0% | 5.740–6.333 V | 5.490–6.284 V | 3.427 A | 4.387 A | 1.288 A |

## 160 µs hold

This shorter case has 85 µs of overlapping load. The summary spans 205–625 µs. The overlap measurements use 390–422 µs and the recovery averages use 575–625 µs. [Shorter test results](results.json) use the same units.

| SW node capacitances | Relative tolerance | Both rails | Servo ends | Peak inductor | Peak source | C20 RMS during overlap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [110 / 115 pF](staggered_110p.cir) | 0.7% | 5.730–6.316 V | 5.480–6.267 V | 3.428 A | 4.387 A | 1.290 A |
| [75 / 80 pF](staggered_75p.cir) | 1.0% | 5.740–6.317 V | 5.490–6.266 V | 3.427 A | 4.387 A | 1.276 A |

All four decks use the unmodified TI model in steady-state mode with a maximum step of 10 ns. The initial 205 µs are excluded for controller initialization. The SW node capacitances help numerical convergence and have not been measured. Agreement between solver settings does not validate the actual load, guarantee thermal margin or establish final settling time.

## Reproduction and solver limits

The [main runner](../run.py) with `--ti` runs and checks all four cases. To run only these cases, start here with ngspice 47 and the TI archive. Verify the SHA-256 of the extracted library against the value pinned in the runner.

```sh
tmpdir=$(mktemp -d)
curl --fail --location https://www.ti.com/lit/zip/SLVMBL9 --output "$tmpdir/ti.zip"
unzip -p "$tmpdir/ti.zip" TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB > "$tmpdir/model.lib"
sha256sum "$tmpdir/model.lib"
printf 'set ngbehavior=ps\n' > "$tmpdir/.spiceinit"
cp staggered_*.cir "$tmpdir/"
(cd "$tmpdir" && for deck in staggered_*.cir; do ngspice -b "$deck"; done)
```

The [original dual deck](../dual.cir) with a 450 µs first step, 0.5% relative tolerance, 100/105 pF SW node capacitances and 5 ns maximum step stopped at 756.086 µs in the vendor model with a timestep error. The successful runs above retain the same 75 µs delay and electrical loading, moving the first step earlier and changing numerical settings. No partial results from the failed run are included. To investigate it independently after the commands above, run the following.

```sh
cp ../dual.cir "$tmpdir/"
printf '%s\n' '.param vs=12.6 lead=.05 bulk_esr=.038 cin=10u cout=30u ind=12u dcr=57m wire=.08 esr=.003 iset=.75 lag=75u' > "$tmpdir/corner.inc"
(cd "$tmpdir" && ngspice -b dual.cir)
```

All of these cases start from precharged capacitors. Closed-loop cold startup remains unverified.
