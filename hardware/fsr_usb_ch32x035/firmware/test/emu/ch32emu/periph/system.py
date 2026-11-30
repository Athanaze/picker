# SPDX-License-Identifier: MIT
"""System peripherals: RCC, FLASH interface, ESIG/vendor bytes, option bytes, PWR, IWDG, EXTI."""
from __future__ import annotations

from .base import Peripheral

FLASH_KEY1 = 0x45670123
FLASH_KEY2 = 0xCDEF89AB


class RCC(Peripheral):
    """RM chapter 3.  Clock tree: HSI 48 MHz -> HPRE -> HCLK (CPU, all buses, timers)."""

    name = "RCC"
    HPRE_DIV = [1, 2, 3, 4, 5, 6, 7, 8, 2, 4, 8, 16, 32, 64, 128, 256]

    def __init__(self, machine, base):
        self.reset_flags = 1 << 27  # PORRSTF
        super().__init__(machine, base)

    def reset(self):
        self.regs = {
            0x00: 0x00008083,   # HSION, HSIRDY, HSITRIM=16; HSICAL (0x80) is a GUESS (factory value)
            0x04: 0x00000050,   # HPRE = /6 -> 8 MHz after reset
            0x0C: 0, 0x10: 0,
            0x14: 0x00021004,   # USBPD, USBFS, SRAM clocks on
            0x18: 0, 0x1C: 0,
            0x24: self.reset_flags,
            0x28: 0,
        }

    def hdiv(self) -> int:
        return self.HPRE_DIV[(self.regs[0x04] >> 4) & 0xF]

    def read32(self, off):
        if off == 0x00:
            v = self.regs[0x00]
            return (v & ~2) | ((v & 1) << 1)  # HSIRDY follows HSION
        return self.regs.get(off, 0)

    def write32(self, off, value, mask):
        if off == 0x00:
            self.regs[0] = self.merge(self.regs[0], value, mask & 0x000000F9)
            if not self.regs[0] & 1:
                self.m.warn("RCC: HSI switched off - the CPU would stop; ignored")
                self.regs[0] |= 1
        elif off == 0x04:
            old = self.hdiv()
            self.regs[4] = self.merge(self.regs[4], value, mask & 0x070000F0)
            if self.hdiv() != old:
                self.m.set_hdiv(self.hdiv())
        elif off == 0x24:
            v = self.merge(self.regs[0x24], value, mask)
            if v & (1 << 24):  # RMVF
                v = 0
            self.regs[0x24] = v & 0xFC000000
        elif off in (0x0C, 0x10, 0x28):
            old = self.regs.get(off, 0)
            new = self.merge(old, value, mask)
            self.regs[off] = new
            rising = new & ~old
            if rising:
                self.m.peripheral_reset_request(off, rising)
        else:
            super().write32(off, value, mask)

    def clock_enabled(self, reg_off: int, bit: int) -> bool:
        return bool(self.regs.get(reg_off, 0) >> bit & 1)


