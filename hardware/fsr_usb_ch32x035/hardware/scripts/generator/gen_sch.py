#!/usr/bin/env python3
"""Generate fsr_usb_ch32x035.kicad_sch from design.py (KiCad 10 format, A4).

Pins not listed in a component's `wired` set get a short stub ending in a net label (signals), a power
symbol (power nets) or a no-connect flag (NC). Wired pins are joined by design.WIRES (orthogonal polylines
between pin ends and grid points), named by design.LABELS / design.POWER. Blocks get a frame and a title.
Connectivity is checked by `kicad-cli sch erc` and by comparing the exported netlist with design.py
(check_net.py).

    python3 gen_sch.py <hardware dir>
"""
import copy, math, os, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import Sym, S, find, findall
import design as D

OUT = sys.argv[1]
PROJ = "fsr_usb_ch32x035"
LIBF = os.path.join(OUT, "lib", PROJ + ".kicad_sym")
NS = uuid.UUID("3c5d2a8e-1f47-4b6a-9d0e-c3a2b7f41e55")
ROOT_UUID = str(uuid.uuid5(NS, "root-sheet"))
POWER_NETS = {"GND", "+3V3", "VBUS"}
G = D.G


def uid(*k):
    return str(uuid.uuid5(NS, "/".join(map(str, k))))


def r2(v):
    return round(v + 0.0, 4)


lib = sexp.load(LIBF)
SYMS = {s[1]: s for s in findall(lib, "symbol")}


def sym_pins(name):
    out = []

    def walk(n):
        for x in n:
            if isinstance(x, list):
                if x and x[0] == "pin":
                    at = find(x, "at")
                    out.append(dict(num=find(x, "number")[1], name=find(x, "name")[1], etype=str(x[1]),
                                    x=at[1], y=at[2], a=at[3]))
                else:
                    walk(x)
    walk(SYMS[name])
    return out


def xform(x, y, X, Y, rot, mirror=False):
    """library point -> schematic point (library y-up, schematic y-down, CCW rotation; mirror = about the
    symbol's vertical axis, applied after the rotation as KiCad does)."""
    t = math.radians(rot)
    xr = x * math.cos(t) - y * math.sin(t)
    yr = x * math.sin(t) + y * math.cos(t)
    if mirror:
        xr = -xr
    return r2(X + xr), r2(Y - yr)


items = []
used_syms = set()
pwr_count = [0]
PIN_XY = {}          # "REF.PIN" -> (x, y) in mm


def prop(name, val, x, y, angle=0, hide=False, justify=None, size=1.27):
    p = S(":property", name, val, S(":at", r2(x), r2(y), angle))
    if hide:
        p.append(S(":hide", ":yes"))
    p.append(S(":show_name", ":no"))
    p.append(S(":do_not_autoplace", ":no"))
    eff = S(":effects", S(":font", S(":size", size, size)))
    if justify:
        eff.append(S(":justify", *[Sym(j) for j in justify]))
    p.append(eff)
    return p


def place_symbol(libname, ref, value, X, Y, rot, fields, pins_present, in_bom=True, on_board=True,
                 ref_pos=None, val_pos=None, hide_value=False, mirror=False):
    used_syms.add(libname)
    sym = SYMS[libname]
    u = uid("sym", ref)
    inst = S(":symbol", S(":lib_id", "%s:%s" % (PROJ, libname)), S(":at", r2(X), r2(Y), rot))
    if mirror:
        inst.append(S(":mirror", ":y"))
    inst += [S(":unit", 1), S(":body_style", 1), S(":exclude_from_sim", ":no"),
             S(":in_bom", Sym("yes" if in_bom else "no")), S(":on_board", Sym("yes" if on_board else "no")),
             S(":in_pos_files", Sym("yes" if in_bom else "no")), S(":dnp", ":no"), S(":uuid", u)]
    lp = {p[1]: p for p in findall(sym, "property")}

    def lpos(name):
        at = find(lp[name], "at") if name in lp else None
        if at is None:
            return X, Y
        return xform(at[1], at[2], X, Y, rot, mirror)
    rx, ry = ref_pos if ref_pos else lpos("Reference")
    vx, vy = val_pos if val_pos else lpos("Value")
    is_pwr = ref.startswith("#")
    fang = rot if rot in (90, 270) else 0
    jl = (["right"] if (mirror or rot == 180) else ["left"]) if (ref_pos and rot in (0, 180)) else None
    inst.append(prop("Reference", ref, rx, ry, fang, hide=is_pwr, justify=jl))
    inst.append(prop("Value", value, vx, vy, fang, hide=hide_value, justify=jl))
    for k, v in fields:
        inst.append(prop(k, v, X, Y, 0, hide=True))
    for p in pins_present:
        inst.append(S(":pin", p, S(":uuid", uid("pin", ref, p))))
    inst.append(S(":instances", S(":project", PROJ, S(":path", "/" + ROOT_UUID, S(":reference", ref), S(":unit", 1)))))
    items.append(inst)
    return u


