#!/usr/bin/env python3
"""Plot the fabrication ZIP directly. Requires gerbonara 1.6.3 and CairoSVG."""
from pathlib import Path
import argparse
import math
import re
import warnings
from zipfile import ZipFile

import cairosvg
from gerbonara import ExcellonFile, GerberFile
from gerbonara.utils import MM

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "design/production/cam_io_B_gerbers.zip"
OUTPUT = ROOT / "media/copper.png"
INK, MUTED, PAPER, FR4 = "#112c3b", "#465e68", "#f7f7f4", "#edf1f1"
GROUND, POWER, SERVO, SW, OTHER, LOGIC, DRILL = (
    "#265461", "#e57327", "#00845f", "#b13c86", "#3673cb", "#9a7104", "#06131d"
)


def netcolor(name):
    if name == "GND":
        return GROUND
    if name in ("VIN", "JACK", "FUSED", "AUX1", "AUX2", "OUT1", "OUT2"):
        return POWER
    if name in ("PAN6", "TILT6"):
        return SERVO
    if name in ("SW1", "SW2"):
        return SW
    if name in ("VBUS", "+3V3") or name.startswith("VSW"):
        return LOGIC
    return OTHER


def copper(source):
    # KiCad exports X2 metadata as G04 comments. Gerbonara's region parser
    # in 1.6.3 does not carry attributes, so retain the active TO.N at G36.
    region_nets, active = [], None
    for line in source.splitlines():
        if line.startswith("G04 #@! TO.N,"):
            active = line.split(",", 1)[1].removesuffix("*")
        elif line in ("G04 #@! TD*", "G04 #@! TD.N*"):
            active = None
        elif line == "G36*":
            if not active:
                raise ValueError("Unlabelled copper region")
            region_nets.append(active)
    source = re.sub(r"^G04 #@! (T[OFAD].*?\*)$", r"%\1%", source, flags=re.M)
    layer = GerberFile.from_string(source)
    names = iter(region_nets)
    result, ground_pads = [], []
    for obj in layer.objects:
        if type(obj).__name__ == "Region":
            name = next(names)
        else:
            name = obj.attrs.get(".N", ("",))[0]
        ink = netcolor(name.lstrip("/"))
        if ink == GROUND and isinstance(obj.attrs, dict) and ".P" in obj.attrs:
            ground_pads.append(shapes(obj, "#63919a"))
        result.append(shapes(obj, ink))
    if next(names, None) is not None:
        raise ValueError("Mismatch between regions and metadata")
    return "".join(result + ground_pads)


def shapes(obj, color):
    return "".join(str(p.to_svg(fg=color, bg=FR4)) for p in obj.to_primitives(unit=MM))


def label(x, y, value, size, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-family="Noto Sans" '
            f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{value}</text>')


def draw(z, width):
    def read(member):
        return z.read("cam_io-" + member).decode()

    edge = GerberFile.from_string(read("Edge_Cuts.gbr"))
    points = [(o.x1, o.y1) for o in edge.objects] + [(o.x2, o.y2) for o in edge.objects]
    w, h = map(max, zip(*points))
    radii = [math.hypot(o.cx, o.cy) for o in edge.objects if hasattr(o, "cx")]
    if (w, h) != (98, 90) or radii != [2] * 4:
        raise ValueError("Check the plot framing and connector labels against the new outline")
    border = "".join(shapes(o, "#6d8588") for o in edge.objects)
    drills = []
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*G90 header statement found.*", category=SyntaxWarning)
        for member in ("PTH.drl", "NPTH.drl"):
            file = ExcellonFile.from_string(read(member))
            drills.extend(shapes(o, DRILL) for o in file.objects)

    scale = 7.5
    y = 146
    bottom = y + h * scale
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="960" viewBox="0 0 1600 960">',
        f'<rect width="1600" height="960" fill="{PAPER}"/>',
        label(45, 59, "Camera arm controller", 39, weight=700),
        label(1554, 55, "REV B     /     98 × 90 mm     /     GERBER", 23, MUTED, 600, "end"),
        '<path d="M45 81 H1555" stroke="#bac9c9" stroke-width="1.5"/>',
    ]
    for i, (member, name, title) in enumerate([
        ("F_Cu.gbr", "F.Cu", "Front copper"),
        ("B_Cu.gbr", "B.Cu", "Back copper"),
    ]):
        x = 45 + i * 775
        cx = x + 54.7 * scale
        ux = x + 31 * scale
        svg.extend([
            label(x, 125, name, 29, GROUND, 700),
            label(x + 87, 125, title, 27, INK, 500),
            label(cx, 120, "12 V jack", 21, MUTED, 500, "middle"),
            f'<path d="M{cx} 126 V144" stroke="{MUTED}" stroke-width="2"/>',
            f'<g transform="translate({x} {bottom}) scale({scale} -{scale})">',
            f'<rect width="{w}" height="{h}" rx="{radii[0]}" fill="{FR4}"/>',
            copper(read(member)),
            *drills,
            border,
            '</g>',
            f'<path d="M{ux} {bottom+2} v12" stroke="{MUTED}" stroke-width="2"/>',
            label(ux, 858, "USB-C", 21, MUTED, 500, "middle"),
        ])
    svg.extend([
        label(673, 859, "Both layers from component side", 23, MUTED, 500, "middle"),
        '<path d="M45 882 H1555" stroke="#bac9c9" stroke-width="1.5"/>',
    ])
    keys = [
        (45, GROUND, "Ground"), (236, POWER, "12 V bus + outputs"),
        (537, SERVO, "6 V servo"), (742, SW, "Switch nodes"),
        (989, LOGIC, "Logic power"), (1221, OTHER, "Other nets"), (1433, DRILL, "Drills"),
    ]
    for x, color, text in keys:
        svg += [f'<rect x="{x}" y="906" width="24" height="24" rx="5" fill="{color}"/>',
                label(x + 35, 927, text, 23, weight=500)]
        if color == GROUND:
            svg.append(f'<rect x="{x+12}" y="906" width="12" height="24" rx="3" fill="#63919a"/>')
    svg.append("</svg>")
    return cairosvg.svg2png(bytestring="".join(svg).encode(), output_width=width)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--width", type=int, default=3840)
    args = parser.parse_args()
    with ZipFile(args.archive) as z:
        args.output.write_bytes(draw(z, args.width))


if __name__ == "__main__":
    main()
