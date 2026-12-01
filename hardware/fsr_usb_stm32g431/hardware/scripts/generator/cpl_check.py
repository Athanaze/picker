#!/usr/bin/env python3
"""Independent CPL check against EasyEDA/JLC library pad positions."""
import csv, json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sexp

HW = os.path.abspath(os.path.join(HERE, "..", ".."))
cache = json.load(open(os.path.join(HERE, "easyeda_pads_cache.json")))
lcsc = {}
for r in csv.DictReader(open(os.path.join(HW, "production", "bom_jlcpcb.csv"))):
    for d in r["Designator"].split(","):
        lcsc[d] = (r["LCSC Part #"], r["Footprint"])

b = sexp.load(os.path.join(HW, "fsr_usb_stm32g431.kicad_pcb"))
setup = sexp.find(b, "setup")
ao = sexp.find(setup, "aux_axis_origin")
AX, AY = ao[1], ao[2]

boardpads = {}
for fp in sexp.findall(b, "footprint"):
    ref = [p for p in sexp.findall(fp, "property") if p[1] == "Reference"][0][2]
    at = sexp.find(fp, "at")
    fx, fy = at[1], at[2]
    fr = at[3] if len(at) > 3 else 0
    t = math.radians(fr)
    out = []
    for p in sexp.findall(fp, "pad"):
        if p[2] == "np_thru_hole":
            continue
        pa = sexp.find(p, "at")
        lx, ly = pa[1], pa[2]
        x = fx + lx * math.cos(t) + ly * math.sin(t)
        y = fy - lx * math.sin(t) + ly * math.cos(t)
        out.append((str(p[1]), x - AX, AY - y))
    boardpads[ref] = out

FUNC = {
    "LED_0603_1608Metric": {"1": "2", "2": "1"},
    "LED_0805_2012Metric": {"1": "2", "2": "1"},
}
GEO = {
    "SW_Push_1P1T_XKB_TS-1187A",
    "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073",
    "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC",
}

worst = 0.0
for r in csv.DictReader(open(os.path.join(HW, "production", "cpl_jlcpcb.csv"))):
    ref = r["Designator"]
    mx = float(r["Mid X"][:-2])
    my = float(r["Mid Y"][:-2])
    rot = math.radians(float(r["Rotation"]))
    lc, fpn = lcsc[ref]
    ep = []
    for n, x, y, w, h in cache[lc]["pads"]:
        X, Y = x, -y
        ep.append((n, mx + X * math.cos(rot) - Y * math.sin(rot), my + X * math.sin(rot) + Y * math.cos(rot)))
    kp = boardpads[ref]
    if fpn in GEO:
        err = max(max(min(math.hypot(kx - ex, ky - ey) for _, ex, ey in ep) for _, kx, ky in kp),
                  max(min(math.hypot(kx - ex, ky - ey) for _, kx, ky in kp) for _, ex, ey in ep))
    else:
        m = FUNC.get(fpn, {})
        em = {n: (x, y) for n, x, y in ep}
        err = max(math.hypot(kx - em[m.get(n, n)][0], ky - em[m.get(n, n)][1]) for n, kx, ky in kp)
    worst = max(worst, err)
    flag = "" if err < 0.10 else "   <-- MISMATCH"
    print("%-4s %-10s rot %6s  max pad offset %.4f mm%s" % (ref, lc, r["Rotation"], err, flag))
print("WORST %.4f mm" % worst)
if worst >= 0.10:
    sys.exit("CPL pad offset >= 0.10 mm!")
