# Routing (exec'd by layout.py). Relative coordinates (RP2040 centre = 0,0).
G, V33, V33A, V11, VB = "GND", "+3V3", "+3V3A", "+1V1", "VBUS"
def n(s): return "/" + s
WQ = 0.127      # QSPI / fan-out width (0.4 mm pitch, 45 deg fan -> 0.156 mm gaps)

# ============================================================ A. RP2040 core (RPi minimal design)
# inner +3V3 ring and +1V1 C-band inside the pad ring (copied from RPI-RP2040-MINIMAL R3)
Z(V33, "F.Cu", [(-2.8, -2.8), (2.8, -2.8), (2.8, 2.8), (-2.8, 2.8)], priority=1, clearance=0.15,
  min_thickness=0.15, thermal_gap=0.508, thermal_bridge=0.508, name="core_3v3_ring")
Z(V11, "F.Cu", [(2, -1.8), (-1.6, -1.8), (-1.6, 1.6), (1, 1.6), (1, 2.4), (0.2, 2.4), (0.2, 2.2), (-2.2, 2.2),
                (-2.2, -2.2), (0.6, -2.2), (0.6, -2.4), (1, -2.4), (1, -2.8), (2, -2.8)],
  priority=3, clearance=0.15, min_thickness=0.15, thermal_gap=0.508, thermal_bridge=0.508, name="core_1v1")
for pts in ([(-3.4, -2.6), (-2.6, -2.6)], [(-3.4, 1.0), (-2.6, 1.0)], [(3.4, 1.0), (2.6, 1.0)],
            [(0.2, 3.4), (0.2, 2.8), (0.0, 2.6)], [(0.2, -3.4), (0.2, -2.6)], [(0.6, -3.4), (0.6, -2.8), (0.4, -2.6)],
            [(3.4, -2.6), (2.6, -2.6)]):
    T(V33, pts, 0.2)
T(V33, [(2.2, -3.4), (2.2, -2.8), (2.3, -2.7)], 0.15)
T(V11, [(1.8, -3.4), (1.8, -2.6)], 0.2)
# DVDD pins 50 / 23 reach the 1V1 band through short bottom-layer jumpers (as RPi minimal design)
V(V11, 0.7, -2.1); V(V11, 0.6, 2.1); V(V11, -0.22, -4.8); V(V11, 0.8, 5.2)
T(V11, [(-0.2, -3.4), (-0.2, -4.4), (-0.22, -4.8)], 0.2)
T(V11, [(-0.22, -4.8), (-0.2, -4.6), (-0.2, -2.99), (0.69, -2.1), (0.7, -2.1)], 0.4, "B.Cu")
T(V11, [(0.6, 3.4), (0.6, 5.0), (0.8, 5.2)], 0.2)
T(V11, [(0.8, 5.2), (0.59, 4.99), (0.59, 2.11), (0.6, 2.1)], 0.4, "B.Cu")
# TESTEN -> GND: via as early on the 45-degree run as XIN allows, so it stays clear of the bottom label block
T(G, [(-1.0, 3.4), (-1.0, 4.654), (-2.0, 5.654)], 0.15); V(G, -2.0, 5.654)   # TESTEN

