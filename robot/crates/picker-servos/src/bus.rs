//! Pure-Rust Linux half-duplex 1 Mbps UART `SerialServoBus` with lock-bypassing `< 200 us` E-STOP.

use std::ffi::CString;
use std::os::fd::RawFd;
use std::path::PathBuf;
use std::sync::atomic::{AtomicI32, Ordering};
use std::sync::Mutex;

use picker_core::{monotonic_us, CrashReason, ServoJointState};
use thiserror::Error;
use tracing::{error, info};

use crate::protocol::{
    decode_status_packet, encode_ping, encode_read, encode_sync_write, encode_write,
    PacketDecodeError, ServoSeries, ESTOP_BROADCAST_TORQUE_OFF, REG_GOAL_POSITION_L,
    REG_PRESENT_POSITION_L, REG_TORQUE_ENABLE,
};

#[derive(Debug, Error)]
pub enum ServoError {
    #[error("invalid serial device path: {0}")]
    InvalidPath(String),
    #[error("unsupported servo baud rate {0} (supported: 115200, 500000, 1000000)")]
    UnsupportedBaud(u32),
    #[error("servo bus I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("servo packet decode error: {0}")]
    Decode(#[from] PacketDecodeError),
    #[error("servo ID {0} did not reply within timeout")]
    Timeout(u8),
    #[error("packet encoding overflow")]
    EncodeOverflow,
}

/// Hardware or mock Feetech bus interface.
pub trait ServoBus: Send + Sync {
    fn series(&self) -> ServoSeries;
    fn ping(&self, id: u8) -> Result<bool, ServoError>;
    fn set_torque(&self, id: u8, enable: bool) -> Result<(), ServoError>;
    /// Atomically writes `(id, goal_ticks, speed_ticks)` for all listed joints via `SYNC_WRITE`.
    fn sync_write_targets(&self, targets: &[(u8, u16, u16)]) -> Result<(), ServoError>;
    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError>;
    /// Preemptive, zero-allocation E-STOP that bypasses normal command locks!
    fn hard_stop_now(&self, reason: CrashReason) -> u64;
}

#[derive(Debug, Clone)]
pub struct ServoBusConfig {
    pub name: String,
    pub device_path: PathBuf,
    pub baud_rate: u32,
    pub series: ServoSeries,
    pub reply_timeout_ms: i32,
}

impl ServoBusConfig {
    pub fn so101(device_path: impl Into<PathBuf>) -> Self {
        Self {
            name: "so101-arm".to_string(),
            device_path: device_path.into(),
            baud_rate: 1_000_000,
            series: ServoSeries::Sts3215,
            reply_timeout_ms: 8,
        }
    }

    pub fn amazing_hand(device_path: impl Into<PathBuf>) -> Self {
        Self {
            name: "amazing-hand".to_string(),
            device_path: device_path.into(),
            baud_rate: 1_000_000,
            series: ServoSeries::Scs0009,
            reply_timeout_ms: 8,
        }
    }
}

/// Real Linux UART Feetech bus (`termios` `B1000000`, zero C library deps).
///
/// Stores `raw_fd` in an `AtomicI32` alongside `io_lock` so `hard_stop_now()` writes the
/// compile-time `ESTOP_BROADCAST_TORQUE_OFF` 8-byte frame straight to the UART without
/// ever blocking on `io_lock`!
pub struct SerialServoBus {
    cfg: ServoBusConfig,
    raw_fd: AtomicI32,
    io_lock: Mutex<()>,
}

impl SerialServoBus {
    pub fn open(cfg: ServoBusConfig) -> Result<Self, ServoError> {
        let speed = baud_to_speed(cfg.baud_rate)
            .ok_or(ServoError::UnsupportedBaud(cfg.baud_rate))?;
        let path_str = cfg.device_path.to_string_lossy().into_owned();
        let cpath = CString::new(path_str.as_bytes())
            .map_err(|_| ServoError::InvalidPath(path_str.clone()))?;

        // SAFETY: valid NUL-terminated path.
        let fd = unsafe {
            libc::open(
                cpath.as_ptr(),
                libc::O_RDWR | libc::O_NOCTTY | libc::O_NONBLOCK | libc::O_CLOEXEC,
            )
        };
        if fd < 0 {
            return Err(ServoError::Io(std::io::Error::last_os_error()));
        }

        if let Err(e) = configure_servo_termios(fd, speed) {
            unsafe {
                libc::close(fd);
            }
            return Err(ServoError::Io(e));
        }

        info!(
            bus = %cfg.name,
            path = %cfg.device_path.display(),
            baud = cfg.baud_rate,
            "opened Feetech half-duplex servo bus"
        );
        Ok(Self {
            cfg,
            raw_fd: AtomicI32::new(fd),
            io_lock: Mutex::new(()),
        })
    }

    fn write_and_read_reply(&self, tx: &[u8], expected_len: usize) -> Result<Vec<u8>, ServoError> {
        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.raw_fd.load(Ordering::Acquire);
        if fd < 0 {
            return Err(ServoError::Io(std::io::Error::new(
                std::io::ErrorKind::NotConnected,
                "servo bus closed",
            )));
        }
        unsafe {
            libc::tcflush(fd, libc::TCIFLUSH);
        }
        write_all_fd(fd, tx)?;

        let mut rx = Vec::with_capacity(expected_len.max(16));
        let mut tmp = [0u8; 64];
        let deadline_us = monotonic_us() + (self.cfg.reply_timeout_ms.max(1) as u64) * 1_000;

        while rx.len() < expected_len {
            let now = monotonic_us();
            if now >= deadline_us {
                break;
            }
            let rem_ms = ((deadline_us - now) / 1_000).max(1) as i32;
            let mut pfd = libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            };
            let rc = unsafe { libc::poll(&mut pfd, 1, rem_ms) };
            if rc <= 0 {
                break;
            }
            let n = unsafe { libc::read(fd, tmp.as_mut_ptr().cast(), tmp.len()) };
            if n > 0 {
                rx.extend_from_slice(&tmp[..n as usize]);
            }
        }
        Ok(rx)
    }
}

