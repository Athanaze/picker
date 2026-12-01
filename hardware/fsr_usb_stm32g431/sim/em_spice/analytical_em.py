"""Analytical closed-form microstrip and coupled-line EM formulas for FDTD validation.

Implements:
  1. Hammerstad & Jensen (1980), "Accurate Models for Microstrip Computer-Aided Design",
     IEEE MTT-S Int. Microwave Symp. Dig., pp. 407-409.
  2. Kirschning & Jansen (1984), "Accurate Wide-Range Design Equations for the
     Frequency-Dependent Characteristic of Parallel Coupled Microstrip Lines",
     IEEE Trans. MTT, vol. 32, no. 1, pp. 83-90.
  3. Exact 4-port modal coupled transmission-line NEXT (S31) & FEXT (S41) transfer functions.
"""
import math
import numpy as np

C0 = 299792458.0
ETA0 = 119.9169832 * math.pi  # ~376.730313668 Ohm


def hammerstad_jensen(u: float, er: float):
    """Zero-thickness microstrip effective permittivity and Z0 (Hammerstad & Jensen 1980).
    u = w / h.
    Returns (eps_eff, Z0_ohm).
    """
    a = 1.0 + (1.0 / 49.0) * math.log((u**4 + (u / 52.0)**2) / (u**4 + 0.432)) \
            + (1.0 / 18.7) * math.log(1.0 + (u / 18.1)**3)
    b = 0.564 * ((er - 0.9) / (er + 3.0))**0.053
    eps_eff = 0.5 * (er + 1.0) + 0.5 * (er - 1.0) * (1.0 + 10.0 / u)**(-a * b)

    f_u = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-(30.666 / u)**0.7528)
    Z0_air = (ETA0 / (2.0 * math.pi)) * math.log(f_u / u + math.sqrt(1.0 + (2.0 / u)**2))
    Z0 = Z0_air / math.sqrt(eps_eff)
    return eps_eff, Z0


def kirschning_jansen_static(u: float, g: float, er: float):
    """Static coupled microstrip (Kirschning & Jansen 1984, IEEE Trans. MTT-32 pp. 83-90).
    u = w / h, g = s / h (edge-to-edge gap / h).
    Returns dict with eps_e, eps_o, Ze, Zo, Zdiff, Zcomm, Z0_single, eps_single.
    """
    eps_eff, Z0 = hammerstad_jensen(u, er)

    # Even-mode effective permittivity (eqs. 2-4)
    v = u * (20.0 + g**2) / (10.0 + g**2) + g * math.exp(-g)
    ae = 1.0 + math.log((v**4 + (v / 52.0)**2) / (v**4 + 0.432)) / 49.0 \
             + math.log(1.0 + (v / 18.1)**3) / 18.7
    be = 0.564 * ((er - 0.9) / (er + 3.0))**0.053
    eps_e = 0.5 * (er + 1.0) + 0.5 * (er - 1.0) * (1.0 + 10.0 / v)**(-ae * be)

    # Odd-mode effective permittivity (eqs. 5-8)
    ao = 0.7287 * (eps_eff - 0.5 * (er + 1.0)) * (1.0 - math.exp(-0.179 * u))
    bo = 0.747 * er / (0.15 + er)
    co = bo - (bo - 0.207) * math.exp(-0.414 * u)
    do = 0.593 + 0.694 * math.exp(-0.562 * u)
    eps_o = (0.5 * (er + 1.0) + ao - eps_eff) * math.exp(-co * (g**do)) + eps_eff

    # Even-mode impedance (eqs. 11-16)
    Q1 = 0.8695 * (u**0.194)
    Q2 = 1.0 + 0.7519 * g + 0.189 * (g**2.31)
    Q3 = 0.1975 + (16.6 + (8.4 / g)**6)**(-0.387) + math.log((g**10) / (1.0 + (g / 3.4)**10)) / 241.0
    Q4 = (2.0 * Q1 / Q2) / (math.exp(-g) * (u**Q3) + (2.0 - math.exp(-g)) * (u**(-Q3)))
    Ze = Z0 * math.sqrt(eps_eff / eps_e) / (1.0 - (Z0 / ETA0) * math.sqrt(eps_eff) * Q4)

    # Odd-mode impedance (eqs. 17-24)
    Q5 = 1.794 + 1.14 * math.log(1.0 + 0.638 / (g + 0.517 * (g**2.43)))
    Q6 = 0.2305 + math.log((g**10) / (1.0 + (g / 5.8)**10)) / 281.3 + math.log(1.0 + 0.598 * (g**1.154)) / 5.1
    Q7 = (10.0 + 190.0 * g**2) / (1.0 + 82.3 * g**3)
    Q8 = math.exp(-6.5 - 0.95 * math.log(g) - (g / 0.15)**5)
    Q9 = math.log(Q7) * (Q8 + 1.0 / 16.5)
    Q10 = (Q2 * Q4 - Q5 * math.exp(math.log(u) * Q6 * (u**(-Q9)))) / Q2
    Zo = Z0 * math.sqrt(eps_eff / eps_o) / (1.0 - (Z0 / ETA0) * math.sqrt(eps_eff) * Q10)

    return dict(
        eps_single=eps_eff, Z0_single=Z0,
        eps_e=eps_e, eps_o=eps_o,
        Ze=Ze, Zo=Zo,
        Zdiff=2.0 * Zo, Zcomm=0.5 * Ze,
        Zmatch=math.sqrt(Ze * Zo),
    )


