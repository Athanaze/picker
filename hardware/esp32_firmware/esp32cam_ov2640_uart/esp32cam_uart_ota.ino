// AI-Thinker ESP32-CAM (OV2640) Zero-Touch UART Camera + Serial-OTA + WDT Rollback Firmware
// Target board: esp32:esp32:esp32cam (4MB Flash DIO 80MHz, 4MB PSRAM, min_spiffs dual-OTA)
// UART0: GPIO1 (U0T) / GPIO3 (U0R) -> Raspberry Pi PL011 /dev/ttyAMA0 @ 921600 8N1 (default)

#include <Arduino.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

#include "esp_camera.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_task_wdt.h"
#include "esp_crc.h"
#include "esp_log.h"
#include "esp_system.h"
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"
#include "hal/rwdt_ll.h"

#ifndef FW_VERSION
#define FW_VERSION "1.0.0"
#endif

// AI-Thinker ESP32-CAM fixed pinout
#define PWDN_GPIO_NUM   32
#define RESET_GPIO_NUM  -1
#define XCLK_GPIO_NUM    0
#define SIOD_GPIO_NUM   26
#define SIOC_GPIO_NUM   27
#define Y9_GPIO_NUM     35
#define Y8_GPIO_NUM     34
#define Y7_GPIO_NUM     39
#define Y6_GPIO_NUM     36
#define Y5_GPIO_NUM     21
#define Y4_GPIO_NUM     19
#define Y3_GPIO_NUM     18
#define Y2_GPIO_NUM      5
#define VSYNC_GPIO_NUM  25
#define HREF_GPIO_NUM   23
#define PCLK_GPIO_NUM   22
#define FLASH_LED_GPIO   4
#define STATUS_LED_GPIO 33

#define DEFAULT_BAUD      921600
#define WDT_TIMEOUT_MS    5000
#define OTA_CHUNK_MAX     2048
#define XCLK_FREQ_HZ      20000000

// Framed binary response/stream header (24 bytes, little-endian)
// Python struct: "<4sBBHIIII"
enum MsgType : uint8_t {
  MSG_JPEG    = 0x01,
  MSG_RESP    = 0x02,
  MSG_BOOT    = 0x03,
  MSG_OTA_ACK = 0x04,
  MSG_OTA_ERR = 0x05,
};

struct __attribute__((packed)) FrameHeader {
  uint8_t  magic[4];   // "CAM1"
  uint8_t  type;       // MsgType
  uint8_t  flags;      // MSG_JPEG: framesize_t; MSG_RESP: 0=OK, 1=ERR
  uint16_t meta;       // MSG_JPEG: capture_ms
  uint32_t seq;        // monotonic packet counter
  uint32_t len;        // payload byte length
  uint32_t crc32;      // IEEE 802.3 CRC32 of payload
  uint32_t hdr_crc32;  // IEEE 802.3 CRC32 of header bytes [0..19]
};

struct __attribute__((packed)) OtaAckPayload {
  uint32_t next_offset;
  uint32_t running_crc32;
};

static_assert(sizeof(FrameHeader) == 24, "FrameHeader must be 24 bytes");
static_assert(sizeof(OtaAckPayload) == 8, "OtaAckPayload must be 8 bytes");

// Prevent Arduino initArduino() from confirming OTA before camera self-test passes!
extern "C" bool verifyRollbackLater() {
  return true;
}

// Runtime state
static uint32_t g_seq = 0;
static uint32_t g_frames_sent = 0;
static uint32_t g_baud = DEFAULT_BAUD;
static bool g_cam_ok = false;
static esp_err_t g_cam_err = ESP_ERR_INVALID_STATE;
static uint16_t g_sensor_pid = 0;
static framesize_t g_frame_size = FRAMESIZE_VGA;
static int g_jpeg_quality = 12;
static bool g_streaming = false;
static uint32_t g_fps_limit = 0;
static uint32_t g_last_frame_ms = 0;
static bool g_ota_validated_boot = false;

