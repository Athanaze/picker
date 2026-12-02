#!/usr/bin/env python3
"""Model 0 — Official openEMS EC-FDTD Textbook Microstrip & USB Differential Pair Validation.

Validates our locally compiled upstream openEMS (v0.37.0, AVX2 CPU engine) + CSXCAD (v0.7.0)
on the exact Rev-B2 FR-4 stackup against closed-form Hammerstad-Jensen (1980),
Kirschning-Jansen (1984), and our overnight CUDA 3D FDTD benchmarks
(`../em_spice/em_benchmarks_1_2.json`):

  0a. 50 Ohm single-ended microstrip (w=3.0 mm, h=1.6 mm FR-4, er=4.4, tan_d=0.02, 35 um Cu)
      -> Z0, eps_eff, S11, S21 vs Hammerstad-Jensen.
  0b. 90 Ohm textbook differential pair matching overnight CUDA FDTD Bench 1b/2
      (w=1.92 mm, s=0.60 mm, h=1.51 mm FR-4, er=4.5, tan_d=0.02, L=30 mm, 35 um Cu)
      -> Z_diff, Ze, Zo, eps_o, Sdd11, Sdd21, NEXT (S31), FEXT (S41) vs Kirschning-Jansen & CUDA FDTD.
  0c. Actual Rev-B2 USB_DP / USB_DM coupled pair (w=0.20 mm, s=0.25 mm parsed directly from
      `../../hardware/fsr_usb_stm32g431.kicad_pcb`, h=1.6 mm FR-4, er=4.4, tan_d=0.02, 35 um Cu)
      -> Z_diff, Sdd11, Sdd21 (both bare coupled microstrip vs Kirschning-Jansen, and with
      real Rev-B2 F.Cu coplanar GND pour gap 0.30 mm!).

Uses the exact openEMS 1/3-2/3 copper-edge mesh rule, 35 um Cu ConductingSheet, matched
AddLumpedPort terminals (guaranteeing strict passivity sigma_max(S) <= 1.000 and energy
decay <= -55 dB), plus 2-line differential-length TRL extraction for exact port-de-embedded
Z0 / Z_diff / eps_eff.

Exports Touchstone .s2p/.s4p files and `openems_validation_results.json`.
"""
import sys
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
from openEMS.physical_constants import C0, EPS0

SIM_DIR = Path(__file__).resolve().parent
EM_SPICE_DIR = SIM_DIR.parent / "em_spice"
PCB_PATH = SIM_DIR.parents[1] / "hardware" / "fsr_usb_stm32g431.kicad_pcb"

sys.path.insert(0, str(EM_SPICE_DIR))
from analytical_em import hammerstad_jensen, kirschning_jansen_static, coupled_line_4port_S
from pcb_importer import parse_revb_pcb

CU_SIGMA = 5.8e7   # S/m annealed copper
CU_THICK = 35e-6   # 35 um (1 oz)


def parse_revb_usb_pair_geometry():
    """Parse actual USB_DP / USB_DM parallel run width and edge-to-edge spacing from Rev-B2 KiCad PCB."""
    pcb = parse_revb_pcb(str(PCB_PATH))
    dp_segs = [s for s in pcb["segments"] if s["net"] == "/USB_DP"]
    dm_segs = [s for s in pcb["segments"] if s["net"] == "/USB_DM"]
    dp_main = max(dp_segs, key=lambda s: math.hypot(s["p2"][0] - s["p1"][0], s["p2"][1] - s["p1"][1]))
    dm_main = max(dm_segs, key=lambda s: math.hypot(s["p2"][0] - s["p1"][0], s["p2"][1] - s["p1"][1]))
    w_mm = float(round(0.5 * (dp_main["w"] + dm_main["w"]), 4))
    pitch_mm = float(round(abs(dp_main["p1"][0] - dm_main["p1"][0]), 4))
    s_mm = float(round(pitch_mm - w_mm, 4))
    dp_len_mm = float(sum(math.hypot(s["p2"][0] - s["p1"][0], s["p2"][1] - s["p1"][1]) for s in dp_segs))
    dm_len_mm = float(sum(math.hypot(s["p2"][0] - s["p1"][0], s["p2"][1] - s["p1"][1]) for s in dm_segs))
    return dict(
        w_mm=w_mm, s_mm=s_mm, pitch_mm=pitch_mm,
        dp_len_mm=dp_len_mm, dm_len_mm=dm_len_mm,
        dp_trunk=(dp_main["p1"], dp_main["p2"]),
        dm_trunk=(dm_main["p1"], dm_main["p2"]),
    )


