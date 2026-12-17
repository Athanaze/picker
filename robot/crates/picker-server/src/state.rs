//! Shared runtime state connecting PCB telemetry, `< 1 ms` safety supervisor,
//! V4L2/ESP32/serial/mock cameras, Feetech arm/hand/rover actuators, host system monitor,
//! and the unified OpenAI/`agy-openai-proxy` LLM agent controller.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::time::Duration;

use picker_cam::{
    is_valid_rotation_deg, CameraRegistry, CameraStats, Esp32MjpegHandle, LatestFrameSlot,
    MockCamera, MockCameraConfig, SerialOv2640Handle, SerialOv7670Handle, V4l2CameraHandle,
};
use picker_core::{
    monotonic_us, ArmHandState, CamArmStatus, CrashEvent, CrashReason, EmergencyStopSink,
    PcbTelemetry, RobotAction, SafetyError, SafetySnapshot, ROVER_NEUTRAL_US,
};
use picker_pcb::{
    CrashKind, MockPcbConfig, MockPcbSource, PcbReaderHandle, PcbStatusJson, PcbTelemetryHub,
};
use picker_safety::{SafetyConfig, SafetySupervisor, WatchdogHandle};
use picker_servos::{
    ArmPoller, CamArmConfig, CamArmController, MockRoverSink, MockServoBus, PwmCamArmError,
    RobotActuator, ServoSeries, DEFAULT_ARM_POLL_HZ,
};
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tokio::sync::watch;
use tracing::{info, warn};

use crate::agent::{AgentController, AgentStatus};
use crate::recorder::{Recorder, RecordingMeta};
use crate::sysmon::{SystemMonitor, SystemSnapshot};

/// Background OS threads and async stream tasks kept alive for the server lifetime.
pub struct RuntimeHandles {
    pub watchdog: Option<WatchdogHandle>,
    pub pcb_reader: Option<Mutex<PcbReaderHandle>>,
    pub arm_poller: Option<Mutex<ArmPoller>>,
    pub sys_monitor: Option<Mutex<SystemMonitor>>,
    pub v4l2_cameras: Mutex<Vec<V4l2CameraHandle>>,
    pub esp32_cameras: Mutex<Vec<Esp32MjpegHandle>>,
    pub ov2640_cameras: Mutex<Vec<SerialOv2640Handle>>,
    pub ov7670_cameras: Mutex<Vec<SerialOv7670Handle>>,
    pub mock_cameras: Mutex<Vec<MockCamera>>,
}

impl Default for RuntimeHandles {
    fn default() -> Self {
        Self {
            watchdog: None,
            pcb_reader: None,
            arm_poller: None,
            sys_monitor: None,
            v4l2_cameras: Mutex::new(Vec::new()),
            esp32_cameras: Mutex::new(Vec::new()),
            ov2640_cameras: Mutex::new(Vec::new()),
            ov7670_cameras: Mutex::new(Vec::new()),
            mock_cameras: Mutex::new(Vec::new()),
        }
    }
}

/// Concise Mission Control E-STOP summary included in `/ws/telemetry` and `/state`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EstopTelemetry {
    pub latched: bool,
    pub reason: Option<CrashReason>,
    pub latency_us: Option<u64>,
    pub crash_count: u64,
    pub blocked_llm_actions: u64,
    pub motion_active: bool,
    pub pcb_age_us: Option<u64>,
    pub last_crash: Option<CrashEvent>,
}

