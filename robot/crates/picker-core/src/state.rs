//! Zero-allocation arm, hand, and workbench corridor rover state structures.

use serde::{Deserialize, Serialize};

/// Number of Feetech STS3215 joints on the SO-101 arm.
pub const SO101_JOINT_COUNT: usize = 6;
/// Number of Feetech SCS0009 tendon servos on the Amazing Hand (4 fingers x 2).
pub const AMAZING_HAND_JOINT_COUNT: usize = 8;
/// Standard RC ESC / steering servo neutral PWM pulse width in microseconds.
pub const ROVER_NEUTRAL_US: u16 = 1500;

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
        }
    }

    #[inline]
    pub fn any_moving(&self) -> bool {
        self.arm_moving || self.hand_moving || self.rover.moving
    }
}
