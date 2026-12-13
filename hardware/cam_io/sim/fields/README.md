# USB differential field check

[Computed results and plot](results.md) for the camera board. Use the **longest uniform section** to judge the chosen geometry and inspect the narrower transitions separately. The comparison target is 90 Ω differential per [TI USB 2.0 board guidelines, rule 2.05](https://www.ti.com/lit/an/swca124/swca124.pdf). This is an engineering target for the short 12 Mbit/s full-speed link. The estimated impedance in a connector escape can be quite different from the nominal run.

## Repeat after changing copper

Save a refilled board in KiCad. From this directory run the following with KiCad 10's Python bindings and [uv](https://docs.astral.sh/uv/).

```sh
uv run analyze.py
sha256sum ../../design/cam_io.kicad_pcb
```

Compare the board hash with the first line of [results.md](results.md) after its title. Set `KICAD_PYTHON` if the interpreter importing `pcbnew` differs from `/usr/bin/python3`. The analyzer uses pinned Python packages in its script metadata. `extract.py` opens the board read-only and uses KiCad's saved copper fills. If a zone has no saved polygons it tries a refill in memory. It never writes the board. Run `uv run analyze.py --output /tmp/cam-usb` for a scratch report.

## Geometry and materials

The [extractor](extract.py) reads top and bottom fills, tracks, pad shapes and via lands. The [analyzer](analyze.py) intersects the resulting polygons with transverse lines at 10% through 90% on each straight, parallel D+/D− overlap longer than 0.5 mm with 0.3–0.85 mm centre pitch. A station with another USB branch or a change of more than 3 µm from nominal width is excluded. Redundant contacts can give overlapping segment candidates near the receptacle. The lengths in the table are local overlaps and must not be summed. The separate pad-to-pad calculation uses shortest paths along trace centre lines. A single rear link on the B7 branch of D− runs between two vias, under D+. The length calculation verifies the rear endpoints and adds two board thicknesses for the via barrels on that path. Plane coverage includes the rounded track ends of front traces and excludes the rear bridge and pad area beyond tracks. The 2-D field solver samples front runs away from the three-dimensional connector launch.

| Input | Nominal value and basis |
| --- | --- |
| Board | Two-layer 1.6 mm finished thickness. [JLCPCB capabilities](https://jlcpcb.com/capabilities/pcb-capabilities) give Dk 4.5 and ±10% thickness tolerance. |
| Copper | 35 µm rectangular conductor on each side, modelling 1 oz external copper. |
| Solder mask | Dk 3.8, 10 µm above top copper, 30 µm in top gaps. A thin blanket extends under the bottom copper. The 1.510 mm core accounts for both copper and cover layers. |
| Calculator sensitivity | The [JLCPCB calculator guide](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator) lists 1.6 mil exterior copper, 0.6 mil mask above copper and 1.2 mil mask between traces. A separate case uses those values. |
| Outer region | Air, with a grounded box extending 6 mm to either side and 6 mm above and below the laminate. A second solve moves this to 9 mm. |

The coupons are numerical cross-sections through the saved design. Copper shape, actual Dk and mask height vary in manufacturing. Width and Dk perturbations are illustrative, without a claim about production distribution or yield. Each width perturbation moves both sides of each signal trace at constant centre pitch. The bottom plane includes lateral openings present in the design. Via barrels, holes, surface finish, etch taper and three-dimensional pad geometry are omitted.

## Solver and checks

[The solver](electrostatics.py) solves the lossless 2-D electrostatic equation ∇·(ε∇V) = 0 using linear triangular elements on an interface-aligned grid. Edges expand geometrically into smooth regions. For each dielectric cell of size dx × dy the horizontal edge weights are ε·dy/(2dx), vertical weights ε·dx/(2dy). Each rectangular cell is split along a diagonal with zero edge weight. The sparse system solves one column for each signal excited at 1 V with the other grounded. The matrix of integrated field energies gives the per-metre Maxwell capacitance matrix C. The whole procedure repeats with relative permittivity 1 to obtain C₀.

For differential excitation e = [+½, −½], capacitances are cᵈ = eᵀCe and c₀ᵈ = eᵀC₀e. The quasi-TEM odd-mode estimate is **Zdiff = 1 / (c √(cᵈ c₀ᵈ))**, where c is vacuum light speed. The effective relative permittivity is cᵈ/c₀ᵈ. Mutual capacitance is −C₁₂, coupling is −C₁₂/√(C₁₁ C₂₂) and imbalance is 2|C₁₁−C₂₂|/(C₁₁+C₂₂). For non-symmetric sections this imposed excitation approximates the mode. Other copper is at AC ground in the nominal solve. Removing unrelated nets and all top returns in separate cases shows the dependence on those assumptions at the representative station.

Independent numerical checks include a parallel-plate capacitor, [the conformal mapping solution for coplanar strips](https://inspirehep.net/files/03e14ce6fd51aaadfde451b7d5ffbe56#page=162) in vacuum and three meshes on a representative board section. The zero-thickness strip benchmark uses w = 0.32 mm, gap g = 0.18 mm, k = g/(g + 2w), and Z = η₀ K(k) / K(√(1 − k²)). SciPy's elliptic integral takes the squared modulus. The solver also checks reciprocity, positive energy and mesh convergence. Displayed decimal places help compare runs. They do not represent fabrication accuracy.

## What still needs measurement

A short discontinuity can have high local impedance yet small propagation delay. The 2-D model cannot determine the eye diagram or the effect of connectors, duplicate contact branches, the ESD array, switching converters and servo cables together. It cannot establish EMC, ESD immunity or USB compliance. Check enumeration and sustained transfers in both plug orientations, observe the USB waveform with appropriate differential instrumentation, and repeat during representative simultaneous relay and servo loads. Use a laboratory EMC and immunity test for compliance claims.
