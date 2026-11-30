/*
 * CH32X035F7P6 board support: clock, GPIO, SysTick time base, USB pins/PHY, LED, unique ID,
 * watchdog, reset cause, fault record, and the reboot into the ROM USB ISP bootloader.
 *
 * References: WCH CH32X035 Reference Manual V2.0 (RM) and Datasheet V2.3 (DS), see
 * hardware/docs/ch32x035_evaluation.md. Register names and addresses come from this project's own
 * header regs/ch32x035.h, written from the RM with WCH's names; `make regcheck` builds the image
 * against WCH's ch32x035.h as well and requires it to be byte-identical.
 *
 * SPDX-License-Identifier: MIT
 */
#include "board.h"

#include "ch32x035.h"
#include "fsr_config.h"
#include "fsr_fmt.h"
#include "fsr_platform.h"

// ---------------------------------------------------------------------------
// GPIO helpers. Each pin has a 4-bit field CNF[1:0]:MODE[1:0] in CFGLR (pins 0-7), CFGHR (8-15) or
// CFGXR (16-23) (RM 8.3.1.1).

#define GPIO_ANALOG 0x0u   // input, analog (digital input buffer off)
#define GPIO_FLOATING 0x4u // input, floating
#define GPIO_PULL 0x8u     // input with pull-up (OUTDR bit 1) / pull-down (OUTDR bit 0)
#define GPIO_OUT_PP 0x1u   // general-purpose push-pull output

static void gpio_mode(GPIO_TypeDef *port, uint32_t pin, uint32_t mode) {
    volatile uint32_t *reg = pin < 8 ? &port->CFGLR : pin < 16 ? &port->CFGHR : &port->CFGXR;
    uint32_t sh = (pin & 7u) * 4u;
    *reg = (*reg & ~(0xFu << sh)) | (mode << sh);
}

static void gpio_pull(GPIO_TypeDef *port, uint32_t pin, bool up) {
    if (up) port->OUTDR |= 1u << pin;
    else port->OUTDR &= ~(1u << pin);
    gpio_mode(port, pin, GPIO_PULL);
}

// ---------------------------------------------------------------------------
// time: SysTick as a free-running 64-bit up-counter at HCLK (RM 7.5.5)

#define STK_CNTL (*(volatile uint32_t *) 0xE000F008u)
#define STK_CNTH (*(volatile uint32_t *) 0xE000F00Cu)

uint64_t board_ticks(void) {
    uint32_t hi, lo;
    do {
        hi = STK_CNTH;
        lo = STK_CNTL;
    } while (hi != STK_CNTH);
    return ((uint64_t) hi << 32) | lo;
}

uint64_t fsr_plat_ticks(void) {
    return board_ticks();
}

void board_delay_us(uint32_t us) {
    uint64_t end = board_ticks() + (uint64_t) us * (FSR_TICK_HZ / 1000000u);
    while (board_ticks() < end) {
    }
}

// ---------------------------------------------------------------------------
// reset cause and fault record

#define FAULT_MAGIC 0xFA017ED5u
typedef struct {
    uint32_t magic, mcause, mepc, mtval;
} fault_rec_t;
// survives a software reset (not zeroed by the startup code)
static fault_rec_t fault_rec __attribute__((section(".noinit")));

static uint32_t boot_errors;
static const char *reset_cause = "unknown";
static char last_fault[64];

