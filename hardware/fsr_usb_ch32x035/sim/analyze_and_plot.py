#!/usr/bin/env python3
"""
Cross-check ngspice simulation outputs against closed-form analog physics
and generate publication-quality plots for the CH32X035F7P6 FSR board.

Reads outputs in ./out/ produced by:
  - sim1_dc_sweep.cir
  - sim2a_transient_settling.cir
  - sim2b_charge_pump.cir
  - sim3_filter_ac_step.cir

Writes PNG plots to ./ (and optionally copies to --brain-dir).
"""
from __future__ import annotations

import argparse
import math
import os
import re
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


# ------------------------------------------------------------------------------
# Constants matching params.inc & firmware 2.0.0 ground truth
# ------------------------------------------------------------------------------
VDD = 3.3
ADC_MAX_12B = 4095.0
FW_FULL_SCALE = 65520.0  # 16 * 4095
LSB_MV = 1000.0 * VDD / ADC_MAX_12B  # 0.80586 mV / 12-bit LSB
R_PD_BOARD = 22_000.0
C_FILT_BOARD = 100e-9
C_SAMP = 21e-12
C_PIN = 5e-12
C_TRACE = 2e-12
C_CABLE_NOM = 25e-12
R_SW_MAX = 1500.0
T_ACQ_FW = 11.0 / 6e6  # 1.833333 us (SMP=11 @ 6 MHz)
T_MUX_START = 55e-9    # S_mux closes at t = 55 ns in sim2a

# Interlink FSR 400 Short Tail digitized curve (docs/media/src/fsr400_data.py)
GRAPH_RF = [
    (26, 180_000), (50, 37_700), (100, 15_500), (200, 8_700),
    (500, 4_200), (1000, 2_600), (1900, 1_600),
]

# Style
plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "#fcfcfd",
    "axes.edgecolor": "#444444",
    "axes.linewidth": 0.9,
    "grid.color": "#d8dce3",
    "grid.linewidth": 0.6,
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 9.5,
    "legend.fontsize": 8.2,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
})

# Colorblind-friendly palette
C_BLUE = "#0072B2"
C_ORANGE = "#D55E00"
C_GREEN = "#009E73"
C_PURPLE = "#CC79A7"
C_SKY = "#56B4E9"
C_GOLD = "#E69F00"
C_RED = "#C02942"
C_GRAY = "#555555"


def parse_spice_val(s: str) -> float:
    """Parse SPICE numeric string with optional suffix (f, p, n, u, m, k, meg)."""
    s = s.strip().lower()
    if s.endswith("meg"):
        return float(s[:-3]) * 1e6
    suffixes = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3}
    if s and s[-1] in suffixes:
        return float(s[:-1]) * suffixes[s[-1]]
    return float(s)


def load_params_inc(path: Path) -> Dict[str, float]:
    """Read numeric .param definitions from params.inc."""
    params: Dict[str, float] = {}
    pat = re.compile(r"^\s*\.param\s+([A-Za-z0-9_]+)\s*=\s*([^\s;]+)", re.IGNORECASE)
    with open(path) as f:
        for line in f:
            m = pat.match(line)
            if m:
                try:
                    params[m.group(1)] = parse_spice_val(m.group(2))
                except ValueError:
                    pass
    return params


def load_table(path: Path) -> List[List[str]]:
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            rows.append(line.split())
    return rows


def load_wrdata(path: Path) -> np.ndarray:
    """Load ngspice wrdata ASCII file into 2D float array."""
    data = np.loadtxt(path)
    if data.ndim == 1:
        data = data[None, :]
    return data


