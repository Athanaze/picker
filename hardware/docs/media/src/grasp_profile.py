# SPDX-License-Identifier: MIT
"""A scripted raspberry grasp: fingertip forces over time -> FSR resistance -> 12-bit ADC codes.

This is the *input* we feed to the virtual CH32X035 (the firmware emulator) for the figures in
docs/media/data/. It is a made-up but physically shaped scenario, not a measurement:

  0.00-0.50 s  hand open, approaching             (no contact)
  0.55-0.80 s  index, middle, thumb, ring touch   (one after the other)
  -1.30 s      squeeze to the target forces
  1.30-1.90 s  hold (small servo ripple)
  1.90-2.70 s  pull: the arm pulls, the berry resists, the grip force rises
  2.70 s       detach: the berry lets go of the plant, the force drops within ~15 ms
  2.70-3.30 s  carry
  3.30-3.65 s  release, fingers open

FSR model: the typical FSR 400 force -> resistance curve digitized from Interlink's datasheet
(fsr400_data.GRAPH_RF), open (10 MOhm) below about 15 g, a steep turn-on up to 26 g. Divider:
22 kOhm to GND, ratiometric 12-bit ADC (code = 4095 x Rpd / (Rpd + R_FSR)).

Pure Python (no numpy): it also runs inside the emulator's venv.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fsr400_data import GRAPH_RF, OPEN_OHM, R_PD  # noqa: E402

G_N = 9.80665e-3          # newton per gram-force
DURATION = 4.0            # seconds of the scenario

# finger: (name, contact time s, target force N, extra force at the end of the pull, carry fraction)
FINGERS = (
    ("F1 thumb", 0.70, 1.20, 0.75, 0.55),
    ("F2 index", 0.55, 1.00, 0.60, 0.55),
    ("F3 middle", 0.62, 0.80, 0.30, 0.60),
    ("F4 ring", 0.80, 0.50, 0.15, 0.70),
)
SQUEEZE_END = 1.30
PULL = (1.90, 2.70)
DETACH = 2.70
RELEASE = (3.30, 3.65)
PHASES = (  # (start, end, label) for the figure
    (0.0, 0.52, "approach"),
    (0.52, SQUEEZE_END, "contact,\nsqueeze"),
    (SQUEEZE_END, PULL[0], "hold"),
    (PULL[0], PULL[1], "pull"),
    (PULL[1], RELEASE[0], "carry"),
    (RELEASE[0], DURATION, "release"),
)


def _smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def force(i, t):
    """Force on finger i (0..3) at time t, newton."""
    _, t_c, f_t, f_pull, carry = FINGERS[i]
    if t < t_c:
        return 0.0
    f = f_t * (0.35 * _smooth((t - t_c) / 0.04) + 0.65 * _smooth((t - t_c) / (SQUEEZE_END - t_c)))
    if t >= SQUEEZE_END:
        f += 0.03 * f_t * math.sin(2 * math.pi * 7.0 * (t - SQUEEZE_END) + i)          # servo ripple
    if t >= PULL[0]:
        f += f_pull * _smooth((min(t, PULL[1]) - PULL[0]) / (PULL[1] - PULL[0])) ** 1.5
    if t >= DETACH:
        peak = f_t + f_pull
        hold = carry * f_t
        dt = t - DETACH
        drop = math.exp(-dt / 0.006)                                                   # ~15 ms to 10 %
        ring = 0.12 * f_t * math.exp(-dt / 0.05) * math.sin(2 * math.pi * 11.0 * dt)   # the hand springs back
        f = hold + (peak - hold) * drop + ring + 0.03 * f_t * math.sin(2 * math.pi * 7.0 * (t - SQUEEZE_END) + i)
    if t >= RELEASE[0]:
        delay = (0.12, 0.08, 0.04, 0.0)[i]                                             # ring opens first
        f *= 1 - _smooth((t - RELEASE[0] - delay) / 0.2)
    return max(0.0, f)


def resistance(f_n):
    """Typical FSR 400 resistance (ohm) at a force (N)."""
    g = f_n / G_N
    lo_g, lo_r = 15.0, OPEN_OHM
    g0, r0 = GRAPH_RF[0]
    if g <= lo_g:
        return OPEN_OHM
    if g < g0:
        t = (math.log(g) - math.log(lo_g)) / (math.log(g0) - math.log(lo_g))
        return math.exp(math.log(lo_r) + t * (math.log(r0) - math.log(lo_r)))
    pts = GRAPH_RF
    for (ga, ra), (gb, rb) in zip(pts, pts[1:]):
        if g <= gb:
            t = (math.log(g) - math.log(ga)) / (math.log(gb) - math.log(ga))
            return math.exp(math.log(ra) + t * (math.log(rb) - math.log(ra)))
    (ga, ra), (gb, rb) = pts[-2], pts[-1]
    k = (math.log(rb) - math.log(ra)) / (math.log(gb) - math.log(ga))
    return math.exp(math.log(rb) + k * (math.log(g) - math.log(gb)))


def adc_code(f_n):
    """Noise-free 12-bit code at the ADC pin for a force (the emulator adds its own noise)."""
    r = resistance(f_n)
    return 4095.0 * R_PD / (R_PD + r)


def adc_function(i, t0=0.0, loop=None):
    """callable(t_device_s) -> 12-bit code for finger i, starting at device time t0 (optionally looping)."""
    def fn(t):
        x = t - t0
        if loop:
            x %= loop
        return int(round(adc_code(force(i, x))))
    return fn
