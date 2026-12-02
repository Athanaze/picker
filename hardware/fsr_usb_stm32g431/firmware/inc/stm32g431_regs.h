/**
 * @file stm32g431_regs.h
 * @brief Zero-SDK, RM0440 Rev 9 & DS12589 Rev 6 verified register definitions
 *        for STM32G431CBT6 (LQFP-48, picker Rev-B fsr_usb_stm32g431).
 *
 * Every peripheral base address, struct register offset, IRQ number, and
 * bitfield has been verified directly against ST RM0440 Rev 9 and DS12589 Rev 6.
 *
 * When compiled with -DHOST_TEST on a host PC, the peripheral base-address
 * constants remain exact RM0440 addresses for static/unit verification while
 * peripheral pointer macros (GPIOA, OPAMP3, ADC1, ...) redirect to in-RAM mock
 * register blocks so unit tests execute the actual firmware drivers directly.
 */
#ifndef STM32G431_REGS_H
#define STM32G431_REGS_H

#include <stdint.h>

#define __IO volatile

/* ============================================================================
 * 1. Memory Map Base Addresses (RM0440 Rev 9 Table 1 & Table 4)
 * ============================================================================
 */
#define FLASH_BASE_ADDR         0x08000000UL
#define FLASH_SIZE_BYTES        (128UL * 1024UL)
#define SRAM_BASE_ADDR          0x20000000UL
#define SRAM_SIZE_BYTES         (32UL * 1024UL)
#define STM32G4_SYSMEM_BASE     0x1FFF0000UL    /* ST ROM USB-DFU bootloader */

/* Factory calibration & 96-bit unique ID in System Memory (DS12589 / RM0440) */
#define UID_BASE_ADDR           0x1FFF7590UL
#define TS_CAL1_ADDR            0x1FFF75A8UL    /* 30 C @ VDDA = 3.0 V */
#define VREFINT_CAL_ADDR        0x1FFF75AAUL    /* 30 C @ VDDA = 3.0 V */
#define TS_CAL2_ADDR            0x1FFF75CAUL    /* 130 C @ VDDA = 3.0 V */

#define PERIPH_BASE             0x40000000UL
#define APB1PERIPH_BASE         PERIPH_BASE
#define APB2PERIPH_BASE         (PERIPH_BASE + 0x00010000UL)
#define AHB1PERIPH_BASE         (PERIPH_BASE + 0x00020000UL)
#define AHB2PERIPH_BASE         (PERIPH_BASE + 0x08000000UL)

/* APB1 peripherals */
#define TIM2_BASE               (APB1PERIPH_BASE + 0x0000UL)    /* 0x40000000 */
#define TIM3_BASE               (APB1PERIPH_BASE + 0x0400UL)    /* 0x40000400 */
#define TIM6_BASE               (APB1PERIPH_BASE + 0x1000UL)    /* 0x40001000 */
#define CRS_BASE                (APB1PERIPH_BASE + 0x2000UL)    /* 0x40002000 */
#define I2C1_BASE               (APB1PERIPH_BASE + 0x5400UL)    /* 0x40005400 */
#define USB_BASE                (APB1PERIPH_BASE + 0x5C00UL)    /* 0x40005C00 */
#define USB_PMAADDR             (APB1PERIPH_BASE + 0x6000UL)    /* 0x40006000 (1 KB 16-bit PMA) */
#define PWR_BASE                (APB1PERIPH_BASE + 0x7000UL)    /* 0x40007000 */

/* APB2 peripherals */
#define SYSCFG_BASE             (APB2PERIPH_BASE + 0x0000UL)    /* 0x40010000 */
#define OPAMP1_BASE             (APB2PERIPH_BASE + 0x0300UL)    /* 0x40010300 */
#define OPAMP2_BASE             (APB2PERIPH_BASE + 0x0304UL)    /* 0x40010304 */
#define OPAMP3_BASE             (APB2PERIPH_BASE + 0x0308UL)    /* 0x40010308 */
#define EXTI_BASE               (APB2PERIPH_BASE + 0x0400UL)    /* 0x40010400 */
#define SPI1_BASE               (APB2PERIPH_BASE + 0x3000UL)    /* 0x40013000 */
#define USART1_BASE             (APB2PERIPH_BASE + 0x3800UL)    /* 0x40013800 */

/* AHB1 peripherals */
#define DMA1_BASE               (AHB1PERIPH_BASE + 0x0000UL)    /* 0x40020000 */
#define DMA1_Channel1_BASE      (DMA1_BASE       + 0x0008UL)    /* 0x40020008 */
#define DMA1_Channel2_BASE      (DMA1_BASE       + 0x001CUL)    /* 0x4002001C */
#define DMA1_Channel3_BASE      (DMA1_BASE       + 0x0030UL)    /* 0x40020030 */
#define DMA1_Channel4_BASE      (DMA1_BASE       + 0x0044UL)    /* 0x40020044 */
#define DMA1_Channel5_BASE      (DMA1_BASE       + 0x0058UL)    /* 0x40020058 */
#define DMA1_Channel6_BASE      (DMA1_BASE       + 0x006CUL)    /* 0x4002006C */
#define DMAMUX1_BASE            (AHB1PERIPH_BASE + 0x0800UL)    /* 0x40020800 */
#define RCC_BASE                (AHB1PERIPH_BASE + 0x1000UL)    /* 0x40021000 */
#define FLASH_R_BASE            (AHB1PERIPH_BASE + 0x2000UL)    /* 0x40022000 */

/* AHB2 peripherals */
#define GPIOA_BASE              (AHB2PERIPH_BASE + 0x0000UL)    /* 0x48000000 */
#define GPIOB_BASE              (AHB2PERIPH_BASE + 0x0400UL)    /* 0x48000400 */
#define GPIOF_BASE              (AHB2PERIPH_BASE + 0x1400UL)    /* 0x48001400 */
#define GPIOG_BASE              (AHB2PERIPH_BASE + 0x1800UL)    /* 0x48001800 */
#define ADC1_BASE               (AHB2PERIPH_BASE + 0x08000000UL)/* 0x50000000 */
#define ADC2_BASE               (AHB2PERIPH_BASE + 0x08000100UL)/* 0x50000100 */
#define ADC12_COMMON_BASE       (AHB2PERIPH_BASE + 0x08000300UL)/* 0x50000300 */

