//! Pure-Rust Linux sysfs Hardware PWM driver (`GPIO12`/`GPIO13`, `pwmchip0:0,1`) for the
//! 2-DOF Camera Arm (`Surpass Hobby S2000ML` 20 kg·cm metal-gear servos).
//!
//! Design highlights:
//! - Zero external crates for PWM: directly drives `/sys/class/pwm/pwmchip{N}/pwm{ch}`.
//! - Starts **relaxed (`enable = 0`)** on boot so uncalibrated servos never jerk on startup.
//! - Smooth 50 Hz rate-limited slew thread (`default 40 deg/s`, clamped `5..=120 deg/s`) so a
//!   50 cm camera boom moves cleanly without whipping.
//! - Implements [`EmergencyStopSink`]: latching E-STOP immediately writes `enable = 0` to both
//!   PWM channels synchronously and halts slewing.
//! - Built-in `mock` and `disabled` backends for `--mock`, unit tests, and hosts without sysfs PWM.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use picker_core::{
    monotonic_us, CamArmStatus, CrashReason, EmergencyStopSink, CAM_ARM_DEFAULT_SPEED_DEG_S,
    CAM_ARM_HOME_PAN_DEG, CAM_ARM_HOME_PITCH_DEG, CAM_ARM_MAX_SPEED_DEG_S, CAM_ARM_MIN_SPEED_DEG_S,
    CAM_ARM_PAN_MAX_DEG, CAM_ARM_PAN_MIN_DEG, CAM_ARM_PITCH_MAX_DEG, CAM_ARM_PITCH_MIN_DEG,
};
use thiserror::Error;
use tracing::{debug, info, warn};

/// Standard RC servo 50 Hz PWM period (`20 ms` = `20_000_000 ns`).
pub const CAM_ARM_PWM_PERIOD_NS: u64 = 20_000_000;
/// Default minimum S2000ML pulse width in microseconds (`500 µs` = `500_000 ns`).
pub const CAM_ARM_DEFAULT_MIN_PULSE_US: u32 = 500;
/// Default maximum S2000ML pulse width in microseconds (`2500 µs` = `2_500_000 ns`).
pub const CAM_ARM_DEFAULT_MAX_PULSE_US: u32 = 2500;
/// Slew interpolation cadence (`50 Hz` = `20 ms`, matching the 50 Hz servo PWM period).
const SLEW_TICK: Duration = Duration::from_millis(20);
/// Maximum time to wait for udev `chgrp gpio` / `chmod g+rw` after exporting a new PWM channel.
const UDEV_EXPORT_WAIT: Duration = Duration::from_millis(600);
/// Angle convergence epsilon (degrees).
const ANGLE_EPSILON_DEG: f32 = 0.05;

/// Errors returned while parsing, opening, or commanding the hardware PWM camera arm.
#[derive(Debug, Error)]
pub enum PwmCamArmError {
    #[error("invalid --cam-arm-pwm spec '{spec}': {reason}")]
    InvalidSpec { spec: String, reason: String },
    #[error("PWM chip path not found: {0}")]
    ChipNotFound(PathBuf),
    #[error("sysfs PWM I/O error at {path}: {source}")]
    SysfsIo {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },
    #[error("camera arm PWM backend is unavailable ({0})")]
    Unavailable(String),
    #[error("non-finite camera arm target or speed parameter")]
    NonFinite,
}

/// Per-axis mechanical limits, electrical 180° pulse calibration, and polarity inversion.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PwmAxisConfig {
    /// Safe mechanical lower limit (degrees).
    pub min_deg: f32,
    /// Safe mechanical upper limit (degrees).
    pub max_deg: f32,
    /// Servo electrical full-scale lower angle corresponding to `min_pulse_us` (degrees).
    pub servo_min_deg: f32,
    /// Servo electrical full-scale upper angle corresponding to `max_pulse_us` (degrees).
    pub servo_max_deg: f32,
    /// Pulse width at `servo_min_deg` in microseconds (`500 µs` default for S2000ML).
    pub min_pulse_us: u32,
    /// Pulse width at `servo_max_deg` in microseconds (`2500 µs` default for S2000ML).
    pub max_pulse_us: u32,
    /// Flip servo mounting polarity (`t -> 1.0 - t`).
    pub invert: bool,
}

impl PwmAxisConfig {
    /// Default pan axis config: `-90°..+90°` mapped linearly to `500..2500 µs` (`0° = 1500 µs`).
    pub const fn pan_default(invert: bool) -> Self {
        Self {
            min_deg: CAM_ARM_PAN_MIN_DEG,
            max_deg: CAM_ARM_PAN_MAX_DEG,
            servo_min_deg: -90.0,
            servo_max_deg: 90.0,
            min_pulse_us: CAM_ARM_DEFAULT_MIN_PULSE_US,
            max_pulse_us: CAM_ARM_DEFAULT_MAX_PULSE_US,
            invert,
        }
    }

