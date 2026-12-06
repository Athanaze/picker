#include <Arduino.h>
#include "esp_camera.h"
#include "esp_log.h"
#include "img_converters.h"
#include "driver/ledc.h"

extern "C" {
  int SCCB_Init(int pin_sda, int pin_scl);
  uint8_t SCCB_Probe(void);
  uint8_t SCCB_Read(uint8_t slv_addr, uint8_t reg);
  int SCCB_Write(uint8_t slv_addr, uint8_t reg, uint8_t data);
}

// Exact OV7670 GPIO pinout reverse-engineered from original board firmware (backup_ov7670.bin)
#define CAM_PIN_PWDN    -1
#define CAM_PIN_RESET   -1
#define CAM_PIN_XCLK    32
#define CAM_PIN_SIOD    21
#define CAM_PIN_SIOC    22

#define CAM_PIN_D7      4
#define CAM_PIN_D6      12
#define CAM_PIN_D5      13
#define CAM_PIN_D4      14
#define CAM_PIN_D3      15
#define CAM_PIN_D2      16
#define CAM_PIN_D1      17
#define CAM_PIN_D0      27

#define CAM_PIN_VSYNC   34
#define CAM_PIN_HREF    35
#define CAM_PIN_PCLK    33

static framesize_t g_framesize = FRAMESIZE_QVGA;
static pixformat_t g_pixformat = PIXFORMAT_GRAYSCALE;
static int g_xclk_hz = 10000000;
static bool g_cam_ok = false;

static uint32_t crc32_ieee(const uint8_t *data, size_t len) {
  uint32_t crc = 0xFFFFFFFFu;
  for (size_t i = 0; i < len; i++) {
    crc ^= data[i];
    for (int b = 0; b < 8; b++) {
      crc = (crc >> 1) ^ (0xEDB88320u & (-(crc & 1u)));
    }
  }
  return ~crc;
}

static bool init_cam(framesize_t fs, pixformat_t pf, int xclk_hz) {
  if (g_cam_ok) {
    esp_camera_deinit();
    g_cam_ok = false;
    delay(50);
  }

  camera_config_t cfg = {};
  cfg.pin_pwdn = CAM_PIN_PWDN;
  cfg.pin_reset = CAM_PIN_RESET;
  cfg.pin_xclk = CAM_PIN_XCLK;
  cfg.pin_sccb_sda = CAM_PIN_SIOD;
  cfg.pin_sccb_scl = CAM_PIN_SIOC;

  cfg.pin_d7 = CAM_PIN_D7;
  cfg.pin_d6 = CAM_PIN_D6;
  cfg.pin_d5 = CAM_PIN_D5;
  cfg.pin_d4 = CAM_PIN_D4;
  cfg.pin_d3 = CAM_PIN_D3;
  cfg.pin_d2 = CAM_PIN_D2;
  cfg.pin_d1 = CAM_PIN_D1;
  cfg.pin_d0 = CAM_PIN_D0;

  cfg.pin_vsync = CAM_PIN_VSYNC;
  cfg.pin_href = CAM_PIN_HREF;
  cfg.pin_pclk = CAM_PIN_PCLK;

  cfg.xclk_freq_hz = xclk_hz;
  cfg.ledc_timer = LEDC_TIMER_0;
  cfg.ledc_channel = LEDC_CHANNEL_0;

  cfg.pixel_format = pf;
  cfg.frame_size = fs;
  cfg.jpeg_quality = 12;
  cfg.fb_count = 1;
  cfg.fb_location = CAMERA_FB_IN_DRAM;
  cfg.grab_mode = CAMERA_GRAB_WHEN_EMPTY;

  esp_err_t err = esp_camera_init(&cfg);
  if (err != ESP_OK) {
    Serial.printf("CAM_INIT_ERR: 0x%x (%s)\n", (unsigned)err, esp_err_to_name(err));
    return false;
  }

  g_framesize = fs;
  g_pixformat = pf;
  g_xclk_hz = xclk_hz;
  g_cam_ok = true;

  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    s->set_exposure_ctrl(s, 1);
    s->set_gain_ctrl(s, 1);
    s->set_whitebal(s, 1);
    s->set_colorbar(s, 0);
  }

  // Warm up sensor AE/AGC with a few frames
  for (int i = 0; i < 4; i++) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) esp_camera_fb_return(fb);
    delay(30);
  }
  return true;
}

