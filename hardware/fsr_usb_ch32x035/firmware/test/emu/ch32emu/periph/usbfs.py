# SPDX-License-Identifier: MIT
"""USBFS device controller (RM V2.0 chapter 18), device mode only.

The scripted host (usbhost.py) talks to this model at the transaction level:
setup(), out(), in_() each return the handshake the controller would give.

Modelled (RM 18.2):
  * registers BASE_CTRL, UDEV_CTRL, INT_EN, DEV_ADDR, MIS_ST, INT_FG (W1C),
    INT_ST, RX_LEN, UEPx_MOD, UEPn_DMA, UEPn_TX_LEN, UEPn_CTRL_H, UEPX_MOD;
  * DMA buffers in SRAM: EP0 one shared 64-byte buffer; EP4 at UEP0_DMA+64 (OUT)
    and +128 (IN) when both directions are enabled (Table 18-2); EP1-3/5-7 OUT at
    UEPn_DMA and IN at UEPn_DMA+64 when both directions are enabled;
  * response control per endpoint: ACK / NAK / STALL (and NYET, see below),
    DATA0/1 toggles with TOG_OK reporting, auto-toggle (EP1-3, EP5-7);
  * INT_BUSY: while UIF_TRANSFER is set every token is answered NAK;
  * bus reset flag, transfer flag, IRQ 45 = INT_FG & INT_EN;
  * bus suspend and resume (18.2.1.4/18.2.1.5): UIF_SUSPEND is raised on both edges, MIS_ST bit 2
    (UMS_SUSPEND) is 1 while the bus is suspended and 0 again once it has woken up.
GUESSES (not stated in the RM, marked in the code):
  * a SETUP arriving while UIF_TRANSFER is still set is not answered (the host
    retries); a SETUP always lands in the EP0 buffer and reports TOG_OK;
  * NYET response on a non-isochronous endpoint is treated as NAK for IN and
    reported to the host as 'NYET' for OUT;
  * the D+ pull-up is on when AFIO_CTLR.USB_IOEN = 1 and either
    BASE_CTRL.DEV_PUEN = 1 or PC17 is an input with pull-up and UDP_PUE = 11;
  * the wake-up edge of UIF_SUSPEND (and MIS_ST bit 2 going to 0) comes at the start of the
    host's resume signalling; a bus reset ends a suspend without raising UIF_SUSPEND.
Not modelled: double buffering (BUF_MOD), isochronous endpoints, endpoints
8-15 (UEPX_MOD), remote wake-up, the USBFSWakeUp interrupt (46), host mode, SOF.
"""
from __future__ import annotations

from .base import Peripheral

IRQ = 45

BASE_CTRL, UDEV_CTRL, INT_EN, DEV_ADDR, MIS_ST, INT_FG, INT_ST, RX_LEN = 0, 1, 2, 3, 5, 6, 7, 8
UEP4_1_MOD, UEP2_3_MOD, UEP567_MOD = 0x0C, 0x0D, 0x0E

UC_DMA_EN, UC_CLR_ALL, UC_RST_SIE, UC_INT_BUSY, UC_DEV_PU_EN = 1, 2, 4, 8, 0x20
UIF_BUS_RST, UIF_TRANSFER, UIF_SUSPEND = 1, 2, 4
PID_OUT, PID_IN, PID_SETUP = 0, 2, 3


def ep_dma_off(ep: int) -> int:
    return {0: 0x10, 1: 0x14, 2: 0x18, 3: 0x1C, 5: 0x54, 6: 0x58, 7: 0x5C}[ep]


def ep_len_off(ep: int) -> int:
    return 0x20 + 4 * ep if ep <= 4 else 0x64 + 4 * (ep - 5)


