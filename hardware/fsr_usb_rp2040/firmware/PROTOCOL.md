# FSR Hand Sensor: USB protocol (firmware 1.1.0)

## Transport

- USB CDC-ACM. On Linux it shows up as `/dev/ttyACM*` with the kernel's `cdc_acm` driver, no driver install.
- USB IDs:
  - VID:PID `2e8a:000a` (the Raspberry Pi ID that every Pico-SDK serial device uses).
  - Manufacturer `fsr_usb_rp2040`, product **`FSR Hand Sensor`**.
  - The serial number is the 64-bit unique ID of the flash chip, as 16 hex digits.
- A second, endpoint-less USB interface is the Raspberry Pi "reset" interface. It lets `picotool` reboot the board.
- The baud rate is ignored, except for **1200 baud**: setting it reboots the board into the UF2 bootloader (the Arduino "1200-baud touch").
- **The board only sends while a program has the port open**, which the board sees as DTR being high. Linux raises DTR when a port is opened; `cat`, pyserial and picocom all do this.
- **Each time the port is opened**, the board throws away anything it had queued and sends a banner first. In CSV mode the banner starts with an empty line, so it always begins a line of its own:
  ```

  # FSR Hand Sensor fw 1.1.0 serial E6614103E7452D2F board FSR-USB-RP2040 (type HELP)
  # seq,t_us,f1,f2,f3,f4
  ```
  - The queue is emptied the moment the PC changes DTR, on both close and open. This happens inside the USB stack, before any further data can be handed to the USB controller. The queue is up to 2 kB, about 0.3 s of 200 Hz CSV, and is emptied even if the previous program had stopped reading before it exited.
  - At most **one USB packet (≤ 64 bytes)** that was already in the controller can still arrive ahead of the banner. It is often a cut-off sample line. Readers should skip everything before the banner; the Python library does, and it also recognises a banner glued to such a fragment (firmware 1.0.0 had no newline in front).
  - Only DTR changes count. Changing RTS alone does not restart the stream.

## Data

One **frame** is produced per output period. The default is 200 Hz.

| field | meaning |
|---|---|
| `seq` | Frame counter since power-up, u32. Steps by exactly 1 per frame and never resets except at reboot. **A gap means frames were dropped.** Frames are dropped when no program has the port open, or the PC is too slow and the 2 kB USB buffer fills up. |
| `t_us` | Device time in µs of the **centre of the averaging window**, u32, wraps every 71.6 min. This is the same clock as `time_us_32()`. It is computed from the crystal-paced ADC, so the spacing is exact (5000 µs at 200 Hz) and has no jitter. |
| `f1..f4` | Fingers F1..F4 = GPIO26..29 = ADC0..3. Each is the sum of `OS` 12-bit ADC samples scaled to "16 samples", **0 .. 65520**. **65520 means the pin sits at ADC_AVDD.** The FSRs are powered from that same rail, so `value/65520 = R_pd/(R_pd+R_fsr)` (ratiometric). An unloaded FSR reads about 0. |

How the samples are taken:

- The ADC runs continuously in round-robin over ADC0..3. Its rate is `4 × OS × rate`, set by the ADC's own divider from the 48 MHz clock.
- DMA collects exactly one frame's samples.
- Each output value is a **boxcar average over the whole frame period**. This averaging both reduces noise and acts as an anti-alias filter (sinc response with nulls at multiples of the frame rate).
- 16× oversampling cuts random noise by 4× and smears the RP2040-E11 DNL steps (codes 512/1536/2560/3584). It cannot remove a static non-linearity.

### CSV mode (default)

Example line:

```
12345,61712345,0,1834,40211,65520\n
```

- Unsigned decimal numbers, `\n` line end.
- Every line the board sends that is not data starts with `# `, so CSV tools can skip them (for pandas, `comment='#'`).
- Empty lines (the one in front of the banner) carry no data; skip them.

### Binary mode (`MODE BIN`)

Little-endian frames:

```
offset size
0      2    A5 5A           sync
2      1    type            0x01 sample, 0x02 text
3      1    len             payload bytes (sample: 18)
4      len  payload
4+len  2    CRC-16/CCITT-FALSE over bytes 2 .. 3+len (poly 0x1021, init 0xFFFF; Python: binascii.crc_hqx(b, 0xFFFF))
```

The sample payload is `u32 seq, u32 t_us, u16 f1, u16 f2, u16 f3, u16 f4, u16 flags`. Each sample frame is 24 bytes, against about 30–35 bytes for a CSV line.

`flags` bits:

| bit | name | meaning |
|---|---|---|
| 0x0001 | `ERROR_LATCHED` | An internal error happened since boot or the last `CLEAR` (see `STATS`). The LED is solid. |
| 0x0002 | `ADC_ERR` | The ADC flagged a conversion error inside this frame. |
| 0x0004 | `RESTART` | First frame after start-up or after a `RATE` or `OS` change. |

