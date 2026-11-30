# SPDX-License-Identifier: MIT
"""Core-private peripherals: PFIC interrupt controller (0xE000E000) and SysTick (0xE000F000).

RM V2.0 chapter 7.  Model notes (also in README.md):
  * Interrupt lines from peripherals are level signals; PFIC "pending" =
    line asserted OR set by software (IPSR).  An interrupt is taken when it is
    pending, enabled (IENR), not already active, mstatus.MIE = 1 and it passes
    the priority threshold.  Among candidates the lowest IPRIOR value wins, then
    the lowest number (RM 7.5.2.37).
  * Nesting (INTSYSCR.INESTEN): a pending interrupt may preempt an active one
    only if its preemption bit (IPRIOR bit 7) is numerically lower and the
    nesting depth is < 2.  GUESS: the RM does not say how mstatus.MIE behaves
    inside a handler when nesting is on; we keep standard RISC-V semantics
    (MIE cleared on entry), so preemption only happens if the handler re-enables
    interrupts.  With default (equal) priorities nothing preempts anyway.
  * ITHRESDR: GUESS - interrupts whose priority value is >= THRESHOLD are held
    off when THRESHOLD != 0 (the RM wording is ambiguous).
"""
from __future__ import annotations

from .base import Peripheral

KEY3 = 0xBEEF


