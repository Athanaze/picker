/**
 * @file adc_fsr.c
 * @brief Tier 1 (4x FSR400B) & Tier 4 (VBUS_DIV, VREFINT, V_TS) ADC1 driver.
 *
 * Strictly implements verified EM/openEMS rules from board_pins.h:
 *   - ADC1 clocked at HCLK/4 = 42.5 MHz (<= 42.5 MHz limit)
 *   - 247.5-cycle sample time (SMPR = 0b110, 5.82 us @ 42.5 MHz -> satisfies both
 *     FSR mux settling >= 24.5 cyc AND DS12589 VREFINT >= 4 us / V_TS >= 5 us!)
 *   - 4x hardware oversampling default (OVSR = 4x, OVSS = 2), configurable to 16x
 *   - DMA1_Channel1 via DMAMUX1 req = 5 (ADC1), circular 7-channel scan
 *   - TIM3_TRGO hardware trigger (EXTSEL = 4, 200-1000 Hz default 500 Hz)
 */
#include "adc_fsr.h"
#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"

#ifdef HOST_TEST
#define WAIT_WHILE(cond) do { (void)(cond); } while (0)
#else
#define WAIT_WHILE(cond) do { while (cond) {} } while (0)
#endif

/* Default Interlink FSR400B (PDS-10004-C GRAPH_RF) + 22 kOhm R_pd + 220 Ohm R_lim curve */
static const fsr_lut_point_t k_default_fsr_lut[FSR_LUT_POINTS] = {
    {    0U,     0U },   /*   0 g (open >10 MOhm) */
    {  445U,   255U },   /*  26 g (180 kOhm) */
    { 1503U,   490U },   /*  50 g (37.7 kOhm) */
    { 2388U,   981U },   /* 100 g (15.5 kOhm) */
    { 2914U,  1961U },   /* 200 g (8.7 kOhm) */
    { 3410U,  4903U },   /* 500 g (4.2 kOhm) */
    { 3630U,  9807U },   /* 1000 g (2.6 kOhm) */
    { 3782U, 18633U },   /* 1900 g (1.6 kOhm) */
};

static fsr_lut_point_t g_fsr_lut[FSR_NUM_FINGERS][FSR_LUT_POINTS];
static volatile uint16_t g_adc1_dma_buf[FSR_ADC1_NUM_CHANNELS];
static fsr_frame_t g_latest_frame;
static volatile uint32_t g_frame_seq = 0UL;
static volatile uint8_t g_frame_ready = 0U;
static volatile uint8_t g_contact_expected_mask = 0U;
static uint32_t g_scan_rate_hz = 500UL;
static uint16_t g_osr = FSR_ADC1_HW_OSR;

static void adc1_set_channel_smp(uint32_t ch, uint32_t smp) {
    if (ch <= 9U) {
        uint32_t shift = ch * 3U;
        ADC1->SMPR1 = (ADC1->SMPR1 & ~(0x7UL << shift)) | ((smp & 0x7UL) << shift);
    } else if (ch <= 18U) {
        uint32_t shift = (ch - 10U) * 3U;
        ADC1->SMPR2 = (ADC1->SMPR2 & ~(0x7UL << shift)) | ((smp & 0x7UL) << shift);
    }
}

static uint32_t encode_cfgr2_osr(uint16_t osr, uint16_t *actual_osr) {
    uint32_t ovsr_code = 0UL;
    uint32_t ovss_bits = 0UL;
    uint16_t eff = 1U;

    if (osr <= 1U) {
        *actual_osr = 1U;
        return 0UL; /* ROVSE = 0 (1x, no oversampling) */
    }
    if (osr >= 256U)      { ovsr_code = 7UL; ovss_bits = 8UL; eff = 256U; }
    else if (osr >= 128U) { ovsr_code = 6UL; ovss_bits = 7UL; eff = 128U; }
    else if (osr >= 64U)  { ovsr_code = 5UL; ovss_bits = 6UL; eff = 64U;  }
    else if (osr >= 32U)  { ovsr_code = 4UL; ovss_bits = 5UL; eff = 32U;  }
    else if (osr >= 16U)  { ovsr_code = 3UL; ovss_bits = 4UL; eff = 16U;  }
    else if (osr >= 8U)   { ovsr_code = 2UL; ovss_bits = 3UL; eff = 8U;   }
    else if (osr >= 4U)   { ovsr_code = 1UL; ovss_bits = 2UL; eff = 4U;   }
    else                  { ovsr_code = 0UL; ovss_bits = 1UL; eff = 2U;   }

    *actual_osr = eff;
    return ADC_CFGR2_ROVSE
         | (ovsr_code << ADC_CFGR2_OVSR_Pos)
         | (ovss_bits << ADC_CFGR2_OVSS_Pos);
}

