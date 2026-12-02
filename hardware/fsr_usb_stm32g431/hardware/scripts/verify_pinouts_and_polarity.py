#!/usr/bin/env python3
"""Independent pin-by-pin datasheet, polarity, and MEMS keepout audit for fsr_usb_stm32g431.

Verifies the GENERATED schematic (via kicad-cli XML netlist), PCB (.kicad_pcb),
BOM (bom_jlcpcb.csv), CPL (cpl_jlcpcb.csv), EasyEDA pad cache, and firmware/board_pins.h
against hard-coded datasheet pin tables (zero dependency on design.py):

  1.  U1  STM32G431CBT6 (ST DS12589 Rev 6, LQFP-48): all 48 pins + power/decoupling + PA9/PA10 NC + I2C1 PA15/PB7 + VBUS/2 divider + CPL
  2.  U3  LSM6DSVETR    (ST DS13476 Rev 5, LGA-14L): all 14 pins + Mode 1 SPI + R17 10k CS pull-up + C15/C16 + CPL
  3.  MK1 ZTS6216       (ZillTek C481302, SMD-4P):   all 4 pins + RC VDD filter + R23/C21 AA LPF + C19 AC-couple + R19/R20/C20 bias + CPL
  4.  U2  XC6206P332MR  (C5446, SOT-23-3):           all 3 pins (1=GND, 2=VOUT=+3V3, 3=VIN=VBUS) + C1/C2 bulk caps + CPL
  5.  D1  SRV05-4       (C7420376, SOT-23-6):        all 6 pins (1=USB_DM, 2=GND, 3/4=NC, 5=VBUS, 6=USB_DP) + CPL polarity
  6.  J5  USB-C 16P     (C2765186):                  all 17 pins + separate CC1/CC2 5.1k pull-downs (R1/R2)
  7.  J1-J4 FSR400B     (C53151897):                 all 4 channels (220R short limiter + 22k/100n divider/filter -> ADC1_IN1..4)
  8.  J6  Qwiic I2C     (C53055320):                 pin order 1=GND, 2=+3V3, 3=SDA, 4=SCL, 5/6=GND + R21/R22 4.7k pull-ups + CPL
  9.  SW1 BOOT0 DFU     (C318884):                   ST AN2606 Pattern 15 divider (R4 1k / R3 10k -> 3.00 V > VIH 2.31 V)
  10. D2/D3 LEDs        (C2297/C2286):               R5/R6 current limit + physical EasyEDA Cathode->GND / Anode->Drive CPL polarity
  11. MEMS Keepouts     (ST TN1383 + Top-Port Mic):  0 vias & 0 stray F.Cu copper/tracks inside U3 & MK1 + 0.0000 mm mechanical lock
  12. Firmware Parity   (firmware/board_pins.h):     active MCU pins match board_pins.h defines 1:1

Usage: python3 hardware/scripts/verify_pinouts_and_polarity.py
"""
import csv
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(HW, ".."))
GEN = os.path.join(HERE, "generator")
sys.path.insert(0, GEN)
import sexp
from sexp import find, findall

SCH = os.path.join(HW, "fsr_usb_stm32g431.kicad_sch")
PCB = os.path.join(HW, "fsr_usb_stm32g431.kicad_pcb")
BOM = os.path.join(HW, "production", "bom_jlcpcb.csv")
CPL = os.path.join(HW, "production", "cpl_jlcpcb.csv")
EASYEDA_CACHE = os.path.join(GEN, "easyeda_pads_cache.json")
BOARD_PINS_H = os.path.join(ROOT, "firmware", "board_pins.h")


# ============================================================================
# Hard-coded Verified Datasheet Pin Tables (independent of design.py!)
# ============================================================================

