#include <stdint.h>
#include <stdbool.h>
#include "esp_err.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sensor.h"

static const char *TAG = "sccb_bb";

const int SCCB_I2C_PORT_DEFAULT = 0;

static int s_sda = -1;
static int s_scl = -1;

// ~25 kHz open-drain bit-banged SCCB (immune to weak internal pull-ups & OV7670 no-repeated-start)
#define SCCB_HALF_US 20

static inline void sda_high(void) {
    gpio_set_direction((gpio_num_t)s_sda, GPIO_MODE_INPUT);
    gpio_set_pull_mode((gpio_num_t)s_sda, GPIO_PULLUP_ONLY);
}

static inline void sda_low(void) {
    gpio_set_level((gpio_num_t)s_sda, 0);
    gpio_set_direction((gpio_num_t)s_sda, GPIO_MODE_OUTPUT);
    gpio_set_level((gpio_num_t)s_sda, 0);
}

static inline int sda_read(void) {
    return gpio_get_level((gpio_num_t)s_sda);
}

static inline void scl_high(void) {
    gpio_set_direction((gpio_num_t)s_scl, GPIO_MODE_INPUT);
    gpio_set_pull_mode((gpio_num_t)s_scl, GPIO_PULLUP_ONLY);
}

static inline void scl_low(void) {
    gpio_set_level((gpio_num_t)s_scl, 0);
    gpio_set_direction((gpio_num_t)s_scl, GPIO_MODE_OUTPUT);
    gpio_set_level((gpio_num_t)s_scl, 0);
}

static void bb_delay(void) {
    esp_rom_delay_us(SCCB_HALF_US);
}

static void bb_start(void) {
    sda_high();
    scl_high();
    bb_delay();
    sda_low();
    bb_delay();
    scl_low();
    bb_delay();
}

static void bb_stop(void) {
    sda_low();
    bb_delay();
    scl_high();
    bb_delay();
    sda_high();
    bb_delay();
    bb_delay();
}

// Returns true if slave pulled SDA low (ACK)
static bool bb_write_byte(uint8_t b) {
    for (int i = 7; i >= 0; i--) {
        if (b & (1 << i)) sda_high();
        else sda_low();
        bb_delay();
        scl_high();
        bb_delay();
        scl_low();
        bb_delay();
    }
    // 9th clock: ACK / Don't-Care bit
    sda_high();
    bb_delay();
    scl_high();
    bb_delay();
    int ack = (sda_read() == 0);
    scl_low();
    bb_delay();
    return ack;
}

static uint8_t bb_read_byte(bool send_nack) {
    uint8_t b = 0;
    sda_high();
    for (int i = 7; i >= 0; i--) {
        bb_delay();
        scl_high();
        bb_delay();
        if (sda_read()) b |= (1 << i);
        scl_low();
    }
    // 9th clock: master sends NACK (HIGH) for final byte
    if (send_nack) sda_high();
    else sda_low();
    bb_delay();
    scl_high();
    bb_delay();
    scl_low();
    sda_high();
    bb_delay();
    return b;
}

int SCCB_Init(int pin_sda, int pin_scl) {
    s_sda = pin_sda;
    s_scl = pin_scl;
    gpio_reset_pin((gpio_num_t)s_sda);
    gpio_reset_pin((gpio_num_t)s_scl);
    sda_high();
    scl_high();
    // Give OV7670 time after XCLK starts before SCCB probe
    vTaskDelay(pdMS_TO_TICKS(50));
    return ESP_OK;
}

int SCCB_Use_Port(int i2c_num) {
    (void)i2c_num;
    return ESP_OK;
}

int SCCB_Install_Device(uint8_t slv_addr) {
    (void)slv_addr;
    return ESP_OK;
}

int SCCB_Deinit(void) {
    if (s_sda >= 0) sda_high();
    if (s_scl >= 0) scl_high();
    return ESP_OK;
}