// The RCC_RSTSCKR flags add up until RMVF is written (RM 3.2.2, 3.4.8), and this firmware writes
// RMVF at every start, so `f` holds every reset since the application last ran. Besides the reset
// that ended the previous run there may be a software reset by which the ROM boot code (it runs
// first after every power-up, FLASH_STATR BOOT_AVA/BOOT_STATUS = 1, RM 20.3.4) or the ROM bootloader
// starts the application. So the software flag counts only when it is alone: watchdogs first, then
// power-on and the reset pin, software last.
static void read_reset_cause(void) {
    uint32_t f = RCC->RSTSCKR;
    RCC->RSTSCKR |= RCC_RMVF; // clear the flags for the next reset (RM 3.4.8)
    if (f & RCC_IWDGRSTF) {
        reset_cause = "watchdog";
        boot_errors |= FSR_ERR_WATCHDOG;
    } else if (f & (1u << 30)) {
        reset_cause = "window_watchdog";
    } else if (f & RCC_PORRSTF) {
        reset_cause = "power_on";
    } else if (f & (1u << 26)) {
        reset_cause = "reset_pin";
    } else if (f & (1u << 31)) {
        reset_cause = "low_power";
    } else if (f & RCC_SFTRSTF) {
        reset_cause = "software";
    }
    // the fault handler ends in a software reset; after a power-up the record is random SRAM
    if (fault_rec.magic == FAULT_MAGIC && (f & RCC_SFTRSTF) && !(f & RCC_PORRSTF)) {
        boot_errors |= FSR_ERR_FAULT;
        reset_cause = "cpu_fault";
        fsr_snprintf(last_fault, sizeof(last_fault), "mcause=0x%08lx mepc=0x%08lx mtval=0x%08lx",
                     (unsigned long) fault_rec.mcause, (unsigned long) fault_rec.mepc, (unsigned long) fault_rec.mtval);
    }
    fault_rec.magic = 0;
}

uint32_t fsr_plat_boot_errors(void) {
    return boot_errors;
}

const char *fsr_plat_reset_cause(void) {
    return reset_cause;
}

const char *fsr_plat_last_fault(void) {
    return last_fault;
}

static void system_reset(void) __attribute__((noreturn));
static void system_reset(void) {
    PFIC->CFGR = NVIC_KEY3 | (1u << 7); // SYSRESET (RM 7.5, PFIC_CFGR)
    for (;;) {
    }
}

// Any exception, NMI or unexpected interrupt ends here (startup.S): remember why, then reset.
// The application restarts; INFO shows reset_cause=cpu_fault and last_fault=..., the LED is solid.
__attribute__((interrupt, used)) void fsr_fault_handler(void) {
    uint32_t mcause, mepc, mtval;
    __asm__ volatile("csrr %0, mcause" : "=r"(mcause));
    __asm__ volatile("csrr %0, mepc" : "=r"(mepc));
    __asm__ volatile("csrr %0, mtval" : "=r"(mtval));
    fault_rec.mcause = mcause;
    fault_rec.mepc = mepc;
    fault_rec.mtval = mtval;
    fault_rec.magic = FAULT_MAGIC;
    system_reset();
}

// ---------------------------------------------------------------------------
// clocks, GPIO

