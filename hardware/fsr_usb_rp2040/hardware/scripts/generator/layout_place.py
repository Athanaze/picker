# Placement (exec'd by layout.py). Coordinates relative to the RP2040 centre, KiCad angles.
BX0, BY0, BX1, BY1 = -15.0, -20.4, 18.0, 14.6

# ---------------------------------------------------------------- RP2040 + core passives
place("U1", 0, 0, 0, ref_text=(-3.6, -4.6, 0))
place("C8", -0.12, -7.0, 90, ref_hide=True)     # 100n IOVDD49 / USB_VDD48
place("C9", -1.05, -5.85, 90, ref_hide=True)    # 100n DVDD pin 50 (1V1)
# top-right corner, as in the RPi minimal design: the two 1u sit side by side above pins 45/44, each on its
# own short trace (VREG_VOUT C11 <- pin 45, VREG_VIN C12 <- pin 44); this board's extra ADC_AVDD 100n (C13,
# pin 43 is on the filtered +3V3A here) sits right at the chip corner, and C7 (pin 42) on the pin-42 trace.
place("C11", 3.45, -6.13, 90, ref_hide=True)    # 1u VREG_VOUT (1V1), pin 45
place("C12", 4.45, -6.13, 90, ref_hide=True)    # 1u VREG_VIN, pin 44 (3.2 mm, RPi reference 3.17 mm)
place("C13", 3.95, -4.05, 0, ref_hide=True)     # 100n ADC_AVDD (+3V3A), pin 43 (1.1 mm), clear of the body
place("C7", 6.6, -3.23, 90, ref_hide=True)      # 100n IOVDD pin 42 (3.2 mm, reference 2.96 mm)
place("C3", -6.485, -3.0, 180, ref_hide=True)   # 100n IOVDD pin 1
place("C4", -6.485, 1.2, 180, ref_hide=True)    # 100n IOVDD pin 10
place("C6", 4.9, 1.0, 0, ref_hide=True)         # 100n IOVDD pin 33
place("C5", 0.381, 6.485, 270, ref_hide=True)   # 100n IOVDD pin 22
place("C10", 1.5, 6.485, 270, ref_hide=True)    # 100n DVDD pin 23 (1V1)

# ---------------------------------------------------------------- crystal (RPi network)
XY = 10.6
place("R5", -0.7, 6.5, 90, ref_hide=True)
place("C16", -1.3, XY - 2.0, 180, ref_hide=True)
place("C17", 1.3, XY - 2.0, 0, ref_hide=True)
place("Y1", 0, XY + 0.25, 0, ref_hide=True)

# ---------------------------------------------------------------- USB-C, CC, ESD, 27R
JX, JY = 1.675, -15.73
place("J1", JX, JY, 180, ref_hide=True)
place("R1", 3.5, -12.0, 0, ref_hide=True)       # CC1 5.1k
place("R2", -0.85, -12.0, 180, ref_hide=True)   # CC2 5.1k
place("D1", JX, -9.8, 0, ref_hide=True)         # SRV05-4, D+/D- pass between its pad columns
place("R3", 1.05, -6.58, 270, ref_hide=True)    # 27R D+
place("R4", 2.3, -6.58, 270, ref_hide=True)     # 27R D-

# ---------------------------------------------------------------- 3.3 V LDO, bulk caps, power LED
place("U3", 9.6, -17.4, 90, ref_hide=True)      # VIN top, GND bottom-left, VOUT bottom-right
place("C1", 13.0, -18.6, 0, ref_hide=True)      # VBUS 10u
place("C2", 13.0, -16.0, 0, ref_hide=True)      # 3V3 10u
place("R9", 12.6, -11.0, 0, ref_hide=True)
place("D2", 15.05, -11.0, 180, ref_hide=True)
# ADC reference filter +3V3 -> 33R -> +3V3A (next to ADC_AVDD)
place("R8", 6.3, -6.4, 180, ref_hide=True)
place("C14", 6.3, -7.5, 0, ref_hide=True)

# ---------------------------------------------------------------- QSPI flash + BOOTSEL
place("U2", -8.8, -11.7, 0, ref_text=(0, 0, 90))
place("C15", -4.9, -15.4, 180, ref_hide=True)
place("R6", -10.2, -7.52, 270, ref_hide=True)     # on the QSPI_SS line; leaves room for the BOOT label
place("SW1", -11.2, -2.8, 270, ref_hide=True)

# ---------------------------------------------------------------- RESET (RUN), SWD pads, status LED
place("R7", 4.42, 2.4, 270, ref_hide=True)
place("SW2", -11.2, 6.0, 270, ref_hide=True)
place("R10", 6.0, 2.6, 270, ref_hide=True)
place("D3", 6.0, 5.2, 90, ref_hide=True)
place("TP1", 3.9, 7.7, 0, side="B", ref_hide=True)
place("TP2", 6.5, 7.7, 0, side="B", ref_hide=True)
place("TP3", 9.1, 7.7, 0, side="B", ref_hide=True)

# ---------------------------------------------------------------- FSR channels (right edge)
FSR_Y = {"J2": 12.7, "J3": 7.62, "J4": 2.54, "J5": -2.54}   # F1..F4, pad 1 (+3V3A) outside
for jref, yy in FSR_Y.items():
    place(jref, 15.3, yy, 180, ref_hide=True)
# 100n filter caps: pad edge on the F line, between the line turns (close to the RP2040)
place("C18", 6.75, 0.225, 270, ref_hide=True)    # F1 (line y -1.0)
place("C19", 8.25, -0.175, 270, ref_hide=True)   # F2 (line y -1.4)
place("C20", 9.75, -0.575, 270, ref_hide=True)   # F3 (line y -1.8)
place("C21", 9.6, -3.425, 90, ref_hide=True)     # F4 (line y -2.2), hangs above
# 22k pull-downs next to each pad pair (user-swappable 0603)
place("R14", 12.1, -1.715, 270, ref_hide=True)   # F4 run y -2.54, hangs below
place("R13", 12.1, 1.715, 90, ref_hide=True)     # F3 run y  2.54, hangs above
place("R12", 12.1, 8.445, 270, ref_hide=True)    # F2 run y  7.62, hangs below
place("R11", 12.1, 11.875, 90, ref_hide=True)    # F1 run y 12.70, hangs above

# ---------------------------------------------------------------- mounting holes (M2)
# Each hole footprint carries a 2.8 mm copper keep-out on both layers (M2 washer r 2.5 + margin).
place("H1", -12.6, -17.6, 0, ref_hide=True)     # top-left
place("H2", -12.4, 12.5, 0, ref_hide=True)      # bottom-left
place("H3", 14.8, -7.3, 0, ref_hide=True)       # right edge, between the PWR LED and F4

# ---------------------------------------------------------------- JLC SMT tooling holes (1.152 mm NPTH)
# JLC: 2-3 holes in opposite corners, as far apart as practical, in empty space away from traces. Each
# footprint carries a 1.0 mm copper keep-out on both layers. The TL and BL corners hold the M2 holes, so:
place("TH1", -9.0, -18.8, 0, ref_hide=True)     # top-left, right of H1 (1.6 mm from the top edge)
place("TH2", 16.4, -18.8, 0, ref_hide=True)     # top-right corner (1.6 mm from both edges)
place("TH3", 5.6, 13.0, 0, ref_hide=True)       # bottom edge, between the RUN and F1 traces (1.6 mm from the edge)
