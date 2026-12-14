#!/usr/bin/env python3
"""Plot outer routes and inner ground planes from the fabrication ZIP. Requires gerbonara 1.6.3 and CairoSVG."""
from pathlib import Path
import argparse
import hashlib
import math
import re
import warnings
from zipfile import ZipFile

import cairosvg
from gerbonara import ExcellonFile, GerberFile
from gerbonara.utils import MM

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "design/production/cam_io_E5_gerbers.zip"
OUTPUT = ROOT / "media/E5-copper.png"
PLANES = ROOT / "media/E5-planes.png"
LAND = "#63919a"
INK, MUTED, PAPER, FR4 = "#112c3b", "#465e68", "#f7f7f4", "#edf1f1"
GROUND, POWER, SERVO, SW, OTHER, LOGIC, DRILL = (
    "#265461", "#e57327", "#00845f", "#b13c86", "#3673cb", "#9a7104", "#06131d"
)


def netcolor(name):
    if name == "GND":
        return GROUND
    if name in ("VIN", "JACK", "FUSED", "AUX1", "AUX2", "OUT1", "OUT2"):
        return POWER
    if name in ("PAN7", "TILT7"):
        return SERVO
    if name in ("SW1", "SW2"):
        return SW
    if name in ("VBUS", "+3V3") or name.startswith("VSW"):
        return LOGIC
    return OTHER


def copper(source, inner):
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
    result, ground_pads, nets = [], [], set()
    for obj in layer.objects:
        if type(obj).__name__ == "Region":
            name = next(names)
        else:
            name = obj.attrs.get(".N", ("",))[0]
        if not name or not obj.polarity_dark:
            raise ValueError("Copper must have net attributes and positive polarity")
        nets.add(name.lstrip("/"))
        ink = netcolor(name.lstrip("/"))
        # The Gerber .P attribute identifies outer component lands. KiCad
        # emits .C on inner component pads and only .N on stitching vias.
        if ink == GROUND and isinstance(obj.attrs, dict) and (".P" in obj.attrs or ".C" in obj.attrs):
            ground_pads.append(shapes(obj, LAND))
        result.append(shapes(obj, ink))
    if next(names, None) is not None:
        raise ValueError("Mismatch between regions and metadata")
    if not {"VIN", "GND", "PAN7", "TILT7"} <= nets:
        raise ValueError("Power nets missing from plot")
    if inner and (region_nets != ["/GND"] or len(ground_pads) != 16):
        raise ValueError("Review ground plane details and through-hole pads")
    return "".join(result + ground_pads)


def shapes(obj, color):
    return "".join(str(p.to_svg(fg=color, bg=FR4)) for p in obj.to_primitives(unit=MM))


