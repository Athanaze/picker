#!/usr/bin/env python3
"""Build approximate, coloured STEP envelopes for the cam_io-specific parts.

Run with python3 models.py (FreeCAD 1.1 and xvfb-run on Linux). The FreeCAD
worker runs in a temporary profile. All positions are local to the EasyEDA
origin, in mm, viewed from above. Positive Y in the drawings points down.
These models illustrate fit and polarity. Use the supplier drawings for
production tolerances, lead shapes, contact depths and enclosure cut-outs.
"""
from pathlib import Path
import os
import re
import subprocess
import argparse
import tempfile

OUT = Path(__file__).resolve().parents[1] / "lib" / "3dmodels"
BLACK = (0.115, 0.125, 0.14)
GRAY = (0.27, 0.28, 0.29)
BLUE = (0.06, 0.33, 0.71)
GREEN = (0.07, 0.57, 0.29)
METAL = (0.77, 0.78, 0.8)
GOLD = (0.86, 0.65, 0.22)
LIGHT = (0.90, 0.89, 0.87)


def box(x, y, z, dx, dy, dz):
    """Centre in xy, lower face at z."""
    return Part.makeBox(dx, dy, dz, V(x - dx / 2, -y - dy / 2, z))


def cyl(x, y, z, r, height):
    return Part.makeCylinder(r, height, V(x, -y, z))


def fillet(shape, radius):
    return shape.makeFillet(radius, shape.Edges)


def body(shape, rgb=METAL):
    if not shape.isValid() or not shape.Solids:
        raise ValueError("invalid envelope")
    obj = App.ActiveDocument.addObject("Part::Feature", "Solid")
    obj.Shape = shape
    obj.ViewObject.ShapeColor = rgb


def jack():
    # XKB X-DC-005-5A-2.0, revision A1. Insertion axis runs along +X.
    mid = -2.35
    front = box(-8.9, mid, 0, 3.4, 9, 11)
    base = box(-1.9, mid, 0, 10.6, 9, 6.5)
    def axial(x, radius, length):
        return Part.makeCylinder(radius, length, V(x, -mid, 6.5), V(1, 0, 0))
    shell = front.fuse(base).fuse(axial(-7.2, 4.15, 10.55))
    body(shell.cut(axial(-11, 3.1, 11.0)).removeSplitter(), BLACK)
    body(axial(-8.3, 1, 8.3))
    for x in (-2.9, 3.0):
        body(box(x, mid, -4, .35, 2.5, 4))
    body(box(0, 2.35, -4, 2.5, .35, 8))
    body(cyl(-8.9, mid, 11, 1.1, .015), LIGHT)


def terminal():
    # KEFA KF350-3.50, screw slots on top, wire entrances facing +Y.
    profile = [(-3.5, 0), (-3.5, 4.8), (-2.1, 8.8),
               (1.4, 8.8), (3.4, 4.8), (3.4, 0)]
    wire = Part.makePolygon([V(-3.5, -y, z) for y, z in profile + profile[:1]])
    housing = Part.Face(wire).extrude(V(7, 0, 0))
    for x in (-1.75, 1.75):
        housing = housing.cut(cyl(x, -.1, 5.5, 1.45, 4))
        housing = housing.cut(box(x, 1.25, .8, 2.75, 4.8, 3.8))
        screw = cyl(x, -.1, 5.5, 1.30, 2.9)
        slot = box(x, -.1, 7.88, 3.1, .45, .6)
        slot.rotate(V(x, .1, 0), V(0, 0, 1), 40)
        body(screw.cut(slot))
        cage = box(x, 1.0, .84, 2.46, 3.5, 3.65)
        body(cage.cut(box(x, 1.65, 1.39, 1.9, 3.4, 2.1)))
        body(cyl(x, 0, -3.4, .4, 3.4))
    body(housing.fuse(box(-3.72, 1.1, 0, .45, .6, 4.6)), GREEN)


def header():
    for x in (-2.54, 0, 2.54):
        body(fillet(box(x, 0, 0, 2.54, 2.54, 2.5), .22)
             .cut(box(x, 0, -.1, .64, .64, 2.7)), BLACK)
        body(box(x, 0, -3, .64, .64, 11.2), GOLD)


def relay():
    # SRD-12VDC-SL-A. NO pin at upper left. Coil axis on the right.
    body(fillet(box(-.9, 0, 0, 19.2, 15.6, 15.8), .32)
         .cut(cyl(6.4, -5.9, 15.55, 1.12, .4)), BLUE)
    body(cyl(6.4, -5.9, 15.55, .68, .25), (0.085, 0.22, 0.58))
    for y in (-6, 6):
        body(cyl(5.1, y, -3.5, .3, 3.5))
    body(box(-7.1, -6, -3.5, 1, .4, 3.5))
    body(box(7.1, 0, -3.5, .5, 1.1, 3.5))