# ============================================================ B. decoupling
T(V33, [(-3.4, -2.6), (-5.6, -2.6), P("C3", "1")], 0.2)
T(G, [P("C3", "2"), (-7.8, -3.0)], 0.3); V(G, -7.8, -3.0)
T(V33, [(-3.4, 1.0), (-5.8, 1.0), P("C4", "1")], 0.2)
T(G, [P("C4", "2"), (-7.8, 1.2)], 0.3); V(G, -7.8, 1.2)
T(V33, [(0.2, 3.4), (0.2, 5.505), (0.381, 5.686), P("C5", "1")], 0.2)
T(G, [P("C5", "2"), (0.381, 7.782)], 0.3); V(G, 0.381, 7.782)
T(V11, [(0.8, 5.2), (1.5, 5.9), P("C10", "1")], 0.2)
T(G, [P("C10", "2"), (1.5, 7.782)], 0.3); V(G, 1.5, 7.782)
c8a = P("C8", "1")
T(V33, [(0.6, -3.4), (0.6, -4.2), (0.32, -4.48), (0.32, c8a[1] + 0.5), (c8a[0], c8a[1])], 0.15)
T(V11, [(-0.22, -4.8), (-0.6, -5.18), P("C9", "1")], 0.2)
V(G, -0.9, -7.3)
T(G, [P("C9", "2"), (-1.05, -6.95), (-0.9, -7.3)], 0.3)
T(G, [P("C8", "2"), (-0.9, -7.3)], 0.3)
T(V11, [(1.8, -3.4), (1.8, -4.0), P("C11", "1")], 0.2)                 # pin 45 VREG_VOUT -> C11 (1u)
T(G, [P("C11", "2"), (P("C11", "2")[0], -7.4)], 0.3); V(G, P("C11", "2")[0], -7.4)
# pin 44 VREG_VIN -> its own 1u (C12) on a 3.8 mm trace, as in the RPi minimal design (it also reaches the
# inner +3V3 ring through the short stub above)
T(V33, [(2.2, -3.4), (2.2, -3.9), (3.0, -4.7)], 0.15)               # 0.15 between pin 43 and pin 45's trace
T(V33, [(3.0, -4.7), (4.0, -4.7), (4.45, -5.15), P("C12", "1")], 0.2)
T(G, [P("C12", "2"), (P("C12", "2")[0], -7.4)], 0.3); V(G, P("C12", "2")[0], -7.4)
T(V33A, [(2.6, -3.4), (2.6, -3.75), (2.9, -4.05), P("C13", "1")], 0.2)  # pin 43 ADC_AVDD -> C13, 1.1 mm
T(G, [P("C13", "2"), (5.15, -4.05)], 0.3); V(G, 5.15, -4.05)
T(V33, [(3.4, -2.6), (6.6, -2.6), (7.32, -3.32)], 0.2)                 # pin 42; C7 pad 1 sits on it
T(V33, [(6.6, -2.6), P("C7", "1")], 0.2)
T(G, [P("C7", "2"), (6.6, -4.6)], 0.3); V(G, 6.6, -4.6)
c6a = P("C6", "1")
T(V33, [(3.4, 1.0), c6a], 0.2)                                         # pin 33
T(V33, [c6a, (P("R7", "1")[0], c6a[1]), P("R7", "1")], 0.2)           # RUN pull-up gets 3V3 here
T(G, [P("C6", "2"), (P("C6", "2")[0], 0.15)], 0.3); V(G, P("C6", "2")[0], 0.15)

# ============================================================ C. crystal (RPi network, moved up)
c16 = P("C16", "1"); c17 = P("C17", "1"); y1 = P("Y1", "1"); y3 = P("Y1", "3")
T(n("XIN"), [(-0.6, 3.4), (-0.6, 4.938), (-1.4, 5.738), (-1.4, c16[1] - 0.58), c16,
             (0.0, c16[1] + 0.82), (0.0, y1[1] - 0.85), (y1[0] + 0.25, y1[1])], 0.15)
T(n("XOUT"), [(-0.2, 3.4), (-0.2, 5.1), (-0.7, 5.6), P("R5", "2")], 0.15)
T(n("XO_R"), [P("R5", "1"), (-0.7, 7.6), (c17[0] - 0.52, c17[1]), c17, (c17[0], y3[1] - 0.28), y3], 0.15)
T(G, [P("C16", "2"), (-2.5, c16[1])], 0.3); V(G, -2.5, c16[1])
T(G, [P("C17", "2"), (2.55, c17[1])], 0.3); V(G, 2.55, c17[1])
T(G, [P("Y1", "4"), (-2.3, P("Y1", "4")[1])], 0.3); V(G, -2.3, P("Y1", "4")[1])
T(G, [P("Y1", "2"), (2.35, P("Y1", "2")[1])], 0.3); V(G, 2.35, P("Y1", "2")[1])
Z(G, "F.Cu", [(-3.3, 8.0), (2.95, 8.0), (2.95, 12.9), (-3.3, 12.9)], priority=2, clearance=0.2, name="xtal_gnd")

