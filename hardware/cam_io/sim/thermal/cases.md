# Rev C heat sensitivity

## Converter losses at the test point

Both converters supply 1.5 A, each accessory draws 0.5 A and air is 40 °C. Both stages dissipate the same power. The 50 mΩ jack and all upstream heat sources are held constant. The estimates below distribute each regulator’s heat equally across its six pins. See [model and limits](README.md).

| Stage assumption | Loss per IC + inductor (W) | Hotter junction at h = 10 (°C) | At h = 20 (°C) |
|---|---:|---:|---:|
| Component loss model | 0.737 | 112.5 | 99.2 |
| 92% efficiency | 0.819 | 118.9 | 104.9 |
| 90% efficiency | 1.046 | 136.5 | 120.8 |
| 85% efficiency | 1.662 | 184.1 | 163.8 |

### Where this model crosses 125 °C

- At h = 10 W/(m²·K) the crossing occurs at **0.898 W per stage**, equivalent to **91.3%** at 6.278 V output.
- At h = 20 W/(m²·K) the crossing occurs at **1.106 W per stage**, equivalent to **89.5%** at 6.278 V output.

The calculation interpolates in dissipated watts between the component and 85% models. It keeps the IC share of the losses fixed and checks all 12 lead estimates against separate 90% and 92% solves within 0.001 °C. Real efficiency changes the input current, temperature, switching and loss distribution. The crossings have zero design margin. Do not use them as acceptance ratings.

## All thermal cases

The two accessories are both on or both off. The h column is effective surface heat transfer in W/(m²·K). Cases with a plate include its external face. The PCB column is the hottest front cell. U2, J2 and relay columns show the warmest mean pad of each part or pair. Only the last two columns estimate junction temperature. Bold readings reach or exceed the 125 °C recommendation.