// Serial-OTA state
static bool g_ota_active = false;
static esp_ota_handle_t g_ota_handle = 0;
static const esp_partition_t *g_ota_part = nullptr;
static uint32_t g_ota_expected_len = 0;
static uint32_t g_ota_expected_crc = 0;
static uint32_t g_ota_received = 0;
static uint32_t g_ota_running_crc = 0;
static uint8_t g_ota_buf[OTA_CHUNK_MAX];

// ASCII command line buffer
static char g_cmd_buf[256];
static size_t g_cmd_pos = 0;
static bool g_cmd_overflow = false;

static void feedWdt() {
  esp_task_wdt_reset();
}

static void setupWatchdog() {
  esp_task_wdt_config_t cfg = {
    .timeout_ms = WDT_TIMEOUT_MS,
    .idle_core_mask = (1 << 0),
    .trigger_panic = true,
  };
  esp_err_t err = esp_task_wdt_reconfigure(&cfg);
  if (err == ESP_ERR_INVALID_STATE) {
    esp_task_wdt_init(&cfg);
  }
  esp_task_wdt_add(NULL);
  feedWdt();
}

static void writeAllUart(const uint8_t *data, size_t len) {
  size_t off = 0;
  while (off < len) {
    size_t chunk = len - off;
    if (chunk > 2048) chunk = 2048;
    size_t written = Serial.write(data + off, chunk);
    if (written == 0) {
      delay(1);
    }
    off += written;
    feedWdt();
  }
}

static void sendPacket(uint8_t type, uint8_t flags, uint16_t meta, const uint8_t *payload, uint32_t len) {
  FrameHeader hdr;
  hdr.magic[0] = 'C';
  hdr.magic[1] = 'A';
  hdr.magic[2] = 'M';
  hdr.magic[3] = '1';
  hdr.type = type;
  hdr.flags = flags;
  hdr.meta = meta;
  hdr.seq = ++g_seq;
  hdr.len = len;
  hdr.crc32 = (len > 0 && payload != nullptr) ? esp_crc32_le(0, payload, len) : 0;
  hdr.hdr_crc32 = esp_crc32_le(0, reinterpret_cast<const uint8_t *>(&hdr), 20);

  writeAllUart(reinterpret_cast<const uint8_t *>(&hdr), sizeof(hdr));
  if (len > 0 && payload != nullptr) {
    writeAllUart(payload, len);
  }
}

static void sendText(uint8_t type, uint8_t flags, const char *msg) {
  sendPacket(type, flags, 0, reinterpret_cast<const uint8_t *>(msg), static_cast<uint32_t>(strlen(msg)));
}

static void sendOk(const char *msg) {
  sendText(MSG_RESP, 0, msg);
}

static void sendErr(const char *msg) {
  sendText(MSG_RESP, 1, msg);
}

static void sendOtaAck(uint32_t next_offset, uint32_t running_crc) {
  OtaAckPayload p = { next_offset, running_crc };
  sendPacket(MSG_OTA_ACK, 0, 0, reinterpret_cast<const uint8_t *>(&p), sizeof(p));
}

static void sendOtaErr(const char *msg) {
  sendText(MSG_OTA_ERR, 1, msg);
}

static const char *framesizeName(framesize_t fs) {
  switch (fs) {
    case FRAMESIZE_QQVGA: return "QQVGA";
    case FRAMESIZE_QVGA:  return "QVGA";
    case FRAMESIZE_CIF:   return "CIF";
    case FRAMESIZE_HVGA:  return "HVGA";
    case FRAMESIZE_VGA:   return "VGA";
    case FRAMESIZE_SVGA:  return "SVGA";
    case FRAMESIZE_XGA:   return "XGA";
    case FRAMESIZE_SXGA:  return "SXGA";
    case FRAMESIZE_UXGA:  return "UXGA";
    default:              return "OTHER";
  }
}

