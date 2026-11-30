/*
 * CH32X035 register definitions used by this firmware and by TinyUSB's WCH USBFS driver
 * (which includes <ch32x035.h>), written from the WCH CH32X035 Reference Manual V2.0 (RM).
 *
 * Only what is needed is defined. Names follow the RM (and therefore WCH's own header), so the
 * code reads like the manual. This file replaces WCH's EVT ch32x035.h/core_riscv.h at build
 * time: the firmware image contains no code under the WCH EVT notice. `make regcheck` builds the
 * firmware once against WCH's header and checks that the image is byte-identical.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef FSR_CH32X035_REGS_H
#define FSR_CH32X035_REGS_H

#include <stdint.h>

#define __I volatile const
#define __O volatile
#define __IO volatile

#define HSI_VALUE ((uint32_t) 48000000) // internal RC oscillator, RM 3.3

// --- interrupt numbers = vector table index (RM 7.3, Table 7-1) ------------------------------
typedef enum IRQn {
    NonMaskableInt_IRQn = 2,
    EXC_IRQn = 3,
    Ecall_M_Mode_IRQn = 5,
    Ecall_U_Mode_IRQn = 8,
    Break_Point_IRQn = 9,
    SysTick_IRQn = 12,
    Software_IRQn = 14,
    WWDG_IRQn = 16,
    PVD_IRQn = 17,
    FLASH_IRQn = 18,
    EXTI7_0_IRQn = 20,
    AWU_IRQn = 21,
    DMA1_Channel1_IRQn = 22,
    DMA1_Channel2_IRQn = 23,
    DMA1_Channel3_IRQn = 24,
    DMA1_Channel4_IRQn = 25,
    DMA1_Channel5_IRQn = 26,
    DMA1_Channel6_IRQn = 27,
    DMA1_Channel7_IRQn = 28,
    ADC1_IRQn = 29,
    I2C1_EV_IRQn = 30,
    I2C1_ER_IRQn = 31,
    USART1_IRQn = 32,
    SPI1_IRQn = 33,
    TIM1_BRK_IRQn = 34,
    TIM1_UP_IRQn = 35,
    TIM1_TRG_COM_IRQn = 36,
    TIM1_CC_IRQn = 37,
    TIM2_UP_IRQn = 38,
    USART2_IRQn = 39,
    EXTI15_8_IRQn = 40,
    EXTI25_16_IRQn = 41,
    USART3_IRQn = 42,
    USART4_IRQn = 43,
    DMA1_Channel8_IRQn = 44,
    USBFS_IRQn = 45,
    USBFSWakeUp_IRQn = 46,
    PIOC_IRQn = 47,
    OPA_IRQn = 48,
    USBPD_IRQn = 49,
    USBPDWakeUp_IRQn = 50,
    TIM2_CC_IRQn = 51,
    TIM2_TRG_COM_IRQn = 52,
    TIM2_BRK_IRQn = 53,
    TIM3_IRQn = 54,
} IRQn_Type;

// --- PFIC, interrupt controller (RM 7.5.2, base 0xE000E000) ----------------------------------
typedef struct {
    __I uint32_t ISR[8];        // 0x000
    __I uint32_t IPR[8];        // 0x020
    __IO uint32_t ITHRESDR;     // 0x040
    __IO uint32_t RESERVED;     // 0x044
    __IO uint32_t CFGR;         // 0x048: KEY3 | SYSRST (bit 7) = system reset
    __I uint32_t GISR;          // 0x04C
    __IO uint8_t VTFIDR[4];     // 0x050
    uint8_t RESERVED0[12];
    __IO uint32_t VTFADDR[4];   // 0x060
    uint8_t RESERVED1[0x90];
    __O uint32_t IENR[8];       // 0x100: write 1 = enable
    uint8_t RESERVED2[0x60];
    __O uint32_t IRER[8];       // 0x180: write 1 = disable
    uint8_t RESERVED3[0x60];
    __O uint32_t IPSR[8];       // 0x200
    uint8_t RESERVED4[0x60];
    __O uint32_t IPRR[8];       // 0x280
    uint8_t RESERVED5[0x60];
    __IO uint32_t IACTR[8];     // 0x300
    uint8_t RESERVED6[0xE0];
    __IO uint8_t IPRIOR[256];   // 0x400
    uint8_t RESERVED7[0x810];
    __IO uint32_t SCTLR;        // 0xD10
} PFIC_Type;

#define PFIC ((PFIC_Type *) 0xE000E000)
#define NVIC PFIC
#define NVIC_KEY1 ((uint32_t) 0xFA050000)
#define NVIC_KEY2 ((uint32_t) 0xBCAF0000)
#define NVIC_KEY3 ((uint32_t) 0xBEEF0000)

static inline __attribute__((always_inline)) void NVIC_EnableIRQ(IRQn_Type IRQn) {
    NVIC->IENR[((uint32_t) (IRQn) >> 5)] = (1 << ((uint32_t) (IRQn) &0x1F));
}

// As WCH does it: a fence.i after the disable write, so the interrupt is really off before the
// next instruction (the PFIC write is not otherwise ordered with the pipeline). Found missing by
// `make regcheck` in the first version of this header.
static inline __attribute__((always_inline)) void NVIC_DisableIRQ(IRQn_Type IRQn) {
    NVIC->IRER[((uint32_t) (IRQn) >> 5)] = (1 << ((uint32_t) (IRQn) &0x1F));
    __asm volatile("fence.i");
}

// --- SysTick (RM 7.5.5, base 0xE000F000): 64-bit counter ---------------------------------------
typedef struct {
    __IO uint32_t CTLR;
    __IO uint32_t SR;
    __IO uint64_t CNT; // CNTL @+0x08, CNTH @+0x0C
    __IO uint64_t CMP; // CMPLR @+0x10, CMPHR @+0x14
} SysTick_Type;
#define SysTick ((SysTick_Type *) 0xE000F000)

// --- memory map (RM 1.2) ------------------------------------------------------------------------
#define PERIPH_BASE ((uint32_t) 0x40000000)
#define APB1PERIPH_BASE (PERIPH_BASE)
#define APB2PERIPH_BASE (PERIPH_BASE + 0x10000)
#define AHBPERIPH_BASE (PERIPH_BASE + 0x20000)

#define TIM2_BASE (APB1PERIPH_BASE + 0x0000)
#define IWDG_BASE (APB1PERIPH_BASE + 0x3000)
#define AFIO_BASE (APB2PERIPH_BASE + 0x0000)
#define GPIOA_BASE (APB2PERIPH_BASE + 0x0800)
#define GPIOB_BASE (APB2PERIPH_BASE + 0x0C00)
#define GPIOC_BASE (APB2PERIPH_BASE + 0x1000)
#define ADC1_BASE (APB2PERIPH_BASE + 0x2400)
#define DMA1_BASE (AHBPERIPH_BASE + 0x0000)
#define DMA1_Channel1_BASE (AHBPERIPH_BASE + 0x0008)
#define RCC_BASE (AHBPERIPH_BASE + 0x1000)
#define FLASH_R_BASE (AHBPERIPH_BASE + 0x2000)
#define USBFS_BASE (AHBPERIPH_BASE + 0x3400)

// --- ADC (RM 10.3) -------------------------------------------------------------------------------
typedef struct {
    __IO uint32_t STATR;   // 0x00
    __IO uint32_t CTLR1;   // 0x04
    __IO uint32_t CTLR2;   // 0x08
    __IO uint32_t SAMPTR1; // 0x0C
    __IO uint32_t SAMPTR2; // 0x10
    __IO uint32_t IOFR1;
    __IO uint32_t IOFR2;
    __IO uint32_t IOFR3;
    __IO uint32_t IOFR4;
    __IO uint32_t WDHTR;
    __IO uint32_t WDLTR;
    __IO uint32_t RSQR1;   // 0x2C
    __IO uint32_t RSQR2;   // 0x30
    __IO uint32_t RSQR3;   // 0x34
    __IO uint32_t ISQR;
    __IO uint32_t IDATAR1;
    __IO uint32_t IDATAR2;
    __IO uint32_t IDATAR3;
    __IO uint32_t IDATAR4;
    __IO uint32_t RDATAR;  // 0x4C
    __IO uint32_t CTLR3;   // 0x50
    __IO uint32_t WDTR1;
    __IO uint32_t WDTR2;
    __IO uint32_t WDTR3;
} ADC_TypeDef;

// --- DMA (RM 9.3) --------------------------------------------------------------------------------
typedef struct {
    __IO uint32_t CFGR;
    __IO uint32_t CNTR;
    __IO uint32_t PADDR;
    __IO uint32_t MADDR;
} DMA_Channel_TypeDef;

typedef struct {
    __IO uint32_t INTFR;
    __IO uint32_t INTFCR;
} DMA_TypeDef;

// --- FLASH (RM 20.3) -----------------------------------------------------------------------------
typedef struct {
    __IO uint32_t ACTLR;         // 0x00
    __IO uint32_t KEYR;          // 0x04
    __IO uint32_t OBKEYR;        // 0x08 (never written by this firmware)
    __IO uint32_t STATR;         // 0x0C: BOOT_MODE = bit 14
    __IO uint32_t CTLR;          // 0x10: LOCK = bit 7
    __IO uint32_t ADDR;          // 0x14
    uint32_t RESERVED;
    __IO uint32_t OBR;           // 0x1C
    __IO uint32_t WPR;           // 0x20
    __IO uint32_t MODEKEYR;      // 0x24
    __IO uint32_t BOOT_MODEKEYR; // 0x28
} FLASH_TypeDef;

#define FLASH_ACTLR_LATENCY ((uint8_t) 0x03)
#define FLASH_ACTLR_LATENCY_2 ((uint8_t) 0x02)

// --- GPIO and AFIO (RM 8.3) ----------------------------------------------------------------------
typedef struct {
    __IO uint32_t CFGLR; // pins 0-7, 4 bits each
    __IO uint32_t CFGHR; // pins 8-15
    __IO uint32_t INDR;
    __IO uint32_t OUTDR;
    __IO uint32_t BSHR;
    __IO uint32_t BCR;
    __IO uint32_t LCKR;
    __IO uint32_t CFGXR; // pins 16-23
    __IO uint32_t BSXR;
} GPIO_TypeDef;

typedef struct {
    uint32_t RESERVED0;
    __IO uint32_t PCFR1;
    __IO uint32_t EXTICR[2];
    uint32_t RESERVED1;
    uint32_t RESERVED2;
    __IO uint32_t CTLR; // 0x18
} AFIO_TypeDef;

#define AFIO_CTLR_UDM_PUE ((uint32_t) 0x00000003)      // PC16/UDM pull-up mode
#define AFIO_CTLR_UDP_PUE ((uint32_t) 0x0000000C)      // PC17/UDP pull-up mode (11 = 1.5 kOhm)
#define AFIO_CTLR_USB_PHY_V33 ((uint32_t) 0x00000040)  // USB PHY from VDD (3.3 V operation)
#define AFIO_CTLR_USB_IOEN ((uint32_t) 0x00000080)     // PC16/PC17 as USB
#define AFIO_CTLR_USBPD_PHY_V33 ((uint32_t) 0x00000100) // PC14/PC15 PD PHY from VDD

// --- IWDG (RM 5.3) -------------------------------------------------------------------------------
typedef struct {
    __IO uint32_t CTLR;
    __IO uint32_t PSCR;
    __IO uint32_t RLDR;
    __IO uint32_t STATR;
} IWDG_TypeDef;

// --- RCC (RM 3.4) --------------------------------------------------------------------------------
typedef struct {
    __IO uint32_t CTLR;      // 0x00
    __IO uint32_t CFGR0;     // 0x04
    __IO uint32_t RESERVED0;
    __IO uint32_t APB2PRSTR; // 0x0C
    __IO uint32_t APB1PRSTR; // 0x10
    __IO uint32_t AHBPCENR;  // 0x14
    __IO uint32_t APB2PCENR; // 0x18
    __IO uint32_t APB1PCENR; // 0x1C
    __IO uint32_t RESERVED1;
    __IO uint32_t RSTSCKR;   // 0x24
    __IO uint32_t AHBRSTR;   // 0x28
} RCC_TypeDef;

#define RCC_HPRE ((uint32_t) 0x000000F0)
#define RCC_HPRE_DIV1 ((uint32_t) 0x00000000)
#define RCC_DMA1EN ((uint32_t) 0x00000001)   // AHBPCENR
#define RCC_USBFS ((uint32_t) 0x00001000)    // AHBPCENR
#define RCC_AFIOEN ((uint32_t) 0x00000001)   // APB2PCENR
#define RCC_IOPAEN ((uint32_t) 0x00000004)
#define RCC_IOPBEN ((uint32_t) 0x00000008)
#define RCC_IOPCEN ((uint32_t) 0x00000010)
#define RCC_ADC1EN ((uint32_t) 0x00000200)
#define RCC_ADC1RST ((uint32_t) 0x00000200)  // APB2PRSTR
#define RCC_TIM2EN ((uint32_t) 0x00000001)   // APB1PCENR
#define RCC_RMVF ((uint32_t) 0x01000000)     // RSTSCKR
#define RCC_PINRSTF ((uint32_t) 0x04000000)
#define RCC_PORRSTF ((uint32_t) 0x08000000)
#define RCC_SFTRSTF ((uint32_t) 0x10000000)
#define RCC_IWDGRSTF ((uint32_t) 0x20000000)
#define RCC_WWDGRSTF ((uint32_t) 0x40000000)
#define RCC_LPWRRSTF ((uint32_t) 0x80000000)

// --- TIM1/TIM2 (RM 12.4): 16-bit registers on a 32-bit stride ------------------------------------
typedef struct {
    __IO uint16_t CTLR1;     // 0x00
    uint16_t RESERVED0;
    __IO uint16_t CTLR2;     // 0x04
    uint16_t RESERVED1;
    __IO uint16_t SMCFGR;    // 0x08
    uint16_t RESERVED2;
    __IO uint16_t DMAINTENR; // 0x0C
    uint16_t RESERVED3;
    __IO uint16_t INTFR;     // 0x10
    uint16_t RESERVED4;
    __IO uint16_t SWEVGR;    // 0x14
    uint16_t RESERVED5;
    __IO uint16_t CHCTLR1;   // 0x18
    uint16_t RESERVED6;
    __IO uint16_t CHCTLR2;   // 0x1C
    uint16_t RESERVED7;
    __IO uint16_t CCER;      // 0x20
    uint16_t RESERVED8;
    __IO uint16_t CNT;       // 0x24
    uint16_t RESERVED9;
    __IO uint16_t PSC;       // 0x28
    uint16_t RESERVED10;
    __IO uint16_t ATRLR;     // 0x2C
    uint16_t RESERVED11;
    __IO uint16_t RPTCR;     // 0x30
    uint16_t RESERVED12;
    __IO uint32_t CH1CVR;    // 0x34
    __IO uint32_t CH2CVR;
    __IO uint32_t CH3CVR;
    __IO uint32_t CH4CVR;
    __IO uint16_t BDTR;      // 0x44
    uint16_t RESERVED17;
    __IO uint16_t DMACFGR;
    uint16_t RESERVED18;
    __IO uint16_t DMAADR;
    uint16_t RESERVED19;
    __IO uint16_t SPEC;
    uint16_t RESERVED20;
} TIM_TypeDef;

// --- USBFS device controller (RM 18.2) -----------------------------------------------------------
typedef struct {
    __IO uint8_t BASE_CTRL;  // 0x00
    __IO uint8_t UDEV_CTRL;  // 0x01
    __IO uint8_t INT_EN;     // 0x02
    __IO uint8_t DEV_ADDR;   // 0x03
    uint8_t RESERVED0;
    __IO uint8_t MIS_ST;     // 0x05
    __IO uint8_t INT_FG;     // 0x06
    __IO uint8_t INT_ST;     // 0x07
    __IO uint16_t RX_LEN;    // 0x08
    uint16_t RESERVED1;
    __IO uint8_t UEP4_1_MOD; // 0x0C
    __IO uint8_t UEP2_3_MOD; // 0x0D
    __IO uint8_t UEP567_MOD; // 0x0E
    uint8_t RESERVED2;
    __IO uint32_t UEP0_DMA;  // 0x10
    __IO uint32_t UEP1_DMA;
    __IO uint32_t UEP2_DMA;
    __IO uint32_t UEP3_DMA;
    union { __IO uint32_t UEP0_CTRL; struct { __IO uint16_t UEP0_TX_LEN; __IO uint16_t UEP0_CTRL_H; }; }; // 0x20
    union { __IO uint32_t UEP1_CTRL; struct { __IO uint16_t UEP1_TX_LEN; __IO uint16_t UEP1_CTRL_H; }; };
    union { __IO uint32_t UEP2_CTRL; struct { __IO uint16_t UEP2_TX_LEN; __IO uint16_t UEP2_CTRL_H; }; };
    union { __IO uint32_t UEP3_CTRL; struct { __IO uint16_t UEP3_TX_LEN; __IO uint16_t UEP3_CTRL_H; }; };
    union { __IO uint32_t UEP4_CTRL; struct { __IO uint16_t UEP4_TX_LEN; __IO uint16_t UEP4_CTRL_H; }; }; // 0x30
    uint32_t RESERVED3[8];
    __IO uint32_t UEP5_DMA;  // 0x54
    __IO uint32_t UEP6_DMA;
    __IO uint32_t UEP7_DMA;
    uint32_t RESERVED11;
    union { __IO uint32_t UEP5_CTRL; struct { __IO uint16_t UEP5_TX_LEN; __IO uint16_t UEP5_CTRL_H; }; }; // 0x64
    union { __IO uint32_t UEP6_CTRL; struct { __IO uint16_t UEP6_TX_LEN; __IO uint16_t UEP6_CTRL_H; }; };
    union { __IO uint32_t UEP7_CTRL; struct { __IO uint16_t UEP7_TX_LEN; __IO uint16_t UEP7_CTRL_H; }; };
    __IO uint32_t UEPX_MOD;  // 0x70
} USBFSD_TypeDef;

// --- instances -------------------------------------------------------------------------------------
#define TIM2 ((TIM_TypeDef *) TIM2_BASE)
#define IWDG ((IWDG_TypeDef *) IWDG_BASE)
#define AFIO ((AFIO_TypeDef *) AFIO_BASE)
#define GPIOA ((GPIO_TypeDef *) GPIOA_BASE)
#define GPIOB ((GPIO_TypeDef *) GPIOB_BASE)
#define GPIOC ((GPIO_TypeDef *) GPIOC_BASE)
#define ADC1 ((ADC_TypeDef *) ADC1_BASE)
#define DMA1 ((DMA_TypeDef *) DMA1_BASE)
#define DMA1_Channel1 ((DMA_Channel_TypeDef *) DMA1_Channel1_BASE)
#define RCC ((RCC_TypeDef *) RCC_BASE)
#define FLASH ((FLASH_TypeDef *) FLASH_R_BASE)
#define USBFSD ((USBFSD_TypeDef *) USBFS_BASE)

#endif
