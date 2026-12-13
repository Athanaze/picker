# Optional ring light diffuser

Compare a bare ring and a sample at the intended working distance. Lock the camera exposure and white balance. Look for individual dots in reflections, shadows, brightness loss and colour shift. A diffuser may help with glossy objects. Its transmission and uniformity depend on the filament and surface finish.

## Print the sample first

Print [coupon.stl](coupon.stl) flat, stepped face up. The 60 × 30 mm strip has three 20 mm bands. From the hole end they are **0.6, 0.8 and 1.0 mm** thick. Check that an M3 screw passes the 3.6 mm hole. Hold each section about 8 mm above the LEDs using an insulating support.

Use natural translucent or lightly pigmented white ABS, solid fill, 0.2 mm layers including the first, no supports and the same settings for both parts. Opaque white can block too much light. If the middle band works well, print [diffuser.stl](diffuser.stl) flat at 100% scale. Its thickness is 0.8 mm, four layers. Use a bed with space for the 190 mm diameter and any brim. Check for curl before mounting. Frosted sheet cut to the same profile is an alternative if the print warps or scatters unevenly.

## Fit and test

With power disconnected, align the rounded notch with the XT60. The ring measures 190 mm outside and 150 mm inside. Four 3.6 mm holes lie on a 161 mm bolt circle at 45°, 135°, 225° and 315°. Use four M3 nylon screws with nuts, washers and separate 9 mm spacers. Keep hardware within a 6 mm diameter at the board. Tighten gently without bending the film or board.

* The nominal gap over a 0.7 mm LED is 8.3 mm. The KiCad STEP gives 8.215 mm if the spacers sit on the exported substrate solid. Verify the actual gap and ensure the cover cannot sag onto a component.
* The opening leaves 1.03 mm minimum clearance around a centred 20 × 11 mm mating housing. Check the actual cable moulding, latch and finger access. The notch interrupts the diffuser near the plug, so check for a bright spot there.
* Keep the perimeter open. Check temperature with the final mounting, cover and duty cycle. Remove the cover if it softens, sags or traps too much heat.

## Rebuild and verify

Run from this folder with FreeCAD 1.1 and its Python bindings. Adjust the library path for other installations. The check reads the binary STLs and verifies closed, oriented triangles, size, volume, through-holes and nominal assembly clearance.

```sh
export PYTHONPATH=/usr/lib/freecad/lib
/usr/bin/python3 build.py --check --assembly ../ring.step
```

Omit `--check` to regenerate both files. Edit `THICKNESS` and its expected STL height together for a different sample thickness.
