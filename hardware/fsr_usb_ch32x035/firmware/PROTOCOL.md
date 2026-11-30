# FSR Hand Sensor: USB protocol, CH32X035 board (firmware 2.0.0)

This board speaks **the same protocol as the RP2040 board** (`../../fsr_usb_rp2040/firmware/PROTOCOL.md`, firmware 1.1.0): the same CSV lines, binary frames, commands, replies and counters. The shared host package (`hardware/host`, `fsr_hand`) reads both. The protocol engine is the RP2040 firmware's, moved into a chip-independent core (`src/core/`) and unchanged on the wire.

This page is complete on its own. The [differences from the RP2040 board](#differences-from-the-rp2040-board) are listed at the end.

## Transport

- USB CDC-ACM, full speed. On Linux it shows up as `/dev/ttyACM*` with the kernel's `cdc_acm` driver, no driver install. With the udev rule `hardware/host/70-fsr-hand.rules` it is also `/dev/fsr_hand` and `/dev/fsr_hand_<SERIAL>`.
- USB IDs:
  - VID:PID **`1a86:fe0c`**. This is WCH's own CDC example ID (from WCH's "SimulateCDC" demo), used here as a private-use ID: it is not unique to this project. The host therefore also checks the product string.
  - Manufacturer `picker`, product **`FSR Hand Sensor`**, bcdDevice `0x0200`.
  - The serial number is the chip's 96-bit unique ID (ESIG UNIID1..3), as 24 upper-case hex digits.
