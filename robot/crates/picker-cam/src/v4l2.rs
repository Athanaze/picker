//! Pure-Rust Linux V4L2 MMAP hardware MJPEG capture via `libc::ioctl` + `libc::mmap`.
//!
//! ZERO `libv4l` or OpenCV C library dependencies — compiles cleanly and statically to
//! `x86_64-unknown-linux-gnu`, `aarch64-unknown-linux-musl`, and `armv7-unknown-linux-gnueabihf`.

use std::ffi::CString;
use std::mem::{size_of, zeroed};
use std::os::fd::RawFd;
use std::path::PathBuf;
use std::ptr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::{monotonic_us, CapturedFrame};
use thiserror::Error;
use tracing::{debug, info, warn};

use crate::slot::{LatestFrameSlot, TRANSPORT_V4L2};

/// V4L2 FourCC encoder matching `v4l2_fourcc(a, b, c, d)`.
pub const fn v4l2_fourcc(a: u8, b: u8, c: u8, d: u8) -> u32 {
    (a as u32) | ((b as u32) << 8) | ((c as u32) << 16) | ((d as u32) << 24)
}

/// Hardware MJPEG pixel format (`'M','J','P','G' = 0x47504A4D`).
pub const V4L2_PIX_FMT_MJPEG: u32 = v4l2_fourcc(b'M', b'J', b'P', b'G');
pub const V4L2_BUF_TYPE_VIDEO_CAPTURE: u32 = 1;
pub const V4L2_MEMORY_MMAP: u32 = 1;
pub const V4L2_FIELD_NONE: u32 = 1;
pub const V4L2_CAP_VIDEO_CAPTURE: u32 = 0x0000_0001;
pub const V4L2_CAP_STREAMING: u32 = 0x0400_0000;

// Linux <asm-generic/ioctl.h> request encoding (shared by x86_64, aarch64, armv7).
const IOC_NONE: u32 = 0;
const IOC_WRITE: u32 = 1;
const IOC_READ: u32 = 2;
const IOC_NRSHIFT: u32 = 0;
const IOC_TYPESHIFT: u32 = 8;
const IOC_SIZESHIFT: u32 = 16;
const IOC_DIRSHIFT: u32 = 30;

const fn ioc(dir: u32, ty: u8, nr: u8, size: usize) -> u32 {
    (dir << IOC_DIRSHIFT)
        | ((ty as u32) << IOC_TYPESHIFT)
        | ((nr as u32) << IOC_NRSHIFT)
        | ((size as u32) << IOC_SIZESHIFT)
}

const fn ior<T>(ty: u8, nr: u8) -> u32 {
    ioc(IOC_READ, ty, nr, size_of::<T>())
}

const fn iow<T>(ty: u8, nr: u8) -> u32 {
    ioc(IOC_WRITE, ty, nr, size_of::<T>())
}

const fn iowr<T>(ty: u8, nr: u8) -> u32 {
    ioc(IOC_READ | IOC_WRITE, ty, nr, size_of::<T>())
}

