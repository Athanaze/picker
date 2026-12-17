/**
 * @file protocol.c
 * @brief Freestanding framing, CRC-16/CCITT-FALSE, JSON POST/STATUS formatter,
 *        and interactive USB CDC CLI aligned with hardware/host/fsr_hand.
 */
#include "protocol.h"
#include "board_pins.h"
#include "clocks.h"
#include "usb_cdc.h"

/* ---- Tiny freestanding string & number buffer builder ---- */
typedef struct {
    char    *buf;
    uint16_t cap;
    uint16_t len;
} strbuf_t;

static void sb_init(strbuf_t *sb, char *buf, uint16_t cap) {
    sb->buf = buf;
    sb->cap = cap;
    sb->len = 0U;
    if (cap > 0U) buf[0] = '\0';
}

static void sb_putc(strbuf_t *sb, char c) {
    if ((sb->len + 1U) < sb->cap) {
        sb->buf[sb->len++] = c;
        sb->buf[sb->len] = '\0';
    }
}

static void sb_puts(strbuf_t *sb, const char *s) {
    while (*s != '\0') {
        sb_putc(sb, *s++);
    }
}

static void sb_put_u32(strbuf_t *sb, uint32_t v) {
    char tmp[12];
    uint8_t n = 0U;
    if (v == 0UL) {
        sb_putc(sb, '0');
        return;
    }
    while (v > 0UL && n < sizeof(tmp)) {
        tmp[n++] = (char)('0' + (v % 10UL));
        v /= 10UL;
    }
    while (n > 0U) {
        sb_putc(sb, tmp[--n]);
    }
}

static void sb_put_i32(strbuf_t *sb, int32_t v) {
    if (v < 0) {
        sb_putc(sb, '-');
        /* Handle INT32_MIN safely */
        uint32_t uv = (uint32_t)(-(v + 1)) + 1UL;
        sb_put_u32(sb, uv);
    } else {
        sb_put_u32(sb, (uint32_t)v);
    }
}

static void sb_put_hex8(strbuf_t *sb, uint8_t v) {
    static const char hex[] = "0123456789abcdef";
    sb_puts(sb, "0x");
    sb_putc(sb, hex[(v >> 4) & 0x0FU]);
    sb_putc(sb, hex[v & 0x0FU]);
}

static void sb_put_bool(strbuf_t *sb, bool b) {
    sb_puts(sb, b ? "true" : "false");
}

static inline void put_le16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)(v >> 8);
}

static inline void put_le32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)((v >> 8) & 0xFFU);
    p[2] = (uint8_t)((v >> 16) & 0xFFU);
    p[3] = (uint8_t)((v >> 24) & 0xFFU);
}

/* ---- String & token helpers (no libc) ---- */
static char ascii_upper(char c) {
    return (c >= 'a' && c <= 'z') ? (char)(c - ('a' - 'A')) : c;
}

static bool streq_ci(const char *a, const char *b) {
    while (*a && *b) {
        if (ascii_upper(*a++) != ascii_upper(*b++)) return false;
    }
    return (*a == '\0' && *b == '\0');
}

static const char *skip_ws(const char *s) {
    while (*s == ' ' || *s == '\t' || *s == '\r' || *s == '\n') s++;
    return s;
}

static const char *next_tok(const char *s, char *tok, uint16_t cap) {
    s = skip_ws(s);
    uint16_t n = 0U;
    while (*s != '\0' && *s != ' ' && *s != '\t' && *s != '\r' && *s != '\n') {
        if ((n + 1U) < cap) {
            tok[n++] = *s;
        }
        s++;
    }
    tok[n] = '\0';
    return s;
}

