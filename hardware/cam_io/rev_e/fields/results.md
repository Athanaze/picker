# Rev E5 USB field results

KiCad 10.0.6 extracted `cam_io.kicad_pcb` with SHA-256 `b95e8f384da63d76f0a09ac0fcd65d85bb20923739c303849c8a2b431844280e`. Saved zone fills used.

The longest parallel F.Cu overlap runs **4.000 mm** from (116.500, 136.050) to (116.500, 132.050) mm. D+ / D− widths are 0.235 / 0.235 mm with a 0.165 mm edge gap. In1.Cu ground underlies 100.00% of the plan area of the front USB tracks, including branches.

All four USB data contacts route to U1 on F.Cu. There are no signal vias or rear data tracks. The 12 front contact lands and four grounded shell feet follow the C5187472 pin order.

**89.4 Ω mean on the longest overlap** across 7 regular sections of 9 attempted. The representative section at 0.800 mm gives 88.94 Ω on the fine mesh, 5.72 ps/mm and an estimated 22.9 ps one-way delay over this overlap if it were uniform. See [method and limits](README.md).

![Differential potential and impedance along the pair](section.png)

## Parallel overlaps longer than 0.5 mm

The solver skips stations crossing a pad or a tee. Shorter necks can have different local impedances. Isolated pads and other nets are treated as grounded for the nominal estimates. These 2-D estimates do not resolve transitions, connector launches or ESD package parasitics.

| Length (mm) | Origin (mm) | Width D+/D− (mm) | Gap (mm) | Regular stations | Zdiff (Ω) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 4.000 | (116.500, 136.050) | 0.235/0.235 | 0.165 | 7/9 | 87.9–92.1 |
| 3.600 | (116.500, 132.000) | 0.270/0.270 | 0.230 | 9/9 | 90.0 |
| 3.263 | (116.500, 128.333) | 0.270/0.270 | 0.365 | 5/9 | 97.0–101.8 |
| 1.638 | (116.500, 125.070) | 0.180/0.270 | 0.410 | 0/9 | Junction |
| 0.830 | (117.000, 138.490) | 0.180/0.180 | 0.320 | 0/9 | Junction |

## Plug orientation and route lengths

The shorting traces between duplicate receptacle contacts measure **2.971 mm from A6 to B6** and **2.971 mm from A7 to B7**. Both are within the [3.5 mm guidance](README.md#plug-orientation-and-timing).

Lengths follow the shortest track centre lines from each J1 pad centre to the U1 pad centre. The delay per millimetre from the representative section gives only a scale for skew.

| J1 to U1 | Net | Length on F.Cu (mm) |
| --- | --- | ---: |
| A6 to pin 3 | D+ | 16.668 |
| A7 to pin 2 | D− | 14.568 |
| B6 to pin 3 | D+ | 13.696 |
| B7 to pin 2 | D− | 13.696 |

| J1 contacts | D+ (mm) | D− (mm) | Absolute difference (mm) | Estimated skew (ps) |
| --- | ---: | ---: | ---: | ---: |
| A6 / A7 | 16.668 | 14.568 | 2.100 | 12.0 |
| B6 / B7 | 13.696 | 13.696 | 0.000 | 0.0 |

One 12 Mbit/s bit lasts 83.33 ns. The larger skew estimate, 12.0 ps, is 0.014% of that time. This comparison gives scale only. Edge speed, reflections, solder joints and actual cable propagation require separate checks.

The PCB pad-net check found independent 5.1 kΩ CC resistors, both plug orientations wired to the expected U1 and D1 pins, and SW1 connecting 3.3 V through R3 (4.7 kΩ) to PC17/D+. This verifies assignments and marked values. Check startup and the ROM loader on hardware.

## Longest parallel run

| Station (mm) | Zdiff (Ω) | Cdiff (pF/m) | Mutual (pF/m) | Coupling | Self-C imbalance |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.400 | 88.46 | 64.63 | 18.83 | 0.171 | 0.00% |
| 0.800 | 88.46 | 64.63 | 18.83 | 0.171 | 0.00% |
| 1.200 | 92.13 | 62.50 | 19.19 | 0.181 | 0.00% |
| 1.600 | 87.90 | 65.01 | 18.80 | 0.169 | 0.00% |
| 2.000 | 90.84 | 63.20 | 19.04 | 0.177 | 2.87% |
| 2.400 | 87.90 | 65.01 | 18.80 | 0.169 | 0.00% |
| 2.800 | 90.27 | 63.56 | 19.00 | 0.176 | 4.23% |

## Copper at the representative section

Coordinates are transverse distances from the pair midpoint, negative toward D+. Only intervals within the nominal ±6 mm boundary are shown.

| Layer | Net | Left (mm) | Right (mm) |
| --- | --- | ---: | ---: |
| F.Cu | GND | -6.0000 | -0.4880 |
| F.Cu | USB_DP | -0.3175 | -0.0825 |
| F.Cu | USB_DM | 0.0825 | 0.3175 |
| F.Cu | GND | 0.4880 | 6.0000 |
| In1.Cu | GND | -6.0000 | 6.0000 |

## Numerical checks

Parallel-plate relative error 7.1e-15. The vacuum coplanar strip benchmark gives 203.39 Ω against 204.74 Ω analytically (0.66% deviation). Refining 10 → 5 µm on the PCB section changes impedance by 0.55%.

| Edge step (µm) | Nodes | Zdiff (Ω) | Effective Dk |
| ---: | ---: | ---: | ---: |
| 20 | 12,500 | 87.677 | 2.9375 |
| 10 | 19,803 | 88.460 | 2.9374 |
| 5 | 31,464 | 88.944 | 2.9399 |

## Sensitivities on the 10 µm mesh

| Case | Zdiff (Ω) | Δ from nominal (Ω) |
| --- | ---: | ---: |
| Nominal | 88.46 | +0.00 |
| Prepreg Dk 4.1 | 90.64 | +2.18 |
| Prepreg Dk 4.8 | 85.78 | -2.68 |
| Prepreg 189.4 µm | 86.42 | -2.04 |
| Prepreg 231.4 µm | 90.06 | +1.60 |
| Cu 30 µm | 89.61 | +1.15 |
| Cu 40.64 µm, mask 15.24/30.48 µm | 86.99 | -1.47 |
| Mask 5/20 µm | 90.33 | +1.87 |
| Mask 15/40 µm | 86.79 | -1.67 |
| Signal width −30 µm | 97.37 | +8.91 |
| Signal width +30 µm | 79.92 | -8.54 |
| Other nets removed | 88.46 | +0.00 |
| Outer boundary at 9 mm | 88.46 | -0.01 |
| All top returns removed | 92.13 | +3.67 |
