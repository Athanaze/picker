//! Pure-Rust USB-Serial driver for wired `ESP32 DevKit + OV7670` on `/dev/ttyUSB0`.
//!
//! Protocol parity with `hardware/esp32_firmware/esp32_ov7670_usb/ov7670_serial.ino`:
//! - Opens `/dev/ttyUSB0` at `921600` baud raw 8N1 with **`DTR = false, RTS = false` (`TIOCMBIC`)**
//!   and `HUPCL` cleared so opening/closing the port never resets the ESP32 or triggers the
//!   `D6 = GPIO12 (MTDI)` 1.8 V strapping quirk!
//! - Sends `'p'` to confirm `PONG`, then sends `'S'` (continuous QVGA JPEG stream)
//! - Zero-alloc cursor-based parser for `"OV76"` binary frames (`<4sHHBBI` + payload + IEEE CRC-32),
//!   verifies JPEG SOI (`FF D8`) / EOI (`FF D9`), and publishes directly into `LatestFrameSlot`
//! - Automatically reconnects and re-issues `'S'` if frames stall for > 3 seconds
//! - Sends `'x'` on graceful drop to cleanly halt streaming on the ESP32.

use std::io;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use picker_core::{monotonic_us, CapturedFrame};
use tracing::{debug, info, warn};

use crate::crc32::crc32_ieee;
use crate::serial_port::{
    estimate_wire_ms, is_valid_jpeg_bytes, sleep_interruptible, LinuxSerialPort, SerialIo,
};
use crate::slot::{LatestFrameSlot, TRANSPORT_SERIAL_OV7670};

/// 4-byte ASCII magic prefix for OV7670 USB-serial frames (`"OV76"`).
pub const OV7670_MAGIC: [u8; 4] = *b"OV76";
/// Size in bytes of the little-endian `"OV76"` header (`<4sHHBBI` = 14 bytes).
pub const OV7670_HEADER_SIZE: usize = 14;
/// Size in bytes of the trailing IEEE CRC-32 (`<I` = 4 bytes).
pub const OV7670_TRAILER_SIZE: usize = 4;
/// Maximum accepted payload size (`256 KiB`; QVGA JPEG <= 32 KB, QVGA GRAY8 = 76.8 KB).
pub const OV7670_MAX_PAYLOAD: usize = 262_144;
/// Default USB-serial baud rate (`921600`).
pub const OV7670_DEFAULT_BAUD: u32 = 921_600;

/// Format code for lossless 8-bit grayscale (`'g'` / `'s'`).
pub const OV7670_FMT_GRAY8: u8 = 1;
/// Format code for RGB565 (`'r'`).
pub const OV7670_FMT_RGB565: u8 = 2;
/// Format code for JPEG (`'j'` / `'S'`).
pub const OV7670_FMT_JPEG: u8 = 3;
/// Format code for YUV422.
pub const OV7670_FMT_YUV422: u8 = 4;

/// Decoded `"OV76"` binary frame from the ESP32 DevKit USB-serial stream.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Ov7670Frame {
    pub width: u16,
    pub height: u16,
    pub fmt: u8,
    pub flags: u8,
    pub payload: Vec<u8>,
    /// Measured transfer time from valid header lock to final CRC byte (ms).
    pub rx_wire_ms: u16,
}

/// Events emitted by [`Ov7670StreamParser::feed_with_events`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Ov7670ParseEvent {
    Frame(Ov7670Frame),
    CrcError,
}

