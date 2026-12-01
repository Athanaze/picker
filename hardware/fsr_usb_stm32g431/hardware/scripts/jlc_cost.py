#!/usr/bin/env python3
"""Live JLCPCB Economic-PCBA (PT=0) cost & stock audit for fsr_usb_stm32g431 (Rev-B).

    python3 scripts/jlc_cost.py [boards ...]          default: 2 5

Checks every LCSC part in hardware/production/bom_jlcpcb.csv against JLCPCB's live SMT catalog API:
  - Verifies Economic-PCBA eligibility (componentProductType == 0, xrayFlag == False, stock > 0)
  - Computes exact 2-board & 5-board order totals (USD & CHF @ 0.85 and 0.88)
  - Also quotes the exact footprint drop-in budget IMU alternative (LSM6DSVQTR C17496470 vs LSM6DSVETR C41785564).
"""
import csv, json, os, re, subprocess, sys, time

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
FEE = dict(pcb=2.00, setup=8.18, stencil=1.53, extended=3.07, joint=0.0016, confirm=0.45,
           prereflow=0.016, hand_order=3.58, hand_joint=0.0164, ship_est=10.00)


def part(code):
    body = json.dumps({"keyword": code, "currentPage": 1, "pageSize": 5})
    for _ in range(3):
        r = subprocess.run(["curl", "-s", "-m", "40", "-X", "POST", API, "-H", "Content-Type: application/json",
                            "-H", "User-Agent: Mozilla/5.0", "--data", body], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip().startswith("{"):
            for c in json.loads(r.stdout)["data"]["componentPageInfo"]["list"] or []:
                if c["componentCode"] == code:
                    return c
        time.sleep(1.0)
    raise SystemExit("not found: " + code)


def price_at(c, q):
    p = None
    for t in sorted(c["componentPrices"], key=lambda t: t["startNumber"]):
        if q >= t["startNumber"] or p is None:
            p = t["productPrice"]
    return p


def pads(fp):
    path = os.path.join(HW, "lib", "fsr_usb_stm32g431.pretty", fp + ".kicad_mod")
    seen = {}
    for kind, x, y in re.findall(r'\(pad "[^"]*" (\w+) \w+\s+\(at ([-\d.]+) ([-\d.]+)', open(path).read()):
        if kind != "np_thru_hole":
            seen[(float(x), float(y))] = kind
    return len(seen), sum(1 for k in seen.values() if k == "thru_hole")


def quote(info, b):
    ext = sum(1 for i in info if i["kind"] == "Extended")
    joints = sum(i["n"] * i["joints"] for i in info)
    tht = sum(i["n"] * i["tht"] for i in info)
    comp = 0.0
    for i in info:
        c = i["c"]
        buy = max(i["n"] * b, c.get("leastPatchNumber") or 0) + (c.get("lossNumber") or 0)
        comp += round(buy * price_at(c, buy), 2)
    lines = [
        ("PCB, 5 pcs, 2 layers (28x34mm)", FEE["pcb"]),
        ("Economic PCBA setup", FEE["setup"]),
        ("Stencil", FEE["stencil"]),
        ("Extended parts: %d x $3.07" % ext, ext * FEE["extended"]),
        ("Components (incl. attrition)", comp),
        ("Joints: %d x %d x $0.0016" % (joints, b), round(joints * b * FEE["joint"], 2)),
    ]
    tot = sum(round(v, 2) for _, v in lines)
    return lines, tot, tot + FEE["confirm"], tht


def main():
    boards = [int(a) for a in sys.argv[1:]] or [2, 5]
    rows = list(csv.DictReader(open(os.path.join(HW, "production", "bom_jlcpcb.csv"))))
    info = []
    for r in rows:
        c = part(r["LCSC Part #"])
        time.sleep(0.4)
        n = len(r["Designator"].split(","))
        kind = "Preferred" if c.get("preferredComponentFlag") else {"base": "Basic", "expand": "Extended"}.get(
            c["componentLibraryType"], c["componentLibraryType"])
        j, tht = pads(r["Footprint"])
        pt = c["componentProductType"]
        xr = bool(c.get("xrayFlag"))
        info.append(dict(code=r["LCSC Part #"], refs=r["Designator"], n=n, c=c, kind=kind,
                         joints=j, tht=tht, pt=pt, xray=xr))
    print("%-10s %-24s %-9s %4s %5s %8s  %-6s %s" % ("LCSC", "part", "type", "PT", "Xray", "stock", "joints", "price tiers"))
    for i in info:
        c = i["c"]
        print("%-10s %-24s %-9s %4s %5s %8d  %3dx%-2d %s" % (
            i["code"], c["componentModelEn"][:24], i["kind"], i["pt"], str(i["xray"]), c["stockCount"],
            i["n"], i["joints"], [(t["startNumber"], t["productPrice"]) for t in c["componentPrices"]][:3]))
        assert i["pt"] == 0, f"NOT Economic PCBA (componentProductType={i['pt']}): {i['code']}"
        assert not i["xray"], f"X-ray required: {i['code']}"
        assert c["stockCount"] > 0, f"Out of stock: {i['code']}"

    ext = sum(1 for i in info if i["kind"] == "Extended")
    joints = sum(i["n"] * i["joints"] for i in info)
    tht = sum(i["n"] * i["tht"] for i in info)
    print("\n100% Economic PCBA verified (all componentProductType=0, xray=False, in stock).")
    print("Extended types: %d, placements/board: %d, joints/board: %d (THT pin-in-paste: %d)"
          % (ext, sum(i["n"] for i in info), joints, tht))

    for b in boards:
        lines, tot, tot_chk, _ = quote(info, b)
        land = tot_chk + FEE["ship_est"]
        print("\n=== Primary (LSM6DSVETR C41785564) — %d boards ===" % b)
        for k, v in lines:
            print("  %-34s $%6.2f" % (k, v))
        print("  %-34s $%6.2f  (+ $0.45 confirm = $%.2f)" % ("JLC order subtotal", tot, tot_chk))
        print("  %-34s $%6.2f  = %.2f CHF (@0.85) / %.2f CHF (@0.88) [Swiss VAT cliff: 61.73 CHF]" % (
            "Landed (+ $10.00 shipping est.)", land, land * 0.85, land * 0.88))

    # Drop-in budget IMU alternative (LSM6DSVQTR C17496470, exact same ST LGA-14L footprint!)
    alt_c = part("C17496470")
    assert alt_c["componentProductType"] == 0, f"Alt IMU NOT Economic PCBA (PT={alt_c['componentProductType']})"
    assert not bool(alt_c.get("xrayFlag")), "Alt IMU requires X-ray"
    alt_info = [dict(i, code="C17496470", c=alt_c) if i["code"] == "C41785564" else i for i in info]
    print("\n=== Drop-in Budget Alt (LSM6DSVQTR C17496470, PT=%s, stk=%d, exact LGA-14L footprint) ===" % (
        alt_c["componentProductType"], alt_c["stockCount"]))
    for b in boards:
        _, tot, tot_chk, _ = quote(alt_info, b)
        land = tot_chk + FEE["ship_est"]
        print("  %d boards: JLC $%.2f (+ confirm $%.2f) -> landed (+ $10 ship) $%.2f = %.2f CHF (@0.85) / %.2f CHF (@0.88)" % (
            b, tot, tot_chk, land, land * 0.85, land * 0.88))


if __name__ == "__main__":
    main()
