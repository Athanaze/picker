/*
 * USB descriptors: one CDC-ACM function ("FSR Hand Sensor").
 *
 * VID:PID 1a86:fe0c (WCH's CDC example ID, used as a private-use ID; see fsr_board.h),
 * manufacturer "picker", product "FSR Hand Sensor", serial = the chip's 96-bit unique ID as
 * 24 upper-case hex digits (ESIG UNIID1..3, RM V2.0 ch. 19).
 *
 * Endpoints 1..2 only: EP4 of the CH32X035 USBFS has no DMA register of its own (it shares
 * EP0's buffer), so it is avoided (hardware/docs/ch32x035_evaluation.md 7.1).
 *
 * SPDX-License-Identifier: MIT
 */
#include <string.h>

#include "tusb.h"

#include "board.h"
#include "fsr_config.h"

#ifndef FSR_USB_BCD_DEVICE
#define FSR_USB_BCD_DEVICE 0x0200
#endif

#define ITF_NUM_CDC 0 // uses 2 interfaces (control + data)
#define ITF_NUM_TOTAL 2

#define EP_CDC_NOTIF 0x81
#define EP_CDC_OUT 0x02
#define EP_CDC_IN 0x82

enum { STR_LANGID = 0, STR_MANUFACTURER, STR_PRODUCT, STR_SERIAL, STR_CDC, STR_COUNT };

static const tusb_desc_device_t desc_device = {
    .bLength = sizeof(tusb_desc_device_t),
    .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200,
    // IAD is used for the CDC function
    .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON,
    .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    .idVendor = FSR_USB_VID,
    .idProduct = FSR_USB_PID,
    .bcdDevice = FSR_USB_BCD_DEVICE,
    .iManufacturer = STR_MANUFACTURER,
    .iProduct = STR_PRODUCT,
    .iSerialNumber = STR_SERIAL,
    .bNumConfigurations = 1,
};

#define CONFIG_TOTAL_LEN (TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN)

static const uint8_t desc_configuration[CONFIG_TOTAL_LEN] = {
    // config number, interface count, string index, total length, attribute, power in mA
    TUD_CONFIG_DESCRIPTOR(1, ITF_NUM_TOTAL, 0, CONFIG_TOTAL_LEN, 0, 100),
    // interface number, string index, notification EP & size, data EPs & size
    TUD_CDC_DESCRIPTOR(ITF_NUM_CDC, STR_CDC, EP_CDC_NOTIF, 8, EP_CDC_OUT, EP_CDC_IN, 64),
};

static const char *const desc_strings[STR_COUNT] = {
    [STR_LANGID] = NULL,
    [STR_MANUFACTURER] = FSR_USB_MANUFACTURER,
    [STR_PRODUCT] = FSR_USB_PRODUCT,
    [STR_SERIAL] = NULL, // board_serial()
    [STR_CDC] = FSR_USB_PRODUCT " CDC",
};

const uint8_t *tud_descriptor_device_cb(void) {
    return (const uint8_t *) &desc_device;
}

const uint8_t *tud_descriptor_configuration_cb(uint8_t index) {
    (void) index;
    return desc_configuration;
}

const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t langid) {
    (void) langid;
    static uint16_t desc_str[32 + 1];
    size_t len;

    if (index == STR_LANGID) {
        desc_str[1] = 0x0409; // English (US)
        len = 1;
    } else {
        if (index >= STR_COUNT) return NULL;
        const char *s = (index == STR_SERIAL) ? board_serial() : desc_strings[index];
        len = strlen(s);
        if (len > 32) len = 32;
        for (size_t i = 0; i < len; i++) desc_str[1 + i] = (uint8_t) s[i];
    }
    desc_str[0] = (uint16_t) ((TUSB_DESC_STRING << 8) | (2 * len + 2));
    return desc_str;
}
