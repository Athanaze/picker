# Rev E power entry

Use a regulated, short-circuit protected 12 V supply with a 5 A maximum, a centre-positive 5.5 × 2.1 mm plug and a cable rated for that current. **Switch off the supply before inserting or removing the plug.** Confirm polarity, fit and continuity with the actual plug before connecting servos. Start on a current-limited bench supply with the accessory outputs open. Measure the voltage across J2, the voltage at each servo, and temperatures of the mating pair, fuse and Q1 as load increases.

The [G-Switch DC-005H-D020 drawing](https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/2209051730_G-Switch-DC-005H-D020_C5155559.pdf) specifies a 7 A, 35 V jack, 2.0 mm centre pin and 5.5 mm mating barrel. Pin 1 is positive. Both 2 and 3 are marked negative and go to ground. The mating plug and cable require their own current rating. F1 is a [Littelfuse 0458008.DR](https://www.lcsc.com/datasheet/lcsc_datasheet_2304140030_Littelfuse-0458008-DR_C187562.pdf) with nominal cold resistance 5.8 mΩ. At 5 A this dissipates about 0.15 W cold. Its 8 A rating allows thermal margin. The specified five-second maximum opening time applies at 20 A. **A fault on a 5 A supply can persist indefinitely without blowing F1.** Source protection is essential. Q1 provides reverse polarity protection. Its exposed tab is live on the fused input.

## Gate protection

D8 sits across Q1. The striped cathode (pin 1) goes to VIN at the MOSFET source. The anode (pin 2) goes to GATE. Inspect for marking **2WH** and polarity. The [BZT52B12](https://jlcpcb.com/partdetail/hongjiacheng-BZT52B12/C22395569) specifies 11.76–12.24 V at 5 mA and 25 °C, with a 500 mW package rating under the manufacturer's test conditions. The [original BZT52C12](https://jlcpcb.com/partdetail/hongjiacheng-BZT52C12/C19077410) specified 11.40–12.60 V and 350 mW. Both use the same SOD-123 lands.

The four added forced-clamp simulations combine the new test-voltage limits with the two extremes of R54 (2178 and 2222 Ω). The model gives |VGS| of 11.74–12.22 V and up to 52.7 mW sustained in D8 under this stress. A 21.5 V test source is **only a simulation stimulus**. The board input remains 12 V. During a normal 12 V ramp the diode current can be far below the 5 mA test point. The two new startup cases settle at −11.52 and −11.92 V. Keep the wider stress sweep and measure actual VGS before load tests.

## Reproduce the 67 ngspice cases

Run `python3 transients.py` here with ngspice on PATH. The script reuses the [shared decks](../../sim/power/), adjusts F1, C20, C60 and the Rev E input network, and compares against [the recorded measurements](transients.json). Use `--write` only when intentionally regenerating. Four hot-plug warnings and a load warning are expected.

| Test | Maximum modelled stress or result |
| --- | --- |
| 12 V rise in 2 ms, no loads, five gate cases | 2.501 A peak |
| Reversed 12.6 V, initially discharged | 24 µV magnitude on VIN at 3 ms |
| 12.6 V applied in 100 ns, four lead and component corners | 77–110 A peak, 14.44 V maximum VIN |
| Forced 21.5 V gate clamp test, nine cases | 13.56 V maximum gate-source magnitude |
| 48 switching-current scenarios | C20 1.225 A RMS, C60 1.254 A RMS in the high-load window |
| Same scenarios, unrestricted voltage source | 9.758 V minimum converter input, 5.306 A peak jack current |

The unloaded startup model combines the ceramic banks into 100 or 176 µF and uses two 100 µF polymers. It excludes converter startup and adapter current limiting. Hot-plug peaks illustrate the inrush hazard. The actual adapter ramp, contact bounce, cable inductance, contact losses and current limit require measurement.

The ripple model imposes 75% duty square current pulses rising from 1.5 to 3 A per converter, in phase or half a cycle apart at 400 or 500 kHz. It assumes 11.4 V through 300 mΩ total, 12 Ω of accessory loads, 200 Ω of coils and 16, 22 or 32 µF effective ceramic capacitance per converter. It sweeps polymer resistance and inductance with 80 and 120 µF capacitances to test unequal sharing. Each [RYHG35V100UF6×8](https://www.lcsc.com/product-detail/polymer-aluminum-capacitors_honor-elec-ryhg35v100uf6-8_C48970442.html) has a 2.25 A RMS rating at 100 kHz and 105 °C. Verify heating and waveforms in hardware. The imposed current model omits closed-loop regulation, inductor ripple and motor regeneration. The jack peak exceeds the adapter rating. These cases cannot qualify both servos and accessories for unrestricted simultaneous operation.
