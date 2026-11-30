# SPDX-License-Identifier: MIT
"""GPIO ports A/B/C (24 pins each), AFIO and USARTs (RM chapters 8 and 14)."""
from __future__ import annotations

from .base import Peripheral


class GPIO(Peripheral):
    """Pin configuration nibble per pin: MODE[1:0] (00 = input) and CNF[1:0].
    Input level: external drive if set with Machine.gpio_input(), else the pull
    (pull-up/down chosen by OUTDR), else 0 for floating/analog inputs."""

    def __init__(self, machine, base, port: str):
        self.port = port
        self.name = f"GPIO{port}"
        self.ext: dict[int, int] = {}  # pin -> externally driven level
        self.history: list[tuple[int, int, int]] = []  # (t_hsi, pin, level) of output changes
        self.watch: list = []
        super().__init__(machine, base)

    def reset(self):
        self.cfg = [0x44444444, 0x44444444, 0x44444444]  # CFGLR, CFGHR, CFGXR: floating inputs
        self.outdr = 0
        self.lckr = 0
        self._update_outmask()
        self._last_out = self.output_levels()

    def pin_cfg(self, pin: int) -> int:
        return (self.cfg[pin >> 3] >> (4 * (pin & 7))) & 0xF

    def is_output(self, pin: int) -> bool:
        return (self.pin_cfg(pin) & 3) != 0

    def level(self, pin: int) -> int:
        c = self.pin_cfg(pin)
        mode, cnf = c & 3, c >> 2
        if mode:  # output
            if cnf & 2:  # alternate function: driven by a peripheral; report external/out bit
                return self.ext.get(pin, (self.outdr >> pin) & 1)
            out = (self.outdr >> pin) & 1
            if cnf & 1:  # open drain
                return out & self.ext.get(pin, 1)
            return out
        if pin in self.ext:
            return self.ext[pin]
        if cnf == 2:  # pull-up / pull-down
            return (self.outdr >> pin) & 1
        return 0  # floating or analog

    def indr(self) -> int:
        v = 0
        for pin in range(24):
            v |= self.level(pin) << pin
        return v

    def _update_outmask(self):
        m = 0
        for pin in range(24):
            c = self.pin_cfg(pin)
            if c & 3 and not c & 8:  # general-purpose output
                m |= 1 << pin
        self.outmask = m

    def output_levels(self) -> int:
        return self.outdr & self.outmask

    def _changed(self):
        new = self.outdr & self.outmask
        diff = new ^ self._last_out
        if diff:
            t = self.m.now()
            for pin in range(24):
                if diff >> pin & 1:
                    lvl = new >> pin & 1
                    self.history.append((t, pin, lvl))
                    for cb in self.watch:
                        cb(self.port, pin, lvl, t)
            if len(self.history) > 100000:
                del self.history[:50000]
        self._last_out = new

    def read32(self, off):
        if off == 0x00:
            return self.cfg[0]
        if off == 0x04:
            return self.cfg[1]
        if off == 0x1C:
            return self.cfg[2]
        if off == 0x08:
            return self.indr()
        if off == 0x0C:
            return self.outdr
        if off == 0x18:
            return self.lckr
        return 0

    def write32(self, off, value, mask):
        v = value & mask
        if off in (0x00, 0x04, 0x1C):
            i = {0x00: 0, 0x04: 1, 0x1C: 2}[off]
            self.cfg[i] = self.merge(self.cfg[i], value, mask)
            self._update_outmask()
        elif off == 0x0C:
            self.outdr = self.merge(self.outdr, value, mask) & 0xFFFFFF
        elif off == 0x10:  # BSHR: set 0-15 (low half), reset 0-15 (high half); set wins
            self.outdr = (self.outdr & ~(v >> 16)) | (v & 0xFFFF)
        elif off == 0x14:  # BCR
            self.outdr &= ~(v & 0xFFFFFF)
        elif off == 0x20:  # BSXR: set 16-23 (bits 0-7), reset 16-23 (bits 16-23); set wins
            self.outdr = (self.outdr & ~(((v >> 16) & 0xFF) << 16)) | ((v & 0xFF) << 16)
        elif off == 0x18:
            self.lckr = self.merge(self.lckr, value, mask)
        self._changed()

    def set_input(self, pin: int, level: int | None):
        old = self.level(pin)
        if level is None:
            self.ext.pop(pin, None)
        else:
            self.ext[pin] = 1 if level else 0
        new = self.level(pin)
        if new != old:
            self.m.gpio_edge(self.port, pin, bool(new))