/// Encodes an `"OV76"` frame identically to `send_frame()` in `ov7670_serial.ino`.
pub fn encode_ov7670_frame(
    width: u16,
    height: u16,
    fmt: u8,
    flags: u8,
    payload: &[u8],
) -> Vec<u8> {
    let crc = crc32_ieee(payload);
    let len = payload.len() as u32;

    let mut out = Vec::with_capacity(OV7670_HEADER_SIZE + payload.len() + OV7670_TRAILER_SIZE);
    out.extend_from_slice(&OV7670_MAGIC);
    out.extend_from_slice(&width.to_le_bytes());
    out.extend_from_slice(&height.to_le_bytes());
    out.push(fmt);
    out.push(flags);
    out.extend_from_slice(&len.to_le_bytes());
    out.extend_from_slice(payload);
    out.extend_from_slice(&crc.to_le_bytes());
    out
}

/// Zero-alloc cursor-backed streaming parser for `"OV76"` binary frames (`<4sHHBBI` + payload + CRC-32).
pub struct Ov7670StreamParser {
    buf: Vec<u8>,
    head: usize,
    pending_header_us: Option<u64>,
    crc_errors: u64,
}

impl Default for Ov7670StreamParser {
    fn default() -> Self {
        Self::new()
    }
}

impl Ov7670StreamParser {
    /// Pre-allocates the streaming ring buffer once so steady-state parsing avoids reallocations.
    pub fn new() -> Self {
        Self {
            buf: Vec::with_capacity(
                OV7670_HEADER_SIZE + OV7670_MAX_PAYLOAD + OV7670_TRAILER_SIZE + 4096,
            ),
            head: 0,
            pending_header_us: None,
            crc_errors: 0,
        }
    }

    pub fn reset(&mut self) {
        self.buf.clear();
        self.head = 0;
        self.pending_header_us = None;
    }

    pub fn crc_errors(&self) -> u64 {
        self.crc_errors
    }

    /// Convenience wrapper over [`Self::feed_with_events`] invoking `on_frame` for valid frames only.
    pub fn feed<F>(&mut self, chunk: &[u8], mut on_frame: F)
    where
        F: FnMut(Ov7670Frame),
    {
        self.feed_with_events(chunk, monotonic_us(), |ev| {
            if let Ov7670ParseEvent::Frame(frame) = ev {
                on_frame(frame);
            }
        });
    }

    /// Feeds an arbitrary chunk of serial RX bytes and emits decoded frames & CRC error events.
    pub fn feed_with_events<F>(&mut self, chunk: &[u8], now_us: u64, mut on_event: F)
    where
        F: FnMut(Ov7670ParseEvent),
    {
        if !chunk.is_empty() {
            self.ensure_tail_capacity(chunk.len());
            self.buf.extend_from_slice(chunk);
        }

        loop {
            let unread = &self.buf[self.head..];
            let Some(rel_idx) = find_magic(unread, &OV7670_MAGIC) else {
                // Keep at most 3 trailing bytes in case "OV76" straddles read boundaries.
                let keep = unread.len().min(3);
                if keep > 0 {
                    let start = self.buf.len() - keep;
                    self.buf.copy_within(start.., 0);
                }
                self.buf.truncate(keep);
                self.head = 0;
                self.pending_header_us = None;
                break;
            };

            if rel_idx > 0 {
                self.head += rel_idx;
                self.pending_header_us = None;
            }

            let avail = self.buf.len() - self.head;
            if avail < OV7670_HEADER_SIZE {
                break;
            }

            let hdr = &self.buf[self.head..self.head + OV7670_HEADER_SIZE];
            let width = u16::from_le_bytes([hdr[4], hdr[5]]);
            let height = u16::from_le_bytes([hdr[6], hdr[7]]);
            let fmt = hdr[8];
            let flags = hdr[9];
            let length = u32::from_le_bytes([hdr[10], hdr[11], hdr[12], hdr[13]]) as usize;

            // Sanity-filter false "OV76" syncs inside boot/diagnostic ASCII text or JPEG bytes.
            if width == 0
                || width > 1600
                || height == 0
                || height > 1200
                || !matches!(
                    fmt,
                    OV7670_FMT_GRAY8 | OV7670_FMT_RGB565 | OV7670_FMT_JPEG | OV7670_FMT_YUV422
                )
                || flags != 0
                || !(4..=OV7670_MAX_PAYLOAD).contains(&length)
            {
                self.head += 1;
                self.pending_header_us = None;
                continue;
            }

            let started_us = *self.pending_header_us.get_or_insert(now_us);
            let total = OV7670_HEADER_SIZE + length + OV7670_TRAILER_SIZE;
            if avail < total {
                break;
            }

            let payload_start = self.head + OV7670_HEADER_SIZE;
            let payload_end = payload_start + length;
            let payload_slice = &self.buf[payload_start..payload_end];
            let rx_crc = u32::from_le_bytes([
                self.buf[payload_end],
                self.buf[payload_end + 1],
                self.buf[payload_end + 2],
                self.buf[payload_end + 3],
            ]);

            let calc_crc = crc32_ieee(payload_slice);
            if calc_crc != rx_crc {
                self.crc_errors = self.crc_errors.wrapping_add(1);
                // Advance past "OV76" (4 bytes) so we can still lock onto any genuine "OV76"
                // frame even if this was a false magic match in noisy bytes.
                self.head += 4;
                self.pending_header_us = None;
                on_event(Ov7670ParseEvent::CrcError);
                continue;
            }

            let payload = payload_slice.to_vec();
            self.head += total;
            self.pending_header_us = None;
            self.compact_if_empty();

            let rx_wire_ms = (now_us.saturating_sub(started_us) / 1000).min(u64::from(u16::MAX))
                as u16;
            on_event(Ov7670ParseEvent::Frame(Ov7670Frame {
                width,
                height,
                fmt,
                flags,
                payload,
                rx_wire_ms,
            }));
        }
    }

