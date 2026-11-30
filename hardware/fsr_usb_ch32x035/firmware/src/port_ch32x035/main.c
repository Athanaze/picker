/*
 * FSR Hand Sensor firmware for the CH32X035F7P6 board: 4 x FSR (PA0/PA1/PA4/PA5) -> USB CDC.
 *
 * main(): board bring-up, TinyUSB device stack, then the portable protocol engine
 * (src/core/fsr_proto.c) in a non-blocking loop. This file also glues TinyUSB's CDC API and
 * callbacks to the core's platform interface (fsr_platform.h).
 *
 * SPDX-License-Identifier: MIT
 */
#include "board.h"
#include "ch32x035.h"
#include "fsr_platform.h"
#include "fsr_proto.h"
#include "tusb.h"
#include "device/dcd.h" // dcd_event_bus_signal (USB resume, below)

// ---------------------------------------------------------------------------
// USB CDC for the core

bool fsr_plat_usb_mounted(void) {
    return tud_mounted();
}

bool fsr_plat_cdc_connected(void) {
    return tud_mounted() && tud_cdc_connected();
}

uint32_t fsr_plat_cdc_available(void) {
    return tud_cdc_available();
}

uint32_t fsr_plat_cdc_read(void *buf, uint32_t n) {
    return tud_cdc_read(buf, n);
}

uint32_t fsr_plat_cdc_write_available(void) {
    return tud_cdc_write_available();
}

uint32_t fsr_plat_cdc_write(const void *buf, uint32_t n) {
    return tud_cdc_write(buf, n);
}

void fsr_plat_cdc_write_flush(void) {
    tud_cdc_write_flush();
}

void fsr_plat_cdc_write_clear(void) {
    tud_cdc_write_clear();
}

// TinyUSB callbacks (run inside tud_task())
void tud_cdc_line_state_cb(uint8_t itf, bool dtr, bool rts) {
    (void) itf;
    fsr_proto_line_state(dtr, rts);
}

void tud_cdc_line_coding_cb(uint8_t itf, cdc_line_coding_t const *coding) {
    (void) itf;
    fsr_proto_line_coding(coding->bit_rate);
}

void tud_umount_cb(void) {
    fsr_proto_bus_reset();
}

static volatile uint32_t usb_asserts;

void fsr_tusb_breakpoint(void) {
    usb_asserts++;
}

uint32_t fsr_plat_usb_asserts(void) {
    return usb_asserts;
}

uint32_t tusb_time_millis_api(void) {
    return (uint32_t) (board_ticks() / (FSR_TICK_HZ / 1000u));
}

__attribute__((interrupt, used)) void USBFS_IRQHandler(void) {
    tud_int_handler(0);
}

__attribute__((interrupt, used)) void USBFSWakeUp_IRQHandler(void) {
    tud_int_handler(0);
}

// USB resume. The USBFS controller raises one interrupt flag (INT_FG.RB_UIF_SUSPEND) both when the
// bus is suspended and when it wakes up again; MIS_ST.RB_UMS_SUSPEND tells the two apart (RM V2.0
// 18.2.1.4/18.2.1.5). TinyUSB befe85e0 checks MIS_ST only for the CH583 and reports every one of
// these interrupts on the CH32X035 as a suspend. Without SOF interrupts nothing but a bus reset
// clears its `suspended` state again, so after a suspend + resume (Linux autosuspend of the closed
// port, PC sleep without a reset-resume) tud_ready() stayed false and the board went silent until
// it was re-plugged. Here the main loop compares TinyUSB's state with the bus: suspended in TinyUSB
// but not on the bus for 100 us (WCH's examples wait 10 us before reading MIS_ST) -> resume event.
#define USB_MIS_ST_SUSPEND 0x04u // RB_UMS_SUSPEND
#define USB_RESUME_SETTLE_TICKS (100u * (FSR_TICK_HZ / 1000000u))

static void usb_resume_check(void) {
    static uint64_t awake_since; // 0 = bus not seen awake while TinyUSB thinks it is suspended
    if (!tud_suspended() || (USBFSD->MIS_ST & USB_MIS_ST_SUSPEND)) {
        awake_since = 0;
        return;
    }
    uint64_t now = board_ticks();
    if (!awake_since) {
        awake_since = now;
    } else if (now - awake_since >= USB_RESUME_SETTLE_TICKS) {
        awake_since = 0;
        dcd_event_bus_signal(0, DCD_EVENT_RESUME, false);
    }
}

// ---------------------------------------------------------------------------

int main(void) {
    board_init();
    board_usb_init();
    (void) board_serial(); // read the unique ID once, before USB asks for it

    NVIC_EnableIRQ(DMA1_Channel1_IRQn);
    fsr_proto_init(); // configures and starts TIM2 + ADC + DMA (sampler_hw.c)

    tusb_rhport_init_t dev_init = {.role = TUSB_ROLE_DEVICE, .speed = TUSB_SPEED_AUTO};
    tusb_init(0, &dev_init);

    board_watchdog_start();
    board_irq_enable();

    for (;;) {
        fsr_plat_watchdog_feed();
        usb_resume_check();
        tud_task();
        fsr_proto_poll();
    }
}
