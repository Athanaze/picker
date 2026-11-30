# SPDX-License-Identifier: MIT
"""The virtual CH32X035: memory map, bus, peripherals, scheduler and time.

Time model
----------
* The time base is the HSI oscillator: `t` counts HSI cycles of the nominal
  48 MHz (device time).  HCLK = HSI / HPRE; one instruction = `cpi` HCLK cycles
  (default 1).  Real QingKe V4C needs more cycles for flash wait states (3 at
  48 MHz, RM 20.3.1), loads, branches and divides, so with cpi = 1 firmware runs
  *faster* here than on silicon; `Machine(cpi=3)` gives a pessimistic run for a
  timing-margin check.  Peripheral clocks (timers, SysTick, ADC) do not depend
  on `cpi`.
* Peripherals never tick: every overflow, compare match, end of conversion or
  USB host action is an event scheduled at an exact time.  The CPU runs until
  the next event, then the event runs, then pending interrupts are taken.
* The scripted USB host lives in "host time".  With `hsi_error_ppm` != 0 the
  device clock runs fast/slow against the host (the CH32X035 has no crystal,
  HSI +-1.7 % worst case), so firmware timestamps drift against host time just
  like on the real board.
"""
from __future__ import annotations

import ctypes
import heapq
import itertools
import os
import random
import struct
import sys
from dataclasses import dataclass, field

from unicorn import UC_HOOK_CODE, UC_PROT_ALL, UC_PROT_EXEC, UC_PROT_READ

from .cpu import Cpu
from .elf import ElfFile
from .periph.analog import ADC, DMA, Timer
from .periph.base import StubPeripheral
from .periph.core import PFIC, SysTick
from .periph.io import AFIO, GPIO, USART
from .periph.system import EXTI, IWDG, PWR, RCC, CoreDebug, Flash, VendorBytes
from .periph.usbfs import USBFS

HSI_HZ = 48_000_000
FLASH_BASE = 0x08000000
FLASH_MAP = 0x10000          # 64 KB window (62 KB user flash + reserved)
SRAM_BASE = 0x20000000
SRAM_SIZE = 20 * 1024
BOOTROM_BASE = 0x1FFF0000
VENDOR_BASE = 0x1FFFF000
PERIPH_BASE = 0x40000000
PERIPH_SIZE = 0x28000
CORE_BASE = 0xE0000000
CORE_SIZE = 0x10000

CHIP_ID_F7P6 = 0x03570600     # value matched by the WCH SDK for "CH32X035F7P" (GPIO_IPD_Unused)

# option bytes, each followed by its complement (RM Tables 20-3/20-4, reset values): RDPR = 0xA5 (not
# read-protected); USER: RST_MODE = 11 (PC3 is GPIO), STANDBY_RST = STOP_RST = 1, IWDG_SW = 1, the
# reserved bits [7:5] read as 1 (GUESS); Data0/1 = 0xFF; WRPR0-3 = 0xFF (no write protection).
DEFAULT_OPTION_BYTES = {0x1FFFF800: 0xA5, 0x1FFFF802: 0xFF, 0x1FFFF804: 0xFF, 0x1FFFF806: 0xFF,
                        0x1FFFF808: 0xFF, 0x1FFFF80A: 0xFF, 0x1FFFF80C: 0xFF, 0x1FFFF80E: 0xFF}


class EmuFault(Exception):
    """The firmware did something that faults on the real chip (or that we refuse to guess)."""


@dataclass(order=True)
class _Event:
    t: int
    seq: int
    fn: object = field(compare=False)
    alive: bool = field(default=True, compare=False)
    host: bool = field(default=False, compare=False)

    def cancel(self):
        self.alive = False


class Process:
    """A cooperative host-side task: a generator yielding delays in host seconds."""

    def __init__(self, gen, name):
        self.gen = gen
        self.name = name
        self.done = False
        self.result = None
        self.error: BaseException | None = None


