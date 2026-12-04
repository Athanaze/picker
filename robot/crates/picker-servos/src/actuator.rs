//! High-level `RobotActuator`, corridor rover UDP sink, and `CompositeEstopSink`.

use std::net::{SocketAddr, UdpSocket};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, RwLock};

use picker_core::{
    monotonic_us, ArmHandState, CrashReason, EmergencyStopSink, RobotAction,
    AMAZING_HAND_JOINT_COUNT, ROVER_NEUTRAL_US, SO101_JOINT_COUNT,
};

use crate::bus::{ServoBus, ServoError};
use crate::limits::{JointLimit, AMAZING_HAND_DEFAULT_LIMITS, SO101_DEFAULT_LIMITS};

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

/// Synchronous `EmergencyStopSink` dispatching hardware E-STOP to arm, hand, and rover simultaneously!
pub struct CompositeEstopSink {
    arm_bus: Arc<dyn ServoBus>,
    hand_bus: Arc<dyn ServoBus>,
    rover: Arc<dyn RoverControlSink>,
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
        })
    }
}

impl EmergencyStopSink for CompositeEstopSink {
    fn hard_stop_now(&self, reason: CrashReason) -> u64 {
        let _ = self.arm_bus.hard_stop_now(reason);
        let _ = self.hand_bus.hard_stop_now(reason);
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
        })
    }

    pub fn estop_sink(&self) -> Arc<CompositeEstopSink> {
        CompositeEstopSink::new(
            Arc::clone(&self.arm_bus),
            Arc::clone(&self.hand_bus),
            Arc::clone(&self.rover),
        )
    }

    pub fn state(&self) -> ArmHandState {
        *self.state.read().expect("actuator state read")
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
                }
                st.arm_moving = true;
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
            RobotAction::Wait { duration_ms: _ } => {
                let mut st = self.state.write().expect("state write");
                st.updated_us = now;
                Ok(*st)
            }
        }
    }
}