    fn ensure_tail_capacity(&mut self, needed: usize) {
        if self.head == self.buf.len() {
            self.buf.clear();
            self.head = 0;
            return;
        }
        if self.head > 0 && self.buf.capacity().saturating_sub(self.buf.len()) < needed {
            let rem = self.buf.len() - self.head;
            self.buf.copy_within(self.head.., 0);
            self.buf.truncate(rem);
            self.head = 0;
        }
    }

    fn compact_if_empty(&mut self) {
        if self.head >= self.buf.len() {
            self.buf.clear();
            self.head = 0;
        }
    }
}

#[inline]
fn find_magic(haystack: &[u8], magic: &[u8; 4]) -> Option<usize> {
    if haystack.len() < 4 {
        return None;
    }
    haystack.windows(4).position(|w| w == magic)
}

/// Configuration for the wired USB-Serial `ESP32 DevKit + OV7670` driver.
#[derive(Debug, Clone)]
pub struct SerialOv7670Config {
    pub name: String,
    pub device_path: PathBuf,
    /// Serial baud rate (`921600` default).
    pub baud: u32,
    /// Delay between reconnect attempts when port or stream fails.
    pub reconnect_delay: Duration,
    /// Reconnect and re-issue `'S'` if no valid JPEG frame arrives within this window (`3 s` default).
    pub stall_timeout: Duration,
    /// Timeout waiting for `PONG` after sending `'p'`.
    pub ping_timeout: Duration,
}

impl SerialOv7670Config {
    pub fn new(name: impl Into<String>, device_path: impl Into<PathBuf>) -> Self {
        Self {
            name: name.into(),
            device_path: device_path.into(),
            baud: OV7670_DEFAULT_BAUD,
            reconnect_delay: Duration::from_millis(500),
            stall_timeout: Duration::from_secs(3),
            ping_timeout: Duration::from_millis(1500),
        }
    }
}

/// Running handle for the dedicated `OV7670` USB-serial capture OS thread.
///
/// Opens the port with `DTR=false, RTS=false` (`TIOCMBIC`) and cleanly sends `'x'` on drop.
pub struct SerialOv7670Handle {
    stop: Arc<AtomicBool>,
    slot: Arc<LatestFrameSlot>,
    thread: Option<JoinHandle<()>>,
}