static bool parseFramesize(const char *name, framesize_t *out) {
  if (strcasecmp(name, "QQVGA") == 0) { *out = FRAMESIZE_QQVGA; return true; }
  if (strcasecmp(name, "QVGA") == 0)  { *out = FRAMESIZE_QVGA;  return true; }
  if (strcasecmp(name, "CIF") == 0)   { *out = FRAMESIZE_CIF;   return true; }
  if (strcasecmp(name, "HVGA") == 0)  { *out = FRAMESIZE_HVGA;  return true; }
  if (strcasecmp(name, "VGA") == 0)   { *out = FRAMESIZE_VGA;   return true; }
  if (strcasecmp(name, "SVGA") == 0)  { *out = FRAMESIZE_SVGA;  return true; }
  if (strcasecmp(name, "XGA") == 0)   { *out = FRAMESIZE_XGA;   return true; }
  if (strcasecmp(name, "SXGA") == 0)  { *out = FRAMESIZE_SXGA;  return true; }
  if (strcasecmp(name, "UXGA") == 0)  { *out = FRAMESIZE_UXGA;  return true; }
  return false;
}

static const char *otaStateName(esp_ota_img_states_t st) {
  switch (st) {
    case ESP_OTA_IMG_NEW:            return "NEW";
    case ESP_OTA_IMG_PENDING_VERIFY: return "PENDING";
    case ESP_OTA_IMG_VALID:          return "VALID";
    case ESP_OTA_IMG_INVALID:        return "INVALID";
    case ESP_OTA_IMG_ABORTED:        return "ABORTED";
    case ESP_OTA_IMG_UNDEFINED:      return "UNDEF";
    default:                         return "UNKNOWN";
  }
}

static bool isValidJpeg(const uint8_t *buf, size_t len) {
  if (!buf || len < 128) return false;
  if (buf[0] != 0xFF || buf[1] != 0xD8) return false;
  // OV2640 DMA may append up to a few 0x00 pad bytes after EOI (0xFF 0xD9)
  size_t scan_start = (len > 32) ? (len - 32) : 2;
  for (size_t i = len - 2; i >= scan_start; --i) {
    if (buf[i] == 0xFF && buf[i + 1] == 0xD9) {
      return true;
    }
    if (i == 0) break;
  }
  return false;
}

static size_t trimJpegEoi(const uint8_t *buf, size_t len) {
  if (!buf || len < 4) return len;
  size_t scan_start = (len > 32) ? (len - 32) : 2;
  for (size_t i = len - 2; i >= scan_start; --i) {
    if (buf[i] == 0xFF && buf[i + 1] == 0xD9) {
      return i + 2;
    }
    if (i == 0) break;
  }
  return len;
}

static bool initCamera() {
  if (g_cam_ok) {
    esp_camera_deinit();
    g_cam_ok = false;
  }

  // Ensure flash LED stays OFF
  pinMode(FLASH_LED_GPIO, OUTPUT);
  digitalWrite(FLASH_LED_GPIO, LOW);

  camera_config_t config;
  memset(&config, 0, sizeof(config));
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = XCLK_FREQ_HZ;
  config.pixel_format = PIXFORMAT_JPEG;

  if (psramFound()) {
    // Allocate PSRAM buffers sized up to UXGA so SET_RES can switch dynamically up to 1600x1200
    config.frame_size = FRAMESIZE_UXGA;
    config.jpeg_quality = g_jpeg_quality;
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
    config.grab_mode = CAMERA_GRAB_LATEST;
  } else {
    config.frame_size = FRAMESIZE_SVGA;
    config.jpeg_quality = 16;
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }

  feedWdt();
  g_cam_err = esp_camera_init(&config);
  feedWdt();
  if (g_cam_err != ESP_OK) {
    g_cam_ok = false;
    return false;
  }

  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    g_sensor_pid = s->id.PID;
    s->set_framesize(s, g_frame_size);
    s->set_quality(s, g_jpeg_quality);
  }

  g_cam_ok = true;
  return true;
}

static bool testCaptureValidJpeg() {
  if (!g_cam_ok) return false;
  bool ok = false;
  // Grab up to 3 warmup frames so AE/AWB settles and we confirm real JPEG output
  for (int i = 0; i < 3; ++i) {
    feedWdt();
    camera_fb_t *fb = esp_camera_fb_get();
    feedWdt();
    if (fb) {
      bool valid = isValidJpeg(fb->buf, fb->len);
      esp_camera_fb_return(fb);
      if (valid) {
        ok = true;
      }
    }
    delay(30);
  }
  return ok;
}

