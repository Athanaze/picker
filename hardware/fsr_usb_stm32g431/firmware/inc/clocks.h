/**
 * @file clocks.h
 * @brief STM32G431CBT6 170 MHz Range-1 Boost PLL, crystal-less HSI48 + CRS USB
 *        SOF trim, TIM2 1 MHz unified microsecond clock, and LED/DFU helpers.
 */
#ifndef PICKER_CLOCKS_H
#define PICKER_CLOCKS_H

#include <stdint.h>
#include <stdbool.h>

/* Configure HSI16 -> PLL 170 MHz (Range 1 Boost, 4WS), HSI48 + CRS, TIM2 1 MHz, LEDs. */
void clocks_init(void);

/* 32-bit monotonic microsecond timestamp from TIM2 (wraps every ~71.6 min). */
uint32_t time_us(void);

/* Busy-wait delays using TIM2 1 MHz counter. */
void delay_us(uint32_t us);
void delay_ms(uint32_t ms);

/* Board status (D2 Green, PB13) and fault (D3 Red, PB12) LEDs (active-HIGH). */
void led_stat_set(bool on);
void led_fault_set(bool on);
void led_stat_toggle(void);
void led_fault_toggle(void);

/* Returns true if CRS has locked HSI48 onto USB SOF pulses. */
bool clocks_crs_locked(void);

/* Trigger clean software reset into ST ROM USB-DFU (0483:df11). */
void system_reboot_dfu(void);

/* Format 96-bit STM32 unique device ID as 24 uppercase hex characters + NUL. */
void system_get_uid_hex(char out[25]);

#endif /* PICKER_CLOCKS_H */