static bool parse_i32(const char *s, int32_t *out) {
    if (!s || *s == '\0') return false;
    bool neg = false;
    if (*s == '-') { neg = true; s++; }
    else if (*s == '+') { s++; }
    if (*s < '0' || *s > '9') return false;
    uint32_t acc = 0UL;
    while (*s >= '0' && *s <= '9') {
        acc = acc * 10UL + (uint32_t)(*s - '0');
        s++;
    }
    if (*s != '\0') return false;
    *out = neg ? -(int32_t)acc : (int32_t)acc;
    return true;
}

/* ---- Public Protocol Functions ---- */
void protocol_init(protocol_ctx_t *ctx) {
    ctx->streaming = false;
    ctx->mode = STREAM_MODE_CSV;
    ctx->restart_flag = true;
    ctx->dfu_requested = false;
    ctx->tx_frames = 0UL;
}

/* Exact CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF), matches Python binascii.crc_hqx */
uint16_t protocol_crc16(const uint8_t *data, uint16_t len) {
    uint16_t crc = 0xFFFFU;
    for (uint16_t i = 0U; i < len; ++i) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (uint8_t b = 0U; b < 8U; ++b) {
            if ((crc & 0x8000U) != 0U) {
                crc = (uint16_t)((crc << 1) ^ 0x1021U);
            } else {
                crc = (uint16_t)(crc << 1);
            }
        }
    }
    return crc;
}

uint16_t protocol_build_flags(const protocol_ctx_t *ctx,
                              const fsr_frame_t *fsr,
                              const imu_state_t *imu,
                              const mic_stats_t *mic) {
    uint16_t f = 0U;
    if (ctx->restart_flag)     f |= PROTO_FLAG_RESTART;
    if (imu->crash_latched)    f |= PROTO_FLAG_CRASH_LATCHED | PROTO_FLAG_ERROR_LATCHED;
    if (fsr->short_mask != 0U) f |= PROTO_FLAG_FSR_SHORT | PROTO_FLAG_ERROR_LATCHED;
    if (fsr->open_mask  != 0U) f |= PROTO_FLAG_FSR_OPEN;
    if (imu->accel_saturated)  f |= PROTO_FLAG_IMU_SAT;
    if (mic->clipped)          f |= PROTO_FLAG_MIC_CLIP;
    return f;
}

uint16_t protocol_encode_sample_csv(uint8_t *out, uint16_t cap, const fsr_frame_t *fsr) {
    strbuf_t sb;
    sb_init(&sb, (char *)out, cap);
    sb_put_u32(&sb, fsr->seq);
    sb_putc(&sb, ',');
    sb_put_u32(&sb, fsr->timestamp_us);
    for (uint8_t i = 0U; i < FSR_NUM_FINGERS; ++i) {
        sb_putc(&sb, ',');
        sb_put_u32(&sb, fsr->scaled16[i]);
    }
    sb_putc(&sb, '\n');
    return sb.len;
}

uint16_t protocol_encode_sample_bin(uint8_t *out, uint16_t cap,
                                    const fsr_frame_t *fsr, uint16_t flags) {
    if (cap < PROTO_SAMPLE_FRAME_LEN) return 0U;
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_SAMPLE;
    out[3] = PROTO_SAMPLE_PAYLOAD_LEN;
    put_le32(&out[4],  fsr->seq);
    put_le32(&out[8],  fsr->timestamp_us);
    put_le16(&out[12], fsr->scaled16[0]);
    put_le16(&out[14], fsr->scaled16[1]);
    put_le16(&out[16], fsr->scaled16[2]);
    put_le16(&out[18], fsr->scaled16[3]);
    put_le16(&out[20], flags);
    uint16_t crc = protocol_crc16(&out[2], (uint16_t)(2U + PROTO_SAMPLE_PAYLOAD_LEN));
    put_le16(&out[22], crc);
    return PROTO_SAMPLE_FRAME_LEN;
}

