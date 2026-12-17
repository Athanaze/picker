//! Exact STM32G431 Rev-B2 binary (`0x01`, `0x02`, `0x03`), CSV, and JSON `POST`/`STATUS`
//! wire protocol encoder & zero-allocation incremental stream parser.

use picker_core::{monotonic_us, PcbTelemetry};
use serde::{Deserialize, Serialize};

use crate::crc16::crc16_ccitt_false;

pub const PROTO_SYNC0: u8 = 0xA5;
pub const PROTO_SYNC1: u8 = 0x5A;
pub const PROTO_FRAME_SAMPLE: u8 = 0x01;
pub const PROTO_FRAME_TEXT: u8 = 0x02;
pub const PROTO_FRAME_EXT4: u8 = 0x03;

pub const PROTO_SAMPLE_PAYLOAD_LEN: usize = 18;
pub const PROTO_SAMPLE_FRAME_LEN: usize = 24;
pub const PROTO_EXT4_PAYLOAD_LEN: usize = 36;
pub const PROTO_EXT4_FRAME_LEN: usize = 42;

pub const PROTO_FLAG_ERROR_LATCHED: u16 = 0x0001;
pub const PROTO_FLAG_ADC_ERR: u16 = 0x0002;
pub const PROTO_FLAG_RESTART: u16 = 0x0004;
pub const PROTO_FLAG_CRASH_LATCHED: u16 = 0x0008;
pub const PROTO_FLAG_FSR_SHORT: u16 = 0x0010;
pub const PROTO_FLAG_FSR_OPEN: u16 = 0x0020;
pub const PROTO_FLAG_IMU_SAT: u16 = 0x0040;
pub const PROTO_FLAG_MIC_CLIP: u16 = 0x0080;

/// Exact Rev-B2 `fsr_hand` full-scale 16-bit value (`4095 << 4`).
pub const FSR_FULL_SCALE_16B: u16 = 65_520;
/// Exact Rev-B2 `board_pins.h` FSR short threshold (`raw12 > 4000`).
pub const FSR_RAW12_SHORT_THRESH: u16 = 4_000;
/// Exact ST DS13476 `+-16 g` accel sensitivity (`488 ug/LSB = 0.488 mg/LSB`).
pub const LSM6DSV_ACCEL_UG_PER_LSB: i64 = 488;
/// Exact ST DS13476 `+-4000 dps` gyro sensitivity (`140 mdps/LSB`).
pub const LSM6DSV_GYRO_MDPS_PER_LSB: i32 = 140;

const MAX_TEXT_LINE: usize = 512;
const JSON_REASSEMBLY_CAP: usize = 1024;
const PARSER_BUF_CAP: usize = 1024;

/// Exact default Interlink FSR400B + 22 kOhm R_pd + 220 Ohm R_lim LUT from `adc_fsr.c`.
const DEFAULT_FSR_LUT: [(u16, u16); 8] = [
    (0, 0),
    (445, 255),
    (1503, 490),
    (2388, 981),
    (2914, 1961),
    (3410, 4903),
    (3630, 9807),
    (3782, 18633),
];

/// Evaluates the exact Rev-B2 firmware piecewise-linear FSR LUT (`adc_fsr_eval_force_mn`).
#[inline]
pub fn eval_default_fsr_lut_mn(raw12: u16) -> u16 {
    if raw12 <= DEFAULT_FSR_LUT[0].0 {
        return DEFAULT_FSR_LUT[0].1;
    }
    let last = DEFAULT_FSR_LUT[DEFAULT_FSR_LUT.len() - 1];
    if raw12 >= last.0 {
        return last.1;
    }
    for i in 0..(DEFAULT_FSR_LUT.len() - 1) {
        let (x0, y0) = DEFAULT_FSR_LUT[i];
        let (x1, y1) = DEFAULT_FSR_LUT[i + 1];
        if raw12 >= x0 && raw12 <= x1 {
            if x1 == x0 {
                return y1;
            }
            let dy = y1 as i32 - y0 as i32;
            let dx = x1 as i32 - x0 as i32;
            let num = dy * (raw12 - x0) as i32;
            let val = (y0 as i32 + (num + (dx / 2)) / dx).clamp(0, u16::MAX as i32);
            return val as u16;
        }
    }
    last.1
}

/// Converts raw LSM6DSVETR `int16` accel (`+-16 g`) to milli-g (`0.488 mg/LSB`).
#[inline]
pub fn accel_raw_to_mg(raw: [i16; 3]) -> [i32; 3] {
    [
        ((raw[0] as i64 * LSM6DSV_ACCEL_UG_PER_LSB) / 1000) as i32,
        ((raw[1] as i64 * LSM6DSV_ACCEL_UG_PER_LSB) / 1000) as i32,
        ((raw[2] as i64 * LSM6DSV_ACCEL_UG_PER_LSB) / 1000) as i32,
    ]
}

/// Converts raw LSM6DSVETR `int16` gyro (`+-4000 dps`) to mdps (`140 mdps/LSB`).
#[inline]
pub fn gyro_raw_to_mdps(raw: [i16; 3]) -> [i32; 3] {
    [
        raw[0] as i32 * LSM6DSV_GYRO_MDPS_PER_LSB,
        raw[1] as i32 * LSM6DSV_GYRO_MDPS_PER_LSB,
        raw[2] as i32 * LSM6DSV_GYRO_MDPS_PER_LSB,
    ]
}

