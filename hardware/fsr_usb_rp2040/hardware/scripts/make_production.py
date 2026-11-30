#!/usr/bin/env python3
"""Regenerate the JLCPCB production files for fsr_usb_rp2040 with kicad-cli (KiCad 10) only.

    python3 scripts/make_production.py          (run from the hardware/ directory or anywhere)

Outputs in hardware/production/:
  fsr_usb_rp2040_jlcpcb_gerbers.zip  gerbers + Excellon drill files (upload this as the PCB)
  bom_jlcpcb.csv                     Comment, Designator, Footprint, LCSC Part #
  cpl_jlcpcb.csv                     Designator, Mid X, Mid Y, Layer, Rotation (JLC rotation convention)
  jlc_rotation_table.csv             the per-footprint rotation offsets that were applied
  drc_report.txt                     DRC result (must say 0 errors / 0 unconnected)
  fsr_usb_rp2040_schematic.pdf       schematic for reading/review
"""
import csv, io, os, shutil, subprocess, sys, zipfile

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PCB = os.path.join(HW, "fsr_usb_rp2040.kicad_pcb")
SCH = os.path.join(HW, "fsr_usb_rp2040.kicad_sch")
OUT = os.path.join(HW, "production")
GERB = os.path.join(OUT, "gerbers")

# JLCPCB rotation offsets (JLC rotation = KiCad rotation + offset, mod 360).
# Derived by matching every pad of each KiCad footprint against the EasyEDA/JLC library footprint of
# the exact LCSC part (rotate EasyEDA footprint by the offset -> pads coincide within <= 0.1 mm, same
# origin). The LED match uses pin function (KiCad pad 1 = K, JLC/KT-0603R pin 2 = K per datasheet).
ROT_OFFSET = {
    "SOT-23-3": 180,                    # XC6206P332MR-G  (EasyEDA SOT-23-3_..._BR)
    "SOT-23-6": 270,                    # SRV05-4         (EasyEDA SOT-23-6_..._BL-1, pins in rows)
    "SOIC-8_5.3x5.3mm_P1.27mm": 270,    # W25Q128JVSIQ    (EasyEDA SOIC-8_..._BL)
    # 0 deg: R/C 0402/0603/0805, LED_0603 (by function), Crystal 3225 (..._BL), RP2040 LQFN-56,
    #        TS-1187A switch, USB-C (footprint built on the EasyEDA origin/orientation)
}
REASON = {
    "SOT-23-3": "EasyEDA pin 1 bottom-right -> 180",
    "SOT-23-6": "EasyEDA pins in horizontal rows, pin 1 bottom-left -> 270",
    "SOIC-8_5.3x5.3mm_P1.27mm": "EasyEDA pins in horizontal rows, pin 1 bottom-left -> 270",
}

def run(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "assert" not in l)
    if check and r.returncode != 0:
        print(out); sys.exit("command failed: " + " ".join(cmd))
    return out

