# Light, current and cooling estimates

At 12 V the bare ring draws about **0.31 A (3.7 W)** in the typical model. Estimated output is **364 lm** before a diffuser. The highest intact load modelled draws **0.472 A**, just **28 mA** below 0.5 A. Verify the actual current, brightness and temperatures before using the camera board’s 0.5 A output. The robot's shared 5 A supply must also have room for the light.

## Electrical model

Wire the 5 identical boards in parallel at 12 V. Each board has 5 parallel branches, giving 25 across the ring. Each branch has three [Honglitronic HR6 LEDs](https://jlcpcb.com/partdetail/C516132) and one [300 Ω resistor](https://jlcpcb.com/partdetail/18575-1206W4F3000T5E/C17887). The solver interpolates the [typical curves on page 5](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=5) and solves `Vring = 3 × Vf(I) + I × R`. Supply voltages refer to the pads on each segment. Cable, relay and upstream voltage drops may dim it further.

| Case | V at ring | mA per branch | mA per board | W per board | A total | W total | mW per resistor |
|---|---:|---:|---:|---:|---:|---:|---:|
| Low supply, high Vf | 11.4 | 6.51 | 32.6 | 0.371 | 0.163 | 1.86 | 12.9 |
| Typical | 11.4 | 10.64 | 53.2 | 0.606 | 0.266 | 3.03 | 33.9 |
| Typical | 12 | 12.45 | 62.3 | 0.747 | 0.311 | 3.74 | 46.5 |
| Typical | 12.6 | 14.27 | 71.4 | 0.899 | 0.357 | 4.50 | 61.1 |
| Warm | 12 | 13.75 | 68.7 | 0.825 | 0.344 | 4.12 | 55.8 |
| High supply, low hot Vf | 12.6 | 18.89 | 94.5 | 1.190 | 0.472 | 5.95 | 105.3 |

At 60 mA, Vf is 2.8–3.4 V with ±0.1 V measurement allowance. Shifting the typical curve by −0.35 V or +0.45 V extrapolates this spread to lower currents. The warm stress adds an assumed −2 mV/K over 60 K. The combined low hot shift is -0.47 V. The [resistor sheet](https://datasheet.lcsc.com/datasheet/pdf/0a975aaa49b7c97f38a963127be4a823.pdf?productCode=C17887) gives 1% tolerance and ±100 ppm/K. The two extremes include 60 K of drift. All branches take the same extreme together.

These are sensitivity cases. Low-current Vf has no specified minimum. At 12.6 V with 295.2 Ω, all branches at 20.00 mA would reach the output limit if each LED dropped **2.23 V**. Check actual hot current and reserve margin. There is no reverse-polarity protection.

### Faults on a single branch

The remaining 24 branches use the high-supply, low hot Vf case.

| Fault | A total | mW in affected resistor |
|---|---:|---:|
| One LED open | 0.453 | 0 |
| One LED shorted | 0.480 | 206 |
| Two LEDs shorted | 0.488 | 349 |
| Three LEDs shorted | 0.496 | 538 |

The 1206 resistor is rated 250 mW through 70 °C with derating above that. A branch can overheat even when total current stays below 0.5 A. A shorted resistor defeats its branch current limit. Use a protected source, inspect for bridges and test with current limiting before relay operation.

## Bare ring on a flat target

The [LED sheet](https://datasheet.lcsc.com/datasheet/pdf/7c7c6a350d25154a970cc54c902be65b.pdf?productCode=C516132#page=3) gives 120° full width at half intensity, nominal 4000 K (3800–4250 K), minimum Ra 95 and typical 22 lm **at 60 mA**. At 12.5 mA the estimated relative intensity is 0.22. Flux assumes the angular distribution stays the same. Check colour and camera exposure at the actual current. The supplier sheet is marked under development.

Each of the 75 LEDs is a forward-facing Lambertian point source on a 90 mm radius. Each board spans 71.52° of a 72° sector. The 15 light centres run from 3.25° to 68.75° relative to the first seam. The chord spacing is 7.35 mm within each board and 10.20 mm across each seam. This assumes ideal assembly with 0.75 mm between boards at the LED radius.

For parallel planes each contributes `E = (lumens per LED / π) × z² / d⁴`, where z is the axial gap and d the full source-to-point distance in metres. No reflections, lens shadows or ambient light are included.

| Distance from LEDs | Centre lux | Lux 50 mm off centre |
|---|---:|---:|
| 15 cm | 2783 | 2669 |
| 30 cm | 1083 | 1042 |
| 50 cm | 435 | 427 |

**Use the 3 mm spacers for the bare setup.** The [alignment hoop](diffuser) extends to 84 mm radius. Its far face sits 5.3 mm above the nominal LED surface. At 15 cm, straight rays from the emitter centres to any point within 50 mm of the axis clear the hoop by at least 1.1 mm. Using the 12 mm spacers without the diffuser would put the centre ray 2.6 mm inside the hoop’s outer edge there. This simple geometry ignores the finite LED size, registration notches and build tolerances.

## Diffuser spacing

Compare illumination on the **inside face** of a flat 150–190 mm annular diffuser. Both midpoint values compare illumination at 90 mm radius to the point over the middle LED on a segment. The interior point lies halfway to the next LED. The seam point lies halfway between the nearest LEDs on two boards. The last two columns integrate direct light striking the entire annulus and just the area under the hoop opening. Light outside the annulus can escape around its edges. These are incident fractions. Delivered light depends on plastic transmission, scattering and shadowing by the hoop and hardware.

| Gap from emitting surface | Interior midpoint | Seam midpoint | Flux at radii 75–95 mm | Flux at radii 84–95 mm |
|---|---:|---:|---:|---:|
| 4 mm | 55.6% | 27.9% | 87.0% | 80.6% |
| 6 mm | 86.5% | 55.7% | 77.8% | 67.3% |
| 8 mm | 96.7% | 71.6% | 69.8% | 56.4% |
| 10 mm | 99.3% | 79.5% | 63.1% | 48.1% |
| 11.3 mm | 99.7% | 82.5% | 59.3% | 43.7% |
| 12 mm | 99.8% | 83.8% | 57.4% | 41.6% |
| 15 mm | 100.0% | 87.5% | 50.3% | 34.4% |
| 20 mm | 100.0% | 91.0% | 41.4% | 26.6% |

Start bare for maximum output. If dots or multiple reflections interfere with the image, the 12 mm spacers put the diffuser about 11.3 mm above the emitters. Expect darker seams. A larger gap smooths them at the expense of more spill. A wider outer lip or reflective sidewall can recover some spill. Compare a thin white ABS sample and opal plastic at fixed camera exposure and white balance. Check for layer stripes, colour shift and heat build-up.

## Thermal sensitivity at 30 °C

The five 1.6 mm FR-4 boards together have 106.1 cm² per face after seam gaps and before drilled holes. Treat all electrical power as heat, with no heat sink or cooling through wires. A uniform-temperature sheet gives `T = 30 °C + watts / (exposed faces × area × h)`, where h is an assumed effective surface coefficient including convection and radiation.

| Exposed faces | h in W/(m²·K) | Typical 3.74 W | High 5.95 W |
|---|---:|---:|---:|
| 2 | 15 | 42 °C | 49 °C |
| 2 | 10 | 48 °C | 58 °C |
| 2 | 5 | 65 °C | 86 °C |
| 1 | 5 | 100 °C | 142 °C |

The one-face case illustrates restricted cooling. Treat extreme values as failed scenarios. Uniform heat spreading misses [local hot spots](thermal.md) and this calculation cannot establish LED junction temperature. The LED sheet lists 85 °C maximum operating ambient and 110 °C maximum junction. Check local air, LED solder points, resistor bodies and the diffuser after thermal soak at the highest intended supply in the final mount. Verify junction headroom separately before continuous use.

Run `python3 analyze.py` in this folder to check the saved figures. Use `python3 analyze.py --write` to refresh this report after reviewing model changes.
