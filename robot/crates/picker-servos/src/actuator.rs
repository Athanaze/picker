//! High-level `RobotActuator`, corridor rover UDP sink, and `CompositeEstopSink`.

use std::net::{SocketAddr, UdpSocket};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::{
    monotonic_us, ArmHandState, ArmPreset, CrashReason, EmergencyStopSink, JointTelemetry,
    RobotAction, AMAZING_HAND_JOINT_COUNT, ROVER_NEUTRAL_US, SO101_DEFAULT_UPRIGHT_TICKS,
    SO101_JOINT_COUNT, SO101_MAX_SAFE_TICKS, SO101_MIN_SAFE_TICKS, STS3215_MAX_TICKS,
    STS3215_MAX_TORQUE_LIMIT,
};
use tracing::{error, warn};

use crate::bus::{ServoBus, ServoError};
use crate::limits::{JointLimit, AMAZING_HAND_DEFAULT_LIMITS, SO101_DEFAULT_LIMITS};

/// Conservative default torque limit (`480 / 1000` = 48%) for safe SO-101 arm moves.
pub const DEFAULT_ARM_TORQUE_LIMIT: u16 = 480;
/// Conservative default speed (`220` ticks/s ~ 19.3 deg/s) for safe SO-101 arm moves.
pub const DEFAULT_ARM_SPEED_TICKS: u16 = 220;
/// Conservative default acceleration register (`15`) for smooth STS3215 motion ramps.
pub const DEFAULT_ARM_ACC: u8 = 15;
/// Reduced torque limit used when soft-holding a joint after an overcurrent trip.
pub const SOFT_HOLD_TORQUE_LIMIT: u16 = 260;
/// Live overcurrent safety threshold in milliamps (`> 900 mA` triggers immediate soft hold/abort).
pub const DEFAULT_OVERCURRENT_MA: f32 = 900.0;
/// Default on-Pi JSON path storing calibrated upright ticks for the SO-101 Follower arm.
pub const DEFAULT_UPRIGHT_POSE_PATH: &str = "/home/pi/so101_upright_pose.json";
/// Safe slightly-tucked default rest ticks (well inside `[350..=3750]`, clear of table surface).
pub const DEFAULT_REST_TICKS: [u16; SO101_JOINT_COUNT] = [2047, 1800, 2350, 2048, 2048, 2048];
/// Default background telemetry polling rate in Hz (10-15 Hz target range).
pub const DEFAULT_ARM_POLL_HZ: f32 = 12.0;

/// Loads 6-DOF SO-101 pose ticks from a JSON file.
///
/// Accepts either:
/// - Object keyed by servo IDs `"1"`..`"6"` (format of `/home/pi/so101_upright_pose.json`), or
/// - 6-element JSON array `[t1, t2, t3, t4, t5, t6]`.
///
/// Rejects values outside `0..=4095` and clamps loaded ticks to `[350..=3750]`.
pub fn load_pose_ticks_from_json(path: &Path) -> Option<[u16; SO101_JOINT_COUNT]> {
    let raw = std::fs::read_to_string(path).ok()?;
    parse_pose_ticks_json(&raw)
}

fn parse_pose_ticks_json(raw: &str) -> Option<[u16; SO101_JOINT_COUNT]> {
    let trimmed = raw.trim();

    let parse_tick = |s: &str| -> Option<u16> {
        let n: u64 = s.trim().parse().ok()?;
        if n > STS3215_MAX_TICKS as u64 {
            return None;
        }
        Some((n as u16).clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS))
    };

    if let Some(inner) = trimmed.strip_prefix('{').and_then(|s| s.strip_suffix('}')) {
        let mut ticks = [None::<u16>; SO101_JOINT_COUNT];
        for entry in inner.split(',') {
            let entry = entry.trim();
            if entry.is_empty() {
                continue;
            }
            let (k_raw, v_raw) = entry.split_once(':')?;
            let key = k_raw.trim().strip_prefix('"')?.strip_suffix('"')?;
            if let Ok(id) = key.parse::<usize>() {
                if (1..=SO101_JOINT_COUNT).contains(&id) {
                    ticks[id - 1] = Some(parse_tick(v_raw)?);
                }
            }
        }
        let mut out = [0u16; SO101_JOINT_COUNT];
        for (i, slot) in ticks.iter().enumerate() {
            out[i] = (*slot)?;
        }
        return Some(out);
    }

    if let Some(inner) = trimmed.strip_prefix('[').and_then(|s| s.strip_suffix(']')) {
        let parts: Vec<&str> = inner.split(',').map(str::trim).filter(|s| !s.is_empty()).collect();
        if parts.len() != SO101_JOINT_COUNT {
            return None;
        }
        let mut out = [0u16; SO101_JOINT_COUNT];
        for (i, part) in parts.iter().enumerate() {
            out[i] = parse_tick(part)?;
        }
        return Some(out);
    }

    None
}

#[derive(Debug, Clone)]
struct PoseConfig {
    upright_pose_path: PathBuf,
    upright_ticks: [u16; SO101_JOINT_COUNT],
    rest_pose_path: Option<PathBuf>,
    rest_ticks: [u16; SO101_JOINT_COUNT],
    overcurrent_limit_ma: f32,
}

impl Default for PoseConfig {
    fn default() -> Self {
        Self {
            upright_pose_path: PathBuf::from(DEFAULT_UPRIGHT_POSE_PATH),
            upright_ticks: SO101_DEFAULT_UPRIGHT_TICKS,
            rest_pose_path: None,
            rest_ticks: DEFAULT_REST_TICKS,
            overcurrent_limit_ma: DEFAULT_OVERCURRENT_MA,
        }
    }
}