void adc_fsr_lut_reset_defaults(void) {
    for (uint8_t f = 0; f < FSR_NUM_FINGERS; ++f) {
        for (uint8_t i = 0; i < FSR_LUT_POINTS; ++i) {
            g_fsr_lut[f][i] = k_default_fsr_lut[i];
        }
    }
}

bool adc_fsr_lut_set_point(uint8_t finger, uint8_t idx, uint16_t raw12, uint16_t force_mn) {
    if (finger >= FSR_NUM_FINGERS || idx >= FSR_LUT_POINTS || raw12 > 4095U) {
        return false;
    }
    /* Keep LUT strictly non-decreasing in raw12 */
    if (idx > 0U && raw12 < g_fsr_lut[finger][idx - 1U].raw12) {
        return false;
    }
    if ((idx + 1U) < FSR_LUT_POINTS && raw12 > g_fsr_lut[finger][idx + 1U].raw12) {
        return false;
    }
    g_fsr_lut[finger][idx].raw12 = raw12;
    g_fsr_lut[finger][idx].force_mn = force_mn;
    return true;
}

void adc_fsr_lut_get_point(uint8_t finger, uint8_t idx, fsr_lut_point_t *out) {
    if (!out || finger >= FSR_NUM_FINGERS || idx >= FSR_LUT_POINTS) {
        return;
    }
    *out = g_fsr_lut[finger][idx];
}

uint16_t adc_fsr_eval_force_mn(uint8_t finger, uint16_t raw12) {
    if (finger >= FSR_NUM_FINGERS) {
        return 0U;
    }
    const fsr_lut_point_t *lut = g_fsr_lut[finger];
    if (raw12 <= lut[0].raw12) {
        return lut[0].force_mn;
    }
    if (raw12 >= lut[FSR_LUT_POINTS - 1U].raw12) {
        return lut[FSR_LUT_POINTS - 1U].force_mn;
    }
    for (uint8_t i = 0; i < (FSR_LUT_POINTS - 1U); ++i) {
        uint16_t x0 = lut[i].raw12;
        uint16_t x1 = lut[i + 1U].raw12;
        if (raw12 >= x0 && raw12 <= x1) {
            if (x1 == x0) {
                return lut[i + 1U].force_mn;
            }
            int32_t dy = (int32_t)lut[i + 1U].force_mn - (int32_t)lut[i].force_mn;
            int32_t dx = (int32_t)x1 - (int32_t)x0;
            int32_t num = dy * (int32_t)(raw12 - x0);
            int32_t val = (int32_t)lut[i].force_mn + (num + (dx / 2)) / dx;
            if (val < 0) val = 0;
            if (val > 65535) val = 65535;
            return (uint16_t)val;
        }
    }
    return lut[FSR_LUT_POINTS - 1U].force_mn;
}

uint16_t adc_fsr_calc_vdda_mv(uint16_t vrefint_raw12, uint16_t vrefint_cal) {
    if (vrefint_raw12 == 0U) {
        return 0U;
    }
    /* Guard against erased/invalid factory cal word in unit tests or blank sim */
    uint32_t cal = (vrefint_cal >= 1200U && vrefint_cal <= 2200U) ? vrefint_cal : 1655U;
    uint32_t mv = (3000UL * cal + (vrefint_raw12 / 2U)) / vrefint_raw12;
    return (mv > 65535UL) ? 65535U : (uint16_t)mv;
}

uint16_t adc_fsr_calc_vbus_mv(uint16_t vbus_raw12, uint16_t vdda_mv) {
    uint32_t num = (uint32_t)vbus_raw12 * (uint32_t)vdda_mv * (uint32_t)VBUS_DIV_RATIO_NUM;
    uint32_t den = 4095UL * (uint32_t)VBUS_DIV_RATIO_DEN;
    return (uint16_t)((num + (den / 2UL)) / den);
}