/* ARM Cortex-M4 Core System Control Space */
#define SCB_BASE                0xE000ED00UL
#define NVIC_BASE               0xE000E100UL

/* ============================================================================
 * 2. NVIC IRQ Numbers (RM0440 Rev 9 Table 103, STM32G431 Cat. 2)
 * ============================================================================
 */
typedef enum {
    EXTI0_IRQn          = 6,
    EXTI1_IRQn          = 7,
    DMA1_Channel1_IRQn  = 11,
    DMA1_Channel2_IRQn  = 12,
    DMA1_Channel3_IRQn  = 13,
    DMA1_Channel4_IRQn  = 14,
    DMA1_Channel5_IRQn  = 15,
    DMA1_Channel6_IRQn  = 16,
    USB_HP_IRQn         = 19,
    USB_LP_IRQn         = 20,
    TIM2_IRQn           = 28,
    TIM3_IRQn           = 29,
    TIM6_DAC_IRQn       = 54
} IRQn_Type;

/* ============================================================================
 * 3. Peripheral Register Structures (RM0440 Rev 9 exact offsets)
 * ============================================================================
 */

typedef struct {
    __IO uint32_t CPUID;        /* 0x00 */
    __IO uint32_t ICSR;         /* 0x04 */
    __IO uint32_t VTOR;         /* 0x08 */
    __IO uint32_t AIRCR;        /* 0x0C */
    __IO uint32_t SCR;          /* 0x10 */
    __IO uint32_t CCR;          /* 0x14 */
    __IO uint8_t  SHPR[12];     /* 0x18..0x23 */
    __IO uint32_t SHCSR;        /* 0x24 */
    uint32_t      RESERVED[24]; /* 0x28..0x84 */
    __IO uint32_t CPACR;        /* 0x88 */
} SCB_TypeDef;

typedef struct {
    __IO uint32_t ISER[8];      /* 0x000..0x01C */
    uint32_t      RESERVED0[24];
    __IO uint32_t ICER[8];      /* 0x080..0x09C */
    uint32_t      RESERVED1[24];
    __IO uint32_t ISPR[8];      /* 0x100..0x11C */
    uint32_t      RESERVED2[24];
    __IO uint32_t ICPR[8];      /* 0x180..0x19C */
    uint32_t      RESERVED3[24];
    __IO uint32_t IABR[8];      /* 0x200..0x21C */
    uint32_t      RESERVED4[56];
    __IO uint8_t  IPR[240];     /* 0x300..0x3EF */
} NVIC_TypeDef;

typedef struct {
    __IO uint32_t ACR;          /* 0x00 */
    __IO uint32_t PDKEYR;       /* 0x04 */
    __IO uint32_t KEYR;         /* 0x08 */
    __IO uint32_t OPTKEYR;      /* 0x0C */
    __IO uint32_t SR;           /* 0x10 */
    __IO uint32_t CR;           /* 0x14 */
    __IO uint32_t ECCR;         /* 0x18 */
    uint32_t      RESERVED1;    /* 0x1C */
    __IO uint32_t OPTR;         /* 0x20 */
} FLASH_TypeDef;

typedef struct {
    __IO uint32_t CR1;          /* 0x00 */
    __IO uint32_t CR2;          /* 0x04 */
    __IO uint32_t CR3;          /* 0x08 */
    __IO uint32_t CR4;          /* 0x0C */
    __IO uint32_t SR1;          /* 0x10 */
    __IO uint32_t SR2;          /* 0x14 */
    __IO uint32_t SCR;          /* 0x18 */
    uint32_t      RESERVED0;    /* 0x1C */
    __IO uint32_t PUCRA;        /* 0x20 */
    __IO uint32_t PDCRA;        /* 0x24 */
    __IO uint32_t PUCRB;        /* 0x28 */
    __IO uint32_t PDCRB;        /* 0x2C */
    __IO uint32_t PUCRC;        /* 0x30 */
    __IO uint32_t PDCRC;        /* 0x34 */
    __IO uint32_t PUCRD;        /* 0x38 */
    __IO uint32_t PDCRD;        /* 0x3C */
    __IO uint32_t PUCRE;        /* 0x40 */
    __IO uint32_t PDCRE;        /* 0x44 */
    __IO uint32_t PUCRF;        /* 0x48 */
    __IO uint32_t PDCRF;        /* 0x4C */
    __IO uint32_t PUCRG;        /* 0x50 */
    __IO uint32_t PDCRG;        /* 0x54 */
    uint32_t      RESERVED1[10];/* 0x58..0x7C */
    __IO uint32_t CR5;          /* 0x80 */
} PWR_TypeDef;

typedef struct {
    __IO uint32_t CR;           /* 0x00 */
    __IO uint32_t ICSCR;        /* 0x04 */
    __IO uint32_t CFGR;         /* 0x08 */
    __IO uint32_t PLLCFGR;      /* 0x0C */
    uint32_t      RESERVED0;    /* 0x10 */
    uint32_t      RESERVED1;    /* 0x14 */
    __IO uint32_t CIER;         /* 0x18 */
    __IO uint32_t CIFR;         /* 0x1C */
    __IO uint32_t CICR;         /* 0x20 */
    uint32_t      RESERVED2;    /* 0x24 */
    __IO uint32_t AHB1RSTR;     /* 0x28 */
    __IO uint32_t AHB2RSTR;     /* 0x2C */
    __IO uint32_t AHB3RSTR;     /* 0x30 */
    uint32_t      RESERVED3;    /* 0x34 */
    __IO uint32_t APB1RSTR1;    /* 0x38 */
    __IO uint32_t APB1RSTR2;    /* 0x3C */
    __IO uint32_t APB2RSTR;     /* 0x40 */
    uint32_t      RESERVED4;    /* 0x44 */
    __IO uint32_t AHB1ENR;      /* 0x48 */
    __IO uint32_t AHB2ENR;      /* 0x4C */
    __IO uint32_t AHB3ENR;      /* 0x50 */
    uint32_t      RESERVED5;    /* 0x54 */
    __IO uint32_t APB1ENR1;     /* 0x58 */
    __IO uint32_t APB1ENR2;     /* 0x5C */
    __IO uint32_t APB2ENR;      /* 0x60 */
    uint32_t      RESERVED6;    /* 0x64 */
    __IO uint32_t AHB1SMENR;    /* 0x68 */
    __IO uint32_t AHB2SMENR;    /* 0x6C */
    __IO uint32_t AHB3SMENR;    /* 0x70 */
    uint32_t      RESERVED7;    /* 0x74 */
    __IO uint32_t APB1SMENR1;   /* 0x78 */
    __IO uint32_t APB1SMENR2;   /* 0x7C */
    __IO uint32_t APB2SMENR;    /* 0x80 */
    uint32_t      RESERVED8;    /* 0x84 */
    __IO uint32_t CCIPR;        /* 0x88 */
    uint32_t      RESERVED9;    /* 0x8C */
    __IO uint32_t BDCR;         /* 0x90 */
    __IO uint32_t CSR;          /* 0x94 */
    __IO uint32_t CRRCR;        /* 0x98 */
    __IO uint32_t CCIPR2;       /* 0x9C */
} RCC_TypeDef;

