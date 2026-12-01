#!/usr/bin/env python3
"""Build the project-local KiCad 10 library for fsr_usb_stm32g431 (zero external upstream download needed).

    python3 build_lib.py <hardware dir>

Inputs:
  ../fsr_usb_ch32x035/hardware/lib/   proven Rev-A symbols, footprints, and 3D STEP models
  make_models.py                      procedural FreeCAD STEP models for new Rev-B packages
Outputs:
  <hw>/lib/fsr_usb_stm32g431.kicad_sym
  <hw>/lib/fsr_usb_stm32g431.pretty/*.kicad_mod
  <hw>/lib/3dmodels/*.step
"""
import copy, math, os, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexp
from sexp import Sym, S, find, findall, remove

OUT = os.path.abspath(sys.argv[1])
LIB = "fsr_usb_stm32g431"
REVA_LIB = os.path.abspath(os.path.join(OUT, "..", "..", "fsr_usb_ch32x035", "hardware", "lib"))
PRETTY = os.path.join(OUT, "lib", LIB + ".pretty")
M3D = os.path.join(OUT, "lib", "3dmodels")
os.makedirs(PRETTY, exist_ok=True)
os.makedirs(M3D, exist_ok=True)
MODEL_PREFIX = "${KIPRJMOD}/lib/3dmodels/"
GEN = "fsr_usb_stm32g431_build_lib"


def font(size=1.27):
    return S(":effects", S(":font", S(":size", size, size)))


def sprop(name, val, x, y, hide=False, justify=None):
    p = S(":property", name, val, S(":at", x, y, 0), S(":show_name", ":no"), S(":do_not_autoplace", ":no"))
    if hide:
        p.append(S(":hide", ":yes"))
    eff = font()
    if justify:
        eff.append(S(":justify", Sym(justify)))
    p.append(eff)
    return p


def spin(etype, x, y, ang, name, num, length=2.54):
    return S(":pin", Sym(etype), ":line", S(":at", x, y, ang), S(":length", length),
             S(":name", name, font()), S(":number", num, font()))


# ====================================================================== 1. SYMBOLS
revasyms = {s[1]: s for s in findall(sexp.load(os.path.join(REVA_LIB, "fsr_usb_ch32x035.kicad_sym")), "symbol")}
symbols = [copy.deepcopy(revasyms[n]) for n in
           ("R", "C", "LED", "SRV05-4", "USB_C_Receptacle_USB2.0_16P", "SW_Push", "TestPoint", "MountingHole",
            "Conn_01x02", "XC6206PxxxMR", "GND", "+3V3", "VBUS", "PWR_FLAG")]

