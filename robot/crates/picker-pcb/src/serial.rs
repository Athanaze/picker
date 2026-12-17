//! Pure-Rust low-latency Linux serial reader (`O_NOCTTY`, raw `termios`, `115200`/`921600`,
//! auto-reconnect, dedicated OS thread) with zero heap allocation on the telemetry hot path.

use std::ffi::CString;
use std::os::fd::RawFd;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use picker_core::{PcbTelemetry, TelemetryRing};
use thiserror::Error;
use tokio::sync::watch;
use tracing::{debug, info, warn};

use crate::protocol::{ParsedPacket, PcbStatusJson, StreamParser};

/// Default udev symlink for the STM32G431 Rev-B2 hand PCB.
pub const DEFAULT_PCB_DEVICE: &str = "/dev/picker-hand-pcb";

/// Known USB `(idVendor, idProduct)` pairs for Picker Hand Sensor PCBs:
/// - `0483:5740`: STM32G431 Rev-B2 USB CDC-ACM
/// - `2e8a:000a`: Raspberry Pi RP2040 prototype hand sensor PCB
/// - `1a86:fe0c`: WCH CH32X035 prototype hand sensor PCB
///
/// Explicitly excludes non-PCB USB-UART adapters such as:
/// - `1a86:55d3` (WCH CH343 Feetech SO-101 servo bus adapter)
/// - `10c4:ea60` (SiLabs CP2102 ESP32 camera/bridge)
pub const KNOWN_HAND_PCB_VID_PIDS: &[(&str, &str)] = &[
    ("0483", "5740"),
    ("2e8a", "000a"),
    ("1a86", "fe0c"),
];

/// Returns true iff `(vid, pid)` matches a known Picker Hand Sensor PCB USB ID.
///
/// Normalizes whitespace, optional `0x` prefix, and ASCII case.
pub fn is_known_hand_pcb_vid_pid(vid: &str, pid: &str) -> bool {
    let norm = |s: &str| {
        let trimmed = s.trim();
        let hex = trimmed
            .strip_prefix("0x")
            .or_else(|| trimmed.strip_prefix("0X"))
            .unwrap_or(trimmed);
        hex.to_ascii_lowercase()
    };
    let v = norm(vid);
    let p = norm(pid);
    KNOWN_HAND_PCB_VID_PIDS
        .iter()
        .any(|&(kv, kp)| v == kv && p == kp)
}

/// Reads the USB parent `(idVendor, idProduct)` for a Linux TTY device (e.g. `"ttyACM0"`)
/// by walking up `/sys/class/tty/<tty_name>/device` in sysfs.
pub fn read_tty_usb_vid_pid(tty_name: &str) -> Option<(String, String)> {
    read_tty_usb_vid_pid_from_sysfs(Path::new("/sys/class/tty"), tty_name)
}

fn read_tty_usb_vid_pid_from_sysfs(sys_class_tty: &Path, tty_name: &str) -> Option<(String, String)> {
    let dev_link = sys_class_tty.join(tty_name).join("device");
    let mut cur = std::fs::canonicalize(&dev_link).ok()?;
    for _ in 0..8 {
        let vid_path = cur.join("idVendor");
        let pid_path = cur.join("idProduct");
        if vid_path.is_file() && pid_path.is_file() {
            let vid = std::fs::read_to_string(vid_path).ok()?.trim().to_ascii_lowercase();
            let pid = std::fs::read_to_string(pid_path).ok()?.trim().to_ascii_lowercase();
            if !vid.is_empty() && !pid.is_empty() {
                return Some((vid, pid));
            }
        }
        if !cur.pop() {
            break;
        }
    }
    None
}

/// Returns true iff `dev_path` (e.g. `/dev/ttyACM0`) resolves via Linux sysfs to a known
/// hand-PCB USB VID:PID. Fails closed (`false`) if sysfs USB metadata is unavailable so
/// fallback probing can NEVER steal a Feetech CH343 (`1a86:55d3`) or ESP32 (`10c4:ea60`) port.
pub fn is_hand_pcb_tty(dev_path: &Path) -> bool {
    is_hand_pcb_tty_with_sysfs(dev_path, Path::new("/sys/class/tty"))
}