typedef struct {
    __IO uint32_t CR;           /* 0x00 */
    __IO uint32_t CFGR;         /* 0x04 */
    __IO uint32_t ISR;          /* 0x08 */
    __IO uint32_t ICR;          /* 0x0C */
} CRS_TypeDef;

typedef struct {
    __IO uint32_t MODER;        /* 0x00 */
    __IO uint32_t OTYPER;       /* 0x04 */
    __IO uint32_t OSPEEDR;      /* 0x08 */
    __IO uint32_t PUPDR;        /* 0x0C */
    __IO uint32_t IDR;          /* 0x10 */
    __IO uint32_t ODR;          /* 0x14 */
    __IO uint32_t BSRR;         /* 0x18 */
    __IO uint32_t LCKR;         /* 0x1C */
    __IO uint32_t AFR[2];       /* 0x20..0x24 */
    __IO uint32_t BRR;          /* 0x28 */
} GPIO_TypeDef;

typedef struct {
    __IO uint32_t MEMRMP;       /* 0x00 */
    __IO uint32_t CFGR1;        /* 0x04 */
    __IO uint32_t EXTICR[4];    /* 0x08..0x14 */
    __IO uint32_t SCSR;         /* 0x18 */
    __IO uint32_t CFGR2;        /* 0x1C */
    __IO uint32_t SWPR;         /* 0x20 */
    __IO uint32_t SKR;          /* 0x24 */
} SYSCFG_TypeDef;

typedef struct {
    __IO uint32_t IMR1;         /* 0x00 */
    __IO uint32_t EMR1;         /* 0x04 */
    __IO uint32_t RTSR1;        /* 0x08 */
    __IO uint32_t FTSR1;        /* 0x0C */
    __IO uint32_t SWIER1;       /* 0x10 */
    __IO uint32_t PR1;          /* 0x14 */
    uint32_t      RESERVED1;    /* 0x18 */
    uint32_t      RESERVED2;    /* 0x1C */
    __IO uint32_t IMR2;         /* 0x20 */
    __IO uint32_t EMR2;         /* 0x24 */
    __IO uint32_t RTSR2;        /* 0x28 */
    __IO uint32_t FTSR2;        /* 0x2C */
    __IO uint32_t SWIER2;       /* 0x30 */
    __IO uint32_t PR2;          /* 0x34 */
} EXTI_TypeDef;

typedef struct {
    __IO uint32_t CR1;          /* 0x00 */
    __IO uint32_t CR2;          /* 0x04 */
    __IO uint32_t SMCR;         /* 0x08 */
    __IO uint32_t DIER;         /* 0x0C */
    __IO uint32_t SR;           /* 0x10 */
    __IO uint32_t EGR;          /* 0x14 */
    __IO uint32_t CCMR1;        /* 0x18 */
    __IO uint32_t CCMR2;        /* 0x1C */
    __IO uint32_t CCER;         /* 0x20 */
    __IO uint32_t CNT;          /* 0x24 */
    __IO uint32_t PSC;          /* 0x28 */
    __IO uint32_t ARR;          /* 0x2C */
} TIM_TypeDef;

typedef struct {
    __IO uint32_t ISR;          /* 0x00 */
    __IO uint32_t IER;          /* 0x04 */
    __IO uint32_t CR;           /* 0x08 */
    __IO uint32_t CFGR;         /* 0x0C */
    __IO uint32_t CFGR2;        /* 0x10 */
    __IO uint32_t SMPR1;        /* 0x14 */
    __IO uint32_t SMPR2;        /* 0x18 */
    uint32_t      RESERVED1;    /* 0x1C */
    __IO uint32_t TR1;          /* 0x20 */
    __IO uint32_t TR2;          /* 0x24 */
    __IO uint32_t TR3;          /* 0x28 */
    uint32_t      RESERVED2;    /* 0x2C */
    __IO uint32_t SQR1;         /* 0x30 */
    __IO uint32_t SQR2;         /* 0x34 */
    __IO uint32_t SQR3;         /* 0x38 */
    __IO uint32_t SQR4;         /* 0x3C */
    __IO uint32_t DR;           /* 0x40 */
    uint32_t      RESERVED3[2]; /* 0x44..0x48 */
    __IO uint32_t JSQR;         /* 0x4C */
    uint32_t      RESERVED4[24];/* 0x50..0xAC */
    __IO uint32_t DIFSEL;       /* 0xB0 */
    __IO uint32_t CALFACT;      /* 0xB4 */
} ADC_TypeDef;

typedef struct {
    __IO uint32_t CSR;          /* 0x00 (offset 0x300 from ADC1) */
    uint32_t      RESERVED1;    /* 0x04 */
    __IO uint32_t CCR;          /* 0x08 */
    __IO uint32_t CDR;          /* 0x0C */
} ADC_Common_TypeDef;

typedef struct {
    __IO uint32_t CSR;          /* 0x00 */
    uint32_t      RESERVED[5];  /* 0x04..0x14 */
    __IO uint32_t TCMR;         /* 0x18 */
} OPAMP_TypeDef;

typedef struct {
    __IO uint32_t ISR;          /* 0x00 */
    __IO uint32_t IFCR;         /* 0x04 */
} DMA_TypeDef;

typedef struct {
    __IO uint32_t CCR;          /* 0x00 */
    __IO uint32_t CNDTR;        /* 0x04 */
    __IO uint32_t CPAR;         /* 0x08 */
    __IO uint32_t CMAR;         /* 0x0C */
} DMA_Channel_TypeDef;