# 1a) STM32G431CBT6 (LQFP-48, ST DS12589 Rev 6 Figure 8 & Table 12 — all 48 pins verified!)
W, H = 22.86, 38.10  # half-width/height; pins on 2.54 mm grid
L_PINS = [
    # Analog FSR + OPAMP3 + VBUS_DIV + Reset/Boot/SWD (left side, top -> bottom)
    ("8",  "PA0/ADC1_IN1",         "bidirectional"),
    ("9",  "PA1/ADC1_IN2",         "bidirectional"),
    ("10", "PA2/ADC1_IN3",         "bidirectional"),
    ("11", "PA3/ADC1_IN4",         "bidirectional"),
    None,
    ("16", "PB0/OPAMP3_VINP0",     "bidirectional"),
    ("18", "PB2/OPAMP3_VINM0",     "bidirectional"),
    ("17", "PB1/ADC1_IN12",        "bidirectional"),
    ("22", "PB10/OPAMP3_VINM1",    "bidirectional"),
    ("25", "PB11/ADC12_IN14",      "bidirectional"),
    None,
    ("7",  "PG10-NRST",            "bidirectional"),
    ("45", "PB8-BOOT0",            "bidirectional"),
    None,
    ("37", "PA13/SWDIO",           "bidirectional"),
    ("38", "PA14/SWCLK",           "bidirectional"),
    None,
    ("2",  "PC13",                 "bidirectional"),
    ("3",  "PC14-OSC32_IN",        "bidirectional"),
    ("4",  "PC15-OSC32_OUT",       "bidirectional"),
    ("42", "PB5",                  "bidirectional"),
    ("46", "PB9",                  "bidirectional"),
]
R_PINS = [
    # USB, SPI1 (IMU), EXTI0/1 (IMU), I2C1 (Qwiic), LEDs, Debug UART, Spares (right side, top -> bottom)
    ("34", "PA12/USB_DP",          "bidirectional"),
    ("33", "PA11/USB_DM",          "bidirectional"),
    None,
    ("12", "PA4/IMU_CS",           "bidirectional"),
    ("13", "PA5/SPI1_SCK",         "bidirectional"),
    ("14", "PA6/SPI1_MISO",        "bidirectional"),
    ("15", "PA7/SPI1_MOSI",        "bidirectional"),
    ("5",  "PF0/IMU_INT1",         "bidirectional"),
    ("6",  "PF1/IMU_INT2",         "bidirectional"),
    None,
    ("39", "PA15/I2C1_SCL",        "bidirectional"),
    ("44", "PB7/I2C1_SDA",         "bidirectional"),
    None,
    ("27", "PB13/LED_STAT",        "bidirectional"),
    ("26", "PB12/LED_FAULT",       "bidirectional"),
    ("43", "PB6/USART1_TX",        "bidirectional"),
    None,
    ("28", "PB14",                 "bidirectional"),
    ("29", "PB15",                 "bidirectional"),
    ("30", "PA8",                  "bidirectional"),
    ("31", "PA9",                  "bidirectional"),
    ("32", "PA10",                 "bidirectional"),
    ("40", "PB3",                  "bidirectional"),
    ("41", "PB4",                  "bidirectional"),
]
TOP_PINS = [
    ("1",  "VBAT",  -12.70),
    ("24", "VDD",   -7.62),
    ("36", "VDD",   -2.54),
    ("48", "VDD",    2.54),
    ("21", "VDDA",   7.62),
    ("20", "VREF+", 12.70),
]
BOT_PINS = [
    ("23", "VSS",  -7.62),
    ("35", "VSS",  -2.54),
    ("47", "VSS",   2.54),
    ("19", "VSSA",  7.62),
]

g4_pins = []
y_top = 29.21
for i, p in enumerate(L_PINS):
    if p:
        g4_pins.append(spin(p[2], -(W + 2.54), round(y_top - 2.54 * i, 4), 0, p[1], p[0]))
for i, p in enumerate(R_PINS):
    if p:
        g4_pins.append(spin(p[2], W + 2.54, round(y_top - 2.54 * i, 4), 180, p[1], p[0]))
for num, nm, px in TOP_PINS:
    g4_pins.append(spin("power_in", px, H + 2.54, 270, nm, num))
for num, nm, px in BOT_PINS:
    g4_pins.append(spin("power_in", px, -(H + 2.54), 90, nm, num))
assert len(g4_pins) == 48, f"Expected 48 MCU pins, got {len(g4_pins)}"
assert sorted(int(find(p, "number")[1]) for p in g4_pins) == list(range(1, 49))

mcu_sym = S(":symbol", "STM32G431CBT6", S(":pin_names", S(":offset", 1.016)),
            S(":exclude_from_sim", ":no"), S(":in_bom", ":yes"), S(":on_board", ":yes"), S(":in_pos_files", ":yes"),
            S(":duplicate_pin_numbers_are_jumpers", ":no"),
            sprop("Reference", "U", -W, H + 1.27, justify="left"),
            sprop("Value", "STM32G431CBT6", -W + 6.35, H + 1.27, justify="left"),
            sprop("Footprint", LIB + ":LQFP-48_7x7mm_P0.5mm", 0, 0, hide=True),
            sprop("Datasheet", "https://www.st.com/resource/en/datasheet/stm32g431cb.pdf", 0, 0, hide=True),
            sprop("Description", "STM32G431CBT6: 170 MHz Cortex-M4F, 128 KB Flash, 32 KB SRAM, crystal-less USB FS + ROM DFU, dual 12-bit 4 MSPS ADCs, 3x OPAMP PGA, LQFP-48", 0, 0, hide=True),
            S(":symbol", "STM32G431CBT6_0_1",
              S(":rectangle", S(":start", -W, H), S(":end", W, -H),
                S(":stroke", S(":width", 0.254), S(":type", ":default")), S(":fill", S(":type", ":background")))),
            S(":symbol", "STM32G431CBT6_1_1", *g4_pins),
            S(":embedded_fonts", ":no"))

