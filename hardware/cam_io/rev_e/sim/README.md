# Can the 12 V adapter run both axes?

The photographed adapter is marked **12 V, 5 A, 60 W**. This is the total supply for both servos, lights, relay coils and power losses. The two S2000ML photographs identify the model and maximum torque marking. They do not give input current, duration, safe braking energy or cable loss. A torque label alone cannot size the supply.

## Simultaneous 3 A example

Assume 3 A per axis for a sizing exercise. The table gives current demanded from the adapter, with 95% to 90% efficiency and an assumed 0.10 Ω cable loop plus 0.108 Ω between the plug and converter. The adverse scenario uses 11.4 V and a 0.20 Ω cable loop. Each enabled light takes 0.5 A. The model also accounts for the two coils and a 30 mA reserve.

| Voltage at converter | 12 V, lights off | 12 V, both lights on | Adverse, lights off | Adverse, both on |
|---|---:|---:|---:|---:|
| Rev E3 target 6.99 V, 7.13 V adverse | 3.98–4.22 A | **5.13–5.37 A** | 4.53–4.82 A | **5.76–6.07 A** |
| Hypothetical 7.40 V | 4.23–4.49 A | **5.39–5.65 A** | **4.73–5.04 A** | **5.97–6.30 A** |

A deficit means the requested load cannot be counted on. A real source might sag, limit or restart. At 7.4 V, simultaneous 4 A peaks require 59.2 W just for motion. At 95% conversion that already needs 62.3 W, even neglecting all upstream losses. The 3 A and 4 A cases are hypothetical. Neither is a measured S2000ML current. A step-down converter can supply more current on the lower-voltage side while losing some input power.

**Keep J3 and J4 unloaded for motor testing.** Neither firmware nor F1 allocates the 5 A budget. Use measured coincident current and thermal data to decide whether a separate light supply or a revised input stage is required. Changing the size of the power brick alone cannot address the jack, contacts, braking voltage or converter temperature.

## Checks and limits

| Study | Evidence |
|---|---|
| [Copper and temperature](thermal.md) | Four-layer DC and thermal meshes at 30 °C. The scenarios include both the fitted voltage and 7.4 V. Read the component limits alongside the supply current. |
| [Input network](../entry/README.md) | 67 ngspice runs covering input ramp, reversed polarity, surge, bulk capacitor sharing and switching pulses. A live insertion produces high modeled inrush. |
| [Converters](filter.md) | Filter, capacitor bias, divider, power-good signal, current limit and five [ngspice load releases](release.py). The [phase sweep](phase.md) covers 21,816 cases plus larger loads and longer switching pulses. |
| [PWM and sensing](interfaces.md) | 56 signal and 10 sequencing cases including pin, source and firmware checks, receiver loading and independent power-good faults. |
| [Relay pickup](relay.md) | Coil voltage, driver headroom, contact wiring and hot-restart sensitivity. Verify physical switching at low line. |
| [USB fields](../fields/README.md) | Electrostatic cross sections using the actual board. This does not qualify USB signal integrity or emissions. |

## Repeat

From here run the following to compare simulations to the recorded data. For a complete mesh solve see the [thermal commands](thermal.md#repeat).

```sh
python3 audit.py
python3 ../entry/transients.py
python3 release.py
python3 phase.py
python3 interfaces.py
python3 relay.py
```

To recalculate the 3 A table or check another equal load, change the argument to `electrical`. Use the load of each servo. This checks steady power balance only.

```sh
python3 - <<'PY'
import screen
for case in screen.CORNERS:
    for lights in (False, True):
        currents = [screen.electrical(3, lights, e, case)["input_A"] for e in (.95, .90)]
        print(case, "lights", lights, *(round(v, 2) for v in currents))
PY
```

## Stronger supply

The [RS PRO 904-8480](https://ch.rs-online.com/web/p/steckernetzteile/9048480) lists 12 V DC, 6 A and a center-positive 5.5 × 2.1 × 10.5 mm tip. It is a comparison candidate only. The [higher-current analysis](thermal.md#would-a-6-a-supply-solve-the-problem) finds 44% more contact heating at 6 A than at 5 A with the same resistance. The adverse 7.40 V case with lights can exceed even 6 A. Do not raise Rev E3's 5 A input ceiling. A higher release rating would require measured plug resistance, fault protection, fuse derating, further thermal validation and a corresponding revision to the markings and instructions.

At 30 °C, 6.99 V, 3 A per servo, 12 V input and 95% efficiency with lights off, the [middle cooling model](thermal.md#both-servos-at-3-a-with-the-lights-off) gives 83.6 °C on the hottest servo header pad, above the connector’s 80 °C operating limit. Doubling the assumed heat transfer coefficient brings the estimate to 65.3 °C. Even that cooling gives a converter junction estimate above 150 °C when efficiency drops to 90%. The corresponding F1 pad estimates at 95% are 78.7 °C and 61.2 °C. Verify local fuse ambient, losses and airflow in the assembled enclosure. These predictions assume steady load. Real motion duty cycle remains unknown.

## Recording real motion

The [capture tool](capture.py) reads a synchronized CSV exported by the bench instruments. Keep the raw trace and select one powered interval, with this exact header and SI units.

```csv
time_s,jack_V,jack_A,pan_V,pan_A,tilt_V,tilt_A
```

Use signed current, positive into the board at the barrel and positive into each motor at the distal connector. Measure each voltage relative to its own return. Record the current probe bandwidth, offsets, sample interval, source limits, cable, mechanical load, ambient, temperature history, time spent at each peak and any supply clipping alongside the trace. Sample fast enough for braking spikes. Never use a handheld meter’s average to rule out brief peaks.

Run `python3 capture.py motion.csv` here. The output includes the highest simultaneous forward servo power, peak and RMS currents, voltage extremes, largest time gap and energy returned over the whole recording. Current and signed power are interpolated linearly between samples for RMS and energy respectively.

For each port, `largest_reverse_event` reports the contiguous interval of negative power with the most energy. It includes interpolated zero-crossing times, duration, energy and sample count. Look for warnings when a capture cuts off an event, contains fewer than three negative samples or has a sampling gap longer than half the event. Noise near zero can split events. Review the raw traces.

One pan or tilt event reaching [10.9 µJ](phase.md#how-little-braking-energy-fits) prompts review. This is the estimated headroom for one modeled release. The plug current alone cannot tell how much energy the board absorbs. The tool also checks the marked jack current, male header rating and provisional servo voltage range. It cannot qualify the hardware. The [tests](test_capture.py) use synthetic data only. The board has no built-in current measurement.
