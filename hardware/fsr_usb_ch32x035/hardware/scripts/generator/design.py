"""Single source of truth for the fsr_usb_ch32x035 circuit (used by gen_sch.py, check_net.py, layout.py).

Each component: ref, lib symbol, value, footprint, LCSC, MPN, schematic placement (grid units of 2.54 mm,
rotation), pin -> net. Net 'NC' = no-connect flag. Pins listed in `wired` get no automatic stub/label: the
WIRES below connect them, and a LABEL or POWER port on that wire names the net.
Schematic: A4 landscape, coordinates in grid units (x right, y down); rp/vp = reference/value text offsets in mm.
"""
G = 2.54
LIB = "fsr_usb_ch32x035"

C = []


def comp(ref, sym, value, fp, lcsc, mpn, at, pins, **kw):
    C.append(dict(ref=ref, sym=sym, value=value, fp=fp, lcsc=lcsc, mpn=mpn, at=at, pins=pins, **kw))


def two(ref, sym, value, fp, lcsc, mpn, at, n1, n2, **kw):
    comp(ref, sym, value, fp, lcsc, mpn, at, {"1": n1, "2": n2}, **kw)


R0402, R0603 = "R_0402_1005Metric", "R_0603_1608Metric"
C0402, C0603 = "C_0402_1005Metric", "C_0603_1608Metric"
W2 = {"1", "2"}
WIRES, LABELS, POWER = [], [], []

# ------------------------------------------------------------ USB-C, CC, ESD          frame x 5..46, y 5..33
usb = {p: "VBUS" for p in ("A4", "A9", "B4", "B9")}
usb.update({p: "GND" for p in ("A1", "A12", "B1", "B12", "SH")})
usb.update({"A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM",
            "A8": "NC", "B8": "NC"})
comp("J5", "USB_C_Receptacle_USB2.0_16P", "USB-C 16P",
     "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", "C2765186", "TYPE-C 16PIN 2MD(073)",
     (12, 17, 0), usb, wired={"A4", "A9", "B4", "B9", "A5", "B5"}, rp=(-7.6, -18.6), vp=(-3.6, -18.6))
WIRES += [["J5.A4", (20, 11), (20, 9)], ["J5.B5", (23, 14), "R2.1"], ["J5.A5", (26, 13), "R1.1"]]
POWER += [("VBUS", (20, 9), 90)]
LABELS += [("CC1", (19, 13), 0), ("CC2", (19, 14), 0)]
two("R2", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (23, 17.5, 0), "CC2", "GND", wired={"1"})
two("R1", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (26, 17.5, 0), "CC1", "GND", wired={"1"})
comp("D1", "SRV05-4", "SRV05-4", "SOT-23-6", "C7420376", "SRV05-4", (37, 22, 0),
     {"1": "USB_DM", "6": "USB_DP", "3": "NC", "4": "NC", "5": "VBUS", "2": "GND"}, rp=(2.8, -11.6), vp=(6.0, -11.6))

# ------------------------------------------------------------ 3.3 V LDO + power LED   frame x 47..79, y 5..24
comp("U2", "XC6206PxxxMR", "XC6206P332MR", "SOT-23-3", "C5446", "XC6206P332MR-G", (59, 11, 0),
     {"3": "VBUS", "2": "+3V3", "1": "GND"}, wired={"2", "3"}, rp=(-4.2, -5.2), vp=(-4.2, -3.1))
two("C1", "C", "10u", C0603, "C19702", "CL10A106KP8NNNC", (52, 12.5, 0), "VBUS", "GND", wired={"1"})
two("C2", "C", "10u", C0603, "C19702", "CL10A106KP8NNNC", (66, 12.5, 0), "+3V3", "GND", wired={"1"},
    note="LDO output capacitor, at the regulator")
WIRES += [[(49, 11), "C1.1", "U2.3"], ["U2.2", "C2.1", (69, 11)]]
POWER += [("VBUS", (49, 11), 90), ("+3V3", (69, 11), 90)]
two("R5", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (75, 13.5, 0), "+3V3", "PWR_LED", wired={"2"})
comp("D2", "LED", "red, PWR", "LED_0603_1608Metric", "C2286", "KT-0603R", (75, 18.5, 90),
     {"2": "PWR_LED", "1": "GND"}, wired={"2"}, rp=(6.4, -0.6), vp=(6.4, 1.5))
WIRES += [["R5.2", "D2.2"]]
LABELS += [("PWR_LED", (75, 16), 0)]

# ------------------------------------------------------------ BOOT button   frame x 80..112, y 5..24
comp("SW1", "SW_Push", "BOOT", "SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B", (87, 11, 0),
     {"1": "+3V3", "2": "BOOT"}, wired=W2, rp=(-1.6, -3.6), vp=(-1.6, -1.6))
comp("R3", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (94, 11, 270), {"1": "USB_DP", "2": "BOOT"},
     wired={"2"}, rp=(-1.4, -2.2), vp=(-1.4, 3.2))
