/*
 * See fsr_sampler.h.
 *
 * SPDX-License-Identifier: MIT
 */
#include "fsr_sampler.h"

#include "fsr_platform.h"

// Single core: the interrupt and the main loop only need the compiler not to reorder the ring
// accesses around the index updates (RISC-V fence would also do; a compiler barrier is enough
// on one hart with in-order memory as seen by itself).
#define BARRIER() __asm__ volatile("" ::: "memory")

static struct {
    fsr_plan_t plan;
    uint32_t tpu;            // ticks per microsecond
    uint64_t frame_start;    // tick of the first trigger of the frame being summed
    uint64_t frame_ticks;    // scans_per_frame * trig_ticks
    uint64_t centre_off;     // ticks from frame start to its centre
    uint64_t block_end;      // expected tick at which the current block's last conversion ends
    uint64_t block_ticks;    // scans_per_block * trig_ticks
    uint32_t scans_in_frame;
    uint32_t sum[FSR_NUM_CH];
    bool err;
    bool restart_pending;    // next frame carries FSR_FLAG_RESTART
    volatile bool running;
    volatile bool need_restart;
    uint32_t seq;            // survives restarts (only a reboot resets it)
} S;

static fsr_frame_t ring[FSR_RING_LEN];
static volatile uint32_t ring_head; // written by the interrupt
static volatile uint32_t ring_tail; // written by the main loop
static fsr_sampler_stats_t stats;

void fsr_sampler_begin(const fsr_plan_t *plan, uint32_t ticks_per_us, uint32_t conv_ticks, uint64_t t0_ticks) {
    S.running = false;
    BARRIER();
    S.plan = *plan;
    S.tpu = ticks_per_us ? ticks_per_us : 1u;
    S.frame_start = t0_ticks;
    S.frame_ticks = (uint64_t) plan->scans_per_frame * plan->trig_ticks;
    S.centre_off = ((uint64_t) (plan->scans_per_frame - 1u) * plan->trig_ticks +
                    (uint64_t) plan->scan_len * conv_ticks) / 2u;
    S.block_ticks = (uint64_t) plan->scans_per_block * plan->trig_ticks;
    S.block_end = t0_ticks + (uint64_t) (plan->scans_per_block - 1u) * plan->trig_ticks +
                  (uint64_t) plan->scan_len * conv_ticks;
    S.scans_in_frame = 0;
    for (unsigned c = 0; c < FSR_NUM_CH; c++) S.sum[c] = 0;
    S.err = false;
    S.restart_pending = true;
    S.need_restart = false;
    BARRIER();
    S.running = true;
}

void fsr_sampler_end(void) {
    S.running = false;
    BARRIER();
}

static void push_frame(void) {
    fsr_frame_t f;
    f.seq = S.seq++;
    f.t_us = (uint32_t) ((S.frame_start + S.centre_off) / S.tpu);
    for (unsigned c = 0; c < FSR_NUM_CH; c++) {
        f.value[c] = fsr_scale_sum(S.sum[c], S.plan.os_log2);
        S.sum[c] = 0;
    }
    f.flags = 0;
    if (S.err) {
        f.flags |= FSR_FLAG_ADC_ERR;
        S.err = false;
    }
    if (S.restart_pending) {
        f.flags |= FSR_FLAG_RESTART;
        S.restart_pending = false;
    }
    S.frame_start += S.frame_ticks;
    S.scans_in_frame = 0;
    stats.frames++;

    uint32_t h = ring_head;
    if (h - ring_tail >= FSR_RING_LEN) {
        stats.ring_drops++;
        return;
    }
    ring[h & (FSR_RING_LEN - 1u)] = f;
    BARRIER();
    ring_head = h + 1u;
}

bool fsr_sampler_block(const uint16_t *p, uint64_t now, bool err) {
    if (!S.running) return false;

    // compare the schedule with the real clock
    uint64_t expect = S.block_end;
    uint64_t lag_ticks = now > expect ? now - expect : expect - now;
    uint64_t lag_us = lag_ticks / S.tpu;
    if (lag_us > stats.isr_lag_max_us) stats.isr_lag_max_us = lag_us > 0xFFFFFFFFu ? 0xFFFFFFFFu : (uint32_t) lag_us;
    if (now > expect && now - expect > S.block_ticks) {
        // more than a whole block late: the DMA has overwritten data we have not read and the
        // scan count may be off. Stop here; the main loop restarts the sampler.
        fsr_sampler_overrun();
        return false;
    }
    S.block_end += S.block_ticks;

    if (err) {
        S.err = true;
        stats.adc_errors++;
    }
    const uint32_t group = S.plan.group;
    for (uint32_t n = 0; n < S.plan.scans_per_block; n++) {
        for (unsigned c = 0; c < FSR_NUM_CH; c++) {
            uint32_t s = 0;
            for (uint32_t g = 0; g < group; g++) s += *p++ & 0x0FFFu;
            S.sum[c] += s;
        }
        if (++S.scans_in_frame == S.plan.scans_per_frame) push_frame();
    }
    return true;
}

void fsr_sampler_overrun(void) {
    stats.overruns++;
    S.running = false;
    S.need_restart = true;
}

bool fsr_sampler_needs_restart(void) {
    return S.need_restart;
}

bool fsr_sampler_pop(fsr_frame_t *out) {
    uint32_t t = ring_tail;
    if (t == ring_head) return false;
    BARRIER();
    *out = ring[t & (FSR_RING_LEN - 1u)];
    BARRIER();
    ring_tail = t + 1u;
    return true;
}

void fsr_sampler_get_stats(fsr_sampler_stats_t *out) {
    uint32_t st = fsr_plat_irq_save();
    *out = stats;
    fsr_plat_irq_restore(st);
}

void fsr_sampler_clear_stats(void) {
    uint32_t st = fsr_plat_irq_save();
    uint32_t frames = stats.frames;
    stats = (fsr_sampler_stats_t){0};
    stats.frames = frames;
    fsr_plat_irq_restore(st);
}
