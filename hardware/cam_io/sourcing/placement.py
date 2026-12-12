"""Project JLCPCB CPL coordinates onto the final KiCad board independently."""
import csv
from math import cos, sin, radians, dist
import sys
from catalog import BOM, ROOT

DESIGN = ROOT.parent / "design"
sys.path.insert(0, str(DESIGN / "scripts"))
from sexp import find, findall, load

# Supplier and KiCad pin numbers differ on the LED. The switch has two
# internally connected legs per contact. USB VBUS and GND lands are shared.
ALIASES = {
    "C2297": {"1": ["2"], "2": ["1"]},
    "C318884": {"1": ["1"], "2": ["1"], "3": ["2"], "4": ["2"]},
    "C2765186": {"13": ["SH"], "14": ["SH"], "A1B12": ["A1", "B12"],
                 "A4B9": ["A4", "B9"], "B4A9": ["B4", "A9"], "B1A12": ["B1", "A12"]},
}
# See README. Project limits on library-to-library pad-centre deltas, in mm.
LIMITS = {"C311983": .202, "C20526": .139, "C381116": .101}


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
            # Recommended land patterns for two parts differ from EasyEDA.
            if code == "C311983":
                exact = project(*pose, x, 1.35 if y > 0 else -1.35)
                check(dist(exact, project(*board_pose, *find(pad, "at")[1:3])) < .001
                      and find(pad, "size")[1:] == [1.1, .6], f"{ref}: TI DDC land")
            if code == "C381116":
                exact = project(*pose, *{"1": (3, -2.35), "2": (-2.9, -2.35), "3": (0, 2.35)}[n])
                check(dist(exact, project(*board_pose, *find(pad, "at")[1:3])) < .001,
                      f"{ref}: XKB A1 slot centre")
            check(bool(find(pad, "drill")) == (i in drills), f"{ref}.{n}: mounting type")
            if i in drills:
                drill = find(pad, "drill")
                actual = tuple(drill[2:]) if drill[1] == "oval" else (drill[1], drill[1])
                spec = drills[i]
                if code == "C381116":
                    spec = (3.5, 1) if n == "3" else (1, 3.5)
                elif code == "C2765186":
                    spec = (.6, 1.7 if y < 0 else 1.4)
                check(dist(spec, actual) < .001, f"{ref}.{n}: wrong drill {actual}")
    check(not remaining, f"{ref}: extra pins")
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
    print(f"Matched {len(refs)} placements, top side only. Max library offsets in mm")
    for code in [*LIMITS, "other"]:
        values = [v for r, v in results.items() if (refs[r] if refs[r] in LIMITS else "other") == code]
        if values:
            print(f"  {code:<10} {max(values):.4f}")
    return footprints
