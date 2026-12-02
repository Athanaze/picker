/**
 * @file protocol.h
 * @brief USB CDC-ACM wire framing (fsr_hand CSV + binary 0xA5 0x5A CRC-16/CCITT-FALSE
 *        + extended 0x03 4-tier telemetry) and interactive Day-1 ASCII/JSON CLI.
 */
#ifndef PICKER_PROTOCOL_H
#define PICKER_PROTOCOL_H

#include <stdint.h>
#include <stdbool.h>
#include "adc_fsr.h"
#include "imu_lsm6dsv.h"
#include "mic_audio.h"
#include "i2c_qwiic.h"
#include "post.h"

#define FW_VERSION_STR          "2.0.0"
#define FW_BOARD_NAME           "STM32G431-RevB"

/* Exact fsr_hand/protocol.py binary frame sync & types */
#define PROTO_SYNC0             0xA5U
#define PROTO_SYNC1             0x5AU
#define PROTO_FRAME_SAMPLE      0x01U   /* 18 B payload: seq, t_us, f1..f4, flags */
#define PROTO_FRAME_TEXT        0x02U   /* ASCII text reply line (without '\n') */
#define PROTO_FRAME_EXT4        0x03U   /* 36 B payload: 4-tier FSR + IMU + Mic + Rails */

#define PROTO_SAMPLE_PAYLOAD_LEN 18U
#define PROTO_SAMPLE_FRAME_LEN   24U    /* 2 sync + 2 hdr + 18 payload + 2 CRC */
#define PROTO_EXT4_PAYLOAD_LEN   36U
#define PROTO_EXT4_FRAME_LEN     42U

/* Flags aligned with fsr_hand/protocol.py + Rev-B crash/fault extensions */
#define PROTO_FLAG_ERROR_LATCHED 0x0001U
#define PROTO_FLAG_ADC_ERR       0x0002U
#define PROTO_FLAG_RESTART       0x0004U
#define PROTO_FLAG_CRASH_LATCHED 0x0008U
#define PROTO_FLAG_FSR_SHORT     0x0010U
#define PROTO_FLAG_FSR_OPEN      0x0020U
#define PROTO_FLAG_IMU_SAT       0x0040U
#define PROTO_FLAG_MIC_CLIP      0x0080U

typedef enum {
    STREAM_MODE_CSV  = 0,
    STREAM_MODE_BIN  = 1,
    STREAM_MODE_FULL = 2        /* Extended 0x03 4-tier binary frame */
} stream_mode_t;

typedef struct {
    bool          streaming;
    stream_mode_t mode;
    bool          restart_flag;
    bool          dfu_requested;
    uint32_t      tx_frames;
} protocol_ctx_t;

void protocol_init(protocol_ctx_t *ctx);

/* CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflect, no xorout) */
uint16_t protocol_crc16(const uint8_t *data, uint16_t len);

/* Encoders return byte length written to out[] */
uint16_t protocol_encode_sample_csv(uint8_t *out, uint16_t cap, const fsr_frame_t *fsr);
uint16_t protocol_encode_sample_bin(uint8_t *out, uint16_t cap,
                                    const fsr_frame_t *fsr, uint16_t flags);
uint16_t protocol_encode_text_bin(uint8_t *out, uint16_t cap, const char *text);
uint16_t protocol_encode_ext4_bin(uint8_t *out, uint16_t cap,
                                  const fsr_frame_t *fsr,
                                  const imu_state_t *imu,
                                  const mic_stats_t *mic,
                                  uint16_t flags);

/* Banner & JSON formatters (zero stdio/snprintf dependency) */
uint16_t protocol_format_banner(char *out, uint16_t cap);
uint16_t protocol_format_status_json(char *out, uint16_t cap,
                                     const char *cmd_name,
                                     const post_report_t *rep);
uint16_t protocol_format_i2c_json(char *out, uint16_t cap, const i2c_scan_result_t *res);

/* Compute current sample flags word from 4-tier states */
uint16_t protocol_build_flags(const protocol_ctx_t *ctx,
                              const fsr_frame_t *fsr,
                              const imu_state_t *imu,
                              const mic_stats_t *mic);

/* Parse & execute one ASCII CLI command line; writes reply into reply_buf and returns byte len */
uint16_t protocol_handle_line(protocol_ctx_t *ctx,
                              const char *line,
                              char *reply_buf,
                              uint16_t reply_cap);

#endif /* PICKER_PROTOCOL_H */
