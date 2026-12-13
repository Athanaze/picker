#!/usr/bin/env python3
"""Download public JLCPCB catalogue facts and EasyEDA land patterns by exact code."""
import argparse
import csv
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOM = ROOT.parent / "design/production/bom_jlcpcb.csv"
PADS = ROOT / "easyeda_pads_cache.json"
PARTS = ROOT / "catalog.json"
API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120 Safari/537.36")


def get(url, data=None):
    args = ["curl", "-fsSL", "--max-time", "40", "--retry", "2", "-A", AGENT]
    if data:
        args.extend(["-H", "Content-Type: application/json", "--data", json.dumps(data)])
    return subprocess.check_output([*args, url], text=True)


def land_pattern(item, code):
    if item["lcsc"]["number"] != code:
        raise ValueError(f"{code}: EasyEDA returned a different code")
    pkg = item["packageDetail"]
    data = pkg["dataStr"]
    ox, oy = float(data["head"]["x"]), float(data["head"]["y"])
    pads, drills = [], []
    for shape in data["shape"]:
        f = shape.split("~")
        if f[0] != "PAD":
            continue
        angle = float(f[11]) % 180
        if angle not in (0, 90):
            raise ValueError(f"{code}: unsupported rotation {angle}")
        x, y = float(f[2]) - ox, float(f[3]) - oy
        w, h = float(f[4]), float(f[5])
        if angle == 90:
            w, h = h, w
        pads.append([f[8], *[round(v * 0.254, 4) for v in (x, y, w, h)]])
        d = float(f[9]) * 2
        if d:
            length = float(f[13] or 0)
            drills.append([len(pads)-1, round(d * .254, 4), round(max(d, length) * .254, 4)])
    if not pads:
        raise ValueError(f"{code}: no pads")
    result = {"name": pkg["title"], "pads": pads}
    if drills:
        result["drills"] = drills
    return result


def easyeda(code):
    url = f"https://easyeda.com/api/products/{code}/components?version=6.4.19.5"
    return land_pattern(json.loads(get(url))["result"], code)


def write_lands(lands):
    # One line per package for local diffs. Same pad columns as the hand PCB.
    lines = [f'  "{k}": {json.dumps(v)}' for k, v in sorted(lands.items())]
    PADS.write_text("{\n" + ",\n".join(lines) + "\n}\n")


def parse_part(record, page):
    from html import unescape
    code = record["componentCode"]
    details = dict(re.findall(r"<dt[^>]*>([^<]*)</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S))
    def field(label):
        return unescape(re.sub("<[^>]*>", "", details[label])).strip()
    def flag(label):
        # These fields are absent on the product search API. Fail closed if
        # the matching product page stops returning explicit boolean values.
        flags = set(re.findall(f'"{label}":(true|false)', page.replace(r'\"', '"')))
        if len(flags) != 1:
            raise ValueError(f"{code}: missing or ambiguous {label}")
        return flags.pop() == "true"

    if field("JLCPCB Part #") != code or field("MFR.Part #") != record["componentModelEn"]:
        raise ValueError(f"{code}: part page disagrees with search results")
    tier = {"expand": "Extended", "base": "Basic"}[record["componentLibraryType"]]
    if record["preferredComponentFlag"]:
        tier = "Preferred"
    return dict(mpn=record["componentModelEn"], brand=record["componentBrandEn"],
                package=field("Package"), tier=tier, process=field("Assembly Type"),
                service=field("PCBA Type"), productType=record["componentProductType"],
                xray=flag("xrayFlag"), audit=flag("needAuditFlag"),
                stock=record["stockCount"], minimum=record["leastPatchNumber"],
                loss=record["lossNumber"],
                usd=[[p["startNumber"], p["productPrice"]] for p in record["componentPrices"]],
                url="https://jlcpcb.com/partdetail/" + record["urlSuffix"])


def jlc(code):
    matches = json.loads(get(API, {"keyword": code, "currentPage": 1, "pageSize": 20}))
    records = matches["data"]["componentPageInfo"]["list"]
    exact = [r for r in records if r["componentCode"] == code]
    if len(exact) != 1:
        raise ValueError(f"JLCPCB did not return one exact match for {code}")
    item = exact[0]
    return parse_part(item, get("https://jlcpcb.com/partdetail/" + item["urlSuffix"]))


def read_bom():
    codes, refs = {}, set()
    with BOM.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code = row["LCSC Part #"].strip()
            names = [s.strip() for s in row["Designator"].split(",")]
            if not re.fullmatch("C[0-9]+", code) or code in codes:
                raise ValueError(f"{code}: invalid code or multiple rows")
            for name in names:
                if not re.fullmatch("[A-Za-z]+[0-9]+", name) or name in refs:
                    raise ValueError(f"{name}: invalid or duplicate reference")
                refs.add(name)
            codes[code] = dict(mpn=row["Comment"].strip(), footprint=row["Footprint"], refs=names)
    if not codes:
        raise ValueError("BOM is empty")
    return codes


def write_catalog(rows):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = [f'    "{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in sorted(rows.items())]
    PARTS.write_text('{\n  "as_of": "' + stamp + '",\n  "parts": {\n' + ",\n".join(lines) + "\n  }\n}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pads", action="store_true", help="also refresh EasyEDA pad coordinates")
    args = parser.parse_args()
    bom = read_bom()
    with ThreadPoolExecutor(3) as pool:
        rows = dict(zip(bom, pool.map(jlc, bom)))
        for number, data in rows.items():
            if data["mpn"] != bom[number]["mpn"]:
                raise ValueError(f"{number}: MPN has changed")
        if args.pads:
            write_lands(dict(zip(bom, pool.map(easyeda, bom))))
        write_catalog(rows)
    print(f"Updated {len(rows)} catalogue entries. Review changes and rerun check.py.")