uint16_t protocol_encode_text_bin(uint8_t *out, uint16_t cap, const char *text) {
    uint16_t tlen = 0U;
    while (text[tlen] != '\0' && text[tlen] != '\n' && text[tlen] != '\r' && tlen < 250U) {
        tlen++;
    }
    if ((uint16_t)(tlen + 6U) > cap) return 0U;
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_TEXT;
    out[3] = (uint8_t)tlen;
    for (uint16_t i = 0U; i < tlen; ++i) {
        out[4U + i] = (uint8_t)text[i];
    }
    uint16_t crc = protocol_crc16(&out[2], (uint16_t)(2U + tlen));
    put_le16(&out[4U + tlen], crc);
    return (uint16_t)(6U + tlen);
}

uint16_t protocol_encode_ext4_bin(uint8_t *out, uint16_t cap,
                                  const fsr_frame_t *fsr,
                                  const imu_state_t *imu,
                                  const mic_stats_t *mic,
                                  uint16_t flags) {
    if (cap < PROTO_EXT4_FRAME_LEN) return 0U;
    out[0] = PROTO_SYNC0;
    out[1] = PROTO_SYNC1;
    out[2] = PROTO_FRAME_EXT4;
    out[3] = PROTO_EXT4_PAYLOAD_LEN;
    put_le32(&out[4],  fsr->seq);
    put_le32(&out[8],  fsr->timestamp_us);
    put_le16(&out[12], fsr->scaled16[0]);
    put_le16(&out[14], fsr->scaled16[1]);
    put_le16(&out[16], fsr->scaled16[2]);
    put_le16(&out[18], fsr->scaled16[3]);
    put_le16(&out[20], (uint16_t)imu->accel_raw[0]);
    put_le16(&out[22], (uint16_t)imu->accel_raw[1]);
    put_le16(&out[24], (uint16_t)imu->accel_raw[2]);
    put_le16(&out[26], (uint16_t)imu->gyro_raw[0]);
    put_le16(&out[28], (uint16_t)imu->gyro_raw[1]);
    put_le16(&out[30], (uint16_t)imu->gyro_raw[2]);
    put_le16(&out[32], mic->rms_lsb);
    put_le16(&out[34], mic->band_rms_lsb);
    put_le16(&out[36], fsr->vbus_mv);
    put_le16(&out[38], flags);
    uint16_t crc = protocol_crc16(&out[2], (uint16_t)(2U + PROTO_EXT4_PAYLOAD_LEN));
    put_le16(&out[40], crc);
    return PROTO_EXT4_FRAME_LEN;
}

uint16_t protocol_format_banner(char *out, uint16_t cap) {
    char uid[25];
    system_get_uid_hex(uid);
    strbuf_t sb;
    sb_init(&sb, out, cap);
    sb_puts(&sb, "# FSR Hand Sensor fw " FW_VERSION_STR " board " FW_BOARD_NAME " serial ");
    sb_puts(&sb, uid);
    sb_putc(&sb, '\n');
    return sb.len;
}

