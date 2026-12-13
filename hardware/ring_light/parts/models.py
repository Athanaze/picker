"""Rebuild three nominal mechanical models with python3 models.py [output folder].

Requires FreeCAD 1.1, Xvfb and xvfb-run. Coordinates are mm in the unrotated
KiCad footprint, positive Y up, PCB top at Z=0. Colors, terminal detailing
and optical surfaces are illustrative. Use the drawings for fit tolerances.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

WHITE = (.97, .97, .94)
GOLD = (.89, .67, .24)
TIN = (.76, .77, .78)
PHOSPHOR = (1., .79, .25)


def prism(points, z, height):
    wire = Part.makePolygon([V(x,y,z) for x,y in [*points,points[0]]])
    return Part.Face(wire).extrude(V(0,0,height))


def rounded(x, y, z, w, h, dz, r):
    block = Part.makeBox(w,h,dz,V(x-w/2,y-h/2,z))
    return block.makeFillet(r,[e for e in block.Edges if e.BoundBox.ZLength > dz*.99])


def xt60():
    """AMASS XT60PB-M.G.Y, pp. 2–3. Positive contact toward the square end."""
    shell = prism([(-8,1.45),(-5.4,4.05),(8,4.05),(8,-4.05),(-5.4,-4.05),(-8,-1.45)],0,16)
    socket = prism([(-7,1),(-4.95,3.05),(7,3.05),(7,-3.05),(-4.95,-3.05),(-7,-1)],5,12)
    yield "Housing", shell.cut(socket), (.99,.72,.045)
    for x in (-3.6,3.6):
        yield "Tail", Part.makeCylinder(1.6,3,V(x,0,-3)), GOLD
        tip = Part.makeCylinder(1.75,9,V(x,0,5))
        yield "Contact",tip.makeFillet(.24,[e for e in tip.Edges if e.BoundBox.ZMin>13.9]),GOLD


def led():
    """Hongli HL-AM-2835H421W-S1-08-HR6 p. 2 rotated 180°, large cathode left.

    The drawing gives the terminals, 3.30 mm moulding and 2.92 mm aperture.
    The origin is the midpoint of the 2.33 and 1.10 mm PCB land centres.
    """
    x = -.3075
    for left, w, role in [(-1.75,2.03,"Cathode"),(.78,.97,"Anode")]:
        yield role, rounded(x+left+w/2,0,0,w,1.92,.115,.08),TIN
    for side in (-1,1):
        yield "Lead", Part.makeBox(.10,1.18,.145,V(x+(1.65 if side>0 else -1.75),-.59,.115)), TIN
    case = prism([(x-1.65, .93),(x-1.18,1.4),(x+1.65,1.4),
                  (x+1.65,-1.4),(x-1.65,-1.4)],.115,.585)
    lens = rounded(x,0,.56,2.92,2.39,.133,.45)
    yield "Reflector",case.cut(rounded(x,0,.56,2.92,2.39,.2,.45)),WHITE
    yield "Phosphor",lens,PHOSPHOR


def resistor():
    """UNI-ROYAL 1206 resistor, representative 3.2 × 1.6 × 0.55 mm envelope."""
    yield "Alumina",Part.makeBox(2.30,1.60,.40,V(-1.15,-.8,.055)),WHITE
    yield "Overcoat",Part.makeBox(2.30,1.60,.085,V(-1.15,-.8,.455)),(.15,.15,.17)
    for x in (-1.6,1.15):
        yield "Termination",Part.makeBox(.45,1.6,.55,V(x,-.8,0)),TIN


def export(out):
    global V, Part
    import FreeCAD as App
    import ImportGui
    import Part
    V = App.Vector
    for code, builder, size in [('C19268037',xt60,(16,8.1,19)),('C516132',led,(3.5,2.8,.70)),
                                ('C17887',resistor,(3.2,1.6,.55))]:
        doc = App.newDocument(code)
        for label,shape,color in builder():
            if not shape.isValid() or len(shape.Solids)!=1:
                raise RuntimeError(f"Invalid {code} {label}")
            obj = doc.addObject("Part::Feature",label)
            obj.Shape = shape
            obj.ViewObject.ShapeColor = color
        doc.recompute()
        dest = str(Path(out)/(code+'.step'))
        ImportGui.export(doc.Objects,dest)
        part = Part.read(dest)
        bounds = part.BoundBox
        if not part.isValid() or len(part.Solids)!=len(doc.Objects):
            raise RuntimeError(f"{code} STEP round trip failed")
        if max(abs(a-b) for a,b in zip((bounds.XLength,bounds.YLength,bounds.ZLength),size))>.001:
            raise RuntimeError(f"{code} dimensions differ {bounds}")
        App.closeDocument(doc.Name)


def main():
    out = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent/'3d'
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        macro = Path(work)/'build.FCMacro'
        error = Path(work)/'error'
        macro.write_text(
            'import runpy, traceback\ntry:\n'
            f"    runpy.run_path({str(Path(__file__).resolve())!r})['export']({work!r})\n"
            'except Exception:\n'
            f"    open({str(error)!r},'w').write(traceback.format_exc())\n"
            'Gui.getMainWindow().close()\n')
        subprocess.run(['xvfb-run','-a','freecad',str(macro)],check=True,timeout=90,
                       env=dict(os.environ, HOME=work,QT_QPA_PLATFORM='xcb'))
        if error.exists():
            raise RuntimeError(error.read_text())
        for code in ('C19268037','C516132','C17887'):
            path = Path(work)/(code+'.step')
            data = re.sub(r"'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d'","'2026-12-13T00:00:00'",path.read_text())
            (out/path.name).write_text(data)
            print(code, len(data),'bytes')


if __name__=='__main__':
    main()