static void formatStatus(char *out, size_t out_sz, const char *prefix) {
  const esp_partition_t *running = esp_ota_get_running_partition();
  const esp_partition_t *next = esp_ota_get_next_update_partition(nullptr);
  esp_ota_img_states_t st = ESP_OTA_IMG_UNDEFINED;
  if (running) {
    esp_ota_get_state_partition(running, &st);
  }
  snprintf(
      out, out_sz,
      "%s fw=%s part=%s next=%s ota_max=%lu ota_state=%s validated=%d "
      "cam=%d cam_err=0x%x pid=0x%02x psram=%lu heap=%lu res=%s qual=%d "
      "stream=%d fps=%lu baud=%lu frames=%lu rst=%d uptime_ms=%lu",
      prefix,
      FW_VERSION,
      running ? running->label : "none",
      next ? next->label : "none",
      static_cast<unsigned long>(next ? next->size : 0),
      otaStateName(st),
      g_ota_validated_boot ? 1 : 0,
      g_cam_ok ? 1 : 0,
      static_cast<unsigned int>(g_cam_err),
      static_cast<unsigned int>(g_sensor_pid),
      static_cast<unsigned long>(ESP.getPsramSize()),
      static_cast<unsigned long>(ESP.getFreeHeap()),
      framesizeName(g_frame_size),
      g_jpeg_quality,
      g_streaming ? 1 : 0,
      static_cast<unsigned long>(g_fps_limit),
      static_cast<unsigned long>(g_baud),
      static_cast<unsigned long>(g_frames_sent),
      static_cast<int>(esp_reset_reason()),
      static_cast<unsigned long>(millis()));
}

static void triggerRtcFullReset() {
  // Stop camera XCLK on IO0 cleanly before full chip + RTC reset
  if (g_cam_ok) {
    esp_camera_deinit();
    g_cam_ok = false;
  }
  // Full chip + RTC reset via RTC WDT (re-samples IO0 strapping pin!)
  REG_WRITE(RTC_CNTL_WDTWPROTECT_REG, RTC_CNTL_WDT_WKEY_VALUE);
  REG_WRITE(RTC_CNTL_WDTCONFIG1_REG, 8000);  // ~50ms at ~150kHz RTC slow clock
  REG_WRITE(RTC_CNTL_WDTCONFIG0_REG,
            RTC_CNTL_WDT_EN |
            (4U << RTC_CNTL_WDT_STG0_S) |    // WDT_STAGE_ACTION_RESET_RTC
            (7U << RTC_CNTL_WDT_CPU_RESET_LENGTH_S) |
            (7U << RTC_CNTL_WDT_SYS_RESET_LENGTH_S));
  REG_WRITE(RTC_CNTL_WDTFEED_REG, RTC_CNTL_WDT_FEED);
  for (;;) {
    delay(10);
  }
}

static bool captureAndSendFrame() {
  if (!g_cam_ok) {
    sendErr("cam_not_ready");
    return false;
  }
  feedWdt();
  uint32_t t0 = millis();
  camera_fb_t *fb = esp_camera_fb_get();
  uint32_t dt = millis() - t0;
  feedWdt();

  if (!fb) {
    sendErr("fb_get_failed");
    return false;
  }

  bool valid = isValidJpeg(fb->buf, fb->len);
  if (!valid) {
    esp_camera_fb_return(fb);
    sendErr("invalid_jpeg");
    return false;
  }

  size_t trimmed_len = trimJpegEoi(fb->buf, fb->len);
  uint16_t meta_ms = (dt > 65535) ? 65535 : static_cast<uint16_t>(dt);
  sendPacket(MSG_JPEG, static_cast<uint8_t>(g_frame_size), meta_ms, fb->buf, static_cast<uint32_t>(trimmed_len));
  esp_camera_fb_return(fb);
  g_frames_sent++;
  return true;
}

static void abortOtaIfActive() {
  if (g_ota_active) {
    esp_ota_abort(g_ota_handle);
    g_ota_active = false;
    g_ota_handle = 0;
    g_ota_part = nullptr;
    g_ota_expected_len = 0;
    g_ota_expected_crc = 0;
    g_ota_received = 0;
    g_ota_running_crc = 0;
  }
}

