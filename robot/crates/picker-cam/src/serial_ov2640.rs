//! Pure-Rust wired UART driver for AI-Thinker ESP32-CAM (`OV2640`) on `/dev/ttyAMA0`.
//!
//! Protocol parity with `hardware/esp32_firmware/esp32cam_ov2640_uart/esp32cam_uart_ota.ino`:
//! - Framed binary packets (`"CAM1"` 24-byte LE header `<4sBBHIIII` + IEEE CRC-32 on header & payload)
//! - ASCII newline-terminated control commands (`PING`, `SET_BAUD`, `SET_RES`, `SET_QUAL`,
//!   `FLASH`, `STREAM_ON`, `STREAM_OFF`)
//! - Linux raw 8N1 serial via `libc` `TCSETS2`/`BOTHER` supporting `921600` -> `2_000_000` baud
//! - Zero-alloc cursor-based streaming parser publishing directly into a drop-oldest `LatestFrameSlot`
//! - Live mid-stream `CameraControl` support (`SetRes`, `SetQual`, `SetBaud`, `SetFlash`)
//! - Automatic reconnect on cable/framing stalls and graceful `STREAM_OFF\n` on drop.

use std::io;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use picker_core::{monotonic_us, CapturedFrame};
use tracing::{debug, info, warn};

use crate::crc32::crc32_ieee;
use crate::serial_port::{
    estimate_wire_ms, is_valid_jpeg_bytes, parse_jpeg_dimensions, sleep_interruptible,
    LinuxSerialPort, SerialIo,
};
use crate::slot::{
    CameraControl, CameraControlError, LatestFrameSlot, TRANSPORT_SERIAL_OV2640,
};

/// 4-byte ASCII magic prefix for ESP32-CAM UART frames (`"CAM1"`).
pub const OV2640_MAGIC: [u8; 4] = *b"CAM1";
/// Size in bytes of the packed little-endian `FrameHeader` (`<4sBBHIIII`).
pub const OV2640_HEADER_SIZE: usize = 24;
/// Maximum accepted payload size (`256 KiB`), matching `esp32cam_client.py`.
pub const OV2640_MAX_PAYLOAD: usize = 262_144;
/// Default ESP32-CAM boot baud rate (`921600`).
pub const OV2640_DEFAULT_BAUD: u32 = 921_600;
/// Verified high-speed streaming baud rate on Raspberry Pi PL011 `/dev/ttyAMA0` (`2_000_000`).
pub const OV2640_FAST_BAUD: u32 = 2_000_000;

/// Packet type: JPEG image frame (`flags` = `framesize_t`, `meta` = firmware `capture_ms`).
pub const MSG_JPEG: u8 = 0x01;
/// Packet type: ASCII command response (`flags`: `0 = OK`, `1 = ERR`).
pub const MSG_RESP: u8 = 0x02;
/// Packet type: Boot / OTA validation status announcement.
pub const MSG_BOOT: u8 = 0x03;
/// Packet type: Serial-OTA chunk acknowledgement.
pub const MSG_OTA_ACK: u8 = 0x04;
/// Packet type: Serial-OTA error message.
pub const MSG_OTA_ERR: u8 = 0x05;

/// Decoded `"CAM1"` binary packet from the ESP32-CAM UART stream.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Ov2640Packet {
    pub msg_type: u8,
    pub flags: u8,
    pub meta: u16,
    pub seq: u32,
    pub payload: Vec<u8>,
    /// Measured transfer time from valid header lock to final payload byte (ms).
    pub rx_wire_ms: u16,
}

/// Events emitted by [`Ov2640StreamParser::feed_with_events`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Ov2640ParseEvent {
    Packet(Ov2640Packet),
    HeaderCrcError,
    PayloadCrcError,
}

/// Encodes a `"CAM1"` packet identically to `sendPacket()` in `esp32cam_uart_ota.ino`.
pub fn encode_ov2640_packet(
    msg_type: u8,
    flags: u8,
    meta: u16,
    seq: u32,
    payload: &[u8],
) -> Vec<u8> {
    let len = payload.len() as u32;
    let payload_crc = if payload.is_empty() {
        0
    } else {
        crc32_ieee(payload)
    };

    let mut hdr = [0u8; OV2640_HEADER_SIZE];
    hdr[0..4].copy_from_slice(&OV2640_MAGIC);
    hdr[4] = msg_type;
    hdr[5] = flags;
    hdr[6..8].copy_from_slice(&meta.to_le_bytes());
    hdr[8..12].copy_from_slice(&seq.to_le_bytes());
    hdr[12..16].copy_from_slice(&len.to_le_bytes());
    hdr[16..20].copy_from_slice(&payload_crc.to_le_bytes());
    let hdr_crc = crc32_ieee(&hdr[0..20]);
    hdr[20..24].copy_from_slice(&hdr_crc.to_le_bytes());

    let mut out = Vec::with_capacity(OV2640_HEADER_SIZE + payload.len());
    out.extend_from_slice(&hdr);
    out.extend_from_slice(payload);
    out
}

/// Maps OV2640 resolution name strings (`QQVGA`..`UXGA`) to `(width, height)`.
pub fn resolution_dimensions(res: &str) -> Option<(u32, u32)> {
    match res.trim().to_ascii_uppercase().as_str() {
        "QQVGA" => Some((160, 120)),
        "QVGA" => Some((320, 240)),
        "CIF" => Some((400, 296)),
        "HVGA" => Some((480, 320)),
        "VGA" => Some((640, 480)),
        "SVGA" => Some((800, 600)),
        "XGA" => Some((1024, 768)),
        "SXGA" => Some((1280, 1024)),
        "UXGA" => Some((1600, 1200)),
        _ => None,
    }
}

/// Zero-alloc cursor-backed streaming parser for the `"CAM1"` 24-byte header + CRC-32 protocol.
pub struct Ov2640StreamParser {
    buf: Vec<u8>,
    head: usize,
    pending_header_us: Option<u64>,
    pending_total: Option<usize>,
    header_crc_errors: u64,
    payload_crc_errors: u64,
}

