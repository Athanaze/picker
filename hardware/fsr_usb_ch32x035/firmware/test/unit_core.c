/*
 * Unit tests of the portable firmware core (src/core), built with the host compiler
 * (make unit; AddressSanitizer + UBSan). A stub platform captures the USB output.
 *
 * SPDX-License-Identifier: MIT
 */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "fsr_config.h"
#include "fsr_crc.h"
#include "fsr_fmt.h"
#include "fsr_plan.h"
#include "fsr_platform.h"
#include "fsr_proto.h"
#include "fsr_sampler.h"

static int failures, checks;

#define CHECK(cond)                                                                         \
    do {                                                                                    \
        checks++;                                                                           \
        if (!(cond)) {                                                                      \
            failures++;                                                                     \
            fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond);        \
        }                                                                                   \
    } while (0)

#define CHECK_EQ_U(a, b)                                                                    \
    do {                                                                                    \
        unsigned long _a = (unsigned long) (a), _b = (unsigned long) (b);                   \
        checks++;                                                                           \
        if (_a != _b) {                                                                     \
            failures++;                                                                     \
            fprintf(stderr, "%s:%d: %s == %lu, expected %lu\n", __FILE__, __LINE__, #a, _a, _b); \
        }                                                                                   \
    } while (0)

// ---------------------------------------------------------------------------
// stub platform

static const fsr_hw_t hw = {
    .tick_hz = FSR_TICK_HZ,
    .conv_ticks = FSR_ADC_CONV_TICKS,
    .max_adc_rate = FSR_ADC_MAX_RATE,
    .block_samples = FSR_DMA_BLOCK_SAMPLES,
    .max_group = FSR_ADC_MAX_GROUP,
    .psc_max = 65536u,
    .arr_max = 65536u,
};

static uint64_t fake_ticks = 1000;
static bool mounted = true, connected = true;
static uint8_t out[1 << 16];
static size_t out_len;
static uint32_t tx_space = 2048; // what write_available reports
static uint8_t in[512];
static size_t in_len, in_pos;
static int sampler_starts, reboots, last_reboot_boot;
static fsr_plan_t started_plan;

uint64_t fsr_plat_ticks(void) { return fake_ticks; }
bool fsr_plat_usb_mounted(void) { return mounted; }
bool fsr_plat_cdc_connected(void) { return mounted && connected; }
uint32_t fsr_plat_cdc_available(void) { return (uint32_t) (in_len - in_pos); }
uint32_t fsr_plat_cdc_read(void *buf, uint32_t n) {
    uint32_t k = (uint32_t) (in_len - in_pos);
    if (k > n) k = n;
    memcpy(buf, in + in_pos, k);
    in_pos += k;
    return k;
}
uint32_t fsr_plat_cdc_write_available(void) { return tx_space; }
uint32_t fsr_plat_cdc_write(const void *buf, uint32_t n) {
    if (n > tx_space) n = tx_space;
    memcpy(out + out_len, buf, n);
    out_len += n;
    return n;
}
void fsr_plat_cdc_write_flush(void) {}
void fsr_plat_cdc_write_clear(void) {}
uint32_t fsr_plat_usb_asserts(void) { return 0; }
const fsr_hw_t *fsr_plat_hw(void) { return &hw; }
void fsr_plat_sampler_start(const fsr_plan_t *p) {
    sampler_starts++;
    started_plan = *p;
    fsr_sampler_begin(p, FSR_TICK_HZ / 1000000u, FSR_ADC_CONV_TICKS, fake_ticks + p->trig_ticks);
}
void fsr_plat_sampler_stop(void) { fsr_sampler_end(); }
uint32_t fsr_plat_irq_save(void) { return 0; }
void fsr_plat_irq_restore(uint32_t s) { (void) s; }
void fsr_plat_led(bool on) { (void) on; }
const char *fsr_plat_serial(void) { return "00112233445566778899AABB"; }
uint32_t fsr_plat_flash_kb(void) { return 62; }
const char *fsr_plat_reset_cause(void) { return "power_on"; }
uint32_t fsr_plat_boot_errors(void) { return 0; }
const char *fsr_plat_last_fault(void) { return ""; }
void fsr_plat_watchdog_feed(void) {}
#include <setjmp.h>
static jmp_buf reboot_jmp;
void fsr_plat_reboot(bool bootloader) {
    reboots++;
    last_reboot_boot = bootloader;
    longjmp(reboot_jmp, 1);
}

static void send(const char *s) {
    size_t n = strlen(s);
    memcpy(in + in_len, s, n);
    in_len += n;
}

static void out_reset(void) {
    out_len = 0;
}

static const char *out_str(void) {
    out[out_len] = 0;
    return (const char *) out;
}

// ---------------------------------------------------------------------------

static void test_crc(void) {
    CHECK_EQ_U(fsr_crc16((const uint8_t *) "123456789", 9), 0x29B1);
    CHECK_EQ_U(fsr_crc16((const uint8_t *) "", 0), 0xFFFF);
    // against a bitwise reference
    uint8_t buf[300];
    for (int i = 0; i < 300; i++) buf[i] = (uint8_t) (i * 37 + 11);
    uint16_t c = 0xFFFF;
    for (int i = 0; i < 300; i++) {
        c ^= (uint16_t) (buf[i] << 8);
        for (int b = 0; b < 8; b++) c = (c & 0x8000) ? (uint16_t) ((c << 1) ^ 0x1021) : (uint16_t) (c << 1);
    }
    CHECK_EQ_U(fsr_crc16(buf, 300), c);
}

static void fmt_case(const char *expect, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
static void fmt_case(const char *expect, const char *fmt, ...) {
    char a[128], b[128];
    va_list ap, ap2;
    va_start(ap, fmt);
    va_copy(ap2, ap);
    int na = fsr_vsnprintf(a, sizeof(a), fmt, ap);
    int nb = vsnprintf(b, sizeof(b), fmt, ap2);
    va_end(ap2);
    va_end(ap);
    checks++;
    if (strcmp(a, b) || na != nb || (expect && strcmp(a, expect))) {
        failures++;
        fprintf(stderr, "fmt '%s': got '%s' (%d), libc '%s' (%d)\n", fmt, a, na, b, nb);
    }
}

static void test_fmt(void) {
    fmt_case("x=42", "x=%d", 42);
    fmt_case("-7", "%d", -7);
    fmt_case("4294967295", "%lu", (unsigned long) 0xFFFFFFFFu);
    fmt_case("1a86:fe0c", "%04x:%04x", 0x1A86u, 0xFE0Cu);
    fmt_case("00ab", "%04x", 0xABu);
    fmt_case("ABCDEF", "%X", 0xABCDEFu);
    fmt_case("[  5]", "[%3u]", 5u);
    fmt_case("[5  ]", "[%-3u]", 5u);
    fmt_case("[-05]", "[%03d]", -5);
    fmt_case("200.005", "%lu.%03lu", 200ul, 5ul);
    fmt_case("'ABCDEFGHIJKLMNOPQRSTUVWX'", "'%.24s'", "ABCDEFGHIJKLMNOPQRSTUVWXYZ");
    fmt_case("100%", "100%%");
    fmt_case("c=Z", "c=%c", 'Z');
    fmt_case("[ab   ]", "[%-5s]", "ab");
    fmt_case("-2147483648", "%ld", (long) INT32_MIN);
    // truncation keeps the would-be length and terminates
    char small[6];
    int n = fsr_snprintf(small, sizeof(small), "%s", "hello world");
    CHECK_EQ_U(n, 11);
    CHECK(!strcmp(small, "hello"));
}

static void test_plan(void) {
    fsr_plan_t p;
    // defaults: 200 Hz x 16, groups of 4 -> 800 scans/s, 60000 ticks
    CHECK(fsr_plan(&hw, 200, 16, &p));
    CHECK_EQ_U(p.os, 16);
    CHECK_EQ_U(p.group, 4);
    CHECK_EQ_U(p.scan_len, 16);
    CHECK_EQ_U(p.scans_per_frame, 4);
    CHECK_EQ_U(p.scans_per_block, 4);
    CHECK_EQ_U(p.trig_ticks, 60000);
    CHECK_EQ_U(p.psc_div, 1);
    CHECK_EQ_U(p.arr_div, 60000);
    CHECK_EQ_U(p.frame_rate_mhz, 200000);
    CHECK_EQ_U(p.adc_rate_mhz, 12800000);
    // 1 kHz and 2 kHz stay exact
    CHECK(fsr_plan(&hw, 1000, 16, &p) && p.frame_rate_mhz == 1000000 && p.os == 16);
    CHECK(fsr_plan(&hw, 2000, 16, &p) && p.frame_rate_mhz == 2000000 && p.os == 16);
    // too fast for the ADC: oversampling is lowered
    CHECK(fsr_plan(&hw, 2000, 32, &p) && p.os == 16);
    CHECK(fsr_plan(&hw, 2000, 256, &p) && p.os == 16);
    CHECK(fsr_plan(&hw, 200, 256, &p) && p.os == 128);
    CHECK(fsr_plan(&hw, 1, 256, &p) && p.os == 256 && p.frame_rate_mhz == 1000);
    // small oversampling: groups shrink
    CHECK(fsr_plan(&hw, 500, 1, &p) && p.group == 1 && p.scan_len == 4 && p.scans_per_frame == 1);
    CHECK(fsr_plan(&hw, 500, 2, &p) && p.group == 2 && p.scan_len == 8 && p.scans_per_frame == 1);
    // invalid requests
    CHECK(!fsr_plan(&hw, 0, 16, &p));
    CHECK(!fsr_plan(&hw, 2001, 16, &p));
    CHECK(!fsr_plan(&hw, 200, 3, &p));
    CHECK(!fsr_plan(&hw, 200, 0, &p));
    CHECK(!fsr_plan(&hw, 200, 512, &p));
    // exhaustive: every rate and oversampling either fails cleanly or gives a consistent plan
    unsigned bad = 0, worst_ppm = 0;
    for (uint32_t r = 1; r <= 2000; r++) {
        for (uint32_t lg = 0; lg <= 8; lg++) {
            if (!fsr_plan(&hw, r, 1u << lg, &p)) {
                bad++;
                continue;
            }
            uint64_t conv = (uint64_t) 4 * p.os * r;
            int ok = p.os <= (1u << lg) && conv <= FSR_ADC_MAX_RATE && p.psc_div >= 1 && p.psc_div <= 65536 &&
                     p.arr_div >= 2 && p.arr_div <= 65536 && p.trig_ticks == p.psc_div * p.arr_div &&
                     (uint64_t) p.trig_ticks * 4 >= (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS * 5 &&
                     p.group * 4 == p.scan_len && p.scan_len <= 16 && p.os == p.group * p.scans_per_frame &&
                     p.scans_per_block >= 1 && p.scans_per_block <= p.scans_per_frame &&
                     p.scans_per_frame % p.scans_per_block == 0 &&
                     p.scan_len * p.scans_per_block <= FSR_DMA_BLOCK_SAMPLES;
            if (!ok) {
                failures++;
                fprintf(stderr, "plan %u Hz os %u inconsistent\n", r, 1u << lg);
            }
            double ideal = (double) r * 1000.0;
            double err = (double) p.frame_rate_mhz - ideal;
            unsigned ppm = (unsigned) (1e6 * (err < 0 ? -err : err) / ideal);
            if (ppm > worst_ppm) worst_ppm = ppm;
            // the DMA interrupt never comes faster than every 500 us
            double block_s = (double) p.scans_per_block * p.trig_ticks / FSR_TICK_HZ;
            if (block_s < 0.0005 - 1e-9) {
                failures++;
                fprintf(stderr, "plan %u Hz os %u: block %.6f s\n", r, 1u << lg, block_s);
            }
            checks++;
        }
    }
    CHECK_EQ_U(bad, 0);
    CHECK(worst_ppm <= 1000); // frame_rate_mhz is truncated to 1 mHz: <= 1000 ppm at 1 Hz
    printf("plan: worst output-rate error %u ppm (incl. milli-Hz truncation)\n", worst_ppm);
}

static void feed_plan_blocks(const fsr_plan_t *p, uint64_t t0, uint32_t nblocks, const uint16_t code[4], uint64_t *block_end,
                             uint64_t late) {
    static uint16_t buf[FSR_DMA_BLOCK_SAMPLES];
    for (uint32_t b = 0; b < nblocks; b++) {
        uint32_t n = 0;
        for (uint32_t s = 0; s < p->scans_per_block; s++)
            for (unsigned c = 0; c < 4; c++)
                for (uint32_t g = 0; g < p->group; g++) buf[n++] = code[c];
        fsr_sampler_block(buf, *block_end + late, false);
        *block_end += (uint64_t) p->scans_per_block * p->trig_ticks;
    }
    (void) t0;
}

static void test_sampler(void) {
    static const uint16_t code[4] = {1000, 2000, 3000, 4095};
    uint32_t os_list[] = {1, 2, 4, 16, 64, 256};
    uint32_t seq_expect = 0;
    for (unsigned k = 0; k < sizeof(os_list) / sizeof(os_list[0]); k++) {
        fsr_plan_t p;
        CHECK(fsr_plan(&hw, 50, os_list[k], &p));
        uint64_t t0 = 48000000ull * 10; // 10 s
        fsr_sampler_begin(&p, 48, FSR_ADC_CONV_TICKS, t0);
        uint64_t block_end = t0 + (uint64_t) (p.scans_per_block - 1) * p.trig_ticks + (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        uint32_t blocks_per_frame = p.scans_per_frame / p.scans_per_block;
        feed_plan_blocks(&p, t0, blocks_per_frame * 5, code, &block_end, 96);
        fsr_frame_t f;
        uint32_t nf = 0, prev_t = 0;
        while (fsr_sampler_pop(&f)) {
            CHECK_EQ_U(f.seq, seq_expect);
            seq_expect++;
            CHECK_EQ_U(f.value[0], 16000);
            CHECK_EQ_U(f.value[1], 32000);
            CHECK_EQ_U(f.value[2], 48000);
            CHECK_EQ_U(f.value[3], 65520);
            CHECK_EQ_U(f.flags, nf == 0 ? FSR_FLAG_RESTART : 0);
            if (nf == 0) {
                // centre of the first frame
                uint64_t c = t0 + ((uint64_t) (p.scans_per_frame - 1) * p.trig_ticks + (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS) / 2;
                CHECK_EQ_U(f.t_us, (uint32_t) (c / 48));
            } else {
                CHECK_EQ_U(f.t_us - prev_t, 20000); // 50 Hz, exact
            }
            prev_t = f.t_us;
            nf++;
        }
        CHECK_EQ_U(nf, 5);
    }
    fsr_sampler_stats_t st;
    fsr_sampler_get_stats(&st);
    CHECK_EQ_U(st.overruns, 0);
    CHECK_EQ_U(st.ring_drops, 0);
    CHECK(st.isr_lag_max_us <= 3);

    // group layout: different values inside one group are averaged per finger
    {
        fsr_plan_t p;
        CHECK(fsr_plan(&hw, 200, 4, &p) && p.group == 4 && p.scans_per_frame == 1);
        fsr_sampler_begin(&p, 48, FSR_ADC_CONV_TICKS, 0);
        uint16_t buf[16] = {0, 4, 8, 12, 100, 100, 100, 100, 4095, 4095, 4095, 4095, 1, 2, 3, 4};
        uint64_t end = (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        CHECK(fsr_sampler_block(buf, end, false));
        fsr_frame_t f;
        CHECK(fsr_sampler_pop(&f));
        CHECK_EQ_U(f.value[0], 24 * 4);
        CHECK_EQ_U(f.value[1], 400 * 4);
        CHECK_EQ_U(f.value[2], 65520);
        CHECK_EQ_U(f.value[3], 10 * 4);
        CHECK_EQ_U(f.seq, seq_expect);
        seq_expect++;
        // rounding of large sums: os 256 -> sum >> 4 with rounding
        CHECK_EQ_U(fsr_scale_sum(256u * 4095u, 8), 65520);
        CHECK_EQ_U(fsr_scale_sum(8, 8), 1);  // 0.5 rounds up
        CHECK_EQ_U(fsr_scale_sum(7, 8), 0);
        CHECK_EQ_U(fsr_scale_sum(4095, 0), 65520);
    }

    // a block more than a whole block late: overrun, sampler stops and asks for a restart
    {
        fsr_plan_t p;
        CHECK(fsr_plan(&hw, 200, 16, &p));
        fsr_sampler_begin(&p, 48, FSR_ADC_CONV_TICKS, 0);
        uint64_t end = (uint64_t) (p.scans_per_block - 1) * p.trig_ticks + (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        uint16_t buf[FSR_DMA_BLOCK_SAMPLES] = {0};
        CHECK(fsr_sampler_block(buf, end + 100, false));
        end += (uint64_t) p.scans_per_block * p.trig_ticks;
        CHECK(!fsr_sampler_needs_restart());
        CHECK(!fsr_sampler_block(buf, end + (uint64_t) p.scans_per_block * p.trig_ticks + 1000, false));
        CHECK(fsr_sampler_needs_restart());
        fsr_sampler_get_stats(&st);
        CHECK_EQ_U(st.overruns, 1);
        CHECK(!fsr_sampler_block(buf, end, false)); // ignored until restarted
        fsr_frame_t f;
        while (fsr_sampler_pop(&f)) seq_expect = f.seq + 1;
        fsr_sampler_clear_stats();
        fsr_sampler_get_stats(&st);
        CHECK_EQ_U(st.overruns, 0);
        CHECK(st.frames > 0); // stays monotonic
    }

    // ring overflow: frames that the main loop does not pick up are counted
    {
        fsr_plan_t p;
        CHECK(fsr_plan(&hw, 2000, 1, &p) && p.scans_per_block == 1);
        fsr_sampler_begin(&p, 48, FSR_ADC_CONV_TICKS, 0);
        uint64_t end = (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        static const uint16_t z[4] = {0, 0, 0, 0};
        feed_plan_blocks(&p, 0, FSR_RING_LEN + 10, z, &end, 0);
        fsr_sampler_get_stats(&st);
        CHECK_EQ_U(st.ring_drops, 10);
        fsr_frame_t f;
        unsigned n = 0;
        while (fsr_sampler_pop(&f)) n++;
        CHECK_EQ_U(n, FSR_RING_LEN);
        fsr_sampler_clear_stats();
    }
}

// ---------------------------------------------------------------------------
// protocol engine

static int count_lines_starting(const char *s, const char *prefix) {
    int n = 0;
    size_t pl = strlen(prefix);
    for (const char *p = s; *p;) {
        if (!strncmp(p, prefix, pl)) n++;
        const char *nl = strchr(p, '\n');
        if (!nl) break;
        p = nl + 1;
    }
    return n;
}

static void poll_n(int n) {
    for (int i = 0; i < n; i++) fsr_proto_poll();
}

static void test_proto(void) {
    if (setjmp(reboot_jmp)) {
        fprintf(stderr, "unexpected reboot\n");
        failures++;
        return;
    }
    fsr_proto_init();
    CHECK_EQ_U(sampler_starts, 1);
    CHECK_EQ_U(started_plan.rate_hz, 200);
    CHECK_EQ_U(started_plan.os, 16);

    // the host opens the port: nothing for FSR_GREETING_DELAY_MS (the opener may still flush its
    // input), then the banner (with a leading newline in CSV mode); a command sent during the
    // pause is answered after the banner
    fsr_proto_line_state(true, true);
    poll_n(2);
    CHECK_EQ_U(out_len, 0);
    send("STOP;START\n");
    fake_ticks += 48000ull * (FSR_GREETING_DELAY_MS - 1);
    poll_n(2);
    CHECK_EQ_U(out_len, 0);
    fake_ticks += 48000ull * 1;
    poll_n(2);
    CHECK(!strcmp(out_str(), "\n# FSR Hand Sensor fw " FSR_FW_VERSION " serial 00112233445566778899AABB board ch32x035f7p6 (type HELP)\n"
                             "# seq,t_us,f1,f2,f3,f4\n# OK STOP\n# OK START\n"));
    out_reset();

    // INFO
    send("info\n");
    poll_n(2);
    const char *s = out_str();
    CHECK(strstr(s, "# INFO begin\n# product=FSR Hand Sensor\n# board=ch32x035f7p6\n") != NULL);
    CHECK(strstr(s, "# usb_id=1a86:fe0c\n") != NULL);
    CHECK(strstr(s, "# rate_actual_hz=200.000\n") != NULL);
    CHECK(strstr(s, "# adc_rate_hz=12800.000\n") != NULL);
    CHECK(strstr(s, "# clock=HSI 48 MHz internal RC, no crystal, about +-1.7 % (t_us scale uncalibrated)\n") != NULL);
    CHECK(strstr(s, "# clock_tolerance_ppm=17000\n") != NULL);
    CHECK(strstr(s, "# flash_kb=62\n") != NULL);
    CHECK(strstr(s, "# pins=F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12\n") != NULL);
    CHECK(strstr(s, "# STATS frames=") != NULL);
    CHECK(strstr(s, "# INFO end\n") != NULL);
    out_reset();

    // RATE / OS replies, case-insensitive, separators
    send("rate=1000\n");
    poll_n(2);
    CHECK(!strcmp(out_str(), "# OK RATE rate_hz=1000 oversample=16 rate_actual_hz=1000.000\n"));
    CHECK_EQ_U(started_plan.rate_hz, 1000);
    out_reset();
    send("OS 32;RATE 2000\n");
    poll_n(2);
    CHECK(!strcmp(out_str(), "# OK OS rate_hz=1000 oversample=32 rate_actual_hz=1000.000\n"
                             "# OK RATE rate_hz=2000 oversample=16 rate_actual_hz=2000.000\n"));
    out_reset();
    send("RATE 0\nRATE x\nOS 3\nNOPE\n");
    poll_n(2);
    CHECK(!strcmp(out_str(), "# ERR RATE: rate must be 1..2000 and oversample a power of two 1..256\n"
                             "# ERR RATE: not a number\n"
                             "# ERR OS: rate must be 1..2000 and oversample a power of two 1..256\n"
                             "# ERR unknown command 'NOPE' (try HELP)\n"));
    out_reset();
    send("RATE 200\nOS 16\n");
    poll_n(2);
    out_reset();

    // echoed data lines and replies are ignored without a reply
    send("12,34,5,6,7,8\n# OK RATE\n\n;;\r\n");
    poll_n(2);
    CHECK_EQ_U(out_len, 0);

    // overlong line
    char longl[200];
    memset(longl, 'A', sizeof(longl) - 2);
    longl[sizeof(longl) - 2] = '\n';
    longl[sizeof(longl) - 1] = 0;
    send(longl);
    poll_n(2);
    CHECK(!strcmp(out_str(), "# ERR line too long\n"));
    out_reset();

    // frames: CSV
    fsr_frame_t f = {.seq = 7, .t_us = 123456, .value = {1, 2, 3, 65520}, .flags = 0};
    char csv[64];
    size_t n = fsr_proto_format_csv(csv, &f);
    CHECK(n == strlen("7,123456,1,2,3,65520\n") && !memcmp(csv, "7,123456,1,2,3,65520\n", n));
    f.seq = 0xFFFFFFFFu;
    f.t_us = 0xFFFFFFFFu;
    n = fsr_proto_format_csv(csv, &f);
    CHECK(n == strlen("4294967295,4294967295,1,2,3,65520\n") && !memcmp(csv, "4294967295,4294967295,1,2,3,65520\n", n));

    // MODE BIN: the reply is already a binary text frame with a valid CRC
    send("MODE BIN\n");
    poll_n(2);
    CHECK(out_len == 6 + 13);
    CHECK(out[0] == 0xA5 && out[1] == 0x5A && out[2] == FSR_FRAME_TEXT && out[3] == 13);
    CHECK(!memcmp(out + 4, "# OK MODE BIN", 13));
    uint16_t c = fsr_crc16(out + 2, 2 + 13);
    CHECK(out[17] == (c & 0xFF) && out[18] == (c >> 8));
    out_reset();

    // samples in binary mode: let the sampler run a few frames
    fsr_sampler_clear_stats();
    {
        fsr_plan_t p = started_plan;
        uint64_t t0 = fake_ticks + p.trig_ticks;
        uint64_t end = t0 + (uint64_t) (p.scans_per_block - 1) * p.trig_ticks + (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        static const uint16_t code[4] = {1, 2, 3, 4};
        feed_plan_blocks(&p, t0, (p.scans_per_frame / p.scans_per_block) * 3, code, &end, 50);
    }
    poll_n(1);
    CHECK_EQ_U(out_len, 3 * 24);
    for (int k = 0; k < 3 && out_len >= 72; k++) {
        const uint8_t *fr = out + 24 * k;
        CHECK(fr[0] == 0xA5 && fr[1] == 0x5A && fr[2] == FSR_FRAME_SAMPLE && fr[3] == 18);
        uint16_t cc = fsr_crc16(fr + 2, 20);
        CHECK(fr[22] == (cc & 0xFF) && fr[23] == (cc >> 8));
        uint16_t v1 = (uint16_t) (fr[12] | fr[13] << 8);
        CHECK_EQ_U(v1, 16);
        uint16_t flags = (uint16_t) (fr[20] | fr[21] << 8);
        CHECK_EQ_U(flags, k == 0 ? FSR_FLAG_RESTART : 0);
    }
    out_reset();
    send("MODE CSV\n");
    poll_n(2);
    CHECK(!strcmp(out_str(), "# OK MODE CSV\n# seq,t_us,f1,f2,f3,f4\n"));
    out_reset();

    // full USB buffer: frames dropped and counted, never partially written
    tx_space = 10;
    {
        fsr_plan_t p = started_plan;
        uint64_t t0 = fake_ticks + p.trig_ticks;
        uint64_t end = t0 + (uint64_t) (p.scans_per_block - 1) * p.trig_ticks + (uint64_t) p.scan_len * FSR_ADC_CONV_TICKS;
        static const uint16_t code[4] = {1, 2, 3, 4};
        fsr_plat_sampler_start(&p);
        feed_plan_blocks(&p, t0, (p.scans_per_frame / p.scans_per_block) * 2, code, &end, 50);
    }
    poll_n(1);
    CHECK_EQ_U(out_len, 0);
    tx_space = 2048;
    send("STATS\n");
    poll_n(2);
    CHECK(strstr(out_str(), " drop_usb=2 ") != NULL);
    CHECK(strstr(out_str(), " error=none") != NULL);
    out_reset();

    // reply overflow is never silent
    send("HELP;HELP;HELP;HELP;HELP;HELP;HELP;INFO\n");
    tx_space = 0; // the host does not read
    poll_n(2);
    tx_space = 1 << 15;
    poll_n(2);
    s = out_str();
    CHECK(count_lines_starting(s, "# ERR reply overflow: output truncated") == 1);
    CHECK(out_len <= FSR_REPLY_BUF_SIZE);
    out_reset();
    tx_space = 2048;
    send("STATS\n");
    poll_n(2);
    CHECK(strstr(out_str(), "reply_overflow=0 ") == NULL);
    out_reset();
    send("CLEAR\nSTATS\n");
    poll_n(2);
    CHECK(strstr(out_str(), "# OK CLEAR\n# STATS frames=") != NULL);
    CHECK(strstr(out_str(), " reply_overflow=0 error=none\n") != NULL);
    out_reset();

    // STOP/START
    send("STOP\n");
    poll_n(2);
    CHECK(!strcmp(out_str(), "# OK STOP\n"));
    out_reset();
    send("START\n");
    poll_n(2);
    out_reset();

    // close + reopen: new banner
    fsr_proto_line_state(false, false);
    connected = false;
    poll_n(1);
    connected = true;
    fsr_proto_line_state(true, false);
    poll_n(1);
    CHECK_EQ_U(out_len, 0);
    fake_ticks += 48000ull * FSR_GREETING_DELAY_MS;
    poll_n(1);
    CHECK(count_lines_starting(out_str() + 1, "# FSR Hand Sensor fw ") == 1);
    out_reset();

    // BOOT: reply first, reboot 200 ms later
    bool bl = false;
    send("BOOT\n");
    poll_n(2);
    CHECK(!strncmp(out_str(), "# OK BOOT entering USB ISP bootloader", 37));
    CHECK(fsr_proto_pending_reboot(&bl) && bl);
    if (!setjmp(reboot_jmp)) {
        fake_ticks += 48000ull * 199;
        poll_n(1);
        CHECK_EQ_U(reboots, 0);
        fake_ticks += 48000ull * 2;
        poll_n(1);
        CHECK(0 && "no reboot");
    }
    CHECK_EQ_U(reboots, 1);
    CHECK_EQ_U(last_reboot_boot, 1);
}

static void test_touch_1200(void) {
    // a fresh engine state is not available (static state); test the scheduling only
    if (!setjmp(reboot_jmp)) {
        fsr_proto_line_coding(115200);
        bool bl;
        // the BOOT from the previous test is still pending (we longjmp'd out of the reboot)
        fsr_proto_line_coding(1200);
        CHECK(fsr_proto_pending_reboot(&bl) && bl);
        fake_ticks += 48000ull * 101;
        poll_n(1);
        CHECK(0 && "no reboot");
    }
    CHECK_EQ_U(reboots, 2);
    CHECK_EQ_U(last_reboot_boot, 1);
}

int main(void) {
    test_crc();
    test_fmt();
    test_plan();
    test_sampler();
    test_proto();
    test_touch_1200();
    printf("%d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
