/**
 * @file imu_lsm6dsv.h
 * @brief Tier 2 — ST LSM6DSVETR / LSM6DSVQTR 6-Axis IMU over SPI1 (10.625 MHz,
 *        GPIO_SPEED_MEDIUM), DMA1_CH2/CH3 (DMAMUX1 10/11), <1 ms hardware crash
 *        interrupt latch on INT1 (PF0 EXTI0, 4.0 g, DUR=2), and 1 s stationary
 *        startup accel/gyro bias calibration.
 */
#ifndef PICKER_IMU_LSM6DSV_H
#define PICKER_IMU_LSM6DSV_H

#include <stdint.h>
#include <stdbool.h>

/* Verified ST DS13476 Rev 5 (LSM6DSV) register addresses */
#define LSM6DSV_REG_INT1_CTRL           0x0DU
#define LSM6DSV_REG_INT2_CTRL           0x0EU
#define LSM6DSV_REG_WHO_AM_I            0x0FU
#define LSM6DSV_REG_CTRL1               0x10U
#define LSM6DSV_REG_CTRL2               0x11U
#define LSM6DSV_REG_CTRL3               0x12U
#define LSM6DSV_REG_CTRL6               0x15U
#define LSM6DSV_REG_CTRL8               0x17U
#define LSM6DSV_REG_STATUS_REG          0x1EU
#define LSM6DSV_REG_OUT_TEMP_L          0x20U
#define LSM6DSV_REG_OUTX_L_G            0x22U
#define LSM6DSV_REG_OUTX_L_A            0x28U
#define LSM6DSV_REG_WAKE_UP_SRC         0x45U
#define LSM6DSV_REG_FUNCTIONS_ENABLE    0x50U
#define LSM6DSV_REG_INACTIVITY_DUR      0x54U
#define LSM6DSV_REG_TAP_CFG0            0x56U
#define LSM6DSV_REG_WAKE_UP_THS         0x5BU
#define LSM6DSV_REG_WAKE_UP_DUR         0x5CU
#define LSM6DSV_REG_MD1_CFG             0x5EU
#define LSM6DSV_REG_MD2_CFG             0x5FU

/* Exact verified register values for Rev-B crash & PdM config:
 *   - CTRL3 = 0x44: BDU=1, IF_INC=1
 *   - CTRL8 = 0x03: FS_XL = +-16 g (0.488 mg/LSB)
 *   - CTRL6 = 0x0C: FS_G  = +-4000 dps (140 mdps/LSB)
 *   - CTRL1 = 0x0B: ODR_XL = 3840 Hz high-perf (0.260 ms/sample -> DUR=2 = 0.52 ms < 1 ms)
 *   - CTRL2 = 0x0B: ODR_G  = 3840 Hz high-perf
 *   - INACTIVITY_DUR = 0x40: WU_INACT_THS_W = 0b100 (125 mg/LSB!)
 *   - WAKE_UP_THS    = 0x20: WK_THS = 32 -> 32 * 125 mg = 4000 mg = 4.0 g!
 *   - WAKE_UP_DUR    = 0x40: WAKE_DUR = 2 samples (bits [6:5] = 0b10)
 *   - TAP_CFG0       = 0x11: SLOPE_FDS=1 (HP slope filter, ignores static 1g) | LIR=1
 *   - MD1_CFG        = 0x20: INT1_WU = 1 (route wake-up impact to PF0 EXTI0)
 *   - FUNCTIONS_EN   = 0x80: INTERRUPTS_ENABLE = 1
 */
#define LSM6DSV_VAL_CTRL3               0x44U
#define LSM6DSV_VAL_CTRL8_16G           0x03U
#define LSM6DSV_VAL_CTRL6_4000DPS       0x0CU
#define LSM6DSV_VAL_CTRL1_3840HZ        0x0BU
#define LSM6DSV_VAL_CTRL2_3840HZ        0x0BU
#define LSM6DSV_VAL_INACT_DUR_125MG     0x40U
#define LSM6DSV_VAL_WAKE_UP_THS_4G      0x20U
#define LSM6DSV_VAL_WAKE_UP_DUR_2       0x40U
#define LSM6DSV_VAL_TAP_CFG0_HP_LIR     0x11U
#define LSM6DSV_VAL_MD1_CFG_INT1_WU     0x20U
#define LSM6DSV_VAL_FUNC_EN_INT         0x80U

