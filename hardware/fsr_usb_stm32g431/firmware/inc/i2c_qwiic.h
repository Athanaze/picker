/**
 * @file i2c_qwiic.h
 * @brief J6 Qwiic / STEMMA-QT I2C1 expansion driver (PA15 SCL AF4, PB7 SDA AF4).
 */
#ifndef PICKER_I2C_QWIIC_H
#define PICKER_I2C_QWIIC_H

#include <stdint.h>
#include <stdbool.h>

#define I2C_QWIIC_MAX_FOUND     16U

typedef struct {
    bool    bus_idle_ok;
    uint8_t count;
    uint8_t addrs[I2C_QWIIC_MAX_FOUND];
} i2c_scan_result_t;

/* Initialize I2C1 on PA15 (AF4 SCL) + PB7 (AF4 SDA) @ 100 kHz from HSI16. */
void i2c_qwiic_init(void);

/* Check SCL & SDA idle pull-up state (both should read HIGH with R21/R22 4.7k). */
bool i2c_qwiic_bus_idle_ok(void);

/* Probe 7-bit I2C addresses 0x08..0x77; fills result struct cleanly. */
void i2c_qwiic_scan(i2c_scan_result_t *res);

#endif /* PICKER_I2C_QWIIC_H */
