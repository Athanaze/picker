# SPDX-License-Identifier: MIT
"""Timers (TIM1/TIM2 advanced, TIM3 general purpose), ADC and DMA1.

RM V2.0 chapters 9 (DMA), 10 (ADC), 12 (ADTM) and 13 (GPTM).  Event driven:
nothing runs per tick; the next counter overflow / compare match / end of
conversion is computed and scheduled exactly.
"""
from __future__ import annotations

from collections import Counter

from .base import Peripheral

# ----------------------------------------------------------------------------- timers

TIM_IRQS = {  # name: (break, update, trigger/com, capture-compare); TIM3 has one global IRQ
    "TIM1": (34, 35, 36, 37),
    "TIM2": (53, 38, 52, 51),
    "TIM3": (54, 54, 54, 54),
}


class Timer(Peripheral):
    """Up/down edge-aligned counting with prescaler, auto-reload (+ARPE preload),
    repetition counter, update/compare flags and interrupts, one-pulse mode,
    TRGO (MMS) and compare events as ADC trigger sources.

    Not modelled (warned): centre-aligned modes (counted as edge-aligned),
    slave modes / external clock, input capture, output pins, DMA requests,
    break and dead time."""

    def __init__(self, machine, base, name: str, advanced: bool):
        self.name = name
        self.advanced = advanced
        self.irq_brk, self.irq_up, self.irq_trg, self.irq_cc = TIM_IRQS[name]
        self._warned: set[str] = set()
        super().__init__(machine, base)

    def reset(self):
        self.ctlr1 = 0x2000 if self.advanced else 0
        self.ctlr2 = 0
        self.smcfgr = 0
        self.dier = 0
        self.sr = 0
        self.chctlr = [0, 0]
        self.ccer = 0
        self.psc = 0
        self.psc_a = 0
        self.arr = 0xFFFF
        self.arr_a = 0xFFFF
        self.rcr = 0
        self.rep = 0
        self.ccr = [0, 0, 0, 0]
        self.bdtr = 0
        self.dmacfgr = 0
        self.spec = 0
        self.cnt0 = 0
        self.t0 = self.m.now()
        if getattr(self, "ev", None) is not None:   # an RCC peripheral reset of a running timer
            self.ev.cancel()
        self.ev = None
        self.ocref_toggle = [0, 0, 0, 0]
        self._irq()

    def _warn(self, key, msg):
        if key not in self._warned:
            self._warned.add(key)
            self.m.warn(f"{self.name}: {msg}")

    # -- counting
    @property
    def running(self) -> bool:
        return bool(self.ctlr1 & 1)

    @property
    def down(self) -> bool:
        return bool(self.ctlr1 & 0x10) and not (self.ctlr1 & 0x60)

    def _tick(self) -> int:
        return self.m.hdiv * (self.psc_a + 1)

    def count(self) -> int:
        if not self.running:
            return self.cnt0
        ticks = (self.m.now() - self.t0) // self._tick()
        return self._advance(ticks)

    def _advance(self, ticks: int) -> int:
        """Counter value `ticks` after the anchor (no event in between by construction)."""
        if self.down:
            return (self.cnt0 - ticks) & 0xFFFF
        return (self.cnt0 + ticks) & 0xFFFF

    def _rebase(self):
        if self.running:
            tick = self._tick()
            n = (self.m.now() - self.t0) // tick
            self.cnt0 = self._advance(n)
            self.t0 += n * tick
        else:
            self.t0 = self.m.now()

    def clock_changed(self):
        self._rebase()
        self._schedule()

    def _oc_channels(self):
        for ch in range(4):
            ccs = (self.chctlr[ch >> 1] >> (8 * (ch & 1))) & 3
            if ccs == 0:
                yield ch

    def _cc_wanted(self, ch: int) -> bool:
        """A compare match must be simulated if its flag is still clear (firmware may poll it) or
        something consumes the event (interrupt, ADC trigger, TRGO).  Skipping the others keeps a
        fast free-running timer cheap."""
        if not self.sr & (2 << ch) or self.dier & (2 << ch):
            return True
        return self.m.adc.wants_timer_event(self.name, f"CC{ch + 1}") or ((self.ctlr2 >> 4) & 7) in (3, 4 + ch)

    def _next_event(self):
        """(ticks from anchor, set of kinds) for the next overflow/compare."""
        c = self.cnt0
        if self.down:
            best = [c + 1, {"ovf"}]
        else:
            to_ovf = (self.arr_a - c + 1) if c <= self.arr_a else (0x10000 - c)
            best = [to_ovf, {"ovf"}]
        for ch in self._oc_channels():
            if not self._cc_wanted(ch):
                continue
            r = self.ccr[ch]
            if self.down:
                d = c - r if r < c else None
            else:
                d = r - c if c < r <= self.arr_a else None
            if d is None or d <= 0:
                continue
            if d < best[0]:
                best = [d, {ch}]
            elif d == best[0]:
                best[1].add(ch)
        return best

    def _schedule(self):
        if self.ev is not None:
            self.ev.cancel()
            self.ev = None
        if not self.running:
            return
        if self.ctlr1 & 0x60:
            self._warn("cms", "centre-aligned mode is not modelled; counting edge-aligned up")
        if self.smcfgr & 7:
            self._warn("sms", f"slave mode SMS={self.smcfgr & 7} is not modelled")
        ticks, kinds = self._next_event()
        self.ev = self.m.schedule_at(self.t0 + ticks * self._tick(), lambda: self._fire(kinds))

    def _fire(self, kinds):
        self.ev = None
        tick = self._tick()
        n = (self.m.now() - self.t0) // tick
        self.t0 += n * tick
        if "ovf" in kinds:
            self.cnt0 = self.arr_a if self.down else 0
            self._overflow()
        else:
            self.cnt0 = self._advance(n)
        for ch in kinds:
            if ch != "ovf":
                self._compare(ch)
        self._irq()
        self._schedule()

    def _overflow(self):
        if self.advanced and self.rep:
            self.rep -= 1
            return
        self.rep = self.rcr & 0xFF
        self._update_event(from_ug=False)
        if self.ctlr1 & 8:  # OPM
            self.ctlr1 &= ~1
        for ch in range(4):
            mode = (self.chctlr[ch >> 1] >> (8 * (ch & 1) + 4)) & 7
            if mode == 6 and self.ccr[ch] > 0:  # PWM1: OCxREF rises at the update
                self._ocref_rise(ch)

    def _update_event(self, from_ug: bool):
        if self.ctlr1 & 2:  # UDIS
            return
        self.psc_a = self.psc   # prescaler and (preloaded) auto-reload take effect at the update
        self.arr_a = self.arr
        if not (from_ug and self.ctlr1 & 4):  # URS: UG does not set UIF
            self.sr |= 1
        mms = (self.ctlr2 >> 4) & 7
        if (mms == 2) or (mms == 0 and from_ug):
            self._trgo()

    def _compare(self, ch: int):
        self.sr |= 2 << ch
        self.m.adc.timer_event(self.name, f"CC{ch + 1}")
        mode = (self.chctlr[ch >> 1] >> (8 * (ch & 1) + 4)) & 7
        mms = (self.ctlr2 >> 4) & 7
        if mms == 3 and ch == 0:
            self._trgo()
        if mode in (1, 7):
            self._ocref_rise(ch)
        elif mode == 3:
            self.ocref_toggle[ch] ^= 1
            if self.ocref_toggle[ch]:
                self._ocref_rise(ch)

    def _ocref_rise(self, ch: int):
        if ((self.ctlr2 >> 4) & 7) == 4 + ch:
            self._trgo()

    def _trgo(self):
        self.m.adc.timer_event(self.name, "TRGO")

    def _irq(self):
        sr, ie = self.sr, self.dier
        up = bool(sr & ie & 1)
        cc = bool(sr & ie & 0x1E)
        trg = bool(sr & ie & 0x60)
        brk = bool(sr & ie & 0x80)
        if self.irq_up == self.irq_cc:
            self.irq(self.irq_up, up or cc or trg or brk)
        else:
            self.irq(self.irq_up, up)
            self.irq(self.irq_cc, cc)
            self.irq(self.irq_trg, trg)
            self.irq(self.irq_brk, brk)

    # -- registers
    def read32(self, off):
        if off == 0x00:
            return self.ctlr1
        if off == 0x04:
            return self.ctlr2
        if off == 0x08:
            return self.smcfgr
        if off == 0x0C:
            return self.dier
        if off == 0x10:
            return self.sr
        if off in (0x18, 0x1C):
            return self.chctlr[(off - 0x18) >> 2]
        if off == 0x20:
            return self.ccer
        if off == 0x24:
            return self.count()
        if off == 0x28:
            return self.psc
        if off == 0x2C:
            return self.arr
        if off == 0x30:
            return self.rcr
        if 0x34 <= off <= 0x40:
            return self.ccr[(off - 0x34) >> 2]
        if off == 0x44:
            return self.bdtr
        if off == 0x48:
            return self.dmacfgr
        if off == 0x50:
            return self.spec
        return 0

    def write32(self, off, value, mask):
        self._rebase()
        v = value & mask
        if off == 0x00:
            was = self.running
            self.ctlr1 = self.merge(self.ctlr1, value, mask) & 0xFFFF
            if self.running and not was:
                self.t0 = self.m.now()
                if ((self.ctlr2 >> 4) & 7) == 1:
                    self._trgo()
        elif off == 0x04:
            self.ctlr2 = self.merge(self.ctlr2, value, mask) & 0xFFFF
        elif off == 0x08:
            self.smcfgr = self.merge(self.smcfgr, value, mask) & 0xFFFF
        elif off == 0x0C:
            self.dier = self.merge(self.dier, value, mask) & 0xFFFF
            if self.dier & 0x7F00:
                self._warn("dma", "timer DMA requests are not modelled")
        elif off == 0x10:
            self.sr &= (value | ~mask) & 0xFFFF  # rc_w0
        elif off == 0x14:
            if v & 1:  # UG
                self.cnt0 = self.arr if self.down else 0
                self.rep = self.rcr & 0xFF
                self._update_event(from_ug=True)
            for ch in range(4):
                if v & (2 << ch):
                    self.sr |= 2 << ch
            if v & 0x40:
                self.sr |= 0x40
            if v & 0x80:
                self.sr |= 0x80
        elif off in (0x18, 0x1C):
            i = (off - 0x18) >> 2
            self.chctlr[i] = self.merge(self.chctlr[i], value, mask) & 0xFFFF
        elif off == 0x20:
            self.ccer = self.merge(self.ccer, value, mask) & 0xFFFF
        elif off == 0x24:
            self.cnt0 = self.merge(self.cnt0, value, mask) & 0xFFFF
            self.t0 = self.m.now()
        elif off == 0x28:
            self.psc = self.merge(self.psc, value, mask) & 0xFFFF  # takes effect at the next update event
        elif off == 0x2C:
            self.arr = self.merge(self.arr, value, mask) & 0xFFFF
            if not self.ctlr1 & 0x80:  # no preload: immediate
                self.arr_a = self.arr
        elif off == 0x30:
            self.rcr = self.merge(self.rcr, value, mask) & 0xFF
        elif 0x34 <= off <= 0x40:
            i = (off - 0x34) >> 2
            self.ccr[i] = self.merge(self.ccr[i], value, mask) & 0xFFFF
        elif off == 0x44:
            self.bdtr = self.merge(self.bdtr, value, mask) & 0xFFFF
        elif off == 0x48:
            self.dmacfgr = self.merge(self.dmacfgr, value, mask) & 0xFFFF
        elif off == 0x50:
            self.spec = self.merge(self.spec, value, mask) & 0xFFFF
        self._irq()
        self._schedule()