class USBFS(Peripheral):
    name = "USBFS"
    clock = (0x14, 12)

    def reset(self):
        # incremented by every controller reset, so the host notices a chip reset even if the
        # pull-up comes back before it polls the line again
        self.generation = getattr(self, "generation", 0) + 1
        self.r = bytearray(0x80)
        self.r[BASE_CTRL] = 0x06   # RST_SIE, CLR_ALL
        self.r[UDEV_CTRL] = 0x80   # PD_DIS
        self.r[INT_FG] = 0x00
        self.int_st = 0
        self.rx_len = 0
        self.bus_in_reset = False
        self.suspended = False
        self._warned: set[str] = set()
        self.stats = {"setup": 0, "in_ack": 0, "out_ack": 0, "nak": 0, "stall": 0, "busy_nak": 0,
                      "tog_mismatch": 0}
        self.irq(IRQ, False)

    def _warn(self, key, msg):
        if key not in self._warned:
            self._warned.add(key)
            self.m.warn(f"USBFS: {msg}")

    # ------------------------------------------------------------- PHY state
    def pullup(self) -> bool:
        afio = self.m.afio.ctlr
        if not afio & 0x80:  # USB_IOEN
            return False
        if self.r[BASE_CTRL] & UC_DEV_PU_EN and not self.r[BASE_CTRL] & 0x80:
            return True
        gc = self.m.gpio["C"]
        if gc.pin_cfg(17) == 0x8 and (gc.outdr >> 17) & 1 and (afio >> 2) & 3 == 3:
            return True
        return False

    def attached(self) -> bool:
        """D+ pulled up: a full-speed device is visible to the host."""
        if self.m.state != "running":
            return False
        up = self.pullup()
        if up and not self.m.afio.ctlr & 0x40:
            self._warn("phy", "USB_PHY_V33 = 0 (5 V PHY mode) with a 3.3 V supply - check AFIO_CTLR")
        return up

    def responding(self) -> bool:
        b = self.r[BASE_CTRL]
        if not self.attached():
            return False
        if b & (UC_RST_SIE | UC_CLR_ALL):
            return False
        if not self.r[UDEV_CTRL] & 1:  # PORT_EN
            return False
        if not b & UC_DMA_EN:
            self._warn("dma", "BASE_CTRL.DMA_EN = 0 - transfers need it (RM 18.2.1.1)")
            return False
        if not self.m.rcc.clock_enabled(0x14, 12):
            return False
        return True

    def phy_changed(self):
        pass  # the host polls attached()

    # ------------------------------------------------------------- registers
    def _irq(self):
        self.irq(IRQ, bool(self.r[INT_FG] & self.r[INT_EN] & 0x1F))

    def read(self, off, size):
        v = 0
        for i in range(size):
            v |= self._rd8(off + i) << (8 * i)
        return v

    def _rd8(self, a):
        if a == INT_FG:
            return (self.r[INT_FG] & 0x1F) | 0x20 | (self.int_st & 0x40)
        if a == INT_ST:
            return self.int_st
        if a == MIS_ST:
            return 0x20 | (0x08 if self.bus_in_reset else 0) | (0x04 if self.suspended else 0)
        if a == RX_LEN:
            return self.rx_len & 0x7F
        if a == RX_LEN + 1:
            return 0
        if a == UDEV_CTRL:
            v = self.r[UDEV_CTRL] & 0x87
            if self.attached() and not self.bus_in_reset:
                v |= 0x20  # J state: D+ high
            return v
        if a < len(self.r):
            return self.r[a]
        return 0

    def write(self, off, size, value):
        for i in range(size):
            self._wr8(off + i, (value >> (8 * i)) & 0xFF)
        self._irq()

    def _wr8(self, a, v):
        if a == INT_FG:
            self.r[INT_FG] &= ~(v & 0x1F)
            return
        if a in (INT_ST, MIS_ST, RX_LEN, RX_LEN + 1):
            return
        if a == UDEV_CTRL:
            self.r[a] = (self.r[a] & 0x30) | (v & 0x87)
            return
        if a == DEV_ADDR:
            self.r[a] = v & 0x7F
            return
        if a < len(self.r):
            self.r[a] = v
            if a == BASE_CTRL and v & UC_CLR_ALL:
                self.r[INT_FG] = 0
            if a in (UEP4_1_MOD, UEP2_3_MOD) and v & 0x11:
                self._warn("bufmod", "double-buffer mode (BUF_MOD) is not modelled")

    # ------------------------------------------------------------- helpers
    def _u32(self, off):
        return int.from_bytes(self.r[off:off + 4], "little")

    def _dma_addr(self, ep):
        reg = self._u32(ep_dma_off(ep))
        if reg & 3:
            self._warn(f"align{ep}", f"UEP{ep}_DMA = {reg:#x} is not 4-byte aligned (RM 18.2.2.2)")
        return 0x20000000 | (reg & 0x7FFF)

    def ctrl(self, ep):
        return self.r[ep_len_off(ep) + 2]

    def set_ctrl(self, ep, v):
        self.r[ep_len_off(ep) + 2] = v & 0xFF

    def tx_len(self, ep):
        o = ep_len_off(ep)
        return (self.r[o] | (self.r[o + 1] << 8)) & 0x7F

    def _ep_enabled(self, ep, is_in):
        if ep == 0:
            return True
        if ep == 4:
            return bool(self.r[UEP4_1_MOD] & (0x04 if is_in else 0x08))
        if ep == 1:
            return bool(self.r[UEP4_1_MOD] & (0x40 if is_in else 0x80))
        if ep in (2, 3):
            m = self.r[UEP2_3_MOD] >> (0 if ep == 2 else 4)
            return bool(m & (0x04 if is_in else 0x08))
        if ep in (5, 6, 7):
            m = self.r[UEP567_MOD] >> (2 * (ep - 5))
            return bool(m & (1 if is_in else 2))
        return False

    def _both(self, ep):
        return self._ep_enabled(ep, True) and self._ep_enabled(ep, False)

    def buffer(self, ep, is_in) -> int:
        if ep == 0:
            return self._dma_addr(0)
        if ep == 4:
            base = self._dma_addr(0)
            if is_in and self._ep_enabled(4, False):
                return base + 128
            return base + 64
        base = self._dma_addr(ep)
        return base + 64 if (is_in and self._both(ep)) else base

    def _busy(self):
        return bool(self.r[BASE_CTRL] & UC_INT_BUSY and self.r[INT_FG] & UIF_TRANSFER)

    def _addressed(self, addr):
        return addr == (self.r[DEV_ADDR] & 0x7F)

    def _complete(self, token, ep, tog_ok):
        self.int_st = (token << 4) | ep | (0x40 if tog_ok else 0) | (0x80 if token == PID_SETUP else 0)
        self.r[INT_FG] |= UIF_TRANSFER
        self._irq()

    # ------------------------------------------------------ bus side (host)
    def bus_reset(self, active: bool):
        self.bus_in_reset = active
        if active:
            self.suspended = False   # GUESS: a reset ends a suspend without a wake-up flag
        if active and self.responding_phy():
            self.r[INT_FG] |= UIF_BUS_RST
            self._irq()

    def bus_suspend(self, active: bool):
        """The host stopped all traffic for 3 ms (active=True) or started resume signalling (False).
        RM 18.2.1.5: UIF_SUSPEND is set for the suspend and for the wake-up event alike; MIS_ST
        bit 2 tells them apart."""
        if active == self.suspended:
            return
        self.suspended = active
        if self.responding_phy():
            self.r[INT_FG] |= UIF_SUSPEND
            self._irq()

    def _check_awake(self, what):
        if self.suspended:
            self._warn("suspended", f"{what} while the bus is suspended (host model error)")

    def responding_phy(self):
        return self.attached() and not self.r[BASE_CTRL] & (UC_RST_SIE | UC_CLR_ALL)

    def setup(self, addr: int, data: bytes) -> str:
        self._check_awake("SETUP")
        if not self.responding() or not self._addressed(addr):
            return "TIMEOUT"
        if self._busy():
            self.stats["busy_nak"] += 1
            return "TIMEOUT"  # GUESS: SETUP during INT_BUSY pause is not answered
        self.m.bus_write_bytes(self.buffer(0, False), data[:8])
        self.rx_len = 8
        self.stats["setup"] += 1
        self._complete(PID_SETUP, 0, True)
        return "ACK"

    def out(self, addr: int, ep: int, tog: int, data: bytes) -> str:
        self._check_awake("OUT")
        if not self.responding() or not self._addressed(addr) or not self._ep_enabled(ep, False):
            return "TIMEOUT"
        if self._busy():
            self.stats["busy_nak"] += 1
            return "NAK"
        c = self.ctrl(ep)
        res = (c >> 2) & 3
        if res == 2:
            self.stats["nak"] += 1
            return "NAK"
        if res == 3:
            self.stats["stall"] += 1
            return "STALL"
        if res == 1:
            self._warn(f"nyet_out{ep}", f"OUT on EP{ep} answered NYET (R_RES = 01)")
            return "NYET"
        if len(data) > 64:
            self._warn("big", f"OUT packet of {len(data)} bytes > 64 truncated")
            data = data[:64]
        tog_ok = ((c >> 7) & 1) == tog
        if not tog_ok:
            self.stats["tog_mismatch"] += 1
        self.m.bus_write_bytes(self.buffer(ep, False), data)
        self.rx_len = len(data)
        if tog_ok and c & 0x10 and ep not in (0, 4):
            self.set_ctrl(ep, c ^ 0x80)
        self.stats["out_ack"] += 1
        self._complete(PID_OUT, ep, tog_ok)
        return "ACK"

    def in_(self, addr: int, ep: int):
        """Returns ('ACK', data, data_pid_toggle) or 'NAK' / 'STALL' / 'TIMEOUT'.
        The host is assumed to ACK the data packet (the caller decides what to do
        with a toggle mismatch, as a real host would)."""
        self._check_awake("IN")
        if not self.responding() or not self._addressed(addr) or not self._ep_enabled(ep, True):
            return "TIMEOUT"
        if self._busy():
            self.stats["busy_nak"] += 1
            return "NAK"
        c = self.ctrl(ep)
        res = c & 3
        if res == 2:
            self.stats["nak"] += 1
            return "NAK"
        if res == 3:
            self.stats["stall"] += 1
            return "STALL"
        if res == 1:
            self._warn(f"nyet_in{ep}", f"IN on EP{ep} with T_RES = NYET treated as NAK (GUESS)")
            return "NAK"
        n = self.tx_len(ep)
        if n > 64:
            self._warn("biglen", f"UEP{ep}_TX_LEN = {n} > 64")
            n = 64
        data = self.m.bus_read_bytes(self.buffer(ep, True), n)
        tog = (c >> 6) & 1
        if c & 0x10 and ep not in (0, 4):
            self.set_ctrl(ep, c ^ 0x40)
        self.stats["in_ack"] += 1
        self._complete(PID_IN, ep, True)
        return ("ACK", data, tog)
