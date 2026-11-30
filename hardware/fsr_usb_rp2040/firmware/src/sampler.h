/*
 * ADC sampler: free-running round-robin ADC0..3, paced by the ADC's own
 * crystal-derived clock divider, drained by two chained DMA channels
 * (ping-pong), one DMA block == one output frame.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_SAMPLER_H
#define FSR_SAMPLER_H

#include <stdbool.h>
#include <stdint.h>

#include "fsr_config.h"

typedef struct {
    uint32_t seq;               // frame counter since boot (never reset, wraps at 2^32)
    uint32_t t_us;              // device time (time_us_32 domain) at the centre of the averaging window
    uint16_t value[FSR_NUM_CH]; // 0..FSR_FULL_SCALE
    uint16_t flags;             // FSR_FLAG_ADC_ERR / FSR_FLAG_RESTART
} fsr_frame_t;

typedef struct {
    uint32_t rate_hz;        // requested output rate
    uint32_t os;             // effective oversampling (samples per channel per frame)
    uint32_t os_log2;
    uint32_t period_x256;    // ADC conversion period in 1/256 of a 48 MHz cycle
    uint32_t adc_rate_mhz;   // total ADC conversions per second, in milli-Hz
    uint32_t frame_rate_mhz; // actual output rate, in milli-Hz
} fsr_sampler_cfg_t;

typedef struct {
    uint32_t frames;     // frames produced by the ISR
    uint32_t ring_drops; // frames lost because the main loop did not pick them up (error)
    uint32_t overruns;   // ISR serviced too late: a DMA buffer was being overwritten (error)
    uint32_t adc_errors; // frames containing an ADC conversion error flag
    uint32_t fifo_over;  // ADC FIFO overflow events (error)
    uint32_t isr_lag_max_us; // worst |ISR time - expected end of block|
} fsr_sampler_stats_t;

// Validate + derive an effective configuration. os_req must be a power of two
// (1..256); it is raised/lowered automatically to keep the ADC between
// 732 S/s and 500 kS/s. Returns false (and leaves *out alone) if impossible.
bool sampler_compute_cfg(uint32_t rate_hz, uint32_t os_req, fsr_sampler_cfg_t *out);

void sampler_init(void);
// Stops sampling if running, applies cfg, restarts. seq keeps counting.
void sampler_start(const fsr_sampler_cfg_t *cfg);
void sampler_stop(void);
const fsr_sampler_cfg_t *sampler_cfg(void);

// Pop the oldest frame produced by the ISR. Returns false if none pending.
bool sampler_pop(fsr_frame_t *out);

// Copy of counters (and checks the ADC FIFO overflow flag).
void sampler_get_stats(fsr_sampler_stats_t *out);
void sampler_clear_stats(void);

#endif
