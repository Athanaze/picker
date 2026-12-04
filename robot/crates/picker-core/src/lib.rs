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

pub use action::{ActionBounds, ActionValidationError, RobotAction};
pub use clock::{monotonic_ns, monotonic_us};
pub use ring::TelemetryRing;
pub use safety::{CrashEvent, CrashReason, EmergencyStopSink, SafetyError, SafetySnapshot};
pub use state::{
    ArmHandState, RoverState, ServoJointState, AMAZING_HAND_JOINT_COUNT, ROVER_NEUTRAL_US,
    SO101_JOINT_COUNT,
};
pub use telemetry::{CapturedFrame, PcbTelemetry};
