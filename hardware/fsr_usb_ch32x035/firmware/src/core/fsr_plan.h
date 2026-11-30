/*
 * Sampling plan: turns (output rate, oversampling) into a timer-paced ADC scan schedule.
 *
 * Hardware model (CH32X035, but nothing here is chip specific):
 *  - A timer, clocked from the same tick as the timestamps (tick_hz), fires one trigger every
 *    trig_ticks = psc_div * arr_div ticks.
 *  - Each trigger starts one ADC "scan" of scan_len = 4 * group conversions, in the order
 *    F1 x group, F2 x group, F3 x group, F4 x group. Converting the same input `group` times in a
 *    row means the ADC's sampling capacitor is recharged from another finger's voltage only once
 *    per group, which cuts the channel-to-channel crosstalk by `group` (see PROTOCOL.md).
 *  - DMA moves the results into a circular buffer of two halves; each half holds
 *    scans_per_block scans and raises one interrupt.
 *  - One output frame = scans_per_frame scans = os conversions per finger, summed (boxcar).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_PLAN_H
#define FSR_PLAN_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint32_t tick_hz;       // timer + timestamp clock (CH32X035: HCLK = 48 MHz)
    uint32_t conv_ticks;    // one ADC conversion including sampling, in ticks
    uint32_t max_adc_rate;  // upper limit for conversions per second (all fingers together)
    uint32_t block_samples; // DMA half-buffer capacity in samples (power of two, >= 16)
    uint32_t max_group;     // largest group (power of two, 4 * max_group <= regular sequence length)
    uint32_t psc_max;       // largest prescaler division (16-bit timer: 65536)
    uint32_t arr_max;       // largest counter period (16-bit timer: 65536)
} fsr_hw_t;

typedef struct {
    uint32_t rate_hz;         // requested output rate
    uint32_t os;              // effective oversampling: conversions per finger per frame
    uint32_t os_log2;
    uint32_t group;           // consecutive conversions of one finger inside a scan (1, 2 or 4)
    uint32_t scan_len;        // conversions per trigger (4 * group)
    uint32_t scans_per_frame; // os / group
    uint32_t scans_per_block; // scans per DMA half-buffer (power of two, divides scans_per_frame or vice versa)
    uint32_t psc_div;         // timer prescaler division (register value psc_div - 1)
    uint32_t arr_div;         // timer period in prescaled ticks (register value arr_div - 1)
    uint32_t trig_ticks;      // psc_div * arr_div: ticks between two scans
    uint32_t adc_rate_mhz;    // conversions per second (all fingers), milli-Hz
    uint32_t frame_rate_mhz;  // actual output rate, milli-Hz
} fsr_plan_t;

// Validates a request and derives the plan. os_req must be a power of two 1..256. The
// oversampling is lowered automatically while the ADC would be too fast (and raised while the
// trigger period would not fit the timer). Returns false, leaving *out untouched, if no plan exists.
bool fsr_plan(const fsr_hw_t *hw, uint32_t rate_hz, uint32_t os_req, fsr_plan_t *out);

// Samples per DMA half-buffer for a plan.
static inline uint32_t fsr_plan_block_samples(const fsr_plan_t *p) {
    return p->scan_len * p->scans_per_block;
}

#endif
