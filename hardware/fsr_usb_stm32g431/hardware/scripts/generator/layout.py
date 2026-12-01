#!/usr/bin/env python3
"""fsr_usb_stm32g431 (Rev-B) PCB: placement + routing in BOARD coordinates (mm).

Origin = rear-left corner, +x right, +y towards the FRONT (fingers).
Board size: 28.0 x 34.0 mm (fits existing 29 x 36 mm dorsal saddle flat seat; preserves exact 18 x 26 mm M2 hole spacing).
Usage: layout.py <hardware dir> <netlist.xml> [stage]   (stage 0 = placement only)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import S
import pcbkit

HW, NETXML = sys.argv[1], sys.argv[2]
STAGE = int(sys.argv[3]) if len(sys.argv) > 3 else 99
BW, BH = 28.0, 34.0
OX, OY = 100.0, 100.0 + BH
nl = pcbkit.Netlist(NETXML)
B = pcbkit.Board(nl, os.path.join(HW, "lib", "fsr_usb_stm32g431.pretty"), "fsr_usb_stm32g431",
                 sheetfile="fsr_usb_stm32g431.kicad_sch")


def K(x, y):
    """board -> KiCad coordinates"""
    return (OX + x, OY - y)


def place(ref, x, y, ang=0, side="F", **kw):
    X, Y = K(x, y)
    return B.place(ref, X, Y, ang, side, **kw)


def P(ref, num, idx=0):
    """pad centre in board coordinates"""
    X, Y = B.pad(ref, num, idx)
    return (round(X - OX, 4), round(OY - Y, 4))


def T(net, pts, w=0.2, layer="F.Cu"):
    B.track(net, [K(*p) for p in pts], w, layer)


def V(net, x, y, size=0.55, drill=0.3):
    B.via(net, *K(x, y), size, drill)


def Z(net, layer, pts, **kw):
    B.zone(net, layer, [K(*p) for p in pts], **kw)


exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout_place.py")).read())
if STAGE >= 1:
    exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout_route.py")).read())

B.outline_roundrect(OX, OY - BH, OX + BW, OY, 0.8)
tb = S(":title_block", S(":title", "picker Rev-B 4-tier hand sensor (STM32G431CBT6)"),
       S(":date", "2026-12-01"), S(":rev", "B"),
       S(":company", "picker (github.com/Athanaze/picker), MIT licence"),
       S(":comment", 1, "28 x 34 mm, 2 layers, 1.6 mm; JLCPCB Economic PCBA (PT=0), top side"))
out = os.path.join(HW, "fsr_usb_stm32g431.kicad_pcb")
B.write(out, tb, thickness=1.6, aux_origin=(OX, OY))
print("wrote", out, "board %.1f x %.1f mm" % (BW, BH))
