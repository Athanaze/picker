#!/usr/bin/env python3
"""Compare cold-start integrators on start.cir with TI's unmodified TPS54302 model."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from run import TI_SHA256, check, check_design, read_log

OPTIONS = {
    "published": "itl4=150 rshunt=1000Meg method=gear reltol=.005",
    "first_order": "itl4=250 rshunt=100Meg method=gear maxord=1 reltol=.005",
    "gear": "itl4=250 rshunt=100Meg method=gear reltol=.007",
    "trapezoid": "itl4=250 rshunt=100Meg method=trap xmu=.495 reltol=.005",
}


def deck(name):
    original = (HERE / "start.cir").read_text()
    if original.count(".options " + OPTIONS["published"]) != 1:
        raise ValueError("Review startup options after deck changes")
    return original.replace(".options " + OPTIONS["published"], ".options " + OPTIONS[name])


def summarize(name, status, log):
    """Never treat a partial trace as a measurement."""
    failure = re.search(r"Timestep too small; time = ([.0-9eE+-]+),.*?trouble with (.+)", log)
    if failure and "aborted" in log:
        return {"status": "timestep failure", "stopped_s": float(failure[1]), "detail": failure[2].strip()}
    if status != 0:
        raise RuntimeError(f"{name} failed\n{log[-1600:]}")
    values = read_log(log, deck(name))
    check("fault", {name: values})
    if not 0 < values["ramp_to_90"] < .008 or not 5.4 <= values["ramp_high"] < 7.4:
        raise ValueError(f"Check the startup envelope for {name}: {values}")
    return {"status": "completed", "measurements": values}


def simulate(name, model):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "model.lib").write_bytes(model)
        (path / ".spiceinit").write_text("set ngbehavior=ps\n")
        (path / "deck.cir").write_text(deck(name))
        result = subprocess.run(["ngspice", "-b", "deck.cir"], cwd=tmp, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
    return summarize(name, result.returncode, result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ti", type=Path, required=True, help="TI SLVMBL9A archive")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--case", choices=OPTIONS, action="append", help="repeat to select a subset")
    args = parser.parse_args()
    check_design()
    with zipfile.ZipFile(args.ti) as archive:
        model = archive.read("TPS54302_PSPICE_TRANS/TPS54302_TRANS.LIB")
    if hashlib.sha256(model).hexdigest() != TI_SHA256:
        raise ValueError("TI model changed. Inspect the model before rerunning.")
    names = args.case or list(OPTIONS)
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as workers:
        jobs = {n: workers.submit(simulate, n, model) for n in names}
        data = {n: job.result() for n, job in jobs.items()}
    print(json.dumps(data, indent=2))
    if any(v["status"] != "completed" for v in data.values()):
        raise SystemExit("At least one solver did not complete. Review results.")


if __name__ == "__main__":
    main()
