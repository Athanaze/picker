/*
 * Bare-metal self-test of the emulator's peripheral models (no SDK, registers from RM V2.0).
 * The program runs a fixed sequence and records what it observed in `res`; the Python side
 * (selftest_periph.py) injects inputs, checks the record against the RM and the time model.
 *
 * SPDX-License-Identifier: MIT
 */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *) (a))
#define REG16(a) (*(volatile uint16_t *) (a))

/* RCC (RM 3.4) */
#define RCC_CFGR0 REG(0x40021004)
#define RCC_AHBPCENR REG(0x40021014)
#define RCC_APB2PCENR REG(0x40021018)
#define RCC_APB1PCENR REG(0x4002101C)
/* FLASH (RM 20.3) */
#define FLASH_ACTLR REG(0x40022000)
#define FLASH_KEYR REG(0x40022004)
#define FLASH_STATR REG(0x4002200C)
#define FLASH_CTLR REG(0x40022010)
#define FLASH_BOOT_MODEKEYR REG(0x40022028)
/* SysTick (RM 7.5.5) */
#define STK_CTLR REG(0xE000F000)
#define STK_SR REG(0xE000F004)
#define STK_CNTL REG(0xE000F008)
#define STK_CNTH REG(0xE000F00C)
#define STK_CMPLR REG(0xE000F010)
#define STK_CMPHR REG(0xE000F014)
/* PFIC (RM 7.5.2) */
#define PFIC_IENR(n) REG(0xE000E100 + 4 * ((n) >> 5))
#define PFIC_IPSR(n) REG(0xE000E200 + 4 * ((n) >> 5))
#define PFIC_IPRIOR(n) (*(volatile uint8_t *) (0xE000E400 + (n)))
#define PFIC_CFGR REG(0xE000E048)
/* TIM2 (RM 12.4) */
#define TIM2_CTLR1 REG16(0x40000000)
#define TIM2_CTLR2 REG16(0x40000004)
#define TIM2_DMAINTENR REG16(0x4000000C)
#define TIM2_INTFR REG16(0x40000010)
#define TIM2_SWEVGR REG16(0x40000014)
#define TIM2_PSC REG16(0x40000028)
#define TIM2_ATRLR REG16(0x4000002C)
/* TIM3 (RM 13.4) */
#define TIM3_CTLR1 REG16(0x40000400)
#define TIM3_INTFR REG16(0x40000410)
#define TIM3_SWEVGR REG16(0x40000414)
#define TIM3_CNT REG16(0x40000424)
#define TIM3_PSC REG16(0x40000428)
#define TIM3_ATRLR REG16(0x4000042C)
#define TIM3_CH1CVR REG(0x40000434)
/* ADC (RM 10.3) */
#define ADC_STATR REG(0x40012400)
#define ADC_CTLR1 REG(0x40012404)
#define ADC_CTLR2 REG(0x40012408)
#define ADC_SAMPTR1 REG(0x4001240C)
#define ADC_SAMPTR2 REG(0x40012410)
#define ADC_RSQR1 REG(0x4001242C)
#define ADC_RSQR3 REG(0x40012434)
#define ADC_RDATAR REG(0x4001244C)
#define ADC_CTLR3 REG(0x40012450)
/* DMA1 (RM 9.3) */
#define DMA_INTFR REG(0x40020000)
#define DMA_INTFCR REG(0x40020004)
#define DMA_CFGR1 REG(0x40020008)
#define DMA_CNTR1 REG(0x4002000C)
#define DMA_PADDR1 REG(0x40020010)
#define DMA_MADDR1 REG(0x40020014)
/* GPIO (RM 8.3) */
#define GPIOA_CFGLR REG(0x40010800)
#define GPIOA_INDR REG(0x40010808)
#define GPIOA_OUTDR REG(0x4001080C)
#define GPIOB_CFGHR REG(0x40010C04)
#define GPIOB_BSHR REG(0x40010C10)
/* USART1 (RM 14.10) */
#define USART1_STATR REG(0x40013800)
#define USART1_DATAR REG(0x40013804)
#define USART1_BRR REG(0x40013808)
#define USART1_CTLR1 REG(0x4001380C)
/* ESIG (RM 19.2) */
#define ESIG_FLACAP REG16(0x1FFFF7E0)
#define ESIG_UNIID(i) REG(0x1FFFF7E8 + 4 * (i))