int16_t adc_fsr_calc_temp_c_x10(uint16_t temp_raw12, uint16_t vdda_mv,
                                uint16_t ts_cal1, uint16_t ts_cal2) {
    if (ts_cal2 <= ts_cal1 || vdda_mv == 0U) {
        return 250; /* Fallback 25.0 C if cal bytes invalid */
    }
    /* Scale reading from actual VDDA back to factory 3.0 V calibration voltage */
    int32_t scaled = (int32_t)(((uint32_t)temp_raw12 * (uint32_t)vdda_mv + 1500UL) / 3000UL);
    int32_t num = (scaled - (int32_t)ts_cal1) * 1000; /* (130 - 30) * 10 = 1000 tenths degC */
    int32_t den = (int32_t)ts_cal2 - (int32_t)ts_cal1;
    int32_t temp_x10 = 300 + (num / den);
    if (temp_x10 < -400) temp_x10 = -400;
    if (temp_x10 > 1500) temp_x10 = 1500;
    return (int16_t)temp_x10;
}

void adc_fsr_process_dma_buffer(const uint16_t raw_buf[FSR_ADC1_NUM_CHANNELS],
                                uint32_t timestamp_us,
                                uint8_t contact_expected_mask,
                                fsr_frame_t *out) {
    /* Remap ADC1 scan order [IN1=F3, IN2=F4, IN3=F1, IN4=F2] -> finger order [F1, F2, F3, F4] */
    const uint16_t f_raw[FSR_NUM_FINGERS] = {
        raw_buf[ADC1_RANK_F1_THUMB],
        raw_buf[ADC1_RANK_F2_INDEX],
        raw_buf[ADC1_RANK_F3_MIDDLE],
        raw_buf[ADC1_RANK_F4_RING],
    };

    out->timestamp_us = timestamp_us;
    out->vbus_raw12 = raw_buf[ADC1_RANK_VBUS_DIV];
    out->vrefint_raw12 = raw_buf[ADC1_RANK_VREFINT];
    out->temp_raw12 = raw_buf[ADC1_RANK_TEMP];
    out->vdda_mv = adc_fsr_calc_vdda_mv(out->vrefint_raw12, stm32_read_vrefint_cal());
    out->vbus_mv = adc_fsr_calc_vbus_mv(out->vbus_raw12, out->vdda_mv);
    out->temp_c_x10 = adc_fsr_calc_temp_c_x10(out->temp_raw12, out->vdda_mv,
                                              stm32_read_ts_cal1(), stm32_read_ts_cal2());

    uint8_t short_m = 0U;
    uint8_t open_m = 0U;
    for (uint8_t i = 0; i < FSR_NUM_FINGERS; ++i) {
        uint16_t r = (f_raw[i] > 4095U) ? 4095U : f_raw[i];
        out->raw12[i] = r;
        out->scaled16[i] = (uint16_t)(r << 4); /* 0..65520 exact fsr_hand scale */
        out->force_mn[i] = adc_fsr_eval_force_mn(i, r);
        if (r > FSR_RAW12_SHORT_THRESH) {
            short_m |= (uint8_t)(1U << i);
        }
        if (((contact_expected_mask >> i) & 1U) != 0U && r <= FSR_RAW12_OPEN_THRESH) {
            open_m |= (uint8_t)(1U << i);
        }
    }
    out->short_mask = short_m;
    out->open_mask = open_m;
}

static void tim3_configure_rate(uint32_t rate_hz) {
    /* TIM3 runs at 170 MHz -> prescaler 169 gives 1 MHz tick -> ARR = (1e6 / rate_hz) - 1 */
    if (rate_hz < 1UL) rate_hz = 1UL;
    if (rate_hz > FSR_ADC1_SCAN_HZ_MAX) rate_hz = FSR_ADC1_SCAN_HZ_MAX;
    g_scan_rate_hz = rate_hz;

    uint32_t period_us = (1000000UL / rate_hz);
    if (period_us < 1000UL) period_us = 1000UL;

    TIM3->CR1 &= ~TIM_CR1_CEN;
    TIM3->PSC = BOARD_TIM2_PRESCALER; /* 1 MHz */
    TIM3->ARR = period_us - 1UL;
    TIM3->CR2 = TIM_CR2_MMS_UPDATE;   /* Update -> TRGO */
    TIM3->EGR = TIM_EGR_UG;
    TIM3->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;
}

