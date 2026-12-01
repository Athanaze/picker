"""Single source of truth for the fsr_usb_stm32g431 (Rev-B) circuit.

Used by gen_sch.py, check_net.py, layout.py, easyeda_cache.py, jlc_rot.py.
Schematic paper: A3 landscape (420 x 297 mm -> ~165 x 116 grid units of 2.54 mm).
"""
G = 2.54
LIB = "fsr_usb_stm32g431"

C = []


def comp(ref, sym, value, fp, lcsc, mpn, at, pins, **kw):
    C.append(dict(ref=ref, sym=sym, value=value, fp=fp, lcsc=lcsc, mpn=mpn, at=at, pins=pins, **kw))


def two(ref, sym, value, fp, lcsc, mpn, at, n1, n2, **kw):
    comp(ref, sym, value, fp, lcsc, mpn, at, {"1": n1, "2": n2}, **kw)


R0402, R0603 = "R_0402_1005Metric", "R_0603_1608Metric"
C0402, C0603 = "C_0402_1005Metric", "C_0603_1608Metric"
W2 = {"1", "2"}
WIRES, LABELS, POWER = [], [], []

# ============================================================ 1. USB-C, CC, ESD   frame x 4..46, y 4..32
usb = {p: "VBUS" for p in ("A4", "A9", "B4", "B9")}
usb.update({p: "GND" for p in ("A1", "A12", "B1", "B12", "SH")})
usb.update({"A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM",
            "A8": "NC", "B8": "NC"})
comp("J5", "USB_C_Receptacle_USB2.0_16P", "USB-C 16P",
     "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", "C2765186", "TYPE-C 16PIN 2MD(073)",
     (12, 16, 0), usb, wired={"A4", "A9", "B4", "B9", "A5", "B5"}, rp=(-7.6, -18.6), vp=(-3.6, -18.6))
WIRES += [["J5.A4", (20, 10), (20, 8)], ["J5.B5", (23, 13), "R2.1"], ["J5.A5", (26, 12), "R1.1"]]
POWER += [("VBUS", (20, 8), 90)]
LABELS += [("CC1", (19, 12), 0), ("CC2", (19, 13), 0)]
two("R2", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (23, 16.5, 0), "CC2", "GND", wired={"1"})
two("R1", "R", "5.1k", R0402, "C25905", "0402WGF5101TCE", (26, 16.5, 0), "CC1", "GND", wired={"1"})
# SRV05-4 symmetric TVS: IO1=USB_DM (left), IO4=USB_DP (right) for zero-crossover routing to U1 pins 33/34
comp("D1", "SRV05-4", "SRV05-4", "SOT-23-6", "C7420376", "SRV05-4", (37, 20, 0),
     {"1": "USB_DM", "6": "USB_DP", "3": "NC", "4": "NC", "5": "VBUS", "2": "GND"}, rp=(2.8, -11.6), vp=(6.0, -11.6))

# ============================================================ 2. 3.3 V LDO & VBUS/2 monitor   frame x 48..96, y 4..32
comp("U2", "XC6206PxxxMR", "XC6206P332MR", "SOT-23-3", "C5446", "XC6206P332MR-G", (60, 11, 0),
     {"3": "VBUS", "2": "+3V3", "1": "GND"}, wired={"2", "3"}, rp=(-4.2, -5.2), vp=(-4.2, -3.1))
two("C1", "C", "10u", C0603, "C19702", "CL10A106KP8NNNC", (53, 12.5, 0), "VBUS", "GND", wired={"1"})
two("C2", "C", "10u", C0603, "C19702", "CL10A106KP8NNNC", (67, 12.5, 0), "+3V3", "GND", wired={"1"},
    note="LDO output capacitor, at U2")
WIRES += [[(50, 11), "C1.1", "U2.3"], ["U2.2", "C2.1", (70, 11)]]
POWER += [("VBUS", (50, 11), 90), ("+3V3", (70, 11), 90)]

