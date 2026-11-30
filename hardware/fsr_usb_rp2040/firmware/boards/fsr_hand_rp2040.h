/*
 * Board definition for the FSR-USB-RP2040 board (4 x FSR -> USB CDC).
 *
 * Hardware (see ../../hardware/): Raspberry Pi "minimal RP2040" core
 *   - RP2040, 12 MHz ABM8-272-T3 crystal (15 pF + 1 k series), W25Q128JVSIQ 16 MB QSPI flash
 *   - BOOT button on QSPI_SS (via 1 k), RESET button on RUN
 *   - FSR channel n (F1..F4) on GPIO26+n = ADC0..3, 22 k pull-down + 100 nF to GND
 *   - status LED on GPIO25 (active high, like a Pico)
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef _BOARDS_FSR_HAND_RP2040_H
#define _BOARDS_FSR_HAND_RP2040_H

// For board detection
#define FSR_HAND_RP2040

pico_board_cmake_set(PICO_PLATFORM, rp2040)

// --- LED ---
#ifndef PICO_DEFAULT_LED_PIN
#define PICO_DEFAULT_LED_PIN 25
#endif

// No UART/I2C/SPI defaults: those pins are not brought out on this board.

// --- FLASH ---  W25Q128JV is command compatible with the W25Q080 boot stage 2
#define PICO_BOOT_STAGE2_CHOOSE_W25Q080 1

#ifndef PICO_FLASH_SPI_CLKDIV
#define PICO_FLASH_SPI_CLKDIV 2
#endif

pico_board_cmake_set_default(PICO_FLASH_SIZE_BYTES, (16 * 1024 * 1024))
#ifndef PICO_FLASH_SIZE_BYTES
#define PICO_FLASH_SIZE_BYTES (16 * 1024 * 1024)
#endif

// --- CRYSTAL ---  generous start-up wait (costs ~1 ms at boot, protects against slow-starting crystals)
#ifndef PICO_XOSC_STARTUP_DELAY_MULTIPLIER
#define PICO_XOSC_STARTUP_DELAY_MULTIPLIER 64
#endif

// All RP2040 sold today are B2; keep B0/B1 support off (smaller code).
#ifndef PICO_RP2040_B0_SUPPORTED
#define PICO_RP2040_B0_SUPPORTED 0
#endif

#endif
