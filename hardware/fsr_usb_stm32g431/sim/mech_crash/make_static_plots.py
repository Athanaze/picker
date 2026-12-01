#!/usr/bin/env python3
"""
Layer 3A: Publication-Grade Static Engineering Plots (3 figures, zero label overlaps)
Saves each PNG into this simulation directory (`sim/mech_crash/`):

Figures:
  1. pcb_fea_modes_and_strain.png
  2. crash_4tier_waveforms.png
  3. pdm_degradation_spectra.png
"""
import json
import os
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.patches import Rectangle, Circle
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401

SCRIPT_DIR = str(Path(__file__).resolve().parent)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 10.3,
    "axes.titleweight": "bold",
    "axes.labelsize": 9.3,
    "axes.grid": True,
    "grid.alpha": 0.26,
    "grid.linestyle": "--",
    "legend.fontsize": 8.0,
    "legend.framealpha": 0.94,
    "figure.facecolor": "#ffffff",
    "axes.facecolor": "#fafbfd",
    "savefig.dpi": 200,
})


def save_both(fig, filename):
    p_out = os.path.join(SCRIPT_DIR, filename)
    fig.savefig(p_out, dpi=200, bbox_inches="tight", facecolor="#ffffff")
    plt.close(fig)
    print(f"Saved {p_out}")


