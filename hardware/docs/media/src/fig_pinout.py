#!/usr/bin/env python3
"""Figure: CH32X035F7P6 (TSSOP-20) pinout with the FSR board's pin use.

Pin numbers and names: WCH CH32X035 datasheet V2.3, Table 2-1 (TSSOP20 column) and the pinout
drawing. Pin use: the board schematic (fsr_usb_ch32x035/hardware/scripts/generator/design.py), which follows
docs/ch32x035_evaluation.md section 4.1. If the board schematic changes, edit PINS.

Writes docs/media/ch32x035f7p6_pinout{,-dark}.{svg,png}.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import style
import svgkit

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

# category -> (palette slot or None for neutral, legend text)
CATS = {
    "fsr": (style.BLUE, "FSR input (12-bit ADC)"),
    "usb": (style.VIOLET, "USB full speed"),
    "pwr": (style.ORANGE, "power"),
    "led": (style.YELLOW, "status LED"),
    "dbg": (style.AQUA, "test pad (bare pad, debugging)"),
    "rst": (style.MAGENTA, "pull-up only"),
    "spare": (None, "spare / unused"),
}

# pin, port + alternate names, category, label, note, warning
PINS = [
    (1, "PB12", "led", "Status LED", "active high, 1 kΩ", False),
    (2, "PC14 · CC1", "spare", "not connected", "USB-C CC1 has its own 5.1 kΩ", False),
    (3, "PC15 · CC2", "spare", "not connected", "USB-C CC2 has its own 5.1 kΩ", False),
    (4, "PC3 · RST · A13", "rst", "10 kΩ to 3V3 + 100 nF", "may be RST: nothing else on it", True),
    (5, "PC1 · A11", "spare", "spare GPIO", "no analog: ADC lot erratum", True),
    (6, "PA0 · A0", "fsr", "FSR F1", "22 kΩ + 100 nF to GND", False),
    (7, "PA1 · A1", "fsr", "FSR F2", "22 kΩ + 100 nF to GND", False),
    (8, "PA2 · TX2", "dbg", "test pad TX", "debug UART / ROM UART ISP", False),
    (9, "PA3 · RX2 · A3", "dbg", "test pad RX", "no analog: ADC lot erratum", True),
    (10, "PA4 · A4", "fsr", "FSR F3", "22 kΩ + 100 nF (OPA2 off)", False),
    (11, "PA5 · A5", "fsr", "FSR F4", "22 kΩ + 100 nF to GND", False),
    (12, "PA6 · A6", "spare", "spare ADC input", "clean channel", False),
    (13, "PA7 · A7", "spare", "spare GPIO", "no analog: ADC lot erratum", True),
    (14, "PB1 · A9", "spare", "spare ADC input", "clean channel", False),
    (15, "GND", "pwr", "GND", "the only ground pin", False),
    (16, "VDD", "pwr", "3V3 (XC6206 LDO)", "10 µF + 100 nF · also the ADC reference", False),
    (17, "PC16 · UDM", "usb", "USB D−", "direct, no series R · bonded to PC11", False),
    (18, "PC17 · UDP", "usb", "USB D+ and BOOT sense", "BOOT: 3V3 → button → 5.1 kΩ → D+", False),
    (19, "PC18 · DIO", "dbg", "SDI data (SWDIO)", "debug pad", False),
    (20, "PC19 · DCK", "dbg", "SDI clock (SWCLK)", "debug pad", False),
]

W, H = 1330, 820
PITCH = 52
TOP = 150                      # y of pin 1 centre
BODY_X0, BODY_X1 = 590, 790    # chip body
STUB = 26


def draw(theme):
    t = style.THEMES[theme]
    sv = svgkit.Svg(W, H, t["surface"])
    ink, ink2, muted = t["ink"], t["ink2"], t["muted"]

    def cat_color(cat):
        slot = CATS[cat][0]
        return t["muted"] if slot is None else t["series"][slot]

    def tint(cat):
        return style.mix(cat_color(cat), t["surface"], 0.84 if theme == "light" else 0.72)

    sv.text(40, 52, "CH32X035F7P6 · TSSOP-20 · pin use on the FSR board", 24, ink, "bold")
    sv.text(40, 82, "Top view. Pin names: WCH datasheet V2.3, Table 2-1. Pin use: the board schematic, as planned in docs/ch32x035_evaluation.md §4.1.",
            13.5, ink2)

    y_last = TOP + 9 * PITCH
    body_top, body_bot = TOP - PITCH / 2 - 4, y_last + PITCH / 2 + 4
    sv.rect(BODY_X0, body_top, BODY_X1 - BODY_X0, body_bot - body_top,
            fill=style.mix(t["ink"], t["surface"], 0.88 if theme == "light" else 0.80),
            stroke=style.mix(t["ink"], t["surface"], 0.55), sw=1.5, rx=10)
    sv.circle(BODY_X0 + 48, body_top + 18, 6, fill=style.mix(t["ink"], t["surface"], 0.45))
    cx = (BODY_X0 + BODY_X1) / 2
    sv.text(cx, (body_top + body_bot) / 2 - 18, "CH32X035", 22, ink, "bold", "middle")
    sv.text(cx, (body_top + body_bot) / 2 + 8, "F7P6", 22, ink, "bold", "middle")
    sv.text(cx, (body_top + body_bot) / 2 + 36, "RISC-V · 48 MHz", 13, ink2, anchor="middle")
    sv.text(cx, (body_top + body_bot) / 2 + 56, "USB FS · 12-bit ADC", 13, ink2, anchor="middle")

    pw_left = max(svgkit.text_width(p[1], 14, True) for p in PINS if p[0] <= 10)
    pw_right = max(svgkit.text_width(p[1], 14, True) for p in PINS if p[0] > 10)
    col_left = BODY_X0 - STUB - 10 - pw_left - 18      # right edge of the left pill column
    col_right = BODY_X1 + STUB + 10 + pw_right + 18    # left edge of the right pill column
    for pin, port, cat, label, note, warn in PINS:
        left = pin <= 10
        y = TOP + ((pin - 1) if left else (20 - pin)) * PITCH
        col = cat_color(cat)
        if left:
            sv.line(BODY_X0 - STUB, y, BODY_X0, y, style.mix(t["ink"], t["surface"], 0.4), 5, cap="butt")
            sv.text(BODY_X0 + 14, y + 5, str(pin), 13.5, ink2, "bold")
            sv.text(BODY_X0 - STUB - 10, y + 5, port, 14, ink, "bold", "end")
        else:
            sv.line(BODY_X1, y, BODY_X1 + STUB, y, style.mix(t["ink"], t["surface"], 0.4), 5, cap="butt")
            sv.text(BODY_X1 - 14, y + 5, str(pin), 13.5, ink2, "bold", "end")
            sv.text(BODY_X1 + STUB + 10, y + 5, port, 14, ink, "bold")

        wl = max(svgkit.text_width(label, 14, True), svgkit.text_width(note, 12)) + 30
        ph = 40
        x0 = col_left - wl if left else col_right
        sv.rect(x0, y - ph / 2, wl, ph, fill=tint(cat), rx=7)
        sv.rect(x0, y - ph / 2, 5, ph, fill=col, rx=2)
        sv.text(x0 + 16, y - 3, label, 14, ink, "bold")
        sv.text(x0 + 16, y + 14, note, 12, ink2)
        if warn:
            bx = x0 - 18 if left else x0 + wl + 18
            sv.circle(bx, y, 10, fill=t["critical"])
            sv.text(bx, y + 5.5, "!", 15, "#ffffff", "bold", "middle")

    # legend
    ly = H - 128
    x = 40
    for cat, (slot, txt) in CATS.items():
        col = cat_color(cat)
        sv.rect(x, ly - 12, 28, 16, fill=tint(cat), rx=4)
        sv.rect(x, ly - 12, 5, 16, fill=col, rx=2)
        sv.text(x + 36, ly + 1, txt, 13, ink2)
        x += 36 + svgkit.text_width(txt, 13) + 26
    sv.circle(50, ly + 34, 10, fill=t["critical"])
    sv.text(50, ly + 39.5, "!", 15, "#ffffff", "bold", "middle")
    sv.text(70, ly + 39, "special pin: never an FSR input. ADC channels 3, 7, 11 (and 15 = Vrefint) fail on lots whose "
            "5th-last lot digit is 0 (DS §1.4.12);", 13, ink2)
    sv.text(70, ly + 58, "PC3 is the reset pin if the factory option byte enables RST, so a pull-down there would hold "
            "the chip in reset.", 13, ink2)
    sv.text(40, ly + 92, "Never drive PC10/PC11: inside the F7P6 they are bonded to D+/D−. The ROM bootloader samples "
            "D+ (pin 18) at power-up: high = stay in USB ISP.", 13, ink2)
    svgkit.write(sv, os.path.join(OUT, "ch32x035f7p6_pinout"), theme)


if __name__ == "__main__":
    for th in ("light", "dark"):
        draw(th)
    print("ch32x035f7p6_pinout: ok")
