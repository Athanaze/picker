//! Pure-Rust Linux serial port driver using `libc` + kernel `TCGETS2`/`TCSETS2`/`BOTHER`
//! (supports arbitrary high baud rates such as `921600` and `2_000_000` on `x86_64`,
//! `aarch64-unknown-linux-musl`, and `armv7`) plus `TIOCMBIC` DTR/RTS control.
//!
//! Zero external C library dependencies.

use std::ffi::CString;
use std::io;
use std::mem::{size_of, zeroed};
use std::os::fd::RawFd;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::{Duration, Instant};

/// Linux `<asm-generic/termbits.h>` `NCCS` length (identical on x86_64, aarch64, arm).
pub const KERNEL_NCCS: usize = 19;

/// Linux `<asm-generic/termbits.h>` `struct termios2` (44 bytes on x86_64, aarch64, arm).
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct KernelTermios2 {
    pub c_iflag: u32,
    pub c_oflag: u32,
    pub c_cflag: u32,
    pub c_lflag: u32,
    pub c_line: u8,
    pub c_cc: [u8; KERNEL_NCCS],
    pub c_ispeed: u32,
    pub c_ospeed: u32,
}

// Linux <asm-generic/ioctl.h> + <asm-generic/ioctls.h> constants (x86_64, aarch64, arm).
const IOC_WRITE: u32 = 1;
const IOC_READ: u32 = 2;

const fn ioc(dir: u32, ty: u8, nr: u8, size: usize) -> u32 {
    (dir << 30) | ((size as u32) << 16) | ((ty as u32) << 8) | (nr as u32)
}

/// `_IOR('T', 0x2A, struct termios2)` = `0x802C_542A`.
pub const TCGETS2: u32 = ioc(IOC_READ, b'T', 0x2A, size_of::<KernelTermios2>());
/// `_IOW('T', 0x2B, struct termios2)` = `0x402C_542B`.
pub const TCSETS2: u32 = ioc(IOC_WRITE, b'T', 0x2B, size_of::<KernelTermios2>());

// Linux <asm-generic/termbits.h> control & baud flags (identical on x86_64, aarch64, arm).
pub const CBAUD: u32 = 0x0000_100F;
pub const BOTHER: u32 = 0x0000_1000;
pub const CIBAUD: u32 = 0x100F_0000;
pub const CS8: u32 = 0x0000_0030;
pub const CSIZE: u32 = 0x0000_0030;
pub const CSTOPB: u32 = 0x0000_0040;
pub const CREAD: u32 = 0x0000_0080;
pub const PARENB: u32 = 0x0000_0100;
pub const HUPCL: u32 = 0x0000_0400;
pub const CLOCAL: u32 = 0x0000_0800;
pub const CRTSCTS: u32 = 0x8000_0000;
pub const VTIME: usize = 5;
pub const VMIN: usize = 6;

// Linux <asm-generic/ioctls.h> & <asm-generic/termios.h> modem control lines.
pub const TIOCMBIC: u32 = 0x5417;
pub const TIOCM_DTR: libc::c_int = 0x0002;
pub const TIOCM_RTS: libc::c_int = 0x0004;

/// Applies raw 8N1 + custom `BOTHER` baud rate configuration to a `KernelTermios2` struct.
pub fn configure_termios2_raw_8n1(tio: &mut KernelTermios2, baud: u32, keep_dtr_rts_low: bool) {
    // Raw 8N1 byte stream: disable all input/output/line-discipline processing.
    tio.c_iflag = 0;
    tio.c_oflag = 0;
    tio.c_lflag = 0;

    tio.c_cflag &= !(CSIZE | PARENB | CSTOPB | CRTSCTS | CBAUD | CIBAUD);
    if keep_dtr_rts_low {
        // Clear HUPCL so closing the port never pulses DTR/RTS and resets an ESP32 DevKit!
        tio.c_cflag &= !HUPCL;
    }
    tio.c_cflag |= CS8 | CLOCAL | CREAD | BOTHER;

    tio.c_cc[VMIN] = 0;
    tio.c_cc[VTIME] = 0;
    tio.c_ispeed = baud;
    tio.c_ospeed = baud;
}

/// Abstract serial transport used by serial camera drivers (real Linux fd or deterministic test mock).
pub(crate) trait SerialIo: Send {
    /// Polls for up to `timeout_ms` ms and reads available bytes into `buf` (`Ok(0)` on timeout).
    fn read_poll(&mut self, buf: &mut [u8], timeout_ms: i32) -> io::Result<usize>;
    /// Writes all bytes in `data` to the serial port.
    fn write_all(&mut self, data: &[u8]) -> io::Result<()>;
    /// Reconfigures the local serial port baud rate live (e.g. `921600` -> `2_000_000`).
    fn set_baud(&mut self, baud: u32) -> io::Result<()>;
    /// Flushes unread RX bytes from the OS input buffer.
    fn flush_input(&mut self) -> io::Result<()>;
    /// Waits for pending TX bytes to drain out of the UART FIFO (best effort).
    fn drain_output(&mut self) -> io::Result<()> {
        Ok(())
    }
    /// Returns `true` when backed by a real OS serial device (enables hardware IRQ batching).
    fn is_hardware(&self) -> bool {
        false
    }
}