# 1b) LSM6DSVETR (ST LGA-14L, DS13476 Table 2 — all 14 pins verified!)
IW, IH = 12.70, 13.97
imu_pins = [
    # Left: SPI1 + INT1/INT2
    spin("input",         -(IW + 2.54),  10.16, 0,   "CS",      "12"),
    spin("input",         -(IW + 2.54),   7.62, 0,   "SCL/SPC", "13"),
    spin("bidirectional", -(IW + 2.54),   5.08, 0,   "SDA/SDI", "14"),
    spin("output",        -(IW + 2.54),   2.54, 0,   "SDO/SA0", "1"),
    spin("output",        -(IW + 2.54),  -2.54, 0,   "INT1",    "4"),
    spin("output",        -(IW + 2.54),  -5.08, 0,   "INT2",    "9"),
    # Right: Mode 1 tied / Aux NC
    spin("input",          (IW + 2.54),   5.08, 180, "SDx",     "2"),
    spin("input",          (IW + 2.54),   2.54, 180, "SCx",     "3"),
    spin("passive",        (IW + 2.54),  -2.54, 180, "OCS_Aux", "10"),
    spin("passive",        (IW + 2.54),  -5.08, 180, "SDO_Aux", "11"),
    # Top: VDD, VDD_IO
    spin("power_in", -2.54,  (IH + 2.54), 270, "VDD",    "8"),
    spin("power_in",  2.54,  (IH + 2.54), 270, "VDD_IO", "5"),
    # Bottom: GND x2
    spin("power_in", -2.54, -(IH + 2.54),  90, "GND",    "6"),
    spin("power_in",  2.54, -(IH + 2.54),  90, "GND",    "7"),
]
assert len(imu_pins) == 14 and sorted(int(find(p, "number")[1]) for p in imu_pins) == list(range(1, 15))
imu_sym = S(":symbol", "LSM6DSVETR", S(":pin_names", S(":offset", 1.016)),
            S(":exclude_from_sim", ":no"), S(":in_bom", ":yes"), S(":on_board", ":yes"), S(":in_pos_files", ":yes"),
            S(":duplicate_pin_numbers_are_jumpers", ":no"),
            sprop("Reference", "U", -IW, IH + 1.27, justify="left"),
            sprop("Value", "LSM6DSVETR", 1.27, IH + 1.27, justify="left"),
            sprop("Footprint", LIB + ":ST_LGA-14L_2.5x3.0mm_P0.5mm", 0, 0, hide=True),
            sprop("Datasheet", "https://www.st.com/resource/en/datasheet/lsm6dsv.pdf", 0, 0, hide=True),
            sprop("Description", "ST LSM6DSVETR 6-axis IMU (±16g, ±4000 dps, 7.68 kHz ODR, SPI/I2C, LGA-14L 2.5x3.0 mm; footprint drop-in: LSM6DSVQTR)", 0, 0, hide=True),
            S(":symbol", "LSM6DSVETR_0_1",
              S(":rectangle", S(":start", -IW, IH), S(":end", IW, -IH),
                S(":stroke", S(":width", 0.254), S(":type", ":default")), S(":fill", S(":type", ":background")))),
            S(":symbol", "LSM6DSVETR_1_1", *imu_pins),
            S(":embedded_fonts", ":no"))

