//! Zero-allocation STM32G431 Rev-B2 hand PCB protocol parser, pure-Rust Linux serial
//! reader (`termios`, zero C library deps), and deterministic `MockPcbSource`.
//!
//! Wire framing is bit-exact against:
//! - `hardware/fsr_usb_stm32g431/firmware/inc/protocol.h`
//! - `hardware/fsr_usb_stm32g431/firmware/src/protocol.c`
//! - `hardware/host/fsr_hand/protocol.py`

pub mod crc16;
pub mod mock;
pub mod protocol;
pub mod serial;

pub use crc16::crc16_ccitt_false;
pub use mock::{CrashKind, MockPcbConfig, MockPcbSource};
pub use protocol::{
    encode_ext4_bin, encode_sample_bin, encode_sample_csv, encode_text_bin, eval_default_fsr_lut_mn,
    ParsedPacket, ParserStats, PcbStatusJson, StreamParser, FSR_FULL_SCALE_16B,
    FSR_RAW12_SHORT_THRESH, LSM6DSV_ACCEL_UG_PER_LSB, LSM6DSV_GYRO_MDPS_PER_LSB,
    PROTO_EXT4_FRAME_LEN, PROTO_EXT4_PAYLOAD_LEN, PROTO_FLAG_ADC_ERR, PROTO_FLAG_CRASH_LATCHED,
    PROTO_FLAG_ERROR_LATCHED, PROTO_FLAG_FSR_OPEN, PROTO_FLAG_FSR_SHORT, PROTO_FLAG_IMU_SAT,
    PROTO_FLAG_MIC_CLIP, PROTO_FLAG_RESTART, PROTO_FRAME_EXT4, PROTO_FRAME_SAMPLE,
    PROTO_FRAME_TEXT, PROTO_SAMPLE_FRAME_LEN, PROTO_SAMPLE_PAYLOAD_LEN, PROTO_SYNC0, PROTO_SYNC1,
};
pub use serial::{
    PcbCallback, PcbReaderConfig, PcbReaderHandle, PcbSerialError, PcbTelemetryHub,
    DEFAULT_PCB_DEVICE,
};
