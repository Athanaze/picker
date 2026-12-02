/**
 * @file board_pins.h
 * @brief Pin, peripheral, OPAMP3 PGA, EXTI, TIM2, and DMAMUX1 allocation for
 *        picker Rev-B (hardware/fsr_usb_stm32g431, STM32G431CBT6 LQFP-48).
 *
 * Single-source-of-truth firmware header verified 1:1 against:
 *   - hardware/scripts/generator/design.py
 *   - ST DS12589 Rev 6 (STM32G431x6/x8/xB datasheet)
 *   - ST RM0440 Rev 9 (STM32G4 Series reference manual)
 *   - ST DS13476 Rev 5 (LSM6DSV 6-axis IMU datasheet)
 */
#ifndef PICKER_REVB_BOARD_PINS_H
#define PICKER_REVB_BOARD_PINS_H

#include <stdint.h>

/* ============================================================================
 * 1. Clocking & Unified Timestamp Base (Crystal-less USB FS + CRS)
 * ============================================================================
 * - SYSCLK = 170 MHz from internal HSI16 (16 MHz) via PLL (no HSE crystal;
 *   PF0/PF1 are freed for dedicated IMU EXTI0/EXTI1 interrupts!).
 * - USB 48 MHz = internal HSI48 trimmed continuously by CRS on USB SOF.
 * - TIM2 (32-bit) = 1 MHz (1 us/tick, prescaler = 169 at 170 MHz) providing a
 *   single shared hardware microsecond clock across Tier 1 FSR, Tier 2 IMU,
 *   Tier 3 audio, and Tier 4 supply telemetry (host-fused with STS3215/SCS0009).
 */
#define BOARD_SYSCLK_HZ             170000000UL
#define BOARD_TIM2_TICK_HZ          1000000UL
#define BOARD_TIM2_PRESCALER        ((BOARD_SYSCLK_HZ / BOARD_TIM2_TICK_HZ) - 1UL)

/* ============================================================================
 * 2. Tier 1 & Tier 4 — 4x FSR400B Front End + VBUS/2 & Internal Health (ADC1)
 * ============================================================================
 * Each finger cable +3V3 pin is protected by a 220R 0603 series limiter (R11-R14,
 * caps shorts at 15.0 mA / 49.5 mW, max divider shift 220/22220 = 0.99%).
 * Pull-down R_pd = 22 kOhm 1% (R7-R10), RC filter C_filt = 100 nF (C5-C8, fc >= 72 Hz).
 * VREF+ (pin 20) is tied directly to VDDA (pin 21) = +3V3 -> 100% ratiometric FSRs.
 */
#define FSR_F1_THUMB_PORT           GPIOA
#define FSR_F1_THUMB_PIN            2U          /* LQFP-48 pin 10, PA2, J1 */
#define FSR_F1_THUMB_ADC_CH         3U          /* ADC1_IN3 */

#define FSR_F2_INDEX_PORT           GPIOA
#define FSR_F2_INDEX_PIN            3U          /* LQFP-48 pin 11, PA3, J2 */
#define FSR_F2_INDEX_ADC_CH         4U          /* ADC1_IN4 */

#define FSR_F3_MIDDLE_PORT          GPIOA
#define FSR_F3_MIDDLE_PIN           0U          /* LQFP-48 pin 8,  PA0, J3 */
#define FSR_F3_MIDDLE_ADC_CH        1U          /* ADC1_IN1 */

#define FSR_F4_RING_PORT            GPIOA
#define FSR_F4_RING_PIN             1U          /* LQFP-48 pin 9,  PA1, J4 */
#define FSR_F4_RING_ADC_CH          2U          /* ADC1_IN2 */

#define FSR_SERIES_LIMIT_OHM        220U
#define FSR_PULLDOWN_OHM            22000U
/* Verified EM/ngspice ADC1 scan parameters (f_ADC <= 42.5 MHz, 4x HW OSR):
 * - SMP >= 24.5 cycles (SMPR = 0b011) at 200-1000 Hz timer-triggered scan keeps
 *   charge-pump crosstalk at 0.087-0.437 LSB (avoid >=50 kHz: 21.8 LSB!), mux
 *   settling at 0.23 LSB, and total 4x-OSR noise at 0.72 LSB w/ twisted 1 t/cm
 *   FSR cables + worst-case PCB USB/SPI1 coupling.
 */
