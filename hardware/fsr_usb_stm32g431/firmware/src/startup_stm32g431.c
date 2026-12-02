/**
 * @file startup_stm32g431.c
 * @brief Minimal zero-SDK Cortex-M4F startup & NVIC vector table for
 *        STM32G431CBT6 (picker Rev-B fsr_usb_stm32g431).
 */
#include <stdint.h>
#include "stm32g431_regs.h"
#include "board_pins.h"

/* Linker symbols */
extern uint32_t _estack;
extern uint32_t _sidata;
extern uint32_t _sdata;
extern uint32_t _edata;
extern uint32_t _sbss;
extern uint32_t _ebss;

/* Preserved across software reset for clean ROM USB-DFU entry */
__attribute__((section(".noinit"))) volatile uint32_t g_dfu_boot_magic;

extern int main(void);

void Reset_Handler(void);
void Default_Handler(void);

/* Core exception handlers */
void NMI_Handler(void)          __attribute__((weak, alias("Default_Handler")));
void HardFault_Handler(void)    __attribute__((weak));
void MemManage_Handler(void)    __attribute__((weak, alias("HardFault_Handler")));
void BusFault_Handler(void)     __attribute__((weak, alias("HardFault_Handler")));
void UsageFault_Handler(void)   __attribute__((weak, alias("HardFault_Handler")));
void SVC_Handler(void)          __attribute__((weak, alias("Default_Handler")));
void DebugMon_Handler(void)     __attribute__((weak, alias("Default_Handler")));
void PendSV_Handler(void)       __attribute__((weak, alias("Default_Handler")));
void SysTick_Handler(void)      __attribute__((weak, alias("Default_Handler")));

/* Active peripheral IRQ handlers */
void EXTI0_IRQHandler(void)         __attribute__((weak, alias("Default_Handler")));
void EXTI1_IRQHandler(void)         __attribute__((weak, alias("Default_Handler")));
void DMA1_Channel1_IRQHandler(void) __attribute__((weak, alias("Default_Handler")));
void DMA1_Channel2_IRQHandler(void) __attribute__((weak, alias("Default_Handler")));
void DMA1_Channel3_IRQHandler(void) __attribute__((weak, alias("Default_Handler")));
void DMA1_Channel4_IRQHandler(void) __attribute__((weak, alias("Default_Handler")));
void USB_HP_IRQHandler(void)        __attribute__((weak, alias("Default_Handler")));
void USB_LP_IRQHandler(void)        __attribute__((weak, alias("Default_Handler")));
void TIM2_IRQHandler(void)          __attribute__((weak, alias("Default_Handler")));
void TIM3_IRQHandler(void)          __attribute__((weak, alias("Default_Handler")));
void TIM6_DAC_IRQHandler(void)      __attribute__((weak, alias("Default_Handler")));

typedef void (*isr_fn_t)(void);

/* Full STM32G431 Cat. 2 Vector Table (16 core + 102 external IRQs = 118 entries) */
__attribute__((section(".isr_vector"), used))
const isr_fn_t g_pfnVectors[16 + 102] = {
    /* Core Cortex-M4 exceptions (0..15) */
    [0]  = (isr_fn_t)(uintptr_t)&_estack,
    [1]  = Reset_Handler,
    [2]  = NMI_Handler,
    [3]  = HardFault_Handler,
    [4]  = MemManage_Handler,
    [5]  = BusFault_Handler,
    [6]  = UsageFault_Handler,
    [7]  = 0,
    [8]  = 0,
    [9]  = 0,
    [10] = 0,
    [11] = SVC_Handler,
    [12] = DebugMon_Handler,
    [13] = 0,
    [14] = PendSV_Handler,
    [15] = SysTick_Handler,

    /* External IRQs (index = 16 + IRQn, RM0440 Table 103) */
    [16 + EXTI0_IRQn]         = EXTI0_IRQHandler,         /* IRQ 6:  IMU_INT1 (PF0) <1ms crash */
    [16 + EXTI1_IRQn]         = EXTI1_IRQHandler,         /* IRQ 7:  IMU_INT2 (PF1) */
    [16 + DMA1_Channel1_IRQn] = DMA1_Channel1_IRQHandler, /* IRQ 11: ADC1 FSR + rails */
    [16 + DMA1_Channel2_IRQn] = DMA1_Channel2_IRQHandler, /* IRQ 12: SPI1_RX IMU */
    [16 + DMA1_Channel3_IRQn] = DMA1_Channel3_IRQHandler, /* IRQ 13: SPI1_TX IMU */
    [16 + DMA1_Channel4_IRQn] = DMA1_Channel4_IRQHandler, /* IRQ 14: ADC2 256 kSPS audio */
    [16 + USB_HP_IRQn]        = USB_HP_IRQHandler,        /* IRQ 19: USB HP */
    [16 + USB_LP_IRQn]        = USB_LP_IRQHandler,        /* IRQ 20: USB LP CDC-ACM */
    [16 + TIM2_IRQn]          = TIM2_IRQHandler,          /* IRQ 28: TIM2 1 MHz timebase */
    [16 + TIM3_IRQn]          = TIM3_IRQHandler,          /* IRQ 29: TIM3 ADC1 trigger */
    [16 + TIM6_DAC_IRQn]      = TIM6_DAC_IRQHandler,      /* IRQ 54: TIM6 ADC2 256 kHz */
};

static void jump_to_rom_dfu(void) {
    uint32_t rom_sp    = *(const volatile uint32_t *)(STM32G4_SYSMEM_BASE + 0UL);
    uint32_t rom_entry = *(const volatile uint32_t *)(STM32G4_SYSMEM_BASE + 4UL);

    cpu_irq_disable();
    SCB->VTOR = STM32G4_SYSMEM_BASE;
    cpu_dsb();
    cpu_isb();

    __asm volatile (
        "msr msp, %0\n"
        "bx  %1\n"
        :
        : "r"(rom_sp), "r"(rom_entry)
        : "memory"
    );
    while (1) {}
}

void Reset_Handler(void) {
    /* 1. Clean jump to ST ROM USB-DFU if requested before reset */
    if (g_dfu_boot_magic == DFU_BOOT_MAGIC) {
        g_dfu_boot_magic = 0UL;
        jump_to_rom_dfu();
    }

    /* 2. Enable Cortex-M4F single-precision FPU (CP10 & CP11 full access) */
    SCB->CPACR |= SCB_CPACR_FPU_FULL;
    cpu_dsb();
    cpu_isb();

    /* 3. Point VTOR explicitly to main Flash */
    SCB->VTOR = FLASH_BASE_ADDR;
    cpu_dsb();

    /* 4. Copy .data from Flash to SRAM */
    uint32_t *src = &_sidata;
    uint32_t *dst = &_sdata;
    while (dst < &_edata) {
        *dst++ = *src++;
    }

    /* 5. Zero .bss */
    dst = &_sbss;
    while (dst < &_ebss) {
        *dst++ = 0UL;
    }

    /* 6. Enter application */
    (void)main();

    while (1) {
        cpu_wfi();
    }
}

void HardFault_Handler(void) {
    /* Drive D3 Red FAULT LED (PB12) solid if GPIOB is clocked */
    if ((RCC->AHB2ENR & RCC_AHB2ENR_GPIOBEN) != 0UL) {
        gpio_set_mode(LED_FAULT_PORT, LED_FAULT_PIN, GPIO_MODER_OUTPUT);
        gpio_set_pin(LED_FAULT_PORT, LED_FAULT_PIN);
    }
    while (1) {}
}

void Default_Handler(void) {
    while (1) {}
}