# =============================================================================
# Figure 1: pcb_fea_modes_and_strain.png
# =============================================================================
def make_fig1(db, fea, fields):
    fig = plt.figure(figsize=(18.2, 11.0))
    gs_outer = gridspec.GridSpec(2, 1, height_ratios=[1.02, 1.18], hspace=0.28)
    gs_top = gridspec.GridSpecFromSubplotSpec(1, 4, subplot_spec=gs_outer[0], wspace=0.24)
    gs_bot = gridspec.GridSpecFromSubplotSpec(1, 3, subplot_spec=gs_outer[1],
                                              width_ratios=[1.75, 1.05, 1.15], wspace=0.38)

    xs = fields["pcb_xs_mm"]
    ys = fields["pcb_ys_mm"]
    X, Y = np.meshgrid(xs, ys)
    f_rig = fea["modal_frequencies_Hz"]["populated_pcb_rigid_M2"]
    modes_w = fields["pcb_rig_modes_w"]
    holes = db["mounting_holes"]

    mode_descs = [
        "Rear-Left Corner / J5 Flap",
        "Rear-Right Twist + J3/J4",
        "Front-Center U1/U3 Dome",
        "Higher Saddle-Cross Bend",
    ]
    for k in range(4):
        ax = fig.add_subplot(gs_top[0, k], projection="3d")
        W = modes_w[k].copy()
        Wn = W / max(1e-12, np.nanmax(np.abs(W)))
        Wn_fill = np.where(np.isnan(Wn), 0.0, Wn)
        ax.plot_surface(X, Y, Wn_fill, cmap="coolwarm", vmin=-1.0, vmax=1.0,
                        rstride=2, cstride=2, linewidth=0.15, edgecolor="#444444", alpha=0.92, antialiased=True)
        for hn, hi in holes.items():
            ax.scatter([hi["x_mm"]], [hi["y_mm"]], [0.05], color="black", s=26, zorder=10)
        ix = int(np.argmin(np.abs(xs - 10.0)))
        iy = int(np.argmin(np.abs(ys - 31.1)))
        ax.scatter([10.0], [31.1], [Wn_fill[iy, ix] + 0.14], color="#00aa55", edgecolors="black",
                   s=44, marker="^", zorder=12)
        ax.set_title(f"Mode {k+1}: {f_rig[k]:.0f} Hz (PCB)\n{mode_descs[k]}", fontsize=9.8, pad=4)
        ax.set_xlabel("X (mm)", labelpad=1, fontsize=8)
        ax.set_ylabel("Y (mm)", labelpad=1, fontsize=8)
        ax.set_zlabel("Norm. w" if k == 3 else "", labelpad=1, fontsize=8)
        ax.set_zlim(-1.15, 1.15)
        ax.tick_params(labelsize=7.4, pad=0)
        ax.view_init(elev=28, azim=-52)
        ax.set_box_aspect((28, 34, 16))
        if k == 0:
            ax.text2D(0.02, 0.87, "● H1–H3 M2   ▲ U3 IMU", transform=ax.transAxes,
                      fontsize=7.8, fontweight="bold",
                      bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#999", alpha=0.94))

    # Bottom-Left: Base-Excitation Transmissibility H(f) at U3 (LSM6DSVETR)
    ax_h = fig.add_subplot(gs_bot[0, 0])
    f_sw = fields["freqs_sweep_Hz"]
    H_rig_dB = 20.0 * np.log10(np.maximum(fields["H_rig_U3"], 1e-4))
    H_cpl_dB = 20.0 * np.log10(np.maximum(fields["H_cpl_U3"], 1e-4))
    H_lh1_dB = 20.0 * np.log10(np.maximum(fields["H_lh1_U3"], 1e-4))

    ax_h.semilogx(f_sw, H_rig_dB, color="#1b7837", lw=2.2,
                  label="Populated PCB on Rigid M2 (flat ±3 dB >10 kHz, pk 1.18× @ 2.06 kHz)")
    ax_h.semilogx(f_sw, H_cpl_dB, color="#1f77b4", lw=2.3,
                  label="Coupled PCB + PETG Saddle (f₁=617 Hz, pk 11.2× / +21 dB, ±3 dB BW 401 Hz)")
    ax_h.semilogx(f_sw, H_lh1_dB, color="#d62728", lw=2.0, ls="--",
                  label="FAULT: Loose H1 Screw near U3 (f₁=557 Hz, pk 21.8× / +26.8 dB)")

    tr = fea["transmissibility_U3_LSM6DSV"]
    ax_h.scatter([500.0], [20.0 * np.log10(tr["spot_check_500Hz_direct"])],
                 color="#000000", s=52, zorder=10, marker="D",
                 label=f"Direct Sparse Spot-Check @ 500 Hz ({tr['spot_check_500Hz_direct']:.2f}× vs modal {tr['spot_check_500Hz_modal']:.2f}×)")

    ax_h.axhline(3.0, color="#666", lw=0.9, ls=":")
    ax_h.axhline(-3.0, color="#666", lw=0.9, ls=":")
    ax_h.axvline(3840.0, color="#8c564b", lw=1.5, ls="-.")
    ax_h.text(4150.0, 21.0, "LSM6DSV\nNyquist\n(3.84 kHz)", color="#8c564b",
              fontsize=8.1, ha="left", fontweight="bold",
              bbox=dict(boxstyle="round,pad=0.22", fc="#fff8f0", ec="#8c564b", alpha=0.94))

    ax_h.annotate("Loose H1 shift:\n617 → 557 Hz\n(+5.8 dB peak)",
                  xy=(560, 26.8), xytext=(70, 21.0),
                  arrowprops=dict(arrowstyle="->", color="#d62728", lw=1.5),
                  fontsize=8.2, color="#a01010", fontweight="bold",
                  bbox=dict(boxstyle="round,pad=0.25", fc="#fff0f0", ec="#d62728"))

    ax_h.set_xlim(10.0, 10000.0)
    ax_h.set_ylim(-25.0, 32.5)
    ax_h.set_xlabel("Base Excitation Frequency f (Hz)")
    ax_h.set_ylabel("Transmissibility |a_U3(f) / a_wrist(f)| (dB)")
    ax_h.set_title("Base-Excitation Transmissibility H(f) at Exact U3 LSM6DSVETR (10.0, 31.1 mm)")
    ax_h.legend(loc="lower left", fontsize=7.6)

    # Bottom-Middle: 200 g Dynamic Crash Principal Microstrain Heatmap on PCB
    ax_s = fig.add_subplot(gs_bot[0, 1])
    ue_grid = fields["strain_200g_ue_grid"]
    im = ax_s.imshow(ue_grid, origin="lower", extent=[0, 28, 0, 34], cmap="inferno",
                     vmin=0, vmax=650, aspect="equal", interpolation="bilinear")
    cbar = fig.colorbar(im, ax=ax_s, fraction=0.052, pad=0.03)
    cbar.set_label("Principal Strain (µε)", fontsize=8.4)
    cbar.ax.tick_params(labelsize=8.0)

    key_boxes = [
        ("U1\nSTM32", 14.0, 22.4, 8.8, 8.8, "#00e5ff"),
        ("U3\nIMU", 10.0, 31.1, 3.2, 2.7, "#00ff7f"),
        ("MK1", 2.2, 17.0, 2.6, 2.8, "#ffea00"),
        ("J5\nUSB-C", 14.0, 4.67, 9.7, 7.3, "#ffffff"),
        ("J1", 3.25, 11.5, 4.0, 6.0, "#cccccc"),
        ("J2", 3.25, 22.5, 4.0, 6.0, "#cccccc"),
        ("J3", 24.75, 22.5, 4.0, 6.0, "#cccccc"),
        ("J4", 24.75, 11.5, 4.0, 6.0, "#cccccc"),
    ]
    for lbl, cx, cy, bw, bh, col in key_boxes:
        ax_s.add_patch(Rectangle((cx - bw / 2, cy - bh / 2), bw, bh, fill=False, ec=col, lw=1.4))
        ax_s.text(cx, cy, lbl, color=col, fontsize=7.0, ha="center", va="center", fontweight="bold",
                  bbox=dict(boxstyle="round,pad=0.1", fc="#00000088", ec="none"))
    for hn, hi in holes.items():
        ax_s.add_patch(Circle((hi["x_mm"], hi["y_mm"]), 1.1, fc="white", ec="black", lw=1.2, zorder=6))
        ax_s.text(hi["x_mm"], hi["y_mm"] - 2.35, hn, color="white", fontsize=7.3, ha="center", fontweight="bold")

    ax_s.set_xlabel("Board X (mm)")
    ax_s.set_ylabel("Board Y (mm)")
    ax_s.set_title("200 g Dynamic Crash (DAF 1.65)\nPCB Surface Microstrain (µε)")

    # Bottom-Right: Structural Margin Bar Chart vs IPC/JEDEC-9704 Limits
    ax_b = fig.add_subplot(gs_bot[0, 2])
    lc = fea["load_cases_stress_strain"]
    labels = [
        "50g Shock\n(DAF 1.65)",
        "100g Shock\n(DAF 1.65)",
        "200g Shock\n(DAF 1.65)",
        "15N USB-C\nAxial Pull",
        "15N Peel\nNO Zip-Tie",
        "15N Peel\nWITH Zip-Tie",
    ]
    keys = [
        "shock_50g_dyn", "shock_100g_dyn", "shock_200g_dyn",
        "usbc_15N_axial_unanchored", "usbc_15N_peel_no_ziptie", "usbc_15N_peel_with_ziptie",
    ]
    u3_vals = [lc[k]["ue_U3_LSM6DSV"] for k in keys]
    u1_vals = [lc[k]["ue_U1_STM32"] for k in keys]
    mx_vals = [lc[k]["ue_board_max"] for k in keys]

    y_pos = np.arange(len(labels))
    h_bar = 0.25
    ax_b.barh(y_pos + h_bar, u3_vals, height=h_bar, color="#2ca02c", label="U3 LSM6DSV (LGA-14L)")
    ax_b.barh(y_pos, u1_vals, height=h_bar, color="#1f77b4", label="U1 STM32 (LQFP-48)")
    ax_b.barh(y_pos - h_bar, mx_vals, height=h_bar, color="#ff7f0e", alpha=0.84, label="Board Peak (H1–H3 edge)")

    ax_b.axvline(500.0, color="#e69f00", lw=1.8, ls="--", label="IPC-9704 Cont. (500 µε)")
    ax_b.axvline(1000.0, color="#d62728", lw=2.0, ls="-", label="IPC-9704 Shock (1000 µε)")

    for i in range(len(labels)):
        ax_b.text(u3_vals[i] + 16, y_pos[i] + h_bar, f"{u3_vals[i]:.0f}", va="center", fontsize=7.4, color="#1b7837", fontweight="bold")
        ax_b.text(u1_vals[i] + 16, y_pos[i], f"{u1_vals[i]:.0f}", va="center", fontsize=7.4, color="#1f77b4", fontweight="bold")
        ax_b.text(mx_vals[i] + 16, y_pos[i] - h_bar, f"{mx_vals[i]:.0f}", va="center", fontsize=7.2, color="#cc6600")

    ax_b.set_yticks(y_pos)
    ax_b.set_yticklabels(labels, fontsize=8.1)
    ax_b.invert_yaxis()
    ax_b.set_xlim(0, 1140)
    ax_b.set_xlabel("Max Principal Microstrain (µε)")
    ax_b.set_title("Solder-Joint Strain Margin\n(FR-4 Peak 18.3 MPa vs 400 MPa)")
    ax_b.legend(loc="lower right", fontsize=7.2)

    b_s = fea["analytical_benchmarks"]
    fig.suptitle(
        f"Rev-B STM32G431 PCB (28×34×1.6 mm, 55 Parts, 4.71 g / 6.28 g mated) + PETG Saddle (22.58 g) — Q9-SRI Plate FEA\n"
        f"Benchmarks: SSSS {b_s['ssss_fr4_28x34mm']['f11_err_pct']:+.2f}% | CFFF {b_s['cantilever_cfff_fr4_28x34mm']['f1_err_vs_leissa_pct']:+.2f}% | "
        f"CCCC {b_s['cccc_square_fr4_thin']['f1_err_pct']:+.2f}% | Mesh Conv. (21×26→28×34 Q9): Δf₁ = {fea['mesh_convergence_med_to_fine_f1_pct']:.2f}%",
        fontsize=11.4, fontweight="bold", y=0.985
    )
    save_both(fig, "pcb_fea_modes_and_strain.png")


# =============================================================================
# Figure 2: crash_4tier_waveforms.png
# =============================================================================
def make_fig2(res, ts):
    fig, axes = plt.subplots(4, 3, figsize=(18.0, 11.6), sharex="col")
    plt.subplots_adjust(hspace=0.26, wspace=0.23, top=0.895, bottom=0.055, left=0.06, right=0.96)

    cols = [
        ("Scenario 1a & 1b: Hard Trellis Post Crash (0.35 m/s)\nFingertip (15.3 g) vs Direct Palm Hit (55.2 g sat!)",
         "hard_crash_fingertip", (65.0, 150.0)),
        ("Scenario 2: Glancing Trellis Wire Snag (0.25 m/s)\nLateral Tensioned Wire Brush + Clean Slip-Off",
         "glancing_wire_snag", (55.0, 260.0)),
        ("Scenario 3: Benign Raspberry Pick + Stem Snap\nZero False Crash Triggers Baseline",
         "benign_berry_pick", (60.0, 270.0)),
    ]

    for c_idx, (title, sc, (t0_ms, t1_ms)) in enumerate(cols):
        m = res[sc]
        t_imu = ts[f"{sc}__t_imu"] * 1e3
        a_imu = ts[f"{sc}__a_imu"]
        a_dyn = ts[f"{sc}__a_dyn_mag"]
        t_mic = ts[f"{sc}__t_mic"] * 1e3
        mic_v = ts[f"{sc}__mic_v"]
        t_fsr = ts[f"{sc}__t_fsr"] * 1e3
        fsr_f = ts[f"{sc}__fsr_forces"]
        t_srv = ts[f"{sc}__t_servo"] * 1e3
        srv_i = ts[f"{sc}__servo_cur_A"]
        srv_e = ts[f"{sc}__servo_err_deg"]

        # Row 0: Tier 2 LSM6DSVETR 7.68 kHz Accel
        ax = axes[0, c_idx]
        ax.set_title(title, fontsize=9.8, pad=6)
        if c_idx == 0:
            mp = res["hard_crash_palm"]
            shift = mp["momentum_check"]["t_first_contact_ms"] - m["momentum_check"]["t_first_contact_ms"]
            tp_imu = ts["hard_crash_palm__t_imu"] * 1e3 - shift
            ap_dyn = ts["hard_crash_palm__a_dyn_mag"]
            ap_true_z = np.linalg.norm(ts["hard_crash_palm__a_imu_true"] - ts["hard_crash_palm__a_imu_true"][0], axis=1)
            ax.plot(tp_imu, ap_true_z, color="#d62728", lw=1.2, alpha=0.42, ls=":", label=f"Palm true |a| ({mp['peak_U3_true_dyn_g']:.1f} g)")
            ax.plot(tp_imu, ap_dyn, color="#d62728", lw=1.8, label="Palm meas (clip ±16 g/ax)")
            ax.plot(t_imu, a_dyn, color="#1f77b4", lw=1.8, label=f"Fingertip |a_dyn| ({m['peak_U3_true_dyn_g']:.1f} g)")
            ax.axhline(4.0, color="#e69f00", lw=1.3, ls="--", label="INT1 Thresh (4.0 g)")
            ax.axhline(16.0, color="#666666", lw=1.0, ls=":", label="±16 g FS ceiling")
            ax.axvline(m["momentum_check"]["t_first_contact_ms"], color="#000", lw=0.9, alpha=0.45)
            ax.axvline(m["INT1_trigger_time_ms"], color="#d62728", lw=1.8, ls="-.")
            ax.axvline(m["servo_50Hz_detect_time_ms"], color="#7b3294", lw=1.8, ls="--")
            ax.annotate(f"INT1: {m['INT1_latency_ms']:.2f} ms\n(Palm: {mp['INT1_latency_ms']:.2f} ms)",
                        xy=(m["INT1_trigger_time_ms"], 42.0), xytext=(90, 47.0),
                        arrowprops=dict(arrowstyle="->", color="#d62728", lw=1.3),
                        fontsize=7.7, fontweight="bold", color="#b01010",
                        bbox=dict(boxstyle="round,pad=0.2", fc="#fff0f0", ec="#d62728"))
            ax.annotate(f"50Hz Servo:\n{m['servo_50Hz_latency_ms']:.1f} ms\n(avg {m['servo_50Hz_latency_phase_avg']['mean_ms']:.1f} ms)",
                        xy=(m["servo_50Hz_detect_time_ms"], 18.0), xytext=(120, 18.0),
                        arrowprops=dict(arrowstyle="->", color="#7b3294", lw=1.3),
                        fontsize=7.5, fontweight="bold", color="#5a187a",
                        bbox=dict(boxstyle="round,pad=0.2", fc="#f8f0ff", ec="#7b3294"))
            ax.set_ylim(-2, 62)
            ax.legend(loc="upper right", fontsize=6.8)
        else:
            ax.plot(t_imu, a_imu[:, 0], lw=1.1, alpha=0.75, color="#1f77b4", label="ax (lat)")
            ax.plot(t_imu, a_imu[:, 1], lw=1.1, alpha=0.75, color="#2ca02c", label="ay (fwd)")
            ax.plot(t_imu, a_dyn, lw=1.9, color="#d62728", label="|a_dyn| (HPF)")
            ax.axhline(4.0, color="#e69f00", lw=1.4, ls="--", label="INT1 Thresh (4.0 g)")
            if c_idx == 2:
                ax.axvline(210.0, color="#2ca02c", lw=1.3, ls=":", alpha=0.8)
                ax.annotate("Pedicel Snap (0.63 g << 4.0 g)\nZERO False Crash Triggers!",
                            xy=(210.0, 0.7), xytext=(72.0, 2.35),
                            arrowprops=dict(arrowstyle="->", color="#1b7837", lw=1.3),
                            fontsize=7.8, fontweight="bold", color="#1b7837",
                            bbox=dict(boxstyle="round,pad=0.22", fc="#eefcf1", ec="#2ca02c"))
            else:
                ax.text(62.0, 2.35, f"Glancing Brush:\n{m['peak_U3_true_dyn_g']:.1f} g < 4.0 g E-stop\n(No nuisance halt)",
                        fontsize=7.8, fontweight="bold", color="#8c564b",
                        bbox=dict(boxstyle="round,pad=0.22", fc="#fff8f0", ec="#8c564b"))
            ax.set_ylim(-1.2, 4.9)
            ax.legend(loc="upper right", fontsize=7.1)
        if c_idx == 0:
            ax.set_ylabel("Tier 2 IMU\nAccel (g)")

        # Row 1: Tier 3 ZTS6216 Mic -> OPAMP3 (-31x) -> ADC2 (32 kHz)
        ax = axes[1, c_idx]
        ax.plot(t_mic[::2], mic_v[::2] - 1.65, color="#0072b2", lw=0.75, alpha=0.9, label="ZTS6216 AC (OPAMP3 -31×)")
        if c_idx == 0:
            mp = res["hard_crash_palm"]
            shift = mp["momentum_check"]["t_first_contact_ms"] - m["momentum_check"]["t_first_contact_ms"]
            tp_mic = ts["hard_crash_palm__t_mic"] * 1e3 - shift
            ax.plot(tp_mic[::2], ts["hard_crash_palm__mic_v"][::2] - 1.65, color="#d62728", lw=0.65, alpha=0.55,
                    label="Palm Hit (3.20 Vpp clip)")
            ax.axvline(m["INT1_trigger_time_ms"], color="#d62728", lw=1.5, ls="-.")
            ax.set_ylim(-1.90, 1.90)
        elif c_idx == 1:
            ax.set_ylim(-0.48, 0.48)
            ax.text(62.0, 0.24, "240 Hz wire twang +\n3.6 kHz metal scrape", fontsize=7.8,
                    color="#005588", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#f0f8ff", ec="#0072b2"))
        else:
            ax.axvline(210.0, color="#2ca02c", lw=1.3, ls=":")
            ax.set_ylim(-0.23, 0.23)
            ax.annotate("4.2 kHz organic\nstem-snap click\n(0.24 Vpp)",
                        xy=(210.0, 0.09), xytext=(82.0, 0.06),
                        arrowprops=dict(arrowstyle="->", color="#1b7837", lw=1.3),
                        fontsize=7.8, color="#1b7837", fontweight="bold",
                        bbox=dict(boxstyle="round,pad=0.22", fc="#eefcf1", ec="#2ca02c"))
        if c_idx == 0:
            ax.set_ylabel("Tier 3 Mic\nOPAMP3 AC (V)")
        ax.legend(loc="upper right", fontsize=7.2)

        # Row 2: Tier 1 4x FSR400B Force (N) @ 200 Hz
        ax = axes[2, c_idx]
        f_cols = ["#1b9e77", "#d95f02", "#7570b3", "#e7298a"]
        f_names = ["F1 Thumb", "F2 Index", "F3 Middle", "F4 Ring"]
        for fi in range(4):
            ax.plot(t_fsr, fsr_f[:, fi], color=f_cols[fi], lw=1.7, marker=".", ms=3.2, label=f_names[fi])
        if c_idx == 0:
            ax.axvline(m["INT1_trigger_time_ms"], color="#d62728", lw=1.5, ls="-.")
            ax.text(104.0, 18.0, "Fingertip: F2/F3 spike 32 N\nPalm hit: ALL FSRs = 0 N!\n(Proves IMU is mandatory)",
                    fontsize=7.5, fontweight="bold", color="#333",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#fffde7", ec="#cc9900"))
            ax.set_ylim(-2, 40)
            ax.legend(loc="upper right", fontsize=7.0, ncol=2)
        elif c_idx == 1:
            f4_pk = m["peak_FSR_forces_N"][3]
            f3_pk = m["peak_FSR_forces_N"][2]
            ax.set_ylim(-0.2, 3.8)
            ax.text(62.0, 2.75, f"Lateral brush & slip-off:\nF4 ({f4_pk:.2f} N) & F3 ({f3_pk:.2f} N)", fontsize=7.6,
                    color="#444", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#bbb"))
            ax.legend(loc="upper right", fontsize=7.0, ncol=2)
        else:
            ax.axvline(210.0, color="#2ca02c", lw=1.3, ls=":")
            ax.set_ylim(-0.1, 1.65)
            ax.text(152.0, 1.25, "Gentle berry cup:\n0.56–1.17 N (27k–40k cnt)", fontsize=7.6,
                    color="#1b7837", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#eefcf1", ec="#2ca02c"))
            ax.legend(loc="upper left", fontsize=7.0, ncol=2)
        if c_idx == 0:
            ax.set_ylabel("Tier 1 FSR400B\nForce (N)")

        # Row 3: Tier 4 STS3215 Servo Telemetry (50 Hz)
        ax = axes[3, c_idx]
        ax.step(t_srv, srv_i, where="post", color="#7b3294", lw=2.0, label="STS3215 Current (A, 50 Hz)")
        ax.axhline(1.10, color="#7b3294", lw=1.1, ls=":", label="Current Thresh (1.1 A)")
        ax2 = ax.twinx()
        ax2.step(t_srv, srv_e, where="post", color="#e66101", lw=1.7, ls="--", label="Follow Err (deg)")
        ax2.grid(False)
        ax2.set_ylim(-0.5, 14.0)
        if c_idx == 2:
            ax2.set_ylabel("Following Err (°)", color="#e66101", fontsize=8.5)
        ax2.tick_params(axis="y", colors="#e66101", labelsize=8)
        ax.set_ylim(-0.1, 2.75)
        if c_idx == 0:
            mp = res["hard_crash_palm"]
            ax.axvline(m["INT1_trigger_time_ms"], color="#d62728", lw=1.6, ls="-.")
            ax.axvline(m["servo_50Hz_detect_time_ms"], color="#7b3294", lw=1.8, ls="--")
            ax.set_ylabel("Tier 4 STS3215\nCurrent (A)")
            ax.text(67.0, 1.65, f"INT1 Speedup:\n{m['latency_speedup_x']:.1f}× (Tip)\n{mp['latency_speedup_x']:.1f}× (Palm)", fontsize=7.8,
                    fontweight="bold", color="#d62728",
                    bbox=dict(boxstyle="round,pad=0.22", fc="#fff0f0", ec="#d62728"))
        ax.set_xlim(t0_ms, t1_ms)
        ax.set_xlabel("Unified TIM2 Timestamp (ms)")
        lines1, labels1 = ax.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax.legend(lines1 + lines2, labels1 + labels2,
                  loc="upper left" if c_idx != 0 else "upper right", fontsize=6.8)

    sp_tip = res["hard_crash_fingertip"]["latency_speedup_x"]
    sp_plm = res["hard_crash_palm"]["latency_speedup_x"]
    fig.suptitle(
        "Coupled 32 kHz Multiphysics Simulation — Synchronized 4-Tier Sensor Response Across Crash, Wire-Snag & Benign Berry Pick\n"
        f"Hardware LSM6DSV INT1 Latches in 0.45–0.94 ms ({sp_tip:.1f}×–{sp_plm:.1f}× Faster Than 50 Hz STS3215 Telemetry) with ZERO False Positives on Berry Pick",
        fontsize=11.4, fontweight="bold", y=0.975
    )
    save_both(fig, "crash_4tier_waveforms.png")


# =============================================================================
# Figure 3: pdm_degradation_spectra.png
# =============================================================================
def make_fig3(res, ts):
    fig, axes = plt.subplots(2, 2, figsize=(16.0, 10.2))
    plt.subplots_adjust(hspace=0.33, wspace=0.25, top=0.89, bottom=0.065, left=0.07, right=0.94)
    pdm = res["pdm_degradation"]
    sep = pdm["separation"]

    # Panel A (Top-Left): LSM6DSVETR 50-3000 Hz Vibration PSD
    ax = axes[0, 0]
    f_h = ts["pdm_healthy__f_imu_psd"]
    P_h = 10.0 * np.log10(np.maximum(ts["pdm_healthy__P_imu"], 1e-14))
    f_d = ts["pdm_degraded__f_imu_psd"]
    P_d = 10.0 * np.log10(np.maximum(ts["pdm_degraded__P_imu"], 1e-14))

    ax.plot(f_h, P_h, color="#1b7837", lw=1.8,
            label=f"Healthy (tight H1–H3, kurt={pdm['healthy']['imu_kurtosis']:.2f}, RMS={pdm['healthy']['imu_50_3k_rms_g']:.3f} g)")
    ax.plot(f_d, P_d, color="#d62728", lw=1.8, alpha=0.92,
            label=f"Degraded (chipped gear + loose H1, kurt={pdm['degraded']['imu_kurtosis']:.2f}, RMS={pdm['degraded']['imu_50_3k_rms_g']:.3f} g)")
    ax.fill_between(f_h, P_h, P_d, where=(P_d > P_h), color="#d62728", alpha=0.12)

    ax.annotate(f"Loose H1 Resonance Shift:\n{pdm['healthy']['f_struct_peak_Hz']:.0f} → {pdm['degraded']['f_struct_peak_Hz']:.0f} Hz ({sep['struct_resonance_shift_Hz']:+.0f} Hz)\n50–3 kHz Band: +{sep['imu_50_3k_rise_dB']:.1f} dB",
                xy=(555.0, np.max(P_d[(f_d >= 520) & (f_d <= 590)])), xytext=(1180, -28),
                arrowprops=dict(arrowstyle="->", color="#b01010", lw=1.5),
                fontsize=8.3, fontweight="bold", color="#a01010",
                bbox=dict(boxstyle="round,pad=0.3", fc="#fff0f0", ec="#d62728"))
    ax.axvline(420.0, color="#555", lw=1.0, ls=":")
    ax.annotate("420 Hz SCS0009\ngear mesh + 18 Hz\nsidebands", xy=(420.0, -25.5), xytext=(75, -24.5),
                arrowprops=dict(arrowstyle="->", color="#555", lw=1.1),
                fontsize=7.3, color="#333", bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#bbb", alpha=0.94))

    ax.set_xlim(50, 3000)
    ax.set_ylim(-92, -13)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("LSM6DSV Accel PSD (dB re 1 g²/Hz)")
    ax.set_title("Tier 2 IMU Vibration Spectrum (7.68 kHz ODR): Healthy vs Degraded")
    ax.legend(loc="lower left", fontsize=7.9)

    # Panel B (Top-Right): ZTS6216 2-8 kHz Acoustic PSD
    ax = axes[0, 1]
    fm_h = ts["pdm_healthy__f_mic_psd"]
    Pm_h = 10.0 * np.log10(np.maximum(ts["pdm_healthy__P_mic"], 1e-14))
    fm_d = ts["pdm_degraded__f_mic_psd"]
    Pm_d = 10.0 * np.log10(np.maximum(ts["pdm_degraded__P_mic"], 1e-14))

    ax.plot(fm_h / 1e3, Pm_h, color="#1b7837", lw=1.7,
            label=f"Healthy (2–8 kHz = {pdm['healthy']['mic_2_8k_rms_mV']:.1f} mV, kurt={pdm['healthy']['mic_kurtosis']:.2f})")
    ax.plot(fm_d / 1e3, Pm_d, color="#d95f02", lw=1.7, alpha=0.92,
            label=f"Degraded (2–8 kHz = {pdm['degraded']['mic_2_8k_rms_mV']:.1f} mV, kurt={pdm['degraded']['mic_kurtosis']:.2f})")
    ax.axvspan(2.0, 8.0, color="#ff7f0e", alpha=0.08, label="PdM Acoustic Band (2–8 kHz)")
    ax.annotate(f"Chipped Tooth Clicks (3.5 & 5.8 kHz)\n+ Dry Linkage Scrape:\n+{sep['mic_2_8k_rise_dB']:.1f} dB | Kurtosis ×{sep['mic_kurtosis_ratio']:.2f}",
                xy=(3.5, np.max(Pm_d[(fm_d >= 3200) & (fm_d <= 3800)])), xytext=(4.8, -56),
                arrowprops=dict(arrowstyle="->", color="#b34700", lw=1.5),
                fontsize=8.3, fontweight="bold", color="#993d00",
                bbox=dict(boxstyle="round,pad=0.3", fc="#fff6eb", ec="#d95f02"))

    ax.set_xlim(0.2, 10.0)
    ax.set_ylim(-104, -44)
    ax.set_xlabel("Frequency (kHz)")
    ax.set_ylabel("ZTS6216 OPAMP3 PSD (dB re 1 V²/Hz)")
    ax.set_title("Tier 3 Acoustic Spectrum (32 kHz ADC2): Chipped Tooth & Scrape Detection")
    ax.legend(loc="lower left", fontsize=7.9)

    # Panel C (Bottom-Left): SCS0009 Bus Load (%) & Cleanly Separated 10-Min Thermal Rise Inset
    ax = axes[1, 0]
    t50 = ts["pdm_healthy__t_50"]
    ax.step(t50, ts["pdm_healthy__load_pct"], where="post", color="#1b7837", lw=2.0,
            label=f"Healthy Present_Load (mean {pdm['healthy']['scs0009_mean_load_pct']:.1f}%)")
    ax.step(t50, ts["pdm_degraded__load_pct"], where="post", color="#d62728", lw=2.0,
            label=f"Binding Linkage Load (mean {pdm['degraded']['scs0009_mean_load_pct']:.1f}%, +{sep['scs0009_load_rise_pct']:.1f}%)")
    ax.axhline(60.0, color="#d62728", lw=1.1, ls="--", label="PdM Load Alert (60%)")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0, 132)
    ax.set_xlabel("Active Finger Cycle Time (s)")
    ax.set_ylabel("SCS0009 Present_Load (%)")
    ax.set_title("Tier 4 SCS0009 Servo Load (50 Hz) + 10-Min Thermal Trajectory")
    ax.legend(loc="upper left", fontsize=7.6)

    # Inset cleanly in upper-right empty space (y > 82 in data coords -> zero curve overlap!)
    ax_in = ax.inset_axes([0.55, 0.63, 0.42, 0.32])
    ax_in.set_facecolor("#ffffff")
    t_min = ts["pdm_healthy__t_min"]
    ax_in.plot(t_min, ts["pdm_healthy__temp_C"], color="#1b7837", lw=1.8, label="Healthy: 34.3 °C")
    ax_in.plot(t_min, ts["pdm_degraded__temp_C"], color="#d62728", lw=1.8, label="Binding: 53.2 °C")
    ax_in.axhline(50.0, color="#d62728", lw=0.9, ls=":")
    ax_in.set_title("10-Min Thermal Rise", fontsize=7.9, pad=2)
    ax_in.set_xlabel("Time (min)", fontsize=7.2, labelpad=1)
    ax_in.set_ylabel("Temp (°C)", fontsize=7.2, labelpad=1)
    ax_in.tick_params(labelsize=7.0)
    ax_in.set_ylim(20, 62)
    ax_in.legend(loc="lower right", fontsize=6.7)

    # Panel D (Bottom-Right): Scenario 5 — Tier 4 Honest KVL Mode A (W2W) & Mode B (V33->GND) Shorts!
    ax = axes[1, 1]
    sc5 = "tier4_wire_short"
    m5 = res[sc5]
    t_fsr = ts[f"{sc5}__t_fsr"] * 1e3
    cnt = ts[f"{sc5}__fsr_counts"]
    t_1k = ts[f"{sc5}__t_1k"] * 1e3
    i_ldo = ts[f"{sc5}__ldo_i_1k"]
    n_1k = min(len(t_1k), len(i_ldo))
    t_1k, i_ldo = t_1k[:n_1k], i_ldo[:n_1k]

    f_cols = ["#1b9e77", "#d62728", "#7570b3", "#e69f00"]
    f_lbls = ["F1 Thumb (unshorted)", "F2 Index (Mode A: V33↔IN)", "F3 Middle (unshorted)", "F4 Ring (Mode B: V33↔GND)"]
    for fi in range(4):
        lw = 2.3 if fi in (1, 3) else 1.5
        ax.plot(t_fsr, cnt[:, fi] / 1e3, color=f_cols[fi], lw=lw, label=f_lbls[fi])
    ax.axhline(64.0, color="#d62728", lw=1.2, ls="--", label="FAULT_FSR_SHORT (64k)")
    ax.axvline(m5["modeA_w2w_injected_ms"], color="#d62728", lw=1.2, ls=":")
    ax.axvline(m5["modeB_gnd_injected_ms"], color="#0072b2", lw=1.2, ls=":")

    ax2 = ax.twinx()
    ax2.plot(t_1k, i_ldo, color="#0072b2", lw=2.0, ls="--", label="XC6206 I_LDO (mA)")
    ax2.grid(False)
    ax2.set_ylabel("XC6206 LDO Current (mA)", color="#0072b2", fontsize=9)
    ax2.tick_params(axis="y", colors="#0072b2")
    ax2.set_ylim(20, 95)

    ax.annotate(f"Mode A @ 170 ms (F2_V33↔IN):\n"
                f"F2 = {m5['F2_w2w_short_counts']:,} → Flagged in {m5['FAULT_FSR_SHORT_latency_ms']:.0f} ms\n"
                f"I_F2 = {m5['F2_w2w_short_current_mA']:.3f} mA (3.3V/22.22kΩ)",
                xy=(175.0, 64.9), xytext=(64.0, 52.0),
                arrowprops=dict(arrowstyle="->", color="#d62728", lw=1.3),
                fontsize=7.4, fontweight="bold", color="#900",
                bbox=dict(boxstyle="round,pad=0.26", fc="#fff4f4", ec="#d62728"))

    ax.annotate(f"Mode B @ 225 ms (F4_V33↔GND):\n"
                f"220 Ω caps I_R14 = {m5['F4_gnd_short_current_mA']:.2f} mA ({m5['F4_gnd_short_resistor_mW']:.1f} mW)\n"
                f"I_LDO: 35.3→{m5['max_LDO_current_mA']:.1f} mA (<200), VBUS={m5['min_VBUS_V']:.3f} V\n"
                f"F4→{m5['F4_gnd_short_counts_after']} cnt | F1 drift={m5['unshorted_F1_drift_pct']:.3f}%",
                xy=(225.0, 38.0), xytext=(186.0, 42.5),
                arrowprops=dict(arrowstyle="->", color="#0072b2", lw=1.3),
                fontsize=7.3, fontweight="bold", color="#004c80",
                bbox=dict(boxstyle="round,pad=0.26", fc="#f0f8ff", ec="#0072b2"))

    ax.set_xlim(60, 295)
    ax.set_ylim(-2, 74)
    ax.set_xlabel("Unified TIM2 Timestamp (ms)")
    ax.set_ylabel("ADC1 FSR Counts (×1000, FS=65.52k)")
    ax.set_title("Scenario 5 — Tier 4 Pinched Cable Shorts (KVL-Exact Mode A + Mode B)")
    l1, lb1 = ax.get_legend_handles_labels()
    l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lb1 + lb2, loc="lower left", fontsize=6.7, ncol=2)

    fig.suptitle(
        "Rev-B 4-Tier Predictive Maintenance (Chipped SCS0009 Gear + Binding Linkage + Loose H1 Screw) & Tier 4 Short-Circuit Protection\n"
        f"Multi-Sensor Anomaly Separation: +{sep['imu_50_3k_rise_dB']:.1f} dB IMU (Non-Circular), {sep['struct_resonance_shift_Hz']:+.1f} Hz Shift, "
        f"+{sep['mic_2_8k_rise_dB']:.1f} dB Mic, +{sep['scs0009_load_rise_pct']:.0f}% Load, +{sep['scs0009_temp_rise_C']:.1f} °C | 220 Ω Short Limit",
        fontsize=11.1, fontweight="bold", y=0.975
    )
    save_both(fig, "pdm_degradation_spectra.png")


def main():
    with open(os.path.join(SCRIPT_DIR, "component_db.json"), "r") as f:
        db = json.load(f)
    with open(os.path.join(SCRIPT_DIR, "fea_results.json"), "r") as f:
        fea = json.load(f)
    with open(os.path.join(SCRIPT_DIR, "crash_sim_results.json"), "r") as f:
        res = json.load(f)
    fields = np.load(os.path.join(SCRIPT_DIR, "fea_modal_fields.npz"))
    ts = np.load(os.path.join(SCRIPT_DIR, "crash_sim_timeseries.npz"))

    make_fig1(db, fea, fields)
    make_fig2(res, ts)
    make_fig3(res, ts)


if __name__ == "__main__":
    main()