class Flash(Peripheral):
    """Flash interface registers (RM 20.3).  Programming/erase is NOT modelled
    (logged); the BOOT_MODE path used to jump into the ROM ISP bootloader is.

    FLASH_ACTLR.LATENCY is checked against HCLK whenever either changes (RM 20.3.1:
    00 = 0 wait up to 12 MHz, 01 = 1 wait up to 24 MHz, 10 = 3 waits up to 48 MHz,
    11 invalid): firmware that raises the clock before the wait states would run here
    and crash on silicon, so that is a model warning."""

    name = "FLASH"
    LATENCY_MAX_HCLK = {0: 12_000_000, 1: 24_000_000, 2: 48_000_000}

    def reset(self):
        self.actlr = 0
        self.ctlr = 0x8080          # LOCK, FLOCK
        # STATR as seen by user code: BOOT_LOCK=1, BOOT_STATUS=0 (running from user flash), BOOT_AVA=1.
        # GUESS: RM reset value is 0xB000 (BOOT_STATUS=1, as when the ROM runs first).
        self.statr = 0x9000
        self.keyseq = 0
        self.bootkeyseq = 0
        self.modekeyseq = 0
        self.addr = 0
        self.obr = 0x03FFFFFC & 0xFFFF  # GUESS: RDPRT=0, user option byte defaults
        self.wpr = 0xFFFFFFFF

    @property
    def boot_mode(self) -> bool:
        return bool(self.statr & (1 << 14))

    def check_latency(self):
        lat = self.actlr & 3
        hclk = self.m.hclk
        limit = self.LATENCY_MAX_HCLK.get(lat)
        if limit is None:
            self.m.warn(f"FLASH: ACTLR.LATENCY = 11 is invalid (RM 20.3.1), HCLK {hclk / 1e6:.0f} MHz")
        elif hclk > limit + 1:
            self.m.warn(f"FLASH: HCLK {hclk / 1e6:.0f} MHz with ACTLR.LATENCY = {lat:02b} (allowed up to "
                        f"{limit / 1e6:.0f} MHz, RM 20.3.1): flash reads would fail on the chip - set the "
                        f"wait states before raising the clock")

    def read32(self, off):
        return {0x00: self.actlr, 0x0C: self.statr, 0x10: self.ctlr, 0x14: self.addr,
                0x1C: self.obr, 0x20: self.wpr}.get(off, 0)

    def write32(self, off, value, mask):
        v = value & mask
        if off == 0x00:
            self.actlr = self.merge(self.actlr, value, mask) & 3
            self.check_latency()
        elif off == 0x04:  # KEYR
            if self.keyseq == 0 and v == FLASH_KEY1:
                self.keyseq = 1
            elif self.keyseq == 1 and v == FLASH_KEY2:
                self.keyseq = 0
                self.ctlr &= ~0x80
            else:
                self.keyseq = 0
        elif off == 0x24:  # MODEKEYR (fast programming unlock)
            if self.modekeyseq == 0 and v == FLASH_KEY1:
                self.modekeyseq = 1
            elif self.modekeyseq == 1 and v == FLASH_KEY2:
                self.modekeyseq = 0
                self.ctlr &= ~0x8000
            else:
                self.modekeyseq = 0
        elif off == 0x28:  # BOOT_MODEKEYR
            if self.bootkeyseq == 0 and v == FLASH_KEY1:
                self.bootkeyseq = 1
            elif self.bootkeyseq == 1 and v == FLASH_KEY2:
                self.bootkeyseq = 0
                if self.ctlr & 0x80:
                    # GUESS: silicon may ignore BOOT_MODEKEYR while the FPEC is locked; WCH's
                    # SystemReset_StartMode() writes FLASH_KEYR first.  The model accepts it but warns.
                    self.m.warn("FLASH: BOOT_MODEKEYR unlock while FLASH_CTLR.LOCK = 1 (FLASH_KEYR not "
                                "written first, as WCH's SystemReset_StartMode does) - may not work on the chip")
                self.statr &= ~(1 << 15)  # BOOT_LOCK = 0
            else:
                self.bootkeyseq = 0
        elif off == 0x0C:  # STATR
            new = self.merge(self.statr, value, mask)
            if not self.statr & (1 << 15):  # unlocked: BOOT_MODE and BOOT_LOCK writable
                self.statr = (self.statr & ~0xC000) | (new & 0xC000)
                if self.boot_mode:
                    self.m.info("FLASH: STATR.BOOT_MODE set (next software reset enters the ROM bootloader)")
            elif (new ^ self.statr) & 0x4000:
                self.m.warn("FLASH: write to STATR.BOOT_MODE ignored, BOOT_LOCK is set")
            self.statr &= ~(v & 0x30)  # EOP, WRPRTERR are write-1-to-clear
        elif off == 0x10:  # CTLR
            new = self.merge(self.ctlr, value, mask)
            relock = new & 0x8080 & ~self.ctlr
            ops = new & 0x00071F77  # PG/PER/MER/OBPG/OBER/STRT/page/fast ops
            self.ctlr = (self.ctlr & 0x8080) | relock | (new & ~0x8080)
            if ops:
                self.m.warn(f"FLASH: program/erase operation CTLR={new:#x} requested - not modelled, ignored")
                self.ctlr &= ~0x40  # STRT self-clears
        elif off == 0x14:
            self.addr = self.merge(self.addr, value, mask)
        else:
            self.m.warn(f"FLASH: write to {off:#x} ignored")


class VendorBytes(Peripheral):
    """0x1FFFF000-0x1FFFFFFF: chip ID, ESIG (flash size, 96-bit UID) and option bytes (read-only)."""

    name = "ESIG/OB"
    size = 0x1000

    def __init__(self, machine, base, uid: bytes, flash_kb: int, chip_id: int, option_bytes: dict):
        self.uid = uid
        self.flash_kb = flash_kb
        self.chip_id = chip_id
        self.ob = option_bytes
        super().__init__(machine, base)

    def image(self) -> bytearray:
        b = bytearray(b"\xff" * 0x1000)
        b[0x704:0x708] = self.chip_id.to_bytes(4, "little")  # WCH SDK DBGMCU_GetCHIPID(); not in the RM
        b[0x7E0:0x7E2] = self.flash_kb.to_bytes(2, "little")  # ESIG_FLACAP (KB)
        b[0x7E8:0x7F4] = self.uid  # ESIG_UNIID1..3
        for addr, val in self.ob.items():  # option bytes: value + complement per half-word
            o = addr - 0x1FFFF000
            b[o] = val & 0xFF
            b[o + 1] = (~val) & 0xFF
        return b

    def reset(self):
        self._img = self.image()

    def read(self, off, size):
        return int.from_bytes(self._img[off:off + size], "little")

    def write(self, off, size, value):
        self.m.fault(f"write to read-only system area {self.base + off:#010x}")


