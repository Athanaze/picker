/*
 * Start-up code and vector table for the CH32X035 (QingKe V4C, RV32IMAC).
 *
 * Layout as in WCH's own startup_ch32x035.S / Link.ld (the ROM jumps to address 0): a jump at
 * 0x0, then the vector table of absolute handler addresses at 0x4, used with mtvec mode 3
 * (vectored, absolute addresses). IRQ numbers: RM V2.0 7.3 / ch32x035.h IRQn.
 *
 * Differences from WCH's file: the core stays in machine mode, hardware prologue/epilogue
 * (HPE) and interrupt nesting are off (INTSYSCR = 0) because every handler is a standard
 * GCC __attribute__((interrupt)) function (WCH's "WCH-Interrupt-fast" needs their own GCC fork).
 * Interrupts are enabled by main() once everything is set up. Unused vectors end in
 * fsr_fault_handler (board.c): record mcause/mepc and reset.
 *
 * SPDX-License-Identifier: MIT
 */

    .section .init, "ax", @progbits
    .globl _start
    .option push
    .option norvc
_start:
    j       handle_reset
    .option pop

    .section .vector, "ax", @progbits
    .globl  _vector_base
_vector_base:
    .option push
    .option norvc
    .word   _start                      /*  0 */
    .word   0                           /*  1 */
    .word   NMI_Handler                 /*  2 NMI */
    .word   HardFault_Handler           /*  3 exception */
    .word   0                           /*  4 */
    .word   Ecall_M_Mode_Handler        /*  5 */
    .word   0                           /*  6 */
    .word   0                           /*  7 */
    .word   Ecall_U_Mode_Handler        /*  8 */
    .word   Break_Point_Handler         /*  9 */
    .word   0                           /* 10 */
    .word   0                           /* 11 */
    .word   SysTick_Handler             /* 12 */
    .word   0                           /* 13 */
    .word   SW_Handler                  /* 14 */
    .word   0                           /* 15 */
    .word   WWDG_IRQHandler             /* 16 */
    .word   PVD_IRQHandler              /* 17 */
    .word   FLASH_IRQHandler            /* 18 */
    .word   0                           /* 19 */
    .word   EXTI7_0_IRQHandler          /* 20 */
    .word   AWU_IRQHandler              /* 21 */
    .word   DMA1_Channel1_IRQHandler    /* 22 ADC samples (sampler_hw.c) */
    .word   DMA1_Channel2_IRQHandler    /* 23 */
    .word   DMA1_Channel3_IRQHandler    /* 24 */
    .word   DMA1_Channel4_IRQHandler    /* 25 */
    .word   DMA1_Channel5_IRQHandler    /* 26 */
    .word   DMA1_Channel6_IRQHandler    /* 27 */
    .word   DMA1_Channel7_IRQHandler    /* 28 */
    .word   ADC1_IRQHandler             /* 29 */
    .word   I2C1_EV_IRQHandler          /* 30 */
    .word   I2C1_ER_IRQHandler          /* 31 */
    .word   USART1_IRQHandler           /* 32 */
    .word   SPI1_IRQHandler             /* 33 */
    .word   TIM1_BRK_IRQHandler         /* 34 */
    .word   TIM1_UP_IRQHandler          /* 35 */
    .word   TIM1_TRG_COM_IRQHandler     /* 36 */
    .word   TIM1_CC_IRQHandler          /* 37 */
    .word   TIM2_UP_IRQHandler          /* 38 */
    .word   USART2_IRQHandler           /* 39 */
    .word   EXTI15_8_IRQHandler         /* 40 */
    .word   EXTI25_16_IRQHandler        /* 41 */
    .word   USART3_IRQHandler           /* 42 */
    .word   USART4_IRQHandler           /* 43 */
    .word   DMA1_Channel8_IRQHandler    /* 44 */
    .word   USBFS_IRQHandler            /* 45 USB (main.c -> TinyUSB) */
    .word   USBFSWakeUp_IRQHandler      /* 46 */
    .word   PIOC_IRQHandler             /* 47 */
    .word   OPA_IRQHandler              /* 48 */
    .word   USBPD_IRQHandler            /* 49 */
    .word   USBPDWakeUp_IRQHandler      /* 50 */
    .word   TIM2_CC_IRQHandler          /* 51 */
    .word   TIM2_TRG_COM_IRQHandler     /* 52 */
    .word   TIM2_BRK_IRQHandler         /* 53 */
    .word   TIM3_IRQHandler             /* 54 */
    .option pop

    /* Weak defaults: a strong definition elsewhere (main.c, sampler_hw.c) replaces the entry.
       The labels must stay real weak symbols (not .set aliases), or the assembler would
       resolve the table entries to the default at assembly time. */
    .section .text.default_handler, "ax", @progbits
    .align  1
    .weak   NMI_Handler
    .weak   HardFault_Handler
    .weak   Ecall_M_Mode_Handler
    .weak   Ecall_U_Mode_Handler
    .weak   Break_Point_Handler
    .weak   SysTick_Handler
    .weak   SW_Handler
    .weak   WWDG_IRQHandler
    .weak   PVD_IRQHandler
    .weak   FLASH_IRQHandler
    .weak   EXTI7_0_IRQHandler
    .weak   AWU_IRQHandler
    .weak   DMA1_Channel1_IRQHandler
    .weak   DMA1_Channel2_IRQHandler
    .weak   DMA1_Channel3_IRQHandler
    .weak   DMA1_Channel4_IRQHandler
    .weak   DMA1_Channel5_IRQHandler
    .weak   DMA1_Channel6_IRQHandler
    .weak   DMA1_Channel7_IRQHandler
    .weak   ADC1_IRQHandler
    .weak   I2C1_EV_IRQHandler
    .weak   I2C1_ER_IRQHandler
    .weak   USART1_IRQHandler
    .weak   SPI1_IRQHandler
    .weak   TIM1_BRK_IRQHandler
    .weak   TIM1_UP_IRQHandler
    .weak   TIM1_TRG_COM_IRQHandler
    .weak   TIM1_CC_IRQHandler
    .weak   TIM2_UP_IRQHandler
    .weak   USART2_IRQHandler
    .weak   EXTI15_8_IRQHandler
    .weak   EXTI25_16_IRQHandler
    .weak   USART3_IRQHandler
    .weak   USART4_IRQHandler
    .weak   DMA1_Channel8_IRQHandler
    .weak   USBFS_IRQHandler
    .weak   USBFSWakeUp_IRQHandler
    .weak   PIOC_IRQHandler
    .weak   OPA_IRQHandler
    .weak   USBPD_IRQHandler
    .weak   USBPDWakeUp_IRQHandler
    .weak   TIM2_CC_IRQHandler
    .weak   TIM2_TRG_COM_IRQHandler
    .weak   TIM2_BRK_IRQHandler
    .weak   TIM3_IRQHandler