# ============================================================ D. USB-C, CC, ESD, 27R
jy = P("J1", "A6")[1]                       # pad row centre
xb6, xa7, xa6, xb7 = P("J1", "B6")[0], P("J1", "A7")[0], P("J1", "A6")[0], P("J1", "B7")[0]
YU = jy + 1.6                               # bottom of the D- "U"
# D-: U joining A7 and B7 on top
T(n("USB_DM_C"), [(xa7, jy), (xa7, YU), (xb7, YU), (xb7, jy)], 0.2)
# D+: A6 drops to a via inside the U, joined on the bottom layer to the via under B6
yv_in, yv_out = jy + 1.02, jy + 1.05
V(n("USB_DP_C"), xa6, yv_in, 0.5, 0.3); V(n("USB_DP_C"), xb6, yv_out, 0.5, 0.3)
T(n("USB_DP_C"), [(xa6, jy), (xa6, yv_in)], 0.2)
T(n("USB_DP_C"), [(xb6, jy), (xb6, yv_out)], 0.2)
T(n("USB_DP_C"), [(xb6, yv_out), (xa6, yv_in)], 0.25, "B.Cu")
# through the SRV05-4 (flow-through between its pad columns), then the 27R pair
d1 = P("D1", "1"); d6 = P("D1", "6"); r3a = P("R3", "1"); r4a = P("R4", "1")
ych = P("D1", "3")[1] + 0.6                 # channel exit below the bottom pads
XP, XM, WU = 1.475, 1.875, 0.25            # coupled pair in the ESD channel: 0.25 / 0.15 mm (~110 ohm diff.)
T(n("USB_DP_C"), [(xb6, yv_out), (xb6, d1[1]), (1.2, d1[1])], 0.2)
T(n("USB_DP_C"), [(1.2, d1[1]), (XP, d1[1] + 0.275), (XP, ych), (r3a[0], ych + (XP - r3a[0])), r3a], WU)
T(n("USB_DM_C"), [(xb7, YU), (xb7, d6[1]), (2.15, d6[1])], 0.2)
T(n("USB_DM_C"), [(2.15, d6[1]), (XM, d6[1] + 0.275), (XM, ych), (r4a[0], ych + (r4a[0] - XM)), r4a], WU)
r3b = P("R3", "2"); r4b = P("R4", "2")
T(n("USB_DP"), [r3b, (r3b[0], r3b[1] + 0.45), (1.0, r3b[1] + 0.5), (1.0, -3.4)], WU)
T(n("USB_DM"), [r4b, (r4b[0], r4b[1] + 0.4), (1.4, r4b[1] + 0.4 + (r4b[0] - 1.4)), (1.4, -3.4)], WU)
# ESD GND + VP
T(G, [P("D1", "2"), (-0.6, P("D1", "2")[1])], 0.3); V(G, -0.6, P("D1", "2")[1])
d5 = P("D1", "5")
T(VB, [d5, (3.95, d5[1])], 0.3); V(VB, 3.95, d5[1])
T(VB, [(3.95, d5[1]), (3.6, d5[1] - 0.35), (3.6, jy - 1.2)], 0.3, "B.Cu")
# CC pull-downs
T(n("CC1"), [P("J1", "A5"), (P("J1", "A5")[0], P("R1", "1")[1] - 0.3), P("R1", "1")], 0.2)
T(n("CC2"), [P("J1", "B5"), (P("J1", "B5")[0], P("R2", "1")[1] - 0.3), P("R2", "1")], 0.2)
ga, gb = P("J1", "A1"), P("J1", "B1")
T(G, [ga, (ga[0], P("R1", "2")[1])], 0.3); V(G, ga[0], P("R1", "2")[1])
T(G, [P("R1", "2"), (ga[0], P("R1", "2")[1])], 0.3)
T(G, [gb, (gb[0], jy + 0.75), (-2.0, -11.6)], 0.3); V(G, -2.0, -11.6)
T(G, [P("R2", "2"), (-2.0, -11.6)], 0.3)
# VBUS: both receptacle VBUS pads -> vias behind the pads -> bottom bus under the connector body
vl, vr = P("J1", "B4"), P("J1", "A4")
YVB = jy - 1.2                              # via row behind the pads
T(VB, [vl, (vl[0], vl[1] - 0.6), (-0.25, YVB)], 0.3); V(VB, -0.25, YVB)
T(VB, [vr, (vr[0], vr[1] - 0.6), (3.6, YVB)], 0.3); V(VB, 3.6, YVB)
YB = jy - 2.1                               # bottom VBUS bus
T(VB, [(-0.25, YVB), (0.65, YB), (7.6, YB)], 0.4, "B.Cu")
T(VB, [(3.6, YVB), (3.6, YB)], 0.4, "B.Cu")
V(VB, 7.6, YB)

