/**
 * @file main.c
 * @brief Picker Rev-B (fsr_usb_stm32g431, STM32G431CBT6) 4-Tier Bring-Up &
 *        Production Firmware Entry Point.
 */
#include <stdint.h>
#include <stdbool.h>
#include "stm32g431_regs.h"
#include "board_pins.h"
#include "clocks.h"
#include "adc_fsr.h"
#include "imu_lsm6dsv.h"
#include "mic_audio.h"
#include "i2c_qwiic.h"
#include "usb_cdc.h"
#include "post.h"
#include "protocol.h"

/* Command replies are rare and must not be lost behind a busy 500 Hz telemetry stream:
 * wait (bounded, 20 ms) for TX ring space, then enqueue the whole chunk atomically. */
#define REPLY_TX_WAIT_US    20000UL
#define REPLY_TEXT_CHUNK    250U

static void write_reply_bytes(const uint8_t *data, uint16_t len) {
    uint32_t t0 = time_us();
    while (usb_cdc_is_configured() && usb_cdc_tx_free() < len
           && (uint32_t)(time_us() - t0) < REPLY_TX_WAIT_US) {
    }
    (void)usb_cdc_write(data, len);
}

static void send_reply_text(const protocol_ctx_t *ctx, const char *text, uint16_t len) {
    if (len == 0U) return;
    if (ctx->mode == STREAM_MODE_BIN || ctx->mode == STREAM_MODE_FULL) {
        /* Split replies into binary text frames, one per line. Lines longer than one frame
         * (POST/STATUS JSON is ~560 B) are emitted as consecutive continuation frames, which
         * the host reassembles, instead of being truncated. */
        uint16_t pos = 0U;
        while (pos < len) {
            uint16_t end = pos;
            while (end < len && text[end] != '\n') end++;
            uint16_t cpos = pos;
            while (cpos < end) {
                char line[REPLY_TEXT_CHUNK + 1U];
                uint16_t ln = (uint16_t)(end - cpos);
                if (ln > REPLY_TEXT_CHUNK) ln = REPLY_TEXT_CHUNK;
                for (uint16_t i = 0U; i < ln; ++i) line[i] = text[cpos + i];
                line[ln] = '\0';
                uint8_t frame[REPLY_TEXT_CHUNK + 8U];
                uint16_t flen = protocol_encode_text_bin(frame, (uint16_t)sizeof(frame), line);
                if (flen > 0U) {
                    write_reply_bytes(frame, flen);
                }
                cpos = (uint16_t)(cpos + ln);
            }
            pos = (uint16_t)(end + 1U);
        }
    } else {
        uint16_t pos = 0U;
        while (pos < len) {
            uint16_t ln = (uint16_t)(len - pos);
            if (ln > 256U) ln = 256U;
            write_reply_bytes((const uint8_t *)text + pos, ln);
            pos = (uint16_t)(pos + ln);
        }
    }
}