WIRES += [[(83, 9), (83, 11), "SW1.1"], ["SW1.2", "R3.2"]]
POWER += [("+3V3", (83, 9), 90)]
LABELS += [("BOOT", (90, 11), 0)]

# ------------------------------------------------------------ MCU   frame x 5..46, y 35..77
mcu = {"1": "LED", "2": "NC", "3": "NC", "4": "PC3_RST", "5": "NC", "6": "F1_IN", "7": "F2_IN", "8": "UART_TX",
       "9": "UART_RX", "10": "F3_IN", "11": "F4_IN", "12": "NC", "13": "NC", "14": "NC", "15": "GND", "16": "+3V3",
       "17": "USB_DM", "18": "USB_DP", "19": "SDI_DIO", "20": "SDI_DCK"}
comp("U1", "CH32X035F7P6", "CH32X035F7P6", "TSSOP-20_4.4x6.5mm_P0.65mm", "C56121189", "CH32X035F7P6",
     (20, 52, 0), mcu, rp=(-15.24, -19.3), vp=(1.6, -19.3))
two("C3", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (33, 42.5, 0), "+3V3", "GND",
    note="at U1 pins 16/15")
two("C9", "C", "10u", C0603, "C19702", "CL10A106KP8NNNC", (38, 42.5, 0), "+3V3", "GND",
    note="VDD bulk (datasheet: >= 4.7 uF), where +3V3 enters the U1 area; C2 is at the regulator")
two("R4", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (38, 52, 0), "+3V3", "PC3_RST", wired={"2"})
two("C4", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (38, 57.5, 0), "PC3_RST", "GND", wired={"1"})
WIRES += [["R4.2", (38, 55), "C4.1"], [(38, 55), (35, 55)]]
LABELS += [("PC3_RST", (35, 55), 180)]

# ------------------------------------------------------------ 4 FSR channels   frame x 47..112, y 25..47
# Jn = finger n. The FSR is not polarised, so which pin is +3V3 only matters for the layout: on every connector
# the +3V3 pin is the one nearer the board's middle (J1, J3: pin 1; J2, J4: pin 2). That lets one straight
# trace per side feed both connectors of that side. +3V3 is the ADC reference itself; 22k + 100n at the input.
FINGER = {1: "thumb", 2: "index", 3: "middle", 4: "ring"}
V33PIN = {1: "1", 2: "2", 3: "1", 4: "2"}
for n in range(1, 5):
    gx = 49 + 15 * (n - 1)
    net = "F%d_IN" % n
    vp, ip = V33PIN[n], "2" if V33PIN[n] == "1" else "1"
    # drawn with the +3V3 pin on top: mirrored symbol (pin 1 up) for J1/J3, rotated 180 (pin 2 up) for J2/J4
    sym_at = (gx, 31, 0) if vp == "1" else (gx, 32, 180)
    comp("J%d" % n, "Conn_01x02", "F%d %s" % (n, FINGER[n]), "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC",
         "C53151897", "HC-GH1.25-2PWT", sym_at, {vp: "+3V3", ip: net}, mirror=(vp == "1"), wired=W2,
         rp=(-1.0, -2.0) if vp == "1" else (-1.0, -4.54), vp=(-3.2, 5.0) if vp == "1" else (-3.2, 2.46))
    two("R%d" % (6 + n), "R", "22k", R0603, "C31850", "0603WAF2202T5E", (gx + 5, 35.5, 0), net, "GND", wired={"1"})
    two("C%d" % (4 + n), "C", "100n", C0603, "C14663", "CC0603KRX7R9BB104", (gx + 8, 35.5, 0), net, "GND",
        wired={"1"})
    yv, yi = 31, 32                  # +3V3 pin drawn on top (y 31), input below (y 32)
    WIRES += [["J%d.%s" % (n, vp), (gx + 3, yv), (gx + 3, 29)],
              ["J%d.%s" % (n, ip), (gx + 5, yi)], [(gx + 5, yi), (gx + 5, 32), "R%d.1" % (6 + n)],
              [(gx + 5, 32), (gx + 8, 32), "C%d.1" % (4 + n)], [(gx + 8, 32), (gx + 10, 32)]]
    POWER += [("+3V3", (gx + 3, 29), 90)]
    LABELS += [(net, (gx + 10, 32), 0)]

# ------------------------------------------------------------ status LED (PB12)   frame x 47..69, y 48..63
two("R6", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (54, 54, 90), "LED", "LED_A", wired={"2"},
    rp=(-1.4, -2.2), vp=(-1.4, 3.2))
comp("D3", "LED", "red, STAT", "LED_0603_1608Metric", "C2286", "KT-0603R", (60, 55.5, 90),
     {"2": "LED_A", "1": "GND"}, wired={"2"}, rp=(6.4, -0.6), vp=(6.4, 1.5))
WIRES += [["R6.2", (60, 54), "D3.2"]]
LABELS += [("LED_A", (56, 54), 0)]