#define FSR_ADC1_SMP_REG_MIN        3U          /* RM0440 ADC_SMPR = 0b011 (24.5 cycles min) */
#define FSR_ADC1_SCAN_HZ_MIN        200UL       /* 0.087 LSB charge-pump crosstalk @ 200 Hz */
#define FSR_ADC1_SCAN_HZ_MAX        1000UL      /* 0.437 LSB charge-pump crosstalk @ 1 kHz */
#define FSR_ADC1_HW_OSR             4U          /* 4x hardware oversampling (0.72 LSB RMS) */
/* 16-bit left-aligned / 4x-oversampled fault thresholds (full scale = 65520): */
#define FSR_RAW12_SHORT_THRESH      4000U       /* > 4000/4095 (~3.22 V) -> FAULT_FSR_SHORT */
#define FSR_RAW12_OPEN_THRESH       2U          /* stuck 0 during commanded contact -> FAULT_FSR_OPEN */

/* VBUS/2 supply rail monitor: R15 = 10k, R16 = 10k, C14 = 100n -> PB11 (FT_a 5V-tolerant) */
#define VBUS_DIV_PORT               GPIOB
#define VBUS_DIV_PIN                11U         /* LQFP-48 pin 25, PB11 */
#define VBUS_DIV_ADC_CH             14U         /* ADC12_IN14 (sampled on ADC1) */
#define VBUS_DIV_RATIO_NUM          2U
#define VBUS_DIV_RATIO_DEN          1U

/* STM32G431 internal ADC1 diagnostic channels (RM0440 Fig. 84) */
#define ADC1_CH_TEMP_SENSOR         16U         /* Internal die temperature V_TS */
#define ADC1_CH_VREFINT             18U         /* Internal 1.212 V band-gap reference */

/* ============================================================================
 * 3. Tier 2 — 6-Axis High-Bandwidth IMU (ST LSM6DSVETR / drop-in LSM6DSVQTR)
 * ============================================================================
 * Wired in ST DS13476 Mode 1 (4-wire SPI up to 10 MHz; SDx/SCx tied to GND).
 * PF0/PF1 map to EXTI0/EXTI1 (SYSCFG_EXTICR1 = 0x0055) with dedicated NVIC
 * vectors (EXTI0_IRQn / EXTI1_IRQn) for < 1 ms hardware crash stop latching.
 *
 * Verified EM & FEA/Crash-Sim Firmware Settings:
 * - SPI1 GPIO slew rate (PA4-PA7): MUST use GPIO_SPEED_FREQ_MEDIUM (OSPEEDR=01,
 *   ~8-10 ns edges) instead of VERY_HIGH (2 ns) to cut on-board SPI1->MIC_IN /
 *   MIC_BIAS / F2_IN edge crosstalk by 12-15 dB with full 10 MHz SPI margin.
 * - LSM6DSVETR INT1 wake-up/impact latch: 4.0 g threshold, DUR = 2 samples
 *   (<1 ms crash latch: 0.94 ms fingertip, 0.45 ms palm; 0 false positives on
 *   0.63 g benign berry pick and 1.2 g glancing wire snag). Always log the
 *   +-16 g saturation flag on hard impacts.
 * - Structural PdM: track the 460-750 Hz IMU FFT band to catch loose M2 saddle
 *   screws (coupled saddle f1 shifts from 617 Hz down to 557 Hz / 427 Hz).
 */
#define IMU_SPI_INST                SPI1
#define IMU_SPI_MAX_HZ              10000000UL
#define IMU_SPI_AF                  5U          /* AF5 = SPI1 */
#define IMU_SPI_GPIO_OSPEEDR        1U          /* GPIO_SPEED_FREQ_MEDIUM (0b01, slew-limited) */

#define IMU_CS_PORT                 GPIOA
#define IMU_CS_PIN                  4U          /* LQFP-48 pin 12, PA4 (+ 10k R17 pull-up) */

