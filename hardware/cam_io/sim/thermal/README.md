# Camera controller heat analysis · Rev B

**Hold the previous 1.5 A sustained test target.** At 40 °C ambient with both lighting outputs carrying 0.5 A, the hotter converter reaches a junction estimate of 136 °C. Moving all converter heat onto the three power leads gives 128 °C. Both exceed the [TPS54302 recommended 125 °C junction limit](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4). These are design warnings. This board has no measured continuous rating yet.

[![Front PCB temperature with two different cooling assumptions](heat.png)](heat.png)

The maps show the PCB surface viewed from above, with the barrel jack at the top. The estimated junction temperature includes a separate rise inside the chip. White areas are holes. Both maps use the same colour scale, actual copper geometry and applied power. The cooling coefficients are assumptions for comparison. The enclosure, airflow and mounting hardware are unknown.

## What changes the result

At 1.25 A on each output with the lights on, changing only the assumed cooling raises the hottest junction estimate by 24 °C. A higher resistance plug also matters. Doubling the assumed jack loop resistance from 50 to 100 mΩ adds about 0.42 W at J2. Measure the voltage drop across the mated connector under load.

| Scenario | A per servo | Accessories | Air °C | Input A | Heat W | Front max °C | U3 / U4 junction estimate °C |
|---|---:|---|---:|---:|---:|---:|---:|
| First dummy loads | 0.25 | Off | 25 | 0.36 | 0.97 | 58 | 44 / 45 |
| Next bench step | 0.50 | Off | 25 | 0.69 | 1.15 | 58 | 52 / 53 |
| Light servo load | 0.50 | Both | 40 | 1.77 | 2.51 | 83 | 74 / 71 |
| Intermediate | 1.00 | Both | 40 | 2.48 | 3.28 | 91 | 100 / 94 |
| Room | 1.25 | Both | 25 | 2.84 | 3.80 | 90 | 101 / 95 |
| Warm | 1.25 | Both | 40 | 2.84 | 3.80 | 105 | 116 / 110 |
| Warm, 100 mΩ plug loop | 1.25 | Both | 40 | 2.87 | 4.23 | 109 | 120 / 111 |
| Restricted cooling | 1.25 | Both | 40 | 2.84 | 3.80 | 129 | **140 / 132** |
| Motion only | 1.50 | Off | 40 | 2.09 | 2.71 | 111 | **126** / 124 |
| Previous target | 1.50 | Both | 40 | 3.21 | 4.42 | 121 | **136 / 128** |

Each energized accessory draws 0.5 A. Currents in this table model steady dummy loads. For a varying servo waveform, capture average, RMS, peaks, duty cycle and braking energy. A 3 A square pulse at 50% duty has a 1.5 A average but a 2.12 A RMS current. Neither the model nor the adapter rating establishes a safe peak duration.

[All 17 cases and two mesh checks](results.json) also include deliberately adverse tests. Holding both servos at 2.5 A continuously or forcing 85% converter efficiency into heat at 1.25 A drives this linear model far beyond the operating range. Those numbers are failure flags. At that point shutdown, current limiting and temperature-dependent losses invalidate any literal temperature prediction.

## How the model works

[KiCad extraction](extract.py) reads the saved board, including filled polygons, footprint pads, traces, vias, edge radii and cutouts from the 329 drilled positions. [The solver](thermal.py) builds a steady-state heat network using SI units.

- The two surfaces each conduct through 30 µm effective copper at 385 W/(m·K) wherever adjacent cells belong to the same net. In-plane FR-4 is divided equally between the two faces. Through-board conduction uses 1.6 mm FR-4 at 0.30 W/(m·K) and adds 18 µm copper along the perimeter of each of the 320 plated holes and slots. These are modeling assumptions, shared where applicable with the [DC copper solver](../power/copper.py).
- Each face exchanges heat with air through an effective 10 W/(m²·K) coefficient including radiation, reduced to 5 in the restricted cases. Edges are insulated. All modeled component heat enters the board through pads on the front. There is no explicit package airflow, heat sinking by cables or standoffs, enclosure conduction or package heat spreading. This can overstate local heating of upright parts and small signal leads. Local air recirculation and motor heating could increase temperatures.
- The default estimate uses the hottest mean pad temperature on each regulator plus 34.8 °C/W times chip dissipation. This uses TI's ΨJB characterization parameter as a screening approximation. The test board and temperature sampling location differ from TI's fixture. Applying the full junction-to-ambient resistance to a heated PCB node would count board spreading twice. See [TI section 5.4](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4).
- The six pads share chip heat equally in the main comparison. EN is the hottest modeled lead on U3 in the warm case. Real lead heat partition is unknown. Four additional cases distribute all heat equally to GND, SW and VIN only. The respective U3 estimates change from 116 to 110 °C in warm air, 140 to 134 °C with restricted cooling, 136 to 128 °C at the previous target, and 126 to 119 °C at 1.5 A without lights. That last result straddles the rating, so there is no reliable margin.
- The 0.125 mm grid has 1,113,352 surface nodes. At 1.25 A per output with lights and 40 °C air, the 0.125, 0.100 and 0.080 mm grids give 116.4, 112.3 and 110.6 °C for U3. Use whole-degree estimates and allow at least this much numerical uncertainty. The spread excludes material, cooling and loss uncertainties. The solver checks zero internal flux for a uniform board, finite nonnegative rises, total input heat versus surface rejection, normalized residual, ambient shift and mesh sensitivity. Heat imbalance and relative residual must each be below one part per million.