class PFIC(Peripheral):
    name = "PFIC"
    size = 0x1000

    def reset(self):
        self.enabled = 0b1100  # NMI and EXC are always enabled (RM note below Table 7-4)
        self.lines = 0
        self.swpend = 0
        self.active = 0
        self.active_stack: list[int] = []
        self.prio = bytearray(256)
        self.ithres = 0
        self.vtfid = [0, 0, 0, 0]
        self.vtfaddr = [0, 0, 0, 0]
        self.sctlr = 0

    # ------------------------------------------------------------ IRQ lines
    def set_line(self, n: int, level: bool):
        bit = 1 << n
        if level:
            if not self.lines & bit:
                self.lines |= bit
                if self.enabled & bit:
                    self.m.irq_changed()
        else:
            self.lines &= ~bit

    def pending(self) -> int:
        return self.lines | self.swpend

    def deliverable(self) -> int:
        return self.pending() & self.enabled & ~self.active

    def select(self) -> int | None:
        """Number of the interrupt to take now (ignoring mstatus.MIE), or None."""
        cand = self.deliverable()
        if not cand:
            return None
        best = None
        best_key = None
        n = 0
        while cand:
            if cand & 1:
                key = (self.prio[n], n)
                if best_key is None or key < best_key:
                    best, best_key = n, key
            cand >>= 1
            n += 1
        p = self.prio[best]
        if self.ithres and p >= self.ithres:
            return None
        if self.active_stack:
            nest = bool(self.m.cpu.intsyscr & 2)
            if not nest or len(self.active_stack) >= 2:
                return None
            cur = self.prio[self.active_stack[-1]]
            if not (p & 0x80) < (cur & 0x80):
                return None
        return best

    def on_enter(self, n: int):
        self.active |= 1 << n
        self.active_stack.append(n)
        self.swpend &= ~(1 << n)

    def on_return(self, n: int):
        self.active &= ~(1 << n)
        if self.active_stack and self.active_stack[-1] == n:
            self.active_stack.pop()
        elif n in self.active_stack:
            self.active_stack.remove(n)

    def vtf_address(self, n: int) -> int | None:
        for i in range(4):
            if self.vtfid[i] == n and self.vtfaddr[i] & 1 and n != 0:
                return self.vtfaddr[i] & ~1
        return None

    # ------------------------------------------------------------ registers
    def read(self, off, size):
        if 0x400 <= off < 0x500:  # IPRIOR bytes
            v = 0
            for i in range(size):
                v |= self.prio[off - 0x400 + i] << (8 * i)
            return v
        if 0x50 <= off < 0x54:  # VTFIDR bytes
            v = 0
            for i in range(size):
                v |= self.vtfid[(off - 0x50 + i) & 3] << (8 * i)
            return v
        return super().read(off, size)

    def write(self, off, size, value):
        if 0x400 <= off < 0x500:
            for i in range(size):
                self.prio[off - 0x400 + i] = (value >> (8 * i)) & 0xE0  # [4:0] fixed 0
            return
        if 0x50 <= off < 0x54:
            for i in range(size):
                self.vtfid[(off - 0x50 + i) & 3] = (value >> (8 * i)) & 0xFF
            return
        super().write(off, size, value)

    def read32(self, off):
        if off < 0x20:
            return (self.enabled >> (32 * (off >> 2))) & 0xFFFFFFFF
        if 0x20 <= off < 0x40:
            return (self.pending() >> (32 * ((off - 0x20) >> 2))) & 0xFFFFFFFF
        if off == 0x40:
            return self.ithres
        if off == 0x48:
            return 0
        if off == 0x4C:
            depth = len(self.active_stack)
            nest = {0: 0, 1: 1}.get(depth, 3)
            return nest | (0x100 if self.active else 0) | (0x200 if self.pending() & self.enabled else 0)
        if 0x60 <= off < 0x70:
            return self.vtfaddr[(off - 0x60) >> 2]
        if 0x100 <= off < 0x120 or 0x180 <= off < 0x1A0 or 0x200 <= off < 0x220 or 0x280 <= off < 0x2A0:
            return 0  # write-only
        if 0x300 <= off < 0x320:
            return (self.active >> (32 * ((off - 0x300) >> 2))) & 0xFFFFFFFF
        if off == 0xD10:
            return self.sctlr & 0x7E
        self.m.warn(f"PFIC: read of unknown offset {off:#x}")
        return 0

    def write32(self, off, value, mask):
        v = value & mask
        if 0x100 <= off < 0x120:
            sh = 32 * ((off - 0x100) >> 2)
            self.enabled |= v << sh
            if (v << sh) & self.pending():
                self.m.irq_changed()
        elif 0x180 <= off < 0x1A0:
            self.enabled &= ~(v << (32 * ((off - 0x180) >> 2)))
            self.enabled |= 0b1100
        elif 0x200 <= off < 0x220:
            self.swpend |= v << (32 * ((off - 0x200) >> 2))
            self.m.irq_changed()
        elif 0x280 <= off < 0x2A0:
            self.swpend &= ~(v << (32 * ((off - 0x280) >> 2)))
        elif off == 0x40:
            self.ithres = v & 0xE0
            self.m.irq_changed()
        elif off == 0x48:
            if (value >> 16) == KEY3 and value & 0x80:
                self.m.request_reset("software (PFIC_CFGR.SYSRST)")
        elif 0x60 <= off < 0x70:
            i = (off - 0x60) >> 2
            self.vtfaddr[i] = self.merge(self.vtfaddr[i], value, mask)
        elif 0x300 <= off < 0x320:
            pass
        elif off == 0xD10:
            if v & 0x80000000:
                self.m.request_reset("software (PFIC_SCTLR.SYSRST)")
            self.sctlr = self.merge(self.sctlr, value, mask) & 0x7E
        else:
            self.m.warn(f"PFIC: write {value:#x} to unknown offset {off:#x}")