# ==============================================================================
# Analytical Cross-Checks
# ==============================================================================
def run_crosschecks(out_dir: Path, params: Dict[str, float]) -> Dict[str, object]:
    print("=" * 78)
    print("NGSPICE vs CLOSED-FORM ANALYTICAL CROSS-CHECK")
    print("=" * 78)
    results: Dict[str, object] = {}
    r_unp = params.get("R_FSR_UNPRESSED", 10e6)
    r_firm = params.get("R_FSR_FIRM", 2e3)
    r_cable = params.get("R_CABLE", 0.15)

    # --- 1. DC Sweep & Ratiometric / Leakage checks ---
    dc = np.loadtxt(out_dir / "sim1_dc_sweep.dat", comments="#")
    r_fsr = dc[:, 0]
    v_10k, v_22k, v_47k, v_100k = dc[:, 1], dc[:, 2], dc[:, 3], dc[:, 4]
    v_22k_lo, v_22k_hi = dc[:, 5], dc[:, 6]
    v_22k_lp, v_22k_lm = dc[:, 7], dc[:, 8]

    # Analytical divider (including R_cable = 0.15 Ohm)
    v_22k_ana = VDD * R_PD_BOARD / (R_PD_BOARD + r_fsr + 0.15)
    max_dc_err_uV = np.max(np.abs(v_22k - v_22k_ana)) * 1e6
    # Ratiometric check: V(VDD_lo)/VDD_lo vs V(VDD_nom)/VDD_nom
    ratio_nom = v_22k / VDD
    ratio_lo = v_22k_lo / (VDD * 0.98)
    ratio_hi = v_22k_hi / (VDD * 1.02)
    max_ratio_err_lsb = np.max(np.maximum(np.abs(ratio_lo - ratio_nom),
                                          np.abs(ratio_hi - ratio_nom))) * ADC_MAX_12B
    # Leakage shift at open (10 MOhm)
    r_th_open = (R_PD_BOARD * (10e6 + 0.15)) / (R_PD_BOARD + 10e6 + 0.15)
    lkg_ana_mv = 2e-6 * r_th_open * 1e3
    lkg_sim_mv = (v_22k_lp[-1] - v_22k[-1]) * 1e3
    assert max_dc_err_uV < 50.0, f"DC error too large: {max_dc_err_uV} uV"
    # Note: ngspice "$&var" formats to 6 sig figs (~5e-6 relative -> ~0.015 LSB rounding)
    assert max_ratio_err_lsb < 0.02, f"Ratiometric error: {max_ratio_err_lsb} LSB"
    assert abs(lkg_sim_mv - lkg_ana_mv) < 0.05
    print(f"[PASS] Sim 1 DC divider max |ngspice - analytical| : {max_dc_err_uV:.3f} uV")
    print(f"[PASS] Sim 1 Ratiometric +-2% VDD residual error   : {max_ratio_err_lsb:.6f} LSB (exact cancellation)")
    print(f"[PASS] Sim 1 +2 uA leakage @ 10M (Rpd=22k)         : ngspice +{lkg_sim_mv:.2f} mV vs ana +{lkg_ana_mv:.2f} mV (+{lkg_sim_mv/LSB_MV:.1f} LSB)")

    # --- 2A. Single-window transient settling ---
    s2a_rows = load_table(out_dir / "sim2a_summary.dat")
    s2a = {r[0]: r for r in s2a_rows}

    # Check board as-designed High->Low (C_filt = 100n, C_cable = 25p, R_pd = 22k, R_fsr = 10M)
    c_ext = C_FILT_BOARD + C_CABLE_NOM + C_PIN + C_TRACE
    v_tgt_open = VDD * R_PD_BOARD / (R_PD_BOARD + 10e6 + 0.15)
    tau_rc_open = r_th_open * (c_ext + C_SAMP)
    dv1_ana_mv = (VDD - v_tgt_open) * (C_SAMP / (c_ext + C_SAMP)) * math.exp(-T_ACQ_FW / tau_rc_open) * 1e3
    dv1_sim_mv = float(s2a["HL_board_100n_25p"][10])
    err_pct_2a = 100.0 * abs(dv1_sim_mv - dv1_ana_mv) / dv1_ana_mv
    assert err_pct_2a < 0.5, f"Sim2A mismatch: {dv1_sim_mv} vs {dv1_ana_mv}"
    print(f"[PASS] Sim 2A HL board 100n @ 1.833 us             : ngspice +{dv1_sim_mv:.4f} mV ({dv1_sim_mv/LSB_MV:.3f} LSB) vs ana +{dv1_ana_mv:.4f} mV ({err_pct_2a:.3f}% diff)")

    # Check Low->High hardest press (500 Ohm, C_filt = 100n)
    r_th_500 = (R_PD_BOARD * 500.15) / (R_PD_BOARD + 500.15)
    v_tgt_500 = VDD * R_PD_BOARD / (R_PD_BOARD + 500.15)
    tau_rc_500 = r_th_500 * (c_ext + C_SAMP)
    dv1_lh_ana_mv = -v_tgt_500 * (C_SAMP / (c_ext + C_SAMP)) * math.exp(-T_ACQ_FW / tau_rc_500) * 1e3
    dv1_lh_sim_mv = float(s2a["LH_100n_rfsr_500"][10])
    err_pct_lh = 100.0 * abs(dv1_lh_sim_mv - dv1_lh_ana_mv) / abs(dv1_lh_ana_mv)
    assert err_pct_lh < 0.5
    print(f"[PASS] Sim 2A LH board 100n @ 500 Ohm, 1.833 us    : ngspice {dv1_lh_sim_mv:.4f} mV ({dv1_lh_sim_mv/LSB_MV:.3f} LSB) vs ana {dv1_lh_ana_mv:.4f} mV ({err_pct_lh:.3f}% diff)")

    # Check No-Cap bare board exact 2-node analytical matrix exponential
    # State [v_pin, v_csamp] with C1 = C_pin + C_trace = 7 pF, C2 = C_samp = 21 pF, R1 = R_th_open, R2 = R_sw_max
    c1 = C_PIN + C_TRACE
    c2 = C_SAMP
    r1 = r_th_open
    r2 = R_SW_MAX
    A = np.array([
        [-(1.0 / r1 + 1.0 / r2) / c1, (1.0 / r2) / c1],
        [(1.0 / r2) / c2, -(1.0 / r2) / c2],
    ])
    eigvals, eigvecs = np.linalg.eig(A)
    dv_init = np.array([0.0, VDD - v_tgt_open])
    coeffs = np.linalg.solve(eigvecs, dv_init)
    dv_t = eigvecs @ (coeffs * np.exp(eigvals * T_ACQ_FW))
    nocap_ana_mv = float(np.real(dv_t[1]) * 1e3)
    nocap_sim_mv = float(s2a["HL_nocap_0p"][10])
    err_pct_nocap = 100.0 * abs(nocap_sim_mv - nocap_ana_mv) / nocap_ana_mv
    assert err_pct_nocap < 1.0, f"No-cap ODE mismatch: {nocap_sim_mv} vs {nocap_ana_mv}"
    print(f"[PASS] Sim 2A HL no-cap (Cpin+Ctr=7p) @ 1.833 us   : ngspice +{nocap_sim_mv:.2f} mV ({nocap_sim_mv/LSB_MV:.1f} LSB) vs exact 2-cap ODE +{nocap_ana_mv:.2f} mV ({err_pct_nocap:.3f}% diff)")

    # --- 2B. Multi-scan steady-state charge-pump crosstalk ---
    s2b_rows = load_table(out_dir / "sim2b_summary.dat")
    s2b = {r[0]: r for r in s2b_rows}
    for name, T_scan, r_pd, c_f in [
        ("default_200Hz_OS16_g4", 1.25e-3, 22e3, 100e-9),
        ("ungrouped_200Hz_OS16_g1", 312.5e-6, 22e3, 100e-9),
        ("maxrate_2000Hz_OS16_g4", 125e-6, 22e3, 100e-9),
        ("c10n_200Hz_OS16_g4", 1.25e-3, 22e3, 10e-9),
    ]:
        r_th = (r_pd * (r_unp + r_cable)) / (r_pd + r_unp + r_cable)
        v_dc = VDD * r_pd / (r_pd + r_unp + r_cable)
        c_tot = c_f + C_CABLE_NOM + C_PIN + C_TRACE
        alpha = c_tot / (c_tot + C_SAMP)
        # During the full period T_scan (both acquisition + idle), the node discharges through R_th
        decay_idle = math.exp(-(T_scan - T_ACQ_FW) / (r_th * c_tot))
        decay_acq = math.exp(-T_ACQ_FW / (r_th * (c_tot + C_SAMP)))
        # Fixed point measured at the END of the acquisition window:
        # V_end = V_dc + decay_acq * (alpha * (V_end - V_dc) * decay_idle + (1 - alpha) * (VDD - V_dc))
        dv_ss_ana_mv = (decay_acq * (1.0 - alpha) * (VDD - v_dc) / (1.0 - alpha * decay_idle * decay_acq)) * 1e3
        dv_ss_sim_mv = float(s2b[name][7])
        diff_pct = 100.0 * abs(dv_ss_sim_mv - dv_ss_ana_mv) / dv_ss_ana_mv
        assert diff_pct < 0.5, f"Sim2B {name}: {dv_ss_sim_mv} vs {dv_ss_ana_mv}"
        print(f"[PASS] Sim 2B {name:24s}             : ngspice +{dv_ss_sim_mv:.3f} mV ({dv_ss_sim_mv/LSB_MV:.2f} LSB) vs exact map +{dv_ss_ana_mv:.3f} mV ({diff_pct:.2f}% diff)")

    # --- 3A. AC corner frequency ---
    s3a_rows = load_table(out_dir / "sim3a_ac_summary.dat")
    max_fc_err_pct = 0.0
    for r in s3a_rows:
        rf = parse_spice_val(r[0])
        cf = parse_spice_val(r[1])
        fc_sim = float(r[2])
        r_th = (R_PD_BOARD * (rf + r_cable)) / (R_PD_BOARD + rf + r_cable)
        c_tot = cf + C_CABLE_NOM + C_PIN + C_TRACE
        fc_ana = 1.0 / (2.0 * math.pi * r_th * c_tot)
        err_pct = 100.0 * abs(fc_sim - fc_ana) / fc_ana
        max_fc_err_pct = max(max_fc_err_pct, err_pct)
    assert max_fc_err_pct < 1.0, f"AC fc mismatch: {max_fc_err_pct}%"
    print(f"[PASS] Sim 3A AC -3 dB corners (all 30 R x C cases): max |ngspice - 1/(2pi Rth C)| = {max_fc_err_pct:.3f}%")

    # --- 3B. Step response rise/fall time ---
    s3b_rows = load_table(out_dir / "sim3b_step_summary.dat")
    s3b = {r[0]: r for r in s3b_rows}
    r_th_firm = (R_PD_BOARD * (r_firm + r_cable)) / (R_PD_BOARD + r_firm + r_cable)
    r_th_unp = (R_PD_BOARD * (r_unp + r_cable)) / (R_PD_BOARD + r_unp + r_cable)
    c_tot_100n = 100e-9 + C_CABLE_NOM + C_PIN + C_TRACE
    tr_ana = math.log(9.0) * r_th_firm * c_tot_100n * 1e3
    tf_ana = math.log(9.0) * r_th_unp * c_tot_100n * 1e3
    tr_sim = float(s3b["100n"][1])
    tf_sim = float(s3b["100n"][2])
    assert abs(tr_sim - tr_ana) / tr_ana < 0.015
    assert abs(tf_sim - tf_ana) / tf_ana < 0.015
    print(f"[PASS] Sim 3B Step 100n firm press ({r_unp/1e6:.1f}M->{r_firm/1e3:.1f}k) : tr={tr_sim:.3f} ms (ana {tr_ana:.3f}), tf={tf_sim:.3f} ms (ana {tf_ana:.3f}), ratio={tf_sim/tr_sim:.1f}x")
    print("=" * 78)
    results["s2a"] = s2a
    results["s2b"] = s2b
    results["s3a"] = s3a_rows
    results["s3b"] = s3b
    return results


