/*
 * USB descriptors: CDC-ACM ("FSR Hand Sensor") + Raspberry Pi reset interface
 * (lets `picotool load -f` / `picotool reboot -u -f` reboot the board into the
 * UF2 bootloader without touching the BOOT button).
 *
 * The USB serial number is the 64-bit unique ID of the QSPI flash chip, as
 * 16 upper-case hex digits (same as a Raspberry Pi Pico running the SDK).
 *
 * SPDX-License-Identifier: MIT
 */
#include <string.h>

#include "tusb.h"
#include "pico/unique_id.h"
#include "pico/usb_reset.h"

#include "fsr_config.h"

#define ITF_NUM_CDC       0 // uses 2 interfaces (control + data)
#define ITF_NUM_RPI_RESET 2
#define ITF_NUM_TOTAL     3

#define EP_CDC_NOTIF 0x81
#define EP_CDC_OUT   0x02
#define EP_CDC_IN    0x82

enum {
    STR_LANGID = 0,
    STR_MANUFACTURER,
    STR_PRODUCT,
    STR_SERIAL,
    STR_CDC,
    STR_RESET,
    STR_COUNT
};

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

#define CONFIG_TOTAL_LEN (TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN + TUD_RPI_RESET_DESC_LEN)

static const uint8_t desc_configuration[CONFIG_TOTAL_LEN] = {
    // config number, interface count, string index, total length, attribute, power in mA
    TUD_CONFIG_DESCRIPTOR(1, ITF_NUM_TOTAL, 0, CONFIG_TOTAL_LEN, 0, 100),
    // interface number, string index, notification EP & size, data EPs & size
    TUD_CDC_DESCRIPTOR(ITF_NUM_CDC, STR_CDC, EP_CDC_NOTIF, 8, EP_CDC_OUT, EP_CDC_IN, 64),
    TUD_RPI_RESET_DESCRIPTOR(ITF_NUM_RPI_RESET, STR_RESET),
};

static char serial_str[2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES + 1];

static const char *const desc_strings[STR_COUNT] = {
    [STR_LANGID] = NULL,
    [STR_MANUFACTURER] = FSR_USB_MANUFACTURER,
    [STR_PRODUCT] = FSR_USB_PRODUCT,
    [STR_SERIAL] = serial_str,
    [STR_CDC] = FSR_USB_PRODUCT " CDC",
    [STR_RESET] = "Reset",
};

const char *fsr_usb_serial_string(void) {
    if (!serial_str[0]) {
        pico_get_unique_board_id_string(serial_str, sizeof(serial_str));
    }
    return serial_str;
}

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
        const char *s = (index == STR_SERIAL) ? fsr_usb_serial_string() : desc_strings[index];
        len = strlen(s);
        if (len > 32) len = 32;
        for (size_t i = 0; i < len; i++) desc_str[1 + i] = (uint8_t) s[i];
    }
    desc_str[0] = (uint16_t) ((TUSB_DESC_STRING << 8) | (2 * len + 2));
    return desc_str;
}
