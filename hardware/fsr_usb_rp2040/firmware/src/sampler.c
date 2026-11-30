/*
 * ADC sampler, see sampler.h.
 *
 * Data path (no CPU work per conversion):
 *   ADC (START_MANY, round robin 0->1->2->3, paced by DIV from the 48 MHz
 *   crystal-derived clk_adc) -> FIFO -> DMA channel A (block = 4*OS samples)
 *   -> chains to DMA channel B (next block) -> chains back to A ...
 * Each DMA buffer is a power-of-two "write ring" of exactly one block, so the
 * write address wraps by itself and a late ISR can never write out of bounds.
 * The DMA-complete ISR sums each channel (oversampling/decimation by an
 * exact boxcar over the whole frame period), timestamps the frame and pushes
 * it into a small single-producer/single-consumer ring for the main loop.
 *
 * Timestamps are computed, not measured: frame k (since start) is centred at
 * t0 + (k + 1/2) * Tframe - Ts/2 (Ts = one conversion period, Tframe = 4*OS*Ts,
 * both exact from the ADC divider). Both
 * clk_adc and the 1 MHz timer come from the same crystal, so this has no
 * jitter and no drift relative to time_us_32(). The ISR checks it against
 * the real time anyway (isr_lag_max_us).
 *
 * SPDX-License-Identifier: MIT
 */
#include "sampler.h"

#include "hardware/adc.h"
#include "hardware/dma.h"
#include "hardware/irq.h"
#include "hardware/sync.h"
#include "hardware/timer.h"

#define BLOCK_MAX (FSR_NUM_CH << FSR_OS_MAX_LOG2)         // 1024 samples
#define BLOCK_MAX_BYTES (BLOCK_MAX * sizeof(uint16_t))      // 2048 bytes
#define TB_DEN 12288ull                                     // 256 * 48: time unit = 1/12288 us
#define ADC_NUM (48000000ull * 256ull)                      // 48 MHz in 1/256-cycle units
#define RING_LEN 64u                                        // frames (power of two)

// Each buffer is aligned to the largest ring size, so any ring size <= 2048 B works.
static uint16_t dma_buf[2][BLOCK_MAX] __attribute__((aligned(BLOCK_MAX_BYTES)));

static int dma_ch[2] = {-1, -1};
static uint32_t dma_mask;
static volatile bool running;
static unsigned expect_idx; // which DMA channel should complete next (0 = A, 1 = B)

static fsr_sampler_cfg_t cur_cfg;
static uint32_t os_count, os_log2;

// time base
static uint64_t t0_us;          // time_us_64() when the ADC was started
static uint64_t elapsed_num;    // start of the current frame, in 1/TB_DEN us since t0
static uint64_t frame_num;      // frame period in 1/TB_DEN us
static uint64_t period_num;     // ADC conversion period in 1/TB_DEN us
static uint32_t seq;
static bool restart_pending;

static fsr_frame_t ring[RING_LEN];
static volatile uint32_t ring_head; // written by ISR
static volatile uint32_t ring_tail; // written by main loop

static fsr_sampler_stats_t stats;

static inline uint16_t scale_sum(uint32_t s, uint32_t lg) {
    // normalise a sum of 2^lg 12-bit samples to "16 samples" units (0..65520)
    if (lg <= 4) return (uint16_t) (s << (4 - lg));
    uint32_t sh = lg - 4;
    return (uint16_t) ((s + (1u << (sh - 1))) >> sh);
}

