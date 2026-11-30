"""Single source of truth for the fsr_usb_rp2040 circuit (used by gen_sch.py).

Each component: ref, lib symbol, value, footprint, LCSC, schematic placement (grid units of
2.54 mm, rotation), and pin -> net.  Net 'NC' = no-connect flag.
"""
G = 2.54
LIB = "fsr_usb_rp2040"

# fields: (ref, sym, value, footprint, lcsc, mpn, (gx, gy, rot), pins, extra)
C = []

def comp(ref, sym, value, fp, lcsc, mpn, at, pins, **kw):
    C.append(dict(ref=ref, sym=sym, value=value, fp=fp, lcsc=lcsc, mpn=mpn, at=at, pins=pins, **kw))

def two(ref, sym, value, fp, lcsc, mpn, at, n1, n2, **kw):
    comp(ref, sym, value, fp, lcsc, mpn, at, {"1": n1, "2": n2}, **kw)

R0402, R0603 = "R_0402_1005Metric", "R_0603_1608Metric"
C0402, C0603, C0805 = "C_0402_1005Metric", "C_0603_1608Metric", "C_0805_2012Metric"

# ------------------------------------------------------------ USB-C + ESD
usb_pins = {p: "VBUS" for p in ("A4", "A9", "B4", "B9")}
usb_pins.update({p: "GND" for p in ("A1", "A12", "B1", "B12", "SH")})
usb_pins.update({"A5": "CC1", "B5": "CC2", "A6": "USB_DP_C", "B6": "USB_DP_C", "A7": "USB_DM_C", "B7": "USB_DM_C",
                 "A8": "NC", "B8": "NC"})
comp("J1", "USB_C_Receptacle_USB2.0_16P", "USB-C TYPE-C 16PIN 2MD(073)",
     "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", "C2765186", "TYPE-C 16PIN 2MD(073)",
     (14, 26, 0), usb_pins)
two("R1", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (30, 36, 0), "CC1", "GND")
two("R2", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (35, 36, 0), "CC2", "GND")
comp("D1", "SRV05-4", "SRV05-4", "SOT-23-6", "C7420376", "SRV05-4", (46, 26, 0),
     {"1": "USB_DP_C", "6": "USB_DM_C", "3": "NC", "4": "NC", "5": "VBUS", "2": "GND"})
two("R3", "R", "27", R0603, "C25190", "0603WAF270JT5E", (60, 22, 90), "USB_DP_C", "USB_DP")
two("R4", "R", "27", R0603, "C25190", "0603WAF270JT5E", (60, 29, 90), "USB_DM_C", "USB_DM")

# ------------------------------------------------------------ 3.3 V LDO
comp("U3", "XC6206PxxxMR", "XC6206P332MR", "SOT-23-3", "C5446", "XC6206P332MR-G", (84, 14, 0),
     {"3": "VBUS", "2": "+3V3", "1": "GND"}, rp=(-7.6, -5.0), vp=(-7.6, -2.9))
two("C1", "C", "10u", C0805, "C15850", "CL21A106KAYNNNE", (74, 17, 0), "VBUS", "GND")
two("C2", "C", "10u", C0805, "C15850", "CL21A106KAYNNNE", (94, 17, 0), "+3V3", "GND")
two("R9", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (101, 15, 0), "+3V3", "PWR_LED")
comp("D2", "LED", "red PWR", "LED_0603_1608Metric", "C2286", "KT-0603R", (105, 15, 90), {"2": "PWR_LED", "1": "GND"}, rp=(5.5, -1.0), vp=(5.5, 1.3))

# ------------------------------------------------------------ RP2040
rp = {}
for p in ("1", "10", "22", "33", "42", "49", "44", "48"):
    rp[p] = "+3V3"
rp.update({"23": "+1V1", "50": "+1V1", "45": "+1V1", "43": "+3V3A", "57": "GND", "19": "GND",
           "20": "XIN", "21": "XOUT", "24": "SWCLK", "25": "SWDIO", "26": "RUN",
           "46": "USB_DM", "47": "USB_DP",
           "51": "QSPI_SD3", "52": "QSPI_SCLK", "53": "QSPI_SD0", "54": "QSPI_SD2", "55": "QSPI_SD1", "56": "QSPI_SS",
           "37": "LED_GP25", "38": "F1_IN", "39": "F2_IN", "40": "F3_IN", "41": "F4_IN"})