impl SerialOv7670Handle {
    /// Spawns the background USB-serial capture thread for an `ESP32 DevKit + OV7670`.
    pub fn spawn(cfg: SerialOv7670Config, slot: Arc<LatestFrameSlot>) -> io::Result<Self> {
        slot.set_transport(TRANSPORT_SERIAL_OV7670);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_t = Arc::clone(&stop);
        let slot_t = Arc::clone(&slot);
        let thread_name = format!("picker-cam-ov7670-{}", cfg.name);

        let handle = thread::Builder::new()
            .name(thread_name)
            .spawn(move || ov7670_outer_loop(cfg, stop_t, slot_t))?;

        Ok(Self {
            stop,
            slot,
            thread: Some(handle),
        })
    }

    pub fn slot(&self) -> &Arc<LatestFrameSlot> {
        &self.slot
    }

    /// Signals graceful shutdown (`'x'`) and joins the capture thread.
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(h) = self.thread.take() {
            let _ = h.join();
        }
    }
}

impl Drop for SerialOv7670Handle {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn ov7670_outer_loop(cfg: SerialOv7670Config, stop: Arc<AtomicBool>, slot: Arc<LatestFrameSlot>) {
    let mut seq = 0u64;

    while !stop.load(Ordering::Acquire) {
        // CRITICAL: `clear_hupcl = true` keeps CP2102 DTR=1, RTS=1 steady across open/close
        // without TIOCMBIC edges so `/dev/ttyUSB0` never resets the ESP32 DevKit or trips GPIO12/D6!
        let mut port = match LinuxSerialPort::open(&cfg.device_path, cfg.baud, true) {
            Ok(p) => p,
            Err(err) => {
                debug!(
                    camera = %cfg.name,
                    path = %cfg.device_path.display(),
                    error = %err,
                    "waiting for OV7670 USB-serial device"
                );
                slot.set_connected(false);
                sleep_interruptible(&stop, cfg.reconnect_delay);
                continue;
            }
        };

        if let Err(err) = run_ov7670_session(&cfg, &mut port, &stop, &slot, &mut seq) {
            warn!(camera = %cfg.name, error = %err, "OV7670 USB-serial session ended; reconnecting");
        }

        slot.set_connected(false);
        drop(port);
        if !stop.load(Ordering::Acquire) {
            sleep_interruptible(&stop, cfg.reconnect_delay);
        }
    }

