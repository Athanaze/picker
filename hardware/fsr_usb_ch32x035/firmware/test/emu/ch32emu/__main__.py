# SPDX-License-Identifier: MIT
"""Command line front end.

  python -m ch32emu FW.elf                         # boot, enumerate, print the USB identity
  python -m ch32emu FW.elf --open --seconds 1      # also open the CDC port and print what arrives
  python -m ch32emu FW.elf --open --send 'INFO\\n@0.5' --adc 0=1000 --adc 1=2000 --dump out.bin
  python -m ch32emu FW.elf --pty ./ttyEMU          # expose the CDC-ACM port as a pty (Ctrl-C stops)

Times given with @ are simulated seconds after the port was opened.
"""
from __future__ import annotations

import argparse
import os
import select
import sys
import termios
import time
import tty

from . import EmuFault, Machine


def _parse_adc(items):
    out = {}
    for it in items or []:
        ch, val = it.split("=", 1)
        out[int(ch)] = float(val) if "." in val else int(val, 0)
    return out


def _parse_send(items):
    out = []
    for it in items or []:
        text, _, at = it.rpartition("@") if "@" in it else (it, "", "0")
        out.append((float(at), text.encode().decode("unicode_escape").encode("latin-1")))
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m ch32emu", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("elf")
    ap.add_argument("--seconds", type=float, default=None, help="simulated time to run (default 0.5, pty: forever)")
    ap.add_argument("--uid", default=None, help="96-bit chip UID as 24 hex digits")
    ap.add_argument("--flash-kb", type=int, default=62)
    ap.add_argument("--hsi-ppm", type=float, default=0.0, help="HSI frequency error vs the USB host, ppm")
    ap.add_argument("--cpi", type=int, default=1, help="HCLK cycles per instruction (default 1; 2-3 for a "
                                                       "pessimistic timing-margin run)")
    ap.add_argument("--adc", action="append", help="CH=CODE (12-bit) or CH=VOLTS (float), repeatable")
    ap.add_argument("--open", nargs="?", const=115200, type=int, metavar="BAUD", help="open the CDC port")
    ap.add_argument("--send", action="append", help="TEXT@SECONDS to write to the CDC port (escapes allowed)")
    ap.add_argument("--dump", help="write every byte received on the CDC port to this file")
    ap.add_argument("--pty", help="bridge the CDC port to a pty and create this symlink to it")
    ap.add_argument("--no-realtime", action="store_true", help="pty mode: do not slow down to real time")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--trace", default="", help="comma list: irq,mmio,adc,dma")
    a = ap.parse_args(argv)

    uid = bytes.fromhex(a.uid) if a.uid else None
    m = Machine(a.elf, uid=uid, flash_kb=a.flash_kb, hsi_error_ppm=a.hsi_ppm, verbose=a.verbose,
                trace=set(filter(None, a.trace.split(","))), cpi=a.cpi)
    for ch, v in _parse_adc(a.adc).items():
        m.set_adc(ch, v)
    wall0 = time.time()
    try:
        if not m.usb.wait_configured(2.0):
            print(f"USB: not configured (state {m.usb.state}, error {m.usb.enum_error})")
            return 1
        d = m.usb.device
        print(f"USB {d['idVendor']:04x}:{d['idProduct']:04x} manufacturer='{m.usb.manufacturer}' "
              f"product='{m.usb.product}' serial='{m.usb.serial}' (configured at {m.seconds * 1e3:.1f} ms)")
        for itf in m.usb.config["interfaces"]:
            eps = ", ".join(f"{e['bEndpointAddress']:02x}/{['ctrl', 'iso', 'bulk', 'intr'][e['bmAttributes'] & 3]}"
                            f"/{e['wMaxPacketSize']}" for e in itf["endpoints"])
            print(f"  interface {itf['bInterfaceNumber']}: class {itf['bInterfaceClass']:02x}/"
                  f"{itf['bInterfaceSubClass']:02x}/{itf['bInterfaceProtocol']:02x} endpoints [{eps}]")
        if a.pty:
            return _pty_bridge(m, a)
        if a.open is None:
            m.run_for(a.seconds or 0.0)
            return 0
        cdc = m.usb.cdc
        cdc.open(a.open)
        t_open = m.seconds
        sends = _parse_send(a.send)
        rx = bytearray()
        end = t_open + (a.seconds if a.seconds is not None else 0.5)
        while m.seconds < end:
            while sends and m.seconds - t_open >= sends[0][0]:
                cdc.write(sends.pop(0)[1])
            nxt = min([end] + [t_open + s[0] for s in sends])
            m.run_for(max(0.0005, min(0.01, nxt - m.seconds)))
            data = cdc.read()
            if data:
                rx += data
                sys.stdout.write(data.decode("utf-8", "replace"))
                sys.stdout.flush()
        if a.dump:
            with open(a.dump, "wb") as f:
                f.write(rx)
    except EmuFault as e:
        print(f"\nEMULATION STOPPED: {e}", file=sys.stderr)
        return 3
    finally:
        wall = time.time() - wall0
        print(f"\n[simulated {m.seconds:.3f} s in {wall:.1f} s wall; warnings: {len(m.warnings)}]", file=sys.stderr)
    return 0


def _pty_bridge(m: Machine, a) -> int:
    """Bridge the emulated CDC port to a Linux pty.  DTR is asserted when the bridge starts (a pty
    cannot carry modem lines); a baud-rate change made by the program on the pty is forwarded as
    SET_LINE_CODING, so the 1200-baud touch works."""
    master, slave = os.openpty()
    tty.setraw(slave)
    name = os.ttyname(slave)
    if os.path.lexists(a.pty):
        os.unlink(a.pty)
    os.symlink(name, a.pty)
    print(f"PTY {a.pty} -> {name}", flush=True)
    cdc = m.usb.cdc
    cdc.open(a.open or 115200)
    last_speed = termios.tcgetattr(master)[4]
    t_wall0, t_sim0 = time.monotonic(), m.seconds
    try:
        while a.seconds is None or m.seconds - t_sim0 < a.seconds:
            r, _, _ = select.select([master], [], [], 0)
            if r:
                try:
                    cdc.write(os.read(master, 4096))
                except OSError:
                    pass
            speed = termios.tcgetattr(master)[4]
            if speed != last_speed:
                last_speed = speed
                baud = {getattr(termios, f"B{b}"): b for b in (1200, 9600, 19200, 38400, 57600, 115200,
                                                                  230400, 460800, 921600)}.get(speed)
                if baud:
                    cdc.set_line_coding(baud)
            m.run_for(0.002)
            data = cdc.read()
            if data:
                os.write(master, data)
            if m.state != "running":
                print(f"device left the application ({m.state}) at {m.seconds:.3f} s", flush=True)
                break
            if not a.no_realtime:
                ahead = (m.seconds - t_sim0) - (time.monotonic() - t_wall0)
                if ahead > 0:
                    time.sleep(ahead)
    except KeyboardInterrupt:
        pass
    finally:
        os.unlink(a.pty)
        os.close(slave)
        os.close(master)
    return 0


if __name__ == "__main__":
    sys.exit(main())