/// Unified telemetry snapshot served by both `GET /state` and `WS /ws/telemetry`.
///
/// Preserves 100% backwards-compatibility with legacy `StateResponse` fields (`safety`,
/// `arm_hand.arm`, `pcb*`, `cameras`) while also carrying Mission Control's `estop`,
/// `arm_hand.arm_joints`, `sys`, and `agent` fields.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StateResponse {
    pub mode: String,
    pub host_us: u64,
    pub uptime_us: u64,
    pub pcb_online: bool,
    pub pcb_rx_samples: u64,
    pub pcb_bad_crc: u64,
    pub pcb: Option<PcbTelemetry>,
    pub pcb_status_json: Option<PcbStatusJson>,
    pub arm_hand: ArmHandState,
    #[serde(default)]
    pub cam_arm: CamArmStatus,
    pub safety: SafetySnapshot,
    pub estop: EstopTelemetry,
    pub cameras: Vec<CameraStats>,
    pub sys: SystemSnapshot,
    pub agent: AgentStatus,
    pub action_count: u64,
    /// Active sensor recording (live sample/duration counters), if any.
    #[serde(default)]
    pub recording: Option<RecordingMeta>,
}

/// Result of dispatching a single `RobotAction` through `SafetySupervisor` + `RobotActuator` / `CamArmController`.
#[derive(Debug, Clone)]
pub struct LocalActionDispatch {
    pub dispatched_us: u64,
    pub action_count: u64,
    pub arm_hand: ArmHandState,
    pub cam_arm: CamArmStatus,
}

/// Errors returned when dispatching a local `RobotAction`.
#[derive(Debug, Error)]
pub enum LocalActionError {
    #[error("{0}")]
    Safety(#[from] SafetyError),
    #[error("{0}")]
    Actuator(String),
    #[error("camera arm PWM controller unavailable: {0}")]
    CamArmUnavailable(String),
}

/// Complete shared application state mounted into Axum handlers, WebSockets & the OpenAI loop.
pub struct AppState {
    pub mode: String,
    pub started_us: u64,
    pub pcb_hub: Arc<PcbTelemetryHub>,
    pub mock_pcb: Option<Arc<MockPcbSource>>,
    pub safety: Arc<SafetySupervisor>,
    pub actuator: Arc<RobotActuator>,
    pub cam_arm: Arc<CamArmController>,
    pub cameras: Arc<CameraRegistry>,
    pub agent: Arc<AgentController>,
    pub action_count: AtomicU64,
    pub blocked_actions_count: AtomicU64,
    pub estop_event_tx: watch::Sender<u64>,
    pub estop_event_rx: watch::Receiver<u64>,
    pub camera_orientations_path: RwLock<Option<PathBuf>>,
    pub saved_orientations: Mutex<BTreeMap<String, u16>>,
    pub recorder: Arc<Recorder>,
    pub handles: RuntimeHandles,
}

impl AppState {
    /// Cleanly relaxes the 2-DOF PWM camera arm and halts all V4L2, HTTP, and serial camera streams
    /// on graceful shutdown (`SIGTERM`/`SIGINT`) so hardware returns to idle immediately.
    pub fn shutdown_cameras(&self) {
        self.cam_arm.shutdown();
        if let Ok(mut cams) = self.handles.v4l2_cameras.lock() {
            for cam in cams.iter_mut() {
                cam.shutdown();
            }
        }
        if let Ok(mut cams) = self.handles.esp32_cameras.lock() {
            for cam in cams.drain(..) {
                cam.abort();
            }
        }
        if let Ok(mut cams) = self.handles.ov2640_cameras.lock() {
            for cam in cams.iter_mut() {
                cam.shutdown();
            }
        }
        if let Ok(mut cams) = self.handles.ov7670_cameras.lock() {
            for cam in cams.iter_mut() {
                cam.shutdown();
            }
        }
    }

    /// Configures the optional JSON persistence path for per-camera 90° CW rotations and
    /// immediately loads any saved orientations into currently registered camera slots.
    pub fn set_camera_orientations_path(&self, path: Option<PathBuf>) {
        if let Ok(mut guard) = self.camera_orientations_path.write() {
            *guard = path;
        }
        self.load_camera_orientations();
    }

