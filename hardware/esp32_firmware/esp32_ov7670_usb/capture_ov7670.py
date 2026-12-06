#!/usr/bin/env python3
"""OV7670 USB-serial client for ESP32 DevKit on /dev/ttyUSB0 (921600 baud)."""
import argparse, os, serial, struct, sys, time, zlib


def write_png_gray(path, w, h, data):
    def chunk(tag, payload):
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )
    raw = b"".join(b"\x00" + data[y * w : (y + 1) * w] for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def read_exact(ser, n, timeout_s=5.0):
    buf = bytearray()
    t0 = time.time()
    while len(buf) < n:
        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"Expected {n} bytes, got {len(buf)}")
        chunk = ser.read(n - len(buf))
        if chunk:
            buf.extend(chunk)
    return bytes(buf)


def read_frame(ser, timeout_s=6.0):
    t0 = time.time()
    win = bytearray()
    pre = bytearray()
    while True:
        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"Sync OV76 timeout; pre={bytes(pre[-200:])!r}")
        b = ser.read(1)
        if not b:
            continue
        win.extend(b)
        pre.extend(b)
        if len(win) > 4:
            del win[0]
        if bytes(win) == b"OV76":
            break
    hdr = read_exact(ser, 10, timeout_s=3.0)
    w, h, fmt, flags, length = struct.unpack("<HHBBI", hdr)
    payload = read_exact(ser, length, timeout_s=5.0)
    crc_rx = struct.unpack("<I", read_exact(ser, 4, timeout_s=2.0))[0]
    crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
    if crc_rx != crc_calc:
        raise ValueError(f"CRC mismatch: rx=0x{crc_rx:08x} calc=0x{crc_calc:08x}")
    return w, h, fmt, payload


def unstick_gpio12(port="/dev/ttyUSB0"):
    """Clock OV7670 XCLK (GPIO32) in ROM bootloader until D6 (GPIO12) goes LOW so VDD_SDIO=3.3V on boot."""
    import esptool
    esp = esptool.ESP32ROM(port, 115200)
    esp.connect("default_reset")
    esp.write_reg(0x3FF445B0, 0x100)  # GPIO_FUNC32_OUT_SEL_CFG -> simple GPIO
    esp.write_reg(0x3FF4901C, 0x2000) # IO_MUX_GPIO32 -> MCU_SEL=2
    esp.write_reg(0x3FF44030, 1)      # GPIO_ENABLE1_W1TS -> GPIO32 output
    for i in range(200):
        esp.write_reg(0x3FF44014, 1)
        esp.write_reg(0x3FF44018, 1)
        if ((esp.read_reg(0x3FF4403C) >> 12) & 1) == 0:
            print(f"[unstick] Cleared GPIO12 (D6) in {i+1} XCLK pulse(s)")
            break
    esp.hard_reset()
    esp._port.close()
    time.sleep(0.8)


def connect(port="/dev/ttyUSB0", baud=921600):
    for attempt in range(3):
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = baud
        ser.timeout = 0.2
        ser.dtr = False
        ser.rts = False
        ser.open()
        t0 = time.time()
        buf = b""
        while time.time() - t0 < 1.2:
            d = ser.read(4096)
            if d:
                buf += d
                if b"INFO " in buf and buf.endswith(b"\n"):
                    break
        ser.write(b"p")
        t1 = time.time()
        while time.time() - t1 < 1.0:
            d = ser.read(4096)
            if d:
                buf += d
                if b"PONG" in buf:
                    return ser, buf.decode("utf-8", errors="replace").strip()
        ser.close()
        print(f"[connect] Attempt {attempt+1}: no PONG (GPIO12/D6 likely strapped high on reset), running ROM XCLK unstick...")
        unstick_gpio12(port)
    raise RuntimeError("Failed to connect to ESP32 OV7670 firmware")


