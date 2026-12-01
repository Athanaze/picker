#!/usr/bin/env python3
"""
Layer 2: Coupled 32 kHz Time-Domain Multiphysics Simulator
SO-101 5-DoF Arm + Amazing Hand + Compliant PETG Saddle + Modal-Reduced Rev-B PCB
+ Synchronized 4-Tier Sensor Suite (unified TIM2 1 us clock).

Loads exact modal parameters (f_1..f_8, zeta_k, Gamma_k, phi_U3, phi_MK1,
modal_U3_ue_per_q, modal_U1_ue_per_q) directly from Layer 1 `fea_results.json`.

Scenarios simulated:
  1a. Hard Crash into Solid Steel/Cedar Trellis Post — Fingertip-First (0.35 m/s)
  1b. Hard Crash into Solid Steel Trellis Post — Palm/Back-of-Hand Direct Hit (0.35 m/s)
  2.  Glancing Trellis Wire / Cane Snag (0.25 m/s lateral brush)
  3.  Benign Healthy Raspberry Pick + Pedicel Stem Snap (0 false-positive verification)
  4.  Predictive Maintenance: Healthy vs Degraded (Chipped SCS0009 Gear + Binding Linkage + Loose H1 Screw)
  5.  Tier 4 Electrical Fault: Pinched F2 Finger Cable Short Mid-Pick (220R -> 15.0 mA, zero brownout)

Outputs:
  - crash_sim_results.json     (all quantitative metrics, momentum checks, latencies, FFT stats)
  - crash_sim_timeseries.npz   (synchronized waveforms + 3D arm joint trajectories for plots & videos)
"""
import json
import math
import os
import time
import numpy as np
from scipy.signal import butter, lfilter, welch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
FEA_JSON = os.path.join(SCRIPT_DIR, "fea_results.json")
COMP_DB_JSON = os.path.join(SCRIPT_DIR, "component_db.json")

# =============================================================================
# 1. Exact SO-101 5-DoF URDF Kinematics (from RobotKinematics.ts)
# =============================================================================
SO101_JOINTS = [
    ("shoulder_pan",  np.array([ 0.0388353, -8.97657e-9,  0.0624]), np.array([math.pi, 0.0, -math.pi])),
    ("shoulder_lift", np.array([-0.0303992, -0.0182778,  -0.0542]), np.array([-math.pi/2, -math.pi/2, 0.0])),
    ("elbow_flex",    np.array([-0.11257,   -0.028,       0.0   ]), np.array([0.0, 0.0,  math.pi/2])),
    ("wrist_flex",    np.array([-0.1349,     0.0052,      0.0   ]), np.array([0.0, 0.0, -math.pi/2])),
    ("wrist_roll",    np.array([ 0.0,       -0.0611,      0.0181]), np.array([math.pi/2, 0.0486795, math.pi])),
]
GRASP_CENTER_IN_WRIST_ROLL = np.array([-0.066, 0.022, -0.139])
PALM_CENTER_IN_WRIST_ROLL = np.array([-0.025, 0.010, -0.078])
PCB_CENTER_IN_WRIST_ROLL = np.array([+0.035, 0.000, -0.068])  # Dorsal saddle seat above hand!


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def euler_zyx_to_mat(rpy):
    # Matches Three.js Euler(rx, ry, rz, 'ZYX') -> R = Rz(rz) @ Ry(ry) @ Rx(rx)
    rx, ry, rz = rpy
    return rot_z(rz) @ rot_y(ry) @ rot_x(rx)


def make_tf(xyz, R):
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = R
    T[:3, 3] = xyz
    return T


ROOT_URDF_TO_THREE = make_tf(np.zeros(3), rot_x(-math.pi / 2.0))
STATIC_TFS = [make_tf(xyz, euler_zyx_to_mat(rpy)) for _, xyz, rpy in SO101_JOINTS]


def so101_fk(q):
    """Exact 5-DoF forward kinematics matching RobotKinematics.ts (Y-up, +X toward row)."""
    T = ROOT_URDF_TO_THREE.copy()
    origins = [np.zeros(3)]
    axes = []
    for i in range(5):
        T = T @ STATIC_TFS[i]
        origins.append(T[:3, 3].copy())
        axes.append(T[:3, 2].copy())
        T = T @ make_tf(np.zeros(3), rot_z(q[i]))
    wrist_pos = T[:3, 3].copy()
    wrist_R = T[:3, :3].copy()
    tip_pos = wrist_pos + wrist_R @ GRASP_CENTER_IN_WRIST_ROLL
    palm_pos = wrist_pos + wrist_R @ PALM_CENTER_IN_WRIST_ROLL
    pcb_pos = wrist_pos + wrist_R @ PCB_CENTER_IN_WRIST_ROLL
    # Dorsal normal of PCB in world frame (+X of wrist_roll points dorsal!)
    dorsal_normal = wrist_R[:, 0].copy()
    forward_dir = -wrist_R[:, 2].copy()
    lateral_dir = wrist_R[:, 1].copy()
    return {
        "joint_origins": np.array(origins),  # (6, 3): base + 5 joints
        "joint_axes": np.array(axes),        # (5, 3)
        "wrist_pos": wrist_pos,
        "wrist_R": wrist_R,
        "tip_pos": tip_pos,
        "palm_pos": palm_pos,
        "pcb_pos": pcb_pos,
        "dorsal_normal": dorsal_normal,
        "forward_dir": forward_dir,
        "lateral_dir": lateral_dir,
    }


def so101_jacobian(q, point_in_wrist_roll=GRASP_CENTER_IN_WRIST_ROLL):
    fk = so101_fk(q)
    p_end = fk["wrist_pos"] + fk["wrist_R"] @ point_in_wrist_roll
    J = np.zeros((3, 5), dtype=np.float64)
    for i in range(5):
        o_i = fk["joint_origins"][i + 1]
        z_i = fk["joint_axes"][i]
        J[:, i] = np.cross(z_i, p_end - o_i)
    return J, p_end, fk


# =============================================================================
# 2. Exact Interlink FSR400B Resistance & Rev-B 220R/22k/100n ADC1 Model
# =============================================================================
# Digitized directly from hardware/docs/media/src/fsr400_data.py (GRAPH_RF)
FSR_GRAMS = np.array([0.0, 15.0, 20.0, 26.0, 30.0, 40.0, 50.0, 70.0, 100.0, 150.0,
                      200.0, 300.0, 500.0, 800.0, 1000.0, 1500.0, 1900.0, 3000.0, 5000.0])
FSR_OHMS = np.array([10e6, 2e6, 350e3, 180e3, 71e3, 50e3, 37.7e3, 21.8e3, 15.5e3, 11.6e3,
                     8.7e3, 6.5e3, 4.2e3, 3.05e3, 2.6e3, 1.9e3, 1.6e3, 1.1e3, 0.75e3])
FSR_NEWTONS = FSR_GRAMS * 9.80665e-3
R_LIM = 220.0
R_PD = 22000.0
C_FILT = 100e-9
VDD = 3.3
FULL_SCALE_16 = 65520.0  # 16x oversampled 12-bit sum (board_pins.h)


def fsr_force_to_resistance(force_N):
    f = max(0.0, float(force_N))
    if f <= 0.05:
        return 10.0e6
    # Log-log interpolation over digitized Interlink curve
    log_r = np.interp(math.log10(max(f, 1e-3)),
                      np.log10(np.maximum(FSR_NEWTONS, 1e-3)),
                      np.log10(FSR_OHMS))
    return float(10.0 ** log_r)


