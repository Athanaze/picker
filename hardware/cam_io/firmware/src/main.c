#include "stm32f0xx.h"
#include "tusb.h"
#include "device/dcd.h"
#include "board_pins.h"
#include "boot.h"
#include "controller.h"

static Controller ctl;
static Parser parser;
static volatile uint32_t millis;
static volatile bool link_lost;
static bool tx_complete;
uint32_t SystemCoreClock = TIM_HZ;
uint32_t tusb_time_millis_api(void) { return millis; }

static void start_clock(void) {
    FLASH->ACR = FLASH_ACR_LATENCY | FLASH_ACR_PRFTBE;
    RCC->CR2 |= RCC_CR2_HSI48ON;
    while (!(RCC->CR2 & RCC_CR2_HSI48RDY)) {}
    RCC->CFGR = RCC_CFGR_SW_HSI48;  // HCLK, APB = HSI48
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI48) {}
    RCC->CFGR3 &= ~RCC_CFGR3_USBSW;
    RCC->AHBENR |= RCC_AHBENR_GPIOAEN | RCC_AHBENR_GPIOBEN;
    RCC->APB1ENR |= RCC_APB1ENR_TIM3EN | RCC_APB1ENR_CRSEN | RCC_APB1ENR_USBEN;
    (void)RCC->APB1ENR;
    // USB SOF at 1 kHz, default error limit 34, 48,000 counts per period.
    CRS->CFGR = CRS_CFGR_SYNCSRC_1 | (34u << 16) | (48000u - 1u);
    CRS->CR |= CRS_CR_AUTOTRIMEN | CRS_CR_CEN;
}

static void start_io(void) {
    GPIOB->BSRR = (3u | (1u << STATUS_B)) << 16;
    GPIOB->MODER |= (1u << (2*RELAY1_B)) | (1u << (2*RELAY2_B)) | (1u << (2*STATUS_B));
    // External bias and filter on every switch. Back-up pull-ups stay active.
    GPIOA->PUPDR |= 0x555u;
    GPIOB->PUPDR |= (1u << 20) | (1u << 22) | (1u << (2*POWER_N_B));
    TIM3->PSC = TIM_HZ / 1000000u - 1u;
    TIM3->ARR = PERIOD_US - 1u;
    TIM3->CCMR1 = TIM_CCMR1_OC1PE | TIM_CCMR1_OC2PE |
                  (6u << TIM_CCMR1_OC1M_Pos) | (6u << TIM_CCMR1_OC2M_Pos);
    TIM3->CCR1 = TIM3->CCR2 = 0;
    TIM3->EGR = TIM_EGR_UG;
    TIM3->CCER = TIM_CCER_CC1E | TIM_CCER_CC2E;
    TIM3->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;
    GPIOA->AFR[0] |= (1u << (4*PAN_A)) | (1u << (4*TILT_A));
    GPIOA->MODER |= (2u << (2*PAN_A)) | (2u << (2*TILT_A));
    // USB on F072 owns PA11/12 directly. The FSDEV driver enables DPPU.
}

static void watchdog(void) {
    // Independent LSI (~40 kHz), /32, 500 ticks nominal 400 ms. Only main feeds.
    IWDG->KR = 0xcccc;
    IWDG->KR = 0x5555;
    IWDG->PR = 3;
    IWDG->RLR = 499;
    while (IWDG->SR) {}
    IWDG->KR = 0xaaaa;
}

static uint8_t switches(void) {
    return (uint8_t)((~GPIOA->IDR & 63u) | ((~GPIOB->IDR >> 4) & 192u));
}
static bool power(void) { return (GPIOB->IDR & (1u << POWER_N_B)) == 0; }

static void apply(void) {
    const uint32_t relay = ctl.armed ? ctl.relays : 0;
    GPIOB->BSRR = relay | ((relay ^ 3u) << 16);
    // Buffer both compares for the same PWM boundary. A trip forces a hardware
    // update immediately, cancelling pending pulses and driving both pins low.
    TIM3->CR1 |= TIM_CR1_UDIS;
    TIM3->CCR1 = ctl.armed ? ctl.pulse[0] : 0;
    TIM3->CCR2 = ctl.armed ? ctl.pulse[1] : 0;
    TIM3->CR1 &= ~TIM_CR1_UDIS;
    if (!ctl.armed) TIM3->EGR = TIM_EGR_UG;
}