# VBUS/2 ADC1_IN14 monitor (PB11, FT_a 5V-tolerant): 10k / 10k + 100n
two("R15", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (78, 12, 0), "VBUS", "VBUS_DIV", wired={"2"})
two("R16", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (78, 18.5, 0), "VBUS_DIV", "GND", wired={"1"})
two("C14", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (85, 18.5, 0), "VBUS_DIV", "GND", wired={"1"})
WIRES += [["R15.2", (78, 15.5), "R16.1"], [(78, 15.5), (85, 15.5), "C14.1"], [(85, 15.5), (88, 15.5)]]
LABELS += [("VBUS_DIV", (88, 15.5), 0)]

# ============================================================ 3. BOOT0 (USB-DFU), NRST & LEDs   frame x 98..160, y 4..32
# SW1 -> R4 (1k) -> BOOT0 -> R3 (10k) -> GND. Pressed: 3.3 * 10k/11k = 3.00 V > VIH (2.31 V).
comp("SW1", "SW_Push", "BOOT", "SW_Push_1P1T_XKB_TS-1187A", "C318884", "TS-1187A-B-A-B", (105, 11, 0),
     {"1": "+3V3", "2": "BOOT_SW"}, wired=W2, rp=(-1.6, -3.6), vp=(-1.6, -1.6))
comp("R4", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (114, 11, 90), {"1": "BOOT_SW", "2": "BOOT0"},
     wired=W2, rp=(-1.4, -2.4), vp=(-1.4, 3.2))
two("R3", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (119, 14.5, 0), "BOOT0", "GND", wired={"1"})
WIRES += [[(101, 9), (101, 11), "SW1.1"], ["SW1.2", "R4.1"], ["R4.2", (119, 11), "R3.1"], [(119, 11), (122, 11)]]
POWER += [("+3V3", (101, 9), 90)]
LABELS += [("BOOT_SW", (108.5, 11), 0), ("BOOT0", (122, 11), 0)]

# NRST filter (100n to GND; STM32G4 has permanent internal ~40k pull-up, DS12589 Fig. 27)
two("C4", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (130, 14.5, 0), "NRST", "GND", wired={"1"})
WIRES += [[(127, 11), (130, 11), "C4.1"]]
LABELS += [("NRST", (127, 11), 180)]

# Status LED (Green Basic 0805, PB13, 220R -> ~2.0 mA) and Fault/Crash LED (Red Basic 0603, PB12, 1k -> ~1.3 mA)
two("R5", "R", "220R", R0603, "C22962", "0603WAF2200T5E", (141, 13, 0), "LED_STAT", "LED_STAT_A", wired={"1", "2"})
comp("D2", "LED", "green, STAT", "LED_0805_2012Metric", "C2297", "KT-0805G", (141, 18, 90),
     {"2": "LED_STAT_A", "1": "GND"}, wired={"2"}, rp=(5.6, -0.6), vp=(5.6, 1.5))
WIRES += [[(137, 10), (141, 10), "R5.1"], ["R5.2", "D2.2"]]
LABELS += [("LED_STAT", (137, 10), 180), ("LED_STAT_A", (141, 15.5), 0)]

two("R6", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (152, 13, 0), "LED_FAULT", "LED_FAULT_A", wired={"1", "2"})
comp("D3", "LED", "red, FAULT", "LED_0603_1608Metric", "C2286", "KT-0603R", (152, 18, 90),
     {"2": "LED_FAULT_A", "1": "GND"}, wired={"2"}, rp=(5.6, -0.6), vp=(5.6, 1.5))
WIRES += [[(148, 10), (152, 10), "R6.1"], ["R6.2", "D3.2"]]
LABELS += [("LED_FAULT", (148, 10), 180), ("LED_FAULT_A", (152, 15.5), 0)]