# ============================================================ E. 3.3 V LDO, 3V3 / 3V3A
vin = P("U3", "3"); vout = P("U3", "2"); ugnd = P("U3", "1")
c1a, c1b = P("C1", "1"), P("C1", "2"); c2a, c2b = P("C2", "1"), P("C2", "2")
T(VB, [(7.6, YB), (7.6, vin[1]), vin, c1a], 0.4)
T(G, [c1b, (c1b[0] + 0.85, c1b[1])], 0.4); V(G, c1b[0] + 0.85, c1b[1])
T(G, [ugnd, (ugnd[0], ugnd[1] + 1.0)], 0.4); V(G, ugnd[0], ugnd[1] + 1.0)
T(G, [c2b, (c2b[0] + 0.85, c2b[1])], 0.4); V(G, c2b[0] + 0.85, c2b[1])
T(V33, [vout, (vout[0], c2a[1]), c2a], 0.4)
# 3V3 trunk: LDO -> chip corner (R8, C7 -> pin 42 -> inner ring; C12 hangs on pin 44, see B.)
r8a, r8b = P("R8", "1"), P("R8", "2")
T(V33, [vout, (vout[0], -8.6), (8.4, -6.45), (r8a[0] + 0.4, -6.45), r8a], 0.4)
T(V33, [(8.4, -6.45), (7.32, -5.37), (7.32, -3.32)], 0.4)              # trunk -> pin-42 trace -> inner ring
# 3V3 to the flash: via near C2, bottom trace under the USB-C body, via next to U2 VCC
V(V33, 11.3, -17.4)
T(V33, [c2a, (11.3, -17.4)], 0.3)
YF = -16.65
T(V33, [(11.3, -17.4), (10.55, YF), (-3.8, YF)], 0.4, "B.Cu")
V(V33, -3.8, YF)
u8 = P("U2", "8"); c15a = P("C15", "1")
T(V33, [(-3.8, YF), (-3.8, u8[1] - 0.5), (u8[0] + 0.6, u8[1] - 0.5), (u8[0] + 0.45, u8[1])], 0.3)
T(V33, [(-3.8, c15a[1]), c15a], 0.3)
T(G, [P("C15", "2"), (P("C15", "2")[0] - 0.9, P("C15", "2")[1])], 0.3)
V(G, P("C15", "2")[0] - 0.9, P("C15", "2")[1])
# power LED
T(V33, [(vout[0], P("R9", "1")[1]), P("R9", "1")], 0.3)
T(n("PWR_LED"), [P("R9", "2"), P("D2", "2")], 0.2)
T(G, [P("D2", "1"), (P("D2", "1")[0], P("D2", "1")[1] - 0.95)], 0.3); V(G, P("D2", "1")[0], P("D2", "1")[1] - 0.95)
# +3V3A: R8 / C14 / C13 at the ADC_AVDD pin, bottom-layer line to the FSR "+" pads on the right edge
c13a = P("C13", "1"); c14a, c14b = P("C14", "1"), P("C14", "2")
T(V33A, [c13a, (c13a[0], -3.1), (r8b[0], -3.1), r8b], 0.25)            # R8 -> C13 at the ADC_AVDD pin
T(V33A, [r8b, c14a], 0.25)
T(G, [c14b, (c14b[0] + 0.85, c14b[1])], 0.3); V(G, c14b[0] + 0.85, c14b[1])
V(V33A, 5.0, -8.2)
T(V33A, [c14a, (5.0, -8.2)], 0.25)
XR = P("J5", "1")[0]
# bottom feed to the four FSR "3V3" pads; it bends around the 2.8 mm copper keep-out of mounting hole H3
T(V33A, [(5.0, -8.2), (5.4, -8.6), (10.6, -8.6), (11.35, -7.85), (11.35, -4.35), (11.85, -3.85),
         (XR - 0.5, -3.85), (XR, -3.35), (XR, P("J2", "1")[1])], 0.3, "B.Cu")