/// Real Linux serial port backed by a raw file descriptor, `TCSETS2`/`BOTHER`, and `TIOCMBIC`.
pub struct LinuxSerialPort {
    fd: RawFd,
    baud: u32,
    deassert_dtr_rts: bool,
}

impl LinuxSerialPort {
    /// Opens a Linux serial device in raw 8N1 non-blocking mode at `baud`.
    ///
    /// When `clear_hupcl` is `true` (required for ESP32 DevKit OV7670 on CP2102 `/dev/ttyUSB0`),
    /// clears `HUPCL` so `DTR=1, RTS=1` stay continuously steady across `open()` and `close()`.
    /// Lowering DTR/RTS via `TIOCMBIC` right after `open()` creates a falling edge on the DevKit
    /// auto-reset circuit that resets the ESP32 and can trip the `GPIO12/D6` strapping pin.
    pub fn open(path: &Path, baud: u32, clear_hupcl: bool) -> io::Result<Self> {
        let path_str = path.to_string_lossy();
        let cpath = CString::new(path_str.as_bytes())
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "NUL byte in serial path"))?;

        // SAFETY: `cpath` is a valid NUL-terminated string.
        let fd = unsafe {
            libc::open(
                cpath.as_ptr(),
                libc::O_RDWR | libc::O_NOCTTY | libc::O_NONBLOCK | libc::O_CLOEXEC,
            )
        };
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }

        let mut port = Self {
            fd,
            baud,
            deassert_dtr_rts: clear_hupcl,
        };

        port.apply_termios2(baud)?;

        let _ = port.flush_input();
        Ok(port)
    }

    pub fn baud(&self) -> u32 {
        self.baud
    }

    /// Deasserts both DTR and RTS modem control lines via `TIOCMBIC`.
    pub fn clear_dtr_rts(&self) -> io::Result<()> {
        let mut bits: libc::c_int = TIOCM_DTR | TIOCM_RTS;
        loop {
            // SAFETY: `bits` is a valid `c_int` pointer for `TIOCMBIC`.
            let rc = unsafe { libc::ioctl(self.fd, TIOCMBIC as libc::Ioctl, &mut bits) };
            if rc == 0 {
                return Ok(());
            }
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(err);
        }
    }

    fn apply_termios2(&mut self, baud: u32) -> io::Result<()> {
        let mut tio: KernelTermios2 = unsafe { zeroed() };
        ioctl_retry(self.fd, TCGETS2, &mut tio)?;
        configure_termios2_raw_8n1(&mut tio, baud, self.deassert_dtr_rts);
        ioctl_retry(self.fd, TCSETS2, &mut tio)?;
        self.baud = baud;
        Ok(())
    }
}

impl SerialIo for LinuxSerialPort {
    fn read_poll(&mut self, buf: &mut [u8], timeout_ms: i32) -> io::Result<usize> {
        if buf.is_empty() {
            return Ok(0);
        }
        let mut pfd = libc::pollfd {
            fd: self.fd,
            events: libc::POLLIN,
            revents: 0,
        };
        let prc = loop {
            // SAFETY: valid single `pollfd` on stack.
            let rc = unsafe { libc::poll(&mut pfd, 1, timeout_ms) };
            if rc < 0 {
                let err = io::Error::last_os_error();
                if err.kind() == io::ErrorKind::Interrupted {
                    continue;
                }
                return Err(err);
            }
            break rc;
        };

        if prc == 0 {
            return Ok(0);
        }
        if (pfd.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL)) != 0
            && (pfd.revents & libc::POLLIN) == 0
        {
            return Err(io::Error::new(
                io::ErrorKind::BrokenPipe,
                "serial port disconnected (POLLERR/POLLHUP)",
            ));
        }