# 1c) ZTS6216 Top-Port Analog MEMS Microphone (SMD-4P: 1=OUT, 2=GND, 3=GND, 4=VDD)
MW, MH = 7.62, 6.35
mic_pins = [
    spin("power_in",  0,          MH + 2.54,  270, "VDD", "4"),
    spin("output",    MW + 2.54,  0,          180, "OUT", "1"),
    spin("power_in", -2.54,     -(MH + 2.54),  90, "GND", "2"),
    spin("power_in",  2.54,     -(MH + 2.54),  90, "GND", "3"),
]
mic_sym = S(":symbol", "ZTS6216", S(":pin_names", S(":offset", 1.016)),
            S(":exclude_from_sim", ":no"), S(":in_bom", ":yes"), S(":on_board", ":yes"), S(":in_pos_files", ":yes"),
            S(":duplicate_pin_numbers_are_jumpers", ":no"),
            sprop("Reference", "MK", -MW, MH + 1.27, justify="left"),
            sprop("Value", "ZTS6216", 0, MH + 1.27, justify="left"),
            sprop("Footprint", LIB + ":MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm", 0, 0, hide=True),
            sprop("Datasheet", "https://www.lcsc.com/datasheet/lcsc_datasheet_2003161906_ZILLTEK-ZTS6216_C481302.pdf", 0, 0, hide=True),
            sprop("Description", "ZillTek ZTS6216 top-port analog MEMS microphone, 65 dBA SNR, -38 dBV, 1.5-3.6 V, SMD-4P 2.75x1.85 mm", 0, 0, hide=True),
            S(":symbol", "ZTS6216_0_1",
              S(":rectangle", S(":start", -MW, MH), S(":end", MW, -MH),
                S(":stroke", S(":width", 0.254), S(":type", ":default")), S(":fill", S(":type", ":background")))),
            S(":symbol", "ZTS6216_1_1", *mic_pins),
            S(":embedded_fonts", ":no"))

# 1d) Conn_01x04_Qwiic (4 signal pins + 2 shield/mounting tabs 5, 6)
QW, QH = 6.35, 8.89
q_pins = [
    spin("passive", QW + 2.54,  5.08, 180, "GND", "1"),
    spin("passive", QW + 2.54,  2.54, 180, "3V3", "2"),
    spin("passive", QW + 2.54,  0.00, 180, "SDA", "3"),
    spin("passive", QW + 2.54, -2.54, 180, "SCL", "4"),
    spin("passive", QW + 2.54, -5.08, 180, "MP1", "5"),
    spin("passive", QW + 2.54, -7.62, 180, "MP2", "6"),
]
qwiic_sym = S(":symbol", "Conn_01x04_Qwiic", S(":pin_names", S(":offset", 1.016)),
              S(":exclude_from_sim", ":no"), S(":in_bom", ":yes"), S(":on_board", ":yes"), S(":in_pos_files", ":yes"),
              S(":duplicate_pin_numbers_are_jumpers", ":no"),
              sprop("Reference", "J", -QW, QH + 1.27, justify="left"),
              sprop("Value", "Qwiic_I2C", -QW, -(QH + 1.27), justify="left"),
              sprop("Footprint", LIB + ":JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC", 0, 0, hide=True),
              sprop("Datasheet", "", 0, 0, hide=True),
              sprop("Description", "JST SH 1.0 mm 4-pin Qwiic/STEMMA-QT I2C expansion connector (DNP on Rev-B)", 0, 0, hide=True),
              S(":symbol", "Conn_01x04_Qwiic_0_1",
                S(":rectangle", S(":start", -QW, QH), S(":end", QW, -QH),
                  S(":stroke", S(":width", 0.254), S(":type", ":default")), S(":fill", S(":type", ":background")))),
              S(":symbol", "Conn_01x04_Qwiic_1_1", *q_pins),
              S(":embedded_fonts", ":no"))

symbols = [mcu_sym, imu_sym, mic_sym, qwiic_sym] + symbols
lib = S(":kicad_symbol_lib", S(":version", 20251024), S(":generator", GEN), S(":generator_version", "10.0"), *symbols)
sexp.save(lib, os.path.join(OUT, "lib", LIB + ".kicad_sym"))
print("symbols:", [s[1] for s in symbols])


# ====================================================================== 2. FOOTPRINTS
def widen_silk(node, minw=0.15):
    for x in node:
        if isinstance(x, list):
            if x and x[0] in ("fp_line", "fp_arc", "fp_circle", "fp_rect", "fp_poly"):
                lay, st = find(x, "layer"), find(x, "stroke")
                if lay and lay[1] in ("F.SilkS", "B.SilkS") and st:
                    w = find(st, "width")
                    if w and w[1] < minw:
                        w[1] = minw
            widen_silk(x, minw)


def save_fp(fp, name):
    fp[1] = name
    g = find(fp, "generator")
    if g:
        g[1] = GEN
    widen_silk(fp)
    sexp.save(fp, os.path.join(PRETTY, name + ".kicad_mod"))


def fprop(name, val, x, y, layer, hide=False):
    p = S(":property", name, val, S(":at", x, y, 0), S(":layer", layer))
    if hide:
        p.append(S(":hide", ":yes"))
    p.append(S(":effects", S(":font", S(":size", 1, 1), S(":thickness", 0.15))))
    return p