    /// Loads persisted per-camera `rotation_deg` entries from `camera_orientations_path` (if set
    /// and present on disk) and applies them to all matching registered camera slots.
    pub fn load_camera_orientations(&self) {
        let Some(path) = self
            .camera_orientations_path
            .read()
            .ok()
            .and_then(|g| g.clone())
        else {
            return;
        };
        let raw = match std::fs::read_to_string(&path) {
            Ok(s) => s,
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => return,
            Err(err) => {
                warn!(
                    path = %path.display(),
                    error = %err,
                    "failed to read camera orientations file; continuing with default 0 deg"
                );
                return;
            }
        };
        let parsed: BTreeMap<String, u16> = match serde_json::from_str(&raw) {
            Ok(map) => map,
            Err(err) => {
                warn!(
                    path = %path.display(),
                    error = %err,
                    "failed to parse camera orientations JSON; continuing with default 0 deg"
                );
                return;
            }
        };

        let mut valid_map = BTreeMap::new();
        let mut applied = 0usize;
        for (name, deg) in parsed {
            if !is_valid_rotation_deg(deg) {
                warn!(
                    camera = %name,
                    rotation_deg = deg,
                    "ignoring invalid saved camera rotation_deg (expected 0/90/180/270)"
                );
                continue;
            }
            valid_map.insert(name.clone(), deg);
            if let Some(slot) = self.cameras.get(&name) {
                if slot.set_rotation_deg(deg).is_ok() {
                    applied += 1;
                }
            }
        }
        if let Ok(mut saved) = self.saved_orientations.lock() {
            *saved = valid_map;
        }
        info!(
            path = %path.display(),
            applied,
            "loaded persisted camera orientations"
        );
    }

    /// Updates saved camera orientations and atomically persists them to `camera_orientations_path`
    /// if configured (graceful no-op if path is unset).
    pub fn persist_camera_orientation(&self, name: &str, deg: u16) {
        let snapshot = {
            let mut saved = self
                .saved_orientations
                .lock()
                .expect("saved_orientations lock");
            for (cam_name, cam_deg) in self.cameras.orientations() {
                saved.entry(cam_name).or_insert(cam_deg);
            }
            saved.insert(name.to_string(), deg);
            saved.clone()
        };

        let Some(path) = self
            .camera_orientations_path
            .read()
            .ok()
            .and_then(|g| g.clone())
        else {
            return;
        };

        if let Err(err) = write_orientations_atomic(&path, &snapshot) {
            warn!(
                path = %path.display(),
                camera = %name,
                rotation_deg = deg,
                error = %err,
                "failed to persist camera orientations JSON"
            );
        } else {
            info!(
                path = %path.display(),
                camera = %name,
                rotation_deg = deg,
                "persisted camera orientations"
            );
        }
    }

    /// Hooks a `watch` notification channel onto `SafetySupervisor` so any E-STOP latch or clear
    /// wakes all `WS /ws/telemetry` streams instantaneously (zero polling lag).
    pub fn wire_estop_notifier(
        safety: &Arc<SafetySupervisor>,
    ) -> (watch::Sender<u64>, watch::Receiver<u64>) {
        let (tx, rx) = watch::channel(0u64);
        let tx_cb = tx.clone();
        safety.set_state_change_callback(Arc::new(move || {
            tx_cb.send_modify(|rev| *rev = rev.wrapping_add(1));
        }));
        (tx, rx)
    }

    /// Constructs a full deterministic mock robot harness (500 Hz mock PCB, 2x mock cameras,
    /// 6x SO-101 arm + 8x Amazing Hand mock servos, 2-DOF mock PWM camera arm, 12 Hz arm telemetry
    /// poller, mock rover, live `< 1 ms` safety supervisor, background system monitor, and shared LLM agent controller).
    pub fn new_mock(clear_token: impl Into<String>) -> std::io::Result<Arc<Self>> {
        Self::new_mock_with_cam_arm(clear_token, CamArmConfig::default())
    }

