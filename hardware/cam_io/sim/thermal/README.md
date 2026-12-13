# Camera controller heat analysis · Rev C

**The robot’s expected maximum ambient is 30 °C.** See the [board cooling comparison](board-cooling.md) for the mounting decision, copper measurements, 30 °C estimates and the cost of heavier foil. The 40 °C cases below remain an additional stress test.

**Provide air circulation across both PCB faces.** Rev C brings the 1.5 A per axis test below the [TPS54302 recommended 125 °C junction limit](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4) under the open-air loss assumptions. Neither the bare board nor the optional plate passes at that load with restricted cooling. No continuous current or peak duration is qualified yet.

[Original 36 thermal cases](cases.md) · [Numerical results and mesh checks](results.json) · [Insulated plate drawings](../../cooling/README.md) · [First-board measurements](#first-board-validation)

## What changes the result

Both servo outputs carry 1.50 A steady, each accessory draws 0.50 A and the air is 40 °C. Component losses give 4.36 W of board heat. The ranges below span two ways of distributing each converter’s losses through its pins. The surface coefficient h includes radiation. Values 5, 10 and 20 W/(m²·K) are assumptions for comparison. These coefficients have not been measured on the robot.

| Cooling | Hottest estimated regulator junction | Action |
|---|---:|---|
| Restricted, h = 5 | 137–140 °C | Above limit. Reduce the load or improve cooling. |
| Restricted, h = 5, with plate | 131 °C | The plate cannot compensate for restricted airflow. |
| Open, h = 10 | 113–115 °C | Validate efficiency and all hot spots before attempting this load. |
| Open, h = 10, with plate | 108 °C | Measure plate contact and relay temperatures. |
| More airflow, h = 20 | 99–101 °C | Best of these cases. Test again with the enclosure fitted. |

[![Front board temperature with the underside open or coupled to a plate](heat.png)](heat.png)

[![Front board temperature with restricted cooling, with and without a plate](restricted.png)](restricted.png)

The plots show the front surface with J2 at the top. The same colour scale applies to all four maps. White areas are holes. The junction estimate includes an additional temperature rise inside the regulator. [Rev B](https://github.com/Athanaze/picker/blob/095784d0a68ae5972d174b280f6f81701b39deb7/hardware/cam_io/sim/thermal/README.md) reached 136 °C in the open, equal-pin case. Rev C reaches 112.5 °C in that comparison.

**Regulator loss is the largest uncertainty.** At 1.5 A the component model puts 0.444 W into each converter IC and 0.292 W into its inductor. At 92% conversion efficiency the open-air estimate is 118.9 °C. At 90% it reaches **136.5 °C** and stronger airflow still gives **120.8 °C**. The [loss sensitivity table](cases.md#converter-losses-at-the-test-point) shows the crossings with no margin. The 85% loss cases and 2.5 A steady case are failure flags. Current limiting, shutdown and changes in component properties would invalidate literal extrapolation to those temperatures.

### Check the other hot spots

- **Barrel plug and fuse.** Doubling mated loop resistance from 50 to 100 mΩ raises J2 heat from 0.52 to 1.06 W. Its warmest modeled pad rises from 81 to 98 °C. At the 3.21 A input test point, F1 would already exceed the derated 3.0 A allowance if its local air reached 70 °C. Measure local air, mated drop and both connector bodies.
- **Relays.** At the open-air test point the warmest K2 pad reaches 93 °C. With the plate installed the regulator cools, but this relay pad reaches 96 °C. The model injects all coil heat at the leads, so actual coil and case temperatures will differ. [Test hot restart](../power/relay_pickup/README.md) at the lowest measured supply voltage with one accessory already on.
- **Logic supply.** At the full 100 mA USB budget, 5.5 V VBUS and a 3.234 V output give approximately 227 mW at U2. Its hottest pad is 92.1 °C in the open and 114.2 °C with restricted cooling in this sensitivity case. The [Torex test fixture](https://product.torexsemi.com/files/packages/sot-23-pd.pdf#page=1) allows 200 mW at 85 °C local ambient. Board copper, external heat and USB current matter. Check U2 case temperature, local ambient and total current with all intended modules fitted. Pad temperatures are neither junction nor ambient values.
- **Power cycling.** Enclosed, at 1 A per servo and both accessories on, the hotter regulator estimate drops to 104 °C but U2 and a relay still have modeled pad temperatures above 100 °C. With the lights off, the hotter buck at the same current is 88 °C. Verify the whole assembly at each load step.

For varying servo currents log the average, RMS, peaks, duty cycle and braking energy. A 3 A square pulse at 50% duty has a 1.5 A average but a 2.12 A RMS current. The modeled steady current cannot be used as the permissible average of a pulsed servo waveform.

## How the model works

[KiCad extraction](extract.py) reads four copper layers, filled polygons, pads, tracks, vias, corner radii and 366 drilled positions. [The solver](thermal.py) builds a steady-state network in SI units.

- Copper conducts at 385 W/(m·K) between adjacent cells of the same net. The solver assumes 30 µm effective copper on the two outer layers and 15.2 µm inside. FR-4 conducts at 0.30 W/(m·K) across 0.2104, 1.065 and 0.2104 mm. Half of each dielectric sheet contributes to lateral conduction on each neighbouring layer. The 357 plated holes and slots use 18 µm copper around their perimeters. Compare the [DC mesh](../power/copper.py).
- The bare board loses heat through both outside faces. Edges are insulated. With the [optional spreader](../../cooling/README.md), only the top of the board and exposed plate face cool to air. There is no airflow credit in the 4 mm gap. A 1 mm mesh represents the 2 mm aluminium plate at 160 W/(m·K), including the mounting holes and rounded corners. Pad positions come from [the CAD generator](../../cooling/spreader.py). Effective pad conductivity of 2 W/(m·K) over the installed gap allows for contact resistance on material rated at least 3 W/(m·K). There is no path through the insulating spacers.
- Component heat enters through front pads. There is no explicit package airflow, cable cooling, chassis contact, motor heating or air recirculation. This can overstate local heating at small leads. Trapped warm air can also make real temperatures worse.
- For each buck, the warmest mean pad temperature plus 34.8 °C/W times chip dissipation estimates junction temperature. TI’s ΨJB is a characterization parameter measured on a different board with a different sampling point. Applying the full junction-to-ambient resistance to a heated board node would count board spreading twice. See [TI section 5.4](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4). Main cases share heat across all six pads. The alternative shares it among GND, SW and VIN alone.
- The bare 0.125 mm grid has 2,375,512 nodes. At the open-air test point the 0.125, 0.100 and 0.080 mm grids give 112.5, 112.5 and 111.5 °C at U3. The roughly 1 °C spread covers grid sensitivity alone. The solver checks zero internal flux for a uniform temperature, finite nonnegative rises, heat rejection, ambient shift, mesh sensitivity and load trends. Heat imbalance and normalized residual must each be below one part per million.

## Loss assumptions

The input screen solves for current at 11.4 V with 0.20 Ω cable loop, a 50 or 100 mΩ jack loop, 15 mΩ F1, 30 mΩ Q1 and 10 mΩ PCB allowance. It uses a 30 mA reserve, 6.278 V output, 85% efficiency and two 360 Ω coils when enabled. These low-input current estimates and high-voltage loss corners are deliberately combined. The total is a heat budget across adverse assumptions, not a single operating point. Cables and the external loads dissipate their heat away from the board.

| Source | Model and evidence |
|---|---|
| U3, U4 | [TPS54302](https://www.ti.com/lit/ds/symlink/tps54302.pdf) typical 85/40 mΩ high/low switches multiplied by 1.5 for temperature. Assume 65% duty, 1.358 A peak-to-peak ripple, 30 ns transitions at 12.6 V and 510 kHz, plus 50 mW. These are estimates. The efficiency sweeps allocate each efficiency loss budget in the same ratio between chip and winding while holding upstream heat fixed. |
| L1, L2 | [PROD inductor](https://datasheet.lcsc.com/datasheet/pdf/2b06524d8217630c9de93c845230e3af.pdf#page=10) 57 mΩ maximum cold, assumed 80 mΩ hot and 0.10 W extra per winding for core and AC loss. Conduction uses load current squared plus ripple squared divided by 12. |
| F1 and J2 | [Littelfuse 466](https://datasheet.lcsc.com/datasheet/pdf/0bcfbc78ab5946639ddffe2b4625af7e.pdf#page=2) has a continuous allowance of 75% at room temperature, with an additional 0.80 factor at 70 °C local ambient. A 5 A fuse therefore allows **3.00 A at 70 °C**, versus 3.75 A at 25 °C. Use local air at F1, not a self-heated pad. The [jack specification](https://datasheet.lcsc.com/datasheet/pdf/781816078c0f2c3415b95730e83b719f.pdf) leaves uncertainty about the total mated loop. |
| Q1, C20, copper | Warm 30 mΩ Q1 split between drain and source. C20 uses the largest ESR × RMS current squared from the [ripple sweep](../power/ripple.json) scaled by the square of load current. The finest [DC mesh](../power/copper.json) gives per-net losses at 4.70 A input. Scale these by squared path current and distribute across modeled endpoints. This approximation does not resolve local current crowding or all AC loss. |
| K1, K2, F2, F3 | Each energized [relay](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf) gets 12.6²/360 W for its coil and 0.025 W for contacts. Each [JDT A30-110](https://datasheet.lcsc.com/datasheet/pdf/81a79a36e22af41e043570aafb53c7c0.pdf#page=5) uses 0.26 Ω at 0.50 A, or 65 mW. Hold current falls to 0.62 A at 85 °C. Actual hot resistance is uncertain. |
| Headers and USB | [J5/J6](https://datasheet.lcsc.com/datasheet/pdf/d52c83a07830c4e9e9a614accc55f5cd.pdf) use 20 mΩ per power and return contact. Full 5.25 V × 100 mA USB budget split as 0.202 W at [U2](https://product.torexsemi.com/system/files/series/xc6206.pdf#page=3) and 0.323 W at U1, including the logic loads. At 5.5 V the budget assigns 227 mW to U2. |

## First-board validation

Use the [bring-up checklist](../../BRINGUP.md). Start at room temperature in open air, current-limited and with no servos. After verifying startup and the unloaded rails, try 0.25 A then 0.50 A electronic loads, one output at a time and together, with accessories off. Let temperatures stabilize. Repeat with separately controlled accessory loads only if the first measurements leave margin.

Log local air at F1 and F2/F3, both buck tops and lead areas, both inductors, J2 and its plug, Q1, C20, U2, servo contacts and the 12 V and 6 V currents. Use insulated probes and avoid the live Q1 tab. Measure converter losses before estimating junction temperature from the package top with TI's ΨJT of 14 °C/W. Check emissivity with a contact sensor. Stop on rising temperatures without a plateau, regulation loss, a reset or shrinking component margin. Recheck in the actual housing before any loaded servo test. Revise cooling, copper area or the regulator choice if required by the measured duty cycle.

## Reproduce

Use KiCad 10 Python bindings and uv. From this directory run the following after updating the DC and ripple results.

```sh
uv run thermal.py
python3 sensitivity.py --write
python3 thermal.py --audit
python3 sensitivity.py
uv run coverage.py
uv run board_cooling.py
python3 cooling_chart.py --write
```

The full run regenerates both maps and the JSON. The second command writes the [case table](cases.md). The last three commands rebuild the layer coverage report, the 30 °C comparisons and the summary chart. The quick audit verifies source and board digests, case coverage, energy balance, ambient shift and refinement checks. Passing the regression means the calculation reproduced its warnings. It does not authorize a production order.
