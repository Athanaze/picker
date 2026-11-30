#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Smoke test of fsr_usb_ch32x035.elf on the virtual CH32X035 (test/emu, ch32emu).

The CH32X035 counterpart of the RP2040 board's rp2040js_smoke.mts: the same command schedule and
the same checks where the two boards agree, plus the CH32X035-specific paths. Run it with
./run_emulator_smoke.sh (which creates the emulator's venv).

    usage: ch32emu_smoke.py <fsr_usb_ch32x035.elf> <stream dump out>
    SMOKE_CPI=3 ch32emu_smoke.py ...   # timing-margin run: every instruction takes 3 HCLK cycles

What it checks, in simulated time (the emulator runs the real firmware image instruction by
instruction; the device clock is set 1.2 % fast against the USB host, as the crystal-less chip
may be):

phase 1 (its received byte stream is written to <stream dump out> for the host parser tests)
  - USB enumeration: 1a86:fe0c, "picker" / "FSR Hand Sensor", serial = chip UID (24 hex digits),
    one CDC-ACM function with 64-byte bulk endpoints
  - descriptors as Linux cdc_acm reads them: IAD 0/2, CDC Header 1.20, Call Management, ACM with
    line coding, Union 0 -> 1 (the host binds the data interface through it), notification EP
  - EP0 STALL path: Linux's GET_DESCRIPTOR(DEVICE_QUALIFIER) (3 tries) is stalled, the following
    requests work; GET_STATUS(device)
  - DTR -> banner first; CSV stream at 200 Hz with dt = 5000 us of DEVICE time: t_us follows the
    chip's clock, not the host's (the latency from t_us to arrival stays flat, no 1.2 % drift)
  - ADC injection F1..F4 = ADC channels 0, 1, 4, 5 (PA0, PA1, PA4, PA5), value = code x 16;
    the neighbouring channels carry decoy values that must never show up
  - INFO (identity, clock, flash size, pins, reset cause), STATS, CLEAR, unknown command -> ERR
  - RATE 1000 (dt = 1000 us), OS 64 lowered to 32 at 1 kHz (200 kS/s ADC limit), same scale,
    MODE BIN (CRC-checked frames, flags 0) and back to MODE CSV
  - DTR drop -> no data; DTR again -> new banner, seq continues with a gap
  - RATE 2000 (OS lowered to 16, dt = 500 us), tty echo of our own output ignored
  - a host that stops reading, then closes and reopens the port: at most the one 64-byte packet
    already in the endpoint arrives before the banner
  - reply flood -> in-line "# ERR reply overflow" and the reply_overflow counter
  - STOP / START: no data while stopped, seq keeps counting, no_host counts the frames
  - RATE 5000 -> ERR; RATE 1 -> OS 64 allowed again
  - BOOT -> USB detach >= 45 ms before the reset, FLASH_STATR.BOOT_MODE = 1, watchdog stretched
    to ~22 s, LED off, PFIC software reset = the ROM USB ISP bootloader on the real chip; no
    other reset (no watchdog reset) before it
  - LED (PB12) blinks at 4 Hz while streaming; PC3/PC10/PC11 never configured; FSR pins analog;
    the ADC converts exactly channels 0, 1, 4, 5 (never PA3/PA7/PC1, the ADC erratum pins);
    ISR timing (isr_lag_max_us); no emulator model warnings
phase 2 (after the emulated bootloader time-out has restarted the application)
  - re-enumeration with the same identity; INFO error=none, no watchdog reset; reset_cause=software
    (the SFTRSTF flag the model sets at its assumed ROM exit, GUESS)
  - t_us is the centre of the averaging window: a ramp on F1 reads back as the ramp's value at t_us
  - REBOOT -> software reset with BOOT_MODE = 0 -> the application again, new banner
  - 1200-baud touch -> BOOT_MODE = 1 + software reset ~100 ms later
"""
from __future__ import annotations

import bisect
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "emu"))

from ch32emu import Machine  # noqa: E402
from ch32emu.machine import HSI_HZ  # noqa: E402
from ch32emu.usbhost import cdc_functional_descriptors  # noqa: E402

UID = bytes.fromhex("3A0F1C22D4E5B6C7A8091021")
SERIAL = "".join("%08X" % w for w in struct.unpack("<3I", UID))   # ESIG UNIID1..3, as the firmware prints it
HSI_PPM = 12000                       # device clock 1.2 % fast against the host
FSR_CH = (0, 1, 4, 5)                 # F1..F4 = PA0, PA1, PA4, PA5
DECOYS = {2: 3333, 3: 2222, 6: 1111, 7: 555, 8: 777, 9: 999, 15: 1489}   # must never appear
FW_VERSION = "2.0.0"

failures = 0


def check(ok, what):
    global failures
    print(f"{'PASS' if ok else 'FAIL'}  {what}")
    if not ok:
        failures += 1


def main():
    if len(sys.argv) != 3:
        print("usage: ch32emu_smoke.py <fsr_usb_ch32x035.elf> <stream dump out>", file=sys.stderr)
        return 2
    elf, dump_path = sys.argv[1:]
    wall0 = time.time()
    wall_limit = float(os.environ.get("SMOKE_WALL_LIMIT_S", "900"))

    cpi = int(os.environ.get("SMOKE_CPI", "1"))
    m = Machine(elf, uid=UID, hsi_error_ppm=HSI_PPM, bootloader_exit_after=1.0, quiet_warnings=True, cpi=cpi)
    if cpi != 1:
        print(f"timing-margin run: {cpi} HCLK cycles per instruction (SMOKE_CPI)")

    def set_adc(codes):
        for ch, v in zip(FSR_CH, codes):
            m.set_adc(ch, v)

    for ch, v in DECOYS.items():
        m.set_adc(ch, v)
    set_adc([1000, 2000, 3000, 4000])

    # every chip reset: what the firmware left behind just before it
    resets = []
    orig_do_reset = m._do_reset

    def do_reset():
        resets.append(dict(t=m.seconds, reason=m._reset_request[0], boot_mode=m.flashif.boot_mode,
                           iwdg=(m.iwdg.enabled, m.iwdg.pr, m.iwdg.rlr), pullup=m.usbfs.pullup(),
                           led=m.gpio["B"].level(12),
                           cfg={p: [g.pin_cfg(n) for n in range(24)] for p, g in m.gpio.items()}))
        orig_do_reset()

    m._do_reset = do_reset

    def systick_zero():
        """Device time (s since power-on) at which the firmware started its SysTick at 0."""
        return (m.now() - m.systick.count() * m.hdiv) / HSI_HZ

    # ------------------------------------------------------------------ phase 1
    ok = m.usb.wait_configured(2.0)
    check(ok, f"USB enumerated and configured at {m.seconds * 1e3:.1f} ms (host state {m.usb.state})")
    if not ok:
        return 1
    usb, cdc = m.usb, m.usb.cdc
    dev = usb.device
    check(usb.vid_pid == (0x1A86, 0xFE0C), "VID:PID %04x:%04x = 1a86:fe0c" % usb.vid_pid)
    check((usb.manufacturer, usb.product) == ("picker", "FSR Hand Sensor"),
          f"strings: manufacturer '{usb.manufacturer}', product '{usb.product}'")
    check(usb.serial == SERIAL, f"serial '{usb.serial}' = ESIG UID UNIID1..3 as 24 hex digits")
    check(dev["bcdUSB"] == 0x0200 and dev["bMaxPacketSize0"] == 64 and dev["bcdDevice"] == 0x0200,
          f"bcdUSB {dev['bcdUSB']:04x}, EP0 {dev['bMaxPacketSize0']} bytes, bcdDevice {dev['bcdDevice']:04x}")
    itfs = usb.config["interfaces"]
    eps = {e["bEndpointAddress"]: e for i in itfs for e in i["endpoints"]}
    check([i["bInterfaceClass"] for i in itfs] == [0x02, 0x0A] and cdc.found
          and eps[0x80 | cdc.ep_in]["wMaxPacketSize"] == 64 and eps[cdc.ep_out]["wMaxPacketSize"] == 64,
          f"one CDC-ACM function: comm + data interface, bulk IN EP{cdc.ep_in} / OUT EP{cdc.ep_out} "
          f"64 bytes, notification EP{cdc.ep_notify}")
    # what Linux cdc_acm reads: IAD, CDC functional descriptors, Union -> data interface
    cfgd = usb.config
    iad = [b for b in cfgd["other"] if len(b) >= 8 and b[1] == 0x0B]
    ctrl = itfs[0] if itfs else {"class_specific": [], "endpoints": []}
    fd = cdc_functional_descriptors(ctrl)
    subtypes = [b[2] for b in ctrl["class_specific"] if len(b) >= 3 and b[1] == 0x24]
    notify = [e for e in ctrl["endpoints"] if e["bEndpointAddress"] & 0x80 and e["bmAttributes"] & 3 == 3]
    check(cfgd["bNumInterfaces"] == 2 and len(iad) == 1 and iad[0][2:7] == bytes([0, 2, 2, 2, 0])
          and (dev["bDeviceClass"], dev["bDeviceSubClass"], dev["bDeviceProtocol"]) == (0xEF, 2, 1),
          f"2 interfaces, one IAD (first 0, count 2, CDC ACM) and device class EF/02/01 "
          f"(IAD {iad[0].hex() if iad else None})")
    fd_ok = (subtypes == [0x00, 0x01, 0x02, 0x06] and fd[0x00][3:5] == b"\x20\x01" and fd[0x01][4] == 1
             and fd[0x02][3] & 0x02 and fd[0x06][3:5] == b"\x00\x01")
    check(fd_ok, f"CDC functional descriptors: Header 1.20, Call Management (data interface 1), ACM with "
                 f"line coding (bit 1), Union master 0 -> slave 1 "
                 f"({' '.join(b.hex() for b in ctrl['class_specific'])})")
    check(cdc.union == (0, 1) and len(notify) == 1 and notify[0]["wMaxPacketSize"] >= 8,
          f"the host bound the data interface through the Union descriptor ({cdc.union}); notification "
          f"EP{cdc.ep_notify} interrupt IN {notify[0]['wMaxPacketSize'] if notify else '-'} bytes")
    # EP0 STALL path: what Linux sends to a full-speed device behind a high-speed hub, then a normal request
    check(usb.qualifier_tries == ["STALL"] * 3 and m.usbfs.stats["stall"] >= 3,
          f"GET_DESCRIPTOR(DEVICE_QUALIFIER) x3 stalled (full-speed only), enumeration went on "
          f"({usb.qualifier_tries})")
    try:
        status = usb.control_sync(0x80, 0, 0, 0, 2)
    except Exception as e:  # noqa: BLE001 - reported as a failed check
        status = repr(e)
    check(status == b"\x00\x00", f"GET_STATUS(device) after the stalls = {status!r} (bus-powered, no remote wake-up)")
    t_off1 = systick_zero()
    cdc.open(115200)   # what opening /dev/ttyACM0 does: DTR|RTS, SET_LINE_CODING

    rx = bytearray()
    marks = {}

    def pump():
        rx.extend(cdc.read())

    def send(s):
        cdc.write(s if isinstance(s, bytes) else s.encode("latin1"))

    def dtr(on):
        cdc.set_control_line_state(on, on)

    def pause_in():
        cdc.in_paused = True

    def reopen():
        dtr(True)
        cdc.in_paused = False

    events = [
        (400, "INFO", lambda: send("INFO\n")),
        (600, "ADC change", lambda: set_adc([0, 4095, 123, 2048])),
        (800, "RATE 1000", lambda: send("rate 1000\n")),
        (1000, "MODE BIN", lambda: send("MODE BIN\n")),
        (1200, "MODE CSV + STATS", lambda: send("MODE CSV\nSTATS\n")),
        (1300, "OS 64", lambda: send("OS 64\n")),
        (1350, "CLEAR", lambda: send("CLEAR\n")),
        (1400, "DTR off", lambda: dtr(False)),
        (1600, "DTR on", lambda: dtr(True)),
        (1700, "RATE 2000", lambda: send("RATE 2000\n")),
        (1820, "echo", lambda: send(b"123,456789,1,2,3,4\n# OK RATE rate_hz=2000\n\xa5Z\x01\n")),
        (1850, "BOGUS", lambda: send("BOGUS\n")),
        (1870, "STATS 2", lambda: send("STATS\n")),
        (1880, "pause IN (program stops reading)", pause_in),
        (1920, "DTR off (program killed)", lambda: dtr(False)),
        (1950, "reopen: DTR on + IN", reopen),
        (1990, "reply flood", lambda: send("HELP;HELP;HELP;HELP;HELP;HELP;INFO\n")),
        (2040, "STATS 3", lambda: send("STATS\n")),
        (2045, "STOP", lambda: send("STOP\n")),
        (2060, "RATE 5000 (invalid)", lambda: send("RATE 5000\n")),
        (2075, "START", lambda: send("START\n")),
        (2085, "STATS 4", lambda: send("STATS\n")),
        (2090, "RATE 1", lambda: send("RATE 1\n")),
        (2120, "BOOT", lambda: send("BOOT\n")),
    ]
    END_MS = 2600
    ev_i = 0
    while m.seconds * 1e3 < END_MS:
        now_ms = m.seconds * 1e3
        while ev_i < len(events) and now_ms >= events[ev_i][0]:
            pump()
            marks[events[ev_i][1]] = len(rx)
            events[ev_i][2]()
            ev_i += 1
        m.run_for(0.001)
        pump()
        if os.environ.get("SMOKE_VERBOSE") and int(now_ms) % 50 == 0:
            print(f"t={now_ms:.1f} ms state={m.state} rx={len(rx)} wall={time.time() - wall0:.1f} s")
        if time.time() - wall0 > wall_limit:
            print(f"wall-clock limit hit at t={now_ms:.1f} ms")
            break
    phase1_rx_log = list(cdc.rx_log)
    wall1 = time.time() - wall0
    print(f"phase 1: simulated {m.seconds * 1e3:.1f} ms in {wall1:.1f} s wall")
    os.makedirs(os.path.dirname(os.path.abspath(dump_path)), exist_ok=True)
    with open(dump_path, "wb") as f:
        f.write(rx)

    # ------------------------------------------------------------------ decode
    items = decode(bytes(rx))
    samples = [x for x in items if x["kind"] == "sample"]
    texts = [x for x in items if x["kind"] == "text"]
    bad = [x for x in items if x["kind"] == "bad"]

    def at(label):
        return marks.get(label, float("inf"))

    def between(a, b):
        return [s for s in samples if a <= s["pos"] < b]

    def dts(ss):
        return [(b["t"] - a["t"]) % 2**32 for a, b in zip(ss, ss[1:])]

    def seq_ok(ss):
        return all(b["seq"] == a["seq"] + 1 for a, b in zip(ss, ss[1:]))

    def all_eq(xs, v):
        return len(xs) > 0 and all(x == v for x in xs)

    print(f"USB configured; {len(rx)} bytes; {len(samples)} samples; {len(texts)} text lines; "
          f"{len(bad)} bad items")
    for t in texts:
        print("   " + t["text"])

    banner = f"# FSR Hand Sensor fw {FW_VERSION} serial {SERIAL} board ch32x035f7p6 (type HELP)"
    check(texts and texts[0]["text"] == banner, "banner first: " + (texts[0]["text"] if texts else "-"))
    check(rx[:1] == b"\n", "the CSV banner starts with an empty line")

    ph1 = between(0, at("ADC change"))
    check(len(ph1) > 30, f"200 Hz phase has samples ({len(ph1)})")
    check(seq_ok(ph1), "200 Hz phase: seq increments by 1")
    check(all_eq(dts(ph1), 5000), f"200 Hz phase: dt = 5000 us ({sorted(set(dts(ph1)))})")
    check(all(s["f"] == [16000, 32000, 48000, 64000] for s in ph1),
          "F1..F4 = ADC channels 0, 1, 4, 5 (PA0/PA1/PA4/PA5) x 16 (codes 1000, 2000, 3000, 4000; "
          "decoys on 2, 3, 6, 7, 8, 9 never show)")
    ph2 = between(at("ADC change") + 200, at("RATE 1000"))
    check(len(ph2) > 20 and all(s["f"] == [0, 65520, 1968, 32768] for s in ph2[2:]),
          "new ADC codes 0, 4095, 123, 2048 -> 0, 65520, 1968, 32768 (full scale 65520)")

    late = [s for s in samples if s["pos"] >= at("ADC change") + 200
            and not (at("reopen: DTR on + IN") <= s["pos"] < at("reopen: DTR on + IN") + 70)]
    wrong = [s for s in late[2:] if s["f"] != [0, 65520, 1968, 32768]]
    check(len(late) > 1000 and not wrong,
          f"finger order and scale stay right through every RATE/OS/MODE/DTR/STOP change "
          f"({len(late)} samples, {len(wrong)} wrong{', first: %s' % wrong[0]['f'] if wrong else ''})")

    # t_us is device time: latency from the frame's t_us to its arrival, in device microseconds
    ends, times, acc = [], [], 0
    for ht, n in phase1_rx_log:
        acc += n
        ends.append(acc)
        times.append(ht)

    def arrival_dev_us(s):
        i = bisect.bisect_right(ends, s["end"] - 1)
        return (times[i] * (1 + HSI_PPM * 1e-6) - t_off1) * 1e6

    flowing = [s for s in samples if s["pos"] < at("pause IN (program stops reading)")]
    lat = [arrival_dev_us(s) - s["t"] for s in flowing]
    lat1 = [arrival_dev_us(s) - s["t"] for s in ph1]
    span_s = (flowing[-1]["t"] - flowing[0]["t"]) * 1e-6 if flowing else 0
    check(lat and 0 < min(lat) and max(lat) < 15000,
          f"t_us is device time: arrival - t_us = {min(lat) / 1e3:.2f}..{max(lat) / 1e3:.2f} ms over "
          f"{span_s:.2f} s (on the host's clock it would drift by {span_s * HSI_PPM / 1e3:.1f} ms)")
    if os.environ.get("SMOKE_VERBOSE"):
        print("      latency in the 200 Hz phase (ms):", " ".join(f"{x / 1e3:.2f}" for x in lat1))
    drift = median(lat1[-20:]) - median(lat1[:20]) if len(lat1) >= 40 else float("nan")
    check(abs(drift) < 300,
          f"200 Hz phase: arrival - t_us does not drift (median of the last 20 frames - first 20 = "
          f"{drift / 1e3:+.3f} ms; host-clock timestamps would drift "
          f"{(ph1[-1]['t'] - ph1[0]['t']) * HSI_PPM * 1e-6 / 1e3:+.2f} ms)")
    if len(ph1) > 2:
        host_s = [(arrival_dev_us(s) / 1e6 + t_off1) / (1 + HSI_PPM * 1e-6) for s in (ph1[0], ph1[-1])]
        slope = (ph1[-1]["t"] - ph1[0]["t"]) * 1e-6 / (host_s[1] - host_s[0])
        print(f"      (t_us advances {slope:.4f} x host time; HSI set {HSI_PPM / 1e4:+.2f} %)")

    info = kv_lines(texts, "# INFO begin", "# INFO end")
    check("product" in info, "INFO block (# INFO begin ... # INFO end)")
    want = {"product": "FSR Hand Sensor", "board": "ch32x035f7p6", "fw_version": FW_VERSION, "usb_serial": SERIAL,
            "usb_id": "1a86:fe0c", "mode": "csv", "streaming": "1", "rate_hz": "200", "oversample": "16",
            "clock_tolerance_ppm": "17000", "full_scale": "65520", "flash_kb": "62",
            "pins": "F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12", "reset_cause": "power_on",
            "usb_asserts": "0", "error": "none", "rate_actual_hz": "200.000"}
    diff = {k: (info.get(k), v) for k, v in want.items() if info.get(k) != v}
    check(not diff, f"INFO identity, rates, pins, reset cause (mismatches: {diff})")
    check(info.get("clock", "").startswith("HSI 48 MHz") and "1.7 %" in info.get("clock", ""),
          f"INFO clock source and accuracy: '{info.get('clock')}'")
    up = int(info.get("uptime_ms", "-1"))
    check(abs(up - (400 - t_off1 * 1e3)) < 10, f"INFO uptime_ms={up} (sent at 400 ms of device time, "
                                               f"SysTick started at {t_off1 * 1e3:.3f} ms)")

    check(any(t["text"].startswith("# OK RATE rate_hz=1000 oversample=16 rate_actual_hz=1000.000") for t in texts),
          "RATE 1000 acknowledged (oversample 16)")
    ph3 = between(at("RATE 1000") + 100, at("MODE BIN"))
    check(len(ph3) > 50 and seq_ok(ph3) and all_eq(dts(ph3[2:]), 1000),
          f"1 kHz phase: seq +1, dt = 1000 us ({sorted(set(dts(ph3[2:])))})")
    bin_s = [s for s in samples if s["bin"]]
    check(len(bin_s) > 100, f"binary frames decoded with valid CRC ({len(bin_s)})")
    check(seq_ok(bin_s) and all_eq(dts(bin_s), 1000) and all(s["flags"] == 0 for s in bin_s)
          and all(s["f"] == [0, 65520, 1968, 32768] for s in bin_s),
          "binary: seq +1, dt 1000, values, flags 0")
    check(any(t["text"] == "# OK MODE BIN" and t["bin"] for t in texts), "MODE BIN ack (as a binary text frame)")
    check(any(t["text"] == "# OK MODE CSV" for t in texts), "MODE CSV ack")
    st1 = stats_after(texts, at("MODE CSV + STATS"))
    check(st1.get("error") == "none" and st1.get("drop_usb") == "0", f"STATS line ({fmt(st1)})")
    lags = [int(kv_one(t["text"])["isr_lag_max_us"]) for t in texts if t["text"].startswith("# STATS frames=")]
    check(lags and 0 <= max(lags) <= 50, f"DMA interrupt within 50 us of the computed block end "
                                         f"(isr_lag_max_us={lags})")
    check(any(t["text"].startswith("# OK OS rate_hz=1000 oversample=32 rate_actual_hz=1000.000") for t in texts),
          "OS 64 at 1 kHz lowered to 32 (ADC limit 200 kS/s)")
    ph4 = between(at("OS 64") + 100, at("DTR off"))
    check(len(ph4) > 20 and all(s["f"] == [0, 65520, 1968, 32768] for s in ph4[2:]),
          "OS 32 keeps the same scale")
    check(any(t["text"] == "# OK CLEAR" for t in texts), "CLEAR acknowledged")
    st2 = stats_after(texts, at("STATS 2"))
    if st1 and st2:
        counted = int(st2["sent"]) + int(st2["no_host"]) + int(st2["drop_usb"])
        check(counted <= int(st2["frames"]) - int(st1["frames"]),
              f"CLEAR reset the counters (sent+no_host+drop_usb = {counted} since CLEAR, frames = {st2['frames']})")
    off_on = between(at("DTR off") + 200, at("DTR on"))
    check(len(off_on) == 0, f"no data while DTR is low ({len(off_on)} samples)")
    after_on = [x for x in items if x["pos"] >= at("DTR on")]
    check(after_on and after_on[0]["kind"] == "text" and after_on[0]["text"] == banner, "banner again after DTR")
    re_ = between(at("DTR on"), at("BOGUS"))
    gap = re_[0]["seq"] - ph4[-1]["seq"] if re_ and ph4 else 0
    # 200 ms with DTR low at 1 kHz, plus the 50 ms greeting pause after DTR rises (FSR_GREETING_DELAY_MS)
    check(150 < gap < 310, f"seq continues across the disconnect with a gap of ~250 frames ({gap})")
    check(any(t["text"].startswith("# OK RATE rate_hz=2000 oversample=16 rate_actual_hz=2000.000") for t in texts),
          "RATE 2000 with OS 64 requested -> oversample 16")
    ph5 = between(at("RATE 2000") + 200, at("BOGUS"))
    check(len(ph5) > 100 and seq_ok(ph5) and all_eq(dts(ph5[2:]), 500),
          f"2 kHz phase: seq +1, dt = 500 us ({len(ph5)} samples)")
    check(st2.get("drop_usb") == "0" and st2.get("drop_ring") == "0" and st2.get("dma_overrun") == "0"
          and st2.get("error") == "none", f"no drops/errors up to 2 kHz ({fmt(st2)})")
    check(any(t["text"].startswith("# ERR unknown command 'BOGUS'") for t in texts), "unknown command -> ERR")
    errs = [t["text"] for t in texts if t["text"].startswith("# ERR") and "reply overflow" not in t["text"]]
    check(len(errs) == 2, f"tty echo of data/replies/binary is ignored (only BOGUS and RATE 5000 give ERR: {errs})")
    check(any(t["text"].startswith("# ERR RATE") for t in texts), "invalid rate -> ERR")

    reo = at("reopen: DTR on + IN")
    ban2 = next((t for t in texts if t["pos"] >= reo and t["text"] == banner), None)
    stale = ban2["pos"] - reo if ban2 else float("inf")
    check(ban2 is not None and stale <= 66 and rx[ban2["pos"] - 1] == 0x0A,
          f"reopen after a stalled host: {stale} stale bytes before the banner "
          f"(at most one 64-byte packet + the banner's empty line)")
    flood = [t for t in texts if at("reply flood") <= t["pos"] < at("STATS 3")]
    ovf = next((i for i, t in enumerate(flood) if t["text"].startswith("# ERR reply overflow")), -1)
    check(ovf > 0 and sum(t["text"] == "# HELP end" for t in flood[:ovf]) >= 5 and len(flood[ovf + 1:]) == 0,
          f"reply overflow is reported in-line ({len(flood)} lines, notice at {ovf})")
    st3 = stats_after(texts, at("STATS 3"))
    check(int(st3.get("reply_overflow", "0")) > 0, f"STATS counts it (reply_overflow={st3.get('reply_overflow')})")

    check(any(t["text"] == "# OK STOP" for t in texts) and any(t["text"] == "# OK START" for t in texts),
          "STOP and START acknowledged")
    # measured from the replies, not from when the host sent the commands: at 2 kHz one to three frames
    # already on their way when STOP was written still arrive, depending on the host's OUT polling phase
    ok_stop = next((t["pos"] for t in texts if t["text"] == "# OK STOP"), None)
    ok_start = next((t["pos"] for t in texts if t["text"] == "# OK START"), None)
    stopped = between(ok_stop, ok_start) if ok_stop is not None and ok_start is not None else [None]
    in_flight = between(at("STOP"), ok_stop) if ok_stop is not None else []
    check(len(stopped) == 0 and len(in_flight) <= 4,
          f"no data between '# OK STOP' and '# OK START' ({len(stopped)} samples); "
          f"{len(in_flight)} frames in flight when STOP was sent")
    before = between(at("STATS 3"), at("STOP"))
    after = between(at("START"), at("RATE 1"))
    sgap = after[0]["seq"] - before[-1]["seq"] if before and after else 0
    check(40 < sgap < 80, f"seq keeps counting while stopped (gap {sgap} at 2 kHz over 30 ms)")
    st4 = stats_after(texts, at("STATS 4"))
    if st3 and st4:
        d = int(st4["no_host"]) - int(st3["no_host"])
        check(40 < d < 80, f"no_host counts the frames made while stopped (+{d})")
    check(any(t["text"].startswith("# OK RATE rate_hz=1 oversample=64 rate_actual_hz=1.000") for t in texts),
          "RATE 1 -> the requested OS 64 is allowed again")

    # BOOT -> ROM bootloader
    check(any(t["text"].startswith("# OK BOOT entering USB ISP bootloader") for t in texts), "BOOT acknowledged")
    boot = resets[0] if resets else None
    check(m.state == "bootloader" and len(resets) == 1,
          f"BOOT -> bootloader state; resets before it: {[r['reason'] for r in resets[:-1]]}")
    if boot:
        check(2120 + 200 < boot["t"] * 1e3 < 2120 + 400 and boot["reason"].startswith("software (PFIC"),
              f"BOOT -> PFIC software reset at {boot['t'] * 1e3:.1f} ms ({boot['reason']}), not earlier")
        check(boot["boot_mode"], "FLASH_STATR.BOOT_MODE = 1 at the reset (after the BOOT_MODEKEYR key sequence)")
        check(boot["iwdg"] == (True, 6, 0xFFF), f"watchdog running and stretched to /256, 4095 (~22 s) "
                                                f"before the reset (enabled, PR, RLR = {boot['iwdg']})")
        check(not boot["pullup"] and boot["led"] == 0, "D+ pull-up released and LED off at the reset")
        det = [ht * (1 + HSI_PPM * 1e-6) for ht, msg in usb.events if msg == "device detached"]
        det = [t for t in det if t > 2.12]
        gap_ms = (boot["t"] - det[0]) * 1e3 if det else -1
        check(det and 45 < gap_ms < 60, f"host saw the detach {gap_ms:.1f} ms before the reset")

    # pins (as the firmware left them just before the BOOT reset) and model sanity
    cfg = boot["cfg"] if boot else {"A": [None] * 24, "C": [None] * 24}
    check(all(cfg["C"][p] == 0x4 for p in (3, 10, 11))
          and not any(p in (3, 10, 11) for _, p, _ in m.gpio["C"].history),
          "PC3 (possible RST), PC10/PC11 (bonded to the USB pins) never configured or driven")
    check(all(cfg["A"][p] == 0x0 for p in (0, 1, 4, 5)), "FSR pins PA0/PA1/PA4/PA5 in analog-input mode")
    conv = dict(sorted(m.adc.by_channel.items()))
    check(set(conv) == set(FSR_CH) and not {3, 7, 11} & set(conv),
          f"the ADC converted only channels 0, 1, 4, 5 through every RATE/OS change, never 3/7/11 "
          f"(PA3/PA7/PC1, ADC erratum pins) (conversions per channel: {conv})")
    edges = sorted(t / HSI_HZ for t, p, _ in m.gpio["B"].history if p == 12 and 0.3 < t / HSI_HZ < 1.4)
    gaps = [b - a for a, b in zip(edges, edges[1:])]
    check(len(gaps) >= 6 and all(abs(g - 0.125) < 0.001 for g in gaps),
          f"LED PB12 blinks at 4 Hz while streaming ({len(edges)} edges, "
          f"{min(gaps) * 1e3 if gaps else 0:.1f}..{max(gaps) * 1e3 if gaps else 0:.1f} ms)")
    bad_outside = [b for b in bad if not (ban2 and reo <= b["pos"] < ban2["pos"])]
    check(not bad_outside, f"no undecodable bytes apart from the cut stale packet "
                           f"({'; '.join(b['what'] for b in bad_outside)})")

    # ------------------------------------------------------------------ phase 2
    print("phase 2: bootloader time-out, ramp, REBOOT, 1200-baud touch")
    n_enum = usb.enumerations
    back = m.run_until(lambda: m.state == "running", 2.0)
    check(back and resets and resets[-1]["reason"] == "software (PFIC_CFGR.SYSRST)",
          f"the (not emulated) ROM bootloader times out after 1 s and starts the application "
          f"(state {m.state}, resets {[r['reason'] for r in resets]})")
    ok = m.run_until(lambda: usb.enumerations > n_enum and usb.state == "configured", 2.0)
    check(ok and usb.vid_pid == (0x1A86, 0xFE0C) and usb.serial == SERIAL,
          f"re-enumerated with the same identity (state {usb.state})")
    if not ok:
        return finish(m, wall0)
    t_off2 = systick_zero()
    t_r = m.seconds + 0.05
    R0, RS = 500.0, 4000.0   # F1 ramp: codes, codes per second of device time
    m.set_adc(0, lambda t: int(round(R0 + RS * (t - t_r))))
    rx2 = bytearray()
    cdc.open(115200)
    t2 = m.seconds
    sent_info = False
    while m.seconds - t2 < 0.4:
        m.run_for(0.002)
        rx2 += cdc.read()
        if not sent_info and m.seconds - t2 > 0.3:
            cdc.write(b"INFO\n")
            sent_info = True
    m.run_for(0.02)
    rx2 += cdc.read()
    it2 = decode(bytes(rx2))
    t2s = [x for x in it2 if x["kind"] == "text"]
    info2 = kv_lines(t2s, "# INFO begin", "# INFO end")
    check(t2s and t2s[0]["text"] == banner, "banner after the restart")
    check(info2.get("error") == "none" and info2.get("usb_asserts") == "0"
          and info2.get("reset_cause") not in (None, "watchdog", "window_watchdog") and len(resets) == 1,
          f"INFO after the bootloader: error={info2.get('error')}, usb_asserts={info2.get('usb_asserts')}, "
          f"reset_cause={info2.get('reset_cause')} (no watchdog reset)")
    check(info2.get("reset_cause") == "software",
          f"INFO reset_cause={info2.get('reset_cause')}: the firmware decodes RCC SFTRSTF, which the model sets "
          f"at its assumed ROM exit (GUESS: how the real ROM starts the application is unknown)")
    ramp = [s for s in it2 if s["kind"] == "sample" and (t_off2 + s["t"] * 1e-6) > t_r + 0.01]
    worst = 0.0
    for s in ramp:
        want0 = 16 * (R0 + RS * (t_off2 + s["t"] * 1e-6 - t_r))
        worst = max(worst, abs(s["f"][0] - want0))
    end_err = 16 * RS * 0.0025
    check(len(ramp) > 40 and worst <= 16 and all(s["f"][1:] == [65520, 1968, 32768] for s in ramp),
          f"t_us = centre of the averaging window: a {RS:.0f} codes/s ramp on F1 reads back within "
          f"{worst:.1f} of 16 x ramp(t_us) over {len(ramp)} frames (window end would be off by {end_err:.0f})")

    n_res, n_enum = len(resets), usb.enumerations
    cdc.write(b"REBOOT\n")
    m.run_until(lambda: len(resets) > n_res, 1.0)
    pre = cdc.read()
    rb = resets[-1] if len(resets) > n_res else None
    check(b"# OK REBOOT\n" in pre and rb and not rb["boot_mode"] and rb["reason"].startswith("software")
          and m.state == "running",
          f"REBOOT -> '# OK REBOOT', software reset with BOOT_MODE = 0, application restarts "
          f"({rb and rb['reason']}, state {m.state})")
    ok = m.run_until(lambda: usb.enumerations > n_enum and usb.state == "configured", 2.0)
    check(ok, "re-enumerated after REBOOT")
    if ok:
        cdc.open(115200)
        b = cdc.read_until(b"(type HELP)\n", 0.2)
        check(banner.encode() in b, "banner after REBOOT")
        m.run_for(0.05)
        n_res = len(resets)
        t_touch = m.seconds
        cdc.touch_1200()
        m.run_until(lambda: m.state != "running", 1.0)
        tb = resets[-1] if len(resets) > n_res else None
        check(tb and tb["boot_mode"] and m.state == "bootloader" and 0.1 < tb["t"] - t_touch < 0.3,
              f"1200-baud touch -> BOOT_MODE = 1 + software reset "
              f"{(tb['t'] - t_touch) * 1e3 if tb else -1:.0f} ms later (state {m.state})")
    return finish(m, wall0)


def finish(m, wall0):
    check(not m.warnings, f"no emulator model warnings ({m.warnings[:3]})")
    print(f"simulated {m.seconds:.2f} s in {time.time() - wall0:.1f} s wall")
    print(f"{failures} FAILURES" if failures else "ALL PASS")
    return 1 if failures else 0


# ---------------------------------------------------------------------- stream decoding
# An independent decoder (not the host library's): mixed CSV text and binary frames.

def crc16(d: bytes) -> int:
    c = 0xFFFF
    for x in d:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def decode(data: bytes) -> list[dict]:
    items = []
    i = 0
    while i < len(data):
        if data[i] == 0xA5:
            if i + 4 > len(data):
                break
            ln = data[i + 3]
            if data[i + 1] != 0x5A or i + 6 + ln > len(data):
                items.append(dict(kind="bad", pos=i, what="sync"))
                i += 1
                continue
            crc = data[i + 4 + ln] | data[i + 5 + ln] << 8
            if crc16(data[i + 2:i + 4 + ln]) != crc:
                items.append(dict(kind="bad", pos=i, what="crc"))
                i += 1
                continue
            pl = data[i + 4:i + 4 + ln]
            end = i + 6 + ln
            if data[i + 2] == 1 and ln == 18:
                seq, t, f1, f2, f3, f4, flags = struct.unpack("<II5H", pl)
                items.append(dict(kind="sample", pos=i, end=end, bin=True, seq=seq, t=t, f=[f1, f2, f3, f4],
                                  flags=flags))
            elif data[i + 2] == 2:
                items.append(dict(kind="text", pos=i, end=end, bin=True, text=pl.decode("latin1")))
            else:
                items.append(dict(kind="bad", pos=i, what=f"frame type {data[i + 2]}"))
            i = end
            continue
        j = i
        while j < len(data) and data[j] not in (0x0A, 0xA5):
            j += 1
        if j >= len(data):
            break
        line = data[i:j].decode("latin1").rstrip("\r")
        if not line and data[j] == 0x0A:   # empty lines are allowed (the banner starts with one)
            i = j + 1
            continue
        if data[j] == 0xA5:
            items.append(dict(kind="bad", pos=i, what="fragment " + line))
            i = j
            continue
        if line.startswith("#"):
            items.append(dict(kind="text", pos=i, end=j + 1, bin=False, text=line))
        else:
            p = line.split(",")
            if len(p) == 6 and all(re.fullmatch(r"\d+", x) for x in p):
                v = [int(x) for x in p]
                items.append(dict(kind="sample", pos=i, end=j + 1, bin=False, seq=v[0], t=v[1], f=v[2:], flags=0))
            else:
                items.append(dict(kind="bad", pos=i, what="line " + line))
        i = j + 1
    return items


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2]


def kv_one(line: str) -> dict:
    return dict(t.split("=", 1) for t in line[2:].split() if "=" in t)


def kv_lines(texts, begin, end) -> dict:
    """key=value pairs of the first block between `begin` and `end` (one pair per line)."""
    out, inside = {}, False
    for t in texts:
        s = t["text"]
        if s == begin:
            inside = True
        elif s == end and inside:
            break
        elif inside and "=" in s and not s.startswith("# STATS"):
            k, v = s[2:].split("=", 1)
            out[k] = v
    return out


def stats_after(texts, pos) -> dict:
    t = next((t for t in texts if t["pos"] >= pos and t["text"].startswith("# STATS")), None)
    return kv_one(t["text"]) if t else {}


def fmt(st: dict) -> str:
    return " ".join(f"{k}={st[k]}" for k in ("frames", "sent", "drop_usb", "no_host", "error") if k in st)


if __name__ == "__main__":
    sys.exit(main())
