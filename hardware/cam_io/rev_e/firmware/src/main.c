#include "board.h"
#include "tusb.h"
#include "device/dcd.h"

static Controller ctl;
static Parser parser;
static uint32_t millis, last_tick, handover_time;
static bool lost, connected, waiting_reply;
static enum { NORMAL, WAIT_ACK, DETACHED, RECONNECT, HALTED } handover;
static const tusb_rhport_init_t dev = {.role=TUSB_ROLE_DEVICE,.speed=TUSB_SPEED_FULL};

uint32_t tusb_time_millis_api(void) { return millis; }

void tud_event_hook_cb(uint8_t port, uint32_t event, bool in_isr) {
    (void)port; (void)in_isr;
    if (event == DCD_EVENT_BUS_RESET || event == DCD_EVENT_SUSPEND ||
        event == DCD_EVENT_UNPLUGGED) lost = true;
}
void tud_cdc_line_state_cb(uint8_t index, bool dtr, bool rts) {
    (void)index; (void)rts;
    if (!dtr) lost = true;
}
void tud_umount_cb(void) { lost = true; }
void tud_cdc_tx_complete_cb(uint8_t index) {
    (void)index;
    waiting_reply = false;
}

static void reset_session(void) {
    // FIFO clearing alone cannot recall an IN already armed for DMA. A bus
    // reset or unconfiguration has already closed the non-control endpoints.
    bool abandoned = waiting_reply && tud_mounted();
    if (ctl.configured || ctl.armed) controller_stop(&ctl,LINK_LOST);
    ctl.dfu_requested = false;
    board_apply(&ctl);
    parser.n = 0;
    parser.reject = lost = waiting_reply = false;
    handover = NORMAL;
    tud_cdc_read_flush();
    tud_cdc_write_clear();
    if (abandoned) {
        // Reset both endpoint state machines, including DATA toggles. Never
        // manufacture a completion that could count as a DFU acknowledgement.
        handover = tusb_deinit(0) ? RECONNECT : HALTED;
        handover_time = millis;
        connected = lost = false;
    }
}

static void tick(void) {
    uint32_t elapsed = SYS_CYCLES - last_tick;
    if (elapsed < CYCLES_MS) return;
    // Missed a whole sample interval. Stop before processing any more USB.
    if (elapsed >= 2*CYCLES_MS) {
        lost = true;
        ctl.power_ms = 0;
        if (ctl.armed || ctl.configured) controller_stop(&ctl,LINK_LOST);
        board_apply(&ctl);
    }
    unsigned ticks = elapsed / CYCLES_MS;
    last_tick += ticks * CYCLES_MS;
    millis += ticks;
    bool armed = ctl.armed;
    controller_tick(&ctl,switches(),power_present());
    if (armed && !ctl.armed) board_apply(&ctl);
    bool on = ctl.armed || (millis & (ctl.fault ? 128u : 512u));
    BSHR(GPIOB) = BIT(on ? STATUS : STATUS+16);
    watchdog_feed();
}

void app_init(void) {
    board_init();
    last_tick = SYS_CYCLES;
    if (!tusb_init(0,&dev)) for (;;) {}
}

void app_poll(void) {
    tick();
    if (handover == HALTED) return; // latched until power cycle
    if (handover == RECONNECT) {
        if (millis - handover_time >= 100u)
            handover = tusb_init(0,&dev) ? NORMAL : HALTED;
        return;
    }
    if (handover == DETACHED) {
        if (millis - handover_time < 100u) return;
        if (board_select_isp()) board_reset();
        else {
            // Do not reset into an uncertain boot state or retry unlocking.
            controller_stop(&ctl,LINK_LOST);
            board_apply(&ctl);
            handover = HALTED;
        }
        return;
    }
    dcd_int_handler(0);
    tud_task_ext(0,false);
    if (handover == WAIT_ACK) {
        // A completion observed on the expiry or link-loss poll is too late.
        if (lost || millis - handover_time >= 100u) reset_session();
        else if (!waiting_reply) {
            tud_disconnect();
            handover = DETACHED;
            handover_time = millis;
        }
        return;
    }
    bool ready = tud_cdc_connected() && tud_ready();
    if (lost || (!ready && connected)) {
        connected = ready;
        reset_session();
        return;
    }
    connected = ready;
    if (!ready && tud_cdc_available()) tud_cdc_read_flush();
    // Only one response in flight. DFU must see its own confirmed USB IN.
    if (!ready || waiting_reply) return;
    uint8_t byte;
    if (tud_cdc_read(&byte,1) != 1) return;
    char reply[REPLY_SIZE];
    controller_sample(&ctl,switches(),power_present());
    unsigned n = controller_feed(&ctl,&parser,byte,reply);
    board_apply(&ctl);
    if (n) {
        waiting_reply = true;
        if (tud_cdc_write(reply,n) != n || tud_cdc_write_flush() != n) reset_session();
        else if (ctl.dfu_requested) {
            handover = WAIT_ACK;
            handover_time = millis;
        }
    }
}

#ifndef HOST_TEST
int main(void) {
    app_init();
    for (;;) app_poll();
}
#endif
