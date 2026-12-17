//! `picker-server` CLI binary: runs the ultra-low-latency Rust robot harness server,
//! embedded Mission Control Web UI (`/`), zero-copy binary camera WebSockets, and
//! OpenAI-compatible closed-loop controller (locally on Pi or remotely over Tailscale).

use std::collections::BTreeMap;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::atomic::AtomicU64;
use std::sync::{Arc, Mutex, RwLock};
use std::time::Duration;

use clap::Parser;
use picker_cam::{
    CameraRegistry, Esp32MjpegConfig, Esp32MjpegHandle, LatestFrameSlot, SerialOv2640Config,
    SerialOv2640Handle, SerialOv7670Config, SerialOv7670Handle, V4l2CameraConfig,
    V4l2CameraHandle, TRANSPORT_ESP32_HTTP, TRANSPORT_SERIAL_OV2640, TRANSPORT_SERIAL_OV7670,
    TRANSPORT_V4L2,
};
use picker_core::{monotonic_us, EmergencyStopSink};
use picker_pcb::{PcbReaderConfig, PcbReaderHandle, PcbTelemetryHub, DEFAULT_PCB_DEVICE};
use picker_safety::{SafetyConfig, SafetySupervisor, DEFAULT_CLEAR_TOKEN};
use picker_server::agent::DEFAULT_LLM_MODEL;
use picker_server::recorder::{default_recordings_dir, Recorder};
use picker_server::{
    build_router, logging, run_agent_loop, AgentConfigUpdate, AgentController, AgentLoopConfig,
    AppState, RuntimeHandles, SystemMonitor,
};
use picker_servos::{
    parse_cam_arm_pwm_spec, CamArmConfig, CamArmController, MockRoverSink, MockServoBus,
    RobotActuator, RoverControlSink, SerialServoBus, ServoBus, ServoBusConfig, ServoSeries,
    DEFAULT_ARM_POLL_HZ, DEFAULT_UPRIGHT_POSE_PATH,
};
use tracing::{info, warn, Level};

#[derive(Debug, Parser)]
#[command(
    name = "picker-server",
    about = "Ultra-low-latency safety-first Rust robot harness server, Mission Control UI & OpenAI closed-loop runner"
)]
struct Cli {
    /// HTTP bind address (ignored when running standalone --remote-pi agent mode).
    #[arg(long, default_value = "0.0.0.0:8080", env = "PICKER_LISTEN")]
    listen: SocketAddr,

    /// Run with deterministic MockPcbSource (500 Hz), MockServoBus, MockRoverSink, and MockCameras.
    #[arg(long, alias = "mock-hardware", default_value_t = false)]
    mock: bool,

    /// STM32G431 Rev-B2 hand PCB serial port path (VID:PID-safe /dev/ttyACM* fallback enabled).
    #[arg(long, default_value = DEFAULT_PCB_DEVICE, env = "PICKER_PCB_PORT")]
    pcb_port: PathBuf,

    /// STM32G431 serial baud rate (`115200` or `921600`).
    #[arg(long, default_value_t = 921_600)]
    pcb_baud: u32,

    /// Explicitly permit SO-101 arm motion before the STM32 hand PCB is connected (benchtest only).
    #[arg(long, default_value_t = false, env = "PICKER_ALLOW_NO_PCB")]
    allow_no_pcb: bool,

    /// Feetech STS3215 SO-101 arm serial bus path (omit to use offline mock arm bus).
    #[arg(long, env = "PICKER_ARM_PORT")]
    arm_port: Option<PathBuf>,

    /// Path to calibrated SO-101 upright pose JSON used by `go_preset("upright")`.
    #[arg(long, default_value = DEFAULT_UPRIGHT_POSE_PATH, env = "PICKER_UPRIGHT_POSE_PATH")]
    upright_pose_path: PathBuf,

    /// Feetech SCS0009 Amazing Hand serial bus path (omit to use mock hand bus).
    #[arg(long, env = "PICKER_HAND_PORT")]
    hand_port: Option<PathBuf>,

    /// Feetech half-duplex bus baud rate (default 1 Mbps).
    #[arg(long, default_value_t = 1_000_000)]
    servo_baud: u32,

