# Camera arm firmware and USB host

This directory includes the [ready-to-flash image](release/cam_io.bin), [checksum](release/SHA256SUMS), [USB installer](flash.py), [source](src) and [tests](tests). The [Linux controller](../host/cam_io.py) uses Python 3.10+ and the standard library. J1 handles both USB control and factory DFU. No dedicated programmer is required. **Hardware validation is outstanding.** Start with a bare, unloaded board.

[Board and renders](../README.md) · [Connector guide](../media/guide.png) · [Power-up checklist](../BRINGUP.md) · [Bench checks](#bench-checks) · [Python API](#central-computer) · [Wire protocol](#wire-protocol-cam1)

## First installation and recovery

1. Disconnect 12 V, both servos and all accessory loads. Disconnect any other STM32 device in DFU mode, including the hand board. Install `dfu-util` 0.11 and ensure your account can access ST DFU devices. Use a USB-C **data** cable to connect to the computer.
2. Hold **BOOT** (SW1), press and release **RESET** (SW2), then release BOOT. On a blank board you can also hold BOOT while plugging in USB. This selects factory ROM independently of any application.
3. From this directory run `python3 flash.py`. Inspect the listing for a single ST device, `0483:df11`, internal flash at `0x08000000`. The loader checks the release hash and interrupt table. It also checks the port count and a 64 KiB flash map. DFU identifiers are shared across ST parts, so physically verify that this is the camera board. If the ROM reports a different layout, stop and investigate.
4. Run `python3 flash.py --write`. Wait for the readback comparison to pass. Keep BOOT released, then tap RESET. Check `python3 ../host/cam_io.py status`. With only USB connected the expected values include `armed=0`, `power=0`, both pulse widths zero and `relays=0`. A slowly blinking LED means idle, solid means armed and fast blinking indicates a fault.
5. Repeat steps 1–4 if flashing is interrupted or the application fails. First check the cable, 3.3 V rail, reset and BOOT pin if the ROM fails to enumerate. Never change readout protection, nBOOT1 or option bytes. The app never writes flash. Recovery assumes intact hardware and factory boot options. There is no guarantee against incorrect protection settings or hardware damage.

[ST AN2606, section 19 and table 42](https://www.st.com/resource/en/application_note/an2606-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf) specifies pattern 2 (BOOT0 high, nBOOT1 set), HSI48 + clock recovery, USB PA11/12, internal D+ pull-up and no crystal. PA9/10, PA14/15 and PB6/7 are kept free for the ROM's alternate interfaces. See the [STM32F072 data sheet](https://www.st.com/resource/en/datasheet/stm32f072cb.pdf), [pin map](inc/board_pins.h) and [reference manual RM0091](https://www.st.com/resource/en/reference_manual/rm0091-stm32f0x1stm32f0x2stm32f0x8-advanced-armbased-32bit-mcus-stmicroelectronics.pdf).

## Bench checks

The controller discovers a CDC ACM device with the product string `Picker Cam IO` and development IDs `cafe:4001`. Provide `--port /dev/serial/by-id/…` before the subcommand to select one of several. The USB serial number comes from the unique MCU ID. Obtain an assigned VID/PID before distribution. An optional [udev rule](../host/98-picker-cam-io.rules) for Linux hosts with a dialout group grants tty access, avoids ModemManager probing and adds a serial-specific symlink. Place the file under `/etc/udev/rules.d`, reload rules and reconnect. This rule applies to the application only.

### USB only

Leave 12 V disconnected. From `hardware/cam_io/firmware/` run `python3 ../host/cam_io.py watch`. This reads the contact states without configuring or arming the board. On an empty header, connect **pin 3 (S)** to **pin 2 (G)** briefly. Leave **pin 1 (V)** clear. With one closure at a time, S1 to S8 give `closed` values of 1, 2, 4, 8, 16, 32, 64 and 128.

[![S1 wiring from the measured switch, shown released with white on S and black on G](../media/switch.svg)](../media/switch.svg)

For the [measured two-wire sample](../BRINGUP.md#measured-switch-cable), fit S1 alone. Expect `closed=1` when released and `closed=0` when pressed or unplugged. For each additional switch, a transition of 1 → 0 on press means include its bit in `nc`. For 0 → 1 leave its `nc` bit clear. Investigate an unchanging input before arming.

If using powered modules, verify the pinout and 3.3 V compatibility separately. Pin 1 drops 0.22 V per mA. The [USB configuration](src/usb.c) advertises 100 mA for the **whole board**, including any modules. Never drive a switch input from 5 V or 12 V.

**Exit `watch` with Ctrl+C** before starting another client. Only one process can own the port at a time.

### Powered tests with servos disconnected

1. Leave the servos and lights unplugged. Follow [controlled 12 V tests](../BRINGUP.md#2-controlled-12-v-tests) through the supply checks. Confirm both 6 V outputs with a meter and scope. `power=1` only reports that both monitor transistors conduct.
2. Connect a scope to J5 and J6. With the measured S1 fitted and released, run the following from this directory. Expect positive 50 Hz pulses at 1500 µs and 1300 µs, then both outputs idle low after two seconds.

```sh
python3 ../host/cam_io.py drive --seconds 2 --pan-us 1500 --tilt-us 1300 --enabled 0x01 --nc 0x01 --trip 0x01
```

3. Start with S1 released again. Run the command below and press S1 while both pulses are present. Both pulse trains should stop. Expect `armed=0`, `tripped=1` and both widths zero. If the next `SET` arrives after the trip, the CLI exits with `NOT_ARMED` and status 1. Look for `fault=5` and `reason=END_STOP` in the JSON reply. Releasing S1 must leave both outputs off. Repeat the test by unplugging the two-wire S1 contact while pulses are present. Use `0x03` for all three masks only if both S1 and S2 are installed as normally closed interlocks.

```sh
python3 ../host/cam_io.py drive --seconds 5 --pan-us 1500 --tilt-us 1300 --enabled 0x01 --nc 0x01 --trip 0x01
```

4. With no accessories connected, measure each terminal block in turn. Only the selected output should switch on for one second. Both PWM channels stay off in these commands.

```sh
python3 ../host/cam_io.py drive --seconds 1 --relays 1
python3 ../host/cam_io.py drive --seconds 1 --relays 2
```

5. Return to the [dummy-load and fault tests](../BRINGUP.md#2-controlled-12-v-tests). Measure the delay for commands to stop on USB loss, timeout, STOP, a missing supply and reset. A missing PWM signal may let a servo drop a load or leave it holding its last position. Support the boom independently and disconnect power before wiring. Software interlocks are unsuitable for personnel protection.
6. Calibrate each unloaded mechanism before mounting. Determine the allowed pulse range on the actual arm, especially tilt. The CLI accepts `--pan-limits LO HI` and `--tilt-limits LO HI`. The default 1000–2000 µs range and 1500 µs test pulse do not establish safe travel.

## Central computer

Use one owner and one thread for the port. Commands are synchronous. Calling `set` sends all outputs together. Repeat at 20 Hz even when holding position. The library never retries motion, renews commands in a background thread or arms automatically. Handle `Rejected` (with a `.state` field), timeout and disconnection as a stop. Recheck the physical cause and request a fresh session explicitly. This module is independent of the old Raspberry Pi GPIO driver.

```python
# Run with hardware/cam_io/host on PYTHONPATH.
from cam_io import CamIO

def run(control_frames, pan_limits, tilt_limits):
    with CamIO() as io:
        io.configure(enabled=0x03, nc=0x03, trip=0x03,
                     pan_limits=pan_limits, tilt_limits=tilt_limits)
        io.arm()  # S1 and S2 must both be closed in this example.
        for pan_us, tilt_us, relays in control_frames:  # supplied by a 20 Hz loop
            state = io.set(pan_us, tilt_us, relays)
            # state.closed and state.active contain the latest switch bits.
        # A clean context exit sends STOP.
```

## Wire protocol CAM1

CDC ACM, DTR asserted, 115200 8N1 nominal. Send printable ASCII separated by single spaces, unsigned decimal integers and **LF only**. Maximum 63 bytes before LF. Send one command at a time and read the complete reply before sending the next. No EEPROM writes or persistent motion presets.

| Request | Effect |
| --- | --- |
| `GET` | Snapshot only. Does not extend the command timeout. |
| `CFG enabled nc trip pan_lo pan_hi tilt_lo tilt_hi` | While disarmed, install switch masks and two inclusive pulse ranges in RAM. Each range satisfies 500 ≤ low < high ≤ 2500 µs. Clears previous fault and trip history. |
| `ARM` | Requires accepted CFG, both supplies present for 100 consecutive 1 ms samples and no active selected interlocks. Outputs remain off. |
| `SET pan_us tilt_us relays` | Refresh the 350 ms lease. Zero suppresses one pulse channel. Relay masks 0/1/2/3 command neither, K1, K2 or both. |
| `STOP` | Disarm and clear the fault code. Re-arming requires fresh CFG and ARM. Trip bits remain until CFG. |

Each reply is `CAM1 result fault power armed closed active tripped pan_us tilt_us relays` followed by LF. Values describe the command state, without independent relay or servo feedback. `result` applies to this request and `fault` records a stop cause. A successful GET can still show a fault.

| Code | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Meaning | OK | BAD_FRAME | BAD_RANGE | NO_CONFIG | NO_POWER | END_STOP | NOT_ARMED | TIMEOUT | LINK_LOST | BUSY |

- Switch masks are 0–255, S1 = bit 0 through S8 = bit 7. `nc` and `trip` must be subsets of `enabled`. `closed` reports low inputs after five stable samples regardless of configuration. `active = (closed XOR nc) AND enabled`. A selected NC input trips when the wire opens. Initially `enabled=0`. The CLI drive default reports all eight as normally open with no automatic trip. Configure explicit interlocks for installed switches.
- A selected raw or debounced trip disables **both** servos and both relays. An open NC wire blocks re-arming. `tripped` latches the triggering bits. Filtering and timing add latency, including the analog switch filter and mechanical relay release.
- Faults, a malformed or out-of-range command, link loss, USB suspend/reset, missed SET or absent rail indication while armed force disarm. After a trip the MCU requires new CFG and ARM. An independent LSI watchdog has a nominal 400 ms timeout if main or SysTick stalls. Its period varies with the oscillator.
- TIM3 uses a 1 MHz counter with 20,000 ticks per frame. Compare writes load together at rollover. Disarming forces a timer update immediately and can truncate a pulse. This is a command inhibit. The regulators stay powered as long as 12 V is present.

## Build and verification

From this directory use GNU Make, curl, Python 3.10+, a native C compiler and LLVM with ARM support (Clang, LLD, llvm-size, llvm-objcopy). The first `make check` fetches hash-pinned [TinyUSB](https://github.com/hathach/tinyusb), [CMSIS Core](https://github.com/ARM-software/CMSIS_6) and [ST F0 device headers](https://github.com/STMicroelectronics/cmsis-device-f0) via [fetch.py](fetch.py). No vendor IDE is needed.

```sh
make test                  # native C tests and Linux pseudo-terminal integration
make check                 # build for Cortex-M0, inspect vectors and run tests
cmp build/cam_io.bin release/cam_io.bin
(cd release && sha256sum -c SHA256SUMS)
```

`make release` updates both the binary and its hash after the checks pass. The checked-in build used Clang 23.1.1. A different toolchain can produce different bytes. See [third-party notices](release/NOTICE.txt). The native tests exercise the C parser, debounce, all 256 switch polarities, arming, limits, trips, lease timeout, the Python client through a pseudo-terminal and synthetic DFU listings. They cannot verify the physical USB bus, suspend current, ROM flash map, clock, pin levels, PWM timing or mechanical response. Verify those on the first article.

### Cortex-M0 execution check

After the byte comparison passes, run `uv run tests/arm_smoke.py` with [uv](https://docs.astral.sh/uv/) installed. This optional test executes the released Thumb instructions using Unicorn's Cortex-M0 model. It starts from the reset vector, runs the real startup and TinyUSB initialization, checks the D+ pull-up request, GPIO modes, timer compare and prescaler writes, and exercises the main loop and SysTick handler. Each of the eight input bits must stop active PWM and relay commands. The test also injects power loss, 350 ticks of host silence and a DTR drop. CPU registers and RAM are emulated. Peripheral registers are memory-backed, clock readiness is immediate, USB CDC calls are mocked after initialization and interrupts are manually invoked. This does not simulate the electrical USB interface, real oscillators, watchdog expiry, pin waveforms or interrupt timing.