# ============================================================ 4. MCU: STM32G431CBT6 (LQFP-48)   frame x 4..62, y 34..112
mcu = {
    "1": "+3V3",           # VBAT tied to VDD (DS12589 5.1.6)
    "2": "NC",             # PC13
    "3": "NC",             # PC14
    "4": "NC",             # PC15
    "5": "IMU_INT1",       # PF0 / EXTI0 (dedicated EXTI0_IRQn, <2ms impact/jerk stop)
    "6": "IMU_INT2",       # PF1 / EXTI1 (dedicated EXTI1_IRQn, FIFO watermark)
    "7": "NRST",           # PG10-NRST
    "8": "F3_IN",          # PA0 / ADC1_IN1 (Middle FSR)
    "9": "F4_IN",          # PA1 / ADC1_IN2 (Ring FSR)
    "10": "F1_IN",         # PA2 / ADC1_IN3 (Thumb FSR)
    "11": "F2_IN",         # PA3 / ADC1_IN4 (Index FSR)
    "12": "IMU_CS",        # PA4 / SPI1_NSS (GPIO CS)
    "13": "SPI1_SCK",      # PA5 / SPI1_SCK AF5
    "14": "SPI1_MISO",     # PA6 / SPI1_MISO AF5
    "15": "SPI1_MOSI",     # PA7 / SPI1_MOSI AF5
    "16": "MIC_BIAS",      # PB0 / OPAMP3_VINP0 (1.65V mid-rail bias)
    "17": "NC",            # PB1 (OPAMP3_VOUT unused: OPAINTOEN=1 -> ADC2_IN18)
    "18": "MIC_IN",        # PB2 / OPAMP3_VINM0 (AC-coupled mic inverting PGA input)
    "19": "GND",           # VSSA
    "20": "+3V3",          # VREF+ (tied to VDDA = +3V3 for ratiometric FSR)
    "21": "+3V3",          # VDDA
    "22": "NC",            # PB10 (OPAMP3_VINM1 unused in PGA_GAIN=01xxx)
    "23": "GND",           # VSS
    "24": "+3V3",          # VDD
    "25": "VBUS_DIV",      # PB11 / ADC12_IN14 (FT_a 5V-tolerant)
    "26": "LED_FAULT",     # PB12 (Red FAULT/CRASH LED)
    "27": "LED_STAT",      # PB13 (Green STAT LED)
    "28": "NC",            # PB14
    "29": "NC",            # PB15
    "30": "NC",            # PA8
    "31": "NC",            # PA9 (kept NC so UCPD1_DBCC1 dead-battery PD stays off)
    "32": "NC",            # PA10 (kept NC so UCPD1_DBCC2 dead-battery PD stays off)
    "33": "USB_DM",        # PA11 / USB_DM
    "34": "USB_DP",        # PA12 / USB_DP
    "35": "GND",           # VSS
    "36": "+3V3",          # VDD
    "37": "SWDIO",         # PA13 / SWDIO
    "38": "SWCLK",         # PA14 / SWCLK
    "39": "I2C1_SCL",      # PA15 / I2C1_SCL AF4 (Qwiic DNP)
    "40": "NC",            # PB3
    "41": "NC",            # PB4
    "42": "NC",            # PB5
    "43": "UART1_TX",      # PB6 / USART1_TX AF7 (bottom TP4)
    "44": "I2C1_SDA",      # PB7 / I2C1_SDA AF4 (Qwiic DNP)
    "45": "BOOT0",         # PB8-BOOT0 (nSWBOOT0=1 factory default -> ROM USB-DFU)
    "46": "NC",            # PB9
    "47": "GND",           # VSS
    "48": "+3V3",          # VDD
}
comp("U1", "STM32G431CBT6", "STM32G431CBT6", "LQFP-48_7x7mm_P0.5mm", "C529355", "STM32G431CBT6",
     (30, 62, 0), mcu, wired={"1", "24", "36", "48", "21", "20", "23", "35", "47", "19"},
     rp=(-22.86, -46.5), vp=(-22.86, -43.5))
WIRES += [
    ["U1.1", (25, 45), (35, 45)],
    ["U1.24", (27, 45)], ["U1.36", (29, 45)], ["U1.48", (31, 45)], ["U1.21", (33, 45)], ["U1.20", (35, 45)],
    [(30, 45), (30, 43)],
    ["U1.23", (27, 79), (33, 79)],
    ["U1.35", (29, 79)], ["U1.47", (31, 79)], ["U1.19", (33, 79)],
    [(30, 79), (30, 81)],
]
POWER += [("+3V3", (30, 43), 90), ("GND", (30, 81), 270)]

