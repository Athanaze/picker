/**
 * @file usb_cdc.c
 * @brief Lightweight bare-metal STM32G431 USB 2.0 FS CDC-ACM device stack.
 *
 * Verified against ST RM0440 Rev 9 §44 (USB full-speed device interface):
 *   - Dedicated 1 KB 16-bit packed Packet Memory Area (PMA) at 0x40006000
 *   - All PMA reads/writes strictly 16-bit aligned (never 8-bit or 32-bit)
 *   - Internal 1.5 kOhm D+ pull-up enabled via USB->BCDR |= USB_BCDR_DPPU
 *   - PA11 (DM) & PA12 (DP) kept in analog reset mode (auto-routed by USB IP)
 */
#include "usb_cdc.h"
#include "stm32g431_regs.h"
#include "clocks.h"

/* PMA layout (1024 bytes total = 512 x uint16_t, BTABLE @ 0x0000):
 *   0x000..0x03F : BTABLE (8 endpoints * 8 bytes)
 *   0x040..0x07F : EP0 TX (64 B)
 *   0x080..0x0BF : EP0 RX (64 B)
 *   0x0C0..0x0FF : EP1 TX Bulk IN  (64 B)
 *   0x100..0x13F : EP1 RX Bulk OUT (64 B)
 *   0x140..0x14F : EP2 TX Int  IN  (16 B)
 */
#define PMA_EP0_TX_ADDR     0x0040U
#define PMA_EP0_RX_ADDR     0x0080U
#define PMA_EP1_TX_ADDR     0x00C0U
#define PMA_EP1_RX_ADDR     0x0100U
#define PMA_EP2_TX_ADDR     0x0140U

/* COUNT_RX for 64-byte buffer: BLSIZE=1 (32-byte blocks), NUM_BLOCK=1 -> (1+1)*32 = 64 B */
#define PMA_RX_COUNT_64B    ((1U << 15) | (1U << 10))

/* Ring buffers */
#define USB_TX_RING_SIZE    1024U
#define USB_RX_RING_SIZE    256U

/* Standard USB Device Descriptor (18 bytes) */
static const uint8_t k_dev_desc[18] = {
    18U,                    /* bLength */
    0x01U,                  /* bDescriptorType: Device */
    0x00U, 0x02U,           /* bcdUSB: 2.00 */
    0x02U,                  /* bDeviceClass: CDC */
    0x02U,                  /* bDeviceSubClass: ACM */
    0x00U,                  /* bDeviceProtocol */
    USB_CDC_EP0_MPS,        /* bMaxPacketSize0: 64 */
    (uint8_t)(USB_CDC_VID & 0xFFU), (uint8_t)(USB_CDC_VID >> 8),
    (uint8_t)(USB_CDC_PID & 0xFFU), (uint8_t)(USB_CDC_PID >> 8),
    0x00U, 0x02U,           /* bcdDevice: 2.00 (Rev-B) */
    1U,                     /* iManufacturer */
    2U,                     /* iProduct */
    3U,                     /* iSerialNumber */
    1U                      /* bNumConfigurations */
};

/* Standard USB Configuration + CDC-ACM Interface + Endpoint Descriptors (67 bytes) */
static const uint8_t k_cfg_desc[USB_CDC_CONFIG_DESC_LEN] = {
    /* Configuration Descriptor (9) */
    9U, 0x02U,
    (uint8_t)(USB_CDC_CONFIG_DESC_LEN & 0xFFU), (uint8_t)(USB_CDC_CONFIG_DESC_LEN >> 8),
    2U,                     /* bNumInterfaces */
    1U,                     /* bConfigurationValue */
    0U,                     /* iConfiguration */
    0x80U,                  /* bmAttributes: Bus-powered */
    50U,                    /* bMaxPower: 100 mA */

    /* Interface 0: CDC Control (9) */
    9U, 0x04U, 0U, 0U, 1U, 0x02U, 0x02U, 0x01U, 0U,

    /* CDC Header Functional Descriptor (5) */
    5U, 0x24U, 0x00U, 0x10U, 0x01U,

    /* CDC Call Management Functional Descriptor (5) */
    5U, 0x24U, 0x01U, 0x00U, 1U,

    /* CDC ACM Functional Descriptor (4): supports Line Coding & Control Line State */
    4U, 0x24U, 0x02U, 0x02U,

    /* CDC Union Functional Descriptor (5): master=0, slave=1 */
    5U, 0x24U, 0x06U, 0U, 1U,

    /* Endpoint 2 IN (Interrupt, 8 bytes) (7) */
    7U, 0x05U, 0x82U, 0x03U, USB_CDC_INT_MPS, 0x00U, 16U,

    /* Interface 1: CDC Data (9) */
    9U, 0x04U, 1U, 0U, 2U, 0x0AU, 0x00U, 0x00U, 0U,

    /* Endpoint 1 OUT (Bulk, 64 bytes) (7) */
    7U, 0x05U, 0x01U, 0x02U, USB_CDC_DATA_MPS, 0x00U, 0U,

    /* Endpoint 1 IN (Bulk, 64 bytes) (7) */
    7U, 0x05U, 0x81U, 0x02U, USB_CDC_DATA_MPS, 0x00U, 0U
};

