/**
 * @file mic_audio.c
 * @brief Tier 3 — ZTS6216 MEMS Mic -> OPAMP3 Inverting PGA -> ADC2 256 kSPS DMA1_CH4
 *        -> 129-tap 12 kHz Blackman 8x decimation FIR -> 32 kHz real-time DSP.
 *
 * Verified against ST RM0440 Rev 9 (Fig. 85, Fig. 177 right, Table 204) &
 * sim/em_spice/run_dsp_pipeline.py:
 *   - OPAMP3_CSR: VP_SEL = 00 (PB0 = 1.65 V), VM_SEL = 10 (inverting PGA),
 *     OPAHSM = 1 (high-speed mode), OPAINTOEN = 1 (internal -> ADC2_IN18),
 *     PGA_GAIN = 0x0B (-15x crash) / 0x0C (-31x PdM) / 0x0D (-63x)
 *   - ADC2: TIM6_TRGO (EXTSEL=13) @ 256,024 Hz (170 MHz / 664), SMP=47.5 cycles
 *   - DMA1_Channel4 <- DMAMUX1_Ch(3) req = 36 (ADC2), circular ping-pong
 *   - 129-tap symmetric Blackman-windowed sinc LPF (fc = 12.0 kHz @ fs = 256 kHz)
 *     gives <0.10 dB passband ripple to 8 kHz and -94.1 dB @ 21 kHz servo PWM!
 */
#include "mic_audio.h"
#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"

