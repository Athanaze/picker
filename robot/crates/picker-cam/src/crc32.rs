//! Pure-Rust IEEE 802.3 CRC-32 (zero C dependencies).
//!
//! Matches Python `zlib.crc32(data) & 0xFFFFFFFF`, ESP-IDF `esp_crc32_le(0, data, len)`,
//! and the bit-by-bit `crc32_ieee` implementation in `ov7670_serial.ino`.

/// Reflected IEEE 802.3 CRC-32 polynomial (`0xEDB8_8320`).
const POLY: u32 = 0xEDB8_8320;

const fn make_table() -> [u32; 256] {
    let mut table = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        let mut crc = i as u32;
        let mut bit = 0usize;
        while bit < 8 {
            if (crc & 1) != 0 {
                crc = (crc >> 1) ^ POLY;
            } else {
                crc >>= 1;
            }
            bit += 1;
        }
        table[i] = crc;
        i += 1;
    }
    table
}

static CRC32_TABLE: [u32; 256] = make_table();

/// Computes the standard IEEE 802.3 CRC-32 of `data` (identical to `zlib.crc32(data)`).
#[inline]
pub fn crc32_ieee(data: &[u8]) -> u32 {
    crc32_ieee_update(0, data)
}

/// Continues an IEEE 802.3 CRC-32 computation from a previous CRC value `prev_crc`.
#[inline]
pub fn crc32_ieee_update(prev_crc: u32, data: &[u8]) -> u32 {
    let mut crc = !prev_crc;
    for &b in data {
        let idx = ((crc ^ u32::from(b)) & 0xFF) as usize;
        crc = (crc >> 8) ^ CRC32_TABLE[idx];
    }
    !crc
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn crc32_matches_ieee_standard_vectors() {
        assert_eq!(crc32_ieee(b""), 0x0000_0000);
        assert_eq!(crc32_ieee(b"123456789"), 0xCBF4_3926);
        assert_eq!(crc32_ieee(b"CAM1"), 0xCDB4_FE4A);
        assert_eq!(crc32_ieee(b"OV76"), 0xD5BF_F0D8);

        // Incremental update must match one-shot computation.
        let part1 = crc32_ieee(b"1234");
        let combined = crc32_ieee_update(part1, b"56789");
        assert_eq!(combined, 0xCBF4_3926);
    }

    #[test]
    fn crc32_matches_bit_by_bit_firmware_reference() {
        fn firmware_ref(data: &[u8]) -> u32 {
            let mut crc = 0xFFFF_FFFFu32;
            for &b in data {
                crc ^= u32::from(b);
                for _ in 0..8 {
                    let mask = 0u32.wrapping_sub(crc & 1);
                    crc = (crc >> 1) ^ (0xEDB8_8320 & mask);
                }
            }
            !crc
        }

        let sample: Vec<u8> = (0u8..=255).collect();
        assert_eq!(crc32_ieee(&sample), firmware_ref(&sample));
    }
}
