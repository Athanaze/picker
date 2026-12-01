# `fsr_hand`: Host Python Library & CLI for the FSR Hand Sensor

A Python 3.8+ library and command-line tool (`fsr-hand`) for streaming fingertip FSR readings over USB CDC-ACM, mapping device timestamps (`t_us`) to PC time (`t_host`) with drift- and stall-tolerant clock sync, calibrating per-finger force curves against a kitchen scale, and plotting live contact forces.

> **Current PCB (`STM32G431CBT6` Rev-B2):** See [`../fsr_usb_stm32g431/README.md`](../fsr_usb_stm32g431/README.md). Rev-B2 uses the same `22 kΩ` ratiometric FSR400B divider (`0..65520` scaled raw counts / 12-bit `ADC1` with `4×` hardware oversampling) and flashes directly over USB via **ST ROM USB-DFU** (`dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D <fw.bin>`, holding `SW1` while plugging USB-C per ST AN2606 Pattern 15). `fsr_hand` also retains legacy flashing/protocol support and 240+ offline unit tests for the original `FSR Hand Sensor` USB CDC wire protocol.

Dependencies: `pyserial` always; `matplotlib` only for `plot`; `pyusb` (plus libusb-1.0) only for legacy `fsr-hand flash`.

---

## Install

On modern Linux distributions (PEP 668 externally managed Python), install into a virtual environment:

```bash
# A) virtual environment (recommended), from the repository root:
python3 -m venv ~/.venvs/fsr
~/.venvs/fsr/bin/pip install -e 'hardware/host[plot]'           # add [flash,plot] if using legacy ISP flasher
~/.venvs/fsr/bin/fsr-hand list                                 # or: source ~/.venvs/fsr/bin/activate, then fsr-hand ...

# B) system packages without pip install:
sudo pacman -S python-pyserial python-matplotlib               # Debian/Ubuntu: sudo apt install python3-serial python3-matplotlib
cd hardware/host && python3 -m fsr_hand list
```

**udev rule (once per Linux PC):** Creates `/dev/fsr_hand` and `/dev/fsr_hand_<SERIAL>`, grants non-root USB access, and keeps ModemManager off the port:

```bash
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger    # then re-plug the board
```

---

## Command Line

```bash
fsr-hand list                                   # connected boards (port, serial, board type)
fsr-hand info                                   # firmware version, board, clock, pin map, counters
fsr-hand stream --rate 200 --units kohm         # live fingertip resistance (Ctrl-C stops)
fsr-hand record grip.csv --duration 30          # log timestamped samples to CSV
fsr-hand plot                                   # live 4-finger matplotlib trace
fsr-hand stats                                  # device & host counters, measured clock drift
fsr-hand cmd "RATE 500"                         # send a raw command to the board
fsr-hand calibrate --channel 1 --out cal.json            # first finger: creates cal.json
fsr-hand calibrate --channel 2 --update --out cal.json   # each remaining finger: --update merges cleanly
fsr-hand stream --units newton --cal cal.json   # calibrated live forces in newtons
```

- Select a specific board with `--serial <SERIAL>` or `--port /dev/ttyACM1`.
- Try every command without hardware using `--fake` (e.g., `fsr-hand --fake stream --units kohm`).

---

## Python API

```python
from fsr_hand import FsrHand, Calibration

with FsrHand.open() as hand:                 # discovers board by product "FSR Hand Sensor" + VID:PID allow-list
    hand.set_rate(500)
    s = hand.latest()                        # newest sample, non-blocking (None until first sample)
    for s in hand.iter_samples(duration=1):  # every sample in order
        print(s.t_host, s.seq, s.values, s.dropped)
```

| `Sample` field | Meaning |
|---|---|
| `values` | Raw counts `0..65520` per finger (`65520` = pin at `+3V3` supply, `FAULT_FSR_SHORT` above `64000`) |
| `ratio` | `values` scaled to `0..1` |
| `seq` | Unwrapped frame counter |
| `t_dev_us` | Device timestamp in µs (on Rev-B2 `STM32G431`, unified 32-bit `TIM2` locked to USB SOF via CRS) |
| `t_host` | Mapped PC clock timestamp (`fsr_hand.timesync.ClockSync`, robust to USB latency tails, reader stalls & NTP jumps) |
| `dropped` | Frames lost immediately before this sample |
| `restart` | `True` on the first sample after reboot or reconnect |

---

## Calibration

Use `fsr-hand calibrate` against a kitchen scale to fit each mounted finger's force curve (accounting for curved TPU fingertip preload):

```bash
fsr-hand calibrate --channel 1 --out cal.json
fsr-hand calibrate --channel 2 --update --out cal.json
fsr-hand calibrate --channel 3 --update --out cal.json
fsr-hand calibrate --channel 4 --update --out cal.json
```

In Python, load with `cal = Calibration.load("cal.json")`, re-zero the no-load preload whenever the hand is open with `cal.rezero(mean_values(samples))`, and convert with `cal.force_n(s.values)`.

- `calibrate` without `--update` refuses to overwrite an existing `--out` file (pass `--force` to start fresh).
- Calibration uses the ratiometric `22 kΩ` pull-down curve and `0..65520` normalized scale, so calibration files work identically across boards.

---

## Flashing Firmware

- **Rev-B2 `STM32G431CBT6` board (recommended):** Uses ST's built-in crystal-less ROM USB-DFU bootloader (`0483:df11`, AN2606 Pattern 15 — no programmer required). Hold **`SW1` (`BOOT`)** while plugging in USB-C, release once `0483:df11` appears in `lsusb`, and flash with `dfu-util`:
  ```bash
  dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D build/picker_revb.bin
  ```
  See [`../fsr_usb_stm32g431/README.md#3-crystal-less-rom-usb-dfu-flashing-zero-programmer-needed`](../fsr_usb_stm32g431/README.md#3-crystal-less-rom-usb-dfu-flashing-zero-programmer-needed) for details.
- **Legacy `fsr-hand flash`:** Retained in `fsr_hand/flash.py` and `fsr_hand/ch32isp.py` for backward compatibility with earlier prototype boards (`--fake flash` exercises the full state machine offline).

---

## Tests

```bash
cd hardware/host
python3 -m pytest -q
```

240+ offline unit tests cover the CSV/binary protocol parser, calibration & re-zeroing, drift/stall/jump-tolerant `ClockSync`, CLI commands, simulated boards (`fsr_hand/fake.py`), and recorded bootloader protocol vectors (`tests/data/`).