/// Pre-encoded 12-byte neutral rover UDP heartbeat packet:
/// `[0x50, 0x4B, 0x52, 0x56 ("PKRV"), seq=0u32 LE, throttle=1500u16 LE, steer=1500u16 LE]`.
const ROVER_NEUTRAL_UDP_PACKET: [u8; 12] = [
    b'P',
    b'K',
    b'R',
    b'V',
    0,
    0,
    0,
    0,
    (ROVER_NEUTRAL_US & 0xFF) as u8,
    (ROVER_NEUTRAL_US >> 8) as u8,
    (ROVER_NEUTRAL_US & 0xFF) as u8,
    (ROVER_NEUTRAL_US >> 8) as u8,
];

/// Corridor buggy RC ESC/steering PWM sink (real UDP or mock).
pub trait RoverControlSink: Send + Sync {
    fn send_pwm(&self, throttle_us: u16, steer_us: u16) -> std::io::Result<()>;
    /// Zero-allocation synchronous neutral (`1500 us`) stop packet dispatch.
    fn hard_stop_neutral_now(&self) -> u64;
}

/// Real non-blocking UDP rover heartbeat sink talking to the ESP32 hardware-watchdog ESC bridge.
pub struct UdpRoverSink {
    sock: UdpSocket,
    target: SocketAddr,
    seq: AtomicU32,
}

impl UdpRoverSink {
    pub fn new(target: SocketAddr) -> std::io::Result<Arc<Self>> {
        let sock = UdpSocket::bind("0.0.0.0:0")?;
        sock.set_nonblocking(true)?;
        Ok(Arc::new(Self {
            sock,
            target,
            seq: AtomicU32::new(1),
        }))
    }
}

impl RoverControlSink for UdpRoverSink {
    fn send_pwm(&self, throttle_us: u16, steer_us: u16) -> std::io::Result<()> {
        let seq = self.seq.fetch_add(1, Ordering::Relaxed);
        let mut pkt = [0u8; 12];
        pkt[0..4].copy_from_slice(b"PKRV");
        pkt[4..8].copy_from_slice(&seq.to_le_bytes());
        pkt[8..10].copy_from_slice(&throttle_us.to_le_bytes());
        pkt[10..12].copy_from_slice(&steer_us.to_le_bytes());
        let _ = self.sock.send_to(&pkt, self.target)?;
        Ok(())
    }

    fn hard_stop_neutral_now(&self) -> u64 {
        let _ = self.sock.send_to(&ROVER_NEUTRAL_UDP_PACKET, self.target);
        monotonic_us()
    }
}

/// Synchronous `EmergencyStopSink` dispatching hardware E-STOP to arm, hand, rover,
/// and any optional auxiliary actuator (such as the 2-DOF PWM camera arm) simultaneously!
pub struct CompositeEstopSink {
    arm_bus: Arc<dyn ServoBus>,
    hand_bus: Arc<dyn ServoBus>,
    rover: Arc<dyn RoverControlSink>,
    extra: Option<Arc<dyn EmergencyStopSink>>,
}

impl CompositeEstopSink {
    pub fn new(
        arm_bus: Arc<dyn ServoBus>,
        hand_bus: Arc<dyn ServoBus>,
        rover: Arc<dyn RoverControlSink>,
    ) -> Arc<Self> {
        Arc::new(Self {
            arm_bus,
            hand_bus,
            rover,
            extra: None,
        })
    }

    /// Attaches an auxiliary synchronous `EmergencyStopSink` (e.g. `CamArmController`)
    /// so E-STOP relaxes hardware PWM in the same `< 1 ms` critical path.
    pub fn with_extra(
        arm_bus: Arc<dyn ServoBus>,
        hand_bus: Arc<dyn ServoBus>,
        rover: Arc<dyn RoverControlSink>,
        extra: Arc<dyn EmergencyStopSink>,
    ) -> Arc<Self> {
        Arc::new(Self {
            arm_bus,
            hand_bus,
            rover,
            extra: Some(extra),
        })
    }
}

impl EmergencyStopSink for CompositeEstopSink {
    fn hard_stop_now(&self, reason: CrashReason) -> u64 {
        let _ = self.arm_bus.hard_stop_now(reason);
        let _ = self.hand_bus.hard_stop_now(reason);
        if let Some(extra) = &self.extra {
            let _ = extra.hard_stop_now(reason);
        }
        self.rover.hard_stop_neutral_now()
    }
}

/// Coordinates bounded execution across SO-101 arm (`STS3215`), Amazing Hand (`SCS0009`), and rover.
pub struct RobotActuator {
    arm_bus: Arc<dyn ServoBus>,
    hand_bus: Arc<dyn ServoBus>,
    rover: Arc<dyn RoverControlSink>,
    arm_limits: [JointLimit; SO101_JOINT_COUNT],
    hand_limits: [JointLimit; AMAZING_HAND_JOINT_COUNT],
    state: RwLock<ArmHandState>,
    pose_cfg: RwLock<PoseConfig>,
    overcurrent_aborts: AtomicU64,
    consecutive_overcurrent: Mutex<[u8; SO101_JOINT_COUNT]>,
}

impl RobotActuator {
    pub fn new(
        arm_bus: Arc<dyn ServoBus>,
        hand_bus: Arc<dyn ServoBus>,
        rover: Arc<dyn RoverControlSink>,
    ) -> Arc<Self> {
        let mut init = ArmHandState::idle(monotonic_us());
        for i in 0..SO101_JOINT_COUNT {
            init.arm[i].online = true;
            init.arm_joints[i].min_ticks = SO101_MIN_SAFE_TICKS;
            init.arm_joints[i].max_ticks = SO101_MAX_SAFE_TICKS;
        }
        for i in 0..AMAZING_HAND_JOINT_COUNT {
            init.hand[i].online = true;
        }
        Arc::new(Self {
            arm_bus,
            hand_bus,
            rover,
            arm_limits: SO101_DEFAULT_LIMITS,
            hand_limits: AMAZING_HAND_DEFAULT_LIMITS,
            state: RwLock::new(init),
            pose_cfg: RwLock::new(PoseConfig::default()),
            overcurrent_aborts: AtomicU64::new(0),
            consecutive_overcurrent: Mutex::new([0u8; SO101_JOINT_COUNT]),
        })
    }

