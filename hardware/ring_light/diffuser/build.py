"""Make the five-sector alignment hoop, standoff, diffuser and optical sample."""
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
THICKNESS, STANDOFF, HOOP, SHORT = .8, 12, 3, 3
TRIM = 9.24


def polar(r, angle):
    """Clockwise from twelve o'clock, millimetres from the optical axis."""
    a = math.radians(angle)
    return V(r * math.sin(a), r * math.cos(a), 0)


SECTORS = tuple(72 * i for i in range(5))
MOUNTS = tuple(polar(80.5, k + a) for k in SECTORS for a in (24, 66))
LEDS = tuple(polar(90, k + 12.25 + i * 65.5 / 14) for k in SECTORS for i in range(15))


def check(valid, message):
    if not valid:
        raise ValueError(message)


def sleeve(inner, outer, height):
    return Part.makeCylinder(outer, height).cut(Part.makeCylinder(inner, height))


def ring(outer, height, marks=False):
    plate = sleeve(75, outer, height)
    for c in MOUNTS:
        plate = plate.cut(Part.makeCylinder(1.8, height, c))
    if marks:
        # A small scallop in the outer edge centres each inter-board seam.
        for k in SECTORS:
            plate = plate.cut(Part.makeCylinder(1, height, polar(outer, 9 + k)))
    return plate.removeSplitter()


def coupon():
    strip = Part.makeBox(60, 30, .6)
    strip = strip.fuse(Part.makeBox(40, 30, .2, V(20, 0, .6)))
    strip = strip.fuse(Part.makeBox(20, 30, .2, V(40, 0, .8)))
    return strip.cut(Part.makeCylinder(1.8, 1, V(5, 5, 0))).removeSplitter()


def moved(obj, xyz):
    result = obj.copy()
    result.translate(xyz)
    return result


def fit(plate, hoop, post):
    for c in MOUNTS:
        shank = Part.makeCylinder(1.5, 22, c)
        for part, thick in ((plate, THICKNESS), (hoop, HOOP)):
            check(part.distToShape(shank)[0] > .299, "M3 shank clearance")
            expected = math.pi * (3**2 - 1.8**2) * thick
            seat = part.common(Part.makeCylinder(3, thick, c))
            check(abs(seat.Volume - expected) < 1e-5, "Washer support")
        check(moved(post, c).distToShape(shank)[0] > .249, "Spacer bore")
        check(min((c - p).Length for p in LEDS) > 9, "LED to spacer")
    for p in LEDS:
        check(plate.isInside(p + V(0, 0, THICKNESS / 2), 1e-5, True), "Light aperture")
        check(hoop.distToShape(Part.Vertex(p))[0] > 5.99, "Obstructed LED")
    print(f"Ten Ø6 mm seats supported, 75 LED centres clear, nominal gap {STANDOFF - .7:g} mm.")


def check_assembly(path, post):
    """Replicate the sector STEP about the optical axis. Check the physical solids."""
    items = Part.read(str(path)).childShapes()
    board = max(items, key=lambda obj: obj.BoundBox.XLength)
    items.remove(board)
    check(len(items) == 20, "Need one populated sector with 15 LEDs and five resistors")
    d = 75 * math.sin(math.radians(TRIM))
    centre = V(-d, -d, 0)
    top = centre + V(0, 0, board.BoundBox.ZMax)
    clear = STANDOFF + top.z - max(item.BoundBox.ZMax for item in items)
    check(10 <= clear <= 12, "STEP optical gap")
    bare = clear - STANDOFF + SHORT
    check(bare > 2, "Bare hoop clearance")
    neighbour = board.copy()
    neighbour.rotate(centre, V(0, 0, 1), -72)
    gap = board.distToShape(neighbour)[0]
    check(abs(gap - 150 * math.sin(math.radians(TRIM - 9))) < .01, "Inter-board spacing")
    # Rotational symmetry makes these two spacer/board comparisons repeat five times.
    nearest = float("inf")
    for pos in MOUNTS[:2]:
        shank = Part.makeCylinder(1.5, 4, top + pos - V(0, 0, 3))
        margin = shank.distToShape(board)[0]
        check(abs(margin - .2) < .01, "M3 clearance in Ø3.4 board drill")
        spacer = moved(post, top + pos)
        nearest = min(nearest, *(spacer.distToShape(item)[0] for item in items))
    check(nearest > .25, "Spacer collision")
    # Terminal centres are asymmetric. Apply the package's optical offset
    # in local axes before the KiCad rotation (see parts/models.py).
    centres = [item.Placement.multVec(V(-.3075, 0, 0)) for item in items
               if item.BoundBox.ZLength > .65]
    check(len(centres) == 15, "LED count")
    for p in LEDS[:15]:
        check(min(math.hypot(p.x + centre.x - q.x, p.y + centre.y - q.y)
                  for q in centres) < .002, "LED centre differs from STEP")
    print(f"Bare hoop clears the maximum component height by {bare:.3f} mm.")
    print(f"STEP checks   seam {gap:.3f} mm, nearest component to post {nearest:.3f} mm,"
          f" optical gap from exported board solid {clear:.3f} mm.")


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
    parser.add_argument("--assembly", type=Path, help="also check the KiCad single-sector STEP")
    args = parser.parse_args()
    plate, hoop = ring(95, THICKNESS), ring(84, HOOP, True)
    post = sleeve(1.75, 3, STANDOFF)
    fit(plate, hoop, post)
    if args.assembly:
        check_assembly(args.assembly, post)
    export("diffuser", plate, (190, 190, THICKNESS), 11, args.check)
    export("alignment", hoop, (168, 168, HOOP), 11, args.check)
    export("spacer-12", post, (6, 6, STANDOFF), 1, args.check)
    export("spacer-3", sleeve(1.75, 3, SHORT), (6, 6, SHORT), 1, args.check)
    export("coupon", coupon(), (60, 30, 1), 1, args.check)
