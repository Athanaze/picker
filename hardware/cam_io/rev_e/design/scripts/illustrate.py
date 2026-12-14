"""Rev E5 wiring and placement drawings from the KiCad board, assembly CSVs and top render."""
import argparse
import base64
import csv
import html
import math
from pathlib import Path

import cairosvg
from PIL import Image

from sexp import find, findall, load

ROOT = Path(__file__).resolve().parents[2]
DESIGN = ROOT / "design"
MEDIA = ROOT / "media"
INK, MUTED = "#132d48", "#415d72"
BLUE, GREEN, AMBER = "#135997", "#00685b", "#a34518"
PAGE = "#f7fafb"
W, H = 98, 100


def require(test, detail):
    if not test:
        raise ValueError(detail)


def rows(name):
    with (DESIGN / "production" / f"{name}_jlcpcb.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def rotate(x, y, deg):
    """Transform KiCad local mm into screen coordinates with Y down."""
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)


def read_board():
    board = load(DESIGN / "cam_io.kicad_pcb")
    require(find(find(board, "title_block"), "rev")[1] == "E5", "Review board revision")
    x0, y0 = find(find(board, "setup"), "aux_axis_origin")[1:]
    edges = [find(l, "start")[1:3] for l in findall(board, "gr_line")
             if find(l, "layer")[1] == "Edge.Cuts"]
    xx, yy = zip(*edges)
    require((min(xx), min(yy), max(xx), max(yy)) == (x0, y0-H, x0+W, y0), "Review outline")
    bom = [(ref, row["LCSC Part #"]) for row in rows("bom") for ref in row["Designator"].split(",")]
    codes = dict(bom)
    positions = rows("cpl")
    cpl = {r["Designator"]: (float(r["Mid X"].removesuffix("mm")),
                             H-float(r["Mid Y"].removesuffix("mm"))) for r in positions}
    require(len(codes) == len(bom) == len(positions) == len(cpl) == 141 and
            cpl.keys() == codes.keys() and all(r["Layer"] == "Top" for r in positions),
            "Review assembly placements")
    fps, centres, terminals = {}, {}, {}
    for fp in findall(board, "footprint"):
        props = {p[1]: p[2] for p in findall(fp, "property")}
        ref = props["Reference"]
        require(ref not in fps and find(fp, "layer")[1] == "F.Cu", ref)
        x, y, *angle = find(fp, "at")[1:]
        x, y = x-x0, y-y0+H
        theta = angle[0] if angle else 0
        fps[ref] = fp
        centres[ref] = (x, y, theta)
        if ref.startswith("H"):
            require(all(p[2] == "np_thru_hole" for p in findall(fp, "pad")), ref)
            continue
        require(props["LCSC"] == codes[ref] and math.dist((x,y), cpl[ref]) < .001, ref)
        terminals[ref] = []
        for pad in findall(fp, "pad"):
            if not find(pad, "net"):
                continue
            dx, dy = rotate(*find(pad, "at")[1:3], theta)
            terminals[ref].append((x+dx, y+dy, find(pad, "net")[1].removeprefix("/")))
    require(terminals.keys() == cpl.keys(), "Placement data differ from PCB")
    require(codes["J1"] == "C5187472" and codes["D8"] == "C22395569" and
            codes["F1"] == "C178931" and codes["K1"] == codes["K2"] == "C771743" and
            codes["R30"] == codes["R38"] == "C852635" and
            codes["R31"] == codes["R39"] == "C844262", "Review assembly BOM")
    # Verify the labelled connector pins in their actual on-board orientations.
    for i in range(1, 9):
        ref = f"J{i+6}"
        require([p[2] for p in sorted(terminals[ref], key=lambda p: p[1])] ==
                [f"VSW{i}", "GND", f"EXT{i}"], ref)
    for i, rail in enumerate(("PAN7", "TILT7"), 1):
        require([p[2] for p in sorted(terminals[f"J{4+i}"], key=lambda p: p[1])] ==
                ["GND", rail, f"PWM{i}"], rail)
        require([p[2] for p in sorted(terminals[f"J{2+i}"])] == ["GND", f"OUT{i}"], rail)
    require({p[2] for p in terminals["SW1"]} == {"+3V3", "BOOT"}, "BOOT pin")
    return fps, centres


