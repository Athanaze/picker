//! Pure-Rust Linux half-duplex 1 Mbps UART `SerialServoBus` with lock-bypassing `< 200 us` E-STOP.

use std::ffi::CString;
use std::os::fd::RawFd;
use std::path::PathBuf;
use std::sync::atomic::{AtomicI32, Ordering};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use picker_core::{
    monotonic_us, CrashReason, JointTelemetry, ServoJointState, STS3215_MAX_TORQUE_LIMIT,
};
use thiserror::Error;
use tracing::{error, info};

use crate::protocol::{
    decode_sign_magnitude, decode_status_packet, decode_sts3215_telemetry, encode_ping,
    encode_read, encode_sync_write, encode_write, encode_write_pos_ex, PacketDecodeError,
    ServoSeries, StatusPacket, BROADCAST_TORQUE_ON, ESTOP_BROADCAST_TORQUE_OFF,
    REG_GOAL_POSITION_L, REG_PRESENT_POSITION_L, REG_TORQUE_ENABLE, REG_TORQUE_LIMIT_L,
    STS3215_TELEMETRY_LEN, STS3215_TELEMETRY_START_REG,
};

const DEFAULT_READ_RETRIES: usize = 3;
const UNICAST_WRITE_REPLY_TIMEOUT_MS: i32 = 4;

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
    #[error("servo ID {id} overcurrent guard triggered ({current_ma:.1} mA > {limit_ma:.1} mA)")]
    Overcurrent {
        id: u8,
        current_ma: f32,
        limit_ma: f32,
    },
    #[error("servo ID {id} hardware fault status=0x{status:02x} (current={current_ma:.1} mA)")]
    HardwareFault { id: u8, status: u8, current_ma: f32 },
}

/// Hardware or mock Feetech bus interface.
pub trait ServoBus: Send + Sync {
    fn series(&self) -> ServoSeries;
    fn ping(&self, id: u8) -> Result<bool, ServoError>;
    fn set_torque(&self, id: u8, enable: bool) -> Result<(), ServoError>;
    /// Broadcasts torque enable/disable to all servos on the bus (`ESTOP_BROADCAST_TORQUE_OFF` when `false`).
    fn set_torque_all(&self, enabled: bool) -> Result<(), ServoError>;
    /// Atomically writes `(id, goal_ticks, speed_ticks)` for all listed joints via `SYNC_WRITE`.
    fn sync_write_targets(&self, targets: &[(u8, u16, u16)]) -> Result<(), ServoError>;
    /// Live-verified Feetech write sequence:
    /// `Torque_Enable (40) = 1` -> `Torque_Limit (48)` -> burst `WritePosEx (41..=47)`.
    fn write_pos_ex(
        &self,
        id: u8,
        acc: u8,
        goal_ticks: u16,
        time_ms: u16,
        speed: u16,
        torque_limit: u16,
    ) -> Result<(), ServoError>;
    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError>;
    /// Reads full STS3215 RAM `56..=70` (15 bytes) + `Torque_Enable (40)` with retries & checksum validation.
    fn read_joint_telemetry(&self, id: u8) -> Result<JointTelemetry, ServoError>;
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
            reply_timeout_ms: 12,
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

    fn active_fd(&self) -> Result<RawFd, ServoError> {
        let fd = self.raw_fd.load(Ordering::Acquire);
        if fd < 0 {
            return Err(ServoError::Io(std::io::Error::new(
                std::io::ErrorKind::NotConnected,
                "servo bus closed",
            )));
        }
        Ok(fd)
    }

    fn write_and_read_reply(&self, tx: &[u8], expected_len: usize) -> Result<Vec<u8>, ServoError> {
        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.active_fd()?;
        unsafe {
            libc::tcflush(fd, libc::TCIFLUSH);
        }
        write_all_fd(fd, tx)?;
        read_raw_until(fd, expected_len, self.cfg.reply_timeout_ms)
    }

