//! Exact Feetech half-duplex binary protocol (`0xFF 0xFF ID LEN INST PARAMS CHKSUM`, 1 Mbps)
//! for both `STS3215` (little-endian) and `SCS0009` (big-endian) servos.

use picker_core::{JointTelemetry, SO101_MAX_SAFE_TICKS, SO101_MIN_SAFE_TICKS};
use serde::{Deserialize, Serialize};
use thiserror::Error;

pub const BROADCAST_ID: u8 = 0xFE;

pub const INST_PING: u8 = 0x01;
pub const INST_READ: u8 = 0x02;
pub const INST_WRITE: u8 = 0x03;
pub const INST_REG_WRITE: u8 = 0x04;
pub const INST_ACTION: u8 = 0x05;
pub const INST_SYNC_READ: u8 = 0x82;
pub const INST_SYNC_WRITE: u8 = 0x83;

pub const REG_TORQUE_ENABLE: u8 = 0x28; // 40
pub const REG_ACC: u8 = 0x29; // 41
pub const REG_GOAL_POSITION_L: u8 = 0x2A; // 42
pub const REG_GOAL_TIME_L: u8 = 0x2C; // 44
pub const REG_GOAL_SPEED_L: u8 = 0x2E; // 46
pub const REG_TORQUE_LIMIT_L: u8 = 0x30; // 48
pub const REG_LOCK: u8 = 0x37; // 55
pub const REG_PRESENT_POSITION_L: u8 = 0x38; // 56
pub const REG_PRESENT_SPEED_L: u8 = 0x3A; // 58
pub const REG_PRESENT_LOAD_L: u8 = 0x3C; // 60
pub const REG_PRESENT_VOLTAGE: u8 = 0x3E; // 62
pub const REG_PRESENT_TEMP: u8 = 0x3F; // 63
pub const REG_SERVO_STATUS: u8 = 0x41; // 65
pub const REG_MOVING: u8 = 0x42; // 66
pub const REG_PRESENT_CURRENT_L: u8 = 0x45; // 69

/// STS3215 telemetry block start register (`56 = 0x38`, `Present_Position_L`).
pub const STS3215_TELEMETRY_START_REG: u8 = REG_PRESENT_POSITION_L;
/// STS3215 telemetry block byte length covering RAM registers `56..=70` inclusive (15 bytes).
pub const STS3215_TELEMETRY_LEN: u8 = 15;
/// STS3215 `Present_Current` scale factor in milliamps per LSB (`6.5 mA / LSB`).
pub const STS3215_CURRENT_MA_PER_LSB: f32 = 6.5;

/// Compile-time pre-encoded broadcast E-STOP packet (`ID=0xFE`, `WRITE`, `TORQUE_ENABLE=0`).
///
/// Checksum: `!(0xFE + 0x04 + 0x03 + 0x28 + 0x00) = !(0x2D) = 0xD2`.
/// Dispatched straight to raw UART fd without heap allocation or mutex acquisition!
pub const ESTOP_BROADCAST_TORQUE_OFF: [u8; 8] = [
    0xFF,
    0xFF,
    BROADCAST_ID,
    0x04,
    INST_WRITE,
    REG_TORQUE_ENABLE,
    0x00,
    0xD2,
];

/// Compile-time pre-encoded broadcast torque-enable packet (`ID=0xFE`, `WRITE`, `TORQUE_ENABLE=1`).
///
/// Checksum: `!(0xFE + 0x04 + 0x03 + 0x28 + 0x01) = !(0x2E) = 0xD1`.
pub const BROADCAST_TORQUE_ON: [u8; 8] = [
    0xFF,
    0xFF,
    BROADCAST_ID,
    0x04,
    INST_WRITE,
    REG_TORQUE_ENABLE,
    0x01,
    0xD1,
];

/// Feetech servo protocol endianness & tick resolution family.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ServoSeries {
    /// SO-101 arm (`STS3215` / SMS-STS series): little-endian 16-bit registers, `0..=4095`.
    Sts3215,
    /// Amazing Hand (`SCS0009` / SCS series): big-endian 16-bit registers, `0..=1023`.
    Scs0009,
}

