/*
 * See fsr_crc.h. Nibble table (32 bytes of flash instead of 512).
 *
 * SPDX-License-Identifier: MIT
 */
#include "fsr_crc.h"

static const uint16_t nib[16] = {
    0x0000, 0x1021, 0x2042, 0x3063, 0x4084, 0x50A5, 0x60C6, 0x70E7,
    0x8108, 0x9129, 0xA14A, 0xB16B, 0xC18C, 0xD1AD, 0xE1CE, 0xF1EF,
};

uint16_t fsr_crc16(const uint8_t *p, size_t n) {
    uint16_t c = 0xFFFFu;
    while (n--) {
        uint8_t b = *p++;
        c = (uint16_t) ((c << 4) ^ nib[((c >> 12) ^ (b >> 4)) & 0x0Fu]);
        c = (uint16_t) ((c << 4) ^ nib[((c >> 12) ^ b) & 0x0Fu]);
    }
    return c;
}
