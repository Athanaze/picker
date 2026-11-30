#!/usr/bin/env python3
"""Build easyeda_pads_cache.json: the pad table (number, x, y, w, h in mm, y down, relative to the footprint
origin) of JLC's own library footprint for every LCSC part on the BOM. cpl_check.py places these at the CPL
position/rotation and compares them with the board's pads, i.e. it checks the CPL the way JLC uses it.

    python3 easyeda_cache.py [--fetch]

Parts already in the RP2040 board's cache are taken from there. With --fetch, missing parts are downloaded from
EasyEDA's component API (the library JLC's placement uses); only pad coordinates are kept.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design as D

OUT = os.path.join(HERE, "easyeda_pads_cache.json")
RP = os.path.join(HERE, "..", "..", "..", "..", "fsr_usb_rp2040", "hardware", "scripts", "generator", "easyeda_pads_cache.json")
API = "https://easyeda.com/api/products/%s/components?version=6.4.19.5"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
MIL10 = 0.254                       # EasyEDA standard units are 10 mil


def pads_from_api(code):
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "c.json")
        subprocess.run(["curl", "-s", "-m", "40", "-A", UA, API % code, "-o", f], check=True)
        d = json.load(open(f))
    pk = d["result"]["packageDetail"]
    ds = pk["dataStr"]
    ox, oy = float(ds["head"]["x"]), float(ds["head"]["y"])
    pads = []
    for s in ds["shape"]:
        f = s.split("~")
        if f[0] == "PAD":
            pads.append([f[8], round((float(f[2]) - ox) * MIL10, 4), round((float(f[3]) - oy) * MIL10, 4),
                         round(float(f[4]) * MIL10, 6), round(float(f[5]) * MIL10, 6)])
    return dict(name=pk["title"], pads=pads)


cache = json.load(open(OUT)) if os.path.exists(OUT) else {}
rp = json.load(open(RP)) if os.path.exists(RP) else {}
need = sorted({c["lcsc"] for c in D.C if c["lcsc"] and c.get("bom", True)})
for code in need:
    if code in cache:
        continue
    if code in rp:
        cache[code] = rp[code]
    elif "--fetch" in sys.argv:
        cache[code] = pads_from_api(code)
        print("fetched", code, cache[code]["name"])
    else:
        print("missing", code, "(run with --fetch)")
json.dump({k: cache[k] for k in need if k in cache}, open(OUT, "w"), indent=1)
print("cache:", len(cache), "parts")