    pub fn estop_sink(&self) -> Arc<CompositeEstopSink> {
        CompositeEstopSink::new(
            Arc::clone(&self.arm_bus),
            Arc::clone(&self.hand_bus),
            Arc::clone(&self.rover),
        )
    }

    pub fn estop_sink_with_extra(
        &self,
        extra: Arc<dyn EmergencyStopSink>,
    ) -> Arc<CompositeEstopSink> {
        CompositeEstopSink::with_extra(
            Arc::clone(&self.arm_bus),
            Arc::clone(&self.hand_bus),
            Arc::clone(&self.rover),
            extra,
        )
    }

    /// Returns the latest cached `ArmHandState` with 0 us serial I/O blocking.
    pub fn state(&self) -> ArmHandState {
        *self.state.read().expect("actuator state read")
    }

    /// Alias for `state()`: returns the cached `ArmHandState` snapshot without touching serial I/O.
    #[inline]
    pub fn latest_arm_state(&self) -> ArmHandState {
        self.state()
    }

    /// Overrides the JSON path checked when executing `ArmPreset::Upright`.
    pub fn set_upright_pose_path(&self, path: impl Into<PathBuf>) {
        if let Ok(mut cfg) = self.pose_cfg.write() {
            cfg.upright_pose_path = path.into();
        }
    }

