/*
 * TinyUSB configuration: one CDC-ACM interface (+ the Raspberry Pi "reset"
 * vendor interface, which is a custom class driver and needs no CFG_ here).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_TUSB_CONFIG_H
#define FSR_TUSB_CONFIG_H

#ifdef __cplusplus
extern "C" {
#endif

#define CFG_TUSB_RHPORT0_MODE (OPT_MODE_DEVICE)
#define CFG_TUD_ENABLED 1

#ifndef CFG_TUSB_OS
#define CFG_TUSB_OS OPT_OS_PICO
#endif

#define CFG_TUD_ENDPOINT0_SIZE 64

#define CFG_TUD_CDC 1
#define CFG_TUD_MSC 0
#define CFG_TUD_HID 0
#define CFG_TUD_MIDI 0
#define CFG_TUD_VENDOR 0

// RX: commands are short ASCII lines.
#define CFG_TUD_CDC_RX_BUFSIZE 256
// TX: a few hundred ms of CSV at 200 Hz; when it is full we drop (and count) frames.
#define CFG_TUD_CDC_TX_BUFSIZE 2048
#define CFG_TUD_CDC_EP_BUFSIZE 64

#ifdef __cplusplus
}
#endif

#endif
