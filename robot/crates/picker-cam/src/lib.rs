//! Zero-copy native Linux V4L2 hardware MJPEG capture (zero `libv4l` C library deps),
//! async HTTP MJPEG client for corridor ESP32-CAMs, pure-Rust UART (`OV2640` on `/dev/ttyAMA0`)
//! and USB-Serial (`OV7670` on `/dev/ttyUSB0`) camera drivers, lock-free telemetry/control
//! drop-oldest `LatestFrameSlot`, and standards-compliant `MockCamera`.

pub mod crc32;
pub mod esp32_mjpeg;
pub mod mock;
pub mod orient;
pub mod serial_ov2640;
pub mod serial_ov7670;
pub mod serial_port;
pub mod slot;
pub mod v4l2;

pub use crc32::{crc32_ieee, crc32_ieee_update};
pub use esp32_mjpeg::{Esp32MjpegConfig, Esp32MjpegHandle, MjpegStreamParser};
pub use mock::{build_valid_test_jpeg, MockCamera, MockCameraConfig};
pub use orient::{
    build_asymmetric_test_jpeg, is_valid_rotation_deg, rotate_jpeg_cw, JpegRotateError,
    OrientedFrame, DEFAULT_ORIENTED_JPEG_QUALITY,
};
pub use serial_ov2640::{
    encode_ov2640_packet, resolution_dimensions, Ov2640Packet, Ov2640ParseEvent,
    Ov2640StreamParser, SerialOv2640Config, SerialOv2640Handle, MSG_BOOT, MSG_JPEG, MSG_OTA_ACK,
    MSG_OTA_ERR, MSG_RESP, OV2640_DEFAULT_BAUD, OV2640_FAST_BAUD, OV2640_HEADER_SIZE,
    OV2640_MAGIC, OV2640_MAX_PAYLOAD,
};
pub use serial_ov7670::{
    encode_ov7670_frame, Ov7670Frame, Ov7670ParseEvent, Ov7670StreamParser, SerialOv7670Config,
    SerialOv7670Handle, OV7670_DEFAULT_BAUD, OV7670_FMT_GRAY8, OV7670_FMT_JPEG, OV7670_FMT_RGB565,
    OV7670_FMT_YUV422, OV7670_HEADER_SIZE, OV7670_MAGIC, OV7670_MAX_PAYLOAD, OV7670_TRAILER_SIZE,
};
pub use serial_port::{
    configure_termios2_raw_8n1, estimate_wire_ms, is_valid_jpeg_bytes, parse_jpeg_dimensions,
    KernelTermios2, LinuxSerialPort, BOTHER, TCGETS2, TCSETS2, TIOCMBIC, TIOCM_DTR, TIOCM_RTS,
};
pub use slot::{
    CameraControl, CameraControlCallback, CameraControlError, CameraRegistry, CameraStats,
    LatestFrameSlot, TRANSPORT_ESP32_HTTP, TRANSPORT_MOCK, TRANSPORT_SERIAL_OV2640,
    TRANSPORT_SERIAL_OV7670, TRANSPORT_V4L2,
};
pub use v4l2::{
    fourcc_to_string, is_supported_jpeg_fourcc, validate_and_trim_jpeg_frame, V4l2CameraConfig,
    V4l2CameraError, V4l2CameraHandle, V4L2_PIX_FMT_JPEG, V4L2_PIX_FMT_MJPEG,
};