void SysTick_Handler(void) {
    ++millis;
    const bool was_armed = ctl.armed;
    controller_tick(&ctl, switches(), power());
    if (link_lost && (ctl.armed || ctl.configured)) controller_stop(&ctl, LINK_LOST);
    if (was_armed && !ctl.armed) apply();
    const bool on = ctl.armed || ((millis & (ctl.fault ? 128u : 512u)) != 0);
    GPIOB->BSRR = 1u << (on ? STATUS_B : STATUS_B + 16u);
}

void tud_event_hook_cb(uint8_t port, uint32_t id, bool in_isr) {
    (void)port; (void)in_isr;
    if (id == DCD_EVENT_BUS_RESET || id == DCD_EVENT_UNPLUGGED ||
        id == DCD_EVENT_SUSPEND) link_lost = true;
}
void tud_cdc_line_state_cb(uint8_t index, bool dtr, bool rts) {
    (void)index; (void)rts;
    if (!dtr) link_lost = true;
}
void tud_umount_cb(void) { link_lost = true; }
void tud_cdc_tx_complete_cb(uint8_t index) {
    (void)index;
    tx_complete = true;
}

static void reset_session(void) {
    __disable_irq();
    ctl.dfu_requested = false;
    if (ctl.armed || ctl.configured) controller_stop(&ctl, LINK_LOST);
    apply();
    parser.n = 0;
    parser.reject = false;
    link_lost = false;
    __enable_irq();
    tud_cdc_read_flush();
    tud_cdc_write_clear();
}

// Do not process further commands during the handover. Service EP0 while
// Linux reads the final reply and closes the tty (which may drop DTR).
static void finish_dfu_request(void) {
    uint32_t start = millis;
    while (millis - start < 100u) tud_task_ext(0,false);
    if (!tx_complete) return;
    NVIC_DisableIRQ(USB_IRQn);
    tud_disconnect();
    IWDG->KR = 0xaaaa;
    start = millis;
    while (millis - start < 100u) __NOP();  // visible D+ disconnect before ROM
    reboot_to_dfu();
}

int main(void) {
    start_clock();
    start_io();
    watchdog();
    SysTick_Config(TIM_HZ / 1000u);
    NVIC_SetPriority(SysTick_IRQn, 0);
    NVIC_SetPriority(USB_IRQn, 1);
    const tusb_rhport_init_t rh = {.role=TUSB_ROLE_DEVICE,.speed=TUSB_SPEED_FULL};
    if (!tusb_init(0,&rh)) for (;;) {}
    bool connected = false;
    uint32_t fed = millis;
    for (;;) {
        tud_task_ext(0,false);
        bool ready = tud_cdc_connected() && tud_ready();
        if (link_lost || (!ready && connected)) reset_session();
        connected = ready;
        if (ready && tud_cdc_available()) {
            uint8_t byte;
            if (tud_cdc_read(&byte, 1) == 1) {
                char reply[REPLY_SIZE];
                __disable_irq();
                controller_sample(&ctl, switches(), power());
                uint8_t n = link_lost ? 0 : controller_feed(&ctl,&parser,byte,reply);
                if (link_lost) controller_stop(&ctl, LINK_LOST);
                apply();
                __enable_irq();
                if (n && !link_lost) {
                    if (tud_cdc_write_available() < n || tud_cdc_write(reply,n) != n)
                        reset_session();
                    else {
                        tx_complete = false;
                        uint32_t sent = tud_cdc_write_flush();
                        if (ctl.dfu_requested) {
                            if (sent == n) finish_dfu_request();
                            reset_session();  // no confirmed reply, stay in the app
                        }
                    }
                }
            }
        }
        // Feeding requires both SysTick and the USB task/main loop to make progress.
        uint32_t now = millis;
        if (now != fed) { IWDG->KR = 0xaaaa; fed = now; }
        if (!tud_task_event_ready() && (!ready || !tud_cdc_available())) __WFI();
    }
}
