// Transfer-level test double for dfu-util 0.11. No libusb runtime, ports or
// kernel USB interfaces. check.py supplies an isolated working directory.
#include "usb_dfu.h"
#include <assert.h>
#include <endian.h>
#include <libusb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NDEBUG
#error "The DFU test requires assertions"
#endif

enum { FLASH = 0x08000000, SIZE = 65536, PAGE = 2048, SYSTEM = 0x1ffff6a4 };

// DFU 1.1a, transfer size 2048. Model a ROM that advertises the family maximum
// but reports the actual 64 KiB density in its electronic signature.
static const uint8_t functional[] = {9, USB_DT_DFU, 11, 255, 0, 0, 8, 0x1a, 1};
static const struct libusb_interface_descriptor alts[] = {
    {.bInterfaceClass = 0xfe,
     .bInterfaceSubClass = 1,
     .bInterfaceProtocol = 2,
     .iInterface = 1,
     .bAlternateSetting = 0},
    {.bInterfaceClass = 0xfe,
     .bInterfaceSubClass = 1,
     .bInterfaceProtocol = 2,
     .iInterface = 2,
     .bAlternateSetting = 1},
};
static const struct libusb_interface interface = {.altsetting = alts, .num_altsetting = 2};
static struct libusb_config_descriptor config = {.extra = functional,
                                                 .extra_length = sizeof functional,
                                                 .interface = &interface,
                                                 .bNumInterfaces = 1,
                                                 .bConfigurationValue = 1};
static const char *strings[] = {NULL, "@Internal Flash   /0x08000000/064*0002Kg",
                                "@Option Bytes /0x1FFFF800/01*016 e", "FFFFFFFEFFFF"};

static int string_descriptor(unsigned index, uint8_t *data, unsigned capacity) {
    assert(index < 4 && capacity >= 4);
    if (index == 0) {
        memcpy(data, (uint8_t[]){4, LIBUSB_DT_STRING, 9, 4}, 4);
        return 4;
    }
    size_t len = strlen(strings[index]);
    assert(2 + 2 * len <= capacity);
    data[0] = 2 + 2 * len;
    data[1] = LIBUSB_DT_STRING;
    for (size_t i = 0; i < len; ++i) {
        data[2 + 2 * i] = strings[index][i];
        data[3 + 2 * i] = 0;
    }
    return data[0];
}

// Each dfu-util invocation runs in its own process. Persist only the flash
// contents and a trace of memory operations for the independent Python check.
static FILE *memory, *trace;
static uint32_t pointer;
static enum dfu_state state = DFU_STATE_dfuIDLE;

static void record(const char *op, uint32_t address, size_t length) {
    fprintf(trace, "%s %08x %zu\n", op, address, length);
}

static void seek_flash(uint32_t address, size_t length) {
    assert(length <= PAGE && address >= FLASH && address <= FLASH + SIZE - length);
    assert(fseek(memory, address - FLASH, SEEK_SET) == 0);
}

static int download(unsigned block, const uint8_t *data, unsigned length) {
    state = DFU_STATE_dfuDNBUSY;
    if (block == 0) {
        uint32_t address;
        assert(length == 5);
        memcpy(&address, data + 1, 4);
        address = le32toh(address);
        if (data[0] == 0x21) {
            pointer = address;
        } else {
            // Only ERASE_PAGE is permitted. Never accept mass erase or unprotect.
            assert(data[0] == 0x41 && address % PAGE == 0);
            seek_flash(address, PAGE);
            uint8_t blank[PAGE];
            memset(blank, 0xff, PAGE);
            assert(fwrite(blank, 1, PAGE, memory) == PAGE);
            record("erase", address, PAGE);
        }
    } else if (block == 2 && !length) {
        assert(pointer == FLASH);
        state = DFU_STATE_dfuMANIFEST;
        record("leave", pointer, 0);
    } else {
        assert(block == 2 && length > 0);
        seek_flash(pointer, length);
        assert(fwrite(data, 1, length, memory) == length);
        record("write", pointer, length);
    }
    return length;
}