class AFIO(Peripheral):
    name = "AFIO"

    def reset(self):
        self.regs = {0x04: 0, 0x08: 0, 0x0C: 0, 0x18: 0x00000045}

    @property
    def ctlr(self) -> int:
        return self.regs[0x18]

    def write32(self, off, value, mask):
        super().write32(off, value, mask)
        if off == 0x18:
            self.regs[0x18] &= ~0x000C0000  # BC comparator outputs are read-only (0)
            self.m.usbfs.phy_changed()

    def exti_port(self, line: int) -> int:
        """Port index (0=A,1=B,2=C) selected for EXTI line 0..23 (AFIO_EXTICR1/2, 2 bits per line)."""
        reg = 0x08 if line < 16 else 0x0C
        return (self.regs.get(reg, 0) >> (2 * (line & 15))) & 3


class USART(Peripheral):
    """USART with instant transmission: bytes written to DATAR are captured
    (Machine.on_uart_tx) and TXE/TC stay set.  RX bytes can be injected."""

    def __init__(self, machine, base, n: int, irq: int):
        self.n = n
        self.name = f"USART{n}"
        self.irqn = irq
        self.tx = bytearray()
        super().__init__(machine, base)

    def reset(self):
        self.statr = 0xC0  # TXE, TC
        self.ctlr1 = self.ctlr2 = self.ctlr3 = self.brr = self.gpr = 0
        self.rx: list[int] = []
        self.rxd = 0

    def _upd(self):
        pend = ((self.ctlr1 & 0x80 and self.statr & 0x80) or (self.ctlr1 & 0x40 and self.statr & 0x40)
                or (self.ctlr1 & 0x20 and self.statr & 0x20))
        self.irq(self.irqn, bool(pend))

    def inject(self, data: bytes):
        self.rx.extend(data)
        self._load()

    def _load(self):
        if not self.statr & 0x20 and self.rx:
            self.rxd = self.rx.pop(0)
            self.statr |= 0x20
        self._upd()

    def read32(self, off):
        if off == 0x00:
            return self.statr
        if off == 0x04:
            v = self.rxd
            self.statr &= ~0x20
            self._load()
            return v
        return {0x08: self.brr, 0x0C: self.ctlr1, 0x10: self.ctlr2, 0x14: self.ctlr3, 0x18: self.gpr}.get(off, 0)

    def write32(self, off, value, mask):
        v = value & mask
        if off == 0x00:
            # RXNE/TC can be cleared by writing 0 to them
            self.statr &= ~((~value) & mask & 0x60)
            self.statr |= 0x80
            self._load()
        elif off == 0x04:
            if mask & 0xFF:
                b = v & 0xFF
                self.tx.append(b)
                self.m.on_uart_tx(self.n, b)
                self.statr |= 0xC0
        elif off == 0x08:
            self.brr = self.merge(self.brr, value, mask)
        elif off == 0x0C:
            self.ctlr1 = self.merge(self.ctlr1, value, mask)
        elif off == 0x10:
            self.ctlr2 = self.merge(self.ctlr2, value, mask)
        elif off == 0x14:
            self.ctlr3 = self.merge(self.ctlr3, value, mask)
        elif off == 0x18:
            self.gpr = self.merge(self.gpr, value, mask)
        self._upd()