static bool readExactBytes(uint8_t *dst, size_t len, uint32_t timeout_ms) {
  size_t got = 0;
  uint32_t start = millis();
  while (got < len) {
    int avail = Serial.available();
    if (avail > 0) {
      size_t want = len - got;
      if (static_cast<size_t>(avail) < want) want = static_cast<size_t>(avail);
      size_t r = Serial.readBytes(reinterpret_cast<char *>(dst + got), want);
      got += r;
      start = millis();  // reset inactivity timer while bytes arrive
    } else {
      if ((millis() - start) >= timeout_ms) {
        return false;
      }
      delay(1);
    }
    feedWdt();
  }
  return true;
}

static void handleOtaBegin(const char *args) {
  unsigned long total_len = 0;
  unsigned long total_crc = 0;
  if (sscanf(args, "%lu %lx", &total_len, &total_crc) != 2 || total_len == 0) {
    sendOtaErr("usage: OTA_BEGIN <len_dec> <crc32_hex>");
    return;
  }

  g_streaming = false;
  abortOtaIfActive();

  const esp_partition_t *next = esp_ota_get_next_update_partition(nullptr);
  if (!next) {
    sendOtaErr("no_ota_partition");
    return;
  }
  if (total_len > next->size) {
    char msg[96];
    snprintf(msg, sizeof(msg), "image_too_large len=%lu max=%lu", total_len, static_cast<unsigned long>(next->size));
    sendOtaErr(msg);
    return;
  }

  // Stop camera DMA/ISRs cleanly before SPI flash erase/write!
  if (g_cam_ok) {
    esp_camera_deinit();
    g_cam_ok = false;
  }

  feedWdt();
  esp_err_t err = esp_ota_begin(next, OTA_WITH_SEQUENTIAL_WRITES, &g_ota_handle);
  feedWdt();
  if (err != ESP_OK) {
    char msg[64];
    snprintf(msg, sizeof(msg), "esp_ota_begin_err=0x%x", static_cast<unsigned int>(err));
    sendOtaErr(msg);
    return;
  }

  g_ota_active = true;
  g_ota_part = next;
  g_ota_expected_len = static_cast<uint32_t>(total_len);
  g_ota_expected_crc = static_cast<uint32_t>(total_crc);
  g_ota_received = 0;
  g_ota_running_crc = 0;

  char msg[128];
  snprintf(msg, sizeof(msg), "OTA_BEGIN part=%s max=%lu chunk_max=%u len=%lu crc=%08lx",
           next->label,
           static_cast<unsigned long>(next->size),
           static_cast<unsigned int>(OTA_CHUNK_MAX),
           total_len,
           total_crc);
  sendOk(msg);
}

static void handleOtaChunk(const char *args) {
  unsigned long offset = 0;
  unsigned long chunk_len = 0;
  unsigned long chunk_crc = 0;
  if (sscanf(args, "%lu %lu %lx", &offset, &chunk_len, &chunk_crc) != 3) {
    sendOtaErr("usage: OTA_CHUNK <offset> <len> <crc32_hex>");
    return;
  }
  if (!g_ota_active) {
    sendOtaErr("ota_not_active");
    return;
  }
  if (chunk_len == 0 || chunk_len > OTA_CHUNK_MAX) {
    sendOtaErr("invalid_chunk_len");
    return;
  }
  if (offset != g_ota_received) {
    // Still drain incoming chunk bytes if host already sent them, or wait?
    // Report expected offset so host can resync cleanly.
    char msg[96];
    snprintf(msg, sizeof(msg), "offset_mismatch got=%lu want=%lu",
             offset, static_cast<unsigned long>(g_ota_received));
    sendOtaErr(msg);
    return;
  }
  if (offset + chunk_len > g_ota_expected_len) {
    sendOtaErr("chunk_exceeds_total_len");
    return;
  }

  if (!readExactBytes(g_ota_buf, chunk_len, 2000)) {
    sendOtaErr("chunk_read_timeout");
    return;
  }

  uint32_t calc_crc = esp_crc32_le(0, g_ota_buf, static_cast<uint32_t>(chunk_len));
  if (calc_crc != static_cast<uint32_t>(chunk_crc)) {
    char msg[96];
    snprintf(msg, sizeof(msg), "chunk_crc_mismatch got=%08lx want=%08lx",
             static_cast<unsigned long>(calc_crc), chunk_crc);
    sendOtaErr(msg);
    return;
  }

  feedWdt();
  esp_err_t err = esp_ota_write(g_ota_handle, g_ota_buf, chunk_len);
  feedWdt();
  if (err != ESP_OK) {
    char msg[64];
    snprintf(msg, sizeof(msg), "esp_ota_write_err=0x%x", static_cast<unsigned int>(err));
    sendOtaErr(msg);
    return;
  }

  g_ota_running_crc = esp_crc32_le(g_ota_running_crc, g_ota_buf, static_cast<uint32_t>(chunk_len));
  g_ota_received += static_cast<uint32_t>(chunk_len);
  sendOtaAck(g_ota_received, g_ota_running_crc);
}