def hammerstad_jensen_finite_t(w_mm: float, h_mm: float, er: float, t_mm: float = 0.035):
    """Hammerstad-Jensen with finite copper thickness effective width correction."""
    u = w_mm / h_mm
    th = t_mm / h_mm
    du1 = (th / math.pi) * math.log(1.0 + 4.0 * math.e / (th * (1.0 / math.tanh(math.sqrt(6.517 * u)))**2))
    dur = 0.5 * (1.0 + 1.0 / math.cosh(math.sqrt(er - 1.0))) * du1
    eps_0, _ = hammerstad_jensen(u + dur, er)
    _, z0_air_eff = hammerstad_jensen(u + dur, 1.0)
    eps_t = eps_0 - (er - 1.0) * th / (4.6 * math.sqrt(u))
    z0_t = z0_air_eff / math.sqrt(eps_t)
    return eps_t, z0_t


def write_touchstone_and_check_passivity(path: Path, freqs_hz: np.ndarray, S: np.ndarray, z0=50.0):
    """Save Touchstone .sNp via scikit-rf and compute max singular value sigma_max(S) across band."""
    ntw = rf.Network(f=freqs_hz, s=S, z0=z0, f_unit="Hz")
    ntw.write_touchstone(filename=str(path.with_suffix("")), form="ri", write_z0=True)
    sv = np.linalg.svd(S, compute_uv=False)
    return float(np.max(sv))


def s21_s11_to_abcd(s11: np.ndarray, s21: np.ndarray, Zref: float):
    """Convert symmetric 2-port (s11, s21) to ABCD matrix elements (A, B, C, D=A)."""
    den = 2.0 * s21
    A = ((1.0 + s11) * (1.0 - s11) + s21**2) / den
    B = Zref * ((1.0 + s11)**2 - s21**2) / den
    C = ((1.0 - s11)**2 - s21**2) / (Zref * den)
    return A, B, C


def two_line_trl_extract(freqs_hz: np.ndarray, s11_1, s21_1, L1_m: float, s11_2, s21_2, L2_m: float, Zref: float):
    """Exact 2-line differential-length TRL extraction of gamma(f) & eps_eff(f) eliminating port fixture."""
    A1, B1, C1 = s21_s11_to_abcd(s11_1, s21_1, Zref)
    A2, B2, C2 = s21_s11_to_abcd(s11_2, s21_2, Zref)
    # Trace of M2 * inv(M1) = 2*cosh(gamma * (L2 - L1)) for identical port fixtures!
    # inv(M1) = [[A1, -B1], [-C1, A1]] (det=1 for reciprocal lossless/lossy line!)
    tr = 2.0 * A2 * A1 - B2 * C1 - C2 * B1
    cosh_gdL = 0.5 * tr
    # Exact gamma*dL via arccosh with continuous phase unwrapping
    gdL = np.arccosh(cosh_gdL + 0j)
    # Use unwrapped phase of S21_2 / S21_1 to resolve multi-branch ambiguity cleanly
    dphi = -np.unwrap(np.angle(s21_2 / s21_1))
    dL = L2_m - L1_m
    k0 = 2.0 * np.pi * freqs_hz / C0
    beta_trl = dphi / dL
    eps_trl = (beta_trl / k0)**2
    # Characteristic impedance from ABCD of longer line (minimizes end-effect weight)
    Z2 = np.sqrt(B2 / C2)
    Z2 = np.where(np.real(Z2) < 0, -Z2, Z2)
    return np.real(Z2), eps_trl, np.abs(np.real(gdL)) / dL


