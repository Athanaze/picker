# Routing (exec'd by layout.py). Board coordinates (origin rear-left, y to the front), mm.
# Layer use: top = components and short connections, the USB pair and most signals; bottom = no parts, only
# the longer runs that have to cross (F1, F2, F4, LED, VBUS, +3V3 feeds, test-pad stubs) and the GND pour.
import math as _m

G, V33, VB = "GND", "+3V3", "VBUS"


def n(s):
    return "/" + s


DP, DM = n("USB_DP"), n("USB_DM")
BOT = "B.Cu"
VS, VD = 0.5, 0.3                 # signal vias 0.5/0.3 mm; power vias 0.6/0.3

# ============================================================ A. USB-C: D+/D-, CC, VBUS escape
ax6, ax7, bx6, bx7 = P("J5", "A6")[0], P("J5", "A7")[0], P("J5", "B6")[0], P("J5", "B7")[0]
JY = P("J5", "A6")[1]              # pad row centre (pads reach 0.575 mm either side)
# D+: A6 and B6 joined under the receptacle body (top layer, between the pad row and the mouth)
T(DP, [(ax6, JY), (ax6, 5.9), (bx6, 5.9), (bx6, JY)])
# D-: B7 and A7 joined by a U just behind the pad row, around A6
YU = 8.2
T(DM, [(bx7, JY), (bx7, YU), (ax7, YU), (ax7, JY)])
# the pair: D- at x 12.25, D+ at x 12.70 (0.2 mm traces, 0.25 mm gap) straight through the SRV05-4's pad
# columns and under the BOOT button, then 45 degrees onto pins 17/18 of U1
XDM, XDP = ax7, 12.70
p17, p18 = P("U1", "17"), P("U1", "18")
T(DM, [(XDM, YU), (XDM, 15.6), (p17[0], 15.6 + (p17[0] - XDM)), p17])
T(DP, [(bx6, JY), (bx6, 8.45), (XDP, 8.5), (XDP, 15.4), (p18[0], 15.4 + (p18[0] - XDP)), p18])
d1, d6 = P("D1", "1"), P("D1", "6")
T(DM, [(XDM, d1[1]), d1])                     # SRV05-4 IO1 sits on D-
T(DP, [(XDP, d6[1]), d6])                     # SRV05-4 IO4 sits on D+
r3a = P("R3", "1")
T(DP, [(p18[0], r3a[1]), r3a])                # BOOT resistor pad on the D+ trace
# CC pull-downs
YCC = 8.75
a5, b5 = P("J5", "A5"), P("J5", "B5")
T(n("CC1"), [a5, (a5[0], YCC), (P("R1", "1")[0], YCC)])
T(n("CC2"), [b5, (b5[0], YCC), (P("R2", "1")[0], YCC)])
# VBUS: a via right behind each VBUS pad, joined on the bottom
vl, vr = P("J5", "A4"), P("J5", "B4")
YV = 8.1
T(VB, [vl, (vl[0], YV)], 0.4); V(VB, vl[0], YV, 0.6, VD)
T(VB, [vr, (vr[0], YV)], 0.4); V(VB, vr[0], YV, 0.6, VD)
T(VB, [(vl[0], YV), (vr[0], YV)], 0.4, BOT)
# receptacle GND pads to the shell legs (plated slots = GND vias to the bottom pour)
for gp, sx in (("A1", 7.68), ("B1", 16.32)):
    g = P("J5", gp)
    T(G, [(g[0], 6.8), (sx, 6.8)], 0.3)

# ============================================================ B. ESD
d2, d5 = P("D1", "2"), P("D1", "5")
V(G, 10.15, 10.75, 0.6, VD); T(G, [(d2[0] - 0.3, d2[1]), (10.15, 10.75)], 0.3)
V(VB, 14.75, 10.4, VS, VD); T(VB, [d5, (14.75, 10.4)], 0.3)
T(VB, [(14.75, 10.4), (14.4, 10.05), (vr[0], YV)], 0.3, BOT)