# ============================================================ F. QSPI flash
u = {k: P("U2", k) for k in "12345678"}
T(n("QSPI_SD3"), [(-0.6, -3.4), (-0.6, -4.0), (-3.55, -6.95), (-3.55, u["7"][1]), (u["7"][0] + 0.8, u["7"][1])], WQ)
T(n("QSPI_SCLK"), [(-1.0, -3.4), (-1.0, -4.0), (-3.95, -6.95), (-3.95, u["6"][1]), (u["6"][0] + 0.8, u["6"][1])], WQ)
T(n("QSPI_SD0"), [(-1.4, -3.4), (-1.4, -4.0), (-4.35, -6.95), (-4.35, u["5"][1]), (u["5"][0] + 0.8, u["5"][1])], WQ)
for net, px, yh, lane, pin in (("QSPI_SD2", -1.8, -9.1, -13.6, "3"), ("QSPI_SD1", -2.2, -8.6, -13.9, "2"),
                               ("QSPI_SS", -2.6, -8.0, -14.2, "1")):
    c = px + 4.0
    T(n(net), [(px, -3.4), (px, -4.0), (yh + c, yh), (lane, yh), (lane, u[pin][1]), (u[pin][0] - 0.8, u[pin][1])], WQ)
T(G, [u["4"], (u["4"][0] + 1.5, u["4"][1])], 0.3); V(G, u["4"][0] + 1.5, u["4"][1])
# BOOTSEL: R6 sits on the QSPI_SS line, BOOT_N to the button
sw1a = P("SW1", "1", 0)
T(n("BOOT_N"), [P("R6", "2"), (P("R6", "2")[0], sw1a[1] - 0.85), (sw1a[0] - 0.4, sw1a[1] - 0.45), sw1a], 0.2)
sw1g = P("SW1", "2", 0)
T(G, [sw1g, (sw1g[0] + 0.0, sw1g[1] - 0.9)], 0.3); V(G, sw1g[0], sw1g[1] - 0.9)

# ============================================================ G. RUN / RESET, SWD, status LED
sw2a = P("SW2", "1", 1)
T(n("RUN"), [(1.8, 3.4), (1.8, 4.2), (3.2, 4.2), (3.2, 13.75), (sw2a[0], 13.75), sw2a], 0.2)
T(n("RUN"), [(3.2, 4.2), (P("R7", "2")[0], 4.2 - (P("R7", "2")[0] - 3.2)), P("R7", "2")], 0.2)
sw2g = P("SW2", "2", 0)                       # upper GND pad: the lower one is next to hole H2's keep-out
T(G, [sw2g, (sw2g[0] - 0.97, sw2g[1])], 0.3); V(G, sw2g[0] - 0.97, sw2g[1])
T(n("SWDIO"), [(1.4, 3.4), (1.4, 4.4), (1.9, 4.9), (2.65, 4.9)], 0.15); V(n("SWDIO"), 2.65, 4.9)
T(n("SWCLK"), [(1.0, 3.4), (1.0, 4.45), (2.3, 5.75), (2.3, 6.75)], 0.15); V(n("SWCLK"), 2.3, 6.75)
T(n("SWDIO"), [(2.65, 4.9), (5.6, 4.9), (5.9, 5.2), (5.9, 7.2), P("TP2", "1")], 0.2, "B.Cu")
T(n("SWCLK"), [(2.3, 6.75), (3.25, 7.7), P("TP1", "1")], 0.2, "B.Cu")
T(n("LED_GP25"), [(3.4, -0.6), (6.0, -0.6), P("R10", "1")], 0.2)
T(n("LED_K"), [P("R10", "2"), P("D3", "2")], 0.2)
d3k = P("D3", "1")                            # GND via left of the LED: the bottom "DIO" label is to the right
T(G, [d3k, (5.0, d3k[1])], 0.3); V(G, 5.0, d3k[1])