void adc_fsr_init(uint32_t rate_hz, uint16_t osr) {
    adc_fsr_lut_reset_defaults();

    /* 1. Enable peripheral clocks: GPIOA, GPIOB, ADC12, DMA1, DMAMUX1, TIM3 */
    RCC->AHB1ENR |= RCC_AHB1ENR_DMA1EN | RCC_AHB1ENR_DMAMUX1EN;
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN | RCC_AHB2ENR_ADC12EN;
    RCC->APB1ENR1 |= RCC_APB1ENR1_TIM3EN;
    (void)RCC->AHB2ENR;

    /* 2. Configure analog pins: PA0..PA3 (F3, F4, F1, F2) and PB11 (VBUS_DIV).
     *    PA9/PA10 are intentionally left untouched.
     */
    const uint32_t pa_pins[4] = {
        FSR_F3_MIDDLE_PIN, FSR_F4_RING_PIN, FSR_F1_THUMB_PIN, FSR_F2_INDEX_PIN
    };
    for (uint32_t i = 0; i < 4UL; ++i) {
        gpio_set_mode(GPIOA, pa_pins[i], GPIO_MODER_ANALOG);
        gpio_set_pupd(GPIOA, pa_pins[i], GPIO_PUPD_NONE);
    }
    gpio_set_mode(VBUS_DIV_PORT, VBUS_DIV_PIN, GPIO_MODER_ANALOG);
    gpio_set_pupd(VBUS_DIV_PORT, VBUS_DIV_PIN, GPIO_PUPD_NONE);

    /* 3. ADC12 common config: synchronous HCLK/4 = 42.5 MHz + VREFINT + V_TS enabled */
    ADC12_COMMON->CCR = ADC_CCR_CKMODE_HCLK_DIV4 | ADC_CCR_VREFEN | ADC_CCR_VSENSESEL;

    /* 4. Exit deep power-down, enable ADC1 internal regulator, wait >= 20 us, calibrate */
    ADC1->CR = 0UL;
    ADC1->CR = ADC_CR_ADVREGEN;
    delay_us(25UL);

    ADC1->CR &= ~ADC_CR_ADCALDIF;
    ADC1->CR |= ADC_CR_ADCAL;
    WAIT_WHILE((ADC1->CR & ADC_CR_ADCAL) != 0UL);

    /* 5. Sample time = 247.5 cycles (0b110 = 5.82 us @ 42.5 MHz) on all 7 channels */
    adc1_set_channel_smp(FSR_F3_MIDDLE_ADC_CH, ADC_SMP_247C5);
    adc1_set_channel_smp(FSR_F4_RING_ADC_CH,   ADC_SMP_247C5);
    adc1_set_channel_smp(FSR_F1_THUMB_ADC_CH,  ADC_SMP_247C5);
    adc1_set_channel_smp(FSR_F2_INDEX_ADC_CH,  ADC_SMP_247C5);
    adc1_set_channel_smp(VBUS_DIV_ADC_CH,      ADC_SMP_247C5);
    adc1_set_channel_smp(ADC1_CH_VREFINT,      ADC_SMP_247C5);
    adc1_set_channel_smp(ADC1_CH_TEMP_SENSOR,  ADC_SMP_247C5);

    /* 6. Regular sequence (L = 6 -> 7 channels): IN1, IN2, IN3, IN4, IN14, IN18, IN16 */
    ADC1->SQR1 = ((FSR_ADC1_NUM_CHANNELS - 1UL) << 0)
               | ((uint32_t)FSR_F3_MIDDLE_ADC_CH << 6)
               | ((uint32_t)FSR_F4_RING_ADC_CH   << 12)
               | ((uint32_t)FSR_F1_THUMB_ADC_CH  << 18)
               | ((uint32_t)FSR_F2_INDEX_ADC_CH  << 24);
    ADC1->SQR2 = ((uint32_t)VBUS_DIV_ADC_CH      << 0)
               | ((uint32_t)ADC1_CH_VREFINT      << 6)
               | ((uint32_t)ADC1_CH_TEMP_SENSOR  << 12);

    /* 7. Circular DMA + TIM3_TRGO rising-edge external trigger + hardware oversampling */
    ADC1->CFGR = ADC_CFGR_DMAEN
               | ADC_CFGR_DMACFG_CIRC
               | ADC_CFGR_OVRMOD
               | ADC_CFGR_EXTSEL_TIM3_TRGO
               | ADC_CFGR_EXTEN_RISING;
    ADC1->CFGR2 = encode_cfgr2_osr(osr, &g_osr);

    /* 8. Configure DMA1_Channel1 <- DMAMUX1 ch0 = req 5 (ADC1) */
    DMA1_Channel1->CCR = 0UL;
    DMAMUX1_Ch(DMA_CH_ADC1_FSR_HEALTH - 1U)->CCR = DMAMUX_REQ_ADC1;
    DMA1_Channel1->CPAR = (uint32_t)(uintptr_t)&ADC1->DR;
    DMA1_Channel1->CMAR = (uint32_t)(uintptr_t)g_adc1_dma_buf;
    DMA1_Channel1->CNDTR = FSR_ADC1_NUM_CHANNELS;
    DMA1->IFCR = DMA_ISR_GIF(DMA_CH_ADC1_FSR_HEALTH);
    DMA1_Channel1->CCR = DMA_CCR_PL_HIGH
                       | DMA_CCR_MSIZE_16BIT
                       | DMA_CCR_PSIZE_16BIT
                       | DMA_CCR_MINC
                       | DMA_CCR_CIRC
                       | DMA_CCR_TCIE
                       | DMA_CCR_EN;

    nvic_set_priority(DMA1_Channel1_IRQn, 2U);
    nvic_enable_irq(DMA1_Channel1_IRQn);

    /* 9. Enable ADC1 and arm regular external trigger */
    ADC1->ISR = ADC_ISR_ADRDY;
    ADC1->CR |= ADC_CR_ADEN;
    WAIT_WHILE((ADC1->ISR & ADC_ISR_ADRDY) == 0UL);
    ADC1->CR |= ADC_CR_ADSTART;

    /* 10. Start TIM3 scan trigger */
    tim3_configure_rate(rate_hz);
}