def fp_rect(x0, y0, x1, y1, layer, w=0.1):
    return S(":fp_rect", S(":start", round(x0, 4), round(y0, 4)), S(":end", round(x1, 4), round(y1, 4)),
             S(":stroke", S(":width", w), S(":type", ":solid")), S(":fill", ":no"), S(":layer", layer))


def fp_line(x0, y0, x1, y1, layer, w=0.15):
    return S(":fp_line", S(":start", round(x0, 4), round(y0, 4)), S(":end", round(x1, 4), round(y1, 4)),
             S(":stroke", S(":width", w), S(":type", ":solid")), S(":layer", layer))


def fp_dot(x, y, r, layer, fill=True):
    return S(":fp_circle", S(":center", round(x, 4), round(y, 4)), S(":end", round(x + r, 4), round(y, 4)),
             S(":stroke", S(":width", 0.12), S(":type", ":solid")), S(":fill", Sym("yes" if fill else "no")),
             S(":layer", layer))


def smd_pad(num, x, y, w, h, shape="roundrect", rratio=0.25, paste_margin=None):
    p = S(":pad", str(num), ":smd", Sym(shape), S(":at", round(x, 4), round(y, 4)),
          S(":size", round(w, 4), round(h, 4)), S(":layers", "F.Cu", "F.Mask", "F.Paste"))
    if shape == "roundrect":
        p.append(S(":roundrect_rratio", rratio))
    if paste_margin is not None:
        p.append(S(":solder_paste_margin", paste_margin))
    return p


def model_node(fname, offset=(0, 0, 0), rot=(0, 0, 0)):
    return S(":model", MODEL_PREFIX + fname, S(":offset", S(":xyz", *offset)),
             S(":scale", S(":xyz", 1, 1, 1)), S(":rotate", S(":xyz", *rot)))


# 2a) Copy all proven Rev-A footprints & their 3D models
REUSE = (
    "R_0402_1005Metric", "R_0603_1608Metric", "C_0402_1005Metric", "C_0603_1608Metric",
    "LED_0603_1608Metric", "SOT-23-3", "SOT-23-6", "SW_Push_1P1T_XKB_TS-1187A",
    "USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073", "JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC",
    "MountingHole_2.2mm_M2", "TestPoint_Pad_D1.0mm",
)
for name in REUSE:
    fp = sexp.load(os.path.join(REVA_LIB, "fsr_usb_ch32x035.pretty", name + ".kicad_mod"))
    m = find(fp, "model")
    if m:
        mf = m[1].split("/")[-1]
        shutil.copy(os.path.join(REVA_LIB, "3dmodels", mf), os.path.join(M3D, mf))
    save_fp(fp, name)

# 2b) Tooling hole
import tooling_hole
tooling_hole.write(OUT)

# 2c) Generate 3D STEP models for new Rev-B components via FreeCAD
here = os.path.dirname(os.path.abspath(__file__))
if shutil.which("freecadcmd"):
    subprocess.run(["freecadcmd", "-c", "import sys; sys.argv=['x', %r]; exec(open(%r).read())"
                    % (M3D, os.path.join(here, "make_models.py"))], check=True, capture_output=True)
else:
    print("WARNING: freecadcmd not found; new 3D models skipped")

# 2d) LQFP-48_7x7mm_P0.5mm (STM32G431CBT6, ST DS12589 Table 92; matches EasyEDA C529355 at offset=270 deg, 0.000 mm err)
lqfp_pads = []
for i in range(12):  # 1..12 left edge top->bottom
    lqfp_pads.append(smd_pad(1 + i, -4.25, -2.75 + 0.5 * i, 1.50, 0.27, "oval"))
for i in range(12):  # 13..24 bottom edge left->right
    lqfp_pads.append(smd_pad(13 + i, -2.75 + 0.5 * i, 4.25, 0.27, 1.50, "oval"))
for i in range(12):  # 25..36 right edge bottom->top
    lqfp_pads.append(smd_pad(25 + i, 4.25, 2.75 - 0.5 * i, 1.50, 0.27, "oval"))
for i in range(12):  # 37..48 top edge right->left
    lqfp_pads.append(smd_pad(37 + i, 2.75 - 0.5 * i, -4.25, 0.27, 1.50, "oval"))
