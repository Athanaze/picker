# Rev E USB routing and boot checks

The two longest parallel sections of the [Rev E PCB](../design/cam_io.kicad_pcb) are close to the **90 Ω differential** design target. The connector escape, D− crossover and MCU pads need the most attention on the prototype. The [generated report](results.md) includes the board hash, sampled sections, sensitivity cases and separate routes for each plug orientation.

![Differential electric potential and impedance at regular sections of the routed USB pair](section.png)

| Section | Nominal 2-D estimate | Interpretation |
| --- | --- | --- |
| 4.000 mm near D1, 0.235 mm traces and 0.165 mm gap | 89.4 Ω mean, 87.9–92.1 Ω range | Seven of nine stations resolve a regular pair. Two intersect other copper on the USB nets. |
| 3.600 mm toward U1, 0.270 mm traces and 0.230 mm gap | 90.0 Ω | All nine samples are regular. |
| 3.263 mm at the wider U1 pitch | 97.0–101.8 Ω | Five regular samples. The pad and boot resistor junction require a 3-D model or measurement. |
| Two short sections near J1 | 117.0–123.9 Ω | Only three usable samples across the two sections. Treat these as warnings of a discontinuity. |

The script checks the mean of the longest section and one refined section against a project window of 81–99 Ω. **That check does not cover the complete link.** The 10 µm mesh gives 88.46 Ω at the representative section. Changing the width by ±30 µm at fixed centres gives 79.92–97.37 Ω, so a wider etched pair can leave the window. The calculation varies one parameter at a time and does not predict manufacturing yield.

## Plug orientation and timing

D+ stays on the front. D− uses a branched rear route with three vias in total. Each plug orientation traverses two barrels. The extra rear distance differs by orientation. In plan view In1.Cu ground covers 95.52% of the front trace area. In2.Cu covers 60.03% of the rear branch area, which includes the gaps in the plane around the signal vias. The coverage percentages describe projected copper, not return-current density.

