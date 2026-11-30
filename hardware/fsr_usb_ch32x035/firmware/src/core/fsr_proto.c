/*
 * FSR Hand Sensor protocol engine, see fsr_proto.h and ../../PROTOCOL.md.
 *
 * Ported from the RP2040 firmware (hardware/fsr_usb_rp2040/firmware/src/main.c);
 * the wire format and command set are unchanged. Differences: the board specifics come from
 * fsr_board.h and fsr_platform.h, and the INFO reply carries a few more keys (clock, flash, reset).
 *
 * Output (default): one CSV line per frame, "seq,t_us,f1,f2,f3,f4\n", so `cat /dev/ttyACM0`
 * just works. Optional binary framed mode (MODE BIN). Commands (ASCII lines, case-insensitive):
 * HELP INFO STATS RATE OS MODE START STOP CLEAR BOOT REBOOT. Replies always start with "# ".
 *
 * Never blocks on USB: when no host has the port open, or the host is too slow, frames are
 * dropped and counted (the seq counter shows the gap).
 *
 * SPDX-License-Identifier: MIT
 */
#include "fsr_proto.h"

#include <stdarg.h>
#include <string.h>

#include "fsr_config.h"
#include "fsr_crc.h"
#include "fsr_fmt.h"
#include "fsr_platform.h"

#define TICKS_PER_US (FSR_TICK_HZ / 1000000u)

typedef enum { MODE_CSV = 0, MODE_BIN = 1 } out_mode_t;

static out_mode_t out_mode = MODE_CSV;
static bool streaming = true;
static fsr_plan_t plan;
static uint32_t os_requested = FSR_DEFAULT_OVERSAMPLE;
static uint32_t error_bits;
static bool was_connected;
static bool cdc_dtr;     // last DTR state seen by fsr_proto_line_state
static bool session_new; // DTR went 0 -> 1: start a new session (clear + banner)
static bool session_live;   // connected and the greeting pause is over: replies and frames go out
static uint64_t greet_at_us; // end of the greeting pause of the current session

static uint32_t cnt_sent;     // frames written to USB
static uint32_t cnt_drop_usb; // host connected but TX buffer full -> dropped
static uint32_t cnt_no_host;  // frames produced while no host had the port open (or STOP)
static uint32_t cnt_reply_overflow;

static enum { ACT_NONE, ACT_BOOT, ACT_REBOOT } pending_action = ACT_NONE;
static uint64_t action_at_us;

static uint64_t now_us(void) {
    return fsr_plat_ticks() / TICKS_PER_US;
}

// ---------------------------------------------------------------------------
// binary frames

size_t fsr_proto_build_frame(uint8_t *out, uint8_t type, const void *payload, uint8_t len) {
    out[0] = FSR_SYNC0;
    out[1] = FSR_SYNC1;
    out[2] = type;
    out[3] = len;
    memcpy(out + 4, payload, len);
    uint16_t c = fsr_crc16(out + 2, (size_t) len + 2u);
    out[4 + len] = (uint8_t) (c & 0xFFu);
    out[5 + len] = (uint8_t) (c >> 8);
    return (size_t) len + 6u;
}

// ---------------------------------------------------------------------------
// replies: queued text, sent before any further sample data

static uint8_t reply_buf[FSR_REPLY_BUF_SIZE];
static size_t reply_len, reply_pos;
static bool reply_truncated; // a reply line did not fit: drop the rest until the buffer has drained

// Room always kept free for the overflow notice, so a truncated reply is never silent.
#define REPLY_RESERVE 96u
static const char REPLY_OVERFLOW_MSG[] = "# ERR reply overflow: output truncated (send fewer commands at once)";

static void reply_reset(void) {
    reply_len = reply_pos = 0;
    reply_truncated = false;
}

// One text line ("# ..." without newline) in the current output format: '\n'-terminated text in
// CSV mode, a CRC-checked text frame in binary mode. `out` must hold len + 6 bytes.
static size_t encode_line(uint8_t *out, const char *line, size_t len) {
    if (out_mode == MODE_CSV) {
        memcpy(out, line, len);
        out[len] = '\n';
        return len + 1u;
    }
    return fsr_proto_build_frame(out, FSR_FRAME_TEXT, line, (uint8_t) (len > 255 ? 255 : len));
}