class Drawing:
    def __init__(self, w, h):
        self.svg = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                    f'viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="DejaVu Sans">'
                    f'<rect width="100%" height="100%" fill="{PAGE}"/>']

    def text(self, x, y, label, size=22, col=INK, bold=False, anchor="start", angle=0):
        self.svg.append(f'<text transform="translate({x} {y}) rotate({angle})" text-anchor="{anchor}" '
                        f'font-weight="{700 if bold else 400}" font-size="{size}" fill="{col}">'
                        f'{html.escape(label)}</text>')

    def line(self, points, col=MUTED, width=2, dot=False):
        points_str = " ".join(f"{x},{y}" for x,y in points)
        self.svg.append(f'<polyline points="{points_str}" stroke="{col}" fill="none" '
                        f'stroke-width="{width}" stroke-linejoin="round"/>')
        if dot:
            x, y = points[-1]
            self.svg.append(f'<circle cx="{x}" cy="{y}" r="7" fill="{col}" stroke="white" stroke-width="3"/>')

    def save(self, name, scale, check):
        raw = ("".join(self.svg)+"</svg>").encode()
        png = cairosvg.svg2png(bytestring=raw, scale=scale)
        target = MEDIA / ("E5-"+name+".png")
        if check:
            require(target.read_bytes() == png, f"Stale {name} or different Cairo font stack")
        else:
            target.write_bytes(png)
        print(name, "verified" if check else "rendered", len(png), "bytes")


