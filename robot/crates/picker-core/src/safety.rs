//! Zero-allocation crash event types and the synchronous hardware E-STOP sink trait.

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::action::ActionValidationError;

/// Exact root cause of an unoverridable hardware or software E-STOP trip.
///
/// Strictly `Copy` so crash dispatch never touches the heap.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum CrashReason {
    /// Rev-B2 LSM6DSVETR hardware `< 1 ms` INT1 impact latch (`PF0 EXTI0`).
    ImuHardwareInt1,
    /// Accelerometer magnitude `|a| > limit_g`.
    AccelMagnitude { norm_g: f32, limit_g: f32 },
    /// Sample-to-sample high-pass impact jerk `|delta_a| > limit_g`.
    AccelJerk { delta_g: f32, limit_g: f32 },
    /// Sudden acoustic impact / gear-grind jump above adaptive baseline + floor.
    AcousticImpact {
        rms_lsb: u16,
        band_rms: u16,
        baseline_rms: f32,
        threshold: f32,
    },
    /// Fingertip FSR force exceeded safe limit (`mN`).
    FsrOverForce {
        finger: u8,
        force_mn: u16,
        limit_mn: u16,
    },
    /// Fingertip FSR cable short-to-rail fault (`fsr_short_mask != 0`).
    FsrShortCircuit { short_mask: u8 },
    /// Hand PCB telemetry dropped out (`> limit_us`) while robot was moving.
    PcbTelemetryStale { age_us: u64, limit_us: u64 },
    /// Directional corridor AprilTag dropped out (`> limit_us`) while rover was moving.
    RoverTagStale {
        forward: bool,
        age_us: u64,
        limit_us: u64,
    },
    /// Explicit manual operator E-STOP (`POST /estop`).
    ManualOperator,
}

/// Recorded crash-to-hardware-stop timing evidence (`Copy`, zero-alloc).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct CrashEvent {
    pub reason: CrashReason,
    /// Monotonic microsecond timestamp when the triggering sample/condition occurred.
    pub trigger_us: u64,
    /// Monotonic microsecond timestamp immediately after `EmergencyStopSink::hard_stop_now()` returned.
    pub stop_dispatched_us: u64,
    /// End-to-end measured reaction latency (`stop_dispatched_us - trigger_us`) in microseconds.
    pub latency_us: u64,
}

/// Snapshot of supervisor safety state exposed over HTTP `/state` and `/health`.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SafetySnapshot {
    pub estop_latched: bool,
    pub crash_count: u64,
    pub last_crash: Option<CrashEvent>,
    pub motion_active: bool,
    pub rover_moving: bool,
    pub last_pcb_us: u64,
    pub pcb_age_us: u64,
}

/// Synchronous, zero-allocation hardware E-STOP dispatch sink.
///
/// Implementations MUST bypass normal motion command queues/mutexes and immediately
/// transmit pre-encoded stop bytes (e.g. Feetech broadcast `0xFE` torque disable +
/// neutral `1500 us` rover PWM).
pub trait EmergencyStopSink: Send + Sync {
    /// Dispatches the hardware stop immediately and returns `monotonic_us()` right after write.
    fn hard_stop_now(&self, reason: CrashReason) -> u64;
}

/// Errors returned when `SafetySupervisor` rejects an action or reset request.
#[derive(Debug, Error, Clone, PartialEq)]
pub enum SafetyError {
    #[error("E-STOP latched ({:?}, latency={} us): human clear_estop required", .0.reason, .0.latency_us)]
    EstopLatched(CrashEvent),
    #[error("action validation failed: {0}")]
    InvalidAction(#[from] ActionValidationError),
    #[error("PCB telemetry stale ({age_us} us > {limit_us} us) — refusing motion")]
    TelemetryStale { age_us: u64, limit_us: u64 },
    #[error("corridor rover tag stale (forward={forward}, {age_us} us > {limit_us} us)")]
    CorridorTagStale {
        forward: bool,
        age_us: u64,
        limit_us: u64,
    },
    #[error("invalid human E-STOP clear confirmation token")]
    InvalidConfirmToken,
}
