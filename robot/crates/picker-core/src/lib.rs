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

pub use action::{
    ActionBounds, ActionValidationError, ArmPreset, RobotAction, STS3215_MAX_TICKS,
    STS3215_MAX_TORQUE_LIMIT,
};
pub use clock::{monotonic_ns, monotonic_us};
pub use ring::TelemetryRing;
pub use safety::{CrashEvent, CrashReason, EmergencyStopSink, SafetyError, SafetySnapshot};
pub use state::{
    ArmHandState, JointTelemetry, RoverState, ServoJointState, AMAZING_HAND_JOINT_COUNT,
    ROVER_NEUTRAL_US, SO101_DEFAULT_UPRIGHT_TICKS, SO101_JOINT_COUNT, SO101_MAX_SAFE_TICKS,
    SO101_MIN_SAFE_TICKS,
};
pub use telemetry::{CapturedFrame, PcbTelemetry};
