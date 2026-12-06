//! Atomic `SafetyLatch`, zero-alloc hot-path telemetry evaluator, and dedicated staleness watchdog.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::{
    monotonic_us, CrashEvent, CrashReason, EmergencyStopSink, PcbTelemetry, RobotAction,
    SafetyError, SafetySnapshot, ROVER_NEUTRAL_US,
};
use tracing::{error, info, warn};

use crate::config::SafetyConfig;

#[derive(Debug, Default, Clone, Copy)]
struct DetectorState {
    has_prev_accel: bool,
    prev_accel_g: [f32; 3],
    has_mic_baseline: bool,
    mic_rms_ema: f32,
    mic_band_ema: f32,
}

/// Optional callback invoked after E-STOP latch or clear transitions (never on nominal RX).
pub type SafetyStateCallback = Arc<dyn Fn() + Send + Sync>;

/// Unoverridable crash & motion supervisor guarding all arm, hand, and rover actuators.
pub struct SafetySupervisor {
    config: SafetyConfig,
    estop_sink: Arc<dyn EmergencyStopSink>,
    latched: AtomicBool,
    motion_active: AtomicBool,
    rover_moving: AtomicBool,
    rover_forward: AtomicBool,
    last_pcb_us: AtomicU64,
    last_front_tag_us: AtomicU64,
    last_rear_tag_us: AtomicU64,
    crash_count: AtomicU64,
    last_crash: RwLock<Option<CrashEvent>>,
    detector: Mutex<DetectorState>,
    on_state_change: RwLock<Option<SafetyStateCallback>>,
}