impl Drop for SerialServoBus {
    fn drop(&mut self) {
        let fd = self.raw_fd.swap(-1, Ordering::AcqRel);
        if fd >= 0 {
            // Leave bus safely torque-disabled on clean shutdown.
            let _ = unsafe {
                libc::write(
                    fd,
                    ESTOP_BROADCAST_TORQUE_OFF.as_ptr().cast(),
                    ESTOP_BROADCAST_TORQUE_OFF.len(),
                )
            };
            unsafe {
                libc::close(fd);
            }
        }
    }
}

impl ServoBus for SerialServoBus {
    fn series(&self) -> ServoSeries {
        self.cfg.series
    }

    fn ping(&self, id: u8) -> Result<bool, ServoError> {
        let tx = encode_ping(id);
        let rx = self.write_and_read_reply(&tx, 6)?;
        if rx.len() < 6 {
            return Ok(false);
        }
        let (pkt, _) = decode_status_packet(&rx)?;
        Ok(pkt.id == id && pkt.error == 0)
    }

    fn set_torque(&self, id: u8, enable: bool) -> Result<(), ServoError> {
        let mut tx = [0u8; 8];
        let n = encode_write(id, REG_TORQUE_ENABLE, &[u8::from(enable)], &mut tx)
            .ok_or(ServoError::EncodeOverflow)?;
        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.raw_fd.load(Ordering::Acquire);
        write_all_fd(fd, &tx[..n])?;
        Ok(())
    }

    fn sync_write_targets(&self, targets: &[(u8, u16, u16)]) -> Result<(), ServoError> {
        if targets.is_empty() {
            return Ok(());
        }
        let mut payloads = [[0u8; 6]; 16];
        let mut entries: Vec<(u8, &[u8])> = Vec::with_capacity(targets.len().min(16));
        for (i, &(_id, pos, speed)) in targets.iter().take(16).enumerate() {
            let p = self.cfg.series.encode_u16(pos);
            let s = self.cfg.series.encode_u16(speed);
            payloads[i] = [p[0], p[1], 0x00, 0x00, s[0], s[1]];
        }
        for (i, &(id, _, _)) in targets.iter().take(16).enumerate() {
            entries.push((id, &payloads[i]));
        }
        let mut tx = [0u8; 256];
        let n = encode_sync_write(REG_GOAL_POSITION_L, 6, &entries, &mut tx)
            .ok_or(ServoError::EncodeOverflow)?;
        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.raw_fd.load(Ordering::Acquire);
        write_all_fd(fd, &tx[..n])?;
        Ok(())
    }

    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError> {
        // Read 8 consecutive bytes starting at PRESENT_POSITION_L (0x38..0x3F):
        // pos(2), speed(2), load(2), voltage(1), temp(1).
        let tx = encode_read(id, REG_PRESENT_POSITION_L, 8);
        let rx = self.write_and_read_reply(&tx, 14)?;
        if rx.len() < 14 {
            return Err(ServoError::Timeout(id));
        }
        let (pkt, _) = decode_status_packet(&rx)?;
        if pkt.params.len() < 8 {
            return Err(ServoError::Timeout(id));
        }
        let pos = self.cfg.series.decode_u16([pkt.params[0], pkt.params[1]]);
        let spd = self.cfg.series.decode_u16([pkt.params[2], pkt.params[3]]) as i16;
        let load = self.cfg.series.decode_u16([pkt.params[4], pkt.params[5]]) as i16;
        let voltage_dv = pkt.params[6];
        let temp_c = pkt.params[7];

        Ok(ServoJointState {
            id,
            position_ticks: pos,
            position_rad: 0.0,
            speed_ticks: spd,
            load_raw: load,
            voltage_dv,
            temp_c,
            torque_enabled: true,
            online: true,
        })
    }

    fn hard_stop_now(&self, reason: CrashReason) -> u64 {
        // Bypass `io_lock` completely — single non-blocking syscall with const 8-byte packet!
        let fd = self.raw_fd.load(Ordering::Acquire);
        if fd >= 0 {
            // SAFETY: `ESTOP_BROADCAST_TORQUE_OFF` is a static 8-byte const array.
            let _ = unsafe {
                libc::write(
                    fd,
                    ESTOP_BROADCAST_TORQUE_OFF.as_ptr().cast(),
                    ESTOP_BROADCAST_TORQUE_OFF.len(),
                )
            };
        }
        let ts = monotonic_us();
        error!(bus = %self.cfg.name, ?reason, ts_us = ts, "dispatched preemptive Feetech E-STOP");
        ts
    }
}

fn baud_to_speed(baud: u32) -> Option<libc::speed_t> {
    match baud {
        115_200 => Some(libc::B115200),
        500_000 => Some(libc::B500000),
        1_000_000 => Some(libc::B1000000),
        _ => None,
    }
}

fn configure_servo_termios(fd: RawFd, speed: libc::speed_t) -> std::io::Result<()> {
    let mut tio: libc::termios = unsafe { std::mem::zeroed() };
    if unsafe { libc::tcgetattr(fd, &mut tio) } != 0 {
        return Err(std::io::Error::last_os_error());
    }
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
    Ok(())
}

fn write_all_fd(fd: RawFd, mut data: &[u8]) -> std::io::Result<()> {
    while !data.is_empty() {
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