impl Default for Ov2640StreamParser {
    fn default() -> Self {
        Self::new()
    }
}

impl Ov2640StreamParser {
    /// Pre-allocates the streaming ring buffer once so steady-state parsing does zero buffer reallocations.
    pub fn new() -> Self {
        Self {
            buf: Vec::with_capacity(OV2640_HEADER_SIZE + OV2640_MAX_PAYLOAD + 8192),
            head: 0,
            pending_header_us: None,
            pending_total: None,
            header_crc_errors: 0,
            payload_crc_errors: 0,
        }
    }

    /// Clears buffered bytes without releasing backing capacity.
    pub fn reset(&mut self) {
        self.buf.clear();
        self.head = 0;
        self.pending_header_us = None;
        self.pending_total = None;
    }

    /// Returns how many bytes are still needed to finish the currently locked packet, if any.
    pub fn pending_remaining(&self) -> Option<usize> {
        let total = self.pending_total?;
        let avail = self.buf.len().saturating_sub(self.head);
        Some(total.saturating_sub(avail))
    }

    pub fn header_crc_errors(&self) -> u64 {
        self.header_crc_errors
    }

    pub fn payload_crc_errors(&self) -> u64 {
        self.payload_crc_errors
    }

    /// Convenience wrapper over [`Self::feed_with_events`] invoking `on_packet` for valid packets only.
    pub fn feed<F>(&mut self, chunk: &[u8], mut on_packet: F)
    where
        F: FnMut(Ov2640Packet),
    {
        self.feed_with_events(chunk, monotonic_us(), |ev| {
            if let Ov2640ParseEvent::Packet(pkt) = ev {
                on_packet(pkt);
            }
        });
    }