typedef struct {
    __IO uint32_t CCR;          /* 0x00 */
} DMAMUX_Channel_TypeDef;

typedef struct {
    __IO uint32_t CR1;          /* 0x00 */
    __IO uint32_t CR2;          /* 0x04 */
    __IO uint32_t SR;           /* 0x08 */
    __IO uint32_t DR;           /* 0x0C */
    __IO uint32_t CRCPR;        /* 0x10 */
    __IO uint32_t RXCRCR;       /* 0x14 */
    __IO uint32_t TXCRCR;       /* 0x18 */
    __IO uint32_t I2SCFGR;      /* 0x1C */
    __IO uint32_t I2SPR;        /* 0x20 */
} SPI_TypeDef;

typedef struct {
    __IO uint32_t CR1;          /* 0x00 */
    __IO uint32_t CR2;          /* 0x04 */
    __IO uint32_t OAR1;         /* 0x08 */
    __IO uint32_t OAR2;         /* 0x0C */
    __IO uint32_t TIMINGR;      /* 0x10 */
    __IO uint32_t TIMEOUTR;     /* 0x14 */
    __IO uint32_t ISR;          /* 0x18 */
    __IO uint32_t ICR;          /* 0x1C */
    __IO uint32_t PECR;         /* 0x20 */
    __IO uint32_t RXDR;         /* 0x24 */
    __IO uint32_t TXDR;         /* 0x28 */
} I2C_TypeDef;

typedef struct {
    __IO uint16_t EP0R;         /* 0x00 */
    uint16_t      RESERVED0;
    __IO uint16_t EP1R;         /* 0x04 */
    uint16_t      RESERVED1;
    __IO uint16_t EP2R;         /* 0x08 */
    uint16_t      RESERVED2;
    __IO uint16_t EP3R;         /* 0x0C */
    uint16_t      RESERVED3;
    __IO uint16_t EP4R;         /* 0x10 */
    uint16_t      RESERVED4;
    __IO uint16_t EP5R;         /* 0x14 */
    uint16_t      RESERVED5;
    __IO uint16_t EP6R;         /* 0x18 */
    uint16_t      RESERVED6;
    __IO uint16_t EP7R;         /* 0x1C */
    uint16_t      RESERVED7[17];
    __IO uint16_t CNTR;         /* 0x40 */
    uint16_t      RESERVED8;
    __IO uint16_t ISTR;         /* 0x44 */
    uint16_t      RESERVED9;
    __IO uint16_t FNR;          /* 0x48 */
    uint16_t      RESERVEDA;
    __IO uint16_t DADDR;        /* 0x4C */
    uint16_t      RESERVEDB;
    __IO uint16_t BTABLE;       /* 0x50 */
    uint16_t      RESERVEDC;
    __IO uint16_t LPMCSR;       /* 0x54 */
    uint16_t      RESERVEDD;
    __IO uint16_t BCDR;         /* 0x58 */
    uint16_t      RESERVEDE;
} USB_TypeDef;

/* ============================================================================
 * 4. Peripheral Instances (Hardware MMIO vs Host Test Mocks)
 * ============================================================================
 */
#ifndef HOST_TEST

#define SCB             ((SCB_TypeDef *)SCB_BASE)
#define NVIC            ((NVIC_TypeDef *)NVIC_BASE)
#define FLASH           ((FLASH_TypeDef *)FLASH_R_BASE)
#define PWR             ((PWR_TypeDef *)PWR_BASE)
#define RCC             ((RCC_TypeDef *)RCC_BASE)
#define CRS             ((CRS_TypeDef *)CRS_BASE)
#define GPIOA           ((GPIO_TypeDef *)GPIOA_BASE)
#define GPIOB           ((GPIO_TypeDef *)GPIOB_BASE)
#define GPIOF           ((GPIO_TypeDef *)GPIOF_BASE)
#define GPIOG           ((GPIO_TypeDef *)GPIOG_BASE)
#define SYSCFG          ((SYSCFG_TypeDef *)SYSCFG_BASE)
#define EXTI            ((EXTI_TypeDef *)EXTI_BASE)
#define TIM2            ((TIM_TypeDef *)TIM2_BASE)
#define TIM3            ((TIM_TypeDef *)TIM3_BASE)
#define TIM6            ((TIM_TypeDef *)TIM6_BASE)
#define ADC1            ((ADC_TypeDef *)ADC1_BASE)
#define ADC2            ((ADC_TypeDef *)ADC2_BASE)
#define ADC12_COMMON    ((ADC_Common_TypeDef *)ADC12_COMMON_BASE)
#define OPAMP3          ((OPAMP_TypeDef *)OPAMP3_BASE)
#define DMA1            ((DMA_TypeDef *)DMA1_BASE)
#define DMA1_Channel1   ((DMA_Channel_TypeDef *)DMA1_Channel1_BASE)
#define DMA1_Channel2   ((DMA_Channel_TypeDef *)DMA1_Channel2_BASE)
#define DMA1_Channel3   ((DMA_Channel_TypeDef *)DMA1_Channel3_BASE)
#define DMA1_Channel4   ((DMA_Channel_TypeDef *)DMA1_Channel4_BASE)
#define DMA1_Channel5   ((DMA_Channel_TypeDef *)DMA1_Channel5_BASE)
#define DMA1_Channel6   ((DMA_Channel_TypeDef *)DMA1_Channel6_BASE)
#define DMAMUX1_Ch(n)   ((DMAMUX_Channel_TypeDef *)(DMAMUX1_BASE + ((uint32_t)(n) * 4UL)))
#define SPI1            ((SPI_TypeDef *)SPI1_BASE)
#define I2C1            ((I2C_TypeDef *)I2C1_BASE)
#define USB             ((USB_TypeDef *)USB_BASE)
#define USB_PMA_U16     ((__IO uint16_t *)USB_PMAADDR)
#define USB_EPR(ep)     (*((__IO uint16_t *)(USB_BASE + ((uint32_t)(ep) * 4UL))))

static inline uint16_t stm32_read_vrefint_cal(void) { return *(const uint16_t *)VREFINT_CAL_ADDR; }
static inline uint16_t stm32_read_ts_cal1(void)     { return *(const uint16_t *)TS_CAL1_ADDR; }
static inline uint16_t stm32_read_ts_cal2(void)     { return *(const uint16_t *)TS_CAL2_ADDR; }
static inline uint32_t stm32_read_uid_word(uint32_t i) { return ((const uint32_t *)UID_BASE_ADDR)[i]; }

