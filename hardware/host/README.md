# fsr_hand: PC side of the FSR Hand Sensor

A Python 3.8+ library and command-line tool (`fsr-hand`) for both FSR Hand Sensor boards. It reads the four fingertip sensors, maps the board's timestamps to PC time, calibrates forces, and **flashes the firmware over USB**.

| board | folder | USB ID (firmware) | clock | flashed by |
|---|---|---|---|---|
| **FSR-USB-CH32X035** (CH32X035F7P6) | [`../fsr_usb_ch32x035`](../fsr_usb_ch32x035) | `1a86:fe0c` | internal RC, ±1.7 % | `fsr-hand flash` (WCH ROM USB bootloader) |
| FSR-USB-RP2040 | [`../fsr_usb_rp2040`](../fsr_usb_rp2040) | `2e8a:000a` | 12 MHz crystal | UF2 drive, or `fsr-hand flash` |

Both boards speak the same protocol (CSV or CRC-checked binary frames, the same commands). It is specified in each board's `firmware/PROTOCOL.md`. Both show up as the product **`FSR Hand Sensor`**, and the tool finds them by that string plus a list of allowed VID:PIDs. `1a86:fe0c` is WCH's own CDC example ID, used here as a private-use ID; it is not unique to this project, so the product string is what really selects the board.