NMI_Handler:
HardFault_Handler:
Ecall_M_Mode_Handler:
Ecall_U_Mode_Handler:
Break_Point_Handler:
SysTick_Handler:
SW_Handler:
WWDG_IRQHandler:
PVD_IRQHandler:
FLASH_IRQHandler:
EXTI7_0_IRQHandler:
AWU_IRQHandler:
DMA1_Channel1_IRQHandler:
DMA1_Channel2_IRQHandler:
DMA1_Channel3_IRQHandler:
DMA1_Channel4_IRQHandler:
DMA1_Channel5_IRQHandler:
DMA1_Channel6_IRQHandler:
DMA1_Channel7_IRQHandler:
ADC1_IRQHandler:
I2C1_EV_IRQHandler:
I2C1_ER_IRQHandler:
USART1_IRQHandler:
SPI1_IRQHandler:
TIM1_BRK_IRQHandler:
TIM1_UP_IRQHandler:
TIM1_TRG_COM_IRQHandler:
TIM1_CC_IRQHandler:
TIM2_UP_IRQHandler:
USART2_IRQHandler:
EXTI15_8_IRQHandler:
EXTI25_16_IRQHandler:
USART3_IRQHandler:
USART4_IRQHandler:
DMA1_Channel8_IRQHandler:
USBFS_IRQHandler:
USBFSWakeUp_IRQHandler:
PIOC_IRQHandler:
OPA_IRQHandler:
USBPD_IRQHandler:
USBPDWakeUp_IRQHandler:
TIM2_CC_IRQHandler:
TIM2_TRG_COM_IRQHandler:
TIM2_BRK_IRQHandler:
TIM3_IRQHandler:
    j       fsr_fault_handler

    .section .text.handle_reset, "ax", @progbits
    .globl  handle_reset
    .align  2
handle_reset:
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
    la      sp, _eusrstack

    /* .data: copy from flash */
    la      a0, _data_lma
    la      a1, _data_vma
    la      a2, _edata
    bgeu    a1, a2, 2f
1:  lw      t0, 0(a0)
    sw      t0, 0(a1)
    addi    a0, a0, 4
    addi    a1, a1, 4
    bltu    a1, a2, 1b
2:
    /* .bss: zero (.noinit is left alone) */
    la      a0, _sbss
    la      a1, _ebss
    bgeu    a0, a1, 2f
1:  sw      zero, 0(a0)
    addi    a0, a0, 4
    bltu    a0, a1, 1b
2:
    /* CORECFGR (0xBC0): pipelining and instruction prediction, the value WCH's startup uses */
    li      t0, 0x1f
    csrw    0xbc0, t0
    /* INTSYSCR (0x804): HPE off, nesting off (standard interrupt handlers) */
    csrw    0x804, zero
    /* mtvec: vector table, mode 3 = vectored with absolute addresses */
    la      t0, _vector_base
    ori     t0, t0, 3
    csrw    mtvec, t0
    /* mstatus: machine mode, interrupts off until main() enables them */
    li      t0, 0x1800
    csrw    mstatus, t0
    jal     main
3:  j       3b