/* Sensitivities (DS13476 Table 3): +-16 g = 0.488 mg/LSB, +-4000 dps = 140 mdps/LSB */
#define LSM6DSV_ACCEL_UG_PER_LSB        488L    /* 0.488 mg/LSB = 488 ug/LSB */
#define LSM6DSV_GYRO_MDPS_PER_LSB       140L    /* 140 mdps/LSB */

/* Startup stationary calibration duration */
#define IMU_CAL_DURATION_US             1000000UL
#define IMU_CAL_MIN_SAMPLES             100U

typedef struct {
    bool     present;
    uint8_t  who_am_i;
    uint32_t timestamp_us;
    int16_t  accel_raw[3];
    int16_t  gyro_raw[3];
    int32_t  accel_mg[3];       /* Bias-trimmed accel in mg */
    int32_t  gyro_mdps[3];      /* Bias-subtracted gyro in mdps */
    uint32_t accel_norm_mg;     /* |a| in mg (stationary ~1000 mg) */
    bool     accel_saturated;   /* |raw16| >= 32760 on any axis */
    bool     crash_latched;     /* Latched in <5 us inside EXTI0_IRQHandler */
    uint32_t crash_time_us;
    uint32_t crash_count;
    uint8_t  last_wake_src;
    bool     cal_done;
    bool     cal_valid;
    int32_t  gyro_bias_mdps[3];
    int32_t  accel_bias_mg[3];  /* Residual bias relative to 1.000 g stationary vector */
    uint32_t pdm_band_energy;   /* 460-750 Hz loose-M2-screw band energy metric */
} imu_state_t;

typedef struct {
    bool     active;
    bool     done;
    bool     valid;
    uint32_t elapsed_us;
    uint32_t count;
    int64_t  sum_ax_mg;
    int64_t  sum_ay_mg;
    int64_t  sum_az_mg;
    int64_t  sum_gx_mdps;
    int64_t  sum_gy_mdps;
    int64_t  sum_gz_mdps;
    int32_t  min_ax_mg;
    int32_t  max_ax_mg;
    int32_t  min_ay_mg;
    int32_t  max_ay_mg;
    int32_t  min_az_mg;
    int32_t  max_az_mg;
    int32_t  gyro_bias_mdps[3];
    int32_t  accel_bias_mg[3];
    uint32_t mean_norm_mg;
} imu_bias_cal_t;

/* Configure SPI1 (10.625 MHz, MEDIUM slew), DMA1_CH2/CH3, PF0/PF1 EXTI0/EXTI1. */
void imu_lsm6dsv_init_bus(void);

/* Full IMU init: init bus, verify WHO_AM_I == 0x70, configure +-16g/+-4000dps & INT1 4g DUR=2. */
bool imu_lsm6dsv_init(void);

/* Read single 6-axis sample (gyro + accel) over SPI1 (uses DMA1_CH2/CH3 on target). */
bool imu_lsm6dsv_read_sample(void);

/* Run blocking 1-second stationary startup accel/gyro bias calibration. */
bool imu_lsm6dsv_calibrate_stationary_1s(void);

/* Pure incremental calibration & crash-latch helpers (directly unit-tested). */
void imu_cal_begin(imu_bias_cal_t *cal);
bool imu_cal_feed_raw(imu_bias_cal_t *cal,
                      int16_t ax, int16_t ay, int16_t az,
                      int16_t gx, int16_t gy, int16_t gz,
                      uint32_t dt_us);
bool imu_cal_finish(imu_bias_cal_t *cal);
void imu_apply_sample_raw(int16_t ax, int16_t ay, int16_t az,
                          int16_t gx, int16_t gy, int16_t gz,
                          uint32_t timestamp_us);

/* Crash-latch state machine API. */
bool imu_is_crash_latched(void);
uint32_t imu_get_crash_count(void);
uint32_t imu_get_crash_time_us(void);
void imu_clear_crash_latch(void);
void imu_get_state(imu_state_t *out);

/* Low-level register read/write (also exposed for bring-up diagnostics). */
uint8_t imu_read_reg(uint8_t reg);
void    imu_write_reg(uint8_t reg, uint8_t val);

#endif /* PICKER_IMU_LSM6DSV_H */