def guide(centres, check):
    g = Drawing(1900, 1630)
    text, path = g.text, g.line
    text(52, 73, "Camera arm   /   Connector guide", 45, INK, True)
    text(1846, 67, "REV E5    •    ASSEMBLY BOM 5    /    TOP VIEW", 22, GREEN, True, "end")
    path([(52,108),(1848,108)], INK, 3)
    # The KiCad orthographic render has transparent padding. Derive the board
    # scale and centre from the opaque PCB, ignoring the soft shadow.
    top = MEDIA / "E5-top.png"
    with Image.open(top) as img:
        left, up, right, bottom = img.getchannel("A").point(lambda p: 255 if p >= 192 else 0).getbbox()
        require(abs((right-left)/(bottom-up) - W/H) < .003, "Use component-side orthographic view")
        unit = 10.32
        x0, y0 = 950 - W*unit/2, 272
        sx, sy = W*unit/(right-left), H*unit/(bottom-up)
        png = base64.b64encode(top.read_bytes()).decode()
        g.svg.append(f'<image x="{x0-left*sx}" y="{y0-up*sy}" width="{img.width*sx}" '
                     f'height="{img.height*sy}" preserveAspectRatio="none" xlink:href="data:image/png;base64,{png}"/>')

    def at(ref, dx=0, dy=0):
        x,y,_ = centres[ref]
        return x0+(x+dx)*unit, y0+(y+dy)*unit

    def pins(x, y, parts, color):
        text(x, y, "PINS FROM TOP", 18, color, True)
        for j, (letter, label) in enumerate(parts):
            yy = y + 45 + j*49
            g.svg.append(f'<rect x="{x}" y="{yy-26}" rx="5" width="35" height="35" fill="{color}"/>')
            text(x+17.5, yy, letter, 21, "#fff", True, "middle")
            text(x+53, yy, label, 22)

    text(54, 165, "Switched outputs", 29, GREEN, True)
    text(54, 202, "12 V DC   /   0.5 A each", 23)
    text(54, 236, "Resistive loads only. No mains.", 21, MUTED)
    for ref, lab in [("J3","J3   OUT 1"), ("J4","J4   OUT 2")]:
        cx,cy = at(ref)
        text(cx, 165, lab, 24, GREEN, True, "middle")
        text(cx, 201, "GND    +12 V", 20, INK, False, "middle")
        path([(cx,219),(cx,cy-25)], GREEN, 3, True)
    # The jack mouth is offset from the footprint origin. See the DC-005H drawing.
    mx,my = at("J2", 2.4, -10.625)
    path([(1180,162),(mx,162),(mx,my)], AMBER, 3, True)
    text(1204, 171, "J2   12 V DC input   /   5 A max", 28, AMBER, True)
    text(1204, 208, "5.5 × 2.1 mm   /   Centre positive", 23)
    text(1204, 242, "Switch the adapter off before inserting the plug.", 21, MUTED)
    text(54, 365, "J7 – J14", 23, BLUE, True)
    text(54, 412, "End stops", 34, INK, True)
    text(54, 454, "S1 at top, S8 at bottom", 22, MUTED)
    ys = [at(f"J{i}")[1] for i in range(7,15)]
    path([(384,ys[0]),(384,ys[-1])], BLUE, 3)
    for i, cy in enumerate(ys,1):
        path([(384,cy),(415,cy)], BLUE, 3)
        text(370, cy+6, f"S{i}", 17, BLUE, True, "end")
    pins(54, 524, [("V","3.3 V via 220 Ω"),("G","Ground"),("S","Switch signal")], BLUE)
    text(54, 751, "Measured switch", 22, BLUE, True)
    for i, line in enumerate(["Black to G, white to S.", "Insulate red separately.", "Check continuity first."]):
        text(54, 792+35*i, line, 21, MUTED)
    text(54, 963, "Dry contacts use G and S.", 21, INK, True)
    text(54, 1003, "Leave unused inputs", 21, MUTED)
    text(54, 1036, "disabled in software.", 21, MUTED)
    text(1534, 365, "J5 AND J6", 21, GREEN, True)
    text(1534, 412, "PWM servos", 34, INK, True)
    text(1534, 465, "Check the cable order.", 22, MUTED)
    text(1534, 505, "Never apply 12 V.", 22, AMBER, True)
    for ref, lab in [("J5", "J5   Pan"), ("J6", "J6   Tilt")]:
        px, py = at(ref)
        path([(1513,py-14),(px+10,py-14)], GREEN, 3, True)
        text(1534, py+10, lab, 30, GREEN, True)
        pins(1534, py+63, [("G","Ground"),("+","6.99 V target"),("S","PWM signal")], GREEN)
    for ref, label, offset in [("D2","D2  Status", -100),("J1","J1  USB-C", -28),("SW1","SW1  BOOT", 24)]:
        px,py = at(ref)
        cx = px+offset
        stub = [(cx,1370),(cx,1339)]
        if ref == "D2":
            path(stub+[(px-36,1339),(px-36,py),(px-11,py)], BLUE, 2.5, True)
        else:
            path(stub+[(px,py+16)], BLUE, 2.5, True)
        text(cx, 1408, label, 22, BLUE, True, "middle")
    text(1056, 1362, "USB-C   /   Remove the marked strip first", 25, INK, True)
    text(1056, 1401, "For first install or recovery, hold BOOT while connecting USB.", 22, MUTED)
    text(1056, 1437, "Routine updates use the paired host and a working application.", 22, MUTED)
    path([(52,1490),(1848,1490)], INK, 2)
    text(54, 1550, "BENCH REVIEW", 21, AMBER, True)
    text(292, 1550, "Start with USB alone and all loads unplugged. Disconnect both supplies before changing any wiring.", 23)
    text(292, 1592, "Servo current, braking and heat still need measurement. The 5 A input limit applies to all loads together.", 21, MUTED)
    g.save("guide", 1.4, check)


