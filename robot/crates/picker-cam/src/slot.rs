//! Zero-queuing latest-frame-only slot (`watch`-backed), lock-free telemetry stats,
//! live camera control dispatch, and multi-camera registry.
//!
//! Producers continuously overwrite the single active `Arc<Vec<u8>>` slot so slow HTTP,
//! binary WebSocket, or LLM consumers NEVER build up stale frame queues.

use std::borrow::Cow;
use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, AtomicU16, AtomicU32, AtomicU64, Ordering};
use std::sync::{mpsc, Arc, RwLock};

use picker_core::CapturedFrame;
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tokio::sync::watch;

use crate::orient::{
    bytes_from_arc_vec, is_valid_rotation_deg, rotate_jpeg_cw, JpegRotateError, OrientedFrame,
};
use crate::serial_port::parse_jpeg_dimensions;

/// Canonical transport identifier for Linux V4L2 MJPEG cameras.
pub const TRANSPORT_V4L2: &str = "v4l2";
/// Canonical transport identifier for Wi-Fi/HTTP ESP32-CAM MJPEG streams.
pub const TRANSPORT_ESP32_HTTP: &str = "esp32-http";
/// Canonical transport identifier for wired UART AI-Thinker ESP32-CAM (`OV2640`).
pub const TRANSPORT_SERIAL_OV2640: &str = "serial-ov2640";
/// Canonical transport identifier for wired USB-Serial ESP32 DevKit (`OV7670`).
pub const TRANSPORT_SERIAL_OV7670: &str = "serial-ov7670";
/// Canonical transport identifier for deterministic mock JPEG cameras.
pub const TRANSPORT_MOCK: &str = "mock";

/// Exponential moving average smoothing factor for per-camera rolling FPS.
const FPS_EMA_ALPHA: f32 = 0.25;
/// Upper clamp on single-interval instantaneous FPS to ignore duplicate/zero-delta timestamps.
const MAX_INSTANT_FPS: f32 = 240.0;

/// Live runtime camera tuning commands (e.g. for `serial-ov2640` hardware settings plus
/// server-canonical `rotation_deg` orientation supported by ALL cameras).
///
/// Uses untagged JSON so both concise UI payloads (`{"rotation_deg":90}`, `{"res":"VGA"}`,
/// `{"qual":12}`, `{"flash":true}`, `{"baud":2000000}`) and tagged payloads
/// (`{"cmd":"set_res","res":"VGA"}`) deserialize cleanly into the exact same enum.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub enum CameraControl {
    /// Set canonical clockwise rotation (`0`, `90`, `180`, `270` degrees) synced across UI & LLM.
    SetRotation { rotation_deg: u16 },
    /// Change capture resolution (`QQVGA`, `QVGA`, `CIF`, `HVGA`, `VGA`, `SVGA`, `XGA`, `SXGA`, `UXGA`).
    SetRes { res: String },
    /// Change JPEG quality (`4..=63`; lower value = higher image quality / larger bytes).
    SetQual { qual: u8 },
    /// Change UART baud rate (`115200`, `460800`, `921600`, `1500000`, `2000000`).
    SetBaud { baud: u32 },
    /// Toggle onboard flash LED (`true` = ON, `false` = OFF).
    SetFlash {
        #[serde(alias = "flash")]
        on: bool,
    },
}

impl CameraControl {
    /// Validates command parameters against firmware-accepted ranges before enqueueing.
    pub fn validate(&self) -> Result<(), CameraControlError> {
        match self {
            Self::SetRotation { rotation_deg } => {
                if is_valid_rotation_deg(*rotation_deg) {
                    Ok(())
                } else {
                    Err(CameraControlError::InvalidParam(format!(
                        "unsupported rotation_deg {rotation_deg} (expected 0, 90, 180, or 270)"
                    )))
                }
            }
            Self::SetRes { res } => {
                let upper = res.trim().to_ascii_uppercase();
                if matches!(
                    upper.as_str(),
                    "QQVGA" | "QVGA" | "CIF" | "HVGA" | "VGA" | "SVGA" | "XGA" | "SXGA" | "UXGA"
                ) {
                    Ok(())
                } else {
                    Err(CameraControlError::InvalidParam(format!(
                        "unsupported resolution '{res}' (expected QQVGA/QVGA/CIF/HVGA/VGA/SVGA/XGA/SXGA/UXGA)"
                    )))
                }
            }
            Self::SetQual { qual } => {
                if (4..=63).contains(qual) {
                    Ok(())
                } else {
                    Err(CameraControlError::InvalidParam(format!(
                        "quality {qual} out of range 4..=63"
                    )))
                }
            }
            Self::SetBaud { baud } => {
                if matches!(*baud, 115_200 | 460_800 | 921_600 | 1_500_000 | 2_000_000) {
                    Ok(())
                } else {
                    Err(CameraControlError::InvalidParam(format!(
                        "unsupported baud {baud} (expected 115200/460800/921600/1500000/2000000)"
                    )))
                }
            }
            Self::SetFlash { .. } => Ok(()),
        }
    }
}

