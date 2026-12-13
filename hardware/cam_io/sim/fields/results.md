# USB field results

KiCad 10.0.6 extracted `cam_io.kicad_pcb` with SHA-256 `584850babe2379a498d3e5e6fdbee8a8f7bfbd8a363bbc8eadd21deb3ccf0696`. Saved zone fills used.

The longest parallel F.Cu overlap runs **4.000 mm** from (116.500, 132.950) to (116.500, 128.950) mm. D+ / D− widths are 0.270 / 0.270 mm with a 0.230 mm edge gap. In1.Cu ground underlies 95.92% of the plan area of the front USB tracks, including branches.

Uncovered trace area 0.3323 mm² lies inside the box (115.640, 139.584) to (118.506, 141.226) mm.

**90.0 Ω mean on the longest overlap** across 9 regular sections of 9 attempted. The representative section at 2.000 mm gives 90.45 Ω on the fine mesh, 5.75 ps/mm and an estimated 23.0 ps one-way delay over this overlap if it were uniform. See [method and limits](README.md).

![Differential potential and impedance along the pair](section.png)

## Parallel overlaps longer than 0.5 mm

The solver skips stations crossing a pad or a tee. Shorter necks can have different local impedances. Isolated pads and other nets are treated as grounded for the nominal estimates. These 2-D estimates do not resolve transitions, connector launches or ESD package parasitics.

| Length (mm) | Origin (mm) | Width D+/D− (mm) | Gap (mm) | Regular stations | Zdiff (Ω) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 4.000 | (116.500, 132.950) | 0.270/0.270 | 0.230 | 9/9 | 90.0 |
| 3.500 | (116.500, 136.550) | 0.245/0.245 | 0.155 | 7/9 | 85.1–89.3 |
| 1.237 | (116.562, 128.762) | 0.215/0.215 | 0.315 | 9/9 | 104.3–106.9 |
| 0.850 | (117.500, 127.700) | 0.215/0.215 | 0.285 | 1/9 | 107.6 |
| 0.715 | (116.500, 139.680) | 0.180/0.180 | 0.320 | 0/9 | Junction |
| 0.636 | (116.465, 140.945) | 0.180/0.180 | 0.626 | 0/9 | Junction |
| 0.635 | (116.500, 141.935) | 0.180/0.180 | 0.320 | 0/9 | Junction |

Trace centre-line lengths from individual Type-C pad centres to U1 include the local connections between the redundant connector contacts. The D− link between B7 and A7 crosses behind D+ on the back layer. B7 includes two via barrels at full board thickness. Applying the longest-run delay per mm throughout gives only a scale estimate for skew.

| J1 contacts | D+ (mm) | D− (mm) | Absolute difference (mm) | Estimated skew (ps) |
| --- | ---: | ---: | ---: | ---: |
| A6 / A7 | 18.407 | 12.778 | 5.630 | 32.4 |
| B6 / B7 | 17.780 | 20.115 | 2.335 | 13.4 |

The skew estimate uses the straight-section delay for all segments. Via transitions, solder joints, cable and connector propagation need measurement.

## Longest parallel run

| Station (mm) | Zdiff (Ω) | Cdiff (pF/m) | Mutual (pF/m) | Coupling | Self-C imbalance |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.400 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 0.800 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 1.200 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 1.600 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 2.000 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 2.400 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 2.800 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 3.200 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |
| 3.600 | 90.04 | 63.88 | 12.95 | 0.113 | 0.00% |

## Copper at the representative section

Coordinates are transverse distances from the pair midpoint, negative toward D+. Only intervals within the nominal ±6 mm boundary are shown.

| Layer | Net | Left (mm) | Right (mm) |
| --- | --- | ---: | ---: |
| F.Cu | GND | -6.0000 | -3.7055 |
| F.Cu | +3V3 | -3.5350 | -3.2650 |
| F.Cu | GND | -3.0945 | -0.5555 |
| F.Cu | USB_DP | -0.3850 | -0.1150 |
| F.Cu | USB_DM | 0.1150 | 0.3850 |
| F.Cu | GND | 0.5555 | 6.0000 |
| In1.Cu | GND | -6.0000 | 6.0000 |

## Numerical checks

Parallel-plate relative error 7.1e-15. The vacuum coplanar strip benchmark gives 203.39 Ω against 204.74 Ω analytically (0.66% deviation). Refining 10 → 5 µm on the PCB section changes impedance by 0.45%.

| Edge step (µm) | Nodes | Zdiff (Ω) | Effective Dk |
| ---: | ---: | ---: | ---: |
| 20 | 17,500 | 89.348 | 2.9732 |
| 10 | 29,151 | 90.040 | 2.9731 |
| 5 | 46,968 | 90.450 | 2.9752 |

## Sensitivities on the 10 µm mesh

| Case | Zdiff (Ω) | Δ from nominal (Ω) |
| --- | ---: | ---: |
| Nominal | 90.04 | +0.00 |
| Prepreg Dk 4.1 | 92.36 | +2.32 |
| Prepreg Dk 4.8 | 87.20 | -2.84 |
| Prepreg 189.4 µm | 87.32 | -2.72 |
| Prepreg 231.4 µm | 92.24 | +2.20 |
| Cu 30 µm | 91.03 | +0.99 |
| Cu 40.64 µm, mask 15.24/30.48 µm | 88.77 | -1.27 |
| Mask 5/20 µm | 91.63 | +1.59 |
| Mask 15/40 µm | 88.61 | -1.43 |
| Signal width −30 µm | 97.31 | +7.27 |
| Signal width +30 µm | 83.23 | -6.81 |
| Other nets removed | 90.04 | +0.00 |
| Outer boundary at 9 mm | 90.04 | -0.00 |
| All top returns removed | 94.07 | +4.03 |
