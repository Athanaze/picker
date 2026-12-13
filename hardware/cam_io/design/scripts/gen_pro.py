#!/usr/bin/env python3
"""Write cam_io.kicad_pro, .kicad_dru (JLCPCB 2-layer 1 oz rules), fp-lib-table, sym-lib-table."""
import json, os, sys, uuid

OUT = os.path.abspath(sys.argv[1])
PROJ = "cam_io"
NS = uuid.UUID("145e7abe-5d23-4f87-a16c-90b7e4f23c11")
ROOT_UUID = str(uuid.uuid5(NS, "root-sheet"))
SRC = os.path.join(OUT, PROJ + ".kicad_pro")

d = json.load(open(SRC))
d["meta"]["filename"] = PROJ + ".kicad_pro"
d["sheets"] = [[ROOT_UUID, "Root"]]
d["boards"] = []
d["text_variables"] = {}
d["pcbnew"]["last_paths"] = {k: "" for k in d["pcbnew"]["last_paths"]}
d["pcbnew"]["last_paths"]["plot"] = "production/gerbers"
if "schematic" in d and isinstance(d["schematic"].get("top_level_sheets"), list):
    d["schematic"]["top_level_sheets"] = [{"filename": PROJ + ".kicad_sch", "name": PROJ, "uuid": ROOT_UUID}]

settings = d["board"]["design_settings"]
settings["rules"].update(solder_mask_to_copper_clearance=.09, min_silk_clearance=.15,
                         min_via_annular_width=.15, min_text_height=1., min_text_thickness=.15)
for section in (settings,d["erc"]):
    for name, severity in section["rule_severities"].items():
        if severity == "ignore":
            section["rule_severities"][name] = "warning"

ns = d["net_settings"]
ns["netclass_patterns"] = (
    [{"netclass": "Power", "pattern": n} for n in ("/GND", "/+3V3", "/VBUS", "/VIN", "/PAN6", "/TILT6")]
    + [{"netclass": "USB", "pattern": n} for n in ("/USB_DP", "/USB_DM")])

with open(os.path.join(OUT, PROJ + ".kicad_pro"), "w") as f:
    json.dump(d, f, indent=2, sort_keys=True)

dru = """(version 1)
# JLCPCB 2-layer, 1 oz rules not covered by the board-wide minimums (checked 2026-12-13,
# https://jlcpcb.com/capabilities/pcb-capabilities)
(rule "JLC 2-layer 1 oz plated component pads 0.18 mm annulus"
    (constraint annular_width (min 0.18mm))
    (condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'"))
(rule "JLC PTH hole to copper 0.28 mm"
	(constraint hole_clearance (min 0.28mm))
	(condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'"))
(rule "JLC pad hole to pad hole 0.45 mm"
	(constraint hole_to_hole (min 0.45mm))
	(condition "A.Type == 'Pad' && B.Type == 'Pad' && A.Pad_Type == 'Through-hole' && B.Pad_Type == 'Through-hole'"))
(rule "JLC SMD pad to pad 0.15 mm"
	(constraint clearance (min 0.15mm))
	(condition "A.Type == 'Pad' && B.Type == 'Pad' && A.Net != B.Net"))
(rule "JLC NPTH to copper 0.2 mm"
	(constraint hole_clearance (min 0.2mm))
	(condition "A.Type == 'Pad' && A.Pad_Type == 'NPTH, mechanical'"))
(rule "Silkscreen text >= 1.0 mm / 0.15 mm (JLC legend)"
	(layer "?.Silkscreen")
	(constraint text_height (min 1.0mm))
	(constraint text_thickness (min 0.15mm))
	(condition "A.Type == 'Text' || A.Type == 'Field'"))
"""
with open(os.path.join(OUT, PROJ + ".kicad_dru"), "w") as f:
    f.write(dru)
with open(os.path.join(OUT, "fp-lib-table"), "w") as f:
    f.write('(fp_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/lib/%s.pretty")'
            '(options "")(descr "Project-local footprints"))\n)\n' % (PROJ, PROJ))
with open(os.path.join(OUT, "sym-lib-table"), "w") as f:
    f.write('(sym_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/lib/%s.kicad_sym")'
            '(options "")(descr "Project-local symbols"))\n)\n' % (PROJ, PROJ))
print("wrote project, dru, lib tables")
