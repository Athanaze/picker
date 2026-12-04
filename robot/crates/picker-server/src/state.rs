//! Shared runtime state connecting PCB telemetry, `< 1 ms` safety supervisor,
//! V4L2/ESP32/mock cameras, and Feetech arm/hand/rover actuators.

use std::sync::atomic::AtomicU64;
use std::sync::{Arc, Mutex};

use picker_cam::{
    CameraRegistry, Esp32MjpegHandle, LatestFrameSlot, MockCamera, MockCameraConfig,
    V4l2CameraHandle,
};
use picker_core::monotonic_us;
use picker_pcb::{
    CrashKind, MockPcbConfig, MockPcbSource, PcbReaderHandle, PcbTelemetryHub,
};
use picker_safety::{SafetyConfig, SafetySupervisor, WatchdogHandle};
use picker_servos::{
    MockRoverSink, MockServoBus, RobotActuator, ServoSeries,
};

/// Background OS threads and async stream tasks kept alive for the server lifetime.
pub struct RuntimeHandles {
    pub watchdog: Option<WatchdogHandle>,
    pub pcb_reader: Option<Mutex<PcbReaderHandle>>,
    pub v4l2_cameras: Mutex<Vec<V4l2CameraHandle>>,
    pub esp32_cameras: Mutex<Vec<Esp32MjpegHandle>>,
    pub mock_cameras: Mutex<Vec<MockCamera>>,
}

impl Default for RuntimeHandles {
    fn default() -> Self {
        Self {
            watchdog: None,
            pcb_reader: None,
            v4l2_cameras: Mutex::new(Vec::new()),
            esp32_cameras: Mutex::new(Vec::new()),
            mock_cameras: Mutex::new(Vec::new()),
        }
    }
}

/// Complete shared application state mounted into Axum handlers & the local OpenAI loop.
pub struct AppState {
    pub mode: String,
    pub started_us: u64,
    pub pcb_hub: Arc<PcbTelemetryHub>,
    pub mock_pcb: Option<Arc<MockPcbSource>>,
    pub safety: Arc<SafetySupervisor>,
    pub actuator: Arc<RobotActuator>,
    pub cameras: Arc<CameraRegistry>,
    pub action_count: AtomicU64,
    pub handles: RuntimeHandles,
}

impl AppState {
    /// Constructs a full deterministic mock robot harness (500 Hz mock PCB, 2x mock cameras,
    /// 6x SO-101 arm + 8x Amazing Hand mock servos, mock rover, live `< 1 ms` safety supervisor).
    pub fn new_mock(clear_token: impl Into<String>) -> std::io::Result<Arc<Self>> {
        let pcb_hub = Arc::new(PcbTelemetryHub::new());
        let arm_bus = MockServoBus::new(ServoSeries::Sts3215, &[1, 2, 3, 4, 5, 6], 2048);
        let hand_bus = MockServoBus::new(
            ServoSeries::Scs0009,
            &[11, 12, 13, 14, 15, 16, 17, 18],
            512,
        );
        let rover = MockRoverSink::new();
        let actuator = RobotActuator::new(arm_bus, hand_bus, rover);

        let safety_cfg = SafetyConfig {
            clear_confirm_token: clear_token.into(),
            ..Default::default()
        };
        let safety = SafetySupervisor::new(safety_cfg, actuator.estop_sink());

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
            pcb_hub,
            mock_pcb: Some(mock_pcb),
            safety,
            actuator,
            cameras,
            action_count: AtomicU64::new(0),
            handles: RuntimeHandles {
                watchdog: Some(watchdog),
                pcb_reader: None,
                v4l2_cameras: Mutex::new(Vec::new()),
                esp32_cameras: Mutex::new(Vec::new()),
                mock_cameras: Mutex::new(mock_cams),
            },
        }))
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