static void reply_raw(const uint8_t *p, size_t n) {
    if (reply_pos == reply_len) {
        reply_reset();
    } else if (reply_pos && reply_len + n > sizeof(reply_buf) - REPLY_RESERVE) {
        // a slow host has taken part of the buffer: move the unsent tail to the front
        memmove(reply_buf, reply_buf + reply_pos, reply_len - reply_pos);
        reply_len -= reply_pos;
        reply_pos = 0;
    }
    if (reply_truncated) {
        cnt_reply_overflow++;
        return;
    }
    if (reply_len + n > sizeof(reply_buf) - REPLY_RESERVE) {
        cnt_reply_overflow++;
        reply_truncated = true;
        reply_len += encode_line(reply_buf + reply_len, REPLY_OVERFLOW_MSG, sizeof(REPLY_OVERFLOW_MSG) - 1u);
        return;
    }
    memcpy(reply_buf + reply_len, p, n);
    reply_len += n;
}

static void __attribute__((format(printf, 1, 2))) reply(const char *fmt, ...) {
    char line[256]; // the longest reply (STATS with every error flag set) is ~250 characters
    line[0] = '#';
    line[1] = ' ';
    va_list ap;
    va_start(ap, fmt);
    int n = fsr_vsnprintf(line + 2, sizeof(line) - 2, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    size_t len = 2u + ((size_t) n < sizeof(line) - 3 ? (size_t) n : sizeof(line) - 3);
    uint8_t enc[sizeof(line) + 6];
    reply_raw(enc, encode_line(enc, line, len));
}

static bool host_connected(void) {
    return fsr_plat_cdc_connected();
}

static void reply_pump(void) {
    while (reply_pos < reply_len) {
        uint32_t avail = fsr_plat_cdc_write_available();
        if (!avail) break;
        size_t n = reply_len - reply_pos;
        if (n > avail) n = avail;
        uint32_t w = fsr_plat_cdc_write(reply_buf + reply_pos, (uint32_t) n);
        if (!w) break;
        reply_pos += w;
    }
    if (reply_pos == reply_len) reply_reset();
}

// ---------------------------------------------------------------------------
// formatting helpers

static char *put_u32(char *p, uint32_t v) {
    char tmp[10];
    int n = 0;
    do {
        tmp[n++] = (char) ('0' + v % 10u);
        v /= 10u;
    } while (v);
    while (n) *p++ = tmp[--n];
    return p;
}

static void put_le16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t) v;
    p[1] = (uint8_t) (v >> 8);
}

static void put_le32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t) v;
    p[1] = (uint8_t) (v >> 8);
    p[2] = (uint8_t) (v >> 16);
    p[3] = (uint8_t) (v >> 24);
}

static void fmt_millihz(char *buf, size_t n, uint32_t mhz) {
    fsr_snprintf(buf, n, "%lu.%03lu", (unsigned long) (mhz / 1000u), (unsigned long) (mhz % 1000u));
}

static void error_string(char *buf, size_t n) {
    if (!error_bits) {
        fsr_snprintf(buf, n, "none");
        return;
    }
    fsr_snprintf(buf, n, "%s%s%s%s%s%s",
                 (error_bits & FSR_ERR_RING) ? "ring_drop," : "",
                 (error_bits & FSR_ERR_OVERRUN) ? "dma_overrun," : "",
                 (error_bits & FSR_ERR_FIFO) ? "adc_fifo_overflow," : "",
                 (error_bits & FSR_ERR_ADC) ? "adc_conversion," : "",
                 (error_bits & FSR_ERR_WATCHDOG) ? "watchdog_reset," : "",
                 (error_bits & FSR_ERR_FAULT) ? "cpu_fault," : "");
    size_t l = strlen(buf);
    if (l && buf[l - 1] == ',') buf[l - 1] = '\0';
}

size_t fsr_proto_format_csv(char *out, const fsr_frame_t *f) {
    char *p = out;
    p = put_u32(p, f->seq);
    *p++ = ',';
    p = put_u32(p, f->t_us);
    for (int i = 0; i < FSR_NUM_CH; i++) {
        *p++ = ',';
        p = put_u32(p, f->value[i]);
    }
    *p++ = '\n';
    return (size_t) (p - out);
}

// ---------------------------------------------------------------------------
// output of one frame

