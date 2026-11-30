#!/usr/bin/env python3
"""fsr_usb_ch32x035 PCB: placement + routing, in BOARD coordinates (mm): origin = rear-left corner,
x to the right, y towards the FRONT (fingers) = up in KiCad's top view. This is the board-local frame of
mechanical/MOUNTING_SPEC.md section 5, so every number there can be used here unchanged.

usage: layout.py <hardware dir> <netlist.xml> [stage]      stage 0 = placement only
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import S
import pcbkit

HW, NETXML = sys.argv[1], sys.argv[2]
STAGE = int(sys.argv[3]) if len(sys.argv) > 3 else 99
BW, BH = 24.0, 32.0                 # board outline (MOUNTING_SPEC P1)
OX, OY = 100.0, 100.0 + BH          # KiCad position of the board origin (rear-left corner)
nl = pcbkit.Netlist(NETXML)
B = pcbkit.Board(nl, os.path.join(HW, "lib", "fsr_usb_ch32x035.pretty"), "fsr_usb_ch32x035")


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


def V(net, x, y, size=0.6, drill=0.3):
    B.via(net, *K(x, y), size, drill)


def Z(net, layer, pts, **kw):
    B.zone(net, layer, [K(*p) for p in pts], **kw)


exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout_place.py")).read())
if STAGE >= 1:
    exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layout_route.py")).read())

B.outline_roundrect(OX, OY - BH, OX + BW, OY, 0.8)
tb = S(":title_block", S(":title", "picker FSR hand sensor (CH32X035F7P6)"), S(":date", "2026-11-30"), S(":rev", "A"),
       S(":company", "picker (github.com/Athanaze/picker), MIT licence"),
       S(":comment", 1, "24 x 32 mm, 2 layers, 1.6 mm; JLCPCB Economic PCBA, top side"))
out = os.path.join(HW, "fsr_usb_ch32x035.kicad_pcb")
B.write(out, tb, thickness=1.6, aux_origin=(OX, OY))
print("wrote", out, "board %.1f x %.1f mm" % (BW, BH))