def polymer():
    # KNSCHA 149EC0055, positive lead and bevels at left, stripe at right.
    outline = [(-3.25, -2.1), (-2.1, -3.25), (3.25, -3.25),
               (3.25, 3.25), (-2.1, 3.25), (-3.25, 2.1)]
    wire = Part.makePolygon([V(x, -y, .18) for x, y in outline + outline[:1]])
    body(Part.Face(wire).extrude(V(0, 0, .48)), BLACK)
    body(cyl(0, 0, .66, 3.15, 6.3), METAL)
    stripe = cyl(0, 0, 6.96, 3.15, .04).common(box(2.6, 0, 6.95, 1.65, 6, .1))
    body(stripe, (.75, .12, .16))
    for x in (-2.4, 2.4):
        body(box(x, 0, 0, 2.4, .7, .18))


def inductor():
    body(fillet(box(0, 0, .12, 6.95, 6.6, 4.88), .35), GRAY)
    for sign in (-1, 1):
        body(box(sign * 2.75, 0, 0, 1.60, 3, .12))
        body(box(sign * 3.51, 0, .12, .08, 3, 1.45))


def so8():
    body(fillet(box(0, 0, .18, 4.9, 3.9, 1.42), .12), BLACK)
    body(cyl(-1.72, 1.15, 1.6, .28, .018), LIGHT)
    for x in (-1.905, -.635, .635, 1.905):
        for sign in (-1, 1):
            lead = box(x, sign * 2.25, .72, .42, .60, .2)
            bend = box(x, sign * 2.45, .20, .42, .20, .52)
            foot = box(x, sign * 2.675, 0, .42, .65, .2)
            body(lead.fuse(bend).fuse(foot).removeSplitter())


def diode(length, width, height, span, lead):
    body(fillet(box(0, 0, .15, length, width, height - .15), .09), BLACK)
    body(box(-length * .33, 0, height, length * .12, width - .25, .012), LIGHT)
    for side in (-1, 1):
        foot = box(side * (span / 2 - .28), 0, 0, .56, lead, .15)
        tab = box(side * (length + span) / 4, 0, .15, (span - length) / 2, lead, height * .46)
        body(foot.fuse(tab).removeSplitter())


def chip(length, width, height, rgb):
    body(box(0, 0, .04, length - .9, width - .06, height - .08), rgb)
    for side in (-1, 1):
        body(box(side * (length / 2 - .225), 0, 0, .45, width, height))


MODELS = {
    "C381116": jack, "C474892": terminal, "C49257": header, "C93716": relay,
    "C2982822": polymer, "C2983092": inductor, "C16072": so8,
    "C57525": lambda: chip(3.175, 1.65, .66, LIGHT),
    "C910830": lambda: chip(3.3, 1.7, 1.6, (.25, .39, .22)),
    "C12891": lambda: chip(3.2, 1.6, 1.6, (.65, .43, .26)),
    "C19077567": lambda: diode(4.55, 3.60, 2.4, 5.4, 2.0),
    "C8598": lambda: diode(2.7, 1.6, 1.18, 3.7, .55),
}


def build(folder, selected):
    global App, Part, V
    import FreeCAD as App
    import Part
    import ImportGui
    V = App.Vector
    for code in selected:
        generate = MODELS[code]
        doc = App.newDocument(code)
        generate()
        doc.recompute()
        dest = Path(folder) / (code + ".step")
        ImportGui.export(doc.Objects, str(dest))
        reread = Part.read(str(dest))
        if not reread.isValid() or len(reread.Solids) != len(doc.Objects):
            raise ValueError(code + ": STEP round trip failed")
        App.closeDocument(doc.Name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codes", nargs="*", help="only replace these models, e.g. C2982822")
    selected = parser.parse_args().codes or list(MODELS)
    if not set(selected) <= MODELS.keys():
        parser.error("unknown model code")
    with tempfile.TemporaryDirectory() as work:
        macro = Path(work) / "build.FCMacro"
        macro.write_text(
            "import runpy, traceback\ntry:\n"
            f"    runpy.run_path({str(Path(__file__).resolve())!r})['build']({work!r}, {selected!r})\n"
            "except Exception:\n"
            f"    open({str(Path(work)/'error')!r},'w').write(traceback.format_exc())\n"
            "Gui.getMainWindow().close()\n")
        env = dict(os.environ, HOME=work, QT_QPA_PLATFORM="xcb")
        subprocess.run(["xvfb-run", "-a", "freecad", str(macro)],
                       env=env, check=True, timeout=120)
        if (Path(work) / "error").exists():
            raise RuntimeError((Path(work) / "error").read_text())
        OUT.mkdir(parents=True, exist_ok=True)
        for code in selected:
            data = (Path(work) / (code + ".step")).read_text()
            # Normalize timestamp. FreeCAD can still reorder STEP colour entries.
            data = re.sub(r"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'", "'2026-12-12T00:00:00'", data)
            (OUT / (code + ".step")).write_text(data)
            print(code, len(data), "bytes")


if __name__ == "__main__":
    main()