/// Errors returned when dispatching a live `CameraControl` command.
#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum CameraControlError {
    #[error("camera '{0}' not found")]
    NotFound(String),
    #[error("camera '{0}' does not support live control commands")]
    Unsupported(String),
    #[error("camera '{0}' control channel is closed")]
    ChannelClosed(String),
    #[error("camera '{0}' control queue is full")]
    QueueFull(String),
    #[error("invalid control parameter: {0}")]
    InvalidParam(String),
}

/// Synchronous non-blocking control callback stored inside `LatestFrameSlot`.
pub type CameraControlCallback =
    Arc<dyn Fn(CameraControl) -> Result<(), CameraControlError> + Send + Sync>;

/// Serializable per-camera capture health, transport, and latency statistics.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CameraStats {
    pub name: String,
    pub source: String,
    /// Transport identifier (`"v4l2"`, `"esp32-http"`, `"serial-ov2640"`, `"serial-ov7670"`, `"mock"`).
    /// Stored as `Cow<'static, str>` for zero-alloc `&'static str` snapshots AND owned JSON deserialization.
    pub transport: Cow<'static, str>,
    /// Whether the camera transport is currently connected and healthy.
    pub connected: bool,
    /// Backwards-compatible alias for `connected`.
    pub online: bool,
    /// Rolling exponential moving average frame rate (frames/sec).
    pub fps: f32,
    /// Latest measured wire transfer / capture latency in milliseconds.
    pub wire_ms: u16,
    /// Latest frame payload size in bytes.
    pub frame_bytes: u32,
    /// Latest frame width in pixels.
    pub width: u16,
    /// Latest frame height in pixels.
    pub height: u16,
    /// Canonical clockwise rotation in degrees (`0`, `90`, `180`, or `270`), shared by UI & LLM.
    #[serde(default)]
    pub rotation_deg: u16,
    /// Monotonic sequence number of the latest published frame.
    pub seq: u64,
    /// Host `CLOCK_MONOTONIC` capture timestamp of the latest frame in microseconds.
    pub capture_ts_us: u64,
    /// Total dropped frames (unconsumed slot overwrites + driver framing/validation drops).
    pub drop_count: u64,
    /// Total CRC-32 errors detected on the camera transport (header or payload).
    pub crc_errors: u64,
    /// True if live `CameraControl` commands are attached to this camera slot.
    pub controllable: bool,
    /// Total valid frames published into this slot since creation.
    pub frames_captured: u64,
    /// Unconsumed frames overwritten before a `latest()` read.
    pub frames_overwritten: u64,
    /// Backwards-compatible alias for `seq`.
    pub last_seq: u64,
    /// Backwards-compatible alias for `capture_ts_us`.
    pub last_capture_us: u64,
    /// Backwards-compatible alias for `frame_bytes` as `u64`.
    pub last_frame_bytes: u64,
}

/// Infer a canonical transport label from a source descriptor string when constructed via `new()`.
fn infer_transport(source: &str) -> &'static str {
    if source.starts_with("mock") {
        TRANSPORT_MOCK
    } else if source.starts_with("http://") || source.starts_with("https://") {
        TRANSPORT_ESP32_HTTP
    } else if source.starts_with("/dev/video")
        || source.contains("picker-webcam")
        || source.contains("picker-cam")
    {
        TRANSPORT_V4L2
    } else if source.contains("ttyAMA") || source.contains("ov2640") {
        TRANSPORT_SERIAL_OV2640
    } else if source.contains("ttyUSB") || source.contains("ov7670") {
        TRANSPORT_SERIAL_OV7670
    } else {
        "unknown"
    }
}

