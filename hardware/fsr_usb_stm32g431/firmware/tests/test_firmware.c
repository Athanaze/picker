/**
 * @file test_firmware.c
 * @brief Comprehensive Host C11 Unit Test Suite for Picker Rev-B
 *        (fsr_usb_stm32g431 / STM32G431CBT6) Bare-Metal Firmware.
 *
 * Tests the ACTUAL firmware source files (clocks.c, adc_fsr.c, imu_lsm6dsv.c,
 * mic_audio.c, i2c_qwiic.c, usb_cdc.c, post.c, protocol.c) compiled with
 * -DHOST_TEST against an in-RAM mock STM32G431 MMIO register block.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"
#include "adc_fsr.h"
#include "imu_lsm6dsv.h"
#include "mic_audio.h"
#include "i2c_qwiic.h"
#include "usb_cdc.h"
#include "post.h"
#include "protocol.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* Mock hardware register block & DFU magic storage for HOST_TEST */
stm32_mock_hw_t g_mock_hw;
volatile uint32_t g_dfu_boot_magic = 0UL;

/* ISR prototypes under test */
extern void EXTI0_IRQHandler(void);
extern void EXTI1_IRQHandler(void);

static int g_pass = 0;
static int g_fail = 0;

#define CHECK(cond, msg) do {                                                \
    if (cond) {                                                              \
        g_pass++;                                                            \
    } else {                                                                 \
        g_fail++;                                                            \
        fprintf(stderr, "FAIL [%s:%d]: %s\n", __FILE__, __LINE__, (msg));    \
    }                                                                        \
} while (0)

static void reset_mock_hw(void) {
    memset(&g_mock_hw, 0, sizeof(g_mock_hw));
    /* STM32G431 RM0440 hardware reset values critical for verification: */
    g_mock_hw.pwr.CR5      = PWR_CR5_R1MODE;   /* Reset = 1 (Range 1 Normal; fw must clear -> Boost!) */
    g_mock_hw.gpioa.MODER  = 0xABFFFFFFUL;     /* Reset: PA13/14/15 AF, PA0..PA12 analog (incl PA9/PA10!) */
    g_mock_hw.gpiob.MODER  = 0xFFFFFEBFUL;
    g_mock_hw.gpiof.MODER  = 0xFFFFFFFFUL;
    /* Simulated factory calibration bytes (DS12589 typical @ 3.0 V) */
    g_mock_hw.vrefint_cal  = 1655U;            /* 1.212 V / 3.0 V * 4095 */
    g_mock_hw.ts_cal1      = 1037U;            /* 30 C @ 3.0 V */
    g_mock_hw.ts_cal2      = 1378U;            /* 130 C @ 3.0 V */
    g_mock_hw.uid[0]       = 0x004A0031UL;
    g_mock_hw.uid[1]       = 0x3532510EUL;
    g_mock_hw.uid[2]       = 0x20383431UL;
    /* Qwiic I2C1 pull-ups idle HIGH (PA15 & PB7) */
    g_mock_hw.gpioa.IDR    = (1UL << QWIIC_SCL_PIN);
    g_mock_hw.gpiob.IDR    = (1UL << QWIIC_SDA_PIN);
}

/* ============================================================================
 * Suite 1: Exact RM0440 Rev 9 Register Map, Offsets & Driver Init Verification
 * ============================================================================
 */
