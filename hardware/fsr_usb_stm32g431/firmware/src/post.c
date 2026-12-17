/**
 * @file post.c
 * @brief Automatic Day-1 Power-On Self-Test (POST) and LED diagnostic patterns.
 */
#include "post.h"
#include "board_pins.h"
#include "clocks.h"

static int32_t i32_abs(int32_t v) { return (v < 0) ? -v : v; }

void post_evaluate(const fsr_frame_t *fsr,
                   const imu_state_t *imu,
                   const mic_stats_t *mic,
                   const i2c_scan_result_t *i2c,
                   uint32_t uptime_us,
                   post_report_t *out) {
    out->fsr = *fsr;
    out->imu = *imu;
    out->mic = *mic;
    out->i2c = *i2c;
    out->uptime_us = uptime_us;

    uint8_t fail = 0U;

    /* 1. +3V3 rail (VREFINT-derived): 3.15..3.45 V */
    if (fsr->vdda_mv < 3150U || fsr->vdda_mv > 3450U) {
        fail |= POST_FAIL_VDDA;
    }

    /* 2. VBUS rail (2x VBUS_DIV): 4.60..5.40 V */
    if (fsr->vbus_mv < 4600U || fsr->vbus_mv > 5400U) {
        fail |= POST_FAIL_VBUS;
    }

    /* 3. U3 LSM6DSVETR: WHO_AM_I == 0x70, stationary |a| ~ 1.00 +- 0.10 g, |gyro_bias| < 5 dps */
    bool imu_ok = imu->present
               && (imu->who_am_i == IMU_WHO_AM_I_LSM6DSV)
               && (imu->accel_norm_mg >= 900UL && imu->accel_norm_mg <= 1100UL)
               && (i32_abs(imu->gyro_bias_mdps[0]) < 5000)
               && (i32_abs(imu->gyro_bias_mdps[1]) < 5000)
               && (i32_abs(imu->gyro_bias_mdps[2]) < 5000);
    if (!imu_ok) {
        fail |= POST_FAIL_IMU;
    }

    /* 4. J1-J4 FSR400B channels: zero FAULT_FSR_SHORT (> 4000 raw12) */
    if (fsr->short_mask != 0U) {
        fail |= POST_FAIL_FSR_SHORT;
    }

    /* 5. MK1 ZTS6216 + OPAMP3: alive (>0 LSB), not railed (<1500 LSB), mid-rail DC (1.0..2.3 V) */
    bool mic_ok = (mic->rms_lsb > 0U)
               && (mic->rms_lsb < 1500U)
               && (mic->dc_mean_lsb >= 1200U && mic->dc_mean_lsb <= 2900U)
               && !mic->clipped;
    if (!mic_ok) {
        fail |= POST_FAIL_MIC;
    }

    /* 6. J6 Qwiic I2C1 bus idle pull-up health */
    if (!i2c->bus_idle_ok) {
        fail |= POST_FAIL_I2C;
    }

    out->fail_mask = fail;
    out->pass = (fail == 0U);

    if (out->pass) {
        out->led_error_code = 0U;
    } else if ((fail & (POST_FAIL_VDDA | POST_FAIL_VBUS)) != 0U) {
        out->led_error_code = 1U;
    } else if ((fail & POST_FAIL_IMU) != 0U) {
        out->led_error_code = 2U;
    } else if ((fail & POST_FAIL_FSR_SHORT) != 0U) {
        out->led_error_code = 3U;
    } else if ((fail & POST_FAIL_MIC) != 0U) {
        out->led_error_code = 4U;
    } else {
        out->led_error_code = 5U;
    }
}

static i2c_scan_result_t g_i2c_cache;
static bool              g_i2c_cache_valid = false;

void post_cache_i2c(const i2c_scan_result_t *res) {
    g_i2c_cache = *res;
    g_i2c_cache_valid = true;
}

void post_run_live(post_report_t *out) {
    fsr_frame_t fsr;
    imu_state_t imu;
    mic_stats_t mic;
    i2c_scan_result_t i2c;

    /* Grab a fresh IMU sample if present */
    (void)imu_lsm6dsv_read_sample();
    adc_fsr_peek_latest(&fsr);
    imu_get_state(&imu);
    mic_audio_get_stats(&mic);
    i2c_qwiic_scan(&i2c);
    post_cache_i2c(&i2c);

    post_evaluate(&fsr, &imu, &mic, &i2c, time_us(), out);
}

void post_run_status(post_report_t *out) {
    if (!g_i2c_cache_valid) {
        post_run_live(out);
        return;
    }
    fsr_frame_t fsr;
    imu_state_t imu;
    mic_stats_t mic;
    i2c_scan_result_t i2c = g_i2c_cache;

    (void)imu_lsm6dsv_read_sample();
    adc_fsr_peek_latest(&fsr);
    imu_get_state(&imu);
    mic_audio_get_stats(&mic);
    i2c.bus_idle_ok = i2c_qwiic_bus_idle_ok();
    if (!i2c.bus_idle_ok) {
        i2c.count = 0U;
    }

    post_evaluate(&fsr, &imu, &mic, &i2c, time_us(), out);
}

void post_blink_boot_pattern(const post_report_t *rep) {
    if (rep->pass) {
        led_fault_set(false);
        for (uint8_t i = 0U; i < 3U; ++i) {
            led_stat_set(true);
            delay_ms(90UL);
            led_stat_set(false);
            delay_ms(90UL);
        }
    } else {
        led_stat_set(false);
        for (uint8_t i = 0U; i < rep->led_error_code; ++i) {
            led_fault_set(true);
            delay_ms(180UL);
            led_fault_set(false);
            delay_ms(180UL);
        }
    }
}
