"""Project JLCPCB CPL coordinates onto the final KiCad board independently."""
import csv
from math import cos, sin, radians, dist
import sys
from catalog import BOM, ROOT

DESIGN = ROOT.parent / "design"
sys.path.insert(0, str(DESIGN / "scripts"))
from sexp import find, findall, load

# Supplier and KiCad pin numbers differ on the LED. The switch has two
# internally connected legs per contact. J1 has four shell feet on SH.
ALIASES = {
    # STEIPU supplier NO, low winding, COM and high winding.
    "C771743": {"3": ["1"], "5": ["2"], "1": ["3"], "2": ["4"]},
    "C2297": {"1": ["2"], "2": ["1"]},
    "C318884": {"1": ["1"], "2": ["1"], "3": ["2"], "4": ["2"]},
    "C5187472": {"0": ["SH"]},
}
# See README. Project limits on library-to-library pad-centre deltas, in mm.
LIMITS = {"C22445513": .401, "C5359261": .428, "C20526": .139}

# Match supplier identifiers independently of the CAD generator. Each entry
# specifies local x, y and copper width, height in mm. Pin 8 uses its anchor.
LANDS = {
    "C22445513": {
        "1": (-1.40, -.75, .60, .25), "2": (-1.40, -.25, .60, .25),
        "3": (-1.40, .25, .60, .25), "4": (-1.40, .75, .60, .25),
        "5": (-.93, 1.40, .25, .60), "6": (.37, .85, .25, 1.70),
        "7": (.87, 1.40, .25, .60), "8": (.95, -.65, .40, 2.10),
        "9": (-.21, -.65, .40, 2.10), "10": (-.93, -1.40, .25, .60),
    },
    "C5359261": {"1": (-4.75, 0, 4.10, 4.10), "2": (4.75, 0, 4.10, 4.10)},
    "C5155559": {"1": (3.125, -2.4, 1.8, 4.3), "2": (-3.125, -2.4, 1.7, 3.8),
                 "3": (.175, 2.4, 3.8, 1.6)},
    "C587036": {"1": (-2.54, 0, 1.7, 1.7), "2": (0, 0, 1.7, 1.7), "3": (2.54, 0, 1.7, 1.7)},
}
JACK_SLOTS = {"1": (1, 3.5), "2": (.9, 3), "3": (3, .8)}


def verify_rpa_paste(ref, fp):
    # Two independent apertures on each of SW and PGND. Both gaps are 0.20 mm.
    expected = [(-.41, -1.70, -.01, -.75), (-.41, -.55, -.01, .40),
                (.245, 0, .495, .75), (.245, .95, .495, 1.70)]
    actual = []
    for obj in [fp, *findall(fp, "pad")]:
        check(not any(find(obj, k) for k in ("solder_paste_margin", "solder_paste_margin_ratio")),
              f"{ref}: unexpected paste override")
    for shape in fp:
        if not isinstance(shape, list) or not shape[0].startswith("fp_"):
            continue
        layer = find(shape, "layer")
        if not layer or layer[1] != "F.Paste":
            continue
        check(shape[0] == "fp_rect" and find(shape, "fill")[1] == "yes"
              and find(find(shape, "stroke"), "width")[1] == 0, f"{ref}: unexpected stencil shape")
        actual.append(tuple(find(shape, "start")[1:] + find(shape, "end")[1:]))
    check(sorted(actual) == expected, f"{ref}: incorrect split SW/PGND paste apertures")


def verify_land(ref, code, n, pad, pose, board_pose):
    label = f"{ref}.{n}"
    x, y, w, h = LANDS[code][n]
    at = find(pad, "at")
    angle = at[3] if len(at) > 3 else 0
    check(at[1:3] == [x, y] and find(pad, "size")[1:] == [w, h]
          and (angle - board_pose[2]) % 360 == 0
          and dist(project(*pose, x, y), project(*board_pose, x, y)) < .001,
          f"{label}: drawing centre, orientation or copper size")
    layers = set(find(pad, "layers")[1:])
    if code in ("C5155559", "C587036"):
        shape = "oval" if code == "C5155559" else "rect" if n == "1" else "circle"
        check(pad[2:4] == ["thru_hole", shape] and layers == {"*.Cu", "*.Mask"},
              f"{label}: through-hole land")
        if code == "C5155559":
            net = "/JACK" if n == "1" else "/GND"
            check(find(pad, "net")[1] == net, f"{label}: expected {net}")
        return
    expected_layers = {"F.Cu", "F.Mask"}
    if code != "C22445513" or n not in ("6", "9"):
        expected_layers.add("F.Paste")
    shape = "custom" if code == "C22445513" and n == "8" else "roundrect"
    check(pad[2:4] == ["smd", shape] and layers == expected_layers, f"{label}: copper, mask or paste")
    if shape == "roundrect":
        check(find(pad, "roundrect_rratio")[1] == .12, f"{label}: corner radius")
    else:
        from holes import rpa_vin_outline
        rpa_vin_outline(ref, pad, board_pose[2] % 360)
        check(find(pad, "net")[1] == "/VIN", f"{label}: expected VIN")



