#!/usr/bin/env python3
"""Run the simultaneous cold-start screen or check its stored measurements."""
import argparse
import concurrent.futures
import hashlib
import json
import math
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run import TI_SHA256, check_design, read_log

# These settings change only integration and linear algebra. Both TPS54302
# instances always come from the same unmodified, digest-pinned library.
STANDARD = "itl4=250 rshunt=100Meg "
OPTIONS = {
    "published": "itl4=150 rshunt=1000Meg method=gear reltol=.005",
    "gear": STANDARD + "method=gear reltol=.007",
    "gear_shunt": "itl4=250 rshunt=50Meg method=gear reltol=.006",
    "trap_damped": STANDARD + "method=trap xmu=.49 reltol=.007",
    "trap_strong": STANDARD + "method=trap xmu=.48 reltol=.005",
    "trapezoid": STANDARD + "method=trap xmu=.495 reltol=.005",
    "trap_klu": STANDARD + "method=trap xmu=.495 reltol=.005 klu",
    "gear_klu": STANDARD + "method=gear reltol=.007 klu",
    "sweep_trap": STANDARD + "method=trap xmu=.495 reltol=.005 klu xtrtol=7",
    "sweep_gear": STANDARD + "method=gear reltol=.007 klu xtrtol=7",
}


def deck(name):
    circuit = (HERE / "pair.cir").read_text()
    if name.startswith("sweep"):
        circuit = circuit.replace(" 20n uic", " 100n uic")
    opts = (".options " + OPTIONS[name]
            + " abstol=10n vntol=10u chgtol=1e-14\n")
    return circuit, opts


def fingerprint(name):
    circuit, opts = deck(name)
    return hashlib.sha256((circuit + opts + TI_SHA256).encode()).hexdigest()


def check_inputs():
    check_design()
    # A changed input model must be reviewed in both the entry-only and loaded tests.
    entry = (HERE.parent / "entry.cir").read_text()
    path = entry[entry.index("Rfuse "):entry.index("Rcer ")]
    if path not in (HERE / "pair.cir").read_text() or "C20 bulk 0 100u" not in path:
        raise ValueError("Reconcile F1, Q1, clamps and C20 with entry.cir")
    rows = runpy.run_path(str(HERE.parents[2] / "design/scripts/design.py"))["C"]
    jack = next(part for part in rows if part["ref"] == "J2")
    if jack["lcsc"] != "C381116" or " ".join(jack["pins"].values()) != "JACK GND NC":
        raise ValueError("Recheck the jack and contact resistance assumption")


def check_measurements(name, values):
    fields = set(re.findall(r"^\.meas tran (\w+)", deck(name)[0], re.M))
    if set(values) != fields or not all(map(math.isfinite, values.values())):
        raise ValueError(f"{name}: missing, unexpected or nonfinite measurement")
    if not (0 < values["line_end_avg"] <= values["line_peak"] < 5
            and 11.4 < values["bus_min_after_ramp"] <= values["bus_max"] < 12.6):
        raise ValueError(f"{name}: review shared input {values}")
    for n in (1, 2):
        if not (0 < values[f"rise{n}"] < .0065 and 5.7 < values[f"avg{n}"] < 6.3
                and 4.8 < values[f"min{n}"] <= values[f"avg{n}"] <= values[f"high{n}"] < 7.4
                and 0 <= values[f"pp{n}"] <= values[f"high{n}"] - values[f"min{n}"] + 2e-5
                and 0 < values[f"il_peak{n}"] < 8):
            raise ValueError(f"{name}: review rail {n} {values}")


FINAL_WINDOW = {"line_end_avg", "avg1", "avg2"}


def windows(log):
    # A full run must integrate all three channels through the requested stop
    # time. Avoid FIND at the final point, where there is no later sample.
    spans = {}
    for key in sorted(FINAL_WINDOW):
        row = re.search(rf"^{key}\s*=.*?from=\s*([.\deE+-]+)\s+to=\s*([.\deE+-]+)", log, re.M)
        if row is None or [float(row[1]), float(row[2])] != [.0065, .007]:
            raise RuntimeError(f"Missing final 6.5–7 ms integration for {key}")
        spans[key] = [float(row[1]), float(row[2])]
    return spans


def summarize(name, status, log):
    # Never interpret values printed before a timestep failure as measurements.
    record = {"sha256": fingerprint(name)}
    if "Timestep too small" in log and "aborted" in log:
        return dict(record, status="timestep failure")
    if status == -15:
        return dict(record, status="interrupted")
    if status or "aborted" in log or "Total analysis time" not in log:
        raise RuntimeError(f"{name}: incomplete simulation\n{log[-1200:]}")
    values = read_log(log, deck(name)[0])
    check_measurements(name, values)
    return dict(record, status="completed", integration_s=windows(log), measurements=values)


def simulate(name, model):
    circuit, opts = deck(name)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "model.lib").write_bytes(model)
        (path / ".spiceinit").write_text("set ngbehavior=ps\n")
        (path / "options.inc").write_text(opts)
        (path / "pair.cir").write_text(circuit)
        run = subprocess.run(["ngspice", "-b", "pair.cir"], cwd=tmp, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=7200)
    return summarize(name, run.returncode, run.stdout)


def audit(data):
    complete = []
    for name, record in data.items():
        if fingerprint(name) != record["sha256"]:
            raise ValueError(f"{name}: circuit, options or library digest changed")
        if record["status"] == "completed":
            if record.get("integration_s") != {key: [.0065, .007] for key in FINAL_WINDOW}:
                raise ValueError(f"{name}: missing final integration interval")
            check_measurements(name, record["measurements"])
            complete.append(name)
        elif record["status"] not in {"timestep failure", "interrupted"} or "measurements" in record:
            raise ValueError(f"{name}: invalid solver record")
    if not complete:
        raise ValueError("No completed cold start")
    return complete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--ti", type=Path, help="TI SLVMBL9A ZIP archive")
    source.add_argument("--audit", action="store_true", help="check results.json offline")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--case", choices=OPTIONS, action="append", help="repeat to compare solvers")
    args = parser.parse_args()
    check_inputs()
    if args.audit:
        stored = json.loads((HERE / "results.json").read_text())
        if set(stored) != set(OPTIONS):
            raise ValueError("Missing or unknown solver case")
        names = audit(stored)
        print("Verified complete dual cold starts:", ", ".join(names))
        return
    with zipfile.ZipFile(args.ti) as archive:
        model = archive.read("TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB")
    if hashlib.sha256(model).hexdigest() != TI_SHA256:
        raise ValueError("TI model changed. Inspect it before rerunning.")
    names = args.case or ["sweep_gear"]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as workers:
        jobs = {n: workers.submit(simulate, n, model) for n in names}
        data = {n: job.result() for n, job in jobs.items()}
    print(json.dumps(data, indent=2))
    if len(audit(data)) != len(names):
        raise SystemExit("At least one solver failed. See its diagnostics.")


if __name__ == "__main__":
    main()