    fn read_register_with_retry(
        &self,
        id: u8,
        start_addr: u8,
        read_len: u8,
        retries: usize,
    ) -> Result<StatusPacket, ServoError> {
        let tx = encode_read(id, start_addr, read_len);
        let expected_len = 6 + read_len as usize;
        let attempts = retries.max(1);
        let mut last_err = ServoError::Timeout(id);

        for attempt in 0..attempts {
            let rx = {
                let _guard = self.io_lock.lock().expect("servo io_lock");
                let fd = self.active_fd()?;
                unsafe {
                    libc::tcflush(fd, libc::TCIFLUSH);
                }
                write_all_fd(fd, &tx)?;
                read_status_frame_locked(fd, id, read_len as usize, self.cfg.reply_timeout_ms)?
            };

            match rx {
                Ok(pkt) => return Ok(pkt),
                Err(err) => {
                    last_err = err;
                    if attempt + 1 < attempts {
                        thread::sleep(Duration::from_millis(1));
                    }
                }
            }
        }
        let _ = expected_len;
        Err(last_err)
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
        let fd = self.active_fd()?;
        write_all_fd(fd, &tx[..n])?;
        if id != crate::protocol::BROADCAST_ID {
            let _ = read_raw_until(fd, 6, UNICAST_WRITE_REPLY_TIMEOUT_MS);
        }
        Ok(())
    }

    fn set_torque_all(&self, enabled: bool) -> Result<(), ServoError> {
        let frame = if enabled {
            &BROADCAST_TORQUE_ON
        } else {
            &ESTOP_BROADCAST_TORQUE_OFF
        };
        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.active_fd()?;
        write_all_fd(fd, frame)?;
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
        let fd = self.active_fd()?;
        write_all_fd(fd, &tx[..n])?;
        Ok(())
    }

    fn write_pos_ex(
        &self,
        id: u8,
        acc: u8,
        goal_ticks: u16,
        time_ms: u16,
        speed: u16,
        torque_limit: u16,
    ) -> Result<(), ServoError> {
        // Exact live-verified Feetech write order:
        //   1) Torque_Enable (reg 40) = 1
        //   2) Torque_Limit  (reg 48) = clamped torque_limit
        //   3) Burst WritePosEx (regs 41..=47) = [acc, pos_lo, pos_hi, time_lo, time_hi, spd_lo, spd_hi]
        let mut tx_en = [0u8; 8];
        let n_en = encode_write(id, REG_TORQUE_ENABLE, &[0x01], &mut tx_en)
            .ok_or(ServoError::EncodeOverflow)?;

        let tq_bytes = self
            .cfg
            .series
            .encode_u16(torque_limit.min(STS3215_MAX_TORQUE_LIMIT));
        let mut tx_tq = [0u8; 9];
        let n_tq = encode_write(id, REG_TORQUE_LIMIT_L, &tq_bytes, &mut tx_tq)
            .ok_or(ServoError::EncodeOverflow)?;

        let mut tx_pos = [0u8; 16];
        let n_pos = encode_write_pos_ex(
            self.cfg.series,
            id,
            acc,
            goal_ticks,
            time_ms,
            speed,
            &mut tx_pos,
        )
        .ok_or(ServoError::EncodeOverflow)?;

        let _guard = self.io_lock.lock().expect("servo io_lock");
        let fd = self.active_fd()?;

        let send_step = |frame: &[u8]| -> Result<(), ServoError> {
            unsafe {
                libc::tcflush(fd, libc::TCIFLUSH);
            }
            write_all_fd(fd, frame)?;
            if id != crate::protocol::BROADCAST_ID {
                let _ = read_raw_until(fd, 6, UNICAST_WRITE_REPLY_TIMEOUT_MS);
            }
            Ok(())
        };

        send_step(&tx_en[..n_en])?;
        send_step(&tx_tq[..n_tq])?;
        send_step(&tx_pos[..n_pos])?;
        Ok(())
    }

