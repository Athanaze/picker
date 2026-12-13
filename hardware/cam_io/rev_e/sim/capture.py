"""Summarize a synchronized, powered interval. No hardware access or safety verdict."""
import argparse
import csv
import json
import math
from pathlib import Path

COLUMNS = "time_s,jack_V,jack_A,pan_V,pan_A,tilt_V,tilt_A".split(",")
PORTS = ("jack", "pan", "tilt")


def reverse_area(dt, p, q):
    """Joules returned during one interval, with linear power interpolation."""
    if p >= 0 and q >= 0:
        return 0.
    if p <= 0 and q <= 0:
        return -dt * (p + q) / 2
    return dt * min(p, q)**2 / (2 * abs(q - p))


def evaluate(file):
    reader = csv.DictReader(file)
    if reader.fieldnames != COLUMNS:
        raise ValueError(f"Expected {','.join(COLUMNS)}")
    first = last = None
    longest = 0.
    integrals = dict.fromkeys(PORTS, 0.)
    prior_power = {}
    summary = {}
    combined = 0.
    for count, record in enumerate(reader, 1):
        if None in record or None in record.values():
            raise ValueError(f"Invalid columns on record {count}")
        row = {key:float(val) for key,val in record.items()}
        if not all(math.isfinite(v) for v in row.values()):
            raise ValueError(f"Nonfinite sample on record {count}")
        time = row["time_s"]
        if first is None:
            first = time
        elif time <= last["time_s"]:
            raise ValueError("Time must increase strictly")
        dt = 0. if last is None else time - last["time_s"]
        longest = max(dt,longest)
        forward = 0.
        for port in PORTS:
            volts, amps = row[port+"_V"], row[port+"_A"]
            power = volts * amps
            if port != "jack":
                forward += max(0.,power)
            stats = summary.setdefault(port, dict(min_V=volts,max_V=volts,
                                      min_A=amps,max_A=amps,returned_J=0.))
            stats["min_V"] = min(stats["min_V"], volts)
            stats["max_V"] = max(stats["max_V"], volts)
            stats["min_A"] = min(stats["min_A"], amps)
            stats["max_A"] = max(stats["max_A"], amps)
            if last is not None:
                prev = last[port+"_A"]
                integrals[port] += dt * (prev*prev + prev*amps + amps*amps)/3
                stats["returned_J"] += reverse_area(dt,prior_power[port],power)
            prior_power[port] = power
        combined = max(combined,forward)
        last = row
    if last is None or first == last["time_s"]:
        raise ValueError("Capture needs at least two samples")
    duration = last["time_s"] - first
    for port in PORTS:
        summary[port]["rms_A"] = math.sqrt(integrals[port]/duration)
    flags = []
    if summary["jack"]["max_A"] > 5:
        flags.append("Jack exceeds 5 A")
    for port in ("pan","tilt"):
        stats = summary[port]
        if stats["min_V"] < 4.8 or stats["max_V"] > 7.4:
            flags.append(port+" outside provisional 4.8–7.4 V range")
        if max(abs(stats["min_A"]),abs(stats["max_A"])) > 4:
            flags.append(port+" exceeds male header rating")
    return dict(samples=count, duration_s=duration, largest_gap_s=longest,
                peak_coincident_forward_W=combined, channels=summary,
                warnings=flags, status="Review required. No hardware qualification.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    with args.path.open(encoding="utf-8-sig",newline="") as handle:
        result = evaluate(handle)
    print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
