"""Build the optional ring diffuser and a stepped material coupon in millimetres."""
from pathlib import Path
from collections import Counter
import argparse
import math
import struct

import FreeCAD as App
import Part
import MeshPart

V = App.Vector
OUT = Path(__file__).resolve().parent
THICKNESS, GAP = 0.8, 9.0
FASTENERS = tuple(V(80.5 * math.cos(math.radians(a)), 80.5 * math.sin(math.radians(a)), 0)
                  for a in (45, 135, 225, 315))


def check(valid, message):
    if not valid:
        raise ValueError(message)


def ring():
    plate = Part.makeCylinder(95, THICKNESS).cut(Part.makeCylinder(75, THICKNESS))
    # The curved lip leaves the LED centreline behind the diffuser.
    opening = Part.makeBox(24, 30, THICKNESS, V(-12, 65, 0))
    plate = plate.cut(opening.common(Part.makeCylinder(89.1, THICKNESS)))
    edges = [e for e in plate.Edges if abs(e.Length - THICKNESS) < .0001
             and abs(abs(e.CenterOfMass.x) - 12) < .0001]
    check(len(edges) == 4, "Notch corner count")
    plate = plate.makeFillet(1.5, edges)
    for c in FASTENERS:
        plate = plate.cut(Part.makeCylinder(1.8, THICKNESS, c))
    return plate.removeSplitter()


def coupon():
    # A single connected stepped strip. The screw test hole marks the thin end.
    strip = Part.makeBox(60, 30, .6)
    strip = strip.fuse(Part.makeBox(40, 30, .2, V(20, 0, .6)))
    strip = strip.fuse(Part.makeBox(20, 30, .2, V(40, 0, .8)))
    return strip.cut(Part.makeCylinder(1.8, 1, V(5, 5, 0))).removeSplitter()


def fit(plate):
    installed = plate.copy()
    installed.translate(V(0, 0, GAP))
    check(abs(installed.BoundBox.ZMin - .7 - 8.3) < 1e-5, "LED air gap")
    # Sweep a conservative rectangular plug through the cover from the PCB.
    for w, d in ((16, 8.1), (20, 11)):
        plug = Part.makeBox(w, d, 32, V(-w / 2, 82 - d / 2, 0))
        margin = installed.distToShape(plug)[0]
        check(margin >= 1, "Notch clearance")
        print(f"{w} × {d:g} mm housing at (0, 82) clears by {margin:.3f} mm.")
    for c in FASTENERS:
        shank = Part.makeCylinder(1.5, 16, c)
        seat = Part.makeCylinder(3, THICKNESS, c)
        expected = math.pi * (3**2 - 1.8**2) * THICKNESS
        check(installed.distToShape(shank)[0] > .299, "M3 shank clearance")
        check(abs(plate.common(seat).Volume - expected) < 1e-5, "Washer overhang")
        check(90 - 1.4 - c.Length - 3 >= 5, "LED package to spacer clearance")
    path = Part.makeCircle(90)
    check(plate.common(path).Length >= 2 * math.pi * 90 - .001, "LED centreline coverage")
    print("4 × M3 pass, Ø6 mm washer seats supported, 8.3 mm nominal LED air gap.")


def check_assembly(plate, path):
    """Compare the released KiCad STEP, origin at the lower-left board corner."""
    items = Part.read(str(path)).childShapes()
    board = max(items, key=lambda obj: obj.BoundBox.XLength)
    items.remove(board)
    check(len(items) == 97, "Expected 72 LEDs, 24 resistors and one connector")
    top = V(95, 95, board.BoundBox.ZMax)
    cover = plate.copy()
    cover.translate(top + V(0, 0, GAP))
    plug = max(items, key=lambda obj: obj.BoundBox.ZMax)
    check(cover.distToShape(plug)[0] > 2, "Plug collision")
    air = min(cover.BoundBox.ZMin - obj.BoundBox.ZMax for obj in items if obj is not plug)
    check(air > 8, "STEP package height")
    print(f"Using the exported board solid as the spacer seat gives {air:.3f} mm air gap.")
    nearest = float("inf")
    for pos in FASTENERS:
        shank = Part.makeCylinder(1.5, 4, top + pos - V(0, 0, 3))
        check(shank.distToShape(board)[0] > .09, "PCB mounting hole")
        spacer = Part.makeCylinder(3, GAP, top + pos)
        nearby = [item for item in items
                  if (item.Placement.Base - top - pos).Length < 18]
        nearest = min(nearest, *(spacer.distToShape(item)[0] for item in nearby))
    check(nearest > 1, "Spacer collision")
    print(f"KiCad STEP checked, closest nominal spacer to component {nearest:.3f} mm.")


def export(name, part, spans, genus, verify):
    check(part.isValid() and len(part.Solids) == 1, f"{name} CAD solid")
    path = OUT / (name + ".stl")
    if not verify:
        mesh = MeshPart.meshFromShape(Shape=part, LinearDeflection=.008,
                                      AngularDeflection=.085, Relative=False)
        mesh.write(str(path))
    # Independently check the actual serialized binary STL after vertex welding.
    raw = path.read_bytes()
    n, = struct.unpack_from("<I", raw, 80)
    check(len(raw) == 84 + n * 50, "Binary STL size")
    edges, points, volume = Counter(), set(), 0
    for row in struct.iter_unpack("<12fH", raw[84:]):
        p, q, r = row[3:6], row[6:9], row[9:12]
        a, b, c = V(*p), V(*q), V(*r)
        check((b - a).cross(c - a).Length > 1e-9, "Degenerate triangle")
        points.update((p, q, r))
        edges.update(((p, q), (q, r), (r, p)))
        volume += a.dot(b.cross(c)) / 6
    check(all(count == 1 and edges[b, a] == 1 for (a, b), count in edges.items()),
          "Open, overlapping or flipped triangles")
    check(len(points) - len(edges) // 2 + n == 2 - 2 * genus, "Unexpected holes")
    check(abs(volume / part.Volume - 1) < .001, "STL volume or orientation")
    extents = [max(v) - min(v) for v in zip(*points)]
    check(all(abs(a - b) < .025 for a, b in zip(extents, spans)), "Unexpected size")
    print(f"{name}.stl   {n} triangles, closed and oriented, {volume / 1000:.2f} cm³.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify existing STLs without rewriting")
    parser.add_argument("--assembly", type=Path, help="also check the KiCad ring.step model")
    args = parser.parse_args()
    plate = ring()
    fit(plate)
    if args.assembly:
        check_assembly(plate, args.assembly)
    export("diffuser", plate, (190, 190, .8), 5, args.check)
    export("coupon", coupon(), (60, 30, 1), 1, args.check)
