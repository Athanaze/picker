#!/usr/bin/env python3
"""fsr_usb_rp2040 PCB: placement + routing (all coordinates relative to the RP2040 centre).

usage: layout.py <hardware dir> <netlist.xml> [stage]
"""
import os, sys, math
sys.path.insert(0, os.path.dirname(__file__))
import sexp
from sexp import S
import pcbkit

HW, NETXML = sys.argv[1], sys.argv[2]
STAGE = int(sys.argv[3]) if len(sys.argv) > 3 else 99
OX, OY = 100.0, 100.0          # absolute position of U1 centre
nl = pcbkit.Netlist(NETXML)
B = pcbkit.Board(nl, os.path.join(HW, "lib", "fsr_usb_rp2040.pretty"), "fsr_usb_rp2040")

def A(x, y):
    return (OX + x, OY + y)

def place(ref, x, y, ang=0, side="F", **kw):
    return B.place(ref, OX + x, OY + y, ang, side, **kw)

def P(ref, num, idx=0):
    """pad centre, relative coordinates"""
    x, y = B.pad(ref, num, idx)
    return (round(x - OX, 4), round(y - OY, 4))

def T(net, pts, w=0.2, layer="F.Cu"):
    B.track(net, [A(*p) for p in pts], w, layer)

def V(net, x, y, size=0.6, drill=0.3):
    B.via(net, OX + x, OY + y, size, drill)

def Z(net, layer, pts, **kw):
    B.zone(net, layer, [A(*p) for p in pts], **kw)

def NET(ref, num):
    return B.padnet(ref, num)

# ------------------------------------------------------------------ board outline
BX0, BY0, BX1, BY1 = -15.0, -19.4, 18.0, 12.6   # refined below
exec(open(os.path.join(os.path.dirname(__file__), "layout_place.py")).read())
if STAGE >= 1:
    exec(open(os.path.join(os.path.dirname(__file__), "layout_route.py")).read())

B.outline_roundrect(OX + BX0, OY + BY0, OX + BX1, OY + BY1, 1.0)
tb = S(":title_block", S(":title", "FSR-USB RP2040"), S(":date", "2026-11-30"), S(":rev", "1.0"),
       S(":company", "SO-101 / Amazing Hand raspberry picker"),
       S(":comment", 1, "RP2040 core after Raspberry Pi RP2040 Minimal Design R3 (MIT)"))
out = os.path.join(HW, "fsr_usb_rp2040.kicad_pcb")
B.write(out, tb, thickness=1.6, aux_origin=(OX + BX0, OY + BY1))
print("wrote", out, "board %.1f x %.1f mm" % (BX1 - BX0, BY1 - BY0))
