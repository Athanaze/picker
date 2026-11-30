#!/usr/bin/env python3
"""Generate fsr_usb_rp2040.kicad_sch from design.py (KiCad 10 format).

Every used pin gets a short wire stub ending in a net label (signals) or a power symbol
(power nets); unused pins get a no-connect flag. Connectivity is therefore explicit and
verified by `kicad-cli sch erc` and by comparing the exported netlist with design.py.
"""
import copy, math, os, sys, uuid
sys.path.insert(0, os.path.dirname(__file__))
import sexp
from sexp import Sym, S, find, findall
import design as D

OUT = sys.argv[1]
PROJ = "fsr_usb_rp2040"
LIBF = os.path.join(OUT, "lib", PROJ + ".kicad_sym")
NS = uuid.UUID("6f0b6c1e-6a52-4f5e-9a1c-2f5f0c3f5d10")
ROOT_UUID = str(uuid.uuid5(NS, "root-sheet"))
POWER_NETS = {"GND", "+3V3", "+3V3A", "+1V1", "VBUS"}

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

def xform(x, y, X, Y, rot):
    """library point -> schematic point (library y-up, schematic y-down, CCW rotation)."""
    t = math.radians(rot)
    xr = x * math.cos(t) - y * math.sin(t)
    yr = x * math.sin(t) + y * math.cos(t)
    return r2(X + xr), r2(Y - yr)

def font(size=1.27):
    return S(":effects", S(":font", S(":size", size, size)))

items = []          # top-level schematic items
used_syms = set()
pwr_count = [0]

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
                 ref_pos=None, val_pos=None, hide_value=False):
    used_syms.add(libname)
    sym = SYMS[libname]
    u = uid("sym", ref)
    inst = S(":symbol", S(":lib_id", "%s:%s" % (PROJ, libname)), S(":at", r2(X), r2(Y), rot), S(":unit", 1),
             S(":body_style", 1), S(":exclude_from_sim", ":no"), S(":in_bom", Sym("yes" if in_bom else "no")),
             S(":on_board", Sym("yes" if on_board else "no")), S(":in_pos_files", Sym("yes" if in_bom else "no")),
             S(":dnp", ":no"), S(":uuid", u))
    # default property positions from library, transformed
    lp = {p[1]: p for p in findall(sym, "property")}
    def lpos(name):
        at = find(lp[name], "at") if name in lp else None
        if at is None:
            return X, Y
        return xform(at[1], at[2], X, Y, rot)
    rx, ry = ref_pos if ref_pos else lpos("Reference")
    vx, vy = val_pos if val_pos else lpos("Value")
    is_pwr = ref.startswith("#")
    fang = rot if rot in (90, 270) else 0   # field angle is stored relative to the symbol: keep text horizontal
    jl = ["left"] if (ref_pos and rot in (0, 180)) else None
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
    """power symbol whose pin is at (x,y); graphic extends in `direction` (deg, screen, 0=right,90=up)."""
    pwr_count[0] += 1
    ref = "#PWR%03d" % pwr_count[0]
    if net == "GND":
        rot = {270: 0, 90: 180, 0: 90, 180: 270}[direction]
    else:
        rot = {90: 0, 270: 180, 0: 270, 180: 90}[direction]
    # value text: a bit beyond the symbol along direction
    d = math.radians(direction)
    off = 3.6 if net != "GND" else 3.9
    vx, vy = x + off * math.cos(d), y - off * math.sin(d)
    if direction in (0, 180):
        vx += (2.2 if direction == 0 else -2.2)
        vy += 0
    place_symbol(net, ref, net, x, y, rot, [("Footprint", ""), ("Datasheet", ""), ("Description", "")], ["1"],
                 in_bom=False, on_board=True, val_pos=None)
    # fix value position (keep horizontal text, centred)
    inst = items[-1]
    for p in findall(inst, "property"):
        if p[1] == "Value":
            at = find(p, "at"); at[1], at[2] = r2(vx), r2(vy)

def label(net, x, y, direction):
    ang = {0: 0, 180: 180, 90: 90, 270: 270}[direction]
    just = ["left", "bottom"] if direction in (0, 90) else ["right", "bottom"]
    items.append(S(":label", net, S(":at", r2(x), r2(y), ang), S(":fields_autoplaced", ":yes"),
                   S(":effects", S(":font", S(":size", 1.27, 1.27)), S(":justify", *[Sym(j) for j in just])),
                   S(":uuid", uid("label", net, x, y))))