uint16_t protocol_format_status_json(char *out, uint16_t cap,
                                     const char *cmd_name,
                                     const post_report_t *rep) {
    strbuf_t sb;
    sb_init(&sb, out, cap);
    bool imu_ok = ((rep->fail_mask & POST_FAIL_IMU) == 0U);
    bool mic_ok = ((rep->fail_mask & POST_FAIL_MIC) == 0U);

    sb_puts(&sb, "{\"cmd\":\"");
    sb_puts(&sb, cmd_name);
    sb_puts(&sb, "\",\"pass\":");
    sb_put_bool(&sb, rep->pass);
    sb_puts(&sb, ",\"vdda_mv\":");
    sb_put_u32(&sb, rep->fsr.vdda_mv);
    sb_puts(&sb, ",\"vbus_mv\":");
    sb_put_u32(&sb, rep->fsr.vbus_mv);
    sb_puts(&sb, ",\"temp_c_x10\":");
    sb_put_i32(&sb, rep->fsr.temp_c_x10);
    sb_puts(&sb, ",\"imu_ok\":");
    sb_put_bool(&sb, imu_ok);
    sb_puts(&sb, ",\"imu_who_am_i\":");
    sb_put_u32(&sb, rep->imu.who_am_i);
    sb_puts(&sb, ",\"imu_who_am_i_hex\":\"");
    sb_put_hex8(&sb, rep->imu.who_am_i);
    sb_puts(&sb, "\",\"imu_accel_mg\":[");
    sb_put_i32(&sb, rep->imu.accel_mg[0]); sb_putc(&sb, ',');
    sb_put_i32(&sb, rep->imu.accel_mg[1]); sb_putc(&sb, ',');
    sb_put_i32(&sb, rep->imu.accel_mg[2]);
    sb_puts(&sb, "],\"imu_accel_norm_mg\":");
    sb_put_u32(&sb, rep->imu.accel_norm_mg);
    sb_puts(&sb, ",\"imu_gyro_bias_mdps\":[");
    sb_put_i32(&sb, rep->imu.gyro_bias_mdps[0]); sb_putc(&sb, ',');
    sb_put_i32(&sb, rep->imu.gyro_bias_mdps[1]); sb_putc(&sb, ',');
    sb_put_i32(&sb, rep->imu.gyro_bias_mdps[2]);
    sb_puts(&sb, "],\"imu_crash_latched\":");
    sb_put_bool(&sb, rep->imu.crash_latched);
    sb_puts(&sb, ",\"mic_ok\":");
    sb_put_bool(&sb, mic_ok);
    sb_puts(&sb, ",\"mic_gain_x\":");
    sb_put_i32(&sb, rep->mic.gain_x);
    sb_puts(&sb, ",\"mic_rms_lsb\":");
    sb_put_u32(&sb, rep->mic.rms_lsb);
    sb_puts(&sb, ",\"mic_band_rms\":");
    sb_put_u32(&sb, rep->mic.band_rms_lsb);
    sb_puts(&sb, ",\"fsr_raw12\":[");
    sb_put_u32(&sb, rep->fsr.raw12[0]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.raw12[1]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.raw12[2]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.raw12[3]);
    sb_puts(&sb, "],\"fsr_force_mn\":[");
    sb_put_u32(&sb, rep->fsr.force_mn[0]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.force_mn[1]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.force_mn[2]); sb_putc(&sb, ',');
    sb_put_u32(&sb, rep->fsr.force_mn[3]);
    sb_puts(&sb, "],\"fsr_short_mask\":");
    sb_put_u32(&sb, rep->fsr.short_mask);
    sb_puts(&sb, ",\"fsr_open_mask\":");
    sb_put_u32(&sb, rep->fsr.open_mask);
    sb_puts(&sb, ",\"i2c_ok\":");
    sb_put_bool(&sb, rep->i2c.bus_idle_ok);
    sb_puts(&sb, ",\"i2c_addrs\":[");
    uint8_t n_i2c = (rep->i2c.count < I2C_QWIIC_MAX_FOUND) ? rep->i2c.count : I2C_QWIIC_MAX_FOUND;
    for (uint8_t i = 0U; i < n_i2c; ++i) {
        if (i > 0U) sb_putc(&sb, ',');
        sb_put_u32(&sb, rep->i2c.addrs[i]);
    }
    sb_puts(&sb, "],\"uptime_us\":");
    sb_put_u32(&sb, rep->uptime_us);
    sb_puts(&sb, "}\n");
    return sb.len;
}

uint16_t protocol_format_i2c_json(char *out, uint16_t cap, const i2c_scan_result_t *res) {
    strbuf_t sb;
    sb_init(&sb, out, cap);
    sb_puts(&sb, "{\"cmd\":\"I2C_SCAN\",\"bus_ok\":");
    sb_put_bool(&sb, res->bus_idle_ok);
    sb_puts(&sb, ",\"count\":");
    sb_put_u32(&sb, res->count);
    sb_puts(&sb, ",\"addrs\":[");
    uint8_t n = (res->count < I2C_QWIIC_MAX_FOUND) ? res->count : I2C_QWIIC_MAX_FOUND;
    for (uint8_t i = 0U; i < n; ++i) {
        if (i > 0U) sb_putc(&sb, ',');
        sb_putc(&sb, '"');
        sb_put_hex8(&sb, res->addrs[i]);
        sb_putc(&sb, '"');
    }
    sb_puts(&sb, "]}\n");
    return sb.len;
}

