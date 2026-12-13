"""Fail before an export if a board check was waived or relaxed."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from sexp import load, find, findall

project = Path("cam_io.kicad_pro")
d = json.loads(project.read_text())
settings = d["board"]["design_settings"]
for label, conf in (("erc",d["erc"]), ("drc",settings)):
    ignored = [k for k,v in conf["rule_severities"].items() if v not in ("error","warning")]
    if ignored or conf[label+"_exclusions"]:
        raise SystemExit(f"{label} contains exclusions or disabled checks: {ignored}")
for rule, minimum in {
    "min_clearance":.127, "min_track_width":.127, "min_copper_edge_clearance":.30,
    "min_hole_clearance":.20, "min_hole_to_hole":.25, "min_through_hole_diameter":.25,
    "min_via_annular_width":.15, "min_via_diameter":.50,
    "min_silk_clearance":.15, "min_text_height":1., "min_text_thickness":.15,
    "solder_mask_to_copper_clearance":.09,
}.items():
    if settings["rules"][rule] < minimum:
        raise SystemExit(f"{rule} below {minimum} mm")
with tempfile.TemporaryDirectory() as temp:
    shutil.copy(project, temp)
    subprocess.run([sys.executable, "scripts/gen_pro.py", temp], check=True, stdout=subprocess.DEVNULL)
    if (Path(temp)/"cam_io.kicad_dru").read_bytes() != Path("cam_io.kicad_dru").read_bytes():
        raise SystemExit("Missing or modified custom manufacturing rules")
# The USB, copper and thermal results depend on this precise stack.
stack = find(find(load("cam_io.kicad_pcb"), "setup"), "stackup")
actual = [(x[1], find(x, "type")[1], find(x, "thickness")[1], (find(x, "epsilon_r") or [None, None])[1])
          for x in findall(stack, "layer") if find(x, "thickness")]
if actual != [
    ("F.Mask", "Top Solder Mask", .01, None),
    ("F.Cu", "copper", .035, None),
    ("dielectric 1", "prepreg", .2104, 4.4),
    ("In1.Cu", "copper", .0152, None),
    ("dielectric 2", "core", 1.065, 4.5),
    ("In2.Cu", "copper", .0152, None),
    ("dielectric 3", "prepreg", .2104, 4.4),
    ("B.Cu", "copper", .035, None),
    ("B.Mask", "Bottom Solder Mask", .01, None),
] or find(stack, "copper_finish")[1] != "OSP":
    raise SystemExit("Expected JLC04161H-7628 with OSP. Recheck all simulation inputs.")
title = find(load("cam_io.kicad_sch"), "title_block")
if (find(title,"rev")[1] != "E2" or not any("four copper layers" in entry[2]
                                           for entry in findall(title,"comment"))):
    raise SystemExit("Reconcile the schematic title block with the PCB revision and stack")
print("No ERC/DRC waivers. Project minimums and custom manufacturing rules checked.")