    /// V4L2 MJPEG/JPEG camera specs (`webcam=/dev/picker-webcam:640x480@30`), repeatable.
    #[arg(long = "v4l2-cam", env = "PICKER_V4L2_CAM", value_delimiter = ',')]
    v4l2_cams: Vec<String>,

    /// ESP32-CAM HTTP MJPEG specs (`front=http://cam-front.local:81/stream`), repeatable.
    #[arg(long = "esp32-cam", env = "PICKER_ESP32_CAM", value_delimiter = ',')]
    esp32_cams: Vec<String>,

    /// Wired UART AI-Thinker ESP32-CAM OV2640 specs (`ov2640=/dev/ttyAMA0[:2000000]`), repeatable.
    #[arg(long = "ov2640-cam", env = "PICKER_OV2640_CAM", value_delimiter = ',')]
    ov2640_cams: Vec<String>,

    /// Wired USB-Serial ESP32 DevKit OV7670 specs (`ov7670=/dev/ttyUSB0[:921600]`), repeatable.
    #[arg(long = "ov7670-cam", env = "PICKER_OV7670_CAM", value_delimiter = ',')]
    ov7670_cams: Vec<String>,

    /// Optional JSON file persisting per-camera 90° CW rotations (`{"ov7670":90,"webcam":0}`).
    #[arg(long, env = "PICKER_CAMERA_ORIENTATIONS_PATH")]
    camera_orientations_path: Option<PathBuf>,

    /// Corridor rover ESP32 UDP target (`ip:port`) for 50 Hz ESC/steering heartbeats.
    #[arg(long)]
    rover_udp: Option<SocketAddr>,

    /// Raspberry Pi Hardware PWM 2-DOF camera arm spec (`pwmchip0:0,1`, `mock`, or `off`).
    #[arg(long, env = "PICKER_CAM_ARM_PWM")]
    cam_arm_pwm: Option<String>,

    /// Invert 2-DOF camera arm pan servo mounting polarity (`GPIO12` / `pwm0`).
    #[arg(long, default_value_t = false, env = "PICKER_CAM_ARM_INVERT_PAN")]
    cam_arm_invert_pan: bool,

    /// Invert 2-DOF camera arm pitch servo mounting polarity (`GPIO13` / `pwm1`).
    #[arg(long, default_value_t = false, env = "PICKER_CAM_ARM_INVERT_PITCH")]
    cam_arm_invert_pitch: bool,

    /// Human confirmation token required by `POST /estop/clear`.
    #[arg(long, default_value = DEFAULT_CLEAR_TOKEN, env = "PICKER_ESTOP_CLEAR_TOKEN")]
    estop_clear_token: String,

    /// Optional OpenAI-compatible LLM endpoint (e.g. `http://127.0.0.1:8787/v1`).
    #[arg(long, env = "PICKER_LLM_ENDPOINT")]
    llm_endpoint: Option<String>,

    /// Model name passed to OpenAI `/v1/chat/completions`.
    #[arg(long, default_value = DEFAULT_LLM_MODEL, env = "PICKER_LLM_MODEL")]
    llm_model: String,

    /// Optional Bearer API key for the OpenAI endpoint.
    #[arg(long, env = "PICKER_LLM_API_KEY")]
    llm_api_key: Option<String>,

    /// Closed-loop LLM control frequency in Hz.
    #[arg(long, default_value_t = 2.0)]
    loop_hz: f32,

    /// Remote Pi `picker-server` URL (e.g. `http://picker-pi:8080`) for laptop-side agent mode!
    #[arg(long, env = "PICKER_REMOTE_PI")]
    remote_pi: Option<String>,

    /// Optional step limit for the OpenAI closed-loop runner.
    #[arg(long)]
    max_steps: Option<u64>,

    /// Directory for sensor recordings (one sub-folder per Europe/Zurich day).
    /// Defaults to `~/picker-recordings` (hardware) or a temp dir (`--mock`).
    #[arg(long, env = "PICKER_RECORDINGS_DIR")]
    recordings_dir: Option<PathBuf>,

    /// Enable debug logging.
    #[arg(long, default_value_t = false)]
    verbose: bool,
}

