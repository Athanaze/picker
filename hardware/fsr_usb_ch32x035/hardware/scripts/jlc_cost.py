#!/usr/bin/env python3
"""Cost of one JLCPCB order (PCB + Economic PCBA) of this board, from JLC's live parts API.

    python3 scripts/jlc_cost.py [boards ...]          default: 2 5

Fee model (JLCPCB "PCB Assembly Cost" page, updated Oct 22, 2026; same model as docs/ch32x035_evaluation.md 5.2):
  PCB 5 pcs 2 layers green HASL $2.00, Economic setup $8.18, stencil $1.53, $3.07 per Extended part type
  (Basic and Preferred parts pay none), $0.0016 per solder joint, no X-ray (all packages leaded),
  optional "confirm parts placement" $0.45.
  The same page lists "Pre-reflow Soldering $0.016/joint" and "Hand-soldering Labor $3.58 per order" (+ "Manual
  Assembly $0.0164/joint"). The USB-C's 4 through-hole shell legs are soldered in the reflow (pin-in-paste, order
  remark); JLC may bill them as pre-reflow joints, printed as a separate "possible" line, or, if it hand-solders
  them, $3.58 + 4 x boards x $0.0164 (mentioned, not added).
Parts: JLC buys max(boards x qty, its minimum) + its attrition (spares), at the price tier of that quantity.
Reads bom_jlcpcb.csv; joints per part = the footprint's soldered pads, pads stacked at the same position counted
once (the USB-C has 4 such pairs, e.g. A1/B12), the USB-C's 4 shell legs included.
"""
import csv, json, os, re, subprocess, sys, time

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
FEE = dict(pcb=2.00, setup=8.18, stencil=1.53, extended=3.07, joint=0.0016, confirm=0.45,
           prereflow=0.016, hand_order=3.58, hand_joint=0.0164)


def part(code):
    body = json.dumps({"keyword": code, "currentPage": 1, "pageSize": 5})
    r = subprocess.run(["curl", "-s", "-m", "40", "-X", "POST", API, "-H", "Content-Type: application/json",
                        "-H", "User-Agent: Mozilla/5.0", "--data", body], capture_output=True, text=True, check=True)
    for c in json.loads(r.stdout)["data"]["componentPageInfo"]["list"] or []:
        if c["componentCode"] == code:
            return c
    raise SystemExit("not found: " + code)


def price_at(c, q):
    p = None
    for t in sorted(c["componentPrices"], key=lambda t: t["startNumber"]):
        if q >= t["startNumber"] or p is None:
            p = t["productPrice"]
    return p


def pads(fp):
    """(joints, through-hole joints) of a footprint: soldered pads, one per position (stacked pads count once)"""
    path = os.path.join(HW, "lib", "fsr_usb_ch32x035.pretty", fp + ".kicad_mod")
    seen = {}
    for kind, x, y in re.findall(r'\(pad "[^"]*" (\w+) \w+\s+\(at ([-\d.]+) ([-\d.]+)', open(path).read()):
        if kind != "np_thru_hole":
            seen[(float(x), float(y))] = kind
    return len(seen), sum(1 for k in seen.values() if k == "thru_hole")


def main():
    boards = [int(a) for a in sys.argv[1:]] or [2, 5]
    rows = list(csv.DictReader(open(os.path.join(HW, "production", "bom_jlcpcb.csv"))))
    info = []
    for r in rows:
        c = part(r["LCSC Part #"]); time.sleep(0.5)
        n = len(r["Designator"].split(","))
        kind = "Preferred" if c.get("preferredComponentFlag") else {"base": "Basic", "expand": "Extended"}.get(
            c["componentLibraryType"], c["componentLibraryType"])
        j, tht = pads(r["Footprint"])
        info.append(dict(code=r["LCSC Part #"], refs=r["Designator"], n=n, c=c, kind=kind, joints=j, tht=tht))
    print("%-10s %-24s %-9s %8s  %-6s %s" % ("LCSC", "part", "type", "stock", "joints", "price tiers"))
    for i in info:
        c = i["c"]
        print("%-10s %-24s %-9s %8d  %3dx%-2d %s" % (i["code"], c["componentModelEn"][:24], i["kind"], c["stockCount"],
              i["n"], i["joints"], [(t["startNumber"], t["productPrice"]) for t in c["componentPrices"]][:3]))
    ext = sum(1 for i in info if i["kind"] == "Extended")
    joints = sum(i["n"] * i["joints"] for i in info)
    tht = sum(i["n"] * i["tht"] for i in info)
    print("\nExtended types: %d, placements/board: %d, joints/board: %d (of them through-hole, pin-in-paste: %d)"
          % (ext, sum(i["n"] for i in info), joints, tht))
    for b in boards:
        comp = 0.0
        for i in info:
            c = i["c"]
            buy = max(i["n"] * b, c.get("leastPatchNumber") or 0) + (c.get("lossNumber") or 0)
            comp += round(buy * price_at(c, buy), 2)
        lines = [("PCB, 5 pcs, 2 layers", FEE["pcb"]), ("Economic PCBA setup", FEE["setup"]), ("Stencil", FEE["stencil"]),
                 ("Extended parts: %d x $3.07" % ext, ext * FEE["extended"]), ("Components", comp),
                 ("Joints: %d x %d x $0.0016" % (joints, b), round(joints * b * FEE["joint"], 2))]
        tot = sum(round(v, 2) for _, v in lines)
        print("\n%d boards:" % b)
        for k, v in lines:
            print("  %-32s %7.2f" % (k, v))
        print("  %-32s %7.2f   (+ placement check %.2f = %.2f, per board %.2f)" % (
            "total", tot, FEE["confirm"], tot + FEE["confirm"], (tot + FEE["confirm"]) / b))
        if tht:
            print("  possible extra for the %d through-hole joints: pre-reflow %d x %d x $%.3f = %.2f, or if JLC "
                  "hand-solders them %.2f + %d x %d x $%.4f = %.2f" % (
                      tht, tht, b, FEE["prereflow"], tht * b * FEE["prereflow"], FEE["hand_order"], tht, b,
                      FEE["hand_joint"], FEE["hand_order"] + tht * b * FEE["hand_joint"]))


if __name__ == "__main__":
    main()
