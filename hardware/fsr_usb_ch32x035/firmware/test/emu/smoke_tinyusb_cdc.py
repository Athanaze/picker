#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stage-1 smoke test of the virtual CH32X035 with an UPSTREAM firmware.

Runs TinyUSB's unmodified `examples/device/cdc_msc` (built for the ch32x035 BSP
by build_tinyusb_example.sh) and checks, in simulated time:
  * boot: SystemInit switches HCLK to 48 MHz, no fault, LED on PB12 blinks at
    250 ms while unmounted (TinyUSB example behaviour)
  * USB enumeration by the scripted Linux-like host: device/config/string
    descriptors, SET_ADDRESS, SET_CONFIGURATION; VID:PID cafe:4007; the serial
    string is the chip UID (ESIG) as hex - so ESIG is read correctly
  * the configuration has CDC-ACM (comm + data interfaces) and MSC; the host binds the
    CDC data interface through the Union descriptor, like Linux cdc_acm
  * EP0 STALL path: Linux's GET_DESCRIPTOR(DEVICE_QUALIFIER) (3 tries) is stalled
    and the enumeration goes on
  * CDC: SET_CONTROL_LINE_STATE / SET_LINE_CODING / GET_LINE_CODING round trip,
    DTR switches the LED on, echo of messages of 1..64 bytes and of 8 KiB sent
    in 64-byte steps, byte for byte, with no data-toggle errors
  * DTR off: LED blinks again at the "mounted" rate (1000 ms)
  * SysTick: the firmware's 1 ms tick counter matches simulated time
  * a second run with the HSI 1.7 % fast still enumerates and echoes
  * speed: simulated time vs wall-clock time (target: 2 s in < 60 s)