def main():
    os.makedirs(GERB, exist_ok=True)
    # 1) DRC with zone refill (board is saved with filled zones)
    rep = os.path.join(OUT, "drc_report.txt")
    print(run(["kicad-cli", "pcb", "drc", "--refill-zones", "--save-board", "--schematic-parity",
               "--severity-all", "-o", rep, PCB], check=False))
    txt = open(rep).read()
    if "** Found 0 DRC violations **" not in txt or "** Found 0 unconnected pads **" not in txt:
        sys.exit("DRC not clean, see " + rep)
    # 2) Gerbers + drill (origin = bottom-left board corner, same as the CPL)
    for f in os.listdir(GERB):
        os.remove(os.path.join(GERB, f))
    run(["kicad-cli", "pcb", "export", "gerbers", "-o", GERB + "/",
         "--layers", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
         "--subtract-soldermask", "--no-x2", "--use-drill-file-origin", PCB])
    run(["kicad-cli", "pcb", "export", "drill", "-o", GERB + "/", "--format", "excellon",
         "--drill-origin", "plot", "--excellon-units", "mm", "--excellon-zeros-format", "decimal",
         "--excellon-oval-format", "alternate", "--excellon-separate-th", "--generate-map",
         "--map-format", "gerberx2", PCB])
    zpath = os.path.join(OUT, "fsr_usb_rp2040_jlcpcb_gerbers.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(GERB)):
            z.write(os.path.join(GERB, f), f)
    print("wrote", zpath)
    run(["kicad-cli", "sch", "export", "pdf", "-o", os.path.join(OUT, "fsr_usb_rp2040_schematic.pdf"), SCH])
    # 3) BOM from the schematic
    tmp = os.path.join(OUT, "_bom_raw.csv")
    run(["kicad-cli", "sch", "export", "bom", "-o", tmp, "--fields",
         "Value,Reference,Footprint,LCSC,MPN,${QUANTITY},${EXCLUDE_FROM_BOM},${DNP}",
         "--labels", "Value,Refs,Footprint,LCSC,MPN,Qty,ExclBOM,DNP",
         "--group-by", "Value,Footprint,LCSC", "--ref-range-delimiter", "", SCH])
    rows = list(csv.DictReader(open(tmp)))
    os.remove(tmp)
    bom = []
    for r in rows:
        if not r["LCSC"] or r["ExclBOM"].strip() or r["DNP"].strip():
            continue
        fp = r["Footprint"].split(":")[-1]
        val, mpn = r["Value"].strip(), r["MPN"].strip()
        if not mpn or mpn in val:
            comment = val
        elif val in mpn and len(val) > 4:
            comment = mpn
        else:
            comment = "%s %s" % (val, mpn)
        bom.append([comment, r["Refs"].replace(" ", ""), fp, r["LCSC"]])
    # merge lines that use the same JLC part (e.g. both LEDs, both buttons): one feeder, one BOM line
    merged = {}
    for c, d, fp, l in bom:
        if (fp, l) in merged:
            m0 = merged[(fp, l)]
            m0[1] += "," + d
            if m0[0] != c:
                m0[0] = c.split(" ")[-1] if " " in c else c   # differing values -> keep the part number
        else:
            merged[(fp, l)] = [c, d, fp, l]
    def refkey(r):
        return (r.rstrip("0123456789"), int("".join(ch for ch in r if ch.isdigit()) or 0))
    bom = []
    for c, d, fp, l in merged.values():
        bom.append([c, ",".join(sorted(d.split(","), key=refkey)), fp, l])
    bom.sort(key=lambda b: refkey(b[1].split(",")[0]))
    with open(os.path.join(OUT, "bom_jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"]); w.writerows(bom)
    refs = {x for b in bom for x in b[1].split(",")}
    # 4) CPL from the board (front side only; all assembled parts are on top)
    tmp = os.path.join(OUT, "_pos.csv")
    run(["kicad-cli", "pcb", "export", "pos", "-o", tmp, "--format", "csv", "--units", "mm", "--side", "front",
         "--use-drill-file-origin", PCB])
    pos = list(csv.DictReader(open(tmp)))
    os.remove(tmp)
    cpl, used = [], {}
    for p in pos:
        if p["Ref"] not in refs:
            continue
        off = ROT_OFFSET.get(p["Package"], 0)
        used[p["Package"]] = off
        rot = (float(p["Rot"]) + off) % 360
        cpl.append([p["Ref"], "%.4fmm" % float(p["PosX"]), "%.4fmm" % float(p["PosY"]), "Top", "%g" % rot])
    missing = refs - {c[0] for c in cpl}
    if missing:
        sys.exit("parts in BOM but not in CPL: %s" % sorted(missing))
    cpl.sort(key=lambda c: (c[0].rstrip("0123456789"), int("".join(ch for ch in c[0] if ch.isdigit()) or 0)))
    with open(os.path.join(OUT, "cpl_jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]); w.writerows(cpl)
    with open(os.path.join(OUT, "jlc_rotation_table.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["KiCad footprint", "offset_deg", "note"])
        for k in sorted(used):
            w.writerow([k, used[k], REASON.get(k, "same orientation as the JLC/EasyEDA footprint")])
    print("BOM lines: %d, placed parts: %d" % (len(bom), len(cpl)))

if __name__ == "__main__":
    main()
