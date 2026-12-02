/**
 * @file imu_lsm6dsv.c
 * @brief Tier 2 — ST LSM6DSVETR / LSM6DSVQTR 6-Axis IMU driver.
 *
 * Verified EM & crash-sim rules from board_pins.h:
 *   - SPI1 @ 10.625 MHz (170 MHz / 16) with mandatory GPIO_SPEED_MEDIUM (0b01)
 *     on PA4 (CS), PA5 (SCK), PA6 (MISO), PA7 (MOSI) — NEVER VERY_HIGH!
 *   - DMA1_CH2 (DMAMUX1 req=10 SPI1_RX) & DMA1_CH3 (DMAMUX1 req=11 SPI1_TX)
 *   - INT1 (PF0 EXTI0, SYSCFG_EXTICR1 = 0x0055): 4.0 g, DUR=2 (<1 ms latch),
 *     sets D3 Red FAULT LED + emergency crash latch in < 5 us inside EXTI0_IRQHandler!
 */
#include "imu_lsm6dsv.h"
#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"

static imu_state_t g_imu;
static imu_bias_cal_t g_cal;
static volatile uint8_t g_spi_tx_buf[13];
static volatile uint8_t g_spi_rx_buf[13];

/* Goertzel state for 600 Hz center of 460-750 Hz loose-M2-screw PdM band */
static float g_goertzel_s1 = 0.0f;
static float g_goertzel_s2 = 0.0f;
static uint16_t g_goertzel_n = 0U;

static uint32_t isqrt_u64(uint64_t n) {
    uint64_t x = n;
    uint64_t y = (x + 1ULL) >> 1;
    while (y < x) {
        x = y;
        y = (x + (n / x)) >> 1;
    }
    return (uint32_t)x;
}

static inline void spi1_cs_low(void) {
    gpio_clear_pin(IMU_CS_PORT, IMU_CS_PIN);
}

static inline void spi1_cs_high(void) {
    gpio_set_pin(IMU_CS_PORT, IMU_CS_PIN);
}

static uint8_t spi1_xfer_byte(uint8_t b) {
#ifdef HOST_TEST
    (void)b;
    return 0U;
#else
    while ((SPI1->SR & SPI_SR_TXE) == 0UL) {}
    *(volatile uint8_t *)&SPI1->DR = b;
    while ((SPI1->SR & SPI_SR_RXNE) == 0UL) {}
    return *(volatile uint8_t *)&SPI1->DR;
#endif
}

static void spi1_burst_dma(uint8_t start_reg_read, uint8_t *rx_payload, uint16_t payload_len) {
    uint16_t total = (uint16_t)(payload_len + 1U);
    if (total > sizeof(g_spi_tx_buf)) {
        return;
    }
    g_spi_tx_buf[0] = (uint8_t)(start_reg_read | 0x80U);
    for (uint16_t i = 1U; i < total; ++i) {
        g_spi_tx_buf[i] = 0x00U;
    }

    /* Configure DMA1_CH2 (RX, DMAMUX1=10) and DMA1_CH3 (TX, DMAMUX1=11) */
    DMA1_Channel2->CCR = 0UL;
    DMA1_Channel3->CCR = 0UL;
    DMA1->IFCR = DMA_ISR_GIF(DMA_CH_SPI1_IMU_RX) | DMA_ISR_GIF(DMA_CH_SPI1_IMU_TX);

    DMA1_Channel2->CPAR = (uint32_t)(uintptr_t)&SPI1->DR;
    DMA1_Channel2->CMAR = (uint32_t)(uintptr_t)g_spi_rx_buf;
    DMA1_Channel2->CNDTR = total;

    DMA1_Channel3->CPAR = (uint32_t)(uintptr_t)&SPI1->DR;
    DMA1_Channel3->CMAR = (uint32_t)(uintptr_t)g_spi_tx_buf;
    DMA1_Channel3->CNDTR = total;

    spi1_cs_low();
    SPI1->CR2 |= SPI_CR2_RXDMAEN | SPI_CR2_TXDMAEN;

    DMA1_Channel2->CCR = DMA_CCR_PL_HIGH | DMA_CCR_MSIZE_8BIT | DMA_CCR_PSIZE_8BIT
                       | DMA_CCR_MINC | DMA_CCR_EN;
    DMA1_Channel3->CCR = DMA_CCR_PL_HIGH | DMA_CCR_MSIZE_8BIT | DMA_CCR_PSIZE_8BIT
                       | DMA_CCR_MINC | DMA_CCR_DIR | DMA_CCR_EN;

#ifndef HOST_TEST
    while ((DMA1->ISR & DMA_ISR_TCIF(DMA_CH_SPI1_IMU_RX)) == 0UL) {}
    while ((SPI1->SR & SPI_SR_BSY) != 0UL) {}
#endif

    DMA1_Channel2->CCR = 0UL;
    DMA1_Channel3->CCR = 0UL;
    SPI1->CR2 &= ~(SPI_CR2_RXDMAEN | SPI_CR2_TXDMAEN);
    spi1_cs_high();

    for (uint16_t i = 0U; i < payload_len; ++i) {
        rx_payload[i] = g_spi_rx_buf[i + 1U];
    }
}