    /// Constructs a full deterministic mock robot harness with custom 2-DOF camera arm config.
    pub fn new_mock_with_cam_arm(
        clear_token: impl Into<String>,
        cam_arm_cfg: CamArmConfig,
    ) -> std::io::Result<Arc<Self>> {
        let pcb_hub = Arc::new(PcbTelemetryHub::new());
        let arm_bus = MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048);
        let hand_bus = MockServoBus::new(
            ServoSeries::Scs0009,
            &[11, 12, 13, 14, 15, 16, 17, 18],
            512,
        );
        let rover = MockRoverSink::new();
        let actuator = RobotActuator::new(arm_bus, hand_bus, rover);
        let cam_arm = CamArmController::new_mock(cam_arm_cfg);

        // Prime arm joint telemetry synchronously so `arm_connected` & `arm_joints` are live at t=0,
        // then start the ~12 Hz non-blocking background telemetry poller.
        let _ = actuator.poll_telemetry();
        let arm_poller = actuator.start_telemetry_poller(DEFAULT_ARM_POLL_HZ)?;

        let safety_cfg = SafetyConfig {
            clear_confirm_token: clear_token.into(),
            ..Default::default()
        };
        let estop_sink =
            actuator.estop_sink_with_extra(Arc::clone(&cam_arm) as Arc<dyn EmergencyStopSink>);
        let safety = SafetySupervisor::new(safety_cfg, estop_sink);
        let (estop_event_tx, estop_event_rx) = Self::wire_estop_notifier(&safety);

        // Direct synchronous zero-hop hook from PCB RX thread -> SafetySupervisor!
        let safety_cb = Arc::clone(&safety);
        pcb_hub.add_callback(Arc::new(move |sample| {
            let _ = safety_cb.on_pcb_telemetry(sample);
        }));

        let mock_pcb = Arc::new(MockPcbSource::new(Arc::clone(&pcb_hub)));
        // Push initial calm samples synchronously so baseline & freshness are ready at t=0.
        for _ in 0..3 {
            mock_pcb.step_once();
        }
        mock_pcb.start(MockPcbConfig { rate_hz: 500 })?;

        let watchdog = safety.start_watchdog()?;
        let sys_monitor = SystemMonitor::spawn(Duration::from_secs(2))?;

        let cameras = CameraRegistry::new();
        let mut mock_cams = Vec::new();
        for name in ["cam0", "cam1"] {
            let slot = LatestFrameSlot::new(name, "mock-mjpeg", 640, 480);
            cameras.register(Arc::clone(&slot));
            let mut cam = MockCamera::new(MockCameraConfig::new(name), slot);
            cam.start()?;
            mock_cams.push(cam);
        }

        // Seed fresh corridor tags for mock rover testing
        let now = monotonic_us();
        safety.record_corridor_tag(true, now);
        safety.record_corridor_tag(false, now);
        actuator.update_corridor_tag(true, 1200, now);
        actuator.update_corridor_tag(false, 1400, now);

        Ok(Arc::new(Self {
            mode: "mock".to_string(),
            started_us: monotonic_us(),
            recorder: Recorder::new(
                std::env::var_os("PICKER_RECORDINGS_DIR")
                    .map(PathBuf::from)
                    .unwrap_or_else(|| std::env::temp_dir().join("picker-recordings-mock")),
                Arc::clone(&pcb_hub),
            ),
            pcb_hub,
            mock_pcb: Some(mock_pcb),
            safety,
            actuator,
            cam_arm,
            cameras,
            agent: AgentController::new_default(),
            action_count: AtomicU64::new(0),
            blocked_actions_count: AtomicU64::new(0),
            estop_event_tx,
            estop_event_rx,
            camera_orientations_path: RwLock::new(None),
            saved_orientations: Mutex::new(BTreeMap::new()),
            handles: RuntimeHandles {
                watchdog: Some(watchdog),
                pcb_reader: None,
                arm_poller: Some(Mutex::new(arm_poller)),
                sys_monitor: Some(Mutex::new(sys_monitor)),
                v4l2_cameras: Mutex::new(Vec::new()),
                esp32_cameras: Mutex::new(Vec::new()),
                ov2640_cameras: Mutex::new(Vec::new()),
                ov7670_cameras: Mutex::new(Vec::new()),
                mock_cameras: Mutex::new(mock_cams),
            },
        }))
    }

