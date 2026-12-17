/**
 * @file post.h
 * @brief Automatic Day-1 Power-On Self-Test (POST) and D2/D3 LED blink diagnostics.
 */
#ifndef PICKER_POST_H
#define PICKER_POST_H

#include <stdint.h>
#include <stdbool.h>
#include "adc_fsr.h"
#include "imu_lsm6dsv.h"
#include "mic_audio.h"
#include "i2c_qwiic.h"

/* POST failure reason bitmask */
#define POST_FAIL_VDDA      (1U << 0)   /* +3V3 outside 3.15..3.45 V */
#define POST_FAIL_VBUS      (1U << 1)   /* VBUS outside 4.60..5.40 V */
#define POST_FAIL_IMU       (1U << 2)   /* WHO_AM_I != 0x70 or stationary check fail */
#define POST_FAIL_FSR_SHORT (1U << 3)   /* Any finger > 4000 raw12 */
#define POST_FAIL_MIC       (1U << 4)   /* Mic railed/dead (rms==0 or >=1500 or DC off) */
#define POST_FAIL_I2C       (1U << 5)   /* J6 Qwiic I2C1 bus stuck LOW */

typedef struct {
    bool              pass;
    uint8_t           fail_mask;
    uint8_t           led_error_code;   /* 0=PASS, 1=rail, 2=IMU, 3=FSR, 4=mic, 5=I2C */
    fsr_frame_t       fsr;
    imu_state_t       imu;
    mic_stats_t       mic;
    i2c_scan_result_t i2c;
    uint32_t          uptime_us;
} post_report_t;

/* Pure evaluator (directly unit-tested on synthetic nominal + fault snapshots!). */
void post_evaluate(const fsr_frame_t *fsr,
                   const imu_state_t *imu,
                   const mic_stats_t *mic,
                   const i2c_scan_result_t *i2c,
                   uint32_t uptime_us,
                   post_report_t *out);

/* Collect live snapshots from all 4 hardware tiers & evaluate POST (full J6 I2C scan, ~18 ms). */
void post_run_live(post_report_t *out);

/* Same as post_run_live but reuses the last J6 I2C scan (only re-reads bus idle state), so the
 * host can poll STATUS while streaming without stalling the 500 Hz telemetry loop. */
void post_run_status(post_report_t *out);

/* Record a fresh J6 I2C scan (e.g. from the I2C_SCAN command) for later STATUS reports. */
void post_cache_i2c(const i2c_scan_result_t *res);

/* Blink D2 Green (3x PASS) or D3 Red (1..5 error code) on boot. */
void post_blink_boot_pattern(const post_report_t *rep);

#endif /* PICKER_POST_H */