    fn read_feedback(&self, id: u8) -> Result<ServoJointState, ServoError> {
        // Read 8 consecutive bytes starting at PRESENT_POSITION_L (0x38..0x3F):
        // pos(2), speed(2), load(2), voltage(1), temp(1).
        let pkt = self.read_register_with_retry(id, REG_PRESENT_POSITION_L, 8, DEFAULT_READ_RETRIES)?;
        let pos = self.cfg.series.decode_u16([pkt.params[0], pkt.params[1]]);
        let spd_raw = self.cfg.series.decode_u16([pkt.params[2], pkt.params[3]]);
        let load_raw = self.cfg.series.decode_u16([pkt.params[4], pkt.params[5]]);
        let (spd, load, pos_rad) = match self.cfg.series {
            ServoSeries::Sts3215 => (
                decode_sign_magnitude(spd_raw, 15),
                decode_sign_magnitude(load_raw, 10),
                (pos as f32 - 2048.0) * (2.0 * std::f32::consts::PI / 4096.0),
            ),
            ServoSeries::Scs0009 => (
                decode_sign_magnitude(spd_raw, 15),
                decode_sign_magnitude(load_raw, 10),
                (pos as f32 - 512.0) * (300.0 * std::f32::consts::PI / (180.0 * 1024.0)),
            ),
        };
        let voltage_dv = pkt.params[6];
        let temp_c = pkt.params[7];

        Ok(ServoJointState {
            id,
            position_ticks: pos,
            position_rad: pos_rad,
            speed_ticks: spd,
            load_raw: load,
            voltage_dv,
            temp_c,
            torque_enabled: true,
            online: true,
        })
    }

    fn read_joint_telemetry(&self, id: u8) -> Result<JointTelemetry, ServoError> {
        match self.cfg.series {
            ServoSeries::Sts3215 => {
                // 1. Read STS3215 RAM 56..=70 (15 bytes) with retries & checksum validation.
                let ram_pkt = self.read_register_with_retry(
                    id,
                    STS3215_TELEMETRY_START_REG,
                    STS3215_TELEMETRY_LEN,
                    DEFAULT_READ_RETRIES,
                )?;
                // 2. Read Torque_Enable (reg 40, 1 byte) with retries & checksum validation.
                let tq_pkt = self.read_register_with_retry(
                    id,
                    REG_TORQUE_ENABLE,
                    1,
                    DEFAULT_READ_RETRIES,
                )?;
                let torque_enabled = tq_pkt.params.first().copied().unwrap_or(0) != 0;
                let (jt, _spd) = decode_sts3215_telemetry(
                    id,
                    &ram_pkt.params,
                    ram_pkt.error,
                    torque_enabled,
                )
                .ok_or(ServoError::Timeout(id))?;
                Ok(jt)
            }
            ServoSeries::Scs0009 => {
                let ram_pkt = self.read_register_with_retry(
                    id,
                    REG_PRESENT_POSITION_L,
                    8,
                    DEFAULT_READ_RETRIES,
                )?;
                let tq_pkt = self.read_register_with_retry(
                    id,
                    REG_TORQUE_ENABLE,
                    1,
                    DEFAULT_READ_RETRIES,
                )?;
                let pos_ticks = self
                    .cfg
                    .series
                    .decode_u16([ram_pkt.params[0], ram_pkt.params[1]]);
                let load_raw = self
                    .cfg
                    .series
                    .decode_u16([ram_pkt.params[4], ram_pkt.params[5]]);
                let deg = (pos_ticks as f32 - 512.0) * (300.0 / 1024.0);
                let rad = deg.to_radians();
                Ok(JointTelemetry {
                    id,
                    pos_ticks,
                    rad,
                    deg,
                    load: decode_sign_magnitude(load_raw, 10),
                    current_ma: 0.0,
                    voltage_v: ram_pkt.params[6] as f32 * 0.1,
                    temp_c: ram_pkt.params[7],
                    status: ram_pkt.error,
                    torque_enabled: tq_pkt.params.first().copied().unwrap_or(0) != 0,
                    min_ticks: 0,
                    max_ticks: 1023,
                    valid: true,
                })
            }
        }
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
    unsafe {
        libc::tcflush(fd, libc::TCIOFLUSH);
    }
    Ok(())
}

fn read_raw_until(fd: RawFd, expected_len: usize, timeout_ms: i32) -> Result<Vec<u8>, ServoError> {
    let mut rx = Vec::with_capacity(expected_len.max(16));
    let mut tmp = [0u8; 64];
    let deadline_us = monotonic_us() + (timeout_ms.max(1) as u64) * 1_000;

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
        if rc < 0 {
            let err = std::io::Error::last_os_error();
            if err.kind() == std::io::ErrorKind::Interrupted {
                continue;
            }
            return Err(ServoError::Io(err));
        }
        if rc == 0 {
            break;
        }
        let n = unsafe { libc::read(fd, tmp.as_mut_ptr().cast(), tmp.len()) };
        if n > 0 {
            rx.extend_from_slice(&tmp[..n as usize]);
        } else if n < 0 {
            let err = std::io::Error::last_os_error();
            if err.kind() == std::io::ErrorKind::Interrupted
                || err.kind() == std::io::ErrorKind::WouldBlock
            {
                continue;
            }
            return Err(ServoError::Io(err));
        }
    }
    Ok(rx)
}

