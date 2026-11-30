/*
 * Only for `make regcheck` (build against WCH's EVT ch32x035.h to verify regs/ch32x035.h).
 * Stand-in for the per-project system_ch32x035.h that the WCH device header ch32x035.h includes.
 * This firmware sets the clock itself (board.c: HCLK = HSI = 48 MHz) and does not use WCH's
 * SystemInit().
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_SYSTEM_CH32X035_H
#define FSR_SYSTEM_CH32X035_H

#include <stdint.h>

extern uint32_t SystemCoreClock; // not defined or used by this firmware

#endif