    /// Subscribes to instant E-STOP latch/clear change notifications for `/ws/telemetry`.
    pub fn subscribe_estop_events(&self) -> watch::Receiver<u64> {
        self.estop_event_rx.clone()
    }

    /// Reads the latest cached system monitor snapshot without blocking on `/proc` or `vcgencmd`.
    pub fn system_snapshot(&self) -> SystemSnapshot {
        self.handles
            .sys_monitor
            .as_ref()
            .and_then(|mx| mx.lock().ok().map(|m| m.snapshot()))
            .unwrap_or_default()
    }

    /// Builds the unified non-blocking Mission Control + REST telemetry snapshot (`GET /state`
    /// and `WS /ws/telemetry` share this exact builder with zero duplication).
    pub fn telemetry_snapshot(&self) -> StateResponse {
        let now = monotonic_us();
        let safety = self.safety.snapshot();
        let blocked_actions = self.blocked_actions_count.load(Ordering::Relaxed);
        let estop = EstopTelemetry {
            latched: safety.estop_latched,
            reason: safety.last_crash.map(|c| c.reason),
            latency_us: safety.last_crash.map(|c| c.latency_us),
            crash_count: safety.crash_count,
            blocked_llm_actions: blocked_actions,
            motion_active: safety.motion_active,
            pcb_age_us: (safety.pcb_age_us != u64::MAX).then_some(safety.pcb_age_us),
            last_crash: safety.last_crash,
        };

        StateResponse {
            mode: self.mode.clone(),
            host_us: now,
            uptime_us: now.saturating_sub(self.started_us),
            pcb_online: self.pcb_hub.is_online(),
            pcb_rx_samples: self.pcb_hub.rx_samples(),
            pcb_bad_crc: self.pcb_hub.bad_crc_count(),
            pcb: self.pcb_hub.latest(),
            pcb_status_json: self.pcb_hub.last_status(),
            arm_hand: self.actuator.latest_arm_state(),
            cam_arm: self.cam_arm.status(),
            safety,
            estop,
            cameras: self.cameras.list_stats(),
            sys: self.system_snapshot(),
            agent: self.agent.status(),
            action_count: self.action_count.load(Ordering::Relaxed),
            recording: self.recorder.active(),
        }
    }