fn read_status_frame_locked(
    fd: RawFd,
    expected_id: u8,
    expected_param_len: usize,
    timeout_ms: i32,
) -> Result<Result<StatusPacket, ServoError>, ServoError> {
    let expected_len = 6 + expected_param_len;
    let mut rx = Vec::with_capacity(expected_len + 16);
    let mut tmp = [0u8; 64];
    let deadline_us = monotonic_us() + (timeout_ms.max(1) as u64) * 1_000;
    let mut last_decode_err: Option<PacketDecodeError> = None;

    while rx.len() < expected_len + 32 {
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
        if rc < 0 {
            let err = std::io::Error::last_os_error();
            if err.kind() == std::io::ErrorKind::Interrupted {
                continue;
            }
            return Err(ServoError::Io(err));
        }
        if rc == 0 {
            break;
        }
        let n = unsafe { libc::read(fd, tmp.as_mut_ptr().cast(), tmp.len()) };
        if n > 0 {
            rx.extend_from_slice(&tmp[..n as usize]);
            if rx.len() >= expected_len {
                match decode_status_packet(&rx) {
                    Ok((pkt, _)) => {
                        if pkt.id == expected_id && pkt.params.len() == expected_param_len {
                            return Ok(Ok(pkt));
                        }
                        last_decode_err = None;
                    }
                    Err(PacketDecodeError::TooShort(_)) | Err(PacketDecodeError::MissingSync) => {}
                    Err(e) => {
                        last_decode_err = Some(e);
                    }
                }
            }
        } else if n < 0 {
            let err = std::io::Error::last_os_error();
            if err.kind() == std::io::ErrorKind::Interrupted
                || err.kind() == std::io::ErrorKind::WouldBlock
            {
                continue;
            }
            return Err(ServoError::Io(err));
        }
    }

    if let Some(e) = last_decode_err {
        Ok(Err(ServoError::Decode(e)))
    } else {
        Ok(Err(ServoError::Timeout(expected_id)))
    }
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
            if err.kind() == std::io::ErrorKind::WouldBlock {
                let mut pfd = libc::pollfd {
                    fd,
                    events: libc::POLLOUT,
                    revents: 0,
                };
                let _ = unsafe { libc::poll(&mut pfd, 1, 5) };
                continue;
            }
            return Err(err);
        }
    }
    Ok(())
}
