/*
 * Board description of FSR-USB-CH32X035 (WCH CH32X035F7P6, TSSOP-20) for the portable core.
 * Plain macros only (no chip headers): the host/pty build includes this file too, so that it
 * presents exactly the same identity and sampling limits as the real board.
 *
 * Pins (hardware/docs/ch32x035_evaluation.md section 4.1):
 *   F1..F4 = PA0/A0 (pin 6), PA1/A1 (pin 7), PA4/A4 (pin 10), PA5/A5 (pin 11)
 *   LED    = PB12 (pin 1), active high
 *   USB    = PC16/UDM (pin 17), PC17/UDP (pin 18; also the BOOT-button sense pin of the ROM)
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_BOARD_H
#define FSR_BOARD_H

#define FSR_BOARD_NAME "ch32x035f7p6"

// --- USB identity ----------------------------------------------------------------------------
// 1a86:fe0c is WCH's own CDC example ID (EVT "SimulateCDC"), used here as a private-use ID; the
// host matches the product string "FSR Hand Sensor" as well (see PROTOCOL.md).
#ifndef FSR_USB_VID
#define FSR_USB_VID 0x1A86
#endif
#ifndef FSR_USB_PID
#define FSR_USB_PID 0xFE0C
#endif
#ifndef FSR_USB_MANUFACTURER
#define FSR_USB_MANUFACTURER "picker"
#endif

// --- clock: HCLK = HSI = 48 MHz, no crystal -----------------------------------------------------
#define FSR_TICK_HZ 48000000u // SysTick (64-bit, HCLK) and the ADC trigger timer (TIM2)
#define FSR_CLOCK_DESC "HSI 48 MHz internal RC, no crystal, about +-1.7 % (t_us scale uncalibrated)"
#define FSR_CLOCK_TOLERANCE_PPM 17000u // DS V2.3 Table 3-9: -1.7/+1.6 % over 0..70 C

// --- ADC model (RM V2.0 ch. 10, DS Table 3-23) --------------------------------------------------
// ADCCLK = HCLK/8 = 6 MHz (valid at any VDD), 11-cycle sampling, tCONV = 11 + 13 = 24 ADCCLK =
// 4 us = 192 HCLK ticks, i.e. at most 250 kS/s; the plan keeps total conversions <= 200 kS/s and
// leaves 25 % idle time between scans.
#define FSR_ADC_CONV_TICKS 192u
#define FSR_ADC_MAX_RATE 200000u
#define FSR_ADC_MAX_GROUP 4u       // 4 fingers x 4 = 16 = regular sequence length
#define FSR_DMA_BLOCK_SAMPLES 256u // per DMA half-buffer (2 x 256 x 2 B = 1 KiB of RAM)
#define FSR_ADC_DESC "12-bit SAR, ADC clock 6 MHz, 24 clocks per conversion (11 sampling), timer-paced scans"
#define FSR_ADC_REF_NAME "VDD"

#define FSR_PINS_DESC "F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12"

// --- bootloader ----------------------------------------------------------------------------------
#define FSR_BOOT_HELP "reboot into the WCH USB ISP bootloader (then: fsr-hand flash)"
#define FSR_BOOT_REPLY "entering USB ISP bootloader (USB 4348:55e0 or 1a86:55e0, idles out after a few s): run fsr-hand flash"

#endif