    /// Default pitch axis config: safe mechanical `0°..85°` within S2000ML `0°..180°`
    /// (`500..2500 µs`, `11.111 µs/deg`: `0°=500 µs`, `45°=1000 µs`, `85°=1444 µs`, `90°=1500 µs`).
    pub const fn pitch_default(invert: bool) -> Self {
        Self {
            min_deg: CAM_ARM_PITCH_MIN_DEG,
            max_deg: CAM_ARM_PITCH_MAX_DEG,
            servo_min_deg: 0.0,
            servo_max_deg: 180.0,
            min_pulse_us: CAM_ARM_DEFAULT_MIN_PULSE_US,
            max_pulse_us: CAM_ARM_DEFAULT_MAX_PULSE_US,
            invert,
        }
    }

    /// Clamps an angle strictly within `[min_deg, max_deg]`.
    #[inline]
    pub fn clamp_deg(&self, deg: f32) -> f32 {
        let lo = self.min_deg.min(self.max_deg);
        let hi = self.min_deg.max(self.max_deg);
        if !deg.is_finite() {
            return (lo + hi) * 0.5;
        }
        deg.clamp(lo, hi)
    }

    /// Maps an angle (after clamping to `[min_deg, max_deg]`) linearly into `[min_pulse_us, max_pulse_us]`.
    #[inline]
    pub fn angle_to_pulse_us(&self, deg: f32) -> u32 {
        let clamped = self.clamp_deg(deg);
        let span = (self.servo_max_deg - self.servo_min_deg).abs().max(1e-3);
        let mut t = ((clamped - self.servo_min_deg) / span).clamp(0.0, 1.0);
        if self.invert {
            t = 1.0 - t;
        }
        let lo = self.min_pulse_us.min(self.max_pulse_us);
        let hi = self.min_pulse_us.max(self.max_pulse_us);
        let us = lo as f32 + t * (hi - lo) as f32;
        (us.round() as u32).clamp(lo, hi)
    }

    /// Maps an angle to hardware PWM duty cycle in nanoseconds (`pulse_us * 1_000`).
    #[inline]
    pub fn angle_to_duty_ns(&self, deg: f32) -> u64 {
        u64::from(self.angle_to_pulse_us(deg)) * 1_000
    }
}

/// Complete configuration for the 2-DOF hardware PWM camera arm controller.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CamArmConfig {
    pub pan: PwmAxisConfig,
    pub pitch: PwmAxisConfig,
    pub home_pan_deg: f32,
    pub home_pitch_deg: f32,
    pub default_speed_deg_s: f32,
    pub min_speed_deg_s: f32,
    pub max_speed_deg_s: f32,
    pub period_ns: u64,
}

impl Default for CamArmConfig {
    fn default() -> Self {
        Self::with_inversions(false, false)
    }
}

impl CamArmConfig {
    pub const fn with_inversions(invert_pan: bool, invert_pitch: bool) -> Self {
        Self {
            pan: PwmAxisConfig::pan_default(invert_pan),
            pitch: PwmAxisConfig::pitch_default(invert_pitch),
            home_pan_deg: CAM_ARM_HOME_PAN_DEG,
            home_pitch_deg: CAM_ARM_HOME_PITCH_DEG,
            default_speed_deg_s: CAM_ARM_DEFAULT_SPEED_DEG_S,
            min_speed_deg_s: CAM_ARM_MIN_SPEED_DEG_S,
            max_speed_deg_s: CAM_ARM_MAX_SPEED_DEG_S,
            period_ns: CAM_ARM_PWM_PERIOD_NS,
        }
    }

    #[inline]
    pub fn clamp_speed(&self, speed_deg_s: Option<f32>) -> f32 {
        let raw = speed_deg_s.unwrap_or(self.default_speed_deg_s);
        let lo = self.min_speed_deg_s.min(self.max_speed_deg_s);
        let hi = self.min_speed_deg_s.max(self.max_speed_deg_s);
        if !raw.is_finite() {
            return self.default_speed_deg_s.clamp(lo, hi);
        }
        raw.clamp(lo, hi)
    }
}

/// Parsed `--cam-arm-pwm` / `PICKER_CAM_ARM_PWM` backend selector.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CamArmPwmSpec {
    Sysfs {
        chip_dir: PathBuf,
        pan_channel: u32,
        pitch_channel: u32,
    },
    Mock,
    Disabled,
}

