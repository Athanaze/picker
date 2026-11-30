# Placement (exec'd by layout.py). Board coordinates: origin rear-left, x right, y to the front; KiCad angles.
# Fixed by mechanical/MOUNTING_SPEC.md section 5: outline 24 x 32, M2 holes H1-H3, GH connector centres,
# USB-C centred on the rear edge, BOOT button in the rear half, status LED at the rear-left corner.

# ---------------------------------------------------------------- USB-C (rear edge, centred, face 0.3 mm past the edge)
USB_X, USB_Y = 12.0, 4.67           # footprint origin; its front face is 4.97 mm ahead of it -> y = -0.30
place("J5", USB_X, USB_Y, 0, ref_hide=True)
ESD_X, ESD_Y = 12.475, 10.4
place("D1", ESD_X, ESD_Y, 0, ref_hide=True)          # SRV05-4: D-/D+ run straight through between its pad columns
place("R1", 8.0, 8.6, 180, ref_hide=True)            # CC1 5.1k (pad 1 = CC1 on the right)
place("R2", 15.6, 8.6, 0, ref_hide=True)             # CC2 5.1k (pad 1 = CC2 on the left)

# ---------------------------------------------------------------- BOOT button, MCU, its two passives on the USB side
SW_Y = 14.8
place("SW1", 12.0, SW_Y, 180, ref_hide=True)         # (12, 13) +- 3 per spec; pin 1 (+3V3) rear row, pin 2 (BOOT) front row
MCU_Y = 22.6
place("U1", 12.0, MCU_Y, 270, ref_hide=True)         # USB pins 17/18 in the rear-facing row
place("C3", 11.9, 18.1, 180, ref_hide=True)          # 100n between pin 16 (VDD) and pin 15 (GND)
place("R3", 14.4, 18.1, 0, ref_hide=True)            # BOOT 5.1k: pad 1 sits on the D+ trace next to pin 18
place("C9", 17.25, 17.35, 180, ref_hide=True)        # 10u VDD bulk where +3V3 enters U1's area (about 9 mm of
#                                                      trace and 2 vias from pin 16, see layout_route.py F.)

# ---------------------------------------------------------------- FSR connectors (MOUNTING_SPEC P5), mating faces outward
GH_IN = 3.25                         # origin inset: mounting pads end 0.30 mm from the edge, mating face 0.525 mm in
place("J1", GH_IN, 10.5, 270, ref_hide=True)         # F1 thumb  (left edge, rear)
place("J2", GH_IN, 21.5, 270, ref_hide=True)         # F2 index  (left edge, front)
place("J3", BW - GH_IN, 21.5, 90, ref_hide=True)     # F3 middle (right edge, front)
place("J4", BW - GH_IN, 10.5, 90, ref_hide=True)     # F4 ring   (right edge, rear)
# 22k pull-down + 100n per channel next to its connector (user-swappable 0603); the input pad lines up with the
# connector's input pin
place("R7", 6.95, 10.7, 90, ref_hide=True)           # F1: input at y 9.875
place("C5", 8.2, 10.7, 90, ref_hide=True)
place("R8", 7.4, 22.95, 90, ref_hide=True)           # F2: input at y 22.125
place("C6", 7.4, 20.05, 270, ref_hide=True)
place("R9", 16.6, 22.95, 90, ref_hide=True)          # F3: input at y 22.125
place("C7", 16.6, 25.75, 270, ref_hide=True)
place("R10", 16.4, 11.0, 180, ref_hide=True)         # F4: input at y 9.875
place("C8", 16.4, 9.75, 180, ref_hide=True)

# ---------------------------------------------------------------- 3.3 V regulator + status LED, rear-left corner
place("U2", 3.2, 5.0, 0, ref_hide=True)              # GND top-left, VOUT bottom-left, VIN right
place("C1", 5.85, 5.4, 270, ref_hide=True)           # VBUS 10u (pad 1 up)
place("C2", 2.4, 2.6, 0, ref_hide=True)              # 3V3 10u
place("D3", 2.4, 1.0, 0, ref_hide=True)              # status LED (PB12), MOUNTING_SPEC P10
place("R6", 4.9, 1.0, 180, ref_hide=True)
# power LED, left edge between J1 and J2
place("R5", 6.6, 16.9, 0, ref_hide=True)
place("D2", 6.6, 15.4, 0, ref_hide=True)

# ---------------------------------------------------------------- PC3 (RST) pull-up + cap, in front of the MCU
place("R4", 12.975, MCU_Y + 4.75, 270, ref_hide=True)
place("C4", 13.95, MCU_Y + 4.75, 90, ref_hide=True)

# ---------------------------------------------------------------- test pads, bottom side (positions set in layout_route.py)
TPXY = {"TP1": (16.1, 18.6), "TP2": (16.1, 20.6), "TP6": (16.1, 22.6),     # SDI column: DIO, DCK, GND
        "TP4": (8.3, 28.7), "TP3": (8.3, 30.7),                             # UART: RX, TX
        "TP5": (15.15, 28.6)}                                               # +3V3
for ref, (x, y) in TPXY.items():
    place(ref, x, y, 0, side="B", ref_hide=True)

# ---------------------------------------------------------------- M2 holes (MOUNTING_SPEC P7, exact) and tooling holes (P8)
place("H1", 3.0, 29.0, 0, ref_hide=True)
place("H2", 21.0, 29.0, 0, ref_hide=True)
place("H3", 21.0, 3.0, 0, ref_hide=True)
# JLC: "two or three tooling holes ... in opposite corners of the PCB and as far apart from one another as
# practical" (holes that do not follow this are ignored and JLC drills its own). Three corners carry an M2 hole,
# so each tooling hole sits between that hole and the board corner, on the diagonal, inside the M2 hole's copper
# keep-out: 0.72 mm of laminate to the board edges and 0.73 mm to the M2 hole (JLC: hole to hole >= 0.45 mm).
# TH1 and TH3 are the diagonal pair (36.4 mm apart on a 40 mm diagonal); TH2 is the third corner.
TH_IN = 1.3
place("TH1", TH_IN, BH - TH_IN, 0, ref_hide=True)       # front-left corner (next to H1)
place("TH2", BW - TH_IN, BH - TH_IN, 0, ref_hide=True)  # front-right corner (next to H2)
place("TH3", BW - TH_IN, TH_IN, 0, ref_hide=True)       # rear-right corner (next to H3)