Dependencies: `pyserial` always. `pyusb` (plus the system's libusb-1.0) only for flashing the CH32X035 board. `matplotlib` only for `plot`.

## Install

Recent Linux distributions refuse a plain `pip install` into the system Python, with `error: externally-managed-environment` (PEP 668). That includes Arch/Manjaro, Debian 12+ and Ubuntu 23.04+. Use one of these two ways:

```bash
# A) virtual environment (recommended). From the repository root:
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[flash,plot]'   # [flash] = pyusb, [plot] = matplotlib; both optional
~/.venvs/fsr/bin/fsr-hand list                                # or: source ~/.venvs/fsr/bin/activate, then fsr-hand ...

# B) no install: the distribution's packages, then run from hardware/host/
sudo pacman -S python-pyserial python-pyusb python-matplotlib   # Debian/Ubuntu: sudo apt install python3-serial python3-usb python3-matplotlib
cd hardware/host && python3 -m fsr_hand list                    # "fsr-hand X" becomes "python3 -m fsr_hand X"
```

With A, your own scripts run with `~/.venvs/fsr/bin/python`. With B, run them from `hardware/host/`, or set `PYTHONPATH=/path/to/hardware/host`. libusb-1.0 is normally installed already (Arch/Manjaro: `libusb`, Debian/Ubuntu: `libusb-1.0-0`).

**udev rule, once per PC.** It gives `/dev/fsr_hand` (the last plugged board) and `/dev/fsr_hand_<SERIAL>`, lets you use the boards and their bootloaders without sudo (also over ssh), and keeps ModemManager away from the port:

```bash
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger      # then re-plug the board
```

The file covers both boards' serial ports (`2e8a:000a`, `1a86:fe0c`), the RP2040 bootloader (`2e8a:0003`) and the CH32X035's WCH bootloader (`4348:55e0` and `1a86:55e0`; both VIDs occur). It must keep the `70-` prefix: `TAG+="uaccess"` only works from a file that sorts before systemd's `73-seat-late.rules`. If you installed the older `99-fsr-hand.rules` (host 1.x), delete it. Details are in the comments of the file.

## Command line

```bash
fsr-hand list                                   # boards found (port, serial, board), and any board in its bootloader
fsr-hand info                                   # firmware version, board, clock, pin map, counters
fsr-hand stream --rate 200 --units kohm         # print samples (Ctrl-C stops)
fsr-hand record grip.csv --duration 30
fsr-hand plot                                   # live plot (matplotlib)
fsr-hand stats                                  # device and host counters, including the measured clock drift
fsr-hand cmd "RATE 500"                         # any firmware command
fsr-hand calibrate --channel 1 --out cal.json            # first finger: makes cal.json
fsr-hand calibrate --channel 2 --update --out cal.json   # every other finger: --update adds it, keeps the rest
fsr-hand stream --units newton --cal cal.json
fsr-hand flash                                  # flash the prebuilt firmware of the board that is connected
fsr-hand flash path/to/fsr_usb_ch32x035.bin     # or a file you built (.bin or .hex; .uf2 for the RP2040 board)
fsr-hand boot                                   # just reboot into the ROM bootloader
```

- With several boards plugged in, pick one with `--serial <SERIAL>` (from `fsr-hand list`) or `--port /dev/ttyACM1`.
- `--fake` tries any command without hardware: a simulated RP2040 board, or `--fake --fake-board ch32x035` for the CH32X035 board (its clock runs 1.2 % fast, like a real RC oscillator could). `fsr-hand --fake flash FILE.bin` runs the whole flashing dialogue against a simulated CH32X035 and its bootloader.

## Flashing

No programmer is ever needed, on either board.

### CH32X035 board

**Update a running board** (nothing to press):

```bash
fsr-hand flash                                    # prebuilt hardware/fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.bin
fsr-hand flash my_build/fsr_usb_ch32x035.bin      # or any .bin / .hex
```

What it does:

1. Sends `BOOT` to the board. The firmware restarts into the chip's ROM USB bootloader (`1a86:55e0` or `4348:55e0`). If no bootloader appears within ~2.5 s, it tries the 1200-baud touch once, then asks you to unplug the board and plug it back in with BOOT held (below).
2. Polls for the bootloader every 50 ms. The bootloader gives up after a few seconds without a command and starts the old firmware again, so the tool is always already waiting.
3. Identifies the chip (CH32X035F7P6, chip `0x57` of family `0x23`) and reads its configuration, bootloader version and unique ID.
4. Erases, writes, **verifies**, and restarts the chip. It then waits for `FSR Hand Sensor` to come back and prints its board, firmware version and serial. That is the board it sent `BOOT` to (same serial), or, if it sent none, a board that was not running before. If the version the board reports is not one the image contains, it prints a warning.

**First flash of a new board, and recovery from broken firmware:** start the command first, then **hold BOOT, plug the board in, and release BOOT about 1 s later**:

```bash
fsr-hand flash          # prints "Waiting for the bootloader. Now: hold the BOOT button, plug the board in ..."
```

The chip checks the BOOT button (its USB D+ line) at power-up, before any firmware runs, so this always works, whatever the firmware does. It waits 60 s by default (`--wait`).

**Read-protected chips.** Some CH32X035 parts arrive read-protected, with a WCH test program in them. The tool sees this (`RDPR` ≠ `0xA5`) and removes the protection, which erases the whole chip. The chip only drops the read protection after a **power cycle** (reference manual V2.0 §20.5.4; a reset is not enough). So the tool asks you to **unplug the board, then hold BOOT and plug it back in**. Meanwhile it keeps the bootloader busy, so that the bootloader cannot time out and restart the chip without a power cycle. Then it flashes the board. This happens once per new chip. A chip that is only write-protected (`WRPR`) needs just a reset: the tool restarts it, and asks for a re-plug only if it does not come back by itself within 5 s.

**What it writes.** Only the code flash. The option bytes (the chip's configuration: watchdog mode, reset pin, protection) are written in exactly one case: removing read or write protection. Then only `RDPR` (→ `A5`/`5A`) and `WRPR` (→ `FF FF FF FF`) change; `USER` and `DATA` are written back exactly as read.

**Only one board in bootloader mode at a time.** The WCH bootloader has no USB serial number, so the tool cannot tell two of them apart: it stops if it sees more than one. To update one of several running boards, name it: `fsr-hand flash --serial <SERIAL>`. Running boards that you do not name are left alone. If a bootloader is already waiting when you name a board with `--serial` or `--port`, the tool stops: it cannot tell whether that bootloader is the board you named. Unplug that board (or wait ~5 s), or leave out `--serial` to flash the board in the bootloader.

Other options: `--allow-variant` also flashes other CH32X035 packages (for example a G8U6 or F8U6 dev board for early tests; the firmware uses PA0/PA1/PA4/PA5, PB12 and USB on PC16/PC17); a CH32X033 (different pinout) is always refused. Images larger than 48 KiB are refused before anything is erased. An `.elf` is refused: flash the `.bin` next to it. If a `*.sha256` file next to the image lists it, the tool says whether the hash matches.

**If something goes wrong:**

| message | what to do |
|---|---|
| `needs pyusb` | `pip install -e 'hardware/host[flash]'` in the venv, or `sudo pacman -S python-pyusb` |
| `no WCH bootloader ... appeared` | Hold BOOT while plugging in, and start the command first. `lsusb` should list `55e0` while BOOT is held at plug-in. |
| `permission denied on the bootloader's USB device` | Install the udev rule (above), or run once with sudo. |
| `2 WCH bootloaders ... are connected` | Unplug all but one board, or wait ~5 s until the others time out. |
| `A WCH bootloader ... is already waiting` | You named a board, but another board is in its bootloader. Unplug that one or wait ~5 s, or leave out `--serial`/`--port`. |
| `lost the bootloader during write` | Run `fsr-hand flash` again; if the board does not show up, hold BOOT and re-plug while it waits. |
| `verify failed at 0x...` | Run it again. Repeated failures mean the chip may still be protected. |
| `verify failed ... it needs a power cycle` | The protection was removed but the chip did not get a power cycle. Unplug it, hold BOOT, plug it back in, and run it again. |
| `WARNING: the board reports firmware ...` | The board that came back runs another version than the file holds. Check that it is the board you flashed (`fsr-hand info`). |
| `still protected after removing the protection` | Fallbacks: `wchisp config reset` ([wchisp](https://github.com/ch32-rs/wchisp), `cargo install wchisp`), or a WCH-LinkE with `wlink unprotect`. |
| board did not come back after flashing | BOOT may still have been held: release it and re-plug. The new firmware is in place. |

`wchisp flash fsr_usb_ch32x035.bin` (started while the bootloader is up) is a fallback flasher.

### RP2040 board

```bash
fsr-hand flash hardware/fsr_usb_rp2040/firmware/fsr_usb.uf2
```

It sends `BOOT`, waits for the **RPI-RP2** drive to be mounted (it looks in `/run/media`, `/media` and `/mnt`), copies the file onto it, and waits for the board to come back. On a headless PC without automount, mount the drive yourself (`lsblk`, then `sudo mount /dev/sdX1 /mnt`) and pass `--drive /mnt`. A blank or broken RP2040 board: hold BOOT and plug it in (or hold BOOT and press RESET). Copying the `.uf2` by hand, as described in the board's README, works as before.

## Python

```python
from fsr_hand import FsrHand, Calibration

with FsrHand.open() as hand:                 # finds the board by USB ID allow-list + product "FSR Hand Sensor"
    print(hand.board.key)                    # "ch32x035" or "rp2040" (hand.board is None if it cannot tell)
    hand.set_rate(500)
    s = hand.latest()                        # newest sample, never blocks (None until the first one)
    for s in hand.iter_samples(duration=1):  # every sample, in order
        print(s.t_host, s.seq, s.values, s.dropped)
```

`FsrHand.open(port=None, serial_number=None)`; `find_devices()` lists the boards (each with `.port`, `.serial_number`, `.board`). Commands: `info()`, `stats()`, `set_rate(hz)`, `set_oversample(n)`, `set_mode("csv"|"bin")`, `start()`, `stop()`, `clear_errors()`, `command("...")`, `enter_bootloader()`. `host_stats()` gives the host-side counters, including `board`, `clock_drift_ppm` and `clock_max_drift_ppm`.

**What a `Sample` contains:**

| field | meaning |
|---|---|
| `values` | Raw counts, 0..65520 per finger. 65520 means the pin is at the 3.3 V supply. |
| `ratio` | `values` scaled to 0..1. |
| `seq` | Frame counter, unwrapped. |
| `t_dev_us` | Device time of the sample in µs, unwrapped. **On the CH32X035 board its scale is off by up to ~2 %** (no crystal): use `t_host`. |
| `t_host` | That same instant on the PC clock (`time.time()` by default). It is an estimate that improves as data arrive, so it is not strictly increasing: when the clock fit is revised (once a second) the next sample can come out up to about 1 ms earlier than the one before (more if the PC clock itself steps). Order samples by `seq` (or `t_dev_us`), and do not divide by a `t_host` difference of neighbouring samples. |
| `dropped` | Frames lost just before this sample. |
| `restart` | True for the first sample after the board rebooted or the reader reconnected. |

Flashing from Python: `fsr_hand.flash.load_firmware(path)` and `flash_ch32(fw, Env.real(need_isp=True))` / `flash_uf2(...)`; the protocol client alone is `fsr_hand.ch32isp.IspSession`.

### Device time and PC time

The board stamps every sample (`t_us`) without jitter, but on its own clock. `fsr_hand.timesync.ClockSync` maps it to PC time: USB only ever adds delay, so it fits a line through the lowest `arrival - device time` of every 1 s window (the last 30 s), which also gives the clock-rate difference.

That fit rejects drift beyond a limit, so that latency noise cannot tilt it. The limit depends on the board, which `FsrHand` recognises from the USB ID, the banner and `INFO`:

- RP2040 (crystal): 500 ppm.
- CH32X035 (internal RC, ±0.8 % typical, −1.7/+1.6 % worst case): 3 %, or twice the tolerance the firmware announces in `INFO` (`clock_tolerance_ppm`) if that is larger; the drift is fitted from the second 1 s window on. Before that, the offset follows the lowest delay of the last 0.2 s. In the tests, with a 0.8–2 % clock error and a simulated USB latency tail (2 ms mean), `t_host` is within 4 ms of the truth from 0.1 s after opening (7 ms for a clock 2 % slow, beyond the datasheet's 1.7 %), within 3 ms after 2 s, and within 2.5 ms after 12 s. The very first samples have nothing to compare with: their error is their own USB delay.
- An unknown board starts at 500 ppm. If the data show a clean, steady slope beyond that (several seconds, small residuals), the limit widens by itself, up to 5 %. Latency spikes and stalls of the reading program do not trigger this.

Delay can only make a sample late, never early. So the fit is guarded in that direction:

- **The reading program stalls or falls behind.** If your program does not read for a while, Linux keeps the bytes and hands them over in one burst. Seconds whose lowest delay is well above the line are left out of the fit. A second more than 0.25 s above it is set aside, and dropped as soon as the next second is back on the line. Seconds only a little above it are rejected by a robust fit: a repeated-median slope, then only the seconds near the lower edge. The late samples still get the right `t_host`, because it comes from the line and not from their arrival time. In the tests, 1.1–5 s stalls and a reader that falls 200 ms behind and catches up keep `t_host` within 3 ms of the truth, on both boards.
- **The PC clock jumps** (`time.time()`: an NTP step, a suspend). A jump backwards is taken at once, since no delay can explain it (from 20 ms once the drift is well known, from 0.25 s before that). A jump forwards counts once two seconds in a row sit at the new level; until then it looks like a stall. The drift is kept across a jump, and also across a restart of the board's timeline (a `RATE` or `OS` change), because the clocks themselves did not change. A reconnect forgets it, since it may be another board.
- **Limit: a stall in the first ~2 s after opening.** No drift is known yet. Samples can then be off by up to the clock tolerance plus the actual drift, times the stall length. For a CH32 board at 1.7 % and a 1.5–3 s stall, that is up to 50–100 ms in simulation.

`fsr-hand stats` (`host.clock_drift_ppm`) therefore also shows how far the board's clock is off from the PC's. `host.clock_steps` counts clock jumps, and `host.clock_stall_bins` counts the seconds left out because the reader was late.

## Calibration

To convert raw counts to resistance, conductance or newtons, use `fsr_hand.calib`, or `Calibration.load("cal.json").force_n(s.values)` with a file made by `fsr-hand calibrate`. Forces are measured from the no-load (preload) reading. When the hand is open, `cal.rezero(mean_values(samples))` takes that zero again (see Calibration in the board README). It raises `ValueError`, and changes nothing, for a finger whose fit uses the absolute conductance (a power law made before host 1.1.0, for example): recalibrate that finger with `--update`. A `ChannelCal` you build by hand without `zero=` counts as absolute unless refitting its stored points on G - G0 gives back its law.

`calibrate` without `--update` refuses to overwrite an existing `--out` file (it would drop the other fingers); `--force` starts a new file on purpose. An existing `--out` that cannot be read as a calibration file (not JSON, wrong structure, or a newer format) is never updated: use another `--out`, or `--force` to replace it. An `--out` it cannot write (a read-only file, a missing or read-only folder) or cannot read is refused before any measuring: use another `--out`.

Calibration is per board and per FSR: both boards use the same 22 kΩ pull-down and the same 0..65520 scale, so the same code and file format apply.

## Tests

```bash
cd hardware/host
python3 -m pytest -q                           # system Python (Manjaro: sudo pacman -S python-pytest)
~/.venvs/fsr/bin/pip install -e '.[flash,test]' && ~/.venvs/fsr/bin/python -m pytest -q    # or in the venv
```

241 tests, all without hardware (one is skipped when pyusb is missing, one when the CH32 firmware's host build is missing):

- protocol, calibration and CLI tests, plus `tests/data/rp2040js_stream.bin` and `tests/data/ch32emu_stream.bin`: real USB output of the RP2040 firmware 1.1.0 and of the CH32X035 firmware 2.0.0, captured by each board's emulator smoke test (`firmware/test/run_emulator_smoke.sh`);
- a simulated board (`fsr_hand/fake.py`) that plays either board, including the CH32X035's drifting RC clock;
- clock sync with 0.8–3 % clock errors, latency tails, reader stalls of 1.1–5 s, a reader backlog, PC clock jumps both ways (2 s and 0.1 s), and a timeline restart that keeps the drift;
- the WCH ISP client replayed **byte for byte** against real USB sessions with CH32X035 chips logged in wchisp issues #38, #43 and #68 (`tests/data/wchisp_logged_sessions.txt`), including a read-protected chip whose verify fails;
- the whole `fsr-hand flash` dialogue against a simulated CH32X035 and its bootloader on virtual time (`fsr_hand/fake_isp.py`): update by `BOOT`, the 1200-baud fallback, first flash with the button, a read-protected factory chip (the power cycle; the bootloader kept from timing out; a chip reset without a power cycle), a write-protected chip, verify failure, wrong chip, two boards (the right one reported, a waiting bootloader refused when a board is named), a version mismatch, time-outs, a bootloader that disappears mid-write, permission errors. The fake board loads a new `RDPR` only at power-on, as the reference manual says;
- the RP2040 UF2 path against a temporary folder standing in for the drive;
- the CH32X035 firmware's own protocol core, built for Linux on a pseudo-terminal (`make host` in `../fsr_usb_ch32x035/firmware`) with its clock running 1.2 % fast: board recognised from the banner, INFO parsed, drift measured to within 600 ppm.

Not covered by tests: a real CH32X035 bootloader. No board existed when this was written, so the first real flash is also the first hardware test of `fsr-hand flash`.

## Where the ISP protocol comes from

`fsr_hand/ch32isp.py` is an independent implementation. The protocol was learned from:

- [wagiminator/MCU-Flash-Tools](https://github.com/wagiminator/MCU-Flash-Tools) `chprog.py` (MIT licence);
- [ch32-rs/wchisp](https://github.com/ch32-rs/wchisp) (GPL-2.0), read only for protocol facts; no code was copied;
- the logged sessions in wchisp issues [#38](https://github.com/ch32-rs/wchisp/issues/38), [#43](https://github.com/ch32-rs/wchisp/issues/43) and [#68](https://github.com/ch32-rs/wchisp/issues/68).