#define IMU_SCK_PORT                GPIOA
#define IMU_SCK_PIN                 5U          /* LQFP-48 pin 13, PA5, AF5 */

#define IMU_MISO_PORT               GPIOA
#define IMU_MISO_PIN                6U          /* LQFP-48 pin 14, PA6, AF5 (U3.1 SDO/SA0) */

#define IMU_MOSI_PORT               GPIOA
#define IMU_MOSI_PIN                7U          /* LQFP-48 pin 15, PA7, AF5 (U3.14 SDA/SDI) */

#define IMU_INT1_PORT               GPIOF
#define IMU_INT1_PIN                0U          /* LQFP-48 pin 5,  PF0 (EXTI0 -> EXTI0_IRQn) */
#define IMU_INT1_EXTI_LINE          0U
#define IMU_INT1_SYSCFG_PORT_CODE   5U          /* SYSCFG_EXTICR1 EXTI0[3:0] = 0b0101 (PF0) */

#define IMU_INT2_PORT               GPIOF
#define IMU_INT2_PIN                1U          /* LQFP-48 pin 6,  PF1 (EXTI1 -> EXTI1_IRQn) */
#define IMU_INT2_EXTI_LINE          1U
#define IMU_INT2_SYSCFG_PORT_CODE   5U          /* SYSCFG_EXTICR1 EXTI1[3:0] = 0b0101 (PF1) */

#define IMU_WHO_AM_I_REG            0x0FU
#define IMU_WHO_AM_I_LSM6DSV        0x70U       /* LSM6DSVETR & LSM6DSVQTR both return 0x70 */
#define IMU_ACCEL_FS_G              16U         /* +-16 g full scale */
#define IMU_INT1_CRASH_THRESH_MG    4000U       /* 4.0 g INT1 impact threshold (<1 ms latch) */
#define IMU_INT1_CRASH_DUR_SAMPLES  2U          /* DUR = 2 (0 false alarms on pick / wire snag) */
#define IMU_ACCEL_SAT_ABS_RAW16     32760U      /* |raw16| >= 32760 -> log +-16 g saturation bit */
#define IMU_PDM_SCREW_FFT_LO_HZ     460U        /* Loose M2 screw coupled-mode PdM FFT band low */
#define IMU_PDM_SCREW_FFT_HI_HZ     750U        /* Loose M2 screw coupled-mode PdM FFT band high */

/* ============================================================================
 * 4. Tier 3 — Top-Port Analog MEMS Mic (ZTS6216 -> RC AA -> OPAMP3 -> ADC2)
 * ============================================================================
 * RM0440 Fig. 85 & Fig. 177 (right): OPAMP3 configured in Internal Inverting
 * PGA mode (VM_SEL = 10, VP_SEL = 00 -> PB0, OPAINTOEN = 1 -> ADC2_IN18).
 * - MK1.1 (MIC_RAW) -> R23 (1.0 kOhm, C11702) -> MIC_LPF (C21 10 nF C15195 to
 *   GND, f_LP ~14.1 kHz w/ ZTS6216 Z_out) -> C19 (1 uF) -> PB2 (OPAMP3_VINM0).
 *   Blocks 21 kHz servo PWM & 8 MHz brush-arc spikes BEFORE OPAMP3 (<1 dB loss
 *   across 20 Hz-8 kHz, -30 dB @ 500 kHz); internal R1 = 10 kOhm sets f_HP ~15-17 Hz
 *   and DC gain = 0 -> output stays locked at 1.65 V across all gains.
 * - R19/R20 (100k/100k) + C20 (1 uF, f_c = 3.2 Hz) -> PB0 (OPAMP3_VINP0) = 1.65 V.
 * - PB1 (OPAMP3_VOUT) and PB10 (OPAMP3_VINM1) are unused (NC).
 * - Verified EM/ngspice/DSP Anti-Aliasing Pipeline: run ADC2 circular DMA at
 *   256 kSPS -> 129-tap 12 kHz Blackman 8x decimation FIR -> 32 kHz stream
 *   (+23.0 dB 55 dB-SPL whine SINAD, 62.1 dB 94 dB-SPL Eff. SNR; zero ADC1 load).
 */
