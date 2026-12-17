//! Ultra-low-latency, zero-allocation shared types for the Picker robot harness.
//!
//! All hot-path telemetry and safety event types (`PcbTelemetry`, `ArmHandState`,
//! `CrashReason`, `CrashEvent`) are strictly `Copy` so sensor ingestion and the
//! `< 1 ms` crash E-STOP supervisor never allocate on the heap.

pub mod action;
pub mod clock;
pub mod ring;
pub mod safety;
pub mod state;
pub mod telemetry;
pub mod zurich;

pub use action::{
    ActionBounds, ActionValidationError, ArmPreset, RobotAction, STS3215_MAX_TICKS,
    STS3215_MAX_TORQUE_LIMIT,
};
pub use clock::{monotonic_ns, monotonic_us};
pub use ring::TelemetryRing;
pub use safety::{CrashEvent, CrashReason, EmergencyStopSink, SafetyError, SafetySnapshot};
pub use state::{
    ArmHandState, CamArmStatus, JointTelemetry, RoverState, ServoJointState,
    AMAZING_HAND_JOINT_COUNT, CAM_ARM_DEFAULT_SPEED_DEG_S, CAM_ARM_HOME_PAN_DEG,
    CAM_ARM_HOME_PITCH_DEG, CAM_ARM_MAX_SPEED_DEG_S, CAM_ARM_MIN_SPEED_DEG_S, CAM_ARM_PAN_MAX_DEG,
    CAM_ARM_PAN_MIN_DEG, CAM_ARM_PITCH_MAX_DEG, CAM_ARM_PITCH_MIN_DEG, ROVER_NEUTRAL_US,
    SO101_DEFAULT_UPRIGHT_TICKS, SO101_JOINT_COUNT, SO101_MAX_SAFE_TICKS, SO101_MIN_SAFE_TICKS,
};
pub use telemetry::{CapturedFrame, PcbTelemetry};
pub use zurich::{unix_ms_now, zurich_utc_offset_min, ZurichDateTime, ZURICH_TZ};