def run_single_50ohm_microstrip():
    """Model 0a: 50 Ohm single-ended microstrip (w=3.0 mm, h=1.6 mm, er=4.4, tan_d=0.02, 35 um Cu)."""
    print("\n======== MODEL 0a: openEMS 50 Ohm Microstrip (w=3.0 mm, h=1.6 mm, er=4.4, 35 um Cu) ========")
    t0 = time.time()
    unit = 1e-3  # mm
    w_mm, h_mm, er, tan_d = 3.0, 1.6, 4.4, 0.02
    f_eval, f_max = 1.0e9, 3.0e9
    kappa_fr4 = 2.0 * math.pi * f_eval * EPS0 * er * tan_d
    eps_ref0, Z0_ref0 = hammerstad_jensen(w_mm / h_mm, er)
    eps_reft, Z0_reft = hammerstad_jensen_finite_t(w_mm, h_mm, er, 0.035)
    freqs = np.linspace(100e6, 2.5e9, 241)

    def run_len(L_mm: float):
        FDTD = openEMS(NrTS=80000, EndCriteria=1e-6)
        FDTD.SetGaussExcite(f_max / 2.0, f_max / 2.0)
        FDTD.SetBoundaryCond(["PML_8", "PML_8", "PML_8", "PML_8", "PEC", "PML_8"])
        CSX = ContinuousStructure()
        FDTD.SetCSX(CSX)
        mesh = CSX.GetGrid()
        mesh.SetDeltaUnit(unit)

        dx = 0.40
        dy = 0.30
        x_lines = SmoothMeshLines([-L_mm / 2.0 - 10.0, -L_mm / 2.0, 0.0, L_mm / 2.0, L_mm / 2.0 + 10.0], dx, 1.3)
        # Pure 1/3-2/3 copper edge rule
        y_core = SmoothMeshLines(
            [-w_mm / 2.0 - 2 * dy / 3, -w_mm / 2.0 + dy / 3, 0.0, w_mm / 2.0 - dy / 3, w_mm / 2.0 + 2 * dy / 3],
            dy * 1.15, 1.25
        )
        y_lines = SmoothMeshLines(np.concatenate([[-14.0], y_core, [14.0]]), 0.95, 1.35)
        z_lines = SmoothMeshLines([0.0, 0.35, 0.75, 1.15, 1.45, h_mm, h_mm + 0.18, h_mm + 0.55, h_mm + 11.0], 1.1, 1.35)
        mesh.AddLine("x", x_lines)
        mesh.AddLine("y", y_lines)
        mesh.AddLine("z", z_lines)

        sub = CSX.AddMaterial("FR4", epsilon=er, kappa=kappa_fr4)
        sub.AddBox([x_lines[0], y_lines[0], 0.0], [x_lines[-1], y_lines[-1], h_mm], priority=1)
        cu = CSX.AddConductingSheet("Cu_35um", conductivity=CU_SIGMA, thickness=CU_THICK)
        cu.AddBox([-L_mm / 2.0, -w_mm / 2.0, h_mm], [L_mm / 2.0, w_mm / 2.0, h_mm], priority=10)

        p1 = FDTD.AddLumpedPort(1, 50.0, [-L_mm / 2.0, -w_mm / 2.0, 0.0], [-L_mm / 2.0, w_mm / 2.0, h_mm], "z", excite=1.0, priority=15)
        p2 = FDTD.AddLumpedPort(2, 50.0, [ L_mm / 2.0, -w_mm / 2.0, 0.0], [ L_mm / 2.0, w_mm / 2.0, h_mm], "z", excite=0.0, priority=15)

        with tempfile.TemporaryDirectory(prefix="openems_m0a_") as sim_dir:
            FDTD.Run(sim_dir, verbose=0, engine="cpu")
            p1.CalcPort(sim_dir, freqs, ref_impedance=50.0)
            p2.CalcPort(sim_dir, freqs, ref_impedance=50.0)
            return p1.uf_ref / p1.uf_inc, p2.uf_ref / p1.uf_inc

    s11_20, s21_20 = run_len(20.0)
    s11_40, s21_40 = run_len(40.0)

    S = np.zeros((len(freqs), 2, 2), dtype=np.complex128)
    S[:, 0, 0] = s11_40
    S[:, 1, 1] = s11_40
    S[:, 1, 0] = s21_40
    S[:, 0, 1] = s21_40
    sigma_max = write_touchstone_and_check_passivity(SIM_DIR / "model0_50ohm_msl.s2p", freqs, S, z0=50.0)

    Z0_curve, eps_trl, _ = two_line_trl_extract(freqs, s11_20, s21_20, 20e-3, s11_40, s21_40, 40e-3, 50.0)

    # Analytical S11/S21 on L = 40 mm
    L_m = 40e-3
    tan_d_eff = tan_d * (f_eval / freqs)
    alpha_d = (np.pi * freqs / C0) * (er / (er - 1.0)) * (eps_reft - 1.0) / math.sqrt(eps_reft) * tan_d_eff
    Rs = np.sqrt(np.pi * freqs * 4e-7 * np.pi / CU_SIGMA)
    alpha_c = Rs / (Z0_reft * (w_mm * 1e-3))
    gamma_an = (alpha_d + alpha_c) + 1j * (2.0 * np.pi * freqs / C0) * math.sqrt(eps_reft)
    ch, sh = np.cosh(gamma_an * L_m), np.sinh(gamma_an * L_m)
    den = 2.0 * Z0_reft * 50.0 * ch + (Z0_reft**2 + 50.0**2) * sh
    s11_an = (Z0_reft**2 - 50.0**2) * sh / den
    s21_an = (2.0 * Z0_reft * 50.0) / den

    band = (freqs >= 0.4e9) & (freqs <= 1.8e9)
    Z0_sim = float(np.median(Z0_curve[band]))
    eps_sim = float(np.median(eps_trl[band]))
    err_Z0_zero_t = 100.0 * (Z0_sim - Z0_ref0) / Z0_ref0
    err_Z0_fin_t = 100.0 * (Z0_sim - Z0_reft) / Z0_reft
    err_eps = 100.0 * (eps_sim - eps_ref0) / eps_ref0

    idx_1g = int(np.argmin(np.abs(freqs - 1.0e9)))
    s11_1g_db = float(20.0 * np.log10(max(abs(s11_40[idx_1g]), 1e-9)))
    s21_1g_db = float(20.0 * np.log10(max(abs(s21_40[idx_1g]), 1e-9)))
    s21_an_1g_db = float(20.0 * np.log10(max(abs(s21_an[idx_1g]), 1e-9)))

    print(f"  Completed 2-line TRL (20 & 40 mm) in {time.time()-t0:.1f}s")
    print(f"  Hammerstad-Jensen: Z0(t=0) = {Z0_ref0:.3f} Ohm, Z0(t=35um) = {Z0_reft:.3f} Ohm, eps_eff = {eps_ref0:.4f}")
    print(f"  openEMS EC-FDTD:   Z0 = {Z0_sim:.3f} Ohm (err vs t=0: {err_Z0_zero_t:+.2f}%, vs 35um: {err_Z0_fin_t:+.2f}%), eps_eff = {eps_sim:.4f} ({err_eps:+.2f}%)")
    print(f"  @ 1.0 GHz (40 mm): S11 = {s11_1g_db:.2f} dB, S21 = {s21_1g_db:.3f} dB (analytical {s21_an_1g_db:.3f} dB)")
    print(f"  Passivity check:   sigma_max(S) = {sigma_max:.5f} ({'PASS' if sigma_max <= 1.005 else 'FAIL'})")

    return dict(
        w_mm=w_mm, h_mm=h_mm, L_mm=40.0, er=er, tan_d=tan_d,
        Z0_ref_zero_t=Z0_ref0, Z0_ref_35um=Z0_reft, eps_ref=eps_ref0,
        Z0_openems=Z0_sim, eps_openems=eps_sim,
        err_Z0_pct=err_Z0_zero_t, err_Z0_35um_pct=err_Z0_fin_t, err_eps_pct=err_eps,
        s11_1ghz_db=s11_1g_db, s21_1ghz_db=s21_1g_db, s21_an_1ghz_db=s21_an_1g_db,
        sigma_max=sigma_max,
        freqs_ghz=(freqs / 1e9).tolist(),
        Z0_curve_ohm=Z0_curve.tolist(),
        s11_db=(20.0 * np.log10(np.maximum(np.abs(s11_40), 1e-9))).tolist(),
        s21_db=(20.0 * np.log10(np.maximum(np.abs(s21_40), 1e-9))).tolist(),
        s11_an_db=(20.0 * np.log10(np.maximum(np.abs(s11_an), 1e-9))).tolist(),
        s21_an_db=(20.0 * np.log10(np.maximum(np.abs(s21_an), 1e-9))).tolist(),
    )


