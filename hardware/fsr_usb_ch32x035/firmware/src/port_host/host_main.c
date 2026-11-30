/*
 * Host (Linux) build of the FSR Hand Sensor firmware core, for tests without hardware.
 *
 * It runs the very same protocol engine and sampler code as the CH32X035 firmware (src/core),
 * but the USB CDC port is a pseudo-terminal and the ADC is fake:
 *
 *   - "DTR" = a program has the pty's slave side open (the master sees POLLHUP while nobody has).
 *   - SET_LINE_CODING = the slave's termios speed; switching it to 1200 baud is the 1200-baud touch.
 *   - TX/RX buffers have the TinyUSB sizes (2048/256 bytes), so a host that stops reading makes
 *     the firmware drop frames exactly like the board does.
 *   - The DMA half-buffer interrupt is simulated at the planned instants of a 48 MHz tick clock
 *     derived from CLOCK_MONOTONIC, optionally running fast or slow (--drift-ppm) like the
 *     CH32X035's internal RC oscillator.
 *   - BOOT / 1200-baud: the pty disappears for --boot-ms (the "ISP bootloader"), then the program
 *     restarts itself with a new pty (exit code 42 instead with --boot-exit). REBOOT: the same with
 *     --reboot-ms. --link keeps a stable symlink to the current pty, like the udev rule's
 *     /dev/fsr_hand.
 *
 * stdout (line buffered): "PTY <path>" once the port exists, "EVENT boot" / "EVENT reboot".
 *
 *   fsr_host [--link PATH] [--serial S] [--adc A,B,C,D] [--drift-ppm X]
 *            [--boot-ms N] [--reboot-ms N] [--boot-exit] [--max-seconds N]
 *
 * SPDX-License-Identifier: MIT
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include "fsr_config.h"
#include "fsr_platform.h"
#include "fsr_proto.h"
#include "fsr_sampler.h"

// ---------------------------------------------------------------------------
// options

static const char *opt_link;
static char opt_serial[64] = "0123456789ABCDEF01234567"; // 24 hex digits like the chip's 96-bit UID
static unsigned opt_adc[FSR_NUM_CH] = {1000, 2000, 3000, 4000};
static double opt_drift_ppm;
static unsigned opt_boot_ms = 3000;   // simulated time spent in the ISP bootloader
static unsigned opt_reboot_ms = 300;  // simulated USB re-enumeration after REBOOT
static int opt_boot_exit;
static double opt_max_seconds;        // 0 = run forever
static const char *opt_reset_cause = "power_on";
static char **saved_argv;

// ---------------------------------------------------------------------------
// time: 48 MHz ticks since start, optionally scaled like a crystal-less oscillator

static struct timespec t_start;

static uint64_t host_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t) (t.tv_sec - t_start.tv_sec) * 1000000000ull + (uint64_t) t.tv_nsec - (uint64_t) t_start.tv_nsec;
}

uint64_t fsr_plat_ticks(void) {
    double ns = (double) host_ns();
    return (uint64_t) (ns * (FSR_TICK_HZ / 1e9) * (1.0 + opt_drift_ppm * 1e-6));
}

// ---------------------------------------------------------------------------
// pty as the CDC port

#define TX_SIZE 2048u // CFG_TUD_CDC_TX_BUFSIZE
#define RX_SIZE 256u  // CFG_TUD_CDC_RX_BUFSIZE

static int master_fd = -1;
static char slave_name[128];
static uint8_t tx_buf[TX_SIZE];
static uint32_t tx_head, tx_len;
static uint8_t rx_buf[RX_SIZE];
static uint32_t rx_head, rx_len;
static bool dtr;
static speed_t last_speed;

static void open_pty(void) {
    master_fd = posix_openpt(O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC);
    if (master_fd < 0 || grantpt(master_fd) || unlockpt(master_fd) || ptsname_r(master_fd, slave_name, sizeof(slave_name))) {
        perror("pty");
        exit(1);
    }
    // raw, like a CDC ACM device that a program configures itself
    int s = open(slave_name, O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (s >= 0) {
        struct termios t;
        if (tcgetattr(s, &t) == 0) {
            cfmakeraw(&t);
            cfsetispeed(&t, B9600);
            cfsetospeed(&t, B9600);
            tcsetattr(s, TCSANOW, &t);
        }
        close(s);
    }
    struct termios t;
    last_speed = tcgetattr(master_fd, &t) == 0 ? cfgetospeed(&t) : B9600;
    if (opt_link) {
        char tmp[4096];
        snprintf(tmp, sizeof(tmp), "%s.tmp%d", opt_link, (int) getpid());
        unlink(tmp);
        if (symlink(slave_name, tmp) == 0) rename(tmp, opt_link);
    }
    printf("PTY %s\n", slave_name);
    fflush(stdout);
}

bool fsr_plat_usb_mounted(void) {
    return master_fd >= 0;
}

bool fsr_plat_cdc_connected(void) {
    return master_fd >= 0 && dtr;
}

uint32_t fsr_plat_cdc_available(void) {
    return rx_len;
}

uint32_t fsr_plat_cdc_read(void *buf, uint32_t n) {
    uint8_t *p = buf;
    uint32_t k = 0;
    while (k < n && rx_len) {
        p[k++] = rx_buf[rx_head];
        rx_head = (rx_head + 1u) % RX_SIZE;
        rx_len--;
    }
    return k;
}

uint32_t fsr_plat_cdc_write_available(void) {
    return TX_SIZE - tx_len;
}

uint32_t fsr_plat_cdc_write(const void *buf, uint32_t n) {
    const uint8_t *p = buf;
    uint32_t k = 0;
    while (k < n && tx_len < TX_SIZE) {
        tx_buf[(tx_head + tx_len) % TX_SIZE] = p[k++];
        tx_len++;
    }
    return k;
}

void fsr_plat_cdc_write_flush(void) {
}

void fsr_plat_cdc_write_clear(void) {
    tx_head = tx_len = 0;
}

uint32_t fsr_plat_usb_asserts(void) {
    return 0;
}

static void pty_service(void) {
    if (master_fd < 0) return;
    struct pollfd pfd = {master_fd, POLLIN | POLLOUT, 0};
    poll(&pfd, 1, 0);
    bool open_now = !(pfd.revents & POLLHUP);
    if (open_now != dtr) {
        dtr = open_now;
        fsr_proto_line_state(dtr, false);
    }
    struct termios t;
    if (tcgetattr(master_fd, &t) == 0) {
        speed_t sp = cfgetospeed(&t);
        if (sp != last_speed) {
            last_speed = sp;
            if (sp == B1200) fsr_proto_line_coding(1200);
        }
    }
    if (!dtr) {
        tx_head = tx_len = 0; // nobody listening: the USB IN endpoint would not be polled either
        return;
    }
    // RX: as much as fits
    while (rx_len < RX_SIZE) {
        uint8_t tmp[RX_SIZE];
        ssize_t r = read(master_fd, tmp, RX_SIZE - rx_len);
        if (r <= 0) break;
        for (ssize_t i = 0; i < r; i++) {
            rx_buf[(rx_head + rx_len) % RX_SIZE] = tmp[i];
            rx_len++;
        }
    }
    // TX: in USB-packet sized pieces while the pty takes them
    while (tx_len) {
        uint32_t n = tx_len < 64u ? tx_len : 64u;
        if (tx_head + n > TX_SIZE) n = TX_SIZE - tx_head;
        ssize_t w = write(master_fd, tx_buf + tx_head, n);
        if (w <= 0) break;
        tx_head = (tx_head + (uint32_t) w) % TX_SIZE;
        tx_len -= (uint32_t) w;
    }
}

// ---------------------------------------------------------------------------
// fake ADC + simulated DMA interrupt

static const fsr_hw_t hw = {
    .tick_hz = FSR_TICK_HZ,
    .conv_ticks = FSR_ADC_CONV_TICKS,
    .max_adc_rate = FSR_ADC_MAX_RATE,
    .block_samples = FSR_DMA_BLOCK_SAMPLES,
    .max_group = FSR_ADC_MAX_GROUP,
    .psc_max = 65536u,
    .arr_max = 65536u,
};

static bool smp_running;
static fsr_plan_t smp_plan;
static uint64_t smp_next_end; // tick at which the next block's last conversion ends
static uint64_t smp_block_ticks;
static uint16_t smp_buf[FSR_DMA_BLOCK_SAMPLES];

const fsr_hw_t *fsr_plat_hw(void) {
    return &hw;
}

void fsr_plat_sampler_stop(void) {
    smp_running = false;
    fsr_sampler_end();
}

void fsr_plat_sampler_start(const fsr_plan_t *plan) {
    fsr_plat_sampler_stop();
    smp_plan = *plan;
    // as on the chip: the timer starts now, its first trigger comes one period later
    uint64_t t0 = fsr_plat_ticks() + plan->trig_ticks;
    smp_block_ticks = (uint64_t) plan->scans_per_block * plan->trig_ticks;
    smp_next_end = t0 + (uint64_t) (plan->scans_per_block - 1u) * plan->trig_ticks +
                   (uint64_t) plan->scan_len * FSR_ADC_CONV_TICKS;
    fsr_sampler_begin(plan, FSR_TICK_HZ / 1000000u, FSR_ADC_CONV_TICKS, t0);
    smp_running = true;
}

// Feed every block that is complete by now; the main loop runs between blocks, as it would
// between two interrupts on the chip.
static void sampler_service(void) {
    for (int guard = 0; smp_running && guard < 10000; guard++) {
        uint64_t now = fsr_plat_ticks();
        if (now < smp_next_end) break;
        uint32_t n = 0;
        for (uint32_t s = 0; s < smp_plan.scans_per_block; s++)
            for (unsigned c = 0; c < FSR_NUM_CH; c++)
                for (uint32_t g = 0; g < smp_plan.group; g++) smp_buf[n++] = (uint16_t) opt_adc[c];
        // an ideal interrupt: 2 us after the DMA finished
        fsr_sampler_block(smp_buf, smp_next_end + 96u, false);
        smp_next_end += smp_block_ticks;
        fsr_proto_poll();
    }
}

uint32_t fsr_plat_irq_save(void) {
    return 0;
}

void fsr_plat_irq_restore(uint32_t state) {
    (void) state;
}

// ---------------------------------------------------------------------------
// board

void fsr_plat_led(bool on) {
    (void) on;
}

const char *fsr_plat_serial(void) {
    return opt_serial;
}

uint32_t fsr_plat_flash_kb(void) {
    return 0;
}

const char *fsr_plat_reset_cause(void) {
    return opt_reset_cause;
}

uint32_t fsr_plat_boot_errors(void) {
    return 0;
}

const char *fsr_plat_last_fault(void) {
    return "";
}

void fsr_plat_watchdog_feed(void) {
}

static void sleep_ms(unsigned ms) {
    struct timespec ts = {ms / 1000u, (long) (ms % 1000u) * 1000000L};
    while (nanosleep(&ts, &ts) && errno == EINTR) {
    }
}

void fsr_plat_reboot(bool bootloader) {
    printf("EVENT %s\n", bootloader ? "boot" : "reboot");
    fflush(stdout);
    if (bootloader && opt_boot_exit) exit(42);
    // the USB device disappears ...
    if (master_fd >= 0) close(master_fd);
    master_fd = -1;
    if (opt_link) unlink(opt_link);
    sleep_ms(bootloader ? opt_boot_ms : opt_reboot_ms);
    // ... and the application starts again from scratch
    int argc = 0;
    while (saved_argv[argc]) argc++;
    char **args = calloc((size_t) argc + 3u, sizeof(char *));
    int k = 0;
    for (int i = 0; i < argc; i++) {
        if (!strcmp(saved_argv[i], "--reset-cause") && i + 1 < argc) {
            i++;
            continue;
        }
        args[k++] = saved_argv[i];
    }
    args[k++] = "--reset-cause";
    args[k++] = "software";
    args[k] = NULL;
    execv("/proc/self/exe", args);
    perror("execv");
    exit(1);
}

// ---------------------------------------------------------------------------

static void usage(void) {
    fprintf(stderr, "usage: fsr_host [--link PATH] [--serial S] [--adc A,B,C,D] [--drift-ppm X]\n"
                    "                [--boot-ms N] [--reboot-ms N] [--boot-exit] [--max-seconds N]\n");
    exit(2);
}

int main(int argc, char **argv) {
    saved_argv = argv;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        const char *v = i + 1 < argc ? argv[i + 1] : NULL;
        if (!strcmp(a, "--link") && v) opt_link = argv[++i];
        else if (!strcmp(a, "--serial") && v) snprintf(opt_serial, sizeof(opt_serial), "%s", argv[++i]);
        else if (!strcmp(a, "--adc") && v) {
            if (sscanf(argv[++i], "%u,%u,%u,%u", &opt_adc[0], &opt_adc[1], &opt_adc[2], &opt_adc[3]) != 4) usage();
            for (int c = 0; c < FSR_NUM_CH; c++)
                if (opt_adc[c] > 4095u) usage();
        } else if (!strcmp(a, "--drift-ppm") && v) opt_drift_ppm = atof(argv[++i]);
        else if (!strcmp(a, "--boot-ms") && v) opt_boot_ms = (unsigned) atoi(argv[++i]);
        else if (!strcmp(a, "--reboot-ms") && v) opt_reboot_ms = (unsigned) atoi(argv[++i]);
        else if (!strcmp(a, "--boot-exit")) opt_boot_exit = 1;
        else if (!strcmp(a, "--max-seconds") && v) opt_max_seconds = atof(argv[++i]);
        else if (!strcmp(a, "--reset-cause") && v) opt_reset_cause = argv[++i];
        else usage();
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    signal(SIGPIPE, SIG_IGN);
    clock_gettime(CLOCK_MONOTONIC, &t_start);

    open_pty();
    fsr_proto_init();
    for (;;) {
        pty_service();
        sampler_service();
        fsr_proto_poll();
        pty_service();
        if (opt_max_seconds > 0 && (double) host_ns() * 1e-9 > opt_max_seconds) break;
        // ~1 ms steps: enough for 2 kHz frames in 2 kB of buffer. (While nobody has the pty open,
        // poll() would report POLLHUP at once, so just sleep.)
        if (dtr && rx_len < RX_SIZE) {
            struct pollfd pfd = {master_fd, POLLIN, 0};
            poll(&pfd, 1, 1);
        } else {
            sleep_ms(1);
        }
    }
    if (opt_link) unlink(opt_link);
    return 0;
}