static void emit_frame(const fsr_frame_t *f) {
    if (!streaming || !session_live) {
        cnt_no_host++;
        return;
    }
    uint8_t buf[64];
    size_t len;
    if (out_mode == MODE_CSV) {
        len = fsr_proto_format_csv((char *) buf, f);
    } else {
        uint8_t pl[FSR_SAMPLE_PAYLOAD_LEN];
        put_le32(pl + 0, f->seq);
        put_le32(pl + 4, f->t_us);
        for (int i = 0; i < FSR_NUM_CH; i++) put_le16(pl + 8 + 2 * i, f->value[i]);
        put_le16(pl + 16, (uint16_t) (f->flags | (error_bits ? FSR_FLAG_ERROR_LATCHED : 0)));
        len = fsr_proto_build_frame(buf, FSR_FRAME_SAMPLE, pl, FSR_SAMPLE_PAYLOAD_LEN);
    }
    // replies go first; a frame is written whole or not at all
    if (reply_pos < reply_len || fsr_plat_cdc_write_available() < len) {
        cnt_drop_usb++;
        return;
    }
    fsr_plat_cdc_write(buf, (uint32_t) len);
    cnt_sent++;
}

// ---------------------------------------------------------------------------
// commands

static void reply_banner(void) {
    // CSV: start with a newline so the banner always begins a line of its own, even when the one
    // USB packet that was already in flight when the port was opened ended in the middle of a line
    if (out_mode == MODE_CSV) reply_raw((const uint8_t *) "\n", 1);
    reply("%s fw %s serial %s board %s (type HELP)", FSR_USB_PRODUCT, FSR_FW_VERSION, fsr_plat_serial(),
          FSR_BOARD_NAME);
    reply("seq,t_us,f1,f2,f3,f4");
}

static void reply_stats(void) {
    fsr_sampler_stats_t s;
    fsr_sampler_get_stats(&s);
    char err[96];
    error_string(err, sizeof(err));
    reply("STATS frames=%lu sent=%lu drop_usb=%lu no_host=%lu drop_ring=%lu dma_overrun=%lu "
          "adc_err=%lu fifo_over=%lu isr_lag_max_us=%lu reply_overflow=%lu error=%s",
          (unsigned long) s.frames, (unsigned long) cnt_sent, (unsigned long) cnt_drop_usb,
          (unsigned long) cnt_no_host, (unsigned long) s.ring_drops, (unsigned long) s.overruns,
          (unsigned long) s.adc_errors, (unsigned long) s.fifo_over, (unsigned long) s.isr_lag_max_us,
          (unsigned long) cnt_reply_overflow, err);
}

static void reply_info(void) {
    char act[24], adc[24], err[96];
    fmt_millihz(act, sizeof(act), plan.frame_rate_mhz);
    fmt_millihz(adc, sizeof(adc), plan.adc_rate_mhz);
    error_string(err, sizeof(err));
    reply("INFO begin");
    reply("product=%s", FSR_USB_PRODUCT);
    reply("board=%s", FSR_BOARD_NAME);
    reply("fw_version=%s", FSR_FW_VERSION);
    reply("usb_serial=%s", fsr_plat_serial());
    reply("usb_id=%04x:%04x", (unsigned) FSR_USB_VID, (unsigned) FSR_USB_PID);
    reply("mode=%s", out_mode == MODE_CSV ? "csv" : "bin");
    reply("streaming=%d", streaming ? 1 : 0);
    reply("rate_hz=%lu", (unsigned long) plan.rate_hz);
    reply("rate_actual_hz=%s", act);
    reply("oversample=%lu", (unsigned long) plan.os);
    reply("oversample_requested=%lu", (unsigned long) os_requested);
    reply("adc_rate_hz=%s", adc);
    reply("adc=%s, %lu conversions per finger in a row", FSR_ADC_DESC, (unsigned long) plan.group);
    reply("columns=seq,t_us,f1,f2,f3,f4");
    reply("t_us=device microseconds (u32, wraps every 71.6 min) at the centre of the averaging window");
    reply("clock=%s", FSR_CLOCK_DESC);
    reply("clock_tolerance_ppm=%lu", (unsigned long) FSR_CLOCK_TOLERANCE_PPM);
    reply("full_scale=%u", FSR_FULL_SCALE);
    reply("value=sum of oversampled 12-bit ADC codes scaled to 16 samples; value/%u = Vpin/%s (ratiometric)",
          FSR_FULL_SCALE, FSR_ADC_REF_NAME);
    reply("pins=%s", FSR_PINS_DESC);
    if (fsr_plat_flash_kb()) reply("flash_kb=%lu", (unsigned long) fsr_plat_flash_kb());
    reply("rate_range_hz=%u..%u", FSR_RATE_MIN_HZ, FSR_RATE_MAX_HZ);
    reply("reset_cause=%s", fsr_plat_reset_cause());
    reply("usb_asserts=%lu", (unsigned long) fsr_plat_usb_asserts());
    if (fsr_plat_last_fault()[0]) reply("last_fault=%s", fsr_plat_last_fault());
    reply("uptime_ms=%lu", (unsigned long) (now_us() / 1000u));
    reply("error=%s", err);
    reply_stats();
    reply("INFO end");
}