fn is_hand_pcb_tty_with_sysfs(dev_path: &Path, sys_class_tty: &Path) -> bool {
    let Some(tty_name) = dev_path.file_name().and_then(|n| n.to_str()) else {
        return false;
    };
    match read_tty_usb_vid_pid_from_sysfs(sys_class_tty, tty_name) {
        Some((vid, pid)) => is_known_hand_pcb_vid_pid(&vid, &pid),
        None => false,
    }
}

/// Direct synchronous callback invoked from the dedicated serial RX thread on every sample.
pub type PcbCallback = Arc<dyn Fn(&PcbTelemetry) + Send + Sync>;

#[derive(Debug, Error)]
pub enum PcbSerialError {
    #[error("invalid device path: {0}")]
    InvalidPath(String),
    #[error("unsupported baud rate {0} (supported: 115200, 230400, 460800, 921600)")]
    UnsupportedBaud(u32),
    #[error("OS I/O error opening/configuring {path}: {source}")]
    Io {
        path: String,
        #[source]
        source: std::io::Error,
    },
}

/// Shared lock-free telemetry distribution hub fed by either real serial or `MockPcbSource`.
pub struct PcbTelemetryHub {
    pub ring: Arc<TelemetryRing<PcbTelemetry, 256>>,
    watch_tx: watch::Sender<Option<PcbTelemetry>>,
    watch_rx: watch::Receiver<Option<PcbTelemetry>>,
    last_status: Mutex<Option<PcbStatusJson>>,
    callbacks: Mutex<Vec<PcbCallback>>,
    online: AtomicBool,
    rx_samples: AtomicU64,
    bad_crc_count: AtomicU64,
}

impl Default for PcbTelemetryHub {
    fn default() -> Self {
        Self::new()
    }
}

impl PcbTelemetryHub {
    pub fn new() -> Self {
        let (watch_tx, watch_rx) = watch::channel(None);
        Self {
            ring: Arc::new(TelemetryRing::new(PcbTelemetry::nominal(0, 0, 0))),
            watch_tx,
            watch_rx,
            last_status: Mutex::new(None),
            callbacks: Mutex::new(Vec::new()),
            online: AtomicBool::new(false),
            rx_samples: AtomicU64::new(0),
            bad_crc_count: AtomicU64::new(0),
        }
    }

    /// Registers a synchronous zero-hop callback (e.g. `SafetySupervisor::on_pcb_telemetry`).
    pub fn add_callback(&self, cb: PcbCallback) {
        if let Ok(mut list) = self.callbacks.lock() {
            list.push(cb);
        }
    }

    /// Subscribes to latest telemetry updates for HTTP/agent consumers.
    pub fn subscribe(&self) -> watch::Receiver<Option<PcbTelemetry>> {
        self.watch_rx.clone()
    }

    /// Returns the newest `PcbTelemetry` lock-free from the ring buffer.
    #[inline]
    pub fn latest(&self) -> Option<PcbTelemetry> {
        self.ring.latest()
    }

    /// Returns the most recent firmware `POST`/`STATUS` JSON diagnostics if received.
    pub fn last_status(&self) -> Option<PcbStatusJson> {
        self.last_status.lock().ok().and_then(|g| g.clone())
    }

    pub fn set_online(&self, online: bool) {
        self.online.store(online, Ordering::Release);
    }

    pub fn is_online(&self) -> bool {
        self.online.load(Ordering::Acquire)
    }

    pub fn rx_samples(&self) -> u64 {
        self.rx_samples.load(Ordering::Relaxed)
    }

    pub fn bad_crc_count(&self) -> u64 {
        self.bad_crc_count.load(Ordering::Relaxed)
    }

    /// Hot-path publisher: dispatches safety callbacks FIRST, then updates lock-free ring & watch.
    ///
    /// Notice callbacks are passed by slice (`&[PcbCallback]`) from the dedicated RX thread
    /// so zero locks or heap allocations occur on every 500-1000 Hz sample!
    #[inline]
    pub fn publish_fast(&self, sample: &PcbTelemetry, cached_callbacks: &[PcbCallback]) {
        for cb in cached_callbacks {
            cb(sample);
        }
        self.ring.push(*sample);
        self.watch_tx.send_replace(Some(*sample));
        self.rx_samples.fetch_add(1, Ordering::Relaxed);
    }

    /// Convenience publisher that snapshots callbacks once (for mock/test paths).
    pub fn publish(&self, sample: &PcbTelemetry) {
        let cbs = self.snapshot_callbacks();
        self.publish_fast(sample, &cbs);
    }