# MCU Decoupling bank (DS12589 Fig. 16: 100n per VDD/VBAT pair + 10u bulk + 100n & 1u on VDDA/VREF+)
for idx, (ref, val, fp, lc, mpn, note) in enumerate([
    ("C3",  "10u",  C0603, "C19702", "CL10A106KP8NNNC", "MCU VDD bulk (>=4.7u)"),
    ("C9",  "100n", C0402, "C1525",  "CL05B104KO5NNNC", "at U1 VDD48/VSS47 & VBAT1"),
    ("C10", "100n", C0402, "C1525",  "CL05B104KO5NNNC", "at U1 VDD24/VSS23"),
    ("C11", "100n", C0402, "C1525",  "CL05B104KO5NNNC", "at U1 VDD36/VSS35"),
    ("C12", "100n", C0402, "C1525",  "CL05B104KO5NNNC", "at U1 VDDA21/VREF+20/VSSA19"),
    ("C13", "1u",   C0402, "C52923", "CL05A105KA5NQNC", "at U1 VDDA21/VREF+20/VSSA19"),
]):
    cx = 10 + 8 * idx
    two(ref, "C", val, fp, lc, mpn, (cx, 91, 0), "+3V3", "GND", note=note)

# ============================================================ 5. 4x FSR400B Channels + 220R Short Protection   frame x 64..160, y 34..60
FINGER = {1: "thumb", 2: "index", 3: "middle", 4: "ring"}
V33PIN = {1: "1", 2: "2", 3: "1", 4: "2"}
for n in range(1, 5):
    gx = 67 + 23 * (n - 1)
    net = "F%d_IN" % n
    vnet = "F%d_V33" % n
    vp, ip = V33PIN[n], "2" if V33PIN[n] == "1" else "1"
    sym_at = (gx, 41, 0) if vp == "1" else (gx, 42, 180)
    comp("J%d" % n, "Conn_01x02", "F%d %s" % (n, FINGER[n]), "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC",
         "C53151897", "HC-GH1.25-2PWT", sym_at, {vp: vnet, ip: net}, mirror=(vp == "1"), wired=W2,
         rp=(-1.0, -2.0) if vp == "1" else (-1.0, -4.54), vp=(-3.2, 5.0) if vp == "1" else (-3.2, 2.46))
    # 220R series short-circuit limiter on each finger's +3V3 pin (15 mA max dead short, <1% divider shift)
    # rot=270 puts pin 2 (Fn_V33) on the left facing J_n, and pin 1 (+3V3) on the right
    comp("R%d" % (10 + n), "R", "220R", R0603, "C22962", "0603WAF2200T5E", (gx + 9, 41, 270),
         {"1": "+3V3", "2": vnet}, wired={"2"}, rp=(-1.6, -2.2), vp=(-1.6, 3.0),
         note="Finger %d +3V3 short-circuit limiter (15 mA max)" % n)
    two("R%d" % (6 + n), "R", "22k", R0603, "C31850", "0603WAF2202T5E", (gx + 6, 47.5, 0), net, "GND", wired={"1"})
    two("C%d" % (4 + n), "C", "100n", C0603, "C14663", "CC0603KRX7R9BB104", (gx + 11, 47.5, 0), net, "GND", wired={"1"})
    WIRES += [
        ["J%d.%s" % (n, vp), "R%d.2" % (10 + n)],
        ["J%d.%s" % (n, ip), (gx + 6, 42), (gx + 6, 44), "R%d.1" % (6 + n)],
        [(gx + 6, 44), (gx + 11, 44), "C%d.1" % (4 + n)],
        [(gx + 11, 44), (gx + 14, 44)],
    ]
    LABELS += [(vnet, (gx + 4.5, 41), 0), (net, (gx + 14, 44), 0)]

# ============================================================ 6. Tier 2: 6-Axis IMU (LSM6DSVETR, SPI1)   frame x 64..116, y 61..88
imu_pins = {
    "12": "IMU_CS", "13": "SPI1_SCK", "14": "SPI1_MOSI", "1": "SPI1_MISO",
    "4": "IMU_INT1", "9": "IMU_INT2",
    "2": "GND", "3": "GND", "6": "GND", "7": "GND",
    "8": "+3V3", "5": "+3V3",
    "10": "NC", "11": "NC",
}
comp("U3", "LSM6DSVETR", "LSM6DSVETR", "ST_LGA-14L_2.5x3.0mm_P0.5mm", "C41785564", "LSM6DSVETR",
     (81, 73, 0), imu_pins, wired={"5", "8", "6", "7", "2", "3"}, rp=(-12.7, -15.5), vp=(4.5, -15.5),
     note="Drop-in budget alt: LSM6DSVQTR (C17496470), exact same LGA-14L footprint & pinout")
