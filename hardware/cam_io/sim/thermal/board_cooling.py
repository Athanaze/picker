# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["numpy==2.5.5","scipy==1.18.1","shapely==2.2.0","pyamg==5.4.1"]
# ///
"""How much does the 30 °C Rev C board gain from more copper or exposed area?"""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import thermal as model

HERE = Path(__file__).resolve().parent
REPORT = HERE / "board_cooling.json"
AMBIENT = 30
PITCH = .125
# Names without a plate refer to bare PCB surfaces cooled by air.
# Parameters are sensitivities. Do not order a different stack using Rev C artwork.
OPTIONS = {
    "rev_c": {},
    "rear_plane": {"copy_plane": True},
    "continuous": {"ideal_rear": True},
    "outer_2x": {"outer_um": 60.},
    "inner_2x": {"inner_um": 30.4},
    "plate": {},
    "rear_half": {"rear_h": 5},
    "rear_blocked": {"rear_h": 0},
    "restricted": {"h": 5},
    "air_12": {"h": 12},
    "air_15": {"h": 15},
    "air_20": {"h": 20},
}
REFINE = ("rev_c", "rear_plane", "continuous", "outer_2x", "inner_2x")
# The first three hold load, distribution and upstream dissipation fixed across designs.
STAGES = {"estimate": None, "eff92": .92, "eff90": .90}


def scenarios(key, fine=False):
    h = OPTIONS[key].get("h", 10)
    tests = {k: (1.50, True, AMBIENT, h, .05, e) for k,e in STAGES.items()
             if not fine or k in ("estimate","eff90")}
    if not fine and key in ("rev_c","plate","air_15","rear_half","restricted"):
        tests["estimate_pins123"] = tests["estimate"]
        tests["eff90_pins123"] = tests["eff90"]
    if not fine and key == "rev_c":
        for label,load,lights in [("light",1.,True),("medium",1.25,True),("motion",1.5,False)]:
            tests[label] = (load, lights, AMBIENT, h, .05, None)
            tests[label+"_eff90"] = (load, lights, AMBIENT, h, .05, .90)
        tests["bad_contact"] = (1.50, True, AMBIENT, h, .10, None)
    return {key+"_"+k:v for k,v in tests.items()}


def sources():
    return {**model.hashes(), "sim/thermal/board_cooling.py": hashlib.sha256(
        Path(__file__).read_bytes()).hexdigest()}


def run_one(data, key, fine):
    checkpoint = None
    if folder := os.getenv("THERMAL_CACHE"):
        digest = hashlib.sha256(json.dumps(sources(),sort_keys=True).encode()).hexdigest()
        checkpoint = Path(folder) / f"{digest}-{key}-{int(fine)}.json"
        if checkpoint.exists():
            return json.loads(checkpoint.read_text())
    tests = scenarios(key, fine)
    options = OPTIONS[key].copy()
    options.pop("h",None)
    if options.pop("copy_plane",False):
        # A surrogate for rerouting. Preserve clearance holes and spokes at PTH pads.
        # It is an intentionally unrouted thermal comparison, never exported to CAD.
        foils = [row for row in data["copper"] if row[0] != "B"]
        data = dict(data,copper=foils+[["B",*r[1:]] for r in foils if r[0]=="I2"])
    solved,_ = model.solve(data,.10 if fine else PITCH,list(tests),scenarios=tests,**options)
    rows = {k.removeprefix(key+"_"):c for k,c in solved.items()}
    if checkpoint is not None:
        temp = checkpoint.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(json.dumps(rows,allow_nan=False))
        temp.replace(checkpoint)
    return rows


def peak(c):
    return max(c["junction_proxy_C"].values())