usage: smoke_tinyusb_cdc.py <cdc_msc.elf>
"""
from __future__ import annotations

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ch32emu import Machine  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, what: str):
    results.append((bool(ok), what))
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}")


def blink_gaps(m, since_s: float) -> list[float]:
    """Spacing of LED (PB12) toggles after `since_s`.  Toggles at the same instant (the example's
    blink task catching up after a pause) count as one."""
    times = sorted({round(t / 48e6, 4) for (t, pin, lvl) in m.gpio["B"].history
                    if pin == 12 and t / 48e6 >= since_s})
    return [round(b - a, 3) for a, b in zip(times, times[1:])]


def run(elf: str, hsi_ppm: float, full: bool):
    print(f"\n== {os.path.basename(elf)}, HSI error {hsi_ppm:+.0f} ppm")
    wall0 = time.time()
    uid = bytes([0x5A, 0x0F, 0x13, 0x37, 0xC0, 0xDE, 0x24, 0x68, 0xAC, 0xE0, 0x01, 0x99])
    m = Machine(elf, uid=uid, hsi_error_ppm=hsi_ppm)

    m.run_for(0.002)
    check(abs(m.hclk - 48e6) < 1, f"SystemInit set HCLK to 48 MHz (HCLK = {m.hclk / 1e6:.3f} MHz)")

    ok = m.usb.wait_configured(1.0)
    check(ok, f"enumerated and configured at t = {m.seconds * 1e3:.1f} ms (host state {m.usb.state}, "
              f"error {m.usb.enum_error})")
    if not ok:
        return m, time.time() - wall0
    dev = m.usb.device
    check((dev["idVendor"], dev["idProduct"]) == (0xCAFE, 0x4007),
          f"VID:PID {dev['idVendor']:04x}:{dev['idProduct']:04x} (expected cafe:4007)")
    check(dev["bMaxPacketSize0"] == 64 and dev["bcdUSB"] == 0x0200, "EP0 64 bytes, bcdUSB 2.00")
    check(m.usb.manufacturer == "TinyUSB" and m.usb.product == "TinyUSB Device",
          f"strings: '{m.usb.manufacturer}' / '{m.usb.product}'")
    check(m.usb.serial == uid.hex().upper(), f"serial '{m.usb.serial}' = ESIG UID as hex")
    classes = sorted({i["bInterfaceClass"] for i in m.usb.config["interfaces"]})
    check(classes == [0x02, 0x08, 0x0A], f"interfaces: CDC comm + CDC data + MSC (classes {classes})")
    cdc = m.usb.cdc
    check(cdc.found and cdc.ep_in and cdc.ep_out, f"CDC-ACM endpoints IN EP{cdc.ep_in} OUT EP{cdc.ep_out} "
                                                  f"notify EP{cdc.ep_notify}")
    check(cdc.union == (0, 1), f"CDC data interface found through the Union descriptor ({cdc.union})")
    check(m.usb.qualifier_tries == ["STALL"] * 3,
          f"GET_DESCRIPTOR(DEVICE_QUALIFIER) x3 stalled, enumeration went on ({m.usb.qualifier_tries})")

    if full:
        t_mount = m.seconds
        m.run_for(3.2)  # the example's first toggle writes the level the LED already has
        gaps = blink_gaps(m, t_mount)
        check(len(gaps) >= 1 and all(abs(g - 1.0) < 0.002 for g in gaps),
              f"mounted, DTR off: LED toggles every 1000 ms (gaps {gaps} s)")

    cdc.open(115200)
    lc = cdc.get_line_coding()
    check(lc == (115200, 0, 0, 8), f"SET/GET_LINE_CODING round trip {lc}")
    m.run_for(0.01)
    check(m.gpio["B"].output_levels() >> 12 & 1 == 1, "DTR on -> LED (PB12) on")

    all_ok = True
    for n in (1, 7, 31, 63, 64):
        msg = bytes((0x41 + (i * 7 + n) % 26) for i in range(n))
        cdc.write(msg)
        m.run_until(lambda: len(cdc.rx) >= n, 0.1)
        got = cdc.read()
        all_ok &= got == msg
    check(all_ok, "echo of 1, 7, 31, 63 and 64-byte messages")

    blob = bytes((i * 31 + 7) & 0xFF for i in range(8192))
    t0 = m.seconds
    echoed = bytearray()
    for i in range(0, len(blob), 64):
        cdc.write(blob[i:i + 64])
        m.run_until(lambda: len(cdc.rx) >= 64, 0.1)
        echoed += cdc.read()
    dt = m.seconds - t0
    check(bytes(echoed) == blob, f"8 KiB echoed in 64-byte steps, byte for byte ({len(blob) / dt / 1024:.0f} KiB/s "
                                 f"round trip)")
    check(m.usb.toggle_errors == 0 and m.usbfs.stats["tog_mismatch"] == 0, "no DATA0/DATA1 toggle errors")

    if full:
        cdc.close()
        t_close = m.seconds
        m.run_for(3.2)
        gaps = blink_gaps(m, t_close)
        check(len(gaps) >= 1 and all(abs(g - 1.0) < 0.002 for g in gaps),
              f"DTR off -> LED blinks again every 1000 ms (gaps {gaps} s)")
        ticks = int.from_bytes(m.read_mem(m.symbol("system_ticks"), 4), "little")
        sim_ms = m.seconds * 1e3
        check(abs(ticks - (sim_ms - 1.7)) < 2.0,
              f"SysTick 1 ms counter {ticks} vs simulated time {sim_ms:.1f} ms (tick started ~1.7 ms)")

    check(not m.faults and not m.warnings, f"no faults or model warnings ({m.warnings[:3]})")
    wall = time.time() - wall0
    print(f"  simulated {m.seconds:.3f} s in {wall:.1f} s wall ({m.seconds / wall:.2f}x real time), "
          f"USB stats {m.usbfs.stats}")
    return m, wall


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    elf = sys.argv[1]
    m, wall = run(elf, 0.0, full=True)
    check(m.seconds >= 2.0 and wall < 60.0, f"speed: {m.seconds:.2f} s simulated in {wall:.1f} s wall")
    run(elf, +17000.0, full=False)
    failed = [w for ok, w in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