/// Lock-free / zero-queue latest-frame-only camera slot with atomic telemetry & optional live control.
pub struct LatestFrameSlot {
    name: String,
    source: String,
    transport: RwLock<&'static str>,
    tx: watch::Sender<Option<CapturedFrame>>,
    rx: watch::Receiver<Option<CapturedFrame>>,
    connected: AtomicBool,
    width: AtomicU16,
    height: AtomicU16,
    rotation_deg: AtomicU16,
    wire_ms: AtomicU16,
    fps_bits: AtomicU32,
    frame_bytes: AtomicU32,
    frames_captured: AtomicU64,
    frames_consumed: AtomicU64,
    frames_overwritten: AtomicU64,
    driver_drops: AtomicU64,
    crc_errors: AtomicU64,
    last_seq: AtomicU64,
    last_capture_us: AtomicU64,
    prev_fps_us: AtomicU64,
    unseen_since_last_read: AtomicBool,
    control: RwLock<Option<CameraControlCallback>>,
}

impl LatestFrameSlot {
    /// Creates a new latest-frame slot, inferring `transport` from `source`.
    pub fn new(
        name: impl Into<String>,
        source: impl Into<String>,
        width: u32,
        height: u32,
    ) -> Arc<Self> {
        let source_str = source.into();
        let transport = infer_transport(&source_str);
        Self::with_transport(name, source_str, transport, width, height)
    }

    /// Creates a new latest-frame slot with an explicit `&'static str` transport identifier.
    pub fn with_transport(
        name: impl Into<String>,
        source: impl Into<String>,
        transport: &'static str,
        width: u32,
        height: u32,
    ) -> Arc<Self> {
        let (tx, rx) = watch::channel(None);
        Arc::new(Self {
            name: name.into(),
            source: source.into(),
            transport: RwLock::new(transport),
            tx,
            rx,
            connected: AtomicBool::new(false),
            width: AtomicU16::new(width.min(u16::MAX as u32) as u16),
            height: AtomicU16::new(height.min(u16::MAX as u32) as u16),
            rotation_deg: AtomicU16::new(0),
            wire_ms: AtomicU16::new(0),
            fps_bits: AtomicU32::new(0.0f32.to_bits()),
            frame_bytes: AtomicU32::new(0),
            frames_captured: AtomicU64::new(0),
            frames_consumed: AtomicU64::new(0),
            frames_overwritten: AtomicU64::new(0),
            driver_drops: AtomicU64::new(0),
            crc_errors: AtomicU64::new(0),
            last_seq: AtomicU64::new(0),
            last_capture_us: AtomicU64::new(0),
            prev_fps_us: AtomicU64::new(0),
            unseen_since_last_read: AtomicBool::new(false),
            control: RwLock::new(None),
        })
    }

    pub fn name(&self) -> &str {
        &self.name
    }

    pub fn source(&self) -> &str {
        &self.source
    }

