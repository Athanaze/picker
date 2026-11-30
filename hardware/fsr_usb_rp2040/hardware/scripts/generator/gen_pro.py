#!/usr/bin/env python3
"""Write fsr_usb_rp2040.kicad_pro (+ .kicad_dru with JLCPCB rules).

Starts from the Raspberry Pi minimal design project file (MIT) for KiCad-10 defaults,
then sets JLCPCB 2-layer / 1 oz design rules and the project net classes.
"""
import json, os, sys, uuid
HW = os.environ.get("FSR_UPSTREAM", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))   # dir holding dl_min/, dl_sym/, dl_fp/, dl_3d/, dl_easyeda/
OUT = sys.argv[1]
PROJ = "fsr_usb_rp2040"
NS = uuid.UUID("6f0b6c1e-6a52-4f5e-9a1c-2f5f0c3f5d10")
ROOT_UUID = str(uuid.uuid5(NS, "root-sheet"))

d = json.load(open(os.path.join(HW, "dl_min", "RPI-RP2040-MINIMAL_R3-S1_public", "RPI-RP2040-MINIMAL_R3-S1.kicad_pro")))
d["meta"]["filename"] = PROJ + ".kicad_pro"
d["sheets"] = [[ROOT_UUID, "Root"]]
d["boards"] = []
d["text_variables"] = {}
d["libraries"] = {"pinned_footprint_libs": [], "pinned_symbol_libs": []}
d["pcbnew"]["last_paths"] = {k: "" for k in d["pcbnew"]["last_paths"]}
d["pcbnew"]["last_paths"]["plot"] = "production/gerbers"

ds = d["board"]["design_settings"]
ds["rules"].update({
    # JLCPCB 2-layer 1 oz capabilities (jlcpcb.com/capabilities/pcb-capabilities, checked 2026-11-30)
    "min_clearance": 0.127,             # JLC 0.10 mm min; keep 5 mil
    "min_track_width": 0.127,           # JLC 0.10 mm min
    "min_via_diameter": 0.5,            # JLC 0.25 min; >=0.45 avoids the small-via surcharge
    "min_via_annular_width": 0.1,
    "min_through_hole_diameter": 0.25,  # RPi EP vias are 0.25 mm (JLC min 0.15, no surcharge at 0.6 mm pad)
    "min_hole_clearance": 0.2,          # JLC via hole to track 0.2 (PTH 0.28 in .kicad_dru)
    "min_hole_to_hole": 0.25,           # JLC via hole-to-hole 0.2 (pad 0.45 in .kicad_dru)
    "min_copper_edge_clearance": 0.3,   # JLC routed edge 0.2
    "min_silk_clearance": 0.0,
    "min_text_height": 0.8,
    "min_text_thickness": 0.12,
    "solder_mask_to_copper_clearance": 0.0,
    "min_resolved_spokes": 1,           # pads with one spoke also have a direct trace + via to GND
})
ds["defaults"]["silk_line_width"] = 0.15
ds["defaults"]["silk_text_size_h"] = 1.0
ds["defaults"]["silk_text_size_v"] = 1.0
ds["defaults"]["silk_text_thickness"] = 0.15
ds["defaults"]["zones"]["min_clearance"] = 0.2
ds["track_widths"] = [0.0, 0.2, 0.25, 0.3, 0.4, 0.5]
ds["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.6, "drill": 0.3}]
ds["diff_pair_dimensions"] = [{"gap": 0.0, "via_gap": 0.0, "width": 0.0}, {"gap": 0.15, "via_gap": 0.25, "width": 0.3}]
sev = ds.get("rule_severities", {})
sev["lib_footprint_issues"] = "warning"
sev["lib_footprint_mismatch"] = "warning"
ds["rule_severities"] = sev

base = dict(d["net_settings"]["classes"][0])
def nc(name, clearance, track, via_d=0.6, via_dr=0.3, dp_w=0.3, dp_g=0.15, prio=0):
    c = dict(base)
    c.update({"name": name, "clearance": clearance, "track_width": track, "via_diameter": via_d, "via_drill": via_dr,
              "diff_pair_width": dp_w, "diff_pair_gap": dp_g, "diff_pair_via_gap": 0.25, "priority": prio})
    return c
d["net_settings"]["classes"] = [
    nc("Default", 0.15, 0.2, prio=2147483647),
    nc("Power", 0.15, 0.4, prio=1),
    nc("USB", 0.15, 0.3, prio=0),
]
d["net_settings"]["netclass_assignments"] = None
d["net_settings"]["netclass_patterns"] = [
    {"netclass": "Power", "pattern": n} for n in ("GND", "+3V3", "+3V3A", "+1V1", "VBUS")
] + [{"netclass": "USB", "pattern": n} for n in ("/USB_DP", "/USB_DM", "/USB_DP_C", "/USB_DM_C")]

with open(os.path.join(OUT, PROJ + ".kicad_pro"), "w") as f:
    json.dump(d, f, indent=2, sort_keys=True)

dru = """(version 1)
# JLCPCB 2-layer, 1 oz rules not covered by the board-wide minimums (checked 2026-11-30,
# https://jlcpcb.com/capabilities/pcb-capabilities)
(rule "JLC PTH hole to copper 0.28 mm"
	(constraint hole_clearance (min 0.28mm))
	(condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole' && A.Name != '57'"))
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
"""
with open(os.path.join(OUT, PROJ + ".kicad_dru"), "w") as f:
    f.write(dru)
print("wrote project + dru")