def power_symbol(net, x, y, direction):
    """power symbol whose pin is at (x,y); graphic extends in `direction` (deg, screen, 0=right, 90=up)."""
    pwr_count[0] += 1
    ref = "#PWR%03d" % pwr_count[0]
    if net == "GND":
        rot = {270: 0, 90: 180, 0: 90, 180: 270}[direction]
    else:
        rot = {90: 0, 270: 180, 0: 270, 180: 90}[direction]
    d = math.radians(direction)
    off = 3.6 if net != "GND" else 3.9
    vx, vy = x + off * math.cos(d), y - off * math.sin(d)
    if direction in (0, 180):
        vx += (2.2 if direction == 0 else -2.2)
    place_symbol(net, ref, net, x, y, rot, [("Footprint", ""), ("Datasheet", ""), ("Description", "")], ["1"],
                 in_bom=False, on_board=True)
    inst = items[-1]
    for p in findall(inst, "property"):
        if p[1] == "Value":
            at = find(p, "at")
            at[1], at[2], at[3] = r2(vx), r2(vy), 0


def label(net, x, y, direction):
    ang = {0: 0, 180: 180, 90: 90, 270: 270}[direction]
    just = ["left", "bottom"] if direction in (0, 90) else ["right", "bottom"]
    items.append(S(":label", net, S(":at", r2(x), r2(y), ang), S(":fields_autoplaced", ":yes"),
                   S(":effects", S(":font", S(":size", 1.27, 1.27)), S(":justify", *[Sym(j) for j in just])),
                   S(":uuid", uid("label", net, x, y))))


SEGS = []            # (x1, y1, x2, y2) wires, mm


def wire(x1, y1, x2, y2):
    SEGS.append((r2(x1), r2(y1), r2(x2), r2(y2)))


def noconnect(x, y):
    items.append(S(":no_connect", S(":at", r2(x), r2(y)), S(":uuid", uid("nc", x, y))))


def text(s, x, y, size=1.27, bold=False):
    f = S(":font", S(":size", size, size))
    if bold:
        f.append(S(":bold", ":yes"))
    items.append(S(":text", s, S(":exclude_from_sim", ":no"), S(":at", r2(x), r2(y), 0),
                   S(":effects", f, S(":justify", ":left", ":top")), S(":uuid", uid("text", s, x, y))))


def frame(title, x0, y0, x1, y1):
    items.append(S(":rectangle", S(":start", r2(x0), r2(y0)), S(":end", r2(x1), r2(y1)),
                   S(":stroke", S(":width", 0.2), S(":type", ":dash"), S(":color", 72, 72, 160, 1)),
                   S(":fill", S(":type", ":none")), S(":uuid", uid("frame", title))))
    text(title, x0 + 1.5, y0 + 1.2, 1.8, bold=True)


# ------------------------------------------------------------------ components
for c in D.C:
    X, Y = c["at"][0] * G, c["at"][1] * G
    rot = c["at"][2]
    mir = c.get("mirror", False)
    pins = sym_pins(c["sym"])
    fields = [("Footprint", "%s:%s" % (PROJ, c["fp"]) if c["fp"] else ""),
              ("Datasheet", ""), ("Description", c.get("note", "")),
              ("LCSC", c["lcsc"]), ("MPN", c["mpn"])]
    two_pin = c["sym"] in ("R", "C")
    ref_pos = val_pos = None
    if "rp" in c:
        ref_pos, val_pos = (X + c["rp"][0], Y + c["rp"][1]), (X + c["vp"][0], Y + c["vp"][1])
    elif two_pin and rot == 0:
        ref_pos, val_pos = (X + 2.0, Y - 0.8), (X + 2.0, Y + 1.6)
    elif two_pin and rot == 90:
        ref_pos, val_pos = (X - 2.0, Y - 2.2), (X - 2.0, Y + 3.0)
    place_symbol(c["sym"], c["ref"], c["value"], X, Y, rot, fields, [p["num"] for p in pins],
                 in_bom=c.get("bom", True), ref_pos=ref_pos, val_pos=val_pos, mirror=mir)
    wired = c.get("wired", set())
    seen = {}
    for p in pins:
        px, py = xform(p["x"], p["y"], X, Y, rot, mir)
        PIN_XY["%s.%s" % (c["ref"], p["num"])] = (px, py)
        net = c["pins"].get(p["num"])
        key = (px, py)
        if key in seen:
            if net is not None and seen[key] is not None and net != seen[key]:
                raise SystemExit("stacked pin conflict %s %s" % (c["ref"], p["num"]))
            continue
        seen[key] = net
        if net is None:
            if c["pins"]:
                raise SystemExit("pin %s.%s has no net in design.py" % (c["ref"], p["num"]))
            continue
        if net == "NC":
            noconnect(px, py)
            continue
        if p["num"] in wired:
            continue
        a = p["a"] + 180 + rot
        if mir:
            a = 180 - a
        outward = a % 360
        L = 2.54
        d = math.radians(outward)
        ex, ey = r2(px + L * math.cos(d)), r2(py - L * math.sin(d))
        wire(px, py, ex, ey)
        if net in POWER_NETS:
            power_symbol(net, ex, ey, outward)
        else:
            label(net, ex, ey, outward)


