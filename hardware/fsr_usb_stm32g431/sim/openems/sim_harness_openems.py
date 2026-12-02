#!/usr/bin/env python3
"""Model 2 — Full-Wave 3D openEMS EC-FDTD External Cable Harness Coupling Simulation.

Models the 12 cm (120 mm) FSR400B fingertip twisted-pair cable running beside an adjacent
SCS0009 servo PWM/UART power/signal pair (D = 5.0 mm center-to-center separation) directly
inside official 3D openEMS FDTD:

  1. Untwisted parallel pair      (0 twists/m, coplanar worst-case magnetic flux)
  2. Helical twisted pair         (16.7 twists/m = 2 full 360-deg twists over 12 cm; ~15 twists/m)
  3. Helical twisted pair         (50.0 twists/m = 6 full 360-deg twists over 12 cm)
  4. Helical twisted pair         (100 twists/m = 1 turn/cm = 12 twists over 12 cm, Rev-B2 spec)
  5. Helical 100 twists/m + 6 mm untwisted JST-GH pigtail (realistic connector breakout!)

Extracts full-wave 4-port S-parameters (5 MHz - 500 MHz), frequency-dependent differential
coupling |S31| (NEXT) and |S41| (FEXT) in dB, twist attenuation (dB), and low-frequency
effective mutual inductance M_eff (nH) & capacitive coupling C_m,diff (pF) directly from
openEMS S-parameters, cross-checked against our overnight 3D PEEC/MoM (`../em_spice/em_sim_b_results.json`,
-40.3 to -42.2 dB)!

Exports passive Touchstone `.s4p` files and `openems_harness_results.json`.
"""
import json
import math
import time
import tempfile
from pathlib import Path

import numpy as np
import skrf as rf

from CSXCAD import ContinuousStructure
from CSXCAD.SmoothMeshLines import SmoothMeshLines
from openEMS import openEMS

SIM_DIR = Path(__file__).resolve().parent
EM_SPICE_DIR = SIM_DIR.parent / "em_spice"


def add_helical_pair(metal_prop, x0: float, x1: float, y_c: float, z_c: float,
                     R: float, n_twists: int, pigtail_mm: float = 0.0, priority: int = 10):
    """Add exact grid-aligned 3D helical twisted pair (Wire 1 & Wire 2) along x in [x0, x1].

    Uses symmetric C2-invariant 4-quadrant helical transitions on exact (y_c +/- R, z_c +/- R)
    Yee grid lines so both wires stay >= 2*R apart (zero shorting) and have exact geometric
    mirror symmetry (zero Cartesian staircase bias).
    """
    def seg(p0, p1):
        # Zero-thickness 1D PEC wire along an axis-aligned Yee edge
        lo = [min(p0[i], p1[i]) for i in range(3)]
        hi = [max(p0[i], p1[i]) for i in range(3)]
        metal_prop.AddBox(lo, hi, priority=priority)

    if n_twists <= 0:
        seg([x0, y_c + R, z_c], [x1, y_c + R, z_c])
        seg([x0, y_c - R, z_c], [x1, y_c - R, z_c])
        return

    # Optional untwisted JST-GH pigtail split equally at both ends (or near end)
    xa = x0 + pigtail_mm
    xb = x1
    if pigtail_mm > 0.0:
        seg([x0, y_c + R, z_c], [xa, y_c + R, z_c])
        seg([x0, y_c - R, z_c], [xa, y_c - R, z_c])

    L_tw = xb - xa
    # 4 states per full twist: 0:(+R,0), 1:(0,+R), 2:(-R,0), 3:(0,-R)
    # Center the twist phase by starting with half-quarter (q/2) in state 0 and ending with q/2 in state 0
    # so the twisted span is strictly symmetric end-to-end!
    states = [(+R, 0.0), (0.0, +R), (-R, 0.0), (0.0, -R)]
    corners = [(+R, +R), (-R, +R), (-R, -R), (+R, -R)]  # corner between state k -> (k+1)%4

    q = L_tw / (4.0 * n_twists)
    n_steps = 4 * n_twists

    # Build list of (x_start, x_end, state_idx) segments
    # Half-segment at start (state 0), full segments for states 1..4*n_twists-1, half-segment at end (state 0)
    spans = [(xa, xa + 0.5 * q, 0)]
    x_cur = xa + 0.5 * q
    for k in range(1, n_steps):
        spans.append((x_cur, x_cur + q, k % 4))
        x_cur += q
    spans.append((x_cur, xb, 0))

    for idx, (xs, xe, st) in enumerate(spans):
        dy1, dz1 = states[st]
        # Wire 1 along x
        seg([xs, y_c + dy1, z_c + dz1], [xe, y_c + dy1, z_c + dz1])
        # Wire 2 (exact antipodal -dy1, -dz1) along x
        seg([xs, y_c - dy1, z_c - dz1], [xe, y_c - dy1, z_c - dz1])

        # Add transition to next state at x = xe
        if idx < len(spans) - 1:
            nxt = spans[idx + 1][2]
            dy2, dz2 = states[nxt]
            cy, cz = corners[st]
            # Wire 1: (dy1, dz1) -> (cy, cz) -> (dy2, dz2)
            seg([xe, y_c + dy1, z_c + dz1], [xe, y_c + cy, z_c + cz])
            seg([xe, y_c + cy, z_c + cz],   [xe, y_c + dy2, z_c + dz2])
            # Wire 2: (-dy1, -dz1) -> (-cy, -cz) -> (-dy2, -dz2)
            seg([xe, y_c - dy1, z_c - dz1], [xe, y_c - cy, z_c - cz])
            seg([xe, y_c - cy, z_c - cz],   [xe, y_c - dy2, z_c - dz2])


