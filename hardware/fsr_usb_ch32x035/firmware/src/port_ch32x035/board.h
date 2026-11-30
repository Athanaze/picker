/*
 * CH32X035F7P6 board support used by the other port files.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_CH32_BOARD_H
#define FSR_CH32_BOARD_H

#include <stdbool.h>
#include <stdint.h>

// Pins (see fsr_board.h): FSR F1..F4 on ADC channels 0, 1, 4, 5.
#define BOARD_ADC_CH_F1 0u // PA0
#define BOARD_ADC_CH_F2 1u // PA1
#define BOARD_ADC_CH_F3 4u // PA4
#define BOARD_ADC_CH_F4 5u // PA5
#define BOARD_LED_PIN 12u  // PB12, active high

#ifndef FSR_WATCHDOG_MS
#define FSR_WATCHDOG_MS 2000u // 0 disables the (software-started) independent watchdog
#endif

void board_init(void);           // clocks, GPIO, SysTick, reset cause; interrupts stay off
void board_usb_init(void);       // USB pins + PHY (3.3 V mode, 1.5 kOhm D+ pull-up)
void board_watchdog_start(void); // FSR_WATCHDOG_MS
const char *board_serial(void);  // 24 upper-case hex digits of the 96-bit unique ID
uint64_t board_ticks(void);      // SysTick, 64 bit, 48 MHz
void board_delay_us(uint32_t us);

static inline void board_irq_enable(void) {
    __asm__ volatile("csrsi mstatus, 8" ::: "memory");
}

#endif