#[allow(dead_code)]
const fn ioc_none(ty: u8, nr: u8) -> u32 {
    ioc(IOC_NONE, ty, nr, 0)
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2Capability {
    pub driver: [u8; 16],
    pub card: [u8; 32],
    pub bus_info: [u8; 32],
    pub version: u32,
    pub capabilities: u32,
    pub device_caps: u32,
    pub reserved: [u32; 3],
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2PixFormat {
    pub width: u32,
    pub height: u32,
    pub pixelformat: u32,
    pub field: u32,
    pub bytesperline: u32,
    pub sizeimage: u32,
    pub colorspace: u32,
    pub priv_: u32,
    pub flags: u32,
    pub ycbcr_enc: u32,
    pub quantization: u32,
    pub xfer_func: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub union V4l2FormatUnion {
    pub pix: V4l2PixFormat,
    pub raw_data: [u8; 200],
    /// Matches pointer alignment of `struct v4l2_window` inside `union fmt` on 64-bit Linux!
    pub _align_ptr: *mut libc::c_void,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2Format {
    pub type_: u32,
    pub fmt: V4l2FormatUnion,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2RequestBuffers {
    pub count: u32,
    pub type_: u32,
    pub memory: u32,
    pub capabilities: u32,
    pub flags: u8,
    pub reserved: [u8; 3],
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2Timecode {
    pub type_: u32,
    pub flags: u32,
    pub frames: u8,
    pub seconds: u8,
    pub minutes: u8,
    pub hours: u8,
    pub userbits: [u8; 4],
}

#[repr(C)]
#[derive(Clone, Copy)]
pub union V4l2BufferM {
    pub offset: u32,
    pub userptr: libc::c_ulong,
    pub planes: *mut libc::c_void,
    pub fd: i32,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2Buffer {
    pub index: u32,
    pub type_: u32,
    pub bytesused: u32,
    pub flags: u32,
    pub field: u32,
    pub timestamp: libc::timeval,
    pub timecode: V4l2Timecode,
    pub sequence: u32,
    pub memory: u32,
    pub m: V4l2BufferM,
    pub length: u32,
    pub reserved2: u32,
    pub request_fd_or_reserved: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2Fract {
    pub numerator: u32,
    pub denominator: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2CaptureParm {
    pub capability: u32,
    pub capturemode: u32,
    pub timeperframe: V4l2Fract,
    pub extendedmode: u32,
    pub readbuffers: u32,
    pub reserved: [u32; 4],
}

#[repr(C)]
#[derive(Clone, Copy)]
pub union V4l2StreamParmUnion {
    pub capture: V4l2CaptureParm,
    pub raw_data: [u8; 200],
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct V4l2StreamParm {
    pub type_: u32,
    pub parm: V4l2StreamParmUnion,
}

pub const VIDIOC_QUERYCAP: u32 = ior::<V4l2Capability>(b'V', 0);
pub const VIDIOC_S_FMT: u32 = iowr::<V4l2Format>(b'V', 5);
pub const VIDIOC_REQBUFS: u32 = iowr::<V4l2RequestBuffers>(b'V', 8);
pub const VIDIOC_QUERYBUF: u32 = iowr::<V4l2Buffer>(b'V', 9);
pub const VIDIOC_QBUF: u32 = iowr::<V4l2Buffer>(b'V', 15);
pub const VIDIOC_DQBUF: u32 = iowr::<V4l2Buffer>(b'V', 17);
pub const VIDIOC_STREAMON: u32 = iow::<i32>(b'V', 18);
pub const VIDIOC_STREAMOFF: u32 = iow::<i32>(b'V', 19);
pub const VIDIOC_S_PARM: u32 = iowr::<V4l2StreamParm>(b'V', 22);

#[derive(Debug, Error)]
pub enum V4l2CameraError {
    #[error("invalid device path: {0}")]
    InvalidPath(String),
    #[error("device {0} does not support V4L2 video capture streaming")]
    UnsupportedDevice(String),
    #[error("device {0} refused hardware MJPEG format (negotiated fourcc=0x{1:08x})")]
    MjpegUnsupported(String, u32),
    #[error("V4L2 {op} failed on {path}: {source}")]
    Ioctl {
        op: &'static str,
        path: String,
        #[source]
        source: std::io::Error,
    },
}

#[derive(Debug, Clone)]
pub struct V4l2CameraConfig {
    pub name: String,
    pub device_path: PathBuf,
    pub width: u32,
    pub height: u32,
    pub fps: u32,
    pub buffer_count: u32,
    pub reconnect_delay: Duration,
}

impl V4l2CameraConfig {
    pub fn new(name: impl Into<String>, device_path: impl Into<PathBuf>) -> Self {
        Self {
            name: name.into(),
            device_path: device_path.into(),
            width: 640,
            height: 480,
            fps: 30,
            buffer_count: 4,
            reconnect_delay: Duration::from_millis(500),
        }
    }
}

/// Running handle for a dedicated V4L2 MJPEG capture OS thread.
pub struct V4l2CameraHandle {
    stop: Arc<AtomicBool>,
    slot: Arc<LatestFrameSlot>,
    thread: Option<JoinHandle<()>>,
}

impl V4l2CameraHandle {
    pub fn spawn(cfg: V4l2CameraConfig, slot: Arc<LatestFrameSlot>) -> std::io::Result<Self> {
        slot.set_transport(TRANSPORT_V4L2);
        let stop = Arc::new(AtomicBool::new(false));
        let stop_t = Arc::clone(&stop);
        let slot_t = Arc::clone(&slot);
        let thread_name = format!("picker-cam-{}", cfg.name);

        let handle = thread::Builder::new()
            .name(thread_name)
            .spawn(move || v4l2_capture_loop(cfg, stop_t, slot_t))?;

        Ok(Self {
            stop,
            slot,
            thread: Some(handle),
        })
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

impl Drop for V4l2CameraHandle {
    fn drop(&mut self) {
        self.shutdown();
    }
}

struct MappedBuf {
    ptr: *mut u8,
    len: usize,
}

struct V4l2DeviceSession {
    fd: RawFd,
    buffers: Vec<MappedBuf>,
    width: u32,
    height: u32,
    streaming: bool,
}

impl V4l2DeviceSession {
    fn open(cfg: &V4l2CameraConfig) -> Result<Self, V4l2CameraError> {
        let path_str = cfg.device_path.to_string_lossy().into_owned();
        let cpath = CString::new(path_str.as_bytes())
            .map_err(|_| V4l2CameraError::InvalidPath(path_str.clone()))?;

        // SAFETY: `cpath` is a valid NUL-terminated device path.
        let fd = unsafe {
            libc::open(
                cpath.as_ptr(),
                libc::O_RDWR | libc::O_NONBLOCK | libc::O_CLOEXEC,
            )
        };
        if fd < 0 {
            return Err(V4l2CameraError::Ioctl {
                op: "open",
                path: path_str,
                source: std::io::Error::last_os_error(),
            });
        }

        let mut sess = Self {
            fd,
            buffers: Vec::new(),
            width: cfg.width,
            height: cfg.height,
            streaming: false,
        };

        // 1. VIDIOC_QUERYCAP
        let mut cap: V4l2Capability = unsafe { zeroed() };
        xioctl(fd, VIDIOC_QUERYCAP, &mut cap).map_err(|e| V4l2CameraError::Ioctl {
            op: "VIDIOC_QUERYCAP",
            path: path_str.clone(),
            source: e,
        })?;
        let eff_caps = if (cap.capabilities & 0x8000_0000) != 0 {
            cap.device_caps
        } else {
            cap.capabilities
        };
        if (eff_caps & V4L2_CAP_VIDEO_CAPTURE) == 0 || (eff_caps & V4L2_CAP_STREAMING) == 0 {
            return Err(V4l2CameraError::UnsupportedDevice(path_str));
        }

        // 2. VIDIOC_S_FMT -> request native hardware MJPEG!
        let mut fmt: V4l2Format = unsafe { zeroed() };
        fmt.type_ = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        fmt.fmt.pix.width = cfg.width;
        fmt.fmt.pix.height = cfg.height;
        fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_MJPEG;
        fmt.fmt.pix.field = V4L2_FIELD_NONE;
        xioctl(fd, VIDIOC_S_FMT, &mut fmt).map_err(|e| V4l2CameraError::Ioctl {
            op: "VIDIOC_S_FMT",
            path: path_str.clone(),
            source: e,
        })?;
        // SAFETY: `fmt.type_` is `V4L2_BUF_TYPE_VIDEO_CAPTURE` so `fmt.fmt.pix` is active.
        let pix = unsafe { fmt.fmt.pix };
        if pix.pixelformat != V4L2_PIX_FMT_MJPEG {
            return Err(V4l2CameraError::MjpegUnsupported(path_str, pix.pixelformat));
        }
        sess.width = pix.width;
        sess.height = pix.height;

        // 3. Best-effort VIDIOC_S_PARM to request target FPS.
        if cfg.fps > 0 {
            let mut parm: V4l2StreamParm = unsafe { zeroed() };
            parm.type_ = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            parm.parm.capture.timeperframe = V4l2Fract {
                numerator: 1,
                denominator: cfg.fps,
            };
            let _ = xioctl(fd, VIDIOC_S_PARM, &mut parm);
        }

        // 4. VIDIOC_REQBUFS (MMAP ring)
        let mut req: V4l2RequestBuffers = unsafe { zeroed() };
        req.count = cfg.buffer_count.clamp(2, 8);
        req.type_ = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        req.memory = V4L2_MEMORY_MMAP;
        xioctl(fd, VIDIOC_REQBUFS, &mut req).map_err(|e| V4l2CameraError::Ioctl {
            op: "VIDIOC_REQBUFS",
            path: path_str.clone(),
            source: e,
        })?;

        // 5. Query + mmap + queue every buffer.
        for idx in 0..req.count {
            let mut buf: V4l2Buffer = unsafe { zeroed() };
            buf.type_ = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            buf.memory = V4L2_MEMORY_MMAP;
            buf.index = idx;
            xioctl(fd, VIDIOC_QUERYBUF, &mut buf).map_err(|e| V4l2CameraError::Ioctl {
                op: "VIDIOC_QUERYBUF",
                path: path_str.clone(),
                source: e,
            })?;
            // SAFETY: `memory == V4L2_MEMORY_MMAP` so `buf.m.offset` is valid.
            let offset = unsafe { buf.m.offset } as libc::off_t;
            let len = buf.length as usize;
            let mapped = unsafe {
                libc::mmap(
                    ptr::null_mut(),
                    len,
                    libc::PROT_READ | libc::PROT_WRITE,
                    libc::MAP_SHARED,
                    fd,
                    offset,
                )
            };
            if mapped == libc::MAP_FAILED {
                return Err(V4l2CameraError::Ioctl {
                    op: "mmap",
                    path: path_str.clone(),
                    source: std::io::Error::last_os_error(),
                });
            }
            sess.buffers.push(MappedBuf {
                ptr: mapped.cast::<u8>(),
                len,
            });
            xioctl(fd, VIDIOC_QBUF, &mut buf).map_err(|e| V4l2CameraError::Ioctl {
                op: "VIDIOC_QBUF",
                path: path_str.clone(),
                source: e,
            })?;
        }

        // 6. VIDIOC_STREAMON
        let mut buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE as i32;
        xioctl(fd, VIDIOC_STREAMON, &mut buf_type).map_err(|e| V4l2CameraError::Ioctl {
            op: "VIDIOC_STREAMON",
            path: path_str.clone(),
            source: e,
        })?;
        sess.streaming = true;
        Ok(sess)
    }

    fn dequeue_and_copy(&self) -> std::io::Result<Option<Vec<u8>>> {
        let mut buf: V4l2Buffer = unsafe { zeroed() };
        buf.type_ = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        buf.memory = V4L2_MEMORY_MMAP;
        match xioctl(self.fd, VIDIOC_DQBUF, &mut buf) {
            Ok(()) => {}
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => return Ok(None),
            Err(e) => return Err(e),
        }

        let idx = buf.index as usize;
        let used = (buf.bytesused as usize).min(self.buffers.get(idx).map(|b| b.len).unwrap_or(0));
        let frame_bytes = if used >= 4 {
            let mb = &self.buffers[idx];
            // SAFETY: `mb.ptr` is mmap'd for `mb.len >= used` bytes and dequeued by us.
            let slice = unsafe { std::slice::from_raw_parts(mb.ptr, used) };
            Some(slice.to_vec())
        } else {
            None
        };

        // Re-queue immediately so kernel DMA never stalls.
        xioctl(self.fd, VIDIOC_QBUF, &mut buf)?;
        Ok(frame_bytes)
    }
}

impl Drop for V4l2DeviceSession {
    fn drop(&mut self) {
        if self.streaming {
            let mut buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE as i32;
            let _ = xioctl(self.fd, VIDIOC_STREAMOFF, &mut buf_type);
        }
        for b in &self.buffers {
            // SAFETY: each `MappedBuf` was allocated via `libc::mmap` with matching `len`.
            unsafe {
                libc::munmap(b.ptr.cast(), b.len);
            }
        }
        // SAFETY: `self.fd` is owned exclusively by this session.
        unsafe {
            libc::close(self.fd);
        }
    }
}

fn xioctl<T>(fd: RawFd, request: u32, arg: &mut T) -> std::io::Result<()> {
    loop {
        // Casting via `libc::Ioctl` ensures clean compilation on both glibc (`c_ulong`) and musl (`c_int`)!
        // SAFETY: `arg` points to a valid `#[repr(C)]` struct matching `request`.
        let rc = unsafe { libc::ioctl(fd, request as libc::Ioctl, arg as *mut T) };
        if rc == 0 {
            return Ok(());
        }
        let err = std::io::Error::last_os_error();
        if err.kind() == std::io::ErrorKind::Interrupted {
            continue;
        }
        return Err(err);
    }
}

fn v4l2_capture_loop(cfg: V4l2CameraConfig, stop: Arc<AtomicBool>, slot: Arc<LatestFrameSlot>) {
    let mut seq = 0u64;
    while !stop.load(Ordering::Acquire) {
        let sess = match V4l2DeviceSession::open(&cfg) {
            Ok(s) => s,
            Err(err) => {
                debug!(camera = %cfg.name, error = %err, "waiting for V4L2 camera");
                slot.set_online(false);
                sleep_interruptible(&stop, cfg.reconnect_delay);
                continue;
            }
        };

        info!(
            camera = %cfg.name,
            path = %cfg.device_path.display(),
            width = sess.width,
            height = sess.height,
            "V4L2 hardware MJPEG stream started"
        );
        slot.set_online(true);

        while !stop.load(Ordering::Acquire) {
            let mut pfd = libc::pollfd {
                fd: sess.fd,
                events: libc::POLLIN,
                revents: 0,
            };
            // SAFETY: valid single `pollfd` on stack.
            let prc = unsafe { libc::poll(&mut pfd, 1, 50) };
            if prc < 0 {
                let err = std::io::Error::last_os_error();
                if err.kind() == std::io::ErrorKind::Interrupted {
                    continue;
                }
                warn!(camera = %cfg.name, error = %err, "V4L2 poll failed; reconnecting");
                break;
            }
            if prc == 0 {
                continue;
            }
            match sess.dequeue_and_copy() {
                Ok(Some(jpeg)) => {
                    seq = seq.wrapping_add(1);
                    slot.publish(CapturedFrame {
                        jpeg: Arc::new(jpeg),
                        seq,
                        capture_us: monotonic_us(),
                        width: sess.width,
                        height: sess.height,
                    });
                }
                Ok(None) => {}
                Err(err) => {
                    warn!(camera = %cfg.name, error = %err, "V4L2 dequeue error; reconnecting");
                    break;
                }
            }
        }

        slot.set_online(false);
        drop(sess);
        if !stop.load(Ordering::Acquire) {
            sleep_interruptible(&stop, cfg.reconnect_delay);
        }
    }
}

fn sleep_interruptible(stop: &AtomicBool, dur: Duration) {
    let step = Duration::from_millis(25);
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
    use std::mem::offset_of;

    #[test]
    fn v4l2_struct_abi_and_ioctl_numbers_match_linux_kernel() {
        assert_eq!(V4L2_PIX_FMT_MJPEG, 0x4750_4A4D);
        assert_eq!(size_of::<V4l2Capability>(), 104);
        assert_eq!(size_of::<V4l2PixFormat>(), 48);
        assert_eq!(size_of::<V4l2RequestBuffers>(), 20);
        assert_eq!(size_of::<V4l2StreamParm>(), 204);
        assert_eq!(offset_of!(V4l2StreamParm, parm), 4);

        assert_eq!(VIDIOC_QUERYCAP, 0x8068_5600);
        assert_eq!(VIDIOC_REQBUFS, 0xC014_5608);
        assert_eq!(VIDIOC_STREAMON, 0x4004_5612);
        assert_eq!(VIDIOC_STREAMOFF, 0x4004_5613);
        assert_eq!(VIDIOC_S_PARM, 0xC0CC_5616);

        #[cfg(target_pointer_width = "64")]
        {
            assert_eq!(size_of::<V4l2Format>(), 208);
            assert_eq!(offset_of!(V4l2Format, fmt), 8);
            assert_eq!(size_of::<V4l2Buffer>(), 88);
            assert_eq!(offset_of!(V4l2Buffer, m), 64);
            assert_eq!(offset_of!(V4l2Buffer, length), 72);
            assert_eq!(VIDIOC_S_FMT, 0xC0D0_5605);
            assert_eq!(VIDIOC_QUERYBUF, 0xC058_5609);
            assert_eq!(VIDIOC_QBUF, 0xC058_560F);
            assert_eq!(VIDIOC_DQBUF, 0xC058_5611);
        }
    }
}
