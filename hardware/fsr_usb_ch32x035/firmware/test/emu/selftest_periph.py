#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Self-test of the peripheral models with a bare-metal program (selftest/periph_selftest.c).

The program configures the peripherals from the register descriptions of RM V2.0 and records
what it observes; this script injects inputs and checks the record against the expected values
from the RM and the emulator's time model (1 instruction = 1 HCLK cycle, events at exact times).

This is a self-consistency and regression test, not an independent check of the RM reading:
the program, the expected values and the models were written by the same author from the same
reading of the RM.  Only real silicon can confirm that reading.

usage: selftest_periph.py <periph_selftest.elf>
"""
from __future__ import annotations

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ch32emu import Machine  # noqa: E402

FIELDS = (["magic", "stage", "hclk_div_ok", "systick_n"] + [f"st_cnt{i}" for i in range(4)] +
          ["wfi_loops", "tim2_n"] + [f"tim2_t{i}" for i in range(8)] + ["dma_n"] +
          [f"dma_evt{i}" for i in range(8)] + [f"dma_t{i}" for i in range(8)] +
          [f"dma_d{i}_{j}" for i in range(8) for j in range(4)] +
          ["adc_sw", "adc_sw_eoc_after_read", "tim3_cc1_cnt", "tim3_flags"] +
          [f"prio{i}" for i in range(4)] + ["prio_n", "hpe_ok", "uid0", "uid1", "uid2", "flacap", "chipid",
                                              "gpio_in", "mtvec", "intsyscr", "irqlat0", "irqlat1"])
results = []


def check(ok, what):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}")


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    uid = bytes(range(0xA0, 0xAC))
    m = Machine(sys.argv[1], uid=uid)
    for ch, code in ((0, 100), (1, 200), (4, 300), (5, 400), (9, 1234)):
        m.set_adc(ch, code)
    m.gpio_input("A", 2, 1)
    addr = m.symbol("res")
    rd = lambda: dict(zip(FIELDS, struct.unpack(f"<{len(FIELDS)}I", m.read_mem(addr, 4 * len(FIELDS)))))
    m.run_until(lambda: rd()["magic"] == 0x5E1F7E57 or m.state != "running", 0.2)
    r = rd()
    m.run_for(0.01)
    print(f"== {os.path.basename(sys.argv[1])}: finished at stage {r['stage']:#x}, t = {m.seconds * 1e3:.3f} ms")

    check(r["magic"] == 0x5E1F7E57 and r["stage"] == 9, f"program ran to the end (stage {r['stage']:#x}, "
                                                          "no unexpected interrupt)")
    check(r["mtvec"] == (m.symbol("vectors") | 3), f"mtvec mode 3 kept by the CSR hook ({r['mtvec']:#x})")
    check(r["intsyscr"] == 3, f"INTSYSCR (CSR 0x804) reads back 3 ({r['intsyscr']})")
    check(r["hclk_div_ok"] == 1, "RCC HPRE = /1 accepted (HCLK 48 MHz; the timer checks below depend on it)")
    words = struct.unpack("<3I", uid)
    check((r["uid0"], r["uid1"], r["uid2"]) == words and r["flacap"] == 62 and r["chipid"] == 0x03570600,
          f"ESIG UID {r['uid0']:08x} {r['uid1']:08x} {r['uid2']:08x}, FLACAP {r['flacap']} KB, chip id {r['chipid']:#x}")
    check(bytes(m.uart_text[1]) == b"selftest start\nselftest done\n", f"USART1 output {bytes(m.uart_text[1])!r}")
    check(r["gpio_in"] == 1, "GPIO input PA2 driven high from Python reads 1")
    check(any(pin == 12 and lvl == 1 for _, pin, lvl in m.gpio["B"].history), "PB12 output set by BSHR")

    cnts = [r[f"st_cnt{i}"] for i in range(4)]
    check(r["systick_n"] >= 10 and all(c < 200 for c in cnts),
          f"SysTick 1 ms compare interrupt x{r['systick_n']}, counter restarted from 0 at each (CNT in ISR {cnts})")
    check(9 <= r["wfi_loops"] <= 11, f"wfi sleeps until the next SysTick ({r['wfi_loops']} wake-ups for 10 ticks)")

    t2 = [r[f"tim2_t{i}"] for i in range(8)]
    d2 = [b - a for a, b in zip(t2, t2[1:])]
    check(r["tim2_n"] >= 8 and all(d == 24000 for d in d2),
          f"TIM2 PSC 47 / ARR 499 update interrupt every 24000 HCLK = 500 us ({d2})")

    ev = [r[f"dma_evt{i}"] for i in range(8)]
    check(ev == [1, 2] * 4, f"DMA circular buffer: half-transfer / transfer-complete alternate ({ev})")
    data = [[r[f"dma_d{i}_{j}"] for j in range(4)] for i in range(8)]
    check(all(d == [100, 200, 300, 400] for d in data), f"ADC scan order 0,1,4,5 lands in the buffer ({data[0]})")
    tt = [r[f"dma_t{i}"] for i in range(8)]
    dd = [b - a for a, b in zip(tt, tt[1:])]
    check(all(d == 24000 for d in dd), f"one scan per TIM2 TRGO: DMA events every 500 us ({dd})")
    lat = tt[0] - t2[0]
    check(700 <= lat <= 900, f"scan of 4 conversions ends {lat} HCLK after the trigger "
                             f"(4 x (11 + 13) ADC clocks x 8 = 768)")
    check(r["adc_sw"] == 1234 and r["adc_sw_eoc_after_read"] == 0,
          f"software-started conversion of channel 9 = {r['adc_sw']}, EOC cleared by reading RDATAR")
    check(300 <= r["tim3_cc1_cnt"] <= 301 and r["tim3_flags"] == 2,
          f"TIM3 CC1IF set when CNT reaches CH1CVR = 300 (CNT {r['tim3_cc1_cnt']}, INTFR {r['tim3_flags']:#x})")
    order = [r[f"prio{i}"] for i in range(r["prio_n"])]
    check(order == [48, 47], f"PFIC: two pending interrupts taken in IPRIOR order ({order})")
    check(r["hpe_ok"] == 0x101, f"HPE: a handler that saves no registers returns cleanly (result {r['hpe_ok']:#x})")
    check(r["irqlat0"] == 0 and r["irqlat1"] == 0,
          f"an interrupt pending while mstatus.MIE = 0 is taken right after the instruction that sets MIE: "
          f"csrsi {r['irqlat0']}, csrs with a register {r['irqlat1']} loop iterations ran first (want 0)")
    check(m.state == "bootloader", f"FLASH BOOT_MODE + PFIC system reset -> ROM bootloader (state {m.state})")
    check(not m.faults and not m.warnings, f"no faults or model warnings {m.warnings}")
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