static void process_block(const uint16_t *p, uint64_t now) {
    uint32_t s0 = 0, s1 = 0, s2 = 0, s3 = 0, e = 0;
    for (uint32_t i = 0; i < os_count; i++, p += FSR_NUM_CH) {
        uint32_t a = p[0], b = p[1], c = p[2], d = p[3];
        e |= a | b | c | d;
        s0 += a & 0xFFFu;
        s1 += b & 0xFFFu;
        s2 += c & 0xFFFu;
        s3 += d & 0xFFFu;
    }

    fsr_frame_t f;
    f.seq = seq++;
    // conversion i (since start) samples at t0 + i*Ts; this frame holds
    // i = n0 .. n0+4*OS-1, so its centre is at (n0 + (4*OS-1)/2) * Ts
    uint64_t centre = t0_us + (elapsed_num + frame_num / 2 - period_num / 2) / TB_DEN;
    elapsed_num += frame_num;
    f.t_us = (uint32_t) centre;
    f.value[0] = scale_sum(s0, os_log2);
    f.value[1] = scale_sum(s1, os_log2);
    f.value[2] = scale_sum(s2, os_log2);
    f.value[3] = scale_sum(s3, os_log2);
    f.flags = 0;
    if (e & 0x8000u) { // ADC_FIFO_ERR in any sample
        f.flags |= FSR_FLAG_ADC_ERR;
        stats.adc_errors++;
    }
    if (restart_pending) {
        f.flags |= FSR_FLAG_RESTART;
        restart_pending = false;
    }
    stats.frames++;

    // sanity check of the computed time base against the real clock: the last
    // conversion of the block started at (n0+4*OS-1)*Ts and takes 96 cycles (2 us)
    uint64_t expected_end = t0_us + (elapsed_num - period_num) / TB_DEN + 2u;
    uint64_t lag = now > expected_end ? now - expected_end : expected_end - now;
    if (lag > stats.isr_lag_max_us) stats.isr_lag_max_us = (uint32_t) (lag > 0xFFFFFFFFu ? 0xFFFFFFFFu : lag);

    uint32_t h = ring_head;
    if (h - ring_tail >= RING_LEN) {
        stats.ring_drops++;
        return;
    }
    ring[h & (RING_LEN - 1)] = f;
    __dmb();
    ring_head = h + 1;
}

static void __isr dma_isr(void) {
    uint64_t now = time_us_64();
    uint32_t st = dma_hw->ints0 & dma_mask;
    dma_hw->ints0 = st; // acknowledge
    if (!running) return;
    if (st == dma_mask) stats.overruns++; // both blocks done: we were a whole frame late
    while (st) {
        unsigned idx = expect_idx;
        uint32_t bit = 1u << dma_ch[idx];
        if (!(st & bit)) { // out of order: should never happen
            stats.overruns++;
            idx ^= 1u;
            bit = 1u << dma_ch[idx];
        }
        st &= ~bit;
        process_block(dma_buf[idx], now);
        expect_idx = idx ^ 1u;
    }
}

bool sampler_compute_cfg(uint32_t rate_hz, uint32_t os_req, fsr_sampler_cfg_t *out) {
    if (rate_hz < FSR_RATE_MIN_HZ || rate_hz > FSR_RATE_MAX_HZ) return false;
    if (os_req == 0 || os_req > (1u << FSR_OS_MAX_LOG2) || (os_req & (os_req - 1))) return false;
    uint32_t lg = (uint32_t) __builtin_ctz(os_req);
    for (;;) {
        uint64_t fs = ((uint64_t) FSR_NUM_CH << lg) * rate_hz; // ADC conversions per second
        uint64_t p = (ADC_NUM + fs / 2) / fs;                  // period in 1/256 cycles
        if (p < 256 || p - 256 > 0xFFFFFFull) {               // divider overflow: ADC too slow
            if (lg < FSR_OS_MAX_LOG2) { lg++; continue; }
            return false;
        }
        if (p < 96ull * 256ull) { // a conversion takes 96 cycles: max 500 kS/s
            if (lg > 0) { lg--; continue; }
            return false;
        }
        out->rate_hz = rate_hz;
        out->os_log2 = lg;
        out->os = 1u << lg;
        out->period_x256 = (uint32_t) p;
        out->adc_rate_mhz = (uint32_t) ((ADC_NUM * 1000ull) / p);
        out->frame_rate_mhz = (uint32_t) ((ADC_NUM * 1000ull) / (p * ((uint64_t) FSR_NUM_CH << lg)));
        return true;
    }
}

void sampler_init(void) {
    adc_init();
    for (unsigned i = 0; i < FSR_NUM_CH; i++) adc_gpio_init(FSR_ADC_FIRST_GPIO + i);
    dma_ch[0] = dma_claim_unused_channel(true);
    dma_ch[1] = dma_claim_unused_channel(true);
    dma_mask = (1u << dma_ch[0]) | (1u << dma_ch[1]);
    irq_set_exclusive_handler(DMA_IRQ_0, dma_isr);
    irq_set_priority(DMA_IRQ_0, PICO_HIGHEST_IRQ_PRIORITY);
    irq_set_enabled(DMA_IRQ_0, true);
}

