#pragma once
#include <stdint.h>
#include <stdbool.h>

enum { LEASE_MS = 350, BOOT_STABLE_MS = 100, MAX_FRAME = 64, REPLY_SIZE = 64 };
typedef struct {
    uint8_t enabled, nc, trip;
    uint16_t lo[2], hi[2];
} Limits;
typedef enum { OK, BAD_FRAME, BAD_RANGE, NO_CONFIG, NO_POWER, END_STOP,
               NOT_ARMED, TIMEOUT, LINK_LOST, BUSY } Result;
typedef struct {
    Limits limits;
    uint16_t pulse[2], remaining;
    uint8_t relays, raw, closed, debounce[8], power_ms, tripped;
    bool configured, armed, dfu_requested;
    Result fault;
} Controller;
typedef struct { char data[MAX_FRAME]; uint8_t n; bool reject; } Parser;

void controller_stop(Controller *c, Result cause);
void controller_tick(Controller *c, uint8_t closed, bool power);
void controller_sample(Controller *c, uint8_t closed, bool power);
uint8_t controller_feed(Controller *c, Parser *p, uint8_t byte, char reply[REPLY_SIZE]);