static void print_info() {
  sensor_t *s = g_cam_ok ? esp_camera_sensor_get() : nullptr;
  int pid = -1, ver = -1, midh = -1, midl = -1;
  int id_pid = -1, id_ver = -1, id_midh = -1, id_midl = -1;
  if (s) {
    id_pid = s->id.PID;
    id_ver = s->id.VER;
    id_midh = s->id.MIDH;
    id_midl = s->id.MIDL;
    pid = SCCB_Read(OV7670_SCCB_ADDR, 0x0A);
    ver = SCCB_Read(OV7670_SCCB_ADDR, 0x0B);
    midh = SCCB_Read(OV7670_SCCB_ADDR, 0x1C);
    midl = SCCB_Read(OV7670_SCCB_ADDR, 0x1D);
  }
  Serial.printf(
    "INFO ok=%d xclk=%d fs=%d pf=%d heap=%u "
    "id_pid=0x%02X id_ver=0x%02X id_midh=0x%02X id_midl=0x%02X "
    "reg_pid=0x%02X reg_ver=0x%02X reg_midh=0x%02X reg_midl=0x%02X "
    "pins=SIOD:%d,SIOC:%d,VSYNC:%d,HREF:%d,XCLK:%d,PCLK:%d,D0..7:%d,%d,%d,%d,%d,%d,%d,%d\n",
    g_cam_ok ? 1 : 0, g_xclk_hz, (int)g_framesize, (int)g_pixformat,
    (unsigned)ESP.getFreeHeap(),
    id_pid & 0xFF, id_ver & 0xFF, id_midh & 0xFF, id_midl & 0xFF,
    pid & 0xFF, ver & 0xFF, midh & 0xFF, midl & 0xFF,
    CAM_PIN_SIOD, CAM_PIN_SIOC, CAM_PIN_VSYNC, CAM_PIN_HREF, CAM_PIN_XCLK, CAM_PIN_PCLK,
    CAM_PIN_D0, CAM_PIN_D1, CAM_PIN_D2, CAM_PIN_D3, CAM_PIN_D4, CAM_PIN_D5, CAM_PIN_D6, CAM_PIN_D7
  );
}

static void write_u16_le(uint16_t v) {
  uint8_t b[2] = { (uint8_t)(v & 0xFF), (uint8_t)((v >> 8) & 0xFF) };
  Serial.write(b, 2);
}

static void write_u32_le(uint32_t v) {
  uint8_t b[4] = {
    (uint8_t)(v & 0xFF),
    (uint8_t)((v >> 8) & 0xFF),
    (uint8_t)((v >> 16) & 0xFF),
    (uint8_t)((v >> 24) & 0xFF)
  };
  Serial.write(b, 4);
}

// Compact JPEG buffer for frame2jpg_cb (avoids esp32-camera's 76KB malloc in DRAM)
static uint8_t g_jpg_buf[32768];
struct JpgAcc {
  size_t len;
  bool overflow;
};
static size_t jpg_cb(void *arg, size_t index, const void *data, size_t len) {
  JpgAcc *acc = (JpgAcc *)arg;
  if (index + len > sizeof(g_jpg_buf)) {
    acc->overflow = true;
    return 0;
  }
  memcpy(g_jpg_buf + index, data, len);
  if (index + len > acc->len) acc->len = index + len;
  return len;
}