static void reply_help(void) {
    reply("HELP begin");
    reply("INFO          version, serial, rate, pin map, clock, counters");
    reply("STATS         one-line counters");
    reply("RATE <hz>     output rate %u..%u (default %u)", FSR_RATE_MIN_HZ, FSR_RATE_MAX_HZ, FSR_DEFAULT_RATE_HZ);
    reply("OS <n>        oversampling per channel per frame: 1,2,4..256 (default %u)", FSR_DEFAULT_OVERSAMPLE);
    reply("MODE CSV|BIN  output format (default CSV)");
    reply("START | STOP  start/stop streaming");
    reply("CLEAR         clear error latch and counters");
    reply("BOOT          %s", FSR_BOOT_HELP);
    reply("REBOOT        normal reboot");
    reply("HELP end");
}

static bool parse_u32(const char *s, uint32_t *out) {
    if (!*s) return false;
    uint64_t v = 0;
    for (; *s; s++) {
        if (*s < '0' || *s > '9') return false;
        v = v * 10u + (uint64_t) (*s - '0');
        if (v > 0xFFFFFFFFull) return false;
    }
    *out = (uint32_t) v;
    return true;
}

static void reply_cfg(const char *what) {
    char act[24];
    fmt_millihz(act, sizeof(act), plan.frame_rate_mhz);
    reply("OK %s rate_hz=%lu oversample=%lu rate_actual_hz=%s", what, (unsigned long) plan.rate_hz,
          (unsigned long) plan.os, act);
}

static void apply_cfg(uint32_t rate, uint32_t os, const char *what) {
    fsr_plan_t p;
    if (!fsr_plan(fsr_plat_hw(), rate, os, &p)) {
        reply("ERR %s: rate must be %u..%u and oversample a power of two 1..256", what, FSR_RATE_MIN_HZ,
              FSR_RATE_MAX_HZ);
        return;
    }
    os_requested = os;
    plan = p;
    fsr_plat_sampler_start(&plan);
    reply_cfg(what);
}

static void schedule(int action, uint32_t delay_ms) {
    pending_action = action;
    action_at_us = now_us() + (uint64_t) delay_ms * 1000u;
}

static bool is_alpha(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}

static char to_upper(char c) {
    return (c >= 'a' && c <= 'z') ? (char) (c - 'a' + 'A') : c;
}

static bool is_sep(char c) {
    return c == ' ' || c == '\t' || c == '=' || c == ',';
}