def references(fps, centres, check):
    """Locate parts using KiCad lands and local pad angles, never the CPL feeder correction."""
    g = Drawing(2160, 2340)
    g.text(94, 79, "Assembly map   /   Component side", 46, INK, True)
    g.text(2060, 70, "REV E5    •    ASSEMBLY BOM 5    /    98 × 100 mm", 22, GREEN, True, "end")
    g.text(97, 126, "141 placements     /     120 surface mount     /     21 through-hole", 24, MUTED)
    orange = "#ec7e25"
    g.svg.append(f'<rect x="1495" y="104" width="28" height="21" rx="4" fill="{orange}"/>')
    g.text(1537, 124, "Pin 1 or A1 on oriented parts", 22, INK, True)
    unit = 20
    g.svg.append('<rect x="100" y="175" width="1960" height="2000" rx="40" fill="#dfebe8" '
                 'stroke="#48685f" stroke-width="4"/>')

    g.svg.append('<rect x="500" y="2095" width="460" height="48" rx="24" fill="white" stroke="#48685f" stroke-width="2"/>')
    g.svg.append('<path d="M540 2147V2171 M920 2147V2171" stroke="#a34518" stroke-width="5"/>')
    g.text(730,2166,"REMOVE",18,INK,True,"middle")

    def rect(x, y, w, h, color, rad=0, opacity=1):
        g.svg.append(f'<rect x="{x-w/2}" y="{y-h/2}" width="{w}" height="{h}" rx="{rad}" fill="{color}" opacity="{opacity}"/>')

    def body(obj):
        if not find(obj,"layer") or find(obj,"layer")[1] != "F.Fab":
            return
        shape = obj[0]
        if shape == "fp_rect":
            x1,y1 = find(obj,"start")[1:]
            x2,y2 = find(obj,"end")[1:]
            g.svg.append(f'<rect x="{min(x1,x2)}" y="{min(y1,y2)}" width="{abs(x1-x2)}" height="{abs(y1-y2)}" rx=".04"/>')
        elif shape == "fp_poly":
            pts = " ".join(f"{x},{y}" for _,x,y in findall(find(obj,"pts"),"xy"))
            g.svg.append(f'<polygon points="{pts}"/>')
        elif shape == "fp_circle":
            x,y = find(obj,"center")[1:]
            r = math.dist((x,y),find(obj,"end")[1:])
            g.svg.append(f'<circle cx="{x}" cy="{y}" r="{r}"/>')
        elif shape == "fp_line":
            x1,y1 = find(obj,"start")[1:]
            x2,y2 = find(obj,"end")[1:]
            g.svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')

    labels = []
    for ref, fp in fps.items():
        x,y,theta = centres[ref]
        cx,cy = 100+x*unit, 175+y*unit
        g.svg.append(f'<g transform="translate({cx} {cy}) scale({unit}) rotate({-theta})">')
        g.svg.append('<g fill="#f7fcfa" stroke="#88a89e" stroke-width=".05">')
        for obj in fp:
            if isinstance(obj,list) and obj[0].startswith("fp_"):
                body(obj)
        g.svg.append('</g>')
        oriented = ref[0] in "JUQDK" or ref in ("C20","C60")
        for pad in findall(fp,"pad"):
            x,y,*rot = find(pad,"at")[1:]
            w,h = find(pad,"size")[1:]
            relative = (rot[0] if rot else 0)-theta
            col = orange if oriented and pad[1] in ("1", "A1B12") else "#99b9b4"
            g.svg.append(f'<g transform="translate({x} {y}) rotate({-relative})">')
            if pad[2] != "np_thru_hole":
                radius = min(w,h)/2 if pad[3] in ("circle","oval") else 0
                if pad[3] == "roundrect":
                    radius = min(w,h)*find(pad,"roundrect_rratio")[1]
                rect(0,0,w,h,col,radius)
                if pad[3] == "custom":
                    for finger in findall(find(pad,"primitives"), "gr_rect"):
                        a,b = find(finger,"start")[1:]
                        c,d = find(finger,"end")[1:]
                        rect((a+c)/2,(b+d)/2,c-a,d-b,col)
            hole = find(pad,"drill")
            if hole:
                dw,dh = hole[2:] if hole[1] == "oval" else (hole[1],hole[1])
                rect(0,0,dw,dh,"#ffffff",min(dw,dh)/2)
            g.svg.append('</g>')
        g.svg.append('</g>')
        # Keep the lettering off pin 1 on oriented devices and off the holes.
        size = 15 if ref[0] in "RC" else 17
        angle = -90 if theta % 180 else 0
        if ref[0] == "H":
            size, angle, cy = 15, 0, cy+(48 if ref in ("H1","H2") else -47 if ref in ("H3","H4") else 24)
        if ref[0] == "J":
            size, angle = 23, 0
            if ref in ("J3","J4"):
                cy += 48
            elif ref == "J1":
                cy -= 76
            elif ref == "J2":
                cx += 48
                cy -= 108
            else:
                cx += 58 if int(ref[1:]) <= 6 else -58
                size = 19
        if ref[0] == "K" or ref in ("U1","L1","L2","SW1"):
            size,angle = 25,0
        if ref in ("U3","U4"):
            size, angle, cy = 21, 0, cy-55
        if ref in ("C20","C60"):
            size, angle, cy = 20, 0, cy+39
        if ref == "Q1":
            angle, cx = -90, cx+45
        labels.append((ref,cx,cy,size,angle))

    # Each text box, including its backing, must be disjoint from every other one.
    boxes = {}
    for ref,cx,cy,size,angle in labels:
        w, h = (len(ref)*.73+.6)*size, 1.35*size
        if angle:
            w,h = h,w
        for other, (ox,oy,ow,oh) in boxes.items():
            require(abs(cx-ox) >= (w+ow)/2 or abs(cy-oy) >= (h+oh)/2,
                    f"Overlapping assembly labels {ref} and {other}")
        boxes[ref] = (cx,cy,w,h)
        g.svg.append(f'<g transform="translate({cx} {cy}) rotate({angle})">')
        large = ref[0] in "JKUL" or ref in ("Q1","C20","C60","SW1")
        color = GREEN if ref[0] in "JK" else INK
        if large:
            rect(0,0,(len(ref)*.73+.6)*size,1.35*size,color,5)
            color = "#ffffff"
        elif ref[0] != "H":
            rect(0,0,(len(ref)*.73+.12)*size,1.13*size,"#f7fcfa",3,.48)
        g.text(0,size*.35,ref,size,color,True,"middle")
        g.svg.append("</g>")
    g.text(100, 2244, "J2 at the top    /    J1 at the bottom    /    H1–H4 mounting holes    /    H5–H7 tooling holes", 25, INK, True)
    g.text(100, 2291, "Verify orientation and polarity in the assembly preview. The diagram shows nominal lands and component outlines.", 23, MUTED)
    g.save("references", 1.5, check)



