//! Standards-compliant minimal JPEG test camera (`MockCamera`) for laptop dev & CI tests.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::{monotonic_us, CapturedFrame};

use crate::slot::{LatestFrameSlot, TRANSPORT_MOCK};

/// Minimal standards-compliant 1x1 baseline grayscale JFIF JPEG (decodable by browsers,
/// libjpeg, Pillow, and OpenCV). We inject a standard JPEG `0xFF 0xFE` COM comment segment
/// right after the JFIF APP0 header so every frame carries unique camera/sequence metadata.
const MINIMAL_1X1_JPEG_HEAD: &[u8] = &[
    // SOI
    0xFF, 0xD8,
    // APP0 (JFIF 1.01)
    0xFF, 0xE0, 0x00, 0x10, b'J', b'F', b'I', b'F', 0x00, 0x01, 0x01, 0x00, 0x00, 0x01, 0x00,
    0x01, 0x00, 0x00,
];

const MINIMAL_1X1_JPEG_TAIL: &[u8] = &[
    // DQT (1 table, 8-bit precision, id=0, flat Q=16)
    0xFF, 0xDB, 0x00, 0x43, 0x00, 16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103,
    77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112,
    100, 103, 99,
    // SOF0 (Baseline DCT, 8-bit, 1x1, 1 component Y)
    0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01, 0x00, 0x01, 0x01, 0x01, 0x11, 0x00,
    // DHT (DC table 0: symbol 0 -> code '0')
    0xFF, 0xC4, 0x00, 0x14, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    // DHT (AC table 0: symbol 0x00 EOB -> code '0')
    0xFF, 0xC4, 0x00, 0x14, 0x10, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    // SOS (1 component Y, DC=0, AC=0)
    0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00,
    // Entropy-coded MCU: DC diff=0 ('0'), AC EOB ('0'), padded with 1s -> 0b0011_1111 = 0x3F
    0x3F,
    // EOI
    0xFF, 0xD9,
];

/// Builds a valid baseline JPEG carrying a JPEG COM (`0xFF 0xFE`) marker with `camera` and `seq`.
pub fn build_valid_test_jpeg(camera: &str, seq: u64) -> Vec<u8> {
    let comment = format!("picker-cam:{camera}:seq={seq}");
    let cbytes = comment.as_bytes();
    let seg_len = (cbytes.len() + 2) as u16;

    let mut out =
        Vec::with_capacity(MINIMAL_1X1_JPEG_HEAD.len() + 4 + cbytes.len() + MINIMAL_1X1_JPEG_TAIL.len());
    out.extend_from_slice(MINIMAL_1X1_JPEG_HEAD);
    out.push(0xFF);
    out.push(0xFE);
    out.extend_from_slice(&seg_len.to_be_bytes());
    out.extend_from_slice(cbytes);
    out.extend_from_slice(MINIMAL_1X1_JPEG_TAIL);
    out
}

#[derive(Debug, Clone)]
pub struct MockCameraConfig {
    pub name: String,
    pub width: u32,
    pub height: u32,
    pub fps: u32,
}

impl MockCameraConfig {
    pub fn new(name: impl Into<String>) -> Self {
        Self {
            name: name.into(),
            width: 640,
            height: 480,
            fps: 30,
        }
    }
}

/// Deterministic mock camera publishing real baseline JPEG frames into a `LatestFrameSlot`.
pub struct MockCamera {
    cfg: MockCameraConfig,
    slot: Arc<LatestFrameSlot>,
    seq: Arc<AtomicU64>,
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl MockCamera {
    pub fn new(cfg: MockCameraConfig, slot: Arc<LatestFrameSlot>) -> Self {
        slot.set_transport(TRANSPORT_MOCK);
        Self {
            cfg,
            slot,
            seq: Arc::new(AtomicU64::new(0)),
            stop: Arc::new(AtomicBool::new(false)),
            thread: None,
        }
    }

    /// Starts continuous background frame production at `cfg.fps`.
    pub fn start(&mut self) -> std::io::Result<()> {
        if self.thread.is_some() {
            return Ok(());
        }
        self.stop.store(false, Ordering::Release);
        let period = Duration::from_micros(1_000_000 / self.cfg.fps.clamp(1, 120) as u64);
        let name = self.cfg.name.clone();
        let width = self.cfg.width;
        let height = self.cfg.height;
        let slot = Arc::clone(&self.slot);
        let seq = Arc::clone(&self.seq);
        let stop = Arc::clone(&self.stop);

        // Emit one initial frame synchronously so `/latest.jpg` is ready immediately on startup!
        self.push_frame();

        let handle = thread::Builder::new()
            .name(format!("picker-cam-mock-{}", self.cfg.name))
            .spawn(move || {
                while !stop.load(Ordering::Acquire) {
                    thread::sleep(period);
                    if stop.load(Ordering::Acquire) {
                        break;
                    }
                    let next = seq.fetch_add(1, Ordering::Relaxed) + 1;
                    slot.publish(CapturedFrame {
                        jpeg: Arc::new(build_valid_test_jpeg(&name, next)),
                        seq: next,
                        capture_us: monotonic_us(),
                        width,
                        height,
                    });
                }
            })?;
        self.thread = Some(handle);
        Ok(())
    }

    /// Synchronously emits one valid JPEG frame (great for deterministic unit tests).
    pub fn push_frame(&self) -> CapturedFrame {
        let next = self.seq.fetch_add(1, Ordering::Relaxed) + 1;
        let frame = CapturedFrame {
            jpeg: Arc::new(build_valid_test_jpeg(&self.cfg.name, next)),
            seq: next,
            capture_us: monotonic_us(),
            width: self.cfg.width,
            height: self.cfg.height,
        };
        self.slot.publish(frame.clone());
        frame
    }

    pub fn slot(&self) -> &Arc<LatestFrameSlot> {
        &self.slot
    }

    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(h) = self.thread.take() {
            let _ = h.join();
        }
    }
}

impl Drop for MockCamera {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mock_camera_produces_valid_jpeg_markers_and_unique_frames() {
        let slot = LatestFrameSlot::new("cam0", "mock", 640, 480);
        let cam = MockCamera::new(MockCameraConfig::new("cam0"), Arc::clone(&slot));

        let f1 = cam.push_frame();
        let f2 = cam.push_frame();

        assert!(f1.is_valid_jpeg_framed());
        assert!(f2.is_valid_jpeg_framed());
        assert_ne!(f1.jpeg.as_slice(), f2.jpeg.as_slice());

        // Walk JPEG markers to verify structural validity (SOI, APP0, COM, DQT, SOF0, DHT, DHT, SOS, EOI).
        let bytes = f2.jpeg.as_slice();
        assert_eq!(&bytes[0..2], &[0xFF, 0xD8]);
        let mut pos = 2usize;
        let mut saw_sof0 = false;
        let mut saw_sos = false;
        while pos + 2 <= bytes.len() {
            assert_eq!(bytes[pos], 0xFF);
            let marker = bytes[pos + 1];
            pos += 2;
            if marker == 0xD9 {
                break;
            }
            if marker == 0xC0 {
                saw_sof0 = true;
            }
            let seg_len = u16::from_be_bytes([bytes[pos], bytes[pos + 1]]) as usize;
            assert!(seg_len >= 2);
            pos += seg_len;
            if marker == 0xDA {
                saw_sos = true;
                // Entropy data until final EOI
                assert_eq!(&bytes[bytes.len() - 2..], &[0xFF, 0xD9]);
                break;
            }
        }
        assert!(saw_sof0 && saw_sos);
    }
}
