"""DC sheet and plated barrel model for two layers or JLC04161H-7628. Distances are mm unless explicitly converted."""
import argparse
import json
import os
from pathlib import Path
import subprocess

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np
import pyamg
import scipy.sparse as sp
import shapely as shp

ROOT = Path(__file__).resolve().parent
RHO = 2.03e-8  # ohm metre at approximately 65 C
SHEET = RHO / 30e-6  # conservative effective outer foil
INNER_SHEET = RHO / 15.2e-6
LAYERS = ("F", "I1", "I2", "B")
# Centre-to-centre spans for nominal 35/15.2/15.2/35 µm foils separated
# by 210.4/1065/210.4 µm dielectric. The barrel does not traverse solder mask.
SPANS_MM = (.2355, 1.0802, .2355)
PLATING = 18e-6


def stack(data):
    """Infer the board stack from all extracted copper, never from one net."""
    names = {layer for layer, *_ in data["copper"]}
    if names == set(LAYERS):
        return LAYERS, (SHEET, INNER_SHEET, INNER_SHEET, SHEET), SPANS_MM
    if names and names <= {"F", "B"}:
        return ("F", "B"), (SHEET, SHEET), (data.get("thickness", 1.6),)
    raise ValueError(f"Unsupported or incomplete copper stack: {sorted(names)}")


def loading():
    """Current entering each pad in amperes. A zero selects a Kelvin probe."""
    out, converter, lamp, coil = 2.5, 1.82, .50, .03
    total = 2 * (converter + lamp + coil)
    loads = {
        "JACK": {"J2.1": total, "F1.1": -total},
        "FUSED": {"F1.2": total, "Q1.2": -total},
        "VIN": {"Q1.3": total, "C20.1": 0, "D8.1": 0},
        "GND": {"J2.2": -total, "U1.23": 0, "C20.2": 0, "R54.2": 0},
    }
    for i, rail in enumerate(["PAN6", "TILT6"]):
        k, f, u, j, servo = f"K{i+1}", f"F{i+2}", f"U{i+3}", f"J{i+3}", f"J{i+5}"
        loads["VIN"].update({u + ".3": -converter, f + ".1": -lamp, k + ".4": -coil})
        loads["GND"].update({
            servo + ".1": out, j + ".2": lamp, f"Q{i+2}.2": coil,
            u + ".1": converter - out, f"R{31+8*i}.2": 0,
        })
        loads[f"SW{i+1}"] = {u + ".2": out, f"L{i+1}.1": -out}
        loads[rail] = {f"L{i+1}.2": out, servo + ".2": -out, f"R{30+8*i}.1": 0}
        loads[f"AUX{i+1}"] = {f + ".2": lamp, k + ".3": -lamp}
        loads[f"OUT{i+1}"] = {k + ".1": lamp, j + ".1": -lamp}
        loads[f"COIL{i+1}"] = {k + ".2": coil, f"Q{i+2}.3": -coil}
    return loads