#else /* HOST_TEST: in-RAM mock peripheral register blocks */

typedef struct {
    SCB_TypeDef             scb;
    NVIC_TypeDef            nvic;
    FLASH_TypeDef           flash;
    PWR_TypeDef             pwr;
    RCC_TypeDef             rcc;
    CRS_TypeDef             crs;
    GPIO_TypeDef            gpioa;
    GPIO_TypeDef            gpiob;
    GPIO_TypeDef            gpiof;
    GPIO_TypeDef            gpiog;
    SYSCFG_TypeDef          syscfg;
    EXTI_TypeDef            exti;
    TIM_TypeDef             tim2;
    TIM_TypeDef             tim3;
    TIM_TypeDef             tim6;
    ADC_TypeDef             adc1;
    ADC_TypeDef             adc2;
    ADC_Common_TypeDef      adc12_common;
    OPAMP_TypeDef           opamp3;
    DMA_TypeDef             dma1;
    DMA_Channel_TypeDef     dma1_ch[6];
    DMAMUX_Channel_TypeDef  dmamux1_ch[6];
    SPI_TypeDef             spi1;
    I2C_TypeDef             i2c1;
    USB_TypeDef             usb;
    uint16_t                usb_pma[512];
    uint16_t                vrefint_cal;
    uint16_t                ts_cal1;
    uint16_t                ts_cal2;
    uint32_t                uid[3];
} stm32_mock_hw_t;

extern stm32_mock_hw_t g_mock_hw;

#define SCB             (&g_mock_hw.scb)
#define NVIC            (&g_mock_hw.nvic)
#define FLASH           (&g_mock_hw.flash)
#define PWR             (&g_mock_hw.pwr)
#define RCC             (&g_mock_hw.rcc)
#define CRS             (&g_mock_hw.crs)
#define GPIOA           (&g_mock_hw.gpioa)
#define GPIOB           (&g_mock_hw.gpiob)
#define GPIOF           (&g_mock_hw.gpiof)
#define GPIOG           (&g_mock_hw.gpiog)
#define SYSCFG          (&g_mock_hw.syscfg)
#define EXTI            (&g_mock_hw.exti)
#define TIM2            (&g_mock_hw.tim2)
#define TIM3            (&g_mock_hw.tim3)
#define TIM6            (&g_mock_hw.tim6)
#define ADC1            (&g_mock_hw.adc1)
#define ADC2            (&g_mock_hw.adc2)
#define ADC12_COMMON    (&g_mock_hw.adc12_common)
#define OPAMP3          (&g_mock_hw.opamp3)
#define DMA1            (&g_mock_hw.dma1)
#define DMA1_Channel1   (&g_mock_hw.dma1_ch[0])
#define DMA1_Channel2   (&g_mock_hw.dma1_ch[1])
#define DMA1_Channel3   (&g_mock_hw.dma1_ch[2])
#define DMA1_Channel4   (&g_mock_hw.dma1_ch[3])
#define DMA1_Channel5   (&g_mock_hw.dma1_ch[4])
#define DMA1_Channel6   (&g_mock_hw.dma1_ch[5])
#define DMAMUX1_Ch(n)   (&g_mock_hw.dmamux1_ch[(n)])
#define SPI1            (&g_mock_hw.spi1)
#define I2C1            (&g_mock_hw.i2c1)
#define USB             (&g_mock_hw.usb)
#define USB_PMA_U16     (g_mock_hw.usb_pma)
#define USB_EPR(ep)     (*((__IO uint16_t *)((uint8_t *)&g_mock_hw.usb + ((uint32_t)(ep) * 4UL))))

static inline uint16_t stm32_read_vrefint_cal(void) { return g_mock_hw.vrefint_cal; }
static inline uint16_t stm32_read_ts_cal1(void)     { return g_mock_hw.ts_cal1; }
static inline uint16_t stm32_read_ts_cal2(void)     { return g_mock_hw.ts_cal2; }
static inline uint32_t stm32_read_uid_word(uint32_t i) { return g_mock_hw.uid[i]; }

#endif /* HOST_TEST */

/* ============================================================================
 * 5. Verified Bitfield Macros (RM0440 Rev 9)
 * ============================================================================
 */

/* SCB / NVIC */
#define SCB_AIRCR_VECTKEY_VAL       (0x05FAUL << 16)
#define SCB_AIRCR_SYSRESETREQ       (1UL << 2)
#define SCB_CPACR_FPU_FULL          (0xFUL << 20)   /* CP10 & CP11 full access */

/* FLASH_ACR */
#define FLASH_ACR_LATENCY_Pos       0U
#define FLASH_ACR_LATENCY_Msk       (0xFUL << 0)
#define FLASH_ACR_LATENCY_4WS       (4UL << 0)      /* 170 MHz Range 1 Boost */
#define FLASH_ACR_PRFTEN            (1UL << 8)
#define FLASH_ACR_ICEN              (1UL << 9)
#define FLASH_ACR_DCEN              (1UL << 10)

/* PWR */
#define PWR_CR1_VOS_Pos             9U
#define PWR_CR1_VOS_Msk             (0x3UL << 9)
#define PWR_CR1_VOS_RANGE1          (0x1UL << 9)
#define PWR_SR2_VOSF                (1UL << 10)
#define PWR_CR5_R1MODE              (1UL << 8)      /* 0 = Range 1 Boost (>150 MHz) */

/* RCC_CR */
#define RCC_CR_HSION                (1UL << 8)
#define RCC_CR_HSIRDY               (1UL << 10)
#define RCC_CR_PLLON                (1UL << 24)
#define RCC_CR_PLLRDY               (1UL << 25)

/* RCC_CFGR */
#define RCC_CFGR_SW_Msk             (0x3UL << 0)
#define RCC_CFGR_SW_HSI             (0x1UL << 0)
#define RCC_CFGR_SW_PLL             (0x3UL << 0)
#define RCC_CFGR_SWS_Msk            (0x3UL << 2)
#define RCC_CFGR_SWS_PLL            (0x3UL << 2)
#define RCC_CFGR_HPRE_Msk           (0xFUL << 4)
#define RCC_CFGR_HPRE_DIV1          (0x0UL << 4)
#define RCC_CFGR_HPRE_DIV2          (0x8UL << 4)
#define RCC_CFGR_PPRE1_Msk          (0x7UL << 8)
#define RCC_CFGR_PPRE2_Msk          (0x7UL << 11)