/// Parses a `--cam-arm-pwm` specification string:
/// - `"pwmchip0:0,1"` or `"/sys/class/pwm/pwmchip0:0,1"` -> Linux sysfs hardware PWM
/// - `"mock"` -> in-memory deterministic mock backend
/// - `"off"` / `"none"` / `"disabled"` / `""` -> disabled backend
pub fn parse_cam_arm_pwm_spec(raw: &str) -> Result<CamArmPwmSpec, PwmCamArmError> {
    let trimmed = raw.trim();
    if trimmed.is_empty()
        || trimmed.eq_ignore_ascii_case("off")
        || trimmed.eq_ignore_ascii_case("none")
        || trimmed.eq_ignore_ascii_case("disabled")
    {
        return Ok(CamArmPwmSpec::Disabled);
    }
    if trimmed.eq_ignore_ascii_case("mock") {
        return Ok(CamArmPwmSpec::Mock);
    }

    let (chip_part, chans_part) =
        trimmed
            .rsplit_once(':')
            .ok_or_else(|| PwmCamArmError::InvalidSpec {
                spec: raw.to_string(),
                reason: "expected '<pwmchipN>:<pan_ch>,<pitch_ch>' (e.g. 'pwmchip0:0,1') or 'mock'"
                    .to_string(),
            })?;
    let (pan_str, pitch_str) =
        chans_part
            .split_once(',')
            .ok_or_else(|| PwmCamArmError::InvalidSpec {
                spec: raw.to_string(),
                reason: "expected two comma-separated PWM channels (e.g. '0,1')".to_string(),
            })?;

    let pan_channel = pan_str
        .trim()
        .parse::<u32>()
        .map_err(|_| PwmCamArmError::InvalidSpec {
            spec: raw.to_string(),
            reason: format!("invalid pan PWM channel '{}'", pan_str.trim()),
        })?;
    let pitch_channel =
        pitch_str
            .trim()
            .parse::<u32>()
            .map_err(|_| PwmCamArmError::InvalidSpec {
                spec: raw.to_string(),
                reason: format!("invalid pitch PWM channel '{}'", pitch_str.trim()),
            })?;
    if pan_channel == pitch_channel {
        return Err(PwmCamArmError::InvalidSpec {
            spec: raw.to_string(),
            reason: format!(
                "pan and pitch PWM channels must be distinct (both were {pan_channel})"
            ),
        });
    }

    let chip_trimmed = chip_part.trim();
    if chip_trimmed.is_empty() {
        return Err(PwmCamArmError::InvalidSpec {
            spec: raw.to_string(),
            reason: "empty pwmchip name".to_string(),
        });
    }
    let chip_dir = if chip_trimmed.starts_with('/') {
        PathBuf::from(chip_trimmed)
    } else {
        Path::new("/sys/class/pwm").join(chip_trimmed)
    };

    Ok(CamArmPwmSpec::Sysfs {
        chip_dir,
        pan_channel,
        pitch_channel,
    })
}

/// Low-level PWM output sink (real Linux sysfs, mock, or disabled).
trait PwmBackend: Send {
    fn label(&self) -> &str;
    fn is_connected(&self) -> bool;
    fn apply(&mut self, pan_duty_ns: u64, pitch_duty_ns: u64, enabled: bool)
        -> Result<(), PwmCamArmError>;
}

/// Real Linux sysfs PWM channel pair (`pwm0` = Pan GPIO12, `pwm1` = Pitch GPIO13).
struct SysfsPwmBackend {
    label: String,
    period_ns: u64,
    pan_dir: PathBuf,
    pitch_dir: PathBuf,
    hw_enabled: bool,
}

impl SysfsPwmBackend {
    fn open(
        chip_dir: &Path,
        pan_ch: u32,
        pitch_ch: u32,
        period_ns: u64,
    ) -> Result<Self, PwmCamArmError> {
        if !chip_dir.is_dir() {
            return Err(PwmCamArmError::ChipNotFound(chip_dir.to_path_buf()));
        }

        let pan_dir = Self::export_and_init_channel(chip_dir, pan_ch, period_ns)?;
        let pitch_dir = Self::export_and_init_channel(chip_dir, pitch_ch, period_ns)?;

        let chip_name = chip_dir
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("pwmchip0");
        let label = format!("sysfs:{chip_name}:{pan_ch},{pitch_ch}");
        info!(
            backend = %label,
            period_ns,
            "initialized Linux sysfs Hardware PWM 2-DOF camera arm (relaxed enable=0 at boot)"
        );

        Ok(Self {
            label,
            period_ns,
            pan_dir,
            pitch_dir,
            hw_enabled: false,
        })
    }

    fn export_and_init_channel(
        chip_dir: &Path,
        ch: u32,
        period_ns: u64,
    ) -> Result<PathBuf, PwmCamArmError> {
        let pwm_dir = chip_dir.join(format!("pwm{ch}"));
        if !pwm_dir.exists() {
            let export_path = chip_dir.join("export");
            let write_res = write_sysfs_str(&export_path, &ch.to_string());
            if let Err(err) = write_res {
                // Concurrent/previous export can report EBUSY or AlreadyExists even if dir just appeared.
                let is_already = matches!(
                    &err,
                    PwmCamArmError::SysfsIo { source, .. }
                        if source.kind() == std::io::ErrorKind::AlreadyExists
                            || source.raw_os_error() == Some(libc::EBUSY)
                );
                if !is_already && !pwm_dir.exists() {
                    return Err(err);
                }
            }
        }

        // Wait briefly for udev `chgrp gpio` / `chmod g+rw` on freshly exported attributes.
        let period_path = pwm_dir.join("period");
        let duty_path = pwm_dir.join("duty_cycle");
        let enable_path = pwm_dir.join("enable");
        let deadline = Instant::now() + UDEV_EXPORT_WAIT;
        loop {
            let ready = is_writable(&period_path)
                && is_writable(&duty_path)
                && is_writable(&enable_path);
            if ready || Instant::now() >= deadline {
                break;
            }
            thread::sleep(Duration::from_millis(20));
        }

        // Start strictly relaxed (`enable = 0`), zero out any stale high duty_cycle before
        // writing `period = 20_000_000` ns so Linux never rejects `period < duty_cycle` (EINVAL).
        write_sysfs_str(&enable_path, "0")?;
        let _ = write_sysfs_str(&duty_path, "0");
        write_sysfs_str(&period_path, &period_ns.to_string())?;
        write_sysfs_str(&enable_path, "0")?;

        Ok(pwm_dir)
    }

