//! Zero-allocation arm, hand, and workbench corridor rover state structures.

use serde::{Deserialize, Serialize};

/// Number of Feetech STS3215 joints on the SO-101 arm.
pub const SO101_JOINT_COUNT: usize = 6;
/// Number of Feetech SCS0009 tendon servos on the Amazing Hand (4 fingers x 2).
pub const AMAZING_HAND_JOINT_COUNT: usize = 8;
/// Standard RC ESC / steering servo neutral PWM pulse width in microseconds.
pub const ROVER_NEUTRAL_US: u16 = 1500;
/// Conservative minimum safe hardware tick bound for SO-101 `STS3215` joints.
pub const SO101_MIN_SAFE_TICKS: u16 = 350;
/// Conservative maximum safe hardware tick bound for SO-101 `STS3215` joints.
pub const SO101_MAX_SAFE_TICKS: u16 = 3750;
/// Live-verified upright calibration ticks for the SO-101 Follower (`STS3215`, IDs 1..=6).
pub const SO101_DEFAULT_UPRIGHT_TICKS: [u16; SO101_JOINT_COUNT] =
    [2047, 2040, 2081, 1879, 2048, 2048];

/// Safe mechanical lower bound for the 2-DOF camera arm pan servo (`GPIO12`, degrees).
pub const CAM_ARM_PAN_MIN_DEG: f32 = -90.0;
/// Safe mechanical upper bound for the 2-DOF camera arm pan servo (`GPIO12`, degrees).
pub const CAM_ARM_PAN_MAX_DEG: f32 = 90.0;
/// Safe mechanical lower bound for the 2-DOF camera arm pitch servo (`GPIO13`, degrees).
pub const CAM_ARM_PITCH_MIN_DEG: f32 = 0.0;
/// Safe mechanical upper bound for the 2-DOF camera arm pitch servo (`GPIO13`, degrees).
pub const CAM_ARM_PITCH_MAX_DEG: f32 = 85.0;
/// Minimum safe slew speed for the 2-DOF camera boom (deg/s).
pub const CAM_ARM_MIN_SPEED_DEG_S: f32 = 5.0;
/// Maximum safe slew speed for the 2-DOF camera boom (deg/s).
pub const CAM_ARM_MAX_SPEED_DEG_S: f32 = 120.0;
/// Default smooth slew speed for the 50 cm 2-DOF camera boom (deg/s).
pub const CAM_ARM_DEFAULT_SPEED_DEG_S: f32 = 40.0;
/// Default home pan angle (degrees).
pub const CAM_ARM_HOME_PAN_DEG: f32 = 0.0;
/// Default home pitch angle (degrees).
pub const CAM_ARM_HOME_PITCH_DEG: f32 = 45.0;

/// Live status snapshot for the Raspberry Pi Hardware PWM 2-DOF Camera Arm (`Surpass Hobby S2000ML`).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CamArmStatus {
    pub connected: bool,
    pub enabled: bool,
    pub backend: String,
    pub pan_deg: f32,
    pub pitch_deg: f32,
    pub target_pan_deg: f32,
    pub target_pitch_deg: f32,
    pub pan_min_deg: f32,
    pub pan_max_deg: f32,
    pub pitch_min_deg: f32,
    pub pitch_max_deg: f32,
    pub pan_pulse_us: u32,
    pub pitch_pulse_us: u32,
}

impl CamArmStatus {
    /// Constructs a relaxed, disconnected default camera arm snapshot.
    pub fn disabled(backend: impl Into<String>) -> Self {
        Self {
            connected: false,
            enabled: false,
            backend: backend.into(),
            pan_deg: CAM_ARM_HOME_PAN_DEG,
            pitch_deg: CAM_ARM_HOME_PITCH_DEG,
            target_pan_deg: CAM_ARM_HOME_PAN_DEG,
            target_pitch_deg: CAM_ARM_HOME_PITCH_DEG,
            pan_min_deg: CAM_ARM_PAN_MIN_DEG,
            pan_max_deg: CAM_ARM_PAN_MAX_DEG,
            pitch_min_deg: CAM_ARM_PITCH_MIN_DEG,
            pitch_max_deg: CAM_ARM_PITCH_MAX_DEG,
            pan_pulse_us: 0,
            pitch_pulse_us: 0,
        }
    }
}