gpio_pins = {0: 2, 1: 3, 2: 4, 3: 5, 4: 6, 5: 7, 6: 8, 7: 9, 8: 11, 9: 12, 10: 13, 11: 14, 12: 15, 13: 16, 14: 17,
             15: 18, 16: 27, 17: 28, 18: 29, 19: 30, 20: 31, 21: 32, 22: 34, 23: 35, 24: 36}
for g, p in gpio_pins.items():
    rp[str(p)] = "NC"
comp("U1", "RP2040", "RP2040", "RP2040_QFN-56_7x7mm_RPi_EPvias", "C2040", "RP2040", (86, 66, 0), rp)

# decoupling (row), placed near the matching pins on the PCB
dec = [("C3", "100n", "+3V3", "IOVDD pin 1"), ("C4", "100n", "+3V3", "IOVDD pin 10"), ("C5", "100n", "+3V3", "IOVDD pin 22"),
       ("C6", "100n", "+3V3", "IOVDD pin 33"), ("C7", "100n", "+3V3", "IOVDD pin 42"),
       ("C8", "100n", "+3V3", "IOVDD 49 + USB_VDD 48"), ("C12", "1u", "+3V3", "VREG_VIN pin 44"),
       ("C9", "100n", "+1V1", "DVDD pin 50"), ("C10", "100n", "+1V1", "DVDD pin 23"), ("C11", "1u", "+1V1", "VREG_VOUT pin 45")]
for i, (ref, val, net, note) in enumerate(dec):
    lc, mpn = ("C1525", "CL05B104KO5NNNC") if val == "100n" else ("C52923", "CL05A105KA5NQNC")
    two(ref, "C", val, C0402, lc, mpn, (112 + 5 * i, 14, 0), net, "GND", note=note)

# ADC supply filter: +3V3 -> 33R -> +3V3A (ADC_AVDD and FSR supply: ratiometric)
two("R8", "R", "33", R0402, "C25105", "0402WGF330JTCE", (112, 30, 0), "+3V3", "+3V3A")
two("C14", "C", "4.7u", C0402, "C23733", "CL05A475MP5NRNC", (118, 30, 0), "+3V3A", "GND")
two("C13", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (123, 30, 0), "+3V3A", "GND", note="ADC_AVDD pin 43")

# ------------------------------------------------------------ crystal
comp("Y1", "Crystal_GND24", "12MHz ABM8-272-T3", "Crystal_SMD_3225-4Pin_3.2x2.5mm", "C20625731", "ABM8-272-T3",
     (30, 88, 0), {"1": "XIN", "3": "XO_R", "2": "GND", "4": "GND"}, rp=(-2.5, -6.6), vp=(-2.5, -4.4))
two("C16", "C", "15p", C0402, "C1548", "0402CG150J500NT", (24, 95, 0), "XIN", "GND")
two("C17", "C", "15p", C0402, "C1548", "0402CG150J500NT", (36, 95, 0), "XO_R", "GND")
two("R5", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (42, 86, 90), "XO_R", "XOUT")

# ------------------------------------------------------------ QSPI flash + BOOTSEL
comp("U2", "W25Q128JVS", "W25Q128JVSIQ", "SOIC-8_5.3x5.3mm_P1.27mm", "C97521", "W25Q128JVSIQ", (34, 62, 0),
     {"1": "QSPI_SS", "2": "QSPI_SD1", "3": "QSPI_SD2", "4": "GND", "5": "QSPI_SD0", "6": "QSPI_SCLK",
      "7": "QSPI_SD3", "8": "+3V3"})
two("C15", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (42, 56, 0), "+3V3", "GND", note="flash VCC")
two("R6", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (12, 52, 0), "QSPI_SS", "BOOT_N")
two("SW1", "SW_Push", "BOOTSEL", "SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B", (12, 68, 270), "BOOT_N", "GND", rp=(6.5, -1.0), vp=(6.5, 1.3))