def usb_land(pin, x, y):
    # SHOU HAN TYPE-C 16P QTWT, component side with mouth toward +Y.
    if pin == "SH":
        return (5.20 if x > 0 else -5.20, 2.31 if y > 0 else -1.89), (1.70, 1.50 if y > 0 else 1.20)
    col = dict(zip("A1B12 A4B9 B8 A5 B7 A6 A7 B6 A8 B5 B4A9 B1A12".split(),
                   (-3.20, -2.40, -1.75, -1.25, -.75, -.25, .25, .75, 1.25, 1.75, 2.40, 3.20),
                   strict=True))
    check(pin in col, f"J1: unknown contact {pin}")
    # Shorten the four outer lands 0.05 mm on the peg side only.
    if abs(col[pin]) > 2:
        return (col[pin], -2.335), (.60, 1.05)
    return (col[pin], -2.31), (.30, 1.10)


def usb_locators(footprint):
    holes = [p for p in findall(footprint, "pad") if p[2] == "np_thru_hole"]
    check(len(holes) == 2, "J1: expected two locators")
    for x, d in ((-2.89, .70), (2.89, .70)):
        hole = next((p for p in holes if find(p, "at")[1:3] == [x, -1.24]), None)
        check(hole and hole[3] == "circle" and find(hole, "drill")[1:] == [d]
              and find(hole, "size")[1:] == [d, d] and not find(hole, "net"),
              f"J1: wrong locator at x={x}")


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def project(cx, cy, angle, x, y):
    # Local coordinates are screen-oriented, CPL coordinates point upwards.
    t = radians(angle)
    return cx + x*cos(t) + y*sin(t), cy + x*sin(t) - y*cos(t)


def read_cpl(path):
    coords = {}
    with path.open(newline="", encoding="utf-8-sig") as src:
        for row in csv.DictReader(src):
            ref = row["Designator"]
            check(ref not in coords and row["Layer"] == "Top", f"{ref}: duplicate or wrong layer")
            xy = [float(row[name].removesuffix("mm")) for name in ("Mid X", "Mid Y")]
            angle = float(row["Rotation"])
            check(angle in (0, 90, 180, 270), f"{ref}: unusual rotation")
            coords[ref] = (*xy, angle)
    return coords