# ==============================================================================
# Figure 1: DC Transfer Curve, Sensitivity & Ratiometric / Leakage Margin
# ==============================================================================
def plot_fig1_dc(out_dir: Path, save_path: Path) -> None:
    dc = np.loadtxt(out_dir / "sim1_dc_sweep.dat", comments="#")
    r_fsr = dc[:, 0]
    v_10k, v_22k, v_47k, v_100k = dc[:, 1], dc[:, 2], dc[:, 3], dc[:, 4]
    v_22k_lp, v_22k_lm = dc[:, 7], dc[:, 8]

    bp_rows = load_table(out_dir / "sim1_breakpoints.dat")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.4), dpi=180)
    fig.suptitle(
        "CH32X035F7P6 FSR Front End — Analysis (a): DC Divider Transfer Curve & Sensitivity (ngspice)",
        fontsize=11.8, fontweight="bold", y=0.98,
    )

    # Shaded FSR400B working zones
    zones = [
        (100, 1000, "#fde2e4", "Hardest\n(<1 kΩ)"),
        (1000, 5000, "#fff1d0", "Firm\n(0.5–2 kg)"),
        (5000, 40_000, "#dff5e1", "Typical Raspberry\nGrip (50–400 g)"),
        (40_000, 250_000, "#e3f2fd", "Light Touch\n(20–50 g)"),
        (1_000_000, 10_000_000, "#f0f0f4", "Unpressed\n(>1 MΩ)"),
    ]
    for ax in (ax1, ax2):
        for lo, hi, col, _ in zones:
            ax.axvspan(lo, hi, color=col, alpha=0.55, zorder=0)

    # Panel A: V_ADC and 12-bit counts vs R_FSR
    ax1.semilogx(r_fsr, v_10k, color=C_SKY, lw=1.7, ls="--", label=r"$R_{pd} = 10\ \mathrm{k\Omega}$ (candidate)")
    ax1.semilogx(r_fsr, v_22k, color=C_BLUE, lw=2.6, label=r"$R_{pd} = 22\ \mathrm{k\Omega}$ (Rev-A board: R7–R10)")
    ax1.semilogx(r_fsr, v_47k, color=C_GOLD, lw=1.7, ls="-.", label=r"$R_{pd} = 47\ \mathrm{k\Omega}$ (candidate)")
    ax1.semilogx(r_fsr, v_100k, color=C_ORANGE, lw=1.7, ls=":", label=r"$R_{pd} = 100\ \mathrm{k\Omega}$ (candidate)")

    # Leakage band on 22 kOhm curve (DS Table 3-13: +-2 uA max, clipped at 0..VDD)
    ax1.fill_between(
        r_fsr, np.clip(v_22k_lm, 0, VDD), np.clip(v_22k_lp, 0, VDD),
        color=C_BLUE, alpha=0.18, label=r"22 kΩ ±2 µA max pin leakage (DS Table 3-13)",
    )

    # Mark parameterized breakpoints on the 22 kOhm curve
    for row in bp_rows:
        lbl, r_val, v22 = row[0], float(row[1]), float(row[3])
        c12 = v22 / VDD * ADC_MAX_12B
        ax1.scatter([r_val], [v22], color=C_BLUE, edgecolor="white", s=44, zorder=5)
        offsets = {
            "unpressed": (-62, 16),
            "light": (-8, 14),
            "typical": (10, 10),
            "firm": (12, -32),
            "hardest": (-52, -34),
        }
        dx, dy = offsets.get(lbl, (6, 8))
        ax1.annotate(
            f"{lbl}\n{v22:.2f} V ({c12:.0f})",
            xy=(r_val, v22), xytext=(dx, dy), textcoords="offset points",
            fontsize=7.6, color="#1a2a3a",
            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#aac0d4", alpha=0.9),
            arrowprops=dict(arrowstyle="-", color="#667788", lw=0.7),
        )

    for lo, hi, _, txt in zones:
        ax1.text(math.sqrt(lo * hi), 3.38, txt, ha="center", va="bottom", fontsize=7.4, color="#333333")

    ax1.set_xlim(100, 1e7)
    ax1.set_ylim(-0.05, 3.68)
    ax1.set_xlabel(r"FSR400B Resistance $R_{\mathrm{FSR}}$ ($\Omega$, log scale)")
    ax1.set_ylabel(r"ADC Pin Voltage $V_{\mathrm{ADC}}$ (V) at $V_{\mathrm{DD}} = 3.30\ \mathrm{V}$")
    ax1.set_title("(A) Divider Voltage & 12-bit ADC Counts vs $R_{\\mathrm{FSR}}$", pad=12)
    ax1.grid(True, which="both", alpha=0.5)
    ax1.legend(loc="lower left", framealpha=0.92)

    # Secondary y-axis: 12-bit ADC counts (and note 16x FW raw scale)
    ax1r = ax1.twinx()
    ax1r.set_ylim(ax1.get_ylim()[0] / VDD * ADC_MAX_12B, ax1.get_ylim()[1] / VDD * ADC_MAX_12B)
    ax1r.set_yticks([0, 1024, 2048, 3072, 4095])
    ax1r.set_yticklabels(["0\n(0)", "1024\n(16k)", "2048\n(32.8k)", "3072\n(49.2k)", "4095\n(65520)"])
    ax1r.set_ylabel("12-bit ADC Code (FW 16× raw)", fontsize=9.0)

    # Panel B: Log-slope discrimination sensitivity |d(12-bit code) / d(log10 R_FSR)|
    log_r = np.log10(r_fsr)
    for vals, col, ls, lw, lab in [
        (v_10k, C_SKY, "--", 1.7, "10 kΩ"),
        (v_22k, C_BLUE, "-", 2.6, "22 kΩ (Rev-A)"),
        (v_47k, C_GOLD, "-.", 1.7, "47 kΩ"),
        (v_100k, C_ORANGE, ":", 1.7, "100 kΩ"),
    ]:
        counts_12 = vals / VDD * ADC_MAX_12B
        sens = np.abs(np.gradient(counts_12, log_r))
        ax2.semilogx(r_fsr, sens, color=col, ls=ls, lw=lw, label=lab)

    # Overlay Interlink FSR400 datasheet force ticks at top of Panel B
    for g, r_ohm in GRAPH_RF:
        ax2.axvline(r_ohm, color="#777777", ls=":", lw=0.6, alpha=0.45)
        lbl_g = f"{g/1000:.1f}kg" if g >= 1000 else f"{g}g"
        ax2.text(r_ohm, 2460, lbl_g, ha="center", va="bottom", fontsize=7.2, color="#444444", rotation=45)

    # Annotation box with ratiometric + leakage summary (placed cleanly in open upper-left / lower-right)
    info_txt = (
        "Key DC Margins (R_pd = 22 kΩ):\n"
        "• Ratiometric VDD (±2%, 3.23–3.37 V):\n"
        "  0.000 LSB shift (exact cancellation)\n"
        "• 50 g–500 g span (38k → 4.2k Ω):\n"
        "  1510 → 3439 counts (47% of 12-bit span)\n"
        "• Hardest 500 Ω: 4004 counts\n"
        "  (91 LSB headroom; 100 kΩ leaves 20 LSB)\n"
        "• Worst-case ±2 µA pin leakage (open):\n"
        "  ±43.9 mV (±54.5 LSB), removed by tare"
    )
    ax2.text(
        0.53, 0.25, info_txt, transform=ax2.transAxes, fontsize=7.4, va="center",
        bbox=dict(boxstyle="round,pad=0.38", fc="white", ec="#bbbbbb", alpha=0.95),
    )

    ax2.set_xlim(100, 1e7)
    ax2.set_ylim(0, 2900)
    ax2.set_xlabel(r"FSR400B Resistance $R_{\mathrm{FSR}}$ ($\Omega$, log scale)")
    ax2.set_ylabel(r"Local Discrimination $|\mathrm{d}(\mathrm{code}_{12}) / \mathrm{d}(\log_{10} R_{\mathrm{FSR}})|$ (LSB / dec)")
    ax2.set_title("(B) Sensitivity per Decade & Interlink Force Reference", pad=12)
    ax2.grid(True, which="both", alpha=0.5)
    ax2.legend(loc="upper right", bbox_to_anchor=(0.99, 0.99), title="Peak at R_FSR = R_pd", title_fontsize=7.3, fontsize=7.6, framealpha=0.93)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(save_path, dpi=180)
    plt.close(fig)


