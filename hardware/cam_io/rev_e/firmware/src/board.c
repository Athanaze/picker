#include "board.h"

#define IWDG(off) R16(0x40003000u + (off))
#define RCC(off) R32(0x40021000u + (off))
#define FLASH(off) R32(0x40022000u + (off))

enum { PUSH_PULL = 1, FLOAT = 4, PULL = 8, ALT_PUSH_PULL = 9 };
static void mode(uint32_t port, unsigned pin, unsigned cfg) {
    unsigned shift = (pin % 8u) * 4u;
    unsigned off = pin < 8 ? 0 : pin < 16 ? 4 : 0x1c;
    uint32_t bits = R32(port + off);
    R32(port + off) = (bits & ~(15u << shift)) | (cfg << shift);
}

void board_usb(bool attach) {
    // PC10 and PC11 share package pins with USB. Keep both floating.
    AFIO_CTLR &= ~0x8fu;
    mode(GPIOC,16,FLOAT);
    if (attach) {
        R32(GPIOC + 0x20) = BIT(1); // BSXR sets PC17
        mode(GPIOC,17,PULL);
        AFIO_CTLR |= 0xcc; // IOEN, PHY_V33, UDP_PUE_1K5
    } else mode(GPIOC,17,FLOAT);
}

static const uint8_t switch_pin[] = {6,0,4,5,7,3,4,6};
#define SWITCHES_A 0x1du  // S1, S3, S4, S5 use port A
uint8_t switches(void) {
    uint32_t a = ~INDR(GPIOA), b = ~INDR(GPIOB);
    uint8_t bits = 0;
    for (unsigned i=0; i<8; ++i) {
        uint32_t port = (SWITCHES_A & BIT(i)) ? a : b;
        if (port & BIT(switch_pin[i])) bits |= BIT(i);
    }
    return bits;
}
bool power_present(void) { return !(INDR(GPIOB) & BIT(POWER_N)); }
void watchdog_feed(void) { IWDG(0) = 0xaaaa; }

void board_init(void) {
    FLASH(0) = (FLASH(0) & ~3u) | 2u; // two wait states before HSI /1
    RCC(4) &= ~0xf0u;
    RCC(0x18) |= BIT(0) | BIT(2) | BIT(3) | BIT(4); // AFIO, A, B, C
    RCC(0x1c) |= BIT(0); // TIM2
    RCC(0x14) |= BIT(12); // USBFS
    (void)RCC(0x14);

    for (unsigned i=RELAY1; i<=STATUS; ++i) {
        BSHR(GPIOB) = BIT(16+i);
        mode(GPIOB,i,PUSH_PULL);
    }
    for (unsigned i=0; i<8; ++i) {
        uint32_t port = (SWITCHES_A & BIT(i)) ? GPIOA : GPIOB;
        BSHR(port) = BIT(switch_pin[i]);
        mode(port,switch_pin[i],PULL);
    }
    BSHR(GPIOB) = BIT(POWER_N);
    mode(GPIOB,POWER_N,PULL);

    // TIM2 default mapping, channels 1/2 in PWM1, shadow compares.
    TIM2(0x28) = 47;
    TIM2(0x2c) = 19999;
    TIM2(0x18) = 0x6868;
    PWM1 = PWM2 = 0;
    TIM2(0x14) = 1;
    TIM2(0x20) = 0x11;
    TIM2(0x44) = BIT(15); // BDTR.MOE
    TIM2(0) = BIT(7) | BIT(0); // ARPE, CEN
    mode(GPIOA,PAN,ALT_PUSH_PULL);
    mode(GPIOA,TILT,ALT_PUSH_PULL);

    R32(0xe000f000) = 5; // free-running HCLK, no SysTick interrupt
    IWDG(0) = 0x5555;
    IWDG(4) = 3;   // 48 MHz / 1024 / 32
    IWDG(8) = 585; // ~400 ms
    while (IWDG(12) & 3u) {}
    watchdog_feed();
    IWDG(0) = 0xcccc;
}

void board_apply(const Controller *c) {
    unsigned bits = c->armed ? (c->relays & 3u) : 0;
    BSHR(GPIOB) = (bits << RELAY1) | ((bits ^ 3u) << (16 + RELAY1));
    TIM2(0) |= BIT(1); // UDIS, load both on the same frame
    PWM1 = c->armed ? c->pulse[0] : 0;
    PWM2 = c->armed ? c->pulse[1] : 0;
    TIM2(0) &= ~BIT(1);
    if (!c->armed) TIM2(0x14) = 1; // force both low immediately
}

bool board_select_isp(void) {
    // WCH SystemReset_StartMode(Start_Mode_BOOT) with readback. KEYR and
    // BOOT_MODEKEYR take independent key pairs. Never unlock option bytes.
    const uint32_t key1 = 0x45670123, key2 = 0xcdef89ab;
    FLASH(0x04) = key1;
    FLASH(0x04) = key2;
    FLASH(0x28) = key1;
    FLASH(0x28) = key2;
    FLASH(0x0c) &= ~BIT(14);
    FLASH(0x0c) |= BIT(14); // STATR.BOOT_MODE on the next software reset
    FLASH(0x10) |= BIT(7);  // CTLR.LOCK
    return (FLASH(0x10) & BIT(7)) && (FLASH(0x0c) & BIT(14));
}

void board_reset(void) {
    RCC(0x24) |= BIT(24);
    R32(0xe000ed10) = BIT(31); // PFIC.SCTLR.SYSRST
#ifndef HOST_TEST
    for (;;) {}
#endif
}