/// Handle owning the dedicated OS staleness watchdog thread.
pub struct WatchdogHandle {
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl WatchdogHandle {
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

impl Drop for WatchdogHandle {
    fn drop(&mut self) {
        self.shutdown();
    }
}

impl SafetySupervisor {
    pub fn new(config: SafetyConfig, estop_sink: Arc<dyn EmergencyStopSink>) -> Arc<Self> {
        Arc::new(Self {
            config,
            estop_sink,
            latched: AtomicBool::new(false),
            motion_active: AtomicBool::new(false),
            rover_moving: AtomicBool::new(false),
            rover_forward: AtomicBool::new(true),
            last_pcb_us: AtomicU64::new(0),
            last_front_tag_us: AtomicU64::new(0),
            last_rear_tag_us: AtomicU64::new(0),
            crash_count: AtomicU64::new(0),
            last_crash: RwLock::new(None),
            detector: Mutex::new(DetectorState::default()),
            on_state_change: RwLock::new(None),
        })
    }

    /// Registers a non-blocking callback invoked whenever E-STOP latches or clears
    /// (used to wake Mission Control `/ws/telemetry` streams instantaneously).
    pub fn set_state_change_callback(&self, cb: SafetyStateCallback) {
        if let Ok(mut guard) = self.on_state_change.write() {
            *guard = Some(cb);
        }
    }

    #[inline]
    fn notify_state_change(&self) {
        if let Ok(guard) = self.on_state_change.read() {
            if let Some(cb) = guard.as_ref() {
                cb();
            }
        }
    }

    pub fn config(&self) -> &SafetyConfig {
        &self.config
    }

    /// Returns true if E-STOP is currently latched (blocks ALL actions).
    #[inline]
    pub fn is_latched(&self) -> bool {
        self.latched.load(Ordering::SeqCst)
    }

    /// Returns the recorded `CrashEvent` for the active or most recent E-STOP trip.
    pub fn last_crash(&self) -> Option<CrashEvent> {
        self.last_crash.read().ok().and_then(|g| *g)
    }

    /// Returns a complete serializable safety snapshot.
    pub fn snapshot(&self) -> SafetySnapshot {
        let now = monotonic_us();
        let last_pcb = self.last_pcb_us.load(Ordering::Acquire);
        let pcb_age_us = if last_pcb == 0 {
            u64::MAX
        } else {
            now.saturating_sub(last_pcb)
        };
        SafetySnapshot {
            estop_latched: self.is_latched(),
            crash_count: self.crash_count.load(Ordering::Relaxed),
            last_crash: self.last_crash(),
            motion_active: self.motion_active.load(Ordering::Acquire),
            rover_moving: self.rover_moving.load(Ordering::Acquire),
            last_pcb_us: last_pcb,
            pcb_age_us,
        }
    }

    /// Marks whether arm/hand motion is currently active (enables the 100 ms PCB staleness guard).
    pub fn set_motion_active(&self, active: bool) {
        self.motion_active.store(active, Ordering::Release);
    }

    /// Updates rover motion state & direction (enables the 150 ms corridor tag staleness guard).
    pub fn set_rover_motion(&self, moving: bool, forward: bool) {
        self.rover_forward.store(forward, Ordering::Release);
        self.rover_moving.store(moving, Ordering::Release);
        if moving {
            self.motion_active.store(true, Ordering::Release);
        }
    }

    /// Records fresh front/rear corridor AprilTag detection timestamp (host `monotonic_us`).
    pub fn record_corridor_tag(&self, forward: bool, seen_us: u64) {
        if forward {
            self.last_front_tag_us.store(seen_us, Ordering::Release);
        } else {
            self.last_rear_tag_us.store(seen_us, Ordering::Release);
        }
    }

    /// Hot-path evaluator called synchronously on EVERY incoming 500-1000 Hz `PcbTelemetry` sample.
    ///
    /// Performs ZERO heap allocations and triggers `EmergencyStopSink::hard_stop_now()`
    /// synchronously in `< 1 ms` the instant any crash condition is detected.
    #[inline]
    pub fn on_pcb_telemetry(&self, sample: &PcbTelemetry) -> Option<CrashEvent> {
        let trigger_us = if sample.recv_us > 0 {
            sample.recv_us
        } else {
            monotonic_us()
        };
        self.last_pcb_us.store(trigger_us, Ordering::Release);

        // 1. Rev-B2 LSM6DSVETR hardware <1 ms INT1 latch (highest priority!).
        if sample.imu_crash_latched {
            return Some(self.trigger_estop(CrashReason::ImuHardwareInt1, trigger_us));
        }

        // 2. Fingertip FSR short-circuit fault.
        if sample.fsr_short_mask != 0 {
            return Some(self.trigger_estop(
                CrashReason::FsrShortCircuit {
                    short_mask: sample.fsr_short_mask,
                },
                trigger_us,
            ));
        }

        // 3. Fingertip FSR over-force check.
        let (finger, peak_mn) = sample.peak_fsr_mn();
        if peak_mn > self.config.max_safe_fsr_mn {
            return Some(self.trigger_estop(
                CrashReason::FsrOverForce {
                    finger,
                    force_mn: peak_mn,
                    limit_mn: self.config.max_safe_fsr_mn,
                },
                trigger_us,
            ));
        }

        // 4. Accelerometer magnitude |a| > max_accel_g (default 3.5 g).
        let accel = sample.accel_g();
        let norm_g = (accel[0] * accel[0] + accel[1] * accel[1] + accel[2] * accel[2]).sqrt();
        if norm_g > self.config.max_accel_g {
            return Some(self.trigger_estop(
                CrashReason::AccelMagnitude {
                    norm_g,
                    limit_g: self.config.max_accel_g,
                },
                trigger_us,
            ));
        }

        // 5 & 6. High-pass accel jerk delta (|delta_a| > 2.5 g) + acoustic mic crash spike.
        let mut reason_opt: Option<CrashReason> = None;
        if let Ok(mut det) = self.detector.lock() {
            if det.has_prev_accel {
                let dx = accel[0] - det.prev_accel_g[0];
                let dy = accel[1] - det.prev_accel_g[1];
                let dz = accel[2] - det.prev_accel_g[2];
                let delta_g = (dx * dx + dy * dy + dz * dz).sqrt();
                if delta_g > self.config.max_jerk_delta_g {
                    reason_opt = Some(CrashReason::AccelJerk {
                        delta_g,
                        limit_g: self.config.max_jerk_delta_g,
                    });
                }
            }
            det.prev_accel_g = accel;
            det.has_prev_accel = true;

            if reason_opt.is_none() {
                let rms = sample.mic_rms_lsb as f32;
                let band = sample.mic_band_rms as f32;
                if det.has_mic_baseline {
                    let rms_thresh = (det.mic_rms_ema.max(1.0) * self.config.mic_spike_multiplier)
                        .max(self.config.mic_rms_floor_lsb as f32);
                    let band_thresh =
                        (det.mic_band_ema.max(1.0) * self.config.mic_spike_multiplier)
                            .max(self.config.mic_band_floor_lsb as f32);
                    if (rms > rms_thresh && sample.mic_rms_lsb >= self.config.mic_rms_floor_lsb)
                        || (band > band_thresh
                            && sample.mic_band_rms >= self.config.mic_band_floor_lsb)
                    {
                        reason_opt = Some(CrashReason::AcousticImpact {
                            rms_lsb: sample.mic_rms_lsb,
                            band_rms: sample.mic_band_rms,
                            baseline_rms: det.mic_rms_ema,
                            threshold: rms_thresh,
                        });
                    } else {
                        let a = self.config.mic_baseline_ema_alpha;
                        det.mic_rms_ema = det.mic_rms_ema * (1.0 - a) + rms * a;
                        det.mic_band_ema = det.mic_band_ema * (1.0 - a) + band * a;
                    }
                } else {
                    // First sample seeds baseline, unless it is ALREADY massively above floor!
                    let huge_initial = sample.mic_rms_lsb >= self.config.mic_rms_floor_lsb * 2
                        || sample.mic_band_rms >= self.config.mic_band_floor_lsb * 2;
                    if huge_initial {
                        reason_opt = Some(CrashReason::AcousticImpact {
                            rms_lsb: sample.mic_rms_lsb,
                            band_rms: sample.mic_band_rms,
                            baseline_rms: 18.0,
                            threshold: (self.config.mic_rms_floor_lsb * 2) as f32,
                        });
                    } else {
                        det.mic_rms_ema = rms.max(1.0);
                        det.mic_band_ema = band.max(1.0);
                        det.has_mic_baseline = true;
                    }
                }
            }
        }

        if let Some(reason) = reason_opt {
            return Some(self.trigger_estop(reason, trigger_us));
        }

        None
    }

    /// Evaluates staleness timers (called by the dedicated watchdog thread and unit tests).
    pub fn check_staleness(&self, now_us: u64) -> Option<CrashEvent> {
        if self.is_latched() {
            return None;
        }
        if self.config.require_pcb_fresh && self.motion_active.load(Ordering::Acquire) {
            let last_pcb = self.last_pcb_us.load(Ordering::Acquire);
            let age_us = if last_pcb == 0 {
                self.config.pcb_stale_timeout_us.saturating_add(1)
            } else {
                now_us.saturating_sub(last_pcb)
            };
            if age_us > self.config.pcb_stale_timeout_us {
                return Some(self.trigger_estop(
                    CrashReason::PcbTelemetryStale {
                        age_us,
                        limit_us: self.config.pcb_stale_timeout_us,
                    },
                    now_us,
                ));
            }
        }

        if self.rover_moving.load(Ordering::Acquire) {
            let forward = self.rover_forward.load(Ordering::Acquire);
            let last_tag = if forward {
                self.last_front_tag_us.load(Ordering::Acquire)
            } else {
                self.last_rear_tag_us.load(Ordering::Acquire)
            };
            let age_us = if last_tag == 0 {
                self.config.rover_tag_stale_timeout_us.saturating_add(1)
            } else {
                now_us.saturating_sub(last_tag)
            };
            if age_us > self.config.rover_tag_stale_timeout_us {
                return Some(self.trigger_estop(
                    CrashReason::RoverTagStale {
                        forward,
                        age_us,
                        limit_us: self.config.rover_tag_stale_timeout_us,
                    },
                    now_us,
                ));
            }
        }

        None
    }

    /// Manual operator E-STOP (`POST /estop`).
    pub fn manual_estop(&self) -> CrashEvent {
        let now = monotonic_us();
        self.trigger_estop(CrashReason::ManualOperator, now)
    }

    /// Core unoverridable E-STOP trip: synchronously dispatches `hard_stop_now()` with zero alloc!
    pub fn trigger_estop(&self, reason: CrashReason, trigger_us: u64) -> CrashEvent {
        let was_already_latched = self.latched.swap(true, Ordering::SeqCst);
        self.motion_active.store(false, Ordering::Release);
        self.rover_moving.store(false, Ordering::Release);

        // Always dispatch hardware stop synchronously on transition (and re-assert if needed).
        let stop_dispatched_us = self.estop_sink.hard_stop_now(reason);
        let latency_us = stop_dispatched_us.saturating_sub(trigger_us);
        let event = CrashEvent {
            reason,
            trigger_us,
            stop_dispatched_us,
            latency_us,
        };

        if !was_already_latched {
            self.crash_count.fetch_add(1, Ordering::Relaxed);
            if let Ok(mut guard) = self.last_crash.write() {
                *guard = Some(event);
            }
            error!(
                ?reason,
                trigger_us,
                stop_dispatched_us,
                latency_us,
                "HARD E-STOP LATCHED"
            );
            self.notify_state_change();
            event
        } else {
            // Preserve the root-cause first crash event that latched the system.
            self.last_crash().unwrap_or(event)
        }
    }

    /// Unoverridable action gate invoked before ANY `RobotAction` can execute.
    ///
    /// Note: `RobotAction::RelaxCamArm` is ALWAYS permitted even when E-STOP is latched
    /// because disabling PWM output (`enable = 0`) is strictly a fail-safe de-energize action.
    pub fn authorize_action(&self, action: &RobotAction) -> Result<(), SafetyError> {
        if self.is_latched() && !matches!(action, RobotAction::RelaxCamArm) {
            let ev = self.last_crash().unwrap_or(CrashEvent {
                reason: CrashReason::ManualOperator,
                trigger_us: 0,
                stop_dispatched_us: 0,
                latency_us: 0,
            });
            return Err(SafetyError::EstopLatched(ev));
        }

        action.validate(&self.config.action_bounds)?;

        // Camera boom motion is independently guarded by E-STOP + mechanical bounds clamping
        // without requiring the hand PCB to be attached on the separate SO-101 end-effector.
        if action.causes_motion() && !matches!(action, RobotAction::MoveCamArm { .. }) {
            let now = monotonic_us();
            if self.config.require_pcb_fresh {
                let last_pcb = self.last_pcb_us.load(Ordering::Acquire);
                let age_us = if last_pcb == 0 {
                    u64::MAX
                } else {
                    now.saturating_sub(last_pcb)
                };
                if age_us > self.config.pcb_stale_timeout_us {
                    return Err(SafetyError::TelemetryStale {
                        age_us,
                        limit_us: self.config.pcb_stale_timeout_us,
                    });
                }
            }

            if let RobotAction::SetRover { throttle_us, .. } = *action {
                if throttle_us != ROVER_NEUTRAL_US {
                    let forward = throttle_us > ROVER_NEUTRAL_US;
                    let last_tag = if forward {
                        self.last_front_tag_us.load(Ordering::Acquire)
                    } else {
                        self.last_rear_tag_us.load(Ordering::Acquire)
                    };
                    let tag_age = if last_tag == 0 {
                        u64::MAX
                    } else {
                        now.saturating_sub(last_tag)
                    };
                    if tag_age > self.config.rover_tag_stale_timeout_us {
                        return Err(SafetyError::CorridorTagStale {
                            forward,
                            age_us: tag_age,
                            limit_us: self.config.rover_tag_stale_timeout_us,
                        });
                    }
                }
            }
        }

        Ok(())
    }

    /// Authorizes `action` and returns a copy with strict mechanical clamping applied
    /// (e.g. `MoveCamArm` clamped to `pan: -90..+90 deg`, `pitch: 0..85 deg`, `speed: 5..120 deg/s`).
    pub fn authorize_and_clamp_action(
        &self,
        action: &RobotAction,
    ) -> Result<RobotAction, SafetyError> {
        self.authorize_action(action)?;
        Ok(action.clamped(&self.config.action_bounds))
    }

    /// Explicitly clears the E-STOP latch ONLY when given the exact human confirmation token.
    pub fn clear_estop(&self, confirm_token: &str) -> Result<(), SafetyError> {
        if confirm_token.is_empty() || confirm_token != self.config.clear_confirm_token {
            warn!("rejected E-STOP clear attempt with invalid confirm token");
            return Err(SafetyError::InvalidConfirmToken);
        }
        if let Ok(mut det) = self.detector.lock() {
            *det = DetectorState::default();
        }
        self.motion_active.store(false, Ordering::Release);
        self.rover_moving.store(false, Ordering::Release);
        self.latched.store(false, Ordering::SeqCst);
        self.notify_state_change();
        info!("human operator cleared E-STOP latch");
        Ok(())
    }

    /// Spawns the dedicated OS staleness watchdog thread guarding PCB + rover tag timeouts.
    pub fn start_watchdog(self: &Arc<Self>) -> std::io::Result<WatchdogHandle> {
        let stop = Arc::new(AtomicBool::new(false));
        let stop_t = Arc::clone(&stop);
        let sup = Arc::clone(self);
        let poll = Duration::from_micros(self.config.watchdog_poll_us.max(500));

        let handle = thread::Builder::new()
            .name("picker-safety-wdg".to_string())
            .spawn(move || {
                while !stop_t.load(Ordering::Acquire) {
                    let _ = sup.check_staleness(monotonic_us());
                    thread::sleep(poll);
                }
            })?;

        Ok(WatchdogHandle {
            stop,
            thread: Some(handle),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct RecordingSink {
        stops: Mutex<Vec<(CrashReason, u64)>>,
    }

    impl RecordingSink {
        fn new() -> Arc<Self> {
            Arc::new(Self {
                stops: Mutex::new(Vec::new()),
            })
        }

        fn count(&self) -> usize {
            self.stops.lock().unwrap().len()
        }
    }

    impl EmergencyStopSink for RecordingSink {
        fn hard_stop_now(&self, reason: CrashReason) -> u64 {
            let now = monotonic_us();
            self.stops.lock().unwrap().push((reason, now));
            now
        }
    }

    fn feed_nominal_baseline(sup: &SafetySupervisor) {
        for seq in 1..=10 {
            let t = PcbTelemetry::nominal(seq, seq as u64 * 2000, monotonic_us());
            assert!(sup.on_pcb_telemetry(&t).is_none());
        }
    }

    #[test]
    fn all_six_crash_modes_trip_under_1ms_and_block_all_actions_until_human_clear() {
        let sink = RecordingSink::new();
        let sup = SafetySupervisor::new(SafetyConfig::default(), sink.clone());
        let move_action = RobotAction::MoveArmDelta {
            delta_rad: [0.05, 0.0, 0.0, 0.0, 0.0, 0.0],
            speed_fraction: 0.3,
        };

        // 1. Hardware INT1 crash latch
        feed_nominal_baseline(&sup);
        assert!(sup.authorize_action(&move_action).is_ok());
        let mut s_int1 = PcbTelemetry::nominal(11, 22_000, monotonic_us());
        s_int1.imu_crash_latched = true;
        let ev1 = sup.on_pcb_telemetry(&s_int1).expect("INT1 must trip E-STOP");
        assert!(matches!(ev1.reason, CrashReason::ImuHardwareInt1));
        assert!(ev1.latency_us < 1_000, "INT1 latency {} us >= 1000 us", ev1.latency_us);
        assert!(matches!(sup.authorize_action(&move_action), Err(SafetyError::EstopLatched(_))));
        assert!(matches!(sup.authorize_action(&RobotAction::Stop), Err(SafetyError::EstopLatched(_))));
        assert!(matches!(sup.clear_estop("WRONG"), Err(SafetyError::InvalidConfirmToken)));
        assert!(sup.is_latched());
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 2a. Accelerometer magnitude |a| > 3.5 g
        feed_nominal_baseline(&sup);
        let mut s_acc = PcbTelemetry::nominal(21, 42_000, monotonic_us());
        s_acc.accel_mg = [4_000, 0, 1_000]; // 4.12 g
        let ev2a = sup.on_pcb_telemetry(&s_acc).expect("accel magnitude must trip");
        assert!(matches!(ev2a.reason, CrashReason::AccelMagnitude { .. }));
        assert!(ev2a.latency_us < 1_000, "accel latency {} us >= 1000 us", ev2a.latency_us);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 2b. High-pass accel jerk delta |delta_a| > 2.5 g (while |a| stays < 3.5 g!)
        feed_nominal_baseline(&sup);
        let mut s_jerk = PcbTelemetry::nominal(31, 62_000, monotonic_us());
        s_jerk.accel_mg = [0, 0, -2_000]; // norm = 2.0 g (< 3.5 g), delta from +1.0 g = 3.0 g (> 2.5 g)!
        let ev2b = sup.on_pcb_telemetry(&s_jerk).expect("accel jerk must trip");
        assert!(matches!(ev2b.reason, CrashReason::AccelJerk { .. }));
        assert!(ev2b.latency_us < 1_000, "jerk latency {} us >= 1000 us", ev2b.latency_us);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 3. Acoustic mic crash spike
        feed_nominal_baseline(&sup);
        let mut s_mic = PcbTelemetry::nominal(41, 82_000, monotonic_us());
        s_mic.mic_rms_lsb = 450; // baseline ~18, 18*5=90, >= floor 120
        let ev3 = sup.on_pcb_telemetry(&s_mic).expect("mic spike must trip");
        assert!(matches!(ev3.reason, CrashReason::AcousticImpact { .. }));
        assert!(ev3.latency_us < 1_000, "mic latency {} us >= 1000 us", ev3.latency_us);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 4a. FSR over-force
        feed_nominal_baseline(&sup);
        let mut s_fsr = PcbTelemetry::nominal(51, 102_000, monotonic_us());
        s_fsr.fsr_force_mn[1] = 15_500;
        let ev4a = sup.on_pcb_telemetry(&s_fsr).expect("FSR over-force must trip");
        assert!(matches!(ev4a.reason, CrashReason::FsrOverForce { finger: 1, .. }));
        assert!(ev4a.latency_us < 1_000);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 4b. FSR short-circuit
        feed_nominal_baseline(&sup);
        let mut s_short = PcbTelemetry::nominal(61, 122_000, monotonic_us());
        s_short.fsr_short_mask = 0x02;
        let ev4b = sup.on_pcb_telemetry(&s_short).expect("FSR short must trip");
        assert!(matches!(ev4b.reason, CrashReason::FsrShortCircuit { short_mask: 0x02 }));
        assert!(ev4b.latency_us < 1_000);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 5a. Stale PCB telemetry (> 100 ms during motion)
        feed_nominal_baseline(&sup);
        sup.set_motion_active(true);
        let future_us = monotonic_us() + 120_000;
        let ev5a = sup.check_staleness(future_us).expect("stale PCB must trip");
        assert!(matches!(ev5a.reason, CrashReason::PcbTelemetryStale { .. }));
        assert!(ev5a.latency_us < 1_000);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 5b. Stale rover corridor tag (> 150 ms while rover moving)
        feed_nominal_baseline(&sup);
        let now = monotonic_us();
        sup.record_corridor_tag(true, now.saturating_sub(200_000));
        sup.set_rover_motion(true, true);
        let ev5b = sup.check_staleness(now).expect("stale corridor tag must trip");
        assert!(matches!(ev5b.reason, CrashReason::RoverTagStale { forward: true, .. }));
        assert!(ev5b.latency_us < 1_000);
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();

        // 6. Manual operator E-STOP
        let ev6 = sup.manual_estop();
        assert!(matches!(ev6.reason, CrashReason::ManualOperator));
        assert!(ev6.latency_us < 1_000);
        assert!(matches!(sup.authorize_action(&move_action), Err(SafetyError::EstopLatched(_))));

        assert_eq!(sink.count(), 9);
        println!(
            "Measured E-STOP latencies (us): INT1={}, accel={}, jerk={}, mic={}, fsr={}, short={}, stale_pcb={}, stale_tag={}, manual={}",
            ev1.latency_us,
            ev2a.latency_us,
            ev2b.latency_us,
            ev3.latency_us,
            ev4a.latency_us,
            ev4b.latency_us,
            ev5a.latency_us,
            ev5b.latency_us,
            ev6.latency_us
        );
    }

    #[test]
    fn dedicated_watchdog_thread_trips_on_live_pcb_dropout() {
        let sink = RecordingSink::new();
        let cfg = SafetyConfig {
            pcb_stale_timeout_us: 30_000, // 30 ms for fast deterministic test
            watchdog_poll_us: 1_000,
            ..Default::default()
        };
        let sup = SafetySupervisor::new(cfg, sink.clone());
        feed_nominal_baseline(&sup);
        sup.set_motion_active(true);

        let mut wdg = sup.start_watchdog().unwrap();
        std::thread::sleep(Duration::from_millis(60));
        wdg.shutdown();

        assert!(sup.is_latched());
        let ev = sup.last_crash().expect("watchdog crash event");
        assert!(matches!(ev.reason, CrashReason::PcbTelemetryStale { .. }));
        assert!(ev.latency_us < 1_000);
        assert_eq!(sink.count(), 1);
    }

    #[test]
    fn cam_arm_safety_blocks_move_on_estop_allows_relax_validates_and_clamps() {
        let sink = RecordingSink::new();
        let sup = SafetySupervisor::new(SafetyConfig::default(), sink);

        // Nominal: MoveCamArm validates finiteness & strictly clamps mechanical limits
        let raw_move = RobotAction::MoveCamArm {
            pan_deg: 135.0,
            pitch_deg: -10.0,
            speed_deg_s: Some(250.0),
        };
        let sanitized = sup
            .authorize_and_clamp_action(&raw_move)
            .expect("MoveCamArm allowed while unlatched");
        assert_eq!(
            sanitized,
            RobotAction::MoveCamArm {
                pan_deg: 90.0,
                pitch_deg: 0.0,
                speed_deg_s: Some(120.0),
            }
        );

        // Non-finite values rejected
        let nan_move = RobotAction::MoveCamArm {
            pan_deg: f32::NAN,
            pitch_deg: 45.0,
            speed_deg_s: None,
        };
        assert!(matches!(
            sup.authorize_and_clamp_action(&nan_move),
            Err(SafetyError::InvalidAction(_))
        ));

        // Latch E-STOP: MoveCamArm blocked (HTTP 423), RelaxCamArm ALWAYS allowed!
        sup.manual_estop();
        assert!(matches!(
            sup.authorize_and_clamp_action(&raw_move),
            Err(SafetyError::EstopLatched(_))
        ));
        assert!(sup.authorize_action(&RobotAction::RelaxCamArm).is_ok());
        assert_eq!(
            sup.authorize_and_clamp_action(&RobotAction::RelaxCamArm)
                .unwrap(),
            RobotAction::RelaxCamArm
        );

        // Clear E-STOP -> MoveCamArm permitted again
        sup.clear_estop(crate::DEFAULT_CLEAR_TOKEN).unwrap();
        let home = RobotAction::MoveCamArm {
            pan_deg: 0.0,
            pitch_deg: 45.0,
            speed_deg_s: None,
        };
        assert_eq!(
            sup.authorize_and_clamp_action(&home).unwrap(),
            RobotAction::MoveCamArm {
                pan_deg: 0.0,
                pitch_deg: 45.0,
                speed_deg_s: Some(40.0),
            }
        );
    }
}