/// Exact JSON schema emitted by firmware `POST` and `STATUS` commands (`protocol_format_status_json`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PcbStatusJson {
    pub cmd: String,
    pub pass: bool,
    pub vdda_mv: u16,
    pub vbus_mv: u16,
    pub temp_c_x10: i16,
    pub imu_ok: bool,
    pub imu_who_am_i: u8,
    pub imu_who_am_i_hex: String,
    pub imu_accel_mg: [i32; 3],
    pub imu_accel_norm_mg: u32,
    pub imu_gyro_bias_mdps: [i32; 3],
    pub imu_crash_latched: bool,
    pub mic_ok: bool,
    pub mic_gain_x: i8,
    pub mic_rms_lsb: u16,
    pub mic_band_rms: u16,
    pub fsr_raw12: [u16; 4],
    pub fsr_force_mn: [u16; 4],
    pub fsr_short_mask: u8,
    pub fsr_open_mask: u8,
    pub i2c_ok: bool,
    pub i2c_addrs: Vec<u8>,
    pub uptime_us: u64,
}

impl PcbStatusJson {
    /// Converts a firmware `POST`/`STATUS` JSON response into a unified `PcbTelemetry` snapshot.
    pub fn to_telemetry(&self, seq: u32, recv_us: u64) -> PcbTelemetry {
        let scaled16 = self.fsr_raw12.map(|r| r.min(4095) << 4);
        let accel_raw = [
            ((self.imu_accel_mg[0] as i64 * 1000) / LSM6DSV_ACCEL_UG_PER_LSB)
                .clamp(i16::MIN as i64, i16::MAX as i64) as i16,
            ((self.imu_accel_mg[1] as i64 * 1000) / LSM6DSV_ACCEL_UG_PER_LSB)
                .clamp(i16::MIN as i64, i16::MAX as i64) as i16,
            ((self.imu_accel_mg[2] as i64 * 1000) / LSM6DSV_ACCEL_UG_PER_LSB)
                .clamp(i16::MIN as i64, i16::MAX as i64) as i16,
        ];
        let mut flags = 0u16;
        if self.imu_crash_latched {
            flags |= PROTO_FLAG_CRASH_LATCHED | PROTO_FLAG_ERROR_LATCHED;
        }
        if self.fsr_short_mask != 0 {
            flags |= PROTO_FLAG_FSR_SHORT | PROTO_FLAG_ERROR_LATCHED;
        }
        if self.fsr_open_mask != 0 {
            flags |= PROTO_FLAG_FSR_OPEN;
        }
        PcbTelemetry {
            seq,
            uptime_us: self.uptime_us,
            recv_us,
            fsr_raw12: self.fsr_raw12,
            fsr_scaled16: scaled16,
            fsr_force_mn: self.fsr_force_mn,
            accel_raw,
            gyro_raw: [0; 3],
            accel_mg: self.imu_accel_mg,
            // STATUS/POST JSON carries only the stationary zero-rate bias, not an angular rate.
            gyro_mdps: [0; 3],
            imu_crash_latched: self.imu_crash_latched,
            mic_rms_lsb: self.mic_rms_lsb,
            mic_band_rms: self.mic_band_rms,
            vdda_mv: self.vdda_mv,
            vbus_mv: self.vbus_mv,
            temp_c_x10: self.temp_c_x10,
            fsr_short_mask: self.fsr_short_mask,
            fsr_open_mask: self.fsr_open_mask,
            flags,
            imu_saturated: false,
            mic_clipped: false,
        }
    }
}

/// Encodes a 24-byte `0x01` binary FSR sample frame matching `protocol_encode_sample_bin`.
pub fn encode_sample_bin(
    seq: u32,
    timestamp_us: u32,
    scaled16: [u16; 4],
    flags: u16,
) -> [u8; PROTO_SAMPLE_FRAME_LEN] {
    let mut out = [0u8; PROTO_SAMPLE_FRAME_LEN];
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_SAMPLE;
    out[3] = PROTO_SAMPLE_PAYLOAD_LEN as u8;
    out[4..8].copy_from_slice(&seq.to_le_bytes());
    out[8..12].copy_from_slice(&timestamp_us.to_le_bytes());
    out[12..14].copy_from_slice(&scaled16[0].to_le_bytes());
    out[14..16].copy_from_slice(&scaled16[1].to_le_bytes());
    out[16..18].copy_from_slice(&scaled16[2].to_le_bytes());
    out[18..20].copy_from_slice(&scaled16[3].to_le_bytes());
    out[20..22].copy_from_slice(&flags.to_le_bytes());
    let crc = crc16_ccitt_false(&out[2..22]);
    out[22..24].copy_from_slice(&crc.to_le_bytes());
    out
}

