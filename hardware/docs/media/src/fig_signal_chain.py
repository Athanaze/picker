#!/usr/bin/env python3
"""Figure: one FSR channel, from the fingertip to the ADC (schematic snippet).

Values: the board schematic (fsr_usb_ch32x035/hardware, generator/design.py: J1-J4, 22k + 100n per finger)
and docs/ch32x035_evaluation.md section 4.2; cable lengths: mechanical/MOUNTING_SPEC.md section 4.
Writes docs/media/fsr_signal_chain{,-dark}.{svg,png}.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import style
import svgkit

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
W, H = 1240, 640


def zigzag_v(x, y0, y1, n=6, amp=9):
    """Vertical resistor zigzag from y0 to y1 with short leads."""
    lead = 10
    pts = [(x, y0), (x, y0 + lead)]
    seg = (y1 - y0 - 2 * lead) / n
    for i in range(n):
        pts.append((x + (amp if i % 2 == 0 else -amp), y0 + lead + seg * (i + 0.5)))
    pts += [(x, y1 - lead), (x, y1)]
    return "M " + " L ".join("%.1f %.1f" % p for p in pts)


def ground(sv, x, y, col):
    sv.line(x - 13, y, x + 13, y, col, 2)
    sv.line(x - 8, y + 6, x + 8, y + 6, col, 2)
    sv.line(x - 3, y + 12, x + 3, y + 12, col, 2)


def draw(theme):
    t = style.THEMES[theme]
    ink, ink2, muted = t["ink"], t["ink2"], t["muted"]
    sig = t["series"][style.BLUE]       # the FSR signal path
    pwr = t["series"][style.ORANGE]     # 3V3 / VDD (same colour as "power" in the pinout)
    wire = style.mix(ink, t["surface"], 0.25)
    sv = svgkit.Svg(W, H, t["surface"])

    sv.text(40, 50, "One FSR channel (× 4): fingertip → connector → divider → ADC", 23, ink, "bold")
    sv.text(40, 79, "The same circuit for F1–F4 (connectors J1–J4). Values: the board schematic and docs/ch32x035_evaluation.md §4.2.",
            13.5, ink2)

    # regions
    region = style.mix(ink, t["surface"], 0.7)
    # the two boxes leave a gap for the cable and its labels, so no label crosses a dashed border
    tip_x1, board_x0 = 262, 404
    sv.rect(30, 112, tip_x1 - 30, 340, stroke=region, sw=1.5, rx=12, dash="6 6")
    sv.text(48, 138, "on the fingertip", 13, ink2, "bold")
    sv.rect(board_x0, 112, 1210 - board_x0, 340, stroke=region, sw=1.5, rx=12, dash="6 6")
    sv.text(board_x0 + 18, 138, "on the board (assembled by JLCPCB)", 13, ink2, "bold")

    y3, yin = 250, 290          # the two wires: 3V3 and IN

    # FSR outline (top view): head circle + short tail with two printed silver traces
    hx, hy, hr, th, tail_x = 95, 270, 40, 22, 200
    a = math.degrees(math.asin(th / hr))
    body = style.mix(ink, t["surface"], 0.82)
    edge = style.mix(ink, t["surface"], 0.45)
    sv.path("M %.1f %.1f A %d %d 0 1 0 %.1f %.1f L %d %.1f L %d %.1f Z"
            % (hx + hr * math.cos(math.radians(a)), hy - th, hr, hr,
               hx + hr * math.cos(math.radians(a)), hy + th, tail_x, hy + th, tail_x, hy - th),
            stroke=edge, w=1.5, fill=body)
    sv.circle(hx, hy, 26, fill=style.mix(sig, t["surface"], 0.55), stroke=sig, sw=1.5)
    sv.text(hx, hy + 5, "FSR", 13, ink, "bold", "middle")
    silver = style.mix("#9aa0a6", t["surface"], 0.1)
    for yy in (hy - 10, hy + 10):
        sv.line(hx + 30, yy, tail_x, yy, silver, 4, cap="butt")
    tx = (30 + tip_x1) / 2
    sv.text(tx, 352, "FSR400B Short Tail", 13, ink, "bold", "middle")
    sv.text(tx, 370, "Ø 5.6 mm active area", 12, ink2, anchor="middle")
    sv.text(tx, 387, "> 10 MΩ open, ~2 kΩ at 1–2 kg", 12, ink2, anchor="middle")

    # joints at the tail end, then the cable
    for yy, col in ((y3, pwr), (yin, sig)):
        ty = hy - 10 if yy == y3 else hy + 10
        sv.path("M %d %.1f C %d %.1f %d %.1f %d %.1f" % (tail_x, ty, tail_x + 20, ty, tail_x + 14, yy, tail_x + 34, yy),
                stroke=col, w=3)
        sv.circle(tail_x, ty, 5, fill=ink)
        sv.line(tail_x + 34, yy, 418, yy, col, 3)
    gx0, gx1 = tip_x1 + 8, board_x0 - 6          # cable section in the gap between the boxes
    gmid = (tip_x1 + board_x0) / 2
    sv.rect(gx0, y3 - 14, gx1 - gx0, yin - y3 + 28, fill=style.mix(ink, t["surface"], 0.92), rx=12)
    for yy, col in ((y3, pwr), (yin, sig)):
        sv.line(gx0, yy, gx1, yy, col, 3)
    for i, line in enumerate(("pre-crimped GH cable", "twisted pair,", "cut to 195–250 mm", "from 300 mm cables")):
        sv.text(gmid, y3 - 72 + 16 * i, line, 12, ink2, anchor="middle")
    sv.text(tail_x, yin + 34, "solder / crimp joint", 12, ink2, anchor="middle")

    # connector (board edge)
    cx0, cx1 = 418, 458
    sv.rect(cx0, y3 - 22, cx1 - cx0, yin - y3 + 44, fill=style.mix(ink, t["surface"], 0.88),
            stroke=edge, sw=1.5, rx=5)
    for yy in (y3, yin):
        sv.circle((cx0 + cx1) / 2, yy, 6, fill=t["surface"], stroke=ink, sw=2)
    sv.text(board_x0 + 10, yin + 44, "J1–J4, one per finger", 12.5, ink, "bold")
    sv.text(board_x0 + 10, yin + 61, "JST GH 2-pin, latching", 12, ink2)

    # 3V3 rail and LDO
    rail_y = 180
    sv.line(cx1, y3, 500, y3, pwr, 3)
    sv.path("M 500 %d L 500 %d L 1095 %d L 1095 %d" % (y3, rail_y, rail_y, 222), stroke=pwr, w=3)
    sv.circle(500, y3, 0.1, fill=pwr)
    sv.text(512, y3 - 8, "3V3", 12.5, ink, "bold")
    lx0, lx1 = 690, 910          # right of the "on the board" header
    sv.rect(lx0, 120, lx1 - lx0, 34, fill=style.mix(pwr, t["surface"], 0.84 if theme == "light" else 0.72), rx=6)
    sv.text((lx0 + lx1) / 2, 142, "USB 5 V → XC6206 LDO → 3.3 V", 13, ink, "bold", "middle")
    sv.line((lx0 + lx1) / 2, 154, (lx0 + lx1) / 2, rail_y, pwr, 3)
    sv.circle((lx0 + lx1) / 2, rail_y, 5, fill=pwr)
    sv.text(925, rail_y - 9, "VDD: supply and ADC reference", 12.5, ink2)

    # IN node, pull-down, filter cap, ADC
    nx, mx = 600, 740
    sv.line(cx1, yin, 960, yin, sig, 3)
    sv.text(512, yin - 8, "IN", 12.5, ink, "bold")
    gnd_y = 412
    sv.circle(nx, yin, 5, fill=sig)
    sv.path(zigzag_v(nx, yin, gnd_y - 12), stroke=ink, w=2)
    ground(sv, nx, gnd_y - 12, ink)
    sv.text(nx + 18, 345, "22 kΩ 1 %", 13, ink, "bold")
    sv.text(nx + 18, 362, "pull-down", 12, ink2)
    sv.circle(mx, yin, 5, fill=sig)
    sv.line(mx, yin, mx, 342, ink, 2)
    sv.line(mx - 16, 342, mx + 16, 342, ink, 3, cap="butt")
    sv.line(mx - 16, 351, mx + 16, 351, ink, 3, cap="butt")
    sv.line(mx, 351, mx, gnd_y - 12, ink, 2)
    ground(sv, mx, gnd_y - 12, ink)
    sv.text(mx + 26, 345, "100 nF X7R", 13, ink, "bold")
    sv.text(mx + 26, 362, "filter + ADC charge", 12, ink2)

    # MCU
    bx0, bx1, by0, by1 = 960, 1190, 222, 420
    sv.rect(bx0, by0, bx1 - bx0, by1 - by0, fill=style.mix(ink, t["surface"], 0.90 if theme == "light" else 0.82),
            stroke=edge, sw=1.5, rx=10)
    sv.text(1095, by0 + 22, "VDD (pin 16)", 12, ink2, anchor="middle")
    sv.text(bx0 + 14, yin + 5, "PA0 · A0", 13.5, ink, "bold")
    sv.text(bx0 + 14, yin + 24, "(F1; F2 PA1, F3 PA4, F4 PA5)", 11.5, ink2)
    sv.text(bx0 + 14, 356, "CH32X035F7P6", 14, ink, "bold")
    sv.text(bx0 + 14, 376, "12-bit ADC, ref = VDD", 12, ink2)
    sv.text(bx0 + 14, 394, "16 samples summed: 0 … 65520", 12, ink2)

    # facts
    fy = 490
    facts = [
        ("Output", "f = 65520 · 22 kΩ / (22 kΩ + R_FSR). The FSR is fed from VDD, which is also the ADC reference, "
                   "so supply tolerance and ripple cancel (ratiometric)."),
        ("Filter", "22 kΩ · 100 nF = 2.2 ms (about 72 Hz) with the FSR open, faster when pressed: removes servo PWM "
                   "noise picked up on the finger wires."),
        ("ADC drive", "the 100 nF holds the charge for the ADC's 21 pF sampling capacitor (under 1 LSB error), "
                      "so the high source impedance does not matter."),
        ("Faults", "an unplugged finger reads about 0; a shorted FSR reads 65520; a 3V3–GND short at a connector "
                   "pulls the whole rail down until it is removed."),
    ]
    for i, (k, v) in enumerate(facts):
        y = fy + i * 30
        sv.text(40, y, k, 13, ink, "bold")
        sv.text(130, y, v, 13, ink2)
    svgkit.write(sv, os.path.join(OUT, "fsr_signal_chain"), theme)


if __name__ == "__main__":
    for th in ("light", "dark"):
        draw(th)
    print("fsr_signal_chain: ok")