static bool send_frame(bool as_jpeg, bool discard_stale) {
  if (!g_cam_ok) {
    Serial.println("ERR_NO_CAM");
    return false;
  }
  if (discard_stale) {
    camera_fb_t *stale = esp_camera_fb_get();
    if (stale) esp_camera_fb_return(stale);
  }
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("ERR_FB_GET");
    return false;
  }

  uint8_t fmt_code = 0;
  const uint8_t *payload = fb->buf;
  size_t payload_len = fb->len;

  if (as_jpeg) {
    JpgAcc acc = {0, false};
    bool ok = frame2jpg_cb(fb, 82, jpg_cb, &acc);
    if (!ok || acc.overflow || acc.len == 0) {
      esp_camera_fb_return(fb);
      Serial.println("ERR_JPG_ENC");
      return false;
    }
    fmt_code = 3; // JPEG
    payload = g_jpg_buf;
    payload_len = acc.len;
  } else {
    if (fb->format == PIXFORMAT_GRAYSCALE) fmt_code = 1;
    else if (fb->format == PIXFORMAT_RGB565) fmt_code = 2;
    else if (fb->format == PIXFORMAT_YUV422) fmt_code = 4;
    else fmt_code = 0xFF;
  }

  uint32_t crc = crc32_ieee(payload, payload_len);
  const uint8_t magic[4] = {'O', 'V', '7', '6'};
  Serial.write(magic, 4);
  write_u16_le((uint16_t)fb->width);
  write_u16_le((uint16_t)fb->height);
  Serial.write(fmt_code);
  Serial.write((uint8_t)0);
  write_u32_le((uint32_t)payload_len);

  // Stream in chunks to keep UART TX fed smoothly
  size_t sent = 0;
  while (sent < payload_len) {
    size_t chunk = payload_len - sent;
    if (chunk > 1024) chunk = 1024;
    size_t n = Serial.write(payload + sent, chunk);
    if (n == 0) {
      delay(1);
    } else {
      sent += n;
    }
  }
  write_u32_le(crc);
  Serial.flush();

  esp_camera_fb_return(fb);
  return true;
}

static void run_diag() {
  // Start XCLK 20MHz on GPIO32 via LEDC if camera not active
  if (!g_cam_ok) {
    ledc_timer_config_t tc = {};
    tc.speed_mode = LEDC_LOW_SPEED_MODE;
    tc.duty_resolution = LEDC_TIMER_1_BIT;
    tc.timer_num = LEDC_TIMER_0;
    tc.freq_hz = 20000000;
    tc.clk_cfg = LEDC_AUTO_CLK;
    ledc_timer_config(&tc);
    ledc_channel_config_t cc = {};
    cc.gpio_num = CAM_PIN_XCLK;
    cc.speed_mode = LEDC_LOW_SPEED_MODE;
    cc.channel = LEDC_CHANNEL_0;
    cc.timer_sel = LEDC_TIMER_0;
    cc.duty = 1;
    ledc_channel_config(&cc);
    delay(50);
  }
  pinMode(CAM_PIN_VSYNC, INPUT);
  pinMode(CAM_PIN_HREF, INPUT);
  pinMode(CAM_PIN_PCLK, INPUT);
  int vs_c = 0, hs_c = 0, pk_c = 0;
  int lv = digitalRead(CAM_PIN_VSYNC), lh = digitalRead(CAM_PIN_HREF), lp = digitalRead(CAM_PIN_PCLK);
  uint32_t t0 = millis();
  while (millis() - t0 < 200) {
    int v = digitalRead(CAM_PIN_VSYNC);
    int h = digitalRead(CAM_PIN_HREF);
    int p = digitalRead(CAM_PIN_PCLK);
    if (v != lv) { vs_c++; lv = v; }
    if (h != lh) { hs_c++; lh = h; }
    if (p != lp) { pk_c++; lp = p; }
  }
  pinMode(CAM_PIN_SIOD, INPUT_PULLUP);
  pinMode(CAM_PIN_SIOC, INPUT_PULLUP);
  delay(2);
  int sda_idle = digitalRead(CAM_PIN_SIOD);
  int scl_idle = digitalRead(CAM_PIN_SIOC);
  SCCB_Init(CAM_PIN_SIOD, CAM_PIN_SIOC);
  uint8_t a1 = SCCB_Probe();
  uint8_t pid1 = a1 ? SCCB_Read(a1, 0x0A) : 0;
  uint8_t ver1 = a1 ? SCCB_Read(a1, 0x0B) : 0;
  uint8_t a2 = 0, pid2 = 0, ver2 = 0;
  if (!a1) {
    SCCB_Init(CAM_PIN_SIOC, CAM_PIN_SIOD);
    a2 = SCCB_Probe();
    pid2 = a2 ? SCCB_Read(a2, 0x0A) : 0;
    ver2 = a2 ? SCCB_Read(a2, 0x0B) : 0;
    SCCB_Init(CAM_PIN_SIOD, CAM_PIN_SIOC);
  }
  Serial.printf("DIAG vs=%d hs=%d pk=%d sda_idle=%d scl_idle=%d probe_21_22=0x%02X(pid=0x%02X,ver=0x%02X) probe_22_21=0x%02X(pid=0x%02X,ver=0x%02X)\n",
    vs_c, hs_c, pk_c, sda_idle, scl_idle, a1, pid1, ver1, a2, pid2, ver2);
}

