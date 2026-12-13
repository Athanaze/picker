# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","pyamg==5.4.1"]
# ///
"""Run the common copper and heat models against Rev D without rewriting Rev C."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
import numpy
import scipy.sparse
import shapely
import pyamg

HERE = Path(__file__).resolve().parent
BOARD = HERE.parent / "design/cam_io.kicad_pcb"
BASE = HERE.parents[1]
KPY = os.getenv("KICAD_PYTHON", "/usr/bin/python3")
# Current per servo in A, lights on, ambient °C, free-air coefficient per face,
# jack loop resistance in ohms, optional converter efficiency.
CASES = {
    "bench": (.5, False, 30, 10, .05, None),
    "one_amp": (1., True, 30, 10, .05, None),
    "medium": (1.25, True, 30, 10, .05, None),
    "target": (1.50, True, 30, 10, .05, None),
    "target_pins123": (1.50, True, 30, 10, .05, None),
    "eff90": (1.50, True, 30, 10, .05, .90),
    "eff90_pins123": (1.50, True, 30, 10, .05, .90),
    "airflow": (1.50, True, 30, 15, .05, .90),
    "restricted": (1.50, True, 30, 5, .05, None),
}

with tempfile.TemporaryDirectory() as work:
    dest = Path(work)
    for rel in ("sim/thermal/thermal.py","sim/thermal/extract.py","sim/power/budget.py",
                "sim/power/ripple.json","sim/power/copper_extract.py","sim/power/copper.py",
                "sim/fields/extract.py","cooling/spreader.py"):
        (dest / rel).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy(BASE / rel, dest / rel)
    (dest / "design").mkdir()
    shutil.copy(BOARD, dest / "design")
    script = dest / "sim/power/copper.py"
    source = script.read_text()
    if source.count("U1.23") != 2:
        raise ValueError("Check upstream MCU ground probes")
    script.write_text(source.replace("U1.23", "U1.7"))
    output = script.with_name("copper.json")
    subprocess.run([sys.executable,script,"--kicad-python",KPY,"--pitch",".125",".10",".075",
                    "--output",output],check=True,stdout=subprocess.DEVNULL)
    shutil.copy(output,HERE)
    sys.path.insert(0, str(dest / "sim/thermal"))
    import thermal
    thermal.np,thermal.sp,thermal.shp,thermal.pyamg = numpy,scipy.sparse,shapely,pyamg
    data = json.loads(subprocess.check_output([KPY,"-B",thermal.HERE / "extract.py"]))
    hashes = thermal.hashes()
    if data["refill"] or data["sha256"] != hashes["design/cam_io.kicad_pcb"]:
        raise ValueError("Refill and save the board")
    for f in (script,script.with_name("copper_extract.py")):
        hashes[str(f.relative_to(dest))] = hashlib.sha256(f.read_bytes()).hexdigest()
    hashes["rev_d/sim/screen.py"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    result = dict(sha256=hashes)
    for pitch,names in [(.125,list(CASES)),(.10,["target","eff90"])]:
        cases,_ = thermal.solve(data,pitch,names,scenarios=CASES)
        result[str(pitch)] = cases
    (HERE/"thermal.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