lqfp = S(":footprint", "LQFP-48_7x7mm_P0.5mm", S(":version", 20260206), S(":generator", GEN),
         S(":generator_version", "10.0"), S(":layer", "F.Cu"),
         S(":descr", "LQFP-48 7x7 mm pitch 0.50 mm (ST DS12589; matches JLCPCB C529355 at rotation offset 270 deg)"),
         S(":tags", "LQFP48 7x7 P0.50 STM32G431CBT6"),
         fprop("Reference", "U**", 0, -5.8, "F.SilkS"),
         fprop("Value", "LQFP-48_7x7mm_P0.5mm", 0, 5.8, "F.Fab"),
         fprop("Datasheet", "", 0, 0, "F.Fab", hide=True),
         fprop("Description", "", 0, 0, "F.Fab", hide=True),
         S(":attr", ":smd"), S(":duplicate_pad_numbers_are_jumpers", ":no"),
         fp_rect(-3.5, -3.5, 3.5, 3.5, "F.Fab", 0.1),
         fp_dot(-2.8, -2.8, 0.30, "F.Fab"),
         # Corner silkscreen ticks clear of all pads
         fp_line(-3.4, -3.4, -3.4, -3.15, "F.SilkS"), fp_line(-3.4, -3.4, -3.15, -3.4, "F.SilkS"),
         fp_line(3.4, -3.4, 3.4, -3.15, "F.SilkS"), fp_line(3.4, -3.4, 3.15, -3.4, "F.SilkS"),
         fp_line(3.4, 3.4, 3.4, 3.15, "F.SilkS"), fp_line(3.4, 3.4, 3.15, 3.4, "F.SilkS"),
         fp_line(-3.4, 3.4, -3.4, 3.15, "F.SilkS"), fp_line(-3.4, 3.4, -3.15, 3.4, "F.SilkS"),
         fp_dot(-3.75, -3.75, 0.22, "F.SilkS"),
         fp_rect(-5.15, -5.15, 5.15, 5.15, "F.CrtYd", 0.05),
         *lqfp_pads,
         model_node("LQFP-48_7x7mm_P0.5mm.step"),
         S(":embedded_fonts", ":no"))
save_fp(lqfp, "LQFP-48_7x7mm_P0.5mm")

# 2e) ST_LGA-14L_2.5x3.0mm_P0.5mm (LSM6DSVETR C41785564 & LSM6DSVQTR C17496470 — exact ST TN0018 & EasyEDA origin!)
lga_coords = [
    ("1",  -1.2620, -0.7500, 0.675, 0.280),
    ("2",  -1.2620, -0.2500, 0.675, 0.280),
    ("3",  -1.2620,  0.2500, 0.675, 0.280),
    ("4",  -1.2620,  0.7500, 0.675, 0.280),
    ("5",  -0.5000,  1.0124, 0.280, 0.675),
    ("6",   0.0000,  1.0124, 0.280, 0.675),
    ("7",   0.5000,  1.0124, 0.280, 0.675),
    ("8",   1.2620,  0.7500, 0.675, 0.280),
    ("9",   1.2620,  0.2500, 0.675, 0.280),
    ("10",  1.2620, -0.2500, 0.675, 0.280),
    ("11",  1.2620, -0.7500, 0.675, 0.280),
    ("12",  0.5000, -1.0124, 0.280, 0.675),
    ("13",  0.0000, -1.0124, 0.280, 0.675),
    ("14", -0.5000, -1.0124, 0.280, 0.675),
]
lga = S(":footprint", "ST_LGA-14L_2.5x3.0mm_P0.5mm", S(":version", 20260206), S(":generator", GEN),
        S(":generator_version", "10.0"), S(":layer", "F.Cu"),
        S(":descr", "ST LGA-14L 3.0x2.5 mm P0.50 mm (LSM6DSVETR C41785564 / LSM6DSVQTR C17496470; exact EasyEDA origin, offset 0 deg)"),
        S(":tags", "LGA14 LSM6DSV IMU"),
        fprop("Reference", "U**", 0, -2.2, "F.SilkS"),
        fprop("Value", "ST_LGA-14L_2.5x3.0mm_P0.5mm", 0, 2.2, "F.Fab"),
        fprop("Datasheet", "", 0, 0, "F.Fab", hide=True),
        fprop("Description", "", 0, 0, "F.Fab", hide=True),
        S(":attr", ":smd"), S(":duplicate_pad_numbers_are_jumpers", ":no"),
        fp_rect(-1.50, -1.25, 1.50, 1.25, "F.Fab", 0.1),
        fp_dot(-1.05, -0.75, 0.18, "F.Fab"),
        fp_line(-1.60, -1.35, -0.95, -1.35, "F.SilkS"), fp_line(-1.60, -1.35, -1.60, -1.10, "F.SilkS"),
        fp_line(1.60, -1.35, 0.95, -1.35, "F.SilkS"),   fp_line(1.60, -1.35, 1.60, -1.10, "F.SilkS"),
        fp_line(1.60, 1.35, 0.95, 1.35, "F.SilkS"),     fp_line(1.60, 1.35, 1.60, 1.10, "F.SilkS"),
        fp_line(-1.60, 1.35, -0.95, 1.35, "F.SilkS"),   fp_line(-1.60, 1.35, -1.60, 1.10, "F.SilkS"),
        fp_dot(-1.90, -0.75, 0.15, "F.SilkS"),
        fp_rect(-1.75, -1.50, 1.75, 1.50, "F.CrtYd", 0.05),
        *[smd_pad(n, x, y, w, h, "rect") for n, x, y, w, h in lga_coords],
        model_node("ST_LGA-14L_2.5x3.0mm_P0.5mm.step"),
        S(":embedded_fonts", ":no"))