void board_init(void) {
    // HCLK = SYSCLK = HSI 48 MHz with 2 flash wait states (WCH system_ch32x035.c,
    // SetSysClockTo48_HSI; RM 3.4.2 HPRE, 20.3.1 LATENCY). Reset default is HSI/6 = 8 MHz.
    FLASH->ACTLR = (FLASH->ACTLR & ~(uint32_t) FLASH_ACTLR_LATENCY) | FLASH_ACTLR_LATENCY_2;
    RCC->CFGR0 = (RCC->CFGR0 & ~RCC_HPRE) | RCC_HPRE_DIV1;

    RCC->AHBPCENR |= RCC_DMA1EN | RCC_USBFS;
    RCC->APB2PCENR |= RCC_AFIOEN | RCC_IOPAEN | RCC_IOPBEN | RCC_IOPCEN | RCC_ADC1EN;
    RCC->APB1PCENR |= RCC_TIM2EN;

    // SysTick: 64-bit up-counter at HCLK, free running, no interrupt (CTLR: STE | STCLK)
    SysTick->CTLR = 0;
    STK_CNTL = 0;
    STK_CNTH = 0;
    SysTick->CTLR = (1u << 2) | (1u << 0);

    read_reset_cause();

    // Status LED on PB12, on during start-up
    GPIOB->BSHR = 1u << BOARD_LED_PIN;
    gpio_mode(GPIOB, BOARD_LED_PIN, GPIO_OUT_PP);

    // FSR inputs: analog
    gpio_mode(GPIOA, 0, GPIO_ANALOG);
    gpio_mode(GPIOA, 1, GPIO_ANALOG);
    gpio_mode(GPIOA, 4, GPIO_ANALOG);
    gpio_mode(GPIOA, 5, GPIO_ANALOG);

    // Bonded but unused pins: analog (no floating digital input). PA2/PA3 are the TX/RX test
    // pads, PA6/PB1 spare ADC inputs, PA7/PC1 spare, PC14/PC15 (CC1/CC2 pins, not connected).
    // Not touched: PC3 (may be the RST pin; external pull-up), PC10/PC11 (bonded to D+/D- inside
    // the F7P6: never outputs, DS note 4 p.18), PC18/PC19 (SDI debug).
    gpio_mode(GPIOA, 2, GPIO_ANALOG);
    gpio_mode(GPIOA, 3, GPIO_ANALOG);
    gpio_mode(GPIOA, 6, GPIO_ANALOG);
    gpio_mode(GPIOA, 7, GPIO_ANALOG);
    gpio_mode(GPIOB, 1, GPIO_ANALOG);
    gpio_mode(GPIOC, 1, GPIO_ANALOG);
    gpio_mode(GPIOC, 14, GPIO_ANALOG);
    gpio_mode(GPIOC, 15, GPIO_ANALOG);

    // Pins that exist on the die but are not bonded out on the TSSOP-20: pull-up inputs, as WCH's
    // GPIO_IPD_Unused() does for the F7P (EVT ch32x035_gpio.c), except PC3 (see above).
    for (uint32_t p = 8; p < 24; p++) gpio_pull(GPIOA, p, true);
    for (uint32_t p = 0; p < 24; p++) {
        if (p != 1 && p != BOARD_LED_PIN) gpio_pull(GPIOB, p, true);
    }
    static const uint8_t pc_unbonded[] = {0, 2, 4, 5, 6, 7, 8, 9, 12, 13, 20};
    for (unsigned i = 0; i < sizeof(pc_unbonded); i++) gpio_pull(GPIOC, pc_unbonded[i], true);

    // PC14/PC15 are used as plain GPIO: RM 8.3.2.4 recommends USBPD_PHY_V33 = 1 then.
    AFIO->CTLR |= AFIO_CTLR_USBPD_PHY_V33;
}

// Drop off the bus: no D+ pull-up any more, the host sees a disconnect.
static void board_usb_detach(void) {
    NVIC_DisableIRQ(USBFS_IRQn);
    USBFSD->BASE_CTRL &= (uint8_t) ~0x20u; // DEV_PUEN
    AFIO->CTLR &= ~(AFIO_CTLR_UDP_PUE | AFIO_CTLR_UDM_PUE | AFIO_CTLR_USB_IOEN);
    GPIOC->OUTDR &= ~(1u << 17);
    gpio_mode(GPIOC, 17, GPIO_FLOATING);
}

void board_usb_init(void) {
    // Start detached for 10 ms, so the host always enumerates this firmware from scratch, even if
    // whatever ran before (the ROM bootloader) handed over with the USB device still attached.
    // After a normal reset this is already the state of the pins and costs only the 10 ms.
    board_usb_detach();
    USBFSD->BASE_CTRL = 0x06; // RESET_SIE | CLR_ALL
    board_delay_us(10000);
    USBFSD->BASE_CTRL = 0x00;

    // RM 8.3.2.4 (AFIO_CTLR): device mode = PC16/UDM floating input, PC17/UDP input with pull-up
    // (OUTDR bit = 1) whose strength is UDP_PUE = 11 (1.5 kOhm, for VDD = 3.3 V); USB_PHY_V33 = 1
    // (PHY runs directly from VDD = 3.3 V, hard-coded, not auto-detected); USB_IOEN = 1.
    // No pull-up on D- (UDM_PUE = 00).
    gpio_mode(GPIOC, 16, GPIO_FLOATING);
    gpio_pull(GPIOC, 17, true);
    AFIO->CTLR = (AFIO->CTLR & ~(AFIO_CTLR_UDP_PUE | AFIO_CTLR_UDM_PUE)) | AFIO_CTLR_UDP_PUE |
                 AFIO_CTLR_USB_PHY_V33 | AFIO_CTLR_USB_IOEN;
}

void fsr_plat_led(bool on) {
    if (on) GPIOB->BSHR = 1u << BOARD_LED_PIN;
    else GPIOB->BCR = 1u << BOARD_LED_PIN;
}

// ---------------------------------------------------------------------------
// identity