    fn clamp_duty_ns(&self, duty_ns: u64) -> u64 {
        let max_safe = self.period_ns.saturating_sub(500_000);
        duty_ns.min(max_safe)
    }
}

impl PwmBackend for SysfsPwmBackend {
    fn label(&self) -> &str {
        &self.label
    }

    fn is_connected(&self) -> bool {
        true
    }

    fn apply(
        &mut self,
        pan_duty_ns: u64,
        pitch_duty_ns: u64,
        enabled: bool,
    ) -> Result<(), PwmCamArmError> {
        if !enabled {
            let r1 = write_sysfs_str(&self.pan_dir.join("enable"), "0");
            let r2 = write_sysfs_str(&self.pitch_dir.join("enable"), "0");
            self.hw_enabled = false;
            r1?;
            r2?;
            return Ok(());
        }

        let pan_ns = self.clamp_duty_ns(pan_duty_ns);
        let pitch_ns = self.clamp_duty_ns(pitch_duty_ns);

        write_sysfs_str(&self.pan_dir.join("duty_cycle"), &pan_ns.to_string())?;
        write_sysfs_str(&self.pitch_dir.join("duty_cycle"), &pitch_ns.to_string())?;

        if !self.hw_enabled {
            write_sysfs_str(&self.pan_dir.join("enable"), "1")?;
            write_sysfs_str(&self.pitch_dir.join("enable"), "1")?;
            self.hw_enabled = true;
        }
        Ok(())
    }
}

fn is_writable(path: &Path) -> bool {
    OpenOptions::new().write(true).open(path).is_ok()
}

fn write_sysfs_str(path: &Path, val: &str) -> Result<(), PwmCamArmError> {
    let mut f = OpenOptions::new()
        .write(true)
        .open(path)
        .map_err(|source| PwmCamArmError::SysfsIo {
            path: path.to_path_buf(),
            source,
        })?;
    f.write_all(val.as_bytes())
        .map_err(|source| PwmCamArmError::SysfsIo {
            path: path.to_path_buf(),
            source,
        })
}

/// Deterministic in-memory mock PWM backend for `--mock`, integration tests, and dev laptops.
struct MockPwmBackend;

impl MockPwmBackend {
    fn new() -> Self {
        Self
    }
}

impl PwmBackend for MockPwmBackend {
    fn label(&self) -> &str {
        "mock"
    }

    fn is_connected(&self) -> bool {
        true
    }

    fn apply(
        &mut self,
        _pan_duty_ns: u64,
        _pitch_duty_ns: u64,
        _enabled: bool,
    ) -> Result<(), PwmCamArmError> {
        Ok(())
    }
}

/// Disabled / offline backend when `--cam-arm-pwm` is unset or hardware chip is absent.
struct DisabledPwmBackend {
    label: String,
}

impl PwmBackend for DisabledPwmBackend {
    fn label(&self) -> &str {
        &self.label
    }

    fn is_connected(&self) -> bool {
        false
    }

    fn apply(
        &mut self,
        _pan_duty_ns: u64,
        _pitch_duty_ns: u64,
        enabled: bool,
    ) -> Result<(), PwmCamArmError> {
        if enabled {
            return Err(PwmCamArmError::Unavailable(self.label.clone()));
        }
        Ok(())
    }
}

struct ControllerInner {
    cfg: CamArmConfig,
    backend: Box<dyn PwmBackend>,
    enabled: bool,
    pan_deg: f32,
    pitch_deg: f32,
    target_pan_deg: f32,
    target_pitch_deg: f32,
    speed_deg_s: f32,
    pan_pulse_us: u32,
    pitch_pulse_us: u32,
    slewing: bool,
    stop_thread: bool,
    last_step_at: Instant,
}

impl ControllerInner {
    fn snapshot(&self) -> CamArmStatus {
        CamArmStatus {
            connected: self.backend.is_connected(),
            enabled: self.enabled,
            backend: self.backend.label().to_string(),
            pan_deg: self.pan_deg,
            pitch_deg: self.pitch_deg,
            target_pan_deg: self.target_pan_deg,
            target_pitch_deg: self.target_pitch_deg,
            pan_min_deg: self.cfg.pan.min_deg,
            pan_max_deg: self.cfg.pan.max_deg,
            pitch_min_deg: self.cfg.pitch.min_deg,
            pitch_max_deg: self.cfg.pitch.max_deg,
            pan_pulse_us: self.pan_pulse_us,
            pitch_pulse_us: self.pitch_pulse_us,
        }
    }