    /// Single authoritative safety-gated action dispatcher shared by `POST /action`,
    /// `/cam-arm/*`, and `AgentController` / `run_agent_step`.
    pub fn dispatch_action(
        &self,
        action: &RobotAction,
    ) -> Result<LocalActionDispatch, LocalActionError> {
        // 1. Unoverridable safety gate + strict mechanical clamping checked BEFORE any execution!
        let sanitized = match self.safety.authorize_and_clamp_action(action) {
            Ok(a) => a,
            Err(err) => {
                if matches!(err, SafetyError::EstopLatched(_)) {
                    self.blocked_actions_count.fetch_add(1, Ordering::Relaxed);
                }
                return Err(LocalActionError::Safety(err));
            }
        };

        // 2. Fast-path dispatch for the independent 2-DOF Raspberry Pi hardware PWM camera boom.
        match sanitized {
            RobotAction::MoveCamArm {
                pan_deg,
                pitch_deg,
                speed_deg_s,
            } => {
                if self.safety.is_latched() {
                    self.blocked_actions_count.fetch_add(1, Ordering::Relaxed);
                    let ev = self.safety.last_crash().unwrap_or(CrashEvent {
                        reason: CrashReason::ManualOperator,
                        trigger_us: 0,
                        stop_dispatched_us: 0,
                        latency_us: 0,
                    });
                    return Err(LocalActionError::Safety(SafetyError::EstopLatched(ev)));
                }
                let cam_arm = self
                    .cam_arm
                    .move_to(pan_deg, pitch_deg, speed_deg_s)
                    .map_err(|err| match err {
                        PwmCamArmError::Unavailable(detail) => {
                            LocalActionError::CamArmUnavailable(detail)
                        }
                        other => LocalActionError::Actuator(other.to_string()),
                    })?;
                let count = self.action_count.fetch_add(1, Ordering::Relaxed) + 1;
                return Ok(LocalActionDispatch {
                    dispatched_us: monotonic_us(),
                    action_count: count,
                    arm_hand: self.actuator.latest_arm_state(),
                    cam_arm,
                });
            }
            RobotAction::RelaxCamArm => {
                let cam_arm = self.cam_arm.relax();
                let count = self.action_count.fetch_add(1, Ordering::Relaxed) + 1;
                return Ok(LocalActionDispatch {
                    dispatched_us: monotonic_us(),
                    action_count: count,
                    arm_hand: self.actuator.latest_arm_state(),
                    cam_arm,
                });
            }
            _ => {}
        }

        // 3. Update motion watchdog state before executing SO-101 arm / hand / rover physical motion.
        match sanitized {
            RobotAction::MoveArm { .. }
            | RobotAction::MoveArmDelta { .. }
            | RobotAction::GoPreset { .. }
            | RobotAction::SetHand { .. } => {
                self.safety.set_motion_active(true);
            }
            RobotAction::MoveArmTicks { ticks, .. } => {
                if ticks.iter().any(Option::is_some) {
                    self.safety.set_motion_active(true);
                }
            }
            RobotAction::SetArmTorque { enabled } => {
                if !enabled {
                    self.safety.set_motion_active(false);
                }
            }
            RobotAction::SetRover { throttle_us, .. } => {
                let moving = throttle_us != ROVER_NEUTRAL_US;
                self.safety
                    .set_rover_motion(moving, throttle_us > ROVER_NEUTRAL_US);
            }
            RobotAction::Stop => {
                self.safety.set_motion_active(false);
                self.safety.set_rover_motion(false, true);
            }
            RobotAction::Wait { .. }
            | RobotAction::MoveCamArm { .. }
            | RobotAction::RelaxCamArm => {}
        }

        // 4. Double-check latch right before hardware write to close any concurrent race window.
        if self.safety.is_latched() {
            self.blocked_actions_count.fetch_add(1, Ordering::Relaxed);
            let ev = self.safety.last_crash().unwrap_or(CrashEvent {
                reason: CrashReason::ManualOperator,
                trigger_us: 0,
                stop_dispatched_us: 0,
                latency_us: 0,
            });
            return Err(LocalActionError::Safety(SafetyError::EstopLatched(ev)));
        }

        // 5. Execute authorized action on arm/hand/rover actuator.
        let arm_hand = self
            .actuator
            .execute_authorized(&sanitized)
            .map_err(|e| LocalActionError::Actuator(e.to_string()))?;
        let count = self.action_count.fetch_add(1, Ordering::Relaxed) + 1;

        Ok(LocalActionDispatch {
            dispatched_us: monotonic_us(),
            action_count: count,
            arm_hand,
            cam_arm: self.cam_arm.status(),
        })
    }

    /// Clears hardware/mock PCB crash latches after human E-STOP clear succeeds.
    pub fn clear_pcb_latch(&self) {
        if let Some(mock) = &self.mock_pcb {
            mock.inject_crash(CrashKind::ClearFaults);
        }
        if let Some(reader_mx) = &self.handles.pcb_reader {
            if let Ok(reader) = reader_mx.lock() {
                let _ = reader.send_command("CLEAR\n");
            }
        }
    }
}

fn write_orientations_atomic(path: &Path, map: &BTreeMap<String, u16>) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)?;
        }
    }
    let json = serde_json::to_string_pretty(map)
        .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("camera_orientations.json");
    let tmp_name = format!(".{file_name}.tmp.{}", std::process::id());
    let tmp_path = path.with_file_name(tmp_name);
    {
        use std::io::Write;
        let mut f = std::fs::File::create(&tmp_path)?;
        f.write_all(json.as_bytes())?;
        f.write_all(b"\n")?;
        let _ = f.sync_all();
    }
    std::fs::rename(&tmp_path, path)?;
    Ok(())
}
