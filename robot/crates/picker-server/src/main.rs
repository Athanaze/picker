//! `picker-server` CLI binary: runs the ultra-low-latency Rust robot harness server
//! and/or OpenAI-compatible closed-loop controller (locally on Pi or remotely over Tailscale).

use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use clap::Parser;
use picker_cam::{
    CameraRegistry, Esp32MjpegConfig, Esp32MjpegHandle, LatestFrameSlot, V4l2CameraConfig,
    V4l2CameraHandle,
};
use picker_core::monotonic_us;
use picker_pcb::{PcbReaderConfig, PcbReaderHandle, PcbTelemetryHub, DEFAULT_PCB_DEVICE};
use picker_safety::{SafetyConfig, SafetySupervisor, DEFAULT_CLEAR_TOKEN};
use picker_server::{build_router, logging, run_agent_loop, AgentLoopConfig, AppState, RuntimeHandles};
use picker_servos::{
    MockRoverSink, MockServoBus, RobotActuator, RoverControlSink, SerialServoBus, ServoBus,
    ServoBusConfig, ServoSeries,
};
use tracing::{info, warn, Level};

#[derive(Debug, Parser)]
#[command(
    name = "picker-server",
    about = "Ultra-low-latency safety-first Rust robot harness server & OpenAI closed-loop runner"
)]
struct Cli {
    /// HTTP bind address (ignored when running standalone --remote-pi agent mode).
    #[arg(long, default_value = "0.0.0.0:8080", env = "PICKER_LISTEN")]
    listen: SocketAddr,

    /// Run with deterministic MockPcbSource (500 Hz), MockServoBus, MockRoverSink, and MockCameras.
    #[arg(long, alias = "mock-hardware", default_value_t = false)]
    mock: bool,

    /// STM32G431 Rev-B2 hand PCB serial port path.
    #[arg(long, default_value = DEFAULT_PCB_DEVICE, env = "PICKER_PCB_PORT")]
    pcb_port: PathBuf,

    /// STM32G431 serial baud rate (`115200` or `921600`).
    #[arg(long, default_value_t = 921_600)]
    pcb_baud: u32,

    /// Feetech STS3215 SO-101 arm serial bus path (omit to use mock arm bus).
    #[arg(long, env = "PICKER_ARM_PORT")]
    arm_port: Option<PathBuf>,

    /// Feetech SCS0009 Amazing Hand serial bus path (omit to use mock hand bus).
    #[arg(long, env = "PICKER_HAND_PORT")]
    hand_port: Option<PathBuf>,

    /// Feetech half-duplex bus baud rate (default 1 Mbps).
    #[arg(long, default_value_t = 1_000_000)]
    servo_baud: u32,

    /// V4L2 MJPEG camera specs (`name=/dev/video0:640x480@30`), repeatable.
    #[arg(long = "v4l2-cam")]
    v4l2_cams: Vec<String>,

    /// ESP32-CAM HTTP MJPEG specs (`front=http://cam-front.local:81/stream`), repeatable.
    #[arg(long = "esp32-cam")]
    esp32_cams: Vec<String>,

    /// Corridor rover ESP32 UDP target (`ip:port`) for 50 Hz ESC/steering heartbeats.
    #[arg(long)]
    rover_udp: Option<SocketAddr>,

    /// Human confirmation token required by `POST /estop/clear`.
    #[arg(long, default_value = DEFAULT_CLEAR_TOKEN, env = "PICKER_ESTOP_CLEAR_TOKEN")]
    estop_clear_token: String,

    /// Optional OpenAI-compatible LLM endpoint (e.g. `http://127.0.0.1:8787/v1`).
    #[arg(long, env = "PICKER_LLM_ENDPOINT")]
    llm_endpoint: Option<String>,

    /// Model name passed to OpenAI `/v1/chat/completions`.
    #[arg(long, default_value = "gemini-2.5-flash", env = "PICKER_LLM_MODEL")]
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

    /// Enable debug logging.
    #[arg(long, default_value_t = false)]
    verbose: bool,
}

