# Local temperatures on the FR-4 ring

**Keep both faces ventilated.** A two-layer FR-4 prototype looks plausible at the typical load with open airflow. The high-power stress with weak cooling requires a thermal test before continuous use. Temperatures below describe copper and board surfaces, leaving the LED junction and resistor film unqualified.

The model assumes 30 °C air around the ring. Each pair of coefficients describes front and rear heat loss in W/(m²·K), including convection and radiation. A front coefficient of 2 represents restricted cooling under a cover. All coefficients are scenarios. Check the actual mount and diffuser after thermal soak.

| Front / rear | Load | Board W | Ring W | Hottest LED pad °C | Hottest resistor pad °C | Peak sheet °C |
|---|---|---:|---:|---:|---:|---:|
| 10 / 10 | Typical | 0.747 | 3.74 | 51.6 | 52.1 | 52.2 |
| 10 / 10 | High | 1.190 | 5.95 | 63.4 | 68.2 | 68.4 |
| 5 / 5 | Typical | 0.747 | 3.74 | 69.4 | 69.9 | 70.0 |
| 5 / 5 | High | 1.190 | 5.95 | 91.9 | 96.7 | 97.0 |
| 2 / 10 | Typical | 0.747 | 3.74 | 64.2 | 64.7 | 64.8 |
| 2 / 10 | High | 1.190 | 5.95 | 83.6 | 88.4 | 88.7 |

Each pad column shows the highest mean over an individual solder land. The peak column includes both faces. Keep LED local ambient below 85 °C, establish junction margin to 110 °C separately and check resistor derating when its ambient exceeds 70 °C. See the [electrical assumptions and component data](performance.md).

## Calculation

The model uses the [plotted outline, copper and drills](fabrication/Gerbers.zip) of one 71.52° segment cut between radii 75 and 95 mm. Five identical boards share the load equally and exchange no heat across their gaps.

The model represents each board with two sheets. Each square cell conducts laterally through half the 1.51 mm FR-4 core plus 35 µm copper where neighbouring cells share a copper island. Conductivities are 0.30 and 390 W/(m·K). Through-board conductance is core conductivity times cell area divided by thickness. Plated holes add an assumed 18 µm copper wall over the core thickness, distributed around each bore. Edges and hole walls lose no heat to air.

Each of five [branches per board](analyze.py) uses its calculated current. LED heat is I × Vf per device and resistor heat is I²R. All input power becomes heat, split equally between the two lands of each part. This omits optical escape, detailed package paths, nearby heat sources, wire conduction and local thermal feedback. The higher load uses a fixed adverse voltage shift. No heat sink or metal backing is credited.

## Checks

The 0.15 and 0.1 mm grids contain 186,718 and 420,052 nodes. Refinement changed the hottest LED pad by at most 0.25 °C, the hottest resistor pad by 0.46 °C and the peak sheet by 0.47 °C across the six cases. Results above use the finer grid. The largest relative solver residual was 9.4e-09. The largest relative difference between input and rejected heat was 9.1e-11. Both checks require errors below 10⁻⁶. These checks do not bound material or airflow uncertainty.

Run `uv run thermal.py` from the ring directory. The console shows front and rear coefficients, supply, three temperatures, board power, residual and heat error. Use `uv run thermal.py --write` to refresh the table after review.

Gerber ZIP SHA-256 `57c89506e187a53d1c4ee09b5d7875597f855be4de68fcf8aad663ff0edc542e`