/* RCC_PLLCFGR */
#define RCC_PLLCFGR_PLLSRC_HSI16    (0x2UL << 0)
#define RCC_PLLCFGR_PLLM_Pos        4U              /* PLLM = reg + 1 */
#define RCC_PLLCFGR_PLLN_Pos        8U              /* PLLN = 8..127 */
#define RCC_PLLCFGR_PLLPEN          (1UL << 16)
#define RCC_PLLCFGR_PLLQEN          (1UL << 20)
#define RCC_PLLCFGR_PLLREN          (1UL << 24)
#define RCC_PLLCFGR_PLLR_Pos        25U             /* 00=/2, 01=/4, 10=/6, 11=/8 */

/* RCC_AHB1ENR */
#define RCC_AHB1ENR_DMA1EN          (1UL << 0)
#define RCC_AHB1ENR_DMA2EN          (1UL << 1)
#define RCC_AHB1ENR_DMAMUX1EN       (1UL << 2)

/* RCC_AHB2ENR */
#define RCC_AHB2ENR_GPIOAEN         (1UL << 0)
#define RCC_AHB2ENR_GPIOBEN         (1UL << 1)
#define RCC_AHB2ENR_GPIOFEN         (1UL << 5)
#define RCC_AHB2ENR_GPIOGEN         (1UL << 6)
#define RCC_AHB2ENR_ADC12EN         (1UL << 13)

/* RCC_APB1ENR1 */
#define RCC_APB1ENR1_TIM2EN         (1UL << 0)
#define RCC_APB1ENR1_TIM3EN         (1UL << 1)
#define RCC_APB1ENR1_TIM6EN         (1UL << 4)
#define RCC_APB1ENR1_CRSEN          (1UL << 8)
#define RCC_APB1ENR1_I2C1EN         (1UL << 21)
#define RCC_APB1ENR1_USBEN          (1UL << 23)
#define RCC_APB1ENR1_PWREN          (1UL << 28)

/* RCC_APB2ENR */
#define RCC_APB2ENR_SYSCFGEN        (1UL << 0)
#define RCC_APB2ENR_SPI1EN          (1UL << 12)
#define RCC_APB2ENR_USART1EN        (1UL << 14)

/* RCC_CCIPR */
#define RCC_CCIPR_I2C1SEL_Pos       12U
#define RCC_CCIPR_I2C1SEL_Msk       (0x3UL << 12)
#define RCC_CCIPR_I2C1SEL_HSI16     (0x2UL << 12)   /* RM0440 §7.4.26: 10 = HSI16 */
#define RCC_CCIPR_CLK48SEL_Pos      26U
#define RCC_CCIPR_CLK48SEL_Msk      (0x3UL << 26)
#define RCC_CCIPR_CLK48SEL_HSI48    (0x0UL << 26)   /* 00 = HSI48 */
#define RCC_CCIPR_ADC12SEL_Pos      28U
#define RCC_CCIPR_ADC12SEL_Msk      (0x3UL << 28)
#define RCC_CCIPR_ADC12SEL_SYSCLK   (0x2UL << 28)   /* 10 = SYSCLK */

/* RCC_CRRCR */
#define RCC_CRRCR_HSI48ON           (1UL << 0)
#define RCC_CRRCR_HSI48RDY          (1UL << 1)

/* CRS */
#define CRS_CR_CEN                  (1UL << 5)
#define CRS_CR_AUTOTRIMEN           (1UL << 6)
#define CRS_CFGR_RELOAD_Pos         0U
#define CRS_CFGR_FELIM_Pos          16U
#define CRS_CFGR_SYNCSRC_Pos        28U
#define CRS_CFGR_SYNCSRC_USBSOF     (0x2UL << 28)   /* 10 = USB SOF */
#define CRS_ISR_SYNCOKF             (1UL << 0)

/* GPIO Modes / Speeds */
#define GPIO_MODER_INPUT            0U
#define GPIO_MODER_OUTPUT           1U
#define GPIO_MODER_AF               2U
#define GPIO_MODER_ANALOG           3U

#define GPIO_SPEED_LOW              0U
#define GPIO_SPEED_MEDIUM           1U              /* Mandatory for SPI1 PA4-PA7! */
#define GPIO_SPEED_HIGH             2U
#define GPIO_SPEED_VERY_HIGH        3U

#define GPIO_PUPD_NONE              0U
#define GPIO_PUPD_UP                1U
#define GPIO_PUPD_DOWN              2U

/* TIM */
#define TIM_CR1_CEN                 (1UL << 0)
#define TIM_CR1_ARPE                (1UL << 7)
#define TIM_CR2_MMS_UPDATE          (0x2UL << 4)    /* TRGO on Update event */
#define TIM_EGR_UG                  (1UL << 0)

/* ADC */
#define ADC_ISR_ADRDY               (1UL << 0)
#define ADC_ISR_EOC                 (1UL << 2)
#define ADC_ISR_EOS                 (1UL << 3)
#define ADC_ISR_OVR                 (1UL << 4)

#define ADC_CR_ADEN                 (1UL << 0)
#define ADC_CR_ADDIS                (1UL << 1)
#define ADC_CR_ADSTART              (1UL << 2)
#define ADC_CR_ADSTP                (1UL << 4)
#define ADC_CR_ADVREGEN             (1UL << 28)
#define ADC_CR_DEEPPWD              (1UL << 29)
#define ADC_CR_ADCALDIF             (1UL << 30)
#define ADC_CR_ADCAL                (1UL << 31)

#define ADC_CFGR_DMAEN              (1UL << 0)
#define ADC_CFGR_DMACFG_CIRC        (1UL << 1)
#define ADC_CFGR_EXTSEL_Pos         5U
#define ADC_CFGR_EXTSEL_Msk         (0x1FUL << 5)
#define ADC_CFGR_EXTSEL_TIM3_TRGO   (4UL << 5)      /* RM0440 Table 162: EXT4 = TIM3_TRGO */
#define ADC_CFGR_EXTSEL_TIM6_TRGO   (13UL << 5)     /* RM0440 Table 162: EXT13 = TIM6_TRGO */
#define ADC_CFGR_EXTEN_Pos          10U
#define ADC_CFGR_EXTEN_RISING       (1UL << 10)
#define ADC_CFGR_OVRMOD             (1UL << 12)
#define ADC_CFGR_CONT               (1UL << 13)