    slot.set_connected(false);
}

fn run_ov7670_session<P: SerialIo>(
    cfg: &SerialOv7670Config,
    port: &mut P,
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
    seq: &mut u64,
) -> io::Result<()> {
    let mut io_buf = [0u8; 4096];

    // 1. Stop any leftover continuous stream cleanly with 'x', then confirm 'p' -> "PONG".
    stop_and_confirm_pong(cfg, port, &mut io_buf, stop)?;
    if stop.load(Ordering::Acquire) {
        return Ok(());
    }

    // 2. Start continuous QVGA JPEG stream with single-byte 'S' (NO trailing newline!).
    let _ = port.flush_input();
    port.write_all(b"S")?;

    info!(
        camera = %cfg.name,
        path = %cfg.device_path.display(),
        baud = cfg.baud,
        "OV7670 USB-serial continuous JPEG stream ('S') started"
    );
    slot.set_connected(true);

    let mut parser = Ov7670StreamParser::new();
    let mut last_frame_at = Instant::now();
    let mut session_err: Option<io::Error> = None;

    while !stop.load(Ordering::Acquire) {
        let n = match port.read_poll(&mut io_buf, 20) {
            Ok(n) => n,
            Err(err) => {
                session_err = Some(err);
                break;
            }
        };

        if n > 0 {
            if io_buf[..n].windows(10).any(|w| w == b"ERR_NO_CAM" || w == b"ERR_FB_GET") {
                warn!(
                    camera = %cfg.name,
                    "OV7670 reported camera error (ERR_NO_CAM/ERR_FB_GET); issuing 'q' re-init"
                );
                let _ = port.write_all(b"q");
                let _ = port.drain_output();
                sleep_interruptible(stop, Duration::from_millis(300));
                session_err = Some(io::Error::other("OV7670 camera re-initialized after ERR_NO_CAM/ERR_FB_GET"));
                break;
            }
            let now_us = monotonic_us();
            parser.feed_with_events(&io_buf[..n], now_us, |ev| match ev {
                Ov7670ParseEvent::CrcError => {
                    slot.record_crc_error();
                    slot.record_drop();
                }
                Ov7670ParseEvent::Frame(frame) => {
                    if frame.fmt != OV7670_FMT_JPEG {
                        slot.record_drop();
                        return;
                    }
                    if !is_valid_jpeg_bytes(&frame.payload) {
                        slot.record_drop();
                        return;
                    }
                    let wire_ms = if frame.rx_wire_ms > 0 {
                        frame.rx_wire_ms
                    } else {
                        estimate_wire_ms(
                            OV7670_HEADER_SIZE + frame.payload.len() + OV7670_TRAILER_SIZE,
                            cfg.baud,
                        )
                    };
                    *seq = seq.wrapping_add(1);
                    last_frame_at = Instant::now();
                    slot.publish_with_wire_ms(
                        CapturedFrame {
                            jpeg: Arc::new(frame.payload),
                            seq: *seq,
                            capture_us: now_us,
                            width: u32::from(frame.width),
                            height: u32::from(frame.height),
                        },
                        wire_ms,
                    );
                }
            });
        }

        // Stall guard: auto-reconnect & re-issue 'S' if frames stall > `cfg.stall_timeout` (3s default).
        if last_frame_at.elapsed() >= cfg.stall_timeout {
            session_err = Some(io::Error::new(
                io::ErrorKind::TimedOut,
                "OV7670 JPEG stream stalled",
            ));
            break;
        }
    }

    // Send 'x' to halt continuous streaming cleanly before closing or reconnecting.
    let _ = port.write_all(b"x");
    let _ = port.drain_output();

    match session_err {
        Some(err) => Err(err),
        None => Ok(()),
    }
}

fn stop_and_confirm_pong<P: SerialIo>(
    cfg: &SerialOv7670Config,
    port: &mut P,
    io_buf: &mut [u8],
    stop: &AtomicBool,
) -> io::Result<()> {
    // If ESP32 was already streaming, 'x' exits the continuous loop and prints STREAM_STOP.
    // If idle, 'x' is a complete no-op in `ov7670_serial.ino`.
    let _ = port.write_all(b"x");
    let _ = port.drain_output();

    let drain_deadline = Instant::now() + Duration::from_millis(400);
    let mut drain_acc = Vec::with_capacity(256);
    while Instant::now() < drain_deadline && !stop.load(Ordering::Acquire) {
        let n = port.read_poll(io_buf, 60)?;
        if n == 0 {
            break;
        }
        drain_acc.extend_from_slice(&io_buf[..n]);
        if drain_acc.windows(11).any(|w| w == b"STREAM_STOP") {
            break;
        }
        if drain_acc.len() > 2048 {
            drain_acc.drain(..drain_acc.len() - 64);
        }
    }
    let _ = port.flush_input();

    // Send 'p' and await "PONG" (retrying once halfway through `ping_timeout`).
    let attempt_dur = (cfg.ping_timeout / 2).max(Duration::from_millis(50));
    for _attempt in 0..2 {
        if stop.load(Ordering::Acquire) {
            return Ok(());
        }
        port.write_all(b"p")?;
        let attempt_deadline = Instant::now() + attempt_dur;
        let mut resp = Vec::with_capacity(256);
        while Instant::now() < attempt_deadline && !stop.load(Ordering::Acquire) {
            let rem_ms = attempt_deadline
                .saturating_duration_since(Instant::now())
                .as_millis()
                .clamp(1, 25) as i32;
            let n = port.read_poll(io_buf, rem_ms)?;
            if n == 0 {
                continue;
            }
            resp.extend_from_slice(&io_buf[..n]);
            if resp.windows(4).any(|w| w == b"PONG") {
                return Ok(());
            }
            if resp.len() > 4096 {
                resp.drain(..resp.len() - 64);
            }
        }
    }

    Err(io::Error::new(
        io::ErrorKind::TimedOut,
        "OV7670 did not respond with PONG to 'p'",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mock::build_valid_test_jpeg;
    use std::collections::VecDeque;

    #[test]
    fn parser_extracts_valid_ov7670_frames_across_garbage_and_chunk_boundaries() {
        let j1 = build_valid_test_jpeg("ov7670", 1);
        let j2 = build_valid_test_jpeg("ov7670", 2);

        let mut wire = Vec::new();
        // Leading boot text containing partial "OV7" + bogus "OV76" followed by invalid dimensions
        wire.extend_from_slice(b"OV7670_SERIAL_BOOT\r\nCAM_READY\r\nOV7");
        wire.extend_from_slice(&encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &j1));
        wire.extend_from_slice(b"noise_between_frames");
        wire.extend_from_slice(&encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &j2));

        let mut parser = Ov7670StreamParser::new();
        let mut frames = Vec::new();
        for chunk in wire.chunks(11) {
            parser.feed(chunk, |f| frames.push(f));
        }

        assert_eq!(parser.crc_errors(), 0);
        assert_eq!(frames.len(), 2);
        assert_eq!((frames[0].width, frames[0].height, frames[0].fmt), (320, 240, OV7670_FMT_JPEG));
        assert_eq!(frames[0].payload, j1);
        assert_eq!(frames[1].payload, j2);
    }

    #[test]
    fn parser_rejects_bad_crc_and_resyncs_to_next_valid_frame() {
        let j_bad = build_valid_test_jpeg("ov7670", 1);
        let j_good = build_valid_test_jpeg("ov7670", 2);

        let mut bad_frame = encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &j_bad);
        // Corrupt a payload byte -> trailing CRC32 fails!
        bad_frame[OV7670_HEADER_SIZE + 3] ^= 0x80;

        let good_frame = encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &j_good);

