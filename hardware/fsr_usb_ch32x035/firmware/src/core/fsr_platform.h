/*
 * What the portable core needs from a port (src/port_ch32x035, src/port_host).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_PLATFORM_H
#define FSR_PLATFORM_H

#include <stdbool.h>
#include <stdint.h>

#include "fsr_plan.h"

// --- USB CDC (TinyUSB-like semantics) -------------------------------------------------------
bool fsr_plat_usb_mounted(void);
bool fsr_plat_cdc_connected(void); // mounted and DTR set (a program has the port open)
uint32_t fsr_plat_cdc_available(void);
uint32_t fsr_plat_cdc_read(void *buf, uint32_t n);
uint32_t fsr_plat_cdc_write_available(void);
uint32_t fsr_plat_cdc_write(const void *buf, uint32_t n);
void fsr_plat_cdc_write_flush(void);
void fsr_plat_cdc_write_clear(void); // drop everything queued for the host
uint32_t fsr_plat_usb_asserts(void);  // failed internal checks of the USB stack (0 = healthy)

// --- time -------------------------------------------------------------------------------------
// Free-running 64-bit tick counter at FSR_TICK_HZ (fsr_board.h); also paces the sampler timer.
uint64_t fsr_plat_ticks(void);

// --- sampler hardware -------------------------------------------------------------------------
const fsr_hw_t *fsr_plat_hw(void);
// Stop (if running), configure for `plan`, call fsr_sampler_begin() with the first trigger's
// tick count, start. Sequence numbers continue.
void fsr_plat_sampler_start(const fsr_plan_t *plan);
void fsr_plat_sampler_stop(void);

// --- interrupts (protect data shared with the sampler interrupt) --------------------------
uint32_t fsr_plat_irq_save(void);
void fsr_plat_irq_restore(uint32_t state);

// --- board ------------------------------------------------------------------------------------
void fsr_plat_led(bool on);
const char *fsr_plat_serial(void);       // USB serial number string (hex unique ID)
uint32_t fsr_plat_flash_kb(void);        // flash size reported by the chip (0 = unknown)
const char *fsr_plat_reset_cause(void);  // e.g. "power_on", "software", "watchdog"
uint32_t fsr_plat_boot_errors(void);     // FSR_ERR_* bits found at boot (watchdog reset, fault)
const char *fsr_plat_last_fault(void);   // "" or a description of a fault before the last reset
void fsr_plat_watchdog_feed(void);
// Never return: reboot into the ROM bootloader (bootloader = true) or the application.
void fsr_plat_reboot(bool bootloader) __attribute__((noreturn));

#endif
