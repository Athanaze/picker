# Rev E2 power budget and board heating

**This is a bench prototype.** Two 3 A servo loads and two 0.5 A lights exceed the 5 A input rating even at nominal 12 V and assumed 95% efficiency. The 8 A regulator rating on each channel cannot establish the current available from the complete system. The actual servo stall current, duty cycle, wiring and plug temperatures still require measurement.

The fitted 21.3 kΩ and 2.00 kΩ dividers target 6.99 V at each feedback point. We use 7.13 V as a high-side scenario for the bench board, rounded up from 7.127 V with 60 °C resistor temperature rise. See the [divider and load-release checks](filter.md#setpoint-startup-and-supervision). This extrapolates the [TI feedback limits at 5 V in continuous conduction](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=5). It excludes transients. The 7.40 V columns evaluate a hypothetical higher setting. At a 7.40 V servo limit, a 7.40 V setpoint has no headroom for tolerance, output ripple or load release.

<!-- begin figures -->

KiCad 10.0.6, board SHA-256 `7ed3d1407fa80a229d4e69ff9b28100bc6134f9e86f48fbcef5f67bffa08fb36`. The saved copper has 341 plated holes including vias.

### Combined loads at 30 °C

Each row applies the same DC load to both channels. On adds two 0.5 A lamps and both relay coils. The first pair of input currents compares 6.99 V nominal and 7.13 V adverse. The second pair holds the hypothetical full target at 7.40 V. Tj is the hotter converter estimate at the adverse supply and *h* = 10 W/(m²·K). Bold flags demand above 5 A or a junction estimate above 150 °C. Rows beyond a limit extend the model to reveal overload. They are unavailable as operating points.

| Each servo | Lights | Efficiency | Bench A | Adverse A | Bench Tj °C | 7.40 V A | Adverse A | 7.40 V Tj °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 1.356 | 1.478 | 87.8 | 1.435 | 1.535 | 90.1 |
| 1 A | Off | 95% | 1.284 | 1.398 | 57.0 | 1.360 | 1.452 | 58.2 |
| 1 A | On | 90% | 2.446 | 2.583 | 96.6 | 2.527 | 2.642 | 99.1 |
| 1 A | On | 95% | 2.373 | 2.501 | 65.7 | 2.450 | 2.557 | 67.0 |
| 2 A | Off | 90% | 2.748 | 3.060 | **152.0** | 2.917 | 3.187 | **157.1** |
| 2 A | Off | 95% | 2.598 | 2.886 | 90.0 | 2.757 | 3.005 | 92.7 |
| 2 A | On | 90% | 3.867 | 4.224 | **164.3** | 4.039 | 4.356 | **169.8** |
| 2 A | On | 95% | 3.714 | 4.043 | 101.9 | 3.876 | 4.166 | 104.9 |
| 2.5 A | Off | 90% | 3.473 | 3.916 | **186.2** | 3.690 | 4.083 | **193.0** |
| 2.5 A | Off | 95% | 3.281 | 3.686 | 108.2 | 3.484 | 3.842 | 112.0 |
| 2.5 A | On | 90% | 4.608 | **5.117** | **200.6** | 4.830 | **5.292** | **207.8** |
| 2.5 A | On | 95% | 4.411 | 4.876 | 122.1 | 4.619 | **5.040** | 126.2 |
| 3 A | Off | 90% | 4.220 | 4.825 | **222.2** | 4.488 | **5.040** | **230.8** |
| 3 A | Off | 95% | 3.982 | 4.531 | 128.0 | 4.233 | 4.730 | 132.9 |
| 3 A | On | 90% | **5.373** | **6.071** | **239.0** | **5.647** | **6.297** | **248.2** |
| 3 A | On | 95% | **5.129** | **5.762** | 144.1 | **5.386** | **5.972** | 149.5 |

### Where the adapter reaches 5 A

These are calculated DC load boundaries in amperes **per servo**, with total input held at 5 A. They leave no margin for a motor surge, braking, hot contacts or current-limit tolerances. Heating can rule out a load before the adapter reaches this point.

| Rail V | Source V | VIN V | Lights off, 90% | Lights off, 95% | Lights on, 90% | Lights on, 95% |
|---:|---:|---:|---:|---:|---:|---:|
| 6.99 | 12.0 | 11.0 | 3.51 A | 3.70 A | 2.76 A | 2.91 A |
| 7.13 | 11.4 | 9.9 | 3.09 A | 3.26 A | 2.44 A | 2.57 A |
| 7.40 | 12.0 | 11.0 | 3.31 A | 3.50 A | 2.61 A | 2.75 A |
| 7.40 | 11.4 | 9.9 | 2.98 A | 3.15 A | 2.35 A | 2.48 A |

### Would a 6 A supply solve the problem?

A stronger source can keep delivering current when the 5 A adapter would limit. At a given load the current still follows the voltage, cable loss and converter efficiency. At the two current limits, the assumed contact, fuse and transistor resistances give these local losses.

| Input current | J2 mated | F1 | Q1 | Total of three |
|---:|---:|---:|---:|---:|
| 5 A | 1.25 W | 0.45 W | 0.75 W | 2.45 W |
| 6 A | 1.80 W | 0.65 W | 1.08 W | 3.53 W |

The following existing load cases come close to 6 A at 11.4 V with 0.20 Ω cable loop resistance, two 3 A loads and both lights. The model holds the stated input voltage upstream of the cable even above the adapter limit. These cases illustrate heat at *h* = 10. They do not qualify a 6 A supply, the mating plug or the protection circuit.

| Rail V | Efficiency | Demand A | VIN V | Jack pad °C | F1 pad °C | Q1 pad °C |
|---:|---:|---:|---:|---:|---:|---:|
| 7.13 | 95% | 5.762 | 9.63 | **121.2** | 112.1 | 130.4 |
| 7.40 | 95% | 5.972 | 9.56 | **126.6** | 116.7 | 136.3 |
| 7.13 | 90% | 6.071 | 9.53 | **143.3** | 137.8 | 155.3 |
| 7.40 | 90% | 6.297 | 9.46 | **149.9** | 143.6 | 162.6 |

### Bench board at 7.13 V, 11.4 V input and 0.20 Ω lead resistance

These are simulated temperatures at the pads under the middle cooling assumption. Bold flags VIN below 10 V where Q1 needs additional characterization, a servo header pad above 80 °C or a jack or [ceramic bank](filter.md#capacitance-under-bias) pad above 85 °C. Contact interfaces, insulation and the inside of the plug can be hotter than the pads.

| Each servo | Lights | Efficiency | VIN | Jack W | F1 W | F1 pad °C | Board heat W | J2 pad °C | J5/J6 pad °C | X5R pad °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 10.94 V | 0.11 | 0.04 | 47.7 | 2.45 | 45.4 | 48.5 | 54.3 |
| 1 A | Off | 95% | 10.97 V | 0.10 | 0.04 | 40.7 | 1.59 | 40.0 | 41.8 | 43.1 |
| 1 A | On | 90% | 10.60 V | 0.33 | 0.12 | 60.8 | 4.00 | 61.2 | 54.7 | 64.1 |
| 1 A | On | 95% | 10.63 V | 0.31 | 0.11 | 53.5 | 3.12 | 55.4 | 47.9 | 52.8 |
| 2 A | Off | 90% | 10.46 V | 0.47 | 0.17 | 73.3 | 5.11 | 70.5 | 74.3 | 84.1 |
| 2 A | Off | 95% | 10.51 V | 0.42 | 0.15 | 58.4 | 3.33 | 58.5 | 60.6 | 61.1 |
| 2 A | On | 90% | 10.10 V | 0.89 | 0.32 | 92.5 | 7.06 | **94.0** | **82.8** | **98.0** |
| 2 A | On | 95% | 10.15 V | 0.82 | 0.29 | 76.9 | 5.24 | 81.1 | 68.8 | 74.5 |
| 2.5 A | Off | 90% | 10.19 V | 0.77 | 0.28 | 90.2 | 6.77 | **88.1** | **90.9** | **101.9** |
| 2.5 A | Off | 95% | 10.26 V | 0.68 | 0.24 | 70.9 | 4.50 | 72.3 | 73.5 | 72.7 |
| 2.5 A | On | 90% | **9.82 V** | 1.31 | 0.47 | 113.1 | 8.96 | **116.2** | **100.8** | **118.1** |
| 2.5 A | On | 95% | **9.90 V** | 1.19 | 0.43 | 92.8 | 6.62 | **99.1** | **83.0** | **88.3** |
| 3 A | Off | 90% | **9.91 V** | 1.16 | 0.42 | 110.6 | 8.70 | **109.9** | **110.2** | **122.0** |
| 3 A | Off | 95% | 10.00 V | 1.03 | 0.37 | 86.4 | 5.90 | **89.6** | **88.9** | **86.3** |
| 3 A | On | 90% | **9.53 V** | 1.84 | 0.66 | 137.8 | 11.16 | **143.3** | **121.7** | **141.0** |
| 3 A | On | 95% | **9.63 V** | 1.66 | 0.60 | 112.1 | 8.27 | **121.2** | **99.8** | **104.4** |

F1 uses 18 mΩ warm in this screen. Measure the [fuse](../entry/README.md#input-fuse) and the air around it separately. A pad temperature cannot be used as the ambient correction.

### Cooling sensitivity at 7.40 V with both lights on

The first three temperature columns are junction estimates. The last two give the hottest mean pad at the jack and either servo header under the middle cooling assumption. The same temperature flags apply.

| Each servo | Efficiency | °C at h = 5 | °C at h = 10 | °C at h = 20 | J2 pad °C | J5/J6 pad °C |
|---:|---:|---:|---:|---:|---:|---:|
| 2 A | 90% | **212.6** | **169.8** | 145.8 | **97.0** | **84.5** |
| 2 A | 95% | 136.2 | 104.9 | 87.8 | 83.5 | 69.9 |
| 2.5 A | 90% | **262.8** | **207.8** | **176.7** | **120.7** | **103.1** |
| 2.5 A | 95% | **166.3** | 126.2 | 103.8 | **102.7** | **84.5** |

### Both servos at 3 A with the lights off

All temperatures are in °C. For the same total power, **ideal** ties the three power pads of each IC to a common temperature. **Finite** gives each pad its own thermal resistance to a common junction. **Fixed** forces a third of the heat through each pad, including the most isolated one. The other tables and all pad temperatures use the finite model. The differences between the estimates show why the actual assembly needs measurements.

| Rail | Source V | Efficiency | h | Input A | Ideal Tj | Finite Tj | Fixed Tj | Jack | F1 | Header | X5R |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6.99 V | 12.0 | 90% | 10 | 4.220 | **206.6** | **213.6** | **313.7** | **98.5** | 101.2 | **106.1** | **115.0** |
| 6.99 V | 12.0 | 90% | 20 | 4.220 | **179.0** | **186.1** | **285.3** | 73.5 | 75.0 | 78.4 | **88.0** |
| 6.99 V | 12.0 | 95% | 10 | 3.982 | 118.9 | 122.0 | **166.2** | 80.0 | 78.6 | **85.6** | 80.8 |
| 6.99 V | 12.0 | 95% | 20 | 3.982 | 100.9 | 104.0 | 147.7 | 63.1 | 61.1 | 67.4 | 63.0 |
| 7.13 V | 11.4 | 90% | 10 | 4.825 | **215.0** | **222.2** | **323.8** | **109.9** | 110.6 | **110.2** | **122.0** |
| 7.13 V | 11.4 | 90% | 20 | 4.825 | **185.1** | **192.2** | **293.1** | 82.3 | 81.8 | **80.4** | **92.5** |
| 7.13 V | 11.4 | 95% | 10 | 4.531 | 124.9 | 128.0 | **172.7** | **89.6** | 86.4 | **88.9** | **86.3** |
| 7.13 V | 11.4 | 95% | 20 | 4.531 | 104.9 | 108.1 | **152.3** | 70.5 | 66.8 | 68.9 | 66.5 |
| 7.40 V | 12.0 | 90% | 10 | 4.488 | **218.3** | **225.8** | **331.9** | **104.8** | 107.0 | **109.7** | **121.1** |
| 7.40 V | 12.0 | 90% | 20 | 4.488 | **188.9** | **196.4** | **301.7** | 78.0 | 79.0 | **80.3** | **92.1** |
| 7.40 V | 12.0 | 95% | 10 | 4.233 | 125.4 | 128.7 | **175.6** | 84.9 | 82.9 | **87.9** | 84.7 |
| 7.40 V | 12.0 | 95% | 20 | 4.233 | 106.1 | 109.4 | **155.9** | 66.7 | 64.1 | 68.6 | 65.6 |
| 7.40 V | 11.4 | 90% | 10 | **5.040** | **223.3** | **230.8** | **336.3** | **115.2** | 115.4 | **113.0** | **126.6** |
| 7.40 V | 11.4 | 90% | 20 | **5.040** | **191.9** | **199.4** | **304.1** | **86.1** | 85.1 | **81.8** | **95.6** |
| 7.40 V | 11.4 | 95% | 10 | 4.730 | 129.6 | 132.9 | **179.4** | **93.7** | 90.0 | **90.7** | **89.4** |
| 7.40 V | 11.4 | 95% | 20 | 4.730 | 108.7 | 111.9 | **158.0** | 73.6 | 69.3 | 69.8 | 68.5 |

The coefficient *h* is in W/(m²·K). At 7.40 V with the adverse supply, refining the 0.125 mm grid to 0.100 mm for 2.5 A with lights at 95% and 3 A without lights at both efficiencies changed the six junction estimates by at most 0.26 °C for ideal coupling, 0.70 °C for finite coupling and 9.81 °C for the fixed heat split. A fine mesh can still carry large errors from the heat-source and airflow assumptions.

### DC copper stress

| Main / local grid in mm | Total copper loss | Channel | Jack to regulator | Feedback to header | Header ground vs MCU | AGND vs PGND |
|---:|---:|---|---:|---:|---:|---:|
| 0.125 / 0.075 | 265.1 mW | PAN7 | 26.46 mV | 6.86 mV | 1.36 mV | 0.315 mV |
| 0.125 / 0.075 | 265.1 mW | TILT7 | 32.34 mV | 6.83 mV | 1.61 mV | 0.315 mV |
| 0.100 / 0.060 | 268.1 mW | PAN7 | 26.47 mV | 6.82 mV | 1.34 mV | 0.309 mV |
| 0.100 / 0.060 | 268.1 mW | TILT7 | 32.32 mV | 6.81 mV | 1.60 mV | 0.309 mV |
| 0.075 / 0.050 | 265.7 mW | PAN7 | 26.58 mV | 6.79 mV | 1.35 mV | 0.299 mV |
| 0.075 / 0.050 | 265.7 mW | TILT7 | 32.27 mV | 6.79 mV | 1.62 mV | 0.297 mV |

<!-- end figures -->

## What the model covers

- **Power at the barrel.** The source is 12.0 V with 0.10 Ω of cable loop resistance or 11.4 V with 0.20 Ω. Both add 50 mΩ for the mated jack, 18 mΩ for F1, 30 mΩ for Q1 and 10 mΩ for the distribution copper. These are engineering allowances. The model solves for loaded VIN with the two regulated outputs, a 30 mA reserve, both optional 0.5 A loads and two optional 360 Ω coils. It assumes the supply sustains the requested current. An actual adapter may limit or cycle. See [power entry and inrush](../entry/README.md).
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