void fsr_proto_execute(char *line) {
    // Linux ttys echo by default (`cat /dev/ttyACM0` sends every line it receives straight back),
    // so our own CSV lines ("123,...") and replies ("# ...") come back as input. Commands always
    // start with a letter or '?': silently ignore anything else (and anything non-printable), so
    // an echo can never turn into an endless ERR feedback loop.
    if (!is_alpha(line[0]) && line[0] != '?') return;
    for (char *p = line; *p; p++) {
        if ((*p < 0x20 || *p > 0x7E) && *p != '\t') return;
    }
    char *argv[4];
    int argc = 0;
    for (char *p = line; *p; p++) *p = to_upper(*p);
    char *p = line;
    while (*p && argc < 4) {
        while (*p && is_sep(*p)) p++;
        if (!*p) break;
        argv[argc++] = p;
        while (*p && !is_sep(*p)) p++;
        if (*p) *p++ = '\0';
    }
    if (!argc) return;
    const char *cmd = argv[0];

    if (!strcmp(cmd, "HELP") || !strcmp(cmd, "?")) {
        reply_help();
    } else if (!strcmp(cmd, "INFO")) {
        reply_info();
    } else if (!strcmp(cmd, "STATS")) {
        reply_stats();
    } else if (!strcmp(cmd, "RATE")) {
        uint32_t r;
        if (argc < 2) reply_cfg("RATE");
        else if (!parse_u32(argv[1], &r)) reply("ERR RATE: not a number");
        else apply_cfg(r, os_requested, "RATE");
    } else if (!strcmp(cmd, "OS") || !strcmp(cmd, "OVERSAMPLE")) {
        uint32_t n;
        if (argc < 2) reply_cfg("OS");
        else if (!parse_u32(argv[1], &n)) reply("ERR OS: not a number");
        else apply_cfg(plan.rate_hz, n, "OS");
    } else if (!strcmp(cmd, "MODE")) {
        if (argc < 2) {
            reply("OK MODE %s", out_mode == MODE_CSV ? "CSV" : "BIN");
        } else if (!strcmp(argv[1], "CSV") || !strcmp(argv[1], "TEXT")) {
            out_mode = MODE_CSV;
            reply("OK MODE CSV");
            reply("seq,t_us,f1,f2,f3,f4");
        } else if (!strcmp(argv[1], "BIN") || !strcmp(argv[1], "BINARY")) {
            out_mode = MODE_BIN; // this reply already goes out as a binary text frame
            reply("OK MODE BIN");
        } else {
            reply("ERR MODE: use CSV or BIN");
        }
    } else if (!strcmp(cmd, "START")) {
        streaming = true;
        reply("OK START");
    } else if (!strcmp(cmd, "STOP")) {
        streaming = false;
        reply("OK STOP");
    } else if (!strcmp(cmd, "CLEAR")) {
        error_bits = 0;
        cnt_sent = cnt_drop_usb = cnt_no_host = cnt_reply_overflow = 0;
        fsr_sampler_clear_stats();
        reply("OK CLEAR");
    } else if (!strcmp(cmd, "BOOT") || !strcmp(cmd, "BOOTSEL") || !strcmp(cmd, "ISP") || !strcmp(cmd, "UF2")) {
        reply("OK BOOT %s", FSR_BOOT_REPLY);
        schedule(ACT_BOOT, 200);
    } else if (!strcmp(cmd, "REBOOT") || !strcmp(cmd, "RESET")) {
        reply("OK REBOOT");
        schedule(ACT_REBOOT, 200);
    } else {
        reply("ERR unknown command '%.24s' (try HELP)", cmd);
    }
}

// ---------------------------------------------------------------------------
// USB session start/end. Called from inside the USB stack's task when the host changes DTR (opens
// or closes the port), i.e. before the IN-transfer completions queued behind the request can
// re-arm the endpoint from the TX FIFO. Emptying the FIFO here (on both edges) means that, after a
// reopen, at most the one 64-byte packet already handed to the USB controller arrives ahead of the
// banner, even if the previous program had stopped reading. RTS-only changes do not touch the stream.

void fsr_proto_line_state(bool dtr, bool rts) {
    (void) rts;
    if (dtr == cdc_dtr) return;
    cdc_dtr = dtr;
    fsr_plat_cdc_write_clear();
    reply_reset();
    if (dtr) session_new = true;
}

void fsr_proto_line_coding(uint32_t baud) {
    // Arduino-style "1200-baud touch": `stty -F /dev/ttyACM0 1200`. Reboot a little later, from the
    // main loop, so the control transfer that carried the request completes first.
    if (baud == 1200u) schedule(ACT_BOOT, 100);
}

void fsr_proto_bus_reset(void) {
    cdc_dtr = false;
}

static char rx_line[96];
static size_t rx_len;
static bool rx_overflow;