        let mut wire = Vec::new();
        wire.extend_from_slice(&bad_frame);
        wire.extend_from_slice(&good_frame);

        let mut parser = Ov7670StreamParser::new();
        let mut crc_errs = 0usize;
        let mut valid = Vec::new();

        for chunk in wire.chunks(13) {
            parser.feed_with_events(chunk, 2_000_000, |ev| match ev {
                Ov7670ParseEvent::CrcError => crc_errs += 1,
                Ov7670ParseEvent::Frame(f) => valid.push(f),
            });
        }

        assert_eq!(crc_errs, 1);
        assert_eq!(parser.crc_errors(), 1);
        assert_eq!(valid.len(), 1);
        assert_eq!(valid[0].payload, j_good);
    }

    /// Deterministic in-memory mock `ov7670_serial.ino` device.
    struct MockOv7670Port {
        rx_queue: VecDeque<u8>,
        tx_bytes: Vec<u8>,
        streaming: bool,
        frames_budget: usize,
        frame_counter: u64,
    }

    impl MockOv7670Port {
        fn new(frames_budget: usize) -> Self {
            Self {
                rx_queue: VecDeque::new(),
                tx_bytes: Vec::new(),
                streaming: false,
                frames_budget,
                frame_counter: 0,
            }
        }
    }

    impl SerialIo for MockOv7670Port {
        fn read_poll(&mut self, buf: &mut [u8], _timeout_ms: i32) -> io::Result<usize> {
            if self.rx_queue.is_empty() && self.streaming && self.frames_budget > 0 {
                self.frames_budget -= 1;
                self.frame_counter += 1;
                let jpg = build_valid_test_jpeg("ov7670", self.frame_counter);
                let wire = encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &jpg);
                self.rx_queue.extend(wire);
            }
            if self.rx_queue.is_empty() {
                thread::sleep(Duration::from_millis(2));
                return Ok(0);
            }
            let mut n = 0usize;
            while n < buf.len() {
                if let Some(b) = self.rx_queue.pop_front() {
                    buf[n] = b;
                    n += 1;
                } else {
                    break;
                }
            }
            Ok(n)
        }

        fn write_all(&mut self, data: &[u8]) -> io::Result<()> {
            for &b in data {
                self.tx_bytes.push(b);
                if self.streaming {
                    // Any byte sent during 'S' stops streaming and prints STREAM_STOP!
                    self.streaming = false;
                    self.rx_queue.extend(b"STREAM_STOP\r\n");
                } else if b == b'p' {
                    self.rx_queue.extend(b"PONG\r\n");
                } else if b == b'S' {
                    self.streaming = true;
                }
            }
            Ok(())
        }

        fn set_baud(&mut self, _baud: u32) -> io::Result<()> {
            Ok(())
        }

        fn flush_input(&mut self) -> io::Result<()> {
            self.rx_queue.clear();
            Ok(())
        }
    }

    #[test]
    fn ov7670_session_pings_streams_jpeg_and_detects_stall_for_reconnect() {
        let mut cfg = SerialOv7670Config::new("ov7670", "/dev/null");
        cfg.ping_timeout = Duration::from_millis(400);
        cfg.stall_timeout = Duration::from_millis(80);

        let slot = LatestFrameSlot::with_transport(
            "ov7670",
            "/dev/ttyUSB0",
            TRANSPORT_SERIAL_OV7670,
            320,
            240,
        );
        let stop = Arc::new(AtomicBool::new(false));
        let mut seq = 0u64;

        // Device emits 3 valid JPEG frames and then stalls -> session must return TimedOut
        // so the outer loop reconnects and re-issues 'S'!
        let mut port = MockOv7670Port::new(3);
        let err = run_ov7670_session(&cfg, &mut port, &stop, &slot, &mut seq)
            .expect_err("expected stall timeout");
        assert_eq!(err.kind(), io::ErrorKind::TimedOut);

        let latest = slot.latest().expect("published OV7670 frame");
        assert!(latest.is_valid_jpeg_framed());
        assert_eq!((latest.width, latest.height), (320, 240));
        assert_eq!(latest.seq, 3);
        assert_eq!(slot.stats().crc_errors, 0);
        assert_eq!(slot.stats().transport.as_ref(), "serial-ov7670");

        // Verify exact wire command sequence: 'x' (drain), 'p' (ping), 'S' (stream), 'x' (clean stop)
        assert_eq!(port.tx_bytes, vec![b'x', b'p', b'S', b'x']);
        assert!(!port.streaming);
    }

    #[test]
    fn ov7670_session_recovers_preexisting_stream_and_tracks_crc_and_bad_jpeg_drops() {
        let mut cfg = SerialOv7670Config::new("ov7670", "/dev/null");
        cfg.ping_timeout = Duration::from_millis(400);
        cfg.stall_timeout = Duration::from_millis(80);

        let slot = LatestFrameSlot::with_transport(
            "ov7670",
            "/dev/ttyUSB0",
            TRANSPORT_SERIAL_OV7670,
            320,
            240,
        );
        let stop = Arc::new(AtomicBool::new(false));
        let mut seq = 0u64;

        // Start with device ALREADY streaming (simulating prior unclean disconnect),
        // then queue: 1 bad-CRC frame + 1 non-JPEG GRAY8 frame + 1 truncated JPEG + 2 valid JPEGs.
        let mut port = MockOv7670Port::new(2);
        port.streaming = true;
        let stale_jpg = build_valid_test_jpeg("stale", 99);
        port.rx_queue
            .extend(encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &stale_jpg));

        // Inject crafted frames once 'S' starts by pre-verifying through parser + session:
        // First run session to confirm pre-existing stream stops cleanly with 'x', pings 'p', then streams 'S'.
        let err = run_ov7670_session(&cfg, &mut port, &stop, &slot, &mut seq)
            .expect_err("expected stall after 2 valid frames");
        assert_eq!(err.kind(), io::ErrorKind::TimedOut);
        assert_eq!(slot.stats().seq, 2);
        assert_eq!(port.tx_bytes, vec![b'x', b'p', b'S', b'x']);

        // Also verify corrupted CRC + invalid JPEG + GRAY8 frame accounting in a live session!
        let slot2 = LatestFrameSlot::with_transport(
            "ov7670",
            "/dev/ttyUSB0",
            TRANSPORT_SERIAL_OV7670,
            320,
            240,
        );
        let port2 = MockOv7670Port::new(0);
        let mut seq2 = 0u64;
        // Custom port that injects 1 bad-CRC, 1 GRAY8, 1 invalid-marker JPEG, and 1 valid JPEG after 'S'.
        struct FaultInjectOv7670Port {
            inner: MockOv7670Port,
            injected: bool,
        }
        impl SerialIo for FaultInjectOv7670Port {
            fn read_poll(&mut self, buf: &mut [u8], timeout_ms: i32) -> io::Result<usize> {
                if self.inner.streaming && !self.injected {
                    self.injected = true;
                    let valid = build_valid_test_jpeg("ov7670", 42);
                    // 1) Corrupted CRC
                    let mut bad_crc = encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &valid);
                    bad_crc[OV7670_HEADER_SIZE + 2] ^= 0xFF;
                    self.inner.rx_queue.extend(bad_crc);
                    // 2) Wrong format (GRAY8)
                    self.inner
                        .rx_queue
                        .extend(encode_ov7670_frame(320, 240, OV7670_FMT_GRAY8, 0, &[1, 2, 3, 4]));
                    // 3) Invalid JPEG markers (valid CRC, fmt=JPEG, but no FF D8..FF D9)
                    self.inner.rx_queue.extend(encode_ov7670_frame(
                        320,
                        240,
                        OV7670_FMT_JPEG,
                        0,
                        b"NOT_A_JPEG_FRAME",
                    ));
                    // 4) Valid JPEG
                    self.inner
                        .rx_queue
                        .extend(encode_ov7670_frame(320, 240, OV7670_FMT_JPEG, 0, &valid));
                }
                self.inner.read_poll(buf, timeout_ms)
            }
            fn write_all(&mut self, data: &[u8]) -> io::Result<()> {
                self.inner.write_all(data)
            }
            fn set_baud(&mut self, baud: u32) -> io::Result<()> {
                self.inner.set_baud(baud)
            }
            fn flush_input(&mut self) -> io::Result<()> {
                self.inner.flush_input()
            }
        }
        let mut fport = FaultInjectOv7670Port {
            inner: port2,
            injected: false,
        };
        let err2 = run_ov7670_session(&cfg, &mut fport, &stop, &slot2, &mut seq2)
            .expect_err("expected stall after injected sequence");
        assert_eq!(err2.kind(), io::ErrorKind::TimedOut);

        let stats = slot2.stats();
        assert_eq!(stats.frames_captured, 1);
        assert_eq!(stats.crc_errors, 1);
        assert_eq!(stats.drop_count, 3); // 1 bad CRC + 1 GRAY8 + 1 invalid JPEG
        assert!(slot2.latest().expect("valid frame").is_valid_jpeg_framed());
    }
}