static void test_rm0440_registers_and_inits(void) {
    /* 1a. Verify exact RM0440 base addresses */
    CHECK(TIM2_BASE         == 0x40000000UL, "TIM2_BASE == 0x40000000");
    CHECK(TIM3_BASE         == 0x40000400UL, "TIM3_BASE == 0x40000400");
    CHECK(TIM6_BASE         == 0x40001000UL, "TIM6_BASE == 0x40001000");
    CHECK(CRS_BASE          == 0x40002000UL, "CRS_BASE == 0x40002000");
    CHECK(I2C1_BASE         == 0x40005400UL, "I2C1_BASE == 0x40005400");
    CHECK(USB_BASE          == 0x40005C00UL, "USB_BASE == 0x40005C00");
    CHECK(USB_PMAADDR       == 0x40006000UL, "USB_PMAADDR == 0x40006000");
    CHECK(PWR_BASE          == 0x40007000UL, "PWR_BASE == 0x40007000");
    CHECK(SYSCFG_BASE       == 0x40010000UL, "SYSCFG_BASE == 0x40010000");
    CHECK(OPAMP3_BASE       == 0x40010308UL, "OPAMP3_BASE == 0x40010308");
    CHECK(EXTI_BASE         == 0x40010400UL, "EXTI_BASE == 0x40010400");
    CHECK(SPI1_BASE         == 0x40013000UL, "SPI1_BASE == 0x40013000");
    CHECK(DMA1_BASE         == 0x40020000UL, "DMA1_BASE == 0x40020000");
    CHECK(DMA1_Channel1_BASE== 0x40020008UL, "DMA1_Channel1_BASE == 0x40020008");
    CHECK(DMA1_Channel4_BASE== 0x40020044UL, "DMA1_Channel4_BASE == 0x40020044");
    CHECK(DMAMUX1_BASE      == 0x40020800UL, "DMAMUX1_BASE == 0x40020800");
    CHECK(RCC_BASE          == 0x40021000UL, "RCC_BASE == 0x40021000");
    CHECK(FLASH_R_BASE      == 0x40022000UL, "FLASH_R_BASE == 0x40022000");
    CHECK(GPIOA_BASE        == 0x48000000UL, "GPIOA_BASE == 0x48000000");
    CHECK(GPIOB_BASE        == 0x48000400UL, "GPIOB_BASE == 0x48000400");
    CHECK(GPIOF_BASE        == 0x48001400UL, "GPIOF_BASE == 0x48001400");
    CHECK(GPIOG_BASE        == 0x48001800UL, "GPIOG_BASE == 0x48001800");
    CHECK(ADC1_BASE         == 0x50000000UL, "ADC1_BASE == 0x50000000");
    CHECK(ADC2_BASE         == 0x50000100UL, "ADC2_BASE == 0x50000100");
    CHECK(ADC12_COMMON_BASE == 0x50000300UL, "ADC12_COMMON_BASE == 0x50000300");
    CHECK(VREFINT_CAL_ADDR  == 0x1FFF75AAUL, "VREFINT_CAL_ADDR == 0x1FFF75AA");
    CHECK(TS_CAL1_ADDR      == 0x1FFF75A8UL, "TS_CAL1_ADDR == 0x1FFF75A8");
    CHECK(TS_CAL2_ADDR      == 0x1FFF75CAUL, "TS_CAL2_ADDR == 0x1FFF75CA");

    /* 1b. Verify critical struct register offsets against RM0440 */
    CHECK(offsetof(PWR_TypeDef, CR5)      == 0x80U, "PWR_CR5 offset == 0x80");
    CHECK(offsetof(PWR_TypeDef, SR2)      == 0x14U, "PWR_SR2 offset == 0x14");
    CHECK(offsetof(RCC_TypeDef, PLLCFGR)  == 0x0CU, "RCC_PLLCFGR offset == 0x0C");
    CHECK(offsetof(RCC_TypeDef, AHB1ENR)  == 0x48U, "RCC_AHB1ENR offset == 0x48");
    CHECK(offsetof(RCC_TypeDef, AHB2ENR)  == 0x4CU, "RCC_AHB2ENR offset == 0x4C");
    CHECK(offsetof(RCC_TypeDef, APB1ENR1) == 0x58U, "RCC_APB1ENR1 offset == 0x58");
    CHECK(offsetof(RCC_TypeDef, APB2ENR)  == 0x60U, "RCC_APB2ENR offset == 0x60");
    CHECK(offsetof(RCC_TypeDef, CCIPR)    == 0x88U, "RCC_CCIPR offset == 0x88");
    CHECK(offsetof(RCC_TypeDef, CRRCR)    == 0x98U, "RCC_CRRCR offset == 0x98");
    CHECK(offsetof(SYSCFG_TypeDef, EXTICR)== 0x08U, "SYSCFG_EXTICR1 offset == 0x08");
    CHECK(offsetof(EXTI_TypeDef, PR1)     == 0x14U, "EXTI_PR1 offset == 0x14");
    CHECK(offsetof(ADC_TypeDef, CFGR2)    == 0x10U, "ADC_CFGR2 offset == 0x10");
    CHECK(offsetof(ADC_TypeDef, SMPR1)    == 0x14U, "ADC_SMPR1 offset == 0x14");
    CHECK(offsetof(ADC_TypeDef, SMPR2)    == 0x18U, "ADC_SMPR2 offset == 0x18");
    CHECK(offsetof(ADC_TypeDef, SQR1)     == 0x30U, "ADC_SQR1 offset == 0x30");
    CHECK(offsetof(ADC_TypeDef, DR)       == 0x40U, "ADC_DR offset == 0x40");
    CHECK(offsetof(USB_TypeDef, CNTR)     == 0x40U, "USB_CNTR offset == 0x40");
    CHECK(offsetof(USB_TypeDef, ISTR)     == 0x44U, "USB_ISTR offset == 0x44");
    CHECK(offsetof(USB_TypeDef, DADDR)    == 0x4CU, "USB_DADDR offset == 0x4C");
    CHECK(offsetof(USB_TypeDef, BTABLE)   == 0x50U, "USB_BTABLE offset == 0x50");
    CHECK(offsetof(USB_TypeDef, BCDR)     == 0x58U, "USB_BCDR offset == 0x58");

    /* 1c. Run ALL real hardware init routines against reset mock registers */
    reset_mock_hw();
    uint32_t pa9_10_moder_before = (GPIOA->MODER >> 18) & 0x0FUL;
    uint32_t pa9_10_pupdr_before = (GPIOA->PUPDR >> 18) & 0x0FUL;

    clocks_init();
    adc_fsr_init(500UL, FSR_ADC1_HW_OSR);
    imu_lsm6dsv_init_bus();
    mic_audio_init(-15);
    i2c_qwiic_init();
    usb_cdc_init();

    /* Clocks: Range 1 Boost R1MODE == 0, Flash 4 WS, PLL 170 MHz, HSI48 + CRS, TIM2 1 MHz */
    CHECK((PWR->CR5 & PWR_CR5_R1MODE) == 0UL, "PWR_CR5.R1MODE == 0 (Range 1 Boost)");
    CHECK((FLASH->ACR & FLASH_ACR_LATENCY_Msk) == FLASH_ACR_LATENCY_4WS, "FLASH_ACR latency == 4WS");
    uint32_t pllm = ((RCC->PLLCFGR >> RCC_PLLCFGR_PLLM_Pos) & 0xFUL) + 1UL;
    uint32_t plln = ((RCC->PLLCFGR >> RCC_PLLCFGR_PLLN_Pos) & 0x7FUL);
    uint32_t pllr = (((RCC->PLLCFGR >> RCC_PLLCFGR_PLLR_Pos) & 0x3UL) + 1UL) * 2UL;
    CHECK((16000000UL / pllm) * plln / pllr == 170000000UL, "PLL frequency == 170 MHz");
    CHECK((RCC->CRRCR & RCC_CRRCR_HSI48ON) != 0UL, "HSI48 enabled");
    CHECK((RCC->CCIPR & RCC_CCIPR_CLK48SEL_Msk) == RCC_CCIPR_CLK48SEL_HSI48, "CLK48SEL == HSI48");
    CHECK((CRS->CFGR & (0x3UL << CRS_CFGR_SYNCSRC_Pos)) == CRS_CFGR_SYNCSRC_USBSOF, "CRS sync == USB SOF");
    CHECK((CRS->CFGR & 0xFFFFUL) == 47999UL, "CRS RELOAD == 47999 (48 MHz / 1 kHz - 1)");
    CHECK((CRS->CR & (CRS_CR_AUTOTRIMEN | CRS_CR_CEN)) == (CRS_CR_AUTOTRIMEN | CRS_CR_CEN), "CRS autotrim+CEN on");
    CHECK(TIM2->PSC == 169UL, "TIM2 PSC == 169 (1 MHz)");

    /* OPAMP3_CSR: OPAEN=1, VP_SEL=00 (PB0), VM_SEL=10 (PGA), OPAINTOEN=1, PGA_GAIN=0x0B (-15x) */
    uint32_t csr15 = OPAMP3->CSR;
    CHECK((csr15 & OPAMP_CSR_OPAEN) != 0UL, "OPAMP3 OPAEN=1");
    CHECK(((csr15 & OPAMP_CSR_VPSEL_Msk) >> OPAMP_CSR_VPSEL_Pos) == 0U, "OPAMP3 VP_SEL=00 (PB0)");
    CHECK(((csr15 & OPAMP_CSR_VMSEL_Msk) >> OPAMP_CSR_VMSEL_Pos) == 2U, "OPAMP3 VM_SEL=10 (PGA)");
    CHECK((csr15 & OPAMP_CSR_OPAINTOEN) != 0UL, "OPAMP3 OPAINTOEN=1 (-> ADC2_IN18)");
    CHECK(((csr15 & OPAMP_CSR_PGGAIN_Msk) >> OPAMP_CSR_PGGAIN_Pos) == 0x0BU, "OPAMP3 PGA_GAIN=0x0B (-15x)");
    CHECK(mic_audio_set_gain(31), "mic_audio_set_gain(31) succeeds");
    CHECK(((OPAMP3->CSR & OPAMP_CSR_PGGAIN_Msk) >> OPAMP_CSR_PGGAIN_Pos) == 0x0CU, "OPAMP3 PGA_GAIN=0x0C (-31x)");
    CHECK(mic_audio_set_gain(-15), "mic_audio_set_gain(-15) restores -15x");

    /* DMAMUX1 channels: 5 (ADC1), 10 (SPI1_RX), 11 (SPI1_TX), 36 (ADC2) */
    CHECK(DMAMUX1_Ch(0)->CCR == 5UL,  "DMAMUX1 Ch0 == 5 (ADC1)");
    CHECK(DMAMUX1_Ch(1)->CCR == 10UL, "DMAMUX1 Ch1 == 10 (SPI1_RX)");
    CHECK(DMAMUX1_Ch(2)->CCR == 11UL, "DMAMUX1 Ch2 == 11 (SPI1_TX)");
    CHECK(DMAMUX1_Ch(3)->CCR == 36UL, "DMAMUX1 Ch3 == 36 (ADC2)");

    /* SYSCFG_EXTICR1 PF0/PF1 -> EXTI0/EXTI1 */
    CHECK((SYSCFG->EXTICR[0] & 0x00FFUL) == 0x0055UL, "SYSCFG_EXTICR1 == 0x0055 (PF0/PF1)");
    CHECK((EXTI->IMR1 & 0x3UL) == 0x3UL, "EXTI0 & EXTI1 unmasked");
    CHECK(NVIC->IPR[EXTI0_IRQn] == 0U, "EXTI0_IRQn highest priority (0)");

    /* ADC1: 247.5 cyc sample time (0b110), OVSR=4x (0b001), OVSS=2, configurable to 16x */
    CHECK(((ADC1->SMPR1 >> (1U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN1 SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR1 >> (2U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN2 SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR1 >> (3U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN3 SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR1 >> (4U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN4 SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR2 >> (4U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN14 VBUS SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR2 >> (6U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN16 V_TS SMP == 247.5 cyc");
    CHECK(((ADC1->SMPR2 >> (8U * 3U)) & 7U) == ADC_SMP_247C5, "ADC1 IN18 VREFINT SMP == 247.5 cyc");
    CHECK((ADC1->CFGR2 & ADC_CFGR2_ROVSE) != 0UL, "ADC1 ROVSE enabled");
    CHECK((ADC1->CFGR2 & ADC_CFGR2_OVSR_Msk) == ADC_CFGR2_OVSR_4X, "ADC1 OVSR == 4x (0b001)");
    CHECK(((ADC1->CFGR2 & ADC_CFGR2_OVSS_Msk) >> ADC_CFGR2_OVSS_Pos) == 2UL, "ADC1 OVSS == 2");
    CHECK(adc_fsr_set_oversample(16U) == 16U, "adc_fsr_set_oversample(16) returns 16");
    CHECK((ADC1->CFGR2 & ADC_CFGR2_OVSR_Msk) == ADC_CFGR2_OVSR_16X, "ADC1 OVSR == 16x (0b011)");
    CHECK(((ADC1->CFGR2 & ADC_CFGR2_OVSS_Msk) >> ADC_CFGR2_OVSS_Pos) == 4UL, "ADC1 OVSS == 4");
    CHECK(adc_fsr_set_oversample(4U) == 4U, "adc_fsr_set_oversample(4) restores 4x");

    /* SPI1: PA4..PA7 MUST be GPIO_SPEED_MEDIUM (0b01), NEVER VERY_HIGH (0b11) */
    for (uint32_t pin = 4U; pin <= 7U; ++pin) {
        uint32_t spd = (GPIOA->OSPEEDR >> (pin * 2U)) & 0x3UL;
        CHECK(spd == GPIO_SPEED_MEDIUM, "SPI1 PA4..PA7 OSPEEDR == 0b01 (MEDIUM)");
    }
    CHECK((SPI1->CR1 & (0x7UL << SPI_CR1_BR_Pos)) == SPI_CR1_BR_DIV16, "SPI1 BR == /16 (10.625 MHz)");
    CHECK((SPI1->CR2 & SPI_CR2_FRXTH) != 0UL, "SPI1 FRXTH=1 (8-bit RXNE)");

    /* PA9 & PA10 MUST remain 100% untouched (UCPD1 dead-battery rule!) */
    CHECK(((GPIOA->MODER >> 18) & 0x0FUL) == pa9_10_moder_before, "PA9/PA10 MODER untouched");
    CHECK(((GPIOA->PUPDR >> 18) & 0x0FUL) == pa9_10_pupdr_before, "PA9/PA10 PUPDR untouched");

    /* USB & ADC2/TIM6 & LSM6DSV constants */
    CHECK((USB->BCDR & USB_BCDR_DPPU) != 0U, "USB BCDR DPPU pull-up enabled");
    CHECK(TIM6->ARR == 663UL, "TIM6 ARR == 663 (~256 kSPS @ 170 MHz)");
    CHECK((ADC2->CFGR & ADC_CFGR_EXTSEL_Msk) == ADC_CFGR_EXTSEL_TIM6_TRGO, "ADC2 EXTSEL == TIM6_TRGO (13)");
    CHECK(LSM6DSV_VAL_INACT_DUR_125MG == 0x40U && LSM6DSV_VAL_WAKE_UP_THS_4G == 0x20U,
          "LSM6DSV 4.0 g wake-up threshold (32 * 125 mg = 4000 mg)");
}

/* ============================================================================
 * Suite 2: 129-Tap 12 kHz Blackman 8x Decimation FIR Frequency Response & DSP
 * ============================================================================
 */
static double fir_mag_db(double freq_hz, double fs_hz) {
    double re = 0.0;
    double im = 0.0;
    for (uint16_t n = 0U; n < MIC_FIR_TAPS; ++n) {
        double h = (double)mic_fir_get_coeff(n);
        double ang = -2.0 * M_PI * freq_hz * (double)n / fs_hz;
        re += h * cos(ang);
        im += h * sin(ang);
    }
    double mag = sqrt(re * re + im * im);
    if (mag < 1e-12) mag = 1e-12;
    return 20.0 * log10(mag);
}

static void test_mic_fir_filter(void) {
    /* 2a. Symmetry & unity DC gain */
    double sum = 0.0;
    double max_asym = 0.0;
    for (uint16_t k = 0U; k < MIC_FIR_TAPS; ++k) {
        double hk = (double)mic_fir_get_coeff(k);
        double hm = (double)mic_fir_get_coeff((uint16_t)(MIC_FIR_TAPS - 1U - k));
        sum += hk;
        double d = fabs(hk - hm);
        if (d > max_asym) max_asym = d;
    }
    CHECK(max_asym == 0.0, "129-tap FIR strictly symmetric (linear phase)");
    CHECK(fabs(sum - 1.0) < 1e-5, "129-tap FIR unity DC gain");

    /* 2b. Passband flatness: < 0.5 dB from DC to 8 kHz */
    const double fs = (double)MIC_ADC2_SAMPLE_HZ; /* 256 kHz */
    double worst_pb_db = 0.0;
    for (int f = 0; f <= 8000; f += 500) {
        double db = fabs(fir_mag_db((double)f, fs));
        if (db > worst_pb_db) worst_pb_db = db;
    }
    CHECK(worst_pb_db < 0.5, "FIR passband 0..8 kHz ripple < 0.5 dB");

    /* 2c. Stopband attenuation: > 60 dB across alias-fold stopband, 21 kHz PWM & 256 kHz folds */
    double db_16k  = fir_mag_db(16000.0, fs);
    double db_18k  = fir_mag_db(18000.0, fs);
    double db_21k  = fir_mag_db(21000.0, fs);
    double db_32k  = fir_mag_db(32000.0, fs);
    double db_42k  = fir_mag_db(42000.0, fs);
    double db_64k  = fir_mag_db(64000.0, fs);
    double db_83k  = fir_mag_db(83000.0, fs);
    double db_105k = fir_mag_db(105000.0, fs);
    double db_128k = fir_mag_db(128000.0, fs);
    CHECK(db_16k  < -35.0, "FIR 16 kHz Nyquist edge < -35 dB");
    CHECK(db_18k  < -60.0, "FIR 18 kHz stopband > 60 dB attenuation");
    CHECK(db_21k  < -90.0, "FIR 21 kHz servo PWM > 90 dB attenuation (~-94 dB)");
    CHECK(db_32k  < -60.0, "FIR 32 kHz 1st decimation fold > 60 dB attenuation");
    CHECK(db_42k  < -60.0, "FIR 42 kHz PWM 2nd harmonic > 60 dB attenuation");
    CHECK(db_64k  < -60.0, "FIR 64 kHz 2nd decimation fold > 60 dB attenuation");
    CHECK(db_83k  < -60.0, "FIR 83 kHz servo arc > 60 dB attenuation");
    CHECK(db_105k < -60.0, "FIR 105 kHz SPI1 residual > 60 dB attenuation");
    CHECK(db_128k < -60.0, "FIR 128 kHz Nyquist fold > 60 dB attenuation");

    /* Sweep every 500 Hz from 18 kHz..128 kHz: ALL must exceed 60 dB attenuation! */
    double worst_sb_db = -200.0;
    for (int f = 18000; f <= 128000; f += 500) {
        double db = fir_mag_db((double)f, fs);
        if (db > worst_sb_db) worst_sb_db = db;
    }
    CHECK(worst_sb_db < -60.0, "FIR worst-case stopband 18..128 kHz > 60 dB attenuation");

    /* 2d. Time-domain 8x decimation streaming test:
     *     Input: 2048 DC + 100*sin(2 kHz) + 1000*sin(21 kHz) + 500*sin(42 kHz) @ 256 kSPS
     *     Output: clean 32 kSPS 2 kHz sine (amp ~100) with >60 dB rejection of 21/42 kHz!
     */
    mic_fir_state_t st;
    mic_fir_reset(&st);
    const uint16_t n_in = 1024U;
    uint16_t in_buf[1024];
    float out_buf[128];
    for (uint16_t i = 0U; i < n_in; ++i) {
        double t = (double)i / fs;
        double x = 2048.0
                 + 100.0  * sin(2.0 * M_PI *  2000.0 * t)
                 + 1000.0 * sin(2.0 * M_PI * 21000.0 * t)
                 + 500.0  * sin(2.0 * M_PI * 42000.0 * t);
        in_buf[i] = (uint16_t)llround(x);
    }
    uint16_t n_out = mic_fir_process_block(&st, in_buf, n_in, out_buf, 128U);
    CHECK(n_out == 128U, "8x decimation produces 128 outputs from 1024 inputs");

    /* Measure RMS of steady-state second half (samples 64..127 -> 4 exact cycles of 2 kHz @ 32 kHz) */
    double sum_sq = 0.0;
    double mean = 0.0;
    for (uint16_t i = 64U; i < 128U; ++i) mean += (double)out_buf[i];
    mean /= 64.0;
    for (uint16_t i = 64U; i < 128U; ++i) {
        double ac = (double)out_buf[i] - mean;
        sum_sq += ac * ac;
    }
    double rms_out = sqrt(sum_sq / 64.0);
    double expected_rms = 100.0 / sqrt(2.0); /* 70.71 LSB if 21/42 kHz fully rejected */
    CHECK(fabs(mean - 2048.0) < 1.0, "Decimated DC midpoint preserved at ~2048");
    CHECK(fabs(rms_out - expected_rms) < 1.5, "Decimated 2 kHz tone RMS recovered cleanly (21/42 kHz rejected)");
}

/* ============================================================================
 * Suite 3: FSR400B LUT Interpolation, VREFINT/VBUS Scaling & Fault Detection
 * ============================================================================
 */
static void test_adc_fsr_lut_rails_faults(void) {
    reset_mock_hw();
    adc_fsr_lut_reset_defaults();

    /* 3a. Default Interlink FSR400B LUT exact anchors & interpolation */
    CHECK(adc_fsr_eval_force_mn(0U, 0U)    == 0U,     "LUT 0 -> 0 mN");
    CHECK(adc_fsr_eval_force_mn(0U, 445U)  == 255U,   "LUT 445 -> 255 mN (26 g)");
    CHECK(adc_fsr_eval_force_mn(0U, 1503U) == 490U,   "LUT 1503 -> 490 mN (50 g)");
    CHECK(adc_fsr_eval_force_mn(0U, 2388U) == 981U,   "LUT 2388 -> 981 mN (100 g)");
    CHECK(adc_fsr_eval_force_mn(0U, 3630U) == 9807U,  "LUT 3630 -> 9807 mN (1000 g)");
    CHECK(adc_fsr_eval_force_mn(0U, 4095U) == 18633U, "LUT clamped at top anchor");

    /* Midpoint between (1503, 490) and (2388, 981): raw12=1946 -> ~736 mN */
    uint16_t mid_f = adc_fsr_eval_force_mn(0U, 1946U);
    CHECK(mid_f >= 734U && mid_f <= 738U, "LUT linear mid-segment interpolation accurate");

    /* Live host-updatable LUT & monotonicity check */
    CHECK(adc_fsr_lut_set_point(1U, 2U, 1400U, 600U), "Host LUT update valid point succeeds");
    CHECK(adc_fsr_eval_force_mn(1U, 1400U) == 600U, "Host LUT update takes effect on finger 1 only");
    CHECK(adc_fsr_eval_force_mn(0U, 1400U) != 600U, "Finger 0 LUT unaffected by finger 1 edit");
    CHECK(!adc_fsr_lut_set_point(1U, 2U, 300U, 600U), "Non-monotone LUT point rejected");
    adc_fsr_lut_reset_defaults();

    /* 3b. VREFINT -> VDDA, VBUS_DIV -> VBUS, V_TS -> temp_c_x10 */
    uint16_t vdda = adc_fsr_calc_vdda_mv(1505U, 1655U); /* 3000 * 1655 / 1505 = 3299 mV */
    CHECK(vdda >= 3297U && vdda <= 3301U, "VREFINT ratiometric VDDA ~3300 mV");
    uint16_t vbus = adc_fsr_calc_vbus_mv(3102U, 3300U); /* 3102/4095 * 3300 * 2 = 4999 mV */
    CHECK(vbus >= 4995U && vbus <= 5005U, "VBUS/2 divider scaling ~5000 mV");
    /* Die temp at 30 C (raw scaled = ts_cal1 = 1037 -> raw @ 3.3V = 1037*3000/3300 = 943) */
    int16_t t30 = adc_fsr_calc_temp_c_x10(943U, 3300U, 1037U, 1378U);
    CHECK(t30 >= 295 && t30 <= 305, "Die temperature at TS_CAL1 ~30.0 C");

    /* 3c. Rank remapping (IN1=F3, IN2=F4, IN3=F1, IN4=F2) + FAULT_FSR_SHORT + FAULT_FSR_OPEN */
    uint16_t dma_raw[FSR_ADC1_NUM_CHANNELS] = {
        /* [0] IN1=F3 */ 1503U,
        /* [1] IN2=F4 */ 4020U, /* > 4000 -> FAULT_FSR_SHORT on Finger 4 (bit 3) */
        /* [2] IN3=F1 */    1U, /* <= 2   -> FAULT_FSR_OPEN on Finger 1 (bit 0) when expected */
        /* [3] IN4=F2 */  445U,
        /* [4] IN14   */ 3102U, /* VBUS = 5.00 V */
        /* [5] IN18   */ 1505U, /* VDDA = 3.30 V */
        /* [6] IN16   */  943U  /* 30.0 C */
    };
    fsr_frame_t fr;
    adc_fsr_process_dma_buffer(dma_raw, 42000UL, 0x01U /* expect contact on F1 */, &fr);
    CHECK(fr.raw12[0] == 1U    && fr.scaled16[0] == 16U,    "F1 Thumb mapped from ADC1_IN3");
    CHECK(fr.raw12[1] == 445U  && fr.scaled16[1] == 7120U,  "F2 Index mapped from ADC1_IN4");
    CHECK(fr.raw12[2] == 1503U && fr.scaled16[2] == 24048U, "F3 Middle mapped from ADC1_IN1");
    CHECK(fr.raw12[3] == 4020U && fr.scaled16[3] == 64320U, "F4 Ring mapped from ADC1_IN2");
    CHECK(fr.short_mask == (1U << 3), "FAULT_FSR_SHORT detected exclusively on F4 (>4000)");
    CHECK(fr.open_mask  == (1U << 0), "FAULT_FSR_OPEN detected on F1 when contact expected");
    CHECK(fr.vdda_mv >= 3295U && fr.vdda_mv <= 3305U, "Frame VDDA populated");
    CHECK(fr.vbus_mv >= 4990U && fr.vbus_mv <= 5010U, "Frame VBUS populated");
}

/* ============================================================================
 * Suite 4: 1-Second Stationary IMU Bias Calibration & <1 ms INT1 Crash Latch
 * ============================================================================
 */
static void test_imu_cal_and_crash_latch(void) {
    reset_mock_hw();
    clocks_init();
    imu_lsm6dsv_init_bus();

    /* 4a. 1-second stationary calibration (500 samples @ 2 ms = 1,000,000 us)
     *     Simulated +1.030 g on Z (raw = 2111), gyro bias (+1400, -700, +2100 mdps -> raw +10, -5, +15)
     */
    imu_bias_cal_t cal;
    imu_cal_begin(&cal);
    bool finished = false;
    for (int i = 0; i < 500; ++i) {
        int16_t jitter = (int16_t)((i & 1) ? 2 : -2);
        finished = imu_cal_feed_raw(&cal, jitter, (int16_t)(-jitter), (int16_t)(2111 + jitter),
                                    10, -5, 15, 2000UL);
    }
    CHECK(finished && cal.done && cal.valid, "1 s stationary IMU calibration converges & validates");
    CHECK(cal.gyro_bias_mdps[0] ==  1400, "Gyro X bias recovered exact (+1400 mdps)");
    CHECK(cal.gyro_bias_mdps[1] ==  -700, "Gyro Y bias recovered exact (-700 mdps)");
    CHECK(cal.gyro_bias_mdps[2] ==  2100, "Gyro Z bias recovered exact (+2100 mdps)");

    /* Apply calibrated sample -> gyro ~0 mdps, accel norm ~1000 mg */
    imu_apply_sample_raw(0, 0, 2111, 10, -5, 15, 500000UL);
    imu_state_t st;
    imu_get_state(&st);
    CHECK(st.gyro_mdps[0] == 0 && st.gyro_mdps[1] == 0 && st.gyro_mdps[2] == 0,
          "Gyro bias subtracted cleanly to 0 mdps");
    CHECK(st.accel_norm_mg >= 995UL && st.accel_norm_mg <= 1005UL,
          "Accel norm calibrated cleanly to 1000 +- 5 mg");

    /* 4b. Non-stationary motion rejection */
    imu_bias_cal_t bad_cal;
    imu_cal_begin(&bad_cal);
    for (int i = 0; i < 500; ++i) {
        int16_t shake = (int16_t)((i & 1) ? 800 : -800); /* +-390 mg shake */
        (void)imu_cal_feed_raw(&bad_cal, shake, 0, 2049, 0, 0, 0, 2000UL);
    }
    CHECK(bad_cal.done && !bad_cal.valid, "Non-stationary IMU shake rejected by calibration");

    /* 4c. +-16 g saturation flag on hard impact */
    imu_apply_sample_raw(32765, 0, 2049, 0, 0, 0, 510000UL);
    imu_get_state(&st);
    CHECK(st.accel_saturated, "+-16 g saturation bit logged on |raw16| >= 32760");

    /* 4d. < 1 ms INT1 (PF0 EXTI0) hardware crash latch state machine */
    imu_clear_crash_latch();
    CHECK(!imu_is_crash_latched(), "Crash latch initially clear");
    TIM2->CNT = 987654UL;
    EXTI->PR1 = (1UL << IMU_INT1_EXTI_LINE);
    GPIOB->BSRR = 0UL;

    EXTI0_IRQHandler();

    CHECK(imu_is_crash_latched(), "EXTI0_IRQHandler latches emergency crash flag");
    CHECK(imu_get_crash_time_us() == 987654UL, "EXTI0_IRQHandler records exact TIM2 microsecond timestamp");
    CHECK(imu_get_crash_count() == 1UL, "EXTI0_IRQHandler increments crash counter");
    CHECK(GPIOB->BSRR == (1UL << LED_FAULT_PIN), "EXTI0_IRQHandler immediately asserts D3 Red FAULT LED");

    imu_clear_crash_latch();
    CHECK(!imu_is_crash_latched(), "imu_clear_crash_latch clears crash flag");
    CHECK(GPIOB->BSRR == (1UL << (LED_FAULT_PIN + 16U)), "imu_clear_crash_latch turns off D3 Red FAULT LED");
}

/* ============================================================================
 * Suite 5: USB Descriptors, CRC-16/CCITT-FALSE Framing, POST & JSON CLI
 * ============================================================================
 */
static void test_usb_protocol_post_json(void) {
    /* 5a. USB Device & CDC-ACM Configuration Descriptors */
    uint16_t dlen = 0U, clen = 0U;
    const uint8_t *dd = usb_cdc_get_device_desc(&dlen);
    const uint8_t *cd = usb_cdc_get_config_desc(&clen);
    CHECK(dlen == 18U && dd[0] == 18U && dd[1] == 0x01U, "USB Device Descriptor length=18, type=0x01");
    uint16_t vid = (uint16_t)(dd[8] | ((uint16_t)dd[9] << 8));
    uint16_t pid = (uint16_t)(dd[10] | ((uint16_t)dd[11] << 8));
    CHECK(vid == USB_CDC_VID && pid == USB_CDC_PID, "USB VID:PID == 0483:5740");
    CHECK(clen == 67U && cd[0] == 9U && cd[1] == 0x02U, "USB Config Descriptor total length == 67 B");
    uint16_t wTotal = (uint16_t)(cd[2] | ((uint16_t)cd[3] << 8));
    CHECK(wTotal == 67U, "USB Config Descriptor wTotalLength == 67");

    /* Walk every sub-descriptor inside Configuration Descriptor to verify exact framing */
    uint16_t off = 0U;
    int ep_cnt = 0;
    uint8_t ep_addrs[3] = {0, 0, 0};
    while (off < clen) {
        uint8_t bl = cd[off];
        CHECK(bl >= 4U && (off + bl) <= clen, "USB sub-descriptor bLength valid");
        if (cd[off + 1U] == 0x05U && ep_cnt < 3) {
            ep_addrs[ep_cnt++] = cd[off + 2U];
        }
        off = (uint16_t)(off + bl);
    }
    CHECK(off == clen && ep_cnt == 3, "USB Config Descriptor walks cleanly to exact 67 B w/ 3 EPs");
    CHECK(ep_addrs[0] == 0x82U && ep_addrs[1] == 0x01U && ep_addrs[2] == 0x81U,
          "CDC endpoints exact: 0x82 (INT IN), 0x01 (BULK OUT), 0x81 (BULK IN)");

    /* 5b. CRC-16/CCITT-FALSE standard test vector ("123456789" -> 0x29B1) */
    const uint8_t tv[9] = { '1','2','3','4','5','6','7','8','9' };
    CHECK(protocol_crc16(tv, 9U) == 0x29B1U, "CRC-16/CCITT-FALSE('123456789') == 0x29B1");

    /* 5c. Binary sample frame (0x01) + extended 4-tier frame (0x03) + CSV encoding */
    fsr_frame_t fsr = {0};
    fsr.seq = 42UL;
    fsr.timestamp_us = 123456UL;
    fsr.raw12[0] = 10U;  fsr.scaled16[0] = 160U;
    fsr.raw12[1] = 20U;  fsr.scaled16[1] = 320U;
    fsr.raw12[2] = 30U;  fsr.scaled16[2] = 480U;
    fsr.raw12[3] = 40U;  fsr.scaled16[3] = 640U;
    fsr.vdda_mv = 3302U;
    fsr.vbus_mv = 5012U;
    fsr.temp_c_x10 = 312;

    uint8_t bin[64];
    uint16_t blen = protocol_encode_sample_bin(bin, (uint16_t)sizeof(bin), &fsr, PROTO_FLAG_RESTART);
    CHECK(blen == 24U && bin[0] == 0xA5U && bin[1] == 0x5AU && bin[2] == 0x01U && bin[3] == 18U,
          "Binary sample frame header & length exact (24 B)");
    uint16_t rx_crc = (uint16_t)(bin[22] | ((uint16_t)bin[23] << 8));
    CHECK(rx_crc == protocol_crc16(&bin[2], 20U), "Binary sample frame CRC-16 valid");

    imu_state_t imu = {0};
    imu.present = true;
    imu.who_am_i = IMU_WHO_AM_I_LSM6DSV;
    imu.accel_mg[2] = 1001;
    imu.accel_norm_mg = 1001UL;
    imu.gyro_bias_mdps[0] = 120;
    mic_stats_t mic = {0};
    mic.gain_x = -15;
    mic.dc_mean_lsb = 2048U;
    mic.rms_lsb = 18U;
    mic.band_rms_lsb = 12U;

    uint16_t elen = protocol_encode_ext4_bin(bin, (uint16_t)sizeof(bin), &fsr, &imu, &mic, 0U);
    CHECK(elen == 42U && bin[2] == 0x03U && bin[3] == 36U, "Extended 4-tier binary frame == 42 B");
    uint16_t ecrc = (uint16_t)(bin[40] | ((uint16_t)bin[41] << 8));
    CHECK(ecrc == protocol_crc16(&bin[2], 38U), "Extended 4-tier binary frame CRC-16 valid");

    uint8_t csv[64];
    uint16_t csv_len = protocol_encode_sample_csv(csv, (uint16_t)sizeof(csv), &fsr);
    CHECK(csv_len > 0U && strcmp((const char *)csv, "42,123456,160,320,480,640\n") == 0,
          "CSV sample line matches fsr_hand exact format");

    /* 5d. POST evaluation (PASS & all fault codes) + JSON formatting */
    i2c_scan_result_t i2c = { .bus_idle_ok = true, .count = 0U };
    post_report_t rep;
    post_evaluate(&fsr, &imu, &mic, &i2c, 1254300UL, &rep);
    CHECK(rep.pass && rep.fail_mask == 0U && rep.led_error_code == 0U, "Nominal board passes POST");

    char jbuf[640];
    uint16_t jlen = protocol_format_status_json(jbuf, (uint16_t)sizeof(jbuf), "POST", &rep);
    CHECK(jlen > 100U && jbuf[0] == '{' && jbuf[jlen - 2U] == '}' && jbuf[jlen - 1U] == '\n',
          "POST JSON properly braced & LF-terminated");
    CHECK(strstr(jbuf, "\"cmd\":\"POST\"") != NULL, "POST JSON has cmd=POST");
    CHECK(strstr(jbuf, "\"pass\":true") != NULL, "POST JSON has pass=true");
    CHECK(strstr(jbuf, "\"vdda_mv\":3302") != NULL, "POST JSON has vdda_mv");
    CHECK(strstr(jbuf, "\"vbus_mv\":5012") != NULL, "POST JSON has vbus_mv");
    CHECK(strstr(jbuf, "\"imu_who_am_i\":112") != NULL, "POST JSON has imu_who_am_i=112 (0x70)");
    CHECK(strstr(jbuf, "\"imu_who_am_i_hex\":\"0x70\"") != NULL, "POST JSON has imu_who_am_i_hex");
    CHECK(strstr(jbuf, "\"mic_gain_x\":-15") != NULL, "POST JSON has mic_gain_x=-15");
    CHECK(strstr(jbuf, "\"fsr_raw12\":[10,20,30,40]") != NULL, "POST JSON has fsr_raw12 array");

    /* Inject faults and confirm POST catches each one cleanly */
    fsr_frame_t bad_vbus = fsr; bad_vbus.vbus_mv = 5500U;
    post_evaluate(&bad_vbus, &imu, &mic, &i2c, 0UL, &rep);
    CHECK(!rep.pass && (rep.fail_mask & POST_FAIL_VBUS) && rep.led_error_code == 1U, "POST catches VBUS > 5.4 V");

    imu_state_t bad_imu = imu; bad_imu.who_am_i = 0xFFU;
    post_evaluate(&fsr, &bad_imu, &mic, &i2c, 0UL, &rep);
    CHECK(!rep.pass && (rep.fail_mask & POST_FAIL_IMU) && rep.led_error_code == 2U, "POST catches bad IMU WHO_AM_I");

    fsr_frame_t bad_short = fsr; bad_short.short_mask = 0x02U;
    post_evaluate(&bad_short, &imu, &mic, &i2c, 0UL, &rep);
    CHECK(!rep.pass && (rep.fail_mask & POST_FAIL_FSR_SHORT) && rep.led_error_code == 3U, "POST catches FSR short");

    mic_stats_t bad_mic = mic; bad_mic.rms_lsb = 0U;
    post_evaluate(&fsr, &imu, &bad_mic, &i2c, 0UL, &rep);
    CHECK(!rep.pass && (rep.fail_mask & POST_FAIL_MIC) && rep.led_error_code == 4U, "POST catches dead mic");

    i2c_scan_result_t bad_i2c = { .bus_idle_ok = false, .count = 0U };
    post_evaluate(&fsr, &imu, &mic, &bad_i2c, 0UL, &rep);
    CHECK(!rep.pass && (rep.fail_mask & POST_FAIL_I2C) && rep.led_error_code == 5U, "POST catches stuck I2C1");

    /* 5e. CLI command handling */
    protocol_ctx_t pctx;
    protocol_init(&pctx);
    CHECK(protocol_handle_line(&pctx, "RATE 250", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          strstr(jbuf, "# OK RATE rate_hz=250") != NULL, "CLI RATE 250 updates scan rate");
    CHECK(protocol_handle_line(&pctx, "OS 16", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          strstr(jbuf, "# OK OS os=16") != NULL, "CLI OS 16 updates hardware OSR");
    CHECK(protocol_handle_line(&pctx, "GAIN 31", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          strstr(jbuf, "# OK GAIN gain_x=-31") != NULL, "CLI GAIN 31 sets OPAMP3 -31x");
    CHECK(protocol_handle_line(&pctx, "MODE BIN", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          pctx.mode == STREAM_MODE_BIN, "CLI MODE BIN switches framing");
    CHECK(protocol_handle_line(&pctx, "STREAM ON", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          pctx.streaming, "CLI STREAM ON enables streaming");
    CHECK(protocol_handle_line(&pctx, "I2C_SCAN", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          strstr(jbuf, "\"cmd\":\"I2C_SCAN\"") != NULL, "CLI I2C_SCAN returns JSON");
    CHECK(protocol_handle_line(&pctx, "DFU", jbuf, (uint16_t)sizeof(jbuf)) > 0U &&
          pctx.dfu_requested, "CLI DFU arms clean ROM USB-DFU reboot");
}

int main(void) {
    test_rm0440_registers_and_inits();
    test_mic_fir_filter();
    test_adc_fsr_lut_rails_faults();
    test_imu_cal_and_crash_latch();
    test_usb_protocol_post_json();

    int total = g_pass + g_fail;
    printf("Host Firmware Unit Tests: %d/%d PASS (%d FAIL)\n", g_pass, total, g_fail);
    return (g_fail == 0) ? 0 : 1;
}