Text frames (type 2) carry one reply line, for example `# OK MODE BIN`. The text has no newline.

The CSV text and the binary frames never contain each other's bytes: text is pure ASCII and 0xA5 is not ASCII. A reader can therefore decode a stream that switches between the two modes, which is what `fsr_hand.protocol.StreamParser` does.

## Commands

- Commands are ASCII lines ending in `\n`, `\r` or `;`. They are case-insensitive, and the arguments may be separated by space, `=` or `,`.
- Every reply starts with `# OK`, `# ERR`, or is a multi-line block (`INFO`, `HELP`).
- Replies are queued in a 3 kB buffer and always go out before further sample data. A burst of commands whose replies do not fit, for example `HELP;HELP;HELP;HELP;HELP;HELP;INFO` in one write, is cut. The cut is never silent:
  - the last line sent is `# ERR reply overflow: output truncated (send fewer commands at once)`;
  - every reply line dropped after it is counted in `reply_overflow` (`STATS`, `INFO`);
  - normal output resumes once the buffer has drained.

  One command at a time, waiting for its reply as the Python library does, never comes close to the limit.
- **Lines that do not start with a letter or `?` are ignored without a reply.** Linux terminals echo by default, so `cat /dev/ttyACM0` sends every received line straight back to the board; this rule stops that echo from turning into an endless loop of error replies.

| command | reply |
|---|---|
| `INFO` | `# INFO begin`, then `# key=value` lines: product, board, fw_version, usb_serial, usb_id, mode, streaming, rate_hz, rate_actual_hz, oversample, adc_rate_hz, columns, full_scale, pins, uptime_ms, error, and a `STATS` line. Ends with `# INFO end`. |
| `STATS` | `# STATS frames= sent= drop_usb= no_host= drop_ring= dma_overrun= adc_err= fifo_over= isr_lag_max_us= reply_overflow= error=` (`reply_overflow` is new in 1.1.0; parse the line as key=value pairs, more keys may be added) |
| `RATE <hz>` | Sets the output rate, 1..2000 Hz. Replies `# OK RATE rate_hz=… oversample=… rate_actual_hz=…`. If the ADC would run faster than 500 kS/s or slower than 732 S/s, the oversampling is lowered or raised automatically; the reply shows the value in effect. |
| `OS <n>` | Sets the oversampling: 1, 2, 4, …, 256 (default 16). Same reply as `RATE`. The output scale does not change (always 0..65520). |
| `MODE CSV` / `MODE BIN` | Switches the output format. The reply is already in the new format. |
| `STOP` / `START` | Pauses or resumes the stream. `seq` keeps counting while paused. |
| `CLEAR` | Clears the error latch and all counters. |
| `BOOT` | `# OK BOOT …`, then about 0.2 s later the board reboots into the **UF2 bootloader**: the RPI-RP2 drive appears and GPIO25 becomes the bootloader activity LED. |
| `REBOOT` | Normal reboot. |
| `HELP` | Command list. |

Counters:

- `no_host`: frames made while no program had the port open, or while stopped.
- `drop_usb`: frames dropped because the PC did not read fast enough.
- `drop_ring`, `dma_overrun`, `fifo_over`: internal errors. They should always be 0; any of them latches the error LED.
- `isr_lag_max_us`: the largest difference between the computed timestamps and the CPU clock. It should be a few µs.
- `reply_overflow`: reply lines dropped because a burst of commands produced more than 3 kB of replies (see above). It does not latch the error LED.

## Other ways into the bootloader (no button needed)

- `fsr-hand boot`, or `echo BOOT > /dev/fsr_hand`
- `stty -F /dev/ttyACM0 1200` (1200-baud touch)
- `picotool load -f -x fsr_usb.uf2` (optional tool, see the main README for where to get it: it reboots the board through the reset interface, flashes it and starts it)
- As a last resort: hold **BOOT** and press **RESET** (or re-plug).

A board with blank or invalid flash, for example straight from JLCPCB, always starts in the bootloader.

## LED (GPIO25)

| pattern | meaning |
|---|---|
| fast blink, 4 Hz | Streaming to a program that has the port open |
| 40 ms flash every 2 s | Running, nobody listening |
| solid on | Error latched (see `STATS`, clear with `CLEAR`), or the last reset was a watchdog timeout |
| flicker while flashing | Bootloader activity (only in bootloader mode) |

## Robustness

- A 1 s hardware watchdog reboots the board if the firmware ever hangs. The next boot reports `error=watchdog_reset` and the LED stays solid.
- The firmware never waits for the PC. USB writes are all-or-nothing per frame and are skipped when the buffer is full.

## Changes

- **1.1.0**: the TX queue is emptied on every DTR change, inside the USB stack, so at most one 64-byte packet precedes the banner after a reopen. In 1.0.0, up to 2 kB of old samples could arrive first if the previous program had stopped reading. Also new: an empty line before the CSV banner, the `# ERR reply overflow` notice, and the `reply_overflow` counter.
- **1.0.0**: first release.
