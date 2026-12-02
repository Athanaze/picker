/**
 * @file clocks.c
 * @brief STM32G431CBT6 clocks, CRS USB SOF sync, TIM2 1 MHz timebase, LEDs.
 *
 * Verified against ST RM0440 Rev 9 §6.1.5 (Range 1 Boost >150 MHz), §3.3.3
 * (Flash 4 wait states @ 170 MHz), §7.2 (PLL/HSI48), and §8 (CRS).
 */
#include "clocks.h"
#include "stm32g431_regs.h"
#include "board_pins.h"

#ifdef HOST_TEST
#define WAIT_WHILE(cond) do { (void)(cond); } while (0)
#else
#define WAIT_WHILE(cond) do { while (cond) {} } while (0)
#endif

void clocks_init(void) {
    /* 1. Enable PWR clock & configure Voltage Scaling Range 1 Boost (RM0440 §6.1.5) */
    RCC->APB1ENR1 |= RCC_APB1ENR1_PWREN;
    (void)RCC->APB1ENR1;

    PWR->CR1 = (PWR->CR1 & ~PWR_CR1_VOS_Msk) | PWR_CR1_VOS_RANGE1;
    WAIT_WHILE((PWR->SR2 & PWR_SR2_VOSF) != 0UL);

    /* Clear R1MODE (bit 8 = 0) to enter Range 1 Boost mode required for 170 MHz */
    PWR->CR5 &= ~PWR_CR5_R1MODE;

    /* 2. Configure Flash 4 wait states + prefetch + I/D caches (RM0440 Table 9) */
    FLASH->ACR = (FLASH->ACR & ~FLASH_ACR_LATENCY_Msk)
               | FLASH_ACR_LATENCY_4WS
               | FLASH_ACR_PRFTEN
               | FLASH_ACR_ICEN
               | FLASH_ACR_DCEN;
    WAIT_WHILE((FLASH->ACR & FLASH_ACR_LATENCY_Msk) != FLASH_ACR_LATENCY_4WS);

    /* 3. Ensure HSI16 (16 MHz) is enabled and ready */
    RCC->CR |= RCC_CR_HSION;
    WAIT_WHILE((RCC->CR & RCC_CR_HSIRDY) == 0UL);

    /* 4. Configure Main PLL: HSI16 / 4 * 85 / 2 = 170.000 MHz
     *    f_in  = 16 MHz / 4 = 4 MHz (spec: 2.66..16 MHz)
     *    f_vco = 4 MHz * 85 = 340 MHz (spec: 96..344 MHz)
     *    f_sys = 340 MHz / 2 = 170 MHz
     */
    RCC->CR &= ~RCC_CR_PLLON;
    WAIT_WHILE((RCC->CR & RCC_CR_PLLRDY) != 0UL);

    RCC->PLLCFGR = RCC_PLLCFGR_PLLSRC_HSI16
                 | (3UL  << RCC_PLLCFGR_PLLM_Pos)   /* PLLM = 4 */
                 | (85UL << RCC_PLLCFGR_PLLN_Pos)   /* PLLN = 85 */
                 | (0UL  << RCC_PLLCFGR_PLLR_Pos)   /* PLLR = 2 */
                 | RCC_PLLCFGR_PLLREN;

    RCC->CR |= RCC_CR_PLLON;
    WAIT_WHILE((RCC->CR & RCC_CR_PLLRDY) == 0UL);

    /* 5. Two-step AHB switch per RM0440 §6.1.5: HPRE=/2 (85 MHz) -> >=1 us -> /1 (170 MHz) */
    RCC->CFGR = (RCC->CFGR & ~(RCC_CFGR_HPRE_Msk | RCC_CFGR_PPRE1_Msk | RCC_CFGR_PPRE2_Msk))
              | RCC_CFGR_HPRE_DIV2;
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW_Msk) | RCC_CFGR_SW_PLL;
    WAIT_WHILE((RCC->CFGR & RCC_CFGR_SWS_Msk) != RCC_CFGR_SWS_PLL);

    /* Brief >1 us stabilization loop at 85 MHz (~120 iterations) */
    for (volatile uint32_t i = 0; i < 120UL; ++i) {
        __asm volatile ("" ::: "memory");
    }
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_HPRE_Msk) | RCC_CFGR_HPRE_DIV1;

    /* 6. Enable crystal-less HSI48 + CRS auto-trim on USB SOF (RM0440 §8) */
    RCC->CRRCR |= RCC_CRRCR_HSI48ON;
    WAIT_WHILE((RCC->CRRCR & RCC_CRRCR_HSI48RDY) == 0UL);

    /* Independent peripheral kernel clocks:
     *   - CLK48SEL = 00 (HSI48 for USB 2.0 FS)
     *   - ADC12SEL = 10 (SYSCLK -> ADC12_COMMON /4 = 42.5 MHz)
     *   - I2C1SEL  = 10 (HSI16 = 16 MHz for J6 Qwiic I2C1)
     */
    RCC->CCIPR = (RCC->CCIPR & ~(RCC_CCIPR_CLK48SEL_Msk | RCC_CCIPR_ADC12SEL_Msk | RCC_CCIPR_I2C1SEL_Msk))
               | RCC_CCIPR_CLK48SEL_HSI48
               | RCC_CCIPR_ADC12SEL_SYSCLK
               | RCC_CCIPR_I2C1SEL_HSI16;

    RCC->APB1ENR1 |= RCC_APB1ENR1_CRSEN;
    (void)RCC->APB1ENR1;
    /* RELOAD = (48 MHz / 1 kHz) - 1 = 47999 (0xBB7F), FELIM = 34 (0x22), SYNCSRC = USB SOF */
    CRS->CFGR = (47999UL << CRS_CFGR_RELOAD_Pos)
              | (34UL    << CRS_CFGR_FELIM_Pos)
              | CRS_CFGR_SYNCSRC_USBSOF;
    CRS->CR |= CRS_CR_AUTOTRIMEN | CRS_CR_CEN;

    /* 7. Enable TIM2 as 32-bit 1 MHz (1 us/tick) unified hardware timestamp clock */
    RCC->APB1ENR1 |= RCC_APB1ENR1_TIM2EN;
    (void)RCC->APB1ENR1;
    TIM2->CR1 = 0UL;
    TIM2->PSC = BOARD_TIM2_PRESCALER;   /* 170 MHz / (169 + 1) = 1.000 MHz */
    TIM2->ARR = 0xFFFFFFFFUL;
    TIM2->CNT = 0UL;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->CR1 = TIM_CR1_CEN;

    /* 8. Enable GPIO clocks (A, B, F) & configure D2 Green STAT / D3 Red FAULT LEDs.
     *    Note: PA9/PA10 are NEVER touched so UCPD1 dead-battery pull-downs stay off.
     */
    RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN | RCC_AHB2ENR_GPIOFEN;
    (void)RCC->AHB2ENR;

    gpio_clear_pin(LED_STAT_PORT, LED_STAT_PIN);
    gpio_clear_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    gpio_set_mode(LED_STAT_PORT, LED_STAT_PIN, GPIO_MODER_OUTPUT);
    gpio_set_speed(LED_STAT_PORT, LED_STAT_PIN, GPIO_SPEED_LOW);
    gpio_set_pupd(LED_STAT_PORT, LED_STAT_PIN, GPIO_PUPD_NONE);

    gpio_set_mode(LED_FAULT_PORT, LED_FAULT_PIN, GPIO_MODER_OUTPUT);
    gpio_set_speed(LED_FAULT_PORT, LED_FAULT_PIN, GPIO_SPEED_LOW);
    gpio_set_pupd(LED_FAULT_PORT, LED_FAULT_PIN, GPIO_PUPD_NONE);
}

