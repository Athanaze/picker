# Can a warm relay switch back on?

**Hot restart needs a bench test.** At 11.4 V and 1.5 A per servo, the estimated margin at a 60 °C winding falls from +42 mV to −102 mV as the mated jack loop rises from 50 to 100 mΩ. That assumes a 100 mV transistor drop. A 300 mV drop consumes the remaining margin in both cases. See [all eight cases](results.md), including lighter loads and a 12.0 V source.

## Why the margin changes

[K1 and K2](../../../design/production/bom_jlcpcb.csv) are Songle SRD-12VDC-SL-A, C93716. The [Songle sheet, page 1](https://datasheet.lcsc.com/datasheet/pdf/9ddfe54b7529126320ff1ddcabf6bab7.pdf#page=1) gives 400 Ω ±10%, 0.36 W and pickup at up to 75% of 12 V at 20 °C. [Panasonic's relay guide, section 5](https://industry.panasonic.com/ap/en/products/control/relay/vehicle/usersguide) describes the increase in pickup voltage with winding resistance. Assuming constant pull-in current and 0.4%/°C for copper gives

`Vpickup(T) = 9.00 V × [1 + 0.004 × (T − 20 °C)]`

That gives 10.44 V at an assumed 60 °C winding. Songle gives no hot pickup guarantee here. The crossing temperature solves for zero margin under this assumption. It does not set an operating limit. The [board model](../../thermal/README.md) estimates pad temperatures. Coil temperature, local air and contact temperature need separate measurements.

[PB0 and PB1](../../../design/scripts/design.py) drive Q2 and Q3 through R22 and R24 (470 Ω), with R23 and R25 (10 kΩ) pulling their bases low. D6 and D7 clamp the coils. The [generic transistor simulation](../signals.cir) motivates the 0.10 V allowance. The [MMBT3904 sheet, page 1](https://datasheet.lcsc.com/datasheet/pdf/9335632bcfa83df8351353eab379720e.pdf#page=1) specifies 0.30 V maximum at 50 mA collector current and 5 mA base current at 25 °C. Those conditions differ from this board, so the second allowance tests sensitivity. GPIO current includes the pull-down current.

## Supply calculation

Start with one 0.5 A accessory on. Command both coils, then estimate protected VIN immediately before the second contact closes and again with both accessories on. Use the first voltage minus transistor drop for pickup. The second voltage concerns holding and supply sag. Both are DC estimates. Coil inductance, contact travel, bounce, adapter dynamics and load inrush require measurements.

`VIN = Vsource − Rseries × [0.030 A + Iaccessories + 2 × VIN / 360 Ω + 2 × Vservo,max × Iservo / (0.85 × VIN)]`

Use the [upper rail voltage](../budget.json), 85% efficiency and [thermal model](../../thermal/thermal.py) resistances. These are 200 mΩ cable loop, 50 or 100 mΩ [J2 mated loop](https://datasheet.lcsc.com/datasheet/pdf/781816078c0f2c3415b95730e83b719f.pdf), 15 mΩ F1, 30 mΩ Q1 and 10 mΩ copper. The jack values are scenarios. Counting both coils at their cold minimum resistance with the full bus applied conservatively estimates source loading for a warm restart.

## First board

1. Follow [controlled bring-up](../../../BRINGUP.md#2-controlled-12-v-tests) with a current-limited bench supply and dummy loads. Start small. Advance only after checking current, fuse and temperature margins. Measure the actual voltage drop across the mated jack loop separately from the cable.
2. At each qualified load, soak with both relays on until temperatures stabilize. Record local air, VIN, coil voltage across pins 4 and 2, transistor drop and both loaded outputs. If coil current can be measured separately, compare steady-state coil voltage divided by current with the cold resistance at known temperature to estimate winding rise.
3. Keep PWM at zero. Use the [armed control loop](../../../firmware/README.md) at 20 Hz. Change relay mask from 3 to 1, confirm K2 opens, then return to 3 while hot. Repeat with 3 → 2 → 3 for K1. Test 12.0 V first and then the lowest intended input. Scope the actual contacts via J3 and J4. Firmware reports commands only.
4. Stop on missed pickup, chatter, dropout, a reset or loss of thermal margin. Record supply dips and contact timing. Reduce simultaneous loads or wiring loss, then repeat. Confirm supplier approval for the intended DC load and inrush before using real accessories. The contact resistance test at 6 V DC does not establish DC switching life.

### Run both restart sequences

The [Linux bench helper](../../../host/relay_bench.py) runs both sequences, sets both PWM commands to zero and sends STOP at the end. It reports **commanded** states with monotonic timestamps. Record both actual contact voltages and coil behaviour on the scope. The board has no contact feedback.

From `hardware/cam_io`, preview without USB access.

```sh
python3 host/relay_bench.py
```

For a supervised bench run, disconnect both servos and all switches. Use only current-limited, known resistive dummy loads on the accessory outputs. Verify both isolated outputs first and keep power removal within reach. Close any other control client. Use the saved 24-digit camera serial in place of `CAMERA_UID`.

```sh
python3 host/relay_bench.py --uid CAMERA_UID --run-with-dummy-loads --prime-seconds 2
```

This energizes both outputs for the initial interval, opens and re-closes K2, then opens and re-closes K1. Each subsequent step lasts one second. The initial interval is limited to 1–60 seconds. It does not establish thermal equilibrium. Use measured temperatures to decide when to test a warm restart. The helper configures no switch trips and requires an idle controller with both servo rails present. Ctrl+C requests shutdown. Confirm both terminal voltages fall and cut power if the controller faults or a contact sticks.

## Reproduce

From this directory run `python3 screen.py --check` with the standard library. It checks the BOM part numbers, four driver cases, three overlapping settled bus voltages against the thermal results and all eight saved rows. Run `python3 screen.py` to regenerate [results.md](results.md). A match means the calculation reproduced its warnings.