WIRES += [
    ["U3.8", (80, 65.5), (82, 65.5), "U3.5"], [(81, 65.5), (81, 64)],
    ["U3.6", (80, 80.5), (82, 80.5), "U3.7"], [(81, 80.5), (81, 81.5)],
    ["U3.2", (89, 71), (89, 72), "U3.3"], [(89, 72), (89, 74)],
]
POWER += [("+3V3", (81, 64), 90), ("GND", (81, 81.5), 270), ("GND", (89, 74), 270)]
two("R17", "R", "10k", R0402, "C25744", "0402WGF1002TCE", (98, 70, 0), "+3V3", "IMU_CS", note="SPI CS pull-up")
two("C15", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (105, 70, 0), "+3V3", "GND", note="at U3 pin 8 VDD")
two("C16", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (111, 70, 0), "+3V3", "GND", note="at U3 pin 5 VDD_IO")

# ============================================================ 7. Tier 3: Top-Port Analog MEMS Mic (ZTS6216 -> RC AA -> OPAMP3 -> ADC2)   frame x 118..160, y 61..88
comp("MK1", "ZTS6216", "ZTS6216", "MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm", "C481302", "ZTS6216",
     (123.5, 75, 0), {"4": "MIC_VDD", "1": "MIC_RAW", "2": "GND", "3": "GND"}, wired={"4", "1", "2", "3"},
     rp=(-7.6, -8.5), vp=(0.0, -8.5))
comp("R18", "R", "220R", R0603, "C22962", "0603WAF2200T5E", (123.5, 65.5, 90), {"1": "+3V3", "2": "MIC_VDD"},
     wired={"2"}, rp=(-1.6, -2.2), vp=(-1.6, 3.0), note="MIC_VDD RC supply filter")
two("C18", "C", "1u", C0402, "C52923", "CL05A105KA5NQNC", (132, 68, 0), "MIC_VDD", "GND", wired={"1"})
two("C17", "C", "100n", C0402, "C1525", "CL05B104KO5NNNC", (137, 68, 0), "MIC_VDD", "GND", wired={"1"})
comp("R23", "R", "1k", R0402, "C11702", "0402WGF1001TCE", (133, 75, 90), {"1": "MIC_RAW", "2": "MIC_LPF"},
     wired=W2, rp=(-1.0, -2.4), vp=(-1.0, 3.2), note="Analog mic RC anti-aliasing filter series R (reuses C11702)")
two("C21", "C", "10n", C0402, "C15195", "CL05B103KB5NNNC", (137, 78, 0), "MIC_LPF", "GND", wired={"1"},
    note="Analog mic RC anti-aliasing filter shunt C (f_LP ~14.1 kHz w/ R23 + Z_out)")
comp("C19", "C", "1u", C0402, "C52923", "CL05A105KA5NQNC", (141, 75, 90), {"1": "MIC_LPF", "2": "MIC_IN"},
     wired={"1"}, rp=(-1.0, -3.2), vp=(-1.0, 3.8), note="AC-coupling into OPAMP3_VINM0 (PB2)")
two("R19", "R", "100k", R0402, "C25741", "0402WGF1003TCE", (149, 69, 0), "+3V3", "MIC_BIAS", wired={"2"})
two("R20", "R", "100k", R0402, "C25741", "0402WGF1003TCE", (149, 76, 0), "MIC_BIAS", "GND", wired={"1"})
two("C20", "C", "1u", C0402, "C52923", "CL05A105KA5NQNC", (153.5, 76, 0), "MIC_BIAS", "GND", wired={"1"})
WIRES += [
    ["R18.2", (127.5, 65.5), (132, 65.5), "C18.1"],
    [(132, 65.5), (137, 65.5), "C17.1"],
    [(127.5, 65.5), (127.5, 70), (123.5, 70), "MK1.4"],
    ["MK1.2", (122.5, 79.5), (124.5, 79.5), "MK1.3"], [(123.5, 79.5), (123.5, 80.5)],
    ["MK1.1", "R23.1"],
    ["R23.2", (137, 75), "C19.1"],
    [(137, 75), "C21.1"],
    ["R19.2", (149, 72.5), "R20.1"],
    [(149, 72.5), (153.5, 72.5), "C20.1"],
    [(153.5, 72.5), (155, 72.5)],
]
POWER += [("GND", (123.5, 80.5), 270)]
LABELS += [("MIC_VDD", (126.2, 65.5), 0), ("MIC_RAW", (127.8, 75), 0), ("MIC_LPF", (135.2, 75), 0),
           ("MIC_BIAS", (155, 72.5), 0)]