fn parse_v4l2_spec(spec: &str) -> Option<V4l2CameraConfig> {
    let (name, rest) = spec.split_once('=')?;
    let mut parts = rest.split(':');
    let dev = parts.next()?;
    let mut cfg = V4l2CameraConfig::new(name, dev);
    if let Some(mode) = parts.next() {
        let (res, fps_opt) = match mode.split_once('@') {
            Some((r, f)) => (r, f.parse::<u32>().ok()),
            None => (mode, None),
        };
        if let Some((w, h)) = res.split_once('x') {
            if let (Ok(w), Ok(h)) = (w.parse(), h.parse()) {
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

fn build_hardware_state(cli: &Cli) -> Result<Arc<AppState>, Box<dyn std::error::Error>> {
    let pcb_hub = Arc::new(PcbTelemetryHub::new());

    let arm_bus: Arc<dyn ServoBus> = match &cli.arm_port {
        Some(path) => {
            let mut cfg = ServoBusConfig::so101(path);
            cfg.baud_rate = cli.servo_baud;
            Arc::new(SerialServoBus::open(cfg)?)
        }
        None => MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048),
    };

    let hand_bus: Arc<dyn ServoBus> = match &cli.hand_port {
        Some(path) => {
            let mut cfg = ServoBusConfig::amazing_hand(path);
            cfg.baud_rate = cli.servo_baud;
            Arc::new(SerialServoBus::open(cfg)?)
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

    let safety_cfg = SafetyConfig {
        clear_confirm_token: cli.estop_clear_token.clone(),
        ..Default::default()
    };
    let safety = SafetySupervisor::new(safety_cfg, actuator.estop_sink());

    let safety_cb = Arc::clone(&safety);
    pcb_hub.add_callback(Arc::new(move |sample| {
        let _ = safety_cb.on_pcb_telemetry(sample);
    }));

    let pcb_reader = PcbReaderHandle::spawn(
        PcbReaderConfig {
            device_path: cli.pcb_port.clone(),
            fallback_tty_acm: true,
            baud_rate: cli.pcb_baud,
            stream_rate_hz: 500,
            reconnect_delay: Duration::from_millis(250),
        },
        Arc::clone(&pcb_hub),
    )?;
    let watchdog = safety.start_watchdog()?;

    let cameras = CameraRegistry::new();
    let mut v4l2_handles = Vec::new();
    for spec in &cli.v4l2_cams {
        if let Some(cfg) = parse_v4l2_spec(spec) {
            let slot = LatestFrameSlot::new(
                cfg.name.clone(),
                cfg.device_path.display().to_string(),
                cfg.width,
                cfg.height,
            );
            cameras.register(Arc::clone(&slot));
            v4l2_handles.push(V4l2CameraHandle::spawn(cfg, slot)?);
        } else {
            warn!(spec = %spec, "ignoring invalid --v4l2-cam spec (expected name=/dev/video0:640x480@30)");
        }
    }

    let mut esp32_handles = Vec::new();
    for spec in &cli.esp32_cams {
        if let Some((name, url)) = spec.split_once('=') {
            let cfg = Esp32MjpegConfig::new(name, url);
            let slot = LatestFrameSlot::new(name, url, cfg.width, cfg.height);
            cameras.register(Arc::clone(&slot));
            esp32_handles.push(Esp32MjpegHandle::spawn(cfg, slot));
        } else {
            warn!(spec = %spec, "ignoring invalid --esp32-cam spec (expected name=http://host/stream)");
        }
    }

    Ok(Arc::new(AppState {
        mode: "hardware".to_string(),
        started_us: monotonic_us(),
        pcb_hub,
        mock_pcb: None,
        safety,
        actuator,
        cameras,
        action_count: std::sync::atomic::AtomicU64::new(0),
        handles: RuntimeHandles {
            watchdog: Some(watchdog),
            pcb_reader: Some(Mutex::new(pcb_reader)),
            v4l2_cameras: Mutex::new(v4l2_handles),
            esp32_cameras: Mutex::new(esp32_handles),
            mock_cameras: Mutex::new(Vec::new()),
        },
    }))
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
        AppState::new_mock(&cli.estop_clear_token)?
    } else {
        build_hardware_state(&cli)?
    };

    // Optional built-in local closed-loop agent task running in parallel with crash supervisor.
    if let Some(llm_endpoint) = &cli.llm_endpoint {
        let mut cfg = AgentLoopConfig::new(llm_endpoint, &cli.llm_model);
        cfg.llm_api_key = cli.llm_api_key.clone();
        cfg.loop_hz = cli.loop_hz;
        cfg.max_steps = cli.max_steps;
        let state_agent = Arc::clone(&state);
        tokio::spawn(async move {
            if let Err(err) = run_agent_loop(cfg, Some(state_agent)).await {
                warn!(error = %err, "local agent loop exited with error");
            }
        });
    }

    let router = build_router(Arc::clone(&state));
    let listener = tokio::net::TcpListener::bind(cli.listen).await?;
    info!(addr = %cli.listen, mode = %state.mode, "picker-server listening");
    axum::serve(listener, router).await?;
    Ok(())
}
