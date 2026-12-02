#!/usr/bin/env python3
"""Regenerate the JLCPCB Economic-PCBA (PT=0) production files for fsr_usb_stm32g431 with kicad-cli (KiCad 10).

    python3 scripts/make_production.py          (from anywhere)

Outputs in hardware/production/:
  fsr_usb_stm32g431_jlcpcb_gerbers.zip  gerbers + Excellon drill files (upload this as the PCB)
  bom_jlcpcb.csv                        Comment, Designator, Footprint, LCSC Part # (DNP parts excluded)
  cpl_jlcpcb.csv                        Designator, Mid X, Mid Y, Layer, Rotation (mm units, JLC rotation convention)
  jlc_rotation_table.csv                the per-footprint rotation offsets verified by scripts/generator/jlc_rot.py
  drc_report.txt, erc_report.txt        DRC (0 violations / 0 unconnected / 0 parity) and ERC (0 errors / 0 warnings)
  fsr_usb_stm32g431_schematic.pdf       schematic for reading/review
  fsr_usb_stm32g431.step                assembled board with all 3D models (for saddle mechanical verification)
"""
import csv, os, re, subprocess, sys, zipfile

HW = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NAME = "fsr_usb_stm32g431"
PCB = os.path.join(HW, NAME + ".kicad_pcb")
SCH = os.path.join(HW, NAME + ".kicad_sch")
OUT = os.path.join(HW, "production")
GERB = os.path.join(OUT, "gerbers")

# JLCPCB rotation offsets (JLC rotation = KiCad rotation + offset, mod 360), verified by
# scripts/generator/jlc_rot.py (< 0.10 mm max pad error across all 23 BOM parts vs live EasyEDA footprints).
ROT_OFFSET = {
    "SOT-23-3": 180,                        # XC6206P332MR-G (JLC SOT-23-3_..._BR)
    "SOT-23-6": 270,                        # SRV05-4 (JLC SOT-23-6_..._BL-1, pins in rows)
    "LQFP-48_7x7mm_P0.5mm": 270,            # STM32G431CBT6 (JLC LQFP-48_L7.0-W7.0-P0.50-LS9.0-BL, pin 1 bottom-left)
}
REASON = {
    "SOT-23-3": "JLC pin 1 bottom-right -> 180",
    "SOT-23-6": "JLC pins in horizontal rows, pin 1 bottom-left -> 270",
    "LQFP-48_7x7mm_P0.5mm": "JLC pin 1 bottom-left vs KiCad top-left -> 270",
}


def run(cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "assert" not in l)
    if check and r.returncode != 0:
        print(out)
        sys.exit("command failed: " + " ".join(cmd))
    return out


def strip_paths(text):
    text = text.replace(HW + "/", "")
    text = re.sub(r"/home/[^/\s]+/[^\s'\"]*/(fsr_usb_stm32g431[^\s'\"]*)", r"\1", text)
    return text