# ============================================================ 8. Qwiic / STEMMA-QT I2C1 Expansion (DNP)   frame x 64..95, y 89..112
comp("J6", "Conn_01x04_Qwiic", "Qwiic I2C (DNP)", "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC",
     "C53055320", "SH1.0mm-4P-WT", (69, 100, 0),
     {"1": "GND", "2": "+3V3", "3": "I2C1_SDA", "4": "I2C1_SCL", "5": "GND", "6": "GND"},
     wired={"1", "2", "5", "6"}, bom=False, dnp=True, rp=(-6.35, -10.5), vp=(-6.35, 10.5),
     note="DNP on Rev-B (saves 6th Extended fee); Basic 4.7k pull-ups populated")
WIRES += [
    ["J6.2", (75, 99), (75, 95)],
    ["J6.1", (77, 98), (77, 105), "J6.5"], [(77, 105), "J6.6"], [(77, 105), (77, 107)],
]
POWER += [("+3V3", (75, 95), 90), ("GND", (77, 107), 270)]
two("R21", "R", "4.7k", R0402, "C25900", "0402WGF4701TCE", (85, 99, 0), "+3V3", "I2C1_SCL")
two("R22", "R", "4.7k", R0402, "C25900", "0402WGF4701TCE", (91, 99, 0), "+3V3", "I2C1_SDA")

# ============================================================ 9. Bottom SWD/Debug Test Pads   frame x 97..118, y 89..112
TPS = [
    ("TP1", "SWDIO",    "SWDIO", (105, 93)),
    ("TP2", "SWCLK",    "SWCLK", (105, 96)),
    ("TP3", "NRST",     "NRST",  (105, 99)),
    ("TP4", "UART1_TX", "TX",    (105, 102)),
    ("TP5", "+3V3",     "3V3",   (105, 106)),
    ("TP6", "GND",      "GND",   (105, 109)),
]
for ref, net, lab, (x, y) in sorted(TPS):
    pw = net in ("+3V3", "GND")
    comp(ref, "TestPoint", lab, "TestPoint_Pad_D1.0mm", "", "", (x, y, 270), {"1": net}, bom=False,
         wired={"1"} if pw else set(), rp=(5.8, -0.6), vp=(9.8, -0.6))
WIRES += [["TP5.1", (102, 106), (102, 105)], ["TP6.1", (102, 109), (102, 110)]]
POWER += [("+3V3", (102, 105), 90), ("GND", (102, 110), 270)]

# ============================================================ 10. Mechanical Holes   frame x 120..160, y 89..98 (above A3 title block!)
for i in range(3):
    comp("H%d" % (i + 1), "MountingHole", "M2", "MountingHole_2.2mm_M2", "", "", (123 + 12 * i, 94, 0), {},
         bom=False, rp=(2.4, -0.3), vp=(5.6, -0.3))
for i in range(3):
    comp("TH%d" % (i + 1), "MountingHole", "tooling", "ToolingHole_JLC_1.152mm_NPTH", "", "", (123 + 12 * i, 96.5, 0), {},
         bom=False, rp=(2.4, -0.3), vp=(6.2, -0.3))

# ============================================================ Power flags (ERC: nets driven by connectors / RC filter)
PWR_FLAGS = [("VBUS", (50, 21)), ("GND", (56, 21)), ("MIC_VDD", (120, 69.5))]