impl ServoSeries {
    #[inline]
    pub const fn encode_u16(self, v: u16) -> [u8; 2] {
        match self {
            ServoSeries::Sts3215 => v.to_le_bytes(),
            ServoSeries::Scs0009 => v.to_be_bytes(),
        }
    }

    #[inline]
    pub const fn decode_u16(self, b: [u8; 2]) -> u16 {
        match self {
            ServoSeries::Sts3215 => u16::from_le_bytes(b),
            ServoSeries::Scs0009 => u16::from_be_bytes(b),
        }
    }
}

/// Decodes a Feetech sign-magnitude integer where `sign_bit` holds the sign flag
/// (`sign_bit = 10` for `Present_Load`, `sign_bit = 15` for `Present_Speed`).
#[inline]
pub const fn decode_sign_magnitude(raw: u16, sign_bit: u8) -> i16 {
    let mask = (1u16 << sign_bit) - 1;
    let mag = (raw & mask) as i16;
    if (raw & (1u16 << sign_bit)) != 0 {
        -mag
    } else {
        mag
    }
}

/// Encodes a burst `WritePosEx` instruction targeting registers `41..=47` (7 payload bytes):
/// `[acc, pos_lo, pos_hi, time_lo, time_hi, spd_lo, spd_hi]` (or big-endian on `SCS0009`).
pub fn encode_write_pos_ex(
    series: ServoSeries,
    id: u8,
    acc: u8,
    goal_ticks: u16,
    time_ms: u16,
    speed: u16,
    out: &mut [u8],
) -> Option<usize> {
    let p = series.encode_u16(goal_ticks);
    let t = series.encode_u16(time_ms);
    let s = series.encode_u16(speed);
    let payload = [acc, p[0], p[1], t[0], t[1], s[0], s[1]];
    encode_write(id, REG_ACC, &payload, out)
}

/// Decodes a 15-byte STS3215 RAM snapshot covering registers `56..=70` (`0x38..=0x46`)
/// into `(JointTelemetry, speed_ticks)`.
pub fn decode_sts3215_telemetry(
    id: u8,
    ram_56_70: &[u8],
    pkt_error: u8,
    torque_enabled: bool,
) -> Option<(JointTelemetry, i16)> {
    if ram_56_70.len() < STS3215_TELEMETRY_LEN as usize {
        return None;
    }
    let pos_ticks = u16::from_le_bytes([ram_56_70[0], ram_56_70[1]]);
    let delta = pos_ticks as f32 - 2048.0;
    let rad = delta * (2.0 * std::f32::consts::PI / 4096.0);
    let deg = delta * (360.0 / 4096.0);
    let speed_raw = u16::from_le_bytes([ram_56_70[2], ram_56_70[3]]);
    let speed_ticks = decode_sign_magnitude(speed_raw, 15);
    let load_raw = u16::from_le_bytes([ram_56_70[4], ram_56_70[5]]);
    let load = decode_sign_magnitude(load_raw, 10);
    let voltage_v = ram_56_70[6] as f32 * 0.1;
    let temp_c = ram_56_70[7];
    // Reg 65 (`ram_56_70[9]`) is Servo_Status; OR with status packet header error byte.
    let status = pkt_error | ram_56_70[9];
    let curr_raw = u16::from_le_bytes([ram_56_70[13], ram_56_70[14]]);
    let current_ma = curr_raw as f32 * STS3215_CURRENT_MA_PER_LSB;

    Some((
        JointTelemetry {
            id,
            pos_ticks,
            rad,
            deg,
            load,
            current_ma,
            voltage_v,
            temp_c,
            status,
            torque_enabled,
            min_ticks: SO101_MIN_SAFE_TICKS,
            max_ticks: SO101_MAX_SAFE_TICKS,
            valid: true,
        },
        speed_ticks,
    ))
}