#define IRQ_SYSTICK 12
#define IRQ_DMA1_CH1 22
#define IRQ_TIM2_UP 38
#define IRQ_PIOC 47
#define IRQ_OPA 48
#define IRQ_HPE 49
#define IRQ_TIM3 54

#define DONE_MAGIC 0x5E1F7E57u

struct results {
    uint32_t magic;
    uint32_t stage;
    uint32_t hclk_div_ok;
    uint32_t systick_n;
    uint32_t systick_cnt_in_isr[4];
    uint32_t wfi_loops;
    uint32_t tim2_n;
    uint32_t tim2_t[8];
    uint32_t dma_n;
    uint32_t dma_evt[8];
    uint32_t dma_t[8];
    uint32_t dma_data[8][4];
    uint32_t adc_sw;
    uint32_t adc_sw_eoc_after_read;
    uint32_t tim3_cc1_cnt;
    uint32_t tim3_flags;
    uint32_t prio_order[4];
    uint32_t prio_n;
    uint32_t hpe_ok;
    uint32_t uid[3];
    uint32_t flacap;
    uint32_t chipid;
    uint32_t gpio_in;
    uint32_t mtvec;
    uint32_t intsyscr;
    uint32_t irqlat[2];
};

volatile struct results res;
volatile uint32_t hpe_hits;
static volatile uint16_t dma_buf[8];

volatile uint32_t lat_count, lat_done, lat_mode;

extern void hpe_isr(void);
extern int hpe_probe(void);
extern void irqlat_probe(uint32_t use_register);

static inline uint32_t now_lo(void) {
    return STK_CNTL;
}

static inline void irq_on(void) {
    __asm__ volatile("csrsi mstatus, 8");
}
static inline void irq_off(void) {
    __asm__ volatile("csrci mstatus, 8");
}

__attribute__((interrupt)) void systick_isr(void) {
    if (lat_mode) { /* stage 9: interrupt latency after re-enabling */
        res.irqlat[lat_mode - 1] = lat_count;
        lat_done = 1;
        STK_CTLR = 0;
        STK_SR = 0;
        return;
    }
    uint32_t n = res.systick_n;
    if (n < 4) res.systick_cnt_in_isr[n] = STK_CNTL;
    res.systick_n = n + 1;
    STK_SR = 0;
}

__attribute__((interrupt)) void tim2_up_isr(void) {
    uint32_t n = res.tim2_n;
    if (n < 8) res.tim2_t[n] = now_lo();
    res.tim2_n = n + 1;
    TIM2_INTFR = (uint16_t) ~1u; /* clear UIF (write 0) */
}

__attribute__((interrupt)) void dma1_ch1_isr(void) {
    uint32_t f = DMA_INTFR & 0xF;
    DMA_INTFCR = f;
    uint32_t n = res.dma_n;
    if (n < 8) {
        res.dma_t[n] = now_lo();
        res.dma_evt[n] = (f & 4 ? 1 : 0) | (f & 2 ? 2 : 0);
        const volatile uint16_t *h = (f & 2) ? &dma_buf[4] : &dma_buf[0];
        for (int i = 0; i < 4; i++) res.dma_data[n][i] = h[i];
    }
    res.dma_n = n + 1;
}

__attribute__((interrupt)) void pioc_isr(void) {
    res.prio_order[res.prio_n++ & 3] = IRQ_PIOC;
}
__attribute__((interrupt)) void opa_isr(void) {
    res.prio_order[res.prio_n++ & 3] = IRQ_OPA;
}
__attribute__((interrupt)) void default_isr(void) {
    res.stage |= 0x80000000u; /* unexpected interrupt */
    for (;;) {
    }
}

__attribute__((section(".vectors"), used, aligned(4))) void (*const vectors[64])(void) = {
    [0 ... 63] = default_isr,
    [IRQ_SYSTICK] = systick_isr,
    [IRQ_DMA1_CH1] = dma1_ch1_isr,
    [IRQ_TIM2_UP] = tim2_up_isr,
    [IRQ_PIOC] = pioc_isr,
    [IRQ_OPA] = opa_isr,
    [IRQ_HPE] = hpe_isr,
};

static void uart_puts(const char *s) {
    while (*s) {
        while (!(USART1_STATR & 0x80)) {
        }
        USART1_DATAR = (uint8_t) *s++;
    }
}