def label(x, y, value, size, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" fill="{color}" font-family="Noto Sans" '
            f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{value}</text>')


def detail(tag, left, centre, zoom, heading, notes):
    """Magnify an exact crop of the same plotted copper and drill geometry."""
    x, y = centre
    cx, cy = left+99, 1082
    clip = f"detail{left}"
    parts = [
        f'<clipPath id="{clip}"><rect x="{left}" y="1007" width="198" height="150" rx="10"/></clipPath>',
        f'<g clip-path="url(#{clip})"><use xlink:href="#{tag}" '
        f'transform="translate({cx} {cy}) scale({zoom} {-zoom}) translate({-x} {-y})"/></g>',
        label(left+216,1040,heading,24,INK,700),
    ]
    for i, line in enumerate(notes):
        parts.append(label(left+216,1080+i*31,line,21,MUTED,500))
    return parts


def draw(z, width, inner=False):
    def read(member):
        return z.read("cam_io-" + member).decode()

    edge = GerberFile.from_string(read("Edge_Cuts.gbr"))
    points = [(o.x1, o.y1) for o in edge.objects] + [(o.x2, o.y2) for o in edge.objects]
    w, h = map(max, zip(*points))
    radii = [math.hypot(o.cx, o.cy) for o in edge.objects if hasattr(o, "cx")]
    if (w, h) != (98, 100) or sorted(radii) != [1.2,1.2,2,2,2,2]:
        raise ValueError("Check the plot framing and connector labels against the new outline")
    border = "".join(shapes(o, "#6d8588") for o in edge.objects)
    drills = []
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*G90 header statement found.*", category=SyntaxWarning)
        for member in ("PTH.drl", "NPTH.drl"):
            file = ExcellonFile.from_string(read(member))
            drills.extend(shapes(o, DRILL) for o in file.objects)

    if inner:
        title, height = "Camera controller  /  Internal ground planes", 1200
        pair = [("In1_Cu.gbr", "L2,Inr", "In1.Cu", "Upper ground"),
                ("In2_Cu.gbr", "L3,Inr", "In2.Cu", "Lower ground")]
    else:
        title, height = "Camera controller  /  Outer copper", 960
        pair = [("F_Cu.gbr", "L1,Top", "F.Cu", "Front copper"),
                ("B_Cu.gbr", "L4,Bot", "B.Cu", "Back copper")]
    scale = 7.0
    bottom = 133 + h * scale
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="1600" height="{height}" viewBox="0 0 1600 {height}">',
        f'<rect width="1600" height="{height}" fill="{PAPER}"/>',
        label(45, 55, title, 35, weight=700),
        label(1554, 51, "REV E5     /     98 × 100 mm     /     4 LAYERS     /     1.6 mm FR-4", 21, MUTED, 600, "end"),
        '<path d="M45 76 H1555" stroke="#bac9c9" stroke-width="1.5"/>',
    ]
    weight = "0.5 oz" if inner else "1 oz"
    for i, (member, code, name, subtitle) in enumerate(pair):
        source = read(member)
        if f"TF.FileFunction,Copper,{code}*" not in source:
            raise ValueError(f"Incorrect copper layer in {member}")
        x = 45 + i * 794
        tag = code.split(",")[0]
        svg.extend([
            label(x,116,f"{tag}   /   {name}",25,GROUND,700),
            label(x+w*scale,116,f"{subtitle}   /   {weight}",24,INK,500,"end"),
            f'<defs><g id="{tag}">',
            f'<rect width="{w}" height="{h}" rx="{max(radii)}" fill="{FR4}"/>',
            copper(source, inner), *drills,
            f'<rect x="20" y="1.6" width="23" height="2.4" rx="1.2" fill="{PAPER}"/>', border,
            '</g></defs>',
            f'<use xlink:href="#{tag}" transform="translate({x} {bottom}) scale({scale} -{scale})"/>',
        ])
    svg.extend([
        label(45,870,"Gerber plots viewed from the component side",22,INK,700),
        label(1554,870,"Barrel jack at top    /    USB-C at bottom",22,MUTED,500,"end"),
        '<path d="M45 887 H1555" stroke="#bac9c9" stroke-width="1.5"/>',
    ])
    keys = [
        (45, GROUND, "Ground"), (220, POWER, "12 V bus + outputs"),
        (488, SERVO, "6.99 V servos"), (988, LOGIC, "Logic power"),
        (1210, OTHER, "Other nets"), (1418, DRILL, "Drills"),
    ]
    keys.append((726, LAND, "Ground pads") if inner else (726, SW, "Switch nodes"))
    for x, color, text in keys:
        svg += [f'<rect x="{x}" y="909" width="24" height="24" rx="5" fill="{color}"/>',
                label(x + 35, 930, text, 23, weight=500)]
        if color == GROUND and not inner:
            svg.append(f'<rect x="{x+12}" y="909" width="12" height="24" rx="3" fill="{LAND}"/>')
    if inner:
        svg.append('<path d="M45 959 H1555" stroke="#bac9c9" stroke-width="1.5"/>')
        # Coordinates are millimetres from the lower-left plotting origin.
        svg += detail("L2",45,(42.5,89.75),46,"J4 ground pad",
                      ["Four thermal spokes", "join the terminal", "to the plane."])
        svg += detail("L2",565,(31.5,11.7),28,"J1 data pair",
                      ["Solid ground under", "both USB traces.", "No data vias."])
        svg += detail("L2",1085,(70.12,71.25),35,"U3 converter",
                      ["Ground vias connect", "directly. VIN vias clear", "the ground plane."])
    svg.append("</svg>")
    return cairosvg.svg2png(bytestring="".join(svg).encode(), output_width=width)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Outer copper PNG")
    parser.add_argument("--planes", type=Path, help="Ground plane PNG alongside the outer plot by default")
    parser.add_argument("--width", type=int, default=3840)
    args = parser.parse_args()
    plane_path = args.planes or args.output.with_name(PLANES.name)
    if plane_path.resolve() == args.output.resolve():
        parser.error("Choose separate image paths for copper and planes")
    audit = ARCHIVE.with_name("artwork-audit.txt").read_text()
    for part in (ARCHIVE, ROOT / "design/cam_io.kicad_pcb"):
        digest = hashlib.sha256(part.read_bytes()).hexdigest()
        if f"{digest} {part.name}" not in audit.splitlines():
            parser.error(f"Refresh fabrication audit before rendering {part.name}")
    with ZipFile(ARCHIVE) as z:
        outer, inner = draw(z, args.width), draw(z, args.width, inner=True)
    args.output.write_bytes(outer)
    plane_path.write_bytes(inner)


if __name__ == "__main__":
    main()
