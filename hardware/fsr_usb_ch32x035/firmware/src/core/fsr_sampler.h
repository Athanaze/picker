/*
 * Chip-independent half of the sampler: sums the DMA blocks of a running fsr_plan_t into
 * frames, timestamps them, and hands them to the main loop through a lock-free single-producer
 * (interrupt) / single-consumer (main loop) ring.
 *
 * The port configures the timer, ADC and DMA for a plan, records the tick count of the first
 * trigger, calls fsr_sampler_begin(), and then calls fsr_sampler_block() from its DMA
 * half/full-transfer interrupt with each completed half-buffer.
 *
 * Timestamps are computed, not measured: scan n (counted from the first trigger) starts at
 * t0 + n * trig_ticks, so a frame made of scans n0 .. n0+S-1 is centred at
 * t0 + n0*T + ((S-1)*T + scan_len*conv_ticks) / 2. The timer and the tick counter run from the
 * same clock, so this has no jitter and no drift against the device's time base; it inherits the
 * time base's absolute error (CH32X035: internal RC, about +-1.7 %). The interrupt checks the
 * schedule against the real tick counter (isr_lag_max_us).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_SAMPLER_H
#define FSR_SAMPLER_H

#include <stdbool.h>
#include <stdint.h>

#include "fsr_config.h"
#include "fsr_plan.h"

typedef struct {
    uint32_t seq;               // frame counter since boot (never reset, wraps at 2^32)
    uint32_t t_us;              // device time (us, u32) at the centre of the averaging window
    uint16_t value[FSR_NUM_CH]; // 0..FSR_FULL_SCALE
    uint16_t flags;             // FSR_FLAG_ADC_ERR / FSR_FLAG_RESTART
} fsr_frame_t;

typedef struct {
    uint32_t frames;         // frames produced
    uint32_t ring_drops;     // frames lost because the main loop did not pick them up (error)
    uint32_t overruns;       // DMA interrupt serviced a whole block late (error; sampler restarts)
    uint32_t adc_errors;     // blocks with an ADC/DMA error flag (error)
    uint32_t fifo_over;      // ADC FIFO overflow events (RP2040 only; always 0 on chips without a FIFO)
    uint32_t isr_lag_max_us; // worst |interrupt time - expected end of block|
} fsr_sampler_stats_t;

// ticks_per_us: tick_hz / 1e6 (integer). t0_ticks: tick count at the first trigger.
void fsr_sampler_begin(const fsr_plan_t *plan, uint32_t ticks_per_us, uint32_t conv_ticks, uint64_t t0_ticks);
void fsr_sampler_end(void);

// From the DMA interrupt: one half-buffer of plan->scans_per_block scans is complete.
// err != 0 marks the block as faulty (FSR_FLAG_ADC_ERR on its frame, adc_errors++).
// Returns false if the block arrived more than a whole block late (overrun): the caller should
// stop feeding blocks; fsr_sampler_needs_restart() then turns true for the main loop.
bool fsr_sampler_block(const uint16_t *samples, uint64_t now_ticks, bool err);
// From the DMA interrupt: both halves were found complete at once (we were a whole block late).
void fsr_sampler_overrun(void);
bool fsr_sampler_needs_restart(void);

bool fsr_sampler_pop(fsr_frame_t *out);
void fsr_sampler_get_stats(fsr_sampler_stats_t *out);
void fsr_sampler_clear_stats(void); // keeps `frames` monotonic

// Normalise a sum of 2^lg 12-bit samples to "16 samples" units (0..65520).
static inline uint16_t fsr_scale_sum(uint32_t s, uint32_t lg) {
    if (lg <= 4) return (uint16_t) (s << (4 - lg));
    uint32_t sh = lg - 4;
    return (uint16_t) ((s + (1u << (sh - 1))) >> sh);
}

#endif