uint32_t time_us(void) {
    return TIM2->CNT;
}

void delay_us(uint32_t us) {
#ifdef HOST_TEST
    TIM2->CNT += us;
#else
    uint32_t start = TIM2->CNT;
    while ((uint32_t)(TIM2->CNT - start) < us) {}
#endif
}

void delay_ms(uint32_t ms) {
    while (ms-- > 0UL) {
        delay_us(1000UL);
    }
}

void led_stat_set(bool on) {
    if (on) {
        gpio_set_pin(LED_STAT_PORT, LED_STAT_PIN);
    } else {
        gpio_clear_pin(LED_STAT_PORT, LED_STAT_PIN);
    }
}

void led_fault_set(bool on) {
    if (on) {
        gpio_set_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    } else {
        gpio_clear_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    }
}

void led_stat_toggle(void) {
    if ((LED_STAT_PORT->ODR & (1UL << LED_STAT_PIN)) != 0UL) {
        gpio_clear_pin(LED_STAT_PORT, LED_STAT_PIN);
    } else {
        gpio_set_pin(LED_STAT_PORT, LED_STAT_PIN);
    }
}

void led_fault_toggle(void) {
    if ((LED_FAULT_PORT->ODR & (1UL << LED_FAULT_PIN)) != 0UL) {
        gpio_clear_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    } else {
        gpio_set_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    }
}

bool clocks_crs_locked(void) {
    return (CRS->ISR & CRS_ISR_SYNCOKF) != 0UL;
}

void system_reboot_dfu(void) {
    g_dfu_boot_magic = DFU_BOOT_MAGIC;
    cpu_dsb();
    SCB->AIRCR = SCB_AIRCR_VECTKEY_VAL | SCB_AIRCR_SYSRESETREQ;
    cpu_dsb();
#ifndef HOST_TEST
    while (1) {}
#endif
}

void system_get_uid_hex(char out[25]) {
    static const char hex[] = "0123456789ABCDEF";
    for (uint32_t w = 0; w < 3UL; ++w) {
        uint32_t val = stm32_read_uid_word(w);
        for (int shift = 28; shift >= 0; shift -= 4) {
            *out++ = hex[(val >> (uint32_t)shift) & 0xFUL];
        }
    }
    *out = '\0';
}
