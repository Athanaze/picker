#!/usr/bin/env python3
"""Printability check of the printable parts with the PrusaSlicer command line.

Usage:  python3 -I slice_check.py <mechanical dir> <work dir>

For each STL in the mechanical directory (already in print orientation):
  1. `prusa-slicer --info`: size, volume, manifold / repaired facets;
  2. slice with the recommended settings and NO supports: time, filament (g, m), layers;
  3. slice again with automatic supports (threshold 45 deg) and measure how much support
     material PrusaSlicer would add (0 = nothing needs support);
  4. own overhang analysis of the STL facets: area facing down more than 45 deg from vertical
     (not on the bed), area at exactly 45 deg, and horizontal ceilings (bridges).
Writes <work dir>/print_check.json.
"""
import json
import math
import os
import re
import struct
import subprocess
import sys

MECH, WORK = sys.argv[1], sys.argv[2]
PARTS = sorted(f for f in os.listdir(MECH) if f.endswith(".stl"))

# Recommended settings (README "Printing"): PETG, 0.4 mm nozzle, 0.2 mm layers, 3 perimeters,
# 5 top / 4 bottom layers, 20 % gyroid.
BASE = {
    "bed_shape": "0x0,250x0,250x210,0x210", "max_print_height": "210",
    "nozzle_diameter": "0.4", "filament_diameter": "1.75", "filament_density": "1.27",
    "filament_cost": "20", "filament_type": "PETG", "temperature": "240",
    "first_layer_temperature": "240", "bed_temperature": "85", "first_layer_bed_temperature": "85",
    "layer_height": "0.2", "first_layer_height": "0.2", "perimeters": "3",
    "top_solid_layers": "5", "bottom_solid_layers": "4", "fill_density": "20%",
    "fill_pattern": "gyroid", "infill_every_layers": "1", "gcode_flavor": "marlin2",
    "skirts": "1", "brim_width": "0", "support_material": "0",
    "machine_max_acceleration_extruding": "1250", "machine_max_feedrate_x": "200",
    "machine_max_feedrate_y": "200", "perimeter_speed": "45", "external_perimeter_speed": "25",
    "infill_speed": "80", "solid_infill_speed": "80", "top_solid_infill_speed": "40",
    "travel_speed": "180", "first_layer_speed": "20", "bridge_speed": "25",
    "extrusion_multiplier": "1", "overhangs": "1", "thin_walls": "0",
}


def write_ini(path, extra):
    cfg = dict(BASE)
    cfg.update(extra)
    with open(path, "w") as fh:
        for k, v in cfg.items():
            fh.write("%s = %s\n" % (k, v))


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def gcode_stats(path):
    st = {}
    support_mm = 0.0
    total_mm = 0.0
    layers = 0
    cur = None
    e_rel_last = 0.0
    with open(path, errors="replace") as fh:
        for line in fh:
            if line.startswith(";TYPE:"):
                cur = line[6:].strip()
            elif line.startswith(";LAYER_CHANGE"):
                layers += 1
            elif line.startswith("; ") and "=" in line:
                k, _, v = line[2:].partition("=")
                k = k.strip()
                if k in ("filament used [mm]", "filament used [g]", "estimated printing time (normal mode)",
                         "total filament used [g]", "filament used [cm3]"):
                    st[k] = v.strip()
            elif line.startswith("G1") and " E" in line:
                m = re.search(r" E(-?[0-9.]+)", line)
                if m:
                    e = float(m.group(1))
                    if e > 0:
                        total_mm += e
                        if cur and cur.lower().startswith("support"):
                            support_mm += e
    st["layers"] = layers
    st["extruded_mm"] = round(total_mm, 1)
    st["support_extruded_mm"] = round(support_mm, 1)
    return st


