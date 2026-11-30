/*
 * CH32X035 half of the sampler (the chip-independent half is src/core/fsr_sampler.c):
 *
 *   TIM2 (16-bit, HCLK 48 MHz, update event -> TRGO) triggers one ADC regular-group scan every
 *   plan.trig_ticks. The scan converts F1 x group, F2 x group, F3 x group, F4 x group (ADC channels
 *   0, 1, 4, 5; 11-cycle sampling at ADCCLK = 6 MHz). DMA1 channel 1 moves each result into a
 *   circular buffer of two halves; its half- and full-transfer interrupts hand each half
 *   (plan.scans_per_block scans) to fsr_sampler_block(), which sums and timestamps the frames.
 *
 * No CPU work per conversion, no jitter: the trigger instants are exact multiples of the timer
 * period on the same clock as the SysTick time base.
 *
 * References: RM V2.0 ch. 9 (DMA; ADC = DMA1 channel 1), ch. 10 (ADC; EXTSEL 011 = TIM2 TRGO,
 * TCONV = sampling + 13 ADCCLK), ch. 12 (TIM1/TIM2, MMS = 010 update -> TRGO); DS V2.3 Table 3-23
 * (ADCCLK <= 6 MHz below VDD 3.2 V).
 *
 * SPDX-License-Identifier: MIT
 */
#include "board.h"

#include "ch32x035.h"
#include "fsr_config.h"
#include "fsr_platform.h"
#include "fsr_sampler.h"

static const fsr_hw_t hw = {
    .tick_hz = FSR_TICK_HZ,
    .conv_ticks = FSR_ADC_CONV_TICKS,
    .max_adc_rate = FSR_ADC_MAX_RATE,
    .block_samples = FSR_DMA_BLOCK_SAMPLES,
    .max_group = FSR_ADC_MAX_GROUP,
    .psc_max = 65536u,
    .arr_max = 65536u,
};

const fsr_hw_t *fsr_plat_hw(void) {
    return &hw;
}

static const uint8_t adc_ch[FSR_NUM_CH] = {BOARD_ADC_CH_F1, BOARD_ADC_CH_F2, BOARD_ADC_CH_F3, BOARD_ADC_CH_F4};

static volatile uint16_t dma_buf[2 * FSR_DMA_BLOCK_SAMPLES] __attribute__((aligned(4)));
static uint32_t block_len;      // samples per half
static volatile bool running;
static volatile unsigned expect_half; // 0: half-transfer next, 1: transfer-complete next

// DMA1 channel 1 flag bits in INTFR / INTFCR (RM 9.3.1, 9.3.2)
#define F_DMA_GIF1 (1u << 0)
#define F_DMA_TCIF1 (1u << 1)
#define F_DMA_HTIF1 (1u << 2)
#define F_DMA_TEIF1 (1u << 3)
#define F_DMA_CH1_FLAGS (F_DMA_GIF1 | F_DMA_TCIF1 | F_DMA_HTIF1 | F_DMA_TEIF1)

// DMA_CFGRx bits (RM 9.3.3)
#define F_DMA_EN (1u << 0)
#define F_DMA_TCIE (1u << 1)
#define F_DMA_HTIE (1u << 2)
#define F_DMA_TEIE (1u << 3)
#define F_DMA_CIRC (1u << 5)
#define F_DMA_MINC (1u << 7)
#define F_DMA_PSIZE_16 (1u << 8)
#define F_DMA_MSIZE_16 (1u << 10)
#define F_DMA_PL_VHIGH (3u << 12)

// ADC bits (RM 10.3)
#define F_ADC_SCAN (1u << 8)            // CTLR1
#define F_ADC_ADON (1u << 0)            // CTLR2
#define F_ADC_DMA (1u << 8)             // CTLR2
#define F_ADC_EXTTRIG (1u << 20)        // CTLR2
#define F_ADC_EXTSEL_T2_TRGO (3u << 17) // CTLR2 EXTSEL = 011
#define F_ADC_CLK_DIV8 0x037u           // CTLR3 CLK_DIV: 48 MHz / 8 = 6 MHz
#define F_ADC_SMP_11 7u                 // SMPx = 111: 11 cycles

// TIM bits (RM 12.4)
#define F_TIM_CEN (1u << 0)        // CTLR1
#define F_TIM_URS (1u << 2)        // CTLR1: only counter overflow raises an update interrupt/DMA
#define F_TIM_MMS_UPDATE (2u << 4) // CTLR2: TRGO = update event
#define F_TIM_UG (1u << 0)         // SWEVGR

// Stop everything. ADON = 0 also aborts a scan in progress (RM 10.3.3), so no stray conversion
// can be moved into the buffer after a restart and shift the finger order.
static void hw_stop(void) {
    TIM2->CTLR1 = 0;
    ADC1->CTLR2 = 0;
    DMA1_Channel1->CFGR = 0;
    DMA1->INTFCR = F_DMA_CH1_FLAGS;
}

void fsr_plat_sampler_stop(void) {
    uint32_t st = fsr_plat_irq_save();
    running = false;
    hw_stop();
    fsr_sampler_end();
    fsr_plat_irq_restore(st);
}

