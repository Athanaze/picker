"""Typical FSR 400 force -> resistance data, digitized from Interlink's datasheet.

Source: Interlink Electronics, "FSR 400 Series Data Sheet", P/N PDS-10004-C, page 3
("Application Information"). https://www.interlinkelectronics.com/fsr-400-short
The datasheet says about both figures: "the graph values are reference only and actual
values are dependent upon actuation system mechanics and sensor geometry."

How the numbers were taken: page 3 rendered at 400 dpi, the curve's pixels traced per column,
and pixel positions mapped through the gridlines (log-log for the resistance graph, linear for
the VOUT graph). Values are rounded; they describe the *shape* of a typical part, not our parts.

Two figures on that page disagree by a factor of about 1.1-1.8, so both are kept:

GRAPH_RF: the "force vs. resistance" graph (log-log, about 26 g to 1.9 kg).
VOUT_RF:  the "force vs. VOUT" family (V+ = 5 V, RM = 3k / 10k / 30k), converted back with
          R_FSR = RM * (5 V / VOUT - 1) and averaged over the three RM curves (they agree within
          about 15 %, so they describe one sensor curve).

Neither figure says which model of the series it was measured on. Our sensors are FSR400B
"Short Tail" clones from AliExpress, which have no datasheet of their own: calibrate them
(fsr-hand calibrate) instead of trusting these numbers.
"""

# grams, ohms
GRAPH_RF = [
    (26, 180_000), (27, 120_000), (28, 84_000), (30, 71_000), (35, 56_500), (40, 50_000),
    (50, 37_700), (60, 31_000), (70, 21_800), (80, 19_600), (100, 15_500), (120, 13_100),
    (150, 11_600), (200, 8_700), (250, 7_400), (300, 6_500), (400, 5_100), (500, 4_200),
    (600, 3_650), (700, 3_350), (800, 3_050), (1000, 2_600), (1200, 2_200), (1500, 1_900),
    (1900, 1_600),
]

VOUT_RF = [
    (25, 63_000), (50, 27_300), (75, 21_100), (100, 17_100), (150, 14_900), (200, 12_700),
    (300, 10_200), (400, 8_600), (500, 7_300), (600, 6_400), (700, 5_700), (800, 5_300),
    (900, 4_900), (1000, 4_600),
]

ACTUATION_G = 20          # "Actuation force ~0.2 N min" (datasheet, device characteristics)
OPEN_OHM = 10e6           # "Non-actuated resistance > 10 MOhm"

FULL_SCALE = 65520        # firmware output: 16 x 12-bit sum (4095 * 16)
VDD = 3.3                 # FSR supply = ADC reference (ratiometric)
R_PD = 22_000             # pull-down on the board


def counts(r_fsr, r_pd=R_PD):
    """Board output for an FSR resistance: f = 65520 * Rpd / (Rpd + R_FSR)."""
    return FULL_SCALE * r_pd / (r_pd + r_fsr)
