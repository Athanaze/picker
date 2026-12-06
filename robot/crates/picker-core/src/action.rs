//! Strict bounded `RobotAction` schema accepted from operators and OpenAI agent loops.

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::state::{AMAZING_HAND_JOINT_COUNT, ROVER_NEUTRAL_US, SO101_JOINT_COUNT};

/// Maximum 12-bit register tick value for Feetech `STS3215` servos (`0..=4095`).
pub const STS3215_MAX_TICKS: u16 = 4095;
/// Maximum register torque limit for Feetech `STS3215` servos (`0..=1000`, `1000 = 100%`).
pub const STS3215_MAX_TORQUE_LIMIT: u16 = 1000;

/// Safe named pose presets for the 6-DOF SO-101 arm.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ArmPreset {
    Upright,
    Rest,
}

const fn default_speed_fraction() -> f32 {
    0.35
}

/// Strict bounded action space executable by the Picker robot harness.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum RobotAction {
    /// Move the 6-DOF SO-101 arm to absolute joint positions (radians).
    MoveArm {
        joints_rad: [f32; SO101_JOINT_COUNT],
        #[serde(default = "default_speed_fraction")]
        speed_fraction: f32,
    },
    /// Move the 6-DOF SO-101 arm by a bounded incremental joint delta (radians).
    MoveArmDelta {
        delta_rad: [f32; SO101_JOINT_COUNT],
        #[serde(default = "default_speed_fraction")]
        speed_fraction: f32,
    },
    /// Move selected 6-DOF SO-101 arm joints directly to target hardware ticks (`0..=4095`,
    /// soft-clamped to `[350..=3750]` in `picker-servos`) with optional speed & torque limit.
    #[serde(rename = "move_arm_ticks")]
    MoveArmTicks {
        ticks: [Option<u16>; SO101_JOINT_COUNT],
        #[serde(default)]
        speed: Option<u16>,
        #[serde(default)]
        torque_limit: Option<u16>,
    },
    /// Enable or relax torque across all 6 SO-101 arm joints.
    #[serde(rename = "set_arm_torque")]
    SetArmTorque { enabled: bool },
    /// Move the 6-DOF SO-101 arm gently to a named pose preset (`upright` or `rest`).
    #[serde(rename = "go_preset")]
    GoPreset { preset: ArmPreset },
    /// Set the 8-servo Amazing Hand target joint angles (radians).
    SetHand {
        joints_rad: [f32; AMAZING_HAND_JOINT_COUNT],
        #[serde(default = "default_speed_fraction")]
        speed_fraction: f32,
    },
    /// Drive the corridor rover with bounded RC PWM (`1500 us` neutral) and duration.
    SetRover {
        throttle_us: u16,
        steer_us: u16,
        duration_ms: u32,
    },
    /// Controlled stop of all arm, hand, and rover motion (sets rover neutral and holds servos).
    Stop,
    /// Explicit bounded hold / wait in milliseconds.
    Wait { duration_ms: u32 },
}

/// Hard safety bounds enforced before any action reaches the servo/rover drivers.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct ActionBounds {
    pub arm_min_rad: [f32; SO101_JOINT_COUNT],
    pub arm_max_rad: [f32; SO101_JOINT_COUNT],
    pub max_arm_delta_rad: f32,
    pub hand_min_rad: f32,
    pub hand_max_rad: f32,
    pub max_speed_fraction: f32,
    pub rover_min_throttle_us: u16,
    pub rover_max_throttle_us: u16,
    pub rover_min_steer_us: u16,
    pub rover_max_steer_us: u16,
    pub max_rover_duration_ms: u32,
    pub max_wait_ms: u32,
}

impl Default for ActionBounds {
    fn default() -> Self {
        Self {
            arm_min_rad: [-2.2, -1.75, -1.75, -1.75, -2.5, -1.5],
            arm_max_rad: [2.2, 1.75, 1.75, 1.75, 2.5, 1.5],
            max_arm_delta_rad: 0.35, // ~20 deg max per agent step
            hand_min_rad: -1.5,
            hand_max_rad: 1.5,
            max_speed_fraction: 1.0,
            // Workbench corridor safe crawl bounds around 1500 us neutral
            rover_min_throttle_us: 1320,
            rover_max_throttle_us: 1680,
            rover_min_steer_us: 1350,
            rover_max_steer_us: 1650,
            max_rover_duration_ms: 500,
            max_wait_ms: 5_000,
        }
    }
}