save_fp(lga, "ST_LGA-14L_2.5x3.0mm_P0.5mm")

# 2f) MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm (C481302 — exact EasyEDA origin, paste -0.025 mm/side per ZillTek)
mic_fp = S(":footprint", "MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm", S(":version", 20260206), S(":generator", GEN),
           S(":generator_version", "10.0"), S(":layer", "F.Cu"),
           S(":descr", "ZillTek ZTS6216 top-port analog MEMS mic (1.85x2.75x1.00 mm, LCSC C481302; exact EasyEDA origin, offset 0 deg)"),
           S(":tags", "MEMS mic top-port ZTS6216"),
           fprop("Reference", "MK**", 0, -2.3, "F.SilkS"),
           fprop("Value", "MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm", 0, 2.3, "F.Fab"),
           fprop("Datasheet", "", 0, 0, "F.Fab", hide=True),
           fprop("Description", "", 0, 0, "F.Fab", hide=True),
           S(":attr", ":smd"), S(":duplicate_pad_numbers_are_jumpers", ":no"),
           fp_rect(-0.925, -1.375, 0.925, 1.375, "F.Fab", 0.1),
           fp_dot(0.0, -0.625, 0.25, "F.Fab", fill=False),
           # Silkscreen outline outside pads + pin-1 dot + top-port circle
           fp_line(-1.05, -1.50, 1.05, -1.50, "F.SilkS"),
           fp_line(-1.05,  1.50, 1.05,  1.50, "F.SilkS"),
           fp_line(-1.05, -0.50, -1.05, 0.50, "F.SilkS"),
           fp_line( 1.05, -0.50,  1.05, 0.50, "F.SilkS"),
           fp_dot(-1.35, -1.00, 0.15, "F.SilkS"),
           fp_rect(-1.20, -1.60, 1.20, 1.60, "F.CrtYd", 0.05),
           smd_pad("1", -0.525, -0.995, 0.60, 0.60, "rect", paste_margin=-0.025),
           smd_pad("2", -0.525,  0.995, 0.60, 0.60, "rect", paste_margin=-0.025),
           smd_pad("3",  0.525,  0.995, 0.60, 0.60, "rect", paste_margin=-0.025),
           smd_pad("4",  0.525, -0.995, 0.60, 0.60, "rect", paste_margin=-0.025),
           model_node("MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm.step"),
           S(":embedded_fonts", ":no"))
save_fp(mic_fp, "MEMS_Mic_ZillTek_ZTS6216_2.75x1.85mm")

