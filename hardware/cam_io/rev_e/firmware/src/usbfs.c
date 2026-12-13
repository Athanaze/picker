// Polled TinyUSB device controller for the CH32X035 USBFS block (RM 18).
// The X035 has a combined halfword endpoint control register at 0x22 + 4n.
// Restrict this driver to the actual CDC descriptors and one packet per call.
#include "board.h"
#include "tusb.h"
#include "device/dcd.h"
#include <string.h>

#define USB(off) R8(0x40023400u + (off))
#define TX_LEN(ep) R16(0x40023420u + 4u*(ep))
#define CTRL(ep) R16(0x40023422u + 4u*(ep))
enum { IN_NAK=2, OUT_NAK=8, IN_TOG=64, OUT_TOG=128, NAK=10 };
enum { RESET=1, TRANSFER=2, SUSPEND=4 };

static _Alignas(4) uint8_t dma[4][64];
static struct { uint8_t *dst; uint16_t length; bool busy; } pending[4];
#ifdef HOST_TEST
uint8_t *test_packet(unsigned ep) { return dma[ep]; }
#endif

// The hardware auto-NAKs while a transfer flag is pending. Each non-control
// endpoint is unidirectional. USB DMA always uses offset zero in its buffer.
static void reset_endpoints(unsigned first) {
    for (unsigned ep=first; ep<4; ++ep) {
        R32(0x40023410u+4*ep) = (uintptr_t)dma[ep] & 0x7fff;
        TX_LEN(ep) = 0;
        CTRL(ep) = ep ? NAK : IN_NAK;
        pending[ep].busy = false;
    }
}
void dcd_connect(uint8_t port) {
    (void)port;
    board_usb(true);
    USB(0) = 0x29; // device pull-up, INT_BUSY, DMA
}
void dcd_disconnect(uint8_t port) {
    (void)port;
    board_usb(false);
    USB(0) = 6; // reset SIE, clear all
}
bool dcd_deinit(uint8_t port) {
    (void)port;
    // TinyUSB has already called dcd_disconnect and stopped the SIE.
    reset_endpoints(0);
    return true;
}
bool dcd_init(uint8_t port, const tusb_rhport_init_t *init) {
    (void)init;
    USB(0) = 0;
    USB(3) = 0;
    USB(12) = 0x40; // EP1 IN notifications
    USB(13) = 0x48; // EP2 OUT, EP3 IN
    reset_endpoints(0);
    USB(6) = 0xff;
    USB(1) = 0x81; // disable pulldowns and enable device port
    USB(2) = RESET | TRANSFER | SUSPEND;
    dcd_connect(port);
    return true;
}
void dcd_int_enable(uint8_t port) { (void)port; } // polled, no PFIC IRQ
void dcd_int_disable(uint8_t port) { (void)port; }
void dcd_remote_wakeup(uint8_t port) { (void)port; }
void dcd_sof_enable(uint8_t port, bool enable) { (void)port; (void)enable; }

bool dcd_edpt_open(uint8_t port, const tusb_desc_endpoint_t *desc) {
    (void)port;
    unsigned addr = desc->bEndpointAddress;
    if ((addr != 0x81 && addr != 2 && addr != 0x83) || tu_edpt_packet_size(desc)>64) return false;
    CTRL(addr & 15) = NAK; // start with DATA0
    return true;
}
void dcd_edpt_close_all(uint8_t port) { (void)port; reset_endpoints(1); }

bool dcd_edpt_xfer(uint8_t port, uint8_t addr, uint8_t *data, uint16_t n, bool is_isr) {
    (void)port; (void)is_isr;
    unsigned ep = addr & 15;
    if (ep >= 4 || n > 64 || (n && !data) || pending[ep].busy) return false;
    pending[ep].busy = true;
    pending[ep].length = n;
    pending[ep].dst = data;
    if (addr & 0x80) {
        if (n) memcpy(dma[ep],data,n);
        TX_LEN(ep) = n;
        __asm__ volatile("" ::: "memory");
        CTRL(ep) &= ~3u; // IN ACK
    } else CTRL(ep) &= ~12u; // OUT ACK
    return true;
}

void dcd_set_address(uint8_t port, uint8_t addr) {
    (void)addr;
    dcd_edpt_xfer(port,0x80,NULL,0,false);
}
void dcd_edpt0_status_complete(uint8_t port, const tusb_control_request_t *req) {
    (void)port;
    if (!req->bmRequestType && req->bRequest == TUSB_REQ_SET_ADDRESS)
        USB(3) = req->wValue & 127;
    CTRL(0) = IN_NAK;
}
void dcd_edpt_stall(uint8_t port, uint8_t addr) {
    (void)port;
    unsigned ep = addr & 15;
    if (ep >= 4) return;
    CTRL(ep) |= (addr & 0x80) ? 3 : 12;
    pending[ep].busy = false;
}
void dcd_edpt_clear_stall(uint8_t port, uint8_t addr) {
    (void)port;
    if ((addr & 15) < 4) CTRL(addr & 15) = NAK;
}

static void transfer(uint8_t port) {
    const uint8_t status = USB(7);
    unsigned ep = status & 15;
    if (ep >= 4) return;
    uint16_t rx_len = R16(0x40023408) & 127;
    unsigned token = status & 0x30;
    __asm__ volatile("" ::: "memory");
    if (!ep && token == 0x30) { // SETUP supersedes previous transfer
        CTRL(0) = IN_TOG | OUT_TOG | NAK; // first data/status packet DATA1
        pending[0].busy = false;
        if (rx_len == 8) dcd_event_setup_received(port,dma[0],false);
        else CTRL(0) = 15;
        return;
    }
    if (!pending[ep].busy) return;
    unsigned n = pending[ep].length;
    if (token == 0) {
        if (!(status & 0x40)) return; // retransmitted OUT, no toggle
        CTRL(ep) = (CTRL(ep) ^ OUT_TOG) | OUT_NAK;
        if (rx_len > n) {
            dcd_edpt_stall(port,ep);
            dcd_event_xfer_complete(port,ep,0,XFER_RESULT_FAILED,false);
            return;
        }
        n = rx_len;
        if (n) memcpy(pending[ep].dst,dma[ep],n);
    } else if (token == 0x20) {
        CTRL(ep) = (CTRL(ep) ^ IN_TOG) | IN_NAK;
    } else return;
    pending[ep].busy = false;
    dcd_event_xfer_complete(port,ep | (token ? 0x80 : 0),n,XFER_RESULT_SUCCESS,false);
}

void dcd_int_handler(uint8_t port) {
    uint8_t flags = USB(6);
    if (flags & RESET) {
        USB(3) = 0;
        reset_endpoints(0);
        dcd_event_bus_reset(port,TUSB_SPEED_FULL,false);
        USB(6) = RESET | TRANSFER | SUSPEND;
    } else if (flags & SUSPEND) {
        dcd_event_bus_signal(port,(USB(5) & 4) ? DCD_EVENT_SUSPEND : DCD_EVENT_RESUME,false);
        USB(6) = SUSPEND;
    } else if (flags & TRANSFER) {
        transfer(port);
        USB(6) = TRANSFER;
    }
}

bool dcd_edpt_iso_alloc(uint8_t port, uint8_t addr, uint16_t size) {
    (void)port; (void)addr; (void)size;
    return false;
}
bool dcd_edpt_iso_activate(uint8_t port, const tusb_desc_endpoint_t *desc) {
    (void)port; (void)desc;
    return false;
}