# ----------------------------------------------------------------------------- ADC

ADC_IRQ = 29
# EXTSEL -> trigger source (RM Table 10-1 / 10-2)
REG_TRIG = {0: ("TIM1", "TRGO"), 1: ("TIM1", "CC1"), 2: ("TIM1", "CC2"), 3: ("TIM2", "TRGO"),
            4: ("TIM2", "CC1"), 5: ("TIM3", "CC1"), 6: ("EXTI", "11")}
INJ_TRIG = {0: ("TIM1", "CC3"), 1: ("TIM1", "CC4"), 2: ("TIM2", "CC3"), 3: ("TIM2", "CC4"),
            4: ("TIM2", "CC2"), 5: ("TIM3", "CC2"), 6: ("EXTI", "15")}
# channel -> (port, pin) for the analog inputs (DS pinout)
ADC_PINS = {0: ("A", 0), 1: ("A", 1), 2: ("A", 2), 3: ("A", 3), 4: ("A", 4), 5: ("A", 5), 6: ("A", 6),
            7: ("A", 7), 8: ("B", 0), 9: ("B", 1), 10: ("C", 0), 11: ("C", 1), 12: ("C", 2), 13: ("C", 3)}


class ADC(Peripheral):
    """12-bit ADC.  Conversion time = (SMPx sampling cycles 4..11 + 13) ADCCLK,
    ADCCLK = HCLK / CLK_DIV (CTLR3).  Regular group (L, SQ1..16) with SCAN, CONT,
    DISCEN, software start (SWSTART with EXTTRIG=1 and EXTSEL=111, STM32F1-like),
    ADON re-write start, timer/EXTI external triggers, EOC flag + interrupt,
    DMA request after every regular conversion, ALIGN.  Injected group: JL,
    JSQ, JSWSTART/external trigger, JAUTO, offsets, JEOC.  The value of each
    conversion comes from Machine.analog_code(channel, t).

    Checked (model warnings): ADCCLK outside the datasheet range (DS V2.3 Table 3-23:
    3..8 MHz at VDD >= 3.2 V, 3..6 MHz below; the model uses 3..6 MHz, see fadc_max_hz), a
    conversion started less than tSTAB
    after ADON 0 -> 1 (RM 10.2.2 (1); tSTAB itself is not specified, see tstab_s), a
    channel sampled while its pin is not an analog input.

    Not modelled: analog watchdogs (warned if enabled), touch-key, TKEY
    registers, conversion abort when sequence registers change."""

    name = "ADC1"
    clock = (0x18, 9)
    fadc_min_hz = 3_000_000        # DS V2.3 Table 3-23
    # DS V2.3 Table 3-23: 8 MHz max at VDD >= 3.2 V, 6 MHz below.  The board's 3.3 V rail (XC6206, +-2 %)
    # can sit at 3.23 V, right at that boundary, so the model uses the lower limit.
    fadc_max_hz = 6_000_000
    # GUESS: tSTAB (power-up time before the first conversion, RM 10.2.2 (1)) has no value in the RM or
    # the DS (STM32F1: 1 us max).  The check flags conversions started sooner than this after ADON 0 -> 1.
    tstab_s = 10e-6
    # GUESS: powering the ADC down (ADON = 0) during a scan also rewinds the sequencer, so the next
    # trigger converts the regular group from SQ1 again ("single scan mode: performs a single
    # conversion of all selected rule group channels", RM 10.2.4; STM32F1 behaviour). The RM does
    # not say it explicitly. False = the opposite silicon behaviour: the next trigger resumes the
    # aborted sequence where it stopped (for firmware robustness tests).
    rewind_on_power_down = True

    def __init__(self, machine, base):
        # conversions per channel since the Machine was created (kept across ADC resets), for tests
        # that check which inputs the firmware samples (e.g. never the PA3/PA7/PC1 erratum pins)
        self.by_channel: Counter = Counter()
        super().__init__(machine, base)

    def reset(self):
        self.statr = 0
        self.ctlr1 = 0
        self.ctlr2 = 0
        self.samptr = [0, 0]
        self.iofr = [0, 0, 0, 0]
        self.wdhtr = 0xFFF
        self.wdltr = 0
        self.rsqr = [0, 0, 0]
        self.isqr = 0
        self.idatar = [0, 0, 0, 0]
        self.rdatar = 0
        self.ctlr3 = 3
        self.wdtr = [0x0FFF0000] * 3
        if getattr(self, "ev", None) is not None:   # an RCC peripheral reset during a conversion
            self.ev.cancel()
        self.ev = None
        self.busy = None          # ("reg"|"inj", channel, index) of the conversion in progress
        self.reg_run = False      # regular group conversions still to do
        self.reg_pos = 0          # next index in the regular sequence
        self.disc_pos = 0
        self.inj_pending = False
        self.inj_pos = 0
        self.conversions = 0
        self.adon_t = None        # device time (s) of the last ADON 0 -> 1 (power-up)
        self._warned: set[str] = set()
        self._seq_cache = None
        self._ct_cache = {}
        self._pins_checked = set()
        self._irq()

    def _warn(self, key, msg):
        if key not in self._warned:
            self._warned.add(key)
            self.m.warn(f"ADC: {msg}")

    # -- configuration helpers
    def clk_div(self) -> int:
        code = self.ctlr3 & 0x1FF
        if code == 0x101:
            return 3
        return (code & 0xF) + 1  # RM 10.3.15 table: low nibble + 1 (0x101 = /3)

    def smp_cycles(self, ch: int) -> int:
        if ch <= 9:
            code = (self.samptr[1] >> (3 * ch)) & 7
        else:
            code = (self.samptr[0] >> (3 * (ch - 10))) & 7
        return 4 + code

    def conv_time(self, ch: int) -> int:
        """In HSI cycles (cached; the cache is dropped when SAMPTR/CTLR3 or HCLK change)."""
        key = (ch, self.m.hdiv)
        t = self._ct_cache.get(key)
        if t is None:
            t = self._ct_cache[key] = (self.smp_cycles(ch) + 13) * self.clk_div() * self.m.hdiv
        return t

    def reg_seq(self) -> list[int]:
        if self._seq_cache is None:
            n = ((self.rsqr[0] >> 20) & 0xF) + 1
            self._seq_cache = [(self.rsqr[2 - (i // 6)] >> (5 * (i % 6))) & 0x1F for i in range(n)]
        return self._seq_cache

    def inj_seq(self) -> list[int]:
        jl = (self.isqr >> 20) & 3
        js = [(self.isqr >> (5 * i)) & 0x1F for i in range(4)]
        return js[3 - jl:]

    # -- triggers
    def wants_timer_event(self, tim: str, ev: str) -> bool:
        if self.ctlr2 & (1 << 20) and REG_TRIG.get((self.ctlr2 >> 17) & 7) == (tim, ev):
            return True
        if self.ctlr2 & (1 << 15) and INJ_TRIG.get((self.ctlr2 >> 12) & 7) == (tim, ev):
            return True
        return False

    def timer_event(self, tim: str, ev: str):
        if not self.ctlr2 & 1:
            return
        if self.ctlr2 & (1 << 20) and REG_TRIG.get((self.ctlr2 >> 17) & 7) == (tim, ev):
            self.start_regular(f"{tim} {ev}")
        if self.ctlr2 & (1 << 15) and INJ_TRIG.get((self.ctlr2 >> 12) & 7) == (tim, ev):
            self.start_injected()

    def start_regular(self, why: str):
        self._pins_checked.clear()  # GPIO modes may have changed since the last start
        if self.busy is not None and self.busy[0] == "reg":
            self.m.trace("adc", f"regular trigger ({why}) while converting - ignored")
            return
        self.statr |= 0x10  # STRT
        self.reg_run = True
        if self.busy is None:
            self._continue()

    def start_injected(self):
        self.statr |= 0x08  # JSTRT
        self.inj_pending = True
        self.inj_pos = 0
        if self.busy is None:
            self._continue()

    def _continue(self):
        """Start the next conversion if one is due: injected first, then regular."""
        if self.ctlr1 & (1 << 23 | 1 << 22):
            self._warn("awd", "analog watchdog enabled - not modelled")
        if self.inj_pending:
            ch = self.inj_seq()[self.inj_pos]
            self.busy = ("inj", ch, self.inj_pos)
        elif self.reg_run:
            seq = self.reg_seq()
            if self.reg_pos >= len(seq):
                self.reg_pos = 0
            ch = seq[self.reg_pos]
            self.busy = ("reg", ch, self.reg_pos)
        else:
            self.busy = None
            return
        self._check_pin(ch)
        self._check_timing()
        self.ev = self.m.schedule_at(self.m.now() + self.conv_time(ch), self._done)

    def _check_timing(self):
        m = self.m
        fadc = m.hclk / self.clk_div()
        if not self.fadc_min_hz <= fadc <= self.fadc_max_hz:
            self._warn(f"fadc{fadc:.0f}", f"conversion with ADCCLK = {fadc / 1e6:.3f} MHz (HCLK {m.hclk / 1e6:.0f} MHz "
                                          f"/ {self.clk_div()}), outside {self.fadc_min_hz / 1e6:.0f}.."
                                          f"{self.fadc_max_hz / 1e6:.0f} MHz (DS Table 3-23)")
        if self.adon_t is not None:
            dt = m.seconds - self.adon_t
            if dt < self.tstab_s:
                self._warn("tstab", f"conversion started {dt * 1e6:.1f} us after ADON 0 -> 1; the ADC needs tSTAB "
                                    f"to power up first (RM 10.2.2; the model assumes {self.tstab_s * 1e6:.0f} us, GUESS)")

    def _check_pin(self, ch):
        if ch in self._pins_checked:
            return
        self._pins_checked.add(ch)
        if ch in ADC_PINS:
            port, pin = ADC_PINS[ch]
            g = self.m.gpio[port]
            if g.pin_cfg(pin) != 0:
                self._warn(f"pin{ch}", f"channel {ch} sampled while P{port}{pin} is not in analog-input mode "
                                       f"(cfg nibble {g.pin_cfg(pin):#x})")

    def _done(self):
        self.ev = None
        kind, ch, idx = self.busy
        self.busy = None
        code = self.m.analog_code(ch) & 0xFFF
        self.conversions += 1
        self.by_channel[ch] += 1
        if kind == "inj":
            # GUESS: result k of the injected sequence goes to IDATAR(k+1), offset IOFR(k+1)
            self.idatar[idx] = (code - self.iofr[idx]) & 0xFFFF
            self.inj_pos += 1
            if self.inj_pos >= len(self.inj_seq()):
                self.inj_pending = False
                self.statr |= 0x06  # JEOC + EOC
            self._irq()
            self._continue()
            return
        # regular conversion
        self.rdatar = (code << 4) if self.ctlr2 & (1 << 11) else code
        # GUESS: EOC is set after every regular conversion (STM32F1 behaviour).  RM 10.3.1 says "end of
        # rule or injection channel group conversion", but RM 10.2.2 (4) ties the DMA request, made per
        # conversion, to EOC being set; the scan + DMA data path does not depend on the choice.
        self.statr |= 0x02  # EOC
        self._irq()
        if self.ctlr2 & (1 << 8):  # DMA request
            self.m.dma.request(1)
        seq_len = len(self.reg_seq())
        self.reg_pos = idx + 1
        scan = self.ctlr1 & (1 << 8)
        if self.ctlr1 & (1 << 11):  # DISCEN: short sequences of DISCNUM+1 conversions per trigger
            self.disc_pos += 1
            n = ((self.ctlr1 >> 13) & 7) + 1
            if self.disc_pos < n and self.reg_pos < seq_len:
                self.reg_run = True
            else:
                self.disc_pos = 0
                self.reg_run = False
                if self.reg_pos >= seq_len:
                    self.reg_pos = 0
        elif scan and self.reg_pos < seq_len:
            self.reg_run = True
        else:
            self.reg_pos = 0
            self.reg_run = bool(self.ctlr2 & 2)  # CONT: start a new round at once
            if not self.reg_run and self.ctlr1 & (1 << 10) and self.isqr:  # JAUTO
                self.inj_pending = True
                self.inj_pos = 0
        self._continue()

    def _irq(self):
        pend = (self.ctlr1 & (1 << 5) and self.statr & 2) or (self.ctlr1 & (1 << 7) and self.statr & 4)
        self.irq(ADC_IRQ, bool(pend))

    # -- registers
    def read32(self, off):
        if off == 0x00:
            return self.statr
        if off == 0x04:
            return self.ctlr1
        if off == 0x08:
            return self.ctlr2
        if off in (0x0C, 0x10):
            return self.samptr[(off - 0x0C) >> 2]
        if 0x14 <= off <= 0x20:
            return self.iofr[(off - 0x14) >> 2]
        if off == 0x24:
            return self.wdhtr
        if off == 0x28:
            return self.wdltr
        if 0x2C <= off <= 0x34:
            return self.rsqr[(off - 0x2C) >> 2]
        if off == 0x38:
            return self.isqr
        if 0x3C <= off <= 0x48:
            return self.idatar[(off - 0x3C) >> 2]
        if off == 0x4C:
            self.statr &= ~0x02  # reading the regular data clears EOC
            self._irq()
            return self.rdatar
        if off == 0x50:
            return self.ctlr3
        if 0x54 <= off <= 0x5C:
            return self.wdtr[(off - 0x54) >> 2]
        return 0

    def write32(self, off, value, mask):
        v = value & mask
        if off == 0x00:
            self.statr &= (value | ~mask) & 0x1F  # write 0 clears
            self._irq()
        elif off == 0x04:
            self.ctlr1 = self.merge(self.ctlr1, value, mask)
            self._irq()
        elif off == 0x08:
            old = self.ctlr2
            new = self.merge(old, value, mask)
            if new & 0x0C:  # RSTCAL/CAL: present in the WCH SDK, not in the RM - complete at once
                self._warn("cal", "calibration bits written (not in RM V2.0) - completing immediately")
                new &= ~0x0C
            swstart = new & (1 << 22)
            jswstart = new & (1 << 21)
            self.ctlr2 = new & ~((1 << 22) | (1 << 21))
            if new & 1 and not old & 1:
                self.adon_t = self.m.seconds
            if not new & 1:
                if self.ev:
                    self.ev.cancel()
                    self.ev = None
                self.busy = None
                self.reg_run = False
                if self.rewind_on_power_down:
                    self.reg_pos = self.disc_pos = self.inj_pos = 0
                    self.inj_pending = False
            elif old & 1 and (mask & 1) and (v & 1) and ((new ^ old) & ~0x00600001) == 0 and not swstart and not jswstart:
                self.start_regular("ADON")
            if swstart:
                if new & 1 and new & (1 << 20) and ((new >> 17) & 7) == 7:
                    self.start_regular("SWSTART")
                else:
                    self._warn("swstart", "SWSTART written without ADON=1, EXTTRIG=1 and EXTSEL=111 - "
                                          "ignored (STM32F1-like behaviour, GUESS)")
            if jswstart:
                if new & 1 and new & (1 << 15) and ((new >> 12) & 7) == 7:
                    self.start_injected()
                else:
                    self._warn("jswstart", "JSWSTART written without JEXTTRIG=1/JEXTSEL=111 - ignored (GUESS)")
        elif off in (0x0C, 0x10):
            i = (off - 0x0C) >> 2
            self.samptr[i] = self.merge(self.samptr[i], value, mask)
            self._ct_cache = {}
        elif 0x14 <= off <= 0x20:
            i = (off - 0x14) >> 2
            self.iofr[i] = self.merge(self.iofr[i], value, mask) & 0xFFF
        elif off == 0x24:
            self.wdhtr = self.merge(self.wdhtr, value, mask) & 0xFFF
        elif off == 0x28:
            self.wdltr = self.merge(self.wdltr, value, mask) & 0xFFF
        elif 0x2C <= off <= 0x34:
            i = (off - 0x2C) >> 2
            self.rsqr[i] = self.merge(self.rsqr[i], value, mask)
            self._seq_cache = None
        elif off == 0x38:
            self.isqr = self.merge(self.isqr, value, mask)
        elif off == 0x50:
            self.ctlr3 = self.merge(self.ctlr3, value, mask)
            self._ct_cache = {}
        elif 0x54 <= off <= 0x5C:
            i = (off - 0x54) >> 2
            self.wdtr[i] = self.merge(self.wdtr[i], value, mask)


# ----------------------------------------------------------------------------- DMA

DMA_IRQS = {1: 22, 2: 23, 3: 24, 4: 25, 5: 26, 6: 27, 7: 28, 8: 44}
_CH_OFF = {1: 0x08, 2: 0x1C, 3: 0x30, 4: 0x44, 5: 0x58, 6: 0x6C, 7: 0x80, 8: 0x94}


class DMAChannel:
    def __init__(self):
        self.cfgr = 0
        self.cntr = 0
        self.cntr_init = 0
        self.paddr = 0
        self.maddr = 0
        self.cur_p = 0
        self.cur_m = 0
        self.transfers = 0


class DMA(Peripheral):
    """DMA1, 8 channels.  A peripheral request moves one data item instantly
    (bus timing not modelled); memory-to-memory runs to completion when enabled."""

    name = "DMA1"
    clock = (0x14, 0)

    def reset(self):
        self.ch = {i: DMAChannel() for i in range(1, 9)}
        self.intfr = 0
        for i in range(1, 9):
            self.irq(DMA_IRQS[i], False)

    def _irq(self, n):
        c = self.ch[n]
        f = (self.intfr >> (4 * (n - 1))) & 0xF
        pend = (c.cfgr & 2 and f & 2) or (c.cfgr & 4 and f & 4) or (c.cfgr & 8 and f & 8)
        self.irq(DMA_IRQS[n], bool(pend))

    def _flag(self, n, bit):
        self.intfr |= (bit | 1) << (4 * (n - 1))

    def request(self, n: int) -> bool:
        c = self.ch[n]
        if not c.cfgr & 1 or c.cntr == 0:
            self.m.trace("dma", f"DMA ch{n}: request dropped (EN={c.cfgr & 1}, CNTR={c.cntr})")
            return False
        self._transfer(n)
        return True

    def _transfer(self, n: int):
        c = self.ch[n]
        psize = 1 << ((c.cfgr >> 8) & 3)
        msize = 1 << ((c.cfgr >> 10) & 3)
        if c.cfgr & 0x10:  # DIR: memory -> peripheral
            val = self.m.bus_read(c.cur_m, msize)
            self.m.bus_write(c.cur_p, psize, val & ((1 << (8 * psize)) - 1))
        else:
            val = self.m.bus_read(c.cur_p, psize)
            self.m.bus_write(c.cur_m, msize, val & ((1 << (8 * msize)) - 1))
        if c.cfgr & 0x40:
            c.cur_p += psize
        if c.cfgr & 0x80:
            c.cur_m += msize
        c.cntr -= 1
        c.transfers += 1
        if c.cntr == c.cntr_init // 2:
            self._flag(n, 4)  # HTIF
        if c.cntr == 0:
            self._flag(n, 2)  # TCIF
            if c.cfgr & 0x20 and not c.cfgr & 0x4000:  # circular
                c.cntr = c.cntr_init
                c.cur_p = c.paddr
                c.cur_m = c.maddr
        self._irq(n)

    def read32(self, off):
        if off == 0x00:
            return self.intfr
        if off == 0x04:
            return 0
        for n, base in _CH_OFF.items():
            if base <= off < base + 16:
                c = self.ch[n]
                return [c.cfgr, c.cntr, c.paddr, c.maddr][(off - base) >> 2]
        return 0

    def write32(self, off, value, mask):
        v = value & mask
        if off == 0x04:
            for n in range(1, 9):
                f = (v >> (4 * (n - 1))) & 0xF
                if f & 1:
                    f = 0xF
                self.intfr &= ~(f << (4 * (n - 1)))
                self._irq(n)
            return
        for n, base in _CH_OFF.items():
            if base <= off < base + 16:
                c = self.ch[n]
                r = (off - base) >> 2
                if r == 0:
                    was = c.cfgr & 1
                    c.cfgr = self.merge(c.cfgr, value, mask) & 0x7FFF
                    if c.cfgr & 1 and not was:
                        c.cur_p, c.cur_m = c.paddr, c.maddr
                        c.cntr_init = c.cntr
                        if c.cfgr & 0x4000:  # memory to memory
                            while c.cntr:
                                self._transfer(n)
                    self._irq(n)
                elif c.cfgr & 1:
                    self.m.warn(f"DMA ch{n}: write to CNTR/PADDR/MADDR while enabled ignored")
                elif r == 1:
                    c.cntr = self.merge(c.cntr, value, mask) & 0xFFFF
                    c.cntr_init = c.cntr
                elif r == 2:
                    c.paddr = self.merge(c.paddr, value, mask)
                elif r == 3:
                    c.maddr = self.merge(c.maddr, value, mask)
                return