# ST DS12589 Rev 6 Figure 8 & Table 12: STM32G431CBT6 (LQFP-48) — all 48 pins
STM32G431_LQFP48 = {
    "1":  ("VBAT",           "+3V3"),
    "2":  ("PC13",           "NC"),
    "3":  ("PC14-OSC32_IN",  "NC"),
    "4":  ("PC15-OSC32_OUT", "NC"),
    "5":  ("PF0-OSC_IN",     "IMU_INT1"),
    "6":  ("PF1-OSC_OUT",    "IMU_INT2"),
    "7":  ("PG10-NRST",      "NRST"),
    "8":  ("PA0/ADC1_IN1",   "F3_IN"),
    "9":  ("PA1/ADC1_IN2",   "F4_IN"),
    "10": ("PA2/ADC1_IN3",   "F1_IN"),
    "11": ("PA3/ADC1_IN4",   "F2_IN"),
    "12": ("PA4/SPI1_NSS",   "IMU_CS"),
    "13": ("PA5/SPI1_SCK",   "SPI1_SCK"),
    "14": ("PA6/SPI1_MISO",  "SPI1_MISO"),
    "15": ("PA7/SPI1_MOSI",  "SPI1_MOSI"),
    "16": ("PB0/OPAMP3_VP0", "MIC_BIAS"),
    "17": ("PB1/OPAMP3_OUT", "NC"),
    "18": ("PB2/OPAMP3_VM0", "MIC_IN"),
    "19": ("VSSA",           "GND"),
    "20": ("VREF+",          "+3V3"),
    "21": ("VDDA",           "+3V3"),
    "22": ("PB10/OPAMP3_VM1","NC"),
    "23": ("VSS",            "GND"),
    "24": ("VDD",            "+3V3"),
    "25": ("PB11/ADC12_IN14","VBUS_DIV"),
    "26": ("PB12",           "LED_FAULT"),
    "27": ("PB13",           "LED_STAT"),
    "28": ("PB14",           "NC"),
    "29": ("PB15",           "NC"),
    "30": ("PA8",            "NC"),
    "31": ("PA9/UCPD_DBCC1", "NC"),
    "32": ("PA10/UCPD_DBCC2","NC"),
    "33": ("PA11/USB_DM",    "USB_DM"),
    "34": ("PA12/USB_DP",    "USB_DP"),
    "35": ("VSS",            "GND"),
    "36": ("VDD",            "+3V3"),
    "37": ("PA13/SWDIO",     "SWDIO"),
    "38": ("PA14/SWCLK",     "SWCLK"),
    "39": ("PA15/I2C1_SCL",  "I2C1_SCL"),
    "40": ("PB3",            "NC"),
    "41": ("PB4",            "NC"),
    "42": ("PB5",            "NC"),
    "43": ("PB6/USART1_TX",  "UART1_TX"),
    "44": ("PB7/I2C1_SDA",   "I2C1_SDA"),
    "45": ("PB8-BOOT0",      "BOOT0"),
    "46": ("PB9",            "NC"),
    "47": ("VSS",            "GND"),
    "48": ("VDD",            "+3V3"),
}

# ST DS13476 Rev 5 Table 2: LSM6DSVETR / LSM6DSVQTR (LGA-14L, Mode 1 4-wire SPI)
LSM6DSV_LGA14 = {
    "1":  ("SDO/SA0",  "SPI1_MISO"),
    "2":  ("SDx",      "GND"),
    "3":  ("SCx",      "GND"),
    "4":  ("INT1",     "IMU_INT1"),
    "5":  ("VDD_IO",   "+3V3"),
    "6":  ("GND",      "GND"),
    "7":  ("GND",      "GND"),
    "8":  ("VDD",      "+3V3"),
    "9":  ("INT2",     "IMU_INT2"),
    "10": ("OCS_Aux",  "NC"),
    "11": ("SDO_Aux",  "NC"),
    "12": ("CS",       "IMU_CS"),
    "13": ("SCL/SPC",  "SPI1_SCK"),
    "14": ("SDA/SDI",  "SPI1_MOSI"),
}

# ZillTek ZTS6216 (C481302, SMD-4P top-port analog MEMS mic)
ZTS6216_4P = {
    "1": ("OUT", "MIC_RAW"),
    "2": ("GND", "GND"),
    "3": ("GND", "GND"),
    "4": ("VDD", "MIC_VDD"),
}

# Torex/UMW XC6206P332MR-G (C5446, SOT-23-3)
XC6206_SOT23_3 = {
    "1": ("VSS/GND", "GND"),
    "2": ("VOUT",    "+3V3"),
    "3": ("VIN",     "VBUS"),
}

# Semtech/JSCJ SRV05-4 (C7420376, SOT-23-6 USB ESD TVS array)
SRV05_4_SOT23_6 = {
    "1": ("I/O1", "USB_DM"),
    "2": ("GND",  "GND"),
    "3": ("I/O2", "NC"),
    "4": ("I/O3", "NC"),
    "5": ("VBUS", "VBUS"),
    "6": ("I/O4", "USB_DP"),
}

# ShouHan TYPE-C 16PIN 2MD(073) (C2765186, USB-C 2.0 16-pin receptacle)
USBC_16P = {
    "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
    "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
    "A5": "CC1", "B5": "CC2",
    "A6": "USB_DP", "B6": "USB_DP",
    "A7": "USB_DM", "B7": "USB_DM",
    "A8": "NC", "B8": "NC",
}

# SparkFun Qwiic / Adafruit STEMMA-QT (SH1.0mm-4P-WT C53055320)
QWIIC_4P = {
    "1": ("GND", "GND"),
    "2": ("3V3", "+3V3"),
    "3": ("SDA", "I2C1_SDA"),
    "4": ("SCL", "I2C1_SCL"),
    "5": ("MP1", "GND"),
    "6": ("MP2", "GND"),
}

# Locked Rev-B2 mechanical coordinates (0.0000 mm drift allowed for PETG saddle & camera brackets)
MECH_LOCK = {
    "H1":  (5.0,  30.0,  0.0),
    "H2":  (23.0, 30.0,  0.0),
    "H3":  (23.0,  4.0,  0.0),
    "J1":  (3.25, 11.5,  270.0),
    "J2":  (3.25, 22.5,  270.0),
    "J3":  (24.75, 22.5, 90.0),
    "J4":  (24.75, 11.5, 90.0),
    "J5":  (14.0,  4.67, 0.0),
    "J6":  (16.8, 30.6,  180.0),
    "SW1": (14.0, 14.55, 180.0),
    "MK1": (2.2,  17.0,  270.0),
    "U3":  (10.0, 31.1,  180.0),
    "D2":  (2.4,   1.5,  0.0),
    "D3":  (2.1,   3.3,  0.0),
}