int main(void) {
    /* 1. Clocks: HSI16 -> PLL 170 MHz (Range 1 Boost, 4WS), HSI48 + CRS, TIM2 1 MHz */
    clocks_init();

    /* 2. Tier 1 & Tier 4: 4x FSR400B + VBUS/2 + VREFINT + V_TS (ADC1 @ 500 Hz, 4x OSR) */
    adc_fsr_init(500UL, FSR_ADC1_HW_OSR);

    /* 3. Tier 3: ZTS6216 Mic -> OPAMP3 (-15x crash mode) -> ADC2 256 kSPS -> 129-tap FIR */
    mic_audio_init(-15);

    /* 4. J6 Qwiic I2C1 expansion (PA15/PB7 AF4 @ 100 kHz) */
    i2c_qwiic_init();

    /* 5. Tier 2: LSM6DSVETR SPI1 @ 10.625 MHz MEDIUM slew + INT1 <1ms 4g crash latch */
    if (imu_lsm6dsv_init()) {
        (void)imu_lsm6dsv_calibrate_stationary_1s();
    }

    /* 6. Tier 4: USB 2.0 FS CDC-ACM device (crystal-less HSI48 + CRS) */
    usb_cdc_init();

    /* 7. Automatic Day-1 Power-On Self-Test (POST) & LED blink pattern */
    delay_ms(20UL); /* Let first ADC1 & ADC2 DMA frames settle */
    post_report_t boot_post;
    post_run_live(&boot_post);
    post_blink_boot_pattern(&boot_post);

    protocol_ctx_t proto;
    protocol_init(&proto);

    char cmd_line[128];
    uint16_t cmd_len = 0U;
    char reply_buf[640];
    uint8_t tx_pkt[96];

    uint32_t last_led_us = time_us();
    uint32_t last_imu_us = time_us();

    while (1) {
        uint32_t now_us = time_us();

        /* Emit fsr_hand banner whenever host opens CDC port (DTR rising) */
        if (usb_cdc_consume_dtr_rising()) {
            uint16_t blen = protocol_format_banner(reply_buf, (uint16_t)sizeof(reply_buf));
            send_reply_text(&proto, reply_buf, blen);
        }

        /* Poll USB CDC RX bytes into line buffer */
        uint8_t rx_chunk[32];
        uint16_t rlen = usb_cdc_read(rx_chunk, (uint16_t)sizeof(rx_chunk));
        for (uint16_t i = 0U; i < rlen; ++i) {
            char c = (char)rx_chunk[i];
            if (c == '\r' || c == '\n') {
                if (cmd_len > 0U) {
                    cmd_line[cmd_len] = '\0';
                    uint16_t out_len = protocol_handle_line(&proto, cmd_line,
                                                            reply_buf, (uint16_t)sizeof(reply_buf));
                    if (out_len > 0U) {
                        send_reply_text(&proto, reply_buf, out_len);
                    }
                    cmd_len = 0U;
                }
            } else if ((cmd_len + 1U) < (uint16_t)sizeof(cmd_line)) {
                cmd_line[cmd_len++] = c;
            }
        }

        /* Refresh IMU sample at ~1 kHz in main loop (EXTI0 handles <1 ms crash hardware ISR) */
        if ((uint32_t)(now_us - last_imu_us) >= 1000UL) {
            last_imu_us = now_us;
            (void)imu_lsm6dsv_read_sample();
        }

        /* Emit telemetry frames on each ADC1 DMA completion when streaming */
        fsr_frame_t fsr;
        if (adc_fsr_get_latest(&fsr)) {
            if (fsr.short_mask != 0U) {
                led_fault_set(true);
            }
            if (proto.streaming && usb_cdc_is_configured()) {
                imu_state_t imu;
                mic_stats_t mic;
                imu_get_state(&imu);
                mic_audio_get_stats(&mic);
                uint16_t flags = protocol_build_flags(&proto, &fsr, &imu, &mic);
                uint16_t flen = 0U;

                if (proto.mode == STREAM_MODE_CSV) {
                    flen = protocol_encode_sample_csv(tx_pkt, (uint16_t)sizeof(tx_pkt), &fsr);
                } else if (proto.mode == STREAM_MODE_BIN) {
                    flen = protocol_encode_sample_bin(tx_pkt, (uint16_t)sizeof(tx_pkt), &fsr, flags);
                } else {
                    flen = protocol_encode_ext4_bin(tx_pkt, (uint16_t)sizeof(tx_pkt),
                                                    &fsr, &imu, &mic, flags);
                }
                if (flen > 0U && usb_cdc_write(tx_pkt, flen) == flen) {
                    proto.tx_frames++;
                    proto.restart_flag = false;
                }
            }
        }

        /* Status LED heartbeat: 1 Hz slow pulse when idle, 5 Hz active flicker when streaming */
        uint32_t blink_period_us = proto.streaming ? 100000UL : 500000UL;
        if ((uint32_t)(now_us - last_led_us) >= blink_period_us) {
            last_led_us = now_us;
            if (boot_post.pass) {
                led_stat_toggle();
            } else if (!imu_is_crash_latched()) {
                led_fault_toggle();
            }
        }

        /* Clean deferred jump to ST ROM USB-DFU (0483:df11) */
        if (proto.dfu_requested || usb_cdc_dfu_baud_requested()) {
            uint32_t t0 = time_us();
            while (!usb_cdc_tx_idle() && (uint32_t)(time_us() - t0) < 50000UL) {}
            delay_ms(20UL);
            usb_cdc_disconnect();
            delay_ms(20UL);
            system_reboot_dfu();
        }
    }
}