| Case | A/axis | Lights | Air °C | h | Input A | Heat W | PCB °C | U2 | J2 | K1/2 | U3 °C | U4 °C |
|---|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `airflow` | 1.50 | On | 40 | 20 | 3.21 | 4.36 | 84.3 | 77.8 | 68.0 | 80.3 | 99.2 | 95.6 |
| `airflow_eff90` | 1.50 | On | 40 | 20 | 3.21 | 4.98 | 99.7 | 78.3 | 69.5 | 81.4 | 120.8 | 117.1 |
| `airflow_eff92` | 1.50 | On | 40 | 20 | 3.21 | 4.52 | 88.4 | 77.9 | 68.4 | 80.6 | 104.9 | 101.3 |
| `airflow_jack` | 1.50 | On | 40 | 20 | 3.25 | 4.91 | 86.5 | 78.1 | 82.6 | 83.0 | 101.3 | 96.2 |
| `airflow_low_efficiency` | 1.50 | On | 40 | 20 | 3.21 | 6.21 | 130.3 | 79.3 | 72.7 | 83.6 | **163.8** | **159.9** |
| `airflow_pins123` | 1.50 | On | 40 | 20 | 3.21 | 4.36 | 88.9 | 77.7 | 67.9 | 80.2 | 101.4 | 98.5 |
| `airflow_usb55` | 1.50 | On | 40 | 20 | 3.21 | 4.38 | 84.3 | 81.7 | 68.0 | 80.3 | 99.2 | 95.6 |
| `bench` | 0.50 | Off | 25 | 10 | 0.69 | 1.15 | 65.0 | 64.0 | 30.5 | 29.7 | 45.6 | 46.0 |
| `both` | 1.25 | On | 40 | 10 | 2.84 | 3.75 | 90.5 | 86.4 | 74.1 | 89.2 | 98.1 | 94.1 |
| `enclosed_half` | 0.50 | On | 40 | 5 | 1.77 | 2.48 | 97.5 | 96.5 | 72.3 | 95.7 | 80.4 | 77.9 |
| `enclosed_light` | 1.00 | On | 40 | 5 | 2.48 | 3.24 | 105.2 | 101.9 | 86.2 | 104.0 | 103.7 | 99.7 |
| `enclosed_motion` | 1.00 | Off | 40 | 5 | 1.38 | 1.74 | 91.2 | 90.2 | 60.5 | 57.2 | 88.0 | 87.9 |
| `first` | 0.25 | Off | 25 | 10 | 0.36 | 0.97 | 64.5 | 63.5 | 28.9 | 28.7 | 39.8 | 40.4 |
| `light_load` | 0.50 | On | 40 | 10 | 1.77 | 2.48 | 84.1 | 83.1 | 58.6 | 81.6 | 67.0 | 65.1 |
| `low_efficiency` | 1.25 | On | 40 | 10 | 2.84 | 5.35 | 131.7 | 90.7 | 82.8 | 96.1 | **159.2** | **154.8** |
| `motion` | 1.50 | Off | 40 | 10 | 2.09 | 2.69 | 88.7 | 83.0 | 60.6 | 53.7 | 103.6 | 102.2 |
| `one_amp` | 1.00 | On | 40 | 10 | 2.48 | 3.24 | 87.1 | 85.1 | 67.9 | 85.9 | 85.7 | 82.5 |
| `plate` | 1.50 | On | 40 | 10 | 3.21 | 4.36 | 97.6 | 92.5 | 80.8 | 96.4 | 107.7 | 106.1 |
| `plate_light` | 1.00 | On | 40 | 5 | 2.48 | 3.24 | 110.4 | 105.4 | 86.0 | 109.1 | 100.5 | 99.4 |
| `plate_pins123` | 1.50 | On | 40 | 10 | 3.21 | 4.36 | 97.6 | 92.5 | 80.7 | 96.3 | 108.1 | 106.9 |
| `restricted` | 1.25 | On | 40 | 5 | 2.84 | 3.75 | 111.4 | 105.6 | 95.4 | 110.2 | 119.2 | 114.2 |
| `restricted_plate` | 1.50 | On | 40 | 5 | 3.21 | 4.36 | 122.2 | 116.0 | 104.7 | 121.0 | **131.1** | **129.3** |
| `restricted_plate_pins123` | 1.50 | On | 40 | 5 | 3.21 | 4.36 | 122.1 | 115.9 | 104.6 | 120.9 | **131.4** | **130.0** |
| `restricted_target` | 1.50 | On | 40 | 5 | 3.21 | 4.36 | 122.5 | 109.9 | 106.2 | 117.5 | **137.4** | **131.1** |
| `restricted_target_pins123` | 1.50 | On | 40 | 5 | 3.21 | 4.36 | 127.2 | 109.8 | 106.1 | 117.3 | **139.7** | **134.3** |
| `restricted_target_usb55` | 1.50 | On | 40 | 5 | 3.21 | 4.38 | 122.7 | 114.2 | 106.3 | 117.7 | **137.5** | **131.3** |
| `room` | 1.25 | On | 25 | 10 | 2.84 | 3.75 | 75.5 | 71.4 | 59.1 | 74.2 | 83.1 | 79.1 |
| `stress` | 2.50 | On | 40 | 10 | 4.80 | 7.75 | 159.1 | 96.7 | 122.0 | 115.2 | **191.0** | **180.5** |
| `target` | 1.50 | On | 40 | 10 | 3.21 | 4.36 | 97.7 | 88.0 | 81.3 | 93.2 | 112.5 | 107.5 |
| `target_eff90` | 1.50 | On | 40 | 10 | 3.21 | 4.98 | 115.4 | 89.6 | 84.7 | 95.8 | **136.5** | **131.3** |
| `target_eff92` | 1.50 | On | 40 | 10 | 3.21 | 4.52 | 102.4 | 88.4 | 82.2 | 93.9 | 118.9 | 113.8 |
| `target_jack` | 1.50 | On | 40 | 10 | 3.25 | 4.91 | 101.9 | 89.1 | 98.4 | 97.8 | 116.6 | 109.3 |
| `target_low_efficiency` | 1.50 | On | 40 | 10 | 3.21 | 6.21 | 150.5 | 93.0 | 91.4 | 101.1 | **184.1** | **178.6** |
| `target_pins123` | 1.50 | On | 40 | 10 | 3.21 | 4.36 | 102.3 | 87.9 | 81.3 | 93.1 | 114.8 | 110.6 |
| `target_usb55` | 1.50 | On | 40 | 10 | 3.21 | 4.38 | 97.7 | 92.1 | 81.4 | 93.2 | 112.6 | 107.6 |
| `warm_jack` | 1.25 | On | 40 | 10 | 2.87 | 4.18 | 94.1 | 87.3 | 87.3 | 92.8 | 101.2 | 95.4 |

The suffix `pins123` concentrates chip heat into the three power pins. `jack` doubles the assumed contact loop resistance to 100 mΩ. `usb55` raises VBUS from 5.25 to 5.5 V. `low_efficiency` imposes 85% stage efficiency. See [numerical results](results.json) for each source, sink, mesh and heat balance.