fn parse_v4l2_spec(spec: &str) -> Option<V4l2CameraConfig> {
    let (name_raw, rest) = spec.split_once('=')?;
    let name = name_raw.trim();
    if name.is_empty() {
        return None;
    }
    let mut parts = rest.split(':');
    let dev = parts.next()?.trim();
    if dev.is_empty() {
        return None;
    }
    let mut cfg = V4l2CameraConfig::new(name, dev);
    if let Some(mode) = parts.next().map(str::trim).filter(|m| !m.is_empty()) {
        let (res, fps_opt) = match mode.split_once('@') {
            Some((r, f)) => (r.trim(), f.trim().parse::<u32>().ok()),
            None => (mode, None),
        };
        if let Some((w, h)) = res.split_once('x') {
            if let (Ok(w), Ok(h)) = (w.trim().parse(), h.trim().parse()) {
                cfg.width = w;
                cfg.height = h;
            }
        }
        if let Some(fps) = fps_opt {
            cfg.fps = fps;
        }
    }
    Some(cfg)
}

fn parse_ov2640_spec(spec: &str) -> Option<SerialOv2640Config> {
    let (name_raw, rest) = spec.split_once('=')?;
    let name = name_raw.trim();
    if name.is_empty() {
        return None;
    }
    let (dev_raw, baud_opt) = match rest.rsplit_once(':') {
        Some((dev, baud_str)) if !baud_str.is_empty() && baud_str.chars().all(|c| c.is_ascii_digit()) => {
            (dev.trim(), Some(baud_str.parse::<u32>().ok()?))
        }
        _ => (rest.trim(), None),
    };
    if dev_raw.is_empty() {
        return None;
    }
    let mut cfg = SerialOv2640Config::new(name, dev_raw);
    if let Some(baud) = baud_opt {
        cfg.target_baud = baud;
    }
    Some(cfg)
}

fn parse_ov7670_spec(spec: &str) -> Option<SerialOv7670Config> {
    let (name_raw, rest) = spec.split_once('=')?;
    let name = name_raw.trim();
    if name.is_empty() {
        return None;
    }
    let (dev_raw, baud_opt) = match rest.rsplit_once(':') {
        Some((dev, baud_str)) if !baud_str.is_empty() && baud_str.chars().all(|c| c.is_ascii_digit()) => {
            (dev.trim(), Some(baud_str.parse::<u32>().ok()?))
        }
        _ => (rest.trim(), None),
    };
    if dev_raw.is_empty() {
        return None;
    }
    let mut cfg = SerialOv7670Config::new(name, dev_raw);
    if let Some(baud) = baud_opt {
        cfg.baud = baud;
    }
    Some(cfg)
}