def wire(x1, y1, x2, y2):
    items.append(S(":wire", S(":pts", S(":xy", r2(x1), r2(y1)), S(":xy", r2(x2), r2(y2))),
                   S(":stroke", S(":width", 0), S(":type", ":default")), S(":uuid", uid("wire", x1, y1, x2, y2))))

def noconnect(x, y):
    items.append(S(":no_connect", S(":at", r2(x), r2(y)), S(":uuid", uid("nc", x, y))))

def text(s, x, y, size=1.8):
    items.append(S(":text", s, S(":exclude_from_sim", ":no"), S(":at", r2(x), r2(y), 0),
                   S(":effects", S(":font", S(":size", size, size)), S(":justify", ":left", ":bottom")),
                   S(":uuid", uid("text", s))))

G = D.G
# per-pin stub lengths for the RP2040 top row (staggered so power-symbol labels do not collide)
STUB_OVERRIDE = {("U1", "43"): 7.62, ("U1", "44"): 7.62, ("U1", "50"): 7.62, ("U1", "23"): 7.62}

done_points = {}
for c in D.C:
    X, Y = c["at"][0] * G, c["at"][1] * G
    rot = c["at"][2]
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
                 in_bom=c.get("bom", True), ref_pos=ref_pos, val_pos=val_pos)
    # stacked pins: handle each location once
    seen = {}
    for p in pins:
        px, py = xform(p["x"], p["y"], X, Y, rot)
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
        if key in done_points:
            raise SystemExit("pin point collision %s.%s with %s" % (c["ref"], p["num"], done_points[key]))
        done_points[key] = "%s.%s" % (c["ref"], p["num"])
        if net == "NC":
            noconnect(px, py)
            continue
        outward = (p["a"] + 180 + rot) % 360
        L = STUB_OVERRIDE.get((c["ref"], p["num"]), 2.54)
        d = math.radians(outward)
        ex, ey = r2(px + L * math.cos(d)), r2(py - L * math.sin(d))
        wire(px, py, ex, ey)
        if net in POWER_NETS:
            power_symbol(net, ex, ey, outward)
        else:
            label(net, ex, ey, outward)

# power flags: PWR_FLAG + power symbol share the same point
for net, (gx, gy) in D.PWR_FLAGS:
    x, y = gx * G, gy * G
    pwr_count[0] += 1
    place_symbol("PWR_FLAG", "#FLG%02d" % pwr_count[0], "PWR_FLAG", x, y, 0,
                 [("Footprint", ""), ("Datasheet", ""), ("Description", "")], ["1"], in_bom=False)
    wire(x, y, x, y + 2.54)
    power_symbol(net, x, y + 2.54, 270)

for (gx, gy), s, size in D.TEXTS:
    text(s, gx * G, gy * G, size)

# lib_symbols
libsyms = []
for name in sorted(used_syms):
    s = copy.deepcopy(SYMS[name])
    s[1] = "%s:%s" % (PROJ, name)
    libsyms.append(s)

sch = S(":kicad_sch", S(":version", 20260306), S(":generator", "eeschema"), S(":generator_version", "10.0"),
        S(":uuid", ROOT_UUID), S(":paper", "A3"),
        S(":title_block", S(":title", "FSR-USB RP2040: 4-channel fingertip force sensor to USB"),
          S(":date", "2026-11-30"), S(":rev", "1.0"), S(":company", "SO-101 / Amazing Hand raspberry picker"),
          S(":comment", 1, "Core follows Raspberry Pi RP2040 Minimal Design R3 (MIT)"),
          S(":comment", 2, "JLCPCB Economic PCBA, top side. F1..F4=GPIO26..29, LED=GPIO25")),
        S(":lib_symbols", *libsyms), *items,
        S(":sheet_instances", S(":path", "/", S(":page", "1"))), S(":embedded_fonts", ":no"))
sexp.save(sch, os.path.join(OUT, PROJ + ".kicad_sch"))
print("wrote", os.path.join(OUT, PROJ + ".kicad_sch"), "items", len(items), "symbols", len(used_syms))
