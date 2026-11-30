"""Tiny KiCad-10 board writer: places library footprints with nets from a KiCad XML netlist,
adds tracks / vias / zones / outline / silkscreen text and writes a .kicad_pcb file."""
import copy, math, os, uuid, xml.etree.ElementTree as ET
import sexp
from sexp import Sym, S, find, findall, remove

NS = uuid.UUID("6f0b6c1e-6a52-4f5e-9a1c-2f5f0c3f5d10")

def uid(*k):
    return str(uuid.uuid5(NS, "pcb/" + "/".join(map(str, k))))

def r4(v):
    return round(v + 0.0, 4)

def rot(px, py, deg):
    """footprint-local -> board offset, KiCad convention (deg CCW on screen, y down)."""
    t = math.radians(deg)
    return (px * math.cos(t) + py * math.sin(t), -px * math.sin(t) + py * math.cos(t))


class Netlist:
    def __init__(self, path):
        t = ET.parse(path).getroot()
        self.comps = {}
        for c in t.find("components"):
            ref = c.get("ref")
            fields = {f.get("name"): (f.text or "") for f in (c.find("fields") or [])}
            self.comps[ref] = dict(ref=ref, value=c.findtext("value"), footprint=c.findtext("footprint"),
                                   tstamp=c.find("tstamps").text if c.find("tstamps") is not None else c.findtext("tstamp"),
                                   fields=fields, props={p.get("name"): p.get("value") for p in c.findall("property")})
        self.pin_net = {}
        self.nets = []
        for n in t.find("nets"):
            name = n.get("name")
            if name.startswith("unconnected-("):       # KiCad escapes '/' from pin names inside net names
                name = "unconnected-(" + name[len("unconnected-("):].replace("/", "{slash}")
            self.nets.append(name)
            for nd in n.findall("node"):
                self.pin_net[(nd.get("ref"), nd.get("pin"))] = name


