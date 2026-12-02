/**
 * @file usb_cdc.h
 * @brief Tier 4 — Lightweight bare-metal STM32G431 USB 2.0 Full-Speed CDC-ACM
 *        device stack (crystal-less HSI48 + CRS, 16-bit packed PMA @ 0x40006000).
 */
#ifndef PICKER_USB_CDC_H
#define PICKER_USB_CDC_H

#include <stdint.h>
#include <stdbool.h>

/* USB identity (ST VCP VID:PID + fsr_hand product string "FSR Hand Sensor") */
#define USB_CDC_VID             0x0483U
#define USB_CDC_PID             0x5740U
#define USB_CDC_EP0_MPS         64U
#define USB_CDC_DATA_MPS        64U
#define USB_CDC_INT_MPS         8U
#define USB_CDC_CONFIG_DESC_LEN 67U

typedef struct {
    uint32_t dwDTERate;
    uint8_t  bCharFormat;
    uint8_t  bParityType;
    uint8_t  bDataBits;
} usb_cdc_line_coding_t;

/* Initialize USB 2.0 FS peripheral, PMA BTABLE, NVIC USB_LP_IRQn, and D+ pull-up. */
void usb_cdc_init(void);

/* Disconnect D+ pull-up cleanly before DFU jump. */
void usb_cdc_disconnect(void);

/* Connection / host DTR state. */
bool usb_cdc_is_configured(void);
bool usb_cdc_dtr_active(void);
bool usb_cdc_consume_dtr_rising(void);
bool usb_cdc_dfu_baud_requested(void);

/* Non-blocking ring-buffered TX/RX over CDC Bulk EP1 IN/OUT. */
uint16_t usb_cdc_write(const uint8_t *data, uint16_t len);
uint16_t usb_cdc_tx_free(void);
bool     usb_cdc_tx_idle(void);
uint16_t usb_cdc_read(uint8_t *out, uint16_t max_len);
uint32_t usb_cdc_tx_dropped(void);

/* Read-only descriptor & line-coding inspection (used by host unit tests). */
const uint8_t *usb_cdc_get_device_desc(uint16_t *len_out);
const uint8_t *usb_cdc_get_config_desc(uint16_t *len_out);
void           usb_cdc_get_line_coding(usb_cdc_line_coding_t *out);

#endif /* PICKER_USB_CDC_H */
