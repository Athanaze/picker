# USB field results

KiCad 10.0.6 extracted `cam_io.kicad_pcb` with SHA-256 `45b6a153360c091403a8d47472ad445d16f79c9355aa3a8da27ef60b2bcf0067`. Saved zone fills used.

The longest parallel F.Cu overlap runs **4.000 mm** from (116.500, 132.950) to (116.500, 128.950) mm. D+ / D− widths are 0.320 / 0.320 mm with a 0.180 mm edge gap. B.Cu ground underlies 87.25% of the plan area of the front USB tracks, including branches.

Uncovered trace area 1.0801 mm² lies inside the box (115.640, 126.750) to (118.562, 142.025) mm.

**91.5 Ω mean on the longest overlap** across 9 regular sections of 9 attempted. The representative section at 2.000 mm gives 91.92 Ω on the fine mesh, 5.64 ps/mm and an estimated 22.5 ps one-way delay over this overlap if it were uniform. See [method and limits](README.md).

![Differential potential and impedance along the pair](section.png)

## Parallel overlaps longer than 0.5 mm

The solver skips stations crossing a pad or a tee. Shorter necks can have different local impedances. Isolated pads and other nets are treated as grounded for the nominal estimates. These 2-D estimates do not resolve transitions, connector launches or ESD package parasitics.

| Length (mm) | Origin (mm) | Width D+/D− (mm) | Gap (mm) | Regular stations | Zdiff (Ω) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 4.000 | (116.500, 132.950) | 0.320/0.320 | 0.180 | 9/9 | 91.5 |
| 3.500 | (116.500, 136.550) | 0.240/0.240 | 0.160 | 7/9 | 94.0–106.3 |
| 1.237 | (116.562, 128.762) | 0.200/0.200 | 0.330 | 9/9 | 122.5–131.0 |
| 0.850 | (117.500, 127.700) | 0.200/0.200 | 0.300 | 1/9 | 137.1 |
| 0.715 | (116.500, 139.680) | 0.180/0.180 | 0.320 | 0/9 | Junction |
| 0.636 | (116.465, 140.945) | 0.180/0.180 | 0.626 | 0/9 | Junction |
| 0.635 | (116.500, 141.935) | 0.180/0.180 | 0.320 | 0/9 | Junction |

Trace centre-line lengths from individual Type-C pad centres to U1 include the local connections between the redundant connector contacts. The D− link between B7 and A7 crosses behind D+ on the back layer. B7 includes two via barrels at full board thickness. Applying the longest-run delay per mm throughout gives only a scale estimate for skew.

| J1 contacts | D+ (mm) | D− (mm) | Absolute difference (mm) | Estimated skew (ps) |
| --- | ---: | ---: | ---: | ---: |
| A6 / A7 | 18.407 | 12.778 | 5.630 | 31.7 |
| B6 / B7 | 17.780 | 20.102 | 2.322 | 13.1 |

The skew estimate uses the straight-section delay for all segments. Via transitions, solder joints, cable and connector propagation need measurement.

## Longest parallel run

| Station (mm) | Zdiff (Ω) | Cdiff (pF/m) | Mutual (pF/m) | Coupling | Self-C imbalance |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.400 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 0.800 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 1.200 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 1.600 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 2.000 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 2.400 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 2.800 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 3.200 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |
| 3.600 | 91.46 | 61.61 | 32.46 | 0.358 | 0.00% |

## Copper at the representative section

Coordinates are transverse distances from the pair midpoint, negative toward D+. Only intervals within the nominal ±6 mm boundary are shown.

| Layer | Net | Left (mm) | Right (mm) |
| --- | --- | ---: | ---: |
| B.Cu | GND | -6.0000 | 6.0000 |
| F.Cu | GND | -6.0000 | -3.7055 |
| F.Cu | +3V3 | -3.5350 | -3.2650 |
| F.Cu | GND | -3.0945 | -0.5805 |
| F.Cu | USB_DP | -0.4100 | -0.0900 |
| F.Cu | USB_DM | 0.0900 | 0.4100 |
| F.Cu | GND | 0.5805 | 6.0000 |

## Numerical checks

Parallel-plate relative error 7.1e-15. The vacuum coplanar strip benchmark gives 203.39 Ω against 204.74 Ω analytically (0.66% deviation). Refining 10 → 5 µm on the PCB section changes impedance by 0.50%.

| Edge step (µm) | Nodes | Zdiff (Ω) | Effective Dk |
| ---: | ---: | ---: | ---: |
| 20 | 20,886 | 90.557 | 2.8564 |
| 10 | 34,894 | 91.462 | 2.8540 |
| 5 | 55,980 | 91.922 | 2.8559 |

## Sensitivities on the 10 µm mesh

| Case | Zdiff (Ω) | Δ from nominal (Ω) |
| --- | ---: | ---: |
| Nominal | 91.46 | +0.00 |
| FR-4 Dk 4.1 | 94.38 | +2.92 |
| FR-4 Dk 4.8 | 89.44 | -2.02 |
| Finished 1.44 mm | 91.43 | -0.04 |
| Finished 1.76 mm | 91.44 | -0.02 |
| Cu 30 µm | 92.60 | +1.14 |
| Cu 40.64 µm, mask 15.24/30.48 µm | 90.00 | -1.46 |
| Mask 5/20 µm | 93.34 | +1.88 |
| Mask 15/40 µm | 89.76 | -1.70 |
| Signal width −30 µm | 99.19 | +7.72 |
| Signal width +30 µm | 83.81 | -7.65 |
| Other nets removed | 91.46 | +0.00 |
| Outer boundary at 9 mm | 91.46 | -0.00 |
| All top returns removed | 104.15 | +12.69 |