static const uint8_t k_str_lang[4] = { 4U, 0x03U, 0x09U, 0x04U };

/* "Picker Robotics" */
static const uint8_t k_str_mfg[32] = {
    32U, 0x03U,
    'P',0,'i',0,'c',0,'k',0,'e',0,'r',0,' ',0,
    'R',0,'o',0,'b',0,'o',0,'t',0,'i',0,'c',0,'s',0
};

/* "FSR Hand Sensor" — exact match with hardware/host/fsr_hand/boards.py USB_PRODUCT */
static const uint8_t k_str_prod[32] = {
    32U, 0x03U,
    'F',0,'S',0,'R',0,' ',0,'H',0,'a',0,'n',0,'d',0,' ',0,
    'S',0,'e',0,'n',0,'s',0,'o',0,'r',0
};

static uint8_t g_str_serial[50]; /* 2 + 24*2 UTF-16LE chars */

/* Stack runtime state */
static volatile uint8_t  g_configured = 0U;
static volatile uint8_t  g_pending_addr = 0U;
static volatile bool     g_dtr = false;
static volatile bool     g_dtr_rising = false;
static volatile bool     g_dfu_baud_req = false;
static volatile bool     g_ep1_tx_busy = false;
static volatile bool     g_ep1_need_zlp = false;
static volatile bool     g_expect_line_coding_out = false;

static const uint8_t    *g_ep0_tx_ptr = 0;
static uint16_t          g_ep0_tx_rem = 0U;
static bool              g_ep0_tx_zlp = false;

static usb_cdc_line_coding_t g_line_coding = { 115200UL, 0U, 0U, 8U };

static uint8_t           g_tx_ring[USB_TX_RING_SIZE];
static volatile uint16_t g_tx_head = 0U;
static volatile uint16_t g_tx_tail = 0U;
static volatile uint32_t g_tx_dropped = 0UL;

static uint8_t           g_rx_ring[USB_RX_RING_SIZE];
static volatile uint16_t g_rx_head = 0U;
static volatile uint16_t g_rx_tail = 0U;

/* ---- 16-bit packed STM32G4 PMA access helpers ---- */
static inline void pma_set_btable(uint8_t ep, uint16_t tx_addr, uint16_t tx_cnt,
                                  uint16_t rx_addr, uint16_t rx_cnt) {
    uint16_t base = (uint16_t)(ep * 4U); /* 4 x uint16_t = 8 bytes per EP */
    USB_PMA_U16[base + 0U] = tx_addr;
    USB_PMA_U16[base + 1U] = tx_cnt;
    USB_PMA_U16[base + 2U] = rx_addr;
    USB_PMA_U16[base + 3U] = rx_cnt;
}

static inline void pma_set_tx_count(uint8_t ep, uint16_t cnt) {
    USB_PMA_U16[(uint16_t)(ep * 4U + 1U)] = cnt;
}

static inline uint16_t pma_get_rx_count(uint8_t ep) {
    return (uint16_t)(USB_PMA_U16[(uint16_t)(ep * 4U + 3U)] & 0x03FFU);
}

