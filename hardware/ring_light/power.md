# One camera output and both servos

The same 12 V adapter supplies both converters and one illuminated ring through one relay. Both servo currents are continuous assumptions. Actual peak current, braking, temperature and duty cycle need measurement. A result above 5 A means unavailable load. A lower result still requires the [thermal](../cam_io/rev_e/sim/thermal.md) and [hot relay pickup](../cam_io/rev_e/sim/relay.md) checks.

## Ring alone

| Corner | Light V | Light A |
|---|---:|---:|
| Nominal | 12.00 | 0.311 |
| High draw | 12.60 | 0.472 |
| Low draw | 11.40 | 0.163 |

## Wiring across the four seams

The first board takes the feed. Each wire plus its two joints and local copper adds an assumed resistance per rail. The simulation checks both rails and KCL at each section. Values are sensitivity tests. Check the actual drop under load. A large drop or warm joint needs inspection.

| Supply | mΩ per wire path | Total A | First jumper A | V on last board | Drop mV |
|---|---:|---:|---:|---:|---:|
| Nominal | 10 | 0.311 | 0.249 | 11.988 | 12.4 |
| Nominal | 50 | 0.309 | 0.246 | 11.939 | 61.5 |
| High draw | 10 | 0.471 | 0.377 | 12.581 | 18.8 |
| High draw | 50 | 0.468 | 0.373 | 12.507 | 93.2 |

## Combined demand

| Supply and LED corner | A per servo | Efficiency | V at ring | Ring A | Adapter A |
|---|---:|---:|---:|---:|---:|
| 12 V typical | 0 | — | 11.78 | 0.295 | 0.358 |
| 12 V typical | 1 | 95% | 11.53 | 0.276 | 1.599 |
| 12 V typical | 1 | 90% | 11.52 | 0.275 | 1.670 |
| 12 V typical | 2 | 95% | 11.27 | 0.256 | 2.900 |
| 12 V typical | 2 | 90% | 11.24 | 0.254 | 3.049 |
| 12 V typical | 2.5 | 95% | 11.13 | 0.246 | 3.575 |
| 12 V typical | 2.5 | 90% | 11.10 | 0.243 | 3.766 |
| 12 V typical | 3 | 95% | 10.99 | 0.235 | 4.269 |
| 12 V typical | 3 | 90% | 10.95 | 0.232 | 4.505 |
| 11.4 V low line, low hot Vf | 0 | — | 11.09 | 0.355 | 0.416 |
| 11.4 V low line, low hot Vf | 1 | 95% | 10.69 | 0.324 | 1.767 |
| 11.4 V low line, low hot Vf | 1 | 90% | 10.67 | 0.322 | 1.845 |
| 11.4 V low line, low hot Vf | 2 | 95% | 10.26 | 0.290 | 3.235 |
| 11.4 V low line, low hot Vf | 2 | 90% | 10.21 | 0.287 | 3.407 |
| 11.4 V low line, low hot Vf | 2.5 | 95% | 10.02 | 0.272 | 4.024 |
| 11.4 V low line, low hot Vf | 2.5 | 90% | 9.96 | 0.267 | 4.251 |
| 11.4 V low line, low hot Vf | 3 | 95% | 9.78 | 0.253 | 4.858 |
| 11.4 V low line, low hot Vf | 3 | 90% | 9.69 | 0.247 | **5.147 over** |

## Model and limits

The [ngspice model](power.py) uses 75 individual piecewise-linear LED characteristics from the [optical and current study](performance.md) and 25 ballast resistors. Every case checks the analytical solution and current balance. This is an independent circuit solution using the same part data. The light is not current regulated. Its brightness changes with bus voltage.

Nominal uses 6.99 V servo rails and a 100 mΩ cable loop. Low line uses 7.13 V and 200 mΩ. Both include [108 mΩ of input path](../cam_io/rev_e/sim/README.md), a 30 mA reserve, one 360 Ω coil and 500 mΩ from the protected bus to the ring, including 260 mΩ for the accessory fuse, 100 mΩ for the contact and 140 mΩ assumed for terminals and wiring. The combined table uses zero inter-board drop to retain the higher total load. The second output is disconnected. Converter loads draw constant input power. This DC calculation assumes a stiff source, closed contacts and intact LEDs. It excludes startup, current limiting, motion transients and adapter collapse. Check for brightness changes during movement with the real camera and supply.
