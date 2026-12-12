# Servo to switch harness coupling

Four-port openEMS runs with 160 mm of shared routing. Both pairs have 2 mm conductor pitch. The field results are for differential wire pairs in air. See [assumptions and reproduction](README.md).

![Near-end coupling spectra for each harness](pickup.png)

| Harness | M (nH) | Straight reference (nH) | S31 at 100 MHz (dB) | Max σ | Max reciprocity error |
| --- | ---: | ---: | ---: | ---: | ---: |
| [close](close.s4p) | 4.6082 | 5.577 | -36.90 | 1.00081 | 6.67e-05 |
| [spaced](spaced.s4p) | 1.4475 | 1.304 | -47.17 | 1.00069 | 4.32e-05 |
| [twisted](twisted.s4p) | 0.0658 | — | -71.26 | 1.00105 | 3.06e-06 |
| [tail](tail.s4p) | 0.3596 | — | -60.58 | 1.00129 | 4.94e-05 |

## Coupled transients at the limit input

Worst absolute excursions across both assumed polarities and both switch states in each case. The minimum margin uses the more restrictive of the high and low logic budgets.

| Harness | Edge | External node excursion (mV) | MCU excursion (µV) | Remaining logic margin (V) |
| --- | --- | ---: | ---: | ---: |
| close | 10 µs | 2.556 | 131.06 | 0.623 |
| close | 100 ns stress | 255.909 | 244.30 | 0.584 |
| spaced | 10 µs | 0.802 | 41.17 | 0.623 |
| spaced | 100 ns stress | 80.389 | 78.02 | 0.584 |
| twisted | 10 µs | 0.056 | 5.05 | 0.623 |
| twisted | 100 ns stress | 59.764 | 87.20 | 0.584 |
| tail | 10 µs | 0.199 | 10.23 | 0.623 |
| tail | 100 ns stress | 62.785 | 91.66 | 0.584 |

The first column of voltages is measured at EXT in the model. The second uses the filtered MCU pin. These values apply to the stated model and stimuli. Ground bounce, connector resistance, third wires, ESD discharge and powered module behavior require separate checks.
