#!/usr/bin/env python3
"""Derive JLCPCB CPL rotation offsets by matching each KiCad footprint against the EasyEDA/JLC
library footprint of the same LCSC part (the reference JLC uses for placement).

offset theta: rotating the EasyEDA footprint by theta (KiCad convention, CCW) makes its pads coincide
with the KiCad footprint -> JLC rotation = (KiCad rotation + theta) mod 360.
Also reports the origin offset (must be ~0: CPL Mid X/Y = KiCad footprint origin).
"""
import json, math, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import sexp
from easyeda2kicad.easyeda import easyeda_api, easyeda_importer

LIB = sys.argv[1]           # .pretty dir
BOMJ = sys.argv[2]          # json: list of [footprint, lcsc]
OUT = sys.argv[3]
api = easyeda_api.EasyedaApi()
CACHE = os.path.join(os.path.dirname(OUT), "easyeda_pads_cache.json")
cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}

def ee_pads(lcsc):
    if lcsc not in cache:
        for attempt in range(6):
            d = api.get_cad_data_of_component(lcsc_id=lcsc)
            if d and "packageDetail" in d:
                break
            time.sleep(20)
        fp = easyeda_importer.EasyedaFootprintImporter(d).get_footprint()
        ox, oy = fp.bbox.x, fp.bbox.y
        cache[lcsc] = dict(name=fp.info.name, pads=[(p.number, round(p.center_x - ox, 4), round(p.center_y - oy, 4),
                                                    p.width, p.height) for p in fp.pads])
        json.dump(cache, open(CACHE, "w"), indent=1)
        time.sleep(1.0)
    return cache[lcsc]

def kc_pads(fpname):
    fp = sexp.load(os.path.join(LIB, fpname + ".kicad_mod"))
    out = []
    for p in sexp.findall(fp, "pad"):
        if p[2] == "np_thru_hole":
            continue
        if fpname.startswith("RP2040") and p[2] == "thru_hole":
            continue            # the 9 thermal vias in the exposed pad are not component pads
        at = sexp.find(p, "at")
        out.append((str(p[1]), at[1], at[2]))
    return out

def rot(x, y, deg):
    t = math.radians(deg)
    return (x * math.cos(t) + y * math.sin(t), -x * math.sin(t) + y * math.cos(t))

# functional pad mapping KiCad -> EasyEDA where the numbering differs
FUNC_MAP = {
    "LED_0603_1608Metric": {"1": "2", "2": "1"},   # KiCad pad1 = K; JLC/EasyEDA KT-0603R pin 2 = K (datasheet: pin 2 '-')
}
GEOMETRIC = {"SW_Push_1P1T_XKB_TS-1187A", "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073"}

res = {}
for fpname, lcsc in json.load(open(BOMJ)):
    e = ee_pads(lcsc)
    kp = kc_pads(fpname)
    best = None
    for th in (0, 90, 180, 270):
        ep = [(n, *rot(x, y, th)) for n, x, y, w, h in e["pads"]]
        if fpname in GEOMETRIC:
            d1 = max(min(math.hypot(kx - ex, ky - ey) for _, ex, ey in ep) for _, kx, ky in kp)
            d2 = max(min(math.hypot(kx - ex, ky - ey) for _, kx, ky in kp) for _, ex, ey in ep)
            err = max(d1, d2)
        else:
            m = FUNC_MAP.get(fpname, {})
            emap = {n: (x, y) for n, x, y in ep}
            err = 0
            for n, kx, ky in kp:
                en = m.get(n, n)
                if en not in emap:
                    err = 99; break
                ex, ey = emap[en]
                err = max(err, math.hypot(kx - ex, ky - ey))
        if best is None or err < best[1]:
            best = (th, err)
    res[fpname + "|" + lcsc] = dict(footprint=fpname, lcsc=lcsc, easyeda=e["name"], offset=best[0],
                                    max_pad_error_mm=round(best[1], 3), method="geometric" if fpname in GEOMETRIC else
                                    ("pin-function map " + str(FUNC_MAP[fpname]) if fpname in FUNC_MAP else "pad numbers"))
    print("%-48s %-10s %-40s offset %3d  max pad error %.3f mm" % (fpname, lcsc, e["name"], best[0], best[1]))
json.dump(res, open(OUT, "w"), indent=1)
