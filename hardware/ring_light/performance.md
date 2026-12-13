# Light, current and cooling estimates

At 12 V the bare ring draws about **0.30 A (3.6 W)** in the typical model. Estimated output is **349 lm** before a diffuser. The highest intact load tested draws **0.453 A**. Verify the actual current, brightness and temperatures before using the camera board’s 0.5 A output. The robot's shared 5 A supply must also have room for the light.

## Electrical model

The design has 24 parallel branches of three [Honglitronic HR6 LEDs](https://jlcpcb.com/partdetail/C516132) and one [300 Ω resistor](https://jlcpcb.com/partdetail/18575-1206W4F3000T5E/C17887) each. The solver interpolates the [typical curves on page 5](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=5) and solves `Vring = 3 × Vf(I) + I × R`. Voltages below are measured at the ring. Cable, relay and upstream voltage drops may dim it further.

| Case | V at ring | mA per branch | A total | W total | mW per resistor |
|---|---:|---:|---:|---:|---:|
| Low supply, high Vf | 11.4 | 6.51 | 0.156 | 1.78 | 12.9 |
| Typical | 11.4 | 10.64 | 0.255 | 2.91 | 33.9 |
| Typical | 12 | 12.45 | 0.299 | 3.59 | 46.5 |
| Typical | 12.6 | 14.27 | 0.343 | 4.32 | 61.1 |
| Warm | 12 | 13.75 | 0.330 | 3.96 | 55.8 |
| High supply, low hot Vf | 12.6 | 18.89 | 0.453 | 5.71 | 105.3 |

At 60 mA, Vf is 2.8–3.4 V with ±0.1 V measurement allowance. Shifting the typical curve by −0.35 V or +0.45 V extrapolates this spread to lower currents. The warm stress adds an assumed −2 mV/K over 60 K. The combined low hot shift is -0.47 V. The [resistor sheet](https://datasheet.lcsc.com/datasheet/pdf/0a975aaa49b7c97f38a963127be4a823.pdf?productCode=C17887) gives 1% tolerance and ±100 ppm/K. The two extremes include 60 K of drift. All branches take the same extreme together.

These are sensitivity cases. Low-current Vf has no specified minimum. At 12.6 V with 295.2 Ω, all branches at 20.83 mA would reach the output limit if each LED dropped **2.15 V**. Check actual hot current and reserve margin. There is no reverse-polarity protection.

### Faults on a single branch

The remaining 23 branches use the high-supply, low hot Vf case.

| Fault | A total | mW in affected resistor |
|---|---:|---:|
| One LED open | 0.434 | 0 |
| One LED shorted | 0.461 | 206 |
| Two LEDs shorted | 0.469 | 349 |
| Three LEDs shorted | 0.477 | 538 |

The 1206 resistor is rated 250 mW through 70 °C with derating above that. A branch can overheat even when total current stays below 0.5 A. A shorted resistor defeats its branch current limit. Use a protected source, inspect for bridges and test with current limiting before relay operation.

## Bare ring on a flat target

The [LED sheet](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=3) gives 120° full width at half intensity, nominal 4000 K (3800–4250 K), minimum Ra 95 and typical 22 lm **at 60 mA**. At 12.5 mA the estimated relative intensity is 0.22. Flux assumes the angular distribution stays the same. Check colour and camera exposure at the actual current. The supplier sheet is marked under development.

Each LED is a forward-facing Lambertian point source on a 90 mm radius, spaced every 5° (7.85 mm chord). For parallel planes each contributes `E = (lumens per LED / π) × z² / d⁴`, where z is the axial gap and d the full source-to-point distance in metres. No reflections, lens shadows or ambient light are included.

| Distance from LEDs | Centre lux | Lux 50 mm off centre |
|---|---:|---:|
| 15 cm | 2671 | 2562 |
| 30 cm | 1040 | 1001 |
| 50 cm | 417 | 410 |

## Diffuser spacing

Compare illumination on the **inside face** of a flat 150–190 mm annular diffuser. The first percentage compares a point halfway between adjacent LEDs to a point over one LED at the same radius. The second estimates how much light strikes the annulus directly by integrating the same angular model. Uncaptured rays can escape around its edges. Neither column predicts printed plastic transmission.

| Gap from emitting surface | Midpoint / peak | Flux hitting annulus |
|---|---:|---:|
| 4 mm | 49.8% | 87.0% |
| 6 mm | 82.6% | 77.8% |
| 8 mm | 95.2% | 69.8% |
| 10 mm | 98.8% | 63.1% |
| 12 mm | 99.7% | 57.4% |

Start bare for maximum output. For visible dots or multiple reflections, try a removable opal insert at 8 mm. A wider outer lip or reflective sidewall can recover some spill. Compare a thin white ABS sample and opal plastic at fixed camera exposure and white balance. Check for layer stripes, colour shift and heat build-up.

## Thermal sensitivity at 30 °C

The 1.6 mm FR-4 ring has 106.8 cm² per face before mounting holes. Treat all electrical power as heat, with no heat sink or cooling through wires. A uniform-temperature sheet gives `T = 30 °C + watts / (exposed faces × area × h)`, where h is an assumed effective surface coefficient including convection and radiation.

| Exposed faces | h in W/(m²·K) | Typical 3.59 W | High 5.71 W |
|---|---:|---:|---:|
| 2 | 15 | 41 °C | 48 °C |
| 2 | 10 | 47 °C | 57 °C |
| 2 | 5 | 64 °C | 83 °C |
| 1 | 5 | 97 °C | 137 °C |

The one-face case illustrates restricted cooling. Treat extreme values as failed scenarios. Uniform heat spreading misses local hot spots and this calculation cannot establish LED junction temperature. The LED sheet lists 85 °C maximum operating ambient and 110 °C maximum junction. Check local air, LED solder points, resistor bodies and the diffuser after thermal soak at the highest intended supply in the final mount. Verify junction headroom separately before continuous use.

Run `python3 analyze.py` in this folder to check the saved figures. Use `python3 analyze.py --write` to refresh this report after reviewing model changes.
