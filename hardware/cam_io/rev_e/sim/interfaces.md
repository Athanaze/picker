# Rev E5 signal checks

**Measure the actual servo input before loading the arm.** PA0 and PA1 drive two cascaded transistors per axis. Motor current comes from the [separate buck converters](filter.md). Each signal high comes through a 1.5 kΩ / 3.3 kΩ divider, then 220 Ω in series with the lead. At the 6.99 V target the open-circuit high is 4.81 V and the effective source impedance is about 1.25 kΩ. Receiver loading matters.

## PWM at the servo connector

[ngspice results](interfaces.json) for one representative buffer use an ideal 1,500 µs GPIO pulse in a 20 ms frame. The 48 ordinary cases combine four rail voltages, three MCU pull-up currents and the four [signal scenarios](../../sim/power/run.py). These span transistor gain 60–300, GPIO high 2.75–3.4 V, servo loads 10 kΩ–1 MΩ and cable/input capacitance 100 pF–2 nF. The scenarios pair selected values. They do not exhaust every combination.

| Rail | High at receiver | Pulse width at 2.5 V crossing |
|---|---:|---:|
| 6.85 V | 4.186–4.703 V | 1498.59–1500.53 µs |
| 6.99 V | 4.271–4.800 V | 1498.67–1500.54 µs |
| 7.13 V | 4.357–4.896 V | 1498.74–1500.55 µs |
| 7.40 V stress only | 4.522–5.081 V | 1498.88–1500.57 µs |

Low stays around 26–28 mV. Across those cases a 3.3 V crossing gives 1497.04–1500.48 µs. MCU pin current while high is 0.923–1.213 mA. Apply the [firmware clock error allowance](../firmware/README.md#allow-for-clock-error-when-setting-servo-limits) separately.

Eight additional cases use the weak driver, a 2 nF load and a 65 µA MCU pull-up assumption. Both receiver examples are hypothetical.

* A silicon diode to a stiff 3.3 V internal supply in parallel with the 10 kΩ input clips the high to 3.797–3.821 V. The diode conducts 0.350–0.630 mA. A clamp can inject current into the receiver supply.
* A 2 kΩ pull-down instead yields **2.897–3.130 V**, below the 3.3 V screening target. The script checks that this limitation remains visible. Neither 2.5 V nor 3.3 V is a verified servo threshold.

## Switches and relays

[WCH tables 3-13 and 3-14](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035DS0.PDF#page=29) give 0.7 V low and 1.8 V high limits at 3.3 V and weak pull-ups of 12, 30 and 65 µA. The model rolls these currents off over the final 100 mV. A representative dry contact from signal to ground on J7–J14 gives 0.311–0.359 V closed and about 3.30 V open. Closing reaches the low threshold in 0.130–0.235 ms. Release reaches the high threshold in 0.360–0.797 ms. Check contact bounce, broken wires and the configured NC mask separately.

PB7/PB8 driver current is 4.06–5.40 mA. With 10.2–12.6 V on the relay bus, 360–440 Ω coils and assumed inductances 0.1–1 H, the modeled winding reaches 23.0–34.7 mA just before turn-off. The collector peaks at 12.94 V or less. Decay to 3 mA takes 0.62–6.22 ms. Actual pickup and release depend on temperature and mechanical movement. Check warm pickup at the lowest measured 12 V bus voltage using the [first-board procedure](../../BRINGUP.md#accessories).

## Rail monitor and power order

U3 and U4 can pull the respective Q4/Q5 bases low. PB12 reads a low on SENSE_N only when both transistors conduct. With either rail missing it reads 3.30 V in steady state. With both good it reads 23–28 mV. Either injected PG fault with both supplies still present raises it above 3.29 V.

The [test circuit](interfaces.py) approximates PG with a 40 Ω closed switch, a 1 GΩ open switch and 5 pF at PB12. The first fault starts at 3.65 ms and the second at 3.82 ms. The first takes 0.19–0.22 µs from switch command to the high threshold. A later 10 ms ramp holds both PG switches closed until 64 µs past 90% of the target. SENSE_N stays high during inhibition and falls below 0.7 V after release. These imposed events isolate the transistors. Actual latency also includes [TI PG detection and delay](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=6) and firmware sampling. A separate 10 µs rail handover with both PG switches forced open stays above 2.55 V through the fitted voltage range. At 7.40 V stress it dips as low as **1.76 V**, inside the uncertain logic region. Check abnormal supply sequencing on hardware. Retain the firmware's 100 ms power qualification before arming.

Ten [power-order cases](../../sim/power/modes.cir) at 6.99 and 7.40 V keep PWM below 28 mV when the motor supply or logic is absent. They leave PG open and include a hypothetical input protection diode. With only pan powered, up to 62 µA at 6.99 V or 81 µA at 7.40 V can feed the unpowered logic rail through the monitor in this model. Measure VDD and injection current with USB disconnected. Scope both PWM pins during power transitions, boot, reset and ISP. A firmware stop can leave motor power live.

## Repeat

Run `python3 sim/interfaces.py` from Rev E5 using KiCad CLI 10 and ngspice 47. The script exports the schematic to a temporary netlist, runs the [28-pin fixture](../firmware/tests/netlist.py), checks assembly codes and pin connections for both axes and eight switches, and checks key firmware settings. It modifies the [shared signal deck](../../sim/power/signals.cir) in memory, then compares 56 signal runs and ten power-order runs with saved results. Use `python3 sim/interfaces.py --write` to refresh after reviewing changes.

These are generic transistor, contact and diode models. They omit motor noise, wiring ground shift, MCU reset transients, ESD events and receiver-specific maximum ratings. Confirm levels against servo ground at the far end of the actual cable during motion and braking.