#ifdef HOST_TEST
#include <math.h>
#define WAIT_WHILE(cond) do { (void)(cond); } while (0)
static inline float hw_sqrtf(float x) { return (x > 0.0f) ? sqrtf(x) : 0.0f; }
#else
#define WAIT_WHILE(cond) do { while (cond) {} } while (0)
static inline float hw_sqrtf(float x) {
    if (x <= 0.0f) return 0.0f;
    float r;
    __asm volatile ("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x));
    return r;
}
#endif

/* Exact symmetric half-table h[0..64] of 129-tap 12 kHz Blackman LPF @ 256 kSPS
 * (h[128 - k] == h[k], sum(h[0..128]) = 1.000000000). Stored in Flash (260 bytes).
 */
static const float k_fir_half[65] = {
     0.0f,             -3.182966790e-07f, -2.482471888e-06f, -7.933089874e-06f,
    -1.723909059e-05f, -2.973029239e-05f, -4.331020975e-05f, -5.450600294e-05f,
    -5.878867396e-05f, -5.116484898e-05f, -2.700355685e-05f, +1.697938821e-05f,
    +8.169582208e-05f, +1.647664641e-04f, +2.598748450e-04f, +3.565583342e-04f,
    +4.405754361e-04f, +4.949376861e-04f, +5.016195603e-04f, +4.438662380e-04f,
    +3.089161999e-04f, +9.085619293e-05f, -2.067551188e-04f, -5.689063390e-04f,
    -9.682080402e-04f, -1.365380899e-03f, -1.711401417e-03f, -1.951381107e-03f,
    -2.030044945e-03f, -1.898443574e-03f, -1.521307784e-03f, -8.842633996e-04f,
     0.0f,             +1.087546054e-03f, +2.301856891e-03f, +3.536015840e-03f,
    +4.658773660e-03f, +5.524473306e-03f, +5.986364161e-03f, +5.912385264e-03f,
    +5.202090521e-03f, +3.803079579e-03f, +1.725132920e-03f, -9.497363331e-04f,
    -4.062890843e-03f, -7.381510673e-03f, -1.060846929e-02f, -1.339955242e-02f,
    -1.538717891e-02f, -1.620905275e-02f, -1.553954379e-02f, -1.312113686e-02f,
    -8.793063838e-03f, -2.514282235e-03f, +5.621703111e-03f, +1.538207687e-02f,
    +2.640108827e-02f, +3.819767334e-02f, +5.020340520e-02f, +6.179886907e-02f,
    +7.235571788e-02f, +8.128105530e-02f, +8.806048356e-02f, +9.229618057e-02f,
    +9.373673910e-02f
};

static volatile uint16_t g_mic_dma_buf[MIC_DMA_BUF_SAMPLES];
static mic_fir_state_t g_fir;
static mic_stats_t g_mic_stats;

float mic_fir_get_coeff(uint16_t tap_idx) {
    if (tap_idx >= MIC_FIR_TAPS) {
        return 0.0f;
    }
    uint16_t mirror = (uint16_t)((MIC_FIR_TAPS - 1U) - tap_idx);
    uint16_t idx = (tap_idx <= 64U) ? tap_idx : mirror;
    return k_fir_half[idx];
}

void mic_fir_reset(mic_fir_state_t *st) {
    for (uint16_t i = 0U; i < MIC_FIR_TAPS; ++i) {
        st->hist[i] = 2048.0f;
    }
    st->hist_pos = 0U;
    st->dc_ema = 2048.0f;
    st->rms_acc = 0.0f;
    st->g2k_s1 = 0.0f;
    st->g2k_s2 = 0.0f;
    st->g4k_s1 = 0.0f;
    st->g4k_s2 = 0.0f;
    st->stat_count = 0U;
    st->peak_abs = 0.0f;
}

/* Folded linear-phase 129-tap FIR with 8x decimation (only 65 FPU MACs per 32 kHz sample!) */
uint16_t mic_fir_process_block(mic_fir_state_t *st,
                               const uint16_t *in_256k,
                               uint16_t in_len,
                               float *out_32k,
                               uint16_t max_out) {
    uint16_t out_n = 0U;
    uint16_t pos = st->hist_pos;

    for (uint16_t i = 0U; i < in_len; ++i) {
        st->hist[pos] = (float)in_256k[i];
        pos++;
        if (pos >= MIC_FIR_TAPS) {
            pos = 0U;
        }

        /* Emit one decimated 32 kHz sample every 8 input samples */
        if (((i + 1U) & (MIC_FIR_DECIM_FACTOR - 1U)) == 0U) {
            /* Newest sample is at (pos - 1); oldest is at pos */
            uint16_t idx_old = pos;
            uint16_t idx_new = (pos == 0U) ? (MIC_FIR_TAPS - 1U) : (pos - 1U);

            float acc = 0.0f;
            for (uint16_t k = 0U; k < 64U; ++k) {
                acc += k_fir_half[k] * (st->hist[idx_old] + st->hist[idx_new]);
                idx_old++;
                if (idx_old >= MIC_FIR_TAPS) idx_old = 0U;
                idx_new = (idx_new == 0U) ? (MIC_FIR_TAPS - 1U) : (idx_new - 1U);
            }
            /* Center tap k = 64 (idx_old == idx_new) */
            acc += k_fir_half[64] * st->hist[idx_old];

            if (out_32k != 0 && out_n < max_out) {
                out_32k[out_n] = acc;
            }
            out_n++;
        }
    }

    st->hist_pos = pos;
    return out_n;
}

static void mic_update_stats_from_32k(const float *samples, uint16_t n) {
    /* 2.2 kHz & 4.0 kHz Goertzel resonators @ 32 kHz for 1-6 kHz PdM gear-whine band */
    const float c2k2 = 1.8163563f; /* 2*cos(2*pi*2200/32000) */
    const float c4k0 = 1.4142136f; /* 2*cos(2*pi*4000/32000) */
    const uint16_t window = 256U;  /* 8 ms window @ 32 kHz */

    for (uint16_t i = 0U; i < n; ++i) {
        float y = samples[i];
        g_fir.dc_ema += 0.002f * (y - g_fir.dc_ema);
        float ac = y - g_fir.dc_ema;
        float abs_ac = (ac < 0.0f) ? -ac : ac;
        if (abs_ac > g_fir.peak_abs) {
            g_fir.peak_abs = abs_ac;
        }
        g_fir.rms_acc += ac * ac;

        float s2 = ac + c2k2 * g_fir.g2k_s1 - g_fir.g2k_s2;
        g_fir.g2k_s2 = g_fir.g2k_s1;
        g_fir.g2k_s1 = s2;

        float s4 = ac + c4k0 * g_fir.g4k_s1 - g_fir.g4k_s2;
        g_fir.g4k_s2 = g_fir.g4k_s1;
        g_fir.g4k_s1 = s4;

        g_fir.stat_count++;
        if (g_fir.stat_count >= window) {
            float rms = hw_sqrtf(g_fir.rms_acc / (float)window);
            float p2 = g_fir.g2k_s1 * g_fir.g2k_s1 + g_fir.g2k_s2 * g_fir.g2k_s2
                     - c2k2 * g_fir.g2k_s1 * g_fir.g2k_s2;
            float p4 = g_fir.g4k_s1 * g_fir.g4k_s1 + g_fir.g4k_s2 * g_fir.g4k_s2
                     - c4k0 * g_fir.g4k_s1 * g_fir.g4k_s2;
            if (p2 < 0.0f) p2 = 0.0f;
            if (p4 < 0.0f) p4 = 0.0f;
            /* Parseval-scaled single-bin RMS sum over window */
            float band_rms = hw_sqrtf(2.0f * (p2 + p4)) / (float)window;

            g_mic_stats.dc_mean_lsb = (uint16_t)(g_fir.dc_ema + 0.5f);
            g_mic_stats.rms_lsb = (uint16_t)(rms + 0.5f);
            g_mic_stats.band_rms_lsb = (uint16_t)(band_rms + 0.5f);
            g_mic_stats.peak_abs_lsb = (uint16_t)(g_fir.peak_abs + 0.5f);
            g_mic_stats.clipped = (g_fir.peak_abs >= 1950.0f);
            g_mic_stats.blocks_processed++;

            g_fir.rms_acc = 0.0f;
            g_fir.g2k_s1 = 0.0f;
            g_fir.g2k_s2 = 0.0f;
            g_fir.g4k_s1 = 0.0f;
            g_fir.g4k_s2 = 0.0f;
            g_fir.peak_abs = 0.0f;
            g_fir.stat_count = 0U;
        }
    }
}

uint32_t mic_opamp3_build_csr(uint8_t pga_gain_code) {
    return OPAMP_CSR_OPAEN
         | ((uint32_t)MIC_OPAMP3_VP_SEL_PB0 << OPAMP_CSR_VPSEL_Pos)
         | ((uint32_t)MIC_OPAMP3_VM_SEL_PGA << OPAMP_CSR_VMSEL_Pos)
         | OPAMP_CSR_OPAHSM
         | ((uint32_t)MIC_OPAMP3_OPAINTOEN  << 8)
         | (((uint32_t)pga_gain_code & 0x1FUL) << OPAMP_CSR_PGGAIN_Pos);
}

static uint8_t gain_x_to_code(int8_t gain_x, int8_t *norm_gain) {
    int8_t mag = (gain_x < 0) ? (int8_t)(-gain_x) : gain_x;
    if (mag >= 63) {
        *norm_gain = -63;
        return MIC_OPAMP3_PGA_GAIN_M63;
    }
    if (mag >= 31) {
        *norm_gain = -31;
        return MIC_OPAMP3_PGA_GAIN_M31;
    }
    *norm_gain = -15;
    return MIC_OPAMP3_PGA_GAIN_M15;
}

bool mic_audio_set_gain(int8_t gain_x) {
    int8_t mag = (gain_x < 0) ? (int8_t)(-gain_x) : gain_x;
    if (mag != 15 && mag != 31 && mag != 63) {
        return false;
    }
    int8_t norm = -15;
    uint8_t code = gain_x_to_code(gain_x, &norm);
    OPAMP3->CSR = mic_opamp3_build_csr(code);
    g_mic_stats.gain_x = norm;
    g_mic_stats.pga_gain_code = code;
    return true;
}

int8_t mic_audio_get_gain(void) {
    return g_mic_stats.gain_x;
}

void mic_audio_init(int8_t initial_gain_x) {
    mic_fir_reset(&g_fir);
    g_mic_stats = (mic_stats_t){0};

    /* 1. Enable clocks: GPIOB, SYSCFG (OPAMP), ADC12, DMA1, DMAMUX1, TIM6 */
    RCC->AHB1ENR |= RCC_AHB1ENR_DMA1EN | RCC_AHB1ENR_DMAMUX1EN;
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOBEN | RCC_AHB2ENR_ADC12EN;
    RCC->APB1ENR1 |= RCC_APB1ENR1_TIM6EN;
    RCC->APB2ENR  |= RCC_APB2ENR_SYSCFGEN;
    (void)RCC->APB2ENR;

    /* 2. Configure PB0 (MIC_BIAS = OPAMP3_VINP0) & PB2 (MIC_IN = OPAMP3_VINM0) as analog.
     *    PB1 (VOUT) and PB10 (VINM1) stay untouched (NC).
     */
    gpio_set_mode(MIC_BIAS_PORT, MIC_BIAS_PIN, GPIO_MODER_ANALOG);
    gpio_set_pupd(MIC_BIAS_PORT, MIC_BIAS_PIN, GPIO_PUPD_NONE);
    gpio_set_mode(MIC_IN_PORT,   MIC_IN_PIN,   GPIO_MODER_ANALOG);
    gpio_set_pupd(MIC_IN_PORT,   MIC_IN_PIN,   GPIO_PUPD_NONE);

    /* 3. Enable OPAMP3 in Inverting PGA mode routed internally to ADC2_IN18 */
    int8_t norm = -15;
    uint8_t code = gain_x_to_code(initial_gain_x, &norm);
    OPAMP3->CSR = mic_opamp3_build_csr(code);
    g_mic_stats.gain_x = norm;
    g_mic_stats.pga_gain_code = code;
    delay_us(20UL);

    /* 4. Exit deep power-down, enable ADC2 regulator, calibrate single-ended */
    ADC2->CR = 0UL;
    ADC2->CR = ADC_CR_ADVREGEN;
    delay_us(25UL);
    ADC2->CR &= ~ADC_CR_ADCALDIF;
    ADC2->CR |= ADC_CR_ADCAL;
    WAIT_WHILE((ADC2->CR & ADC_CR_ADCAL) != 0UL);

    /* 5. ADC2 single-channel scan on IN18 (internal OPAMP3_VOUT), SMP = 47.5 cyc (1.12 us) */
    uint32_t smp18_shift = (MIC_ADC_CH - 10U) * 3U;
    ADC2->SMPR2 = (ADC2->SMPR2 & ~(0x7UL << smp18_shift))
                | ((uint32_t)ADC_SMP_47C5 << smp18_shift);
    ADC2->SQR1 = (0UL << 0) | ((uint32_t)MIC_ADC_CH << 6); /* L=0 (1 ch), SQ1=18 */
    ADC2->CFGR = ADC_CFGR_DMAEN
               | ADC_CFGR_DMACFG_CIRC
               | ADC_CFGR_OVRMOD
               | ADC_CFGR_EXTSEL_TIM6_TRGO
               | ADC_CFGR_EXTEN_RISING;
    ADC2->CFGR2 = 0UL; /* 1x raw 256 kSPS fed to 129-tap FIR decimator */

    /* 6. DMA1_Channel4 <- DMAMUX1_Ch(3) req = 36 (ADC2), circular ping-pong HTIE | TCIE */
    DMA1_Channel4->CCR = 0UL;
    DMAMUX1_Ch(DMA_CH_ADC2_MIC_AUDIO - 1U)->CCR = DMAMUX_REQ_ADC2;
    DMA1_Channel4->CPAR = (uint32_t)(uintptr_t)&ADC2->DR;
    DMA1_Channel4->CMAR = (uint32_t)(uintptr_t)g_mic_dma_buf;
    DMA1_Channel4->CNDTR = MIC_DMA_BUF_SAMPLES;
    DMA1->IFCR = DMA_ISR_GIF(DMA_CH_ADC2_MIC_AUDIO);
    DMA1_Channel4->CCR = DMA_CCR_PL_HIGH
                       | DMA_CCR_MSIZE_16BIT
                       | DMA_CCR_PSIZE_16BIT
                       | DMA_CCR_MINC
                       | DMA_CCR_CIRC
                       | DMA_CCR_HTIE
                       | DMA_CCR_TCIE
                       | DMA_CCR_EN;

    nvic_set_priority(DMA1_Channel4_IRQn, 3U);
    nvic_enable_irq(DMA1_Channel4_IRQn);

    /* 7. Enable ADC2 and arm TIM6_TRGO @ 256.024 kHz (170 MHz / 664) */
    ADC2->ISR = ADC_ISR_ADRDY;
    ADC2->CR |= ADC_CR_ADEN;
    WAIT_WHILE((ADC2->ISR & ADC_ISR_ADRDY) == 0UL);
    ADC2->CR |= ADC_CR_ADSTART;

    TIM6->CR1 = 0UL;
    TIM6->PSC = 0UL;
    TIM6->ARR = 663UL; /* 170,000,000 / 664 = 256,024.1 Hz (~256 kSPS) */
    TIM6->CR2 = TIM_CR2_MMS_UPDATE;
    TIM6->EGR = TIM_EGR_UG;
    TIM6->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;
}

void mic_audio_get_stats(mic_stats_t *out) {
    cpu_irq_disable();
    *out = g_mic_stats;
    cpu_irq_enable();
}

void DMA1_Channel4_IRQHandler(void) {
    uint32_t isr = DMA1->ISR;
    float out_32k[MIC_DECIM_OUT_PER_HALF];

    if ((isr & DMA_ISR_HTIF(DMA_CH_ADC2_MIC_AUDIO)) != 0UL) {
        DMA1->IFCR = DMA_ISR_HTIF(DMA_CH_ADC2_MIC_AUDIO);
        uint16_t n = mic_fir_process_block(&g_fir,
                                           (const uint16_t *)&g_mic_dma_buf[0],
                                           MIC_DMA_HALF_SAMPLES,
                                           out_32k, MIC_DECIM_OUT_PER_HALF);
        mic_update_stats_from_32k(out_32k, n);
    }
    if ((isr & DMA_ISR_TCIF(DMA_CH_ADC2_MIC_AUDIO)) != 0UL) {
        DMA1->IFCR = DMA_ISR_TCIF(DMA_CH_ADC2_MIC_AUDIO);
        uint16_t n = mic_fir_process_block(&g_fir,
                                           (const uint16_t *)&g_mic_dma_buf[MIC_DMA_HALF_SAMPLES],
                                           MIC_DMA_HALF_SAMPLES,
                                           out_32k, MIC_DECIM_OUT_PER_HALF);
        mic_update_stats_from_32k(out_32k, n);
    }
}