uint16_t protocol_handle_line(protocol_ctx_t *ctx,
                              const char *line,
                              char *reply_buf,
                              uint16_t reply_cap) {
    char cmd[24];
    const char *rest = next_tok(line, cmd, (uint16_t)sizeof(cmd));
    if (cmd[0] == '\0') {
        return 0U;
    }

    strbuf_t sb;
    sb_init(&sb, reply_buf, reply_cap);

    if (streq_ci(cmd, "POST")) {
        post_report_t rep;
        post_run_live(&rep);
        return protocol_format_status_json(reply_buf, reply_cap, "POST", &rep);
    }

    if (streq_ci(cmd, "STATUS")) {
        post_report_t rep;
        post_run_status(&rep);
        return protocol_format_status_json(reply_buf, reply_cap, "STATUS", &rep);
    }

    if (streq_ci(cmd, "I2C_SCAN")) {
        i2c_scan_result_t res;
        i2c_qwiic_scan(&res);
        post_cache_i2c(&res);
        return protocol_format_i2c_json(reply_buf, reply_cap, &res);
    }

    if (streq_ci(cmd, "INFO")) {
        char uid[25];
        system_get_uid_hex(uid);
        sb_puts(&sb, "# INFO begin\n");
        sb_puts(&sb, "# fw_version=" FW_VERSION_STR "\n");
        sb_puts(&sb, "# board=" FW_BOARD_NAME "\n");
        sb_puts(&sb, "# serial="); sb_puts(&sb, uid); sb_putc(&sb, '\n');
        sb_puts(&sb, "# clock=HSI16 PLL 170 MHz + HSI48 CRS SOF\n");
        sb_puts(&sb, "# clock_tolerance_ppm=500\n");
        sb_puts(&sb, "# rate_hz="); sb_put_u32(&sb, adc_fsr_get_rate()); sb_putc(&sb, '\n');
        sb_puts(&sb, "# os="); sb_put_u32(&sb, adc_fsr_get_oversample()); sb_putc(&sb, '\n');
        sb_puts(&sb, "# mic_gain_x="); sb_put_i32(&sb, mic_audio_get_gain()); sb_putc(&sb, '\n');
        sb_puts(&sb, "# mode=");
        sb_puts(&sb, (ctx->mode == STREAM_MODE_CSV) ? "csv\n" :
                     (ctx->mode == STREAM_MODE_BIN) ? "bin\n" : "full\n");
        sb_puts(&sb, "# INFO end\n");
        return sb.len;
    }

    if (streq_ci(cmd, "STATS")) {
        fsr_frame_t fsr;
        imu_state_t imu;
        adc_fsr_peek_latest(&fsr);
        imu_get_state(&imu);
        sb_puts(&sb, "# STATS seq="); sb_put_u32(&sb, fsr.seq);
        sb_puts(&sb, " tx_frames="); sb_put_u32(&sb, ctx->tx_frames);
        sb_puts(&sb, " drops="); sb_put_u32(&sb, usb_cdc_tx_dropped());
        sb_puts(&sb, " crash_cnt="); sb_put_u32(&sb, imu.crash_count);
        sb_puts(&sb, " vdda_mv="); sb_put_u32(&sb, fsr.vdda_mv);
        sb_puts(&sb, " vbus_mv="); sb_put_u32(&sb, fsr.vbus_mv);
        sb_putc(&sb, '\n');
        return sb.len;
    }

    if (streq_ci(cmd, "START")) {
        ctx->streaming = true;
        sb_puts(&sb, "# OK START\n");
        return sb.len;
    }

    if (streq_ci(cmd, "STOP")) {
        ctx->streaming = false;
        sb_puts(&sb, "# OK STOP\n");
        return sb.len;
    }

    if (streq_ci(cmd, "STREAM")) {
        char arg[16];
        (void)next_tok(rest, arg, (uint16_t)sizeof(arg));
        if (arg[0] == '\0' || streq_ci(arg, "ON")) {
            ctx->streaming = true;
        } else if (streq_ci(arg, "OFF")) {
            ctx->streaming = false;
        } else if (streq_ci(arg, "CSV")) {
            ctx->mode = STREAM_MODE_CSV;
            ctx->streaming = true;
        } else if (streq_ci(arg, "BIN")) {
            ctx->mode = STREAM_MODE_BIN;
            ctx->streaming = true;
        } else if (streq_ci(arg, "FULL")) {
            ctx->mode = STREAM_MODE_FULL;
            ctx->streaming = true;
        } else {
            sb_puts(&sb, "# ERR STREAM arg (ON|OFF|CSV|BIN|FULL)\n");
            return sb.len;
        }
        sb_puts(&sb, "# OK STREAM active=");
        sb_put_u32(&sb, ctx->streaming ? 1UL : 0UL);
        sb_puts(&sb, " mode=");
        sb_puts(&sb, (ctx->mode == STREAM_MODE_CSV) ? "CSV\n" :
                     (ctx->mode == STREAM_MODE_BIN) ? "BIN\n" : "FULL\n");
        return sb.len;
    }

    if (streq_ci(cmd, "MODE")) {
        char arg[16];
        (void)next_tok(rest, arg, (uint16_t)sizeof(arg));
        if (streq_ci(arg, "CSV")) {
            ctx->mode = STREAM_MODE_CSV;
            sb_puts(&sb, "# OK MODE CSV\n");
        } else if (streq_ci(arg, "BIN")) {
            ctx->mode = STREAM_MODE_BIN;
            sb_puts(&sb, "# OK MODE BIN\n");
        } else if (streq_ci(arg, "FULL")) {
            ctx->mode = STREAM_MODE_FULL;
            sb_puts(&sb, "# OK MODE FULL\n");
        } else {
            sb_puts(&sb, "# ERR MODE (CSV|BIN|FULL)\n");
        }
        return sb.len;
    }

    if (streq_ci(cmd, "RATE")) {
        char arg[16];
        int32_t hz = 0;
        (void)next_tok(rest, arg, (uint16_t)sizeof(arg));
        if (!parse_i32(arg, &hz) || hz < 1 || hz > (int32_t)FSR_ADC1_SCAN_HZ_MAX) {
            sb_puts(&sb, "# ERR RATE 1..1000\n");
            return sb.len;
        }
        uint32_t eff = adc_fsr_set_rate((uint32_t)hz);
        sb_puts(&sb, "# OK RATE rate_hz=");
        sb_put_u32(&sb, eff);
        sb_putc(&sb, '\n');
        return sb.len;
    }

    if (streq_ci(cmd, "OS")) {
        char arg[16];
        int32_t osr = 0;
        (void)next_tok(rest, arg, (uint16_t)sizeof(arg));
        if (!parse_i32(arg, &osr) || osr < 1 || osr > 256) {
            sb_puts(&sb, "# ERR OS 1..256\n");
            return sb.len;
        }
        uint16_t eff = adc_fsr_set_oversample((uint16_t)osr);
        sb_puts(&sb, "# OK OS os=");
        sb_put_u32(&sb, eff);
        sb_putc(&sb, '\n');
        return sb.len;
    }

    if (streq_ci(cmd, "GAIN")) {
        char arg[16];
        int32_t g = 0;
        (void)next_tok(rest, arg, (uint16_t)sizeof(arg));
        if (!parse_i32(arg, &g) || !mic_audio_set_gain((int8_t)g)) {
            sb_puts(&sb, "# ERR GAIN (15|31|63)\n");
            return sb.len;
        }
        sb_puts(&sb, "# OK GAIN gain_x=");
        sb_put_i32(&sb, mic_audio_get_gain());
        sb_putc(&sb, '\n');
        return sb.len;
    }

    if (streq_ci(cmd, "CLEAR")) {
        imu_clear_crash_latch();
        ctx->restart_flag = false;
        sb_puts(&sb, "# OK CLEAR\n");
        return sb.len;
    }

    if (streq_ci(cmd, "CAL")) {
        char sub[16];
        const char *p = next_tok(rest, sub, (uint16_t)sizeof(sub));
        if (sub[0] == '\0' || streq_ci(sub, "SHOW")) {
            fsr_lut_point_t pt;
            sb_puts(&sb, "# OK CAL f0=");
            for (uint8_t i = 0U; i < FSR_LUT_POINTS; ++i) {
                adc_fsr_lut_get_point(0U, i, &pt);
                if (i > 0U) sb_putc(&sb, ',');
                sb_put_u32(&sb, pt.raw12);
                sb_putc(&sb, ':');
                sb_put_u32(&sb, pt.force_mn);
            }
            sb_putc(&sb, '\n');
            return sb.len;
        }
        if (streq_ci(sub, "RESET")) {
            adc_fsr_lut_reset_defaults();
            sb_puts(&sb, "# OK CAL RESET\n");
            return sb.len;
        }
        if (streq_ci(sub, "IMU")) {
            bool ok = imu_lsm6dsv_calibrate_stationary_1s();
            sb_puts(&sb, ok ? "# OK CAL IMU valid=1\n" : "# ERR CAL IMU motion_or_missing\n");
            return sb.len;
        }
        if (streq_ci(sub, "SET")) {
            char a0[12], a1[12], a2[12], a3[12];
            int32_t ch = 0, idx = 0, raw12 = 0, fmn = 0;
            p = next_tok(p, a0, (uint16_t)sizeof(a0));
            p = next_tok(p, a1, (uint16_t)sizeof(a1));
            p = next_tok(p, a2, (uint16_t)sizeof(a2));
            (void)next_tok(p, a3, (uint16_t)sizeof(a3));
            if (parse_i32(a0, &ch) && parse_i32(a1, &idx) &&
                parse_i32(a2, &raw12) && parse_i32(a3, &fmn) &&
                ch >= 0 && idx >= 0 && raw12 >= 0 && fmn >= 0 && fmn <= 65535 &&
                adc_fsr_lut_set_point((uint8_t)ch, (uint8_t)idx, (uint16_t)raw12, (uint16_t)fmn)) {
                sb_puts(&sb, "# OK CAL SET ch="); sb_put_i32(&sb, ch);
                sb_puts(&sb, " idx="); sb_put_i32(&sb, idx);
                sb_putc(&sb, '\n');
            } else {
                sb_puts(&sb, "# ERR CAL SET <ch0..3> <idx0..7> <raw12> <force_mn>\n");
            }
            return sb.len;
        }
        sb_puts(&sb, "# ERR CAL (SHOW|RESET|SET|IMU)\n");
        return sb.len;
    }

    if (streq_ci(cmd, "DFU") || streq_ci(cmd, "BOOT")) {
        ctx->dfu_requested = true;
        sb_puts(&sb, "# OK DFU rebooting to STM32 ROM USB-DFU (0483:df11)\n");
        return sb.len;
    }

    if (streq_ci(cmd, "HELP")) {
        sb_puts(&sb, "# OK HELP cmds: POST STATUS STREAM MODE RATE OS GAIN CAL I2C_SCAN INFO STATS CLEAR DFU\n");
        return sb.len;
    }

    sb_puts(&sb, "# ERR unknown command\n");
    return sb.len;
}