static void handleOtaEnd() {
  if (!g_ota_active) {
    sendOtaErr("ota_not_active");
    return;
  }
  if (g_ota_received != g_ota_expected_len) {
    char msg[96];
    snprintf(msg, sizeof(msg), "len_mismatch got=%lu want=%lu",
             static_cast<unsigned long>(g_ota_received),
             static_cast<unsigned long>(g_ota_expected_len));
    abortOtaIfActive();
    sendOtaErr(msg);
    return;
  }
  if (g_ota_running_crc != g_ota_expected_crc) {
    char msg[96];
    snprintf(msg, sizeof(msg), "total_crc_mismatch got=%08lx want=%08lx",
             static_cast<unsigned long>(g_ota_running_crc),
             static_cast<unsigned long>(g_ota_expected_crc));
    abortOtaIfActive();
    sendOtaErr(msg);
    return;
  }

  feedWdt();
  esp_err_t err = esp_ota_end(g_ota_handle);
  g_ota_active = false;
  g_ota_handle = 0;
  feedWdt();
  if (err != ESP_OK) {
    char msg[64];
    snprintf(msg, sizeof(msg), "esp_ota_end_err=0x%x", static_cast<unsigned int>(err));
    sendOtaErr(msg);
    return;
  }

  err = esp_ota_set_boot_partition(g_ota_part);
  if (err != ESP_OK) {
    char msg[64];
    snprintf(msg, sizeof(msg), "set_boot_part_err=0x%x", static_cast<unsigned int>(err));
    sendOtaErr(msg);
    return;
  }

  char msg[128];
  snprintf(msg, sizeof(msg), "OTA_END REBOOTING part=%s bytes=%lu crc=%08lx",
           g_ota_part->label,
           static_cast<unsigned long>(g_ota_received),
           static_cast<unsigned long>(g_ota_running_crc));
  sendOk(msg);
  Serial.flush();
  delay(50);
  esp_restart();
}

