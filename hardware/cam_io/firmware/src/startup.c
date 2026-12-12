#include <stdint.h>
#include "stm32f0xx.h"
#include "boot.h"
extern uint32_t _stack, _data_start, _data_end, _data_src, _bss_start, _bss_end;
int main(void);
void SysTick_Handler(void);
void USB_IRQHandler(void);
static void Default_Handler(void) {
    __disable_irq();
    // Even on a fault in USB handling, clear the drivers before the IWDG reset.
    TIM3->CCER = 0;
    GPIOB->BSRR = (3u << 16);
    for (;;) {}
}
// One use across a software reset. No flash/option-byte writes. A watchdog,
// power cycle or an ordinary reset must not select DFU from stale SRAM.
static volatile uint32_t boot_request[2] __attribute__((section(".noinit")));
#define DFU_KEY 0x43414D31u

void reboot_to_dfu(void) {
    __disable_irq();
    RCC->CSR |= RCC_CSR_RMVF;
    boot_request[0] = DFU_KEY;
    boot_request[1] = ~DFU_KEY;
    NVIC_SystemReset();
}

void Reset_Handler(void) {
    __disable_irq();
    const uint32_t cause = RCC->CSR;
    const uint32_t key = boot_request[0], check = boot_request[1];
    boot_request[0] = boot_request[1] = 0;
    RCC->CSR |= RCC_CSR_RMVF;
    RCC->APB2ENR |= RCC_APB2ENR_SYSCFGCOMPEN;
    (void)RCC->APB2ENR;

    // ST AN3156 §5.5. LEAVE can jump to us with ROM vectors or USB still
    // live. In that case restart from hardware defaults with BOOT released.
    if ((SYSCFG->CFGR1 & SYSCFG_CFGR1_MEM_MODE) ||
        (RCC->APB1ENR & RCC_APB1ENR_USBEN) || NVIC_GetPendingIRQ(USB_IRQn)) {
        NVIC_SystemReset();
    }
    if ((cause & RCC_CSR_SFTRSTF) && !(cause & (RCC_CSR_PORRSTF | RCC_CSR_IWDGRSTF |
        RCC_CSR_WWDGRSTF | RCC_CSR_OBLRSTF | RCC_CSR_LPWRRSTF)) &&
        key == DFU_KEY && check == ~DFU_KEY) {
        // STM32F072, AN2606 Table 42. Cortex-M0 has no VTOR. Alias the
        // system vectors at zero before executing any loader interrupts.
        const volatile uint32_t *rom = (const volatile uint32_t *)0x1fffc800u;
        SYSCFG->CFGR1 = (SYSCFG->CFGR1 & ~SYSCFG_CFGR1_MEM_MODE) |
                         SYSCFG_CFGR1_MEM_MODE_0;
        __DSB();
        __ISB();
        // No use of the C stack is legal after changing MSP.
        __asm volatile("msr msp, %0\n cpsie i\n bx %1" :: "r"(rom[0]), "r"(rom[1]) : "memory");
        __builtin_unreachable();
    }
    uint32_t *p = &_data_start, *load = &_data_src;
    while (p < &_data_end) *p++ = *load++;
    for (p = &_bss_start; p < &_bss_end; p++) *p = 0;
    __enable_irq();
    main();
    Default_Handler();
}
typedef void (*Vector)(void);
__attribute__((section(".vectors"),used))
Vector const vectors[48] = {
    [0]=(Vector)&_stack, [1]=Reset_Handler,
    [2 ... 14]=Default_Handler, [15]=SysTick_Handler,
    [16 ... 46]=Default_Handler, [47]=USB_IRQHandler,
};
_Static_assert(USB_IRQn == 31, "USB vector must be entry 47");