# ------------------------------------------------------------ RUN / RESET, SWD
two("R7", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (52, 100, 0), "+3V3", "RUN")
two("SW2", "SW_Push", "RESET", "SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B", (60, 104, 270), "RUN", "GND", rp=(6.5, -1.0), vp=(6.5, 1.3))
comp("TP1", "TestPoint", "SWCLK", "TestPoint_Pad_D1.0mm", "", "", (70, 100, 0), {"1": "SWCLK"}, bom=False)
comp("TP2", "TestPoint", "SWDIO", "TestPoint_Pad_D1.0mm", "", "", (75, 100, 0), {"1": "SWDIO"}, bom=False)
comp("TP3", "TestPoint", "GND", "TestPoint_Pad_D1.0mm", "", "", (80, 100, 0), {"1": "GND"}, bom=False)

# ------------------------------------------------------------ status LED GPIO25
two("R10", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (92, 100, 0), "LED_GP25", "LED_K")
comp("D3", "LED", "red GP25", "LED_0603_1608Metric", "C2286", "KT-0603R", (97, 100, 90), {"2": "LED_K", "1": "GND"}, rp=(5.5, -1.0), vp=(5.5, 1.3))

# ------------------------------------------------------------ 4 FSR channels
for n in range(4):
    gx = 112 + 12 * n
    net = "F%d_IN" % (n + 1)
    comp("J%d" % (n + 2), "Conn_01x02", "F%d" % (n + 1), "FSR_WirePads_1x02_P2.54mm", "", "", (gx + 4, 50, 0),
         {"1": "+3V3A", "2": net}, bom=False)
    two("C%d" % (18 + n), "C", "100n", C0603, "C14663", "CC0603KRX7R9BB104", (gx, 62, 0), net, "GND",
        note="close to GPIO%d" % (26 + n))
    two("R%d" % (11 + n), "R", "22k", R0603, "C31850", "0603WAF2202T5E", (gx + 5, 62, 0), net, "GND")

# ------------------------------------------------------------ mechanical
for i in range(3):
    comp("H%d" % (i + 1), "MountingHole", "M2", "MountingHole_2.2mm_M2", "", "", (112 + 6 * i, 100, 0), {}, bom=False)
# JLCPCB SMT tooling holes (Economic PCBA requires them): 1.152 mm NPTH, 0.148 mm mask expansion, see tooling_hole.py
for i in range(3):
    comp("TH%d" % (i + 1), "MountingHole", "Tooling", "ToolingHole_JLC_1.152mm_NPTH", "", "", (112 + 6 * i, 94, 0), {},
         bom=False)

# ------------------------------------------------------------ power flags
PWR_FLAGS = [("GND", (24, 104)), ("VBUS", (70, 30)), ("+3V3A", (128, 30))]

TEXTS = [
    ((4, 6), "USB-C: separate 5.1k Rd on CC1 and CC2, ESD on D+/D-/VBUS", 1.8),
    ((70, 6), "3.3 V LDO XC6206 (200 mA) + power LED", 1.8),
    ((108, 6), "RP2040 decoupling as RPi minimal design: 100n per IOVDD/DVDD,\n1u on VREG_VIN and VREG_VOUT (C8 shared by IOVDD49 + USB_VDD48)", 1.5),
    ((108, 24), "ADC reference: +3V3 -> 33R -> +3V3A (4.7u, 100n at ADC_AVDD).\nThe FSRs are fed from the SAME +3V3A -> ratiometric", 1.5),
    ((108, 42), "FSR channels: FSR from +3V3A to Fn_IN (wire pads Jn), 22k to GND,\n100n at the GPIO.  F1..F4 = GPIO26..29 = ADC0..3", 1.5),
    ((4, 78), "12 MHz crystal ABM8-272-T3 + 2x15p + 1k (as RPi design guide)", 1.8),
    ((4, 44), "QSPI flash + BOOTSEL (QSPI_SS to GND via 1k, as RPi minimal design)", 1.8),
    ((46, 94), "RESET (RUN) button, SWD test pads (bottom), status LED GPIO25", 1.8),
]
