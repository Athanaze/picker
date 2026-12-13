# Rev C regulator temperatures at 30 °C

Regulator tables report the hotter of U3 and U4 in °C. Both servo channels carry 1.5 A and both switched outputs carry 0.5 A unless stated. Bold results reach or exceed the 125 °C recommendation. Treat these as warnings. Thermal shutdown and changing losses can invalidate extreme temperatures. See the [installation guidance](board-cooling.md) and [machine-readable results](board_cooling.json).

## Mounting and copper

The model column uses the component loss estimate. The other columns impose converter efficiency. All three assume equal heat flow to the six regulator pins. Surface coefficients include radiation. For the plate, the second coefficient is for its outside face.

| Configuration | Top / rear h in W/(m²·K) | Model | At 92% | At 90% |
|---|---:|---:|---:|---:|
| Rev C reference | 10 / 10 | 102.5 | 108.9 | **126.5** |
| In2 pattern on rear | 10 / 10 | 102.6 | 109.0 | **126.6** |
| Ideal rear continuity | 10 / 10 | 102.1 | 108.4 | **125.8** |
| Double outer foil | 10 / 10 | 98.2 | 104.1 | 120.4 |
| Double inner foil | 10 / 10 | 99.8 | 105.9 | 122.6 |
| Optional aluminium plate | 10 / 10 | 97.7 | 103.7 | 120.1 |
| Reduced cooling below | 10 / 5 | 110.8 | 117.5 | **136.0** |
| Insulated underside | 10 / 0 | **127.2** | **134.5** | **154.9** |
| Both faces restricted | 5 / 5 | **127.4** | **134.7** | **155.2** |
| More airflow | 12 / 12 | 98.2 | 104.4 | 121.5 |
| More airflow | 15 / 15 | 93.8 | 99.7 | 116.3 |
| More airflow | 20 / 20 | 89.2 | 94.9 | 110.8 |

## Pin distribution

These cases repeat the equal-pin estimates with all regulator heat split among GND, SW and VIN.

| Configuration | Model, all six | Model, three pins | 90%, all six | 90%, three pins |
|---|---:|---:|---:|---:|
| Rev C reference | 102.5 | 104.8 | **126.5** | **129.6** |
| Optional aluminium plate | 97.7 | 98.1 | 120.1 | 120.5 |
| Reduced cooling below | 110.8 | 113.3 | **136.0** | **139.4** |
| Both faces restricted | **127.4** | **129.7** | **155.2** | **158.4** |
| More airflow, h = 15 | 93.8 | 96.0 | 116.3 | 119.3 |

## Load changes on Rev C

Open faces with h = 10 and equal pin heat. The relay coils are off in the accessories-off case.

| Amps per servo | Two accessories | Model | At 90% |
|---:|---|---:|---:|
| 1.00 | On | 75.7 | 93.7 |
| 1.25 | On | 88.1 | 110.0 |
| 1.50 | On | 102.5 | **126.5** |
| 1.50 | Off | 93.6 | 117.5 |

At 1.50 A with both lights on, increasing the jack loop resistance from 50 to 100 mΩ raises the hottest J2 pad from 71.3 to 88.4 °C. The hotter converter reaches 106.6 °C under the component loss estimate.

## Effect of output voltage

At 1.5 A per servo and 90% efficiency, the tables use the upper output tolerance of 6.278 V. With both lights on, open faces and the nominal 6.014 V instead, the model gives 123.1 °C with six pins or 126.1 °C with three pins. That leaves little or no margin. This calculation varies both stages’ losses together in watts, with the same heat split and other sources unchanged. Interpolation of all 12 lead estimates in the equal-pin model reproduces the independent 92% solve within 0.001 °C.

## Other hot spots

Hottest mean pad temperatures in °C under the component loss model, at 1.5 A per servo and two 0.5 A accessories. These are copper temperatures. Measure local air for fuse derating and check the components themselves, including relay pickup after warmup.

| Configuration | J2 | F1 | Q1 | U2 | K1 or K2 |
|---|---:|---:|---:|---:|---:|
| Rev C reference | 71.3 | 70.9 | 71.0 | 78.0 | 83.2 |
| Optional aluminium plate | 70.8 | 69.9 | 69.7 | 82.5 | 86.4 |
| Reduced cooling below | 79.7 | 79.2 | 79.3 | 85.0 | 91.3 |
| Insulated underside | 96.2 | 95.7 | 95.7 | 99.8 | 107.5 |
| Both faces restricted | 96.2 | 95.7 | 95.6 | 99.9 | 107.5 |
| More airflow, h = 20 | 58.0 | 57.5 | 57.8 | 67.8 | 70.3 |

## Grid refinement

Both grid pitches use the same input powers. The differences measure numerical sensitivity to rasterization.

| Configuration | Model, 125 µm | Model, 100 µm | 90%, 125 µm | 90%, 100 µm |
|---|---:|---:|---:|---:|
| Rev C reference | 102.5 | 102.5 | **126.5** | **126.4** |
| In2 pattern on rear | 102.6 | 102.6 | **126.6** | **126.6** |
| Ideal rear continuity | 102.1 | 102.1 | **125.8** | **125.8** |
| Double outer foil | 98.2 | 98.1 | 120.4 | 120.2 |
| Double inner foil | 99.8 | 99.8 | 122.6 | 122.6 |