/// Encodes a 42-byte `0x03` extended 4-tier binary frame matching `protocol_encode_ext4_bin`.
pub fn encode_ext4_bin(t: &PcbTelemetry) -> [u8; PROTO_EXT4_FRAME_LEN] {
    let mut out = [0u8; PROTO_EXT4_FRAME_LEN];
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_EXT4;
    out[3] = PROTO_EXT4_PAYLOAD_LEN as u8;
    out[4..8].copy_from_slice(&t.seq.to_le_bytes());
    out[8..12].copy_from_slice(&(t.uptime_us as u32).to_le_bytes());
    out[12..14].copy_from_slice(&t.fsr_scaled16[0].to_le_bytes());
    out[14..16].copy_from_slice(&t.fsr_scaled16[1].to_le_bytes());
    out[16..18].copy_from_slice(&t.fsr_scaled16[2].to_le_bytes());
    out[18..20].copy_from_slice(&t.fsr_scaled16[3].to_le_bytes());
    out[20..22].copy_from_slice(&t.accel_raw[0].to_le_bytes());
    out[22..24].copy_from_slice(&t.accel_raw[1].to_le_bytes());
    out[24..26].copy_from_slice(&t.accel_raw[2].to_le_bytes());
    out[26..28].copy_from_slice(&t.gyro_raw[0].to_le_bytes());
    out[28..30].copy_from_slice(&t.gyro_raw[1].to_le_bytes());
    out[30..32].copy_from_slice(&t.gyro_raw[2].to_le_bytes());
    out[32..34].copy_from_slice(&t.mic_rms_lsb.to_le_bytes());
    out[34..36].copy_from_slice(&t.mic_band_rms.to_le_bytes());
    out[36..38].copy_from_slice(&t.vbus_mv.to_le_bytes());
    out[38..40].copy_from_slice(&t.flags.to_le_bytes());
    let crc = crc16_ccitt_false(&out[2..40]);
    out[40..42].copy_from_slice(&crc.to_le_bytes());
    out
}

/// Encodes a `0x02` binary text reply frame matching `protocol_encode_text_bin`.
pub fn encode_text_bin(text: &str, out: &mut [u8]) -> Option<usize> {
    let bytes = text.as_bytes();
    let mut tlen = 0usize;
    while tlen < bytes.len() && tlen < 250 && bytes[tlen] != b'\n' && bytes[tlen] != b'\r' {
        tlen += 1;
    }
    let total = 6 + tlen;
    if out.len() < total {
        return None;
    }
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_TEXT;
    out[3] = tlen as u8;
    out[4..4 + tlen].copy_from_slice(&bytes[..tlen]);
    let crc = crc16_ccitt_false(&out[2..4 + tlen]);
    out[4 + tlen..6 + tlen].copy_from_slice(&crc.to_le_bytes());
    Some(total)
}

/// Encodes a CSV sample line matching `protocol_encode_sample_csv` (`seq,t_us,f1,f2,f3,f4\n`).
pub fn encode_sample_csv(seq: u32, timestamp_us: u32, scaled16: [u16; 4]) -> String {
    format!(
        "{},{},{},{},{},{}\n",
        seq, timestamp_us, scaled16[0], scaled16[1], scaled16[2], scaled16[3]
    )
}

