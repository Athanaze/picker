/**
 * @file i2c_qwiic.c
 * @brief J6 Qwiic I2C1 (PA15 SCL AF4, PB7 SDA AF4) @ 100 kHz from HSI16.
 *
 * Note: Per board_pins.h, STM32G431 does NOT map I2C1_SCL on PB6; PA15 (AF4)
 * and PB7 (AF4) are used with populated 4.7 kOhm pull-ups R21/R22.
 */
#include "i2c_qwiic.h"
#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"

/* Exact ST RM0440 / CubeMX 100 kHz standard-mode timing for f_I2CCLK = 16 MHz (HSI16):
 * PRESC=3 (4 MHz -> t_presc=250 ns), SCLDEL=4, SDADEL=2, SCLH=0x0F (4.0 us), SCLL=0x13 (5.0 us).
 */
#define I2C1_TIMING_100KHZ_HSI16    0x30420F13UL

void i2c_qwiic_init(void) {
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN;
    RCC->APB1ENR1 |= RCC_APB1ENR1_I2C1EN;
    (void)RCC->APB1ENR1;

    /* Configure PA15 (SCL) and PB7 (SDA): AF4, Open-Drain, Medium speed, no internal PU */
    QWIIC_SCL_PORT->OTYPER |= (1UL << QWIIC_SCL_PIN);
    gpio_set_speed(QWIIC_SCL_PORT, QWIIC_SCL_PIN, GPIO_SPEED_MEDIUM);
    gpio_set_pupd(QWIIC_SCL_PORT, QWIIC_SCL_PIN, GPIO_PUPD_NONE);
    gpio_set_af(QWIIC_SCL_PORT, QWIIC_SCL_PIN, QWIIC_I2C_AF);
    gpio_set_mode(QWIIC_SCL_PORT, QWIIC_SCL_PIN, GPIO_MODER_AF);

    QWIIC_SDA_PORT->OTYPER |= (1UL << QWIIC_SDA_PIN);
    gpio_set_speed(QWIIC_SDA_PORT, QWIIC_SDA_PIN, GPIO_SPEED_MEDIUM);
    gpio_set_pupd(QWIIC_SDA_PORT, QWIIC_SDA_PIN, GPIO_PUPD_NONE);
    gpio_set_af(QWIIC_SDA_PORT, QWIIC_SDA_PIN, QWIIC_I2C_AF);
    gpio_set_mode(QWIIC_SDA_PORT, QWIIC_SDA_PIN, GPIO_MODER_AF);

    /* Configure I2C1 peripheral */
    I2C1->CR1 = 0UL;
    I2C1->TIMINGR = I2C1_TIMING_100KHZ_HSI16;
    I2C1->CR1 = I2C_CR1_PE;
}

bool i2c_qwiic_bus_idle_ok(void) {
    bool scl_hi = ((QWIIC_SCL_PORT->IDR & (1UL << QWIIC_SCL_PIN)) != 0UL);
    bool sda_hi = ((QWIIC_SDA_PORT->IDR & (1UL << QWIIC_SDA_PIN)) != 0UL);
    bool not_busy = ((I2C1->ISR & I2C_ISR_BUSY) == 0UL);
    return scl_hi && sda_hi && not_busy;
}

static bool i2c1_probe_addr(uint8_t addr7) {
#ifdef HOST_TEST
    (void)addr7;
    return false;
#else
    /* Clear prior NACK/STOP flags */
    I2C1->ICR = I2C_ICR_NACKCF | I2C_ICR_STOPCF;

    /* 0-byte write probe with AUTOEND: NACKF=1 means no device, STOPF without NACKF means ACK */
    I2C1->CR2 = ((uint32_t)addr7 << 1)
              | (0UL << I2C_CR2_NBYTES_Pos)
              | I2C_CR2_AUTOEND
              | I2C_CR2_START;

    uint32_t t0 = time_us();
    while ((I2C1->ISR & I2C_ISR_STOPF) == 0UL) {
        if ((uint32_t)(time_us() - t0) > 1000UL) {
            /* Timeout: reset I2C1 cleanly */
            I2C1->CR1 &= ~I2C_CR1_PE;
            delay_us(10UL);
            I2C1->CR1 |= I2C_CR1_PE;
            return false;
        }
    }

    bool ack = ((I2C1->ISR & I2C_ISR_NACKF) == 0UL);
    I2C1->ICR = I2C_ICR_NACKCF | I2C_ICR_STOPCF;
    return ack;
#endif
}

void i2c_qwiic_scan(i2c_scan_result_t *res) {
    res->bus_idle_ok = i2c_qwiic_bus_idle_ok();
    res->count = 0U;
    if (!res->bus_idle_ok) {
        return;
    }
    for (uint8_t addr = 0x08U; addr <= 0x77U; ++addr) {
        if (i2c1_probe_addr(addr)) {
            if (res->count < I2C_QWIIC_MAX_FOUND) {
                res->addrs[res->count] = addr;
            }
            res->count++;
        }
    }
}