void setup() {
  Serial.begin(921600);
  Serial.setTxBufferSize(4096);
  delay(250);
  esp_log_level_set("*", ESP_LOG_WARN);
  Serial.println("\nOV7670_SERIAL_BOOT");
  if (init_cam(FRAMESIZE_QVGA, PIXFORMAT_GRAYSCALE, 10000000)) {
    esp_log_level_set("*", ESP_LOG_NONE);
    Serial.println("CAM_READY");
  } else {
    Serial.println("CAM_FAILED");
    run_diag();
  }
  print_info();
}

void loop() {
  if (!Serial.available()) {
    delay(1);
    return;
  }
  int c = Serial.read();
  if (c == 'p') {
    Serial.println("PONG");
  } else if (c == 'd') {
    run_diag();
  } else if (c == 'i') {
    print_info();
  } else if (c == 'g') {
    send_frame(false, true);
  } else if (c == 'j') {
    send_frame(true, true);
  } else if (c == 'z') {
    // Put OV7670 into soft-sleep (tristates D0..D7 so GPIO12/D6 cannot strap 1.8V on reset!)
    SCCB_Write(OV7670_SCCB_ADDR, 0x09, 0x10);
    delay(10);
    Serial.println("SLEEP_OK");
    Serial.flush();
  } else if (c == 'q') {
    bool ok = init_cam(FRAMESIZE_QVGA, PIXFORMAT_GRAYSCALE, g_xclk_hz);
    Serial.println(ok ? "MODE_QVGA_GRAY_OK" : "MODE_ERR");
    print_info();
  } else if (c == 'r') {
    bool ok = init_cam(FRAMESIZE_QQVGA, PIXFORMAT_RGB565, g_xclk_hz);
    Serial.println(ok ? "MODE_QQVGA_RGB565_OK" : "MODE_ERR");
    print_info();
  } else if (c == 'v') {
    bool ok = init_cam(FRAMESIZE_QQVGA, PIXFORMAT_GRAYSCALE, g_xclk_hz);
    Serial.println(ok ? "MODE_QQVGA_GRAY_OK" : "MODE_ERR");
    print_info();
  } else if (c == '1') {
    bool ok = init_cam(g_framesize, g_pixformat, 10000000);
    Serial.println(ok ? "XCLK_10M_OK" : "MODE_ERR");
    print_info();
  } else if (c == '2') {
    bool ok = init_cam(g_framesize, g_pixformat, 20000000);
    Serial.println(ok ? "XCLK_20M_OK" : "MODE_ERR");
    print_info();
  } else if (c == 'C') {
    sensor_t *s = g_cam_ok ? esp_camera_sensor_get() : nullptr;
    if (s) s->set_colorbar(s, 1);
    Serial.println("COLORBAR_ON");
  } else if (c == 'c') {
    sensor_t *s = g_cam_ok ? esp_camera_sensor_get() : nullptr;
    if (s) s->set_colorbar(s, 0);
    Serial.println("COLORBAR_OFF");
  } else if (c == 's' || c == 'S') {
    bool as_jpg = (c == 'S');
    while (!Serial.available()) {
      if (!send_frame(as_jpg, false)) break;
    }
    while (Serial.available()) Serial.read();
    Serial.println("STREAM_STOP");
  }
}
