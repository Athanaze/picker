/*
 * Protocol-level configuration of the FSR Hand Sensor firmware, shared by every port
 * (CH32X035 board and the host/pty build used for tests). Board specifics (name, pins,
 * USB identity, clock description) come from the port's fsr_board.h.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_CONFIG_H
#define FSR_CONFIG_H

#include "fsr_board.h" // provided by the port (src/port_*/fsr_board.h)

#ifndef FSR_FW_VERSION
#define FSR_FW_VERSION "0.0.0-dev"
#endif

#ifndef FSR_USB_PRODUCT
#define FSR_USB_PRODUCT "FSR Hand Sensor"
#endif

// --- Channels and sampling ---------------------------------------------------------------
#define FSR_NUM_CH 4
#ifndef FSR_DEFAULT_RATE_HZ
#define FSR_DEFAULT_RATE_HZ 200
#endif
#ifndef FSR_DEFAULT_OVERSAMPLE
#define FSR_DEFAULT_OVERSAMPLE 16 // power of two, 1..256
#endif
#define FSR_RATE_MIN_HZ 1
#define FSR_RATE_MAX_HZ 2000
#define FSR_OS_MAX_LOG2 8 // 256x
// Output unit: oversampled sum normalised to 16 samples => 0 .. 16*4095 = 65520.
// 65520 == the pin is at the ADC reference, which is also the FSR supply: ratiometric.
#define FSR_FULL_SCALE 65520u

// --- Binary protocol ---------------------------------------------------------------------
#define FSR_SYNC0 0xA5
#define FSR_SYNC1 0x5A
#define FSR_FRAME_SAMPLE 0x01
#define FSR_FRAME_TEXT 0x02
#define FSR_SAMPLE_PAYLOAD_LEN 18 // u32 seq, u32 t_us, 4 x u16 value, u16 flags

// sample flags (binary mode only)
#define FSR_FLAG_ERROR_LATCHED 0x0001 // an error happened since boot/CLEAR (LED solid)
#define FSR_FLAG_ADC_ERR 0x0002       // the ADC/DMA path reported an error in this frame
#define FSR_FLAG_RESTART 0x0004       // first frame after start / rate or oversampling change

// --- Error latch bits (INFO/STATS "error=", LED solid) ------------------------------------
#define FSR_ERR_RING (1u << 0)     // main loop too slow to take frames from the sampler interrupt
#define FSR_ERR_OVERRUN (1u << 1)  // sampler interrupt serviced a whole block late
#define FSR_ERR_FIFO (1u << 2)     // ADC FIFO overflow (RP2040 only)
#define FSR_ERR_ADC (1u << 3)      // ADC/DMA error flag
#define FSR_ERR_WATCHDOG (1u << 4) // the last reset was a watchdog timeout (firmware hang)
#define FSR_ERR_FAULT (1u << 5)    // the last reset followed a CPU fault (see INFO last_fault)

// --- Buffers -------------------------------------------------------------------------------
#ifndef FSR_REPLY_BUF_SIZE
#define FSR_REPLY_BUF_SIZE 3072u // replies queued ahead of sample data (PROTOCOL.md: "3 kB")
#endif
#ifndef FSR_RING_LEN
#define FSR_RING_LEN 64u // frames between the sampler ISR and the main loop (power of two)
#endif

// --- Session start ---------------------------------------------------------------------------
// Pause between the port being opened (DTR rising) and the first byte sent (the banner). pyserial
// raises DTR and only then flushes the input buffer; a banner sent within that window is lost.
#ifndef FSR_GREETING_DELAY_MS
#define FSR_GREETING_DELAY_MS 50u
#endif

#endif
