# Five-board alignment hoop and optional diffuser

The [alignment hoop](alignment.stl) joins the five sectors through their ten mounting holes. Start with the exposed LEDs and the short spacers. Try the [sample strip](coupon.stl) before printing the full cover. A diffuser can soften individual reflections on glossy objects, but it also costs light.

[See the soldering setup](../README.md#hold-the-boards-for-soldering) · [Wire the ring](../README.md#join-the-five-sections) · [Print the A4 template](../media/fit.pdf)

## Print one set

| Part | Exposed LEDs | Diffused light |
|---|---|---|
| [Alignment hoop](alignment.stl), Ø168 × 3 mm | 1 | 1 |
| Ø6 mm spacers, Ø3.5 mm bore | 10 × [3 mm](spacer-3.stl) | 10 × [12 mm](spacer-12.stl) |
| [Diffuser](diffuser.stl), Ø190 × 0.8 mm | Omit | 1 |
| M3 nylon screws, approximate under-head length | 10 × 12 mm | 10 × 22 mm |
| Nylon nuts and washers | 10 nuts and 20 washers | 10 nuts and 20 washers |

Print at 100% scale, broad face down, spacers upright, without supports. Leave room for a brim. Both configurations leave a 150 mm opening. Use rigid insulating material for the hoop and spacers. Commercial insulating spacers of the same dimensions also work. Keep all screw heads, washers, nuts and spacers within 6 mm diameter. Check thread engagement with the actual washers and nuts.

## Orient the five sectors

The hoop's five small scallops mark the gaps between boards. **Each board straddles the longer hole pair**, 57.70 mm centre to centre. The shorter pair, 41.67 mm apart, crosses a seam. The 3.6 mm printed holes sit on a 161 mm bolt circle and mate with 3.4 mm PCB holes. Check for shrinkage and curl before assembly.

[![Mounting order from the mat upwards with short spacers at left and diffuser option at right](../media/fasteners.svg)](../media/fasteners.svg)

The soldering setup uses the left-hand arrangement. Put the screw heads down on a flat heat-resistant mat. Use the teal hoop and ten short gold spacers as shown. Colours in these renders identify the parts.

| Hoop with all ten spacers installed | First two sections with pads facing up |
|---|---|
| [![Screw heads below the hoop support the fixture](../media/fixture.jpg)](../media/fixture.jpg) | [![Two sections fitted to the hoop with a gap at the notch](../media/first-boards.jpg)](../media/first-boards.jpg) |

[![Lower the final PCB over the two upright screws before fitting the last washers and nuts](../media/lower-board.jpg)](../media/lower-board.jpg)

1. With power disconnected, fit all screws loosely. Align each scallop to a seam. Keep the back accessible for the wire links.
2. The nominal gaps widen from 0.63 mm at the inner edge to 0.80 mm at the outer edge. Use thin removable shims if needed. Keep every board edge clear of its neighbour. Tighten gently in alternating positions around the hoop, then remove shims.
3. Check that spacers sit flat on the PCB and that wires have slack and separate strain relief. Support the assembly independently of its wires. The thin diffuser alone cannot hold the boards straight.

The short spacers keep the hoop close to the board to reduce clipping at short working distances. With the diffuser, 12 mm spacers give a nominal **11.3 mm gap** over 0.7 mm LEDs. The hoop goes on the subject side of the diffuser and leaves the region between radii 84 and 95 mm open.

## Compare diffusion

Print the 60 × 30 mm sample flat with steps up. From the test-hole end the 20 mm bands measure 0.6, 0.8 and 1.0 mm thick. Use natural translucent or lightly pigmented white ABS, solid fill and 0.2 mm layers including the first. Opaque white may block too much light. Hold each sample about 11 mm over the LEDs on an insulating support. Compare brightness, reflections, colour and dark seams at fixed exposure and white balance. If the middle band works well, use the same settings for the full diffuser. Frosted sheet cut to the same profile is another option.

Keep the perimeter open for cooling. Confirm temperatures with the final mounting and duty cycle. Remove a cover that curls, softens or sags toward the LEDs.

## Verify the geometry

From this directory, using FreeCAD 1.1 with its Python bindings, run

```sh
PYTHONPATH=/usr/lib/freecad/lib /usr/bin/python3 build.py --check --assembly ../ring.step
```

Omit `--check` to regenerate all five STLs. The script checks mesh closure, orientation, hole count, size and volume. Against the nominal KiCad STEP it checks the rotated neighbouring sector, M3 and spacer clearance, LED placement and optical gap. The closest component is 2.52 mm from a spacer. Using the exported substrate solid as the spacer seat gives a gap of 11.22 mm. Printing tolerances, thermal distortion and optical performance need physical checks.