class PWR(Peripheral):
    name = "PWR"

    def reset(self):
        self.regs = {0x00: 0x00000400, 0x04: 0}


class IWDG(Peripheral):
    """Independent watchdog (RM ch. 5): clock HSI/1024 (~46.9 kHz) / prescaler, 12-bit down counter.
    Prescaler (RM 5.3.2, IWDG_PSCR): PR 000 = /4, 001 = /8, ... 110 = /256, 111 = /256."""

    name = "IWDG"

    def reset(self):
        self.enabled = False
        self.unlocked = False
        self.pr = 0
        self.rlr = 0xFFF
        self.ev = None
        self.deadline = None
        self.kicks = 0

    def _timeout(self) -> int:
        div = 4 << min(self.pr, 6)  # RM 5.3.2: /4, /8, /16, /32, /64, /128, /256, /256
        return (self.rlr + 1) * div * 1024  # in HSI cycles (IWDG clock = HSI / 1024)

    def _arm(self):
        # kicks are frequent: move the deadline and keep one pending event (re-armed lazily)
        self.kicks += 1
        self.deadline = self.m.now() + self._timeout()
        if self.ev is None:
            self.ev = self.m.schedule_at(self.deadline, self._expire)

    def _expire(self):
        self.ev = None
        if self.deadline is not None and self.m.now() < self.deadline:
            self.ev = self.m.schedule_at(self.deadline, self._expire)
            return
        self.m.request_reset("independent watchdog", flag_bit=29)

    def read32(self, off):
        return {0x04: self.pr, 0x08: self.rlr, 0x0C: 0}.get(off, 0)

    def write32(self, off, value, mask):
        v = value & mask & 0xFFFF
        if off == 0x00:
            if v == 0x5555:
                self.unlocked = True
            elif v == 0xAAAA:
                self.unlocked = False
                if self.enabled:
                    self._arm()
            elif v == 0xCCCC:
                if not self.enabled:
                    self.m.info("IWDG started")
                self.enabled = True
                self._arm()
        elif off == 0x04 and self.unlocked:
            self.pr = v & 7
        elif off == 0x08 and self.unlocked:
            self.rlr = v & 0xFFF


class EXTI(Peripheral):
    """EXTI (RM 7.4): registers, software interrupt/event, and edges from GPIO inputs."""

    name = "EXTI"
    # line -> PFIC IRQ
    @staticmethod
    def irq_of(line: int) -> int | None:
        if line <= 7:
            return 20
        if line <= 15:
            return 40
        if line <= 25:
            return 41
        if line == 26:
            return 17  # PVD
        if line == 27:
            return 21  # AWU
        if line == 28:
            return 46  # USB wake-up
        if line == 29:
            return 50  # USBPD wake-up
        return None

    def reset(self):
        self.regs = {0x00: 0, 0x04: 0, 0x08: 0, 0x0C: 0, 0x10: 0, 0x14: 0}
        for irq in (20, 40, 41, 17, 21, 46, 50):
            self.irq(irq, False)

    def _update(self):
        pend = self.regs[0x14] & self.regs[0x00]
        for irq in (20, 40, 41, 17, 21, 46, 50):
            lvl = any(pend >> ln & 1 for ln in range(30) if self.irq_of(ln) == irq)
            self.irq(irq, lvl)

    def edge(self, line: int, rising: bool):
        sel = self.regs[0x08] if rising else self.regs[0x0C]
        if sel >> line & 1:
            self.regs[0x14] |= 1 << line
            self._update()

    def read32(self, off):
        return self.regs.get(off, 0)

    def write32(self, off, value, mask):
        v = value & mask
        if off == 0x14:
            self.regs[0x14] &= ~v
        elif off == 0x10:
            self.regs[0x14] |= v & self.regs[0x00]
            self.regs[0x10] = 0
        elif off in self.regs:
            self.regs[off] = self.merge(self.regs[off], value, mask)
        self._update()


class CoreDebug(Peripheral):
    """0xE0000000 page: WCH SDI debug-print data registers (DEBUG_DATA0/1 at +0x380/+0x384).

    The SDK's SDI printf writes up to 7 characters per transfer and waits for the
    debugger to clear DATA0.  We capture the characters and clear immediately."""

    name = "CoreDebug"
    size = 0x1000

    def reset(self):
        self.regs = {}
        self.text = bytearray()

    def write32(self, off, value, mask):
        if off == 0x380:
            n = value & 0xFF
            data1 = self.regs.get(0x384, 0)
            raw = ((value >> 8) & 0xFFFFFF).to_bytes(3, "little") + data1.to_bytes(4, "little")
            if 0 < n <= 7:
                self.text += raw[:n]
                self.m.on_debug_text(raw[:n])
            self.regs[0x380] = 0
        else:
            super().write32(off, value, mask)