static void pma_write(uint16_t pma_byte_offset, const uint8_t *src, uint16_t len) {
    uint16_t widx = (uint16_t)(pma_byte_offset >> 1);
    uint16_t words = (uint16_t)((len + 1U) >> 1);
    for (uint16_t i = 0U; i < words; ++i) {
        uint16_t lo = src[i * 2U];
        uint16_t hi = ((uint16_t)(i * 2U + 1U) < len) ? src[i * 2U + 1U] : 0U;
        USB_PMA_U16[widx + i] = (uint16_t)(lo | (hi << 8));
    }
}

static void pma_read(uint16_t pma_byte_offset, uint8_t *dst, uint16_t len) {
    uint16_t widx = (uint16_t)(pma_byte_offset >> 1);
    uint16_t words = (uint16_t)((len + 1U) >> 1);
    for (uint16_t i = 0U; i < words; ++i) {
        uint16_t w = USB_PMA_U16[widx + i];
        dst[i * 2U] = (uint8_t)(w & 0xFFU);
        if ((uint16_t)(i * 2U + 1U) < len) {
            dst[i * 2U + 1U] = (uint8_t)(w >> 8);
        }
    }
}

/* ---- Toggle-safe STM32 USB EPnR helpers ---- */
static inline void ep_set_tx_status(uint8_t ep, uint16_t status) {
    uint16_t reg = USB_EPR(ep);
    uint16_t toggle = (uint16_t)((reg ^ status) & USB_EP_TX_Msk);
    USB_EPR(ep) = (uint16_t)((reg & USB_EPREG_RW_Msk) | USB_EP_CTR_RX | USB_EP_CTR_TX | toggle);
}

static inline void ep_set_rx_status(uint8_t ep, uint16_t status) {
    uint16_t reg = USB_EPR(ep);
    uint16_t toggle = (uint16_t)((reg ^ status) & USB_EP_RX_Msk);
    USB_EPR(ep) = (uint16_t)((reg & USB_EPREG_RW_Msk) | USB_EP_CTR_RX | USB_EP_CTR_TX | toggle);
}

static inline void ep_clear_ctr_rx(uint8_t ep) {
    uint16_t reg = USB_EPR(ep);
    USB_EPR(ep) = (uint16_t)((reg & USB_EPREG_RW_Msk) | USB_EP_CTR_TX);
}

static inline void ep_clear_ctr_tx(uint8_t ep) {
    uint16_t reg = USB_EPR(ep);
    USB_EPR(ep) = (uint16_t)((reg & USB_EPREG_RW_Msk) | USB_EP_CTR_RX);
}

static void ep_init_reg(uint8_t ep, uint16_t type, uint16_t tx_stat, uint16_t rx_stat) {
    uint16_t cur = USB_EPR(ep);
    uint16_t val = (uint16_t)(type | (ep & USB_EP_ADDR_Msk));
    /* Clear DTOG bits by writing their current 1-values, set desired STAT_TX/RX */
    val |= (uint16_t)(cur & (USB_EP_DTOG_TX | USB_EP_DTOG_RX));
    val |= (uint16_t)((cur ^ tx_stat) & USB_EP_TX_Msk);
    val |= (uint16_t)((cur ^ rx_stat) & USB_EP_RX_Msk);
    USB_EPR(ep) = val;
}

static void build_serial_descriptor(void) {
    char hex[25];
    system_get_uid_hex(hex);
    g_str_serial[0] = sizeof(g_str_serial);
    g_str_serial[1] = 0x03U;
    for (uint32_t i = 0; i < 24UL; ++i) {
        g_str_serial[2U + i * 2U] = (uint8_t)hex[i];
        g_str_serial[3U + i * 2U] = 0U;
    }
}

static void ep0_send_chunk(void) {
    uint16_t chunk = (g_ep0_tx_rem > USB_CDC_EP0_MPS) ? USB_CDC_EP0_MPS : g_ep0_tx_rem;
    if (chunk > 0U && g_ep0_tx_ptr != 0) {
        pma_write(PMA_EP0_TX_ADDR, g_ep0_tx_ptr, chunk);
        g_ep0_tx_ptr += chunk;
        g_ep0_tx_rem = (uint16_t)(g_ep0_tx_rem - chunk);
    }
    pma_set_tx_count(0U, chunk);
    ep_set_tx_status(0U, USB_EP_TX_VALID);
}

