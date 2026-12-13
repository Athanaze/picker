"""Project JLCPCB CPL coordinates onto the final KiCad board independently."""
import csv
from math import cos, sin, radians, dist
import sys
from catalog import BOM, ROOT

DESIGN = ROOT.parent / "design"
sys.path.insert(0, str(DESIGN / "scripts"))
from sexp import find, findall, load

# Supplier and KiCad pin numbers differ on the LED. The switch has two
# internally connected legs per contact. J1 has four shell tabs on SH.
ALIASES = {
    "C2297": {"1": ["2"], "2": ["1"]},
    "C318884": {"1": ["1"], "2": ["1"], "3": ["2"], "4": ["2"]},
    "C22464422": {"EP": ["SH"]},
}
# See README. Project limits on library-to-library pad-centre deltas, in mm.
LIMITS = {"C311983": .202, "C20526": .139, "C381116": .101}


def usb_land(pin, x, y):
    # HRO TYPE-C-31-D-06A drawing, viewed from the component side.
    if pin == "SH":
        return (2.4 if x > 0 else -2.4, 2.15 if y > 0 else -2.15), (1.7, 1.1), (1.2, .6)
    side, index = pin[0], int(pin[1:])
    col = {1: -2.75, 4: -1.25, 5: -.75, 6: -.25, 7: .25, 8: .75, 9: 1.25, 12: 2.75}
    check(side in "AB" and index in col, f"J1: unknown contact {pin}")
    pos = (col[index], -.865) if side == "A" else (-col[index], .865)
    return pos, (.30, .87), None


def usb_locators(footprint):
    holes = [p for p in findall(footprint, "pad") if p[2] == "np_thru_hole"]
    check(len(holes) == 2, "J1: expected two locators")
    for x, d in ((-3.75, .50), (3.75, .50)):
        hole = next((p for p in holes if find(p, "at")[1:3] == [x, 0]), None)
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
            if code == "C311983":
                exact = project(*pose, x, 1.35 if y > 0 else -1.35)
                check(dist(exact, project(*board_pose, *find(pad, "at")[1:3])) < .001
                      and find(pad, "size")[1:] == [1.1, .6], f"{ref}: TI DDC land")
            if code == "C381116":
                exact = project(*pose, *{"1": (3, -2.35), "2": (-2.9, -2.35), "3": (0, 2.35)}[n])
                check(dist(exact, project(*board_pose, *find(pad, "at")[1:3])) < .001,
                      f"{ref}: XKB A1 slot centre")
            if code == "C22464422":
                pos, size, usb_drill = usb_land(n, x, y)
                check(dist(project(*pose, *pos), project(*board_pose, *find(pad, "at")[1:3])) < .001,
                      f"{ref}.{n}: HRO contact centre")
                check(tuple(find(pad, "size")[1:]) == size, f"{ref}.{n}: wrong copper land")
                if n == "SH":
                    check(pad[2:4] == ["thru_hole", "oval"]
                          and not any(layer.endswith(".Paste") for layer in find(pad, "layers")[1:]),
                          f"{ref}: wrong shell geometry or paste")
                else:
                    check(pad[2] == "smd" and {"F.Cu", "F.Paste", "F.Mask"} <= set(find(pad, "layers")),
                          f"{ref}.{n}: missing surface land, paste or mask")
            if code == "C135409":
                # JDT figure 2, leads Ø0.51. Retain the EasyEDA supplier hole
                # locations but enlarge copper for hand assembly.
                check(delta < .001 and find(pad, "size")[1:] == [2, 2]
                      and find(pad, "drill")[1:] == [1.2] and pad[2] == "thru_hole"
                      and set(find(pad, "layers")[1:]) == {"*.Cu", "*.Mask"},
                      f"{ref}.{n}: A30-110 lead or ring mismatch")
            if code in ("C2564", "C48970442", "C19077410"):
                check(delta < .001 and find(pad, "size")[1:] == [w, h],
                      f"{ref}.{n}: land differs from supplier")
            check(bool(find(pad, "drill")) == (i in drills), f"{ref}.{n}: mounting type")
            if i in drills:
                drill = find(pad, "drill")
                actual = tuple(drill[2:]) if drill[1] == "oval" else (drill[1], drill[1])
                spec = drills[i]
                if code == "C381116":
                    spec = (3.5, 1) if n == "3" else (1, 3.5)
                elif code == "C22464422":
                    spec = usb_drill
                check(dist(spec, actual) < .001, f"{ref}.{n}: wrong drill {actual}")
    check(not remaining, f"{ref}: extra pins")
    if code == "C22464422":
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
