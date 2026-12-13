# Local temperatures on the FR-4 ring

**Keep both faces ventilated.** A two-layer FR-4 prototype looks plausible at the typical load with open airflow. The high-power stress with weak cooling requires a thermal test before continuous use. Temperatures below describe copper and board surfaces, leaving the LED junction and resistor film unqualified.

The model assumes 30 °C air around the ring. Each pair of coefficients describes front and rear heat loss in W/(m²·K), including convection and radiation. A front coefficient of 2 represents restricted cooling under a cover. All coefficients are scenarios. Check the actual mount and diffuser after thermal soak.

| Front / rear | Load | Input W | Hottest LED pad °C | Hottest resistor pad °C | Peak sheet °C |
|---|---|---:|---:|---:|---:|
| 10 / 10 | Typical | 3.59 | 51.2 | 51.4 | 51.5 |
| 10 / 10 | High | 5.71 | 62.2 | 67.1 | 67.4 |
| 5 / 5 | Typical | 3.59 | 68.2 | 68.4 | 68.5 |
| 5 / 5 | High | 5.71 | 89.3 | 94.3 | 94.5 |
| 2 / 10 | Typical | 3.59 | 63.3 | 63.5 | 63.6 |
| 2 / 10 | High | 5.71 | 81.5 | 86.4 | 86.7 |

Each pad column shows the highest mean over an individual solder land. The peak column includes both faces. Keep LED local ambient below 85 °C, establish junction margin to 110 °C separately and check resistor derating when its ambient exceeds 70 °C. See the [electrical assumptions and component data](performance.md).

## Calculation

The two sheets use [plotted copper and drills](fabrication/Gerbers.zip) on a 190 / 150 mm annulus. Each square cell conducts laterally through half the 1.51 mm FR-4 core plus 35 µm copper where neighbouring cells share a copper island. Conductivities are 0.30 and 390 W/(m·K). Through-board conductance is core conductivity times cell area divided by thickness. Plated holes add an assumed 18 µm copper wall over the core thickness, distributed around each bore. Edges and hole walls lose no heat to air.

Each [branch](analyze.py) uses its calculated current. LED heat is I × Vf per device and resistor heat is I²R. All input power becomes heat, split equally between the two lands of each part. This omits optical escape, detailed package paths, nearby heat sources, wire conduction and local thermal feedback. The higher load uses a fixed adverse voltage shift. No heat sink or metal backing is credited.

## Checks

The 0.2 and 0.125 mm grids contain 530,976 and 1,359,280 nodes. Refinement changed the hottest LED pad by at most 0.41 °C, the hottest resistor pad by 1.05 °C and the peak sheet by 1.09 °C across the six cases. Results above use the finer grid. The largest relative solver residual was 8.3e-09. The largest relative difference between input and rejected heat was 2.5e-11. Both checks require errors below 10⁻⁶. These checks do not bound material or airflow uncertainty.

Run `uv run thermal.py` from the ring directory. The console shows front and rear coefficients, supply, three temperatures, power, residual and heat error. Use `uv run thermal.py --write` to refresh the table after review.

Gerber ZIP SHA-256 `e2bb5d5dc984599a94fd7a64654478ae60c65e9e29cbc99ffe271f15f25248ab`