def port_detail(fp, pose, check):
    """Show the actual J1 pads and alignment drills relative to the finished edge."""
    x, y, angle = pose
    require(math.dist((x, y, angle), (31.5, 91.8, 0)) < .001, "Check USB connector position")
    unit, cx, cy = 24, 367, 272
    edge, lip = cy + unit*(H-y), cy + unit*5.04
    require(abs((edge-lip)/unit-3.16) < .001, "Check USB connector setback")
    slot = edge-4*unit
    strip = edge-1.6*unit
    svg = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="720" viewBox="0 0 1440 720">
<title>Rev E5 USB-C opening at J1 before and after trimming</title>
<desc>Top view. Disconnect all power. Cut only the narrow strip beneath the slot at the two printed marks, 22 and 41 mm from the left edge. Remove loose material before inserting a USB-C plug.</desc>
<rect width="1440" height="720" fill="{PAGE}"/>
<g font-family="DejaVu Sans, sans-serif" fill="{INK}">
<text x="48" y="61" font-size="36" font-weight="bold">J1   /   Open the USB-C port</text>
<text x="1392" y="58" font-size="21" font-weight="bold" fill="{GREEN}" text-anchor="end">REV E5    •    BOM 5    /    TOP VIEW</text>
<path d="M48 90 H1392" stroke="{INK}" stroke-width="3"/>
<text x="48" y="146" font-weight="bold" font-size="27">1    Cut only at the two marks</text>
<text x="754" y="146" font-weight="bold" font-size="27">2    Remove the strip and check the gap</text>
<defs>
<g id="pcb">
<rect x="48" y="184" width="638" height="{edge-184:.2f}" fill="#d5eae6"/>
<rect x="91" y="{slot:.2f}" width="552" height="57.6" rx="28.8" fill="{PAGE}" stroke="#6d8d8a" stroke-width="2"/>
<path d="M48 {edge:.2f} H686" stroke="{GREEN}" stroke-width="3"/>
<rect x="{cx-4.47*unit:.2f}" y="{lip-7.35*unit:.2f}" width="{8.94*unit:.2f}" height="{7.35*unit:.2f}" rx="5" fill="#f5fafb" stroke="{INK}" stroke-width="2.5"/>
<path d="M{cx-4.47*unit:.2f} {lip:.2f} h{8.94*unit:.2f}" stroke="{INK}" stroke-width="8"/>
<text x="{cx}" y="309" text-anchor="middle" font-size="25" font-weight="bold">J1</text>
<text x="{cx}" y="341" text-anchor="middle" font-size="22">USB-C</text>
</g>
<g id="contacts">
"""]
    counts = [0, 0, 0]
    for p in findall(fp, "pad"):
        dx, dy = find(p, "at")[1:3]
        w, h = find(p,"size")[1:3]
        a,b = cx+unit*dx, cy+unit*dy
        if p[2] == "np_thru_hole":
            counts[2] += 1
            svg.append(f'<circle cx="{a:.2f}" cy="{b:.2f}" r="{unit*w/2:.2f}" fill="white" stroke="{BLUE}" stroke-width="3"/>')
        else:
            require(p[2] == "smd" and "F.Paste" in find(p,"layers"), "J1 stencil")
            shell = p[1] == "SH"
            counts[int(shell)] += 1
            color = AMBER if shell else GREEN
            r = min(w,h)*unit*find(p,"roundrect_rratio")[1]
            svg.append(f'<rect x="{a-w*unit/2:.2f}" y="{b-h*unit/2:.2f}" width="{w*unit:.2f}" height="{h*unit:.2f}" rx="{r:.2f}" fill="{color}"/>')
    require(counts==[12,4,2], "J1 contacts, feet or holes")
    svg.append(f"""</g>