static void ep0_start_tx(const uint8_t *data, uint16_t len, uint16_t req_len) {
    uint16_t n = (len < req_len) ? len : req_len;
    g_ep0_tx_ptr = data;
    g_ep0_tx_rem = n;
    g_ep0_tx_zlp = (n < req_len) && ((n % USB_CDC_EP0_MPS) == 0U);
    ep0_send_chunk();
}

static void ep0_send_zlp(void) {
    g_ep0_tx_ptr = 0;
    g_ep0_tx_rem = 0U;
    g_ep0_tx_zlp = false;
    pma_set_tx_count(0U, 0U);
    ep_set_tx_status(0U, USB_EP_TX_VALID);
}

static void ep0_stall(void) {
    ep_set_tx_status(0U, USB_EP_TX_STALL);
    ep_set_rx_status(0U, USB_EP_RX_STALL);
}

static void handle_setup_packet(const uint8_t setup[8]) {
    uint8_t  bmReqType = setup[0];
    uint8_t  bRequest  = setup[1];
    uint16_t wValue    = (uint16_t)(setup[2] | ((uint16_t)setup[3] << 8));
    uint16_t wLength   = (uint16_t)(setup[6] | ((uint16_t)setup[7] << 8));
    uint8_t  req_type  = (uint8_t)((bmReqType >> 5) & 0x03U);

    g_expect_line_coding_out = false;

    if (req_type == 0U) {
        /* Standard Device / Interface / Endpoint requests */
        switch (bRequest) {
            case 0x00U: { /* GET_STATUS */
                static const uint8_t zero2[2] = { 0U, 0U };
                ep0_start_tx(zero2, 2U, wLength);
                return;
            }
            case 0x01U: /* CLEAR_FEATURE */
            case 0x03U: /* SET_FEATURE */
                ep0_send_zlp();
                return;
            case 0x05U: /* SET_ADDRESS */
                g_pending_addr = (uint8_t)(wValue & 0x7FU);
                ep0_send_zlp();
                return;
            case 0x06U: { /* GET_DESCRIPTOR */
                uint8_t dtype = (uint8_t)(wValue >> 8);
                uint8_t didx  = (uint8_t)(wValue & 0xFFU);
                if (dtype == 0x01U) {
                    ep0_start_tx(k_dev_desc, (uint16_t)sizeof(k_dev_desc), wLength);
                    return;
                }
                if (dtype == 0x02U) {
                    ep0_start_tx(k_cfg_desc, (uint16_t)sizeof(k_cfg_desc), wLength);
                    return;
                }
                if (dtype == 0x03U) {
                    if (didx == 0U) { ep0_start_tx(k_str_lang, (uint16_t)sizeof(k_str_lang), wLength); return; }
                    if (didx == 1U) { ep0_start_tx(k_str_mfg,  (uint16_t)sizeof(k_str_mfg),  wLength); return; }
                    if (didx == 2U) { ep0_start_tx(k_str_prod, (uint16_t)sizeof(k_str_prod), wLength); return; }
                    if (didx == 3U) { ep0_start_tx(g_str_serial, (uint16_t)sizeof(g_str_serial), wLength); return; }
                }
                ep0_stall();
                return;
            }
            case 0x08U: { /* GET_CONFIGURATION */
                static uint8_t cfg;
                cfg = g_configured;
                ep0_start_tx(&cfg, 1U, wLength);
                return;
            }
            case 0x09U: /* SET_CONFIGURATION */
                g_configured = (uint8_t)(wValue & 0xFFU);
                if (g_configured != 0U) {
                    ep_init_reg(1U, USB_EP_TYPE_BULK, USB_EP_TX_NAK, USB_EP_RX_VALID);
                    ep_init_reg(2U, USB_EP_TYPE_INTERRUPT, USB_EP_TX_NAK, USB_EP_RX_DIS);
                    g_ep1_tx_busy = false;
                }
                ep0_send_zlp();
                return;
            default:
                ep0_stall();
                return;
        }
    } else if (req_type == 1U) {
        /* CDC Class Requests */
        switch (bRequest) {
            case 0x20U: /* SET_LINE_CODING (7-byte OUT data follows) */
                g_expect_line_coding_out = true;
                ep_set_rx_status(0U, USB_EP_RX_VALID);
                return;
            case 0x21U: { /* GET_LINE_CODING */
                static uint8_t lc[7];
                lc[0] = (uint8_t)(g_line_coding.dwDTERate & 0xFFU);
                lc[1] = (uint8_t)((g_line_coding.dwDTERate >> 8) & 0xFFU);
                lc[2] = (uint8_t)((g_line_coding.dwDTERate >> 16) & 0xFFU);
                lc[3] = (uint8_t)((g_line_coding.dwDTERate >> 24) & 0xFFU);
                lc[4] = g_line_coding.bCharFormat;
                lc[5] = g_line_coding.bParityType;
                lc[6] = g_line_coding.bDataBits;
                ep0_start_tx(lc, 7U, wLength);
                return;
            }
            case 0x22U: { /* SET_CONTROL_LINE_STATE (DTR = bit 0) */
                bool new_dtr = ((wValue & 0x0001U) != 0U);
                if (new_dtr && !g_dtr) {
                    g_dtr_rising = true;
                }
                if (!new_dtr && g_line_coding.dwDTERate == 1200UL) {
                    g_dfu_baud_req = true;
                }
                g_dtr = new_dtr;
                ep0_send_zlp();
                return;
            }
            default:
                ep0_stall();
                return;
        }
    }
    ep0_stall();
}