    pub fn transport(&self) -> &'static str {
        self.transport.read().map(|t| *t).unwrap_or("unknown")
    }

    pub fn set_transport(&self, transport: &'static str) {
        if let Ok(mut guard) = self.transport.write() {
            *guard = transport;
        }
    }

    /// Updates transport connection status (resets rolling FPS when disconnected).
    pub fn set_connected(&self, connected: bool) {
        self.connected.store(connected, Ordering::Release);
        if !connected {
            self.fps_bits.store(0.0f32.to_bits(), Ordering::Relaxed);
            self.prev_fps_us.store(0, Ordering::Relaxed);
        }
    }

    /// Backwards-compatible alias for [`Self::set_connected`].
    pub fn set_online(&self, online: bool) {
        self.set_connected(online);
    }

    pub fn is_connected(&self) -> bool {
        self.connected.load(Ordering::Acquire)
    }

    /// Records a transport/framing frame drop (e.g. invalid JPEG markers or truncated frame).
    #[inline]
    pub fn record_drop(&self) {
        self.driver_drops.fetch_add(1, Ordering::Relaxed);
    }

    /// Records a header or payload CRC-32 mismatch on the camera transport.
    #[inline]
    pub fn record_crc_error(&self) {
        self.crc_errors.fetch_add(1, Ordering::Relaxed);
    }

    /// Publishes a new frame, immediately replacing and dropping any unconsumed previous frame.
    pub fn publish(&self, frame: CapturedFrame) {
        self.publish_with_wire_ms(frame, 0);
    }

    /// Publishes a new frame along with its measured wire/capture duration (`wire_ms`),
    /// updating rolling EMA FPS and waking all `subscribe()` watchers immediately.
    pub fn publish_with_wire_ms(&self, frame: CapturedFrame, wire_ms: u16) {
        let was_unseen = self.unseen_since_last_read.swap(true, Ordering::AcqRel);
        if was_unseen {
            self.frames_overwritten.fetch_add(1, Ordering::Relaxed);
        }

        // Update lock-free rolling EMA FPS from inter-frame capture timestamps.
        let prev_us = self.prev_fps_us.swap(frame.capture_us, Ordering::AcqRel);
        if prev_us > 0 && frame.capture_us > prev_us {
            let dt_us = frame.capture_us - prev_us;
            let inst_fps = (1_000_000.0_f32 / (dt_us as f32)).clamp(0.0, MAX_INSTANT_FPS);
            if inst_fps.is_finite() {
                let prev_fps = f32::from_bits(self.fps_bits.load(Ordering::Relaxed));
                let next_fps = if prev_fps <= 0.0 || !prev_fps.is_finite() {
                    inst_fps
                } else {
                    prev_fps * (1.0 - FPS_EMA_ALPHA) + inst_fps * FPS_EMA_ALPHA
                };
                self.fps_bits.store(next_fps.to_bits(), Ordering::Relaxed);
            }
        }

        let frame_bytes = frame.jpeg.len().min(u32::MAX as usize) as u32;
        self.width
            .store(frame.width.min(u16::MAX as u32) as u16, Ordering::Relaxed);
        self.height
            .store(frame.height.min(u16::MAX as u32) as u16, Ordering::Relaxed);
        self.wire_ms.store(wire_ms, Ordering::Relaxed);
        self.frame_bytes.store(frame_bytes, Ordering::Relaxed);
        self.last_seq.store(frame.seq, Ordering::Release);
        self.last_capture_us
            .store(frame.capture_us, Ordering::Release);
        self.frames_captured.fetch_add(1, Ordering::Relaxed);
        self.connected.store(true, Ordering::Release);
        // `send_replace` drops the previous Arc<Vec<u8>> immediately if no consumer holds it!
        self.tx.send_replace(Some(frame));
    }

    /// Returns a zero-copy `Arc`-cloned handle to the single newest frame (never queued!).
    pub fn latest(&self) -> Option<CapturedFrame> {
        self.unseen_since_last_read.store(false, Ordering::Release);
        let frame = self.rx.borrow().clone();
        if frame.is_some() {
            self.frames_consumed.fetch_add(1, Ordering::Relaxed);
        }
        frame
    }

    /// Returns the canonical clockwise rotation (`0`, `90`, `180`, or `270` degrees).
    #[inline]
    pub fn rotation_deg(&self) -> u16 {
        self.rotation_deg.load(Ordering::Acquire)
    }

    /// Sets the canonical clockwise rotation (`0`, `90`, `180`, or `270` degrees).
    pub fn set_rotation_deg(&self, deg: u16) -> Result<u16, CameraControlError> {
        if !is_valid_rotation_deg(deg) {
            return Err(CameraControlError::InvalidParam(format!(
                "unsupported rotation_deg {deg} (expected 0, 90, 180, or 270)"
            )));
        }
        self.rotation_deg.store(deg, Ordering::Release);
        Ok(deg)
    }

    /// Returns the latest frame oriented according to [`Self::rotation_deg`].
    ///
    /// - When `rotation_deg == 0`: **zero-copy pass-through** (no pixel decode or memcpy).
    /// - When `rotation_deg != 0`: pure-Rust CW pixel rotation & baseline JPEG encode (Q85).
    pub fn latest_oriented_jpeg(&self) -> Option<Result<OrientedFrame, JpegRotateError>> {
        let frame = self.latest()?;
        let deg = self.rotation_deg();
        if deg == 0 {
            let (w, h) = parse_jpeg_dimensions(frame.jpeg.as_slice()).unwrap_or((
                frame.width.min(u32::from(u16::MAX)) as u16,
                frame.height.min(u32::from(u16::MAX)) as u16,
            ));
            return Some(Ok(OrientedFrame {
                jpeg: bytes_from_arc_vec(frame.jpeg),
                width: w,
                height: h,
                seq: frame.seq,
                capture_us: frame.capture_us,
                rotation_deg: 0,
            }));
        }
        Some(
            rotate_jpeg_cw(frame.jpeg.as_slice(), deg).map(|(jpeg, width, height)| {
                OrientedFrame {
                    jpeg,
                    width,
                    height,
                    seq: frame.seq,
                    capture_us: frame.capture_us,
                    rotation_deg: deg,
                }
            }),
        )
    }

    /// Async version of [`Self::latest_oriented_jpeg`]: stays inline zero-copy when `rotation_deg == 0`
    /// and offloads JPEG pixel rotation to `tokio::task::spawn_blocking` when `rotation_deg != 0`.
    pub async fn latest_oriented_jpeg_async(
        self: &Arc<Self>,
    ) -> Option<Result<OrientedFrame, JpegRotateError>> {
        let frame = self.latest()?;
        let deg = self.rotation_deg();
        if deg == 0 {
            let (w, h) = parse_jpeg_dimensions(frame.jpeg.as_slice()).unwrap_or((
                frame.width.min(u32::from(u16::MAX)) as u16,
                frame.height.min(u32::from(u16::MAX)) as u16,
            ));
            return Some(Ok(OrientedFrame {
                jpeg: bytes_from_arc_vec(frame.jpeg),
                width: w,
                height: h,
                seq: frame.seq,
                capture_us: frame.capture_us,
                rotation_deg: 0,
            }));
        }
        match tokio::task::spawn_blocking(move || {
            rotate_jpeg_cw(frame.jpeg.as_slice(), deg).map(|(jpeg, width, height)| {
                OrientedFrame {
                    jpeg,
                    width,
                    height,
                    seq: frame.seq,
                    capture_us: frame.capture_us,
                    rotation_deg: deg,
                }
            })
        })
        .await
        {
            Ok(res) => Some(res),
            Err(err) => Some(Err(JpegRotateError::Encode(format!(
                "rotation worker join error: {err}"
            )))),
        }
    }

    /// Subscribes to live latest-frame updates (for `/ws/cam/{name}` and `/stream.mjpg`)
    /// with zero polling (`rx.changed().await`) and drop-oldest semantics.
    pub fn subscribe(&self) -> watch::Receiver<Option<CapturedFrame>> {
        self.rx.clone()
    }

    /// Attaches a bounded non-blocking control channel to this slot and returns its receiver
    /// for the camera driver thread.
    pub fn attach_control_channel(&self, capacity: usize) -> mpsc::Receiver<CameraControl> {
        let (tx, rx) = mpsc::sync_channel(capacity.max(1));
        let cam_name = self.name.clone();
        self.attach_control_callback(Arc::new(move |cmd| {
            tx.try_send(cmd).map_err(|err| match err {
                mpsc::TrySendError::Full(_) => CameraControlError::QueueFull(cam_name.clone()),
                mpsc::TrySendError::Disconnected(_) => {
                    CameraControlError::ChannelClosed(cam_name.clone())
                }
            })
        }));
        rx
    }

    /// Attaches a custom live control callback to this slot.
    pub fn attach_control_callback(&self, cb: CameraControlCallback) {
        if let Ok(mut guard) = self.control.write() {
            *guard = Some(cb);
        }
    }

    /// Detaches any active control callback/channel (e.g. when the camera driver exits).
    pub fn detach_control(&self) {
        if let Ok(mut guard) = self.control.write() {
            *guard = None;
        }
    }

    /// Returns `true` if a live control handler is currently attached to this slot.
    pub fn supports_control(&self) -> bool {
        self.control
            .read()
            .map(|guard| guard.is_some())
            .unwrap_or(false)
    }

    /// Validates and dispatches a live `CameraControl` command to this camera driver.
    ///
    /// `CameraControl::SetRotation` is handled canonically on the slot for ALL cameras
    /// (including V4L2, OV7670, ESP32, and Mock) without requiring hardware sensor controls.
    pub fn send_control(&self, cmd: CameraControl) -> Result<(), CameraControlError> {
        cmd.validate()?;
        if let CameraControl::SetRotation { rotation_deg } = cmd {
            self.set_rotation_deg(rotation_deg)?;
            return Ok(());
        }
        let cb = self
            .control
            .read()
            .ok()
            .and_then(|guard| guard.clone())
            .ok_or_else(|| CameraControlError::Unsupported(self.name.clone()))?;
        cb(cmd)
    }

    /// Returns an atomic snapshot of all per-camera telemetry & health statistics.
    pub fn stats(&self) -> CameraStats {
        let connected = self.connected.load(Ordering::Acquire);
        let frames_overwritten = self.frames_overwritten.load(Ordering::Relaxed);
        let driver_drops = self.driver_drops.load(Ordering::Relaxed);
        let seq = self.last_seq.load(Ordering::Acquire);
        let capture_ts_us = self.last_capture_us.load(Ordering::Acquire);
        let frame_bytes = self.frame_bytes.load(Ordering::Relaxed);
        let fps = f32::from_bits(self.fps_bits.load(Ordering::Relaxed));

        CameraStats {
            name: self.name.clone(),
            source: self.source.clone(),
            transport: Cow::Borrowed(self.transport()),
            connected,
            online: connected,
            fps: if fps.is_finite() { fps } else { 0.0 },
            wire_ms: self.wire_ms.load(Ordering::Relaxed),
            frame_bytes,
            width: self.width.load(Ordering::Relaxed),
            height: self.height.load(Ordering::Relaxed),
            rotation_deg: self.rotation_deg.load(Ordering::Acquire),
            seq,
            capture_ts_us,
            drop_count: frames_overwritten.saturating_add(driver_drops),
            crc_errors: self.crc_errors.load(Ordering::Relaxed),
            controllable: self.supports_control(),
            frames_captured: self.frames_captured.load(Ordering::Relaxed),
            frames_overwritten,
            last_seq: seq,
            last_capture_us: capture_ts_us,
            last_frame_bytes: u64::from(frame_bytes),
        }
    }
}