static int upload(unsigned block, uint8_t *data, unsigned length) {
    assert(block >= 2 && length >= 2 && length <= PAGE);
    uint32_t address = pointer + (block - 2) * length;
    record("read", address, length);
    if (address == SYSTEM) {
        assert(length == 300);
        memset(data, 0, length);
        data[0x1ffff6a6 - SYSTEM] = 0xa1;
        const uint32_t uid[] = {htole32(0x23003700), htole32(0x12525035), htole32(0x48313720)};
        memcpy(data + (0x1ffff7ac - SYSTEM), uid, sizeof uid);
        data[0x1ffff7cc - SYSTEM] = SIZE / 1024;
    } else {
        seek_flash(address, length);
        assert(fread(data, 1, length, memory) == length);
        if (getenv("MOCK_CORRUPT") && address == FLASH)
            data[0] ^= 1;
    }
    state = DFU_STATE_dfuUPLOAD_IDLE;
    return length;
}

int libusb_control_transfer(libusb_device_handle *h, uint8_t type, uint8_t request, uint16_t value,
                            uint16_t index, uint8_t *data, uint16_t length, unsigned timeout) {
    if (type == 0x80 && request == LIBUSB_REQUEST_GET_DESCRIPTOR) {
        assert(value >> 8 == LIBUSB_DT_STRING);
        return string_descriptor(value & 255, data, length);
    }
    assert(index == 0);
    if (type == 0xa1 && request == USB_REQ_DFU_GETSTATUS) {
        assert(length == 6);
        memset(data, 0, length);
        data[4] = state;
        if (state == DFU_STATE_dfuDNBUSY)
            state = DFU_STATE_dfuDNLOAD_IDLE;
        return length;
    }
    if (type == 0x21 && request == USB_REQ_DFU_ABORT) {
        state = DFU_STATE_dfuIDLE;
        return 0;
    }
    if (type == 0x21 && request == USB_REQ_DFU_DNLOAD)
        return download(value, data, length);
    if (type == 0xa1 && request == USB_REQ_DFU_UPLOAD)
        return upload(value, data, length);
    abort();
}

// A single virtual STM32 on USB 2-1.3. Only alt 0 may be selected.
int libusb_init(libusb_context **ctx) {
    *ctx = (void *)1;
    memory = fopen("memory.bin", "r+b");
    trace = fopen("trace.txt", "a");
    assert(memory && trace);
    return 0;
}
void libusb_exit(libusb_context *ctx) {
    assert(fclose(memory) == 0);
    assert(fclose(trace) == 0);
}
ssize_t libusb_get_device_list(libusb_context *ctx, libusb_device ***list) {
    static libusb_device *devices[] = {(void *)1, NULL};
    *list = devices;
    return 1;
}
int libusb_get_device_descriptor(libusb_device *dev, struct libusb_device_descriptor *desc) {
    *desc = (struct libusb_device_descriptor){.idVendor = 0x0483,
                                              .idProduct = 0xdf11,
                                              .bcdDevice = 0x2200,
                                              .bNumConfigurations = 1,
                                              .bMaxPacketSize0 = 64,
                                              .iSerialNumber = 3};
    return 0;
}
int libusb_get_config_descriptor(libusb_device *dev, uint8_t index,
                                 struct libusb_config_descriptor **out) {
    assert(index == 0);
    *out = &config;
    return 0;
}
uint8_t libusb_get_bus_number(libusb_device *dev) { return 2; }
uint8_t libusb_get_device_address(libusb_device *dev) { return 7; }
int libusb_get_port_numbers(libusb_device *dev, uint8_t *ports, int max) {
    assert(max >= 2);
    ports[0] = 1;
    ports[1] = 3;
    return 2;
}
int libusb_open(libusb_device *dev, libusb_device_handle **handle) {
    *handle = (void *)2;
    return 0;
}
int libusb_claim_interface(libusb_device_handle *h, int index) {
    assert(index == 0);
    return 0;
}
int libusb_set_interface_alt_setting(libusb_device_handle *h, int index, int alt) {
    assert(index == 0 && alt == 0);
    return 0;
}
void libusb_close(libusb_device_handle *h) {}
void libusb_free_config_descriptor(struct libusb_config_descriptor *cfg) {}
void libusb_free_device_list(libusb_device **list, int unref) {}
libusb_device *libusb_ref_device(libusb_device *dev) { return dev; }
void libusb_unref_device(libusb_device *dev) {}
int libusb_release_interface(libusb_device_handle *h, int index) { return 0; }
int libusb_reset_device(libusb_device_handle *h) { abort(); }
const char *libusb_error_name(int error) { return "unexpected error"; }
const struct libusb_version *libusb_get_version(void) {
    static const struct libusb_version version = {.major = 1};
    return &version;
}
int libusb_set_option(libusb_context *ctx, enum libusb_option option, ...) { return 0; }