void fsr_plat_sampler_start(const fsr_plan_t *plan) {
    fsr_plat_sampler_stop();

    // Reset the ADC (as WCH's ADC_DeInit does), so the next trigger converts the sequence from SQ1
    // (F1) whatever state hw_stop() left it in. ADON = 0 ends a scan in progress, but RM V2.0 does
    // not say whether it also rewinds the sequencer; if it did not, the first scan after a restart
    // (RATE, OS, overrun) would resume mid-sequence and every later frame would carry its fingers
    // rotated. Every ADC register this driver uses is written again below.
    RCC->APB2PRSTR |= RCC_ADC1RST;
    RCC->APB2PRSTR &= ~RCC_ADC1RST;

    ADC1->CTLR3 = F_ADC_CLK_DIV8; // also keeps the analog-watchdog reset enables (AWDx_RST_EN) off
    // 11-cycle sampling on every channel (the FSR channels need it; the others are unused)
    ADC1->SAMPTR1 = 0x00FFFFFFu;
    ADC1->SAMPTR2 = 0x3FFFFFFFu;
    ADC1->CTLR1 = F_ADC_SCAN;

    // regular sequence: F1 x group, F2 x group, F3 x group, F4 x group (scan_len <= 16)
    uint32_t sq[16];
    uint32_t n = 0;
    for (unsigned c = 0; c < FSR_NUM_CH; c++)
        for (uint32_t g = 0; g < plan->group; g++) sq[n++] = adc_ch[c];
    for (; n < 16; n++) sq[n] = 0;
    ADC1->RSQR3 = sq[0] | sq[1] << 5 | sq[2] << 10 | sq[3] << 15 | sq[4] << 20 | sq[5] << 25;
    ADC1->RSQR2 = sq[6] | sq[7] << 5 | sq[8] << 10 | sq[9] << 15 | sq[10] << 20 | sq[11] << 25;
    ADC1->RSQR1 = sq[12] | sq[13] << 5 | sq[14] << 10 | (sq[15] & 0x1Fu) << 15 | (plan->scan_len - 1u) << 20;

    // DMA: ADC_RDATAR -> dma_buf, 16-bit, circular over two halves
    block_len = fsr_plan_block_samples(plan);
    DMA1_Channel1->CFGR = 0;
    DMA1_Channel1->PADDR = (uint32_t) &ADC1->RDATAR;
    DMA1_Channel1->MADDR = (uint32_t) dma_buf;
    DMA1_Channel1->CNTR = 2u * block_len;
    DMA1->INTFCR = F_DMA_CH1_FLAGS;
    DMA1_Channel1->CFGR = F_DMA_PL_VHIGH | F_DMA_MSIZE_16 | F_DMA_PSIZE_16 | F_DMA_MINC | F_DMA_CIRC | F_DMA_TEIE | F_DMA_HTIE |
                          F_DMA_TCIE | F_DMA_EN;

    // TIM2: period psc_div * arr_div ticks, TRGO on update. UG loads the prescaler now; the ADC
    // does not listen to TRGO yet, so that update starts no conversion.
    TIM2->CTLR1 = F_TIM_URS;
    TIM2->CTLR2 = F_TIM_MMS_UPDATE;
    TIM2->SMCFGR = 0;
    TIM2->DMAINTENR = 0;
    TIM2->RPTCR = 0;
    TIM2->PSC = (uint16_t) (plan->psc_div - 1u);
    TIM2->ATRLR = (uint16_t) (plan->arr_div - 1u);
    TIM2->SWEVGR = F_TIM_UG;
    TIM2->CNT = 0;
    TIM2->INTFR = 0;

    // ADC: power up (tSTAB, a few us; not specified by WCH), then right-aligned, DMA, scans
    // started by TIM2 TRGO. ADON is already 1 in the second write and other bits change, so that
    // write starts no conversion by itself (RM 10.3.3).
    ADC1->CTLR2 = F_ADC_ADON;
    board_delay_us(100);
    ADC1->CTLR2 = F_ADC_ADON | F_ADC_DMA | F_ADC_EXTTRIG | F_ADC_EXTSEL_T2_TRGO;

    expect_half = 0;
    uint32_t st = fsr_plat_irq_save();
    uint64_t t_start = board_ticks();
    TIM2->CTLR1 = F_TIM_URS | F_TIM_CEN;
    // the counter runs 0..arr: the first update (= first trigger) comes one full period later
    fsr_sampler_begin(plan, FSR_TICK_HZ / 1000000u, FSR_ADC_CONV_TICKS, t_start + plan->trig_ticks);
    running = true;
    fsr_plat_irq_restore(st);
}

__attribute__((interrupt, used)) void DMA1_Channel1_IRQHandler(void) {
    uint64_t now = board_ticks();
    uint32_t f = DMA1->INTFR & F_DMA_CH1_FLAGS;
    DMA1->INTFCR = f;
    if (!running) return;
    if (f & F_DMA_TEIF1) { // bus error: the hardware has disabled the channel
        running = false;
        hw_stop();
        fsr_sampler_overrun();
        return;
    }
    uint32_t done = f & (F_DMA_HTIF1 | F_DMA_TCIF1);
    if (done == (F_DMA_HTIF1 | F_DMA_TCIF1)) { // both halves finished: we were a whole block late
        running = false;
        hw_stop();
        fsr_sampler_overrun();
        return;
    }
    if (!done) return;
    unsigned half = (done & F_DMA_HTIF1) ? 0u : 1u;
    if (half != expect_half) { // out of order: should never happen
        running = false;
        hw_stop();
        fsr_sampler_overrun();
        return;
    }
    expect_half = half ^ 1u;
    if (!fsr_sampler_block((const uint16_t *) dma_buf + half * block_len, now, false)) {
        running = false; // more than a block late: restart from the main loop
        hw_stop();
    }
}
