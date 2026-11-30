#!/usr/bin/env python3
"""Derive the JLCPCB CPL rotation offset of every footprint on the BOM by matching the KiCad footprint against
JLC's own library footprint of the same LCSC part (easyeda_pads_cache.json, see easyeda_cache.py).

offset theta: rotating JLC's footprint by theta (KiCad convention, CCW) makes its pads coincide with the KiCad
footprint's -> JLC rotation = (KiCad rotation + theta) mod 360. The origin must coincide too (CPL Mid X/Y =
KiCad footprint origin), so the reported error is the largest pad-centre distance at the best theta.

    python3 jlc_rot.py          prints the table; make_production.py's ROT_OFFSET must agree with it
"""
import json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sexp
import design as D

LIB = os.path.join(HERE, "..", "..", "lib", "fsr_usb_ch32x035.pretty")
cache = json.load(open(os.path.join(HERE, "easyeda_pads_cache.json")))
# KiCad pad -> JLC pad where the numbering differs; footprints compared by geometry only
FUNC_MAP = {"LED_0603_1608Metric": {"1": "2", "2": "1"}}   # KiCad pad 1 = K; KT-0603R pin 2 = K (datasheet)
GEOMETRIC = {"SW_Push_1P1T_XKB_TS-1187A", "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073",
             "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC"}


def kc_pads(fpname):
    fp = sexp.load(os.path.join(LIB, fpname + ".kicad_mod"))
    return [(str(p[1]), sexp.find(p, "at")[1], sexp.find(p, "at")[2]) for p in sexp.findall(fp, "pad")
            if p[2] != "np_thru_hole"]


def rot(x, y, deg):
    t = math.radians(deg)
    return (x * math.cos(t) + y * math.sin(t), -x * math.sin(t) + y * math.cos(t))


def match(fpname, lcsc):
    e, kp = cache[lcsc], kc_pads(fpname)
    best = None
    for th in (0, 90, 180, 270):
        ep = [(n, *rot(x, y, th)) for n, x, y, w, h in e["pads"]]
        if fpname in GEOMETRIC:
            err = max(max(min(math.hypot(kx - ex, ky - ey) for _, ex, ey in ep) for _, kx, ky in kp),
                      max(min(math.hypot(kx - ex, ky - ey) for _, kx, ky in kp) for _, ex, ey in ep))
        else:
            m, em = FUNC_MAP.get(fpname, {}), {n: (x, y) for n, x, y in ep}
            err = max((math.hypot(kx - em[m.get(n, n)][0], ky - em[m.get(n, n)][1]) if m.get(n, n) in em else 99)
                      for n, kx, ky in kp)
        if best is None or err < best[1]:
            best = (th, err)
    return best


if __name__ == "__main__":
    seen = set()
    for c in D.C:
        if not c["lcsc"] or not c.get("bom", True) or (c["fp"], c["lcsc"]) in seen:
            continue
        seen.add((c["fp"], c["lcsc"]))
        th, err = match(c["fp"], c["lcsc"])
        print("%-50s %-10s %-42s offset %3d  max pad error %.3f mm" % (c["fp"], c["lcsc"], cache[c["lcsc"]]["name"], th, err))