#define ADC_CFGR2_ROVSE             (1UL << 0)
#define ADC_CFGR2_OVSR_Pos          2U
#define ADC_CFGR2_OVSR_Msk          (0x7UL << 2)
#define ADC_CFGR2_OVSR_2X           (0UL << 2)
#define ADC_CFGR2_OVSR_4X           (1UL << 2)
#define ADC_CFGR2_OVSR_8X           (2UL << 2)
#define ADC_CFGR2_OVSR_16X          (3UL << 2)
#define ADC_CFGR2_OVSR_32X          (4UL << 2)
#define ADC_CFGR2_OVSR_64X          (5UL << 2)
#define ADC_CFGR2_OVSR_128X         (6UL << 2)
#define ADC_CFGR2_OVSR_256X         (7UL << 2)
#define ADC_CFGR2_OVSS_Pos          5U
#define ADC_CFGR2_OVSS_Msk          (0xFUL << 5)

/* ADC_SMPRx 3-bit sample time codes (RM0440 §21.7.6) */
#define ADC_SMP_2C5                 0U
#define ADC_SMP_6C5                 1U
#define ADC_SMP_12C5                2U
#define ADC_SMP_24C5                3U
#define ADC_SMP_47C5                4U
#define ADC_SMP_92C5                5U
#define ADC_SMP_247C5               6U              /* 247.5 cycles (5.82 us @ 42.5 MHz) */
#define ADC_SMP_640C5               7U

/* ADC12_COMMON->CCR */
#define ADC_CCR_CKMODE_Pos          16U
#define ADC_CCR_CKMODE_HCLK_DIV4    (3UL << 16)     /* Synchronous HCLK/4 = 42.5 MHz */
#define ADC_CCR_PRESC_Pos           18U
#define ADC_CCR_PRESC_DIV4          (2UL << 18)
#define ADC_CCR_VREFEN              (1UL << 22)
#define ADC_CCR_VSENSESEL           (1UL << 23)

/* OPAMP_CSR (RM0440 Table 204) */
#define OPAMP_CSR_OPAEN             (1UL << 0)
#define OPAMP_CSR_FORCEVP           (1UL << 1)
#define OPAMP_CSR_VPSEL_Pos         2U
#define OPAMP_CSR_VPSEL_Msk         (0x3UL << 2)
#define OPAMP_CSR_USERTRIM          (1UL << 4)
#define OPAMP_CSR_VMSEL_Pos         5U
#define OPAMP_CSR_VMSEL_Msk         (0x3UL << 5)
#define OPAMP_CSR_OPAHSM            (1UL << 7)      /* High-speed mode */
#define OPAMP_CSR_OPAINTOEN         (1UL << 8)      /* Internal output -> ADC2_IN18 */
#define OPAMP_CSR_PGGAIN_Pos        14U
#define OPAMP_CSR_PGGAIN_Msk        (0x1FUL << 14)

/* DMA_CCR */
#define DMA_CCR_EN                  (1UL << 0)
#define DMA_CCR_TCIE                (1UL << 1)
#define DMA_CCR_HTIE                (1UL << 2)
#define DMA_CCR_TEIE                (1UL << 3)
#define DMA_CCR_DIR                 (1UL << 4)      /* 0=P->M, 1=M->P */
#define DMA_CCR_CIRC                (1UL << 5)
#define DMA_CCR_PINC                (1UL << 6)
#define DMA_CCR_MINC                (1UL << 7)
#define DMA_CCR_PSIZE_8BIT          (0UL << 8)
#define DMA_CCR_PSIZE_16BIT         (1UL << 8)
#define DMA_CCR_MSIZE_8BIT          (0UL << 10)
#define DMA_CCR_MSIZE_16BIT         (1UL << 10)
#define DMA_CCR_PL_HIGH             (2UL << 12)
#define DMA_CCR_PL_VERY_HIGH        (3UL << 12)

/* DMA1 ISR / IFCR channel flags (channel 1..6 -> shift = (ch-1)*4) */
#define DMA_ISR_GIF(ch)             (1UL << (((ch) - 1U) * 4U + 0U))
#define DMA_ISR_TCIF(ch)            (1UL << (((ch) - 1U) * 4U + 1U))
#define DMA_ISR_HTIF(ch)            (1UL << (((ch) - 1U) * 4U + 2U))
#define DMA_ISR_TEIF(ch)            (1UL << (((ch) - 1U) * 4U + 3U))

/* SPI */
#define SPI_CR1_CPHA                (1UL << 0)
#define SPI_CR1_CPOL                (1UL << 1)
#define SPI_CR1_MSTR                (1UL << 2)
#define SPI_CR1_BR_Pos              3U
#define SPI_CR1_BR_DIV16            (3UL << 3)      /* 170 MHz / 16 = 10.625 MHz */
#define SPI_CR1_SPE                 (1UL << 6)
#define SPI_CR1_SSI                 (1UL << 8)
#define SPI_CR1_SSM                 (1UL << 9)

#define SPI_CR2_RXDMAEN             (1UL << 0)
#define SPI_CR2_TXDMAEN             (1UL << 1)
#define SPI_CR2_DS_8BIT             (7UL << 8)
#define SPI_CR2_FRXTH               (1UL << 12)     /* 8-bit RXNE threshold */

#define SPI_SR_RXNE                 (1UL << 0)
#define SPI_SR_TXE                  (1UL << 1)
#define SPI_SR_BSY                  (1UL << 7)

/* I2C */
#define I2C_CR1_PE                  (1UL << 0)
#define I2C_CR2_SADD_Pos            0U
#define I2C_CR2_RD_WRN              (1UL << 10)
#define I2C_CR2_START               (1UL << 13)
#define I2C_CR2_STOP                (1UL << 14)
#define I2C_CR2_NBYTES_Pos          16U
#define I2C_CR2_AUTOEND             (1UL << 25)

