# /// script
# requires-python = ">=3.11,<3.15"
# dependencies = ["shapely==2.2.0"]
# ///
"""Measure Rev C planar copper on the saved board. Run --audit without KiCad."""
import argparse
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CAD = ROOT / "cooling/spreader.py"
PCB = ROOT / "design/cam_io.kicad_pcb"
EXTRACT = HERE / "extract.py"
REPORT = HERE / "coverage.json"
LAYERS = {"F":"F.Cu", "I1":"In1.Cu", "I2":"In2.Cu", "B":"B.Cu"}


def hashes():
    paths = (PCB, CAD, EXTRACT, HERE.parent/"fields/extract.py", HERE/"coverage.py")
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def footprints():
    # The plate drawing uses XY from the lower left, viewed from above.
    pads = next(ast.literal_eval(n.value) for n in ast.parse(CAD.read_text()).body
                if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id == "PADS")
    return {k: list(pads[k]) for k in ("U3 / L1", "U4 / L2")}


def report():
    from shapely.geometry import Polygon, Point, LineString, box
    from shapely.ops import unary_union

    sources = hashes()
    raw = subprocess.run([os.getenv("KICAD_PYTHON", "/usr/bin/python3"), "-B", str(EXTRACT)],
                         stdout=subprocess.PIPE, check=True)
    data = json.loads(raw.stdout)
    if data["refill"] or data["sha256"] != sources["design/cam_io.kicad_pcb"]:
        raise ValueError("Save the refilled board before measuring the copper")

    outline = Polygon(data["edge"])
    xmin, ymin, xmax, ymax = outline.bounds
    if not (math.isclose(xmax-xmin, 98) and math.isclose(ymax-ymin, 96)):
        raise ValueError("Review board dimensions")
    regions = {"board": outline}
    rects = footprints()
    for name,(x0,y0,x1,y1) in rects.items():
        region = box(xmin+x0, ymax-y1, xmin+x1, ymax-y0)
        if not outline.covers(region):
            raise ValueError(f"{name} extends past board edge")
        regions[name] = region

    # Rounded slots and round drills use the same 24 segments per quadrant
    # as thermal.py. A via barrel conducts vertically but adds no sheet area.
    holes = []
    for (x,y), w,h,plated in data["holes"]:
        dx, dy = max(w-h,0)/2, max(h-w,0)/2
        axis = LineString([(x-dx,y-dy),(x+dx,y+dy)]) if dx+dy else Point(x,y)
        holes.append(axis.buffer(min(w,h)/2, quad_segs=24))
    bores = unary_union(holes)
    if not outline.covers(bores) or not math.isclose(bores.area, sum(h.area for h in holes)):
        raise ValueError("Off-board or overlapping holes")
    substrate = {k:r.difference(bores) for k,r in regions.items()}
    areas = {k:{"outline_mm2":round(r.area,6), "after_drilling_mm2":round(substrate[k].area,6),
                "layers":{}} for k,r in regions.items()}
    for code, layer in LAYERS.items():
        shapes = [(net,Polygon(shell,voids)) for side,net,shell,voids in data["copper"] if side == code]
        # Union before intersection so overlapping tracks, pours and lands
        # on each sheet contribute only once.
        ground = unary_union([p for net,p in shapes if net == "GND"])
        other = unary_union([p for net,p in shapes if net != "GND"])
        if ground.intersection(other).area > 1e-6:
            raise ValueError(f"{layer} ground overlaps other copper")
        copper = ground.union(other)
        for k,region in regions.items():
            sheet = substrate[k]
            row = {}
            for key,foil in (("copper",copper), ("ground",ground)):
                value = sheet.intersection(foil).area
                row[key+"_mm2"] = round(value,6)
                row[key+"_pct_outline"] = round(100*value/region.area,5)
                row[key+"_pct_after_drilling"] = round(100*value/sheet.area,5)
            areas[k]["layers"][layer] = row

    return {"sha256":sources, "plated":sum(h[-1] for h in data["holes"]),
            "holes_including_slots":len(holes), "rectangles_lower_left_mm":rects, "regions":areas}


def audit(result):
    if result["sha256"] != hashes() or result["rectangles_lower_left_mm"] != footprints():
        raise ValueError("Stale geometry or calculation. Review and rerun coverage.py")
    if (result["plated"], result["holes_including_slots"]) != (357,366):
        raise ValueError("Review drill changes")
    if set(result["regions"]) != {"board", *footprints()}:
        raise ValueError("Incomplete region list")
    for name, region in result["regions"].items():
        outline, material = region["outline_mm2"], region["after_drilling_mm2"]
        if name != "board":
            a,b,c,d = footprints()[name]
            if not math.isclose(outline, (c-a)*(d-b)):
                raise ValueError(f"{name} region area mismatch")
        if set(region["layers"]) != set(LAYERS.values()):
            raise ValueError("Incomplete layer list")
        for layer,row in region["layers"].items():
            if not 0 < row["ground_mm2"] <= row["copper_mm2"] <= material <= outline:
                raise ValueError(f"{name} {layer} invalid copper area")
            for net in ("copper", "ground"):
                for key, area in (("outline",outline),("after_drilling",material)):
                    if not math.isclose(100*row[net+"_mm2"]/area, row[net+"_pct_"+key], abs_tol=6e-6):
                        raise ValueError(f"{name} {layer} inconsistent area fraction")
    print("Verified layer coverage, drill counts, source hashes and both converter regions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--write", action="store_true", help="Regenerate coverage.json (default)")
    action.add_argument("--audit", action="store_true", help="Check saved report without KiCad or Shapely")
    if parser.parse_args().audit:
        audit(json.loads(REPORT.read_text()))
    else:
        data = report()
        audit(data)
        REPORT.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
