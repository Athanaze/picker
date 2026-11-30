/*
 * The FSR Hand Sensor protocol engine (PROTOCOL.md): command parser, CSV/binary output,
 * reply queue, session handling (DTR), 1200-baud touch, LED pattern, error latch.
 * Chip independent; talks to the hardware only through fsr_platform.h.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_PROTO_H
#define FSR_PROTO_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "fsr_sampler.h"

void fsr_proto_init(void);   // after the platform is up; starts the sampler with the defaults
void fsr_proto_poll(void);   // one main-loop step (never blocks)

// From the USB stack (TinyUSB callbacks, called inside tud_task()):
void fsr_proto_line_state(bool dtr, bool rts); // host opened/closed the port
void fsr_proto_line_coding(uint32_t baud);     // SET_LINE_CODING; 1200 = reboot into the bootloader
void fsr_proto_bus_reset(void);                // unmounted / bus reset: the next DTR is a new session

// --- exposed for unit tests -----------------------------------------------------------------
size_t fsr_proto_build_frame(uint8_t *out, uint8_t type, const void *payload, uint8_t len);
size_t fsr_proto_format_csv(char *out, const fsr_frame_t *f); // out >= 64 bytes
void fsr_proto_execute(char *line);                            // one command line (modified in place)
uint32_t fsr_proto_error_bits(void);
bool fsr_proto_pending_reboot(bool *bootloader);               // an action is scheduled

#endif
