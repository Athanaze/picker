/*
 * CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no final xor)
 * == Python binascii.crc_hqx(data, 0xFFFF). Check value for "123456789": 0x29B1.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_CRC_H
#define FSR_CRC_H

#include <stddef.h>
#include <stdint.h>

uint16_t fsr_crc16(const uint8_t *p, size_t n);

#endif