        loop {
            // SAFETY: `buf` is valid for `buf.len()` writable bytes.
            let n = unsafe { libc::read(self.fd, buf.as_mut_ptr().cast(), buf.len()) };
            if n > 0 {
                return Ok(n as usize);
            }
            if n == 0 {
                return Err(io::Error::new(
                    io::ErrorKind::UnexpectedEof,
                    "serial port returned EOF",
                ));
            }
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            if err.kind() == io::ErrorKind::WouldBlock {
                return Ok(0);
            }
            return Err(err);
        }
    }

    fn write_all(&mut self, mut data: &[u8]) -> io::Result<()> {
        let deadline = Instant::now() + Duration::from_secs(2);
        while !data.is_empty() {
            // SAFETY: `data` slice pointer and length are valid.
            let n = unsafe { libc::write(self.fd, data.as_ptr().cast(), data.len()) };
            if n > 0 {
                data = &data[n as usize..];
                continue;
            }
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            if err.kind() == io::ErrorKind::WouldBlock {
                let now = Instant::now();
                if now >= deadline {
                    return Err(io::Error::new(
                        io::ErrorKind::TimedOut,
                        "serial write timed out",
                    ));
                }
                let rem_ms = (deadline - now).as_millis().min(200) as i32;
                let mut pfd = libc::pollfd {
                    fd: self.fd,
                    events: libc::POLLOUT,
                    revents: 0,
                };
                // SAFETY: valid `pollfd` on stack.
                let prc = unsafe { libc::poll(&mut pfd, 1, rem_ms) };
                if prc < 0 {
                    let perr = io::Error::last_os_error();
                    if perr.kind() != io::ErrorKind::Interrupted {
                        return Err(perr);
                    }
                }
                continue;
            }
            return Err(err);
        }
        Ok(())
    }

    fn set_baud(&mut self, baud: u32) -> io::Result<()> {
        self.apply_termios2(baud)
    }

    fn flush_input(&mut self) -> io::Result<()> {
        // SAFETY: `self.fd` is a valid open serial descriptor.
        if unsafe { libc::tcflush(self.fd, libc::TCIFLUSH) } != 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }

    fn drain_output(&mut self) -> io::Result<()> {
        loop {
            // SAFETY: `self.fd` is a valid open serial descriptor.
            if unsafe { libc::tcdrain(self.fd) } == 0 {
                return Ok(());
            }
            let err = io::Error::last_os_error();
            if err.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(err);
        }
    }

    fn is_hardware(&self) -> bool {
        true
    }
}

impl Drop for LinuxSerialPort {
    fn drop(&mut self) {
        // SAFETY: `self.fd` is exclusively owned by this `LinuxSerialPort`.
        unsafe {
            libc::close(self.fd);
        }
    }
}

fn ioctl_retry<T>(fd: RawFd, request: u32, arg: &mut T) -> io::Result<()> {
    loop {
        // Casting via `libc::Ioctl` compiles cleanly on both glibc (`c_ulong`) and musl (`c_int`).
        // SAFETY: `arg` points to a valid `#[repr(C)]` struct matching `request`.
        let rc = unsafe { libc::ioctl(fd, request as libc::Ioctl, arg as *mut T) };
        if rc == 0 {
            return Ok(());
        }
        let err = io::Error::last_os_error();
        if err.kind() == io::ErrorKind::Interrupted {
            continue;
        }
        return Err(err);
    }
}

/// Checks JPEG SOI (`0xFF 0xD8`) and EOI (`0xFF 0xD9`) framing markers.
#[inline]
pub fn is_valid_jpeg_bytes(data: &[u8]) -> bool {
    data.len() >= 4
        && data[0] == 0xFF
        && data[1] == 0xD8
        && data[data.len() - 2] == 0xFF
        && data[data.len() - 1] == 0xD9
}

/// Parses exact `(width, height)` from a JPEG's `SOF0..SOF3` (`0xFF 0xC0..0xC3`) marker.
pub fn parse_jpeg_dimensions(data: &[u8]) -> Option<(u16, u16)> {
    if data.len() < 4 || data[0] != 0xFF || data[1] != 0xD8 {
        return None;
    }
    let mut pos = 2usize;
    while pos + 2 <= data.len() {
        // Find next marker prefix 0xFF
        if data[pos] != 0xFF {
            return None;
        }
        while pos < data.len() && data[pos] == 0xFF {
            pos += 1;
        }
        if pos >= data.len() {
            return None;
        }
        let marker = data[pos];
        pos += 1;

        // End of image or start of entropy-coded scan: no SOF found before scan
        if marker == 0xD9 || marker == 0xDA {
            return None;
        }
        // Standalone markers without length field (TEM, RST0..RST7, SOI)
        if marker == 0x01 || (0xD0..=0xD8).contains(&marker) {
            continue;
        }
        if pos + 2 > data.len() {
            return None;
        }
        let seg_len = u16::from_be_bytes([data[pos], data[pos + 1]]) as usize;
        if seg_len < 2 || pos + seg_len > data.len() {
            return None;
        }
        if matches!(marker, 0xC0..=0xC3) {
            // SOF payload: [len_hi, len_lo, precision, height_hi, height_lo, width_hi, width_lo, ...]
            if seg_len >= 7 {
                let height = u16::from_be_bytes([data[pos + 3], data[pos + 4]]);
                let width = u16::from_be_bytes([data[pos + 5], data[pos + 6]]);
                if width > 0 && height > 0 {
                    return Some((width, height));
                }
            }
            return None;
        }
        pos += seg_len;
    }
    None
}