def support_regions(gc, info):
    """Bounding boxes (part print frame, mm) of the support islands, clustered on a 4 mm grid."""
    sx, sy = float(info["size_x"]), float(info["size_y"])
    cells = {}
    z = 0.0
    cur = None
    x = y = 0.0
    with open(gc, errors="replace") as fh:
        for line in fh:
            if line.startswith(";Z:"):
                z = float(line[3:])
            elif line.startswith(";TYPE:"):
                cur = line[6:].strip()
            elif line.startswith("G1"):
                mx = re.search(r" X([-0-9.]+)", line)
                my = re.search(r" Y([-0-9.]+)", line)
                me = re.search(r" E([-0-9.]+)", line)
                if mx:
                    x = float(mx.group(1))
                if my:
                    y = float(my.group(1))
                if me and float(me.group(1)) > 0 and cur and cur.lower().startswith("support"):
                    px, py = x - 125 + sx / 2, y - 105 + sy / 2
                    k = (int(px // 4), int(py // 4))
                    c = cells.setdefault(k, [1e9, -1e9, 1e9, -1e9, 1e9, -1e9])
                    c[:] = [min(c[0], px), max(c[1], px), min(c[2], py), max(c[3], py), min(c[4], z), max(c[5], z)]
    # merge touching cells into islands
    keys = set(cells)
    islands = []
    while keys:
        k = keys.pop()
        stack, isl = [k], [k]
        while stack:
            a, b = stack.pop()
            for n in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if n in keys:
                    keys.remove(n)
                    stack.append(n)
                    isl.append(n)
        bb = [min(cells[c][0] for c in isl), max(cells[c][1] for c in isl), min(cells[c][2] for c in isl),
              max(cells[c][3] for c in isl), min(cells[c][4] for c in isl), max(cells[c][5] for c in isl)]
        islands.append([round(v, 1) for v in bb])
    return sorted(islands)


def load_stl(p):
    d = open(p, "rb").read()
    if d[:5] == b"solid" and b"facet" in d[:300]:
        v = [[float(t) for t in ln.split()[1:]] for ln in d.decode().splitlines() if ln.strip().startswith("vertex")]
        return [v[i:i + 3] for i in range(0, len(v), 3)]
    n = struct.unpack("<I", d[80:84])[0]
    out = []
    for i in range(n):
        o = 84 + i * 50
        f = struct.unpack("<12f", d[o:o + 48])
        out.append([f[3:6], f[6:9], f[9:12]])
    return out


def overhangs(tris):
    zmin = min(min(p[2] for p in t) for t in tris)
    over = ceil = at45 = 0.0
    lim = -math.cos(math.radians(45)) - 1e-4     # faces at exactly 45 degrees are counted apart
    over_boxes = []
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln == 0:
            continue
        area = ln / 2
        nz /= ln
        zlow = min(a[2], b[2], c[2])
        if zlow - zmin < 0.05 and nz < -0.99:
            continue                    # on the bed
        if nz < -0.99:
            ceil += area
        elif nz < lim:
            over += area
            over_boxes.append((round(zlow, 1), round(area, 2)))
        elif nz < lim + 2e-4:
            at45 += area
    over_boxes.sort(key=lambda t: -t[1])
    return {"overhang_steeper_than_45deg_mm2": round(over, 1), "overhang_at_45deg_mm2": round(at45, 1),
            "horizontal_ceiling_mm2": round(ceil, 1), "largest_overhang_facets_(z,area)": over_boxes[:6]}


res = {}
for part in PARTS:
    stl = os.path.join(MECH, part)
    name = part[:-4]
    r = {}
    code, out = run(["prusa-slicer", "--info", stl])
    r["info"] = {k.strip(): v.strip() for k, _, v in (ln.partition("=") for ln in out.splitlines()) if _}
    for label, extra in (("no_support", {}),
                         ("auto_support", {"support_material": "1", "support_material_auto": "1",
                                           "support_material_threshold": "0", "dont_support_bridges": "1"}),
                         ("auto_support_bridges_too", {"support_material": "1", "support_material_auto": "1",
                                                       "support_material_threshold": "0", "dont_support_bridges": "0"}),
                         ("auto_support_45", {"support_material": "1", "support_material_auto": "1",
                                              "support_material_threshold": "45"})):
        ini = os.path.join(WORK, "%s_%s.ini" % (name, label))
        gc = os.path.join(WORK, "%s_%s.gcode" % (name, label))
        write_ini(ini, extra)
        code, out = run(["prusa-slicer", "--export-gcode", "--load", ini, "--center", "125,105",
                         "--output", gc, stl])
        msgs = [ln.replace(os.path.abspath(WORK), "<work>").replace(os.path.abspath(MECH), "<mechanical>")
                for ln in out.splitlines() if ln.strip()]
        r[label] = {"exit": code, "messages": [m for m in msgs if "<work>" not in m][-6:]}
        if code == 0:
            r[label].update(gcode_stats(gc))
            if label != "no_support":
                r[label]["support_regions_print_frame"] = support_regions(gc, r["info"])
            os.remove(gc)
    r["overhang_analysis"] = overhangs(load_stl(stl))
    res[name] = r
    print(name, json.dumps({k: res[name][k] for k in ("no_support", "auto_support")}, indent=None)[:600], flush=True)
with open(os.path.join(WORK, "print_check.json"), "w") as fh:
    json.dump({"settings": BASE, "parts": res}, fh, indent=1)