    pub fn update_status_json(&self, status: PcbStatusJson) {
        if let Ok(mut guard) = self.last_status.lock() {
            *guard = Some(status);
        }
    }

    pub fn record_bad_crc(&self, total_bad_crc: u64) {
        self.bad_crc_count.store(total_bad_crc, Ordering::Relaxed);
    }

    pub fn snapshot_callbacks(&self) -> Vec<PcbCallback> {
        self.callbacks
            .lock()
            .map(|g| g.clone())
            .unwrap_or_default()
    }
}

#[derive(Debug, Clone)]
pub struct PcbReaderConfig {
    /// Primary serial device path (e.g. `/dev/picker-hand-pcb` or `/dev/ttyACM0`).
    pub device_path: PathBuf,
    /// Fallback scan `/dev/ttyACM0..3` if `device_path` is absent.
    pub fallback_tty_acm: bool,
    /// Baud rate (`115200` or `921600`; USB CDC ignores line baud but sets termios cleanly).
    pub baud_rate: u32,
    /// Stream rate requested from firmware on connect (`1..=1000` Hz).
    pub stream_rate_hz: u32,
    /// Reconnect delay on disconnect/unplug.
    pub reconnect_delay: Duration,
    /// Period for re-requesting firmware `STATUS` JSON while streaming (rails, die temp, IMU/mic/
    /// I2C health, gyro bias). `Duration::ZERO` disables polling (one `STATUS` on connect only).
    pub status_poll_interval: Duration,
}

impl Default for PcbReaderConfig {
    fn default() -> Self {
        Self {
            device_path: PathBuf::from(DEFAULT_PCB_DEVICE),
            fallback_tty_acm: true,
            baud_rate: 921600,
            stream_rate_hz: 500,
            reconnect_delay: Duration::from_millis(250),
            status_poll_interval: Duration::from_secs(1),
        }
    }
}

/// Running handle for the dedicated `picker-pcb` serial reader OS thread.
pub struct PcbReaderHandle {
    stop: Arc<AtomicBool>,
    active_fd: Arc<AtomicI32>,
    hub: Arc<PcbTelemetryHub>,
    thread: Option<JoinHandle<()>>,
}

impl PcbReaderHandle {
    /// Spawns the dedicated low-latency Linux serial reader thread.
    pub fn spawn(cfg: PcbReaderConfig, hub: Arc<PcbTelemetryHub>) -> std::io::Result<Self> {
        let stop = Arc::new(AtomicBool::new(false));
        let active_fd = Arc::new(AtomicI32::new(-1));

        let stop_t = Arc::clone(&stop);
        let fd_t = Arc::clone(&active_fd);
        let hub_t = Arc::clone(&hub);

        let handle = thread::Builder::new()
            .name("picker-pcb-rx".to_string())
            .spawn(move || reader_thread_loop(cfg, stop_t, fd_t, hub_t))?;

        Ok(Self {
            stop,
            active_fd,
            hub,
            thread: Some(handle),
        })
    }

    pub fn hub(&self) -> &Arc<PcbTelemetryHub> {
        &self.hub
    }

    /// Sends an ASCII CLI command (e.g. `"CLEAR\n"`, `"STATUS\n"`) to the open PCB CDC port.
    pub fn send_command(&self, cmd: &str) -> std::io::Result<()> {
        let fd = self.active_fd.load(Ordering::Acquire);
        if fd < 0 {
            return Err(std::io::Error::new(
                std::io::ErrorKind::NotConnected,
                "PCB serial port not connected",
            ));
        }
        write_all_fd(fd, cmd.as_bytes())
    }

    /// Signals the reader thread to exit cleanly.
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
}

