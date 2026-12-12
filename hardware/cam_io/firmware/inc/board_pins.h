#pragma once
/* STM32F072C8T6, DS9826 figure 8, LQFP48. Logical pins, not package pads.
 * End switches 1..6 PA0..PA5 pads 10..15, 7/8 PB10/11 pads 21/22.
 * Each dry contact shorts the pulled-up input to board ground.
 * USB DM/DP PA11/PA12 pads 32/33. Boot and USART/I2C ROM pins reserved.
 */
#define PAN_A          6u   /* pad 16 AF1 TIM3_CH1 */
#define TILT_A         7u   /* pad 17 AF1 TIM3_CH2 */
#define RELAY1_B       0u   /* pad 18, high energizes */
#define RELAY2_B       1u   /* pad 19, high energizes */
#define STATUS_B      12u   /* pad 25, high lights LED */
#define POWER_N_B     13u   /* pad 26, active-low both servo supplies present */
#define TIM_HZ   48000000u
#define PERIOD_US   20000u
