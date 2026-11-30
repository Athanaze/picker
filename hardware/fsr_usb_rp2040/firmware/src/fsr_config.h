/*
 * Compile-time configuration of the FSR USB firmware.
 * Everything here can be overridden from CMake (-DFSR_xxx=...).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_CONFIG_H
#define FSR_CONFIG_H

#ifndef FSR_FW_VERSION
#define FSR_FW_VERSION "0.0.0-dev"
#endif
#ifndef FSR_USB_BCD_DEVICE
#define FSR_USB_BCD_DEVICE 0x0000
#endif

#define FSR_BOARD_NAME "FSR-USB-RP2040"

// --- USB identity ---------------------------------------------------------
// 0x2E8A:0x000A is the Raspberry Pi VID/PID used by every Pico-SDK CDC device
// (pico_stdio_usb).  The product string tells this board apart; apply for
// your own PID at https://github.com/raspberrypi/usb-pid if you ship many.
#ifndef FSR_USB_VID
#define FSR_USB_VID 0x2E8A
#endif
#ifndef FSR_USB_PID
#define FSR_USB_PID 0x000A
#endif
#ifndef FSR_USB_MANUFACTURER
#define FSR_USB_MANUFACTURER "fsr_usb_rp2040"
#endif
#ifndef FSR_USB_PRODUCT
#define FSR_USB_PRODUCT "FSR Hand Sensor"
#endif

// --- Pins ---------------------------------------------------------------------
#define FSR_NUM_CH 4
#define FSR_ADC_FIRST_GPIO 26 // F1..F4 = GPIO26..29 = ADC0..3
#ifndef FSR_LED_PIN
#define FSR_LED_PIN 25
#endif

// --- Sampling -----------------------------------------------------------------
#ifndef FSR_DEFAULT_RATE_HZ
#define FSR_DEFAULT_RATE_HZ 200
#endif
#ifndef FSR_DEFAULT_OVERSAMPLE
#define FSR_DEFAULT_OVERSAMPLE 16 // power of two, 1..256
#endif
#define FSR_RATE_MIN_HZ 1
#define FSR_RATE_MAX_HZ 2000
#define FSR_OS_MAX_LOG2 8 // 256x
// Output unit: oversampled sum normalised to 16 samples => 0 .. 16*4095 = 65520
// (65520 == the pin is at ADC_AVDD == the FSR supply: ratiometric).
#define FSR_FULL_SCALE 65520u

// --- Binary protocol ----------------------------------------------------------
#define FSR_SYNC0 0xA5
#define FSR_SYNC1 0x5A
#define FSR_FRAME_SAMPLE 0x01
#define FSR_FRAME_TEXT 0x02
#define FSR_SAMPLE_PAYLOAD_LEN 18 // u32 seq, u32 t_us, 4 x u16 value, u16 flags

// sample flags (binary mode only)
#define FSR_FLAG_ERROR_LATCHED 0x0001 // an error happened since boot/CLEAR (LED solid)
#define FSR_FLAG_ADC_ERR 0x0002       // ADC reported a conversion error in this frame
#define FSR_FLAG_RESTART 0x0004       // first frame after start / rate or oversampling change

#endif