impl Drop for PcbReaderHandle {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn reader_thread_loop(
    cfg: PcbReaderConfig,
    stop: Arc<AtomicBool>,
    active_fd: Arc<AtomicI32>,
    hub: Arc<PcbTelemetryHub>,
) {
    let mut parser = StreamParser::new();
    // Fixed stack read buffer -> zero heap allocations on hot path!
    let mut rx_buf = [0u8; 512];

    while !stop.load(Ordering::Acquire) {
        let path = resolve_device_path(&cfg);
        let fd = match open_raw_serial(&path, cfg.baud_rate) {
            Ok(fd) => fd,
            Err(err) => {
                debug!(path = %path.display(), error = %err, "waiting for hand PCB serial port");
                hub.set_online(false);
                sleep_interruptible(&stop, cfg.reconnect_delay);
                continue;
            }
        };

        info!(path = %path.display(), baud = cfg.baud_rate, "connected to STM32G431 Rev-B2 hand PCB");
        active_fd.store(fd, Ordering::Release);
        hub.set_online(true);
        parser.reset();

        // Snapshot safety callbacks once per connection so hot-path RX touches zero mutexes.
        let cached_cbs = hub.snapshot_callbacks();

        // Request initial STATUS JSON and start 4-tier binary streaming (`0x03`).
        let init_cmd = format!(
            "STATUS\nRATE {}\nSTREAM FULL\n",
            cfg.stream_rate_hz.clamp(1, 1000)
        );
        let _ = write_all_fd(fd, init_cmd.as_bytes());
        let mut last_status_req = Instant::now();

        while !stop.load(Ordering::Acquire) {
            if !cfg.status_poll_interval.is_zero()
                && last_status_req.elapsed() >= cfg.status_poll_interval
            {
                last_status_req = Instant::now();
                let _ = write_all_fd(fd, b"STATUS\n");
            }
            let mut pfd = libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            };
            // 5 ms poll wait: zero busy-spin CPU overhead + fast shutdown detection.
            // SAFETY: `pfd` is a valid stack pointer to one `pollfd`.
            let prc = unsafe { libc::poll(&mut pfd, 1, 5) };
            if prc < 0 {
                let err = std::io::Error::last_os_error();
                if err.kind() == std::io::ErrorKind::Interrupted {
                    continue;
                }
                warn!(error = %err, "PCB serial poll error; reconnecting");
                break;
            }
            if prc == 0 {
                continue;
            }
            if (pfd.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL)) != 0 {
                warn!("PCB serial hangup/error; reconnecting");
                break;
            }
            if (pfd.revents & libc::POLLIN) != 0 {
                // SAFETY: `rx_buf` is valid writable stack storage of 512 bytes.
                let n = unsafe { libc::read(fd, rx_buf.as_mut_ptr().cast(), rx_buf.len()) };
                if n > 0 {
                    parser.feed_bytes(&rx_buf[..n as usize], |pkt| match pkt {
                        ParsedPacket::Telemetry(t) => {
                            hub.publish_fast(&t, &cached_cbs);
                        }
                        ParsedPacket::StatusJson(status, telem) => {
                            hub.update_status_json(*status);
                            // While binary 0x03 frames stream, they are the authoritative
                            // high-rate source; only fall back to the coarser STATUS snapshot
                            // when no fresh streamed sample exists.
                            let stream_fresh = hub.latest().is_some_and(|last| {
                                telem.recv_us.saturating_sub(last.recv_us) < 200_000
                            });
                            if !stream_fresh {
                                hub.publish_fast(&telem, &cached_cbs);
                            }
                        }
                        ParsedPacket::TextLine { text, .. } => {
                            debug!(line = text, "PCB text line");
                        }
                    });
                    hub.record_bad_crc(parser.stats.bad_crc);
                } else if n == 0 {
                    warn!("PCB serial EOF; reconnecting");
                    break;
                } else {
                    let err = std::io::Error::last_os_error();
                    if err.kind() == std::io::ErrorKind::WouldBlock
                        || err.kind() == std::io::ErrorKind::Interrupted
                    {
                        continue;
                    }
                    warn!(error = %err, "PCB serial read error; reconnecting");
                    break;
                }
            }
        }

        active_fd.store(-1, Ordering::Release);
        hub.set_online(false);
        // SAFETY: `fd` was opened by `open_raw_serial` and is no longer published in `active_fd`.
        unsafe {
            libc::close(fd);
        }
        if !stop.load(Ordering::Acquire) {
            sleep_interruptible(&stop, cfg.reconnect_delay);
        }
    }
}

fn resolve_device_path(cfg: &PcbReaderConfig) -> PathBuf {
    resolve_device_path_in(cfg, Path::new("/dev"), Path::new("/sys/class/tty"))
}

