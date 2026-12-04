//! Exact CRC-16/CCITT-FALSE (poly `0x1021`, init `0xFFFF`, no reflect, no xorout).
//!
//! Matches `protocol_crc16()` in `hardware/fsr_usb_stm32g431/firmware/src/protocol.c`
//! and `binascii.crc_hqx(data, 0xFFFF)` in `hardware/host/fsr_hand/protocol.py`.

const fn build_crc16_table() -> [u16; 256] {
    let mut table = [0u16; 256];
    let mut i = 0usize;
    while i < 256 {
        let mut crc = (i as u16) << 8;
        let mut b = 0;
        while b < 8 {
            if (crc & 0x8000) != 0 {
                crc = (crc << 1) ^ 0x1021;
            } else {
                crc <<= 1;
            }
            b += 1;
        }
        table[i] = crc;
        i += 1;
    }
    table
}

static CRC16_TABLE: [u16; 256] = build_crc16_table();

/// Computes CRC-16/CCITT-FALSE over `data` using a compile-time lookup table.
#[inline]
pub fn crc16_ccitt_false(data: &[u8]) -> u16 {
    let mut crc = 0xFFFFu16;
    for &byte in data {
        let idx = ((crc >> 8) as u8 ^ byte) as usize;
        crc = (crc << 8) ^ CRC16_TABLE[idx];
    }
    crc
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Bit-by-bit reference copied directly from `firmware/src/protocol.c`.
    fn crc16_bit_by_bit(data: &[u8]) -> u16 {
        let mut crc = 0xFFFFu16;
        for &byte in data {
            crc ^= (byte as u16) << 8;
            for _ in 0..8 {
                if (crc & 0x8000) != 0 {
                    crc = (crc << 1) ^ 0x1021;
                } else {
                    crc <<= 1;
                }
            }
        }
        crc
    }

    #[test]
    fn matches_standard_vector_and_firmware_reference() {
        assert_eq!(crc16_ccitt_false(b"123456789"), 0x29B1);
        assert_eq!(crc16_bit_by_bit(b"123456789"), 0x29B1);

        let sample: Vec<u8> = (0u8..=255).collect();
        assert_eq!(crc16_ccitt_false(&sample), crc16_bit_by_bit(&sample));
    }
}