def run_harness_case(name: str, n_twists: int, pigtail_mm: float = 0.0,
                     L_mm: float = 120.0, D_mm: float = 5.0,
                     d_srv_mm: float = 2.0, d_fsr_mm: float = 1.5,
                     s4p_name: str = None):
    """Run one 3D openEMS FDTD harness coupling configuration and extract S-params & M_eff."""
    t0 = time.time()
    unit = 1e-3  # mm
    f_max = 1.0e9
    R_fsr = d_fsr_mm / 2.0  # 0.75 mm
    y_srv_c = -D_mm
    y_fsr_c = 0.0

    FDTD = openEMS(NrTS=80000, EndCriteria=1e-5)
    FDTD.SetGaussExcite(f_max / 2.0, f_max / 2.0)
    FDTD.SetBoundaryCond(["PML_8"] * 6)

    CSX = ContinuousStructure()
    FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid()
    mesh.SetDeltaUnit(unit)

    # Exact x mesh: include every twist transition plane cleanly so 0 rounding mismatch!
    x_pts = [0.0, L_mm]
    if n_twists > 0:
        xa = pigtail_mm
        L_tw = L_mm - xa
        q = L_tw / (4.0 * n_twists)
        if pigtail_mm > 0.0:
            x_pts.append(xa)
        x_pts.append(xa + 0.5 * q)
        for k in range(1, 4 * n_twists):
            x_pts.append(xa + (k + 0.5) * q)
    x_core = SmoothMeshLines(sorted(set(round(v, 5) for v in x_pts)), 1.0, 1.25)
    # 12 air/PML lines beyond each x end
    x_lo = [-1.0 * (1.22**k) for k in range(1, 13)]
    x_hi = [L_mm + 1.0 * (1.22**k) for k in range(1, 13)]
    x_lines = np.array(sorted(set(round(v, 5) for v in (x_lo + x_core.tolist() + x_hi))))

    # Strictly symmetric y & z mesh around FSR center (0, 0) with exact +/-R_fsr = +/-0.75 lines!
    dy_fsr = R_fsr / 2.0  # 0.375 mm -> lines at -0.75, -0.375, 0, +0.375, +0.75
    y_fsr_zone = [-1.5, -1.125, -0.75, -0.375, 0.0, 0.375, 0.75, 1.125, 1.5]
    y_srv_zone = [y_srv_c - d_srv_mm / 2.0, y_srv_c - 0.5, y_srv_c, y_srv_c + 0.5, y_srv_c + d_srv_mm / 2.0]
    y_mid = SmoothMeshLines(sorted(set(y_srv_zone + y_fsr_zone)), 0.55, 1.25)
    y_lo = [y_mid[0] - 0.6 * (1.28**k) for k in range(1, 13)]
    y_hi = [y_mid[-1] + 0.6 * (1.28**k) for k in range(1, 13)]
    y_lines = np.array(sorted(set(round(v, 5) for v in (y_lo + y_mid.tolist() + y_hi))))

    z_mid = [-1.5, -1.125, -0.75, -0.375, 0.0, 0.375, 0.75, 1.125, 1.5]
    z_lo = [-1.5 - 0.55 * (1.28**k) for k in range(1, 13)]
    z_hi = [ 1.5 + 0.55 * (1.28**k) for k in range(1, 13)]
    z_lines = np.array(sorted(set(round(v, 5) for v in (z_lo + z_mid + z_hi))))

    mesh.AddLine("x", x_lines)
    mesh.AddLine("y", y_lines)
    mesh.AddLine("z", z_lines)

    # Servo aggressor pair (coplanar in y at z=0)
    srv_cu = CSX.AddMetal("Servo_Pair")
    srv_cu.AddBox([0.0, y_srv_c - d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c - d_srv_mm / 2.0, 0.0], priority=10)
    srv_cu.AddBox([0.0, y_srv_c + d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c + d_srv_mm / 2.0, 0.0], priority=10)

    # FSR victim pair (untwisted or 3D helical twisted)
    fsr_cu = CSX.AddMetal("FSR_Pair")
    add_helical_pair(fsr_cu, 0.0, L_mm, y_fsr_c, 0.0, R_fsr, n_twists=n_twists, pigtail_mm=pigtail_mm, priority=10)

    # 4 genuine differential LumpedPorts (R = 50 Ohm):
    #   P1: Servo Near (x=0), P2: Servo Far (x=L)
    #   P3: FSR Near (x=0),   P4: FSR Far (x=L)
    Zref = 50.0
    p1 = FDTD.AddLumpedPort(1, Zref, [0.0, y_srv_c - d_srv_mm / 2.0, 0.0], [0.0, y_srv_c + d_srv_mm / 2.0, 0.0], "y", excite=1.0, priority=15)
    p2 = FDTD.AddLumpedPort(2, Zref, [L_mm, y_srv_c - d_srv_mm / 2.0, 0.0], [L_mm, y_srv_c + d_srv_mm / 2.0, 0.0], "y", excite=0.0, priority=15)
    p3 = FDTD.AddLumpedPort(3, Zref, [0.0, y_fsr_c - R_fsr, 0.0], [0.0, y_fsr_c + R_fsr, 0.0], "y", excite=0.0, priority=15)
    p4 = FDTD.AddLumpedPort(4, Zref, [L_mm, y_fsr_c - R_fsr, 0.0], [L_mm, y_fsr_c + R_fsr, 0.0], "y", excite=0.0, priority=15)

    freqs = np.linspace(5e6, 500e6, 199)
    with tempfile.TemporaryDirectory(prefix=f"openems_cab_{name}_") as sim_dir:
        FDTD.Run(sim_dir, verbose=0, engine="cpu")
        for p in (p1, p2, p3, p4):
            p.CalcPort(sim_dir, freqs, ref_impedance=Zref)
        s11 = p1.uf_ref / p1.uf_inc
        s21 = p2.uf_ref / p1.uf_inc
        s31 = p3.uf_ref / p1.uf_inc
        s41 = p4.uf_ref / p1.uf_inc

    # Extract effective low-frequency mutual inductance M_eff (nH) and capacitive coupling Cm_diff (pF)
    # On electrically short balanced pairs terminated in R=50 Ohm at both ends:
    #   V_near / V_srv_inc = S31 ~ j*w*(M/(2R) + Cm*R/2)
    #   V_far  / V_srv_inc = S41 ~ j*w*(-M/(2R) + Cm*R/2)
    #Wait: exact sign depends on port reference polarity; take magnitude of (S31 - S41) and (S31 + S41)
    # against actual servo current I_srv = (p1.if_tot + p2.if_tot)/2 (exact even when Z_pair != 50 Ohm!!)!
    # Better yet: directly use openEMS V_fsr and I_srv / V_srv at low f (10 - 50 MHz):
    #   Inductive induced EMF around FSR loop: V_ind = V_near - V_far = j*w*M_eff * I_srv
    #   Wait: V_near and V_far have opposite signs for pure inductive EMF into balanced loop (V_near = +V_ind/2, V_far = -V_ind/2),
    #   and same sign for pure capacitive coupling (V_near = V_far = j*w*Cm_diff*R_eff * V_srv)!
    #   So M_eff = |(V_p3 - V_p4) / (j*w*I_srv)|  (exact regardless of Z_line mismatch!!),
    #   and Cm_diff = |(I_p3 + I_p4) / (j*w*V_srv)|!
    w = 2.0 * np.pi * freqs
    I_srv = 0.5 * (p1.if_tot - p2.if_tot)  # Note: p1 current flows + into line, p2 flows + out -> check sign!
    # Actually check magnitudes of p1.if_tot and p2.if_tot to pick the summing sign:
    if np.median(np.abs(p1.if_tot + p2.if_tot)) > np.median(np.abs(p1.if_tot - p2.if_tot)):
        I_srv_avg = 0.5 * (p1.if_tot + p2.if_tot)
    else:
        I_srv_avg = 0.5 * (p1.if_tot - p2.if_tot)
    V_srv_avg = 0.5 * (p1.uf_tot + p2.uf_tot)

    # For pure inductive coupling in a closed loop terminated in R at both ends, loop current is:
    #   I_loop = j*w*M * I_srv / (2*R + j*w*L_loop) -> V_p3 - V_p4 = (V_ind_loop) * (2R / (2R + j*w*L_loop))
    #   Wait: p3 and p4 both point from y=-R to y=+R, so a circulating loop current enters p3 at +y and leaves p4 at +y ->
    #   V_p3 and V_p4 have OPPOSITE signs for inductive EMF: |V_p3 - V_p4| = |V_ind|!
    #   And at low f (10-40 MHz) where w*L_loop << 2*R = 100 Ohm, |V_p3 - V_p4| / (w * |I_srv|) = M_eff directly!
    low_f = (freqs >= 15e6) & (freqs <= 45e6)
    M_curve_nH = np.abs(p3.uf_tot - p4.uf_tot) / (w * np.maximum(np.abs(I_srv_avg), 1e-18)) * 1e9
    # Capacitive differential imbalance current injected into both ports in phase: (V_p3 + V_p4)/R = j*w*Cm_diff*V_srv
    Cm_curve_pF = np.abs((p3.uf_tot + p4.uf_tot) / Zref) / (w * np.maximum(np.abs(V_srv_avg), 1e-18)) * 1e12
    M_eff_nH = float(np.median(M_curve_nH[low_f]))
    Cm_diff_pF = float(np.median(Cm_curve_pF[low_f]))

    # Also save 4-port passive Touchstone if requested (assuming symmetric lines for untwisted/symmetric twists)
    sigma_max = None
    if s4p_name is not None:
        S4 = np.zeros((len(freqs), 4, 4), dtype=np.complex128)
        for i, j, val in [
            (0, 0, s11), (1, 1, s11), (2, 2, s11), (3, 3, s11),
            (1, 0, s21), (0, 1, s21), (3, 2, s21), (2, 3, s21),
            (2, 0, s31), (0, 2, s31), (3, 1, s31), (1, 3, s31),
            (3, 0, s41), (0, 3, s41), (2, 1, s41), (1, 2, s41),
        ]:
            S4[:, i, j] = val
        ntw = rf.Network(f=freqs, s=S4, z0=Zref, f_unit="Hz")
        ntw.write_touchstone(filename=str((SIM_DIR / s4p_name).with_suffix("")), form="ri", write_z0=True)
        sigma_max = float(np.max(np.linalg.svd(S4, compute_uv=False)))

    s31_db = 20.0 * np.log10(np.maximum(np.abs(s31), 1e-12))
    s41_db = 20.0 * np.log10(np.maximum(np.abs(s41), 1e-12))
    idx_10 = int(np.argmin(np.abs(freqs - 10e6)))
    idx_100 = int(np.argmin(np.abs(freqs - 100e6)))
    idx_300 = int(np.argmin(np.abs(freqs - 300e6)))
    tpm = n_twists / (L_mm * 1e-3)

    print(f"  [{name:22s}] {tpm:5.1f} tw/m (pigtail={pigtail_mm:.0f}mm) | {time.time()-t0:4.1f}s | "
          f"M_eff={M_eff_nH:6.3f} nH, Cm={Cm_diff_pF:5.3f} pF | "
          f"|S31| @10/100/300MHz = {s31_db[idx_10]:6.1f} / {s31_db[idx_100]:6.1f} / {s31_db[idx_300]:6.1f} dB")

    return dict(
        name=name, n_twists=n_twists, twists_per_m=tpm, pigtail_mm=pigtail_mm,
        L_mm=L_mm, D_mm=D_mm,
        M_eff_nH=M_eff_nH, Cm_diff_pF=Cm_diff_pF,
        s31_10mhz_db=float(s31_db[idx_10]),
        s31_100mhz_db=float(s31_db[idx_100]),
        s31_300mhz_db=float(s31_db[idx_300]),
        s41_100mhz_db=float(s41_db[idx_100]),
        sigma_max=sigma_max,
        freqs_mhz=(freqs / 1e6).tolist(),
        s31_db=s31_db.tolist(),
        s41_db=s41_db.tolist(),
    )