/// Thread-safe registry of all active V4L2, HTTP ESP32-CAM, serial ESP32, and mock camera slots.
#[derive(Default)]
pub struct CameraRegistry {
    slots: RwLock<BTreeMap<String, Arc<LatestFrameSlot>>>,
}

impl CameraRegistry {
    pub fn new() -> Arc<Self> {
        Arc::new(Self::default())
    }

    pub fn register(&self, slot: Arc<LatestFrameSlot>) {
        if let Ok(mut map) = self.slots.write() {
            map.insert(slot.name().to_string(), slot);
        }
    }

    pub fn get(&self, name: &str) -> Option<Arc<LatestFrameSlot>> {
        self.slots.read().ok().and_then(|m| m.get(name).cloned())
    }

    /// Dispatches a live `CameraControl` command to a registered camera by name.
    pub fn send_control(&self, name: &str, cmd: CameraControl) -> Result<(), CameraControlError> {
        let slot = self
            .get(name)
            .ok_or_else(|| CameraControlError::NotFound(name.to_string()))?;
        slot.send_control(cmd)
    }

    /// Sets canonical clockwise rotation (`0 | 90 | 180 | 270`) on a registered camera.
    pub fn set_rotation_deg(&self, name: &str, deg: u16) -> Result<u16, CameraControlError> {
        let slot = self
            .get(name)
            .ok_or_else(|| CameraControlError::NotFound(name.to_string()))?;
        slot.set_rotation_deg(deg)
    }