- The baud rate is ignored, except for **1200 baud**: setting it reboots the board into the ROM USB bootloader (the Arduino "1200-baud touch").
- **The board only sends while a program has the port open**, which the board sees as DTR being high. Linux raises DTR when a port is opened; `cat`, pyserial and picocom all do this.
- **Each time the port is opened**, the board throws away anything it had queued and, **50 ms later**, sends a banner first. In CSV mode the banner starts with an empty line, so it always begins a line of its own:
  ```

  # FSR Hand Sensor fw 2.0.0 serial 3A0F1C22D4E5B6C7A8091021 board ch32x035f7p6 (type HELP)
  # seq,t_us,f1,f2,f3,f4
  ```
  - The queue is emptied the moment the PC changes DTR, on both close and open, inside the USB stack. The queue is 2 kB, about 0.3 s of 200 Hz CSV.
  - At most **one USB packet (≤ 64 bytes)** that was already in the controller can still arrive ahead of the banner. It is often a cut-off sample line. Readers should skip everything before the banner; the Python library does.
  - The 50 ms pause is there because a program that opens the port may empty its input buffer only after the board has seen DTR (pyserial's `open()` raises DTR, then flushes): a banner sent at once could be thrown away. Commands sent during the pause are executed; their replies follow the banner. Frames made during the pause are not sent (`no_host`).
  - Only DTR changes count. Changing RTS alone does not restart the stream.
  - USB suspend (the PC sleeps, or Linux autosuspends the board while no program has the port open) pauses the stream like a closed port. After the resume the board answers again without a re-plug; if the port is still open it sends a new banner.

## Data

One **frame** is produced per output period. The default is 200 Hz.

| field | meaning |
|---|---|
| `seq` | Frame counter since power-up, u32. Steps by exactly 1 per frame and never resets except at reboot. **A gap means frames were dropped.** Frames are dropped when no program has the port open, or the PC is too slow and the 2 kB USB buffer fills up. |
| `t_us` | Device time in µs of the **centre of the averaging window**, u32, wraps every 71.6 min. It is computed from the timer that paces the ADC, so the spacing is **jitter-free** (exactly 5000 at 200 Hz). **Its scale is not calibrated:** the chip has no crystal and runs from its internal 48 MHz RC oscillator (HSI), ±0.8 % typical and −1.7/+1.6 % worst case over 0–70 °C. Device time can therefore run up to about 2 % fast or slow against real time. The host library measures and removes this (its clock sync accepts up to 3 % drift for this board). |
| `f1..f4` | Fingers F1..F4 = PA0/A0, PA1/A1, PA4/A4, PA5/A5 (pins 6, 7, 10, 11). Each is the sum of `OS` 12-bit ADC samples scaled to "16 samples", **0 .. 65520**. **65520 means the pin sits at VDD**, the ADC reference. The FSRs are powered from that same 3.3 V rail, so `value/65520 = R_pd/(R_pd+R_fsr)` (ratiometric). An unloaded FSR reads about 0. |

How the samples are taken:

- A timer (TIM2, from the same 48 MHz clock as `t_us`) starts one ADC **scan** at fixed intervals. A scan converts each finger `group` times in a row: F1 F1 F1 F1, F2 F2 F2 F2, F3 …, F4 … for `group` = 4 (the default; `group` = 1 or 2 when `OS` is 1 or 2).
- Each conversion takes 4 µs (ADC clock 6 MHz, 11-cycle sampling + 13 cycles). The scans are spread evenly over the frame: `OS/group` scans per frame. DMA moves the results into memory; the CPU only sums them, once per half-buffer.
- Each output value is the sum of its finger's `OS` conversions, evenly spread over the frame period: a **boxcar average** that reduces noise and acts as an anti-alias filter (nulls at multiples of the frame rate).
- **Why groups:** the ADC's 21 pF sampling capacitor carries the previous finger's voltage into the next conversion. Converting the same finger several times in a row charges it from another finger only once per group, which divides this crosstalk by `group` (estimated: about 4–6 LSB without groups, 1–2 LSB with groups of 4, at the default settings; not yet measured).
- The ADC's total rate is limited to **200 kS/s** (it can do 250 kS/s; the rest is idle time between scans). `RATE`/`OS` lower the oversampling automatically to stay below it (2 kHz allows at most `OS` 16).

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
| 0x0002 | `ADC_ERR` | The ADC/DMA path reported an error inside this frame (on this chip: a DMA transfer error; it should never happen). |
| 0x0004 | `RESTART` | First frame after start-up, after a `RATE` or `OS` change, or after an automatic sampler restart (see `dma_overrun`). |

Text frames (type 2) carry one reply line, for example `# OK MODE BIN`. The text has no newline.

The CSV text and the binary frames never contain each other's bytes: text is pure ASCII and 0xA5 is not ASCII. A reader can therefore decode a stream that switches between the two modes, which is what `fsr_hand.protocol.StreamParser` does.

## Commands

- Commands are ASCII lines ending in `\n`, `\r` or `;`. They are case-insensitive, and the arguments may be separated by space, `=` or `,`. Lines longer than 95 characters are answered with `# ERR line too long`.
- Every reply starts with `# OK`, `# ERR`, or is a multi-line block (`INFO`, `HELP`).
- Replies are queued in a 3 kB buffer and always go out before further sample data. A burst of commands whose replies do not fit, for example `HELP;HELP;HELP;HELP;HELP;HELP;INFO` in one write, is cut. The cut is never silent:
  - the last line sent is `# ERR reply overflow: output truncated (send fewer commands at once)`;
  - every reply line dropped after it is counted in `reply_overflow` (`STATS`, `INFO`);
  - normal output resumes once the buffer has drained.

  One command at a time, waiting for its reply as the Python library does, never comes close to the limit.
- **Lines that do not start with a letter or `?` are ignored without a reply.** Linux terminals echo by default, so `cat /dev/ttyACM0` sends every received line straight back to the board; this rule stops that echo from turning into an endless loop of error replies.

| command | reply |
|---|---|
| `INFO` | `# INFO begin`, then `# key=value` lines (below), a `STATS` line, and `# INFO end`. |
| `STATS` | `# STATS frames= sent= drop_usb= no_host= drop_ring= dma_overrun= adc_err= fifo_over= isr_lag_max_us= reply_overflow= error=` (parse it as key=value pairs; more keys may be added) |
| `RATE <hz>` | Sets the output rate, 1..2000 Hz. Replies `# OK RATE rate_hz=… oversample=… rate_actual_hz=…`. If the ADC would run faster than 200 kS/s, the oversampling is lowered automatically; the reply shows the value in effect. |
| `OS <n>` | Sets the oversampling: 1, 2, 4, …, 256 (default 16). Same reply as `RATE`. The output scale does not change (always 0..65520). |
| `MODE CSV` / `MODE BIN` | Switches the output format. The reply is already in the new format. |
| `STOP` / `START` | Pauses or resumes the stream. `seq` keeps counting while paused. |
| `CLEAR` | Clears the error latch and all counters. |
| `BOOT` | `# OK BOOT entering USB ISP bootloader …`, then about 0.2 s later the board leaves the bus and restarts in the chip's **ROM USB ISP bootloader** (USB `4348:55e0` or `1a86:55e0`). Flash it with `fsr-hand flash` (see below). |
| `REBOOT` | Normal reboot (the board leaves the bus for 50 ms and comes back). |
| `HELP` | Command list. |

`INFO` keys, in order: `product`, `board` (`ch32x035f7p6`), `fw_version`, `usb_serial`, `usb_id` (`1a86:fe0c`), `mode`, `streaming`, `rate_hz`, `rate_actual_hz`, `oversample`, `oversample_requested`, `adc_rate_hz`, `adc` (ADC setup and the group size), `columns`, `t_us`, `clock` (`HSI 48 MHz internal RC, no crystal, about +-1.7 % (t_us scale uncalibrated)`), `clock_tolerance_ppm` (`17000`), `full_scale`, `value`, `pins` (`F1:PA0/A0 F2:PA1/A1 F3:PA4/A4 F4:PA5/A5 LED:PB12`), `flash_kb` (flash size the chip reports, ESIG_FLACAP), `rate_range_hz`, `reset_cause` (`power_on`, `software`, `watchdog`, `cpu_fault`, `reset_pin`, …), `usb_asserts`, `last_fault` (only after a CPU fault), `uptime_ms`, `error`. Readers should look keys up by name.

Counters:

- `no_host`: frames made while no program had the port open, or while stopped.
- `drop_usb`: frames dropped because the PC did not read fast enough.
- `drop_ring`, `dma_overrun`: internal errors. They should always be 0; any of them latches the error LED. A `dma_overrun` (the ADC interrupt was served a whole block late) also restarts the sampler, so the next frame has the `RESTART` flag and `t_us` jumps.
- `adc_err`: DMA transfer errors; should always be 0. `fifo_over`: always 0 on this chip (the ADC has no FIFO; kept for compatibility).
- `isr_lag_max_us`: the largest difference between the computed timestamps and the CPU clock at the ADC interrupt. It should be a few µs.
- `reply_overflow`: reply lines dropped because a burst of commands produced more than 3 kB of replies (see above). It does not latch the error LED.
- `usb_asserts` (`INFO` only): failed internal checks of the USB stack (TinyUSB `TU_ASSERT`); they are recovered from, and should stay 0.

## Bootloader and flashing (no programmer)

The CH32X035 has a factory **ROM USB ISP bootloader** that user code and USB flashing can never erase. It speaks WCH's vendor protocol (not a USB drive): use **`fsr-hand flash`** (`hardware/host`), or `wchisp` as a fallback.

Ways in:

- `fsr-hand flash fsr_usb_ch32x035.bin` does everything: it sends `BOOT` to the running board (or a 1200-baud touch), waits for the bootloader, then erases, writes, verifies and restarts the board.
- `BOOT` command, `fsr-hand boot`, `echo BOOT > /dev/fsr_hand`, or `stty -F /dev/ttyACM0 1200`: the board restarts in the bootloader. Mechanism: the firmware sets `FLASH_STATR.BOOT_MODE` (after the `BOOT_MODEKEYR` key sequence) and makes a software reset (RM V2.0 §20.3.4, §20.3.10; the same sequence as WCH's `SystemReset_StartMode()`). Option bytes are never written.
- **Recovery, always works:** hold the **BOOT** button, plug the board in, release BOOT about 1 s later. The ROM checks the D+ line at power-up, before any firmware runs, so a broken or crashed firmware cannot prevent this. There is no RESET button: re-plugging is the reset.

Things to know:

- **The bootloader idles out after a few seconds** (about 3–5 s, measured by others, not specified by WCH) and then starts the application again. Have the flashing tool waiting first; `fsr-hand flash` does.
- The bootloader has no USB serial number: keep only one board in bootloader mode at a time.
- A factory-new chip may be blank (it then stays in the bootloader) or carry WCH test firmware with read protection; `fsr-hand flash` handles both (removing the protection mass-erases the chip and needs one re-plug with BOOT held).
- To be confirmed on the first boards: that the `BOOT` command reaches the USB bootloader on this package and bootloader version (one report says yes on a CH32X035), and the exact idle timeout.

## LED (PB12)

| pattern | meaning |
|---|---|
| fast blink, 4 Hz | Streaming to a program that has the port open |
| 40 ms flash every 2 s | Running, nobody listening |
| solid on | Error latched (see `STATS`, clear with `CLEAR`), or the last reset was a watchdog timeout or a CPU fault; also briefly at power-up |
| off | Bootloader (the ROM does not drive it), or no power |

## Robustness

- A 2 s independent watchdog, **started by the firmware** (never through the option bytes, so the bootloader is never affected), reboots the board if the firmware hangs. The next boot reports `error=watchdog_reset`, `reset_cause=watchdog`, and the LED stays solid. Before `BOOT`/`REBOOT` the timeout is raised to about 22 s, in case the watchdog survived the software reset (the reference manual says it does not; one report says it does).
- A CPU fault (illegal instruction, bus error, unexpected interrupt) resets the board; the next boot reports `error=cpu_fault`, `reset_cause=cpu_fault` and `last_fault=mcause=… mepc=… mtval=…`.
- The firmware never waits for the PC. USB writes are all-or-nothing per frame and are skipped when the buffer is full.
- `reset_cause` names the strongest of the resets since the firmware last ran, in the order `watchdog`, `power_on`, `reset_pin`, `software`: the chip's reset flags add up, and the ROM may start the firmware with a software reset of its own (after power-up, or when the bootloader exits), so `software` is reported only when it is the only one.

## Differences from the RP2040 board

| | RP2040 board (fw 1.1.x) | CH32X035 board (fw 2.0.x) |
|---|---|---|
| USB ID | `2e8a:000a`, manufacturer `fsr_usb_rp2040` | `1a86:fe0c` (WCH's example ID, private use), manufacturer `picker` |
| Serial number | flash chip ID, 16 hex digits | chip UID, 24 hex digits |
| Extra USB interface | Raspberry Pi reset interface (picotool) | none |
| `board` | `FSR-USB-RP2040` | `ch32x035f7p6` |
| `t_us` | crystal-paced: exact to tens of ppm | jitter-free, but its scale follows the internal RC oscillator: up to about ±2 % |
| ADC | 500 kS/s, round robin, one conversion per finger in turn | 200 kS/s used, timer-paced scans, groups of up to 4 conversions per finger |
| `RATE`/`OS` limits | ADC between 732 S/s and 500 kS/s | ADC at most 200 kS/s (e.g. 2 kHz: `OS` ≤ 16; 200 Hz: `OS` ≤ 128) |
| Full scale | ADC_AVDD | VDD (the FSR supply) |
| `BOOT` | UF2 drive `RPI-RP2` (drag and drop) | ROM USB ISP `4348:55e0`/`1a86:55e0`, `fsr-hand flash`, idles out after a few seconds |
| Recovery | BOOT + RESET, or BOOT + re-plug; a blank chip starts in the bootloader | BOOT + re-plug (no RESET button) |
| Watchdog | 1 s | 2 s, software-started |
| New `INFO` keys | – | `adc`, `clock`, `clock_tolerance_ppm`, `flash_kb`, `reset_cause`, `usb_asserts`, `last_fault` |
| `fifo_over` | ADC FIFO overflows | always 0 |
| Banner after the port opens | at once | 50 ms later (so the opener's input flush cannot discard it) |

## Changes

- **2.0.0**: first firmware for the CH32X035F7P6 board. Protocol as RP2040 firmware 1.1.0, with the differences above.