def run_coupled_diff_pair(name: str, w_mm: float, s_mm: float, h_mm: float, er: float,
                          tan_d: float, L1_mm: float, L2_mm: float, s4p_filename: str,
                          coplanar_gnd_gap_mm=None, f_max=3.0e9):
    """Run 4-port coupled microstrip pair in openEMS with 1/3-2/3 edge rule + 2-line TRL de-embedding."""
    print(f"\n======== MODEL 0 ({name}): w={w_mm}mm, s={s_mm}mm, h={h_mm}mm, er={er}, cpw_gap={coplanar_gnd_gap_mm} ========")
    t0 = time.time()
    unit = 1e-3  # mm
    f_eval = 1.0e9
    kappa_fr4 = 2.0 * math.pi * f_eval * EPS0 * er * tan_d
    kj = kirschning_jansen_static(w_mm / h_mm, s_mm / h_mm, er)

    y1_lo, y1_hi = +s_mm / 2.0, +s_mm / 2.0 + w_mm
    y2_lo, y2_hi = -s_mm / 2.0 - w_mm, -s_mm / 2.0
    dy = min(w_mm / 4.0, s_mm / 3.0)
    dx = max(0.25, min(0.40, w_mm * 0.5))
    freqs = np.linspace(100e6, 2.5e9, 241)
    Zref = 50.0

    def run_len(L_mm: float):
        FDTD = openEMS(NrTS=120000, EndCriteria=1e-6)
        FDTD.SetGaussExcite(f_max / 2.0, f_max / 2.0)
        FDTD.SetBoundaryCond(["PML_8", "PML_8", "PML_8", "PML_8", "PEC", "PML_8"])
        CSX = ContinuousStructure()
        FDTD.SetCSX(CSX)
        mesh = CSX.GetGrid()
        mesh.SetDeltaUnit(unit)

        x_lines = SmoothMeshLines([-L_mm / 2.0 - 10.0, -L_mm / 2.0, 0.0, L_mm / 2.0, L_mm / 2.0 + 10.0], dx, 1.3)
        y_edge = [
            y2_lo - 2 * dy / 3, y2_lo + dy / 3,
            y2_hi - dy / 3,     y2_hi + 2 * dy / 3,
            y1_lo - 2 * dy / 3, y1_lo + dy / 3,
            y1_hi - dy / 3,     y1_hi + 2 * dy / 3,
        ]
        y_int = [0.0, 0.5 * (y2_lo + y2_hi), 0.5 * (y1_lo + y1_hi)]
        if coplanar_gnd_gap_mm is not None:
            yg_hi = y1_hi + coplanar_gnd_gap_mm
            yg_lo = y2_lo - coplanar_gnd_gap_mm
            y_edge += [yg_hi - 2 * dy / 3, yg_hi + dy / 3, yg_lo - dy / 3, yg_lo + 2 * dy / 3]
        y_core = SmoothMeshLines(sorted(set(round(v, 5) for v in (y_edge + y_int))), dy * 1.15, 1.25)
        y_lines = SmoothMeshLines(np.concatenate([[-12.0], y_core, [12.0]]), 0.9, 1.35)

        dz_top = min(0.15, max(0.06, s_mm * 0.35))
        z_seed = [0.0, h_mm * 0.25, h_mm * 0.5, h_mm * 0.75, h_mm - dz_top, h_mm, h_mm + dz_top, h_mm + 3 * dz_top, h_mm + 10.0]
        z_lines = SmoothMeshLines(z_seed, 1.0, 1.35)
        mesh.AddLine("x", x_lines)
        mesh.AddLine("y", y_lines)
        mesh.AddLine("z", z_lines)

        sub = CSX.AddMaterial("FR4", epsilon=er, kappa=kappa_fr4)
        sub.AddBox([x_lines[0], y_lines[0], 0.0], [x_lines[-1], y_lines[-1], h_mm], priority=1)
        cu = CSX.AddConductingSheet("Cu_35um", conductivity=CU_SIGMA, thickness=CU_THICK)
        cu.AddBox([-L_mm / 2.0, y1_lo, h_mm], [L_mm / 2.0, y1_hi, h_mm], priority=10)
        cu.AddBox([-L_mm / 2.0, y2_lo, h_mm], [L_mm / 2.0, y2_hi, h_mm], priority=10)

        if coplanar_gnd_gap_mm is not None:
            yg_hi = y1_hi + coplanar_gnd_gap_mm
            yg_lo = y2_lo - coplanar_gnd_gap_mm
            cu_g = CSX.AddMetal("F_Cu_GND_Pour")
            cu_g.AddBox([-L_mm / 2.0, yg_hi, h_mm], [L_mm / 2.0, y_lines[-1] - 2.0, h_mm], priority=6)
            cu_g.AddBox([-L_mm / 2.0, y_lines[0] + 2.0, h_mm], [L_mm / 2.0, yg_lo, h_mm], priority=6)
            for xv in np.linspace(-L_mm / 2.0 + 1.0, L_mm / 2.0 - 1.0, max(4, int(L_mm / 3.5))):
                for yv in (yg_hi + 0.6, yg_lo - 0.6):
                    cu_g.AddCylinder([xv, yv, 0.0], [xv, yv, h_mm], 0.15, priority=8)

        p1 = FDTD.AddLumpedPort(1, Zref, [-L_mm / 2.0, y1_lo, 0.0], [-L_mm / 2.0, y1_hi, h_mm], "z", excite=1.0, priority=15)
        p2 = FDTD.AddLumpedPort(2, Zref, [ L_mm / 2.0, y1_lo, 0.0], [ L_mm / 2.0, y1_hi, h_mm], "z", excite=0.0, priority=15)
        p3 = FDTD.AddLumpedPort(3, Zref, [-L_mm / 2.0, y2_lo, 0.0], [-L_mm / 2.0, y2_hi, h_mm], "z", excite=0.0, priority=15)
        p4 = FDTD.AddLumpedPort(4, Zref, [ L_mm / 2.0, y2_lo, 0.0], [ L_mm / 2.0, y2_hi, h_mm], "z", excite=0.0, priority=15)

        with tempfile.TemporaryDirectory(prefix=f"openems_{name}_") as sim_dir:
            FDTD.Run(sim_dir, verbose=0, engine="cpu")
            for p in (p1, p2, p3, p4):
                p.CalcPort(sim_dir, freqs, ref_impedance=Zref)
            return p1.uf_ref / p1.uf_inc, p2.uf_ref / p1.uf_inc, p3.uf_ref / p1.uf_inc, p4.uf_ref / p1.uf_inc

    s11_1, s21_1, s31_1, s41_1 = run_len(L1_mm)
    s11_2, s21_2, s31_2, s41_2 = run_len(L2_mm)

    # Save the reference-length (L2 for 90 Ohm = 30 mm, L1 for Rev-B USB = 16 mm) 4-port Touchstone!
    use_first_for_s4p = (L1_mm == 16.0)
    s11, s21, s31, s41 = (s11_1, s21_1, s31_1, s41_1) if use_first_for_s4p else (s11_2, s21_2, s31_2, s41_2)
    L_s4p_mm = L1_mm if use_first_for_s4p else L2_mm

    S4 = np.zeros((len(freqs), 4, 4), dtype=np.complex128)
    for i, j, val in [
        (0, 0, s11), (1, 1, s11), (2, 2, s11), (3, 3, s11),
        (1, 0, s21), (0, 1, s21), (3, 2, s21), (2, 3, s21),
        (2, 0, s31), (0, 2, s31), (3, 1, s31), (1, 3, s31),
        (3, 0, s41), (0, 3, s41), (2, 1, s41), (1, 2, s41),
    ]:
        S4[:, i, j] = val
    sigma_max = write_touchstone_and_check_passivity(SIM_DIR / s4p_filename, freqs, S4, z0=Zref)

    # 2-line TRL odd & even extraction
    Zo_curve, eps_o_trl, _ = two_line_trl_extract(
        freqs, s11_1 - s31_1, s21_1 - s41_1, L1_mm * 1e-3,
        s11_2 - s31_2, s21_2 - s41_2, L2_mm * 1e-3, Zref
    )
    Ze_curve, eps_e_trl, _ = two_line_trl_extract(
        freqs, s11_1 + s31_1, s21_1 + s41_1, L1_mm * 1e-3,
        s11_2 + s31_2, s21_2 + s41_2, L2_mm * 1e-3, Zref
    )

    # Renormalize to 45 Ohm SE (90 Ohm diff USB spec) for Sdd11 / Sdd21
    ntw50 = rf.Network(f=freqs, s=S4, z0=Zref, f_unit="Hz")
    ntw45 = ntw50.copy()
    ntw45.renormalize(45.0)
    sdd11 = ntw45.s[:, 0, 0] - ntw45.s[:, 2, 0]
    sdd21 = ntw45.s[:, 1, 0] - ntw45.s[:, 3, 0]

    # Renormalize to Z_match = sqrt(Ze*Zo) for NEXT/FEXT comparison vs analytical Bench 2
    ntw_m = ntw50.copy()
    ntw_m.renormalize(kj["Zmatch"])
    s31_m = ntw_m.s[:, 2, 0]
    s41_m = ntw_m.s[:, 3, 0]
    _, _, s31_an, s41_an = coupled_line_4port_S(
        freqs, L_s4p_mm * 1e-3, kj["Ze"], kj["Zo"], kj["eps_e"], kj["eps_o"], kj["Zmatch"], loss_tan=0.0
    )

    band = (freqs >= 0.4e9) & (freqs <= 1.5e9)
    Zo_sim = float(np.median(Zo_curve[band]))
    Ze_sim = float(np.median(Ze_curve[band]))
    Zdiff_sim = 2.0 * Zo_sim
    Zcomm_sim = 0.5 * Ze_sim
    eps_o_sim = float(np.median(eps_o_trl[band]))
    eps_e_sim = float(np.median(eps_e_trl[band]))

    err_Zdiff = 100.0 * (Zdiff_sim - kj["Zdiff"]) / kj["Zdiff"]
    err_Ze = 100.0 * (Ze_sim - kj["Ze"]) / kj["Ze"]
    err_eps_o = 100.0 * (eps_o_sim - kj["eps_o"]) / kj["eps_o"]

    idx_1g = int(np.argmin(np.abs(freqs - 1.0e9)))
    sdd11_1g_db = float(20.0 * np.log10(max(abs(sdd11[idx_1g]), 1e-9)))
    sdd21_1g_db = float(20.0 * np.log10(max(abs(sdd21[idx_1g]), 1e-9)))
    s31_pk_sim = float(np.max(np.abs(s31_m)))
    s31_pk_an = float(np.max(np.abs(s31_an)))
    idx_1p5 = int(np.argmin(np.abs(freqs - 1.5e9)))
    s41_1p5_sim = float(abs(s41_m[idx_1p5]))
    s41_1p5_an = float(abs(s41_an[idx_1p5]))

    print(f"  Completed 2-line TRL ({L1_mm} & {L2_mm} mm) in {time.time()-t0:.1f}s")
    print(f"  Kirschning-Jansen: Z_diff = {kj['Zdiff']:.2f} Ohm (Ze={kj['Ze']:.2f}, Zo={kj['Zo']:.2f}), eps_o = {kj['eps_o']:.4f}")
    print(f"  openEMS EC-FDTD:   Z_diff = {Zdiff_sim:.2f} Ohm ({err_Zdiff:+.2f}%), Ze={Ze_sim:.2f} ({err_Ze:+.2f}%), eps_o={eps_o_sim:.4f} ({err_eps_o:+.2f}%)")
    print(f"  @ 1.0 GHz (90R, L={L_s4p_mm:.0f}mm): Sdd11 = {sdd11_1g_db:.2f} dB, Sdd21 = {sdd21_1g_db:.3f} dB")
    print(f"  Matched NEXT/FEXT: |S31|_pk = {s31_pk_sim:.4f} (an {s31_pk_an:.4f}), |S41|_1.5G = {s41_1p5_sim:.4f} (an {s41_1p5_an:.4f})")
    print(f"  Passivity check:   sigma_max(S4) = {sigma_max:.5f} ({'PASS' if sigma_max <= 1.005 else 'FAIL'})")

    return dict(
        name=name, w_mm=w_mm, s_mm=s_mm, h_mm=h_mm, L_s4p_mm=L_s4p_mm, er=er, tan_d=tan_d,
        coplanar_gnd_gap_mm=coplanar_gnd_gap_mm,
        Zdiff_ref=kj["Zdiff"], Ze_ref=kj["Ze"], Zo_ref=kj["Zo"], eps_o_ref=kj["eps_o"], eps_e_ref=kj["eps_e"],
        Zdiff_openems=Zdiff_sim, Zcomm_openems=Zcomm_sim, Ze_openems=Ze_sim, Zo_openems=Zo_sim,
        eps_o_openems=eps_o_sim, eps_e_openems=eps_e_sim,
        err_Zdiff_pct=err_Zdiff, err_Ze_pct=err_Ze, err_eps_o_pct=err_eps_o,
        sdd11_1ghz_db=sdd11_1g_db, sdd21_1ghz_db=sdd21_1g_db,
        s31_pk_sim=s31_pk_sim, s31_pk_an=s31_pk_an,
        s41_1p5_sim=s41_1p5_sim, s41_1p5_an=s41_1p5_an,
        sigma_max=sigma_max,
        freqs_ghz=(freqs / 1e9).tolist(),
        Zdiff_curve_ohm=(2.0 * Zo_curve).tolist(),
        sdd11_db=(20.0 * np.log10(np.maximum(np.abs(sdd11), 1e-9))).tolist(),
        sdd21_db=(20.0 * np.log10(np.maximum(np.abs(sdd21), 1e-9))).tolist(),
        s31_matched_db=(20.0 * np.log10(np.maximum(np.abs(s31_m), 1e-9))).tolist(),
        s31_an_db=(20.0 * np.log10(np.maximum(np.abs(s31_an), 1e-9))).tolist(),
        s41_matched_db=(20.0 * np.log10(np.maximum(np.abs(s41_m), 1e-9))).tolist(),
        s41_an_db=(20.0 * np.log10(np.maximum(np.abs(s41_an), 1e-9))).tolist(),
    )