uint32_t adc_fsr_set_rate(uint32_t rate_hz) {
    tim3_configure_rate(rate_hz);
    return g_scan_rate_hz;
}

uint16_t adc_fsr_set_oversample(uint16_t osr) {
    /* Safely stop regular conversions before updating CFGR2 */
    if ((ADC1->CR & ADC_CR_ADSTART) != 0UL) {
        ADC1->CR |= ADC_CR_ADSTP;
        WAIT_WHILE((ADC1->CR & ADC_CR_ADSTP) != 0UL);
    }
    ADC1->CFGR2 = encode_cfgr2_osr(osr, &g_osr);
    ADC1->CR |= ADC_CR_ADSTART;
    return g_osr;
}

uint32_t adc_fsr_get_rate(void) {
    return g_scan_rate_hz;
}

uint16_t adc_fsr_get_oversample(void) {
    return g_osr;
}

void adc_fsr_set_contact_expected_mask(uint8_t mask) {
    g_contact_expected_mask = (uint8_t)(mask & 0x0FU);
}

bool adc_fsr_get_latest(fsr_frame_t *out) {
    if (!g_frame_ready) {
        return false;
    }
    cpu_irq_disable();
    *out = g_latest_frame;
    g_frame_ready = 0U;
    cpu_irq_enable();
    return true;
}

void adc_fsr_peek_latest(fsr_frame_t *out) {
    cpu_irq_disable();
    *out = g_latest_frame;
    cpu_irq_enable();
}

void DMA1_Channel1_IRQHandler(void) {
    if ((DMA1->ISR & DMA_ISR_TCIF(DMA_CH_ADC1_FSR_HEALTH)) != 0UL) {
        DMA1->IFCR = DMA_ISR_GIF(DMA_CH_ADC1_FSR_HEALTH);
        uint16_t snap[FSR_ADC1_NUM_CHANNELS];
        for (uint32_t i = 0; i < FSR_ADC1_NUM_CHANNELS; ++i) {
            snap[i] = g_adc1_dma_buf[i];
        }
        g_frame_seq++;
        g_latest_frame.seq = g_frame_seq;
        adc_fsr_process_dma_buffer(snap, time_us(), g_contact_expected_mask, &g_latest_frame);
        g_frame_ready = 1U;
    }
}
