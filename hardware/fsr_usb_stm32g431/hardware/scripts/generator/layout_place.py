# Placement (exec'd by layout.py). Board coords: 28.0 x 34.0 mm, origin rear-left, +x right, +y front.
# Fits inside existing saddle flat seat (29 x 36 mm) and preserves exact Rev-A 18.0 x 26.0 mm M2 hole spacing
# and wrist-roll centerline (x = 14.0 mm -> hand X = 24.5 mm).

# ============================================================ 1. USB-C, CC, ESD, BOOT button (rear-center)
USB_X, USB_Y = 14.0, 4.67
place("J5", USB_X, USB_Y, 0, ref_hide=True)          # face at y=-0.30, pads at y=7.05
place("D1", 14.475, 10.15, 0, ref_hide=True)         # SRV05-4: DM left (14.25), DP right (14.70), clear of J5, CC2 & SW1!
place("R1", 10.1, 8.60, 180, ref_hide=True)          # CC1 5.1k (pad 1 right)
place("R2", 17.9, 8.60, 0, ref_hide=True)            # CC2 5.1k (pad 1 left)
place("SW1", 14.0, 14.55, 180, ref_hide=True)        # BOOT switch (center x=12..16 open for USB D-/D+ on F.Cu, clear of D1 & U1!)

# ============================================================ 2. MCU (STM32G431CBT6, LQFP-48, center)
MCU_X, MCU_Y = 14.0, 22.4
place("U1", MCU_X, MCU_Y, 270, ref_hide=True)        # Side 3 (USB_DM/DP #33/34) rear; Side 1 (FSR PA0-3 + IMU_INT) front; Side 2 (SPI1/OPAMP3) left; Side 4 (SWD/I2C1/BOOT0) right
# MCU decoupling bank (DS12589 Fig. 16, tight <1.5 mm loops):
place("C11", 18.7, 16.65, 0, ref_hide=True)          # 100n at VDD36/VSS35 (bottom-right of U1)
place("C10", 8.2, 19.7, 90, ref_hide=True)           # 100n at VDD24/VSS23 (lower-left of U1)
place("C12", 8.2, 21.7, 90, ref_hide=True)           # 100n at VDDA21/VREF+20/VSSA19
place("C13", 8.2, 23.7, 90, ref_hide=True)           # 1u   at VDDA21/VREF+20/VSSA19
place("C9",  19.8, 25.2, 270, ref_hide=True)         # 100n at VDD48/VSS47 & VBAT1 (rot=270: +3V3 top faces U1.48, GND bot faces U1.47!)
place("C3",  22.6, 26.7, 0, ref_hide=True)           # 10u MCU VDD bulk (clear of C9, J3, H2, C7)
place("C4",  12.6, 28.45, 180, ref_hide=True)        # 100n NRST (rot=180: pad 1 NRST right faces U1.7, pad 2 GND left!)

# ============================================================ 3. 3.3V LDO, STAT (Green) & FAULT (Red) LEDs (rear-left)
place("D2", 2.4, 1.5, 0, ref_hide=True)              # Green STAT LED (KT-0805G Basic, rear-left corner)
place("R5", 5.8, 1.5, 180, ref_hide=True)            # 220R STAT LED resistor
place("D3", 2.1, 3.3, 0, ref_hide=True)              # Red FAULT/CRASH LED (KT-0603R Basic)
place("R6", 4.7, 3.3, 180, ref_hide=True)            # 1k FAULT LED resistor
place("U2", 2.8, 5.8, 0, ref_hide=True)              # XC6206P332MR-G LDO
place("C1", 6.2, 6.4, 270, ref_hide=True)            # 10u VBUS input cap
place("C2", 7.6, 3.6, 90, ref_hide=True)             # 10u +3V3 output cap

# VBUS/2 ADC1_IN14 divider (left-rear of U1, right beside J5.A4 VBUS & U1 pin 25 PB11!)
place("R15", 9.6, 11.4, 270, ref_hide=True)          # 10k top (VBUS -> VBUS_DIV)
place("R16", 9.6, 13.4, 90, ref_hide=True)           # 10k bot (VBUS_DIV -> GND)
place("C14", 9.6, 15.4, 90, ref_hide=True)           # 100n filter (VBUS_DIV -> GND)

# BOOT0 resistor pair (right-mid, between SW1 and U1 pin 45 PB8-BOOT0)
place("R4", 20.1, 18.2, 90, ref_hide=True)           # 1k BOOT0 series
place("R3", 21.3, 18.2, 90, ref_hide=True)           # 10k BOOT0 pull-down

# ============================================================ 4. 4x FSR400B Connectors + 220R Short Limit + 22k/100n (0603)
GH_IN = 3.25
place("J1", GH_IN, 11.5, 270, ref_hide=True)         # F1 thumb  (left-rear)
place("J2", GH_IN, 22.5, 270, ref_hide=True)         # F2 index  (left-front)
place("J3", BW - GH_IN, 22.5, 90, ref_hide=True)     # F3 middle (right-front)
place("J4", BW - GH_IN, 11.5, 90, ref_hide=True)     # F4 ring   (right-rear)

