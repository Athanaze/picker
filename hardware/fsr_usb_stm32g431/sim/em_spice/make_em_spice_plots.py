#!/usr/bin/env python3
"""Generate the 3 crisp publication-grade engineering plots for Rev-B EM + SPICE + DSP Co-Simulation.

Saves every figure into this simulation directory (`sim/em_spice/`):
  1. em_validation_and_pcb_fields.png
  2. em_cable_antenna_and_emi.png
  3. revb_spice_fsr_and_mic_cosim.png
"""
import os, json, math
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.patches import Rectangle

WORKDIR = str(Path(__file__).resolve().parent)

plt.rcParams.update({
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "legend.fontsize": 8.8,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "figure.facecolor": "white",
    "axes.facecolor": "#fafafa",
    "axes.grid": True,
    "grid.alpha": 0.35,
    "grid.linestyle": "--",
})


def save_both(fig, filename):
    p1 = os.path.join(WORKDIR, filename)
    fig.savefig(p1, dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {filename} -> {p1}")


def make_plot_1_validation_and_pcb_fields(b12, ema, fmaps):
    fig, axes = plt.subplots(2, 2, figsize=(16.5, 11.5))
    fig.suptitle(
        "Rev-B STM32G431 PCB — 3D Yee FDTD Solver Validation, B.Cu Return-Current Maps & Slotted-Ground Ablation",
        fontsize=13.5, fontweight="bold", y=0.995
    )

    # ---- Panel A: Benchmark 1 & 2 Analytical Validation ----
    ax = axes[0, 0]
    b2 = b12["bench1b_2_coupled"]
    b1a = b12["bench1a_50ohm"]
    conv = ema["mesh_convergence"]
    f_ghz = np.array(b2["freqs_ghz"])
    ax.plot(f_ghz, b2["S31_sim_db"], color="#1f77b4", lw=2.2, label="NEXT |S31| (CUDA 3D FDTD)")
    ax.plot(f_ghz, b2["S31_an_db"],  color="#0b3c5d", lw=1.8, ls="--", label="NEXT |S31| (Exact 4-Port Modal)")
    ax.plot(f_ghz, b2["S41_sim_db"], color="#d62728", lw=2.2, label="FEXT |S41| (CUDA 3D FDTD)")
    ax.plot(f_ghz, b2["S41_an_db"],  color="#7f0000", lw=1.8, ls="--", label="FEXT |S41| (Exact 4-Port Modal)")
    ax.set_xlim(0.05, 2.5)
    ax.set_ylim(-55, -5)
    ax.set_xlabel("Frequency (GHz)")
    ax.set_ylabel("Coupling Magnitude (dB)")
    ax.set_title("A. Mandatory 3D FDTD Solver Validation vs Closed-Form Theory")
    ax.legend(loc="lower right", framealpha=0.93)

    box_txt = (
        f"Benchmark 1a (50 Ω FR-4, HJ-1980):\n"
        f"  Z0 = {b1a['Z0_sim']:.2f} vs {b1a['Z0_ref']:.2f} Ω ({b1a['err_Z0_pct']:+.2f}%)\n"
        f"  ε_eff = {b1a['eps_sim']:.3f} vs {b1a['eps_ref']:.3f} ({b1a['err_eps_pct']:+.2f}%)\n"
        f"Benchmark 1b (90 Ω Diff, KJ-1984):\n"
        f"  Z_diff = {b2['Zdiff_sim']:.2f} vs {b2['Zdiff_ref']:.2f} Ω ({b2['err_Zdiff_pct']:+.2f}%)\n"
        f"Benchmark 2 (NEXT / FEXT):\n"
        f"  |S31| pk: {b2['err_s31_pk_pct']:+.2f}% | |S41| @1.5G: {b2['err_s41_1p5_pct']:+.2f}%\n"
        f"Benchmark 3 (Rev-B 2× Mesh Conv.):\n"
        f"  Z_diff: {conv['Z_diff_coarse']:.1f}→{conv['Z_diff_fine']:.1f} Ω ({conv['Z_diff_diff_pct']:+.1f}%)\n"
        f"  F4_IN: {conv['victims']['F4_IN']['diff_pk_pct']:+.1f}% | MIC_IN: {conv['victims']['MIC_IN']['diff_pk_pct']:+.1f}%"
    )
    ax.text(0.025, 0.04, box_txt, transform=ax.transAxes, fontsize=8.0, family="monospace",
            va="bottom", ha="left", bbox=dict(boxstyle="round,pad=0.35", fc="white", ec="#444", alpha=0.92))

    # ---- Helper for B.Cu surface current maps ----
    xs = fmaps["xs_mm"]
    ys = fmaps["ys_mm"]
    Js_unb = fmaps["Js_unb"].T  # shape (Ny, Nx) for imshow
    Js_slt = fmaps["Js_slt"].T
    fcu = fmaps["net_fcu"].T
    vmax = max(float(np.percentile(Js_unb, 99.8)), float(np.percentile(Js_slt, 99.8)), 1.0)
    vmin = max(vmax * 1e-3, 1e-3)

    def plot_js_map(ax, Js, title, show_slot=False):
        im = ax.imshow(
            np.clip(Js, vmin, vmax), origin="lower",
            extent=[xs[0], xs[-1], ys[0], ys[-1]],
            norm=LogNorm(vmin=vmin, vmax=vmax),
            cmap="inferno", aspect="equal"
        )
        # Overlay subtle F.Cu signal copper outline (net_id > 1)
        sig_mask = (fcu > 1).astype(float)
        ax.contour(xs, ys, sig_mask, levels=[0.5], colors=["#00e5ff"], linewidths=0.55, alpha=0.65)
        # Board outline
        ax.add_patch(Rectangle((0, 0), 28.0, 34.0, fill=False, ec="white", lw=1.4))
        # Component location labels
        for txt, xy in [("J5\nUSB-C", (14.0, 4.2)), ("D1", (14.5, 10.1)), ("U1 STM32", (14.0, 22.4)),
                        ("U3 IMU", (10.0, 31.1)), ("MK1", (2.8, 17.0)), ("F1_IN", (11.2, 16.5)), ("F4_IN", (18.8, 16.5))]:
            ax.text(xy[0], xy[1], txt, color="white", fontsize=7.6, fontweight="bold", ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.15", fc="black", ec="none", alpha=0.55))
        if show_slot:
            sr = ema["usb_slotted"]["slot_rect_mm"]
            ax.add_patch(Rectangle((sr[0], sr[2]), sr[1]-sr[0], sr[3]-sr[2],
                                   fill=False, ec="#39ff14", lw=2.0, ls="--"))
            ax.text(0.5*(sr[0]+sr[1]), sr[3]+0.8, "Rev-A Counterfactual B.Cu Slot Cut",
                    color="#39ff14", fontsize=8.3, fontweight="bold", ha="center",
                    bbox=dict(boxstyle="round,pad=0.15", fc="black", ec="#39ff14", alpha=0.75))
        ax.set_xlim(-0.3, 28.3)
        ax.set_ylim(-0.3, 34.3)
        ax.set_xlabel("Board X (mm)")
        ax.set_ylabel("Board Y (mm)")
        ax.set_title(title)
        cb = plt.colorbar(im, ax=ax, fraction=0.042, pad=0.02)
        cb.set_label("Peak B.Cu |J_s| (A/m)")

    # ---- Panel B: Actual Rev-B Unbroken B.Cu GND ----
    plot_js_map(
        axes[0, 1], Js_unb,
        f"B. Actual Rev-B (Unbroken B.Cu GND, Z_diff={ema['usb_unbroken']['Z_diff_ohm']:.1f} Ω)\nTightly Confined Return Current Under USB D+/D−",
        show_slot=False
    )

    # ---- Panel C: Counterfactual Slotted B.Cu GND ----
    abl = ema["ablation"]
    plot_js_map(
        axes[1, 0], Js_slt,
        f"C. Counterfactual Ablation (Slotted B.Cu Cut)\nSlot-Edge Crowding {abl['Js_edge_crowd_dB']:+.1f} dB, DM→CM {abl['dm2cm_penalty_dB']:+.1f} dB",
        show_slot=True
    )

    # ---- Panel D: On-Board Coupling Transfer Functions & Peak Coupled Voltage ----
    ax = axes[1, 1]
    tc = ema["tf_curves"]
    fm = np.array(tc["freqs_mhz"])
    ax.plot(fm, tc["usb_unb_F4_IN_dB"],  color="#1f77b4", lw=2.0, label="USB Unbroken → F4_IN (1.57 mm)")
    ax.plot(fm, tc["usb_slt_F4_IN_dB"],  color="#1f77b4", lw=2.2, ls="--", label=f"USB Slotted → F4_IN ({abl['deltas']['F4_IN']['delta_50ohm_dB']:+.1f} dB WORSE!)")
    ax.plot(fm, tc["usb_unb_MIC_IN_dB"], color="#2ca02c", lw=1.8, label="USB Unbroken → MIC_IN (4.44 mm)")
    ax.plot(fm, tc["spi_sck_F2_IN_dB"],  color="#d62728", lw=2.2, label="SPI1_SCK → F2_IN (0.00 mm B.Cu crossing!)")
    ax.plot(fm, tc["spi_mosi_MIC_IN_dB"],color="#ff7f0e", lw=2.0, label="SPI1_MOSI → MIC_IN (1.34 mm)")
    ax.plot(fm, tc["spi_mosi_MIC_BIAS_dB"], color="#9467bd", lw=1.8, ls="-.", label="SPI1_MOSI → MIC_BIAS (0.34 mm)")

    ax.set_xscale("log")
    ax.set_xlim(10, 1000)
    ax.set_ylim(-100, -10)
    ax.set_xlabel("Frequency (MHz)")
    ax.set_ylabel("3D FDTD Coupling |H_50(f)| (dB)")
    ax.set_title("D. Rev-B On-Board Coupling Spectra (USB 2.0 FS & SPI1 10 MHz)")
    ax.legend(loc="lower right", fontsize=8.0, framealpha=0.93)

    # Peak Rev-B loaded mV callout box
    u_v = ema["usb_unbroken"]["victims"]
    s_sck = ema["spi1"]["SPI1_SCK"]
    s_mos = ema["spi1"]["SPI1_MOSI"]
    pk_txt = (
        "Rev-B Loaded Peak Coupled Voltage:\n"
        f"  USB (4ns+10% skew) → F4_IN : {u_v['F4_IN']['pk_tot_mV']:.3f} mV (slot: {ema['usb_slotted']['victims']['F4_IN']['pk_tot_mV']:.3f} mV, {abl['deltas']['F4_IN']['delta_loaded_dB']:+.1f} dB)\n"
        f"  USB (4ns+10% skew) → F1_IN : {u_v['F1_IN']['pk_tot_mV']:.3f} mV | MIC_IN: {u_v['MIC_IN']['pk_tot_mV']:.3f} mV\n"
        f"  SPI1_SCK  (2ns)    → F2_IN : {s_sck['F2_IN']['pk_loaded_mV']:.3f} mV (50Ω: {s_sck['F2_IN']['pk_50ohm_mV']:.2f} mV)\n"
        f"  SPI1_MOSI (2ns)    → MIC_IN: {s_mos['MIC_IN']['pk_loaded_mV']:.3f} mV (50Ω: {s_mos['MIC_IN']['pk_50ohm_mV']:.2f} mV)"
    )
    ax.text(0.02, 0.97, pk_txt, transform=ax.transAxes, fontsize=7.8, family="monospace",
            va="top", ha="left", bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#555", alpha=0.93))

    plt.tight_layout(rect=[0, 0, 1, 0.97])
    save_both(fig, "em_validation_and_pcb_fields.png")


def make_plot_2_cable_antenna_and_emi(emb, spice):
    fig, axes = plt.subplots(2, 2, figsize=(16.5, 11.0))
    fig.suptitle(
        "Rev-B System-Level 3D Cable/Antenna Radiated EMI (FCC/CISPR) & Adjacent SCS0009 Servo Harness Pickup",
        fontsize=13.5, fontweight="bold", y=0.995
    )

    ant = emb["usb_cable_antenna"]
    fm = np.array(ant["freqs_mhz"])
    cs = ant["cases"]
    sm = ant["summary"]

    # ---- Panel A: Radiated E-field @ 3 m vs FCC Part 15 Class B & CISPR 32 ----
    ax = axes[0, 0]
    ax.plot(fm, cs["unshielded"]["E_3m_dBuVm"],       color="#d62728", lw=2.1, ls="-.",
            label=f"Unshielded USB-C (min margin {sm['unshielded']['min_fcc_margin_dB']:+.1f} dB — FAIL)")
    ax.plot(fm, cs["slotted_shielded"]["E_3m_dBuVm"], color="#ff7f0e", lw=2.0, ls="--",
            label=f"Rev-A Slotted GND + Shielded (margin {sm['slotted_shielded']['min_fcc_margin_dB']:+.1f} dB)")
    ax.plot(fm, cs["revb_shielded"]["E_3m_dBuVm"],    color="#1f77b4", lw=2.3,
            label=f"Rev-B Unbroken GND + Shielded (margin {sm['revb_shielded']['min_fcc_margin_dB']:+.1f} dB — PASS)")
    ax.plot(fm, cs["revb_ferrite"]["E_3m_dBuVm"],     color="#2ca02c", lw=2.0,
            label=f"Rev-B Shielded + Snap-On Ferrite (margin {sm['revb_ferrite']['min_fcc_margin_dB']:+.1f} dB)")
    ax.step(fm, ant["fcc_limit_dBuVm"],   where="mid", color="black",   lw=2.4, label="FCC Part 15 Class B Limit @ 3 m")
    ax.step(fm, ant["cispr32_limit_dBuVm"], where="mid", color="#555555", lw=1.6, ls=":", label="CISPR 32 Class B Limit @ 3 m")
    ax.set_xlim(30, 500)
    ax.set_ylim(0, 72)
    ax.set_xlabel("Frequency (MHz)")
    ax.set_ylabel("Radiated E-Field @ 3 m (dBµV/m, incl. GND scan)")
    ax.set_title("A. 1.5 m USB-C Cable Radiated Emissions vs FCC / CISPR Limits (3D MoM)")
    ax.legend(loc="lower right", fontsize=8.1, framealpha=0.93)

    dv = ant["dipole_validation"]
    ax.text(0.02, 0.97,
            f"3D Thin-Wire MoM Validation (Resonant λ/2 Dipole):\n"
            f"  Z_in = {dv['Z_in_real']:.2f}{dv['Z_in_imag']:+.2f}j Ω vs 71.8 Ω (err {dv['err_R_pct']:+.2f}%)\n"
            f"  Poynting P_rad vs P_in conservation: {dv['err_P_pct']:+.3f}%",
            transform=ax.transAxes, fontsize=7.9, family="monospace", va="top",
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#444", alpha=0.92))

    # ---- Panel B: Common-Mode Current I_CM (uA) ----
    ax = axes[0, 1]
    ax.semilogy(fm, cs["unshielded"]["I_cm_max_uA"],       color="#d62728", lw=2.0, ls="-.", label=f"Unshielded (pk {sm['unshielded']['peak_I_cm_uA']:.0f} µA)")
    ax.semilogy(fm, cs["slotted_shielded"]["I_cm_max_uA"], color="#ff7f0e", lw=2.0, ls="--", label=f"Rev-A Slotted + Shielded (pk {sm['slotted_shielded']['peak_I_cm_uA']:.1f} µA)")
    ax.semilogy(fm, cs["revb_shielded"]["I_cm_max_uA"],    color="#1f77b4", lw=2.3, label=f"Rev-B Unbroken + Shielded (pk {sm['revb_shielded']['peak_I_cm_uA']:.1f} µA)")
    ax.semilogy(fm, cs["revb_ferrite"]["I_cm_max_uA"],     color="#2ca02c", lw=2.0, label=f"Rev-B Shielded + Ferrite (pk {sm['revb_ferrite']['peak_I_cm_uA']:.1f} µA)")
    ax.axhline(5.0, color="#666", ls=":", lw=1.3, label="~5 µA Rule-of-Thumb FCC Class B CM Current")
    ax.set_xlim(30, 500)
    ax.set_ylim(0.1, 1e4)
    ax.set_xlabel("Frequency (MHz)")
    ax.set_ylabel("Peak Common-Mode Cable Current I_CM (µA)")
    ax.set_title("B. 1.5 m USB-C Standing-Wave Common-Mode Current Distribution")
    ax.legend(loc="upper right", fontsize=8.2, framealpha=0.93)

    # ---- Panel C: 4x FSR Finger Harness Untwisted vs Twisted (3D PEEC/MoM) ----
    ax = axes[1, 0]
    h5 = emb["fsr_servo_harness"]["D_5mm"]
    h15 = emb["fsr_servo_harness"]["D_15mm"]
    fnames = ["F1_Thumb", "F2_Index", "F3_Middle", "F4_Ring"]
    labels = ["F1 Thumb\n(205 mm)", "F2 Index\n(240 mm)", "F3 Middle\n(260 mm)", "F4 Ring\n(280 mm)"]
    x = np.arange(len(fnames))
    w = 0.20

    v_u5  = [h5[f]["untwisted"]["V_oc_tot_mV"] for f in fnames]
    v_t5  = [h5[f]["twisted"]["V_oc_tot_mV"]   for f in fnames]
    v_u15 = [h15[f]["untwisted"]["V_oc_tot_mV"] for f in fnames]
    v_t15 = [h15[f]["twisted"]["V_oc_tot_mV"]   for f in fnames]

    b1 = ax.bar(x - 1.5*w, v_u5,  w, color="#d62728", alpha=0.88, label="Untwisted 5mm loop (D=5mm)")
    b2 = ax.bar(x - 0.5*w, v_t5,  w, color="#1f77b4", alpha=0.90, label="Twisted 1 turn/cm (D=5mm)")
    b3 = ax.bar(x + 0.5*w, v_u15, w, color="#ff7f0e", alpha=0.85, label="Untwisted 5mm loop (D=15mm)")
    b4 = ax.bar(x + 1.5*w, v_t15, w, color="#2ca02c", alpha=0.90, label="Twisted 1 turn/cm (D=15mm)")
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Unfiltered Induced Servo EMI V_pp (mV, log)")
    ax.set_ylim(1.0, max(v_u5) * 4.0)
    ax.set_title("C. 4× 28 AWG FSR Harness: Untwisted vs Twisted Pickup (3D Neumann PEEC)")
    ax.legend(loc="upper left", fontsize=8.0, ncol=2, framealpha=0.93)

    for i, f in enumerate(fnames):
        red_m = h5[f]["M_reduction_dB"]
        ax.text(x[i] - w, v_u5[i] * 1.18, f"M: -{red_m:.0f} dB", ha="center", va="bottom",
                fontsize=7.8, fontweight="bold", color="#0b3c5d")

    # ---- Panel D: Time-Domain Coupled EMI Waveforms at F4_IN (ngspice-47, 1 ns step!) ----
    ax = axes[1, 1]
    fe = spice["fsr_emi"]
    t_us = np.array(fe["t_us"])
    ax.plot(t_us, fe["err_untw_nocap_mV"], color="#d62728", lw=1.1, alpha=0.82,
            label=f"Untwisted, NO 100nF ({fe['untwisted_nocap']['pp_mV']:.1f} mV_pp | {fe['untwisted_nocap']['rms_lsb']:.2f} LSB)")
    ax.plot(t_us, fe["err_twst_nocap_mV"], color="#ff7f0e", lw=1.3, alpha=0.88,
            label=f"Twisted 1t/cm, NO 100nF ({fe['twisted_nocap']['pp_mV']:.2f} mV_pp | {fe['twisted_nocap']['rms_lsb']:.2f} LSB)")
    ax.plot(t_us, fe["err_untw_revb_cable_mV"], color="#9467bd", lw=1.3, alpha=0.90,
            label=f"Untwisted + Rev-B 100nF ({fe['untwisted_revb_cable']['pp_mV']:.2f} mV_pp | {fe['untwisted_revb_cable']['rms_lsb']:.2f} LSB)")
    ax.plot(t_us, fe["err_twst_revb_cable_mV"], color="#2ca02c", lw=1.5,
            label=f"Twisted + Rev-B 100nF ({fe['twisted_revb_cable']['pp_mV']:.2f} mV_pp | {fe['twisted_revb_cable']['rms_lsb']:.3f} LSB!)")
    ax.set_xlim(t_us[0], t_us[-1])
    ym_main = max(130.0, float(np.max(np.abs(fe["err_untw_nocap_mV"]))) * 1.25)
    ax.set_ylim(-ym_main, ym_main)
    ax.set_xlabel("Time (µs, 1 ns step) — 16 kHz PWM Edges + 8 MHz Brush Arc @ 25 µs")
    ax.set_ylabel("Induced Cable EMI Error at F4_IN (mV)")
    ax.set_title("D. ngspice-47 Apples-to-Apples Cable EMI at F4_IN (Ring 280 mm, D=5 mm)")
    ax.legend(loc="upper right", fontsize=7.6, framealpha=0.94)

    # Clean inset zoom on Rev-B 100nF filtered Untwisted vs Twisted curves!
    axins = ax.inset_axes([0.48, 0.07, 0.49, 0.33])
    axins.plot(t_us, fe["err_untw_revb_cable_mV"], color="#9467bd", lw=1.1, alpha=0.85, label="Untw+100nF")
    axins.plot(t_us, fe["err_twst_revb_cable_mV"], color="#2ca02c", lw=1.4, label="Twst+100nF")
    axins.axhline(0.806, color="#444", ls=":", lw=1.0)
    axins.axhline(-0.806, color="#444", ls=":", lw=1.0)
    axins.set_xlim(22, 36)
    ym_in = max(1.5, float(np.max(np.abs(fe["err_untw_revb_cable_mV"]))) * 1.25)
    axins.set_ylim(-ym_in, ym_in)
    axins.set_title("Zoom @ 8 MHz Arc: Untw vs Twst +100nF (±1 LSB)", fontsize=7.3,
                    pad=2.5, bbox=dict(fc="white", ec="none", alpha=0.9, pad=0.8))
    axins.tick_params(labelsize=7.2)

    plt.tight_layout(rect=[0, 0, 1, 0.97])
    save_both(fig, "em_cable_antenna_and_emi.png")


def make_plot_3_spice_fsr_and_mic_cosim(spice, dsp):
    fig, axes = plt.subplots(2, 2, figsize=(16.5, 11.2))
    fig.suptitle(
        "Rev-B Full ngspice-47 & Python DSP Co-Simulation — 4× FSR400B ADC1 & ZTS6216 → OPAMP3 → ADC2 Audio Chain",
        fontsize=13.5, fontweight="bold", y=0.995
    )

    # ---- Panel A: FSR400B DC Sweep, 220R <0.99% Shift & Mode A/B Shorts ----
    ax = axes[0, 0]
    dc = spice["fsr_dc_faults"]
    r_k = np.array(dc["r_fsr_ohm"]) / 1e3
    raw12 = np.array(dc["raw12"])
    raw_id = 4095.0 * np.array(dc["v_ideal"]) / 3.30
    shift = np.array(dc["shift_pct"])

    ax.semilogx(r_k, raw12, color="#1f77b4", lw=2.4, label="Rev-B (220 Ω + 22 kΩ) 12-bit ADC1")
    ax.semilogx(r_k, raw_id, color="#555555", lw=1.5, ls="--", label="Ideal (0 Ω + 22 kΩ) Reference")
    ax.axhline(4000, color="#d62728", ls=":", lw=1.6, label="FAULT_FSR_SHORT Threshold (>4000)")
    ax.axhline(2, color="#9467bd", ls=":", lw=1.4, label="FAULT_FSR_OPEN Threshold (≤2)")
    ax.set_xlim(1e-4, 1e4)
    ax.set_ylim(-100, 4350)
    ax.set_xlabel("FSR400B Resistance R_FSR (kΩ)")
    ax.set_ylabel("ADC1 12-bit Count (0–4095)")
    ax.set_title("A. 4× FSR400B DC Transfer, 220 Ω Shift (<1%) & Tier-4 Shorts")

    ax2 = ax.twinx()
    ax2.semilogx(r_k, shift, color="#ff7f0e", lw=1.8, ls="-.", label="220 Ω Divider Shift (%)")
    ax2.set_ylabel("Divider Error from 220 Ω (% FS)", color="#d95f02")
    ax2.set_ylim(0, 1.45)
    ax2.grid(False)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="center left", fontsize=7.9, framealpha=0.92)

    fault_txt = (
        f"Max 220 Ω shift: {dc['max_shift_pct']:.3f}% (<1% PASS)\n"
        f"Mode A (V33↔IN short): {dc['modeA_raw12']:.0f}/4095, I={dc['modeA_I_mA']:.2f} mA\n"
        f"Mode B (V33↔GND short): I={dc['modeB_I_mA']:.2f} mA ({dc['modeB_P_mW']:.1f} mW<100 mW)\n"
        f"Adj. Finger Crosstalk: {dc['healthy_f2_xtalk_lsb']:.4f} LSB (ratiometric)"
    )
    ax.text(0.02, 0.03, fault_txt, transform=ax.transAxes, fontsize=7.9, family="monospace",
            va="bottom", bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#444", alpha=0.92))

    # ---- Panel B: ADC1 Mux Settling (C_ADC=5pF) & Total EMI LSB Error ----
    ax = axes[0, 1]
    mux = spice["fsr_adc_mux"]
    fd = dsp["fsr_dsp"]
    smps = [s["smp_cyc"] for s in mux["settling"]]
    ef4  = [max(s["f4_err_lsb"], 1e-3) for s in mux["settling"]]
    ef1  = [max(s["f1_err_lsb"], 1e-3) for s in mux["settling"]]

    ax.semilogy(smps, ef4, "o-", color="#d62728", lw=2.2, ms=7, label="Mux Settling Err: 3.2V→0V (F4 open)")
    ax.semilogy(smps, ef1, "s-", color="#1f77b4", lw=2.2, ms=7, label="Mux Settling Err: 0V→1.65V (F1 mid)")
    ax.axhline(0.5, color="#2ca02c", ls="--", lw=1.6, label="0.5 LSB Precision Target")
    ax.set_xlabel("STM32G431 ADC1 Sampling Time SMP (ADC Cycles @ 42.5 MHz)")
    ax.set_ylabel("Residual Settling Error (12-bit LSBs, log)")
    ax.set_xlim(0, 52)
    ax.set_ylim(2e-2, 4e2)
    ax.set_title("B. ADC1 Mux Settling (C_ADC=5 pF, R_ADC=1.2 kΩ) & EMI Count Error")
    ax.legend(loc="lower right", fontsize=8.0, framealpha=0.93)

    # Clean inset bar chart placed strictly in open upper region (5 apples-to-apples bars!)
    axins = ax.inset_axes([0.11, 0.44, 0.85, 0.48])
    cats = ["Untw.\nNo Cap", "Twisted\nNo Cap", "Untw.\n+100nF", "Twisted\n+100nF", "Twst+100n\n+PCB 2ns"]
    keys = ["untwisted_nocap", "twisted_nocap", "untwisted_revb_cable", "twisted_revb_cable", "twisted_revb_fullpcb"]
    rms_vals = [fd[k]["rms_osr4_lsb"] for k in keys]
    pk_vals  = [fd[k]["peak_osr4_lsb"] for k in keys]
    xx = np.arange(len(keys))
    axins.bar(xx - 0.18, rms_vals, 0.34, color="#1f77b4", label="4×-OSR RMS LSB")
    axins.bar(xx + 0.18, pk_vals,  0.34, color="#ff7f0e", label="4×-OSR Peak LSB")
    axins.set_yscale("log")
    axins.set_xticks(xx); axins.set_xticklabels(cats, fontsize=7.0)
    axins.set_ylabel("LSB Error", fontsize=7.6)
    axins.set_ylim(0.1, max(pk_vals)*4.2)
    axins.set_title("Apples-to-Apples DSP FSR EMI + Quant. Error (12-bit LSBs)", fontsize=8.0, fontweight="bold")
    axins.legend(fontsize=7.0, loc="upper right")
    for i, (rv, pv) in enumerate(zip(rms_vals, pk_vals)):
        axins.text(i - 0.18, rv*1.15, f"{rv:.2f}", ha="center", va="bottom", fontsize=6.8, fontweight="bold")
        axins.text(i + 0.18, pv*1.15, f"{pv:.1f}", ha="center", va="bottom", fontsize=6.8)

    # ---- Panel C: ZTS6216 -> OPAMP3 AC Gain, Anti-Aliasing Fix & PSRR ----
    ax = axes[1, 0]
    mc = spice["mic_ac_psrr_noise"]
    cv = mc["curves"]
    fac = np.array(cv["f_ac_hz"])
    ax.semilogx(fac, cv["g15_dB"], color="#1f77b4", lw=1.9, label=f"OPAMP3 -15× As-Is (f_LP={mc['ac_corners']['m15']['f_lp_khz']:.0f} kHz)")
    ax.semilogx(fac, cv["g31_dB"], color="#d62728", lw=2.3, label=f"OPAMP3 -31× As-Is (f_LP={mc['ac_corners']['m31']['f_lp_khz']:.0f} kHz — ALIAS RISK!)")
    ax.semilogx(fac, cv["g63_dB"], color="#9467bd", lw=1.9, label=f"OPAMP3 -63× As-Is (f_LP={mc['ac_corners']['m63']['f_lp_khz']:.0f} kHz)")
    ax.semilogx(fac, cv["gaa_dB"], color="#2ca02c", lw=2.5, ls="--",
                label=f"RECOMMENDED: -31× + 1k/10nF RC_AA (f_LP={mc['ac_corners']['m31_aa']['f_lp_khz']:.1f} kHz)")
    ax.axvline(16e3, color="black", ls=":", lw=1.6, label="ADC2 Nyquist (16 kHz @ 32 kSPS)")
    ax.axvspan(16e3, 1e6, color="#ffcccc", alpha=0.22, label="Ultrasonic / RF Aliasing Zone")
    ax.set_xlim(5, 5e6)
    ax.set_ylim(-25, 52)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Closed-Loop Voltage Gain (dB)")
    ax.set_title("C. ZTS6216 → C19 → OPAMP3 Transfer Function & Anti-Aliasing Check")
    ax.legend(loc="lower left", fontsize=7.6, framealpha=0.93)

    # PSRR callout box (sits cleanly above -63x curve!)
    ps = mc["psrr_m31_dB"]
    ns = mc["noise"]
    mic_txt = (
        f"f_HP = {mc['ac_corners']['m31']['f_hp_hz']:.1f} Hz (15.9 Hz nom. / 0.85µF derated)\n"
        f"Input-Ref PSRR (@-31×): {ps['1kHz']:.0f} dB @1kHz, {ps['10kHz']:.0f} dB @10kHz\n"
        f"Wideband Noise Alias Penalty (-31× As-Is): -{ns['m31']['noise_alias_penalty_dB']:.1f} dB\n"
        f"Linear Clipping SPL: -15×={ns['m15']['clip_dBSPL']:.1f} | -31×={ns['m31']['clip_dBSPL']:.1f} | -63×={ns['m63']['clip_dBSPL']:.1f} dB SPL"
    )
    ax.text(0.02, 0.97, mic_txt, transform=ax.transAxes, fontsize=7.6, family="monospace",
            va="top", bbox=dict(boxstyle="round,pad=0.28", fc="white", ec="#444", alpha=0.93))

    # ---- Panel D: End-to-End DSP Audio FFT (Aliasing Fold-Back Proof!) ----
    ax = axes[1, 1]
    md = dsp["mic_dsp"]
    ms = dsp["mic_spectra"]
    ax.plot(ms["asis_32k"]["f_khz"],     ms["asis_32k"]["dbfs"],     color="#d62728", lw=1.6, alpha=0.88,
            label=f"Rev-B As-Is @ 32 kHz (55dB SINAD={md['asis_32k']['whine_55dB_sinad_dB']:+.1f} dB, Eff.SNR={md['asis_32k']['eff_snr_94spl_dB']:.1f} dB)")
    ax.plot(ms["asis_256k_8x"]["f_khz"], ms["asis_256k_8x"]["dbfs"], color="#ff7f0e", lw=1.6, alpha=0.88,
            label=f"Rev-B As-Is @ 256k 8×-FIR (SINAD={md['asis_256k_8x']['whine_55dB_sinad_dB']:+.1f} dB, Eff.SNR={md['asis_256k_8x']['eff_snr_94spl_dB']:.1f} dB)")
    ax.plot(ms["rcaa_256k_8x"]["f_khz"], ms["rcaa_256k_8x"]["dbfs"], color="#2ca02c", lw=2.0,
            label=f"Rev-B + 1k/10nF RC_AA @ 256k 8×-FIR (SINAD={md['rcaa_256k_8x']['whine_55dB_sinad_dB']:+.1f} dB, Eff.SNR={md['rcaa_256k_8x']['eff_snr_94spl_dB']:.1f} dB)")

    ax.annotate("Desired 55 dB SPL\nGear Whine (2.2 kHz)", xy=(2.2, -49), xytext=(2.9, -31),
                arrowprops=dict(arrowstyle="->", color="#111", lw=1.3), fontsize=8.2, fontweight="bold")
    ax.annotate("Aliased 21 kHz SCS0009\nPWM Spur @ 11 kHz!", xy=(11.0, -21), xytext=(11.4, -39),
                arrowprops=dict(arrowstyle="->", color="#d62728", lw=1.3), fontsize=8.0, fontweight="bold", color="#b00000")
    ax.set_xlim(0, 16)
    ax.set_ylim(-112, 20)
    ax.set_xlabel("Audio FFT Frequency (kHz, Fs_out = 32 kHz)")
    ax.set_ylabel("ADC2 Output Magnitude (dBFS, Parseval-exact)")
    ax.set_title("D. End-to-End DSP Audio FFT: Ultrasonic PWM/EM Aliasing & Noise Folding")
    ax.legend(loc="upper center", fontsize=7.5, framealpha=0.94)

    plt.tight_layout(rect=[0, 0, 1, 0.97])
    save_both(fig, "revb_spice_fsr_and_mic_cosim.png")


def main():
    with open(os.path.join(WORKDIR, "em_benchmarks_1_2.json")) as f: b12 = json.load(f)
    with open(os.path.join(WORKDIR, "em_sim_a_results.json")) as f:  ema = json.load(f)
    with open(os.path.join(WORKDIR, "em_sim_b_results.json")) as f:  emb = json.load(f)
    with open(os.path.join(WORKDIR, "spice_cosim_results.json")) as f: spice = json.load(f)
    with open(os.path.join(WORKDIR, "dsp_cosim_results.json")) as f: dsp = json.load(f)
    fmaps = np.load(os.path.join(WORKDIR, "revb_em_field_maps.npz"))

    make_plot_1_validation_and_pcb_fields(b12, ema, fmaps)
    make_plot_2_cable_antenna_and_emi(emb, spice)
    make_plot_3_spice_fsr_and_mic_cosim(spice, dsp)
    print("\nAll 3 publication figures generated in sim/em_spice/!")


if __name__ == "__main__":
    main()