uint8_t imu_read_reg(uint8_t reg) {
    spi1_cs_low();
    (void)spi1_xfer_byte((uint8_t)(reg | 0x80U));
    uint8_t val = spi1_xfer_byte(0x00U);
#ifndef HOST_TEST
    while ((SPI1->SR & SPI_SR_BSY) != 0UL) {}
#endif
    spi1_cs_high();
    return val;
}

void imu_write_reg(uint8_t reg, uint8_t val) {
    spi1_cs_low();
    (void)spi1_xfer_byte((uint8_t)(reg & 0x7FU));
    (void)spi1_xfer_byte(val);
#ifndef HOST_TEST
    while ((SPI1->SR & SPI_SR_BSY) != 0UL) {}
#endif
    spi1_cs_high();
}

void imu_lsm6dsv_init_bus(void) {
    /* 1. Enable peripheral clocks: GPIOA, GPIOF, SYSCFG, SPI1, DMA1, DMAMUX1 */
    RCC->AHB1ENR |= RCC_AHB1ENR_DMA1EN | RCC_AHB1ENR_DMAMUX1EN;
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOFEN;
    RCC->APB2ENR |= RCC_APB2ENR_SYSCFGEN | RCC_APB2ENR_SPI1EN;
    (void)RCC->APB2ENR;

    /* 2. SPI1 GPIOs (PA4..PA7) with MANDATORY GPIO_SPEED_MEDIUM (0b01) per openEMS rule! */
    spi1_cs_high();
    gpio_set_mode(IMU_CS_PORT, IMU_CS_PIN, GPIO_MODER_OUTPUT);
    gpio_set_speed(IMU_CS_PORT, IMU_CS_PIN, IMU_SPI_GPIO_OSPEEDR); /* 0b01 MEDIUM */
    gpio_set_pupd(IMU_CS_PORT, IMU_CS_PIN, GPIO_PUPD_NONE);        /* external 10k R17 PU */

    const uint32_t spi_pins[3] = { IMU_SCK_PIN, IMU_MISO_PIN, IMU_MOSI_PIN };
    for (uint32_t i = 0; i < 3UL; ++i) {
        gpio_set_af(GPIOA, spi_pins[i], IMU_SPI_AF);               /* AF5 = SPI1 */
        gpio_set_mode(GPIOA, spi_pins[i], GPIO_MODER_AF);
        gpio_set_speed(GPIOA, spi_pins[i], IMU_SPI_GPIO_OSPEEDR);  /* 0b01 MEDIUM */
        gpio_set_pupd(GPIOA, spi_pins[i], GPIO_PUPD_NONE);
    }

    /* 3. SPI1 @ 10.625 MHz (170 MHz / 16), Mode 3 (CPOL=1, CPHA=1), 8-bit FRXTH=1 */
    SPI1->CR1 = 0UL;
    SPI1->CR2 = SPI_CR2_DS_8BIT | SPI_CR2_FRXTH;
    SPI1->CR1 = SPI_CR1_MSTR | SPI_CR1_BR_DIV16 | SPI_CR1_CPOL | SPI_CR1_CPHA
              | SPI_CR1_SSM | SPI_CR1_SSI | SPI_CR1_SPE;

    /* 4. Route DMAMUX1 channels for SPI1_RX (ch1 = req 10) & SPI1_TX (ch2 = req 11) */
    DMAMUX1_Ch(DMA_CH_SPI1_IMU_RX - 1U)->CCR = DMAMUX_REQ_SPI1_RX;
    DMAMUX1_Ch(DMA_CH_SPI1_IMU_TX - 1U)->CCR = DMAMUX_REQ_SPI1_TX;

    /* 5. Configure PF0 (IMU_INT1 -> EXTI0) & PF1 (IMU_INT2 -> EXTI1) */
    gpio_set_mode(IMU_INT1_PORT, IMU_INT1_PIN, GPIO_MODER_INPUT);
    gpio_set_pupd(IMU_INT1_PORT, IMU_INT1_PIN, GPIO_PUPD_DOWN);
    gpio_set_mode(IMU_INT2_PORT, IMU_INT2_PIN, GPIO_MODER_INPUT);
    gpio_set_pupd(IMU_INT2_PORT, IMU_INT2_PIN, GPIO_PUPD_DOWN);

    /* SYSCFG_EXTICR1[7:0] = 0x55: EXTI0 = PF0 (0b0101), EXTI1 = PF1 (0b0101) */
    SYSCFG->EXTICR[0] = (SYSCFG->EXTICR[0] & ~0x00FFUL)
                      | ((uint32_t)IMU_INT1_SYSCFG_PORT_CODE << 0)
                      | ((uint32_t)IMU_INT2_SYSCFG_PORT_CODE << 4);

    /* Rising-edge trigger on EXTI0 & EXTI1; highest NVIC priority (0) for < 5 us crash latch */
    EXTI->RTSR1 |= (1UL << IMU_INT1_EXTI_LINE) | (1UL << IMU_INT2_EXTI_LINE);
    EXTI->FTSR1 &= ~((1UL << IMU_INT1_EXTI_LINE) | (1UL << IMU_INT2_EXTI_LINE));
    EXTI->PR1    = (1UL << IMU_INT1_EXTI_LINE) | (1UL << IMU_INT2_EXTI_LINE);
    EXTI->IMR1  |= (1UL << IMU_INT1_EXTI_LINE) | (1UL << IMU_INT2_EXTI_LINE);

    nvic_set_priority(EXTI0_IRQn, 0U);
    nvic_set_priority(EXTI1_IRQn, 1U);
    nvic_enable_irq(EXTI0_IRQn);
    nvic_enable_irq(EXTI1_IRQn);
}

