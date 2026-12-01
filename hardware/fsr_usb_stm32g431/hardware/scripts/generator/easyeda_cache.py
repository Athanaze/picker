#!/usr/bin/env python3
"""Build easyeda_pads_cache.json for every BOM part of fsr_usb_stm32g431."""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design as D

OUT = os.path.join(HERE, "easyeda_pads_cache.json")
REVA = os.path.join(HERE, "..", "..", "..", "..", "fsr_usb_ch32x035", "hardware", "scripts", "generator", "easyeda_pads_cache.json")
API = "https://easyeda.com/api/products/%s/components?version=6.4.19.5"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
MIL10 = 0.254


def pads_from_api(code):
    for attempt in range(4):
        with tempfile.TemporaryDirectory() as td:
            f = os.path.join(td, "c.json")
            subprocess.run(["curl", "-s", "-m", "40", "-A", UA, API % code, "-o", f], check=True)
            txt = open(f).read()
            if txt.strip().startswith("{"):
                d = json.loads(txt)
                if d.get("result"):
                    pk = d["result"]["packageDetail"]
                    ds = pk["dataStr"]
                    ox, oy = float(ds["head"]["x"]), float(ds["head"]["y"])
                    pads = []
                    for s in ds["shape"]:
                        fl = s.split("~")
                        if fl[0] == "PAD":
                            pads.append([fl[8], round((float(fl[2]) - ox) * MIL10, 4),
                                         round((float(fl[3]) - oy) * MIL10, 4),
                                         round(float(fl[4]) * MIL10, 6), round(float(fl[5]) * MIL10, 6)])
                    return dict(name=pk["title"], pads=pads)
        time.sleep(1.2)
    raise SystemExit("EasyEDA fetch failed for " + code)


cache = json.load(open(OUT)) if os.path.exists(OUT) else {}
reva = json.load(open(REVA)) if os.path.exists(REVA) else {}
need = sorted({c["lcsc"] for c in D.C if c["lcsc"] and c.get("bom", True)})
for code in need:
    if code in cache:
        continue
    if code in reva:
        cache[code] = reva[code]
    elif "--fetch" in sys.argv:
        cache[code] = pads_from_api(code)
        print("fetched", code, cache[code]["name"])
        time.sleep(0.5)
    else:
        print("missing", code, "(run with --fetch)")
json.dump({k: cache[k] for k in need if k in cache}, open(OUT, "w"), indent=1)
print("cache:", len(cache), "parts")
