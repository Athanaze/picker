#!/usr/bin/env python3
"""JLCPCB SMT tooling-hole footprint for fsr_usb_ch32x035 (no upstream download needed).

    python3 tooling_hole.py <hardware dir>      writes lib/fsr_usb_ch32x035.pretty/ToolingHole_JLC_1.152mm_NPTH.kicad_mod

JLCPCB help "How to add tooling holes for PCB assembly order" (checked 2026-11-30):
  * Economic PCBA: tooling holes are a must; 2 or 3 of them, in opposite corners, as far apart as practical,
  * 1.152 mm (45.4 mil) round NON-plated hole with 0.148 mm solder-mask expansion (Altium "Solder Mask
    Expansion" = per side, so the mask opening is 1.152 + 2 x 0.148 = 1.448 mm),
  * in empty space away from traces (copper allowed only if there is no room); their drawing asks for
    >= 0.248 mm copper clearance around the hole,
  * holes that do not meet this are not used and JLC adds its own.
Here: pad size = drill (no annular ring), KiCad solder_mask_margin 0.148 on both sides, no paste, and a
copper keep-out (rule area, both layers) of radius KEEPOUT_R, i.e. 0.42 mm of bare laminate around the hole
edge, so neither tracks, vias nor the GND pours come near it. Courtyard = the keep-out circle.
"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import S

NAME = "ToolingHole_JLC_1.152mm_NPTH"
DRILL = 1.152          # mm, JLC
MASK_MARGIN = 0.148    # mm per side, JLC -> 1.448 mm opening
KEEPOUT_R = 1.0        # mm, copper keep-out radius (hole edge + 0.424 mm)
COURTYARD_R = 1.0      # mm
JLC_URL = "https://jlcpcb.com/help/article/how-to-add-tooling-holes-for-pcb-assembly-order"


def footprint():
    def prop(name, val, x, y, layer, hide=False):
        p = S(":property", name, val, S(":at", x, y, 0), S(":layer", layer))
        if hide:
            p.append(S(":hide", ":yes"))
        p.append(S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15))))
        return p
    n = 36
    pts = [S(":xy", round(KEEPOUT_R * math.cos(2 * math.pi * k / n), 4), round(KEEPOUT_R * math.sin(2 * math.pi * k / n), 4))
           for k in range(n)]
    return S(":footprint", NAME, S(":version", 20260206), S(":generator", "fsr_usb_ch32x035_build_lib"),
             S(":generator_version", "10.0"), S(":layer", "F.Cu"),
             S(":descr", "JLCPCB SMT tooling hole: %.3f mm round non-plated hole, solder mask expansion %.3f mm "
               "(opening %.3f mm), no paste; copper keep-out r=%.1f mm on both layers. %s"
               % (DRILL, MASK_MARGIN, DRILL + 2 * MASK_MARGIN, KEEPOUT_R, JLC_URL)),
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
    path = os.path.join(hw, "lib", "fsr_usb_ch32x035.pretty", NAME + ".kicad_mod")
    sexp.save(footprint(), path)
    return path


if __name__ == "__main__":
    print("wrote", write(sys.argv[1]))