# ============================================================ H. FSR channels
fin = {1: P("J2", "2"), 2: P("J3", "2"), 3: P("J4", "2"), 4: P("J5", "2")}
T(n("F1_IN"), [(3.4, -1.0), (7.5, -1.0), (7.5, fin[1][1]), fin[1]], 0.2)
T(n("F2_IN"), [(3.4, -1.4), (9.0, -1.4), (9.0, fin[2][1]), fin[2]], 0.2)
T(n("F3_IN"), [(3.4, -1.8), (10.5, -1.8), (10.5, fin[3][1]), fin[3]], 0.2)
T(n("F4_IN"), [(3.4, -2.2), (11.8, -2.2), (12.14, fin[4][1]), fin[4]], 0.2)
for cref, vy in (("C18", 2.1), ("C19", 1.55), ("C20", 1.15), ("C21", -5.05)):
    p2 = P(cref, "2")
    T(G, [p2, (p2[0] + (0.1 if cref == "C18" else 0.0), vy)], 0.3); V(G, p2[0] + (0.1 if cref == "C18" else 0.0), vy)
V(G, 12.1, 0.0); T(G, [P("R14", "2"), (12.1, 0.0), P("R13", "2")], 0.3)
V(G, 12.1, 10.16); T(G, [P("R12", "2"), (12.1, 10.16), P("R11", "2")], 0.3)

# ============================================================ I. ground pours
OUTL = [(BX0 + 0.3, BY0 + 0.3), (BX1 - 0.3, BY0 + 0.3), (BX1 - 0.3, BY1 - 0.3), (BX0 + 0.3, BY1 - 0.3)]
Z(G, "F.Cu", OUTL, priority=0, clearance=0.2, min_thickness=0.2, name="gnd_top")
Z(G, "B.Cu", OUTL, priority=0, clearance=0.2, min_thickness=0.2, name="gnd_bottom")

# ============================================================ J. silkscreen (all text >= 1.0 mm / 0.15 mm)
def ST(t, x, y, size=1.0, angle=0, layer="F.SilkS", justify=None, bold=False):
    B.text(t, OX + x, OY + y, size=size, thick=0.15 if size <= 1.2 else 0.2, layer=layer, angle=angle,
           justify=justify, bold=bold)
for jref, lab in (("J2", "F1"), ("J3", "F2"), ("J4", "F3"), ("J5", "F4")):
    yy = P(jref, "1")[1]
    # top: finger number over the round IN pad, "3V3" over the square pad (both 0.25 mm inboard so the
    # "3V3" strokes stay >= 0.3 mm from the board edge)
    ST(lab, P(jref, "2")[0] - 0.25, yy - 1.75, bold=True)
    ST("3V3", P(jref, "1")[0] - 0.25, yy - 1.75)
    # bottom (where the wires are soldered): finger number beside the pair, IN / 3V3 over each pad
    ST(lab, P(jref, "2")[0] - 2.1, yy, layer="B.SilkS", bold=True)
    ST("IN", P(jref, "2")[0] - 0.25, yy - 1.75, layer="B.SilkS")
    ST("3V3", P(jref, "1")[0] - 0.25, yy - 1.75, layer="B.SilkS")
ST("BOOT", -12.9, -7.7)       # between U2 and SW1, left of R6, above the SW1 GND via
ST("RESET", -12.25, 1.6)
ST("USB", -5.2, -19.0)
ST("PWR", 15.05, -13.2)       # clear of the D2 outline and its GND via
ST("GP25", 7.95, 5.2, angle=90)
ST("FSR-USB", -6.0, 11.4, bold=True)
ST("v1.0", -6.0, 12.8)
# bottom side
ST("FSR-USB", -8.0, 3.4, size=1.5, layer="B.SilkS", bold=True)
ST("RP2040 v1.0", -8.3, 5.5, size=1.2, layer="B.SilkS")    # 0.3 mm left: clear of the TESTEN via
ST("F1-F4: GP26-29", -8.0, 7.4, layer="B.SilkS")
ST("LED: GP25", -8.0, 9.1, layer="B.SilkS")
for tp, lab in (("TP1", "CLK"), ("TP2", "DIO"), ("TP3", "GND")):
    ST(lab, P(tp, "1")[0], P(tp, "1")[1] - 2.35, angle=90, layer="B.SilkS")
