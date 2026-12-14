# K1 and K2 on Rev E3

**Keep both light outputs unloaded during motor qualification.** A hot relay can miss a command even below the shared 5 A ceiling. The controller has no contact feedback. Limit J3 and J4 to 0.5 A each at 12 V DC with resistive loads and stay within the [combined power and heat limits](README.md).

## Assembly check

[STEIPU G3F-12MV3, C771743](https://jlcpcb.com/partdetail/STEIPU-G3F12MV3/C771743) is the four-pin, normally open M version. [GEO 3F, printed pp. 29–33](https://datasheet.lcsc.com/datasheet/pdf/0bb13cc1f31e2f756ace3fa55a3c0dac.pdf?productCode=C771743) gives 10 A at 28 V DC resistive for the contact alone. The board limit remains 0.5 A. The manufacturer specifies −40 to +85 °C ambient. The winding can run hotter than the surroundings.

The check mirrors the bottom view on p. 33 to compare all eight holes with KiCad and the [supplier lands](../sourcing/easyeda_pads_cache.json). The two coil leads on each relay are 12 mm apart. Their line is 2 mm from COM and 12.2 mm from the normally open lead. Both KiCad footprints use 270° and both [assembly placements](../design/production/cpl_jlcpcb.csv) use 90°. The largest supplier-to-board lead error is 0.0002 mm.

| Function | KiCad pin | Supplier land | Connection |
|---|---:|---:|---|
| Normally open | 1 | 3 | J3 or J4 positive |
| Coil return | 2 | 5 | Q2 or Q3 collector, flyback diode anode |
| Common | 3 | 1 | F2 or F3 protected contact feed |
| Coil supply | 4 | 2 | VIN, flyback diode cathode |

The 2.2 mm lands have 1.4 mm plated holes and 0.40 mm nominal rings. The supplier hole matches the upper end of the drawing’s 1.3 mm +0.1 mm callout. Confirm finished hole tolerance and solder fill with the assembler. Check the 19.2 × 15.5 × 15.25 mm envelope, four leads and orientation on the first board. With all power and external wiring disconnected, verify that COM to NO is open.

## Drive and turn-off

At 23 °C each coil is 400 Ω ±10%, nominally 30 mA at 12 V. At 12.6 V and 360 Ω the DC upper estimate is 35 mA and 441 mW before transistor drop. A 100 mΩ contact at 0.5 A adds 25 mW. The [56 signal runs](interfaces.md) model 4.06–5.40 mA from PB7 or PB8, 22.99–34.75 mA through the coil, 69.31–97.76 mV across the transistor and up to 12.94 V at its collector.

The sheet gives 9 V maximum operate voltage and 0.6 V minimum release voltage at 23 °C. With 440 Ω, 0.6 V corresponds to 1.36 mA. The flyback model takes 0.62–6.22 ms to reach 3 mA and 0.85–8.44 ms to reach 1 mA after command removal. Inductance is assumed at 0.1–1 H. These are electrical decay times. Measure contact opening and bounce with the fitted diode before relying on the sheet’s 5 ms release or 10 ms operate values.

## Restart with a hot winding

The table tests closure of a second contact with the first drawing 0.5 A. Both coils are energized. The model estimates VIN before and after adding the second 0.5 A lamp. The calculation assumes 90% conversion, 30 mA reserve, 0.108 Ω board path plus cable and two 360 Ω coils for pessimistic supply sag. A separate sensitivity uses [approximately 0.4%/°C for copper](https://www.ia.omron.com/support/guide/17/further_information.html) and fixed pull-in current. The 9 V threshold rises to 10.33 V at 60 °C and 11.05 V at 80 °C. These are assumed winding temperatures, independent of the 30 °C ambient target.

Each margin pair subtracts 0.10 V / 0.30 V transistor drop from VIN before closure, then subtracts the estimated threshold. Negative margin flags possible missed pickup. Positive margin does not cover motor transients, hot cables or lamp inrush. **Over** rows exceed the 5 A ceiling and are unavailable as operating points.

| Source / cable / rail | Per servo | VIN before (V) | VIN after (V) | Input after | 60 °C margin (V) | 80 °C margin (V) |
|---|---:|---:|---:|---:|---:|---:|
| 12 V / 0.1 Ω / 6.99 V | 1 A | 11.60 | 11.49 | 2.45 A | +1.17 / +0.97 | +0.45 / +0.25 |
| 12 V / 0.1 Ω / 6.99 V | 1.5 A | 11.45 | 11.35 | 3.15 A | +1.02 / +0.82 | +0.30 / +0.10 |
| 12 V / 0.1 Ω / 6.99 V | 2 A | 11.31 | 11.20 | 3.87 A | +0.87 / +0.67 | +0.15 / -0.05 |
| 12 V / 0.1 Ω / 6.99 V | 2.5 A | 11.15 | 11.04 | 4.61 A | +0.72 / +0.52 | +0.00 / -0.20 |
| 12 V / 0.1 Ω / 6.99 V | 3 A | 11.00 | 10.88 | **5.37 A over** | +0.56 / +0.36 | -0.16 / -0.36 |
| 11.4 V / 0.2 Ω / 7.13 V | 1 A | 10.77 | 10.60 | 2.58 A | +0.33 / +0.13 | -0.39 / -0.59 |
| 11.4 V / 0.2 Ω / 7.13 V | 1.5 A | 10.52 | 10.36 | 3.38 A | +0.09 / -0.11 | -0.63 / -0.83 |
| 11.4 V / 0.2 Ω / 7.13 V | 2 A | 10.27 | 10.10 | 4.22 A | -0.16 / -0.36 | -0.88 / -1.08 |
| 11.4 V / 0.2 Ω / 7.13 V | 2.5 A | 10.00 | 9.82 | **5.12 A over** | -0.43 / -0.63 | -1.15 / -1.35 |
| 11.4 V / 0.2 Ω / 7.13 V | 3 A | 9.71 | 9.53 | **6.07 A over** | -0.72 / -0.92 | -1.44 / -1.64 |

## First-board checks

1. Leave the arm supported and use current-limited bench loads. With J3 and J4 disconnected, confirm both outputs clear at reset, disarm, USB loss and firmware update.
2. Test each channel separately using a resistive load within the available budget. Check the actual terminal voltage and drop, then check both only if measured demand permits.
3. At 30 °C ambient repeat after thermal soak at the lowest measured VIN. Scope coil voltage and contact voltage while commanding off, then on. Stop on chatter, missed pickup, delayed release, excess heating or supply limiting. Measure the intended lamp’s startup current separately.
Firmware drives PB7/PB8 high for on and clears both on disarm. A command confirms the requested state only. Firmware cannot enforce the input budget or detect a stuck contact.

Run `python3 sim/interfaces.py` then `python3 sim/relay.py` from the revision directory. After reviewing changes use `--write` on each in that order to refresh the saved results.