# ============================================================ C. U1 supply pins, BOOT, debug pins
c3p, c3g = P("C3", "1"), P("C3", "2")
T(V33, [(12.35, P("U1", "16")[1]), (12.35, c3p[1])], 0.25)
T(G, [(11.6, P("U1", "15")[1]), (11.6, c3g[1])], 0.25)
V(V33, 12.4, 17.25, 0.6, VD); T(V33, [(12.4, 17.25), c3p], 0.3)
V(G, 11.2, 17.25, 0.6, VD); T(G, [(11.2, 17.25), c3g], 0.3)
T(n("BOOT"), [P("R3", "2"), P("SW1", "2", 0)])
p19, p20 = P("U1", "19"), P("U1", "20")
TP_DIO, TP_DCK = TPXY["TP1"], TPXY["TP2"]
T(n("SDI_DIO"), [p19, (p19[0], 18.75), (TP_DIO[0] - 0.15, 18.75), TP_DIO]); V(n("SDI_DIO"), *TP_DIO, VS, VD)
T(n("SDI_DCK"), [p20, (15.45, p20[1]), TP_DCK]); V(n("SDI_DCK"), *TP_DCK, VS, VD)

# ============================================================ D. FSR channels
# F1 (J1, rear-left): J1 input -> R7 -> C5 on one line; the MCU end arrives on the bottom (via at 9.35, 10.3)
j1i = P("J1", "2")
T(n("F1_IN"), [j1i, P("R7", "1"), P("C5", "1")])
V(n("F1_IN"), 9.35, 10.3, VS, VD); T(n("F1_IN"), [P("C5", "1"), (9.0, P("C5", "1")[1]), (9.35, 10.3)])
T(G, [P("R7", "2"), P("C5", "2")], 0.3)
V(G, 6.0, 12.15, 0.6, VD); T(G, [P("R7", "2"), (6.0, 12.15)], 0.3)
# F2 (J2, front-left): J2 input -> R8, R8 -> C6, bottom via at (8.6, 21.5)
j2i = P("J2", "1")
T(n("F2_IN"), [j2i, P("R8", "1")])
T(n("F2_IN"), [P("R8", "1"), P("C6", "1")])
V(n("F2_IN"), 8.6, 21.5, VS, VD); T(n("F2_IN"), [(P("R8", "1")[0], 21.5), (8.6, 21.5)])
V(G, 7.4, 25.0, VS, VD); T(G, [P("R8", "2"), (7.4, 25.0)], 0.3)
V(G, 7.4, 18.45, VS, VD); T(G, [P("C6", "2"), (7.4, 18.45)], 0.3)
# F3 (J3, front-right): all on top, around the front of U1 (see E.)
j3i = P("J3", "2")
T(n("F3_IN"), [P("R9", "1"), j3i])
T(G, [P("R9", "2"), P("C7", "2")], 0.3)
# their GND via sits beside the 0.35 mm gap between the two pads (a via in the gap would open into C7's pad)
V(G, 17.45, 24.35, VS, VD); T(G, [(P("R9", "2")[0], 24.35), (17.45, 24.35)], 0.3)
# F4 (J4, rear-right): J4 input -> C8 -> R10; the MCU end arrives on the bottom (via at 16.6, 12.2)
j4i = P("J4", "1")
T(n("F4_IN"), [j4i, (17.6, j4i[1]), (17.2, P("C8", "1")[1]), P("C8", "1")])
T(n("F4_IN"), [(17.2, P("C8", "1")[1]), (17.2, P("R10", "1")[1]), P("R10", "1")])
V(n("F4_IN"), 16.6, 12.2, VS, VD); T(n("F4_IN"), [(16.6, 12.2), (17.2, 11.6), (17.2, P("R10", "1")[1])])
T(G, [P("C8", "2"), (15.6, 10.4), P("R10", "2")], 0.3)
T(G, [P("C8", "2"), P("R2", "2")], 0.3)
V(G, 16.85, 8.05, VS, VD); T(G, [P("R2", "2"), (16.85, 8.05)], 0.3)
p11 = P("U1", "11")
V(n("F4_IN"), p11[0], 18.45, VS, VD); T(n("F4_IN"), [p11, (p11[0], 18.45)])
T(n("F4_IN"), [(p11[0], 18.45), (9.4, 18.125), (9.4, 11.9), (16.3, 11.9), (16.6, 12.2)], 0.2, BOT)