fn build_hardware_state(cli: &Cli) -> Result<Arc<AppState>, Box<dyn std::error::Error>> {
    let pcb_hub = Arc::new(PcbTelemetryHub::new());

    // Open SO-101 arm serial bus if configured; on startup failure (e.g. unplugged), log a
    // clear warning and fall back cleanly to an offline MockServoBus so Mission Control launches.
    let (arm_bus, arm_hw_opened): (Arc<dyn ServoBus>, bool) = match &cli.arm_port {
        Some(path) => {
            let mut cfg = ServoBusConfig::so101(path);
            cfg.baud_rate = cli.servo_baud;
            match SerialServoBus::open(cfg) {
                Ok(bus) => {
                    info!(
                        path = %path.display(),
                        baud = cli.servo_baud,
                        "opened SO-101 STS3215 arm serial bus"
                    );
                    (Arc::new(bus), true)
                }
                Err(err) => {
                    warn!(
                        path = %path.display(),
                        error = %err,
                        "failed to open SO-101 arm serial bus; falling back to offline MockServoBus so Mission Control still launches"
                    );
                    (
                        MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048),
                        false,
                    )
                }
            }
        }
        None => (
            MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048),
            false,
        ),
    };

    let hand_bus: Arc<dyn ServoBus> = match &cli.hand_port {
        Some(path) => {
            let mut cfg = ServoBusConfig::amazing_hand(path);
            cfg.baud_rate = cli.servo_baud;
            match SerialServoBus::open(cfg) {
                Ok(bus) => {
                    info!(
                        path = %path.display(),
                        baud = cli.servo_baud,
                        "opened Amazing Hand SCS0009 serial bus"
                    );
                    Arc::new(bus)
                }
                Err(err) => {
                    warn!(
                        path = %path.display(),
                        error = %err,
                        "failed to open Amazing Hand serial bus; falling back to MockServoBus"
                    );
                    MockServoBus::new(
                        ServoSeries::Scs0009,
                        &[11, 12, 13, 14, 15, 16, 17, 18],
                        512,
                    )
                }
            }
        }
        None => MockServoBus::new(
            ServoSeries::Scs0009,
            &[11, 12, 13, 14, 15, 16, 17, 18],
            512,
        ),
    };

    let rover: Arc<dyn RoverControlSink> = match cli.rover_udp {
        Some(addr) => picker_servos::actuator::UdpRoverSink::new(addr)?,
        None => MockRoverSink::new(),
    };

    let actuator = RobotActuator::new(arm_bus, hand_bus, rover);
    actuator.set_upright_pose_path(&cli.upright_pose_path);

    let cam_arm_cfg =
        CamArmConfig::with_inversions(cli.cam_arm_invert_pan, cli.cam_arm_invert_pitch);
    let cam_arm = match cli.cam_arm_pwm.as_deref() {
        Some(spec_str) if !spec_str.trim().is_empty() => match parse_cam_arm_pwm_spec(spec_str) {
            Ok(spec) => match CamArmController::from_spec(&spec, cam_arm_cfg) {
                Ok(ctrl) => {
                    let st = ctrl.status();
                    info!(
                        backend = %st.backend,
                        connected = st.connected,
                        invert_pan = cli.cam_arm_invert_pan,
                        invert_pitch = cli.cam_arm_invert_pitch,
                        "initialized 2-DOF camera arm PWM controller"
                    );
                    ctrl
                }
                Err(err) => {
                    warn!(
                        spec = %spec_str,
                        error = %err,
                        "failed to open 2-DOF camera arm PWM backend; continuing with camera arm disabled"
                    );
                    CamArmController::new_disabled(format!("unavailable:{spec_str}"), cam_arm_cfg)
                }
            },
            Err(err) => {
                warn!(
                    spec = %spec_str,
                    error = %err,
                    "invalid --cam-arm-pwm spec; continuing with camera arm disabled"
                );
                CamArmController::new_disabled("invalid-spec", cam_arm_cfg)
            }
        },
        _ => CamArmController::new_disabled("disabled", cam_arm_cfg),
    };

    let arm_poller = if arm_hw_opened {
        info!(
            poll_hz = DEFAULT_ARM_POLL_HZ,
            upright_pose = %cli.upright_pose_path.display(),
            "starting non-blocking SO-101 arm telemetry poller"
        );
        Some(Mutex::new(
            actuator.start_telemetry_poller(DEFAULT_ARM_POLL_HZ)?,
        ))
    } else {
        None
    };

    let safety_cfg = SafetyConfig {
        clear_confirm_token: cli.estop_clear_token.clone(),
        require_pcb_fresh: !cli.allow_no_pcb,
        ..Default::default()
    };
    if cli.allow_no_pcb {
        warn!("--allow-no-pcb set: arm motion permitted without hand PCB telemetry (E-STOP, bounds & overcurrent guards remain active)");
    }
    let estop_sink =
        actuator.estop_sink_with_extra(Arc::clone(&cam_arm) as Arc<dyn EmergencyStopSink>);
    let safety = SafetySupervisor::new(safety_cfg, estop_sink);
    let (estop_event_tx, estop_event_rx) = AppState::wire_estop_notifier(&safety);

    let safety_cb = Arc::clone(&safety);
    pcb_hub.add_callback(Arc::new(move |sample| {
        let _ = safety_cb.on_pcb_telemetry(sample);
    }));

    // Uses VID:PID-safe `resolve_device_path` so `/dev/ttyACM0` (Feetech CH343) is NEVER stolen!
    let pcb_reader = PcbReaderHandle::spawn(
        PcbReaderConfig {
            device_path: cli.pcb_port.clone(),
            fallback_tty_acm: true,
            baud_rate: cli.pcb_baud,
            stream_rate_hz: 500,
            reconnect_delay: Duration::from_millis(250),
            status_poll_interval: Duration::from_secs(1),
        },
        Arc::clone(&pcb_hub),
    )?;
    let watchdog = safety.start_watchdog()?;
    let sys_monitor = SystemMonitor::spawn(Duration::from_secs(2))?;

    let cameras = CameraRegistry::new();
    let mut v4l2_handles = Vec::new();
    for spec in &cli.v4l2_cams {
        if spec.trim().is_empty() {
            continue;
        }
        if let Some(cfg) = parse_v4l2_spec(spec) {
            info!(
                name = %cfg.name,
                path = %cfg.device_path.display(),
                width = cfg.width,
                height = cfg.height,
                fps = cfg.fps,
                "spawning V4L2 MJPEG/JPEG camera driver"
            );
            let slot = LatestFrameSlot::with_transport(
                cfg.name.clone(),
                cfg.device_path.display().to_string(),
                TRANSPORT_V4L2,
                cfg.width,
                cfg.height,
            );
            cameras.register(Arc::clone(&slot));
            v4l2_handles.push(V4l2CameraHandle::spawn(cfg, slot)?);
        } else {
            warn!(spec = %spec, "ignoring invalid --v4l2-cam spec (expected name=/dev/picker-webcam:640x480@30)");
        }
    }

    let mut esp32_handles = Vec::new();
    for spec in &cli.esp32_cams {
        if spec.trim().is_empty() {
            continue;
        }
        if let Some((name, url)) = spec.split_once('=') {
            let name = name.trim();
            let url = url.trim();
            if name.is_empty() || url.is_empty() {
                warn!(spec = %spec, "ignoring invalid --esp32-cam spec (expected name=http://host/stream)");
                continue;
            }
            let cfg = Esp32MjpegConfig::new(name, url);
            let slot = LatestFrameSlot::with_transport(
                name,
                url,
                TRANSPORT_ESP32_HTTP,
                cfg.width,
                cfg.height,
            );
            cameras.register(Arc::clone(&slot));
            esp32_handles.push(Esp32MjpegHandle::spawn(cfg, slot));
        } else {
            warn!(spec = %spec, "ignoring invalid --esp32-cam spec (expected name=http://host/stream)");
        }
    }

    let mut ov2640_handles = Vec::new();
    for spec in &cli.ov2640_cams {
        if spec.trim().is_empty() {
            continue;
        }
        if let Some(cfg) = parse_ov2640_spec(spec) {
            info!(
                name = %cfg.name,
                path = %cfg.device_path.display(),
                target_baud = cfg.target_baud,
                "spawning wired UART ESP32-CAM OV2640 driver"
            );
            let slot = LatestFrameSlot::with_transport(
                cfg.name.clone(),
                cfg.device_path.display().to_string(),
                TRANSPORT_SERIAL_OV2640,
                640,
                480,
            );
            cameras.register(Arc::clone(&slot));
            ov2640_handles.push(SerialOv2640Handle::spawn(cfg, slot)?);
        } else {
            warn!(spec = %spec, "ignoring invalid --ov2640-cam spec (expected name=/dev/ttyAMA0[:2000000])");
        }
    }

    let mut ov7670_handles = Vec::new();
    for spec in &cli.ov7670_cams {
        if spec.trim().is_empty() {
            continue;
        }
        if let Some(cfg) = parse_ov7670_spec(spec) {
            info!(
                name = %cfg.name,
                path = %cfg.device_path.display(),
                baud = cfg.baud,
                "spawning wired USB-Serial ESP32 OV7670 driver"
            );
            let slot = LatestFrameSlot::with_transport(
                cfg.name.clone(),
                cfg.device_path.display().to_string(),
                TRANSPORT_SERIAL_OV7670,
                320,
                240,
            );
            cameras.register(Arc::clone(&slot));
            ov7670_handles.push(SerialOv7670Handle::spawn(cfg, slot)?);
        } else {
            warn!(spec = %spec, "ignoring invalid --ov7670-cam spec (expected name=/dev/ttyUSB0[:921600])");
        }
    }

    let state = Arc::new(AppState {
        mode: "hardware".to_string(),
        started_us: monotonic_us(),
        recorder: Recorder::new(
            cli.recordings_dir
                .clone()
                .unwrap_or_else(default_recordings_dir),
            Arc::clone(&pcb_hub),
        ),
        pcb_hub,
        mock_pcb: None,
        safety,
        actuator,
        cam_arm,
        cameras,
        agent: AgentController::new_default(),
        action_count: AtomicU64::new(0),
        blocked_actions_count: AtomicU64::new(0),
        estop_event_tx,
        estop_event_rx,
        camera_orientations_path: RwLock::new(cli.camera_orientations_path.clone()),
        saved_orientations: Mutex::new(BTreeMap::new()),
        handles: RuntimeHandles {
            watchdog: Some(watchdog),
            pcb_reader: Some(Mutex::new(pcb_reader)),
            arm_poller,
            sys_monitor: Some(Mutex::new(sys_monitor)),
            v4l2_cameras: Mutex::new(v4l2_handles),
            esp32_cameras: Mutex::new(esp32_handles),
            ov2640_cameras: Mutex::new(ov2640_handles),
            ov7670_cameras: Mutex::new(ov7670_handles),
            mock_cameras: Mutex::new(Vec::new()),
        },
    });
    state.load_camera_orientations();
    Ok(state)
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let cli = Cli::parse();
    logging::CompactStderrSubscriber::init(if cli.verbose {
        Level::DEBUG
    } else {
        Level::INFO
    });

    // Standalone laptop remote-Pi client mode: talks to remote picker-server over Tailscale!
    if let (Some(remote_pi), Some(llm_endpoint)) = (&cli.remote_pi, &cli.llm_endpoint) {
        info!(
            remote_pi = %remote_pi,
            llm_endpoint = %llm_endpoint,
            model = %cli.llm_model,
            loop_hz = cli.loop_hz,
            "starting remote-Pi OpenAI closed-loop agent runner"
        );
        let mut cfg = AgentLoopConfig::new(llm_endpoint, &cli.llm_model);
        cfg.llm_api_key = cli.llm_api_key.clone();
        cfg.loop_hz = cli.loop_hz;
        cfg.remote_pi = Some(remote_pi.clone());
        cfg.max_steps = cli.max_steps;
        run_agent_loop(cfg, None).await?;
        return Ok(());
    }

    let state = if cli.mock {
        let cam_arm_cfg =
            CamArmConfig::with_inversions(cli.cam_arm_invert_pan, cli.cam_arm_invert_pitch);
        let mock_state = AppState::new_mock_with_cam_arm(&cli.estop_clear_token, cam_arm_cfg)?;
        mock_state
            .actuator
            .set_upright_pose_path(&cli.upright_pose_path);
        mock_state.set_camera_orientations_path(cli.camera_orientations_path.clone());
        if let Some(dir) = &cli.recordings_dir {
            mock_state.recorder.set_dir(dir.clone());
        }
        mock_state
    } else {
        build_hardware_state(&cli)?
    };

    // Sync CLI LLM defaults into the shared Mission Control AgentController; if `--llm-endpoint`
    // was explicitly supplied on CLI, start the shared background closed-loop agent immediately.
    state.agent.set_initial_config(
        cli.llm_endpoint.clone(),
        cli.llm_model.clone(),
        cli.llm_api_key.clone(),
        cli.loop_hz,
        cli.max_steps,
    );
    if cli.llm_endpoint.is_some() {
        state.agent.configure(
            &state,
            AgentConfigUpdate {
                running: Some(true),
                ..Default::default()
            },
        )?;
    }

    let router = build_router(Arc::clone(&state));
    let listener = tokio::net::TcpListener::bind(cli.listen).await?;
    info!(
        addr = %cli.listen,
        mode = %state.mode,
        cameras = state.cameras.len(),
        recordings = %state.recorder.dir().display(),
        "picker-server + Mission Control UI listening"
    );
    tokio::select! {
        res = axum::serve(listener, router) => {
            res?;
        }
        _ = shutdown_signal() => {
            info!("received shutdown signal; relaxing camera arm PWM and halting camera streams cleanly");
        }
    }
    state.cam_arm.relax();
    state.shutdown_cameras();
    state.recorder.shutdown();
    drop(state);
    Ok(())
}

