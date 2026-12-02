/**
 * @file mic_audio.h
 * @brief Tier 3 — ZTS6216 Top-Port Analog MEMS Mic -> OPAMP3 Inverting PGA
 *        (-15x / -31x / -63x, OPAINTOEN=1 -> ADC2_IN18) -> 256 kSPS circular DMA
 *        (DMA1_CH4, DMAMUX1=36) -> 129-tap 12 kHz Blackman 8x decimation FIR -> 32 kHz.
 */
#ifndef PICKER_MIC_AUDIO_H
#define PICKER_MIC_AUDIO_H

#include <stdint.h>
#include <stdbool.h>
#include "board_pins.h"

/* Ping-pong DMA buffer: 256 halfwords = 128 samples per half (0.5 ms @ 256 kSPS -> 16 @ 32 kHz) */
#define MIC_DMA_HALF_SAMPLES    128U
#define MIC_DMA_BUF_SAMPLES     (MIC_DMA_HALF_SAMPLES * 2U)
#define MIC_DECIM_OUT_PER_HALF  (MIC_DMA_HALF_SAMPLES / MIC_FIR_DECIM_FACTOR) /* 16 samples */

typedef struct {
    int8_t   gain_x;            /* -15, -31, or -63 */
    uint8_t  pga_gain_code;     /* RM0440 OPAMP3_CSR PGA_GAIN[4:0] (0x0B / 0x0C / 0x0D) */
    uint16_t dc_mean_lsb;       /* Measured DC midpoint (~2048 for 1.65 V) */
    uint16_t rms_lsb;           /* Real-time 32 kHz AC RMS floor in 12-bit LSBs */
    uint16_t band_rms_lsb;      /* Real-time 1-6 kHz PdM whine band RMS metric */
    uint16_t peak_abs_lsb;      /* Peak absolute AC excursion (clip detect) */
    uint32_t blocks_processed;
    bool     clipped;
} mic_stats_t;

typedef struct {
    float    hist[MIC_FIR_TAPS];
    uint16_t hist_pos;
    float    dc_ema;
    float    rms_acc;
    float    g2k_s1;
    float    g2k_s2;
    float    g4k_s1;
    float    g4k_s2;
    uint16_t stat_count;
    float    peak_abs;
} mic_fir_state_t;

/* Compute exact RM0440 OPAMP3_CSR register value for inverting PGA -> internal ADC2_IN18. */
uint32_t mic_opamp3_build_csr(uint8_t pga_gain_code);

/* Initialize OPAMP3 + ADC2 (256 kSPS via TIM6_TRGO) + DMA1_CH4 (DMAMUX1=36). */
void mic_audio_init(int8_t initial_gain_x);

/* Switch OPAMP3 inverting PGA gain live: -15 (15), -31 (31), or -63 (63). */
bool mic_audio_set_gain(int8_t gain_x);
int8_t mic_audio_get_gain(void);

/* Read latest audio RMS / band energy / DC stats. */
void mic_audio_get_stats(mic_stats_t *out);

/* Pure 129-tap 12 kHz Blackman 8x decimation FIR core (directly unit-tested!). */
void     mic_fir_reset(mic_fir_state_t *st);
uint16_t mic_fir_process_block(mic_fir_state_t *st,
                               const uint16_t *in_256k,
                               uint16_t in_len,
                               float *out_32k,
                               uint16_t max_out);
/* Direct single-tap coefficient getter (0..128) for exact frequency response unit tests. */
float    mic_fir_get_coeff(uint16_t tap_idx);

#endif /* PICKER_MIC_AUDIO_H */