# ------------------------------------------------------------------ explicit wires
def pt(tok):
    if isinstance(tok, str):
        return PIN_XY[tok]
    return (tok[0] * G, tok[1] * G)


for path in D.WIRES:
    pts = [pt(t) for t in path]
    for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
        if abs(x1 - x2) > 1e-6 and abs(y1 - y2) > 1e-6:      # L-route: horizontal first
            wire(x1, y1, x2, y1); wire(x2, y1, x2, y2)
        else:
            wire(x1, y1, x2, y2)
for net, (gx, gy), d in D.LABELS:
    label(net, gx * G, gy * G, d)
for net, (gx, gy), d in D.POWER:
    power_symbol(net, gx * G, gy * G, d)
for net, (gx, gy) in D.PWR_FLAGS:
    x, y = gx * G, gy * G
    pwr_count[0] += 1
    place_symbol("PWR_FLAG", "#FLG%02d" % pwr_count[0], "PWR_FLAG", x, y, 0,
                 [("Footprint", ""), ("Datasheet", ""), ("Description", "")], ["1"], in_bom=False)
    wire(x, y, x, y + 2.54)
    power_symbol(net, x, y + 2.54, 270)

# split wires at T-joints, then junction dots where >= 3 wire ends / pins meet
segs = [s for s in SEGS if (s[0], s[1]) != (s[2], s[3])]
ends = {(s[0], s[1]) for s in segs} | {(s[2], s[3]) for s in segs}
changed = True
while changed:
    changed = False
    for i, (x1, y1, x2, y2) in enumerate(segs):
        for (px, py) in ends:
            inside = ((abs(x1 - x2) < 1e-6 and abs(px - x1) < 1e-6 and min(y1, y2) + 1e-6 < py < max(y1, y2) - 1e-6) or
                      (abs(y1 - y2) < 1e-6 and abs(py - y1) < 1e-6 and min(x1, x2) + 1e-6 < px < max(x1, x2) - 1e-6))
            if inside:
                segs[i:i + 1] = [(x1, y1, px, py), (px, py, x2, y2)]
                changed = True
                break
        if changed:
            break
segs = sorted(set(segs))
deg = {}
for x1, y1, x2, y2 in segs:
    for p in ((x1, y1), (x2, y2)):
        deg[p] = deg.get(p, 0) + 1
for x1, y1, x2, y2 in segs:
    items.append(S(":wire", S(":pts", S(":xy", x1, y1), S(":xy", x2, y2)),
                   S(":stroke", S(":width", 0), S(":type", ":default")), S(":uuid", uid("wire", x1, y1, x2, y2))))
pinpts = set(PIN_XY.values())
for p, n in sorted(deg.items()):
    if n + (1 if p in pinpts else 0) >= 3:
        items.append(S(":junction", S(":at", p[0], p[1]), S(":diameter", 0), S(":color", 0, 0, 0, 0),
                       S(":uuid", uid("junction", p))))

for title, (x0, y0, x1, y1) in D.FRAMES:
    frame(title, x0 * G, y0 * G, x1 * G, y1 * G)
for (gx, gy), s, size in D.TEXTS:
    text(s, gx * G, gy * G, size)

libsyms = []
for name in sorted(used_syms):
    s = copy.deepcopy(SYMS[name])
    s[1] = "%s:%s" % (PROJ, name)
    libsyms.append(s)

sch = S(":kicad_sch", S(":version", 20260306), S(":generator", "eeschema"), S(":generator_version", "10.0"),
        S(":uuid", ROOT_UUID), S(":paper", "A4"),
        S(":title_block", S(":title", "picker FSR hand sensor (CH32X035F7P6)"),
          S(":date", "2026-11-30"), S(":rev", "A"), S(":company", "picker (github.com/Athanaze/picker), MIT licence"),
          S(":comment", 1, "JLCPCB Economic PCBA, parts on top only"),
          S(":comment", 2, "F1..F4 = thumb, index, middle, ring = PA0, PA1, PA4, PA5")),
        S(":lib_symbols", *libsyms), *items,
        S(":sheet_instances", S(":path", "/", S(":page", "1"))), S(":embedded_fonts", ":no"))
sexp.save(sch, os.path.join(OUT, PROJ + ".kicad_sch"))
print("wrote", os.path.join(OUT, PROJ + ".kicad_sch"), "items", len(items), "symbols", len(used_syms))
