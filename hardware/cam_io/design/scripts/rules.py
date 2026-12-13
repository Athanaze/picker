"""Fail before an export if a board check was waived or relaxed."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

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
print("No ERC/DRC waivers. Project minimums and custom manufacturing rules checked.")