uint8_t SCCB_Probe(void) {
    if (s_sda < 0 || s_scl < 0) return 0;
    // Clock out 9 pulses + STOP to clear any stuck slave state
    sda_high();
    for (int i = 0; i < 9; i++) {
        scl_low(); bb_delay();
        scl_high(); bb_delay();
    }
    bb_stop();

    const uint8_t addrs[] = { OV7670_SCCB_ADDR, 0x30, 0x3C, 0x3D, 0x22, 0x60 };
    for (size_t i = 0; i < sizeof(addrs); i++) {
        uint8_t a = addrs[i];
        bb_start();
        bool ack = bb_write_byte((uint8_t)(a << 1));
        bb_stop();
        if (ack) {
            return a;
        }
    }
    return 0;
}

uint8_t SCCB_Read(uint8_t slv_addr, uint8_t reg) {
    if (s_sda < 0 || s_scl < 0) return 0;
    // Phase 1: 2-phase write (START, W_ADDR, REG, STOP)
    bb_start();
    bb_write_byte((uint8_t)(slv_addr << 1));
    bb_write_byte(reg);
    bb_stop();
    esp_rom_delay_us(50);

    // Phase 2: 2-phase read (START, R_ADDR, DATA, NACK, STOP)
    bb_start();
    bb_write_byte((uint8_t)((slv_addr << 1) | 1));
    uint8_t val = bb_read_byte(true);
    bb_stop();
    return val;
}

int SCCB_Write(uint8_t slv_addr, uint8_t reg, uint8_t data) {
    if (s_sda < 0 || s_scl < 0) return ESP_FAIL;
    // 3-phase write (START, W_ADDR, REG, DATA, STOP)
    bb_start();
    bool a1 = bb_write_byte((uint8_t)(slv_addr << 1));
    bool a2 = bb_write_byte(reg);
    bool a3 = bb_write_byte(data);
    bb_stop();
    esp_rom_delay_us(50);
    if (!a1 || !a2 || !a3) {
        // Note: OV7670 SCCB technically marks 9th bit Don't Care, only fail if addr NACKed
        if (!a1) return ESP_FAIL;
    }
    return ESP_OK;
}

uint8_t SCCB_Read16(uint8_t slv_addr, uint16_t reg) {
    bb_start();
    bb_write_byte((uint8_t)(slv_addr << 1));
    bb_write_byte((uint8_t)(reg >> 8));
    bb_write_byte((uint8_t)(reg & 0xFF));
    bb_stop();
    esp_rom_delay_us(50);
    bb_start();
    bb_write_byte((uint8_t)((slv_addr << 1) | 1));
    uint8_t val = bb_read_byte(true);
    bb_stop();
    return val;
}

int SCCB_Write16(uint8_t slv_addr, uint16_t reg, uint8_t data) {
    bb_start();
    bool a1 = bb_write_byte((uint8_t)(slv_addr << 1));
    bb_write_byte((uint8_t)(reg >> 8));
    bb_write_byte((uint8_t)(reg & 0xFF));
    bb_write_byte(data);
    bb_stop();
    return a1 ? ESP_OK : ESP_FAIL;
}

uint16_t SCCB_Read_Addr16_Val16(uint8_t slv_addr, uint16_t reg) {
    bb_start();
    bb_write_byte((uint8_t)(slv_addr << 1));
    bb_write_byte((uint8_t)(reg >> 8));
    bb_write_byte((uint8_t)(reg & 0xFF));
    bb_stop();
    esp_rom_delay_us(50);
    bb_start();
    bb_write_byte((uint8_t)((slv_addr << 1) | 1));
    uint8_t hi = bb_read_byte(false);
    uint8_t lo = bb_read_byte(true);
    bb_stop();
    return ((uint16_t)hi << 8) | lo;
}

int SCCB_Write_Addr16_Val16(uint8_t slv_addr, uint16_t reg, uint16_t data) {
    bb_start();
    bool a1 = bb_write_byte((uint8_t)(slv_addr << 1));
    bb_write_byte((uint8_t)(reg >> 8));
    bb_write_byte((uint8_t)(reg & 0xFF));
    bb_write_byte((uint8_t)(data >> 8));
    bb_write_byte((uint8_t)(data & 0xFF));
    bb_stop();
    return a1 ? ESP_OK : ESP_FAIL;
}