    /// Returns a map of canonical `rotation_deg` values across all registered cameras.
    pub fn orientations(&self) -> BTreeMap<String, u16> {
        self.slots
            .read()
            .map(|m| {
                m.iter()
                    .map(|(name, slot)| (name.clone(), slot.rotation_deg()))
                    .collect()
            })
            .unwrap_or_default()
    }

    pub fn list_stats(&self) -> Vec<CameraStats> {
        self.slots
            .read()
            .map(|m| m.values().map(|s| s.stats()).collect())
            .unwrap_or_default()
    }

    pub fn names(&self) -> Vec<String> {
        self.slots
            .read()
            .map(|m| m.keys().cloned().collect())
            .unwrap_or_default()
    }

    pub fn len(&self) -> usize {
        self.slots.read().map(|m| m.len()).unwrap_or(0)
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn latest_frame_slot_drops_old_frames_with_zero_queue_buildup() {
        let slot = LatestFrameSlot::with_transport("cam0", "mock", TRANSPORT_MOCK, 640, 480);
        assert!(slot.latest().is_none());

        // Producer pushes 50 frames at ~30 FPS (33_333 us intervals) while consumer is busy.
        let mut first_weak = None;
        for seq in 1..=50u64 {
            let buf = Arc::new(vec![0xFF, 0xD8, (seq & 0xFF) as u8, 0xFF, 0xD9]);
            if seq == 1 {
                first_weak = Some(Arc::downgrade(&buf));
            }
            slot.publish_with_wire_ms(
                CapturedFrame {
                    jpeg: buf,
                    seq,
                    capture_us: seq * 33_333,
                    width: 640,
                    height: 480,
                },
                14,
            );
        }

        // Frame #1 was dropped immediately — zero queued backlog!
        assert!(first_weak.unwrap().upgrade().is_none());

        // Consumer immediately gets frame #50, NOT frame #1!
        let latest = slot.latest().expect("latest frame");
        assert_eq!(latest.seq, 50);

        slot.record_drop();
        slot.record_crc_error();
        slot.record_crc_error();

        let stats = slot.stats();
        assert_eq!(stats.transport.as_ref(), "mock");
        assert!(stats.connected);
        assert!(stats.online);
        assert_eq!(stats.width, 640);
        assert_eq!(stats.height, 480);
        assert_eq!(stats.wire_ms, 14);
        assert_eq!(stats.frame_bytes, 5);
        assert_eq!(stats.seq, 50);
        assert_eq!(stats.capture_ts_us, 50 * 33_333);
        assert_eq!(stats.frames_captured, 50);
        assert_eq!(stats.frames_overwritten, 49);
        assert_eq!(stats.drop_count, 50); // 49 overwritten + 1 explicit driver drop
        assert_eq!(stats.crc_errors, 2);
        assert!((stats.fps - 30.0).abs() < 0.2, "expected ~30 FPS, got {}", stats.fps);

        // Compile-time proof that `CameraStats` implements `Serialize + DeserializeOwned`
        // (required by `reqwest::Response::json::<StateResponse>()` in `picker-server`).
        fn assert_serde_owned<T: Serialize + serde::de::DeserializeOwned>() {}
        assert_serde_owned::<CameraStats>();
        assert_serde_owned::<CameraControl>();

        // Disconnect resets EMA FPS cleanly.
        slot.set_connected(false);
        let offline = slot.stats();
        assert!(!offline.connected);
        assert_eq!(offline.fps, 0.0);
    }

    #[tokio::test]
    async fn subscribe_watch_wakes_immediately_and_drops_stale_frames() {
        let slot = LatestFrameSlot::with_transport(
            "ov2640",
            "/dev/ttyAMA0",
            TRANSPORT_SERIAL_OV2640,
            640,
            480,
        );
        let mut rx = slot.subscribe();

        // Publish first frame from another task and confirm zero-polling wakeup.
        let slot_tx = Arc::clone(&slot);
        let producer = tokio::spawn(async move {
            slot_tx.publish_with_wire_ms(
                CapturedFrame {
                    jpeg: Arc::new(vec![0xFF, 0xD8, 0x01, 0xFF, 0xD9]),
                    seq: 1,
                    capture_us: 1_000_000,
                    width: 640,
                    height: 480,
                },
                25,
            );
        });

        tokio::time::timeout(std::time::Duration::from_millis(200), rx.changed())
            .await
            .expect("watch woke promptly")
            .expect("sender alive");
        producer.await.unwrap();
        let f1 = rx.borrow_and_update().clone().expect("frame 1");
        assert_eq!(f1.seq, 1);

        // Burst frames 2..=10 while subscriber is busy; subscriber wakes ONCE and gets #10!
        for seq in 2..=10u64 {
            slot.publish_with_wire_ms(
                CapturedFrame {
                    jpeg: Arc::new(vec![0xFF, 0xD8, seq as u8, 0xFF, 0xD9]),
                    seq,
                    capture_us: seq * 50_000,
                    width: 640,
                    height: 480,
                },
                20,
            );
        }

        tokio::time::timeout(std::time::Duration::from_millis(200), rx.changed())
            .await
            .expect("watch woke on burst")
            .expect("sender alive");
        let latest = rx.borrow_and_update().clone().expect("frame 10");
        assert_eq!(latest.seq, 10);
        // Zero-copy Arc sharing with `slot.latest()`
        let direct = slot.latest().expect("direct latest");
        assert!(Arc::ptr_eq(&latest.jpeg, &direct.jpeg));
    }

    #[test]
    fn camera_control_channel_validation_and_registry_dispatch() {
        let reg = CameraRegistry::new();
        let slot = LatestFrameSlot::with_transport(
            "ov2640",
            "/dev/ttyAMA0",
            TRANSPORT_SERIAL_OV2640,
            640,
            480,
        );
        reg.register(Arc::clone(&slot));

        // Before attaching control channel -> Unsupported
        assert!(!slot.supports_control());
        assert_eq!(
            reg.send_control("ov2640", CameraControl::SetFlash { on: true }),
            Err(CameraControlError::Unsupported("ov2640".to_string()))
        );
        assert_eq!(
            reg.send_control("missing", CameraControl::SetFlash { on: true }),
            Err(CameraControlError::NotFound("missing".to_string()))
        );

        let rx = slot.attach_control_channel(4);
        assert!(slot.supports_control());
        assert!(slot.stats().controllable);

        // Invalid params are rejected before queueing
        assert!(matches!(
            reg.send_control("ov2640", CameraControl::SetQual { qual: 2 }),
            Err(CameraControlError::InvalidParam(_))
        ));
        assert!(matches!(
            reg.send_control("ov2640", CameraControl::SetRes { res: "4K".into() }),
            Err(CameraControlError::InvalidParam(_))
        ));
        assert!(matches!(
            reg.send_control("ov2640", CameraControl::SetBaud { baud: 57_600 }),
            Err(CameraControlError::InvalidParam(_))
        ));

        // Valid commands arrive in FIFO order
        reg.send_control("ov2640", CameraControl::SetRes { res: "QVGA".into() })
            .unwrap();
        reg.send_control("ov2640", CameraControl::SetQual { qual: 12 })
            .unwrap();
        reg.send_control("ov2640", CameraControl::SetFlash { on: true })
            .unwrap();
        reg.send_control("ov2640", CameraControl::SetBaud { baud: 2_000_000 })
            .unwrap();

        assert_eq!(
            rx.try_recv().unwrap(),
            CameraControl::SetRes { res: "QVGA".into() }
        );
        assert_eq!(rx.try_recv().unwrap(), CameraControl::SetQual { qual: 12 });
        assert_eq!(rx.try_recv().unwrap(), CameraControl::SetFlash { on: true });
        assert_eq!(
            rx.try_recv().unwrap(),
            CameraControl::SetBaud { baud: 2_000_000 }
        );

        // Verify BOTH Mission Control UI payloads ({"res":..}, {"qual":..}, {"flash":..}, {"baud":..})
        // AND tagged payloads ({"cmd":"set_res","res":..}) deserialize cleanly via serde!
        use serde::de::value::{Error as DeError, MapDeserializer};
        let cmd1 = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("res", "SVGA")].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd1, CameraControl::SetRes { res: "SVGA".into() });
        let cmd2 = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("qual", 14u8)].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd2, CameraControl::SetQual { qual: 14 });
        let cmd3 = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("flash", true)].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd3, CameraControl::SetFlash { on: true });
        let cmd4 = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("baud", 2_000_000u32)].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd4, CameraControl::SetBaud { baud: 2_000_000 });
        let cmd5 = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("cmd", "set_res"), ("res", "QVGA")].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd5, CameraControl::SetRes { res: "QVGA".into() });

        slot.detach_control();
        assert!(!slot.supports_control());

        // Rotation works on ALL cameras even without a hardware control callback attached!
        reg.send_control("ov2640", CameraControl::SetRotation { rotation_deg: 90 })
            .unwrap();
        assert_eq!(slot.rotation_deg(), 90);
        assert_eq!(slot.stats().rotation_deg, 90);
        assert!(matches!(
            reg.send_control("ov2640", CameraControl::SetRotation { rotation_deg: 45 }),
            Err(CameraControlError::InvalidParam(_))
        ));
        let cmd_rot = CameraControl::deserialize(MapDeserializer::<_, DeError>::new(
            [("rotation_deg", 270u16)].into_iter(),
        ))
        .unwrap();
        assert_eq!(cmd_rot, CameraControl::SetRotation { rotation_deg: 270 });
    }
}