static void ep1_kick_tx(void) {
    if (!g_configured || g_ep1_tx_busy) {
        return;
    }
    uint16_t head = g_tx_head;
    uint16_t tail = g_tx_tail;
    if (head == tail) {
        if (g_ep1_need_zlp) {
            g_ep1_need_zlp = false;
            g_ep1_tx_busy = true;
            pma_set_tx_count(1U, 0U);
            ep_set_tx_status(1U, USB_EP_TX_VALID);
        }
        return;
    }

    uint8_t pkt[USB_CDC_DATA_MPS];
    uint16_t n = 0U;
    while (n < USB_CDC_DATA_MPS && tail != head) {
        pkt[n++] = g_tx_ring[tail];
        tail = (uint16_t)((tail + 1U) & (USB_TX_RING_SIZE - 1U));
    }
    g_tx_tail = tail;
    g_ep1_need_zlp = (n == USB_CDC_DATA_MPS) && (tail == head);
    g_ep1_tx_busy = true;

    pma_write(PMA_EP1_TX_ADDR, pkt, n);
    pma_set_tx_count(1U, n);
    ep_set_tx_status(1U, USB_EP_TX_VALID);
}

static void handle_usb_reset(void) {
    g_configured = 0U;
    g_pending_addr = 0U;
    g_dtr = false;
    g_ep1_tx_busy = false;
    g_ep1_need_zlp = false;

    USB->BTABLE = 0x0000U;
    pma_set_btable(0U, PMA_EP0_TX_ADDR, 0U, PMA_EP0_RX_ADDR, PMA_RX_COUNT_64B);
    pma_set_btable(1U, PMA_EP1_TX_ADDR, 0U, PMA_EP1_RX_ADDR, PMA_RX_COUNT_64B);
    pma_set_btable(2U, PMA_EP2_TX_ADDR, 0U, 0U, 0U);

    ep_init_reg(0U, USB_EP_TYPE_CONTROL, USB_EP_TX_NAK, USB_EP_RX_VALID);
    ep_init_reg(1U, USB_EP_TYPE_BULK, USB_EP_TX_DIS, USB_EP_RX_DIS);
    ep_init_reg(2U, USB_EP_TYPE_INTERRUPT, USB_EP_TX_DIS, USB_EP_RX_DIS);

    USB->DADDR = USB_DADDR_EF;
}