fn resolve_device_path_in(
    cfg: &PcbReaderConfig,
    dev_dir: &Path,
    sys_class_tty: &Path,
) -> PathBuf {
    if cfg.device_path.exists() || !cfg.fallback_tty_acm {
        return cfg.device_path.clone();
    }
    for idx in 0..4 {
        let tty_name = format!("ttyACM{idx}");
        let cand = dev_dir.join(&tty_name);
        if !cand.exists() {
            continue;
        }
        if is_hand_pcb_tty_with_sysfs(&cand, sys_class_tty) {
            return cand;
        }
        let detected = read_tty_usb_vid_pid_from_sysfs(sys_class_tty, &tty_name);
        debug!(
            path = %cand.display(),
            usb_vid_pid = ?detected,
            "skipping non-PCB /dev/ttyACM* candidate during fallback probe"
        );
    }
    cfg.device_path.clone()
}

fn sleep_interruptible(stop: &AtomicBool, dur: Duration) {
    let step = Duration::from_millis(20);
    let mut rem = dur;
    while !rem.is_zero() && !stop.load(Ordering::Acquire) {
        let s = rem.min(step);
        thread::sleep(s);
        rem = rem.saturating_sub(s);
    }
}

/// Opens a Linux serial/TTY device in raw, zero-buffering, non-blocking `O_NOCTTY` mode.
pub fn open_raw_serial(path: &std::path::Path, baud_rate: u32) -> Result<RawFd, PcbSerialError> {
    let speed = baud_to_speed_t(baud_rate).ok_or(PcbSerialError::UnsupportedBaud(baud_rate))?;
    let path_str = path.to_string_lossy().into_owned();
    let cpath = CString::new(path_str.as_bytes())
        .map_err(|_| PcbSerialError::InvalidPath(path_str.clone()))?;

    // SAFETY: `cpath` is a valid NUL-terminated path.
    let fd = unsafe {
        libc::open(
            cpath.as_ptr(),
            libc::O_RDWR | libc::O_NOCTTY | libc::O_NONBLOCK | libc::O_CLOEXEC,
        )
    };
    if fd < 0 {
        return Err(PcbSerialError::Io {
            path: path_str,
            source: std::io::Error::last_os_error(),
        });
    }

    if let Err(e) = configure_raw_termios(fd, speed) {
        // SAFETY: closing failed fd before returning error.
        unsafe {
            libc::close(fd);
        }
        return Err(PcbSerialError::Io {
            path: path_str,
            source: e,
        });
    }

    Ok(fd)
}

fn baud_to_speed_t(baud: u32) -> Option<libc::speed_t> {
    match baud {
        115_200 => Some(libc::B115200),
        230_400 => Some(libc::B230400),
        460_800 => Some(libc::B460800),
        921_600 => Some(libc::B921600),
        _ => None,
    }
}

fn configure_raw_termios(fd: RawFd, speed: libc::speed_t) -> std::io::Result<()> {
    // SAFETY: zero-initialized termios populated by `tcgetattr`.
    let mut tio: libc::termios = unsafe { std::mem::zeroed() };
    if unsafe { libc::tcgetattr(fd, &mut tio) } != 0 {
        return Err(std::io::Error::last_os_error());
    }

    // SAFETY: `cfmakeraw` configures 8N1 raw byte stream without canonical buffering or echo.
    unsafe {
        libc::cfmakeraw(&mut tio);
    }
    tio.c_cflag |= libc::CLOCAL | libc::CREAD;
    tio.c_cflag &= !(libc::CSTOPB | libc::PARENB | libc::CRTSCTS);
    tio.c_cc[libc::VMIN] = 0;
    tio.c_cc[libc::VTIME] = 0;

    if unsafe { libc::cfsetspeed(&mut tio, speed) } != 0 {
        return Err(std::io::Error::last_os_error());
    }
    if unsafe { libc::tcsetattr(fd, libc::TCSANOW, &tio) } != 0 {
        return Err(std::io::Error::last_os_error());
    }
    // Flush stale pre-open RX bytes so parser locks cleanly onto fresh packets.
    unsafe {
        libc::tcflush(fd, libc::TCIFLUSH);
    }
    Ok(())
}