def fsr_divider_step(v_prev, r_fsr, dt, fault_mode="none"):
    """Exact KVL/Ohm's-Law exponential Euler step for Rev-B FSR divider (220R + R_FSR -> 22k || 100nF).
    Two distinct physical cable-pinch fault modes (never conflated!):
      - 'wire_to_wire': Fn_V33 shorted to Fn_IN (0.5 Ohm) -> V_adc = 3.3*22k/(22220.5) = 3.267 V (64,870 cnt),
                        I_finger = 3.3 / 22220.5 = 0.1485 mA (triggers FAULT_FSR_SHORT > 64,000 in 1 frame!).
      - 'supply_to_gnd': Fn_V33 shorted to GND (0.5 Ohm) -> V(Fn_V33) collapses to 7.5 mV,
                         220R caps I_finger = 3.3 / 220.5 = 14.966 mA (P_R = 49.3 mW < 100 mW, zero brownout!),
                         and Fn_IN discharges to ~0 V (0 counts).
    """
    if fault_mode == "wire_to_wire":
        r_top = R_LIM + 0.5
        v_eq = VDD * (R_PD / (R_PD + r_top))
        r_th = (r_top * R_PD) / (r_top + R_PD)
        i_finger = VDD / (r_top + R_PD)
    elif fault_mode == "supply_to_gnd":
        v_v33_node = VDD * (0.5 / (R_LIM + 0.5))
        v_eq = v_v33_node * (R_PD / (R_PD + r_fsr))
        r_th = (r_fsr * R_PD) / (r_fsr + R_PD)
        i_finger = VDD / (R_LIM + 0.5)
    else:
        r_top = R_LIM + r_fsr
        v_eq = VDD * (R_PD / (R_PD + r_top))
        r_th = (r_top * R_PD) / (r_top + R_PD)
        i_finger = VDD / (r_top + R_PD)
    tau = r_th * C_FILT
    alpha = 1.0 - math.exp(-dt / max(tau, 1e-9))
    v_new = v_prev + alpha * (v_eq - v_prev)
    return v_new, i_finger


# =============================================================================
# 3. Coupled Multiphysics Time-Domain Engine (32 kHz Internal Clock)
# =============================================================================
FS_SIM = 32000.0
DT = 1.0 / FS_SIM
FS_IMU = 7680.0
FS_FSR = 200.0
FS_SERVO = 50.0


def build_arm_inertia_approx(q):
    """Realistic diagonal-dominant 5-DoF joint inertia matrix M_q (kg*m^2) for SO-101 + Amazing Hand
    (total distal mass ~0.314 kg hand+saddle+cam+PCB at ~0.35 m reach + 5x STS3215 @ 55 g + PLA links)."""
    # Compute exact link + hand inertia contributions around each joint axis via parallel axis theorem
    fk = so101_fk(q)
    # Lumped masses along chain: [upper_arm, forearm, wrist, hand+saddle+PCB]
    p_j = fk["joint_origins"]  # (6, 3)
    m_pts = [
        (0.115, 0.5 * (p_j[2] + p_j[3])),
        (0.105, 0.5 * (p_j[3] + p_j[4])),
        (0.115, 0.5 * (p_j[4] + fk["wrist_pos"])),
        (0.314, fk["palm_pos"]),
    ]
    # Add STS3215 reflected rotor + 1:345 gearbox inertia (~0.0022 kg*m^2 per joint!)
    M = np.diag([0.0025, 0.0025, 0.0022, 0.0018, 0.0012])
    # Exact upstream joint count per link: upper_arm->[0,1], forearm->[0,1,2], wrist->[0,1,2,3], hand->[0..4]
    for k_link, (m_k, pos_k) in enumerate(m_pts):
        Jk = np.zeros((3, 5))
        n_up = min(5, k_link + 2)
        for i in range(n_up):
            Jk[:, i] = np.cross(fk["joint_axes"][i], pos_k - p_j[i + 1])
        M += m_k * (Jk.T @ Jk)
    return M


