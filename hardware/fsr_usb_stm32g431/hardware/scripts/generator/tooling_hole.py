#!/usr/bin/env python3
"""JLCPCB SMT tooling-hole footprint for fsr_usb_stm32g431 (1.152 mm NPTH, 0.148 mm mask margin)."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import S

NAME = "ToolingHole_JLC_1.152mm_NPTH"
DRILL = 1.152
MASK_MARGIN = 0.148
KEEPOUT_R = 1.0
COURTYARD_R = 1.0
JLC_URL = "https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order"


def footprint():
    def prop(name, val, x, y, layer, hide=False):
        p = S(":property", name, val, S(":at", x, y, 0), S(":layer", layer))
        if hide:
            p.append(S(":hide", ":yes"))
        p.append(S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15))))
        return p
    n = 36
    pts = [S(":xy", round(KEEPOUT_R * math.cos(2 * math.pi * k / n), 4),
             round(KEEPOUT_R * math.sin(2 * math.pi * k / n), 4)) for k in range(n)]
    return S(":footprint", NAME, S(":version", 20260206), S(":generator", "fsr_usb_stm32g431_build_lib"),
             S(":generator_version", "10.0"), S(":layer", "F.Cu"),
             S(":descr", "JLCPCB SMT tooling hole: %.3f mm round NPTH, mask margin %.3f mm, keep-out r=%.1f mm"
               % (DRILL, MASK_MARGIN, KEEPOUT_R)),
             S(":tags", "tooling hole JLCPCB PCBA NPTH 1.152mm"),
             prop("Reference", "REF**", 0, -1.8, "F.SilkS"),
             prop("Value", NAME, 0, 1.8, "F.Fab"),
             prop("Datasheet", JLC_URL, 0, 0, "F.Fab", hide=True),
             prop("Description", "JLCPCB assembly tooling hole, 1.152 mm NPTH", 0, 0, "F.Fab", hide=True),
             S(":attr", ":exclude_from_pos_files", ":exclude_from_bom"),
             S(":duplicate_pad_numbers_are_jumpers", ":no"),
             S(":fp_circle", S(":center", 0, 0), S(":end", COURTYARD_R, 0),
               S(":stroke", S(":width", 0.05), S(":type", ":solid")), S(":fill", ":no"), S(":layer", "F.CrtYd")),
             S(":fp_circle", S(":center", 0, 0), S(":end", KEEPOUT_R, 0),
               S(":stroke", S(":width", 0.1), S(":type", ":dash")), S(":fill", ":no"), S(":layer", "F.Fab")),
             S(":pad", "", ":np_thru_hole", ":circle", S(":at", 0, 0), S(":size", DRILL, DRILL), S(":drill", DRILL),
               S(":layers", "*.Cu", "*.Mask"), S(":solder_mask_margin", MASK_MARGIN)),
             S(":zone", S(":layers", "F.Cu", "B.Cu"), S(":name", "tooling hole copper keep-out"),
               S(":hatch", ":edge", 0.5), S(":connect_pads", S(":clearance", 0)), S(":min_thickness", 0.25),
               S(":keepout", S(":tracks", ":not_allowed"), S(":vias", ":not_allowed"), S(":pads", ":allowed"),
                 S(":copperpour", ":not_allowed"), S(":footprints", ":allowed")),
               S(":fill", S(":thermal_gap", 0.5), S(":thermal_bridge_width", 0.5)),
               S(":polygon", S(":pts", *pts))),
             S(":embedded_fonts", ":no"))


def write(hw):
    path = os.path.join(hw, "lib", "fsr_usb_stm32g431.pretty", NAME + ".kicad_mod")
    sexp.save(footprint(), path)
    return path


if __name__ == "__main__":
    print("wrote", write(sys.argv[1]))