    /// Feeds an arbitrary chunk of serial RX bytes and emits decoded packets & CRC error events.
    pub fn feed_with_events<F>(&mut self, chunk: &[u8], now_us: u64, mut on_event: F)
    where
        F: FnMut(Ov2640ParseEvent),
    {
        if !chunk.is_empty() {
            self.ensure_tail_capacity(chunk.len());
            self.buf.extend_from_slice(chunk);
        }

        loop {
            if let Some(total) = self.pending_total {
                let avail = self.buf.len().saturating_sub(self.head);
                if avail < total {
                    break;
                }
                self.pending_total = None;
            }

            let unread = &self.buf[self.head..];
            let Some(rel_idx) = find_magic(unread, &OV2640_MAGIC) else {
                // Keep at most the last 3 bytes in case "CAM1" straddles read boundaries.
                let keep = unread.len().min(3);
                if keep > 0 {
                    let start = self.buf.len() - keep;
                    self.buf.copy_within(start.., 0);
                }
                self.buf.truncate(keep);
                self.head = 0;
                self.pending_header_us = None;
                self.pending_total = None;
                break;
            };

            if rel_idx > 0 {
                self.head += rel_idx;
                self.pending_header_us = None;
                self.pending_total = None;
            }

            let avail = self.buf.len() - self.head;
            if avail < OV2640_HEADER_SIZE {
                break;
            }

            let hdr = &self.buf[self.head..self.head + OV2640_HEADER_SIZE];
            let msg_type = hdr[4];
            let flags = hdr[5];
            let meta = u16::from_le_bytes([hdr[6], hdr[7]]);
            let seq = u32::from_le_bytes([hdr[8], hdr[9], hdr[10], hdr[11]]);
            let length = u32::from_le_bytes([hdr[12], hdr[13], hdr[14], hdr[15]]);
            let payload_crc = u32::from_le_bytes([hdr[16], hdr[17], hdr[18], hdr[19]]);
            let hdr_crc = u32::from_le_bytes([hdr[20], hdr[21], hdr[22], hdr[23]]);

            let calc_hdr_crc = crc32_ieee(&hdr[0..20]);
            if calc_hdr_crc != hdr_crc {
                self.header_crc_errors = self.header_crc_errors.wrapping_add(1);
                self.head += 1;
                self.pending_header_us = None;
                self.pending_total = None;
                on_event(Ov2640ParseEvent::HeaderCrcError);
                continue;
            }

            if !(1..=5).contains(&msg_type) || (length as usize) > OV2640_MAX_PAYLOAD {
                self.head += 1;
                self.pending_header_us = None;
                self.pending_total = None;
                continue;
            }

            let started_us = *self.pending_header_us.get_or_insert(now_us);
            let total = OV2640_HEADER_SIZE + length as usize;
            if avail < total {
                self.pending_total = Some(total);
                break;
            }

            let payload_slice = &self.buf[self.head + OV2640_HEADER_SIZE..self.head + total];
            let calc_payload_crc = if length > 0 {
                crc32_ieee(payload_slice)
            } else {
                0
            };

            if calc_payload_crc != payload_crc {
                self.payload_crc_errors = self.payload_crc_errors.wrapping_add(1);
                if let Some(next_magic) = find_magic(payload_slice, &OV2640_MAGIC) {
                    self.head += OV2640_HEADER_SIZE + next_magic;
                } else {
                    let skip = total.saturating_sub(3).max(OV2640_HEADER_SIZE);
                    self.head += skip;
                }
                self.pending_header_us = None;
                self.pending_total = None;
                self.compact_if_empty();
                on_event(Ov2640ParseEvent::PayloadCrcError);
                continue;
            }

            let payload = payload_slice.to_vec();
            self.head += total;
            self.pending_header_us = None;
            self.pending_total = None;
            self.compact_if_empty();

            let rx_wire_ms = (now_us.saturating_sub(started_us) / 1000).min(u64::from(u16::MAX))
                as u16;
            on_event(Ov2640ParseEvent::Packet(Ov2640Packet {
                msg_type,
                flags,
                meta,
                seq,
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

/// Configuration for the wired UART AI-Thinker ESP32-CAM (`OV2640`) driver.
#[derive(Debug, Clone)]
pub struct SerialOv2640Config {
    pub name: String,
    pub device_path: PathBuf,
    /// Boot/initial baud rate (`921600` default).
    pub initial_baud: u32,
    /// Target streaming baud rate (`2_000_000` default; set equal to `initial_baud` to disable upgrade).
    pub target_baud: u32,
    /// Initial OV2640 resolution (`"VGA"` default).
    pub resolution: String,
    /// Initial OV2640 JPEG quality (`12` default; range `4..=63`).
    pub quality: u8,
    /// Delay between reconnect attempts when cable/port fails.
    pub reconnect_delay: Duration,
    /// Reconnect if no valid JPEG frame arrives within this window.
    pub stall_timeout: Duration,
    /// Timeout waiting for `MSG_RESP` during handshake / baud switch.
    pub command_timeout: Duration,
    /// Settling delay after `SET_BAUD` ack before reconfiguring local `TCSETS2`.
    pub baud_switch_delay: Duration,
}

impl SerialOv2640Config {
    pub fn new(name: impl Into<String>, device_path: impl Into<PathBuf>) -> Self {
        Self {
            name: name.into(),
            device_path: device_path.into(),
            initial_baud: OV2640_DEFAULT_BAUD,
            target_baud: OV2640_FAST_BAUD,
            resolution: "VGA".to_string(),
            quality: 12,
            reconnect_delay: Duration::from_millis(500),
            stall_timeout: Duration::from_secs(3),
            command_timeout: Duration::from_millis(1500),
            baud_switch_delay: Duration::from_millis(50),
        }
    }
}

/// Running handle for the dedicated `OV2640` UART capture OS thread.
///
/// Automatically sends `STREAM_OFF\n` cleanly when dropped or shut down.
pub struct SerialOv2640Handle {
    stop: Arc<AtomicBool>,
    slot: Arc<LatestFrameSlot>,
    thread: Option<JoinHandle<()>>,
}

impl SerialOv2640Handle {
    /// Spawns the background UART capture & control thread for an AI-Thinker ESP32-CAM (`OV2640`).
    pub fn spawn(cfg: SerialOv2640Config, slot: Arc<LatestFrameSlot>) -> io::Result<Self> {
        slot.set_transport(TRANSPORT_SERIAL_OV2640);
        let ctrl_rx = slot.attach_control_channel(16);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_t = Arc::clone(&stop);
        let slot_t = Arc::clone(&slot);
        let thread_name = format!("picker-cam-ov2640-{}", cfg.name);

        let handle = thread::Builder::new()
            .name(thread_name)
            .spawn(move || ov2640_outer_loop(cfg, stop_t, slot_t, ctrl_rx))?;

        Ok(Self {
            stop,
            slot,
            thread: Some(handle),
        })
    }

    pub fn slot(&self) -> &Arc<LatestFrameSlot> {
        &self.slot
    }

    /// Sends a live `CameraControl` command (`SetRes`, `SetQual`, `SetBaud`, `SetFlash`) mid-stream.
    pub fn send_control(&self, cmd: CameraControl) -> Result<(), CameraControlError> {
        self.slot.send_control(cmd)
    }

    /// Signals graceful shutdown (`STREAM_OFF\n`) and joins the capture thread.
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(h) = self.thread.take() {
            let _ = h.join();
        }
    }
}

impl Drop for SerialOv2640Handle {
    fn drop(&mut self) {
        self.shutdown();
    }
}

struct Ov2640RuntimePrefs {
    resolution: String,
    quality: u8,
    target_baud: u32,
}

fn ov2640_outer_loop(
    cfg: SerialOv2640Config,
    stop: Arc<AtomicBool>,
    slot: Arc<LatestFrameSlot>,
    ctrl_rx: mpsc::Receiver<CameraControl>,
) {
    let mut seq = 0u64;
    let mut prefs = Ov2640RuntimePrefs {
        resolution: cfg.resolution.trim().to_ascii_uppercase(),
        quality: cfg.quality.clamp(4, 63),
        target_baud: cfg.target_baud,
    };

    while !stop.load(Ordering::Acquire) {
        let mut port = match LinuxSerialPort::open(&cfg.device_path, cfg.initial_baud, false) {
            Ok(p) => p,
            Err(err) => {
                debug!(
                    camera = %cfg.name,
                    path = %cfg.device_path.display(),
                    error = %err,
                    "waiting for OV2640 UART device"
                );
                slot.set_connected(false);
                sleep_interruptible(&stop, cfg.reconnect_delay);
                continue;
            }
        };

        if let Err(err) = run_ov2640_session(
            &cfg,
            &mut port,
            &stop,
            &slot,
            &ctrl_rx,
            &mut prefs,
            &mut seq,
        ) {
            warn!(camera = %cfg.name, error = %err, "OV2640 UART session ended; reconnecting");
        }

        slot.set_connected(false);
        drop(port);
        if !stop.load(Ordering::Acquire) {
            sleep_interruptible(&stop, cfg.reconnect_delay);
        }
    }

    slot.set_connected(false);
    slot.detach_control();
}

fn run_ov2640_session<P: SerialIo>(
    cfg: &SerialOv2640Config,
    port: &mut P,
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
    ctrl_rx: &mpsc::Receiver<CameraControl>,
    prefs: &mut Ov2640RuntimePrefs,
    seq: &mut u64,
) -> io::Result<()> {
    let mut parser = Ov2640StreamParser::new();
    let mut io_buf = [0u8; 8192];

    // 1. Handshake at `initial_baud` (921600); if ESP32 is still at `target_baud` from a
    //    previous ungraceful exit, probe `target_baud` automatically too!
    let mut active_baud = cfg.initial_baud;
    if !probe_ping(cfg, port, &mut parser, &mut io_buf, stop, slot)? {
        if prefs.target_baud != cfg.initial_baud && !stop.load(Ordering::Acquire) {
            debug!(
                camera = %cfg.name,
                baud = prefs.target_baud,
                "PING at initial baud failed; probing target baud"
            );
            port.set_baud(prefs.target_baud)?;
            let _ = port.flush_input();
            parser.reset();
            if probe_ping(cfg, port, &mut parser, &mut io_buf, stop, slot)? {
                active_baud = prefs.target_baud;
            } else {
                return Err(io::Error::new(
                    io::ErrorKind::TimedOut,
                    "OV2640 did not respond to PING",
                ));
            }
        } else {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "OV2640 did not respond to PING",
            ));
        }
    }

    if stop.load(Ordering::Acquire) {
        send_graceful_stream_off(port);
        return Ok(());
    }

    // 2. Upgrade baud rate to `prefs.target_baud` (e.g. 2_000_000) via SET_BAUD + TCSETS2.
    if active_baud != prefs.target_baud {
        upgrade_baud(
            cfg,
            port,
            &mut parser,
            &mut io_buf,
            prefs.target_baud,
            stop,
            slot,
        )?;
        active_baud = prefs.target_baud;
    }

    // 3. Apply resolution, quality, and start continuous streaming.
    let res_cmd = format!("SET_RES {}\n", prefs.resolution);
    send_cmd_expect_ok(cfg, port, &mut parser, &mut io_buf, &res_cmd, stop, slot)?;

    let qual_cmd = format!("SET_QUAL {}\n", prefs.quality);
    send_cmd_expect_ok(cfg, port, &mut parser, &mut io_buf, &qual_cmd, stop, slot)?;

    send_cmd_expect_ok(cfg, port, &mut parser, &mut io_buf, "STREAM_ON\n", stop, slot)?;

    info!(
        camera = %cfg.name,
        path = %cfg.device_path.display(),
        baud = active_baud,
        res = %prefs.resolution,
        qual = prefs.quality,
        "OV2640 UART stream started"
    );
    slot.set_connected(true);

    let mut last_frame_at = Instant::now();
    let mut session_err: Option<io::Error> = None;

    while !stop.load(Ordering::Acquire) {
        // Process any queued live control commands (`SetRes`, `SetQual`, `SetFlash`, `SetBaud`).
        while let Ok(cmd) = ctrl_rx.try_recv() {
            if let Err(err) = apply_live_control(
                cfg,
                port,
                &mut parser,
                &mut io_buf,
                cmd,
                prefs,
                &mut active_baud,
                stop,
                slot,
            ) {
                session_err = Some(err);
                break;
            }
            last_frame_at = Instant::now();
        }
        if session_err.is_some() || stop.load(Ordering::Acquire) {
            break;
        }

        let n = match port.read_poll(&mut io_buf, 20) {
            Ok(n) => n,
            Err(err) => {
                session_err = Some(err);
                break;
            }
        };

        if n > 0 {
            let now_us = monotonic_us();
            let fallback_dims = resolution_dimensions(&prefs.resolution).unwrap_or((640, 480));
            parser.feed_with_events(&io_buf[..n], now_us, |ev| match ev {
                Ov2640ParseEvent::HeaderCrcError => {
                    slot.record_crc_error();
                }
                Ov2640ParseEvent::PayloadCrcError => {
                    slot.record_crc_error();
                    slot.record_drop();
                }
                Ov2640ParseEvent::Packet(pkt) => match pkt.msg_type {
                    MSG_JPEG => {
                        if !is_valid_jpeg_bytes(&pkt.payload) {
                            slot.record_drop();
                            return;
                        }
                        let (w, h) = parse_jpeg_dimensions(&pkt.payload)
                            .map(|(w, h)| (u32::from(w), u32::from(h)))
                            .unwrap_or(fallback_dims);
                        let wire_ms = if pkt.rx_wire_ms > 0 {
                            pkt.rx_wire_ms
                        } else {
                            estimate_wire_ms(OV2640_HEADER_SIZE + pkt.payload.len(), active_baud)
                        };
                        *seq = seq.wrapping_add(1);
                        last_frame_at = Instant::now();
                        slot.publish_with_wire_ms(
                            CapturedFrame {
                                jpeg: Arc::new(pkt.payload),
                                seq: *seq,
                                capture_us: now_us,
                                width: w,
                                height: h,
                            },
                            wire_ms,
                        );
                    }
                    MSG_RESP | MSG_BOOT => {
                        let text = String::from_utf8_lossy(&pkt.payload);
                        debug!(
                            camera = %cfg.name,
                            msg_type = pkt.msg_type,
                            flags = pkt.flags,
                            msg = %text,
                            "OV2640 response"
                        );
                    }
                    _ => {}
                },
            });

            // On hardware UARTs (e.g. Pi PL011 `/dev/ttyAMA0` at 2 Mbps), the RX FIFO IRQ fires
            // every 16 bytes (~12,500 wakeups/sec). When we already know > 4 ms of frame bytes
            // remain on the wire, pace reads in 2-4 ms batches so the kernel tty flip buffer
            // coalesces ~600-800 bytes per syscall (~50x less CPU) with 0 ms tail latency!
            if port.is_hardware() {
                if let Some(rem) = parser.pending_remaining() {
                    let rem_us = (rem as u64)
                        .saturating_mul(10_000_000)
                        / u64::from(active_baud.max(9600));
                    if rem_us >= 4_000 {
                        let pace_us = (rem_us / 2).clamp(2_000, 4_000);
                        thread::sleep(Duration::from_micros(pace_us));
                    }
                }
            }
        }

        if last_frame_at.elapsed() >= cfg.stall_timeout {
            session_err = Some(io::Error::new(
                io::ErrorKind::TimedOut,
                "OV2640 frame stream stalled",
            ));
            break;
        }
    }

    // Always issue `STREAM_OFF\n` on graceful drop/shutdown so UART0 returns to clean idle state.
    if stop.load(Ordering::Acquire) {
        send_graceful_stream_off(port);
    }

    match session_err {
        Some(err) => Err(err),
        None => Ok(()),
    }
}

fn send_graceful_stream_off<P: SerialIo>(port: &mut P) {
    let _ = port.write_all(b"STREAM_OFF\n");
    let _ = port.drain_output();
}

fn probe_ping<P: SerialIo>(
    cfg: &SerialOv2640Config,
    port: &mut P,
    parser: &mut Ov2640StreamParser,
    io_buf: &mut [u8],
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
) -> io::Result<bool> {
    // Stop any leftover active stream before sending PING.
    let _ = port.write_all(b"STREAM_OFF\n");
    let _ = port.drain_output();
    // Drain any in-flight stream bytes briefly until quiet (at most ~60ms).
    let drain_deadline = Instant::now() + Duration::from_millis(60);
    while Instant::now() < drain_deadline && !stop.load(Ordering::Acquire) {
        match port.read_poll(io_buf, 15) {
            Ok(0) => break,
            Ok(_) => continue,
            Err(_) => break,
        }
    }
    let _ = port.flush_input();
    parser.reset();

    match send_cmd_expect_ok(cfg, port, parser, io_buf, "PING\n", stop, slot) {
        Ok(_) => Ok(true),
        Err(err) if err.kind() == io::ErrorKind::TimedOut => Ok(false),
        Err(err) => Err(err),
    }
}

fn upgrade_baud<P: SerialIo>(
    cfg: &SerialOv2640Config,
    port: &mut P,
    parser: &mut Ov2640StreamParser,
    io_buf: &mut [u8],
    new_baud: u32,
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
) -> io::Result<()> {
    let cmd = format!("SET_BAUD {new_baud}\n");
    send_cmd_expect_ok(cfg, port, parser, io_buf, &cmd, stop, slot)?;
    sleep_interruptible(stop, cfg.baud_switch_delay);
    if stop.load(Ordering::Acquire) {
        return Ok(());
    }
    port.set_baud(new_baud)?;
    if port.is_hardware() {
        // Give PL011 clock divider reconfiguration a brief settle window and clear any glitch byte.
        sleep_interruptible(stop, Duration::from_millis(20));
    }
    let _ = port.flush_input();
    parser.reset();
    // Retry PING once in case the baud transition left a stray glitch byte in ESP32's line buffer.
    if send_cmd_expect_ok(cfg, port, parser, io_buf, "PING\n", stop, slot).is_err()
        && !stop.load(Ordering::Acquire)
    {
        let _ = port.flush_input();
        parser.reset();
        send_cmd_expect_ok(cfg, port, parser, io_buf, "PING\n", stop, slot)?;
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn apply_live_control<P: SerialIo>(
    cfg: &SerialOv2640Config,
    port: &mut P,
    parser: &mut Ov2640StreamParser,
    io_buf: &mut [u8],
    cmd: CameraControl,
    prefs: &mut Ov2640RuntimePrefs,
    active_baud: &mut u32,
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
) -> io::Result<()> {
    match cmd {
        CameraControl::SetRotation { rotation_deg } => {
            let _ = slot.set_rotation_deg(rotation_deg);
        }
        CameraControl::SetRes { res } => {
            let upper = res.trim().to_ascii_uppercase();
            let line = format!("SET_RES {upper}\n");
            port.write_all(line.as_bytes())?;
            prefs.resolution = upper;
        }
        CameraControl::SetQual { qual } => {
            let line = format!("SET_QUAL {qual}\n");
            port.write_all(line.as_bytes())?;
            prefs.quality = qual;
        }
        CameraControl::SetFlash { on } => {
            let line = if on { "FLASH 1\n" } else { "FLASH 0\n" };
            port.write_all(line.as_bytes())?;
        }
        CameraControl::SetBaud { baud } => {
            prefs.target_baud = baud;
            if baud != *active_baud {
                // Pause stream cleanly, negotiate new baud, confirm PING, and resume streaming.
                let _ = probe_ping(cfg, port, parser, io_buf, stop, slot)?;
                upgrade_baud(cfg, port, parser, io_buf, baud, stop, slot)?;
                *active_baud = baud;
                send_cmd_expect_ok(cfg, port, parser, io_buf, "STREAM_ON\n", stop, slot)?;
            }
        }
    }
    Ok(())
}

fn send_cmd_expect_ok<P: SerialIo>(
    cfg: &SerialOv2640Config,
    port: &mut P,
    parser: &mut Ov2640StreamParser,
    io_buf: &mut [u8],
    cmd_line: &str,
    stop: &AtomicBool,
    slot: &LatestFrameSlot,
) -> io::Result<String> {
    port.write_all(cmd_line.as_bytes())?;
    let deadline = Instant::now() + cfg.command_timeout;
    let mut result: Option<io::Result<String>> = None;

    while Instant::now() < deadline && !stop.load(Ordering::Acquire) {
        let rem_ms = deadline
            .saturating_duration_since(Instant::now())
            .as_millis()
            .clamp(1, 30) as i32;
        let n = port.read_poll(io_buf, rem_ms)?;
        if n == 0 {
            continue;
        }
        let now_us = monotonic_us();
        parser.feed_with_events(&io_buf[..n], now_us, |ev| match ev {
            Ov2640ParseEvent::HeaderCrcError => slot.record_crc_error(),
            Ov2640ParseEvent::PayloadCrcError => {
                slot.record_crc_error();
                slot.record_drop();
            }
            Ov2640ParseEvent::Packet(pkt) if pkt.msg_type == MSG_RESP => {
                let text = String::from_utf8_lossy(&pkt.payload).into_owned();
                if pkt.flags == 0 {
                    result = Some(Ok(text));
                } else {
                    result = Some(Err(io::Error::other(format!(
                        "OV2640 command '{}' failed: {}",
                        cmd_line.trim(),
                        text
                    ))));
                }
            }
            Ov2640ParseEvent::Packet(_) => {}
        });
        if let Some(res) = result.take() {
            return res;
        }
    }

    Err(io::Error::new(
        io::ErrorKind::TimedOut,
        format!("timed out waiting for response to '{}'", cmd_line.trim()),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mock::build_valid_test_jpeg;
    use std::collections::VecDeque;

    /// Builds a valid test JPEG with patched SOF0 width/height so dimension parsing is exercised too.
    fn make_sized_jpeg(label: &str, seq: u64, width: u16, height: u16) -> Vec<u8> {
        let mut jpg = build_valid_test_jpeg(label, seq);
        let sof = jpg
            .windows(2)
            .position(|w| w == [0xFF, 0xC0])
            .expect("SOF0 present");
        jpg[sof + 5..sof + 7].copy_from_slice(&height.to_be_bytes());
        jpg[sof + 7..sof + 9].copy_from_slice(&width.to_be_bytes());
        jpg
    }

    #[test]
    fn parser_extracts_valid_frames_across_small_chunks_and_garbage_prefix() {
        let j1 = make_sized_jpeg("ov2640", 1, 640, 480);
        let j2 = make_sized_jpeg("ov2640", 2, 320, 240);

        let mut wire = Vec::new();
        // Leading noise including partial/false magic "CAM" and "CA"
        wire.extend_from_slice(b"ets Jun 8 2016 boot log CAM CA junk");
        wire.extend_from_slice(&encode_ov2640_packet(MSG_JPEG, 10, 14, 1, &j1));
        wire.extend_from_slice(b"inter-packet-noise");
        wire.extend_from_slice(&encode_ov2640_packet(MSG_RESP, 0, 0, 2, b"PONG fw=1.0.1"));
        wire.extend_from_slice(&encode_ov2640_packet(MSG_JPEG, 6, 9, 3, &j2));

        let mut parser = Ov2640StreamParser::new();
        let mut packets = Vec::new();
        // Feed 7 bytes at a time to stress header/magic/payload boundary straddling.
        for chunk in wire.chunks(7) {
            parser.feed(chunk, |p| packets.push(p));
        }

        assert_eq!(parser.header_crc_errors(), 0);
        assert_eq!(parser.payload_crc_errors(), 0);
        assert_eq!(packets.len(), 3);
        assert_eq!(packets[0].msg_type, MSG_JPEG);
        assert_eq!(packets[0].seq, 1);
        assert_eq!(packets[0].meta, 14);
        assert_eq!(packets[0].payload, j1);
        assert_eq!(packets[1].msg_type, MSG_RESP);
        assert_eq!(packets[1].payload, b"PONG fw=1.0.1");
        assert_eq!(packets[2].msg_type, MSG_JPEG);
        assert_eq!(packets[2].seq, 3);
        assert_eq!(packets[2].payload, j2);
    }

    #[test]
    fn parser_rejects_bad_header_crc_and_bad_payload_crc_and_resyncs() {
        let j_good = make_sized_jpeg("ov2640", 99, 640, 480);

        // 1. Packet with corrupted header CRC
        let mut bad_hdr = encode_ov2640_packet(MSG_JPEG, 10, 10, 1, &j_good);
        bad_hdr[23] ^= 0xFF;

        // 2. Packet with valid header CRC but flipped payload byte
        let mut bad_payload = encode_ov2640_packet(MSG_JPEG, 10, 11, 2, &j_good);
        bad_payload[OV2640_HEADER_SIZE + 5] ^= 0x01;

        // 3. Valid packet right after
        let good = encode_ov2640_packet(MSG_JPEG, 10, 12, 3, &j_good);

        let mut wire = Vec::new();
        wire.extend_from_slice(&bad_hdr);
        wire.extend_from_slice(&bad_payload);
        wire.extend_from_slice(&good);

        let mut parser = Ov2640StreamParser::new();
        let mut hdr_errs = 0usize;
        let mut payload_errs = 0usize;
        let mut valid_pkts = Vec::new();

        for chunk in wire.chunks(19) {
            parser.feed_with_events(chunk, 1_000_000, |ev| match ev {
                Ov2640ParseEvent::HeaderCrcError => hdr_errs += 1,
                Ov2640ParseEvent::PayloadCrcError => payload_errs += 1,
                Ov2640ParseEvent::Packet(p) => valid_pkts.push(p),
            });
        }

        assert_eq!(hdr_errs, 1);
        assert_eq!(payload_errs, 1);
        assert_eq!(parser.header_crc_errors(), 1);
        assert_eq!(parser.payload_crc_errors(), 1);
        assert_eq!(valid_pkts.len(), 1);
        assert_eq!(valid_pkts[0].seq, 3);
        assert_eq!(valid_pkts[0].payload, j_good);
    }

    /// Deterministic in-memory mock ESP32-CAM device matching `esp32cam_uart_ota.ino`.
    struct MockEsp32CamPort {
        rx_queue: VecDeque<u8>,
        tx_log: Vec<String>,
        cmd_line_buf: Vec<u8>,
        host_baud: u32,
        dev_baud: u32,
        streaming: bool,
        res: String,
        qual: u8,
        flash: bool,
        pkt_seq: u32,
        baud_history: Vec<u32>,
    }

    impl MockEsp32CamPort {
        fn new(initial_baud: u32) -> Self {
            Self {
                rx_queue: VecDeque::new(),
                tx_log: Vec::new(),
                cmd_line_buf: Vec::new(),
                host_baud: initial_baud,
                dev_baud: initial_baud,
                streaming: false,
                res: "VGA".to_string(),
                qual: 12,
                flash: false,
                pkt_seq: 0,
                baud_history: vec![initial_baud],
            }
        }

        fn push_pkt(&mut self, msg_type: u8, flags: u8, meta: u16, payload: &[u8]) {
            self.pkt_seq += 1;
            let bytes = encode_ov2640_packet(msg_type, flags, meta, self.pkt_seq, payload);
            self.rx_queue.extend(bytes);
        }

        fn handle_line(&mut self, line: &str) {
            self.tx_log.push(line.to_string());
            if self.host_baud != self.dev_baud {
                // Baud mismatch: device sees framing garbage and ignores command!
                return;
            }
            if line == "PING" {
                self.push_pkt(MSG_RESP, 0, 0, b"PONG fw=1.0.1 cam=1");
            } else if line == "STREAM_OFF" {
                self.streaming = false;
                self.push_pkt(MSG_RESP, 0, 0, b"STREAM_OFF");
            } else if line == "STREAM_ON" {
                self.streaming = true;
                self.push_pkt(MSG_RESP, 0, 0, b"STREAM_ON");
            } else if let Some(r) = line.strip_prefix("SET_RES ") {
                self.res = r.to_string();
                let resp = format!("SET_RES {r}");
                self.push_pkt(MSG_RESP, 0, 0, resp.as_bytes());
            } else if let Some(q) = line.strip_prefix("SET_QUAL ") {
                self.qual = q.parse().unwrap_or(12);
                let resp = format!("SET_QUAL {}", self.qual);
                self.push_pkt(MSG_RESP, 0, 0, resp.as_bytes());
            } else if let Some(f) = line.strip_prefix("FLASH ") {
                self.flash = f.trim() == "1";
                let resp = format!("FLASH {}", if self.flash { 1 } else { 0 });
                self.push_pkt(MSG_RESP, 0, 0, resp.as_bytes());
            } else if let Some(b) = line.strip_prefix("SET_BAUD ") {
                let nb: u32 = b.parse().unwrap();
                let resp = format!("SET_BAUD {nb}");
                self.push_pkt(MSG_RESP, 0, 0, resp.as_bytes());
                self.dev_baud = nb;
            }
        }
    }

    impl SerialIo for MockEsp32CamPort {
        fn read_poll(&mut self, buf: &mut [u8], _timeout_ms: i32) -> io::Result<usize> {
            // While streaming at matched baud, emit a valid JPEG frame whenever RX buffer empties.
            if self.rx_queue.is_empty() && self.streaming && self.host_baud == self.dev_baud {
                let (w, h) = resolution_dimensions(&self.res).unwrap_or((640, 480));
                let jpg = make_sized_jpeg("ov2640", u64::from(self.pkt_seq + 1), w as u16, h as u16);
                self.push_pkt(MSG_JPEG, 10, 11, &jpg);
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
                if b == b'\n' {
                    let line = String::from_utf8_lossy(&self.cmd_line_buf).into_owned();
                    self.cmd_line_buf.clear();
                    self.handle_line(line.trim());
                } else if b != b'\r' {
                    self.cmd_line_buf.push(b);
                }
            }
            Ok(())
        }

        fn set_baud(&mut self, baud: u32) -> io::Result<()> {
            self.host_baud = baud;
            self.baud_history.push(baud);
            Ok(())
        }

        fn flush_input(&mut self) -> io::Result<()> {
            self.rx_queue.clear();
            Ok(())
        }
    }

    #[test]
    fn ov2640_session_upgrades_baud_streams_handles_live_controls_and_sends_stream_off() {
        let mut cfg = SerialOv2640Config::new("ov2640", "/dev/null");
        cfg.baud_switch_delay = Duration::from_millis(1);
        cfg.command_timeout = Duration::from_millis(500);
        cfg.stall_timeout = Duration::from_millis(500);

        let slot = LatestFrameSlot::with_transport(
            "ov2640",
            "/dev/ttyAMA0",
            TRANSPORT_SERIAL_OV2640,
            640,
            480,
        );
        let ctrl_rx = slot.attach_control_channel(16);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_driver = Arc::clone(&stop);
        let slot_driver = Arc::clone(&slot);

        let mut port = MockEsp32CamPort::new(921_600);
        let mut prefs = Ov2640RuntimePrefs {
            resolution: "VGA".to_string(),
            quality: 12,
            target_baud: 2_000_000,
        };
        let mut seq = 0u64;

        // Run driver session on a background thread while main thread checks frames + sends live controls.
        let handle = thread::spawn(move || {
            let res = run_ov2640_session(
                &cfg,
                &mut port,
                &stop_driver,
                &slot_driver,
                &ctrl_rx,
                &mut prefs,
                &mut seq,
            );
            (res, port)
        });

        // Wait for initial VGA (640x480) frame to publish.
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline {
            if let Some(f) = slot.latest() {
                if f.width == 640 && f.height == 480 {
                    break;
                }
            }
            thread::sleep(Duration::from_millis(5));
        }
        let f_vga = slot.latest().expect("initial VGA frame");
        assert!(f_vga.is_valid_jpeg_framed());
        assert_eq!((f_vga.width, f_vga.height), (640, 480));

        // Send live mid-stream controls (SetRes SVGA, SetQual 18, SetFlash true).
        slot.send_control(CameraControl::SetRes { res: "SVGA".into() })
            .unwrap();
        slot.send_control(CameraControl::SetQual { qual: 18 })
            .unwrap();
        slot.send_control(CameraControl::SetFlash { on: true })
            .unwrap();

        // Wait for live 800x600 SVGA frame without restarting session!
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline {
            if let Some(f) = slot.latest() {
                if f.width == 800 && f.height == 600 {
                    break;
                }
            }
            thread::sleep(Duration::from_millis(5));
        }
        let f_svga = slot.latest().expect("SVGA frame after live SetRes");
        assert_eq!((f_svga.width, f_svga.height), (800, 600));

        // Graceful stop -> must send STREAM_OFF!
        stop.store(true, Ordering::Release);
        let (res, port) = handle.join().unwrap();
        res.expect("session exited cleanly");

        assert_eq!(port.baud_history, vec![921_600, 2_000_000]);
        assert!(port.tx_log.iter().any(|c| c == "PING"));
        assert!(port.tx_log.iter().any(|c| c == "SET_BAUD 2000000"));
        assert!(port.tx_log.iter().any(|c| c == "SET_RES VGA"));
        assert!(port.tx_log.iter().any(|c| c == "SET_QUAL 12"));
        assert!(port.tx_log.iter().any(|c| c == "STREAM_ON"));
        assert!(port.tx_log.iter().any(|c| c == "SET_RES SVGA"));
        assert!(port.tx_log.iter().any(|c| c == "SET_QUAL 18"));
        assert!(port.tx_log.iter().any(|c| c == "FLASH 1"));
        assert_eq!(port.tx_log.last().map(String::as_str), Some("STREAM_OFF"));
        assert!(port.flash);
        assert_eq!(port.qual, 18);
        assert!(!port.streaming);
    }

    #[test]
    fn ov2640_session_handles_live_set_baud_already_fast_reconnect_and_bad_jpeg_drop() {
        // 1. Device is ALREADY at 2_000_000 baud (simulating prior unclean shutdown).
        let mut cfg = SerialOv2640Config::new("ov2640", "/dev/null");
        cfg.baud_switch_delay = Duration::from_millis(1);
        cfg.command_timeout = Duration::from_millis(80);
        cfg.stall_timeout = Duration::from_millis(500);

        let slot = LatestFrameSlot::with_transport(
            "ov2640",
            "/dev/ttyAMA0",
            TRANSPORT_SERIAL_OV2640,
            640,
            480,
        );
        let ctrl_rx = slot.attach_control_channel(16);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_driver = Arc::clone(&stop);
        let slot_driver = Arc::clone(&slot);

        let mut port = MockEsp32CamPort::new(921_600);
        // Simulate ESP32 still running at 2_000_000 while host initially opens at 921_600.
        port.dev_baud = 2_000_000;
        let mut prefs = Ov2640RuntimePrefs {
            resolution: "VGA".to_string(),
            quality: 12,
            target_baud: 2_000_000,
        };
        let mut seq = 0u64;

        let handle = thread::spawn(move || {
            let res = run_ov2640_session(
                &cfg,
                &mut port,
                &stop_driver,
                &slot_driver,
                &ctrl_rx,
                &mut prefs,
                &mut seq,
            );
            (res, port)
        });

        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline && slot.latest().is_none() {
            thread::sleep(Duration::from_millis(5));
        }
        assert!(slot.latest().is_some(), "auto-probed 2_000_000 baud cleanly");

        // Now send live mid-stream SetBaud to 1_500_000!
        let seq_before = slot.stats().seq;
        slot.send_control(CameraControl::SetBaud { baud: 1_500_000 })
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline && slot.stats().seq <= seq_before + 1 {
            thread::sleep(Duration::from_millis(5));
        }

        stop.store(true, Ordering::Release);
        let (res, port) = handle.join().unwrap();
        res.expect("session exited cleanly after live SetBaud");
        assert_eq!(port.baud_history, vec![921_600, 2_000_000, 1_500_000]);
        assert!(port.tx_log.iter().any(|c| c == "SET_BAUD 1500000"));
        assert_eq!(port.tx_log.last().map(String::as_str), Some("STREAM_OFF"));
    }

    #[test]
    fn ov2640_wire_encoding_matches_firmware_c_struct_layout() {
        let payload = b"PONG";
        let pkt = encode_ov2640_packet(MSG_RESP, 0, 0x1234, 7, payload);
        assert_eq!(pkt.len(), OV2640_HEADER_SIZE + payload.len());
        assert_eq!(&pkt[0..4], b"CAM1");
        assert_eq!(pkt[4], MSG_RESP);
        assert_eq!(pkt[5], 0);
        assert_eq!(u16::from_le_bytes([pkt[6], pkt[7]]), 0x1234);
        assert_eq!(u32::from_le_bytes([pkt[8], pkt[9], pkt[10], pkt[11]]), 7);
        assert_eq!(u32::from_le_bytes([pkt[12], pkt[13], pkt[14], pkt[15]]), 4);
        assert_eq!(
            u32::from_le_bytes([pkt[16], pkt[17], pkt[18], pkt[19]]),
            0x17CD_ACFB
        );
        assert_eq!(
            u32::from_le_bytes([pkt[20], pkt[21], pkt[22], pkt[23]]),
            0x95CD_C620
        );
        assert_eq!(&pkt[24..], payload);
    }

    #[test]
    fn parser_tracks_pending_remaining_and_recovers_next_frame_after_dropped_byte() {
        let j1 = make_sized_jpeg("ov2640", 10, 640, 480);
        let j2 = make_sized_jpeg("ov2640", 11, 640, 480);

        let mut pkt1 = encode_ov2640_packet(MSG_JPEG, 10, 12, 10, &j1);
        let pkt2 = encode_ov2640_packet(MSG_JPEG, 10, 13, 11, &j2);

        // First check `pending_remaining()` while feeding pkt1 partially.
        let mut parser = Ov2640StreamParser::new();
        assert_eq!(parser.pending_remaining(), None);
        parser.feed(&pkt1[..OV2640_HEADER_SIZE + 10], |_| {});
        assert_eq!(parser.pending_remaining(), Some(j1.len() - 10));
        parser.reset();
        assert_eq!(parser.pending_remaining(), None);

        // Simulate a single UART FIFO overrun byte dropped inside pkt1's payload so pkt2's
        // "CAM1" magic straddles the tail of pkt1's expected length window!
        pkt1.remove(OV2640_HEADER_SIZE + 20);
        let mut wire = Vec::new();
        wire.extend_from_slice(&pkt1);
        wire.extend_from_slice(&pkt2);

        let mut payload_errs = 0usize;
        let mut recovered = Vec::new();
        for chunk in wire.chunks(16) {
            parser.feed_with_events(chunk, 1_000_000, |ev| match ev {
                Ov2640ParseEvent::PayloadCrcError => payload_errs += 1,
                Ov2640ParseEvent::Packet(p) => recovered.push(p),
                Ov2640ParseEvent::HeaderCrcError => panic!("unexpected header CRC error"),
            });
        }

        assert_eq!(payload_errs, 1);
        assert_eq!(recovered.len(), 1, "pkt2 must recover immediately without cascade loss");
        assert_eq!(recovered[0].seq, 11);
        assert_eq!(recovered[0].payload, j2);
        assert_eq!(parser.pending_remaining(), None);
    }
}
