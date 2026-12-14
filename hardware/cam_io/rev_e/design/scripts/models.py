#!/usr/bin/env python3
"""Build approximate, coloured STEP envelopes for the Rev E5 components.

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


def qtwt():
    """SHOU HAN TYPE-C 16P QTWT, drawing p. 1. Mouth along board +Y."""
    # The 8.94 × 7.35 × 3.16 shell reaches local Y +5.04. Cut a
    # 8.34 × 2.56 opening and leave the pad row clear under the rear.
    def profile(width, height, rear, depth):
        radius=(height/2)
        offset=(width-height)/2
        section=box(0,rear+depth/2,1.58-radius,2*offset,depth,height)
        for x in (-offset,offset):
            section=section.fuse(Part.makeCylinder(radius,depth,V(x,-rear,1.58),V(0,-1,0)))
        return section.removeSplitter()

    shell=profile(8.94,3.16,-2.31,7.35).cut(profile(8.34,2.56,-2.36,7.45))
    shell=shell.cut(box(0,-1.64,-.10,7.6,1.92,.49))
    for sign in (-1,1):
        # Folded shell feet lie on top copper. Only the moulded pegs
        # enter the board. Use the larger 11.74 mm overall tab span.
        for y,depth in ((-1.89,.9),(2.31,1.2)):
            foot=box(sign*5.02,y,0,1.70,depth,.30)
            neck=box(sign*4.32,y,.30,.30,depth,1.28)
            shell=shell.fuse(foot).fuse(neck)
    body(shell.removeSplitter())
    mould=box(0,-2.04,.30,7.54,.52,2.56)
    mould=mould.fuse(box(0,-1.38,.18,7.4,1.32,.12))
    for x in (-2.89,2.89):
        mould=mould.fuse(cyl(x,-1.24,-.60,.25,.78))
    body(mould.cut(shell).removeSplitter(),BLACK)
    body(fillet(box(0,1.22,1.28,6.69,6,.60),.08),BLACK)
    for sign in (-1,1):
        for x in (.25,.75,1.25,1.75,2.275,2.525,3.075,3.325):
            # The outer pairs of tails share four wider solder lands.
            tail=box(sign*x,-2.30,0,.20,.62,.13)
            neck=box(sign*x,-2.18,.13,.20,.13,.17)
            body(tail.fuse(neck).removeSplitter())
        for x in (-2.75,-1.25,-.75,-.25,.25,.75,1.25,2.75):
            body(box(x,1.20,1.88 if sign>0 else 1.23,.20,5.65,.05),GOLD)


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


def barrel_7a():
    """G-Switch DC-005H-D020. The axis points along local +X."""
    y = -2.4
    def axial(x, radius, depth):
        return Part.makeCylinder(radius, depth, V(x, -y, 6.5), V(1, 0, 0))
    front = box(-8.925,y,0,3.4,9,11)
    base = box(-1.675,y,0,11.10,9,6.5)
    shell = front.fuse(base).fuse(axial(-7.225,4.15,11.10))
    body(shell.cut(axial(-11,2.9,11.00)).removeSplitter(), BLACK)
    body(axial(-8.425,1,8.425))
    body(box(3.125,y,-3.5,.4,2.8,3.5))
    body(box(-3.125,y,-3.5,.25,2.4,3.5))
    body(box(.175,2.4,-3.5,2.4,.35,7.5))


def fuse_251():
    """Littelfuse 0251007.NRT1L. Illustrative formed leads at 12.00 mm."""
    width = 7.11
    case = Part.makeCylinder(1.4,width,V(-width/2,0,1.4),V(1,0,0))
    edges = [edge for edge in case.Edges if edge.Length>8]
    body(case.makeFillet(.85,edges),(.21,.47,.32))
    for sign in (-1,1):
        lead = Part.makeCylinder(.32,5-width/2,V(sign*width/2,0,1.4),V(sign,0,0))
        # Quarter bend, with 1 mm lead centre radius.
        arc = Part.makeTorus(1,.32,V(sign*5,0,.4),V(0,1,0))
        clip = box(6*sign,0,.4,2,2,2)
        leg = cyl(sign*6,0,-2.5,.32,2.9)
        body(lead.fuse(arc.common(clip)).fuse(leg).removeSplitter())


def steipu_g3f():
    """G3F-12MV3, GEO 3F (12) M printed p. 33. 3.4 mm from NO to edge."""
    body(fillet(box(-.9, 0, 0, 19.2, 15.5, 15.25), .25), BLACK)
    body(box(-7.1, -6, -3.55, 1, .5, 3.55))
    body(box(7.1, 0, -3.55, .3, 1, 3.55))
    for y in (-6, 6):
        body(box(5.1, y, -3.55, .5, .5, 3.55))


def molex_4030():
    """Molex SD-42375-001 V pp. 1–2, A-42375-0003. Simplified breakaways and tips."""

    for x in (-2.54, 0, 2.54):
        half = 2.49 / 2
        corners = [(1.27, half-.33), (.94, half), (-.94, half), (-1.27, half-.33),
                   (-1.27, .33-half), (-.94, -half), (.94, -half), (1.27, .33-half)]
        contour = Part.makePolygon([V(x+u, v, 0) for u, v in corners + corners[:1]])
        base = Part.Face(contour).extrude(V(0, 0, 2.29))
        body(base.cut(box(x, 0, -.1, .66, .66, 2.5)), BLACK)

        def profile(z, h):
            return Part.makePolygon([V(x+u, v, z) for u, v in
                                    ((-h, -h), (h, -h), (h, h), (-h, h), (-h, -h))])

        sections = [profile(-3.18, .11), profile(-2.42, .33),
                    profile(7.62, .33), profile(8.38, .14)]
        body(Part.makeLoft(sections, True, True))


def converter():
    """TPS56837HRPAR, TI RPA0010A package outline 4224047/A (sheet 1).

    Nominal 3 mm body and contacts, using 1 mm maximum height. The mold mark
    identifies the pin 1 corner. The inset resin and planar terminals simplify
    the actual stamped lead frame and do not represent solder joints.
    """
    resin = fillet(box(0, 0, .09, 3, 3, .91), .055)
    body_mark = (-1.03, -.92)
    body(resin.cut(cyl(*body_mark, .974, .177, .06)), BLACK)
    body(cyl(*body_mark, .974, .145, .006), GRAY)
    # Left group (EN, FB, AGND, PG). Right-hand VIN fingers form one contact.
    for y in (-.75, -.25, .25, .75):
        body(box(-1.30, y, 0, .40, .25, .09))
    for x, y in [(-.93, 1.3), (.87, 1.3), (-.93, -1.3)]:
        body(box(x, y, 0, .25, .40, .09))
    body(box(.37, .75, 0, .25, 1.50, .09))     # SW
    body(box(-.205, -.55, 0, .40, 1.90, .09))  # PGND
    vin = box(.945, -.55, 0, .40, 1.90, .09)
    for y in (-.75, -.25, .25):
        vin = vin.fuse(box(1.30, y, 0, .40, .25, .09))
    body(vin.removeSplitter())


def choke():
    """Cjiang FXL1050-4R7-M, 11.5 × 10.0 × 5.0 mm per FXL drawing p. 5.

    Maximum X and height, nominal Y. The two nominal 2 × 3 mm terminal feet
    face left and right. Corner rounding and side wraps are illustrative.
    """
    resin = fillet(box(0, 0, .16, 11.30, 10, 4.84), .32)
    core = (0.266, 0.274, 0.286)
    for s in (-1, 1):
        foot = box(s * 4.75, 0, 0, 2, 3, .16)
        riser = box(s * 5.66, 0, .16, .18, 3, 1.62)
        tab = foot.fuse(riser).removeSplitter()
        resin = resin.cut(tab)
        body(tab)
    body(resin, core)


MODELS = {"C5187472": qtwt, "C49118551": qsop28, "C5155559": barrel_7a,
          "C178931": fuse_251, "C771743": steipu_g3f, "C587036": molex_4030,
          "C22445513": converter, "C5359261": choke}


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
    parser.add_argument("codes", nargs="*", help="only replace these models, e.g. C5187472")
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