async fn shutdown_signal() {
    let ctrl_c = async {
        let _ = tokio::signal::ctrl_c().await;
    };
    #[cfg(unix)]
    let terminate = async {
        if let Ok(mut sig) =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
        {
            sig.recv().await;
        } else {
            std::future::pending::<()>().await;
        }
    };
    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();

    tokio::select! {
        _ = ctrl_c => {}
        _ = terminate => {}
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use picker_cam::{OV2640_FAST_BAUD, OV7670_DEFAULT_BAUD};

    #[test]
    fn parses_ov2640_and_ov7670_cli_specs() {
        let ov2640_default = parse_ov2640_spec("ov2640=/dev/ttyAMA0").unwrap();
        assert_eq!(ov2640_default.name, "ov2640");
        assert_eq!(ov2640_default.device_path, PathBuf::from("/dev/ttyAMA0"));
        assert_eq!(ov2640_default.target_baud, OV2640_FAST_BAUD);

        let ov2640_custom = parse_ov2640_spec("wrist=/dev/ttyAMA0:1500000").unwrap();
        assert_eq!(ov2640_custom.name, "wrist");
        assert_eq!(ov2640_custom.target_baud, 1_500_000);

        let ov7670_default = parse_ov7670_spec("ov7670=/dev/ttyUSB0").unwrap();
        assert_eq!(ov7670_default.name, "ov7670");
        assert_eq!(ov7670_default.device_path, PathBuf::from("/dev/ttyUSB0"));
        assert_eq!(ov7670_default.baud, OV7670_DEFAULT_BAUD);

        let ov7670_custom = parse_ov7670_spec("side=/dev/ttyUSB1:460800").unwrap();
        assert_eq!(ov7670_custom.name, "side");
        assert_eq!(ov7670_custom.device_path, PathBuf::from("/dev/ttyUSB1"));
        assert_eq!(ov7670_custom.baud, 460_800);

        assert!(parse_ov2640_spec("missing_equals").is_none());
        assert!(parse_ov7670_spec("=/dev/ttyUSB0").is_none());
    }

    #[test]
    fn parses_v4l2_specs_and_comma_delimited_cli_flags() {
        let def = parse_v4l2_spec("webcam=/dev/picker-webcam").unwrap();
        assert_eq!(def.name, "webcam");
        assert_eq!(def.device_path, PathBuf::from("/dev/picker-webcam"));
        assert_eq!((def.width, def.height, def.fps), (640, 480, 30));

        let custom = parse_v4l2_spec("webcam=/dev/picker-webcam:320x240@15").unwrap();
        assert_eq!(custom.name, "webcam");
        assert_eq!((custom.width, custom.height, custom.fps), (320, 240, 15));

        assert!(parse_v4l2_spec("=/dev/video0").is_none());
        assert!(parse_v4l2_spec("webcam=").is_none());
        assert!(parse_v4l2_spec("missing_equals").is_none());

        let parsed = Cli::try_parse_from([
            "picker-server",
            "--v4l2-cam",
            "webcam=/dev/picker-webcam:640x480@30,overhead=/dev/video2:320x240@15",
            "--esp32-cam",
            "front=http://cam1.local:81/stream,rear=http://cam2.local:81/stream",
            "--camera-orientations-path",
            "/tmp/orient.json",
            "--cam-arm-pwm",
            "pwmchip0:0,1",
            "--cam-arm-invert-pan",
            "--cam-arm-invert-pitch",
        ])
        .expect("cli parse");
        assert_eq!(parsed.v4l2_cams.len(), 2);
        assert_eq!(parsed.esp32_cams.len(), 2);
        assert_eq!(
            parsed.camera_orientations_path,
            Some(PathBuf::from("/tmp/orient.json"))
        );
        assert_eq!(parsed.cam_arm_pwm.as_deref(), Some("pwmchip0:0,1"));
        assert!(parsed.cam_arm_invert_pan);
        assert!(parsed.cam_arm_invert_pitch);
    }
}
