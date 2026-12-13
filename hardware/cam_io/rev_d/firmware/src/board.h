#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "controller.h"

// CH32X035 RM chapters 5, 7, 8, 12, 18, 19 and 20. Use the access widths
// in the register tables. The test fixture replaces only memory accesses.
#ifdef HOST_TEST
void *test_reg(uint32_t addr);
#define REG(T,addr) (*(volatile T *)test_reg(addr))
#define UID_BASE test_reg(0x1ffff7e8)
#else
#define REG(T,addr) (*(volatile T *)(uintptr_t)(addr))
#define UID_BASE 0x1ffff7e8u
#endif
#define R32(addr) REG(uint32_t,addr)
#define R16(addr) REG(uint16_t,addr)
#define R8(addr) REG(uint8_t,addr)
#define BIT(n) (1u << (n))
#define GPIOA 0x40010800u
#define GPIOB 0x40010c00u
#define GPIOC 0x40011000u
#define INDR(port) R32((port) + 8u)
#define BSHR(port) R32((port) + 16u)
#define TIM2(off) R16(0x40000000u + (off))
#define PWM1 R32(0x40000034)
#define PWM2 R32(0x40000038)
#define SYS_CYCLES R32(0xe000f008)
#define CYCLES_MS 48000u
#define AFIO_CTLR R32(0x40010018)
enum { PAN = 0, TILT = 1, RELAY1 = 7, RELAY2 = 8, STATUS = 9, POWER_N = 12 };

void board_init(void);
void watchdog_feed(void);
void board_usb(bool attach);
void board_apply(const Controller *c);
uint8_t switches(void);
bool power_present(void);
bool board_select_isp(void);
void board_reset(void);
void app_init(void);
void app_poll(void);