class Machine:
    def __init__(self, elf: str | None = None, *, uid: bytes | None = None, flash_kb: int = 62,
                 hsi_error_ppm: float = 0.0, stop_on_fault: bool = True, verbose: bool = False,
                 trace: set | None = None, max_chunk: int = 200_000, quiet_warnings: bool = False,
                 seed: int = 1, bootloader_exit_after: float | None = None, cpi: int = 1):
        self.verbose = verbose
        self.trace_cats = set(trace or ())
        self.quiet_warnings = quiet_warnings
        self.stop_on_fault = stop_on_fault
        self.max_chunk = max_chunk
        self.hsi_error_ppm = hsi_error_ppm
        # The ROM ISP bootloader is not emulated.  If set, it "times out" after this many seconds and
        # starts the application again (the real ROM does so after ~3-5 s without a flasher [community
        # reports]); None = stay in the bootloader until power_on().
        self.bootloader_exit_after = bootloader_exit_after
        self.rng = random.Random(seed)
        self._sram_rng = random.Random(seed * 7919 + 17)   # power-on SRAM contents (separate stream)
        if int(cpi) != cpi or cpi < 1:
            raise ValueError("cpi must be a whole number >= 1")
        self.cpi = int(cpi)
        self.log: list[tuple[float, str, str]] = []
        self.faults: list[str] = []
        self.warnings: list[str] = []
        self._warned_once: set[str] = set()
        self.uart_text: dict[int, bytearray] = {1: bytearray(), 2: bytearray(), 3: bytearray(), 4: bytearray()}
        self.state = "running"      # running | bootloader | halted
        self.resets: list[tuple[float, str]] = []
        self.elf: ElfFile | None = None

        # time
        self._t = 0
        self._cnt_mark = 0
        self._chunk_end = 0
        self.hdiv = 6
        self._insn_t = 6 * self.cpi   # HSI cycles per instruction = hdiv * cpi
        self._events: list[_Event] = []
        self._seq = itertools.count()
        self._reset_request: tuple[str, int] | None = None
        self._clocked = []

        # CPU and memory
        self.cpu = Cpu(self)
        uc = self.cpu.uc
        self._flash = ctypes.create_string_buffer(b"\xff" * FLASH_MAP, FLASH_MAP)
        uc.mem_map_ptr(0x00000000, FLASH_MAP, UC_PROT_READ | UC_PROT_EXEC, ctypes.addressof(self._flash))
        uc.mem_map_ptr(FLASH_BASE, FLASH_MAP, UC_PROT_READ | UC_PROT_EXEC, ctypes.addressof(self._flash))
        uc.mem_map(SRAM_BASE, SRAM_SIZE, UC_PROT_ALL)
        uc.mem_map(BOOTROM_BASE, 0x1000, UC_PROT_READ | UC_PROT_EXEC)
        uc.mem_write(BOOTROM_BASE, b"\x6f\x00\x00\x00" * 0x400)  # `j .` - the ROM itself is not emulated
        uc.hook_add(UC_HOOK_CODE, self._on_bootrom_exec, begin=BOOTROM_BASE, end=BOOTROM_BASE + 0xFFF)

        # peripherals
        self.uid = uid if uid is not None else bytes(range(0x30, 0x3C))
        self.flash_kb = flash_kb
        self.pfic = PFIC(self, 0xE000E000)
        self.rcc = RCC(self, 0x40021000)
        self.systick = SysTick(self, 0xE000F000)
        self.flashif = Flash(self, 0x40022000)
        self.vendor = VendorBytes(self, VENDOR_BASE, self.uid, flash_kb, CHIP_ID_F7P6, DEFAULT_OPTION_BYTES)
        self.afio = AFIO(self, 0x40010000)
        self.exti = EXTI(self, 0x40010400)
        self.gpio = {p: GPIO(self, b, p) for p, b in (("A", 0x40010800), ("B", 0x40010C00), ("C", 0x40011000))}
        self.dma = DMA(self, 0x40020000)
        self.adc = ADC(self, 0x40012400)
        self.tim1 = Timer(self, 0x40012C00, "TIM1", advanced=True)
        self.tim2 = Timer(self, 0x40000000, "TIM2", advanced=True)
        self.tim3 = Timer(self, 0x40000400, "TIM3", advanced=False)
        self.usart = {1: USART(self, 0x40013800, 1, 32), 2: USART(self, 0x40004400, 2, 39),
                      3: USART(self, 0x40004800, 3, 42), 4: USART(self, 0x40004C00, 4, 43)}
        self.usbfs = USBFS(self, 0x40023400)
        self.pwr = PWR(self, 0x40007000)
        self.iwdg = IWDG(self, 0x40003000)
        self.coredebug = CoreDebug(self, CORE_BASE)
        stubs = [StubPeripheral(self, 0x40002C00, "WWDG"), StubPeripheral(self, 0x40005400, "I2C1"),
                 StubPeripheral(self, 0x40013000, "SPI1"), StubPeripheral(self, 0x40026000, "OPA/CMP"),
                 StubPeripheral(self, 0x40026400, "AWU"), StubPeripheral(self, 0x40026C00, "PIOC"),
                 StubPeripheral(self, 0x40027000, "USBPD")]
        self._clocked = [self.systick, self.tim1, self.tim2, self.tim3]
        self.peripherals = ([self.pfic, self.systick, self.rcc, self.flashif, self.afio, self.exti, self.dma,
                             self.adc, self.tim1, self.tim2, self.tim3, self.usbfs, self.pwr, self.iwdg,
                             self.coredebug] + list(self.gpio.values()) + list(self.usart.values()) + stubs)
        self._pages: dict[int, object] = {}
        for p in self.peripherals:
            for a in range(p.base, p.base + p.size, 0x400):
                self._pages[a >> 10] = p
        self._clock_bits = {"GPIOA": (0x18, 2), "GPIOB": (0x18, 3), "GPIOC": (0x18, 4), "AFIO": (0x18, 0),
                            "ADC1": (0x18, 9), "TIM1": (0x18, 11), "SPI1": (0x18, 12), "USART1": (0x18, 14),
                            "TIM2": (0x1C, 0), "TIM3": (0x1C, 1), "WWDG": (0x1C, 11), "USART2": (0x1C, 17),
                            "USART3": (0x1C, 18), "USART4": (0x1C, 19), "I2C1": (0x1C, 21), "PWR": (0x1C, 28),
                            "DMA1": (0x14, 0), "USBFS": (0x14, 12), "USBPD": (0x14, 17)}
        self._cb_keep = []
        self._cb_exc: BaseException | None = None
        self._map_mmio(PERIPH_BASE, PERIPH_SIZE)
        self._map_mmio(CORE_BASE, CORE_SIZE)
        self._map_mmio(VENDOR_BASE, 0x1000)
        self._pages[VENDOR_BASE >> 10] = self.vendor
        for a in range(VENDOR_BASE, VENDOR_BASE + 0x1000, 0x400):
            self._pages[a >> 10] = self.vendor

        # analog inputs: channel -> int code or callable(t_seconds) -> code
        self.analog: dict[int, object] = {15: 1489}   # Vrefint ~1.2 V of 3.3 V (GUESS)
        self.adc_noise_lsb = 0.0

        # host side
        from .usbhost import UsbHost
        self.usb = UsbHost(self)
        self.debug_text = bytearray()

        if elf:
            self.load_elf(elf)
        self.power_on()
        self.usb.start()

    # ================================================================= loading
    def load_elf(self, path: str):
        elf = ElfFile(path)
        self.elf = elf
        for seg in elf.segments:
            if not seg.data:
                continue
            a = seg.paddr
            if a >= FLASH_BASE:
                a -= FLASH_BASE
            if 0 <= a and a + len(seg.data) <= FLASH_MAP:
                ctypes.memmove(ctypes.addressof(self._flash) + a, seg.data, len(seg.data))
            else:
                raise ValueError(f"segment at {seg.paddr:#x} ({len(seg.data)} bytes) is outside flash")
        n = self.cpu.install_insn_hooks(elf.exec_ranges(), lambda a, n: bytes(self.cpu.uc.mem_read(a, n)))
        self.info(f"loaded {os.path.basename(path)}: entry {elf.entry:#x}, {n} mret/wfi/mtvec hooks")

    def load_binary(self, data: bytes, offset: int = 0):
        ctypes.memmove(ctypes.addressof(self._flash) + offset, data, len(data))
        self.cpu.install_insn_hooks([(offset, offset + len(data))],
                                    lambda a, n: bytes(self.cpu.uc.mem_read(a, n)))

    # ================================================================= reset
    def power_on(self, boot_button: bool = False, rom_handover: bool = False):
        """Power-on reset.  With the BOOT button held the ROM bootloader would run.

        SRAM comes up with (seeded) pseudo-random contents, as real SRAM does, so firmware that
        reads memory it never initialised does not get lucky zeros.

        rom_handover=True: the ROM boot code (FLASH_STATR resets with BOOT_AVA/BOOT_STATUS = 1, RM
        20.3.4, so it runs first after every power-up) starts the application with a software reset,
        and the application sees PORRSTF and SFTRSTF together (the flags add up until RMVF, RM
        3.4.8).  GUESS: how the real ROM hands over is not documented; the default (False) starts
        the application directly with PORRSTF only."""
        self.cpu.uc.mem_write(SRAM_BASE, self._sram_rng.randbytes(SRAM_SIZE))
        self.rcc.reset_flags = (1 << 27) | ((1 << 28) if rom_handover else 0)
        self._system_reset()
        self.resets.append((self.seconds, "power-on"))
        if boot_button:
            self._enter_bootloader("power-on with BOOT held (D+ high)")

    def _system_reset(self):
        # a chip reset kills all device-side events; host-side processes keep running
        for ev in self._events:
            if not ev.host:
                ev.alive = False
        self._events = [e for e in self._events if e.alive]
        heapq.heapify(self._events)
        self.hdiv = 6
        self._insn_t = self.hdiv * self.cpi
        self.cpu.reset()
        for p in self.peripherals:
            p.reset()
        self.state = "running"
        self.usb.device_reset()

    def request_reset(self, reason: str, flag_bit: int = 28):
        self._reset_request = (reason, flag_bit)
        self.cpu.request_stop()

    def _do_reset(self):
        reason, flag_bit = self._reset_request
        self._reset_request = None
        boot = self.flashif.boot_mode and flag_bit == 28
        self.info(f"system reset: {reason}")
        self.resets.append((self.seconds, reason))
        self.rcc.reset_flags = (self.rcc.regs.get(0x24, 0) & 0xFC000000) | (1 << flag_bit)
        self._system_reset()
        if boot:
            self._enter_bootloader("software reset with FLASH_STATR.BOOT_MODE = 1")

    def _enter_bootloader(self, why: str):
        self.state = "bootloader"
        self.bootloader_entered_at = self.seconds
        self.bootloader_entries = getattr(self, "bootloader_entries", 0) + 1
        self.info(f"entered the ROM USB ISP bootloader ({why}) - not emulated, CPU stopped, USB detached")
        if self.bootloader_exit_after is not None:
            self.schedule_at(self.now() + int(self.bootloader_exit_after * HSI_HZ), self._leave_bootloader)

    def _leave_bootloader(self):
        # GUESS: how the real ROM hands over to the application after its time-out is unknown.  The
        # model assumes a software reset, so the application sees RCC SFTRSTF (reset_cause=software).
        if self.state == "bootloader":
            self.info("ROM bootloader timed out: starting the application (software reset, GUESS)")
            self.rcc.reset_flags = (self.rcc.regs.get(0x24, 0) & 0xFC000000) | (1 << 28)
            self.resets.append((self.seconds, "bootloader timeout"))
            self._system_reset()

    def _on_bootrom_exec(self, uc, address, size, _):
        self._enter_bootloader(f"jump to system memory at {address:#x}")
        self.cpu.request_stop()
        uc.emu_stop()

    def peripheral_reset_request(self, reg_off: int, bits: int):
        table = {0x0C: {0: self.afio, 2: self.gpio["A"], 3: self.gpio["B"], 4: self.gpio["C"], 9: self.adc,
                        11: self.tim1, 14: self.usart[1]},
                 0x10: {0: self.tim2, 1: self.tim3, 17: self.usart[2], 18: self.usart[3], 19: self.usart[4],
                        28: self.pwr},
                 0x28: {12: self.usbfs}}  # AHBRSTR bit 12 = USBFS: GUESS (mirrors the enable bit)
        for bit, p in table.get(reg_off, {}).items():
            if bits >> bit & 1:
                p.reset()

    # ================================================================= time
    def now(self) -> int:
        """Current device time in HSI cycles (exact, also inside MMIO callbacks)."""
        if self.cpu.running:
            return self._t + (self.cpu.ctr.count - self._cnt_mark) * self._insn_t
        return self._t

    @property
    def seconds(self) -> float:
        return self.now() / HSI_HZ

    def host_seconds(self) -> float:
        """Host (USB, real-world) time.  The device's HSI runs (1 + error) fast."""
        return self.now() / (HSI_HZ * (1 + self.hsi_error_ppm * 1e-6))

    def host_delay_to_hsi(self, s: float) -> int:
        return max(0, int(round(s * HSI_HZ * (1 + self.hsi_error_ppm * 1e-6))))

    def set_hdiv(self, d: int):
        for p in self._clocked:
            p._rebase()
        if self.cpu.running:
            self._t = self.now()
            self._cnt_mark = self.cpu.ctr.count
        self.hdiv = d
        self._insn_t = d * self.cpi
        for p in self._clocked:
            p._schedule()
        self.cpu.request_stop()
        self.info(f"HCLK = {HSI_HZ / d / 1e6:.3f} MHz")
        self.flashif.check_latency()

    @property
    def hclk(self) -> float:
        return HSI_HZ / self.hdiv

    def schedule_at(self, t: int, fn, host: bool = False) -> _Event:
        ev = _Event(int(t), next(self._seq), fn, True, host)
        heapq.heappush(self._events, ev)
        if self.cpu.running and ev.t < self._chunk_end:
            self.cpu.request_stop()
        return ev

    def schedule_in(self, dt: int, fn) -> _Event:
        return self.schedule_at(self.now() + dt, fn)

    def irq_changed(self):
        if self.cpu.running:
            self.cpu.request_stop()

    def _next_event_t(self):
        ev = self._events
        while ev and not ev[0].alive:
            heapq.heappop(ev)
        return ev[0].t if ev else None

    def _run_due(self):
        ev = self._events
        while ev:
            e = ev[0]
            if not e.alive:
                heapq.heappop(ev)
                continue
            if e.t > self._t:
                break
            heapq.heappop(ev)
            e.alive = False
            e.fn()

    # ================================================================= processes
    def spawn(self, gen, name: str = "proc") -> Process:
        p = Process(gen, name)
        self._resume(p)
        return p

    def _resume(self, p: Process, value=None):
        try:
            delay = p.gen.send(value)
        except StopIteration as e:
            p.done = True
            p.result = e.value
            return
        except Exception as e:  # noqa: BLE001 - reported to the caller of run()
            p.done = True
            p.error = e
            from .usbhost import UsbError
            if isinstance(e, UsbError):
                self.info(f"process {p.name} ended with {type(e).__name__}: {e}")
            else:  # an emulator bug, not a device behaviour
                import traceback
                self.warn(f"host process {p.name} crashed: {type(e).__name__}: {e}\n"
                          + "".join(traceback.format_exception(e)))
            return
        self.schedule_at(self.now() + self.host_delay_to_hsi(delay or 0.0), lambda: self._resume(p), host=True)

    # ================================================================= run loop
    def run_for(self, seconds: float):
        self.run_until_t(self.now() + int(seconds * HSI_HZ))

    def run_until(self, predicate, timeout: float, step: float = 0.0005) -> bool:
        """Run until predicate() is true (checked every `step` s of device time)."""
        end = self.now() + int(timeout * HSI_HZ)
        while self.now() < end:
            if predicate():
                return True
            self.run_until_t(min(end, self.now() + int(step * HSI_HZ)))
        return bool(predicate())

    def run_until_t(self, t_end: int):
        cpu = self.cpu
        while self._t < t_end:
            self._run_due()
            if self._reset_request:
                self._do_reset()
                continue
            self._check_faults()
            if self.state != "running":
                nxt = self._next_event_t()
                self._t = t_end if nxt is None else max(self._t, min(nxt, t_end))
                continue
            n = self.pfic.select()
            masked = False
            if n is not None:
                if cpu.sleeping:
                    cpu.sleeping = False
                if cpu.mie:
                    self._take_interrupt(n)
                else:
                    masked = True
            nxt = self._next_event_t()
            stop_t = t_end if nxt is None else min(nxt, t_end)
            if cpu.sleeping:
                self._t = max(self._t, stop_t)
                continue
            budget = stop_t - self._t
            limit = max(1, min(self.max_chunk, -(-budget // self._insn_t)))
            if masked:
                # An interrupt waits for mstatus.MIE.  Every instruction that can set MIE (mret, csr
                # on mstatus, GINTENR) is hooked and ends the run right after it, so the interrupt is
                # taken before the next instruction.  Fallback only (code the hook scan did not see,
                # e.g. copied to RAM): look again soon, and warn below.
                limit = min(limit, 1024)
            cpu.mie_written = False
            self._cnt_mark = 0
            self._chunk_end = self._t + limit * self._insn_t
            executed = cpu.run(limit)
            self._t += (executed - self._cnt_mark) * self._insn_t
            self._cnt_mark = 0
            if self._cb_exc is not None:
                exc, self._cb_exc = self._cb_exc, None
                raise exc
            if masked and not cpu.mie_written and self.state == "running" and cpu.mie:
                self.warn_once("irq-late", f"mstatus.MIE was set by an instruction the emulator does not "
                                           f"hook (noticed at pc={self.sym(cpu.pc)}): the pending interrupt "
                                           f"was taken up to 1024 instructions late")
            self._check_faults()
        self._run_due()

    def _take_interrupt(self, n: int):
        self.pfic.on_enter(n)
        self.trace("irq", f"enter IRQ {n} from {self.sym(self.cpu.pc)}")
        self.cpu.enter_trap(n, 0x80000000 | n)

    def _check_faults(self):
        if self.faults and self.stop_on_fault:
            msgs = "\n  ".join(self.faults)
            self.faults_reported = list(self.faults)
            self.faults.clear()
            raise EmuFault(f"at t={self.seconds * 1e3:.3f} ms:\n  {msgs}")

    # ================================================================= bus
    def _periph(self, addr: int):
        p = self._pages.get(addr >> 10)
        if p is None:
            self.fault(f"bus error: access to unmapped peripheral address {addr:#010x} "
                       f"from pc={self.sym(self.cpu.pc)}")
            return None
        if p.clock is None:
            cb = self._clock_bits.get(p.name)
            p.clock = cb if cb else False
        if p.clock and not self.rcc.clock_enabled(*p.clock):
            self.warn_once(f"clk-{p.name}", f"{p.name} accessed while its RCC clock is disabled "
                                            f"(pc={self.sym(self.cpu.pc)})")
        return p

    def _map_mmio(self, base: int, size: int):
        """One MMIO region per 4 KB page.  Uses raw ctypes callbacks when possible: the bus is the
        hot path (hundreds of thousands of accesses per simulated second) and this skips two Python
        layers of the unicorn binding.  Exceptions are kept and re-raised after the CPU run."""
        try:
            from unicorn.unicorn_py3 import unicorn as _u
            uclib = _u.uclib
        except Exception:
            uclib = None
        if uclib is None:
            self.cpu.uc.mmio_map(base, size, self._mmio_r, base, self._mmio_w, base)
            return
        RT = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint, ctypes.c_void_p)
        WT = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint, ctypes.c_uint64,
                              ctypes.c_void_p)
        for page in range(base, base + size, 0x1000):
            slots = [self._pages.get((page + i * 0x400) >> 10) for i in range(4)]
            if page == VENDOR_BASE:
                slots = [self.vendor] * 4
            rd, wr = self._page_callbacks(page, slots)
            cr, cw = RT(rd), WT(wr)
            self._cb_keep += [cr, cw]
            err = uclib.uc_mmio_map(self.cpu.uc._uch, page, 0x1000, ctypes.cast(cr, ctypes.c_void_p), None,
                                    ctypes.cast(cw, ctypes.c_void_p), None)
            if err:
                raise RuntimeError(f"uc_mmio_map({page:#x}) failed: {err}")

    def _page_callbacks(self, page: int, slots: list):
        m = self

        def rd(_uc, off, size, _ud):
            try:
                p = slots[off >> 10]
                if p is None or m.trace_cats:
                    return m._mmio_r(None, off, size, page)
                ck = p.clock
                if ck is None or (ck and not (m.rcc.regs.get(ck[0], 0) >> ck[1]) & 1):
                    m._periph(page + off)
                return p.read(page + off - p.base, size)
            except BaseException as e:  # noqa: BLE001 - re-raised after the run
                m._cb_exc = m._cb_exc or e
                m.cpu.request_stop()
                return 0

        def wr(_uc, off, size, value, _ud):
            try:
                p = slots[off >> 10]
                if p is None or m.trace_cats:
                    m._mmio_w(None, off, size, value, page)
                    return
                ck = p.clock
                if ck is None or (ck and not (m.rcc.regs.get(ck[0], 0) >> ck[1]) & 1):
                    m._periph(page + off)
                p.write(page + off - p.base, size, value)
            except BaseException as e:  # noqa: BLE001
                m._cb_exc = m._cb_exc or e
                m.cpu.request_stop()

        return rd, wr

    def _mmio_r(self, uc, offset, size, base):
        addr = base + offset
        p = self._periph(addr)
        if p is None:
            return 0
        v = p.read(addr - p.base, size)
        if "mmio" in self.trace_cats:
            self.trace("mmio", f"R{size} {addr:#010x} -> {v:#x} ({p.name}) pc={self.sym(self.cpu.pc)}")
        return v

    def _mmio_w(self, uc, offset, size, value, base):
        addr = base + offset
        p = self._periph(addr)
        if p is None:
            return
        if "mmio" in self.trace_cats:
            self.trace("mmio", f"W{size} {addr:#010x} <- {value:#x} ({p.name}) pc={self.sym(self.cpu.pc)}")
        p.write(addr - p.base, size, value)

    def _vendor_r(self, uc, offset, size, _):
        return self.vendor.read(offset, size)

    def _vendor_w(self, uc, offset, size, value, _):
        self.vendor.write(offset, size, value)

    def bus_read(self, addr: int, size: int) -> int:
        """Bus read as a DMA master would do it (RAM, flash or peripheral)."""
        if PERIPH_BASE <= addr < PERIPH_BASE + PERIPH_SIZE:
            p = self._periph(addr)
            return p.read(addr - p.base, size) if p else 0
        try:
            return int.from_bytes(self.cpu.uc.mem_read(addr, size), "little")
        except Exception:
            self.fault(f"DMA bus error reading {addr:#010x}")
            return 0

    def bus_write(self, addr: int, size: int, value: int):
        if PERIPH_BASE <= addr < PERIPH_BASE + PERIPH_SIZE:
            p = self._periph(addr)
            if p:
                p.write(addr - p.base, size, value)
            return
        if SRAM_BASE <= addr and addr + size <= SRAM_BASE + SRAM_SIZE:
            self.cpu.uc.mem_write(addr, value.to_bytes(size, "little"))
        else:
            self.fault(f"DMA bus error writing {addr:#010x}")

    def bus_read_bytes(self, addr: int, n: int) -> bytes:
        if n == 0:
            return b""
        if not (SRAM_BASE <= addr and addr + n <= SRAM_BASE + SRAM_SIZE):
            self.fault(f"USB DMA outside SRAM: {addr:#010x}+{n}")
            return b"\0" * n
        return bytes(self.cpu.uc.mem_read(addr, n))

    def bus_write_bytes(self, addr: int, data: bytes):
        if not data:
            return
        if not (SRAM_BASE <= addr and addr + len(data) <= SRAM_BASE + SRAM_SIZE):
            self.fault(f"USB DMA outside SRAM: {addr:#010x}+{len(data)}")
            return
        self.cpu.uc.mem_write(addr, bytes(data))

    def read_u32(self, addr: int) -> int:
        if VENDOR_BASE <= addr < VENDOR_BASE + 0x1000:
            return self.vendor.read(addr - VENDOR_BASE, 4)
        return struct.unpack("<I", self.cpu.uc.mem_read(addr, 4))[0]

    def read_u16(self, addr: int) -> int:
        return struct.unpack("<H", self.cpu.uc.mem_read(addr, 2))[0]

    def read_u32_safe(self, addr: int) -> int:
        try:
            return self.read_u32(addr)
        except Exception:
            return 0

    def read_mem(self, addr: int, n: int) -> bytes:
        return bytes(self.cpu.uc.mem_read(addr, n))

    def symbol(self, name: str) -> int:
        a = self.elf.symbol(name) if self.elf else None
        if a is None:
            raise KeyError(name)
        return a

    # ================================================================= I/O helpers
    def set_adc(self, channel: int, value):
        """value: 12-bit code (int), voltage (float, 0..3.3 V of VDD) or callable(t_s) -> code."""
        self.analog[channel] = value

    def analog_code(self, ch: int) -> int:
        v = self.analog.get(ch, 0)
        if callable(v):
            v = v(self.seconds)
        if isinstance(v, float):
            v = int(round(max(0.0, min(1.0, v / 3.3)) * 4095))
        if self.adc_noise_lsb:
            v = int(round(v + self.rng.gauss(0, self.adc_noise_lsb)))
        return max(0, min(4095, int(v)))

    def gpio_input(self, port: str, pin: int, level):
        self.gpio[port].set_input(pin, level)

    def gpio_edge(self, port: str, pin: int, rising: bool):
        if pin < 24 and "ABC"[self.afio.exti_port(pin)] == port:
            self.exti.edge(pin, rising)

    def on_uart_tx(self, n: int, b: int):
        self.uart_text[n].append(b)
        if b == 10 and self.verbose:
            line = self.uart_text[n].rsplit(b"\n", 2)[-2].decode("utf-8", "replace")
            print(f"[{self.seconds * 1e3:10.3f} ms] UART{n}: {line}", file=sys.stderr)

    def on_debug_text(self, data: bytes):
        self.debug_text += data

    # ================================================================= logging
    def _emit(self, level: str, msg: str):
        self.log.append((self.seconds, level, msg))
        if len(self.log) > 20000:
            del self.log[:10000]

    def info(self, msg: str):
        self._emit("info", msg)
        if self.verbose:
            print(f"[{self.seconds * 1e3:10.3f} ms] {msg}", file=sys.stderr)

    def warn(self, msg: str):
        self._emit("warn", msg)
        self.warnings.append(msg)
        if not self.quiet_warnings:
            print(f"[{self.seconds * 1e3:10.3f} ms] WARNING: {msg}", file=sys.stderr)

    def warn_once(self, key: str, msg: str):
        if key not in self._warned_once:
            self._warned_once.add(key)
            self.warn(msg)

    def trace(self, cat: str, msg: str):
        if cat in self.trace_cats:
            self._emit(cat, msg)
            print(f"[{self.seconds * 1e3:10.3f} ms] {cat}: {msg}", file=sys.stderr)

    def fault(self, msg: str):
        self._emit("fault", msg)
        self.faults.append(msg)
        print(f"[{self.seconds * 1e3:10.3f} ms] FAULT: {msg}", file=sys.stderr)
        self.cpu.request_stop()

    def sym(self, addr: int) -> str:
        return self.elf.symbolize(addr) if self.elf else f"0x{addr:08x}"