/// Estimates minimum wire transmission time in milliseconds for `bytes` at `baud` (8N1 = 10 bits/byte).
#[inline]
pub fn estimate_wire_ms(bytes: usize, baud: u32) -> u16 {
    if baud == 0 {
        return 0;
    }
    let ms = (bytes as u64).saturating_mul(10_000) / u64::from(baud);
    ms.min(u64::from(u16::MAX)) as u16
}

/// Sleeps for `dur` in small increments so shutdown flags are honored promptly.
pub(crate) fn sleep_interruptible(stop: &AtomicBool, dur: Duration) {
    let step = Duration::from_millis(20);
    let mut rem = dur;
    while !rem.is_zero() && !stop.load(Ordering::Acquire) {
        let s = rem.min(step);
        thread::sleep(s);
        rem = rem.saturating_sub(s);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mock::build_valid_test_jpeg;
    use std::mem::offset_of;

    #[test]
    fn termios2_abi_matches_linux_kernel() {
        assert_eq!(size_of::<KernelTermios2>(), 44);
        assert_eq!(offset_of!(KernelTermios2, c_line), 16);
        assert_eq!(offset_of!(KernelTermios2, c_cc), 17);
        assert_eq!(offset_of!(KernelTermios2, c_ispeed), 36);
        assert_eq!(offset_of!(KernelTermios2, c_ospeed), 40);
        assert_eq!(TCGETS2, 0x802C_542A);
        assert_eq!(TCSETS2, 0x402C_542B);
        assert_eq!(TIOCMBIC, 0x5417);
        assert_eq!(TIOCM_DTR, 0x0002);
        assert_eq!(TIOCM_RTS, 0x0004);
    }

    #[test]
    fn configure_termios2_sets_raw_8n1_bother_and_clears_hupcl_for_esp32_usb() {
        let mut tio: KernelTermios2 = unsafe { zeroed() };
        tio.c_iflag = 0xFFFF;
        tio.c_oflag = 0xFFFF;
        tio.c_lflag = 0xFFFF;
        tio.c_cflag = HUPCL | PARENB | CSTOPB | CRTSCTS | 0x000F;

        configure_termios2_raw_8n1(&mut tio, 2_000_000, true);
        assert_eq!(tio.c_iflag, 0);
        assert_eq!(tio.c_oflag, 0);
        assert_eq!(tio.c_lflag, 0);
        assert_eq!(tio.c_cflag & HUPCL, 0);
        assert_eq!(tio.c_cflag & PARENB, 0);
        assert_eq!(tio.c_cflag & CSTOPB, 0);
        assert_eq!(tio.c_cflag & CRTSCTS, 0);
        assert_eq!(tio.c_cflag & CBAUD, BOTHER);
        assert_eq!(tio.c_cflag & CIBAUD, 0);
        assert_eq!(tio.c_cflag & CSIZE, CS8);
        assert_ne!(tio.c_cflag & CLOCAL, 0);
        assert_ne!(tio.c_cflag & CREAD, 0);
        assert_eq!(tio.c_ispeed, 2_000_000);
        assert_eq!(tio.c_ospeed, 2_000_000);
        assert_eq!(tio.c_cc[VMIN], 0);
        assert_eq!(tio.c_cc[VTIME], 0);
    }

    #[test]
    fn jpeg_validator_and_sof0_dimension_parser_work() {
        let mut jpg = build_valid_test_jpeg("test", 1);
        assert!(is_valid_jpeg_bytes(&jpg));
        assert_eq!(parse_jpeg_dimensions(&jpg), Some((1, 1)));

        // Patch SOF0 height=480 (0x01E0), width=640 (0x0280) and verify extraction!
        let sof_pos = jpg
            .windows(2)
            .position(|w| w == [0xFF, 0xC0])
            .expect("SOF0 present");
        jpg[sof_pos + 5..sof_pos + 7].copy_from_slice(&480u16.to_be_bytes());
        jpg[sof_pos + 7..sof_pos + 9].copy_from_slice(&640u16.to_be_bytes());
        assert_eq!(parse_jpeg_dimensions(&jpg), Some((640, 480)));

        // Corrupt EOI fails marker check.
        *jpg.last_mut().unwrap() = 0x00;
        assert!(!is_valid_jpeg_bytes(&jpg));
    }
}