def stats_u8(data):
    n = len(data)
    mean = sum(data) / n
    std = (sum((x - mean) ** 2 for x in data) / n) ** 0.5
    return dict(n=n, min=min(data), max=max(data), mean=round(mean, 2), std=round(std, 2), unique=len(set(data)))


def drain_until_stop(ser, timeout_s=2.0):
    t0 = time.time()
    buf = b""
    while time.time() - t0 < timeout_s:
        d = ser.read(4096)
        if d:
            buf += d
            if b"STREAM_STOP" in buf:
                break
    ser.reset_input_buffer()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--out-dir", default="/tmp/ov7670_out")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--snap", help="Save single 320x240 grayscale PNG")
    ap.add_argument("--jpg", help="Save single 320x240 JPEG")
    ap.add_argument("--info", action="store_true")
    args = ap.parse_args()

    ser, boot = connect(args.port, args.baud)
    ser.reset_input_buffer()
    ser.write(b"i")
    time.sleep(0.2)
    info = ser.read(4096).decode("utf-8", errors="replace").strip()
    print("INFO:", info)

    if args.snap:
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"g")
        w, h, fmt, data = read_frame(ser)
        dt = time.time() - t0
        write_png_gray(args.snap, w, h, data)
        print(f"SNAP GRAY: {w}x{h} fmt={fmt} len={len(data)} dt={dt*1000:.0f}ms stats={stats_u8(data)} -> {args.snap}")

    if args.jpg:
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"j")
        w, h, fmt, jdata = read_frame(ser)
        dt = time.time() - t0
        with open(args.jpg, "wb") as f:
            f.write(jdata)
        print(f"SNAP JPEG: {w}x{h} fmt={fmt} len={len(jdata)} dt={dt*1000:.0f}ms soi={jdata[:2].hex()} eoi={jdata[-2:].hex()} -> {args.jpg}")

    if args.bench or (not args.snap and not args.jpg and not args.info):
        os.makedirs(args.out_dir, exist_ok=True)
        # 1. Single QVGA GRAY8 PNG
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"g")
        w, h, fmt, data = read_frame(ser)
        dt = time.time() - t0
        p_png = os.path.join(args.out_dir, "frame_ov7670.png")
        write_png_gray(p_png, w, h, data)
        print(f"QVGA GRAY: {w}x{h} fmt={fmt} len={len(data)} dt={dt*1000:.0f}ms stats={stats_u8(data)}")

        # 2. Single QVGA JPEG
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"j")
        w, h, fmt, jdata = read_frame(ser)
        dt = time.time() - t0
        p_jpg = os.path.join(args.out_dir, "frame_ov7670.jpg")
        with open(p_jpg, "wb") as f:
            f.write(jdata)
        print(f"QVGA JPEG: {w}x{h} fmt={fmt} len={len(jdata)} dt={dt*1000:.0f}ms soi={jdata[:2].hex()} eoi={jdata[-2:].hex()}")

        # 3. Benchmark continuous QVGA JPEG stream (10 frames)
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"S")
        sizes = []
        for _ in range(10):
            _, _, _, jd = read_frame(ser)
            sizes.append(len(jd))
        ser.write(b"x")
        dt_j = time.time() - t0
        drain_until_stop(ser)
        print(f"QVGA JPEG STREAM: 10 frames in {dt_j:.2f}s = {10/dt_j:.2f} FPS, avg={sum(sizes)/len(sizes):.0f}B")

        # 4. Benchmark continuous QVGA GRAY8 stream (5 frames)
        ser.reset_input_buffer()
        t0 = time.time()
        ser.write(b"s")
        for _ in range(5):
            _, _, _, _ = read_frame(ser)
        ser.write(b"x")
        dt_g = time.time() - t0
        drain_until_stop(ser)
        print(f"QVGA GRAY STREAM: 5 frames in {dt_g:.2f}s = {5/dt_g:.2f} FPS")

    ser.close()


if __name__ == "__main__":
    main()
