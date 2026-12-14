# Rev E3 power entry

Use a regulated, short-circuit protected 12 V supply with a 5 A maximum, a centre-positive 5.5 × 2.1 mm plug and a cable rated for that current. **Switch off the supply before inserting or removing the plug.** Confirm polarity, fit and continuity with the actual plug before connecting servos. Start on a current-limited bench supply with the accessory outputs open. Measure the voltage across J2, the voltage at each servo, and temperatures of the mating pair, fuse and Q1 as load increases.

The [G-Switch DC-005H-D020 drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209051730_G-Switch-DC-005H-D020_C5155559.pdf) specifies a 7 A, 35 V jack, 2.0 mm centre pin and 5.5 mm mating barrel. Pin 1 is positive. Both 2 and 3 are marked negative and go to ground. The mating plug and cable require their own current rating. Q1 provides reverse polarity protection. Its exposed tab is live on the fused input.

## Input fuse

F1 is a [Littelfuse 0251007.NRT1L](https://www.littelfuse.com/assetdocs/littelfuse_fuse_251_253_datasheet.pdf?assetguid=f47a0bb7-8ede-4679-9646-7114c3787688). The 7 A PICO II part is rated for 125 V DC with a 300 A DC interrupt rating. Use the 18 August 2026 manufacturer sheet, pp. 1–3. The maximum opening time for this size at 14 A is **60 seconds**. The faster overload timing rows for smaller values do not cover the 7 A part. **A fault on the 5 A adapter can persist without blowing F1.** A protected, current-limited source is essential. Do not use this part as a 5 A cutoff or connect an unrestricted source.

The [supplier footprint](../sourcing/easyeda_pads_cache.json) has 12.00 mm measured lead pitch, despite the package name. Form the 0.64 mm leads for two 1.20 mm finished holes. Check the lead bends and solder fill. Wave solder after reflow. The JACK and FUSED pours connect both faces to the plated leads. The lead nearest the top edge connects to the jack. The other connects to the MOSFET drain.

| At 5 A | Resistance | Drop | Heating |
|---|---:|---:|---:|
| Nominal cold, also used for turn-on | 10.7 mΩ | 53.5 mV | 0.268 W |
| Estimate from nominal 102 mV at 7 A | 14.57 mΩ | 72.9 mV | 0.364 W |
| Warm allowance in the [heat study](../sim/thermal.md) and ripple cases | 18 mΩ | 90 mV | 0.450 W |

These values are estimates. Check F1 lead-to-lead drop, fuse temperature and local air temperature as load increases. With a 75% continuous design allowance at 25 °C, the reference current is 5.25 A. For 5 A continuous the manufacturer's ambient factor must be at least 5/5.25 = 95.24%. For 4.5 A it must be at least 85.72%. Apply the curve to air near F1, which may be hotter than the room. The mesh estimates pad temperatures only. A cooler room alone cannot establish the continuous current limit.

Nominal melting I²t is 10.4 A²s. The largest modeled cold ramp gives 0.00670 A²s and the worst hot connection gives 0.330 A²s. These model values do not establish pulse life, safe hot insertion or fault clearing. Confirm the adapter's protection, turn-on pulse, load cycle and cable temperatures on the bench.

## Gate protection

D8 sits across Q1. The striped cathode (pin 1) goes to VIN at the MOSFET source. The anode (pin 2) goes to GATE. Inspect for marking **2WH** and polarity. The [BZT52B12](https://jlcpcb.com/partdetail/hongjiacheng-BZT52B12/C22395569) specifies 11.76–12.24 V at 5 mA and 25 °C, with a 500 mW package rating under the manufacturer's test conditions. Use the SOD-123 footprint and confirm the cathode band in the placement preview.

Four of the nine forced-clamp simulations pair D8’s specified 5 mA test-voltage limits with the two extremes of R54 (2178 and 2222 Ω). The model gives |VGS| of 11.74–12.22 V and up to 52.7 mW sustained in D8 under this stress. A 21.5 V test source is **only a simulation stimulus**. The board input remains 12 V. During a normal 12 V ramp the diode current can be far below the 5 mA test point. The two startup boundary cases settle at −11.52 and −11.92 V. The other five clamp cases test sensitivity to a wider range of diode voltages. Measure actual VGS before load tests.

## Reproduce the 67 ngspice cases

Run `python3 transients.py` here with ngspice on PATH. The [script](transients.py) sets the Rev E3 component values for the input, gate and ripple tests and compares the results to the [saved simulation data](transients.json). Use `--write` only when intentionally regenerating. Four hot-plug warnings and a load warning are expected.

| Test | Maximum modelled stress or result |
| --- | --- |
| 12 V rise in 2 ms, no loads, five gate cases | 2.494 A peak |
| Reversed 12.6 V, initially discharged | 24 µV magnitude on VIN at 3 ms |
| 12.6 V applied in 100 ns, four lead and component corners | 75–106 A peak, 14.16 V maximum VIN |
| Forced 21.5 V gate clamp test, nine cases | 13.56 V maximum gate-source magnitude |
| 48 switching-current scenarios | C20 1.225 A RMS, C60 1.255 A RMS in the high-load window |
| Same scenarios, unrestricted voltage source | 9.719 V minimum at converter 1, 5.295 A peak jack current |

The unloaded startup model combines the two four-part input ceramic banks into 100 or 176 µF and includes two 100 µF polymers, C20 and C60. The output ceramics sit behind the converters. It excludes converter startup and adapter current limiting. Hot-plug peaks illustrate the inrush hazard. The actual adapter ramp, contact bounce, cable inductance, contact losses and current limit require measurement.

The ripple model imposes 75% duty square current pulses rising from 1.5 to 3 A per converter, in phase or half a cycle apart at 400 or 500 kHz. It assumes 11.4 V through 308 mΩ total, 12 Ω of accessory loads, a 200 Ω equivalent for the two nominal 400 Ω relay coils and 16, 22 or 32 µF effective ceramic capacitance per converter. It sweeps polymer resistance and inductance with 80 and 120 µF capacitances to test unequal sharing. Each [RYHG35V100UF6×8](https://www.lcsc.com/product-detail/polymer-aluminum-capacitors_honor-elec-ryhg35v100uf6-8_C48970442.html) has a 2.25 A RMS rating at 100 kHz and 105 °C. Verify heating and waveforms in hardware. The imposed current model omits closed-loop regulation, inductor ripple and motor regeneration. The jack peak exceeds the adapter rating. These cases cannot qualify both servos and accessories for unrestricted simultaneous operation.