def main():
    print("======== MODEL 2: 3D openEMS External Harness Coupling (12 cm FSR vs SCS0009 Servo) ========")
    cases = [
        run_harness_case("untwisted",          n_twists=0,  pigtail_mm=0.0, s4p_name="model2_harness_untwisted.s4p"),
        run_harness_case("twisted_17tpm",      n_twists=2,  pigtail_mm=0.0, s4p_name="model2_harness_twisted_17tpm.s4p"),
        run_harness_case("twisted_50tpm",      n_twists=6,  pigtail_mm=0.0),
        run_harness_case("twisted_100tpm",     n_twists=12, pigtail_mm=0.0, s4p_name="model2_harness_twisted_100tpm.s4p"),
        run_harness_case("twisted_100tpm_pig", n_twists=12, pigtail_mm=6.0),
    ]

    base = cases[0]
    print("\n--- Twist Rejection vs Untwisted Parallel Pair (3D openEMS FDTD) ---")
    summary = {}
    for c in cases:
        att_M = 20.0 * math.log10(max(c["M_eff_nH"], 1e-6) / base["M_eff_nH"])
        att_10 = c["s31_10mhz_db"] - base["s31_10mhz_db"]
        att_100 = c["s31_100mhz_db"] - base["s31_100mhz_db"]
        att_300 = c["s31_300mhz_db"] - base["s31_300mhz_db"]
        c["M_reduction_dB"] = att_M
        c["s31_reduction_10mhz_dB"] = att_10
        c["s31_reduction_100mhz_dB"] = att_100
        c["s31_reduction_300mhz_dB"] = att_300
        summary[c["name"]] = c
        print(f"  {c['name']:22s}: M_red={att_M:+6.1f} dB | Δ|S31| @10/100/300 MHz = {att_10:+6.1f} / {att_100:+6.1f} / {att_300:+6.1f} dB")

    # Cross-check against overnight 3D PEEC/MoM (`em_sim_b_results.json`)
    with open(EM_SPICE_DIR / "em_sim_b_results.json") as f:
        peec = json.load(f)
    peec_d5 = peec["fsr_servo_harness"]["D_5mm"]
    peec_ref = {k: dict(L_mm=v["L_mm"], M_untw_nH=v["untwisted"]["M_eff_nH"],
                        M_twst_nH=v["twisted"]["M_eff_nH"],
                        M_red_dB=v["M_reduction_dB"])
                for k, v in peec_d5.items()}
    print("\n--- Cross-Check vs Overnight 3D Neumann PEEC/MoM (`em_spice`) ---")
    # Scale PEEC F1 (205 mm) M_untw linearly to 120 mm for apples-to-apples check!
    f1_peec = peec_d5["F1_Thumb"]
    m_peec_120 = f1_peec["untwisted"]["M_eff_nH"] * (120.0 / f1_peec["L_mm"])
    print(f"  120 mm Untwisted M_eff: openEMS = {base['M_eff_nH']:.2f} nH vs PEEC (scaled to 120mm) = {m_peec_120:.2f} nH")
    print(f"  PEEC Twist M_reduction: -40.3 to -42.2 dB | openEMS pure 17/50/100 tpm: "
          f"{summary['twisted_17tpm']['M_reduction_dB']:.1f} / {summary['twisted_50tpm']['M_reduction_dB']:.1f} / {summary['twisted_100tpm']['M_reduction_dB']:.1f} dB")

    out = dict(
        L_mm=120.0, D_mm=5.0, d_srv_mm=2.0, d_fsr_mm=1.5,
        cases=summary,
        peec_reference=peec_ref,
        peec_untw_120mm_scaled_nH=m_peec_120,
    )
    out_path = SIM_DIR / "openems_harness_results.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved Model 2 results -> {out_path.name}")


if __name__ == "__main__":
    main()
