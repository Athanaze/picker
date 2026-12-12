#include "stm32f0xx.h"
#include "tusb.h"

// TinyUSB's single CDC example IDs for development. Match by product and
// silicon UID as well. Obtain an allocated VID/PID for distribution.
static const tusb_desc_device_t dev = {
    .bLength = sizeof(tusb_desc_device_t), .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200, .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON, .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = 64, .idVendor = 0xcafe, .idProduct = 0x4001,
    .bcdDevice = 0x0100, .iManufacturer = 1, .iProduct = 2,
    .iSerialNumber = 3, .bNumConfigurations = 1,
};
static const uint8_t cfg[] = {
    TUD_CONFIG_DESCRIPTOR(1,2,0,TUD_CONFIG_DESC_LEN+TUD_CDC_DESC_LEN,0,100),
    TUD_CDC_DESCRIPTOR(0,0,0x81,8,0x02,0x82,64)
};
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&dev; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t index) { return index == 0 ? cfg : NULL; }
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t lang) {
    (void)lang;
    static uint16_t desc[32];
    unsigned n=0;
    if (index == 0) { desc[1] = 0x0409; n=1; }
    else if (index == 1 || index == 2) {
        const char *s = index == 1 ? "Picker" : "Picker Cam IO";
        while (*s) desc[++n] = (uint8_t)*s++;
    } else if (index == 3) {
        for (unsigned i = 0; i < 3; ++i) {
            uint32_t word = ((volatile const uint32_t *)UID_BASE)[i];
            for (int shift = 28; shift >= 0; shift -= 4)
                desc[++n] = "0123456789ABCDEF"[(word >> shift) & 15u];
        }
    } else return NULL;
    desc[0] = (TUSB_DESC_STRING << 8) | (2*n+2);
    return desc;
}
void USB_IRQHandler(void) { tud_int_handler(0); }