/// Computes exact Feetech checksum: `!(ID + LEN + INST + sum(PARAMS))` modulo 256.
#[inline]
pub const fn feetech_checksum(id: u8, len: u8, inst_or_err: u8, params: &[u8]) -> u8 {
    let mut sum: u8 = id.wrapping_add(len).wrapping_add(inst_or_err);
    let mut i = 0usize;
    while i < params.len() {
        sum = sum.wrapping_add(params[i]);
        i += 1;
    }
    !sum
}

/// Encodes a Feetech instruction packet into a stack slice `out`, returning total byte length.
pub fn encode_packet(id: u8, inst: u8, params: &[u8], out: &mut [u8]) -> Option<usize> {
    if params.len() > 249 {
        return None;
    }
    let total = 6 + params.len();
    if out.len() < total {
        return None;
    }
    let len = (params.len() + 2) as u8;
    out[0] = 0xFF;
    out[1] = 0xFF;
    out[2] = id;
    out[3] = len;
    out[4] = inst;
    out[5..5 + params.len()].copy_from_slice(params);
    out[5 + params.len()] = feetech_checksum(id, len, inst, params);
    Some(total)
}

pub fn encode_ping(id: u8) -> [u8; 6] {
    let mut out = [0u8; 6];
    let _ = encode_packet(id, INST_PING, &[], &mut out);
    out
}

pub fn encode_read(id: u8, start_addr: u8, read_len: u8) -> [u8; 8] {
    let mut out = [0u8; 8];
    let _ = encode_packet(id, INST_READ, &[start_addr, read_len], &mut out);
    out
}

pub fn encode_write(id: u8, start_addr: u8, data: &[u8], out: &mut [u8]) -> Option<usize> {
    if data.len() > 248 || out.len() < 7 + data.len() {
        return None;
    }
    let mut params = [0u8; 249];
    params[0] = start_addr;
    params[1..1 + data.len()].copy_from_slice(data);
    encode_packet(id, INST_WRITE, &params[..1 + data.len()], out)
}

pub fn encode_sync_read(
    start_addr: u8,
    read_len: u8,
    ids: &[u8],
    out: &mut [u8],
) -> Option<usize> {
    if ids.len() > 247 || out.len() < 8 + ids.len() {
        return None;
    }
    let mut params = [0u8; 249];
    params[0] = start_addr;
    params[1] = read_len;
    params[2..2 + ids.len()].copy_from_slice(ids);
    encode_packet(BROADCAST_ID, INST_SYNC_READ, &params[..2 + ids.len()], out)
}