# ============================================================ E. front of U1: escapes
TOPY = P("U1", "1")[1]
VY = 26.75
for pin, net in (("6", "F1_IN"), ("7", "F2_IN"), ("1", "LED")):
    px = P("U1", pin)[0]
    T(n(net), [(px, TOPY), (px, VY)]); V(n(net), px, VY, VS, VD)
RXV, TXV = (P("U1", "9")[0], 28.6), (P("U1", "8")[0], 27.95)
T(n("UART_RX"), [P("U1", "9"), RXV]); V(n("UART_RX"), *RXV, VS, VD)
T(n("UART_TX"), [P("U1", "8"), TXV]); V(n("UART_TX"), *TXV, VS, VD)
# F3 on top: up from pin 10, across in front of U1 (behind TH1), down the right side to C7 and R9
p10 = P("U1", "10")
XF3, YF3 = 15.85, 29.1
T(n("F3_IN"), [p10, (p10[0], YF3), (XF3, YF3), (XF3, P("R9", "1")[1]), P("R9", "1")])
T(n("F3_IN"), [(XF3, P("C7", "1")[1]), P("C7", "1")])
# PC3: 10k to +3V3, 100n to GND, right in front of pin 4
p4 = P("U1", "4")
T(n("PC3_RST"), [p4, P("R4", "2")]); T(n("PC3_RST"), [P("R4", "2"), P("C4", "1")])
R4V = (P("R4", "1")[0], 28.45)
V(V33, *R4V, VS, VD); T(V33, [P("R4", "1"), R4V], 0.25)
V(G, P("C4", "2")[0], 28.45, VS, VD); T(G, [P("C4", "2"), (P("C4", "2")[0], 28.45)], 0.25)
# bottom: F1 down the left side to J1, F2 to J2, RX/TX to their pads
XF1 = 6.3
T(n("F1_IN"), [(P("U1", "6")[0], VY), (P("U1", "6")[0], 27.3), (XF1, 27.3), (XF1, 13.6), (9.35, 10.55),
               (9.35, 10.3)], 0.2, BOT)
T(n("F2_IN"), [(P("U1", "7")[0], VY), (P("U1", "7")[0] - 0.65, 26.1), (8.6, 26.1), (8.6, 21.5)], 0.2, BOT)

# ============================================================ F. power
# left rail: J1 and J2 +3V3 pins on one straight trace; BOOT button (+3V3 side) and the power LED hang on it
j1v, j2v = P("J1", "1"), P("J2", "2")
T(V33, [j1v, j2v], 0.3)
sw_l, sw_r = P("SW1", "1", 1), P("SW1", "1", 0)
if sw_l[0] > sw_r[0]:
    sw_l, sw_r = sw_r, sw_l