#define I2C_ISR_TXE                 (1UL << 0)
#define I2C_ISR_TXIS                (1UL << 1)
#define I2C_ISR_RXNE                (1UL << 2)
#define I2C_ISR_NACKF               (1UL << 4)
#define I2C_ISR_STOPF               (1UL << 5)
#define I2C_ISR_TC                  (1UL << 6)
#define I2C_ISR_BUSY                (1UL << 15)

#define I2C_ICR_NACKCF              (1UL << 4)
#define I2C_ICR_STOPCF              (1UL << 5)

/* USB 2.0 FS (RM0440 §44.6) */
#define USB_CNTR_FRES               0x0001U
#define USB_CNTR_PDWN               0x0002U
#define USB_CNTR_LPMODE             0x0004U
#define USB_CNTR_FSUSP              0x0008U
#define USB_CNTR_RESUME             0x0010U
#define USB_CNTR_ESOFM              0x0100U
#define USB_CNTR_SOFM               0x0200U
#define USB_CNTR_RESETM             0x0400U
#define USB_CNTR_SUSPM              0x0800U
#define USB_CNTR_WKUPM              0x1000U
#define USB_CNTR_ERRM               0x2000U
#define USB_CNTR_PMAOVRM            0x4000U
#define USB_CNTR_CTRM               0x8000U

#define USB_ISTR_EP_ID              0x000FU
#define USB_ISTR_DIR                0x0010U
#define USB_ISTR_ESOF               0x0100U
#define USB_ISTR_SOF                0x0200U
#define USB_ISTR_RESET              0x0400U
#define USB_ISTR_SUSP               0x0800U
#define USB_ISTR_WKUP               0x1000U
#define USB_ISTR_ERR                0x2000U
#define USB_ISTR_PMAOVR             0x4000U
#define USB_ISTR_CTR                0x8000U

#define USB_DADDR_ADD_Msk           0x007FU
#define USB_DADDR_EF                0x0080U
#define USB_BCDR_DPPU               0x8000U

#define USB_EP_ADDR_Msk             0x000FU
#define USB_EP_TX_Msk               0x0030U
#define USB_EP_TX_DIS               0x0000U
#define USB_EP_TX_STALL             0x0010U
#define USB_EP_TX_NAK               0x0020U
#define USB_EP_TX_VALID             0x0030U
#define USB_EP_DTOG_TX              0x0040U
#define USB_EP_CTR_TX               0x0080U
#define USB_EP_KIND                 0x0100U
#define USB_EP_TYPE_Msk             0x0600U
#define USB_EP_TYPE_BULK            0x0000U
#define USB_EP_TYPE_CONTROL         0x0200U
#define USB_EP_TYPE_ISO             0x0400U
#define USB_EP_TYPE_INTERRUPT       0x0600U
#define USB_EP_SETUP                0x0800U
#define USB_EP_RX_Msk               0x3000U
#define USB_EP_RX_DIS               0x0000U
#define USB_EP_RX_STALL             0x1000U
#define USB_EP_RX_NAK               0x2000U
#define USB_EP_RX_VALID             0x3000U
#define USB_EP_DTOG_RX              0x4000U
#define USB_EP_CTR_RX               0x8000U
#define USB_EPREG_RW_Msk            (USB_EP_TYPE_Msk | USB_EP_KIND | USB_EP_ADDR_Msk)

/* ============================================================================
 * 6. Inline GPIO & NVIC Helpers
 * ============================================================================
 */
static inline void gpio_set_mode(GPIO_TypeDef *port, uint32_t pin, uint32_t mode) {
    uint32_t shift = pin * 2U;
    port->MODER = (port->MODER & ~(0x3UL << shift)) | ((mode & 0x3UL) << shift);
}

static inline void gpio_set_speed(GPIO_TypeDef *port, uint32_t pin, uint32_t speed) {
    uint32_t shift = pin * 2U;
    port->OSPEEDR = (port->OSPEEDR & ~(0x3UL << shift)) | ((speed & 0x3UL) << shift);
}

static inline void gpio_set_pupd(GPIO_TypeDef *port, uint32_t pin, uint32_t pupd) {
    uint32_t shift = pin * 2U;
    port->PUPDR = (port->PUPDR & ~(0x3UL << shift)) | ((pupd & 0x3UL) << shift);
}

static inline void gpio_set_af(GPIO_TypeDef *port, uint32_t pin, uint32_t af) {
    uint32_t idx = (pin >= 8U) ? 1U : 0U;
    uint32_t shift = (pin & 7U) * 4U;
    port->AFR[idx] = (port->AFR[idx] & ~(0xFUL << shift)) | ((af & 0xFUL) << shift);
}

static inline void gpio_set_pin(GPIO_TypeDef *port, uint32_t pin) {
    port->BSRR = (1UL << pin);
}

static inline void gpio_clear_pin(GPIO_TypeDef *port, uint32_t pin) {
    port->BSRR = (1UL << (pin + 16U));
}

static inline void nvic_enable_irq(IRQn_Type irqn) {
    uint32_t n = (uint32_t)irqn;
    NVIC->ISER[n >> 5] = (1UL << (n & 31U));
}

static inline void nvic_disable_irq(IRQn_Type irqn) {
    uint32_t n = (uint32_t)irqn;
    NVIC->ICER[n >> 5] = (1UL << (n & 31U));
}

static inline void nvic_set_priority(IRQn_Type irqn, uint8_t prio) {
    NVIC->IPR[(uint32_t)irqn] = (uint8_t)(prio << 4);
}

static inline void cpu_irq_disable(void) {
#ifndef HOST_TEST
    __asm volatile ("cpsid i" ::: "memory");
#endif
}

static inline void cpu_irq_enable(void) {
#ifndef HOST_TEST
    __asm volatile ("cpsie i" ::: "memory");
#endif
}

static inline void cpu_dsb(void) {
#ifndef HOST_TEST
    __asm volatile ("dsb 0xF" ::: "memory");
#endif
}

static inline void cpu_isb(void) {
#ifndef HOST_TEST
    __asm volatile ("isb 0xF" ::: "memory");
#endif
}

static inline void cpu_wfi(void) {
#ifndef HOST_TEST
    __asm volatile ("wfi" ::: "memory");
#endif
}

/* Shared SRAM .noinit magic for clean software DFU reboot */
#define DFU_BOOT_MAGIC          0xDEADB007UL
extern volatile uint32_t g_dfu_boot_magic;

#endif /* STM32G431_REGS_H */
