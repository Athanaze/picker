/*
 * TinyUSB configuration: one CDC-ACM interface on the CH32X035 USBFS device controller.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_TUSB_CONFIG_H
#define FSR_TUSB_CONFIG_H

#ifndef CFG_TUSB_MCU
#error CFG_TUSB_MCU must be defined (OPT_MCU_CH32X035)
#endif

#define CFG_TUSB_OS OPT_OS_NONE
#define CFG_TUSB_DEBUG 0
#define CFG_TUD_ENABLED 1
#define CFG_TUD_MAX_SPEED OPT_MODE_FULL_SPEED
#define CFG_TUSB_MEM_SECTION
#define CFG_TUSB_MEM_ALIGN __attribute__((aligned(4)))

// A failed TU_ASSERT executes `ebreak` on RISC-V by default, i.e. a breakpoint exception that (with
// no debugger attached) would end in the fault handler and reset the board. TU_ASSERT failures are
// recoverable (the call returns an error), so count them instead (INFO usb_asserts=).
void fsr_tusb_breakpoint(void);
#define CFG_TUSB_DEBUG_BREAKPOINT fsr_tusb_breakpoint

#define CFG_TUD_ENDPOINT0_SIZE 64

#define CFG_TUD_CDC 1
#define CFG_TUD_MSC 0
#define CFG_TUD_HID 0
#define CFG_TUD_MIDI 0
#define CFG_TUD_VENDOR 0

// RX: commands are short ASCII lines.
#define CFG_TUD_CDC_RX_BUFSIZE 256
// TX: a few hundred ms of CSV at 200 Hz; when it is full the firmware drops (and counts) frames.
#define CFG_TUD_CDC_TX_BUFSIZE 2048
#define CFG_TUD_CDC_EP_BUFSIZE 64
// The protocol engine only writes while DTR is set and empties the FIFO itself on every DTR
// change (fsr_proto_line_state), as the RP2040 firmware does with TinyUSB 0.18.
#define CFG_TUD_CDC_TX_OVERWRITABLE_IF_NOT_CONNECTED 0

#endif
