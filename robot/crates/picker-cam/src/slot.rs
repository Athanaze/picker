//! Zero-queuing latest-frame-only slot (`watch`-backed) and multi-camera registry.
//!
//! Producers continuously overwrite the single active `Arc<Vec<u8>>` slot so slow HTTP
//! or LLM consumers NEVER build up stale frame queues.

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, RwLock};

use picker_core::CapturedFrame;
use serde::{Deserialize, Serialize};
use tokio::sync::watch;

/// Serializable per-camera capture health & latency statistics.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct CameraStats {
    pub name: String,
    pub source: String,
    pub online: bool,
    pub width: u32,
    pub height: u32,
    pub frames_captured: u64,
    pub frames_overwritten: u64,
    pub last_seq: u64,
    pub last_capture_us: u64,
    pub last_frame_bytes: u64,
}

/// Lock-free / zero-queue latest-frame-only camera slot.
pub struct LatestFrameSlot {
    name: String,
    source: String,
    tx: watch::Sender<Option<CapturedFrame>>,
    rx: watch::Receiver<Option<CapturedFrame>>,
    online: AtomicBool,
    width: AtomicU32,
    height: AtomicU32,
    frames_captured: AtomicU64,
    frames_consumed: AtomicU64,
    frames_overwritten: AtomicU64,
    last_seq: AtomicU64,
    last_capture_us: AtomicU64,
    last_frame_bytes: AtomicU64,
    unseen_since_last_read: AtomicBool,
}

impl LatestFrameSlot {
    pub fn new(name: impl Into<String>, source: impl Into<String>, width: u32, height: u32) -> Arc<Self> {
        let (tx, rx) = watch::channel(None);
        Arc::new(Self {
            name: name.into(),
            source: source.into(),
            tx,
            rx,
            online: AtomicBool::new(false),
            width: AtomicU32::new(width),
            height: AtomicU32::new(height),
            frames_captured: AtomicU64::new(0),
            frames_consumed: AtomicU64::new(0),
            frames_overwritten: AtomicU64::new(0),
            last_seq: AtomicU64::new(0),
            last_capture_us: AtomicU64::new(0),
            last_frame_bytes: AtomicU64::new(0),
            unseen_since_last_read: AtomicBool::new(false),
        })
    }

    pub fn name(&self) -> &str {
        &self.name
    }

    pub fn set_online(&self, online: bool) {
        self.online.store(online, Ordering::Release);
    }

    /// Publishes a new frame, immediately replacing and dropping any unconsumed previous frame.
    pub fn publish(&self, frame: CapturedFrame) {
        let was_unseen = self.unseen_since_last_read.swap(true, Ordering::AcqRel);
        if was_unseen {
            self.frames_overwritten.fetch_add(1, Ordering::Relaxed);
        }
        self.width.store(frame.width, Ordering::Relaxed);
        self.height.store(frame.height, Ordering::Relaxed);
        self.last_seq.store(frame.seq, Ordering::Release);
        self.last_capture_us.store(frame.capture_us, Ordering::Release);
        self.last_frame_bytes
            .store(frame.jpeg.len() as u64, Ordering::Relaxed);
        self.frames_captured.fetch_add(1, Ordering::Relaxed);
        self.online.store(true, Ordering::Release);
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

    /// Subscribes to live latest-frame updates (e.g. for `/cameras/{name}/stream.mjpg`).
    pub fn subscribe(&self) -> watch::Receiver<Option<CapturedFrame>> {
        self.rx.clone()
    }

    pub fn stats(&self) -> CameraStats {
        CameraStats {
            name: self.name.clone(),
            source: self.source.clone(),
            online: self.online.load(Ordering::Acquire),
            width: self.width.load(Ordering::Relaxed),
            height: self.height.load(Ordering::Relaxed),
            frames_captured: self.frames_captured.load(Ordering::Relaxed),
            frames_overwritten: self.frames_overwritten.load(Ordering::Relaxed),
            last_seq: self.last_seq.load(Ordering::Acquire),
            last_capture_us: self.last_capture_us.load(Ordering::Acquire),
            last_frame_bytes: self.last_frame_bytes.load(Ordering::Relaxed),
        }
    }
}

/// Thread-safe registry of all active V4L2, ESP32-CAM, and mock camera slots.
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
        let slot = LatestFrameSlot::new("cam0", "mock", 640, 480);
        assert!(slot.latest().is_none());

        // Producer pushes 50 frames while consumer is busy.
        let mut first_weak = None;
        for seq in 1..=50u64 {
            let buf = Arc::new(vec![0xFF, 0xD8, (seq & 0xFF) as u8, 0xFF, 0xD9]);
            if seq == 1 {
                first_weak = Some(Arc::downgrade(&buf));
            }
            slot.publish(CapturedFrame {
                jpeg: buf,
                seq,
                capture_us: seq * 33_000,
                width: 640,
                height: 480,
            });
        }

        // Frame #1 was dropped immediately — zero queued backlog!
        assert!(first_weak.unwrap().upgrade().is_none());

        // Consumer immediately gets frame #50, NOT frame #1!
        let latest = slot.latest().expect("latest frame");
        assert_eq!(latest.seq, 50);
        let stats = slot.stats();
        assert_eq!(stats.frames_captured, 50);
        assert_eq!(stats.frames_overwritten, 49);
    }
}