def coupled_line_4port_S(freqs_hz: np.ndarray, L: float, Ze: float, Zo: float,
                         eps_e: float, eps_o: float, Zref: float, loss_tan: float = 0.0):
    """Exact 4-port modal S-parameters for homogeneous/inhomogeneous coupled microstrip.
    Port 1: Aggressor Near, Port 2: Aggressor Far,
    Port 3: Victim Near (NEXT), Port 4: Victim Far (FEXT).
    """
    w = 2.0 * np.pi * freqs_hz
    # Propagation constants (attenuation from dielectric loss tan delta approx)
    # Alpha_d = (pi * f / c) * (er / (er - 1)) * (eps_eff - 1) / sqrt(eps_eff) * tan_delta
    # For general benchmarking, allow loss_tan=0 for lossless or exact dielectric factor:
    alpha_e = 0.5 * (w / C0) * np.sqrt(eps_e) * loss_tan * 0.85
    alpha_o = 0.5 * (w / C0) * np.sqrt(eps_o) * loss_tan * 0.80
    gamma_e = alpha_e + 1j * (w / C0) * np.sqrt(eps_e)
    gamma_o = alpha_o + 1j * (w / C0) * np.sqrt(eps_o)

    def single_line_S(Z, gamma):
        ch = np.cosh(gamma * L)
        sh = np.sinh(gamma * L)
        denom = 2.0 * Z * Zref * ch + (Z**2 + Zref**2) * sh
        S11 = (Z**2 - Zref**2) * sh / denom
        S21 = (2.0 * Z * Zref) / denom
        return S11, S21

    S11e, S21e = single_line_S(Ze, gamma_e)
    S11o, S21o = single_line_S(Zo, gamma_o)

    S11 = 0.5 * (S11e + S11o)
    S21 = 0.5 * (S21e + S21o)
    S31 = 0.5 * (S11e - S11o)  # NEXT
    S41 = 0.5 * (S21e - S21o)  # FEXT
    return S11, S21, S31, S41


if __name__ == "__main__":
    # Print reference values for 1.51 mm FR-4 (er=4.5)
    h = 1.51e-3
    er = 4.5
    # Find 50 Ohm width
    for w_mm in [2.6, 2.75, 2.8, 2.85, 2.9]:
        ee, z0 = hammerstad_jensen(w_mm / 1.51, er)
        print(f"50R search: w={w_mm:.2f}mm -> Z0={z0:.3f} Ohm, eps_eff={ee:.4f}")
    # Find 90 Ohm diff pair
    for w_mm, s_mm in [(1.5, 0.3), (1.8, 0.3), (2.0, 0.3), (2.1, 0.3), (2.2, 0.3), (1.8, 0.45), (0.20, 0.25)]:
        res = kirschning_jansen_static(w_mm / 1.51, s_mm / 1.51, er)
        print(f"Coupled w={w_mm:.2f}mm s={s_mm:.2f}mm -> Zdiff={res['Zdiff']:.2f} Ohm, "
              f"Ze={res['Ze']:.2f}, Zo={res['Zo']:.2f}, ee={res['eps_e']:.3f}, eo={res['eps_o']:.3f}")
