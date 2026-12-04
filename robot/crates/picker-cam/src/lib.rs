//! Zero-copy native Linux V4L2 hardware MJPEG capture (zero `libv4l` C library deps),
//! async HTTP MJPEG client for dual ESP32-CAM corridor cameras, latest-frame-only
//! drop-oldest slots, and standards-compliant `MockCamera`.

pub mod esp32_mjpeg;
pub mod mock;
pub mod slot;
pub mod v4l2;

pub use esp32_mjpeg::{Esp32MjpegConfig, Esp32MjpegHandle, MjpegStreamParser};
pub use mock::{build_valid_test_jpeg, MockCamera, MockCameraConfig};
pub use slot::{CameraRegistry, CameraStats, LatestFrameSlot};
pub use v4l2::{V4l2CameraConfig, V4l2CameraError, V4l2CameraHandle, V4L2_PIX_FMT_MJPEG};
