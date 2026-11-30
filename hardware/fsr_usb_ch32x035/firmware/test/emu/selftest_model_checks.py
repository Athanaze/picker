#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Negative controls for the emulator's own checks: firmware mistakes that run here but would fail
on silicon must produce a model warning or a fault (which fail every smoke test).

No firmware build is needed: registers are written from Python and a few hand-assembled
instructions are loaded where the CPU has to run.

usage: selftest_model_checks.py
"""
from __future__ import annotations

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ch32emu import Machine  # noqa: E402
from ch32emu.machine import SRAM_BASE, SRAM_SIZE, EmuFault  # noqa: E402

KEY1, KEY2 = 0x45670123, 0xCDEF89AB
results = []


def check(ok, what):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}")


def idle_machine() -> Machine:
    """A machine whose CPU never runs (state 'halted'): time still advances in run_for()."""
    m = Machine(None, quiet_warnings=True)
    m.state = "halted"
    return m


def warned(m, text) -> bool:
    return any(text in w for w in m.warnings)


def main():
    print("== emulator model checks (negative controls)")

    # 1. FLASH_ACTLR.LATENCY vs HCLK (RM 20.3.1)
    m = idle_machine()
    m.flashif.write(0x00, 4, 2)          # 3 wait states first ...
    m.rcc.write(0x04, 4, 0x00)           # ... then HCLK = 48 MHz: fine
    ok_order = not m.warnings
    m = idle_machine()
    m.rcc.write(0x04, 4, 0x00)           # HCLK = 48 MHz with LATENCY = 0
    check(ok_order and warned(m, "ACTLR.LATENCY"),
          f"HCLK raised to 48 MHz before FLASH_ACTLR.LATENCY = 10 -> warning (right order: none) "
          f"{m.warnings[:1]}")

    # 2. BOOT_MODEKEYR without the FPEC (FLASH_KEYR) unlock first
    m = idle_machine()
    m.flashif.write(0x04, 4, KEY1)
    m.flashif.write(0x04, 4, KEY2)
    m.flashif.write(0x28, 4, KEY1)
    m.flashif.write(0x28, 4, KEY2)
    ok_order = not m.warnings
    m = idle_machine()
    m.flashif.write(0x28, 4, KEY1)
    m.flashif.write(0x28, 4, KEY2)
    check(ok_order and warned(m, "BOOT_MODEKEYR unlock while FLASH_CTLR.LOCK"),
          f"BOOT_MODEKEYR used with the FPEC still locked -> warning (KEYR first: none) {m.warnings[:1]}")

    # 3. ADC: ADCCLK outside 3..8 MHz (DS Table 3-23), conversion sooner than tSTAB after ADON 0 -> 1
    def adc_case(div_code, wait_s):
        m = idle_machine()
        m.rcc.write(0x18, 4, (1 << 9) | (1 << 2))       # ADC1 + GPIOA clocks
        m.gpio["A"].write(0x00, 4, 0x44444440)          # PA0 analog input
        m.adc.write(0x50, 4, div_code)                  # CTLR3 CLK_DIV
        m.adc.write(0x08, 4, 1)                         # ADON 0 -> 1
        m.run_for(wait_s)
        m.adc.write(0x08, 4, 1 | (1 << 20) | (7 << 17) | (1 << 22))   # SWSTART on channel 0
        m.run_for(1e-4)
        return m
    good = adc_case(0x1, 20e-6)        # 8 MHz HCLK / 2 = 4 MHz, 20 us after ADON
    fast = adc_case(0x0, 20e-6)        # 8 MHz / 1 = 8 MHz: above 6 MHz (the 3.3 V board's limit)
    slow = adc_case(0x3, 20e-6)        # 8 MHz / 4 = 2 MHz: below 3 MHz
    early = adc_case(0x1, 0.0)         # conversion at once after ADON
    check(not good.warnings and good.adc.conversions == 1 and warned(fast, "ADCCLK = 8.000 MHz")
          and warned(slow, "ADCCLK = 2.000 MHz") and warned(early, "after ADON 0 -> 1"),
          f"ADC: 4 MHz 20 us after ADON clean; 8 MHz or 2 MHz ADCCLK -> warning; conversion 0 us after ADON "
          f"-> warning ({good.warnings}, {fast.warnings[:1]}, {slow.warnings[:1]}, {early.warnings[:1]})")

    # 4. SRAM comes up with seeded pseudo-random contents
    a, b, c = Machine(None, quiet_warnings=True), Machine(None, quiet_warnings=True), \
        Machine(None, quiet_warnings=True, seed=2)
    ra, rb, rc = (x.read_mem(SRAM_BASE, SRAM_SIZE) for x in (a, b, c))
    check(ra == rb and ra != rc and ra.count(0) < SRAM_SIZE // 64,
          f"power-on SRAM is pseudo-random, reproducible per seed ({ra.count(0)} zero bytes of {SRAM_SIZE})")

    # 5. an interrupt through an empty (zero) vector-table entry is a fault, not a silent restart
    code = struct.pack("<4I", 0x10300293,   # li    t0, 0x103   (table at 0x100, mode 3)
                       0x30529073,          # csrw  mtvec, t0
                       0x30046073,          # csrsi mstatus, 8
                       0x0000006F)          # j     .
    image = code + bytes(0x100 - len(code)) + bytes(4 * 64)   # vector table: all entries 0
    m = Machine(None, quiet_warnings=True)
    m.load_binary(image)
    m.power_on()
    m.run_for(1e-4)
    m.pfic.write(0x104, 4, 1 << 17)      # PFIC_IENR2: IRQ 49
    m.pfic.write(0x204, 4, 1 << 17)      # PFIC_IPSR2: pend it
    try:
        m.run_for(1e-4)
        err = ""
    except EmuFault as e:
        err = str(e)
    check("vector-table entry 49 is 0" in err, f"IRQ 49 with a zero vector-table entry -> fault "
                                               f"({err.strip().splitlines()[-1] if err else 'no fault'})")

    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