T(V33, [(j1v[0], sw_l[1]), sw_l], 0.3)
T(V33, [(j1v[0], P("R5", "1")[1]), P("R5", "1")], 0.25)
# right rail: J3 and J4 +3V3 pins
j3v, j4v = P("J3", "1"), P("J4", "2")
T(V33, [j4v, j3v], 0.3)
# regulator, rear-left corner: VBUS via -> C1 -> VIN; VOUT -> C2 -> +3V3 via
u2i, u2o, u2g = P("U2", "3"), P("U2", "2"), P("U2", "1")
c1p, c2p = P("C1", "1"), P("C2", "1")
VBA = (6.55, 7.1)
V(VB, *VBA, 0.6, VD); T(VB, [VBA, c1p], 0.4)
T(VB, [u2i, (4.6, u2i[1]), (4.6, c1p[1]), c1p], 0.4)
T(VB, [(vl[0], YV), (VBA[0], YV), VBA], 0.4, BOT)
T(V33, [u2o, (c2p[0], 3.4), c2p], 0.4)
V33A = (1.0, 3.6)
V(V33, *V33A, 0.6, VD); T(V33, [V33A, (c2p[0], 3.4)], 0.4)
V(G, u2g[0], 6.85, 0.6, VD); T(G, [u2g, (u2g[0], 6.85)], 0.4)
# +3V3 distribution on the bottom: from the regulator under the USB receptacle (between its shell legs) to the
# right side, up to the BOOT button and C3 (U1 VDD); and up the left side to the left rail
Y33 = 4.8
X33R = 17.45
V33R = (X33R, 16.4)
LRV = (j1v[0], 13.8)
T(V33, [V33A, (4.5, Y33), (X33R, Y33), V33R], 0.3, BOT)
T(V33, [(4.5, Y33), (4.5, 13.45), LRV], 0.3, BOT)
V(V33, *LRV, 0.6, VD)
V(V33, *V33R, 0.6, VD)
T(V33, [V33R, (13.05, 16.6), (12.4, 17.25)], 0.3, BOT)
c9p, c9g = P("C9", "1"), P("C9", "2")
T(V33, [V33R, (c9p[0], V33R[1]), c9p], 0.3)
V(G, 15.6, 17.5, VS, VD); T(G, [c9g, (15.6, 17.5)], 0.3)          # via 0.175 mm clear of the pad
T(V33, [V33R, (j3v[0], V33R[1])], 0.3)                      # to the right rail
T(V33, [V33R, (16.0, 15.2), (16.0, 13.6), sw_r], 0.3)       # to the BOOT button's +3V3 side
# PC3 pull-up +3V3: from R4's via along the front, down the far right, into J3's +3V3 pin
R4B = (18.75, 19.6)
T(V33, [R4V, (R4V[0] + 0.5, 27.3), (18.45, 27.3), (18.45, 20.9), (R4B[0], 20.6), R4B], 0.3, BOT)
V(V33, *R4B, 0.6, VD); T(V33, [R4B, (R4B[0], j3v[1]), j3v], 0.3)

# ============================================================ G. LEDs
# status LED (PB12): via at the front of U1 -> bottom, down the right side, under the receptacle -> R6 -> D3
LEDV = (6.4, 1.3)
T(n("LED"), [(P("U1", "1")[0], VY), (18.05, VY), (18.05, 3.9), (6.9, 3.9), (LEDV[0], 3.4), LEDV], 0.2, BOT)
V(n("LED"), *LEDV, VS, VD); T(n("LED"), [LEDV, P("R6", "1")])
T(n("LED_A"), [P("R6", "2"), P("D3", "2")])
V(G, 0.7, 1.1, VS, VD); T(G, [P("D3", "1"), (0.7, 1.1)], 0.3)
# power LED: R5 (from the left rail) -> D2
T(n("PWR_LED"), [P("R5", "2"), (P("D2", "2")[0], P("R5", "2")[1] - 0.4), P("D2", "2")])
V(G, 5.6, 14.45, VS, VD); T(G, [P("D2", "1"), (5.6, 14.45)], 0.3)

# ============================================================ H. test pads (bottom): via in pad, short stubs
T(n("UART_RX"), [RXV, P("TP4", "1")], 0.2, BOT)
T(n("UART_TX"), [TXV, (10.5, 29.6), (9.4, P("TP3", "1")[1]), P("TP3", "1")], 0.2, BOT)
T(V33, [(P("TP5", "1")[0], 27.3), P("TP5", "1")], 0.3, BOT)

# ============================================================ I. ground pours (both layers, whole board)
M = 0.3
OUTL = [(M, M), (BW - M, M), (BW - M, BH - M), (M, BH - M)]
Z(G, "F.Cu", OUTL, priority=0, clearance=0.2, min_thickness=0.2, name="gnd_top")
Z(G, "B.Cu", OUTL, priority=0, clearance=0.2, min_thickness=0.2, name="gnd_bottom")

