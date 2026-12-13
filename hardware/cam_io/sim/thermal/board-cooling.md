# Can the PCB cool itself at 30 °C?

**Start with Rev C on insulating standoffs with air reaching both sides.** Its four copper layers spread heat from the two servo converters. Keep the rear solder mask intact. Leave an open path for warm air to escape, and keep the underside clear of wiring bundles, foam and the robot deck. No change to the [order kit](../../design/production/cam_io_C_JLCPCB.zip) is needed for this setup.

The operating assumption is **30 °C air beside the board**. Check that temperature after the rest of the robot has warmed up. If the room is 30 °C and air inside the mount reaches 40 °C, use the [hotter study](README.md). A continuous current rating still requires [bench measurements](../../BRINGUP.md#2-controlled-12-v-tests).

[![Estimated regulator temperatures for the PCB, copper changes, a backing plate and airflow](cooling-30.svg)](cooling-30.svg)

## What the board already does

The [copper area calculation](coverage.py) takes the union of filled zones, pads and traces on the saved KiCad board. It subtracts all 366 drills and slots before measuring area. This leaves 9,278 mm² of material per face. The [artwork check](../../design/production/artwork-audit.txt) counts 183 ground vias connected directly to each of the two inner planes.

| Portion of available area covered | All copper | Ground alone |
|---|---:|---:|
| Component side | 90.3% | 79.2% |
| Each inner plane | 96.8% | 95.7% |
| Underside | **96.3%** | **93.1%** |
| Underside below U3 / L1 | 98.5% | 91.8% |
| Underside below U4 / L2 | 98.5% | 91.8% |

The converter regions are the two 25 × 20 mm rectangles in the [pad drawing](../../cooling/layout.svg). Using the entire outline including holes as the denominator gives 95.0% copper on the underside. Both conventions are in [coverage.json](coverage.json).

| Outer layers | Internal ground planes |
|:---:|:---:|
| [![Front and rear copper from fabrication data](../../media/copper.png)](../../media/copper.png) | [![Two internal planes and enlarged copper details](../../media/planes.png)](../../media/planes.png) |

Copper spreads heat across the board. Convection and radiation transfer it to the surroundings. With 4.36 W of heat and both faces at an effective surface heat transfer coefficient *h* of 10 W/(m²·K), the average surface rise must be about **23.5 °C**. The calculation is 4.36 / (2 × 0.009278 × 10). A perfectly uniform board would still have that rise in this model. The hottest regulator can run much hotter than the average surface. Doubling the amount of copper inside the existing outline adds no exposed surface area.

## How much headroom is there?

For comparison, each converter supplies a steady 1.5 A and each switched output carries 0.5 A. Both relays are energized. The reference case puts 0.444 W into each converter IC and 0.292 W into its inductor. At 90% efficiency and the upper output tolerance of 6.278 V, the pair dissipates 1.046 W per channel. At the nominal 6.014 V, the same efficiency implies 1.002 W. The efficiency tests use the upper voltage and keep the IC share of the heat and the input path losses fixed. The model estimates junction temperature from the hottest mean pad temperature and TI’s 34.8 °C/W board characterization parameter. The actual board and airflow can change that relationship. See the [loss assumptions](README.md#loss-assumptions).

- In open air at *h* = 10 on both faces, the hotter regulator reaches **102.5 °C**. Concentrating heat into the three power pins gives **104.8 °C**. The [TI recommended limit](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4) is 125 °C.
- At 92% efficiency the open-air estimate is **108.9 °C**. At 90% it rises to **126.5–129.6 °C** across the two pin assumptions. At [nominal output voltage](temperatures-30.md#effect-of-output-voltage) and 90% efficiency, the model gives **123.1–126.1 °C**. Both results leave too little margin for sustained operation without verification.
- At 1.25 A per servo with both lights still on, the equal-pin estimate falls to **88.1 °C** with component losses or **110.0 °C** at 90% efficiency.
- Restricting both faces to *h* = 5 raises the estimate to **127–130 °C** even with the component losses. Completely insulating the underside while leaving the top open gives **127.2 °C** with equal heat sharing across the pins.
- Doubling heat transfer on both faces to *h* = 20 gives **89.2 °C** with the component losses and **110.8 °C** at 90% efficiency. This is a sensitivity to airflow. It does not specify a fan, a standoff height or a guaranteed temperature.

Start the [bench sequence](../../BRINGUP.md) without servos. At each dummy-load step, log local air, case temperatures, DC power, mated plug voltage drop and ripple. Check the [other hot spots](temperatures-30.md#other-hot-spots), including the relay and USB regulator. During movement, log RMS and peak currents as well as the average. The steady model cannot establish the permissible peak or pulse duration. Check hot restart of the relays. Repeat with the real frame, cable routing and accessory duty cycle. A warm enclosure can impair both sides at once. If margin is poor, reduce simultaneous loads or move air across the board before considering a change in laminate.

## Which construction is worth paying for?

The [public JLCPCB calculator](https://cart.jlcpcb.com/) was checked on 13 December 2026 for five 98 × 96 mm FR-4 boards, 1.6 mm nominal, TG135, green mask, lead-free OSP, plugged vias and regular production. These are bare fabrication prices. The supplier has not reviewed an alternative board or confirmed its assembled price.

| Four-layer option | Five bare boards | Change from Rev C | Hotter junction in the foil comparison |
|---|---:|---:|---:|
| 1 oz outside, 0.5 oz inside · JLC04161H-7628 | $8.00 | — | 102.5 °C |
| 1 oz outside and inside · JLC041611-7628 | $24.93 | +$16.93 | 99.8 °C |
| 2 oz outside, 0.5 oz inside · JLC04162H-7628 | $44.20 | +$36.20 | 98.2 °C |

**Keep the current copper specification.** Raising the assumed surface heat transfer from 10 to 12 W/(m²·K) gives 98.2 °C with the current board, the same estimate as doubling outer copper at the original airflow. The foil calculations isolate in-plane conduction by doubling the effective inner or outer foil thickness while holding all other parameters constant. The actual alternative stackups would need new layout, voltage-drop, USB and assembly checks. The [two-assembly budget](../../sourcing/budget.md) is $64.26 before shipping and discounts. If all other charges stayed the same, heavier inner copper would take it to $81.19, and heavier outer copper to $100.46. Both exceed the [Swiss delivery budget](../../sourcing/switzerland.md) under the same freight and discount assumptions.

- **Solid rear plane.** Replacing the rear foil in the heat model with the actual In2 ground pattern gives 102.6 °C. Allowing every adjacent rear cell to conduct laterally through copper, even across electrical isolation gaps, gives 102.1 °C. Both are thermal experiments. A physical plane would need rerouting of the rear switching connections, USB D− crossover and other nets. A continuous sheet contacting those nets would short them. Preserve [TI’s short switching paths and broad ground returns](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=21).
- **Thicker outer copper.** J1 has a 0.20 mm annular ring around its plated USB-C shell slots. [JLCPCB’s 2 oz multilayer rule](https://jlcpcb.com/capabilities/pcb-capabilities) requires 0.254 mm. Do not select 2 oz with the existing Gerbers.
- **Aluminium or copper core.** [JLCPCB’s metal-core process](https://jlcpcb.com/pcb-fabrication/metal-core-pcb) specifies one circuit layer and unplated holes. Rev C uses four layers, 299 plated vias and 58 plated component positions including seven slots. That change would require a different electrical and mechanical design.
- **External spreader.** The existing [insulated aluminium accessory](../../cooling/README.md) is a separate option. It adds about 51 g of aluminium plus pads and fasteners. The model predicts a 4.8 °C drop at the hottest regulator but a 3.2 °C rise at the hottest relay pad. The air-cooled plate model allows heat to leave through the top PCB face and the outside of the plate. A plate connected to a cooler chassis would have a different boundary condition. Keep metal isolated from all solder joints and the live Q1 tab.

## Reproduce and interpret

The [30 °C solver](board_cooling.py) uses the [four-layer thermal network](thermal.py) and the actual filled PCB. For copper comparisons it keeps heat sources, dielectric and barrel conductances, stack spacing, solder mask assumptions and external cooling unchanged. In the rear plane experiment, all signal routing on the rear is replaced only in the thermal geometry. The continuous case idealizes lateral conduction while retaining the drill voids. Neither geometry is an electrically valid release. The blocked underside case has zero heat transfer on the rear, representing an insulating barrier. A metal mounting surface with a qualified thermal interface would behave differently.

See the [full calculations](board_cooling.json) and [temperature tables](temperatures-30.md). The main grid is 0.125 mm. Repeating five designs at 0.100 mm changed the ten peak estimates by at most 0.20 °C. This tests the grid only. Uncertainty in airflow, losses and package heat paths is greater. The audit checks power balance, mesh sensitivity, estimates based on the hottest lead of each regulator and the expected 10 °C ambient shift relative to matching 40 °C runs. With the same losses and cooling the model is linear in ambient. Real losses and airflow can change with temperature.

Run from this directory after the [reference study](README.md#reproduce). For an interrupted standalone study set `THERMAL_CACHE` to an existing scratch directory before starting and again on restart. Each completed configuration is saved there under a hash of the calculation inputs. The full qualification always recomputes every case.

```sh
uv run coverage.py
uv run board_cooling.py
python3 cooling_chart.py --write
python3 coverage.py --audit
python3 board_cooling.py --audit
python3 cooling_chart.py
```