def audit(d):
    if d["sha256"] != sources() or d["geometry"] != OPTIONS or d["pitch_mm"] != PITCH:
        raise ValueError("Stale 30 °C comparison")
    for fine,keys in ((False, OPTIONS),(True, REFINE)):
        group = d["refinement" if fine else "cases"]
        if set(group) != set(keys):
            raise ValueError("Missing cooling designs")
        for key,rows in group.items():
            tests = scenarios(key,fine)
            if set(tests) != {key+"_"+tag for tag in rows}:
                raise ValueError("Missing cases")
            for tag,c in rows.items():
                args = tests[key+"_"+tag]
                if tuple(c[f] for f in ("servo_A","accessories","ambient_C","h_W_m2K",
                                         "jack_ohm","imposed_efficiency")) != args:
                    raise ValueError("Unexpected operating point")
                amps,vin,parts,copper = model.losses(*args,usb55=False)
                if (c["plated"]!=357 or c["power_pins_only"] != tag.endswith("_pins123")
                        or (c["plate_max_C"] is not None) != (key=="plate")
                        or not (0<=c["heat_error"]<1e-6 and 0<=c["residual"]<1e-6)
                        or parts != c["part_W"] or amps!=c["input_A"] or vin!=c["protected_V"]
                        or abs(sum(parts.values())+sum(copper.values())-c["heat_W"])>1e-8):
                    raise ValueError("Heat or geometry check failed")
                for ref in ("U3","U4"):
                    tj = max(c["buck_pads_C"][ref])+34.8*parts[ref]
                    if not math.isfinite(tj) or not math.isclose(tj,c["junction_proxy_C"][ref]):
                        raise ValueError("Invalid junction estimate")
                if fine:
                    old = d["cases"][key][tag]
                    if c["nodes"]<=old["nodes"] or abs(peak(c)-peak(old))>5:
                        raise ValueError("Investigate grid refinement")
    rows = d["cases"]
    # Compare independently solved 30 °C temperatures to the 40 °C stress runs.
    ref = json.loads(model.REPORT.read_text())["cases"]
    for key,name in (("rev_c","target"),("air_20","airflow"),("plate","plate"),
                     ("restricted","restricted_target")):
        for tag,suffix in (("estimate",""),("eff90","_eff90"),("eff92","_eff92")):
            if name+suffix not in ref:
                continue
            for chip in ("U3","U4"):
                shift = ref[name+suffix]["junction_proxy_C"][chip]-rows[key][tag]["junction_proxy_C"][chip]
                if not math.isclose(shift,10.,abs_tol=1e-4):
                    raise ValueError("Unexpected ambient shift")
    for tag in STAGES:
        order = ["air_20","air_15","air_12","rev_c","rear_half","rear_blocked"]
        if any(peak(rows[a][tag])>=peak(rows[b][tag]) for a,b in zip(order,order[1:])):
            raise ValueError("Unexpected heat transfer trend")
    print("Verified",sum(len(group) for top in ("cases","refinement") for group in d[top].values()),
          "solves including refinements at 30 °C")


def run():
    from multiprocessing import get_context
    import numpy, scipy.sparse, shapely, pyamg
    model.np,model.sp,model.shp,model.pyamg = numpy,scipy.sparse,shapely,pyamg
    data = json.loads(subprocess.check_output([os.getenv("KICAD_PYTHON","/usr/bin/python3"),
                                              "-B",str(HERE/"extract.py")]))
    if data["refill"] or data["sha256"]!=sources()["design/cam_io.kicad_pcb"]:
        raise ValueError("Use the saved, filled PCB")
    result = dict(sha256=sources(),geometry=OPTIONS,pitch_mm=PITCH)
    for name,keys,jobs in [("cases",OPTIONS,3), ("refinement",REFINE,2)]:
        with get_context("fork").Pool(min(jobs,int(os.getenv("THERMAL_JOBS","3")))) as pool:
            rows = pool.starmap(run_one,[(data,k,name=="refinement") for k in keys],chunksize=1)
        result[name] = dict(zip(keys,rows,strict=True))
    audit(result)
    REPORT.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit(json.loads(REPORT.read_text()))
    elif len(sys.argv) == 1:
        run()
    else:
        sys.exit("Usage: board_cooling.py [--audit]")
