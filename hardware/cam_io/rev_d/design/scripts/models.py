#!/usr/bin/env python3
"""Build approximate, coloured STEP envelopes for the Rev D USB port and MCU.

Run with python3 models.py (FreeCAD 1.1 and xvfb-run on Linux). The FreeCAD
worker runs in a temporary profile. All positions are local to each KiCad
footprint centre, in mm, viewed from above. Positive Y in the drawings points down.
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
METAL = (0.77, 0.78, 0.8)
GOLD = (0.86, 0.65, 0.22)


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


def hro():
    """HRO TYPE-C-31-D-06A, 2024-05-09 drawing. A1 at the upper left."""
    def oval(width, depth, bottom, height):
        radius = depth / 2
        center = (width - depth) / 2
        shape = box(0, 0, bottom, center * 2, depth, height)
        for x in (-center, center):
            shape = shape.fuse(cyl(x, 0, bottom, radius, height))
        return shape.removeSplitter()

    # Shell wall 0.30, opening 8.34 × 2.56, mating face 6.80 above the PCB.
    # Show the installed connector, after removal of the pick-and-place cap.
    shell = oval(8.94, 3.16, .75, 6.05).cut(oval(8.34, 2.56, .70, 6.15))
    for x in (-2.40, 2.40):
        for sign in (-1, 1):
            stake = box(x, sign * 2.15, -1.35, .70, .30, 1.58)
            bridge = box(x, sign * 1.79, .23, .70, 1.02, .30)
            neck = box(x, sign * 1.43, .53, .70, .30, .22)
            shell = shell.fuse(neck).fuse(bridge).fuse(stake)
    body(shell.removeSplitter())
    base = box(0, 0, .24, 8.05, 2.46, .51)
    for x in (-3.75, 3.75):
        base = base.fuse(box(x, 0, .24, .72, 3.60, .51))
        base = base.fuse(cyl(x, 0, -.50, .20, .74))
    body(base.removeSplitter(), BLACK)
    body(oval(8.30, 2.52, .75, .94), BLACK)
    body(fillet(box(0, 0, 1.69, 6.69, .61, 4.39), .08), BLACK)
    for sign in (-1, 1):
        for x in (-2.75, -1.25, -.75, -.25, .25, .75, 1.25, 2.75):
            tail = box(x, sign * .865, 0, .20, .50, .15)
            bend = box(x, sign * .69, .15, .20, .15, .09)
            body(tail.fuse(bend).removeSplitter())
            body(box(x, sign * .335, 1.69, .20, .06, 4.08), GOLD)


def qsop28():
    """WCH CH32X035G8R6, CH32X035 datasheet V2.3 §4.4, printed p. 41."""
    # The package is centred on the pad array. The long axis runs along Y.
    def outline(z, inset):
        x, y = 1.95 - inset, 4.95 - inset
        return Part.makePolygon([V(a, b, z) for a, b in (
            (-x, -y), (x, -y), (x, y), (-x, y), (-x, -y))])

    profiles = [outline(z, taper) for z, taper in (
        (.15, .10), (.70, 0), (.85, 0), (1.55, .12))]
    package = Part.makeLoft(profiles, True, True)
    # Recess and contrast mark over pin one, upper left in the KiCad drawing.
    marker = (-1.19, -4.13)
    body(package.cut(cyl(*marker, 1.46, .31, .15)), BLACK)
    body(cyl(*marker, 1.46, .27, .02), GRAY)

    # Nominal 6.0 mm span, .65 toe length. Simplify the gull-wing bends.
    profile = [(1.95, .70), (2.15, .70), (2.24, .12), (2.35, 0),
               (3, 0), (3, .22), (2.45, .22), (2.36, .76),
               (2.28, .85), (1.95, .85)]
    for side in (-1, 1):
        for pin in range(14):
            y = (pin - 6.5) * .635
            contour = Part.makePolygon([V(side * x, -y - .125, z)
                                        for x, z in profile + profile[:1]])
            body(Part.Face(contour).extrude(V(0, .25, 0)))


MODELS = {"C22464422": hro, "C49118551": qsop28}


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
    parser.add_argument("codes", nargs="*", help="only replace these models, e.g. C22464422")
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
            data = re.sub(r"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'", "'2026-12-13T00:00:00'", data)
            (OUT / (code + ".step")).write_text(data)
            print(code, len(data), "bytes")


if __name__ == "__main__":
    main()
