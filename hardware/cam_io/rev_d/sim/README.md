# Rev D power and interface checks

**Keep both faces exposed to moving air. Measure actual efficiency and temperature before sustained operation with both servos and lights.** At 30 °C local air the estimated peak junction temperature of the hotter TPS54302 is 102.5 °C under the reference losses. It rises above [TI's 125 °C operating limit](https://www.ti.com/lit/ds/symlink/tps54302.pdf#page=4) at 90% stage efficiency or under restricted cooling. These are engineering estimates. The servo current waveform, real airflow and assembly temperatures are unknown.

## Heat at 30 °C

Both 12 V outputs carry 0.5 A unless marked off. Current is steady per 6 V channel. The assumed coefficient *h* in W/(m²·K) combines heat transfer to the surroundings on each face. Actual air speed cannot be inferred directly from *h*. Reference losses come from the common [thermal model](../../sim/thermal/README.md#loss-assumptions).

| Per servo | Condition | h | Board peak °C | Hotter converter junction estimate °C |
|---:|---|---:|---:|---:|
| 0.50 A | Lights off | 10 | 67.1 | 51.1 |
| 1.00 A | Reference | 10 | 77.1 | 75.8 |
| 1.25 A | Reference | 10 | 80.5 | 88.1 |
| 1.50 A | Reference | 10 | 87.8 | 102.5 |
| 1.50 A | Restricted cooling | 5 | 112.5 | **127.4** |
| 1.50 A | 90% efficiency | 10 | 105.5 | **126.5** |
| 1.50 A | 90% efficiency, three power pins carry the IC heat | 10 | 111.8 | **129.6** |
| 1.50 A | 90% efficiency with better cooling | 15 | 95.2 | 116.3 |

The [calculation](screen.py) uses saved Rev D copper, drilled barrels, board outline and pad positions. It retains the conservative USB logic heat allowance of 0.323 W for U1 and 0.202 W for U2 to isolate layout effects. Those are assumed heat sources, not measured WCH dissipation. The hottest PCB point can be away from the servo converters. Both the 1.5 A reference and 90% rows above use the finer 0.100 mm grid. Their estimated junction temperatures changed by less than 0.2 °C from the 0.125 mm grid. This measures numerical sensitivity only. The temperature estimate uses the hottest mean regulator pad temperature plus 34.8 °C/W times chip dissipation. Review [all cases and source hashes](thermal.json).

## DC copper

The [three grid runs](copper.json) use the original high-current screen with the ground probe moved to U1.7. With 4.70 A at the entry and 2.50 A per servo the fine grid gives 213 mW in copper, at most 30.81 mV from jack to converter and at most 3.64 mV from feedback takeoff to output header. Header ground differs from U1 ground by up to 1.30 mV. This is a DC stress calculation. It sets no continuous load rating.

## WCH interface simulation

[interfaces.py](interfaces.py) checks the electrical changes against Rev C and runs the existing [circuit models](../../sim/power/signals.cir) in ngspice. It tests the WCH PA0/PA1 PWM drivers, PB7/PB8 relay drivers, one representative switch channel and the common rail monitor. The 12 combinations apply the nominal, low, high and weak-drive assumptions to 12, 30 and 65 µA MCU pull-ups with a linear roll-off near 3.3 V. The [WCH electrical tables 3-13 and 3-14](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035DS0.PDF#page=27) give 0.7 V and 1.8 V input limits at 3.3 V. The PB outputs are characterized at 6 mA and 10 mA.

| Quantity | Range from [ngspice](interfaces.json) |
|---|---:|
| Switch voltage closed | 0.311–0.360 V |
| Switch voltage open | 3.299–3.300 V |
| Close / release threshold delay | 0.130–0.236 ms / 0.360–0.798 ms |
| MCU relay drive current during hold | 4.06–5.40 mA |
| Buffered PWM high under assumed load | 4.29–5.18 V |
| Buffered pulse from an ideal 1500 µs command | 1499.14–1500.58 µs |

The pulse test isolates the transistors and cable. MCU clock error adds a separate [timing allowance](../firmware/README.md). The models use generic transistor parameters and an ideal dry contact. Check the actual switch module, servo threshold, open cable, [warm relay pickup](../../sim/power/relay_pickup/README.md), inrush and disconnects. Previous power-stage simulations remain reference evidence for the unchanged topology. They were not repeated with a vendor switching model for Rev D. [USB fields](../fields/README.md) are a separate 2-D check. Neither simulation measures radiated emissions, ESD immunity or ground bounce during motor commutation.

## Repeat

Run from this directory with ngspice on PATH, uv and KiCad's Python module. Set `KICAD_PYTHON` if necessary. The thermal run stages the common solvers in a temporary directory. It leaves the previous board and simulations unchanged.

```sh
python3 interfaces.py
uv run screen.py
python3 audit.py
```

Run `python3 interfaces.py --write` only to update the reference results after reviewing changed assumptions. Thermal warnings remain visible even when the source and convergence checks pass.