def compare(ref, code, footprint, pkg, origin, pose):
    at = find(footprint, "at")
    board_pose = (at[1]-origin[0], origin[1]-at[2], at[3] if len(at) > 3 else 0)
    check(dist(pose[:2], board_pose[:2]) <= .001, f"{ref}: footprint origin moved")
    remaining = [p for p in findall(footprint, "pad") if p[2] != "np_thru_hole"]
    if code in LANDS:
        check(sorted(p[1] for p in remaining) == sorted(LANDS[code]), f"{ref}: drawing pin count")
    if code == "C22445513":
        verify_rpa_paste(ref, footprint)
    worst = 0
    drills = {i: (w, h) for i, w, h in pkg.get("drills", [])}
    for i, (number, x, y, w, h) in enumerate(pkg["pads"]):
        expected = project(*pose, x, y)
        for n in ALIASES.get(code, {}).get(number, [number]):
            def error(p):
                return dist(expected, project(*board_pose, *find(p, "at")[1:3]))
            matches = [p for p in remaining if p[1] == n]
            check(matches, f"{ref}: missing pin {n}")
            pad = min(matches, key=error)
            remaining.remove(pad)
            delta = error(pad)
            check(delta <= LIMITS.get(code, .100), f"{ref}.{n}: {delta:.4f} mm offset")
            worst = max(delta, worst)
            # The supplier's original drawing takes precedence over library rounding.
            if code in LANDS:
                verify_land(ref, code, n, pad, pose, board_pose)
            if code == "C5187472":
                pos, size = usb_land(n, x, y)
                check(dist(project(*pose, *pos), project(*board_pose, *find(pad, "at")[1:3])) < .001,
                      f"{ref}.{n}: SHOU HAN contact centre")
                check(tuple(find(pad, "size")[1:]) == size and len(find(pad, "at")) == 3,
                      f"{ref}.{n}: wrong copper land")
                check(pad[2] == "smd" and set(find(pad, "layers")[1:]) == {"F.Cu", "F.Mask", "F.Paste"}
                      and not find(pad, "drill")
                      and not any(find(obj, key) for obj in (pad, footprint)
                                  for key in ("solder_paste_margin", "solder_paste_margin_ratio")),
                      f"{ref}.{n}: missing surface land, paste or mask")
                if n == "SH":
                    check(find(pad, "net") == ["net", "/GND"], f"{ref}: shell foot must be grounded")
            if code == "C135409":
                # JDT figure 2, leads Ø0.51. Retain the EasyEDA supplier hole
                # locations but enlarge copper for hand assembly.
                check(delta < .001 and find(pad, "size")[1:] == [2, 2]
                      and find(pad, "drill")[1:] == [1.2] and pad[2] == "thru_hole"
                      and set(find(pad, "layers")[1:]) == {"*.Cu", "*.Mask"},
                      f"{ref}.{n}: A30-110 lead or ring mismatch")
            if code in ("C178931", "C771743", "C2564", "C48970442", "C22395569"):
                check(delta < .001 and find(pad, "size")[1:] == [w, h],
                      f"{ref}.{n}: land differs from supplier")
            check(bool(find(pad, "drill")) == (i in drills), f"{ref}.{n}: mounting type")
            if i in drills:
                drill = find(pad, "drill")
                actual = tuple(drill[2:]) if drill[1] == "oval" else (drill[1], drill[1])
                spec = drills[i]
                if code == "C5155559":
                    spec = JACK_SLOTS[n]
                elif code == "C587036":
                    spec = (1.05, 1.05)
                check(dist(spec, actual) < .001, f"{ref}.{n}: wrong drill {actual}")
    check(not remaining, f"{ref}: extra pins")
    if code == "C5187472":
        check(pose == (31.50, 8.20, 0), "J1: mouth offset from board edge")
        usb_locators(footprint)
    return worst


def verify(bom, lands, pcb=DESIGN/"cam_io.kicad_pcb", cpl=BOM.with_name("cpl_jlcpcb.csv")):
    refs = {ref: code for code, row in bom.items() for ref in row["refs"]}
    coords = read_cpl(cpl)
    check(refs.keys() == coords.keys(), f"BOM/CPL mismatch {refs.keys() ^ coords.keys()}")
    board = load(pcb)
    origin = find(find(board, "setup"), "aux_axis_origin")[1:3]
    results, footprints = {}, {}
    for fp in findall(board, "footprint"):
        props = {prop[1]: prop[2] for prop in findall(fp, "property")}
        ref = props["Reference"]
        if not any(p[2] != "np_thru_hole" for p in findall(fp, "pad")):
            continue
        check(ref in refs and ref not in results, f"{ref}: unexpected footprint")
        code = refs[ref]
        check(props.get("LCSC") == code and props.get("MPN") == bom[code]["mpn"],
              f"{ref}: code or MPN differs")
        check(find(fp, "layer")[1] == "F.Cu" and fp[1] == "cam_io:" + bom[code]["footprint"],
              f"{ref}: footprint or side differs")
        results[ref] = compare(ref, code, fp, lands[code], origin, coords[ref])
        footprints[ref] = fp
    check(results.keys() == refs.keys(), f"BOM names absent from PCB {refs.keys() - results.keys()}")
    from holes import verify_holes
    verify_holes(board)
    print(f"Matched {len(refs)} placements, top side only. Max library offsets in mm")
    for code in [*LIMITS, "other"]:
        values = [v for r, v in results.items() if (refs[r] if refs[r] in LIMITS else "other") == code]
        if values:
            print(f"  {code:<10} {max(values):.4f}")
    return footprints
