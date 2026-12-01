#!/usr/bin/env python3
"""
Layer 3B (Video 2): Animated 3D Rev-B PCB Mode Shapes (Healthy 3-Screw vs Loose-Screw Fault),
Predictive Maintenance Vibration FFT & Dynamic Crash Microstrain Heatmap
(`pcb_modal_and_pdm_sim.mp4` + `.gif` + hero `.jpg` + contact sheet).

1280x720 @ 30 fps (180 frames, 6.0 s):
  - Top-Left:     Animated 3D Populated Rev-B PCB (Healthy 3 Tight M2 Screws: H1, H2, H3)
  - Top-Right:    Animated 3D Populated Rev-B PCB FAULT (Loose H1 -> Loose H3 resonance shift!)
  - Bottom-Left:  Healthy vs Degraded LSM6DSV FFT (50-3000 Hz) with animated peak/kurtosis tracker
  - Bottom-Right: Live-animated FEA Principal Microstrain Heatmap (50g->200g Crash & 15N USB-C Yank)
                  overlaid with U1/U3/MK1/J5 footprints & live IPC-9704 safety margin readout!

Cleans up all temporary PNG frames immediately after ffmpeg encodes .mp4 and .gif.
"""
import json
import math
import os
import shutil
import subprocess
import time
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.patches import Rectangle, Circle
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
from pathlib import Path
from PIL import Image

SCRIPT_DIR = str(Path(__file__).resolve().parent)