class SysTick(Peripheral):
    """64-bit system counter (RM 7.5.5).  Counts HCLK or HCLK/8 ticks.

    Up-counting: CNTIF is set when the counter reaches CMP; with STRE the next
    tick restarts from 0 (period CMP+1).  Down-counting: CNTIF when it reaches 0;
    with STRE it reloads CMP (GUESS: the RM only says "count down to 0 and start
    counting down again from the maximum value" for STRE = 0).
    """

    name = "SysTick"
    size = 0x1000
    IRQ = 12
    SW_IRQ = 14
    M64 = (1 << 64) - 1

    def reset(self):
        self.ctlr = 0
        self.sr = 0
        self.cmp = 0
        self.cnt0 = 0
        self.t0 = self.m.now()
        self.ev = None
        self._update_irq()

    # -- counting
    def _tick(self) -> int:
        return self.m.hdiv * (1 if self.ctlr & 4 else 8)

    def _period(self) -> int:
        return self.cmp + 1

    def _advance(self, cnt: int, ticks: int) -> int:
        if ticks <= 0:
            return cnt
        stre = self.ctlr & 8
        if self.ctlr & 0x10:  # down
            if stre and cnt <= self.cmp:
                p = self.cmp - cnt + ticks
                return self.cmp - (p % self._period())
            return (cnt - ticks) & self.M64
        if stre and cnt <= self.cmp:
            return (cnt + ticks) % self._period()
        return (cnt + ticks) & self.M64

    def _ticks_to_hit(self, cnt: int) -> int | None:
        stre = self.ctlr & 8
        if self.ctlr & 0x10:
            if cnt > 0:
                return cnt
            return self._period() if stre else None
        if cnt < self.cmp:
            return self.cmp - cnt
        if cnt == self.cmp:
            return self._period() if stre else None
        return None  # would need a 2^64 wrap

    def count(self) -> int:
        if not self.ctlr & 1:
            return self.cnt0
        t = self.m.now()
        tick = self._tick()
        return self._advance(self.cnt0, (t - self.t0) // tick)

    def _rebase(self):
        """Move the anchor to now, keeping the tick phase."""
        if self.ctlr & 1:
            t = self.m.now()
            tick = self._tick()
            n = (t - self.t0) // tick
            self.cnt0 = self._advance(self.cnt0, n)
            self.t0 += n * tick
        else:
            self.t0 = self.m.now()

    def clock_changed(self):
        self._rebase()
        self._schedule()

    def _schedule(self):
        if self.ev is not None:
            self.ev.cancel()
            self.ev = None
        if not self.ctlr & 1:
            return
        d = self._ticks_to_hit(self.cnt0)
        if d is None:
            return
        self.ev = self.m.schedule_at(self.t0 + d * self._tick(), self._hit)

    def _hit(self):
        self.ev = None
        self._rebase()
        self.sr |= 1
        self._update_irq()
        self._schedule()

    def _update_irq(self):
        self.irq(self.IRQ, bool(self.ctlr & 2 and self.sr & 1))
        self.irq(self.SW_IRQ, bool(self.ctlr & 0x80000000))

    # -- registers
    def read32(self, off):
        if off == 0x00:
            return self.ctlr
        if off == 0x04:
            return self.sr
        if off in (0x08, 0x0C):
            c = self.count()
            return (c >> (32 if off == 0x0C else 0)) & 0xFFFFFFFF
        if off == 0x10:
            return self.cmp & 0xFFFFFFFF
        if off == 0x14:
            return self.cmp >> 32
        return 0

    def write32(self, off, value, mask):
        self._rebase()
        if off == 0x00:
            new = self.merge(self.ctlr, value, mask) & 0x8000003F
            if new & 0x20:  # INIT
                self.cnt0 = self.cmp if new & 0x10 else 0
                new &= ~0x20
            self.ctlr = new
            self.t0 = self.m.now()  # (re)start counting from here
        elif off == 0x04:
            if not (value & mask & 1):
                self.sr &= ~1  # write 0 clears
        elif off in (0x08, 0x0C):
            sh = 32 if off == 0x0C else 0
            cur = (self.cnt0 >> sh) & 0xFFFFFFFF
            new = self.merge(cur, value, mask)
            self.cnt0 = (self.cnt0 & ~(0xFFFFFFFF << sh)) | (new << sh)
            self.t0 = self.m.now()
        elif off in (0x10, 0x14):
            sh = 32 if off == 0x14 else 0
            cur = (self.cmp >> sh) & 0xFFFFFFFF
            new = self.merge(cur, value, mask)
            self.cmp = (self.cmp & ~(0xFFFFFFFF << sh)) | (new << sh)
        self._update_irq()
        self._schedule()
