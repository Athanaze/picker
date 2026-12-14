# Can the 12 V adapter run both axes?

The photographed adapter is marked **12 V, 5 A, 60 W**. This is the total supply for both servos, lights, relay coils and power losses. The two S2000ML photographs identify the model and maximum torque marking. They do not give input current, duration, safe braking energy or cable loss. A torque label alone cannot size the supply.

## Simultaneous 3 A example

Assume 3 A per axis at the 6.99 V target, or 7.13 V at the adverse feedback corner. The table gives current demanded from the adapter, with 95% to 90% efficiency and an assumed 0.10 Ω cable loop plus 0.108 Ω between the plug and converter. The adverse scenario uses 11.4 V and a 0.20 Ω cable loop. Each enabled light takes 0.5 A. The model includes two 360 Ω coils when the lights are on and a 30 mA reserve in every case.

| Load per servo | 12 V, lights off | 12 V, both lights on | Adverse, lights off | Adverse, both on |
|---|---:|---:|---:|---:|
| 3 A | 3.98–4.22 A | **5.13–5.37 A** | 4.53–4.82 A | **5.76–6.07 A** |

With both lights on, all four 3 A calculations exceed the adapter rating. With the lights off, the 12 V model still demands **5.45–5.78 A** if both motors reach 4 A simultaneously at the 6.99 V target. These loads are simulation inputs. Actual S2000ML current needs measurement. A real source may sag, limit or restart.

**Keep J3 and J4 unloaded for motor testing.** Neither firmware nor F1 allocates the 5 A budget. Use measured coincident current and thermal data to decide whether a separate light supply or a revised input stage is required. Changing the size of the power brick alone cannot address the jack, contacts, braking voltage or converter temperature.

## Checks and limits

| Study | Evidence |
|---|---|
| [Copper and temperature](thermal.md) | Four-layer DC and thermal meshes at 30 °C. The model checks cooling at the 6.99 V target, the high feedback corner and a 7.4 V stress condition. Read the component limits alongside the supply current. |
| [Input network](../entry/README.md) | 67 ngspice runs covering input ramp, reversed polarity, surge, bulk capacitor sharing and switching pulses. Always connect J2 with the supply off. |
| [Converters](filter.md) | Filter, capacitor bias, divider, power-good signal, current limit and five [ngspice load releases](release.py). The [phase sweep](phase.md) covers 21,816 cases plus 4 A and 300 kHz sensitivities. A separate 5 A output fault in the passive deck is for simulation only. |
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
python3 -m unittest test_capture
```

To recalculate the 3 A table or check another equal load, change the argument to `electrical`. Use the load of each servo. This checks steady power balance only.

```sh
python3 - <<'PY'
import screen
for case in ("bench", "bench_high"):
    for amps, lights in ((3, False), (3, True), (4, False)):
        currents = [screen.electrical(amps, lights, e, case)["input_A"] for e in (.95, .90)]
        print(case, amps, "A per servo, lights", lights, *(round(v, 2) for v in currents))
PY
```

## Stronger supply

**Keep Rev E3 at or below 5 A total.** A larger adapter can sustain a fault that would trip a smaller supply. At 6 A the [input heating model](thermal.md#would-a-6-a-supply-solve-the-problem) predicts 44% more contact heating than at 5 A for the same resistance. At the adverse 7.13 V feedback corner, 3 A per servo and both accessory loads can demand 6.07 A.

At 30 °C, 6.99 V, 3 A per servo, 12 V input and 95% efficiency with lights off, the [middle cooling model](thermal.md#both-servos-at-3-a-with-the-lights-off) gives 83.6 °C on the hottest servo header pad, above the connector’s 80 °C operating limit. Doubling the assumed heat transfer coefficient brings the estimate to 65.3 °C. Even that cooling gives a converter junction estimate above 150 °C when efficiency drops to 90%. The corresponding F1 pad estimates at 95% are 78.7 °C and 61.2 °C. Verify local fuse ambient, losses and airflow in the assembled enclosure. These predictions assume steady load. Real motion duty cycle remains unknown.

## Recording real motion

The [capture tool](capture.py) reads a synchronized CSV exported by the bench instruments. Keep the raw trace and select one powered interval, with this exact header and SI units.

```csv
time_s,jack_V,jack_A,pan_V,pan_A,tilt_V,tilt_A
```

Use signed current, positive into the board at the barrel and positive into each motor at the distal connector. Measure each voltage relative to its own return. Record the current probe bandwidth, offsets, sample interval, source limits, cable, mechanical load, ambient, temperature history, time spent at each peak and any supply clipping alongside the trace. Sample fast enough for braking spikes. Never use a handheld meter’s average to rule out brief peaks.

Run `python3 capture.py motion.csv` here. The output includes the highest simultaneous forward servo power, peak and RMS currents, voltage extremes, largest time gap and energy returned over the whole recording. Current and signed power are interpolated linearly between samples for RMS and energy respectively.

For each port, `largest_reverse_event` reports the contiguous interval of negative power with the most energy. It includes interpolated zero-crossing times, duration, energy and sample count. Look for warnings when a capture cuts off an event, contains fewer than three negative samples or has a sampling gap longer than half the event. Noise near zero can split events. Review the raw traces.

One pan or tilt event reaching [10.9 µJ](phase.md#how-little-braking-energy-fits) prompts review. This is the estimated headroom for one modeled release. Plug measurements alone cannot establish how much energy reaches the output capacitors. The tool also checks the marked jack current, male header rating and provisional servo voltage range. It cannot qualify the hardware. The [tests](test_capture.py) use synthetic data only. The board has no built-in current measurement.