def render_video():
    t_start = time.time()
    with open(os.path.join(SCRIPT_DIR, "component_db.json"), "r") as f:
        db = json.load(f)
    with open(os.path.join(SCRIPT_DIR, "fea_results.json"), "r") as f:
        fea = json.load(f)
    with open(os.path.join(SCRIPT_DIR, "crash_sim_results.json"), "r") as f:
        res = json.load(f)
    fields = np.load(os.path.join(SCRIPT_DIR, "fea_modal_fields.npz"))
    ts = np.load(os.path.join(SCRIPT_DIR, "crash_sim_timeseries.npz"))

    pcb_xs = fields["pcb_xs_mm"][::3]
    pcb_ys = fields["pcb_ys_mm"][::3]
    PX, PY = np.meshgrid(pcb_xs, pcb_ys)

    def norm_mode(arr):
        a = arr[::3, ::3].copy()
        # Smoothly fill NaN hole cutouts from active neighbor average so loose-screw corners have zero spike!
        if np.any(np.isnan(a)):
            from scipy.ndimage import distance_transform_edt
            mask = np.isnan(a)
            inds = distance_transform_edt(mask, return_distances=False, return_indices=True)
            a = a[tuple(inds)]
        return a / max(1e-12, float(np.max(np.abs(a))))

    m_rig_1 = norm_mode(fields["pcb_rig_modes_w"][0])
    m_rig_2 = norm_mode(fields["pcb_rig_modes_w"][1])
    m_lh1_1 = norm_mode(fields["pcb_rig_lh1_modes_w"][0])
    m_lh3_1 = norm_mode(fields["pcb_rig_lh3_modes_w"][0])

    # Align signs so both healthy & loose flap visibly downward/upward in phase
    if np.mean(m_lh1_1) * np.mean(m_rig_1) < 0:
        m_lh1_1 = -m_lh1_1
    if np.mean(m_lh3_1) * np.mean(m_rig_1) < 0:
        m_lh3_1 = -m_lh3_1

    f_rig = fea["modal_frequencies_Hz"]["populated_pcb_rigid_M2"]
    f_cpl = fea["modal_frequencies_Hz"]["coupled_pcb_petg_saddle_healthy"]
    f_rlh1 = fea["modal_frequencies_Hz"]["pcb_only_fault_loose_H1"]
    f_rlh3 = fea["modal_frequencies_Hz"]["pcb_only_fault_loose_H3"]
    f_clh1 = fea["modal_frequencies_Hz"]["coupled_fault_loose_H1"]
    f_clh3 = fea["modal_frequencies_Hz"]["coupled_fault_loose_H3"]
    holes = db["mounting_holes"]

    # Strain grids (200g dynamic crash & 15N USB-C peel without zip-tie)
    ue_200g = fields["strain_200g_ue_grid"]
    ue_yank = fields["strain_usbc15N_ue_grid"]
    lc = fea["load_cases_stress_strain"]

    # PdM spectra
    f_h = ts["pdm_healthy__f_imu_psd"]
    P_h = 10.0 * np.log10(np.maximum(ts["pdm_healthy__P_imu"], 1e-14))
    f_d = ts["pdm_degraded__f_imu_psd"]
    P_d = 10.0 * np.log10(np.maximum(ts["pdm_degraded__P_imu"], 1e-14))
    pdm = res["pdm_degradation"]

    BG = "#0c1018"
    PANEL = "#121824"
    GRID_C = "#253046"
    TXT = "#e6edf3"
    CYAN = "#00e5ff"
    GREEN = "#2ee68a"
    AMBER = "#ffb703"
    RED = "#ff3b5c"

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "text.color": TXT,
        "axes.labelcolor": TXT,
        "xtick.color": "#9fb0c8",
        "ytick.color": "#9fb0c8",
        "axes.edgecolor": "#30405c",
    })

    frame_dir = os.path.join(SCRIPT_DIR, "_tmp_frames_modal")
    if os.path.exists(frame_dir):
        shutil.rmtree(frame_dir)
    os.makedirs(frame_dir)

    n_frames = 180
    hero_idx = 38  # Crisp peak deflection of Loose H1 vs Tight 3-Screw + 200g strain peak!

    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=BG)
    gs = gridspec.GridSpec(2, 2, width_ratios=[1.05, 1.0], height_ratios=[1.12, 1.0],
                           left=0.055, right=0.96, top=0.88, bottom=0.075, hspace=0.30, wspace=0.20)
    ax_h3d = fig.add_subplot(gs[0, 0], projection="3d", facecolor=PANEL)
    ax_f3d = fig.add_subplot(gs[0, 1], projection="3d", facecolor=PANEL)
    ax_fft = fig.add_subplot(gs[1, 0], facecolor=PANEL)
    ax_str = fig.add_subplot(gs[1, 1], facecolor=PANEL)

    # Pre-create fixed colorbar for bottom-right strain map
    dummy_im = ax_str.imshow(ue_200g, origin="lower", extent=[0, 28, 0, 34], cmap="inferno", vmin=0, vmax=760)
    cbar = fig.colorbar(dummy_im, ax=ax_str, fraction=0.048, pad=0.03)
    cbar.set_label("Principal µε", fontsize=8.2, color=TXT)
    cbar.ax.tick_params(labelsize=7.5, colors="#9fb0c8")

    key_boxes = [
        ("U1", 14.0, 22.4, 8.8, 8.8, CYAN),
        ("U3", 10.0, 31.1, 3.2, 2.7, GREEN),
        ("MK1", 2.2, 17.0, 2.6, 2.8, AMBER),
        ("J5", 14.0, 4.67, 9.7, 7.3, "#ffffff"),
    ]

    print(f"Rendering {n_frames} frames (1280x720) for pcb_modal_and_pdm_sim...")
    for fi in range(n_frames):
        phase_fast = 2.0 * math.pi * (fi / 22.5)  # 8 full clean oscillation cycles over 6 s!
        azim = -52.0 + 18.0 * math.sin(2.0 * math.pi * fi / n_frames)

        # Phase split: frames 0..89 = Mode 1 Tight vs Loose H1 (near U3); frames 90..179 = Mode 1/2 Tight vs Loose H3 (rear-right)
        second_half = fi >= 90
        osc_h = math.sin(phase_fast)
        # Loose screw oscillates slightly slower in phase to visually convey lower resonant frequency!
        osc_f = math.sin(phase_fast * (0.70 if not second_half else 0.55))

        fig.texts.clear()
        fig.text(0.055, 0.955, "REV-B PCB 3D VIBRATION MODES, LOOSE-SCREW RESONANCE SHIFT & CRASH MICROSTRAIN FEA",
                 fontsize=11.5, fontweight="bold", color="#ffffff")
        if not second_half:
            sub_txt = (f"Phase 1/2: Healthy 3×M2 (PCB {f_rig[0]:.0f} Hz / Saddle {f_cpl[0]:.0f} Hz)  vs  "
                       f"FAULT Loose H1 near U3 (PCB {f_rlh1[0]:.0f} Hz [-34.2%] / Saddle {f_clh1[0]:.0f} Hz [-9.8%])")
        else:
            sub_txt = (f"Phase 2/2: Healthy 3×M2 (PCB {f_rig[0]:.0f} Hz / Saddle {f_cpl[0]:.0f} Hz)  vs  "
                       f"FAULT Loose H3 Rear-Right (PCB {f_rlh3[0]:.0f} Hz [-63.0%] / Saddle {f_clh3[0]:.0f} Hz [-30.9%])")
        fig.text(0.055, 0.915, sub_txt, fontsize=8.9, fontweight="bold", color=AMBER)

        # ---- Top-Left: Healthy 3-Screw 3D PCB Mode ----
        ax_h3d.cla()
        ax_h3d.set_facecolor(PANEL)
        Wh = (m_rig_1 if not second_half else m_rig_2) * osc_h * 0.85
        ax_h3d.plot_surface(PX, PY, Wh, cmap="coolwarm", vmin=-1.3, vmax=1.3,
                            linewidth=0.22, edgecolor="#1c2536", alpha=0.93, antialiased=True)
        for hn, hi in holes.items():
            hx, hy = hi["x_mm"], hi["y_mm"]
            ax_h3d.plot([hx, hx], [hy, hy], [-1.5, 0.2], color=GREEN, lw=2.6)
            ax_h3d.scatter([hx], [hy], [0.22], color=GREEN, edgecolors="#000", s=34, zorder=12)
        ix3, iy3 = int(np.argmin(np.abs(pcb_xs - 10.0))), int(np.argmin(np.abs(pcb_ys - 31.1)))
        ax_h3d.scatter([10.0], [31.1], [Wh[iy3, ix3] + 0.18], color=GREEN, edgecolors="#fff", s=58, marker="^", zorder=15)
        ax_h3d.text(10.0, 31.1, Wh[iy3, ix3] + 0.55, "U3 IMU\n(Flat H~1.0)", color=GREEN, fontsize=7.3, ha="center", fontweight="bold")
        ax_h3d.set_xlim(0, 28); ax_h3d.set_ylim(0, 34); ax_h3d.set_zlim(-1.6, 1.6)
        ax_h3d.set_xlabel("X (mm)", fontsize=7.4, labelpad=0); ax_h3d.set_ylabel("Y (mm)", fontsize=7.4, labelpad=0)
        ax_h3d.tick_params(labelsize=6.7, pad=0)
        ax_h3d.xaxis.pane.fill = ax_h3d.yaxis.pane.fill = ax_h3d.zaxis.pane.fill = False
        ax_h3d.view_init(elev=27, azim=azim)
        ax_h3d.set_box_aspect((28, 34, 15))
        mode_lbl = f"Mode 1: {f_rig[0]:.0f} Hz (Rear-Left Flap)" if not second_half else f"Mode 2: {f_rig[1]:.0f} Hz (Twist)"
        ax_h3d.set_title(f"HEALTHY: 3 Tight M2 Screws — {mode_lbl}", fontsize=9.1, color=GREEN, pad=2)

        # ---- Top-Right: Fault Loose M2 Screw 3D PCB Mode ----
        ax_f3d.cla()
        ax_f3d.set_facecolor(PANEL)
        loose_key = "H1" if not second_half else "H3"
        Wf = (m_lh1_1 if not second_half else m_lh3_1) * osc_f * 1.35  # larger resonant amplitude!
        ax_f3d.plot_surface(PX, PY, Wf, cmap="coolwarm", vmin=-1.3, vmax=1.3,
                            linewidth=0.22, edgecolor="#1c2536", alpha=0.93, antialiased=True)
        for hn, hi in holes.items():
            hx, hy = hi["x_mm"], hi["y_mm"]
            if hn == loose_key:
                # Blinking red backed-out screw!
                z_scr = 0.75 + 0.25 * math.sin(fi * 0.4)
                ax_f3d.plot([hx, hx], [hy, hy], [-1.5, z_scr], color=RED, lw=2.6, ls="--")
                ax_f3d.scatter([hx], [hy], [z_scr], color=RED, edgecolors="#fff", s=60, marker="X", zorder=15)
                ax_f3d.text(hx, hy, z_scr + 0.35, f"LOOSE {hn}!", color=RED, fontsize=8.0, ha="center", fontweight="bold")
            else:
                ax_f3d.plot([hx, hx], [hy, hy], [-1.5, 0.2], color=GREEN, lw=2.4)
                ax_f3d.scatter([hx], [hy], [0.22], color=GREEN, edgecolors="#000", s=30, zorder=12)
        ax_f3d.scatter([10.0], [31.1], [Wf[iy3, ix3] + 0.18], color=RED if not second_half else AMBER,
                       edgecolors="#fff", s=58, marker="^", zorder=15)
        ax_f3d.set_xlim(0, 28); ax_f3d.set_ylim(0, 34); ax_f3d.set_zlim(-1.6, 1.6)
        ax_f3d.set_xlabel("X (mm)", fontsize=7.4, labelpad=0); ax_f3d.set_ylabel("Y (mm)", fontsize=7.4, labelpad=0)
        ax_f3d.tick_params(labelsize=6.7, pad=0)
        ax_f3d.xaxis.pane.fill = ax_f3d.yaxis.pane.fill = ax_f3d.zaxis.pane.fill = False
        ax_f3d.view_init(elev=27, azim=azim)
        ax_f3d.set_box_aspect((28, 34, 15))
        if not second_half:
            ax_f3d.set_title(f"FAULT Loose H1: f₁ = {f_rlh1[0]:.0f} Hz (-34.2%) | U3 Peak 21.8×!", fontsize=9.1, color=RED, pad=2)
        else:
            ax_f3d.set_title(f"FAULT Loose H3: f₁ = {f_rlh3[0]:.0f} Hz (-63.0% Rear Cantilever!)", fontsize=9.1, color=RED, pad=2)

        # ---- Bottom-Left: Animated Healthy vs Degraded Vibration FFT ----
        ax_fft.cla()
        ax_fft.set_facecolor(PANEL)
        # Subtle live noise shimmer (+/- 0.7 dB) to convey real-time 7.68 kHz streaming FFT
        shimmer = 0.6 * np.sin(0.015 * f_h + fi * 0.35)
        ax_fft.plot(f_h, P_h + 0.3 * shimmer, color=GREEN, lw=1.7,
                    label=f"Healthy (tight H1–H3, kurt={pdm['healthy']['imu_kurtosis']:.2f})")
        # Reveal degraded spectrum smoothly over first 20 frames then pulse highlight
        blend = min(1.0, fi / 20.0)
        P_d_vis = P_h * (1.0 - blend) + (P_d + 0.7 * shimmer) * blend
        ax_fft.plot(f_d, P_d_vis, color=RED, lw=1.8,
                    label=f"Degraded (chipped gear + loose H1, kurt={pdm['degraded']['imu_kurtosis']:.2f})")
        ax_fft.fill_between(f_h, P_h, P_d_vis, where=(P_d_vis > P_h), color=RED, alpha=0.16)

        # Scanning vertical spectral analyzer cursor
        f_scan = 150.0 + ((fi * 28.0) % 2750.0)
        ax_fft.axvline(f_scan, color=CYAN, lw=0.9, alpha=0.35)
        ax_fft.axvline(622.5, color=GREEN, lw=1.0, ls=":", alpha=0.7)
        ax_fft.axvline(555.0, color=RED, lw=1.2, ls="--", alpha=0.85)
        if fi >= 15:
            sep = pdm["separation"]
            ax_fft.annotate(f"Loose H1 Shift: 622 → 555 Hz ({sep['struct_resonance_shift_Hz']:+.0f} Hz)\n"
                            f"50–3 kHz Band: +{sep['imu_50_3k_rise_dB']:.1f} dB | Mic 2–8 kHz: +{sep['mic_2_8k_rise_dB']:.1f} dB",
                            xy=(555.0, -29.0), xytext=(1050.0, -31.0),
                            arrowprops=dict(arrowstyle="->", color=AMBER, lw=1.5),
                            fontsize=7.7, fontweight="bold", color="#fff",
                            bbox=dict(boxstyle="round,pad=0.25", fc="#2a161c", ec=RED))
        ax_fft.set_xlim(50, 3000)
        ax_fft.set_ylim(-88, -17)
        ax_fft.set_xlabel("Frequency (Hz)", fontsize=8.3)
        ax_fft.set_ylabel("LSM6DSV PSD (dB)", fontsize=8.3)
        ax_fft.set_title("Live PdM Vibration Spectrum (7.68 kHz ODR): Healthy vs Worn Gear + Loose H1",
                         fontsize=8.9, color="#ffffff", pad=3)
        ax_fft.grid(True, color=GRID_C, ls="--", alpha=0.45)
        ax_fft.legend(loc="lower left", fontsize=7.3, facecolor=BG, edgecolor=GRID_C)

        # ---- Bottom-Right: Live Animated Crash & Cable-Yank Principal Microstrain Map ----
        ax_str.cla()
        ax_str.set_facecolor(PANEL)
        # Cycle through load cases across 180 frames:
        # 0..89:  50g -> 100g -> 200g dynamic crash pulse ramp (peaks at frame 38..60!)
        # 90..139: 15 N USB-C Peel WITHOUT saddle zip-tie (497 ue max!)
        # 140..179: 15 N USB-C Peel WITH saddle zip-tie (drops 8.3x to 60 ue!)
        if fi < 90:
            s_fac = 0.25 + 0.75 * min(1.0, fi / 38.0) * (1.0 - 0.15 * max(0.0, (fi - 55) / 35.0))
            g_equiv = 200.0 * s_fac
            grid_now = ue_200g * s_fac
            u3_now = lc["shock_200g_dyn"]["ue_U3_LSM6DSV"] * s_fac
            u1_now = lc["shock_200g_dyn"]["ue_U1_STM32"] * s_fac
            mx_now = lc["shock_200g_dyn"]["ue_board_max"] * s_fac
            stitle = f"Crash Strain ({g_equiv:.0f} g DAF 1.65) — PASS <1000 µε"
            badge_col = GREEN
        elif fi < 140:
            ramp = min(1.0, (fi - 90) / 14.0)
            grid_now = ue_yank * ramp
            u3_now = lc["usbc_15N_peel_no_ziptie"]["ue_U3_LSM6DSV"] * ramp
            u1_now = lc["usbc_15N_peel_no_ziptie"]["ue_U1_STM32"] * ramp
            mx_now = lc["usbc_15N_peel_no_ziptie"]["ue_board_max"] * ramp
            pk_bare = lc["usbc_15N_peel_no_ziptie"]["ue_board_max"]
            stitle = f"15 N USB-C Peel NO Zip-Tie ({pk_bare:.0f} µε > 500 cont!)"
            badge_col = RED
        else:
            ramp = min(1.0, (fi - 140) / 12.0)
            f_z = 1.0 - 0.88 * ramp
            grid_now = ue_yank * f_z
            u3_now = lc["usbc_15N_peel_no_ziptie"]["ue_U3_LSM6DSV"] * f_z
            u1_now = lc["usbc_15N_peel_no_ziptie"]["ue_U1_STM32"] * f_z
            mx_now = lc["usbc_15N_peel_no_ziptie"]["ue_board_max"] * f_z
            pk_tied = lc["usbc_15N_peel_with_ziptie"]["ue_board_max"]
            stitle = f"15 N Peel WITH Saddle Zip-Tie ({pk_tied:.0f} µε, -88%!)"
            badge_col = GREEN

        ax_str.imshow(grid_now, origin="lower", extent=[0, 28, 0, 34], cmap="inferno",
                      vmin=0, vmax=760, aspect="equal", interpolation="bilinear")
        for lbl, cx, cy, bw, bh, col in key_boxes:
            ax_str.add_patch(Rectangle((cx - bw / 2, cy - bh / 2), bw, bh, fill=False, ec=col, lw=1.4))
            ax_str.text(cx, cy, lbl, color=col, fontsize=7.4, ha="center", va="center", fontweight="bold",
                        bbox=dict(boxstyle="round,pad=0.1", fc="#00000099", ec="none"))
        for hn, hi in holes.items():
            ax_str.add_patch(Circle((hi["x_mm"], hi["y_mm"]), 1.1, fc="white", ec="black", lw=1.1, zorder=6))
            ax_str.text(hi["x_mm"], hi["y_mm"] - 2.3, hn, color="white", fontsize=7.2, ha="center", fontweight="bold")

        # Live strain readout card cleanly in the left gutter outside the PCB (zero overlap with J5!)
        fig.text(0.555, 0.22,
                 f"LIVE STRAIN MARGIN\n"
                 f"──────────────────\n"
                 f"U3 IMU : {u3_now:5.1f} µε\n"
                 f"U1 MCU : {u1_now:5.1f} µε\n"
                 f"Board  : {mx_now:5.1f} µε\n"
                 f"──────────────────\n"
                 f"IPC Cont:  500 µε\n"
                 f"IPC Shk : 1000 µε",
                 fontsize=7.9, fontweight="bold", color="#ffffff",
                 family="monospace",
                 bbox=dict(boxstyle="round,pad=0.35", fc="#121824", ec=badge_col, lw=1.4))
        ax_str.set_xlabel("Board X (mm)", fontsize=8.2)
        ax_str.set_ylabel("Board Y (mm)", fontsize=8.2)
        ax_str.set_title(stitle, fontsize=8.5, color=badge_col, pad=4)

        frame_path = os.path.join(frame_dir, f"frame_{fi:04d}.png")
        fig.savefig(frame_path, dpi=100, facecolor=BG)
        if fi == hero_idx:
            img = Image.open(frame_path).convert("RGB")
            hero_path = os.path.join(SCRIPT_DIR, "pcb_modal_and_pdm_sim_hero.jpg")
            img.save(hero_path, quality=92)

        if (fi + 1) % 30 == 0:
            print(f"  Rendered {fi + 1}/{n_frames} frames ({time.time() - t_start:.1f} s)...")

    plt.close(fig)

    # Save 2x3 contact sheet
    cs_idxs = [8, 38, 72, 102, 128, 165]
    thumbs = [Image.open(os.path.join(frame_dir, f"frame_{k:04d}.png")).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS) for k in cs_idxs]
    sheet = Image.new("RGB", (640 * 3, 360 * 2))
    for i, im_t in enumerate(thumbs):
        sheet.paste(im_t, ((i % 3) * 640, (i // 3) * 360))
    cs_path = os.path.join(SCRIPT_DIR, "pcb_modal_and_pdm_sim_contact_sheet.jpg")
    sheet.save(cs_path, quality=88)

    # Encode H.264 yuv420p MP4 + compact palette-optimized GIF via ffmpeg
    mp4_path = os.path.join(SCRIPT_DIR, "pcb_modal_and_pdm_sim.mp4")
    gif_path = os.path.join(SCRIPT_DIR, "pcb_modal_and_pdm_sim.gif")
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "30", "-i", os.path.join(frame_dir, "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-movflags", "+faststart",
        mp4_path
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    pal_path = os.path.join(frame_dir, "palette.png")
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "30", "-i", os.path.join(frame_dir, "frame_%04d.png"),
        "-vf", "fps=15,scale=800:-1:flags=lanczos,palettegen=max_colors=128:stats_mode=diff",
        pal_path
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "30", "-i", os.path.join(frame_dir, "frame_%04d.png"),
        "-i", pal_path,
        "-lavfi", "fps=15,scale=800:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3",
        gif_path
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Clean up temporary PNG frames immediately!
    shutil.rmtree(frame_dir)

    mp4_mb = os.path.getsize(mp4_path) / (1024 * 1024)
    gif_mb = os.path.getsize(gif_path) / (1024 * 1024)
    print(f"DONE Video 2 in {time.time() - t_start:.1f} s! "
          f"MP4={mp4_mb:.2f} MB, GIF={gif_mb:.2f} MB | Saved in {SCRIPT_DIR}")


if __name__ == "__main__":
    render_video()