The A6/A7 paths differ by 3.939 mm and the B6/B7 paths by 6.209 mm. Both exceed the 150 mil (3.81 mm) guidance for TI’s TUSB121x in [rules 2.04 and 2.05](https://www.ti.com/lit/an/swca124/swca124.pdf#page=2). We use that transceiver’s guidance as a comparison. WCH’s MCU is a different device.

Using the representative 5.72 ps/mm delay for every segment gives **22.5 ps and 35.5 ps estimated skew**. At 12 Mbit/s one bit lasts 83.33 ns. The larger estimate is 0.043% of that time. This is small on a bit-time scale, but signal edges are faster than the bit period. Reflections, common-mode conversion and the actual voltage margin cannot be inferred from that ratio. Test the cable in both orientations.

## PC17 boot circuit

The [extractor](extract.py) checks the assigned pad nets and component values for R1, R2, R3, SW1, J1, U1 and D1. A5 and B5 have separate 5.1 kΩ paths to ground. Both D+ contacts go to U1 pin 3 (PC17) and both D− contacts to pin 2 (PC16). The short connection to R3 puts 4.7 kΩ between D+ and the track to SW1. Pressing SW1 connects that resistor to 3.3 V. The normally open switch leaves the pull-up disconnected during ordinary operation.

This follows the CH32X035G8R6 download switch S4 and resistor R5 in the [WCH evaluation schematic, sheet 1](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/PUB/CH32X035SCH.pdf). The [evaluation board reference, §5](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/PUB/CH32x035%20Evaluation%20Board%20Reference-EN.pdf) describes holding the switch during power-up and releasing it for ISP. The [firmware](../../rev_d/firmware/src/board.c) leaves the internally paired PC10 and PC11 pins at their floating reset setting and uses the MCU’s switchable USB pull-up. A board net check cannot verify power-up sampling, enumeration or programming. Follow the [first installation and remote update procedure](../../rev_d/update/README.md) on an isolated board.

## Repeat after changing copper

Save the refilled board with KiCad 10. Run from this directory with [uv](https://docs.astral.sh/uv/) and KiCad’s Python bindings.

```sh
uv run analyze.py
sha256sum ../design/cam_io.kicad_pcb
```

Compare the SHA-256 with the first paragraph of [results.md](results.md). Set `KICAD_PYTHON` if the interpreter importing `pcbnew` differs from `/usr/bin/python3`. The script pins its numerical dependencies. The extractor reads saved zone fills or refills missing zones in memory. It never saves the PCB. Run `uv run analyze.py --output /tmp/rev-e-usb` for a separate report. Review this page’s summary after a geometry change.

## Scope of the calculation

[The analyzer](analyze.py) intersects the filled front copper and nearest reference with transverse lines at 10% through 90% of straight D+/D− overlaps longer than 0.5 mm with 0.3–0.85 mm centre pitch. It rejects stations with extra USB copper or widths differing by more than 3 µm from the track widths. Local overlaps can share copper and should not be summed. The separate length calculation splits trace centre lines at contact centres, junctions and vias on each layer. It finds shortest paths from U1 to the four J1 contacts and adds one board thickness per layer change. Ground coverage includes rounded trace ends and excludes portions of pads beyond the trace shapes.

| Model input | Assumption |
| --- | --- |
| Board | 98 × 96 mm, 1.6 mm finished, four copper layers. The extractor checks the recorded [JLC04161H-7628](https://jlcpcb.com/features/4-layer-pcb) thicknesses and dielectric values. Confirm the stack with the fabricator. |
| Dielectric | 210.4 µm prepreg, Dk 4.4. Beneath In1.Cu the model extends core material with Dk 4.5 to the boundary. In2.Cu and B.Cu do not enter the field solve. |
| Copper | Rectangular 35 µm F.Cu and 15.2 µm In1.Cu sections, including lateral breaks in the plane. Other nets are held at AC ground. |
| Solder mask | Assumed Dk 3.8, 10 µm above traces and 30 µm in gaps. One sensitivity case uses 1.6 mil exterior copper and 0.6 / 1.2 mil mask from [JLCPCB’s calculator guide](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator). |
| Boundary | Air above the mask. Grounded boundaries at ±6 mm horizontally and 6 mm above and below the prepreg. One case expands the boundary to 9 mm. |

[The solver](electrostatics.py) solves ∇·(ε∇V) = 0 on an interface-aligned mesh of linear triangular elements. It excites each conductor separately at 1 V with the other grounded. The integrated field energies give the Maxwell capacitance matrix C per metre. A second solve in vacuum gives C₀. For differential excitation e = [+½, −½], the two capacitances are cᵈ = eᵀCe and c₀ᵈ = eᵀC₀e. The lossless quasi-TEM estimate is **Zdiff = 1 / (c √(cᵈ c₀ᵈ))**, where c is vacuum light speed. Effective relative permittivity is cᵈ/c₀ᵈ. An imposed differential excitation only approximates the mode of an asymmetric pair.

The solver checks reciprocity, positive energy, a parallel-plate capacitor and a [closed-form vacuum coplanar strip benchmark](https://inspirehep.net/files/03e14ce6fd51aaadfde451b7d5ffbe56#page=162). It compares 20, 10 and 5 µm mesh steps at one representative station. The checks address numerical error. They cannot account for actual etch shape, material variation, ESD capacitance, the connector launch or via transitions.

## Bench checks

Start with actuator power disconnected. Check USB enumeration, sustained data transfer, ISP programming, readback and recovery in both cable orientations. Inspect D+/D− using a suitable differential probe, especially during attach and reset. Once the power stage has been qualified, repeat data transfers with relay switching and servo motion. This electrostatic screen does not establish USB compliance, an eye diagram, emissions, ESD or electromagnetic immunity.