# 2g) LED_0805_2012Metric (KT-0805G Basic Green C2297 — KiCad pin 1=K left, pin 2=A right; matches EasyEDA at offset 0)
led0805 = S(":footprint", "LED_0805_2012Metric", S(":version", 20260206), S(":generator", GEN),
            S(":generator_version", "10.0"), S(":layer", "F.Cu"),
            S(":descr", "LED SMD 0805 (2012 Metric), pin 1=cathode left, pin 2=anode right (KT-0805G C2297)"),
            S(":tags", "LED 0805 green"),
            fprop("Reference", "D**", 0, -1.5, "F.SilkS"),
            fprop("Value", "LED_0805_2012Metric", 0, 1.5, "F.Fab"),
            fprop("Datasheet", "", 0, 0, "F.Fab", hide=True),
            fprop("Description", "", 0, 0, "F.Fab", hide=True),
            S(":attr", ":smd"), S(":duplicate_pad_numbers_are_jumpers", ":no"),
            fp_rect(-1.00, -0.625, 1.00, 0.625, "F.Fab", 0.1),
            # Cathode polarity U-bracket on left side (clear of pads)
            fp_line(-1.75, -0.85, -1.75, 0.85, "F.SilkS"),
            fp_line(-1.75, -0.85,  0.40, -0.85, "F.SilkS"),
            fp_line(-1.75,  0.85,  0.40,  0.85, "F.SilkS"),
            fp_rect(-1.70, -0.95, 1.70, 0.95, "F.CrtYd", 0.05),
            smd_pad("1", -1.05, 0.0, 1.00, 1.40, "roundrect"),
            smd_pad("2",  1.05, 0.0, 1.00, 1.40, "roundrect"),
            model_node("LED_0805_2012Metric.step"),
            S(":embedded_fonts", ":no"))
save_fp(led0805, "LED_0805_2012Metric")

# 2h) JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC (C53055320 / C160404 — exact EasyEDA origin, DNP on Rev-B)
sh4 = S(":footprint", "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC", S(":version", 20260206), S(":generator", GEN),
        S(":generator_version", "10.0"), S(":layer", "F.Cu"),
        S(":descr", "JST SH 1.0 mm 4-pin horizontal Qwiic/STEMMA-QT (SH1.0mm-4P-WT C53055320 / SM04B-SRSS-TB C160404; exact EasyEDA origin; DNP)"),
        S(":tags", "JST SH 4P Qwiic STEMMA-QT I2C"),
        fprop("Reference", "J**", 0, -3.5, "F.SilkS"),
        fprop("Value", "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC", 0, 3.6, "F.Fab"),
        fprop("Datasheet", "", 0, 0, "F.Fab", hide=True),
        fprop("Description", "", 0, 0, "F.Fab", hide=True),
        S(":attr", ":smd", ":dnp", ":exclude_from_bom", ":exclude_from_pos_files"),
        S(":duplicate_pad_numbers_are_jumpers", ":no"),
        fp_rect(-3.00, -1.60, 3.00, 2.70, "F.Fab", 0.1),
        fp_line(-3.15, -1.55, -2.10, -1.55, "F.SilkS"),
        fp_line( 2.10, -1.55,  3.15, -1.55, "F.SilkS"),
        fp_line(-3.15, -1.55, -3.15,  0.80, "F.SilkS"),
        fp_line( 3.15, -1.55,  3.15,  0.80, "F.SilkS"),
        fp_line(-1.95,  2.75,  1.95,  2.75, "F.SilkS"),
        fp_dot(-2.25, -2.00, 0.16, "F.SilkS"),
        fp_rect(-3.25, -2.85, 3.25, 3.15, "F.CrtYd", 0.05),
        smd_pad("1", -1.50, -1.9874, 0.70, 1.30, "rect"),
        smd_pad("2", -0.50, -1.9874, 0.70, 1.30, "rect"),
        smd_pad("3",  0.50, -1.9874, 0.70, 1.30, "rect"),
        smd_pad("4",  1.50, -1.9874, 0.70, 1.30, "rect"),
        smd_pad("5",  2.60,  1.9874, 0.80, 1.95, "rect"),
        smd_pad("6", -2.60,  1.9874, 0.80, 1.95, "rect"),
        model_node("JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal.step"),
        S(":embedded_fonts", ":no"))
save_fp(sh4, "JST_SH_SM04B-SRSS-TB_1x04_P1.00mm_Horizontal_JLC")

print("footprints:", sorted(os.listdir(PRETTY)))
print("models:", sorted(os.listdir(M3D)))