# ==============================================================================
# Figure 2: Transient Channel-Switching Settling & Multi-Scan Charge Pump
# ==============================================================================
def plot_fig2_transient(out_dir: Path, save_path: Path, params: Dict[str, float]) -> None:
    s2a_rows = load_table(out_dir / "sim2a_summary.dat")
    s2a = {r[0]: r for r in s2a_rows}
    s2b_rows = load_table(out_dir / "sim2b_summary.dat")
    s2b = {r[0]: r for r in s2b_rows}
    r_unp = params.get("R_FSR_UNPRESSED", 10e6)
    r_cable = params.get("R_CABLE", 0.15)

    fig, axes = plt.subplots(2, 2, figsize=(13.6, 9.2), dpi=180)
    (axA, axB), (axC, axD) = axes
    fig.suptitle(
        "CH32X035F7P6 ADC Transient Analysis (b): Single-Window Acquisition Settling & Multi-Scan Charge-Pump Crosstalk (ngspice)",
        fontsize=11.4, fontweight="bold", y=0.985,
    )

    # --- Panel A: Single-acquisition error waveforms (High->Low: 3.3 V -> Open 10 MOhm, R_pd = 22 kOhm) ---
    v_tgt = float(s2a["HL_board_100n_25p"][7])
    wf_specs = [
        ("sim2a_wf_nocap_80p.dat",   "No C_filt, 80 pF cable (~80 cm)",   C_RED,    "-",  1.8),
        ("sim2a_wf_nocap_25p.dat",   "No C_filt, 25 pF cable (~25 cm)",   C_ORANGE, "--", 1.8),
        ("sim2a_wf_nocap_0p.dat",    "No C_filt, 0 pF cable (bare PCB)",  C_GOLD,   ":",  1.8),
        ("sim2a_wf_1n.dat",          "C_filt = 1 nF, 25 pF cable",        C_PURPLE, "-.", 1.8),
        ("sim2a_wf_10n.dat",         "C_filt = 10 nF, 25 pF cable",       C_SKY,    "-",  1.9),
        ("sim2a_wf_board_100n.dat",  "C_filt = 100 nF (Rev-A board)",     C_BLUE,   "-",  2.6),
    ]
    for fname, lab, col, ls, lw in wf_specs:
        d = load_wrdata(out_dir / fname)
        t_us = (d[:, 0] - T_MUX_START) * 1e6
        mask = t_us >= 0.0
        err_mv = np.maximum(np.abs(d[mask, 1] - v_tgt) * 1e3, 1e-2)
        axA.semilogy(t_us[mask], err_mv, color=col, ls=ls, lw=lw, label=lab)

    # Vertical markers for CH32X035 acquisition windows
    for tx, lbl, col, lw, ha, dx, yval in [
        (4 / 6.0,   "SMP=4\n(0.67 µs)",     "#777777", 0.9, "left",   0.04, 2400),
        (11 / 6.0,  "FW 2.0.0\nSMP=11 @ 6 MHz\n(1.833 µs)", C_GREEN, 1.8, "left", 0.04, 2400),
        (11 / 3.0,  "SMP=11 @ 3 MHz\n(/16: 3.67 µs)", "#555555", 0.9, "right", -0.05, 1900),
    ]:
        axA.axvline(tx, color=col, ls="--", lw=lw)
        axA.text(tx + dx, yval, lbl,
                 fontsize=7.5, color=col, fontweight="bold" if (1 < tx < 2.5) else "normal",
                 va="top", ha=ha)

    axA.axhline(LSB_MV, color="#333333", ls=":", lw=1.0)
    axA.axhline(0.5 * LSB_MV, color="#666666", ls=":", lw=0.8)
    axA.text(3.96, LSB_MV * 1.12, "1 LSB (0.81 mV)", ha="right", va="bottom", fontsize=7.5, color="#333333")
    axA.text(3.96, 0.5 * LSB_MV * 0.88, "0.5 LSB", ha="right", va="top", fontsize=7.3, color="#555555")

    axA.set_xlim(0, 4.0)
    axA.set_ylim(0.15, 4000)
    axA.set_xlabel("Time Since MUX Switch Closure (µs)")
    axA.set_ylabel(r"$|V(C_{\mathrm{samp}}) - V_{\mathrm{target}}|$ (mV, log scale)")
    axA.set_title("(A) Single-Window Settling: High→Low (3.3 V → Open, $R_{\\mathrm{sw}} = 1.5\\ \\mathrm{k\\Omega}$)")
    axA.grid(True, which="both", alpha=0.45)
    axA.legend(loc="lower left", ncol=1, framealpha=0.92, fontsize=7.6)

    axAr = axA.twinx()
    axAr.set_yscale("log")
    axAr.set_ylim(axA.get_ylim()[0] / LSB_MV, axA.get_ylim()[1] / LSB_MV)
    axAr.set_ylabel("Error (12-bit LSBs)")

    # --- Panel B: Parametric Single-Window Error at Exact FW 2.0.0 Window (t_acq = 1.833 us) ---
    cats = [
        ("Board Rev A\n(100n, 22k, H→L)",         abs(float(s2a["HL_board_100n_25p"][12])), C_BLUE),
        ("Board Rev A\n(100n, 500Ω, L→H)",        abs(float(s2a["LH_100n_rfsr_500"][12])),  C_BLUE),
        ("Board + 80pF\ncable (100n, H→L)",       abs(float(s2a["HL_100n_80p"][12])),       C_GREEN),
        ("C_filt=220n\n(22k, H→L)",               abs(float(s2a["HL_220n_25p"][12])),       C_GREEN),
        ("C_filt=47n\n(22k, H→L)",                abs(float(s2a["HL_47n_25p"][12])),        C_SKY),
        ("C_filt=10n\n(22k, H→L)",                abs(float(s2a["HL_10n_25p"][12])),        C_GOLD),
        ("C_filt=1n\n(22k, H→L)",                 abs(float(s2a["HL_1n_25p"][12])),         C_ORANGE),
        ("No cap, 0pF\n(22k, H→L)",               abs(float(s2a["HL_nocap_0p"][12])),       C_RED),
        ("No cap, 25pF\n(22k, H→L)",              abs(float(s2a["HL_nocap_25p"][12])),      C_RED),
        ("No cap, 80pF\n(22k, H→L)",              abs(float(s2a["HL_nocap_80p"][12])),      C_RED),
        ("No cap, 25pF\n(100k, H→L)",             abs(float(s2a["HL_nocap_rpd_100k"][12])), "#7a0019"),
    ]
    y_pos = np.arange(len(cats))
    vals = [c[1] for c in cats]
    cols = [c[2] for c in cats]
    bars = axB.barh(y_pos, vals, color=cols, alpha=0.88, edgecolor="#333333", linewidth=0.5)
    axB.set_xscale("log")
    axB.set_xlim(0.15, 4500)
    axB.set_yticks(y_pos)
    axB.set_yticklabels([c[0] for c in cats], fontsize=7.7)
    axB.set_ylim(len(cats) - 0.3, -1.05)
    axB.axvline(0.5, color="#666666", ls=":", lw=1.0)
    axB.axvline(1.0, color="#222222", ls="--", lw=1.1)
    axB.text(1.06, -0.62, "1 LSB target", fontsize=7.5, color="#222222", fontweight="bold", va="center")
    axB.text(0.46, -0.62, "0.5", fontsize=7.2, color="#666666", ha="right", va="center")
    for bar, v in zip(bars, vals):
        axB.text(v * 1.13, bar.get_y() + bar.get_height() / 2,
                 f"{v:.2f} LSB ({v*LSB_MV:.2f} mV)" if v < 10 else f"{v:.0f} LSB ({v*LSB_MV:.0f} mV)",
                 va="center", fontsize=7.5, color="#1a1a1a")
    axB.set_xlabel("Single-Window Settling Error at t_acq = 1.833 µs (12-bit LSBs, log scale)")
    axB.set_title("(B) Parametric Margin Sweep at Actual FW Window (11 cycles @ 6 MHz)")
    axB.grid(True, axis="x", which="both", alpha=0.45)

    # --- Panel C: Error vs R_pd and Cable C (With vs Without 100 nF) ---
    rpds = [10, 22, 47, 100]
    err_rpd_100n = [
        abs(float(s2a["HL_100n_rpd_10k"][12])),
        abs(float(s2a["HL_board_100n_25p"][12])),
        abs(float(s2a["HL_100n_rpd_47k"][12])),
        abs(float(s2a["HL_100n_rpd_100k"][12])),
    ]
    err_rpd_nocap = [
        abs(float(s2a["HL_nocap_rpd_10k"][12])),
        abs(float(s2a["HL_nocap_25p"][12])),
        abs(float(s2a["HL_nocap_rpd_47k"][12])),
        abs(float(s2a["HL_nocap_rpd_100k"][12])),
    ]
    err_rpd_nocap_3m = [
        abs(float(s2a["HL_nocap_rpd_10k"][11])) / LSB_MV,
        abs(float(s2a["HL_nocap_25p"][11])) / LSB_MV,
        abs(float(s2a["HL_nocap_rpd_47k"][11])) / LSB_MV,
        abs(float(s2a["HL_nocap_rpd_100k"][11])) / LSB_MV,
    ]
    # Also plot multi-scan steady-state error vs R_pd at 200 Hz (default) & 2000 Hz!
    # Analytical steady-state exact map for smooth curve vs R_pd
    rpd_grid = np.logspace(np.log10(10e3), np.log10(100e3), 40)
    def ss_lsb(rpd_arr, t_scan):
        out = []
        for rp in rpd_arr:
            rth = (rp * (r_unp + r_cable)) / (rp + r_unp + r_cable)
            vdc = VDD * rp / (rp + r_unp + r_cable)
            ct = C_FILT_BOARD + C_CABLE_NOM + C_PIN + C_TRACE
            alpha = ct / (ct + C_SAMP)
            dec_idle = math.exp(-(t_scan - T_ACQ_FW) / (rth * ct))
            dec_acq = math.exp(-T_ACQ_FW / (rth * (ct + C_SAMP)))
            dv = dec_acq * (1.0 - alpha) * (VDD - vdc) / (1.0 - alpha * dec_idle * dec_acq) * 1e3
            out.append(dv / LSB_MV)
        return np.array(out)

    axC.loglog(rpds, err_rpd_nocap, "o-", color=C_RED, lw=2.0, label="No C_filt, 6 MHz (1.83 µs, 25 pF cable)")
    axC.loglog(rpds, err_rpd_nocap_3m, "s--", color=C_ORANGE, lw=1.7, label="No C_filt, 3 MHz (/16: 3.67 µs, 25 pF)")
    axC.loglog(rpd_grid / 1e3, ss_lsb(rpd_grid, 125e-6), "-", color=C_PURPLE, lw=2.0,
               label="100 nF multi-scan: 2000 Hz / OS=16 (8 kHz scan)")
    axC.loglog(rpd_grid / 1e3, ss_lsb(rpd_grid, 1.25e-3), "-", color=C_GREEN, lw=2.2,
               label="100 nF multi-scan: 200 Hz / OS=16 (default 800 Hz)")
    axC.loglog(rpds, err_rpd_100n, "^-", color=C_BLUE, lw=2.0,
               label="100 nF single-shot droop (1.83 µs)")
    # Overlay ngspice sim2b markers on the multi-scan curves
    axC.scatter([22, 47], [float(s2b["default_200Hz_OS16_g4"][8]), float(s2b["rpd47k_200Hz_OS16_g4"][8])],
                color=C_GREEN, edgecolor="white", s=48, zorder=6)
    axC.scatter([22, 100], [float(s2b["maxrate_2000Hz_OS16_g4"][8]), float(s2b["rpd100k_2000Hz_OS16_g4"][8])],
                color=C_PURPLE, edgecolor="white", s=48, zorder=6)

    axC.axvline(22, color="#444444", ls=":", lw=1.0)
    axC.text(22.9, 1300, "Rev-A\n22 kΩ", fontsize=7.8, color="#333333", fontweight="bold", va="top")
    axC.axhline(1.0, color="#222222", ls="--", lw=0.9)
    axC.set_xlim(9, 110)
    axC.set_ylim(0.25, 2500)
    axC.set_xticks([10, 22, 47, 100])
    axC.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    axC.set_xlabel(r"Fixed Pull-Down Resistor $R_{\mathrm{pd}}$ (kΩ, log scale)")
    axC.set_ylabel("Worst-Case Crosstalk / Settling Error (12-bit LSBs)")
    axC.set_title("(C) Divider Impedance Scaling: Single-Shot vs Steady-State Charge Pump")
    axC.grid(True, which="both", alpha=0.45)
    axC.legend(loc="lower right", fontsize=7.4, framealpha=0.93)

    # --- Panel D: Multi-Scan Charge-Pump Crosstalk over 0..20 ms (4 USB Frames) ---
    wf2b_specs = [
        ("sim2b_wf_maxrate_2000Hz_g4.dat",  f"2000 Hz, OS=16, group=4 (T_scan=125 µs, 100n): +{float(s2b['maxrate_2000Hz_OS16_g4'][8]):.1f} LSB", C_RED,    "-",  1.9),
        ("sim2b_wf_c10n_200Hz_g4.dat",      f"200 Hz, OS=16, group=4, C_filt=10 nF: +{float(s2b['c10n_200Hz_OS16_g4'][8]):.1f} LSB",             C_GOLD,   "-",  1.5),
        ("sim2b_wf_ungrouped_200Hz_g1.dat", f"200 Hz, OS=16, group=1 ungrouped (312.5 µs, 100n): +{float(s2b['ungrouped_200Hz_OS16_g1'][8]):.1f} LSB", C_ORANGE, "-", 1.8),
        ("sim2b_wf_default_200Hz_g4.dat",   f"200 Hz, OS=16, group=4 (Rev-A default, 1.25 ms): +{float(s2b['default_200Hz_OS16_g4'][8]):.1f} LSB",  C_BLUE,   "-",  2.4),
    ]
    v_dc_22k = VDD * R_PD_BOARD / (R_PD_BOARD + r_unp + r_cable)
    for fname, lab, col, ls, lw in wf2b_specs:
        d = load_wrdata(out_dir / fname)
        t_ms = d[:, 0] * 1e3
        err_lsb = (d[:, 1] - v_dc_22k) * 1e3 / LSB_MV
        axD.plot(t_ms, err_lsb, color=col, ls=ls, lw=lw, label=lab)

    # Mark 5.0 ms USB report intervals to contrast with 1.25 ms scan and 1.833 us t_acq
    for tf in (5, 10, 15, 20):
        axD.axvline(tf, color="#777777", ls=":", lw=0.9)
    axD.text(15.2, 19.6, "USB frame\n(5.0 ms @ 200 Hz)", fontsize=7.5, color="#444444", va="top")

    axD.set_xlim(0, 20)
    axD.set_ylim(0, 21.8)
    axD.set_xlabel("Time (ms) — 4 Default USB Frames (5 ms each)")
    axD.set_ylabel("Pin Crosstalk Offset ΔV (12-bit LSBs)")
    axD.set_title("(D) Multi-Scan Charge-Pump: 1.83 µs Acq vs 1.25 ms Scan vs 5 ms USB")
    axD.grid(True, alpha=0.45)
    axD.legend(loc="upper left", fontsize=7.5, framealpha=0.93)

    axDr = axD.twinx()
    axDr.set_ylim(0, axD.get_ylim()[1] * LSB_MV)
    axDr.set_ylabel("Pin Offset ΔV (mV)")

    plt.tight_layout(rect=[0, 0, 1, 0.955])
    fig.savefig(save_path, dpi=180)
    plt.close(fig)