    fn step_toward_target(&mut self, dt_s: f32) -> bool {
        if !self.enabled {
            self.slewing = false;
            return false;
        }
        let max_step = (self.speed_deg_s * dt_s.clamp(0.001, 0.05)).max(0.01);
        self.pan_deg = approach(self.pan_deg, self.target_pan_deg, max_step);
        self.pitch_deg = approach(self.pitch_deg, self.target_pitch_deg, max_step);

        let pan_us = self.cfg.pan.angle_to_pulse_us(self.pan_deg);
        let pitch_us = self.cfg.pitch.angle_to_pulse_us(self.pitch_deg);
        let pan_ns = u64::from(pan_us) * 1_000;
        let pitch_ns = u64::from(pitch_us) * 1_000;

        if let Err(err) = self.backend.apply(pan_ns, pitch_ns, true) {
            warn!(error = %err, "failed to write camera arm PWM duty_cycle during slew");
            self.slewing = false;
            return false;
        }
        self.pan_pulse_us = pan_us;
        self.pitch_pulse_us = pitch_us;

        let converged = (self.pan_deg - self.target_pan_deg).abs() <= ANGLE_EPSILON_DEG
            && (self.pitch_deg - self.target_pitch_deg).abs() <= ANGLE_EPSILON_DEG;
        if converged {
            self.pan_deg = self.target_pan_deg;
            self.pitch_deg = self.target_pitch_deg;
            let final_pan_us = self.cfg.pan.angle_to_pulse_us(self.pan_deg);
            let final_pitch_us = self.cfg.pitch.angle_to_pulse_us(self.pitch_deg);
            let _ = self.backend.apply(
                u64::from(final_pan_us) * 1_000,
                u64::from(final_pitch_us) * 1_000,
                true,
            );
            self.pan_pulse_us = final_pan_us;
            self.pitch_pulse_us = final_pitch_us;
            self.slewing = false;
            false
        } else {
            self.slewing = true;
            true
        }
    }
}

#[inline]
fn approach(current: f32, target: f32, max_delta: f32) -> f32 {
    let diff = target - current;
    if diff.abs() <= max_delta {
        target
    } else {
        current + diff.signum() * max_delta
    }
}

struct Shared {
    inner: Mutex<ControllerInner>,
    wake: Condvar,
}

/// Thread-safe, rate-limited 2-DOF Raspberry Pi Hardware PWM Camera Arm controller.
pub struct CamArmController {
    shared: Arc<Shared>,
    slew_thread: Mutex<Option<JoinHandle<()>>>,
}

impl CamArmController {
    /// Opens a real Linux sysfs hardware PWM controller (e.g. `/sys/class/pwm/pwmchip0`, ch `0,1`).
    pub fn open_sysfs(
        chip_dir: impl AsRef<Path>,
        pan_channel: u32,
        pitch_channel: u32,
        cfg: CamArmConfig,
    ) -> Result<Arc<Self>, PwmCamArmError> {
        let backend = SysfsPwmBackend::open(
            chip_dir.as_ref(),
            pan_channel,
            pitch_channel,
            cfg.period_ns,
        )?;
        Ok(Self::from_backend(Box::new(backend), cfg, true))
    }

    /// Creates a deterministic in-memory mock controller (used by `--mock` and tests).
    pub fn new_mock(cfg: CamArmConfig) -> Arc<Self> {
        Self::from_backend(Box::new(MockPwmBackend::new()), cfg, true)
    }

    /// Creates a disconnected/disabled controller (used when `--cam-arm-pwm` is unset or failed).
    pub fn new_disabled(label: impl Into<String>, cfg: CamArmConfig) -> Arc<Self> {
        Self::from_backend(
            Box::new(DisabledPwmBackend {
                label: label.into(),
            }),
            cfg,
            false,
        )
    }

    /// Opens a controller according to a parsed [`CamArmPwmSpec`].
    pub fn from_spec(
        spec: &CamArmPwmSpec,
        cfg: CamArmConfig,
    ) -> Result<Arc<Self>, PwmCamArmError> {
        match spec {
            CamArmPwmSpec::Sysfs {
                chip_dir,
                pan_channel,
                pitch_channel,
            } => Self::open_sysfs(chip_dir, *pan_channel, *pitch_channel, cfg),
            CamArmPwmSpec::Mock => Ok(Self::new_mock(cfg)),
            CamArmPwmSpec::Disabled => Ok(Self::new_disabled("disabled", cfg)),
        }
    }

    fn from_backend(
        backend: Box<dyn PwmBackend>,
        cfg: CamArmConfig,
        spawn_slew_thread: bool,
    ) -> Arc<Self> {
        let home_pan = cfg.pan.clamp_deg(cfg.home_pan_deg);
        let home_pitch = cfg.pitch.clamp_deg(cfg.home_pitch_deg);
        let shared = Arc::new(Shared {
            inner: Mutex::new(ControllerInner {
                cfg,
                backend,
                enabled: false,
                pan_deg: home_pan,
                pitch_deg: home_pitch,
                target_pan_deg: home_pan,
                target_pitch_deg: home_pitch,
                speed_deg_s: cfg.default_speed_deg_s,
                pan_pulse_us: 0,
                pitch_pulse_us: 0,
                slewing: false,
                stop_thread: false,
                last_step_at: Instant::now(),
            }),
            wake: Condvar::new(),
        });

        let handle = if spawn_slew_thread {
            let shared_t = Arc::clone(&shared);
            match thread::Builder::new()
                .name("picker-cam-arm-slew".to_string())
                .spawn(move || slew_thread_main(shared_t))
            {
                Ok(h) => Some(h),
                Err(err) => {
                    warn!(error = %err, "failed to spawn camera arm 50 Hz slew thread");
                    None
                }
            }
        } else {
            None
        };

        Arc::new(Self {
            shared,
            slew_thread: Mutex::new(handle),
        })
    }

