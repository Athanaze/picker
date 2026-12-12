#include <stdint.h>
#include "stm32f0xx.h"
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
void Reset_Handler(void) {
    uint32_t *p = &_data_start, *load = &_data_src;
    while (p < &_data_end) *p++ = *load++;
    for (p = &_bss_start; p < &_bss_end; p++) *p = 0;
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