static void handleCommand(char *line) {
  // Trim leading/trailing spaces
  while (*line == ' ' || *line == '\t') line++;
  size_t n = strlen(line);
  while (n > 0 && (line[n - 1] == ' ' || line[n - 1] == '\t' || line[n - 1] == '\r')) {
    line[--n] = '\0';
  }
  if (n == 0) return;

  if (strcmp(line, "PING") == 0 || strcmp(line, "INFO") == 0) {
    char msg[256];
    formatStatus(msg, sizeof(msg), (strcmp(line, "PING") == 0) ? "PONG" : "INFO");
    sendOk(msg);
  } else if (strcmp(line, "SNAP") == 0) {
    captureAndSendFrame();
  } else if (strcmp(line, "STREAM_ON") == 0) {
    if (!g_cam_ok) {
      sendErr("cam_not_ready");
    } else {
      g_streaming = true;
      sendOk("STREAM_ON");
    }
  } else if (strcmp(line, "STREAM_OFF") == 0) {
    g_streaming = false;
    sendOk("STREAM_OFF");
  } else if (strncmp(line, "SET_RES ", 8) == 0) {
    framesize_t fs;
    if (!parseFramesize(line + 8, &fs)) {
      sendErr("invalid_res");
    } else if (!g_cam_ok) {
      g_frame_size = fs;
      sendErr("cam_not_ready");
    } else {
      sensor_t *s = esp_camera_sensor_get();
      if (s && s->set_framesize(s, fs) == 0) {
        g_frame_size = fs;
        char msg[48];
        snprintf(msg, sizeof(msg), "SET_RES %s", framesizeName(fs));
        sendOk(msg);
      } else {
        sendErr("set_framesize_failed");
      }
    }
  } else if (strncmp(line, "SET_QUAL ", 9) == 0) {
    int q = atoi(line + 9);
    if (q < 4 || q > 63) {
      sendErr("invalid_qual_4_63");
    } else if (!g_cam_ok) {
      g_jpeg_quality = q;
      sendErr("cam_not_ready");
    } else {
      sensor_t *s = esp_camera_sensor_get();
      if (s && s->set_quality(s, q) == 0) {
        g_jpeg_quality = q;
        char msg[48];
        snprintf(msg, sizeof(msg), "SET_QUAL %d", q);
        sendOk(msg);
      } else {
        sendErr("set_quality_failed");
      }
    }
  } else if (strncmp(line, "SET_FLIP ", 9) == 0) {
    int hf = 0, vf = 0;
    if (sscanf(line + 9, "%d %d", &hf, &vf) != 2) {
      sendErr("usage: SET_FLIP <0|1> <0|1>");
    } else if (!g_cam_ok) {
      sendErr("cam_not_ready");
    } else {
      sensor_t *s = esp_camera_sensor_get();
      if (s) {
        s->set_hmirror(s, hf ? 1 : 0);
        s->set_vflip(s, vf ? 1 : 0);
        char msg[48];
        snprintf(msg, sizeof(msg), "SET_FLIP %d %d", hf ? 1 : 0, vf ? 1 : 0);
        sendOk(msg);
      } else {
        sendErr("sensor_null");
      }
    }
  } else if (strncmp(line, "SET_FPS ", 8) == 0) {
    int fps = atoi(line + 8);
    if (fps < 0 || fps > 60) {
      sendErr("invalid_fps_0_60");
    } else {
      g_fps_limit = static_cast<uint32_t>(fps);
      char msg[48];
      snprintf(msg, sizeof(msg), "SET_FPS %d", fps);
      sendOk(msg);
    }
  } else if (strncmp(line, "SET_BAUD ", 9) == 0) {
    unsigned long nb = strtoul(line + 9, nullptr, 10);
    if (nb != 115200 && nb != 460800 && nb != 921600 && nb != 1500000 && nb != 2000000) {
      sendErr("supported_baud: 115200 460800 921600 1500000 2000000");
    } else {
      char msg[48];
      snprintf(msg, sizeof(msg), "SET_BAUD %lu", nb);
      sendOk(msg);
      Serial.flush();
      delay(20);
      g_baud = static_cast<uint32_t>(nb);
      Serial.updateBaudRate(g_baud);
    }
  } else if (strcmp(line, "CAM_REINIT") == 0) {
    g_streaming = false;
    if (initCamera() && testCaptureValidJpeg()) {
      sendOk("CAM_REINIT");
    } else {
      char msg[64];
      snprintf(msg, sizeof(msg), "cam_reinit_failed err=0x%x", static_cast<unsigned int>(g_cam_err));
      sendErr(msg);
    }
  } else if (strncmp(line, "FLASH ", 6) == 0) {
    int on = atoi(line + 6) ? 1 : 0;
    pinMode(FLASH_LED_GPIO, OUTPUT);
    digitalWrite(FLASH_LED_GPIO, on ? HIGH : LOW);
    char msg[32];
    snprintf(msg, sizeof(msg), "FLASH %d", on);
    sendOk(msg);
  } else if (strncmp(line, "OTA_BEGIN ", 10) == 0) {
    handleOtaBegin(line + 10);
  } else if (strncmp(line, "OTA_CHUNK ", 10) == 0) {
    handleOtaChunk(line + 10);
  } else if (strcmp(line, "OTA_END") == 0) {
    handleOtaEnd();
  } else if (strcmp(line, "OTA_ABORT") == 0) {
    abortOtaIfActive();
    initCamera();
    sendOk("OTA_ABORT");
  } else if (strcmp(line, "REBOOT") == 0) {
    if (g_cam_ok) {
      esp_camera_deinit();
      g_cam_ok = false;
    }
    sendOk("REBOOT");
    Serial.flush();
    delay(30);
    esp_restart();
  } else if (strcmp(line, "RTC_RESET") == 0) {
    sendOk("RTC_RESET");
    Serial.flush();
    delay(30);
    triggerRtcFullReset();
  } else if (strcmp(line, "WDT_TEST") == 0) {
    sendOk("WDT_TEST_HANGING");
    Serial.flush();
    delay(30);
    // Intentionally stop feeding TWDT so 5s hardware WDT resets the chip
    for (;;) {
      delay(100);
    }
  } else {
    sendErr("unknown_cmd");
  }
}

