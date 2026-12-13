# USB differential field check · Rev C

The [Rev C PCB](../../design/cam_io.kicad_pcb) has a 4.000 mm straight D+/D− pair with 0.270 mm traces and a 0.230 mm gap. The [field calculation and plot](results.md) give **90.0 Ω differential** averaged over nine stations. The centre gives 90.45 Ω on a finer mesh, with an estimated delay of 5.75 ps/mm. The design target for this 12 Mbit/s full-speed link is 90 Ω, following [TI’s TUSB121x layout guidance, rule 2.05](https://www.ti.com/lit/an/swca124/swca124.pdf#page=2).

The result describes just the straight pair. Three local effects matter for the first board.

- The 3.500 mm overlap near D1 gives 85.1–89.3 Ω at seven regular stations. The 1.237 mm and 0.850 mm overlaps near U1 give 104.3–107.6 Ω, with only one usable station on the shorter section. The three shortest branches have no clean sampling stations.
- In1.Cu ground covers 95.92% of the front track area in plan view. The uncovered 0.3323 mm² lies near J1. Its D− branch crosses behind D+ on B.Cu through two vias. The field estimate excludes this crossing and the connector launch.
- A6/A7 differ in route length by 5.630 mm and B6/B7 by 2.335 mm. Applying the straight-section delay throughout gives about 32.4 ps and 13.4 ps of skew. The A6/A7 length difference exceeds the 150 mil (3.81 mm) guideline in TI’s rule 2.04 for its TUSB121x transceiver. That comparison cannot establish the MCU link’s timing margin. Verify both cable orientations on hardware.

## Repeat after changing copper

Save a refilled board in KiCad. From this directory run the following with KiCad 10's Python bindings and [uv](https://docs.astral.sh/uv/).

```sh
uv run analyze.py
sha256sum ../../design/cam_io.kicad_pcb
```

Compare the board hash with the first line of [results.md](results.md) after its title. Set `KICAD_PYTHON` if the interpreter importing `pcbnew` differs from `/usr/bin/python3`. The analyzer uses pinned Python packages in its script metadata. `extract.py` opens the board read-only and uses KiCad's saved copper fills. If a zone has no saved polygons it tries a refill in memory. It never writes the board. Run `uv run analyze.py --output /tmp/cam-usb` for a scratch report.

## Geometry and materials

The [extractor](extract.py) reads fills, tracks, pad shapes and via lands on all four copper layers. The 2-D cross-sections use only F.Cu and its nearest reference, In1.Cu. The [analyzer](analyze.py) intersects the resulting polygons with transverse lines at 10% through 90% on each straight, parallel D+/D− overlap longer than 0.5 mm with 0.3–0.85 mm centre pitch. A station with another USB branch or a change of more than 3 µm from nominal width is excluded. Redundant contacts can give overlapping segment candidates near the receptacle. The lengths in the table are local overlaps and must not be summed. The separate pad-to-pad calculation uses shortest paths along trace centre lines. A single rear link on the B7 branch of D− runs between two vias, under D+. The length calculation verifies the rear endpoints and adds two board thicknesses for the via barrels on that path. Plane coverage includes the rounded track ends of front traces and excludes the rear bridge and pad area beyond tracks. The 2-D field solver samples front runs away from the three-dimensional connector launch.

| Input | Nominal value and basis |
| --- | --- |
| Board | 98 × 96 mm, 1.6 mm finished thickness, [JLC04161H-7628](https://jlcpcb.com/features/4-layer-pcb). Both inner planes carry GND. Confirm the stack at fabrication review. |
| Dielectrics | [Stack parameters](https://jlcpcb.com/impedance) give 210.4 µm prepreg at Dk 4.4 on each side of a 1.065 mm core at Dk 4.5. Only the top prepreg is solved at its physical thickness. Below the first plane, the model extends Dk 4.5 to the boundary and omits In2.Cu and B.Cu. |
| Copper | Rectangular sections, 35 µm for F.Cu and 15.2 µm for In1.Cu, preserving lateral gaps in the ground plane. |
| Solder mask | Dk 3.8, assumed 10 µm above traces and 30 µm in gaps. The [JLCPCB calculator guide](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator) gives 1.6 mil exterior copper and 0.6 / 1.2 mil mask. A separate case uses those values. |
| Outer region | Air above the mask. Grounded boundaries at ±6 mm laterally and 6 mm above and below the top prepreg, with a second solve at 9 mm. |

At constant centre pitch, narrowing both traces by 30 µm raises the centre estimate from 90.04 Ω to 97.31 Ω. Widening them by the same amount lowers it to 83.23 Ω. These sensitivity cases illustrate changes in a single parameter. Production tolerances, yield, etch taper, finish, via barrels, drill holes and three-dimensional pad geometry remain outside this estimate.

### Vias under J1

Use [JLCPCB’s solder mask plugging process](https://jlcpcb.com/capabilities/pcb-capabilities) for the two D− vias between contact rows and the other vias. The [artwork check](../../design/scripts/package.py) compares the plated drill file with both mask plots. It checks for closed mask on each face, drill diameter ≤0.50 mm and at least 0.35 mm from the drill edge to the nearest mask opening. The [Rev C audit](../../design/production/artwork-audit.txt) found 299 vias at Ø0.300 mm, with minimum clearances of 0.3629 mm front and 0.6358 mm back. J1’s four plated shell slots stay open for soldering. Review the [plugging map and order note](../../sourcing/README.md#via-plugging) and confirm [connector placement](../../sourcing/README.md#mechanical-checks-for-factory-review) with the assembler.

## Solver and checks

[The solver](electrostatics.py) solves the lossless 2-D electrostatic equation ∇·(ε∇V) = 0 using linear triangular elements on an interface-aligned grid. Edges expand geometrically into smooth regions. For each dielectric cell of size dx × dy the horizontal edge weights are ε·dy/(2dx), vertical weights ε·dx/(2dy). Each rectangular cell is split along a diagonal with zero edge weight. The sparse system solves one column for each signal excited at 1 V with the other grounded. The matrix of integrated field energies gives the per-metre Maxwell capacitance matrix C. The whole procedure repeats with relative permittivity 1 to obtain C₀.

For differential excitation e = [+½, −½], capacitances are cᵈ = eᵀCe and c₀ᵈ = eᵀC₀e. The quasi-TEM odd-mode estimate is **Zdiff = 1 / (c √(cᵈ c₀ᵈ))**, where c is vacuum light speed. The effective relative permittivity is cᵈ/c₀ᵈ. Mutual capacitance is −C₁₂, coupling is −C₁₂/√(C₁₁ C₂₂) and imbalance is 2|C₁₁−C₂₂|/(C₁₁+C₂₂). For non-symmetric sections this imposed excitation approximates the mode. Other copper is at AC ground in the nominal solve. Removing unrelated nets and all top returns in separate cases shows the dependence on those assumptions at the representative station.

Independent numerical checks include a parallel-plate capacitor, [the conformal mapping solution for coplanar strips](https://inspirehep.net/files/03e14ce6fd51aaadfde451b7d5ffbe56#page=162) in vacuum and three meshes on a representative board section. The independent zero-thickness strip benchmark uses w = 0.32 mm, gap g = 0.18 mm, k = g/(g + 2w), and Z = η₀ K(k) / K(√(1 − k²)). SciPy's elliptic integral takes the squared modulus. The solver also checks reciprocity, positive energy and mesh convergence. Displayed decimal places help compare runs. They do not represent fabrication accuracy.

## What still needs measurement

A short discontinuity can have high local impedance yet small propagation delay. The 2-D model cannot determine the eye diagram or the effect of connectors, duplicate contact branches, the ESD array, switching converters and servo cables together. It cannot establish EMC, ESD immunity or USB compliance. Follow the [USB and remote update checks](../../BRINGUP.md#qualify-the-remote-update-path) with servos disconnected. Check enumeration, sustained transfers and DFU write and readback in both plug orientations. Observe the USB waveform with a suitable differential probe. Once the [power and thermal checks](../power/README.md#bench-checks-before-loaded-motion) permit loads, repeat data transfers during relay switching and servo motion. Use laboratory EMC and immunity tests for compliance claims.
