/**
 * @file adc_fsr.h
 * @brief Tier 1 (4x FSR400B) & Tier 4 (VBUS/2, VREFINT, V_TS) ADC1 + DMA1_CH1
 *        acquisition, fault detection, and per-finger piecewise-linear LUT calibration.
 */
#ifndef PICKER_ADC_FSR_H
#define PICKER_ADC_FSR_H

#include <stdint.h>
#include <stdbool.h>

#define FSR_NUM_FINGERS         4U
#define FSR_ADC1_NUM_CHANNELS   7U      /* IN1..IN4, IN14 (VBUS/2), IN18 (VREFINT), IN16 (V_TS) */
#define FSR_LUT_POINTS          8U
#define FSR_FULL_SCALE_16B      65520U  /* fsr_hand protocol full scale = 4095 * 16 */

/* DMA buffer indices matching ADC1 regular scan order (IN1..IN4, IN14, IN18, IN16) */
typedef enum {
    ADC1_RANK_F3_MIDDLE = 0,    /* ADC1_IN1 (PA0, J3) */
    ADC1_RANK_F4_RING   = 1,    /* ADC1_IN2 (PA1, J4) */
    ADC1_RANK_F1_THUMB  = 2,    /* ADC1_IN3 (PA2, J1) */
    ADC1_RANK_F2_INDEX  = 3,    /* ADC1_IN4 (PA3, J2) */
    ADC1_RANK_VBUS_DIV  = 4,    /* ADC1_IN14 (PB11) */
    ADC1_RANK_VREFINT   = 5,    /* ADC1_IN18 (internal 1.212 V) */
    ADC1_RANK_TEMP      = 6     /* ADC1_IN16 (internal die temp V_TS) */
} adc1_rank_t;

typedef struct {
    uint16_t raw12;             /* 12-bit averaged ADC code (0..4095) */
    uint16_t force_mn;          /* Force in millinewtons (1000 mN = 1.000 N ~ 102 g) */
} fsr_lut_point_t;

typedef struct {
    uint32_t seq;
    uint32_t timestamp_us;
    uint16_t raw12[FSR_NUM_FINGERS];        /* Ordered [F1_Thumb, F2_Index, F3_Middle, F4_Ring] */
    uint16_t scaled16[FSR_NUM_FINGERS];     /* Ordered [F1..F4], 0..65520 for fsr_hand protocol */
    uint16_t force_mn[FSR_NUM_FINGERS];     /* Calibrated force in mN [F1..F4] */
    uint16_t vbus_raw12;
    uint16_t vrefint_raw12;
    uint16_t temp_raw12;
    uint16_t vdda_mv;                       /* VREFINT-derived VDDA in mV */
    uint16_t vbus_mv;                       /* VBUS in mV (2x VBUS_DIV) */
    int16_t  temp_c_x10;                    /* Die temperature in 0.1 degC */
    uint8_t  short_mask;                    /* Bit i: finger i+1 > FSR_RAW12_SHORT_THRESH */
    uint8_t  open_mask;                     /* Bit i: finger i+1 <= OPEN_THRESH under contact */
} fsr_frame_t;

/* Initialize ADC1 + DMA1_CH1 (DMAMUX1=5) + TIM3_TRGO timer trigger (default 500 Hz, 4x OSR). */
void adc_fsr_init(uint32_t rate_hz, uint16_t osr);

/* Dynamically update TIM3 scan rate (1..1000 Hz) and hardware oversampling (1..256, pow2). */
uint32_t adc_fsr_set_rate(uint32_t rate_hz);
uint16_t adc_fsr_set_oversample(uint16_t osr);
uint32_t adc_fsr_get_rate(void);
uint16_t adc_fsr_get_oversample(void);

/* Pure processing core (called from DMA1_Channel1_IRQHandler & unit tests). */
void adc_fsr_process_dma_buffer(const uint16_t raw_buf[FSR_ADC1_NUM_CHANNELS],
                                uint32_t timestamp_us,
                                uint8_t contact_expected_mask,
                                fsr_frame_t *out);

/* Copy latest completed ADC1 frame; returns true if a new frame arrived since last read. */
bool adc_fsr_get_latest(fsr_frame_t *out);
void adc_fsr_peek_latest(fsr_frame_t *out);

/* Tell fault detector which fingers are commanded to make contact (for FAULT_FSR_OPEN). */
void adc_fsr_set_contact_expected_mask(uint8_t mask);

/* Per-finger piecewise-linear LUT calibration API. */
void adc_fsr_lut_reset_defaults(void);
bool adc_fsr_lut_set_point(uint8_t finger, uint8_t idx, uint16_t raw12, uint16_t force_mn);
void adc_fsr_lut_get_point(uint8_t finger, uint8_t idx, fsr_lut_point_t *out);
uint16_t adc_fsr_eval_force_mn(uint8_t finger, uint16_t raw12);

/* Pure rail/temperature math helpers (directly unit-tested). */
uint16_t adc_fsr_calc_vdda_mv(uint16_t vrefint_raw12, uint16_t vrefint_cal);
uint16_t adc_fsr_calc_vbus_mv(uint16_t vbus_raw12, uint16_t vdda_mv);
int16_t  adc_fsr_calc_temp_c_x10(uint16_t temp_raw12, uint16_t vdda_mv,
                                 uint16_t ts_cal1, uint16_t ts_cal2);

#endif /* PICKER_ADC_FSR_H */