void usb_cdc_init(void) {
    build_serial_descriptor();
    g_configured = 0U;
    g_tx_head = 0U;
    g_tx_tail = 0U;
    g_rx_head = 0U;
    g_rx_tail = 0U;
    g_tx_dropped = 0UL;

    /* Enable USB peripheral clock (HSI48 + CRS already enabled by clocks_init) */
    RCC->APB1ENR1 |= RCC_APB1ENR1_USBEN;
    (void)RCC->APB1ENR1;

    /* Power up USB analog transceiver (clear PDWN, hold FRES for >= 1 us) */
    USB->CNTR = USB_CNTR_FRES;
    delay_us(5UL);
    USB->CNTR = 0U;
    USB->ISTR = 0U;

    handle_usb_reset();

    /* Enable interrupts: CTR, RESET, SUSP, WKUP */
    USB->CNTR = USB_CNTR_CTRM | USB_CNTR_RESETM | USB_CNTR_SUSPM | USB_CNTR_WKUPM;

    nvic_set_priority(USB_LP_IRQn, 4U);
    nvic_enable_irq(USB_LP_IRQn);

    /* Connect internal 1.5 kOhm D+ pull-up (Full-Speed attach!) */
    USB->BCDR |= USB_BCDR_DPPU;
}

void usb_cdc_disconnect(void) {
    USB->BCDR &= (uint16_t)~USB_BCDR_DPPU;
    USB->CNTR = USB_CNTR_FRES | USB_CNTR_PDWN;
    nvic_disable_irq(USB_LP_IRQn);
}

bool usb_cdc_is_configured(void) { return g_configured != 0U; }
bool usb_cdc_dtr_active(void)    { return g_dtr; }

bool usb_cdc_consume_dtr_rising(void) {
    if (!g_dtr_rising) return false;
    g_dtr_rising = false;
    return true;
}

bool usb_cdc_dfu_baud_requested(void) { return g_dfu_baud_req; }

uint16_t usb_cdc_tx_free(void) {
    uint16_t used = (uint16_t)((g_tx_head - g_tx_tail) & (USB_TX_RING_SIZE - 1U));
    return (uint16_t)((USB_TX_RING_SIZE - 1U) - used);
}

bool usb_cdc_tx_idle(void) {
    return (g_tx_head == g_tx_tail) && !g_ep1_tx_busy;
}

uint16_t usb_cdc_write(const uint8_t *data, uint16_t len) {
    if (!g_configured) {
        return 0U;
    }
    cpu_irq_disable();
    /* All-or-nothing: a partially enqueued frame would corrupt the host's framing
     * (CRC failures + resync), so drop the whole write when the ring lacks space. */
    uint16_t used = (uint16_t)((g_tx_head - g_tx_tail) & (USB_TX_RING_SIZE - 1U));
    uint16_t free_bytes = (uint16_t)((USB_TX_RING_SIZE - 1U) - used);
    if (len > free_bytes) {
        g_tx_dropped += (uint32_t)len;
        ep1_kick_tx();
        cpu_irq_enable();
        return 0U;
    }
    uint16_t written = 0U;
    for (uint16_t i = 0U; i < len; ++i) {
        g_tx_ring[g_tx_head] = data[i];
        g_tx_head = (uint16_t)((g_tx_head + 1U) & (USB_TX_RING_SIZE - 1U));
        written++;
    }
    ep1_kick_tx();
    cpu_irq_enable();
    return written;
}

uint16_t usb_cdc_read(uint8_t *out, uint16_t max_len) {
    cpu_irq_disable();
    uint16_t n = 0U;
    while (n < max_len && g_rx_tail != g_rx_head) {
        out[n++] = g_rx_ring[g_rx_tail];
        g_rx_tail = (uint16_t)((g_rx_tail + 1U) & (USB_RX_RING_SIZE - 1U));
    }
    cpu_irq_enable();
    return n;
}

uint32_t usb_cdc_tx_dropped(void) { return g_tx_dropped; }

const uint8_t *usb_cdc_get_device_desc(uint16_t *len_out) {
    if (len_out) *len_out = (uint16_t)sizeof(k_dev_desc);
    return k_dev_desc;
}

const uint8_t *usb_cdc_get_config_desc(uint16_t *len_out) {
    if (len_out) *len_out = (uint16_t)sizeof(k_cfg_desc);
    return k_cfg_desc;
}

void usb_cdc_get_line_coding(usb_cdc_line_coding_t *out) {
    if (out) *out = g_line_coding;
}