# F1 (J1): R11 (220R), R7 (22k), C5 (100n)
place("R11", 7.1, 13.0, 270, ref_hide=True)          # 220R
place("R7",  7.1, 10.0, 90, ref_hide=True)           # 22k
place("C5",  8.5, 10.0, 90, ref_hide=True)           # 100n

# F2 (J2): R12 (220R), R8 (22k), C6 (100n)
place("R12", 7.0, 21.8, 270, ref_hide=True)          # 220R right beside J2.2
place("R8",  1.9, 26.7, 0, ref_hide=True)            # 22k (above J2, clear of H1)
place("C6",  4.8, 26.7, 0, ref_hide=True)            # 100n (above J2, clear of H1)

# F3 (J3): R13 (220R), R9 (22k), C7 (100n)
place("R13", 21.0, 21.0, 90, ref_hide=True)          # 220R
place("R9",  21.0, 24.0, 90, ref_hide=True)          # 22k
place("C7",  26.0, 26.75, 0, ref_hide=True)          # 100n (above J3, clear of H2)

# F4 (J4): R14 (220R), R10 (22k), C8 (100n)
place("R14", 21.0, 13.0, 270, ref_hide=True)         # 220R
place("R10", 21.0, 10.0, 90, ref_hide=True)          # 22k
place("C8",  19.6, 10.0, 90, ref_hide=True)          # 100n

# ============================================================ 5. Tier 2: 6-Axis IMU (LSM6DSVETR, front-left, SPI facing U1!)
place("U3", 10.0, 31.1, 180, ref_hide=True)          # LGA-14L rot=180: SPI pins 12/13/14 face bottom toward U1 PA4-PA7!
place("R17", 8.4, 28.45, 0, ref_hide=True)           # 10k IMU_CS pull-up (clear of H1, U3, U1!)
place("C15", 8.8, 33.2, 0, ref_hide=True)            # 100n at U3 VDD (pin 8) & GND (pin 7), <1 mm loop!
place("C16", 12.6, 32.1, 90, ref_hide=True)          # 100n at U3 VDD_IO (pin 5), clear of U3 pin-1 dot!

# ============================================================ 6. Tier 3: Top-Port Analog MEMS Mic (ZTS6216, left-mid island!)
place("MK1", 2.2, 17.0, 270, ref_hide=True)          # ZTS6216 rot=270: pin 1 OUT top-right, pin 4 VDD bot-right, pins 2/3 GND left!
place("R18", 5.2, 15.8, 180, ref_hide=True)          # 220R MIC_VDD RC filter
place("C18", 4.8, 17.1, 0, ref_hide=True)            # 1u MIC_VDD filter cap
place("C17", 4.8, 18.2, 0, ref_hide=True)            # 100n MIC_VDD HF bypass
place("R23", 6.20, 17.90, 270, ref_hide=True)        # 1k anti-alias series R (MIC_RAW top -> MIC_LPF bot, reuses C11702)
place("C21", 7.20, 17.90, 90, ref_hide=True)         # 10n anti-alias shunt C (MIC_LPF bot -> GND top + local GND via)
place("C19", 8.25, 17.86, 90, ref_hide=True)         # 1u AC-coupling (MIC_LPF bot -> MIC_IN top -> U1.18 PB2 OPAMP3_VINM0)
place("R19", 7.1, 16.0, 90, ref_hide=True)           # 100k MIC_BIAS top
place("R20", 8.2, 16.0, 90, ref_hide=True)           # 100k MIC_BIAS bot
place("C20", 8.5, 13.0, 90, ref_hide=True)           # 1u MIC_BIAS bypass

# ============================================================ 7. Qwiic I2C1 Expansion (J6 populated, front-right-center)
place("J6", 16.8, 30.6, 180, ref_hide=True)          # Mating face inside front edge, pads >= 0.43 mm from edge!
place("R21", 19.7, 20.6, 270, ref_hide=True)         # 4.7k I2C1_SCL pull-up (rot=270: +3V3 pad 1 faces R22.1 directly!)
place("R22", 19.7, 22.8, 90, ref_hide=True)          # 4.7k I2C1_SDA pull-up (pad 1 +3V3 faces R21.1 directly, clear of C9!)

# ============================================================ 8. Bottom Debug Test Pads (B.Cu, centered under U1 body, outside USB corridor!)
TPXY = {
    "TP1": (16.4, 20.0),   # SWDIO
    "TP2": (16.4, 22.0),   # SWCLK
    "TP4": (16.4, 24.0),   # TX (USART1_TX PB6)
    "TP3": (13.8, 24.0),   # NRST
    "TP5": (11.6, 24.0),   # +3V3
    "TP6": (13.8, 21.6),   # GND
}
for ref, (x, y) in TPXY.items():
    place(ref, x, y, 0, side="B", ref_hide=True)

# ============================================================ 9. M2 Mounting Holes (exact Rev-A 18x26 mm spacing) & JLC Tooling Holes
place("H1", 5.0, 30.0, 0, ref_hide=True)
place("H2", 23.0, 30.0, 0, ref_hide=True)
place("H3", 23.0, 4.0, 0, ref_hide=True)
TH_IN = 1.3
place("TH1", TH_IN, BH - TH_IN, 0, ref_hide=True)
place("TH2", BW - TH_IN, BH - TH_IN, 0, ref_hide=True)
place("TH3", BW - TH_IN, TH_IN, 0, ref_hide=True)