int main(void) {
    __asm__ volatile("csrr %0, mtvec" : "=r"(res.mtvec));
    __asm__ volatile("csrr %0, 0x804" : "=r"(res.intsyscr));

    /* 48 MHz: 2 wait states, HPRE = /1 (RM 3.4.2, 20.3.1) */
    FLASH_ACTLR = 2;
    RCC_CFGR0 = RCC_CFGR0 & ~0xF0u;
    res.hclk_div_ok = (RCC_CFGR0 & 0xF0u) == 0;
    RCC_AHBPCENR |= 1u;                                                  /* DMA1 */
    RCC_APB2PCENR |= (1u << 0) | (1u << 2) | (1u << 3) | (1u << 9) | (1u << 14); /* AFIO, A, B, ADC, USART1 */
    RCC_APB1PCENR |= (1u << 0) | (1u << 1);                              /* TIM2, TIM3 */
    res.stage = 1;

    /* ESIG */
    for (int i = 0; i < 3; i++) res.uid[i] = ESIG_UNIID(i);
    res.flacap = ESIG_FLACAP;
    res.chipid = REG(0x1FFFF704);

    /* USART1 */
    USART1_BRR = 48000000u / 115200u;
    USART1_CTLR1 = (1u << 13) | (1u << 3);
    uart_puts("selftest start\n");

    /* GPIO: PB12 push-pull output, PA2 floating input, PA0/1/4/5 analog */
    GPIOB_CFGHR = (GPIOB_CFGHR & ~(0xFu << 16)) | (0x3u << 16);
    GPIOB_BSHR = 1u << 12;
    GPIOA_CFGLR = (GPIOA_CFGLR & ~((0xFu << 0) | (0xFu << 4) | (0xFu << 8) | (0xFu << 16) | (0xFu << 20))) |
                  (0x4u << 8);
    REG(0x40010C00) &= ~(0xFu << 4); /* PB1 (ADC channel 9) analog input */
    res.gpio_in = (GPIOA_INDR >> 2) & 1;
    res.stage = 2;

    /* SysTick: 1 ms period (HCLK, auto-reload), interrupt; main sleeps with wfi */
    PFIC_IENR(IRQ_SYSTICK) = 1u << (IRQ_SYSTICK & 31);
    STK_CTLR = 0;
    STK_SR = 0;
    STK_CNTL = 0;
    STK_CNTH = 0;
    STK_CMPLR = 48000 - 1;
    STK_CMPHR = 0;
    STK_CTLR = 0xF; /* STE | STIE | STCLK | STRE */
    irq_on();
    while (res.systick_n < 10) {
        __asm__ volatile("wfi");
        res.wfi_loops++;
    }
    irq_off();
    STK_CTLR = 0;
    /* free-running 48 MHz timestamp counter from here on */
    STK_CNTL = 0;
    STK_CNTH = 0;
    STK_CTLR = (1u << 2) | 1u;
    res.stage = 3;

    /* TIM2: 1 MHz tick, 500 us update interrupt, TRGO on update (feeds the ADC below) */
    TIM2_CTLR1 = 0;
    TIM2_PSC = 47;
    TIM2_ATRLR = 499;
    TIM2_CTLR2 = 2u << 4; /* MMS = update */
    TIM2_SWEVGR = 1;      /* UG: load PSC */
    TIM2_INTFR = 0;
    TIM2_DMAINTENR = 1; /* UIE */
    PFIC_IENR(IRQ_TIM2_UP) = 1u << (IRQ_TIM2_UP & 31);

    /* ADC: scan 0,1,4,5 on TIM2 TRGO, DMA to an 8-entry circular buffer, HT + TC interrupts */
    ADC_CTLR3 = 0x37; /* /8 -> 6 MHz */
    ADC_SAMPTR1 = 0x00FFFFFF;
    ADC_SAMPTR2 = 0x3FFFFFFF; /* 11 cycles */
    ADC_CTLR1 = 1u << 8;      /* SCAN */
    ADC_RSQR3 = 0u | (1u << 5) | (4u << 10) | (5u << 15);
    ADC_RSQR1 = 3u << 20; /* 4 conversions */
    DMA_CFGR1 = 0;
    DMA_PADDR1 = 0x4001244C;
    DMA_MADDR1 = (uint32_t) dma_buf;
    DMA_CNTR1 = 8;
    DMA_INTFCR = 0xF;
    DMA_CFGR1 = (1u << 10) | (1u << 8) | (1u << 7) | (1u << 5) | (1u << 2) | (1u << 1) | 1u;
    PFIC_IENR(IRQ_DMA1_CH1) = 1u << (IRQ_DMA1_CH1 & 31);
    ADC_CTLR2 = 1;                                             /* ADON */
    ADC_CTLR2 = 1u | (1u << 8) | (1u << 20) | (3u << 17);      /* + DMA, EXTTRIG, EXTSEL = TIM2 TRGO */
    irq_on();
    TIM2_CTLR1 = 1; /* CEN */
    while (res.dma_n < 8 || res.tim2_n < 8) {
        __asm__ volatile("wfi");
    }
    irq_off();
    TIM2_CTLR1 = 0;
    ADC_CTLR2 = 1;
    DMA_CFGR1 = 0;
    res.stage = 4;

    /* ADC software start of channel 9, polled EOC; reading RDATAR clears EOC */
    ADC_CTLR1 = 0;
    ADC_RSQR1 = 0;
    ADC_RSQR3 = 9;
    ADC_CTLR2 = 1u | (1u << 20) | (7u << 17) | (1u << 22); /* EXTTRIG, EXTSEL = SWSTART, SWSTART */
    while (!(ADC_STATR & 2)) {
    }
    res.adc_sw = ADC_RDATAR;
    res.adc_sw_eoc_after_read = ADC_STATR & 2;
    res.stage = 5;

    /* TIM3 compare flag: 1 MHz, CC1 at 300, ARR 999; read CNT when CC1IF appears */
    TIM3_PSC = 47;
    TIM3_ATRLR = 999;
    TIM3_CH1CVR = 300;
    TIM3_SWEVGR = 1;
    TIM3_INTFR = 0;
    TIM3_CTLR1 = 1;
    while (!(TIM3_INTFR & 2)) {
    }
    res.tim3_cc1_cnt = TIM3_CNT;
    res.tim3_flags = TIM3_INTFR;
    TIM3_CTLR1 = 0;
    res.stage = 6;

    /* PFIC priorities: two software-pended interrupts, the lower IPRIOR value runs first */
    PFIC_IPRIOR(IRQ_PIOC) = 0x60;
    PFIC_IPRIOR(IRQ_OPA) = 0x20;
    PFIC_IENR(IRQ_PIOC) = 1u << (IRQ_PIOC & 31);
    PFIC_IENR(IRQ_OPA) = 1u << (IRQ_OPA & 31);
    PFIC_IPSR(IRQ_PIOC) = 1u << (IRQ_PIOC & 31);
    PFIC_IPSR(IRQ_OPA) = 1u << (IRQ_OPA & 31);
    irq_on();
    for (volatile int i = 0; i < 10; i++) {
    }
    res.stage = 7;

    /* HPE: an interrupt handler that saves nothing, see start.S */
    PFIC_IENR(IRQ_HPE) = 1u << (IRQ_HPE & 31);
    res.hpe_ok = (uint32_t) hpe_probe() | (hpe_hits << 8);
    irq_off();
    res.stage = 8;

    /* Interrupt latency after re-enabling: SysTick compare pending while mstatus.MIE = 0, then MIE
     * set by csrsi (mode 1) or by csrs with a register (mode 2), see irqlat_probe in start.S */
    for (uint32_t mode = 1; mode <= 2; mode++) {
        STK_CTLR = 0;
        STK_SR = 0;
        STK_CNTL = 0;
        STK_CNTH = 0;
        STK_CMPLR = 100;
        STK_CMPHR = 0;
        lat_mode = mode;
        STK_CTLR = 0x7; /* STE | STIE | STCLK, no auto-reload: CNTIF stays set */
        while (!(STK_SR & 1)) {
        }
        irqlat_probe(mode - 1);
    }
    lat_mode = 0;
    res.stage = 9;

    uart_puts("selftest done\n");
    res.magic = DONE_MAGIC;

    /* leave for the ROM bootloader: BOOT_MODE + software reset (RM 20.3.4, 7.5.2.10) */
    for (volatile int i = 0; i < 1000; i++) {
    }
    FLASH_KEYR = 0x45670123;
    FLASH_KEYR = 0xCDEF89AB;
    FLASH_BOOT_MODEKEYR = 0x45670123;
    FLASH_BOOT_MODEKEYR = 0xCDEF89AB;
    FLASH_STATR |= 1u << 14;
    FLASH_CTLR |= 1u << 7;
    PFIC_CFGR = (0xBEEFu << 16) | (1u << 7);
    for (;;) {
    }
}