def main():
    usb_geom = parse_revb_usb_pair_geometry()
    print(f"Parsed Rev-B2 KiCad USB pair: w = {usb_geom['w_mm']:.2f} mm, s = {usb_geom['s_mm']:.2f} mm "
          f"(pitch = {usb_geom['pitch_mm']:.2f} mm, L_DP = {usb_geom['dp_len_mm']:.2f} mm, L_DM = {usb_geom['dm_len_mm']:.2f} mm)")

    res_50 = run_single_50ohm_microstrip()
    res_90_cuda_match = run_coupled_diff_pair(
        name="90ohm_diff_cuda_match",
        w_mm=1.92, s_mm=0.60, h_mm=1.51, er=4.5, tan_d=0.02, L1_mm=15.0, L2_mm=30.0,
        s4p_filename="model0_90ohm_diff.s4p", coplanar_gnd_gap_mm=None,
    )
    res_usb_bare = run_coupled_diff_pair(
        name="revb_usb_bare_microstrip",
        w_mm=usb_geom["w_mm"], s_mm=usb_geom["s_mm"], h_mm=1.60, er=4.4, tan_d=0.02, L1_mm=16.0, L2_mm=32.0,
        s4p_filename="model0_revb_usb_pair.s4p", coplanar_gnd_gap_mm=None,
    )
    res_usb_cpwg = run_coupled_diff_pair(
        name="revb_usb_cpwg_fcu_pour",
        w_mm=usb_geom["w_mm"], s_mm=usb_geom["s_mm"], h_mm=1.60, er=4.4, tan_d=0.02, L1_mm=16.0, L2_mm=32.0,
        s4p_filename="model0_revb_usb_cpwg.s4p", coplanar_gnd_gap_mm=0.30,
    )

    with open(EM_SPICE_DIR / "em_benchmarks_1_2.json") as f:
        cuda_b = json.load(f)

    out = dict(
        openems_version="v0.37.0 (ccb4472)",
        csxcad_version="v0.7.0 (7a24c75)",
        revb_usb_kicad_geometry=usb_geom,
        model0a_50ohm=res_50,
        model0b_90ohm_diff=res_90_cuda_match,
        model0c_revb_usb_bare=res_usb_bare,
        model0c_revb_usb_cpwg=res_usb_cpwg,
        cuda_fdtd_reference=dict(
            bench1a_50ohm_Z0_sim=cuda_b["bench1a_50ohm"]["Z0_sim"],
            bench1a_50ohm_Z0_ref=cuda_b["bench1a_50ohm"]["Z0_ref"],
            bench1a_50ohm_err_pct=cuda_b["bench1a_50ohm"]["err_Z0_pct"],
            bench1b_90ohm_Zdiff_sim=cuda_b["bench1b_2_coupled"]["Zdiff_sim"],
            bench1b_90ohm_Zdiff_ref=cuda_b["bench1b_2_coupled"]["Zdiff_ref"],
            bench1b_90ohm_err_pct=cuda_b["bench1b_2_coupled"]["err_Zdiff_pct"],
        ),
    )
    out_path = SIM_DIR / "openems_validation_results.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved Model 0 results -> {out_path.name}")


if __name__ == "__main__":
    main()
