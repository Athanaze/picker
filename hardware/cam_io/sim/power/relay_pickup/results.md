# K1 and K2 hot restart sensitivity

The supply calculation uses 6.278 V per servo rail. The [driver sweep](../signals.json) covers 4.06–5.40 mA at the GPIO and up to 97.8 mV across Q2 or Q3 in its on state.

Pairs use 0.10 / 0.30 V transistor drops. Margin compares the coil voltage just before the second contact closes with 10.44 V at a 60 °C winding. Negative values flag possible missed pickup. The crossing temperature is a sensitivity estimate. See [assumptions and bench checks](README.md).

| Adapter V | A per servo | J2 loop mΩ | VIN before V | VIN after V | Margin mV | Crossing °C |
|---:|---:|---:|---:|---:|---:|---:|
| 11.4 | 0.5 | 50 | 11.015 | 10.860 | +475 / +275 | 73.2 / 67.6 |
| 11.4 | 0.5 | 100 | 10.951 | 10.770 | +411 / +211 | 71.4 / 65.9 |
| 11.4 | 1.5 | 50 | 10.582 | 10.420 | +42 / -158 | 61.2 / 55.6 |
| 11.4 | 1.5 | 100 | 10.438 | 10.246 | -102 / -302 | 57.2 / 51.6 |
| 12.0 | 0.5 | 50 | 11.625 | 11.470 | +1085 / +885 | 90.1 / 84.6 |
| 12.0 | 0.5 | 100 | 11.562 | 11.382 | +1022 / +822 | 88.4 / 82.8 |
| 12.0 | 1.5 | 50 | 11.217 | 11.056 | +677 / +477 | 78.8 / 73.2 |
| 12.0 | 1.5 | 100 | 11.080 | 10.891 | +540 / +340 | 75.0 / 69.4 |
