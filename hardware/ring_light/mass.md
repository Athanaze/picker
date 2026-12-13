# Added load on the camera arm

Planning estimates for the [two mounting options](diffuser/README.md). The static bending moment at the pitch pivot assumes the entire added load acts 50 cm horizontally from the axis. The camera, arm and any bracket attaching the hoop to the camera are **extra**.

| Ring | Five populated PCBs (g) | ABS (g) | Nylon (g) | Wiring (g) | Total (g) | N·m | kgf·cm |
|---|---:|---:|---:|---:|---:|---:|---:|
| Exposed | 37.3 | 14.3 | 3 | 12 | **66.6** | **0.326** | 3.33 |
| Diffused | 37.3 | 24.8 | 4 | 12 | **78.1** | **0.383** | 3.91 |

## Where the mass comes from

* One sector has 2100.1 mm² of board after drills and 1876.7 / 1989.6 mm² of front / back copper. The [Gerbers](fabrication/Gerbers.zip) and [KiCad stack](ring.kicad_pcb) give 5.87 g of laminate and 1.21 g of copper per sector at the assumed densities. Allow 0.38 g more per sector for mask, reflow solder and [components](fabrication/BOM.csv). Legend ink and surface finish are omitted.
* Closed STL volumes give 13.16 cm³ for the alignment hoop, 0.56 or 2.24 cm³ for ten spacers and 8.46 cm³ for the optional diffuser. Assume solid ABS. The optical test strip stays off the arm.
* Adjustable estimates in [mass.py](mass.py) use g/cm³ of 1.85 for FR-4, 8.96 for copper, 1.2 for mask, 7.4 for solder and 1.04 for ABS. Assume 18 µm via walls and 120 µm paste deposits with 50% metal by volume. Allow 15 mg per LED and 9 mg per resistor. Nylon includes ten screws, ten nuts and twenty washers. Wiring covers hand-soldered links, strain relief and moving cable.

**Weigh the finished assembly before mounting it.** Include the bracket and find the actual centre of mass. Add each mass in kg × 9.80665 m/s² × horizontal distance in metres to the existing [boom](../mechanical/cam_arm_hyperboloid/README.md) moment. Every additional 10 g at this reach adds 0.50 kgf·cm. Model the cable along its route and check balance, accelerations and continuous servo load separately. These estimates do not establish a safe payload.

Run `python3 mass.py --write` from the ring directory to regenerate, or `python3 mass.py` to verify offline.