void USB_LP_IRQHandler(void) {
    uint16_t istr = USB->ISTR;

    if ((istr & USB_ISTR_RESET) != 0U) {
        USB->ISTR = (uint16_t)~USB_ISTR_RESET;
        handle_usb_reset();
    }

    if ((istr & USB_ISTR_SUSP) != 0U) {
        USB->ISTR = (uint16_t)~USB_ISTR_SUSP;
        USB->CNTR |= USB_CNTR_FSUSP;
    }

    if ((istr & USB_ISTR_WKUP) != 0U) {
        USB->ISTR = (uint16_t)~USB_ISTR_WKUP;
        USB->CNTR &= (uint16_t)~USB_CNTR_FSUSP;
    }

    while (((istr = USB->ISTR) & USB_ISTR_CTR) != 0U) {
        uint8_t ep = (uint8_t)(istr & USB_ISTR_EP_ID);
        uint16_t epr = USB_EPR(ep);

        if (ep == 0U) {
            if ((epr & USB_EP_CTR_RX) != 0U) {
                uint16_t rx_len = pma_get_rx_count(0U);
                ep_clear_ctr_rx(0U);
                if ((epr & USB_EP_SETUP) != 0U && rx_len >= 8U) {
                    uint8_t setup[8];
                    pma_read(PMA_EP0_RX_ADDR, setup, 8U);
                    handle_setup_packet(setup);
                } else if (g_expect_line_coding_out && rx_len >= 7U) {
                    uint8_t lc[7];
                    pma_read(PMA_EP0_RX_ADDR, lc, 7U);
                    g_line_coding.dwDTERate = (uint32_t)lc[0]
                                            | ((uint32_t)lc[1] << 8)
                                            | ((uint32_t)lc[2] << 16)
                                            | ((uint32_t)lc[3] << 24);
                    g_line_coding.bCharFormat = lc[4];
                    g_line_coding.bParityType = lc[5];
                    g_line_coding.bDataBits   = lc[6];
                    g_expect_line_coding_out = false;
                    ep0_send_zlp();
                } else {
                    /* Status OUT ZLP complete */
                    ep_set_rx_status(0U, USB_EP_RX_VALID);
                }
            }
            if ((epr & USB_EP_CTR_TX) != 0U) {
                ep_clear_ctr_tx(0U);
                if (g_pending_addr != 0U) {
                    USB->DADDR = (uint16_t)(USB_DADDR_EF | g_pending_addr);
                    g_pending_addr = 0U;
                }
                if (g_ep0_tx_rem > 0U || g_ep0_tx_zlp) {
                    if (g_ep0_tx_rem == 0U) {
                        g_ep0_tx_zlp = false;
                    }
                    ep0_send_chunk();
                } else {
                    ep_set_rx_status(0U, USB_EP_RX_VALID);
                }
            }
        } else if (ep == 1U) {
            if ((epr & USB_EP_CTR_RX) != 0U) {
                uint16_t rx_len = pma_get_rx_count(1U);
                ep_clear_ctr_rx(1U);
                if (rx_len > 0U && rx_len <= USB_CDC_DATA_MPS) {
                    uint8_t tmp[USB_CDC_DATA_MPS];
                    pma_read(PMA_EP1_RX_ADDR, tmp, rx_len);
                    for (uint16_t i = 0U; i < rx_len; ++i) {
                        uint16_t next = (uint16_t)((g_rx_head + 1U) & (USB_RX_RING_SIZE - 1U));
                        if (next != g_rx_tail) {
                            g_rx_ring[g_rx_head] = tmp[i];
                            g_rx_head = next;
                        }
                    }
                }
                ep_set_rx_status(1U, USB_EP_RX_VALID);
            }
            if ((epr & USB_EP_CTR_TX) != 0U) {
                ep_clear_ctr_tx(1U);
                g_ep1_tx_busy = false;
                ep1_kick_tx();
            }
        } else {
            if ((epr & USB_EP_CTR_TX) != 0U) ep_clear_ctr_tx(ep);
            if ((epr & USB_EP_CTR_RX) != 0U) ep_clear_ctr_rx(ep);
        }
    }
}