static void pollCommands() {
  while (Serial.available() > 0) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\n') {
      if (!g_cmd_overflow) {
        g_cmd_buf[g_cmd_pos] = '\0';
        handleCommand(g_cmd_buf);
      }
      g_cmd_pos = 0;
      g_cmd_overflow = false;
      // After handling a command (especially OTA_CHUNK which consumes binary bytes), re-check loop
    } else if (c != '\r') {
      if (g_cmd_pos + 1 < sizeof(g_cmd_buf)) {
        g_cmd_buf[g_cmd_pos++] = static_cast<char>(c);
      } else {
        g_cmd_overflow = true;
      }
    }
    feedWdt();
  }
}

void setup() {
  // Silence ESP-IDF stdout logs on UART0 so binary protocol stays 100% clean
  esp_log_level_set("*", ESP_LOG_NONE);

  pinMode(FLASH_LED_GPIO, OUTPUT);
  digitalWrite(FLASH_LED_GPIO, LOW);
  pinMode(STATUS_LED_GPIO, OUTPUT);
  digitalWrite(STATUS_LED_GPIO, LOW);  // active LOW on AI-Thinker -> LED ON during boot

  Serial.setRxBufferSize(8192);
  Serial.setTxBufferSize(4096);
  Serial.begin(DEFAULT_BAUD);
  delay(20);

  setupWatchdog();

  // Check if we just booted a newly flashed OTA image awaiting self-test verification
  const esp_partition_t *running = esp_ota_get_running_partition();
  esp_ota_img_states_t ota_state = ESP_OTA_IMG_UNDEFINED;
  bool pending_verify = false;
  if (running && esp_ota_get_state_partition(running, &ota_state) == ESP_OK) {
    pending_verify = (ota_state == ESP_OTA_IMG_PENDING_VERIFY);
  }

  // Try up to 3 times to init OV2640 and capture a valid JPEG frame
  bool self_test_ok = false;
  for (int attempt = 0; attempt < 3 && !self_test_ok; ++attempt) {
    feedWdt();
    if (initCamera() && testCaptureValidJpeg()) {
      self_test_ok = true;
      break;
    }
    delay(150);
  }

  if (pending_verify) {
    if (self_test_ok) {
      esp_ota_mark_app_valid_cancel_rollback();
      g_ota_validated_boot = true;
    } else {
      char msg[256];
      formatStatus(msg, sizeof(msg), "ROLLBACK_FAIL");
      sendText(MSG_BOOT, 1, msg);
      Serial.flush();
      delay(50);
      esp_ota_mark_app_invalid_rollback_and_reboot();
    }
  }

  digitalWrite(STATUS_LED_GPIO, HIGH);  // LED OFF once booted cleanly

  char boot_msg[256];
  formatStatus(boot_msg, sizeof(boot_msg), "BOOT");
  sendText(MSG_BOOT, g_cam_ok ? 0 : 1, boot_msg);
}

void loop() {
  feedWdt();
  pollCommands();

  if (g_streaming && g_cam_ok && !g_ota_active) {
    uint32_t now = millis();
    bool ready = true;
    if (g_fps_limit > 0) {
      uint32_t interval_ms = 1000 / g_fps_limit;
      if ((now - g_last_frame_ms) < interval_ms) {
        ready = false;
      }
    }
    if (ready) {
      g_last_frame_ms = now;
      captureAndSendFrame();
    } else {
      delay(1);
    }
  } else {
    delay(2);
  }
}