/// Decoded packet emitted from `StreamParser::feed_bytes`.
///
/// Notice `Telemetry(PcbTelemetry)` and `TextLine(&str)` require ZERO heap allocations!
#[derive(Debug, PartialEq)]
pub enum ParsedPacket<'a> {
    /// Decoded sensor telemetry sample (from `0x03` ext4, `0x01` sample, or CSV line).
    Telemetry(PcbTelemetry),
    /// Decoded firmware `POST` or `STATUS` JSON report alongside its mapped `PcbTelemetry`.
    StatusJson(Box<PcbStatusJson>, PcbTelemetry),
    /// Firmware `# ...` banner/reply or other text line (borrowed directly from parser scratch).
    TextLine { text: &'a str, binary: bool },
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ParserStats {
    pub frames_ok: u64,
    pub bad_crc: u64,
    pub bad_lines: u64,
    pub garbage_bytes: u64,
    pub unknown_frames: u64,
    pub json_status_ok: u64,
}

/// Zero-allocation incremental parser for mixed Rev-B2 binary (`0x01`/`0x02`/`0x03`),
/// CSV, `#` ASCII replies, and `POST`/`STATUS` JSON lines.
pub struct StreamParser {
    buf: [u8; PARSER_BUF_CAP],
    len: usize,
    /// Cached slow-changing diagnostics from the last `POST`/`STATUS` JSON packet (`vdda_mv`, `temp_c_x10`).
    last_vdda_mv: u16,
    last_temp_c_x10: i16,
    /// Firmware stationary gyro zero-rate bias from the last `POST`/`STATUS` JSON.
    last_gyro_bias_mdps: [i32; 3],
    last_seq: u32,
    /// Reassembly buffer for `POST`/`STATUS` JSON split across consecutive `0x02` text frames.
    json_buf: [u8; JSON_REASSEMBLY_CAP],
    json_len: usize,
    pub stats: ParserStats,
}

impl Default for StreamParser {
    fn default() -> Self {
        Self::new()
    }
}

impl StreamParser {
    pub const fn new() -> Self {
        Self {
            buf: [0u8; PARSER_BUF_CAP],
            len: 0,
            last_vdda_mv: 3300,
            last_temp_c_x10: 300,
            last_gyro_bias_mdps: [0; 3],
            last_seq: 0,
            json_buf: [0u8; JSON_REASSEMBLY_CAP],
            json_len: 0,
            stats: ParserStats {
                frames_ok: 0,
                bad_crc: 0,
                bad_lines: 0,
                garbage_bytes: 0,
                unknown_frames: 0,
                json_status_ok: 0,
            },
        }
    }

    pub fn reset(&mut self) {
        self.len = 0;
        self.json_len = 0;
    }

    /// Handles one binary `0x02` text frame. In `BIN`/`FULL` stream modes the firmware splits
    /// replies longer than one frame (POST/STATUS JSON is ~560 B) into consecutive frames;
    /// a frame starting with `{` opens a JSON reassembly that continues until it parses.
    fn handle_binary_text<F>(&mut self, payload: &[u8], recv_us: u64, on_packet: &mut F)
    where
        F: FnMut(ParsedPacket<'_>),
    {
        if payload.first() == Some(&b'{') {
            self.json_len = 0;
        } else if self.json_len == 0 {
            match std::str::from_utf8(payload) {
                Ok(text) => on_packet(ParsedPacket::TextLine { text, binary: true }),
                Err(_) => self.stats.bad_lines += 1,
            }
            return;
        }
        if self.json_len + payload.len() > JSON_REASSEMBLY_CAP {
            self.stats.bad_lines += 1;
            self.json_len = 0;
            return;
        }
        self.json_buf[self.json_len..self.json_len + payload.len()].copy_from_slice(payload);
        self.json_len += payload.len();
        if self.json_buf[self.json_len - 1] != b'}' {
            return; // more continuation frames expected
        }
        let json = &self.json_buf[..self.json_len];
        if let Ok(status) = serde_json::from_slice::<PcbStatusJson>(json) {
            self.last_vdda_mv = status.vdda_mv;
            self.last_temp_c_x10 = status.temp_c_x10;
            self.last_gyro_bias_mdps = status.imu_gyro_bias_mdps;
            let telem = status.to_telemetry(self.last_seq, recv_us);
            self.stats.json_status_ok += 1;
            self.json_len = 0;
            on_packet(ParsedPacket::StatusJson(Box::new(status), telem));
        } else if serde_json::from_slice::<serde::de::IgnoredAny>(json).is_ok() {
            // Complete non-status JSON (e.g. I2C_SCAN).
            if let Ok(text) = std::str::from_utf8(json) {
                on_packet(ParsedPacket::TextLine { text, binary: true });
            }
            self.json_len = 0;
        }
        // else: a chunk boundary happened to end in '}' mid-document; keep accumulating.
    }

    /// Feeds raw serial bytes and invokes `on_packet` for every complete decoded item.
    ///
    /// Hot-path binary (`0x01`, `0x03`) and CSV packets perform ZERO heap allocations.
    pub fn feed_bytes<F>(&mut self, chunk: &[u8], mut on_packet: F)
    where
        F: FnMut(ParsedPacket<'_>),
    {
        let mut offset = 0usize;
        while offset < chunk.len() {
            let space = PARSER_BUF_CAP - self.len;
            if space == 0 {
                // Buffer saturated with unparseable garbage; drop oldest half and resync.
                let drop_n = PARSER_BUF_CAP / 2;
                self.buf.copy_within(drop_n..self.len, 0);
                self.len -= drop_n;
                self.stats.garbage_bytes += drop_n as u64;
            }
            let take = (chunk.len() - offset).min(PARSER_BUF_CAP - self.len);
            self.buf[self.len..self.len + take].copy_from_slice(&chunk[offset..offset + take]);
            self.len += take;
            offset += take;

            self.drain(&mut on_packet);
        }
    }

    fn drain<F>(&mut self, on_packet: &mut F)
    where
        F: FnMut(ParsedPacket<'_>),
    {
        let mut i = 0usize;
        let n = self.len;

        while i < n {
            if self.buf[i] == PROTO_SYNC0 {
                if n - i < 4 {
                    break;
                }
                if self.buf[i + 1] != PROTO_SYNC1 {
                    self.stats.garbage_bytes += 1;
                    i += 1;
                    continue;
                }
                let ftype = self.buf[i + 2];
                let plen = self.buf[i + 3] as usize;
                let end = i + 6 + plen;
                if end > n {
                    break;
                }
                let body = &self.buf[i + 2..i + 4 + plen];
                let expected_crc = u16::from_le_bytes([self.buf[i + 4 + plen], self.buf[i + 5 + plen]]);
                if crc16_ccitt_false(body) != expected_crc {
                    self.stats.bad_crc += 1;
                    i += 1; // resync byte-by-byte like protocol.py
                    continue;
                }
                let payload = &self.buf[i + 4..i + 4 + plen];
                let recv_us = monotonic_us();
                match ftype {
                    PROTO_FRAME_EXT4 if plen >= PROTO_EXT4_PAYLOAD_LEN => {
                        let t = decode_ext4_payload(
                            payload,
                            self.last_vdda_mv,
                            self.last_temp_c_x10,
                            self.last_gyro_bias_mdps,
                            recv_us,
                        );
                        self.last_seq = t.seq;
                        self.stats.frames_ok += 1;
                        on_packet(ParsedPacket::Telemetry(t));
                    }
                    PROTO_FRAME_SAMPLE if plen >= PROTO_SAMPLE_PAYLOAD_LEN => {
                        let t = decode_sample_payload(
                            payload,
                            self.last_vdda_mv,
                            self.last_temp_c_x10,
                            recv_us,
                        );
                        self.last_seq = t.seq;
                        self.stats.frames_ok += 1;
                        on_packet(ParsedPacket::Telemetry(t));
                    }
                    PROTO_FRAME_TEXT => {
                        self.stats.frames_ok += 1;
                        // Copy out of `buf` (<= 255 B, stack only) so the reassembler may borrow `self`.
                        let mut tmp = [0u8; 256];
                        tmp[..plen].copy_from_slice(payload);
                        self.handle_binary_text(&tmp[..plen], recv_us, on_packet);
                    }
                    _ => {
                        self.stats.unknown_frames += 1;
                    }
                }
                i = end;
            } else {
                // Text mode line terminated by '\n' (cut short if 0xA5 sync starts).
                let mut j = i;
                while j < n && self.buf[j] != b'\n' && self.buf[j] != PROTO_SYNC0 {
                    j += 1;
                }
                if j >= n {
                    if n - i > MAX_TEXT_LINE {
                        self.stats.garbage_bytes += (n - i) as u64;
                        i = n;
                    }
                    break;
                }
                if self.buf[j] == PROTO_SYNC0 {
                    if self.buf[i..j].iter().any(|&b| !b.is_ascii_whitespace()) {
                        self.stats.bad_lines += 1;
                    }
                    i = j;
                    continue;
                }
                let raw_line = &self.buf[i..j];
                i = j + 1;

                let trimmed = trim_ascii_line(raw_line);
                if trimmed.is_empty() {
                    continue;
                }

                // Recover "# ..." banner/reply glued onto a partial sample fragment (exact protocol.py rule).
                if let Some(hash_pos) = trimmed.iter().position(|&b| b == b'#') {
                    if hash_pos > 0 {
                        self.stats.bad_lines += 1;
                    }
                    if let Ok(text) = std::str::from_utf8(&trimmed[hash_pos..]) {
                        self.stats.frames_ok += 1;
                        on_packet(ParsedPacket::TextLine {
                            text,
                            binary: false,
                        });
                    } else {
                        self.stats.bad_lines += 1;
                    }
                    continue;
                }

                // Firmware POST / STATUS / I2C_SCAN JSON line.
                if trimmed[0] == b'{' {
                    let recv_us = monotonic_us();
                    if let Ok(status) = serde_json::from_slice::<PcbStatusJson>(trimmed) {
                        self.last_vdda_mv = status.vdda_mv;
                        self.last_temp_c_x10 = status.temp_c_x10;
                        self.last_gyro_bias_mdps = status.imu_gyro_bias_mdps;
                        let telem = status.to_telemetry(self.last_seq, recv_us);
                        self.stats.frames_ok += 1;
                        self.stats.json_status_ok += 1;
                        on_packet(ParsedPacket::StatusJson(Box::new(status), telem));
                    } else if let Ok(text) = std::str::from_utf8(trimmed) {
                        // Valid JSON line such as I2C_SCAN
                        self.stats.frames_ok += 1;
                        on_packet(ParsedPacket::TextLine {
                            text,
                            binary: false,
                        });
                    } else {
                        self.stats.bad_lines += 1;
                    }
                    continue;
                }

                // CSV sample line: seq,t_us,f1,f2,f3,f4
                if let Some(t) = parse_csv_line(
                    trimmed,
                    self.last_vdda_mv,
                    self.last_temp_c_x10,
                    monotonic_us(),
                ) {
                    self.last_seq = t.seq;
                    self.stats.frames_ok += 1;
                    on_packet(ParsedPacket::Telemetry(t));
                } else {
                    self.stats.bad_lines += 1;
                }
            }
        }

        if i > 0 {
            if i < self.len {
                self.buf.copy_within(i..self.len, 0);
            }
            self.len -= i;
        }
    }
}

fn decode_sample_payload(
    p: &[u8],
    last_vdda_mv: u16,
    last_temp_c_x10: i16,
    recv_us: u64,
) -> PcbTelemetry {
    let seq = u32::from_le_bytes([p[0], p[1], p[2], p[3]]);
    let timestamp_us = u32::from_le_bytes([p[4], p[5], p[6], p[7]]) as u64;
    let scaled16 = [
        u16::from_le_bytes([p[8], p[9]]),
        u16::from_le_bytes([p[10], p[11]]),
        u16::from_le_bytes([p[12], p[13]]),
        u16::from_le_bytes([p[14], p[15]]),
    ];
    let flags = u16::from_le_bytes([p[16], p[17]]);

    let (raw12, force_mn, mut short_mask) = decode_fsr_scaled(scaled16);
    if (flags & PROTO_FLAG_FSR_SHORT) != 0 && short_mask == 0 {
        short_mask = 0x0F;
    }
    let open_mask = if (flags & PROTO_FLAG_FSR_OPEN) != 0 {
        0x0F
    } else {
        0
    };

    PcbTelemetry {
        seq,
        uptime_us: timestamp_us,
        recv_us,
        fsr_raw12: raw12,
        fsr_scaled16: scaled16,
        fsr_force_mn: force_mn,
        accel_raw: [0, 0, 2049],
        gyro_raw: [0; 3],
        accel_mg: [0, 0, 1000],
        gyro_mdps: [0; 3],
        imu_crash_latched: (flags & PROTO_FLAG_CRASH_LATCHED) != 0,
        mic_rms_lsb: 18,
        mic_band_rms: 12,
        vdda_mv: last_vdda_mv,
        vbus_mv: 5000,
        temp_c_x10: last_temp_c_x10,
        fsr_short_mask: short_mask,
        fsr_open_mask: open_mask,
        flags,
        imu_saturated: (flags & PROTO_FLAG_IMU_SAT) != 0,
        mic_clipped: (flags & PROTO_FLAG_MIC_CLIP) != 0,
    }
}

fn decode_ext4_payload(
    p: &[u8],
    last_vdda_mv: u16,
    last_temp_c_x10: i16,
    gyro_bias_mdps: [i32; 3],
    recv_us: u64,
) -> PcbTelemetry {
    let seq = u32::from_le_bytes([p[0], p[1], p[2], p[3]]);
    let timestamp_us = u32::from_le_bytes([p[4], p[5], p[6], p[7]]) as u64;
    let scaled16 = [
        u16::from_le_bytes([p[8], p[9]]),
        u16::from_le_bytes([p[10], p[11]]),
        u16::from_le_bytes([p[12], p[13]]),
        u16::from_le_bytes([p[14], p[15]]),
    ];
    let accel_raw = [
        i16::from_le_bytes([p[16], p[17]]),
        i16::from_le_bytes([p[18], p[19]]),
        i16::from_le_bytes([p[20], p[21]]),
    ];
    let gyro_raw = [
        i16::from_le_bytes([p[22], p[23]]),
        i16::from_le_bytes([p[24], p[25]]),
        i16::from_le_bytes([p[26], p[27]]),
    ];
    let mic_rms_lsb = u16::from_le_bytes([p[28], p[29]]);
    let mic_band_rms = u16::from_le_bytes([p[30], p[31]]);
    let vbus_mv = u16::from_le_bytes([p[32], p[33]]);
    let flags = u16::from_le_bytes([p[34], p[35]]);

    let (raw12, force_mn, mut short_mask) = decode_fsr_scaled(scaled16);
    if (flags & PROTO_FLAG_FSR_SHORT) != 0 && short_mask == 0 {
        short_mask = 0x0F;
    }
    let open_mask = if (flags & PROTO_FLAG_FSR_OPEN) != 0 {
        0x0F
    } else {
        0
    };

    PcbTelemetry {
        seq,
        uptime_us: timestamp_us,
        recv_us,
        fsr_raw12: raw12,
        fsr_scaled16: scaled16,
        fsr_force_mn: force_mn,
        accel_raw,
        gyro_raw,
        accel_mg: accel_raw_to_mg(accel_raw),
        gyro_mdps: {
            // The 0x03 frame carries raw gyro counts; remove the firmware's stationary
            // zero-rate bias (reported in POST/STATUS JSON) so a still hand reads ~0 dps.
            let g = gyro_raw_to_mdps(gyro_raw);
            [
                g[0] - gyro_bias_mdps[0],
                g[1] - gyro_bias_mdps[1],
                g[2] - gyro_bias_mdps[2],
            ]
        },
        imu_crash_latched: (flags & PROTO_FLAG_CRASH_LATCHED) != 0,
        mic_rms_lsb,
        mic_band_rms,
        vdda_mv: last_vdda_mv,
        vbus_mv,
        temp_c_x10: last_temp_c_x10,
        fsr_short_mask: short_mask,
        fsr_open_mask: open_mask,
        flags,
        imu_saturated: (flags & PROTO_FLAG_IMU_SAT) != 0,
        mic_clipped: (flags & PROTO_FLAG_MIC_CLIP) != 0,
    }
}

fn parse_csv_line(
    line: &[u8],
    last_vdda_mv: u16,
    last_temp_c_x10: i16,
    recv_us: u64,
) -> Option<PcbTelemetry> {
    let mut vals = [0u64; 6];
    let mut col = 0usize;
    let mut has_digit = false;
    let mut acc = 0u64;

    for &b in line {
        if b == b',' {
            if !has_digit || col >= 5 {
                return None;
            }
            vals[col] = acc;
            col += 1;
            acc = 0;
            has_digit = false;
        } else if b.is_ascii_digit() {
            acc = acc.checked_mul(10)?.checked_add((b - b'0') as u64)?;
            has_digit = true;
        } else {
            return None;
        }
    }
    if !has_digit || col != 5 {
        return None;
    }
    vals[5] = acc;

    if vals[0] > u32::MAX as u64 || vals[1] > u32::MAX as u64 {
        return None;
    }
    for &f in &vals[2..6] {
        if f > FSR_FULL_SCALE_16B as u64 {
            return None;
        }
    }

    let seq = vals[0] as u32;
    let timestamp_us = vals[1];
    let scaled16 = [vals[2] as u16, vals[3] as u16, vals[4] as u16, vals[5] as u16];
    let (raw12, force_mn, short_mask) = decode_fsr_scaled(scaled16);

    Some(PcbTelemetry {
        seq,
        uptime_us: timestamp_us,
        recv_us,
        fsr_raw12: raw12,
        fsr_scaled16: scaled16,
        fsr_force_mn: force_mn,
        accel_raw: [0, 0, 2049],
        gyro_raw: [0; 3],
        accel_mg: [0, 0, 1000],
        gyro_mdps: [0; 3],
        imu_crash_latched: false,
        mic_rms_lsb: 18,
        mic_band_rms: 12,
        vdda_mv: last_vdda_mv,
        vbus_mv: 5000,
        temp_c_x10: last_temp_c_x10,
        fsr_short_mask: short_mask,
        fsr_open_mask: 0,
        flags: 0,
        imu_saturated: false,
        mic_clipped: false,
    })
}

#[inline]
fn decode_fsr_scaled(scaled16: [u16; 4]) -> ([u16; 4], [u16; 4], u8) {
    let mut raw12 = [0u16; 4];
    let mut force_mn = [0u16; 4];
    let mut short_mask = 0u8;
    for (i, &s16) in scaled16.iter().enumerate() {
        let r = (s16 >> 4).min(4095);
        raw12[i] = r;
        force_mn[i] = eval_default_fsr_lut_mn(r);
        if r > FSR_RAW12_SHORT_THRESH {
            short_mask |= 1u8 << i;
        }
    }
    (raw12, force_mn, short_mask)
}

#[inline]
fn trim_ascii_line(mut s: &[u8]) -> &[u8] {
    while let Some(&first) = s.first() {
        if first == b' ' || first == b'\r' {
            s = &s[1..];
        } else {
            break;
        }
    }
    while let Some(&last) = s.last() {
        if last == b' ' || last == b'\r' {
            s = &s[..s.len() - 1];
        } else {
            break;
        }
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn golden_firmware_sample_bin_and_ext4_bin_roundtrip() {
        // Exact fixture values from firmware/tests/test_firmware.c lines 481-519.
        let sample_bin = encode_sample_bin(42, 123_456, [160, 320, 480, 640], PROTO_FLAG_RESTART);
        assert_eq!(sample_bin.len(), PROTO_SAMPLE_FRAME_LEN);
        assert_eq!(&sample_bin[0..4], &[0xA5, 0x5A, 0x01, 18]);
        let rx_crc = u16::from_le_bytes([sample_bin[22], sample_bin[23]]);
        assert_eq!(rx_crc, crc16_ccitt_false(&sample_bin[2..22]));

        let mut ext_in = PcbTelemetry::nominal(42, 123_456, 0);
        ext_in.fsr_raw12 = [10, 20, 30, 40];
        ext_in.fsr_scaled16 = [160, 320, 480, 640];
        ext_in.accel_raw = [0, 0, 2051]; // ~1000 mg
        ext_in.gyro_raw = [10, -20, 30];
        ext_in.mic_rms_lsb = 18;
        ext_in.mic_band_rms = 12;
        ext_in.vbus_mv = 5012;
        ext_in.flags = PROTO_FLAG_CRASH_LATCHED | PROTO_FLAG_ERROR_LATCHED;

        let ext_bin = encode_ext4_bin(&ext_in);
        assert_eq!(ext_bin.len(), PROTO_EXT4_FRAME_LEN);
        assert_eq!(&ext_bin[0..4], &[0xA5, 0x5A, 0x03, 36]);
        let ecrc = u16::from_le_bytes([ext_bin[40], ext_bin[41]]);
        assert_eq!(ecrc, crc16_ccitt_false(&ext_bin[2..40]));

        let mut parser = StreamParser::new();
        let mut decoded = Vec::new();
        // Feed in tiny odd chunks with leading garbage + corrupt CRC + valid frames.
        let mut wire = Vec::new();
        wire.extend_from_slice(&[0xA5, 0x00, 0x99]); // false sync + garbage
        let mut bad = sample_bin;
        bad[10] ^= 0xFF; // corrupt CRC
        wire.extend_from_slice(&bad);
        wire.extend_from_slice(&sample_bin);
        wire.extend_from_slice(&ext_bin);
        wire.extend_from_slice(encode_sample_csv(42, 123_456, [160, 320, 480, 640]).as_bytes());
        let mut txt_frame = [0u8; 64];
        let tlen = encode_text_bin("# OK STREAM active=1 mode=FULL", &mut txt_frame).unwrap();
        wire.extend_from_slice(&txt_frame[..tlen]);

        let mut text_replies = Vec::new();
        for chunk in wire.chunks(5) {
            parser.feed_bytes(chunk, |pkt| match pkt {
                ParsedPacket::Telemetry(t) => decoded.push(t),
                ParsedPacket::TextLine { text, binary } => {
                    text_replies.push((text.to_string(), binary));
                }
                ParsedPacket::StatusJson(_, _) => {}
            });
        }

        assert_eq!(parser.stats.bad_crc, 1);
        assert_eq!(decoded.len(), 3);
        assert_eq!(decoded[0].seq, 42);
        assert_eq!(decoded[0].fsr_raw12, [10, 20, 30, 40]);
        assert_eq!(decoded[0].flags, PROTO_FLAG_RESTART);

        assert_eq!(decoded[1].seq, 42);
        assert_eq!(decoded[1].vbus_mv, 5012);
        assert_eq!(decoded[1].mic_rms_lsb, 18);
        assert_eq!(decoded[1].mic_band_rms, 12);
        assert_eq!(decoded[1].gyro_mdps, [1400, -2800, 4200]);
        assert!(decoded[1].imu_crash_latched);

        assert_eq!(decoded[2].seq, 42);
        assert_eq!(decoded[2].fsr_scaled16, [160, 320, 480, 640]);

        assert_eq!(
            text_replies,
            vec![("# OK STREAM active=1 mode=FULL".to_string(), true)]
        );
    }

    #[test]
    fn parses_exact_firmware_post_and_status_json_lines() {
        // Exact JSON structure formatted by firmware/src/protocol.c protocol_format_status_json().
        let post_line = concat!(
            r#"{"cmd":"POST","pass":true,"vdda_mv":3302,"vbus_mv":5012,"temp_c_x10":312,"#,
            r#""imu_ok":true,"imu_who_am_i":112,"imu_who_am_i_hex":"0x70","#,
            r#""imu_accel_mg":[0,0,1001],"imu_accel_norm_mg":1001,"#,
            r#""imu_gyro_bias_mdps":[120,0,0],"imu_crash_latched":false,"#,
            r#""mic_ok":true,"mic_gain_x":-15,"mic_rms_lsb":18,"mic_band_rms":12,"#,
            r#""fsr_raw12":[10,20,30,40],"fsr_force_mn":[6,11,17,23],"#,
            r#""fsr_short_mask":0,"fsr_open_mask":0,"i2c_ok":true,"i2c_addrs":[],"uptime_us":1254300}"#,
            "\n"
        );
        let status_crash_line = concat!(
            r#"{"cmd":"STATUS","pass":false,"vdda_mv":3301,"vbus_mv":4995,"temp_c_x10":320,"#,
            r#""imu_ok":true,"imu_who_am_i":112,"imu_who_am_i_hex":"0x70","#,
            r#""imu_accel_mg":[4200,0,1000],"imu_accel_norm_mg":4317,"#,
            r#""imu_gyro_bias_mdps":[0,0,0],"imu_crash_latched":true,"#,
            r#""mic_ok":true,"mic_gain_x":-15,"mic_rms_lsb":520,"mic_band_rms":380,"#,
            r#""fsr_raw12":[4050,20,30,40],"fsr_force_mn":[18633,11,17,23],"#,
            r#""fsr_short_mask":1,"fsr_open_mask":0,"i2c_ok":true,"i2c_addrs":[60],"uptime_us":1300000}"#,
            "\n"
        );

        let mut parser = StreamParser::new();
        let mut reports = Vec::new();
        parser.feed_bytes(post_line.as_bytes(), |pkt| {
            if let ParsedPacket::StatusJson(st, telem) = pkt {
                reports.push((*st, telem));
            }
        });
        parser.feed_bytes(status_crash_line.as_bytes(), |pkt| {
            if let ParsedPacket::StatusJson(st, telem) = pkt {
                reports.push((*st, telem));
            }
        });

        assert_eq!(reports.len(), 2);
        assert_eq!(reports[0].0.cmd, "POST");
        assert!(reports[0].0.pass);
        assert_eq!(reports[0].0.imu_who_am_i, 0x70);
        assert_eq!(reports[0].1.vdda_mv, 3302);
        assert_eq!(reports[0].1.vbus_mv, 5012);
        assert_eq!(reports[0].1.fsr_force_mn, [6, 11, 17, 23]);
        assert!(!reports[0].1.imu_crash_latched);

        assert_eq!(reports[1].0.cmd, "STATUS");
        assert!(reports[1].1.imu_crash_latched);
        assert_eq!(reports[1].1.fsr_short_mask, 1);
        assert_eq!(reports[1].1.mic_rms_lsb, 520);
        assert_eq!(reports[1].1.accel_mg, [4200, 0, 1000]);
    }

    #[test]
    fn recovers_glued_hash_banner_fragment() {
        let mut parser = StreamParser::new();
        let mut lines = Vec::new();
        parser.feed_bytes(
            b"40212,20106# FSR Hand Sensor fw 2.0.0 board STM32G431-RevB serial 0123\n",
            |pkt| {
                if let ParsedPacket::TextLine { text, binary } = pkt {
                    lines.push((text.to_string(), binary));
                }
            },
        );
        assert_eq!(parser.stats.bad_lines, 1);
        assert_eq!(lines.len(), 1);
        assert!(lines[0].0.starts_with("# FSR Hand Sensor fw 2.0.0"));
        assert!(!lines[0].1);
    }

    #[test]
    fn reassembles_status_json_split_across_binary_text_frames_and_removes_gyro_bias() {
        // FULL-mode firmware splits the ~560 B STATUS JSON into 250 B `0x02` continuation frames.
        let status = concat!(
            r#"{"cmd":"STATUS","pass":true,"vdda_mv":3291,"vbus_mv":5094,"temp_c_x10":392,"#,
            r#""imu_ok":true,"imu_who_am_i":112,"imu_who_am_i_hex":"0x70","#,
            r#""imu_accel_mg":[-110,-230,990],"imu_accel_norm_mg":1020,"#,
            r#""imu_gyro_bias_mdps":[-652,-628,297],"imu_crash_latched":false,"#,
            r#""mic_ok":true,"mic_gain_x":-15,"mic_rms_lsb":2,"mic_band_rms":1,"#,
            r#""fsr_raw12":[0,1,0,0],"fsr_force_mn":[0,1,0,0],"#,
            r#""fsr_short_mask":0,"fsr_open_mask":0,"i2c_ok":true,"i2c_addrs":[],"uptime_us":91996205}"#
        );
        assert!(status.len() > 250);

        let mut ext_in = PcbTelemetry::nominal(7, 1000, 0);
        ext_in.gyro_raw = [-5, -4, 2]; // -700, -560, +280 mdps raw
        let ext_bin = encode_ext4_bin(&ext_in);

        let mut wire = Vec::new();
        let mut frame = [0u8; 300];
        let chunks: Vec<&[u8]> = status.as_bytes().chunks(250).collect();
        for (i, c) in chunks.iter().enumerate() {
            let n = encode_text_bin(std::str::from_utf8(c).unwrap(), &mut frame).unwrap();
            wire.extend_from_slice(&frame[..n]);
            if i == 0 {
                wire.extend_from_slice(&ext_bin); // telemetry interleaved mid-reply
            }
        }
        wire.extend_from_slice(&ext_bin);

        let mut parser = StreamParser::new();
        let mut statuses = Vec::new();
        let mut samples = Vec::new();
        for chunk in wire.chunks(7) {
            parser.feed_bytes(chunk, |pkt| match pkt {
                ParsedPacket::StatusJson(st, _) => statuses.push(*st),
                ParsedPacket::Telemetry(t) => samples.push(t),
                ParsedPacket::TextLine { text, .. } => panic!("unexpected text {text}"),
            });
        }
        assert_eq!(statuses.len(), 1);
        assert_eq!(statuses[0].temp_c_x10, 392);
        assert_eq!(statuses[0].imu_gyro_bias_mdps, [-652, -628, 297]);
        assert_eq!(samples.len(), 2);
        // Before STATUS arrives: raw rate. After: bias removed, cached rails applied.
        assert_eq!(samples[0].gyro_mdps, [-700, -560, 280]);
        assert_eq!(samples[1].gyro_mdps, [-48, 68, -17]);
        assert_eq!(samples[1].vdda_mv, 3291);
        assert_eq!(samples[1].temp_c_x10, 392);
    }
}
