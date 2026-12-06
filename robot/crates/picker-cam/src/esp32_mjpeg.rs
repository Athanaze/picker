//! Async HTTP MJPEG stream client for front & rear ESP32-CAM corridor cameras.
//!
//! Uses `reqwest` with pure-Rust `rustls` (zero OpenSSL C deps) and publishes directly
//! into a drop-oldest `LatestFrameSlot`.

use std::sync::Arc;
use std::time::Duration;

use futures_util::StreamExt;
use picker_core::{monotonic_us, CapturedFrame};
use tokio::sync::oneshot;
use tokio::task::JoinHandle;
use tracing::{debug, info, warn};

use crate::slot::{LatestFrameSlot, TRANSPORT_ESP32_HTTP};

const MAX_MJPEG_FRAME_BYTES: usize = 2 * 1024 * 1024;

/// Incremental JPEG SOI (`0xFF 0xD8`) -> EOI (`0xFF 0xD9`) extractor for multipart HTTP MJPEG streams.
#[derive(Default)]
pub struct MjpegStreamParser {
    buf: Vec<u8>,
}

impl MjpegStreamParser {
    pub fn new() -> Self {
        Self {
            buf: Vec::with_capacity(64 * 1024),
        }
    }

    /// Feeds an arbitrary TCP chunk and invokes `on_jpeg` for every complete JPEG frame found.
    pub fn feed<F>(&mut self, chunk: &[u8], mut on_jpeg: F)
    where
        F: FnMut(Vec<u8>),
    {
        self.buf.extend_from_slice(chunk);

        loop {
            let Some(soi) = find_marker(&self.buf, 0, 0xFF, 0xD8) else {
                // Keep final 0xFF byte if chunk ended right before 0xD8.
                if self.buf.last() == Some(&0xFF) {
                    self.buf.clear();
                    self.buf.push(0xFF);
                } else {
                    self.buf.clear();
                }
                break;
            };

            if soi > 0 {
                self.buf.drain(..soi);
            }

            if self.buf.len() > MAX_MJPEG_FRAME_BYTES {
                // Corrupt or runaway stream without EOI — drop and resync.
                self.buf.clear();
                break;
            }

            if let Some(eoi) = find_marker(&self.buf, 2, 0xFF, 0xD9) {
                let end = eoi + 2;
                let frame = self.buf[..end].to_vec();
                self.buf.drain(..end);
                on_jpeg(frame);
            } else {
                break;
            }
        }
    }
}

fn find_marker(haystack: &[u8], start: usize, a: u8, b: u8) -> Option<usize> {
    if haystack.len() < start + 2 {
        return None;
    }
    let mut i = start;
    while i + 1 < haystack.len() {
        if haystack[i] == a && haystack[i + 1] == b {
            return Some(i);
        }
        i += 1;
    }
    None
}

#[derive(Debug, Clone)]
pub struct Esp32MjpegConfig {
    pub name: String,
    pub stream_url: String,
    pub width: u32,
    pub height: u32,
    pub reconnect_delay: Duration,
}

impl Esp32MjpegConfig {
    pub fn new(name: impl Into<String>, stream_url: impl Into<String>) -> Self {
        Self {
            name: name.into(),
            stream_url: stream_url.into(),
            width: 640,
            height: 480,
            reconnect_delay: Duration::from_millis(500),
        }
    }
}

/// Running handle for an async ESP32-CAM HTTP MJPEG consumer task.
pub struct Esp32MjpegHandle {
    shutdown_tx: Option<oneshot::Sender<()>>,
    slot: Arc<LatestFrameSlot>,
    task: JoinHandle<()>,
}

impl Esp32MjpegHandle {
    pub fn spawn(cfg: Esp32MjpegConfig, slot: Arc<LatestFrameSlot>) -> Self {
        slot.set_transport(TRANSPORT_ESP32_HTTP);
        let (tx, rx) = oneshot::channel();
        let slot_t = Arc::clone(&slot);
        let task = tokio::spawn(esp32_mjpeg_loop(cfg, slot_t, rx));
        Self {
            shutdown_tx: Some(tx),
            slot,
            task,
        }
    }

    pub fn slot(&self) -> &Arc<LatestFrameSlot> {
        &self.slot
    }

    pub fn abort(mut self) {
        if let Some(tx) = self.shutdown_tx.take() {
            let _ = tx.send(());
        }
        self.task.abort();
    }
}

async fn esp32_mjpeg_loop(
    cfg: Esp32MjpegConfig,
    slot: Arc<LatestFrameSlot>,
    mut shutdown_rx: oneshot::Receiver<()>,
) {
    let client = match reqwest::Client::builder()
        .connect_timeout(Duration::from_secs(3))
        .build()
    {
        Ok(c) => c,
        Err(err) => {
            warn!(camera = %cfg.name, error = %err, "failed to construct reqwest rustls client");
            return;
        }
    };

    let mut seq = 0u64;
    let mut parser = MjpegStreamParser::new();

    loop {
        tokio::select! {
            _ = &mut shutdown_rx => break,
            resp = client.get(&cfg.stream_url).send() => {
                match resp {
                    Ok(r) if r.status().is_success() => {
                        info!(camera = %cfg.name, url = %cfg.stream_url, "ESP32-CAM MJPEG connected");
                        slot.set_online(true);
                        let mut stream = r.bytes_stream();
                        loop {
                            tokio::select! {
                                _ = &mut shutdown_rx => {
                                    slot.set_online(false);
                                    return;
                                }
                                chunk = stream.next() => {
                                    match chunk {
                                        Some(Ok(bytes)) => {
                                            parser.feed(&bytes, |jpeg| {
                                                seq = seq.wrapping_add(1);
                                                slot.publish(CapturedFrame {
                                                    jpeg: Arc::new(jpeg),
                                                    seq,
                                                    capture_us: monotonic_us(),
                                                    width: cfg.width,
                                                    height: cfg.height,
                                                });
                                            });
                                        }
                                        Some(Err(err)) => {
                                            warn!(camera = %cfg.name, error = %err, "ESP32-CAM stream chunk error");
                                            break;
                                        }
                                        None => {
                                            debug!(camera = %cfg.name, "ESP32-CAM stream ended; reconnecting");
                                            break;
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Ok(r) => {
                        debug!(camera = %cfg.name, status = %r.status(), "ESP32-CAM HTTP non-success");
                    }
                    Err(err) => {
                        debug!(camera = %cfg.name, error = %err, "ESP32-CAM connect failed; retrying");
                    }
                }
            }
        }

        slot.set_online(false);
        tokio::select! {
            _ = &mut shutdown_rx => break,
            _ = tokio::time::sleep(cfg.reconnect_delay) => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mock::build_valid_test_jpeg;

    #[test]
    fn parses_multipart_mjpeg_stream_across_arbitrary_chunks() {
        let j1 = build_valid_test_jpeg("front", 1);
        let j2 = build_valid_test_jpeg("front", 2);

        let mut body = Vec::new();
        body.extend_from_slice(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n");
        body.extend_from_slice(&j1);
        body.extend_from_slice(b"\r\n--frame\r\nContent-Type: image/jpeg\r\n\r\n");
        body.extend_from_slice(&j2);
        body.extend_from_slice(b"\r\n");

        let mut parser = MjpegStreamParser::new();
        let mut extracted = Vec::new();
        for chunk in body.chunks(17) {
            parser.feed(chunk, |f| extracted.push(f));
        }

        assert_eq!(extracted.len(), 2);
        assert_eq!(extracted[0], j1);
        assert_eq!(extracted[1], j2);
    }
}