void sampler_stop(void) {
    running = false;
    adc_run(false);
    dma_channel_set_irq0_enabled(dma_ch[0], false);
    dma_channel_set_irq0_enabled(dma_ch[1], false);
    // RP2040-E13: clear EN of both chained channels before aborting, otherwise
    // the abort can trigger the chained channel.
    hw_clear_bits(&dma_hw->ch[dma_ch[0]].al1_ctrl, DMA_CH0_CTRL_TRIG_EN_BITS);
    hw_clear_bits(&dma_hw->ch[dma_ch[1]].al1_ctrl, DMA_CH0_CTRL_TRIG_EN_BITS);
    dma_hw->abort = dma_mask;
    // takes a few cycles on silicon; bounded so a stuck bus can never hang us
    for (unsigned i = 0; i < 100000u && (dma_hw->abort & dma_mask); i++) tight_loop_contents();
    dma_hw->ints0 = dma_mask;
    for (unsigned i = 0; i < 100000u && !(adc_hw->cs & ADC_CS_READY_BITS); i++) tight_loop_contents();
    adc_fifo_drain();
    hw_set_bits(&adc_hw->fcs, ADC_FCS_OVER_BITS | ADC_FCS_UNDER_BITS); // write-1-to-clear
}

static void config_dma(unsigned idx, uint32_t ring_bits, uint32_t count) {
    int ch = dma_ch[idx];
    dma_channel_config c = dma_channel_get_default_config((uint) ch);
    channel_config_set_transfer_data_size(&c, DMA_SIZE_16);
    channel_config_set_read_increment(&c, false);
    channel_config_set_write_increment(&c, true);
    channel_config_set_ring(&c, true, ring_bits); // wrap write address on the block size
    channel_config_set_dreq(&c, DREQ_ADC);
    channel_config_set_chain_to(&c, (uint) dma_ch[idx ^ 1u]);
    dma_channel_configure((uint) ch, &c, dma_buf[idx], &adc_hw->fifo, count, false);
}

void sampler_start(const fsr_sampler_cfg_t *cfg) {
    sampler_stop();
    cur_cfg = *cfg;
    os_log2 = cfg->os_log2;
    os_count = cfg->os;
    uint32_t block = FSR_NUM_CH * os_count;
    uint32_t ring_bits = os_log2 + 3; // block bytes = 4 ch * 2 B * os = 2^(lg+3)

    adc_select_input(0); // round robin starts at ADC0, so sample i belongs to channel i % 4
    adc_set_round_robin((1u << FSR_NUM_CH) - 1u);
    adc_fifo_setup(true, true, 1, true, false); // FIFO on, DREQ on, thresh 1, error bit in FIFO, 12-bit
    adc_hw->div = (cfg->period_x256 - 256u) << ADC_DIV_FRAC_LSB; // DIV.INT:FRAC = period - 1 cycle
    adc_fifo_drain();

    config_dma(1, ring_bits, block);
    config_dma(0, ring_bits, block);
    dma_hw->ints0 = dma_mask;
    dma_channel_set_irq0_enabled(dma_ch[0], true);
    dma_channel_set_irq0_enabled(dma_ch[1], true);
    expect_idx = 0;

    period_num = cfg->period_x256;                   // P/256 cycles of 48 MHz = P/12288 us
    frame_num = (uint64_t) block * cfg->period_x256; // 4*OS conversions per frame
    elapsed_num = 0;
    restart_pending = true;

    uint32_t save = save_and_disable_interrupts();
    dma_channel_start((uint) dma_ch[0]);
    running = true;
    t0_us = time_us_64();
    adc_run(true);
    restore_interrupts(save);
}

const fsr_sampler_cfg_t *sampler_cfg(void) {
    return &cur_cfg;
}

bool sampler_pop(fsr_frame_t *out) {
    uint32_t t = ring_tail;
    if (t == ring_head) return false;
    __dmb();
    *out = ring[t & (RING_LEN - 1)];
    __dmb();
    ring_tail = t + 1;
    return true;
}

void sampler_get_stats(fsr_sampler_stats_t *out) {
    if (adc_hw->fcs & ADC_FCS_OVER_BITS) {
        stats.fifo_over++;
        hw_set_bits(&adc_hw->fcs, ADC_FCS_OVER_BITS);
    }
    uint32_t save = save_and_disable_interrupts();
    *out = stats;
    restore_interrupts(save);
}

void sampler_clear_stats(void) {
    uint32_t save = save_and_disable_interrupts();
    uint32_t frames = stats.frames;
    stats = (fsr_sampler_stats_t){0};
    stats.frames = frames; // keep the frame counter monotonic
    restore_interrupts(save);
}