    /// Overrides the fallback upright calibration ticks used if the JSON file is absent.
    pub fn set_upright_ticks(&self, ticks: [u16; SO101_JOINT_COUNT]) {
        if let Ok(mut cfg) = self.pose_cfg.write() {
            cfg.upright_ticks = ticks.map(|t| t.clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS));
        }
    }

    /// Overrides the optional JSON path checked when executing `ArmPreset::Rest`.
    pub fn set_rest_pose_path(&self, path: impl Into<PathBuf>) {
        if let Ok(mut cfg) = self.pose_cfg.write() {
            cfg.rest_pose_path = Some(path.into());
        }
    }

    /// Overrides the fallback rest pose ticks.
    pub fn set_rest_ticks(&self, ticks: [u16; SO101_JOINT_COUNT]) {
        if let Ok(mut cfg) = self.pose_cfg.write() {
            cfg.rest_ticks = ticks.map(|t| t.clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS));
        }
    }

    /// Configures the live per-joint overcurrent abort threshold in milliamps (default `900.0 mA`).
    pub fn set_overcurrent_limit_ma(&self, limit_ma: f32) {
        if limit_ma.is_finite() && limit_ma > 0.0 {
            if let Ok(mut cfg) = self.pose_cfg.write() {
                cfg.overcurrent_limit_ma = limit_ma;
            }
        }
    }

    /// Total number of overcurrent or hardware-status soft-hold/abort trips observed.
    pub fn overcurrent_abort_count(&self) -> u64 {
        self.overcurrent_aborts.load(Ordering::Relaxed)
    }

    /// Resolves the target ticks for a named `ArmPreset`, loading JSON calibration if present.
    pub fn resolve_preset_ticks(&self, preset: ArmPreset) -> [u16; SO101_JOINT_COUNT] {
        let cfg = self.pose_cfg.read().expect("pose_cfg read").clone();
        match preset {
            ArmPreset::Upright => {
                load_pose_ticks_from_json(&cfg.upright_pose_path).unwrap_or(cfg.upright_ticks)
            }
            ArmPreset::Rest => cfg
                .rest_pose_path
                .as_deref()
                .and_then(load_pose_ticks_from_json)
                .unwrap_or(cfg.rest_ticks),
        }
    }

    /// Polls all 6 SO-101 joints over `arm_bus` into a local stack buffer (never holding the
    /// `state` lock during serial I/O!), updates `arm_joints` + legacy `arm` + `arm_connected` +
    /// `arm_torque_enabled`, and enforces the live overcurrent/hardware-status guard.
    pub fn poll_telemetry(&self) -> ArmHandState {
        let limit_ma = self
            .pose_cfg
            .read()
            .map(|c| c.overcurrent_limit_ma)
            .unwrap_or(DEFAULT_OVERCURRENT_MA);

        let mut polled: [Option<JointTelemetry>; SO101_JOINT_COUNT] = [None; SO101_JOINT_COUNT];
        for (i, slot) in polled.iter_mut().enumerate() {
            let id = self.arm_limits[i].id;
            if let Ok(jt) = self.arm_bus.read_joint_telemetry(id) {
                *slot = Some(jt);
            }
        }

        let mut any_fault = false;
        let mut torque_cut = false;
        for (i, maybe_jt) in polled.iter().enumerate() {
            let Some(jt) = maybe_jt else {
                continue;
            };
            if !jt.valid {
                continue;
            }
            if jt.status != 0 {
                any_fault = true;
                torque_cut = true;
                self.overcurrent_aborts.fetch_add(1, Ordering::Relaxed);
                error!(
                    joint_id = jt.id,
                    status = format_args!("0x{:02x}", jt.status),
                    current_ma = jt.current_ma,
                    "SO-101 hardware status fault during telemetry poll — disabling torque!"
                );
                let _ = self.arm_bus.set_torque_all(false);
                if let Ok(mut cnt) = self.consecutive_overcurrent.lock() {
                    cnt[i] = 0;
                }
            } else if jt.current_ma > limit_ma {
                any_fault = true;
                self.overcurrent_aborts.fetch_add(1, Ordering::Relaxed);
                let streak = {
                    let mut cnt = self.consecutive_overcurrent.lock().expect("oc counter");
                    cnt[i] = cnt[i].saturating_add(1);
                    cnt[i]
                };
                if streak >= 2 {
                    torque_cut = true;
                    error!(
                        joint_id = jt.id,
                        current_ma = jt.current_ma,
                        limit_ma,
                        streak,
                        "SO-101 sustained overcurrent — disabling bus torque!"
                    );
                    let _ = self.arm_bus.set_torque_all(false);
                } else {
                    let hold_ticks = jt
                        .pos_ticks
                        .clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS);
                    warn!(
                        joint_id = jt.id,
                        current_ma = jt.current_ma,
                        limit_ma,
                        hold_ticks,
                        "SO-101 overcurrent guard tripped — issuing immediate soft hold!"
                    );
                    let _ = self.arm_bus.write_pos_ex(
                        jt.id,
                        DEFAULT_ARM_ACC,
                        hold_ticks,
                        0,
                        60,
                        SOFT_HOLD_TORQUE_LIMIT,
                    );
                }
            } else if let Ok(mut cnt) = self.consecutive_overcurrent.lock() {
                cnt[i] = 0;
            }
        }

        let now = monotonic_us();
        let mut st = self.state.write().expect("actuator state write");
        let mut any_valid = false;
        let mut any_torque = false;
        for (i, maybe_jt) in polled.iter().enumerate() {
            if let Some(mut jt) = *maybe_jt {
                if torque_cut {
                    jt.torque_enabled = false;
                }
                any_valid |= jt.valid;
                any_torque |= jt.torque_enabled;
                st.arm_joints[i] = jt;
                let prev_spd = st.arm[i].speed_ticks;
                st.arm[i] = jt.to_servo_joint_state(prev_spd);
            } else {
                st.arm_joints[i].valid = false;
                st.arm[i].online = false;
                if torque_cut {
                    st.arm_joints[i].torque_enabled = false;
                    st.arm[i].torque_enabled = false;
                }
            }
        }
        st.arm_connected = any_valid;
        st.arm_torque_enabled = if torque_cut { false } else { any_torque };
        if any_fault {
            st.arm_moving = false;
        }
        st.updated_us = now;
        *st
    }

    /// Spawns a dedicated non-blocking background telemetry poller thread at `poll_hz` (10-15 Hz).
    pub fn start_telemetry_poller(self: &Arc<Self>, poll_hz: f32) -> std::io::Result<ArmPoller> {
        ArmPoller::spawn(Arc::clone(self), ArmPollerConfig { poll_hz })
    }

    /// Issues an immediate soft hold at each valid joint's present position (with reduced torque).
    pub fn soft_hold_arm(&self) -> Result<ArmHandState, ServoError> {
        let snapshot = self.state();
        for i in 0..SO101_JOINT_COUNT {
            let jt = snapshot.arm_joints[i];
            let id = self.arm_limits[i].id;
            let hold_ticks = jt
                .pos_ticks
                .clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS);
            self.arm_bus.write_pos_ex(
                id,
                DEFAULT_ARM_ACC,
                hold_ticks,
                0,
                60,
                SOFT_HOLD_TORQUE_LIMIT,
            )?;
        }
        let mut st = self.state.write().expect("actuator state write");
        st.arm_moving = false;
        st.updated_us = monotonic_us();
        Ok(*st)
    }

    fn check_live_safety_before_move(&self, indices: &[usize]) -> Result<(), ServoError> {
        let limit_ma = self
            .pose_cfg
            .read()
            .map(|c| c.overcurrent_limit_ma)
            .unwrap_or(DEFAULT_OVERCURRENT_MA);

        for &i in indices {
            let id = self.arm_limits[i].id;
            let Ok(jt) = self.arm_bus.read_joint_telemetry(id) else {
                continue;
            };
            if !jt.valid {
                continue;
            }
            if jt.status != 0 {
                self.overcurrent_aborts.fetch_add(1, Ordering::Relaxed);
                let _ = self.arm_bus.set_torque_all(false);
                if let Ok(mut st) = self.state.write() {
                    let mut updated = jt;
                    updated.torque_enabled = false;
                    st.arm_joints[i] = updated;
                    st.arm[i] = updated.to_servo_joint_state(0);
                    st.arm_moving = false;
                    st.arm_torque_enabled = false;
                    st.updated_us = monotonic_us();
                }
                return Err(ServoError::HardwareFault {
                    id: jt.id,
                    status: jt.status,
                    current_ma: jt.current_ma,
                });
            }
            if jt.current_ma > limit_ma {
                self.overcurrent_aborts.fetch_add(1, Ordering::Relaxed);
                let streak = {
                    let mut cnt = self.consecutive_overcurrent.lock().expect("oc counter");
                    cnt[i] = cnt[i].saturating_add(1);
                    cnt[i]
                };
                let cut_torque = streak >= 2;
                if cut_torque {
                    let _ = self.arm_bus.set_torque_all(false);
                } else {
                    let hold_ticks = jt
                        .pos_ticks
                        .clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS);
                    let _ = self.arm_bus.write_pos_ex(
                        jt.id,
                        DEFAULT_ARM_ACC,
                        hold_ticks,
                        0,
                        60,
                        SOFT_HOLD_TORQUE_LIMIT,
                    );
                }
                if let Ok(mut st) = self.state.write() {
                    let mut updated = jt;
                    if cut_torque {
                        updated.torque_enabled = false;
                        st.arm_torque_enabled = false;
                    }
                    st.arm_joints[i] = updated;
                    st.arm[i] = updated.to_servo_joint_state(0);
                    st.arm_moving = false;
                    st.updated_us = monotonic_us();
                }
                return Err(ServoError::Overcurrent {
                    id: jt.id,
                    current_ma: jt.current_ma,
                    limit_ma,
                });
            }
        }
        Ok(())
    }

    /// Executes an already safety-authorized `RobotAction` (alias for `execute_authorized`).
    #[inline]
    pub fn execute(&self, action: &RobotAction) -> Result<ArmHandState, ServoError> {
        self.execute_authorized(action)
    }

    pub fn update_corridor_tag(&self, forward: bool, z_mm: u16, seen_us: u64) {
        if let Ok(mut st) = self.state.write() {
            if forward {
                st.rover.front_tag_z_mm = z_mm;
                st.rover.last_front_tag_us = seen_us;
            } else {
                st.rover.rear_tag_z_mm = z_mm;
                st.rover.last_rear_tag_us = seen_us;
            }
            st.updated_us = seen_us;
        }
    }

    /// Executes an already safety-authorized `RobotAction` with soft joint & velocity clamping.
    pub fn execute_authorized(&self, action: &RobotAction) -> Result<ArmHandState, ServoError> {
        let now = monotonic_us();
        match *action {
            RobotAction::MoveArm {
                joints_rad,
                speed_fraction,
            } => {
                let mut targets = [(0u8, 0u16, 0u16); SO101_JOINT_COUNT];
                let mut clamped_rads = [0f32; SO101_JOINT_COUNT];
                for i in 0..SO101_JOINT_COUNT {
                    let lim = self.arm_limits[i];
                    let (r, ticks) = lim.clamp_rad_to_ticks(joints_rad[i]);
                    let spd = lim.clamp_speed_ticks(speed_fraction);
                    clamped_rads[i] = r;
                    targets[i] = (lim.id, ticks, spd);
                }
                self.arm_bus.sync_write_targets(&targets)?;
                let mut st = self.state.write().expect("state write");
                for i in 0..SO101_JOINT_COUNT {
                    st.arm[i].position_rad = clamped_rads[i];
                    st.arm[i].position_ticks = targets[i].1;
                    st.arm[i].speed_ticks = targets[i].2 as i16;
                    st.arm[i].torque_enabled = true;
                    st.arm_joints[i].pos_ticks = targets[i].1;
                    st.arm_joints[i].rad = clamped_rads[i];
                    st.arm_joints[i].deg = clamped_rads[i].to_degrees();
                    st.arm_joints[i].torque_enabled = true;
                }
                st.arm_moving = true;
                st.arm_torque_enabled = true;
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::MoveArmDelta {
                delta_rad,
                speed_fraction,
            } => {
                let current = self.state();
                let mut abs_rad = [0f32; SO101_JOINT_COUNT];
                for i in 0..SO101_JOINT_COUNT {
                    abs_rad[i] = current.arm[i].position_rad + delta_rad[i];
                }
                self.execute_authorized(&RobotAction::MoveArm {
                    joints_rad: abs_rad,
                    speed_fraction,
                })
            }
            RobotAction::MoveArmTicks {
                ticks,
                speed,
                torque_limit,
            } => {
                let active_indices: Vec<usize> = ticks
                    .iter()
                    .enumerate()
                    .filter_map(|(i, t)| t.map(|_| i))
                    .collect();

                if active_indices.is_empty() {
                    let mut st = self.state.write().expect("state write");
                    st.updated_us = now;
                    return Ok(*st);
                }

                // Live overcurrent & hardware-status guard prior to issuing motion!
                self.check_live_safety_before_move(&active_indices)?;

                let tq = torque_limit
                    .unwrap_or(DEFAULT_ARM_TORQUE_LIMIT)
                    .clamp(1, STS3215_MAX_TORQUE_LIMIT);
                let mut applied: [Option<(u16, u16, f32)>; SO101_JOINT_COUNT] =
                    [None; SO101_JOINT_COUNT];

                for &i in &active_indices {
                    let lim = self.arm_limits[i];
                    let raw_tick = ticks[i].unwrap();
                    let clamped_tick = raw_tick.clamp(SO101_MIN_SAFE_TICKS, SO101_MAX_SAFE_TICKS);
                    let spd = speed
                        .unwrap_or(DEFAULT_ARM_SPEED_TICKS)
                        .clamp(1, lim.max_speed_ticks);
                    self.arm_bus.write_pos_ex(
                        lim.id,
                        DEFAULT_ARM_ACC,
                        clamped_tick,
                        0,
                        spd,
                        tq,
                    )?;
                    applied[i] = Some((clamped_tick, spd, lim.ticks_to_rad(clamped_tick)));
                }

                let mut st = self.state.write().expect("state write");
                for (i, item) in applied.iter().enumerate() {
                    if let Some((clamped_tick, spd, rad)) = *item {
                        st.arm[i].position_ticks = clamped_tick;
                        st.arm[i].position_rad = rad;
                        st.arm[i].speed_ticks = spd as i16;
                        st.arm[i].torque_enabled = true;
                        st.arm_joints[i].pos_ticks = clamped_tick;
                        st.arm_joints[i].rad = rad;
                        st.arm_joints[i].deg = rad.to_degrees();
                        st.arm_joints[i].torque_enabled = true;
                        st.arm_joints[i].min_ticks = SO101_MIN_SAFE_TICKS;
                        st.arm_joints[i].max_ticks = SO101_MAX_SAFE_TICKS;
                    }
                }
                st.arm_moving = true;
                st.arm_torque_enabled = true;
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::SetArmTorque { enabled } => {
                self.arm_bus.set_torque_all(enabled)?;
                if !enabled {
                    if let Ok(mut cnt) = self.consecutive_overcurrent.lock() {
                        *cnt = [0u8; SO101_JOINT_COUNT];
                    }
                }
                let mut st = self.state.write().expect("state write");
                for i in 0..SO101_JOINT_COUNT {
                    st.arm[i].torque_enabled = enabled;
                    st.arm_joints[i].torque_enabled = enabled;
                }
                st.arm_torque_enabled = enabled;
                if !enabled {
                    st.arm_moving = false;
                }
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::GoPreset { preset } => {
                let target_ticks = self.resolve_preset_ticks(preset);
                self.execute_authorized(&RobotAction::MoveArmTicks {
                    ticks: target_ticks.map(Some),
                    speed: Some(DEFAULT_ARM_SPEED_TICKS),
                    torque_limit: Some(DEFAULT_ARM_TORQUE_LIMIT),
                })
            }
            RobotAction::SetHand {
                joints_rad,
                speed_fraction,
            } => {
                let mut targets = [(0u8, 0u16, 0u16); AMAZING_HAND_JOINT_COUNT];
                let mut clamped_rads = [0f32; AMAZING_HAND_JOINT_COUNT];
                for i in 0..AMAZING_HAND_JOINT_COUNT {
                    let lim = self.hand_limits[i];
                    let (r, ticks) = lim.clamp_rad_to_ticks(joints_rad[i]);
                    let spd = lim.clamp_speed_ticks(speed_fraction);
                    clamped_rads[i] = r;
                    targets[i] = (lim.id, ticks, spd);
                }
                self.hand_bus.sync_write_targets(&targets)?;
                let mut st = self.state.write().expect("state write");
                for i in 0..AMAZING_HAND_JOINT_COUNT {
                    st.hand[i].position_rad = clamped_rads[i];
                    st.hand[i].position_ticks = targets[i].1;
                    st.hand[i].speed_ticks = targets[i].2 as i16;
                    st.hand[i].torque_enabled = true;
                }
                st.hand_moving = true;
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::SetRover {
                throttle_us,
                steer_us,
                duration_ms: _,
            } => {
                self.rover.send_pwm(throttle_us, steer_us)?;
                let mut st = self.state.write().expect("state write");
                st.rover.throttle_us = throttle_us;
                st.rover.steer_us = steer_us;
                st.rover.moving = throttle_us != ROVER_NEUTRAL_US;
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::Stop => {
                let _ = self.rover.hard_stop_neutral_now();
                let mut st = self.state.write().expect("state write");
                st.arm_moving = false;
                st.hand_moving = false;
                st.rover.throttle_us = ROVER_NEUTRAL_US;
                st.rover.steer_us = ROVER_NEUTRAL_US;
                st.rover.moving = false;
                st.updated_us = now;
                Ok(*st)
            }
            RobotAction::Wait { duration_ms: _ }
            | RobotAction::MoveCamArm { .. }
            | RobotAction::RelaxCamArm => {
                let mut st = self.state.write().expect("state write");
                st.updated_us = now;
                Ok(*st)
            }
        }
    }
}

/// Configuration for the dedicated non-blocking SO-101 background telemetry poller.
#[derive(Debug, Clone, Copy)]
pub struct ArmPollerConfig {
    /// Polling frequency in Hz (default `12.0` Hz; clamped to `1.0..=50.0` Hz).
    pub poll_hz: f32,
}

impl Default for ArmPollerConfig {
    fn default() -> Self {
        Self {
            poll_hz: DEFAULT_ARM_POLL_HZ,
        }
    }
}

/// Background OS thread polling all 6 SO-101 joints at ~10-15 Hz into `RobotActuator`'s
/// non-blocking snapshot so `/ws/telemetry` and LLM readers never block on serial I/O.
pub struct ArmPoller {
    stop: Arc<AtomicBool>,
    poll_count: Arc<AtomicU64>,
    actuator: Arc<RobotActuator>,
    thread: Option<JoinHandle<()>>,
}

impl ArmPoller {
    pub fn spawn(actuator: Arc<RobotActuator>, cfg: ArmPollerConfig) -> std::io::Result<Self> {
        let hz = if cfg.poll_hz.is_finite() {
            cfg.poll_hz.clamp(1.0, 50.0)
        } else {
            DEFAULT_ARM_POLL_HZ
        };
        let period = Duration::from_secs_f32(1.0 / hz);
        let stop = Arc::new(AtomicBool::new(false));
        let poll_count = Arc::new(AtomicU64::new(0));

        let stop_t = Arc::clone(&stop);
        let count_t = Arc::clone(&poll_count);
        let act_t = Arc::clone(&actuator);

        let handle = thread::Builder::new()
            .name("picker-arm-poll".to_string())
            .spawn(move || {
                while !stop_t.load(Ordering::Acquire) {
                    let tick_t0 = monotonic_us();
                    let _ = act_t.poll_telemetry();
                    count_t.fetch_add(1, Ordering::Relaxed);

                    let elapsed_us = monotonic_us().saturating_sub(tick_t0);
                    let period_us = period.as_micros() as u64;
                    if elapsed_us < period_us {
                        let mut rem = Duration::from_micros(period_us - elapsed_us);
                        let step = Duration::from_millis(10);
                        while !rem.is_zero() && !stop_t.load(Ordering::Acquire) {
                            let s = rem.min(step);
                            thread::sleep(s);
                            rem = rem.saturating_sub(s);
                        }
                    }
                }
            })?;

        Ok(Self {
            stop,
            poll_count,
            actuator,
            thread: Some(handle),
        })
    }

    /// Returns the latest cached `ArmHandState` snapshot with 0 us blocking.
    #[inline]
    pub fn latest_state(&self) -> ArmHandState {
        self.actuator.latest_arm_state()
    }

    /// Total number of completed 6-joint telemetry poll cycles.
    pub fn poll_count(&self) -> u64 {
        self.poll_count.load(Ordering::Relaxed)
    }

    /// Total overcurrent / hardware-status guard trips detected by the actuator.
    pub fn fault_abort_count(&self) -> u64 {
        self.actuator.overcurrent_abort_count()
    }

    /// Signals the background poller thread to exit cleanly and joins it.
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

impl Drop for ArmPoller {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mock::{MockRoverSink, MockServoBus};
    use crate::protocol::{
        ServoSeries, BROADCAST_TORQUE_ON, ESTOP_BROADCAST_TORQUE_OFF, INST_WRITE, REG_ACC,
        REG_TORQUE_ENABLE, REG_TORQUE_LIMIT_L,
    };

    fn make_test_actuator() -> (Arc<MockServoBus>, Arc<RobotActuator>) {
        let arm_bus = MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048);
        let hand_bus = MockServoBus::new(
            ServoSeries::Scs0009,
            &[11, 12, 13, 14, 15, 16, 17, 18],
            512,
        );
        let rover = MockRoverSink::new();
        let act = RobotActuator::new(arm_bus.clone(), hand_bus, rover);
        (arm_bus, act)
    }

    #[test]
    fn move_arm_ticks_clamps_bounds_and_uses_exact_feetech_write_order() {
        let (arm_bus, act) = make_test_actuator();
        arm_bus.clear_command_frames();

        let st = act
            .execute(&RobotAction::MoveArmTicks {
                ticks: [Some(50), None, Some(4050), None, None, None],
                speed: None,
                torque_limit: None,
            })
            .unwrap();

        // Clamped strictly to [350..=3750]
        assert_eq!(st.arm_joints[0].pos_ticks, SO101_MIN_SAFE_TICKS);
        assert_eq!(st.arm_joints[2].pos_ticks, SO101_MAX_SAFE_TICKS);
        assert_eq!(st.arm[0].position_ticks, SO101_MIN_SAFE_TICKS);
        assert_eq!(st.arm[2].position_ticks, SO101_MAX_SAFE_TICKS);
        assert!(st.arm_moving);
        assert!(st.arm_torque_enabled);

        // Verify conservative defaults (torque_limit=480, acc=15, speed=220)
        assert_eq!(arm_bus.joint_torque_limit(1), Some(DEFAULT_ARM_TORQUE_LIMIT));
        assert_eq!(arm_bus.joint_acc(1), Some(DEFAULT_ARM_ACC));

        // Verify EXACT 3-frame Feetech write sequence for each commanded joint (ID 1, then ID 3):
        //   1) Torque_Enable (40) = 1
        //   2) Torque_Limit  (48) = 480
        //   3) WritePosEx    (41..=47) = [acc=15, pos_lo, pos_hi, 0, 0, spd_lo=220, spd_hi=0]
        let frames = arm_bus.command_frames();
        assert_eq!(frames.len(), 6);
        assert_eq!(frames[0].bytes[2], 1);
        assert_eq!(frames[0].bytes[4], INST_WRITE);
        assert_eq!(frames[0].bytes[5], REG_TORQUE_ENABLE);
        assert_eq!(frames[0].bytes[6], 1);

        assert_eq!(frames[1].bytes[2], 1);
        assert_eq!(frames[1].bytes[5], REG_TORQUE_LIMIT_L);
        assert_eq!(&frames[1].bytes[6..8], &DEFAULT_ARM_TORQUE_LIMIT.to_le_bytes());

        assert_eq!(frames[2].bytes[2], 1);
        assert_eq!(frames[2].bytes[5], REG_ACC);
        assert_eq!(frames[2].bytes[6], DEFAULT_ARM_ACC);
        assert_eq!(&frames[2].bytes[7..9], &SO101_MIN_SAFE_TICKS.to_le_bytes());
        assert_eq!(&frames[2].bytes[9..11], &0u16.to_le_bytes());
        assert_eq!(
            &frames[2].bytes[11..13],
            &DEFAULT_ARM_SPEED_TICKS.to_le_bytes()
        );
    }

    #[test]
    fn set_arm_torque_dispatches_estop_broadcast_off_and_broadcast_on() {
        let (arm_bus, act) = make_test_actuator();
        arm_bus.clear_command_frames();

        let st_off = act
            .execute(&RobotAction::SetArmTorque { enabled: false })
            .unwrap();
        assert!(!st_off.arm_torque_enabled);
        assert!(!st_off.arm_moving);
        assert!(st_off.arm_joints.iter().all(|j| !j.torque_enabled));

        let st_on = act
            .execute(&RobotAction::SetArmTorque { enabled: true })
            .unwrap();
        assert!(st_on.arm_torque_enabled);
        assert!(st_on.arm_joints.iter().all(|j| j.torque_enabled));

        let frames = arm_bus.command_frames();
        assert_eq!(frames.len(), 2);
        assert_eq!(frames[0].bytes, ESTOP_BROADCAST_TORQUE_OFF);
        assert_eq!(frames[1].bytes, BROADCAST_TORQUE_ON);
    }

    #[test]
    fn go_preset_loads_json_upright_pose_and_falls_back_to_default() {
        let (_arm_bus, act) = make_test_actuator();

        // Missing file -> falls back cleanly to live-verified upright defaults.
        let missing = std::env::temp_dir().join("picker_nonexistent_upright_pose.json");
        act.set_upright_pose_path(&missing);
        let st_def = act
            .execute(&RobotAction::GoPreset {
                preset: ArmPreset::Upright,
            })
            .unwrap();
        for (i, &exp) in SO101_DEFAULT_UPRIGHT_TICKS.iter().enumerate() {
            assert_eq!(st_def.arm_joints[i].pos_ticks, exp);
        }

        // Real JSON map format matching `/home/pi/so101_upright_pose.json`
        let tmp_json = std::env::temp_dir().join(format!(
            "picker_upright_test_{}_{}.json",
            std::process::id(),
            monotonic_ns_seed()
        ));
        std::fs::write(
            &tmp_json,
            r#"{"1":2000,"2":2010,"3":2020,"4":1900,"5":2050,"6":2060}"#,
        )
        .unwrap();
        act.set_upright_pose_path(&tmp_json);

        let st_json = act
            .execute(&RobotAction::GoPreset {
                preset: ArmPreset::Upright,
            })
            .unwrap();
        assert_eq!(st_json.arm_joints[0].pos_ticks, 2000);
        assert_eq!(st_json.arm_joints[3].pos_ticks, 1900);
        assert_eq!(st_json.arm_joints[5].pos_ticks, 2060);

        let st_rest = act
            .execute(&RobotAction::GoPreset {
                preset: ArmPreset::Rest,
            })
            .unwrap();
        for (i, &exp) in DEFAULT_REST_TICKS.iter().enumerate() {
            assert_eq!(st_rest.arm_joints[i].pos_ticks, exp);
        }

        let _ = std::fs::remove_file(&tmp_json);

        // Verify pose JSON parser accepts pretty-printed Pi map, array, clamping, and rejects bad inputs.
        let pi_fmt = "{\n  \"1\": 2047,\n  \"2\": 2040,\n  \"3\": 2081,\n  \"4\": 1879,\n  \"5\": 2048,\n  \"6\": 2048\n}\n";
        assert_eq!(parse_pose_ticks_json(pi_fmt), Some(SO101_DEFAULT_UPRIGHT_TICKS));
        assert_eq!(
            parse_pose_ticks_json("[100, 2040, 2081, 1879, 2048, 4050]"),
            Some([350, 2040, 2081, 1879, 2048, 3750])
        );
        assert_eq!(parse_pose_ticks_json(r#"{"1":5000,"2":2040,"3":2081,"4":1879,"5":2048,"6":2048}"#), None);
        assert_eq!(parse_pose_ticks_json(r#"{"1":2047,"2":2040}"#), None);
        assert_eq!(parse_pose_ticks_json("not json"), None);
    }

    #[test]
    fn live_overcurrent_and_hardware_status_guards_trigger_soft_hold_and_abort() {
        let (arm_bus, act) = make_test_actuator();

        // 1. Overcurrent (> 900 mA) on joint 3 aborts MoveArmTicks and issues soft-hold.
        arm_bus.set_joint_current_ma(3, 950.0);
        arm_bus.clear_command_frames();
        let err = act
            .execute(&RobotAction::MoveArmTicks {
                ticks: [None, None, Some(2600), None, None, None],
                speed: Some(220),
                torque_limit: Some(480),
            })
            .unwrap_err();
        assert!(matches!(err, ServoError::Overcurrent { id: 3, .. }));
        assert_eq!(act.overcurrent_abort_count(), 1);
        // Must NOT have moved joint 3 to 2600 (soft-held at 2048!)
        assert_eq!(arm_bus.read_joint_telemetry(3).unwrap().pos_ticks, 2048);

        // 2. Sustained overcurrent on next poll escalates to broadcast torque off!
        arm_bus.clear_command_frames();
        let st_polled = act.poll_telemetry();
        assert!(!st_polled.arm_torque_enabled);
        assert!(!st_polled.arm_moving);
        assert!(arm_bus
            .command_frames()
            .iter()
            .any(|f| f.bytes == ESTOP_BROADCAST_TORQUE_OFF));

        // 3. Hardware status fault (`status != 0`) immediately cuts torque and aborts!
        arm_bus.set_joint_current_ma(3, 50.0);
        act.execute(&RobotAction::SetArmTorque { enabled: true })
            .unwrap();
        arm_bus.set_joint_status(2, 0x20);
        arm_bus.clear_command_frames();
        let err_hw = act
            .execute(&RobotAction::GoPreset {
                preset: ArmPreset::Upright,
            })
            .unwrap_err();
        assert!(matches!(
            err_hw,
            ServoError::HardwareFault {
                id: 2,
                status: 0x20,
                ..
            }
        ));
        assert!(arm_bus
            .command_frames()
            .iter()
            .any(|f| f.bytes == ESTOP_BROADCAST_TORQUE_OFF));
    }

    #[test]
    fn background_arm_poller_updates_snapshot_non_blocking() {
        let (arm_bus, act) = make_test_actuator();
        arm_bus.set_joint_current_ma(1, 130.0);
        arm_bus.write_pos_ex(1, 15, 2222, 0, 220, 480).unwrap();

        let mut poller = act.start_telemetry_poller(25.0).unwrap();
        for _ in 0..30 {
            if poller.poll_count() >= 2 {
                break;
            }
            thread::sleep(Duration::from_millis(10));
        }
        assert!(poller.poll_count() >= 2);

        let t0 = monotonic_us();
        let snap = poller.latest_state();
        let read_us = monotonic_us().saturating_sub(t0);
        assert!(read_us < 1_000, "snapshot read took {} us", read_us);
        assert!(snap.arm_connected);
        assert!(snap.arm_torque_enabled);
        assert_eq!(snap.arm_joints[0].pos_ticks, 2222);
        assert!((snap.arm_joints[0].current_ma - 130.0).abs() < 1e-3);
        assert!((snap.arm_joints[0].voltage_v - 12.2).abs() < 1e-3);
        assert!(snap.arm_joints[0].valid);

        poller.shutdown();
    }

    fn monotonic_ns_seed() -> u64 {
        picker_core::monotonic_ns()
    }
}
