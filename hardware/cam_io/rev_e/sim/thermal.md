# Rev E3 power budget and board heating

**This is a bench prototype.** Two 3 A servo loads and two 0.5 A lights exceed the 5 A input rating even at nominal 12 V and assumed 95% efficiency. The 8 A regulator rating on each channel cannot establish the current available from the complete system. The actual servo stall current, duty cycle, wiring and plug temperatures still require measurement.

The fitted 21.3 kΩ and 2.00 kΩ dividers target 6.99 V at each feedback point. We use 7.13 V as a high-side scenario for the bench board, rounded up from 7.127 V with 60 °C resistor temperature rise. See the [divider and load-release checks](filter.md#setpoint-startup-and-supervision). This extrapolates the [TI feedback limits at 5 V in continuous conduction](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=5). It excludes transients. The 7.40 V columns evaluate a hypothetical higher setting. At a 7.40 V servo limit, a 7.40 V setpoint has no headroom for tolerance, output ripple or load release.

<!-- begin figures -->

KiCad 10.0.6, board SHA-256 `f09d4291324adbd3fa094bd0ee2570b5c486748c5b95fb36e7151584d78871d7`. The saved copper has 398 plated holes including vias.

### Combined loads at 30 °C

Each row applies the same DC load to both channels. On adds two 0.5 A lamps and both relay coils. The first pair of input currents compares 6.99 V nominal and 7.13 V adverse. The second pair holds the hypothetical full target at 7.40 V. Tj is the hotter converter estimate at the adverse supply and *h* = 10 W/(m²·K). Bold flags demand above 5 A or a junction estimate above 150 °C. Rows beyond a limit extend the model to reveal overload. They are unavailable as operating points.

| Each servo | Lights | Efficiency | Bench A | Adverse A | Bench Tj °C | 7.40 V A | Adverse A | 7.40 V Tj °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 1.356 | 1.478 | 87.6 | 1.435 | 1.535 | 89.9 |
| 1 A | Off | 95% | 1.284 | 1.398 | 56.9 | 1.360 | 1.452 | 58.1 |
| 1 A | On | 90% | 2.446 | 2.583 | 96.3 | 2.527 | 2.642 | 98.8 |
| 1 A | On | 95% | 2.373 | 2.501 | 65.5 | 2.450 | 2.557 | 66.8 |
| 2 A | Off | 90% | 2.748 | 3.060 | **151.6** | 2.917 | 3.187 | **156.7** |
| 2 A | Off | 95% | 2.598 | 2.886 | 89.8 | 2.757 | 3.005 | 92.5 |
| 2 A | On | 90% | 3.867 | 4.224 | **163.9** | 4.039 | 4.356 | **169.3** |
| 2 A | On | 95% | 3.714 | 4.043 | 101.6 | 3.876 | 4.166 | 104.6 |
| 2.5 A | Off | 90% | 3.473 | 3.916 | **185.7** | 3.690 | 4.083 | **192.5** |
| 2.5 A | Off | 95% | 3.281 | 3.686 | 108.0 | 3.484 | 3.842 | 111.7 |
| 2.5 A | On | 90% | 4.608 | **5.117** | **200.1** | 4.830 | **5.292** | **207.2** |
| 2.5 A | On | 95% | 4.411 | 4.876 | 121.7 | 4.619 | **5.040** | 125.8 |
| 3 A | Off | 90% | 4.220 | 4.825 | **221.6** | 4.488 | **5.040** | **230.2** |
| 3 A | Off | 95% | 3.982 | 4.531 | 127.7 | 4.233 | 4.730 | 132.6 |
| 3 A | On | 90% | **5.373** | **6.071** | **238.4** | **5.647** | **6.297** | **247.6** |
| 3 A | On | 95% | **5.129** | **5.762** | 143.7 | **5.386** | **5.972** | 149.1 |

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
| 7.13 | 95% | 5.762 | 9.63 | **121.1** | 112.3 | 130.3 |
| 7.40 | 95% | 5.972 | 9.56 | **126.5** | 116.9 | 136.2 |
| 7.13 | 90% | 6.071 | 9.53 | **143.3** | 138.2 | 155.3 |
| 7.40 | 90% | 6.297 | 9.46 | **149.9** | 144.1 | 162.6 |

### Bench board at 7.13 V, 11.4 V input and 0.20 Ω lead resistance

These are simulated temperatures at the pads under the middle cooling assumption. Bold flags VIN below 10 V where Q1 needs additional characterization, a servo header pad above 80 °C or a jack or [ceramic bank](filter.md#capacitance-under-bias) pad above 85 °C. Contact interfaces, insulation and the inside of the plug can be hotter than the pads.

| Each servo | Lights | Efficiency | VIN | Jack W | F1 W | F1 pad °C | Board heat W | J2 pad °C | J5/J6 pad °C | X5R pad °C |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 A | Off | 90% | 10.94 V | 0.11 | 0.04 | 47.8 | 2.44 | 45.4 | 48.4 | 54.1 |
| 1 A | Off | 95% | 10.97 V | 0.10 | 0.04 | 40.7 | 1.58 | 40.0 | 41.6 | 43.0 |
| 1 A | On | 90% | 10.60 V | 0.33 | 0.12 | 60.9 | 3.99 | 61.2 | 54.4 | 63.8 |
| 1 A | On | 95% | 10.63 V | 0.31 | 0.11 | 53.5 | 3.11 | 55.4 | 47.5 | 52.5 |
| 2 A | Off | 90% | 10.46 V | 0.47 | 0.17 | 73.5 | 5.09 | 70.5 | 73.6 | 83.7 |
| 2 A | Off | 95% | 10.51 V | 0.42 | 0.15 | 58.5 | 3.32 | 58.5 | 59.7 | 60.9 |
| 2 A | On | 90% | 10.10 V | 0.89 | 0.32 | 92.8 | 7.04 | **94.1** | **82.0** | **97.5** |
| 2 A | On | 95% | 10.15 V | 0.82 | 0.29 | 77.0 | 5.22 | 81.1 | 67.8 | 74.3 |
| 2.5 A | Off | 90% | 10.19 V | 0.77 | 0.28 | 90.6 | 6.75 | **88.1** | **89.7** | **101.4** |
| 2.5 A | Off | 95% | 10.26 V | 0.68 | 0.24 | 71.0 | 4.48 | 72.1 | 72.1 | 72.4 |
| 2.5 A | On | 90% | **9.82 V** | 1.31 | 0.47 | 113.5 | 8.93 | **116.2** | **99.4** | **117.6** |
| 2.5 A | On | 95% | **9.90 V** | 1.19 | 0.43 | 93.0 | 6.60 | **99.0** | **81.4** | **88.0** |
| 3 A | Off | 90% | **9.91 V** | 1.16 | 0.42 | 111.0 | 8.66 | **109.8** | **108.4** | **121.4** |
| 3 A | Off | 95% | 10.00 V | 1.03 | 0.37 | 86.5 | 5.87 | **89.4** | **86.8** | **86.0** |
| 3 A | On | 90% | **9.53 V** | 1.84 | 0.66 | 138.2 | 11.13 | **143.3** | **119.7** | **140.4** |
| 3 A | On | 95% | **9.63 V** | 1.66 | 0.60 | 112.3 | 8.24 | **121.1** | **97.6** | **104.0** |

F1 uses 18 mΩ warm in this screen. Measure the [fuse](../entry/README.md#input-fuse) and the air around it separately. A pad temperature cannot be used as the ambient correction.

### Cooling sensitivity at 7.40 V with both lights on

The first three temperature columns are junction estimates. The last two give the hottest mean pad at the jack and either servo header under the middle cooling assumption. The same temperature flags apply.

| Each servo | Efficiency | °C at h = 5 | °C at h = 10 | °C at h = 20 | J2 pad °C | J5/J6 pad °C |
|---:|---:|---:|---:|---:|---:|---:|
| 2 A | 90% | **212.3** | **169.3** | 145.2 | **97.0** | **83.6** |
| 2 A | 95% | 135.9 | 104.6 | 87.4 | 83.5 | 68.9 |
| 2.5 A | 90% | **262.5** | **207.2** | **175.9** | **120.8** | **101.7** |
| 2.5 A | 95% | **166.1** | 125.8 | 103.4 | **102.6** | **83.0** |

### Both servos at 3 A with the lights off

All temperatures are in °C. For the same total power, **ideal** ties the three power pads of each IC to a common temperature. **Finite** gives each pad its own thermal resistance to a common junction. **Fixed** forces a third of the heat through each pad, including the most isolated one. The other tables and all pad temperatures use the finite model. The differences between the estimates show why the actual assembly needs measurements.

| Rail | Source V | Efficiency | h | Input A | Ideal Tj | Finite Tj | Fixed Tj | Jack | F1 | Header | X5R |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6.99 V | 12.0 | 90% | 10 | 4.220 | **205.9** | **213.0** | **314.1** | **98.4** | 101.5 | **104.3** | **114.4** |
| 6.99 V | 12.0 | 90% | 20 | 4.220 | **178.1** | **185.2** | **285.5** | 73.5 | 75.2 | 76.4 | **87.1** |
| 6.99 V | 12.0 | 95% | 10 | 3.982 | 118.5 | 121.7 | **166.3** | 79.9 | 78.7 | **83.6** | 80.5 |
| 6.99 V | 12.0 | 95% | 20 | 3.982 | 100.4 | 103.5 | 147.7 | 63.0 | 61.2 | 65.3 | 62.6 |
| 7.13 V | 11.4 | 90% | 10 | 4.825 | **214.3** | **221.6** | **324.3** | **109.8** | 111.0 | **108.4** | **121.4** |
| 7.13 V | 11.4 | 90% | 20 | 4.825 | **184.1** | **191.4** | **293.2** | 82.2 | 82.1 | 78.3 | **91.6** |
| 7.13 V | 11.4 | 95% | 10 | 4.531 | 124.5 | 127.7 | **172.8** | **89.4** | 86.5 | **86.8** | **86.0** |
| 7.13 V | 11.4 | 95% | 20 | 4.531 | 104.4 | 107.6 | **152.3** | 70.4 | 66.9 | 66.8 | 66.1 |
| 7.40 V | 12.0 | 90% | 10 | 4.488 | **217.6** | **225.2** | **332.4** | **104.7** | 107.4 | **107.9** | **120.4** |
| 7.40 V | 12.0 | 90% | 20 | 4.488 | **187.9** | **195.5** | **301.8** | 77.9 | 79.3 | 78.2 | **91.2** |
| 7.40 V | 12.0 | 95% | 10 | 4.233 | 125.0 | 128.4 | **175.7** | 84.7 | 83.0 | **85.9** | 84.3 |
| 7.40 V | 12.0 | 95% | 20 | 4.233 | 105.6 | 109.0 | **155.9** | 66.6 | 64.2 | 66.4 | 65.2 |
| 7.40 V | 11.4 | 90% | 10 | **5.040** | **222.6** | **230.2** | **336.8** | **115.1** | 115.8 | **111.1** | **126.0** |
| 7.40 V | 11.4 | 90% | 20 | **5.040** | **190.9** | **198.5** | **304.3** | **86.0** | 85.4 | 79.7 | **94.7** |
| 7.40 V | 11.4 | 95% | 10 | 4.730 | 129.2 | 132.6 | **179.5** | **93.6** | 90.1 | **88.6** | **89.0** |
| 7.40 V | 11.4 | 95% | 20 | 4.730 | 108.1 | 111.4 | **158.0** | 73.5 | 69.4 | 67.6 | 68.1 |

The coefficient *h* is in W/(m²·K). At 7.40 V with the adverse supply, refining the 0.125 mm grid to 0.100 mm for 2.5 A with lights at 95% and 3 A without lights at both efficiencies changed the six junction estimates by at most 0.25 °C for ideal coupling, 0.69 °C for finite coupling and 9.80 °C for the fixed heat split. A fine mesh can still carry large errors from the heat-source and airflow assumptions.

### DC copper stress

| Main / local grid in mm | Total copper loss | Channel | Jack to regulator | Feedback to header | Header ground vs MCU | AGND vs PGND |
|---:|---:|---|---:|---:|---:|---:|
| 0.125 / 0.075 | 237.7 mW | PAN7 | 25.68 mV | 5.15 mV | 1.47 mV | 0.314 mV |
| 0.125 / 0.075 | 237.7 mW | TILT7 | 27.25 mV | 5.10 mV | 1.77 mV | 0.316 mV |
| 0.100 / 0.060 | 240.8 mW | PAN7 | 25.71 mV | 5.12 mV | 1.46 mV | 0.308 mV |
| 0.100 / 0.060 | 240.8 mW | TILT7 | 27.24 mV | 5.10 mV | 1.76 mV | 0.310 mV |
| 0.075 / 0.050 | 238.6 mW | PAN7 | 25.82 mV | 5.11 mV | 1.48 mV | 0.298 mV |
| 0.075 / 0.050 | 238.6 mW | TILT7 | 27.18 mV | 5.09 mV | 1.78 mV | 0.298 mV |

<!-- end figures -->

## What the model covers

- **Power at the barrel.** The source is 12.0 V with 0.10 Ω of cable loop resistance or 11.4 V with 0.20 Ω. Both add 50 mΩ for the mated jack, 18 mΩ for F1, 30 mΩ for Q1 and 10 mΩ for the distribution copper. These are engineering allowances. The model solves for loaded VIN with the two regulated outputs, a 30 mA reserve, both optional 0.5 A loads and two optional 360 Ω coils. It assumes the supply sustains the requested current. An actual adapter may limit or cycle. See [power entry and inrush](../entry/README.md).
- **Connector losses.** The assumed contact pair contributes 40 mΩ per servo and 40 mΩ per lamp. At 3 A this costs 120 mV and 0.36 W per servo before cable loss. [Molex 22284030](https://www.molex.com/en-us/products/part-detail/22284030) lists 4 A maximum per contact and the [series chart](https://www.molex.com/en-us/products/series-chart/42375) lists an 80 °C operating maximum. The [jack drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209051730_G-Switch-DC-005H-D020_C5155559.pdf) specifies an 85 °C maximum operating temperature. The installed female contacts and leads need separate checks. Measure the hottest contact and the rail at the servo end of the actual cable.
- **Converter losses.** Both stages have the same assumed efficiency. For each one, the loss is output power times (1/efficiency − 1). A 4.7 µH inductor receives 60 mW assumed core loss and 14 mΩ × 1.35 warm winding resistance times the squared RMS current. The ripple estimate uses 12.6 V divided by four times the minimum 3.76 µH and nominal 500 kHz. Remaining stage loss heats the IC through SW, VIN and PGND. Real IC and magnetic losses need verification.
- **Other heat sources.** J2, F1 and Q1 use the loaded input current. Each energized relay receives a 12.6 V coil allowance and 100 mΩ contacts, each lamp fuse 260 mΩ. U1 and U2 use fixed USB heat allowances of 323 and 202 mW. For C20 and C60 the model uses 38 mΩ and each capacitor’s highest RMS current in the [48 imposed ripple scenarios](../entry/transients.json), scaled with servo current relative to 3 A. These maxima can occur in separate runs. The combined heat loads deliberately mix assumptions and omit minor losses such as indicator LEDs.
- **DC copper.** The geometry stress case forces 5 A through J2 pins 1 and 2, 1.97 A into each regulator, 3 A at each servo, 0.50 A at each lamp and 30 mA per coil. These balanced current injections test paths independently of converter efficiency. The local grid applies to SW1, SW2, PAN7 and TILT7 to resolve narrow diagonals. The main grid covers all other nets. The [sheet solver](../../sim/power/copper.py) uses 2.03 × 10⁻⁸ Ω·m, 30 µm effective outer copper, 15.2 µm inner copper and 18 µm plated walls. Voltage differences omit the components, connectors and cables. Heating uses fine-grid loss scaled with current squared and placed at the conducting endpoints. For shared VIN and ground the largest of the relative servo, input and converter currents sets the scale.
- **Temperature.** The [thermal mesh](../../sim/thermal/thermal.py) uses saved four-layer fills, plated holes and cutouts. Effective heat removal applies to both faces at 30 °C ambient. No heat sink or chassis conduction is credited. The model records the hottest mean pad on each of the 20 [X5R capacitors](filter.md#capacitance-under-bias). Keep every capacitor body within its 85 °C operating limit. Local ripple heating inside those parts, package interiors, wire cooling, motor transients, temperature feedback and local airflow remain unmodeled. A numerically converged result cannot qualify hardware.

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
