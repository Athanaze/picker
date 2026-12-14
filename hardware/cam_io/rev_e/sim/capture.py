"""Summarize a synchronized, powered interval. No hardware access or safety verdict."""
import argparse
import csv
import json
import math
from pathlib import Path

COLUMNS = "time_s,jack_V,jack_A,pan_V,pan_A,tilt_V,tilt_A".split(",")
PORTS = ("jack", "pan", "tilt")
# Illustrative local headroom at the 3 A, 9.9 V, 400 kHz crest in phase.md.
SERVO_EVENT_REFERENCE_J = 10.9e-6


def reverse_area(dt, p, q):
    """Joules returned during one interval, with linear power interpolation."""
    if p >= 0 and q >= 0:
        return 0.
    if p <= 0 and q <= 0:
        return -dt * (p + q) / 2
    return dt * min(p, q)**2 / (2 * abs(q - p))


class ReverseEvents:
    """Accumulate strictly negative runs of linearly interpolated port power."""
    def __init__(self):
        self.previous = self.active = self.largest = None
        self.returned = 0.
        self.events = self.truncated = self.undersampled = 0

    def start(self, time, truncated):
        self.active = dict(start_s=time, truncated_start=truncated, energy_J=0.,
                           negative_samples=0, largest_gap_s=0.)

    def finish(self, time, truncated):
        event = self.active
        duration = time - event["start_s"]
        # Include the full sampling intervals that bracket either zero crossing.
        sparse = event["negative_samples"] < 3 or 2*event["largest_gap_s"] > duration
        event.update(end_s=time, duration_s=duration, truncated_end=truncated,
                     undersampled=sparse)
        self.events += 1
        self.truncated += int(event["truncated_start"] or truncated)
        self.undersampled += int(sparse)
        if self.largest is None or event["energy_J"] > self.largest["energy_J"]:
            self.largest = event
        self.active = None

    def sample(self, time, power):
        if self.previous is None:
            if power < 0:
                self.start(time, True)
        else:
            prior, p = self.previous
            dt = time - prior
            if p < 0 or power < 0:
                if p >= 0:
                    self.start(prior + dt * (p / (p - power)), False)
                area = reverse_area(dt, p, power)
                self.returned += area
                self.active["energy_J"] += area
                self.active["largest_gap_s"] = max(dt, self.active["largest_gap_s"])
                if power >= 0:
                    self.finish(prior + dt * (p / (p - power)), False)
        if power < 0:
            self.active["negative_samples"] += 1
        self.previous = time, power

    def summarize(self):
        if self.active is not None:
            self.finish(self.previous[0], True)
        return dict(returned_J=self.returned, reverse_events=self.events,
                    largest_reverse_event=self.largest, truncated_reverse_events=self.truncated,
                    undersampled_reverse_events=self.undersampled)


def evaluate(file):
    reader = csv.DictReader(file)
    if reader.fieldnames != COLUMNS:
        raise ValueError(f"Expected {','.join(COLUMNS)}")
    first = last = None
    longest = 0.
    integrals = dict.fromkeys(PORTS, 0.)
    reverse = {port: ReverseEvents() for port in PORTS}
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
            if not math.isfinite(power):
                raise ValueError(f"Nonfinite port power on record {count}")
            reverse[port].sample(time, power)
            if port != "jack":
                forward += max(0.,power)
            stats = summary.setdefault(port, dict(min_V=volts,max_V=volts,
                                      min_A=amps,max_A=amps))
            stats["min_V"] = min(stats["min_V"], volts)
            stats["max_V"] = max(stats["max_V"], volts)
            stats["min_A"] = min(stats["min_A"], amps)
            stats["max_A"] = max(stats["max_A"], amps)
            if last is not None:
                prev = last[port+"_A"]
                integrals[port] += dt * (prev*prev + prev*amps + amps*amps)/3
        combined = max(combined,forward)
        last = row
    if last is None or first == last["time_s"]:
        raise ValueError("Capture needs at least two samples")
    duration = last["time_s"] - first
    flags = []
    for port in PORTS:
        stats = summary[port]
        stats["rms_A"] = math.sqrt(integrals[port]/duration)
        stats.update(reverse[port].summarize())
        if stats["truncated_reverse_events"]:
            flags.append(f"{port} reverse power at capture boundary. Record a longer window.")
        if stats["undersampled_reverse_events"]:
            flags.append(f"{port} undersampled reverse event. Check sample rate and gaps.")
    if summary["jack"]["max_A"] > 5:
        flags.append("Jack exceeds 5 A")
    for port in ("pan","tilt"):
        stats = summary[port]
        event = stats["largest_reverse_event"]
        if event and event["energy_J"] >= SERVO_EVENT_REFERENCE_J:
            flags.append(f"{port} returned {event['energy_J']*1e6:.3g} µJ in one event, "
                         f"reaching the illustrative {SERVO_EVENT_REFERENCE_J*1e6:g} µJ reference.")
        if stats["min_V"] < 4.8 or stats["max_V"] > 7.4:
            flags.append(port+" outside provisional 4.8–7.4 V range")
        if max(abs(stats["min_A"]),abs(stats["max_A"])) > 4:
            flags.append(port+" exceeds male header rating")
    return dict(samples=count, duration_s=duration, largest_gap_s=longest,
                peak_coincident_forward_W=combined, channels=summary,
                servo_event_reference_J=SERVO_EVENT_REFERENCE_J, warnings=flags,
                status="Review required. No hardware qualification. Port energy alone "
                       "does not establish how much energy reaches the output capacitors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    with args.path.open(encoding="utf-8-sig",newline="") as handle:
        result = evaluate(handle)
    print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