bool imu_lsm6dsv_init(void) {
    /* Zero state */
    g_imu = (imu_state_t){0};
    imu_lsm6dsv_init_bus();

    delay_ms(10UL); /* LSM6DSV boot time */
    uint8_t who = imu_read_reg(LSM6DSV_REG_WHO_AM_I);
    g_imu.who_am_i = who;
    if (who != IMU_WHO_AM_I_LSM6DSV) {
        g_imu.present = false;
        return false;
    }
    g_imu.present = true;

    /* Software reset, then wait 2 ms */
    imu_write_reg(LSM6DSV_REG_CTRL3, 0x01U);
    delay_ms(2UL);

    /* Core config: BDU=1, IF_INC=1, +-16 g, +-4000 dps, 3840 Hz high-perf ODR */
    imu_write_reg(LSM6DSV_REG_CTRL3, LSM6DSV_VAL_CTRL3);
    imu_write_reg(LSM6DSV_REG_CTRL8, LSM6DSV_VAL_CTRL8_16G);
    imu_write_reg(LSM6DSV_REG_CTRL6, LSM6DSV_VAL_CTRL6_4000DPS);
    imu_write_reg(LSM6DSV_REG_CTRL1, LSM6DSV_VAL_CTRL1_3840HZ);
    imu_write_reg(LSM6DSV_REG_CTRL2, LSM6DSV_VAL_CTRL2_3840HZ);

    /* < 1 ms hardware crash wake-up interrupt on INT1 (PF0 EXTI0):
     *   - INACTIVITY_DUR = 0x40 -> WU_INACT_THS_W = 0b100 (125 mg/LSB)
     *   - WAKE_UP_THS    = 0x20 -> 32 * 125 mg = 4.000 g
     *   - WAKE_UP_DUR    = 0x40 -> DUR = 2 samples @ 3840 Hz = 0.52 ms < 1 ms
     *   - TAP_CFG0       = 0x11 -> high-pass slope filter + latched interrupt
     *   - MD1_CFG        = 0x20 -> route wake-up to INT1
     *   - FUNCTIONS_EN   = 0x80 -> enable basic interrupt engine
     */
    imu_write_reg(LSM6DSV_REG_INACTIVITY_DUR, LSM6DSV_VAL_INACT_DUR_125MG);
    imu_write_reg(LSM6DSV_REG_WAKE_UP_THS,    LSM6DSV_VAL_WAKE_UP_THS_4G);
    imu_write_reg(LSM6DSV_REG_WAKE_UP_DUR,    LSM6DSV_VAL_WAKE_UP_DUR_2);
    imu_write_reg(LSM6DSV_REG_TAP_CFG0,       LSM6DSV_VAL_TAP_CFG0_HP_LIR);
    imu_write_reg(LSM6DSV_REG_MD1_CFG,        LSM6DSV_VAL_MD1_CFG_INT1_WU);
    imu_write_reg(LSM6DSV_REG_FUNCTIONS_ENABLE, LSM6DSV_VAL_FUNC_EN_INT);

    /* Clear any power-up transient latch */
    (void)imu_read_reg(LSM6DSV_REG_WAKE_UP_SRC);
    imu_clear_crash_latch();
    return true;
}