ST("SWD", P("TP2", "1")[0], P("TP2", "1")[1] + 1.65, layer="B.SilkS")

# ============================================================ K. GND stitching vias (free spots on both layers)
import math as _m
def _segs():
    out = []
    for it in B.items:
        if it[0] == "segment":
            st = sexp.find(it, "start"); en = sexp.find(it, "end")
            out.append((st[1] - OX, st[2] - OY, en[1] - OX, en[2] - OY, sexp.find(it, "width")[1] / 2))
        elif it[0] == "via":
            at = sexp.find(it, "at"); out.append((at[1] - OX, at[2] - OY, at[1] - OX, at[2] - OY, sexp.find(it, "size")[1] / 2))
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
        _P.append((p["x"] - OX, p["y"] - OY, max(w, h) / 2 + 0.05))
_HOLES = [(P(h, "")[0], P(h, "")[1]) for h in ("H1", "H2", "H3")]
_TOOL = [(P(h, "")[0], P(h, "")[1]) for h in ("TH1", "TH2", "TH3")]   # JLC tooling holes, 1.0 mm keep-out
def _text_boxes():
    """bounding boxes of the board silkscreen texts (KiCad stroke font: glyph advance <= 0.97 x size,
    height incl. stroke ~1.17 x size); all ST() texts are centred."""
    out = []
    for it in B.items:
        if it[0] != "gr_text" or sexp.find(it, "layer")[1] not in ("F.SilkS", "B.SilkS"):
            continue
        at, eff = sexp.find(it, "at"), sexp.find(it, "effects")
        font, just = sexp.find(eff, "font"), sexp.find(eff, "justify")
        if just and ("left" in just or "right" in just):
            raise SystemExit("stitching: justified silk text not supported: %r" % it[1])
        size, th = sexp.find(font, "size")[1], sexp.find(font, "thickness")[1]
        w, h = len(it[1]) * 0.97 * size + th, 1.2 * size
        if at[3] in (90, 270):
            w, h = h, w
        out.append((at[1] - OX - w / 2, at[2] - OY - h / 2, at[1] - OX + w / 2, at[2] - OY + h / 2))
    return out
_TXT = _text_boxes()   # no stitching via under any silkscreen text (it shows through the letters)
_CRT = []   # courtyards to avoid (component bodies)
for ref, f in B.fps.items():
    if ref.startswith(("H", "TP", "J2", "J3", "J4", "J5")):
        continue
    xs = [p["x"] - OX for p in f["pads"]]; ys = [p["y"] - OY for p in f["pads"]]
    if xs:
        _CRT.append((min(xs) - 0.6, min(ys) - 0.6, max(xs) + 0.6, max(ys) + 0.6))
stitch = []
yy = BY0 + 1.2
while yy < BY1 - 1.0:
    xx = BX0 + 1.2
    while xx < BX1 - 1.0:
        ok = all(_dseg(xx, yy, s) > 0.3 + 0.35 for s in _S)
        ok = ok and all(_m.hypot(xx - px, yy - py) - r > 0.3 + 0.35 for px, py, r in _P)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 3.2 for hx, hy in _HOLES)
        ok = ok and all(_m.hypot(xx - hx, yy - hy) > 1.0 + 0.3 + 0.15 for hx, hy in _TOOL)
        ok = ok and not any(a - 0.45 <= xx <= c + 0.45 and b - 0.45 <= yy <= d + 0.45 for a, b, c, d in _TXT)
        ok = ok and not any(a <= xx <= c and b <= yy <= d for a, b, c, d in _CRT)
        ok = ok and all(_m.hypot(xx - sx, yy - sy) > 2.2 for sx, sy in stitch)
        if ok:
            stitch.append((xx, yy)); V(G, xx, yy)
        xx += 1.1
    yy += 1.1
print("stitching vias:", len(stitch))
