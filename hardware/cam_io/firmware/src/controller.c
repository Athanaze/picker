#include "controller.h"

// Switch i has bit i set when its signal pin is physically grounded.
static uint8_t active(const Controller *c, uint8_t closed) {
    return (closed ^ c->limits.nc) & c->limits.enabled;
}

void controller_stop(Controller *c, Result cause) {
    c->armed = c->configured = c->dfu_requested = false;
    c->remaining = c->pulse[0] = c->pulse[1] = 0;
    c->relays = 0;
    c->fault = cause;
}

static uint8_t trips(const Controller *c) {
    return (active(c, c->raw) | active(c, c->closed)) & c->limits.trip;
}

void controller_sample(Controller *c, uint8_t closed, bool power) {
    c->raw = closed;
    if (!power) c->power_ms = 0;
    if (!c->armed) return;
    uint8_t hit = trips(c);
    if (hit) {
        c->tripped |= hit;
        controller_stop(c, END_STOP);
    } else if (!power) {
        controller_stop(c, NO_POWER);
    }
}

// Exactly one call per millisecond. Interlocks use raw OR debounced status
// so closure cannot be masked by bounce. Release requires five stable samples.
void controller_tick(Controller *c, uint8_t closed, bool power) {
    if (power && c->power_ms < BOOT_STABLE_MS) ++c->power_ms;
    for (unsigned i = 0; i < 8; ++i) {
        uint8_t mask = 1u << i;
        if (!((c->closed ^ closed) & mask)) c->debounce[i] = 0;
        else if (++c->debounce[i] == 5) {
            c->closed ^= mask;
            c->debounce[i] = 0;
        }
    }
    controller_sample(c, closed, power);
    if (c->armed && --c->remaining == 0) controller_stop(c, TIMEOUT);
}

static bool match(const char **s, const char *word) {
    const char *p = *s;
    while (*word) if (*p++ != *word++) return false;
    *s = p;
    return true;
}

// Decimal only, no sign or trailing characters. All values are <= 2500.
static bool fields(const char *s, unsigned *v, unsigned count) {
    for (unsigned i = 0; i < count; ++i) {
        if (*s++ != ' ' || *s < '0' || *s > '9') return false;
        unsigned n = 0;
        do {
            n = n * 10u + (unsigned)(*s++ - '0');
            if (n > 2500) return false;
        } while (*s >= '0' && *s <= '9');
        v[i] = n;
    }
    return !*s;
}

static Result dispatch(Controller *c, const char *s) {
    unsigned v[7];
    if (c->dfu_requested) return BUSY;
    if (match(&s, "GET")) return *s ? BAD_FRAME : OK;
    if (match(&s, "DFU")) {
        if (*s) return BAD_FRAME;
        // Maintenance is only accepted from idle. A rejected request trips
        // the normal stop path, never a reboot in the middle of a move.
        if (c->configured || c->armed) return BUSY;
        controller_stop(c, OK);
        c->dfu_requested = true;
        return OK;
    }
    if (match(&s, "STOP")) {
        if (*s) return BAD_FRAME;
        controller_stop(c, OK);
        return OK;
    }
    if (match(&s, "CFG")) {
        if (c->armed) return BUSY;
        if (!fields(s,v,7)) return BAD_FRAME;
        if (v[0] > 255 || ((v[1] | v[2]) & ~v[0])) return BAD_RANGE;
        for (unsigned i = 3; i < 7; i += 2) {
            if (v[i] < 500 || v[i] >= v[i+1]) return BAD_RANGE;
        }
        c->limits = (Limits){v[0],v[1],v[2],{v[3],v[5]},{v[4],v[6]}};
        c->configured = true;
        c->tripped = 0;
        c->fault = OK;
        return OK;
    }
    if (match(&s, "ARM")) {
        if (*s) return BAD_FRAME;
        if (c->armed) return BUSY;
        if (!c->configured) return NO_CONFIG;
        if (c->power_ms < BOOT_STABLE_MS) return NO_POWER;
        if ((c->tripped = trips(c)) != 0) return END_STOP;
        c->armed = true;
        c->remaining = LEASE_MS;
        return OK;
    }
    if (match(&s, "SET")) {
        if (!c->armed) return NOT_ARMED;
        if (!fields(s,v,3)) return BAD_FRAME;
        for (unsigned i = 0; i < 2; ++i)
            if (v[i] && (v[i] < c->limits.lo[i] || v[i] > c->limits.hi[i]))
                return BAD_RANGE;
        if (v[2] > 3) return BAD_RANGE;
        c->pulse[0] = v[0]; c->pulse[1] = v[1]; c->relays = v[2];
        c->remaining = LEASE_MS;
        return OK;
    }
    return BAD_FRAME;
}

static char *decimal(char *dst, unsigned n) {
    *dst++ = ' ';
    // Avoid pulling in a software divide runtime on Cortex-M0.
    static const unsigned divs[] = {1000, 100, 10, 1};
    bool started = false;
    for (unsigned i = 0; i < 4; ++i) {
        char digit = '0';
        while (n >= divs[i]) { n -= divs[i]; ++digit; }
        if (digit != '0' || started || i == 3) {
            *dst++ = digit;
            started = true;
        }
    }
    return dst;
}

static uint8_t status(const Controller *c, Result result, char *reply) {
    char *p = reply;
    *p++='C'; *p++='A'; *p++='M'; *p++='1';
    p=decimal(p,result);
    p=decimal(p,c->fault);
    p=decimal(p,c->power_ms == BOOT_STABLE_MS);
    p=decimal(p,c->armed);
    p=decimal(p,c->closed);
    p=decimal(p,active(c,c->closed));
    p=decimal(p,c->tripped);
    p=decimal(p,c->pulse[0]);
    p=decimal(p,c->pulse[1]);
    p=decimal(p,c->relays);
    *p++='\n';
    return (uint8_t)(p-reply);
}

uint8_t controller_feed(Controller *c, Parser *p, uint8_t byte, char reply[REPLY_SIZE]) {
    if (byte != '\n') {
        if (byte < 32 || byte > 126 || p->n >= MAX_FRAME-1 || p->reject) {
            p->reject = true;
            controller_stop(c,BAD_FRAME);
        } else p->data[p->n++] = (char)byte;
        return 0;
    }
    p->data[p->n] = 0;
    Result r = p->reject ? BAD_FRAME : dispatch(c,p->data);
    p->n = 0;
    p->reject = false;
    // Preserve the original trip cause if a stale SET follows an interlock.
    if (r != OK && !(r == NOT_ARMED && c->fault != OK)) controller_stop(c,r);
    return status(c,r,reply);
}