## Loss assumptions

The input screen solves for current at 11.4 V with 0.20 Ω cable loop, a 50 or 100 mΩ jack loop, 15 mΩ F1, 30 mΩ Q1 and 10 mΩ PCB allowance. It uses a 30 mA reserve, 6.278 V output, 85% efficiency and two 360 Ω coils when enabled. These low-input current estimates and high-voltage loss corners are deliberately combined. The total is a heat budget across adverse assumptions, not a single operating point. Cables and the external loads dissipate their heat away from the board.

| Source | Model and evidence |
|---|---|
| U3, U4 | [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) typical 85/40 mΩ high/low switches multiplied by 1.5 for temperature. Assume 65% duty, 1.358 A peak-to-peak ripple, 30 ns transitions at 12.6 V and 510 kHz, plus 50 mW. These are estimates. The separate low-efficiency stress allocates the full 85% loss budget proportionally between chip and winding. |
| L1, L2 | [PROD inductor](https://datasheet.lcsc.com/datasheet/pdf/2b06524d8217630c9de93c845230e3af.pdf#page=10) 57 mΩ maximum cold, assumed 80 mΩ hot and 0.10 W extra per winding for core and AC loss. Conduction uses load current squared plus ripple squared divided by 12. |
| F1 and J2 | [Littelfuse 466](https://datasheet.lcsc.com/datasheet/pdf/0bcfbc78ab5946639ddffe2b4625af7e.pdf#page=2) has a continuous allowance of 75% at room temperature, with an additional 0.80 factor at 70 °C local ambient. A 5 A fuse therefore allows **3.00 A at 70 °C**, versus 3.75 A at 25 °C. Use local air at F1, not a self-heated pad. The [jack specification](https://datasheet.lcsc.com/datasheet/pdf/781816078c0f2c3415b95730e83b719f.pdf) leaves uncertainty about the total mated loop. |
| Q1, C20, copper | Warm 30 mΩ Q1 split between drain and source. C20 uses the largest ESR × RMS current squared from the [ripple sweep](../power/ripple.json) scaled by the square of load current. The finest [DC mesh](../power/copper.json) gives per-net losses at 4.70 A input. Scale these by squared path current and distribute across modeled endpoints. This approximation does not resolve local current crowding or all AC loss. |
| K1, K2, F2, F3 | Each energized [relay](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf) gets 12.6²/360 W for its coil and 0.025 W for contacts. Each [resettable fuse](https://datasheet.lcsc.com/datasheet/pdf/536516336d784fb8e1d4d3f7dabf668c.pdf#page=5) uses 0.30 Ω post-trip resistance at 25 °C. Hold current drops to 0.48 A at 85 °C, below a 0.5 A load. Hot resistance is uncertain. |
| Headers and USB | [J5/J6](https://datasheet.lcsc.com/datasheet/pdf/d52c83a07830c4e9e9a614accc55f5cd.pdf) use 20 mΩ per power and return contact. Full 5.25 V × 100 mA USB budget split as 0.202 W at [U2](https://product.torexsemi.com/system/files/series/xc6206.pdf#page=3) and 0.323 W at U1, including the logic loads. |

## First-board validation

Use the [bring-up checklist](../../BRINGUP.md). Start at room temperature in open air, current-limited and with no servos. After verifying startup and the unloaded rails, try 0.25 A then 0.50 A electronic loads, one output at a time and together, with accessories off. Let temperatures stabilize. Repeat with separately controlled accessory loads only if the first measurements leave margin.

Log local air at F1 and F2/F3, both buck tops and lead areas, both inductors, J2 and its plug, Q1, C20, U2, servo contacts and the 12 V and 6 V currents. Use insulated probes and avoid the live Q1 tab. Measure converter losses before estimating junction temperature from the package top with TI's ΨJT of 14 °C/W. Check emissivity with a contact sensor. Stop on rising temperatures without a plateau, regulation loss, a reset or shrinking component margin. Recheck in the actual housing before any loaded servo test. Revise cooling, copper area or the regulator choice if required by the measured duty cycle.

## Reproduce

Use KiCad 10 Python bindings and uv. From this directory run the following after updating the DC and ripple results.

```sh
uv run thermal.py
python3 thermal.py --audit
```

The full run regenerates the map and JSON. The quick audit verifies source and board digests, case coverage, energy balance, ambient shift and refinement checks. Passing the regression means the calculation reproduced its warnings. It does not authorize a production order.