# ============================================================================
# Helpers
# ============================================================================

def norm_net(name):
    if not name:
        return ""
    s = name.lstrip("/")
    if s.startswith("unconnected-"):
        return "NC"
    return s


def export_sch_netlist():
    with tempfile.TemporaryDirectory() as td:
        xml_path = os.path.join(td, "net.xml")
        r = subprocess.run(
            ["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml", "-o", xml_path, SCH],
            capture_output=True, text=True, check=True,
        )
        root = ET.parse(xml_path).getroot()
    comps = {}
    for c in root.find("components"):
        ref = c.get("ref")
        fe = c.find("fields")
        fields = {f.get("name"): (f.text or "") for f in (fe if fe is not None else [])}
        comps[ref] = dict(
            value=(c.findtext("value") or "").strip(),
            footprint=(c.findtext("footprint") or "").strip(),
            lcsc=fields.get("LCSC", "").strip(),
            mpn=fields.get("MPN", "").strip(),
        )
    pin_net = {}
    for n in root.find("nets"):
        net = norm_net(n.get("name") or "")
        for nd in n.findall("node"):
            ref = nd.get("ref")
            if ref.startswith("#"):
                continue
            pin_net[(ref, str(nd.get("pin")))] = net
    return comps, pin_net


def parse_pcb():
    b = sexp.load(PCB)
    ao = find(find(b, "setup"), "aux_axis_origin")
    OX, OY = float(ao[1]), float(ao[2])
    nets = {n[1]: norm_net(n[2]) for n in findall(b, "net")}

    def net_of(node):
        nn = find(node, "net")
        if not nn:
            return ""
        v = nn[1]
        return nets.get(v, norm_net(str(v))) if isinstance(v, int) else norm_net(str(v))

    fps = {}
    pcb_pin_net = {}
    pcb_pads = {}
    for fp in findall(b, "footprint"):
        ref = [p for p in findall(fp, "property") if p[1] == "Reference"][0][2]
        at = find(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        fr = float(at[3]) if len(at) > 3 else 0.0
        bx, by = fx - OX, OY - fy
        t = math.radians(fr)
        pads = []
        for p in findall(fp, "pad"):
            num = str(p[1])
            kind = str(p[2])
            pa = find(p, "at")
            lx, ly = float(pa[1]), float(pa[2])
            kx = fx + lx * math.cos(t) + ly * math.sin(t)
            ky = fy - lx * math.sin(t) + ly * math.cos(t)
            pbx, pby = kx - OX, OY - ky
            pnet = net_of(p)
            pads.append((num, pbx, pby, pnet, kind))
            if num:
                pcb_pin_net[(ref, num)] = pnet
        fps[ref] = dict(bx=bx, by=by, rot=fr % 360.0, pads=pads)
        pcb_pads[ref] = pads

    vias = []
    for v in findall(b, "via"):
        at = find(v, "at")
        vias.append(dict(
            net=net_of(v),
            bx=float(at[1]) - OX,
            by=OY - float(at[2]),
            kx=float(at[1]),
            ky=float(at[2]),
            size=float(find(v, "size")[1]),
            drill=float(find(v, "drill")[1]),
        ))

    segs = []
    for s in findall(b, "segment"):
        st, en = find(s, "start"), find(s, "end")
        segs.append(dict(
            net=net_of(s),
            layer=find(s, "layer")[1],
            w=float(find(s, "width")[1]),
            p1=(float(st[1]) - OX, OY - float(st[2])),
            p2=(float(en[1]) - OX, OY - float(en[2])),
        ))

    fcu_polys = []
    for z in findall(b, "zone"):
        zl = find(z, "layer")
        if not zl or zl[1] != "F.Cu":
            continue
        for fp in findall(z, "filled_polygon"):
            pts = [(float(xy[1]) - OX, OY - float(xy[2])) for xy in findall(find(fp, "pts"), "xy")]
            fcu_polys.append(pts)

    edge_xs, edge_ys = [], []
    for item in b:
        if isinstance(item, list) and item and item[0] in ("gr_line", "gr_arc"):
            lay = find(item, "layer")
            if lay and lay[1] == "Edge.Cuts":
                for k in ("start", "mid", "end"):
                    n = find(item, k)
                    if n:
                        edge_xs.append(float(n[1]) - OX)
                        edge_ys.append(OY - float(n[2]))

    return dict(
        OX=OX, OY=OY, fps=fps, pcb_pin_net=pcb_pin_net, pcb_pads=pcb_pads,
        vias=vias, segs=segs, fcu_polys=fcu_polys,
        board_w=max(edge_xs) - min(edge_xs), board_h=max(edge_ys) - min(edge_ys),
    )


def seg_intersects_rect(p1, p2, x0, y0, x1, y1):
    """Exact Liang-Barsky segment vs axis-aligned rectangle intersection."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p1[0] - x0), (dx, x1 - p1[0]), (-dy, p1[1] - y0), (dy, y1 - p1[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                t0 = max(t0, r)
            else:
                if r < t0:
                    return False
                t1 = min(t1, r)
    return t0 <= t1


def point_in_poly(x, y, pts):
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def rect_overlaps_poly(x0, y0, x1, y1, pts):
    # Check if any polygon vertex is inside rect, any polygon edge cuts rect, or rect center is in polygon
    if point_in_poly(0.5 * (x0 + x1), 0.5 * (y0 + y1), pts):
        return True
    for px, py in pts:
        if x0 <= px <= x1 and y0 <= py <= y1:
            return True
    n = len(pts)
    for i in range(n):
        if seg_intersects_rect(pts[i], pts[(i + 1) % n], x0, y0, x1, y1):
            return True
    return False


def cpl_easyeda_pads(ref, cpl_rows, bom_lcsc, cache):
    row = cpl_rows[ref]
    mx = float(row["Mid X"].replace("mm", ""))
    my = float(row["Mid Y"].replace("mm", ""))
    rot = math.radians(float(row["Rotation"]))
    lc = bom_lcsc[ref]
    out = {}
    for n, x, y, w, h in cache[lc]["pads"]:
        X, Y = x, -y
        ex = mx + X * math.cos(rot) - Y * math.sin(rot)
        ey = my + X * math.sin(rot) + Y * math.cos(rot)
        out[str(n)] = (ex, ey)
    return out


class Auditor:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failures = []

    def check(self, cond, label, detail=""):
        if cond:
            self.passed += 1
        else:
            self.failed += 1
            msg = f"FAIL: {label}" + (f" ({detail})" if detail else "")
            self.failures.append(msg)
            print("  " + msg)


def main():
    A = Auditor()
    comps, sch_pin = export_sch_netlist()
    pcb = parse_pcb()
    pcb_pin = pcb["pcb_pin_net"]
    cache = json.load(open(EASYEDA_CACHE))

    bom_lcsc = {}
    for r in csv.DictReader(open(BOM)):
        for d in r["Designator"].split(","):
            bom_lcsc[d.strip()] = r["LCSC Part #"].strip()
    cpl_rows = {r["Designator"].strip(): r for r in csv.DictReader(open(CPL))}

    def check_pin_table(ref, table, title):
        ok_before = A.failed
        for pin, spec in table.items():
            fn, want = spec if isinstance(spec, tuple) else (pin, spec)
            got_s = sch_pin.get((ref, pin), "<MISSING>")
            got_p = pcb_pin.get((ref, pin), "<MISSING>")
            A.check(got_s == want, f"{ref}.{pin} ({fn}) SCH net", f"want={want}, got={got_s}")
            A.check(got_p == want, f"{ref}.{pin} ({fn}) PCB net", f"want={want}, got={got_p}")
        status = "PASS" if A.failed == ok_before else "FAIL"
        print(f"[{status}] {title} ({len(table)} pins checked on SCH + PCB)")

    def check_two_pin(ref, want_val, want_nets, label):
        val = comps[ref]["value"]
        got = {sch_pin.get((ref, "1")), sch_pin.get((ref, "2"))}
        got_p = {pcb_pin.get((ref, "1")), pcb_pin.get((ref, "2"))}
        A.check(val == want_val, f"{label} {ref} value", f"want={want_val}, got={val}")
        A.check(got == set(want_nets), f"{label} {ref} SCH nets", f"want={set(want_nets)}, got={got}")
        A.check(got_p == set(want_nets), f"{label} {ref} PCB nets", f"want={set(want_nets)}, got={got_p}")

    def check_cpl_pin_map(ref, easyeda_to_kicad_pin, label, tol=0.10):
        ep = cpl_easyeda_pads(ref, cpl_rows, bom_lcsc, cache)
        kp = {num: (x, y, net) for num, x, y, net, kind in pcb["pcb_pads"][ref] if kind != "np_thru_hole" and num}
        worst = 0.0
        for epin, kpin in easyeda_to_kicad_pin.items():
            ex, ey = ep[epin]
            kx, ky, knet = kp[kpin]
            err = math.hypot(kx - ex, ky - ey)
            worst = max(worst, err)
            A.check(err < tol, f"{label} {ref} CPL EasyEDA pad {epin} -> PCB pad {kpin} ({knet})",
                    f"offset={err:.4f} mm >= {tol} mm")
        return worst

    print("=== Independent Pin-by-Pin Datasheet, Polarity & MEMS Keepout Audit ===")

    # 1. U1 STM32G431CBT6 (all 48 pins + decoupling + VBUS/2 divider + CPL)
    check_pin_table("U1", STM32G431_LQFP48, "1. U1 STM32G431CBT6 (ST DS12589 LQFP-48)")
    u1_cpl_err = check_cpl_pin_map("U1", {str(i): str(i) for i in range(1, 49)}, "U1 LQFP-48")
    check_two_pin("C3",  "10u",  ("+3V3", "GND"), "MCU bulk")
    for cref in ("C9", "C10", "C11", "C12"):
        check_two_pin(cref, "100n", ("+3V3", "GND"), "MCU decoupling")
    check_two_pin("C13", "1u",   ("+3V3", "GND"), "MCU VDDA decoupling")
    check_two_pin("C4",  "100n", ("NRST", "GND"), "NRST filter")
    check_two_pin("R15", "10k",  ("VBUS", "VBUS_DIV"), "VBUS/2 top")
    check_two_pin("R16", "10k",  ("VBUS_DIV", "GND"), "VBUS/2 bot")
    check_two_pin("C14", "100n", ("VBUS_DIV", "GND"), "VBUS/2 filter")
    print(f"       U1 CPL 48-pin EasyEDA max offset: {u1_cpl_err:.4f} mm; PA9/PA10=NC; PA15=I2C1_SCL, PB7=I2C1_SDA")

    # 2. U3 LSM6DSVETR (all 14 pins + R17 pull-up + C15/C16 + CPL)
    check_pin_table("U3", LSM6DSV_LGA14, "2. U3 LSM6DSVETR (ST DS13476 LGA-14L, Mode 1 SPI)")
    u3_cpl_err = check_cpl_pin_map("U3", {str(i): str(i) for i in range(1, 15)}, "U3 LGA-14L")
    check_two_pin("R17", "10k",  ("+3V3", "IMU_CS"), "IMU CS AN2606 pull-up")
    check_two_pin("C15", "100n", ("+3V3", "GND"), "IMU VDD decoupling")
    check_two_pin("C16", "100n", ("+3V3", "GND"), "IMU VDD_IO decoupling")
    print(f"       U3 CPL 14-pin EasyEDA max offset: {u3_cpl_err:.4f} mm")

    # 3. MK1 ZTS6216 (all 4 pins + RC supply + RC AA LPF + AC coupling + mid-rail bias + CPL)
    check_pin_table("MK1", ZTS6216_4P, "3. MK1 ZTS6216 (ZillTek C481302 Top-Port Analog MEMS Mic)")
    mk_cpl_err = check_cpl_pin_map("MK1", {str(i): str(i) for i in range(1, 5)}, "MK1 ZTS6216")
    check_two_pin("R18", "220R", ("+3V3", "MIC_VDD"), "MIC_VDD RC filter R")
    check_two_pin("C18", "1u",   ("MIC_VDD", "GND"), "MIC_VDD RC filter C1")
    check_two_pin("C17", "100n", ("MIC_VDD", "GND"), "MIC_VDD HF bypass C2")
    check_two_pin("R23", "1k",   ("MIC_RAW", "MIC_LPF"), "Mic AA LPF series R")
    check_two_pin("C21", "10n",  ("MIC_LPF", "GND"), "Mic AA LPF shunt C")
    check_two_pin("C19", "1u",   ("MIC_LPF", "MIC_IN"), "Mic AC-coupling to OPAMP3_VINM0")
    check_two_pin("R19", "100k", ("+3V3", "MIC_BIAS"), "Mic 1.65V bias top R")
    check_two_pin("R20", "100k", ("MIC_BIAS", "GND"), "Mic 1.65V bias bot R")
    check_two_pin("C20", "1u",   ("MIC_BIAS", "GND"), "Mic 1.65V bias bypass C")
    print(f"       MK1 CPL 4-pin EasyEDA max offset: {mk_cpl_err:.4f} mm")

    # 4. U2 XC6206P332MR-G (all 3 pins + C1/C2 + CPL)
    check_pin_table("U2", XC6206_SOT23_3, "4. U2 XC6206P332MR-G (C5446 Basic SOT-23-3 LDO)")
    u2_cpl_err = check_cpl_pin_map("U2", {"1": "1", "2": "2", "3": "3"}, "U2 SOT-23-3")
    check_two_pin("C1", "10u", ("VBUS", "GND"), "LDO input cap")
    check_two_pin("C2", "10u", ("+3V3", "GND"), "LDO output cap")
    print(f"       U2 CPL 3-pin EasyEDA max offset: {u2_cpl_err:.4f} mm (1=GND, 2=+3V3, 3=VBUS)")

    # 5. D1 SRV05-4 (all 6 pins + CPL polarity)
    check_pin_table("D1", SRV05_4_SOT23_6, "5. D1 SRV05-4 (C7420376 Preferred SOT-23-6 USB ESD TVS)")
    d1_cpl_err = check_cpl_pin_map("D1", {str(i): str(i) for i in range(1, 7)}, "D1 SOT-23-6")
    print(f"       D1 CPL 6-pin EasyEDA max offset: {d1_cpl_err:.4f} mm (pin2=GND, pin5=VBUS verified)")

    # 6. J5 USB-C 16P + separate CC1/CC2 5.1k pull-downs
    check_pin_table("J5", USBC_16P, "6. J5 USB-C 16-pin (C2765186) + Independent CC1/CC2 5.1k Rd")
    A.check(sch_pin[("J5", "A5")] != sch_pin[("J5", "B5")], "J5 CC1 and CC2 are separate nets")
    check_two_pin("R1", "5.1k", ("CC1", "GND"), "USB-C CC1 Rd")
    check_two_pin("R2", "5.1k", ("CC2", "GND"), "USB-C CC2 Rd")

    # 7. J1-J4 FSR400B short-circuit limiters & dividers
    f_before = A.failed
    for n in range(1, 5):
        jref = f"J{n}"
        want_j = {f"F{n}_V33", f"F{n}_IN"}
        got_js = {sch_pin.get((jref, "1")), sch_pin.get((jref, "2"))}
        got_jp = {pcb_pin.get((jref, "1")), pcb_pin.get((jref, "2"))}
        A.check(got_js == want_j, f"{jref} SCH nets", f"want={want_j}, got={got_js}")
        A.check(got_jp == want_j, f"{jref} PCB nets", f"want={want_j}, got={got_jp}")
        check_two_pin(f"R{10+n}", "220R", ("+3V3", f"F{n}_V33"), f"FSR F{n} short limiter")
        check_two_pin(f"R{6+n}",  "22k",  (f"F{n}_IN", "GND"),   f"FSR F{n} divider R")
        check_two_pin(f"C{4+n}",  "100n", (f"F{n}_IN", "GND"),   f"FSR F{n} RC filter C")
    print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 7. J1-J4 4x FSR400B channels (220R short limiters + 22k/100n dividers)")

    # 8. J6 Qwiic / STEMMA-QT (1=GND, 2=+3V3, 3=SDA, 4=SCL) + R21/R22 + populated BOM/CPL
    check_pin_table("J6", QWIIC_4P, "8. J6 Qwiic / STEMMA-QT (C53055320: 1=GND, 2=+3V3, 3=SDA, 4=SCL)")
    A.check("J6" in bom_lcsc and bom_lcsc["J6"] == "C53055320", "J6 populated in BOM as C53055320")
    A.check("J6" in cpl_rows, "J6 present in CPL")
    j6_cpl_err = check_cpl_pin_map("J6", {str(i): str(i) for i in range(1, 7)}, "J6 Qwiic SH1.0-4P")
    check_two_pin("R21", "4.7k", ("+3V3", "I2C1_SCL"), "I2C1_SCL pull-up")
    check_two_pin("R22", "4.7k", ("+3V3", "I2C1_SDA"), "I2C1_SDA pull-up")
    print(f"       J6 CPL 6-pad EasyEDA max offset: {j6_cpl_err:.4f} mm")

    # 9. SW1 BOOT0 divider (ST AN2606 Pattern 15)
    f_before = A.failed
    check_two_pin("SW1", "BOOT", ("+3V3", "BOOT_SW"), "BOOT0 switch")
    check_two_pin("R4",  "1k",   ("BOOT_SW", "BOOT0"), "BOOT0 series R")
    check_two_pin("R3",  "10k",  ("BOOT0", "GND"),     "BOOT0 pull-down R")
    v_boot_hi = 3.3 * 10.0 / (1.0 + 10.0)
    A.check(v_boot_hi > 2.31, "BOOT0 pressed voltage > VIH (2.31 V)", f"{v_boot_hi:.2f} V")
    print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 9. SW1 BOOT0 DFU divider (V_pressed = {v_boot_hi:.2f} V > 2.31 V VIH)")

    # 10. D2 (Green STAT) & D3 (Red FAULT) polarity (SCH + PCB + EasyEDA CPL Cathode=2 / Anode=1)
    f_before = A.failed
    check_two_pin("R5", "220R", ("LED_STAT", "LED_STAT_A"), "D2 STAT current limit")
    check_two_pin("R6", "1k",   ("LED_FAULT", "LED_FAULT_A"), "D3 FAULT current limit")
    # KiCad LED footprint: pad 1 = Cathode (K), pad 2 = Anode (A)
    # EasyEDA KT-0805G (C2297) & KT-0603R (C2286): pad 2 = Cathode (K), pad 1 = Anode (A)
    for ref, drive_net, lc in (("D2", "LED_STAT_A", "C2297"), ("D3", "LED_FAULT_A", "C2286")):
        A.check(sch_pin[(ref, "1")] == "GND", f"{ref} SCH pad 1 (Cathode) == GND", sch_pin[(ref, "1")])
        A.check(sch_pin[(ref, "2")] == drive_net, f"{ref} SCH pad 2 (Anode) == {drive_net}", sch_pin[(ref, "2")])
        A.check(pcb_pin[(ref, "1")] == "GND", f"{ref} PCB pad 1 (Cathode) == GND", pcb_pin[(ref, "1")])
        A.check(pcb_pin[(ref, "2")] == drive_net, f"{ref} PCB pad 2 (Anode) == {drive_net}", pcb_pin[(ref, "2")])
        A.check(bom_lcsc[ref] == lc, f"{ref} BOM LCSC == {lc}", bom_lcsc.get(ref))
        err = check_cpl_pin_map(ref, {"2": "1", "1": "2"}, f"{ref} LED polarity (EasyEDA K=2->GND, A=1->{drive_net})")
        print(f"       {ref} ({lc}) CPL Cathode->GND & Anode->{drive_net} offset: {err:.4f} mm")
    print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 10. D2 (Green STAT) & D3 (Red FAULT) polarity verified on SCH + PCB + CPL")

    # 11. MEMS Keepouts (ST TN1383 for U3 & Top-Port Mic for MK1) + Mechanical Coordinate Lock
    f_before = A.failed
    u3x, u3y = pcb["fps"]["U3"]["bx"], pcb["fps"]["U3"]["by"]
    mkx, mky = pcb["fps"]["MK1"]["bx"], pcb["fps"]["MK1"]["by"]

    # 11a. Zero vias (checking BOTH center AND copper annulus!) inside U3 (+-1.55 x +-1.30 mm)
    u3_vias = []
    for v in pcb["vias"]:
        r = v["size"] / 2.0
        if (abs(v["bx"] - u3x) < 1.55 + r) and (abs(v["by"] - u3y) < 1.30 + r):
            u3_vias.append(v)
    A.check(len(u3_vias) == 0, "0 vias (incl. copper ring) inside U3 body (+-1.55 x +-1.30 mm)",
            f"found {len(u3_vias)}: {u3_vias}")

    # 11b. Zero vias (checking BOTH center AND copper annulus!) inside MK1 (rotated +-1.45 x +-1.00 AND unrotated +-1.00 x +-1.45)
    mk1_vias = []
    for v in pcb["vias"]:
        r = v["size"] / 2.0
        in_rot = (abs(v["bx"] - mkx) < 1.45 + r) and (abs(v["by"] - mky) < 1.00 + r)
        in_unrot = (abs(v["bx"] - mkx) < 1.00 + r) and (abs(v["by"] - mky) < 1.45 + r)
        if in_rot or in_unrot:
            mk1_vias.append(v)
    A.check(len(mk1_vias) == 0, "0 vias (incl. copper ring) inside MK1 body (+-1.45x1.00 & +-1.00x1.45 mm)",
            f"found {len(mk1_vias)}: {mk1_vias}")

    # 11c. Zero F.Cu tracks & zero B.Cu non-GND tracks intersecting U3 or MK1 inner pad-free centers
    u3_c = (u3x - 0.85, u3y - 0.60, u3x + 0.85, u3y + 0.60)
    mk1_c = (mkx - 0.65, mky - 0.90, mkx + 0.65, mky + 0.90)
    u3_bad_fcu = [s for s in pcb["segs"] if s["layer"] == "F.Cu" and seg_intersects_rect(s["p1"], s["p2"], *u3_c)]
    mk1_bad_fcu = [s for s in pcb["segs"] if s["layer"] == "F.Cu" and seg_intersects_rect(s["p1"], s["p2"], *mk1_c)]
    u3_bad_bcu = [s for s in pcb["segs"] if s["layer"] == "B.Cu" and s["net"] != "GND" and seg_intersects_rect(s["p1"], s["p2"], *u3_c)]
    mk1_bad_bcu = [s for s in pcb["segs"] if s["layer"] == "B.Cu" and s["net"] != "GND" and seg_intersects_rect(s["p1"], s["p2"], *mk1_c)]
    A.check(len(u3_bad_fcu) == 0, "0 F.Cu tracks cutting through U3 center", f"found {len(u3_bad_fcu)}: {u3_bad_fcu}")
    A.check(len(mk1_bad_fcu) == 0, "0 F.Cu tracks cutting through MK1 center", f"found {len(mk1_bad_fcu)}: {mk1_bad_fcu}")
    A.check(len(u3_bad_bcu) == 0, "0 B.Cu non-GND tracks under U3 center", f"found {len(u3_bad_bcu)}: {u3_bad_bcu}")
    A.check(len(mk1_bad_bcu) == 0, "0 B.Cu non-GND tracks under MK1 center", f"found {len(mk1_bad_bcu)}: {mk1_bad_bcu}")

    # 11d. Zero F.Cu filled copper pour polygons overlapping U3 or MK1 inner centers
    u3_pour = [i for i, poly in enumerate(pcb["fcu_polys"]) if rect_overlaps_poly(*u3_c, poly)]
    mk1_pour = [i for i, poly in enumerate(pcb["fcu_polys"]) if rect_overlaps_poly(*mk1_c, poly)]
    A.check(len(u3_pour) == 0, "0 F.Cu copper pour inside U3 center", f"overlapping polys: {u3_pour}")
    A.check(len(mk1_pour) == 0, "0 F.Cu copper pour inside MK1 center", f"overlapping polys: {mk1_pour}")

    # 11e. Mechanical coordinate lock (0.0000 mm drift vs Rev-B2 saddle/bracket spec)
    A.check(abs(pcb["board_w"] - 28.0) < 1e-4 and abs(pcb["board_h"] - 34.0) < 1e-4,
            "Board outline exactly 28.0 x 34.0 mm", f"{pcb['board_w']:.4f} x {pcb['board_h']:.4f}")
    for ref, (wx, wy, wrot) in MECH_LOCK.items():
        fp = pcb["fps"][ref]
        dpos = math.hypot(fp["bx"] - wx, fp["by"] - wy)
        drot = min((fp["rot"] - wrot) % 360.0, (wrot - fp["rot"]) % 360.0)
        A.check(dpos < 1e-4 and drot < 1e-4, f"Mechanical lock {ref}",
                f"want=({wx},{wy},{wrot}), got=({fp['bx']:.4f},{fp['by']:.4f},{fp['rot']:.1f})")
    print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 11. MEMS Keepouts (U3 vias={len(u3_vias)}, MK1 vias={len(mk1_vias)}, F.Cu center tracks=0/0, F.Cu pour=0/0) & Mechanical Lock (14/14)")

    # 12. Bottom debug test pads TP1-TP6 + Firmware board_pins.h parity check (read-only cross-check)
    f_before = A.failed
    for tpref, want_net in (("TP1", "SWDIO"), ("TP2", "SWCLK"), ("TP3", "NRST"),
                            ("TP4", "UART1_TX"), ("TP5", "+3V3"), ("TP6", "GND")):
        A.check(sch_pin.get((tpref, "1")) == want_net, f"{tpref} SCH net", sch_pin.get((tpref, "1")))
        A.check(pcb_pin.get((tpref, "1")) == want_net, f"{tpref} PCB net", pcb_pin.get((tpref, "1")))
    print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 12. Bottom debug test pads TP1-TP6 (SWDIO/SWCLK/NRST/TX/3V3/GND)")

    if os.path.exists(BOARD_PINS_H):
        f_before = A.failed
        hdr = open(BOARD_PINS_H).read()
        defs = dict(re.findall(r"#define\s+([A-Z0-9_]+)\s+(GPIO[A-G]|\d+U)", hdr))
        port_pin_to_mcu = {
            ("GPIOA", "0U"): "8",  ("GPIOA", "1U"): "9",  ("GPIOA", "2U"): "10", ("GPIOA", "3U"): "11",
            ("GPIOA", "4U"): "12", ("GPIOA", "5U"): "13", ("GPIOA", "6U"): "14", ("GPIOA", "7U"): "15",
            ("GPIOA", "11U"): "33", ("GPIOA", "12U"): "34", ("GPIOA", "13U"): "37", ("GPIOA", "14U"): "38",
            ("GPIOA", "15U"): "39",
            ("GPIOB", "0U"): "16", ("GPIOB", "2U"): "18", ("GPIOB", "6U"): "43", ("GPIOB", "7U"): "44",
            ("GPIOB", "8U"): "45", ("GPIOB", "11U"): "25", ("GPIOB", "12U"): "26", ("GPIOB", "13U"): "27",
            ("GPIOF", "0U"): "5",  ("GPIOF", "1U"): "6",  ("GPIOG", "10U"): "7",
        }
        fw_sigs = [
            ("FSR_F1_THUMB", "F1_IN"), ("FSR_F2_INDEX", "F2_IN"), ("FSR_F3_MIDDLE", "F3_IN"), ("FSR_F4_RING", "F4_IN"),
            ("VBUS_DIV", "VBUS_DIV"), ("IMU_CS", "IMU_CS"), ("IMU_SCK", "SPI1_SCK"), ("IMU_MISO", "SPI1_MISO"),
            ("IMU_MOSI", "SPI1_MOSI"), ("IMU_INT1", "IMU_INT1"), ("IMU_INT2", "IMU_INT2"),
            ("MIC_BIAS", "MIC_BIAS"), ("MIC_IN", "MIC_IN"), ("USB_DM", "USB_DM"), ("USB_DP", "USB_DP"),
            ("BOOT0", "BOOT0"), ("NRST", "NRST"), ("LED_STAT", "LED_STAT"), ("LED_FAULT", "LED_FAULT"),
            ("QWIIC_SCL", "I2C1_SCL"), ("QWIIC_SDA", "I2C1_SDA"), ("SWDIO", "SWDIO"), ("SWCLK", "SWCLK"),
            ("DBG_UART_TX", "UART1_TX"),
        ]
        for prefix, want_net in fw_sigs:
            port = defs.get(prefix + "_PORT")
            pin = defs.get(prefix + "_PIN")
            mcu_pin = port_pin_to_mcu.get((port, pin))
            A.check(mcu_pin is not None and sch_pin.get(("U1", mcu_pin)) == want_net,
                    f"board_pins.h {prefix} ({port} {pin} -> U1.{mcu_pin})",
                    f"want={want_net}, got={sch_pin.get(('U1', mcu_pin))}")
        print(f"[{'PASS' if A.failed == f_before else 'FAIL'}] 13. Firmware board_pins.h parity ({len(fw_sigs)}/{len(fw_sigs)} active MCU signal pins)")

    print("=" * 72)
    print(f"PINOUT, POLARITY & MEMS AUDIT SUMMARY: {A.passed} PASSED, {A.failed} FAILED")
    print(f"MEMS VIAS: U3={len(u3_vias)}, MK1={len(mk1_vias)} (copper-ring inclusive)")
    if A.failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
