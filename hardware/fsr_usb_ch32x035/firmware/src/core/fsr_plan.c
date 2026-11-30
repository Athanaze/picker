/*
 * See fsr_plan.h.
 *
 * SPDX-License-Identifier: MIT
 */
#include "fsr_plan.h"

#include "fsr_config.h"

// A trigger must leave the ADC idle for at least 1/4 of a scan before the next one (the scan
// takes scan_len * conv_ticks; a trigger arriving during a scan would be lost or restart it).
#define TRIG_MARGIN_NUM 5u
#define TRIG_MARGIN_DEN 4u

static uint32_t min_u32(uint32_t a, uint32_t b) {
    return a < b ? a : b;
}

// Split a period of `ticks` into prescaler * counter period, both within the timer's range,
// exactly if a divisor is found in a short search, otherwise rounded (error < 1 / arr).
static bool split_period(const fsr_hw_t *hw, uint64_t ticks, uint32_t *psc, uint32_t *arr) {
    if (ticks < 2) return false;
    uint64_t dmin = (ticks + hw->arr_max - 1u) / hw->arr_max;
    if (dmin < 1u) dmin = 1u;
    if (dmin > hw->psc_max) return false;
    uint64_t dlim = dmin * 2u + 64u;
    if (dlim > hw->psc_max) dlim = hw->psc_max;
    for (uint64_t d = dmin; d <= dlim; d++) {
        if (ticks % d == 0u && ticks / d <= hw->arr_max) {
            *psc = (uint32_t) d;
            *arr = (uint32_t) (ticks / d);
            return true;
        }
    }
    for (uint64_t d = dmin; d <= hw->psc_max; d++) {
        uint64_t a = (ticks + d / 2u) / d;
        if (a >= 2u && a <= hw->arr_max) {
            *psc = (uint32_t) d;
            *arr = (uint32_t) a;
            return true;
        }
    }
    return false;
}

bool fsr_plan(const fsr_hw_t *hw, uint32_t rate_hz, uint32_t os_req, fsr_plan_t *out) {
    if (rate_hz < FSR_RATE_MIN_HZ || rate_hz > FSR_RATE_MAX_HZ) return false;
    if (os_req == 0 || os_req > (1u << FSR_OS_MAX_LOG2) || (os_req & (os_req - 1u))) return false;
    uint32_t lg = (uint32_t) __builtin_ctz(os_req);
    bool went_down = false, went_up = false; // never oscillate between too fast and too slow
    for (;;) {
        uint32_t os = 1u << lg;
        uint32_t group = min_u32(os, hw->max_group);
        uint32_t scan_len = FSR_NUM_CH * group;
        uint32_t spf = os / group;
        uint64_t scans_per_s = (uint64_t) rate_hz * spf;
        uint64_t ticks = ((uint64_t) hw->tick_hz + scans_per_s / 2u) / scans_per_s;
        uint64_t conv_per_s = (uint64_t) FSR_NUM_CH * os * rate_hz;
        uint64_t scan_ticks = (uint64_t) scan_len * hw->conv_ticks;
        bool too_fast = conv_per_s > hw->max_adc_rate || ticks * TRIG_MARGIN_DEN < scan_ticks * TRIG_MARGIN_NUM;
        bool too_slow = ticks > (uint64_t) hw->psc_max * hw->arr_max;
        if (too_fast) {
            if (lg == 0 || went_up) return false;
            lg--;
            went_down = true;
            continue;
        }
        if (too_slow) {
            if (lg >= FSR_OS_MAX_LOG2 || went_down) return false;
            lg++;
            went_up = true;
            continue;
        }
        uint32_t psc, arr;
        if (!split_period(hw, ticks, &psc, &arr)) return false;
        uint64_t trig = (uint64_t) psc * arr;
        if (trig * TRIG_MARGIN_DEN < scan_ticks * TRIG_MARGIN_NUM) return false; // rounding never gets here

        uint32_t spb = hw->block_samples / scan_len; // both powers of two
        if (spb == 0) return false;
        if (spb > spf) spb = spf;

        out->rate_hz = rate_hz;
        out->os = os;
        out->os_log2 = lg;
        out->group = group;
        out->scan_len = scan_len;
        out->scans_per_frame = spf;
        out->scans_per_block = spb;
        out->psc_div = psc;
        out->arr_div = arr;
        out->trig_ticks = (uint32_t) trig;
        out->adc_rate_mhz = (uint32_t) (((uint64_t) hw->tick_hz * 1000u * scan_len) / trig);
        out->frame_rate_mhz = (uint32_t) (((uint64_t) hw->tick_hz * 1000u) / (trig * spf));
        return true;
    }
}