# ============================================================ Frames and Engineering Notes
FRAMES = [
    ("1. USB-C Receptacle, CC Pull-Downs, ESD", (4, 4, 46, 32)),
    ("2. 3.3 V LDO & VBUS/2 Rail Monitor (Tier 4)", (48, 4, 96, 32)),
    ("3. USB-DFU BOOT0, NRST & Status/Fault LEDs", (98, 4, 160, 32)),
    ("4. MCU: STM32G431CBT6 (LQFP-48, Crystal-less USB FS + CRS)", (4, 34, 62, 112)),
    ("5. Tier 1/4: 4x FSR400B Front End + 220R Short-Circuit Protection", (64, 34, 160, 59)),
    ("6. Tier 2: 6-Axis IMU (LSM6DSVETR, SPI1 + EXTI0/1)", (64, 61, 116, 88)),
    ("7. Tier 3: Analog MEMS Mic (ZTS6216 -> RC AA -> OPAMP3)", (118, 61, 160, 88)),
    ("8. I2C1 Qwiic Expansion (DNP)", (64, 89, 95, 112)),
    ("9. Bottom Debug Pads (DNP)", (97, 89, 118, 112)),
    ("10. Mechanical & Tooling Holes (NPTH)", (120, 89, 160, 98)),
]
TEXTS = [
    ((5.5, 28.5), "CC1/CC2: independent 5.1k Rd to GND. D+/D- straight to U1 PA12/PA11\n"
                  "(crystal-less HSI48 + CRS). SRV05-4 ESD right behind J5.", 1.27),
    ((50, 24.5), "XC6206: 200 mA, +-2%. Even all 4 FSRs dead-shorted draw only\n"
                 "60 mA + 35 mA MCU/IMU/mic = 95 mA (162 mW < 250 mW limit).\n"
                 "VBUS/2 -> PB11 (ADC1_IN14, FT_a 5V-tolerant) + VREFINT + V_TS.", 1.27),
    ((100, 23.5), "STM32G431 factory FLASH_OPTR = 0xFFEFF8AA: nSWBOOT0=1, nBOOT1=1, BOOT_LOCK=0 (AN2606 Pattern 15).\n"
                  "No flash EMPTY check on G431: hold SW1 (BOOT) while plugging USB for BOTH first blank-board\n"
                  "bring-up AND reflashing -> PB8-BOOT0 = 3.00 V > VIH (2.31 V) -> ROM USB-DFU (0483:df11).\n"
                  "No programmer needed. STAT=Green (KT-0805G, Basic), FAULT=Red (KT-0603R, Basic).", 1.27),
    ((6, 100.5), "All 48 pins verified vs ST DS12589 Rev 6 & RM0440 Rev 9.\n"
                 "VREF+ tied to VDDA (+3V3) with 1u+100n -> 100% ratiometric FSRs.\n"
                 "Single CRS-locked 32-bit TIM2 (1 MHz) timestamps FSR, IMU & Audio.\n"
                 "PA9/PA10 kept NC so UCPD1 dead-battery pull-down never triggers.", 1.27),
    ((66, 52.5), "Each finger +3V3 pin has a Basic 220R 0603 limiter: caps cable shorts at 15 mA (49.5 mW < 100 mW),\n"
                 "prevents USB brownout/crosstalk, shifts FSR divider <0.99% (22k/22.22k), enables FAULT_FSR_SHORT (>64k)\n"
                 "& FAULT_FSR_OPEN detection. 22k + 100n (0603, hand-swappable) -> fc >= 72 Hz on ADC1_IN1..IN4.", 1.27),
    ((66, 82.8), "SPI1 (10 MHz, GPIO_SPEED_FREQ_MEDIUM): PA4=CS (+10k PU), PA5..7=SCK/MISO/MOSI.\n"
                 "Mode 1 SPI (DS13476 Table 2): SDx/SCx tied to GND; OCS_Aux/SDO_Aux NC.\n"
                 "INT1 -> PF0 (EXTI0, 4.0 g DUR=2 <1 ms crash latch); INT2 -> PF1 (FIFO).", 1.27),
    ((120, 82.8), "R23 (1k) + C21 (10n) anti-alias LPF (f_LP ~14.1 kHz) blocks 21 kHz PWM & 8 MHz\n"
                  "brush arcs before OPAMP3 (-15/-31/-63x, OPAINTOEN=1 -> ADC2_IN18 @ 256 kSPS\n"
                  "-> 129-tap 8x FIR -> 32 kHz). C19 (1u) AC-couples (f_HP ~15.9 Hz, DC = 1.65 V).", 1.27),
]