static char serial_str[25];

const char *board_serial(void) {
    if (!serial_str[0]) {
        // ESIG UNIID1..3 (RM 19.2.2-19.2.4)
        const volatile uint32_t *uid = (const volatile uint32_t *) 0x1FFFF7E8u;
        fsr_snprintf(serial_str, sizeof(serial_str), "%08lX%08lX%08lX", (unsigned long) uid[0],
                     (unsigned long) uid[1], (unsigned long) uid[2]);
    }
    return serial_str;
}

const char *fsr_plat_serial(void) {
    return board_serial();
}

uint32_t fsr_plat_flash_kb(void) {
    // ESIG_FLACAP (RM 19.2.1): flash size in KiB as the chip reports it. The firmware is linked
    // for 48 KiB, the smallest figure WCH gives for the F7P6 (the datasheet table says 62).
    return *(const volatile uint16_t *) 0x1FFFF7E0u;
}

// ---------------------------------------------------------------------------
// interrupts

uint32_t fsr_plat_irq_save(void) {
    uint32_t m;
    __asm__ volatile("csrrci %0, mstatus, 8" : "=r"(m)::"memory");
    return m & 8u;
}

void fsr_plat_irq_restore(uint32_t state) {
    if (state & 8u) __asm__ volatile("csrsi mstatus, 8" ::: "memory");
}

// ---------------------------------------------------------------------------
// watchdog: the independent watchdog, started by software only (never through the option byte
// IWDG_SW, which would keep it running inside the ROM bootloader too). Clock HSI/1024 = 46.9 kHz
// (RM ch. 5).

static bool wdg_running;

static void iwdg_config(uint32_t pr, uint32_t reload) {
    IWDG->CTLR = 0x5555; // unlock PSCR/RLDR
    for (uint32_t i = 0; i < 100000u && (IWDG->STATR & 1u); i++) {
    }
    IWDG->PSCR = pr;
    for (uint32_t i = 0; i < 100000u && (IWDG->STATR & 2u); i++) {
    }
    IWDG->RLDR = reload;
    for (uint32_t i = 0; i < 100000u && (IWDG->STATR & 3u); i++) {
    }
    IWDG->CTLR = 0xAAAA; // reload the counter
}

void board_watchdog_start(void) {
#if FSR_WATCHDOG_MS
    // prescaler /64 -> 732 Hz
    uint32_t reload = (FSR_WATCHDOG_MS * 732u) / 1000u;
    if (reload > 0xFFFu) reload = 0xFFFu;
    iwdg_config(4, reload);
    IWDG->CTLR = 0xCCCC; // start
    wdg_running = true;
#endif
}

void fsr_plat_watchdog_feed(void) {
    if (wdg_running) IWDG->CTLR = 0xAAAA;
}

// ---------------------------------------------------------------------------
// reboot

void fsr_plat_reboot(bool bootloader) {
    (void) fsr_plat_irq_save();
    board_usb_detach();
    if (wdg_running) {
        // The RM says a system reset stops a software-started IWDG (RM 3.2.2, 5.2.1); one
        // community report says it survives a software reset. In case it does, give the ROM
        // bootloader the longest timeout (/256, 4095 -> about 22 s) so a flash session is never cut.
        iwdg_config(6, 0xFFFu);
    }
    // keep D+ released long enough for every host/hub to see the disconnect
    board_delay_us(50000u);
    fsr_plat_watchdog_feed();

    // Start mode after the software reset: BOOT area (ROM USB ISP) or user flash. RM 20.3.4
    // (FLASH_STATR.BOOT_MODE, bit 14) and 20.3.10 (BOOT_MODEKEYR); the same sequence as WCH's
    // SystemReset_StartMode() in EVT ch32x035_flash.c. Option bytes are never written.
    FLASH->KEYR = 0x45670123u;
    FLASH->KEYR = 0xCDEF89ABu;
    FLASH->BOOT_MODEKEYR = 0x45670123u;
    FLASH->BOOT_MODEKEYR = 0xCDEF89ABu;
    FLASH->STATR &= ~(1u << 14);
    if (bootloader) FLASH->STATR |= 1u << 14;
    FLASH->CTLR |= 1u << 7; // LOCK
    system_reset();
}
