# Rev E power budget and board heating

**This is a bench prototype.** Two 3 A servo loads and two 0.5 A lights exceed the 5 A input rating even at nominal 12 V and assumed 95% efficiency. The 8 A regulator rating on each channel cannot establish the current available from the complete system. The actual servo stall current, duty cycle, wiring and plug temperatures still require measurement.

The fitted 21.3 kΩ and 2.00 kΩ dividers target 6.99 V at each feedback point. We use 7.13 V as a high-side scenario for the bench board, rounded up from 7.127 V with 60 °C resistor temperature rise. See the [divider and load-release checks](filter.md#setpoint-startup-and-supervision). This extrapolates the [TI feedback limits at 5 V in continuous conduction](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=5). It excludes transients. The 7.40 V columns evaluate a hypothetical higher setting. At a 7.40 V servo limit, a 7.40 V setpoint has no headroom for tolerance, output ripple or load release.

<!-- begin figures -->

KiCad 10.0.6, board SHA-256 `1def8fb463254791b83b4981eee8995a0944a32580da3eed56893cb88b525453`. The saved copper has 340 plated holes including vias.

### Combined loads at 30 °C

Each row applies the same DC load to both channels. On adds two 0.5 A lamps and both relay coils. The first pair of input currents compares 6.99 V nominal and 7.13 V adverse. The second pair holds the hypothetical full target at 7.40 V. Tj is the hotter converter estimate at the adverse supply and *h* = 10 W/(m²·K). Bold flags demand above 5 A or a junction estimate above 150 °C. Rows beyond a limit extend the model to reveal overload. They are unavailable as operating points.

| Each servo | Lights | Efficiency | Bench A | Adverse A | Bench Tj °C | 7.40 V A | Adverse A | 7.40 V Tj °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 1.354 | 1.476 | 87.3 | 1.434 | 1.533 | 89.6 |
| 1 A | Off | 95% | 1.283 | 1.397 | 56.7 | 1.358 | 1.451 | 57.9 |
| 1 A | On | 90% | 2.443 | 2.580 | 95.8 | 2.524 | 2.639 | 98.2 |
| 1 A | On | 95% | 2.371 | 2.499 | 65.0 | 2.447 | 2.554 | 66.3 |
| 2 A | Off | 90% | 2.743 | 3.053 | **150.5** | 2.910 | 3.178 | **155.6** |
| 2 A | Off | 95% | 2.593 | 2.879 | 88.9 | 2.751 | 2.997 | 91.5 |
| 2 A | On | 90% | 3.859 | 4.213 | **162.1** | 4.030 | 4.343 | **167.4** |
| 2 A | On | 95% | 3.707 | 4.033 | 100.1 | 3.868 | 4.155 | 103.0 |
| 2.5 A | Off | 90% | 3.464 | 3.902 | **184.0** | 3.680 | 4.069 | **190.6** |
| 2.5 A | Off | 95% | 3.273 | 3.674 | 106.5 | 3.475 | 3.829 | 110.1 |
| 2.5 A | On | 90% | 4.596 | **5.098** | **197.3** | 4.816 | **5.272** | **204.3** |
| 2.5 A | On | 95% | 4.400 | 4.860 | 119.4 | 4.607 | **5.022** | 123.3 |
| 3 A | Off | 90% | 4.206 | 4.803 | **219.0** | 4.472 | **5.016** | **227.3** |
| 3 A | Off | 95% | 3.970 | 4.512 | 125.5 | 4.219 | 4.710 | 130.2 |
| 3 A | On | 90% | **5.355** | **6.041** | **234.4** | **5.627** | **6.265** | **243.3** |
| 3 A | On | 95% | **5.113** | **5.736** | 140.3 | **5.368** | **5.943** | 145.4 |

### Where the adapter reaches 5 A

These are calculated DC load boundaries in amperes **per servo**, with total input held at 5 A. They leave no margin for a motor surge, braking, hot contacts or current-limit tolerances. Heating can rule out a load before the adapter reaches this point.

| Rail V | Source V | VIN V | Lights off, 90% | Lights off, 95% | Lights on, 90% | Lights on, 95% |
|---:|---:|---:|---:|---:|---:|---:|
| 6.99 | 12.0 | 11.0 | 3.52 A | 3.72 A | 2.77 A | 2.92 A |
| 7.13 | 11.4 | 9.9 | 3.11 A | 3.28 A | 2.45 A | 2.58 A |
| 7.40 | 12.0 | 11.0 | 3.32 A | 3.51 A | 2.61 A | 2.76 A |
| 7.40 | 11.4 | 9.9 | 2.99 A | 3.16 A | 2.36 A | 2.49 A |

### Would a 6 A supply solve the problem?

A stronger source can keep delivering current when the 5 A adapter would limit. At a given load the current still follows the voltage, cable loss and converter efficiency. At the two current limits, the assumed contact, fuse and transistor resistances give these local losses.

| Input current | J2 mated | F1 | Q1 | Total of three |
|---:|---:|---:|---:|---:|
| 5 A | 1.25 W | 0.25 W | 0.75 W | 2.25 W |
| 6 A | 1.80 W | 0.36 W | 1.08 W | 3.24 W |

The following existing load cases come close to 6 A at 11.4 V with 0.20 Ω cable loop resistance, two 3 A loads and both lights. The model holds the stated input voltage upstream of the cable even above the adapter limit. These cases illustrate heat at *h* = 10. They do not qualify a 6 A supply, the mating plug or the protection circuit.

| Rail V | Efficiency | Demand A | VIN V | Jack pad °C | F1 pad °C | Q1 pad °C |
|---:|---:|---:|---:|---:|---:|---:|
| 7.13 | 95% | 5.736 | 9.68 | **127.4** | 123.5 | 126.3 |
| 7.40 | 95% | 5.943 | 9.62 | **133.2** | 128.9 | 131.8 |
| 7.13 | 90% | 6.041 | 9.59 | **150.2** | 146.0 | 150.3 |
| 7.40 | 90% | 6.265 | 9.52 | **157.3** | 152.7 | 157.2 |

### Bench board at 7.13 V, 11.4 V input and 0.20 Ω lead resistance

These are simulated temperatures at the pads under the middle cooling assumption. Bold flags VIN below 10 V where Q1 needs additional characterization, a servo header pad above 80 °C or a jack or [ceramic bank](filter.md#capacitance-under-bias) pad above 85 °C. Contact interfaces, insulation and the inside of the plug can be hotter than the pads.

| Each servo | Lights | Efficiency | VIN | Jack W | Board heat W | J2 pad °C | J5/J6 pad °C | X5R pad °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 10.96 V | 0.11 | 2.43 | 45.9 | 48.3 | 53.6 |
| 1 A | Off | 95% | 10.98 V | 0.10 | 1.57 | 40.4 | 41.6 | 42.7 |
| 1 A | On | 90% | 10.63 V | 0.33 | 3.94 | 62.8 | 54.2 | 63.0 |
| 1 A | On | 95% | 10.65 V | 0.31 | 3.06 | 56.9 | 47.5 | 51.8 |
| 2 A | Off | 90% | 10.48 V | 0.47 | 5.02 | 72.4 | 73.5 | 82.2 |
| 2 A | Off | 95% | 10.54 V | 0.41 | 3.25 | 60.1 | 59.9 | 59.7 |
| 2 A | On | 90% | 10.14 V | 0.89 | 6.89 | **97.7** | **81.5** | **95.0** |
| 2 A | On | 95% | 10.19 V | 0.81 | 5.08 | 84.5 | 67.7 | 72.2 |
| 2.5 A | Off | 90% | 10.23 V | 0.76 | 6.63 | **91.1** | **89.6** | **99.0** |
| 2.5 A | Off | 95% | 10.30 V | 0.67 | 4.37 | 74.8 | 72.4 | 70.6 |
| 2.5 A | On | 90% | **9.87 V** | 1.30 | 8.71 | **121.4** | **98.8** | **113.9** |
| 2.5 A | On | 95% | **9.94 V** | 1.18 | 6.40 | **103.7** | **81.3** | 84.9 |
| 3 A | Off | 90% | **9.96 V** | 1.15 | 8.47 | **114.2** | **108.3** | **117.9** |
| 3 A | Off | 95% | 10.05 V | 1.02 | 5.71 | **93.3** | **87.3** | 83.2 |
| 3 A | On | 90% | **9.59 V** | 1.82 | 10.80 | **150.2** | **118.9** | **135.2** |
| 3 A | On | 95% | **9.68 V** | 1.65 | 7.95 | **127.4** | **97.4** | **99.7** |

### Cooling sensitivity at 7.40 V with both lights on

The first three temperature columns are junction estimates. The last two give the hottest mean pad at the jack and either servo header under the middle cooling assumption. The same temperature flags apply.

| Each servo | Efficiency | °C at h = 5 | °C at h = 10 | °C at h = 20 | J2 pad °C | J5/J6 pad °C |
|---:|---:|---:|---:|---:|---:|---:|
| 2 A | 90% | **209.0** | **167.4** | 144.2 | **100.9** | **83.0** |
| 2 A | 95% | 133.1 | 103.0 | 86.5 | **87.0** | 68.6 |
| 2.5 A | 90% | **257.5** | **204.3** | **174.4** | **126.2** | **100.9** |
| 2.5 A | 95% | **161.9** | 123.3 | 101.9 | **107.6** | **82.7** |

### Both servos at 3 A with the lights off

All temperatures are in °C. For the same total power, **ideal** ties the three power pads of each IC to a common temperature. **Finite** gives each pad its own thermal resistance to a common junction. **Fixed** forces a third of the heat through each pad, including the most isolated one. The other tables and all pad temperatures use the finite model. The differences between the estimates show why the actual assembly needs measurements.

| Rail | Source V | Efficiency | h | Input A | Ideal Tj | Finite Tj | Fixed Tj | Jack | Header | X5R |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6.99 V | 12.0 | 90% | 10 | 4.206 | **203.9** | **211.0** | **311.4** | **101.9** | **104.6** | **111.7** |
| 6.99 V | 12.0 | 90% | 20 | 4.206 | **177.2** | **184.3** | **283.9** | 77.8 | 77.6 | **85.4** |
| 6.99 V | 12.0 | 95% | 10 | 3.970 | 116.9 | 120.0 | **164.4** | 83.0 | **84.4** | 78.3 |
| 6.99 V | 12.0 | 95% | 20 | 3.970 | 99.6 | 102.7 | 146.6 | 66.8 | 66.8 | 61.2 |
| 7.13 V | 11.4 | 90% | 10 | 4.803 | **211.8** | **219.0** | **321.0** | **114.2** | **108.3** | **117.9** |
| 7.13 V | 11.4 | 90% | 20 | 4.803 | **182.9** | **190.1** | **291.3** | **87.7** | 79.4 | **89.4** |
| 7.13 V | 11.4 | 95% | 10 | 4.512 | 122.4 | 125.5 | **170.4** | **93.3** | **87.3** | 83.2 |
| 7.13 V | 11.4 | 95% | 20 | 4.512 | 103.3 | 106.4 | **151.0** | 75.1 | 68.1 | 64.2 |
| 7.40 V | 12.0 | 90% | 10 | 4.472 | **215.4** | **223.0** | **329.4** | **108.6** | **108.0** | **117.4** |
| 7.40 V | 12.0 | 90% | 20 | 4.472 | **187.0** | **194.5** | **300.1** | 82.8 | 79.4 | **89.3** |
| 7.40 V | 12.0 | 95% | 10 | 4.219 | 123.1 | 126.5 | **173.6** | **88.2** | **86.5** | 81.9 |
| 7.40 V | 12.0 | 95% | 20 | 4.219 | 104.6 | 107.9 | **154.7** | 70.9 | 67.8 | 63.6 |
| 7.40 V | 11.4 | 90% | 10 | **5.016** | **219.8** | **227.3** | **333.2** | **119.8** | **110.8** | **122.2** |
| 7.40 V | 11.4 | 90% | 20 | **5.016** | **189.6** | **197.0** | **302.2** | **91.9** | **80.7** | **92.3** |
| 7.40 V | 11.4 | 95% | 10 | 4.710 | 126.9 | 130.2 | **176.9** | **97.8** | **89.0** | **86.0** |
| 7.40 V | 11.4 | 95% | 20 | 4.710 | 106.9 | 110.1 | **156.5** | 78.6 | 69.0 | 66.1 |

The coefficient *h* is in W/(m²·K). At 7.40 V with the adverse supply, refining the 0.125 mm grid to 0.100 mm for 2.5 A with lights at 95% and 3 A without lights at both efficiencies changed the six junction estimates by at most 0.29 °C for ideal coupling, 0.73 °C for finite coupling and 9.81 °C for the fixed heat split. A fine mesh can still carry large errors from the heat-source and airflow assumptions.

### DC copper stress

| Main / local grid in mm | Total copper loss | Channel | Jack to regulator | Feedback to header | Header ground vs MCU | AGND vs PGND |
|---:|---:|---|---:|---:|---:|---:|
| 0.125 / 0.075 | 247.5 mW | PAN7 | 22.79 mV | 6.83 mV | 1.25 mV | 0.312 mV |
| 0.125 / 0.075 | 247.5 mW | TILT7 | 28.89 mV | 6.81 mV | 1.56 mV | 0.314 mV |
| 0.100 / 0.060 | 248.6 mW | PAN7 | 22.49 mV | 6.80 mV | 1.24 mV | 0.306 mV |
| 0.100 / 0.060 | 248.6 mW | TILT7 | 28.48 mV | 6.79 mV | 1.55 mV | 0.308 mV |
| 0.075 / 0.050 | 246.3 mW | PAN7 | 22.57 mV | 6.77 mV | 1.24 mV | 0.296 mV |
| 0.075 / 0.050 | 246.3 mW | TILT7 | 28.45 mV | 6.77 mV | 1.57 mV | 0.296 mV |

<!-- end figures -->

## What the model covers

- **Power at the barrel.** The source is 12.0 V with 0.10 Ω of cable loop resistance or 11.4 V with 0.20 Ω. Both add 50 mΩ for the mated jack, 10 mΩ for F1, 30 mΩ for Q1 and 10 mΩ for the distribution copper. These are engineering allowances. The model solves for loaded VIN with the two regulated outputs, a 30 mA reserve, both optional 0.5 A loads and two optional 360 Ω coils. It assumes the supply sustains the requested current. An actual adapter may limit or cycle. See [power entry and inrush](../entry/README.md).
- **Connector losses.** The assumed contact pair contributes 40 mΩ per servo and 40 mΩ per lamp. At 3 A this costs 120 mV and 0.36 W per servo before cable loss. [Molex 22284030](https://www.molex.com/en-us/products/part-detail/22284030) lists 4 A maximum per contact and the [series chart](https://www.molex.com/en-us/products/series-chart/42375) lists an 80 °C operating maximum. The [jack drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209051730_G-Switch-DC-005H-D020_C5155559.pdf) specifies an 85 °C maximum operating temperature. The installed female contacts and leads need separate checks. Measure the hottest contact and the rail at the servo end of the actual cable.
- **Converter losses.** Both stages have the same assumed efficiency. For each one, the loss is output power times (1/efficiency − 1). A 4.7 µH inductor receives 60 mW assumed core loss and 14 mΩ × 1.35 warm winding resistance times the squared RMS current. The ripple estimate uses 12.6 V divided by four times the minimum 3.76 µH and nominal 500 kHz. Remaining stage loss heats the IC through SW, VIN and PGND. Real IC and magnetic losses need verification.
- **Other heat sources.** J2, F1 and Q1 use the loaded input current. Each energized relay receives a 12.6 V coil allowance and 100 mΩ contacts, each lamp fuse 260 mΩ. U1 and U2 use fixed USB heat allowances of 323 and 202 mW. For C20 and C60 the model uses 38 mΩ and each capacitor’s highest RMS current in the [48 imposed ripple scenarios](../entry/transients.json), scaled with servo current relative to 3 A. These maxima can occur in separate runs. The combined heat loads deliberately mix assumptions and omit minor losses such as indicator LEDs.
- **DC copper.** The geometry stress case forces 5 A through J2 pins 1 and 2, 1.97 A into each regulator, 3 A at each servo, 0.50 A at each lamp and 30 mA per coil. These balanced current injections test paths independently of converter efficiency. The local grid applies to SW1, SW2, PAN7 and TILT7 to resolve narrow diagonals. The main grid covers all other nets. The [sheet solver](../../sim/power/copper.py) uses 2.03 × 10⁻⁸ Ω·m, 30 µm effective outer copper, 15.2 µm inner copper and 18 µm plated walls. Voltage differences omit the components, connectors and cables. Heating uses fine-grid loss scaled with current squared and placed at the conducting endpoints. For shared VIN and ground the largest of the relative servo, input and converter currents sets the scale.
- **Temperature.** The [thermal mesh](../../sim/thermal/thermal.py) uses saved four-layer fills, plated holes and cutouts. Effective heat removal applies to both faces at 30 °C ambient. No heat sink or chassis conduction is credited. The model records the hottest mean pad on each of the 16 [X5R capacitors](filter.md#capacitance-under-bias). Keep every capacitor body within its 85 °C operating limit. Local ripple heating inside those parts, package interiors, wire cooling, motor transients, temperature feedback and local airflow remain unmodeled. A numerically converged result cannot qualify hardware.

## Sensitivity to the package heat path

The junction of each converter transfers heat to three power pads, SW 6, VIN 8 and PGND 9. Those pads see different copper areas. Current in the two regulators and their neighbors heats the same board. The solver computes how shifting a watt from one pad to another changes all six temperatures. It uses that response to share the heat between pads while conserving each device’s total loss.

1. **Finite coupling** represents a junction connected to each pad through 52.8 °C/W. The three branches in parallel give [TI’s 17.6 °C/W RθJB](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=5) when the pads are at the same temperature. Each branch carries the junction-to-pad temperature difference divided by 52.8 °C/W. This is an illustrative network. TI does not supply the individual branch values.
2. **Ideal coupling** forces the three mean pad temperatures to be equal. This optimistic heat spreader case adds TI’s 17.2 °C/W ΨJB times chip dissipation to the common pad temperature. It represents an ideal limit for heat redistribution in this model.
3. **Fixed heat split** applies a third of the heat to each pin with no coupling through the package. It adds the same ΨJB term to the hottest mean power pad. A narrow switch node can be much hotter in this case. It tests sensitivity to a poor heat path.

Both TI metrics depend on the test conditions. These models do not describe the internal package construction or establish guaranteed temperature bounds. Figures beyond the operating range indicate a failed scenario. The calculation keeps applying the imposed losses beyond the limit and ignores shutdown. The [JSON results](thermal.json) preserve the individual pad contributions and the three estimates per converter for every load.

## Repeat

From this directory with uv and KiCad’s Python bindings available, run the commands below. Set `KICAD_PYTHON` for another KiCad interpreter and `THERMAL_JOBS=1` to reduce peak memory. Omit `--write` to check the saved report without changing it.

```sh
uv run screen.py
python3 audit.py --write
python3 audit.py
```

The [DC results](copper.json) and [heat results](thermal.json) include all test cases. The [audit](audit.py) compares input hashes and part numbers, checks DC balance, recomputes the heat budget and checks mesh sensitivity. The solver verifies the residual and heat balance of every field after combining independent heat-source solutions. Warnings remain visible when these checks pass.