void imu_cal_begin(imu_bias_cal_t *cal) {
    *cal = (imu_bias_cal_t){0};
    cal->active = true;
    cal->min_ax_mg =  1000000;
    cal->max_ax_mg = -1000000;
    cal->min_ay_mg =  1000000;
    cal->max_ay_mg = -1000000;
    cal->min_az_mg =  1000000;
    cal->max_az_mg = -1000000;
}

bool imu_cal_feed_raw(imu_bias_cal_t *cal,
                      int16_t ax, int16_t ay, int16_t az,
                      int16_t gx, int16_t gy, int16_t gz,
                      uint32_t dt_us) {
    if (!cal->active || cal->done) {
        return cal->done;
    }
    int32_t ax_mg = (int32_t)(((int64_t)ax * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL);
    int32_t ay_mg = (int32_t)(((int64_t)ay * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL);
    int32_t az_mg = (int32_t)(((int64_t)az * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL);

    int32_t gx_mdps = (int32_t)gx * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB;
    int32_t gy_mdps = (int32_t)gy * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB;
    int32_t gz_mdps = (int32_t)gz * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB;

    cal->sum_ax_mg   += ax_mg;
    cal->sum_ay_mg   += ay_mg;
    cal->sum_az_mg   += az_mg;
    cal->sum_gx_mdps += gx_mdps;
    cal->sum_gy_mdps += gy_mdps;
    cal->sum_gz_mdps += gz_mdps;

    if (ax_mg < cal->min_ax_mg) cal->min_ax_mg = ax_mg;
    if (ax_mg > cal->max_ax_mg) cal->max_ax_mg = ax_mg;
    if (ay_mg < cal->min_ay_mg) cal->min_ay_mg = ay_mg;
    if (ay_mg > cal->max_ay_mg) cal->max_ay_mg = ay_mg;
    if (az_mg < cal->min_az_mg) cal->min_az_mg = az_mg;
    if (az_mg > cal->max_az_mg) cal->max_az_mg = az_mg;

    cal->count++;
    cal->elapsed_us += dt_us;

    if (cal->elapsed_us >= IMU_CAL_DURATION_US && cal->count >= IMU_CAL_MIN_SAMPLES) {
        (void)imu_cal_finish(cal);
        return true;
    }
    return false;
}

bool imu_cal_finish(imu_bias_cal_t *cal) {
    cal->active = false;
    cal->done = true;
    if (cal->count < IMU_CAL_MIN_SAMPLES) {
        cal->valid = false;
        return false;
    }
    int32_t n = (int32_t)cal->count;
    int32_t mean_ax = (int32_t)(cal->sum_ax_mg / n);
    int32_t mean_ay = (int32_t)(cal->sum_ay_mg / n);
    int32_t mean_az = (int32_t)(cal->sum_az_mg / n);

    cal->gyro_bias_mdps[0] = (int32_t)(cal->sum_gx_mdps / n);
    cal->gyro_bias_mdps[1] = (int32_t)(cal->sum_gy_mdps / n);
    cal->gyro_bias_mdps[2] = (int32_t)(cal->sum_gz_mdps / n);

    uint64_t norm2 = (uint64_t)((int64_t)mean_ax * mean_ax
                              + (int64_t)mean_ay * mean_ay
                              + (int64_t)mean_az * mean_az);
    uint32_t norm = isqrt_u64(norm2);
    cal->mean_norm_mg = norm;

    /* Check stationary stability: peak-to-peak spread < 250 mg and |a| in 850..1150 mg */
    int32_t span_x = cal->max_ax_mg - cal->min_ax_mg;
    int32_t span_y = cal->max_ay_mg - cal->min_ay_mg;
    int32_t span_z = cal->max_az_mg - cal->min_az_mg;
    bool still_ok = (span_x < 250 && span_y < 250 && span_z < 250);
    bool grav_ok  = (norm >= 850UL && norm <= 1150UL);

    if (still_ok && grav_ok && norm > 0UL) {
        /* Compute residual accel trim relative to unit gravity vector (norm -> 1000 mg) */
        int32_t scale_err = (int32_t)norm - 1000;
        cal->accel_bias_mg[0] = (int32_t)(((int64_t)mean_ax * scale_err) / (int64_t)norm);
        cal->accel_bias_mg[1] = (int32_t)(((int64_t)mean_ay * scale_err) / (int64_t)norm);
        cal->accel_bias_mg[2] = (int32_t)(((int64_t)mean_az * scale_err) / (int64_t)norm);
        cal->valid = true;
    } else {
        cal->accel_bias_mg[0] = 0;
        cal->accel_bias_mg[1] = 0;
        cal->accel_bias_mg[2] = 0;
        cal->valid = false;
    }

    g_imu.cal_done = true;
    g_imu.cal_valid = cal->valid;
    for (int i = 0; i < 3; ++i) {
        g_imu.gyro_bias_mdps[i] = cal->gyro_bias_mdps[i];
        g_imu.accel_bias_mg[i]  = cal->accel_bias_mg[i];
    }
    return cal->valid;
}

void imu_apply_sample_raw(int16_t ax, int16_t ay, int16_t az,
                          int16_t gx, int16_t gy, int16_t gz,
                          uint32_t timestamp_us) {
    g_imu.timestamp_us = timestamp_us;
    g_imu.accel_raw[0] = ax;
    g_imu.accel_raw[1] = ay;
    g_imu.accel_raw[2] = az;
    g_imu.gyro_raw[0]  = gx;
    g_imu.gyro_raw[1]  = gy;
    g_imu.gyro_raw[2]  = gz;

    /* Log +-16 g saturation flag on hard impacts per board_pins.h */
    int32_t aax = (ax < 0) ? -(int32_t)ax : (int32_t)ax;
    int32_t aay = (ay < 0) ? -(int32_t)ay : (int32_t)ay;
    int32_t aaz = (az < 0) ? -(int32_t)az : (int32_t)az;
    if (aax >= (int32_t)IMU_ACCEL_SAT_ABS_RAW16 ||
        aay >= (int32_t)IMU_ACCEL_SAT_ABS_RAW16 ||
        aaz >= (int32_t)IMU_ACCEL_SAT_ABS_RAW16) {
        g_imu.accel_saturated = true;
    }

    int32_t ax_mg = (int32_t)(((int64_t)ax * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL) - g_imu.accel_bias_mg[0];
    int32_t ay_mg = (int32_t)(((int64_t)ay * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL) - g_imu.accel_bias_mg[1];
    int32_t az_mg = (int32_t)(((int64_t)az * LSM6DSV_ACCEL_UG_PER_LSB) / 1000LL) - g_imu.accel_bias_mg[2];

    g_imu.accel_mg[0] = ax_mg;
    g_imu.accel_mg[1] = ay_mg;
    g_imu.accel_mg[2] = az_mg;

    g_imu.gyro_mdps[0] = (int32_t)gx * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB - g_imu.gyro_bias_mdps[0];
    g_imu.gyro_mdps[1] = (int32_t)gy * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB - g_imu.gyro_bias_mdps[1];
    g_imu.gyro_mdps[2] = (int32_t)gz * (int32_t)LSM6DSV_GYRO_MDPS_PER_LSB - g_imu.gyro_bias_mdps[2];

    uint64_t norm2 = (uint64_t)((int64_t)ax_mg * ax_mg + (int64_t)ay_mg * ay_mg + (int64_t)az_mg * az_mg);
    g_imu.accel_norm_mg = isqrt_u64(norm2);

    /* Lightweight 600 Hz Goertzel monitor for 460-750 Hz loose-M2-screw PdM band */
    const float coeff = 1.1111405f; /* 2*cos(2*pi*600/3840) */
    float x = (float)(az_mg - 1000);
    float s0 = x + coeff * g_goertzel_s1 - g_goertzel_s2;
    g_goertzel_s2 = g_goertzel_s1;
    g_goertzel_s1 = s0;
    g_goertzel_n++;
    if (g_goertzel_n >= 64U) {
        float power = g_goertzel_s1 * g_goertzel_s1
                    + g_goertzel_s2 * g_goertzel_s2
                    - coeff * g_goertzel_s1 * g_goertzel_s2;
        if (power < 0.0f) power = 0.0f;
        g_imu.pdm_band_energy = (uint32_t)(power / 4096.0f);
        g_goertzel_s1 = 0.0f;
        g_goertzel_s2 = 0.0f;
        g_goertzel_n = 0U;
    }
}

bool imu_lsm6dsv_read_sample(void) {
    if (!g_imu.present) {
        return false;
    }
    uint8_t raw[12];
    spi1_burst_dma(LSM6DSV_REG_OUTX_L_G, raw, 12U);

    int16_t gx = (int16_t)((uint16_t)raw[0]  | ((uint16_t)raw[1]  << 8));
    int16_t gy = (int16_t)((uint16_t)raw[2]  | ((uint16_t)raw[3]  << 8));
    int16_t gz = (int16_t)((uint16_t)raw[4]  | ((uint16_t)raw[5]  << 8));
    int16_t ax = (int16_t)((uint16_t)raw[6]  | ((uint16_t)raw[7]  << 8));
    int16_t ay = (int16_t)((uint16_t)raw[8]  | ((uint16_t)raw[9]  << 8));
    int16_t az = (int16_t)((uint16_t)raw[10] | ((uint16_t)raw[11] << 8));

    imu_apply_sample_raw(ax, ay, az, gx, gy, gz, time_us());
    return true;
}

bool imu_lsm6dsv_calibrate_stationary_1s(void) {
    if (!g_imu.present) {
        return false;
    }
    imu_cal_begin(&g_cal);
    uint32_t last_us = time_us();
    while (!g_cal.done) {
        delay_us(2000UL); /* 500 Hz sampling -> 500 samples over 1.000 s */
        uint32_t now_us = time_us();
        uint32_t dt = now_us - last_us;
        last_us = now_us;

        uint8_t raw[12];
        spi1_burst_dma(LSM6DSV_REG_OUTX_L_G, raw, 12U);
        int16_t gx = (int16_t)((uint16_t)raw[0]  | ((uint16_t)raw[1]  << 8));
        int16_t gy = (int16_t)((uint16_t)raw[2]  | ((uint16_t)raw[3]  << 8));
        int16_t gz = (int16_t)((uint16_t)raw[4]  | ((uint16_t)raw[5]  << 8));
        int16_t ax = (int16_t)((uint16_t)raw[6]  | ((uint16_t)raw[7]  << 8));
        int16_t ay = (int16_t)((uint16_t)raw[8]  | ((uint16_t)raw[9]  << 8));
        int16_t az = (int16_t)((uint16_t)raw[10] | ((uint16_t)raw[11] << 8));

        (void)imu_cal_feed_raw(&g_cal, ax, ay, az, gx, gy, gz, dt);
        imu_apply_sample_raw(ax, ay, az, gx, gy, gz, now_us);
    }
    return g_cal.valid;
}

bool imu_is_crash_latched(void) {
    return g_imu.crash_latched;
}

uint32_t imu_get_crash_count(void) {
    return g_imu.crash_count;
}

uint32_t imu_get_crash_time_us(void) {
    return g_imu.crash_time_us;
}

void imu_clear_crash_latch(void) {
    cpu_irq_disable();
    g_imu.crash_latched = false;
    g_imu.accel_saturated = false;
    led_fault_set(false);
    cpu_irq_enable();
    if (g_imu.present) {
        g_imu.last_wake_src = imu_read_reg(LSM6DSV_REG_WAKE_UP_SRC);
    }
}

void imu_get_state(imu_state_t *out) {
    cpu_irq_disable();
    *out = g_imu;
    cpu_irq_enable();
}

/* Highest-priority ISR: < 5 us hardware crash stop latch (literally ~10 instructions!) */
void EXTI0_IRQHandler(void) {
    if ((EXTI->PR1 & (1UL << IMU_INT1_EXTI_LINE)) != 0UL) {
        /* Immediately drive D3 Red FAULT LED HIGH via atomic BSRR */
        LED_FAULT_PORT->BSRR = (1UL << LED_FAULT_PIN);
        g_imu.crash_latched = true;
        g_imu.crash_time_us = TIM2->CNT;
        g_imu.crash_count++;
        EXTI->PR1 = (1UL << IMU_INT1_EXTI_LINE);
    }
}

void EXTI1_IRQHandler(void) {
    if ((EXTI->PR1 & (1UL << IMU_INT2_EXTI_LINE)) != 0UL) {
        EXTI->PR1 = (1UL << IMU_INT2_EXTI_LINE);
    }
}