</defs>
<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#pcb"/>
<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#contacts"/>
<rect x="139" y="{strip:.2f}" width="456" height="38.4" fill="#fbdab6"/>
<text x="367" y="{edge-11:.2f}" text-anchor="middle" font-size="22" font-weight="bold" fill="#8d380c">REMOVE</text>
<path d="M139 {strip:.2f}V{edge:.2f}M595 {strip:.2f}V{edge:.2f}" stroke="#bb3b15" stroke-width="7"/>
<g font-size="22" font-weight="bold" text-anchor="middle" fill="#9d360b">
<text x="139" y="540">X 22</text><text x="595" y="540">X 41</text>
</g>
<path d="M139 478V512M595 478V512M130 488l9 -10l9 10M586 488l9 -10l9 10" stroke="{AMBER}" stroke-width="3" fill="none"/>
<g transform="translate(706 0)">
<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#pcb"/>
<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#contacts"/>
<rect x="139" y="{strip-3:.2f}" width="456" height="46" fill="{PAGE}"/>
<path d="M139 {strip:.2f}V{edge:.2f}M595 {strip:.2f}V{edge:.2f}" stroke="{GREEN}" stroke-width="3"/>
<rect x="199" y="{lip+4:.2f}" width="336" height="108" rx="8" fill="#cde3f5" stroke="{BLUE}" stroke-width="2.5"/>
<text x="367" y="457" text-anchor="middle" font-size="22" font-weight="bold" fill="{BLUE}">14 mm plug grip</text>
<path d="M139 484V545M595 484V545M139 533H595" stroke="{INK}" stroke-width="2"/>
<rect x="294" y="519" width="146" height="36" fill="{PAGE}"/>
<text x="367" y="541" text-anchor="middle" font-size="23" font-weight="bold">19 mm</text>
</g>
<path d="M48 579H1392" stroke="#b6c8cc" stroke-width="2"/>
<g font-size="22">
<text x="48" y="631" font-weight="bold">Disconnect all power and support the PCB.</text>
<text x="48" y="671">Use PCB shears at both lines. Avoid twisting.</text>
<text x="754" y="631" font-weight="bold">Clear debris and inspect J1 before use.</text>
<text x="754" y="671">Allow room for the cable bend and secure the lead.</text>
</g>""")
    svg.append("</g></svg>\n")
    dest = MEDIA / "E5-usb.svg"
    result = "\n".join(svg)
    if check:
        require(dest.read_text() == result, "Refresh the J1 graphic")
    else:
        dest.write_text(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="Compare the PNG files without writing.")
    options = cli.parse_args()
    footprints, poses = read_board()
    port_detail(footprints["J1"], poses["J1"], options.check)
    guide(poses, options.check)
    references(footprints, poses, options.check)
