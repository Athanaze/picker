//! Exact Feetech half-duplex binary protocol (`0xFF 0xFF ID LEN INST PARAMS CHKSUM`, 1 Mbps)
//! for both `STS3215` (little-endian) and `SCS0009` (big-endian) servos.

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

pub const REG_TORQUE_ENABLE: u8 = 0x28;
pub const REG_GOAL_POSITION_L: u8 = 0x2A;
pub const REG_GOAL_TIME_L: u8 = 0x2C;
pub const REG_GOAL_SPEED_L: u8 = 0x2E;
pub const REG_PRESENT_POSITION_L: u8 = 0x38;
pub const REG_PRESENT_SPEED_L: u8 = 0x3A;
pub const REG_PRESENT_LOAD_L: u8 = 0x3C;
pub const REG_PRESENT_VOLTAGE: u8 = 0x3E;
pub const REG_PRESENT_TEMP: u8 = 0x3F;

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
    let start = raw
        .windows(2)
        .position(|w| w == [0xFF, 0xFF])
        .ok_or(PacketDecodeError::MissingSync)?;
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
