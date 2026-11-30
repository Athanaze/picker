#!/usr/bin/env python3
"""Write fsr_usb_ch32x035.kicad_pro (+ .kicad_dru with JLCPCB rules, + fp/sym-lib-table).

Starts from the RP2040 board's project file (same KiCad 10 defaults and JLCPCB 2-layer rules) and sets this
project's name, sheet and net classes.

    python3 gen_pro.py <hardware dir>
"""
import json, os, sys, uuid

OUT = os.path.abspath(sys.argv[1])
PROJ = "fsr_usb_ch32x035"
NS = uuid.UUID("3c5d2a8e-1f47-4b6a-9d0e-c3a2b7f41e55")
ROOT_UUID = str(uuid.uuid5(NS, "root-sheet"))
SRC = os.path.join(OUT, "..", "..", "fsr_usb_rp2040", "hardware", "fsr_usb_rp2040.kicad_pro")

d = json.load(open(SRC))
d["meta"]["filename"] = PROJ + ".kicad_pro"
d["sheets"] = [[ROOT_UUID, "Root"]]
d["boards"] = []
d["text_variables"] = {}
d["pcbnew"]["last_paths"] = {k: "" for k in d["pcbnew"]["last_paths"]}
d["pcbnew"]["last_paths"]["plot"] = "production/gerbers"
if "schematic" in d:
    for k in ("top_level_sheets",):
        if k in d["schematic"]:
            d["schematic"][k] = [{"filename": PROJ + ".kicad_sch", "name": PROJ, "uuid": ROOT_UUID}] \
                if isinstance(d["schematic"][k], list) and d["schematic"][k] else d["schematic"][k]
ns = d["net_settings"]
ns["netclass_patterns"] = (
    [{"netclass": "Power", "pattern": n} for n in ("GND", "+3V3", "VBUS")]
    + [{"netclass": "USB", "pattern": n} for n in ("/USB_DP", "/USB_DM")])

with open(os.path.join(OUT, PROJ + ".kicad_pro"), "w") as f:
    json.dump(d, f, indent=2, sort_keys=True)

dru = """(version 1)
# JLCPCB 2-layer, 1 oz rules not covered by the board-wide minimums (checked 2026-11-30,
# https://jlcpcb.com/capabilities/pcb-capabilities)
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
	(constraint text_height (min 0.99mm))
	(constraint text_thickness (min 0.149mm))
	(condition "A.Type == 'Text' || A.Type == 'Field'"))
# JLC wants the tooling holes in the board corners; three corners hold an M2 hole, so each tooling hole sits
# between that hole and the corner, inside the M2 hole's courtyard (screw-head area). Neither is assembled.
(rule "Tooling holes may sit inside an M2 hole's courtyard"
	(constraint courtyard_clearance)
	(severity ignore)
	(condition "(A.Reference == 'TH*' && B.Reference == 'H*') || (A.Reference == 'H*' && B.Reference == 'TH*')"))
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
