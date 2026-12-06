#!/usr/bin/env python3
"""Host CLI for AI-Thinker ESP32-CAM (OV2640) UART Camera + Serial-OTA firmware.

Touches ONLY the specified serial port (default /dev/ttyAMA0).
Protocol:
  ESP32 -> Host: 24-byte header <4sBBHIIII ("CAM1", type, flags, meta, seq, len, crc32, hdr_crc32) + payload
  Host -> ESP32: ASCII command lines terminated by '\\n' (plus raw binary payload for OTA_CHUNK)
"""

import argparse
import struct
import sys
import time
import zlib
import serial

MAGIC = b"CAM1"
HDR_FMT = "<4sBBHIIII"
HDR_SIZE = struct.calcsize(HDR_FMT)  # 24 bytes
MAX_PAYLOAD = 262144

MSG_JPEG = 0x01
MSG_RESP = 0x02
MSG_BOOT = 0x03
MSG_OTA_ACK = 0x04
MSG_OTA_ERR = 0x05


class Esp32CamClient:
    def __init__(self, port="/dev/ttyAMA0", baud=921600, timeout=0.05):
        self.port = port
        self.baud = baud
        self.ser = serial.Serial(port, baudrate=baud, timeout=timeout)
        self.buf = bytearray()

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def flush_input(self):
        self.ser.reset_input_buffer()
        self.buf.clear()

    def send_cmd(self, cmd: str):
        self.ser.write((cmd + "\n").encode("ascii"))
        self.ser.flush()

    def read_packet(self, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # Try to parse a packet already in self.buf
            while True:
                idx = self.buf.find(MAGIC)
                if idx < 0:
                    # Keep last 3 bytes in case MAGIC straddles reads
                    if len(self.buf) > 3:
                        del self.buf[:-3]
                    break
                if idx > 0:
                    del self.buf[:idx]
                if len(self.buf) < HDR_SIZE:
                    break

                magic, mtype, flags, meta, seq, length, crc32, hdr_crc32 = struct.unpack_from(
                    HDR_FMT, self.buf, 0
                )
                calc_hdr_crc = zlib.crc32(self.buf[:20]) & 0xFFFFFFFF
                if calc_hdr_crc != hdr_crc32 or length > MAX_PAYLOAD or mtype not in (1, 2, 3, 4, 5):
                    # False magic match or corrupted header: advance 1 byte and resync
                    del self.buf[:1]
                    continue

                total = HDR_SIZE + length
                if len(self.buf) < total:
                    break

                payload = bytes(self.buf[HDR_SIZE:total])
                del self.buf[:total]

                calc_crc = (zlib.crc32(payload) & 0xFFFFFFFF) if length > 0 else 0
                if calc_crc != crc32:
                    # Corrupted payload; keep scanning for next valid frame
                    continue

                return {
                    "type": mtype,
                    "flags": flags,
                    "meta": meta,
                    "seq": seq,
                    "len": length,
                    "crc32": crc32,
                    "payload": payload,
                    "rx_time": time.monotonic(),
                }

            avail = self.ser.in_waiting
            chunk = self.ser.read(max(1, min(avail, 8192)))
            if chunk:
                self.buf.extend(chunk)
        return None

    def cmd_expect_resp(self, cmd: str, timeout=2.0):
        self.send_cmd(cmd)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pkt = self.read_packet(timeout=max(0.05, deadline - time.monotonic()))
            if pkt is None:
                continue
            if pkt["type"] in (MSG_RESP, MSG_OTA_ERR):
                return pkt
        return None

    def wait_boot(self, timeout=6.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            pkt = self.read_packet(timeout=max(0.05, deadline - time.monotonic()))
            if pkt and pkt["type"] == MSG_BOOT:
                return pkt
        return None

    def snap(self, out_path: str, timeout=3.0):
        t0 = time.monotonic()
        self.send_cmd("SNAP")
        deadline = t0 + timeout
        while time.monotonic() < deadline:
            pkt = self.read_packet(timeout=max(0.05, deadline - time.monotonic()))
            if pkt is None:
                continue
            if pkt["type"] == MSG_JPEG:
                dt_ms = (pkt["rx_time"] - t0) * 1000.0
                jpg = pkt["payload"]
                if not (jpg[:2] == b"\xff\xd8" and jpg[-2:] == b"\xff\xd9"):
                    raise RuntimeError(f"Invalid JPEG markers (len={len(jpg)})")
                if out_path:
                    with open(out_path, "wb") as f:
                        f.write(jpg)
                return {
                    "seq": pkt["seq"],
                    "bytes": len(jpg),
                    "capture_ms": pkt["meta"],
                    "total_ms": dt_ms,
                    "framesize_enum": pkt["flags"],
                }
            elif pkt["type"] == MSG_RESP and pkt["flags"] != 0:
                raise RuntimeError(f"SNAP error: {pkt['payload'].decode('utf-8', 'replace')}")
        raise TimeoutError("Timed out waiting for JPEG frame")

    def stream_bench(self, count=20, res=None, qual=None, save_last=None, test_baud=None):
        if res:
            r = self.cmd_expect_resp(f"SET_RES {res}")
            if not r or r["flags"] != 0:
                raise RuntimeError(f"SET_RES failed: {r}")
            print(f"SET_RES -> {r['payload'].decode()}")
        if qual is not None:
            r = self.cmd_expect_resp(f"SET_QUAL {qual}")
            if not r or r["flags"] != 0:
                raise RuntimeError(f"SET_QUAL failed: {r}")
            print(f"SET_QUAL -> {r['payload'].decode()}")

        orig_baud = self.baud
        if test_baud and test_baud != self.baud:
            r = self.cmd_expect_resp(f"SET_BAUD {test_baud}")
            if not r or r["flags"] != 0:
                raise RuntimeError(f"SET_BAUD failed: {r}")
            print(f"SET_BAUD -> {r['payload'].decode()}")
            time.sleep(0.05)
            self.ser.baudrate = test_baud
            self.baud = test_baud
            self.flush_input()
            p = self.cmd_expect_resp("PING", timeout=1.5)
            if not p or p["flags"] != 0:
                raise RuntimeError(f"PING failed after SET_BAUD {test_baud}")
            print(f"PING@{test_baud} -> {p['payload'].decode()}")

        try:
            r = self.cmd_expect_resp("STREAM_ON")
            if not r or r["flags"] != 0:
                raise RuntimeError(f"STREAM_ON failed: {r}")

            frames = []
            t_first = None
            t_last = None
            last_jpg = None
            deadline = time.monotonic() + max(10.0, count * 0.5)
            while len(frames) < count and time.monotonic() < deadline:
                pkt = self.read_packet(timeout=2.0)
                if pkt is None:
                    continue
                if pkt["type"] == MSG_JPEG:
                    now = pkt["rx_time"]
                    if t_first is None:
                        t_first = now
                    t_last = now
                    frames.append((len(pkt["payload"]), pkt["meta"], now))
                    last_jpg = pkt["payload"]

            self.send_cmd("STREAM_OFF")
            # Drain until STREAM_OFF resp
            end_dl = time.monotonic() + 1.5
            while time.monotonic() < end_dl:
                pkt = self.read_packet(timeout=0.2)
                if pkt and pkt["type"] == MSG_RESP and b"STREAM_OFF" in pkt["payload"]:
                    break

            if save_last and last_jpg:
                with open(save_last, "wb") as f:
                    f.write(last_jpg)

            if len(frames) < 2:
                raise RuntimeError(f"Only got {len(frames)} frames")

            elapsed = t_last - t_first
            fps = (len(frames) - 1) / elapsed if elapsed > 0 else 0.0
            sizes = [x[0] for x in frames]
            caps = [x[1] for x in frames]
            avg_sz = sum(sizes) / len(sizes)
            avg_cap = sum(caps) / len(caps)
            tx_ms = (avg_sz * 10.0 / self.baud) * 1000.0
            print(
                f"STREAM@{self.baud}: {len(frames)} frames in {elapsed:.2f}s | "
                f"FPS={fps:.2f} | JPEG avg={avg_sz:.0f}B (min={min(sizes)}B max={max(sizes)}B) | "
                f"capture_avg={avg_cap:.1f}ms | wire_tx={tx_ms:.1f}ms"
            )
            return {
                "baud": self.baud,
                "frames": len(frames),
                "fps": fps,
                "avg_bytes": avg_sz,
                "avg_cap_ms": avg_cap,
                "wire_tx_ms": tx_ms,
            }
        finally:
            if self.baud != orig_baud:
                r = self.cmd_expect_resp(f"SET_BAUD {orig_baud}", timeout=1.5)
                time.sleep(0.05)
                self.ser.baudrate = orig_baud
                self.baud = orig_baud
                self.flush_input()

    def ota_upload(self, bin_path: str, chunk_size: int = 2048):
        with open(bin_path, "rb") as f:
            data = f.read()
        total_len = len(data)
        total_crc = zlib.crc32(data) & 0xFFFFFFFF
        print(f"OTA start: {bin_path} ({total_len} bytes, crc32={total_crc:08x})")

        # Stop any active stream and check PING
        self.send_cmd("STREAM_OFF")
        time.sleep(0.1)
        self.flush_input()
        p = self.cmd_expect_resp("PING", timeout=2.0)
        if not p or p["flags"] != 0:
            raise RuntimeError(f"Pre-OTA PING failed: {p}")
        print(f"Pre-OTA:  {p['payload'].decode()}")

        t0 = time.monotonic()
        r = self.cmd_expect_resp(f"OTA_BEGIN {total_len} {total_crc:08x}", timeout=4.0)
        if not r or r["type"] != MSG_RESP or r["flags"] != 0:
            raise RuntimeError(f"OTA_BEGIN failed: {r}")
        print(f"OTA_BEGIN -> {r['payload'].decode()}")

        offset = 0
        running_crc = 0
        last_pct = -1
        while offset < total_len:
            chunk = data[offset : offset + chunk_size]
            clen = len(chunk)
            ccrc = zlib.crc32(chunk) & 0xFFFFFFFF
            expected_running = zlib.crc32(chunk, running_crc) & 0xFFFFFFFF

            ok = False
            for attempt in range(5):
                hdr_line = f"OTA_CHUNK {offset} {clen} {ccrc:08x}\n".encode("ascii")
                self.ser.write(hdr_line)
                self.ser.write(chunk)
                self.ser.flush()

                pkt = self.read_packet(timeout=3.0)
                if pkt and pkt["type"] == MSG_OTA_ACK and len(pkt["payload"]) == 8:
                    next_off, dev_crc = struct.unpack("<II", pkt["payload"])
                    if next_off == offset + clen and dev_crc == expected_running:
                        offset = next_off
                        running_crc = dev_crc
                        ok = True
                        break
                    else:
                        print(
                            f"  chunk@{offset} ack mismatch: dev=({next_off},{dev_crc:08x}) "
                            f"want=({offset+clen},{expected_running:08x}), retry {attempt+1}"
                        )
                else:
                    msg = pkt["payload"].decode("utf-8", "replace") if pkt else "timeout"
                    print(f"  chunk@{offset} err ({msg}), retry {attempt+1}")
                    time.sleep(0.1)
                    self.flush_input()
            if not ok:
                self.cmd_expect_resp("OTA_ABORT", timeout=1.0)
                raise RuntimeError(f"OTA failed at offset {offset}")

            pct = (offset * 100) // total_len
            if pct >= last_pct + 10 or offset == total_len:
                elapsed = time.monotonic() - t0
                kbps = (offset / 1024.0) / elapsed if elapsed > 0 else 0
                print(f"  OTA progress: {pct:3d}% ({offset}/{total_len} B, {kbps:.1f} KB/s)")
                last_pct = pct

        r = self.cmd_expect_resp("OTA_END", timeout=4.0)
        if not r or r["type"] != MSG_RESP or r["flags"] != 0:
            raise RuntimeError(f"OTA_END failed: {r}")
        elapsed = time.monotonic() - t0
        print(f"OTA_END ({elapsed:.2f}s) -> {r['payload'].decode()}")

        # Wait for reboot + BOOT event + post-OTA PING
        boot_pkt = self.wait_boot(timeout=8.0)
        if boot_pkt:
            print(f"Post-OTA BOOT -> {boot_pkt['payload'].decode()}")
        else:
            print("Note: BOOT event missed during baud switch; polling PING...")

        time.sleep(0.3)
        self.flush_input()
        for _ in range(5):
            p2 = self.cmd_expect_resp("PING", timeout=1.5)
            if p2 and p2["flags"] == 0:
                print(f"Post-OTA PING -> {p2['payload'].decode()}")
                return p2["payload"].decode()
            time.sleep(0.3)
        raise RuntimeError("Post-OTA PING failed after reboot")


def rom_wdt_reset(port="/dev/ttyAMA0", baud=115200):
    """Trigger ESP32 RTC WDT full chip+RTC reset from ROM bootloader via esptool write_mem."""
    import esptool

    print(f"Connecting to ESP32 ROM bootloader on {port}@{baud} (no_reset)...")
    esp = esptool.cmds.detect_chip(port=port, baud=baud, connect_mode="no_reset")
    print(f"Chip: {esp.get_chip_description()} | MAC: {':'.join(f'{b:02x}' for b in esp.read_mac())}")
    # Unlock RTC WDT write protection
    esp.write_reg(0x3FF480A4, 0x50D83AA1)
    # Stage 0 timeout: 15000 ticks (~100ms at ~150kHz RTC slow clock)
    esp.write_reg(0x3FF48090, 0x00003A98)
    # Enable RTC WDT, STG0=4 (RESET_RTC: full digital + RTC reset), reset lengths=7
    esp.write_reg(0x3FF4808C, 0xC001F800)
    # Feed WDT so counter starts cleanly from 0
    esp.write_reg(0x3FF480A0, 0x80000000)
    esp._port.close()
    print("RTC WDT full reset armed (~100ms) -> ESP32-CAM rebooting into SPI Flash app!")


def main():
    ap = argparse.ArgumentParser(description="ESP32-CAM UART Camera + Serial-OTA CLI")
    ap.add_argument("--port", default="/dev/ttyAMA0")
    ap.add_argument("--baud", type=int, default=921600)
    sub = ap.add_subparsers(dest="action", required=True)

    sub.add_parser("ping")
    sub.add_parser("info")
    sub.add_parser("reboot")
    sub.add_parser("rtc-reset")
    sub.add_parser("wdt-test")
    sub.add_parser("rom-wdt-reset")

    p_cmd = sub.add_parser("cmd")
    p_cmd.add_argument("text")

    p_snap = sub.add_parser("snap")
    p_snap.add_argument("out", default="/tmp/ov2640.jpg", nargs="?")
    p_snap.add_argument("--res", default=None)
    p_snap.add_argument("--qual", type=int, default=None)

    p_stream = sub.add_parser("stream")
    p_stream.add_argument("--count", type=int, default=20)
    p_stream.add_argument("--res", default=None)
    p_stream.add_argument("--qual", type=int, default=None)
    p_stream.add_argument("--save-last", default=None)
    p_stream.add_argument("--test-baud", type=int, default=None)

    p_ota = sub.add_parser("ota")
    p_ota.add_argument("bin_path")
    p_ota.add_argument("--chunk-size", type=int, default=2048)

    args = ap.parse_args()

    if args.action == "rom-wdt-reset":
        rom_wdt_reset(args.port, baud=115200)
        return

    cli = Esp32CamClient(port=args.port, baud=args.baud)
    try:
        if args.action in ("ping", "info"):
            cli.flush_input()
            r = cli.cmd_expect_resp(args.action.upper(), timeout=2.0)
            if not r:
                sys.exit("ERROR: no response")
            print(r["payload"].decode("utf-8", "replace"))
        elif args.action == "cmd":
            cli.flush_input()
            r = cli.cmd_expect_resp(args.text, timeout=3.0)
            if not r:
                sys.exit("ERROR: no response")
            print(f"[flags={r['flags']}] {r['payload'].decode('utf-8', 'replace')}")
        elif args.action == "snap":
            cli.flush_input()
            if args.res:
                r = cli.cmd_expect_resp(f"SET_RES {args.res}")
                print(f"SET_RES -> {r['payload'].decode() if r else 'NONE'}")
            if args.qual is not None:
                r = cli.cmd_expect_resp(f"SET_QUAL {args.qual}")
                print(f"SET_QUAL -> {r['payload'].decode() if r else 'NONE'}")
            info = cli.snap(args.out)
            print(
                f"SNAP OK -> {args.out} | seq={info['seq']} bytes={info['bytes']} "
                f"capture_ms={info['capture_ms']} total_ms={info['total_ms']:.1f}"
            )
        elif args.action == "stream":
            cli.flush_input()
            cli.stream_bench(
                count=args.count,
                res=args.res,
                qual=args.qual,
                save_last=args.save_last,
                test_baud=args.test_baud,
            )
        elif args.action == "ota":
            cli.ota_upload(args.bin_path, chunk_size=args.chunk_size)
        elif args.action in ("reboot", "rtc-reset", "wdt-test"):
            cmd_map = {"reboot": "REBOOT", "rtc-reset": "RTC_RESET", "wdt-test": "WDT_TEST"}
            cli.flush_input()
            r = cli.cmd_expect_resp(cmd_map[args.action], timeout=2.0)
            print(f"{cmd_map[args.action]} -> {r['payload'].decode() if r else 'NONE'}")
            boot = cli.wait_boot(timeout=9.0)
            print(f"BOOT -> {boot['payload'].decode() if boot else 'NONE'}")
    finally:
        cli.close()


if __name__ == "__main__":
    main()