# ==============================================================================
# Figure 3: RC Filter AC Noise Attenuation & Nonlinear Fast-Press Step Response
# ==============================================================================
def plot_fig3_filter(out_dir: Path, save_path: Path) -> None:
    s3a_rows = load_table(out_dir / "sim3a_ac_summary.dat")
    s3b_rows = load_table(out_dir / "sim3b_step_summary.dat")
    s3b = {r[0]: r for r in s3b_rows}

    fig, axes = plt.subplots(2, 2, figsize=(13.6, 9.0), dpi=180)
    (axA, axB), (axC, axD) = axes
    fig.suptitle(
        "CH32X035F7P6 FSR Front End — Analysis (c): RC Filter AC Noise Rejection & Asymmetric Fast-Press Step Response (ngspice)",
        fontsize=11.3, fontweight="bold", y=0.985,
    )

    cap_styles = [
        ("1f",   "No C_filt (32 pF parasitic)", C_RED,    ":",  1.6),
        ("10n",  "C_filt = 10 nF",              C_GOLD,   "--", 1.7),
        ("47n",  "C_filt = 47 nF",              C_SKY,    "-.", 1.7),
        ("100n", "C_filt = 100 nF (Rev-A board)", C_BLUE, "-",  2.6),
        ("220n", "C_filt = 220 nF",             C_GREEN,  "--", 1.7),
        ("470n", "C_filt = 470 nF",             C_PURPLE, ":",  1.7),
    ]

    # --- Panel A: AC Bode at High-R (Unpressed 10 MOhm, R_th = 21.95 kOhm) ---
    for ax in (axA, axB):
        ax.axvspan(100, 1000, color="#fff7e6", alpha=0.5, zorder=0)
        ax.axvspan(1000, 25_000, color="#fde8e8", alpha=0.45, zorder=0)
        ax.axvline(100, color="#888888", ls="--", lw=0.9)
        ax.axhline(-3.01, color="#555555", ls=":", lw=0.8)

    for cf, lab, col, ls, lw in cap_styles:
        d = load_wrdata(out_dir / f"sim3a_bode_r10meg_c{cf}.dat")
        axA.semilogx(d[:, 0], d[:, 1], color=col, ls=ls, lw=lw, label=lab)
    # Also show 100 kOhm light touch for 100 nF as thin dotted curve
    d_lgt = load_wrdata(out_dir / "sim3a_bode_r100k_c100n.dat")
    axA.semilogx(d_lgt[:, 0], d_lgt[:, 1], color=C_BLUE, ls=":", lw=1.3, alpha=0.8,
                 label="100 nF @ Light Touch 100 kΩ (fc=88 Hz)")

    axA.text(85, -34, "200 Hz Nyquist (100 Hz)", fontsize=7.3, color="#555555", rotation=90, va="bottom", ha="right")
    axA.text(5000, -5, "Servo PWM / EMI\n(1–25 kHz)", fontsize=7.7, color="#8a2a2a", ha="center", va="top")
    axA.annotate("Rev-A 100 nF:\nfc = 72.5 Hz\n−22.8 dB @ 1 kHz\n−42.8 dB @ 10 kHz",
                 xy=(72.5, -3.0), xytext=(2.2, -31),
                 fontsize=7.5, color=C_BLUE,
                 bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=C_BLUE, alpha=0.93),
                 arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=0.9))

    axA.set_xlim(1, 1e6)
    axA.set_ylim(-68, 4)
    axA.set_xlabel("Frequency (Hz, log scale)")
    axA.set_ylabel("Normalized Magnitude |H(jω)/H(0)| (dB)")
    axA.set_title("(A) AC Response at High-R Extreme (Unpressed 10 MΩ, $R_{\\mathrm{th}} = 22.0\\ \\mathrm{k\\Omega}$)")
    axA.grid(True, which="both", alpha=0.45)
    axA.legend(loc="lower left", fontsize=7.0, framealpha=0.94)

    # --- Panel B: AC Bode at Low-R (Firm Press 2 kOhm, R_th = 1.83 kOhm & Hardest 500 Ohm) ---
    for cf, lab, col, ls, lw in cap_styles:
        d = load_wrdata(out_dir / f"sim3a_bode_r2k_c{cf}.dat")
        axB.semilogx(d[:, 0], d[:, 1], color=col, ls=ls, lw=lw, label=lab)
    d_500 = load_wrdata(out_dir / "sim3a_bode_r500_c100n.dat")
    axB.semilogx(d_500[:, 0], d_500[:, 1], color=C_BLUE, ls=":", lw=1.5, alpha=0.85,
                 label="100 nF @ Hardest 500 Ω (fc=3.25 kHz)")

    axB.text(118, -36, "200 Hz Nyquist (100 Hz)", fontsize=7.3, color="#555555", rotation=90, va="bottom", ha="left")
    axB.text(5000, -56, "Servo PWM / EMI\n(1–25 kHz)", fontsize=7.7, color="#8a2a2a", ha="center", va="bottom",
             bbox=dict(boxstyle="round,pad=0.2", fc="#fff4f4", ec="#e2b4b4", alpha=0.9))
    axB.annotate("Rev-A 100 nF @ 2 kΩ:\nfc shifts 12× → 868 Hz!\n−3.7 dB @ 1 kHz\n−21.3 dB @ 10 kHz\n(21.5 dB less rejection\nthan when unpressed)",
                 xy=(868, -3.0), xytext=(2.0, -37),
                 fontsize=7.3, color=C_BLUE,
                 bbox=dict(boxstyle="round,pad=0.28", fc="white", ec=C_BLUE, alpha=0.94),
                 arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=0.9))

    axB.set_xlim(1, 1e6)
    axB.set_ylim(-68, 4)
    axB.set_xlabel("Frequency (Hz, log scale)")
    axB.set_ylabel("Normalized Magnitude |H(jω)/H(0)| (dB)")
    axB.set_title("(B) AC Response at Low-R Extreme (Firm 2 kΩ, $R_{\\mathrm{th}} = 1.83\\ \\mathrm{k\\Omega}$)")
    axB.grid(True, which="both", alpha=0.45)
    axB.legend(loc="lower left", fontsize=7.0, framealpha=0.94)

    # --- Panel C: Nonlinear Firm-Press & Release Step Response (10M -> 2k -> 10M) ---
    for cf, lab, col, ls, lw in cap_styles:
        d = load_wrdata(out_dir / f"sim3b_step_c{cf}.dat")
        t_ms = d[:, 0] * 1e3
        tr = float(s3b[cf][1])
        tf = float(s3b[cf][2])
        lbl_s = f"{lab} (tr={tr:.2f} ms, tf={tf:.2f} ms)" if cf != "1f" else f"{lab} (instant)"
        axC.plot(t_ms, d[:, 1], color=col, ls=ls, lw=lw, label=lbl_s)

    axC.annotate("Fast PRESS rise\n(R_th = 1.83 kΩ)\n100 nF: t_r = 0.40 ms",
                 xy=(5.4, 2.7), xytext=(7.8, 1.90),
                 fontsize=7.6, color=C_BLUE, fontweight="bold",
                 bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=C_BLUE, alpha=0.94),
                 arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=0.9))
    axC.annotate("12× Slower RELEASE fall\n(berry detachment, R_th = 22 kΩ)\n100 nF: t_f = 4.82 ms (~1 frame @ 200 Hz)\n470 nF: t_f = 22.7 ms (too sluggish!)",
                 xy=(29.8, 0.35), xytext=(32.8, 1.25),
                 fontsize=7.4, color="#8a2a2a",
                 bbox=dict(boxstyle="round,pad=0.28", fc="white", ec="#cc6666", alpha=0.94),
                 arrowprops=dict(arrowstyle="->", color="#8a2a2a", lw=0.9))

    # Draw a 5 ms frame-period bar cleanly in open space above plateau
    axC.annotate("", xy=(17, 3.16), xytext=(12, 3.16),
                 arrowprops=dict(arrowstyle="<->", color="#333333", lw=1.2))
    axC.text(14.5, 3.22, "5 ms (1 frame @ 200 Hz)", ha="center", va="bottom", fontsize=7.5, color="#333333")

    axC.set_xlim(2, 55)
    axC.set_ylim(-0.1, 3.55)
    axC.set_xlabel("Time (ms) — Step Press @ 5 ms, Abrupt Release @ 25 ms")
    axC.set_ylabel(r"ADC Pin Voltage $V_{\mathrm{ADC}}$ (V)")
    axC.set_title("(C) Firm-Press & Detachment Step Response (10 MΩ → 2 kΩ → 10 MΩ)")
    axC.grid(True, alpha=0.45)
    axC.legend(loc="upper right", fontsize=7.0, framealpha=0.93)

    # --- Panel D: Light-Touch Step Response (10M -> 50k -> 10M) ---
    for cf, lab, col, ls, lw in cap_styles:
        d = load_wrdata(out_dir / f"sim3b_step_c{cf}.dat")
        t_ms = d[:, 0] * 1e3
        tr = float(s3b[cf][3])
        tf = float(s3b[cf][4])
        lbl_s = f"{lab} (tr={tr:.2f} ms, tf={tf:.2f} ms)" if cf != "1f" else f"{lab} (instant)"
        axD.plot(t_ms, d[:, 2], color=col, ls=ls, lw=lw, label=lbl_s)

    axD.annotate("Light touch (~40 g, 50 kΩ):\nR_th = 15.3 kΩ → slower rise\n100 nF: t_r = 3.36 ms, t_f = 4.83 ms\n(both < 5 ms frame @ 200 Hz)",
                 xy=(8.4, 0.90), xytext=(11.5, 0.35),
                 fontsize=7.6, color=C_BLUE,
                 bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=C_BLUE, alpha=0.93),
                 arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=0.9))

    axD.set_xlim(2, 55)
    axD.set_ylim(-0.04, 1.25)
    axD.set_xlabel("Time (ms) — Light Contact @ 5 ms, Release @ 25 ms")
    axD.set_ylabel(r"ADC Pin Voltage $V_{\mathrm{ADC}}$ (V)")
    axD.set_title("(D) Light-Touch Step Response (10 MΩ → 50 kΩ → 10 MΩ, $R_{\\mathrm{th}} = 15.3\\ \\mathrm{k\\Omega}$)")
    axD.grid(True, alpha=0.45)
    axD.legend(loc="upper right", fontsize=7.0, framealpha=0.93)

    plt.tight_layout(rect=[0, 0, 1, 0.955])
    fig.savefig(save_path, dpi=180)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim-dir", default=".", help="Directory containing out/ ngspice data")
    ap.add_argument("--brain-dir", default="", help="Optional extra directory to copy rendered PNGs into")
    args = ap.parse_args()

    sim_dir = Path(args.sim_dir).resolve()
    out_dir = sim_dir / "out"
    params = load_params_inc(sim_dir / "params.inc")
    run_crosschecks(out_dir, params)

    figs = [
        ("fig1_dc_sweep.png", lambda od, dst: plot_fig1_dc(od, dst)),
        ("fig2_transient_settling.png", lambda od, dst: plot_fig2_transient(od, dst, params)),
        ("fig3_filter_ac_step.png", lambda od, dst: plot_fig3_filter(od, dst)),
    ]
    for fname, fn in figs:
        dst = sim_dir / fname
        fn(out_dir, dst)
        print(f"Rendered {dst}")
        if args.brain_dir:
            bdir = Path(args.brain_dir).resolve()
            bdir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, bdir / fname)
            print(f"Copied   {bdir / fname}")


if __name__ == "__main__":
    main()