/// Encodes a Feetech `SYNC_WRITE` packet (`ID=0xFE`, `INST=0x83`) targeting multiple servos in one frame.
pub fn encode_sync_write(
    start_addr: u8,
    data_len: u8,
    entries: &[(u8, &[u8])],
    out: &mut [u8],
) -> Option<usize> {
    let dlen = data_len as usize;
    let params_len = 2 + entries.len() * (1 + dlen);
    if params_len > 249 || out.len() < 6 + params_len {
        return None;
    }
    let mut params = [0u8; 249];
    params[0] = start_addr;
    params[1] = data_len;
    let mut pos = 2usize;
    for &(id, payload) in entries {
        if payload.len() != dlen {
            return None;
        }
        params[pos] = id;
        pos += 1;
        params[pos..pos + dlen].copy_from_slice(payload);
        pos += dlen;
    }
    encode_packet(BROADCAST_ID, INST_SYNC_WRITE, &params[..pos], out)
}

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum PacketDecodeError {
    #[error("packet too short ({0} bytes)")]
    TooShort(usize),
    #[error("missing 0xFF 0xFF sync header")]
    MissingSync,
    #[error("invalid packet length byte {0}")]
    InvalidLength(u8),
    #[error("checksum mismatch (expected 0x{expected:02x}, got 0x{got:02x})")]
    BadChecksum { expected: u8, got: u8 },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StatusPacket {
    pub id: u8,
    pub error: u8,
    pub params: Vec<u8>,
}

/// Decodes a Feetech status reply frame (`0xFF 0xFF ID LEN ERR PARAMS... CHKSUM`).
pub fn decode_status_packet(raw: &[u8]) -> Result<(StatusPacket, usize), PacketDecodeError> {
    let mut start = raw
        .windows(2)
        .position(|w| w == [0xFF, 0xFF])
        .ok_or(PacketDecodeError::MissingSync)?;
    // Skip any extra leading 0xFF glitch bytes (0xFF is never a valid servo ID).
    while start + 2 < raw.len() && raw[start + 2] == 0xFF {
        start += 1;
    }
    let slice = &raw[start..];
    if slice.len() < 6 {
        return Err(PacketDecodeError::TooShort(slice.len()));
    }
    let id = slice[2];
    let len = slice[3];
    if len < 2 {
        return Err(PacketDecodeError::InvalidLength(len));
    }
    let total = 4 + len as usize;
    if slice.len() < total {
        return Err(PacketDecodeError::TooShort(slice.len()));
    }
    let err = slice[4];
    let params = &slice[5..total - 1];
    let got_ck = slice[total - 1];
    let exp_ck = feetech_checksum(id, len, err, params);
    if got_ck != exp_ck {
        return Err(PacketDecodeError::BadChecksum {
            expected: exp_ck,
            got: got_ck,
        });
    }
    Ok((
        StatusPacket {
            id,
            error: err,
            params: params.to_vec(),
        },
        start + total,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pre_encoded_estop_broadcast_checksum_is_exact() {
        let mut buf = [0u8; 8];
        let n = encode_write(BROADCAST_ID, REG_TORQUE_ENABLE, &[0x00], &mut buf).unwrap();
        assert_eq!(n, 8);
        assert_eq!(buf, ESTOP_BROADCAST_TORQUE_OFF);
        assert_eq!(
            feetech_checksum(BROADCAST_ID, 4, INST_WRITE, &[REG_TORQUE_ENABLE, 0x00]),
            0xD2
        );

        let mut buf_on = [0u8; 8];
        let n_on = encode_write(BROADCAST_ID, REG_TORQUE_ENABLE, &[0x01], &mut buf_on).unwrap();
        assert_eq!(n_on, 8);
        assert_eq!(buf_on, BROADCAST_TORQUE_ON);
    }

    #[test]
    fn sign_magnitude_write_pos_ex_and_sts3215_telemetry_block_decode() {
        // Load sign-mag bit 10 (0x0400 = negative)
        assert_eq!(decode_sign_magnitude(0, 10), 0);
        assert_eq!(decode_sign_magnitude(0x0400, 10), 0);
        assert_eq!(decode_sign_magnitude(345, 10), 345);
        assert_eq!(decode_sign_magnitude(0x0400 | 345, 10), -345);
        assert_eq!(decode_sign_magnitude(0x0400 | 1000, 10), -1000);

        // Speed sign-mag bit 15 (0x8000 = negative)
        assert_eq!(decode_sign_magnitude(220, 15), 220);
        assert_eq!(decode_sign_magnitude(0x8000 | 220, 15), -220);

        // Burst WritePosEx (41..=47): [acc, pos_lo, pos_hi, time_lo, time_hi, spd_lo, spd_hi]
        let mut out = [0u8; 16];
        let n = encode_write_pos_ex(ServoSeries::Sts3215, 2, 15, 2040, 0, 220, &mut out).unwrap();
        assert_eq!(n, 14);
        assert_eq!(&out[0..5], &[0xFF, 0xFF, 2, 10, INST_WRITE]);
        assert_eq!(out[5], REG_ACC);
        assert_eq!(out[6], 15);
        assert_eq!(&out[7..9], &2040u16.to_le_bytes());
        assert_eq!(&out[9..11], &0u16.to_le_bytes());
        assert_eq!(&out[11..13], &220u16.to_le_bytes());
        assert_eq!(out[13], feetech_checksum(2, 10, INST_WRITE, &out[5..13]));

        // Full 15-byte RAM 56..=70 telemetry parse (12.2 V, -345 load, 910 mA, status=0x20)
        let mut ram = [0u8; 15];
        ram[0..2].copy_from_slice(&2048u16.to_le_bytes()); // pos = 2048 (0 rad, 0 deg)
        ram[2..4].copy_from_slice(&(0x8000u16 | 120).to_le_bytes()); // speed = -120
        ram[4..6].copy_from_slice(&(0x0400u16 | 345).to_le_bytes()); // load = -345
        ram[6] = 122; // 12.2 V
        ram[7] = 38; // 38 C
        ram[8] = 0; // async flag
        ram[9] = 0x20; // overload status bit
        ram[10] = 1; // moving
        ram[13..15].copy_from_slice(&140u16.to_le_bytes()); // 140 * 6.5 = 910.0 mA

        let (jt, spd) = decode_sts3215_telemetry(3, &ram, 0, true).unwrap();
        assert_eq!(jt.id, 3);
        assert_eq!(jt.pos_ticks, 2048);
        assert!(jt.rad.abs() < 1e-6);
        assert!(jt.deg.abs() < 1e-6);
        assert_eq!(spd, -120);
        assert_eq!(jt.load, -345);
        assert!((jt.voltage_v - 12.2).abs() < 1e-4);
        assert_eq!(jt.temp_c, 38);
        assert_eq!(jt.status, 0x20);
        assert!((jt.current_ma - 910.0).abs() < 1e-3);
        assert!(jt.torque_enabled);
        assert!(jt.valid);
        assert_eq!(jt.min_ticks, SO101_MIN_SAFE_TICKS);
        assert_eq!(jt.max_ticks, SO101_MAX_SAFE_TICKS);

        // Status packet resync across extra leading 0xFF glitch byte
        let glitch_raw = [
            0x00,
            0xFF,
            0xFF,
            0xFF,
            0x02,
            0x03,
            0x00,
            0x01,
            feetech_checksum(0x02, 0x03, 0x00, &[0x01]),
        ];
        let (pkt, consumed) = decode_status_packet(&glitch_raw).unwrap();
        assert_eq!(consumed, glitch_raw.len());
        assert_eq!(pkt.id, 2);
        assert_eq!(pkt.params, vec![0x01]);
    }

    #[test]
    fn sts3215_and_scs0009_endianness_and_sync_write_checksums() {
        assert_eq!(ServoSeries::Sts3215.encode_u16(0x0800), [0x00, 0x08]);
        assert_eq!(ServoSeries::Scs0009.encode_u16(0x0200), [0x02, 0x00]);

        let ping1 = encode_ping(1);
        assert_eq!(ping1, [0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB]);

        let read1 = encode_read(1, REG_PRESENT_POSITION_L, 8);
        // sum = 1 + 4 + 2 + 0x38 + 8 = 0x47 -> !0x47 = 0xB8
        assert_eq!(read1, [0xFF, 0xFF, 0x01, 0x04, 0x02, 0x38, 0x08, 0xB8]);

        let p1 = [0x00, 0x08, 0x00, 0x00, 0xE8, 0x03]; // pos=2048, time=0, speed=1000 LE
        let p2 = [0x20, 0x09, 0x00, 0x00, 0xE8, 0x03];
        let mut sw = [0u8; 64];
        let n = encode_sync_write(REG_GOAL_POSITION_L, 6, &[(1, &p1), (2, &p2)], &mut sw).unwrap();
        assert_eq!(n, 6 + 2 + 2 * 7);
        assert_eq!(sw[2], BROADCAST_ID);
        assert_eq!(sw[4], INST_SYNC_WRITE);
        let expected_ck = feetech_checksum(sw[2], sw[3], sw[4], &sw[5..n - 1]);
        assert_eq!(sw[n - 1], expected_ck);

        // Status reply decode roundtrip (with leading noise byte)
        let status_raw = [
            0x00, 0xFF, 0xFF, 0x01, 0x04, 0x00, 0x00, 0x08,
            feetech_checksum(0x01, 0x04, 0x00, &[0x00, 0x08]),
        ];
        let (pkt, consumed) = decode_status_packet(&status_raw).unwrap();
        assert_eq!(consumed, status_raw.len());
        assert_eq!(pkt.id, 1);
        assert_eq!(pkt.error, 0);
        assert_eq!(ServoSeries::Sts3215.decode_u16([pkt.params[0], pkt.params[1]]), 2048);
    }
}