impl Default for CamArmStatus {
    fn default() -> Self {
        Self::disabled("disabled")
    }
}

/// Rich per-joint telemetry snapshot for SO-101 `STS3215` servos (and generic Feetech joints).
///
/// Strictly `Copy` so it flows across real-time telemetry snapshots and Mission Control
/// WebSocket frames with zero heap allocation.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct JointTelemetry {
    pub id: u8,
    pub pos_ticks: u16,
    pub rad: f32,
    pub deg: f32,
    pub load: i16,
    pub current_ma: f32,
    pub voltage_v: f32,
    pub temp_c: u8,
    pub status: u8,
    pub torque_enabled: bool,
    pub min_ticks: u16,
    pub max_ticks: u16,
    pub valid: bool,
}

impl JointTelemetry {
    pub const fn new(id: u8, center_ticks: u16) -> Self {
        Self {
            id,
            pos_ticks: center_ticks,
            rad: 0.0,
            deg: 0.0,
            load: 0,
            current_ma: 0.0,
            voltage_v: 0.0,
            temp_c: 0,
            status: 0,
            torque_enabled: false,
            min_ticks: SO101_MIN_SAFE_TICKS,
            max_ticks: SO101_MAX_SAFE_TICKS,
            valid: false,
        }
    }

    /// Converts rich `JointTelemetry` into the legacy `ServoJointState` representation.
    #[inline]
    pub fn to_servo_joint_state(&self, speed_ticks: i16) -> ServoJointState {
        ServoJointState {
            id: self.id,
            position_ticks: self.pos_ticks,
            position_rad: self.rad,
            speed_ticks,
            load_raw: self.load,
            voltage_dv: (self.voltage_v * 10.0).round().clamp(0.0, 255.0) as u8,
            temp_c: self.temp_c,
            torque_enabled: self.torque_enabled,
            online: self.valid,
        }
    }
}

const fn default_arm_joints() -> [JointTelemetry; SO101_JOINT_COUNT] {
    [
        JointTelemetry::new(1, 2048),
        JointTelemetry::new(2, 2048),
        JointTelemetry::new(3, 2048),
        JointTelemetry::new(4, 2048),
        JointTelemetry::new(5, 2048),
        JointTelemetry::new(6, 2048),
    ]
}

/// Single Feetech bus servo telemetry snapshot (`STS3215` or `SCS0009`).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct ServoJointState {
    pub id: u8,
    pub position_ticks: u16,
    pub position_rad: f32,
    pub speed_ticks: i16,
    pub load_raw: i16,
    /// Bus supply voltage in decivolts (e.g. `74 = 7.4 V`, `120 = 12.0 V`).
    pub voltage_dv: u8,
    /// Internal servo temperature in degrees Celsius.
    pub temp_c: u8,
    pub torque_enabled: bool,
    pub online: bool,
}

impl ServoJointState {
    pub const fn new(id: u8, center_ticks: u16) -> Self {
        Self {
            id,
            position_ticks: center_ticks,
            position_rad: 0.0,
            speed_ticks: 0,
            load_raw: 0,
            voltage_dv: 74,
            temp_c: 28,
            torque_enabled: false,
            online: false,
        }
    }
}

/// Corridor buggy ESC/steering state and dual AprilTag freshness metadata.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct RoverState {
    pub throttle_us: u16,
    pub steer_us: u16,
    pub front_tag_z_mm: u16,
    pub rear_tag_z_mm: u16,
    pub last_front_tag_us: u64,
    pub last_rear_tag_us: u64,
    pub moving: bool,
}

