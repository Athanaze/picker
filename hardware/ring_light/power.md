# One camera output and both servos

The same 12 V adapter supplies both converters and one illuminated ring through one relay. Both servo currents are continuous assumptions. Actual peak current, braking, temperature and duty cycle need measurement. A result above 5 A means unavailable load. A lower result still requires the [thermal](../cam_io/rev_e/sim/thermal.md) and [hot relay pickup](../cam_io/rev_e/sim/relay.md) checks.

## Ring alone

| Corner | Light V | Light A |
|---|---:|---:|
| Nominal | 12.00 | 0.299 |
| High draw | 12.60 | 0.453 |
| Low draw | 11.40 | 0.156 |

## Combined demand

| Supply and LED corner | A per servo | Efficiency | V at ring | Ring A | Adapter A |
|---|---:|---:|---:|---:|---:|
| 12 V typical | 0 | — | 11.79 | 0.283 | 0.346 |
| 12 V typical | 1 | 95% | 11.54 | 0.265 | 1.589 |
| 12 V typical | 1 | 90% | 11.52 | 0.264 | 1.659 |
| 12 V typical | 2 | 95% | 11.28 | 0.246 | 2.890 |
| 12 V typical | 2 | 90% | 11.25 | 0.244 | 3.038 |
| 12 V typical | 2.5 | 95% | 11.14 | 0.236 | 3.565 |
| 12 V typical | 2.5 | 90% | 11.10 | 0.234 | 3.756 |
| 12 V typical | 3 | 95% | 11.00 | 0.226 | 4.260 |
| 12 V typical | 3 | 90% | 10.95 | 0.223 | 4.495 |
| 11.4 V low line, low hot Vf | 0 | — | 11.11 | 0.341 | 0.403 |
| 11.4 V low line, low hot Vf | 1 | 95% | 10.70 | 0.312 | 1.754 |
| 11.4 V low line, low hot Vf | 1 | 90% | 10.68 | 0.310 | 1.832 |
| 11.4 V low line, low hot Vf | 2 | 95% | 10.27 | 0.280 | 3.223 |
| 11.4 V low line, low hot Vf | 2 | 90% | 10.22 | 0.276 | 3.395 |
| 11.4 V low line, low hot Vf | 2.5 | 95% | 10.03 | 0.262 | 4.012 |
| 11.4 V low line, low hot Vf | 2.5 | 90% | 9.97 | 0.257 | 4.239 |
| 11.4 V low line, low hot Vf | 3 | 95% | 9.79 | 0.244 | 4.847 |
| 11.4 V low line, low hot Vf | 3 | 90% | 9.70 | 0.238 | **5.136 over** |

## Model and limits

The [ngspice model](power.py) uses 72 individual piecewise-linear LED characteristics from the [optical and current study](performance.md) and 24 ballast resistors. Every case checks the analytical solution and current balance. This is an independent circuit solution using the same part data. The light is not current regulated. Its brightness changes with bus voltage.

Nominal uses 6.99 V servo rails and a 100 mΩ cable loop. Low line uses 7.13 V and 200 mΩ. Both include [108 mΩ of input path](../cam_io/rev_e/sim/README.md), a 30 mA reserve, one 360 Ω coil and 500 mΩ from the protected bus to the ring, including 260 mΩ for the accessory fuse, 100 mΩ for the contact and 140 mΩ assumed for terminals and wiring. The second output is disconnected. Converter loads draw constant input power. This DC calculation assumes a stiff source, closed contacts and intact LEDs. It excludes startup, current limiting, motion transients and adapter collapse. Check for brightness changes during movement with the real camera and supply.
