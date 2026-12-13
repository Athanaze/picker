#!/usr/bin/env python3
"""Build approximate, coloured STEP envelopes for the Rev C cam_io parts.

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
    # Honor RYHG35V100UF6*8, dimensional drawing p.7. Trimmed leads.
    for x in (-1.25, 1.25):
        body(cyl(x, 0, -3, .3, 3))
    body(cyl(0, 0, 0, 2.85, .15), BLACK)
    can = cyl(0, 0, .15, 3.15, 7.85)
    # Crimp just above the rubber bung. Mark the negative (right) end.
    can = can.makeFillet(.16, [edge for edge in can.Edges if edge.Length > 10])
    can = can.cut(Part.makeTorus(3.20, .23, V(0, 0, 1.15)))
    stripe = box(2.55, 0, 7.94, 1.55, 6, .2)
    body(can.cut(stripe))
    body(can.common(stripe), (.16, .28, .50))


def vertical_usb():
    # GCT USB4145-03-0230-C drawing A2. Mating plane 7.46 above the PCB.
    def obround(width, depth, z, height):
        r = depth / 2
        end = width / 2 - r
        s = box(0, 0, z, 2 * end, depth, height)
        for x in (-end, end):
            s = s.fuse(cyl(x, 0, z, r, height))
        return s.removeSplitter()

    shell = obround(8.94, 3.16, 1.56, 5.9).cut(obround(8.34, 2.56, 1.5, 6))
    # The four tinned stakes and the shell form a single conductive part.
    for x in (-4, 4):
        for sign in (-1, 1):
            stake = box(x, sign * 1.43, -2.30, .70, .30, 3.86)
            fold = box(x, sign * 1.43, 1.26, 1.50, .30, .30)
            fold.translate(V(-.40 if x > 0 else .40, 0, 0))
            shell = shell.fuse(stake).fuse(fold)
    body(shell.removeSplitter())
    base = fillet(box(0, 0, .45, 8.7, 2.50, 1.11), .1)
    for x in (-4, 4):
        base = base.fuse(cyl(x, 0, -.64, .28, 1.09))
    body(base, BLACK)
    body(obround(8.30, 2.52, 1.56, 1.25), BLACK)
    body(fillet(box(0, 0, 2.81, 6.65, .64, 3.70), .10), BLACK)
    for side in (-1, 1):
        for x in (-2.75, -1.25, -.75, -.25, .25, .75, 1.25, 2.75):
            foot = box(x, side * 1.48, 0, .20, .73, .12)
            bend = box(x, side * 1.175, .12, .20, .12, .33)
            body(foot.fuse(bend).removeSplitter())
            body(box(x, side * .335, 2.81, .20, .03, 3.40), GOLD)


def inductor():
    body(fillet(box(0, 0, .12, 6.95, 6.6, 4.88), .35), GRAY)
    for sign in (-1, 1):
        body(box(sign * 2.75, 0, 0, 1.60, 3, .12))
        body(box(sign * 3.51, 0, .12, .08, 3, 1.45))


def to220():
    # Infineon IRF4905PbF p.8. Modelled with 4.25 mm exposed lead above PCB
    # for the wide shoulders. Seating and final trimmed length can vary.
    body(fillet(box(.67, 0, 4.25, 4.20, 10.4, 8.72), .12), BLACK)
    # Conductive drain tab on the +X side. Through hole axis parallel to X.
    tab = box(2.405, 0, 12.97, 1.27, 10.4, 6.32)
    hole = Part.makeCylinder(1.83, 2, V(1.5, 0, 16.55), V(1, 0, 0))
    for y in (-5.2, 5.2):
        tab = tab.cut(Part.makeCylinder(.58, 2, V(1.5, y, 17.1), V(1, 0, 0)))
    body(tab.cut(hole))
    body(box(2.905, 0, 6.25, .27, 9.8, 6.72))
    for y in (-2.54, 0, 2.54):
        lead = box(0, y, -3, .50, .81, 3.45)
        shoulder = box(0, y, .45, .50, 1.27, 3.8)
        body(lead.fuse(shoulder).removeSplitter())


def diode(length, width, height, span, lead):
    body(fillet(box(0, 0, .15, length, width, height - .15), .09), BLACK)
    body(box(-length * .33, 0, height, length * .12, width - .25, .012), LIGHT)
    for side in (-1, 1):
        foot = box(side * (span / 2 - .28), 0, 0, .56, lead, .15)
        tab = box(side * (length + span) / 4, 0, .15, (span - length) / 2, lead, height * .46)
        body(foot.fuse(tab).removeSplitter())


def radial_ptc():
    # A30-110 fig. 2 maximum body and installed height. Simplified tinned
    # leads at the centers of the C135409 land pattern, no bend geometry.
    body(fillet(box(0, 0, 1.7, 7.4, 3.0, 16.8), .45), (.96, .69, .12))
    for side in (-1, 1):
        body(cyl(2.55*side, .60*side, -3.6, .255, 5.3))


def chip(length, width, height, rgb):
    body(box(0, 0, .04, length - .9, width - .06, height - .08), rgb)
    for side in (-1, 1):
        body(box(side * (length / 2 - .225), 0, 0, .45, width, height))


MODELS = {
    "C381116": jack, "C474892": terminal, "C49257": header, "C93716": relay,
    "C48970442": polymer, "C2983092": inductor, "C2564": to220,
    "C5291559": vertical_usb,
    "C19077410": lambda: diode(2.7, 1.6, 1.15, 3.7, .61),
    "C57525": lambda: chip(3.175, 1.65, .66, LIGHT),
    "C135409": radial_ptc,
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
    parser.add_argument("codes", nargs="*", help="only replace these models, e.g. C48970442")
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