static void poll_rx(void) {
    uint8_t buf[64];
    while (fsr_plat_cdc_available()) {
        uint32_t n = fsr_plat_cdc_read(buf, sizeof(buf));
        if (!n) break;
        for (uint32_t i = 0; i < n; i++) {
            char ch = (char) buf[i];
            if (ch == '\r' || ch == '\n' || ch == ';') {
                if (rx_overflow) reply("ERR line too long");
                else if (rx_len) {
                    rx_line[rx_len] = '\0';
                    fsr_proto_execute(rx_line);
                }
                rx_len = 0;
                rx_overflow = false;
            } else if (rx_len < sizeof(rx_line) - 1) {
                rx_line[rx_len++] = ch;
            } else {
                rx_overflow = true;
            }
        }
    }
}

// ---------------------------------------------------------------------------
// LED: fast blink (4 Hz) = streaming to an open port, 40 ms flash every 2 s = alive, nobody
// listening, solid = error latched.

static void led_update(uint64_t now, bool active) {
    bool on;
    if (error_bits) {
        on = true;
    } else if (active) {
        on = ((now / 125000u) & 1u) != 0;
    } else {
        on = (now % 2000000u) < 40000u;
    }
    fsr_plat_led(on);
}

static void check_errors(void) {
    fsr_sampler_stats_t s;
    fsr_sampler_get_stats(&s);
    if (s.ring_drops) error_bits |= FSR_ERR_RING;
    if (s.overruns) error_bits |= FSR_ERR_OVERRUN;
    if (s.fifo_over) error_bits |= FSR_ERR_FIFO;
    if (s.adc_errors) error_bits |= FSR_ERR_ADC;
}

uint32_t fsr_proto_error_bits(void) {
    return error_bits;
}

bool fsr_proto_pending_reboot(bool *bootloader) {
    if (bootloader) *bootloader = pending_action == ACT_BOOT;
    return pending_action != ACT_NONE;
}

// ---------------------------------------------------------------------------

static uint32_t last_sent;
static uint64_t last_activity; // 0 = nothing sent yet
static uint64_t next_check;

void fsr_proto_init(void) {
    error_bits |= fsr_plat_boot_errors();
    if (!fsr_plan(fsr_plat_hw(), FSR_DEFAULT_RATE_HZ, FSR_DEFAULT_OVERSAMPLE, &plan)) {
        fsr_plan(fsr_plat_hw(), 200, 16, &plan);
    }
    os_requested = plan.os;
    fsr_plat_sampler_start(&plan);
}

void fsr_proto_poll(void) {
    uint64_t now = now_us();
    if (!fsr_plat_usb_mounted()) cdc_dtr = false; // bus reset / re-enumeration: next DTR is a new session
    bool conn = host_connected();
    if (conn && (session_new || !was_connected)) {
        // New session (the line-state callback already emptied the TX FIFO): queue the banner, but
        // send nothing for FSR_GREETING_DELAY_MS. A program opening the port raises DTR first and
        // may only then flush its input (pyserial's open() does: DTR, then reset_input_buffer()),
        // which would throw away a banner sent at once. Commands received meanwhile are executed;
        // their replies follow the banner. Frames made during the pause count as no_host.
        fsr_plat_cdc_write_clear();
        reply_reset();
        reply_banner();
        greet_at_us = now + FSR_GREETING_DELAY_MS * 1000u;
    } else if (!conn && was_connected) {
        reply_reset();
    }
    session_new = false;
    was_connected = conn;
    session_live = conn && now >= greet_at_us;

    if (conn) {
        poll_rx();
        if (session_live) reply_pump();
    } else if (fsr_plat_cdc_available()) {
        poll_rx(); // e.g. `echo BOOT > /dev/ttyACM0` closes the port quickly
        reply_reset();
    }

    if (fsr_sampler_needs_restart()) fsr_plat_sampler_start(&plan); // overrun: realign the time base

    fsr_frame_t f;
    while (fsr_sampler_pop(&f)) emit_frame(&f);
    if (session_live) fsr_plat_cdc_write_flush();

    now = now_us();
    if (now >= next_check) { // every 10 ms is plenty
        check_errors();
        next_check = now + 10000u;
    }
    if (cnt_sent != last_sent) {
        last_sent = cnt_sent;
        last_activity = now ? now : 1u;
    }
    led_update(now, last_activity && now - last_activity < 300000u);

    if (pending_action != ACT_NONE && now >= action_at_us) {
        fsr_plat_sampler_stop();
        fsr_plat_led(false);
        fsr_plat_reboot(pending_action == ACT_BOOT);
    }
}
