"""Independent CPL check: place each JLC library footprint (pad table in easyeda_pads_cache.json, see
easyeda_cache.py) at the CPL Mid X/Y + Rotation exactly as JLC does, and compare with the board's pads (by pad
number; by geometry for the switch, USB-C and GH connectors; the LED by function). Prints the worst pad error
per part; anything above 0.15 mm is flagged."""
import csv, json, math, sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
HW = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
cache = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'easyeda_pads_cache.json')))
bom = {r['Designator']: r for r in []}
lcsc = {}
for r in csv.DictReader(open(HW + '/production/bom_jlcpcb.csv')):
    for d in r['Designator'].split(','):
        lcsc[d] = (r['LCSC Part #'], r['Footprint'])
b = sexp.load(HW + '/fsr_usb_ch32x035.kicad_pcb')
setup = sexp.find(b, 'setup'); ao = sexp.find(setup, 'aux_axis_origin'); AX, AY = ao[1], ao[2]
boardpads = {}
for fp in sexp.findall(b, 'footprint'):
    ref = [p for p in sexp.findall(fp, 'property') if p[1] == 'Reference'][0][2]
    at = sexp.find(fp, 'at'); fx, fy = at[1], at[2]; fr = at[3] if len(at) > 3 else 0
    t = math.radians(fr); out = []
    for p in sexp.findall(fp, 'pad'):
        if p[2] == 'np_thru_hole':
            continue
        pa = sexp.find(p, 'at'); lx, ly = pa[1], pa[2]
        x = fx + lx * math.cos(t) + ly * math.sin(t); y = fy - lx * math.sin(t) + ly * math.cos(t)
        out.append((str(p[1]), x - AX, AY - y))
    boardpads[ref] = out
FUNC = {'LED_0603_1608Metric': {'1': '2', '2': '1'}}
GEO = {'SW_Push_1P1T_XKB_TS-1187A', 'USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073',
       'JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC'}
worst = 0
for r in csv.DictReader(open(HW + '/production/cpl_jlcpcb.csv')):
    ref = r['Designator']; mx = float(r['Mid X'][:-2]); my = float(r['Mid Y'][:-2]); rot = math.radians(float(r['Rotation']))
    lc, fpn = lcsc[ref]
    ep = []
    for n, x, y, w, h in cache[lc]['pads']:
        X, Y = x, -y                                  # EasyEDA (y down) -> y up
        ep.append((n, mx + X * math.cos(rot) - Y * math.sin(rot), my + X * math.sin(rot) + Y * math.cos(rot)))
    kp = boardpads[ref]
    if fpn in GEO:
        err = max(max(min(math.hypot(kx - ex, ky - ey) for _, ex, ey in ep) for _, kx, ky in kp),
                  max(min(math.hypot(kx - ex, ky - ey) for _, kx, ky in kp) for _, ex, ey in ep))
    else:
        m = FUNC.get(fpn, {}); em = {n: (x, y) for n, x, y in ep}
        err = max(math.hypot(kx - em[m.get(n, n)][0], ky - em[m.get(n, n)][1]) for n, kx, ky in kp)
    worst = max(worst, err)
    flag = '' if err < 0.15 else '   <-- MISMATCH'
    print('%-4s %-10s rot %6s  max pad offset %.3f mm%s' % (ref, lc, r['Rotation'], err, flag))
print('WORST', round(worst, 3))