# ============================================================ J. silkscreen (text >= 1.0 mm / 0.15 mm, JLC legend)
def ST(t, x, y, size=1.0, angle=0, layer="F.SilkS", bold=False):
    X, Y = K(x, y)
    B.text(t, X, Y, size=size, thick=0.15 if size <= 1.2 else 0.2, layer=layer, angle=angle, bold=bold)


def SC(x, y, r, layer="F.SilkS"):
    """small filled dot (pin-1 / polarity mark)"""
    X, Y = K(x, y)
    B.items.append(S(":gr_circle", S(":center", round(X, 4), round(Y, 4)), S(":end", round(X + r, 4), round(Y, 4)),
                     S(":stroke", S(":width", 0.1), S(":type", ":default")), S(":fill", ":yes"), S(":layer", layer),
                     S(":uuid", pcbkit.uid("dot", x, y, layer))))


def SL(a, b, layer="F.SilkS", w=0.15):
    B.line(K(*a), K(*b), layer=layer, w=w)


def STRI(x, tip_y, base_y, half_w=0.38, layer="F.SilkS"):
    """small filled triangle (arrow head) pointing from base_y towards tip_y"""
    pts = [K(x, tip_y), K(x - half_w, base_y), K(x + half_w, base_y)]
    B.items.append(S(":gr_poly", S(":pts", *[S(":xy", round(px, 4), round(py, 4)) for px, py in pts]),
                     S(":stroke", S(":width", 0.1), S(":type", ":solid")), S(":fill", ":yes"), S(":layer", layer),
                     S(":uuid", pcbkit.uid("tri", x, tip_y, layer))))


def SPLUS(x, y, arm=0.4, layer="F.SilkS"):
    SL((x - arm, y), (x + arm, y), layer); SL((x, y - arm), (x, y + arm), layer)


# top: finger channel of every connector, each with an arrow head pointing at its own connector (both labels of a
# side share the gap between that side's two connectors: J1/J4 end at y 13.475, J2/J3 start at y 18.525)
for lab, x, near_rear in (("F1", 2.3, True), ("F2", 2.3, False), ("F4", BW - 2.3, True), ("F3", BW - 2.3, False)):
    if near_rear:
        STRI(x, 13.70, 14.20); ST(lab, x, 15.02, size=1.2, bold=True)
    else:
        STRI(x, 18.30, 17.80); ST(lab, x, 16.98, size=1.2, bold=True)
# "+" at the 3.3 V pin of every FSR connector (the pin nearer the board's middle; the FSR is non-polar, the mark
# helps when probing). J1/J2/J4: in the corner of the connector's silkscreen outline next to that pin (J1's mark sits
# above the footprint's pin-1 tick); J3: in line with the pin, because the PC3 pull-up via fills J3's corner.
SPLUS(5.45, 12.40)                                    # J1 pin 1
SPLUS(5.45, 19.60)                                    # J2 pin 2
SPLUS(17.65, j3v[1])                                  # J3 pin 1
SPLUS(18.55, 12.40)                                   # J4 pin 2
# BOOT: vertical, right next to the button (clear of the F4 label)
ST("BOOT", 16.45, 14.6, angle=90)
# bottom (mirrored, read from below): finger names by their connectors, test pads, name, pin map
BS = "B.SilkS"
ST("F1 THUMB", 2.3, 11.35, angle=90, layer=BS)
ST("F2 INDEX", 2.3, 21.8, angle=90, layer=BS)
ST("F3 MIDDLE", 21.0, 21.6, angle=90, layer=BS)
ST("F4 RING", 21.0, 10.0, angle=90, layer=BS)
for ref, lab in (("TP1", "DIO"), ("TP2", "DCK"), ("TP6", "GND")):
    ST(lab, 18.55, TPXY[ref][1], layer=BS)
ST("RX", 6.3, TPXY["TP4"][1], layer=BS)
ST("TX", 6.3, TPXY["TP3"][1], layer=BS)
ST("3V3", TPXY["TP5"][0], 30.15, layer=BS)
ST("picker", 12.0, 25.65, size=1.2, layer=BS, bold=True)
ST("FSR hand sensor", 12.0, 24.1, layer=BS)
ST("rev A", 12.0, 22.4, layer=BS)
ST("github.com/", 12.0, 16.0, layer=BS)
ST("Athanaze/picker", 12.6, 14.5, layer=BS)

