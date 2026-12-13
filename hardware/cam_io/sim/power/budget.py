"""Servo supply bounds. Equations and unverified assumptions are in README.md."""
import math
import json

NOM = .596 * (1 + 100 / 11)
MIN = .581 * (1 + 99 / 11.11)
MAX = .611 * (1 + 101 / 10.89)


# Q1 max at -10 V and 25 °C, a separate heated estimate and a copper allowance.
Q1_OHMS = .020
Q1_WARM = Q1_OHMS * 1.5
COPPER_ALLOWANCE = .010


def power_budget(vin, cable, load, with_lights):
    # 85% efficiency at Vout high corner, 2x 360 ohm coils, 30 mA
    # additional standby budget. Treat accessories as constant-current.
    total = 0
    for _ in range(50):
        bus = vin - (cable + .011 + Q1_WARM + COPPER_ALLOWANCE) * total
        total = 2 * MAX * load / (.85 * bus) + .030
        if with_lights:
            total += 1.0 + 2 * bus / 360
    return {"input_A": total, "protected_V": bus, "q1_warm_W": total**2 * Q1_WARM}


def ripple(vin, vout, henries, hz):
    return (vin - vout) * vout / (vin * henries * hz)


def thermal(current, rip):
    # Rough loss calculation at high ambient. No coupling to other parts.
    rms2 = current ** 2 + rip ** 2 / 12
    conduction = rms2 * (.085 + .040) / 2 * 1.5
    transition = .5 * 12.6 * current * 30e-9 * 510e3
    ic = conduction + transition + .050
    return {
        "regulator_W": ic,
        "junction_C_EVM": 40 + ic * 57.2,
        "junction_C_generic": 40 + ic * 118.9,
        "winding_W": rms2 * .075,
    }


def bulk_ripple(amps, frequency, cap, esr, lead_ohms):
    """Linearly apportion ideal synchronized 50% input pulses at odd harmonics."""
    variance = 0.0
    for h in range(1, 82, 2):
        s = 2j * math.pi * h * frequency
        current = math.sqrt(2) * (2 * amps) / (math.pi * h)
        local = 2 / (.013 + s * .4e-9 + 1 / (s * cap))
        bulk = 1 / (esr + s * 10e-9 + 1 / (s * 100e-6))
        lead = 1 / (lead_ohms + .011 + Q1_OHMS + s * 1e-6)
        variance += (current * abs(bulk / (local + bulk + lead))) ** 2
    return math.sqrt(variance)


def budget():
    # Use Vin/2 for the maximum of the CCM ripple expression.
    rip = ripple(12.6, 6.3, 8e-6, 290e3)
    fc = 5.1 / (NOM * 43e-6)
    return {
        "divider_V": [MIN, NOM, MAX],
        "crossover_no_ff_Hz": fc,
        "ff_formula_pF": 1e12 / (2 * math.pi * fc * 100e3),
        "minimum_cap_uF_for_40kHz": 1e6 * 5.1 / (MIN * 40000),
        "ripple_nominal_pp_A": ripple(12, NOM, 10e-6, 400e3),
        "ripple_sweep_pp_A": rip,
        "peak_with_3A_load_A": 3 + rip / 2,
        "regen_margin_nominal_mJ": .5 * 43e-3 * (7.4**2 - NOM**2),
        "regen_margin_corner_mJ": .5 * 30e-3 * (7.4**2 - MAX**2),
        "q1_conduction": {
            f"{a}A": {
                "room_W": a**2 * Q1_OHMS,
                "warm_W": a**2 * Q1_WARM,
                "warm_Tj_C_estimate": 40 + 62 * a**2 * Q1_WARM,
            }
            for a in [3.75, 4.70, 5]
        },
        "loads": {
            f"{v}V_{cable}ohm_{a}A_each_lights_{lights}": power_budget(v, cable, a, lights)
            for v, cable in [(12, .1), (11.4, .2)]
            for a in [1.5, 2.5, 3]
            for lights in [True, False]
        },
        "bulk_1p5A_each_rms_A": {
            f"{int(f/1e3)}kHz_{int(cap*1e6)}uF_{esr}ohm": bulk_ripple(1.5, f, cap, esr, cable)
            for f, cap, cable in [(400e3, 15e-6, .10), (290e3, 10e-6, .20)]
            for esr in [.038, .025, .015, .010]
        },
        "thermal": {f"{a}A": thermal(a, rip) for a in [1.5, 3]},
    }


if __name__ == "__main__":
    print(json.dumps(budget(), indent=2))
