"""Simple 3D model of the XKB TS-1187A-B-A-B tact switch (5.1 x 5.1 x 1.5 mm, LCSC C318884), own work (MIT).

KiCad's library footprint for this switch points to a model that kicad-packages3D does not ship, and the
EasyEDA model has no stated licence, so this script draws a plain one from the datasheet envelope:
body 5.1 x 5.1 mm, total height 1.5 mm, 4 gull-wing legs at y = +-1.85 mm (pitch 3.7) reaching x = +-3.25 mm
(lead span 6.5). Origin = footprint origin (body centre), z = 0 on the board.

    freecadcmd -c "import sys; sys.argv=['x','<out.step>']; exec(open('make_models.py').read())"

The STEP written by FreeCAD has no colours; add_step_colours() then adds AP214 styled items, one colour per
solid, so KiCad's renderer shows a black body, a steel cover and a dark actuator.
"""
import re
import sys

import FreeCAD as App
import Part

OUT = sys.argv[1]


def box(x0, y0, z0, x1, y1, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))


solids = []
colours = []
# black plastic base
solids.append(box(-2.55, -2.55, 0.0, 2.55, 2.55, 0.70)); colours.append((0.10, 0.10, 0.10))
# steel cover plate
solids.append(box(-2.50, -2.50, 0.70, 2.50, 2.50, 0.90)); colours.append((0.78, 0.78, 0.80))
# round actuator, 2.6 mm, up to 1.5 mm
solids.append(Part.makeCylinder(1.3, 0.60, App.Vector(0, 0, 0.90))); colours.append((0.20, 0.20, 0.22))
# 4 gull-wing legs (tin): flat foot on the board + riser into the body
for sx in (-1, 1):
    for sy in (-1, 1):
        y = sy * 1.85
        foot = box(min(sx * 2.55, sx * 3.25), y - 0.35, 0.0, max(sx * 2.55, sx * 3.25), y + 0.35, 0.15)
        solids.append(foot); colours.append((0.85, 0.85, 0.85))

comp = Part.makeCompound(solids)
comp.exportStep(OUT)


def add_step_colours(path, rgb):
    """Append AP214 colour styling (one STYLED_ITEM per MANIFOLD_SOLID_BREP, in file order)."""
    txt = open(path, encoding="latin-1").read()
    head, data_end = txt.split("ENDSEC;\nEND-ISO-10303-21;")[0], "ENDSEC;\nEND-ISO-10303-21;\n"
    breps = [int(m.group(1)) for m in re.finditer(r"#(\d+)\s*=\s*MANIFOLD_SOLID_BREP", txt)]
    ctx = re.search(r"#(\d+)\s*=\s*\(\s*GEOMETRIC_REPRESENTATION_CONTEXT", txt)
    if len(breps) != len(rgb) or not ctx:
        raise SystemExit("colour mapping failed: %d solids, %d colours" % (len(breps), len(rgb)))
    n = max(int(m.group(1)) for m in re.finditer(r"#(\d+)\s*=", txt)) + 1
    lines, items = [], []
    for brep, (r, g, b) in zip(breps, rgb):
        ids = list(range(n, n + 8)); n += 8
        lines += ["#%d=COLOUR_RGB('',%.3f,%.3f,%.3f);" % (ids[0], r, g, b),
                  "#%d=FILL_AREA_STYLE_COLOUR('',#%d);" % (ids[1], ids[0]),
                  "#%d=FILL_AREA_STYLE('',(#%d));" % (ids[2], ids[1]),
                  "#%d=SURFACE_STYLE_FILL_AREA(#%d);" % (ids[3], ids[2]),
                  "#%d=SURFACE_SIDE_STYLE('',(#%d));" % (ids[4], ids[3]),
                  "#%d=SURFACE_STYLE_USAGE(.BOTH.,#%d);" % (ids[5], ids[4]),
                  "#%d=PRESENTATION_STYLE_ASSIGNMENT((#%d));" % (ids[6], ids[5]),
                  "#%d=STYLED_ITEM('color',(#%d),#%d);" % (ids[7], ids[6], brep)]
        items.append(ids[7])
    lines.append("#%d=MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',(%s),#%s);"
                 % (n, ",".join("#%d" % i for i in items), ctx.group(1)))
    # FreeCAD stamps the local file path and time into the header: replace with neutral values
    head = re.sub(r"FILE_NAME\('[^']*','[^']*'", "FILE_NAME('SW_XKB_TS-1187A.step','2026-11-30T00:00:00'", head)
    head = re.sub(r"PRODUCT\('[^']*',\s*'[^']*'", "PRODUCT('SW_XKB_TS-1187A','SW_XKB_TS-1187A'", head)
    open(path, "w", encoding="latin-1").write(head + "\n".join(lines) + "\n" + data_end)


add_step_colours(OUT, colours)
print("wrote", OUT, "solids", len(solids))