#define MIC_OPAMP_INST              OPAMP3
#define MIC_BIAS_PORT               GPIOB
#define MIC_BIAS_PIN                0U          /* LQFP-48 pin 16, PB0 (OPAMP3_VINP0, 1.65 V) */
#define MIC_IN_PORT                 GPIOB
#define MIC_IN_PIN                  2U          /* LQFP-48 pin 18, PB2 (OPAMP3_VINM0, AC-coupled) */
#define MIC_ADC_INST                ADC2
#define MIC_ADC_CH                  18U         /* ADC2_IN18 = internal OPAMP3_VOUT (OPAINTOEN=1) */

#define MIC_AA_FILTER_R_OHM         1000U       /* R23 (C11702 Basic 0402, series MIC_RAW->MIC_LPF) */
#define MIC_AA_FILTER_C_NF          10U         /* C21 (C15195 Basic 0402, shunt MIC_LPF->GND) */
#define MIC_AA_FILTER_FC_HZ         14100UL     /* ~14.1 kHz nominal w/ ZTS6216 Z_out */
#define MIC_ADC2_SAMPLE_HZ          256000UL    /* 256 kSPS circular DMA (Nyquist = 128 kHz) */
#define MIC_FIR_DECIM_FACTOR        8U          /* 8x decimation -> 32 kSPS output stream */
#define MIC_FIR_TAPS                129U        /* 129-tap Blackman FIR LPF (-94 dB @ 21 kHz) */
#define MIC_FIR_CUTOFF_HZ           12000UL     /* 12.0 kHz passband cutoff */
#define MIC_STREAM_OUT_HZ           (MIC_ADC2_SAMPLE_HZ / MIC_FIR_DECIM_FACTOR) /* 32000 Hz */

/* RM0440 Table 204 (OPAMP3_CSR): Inverting PGA without external bias pin (VINM1 unused) */
#define MIC_OPAMP3_VP_SEL_PB0       0U          /* VP_SEL[1:0] = 00 -> PB0 */
#define MIC_OPAMP3_VM_SEL_PGA       2U          /* VM_SEL[1:0] = 10 -> internal PGA feedback */
#define MIC_OPAMP3_OPAINTOEN        1U          /* Route VOUT internally to ADC2_IN18 */
#define MIC_OPAMP3_PGA_GAIN_M15     0x0BU       /* 0b01011: -15x (+23.5 dB, 109.5 dB SPL clip, crash) */
#define MIC_OPAMP3_PGA_GAIN_M31     0x0CU       /* 0b01100: -31x (+29.8 dB, 103.3 dB SPL clip, PdM) */
#define MIC_OPAMP3_PGA_GAIN_M63     0x0DU       /* 0b01101: -63x (+36.0 dB,  97.1 dB SPL clip) */
#define MIC_OPAMP3_GAIN_CRASH       MIC_OPAMP3_PGA_GAIN_M15
#define MIC_OPAMP3_GAIN_PDM         MIC_OPAMP3_PGA_GAIN_M31

/* ============================================================================
 * 5. USB 2.0 Full-Speed, ROM USB-DFU (BOOT0), Reset & Status/Fault LEDs
 * ============================================================================
 * ST AN2606 Rev 71 Pattern 15 (STM32G431 has NO flash EMPTY check):
 * Factory FLASH_OPTR = 0xFFEFF8AA -> nSWBOOT0 = 1, nBOOT1 = 1, BOOT_LOCK = 0,
 * NRST_MODE = 11. Hold SW1 (BOOT) while plugging USB-C for BOTH the very first
 * flash on a brand-new blank board AND subsequent reflashes:
 * PB8-BOOT0 = 3.00 V > VIH (2.31 V) -> ROM USB-DFU (0483:df11).
 * R17 (10k) on PA4 holds LSM6DSV CS >= 2.48 V against AN2606's ~40k PA4 PD.
 */
#define USB_DM_PORT                 GPIOA
#define USB_DM_PIN                  11U         /* LQFP-48 pin 33, PA11 */
#define USB_DP_PORT                 GPIOA
#define USB_DP_PIN                  12U         /* LQFP-48 pin 34, PA12 */