#[derive(Debug, Error, Clone, PartialEq)]
pub enum ActionValidationError {
    #[error("non-finite floating point value in {field}")]
    NonFinite { field: &'static str },
    #[error("speed_fraction {value} out of range (0.0, {max}]")]
    SpeedOutOfRange { value: f32, max: f32 },
    #[error("arm joint {joint} target {value} rad outside [{min}, {max}]")]
    ArmJointOutOfRange {
        joint: usize,
        value: f32,
        min: f32,
        max: f32,
    },
    #[error("arm joint {joint} delta {value} rad exceeds |{max_delta}|")]
    ArmDeltaTooLarge {
        joint: usize,
        value: f32,
        max_delta: f32,
    },
    #[error("hand joint {joint} target {value} rad outside [{min}, {max}]")]
    HandJointOutOfRange {
        joint: usize,
        value: f32,
        min: f32,
        max: f32,
    },
    #[error("rover throttle {value} us outside [{min}, {max}]")]
    RoverThrottleOutOfRange { value: u16, min: u16, max: u16 },
    #[error("rover steer {value} us outside [{min}, {max}]")]
    RoverSteerOutOfRange { value: u16, min: u16, max: u16 },
    #[error("duration {value} ms exceeds max {max} ms")]
    DurationTooLarge { value: u32, max: u32 },
    #[error("arm joint {joint} target ticks {value} outside [0, {max}]")]
    ArmTicksOutOfRange { joint: usize, value: u16, max: u16 },
    #[error("arm speed {value} ticks/s outside [1, {max}]")]
    ArmSpeedTicksOutOfRange { value: u16, max: u16 },
    #[error("arm torque limit {value} outside [1, {max}]")]
    ArmTorqueLimitOutOfRange { value: u16, max: u16 },
}

impl RobotAction {
    /// Returns true if this action commands physical motion (arm, hand, or non-neutral rover).
    #[inline]
    pub fn causes_motion(&self) -> bool {
        match self {
            RobotAction::MoveArm { .. }
            | RobotAction::MoveArmDelta { .. }
            | RobotAction::GoPreset { .. }
            | RobotAction::SetHand { .. } => true,
            RobotAction::MoveArmTicks { ticks, .. } => ticks.iter().any(Option::is_some),
            RobotAction::SetRover { throttle_us, .. } => *throttle_us != ROVER_NEUTRAL_US,
            RobotAction::SetArmTorque { .. } | RobotAction::Stop | RobotAction::Wait { .. } => {
                false
            }
        }
    }