impl Default for RoverState {
    fn default() -> Self {
        Self::neutral()
    }
}

impl RoverState {
    pub const fn neutral() -> Self {
        Self {
            throttle_us: ROVER_NEUTRAL_US,
            steer_us: ROVER_NEUTRAL_US,
            front_tag_z_mm: 0,
            rear_tag_z_mm: 0,
            last_front_tag_us: 0,
            last_rear_tag_us: 0,
            moving: false,
        }
    }
}

/// Complete actuator state across the 6x SO-101 arm, 8x Amazing Hand, and corridor rover.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct ArmHandState {
    pub arm: [ServoJointState; SO101_JOINT_COUNT],
    pub hand: [ServoJointState; AMAZING_HAND_JOINT_COUNT],
    pub rover: RoverState,
    pub updated_us: u64,
    pub arm_moving: bool,
    pub hand_moving: bool,
    /// Rich per-joint SO-101 `STS3215` telemetry (ticks, deg/rad, load, current, voltage, temp, status).
    #[serde(default = "default_arm_joints")]
    pub arm_joints: [JointTelemetry; SO101_JOINT_COUNT],
    /// True when at least one SO-101 arm joint is responding with valid telemetry.
    #[serde(default)]
    pub arm_connected: bool,
    /// True when SO-101 arm torque is currently enabled across active joints.
    #[serde(default)]
    pub arm_torque_enabled: bool,
}

impl Default for ArmHandState {
    fn default() -> Self {
        Self::idle(0)
    }
}

impl ArmHandState {
    /// Initializes an idle arm + hand + neutral rover state with canonical Feetech IDs.
    pub const fn idle(updated_us: u64) -> Self {
        Self {
            arm: [
                ServoJointState::new(1, 2048),
                ServoJointState::new(2, 2048),
                ServoJointState::new(3, 2048),
                ServoJointState::new(4, 2048),
                ServoJointState::new(5, 2048),
                ServoJointState::new(6, 2048),
            ],
            hand: [
                ServoJointState::new(11, 512),
                ServoJointState::new(12, 512),
                ServoJointState::new(13, 512),
                ServoJointState::new(14, 512),
                ServoJointState::new(15, 512),
                ServoJointState::new(16, 512),
                ServoJointState::new(17, 512),
                ServoJointState::new(18, 512),
            ],
            rover: RoverState::neutral(),
            updated_us,
            arm_moving: false,
            hand_moving: false,
            arm_joints: default_arm_joints(),
            arm_connected: false,
            arm_torque_enabled: false,
        }
    }

    #[inline]
    pub fn any_moving(&self) -> bool {
        self.arm_moving || self.hand_moving || self.rover.moving
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn joint_telemetry_and_arm_hand_state_are_copy_and_preserve_legacy_fields() {
        fn assert_copy<T: Copy>() {}
        assert_copy::<JointTelemetry>();
        assert_copy::<ArmHandState>();

        let st = ArmHandState::idle(42);
        assert_eq!(st.updated_us, 42);
        assert_eq!(st.arm.len(), SO101_JOINT_COUNT);
        assert_eq!(st.arm_joints.len(), SO101_JOINT_COUNT);
        assert_eq!(st.hand.len(), AMAZING_HAND_JOINT_COUNT);
        assert!(!st.arm_connected);
        assert!(!st.arm_torque_enabled);
        for (idx, jt) in st.arm_joints.iter().enumerate() {
            assert_eq!(jt.id, (idx + 1) as u8);
            assert_eq!(jt.pos_ticks, 2048);
            assert_eq!(jt.min_ticks, SO101_MIN_SAFE_TICKS);
            assert_eq!(jt.max_ticks, SO101_MAX_SAFE_TICKS);
            assert!(!jt.valid);
        }
    }
}