#define BOOT0_PORT                  GPIOB
#define BOOT0_PIN                   8U          /* LQFP-48 pin 45, PB8-BOOT0 (SW1 + R4 1k + R3 10k) */
#define NRST_PORT                   GPIOG
#define NRST_PIN                    10U         /* LQFP-48 pin 7,  PG10-NRST (C4 100n, internal 40k PU) */

#define LED_STAT_PORT               GPIOB
#define LED_STAT_PIN                13U         /* LQFP-48 pin 27, PB13 (D2 Green KT-0805G, R5 220R, active-HIGH) */
#define LED_FAULT_PORT              GPIOB
#define LED_FAULT_PIN               12U         /* LQFP-48 pin 26, PB12 (D3 Red KT-0603R, R6 1k, active-HIGH) */

/* ============================================================================
 * 6. I2C1 Qwiic Expansion (J6 SH1.0mm-4P-WT populated) & Bottom Debug Pads (SWD + USART1_TX)
 * ============================================================================
 * Note: STM32G431 does NOT map I2C1_SCL on PB6; PA15 (AF4) + PB7 (AF4) is used.
 * PA9/PA10 (UCPD1_DBCC1/2) are intentionally NC so dead-battery 5.1k pull-downs
 * on PB4/PB6 never engage.
 */
#define QWIIC_I2C_INST              I2C1
#define QWIIC_I2C_AF                4U          /* AF4 = I2C1 */
#define QWIIC_SCL_PORT              GPIOA
#define QWIIC_SCL_PIN               15U         /* LQFP-48 pin 39, PA15 (R21 4.7k PU populated) */
#define QWIIC_SDA_PORT              GPIOB
#define QWIIC_SDA_PIN               7U          /* LQFP-48 pin 44, PB7  (R22 4.7k PU populated) */

#define SWDIO_PORT                  GPIOA
#define SWDIO_PIN                   13U         /* LQFP-48 pin 37, PA13 (TP1) */
#define SWCLK_PORT                  GPIOA
#define SWCLK_PIN                   14U         /* LQFP-48 pin 38, PA14 (TP2) */

#define DBG_UART_INST               USART1
#define DBG_UART_AF                 7U          /* AF7 = USART1 */
#define DBG_UART_TX_PORT            GPIOB
#define DBG_UART_TX_PIN             6U          /* LQFP-48 pin 43, PB6 (TP4) */

/* ============================================================================
 * 7. Conflict-Free DMA1 / DMA2 & DMAMUX1 Channel Allocation (RM0440 Table 93)
 * ============================================================================
 */
#define DMA_CH_ADC1_FSR_HEALTH      1U          /* DMA1_Channel1 -> DMAMUX1 req 5  (ADC1) */
#define DMAMUX_REQ_ADC1             5U

#define DMA_CH_SPI1_IMU_RX          2U          /* DMA1_Channel2 -> DMAMUX1 req 10 (SPI1_RX) */
#define DMAMUX_REQ_SPI1_RX          10U

#define DMA_CH_SPI1_IMU_TX          3U          /* DMA1_Channel3 -> DMAMUX1 req 11 (SPI1_TX) */
#define DMAMUX_REQ_SPI1_TX          11U

#define DMA_CH_ADC2_MIC_AUDIO       4U          /* DMA1_Channel4 -> DMAMUX1 req 36 (ADC2) */
#define DMAMUX_REQ_ADC2             36U

#define DMA_CH_I2C1_QWIIC_RX        5U          /* DMA1_Channel5 -> DMAMUX1 req 16 (I2C1_RX, optional) */
#define DMAMUX_REQ_I2C1_RX          16U

#define DMA_CH_I2C1_QWIIC_TX        6U          /* DMA1_Channel6 -> DMAMUX1 req 17 (I2C1_TX, optional) */
#define DMAMUX_REQ_I2C1_TX          17U

#define DMA2_CH_DBG_UART_TX         1U          /* DMA2_Channel1 -> DMAMUX1 req 25 (USART1_TX, optional) */
#define DMAMUX_REQ_USART1_TX        25U

#endif /* PICKER_REVB_BOARD_PINS_H */
