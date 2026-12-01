#!/usr/bin/env python3
"""
Layer 3B (Video 1): Synchronized 3D SO-101 Arm + Amazing Hand + Vibrating Rev-B PCB
Hard Crash Multiphysics Animation (`arm_crash_4tier_sim.mp4` + `.gif` + hero `.jpg`).

Split-screen 1280x720 @ 30 fps (180 frames, 6.0 s):
  - Left-Top:    3D SO-101 5-DoF arm + Amazing Hand + trellis post crashing at 0.35 m/s
                 with dynamic slow-motion (~0.15x bullet-time during 75..135 ms impact!),
                 visible elastic wrist recoil & impact shockwave ring!
  - Left-Bottom: Live 3D zoomed Rev-B PCB (28x34 mm) flexing on its 3 M2 standoffs (H1-H3)
                 driven directly by the 8 coupled Layer-1 FEA modal coordinates q_1..q_8(t)!
  - Right (4x):  Live synchronized scrolling 4-tier sensors on unified TIM2 us clock:
                   1) Tier 2 LSM6DSVETR (7.68 kHz) Accel + <1 ms INT1 latch!
                   2) Tier 3 ZTS6216 (32 kHz) Mic AC waveform
                   3) Tier 1 4x FSR400B (200 Hz) Fingertip Forces
                   4) Tier 4 STS3215 (50 Hz) Servo Current & Following Error (showing 25.5x lag!)

Cleans up all temporary PNG frames immediately after ffmpeg encodes .mp4 and .gif.
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401
from pathlib import Path
from PIL import Image

SCRIPT_DIR = str(Path(__file__).resolve().parent)
sys.path.insert(0, SCRIPT_DIR)
import arm_crash_multiphysics as acm


def build_time_warp_schedule(n_frames=180):
    """Non-uniform TIM2 time schedule (ms) over [30..160 ms]:
      - Frames 0..29   (1.0 s): Approach 35 -> 78 ms (~0.043x? Wait: 43 ms in 1.0 s = 0.043x, smooth!)
      - Frames 30..139 (3.67 s): Ultra-crisp bullet-time impact & ringdown 78 -> 126 ms
                                 (48 ms over 3.67 s -> lets viewer clearly see 0.94 ms INT1
                                  vs 31.7 ms 50 Hz servo latency + 617 Hz PCB vibration!)
      - Frames 140..179 (1.33 s): Post-impact stall/recoil 126 -> 165 ms
    """
    t1 = np.linspace(35.0, 78.0, 30, endpoint=False)
    t2 = np.linspace(78.0, 126.0, 110, endpoint=False)
    t3 = np.linspace(126.0, 165.0, 40)
    t_ms = np.concatenate([t1, t2, t3])
    assert len(t_ms) == n_frames
    return t_ms


def draw_cylinder_3d(ax, p0, p1, color, lw=6.0, alpha=1.0):
    ax.plot([p0[0], p1[0]], [p0[2], p1[2]], [p0[1], p1[1]],
            color=color, lw=lw, solid_capstyle="round", alpha=alpha)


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

    sc = "hard_crash_fingertip"
    m = res[sc]
    t_hit_ms = m["momentum_check"]["t_first_contact_ms"]
    t_int1_ms = m["INT1_trigger_time_ms"]
    t_srv_ms = m["servo_50Hz_detect_time_ms"]

    # Extract time series
    t_imu = ts[f"{sc}__t_imu"] * 1e3
    a_imu = ts[f"{sc}__a_imu"]
    a_dyn = ts[f"{sc}__a_dyn_mag"]
    t_mic = ts[f"{sc}__t_mic"] * 1e3
    mic_ac = ts[f"{sc}__mic_v"] - 1.65
    t_fsr = ts[f"{sc}__t_fsr"] * 1e3
    fsr_f = ts[f"{sc}__fsr_forces"]
    t_srv = ts[f"{sc}__t_servo"] * 1e3
    srv_i = ts[f"{sc}__servo_cur_A"]
    srv_e = ts[f"{sc}__servo_err_deg"]
    t_1k = ts[f"{sc}__t_1k"] * 1e3
    q_1k = ts[f"{sc}__q_1k"]
    xh_1k = ts[f"{sc}__xh_1k"]
    qm_1k = ts[f"{sc}__qm_1k"]
    f_1k = ts[f"{sc}__f_contact_1k"]
    ue_u3_1k = ts[f"{sc}__ue_u3_1k"]
    ue_u1_1k = ts[f"{sc}__ue_u1_1k"]
    n_1k = min(len(t_1k), len(f_1k), len(ue_u3_1k))
    t_1k = t_1k[:n_1k]
    q_1k, xh_1k, qm_1k, f_1k = q_1k[:n_1k], xh_1k[:n_1k], qm_1k[:n_1k], f_1k[:n_1k]
    ue_u3_1k, ue_u1_1k = ue_u3_1k[:n_1k], ue_u1_1k[:n_1k]

    # PCB FEA modes for real-time 3D flexing (subsampled grid for super fast smooth 3D rendering!)
    pcb_xs = fields["pcb_xs_mm"][::3]
    pcb_ys = fields["pcb_ys_mm"][::3]
    PX, PY = np.meshgrid(pcb_xs, pcb_ys)
    cpl_modes_sub = fields["pcb_cpl_modes_w"][:, ::3, ::3]
    cpl_modes_sub = np.where(np.isnan(cpl_modes_sub), 0.0, cpl_modes_sub)
    holes = db["mounting_holes"]

    # Post position in world (Three.js Y-up, +X forward toward post)
    fk0 = acm.so101_fk(q_1k[0])
    x_post = float(xh_1k[int(round(t_hit_ms))][0]) + 0.004  # Steel post front surface

    # Frame directory
    frame_dir = os.path.join(SCRIPT_DIR, "_tmp_frames_crash")
    if os.path.exists(frame_dir):
        shutil.rmtree(frame_dir)
    os.makedirs(frame_dir)

    n_frames = 180
    t_sched = build_time_warp_schedule(n_frames)

    # Dark telemetry styling
    BG = "#0c1018"
    PANEL = "#121824"
    GRID_C = "#253046"
    TXT = "#e6edf3"
    CYAN = "#00e5ff"
    GREEN = "#2ee68a"
    AMBER = "#ffb703"
    RED = "#ff3b5c"
    PURPLE = "#c77dff"

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "text.color": TXT,
        "axes.labelcolor": TXT,
        "xtick.color": "#9fb0c8",
        "ytick.color": "#9fb0c8",
        "axes.edgecolor": "#30405c",
    })

    # Precompute standoff-plane-subtracted pure PCB bending field for each coupled FEA mode!
    # So viewer sees BOTH realistic saddle bounce AND dramatic pure FR-4 bending relative to H1-H3!
    ix_h1, iy_h1 = int(np.argmin(np.abs(pcb_xs - 5.0))),  int(np.argmin(np.abs(pcb_ys - 30.0)))
    ix_h2, iy_h2 = int(np.argmin(np.abs(pcb_xs - 23.0))), int(np.argmin(np.abs(pcb_ys - 30.0)))
    ix_h3, iy_h3 = int(np.argmin(np.abs(pcb_xs - 23.0))), int(np.argmin(np.abs(pcb_ys - 4.0)))
    cpl_bend_sub = np.zeros_like(cpl_modes_sub)
    cpl_bounce = np.zeros(cpl_modes_sub.shape[0])
    for km in range(cpl_modes_sub.shape[0]):
        wm = cpl_modes_sub[km]
        wh1, wh2, wh3 = wm[iy_h1, ix_h1], wm[iy_h2, ix_h2], wm[iy_h3, ix_h3]
        a_p = (wh2 - wh1) / (pcb_xs[ix_h2] - pcb_xs[ix_h1])
        b_p = (wh2 - wh3) / (pcb_ys[iy_h2] - pcb_ys[iy_h3])
        c_p = wh2 - a_p * pcb_xs[ix_h2] - b_p * pcb_ys[iy_h2]
        w_plane = a_p * PX + b_p * PY + c_p
        cpl_bend_sub[km] = wm - w_plane
        cpl_bounce[km] = (wh1 + wh2 + wh3) / 3.0

    # Normalize bending scale so peak impact bends visibly to ~+/-2.3 mm visual amplitude!
    w_bend_peak = 0.0
    w_bounce_peak = 0.0
    for idx_t in range(len(t_1k)):
        wb = np.tensordot(qm_1k[idx_t], cpl_bend_sub, axes=([0], [0]))
        w_bend_peak = max(w_bend_peak, float(np.max(np.abs(wb))))
        w_bounce_peak = max(w_bounce_peak, abs(float(np.dot(qm_1k[idx_t], cpl_bounce))))
    vis_bend_scale = 2.35 / max(1e-12, w_bend_peak)
    vis_bounce_scale = 0.55 / max(1e-12, w_bounce_peak)

    # Hero frame index: peak bending & peak IMU impact right after INT1 triggers (~85.0 ms)
    t_peak_bend = float(t_1k[np.argmax(ue_u1_1k)])
    hero_idx = int(np.argmin(np.abs(t_sched - max(t_int1_ms + 1.2, t_peak_bend))))

    fig = plt.figure(figsize=(12.8, 7.2), dpi=100, facecolor=BG)
    gs = gridspec.GridSpec(4, 2, width_ratios=[1.08, 1.0], height_ratios=[1, 1, 1, 1],
                           left=0.04, right=0.97, top=0.875, bottom=0.07, hspace=0.34, wspace=0.16)
    ax_arm = fig.add_subplot(gs[0:2, 0], projection="3d", facecolor=PANEL)
    ax_pcb = fig.add_subplot(gs[2:4, 0], projection="3d", facecolor=PANEL)
    ax_s = [fig.add_subplot(gs[r, 1], facecolor=PANEL) for r in range(4)]

    # Pre-downsample mic for clean envelope drawing inside window
    t_mic_d = t_mic[::4]
    mic_d = mic_ac[::4]

    print(f"Rendering {n_frames} frames (1280x720) for arm_crash_4tier_sim...")
    for fi_idx, t_now in enumerate(t_sched):
        # Interpolate 1 kHz arm/PCB state
        idx_f = np.clip(t_now, t_1k[0], t_1k[-1])
        i0 = min(len(t_1k) - 2, int(np.searchsorted(t_1k, idx_f, side="right") - 1))
        i0 = max(0, i0)
        frac = (idx_f - t_1k[i0]) / max(1e-9, t_1k[i0 + 1] - t_1k[i0])
        q_now = q_1k[i0] * (1.0 - frac) + q_1k[i0 + 1] * frac
        xh_now = xh_1k[i0] * (1.0 - frac) + xh_1k[i0 + 1] * frac
        qm_now = qm_1k[i0] * (1.0 - frac) + qm_1k[i0 + 1] * frac
        f_now = float(np.linalg.norm(f_1k[i0] * (1.0 - frac) + f_1k[i0 + 1] * frac))
        ue3_now = float(ue_u3_1k[i0] * (1.0 - frac) + ue_u3_1k[i0 + 1] * frac)
        ue1_now = float(ue_u1_1k[i0] * (1.0 - frac) + ue_u1_1k[i0 + 1] * frac)

        # Flags
        is_hit = t_now >= t_hit_ms
        is_int1 = t_now >= t_int1_ms
        is_srv = t_now >= t_srv_ms
        is_slow = (78.0 <= t_now <= 126.0)

        # ---- Top HUD Banner (Zero Overlap!) ----
        fig.texts.clear()
        fig.text(0.035, 0.953, "SO-101 ARM + AMAZING HAND + REV-B PCB — 32 kHz HARD-CRASH SIM",
                 fontsize=11.3, fontweight="bold", color="#ffffff")
        spd_lbl = "0.15× IMPACT BULLET-TIME" if is_slow else "APPROACH / POST-IMPACT"
        spd_col = AMBER if is_slow else "#8ab4f8"
        fig.text(0.035, 0.912, f"TIM2: {int(t_now*1000):7,d} µs  |  {spd_lbl}  |  F_contact: {f_now:4.1f} N  |  "
                               f"PCB Strain: U3={ue3_now:4.1f} µε, U1={ue1_now:4.1f} µε (IPC 1000 µε)",
                 fontsize=8.9, fontweight="bold", color=spd_col)

        # Live Status Pills cleanly on top-right row (zero overlap with subtitle!)
        if is_int1:
            fig.text(0.585, 0.950, f" ● INT1 LATCHED (+{m['INT1_latency_ms']:.2f} ms!) ",
                     fontsize=8.9, fontweight="bold", color="#ffffff",
                     bbox=dict(boxstyle="round,pad=0.28", fc="#d6002f", ec="#ff758f", lw=1.5))
        else:
            fig.text(0.585, 0.950, " ○ TIER 2 INT1 ARMED (4.0 g) ",
                     fontsize=8.9, fontweight="bold", color="#b0f2c2",
                     bbox=dict(boxstyle="round,pad=0.28", fc="#113322", ec="#2ee68a", lw=1.2))

        if is_srv:
            fig.text(0.798, 0.950, f" ● 50Hz SERVO (+{m['servo_50Hz_latency_ms']:.1f} ms) ",
                     fontsize=8.7, fontweight="bold", color="#ffffff",
                     bbox=dict(boxstyle="round,pad=0.28", fc="#7b2cbf", ec="#e0aaff", lw=1.3))
        else:
            fig.text(0.798, 0.950, " ○ 50Hz SERVO: BLIND " if is_int1 else " ○ 50Hz SERVO: NOMINAL ",
                     fontsize=8.7, fontweight="bold", color=AMBER if is_int1 else "#9fb0c8",
                     bbox=dict(boxstyle="round,pad=0.28", fc="#241c14" if is_int1 else "#1c2433",
                               ec=AMBER if is_int1 else "#4a5d7c", lw=1.2))

        # ---- Panel 1 (Left-Top): 3D SO-101 Arm + Amazing Hand + Trellis Post ----
        ax_arm.cla()
        ax_arm.set_facecolor(PANEL)
        fk = acm.so101_fk(q_now)
        pts = fk["joint_origins"]  # (6, 3) in Three.js Y-up (+X fwd, +Y up, +Z lateral)
        # Elastic deflection of hand relative to rigid arm tip (visibly exaggerated 10x so viewer sees wrist flex!)
        defl = (xh_now - fk["tip_pos"]) * 10.0
        wrist_vis = fk["wrist_pos"] + defl * 0.45
        palm_vis = fk["palm_pos"] + defl * 0.85
        tip_vis = fk["tip_pos"] + defl
        pcb_vis = fk["pcb_pos"] + defl * 0.85

        # Draw ground base pad
        gx, gz = np.meshgrid(np.linspace(-0.08, 0.46, 6), np.linspace(-0.14, 0.14, 4))
        ax_arm.plot_wireframe(gx, gz, np.zeros_like(gx), color="#1f2a3d", lw=0.7, alpha=0.6)

        # Draw solid steel/cedar trellis post (vertical cylinder along +Y at x = x_post + 0.018)
        xp_c = x_post + 0.016
        theta_p = np.linspace(0, 2 * math.pi, 18)
        y_p = np.linspace(0.0, 0.28, 8)
        TH, YP = np.meshgrid(theta_p, y_p)
        XP = xp_c + 0.016 * np.cos(TH)
        ZP = -0.025 + 0.016 * np.sin(TH)
        post_col = "#ff5566" if f_now > 5.0 else "#8b5a2b"
        ax_arm.plot_surface(XP, ZP, YP, color=post_col, alpha=0.88, edgecolor="#3d2817", lw=0.3)
        ax_arm.text(xp_c, -0.025, 0.295, "SOLID TRELLIS POST", color="#ffbe86", fontsize=7.8,
                    ha="center", fontweight="bold")

        # Draw SO-101 5-DoF links (dark slate metallic + glowing joint hubs)
        link_cols = ["#4a5568", "#5a6880", "#6c7d99", "#8395b2", "#9fb0cc"]
        for li in range(5):
            draw_cylinder_3d(ax_arm, pts[li], pts[li + 1], link_cols[li], lw=7.0 - 0.5 * li)
        draw_cylinder_3d(ax_arm, pts[5], wrist_vis, "#cbd5e1", lw=6.0)
        # Joint servo dots (STS3215)
        ax_arm.scatter(pts[1:, 0], pts[1:, 2], pts[1:, 1], color=AMBER if is_srv else "#e2e8f0",
                       s=44, edgecolors="#111", zorder=10)

        # Amazing Hand palm + 4 teal TPU fingers
        draw_cylinder_3d(ax_arm, wrist_vis, palm_vis, "#2b394f", lw=9.0)
        lat = fk["lateral_dir"]
        dor = fk["dorsal_normal"]
        fwd = fk["forward_dir"]
        for f_off, f_idx in [(-0.024, 0), (-0.008, 1), (0.008, 2), (0.024, 3)]:
            kn = palm_vis + lat * f_off + fwd * 0.018
            f_tip = tip_vis + lat * (f_off * 0.75) - dor * (0.012 if f_idx == 0 else 0.0)
            f_col = RED if (f_now > 8.0 and f_idx in (1, 2)) else "#14b8a6"
            draw_cylinder_3d(ax_arm, kn, f_tip, f_col, lw=3.8)

        # Glowing Rev-B PCB mounted on dorsal saddle above palm!
        pcb_col = RED if is_int1 else GREEN
        ax_arm.scatter([pcb_vis[0]], [pcb_vis[2]], [pcb_vis[1]], color=pcb_col,
                       s=115, marker="s", edgecolors="#ffffff", lw=1.2, zorder=15)
        ax_arm.text(pcb_vis[0] - 0.085, pcb_vis[2] - 0.02, pcb_vis[1] + 0.035, "Rev-B PCB\n(U3 IMU)",
                    color=pcb_col, fontsize=7.6, fontweight="bold", ha="center")

        # Expanding shockwave ring during contact!
        if is_hit and (t_now - t_hit_ms) < 28.0:
            r_ring = 0.008 + 0.0022 * (t_now - t_hit_ms)
            a_ring = max(0.0, 1.0 - (t_now - t_hit_ms) / 28.0)
            th_r = np.linspace(0, 2 * math.pi, 32)
            ax_arm.plot(np.full_like(th_r, x_post), tip_vis[2] + r_ring * np.cos(th_r),
                        tip_vis[1] + r_ring * np.sin(th_r), color=RED, lw=2.4, alpha=a_ring)

        ax_arm.set_xlim(-0.05, 0.44)
        ax_arm.set_ylim(-0.14, 0.14)
        ax_arm.set_zlim(0.0, 0.30)
        ax_arm.set_xlabel("X Reach (m)", fontsize=7.6, labelpad=1)
        ax_arm.set_ylabel("Z Lat (m)", fontsize=7.6, labelpad=1)
        ax_arm.set_zlabel("Y Up (m)", fontsize=7.6, labelpad=1)
        ax_arm.tick_params(labelsize=6.8, pad=0)
        ax_arm.xaxis.pane.fill = ax_arm.yaxis.pane.fill = ax_arm.zaxis.pane.fill = False
        ax_arm.grid(True, color=GRID_C, alpha=0.4)
        ax_arm.view_init(elev=19, azim=-58 + 5.0 * math.sin(fi_idx / 45.0))
        ax_arm.set_title("3D SO-101 Arm + Amazing Hand Crashing Into Solid Post (0.35 m/s)",
                         fontsize=9.3, color="#ffffff", pad=2)

        # ---- Panel 2 (Left-Bottom): Live Vibrating 3D Rev-B PCB Bending on 3 M2 Standoffs ----
        ax_pcb.cla()
        ax_pcb.set_facecolor(PANEL)
        W_bend = np.tensordot(qm_now, cpl_bend_sub, axes=([0], [0])) * vis_bend_scale
        z_bounce = float(np.dot(qm_now, cpl_bounce)) * vis_bounce_scale
        W_live = W_bend + z_bounce
        # Color strictly by relative bending flex W_bend so red/blue strain lobes pop vividly!
        norm_c = plt.Normalize(vmin=-1.8, vmax=1.8)
        fcolors = plt.cm.coolwarm(norm_c(W_bend))
        ax_pcb.plot_surface(PX, PY, W_live, facecolors=fcolors,
                            linewidth=0.28, edgecolor="#1c2536", alpha=0.95, antialiased=True, shade=False)
        # Draw 3 M2 standoffs (H1, H2, H3) anchored on moving PETG saddle base!
        for hn, hi in holes.items():
            hx, hy = hi["x_mm"], hi["y_mm"]
            ax_pcb.plot([hx, hx], [hy, hy], [-2.5, z_bounce + 0.35], color="#facc15", lw=2.8)
            ax_pcb.scatter([hx], [hy], [z_bounce + 0.38], color="#facc15", edgecolors="#000", s=34, zorder=12)
        # Mark U3 (LSM6DSVETR) & U1 (STM32G431) & J5 on the live flexing board!
        ix3 = int(np.argmin(np.abs(pcb_xs - 10.0)))
        iy3 = int(np.argmin(np.abs(pcb_ys - 31.1)))
        ax_pcb.scatter([10.0], [31.1], [W_live[iy3, ix3] + 0.32],
                       color=RED if is_int1 else GREEN, edgecolors="#fff", s=65, marker="^", zorder=15)
        ax_pcb.text(10.0, 31.1, W_live[iy3, ix3] + 0.95, "U3 IMU", color=RED if is_int1 else GREEN,
                    fontsize=7.6, fontweight="bold", ha="center")
        ix1 = int(np.argmin(np.abs(pcb_xs - 14.0)))
        iy1 = int(np.argmin(np.abs(pcb_ys - 22.4)))
        ax_pcb.scatter([14.0], [22.4], [W_live[iy1, ix1] + 0.32],
                       color=CYAN, edgecolors="#fff", s=68, marker="s", zorder=14)
        ax_pcb.text(14.0, 22.4, W_live[iy1, ix1] + 0.95, "U1 STM32", color=CYAN, fontsize=7.4, ha="center")
        ix5 = int(np.argmin(np.abs(pcb_xs - 14.0)))
        iy5 = int(np.argmin(np.abs(pcb_ys - 4.7)))
        ax_pcb.text(14.0, 4.7, W_live[iy5, ix5] + 0.85, "J5 USB-C", color="#fbbf24", fontsize=7.0, ha="center")

        ax_pcb.set_xlim(0, 28)
        ax_pcb.set_ylim(0, 34)
        ax_pcb.set_zlim(-2.8, 2.8)
        ax_pcb.set_xlabel("PCB X (mm)", fontsize=7.5, labelpad=1)
        ax_pcb.set_ylabel("PCB Y (mm)", fontsize=7.5, labelpad=1)
        ax_pcb.set_zlabel("Flex (exag.)", fontsize=7.5, labelpad=1)
        ax_pcb.tick_params(labelsize=6.8, pad=0)
        ax_pcb.xaxis.pane.fill = ax_pcb.yaxis.pane.fill = ax_pcb.zaxis.pane.fill = False
        ax_pcb.view_init(elev=27, azim=-48)
        ax_pcb.set_box_aspect((28, 34, 15))
        ax_pcb.set_title("Live Rev-B PCB 8-Mode FEA Flex on 3× M2 Standoffs (617 Hz Saddle + 2036 Hz PCB)",
                         fontsize=9.0, color="#ffffff", pad=2)

        # ---- Right Panels (4 Synchronized Live Scrolling 4-Tier Sensors) ----
        t_win_lo, t_win_hi = 65.0, 155.0

        # Strip 0: Tier 2 LSM6DSVETR Accel
        ax = ax_s[0]
        ax.cla()
        ax.set_facecolor(PANEL)
        m_i = t_imu <= t_now
        ax.plot(t_imu[m_i], a_imu[m_i, 1], color=CYAN, lw=1.0, alpha=0.7, label="ay (fwd)")
        ax.plot(t_imu[m_i], a_imu[m_i, 2] - 1.0, color=GREEN, lw=1.0, alpha=0.75, label="az-1g (dorsal)")
        ax.plot(t_imu[m_i], a_dyn[m_i], color=RED, lw=1.9, label="|a_dyn|")
        ax.axhline(4.0, color=AMBER, lw=1.1, ls="--", label="INT1 4g")
        if is_int1:
            ax.axvline(t_int1_ms, color=RED, lw=1.6, ls="-.")
            ax.text(t_int1_ms + 1.5, 13.5, f"INT1 +{m['INT1_latency_ms']:.2f} ms",
                    color=RED, fontsize=7.6, fontweight="bold")
        ax.axvline(t_now, color="#ffffff", lw=1.0, alpha=0.7)
        ax.set_xlim(t_win_lo, t_win_hi)
        ax.set_ylim(-6, 17.5)
        ax.set_ylabel("IMU (g)", fontsize=8.2)
        ax.set_title("Tier 2: LSM6DSVETR 3-Axis Accel (7.68 kHz ODR)", fontsize=8.8, color="#fff", pad=2)
        ax.grid(True, color=GRID_C, ls="--", alpha=0.5)
        ax.legend(loc="upper right", fontsize=6.6, ncol=2, facecolor=BG, edgecolor=GRID_C)
        ax.tick_params(labelbottom=False, labelsize=7.5)

        # Strip 1: Tier 3 ZTS6216 Mic (32 kHz)
        ax = ax_s[1]
        ax.cla()
        ax.set_facecolor(PANEL)
        m_m = t_mic_d <= t_now
        ax.plot(t_mic_d[m_m], mic_d[m_m], color=CYAN, lw=0.9, label="ZTS6216 → OPAMP3 (-31×)")
        if is_int1:
            ax.axvline(t_int1_ms, color=RED, lw=1.3, ls="-.", alpha=0.8)
        ax.axvline(t_now, color="#ffffff", lw=1.0, alpha=0.7)
        ax.set_xlim(t_win_lo, t_win_hi)
        ax.set_ylim(-0.35, 0.35)
        ax.set_ylabel("Mic (V)", fontsize=8.2)
        ax.set_title("Tier 3: ZTS6216 Acoustic Transient (32 kHz ADC2)", fontsize=8.8, color="#fff", pad=2)
        ax.grid(True, color=GRID_C, ls="--", alpha=0.5)
        ax.legend(loc="upper right", fontsize=6.8, facecolor=BG, edgecolor=GRID_C)
        ax.tick_params(labelbottom=False, labelsize=7.5)

        # Strip 2: Tier 1 4x FSR400B (200 Hz)
        ax = ax_s[2]
        ax.cla()
        ax.set_facecolor(PANEL)
        m_f = t_fsr <= t_now
        f_cols = [GREEN, AMBER, CYAN, "#f472b6"]
        for k_f, nm_f in enumerate(["F1", "F2", "F3", "F4"]):
            ax.plot(t_fsr[m_f], fsr_f[m_f, k_f], color=f_cols[k_f], lw=1.6, marker=".", ms=3, label=nm_f)
        if is_int1:
            ax.axvline(t_int1_ms, color=RED, lw=1.3, ls="-.", alpha=0.8)
        ax.axvline(t_now, color="#ffffff", lw=1.0, alpha=0.7)
        ax.set_xlim(t_win_lo, t_win_hi)
        ax.set_ylim(-2, 37)
        ax.set_ylabel("FSR (N)", fontsize=8.2)
        ax.set_title("Tier 1: 4× FSR400B Fingertip Contact Force (200 Hz ADC1)", fontsize=8.8, color="#fff", pad=2)
        ax.grid(True, color=GRID_C, ls="--", alpha=0.5)
        ax.legend(loc="upper right", fontsize=6.6, ncol=4, facecolor=BG, edgecolor=GRID_C)
        ax.tick_params(labelbottom=False, labelsize=7.5)

        # Strip 3: Tier 4 STS3215 Servo Bus (50 Hz)
        ax = ax_s[3]
        ax.cla()
        ax.set_facecolor(PANEL)
        m_s = t_srv <= t_now
        if np.any(m_s):
            ts_vis = np.append(t_srv[m_s], t_now)
            si_vis = np.append(srv_i[m_s], srv_i[m_s][-1])
            se_vis = np.append(srv_e[m_s], srv_e[m_s][-1])
            ax.step(ts_vis, si_vis, where="post", color=PURPLE, lw=2.0, label="Current (A)")
            ax.step(ts_vis, se_vis / 4.0, where="post", color=AMBER, lw=1.5, ls="--", label="Err (° / 4)")
        ax.axhline(1.10, color=PURPLE, lw=1.0, ls=":", label="1.1 A thresh")
        if is_int1:
            ax.axvline(t_int1_ms, color=RED, lw=1.3, ls="-.", alpha=0.8)
        if is_srv:
            ax.axvline(t_srv_ms, color=PURPLE, lw=1.7, ls="--")
            ax.text(t_srv_ms + 1.5, 1.85, f"50 Hz Detect\n+{m['servo_50Hz_latency_ms']:.1f} ms!",
                    color="#e0aaff", fontsize=7.5, fontweight="bold")
        ax.axvline(t_now, color="#ffffff", lw=1.0, alpha=0.7)
        ax.set_xlim(t_win_lo, t_win_hi)
        ax.set_ylim(-0.1, 2.55)
        ax.set_ylabel("Servo (A)", fontsize=8.2)
        ax.set_xlabel("Unified TIM2 Timestamp (ms)", fontsize=8.4)
        ax.set_title(f"Tier 4: STS3215 Servo Telemetry (50 Hz Bus — {m['latency_speedup_x']:.1f}× Slower Than INT1!)",
                     fontsize=8.8, color="#fff", pad=2)
        ax.grid(True, color=GRID_C, ls="--", alpha=0.5)
        ax.legend(loc="upper left", fontsize=6.6, ncol=3, facecolor=BG, edgecolor=GRID_C)
        ax.tick_params(labelsize=7.5)

        frame_path = os.path.join(frame_dir, f"frame_{fi_idx:04d}.png")
        fig.savefig(frame_path, dpi=100, facecolor=BG)
        if fi_idx == hero_idx:
            # Save crisp Hero JPG poster
            img = Image.open(frame_path).convert("RGB")
            hero_path = os.path.join(SCRIPT_DIR, "arm_crash_4tier_sim_hero.jpg")
            img.save(hero_path, quality=92)

        if (fi_idx + 1) % 30 == 0:
            print(f"  Rendered {fi_idx + 1}/{n_frames} frames ({time.time() - t_start:.1f} s)...")

    plt.close(fig)

    # Save 2x3 visual verification contact sheet BEFORE deleting frames!
    cs_idxs = [10, 35, 52, 85, 120, 165]
    thumbs = [Image.open(os.path.join(frame_dir, f"frame_{k:04d}.png")).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS) for k in cs_idxs]
    sheet = Image.new("RGB", (640 * 3, 360 * 2))
    for i, im_t in enumerate(thumbs):
        sheet.paste(im_t, ((i % 3) * 640, (i // 3) * 360))
    cs_path = os.path.join(SCRIPT_DIR, "arm_crash_4tier_sim_contact_sheet.jpg")
    sheet.save(cs_path, quality=88)

    # Encode H.264 yuv420p MP4 + compact palette-optimized GIF via ffmpeg
    mp4_path = os.path.join(SCRIPT_DIR, "arm_crash_4tier_sim.mp4")
    gif_path = os.path.join(SCRIPT_DIR, "arm_crash_4tier_sim.gif")
    subprocess.run([
        "ffmpeg", "-y", "-framerate", "30", "-i", os.path.join(frame_dir, "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-movflags", "+faststart",
        mp4_path
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    # Compact inline GIF (800px wide, 15 fps, 2-pass palettegen -> super crisp & < 3 MB!)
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

    # Clean up temporary PNG frames immediately (disk discipline!)
    shutil.rmtree(frame_dir)

    mp4_mb = os.path.getsize(mp4_path) / (1024 * 1024)
    gif_mb = os.path.getsize(gif_path) / (1024 * 1024)
    print(f"DONE Video 1 in {time.time() - t_start:.1f} s! "
          f"MP4={mp4_mb:.2f} MB, GIF={gif_mb:.2f} MB | Saved in {SCRIPT_DIR}")


if __name__ == "__main__":
    render_video()