def main():
    os.makedirs(GERB, exist_ok=True)
    # 0) ERC (--severity-all, 0 errors, 0 warnings)
    erc = os.path.join(OUT, "erc_report.txt")
    run(["kicad-cli", "sch", "erc", "--severity-all", "-o", erc, SCH], check=False)
    if "** ERC messages: 0  Errors 0  Warnings 0" not in open(erc).read():
        sys.exit("ERC not clean, see " + erc)
    # 1) DRC with zone refill + schematic parity + all track errors (board saved with filled zones)
    rep = os.path.join(OUT, "drc_report.txt")
    run(["kicad-cli", "pcb", "drc", "--refill-zones", "--save-board", "--schematic-parity",
         "--all-track-errors", "--severity-all", "-o", rep, PCB], check=False)
    txt = open(rep).read()
    if "** Found 0 DRC violations **" not in txt or "** Found 0 unconnected pads **" not in txt:
        sys.exit("DRC not clean, see " + rep)
    for f in (erc, rep):                    # strip absolute paths & timestamps for reproducible, PII-free reports
        lines = [l for l in open(f).read().splitlines() if not l.startswith("** Created on")
                 and not l.startswith("ERC report (")]
        open(f, "w").write("\n".join(strip_paths(l) for l in lines) + "\n")
    # 2) Gerbers + Excellon drill (origin = rear-left board corner, matching CPL)
    for f in os.listdir(GERB):
        os.remove(os.path.join(GERB, f))
    run(["kicad-cli", "pcb", "export", "gerbers", "-o", GERB + "/",
         "--layers", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
         "--subtract-soldermask", "--no-x2", "--use-drill-file-origin", PCB])
    run(["kicad-cli", "pcb", "export", "drill", "-o", GERB + "/", "--format", "excellon",
         "--drill-origin", "plot", "--excellon-units", "mm", "--excellon-zeros-format", "decimal",
         "--excellon-oval-format", "alternate", "--excellon-separate-th", "--generate-map",
         "--map-format", "gerberx2", PCB])
    # Fixed timestamps & strip any local path leaks for deterministic gerbers
    for f in os.listdir(GERB):
        fp = os.path.join(GERB, f)
        s = open(fp, encoding="latin-1").read()
        s = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}([+-]\d{2}:\d{2})?", "2026-12-01T00:00:00+00:00", s)
        s = re.sub(r"date \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "date 2026-12-01 00:00:00", s)
        s = strip_paths(s)
        open(fp, "w", encoding="latin-1").write(s)
    zpath = os.path.join(OUT, NAME + "_jlcpcb_gerbers.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(GERB)):
            zi = zipfile.ZipInfo(f, date_time=(2026, 12, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(os.path.join(GERB, f), "rb").read())
    print("wrote", zpath)
    pdf = os.path.join(OUT, NAME + "_schematic.pdf")
    run(["kicad-cli", "sch", "export", "pdf", "-o", pdf, SCH])
    b = open(pdf, "rb").read()              # same-length date replacement preserves PDF xref offsets
    b = re.sub(rb"\(D:\d{4}:\d{2}:\d{2}:\d{2}:\d{2}:\d{2}\)", b"(D:2026:12:01:00:00:00)", b)
    open(pdf, "wb").write(b)
    # 3) BOM from the schematic (DNP & exclude_from_bom automatically excluded)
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
    merged = {}                             # one JLC feeder per part: merge lines with same footprint + LCSC
    for c, d, fp, l in bom:
        if (fp, l) in merged:
            m0 = merged[(fp, l)]
            m0[1] += "," + d
            if m0[0] != c:
                m0[0] = c.split(" ")[-1] if " " in c else c
        else:
            merged[(fp, l)] = [c, d, fp, l]

    def refkey(r):
        return (r.rstrip("0123456789"), int("".join(ch for ch in r if ch.isdigit()) or 0))
    bom = [[c, ",".join(sorted(d.split(","), key=refkey)), fp, l] for c, d, fp, l in merged.values()]
    bom.sort(key=lambda b: refkey(b[1].split(",")[0]))
    with open(os.path.join(OUT, "bom_jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        w.writerows(bom)
    refs = {x for b in bom for x in b[1].split(",")}
    # 4) CPL from the board (front side only; every assembled part is on top, DNP excluded)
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
    cpl.sort(key=lambda c: refkey(c[0]))
    with open(os.path.join(OUT, "cpl_jlcpcb.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        w.writerows(cpl)
    with open(os.path.join(OUT, "jlc_rotation_table.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["KiCad footprint", "offset_deg", "note"])
        for k in sorted(used):
            w.writerow([k, used[k], REASON.get(k, "same orientation as the JLC library footprint")])
    print("BOM lines: %d, placed parts: %d" % (len(bom), len(cpl)))
    # 5) STEP of the assembled board (with every 3D component model, DNP excluded)
    step = os.path.join(OUT, NAME + ".step")
    run(["kicad-cli", "pcb", "export", "step", "--force", "--subst-models", "--drill-origin", "--no-dnp",
         "-o", step, PCB], check=False)
    if not os.path.exists(step) or os.path.getsize(step) < 50000:
        sys.exit("STEP export failed")
    txt = open(step, encoding="latin-1").read()
    txt = re.sub(r"FILE_NAME\('[^']*','[^']*'", "FILE_NAME('%s.step','2026-12-01T00:00:00'" % NAME, txt, count=1)
    txt = strip_paths(txt)
    open(step, "w", encoding="latin-1").write(txt)
    print("wrote", step)


if __name__ == "__main__":
    main()
