//! Thresholds and watchdog configuration for the unoverridable crash supervisor.

use picker_core::ActionBounds;
use serde::{Deserialize, Serialize};

/// Default human operator confirmation token required to clear a latched E-STOP.
pub const DEFAULT_CLEAR_TOKEN: &str = "HUMAN_CLEAR_OK";

fn default_require_pcb_fresh() -> bool {
    true
}

/// Complete configuration for `SafetySupervisor` crash detection & motion gating.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SafetyConfig {
    /// Hard acceleration magnitude threshold (`|a| > 3.5 g`).
    pub max_accel_g: f32,
    /// Hard sample-to-sample high-pass jerk/impact delta threshold (`|delta_a| > 2.5 g`).
    pub max_jerk_delta_g: f32,
    /// Multiplier `K` over adaptive acoustic EMA baseline for mic impact / gear-grind detection.
    pub mic_spike_multiplier: f32,
    /// Absolute floor on `mic_rms_lsb` so quiet-room jitter never false-triggers.
    pub mic_rms_floor_lsb: u16,
    /// Absolute floor on `mic_band_rms` (1-6 kHz PdM/impact band).
    pub mic_band_floor_lsb: u16,
    /// EMA smoothing factor for ambient acoustic baseline updates on nominal samples.
    pub mic_baseline_ema_alpha: f32,
    /// Maximum safe fingertip FSR force in millinewtons (`12000 mN = 12.0 N`).
    pub max_safe_fsr_mn: u16,
    /// Max allowed PCB telemetry staleness during active motion (`100_000 us = 100 ms`).
    pub pcb_stale_timeout_us: u64,
    /// When `true` (default), arm/hand/rover motion requires fresh PCB telemetry.
    /// Set to `false` only via explicit operator opt-in (`--allow-no-pcb`) for bench rigs
    /// running the SO-101 arm before the hand PCB is attached.
    #[serde(default = "default_require_pcb_fresh")]
    pub require_pcb_fresh: bool,
    /// Max allowed directional corridor AprilTag staleness while rover is moving (`150_000 us = 150 ms`).
    pub rover_tag_stale_timeout_us: u64,
    /// Dedicated watchdog poll interval in microseconds (default `2_000 us = 2 ms`).
    pub watchdog_poll_us: u64,
    /// Bounded action limits enforced on every incoming `RobotAction`.
    pub action_bounds: ActionBounds,
    /// Explicit human confirmation token required by `clear_estop(confirm_token)`.
    pub clear_confirm_token: String,
}

impl Default for SafetyConfig {
    fn default() -> Self {
        Self {
            max_accel_g: 3.5,
            max_jerk_delta_g: 2.5,
            mic_spike_multiplier: 5.0,
            mic_rms_floor_lsb: 120,
            mic_band_floor_lsb: 90,
            mic_baseline_ema_alpha: 0.05,
            max_safe_fsr_mn: 12_000,
            pcb_stale_timeout_us: 100_000,
            require_pcb_fresh: true,
            rover_tag_stale_timeout_us: 150_000,
            watchdog_poll_us: 2_000,
            action_bounds: ActionBounds::default(),
            clear_confirm_token: DEFAULT_CLEAR_TOKEN.to_string(),
        }
    }
}