    /// Returns a fast, non-blocking snapshot of current camera arm state & PWM pulse widths.
    pub fn status(&self) -> CamArmStatus {
        self.shared
            .inner
            .lock()
            .expect("cam_arm inner lock")
            .snapshot()
    }

    /// Smoothly slews the 2-DOF camera arm to `(pan_deg, pitch_deg)` at `speed_deg_s` (default `40 deg/s`).
    ///
    /// Immediately enables hardware PWM (`enable = 1`) with the initial interpolated step and
    /// wakes the 50 Hz slew thread until convergence.
    pub fn move_to(
        &self,
        pan_deg: f32,
        pitch_deg: f32,
        speed_deg_s: Option<f32>,
    ) -> Result<CamArmStatus, PwmCamArmError> {
        if !pan_deg.is_finite()
            || !pitch_deg.is_finite()
            || speed_deg_s.is_some_and(|s| !s.is_finite())
        {
            return Err(PwmCamArmError::NonFinite);
        }

        let mut inner = self.shared.inner.lock().expect("cam_arm inner lock");
        if !inner.backend.is_connected() {
            return Err(PwmCamArmError::Unavailable(
                inner.backend.label().to_string(),
            ));
        }

        let clamped_pan = inner.cfg.pan.clamp_deg(pan_deg);
        let clamped_pitch = inner.cfg.pitch.clamp_deg(pitch_deg);
        let clamped_speed = inner.cfg.clamp_speed(speed_deg_s);

        inner.target_pan_deg = clamped_pan;
        inner.target_pitch_deg = clamped_pitch;
        inner.speed_deg_s = clamped_speed;
        inner.enabled = true;
        inner.last_step_at = Instant::now();

        // Take one immediate initial 20 ms step (or enable directly at home `(0, 45)` when targeting home)
        // and write duty_cycle + enable=1 synchronously so status & sysfs reflect `enable=1` right away.
        let initial_step = clamped_speed * SLEW_TICK.as_secs_f32();
        inner.pan_deg = approach(inner.pan_deg, clamped_pan, initial_step);
        inner.pitch_deg = approach(inner.pitch_deg, clamped_pitch, initial_step);

        let pan_us = inner.cfg.pan.angle_to_pulse_us(inner.pan_deg);
        let pitch_us = inner.cfg.pitch.angle_to_pulse_us(inner.pitch_deg);
        let pan_ns = u64::from(pan_us) * 1_000;
        let pitch_ns = u64::from(pitch_us) * 1_000;
        if let Err(err) = inner.backend.apply(pan_ns, pitch_ns, true) {
            inner.enabled = false;
            inner.slewing = false;
            inner.pan_pulse_us = 0;
            inner.pitch_pulse_us = 0;
            return Err(err);
        }

        inner.pan_pulse_us = pan_us;
        inner.pitch_pulse_us = pitch_us;
        let needs_slew = (inner.pan_deg - inner.target_pan_deg).abs() > ANGLE_EPSILON_DEG
            || (inner.pitch_deg - inner.target_pitch_deg).abs() > ANGLE_EPSILON_DEG;
        inner.slewing = needs_slew;

        let snap = inner.snapshot();
        drop(inner);
        if needs_slew {
            self.shared.wake.notify_all();
        }
        debug!(
            pan_deg = snap.pan_deg,
            pitch_deg = snap.pitch_deg,
            target_pan_deg = snap.target_pan_deg,
            target_pitch_deg = snap.target_pitch_deg,
            pan_pulse_us = snap.pan_pulse_us,
            pitch_pulse_us = snap.pitch_pulse_us,
            "camera arm move_to dispatched"
        );
        Ok(snap)
    }

    /// Moves the 2-DOF camera arm smoothly to its configured home pose (`0°, 45°`).
    pub fn home(&self) -> Result<CamArmStatus, PwmCamArmError> {
        let (hp, hpi) = {
            let inner = self.shared.inner.lock().expect("cam_arm inner lock");
            (inner.cfg.home_pan_deg, inner.cfg.home_pitch_deg)
        };
        self.move_to(hp, hpi, None)
    }

    /// Immediately relaxes both PWM channels (`enable = 0`) and stops slewing.
    ///
    /// Safe to invoke from E-STOP, REST `/cam-arm/relax`, or `SIGTERM` clean shutdown.
    pub fn relax(&self) -> CamArmStatus {
        let mut inner = self.shared.inner.lock().expect("cam_arm inner lock");
        inner.enabled = false;
        inner.slewing = false;
        inner.target_pan_deg = inner.pan_deg;
        inner.target_pitch_deg = inner.pitch_deg;
        inner.pan_pulse_us = 0;
        inner.pitch_pulse_us = 0;
        if inner.backend.is_connected() {
            if let Err(err) = inner.backend.apply(0, 0, false) {
                warn!(error = %err, "failed to disable camera arm PWM channels during relax");
            }
        }
        let snap = inner.snapshot();
        drop(inner);
        self.shared.wake.notify_all();
        snap
    }