    /// Validates all numeric bounds and finiteness prior to hardware dispatch.
    pub fn validate(&self, bounds: &ActionBounds) -> Result<(), ActionValidationError> {
        match *self {
            RobotAction::MoveArm {
                joints_rad,
                speed_fraction,
            } => {
                validate_speed(speed_fraction, bounds.max_speed_fraction)?;
                for (i, &val) in joints_rad.iter().enumerate() {
                    if !val.is_finite() {
                        return Err(ActionValidationError::NonFinite {
                            field: "joints_rad",
                        });
                    }
                    if val < bounds.arm_min_rad[i] || val > bounds.arm_max_rad[i] {
                        return Err(ActionValidationError::ArmJointOutOfRange {
                            joint: i,
                            value: val,
                            min: bounds.arm_min_rad[i],
                            max: bounds.arm_max_rad[i],
                        });
                    }
                }
                Ok(())
            }
            RobotAction::MoveArmDelta {
                delta_rad,
                speed_fraction,
            } => {
                validate_speed(speed_fraction, bounds.max_speed_fraction)?;
                for (i, &val) in delta_rad.iter().enumerate() {
                    if !val.is_finite() {
                        return Err(ActionValidationError::NonFinite { field: "delta_rad" });
                    }
                    if val.abs() > bounds.max_arm_delta_rad {
                        return Err(ActionValidationError::ArmDeltaTooLarge {
                            joint: i,
                            value: val,
                            max_delta: bounds.max_arm_delta_rad,
                        });
                    }
                }
                Ok(())
            }
            RobotAction::MoveArmTicks {
                ticks,
                speed,
                torque_limit,
            } => {
                for (i, maybe_t) in ticks.iter().enumerate() {
                    if let Some(t) = *maybe_t {
                        if t > STS3215_MAX_TICKS {
                            return Err(ActionValidationError::ArmTicksOutOfRange {
                                joint: i,
                                value: t,
                                max: STS3215_MAX_TICKS,
                            });
                        }
                    }
                }
                if let Some(spd) = speed {
                    if spd == 0 || spd > STS3215_MAX_TICKS {
                        return Err(ActionValidationError::ArmSpeedTicksOutOfRange {
                            value: spd,
                            max: STS3215_MAX_TICKS,
                        });
                    }
                }
                if let Some(tq) = torque_limit {
                    if tq == 0 || tq > STS3215_MAX_TORQUE_LIMIT {
                        return Err(ActionValidationError::ArmTorqueLimitOutOfRange {
                            value: tq,
                            max: STS3215_MAX_TORQUE_LIMIT,
                        });
                    }
                }
                Ok(())
            }
            RobotAction::SetArmTorque { .. } | RobotAction::GoPreset { .. } => Ok(()),
            RobotAction::SetHand {
                joints_rad,
                speed_fraction,
            } => {
                validate_speed(speed_fraction, bounds.max_speed_fraction)?;
                for (i, &val) in joints_rad.iter().enumerate() {
                    if !val.is_finite() {
                        return Err(ActionValidationError::NonFinite {
                            field: "joints_rad",
                        });
                    }
                    if val < bounds.hand_min_rad || val > bounds.hand_max_rad {
                        return Err(ActionValidationError::HandJointOutOfRange {
                            joint: i,
                            value: val,
                            min: bounds.hand_min_rad,
                            max: bounds.hand_max_rad,
                        });
                    }
                }
                Ok(())
            }
            RobotAction::SetRover {
                throttle_us,
                steer_us,
                duration_ms,
            } => {
                if throttle_us < bounds.rover_min_throttle_us
                    || throttle_us > bounds.rover_max_throttle_us
                {
                    return Err(ActionValidationError::RoverThrottleOutOfRange {
                        value: throttle_us,
                        min: bounds.rover_min_throttle_us,
                        max: bounds.rover_max_throttle_us,
                    });
                }
                if steer_us < bounds.rover_min_steer_us || steer_us > bounds.rover_max_steer_us {
                    return Err(ActionValidationError::RoverSteerOutOfRange {
                        value: steer_us,
                        min: bounds.rover_min_steer_us,
                        max: bounds.rover_max_steer_us,
                    });
                }
                if duration_ms > bounds.max_rover_duration_ms {
                    return Err(ActionValidationError::DurationTooLarge {
                        value: duration_ms,
                        max: bounds.max_rover_duration_ms,
                    });
                }
                Ok(())
            }
            RobotAction::Stop => Ok(()),
            RobotAction::Wait { duration_ms } => {
                if duration_ms > bounds.max_wait_ms {
                    return Err(ActionValidationError::DurationTooLarge {
                        value: duration_ms,
                        max: bounds.max_wait_ms,
                    });
                }
                Ok(())
            }
        }
    }
}

fn validate_speed(value: f32, max: f32) -> Result<(), ActionValidationError> {
    if !value.is_finite() {
        return Err(ActionValidationError::NonFinite {
            field: "speed_fraction",
        });
    }
    if value <= 0.0 || value > max {
        return Err(ActionValidationError::SpeedOutOfRange { value, max });
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn action_bounds_reject_nan_and_excessive_deltas() {
        let bounds = ActionBounds::default();
        let ok = RobotAction::MoveArmDelta {
            delta_rad: [0.1, -0.1, 0.0, 0.05, 0.0, 0.0],
            speed_fraction: 0.4,
        };
        assert!(ok.validate(&bounds).is_ok());

        let nan_act = RobotAction::MoveArmDelta {
            delta_rad: [f32::NAN, 0.0, 0.0, 0.0, 0.0, 0.0],
            speed_fraction: 0.4,
        };
        assert!(matches!(
            nan_act.validate(&bounds),
            Err(ActionValidationError::NonFinite { .. })
        ));

        let huge_delta = RobotAction::MoveArmDelta {
            delta_rad: [0.9, 0.0, 0.0, 0.0, 0.0, 0.0],
            speed_fraction: 0.4,
        };
        assert!(matches!(
            huge_delta.validate(&bounds),
            Err(ActionValidationError::ArmDeltaTooLarge { joint: 0, .. })
        ));
    }

    #[test]
    fn mission_control_arm_actions_validate_and_track_motion() {
        let bounds = ActionBounds::default();

        let move_ticks = RobotAction::MoveArmTicks {
            ticks: [Some(2047), None, Some(2081), None, None, None],
            speed: Some(220),
            torque_limit: Some(480),
        };
        assert!(move_ticks.validate(&bounds).is_ok());
        assert!(move_ticks.causes_motion());

        let noop_ticks = RobotAction::MoveArmTicks {
            ticks: [None; SO101_JOINT_COUNT],
            speed: None,
            torque_limit: None,
        };
        assert!(noop_ticks.validate(&bounds).is_ok());
        assert!(!noop_ticks.causes_motion());

        let bad_ticks = RobotAction::MoveArmTicks {
            ticks: [Some(5000), None, None, None, None, None],
            speed: None,
            torque_limit: None,
        };
        assert!(matches!(
            bad_ticks.validate(&bounds),
            Err(ActionValidationError::ArmTicksOutOfRange { joint: 0, .. })
        ));

        let bad_speed = RobotAction::MoveArmTicks {
            ticks: [Some(2048), None, None, None, None, None],
            speed: Some(0),
            torque_limit: None,
        };
        assert!(matches!(
            bad_speed.validate(&bounds),
            Err(ActionValidationError::ArmSpeedTicksOutOfRange { value: 0, .. })
        ));

        let bad_torque = RobotAction::MoveArmTicks {
            ticks: [Some(2048), None, None, None, None, None],
            speed: Some(200),
            torque_limit: Some(1001),
        };
        assert!(matches!(
            bad_torque.validate(&bounds),
            Err(ActionValidationError::ArmTorqueLimitOutOfRange { value: 1001, .. })
        ));

        let relax = RobotAction::SetArmTorque { enabled: false };
        assert!(relax.validate(&bounds).is_ok());
        assert!(!relax.causes_motion());

        let upright = RobotAction::GoPreset {
            preset: ArmPreset::Upright,
        };
        assert!(upright.validate(&bounds).is_ok());
        assert!(upright.causes_motion());

        let rest = RobotAction::GoPreset {
            preset: ArmPreset::Rest,
        };
        assert!(rest.validate(&bounds).is_ok());
        assert!(rest.causes_motion());
    }
}