class Board:
    def __init__(self, netlist, lib_dir, lib_name):
        self.nl = netlist
        self.lib_dir = lib_dir
        self.lib_name = lib_name
        self.fps = {}        # ref -> dict(node, x, y, rot, side, pads)
        self.items = []      # tracks / vias / zones / graphics
        self.nets = ["", *sorted(set(netlist.nets))]

    # ------------------------------------------------------------------ parts
    def place(self, ref, x, y, angle=0, side="F", ref_text=None, ref_hide=False, val_hide=True):
        c = self.nl.comps[ref]
        lib, name = c["footprint"].split(":")
        fp = sexp.load(os.path.join(self.lib_dir, name + ".kicad_mod"))
        node = S(":footprint", "%s:%s" % (lib, name), S(":layer", "F.Cu" if side == "F" else "B.Cu"),
                 S(":uuid", uid("fp", ref)), S(":at", r4(x), r4(y), r4(angle if side == "F" else -angle)))
        flip = side == "B"
        def fl(layer):
            if not flip:
                return layer
            return layer.replace("F.", "#").replace("B.", "F.").replace("#", "B.")
        def fix_xy(e):
            if flip and e is not None:
                e[2] = -e[2]
        pads = []
        for it in fp[2:]:
            if not isinstance(it, list):
                continue
            h = it[0]
            if h in ("version", "generator", "generator_version", "layer", "tedit", "embedded_fonts"):
                continue
            it = copy.deepcopy(it)
            if h == "property":
                at = find(it, "at")
                fix_xy(at)
                if len(at) < 4:
                    at.append(0)
                at[3] = r4(angle if side == "F" else -angle) if it[1] != "Reference" else (0 if not flip else 0)
                lay = find(it, "layer")
                if lay:
                    lay[1] = fl(lay[1])
                if it[1] == "Reference":
                    it[2] = ref
                    if ref_text is not None:
                        at[1], at[2] = ref_text[0], ref_text[1]
                        at[3] = ref_text[2] if len(ref_text) > 2 else 0
                    remove(it, "hide")
                    if ref_hide:
                        it.insert(4, S(":hide", ":yes"))
                if it[1] == "Value":
                    it[2] = c["value"]
                    remove(it, "hide")
                    if val_hide:
                        it.insert(4, S(":hide", ":yes"))
                if flip:
                    eff = find(it, "effects")
                    if eff is not None and find(eff, "justify") is None:
                        eff.append(S(":justify", ":mirror"))
                it.insert(len(it), S(":uuid", uid("prop", ref, it[1])))
                node.append(it)
                continue
            if h == "pad":
                num = it[1]
                at = find(it, "at")
                fix_xy(at)
                la = at[3] if len(at) > 3 else 0
                if len(at) > 3:
                    at[3] = r4(la + angle) if not flip else r4(-la - angle)
                else:
                    if angle:
                        at.append(r4(angle if not flip else -angle))
                lays = find(it, "layers")
                for i in range(1, len(lays)):
                    lays[i] = fl(lays[i])
                net = self.nl.pin_net.get((ref, str(num))) if num != "" else None
                remove(it, "net")
                if net:
                    it.append(S(":net", net))
                it.append(S(":uuid", uid("pad", ref, num, len(pads))))
                node.append(it)
                lx, ly = find(it, "at")[1], find(it, "at")[2]
                ox, oy = rot(lx, ly, angle if not flip else -angle)
                pads.append(dict(num=str(num), x=r4(x + ox), y=r4(y + oy), net=net,
                                 size=find(it, "size")[1:3]))
                continue
            if h in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_text"):
                lay = find(it, "layer")
                if lay:
                    lay[1] = fl(lay[1])
                if flip:
                    for k in ("start", "end", "center", "mid", "at"):
                        fix_xy(find(it, k))
                    pts = find(it, "pts")
                    if pts:
                        for p in pts[1:]:
                            p[2] = -p[2]
                if h == "fp_text":
                    at = find(it, "at")
                    if len(at) < 4:
                        at.append(0)
                    at[3] = r4(angle) if not flip else r4(-angle)
                    if flip:
                        eff = find(it, "effects")
                        if eff is not None and find(eff, "justify") is None:
                            eff.append(S(":justify", ":mirror"))
                it.append(S(":uuid", uid("g", ref, len(node))))
                node.append(it)
                continue
            if h == "zone":
                # footprint zones (e.g. the mounting-hole keep-out) are stored in BOARD coordinates in a
                # .kicad_pcb, but footprint-relative in the .kicad_mod: rotate + translate every point
                for xy in findall(find(find(it, "polygon"), "pts"), "xy"):
                    lx, ly = xy[1], (-xy[2] if flip else xy[2])
                    ox, oy = rot(lx, ly, angle if not flip else -angle)
                    xy[1], xy[2] = r4(x + ox), r4(y + oy)
                lays = find(it, "layers") or find(it, "layer")
                for i in range(1, len(lays)):
                    lays[i] = fl(lays[i])
                remove(it, "uuid")
                it.insert(2, S(":uuid", uid("zone", ref, len(node))))
                node.append(it)
                continue
            if h == "model":
                if flip:
                    rotn = find(it, "rotate")
                    xyz = find(rotn, "xyz")
                    xyz[2] = r4(xyz[2] + 180)  # mirror to bottom: rotate about Y
                    off = find(it, "offset")
                    # KiCad handles flipping of models itself; keep as is
                    xyz[2] = r4(xyz[2] - 180)
                node.append(it)
                continue
            node.append(it)
        # schematic link
        node.insert(5, S(":path", "/" + c["tstamp"]) if c["tstamp"] else S(":path", "/"))
        node.insert(6, S(":sheetname", "/"))
        node.insert(7, S(":sheetfile", "fsr_usb_ch32x035.kicad_sch"))
        # schematic fields -> footprint properties (keeps schematic parity clean)
        for k in ("Datasheet", "Description"):
            v = c["fields"].get(k, "")
            found = False
            for p in findall(node, "property"):
                if p[1] == k:
                    p[2] = v; found = True
            if not found:
                node.insert(5, S(":property", k, v, S(":at", 0, 0, 0), S(":layer", "F.Fab" if side == "F" else "B.Fab"),
                                 S(":hide", ":yes"), S(":uuid", uid("prop", ref, k)),
                                 S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15)))))
        for k in ("LCSC", "MPN"):
            v = c["fields"].get(k, c["props"].get(k, "")) or ""
            node.insert(5, S(":property", k, v, S(":at", 0, 0, 0), S(":layer", "F.Fab" if side == "F" else "B.Fab"),
                             S(":hide", ":yes"), S(":uuid", uid("prop", ref, k)),
                             S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15)))))
        self.fps[ref] = dict(node=node, x=x, y=y, rot=angle, side=side, pads=pads)
        return self.fps[ref]

    def pad(self, ref, num, idx=0):
        ps = [p for p in self.fps[ref]["pads"] if p["num"] == str(num)]
        p = ps[idx]
        return (p["x"], p["y"])

    def padnet(self, ref, num):
        return [p for p in self.fps[ref]["pads"] if p["num"] == str(num)][0]["net"]

    # ------------------------------------------------------------------ copper
    def track(self, net, pts, w=0.2, layer="F.Cu"):
        for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
            if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
                continue
            self.items.append(S(":segment", S(":start", r4(x1), r4(y1)), S(":end", r4(x2), r4(y2)), S(":width", w),
                                S(":layer", layer), S(":net", net), S(":uuid", uid("seg", net, x1, y1, x2, y2, layer))))

    def via(self, net, x, y, size=0.6, drill=0.3):
        self.items.append(S(":via", S(":at", r4(x), r4(y)), S(":size", size), S(":drill", drill),
                            S(":layers", "F.Cu", "B.Cu"), S(":net", net), S(":uuid", uid("via", net, x, y))))

    def zone(self, net, layer, pts, priority=0, clearance=0.2, min_thickness=0.2, thermal_gap=0.3,
             thermal_bridge=0.3, connect="thermal", name=None, keepout=None, island_removal="remove"):
        z = S(":zone", S(":net", net or ""), S(":layer", layer), S(":uuid", uid("zone", net, layer, pts[0])),
              S(":hatch", ":edge", 0.5))
        if name:
            z.append(S(":name", name))
        if priority:
            z.append(S(":priority", priority))
        if keepout:
            z.append(S(":keepout", S(":tracks", Sym(keepout.get("tracks", "allowed"))),
                       S(":vias", Sym(keepout.get("vias", "allowed"))), S(":pads", Sym(keepout.get("pads", "allowed"))),
                       S(":copperpour", Sym(keepout.get("copperpour", "not_allowed"))),
                       S(":footprints", Sym(keepout.get("footprints", "allowed")))))
        else:
            cp = S(":connect_pads", S(":clearance", clearance))
            if connect == "solid":
                cp.insert(1, Sym("yes"))
            elif connect == "none":
                cp.insert(1, Sym("no"))
            z.append(cp)
            z.append(S(":min_thickness", min_thickness))
            z.append(S(":filled_areas_thickness", ":no"))
            z.append(S(":fill", ":yes", S(":thermal_gap", thermal_gap), S(":thermal_bridge_width", thermal_bridge),
                       S(":island_removal_mode", {"remove": 0, "keep": 1}[island_removal])))
        z.append(S(":polygon", S(":pts", *[S(":xy", r4(x), r4(y)) for x, y in pts])))
        self.items.append(z)

    # ------------------------------------------------------------------ graphics
    def outline_roundrect(self, x0, y0, x1, y1, r):
        L = "Edge.Cuts"
        def line(a, b):
            self.items.append(S(":gr_line", S(":start", r4(a[0]), r4(a[1])), S(":end", r4(b[0]), r4(b[1])),
                                S(":stroke", S(":width", 0.1), S(":type", ":default")), S(":layer", L),
                                S(":uuid", uid("edge", a, b))))
        def arc(s, m, e):
            self.items.append(S(":gr_arc", S(":start", r4(s[0]), r4(s[1])), S(":mid", r4(m[0]), r4(m[1])),
                                S(":end", r4(e[0]), r4(e[1])), S(":stroke", S(":width", 0.1), S(":type", ":default")),
                                S(":layer", L), S(":uuid", uid("arc", s, e))))
        k = r * (1 - math.sqrt(0.5))
        line((x0 + r, y0), (x1 - r, y0)); arc((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
        line((x1, y0 + r), (x1, y1 - r)); arc((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1))
        line((x1 - r, y1), (x0 + r, y1)); arc((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))
        line((x0, y1 - r), (x0, y0 + r)); arc((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))

    def text(self, s, x, y, size=1.0, thick=0.15, layer="F.SilkS", angle=0, justify=None, bold=False):
        eff = S(":effects", S(":font", S(":size", size, size), S(":thickness", thick)))
        if bold:
            find(eff, "font").append(S(":bold", ":yes"))
        j = list(justify or [])
        if layer.startswith("B."):
            j.append("mirror")
        if j:
            eff.append(S(":justify", *[Sym(v) for v in j]))
        self.items.append(S(":gr_text", s, S(":at", r4(x), r4(y), angle), S(":layer", layer),
                            S(":uuid", uid("txt", s, x, y, layer)), eff))

    def line(self, a, b, layer="F.SilkS", w=0.15):
        self.items.append(S(":gr_line", S(":start", r4(a[0]), r4(a[1])), S(":end", r4(b[0]), r4(b[1])),
                            S(":stroke", S(":width", w), S(":type", ":default")), S(":layer", layer),
                            S(":uuid", uid("gl", a, b, layer))))

    def rect(self, a, b, layer="F.SilkS", w=0.15, fill=False):
        self.items.append(S(":gr_rect", S(":start", r4(a[0]), r4(a[1])), S(":end", r4(b[0]), r4(b[1])),
                            S(":stroke", S(":width", w), S(":type", ":default")), S(":fill", Sym("yes" if fill else "no")),
                            S(":layer", layer), S(":uuid", uid("gr", a, b, layer))))

    # ------------------------------------------------------------------ output
    def write(self, path, title_block, thickness=1.6, aux_origin=(0, 0)):
        layers = S(":layers",
                   S(0, "F.Cu", ":signal"), S(2, "B.Cu", ":signal"),
                   S(9, "F.Adhes", ":user", "F.Adhesive"), S(11, "B.Adhes", ":user", "B.Adhesive"),
                   S(13, "F.Paste", ":user"), S(15, "B.Paste", ":user"),
                   S(5, "F.SilkS", ":user", "F.Silkscreen"), S(7, "B.SilkS", ":user", "B.Silkscreen"),
                   S(1, "F.Mask", ":user"), S(3, "B.Mask", ":user"),
                   S(17, "Dwgs.User", ":user", "User.Drawings"), S(19, "Cmts.User", ":user", "User.Comments"),
                   S(21, "Eco1.User", ":user", "User.Eco1"), S(23, "Eco2.User", ":user", "User.Eco2"),
                   S(25, "Edge.Cuts", ":user"), S(27, "Margin", ":user"),
                   S(31, "F.CrtYd", ":user", "F.Courtyard"), S(29, "B.CrtYd", ":user", "B.Courtyard"),
                   S(35, "F.Fab", ":user"), S(33, "B.Fab", ":user"))
        diel = thickness - 2 * 0.035 - 2 * 0.01
        stack = S(":stackup",
                  S(":layer", "F.SilkS", S(":type", "Top Silk Screen"), S(":color", "White")),
                  S(":layer", "F.Paste", S(":type", "Top Solder Paste")),
                  S(":layer", "F.Mask", S(":type", "Top Solder Mask"), S(":color", "Green"), S(":thickness", 0.01)),
                  S(":layer", "F.Cu", S(":type", "copper"), S(":thickness", 0.035)),
                  S(":layer", "dielectric 1", S(":type", "core"), S(":thickness", r4(diel)), S(":material", "FR4"),
                    S(":epsilon_r", 4.5), S(":loss_tangent", 0.02)),
                  S(":layer", "B.Cu", S(":type", "copper"), S(":thickness", 0.035)),
                  S(":layer", "B.Mask", S(":type", "Bottom Solder Mask"), S(":color", "Green"), S(":thickness", 0.01)),
                  S(":layer", "B.Paste", S(":type", "Bottom Solder Paste")),
                  S(":layer", "B.SilkS", S(":type", "Bottom Silk Screen"), S(":color", "White")),
                  S(":copper_finish", "HAL SnPb"), S(":dielectric_constraints", ":no"))
        setup = S(":setup", stack, S(":pad_to_mask_clearance", 0), S(":allow_soldermask_bridges_in_footprints", ":no"),
                  S(":tenting", S(":front", ":yes"), S(":back", ":yes")),
                  S(":aux_axis_origin", r4(aux_origin[0]), r4(aux_origin[1])),
                  S(":grid_origin", r4(aux_origin[0]), r4(aux_origin[1])),
                  S(":pcbplotparams", S(":layerselection", Sym("0x00000000_00000000_55555555_5755f5ff")),
                    S(":plot_on_all_layers_selection", Sym("0x00000000_00000000_00000000_00000000")),
                    S(":usegerberextensions", ":no"), S(":usegerberattributes", ":yes"),
                    S(":usegerberadvancedattributes", ":yes"), S(":creategerberjobfile", ":no"),
                    S(":svgprecision", 4), S(":plotframeref", ":no"), S(":mode", 1), S(":useauxorigin", ":no"),
                    S(":outputdirectory", "production/gerbers/")))
        nets = [S(":net", i, n) for i, n in enumerate(self.nets)]
        board = S(":kicad_pcb", S(":version", 20260206), S(":generator", "pcbnew"), S(":generator_version", "10.0"),
                  S(":general", S(":thickness", thickness), S(":legacy_teardrops", ":no")),
                  S(":paper", "A4"), title_block, layers, setup,
                  *[f["node"] for f in self.fps.values()], *self.items, S(":embedded_fonts", ":no"))
        # KiCad 10 boards reference nets by name; drop the numeric table (not in v10 format)
        sexp.save(board, path)