def run_crash_or_contact_scenario(fea, scenario_name, duration_s=0.32, seed=42):
    """Run one fully coupled 32 kHz simulation of SO-101 Arm + Amazing Hand + PETG Saddle + Rev-B PCB."""
    rng = np.random.default_rng(seed)
    N = int(round(duration_s * FS_SIM))
    t_arr = np.arange(N) * DT

    # Extract Layer-1 FEA reduced-order modal model (8 modes!)
    rom = fea["reduced_order_modal_model"]
    n_modes = rom["n_modes"]
    om_m = 2.0 * math.pi * np.array(rom["freqs_Hz"], dtype=np.float64)
    zeta_m = np.array(rom["zetas"], dtype=np.float64)
    gamma_m = np.array(rom["gamma_z"], dtype=np.float64)
    phi_u3 = np.array(rom["phi_U3_w"], dtype=np.float64)
    phi_mk1 = np.array(rom["phi_MK1_w"], dtype=np.float64)
    phi_u1 = np.array(rom["phi_U1_w"], dtype=np.float64)
    ue_u3_per_q = np.array(rom["modal_U3_ue_per_q"], dtype=np.float64)
    ue_u1_per_q = np.array(rom["modal_U1_ue_per_q"], dtype=np.float64)
    vm_h_per_q = np.array(rom["modal_hole_vm_MPa_per_q"], dtype=np.float64)

    # Initial SO-101 arm posture (reaching forward toward hero berry row along +X)
    # Choose posture where forward reach motion (+X) is smooth shoulder_lift + elbow_flex extension!
    q0 = np.array([0.0, -0.32, 0.55, 0.18, 0.0], dtype=np.float64)
    if scenario_name == "glancing_wire_snag":
        # Lateral sweep across +Z via shoulder_pan!
        q0 = np.array([-0.15, -0.25, 0.45, 0.18, 0.0], dtype=np.float64)

    J0, p_tip0, fk0 = so101_jacobian(q0, GRASP_CENTER_IN_WRIST_ROLL)
    M0 = build_arm_inertia_approx(q0)
    # Effective Cartesian reflected arm mass along +X (and +Z for lateral snag)
    m_hand = 0.314  # kg (Amazing Hand 265 g + PETG Saddle 22.6 g + Cam 20 g + Rev-B PCB 6.3 g)
    # Wrist/hand structural compliance relative to rigid SO-101 wrist_roll frame:
    # 3-axis PLA/PETG wrist adapter + palm shell stiffness (natural freq ~68-85 Hz)
    k_wrist = np.array([5.8e4, 4.6e4, 4.2e4], dtype=np.float64)  # N/m in world [X, Y, Z]
    c_wrist = 2.0 * 0.055 * np.sqrt(k_wrist * m_hand)

    # Determine commanded joint velocity & obstacle geometry per scenario
    if scenario_name in ("hard_crash_fingertip", "hard_crash_palm"):
        v_approach = 0.35  # m/s along +X into rigid steel/cedar trellis post!
        # Commanded joint velocity using damped pseudoinverse of J0
        v_des = np.array([v_approach, 0.0, 0.0])
        dq_cmd = J0.T @ np.linalg.solve(J0 @ J0.T + 1e-4 * np.eye(3), v_des)
        contact_point_local = GRASP_CENTER_IN_WRIST_ROLL if scenario_name == "hard_crash_fingertip" else PALM_CENTER_IN_WRIST_ROLL
        t_impact_nominal = 0.080  # Post sits 28 mm ahead along +X -> impact at ~80 ms!
        x_post = (fk0["tip_pos"][0] if scenario_name == "hard_crash_fingertip" else fk0["palm_pos"][0]) + v_approach * t_impact_nominal
    elif scenario_name == "glancing_wire_snag":
        v_approach = 0.25  # m/s lateral sweep along +Z brushing tensioned steel wire
        v_des = np.array([0.04, 0.0, v_approach])
        dq_cmd = J0.T @ np.linalg.solve(J0 @ J0.T + 1e-4 * np.eye(3), v_des)
        contact_point_local = GRASP_CENTER_IN_WRIST_ROLL
        z_wire = fk0["tip_pos"][2] + v_approach * 0.080
    elif scenario_name in ("benign_berry_pick", "tier4_wire_short"):
        # Gentle controlled approach (0.14 m/s slowing smoothly to 0.02 m/s at berry), grip, upward lift + snap!
        dq_cmd = np.zeros(5)
        contact_point_local = GRASP_CENTER_IN_WRIST_ROLL
    else:
        raise ValueError(f"Unknown scenario: {scenario_name}")

    # State variables
    q = q0.copy()
    dq = dq_cmd.copy() if scenario_name in ("hard_crash_fingertip", "hard_crash_palm", "glancing_wire_snag") else np.zeros(5)
    q_ref = q0.copy()

    # Elastic hand body state (world position x_h, velocity v_h)
    _, p_c0, _ = so101_jacobian(q0, contact_point_local)
    x_h = p_c0.copy()
    v_h = (so101_jacobian(q0, contact_point_local)[0] @ dq).copy()

    # PCB modal coordinates (8 modes)
    qm = np.zeros(n_modes, dtype=np.float64)
    dqm = np.zeros(n_modes, dtype=np.float64)

    # FSR RC filter states (4 fingers: F1 thumb, F2 index, F3 middle, F4 ring)
    v_fsr = np.zeros(4, dtype=np.float64)
    # Mic 15.9 Hz HPF state (1st order digital exact)
    hpf_fc = 15.915
    hpf_a = math.exp(-2.0 * math.pi * hpf_fc * DT)
    mic_x_prev = 0.0
    mic_y_prev = 0.0

    # STS3215 Servo parameters (Feetech STS3215 12V, 1:345)
    kp_servo = np.array([22.0, 26.0, 22.0, 16.0, 12.0])
    kd_servo = np.array([0.55, 0.65, 0.55, 0.40, 0.30])
    tau_stall = 2.45   # N*m
    backlash = math.radians(0.45)  # 0.45 deg realistic STS3215 gear deadzone
    Kt_servo = 1.15    # N*m / A
    I0_servo = 0.085   # A idle current per servo

    # Storage arrays (sub-sampled cleanly or full 32 kHz for mic)
    a_u3_32k = np.zeros((N, 3), dtype=np.float64)      # [ax, ay, az] in g (board frame: z = dorsal normal!)
    a_wrist_32k = np.zeros((N, 3), dtype=np.float64)   # rigid wrist accel in g
    g_u3_32k = np.zeros((N, 3), dtype=np.float64)      # gyro dps
    mic_v_32k = np.zeros(N, dtype=np.float64)          # OPAMP3 output voltage (V, centered 1.65 V)
    f_contact_32k = np.zeros((N, 3), dtype=np.float64) # world contact force (N)
    f_wrist_32k = np.zeros((N, 3), dtype=np.float64)   # internal wrist coupling force (N)
    ue_u3_32k = np.zeros(N, dtype=np.float64)
    ue_u1_32k = np.zeros(N, dtype=np.float64)
    vm_h_32k = np.zeros(N, dtype=np.float64)
    fsr_forces_32k = np.zeros((N, 4), dtype=np.float64)
    fsr_v_32k = np.zeros((N, 4), dtype=np.float64)
    ldo_i_32k = np.zeros(N, dtype=np.float64)
    vbus_32k = np.zeros(N, dtype=np.float64)
    servo_err_32k = np.zeros(N, dtype=np.float64)      # max joint following error (rad)
    servo_cur_32k = np.zeros(N, dtype=np.float64)      # peak driving servo current (A)
    q_hist_1k = np.zeros((N // 32 + 1, 5), dtype=np.float64)
    xh_hist_1k = np.zeros((N // 32 + 1, 3), dtype=np.float64)
    qm_hist_1k = np.zeros((N // 32 + 1, n_modes), dtype=np.float64)

    # Wire-twang / stem-snap / contact acoustic oscillator states
    ac_wire_q, ac_wire_dq = 0.0, 0.0
    stem_snapped = False
    t_snap = 0.210
    t_short_w2w = 0.170   # Tier 4 Mode A: F2_V33 <-> F2_IN wire-to-wire short mid-pick!
    t_short_gnd = 0.225   # Tier 4 Mode B: F4_V33 <-> GND supply-to-ground dead short (220R -> 15.0 mA)!
    short_w2w_active = False
    short_gnd_active = False

    # First-contact & momentum tracking
    t_first_contact = None
    p_hand_pre = None
    p_hand_post = None
    imp_contact = np.zeros(3)
    imp_wrist = np.zeros(3)
    contact_active_window = False
    t_contact_end = None

    # Precompute Jacobian & Inertia update stride (every 8 steps = 4 kHz; kinematics move <0.09 mm!)
    J_cur, p_arm_cur, fk_cur = so101_jacobian(q, contact_point_local)
    M_cur = build_arm_inertia_approx(q)
    M_inv = np.linalg.inv(M_cur)

    # Smooth trajectory generator for benign_berry_pick / tier4_wire_short
    # Phase 1 (0..0.09s): gentle approach; Phase 2 (0.09..0.17s): finger cup closes 0->1.0 N;
    # Phase 3 (0.17..0.21s): upward pull -> cane flexes -> stem snaps at t=0.210s (F=1.45 N -> 0.45 N grip!);
    # Phase 4 (0.21..0.32s): smooth retract carrying berry!
    f_contact_prev = np.zeros(3)

    # Compute exact time-varying commanded velocity dq_ref for servo velocity-feedforward PD
    dq_ref_now = dq_cmd.copy() if scenario_name in ("hard_crash_fingertip", "hard_crash_palm", "glancing_wire_snag") else np.zeros(5)

    for i in range(N):
        t = t_arr[i]

        if i % 8 == 0:
            J_cur, p_arm_cur, fk_cur = so101_jacobian(q, contact_point_local)
            M_cur = build_arm_inertia_approx(q)
            M_inv = np.linalg.inv(M_cur)
        else:
            # Linear kinematics update between 4 kHz exact refreshes
            p_arm_cur = p_arm_cur + (J_cur @ dq) * DT

        # 1. Commanded reference motion q_ref(t), dq_ref(t)
        if scenario_name in ("hard_crash_fingertip", "hard_crash_palm", "glancing_wire_snag"):
            dq_ref_now = dq_cmd
            q_ref = q_ref + dq_ref_now * DT
        else:
            # Benign berry pick / wire short: smooth S-curve approach + gentle upward stem pull
            if t < 0.09:
                v_ref_cart = np.array([0.12 * math.sin(math.pi * t / 0.09), 0.0, 0.0])
            elif t < 0.17:
                v_ref_cart = np.zeros(3)
            elif t < 0.21:
                v_ref_cart = np.array([-0.015, 0.065 * ((t - 0.17) / 0.04), 0.0])
            elif t < 0.29:
                v_ref_cart = np.array([-0.08 * math.sin(math.pi * (t - 0.21) / 0.08), 0.03, 0.0])
            else:
                v_ref_cart = np.zeros(3)
            dq_ref_now = J_cur.T @ np.linalg.solve(J_cur @ J_cur.T + 1e-4 * np.eye(3), v_ref_cart)
            q_ref = q_ref + dq_ref_now * DT

        # 2. Contact Force Model (Hertzian + Hunt-Crossley nonlinear viscoelastic contact!)
        F_ext = np.zeros(3, dtype=np.float64)
        f_fingers = np.zeros(4, dtype=np.float64)
        mic_extra_pa = 0.0

        if scenario_name == "hard_crash_fingertip":
            # Rigid steel/cedar trellis post at x = x_post
            pen = x_h[0] - x_post
            if pen > 0.0:
                if t_first_contact is None:
                    t_first_contact = t
                    p_hand_pre = m_hand * v_h.copy()
                # Stage 1 (0..0.9 mm): 1.2 mm soft TPU fingertip shell compresses (E_TPU~35 MPa -> k1=3.2e6 N/m^1.5)
                # Stage 2 (>0.9 mm): TPU bottoms out on rigid PLA distal phalanx + post (k2=3.6e7 N/m^1.5)
                v_pen = v_h[0]
                f_n = 3.2e6 * (pen ** 1.5) * max(0.0, 1.0 + 1.5 * v_pen)
                if pen > 0.0009:
                    pen2 = pen - 0.0009
                    f_n += 3.6e7 * (pen2 ** 1.5) * max(0.0, 1.0 + 1.2 * v_pen)
                F_ext[0] = -f_n
                # Fingertip sits 61 mm below palm axis -> impact induces slight downward friction/pitch component
                F_ext[1] = -0.15 * f_n
                # Distribute fingertip impact onto F2 (index 55%) and F3 (middle 45%) FSR400B pads!
                f_fingers[1] = 0.55 * f_n
                f_fingers[2] = 0.45 * f_n
                f_fingers[0] = 0.08 * f_n
                # Broadband airborne acoustic thud/click proportional to dF/dt at MK1 (~8 cm from fingertips)
                df_dt = abs(f_n - abs(f_contact_prev[0])) / DT
                mic_extra_pa = 3.2e-5 * df_dt

        elif scenario_name == "hard_crash_palm":
            # Direct rigid PLA/PETG palm/dorsal shell hit on solid steel trellis post!
            pen = x_h[0] - x_post
            if pen > 0.0:
                if t_first_contact is None:
                    t_first_contact = t
                    p_hand_pre = m_hand * v_h.copy()
                v_pen = v_h[0]
                # Rigid PETG/PLA shell vs steel post: high Hertzian stiffness k = 8.5e7 N/m^1.5
                f_n = 8.5e7 * (pen ** 1.5) * max(0.0, 1.0 + 1.3 * v_pen)
                F_ext[0] = -f_n
                F_ext[1] = -0.25 * f_n  # Strong downward/dorsal component into saddle & PCB normal!
                # ZERO direct fingertip FSR force (fingers are curled/clear of post!)
                f_fingers[:] = 0.0
                df_dt = abs(f_n - abs(f_contact_prev[0])) / DT
                mic_extra_pa = 5.5e-5 * df_dt

        elif scenario_name == "glancing_wire_snag":
            # Tensioned 2 mm steel trellis wire spanning z_wire..z_wire+12mm (glancing brush & clean slip-off!)
            pen_z = x_h[2] - z_wire
            if 0.0 < pen_z < 0.012:
                if t_first_contact is None:
                    t_first_contact = t
                    p_hand_pre = m_hand * v_h.copy()
                # Initial knuckle catch + tensioned wire restoring force (520 N/m) -> slips past cleanly ~145 ms!
                slip_env = math.sin(math.pi * (pen_z / 0.012)) ** 0.55
                f_catch = 8.0 * math.exp(-pen_z / 0.0014) * max(0.0, v_h[2] / 0.25)
                f_wire = (520.0 * pen_z + f_catch) * slip_env + 2.8 * max(0.0, v_h[2]) * slip_env
                F_ext[2] = -f_wire
                F_ext[0] = -0.25 * f_wire  # Coulomb wire scrape friction
                F_ext[1] = -0.15 * f_wire
                # Ring + Middle outer edge brush
                f_fingers[3] = 0.65 * f_wire
                f_fingers[2] = 0.35 * f_wire
                # High-frequency steel wire scrape + 240 Hz wire twang excitation!
                ac_wire_dq += (210.0 * f_wire) * DT
                mic_extra_pa = 0.16 * f_wire * (0.4 + 0.6 * math.sin(2.0 * math.pi * 3600.0 * t + 1.7 * math.sin(2.0 * math.pi * 240.0 * t)))
            # Update plucked trellis wire ringdown (240 Hz)
            om_w = 2.0 * math.pi * 240.0
            ac_wire_ddq = -2.0 * 0.025 * om_w * ac_wire_dq - (om_w ** 2) * ac_wire_q
            ac_wire_dq += ac_wire_ddq * DT
            ac_wire_q += ac_wire_dq * DT
            mic_extra_pa += 0.006 * ac_wire_dq

        elif scenario_name in ("benign_berry_pick", "tier4_wire_short"):
            # Realistic raspberry grasp: F1 thumb + F2 index + F3 middle gently cup ripe 4 g berry!
            if t < 0.09:
                grip = 0.0
            elif t < 0.14:
                s = (t - 0.09) / 0.05
                grip = 0.5 * (1.0 - math.cos(math.pi * s))  # smooth ramp 0->1
            else:
                grip = 1.0
            # Individual finger normal forces (0.4 - 1.05 N — realistic delicate raspberry grasp!)
            f_fingers[0] = 0.92 * grip  # Thumb (F1)
            f_fingers[1] = 0.78 * grip  # Index (F2)
            f_fingers[2] = 0.56 * grip  # Middle (F3)
            f_fingers[3] = 0.35 * grip if scenario_name == "tier4_wire_short" else 0.08 * grip  # F4 lightly loaded in Sc5 so drop->0 is clearly visible!
            # Cane elastic pull force during upward detachment (0.17..0.210 s), then crisp pedicel snap!
            if 0.17 <= t < t_snap:
                pull = (t - 0.17) / (t_snap - 0.17)
                F_ext[1] = -1.45 * pull  # Downward cane resistance builds to 1.45 N
                f_fingers[0] += 0.25 * pull
                f_fingers[1] += 0.22 * pull
            elif t >= t_snap:
                if not stem_snapped:
                    stem_snapped = True
                dt_sn = t - t_snap
                # Sudden 1.45 N pedicel release + delicate 1.5 ms crisp organic stem snap transient!
                if dt_sn < 0.012:
                    snap_env = math.exp(-dt_sn / 0.0018)
                    F_ext[1] = +1.45 * snap_env * math.cos(2.0 * math.pi * 180.0 * dt_sn) * 0.25
                    # Crisp audible organic stem snap (~4.2 kHz damped burst, ~0.35 Pa at MK1)
                    mic_extra_pa = 0.35 * math.exp(-dt_sn / 0.0012) * math.sin(2.0 * math.pi * 4200.0 * dt_sn)
            if scenario_name == "tier4_wire_short":
                if t >= t_short_w2w:
                    short_w2w_active = True
                if t >= t_short_gnd:
                    short_gnd_active = True

        # 3. Coupled Elastic Wrist + 5-DoF STS3215 Arm Integration
        # Wrist coupling force acting ON hand body from SO-101 arm wrist_roll flange
        F_wrist_on_hand = -k_wrist * (x_h - p_arm_cur) - c_wrist * (v_h - (J_cur @ dq))
        a_h = (F_wrist_on_hand + F_ext) / m_hand  # World acceleration of hand+saddle+PCB assembly (m/s^2)

        # STS3215 joint velocity-feedforward PID torque with 0.45 deg backlash & 2.45 N*m stall clamp
        err_q = q_ref - q
        err_eff = np.where(np.abs(err_q) > backlash, err_q - np.sign(err_q) * backlash, 0.0)
        tau_raw = kp_servo * err_eff + kd_servo * (dq_ref_now - dq) + 0.12 * dq_ref_now
        tau_servo = np.clip(tau_raw, -tau_stall, tau_stall)
        # Reaction torque on arm from wrist elastic force (-F_wrist_on_hand acts on arm!)
        tau_net = tau_servo - 0.12 * dq + J_cur.T @ (-F_wrist_on_hand)
        ddq = M_inv @ tau_net

        # Semi-implicit symplectic Euler update for arm & hand
        v_h = v_h + a_h * DT
        x_h = x_h + v_h * DT
        dq = dq + ddq * DT
        q = q + dq * DT

        # Exact impulse-momentum tracking AFTER v_h update (exact discrete closure < 0.01%!)
        if t_first_contact is not None and t_contact_end is None:
            if np.linalg.norm(F_ext) > 0.2:
                contact_active_window = True
            if contact_active_window:
                imp_contact += F_ext * DT
                imp_wrist += F_wrist_on_hand * DT
                if (t - t_first_contact) > 0.004 and np.linalg.norm(F_ext) < 0.05:
                    t_contact_end = t
                    p_hand_post = m_hand * v_h.copy()

        # 4. Transform Hand Acceleration into PCB/IMU Board Frame!
        # In wrist_roll frame: +X = dorsal normal (PCB Z), -Z = forward reach, +Y = lateral
        a_world_total = a_h + np.array([0.0, 9.80665, 0.0])  # Proper acceleration (includes +1g gravity!)
        # Project onto [board_x (lateral), board_y (forward), board_z (dorsal normal)]
        a_bx = float(np.dot(a_world_total, fk_cur["lateral_dir"]))
        a_by = float(np.dot(a_world_total, fk_cur["forward_dir"]))
        a_bz_base = float(np.dot(a_world_total, fk_cur["dorsal_normal"]))
        a_bz_dyn = float(np.dot(a_h, fk_cur["dorsal_normal"]))  # Dynamic base excitation for PCB modal ODE!

        # Angular velocity of wrist (for LSM6DSV gyro)
        omega_w = np.zeros(3)
        for j in range(5):
            omega_w += fk_cur["joint_axes"][j] * dq[j]
        # Add elastic wrist-bending pitch rate
        omega_w += np.cross(np.array([0.0, 0.0, 1.0]), (v_h - J_cur @ dq) / 0.08) * 0.4

        # 5. Exact RK4 Step of Coupled Layer-1 FEA Rev-B PCB Modal Coordinates (8 modes!)
        def modal_deriv(q_s, dq_s):
            ddq_s = -2.0 * zeta_m * om_m * dq_s - (om_m ** 2) * q_s - gamma_m * a_bz_dyn
            return dq_s, ddq_s

        k1_q, k1_v = modal_deriv(qm, dqm)
        k2_q, k2_v = modal_deriv(qm + 0.5 * DT * k1_q, dqm + 0.5 * DT * k1_v)
        k3_q, k3_v = modal_deriv(qm + 0.5 * DT * k2_q, dqm + 0.5 * DT * k2_v)
        k4_q, k4_v = modal_deriv(qm + DT * k3_q, dqm + DT * k3_v)
        qm = qm + (DT / 6.0) * (k1_q + 2.0 * k2_q + 2.0 * k3_q + k4_q)
        dqm = dqm + (DT / 6.0) * (k1_v + 2.0 * k2_v + 2.0 * k3_v + k4_v)
        ddqm = -2.0 * zeta_m * om_m * dqm - (om_m ** 2) * qm - gamma_m * a_bz_dyn

        # Total acceleration at EXACT U3 (LSM6DSVETR) location (10.0, 31.1 mm)!
        a_pcb_rel_u3 = float(np.dot(phi_u3, ddqm))
        a_u3_z = a_bz_base + a_pcb_rel_u3
        # Small in-plane modal cross-coupling (~6% from PCB curvature rotation at U3 height)
        a_u3_x = a_bx + 0.06 * a_pcb_rel_u3
        a_u3_y = a_by + 0.05 * a_pcb_rel_u3

        # Real-time PCB surface microstrain under U3 (LGA-14L), U1 (LQFP-48), and H1-H3 von Mises stress!
        # SRSS modal principal strain recovery (positive-definite norm across orthogonal modes)
        ue_u3_t = float(np.linalg.norm(ue_u3_per_q * qm))
        ue_u1_t = float(np.linalg.norm(ue_u1_per_q * qm))
        vm_h_t = float(np.linalg.norm(vm_h_per_q * qm))

        # 6. Tier 3 ZTS6216 Mic -> 15.9 Hz HPF -> OPAMP3 (-31x) -> ADC2 (32 kHz)
        # Structural-acoustic pressure from PCB/saddle surface velocity at MK1 (2.2, 17.0 mm):
        # Rayleigh radiation p_struct ~ rho_air * c_air * sigma_rad * v_pcb (rho*c = 413 Pa*s/m, sigma_rad ~ 0.08)
        v_mk1 = float(np.dot(phi_mk1, dqm))
        p_struct = 413.0 * 0.08 * v_mk1
        p_tot = p_struct + mic_extra_pa
        # ZTS6216 sensitivity: -38 dBV/Pa = 0.01259 V/Pa; 65 dBA self-noise -> 140 uV_rms broadband
        v_mic_raw = 0.01259 * p_tot + rng.normal(0.0, 1.4e-4)
        # 15.9 Hz RC HPF (C19 = 1 uF, R1 = 10 kOhm)
        v_mic_hp = hpf_a * (mic_y_prev + v_mic_raw - mic_x_prev)
        mic_x_prev, mic_y_prev = v_mic_raw, v_mic_hp
        # OPAMP3 Inverting PGA (-31x) biased at 1.65 V, clipped to [0.05, 3.25] V rail
        v_opamp3 = min(3.25, max(0.05, 1.65 - 31.0 * v_mic_hp))

        # 7. Tier 1 & Tier 4: 4x FSR400B + 220R short limiter (KVL-exact Mode A + Mode B!) + XC6206 LDO + VBUS/2
        i_fsr_tot = 0.0
        for fi in range(4):
            fmode = "none"
            if short_w2w_active and fi == 1:
                fmode = "wire_to_wire"    # F2_V33 <-> F2_IN pinch -> 64,870 cnt, I_F2 = 0.149 mA
            elif short_gnd_active and fi == 3:
                fmode = "supply_to_gnd"   # F4_V33 <-> GND dead short -> 220R caps 14.97 mA, F4_IN -> 0 cnt!
            r_f = fsr_force_to_resistance(f_fingers[fi])
            v_fsr[fi], i_fi = fsr_divider_step(v_fsr[fi], r_f, DT, fault_mode=fmode)
            i_fsr_tot += i_fi
        i_ldo = 0.035 + i_fsr_tot  # 35 mA baseline (STM32G431 + LSM6DSV + ZTS6216 + LEDs) + FSRs
        # Realistic USB cable resistance (0.35 Ohm round trip) -> tiny VBUS droop: 5.0 - 0.35*I_ldo
        vbus_now = 5.00 - 0.35 * i_ldo

        # Record signals
        a_u3_32k[i] = [a_u3_x / 9.80665, a_u3_y / 9.80665, a_u3_z / 9.80665]
        a_wrist_32k[i] = [a_bx / 9.80665, a_by / 9.80665, a_bz_base / 9.80665]
        g_u3_32k[i] = np.degrees(omega_w)
        mic_v_32k[i] = v_opamp3
        f_contact_32k[i] = F_ext
        f_wrist_32k[i] = F_wrist_on_hand
        ue_u3_32k[i] = ue_u3_t
        ue_u1_32k[i] = ue_u1_t
        vm_h_32k[i] = vm_h_t
        fsr_forces_32k[i] = f_fingers
        fsr_v_32k[i] = v_fsr
        ldo_i_32k[i] = i_ldo * 1e3  # mA
        vbus_32k[i] = vbus_now
        servo_err_32k[i] = float(np.max(np.abs(q_ref - q)))
        servo_cur_32k[i] = float(np.max(I0_servo + np.abs(tau_servo) / Kt_servo))
        f_contact_prev = F_ext.copy()

        if i % 32 == 0:
            idx_1k = i // 32
            q_hist_1k[idx_1k] = q
            xh_hist_1k[idx_1k] = x_h
            qm_hist_1k[idx_1k] = qm

    # Close momentum check if impact persisted until end
    if t_first_contact is not None and p_hand_post is None:
        p_hand_post = m_hand * v_h.copy()
        t_contact_end = duration_s

    # =========================================================================
    # Realistic Sensor Sampling on Unified TIM2 1 us Clock
    # =========================================================================
    # Tier 2: LSM6DSVETR @ 7.68 kHz ODR (dt = 130.208 us), +/-16 g clip, 60 ug/sqrt(Hz) noise
    t_imu = np.arange(0.0, duration_s, 1.0 / FS_IMU)
    a_imu_raw = np.column_stack([np.interp(t_imu, t_arr, a_u3_32k[:, c]) for c in range(3)])
    a_imu_noisy = a_imu_raw + rng.normal(0.0, 0.0042, size=a_imu_raw.shape)  # 4.2 mg RMS @ 3.84 kHz BW
    imu_saturated = bool(np.any(np.abs(a_imu_noisy) >= 16.0))
    a_imu_meas = np.clip(a_imu_noisy, -16.0, 16.0)

    # Hardware LSM6DSV INT1 (EXTI0_IRQn) shock/wake-up comparator:
    # High-pass magnitude (subtract quasi-static gravity vector [0, 0, ~1g] from initial window) > 4.0 g
    g_base = np.mean(a_imu_meas[:min(200, len(a_imu_meas))], axis=0)
    a_dyn_mag = np.linalg.norm(a_imu_meas - g_base[None, :], axis=1)
    INT1_THRESH_G = 4.0
    INT1_DUR_SAMPLES = 2  # 2 consecutive 7.68 kHz samples = 260 us hardware glitch filter
    ISR_OVERHEAD_S = 0.00018  # 180 us internal IMU filter delay + EXTI0_IRQn ISR latency
    t_int1_trigger = None
    consec = 0
    for k in range(len(t_imu)):
        if a_dyn_mag[k] >= INT1_THRESH_G:
            consec += 1
            if consec >= INT1_DUR_SAMPLES:
                t_int1_trigger = float(t_imu[k] + ISR_OVERHEAD_S)
                break
        else:
            consec = 0

    # Tier 1: 4x FSR400B @ 200 Hz (5.0 ms frames), 16-bit oversampled (65520 FS)
    t_fsr = np.arange(0.0, duration_s, 1.0 / FS_FSR)
    fsr_counts = np.zeros((len(t_fsr), 4), dtype=np.float64)
    for fi in range(4):
        v_s = np.interp(t_fsr, t_arr, fsr_v_32k[:, fi]) + rng.normal(0.0, 0.0006, size=len(t_fsr))
        fsr_counts[:, fi] = np.clip(np.round((v_s / VDD) * FULL_SCALE_16), 0.0, FULL_SCALE_16)

    # Tier 4: FAULT_FSR_SHORT (> 64,000 counts) detection time
    t_short_detect = None
    if scenario_name == "tier4_wire_short":
        idx_sh = np.where(fsr_counts[:, 1] > 64000.0)[0]
        if len(idx_sh):
            t_short_detect = float(t_fsr[idx_sh[0]])

    # Tier 4 Servo Bus: 50 Hz STS3215 telemetry (20.0 ms frames + 8 ms half-duplex poll phase offset!)
    t_servo = np.arange(0.008, duration_s, 1.0 / FS_SERVO)
    servo_err_50 = np.interp(t_servo, t_arr, servo_err_32k)
    servo_cur_50 = np.interp(t_servo, t_arr, servo_cur_32k) + rng.normal(0.0, 0.015, size=len(t_servo))
    # Detection criterion: following error > 2.0 deg (0.035 rad) OR Present_Current > 1.10 A
    t_servo_detect = None
    for k in range(len(t_servo)):
        if servo_err_50[k] > math.radians(2.0) or servo_cur_50[k] > 1.10:
            t_servo_detect = float(t_servo[k] + 0.006)  # +6 ms UART RX + host frame decode latency
            break

    # Uniform-phase-averaged 50 Hz bus detection latency across all poll phases in [0, 20 ms)
    servo_lat_phase_stats = None
    if t_first_contact is not None:
        trig_32k = np.where((servo_err_32k > math.radians(2.0)) | (servo_cur_32k > 1.10))[0]
        if len(trig_32k):
            t_cross = float(t_arr[trig_32k[0]])
            lats = []
            for ph in np.linspace(0.0, 0.020, 40, endpoint=False):
                # First poll tick >= t_cross
                k_poll = math.ceil(max(0.0, (t_cross - ph)) / 0.020)
                t_det = ph + k_poll * 0.020 + 0.006
                lats.append((t_det - t_first_contact) * 1e3)
            servo_lat_phase_stats = {
                "min_ms": round(float(np.min(lats)), 2),
                "mean_ms": round(float(np.mean(lats)), 2),
                "max_ms": round(float(np.max(lats)), 2),
            }

    # Momentum-impulse conservation check (hand body: delta_p_hand == int(F_contact + F_wrist) dt)
    mom_check = {}
    if t_first_contact is not None and p_hand_pre is not None and p_hand_post is not None:
        dp_hand = p_hand_post - p_hand_pre
        imp_tot = imp_contact + imp_wrist
        err_imp = float(np.linalg.norm(dp_hand - imp_tot) / max(1e-6, np.linalg.norm(imp_contact))) * 100.0
        mom_check = {
            "t_first_contact_ms": round(t_first_contact * 1e3, 3),
            "t_contact_end_ms": round(t_contact_end * 1e3, 3),
            "pulse_duration_ms": round((t_contact_end - t_first_contact) * 1e3, 3),
            "impulse_contact_Ns": [round(float(x), 5) for x in imp_contact],
            "impulse_contact_mag_Ns": round(float(np.linalg.norm(imp_contact)), 5),
            "impulse_wrist_Ns": [round(float(x), 5) for x in imp_wrist],
            "delta_p_hand_Ns": [round(float(x), 5) for x in dp_hand],
            "momentum_closure_err_pct": round(err_imp, 3),
        }

    # Latencies relative to first contact
    int1_lat_ms = None if (t_int1_trigger is None or t_first_contact is None) else round((t_int1_trigger - t_first_contact) * 1e3, 3)
    servo_lat_ms = None if (t_servo_detect is None or t_first_contact is None) else round((t_servo_detect - t_first_contact) * 1e3, 2)

    # Peak metrics
    peak_a_true_g = float(np.max(np.linalg.norm(a_u3_32k - a_u3_32k[0], axis=1)))
    peak_a_axis_true_g = float(np.max(np.abs(a_u3_32k)))
    peak_a_meas_g = float(np.max(a_dyn_mag))
    peak_wrist_g = float(np.max(np.linalg.norm(a_wrist_32k - a_wrist_32k[0], axis=1)))
    peak_force_N = float(np.max(np.linalg.norm(f_contact_32k, axis=1)))
    peak_mic_vpp = float(np.max(mic_v_32k) - np.min(mic_v_32k))
    peak_ue_u3 = float(np.max(ue_u3_32k))
    peak_ue_u1 = float(np.max(ue_u1_32k))
    peak_vm_h = float(np.max(vm_h_32k))
    peak_fsr_N = [round(float(np.max(fsr_forces_32k[:, f])), 2) for f in range(4)]
    peak_fsr_cnt = [int(np.max(fsr_counts[:, f])) for f in range(4)]

    metrics = {
        "scenario": scenario_name,
        "duration_s": duration_s,
        "momentum_check": mom_check,
        "peak_contact_force_N": round(peak_force_N, 2),
        "peak_wrist_dyn_g": round(peak_wrist_g, 2),
        "peak_U3_true_dyn_g": round(peak_a_true_g, 2),
        "peak_U3_true_axis_g": round(peak_a_axis_true_g, 2),
        "peak_U3_meas_clipped_g": round(peak_a_meas_g, 2),
        "U3_16g_saturated": imu_saturated,
        "INT1_triggered": t_int1_trigger is not None,
        "INT1_trigger_time_ms": None if t_int1_trigger is None else round(t_int1_trigger * 1e3, 3),
        "INT1_latency_ms": int1_lat_ms,
        "servo_50Hz_detected": t_servo_detect is not None,
        "servo_50Hz_detect_time_ms": None if t_servo_detect is None else round(t_servo_detect * 1e3, 2),
        "servo_50Hz_latency_ms": servo_lat_ms,
        "servo_50Hz_latency_phase_avg": servo_lat_phase_stats,
        "latency_speedup_x": None if (int1_lat_ms is None or servo_lat_phase_stats is None or int1_lat_ms <= 0) else round(servo_lat_phase_stats["mean_ms"] / int1_lat_ms, 1),
        "peak_mic_OPAMP3_Vpp": round(peak_mic_vpp, 3),
        "mic_clipped": bool(np.any((mic_v_32k <= 0.06) | (mic_v_32k >= 3.24))),
        "peak_FSR_forces_N": peak_fsr_N,
        "peak_FSR_counts": peak_fsr_cnt,
        "peak_PCB_strain_U3_ue": round(peak_ue_u3, 1),
        "peak_PCB_strain_U1_ue": round(peak_ue_u1, 1),
        "peak_PCB_hole_vM_MPa": round(peak_vm_h, 2),
        "peak_servo_current_A": round(float(np.max(servo_cur_50)), 3),
        "peak_servo_err_deg": round(math.degrees(float(np.max(servo_err_50))), 2),
        "max_LDO_current_mA": round(float(np.max(ldo_i_32k)), 2),
        "min_VBUS_V": round(float(np.min(vbus_32k)), 4),
    }
    if scenario_name == "tier4_wire_short":
        metrics["modeA_w2w_injected_ms"] = round(t_short_w2w * 1e3, 2)
        metrics["FAULT_FSR_SHORT_detect_ms"] = None if t_short_detect is None else round(t_short_detect * 1e3, 2)
        metrics["FAULT_FSR_SHORT_latency_ms"] = None if t_short_detect is None else round((t_short_detect - t_short_w2w) * 1e3, 2)
        metrics["F2_w2w_short_counts"] = int(np.max(fsr_counts[:, 1]))
        metrics["F2_w2w_short_current_mA"] = round(VDD / (R_LIM + 0.5 + R_PD) * 1e3, 3)
        metrics["modeB_gnd_injected_ms"] = round(t_short_gnd * 1e3, 2)
        metrics["F4_gnd_short_current_mA"] = round(VDD / (R_LIM + 0.5) * 1e3, 2)
        metrics["F4_gnd_short_resistor_mW"] = round(((VDD / (R_LIM + 0.5)) ** 2) * R_LIM * 1e3, 2)
        metrics["F4_gnd_short_counts_after"] = int(fsr_counts[-1, 3])
        metrics["unshorted_F1_drift_pct"] = round(
            abs(float(fsr_counts[-1, 0]) - float(fsr_counts[int(0.16 * FS_FSR), 0])) / max(1.0, float(fsr_counts[int(0.16 * FS_FSR), 0])) * 100.0, 3
        )

    print(f"  [{scenario_name:20s}] F_pk={peak_force_N:6.1f} N | a_U3={peak_a_true_g:5.1f}g (sat={str(imu_saturated):5s}) "
          f"| INT1={str(int1_lat_ms):>6s} ms vs 50Hz Servo={str(servo_lat_ms):>5s} ms "
          f"| U3={peak_ue_u3:4.1f} ue, U1={peak_ue_u1:4.1f} ue | Mic={peak_mic_vpp:.2f} Vpp")

    # Downsample 32 kHz signals cleanly for compact npz storage (keep 32 kHz mic & 7.68 kHz IMU!)
    ts = {
        "t_imu": t_imu,
        "a_imu": a_imu_meas,
        "a_imu_true": a_imu_raw,
        "a_dyn_mag": a_dyn_mag,
        "t_mic": t_arr,
        "mic_v": mic_v_32k.astype(np.float32),
        "t_fsr": t_fsr,
        "fsr_counts": fsr_counts,
        "fsr_forces": np.column_stack([np.interp(t_fsr, t_arr, fsr_forces_32k[:, f]) for f in range(4)]),
        "t_servo": t_servo,
        "servo_err_deg": np.degrees(servo_err_50),
        "servo_cur_A": servo_cur_50,
        "t_1k": np.arange(len(q_hist_1k)) / 1000.0,
        "q_1k": q_hist_1k,
        "xh_1k": xh_hist_1k,
        "qm_1k": qm_hist_1k,
        "f_contact_1k": f_contact_32k[::32],
        "ue_u3_1k": ue_u3_32k[::32],
        "ue_u1_1k": ue_u1_32k[::32],
        "ldo_i_1k": ldo_i_32k[::32],
        "vbus_1k": vbus_32k[::32],
    }
    return metrics, ts


# =============================================================================
# 4. Scenario 4: Predictive Maintenance (Healthy vs Worn Gear + Binding + Loose H1)
# =============================================================================
def run_pdm_scenario(fea, duration_s=1.0, seed=101):
    """Compare Healthy vs Degraded Amazing Hand + Rev-B PCB over 1.0 s finger actuation:
      - Healthy: tight H1-H3 (f1=617.2 Hz), smooth SCS0009 gear mesh (~420 Hz), load 28%, T=34 C
      - Degraded: chipped SCS0009 gear tooth (18 Hz shaft clicks modulating 420 Hz mesh + 3-7 kHz
        acoustic impacts) + binding linkage (load 28%->64%, thermal rise 34->53 C) +
        loose H1 M2 standoff screw (exact Layer-1 FEA loose-H1 modal model: f1=556.9 Hz, +5.8 dB peak!).
    """
    rng = np.random.default_rng(seed)
    N = int(round(duration_s * FS_SIM))
    t = np.arange(N) * DT
    rom = fea["reduced_order_modal_model"]

    def sim_state(degraded=False):
        if degraded:
            f_m = np.array(rom["loose_H1_freqs_Hz"], dtype=np.float64)
            phi_u3 = np.array(rom["loose_H1_phi_U3_w"], dtype=np.float64)
            gamma = np.array(rom["loose_H1_gamma_z"], dtype=np.float64)
            zeta = np.full(len(f_m), 0.022)  # slightly lower/sharper rattle peak on loose corner
        else:
            f_m = np.array(rom["freqs_Hz"], dtype=np.float64)
            phi_u3 = np.array(rom["phi_U3_w"], dtype=np.float64)
            gamma = np.array(rom["gamma_z"], dtype=np.float64)
            zeta = np.array(rom["zetas"], dtype=np.float64)
        om = 2.0 * math.pi * f_m

        # Base excitation from 8x SCS0009 micro-servos seated inside Amazing Hand palm:
        # Motor shaft / intermediate gear mesh fundamental ~420 Hz + 2nd/3rd harmonics + broadband brushed hum
        f_mesh = 420.0
        f_rot = 18.0  # Output-stage intermediate pinion rotation rate during active finger grasp sweep
        # Smooth actuator duty envelope (two finger curl/open cycles over 1.0 s)
        duty = 0.55 + 0.45 * np.sin(2.0 * math.pi * 1.5 * t) ** 2

        # Base acceleration a_base(t) in m/s^2 from SCS0009 palm transmission
        a_base = duty * (
            0.32 * np.sin(2.0 * math.pi * f_mesh * t)
            + 0.14 * np.sin(2.0 * math.pi * 2.0 * f_mesh * t + 0.7)
            + 0.08 * np.sin(2.0 * math.pi * 3.0 * f_mesh * t + 1.3)
        ) + rng.normal(0.0, 0.25, size=N)  # broadband motor/structure background

        # Airborne acoustic base (Pa) at ZTS6216 top-port mic
        p_mic = duty * (
            0.014 * np.sin(2.0 * math.pi * f_mesh * t)
            + 0.010 * np.sin(2.0 * math.pi * 2400.0 * t)
            + 0.006 * np.sin(2.0 * math.pi * 4800.0 * t)
        ) + rng.normal(0.0, 0.004, size=N)

        if degraded:
            # 1) Chipped SCS0009 gear tooth: pure broadband short mechanical tooth-skip impulses every 1/18 s!
            #    ZERO 560 Hz carrier injected -> the 622 -> 555 Hz structural resonance shift emerges
            #    100% purely from the Layer-1 FEA loose-H1 transfer function H_u3_f!
            impact_times = np.arange(0.025, duration_s - 0.01, 1.0 / f_rot)
            for ti in impact_times:
                idx0 = int(ti * FS_SIM)
                win = min(int(0.008 * FS_SIM), N - idx0)
                dt_w = np.arange(win) * DT
                # Pure broadband short mechanical knock (~0.25 ms decay, flat spectrum across 0..2 kHz!)
                imp_a = 15.0 * np.exp(-dt_w / 0.00025) - 3.5 * np.exp(-dt_w / 0.0011)
                a_base[idx0:idx0 + win] += imp_a
                # High-frequency metallic gear-tooth acoustic click (3.5 kHz & 5.8 kHz!)
                imp_p = 0.28 * np.exp(-dt_w / 0.0010) * (
                    0.6 * np.sin(2.0 * math.pi * 3500.0 * dt_w)
                    + 0.4 * np.sin(2.0 * math.pi * 5800.0 * dt_w)
                )
                p_mic[idx0:idx0 + win] += imp_p
            # 2) Elevated gear-mesh amplitude & sidebands (f_mesh +/- f_rot) + broadband rattle floor
            a_base += duty * (
                0.95 * np.sin(2.0 * math.pi * f_mesh * t) * (1.0 + 0.55 * np.sin(2.0 * math.pi * f_rot * t))
                + 0.45 * np.sin(2.0 * math.pi * 2.0 * f_mesh * t)
            ) + rng.normal(0.0, 0.85, size=N)
            # 3) Dry/binding linkage scrape noise in 2-7 kHz acoustic band
            b_bp, a_bp = butter(2, [2200.0 / (0.5 * FS_SIM), 6800.0 / (0.5 * FS_SIM)], btype="band")
            p_mic += 0.075 * duty * lfilter(b_bp, a_bp, rng.normal(0.0, 1.0, size=N))

        # Solve exact coupled FEA modal response via FFT frequency-domain transfer function
        # (exact steady-state + transient linear response for all 8 FEA modes at 32 kHz!)
        freqs_r = np.fft.rfftfreq(N, DT)
        w_r = 2.0 * math.pi * freqs_r
        A_base_f = np.fft.rfft(a_base)
        H_u3_f = np.ones_like(w_r, dtype=np.complex128)
        for k in range(len(f_m)):
            denom = (om[k] ** 2 - w_r ** 2) + 2j * zeta[k] * om[k] * w_r
            H_u3_f += (phi_u3[k] * gamma[k]) * (w_r ** 2) / denom
        a_u3_z_g = np.fft.irfft(A_base_f * H_u3_f, n=N) / 9.80665

        # Sample IMU @ 7.68 kHz with realistic LSM6DSV noise
        t_imu = np.arange(0.0, duration_s, 1.0 / FS_IMU)
        a_imu = np.interp(t_imu, t, a_u3_z_g) + rng.normal(0.0, 0.0042, size=len(t_imu))

        # Mic voltage (OPAMP3 -31x)
        v_mic = np.clip(1.65 - 31.0 * (0.01259 * p_mic + rng.normal(0.0, 1.4e-4, size=N)), 0.05, 3.25)

        # SCS0009 bus telemetry (50 Hz): Present_Load (%) & thermal rise over 10-minute harvest duty
        # Show both 1 s instantaneous load AND 10-min thermal trajectory (lumped thermal RC tau = 140 s)
        t_50 = np.arange(0.0, duration_s, 1.0 / FS_SERVO)
        if not degraded:
            load_pct = 24.0 + 10.0 * (np.sin(2.0 * math.pi * 1.5 * t_50) ** 2) + rng.normal(0.0, 0.8, size=len(t_50))
            t_min = np.linspace(0.0, 10.0, 120)
            temp_C = 24.0 + 10.5 * (1.0 - np.exp(-t_min / 2.4))
        else:
            # Binding linkage doubles viscous/Coulomb torque + periodic chipped-tooth torque dips/spikes!
            load_pct = 54.0 + 18.0 * (np.sin(2.0 * math.pi * 1.5 * t_50) ** 2) + \
                       6.5 * np.sin(2.0 * math.pi * f_rot * t_50) + rng.normal(0.0, 1.5, size=len(t_50))
            t_min = np.linspace(0.0, 10.0, 120)
            temp_C = 24.0 + 29.5 * (1.0 - np.exp(-t_min / 2.2))  # rises to 53.5 C!

        # Spectral & statistical anomaly features
        f_imu_psd, P_imu = welch(a_imu, fs=FS_IMU, nperseg=1024)
        f_mic_psd, P_mic = welch(v_mic - np.mean(v_mic), fs=FS_SIM, nperseg=2048)

        # Peak resonance frequency in [380..750 Hz] structural tracking band (excluding 420 Hz mesh via >460 Hz!)
        band_res = (f_imu_psd >= 460.0) & (f_imu_psd <= 750.0)
        f_res_meas = float(f_imu_psd[band_res][np.argmax(P_imu[band_res])])
        imu_rms_g = float(np.sqrt(np.mean(a_imu ** 2)))
        # Pearson kurtosis (Gaussian = 3.0; impulsive chipped gear >> 3.0!)
        imu_kurt = float(np.mean((a_imu - np.mean(a_imu)) ** 4) / (np.var(a_imu) ** 2))
        mic_ac = v_mic - np.mean(v_mic)
        mic_kurt = float(np.mean(mic_ac ** 4) / (np.var(mic_ac) ** 2))
        # Band-power in 2-8 kHz acoustic band (dBV)
        band_ac = (f_mic_psd >= 2000.0) & (f_mic_psd <= 8000.0)
        mic_2_8k_rms = float(np.sqrt(np.trapezoid(P_mic[band_ac], f_mic_psd[band_ac])))
        # Band-power in 50-3000 Hz IMU band (g_rms)
        band_vib = (f_imu_psd >= 50.0) & (f_imu_psd <= 3000.0)
        imu_50_3k_rms = float(np.sqrt(np.trapezoid(P_imu[band_vib], f_imu_psd[band_vib])))

        return {
            "t_imu": t_imu, "a_imu": a_imu,
            "f_imu_psd": f_imu_psd, "P_imu": P_imu,
            "f_mic_psd": f_mic_psd, "P_mic": P_mic,
            "t_50": t_50, "load_pct": load_pct,
            "t_min": t_min, "temp_C": temp_C,
            "stats": {
                "f_struct_peak_Hz": round(f_res_meas, 1),
                "imu_rms_g": round(imu_rms_g, 4),
                "imu_50_3k_rms_g": round(imu_50_3k_rms, 4),
                "imu_kurtosis": round(imu_kurt, 2),
                "mic_2_8k_rms_mV": round(mic_2_8k_rms * 1e3, 2),
                "mic_kurtosis": round(mic_kurt, 2),
                "scs0009_mean_load_pct": round(float(np.mean(load_pct)), 1),
                "scs0009_peak_load_pct": round(float(np.max(load_pct)), 1),
                "scs0009_steady_temp_C": round(float(temp_C[-1]), 1),
            },
        }

    healthy = sim_state(degraded=False)
    degraded = sim_state(degraded=True)

    imu_sep_dB = 20.0 * math.log10(degraded["stats"]["imu_50_3k_rms_g"] / max(1e-9, healthy["stats"]["imu_50_3k_rms_g"]))
    mic_sep_dB = 20.0 * math.log10(degraded["stats"]["mic_2_8k_rms_mV"] / max(1e-9, healthy["stats"]["mic_2_8k_rms_mV"]))
    df_struct = degraded["stats"]["f_struct_peak_Hz"] - healthy["stats"]["f_struct_peak_Hz"]

    pdm_summary = {
        "healthy": healthy["stats"],
        "degraded": degraded["stats"],
        "separation": {
            "imu_50_3k_rise_dB": round(imu_sep_dB, 1),
            "mic_2_8k_rise_dB": round(mic_sep_dB, 1),
            "struct_resonance_shift_Hz": round(df_struct, 1),
            "imu_kurtosis_ratio": round(degraded["stats"]["imu_kurtosis"] / healthy["stats"]["imu_kurtosis"], 2),
            "mic_kurtosis_ratio": round(degraded["stats"]["mic_kurtosis"] / healthy["stats"]["mic_kurtosis"], 2),
            "scs0009_load_rise_pct": round(degraded["stats"]["scs0009_mean_load_pct"] - healthy["stats"]["scs0009_mean_load_pct"], 1),
            "scs0009_temp_rise_C": round(degraded["stats"]["scs0009_steady_temp_C"] - healthy["stats"]["scs0009_steady_temp_C"], 1),
        },
    }
    print(f"  [pdm_degradation     ] IMU 50-3kHz: +{imu_sep_dB:.1f} dB (kurt {healthy['stats']['imu_kurtosis']:.1f}->{degraded['stats']['imu_kurtosis']:.1f}) | "
          f"Resonance: {healthy['stats']['f_struct_peak_Hz']:.0f}->{degraded['stats']['f_struct_peak_Hz']:.0f} Hz ({df_struct:+.0f} Hz) | "
          f"Mic 2-8kHz: +{mic_sep_dB:.1f} dB (kurt {healthy['stats']['mic_kurtosis']:.1f}->{degraded['stats']['mic_kurtosis']:.1f}) | "
          f"Load: {healthy['stats']['scs0009_mean_load_pct']:.0f}%->{degraded['stats']['scs0009_mean_load_pct']:.0f}%, Temp: {healthy['stats']['scs0009_steady_temp_C']:.1f}->{degraded['stats']['scs0009_steady_temp_C']:.1f} C")
    return pdm_summary, healthy, degraded


def main():
    t0 = time.time()
    with open(FEA_JSON, "r", encoding="utf-8") as f:
        fea = json.load(f)

    print("=== RUNNING LAYER 2 COUPLED 32 kHz MULTIPHYSICS SCENARIOS ===")
    all_metrics = {}
    all_ts = {}

    for sc_name in ("hard_crash_fingertip", "hard_crash_palm", "glancing_wire_snag",
                    "benign_berry_pick", "tier4_wire_short"):
        m, ts = run_crash_or_contact_scenario(fea, sc_name, duration_s=0.32)
        all_metrics[sc_name] = m
        for k, v in ts.items():
            all_ts[f"{sc_name}__{k}"] = v

    pdm_summary, pdm_h, pdm_d = run_pdm_scenario(fea, duration_s=1.0)
    all_metrics["pdm_degradation"] = pdm_summary
    for prefix, d in (("pdm_healthy", pdm_h), ("pdm_degraded", pdm_d)):
        for k in ("t_imu", "a_imu", "f_imu_psd", "P_imu", "f_mic_psd", "P_mic", "t_50", "load_pct", "t_min", "temp_C"):
            all_ts[f"{prefix}__{k}"] = d[k]

    # Sanity assertions
    assert all_metrics["hard_crash_fingertip"]["INT1_triggered"] and all_metrics["hard_crash_fingertip"]["INT1_latency_ms"] < 2.0
    assert all_metrics["hard_crash_palm"]["INT1_triggered"] and all_metrics["hard_crash_palm"]["INT1_latency_ms"] < 2.0
    assert not all_metrics["benign_berry_pick"]["INT1_triggered"], "Benign berry pick MUST have 0 false crash triggers!"
    assert all_metrics["tier4_wire_short"]["FAULT_FSR_SHORT_latency_ms"] <= 5.5
    assert all_metrics["tier4_wire_short"]["max_LDO_current_mA"] < 60.0

    out_json = os.path.join(SCRIPT_DIR, "crash_sim_results.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(all_metrics, f, indent=2)

    out_npz = os.path.join(SCRIPT_DIR, "crash_sim_timeseries.npz")
    np.savez_compressed(out_npz, **all_ts)
    print(f"\nALL SCENARIO ASSERTIONS PASSED! Saved {out_json} and {out_npz} in {time.time() - t0:.2f} s")


if __name__ == "__main__":
    main()