# ============================================================ K. GND stitching vias (free spots on both layers)
# A via is placed on a 1.1 mm grid wherever it is >= 0.35 mm from every track, via and pad (either layer),
# outside the hole keep-outs, component bodies (courtyards) and silkscreen texts, and >= 2.2 mm from the
# previous stitching via. This ties the two GND pours together and removes floating islands.
def _segs():
    out = []
    for it in B.items:
        if it[0] == "segment":
            st, en = sexp.find(it, "start"), sexp.find(it, "end")
            out.append((st[1] - OX, OY - st[2], en[1] - OX, OY - en[2], sexp.find(it, "width")[1] / 2))
        elif it[0] == "via":
            at = sexp.find(it, "at")
            out.append((at[1] - OX, OY - at[2], at[1] - OX, OY - at[2], sexp.find(it, "size")[1] / 2))
    return out


def _dseg(px, py, s):
    x1, y1, x2, y2, hw = s
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L))
    return _m.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) - hw


_S = _segs()
_P = []
for ref, f in B.fps.items():
    for p in f["pads"]:
        w, h = p["size"]
        _P.append((p["x"] - OX, OY - p["y"], _m.hypot(w, h) / 2))
_HOLES = [P(h, "") for h in ("H1", "H2", "H3")]
_TOOL = [P(h, "") for h in ("TH1", "TH2", "TH3")]


def _boxes(kind):
    out = []
    if kind == "text":
        for it in B.items:
            if it[0] in ("gr_line", "gr_poly") and sexp.find(it, "layer")[1].endswith("SilkS"):
                pts = ([sexp.find(it, "start"), sexp.find(it, "end")] if it[0] == "gr_line"
                       else [q for q in sexp.find(it, "pts")[1:]])
                xs = [q[1] - OX for q in pts]; ys = [OY - q[2] for q in pts]
                out.append((min(xs) - 0.45, min(ys) - 0.45, max(xs) + 0.45, max(ys) + 0.45))
                continue
            if it[0] != "gr_text":
                continue
            at, eff = sexp.find(it, "at"), sexp.find(it, "effects")
            size = sexp.find(sexp.find(eff, "font"), "size")[1]
            w, h = len(it[1]) * 0.85 * size + 1.0, 1.25 * size + 1.0      # +0.5 mm around: no via looks like a dot
            if len(at) > 3 and at[3] in (90, 270):
                w, h = h, w
            x, y = at[1] - OX, OY - at[2]
            out.append((x - w / 2, y - h / 2, x + w / 2, y + h / 2))
    else:
        for ref, f in B.fps.items():
            if ref.startswith(("H", "TP")) or f["side"] != "F":
                continue
            xs = [p["x"] - OX for p in f["pads"]]; ys = [OY - p["y"] for p in f["pads"]]
            if xs:
                out.append((min(xs) - 0.5, min(ys) - 0.5, max(xs) + 0.5, max(ys) + 0.5))
    return out


_TXT, _BODY = _boxes("text"), _boxes("body")
stitch = []
yy = 1.0
while yy < BH - 0.9:
    xx = 1.0
    while xx < BW - 0.9:
        ok = all(_dseg(xx, yy, s) > 0.3 + 0.35 for s in _S)
        ok = ok and all(_m.hypot(xx - px, yy - py) - r > 0.3 + 0.35 for px, py, r in _P)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 2.8 + 0.45 for hx, hy in _HOLES)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 1.0 + 0.45 for hx, hy in _TOOL)
        ok = ok and not any(a <= xx <= c and b <= yy <= d for a, b, c, d in _TXT + _BODY)
        ok = ok and all(_m.hypot(xx - sx, yy - sy) > 2.2 for sx, sy in stitch)
        if ok:
            stitch.append((xx, yy)); V(G, xx, yy, 0.6, VD)
        xx += 0.55
    yy += 0.55
print("stitching vias:", len(stitch))