    /// Relaxes PWM outputs and cleanly stops & joins the 50 Hz slew thread.
    pub fn shutdown(&self) {
        {
            let mut inner = self.shared.inner.lock().expect("cam_arm inner lock");
            inner.enabled = false;
            inner.slewing = false;
            inner.stop_thread = true;
            inner.pan_pulse_us = 0;
            inner.pitch_pulse_us = 0;
            if inner.backend.is_connected() {
                let _ = inner.backend.apply(0, 0, false);
            }
        }
        self.shared.wake.notify_all();
        if let Ok(mut slot) = self.slew_thread.lock() {
            if let Some(handle) = slot.take() {
                let _ = handle.join();
            }
        }
    }
}

impl EmergencyStopSink for CamArmController {
    fn hard_stop_now(&self, _reason: CrashReason) -> u64 {
        let _ = self.relax();
        monotonic_us()
    }
}

impl Drop for CamArmController {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn slew_thread_main(shared: Arc<Shared>) {
    let mut inner = shared.inner.lock().expect("cam_arm slew lock");
    loop {
        if inner.stop_thread {
            break;
        }
        if !inner.enabled || !inner.slewing {
            inner = shared.wake.wait(inner).expect("cam_arm condvar wait");
            inner.last_step_at = Instant::now();
            continue;
        }

        let now = Instant::now();
        let dt_s = now
            .saturating_duration_since(inner.last_step_at)
            .as_secs_f32()
            .max(SLEW_TICK.as_secs_f32() * 0.5);
        inner.last_step_at = now;

        let still_slewing = inner.step_toward_target(dt_s);
        if still_slewing {
            let (guard, _timeout) = shared
                .wake
                .wait_timeout(inner, SLEW_TICK)
                .expect("cam_arm condvar wait_timeout");
            inner = guard;
        }
    }
}

/// Helper to read a sysfs integer attribute (useful for diagnostics & tests).
pub fn read_sysfs_u64(path: &Path) -> std::io::Result<u64> {
    let raw = fs::read_to_string(path)?;
    raw.trim()
        .parse::<u64>()
        .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn angle_to_pulse_math_clamping_and_inversion_are_exact() {
        let pan = PwmAxisConfig::pan_default(false);
        assert_eq!(pan.angle_to_pulse_us(-90.0), 500);
        assert_eq!(pan.angle_to_pulse_us(0.0), 1500);
        assert_eq!(pan.angle_to_pulse_us(15.0), 1667);
        assert_eq!(pan.angle_to_pulse_us(90.0), 2500);
        // Strict clamping past mechanical limits
        assert_eq!(pan.angle_to_pulse_us(-180.0), 500);
        assert_eq!(pan.angle_to_pulse_us(180.0), 2500);

        let pan_inv = PwmAxisConfig::pan_default(true);
        assert_eq!(pan_inv.angle_to_pulse_us(-90.0), 2500);
        assert_eq!(pan_inv.angle_to_pulse_us(0.0), 1500);
        assert_eq!(pan_inv.angle_to_pulse_us(15.0), 1333);
        assert_eq!(pan_inv.angle_to_pulse_us(90.0), 500);

        let pitch = PwmAxisConfig::pitch_default(false);
        assert_eq!(pitch.angle_to_pulse_us(0.0), 500);
        assert_eq!(pitch.angle_to_pulse_us(45.0), 1000);
        assert_eq!(pitch.angle_to_pulse_us(75.0), 1333);
        assert_eq!(pitch.angle_to_pulse_us(85.0), 1444);
        assert_eq!(pitch.angle_to_pulse_us(-20.0), 500);
        assert_eq!(pitch.angle_to_pulse_us(120.0), 1444);

        let pitch_inv = PwmAxisConfig::pitch_default(true);
        assert_eq!(pitch_inv.angle_to_pulse_us(0.0), 2500);
        assert_eq!(pitch_inv.angle_to_pulse_us(45.0), 2000);
        assert_eq!(pitch_inv.angle_to_pulse_us(85.0), 1556);

        // Custom pulse range support
        let custom = PwmAxisConfig {
            min_deg: -45.0,
            max_deg: 45.0,
            servo_min_deg: -45.0,
            servo_max_deg: 45.0,
            min_pulse_us: 1000,
            max_pulse_us: 2000,
            invert: false,
        };
        assert_eq!(custom.angle_to_pulse_us(-45.0), 1000);
        assert_eq!(custom.angle_to_pulse_us(0.0), 1500);
        assert_eq!(custom.angle_to_pulse_us(45.0), 2000);
        assert_eq!(custom.angle_to_duty_ns(0.0), 1_500_000);
    }

    #[test]
    fn parses_cam_arm_pwm_specs_cleanly() {
        assert_eq!(
            parse_cam_arm_pwm_spec("pwmchip0:0,1").unwrap(),
            CamArmPwmSpec::Sysfs {
                chip_dir: PathBuf::from("/sys/class/pwm/pwmchip0"),
                pan_channel: 0,
                pitch_channel: 1,
            }
        );
        assert_eq!(
            parse_cam_arm_pwm_spec("/tmp/fake_pwmchip0:2,3").unwrap(),
            CamArmPwmSpec::Sysfs {
                chip_dir: PathBuf::from("/tmp/fake_pwmchip0"),
                pan_channel: 2,
                pitch_channel: 3,
            }
        );
        assert_eq!(
            parse_cam_arm_pwm_spec("mock").unwrap(),
            CamArmPwmSpec::Mock
        );
        assert_eq!(
            parse_cam_arm_pwm_spec("off").unwrap(),
            CamArmPwmSpec::Disabled
        );
        assert!(parse_cam_arm_pwm_spec("pwmchip0:0,0").is_err());
        assert!(parse_cam_arm_pwm_spec("pwmchip0").is_err());
    }

    #[test]
    fn mock_controller_starts_relaxed_slews_smoothly_and_relaxes_on_estop() {
        let ctrl = CamArmController::new_mock(CamArmConfig::default());

        // Starts relaxed at home (0, 45)
        let st0 = ctrl.status();
        assert!(st0.connected);
        assert!(!st0.enabled);
        assert_eq!(st0.backend, "mock");
        assert!((st0.pan_deg - 0.0).abs() < 1e-3);
        assert!((st0.pitch_deg - 45.0).abs() < 1e-3);
        assert_eq!(st0.pan_pulse_us, 0);
        assert_eq!(st0.pitch_pulse_us, 0);

        // Command an out-of-range move at 120 deg/s -> strictly clamped & slews smoothly
        let st_start = ctrl.move_to(140.0, 95.0, Some(500.0)).unwrap();
        assert!(st_start.enabled);
        assert!((st_start.target_pan_deg - 90.0).abs() < 1e-3);
        assert!((st_start.target_pitch_deg - 85.0).abs() < 1e-3);
        // Should NOT instantaneously jump from 0 -> 90 in a single 20 ms tick!
        assert!(
            st_start.pan_deg < 20.0,
            "expected smooth slew start, got pan_deg={}",
            st_start.pan_deg
        );

        // Wait for convergence (90 deg at 120 deg/s ~= 0.75 s)
        let deadline = Instant::now() + Duration::from_secs(2);
        let mut converged = false;
        while Instant::now() < deadline {
            let st = ctrl.status();
            if (st.pan_deg - 90.0).abs() < 0.2 && (st.pitch_deg - 85.0).abs() < 0.2 {
                assert_eq!(st.pan_pulse_us, 2500);
                assert_eq!(st.pitch_pulse_us, 1444);
                converged = true;
                break;
            }
            thread::sleep(Duration::from_millis(20));
        }
        assert!(converged, "mock slew thread did not converge to (90, 85)");

        // Trigger E-STOP hook -> immediately relaxes PWM and stops slewing
        let _ = ctrl.move_to(-80.0, 10.0, Some(30.0)).unwrap();
        let stop_us = ctrl.hard_stop_now(CrashReason::ManualOperator);
        assert!(stop_us > 0);
        let st_relaxed = ctrl.status();
        assert!(!st_relaxed.enabled);
        assert_eq!(st_relaxed.pan_pulse_us, 0);
        assert_eq!(st_relaxed.pitch_pulse_us, 0);

        // Verify angle stays frozen after relax
        let frozen_pan = st_relaxed.pan_deg;
        thread::sleep(Duration::from_millis(60));
        assert!((ctrl.status().pan_deg - frozen_pan).abs() < 1e-3);
    }

    #[test]
    fn sysfs_backend_writes_exact_period_duty_cycle_and_enable_files() {
        // Simulate a pre-exported Linux /sys/class/pwm/pwmchip0 directory tree in /tmp.
        let chip_dir = std::env::temp_dir().join(format!(
            "picker_test_pwmchip0_{}_{}",
            std::process::id(),
            monotonic_us()
        ));
        for ch in [0u32, 1u32] {
            let dir = chip_dir.join(format!("pwm{ch}"));
            fs::create_dir_all(&dir).unwrap();
            fs::write(dir.join("period"), "0").unwrap();
            fs::write(dir.join("duty_cycle"), "0").unwrap();
            fs::write(dir.join("enable"), "1").unwrap();
        }

        let ctrl = CamArmController::open_sysfs(&chip_dir, 0, 1, CamArmConfig::default()).unwrap();

        // Must boot strictly relaxed (enable = 0) with 50 Hz period = 20_000_000 ns
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm0/period")).unwrap(), 20_000_000);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm1/period")).unwrap(), 20_000_000);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm0/enable")).unwrap(), 0);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm1/enable")).unwrap(), 0);

        // Move to (15, 45) at 120 deg/s and verify exact sysfs duty_cycle & enable=1
        let st = ctrl.move_to(15.0, 45.0, Some(120.0)).unwrap();
        assert!(st.enabled);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm0/enable")).unwrap(), 1);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm1/enable")).unwrap(), 1);

        let deadline = Instant::now() + Duration::from_secs(1);
        while Instant::now() < deadline {
            if (ctrl.status().pan_deg - 15.0).abs() < 0.1 {
                break;
            }
            thread::sleep(Duration::from_millis(15));
        }
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm0/duty_cycle")).unwrap(), 1_667_000);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm1/duty_cycle")).unwrap(), 1_000_000);

        // Relax -> immediately sets enable=0 on both channels
        let relaxed = ctrl.relax();
        assert!(!relaxed.enabled);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm0/enable")).unwrap(), 0);
        assert_eq!(read_sysfs_u64(&chip_dir.join("pwm1/enable")).unwrap(), 0);

        ctrl.shutdown();
        let _ = fs::remove_dir_all(&chip_dir);
    }
}