def solve(data, net, loads, pitch):
    if abs(sum(loads.values())) > 1e-9:
        raise ValueError(f"Unbalanced injection on {net}")
    layers, sheets, spans = stack(data)
    shapes = [(layers.index(layer), shp.Polygon(outer, holes))
              for layer, name, outer, holes in data["copper"] if name == net]
    bounds = np.array([shape.bounds for _, shape in shapes])
    lo = np.floor(bounds[:, :2].min(axis=0) / pitch) - 1
    hi = np.ceil(bounds[:, 2:].max(axis=0) / pitch) + 1
    x, y = [(np.arange(a, b) + .5) * pitch for a, b in zip(lo, hi)]
    mask = np.zeros((len(layers), len(y), len(x)), dtype=bool)

    def region(box):
        left, right = x.searchsorted([box[0], box[2]])
        top, bottom = y.searchsorted([box[1], box[3]])
        return slice(top, bottom), slice(left, right)

    for layer, polygon in shapes:
        rows, cols = region(polygon.bounds)
        mask[layer, rows, cols] |= shp.contains_xy(polygon, x[cols], y[rows, None])

    rings = {}
    barrels = []
    for name, (cx, cy), dx, dy, ref in data["holes"]:
        if name != net:
            continue
        rows, cols = region([cx-dx/2-.2, cy-dy/2-.2, cx+dx/2+.2, cy+dy/2+.2])
        # A slotted drill is the Minkowski sum of a segment and a disk.
        r = min(dx, dy) / 2
        a = np.maximum(abs(x[cols]-cx) - dx/2 + r, 0)
        b = np.maximum(abs(y[rows]-cy) - dy/2 + r, 0)
        d = np.hypot(a, b[:, None]) - r
        mask[:, rows, cols] &= d >= 0
        yy, xx = np.where((d >= 0) & (d < pitch * 1.2) & mask[:, rows, cols].all(axis=0))
        yy += rows.start
        xx += cols.start
        if not len(yy):
            raise ValueError(f"Mesh does not resolve barrel on {net} at {cx},{cy}")
        perimeter = 2 * np.pi * r + 2 * abs(dx - dy)
        # All through drills in these boards retain the pad annuli on each
        # traversed layer. Only those annuli couple a net to an inner sheet.
        barrels.append((yy, xx, PLATING * perimeter / RHO))
        if ref:
            rings[ref] = yy, xx

    idx = np.full(mask.shape, -1, dtype=np.int32)
    count = mask.sum()
    idx[mask] = np.arange(count, dtype=np.int32)
    del mask
    edges = []
    for plane, sheet in zip(idx, sheets):
        for a, b in ((plane[1:], plane[:-1]), (plane[:, 1:], plane[:, :-1])):
            keep = (a >= 0) & (b >= 0)
            edges.append((a[keep], b[keep], np.full(keep.sum(), 1 / sheet)))
    for yy, xx, scale in barrels:
        for k, mm in enumerate(spans):
            # Parallel wall segments share the barrel circumference. No
            # cross-plane connection exists away from a physical drill.
            edges.append((idx[k, yy, xx], idx[k+1, yy, xx],
                          np.full(len(yy), scale / (mm * len(yy)))))
    i, j, conductance = [np.concatenate(z) for z in zip(*edges)]
    del edges
    adj = sp.csr_matrix((conductance, (i, j)), shape=(count, count))
    del i, j, conductance
    adj = adj + adj.T
    _, label = sp.csgraph.connected_components(adj, directed=False)
    contacts = {}
    for ref in loads:
        name, (cx, cy), dim = data["pads"][ref]
        if name != net:
            raise ValueError(f"Expected {net} at {ref}, got {name}")
        if ref in rings:
            yy, xx = rings[ref]
        else:
            radius = max(pitch, .4 * dim)
            rows, cols = region([cx-radius, cy-radius, cx+radius, cy+radius])
            yy, xx = np.where(np.hypot(x[cols]-cx, y[rows, None]-cy) <= radius)
            yy += rows.start
            xx += cols.start
        cells = idx[0, yy, xx]
        if not len(cells) or cells.min() < 0:
            raise ValueError(f"Unresolved {net} contact {ref}")
        contacts[ref] = cells
    components = {int(label[c]) for cells in contacts.values() for c in cells}
    if len(components) != 1:
        raise ValueError(f"Disconnected {net} terminals {dict((r,int(label[c[0]])) for r,c in contacts.items())}")
    keep = label == components.pop()
    del label, idx, a, b, plane
    # Build the symmetric Laplacian in CSR, avoiding a second full grid's
    # worth of COO triplets on fine four-layer meshes.
    diagonal = np.asarray(adj.sum(axis=1)).ravel()
    adj.data *= -1
    lap = adj + sp.diags(diagonal, format="csr")
    del adj, diagonal
    current = np.zeros(count)
    for ref, cells in contacts.items():
        current[cells] += loads[ref] / len(cells)
    # A single equipotential reference removes the nullspace without
    # making the entire first contact an ideal conductor.
    keep[next(iter(contacts.values()))[0]] = False
    matrix = lap[keep][:, keep]
    volts = np.zeros(count)
    if len(matrix.data) < 100000:
        volts[keep] = sp.linalg.spsolve(matrix, current[keep])
    else:
        solver = pyamg.ruge_stuben_solver(matrix)
        volts[keep] = solver.solve(current[keep], tol=1e-9, accel="cg", maxiter=150)
        del solver
    del matrix
    residual = np.linalg.norm(lap @ volts - current, ord=np.inf)
    if not np.isfinite(residual) or residual > 1e-5:
        raise ValueError(f"{net} failed Kirchhoff check, {residual:.2g} A")
    loss = float(current @ volts)
    readings = {r: float(volts[c].mean()) for r, c in contacts.items()}
    ref = next(iter(readings.values()))
    return {
        "cells": int(keep.sum()) + 1,
        "residual_uA": round(residual * 1e6, 4),
        "loss_mW": round(loss * 1e3, 3),
        "mV": {r: round((v - ref) * 1e3, 4) for r, v in readings.items()},
    }


def summarize(results):
    def mv(n, r):
        return results[n]["mV"][r]

    jack = -mv("JACK", "F1.1") - mv("FUSED", "Q1.2")
    origin = mv("VIN", "Q1.3")
    summary = {
        "total_mW": round(sum(n["loss_mW"] for n in results.values()), 3),
        "jack_to_q1_drain_mV": round(jack, 3),
        "q1_source_to_d8_mV": round(origin - mv("VIN", "D8.1"), 3),
        "jack_to_c20_copper_mV": round(jack + origin - mv("VIN", "C20.1") + mv("GND", "C20.2"), 3),
    }
    for i, rail in enumerate(["PAN6", "TILT6"]):
        j, u = f"J{i+5}", f"U{i+3}"
        vin = jack + origin - mv("VIN", u + ".3") + mv("GND", u + ".1")
        droop = mv(rail, f"R{30+8*i}.1") - mv(rail, j + ".2")
        droop += mv("GND", j + ".1") - mv("GND", f"R{31+8*i}.2")
        summary[rail] = dict(
            jack_to_regulator_copper_mV=round(float(vin), 3),
            feedback_to_header_mV=round(droop, 3),
            header_vs_mcu_ground_mV=round(mv("GND", j + ".1") - mv("GND", "U1.23"), 3),
        )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kicad-python", default="/usr/bin/python3")
    parser.add_argument("--board", type=Path, default=ROOT.parents[1] / "design/cam_io.kicad_pcb")
    parser.add_argument("--pitch", nargs="+", type=float, default=[.125, .10])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = json.loads(subprocess.check_output(
        [args.kicad_python, "-B", ROOT / "copper_extract.py", args.board]))
    report = {key: data[key] for key in ("sha256", "kicad", "refill", "thickness")}
    layers, sheets, spans = stack(data)
    if layers == LAYERS:
        report["stack"] = {"name": "JLC04161H-7628", "layers": layers,
                           "effective_copper_um": [round(1e6*RHO/s, 2) for s in sheets],
                           "barrel_spans_mm": spans}
    for pitch in args.pitch:
        results = {net: solve(data, net, loads, pitch) for net, loads in loading().items()}
        report[str(pitch)] = {"summary": summarize(results), "nets": results}
    text = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