fn write_all_fd(fd: RawFd, mut data: &[u8]) -> std::io::Result<()> {
    while !data.is_empty() {
        // SAFETY: `data` slice pointer and length are valid.
        let n = unsafe { libc::write(fd, data.as_ptr().cast(), data.len()) };
        if n > 0 {
            data = &data[n as usize..];
        } else {
            let err = std::io::Error::last_os_error();
            if err.kind() == std::io::ErrorKind::Interrupted {
                continue;
            }
            return Err(err);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    #[test]
    fn vid_pid_filter_accepts_only_known_hand_pcb_ids() {
        // Known hand PCB USB VID:PIDs
        assert!(is_known_hand_pcb_vid_pid("0483", "5740")); // STM32G431 Rev-B2
        assert!(is_known_hand_pcb_vid_pid("0483\n", "5740\r\n"));
        assert!(is_known_hand_pcb_vid_pid("2E8A", "000A")); // RP2040 prototype
        assert!(is_known_hand_pcb_vid_pid("0x1a86", "0xFE0C")); // CH32X035 prototype

        // Must NEVER steal Feetech SO-101 CH343, ESP32 CP2102, CH340, FTDI, or unknown devices!
        assert!(!is_known_hand_pcb_vid_pid("1a86", "55d3")); // CH343 Feetech SO-101 bus
        assert!(!is_known_hand_pcb_vid_pid("10c4", "ea60")); // CP2102 ESP32
        assert!(!is_known_hand_pcb_vid_pid("1a86", "7523")); // CH340
        assert!(!is_known_hand_pcb_vid_pid("0403", "6001")); // FTDI FT232R
        assert!(!is_known_hand_pcb_vid_pid("", ""));
    }

    #[test]
    fn fallback_tty_acm_skips_ch343_and_cp2102_and_selects_stm32_pcb() {
        let base = std::env::temp_dir().join(format!(
            "picker_pcb_sysfs_test_{}_{}",
            std::process::id(),
            picker_core::monotonic_ns()
        ));
        let dev_dir = base.join("dev");
        let sys_tty = base.join("sys/class/tty");
        let usb_root = base.join("sys/devices/usb1/1-1");
        std::fs::create_dir_all(&dev_dir).unwrap();
        std::fs::create_dir_all(&sys_tty).unwrap();

        let make_mock_acm = |tty_name: &str, usb_port: &str, vid: &str, pid: &str| {
            std::fs::write(dev_dir.join(tty_name), b"").unwrap();
            let dev_usb = usb_root.join(usb_port);
            let iface = dev_usb.join(format!("{usb_port}:1.0"));
            std::fs::create_dir_all(&iface).unwrap();
            std::fs::write(dev_usb.join("idVendor"), format!("{vid}\n")).unwrap();
            std::fs::write(dev_usb.join("idProduct"), format!("{pid}\n")).unwrap();
            let tty_dir = sys_tty.join(tty_name);
            std::fs::create_dir_all(&tty_dir).unwrap();
            symlink(&iface, tty_dir.join("device")).unwrap();
        };

        // ttyACM0 = CH343 Feetech SO-101 servo controller (MUST BE SKIPPED!)
        make_mock_acm("ttyACM0", "1-1.2", "1a86", "55d3");
        // ttyACM1 = CP2102 ESP32 (MUST BE SKIPPED!)
        make_mock_acm("ttyACM1", "1-1.3", "10c4", "ea60");
        // ttyACM2 = Unknown / missing sysfs metadata (MUST BE SKIPPED!)
        std::fs::write(dev_dir.join("ttyACM2"), b"").unwrap();

        let cfg = PcbReaderConfig {
            device_path: dev_dir.join("picker-hand-pcb"),
            fallback_tty_acm: true,
            ..Default::default()
        };

        // Without any matching STM32/hand PCB present, MUST NOT steal ttyACM0..2!
        let none_found = resolve_device_path_in(&cfg, &dev_dir, &sys_tty);
        assert_eq!(none_found, cfg.device_path);
        assert!(!is_hand_pcb_tty_with_sysfs(&dev_dir.join("ttyACM0"), &sys_tty));
        assert!(!is_hand_pcb_tty_with_sysfs(&dev_dir.join("ttyACM1"), &sys_tty));
        assert!(!is_hand_pcb_tty_with_sysfs(&dev_dir.join("ttyACM2"), &sys_tty));

        // Now attach STM32G431 Rev-B2 hand PCB on ttyACM3 -> MUST select ttyACM3!
        make_mock_acm("ttyACM3", "1-1.4", "0483", "5740");
        assert!(is_hand_pcb_tty_with_sysfs(&dev_dir.join("ttyACM3"), &sys_tty));
        let found = resolve_device_path_in(&cfg, &dev_dir, &sys_tty);
        assert_eq!(found, dev_dir.join("ttyACM3"));

        let _ = std::fs::remove_dir_all(&base);
    }
}