# ------------------------------------------------------------ debug pads (bottom side)   frame x 70..112, y 48..63
TPS = [("TP1", "SDI_DIO", "DIO", (82, 53)), ("TP2", "SDI_DCK", "DCK", (82, 56)), ("TP3", "UART_TX", "TX", (82, 59)),
       ("TP5", "+3V3", "3V3", (101, 53)), ("TP4", "UART_RX", "RX", (101, 56)), ("TP6", "GND", "GND", (101, 59))]
for ref, net, lab, (x, y) in sorted(TPS):
    pw = net in ("+3V3", "GND")
    comp(ref, "TestPoint", lab, "TestPoint_Pad_D1.0mm", "", "", (x, y, 270), {"1": net}, bom=False,
         wired={"1"} if pw else set(), rp=(5.8, -0.6), vp=(9.8, -0.6))
WIRES += [["TP5.1", (98, 53), (98, 52)], ["TP6.1", (98, 59), (98, 60)]]
POWER += [("+3V3", (98, 52), 90), ("GND", (98, 60), 270)]

# ------------------------------------------------------------ mechanical   frame x 47..69, y 65..77
for i in range(3):
    comp("H%d" % (i + 1), "MountingHole", "M2", "MountingHole_2.2mm_M2", "", "", (50, 68.5 + 3 * i, 0), {},
         bom=False, rp=(2.4, -0.3), vp=(5.6, -0.3))
# JLCPCB SMT tooling holes (Economic PCBA requires them): 1.152 mm NPTH, 0.148 mm mask expansion, see tooling_hole.py
for i in range(3):
    comp("TH%d" % (i + 1), "MountingHole", "tooling", "ToolingHole_JLC_1.152mm_NPTH", "", "", (59, 68.5 + 3 * i, 0), {},
         bom=False, rp=(2.4, -0.3), vp=(6.2, -0.3))

# ------------------------------------------------------------ power flags (ERC: nets driven from the connector)
PWR_FLAGS = [("VBUS", (49, 18.5)), ("GND", (55.5, 18.5))]

# ------------------------------------------------------------ frames and notes
FRAMES = [
    ("USB-C receptacle, CC pull-downs, ESD", (5, 5, 46, 33)),
    ("3.3 V regulator, power LED", (47, 5, 79, 24)),
    ("BOOT button (ROM USB bootloader)", (80, 5, 112, 24)),
    ("FSR inputs: one JST GH 2-pin connector per finger", (47, 25, 112, 47)),
    ("Microcontroller", (5, 35, 46, 77)),
    ("Status LED", (47, 48, 69, 63)),
    ("Test pads (bottom side, not assembled)", (70, 48, 112, 63)),
    ("Holes (not assembled)", (47, 65, 69, 77)),
]
TEXTS = [
    ((6.5, 29.6), "CC1 and CC2 each need their own 5.1k (Rd): the CH32X035 has none.\n"
                  "D+/D- go straight to U1: no series resistors; U1 switches on its own 1.5k D+ pull-up.\n"
                  "SRV05-4 clamps D+, D- and VBUS right behind the receptacle.", 1.27),
    ((48.5, 21.6), "XC6206: 200 mA, +-2 % (VDD >= 3.23 V).", 1.27),
    ((81.5, 14.5), "Hold BOOT while plugging in: the ROM reads D+ high at\npower-up and stays in its USB bootloader "
                   "(4348/1a86:55e0).\nPressed: D+ = 3.3 V x 15k / (15k + 5.1k) = 2.5 V (host 15k).\n"
                   "R3 sits on the D+ trace: the open button adds no stub.\nNo RESET button: re-plug, or send REBOOT.", 1.27),
    ((48.5, 40.6), "Each FSR hangs between +3V3 and Fn_IN. +3V3 is also the ADC reference (VDD), so\n"
                 "f = 65520 x 22k / (22k + R_FSR) is ratiometric. 22k x 100n: corner >= 72 Hz; the 100n also\n"
                 "feeds the ADC's sample capacitor. F1..F4 = PA0, PA1, PA4, PA5 = ADC 0, 1, 4, 5 (avoids the\n"
                 "channel 3/7/11 lot erratum). FSRs are not polarised.", 1.27),
    ((6.5, 66), "VDD: C3 100n at pins 16/15, C9 10u where +3V3 enters (C2 10u is at the regulator).\n"
                "PC3 may be the RST pin (factory option byte): 10k pull-up and 100n only, never an FSR.\n"
                "PC10/PC11 are bonded to UDP/UDM inside the F7P6: the firmware never drives them.\n"
                "Spare: PA6, PA7, PB1, PC1, PC14, PC15 (CC1/CC2 PHY unused, CC handled by R1/R2).\n"
                "SDI debug (DIO/DCK) and UART2 (TX/RX) are bottom-side test pads; flashing\n"
                "never needs them (ROM USB bootloader).", 1.27),
]
