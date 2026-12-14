# Rev E5 servo converters and transient checks

**Bench target • 6.99 V per axis.** Assembly BOM 5 fits six 22 µF output ceramics per axis. With a 3 A load release at 9.9 V input and 400 kHz, the [last-pulse model](phase.md) leaves only **35 mV** to 7.4 V. A longer pulse or a motor returning energy can consume that margin. Treat 7.4 V as a provisional test ceiling until the servo vendor confirms permissible voltage, duration and current. The actual servos, harness and supply still need qualification. No full-torque or stall rating follows from this analysis.

## Follow one power path

The two [TPS56837HRPAR converters](https://jlcpcb.com/partdetail/TexasInstruments-TPS56837HRPAR/C22445513) each draw from the protected 12 V bus. Keep the two servo supplies separate. Motor current travels through the supply contacts. The MCU supplies a logic signal through a separate buffer.

| Function | Pan | Tilt | Value per converter |
|---|---|---|---|
| Converter → inductor → header | U3 → L1 → J5 | U4 → L2 → J6 | 4.7 µH |
| Input HF bypass | C21 | C29 | 100 nF, 50 V X7R |
| Input ceramics | C22, C23, C37, C38 | C30, C31, C41, C42 | 4 × 22 µF, 25 V X5R |
| BOOT to SW | C24 | C32 | 100 nF, 50 V X7R |
| Output ceramics | C25–C27, C39, C45, C46 | C33–C35, C43, C47, C48 | 6 × 22 µF, 25 V X5R |
| Output to FB, FB to AGND | R30, R31 | R38, R39 | 21.3 kΩ, 2 kΩ |
| Feedforward across upper resistor | C28 | C36 | 150 pF |
| SS to AGND | C40 | C44 | 100 nF |
| MODE to AGND | R55 | R56 | 10 kΩ, 1% |

C20 and C60 are shared input bulk storage. They cannot absorb energy at a servo header through a converter that has stopped switching.

## Current and heat limits

J2 carries up to **5 A total**. At 12 V this gives 60 W before cable, contact, protection and conversion losses. Even 90% conversion with no upstream drops would need 3.88 A at the jack for two 6.99 V, 3 A loads. Add 1 A of lights, about 67 mA for two 360 Ω coils at 12 V and 30 mA of overhead and the result is 4.98 A with almost no margin. Allowing for cable and board drop pushes that case over the limit. See the [shared power and thermal screens](README.md) for simultaneous cases. The input fuse cannot regulate the jack current. Use a current-limited source and enforce the shared budget.

The [TI data sheet, §§5.3–5.5, 6.3.2 and 6.3.6](https://www.ti.com/lit/ds/symlink/tps56837h.pdf) gives an 8 A IC rating. With 10 kΩ on MODE, the low-side **valley** trip has 6 / 7.2 / 8.5 A minimum / typical / maximum values. Add half the inductor ripple to estimate the average current at this trip. The separate high-side **peak** trip spans 12.75–17.25 A. These limits can exceed connector, cable and supply ratings by a large margin. A short on one rail can also collapse the common input. Neither rail has a programmed 3 A cutoff.

For [Cjiang FXL1050-4R7-M, C5359261](https://jlcpcb.com/partdetail/6172037-FXL1050_4R7M/C5359261), see the linked FXL series sheet pp. 5, 21 and 27. Inductance is 4.7 µH ±20% at 100 kHz, 1 V RMS. The 25 °C DCR maximum is 14 mΩ. The table lists 9.7 A at 20 °C rise and 11 A typical at 40 °C rise. It lists 13.2 A in the Isat column marked MAX and 15 A typical, with approximately 30% loss of inductance. Treat 13.2 A as a comparison point only. A guaranteed minimum hot saturation current and a part-specific bias curve remain unresolved. The winding and core must stay below the 125 °C total temperature limit. At 3.02 A RMS the 25 °C winding loss alone is up to 0.128 W. Hot copper, AC loss and core heating add to it.

## Setpoint, startup and supervision

R30 and R38 use the [Yageo 21.3 kΩ](https://jlcpcb.com/partdetail/YAGEO-RT0402BRD0721K3L/C852635) upper resistor. R31 and R39 use the [Vishay 2.00 kΩ](https://jlcpcb.com/partdetail/VishayIntertech-TNPW04022K00BEED/C844262) lower resistor. Both specify 0.1% and 25 ppm/°C. At 0.609 V, each lower resistor dissipates less than 0.187 mW even with a −0.25% resistance shift. The [TNPW0402 data sheet](https://www.vishay.com/docs/28758/tnpw_e3.pdf) lists 63 mW at 70 °C in standard mode.

For each resistor let `e = 0.001 + |ΔT| × TCR`. Evaluate `V = VFB × (1 + Rtop/Rbottom)` with opposite resistance deviations and VFB at the corresponding extreme. TI specifies 0.591–0.609 V over junction temperature in a 5 V continuous conduction test. Applying that interval to the 6.99 V target is a screening assumption. The bounds omit ground offset, FB bias, ageing, switching ripple and light-load behaviour.

| Divider condition | VFB | Minimum rail | Maximum rail |
|---|---:|---:|---:|
| Nominal | 0.600 V | 6.990 V | 6.990 V |
| 0.1% tolerance at 25 °C | 0.591–0.609 V | 6.873 V | 7.108 V |
| 0.1% tolerance and ±60 °C drift from 25 °C | 0.591–0.609 V | 6.854 V | 7.127 V |

The 60 °C delta represents components up to 85 °C even at a 30 °C room temperature. EN may float per TI Table 4-1. Both converters can start together. SS exceeds TI's 22 nF minimum. With 6 µA typical, `100 nF × 0.6 V / 6 µA ≈ 10 ms` for the reference ramp. Input capacitor inrush occurs independently. The [100 nF X7R BOOT capacitor](https://jlcpcb.com/partdetail/YAGEO-CC0603KRX7R9BB104/C14663) exceeds TI's 10 V minimum voltage rating.

PG supervises a broad window and inhibits the rail monitor during startup or faults. Its typical rising overvoltage threshold is 115% of target. OVP trips near 125% or 8.74 V here, with a typical 32 µs deglitch time for discharge. The [Eco-mode behaviour and fault protection](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=14) provide no reliable path to sink servo regeneration at 7.4 V. Remove power and investigate any excursion beyond the verified servo limits.

## Capacitance under bias

[TI Table 7-2](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=18) directs intermediate outputs to the next higher row. For 9 V it pairs 4.7 µH with four typical to ten maximum [TDK C3216X5R1V226M160AC](https://product.tdk.com/en/system/files/dam/doc/product/capacitor/ceramic/mlcc/charasheet/c3216x5r1v226m160ac.pdf) capacitors. The TDK bias graph suggests about 9–10 µF each at 7 V and 7–8 µF at 9 V. Retaining comparable effective capacitance is central to the internal compensation.

The installed [Samsung CL31A226KAHNNNE, C12891](https://jlcpcb.com/partdetail/13537-CL31A226KAHNNNE/C12891) is 1206, 22 µF ±10%, X5R, 25 V. Two manufacturer characterizations differ. Read graph 3 at 120 Hz, 0.5 V RMS in the [2016 sheet](https://www.components-store.kr/datasheets/54/CL31A226KAHNNNE.pdf) and the [2019 sheet](https://datasheet.octopart.com/CL31A226KAHNNNE-Samsung-Electro-Mechanics-datasheet-182024232.pdf). Estimate bank capacitance as `N × 22 µF × (1 + ΔC% / 100)`. The output bank has six parts per converter, the local input bank four. Rounded graph readings are approximate.

| DC bias | Bank | 2016 curve | 2019 curve |
|---|---|---:|---:|
| 6.85 V | Output | 80 µF | 63 µF |
| 7.0 V | Output | 79 µF | 61 µF |
| 7.4 V | Output | 75 µF | 58 µF |
| 9 V | Output, for TI comparison | 63 µF | 46 µF |
| 12 V | Input | 32 µF | 23 µF |
| 12.6 V | Input | 31 µF | 22 µF |

The six-part output bank falls between the typical and maximum reference banks on both 7 V and 9 V graphs. At 7 V the reference is roughly 36–40 µF typical and 90–100 µF maximum.

Use **60 µF nominal and 42–102 µF for sensitivity** per output. The lower estimate at 7.4 V is about 58 × 0.90 × 0.85 ≈ 44 µF. Use 42 µF to allow for graph reading and part variation. At 6.85 V, about 80 × 1.10 × 1.15 ≈ 101 µF rounds up to 102 µF. The high case may exceed the reference and the 42 µF low case has little reserve. The internal loop cannot be qualified from these graphs. Measure the installed bank and actual servo load, including its capacitance, and check loop response before full-load use. TI requires careful feedforward tuning above the reference maximum.

For each local input bank use 16 µF as a low case at 12.6 V, still above TI's 10 µF recommendation. All multipliers explore tolerance and temperature sensitivity. Bias, AC amplitude, age, frequency, temperature and lot effects are coupled. Neither limit is guaranteed. Keep X5R bodies at or below 85 °C.

## Ripple and feedback

Use TI equations 7–13 with `D ≈ Vout/Vin`, `ΔI = Vout(1−D)/(L f)`, `Ipk = Iout + ΔI/2`, `Irms² = Iout² + ΔI²/12`, `ΔVout ≈ ΔI/(8 f Cout)` and `fLC = 1/(2π√(L Cout))`. These 3 A per-axis comparisons omit ESR, ESL, coupling and control delay.

| Local VIN | f | L | Cout | ΔI p-p | Ipk | Irms | ΔVout p-p | fLC |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 V | 500 kHz | 4.70 µH | 60 µF | 1.24 A | 3.62 A | 3.02 A | 5.2 mV | 9.48 kHz |
| 12.6 V | 500 kHz | 3.76 µH | 42 µF | 1.66 A | 3.83 A | 3.04 A | 9.9 mV | 12.7 kHz |
| 10.5 V | 400 kHz | 5.64 µH | 102 µF | 1.04 A | 3.52 A | 3.01 A | 3.2 mV | 6.64 kHz |

500 kHz is typical. TI §6.3.12 allows frequency reduction beyond 62% duty and Eco mode skips pulses at light load. 400 kHz is a sensitivity case. At 12 V the input bank RMS estimate is `Iout √(D(1−D)) ≈ 1.48 A`, about 0.37 A per part for equal sharing. Output RMS is `ΔI/√12 ≈ 0.36 A` per bank, about 0.06 A per part. Both are below the lowest 500 kHz data points in Samsung graph 6 when shared equally. Measure hot spots because pad geometry affects sharing. At 16 µF input and 500 kHz, TI's input ripple estimate `Iout/(4 f Cin)` gives 94 mV p-p before parasitics and interaction between channels.

The [150 pF X7R](https://jlcpcb.com/partdetail/1946-0603B151K500NT/C1594) across Rtop follows TI's optional starting value. For the fitted divider, `fz = 1/(2π Rtop Cff)` is 49.8 kHz and `fp = 1/(2π (Rtop || Rbottom) Cff)` is 580 kHz. TI's 30 kΩ / 2.15 kΩ divider gives 35.4 and 529 kHz. Cff tolerance, bias and the different divider shift the phase boost. The internal D-CAP3 zero and complete loop gain are unavailable from these passive values. No phase margin has been established. Use [TI's feedforward tuning method](https://www.ti.com/lit/an/slva289c/slva289c.pdf) with measured crossover before changing Cff.

## Load release at peak inductor current

**Timing matters.** This section starts with the high-side switch already off. The [last-pulse sweep](phase.md) also checks earlier release times and finds higher peaks, including values above the provisional 7.4 V ceiling.

When the high-side switch turns off, assume the load disappears and the inductor discharges into its local bank. With peak current `Ipk = Iload + ΔI/2`, equating magnetic and capacitor energy gives `Vpeak = √(V0² + L Ipk² / C)`. The ngspice 47 deck below includes nominal low-side resistance, the 25 °C maximum winding resistance and illustrative 1 mΩ capacitor-bank ESR. The modeled freewheel interval ends at the first zero of inductor current.

| Case | V0 | Local VIN | Frequency | Load | L | C | Lossless peak | ngspice peak | First zero |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Nominal | 6.990 V | 12 V | 500 kHz | 3 A | 4.7 µH | 60 µF | 7.063 V | 7.063 V | 2.403 µs |
| High static | 7.127 V | 12.6 V | 500 kHz | 3 A | 5.64 µH | 42 µF | 7.245 V | 7.244 V | 2.761 µs |
| Low bus | 7.127 V | 9.9 V | 400 kHz | 3 A | 5.64 µH | 42 µF | 7.238 V | 7.237 V | 2.681 µs |
| Upper capacitance | 6.854 V | 12 V | 500 kHz | 2 A | 3.76 µH | 102 µF | 6.875 V | 6.874 V | 1.515 µs |
| Overload | 7.127 V | 12.6 V | 500 kHz | 5 A | 5.64 µH | 42 µF | 7.412 V | 7.408 V | 4.239 µs |

**The 5 A overload is simulation only. Do not apply it to a servo header.** A single converter could reach this current below its specified valley trip. That exceeds the 4 A male contact rating, and releasing it can exceed the provisional 7.4 V ceiling even at turn-off.

At 12.6 V input, the 3 A high-static case leaves about 48 µJ to 7.4 V. Release at the beginning of that same pulse reduces it to [23.5 µJ](phase.md). On the 9.9 V bus at 400 kHz the earlier release leaves only [10.9 µJ](phase.md#how-little-braking-energy-fits). These estimates exclude servo braking, further switch pulses, harness ringing and servo capacitance.

Run `python3 release.py` here to verify the fitted banks and all five cases. The script compares each peak with [phase.py](phase.py) at turn-off to within 2 mV. The timing model includes switching ripple and a 3 mA residual load. To run the high-static case separately, save the deck as `release.cir` and run `ngspice -b release.cir`. The high and low starting voltages before rounding are 7.1273605 V and 6.8537577 V. Ignore the waveform after the first current zero.

```spice
* First freewheel interval after release at peak inductor current
.param v0=7.1273605 vin=12.6 lval=5.64u cval=42u freq=500k load=3
.param peak='load + v0*(1-v0/vin)/(2*lval*freq)'
Vfree sw 0 0
Rls sw a 9.5m
Lcoil a b {lval} IC={peak}
Rw b rail 14m
Resr rail c 1m
Cout c 0 {cval} IC={v0}
.tran 2n 6u uic
.meas tran t_zero when i(Lcoil)=0 fall=1
.meas tran v_free max v(rail) from=2n to=6u
.end
```

TI's [SLVME27 transient model](https://www.ti.com/lit/zip/slvme27) is an encrypted PSpice library. Its release notes omit temperature dependence and UVP. The ngspice check here models only the passive release interval. It cannot establish closed-loop stability.

## Before connecting the servos

1. Review each channel against [TI §7.4](https://www.ti.com/lit/ds/symlink/tps56837h.pdf#page=22). Check short VIN bypass and SW paths, at least two PGND vias, one local AGND join and a quiet, separate output sense trace clear of SW. Review the RPA0010A split stencil apertures. The FXL1050 drawing specifies two 4.1 mm square lands at ±4.75 mm. EasyEDA's generic 3.5 mm squares at ±5.177 mm differ.
2. Start with a current-limited 12 V source and electronic loads. Scope both header voltages and PG during power-up, abrupt steps and releases at 1, 2, 2.5 and 3 A. Exercise one converter at a time before simultaneous cases within the input and thermal limits. Check low input, high input, warm boards and the actual cable. Record peak, minimum, settling, input current and temperature.
3. On a test assembly insert a small series injection resistor in the sense path ahead of the parallel Rtop/Cff pair as shown by TI's optional R5. Measure loop gain in continuous conduction on both rails with representative cable and capacitance. A project target is at least 45° phase and 6 dB gain margin. Separately examine light-load burst behaviour and any sustained ringing or dropout. Retune and repeat if needed.
4. Confirm the permissible servo voltage and current. Test reversals and braking unloaded before applying mechanical load, with probes at the distal servo plug. Stop if the voltage, current or temperatures exceed their limits. If returned energy is excessive, size an active clamp or energy sink from measured pulse energy and repeat stability, thermal and fault testing. Keep full-load use blocked until these measurements pass.
