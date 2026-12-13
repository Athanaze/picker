# Camera arm firmware and USB host

**Routine updates use USB-C without pressing BOOT or RESET.** This requires the camera firmware with USB device revision 1.01 or later. A blank board and the original 1.00 release need a [one-time installation](#first-installation-and-recovery). Keep the buttons accessible for physical recovery. No external programmer is needed.

[Board and renders](../README.md) · [Unattended updates](#unattended-updates) · [Recovery](#interrupted-updates) · [Bench checks](#bench-checks) · [Python API](#central-computer) · [Protocol](#wire-protocol-cam1) · [Tests](#build-and-verification)

**Prototype status.** The firmware and installer have passed software tests. Test the complete procedure on the [unloaded first board](../BRINGUP.md#1-inspection-and-isolated-usb) before relying on remote updates. The USB connection powers the MCU independently of 12 V.

## Unattended updates

Park the mechanism where it is supported even if the servos release. Stop the process using the USB control port. Keep USB power stable. The installer stops servo pulses and relay commands. It does **not** disconnect the 6 V rails. Use independent actuator isolation if loss of holding torque or unexpected movement can cause harm. Leave the hand board in its normal application mode.

Run **one** of these from `hardware/cam_io/firmware/` in a trusted checkout after [host setup](#one-time-host-setup).

| Run on | Command |
|---|---|
| Laptop, over SSH | `./update-remote.sh pi@picker-pi` |
| Robot’s Linux computer, connected to J1 | `python3 flash.py --update` |

Replace `pi@picker-pi` with your SSH destination. The [SSH wrapper](update-remote.sh) uses key-based batch access. It stages just the [image](release/cam_io.bin), [checksum](release/SHA256SUMS), [installer](flash.py), [image checker](tests/check_image.py) and [client](../host/cam_io.py) on the robot before touching USB. It prints the installer log when it finishes and removes the temporary copy. No checkout, compiler or network listener for MCU programming is needed on the robot. For firmware development, run `make release` on the laptop first. The updater always uses `release/cam_io.bin`.

If several camera boards are connected, add `--port /dev/picker-cam-io-<UID>` to either command, replacing `<UID>` with the recorded 24-digit serial. The port is on the robot. A single board is discovered automatically.

A successful update ends with `Cam IO … is idle` and exit status 0. The robot software must explicitly configure and arm again. The installer never restarts motion or replays a previous position. A failed or lost SSH session gives an unknown outcome. Check device status before another attempt.

### One-time host setup

On the robot computer, install Python 3.10+, `tar` and `dfu-util` 0.11. For the repository’s [Raspberry Pi setup](../../../robot/pi-setup/README.md#camera-controller-updates-over-ssh), the [udev rules](../../../robot/pi-setup/99-picker-hardware.rules) provide the application symlink and group access to the USB loader. The SSH account needs `dialout` and `plugdev` respectively. Check with `id -nG` in a fresh login. The STM32 programming permission is shared with the hand board. Grant access only to trusted operators. On a Pi with these rules already installed, no rules change is needed.

For an existing Raspberry Pi OS installation, the following commands run on the **robot**. The last two are for installing the project rules from a checkout on a Pi that does not yet have them. Review existing custom serial mappings before replacing a local rules file.

```sh
sudo apt-get install dfu-util
dfu-util --version
sudo install -m 0644 ../../../robot/pi-setup/99-picker-hardware.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

Use the next USB connection for the new rules. For a direct USB connection to a Manjaro laptop, check the tty’s `uucp` group and desktop USB permissions instead. A laptop that runs the SSH wrapper only needs Bash, tar and SSH. Verify SSH key access and the host fingerprint before automation. There is no firmware signature check in the MCU. The SHA-256 file detects corruption. Obtain the image and checksum from a trusted source.

## First installation and recovery

1. Follow [inspection and isolated USB](../BRINGUP.md#1-inspection-and-isolated-usb). Disconnect 12 V and all loads. Isolate the camera board from other STM32 devices in DFU mode. Several families share the same USB programming ID.
2. Hold **BOOT** (SW1) while connecting a USB-C data cable to J1. Release BOOT once connected. If USB is already connected, hold BOOT, tap **RESET** (SW2) and release BOOT. This selects the factory ROM independently of the application.
3. From this directory run `python3 flash.py`. This lists devices without writing. Confirm one `0483:df11` with internal flash at `0x08000000` and physically identify the camera board. The ROM may advertise a family-wide flash map. The installer checks the silicon’s actual 64 KiB capacity before writing.
4. With BOOT released, run `python3 flash.py --write`. The installer verifies the flash, exits DFU and checks the application automatically. Record the **24-digit Cam IO UID** it prints. USB alone should give `power=0`, `armed=0`, both pulse widths zero and `relays=0`. The LED blinks slowly when idle, stays on when armed and blinks fast on a fault.
5. Run the [routine update](#unattended-updates) twice using just the cable. Verify the same UID returns each time before closing the enclosure.

### Interrupted updates

| Observation | Action |
|---|---|
| The application still responds | Check `python3 ../host/cam_io.py status`. Resolve the reported error and retry `--update` if needed. Revision 1.00 rejects `DFU` and requires the one-time installation above. |
| The camera is still in ROM DFU | Keep USB powered. After confirming the previous updater has exited and resolving the fault, use `./update-remote.sh pi@picker-pi --resume UID` or `python3 flash.py --resume UID` with the saved camera UID. The installer compares it against the chip before rewriting the complete image. |
| No working app or DFU device is visible | Check host permissions, data cable, 3.3 V, reset and BOOT. Use the physical procedure above. Rev C has no independent USB circuit to drive BOOT and RESET if the app cannot start. |
| A write fails despite successful enumeration | Keep loads disconnected. ST documents a host timing issue on ROM V10.1. Qualify the intended USB hub or another controller on the bench. See [AN2606, table 43](https://www.st.com/resource/en/application_note/an2606-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf#page=117). |

No automatic rollback is available. Leave readout protection, nBOOT1 and all option bytes at their factory settings. A power failure during a write can require physical recovery.

### What the update checks

1. The installer verifies the SHA-256 checksum, vectors, product and USB device revision. It refuses an ambiguous STM32 loader or camera port. It gets an exclusive advisory lock, sends `STOP`, checks idle outputs and requests `DFU`.
2. The [application](src/main.c) waits for transmission of the final status and disconnects D+ for 100 ms. A [single-use RAM request](src/startup.c) and software reset transfer control to ST system memory at `0x1FFFC800` before the watchdog starts. The Cortex-M0 maps the ROM vectors at zero. Neither the application nor its reset handler writes flash.
3. The updater follows the same physical USB port, pins the DFU device number, and compares the MCU’s 96-bit UID with the application serial. It checks ROM ID `0xA1` and the 64 KiB signature. The ROM’s USB serial alone is insufficient. The `:force` modifier is used only for a 300-byte **read** from system memory outside the ordinary flash descriptor.
4. Only internal flash at `0x08000000` is programmed. The installer compares every touched 2 KiB page, including erased padding, before issuing a separate DFU leave command. A mismatch prevents that command. The returned application must have the same UID, use the same port and report no faults or active outputs. Linux may assign a new `ttyACM` number.

See [ST AN2606 section 19](https://www.st.com/resource/en/application_note/an2606-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf#page=114) for physical boot pattern 2, HSI48, CRS and USB PA11/12. PA9/10, PA14/15 and PB6/7 are kept free for the alternate interfaces. [AN3156 sections 4–5](https://www.st.com/resource/en/application_note/an3156-usb-dfu-protocol-used-in-the-stm32-bootloader-stmicroelectronics.pdf) covers upload, download and leaving DFU. [RM0091](https://www.st.com/resource/en/reference_manual/DM00031936.pdf) covers memory remapping and device signatures. See also the [STM32F072 data sheet](https://www.st.com/resource/en/datasheet/stm32f072cb.pdf) and [pin map](inc/board_pins.h).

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

After each individual relay test, the [relay bench helper](../sim/power/relay_pickup/README.md#run-both-restart-sequences) can exercise both warm restart sequences with dummy loads. Its default invocation previews the commands offline.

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
| `DFU` | Idle only. Return one last CAM1 reply, then enter the factory USB loader. An armed or configured request returns BUSY and disarms without rebooting. Use the installer for updates. |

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

`make release` updates both the binary and its hash after the checks pass. The checked-in build used Clang 23.1.1. A different toolchain can produce different bytes. See [third-party notices](release/NOTICE.txt). The native tests exercise the C parser, debounce, all 256 switch polarities, arming, limits, trips and lease timeout. [Updater tests](tests/test_update.py) use the compiled parser over a Linux pseudo-terminal with synthetic sysfs and DFU devices. They cover tty renumbering, interrupted updates, wrong devices, idle checks and corrupt readback. The [SSH test](tests/remote_test.sh) runs the staging and cleanup logic locally with substitute transports.

For a separate test of the actual `dfu-util` 0.11 transfer code, run `python3 tests/dfuse/check.py` or pass a local `dfu-util-0.11.tar.gz` as the first argument. The [test](tests/dfuse/check.py) needs a native C compiler, `pkg-config`, libusb development headers, `readelf` and curl for the download. It links the utility to a simulated USB device with no physical USB access. The 11,564-byte release exercises six page erases, 12,288 bytes of readback and a separate exit from DFU.

None of these tests can verify the physical USB bus, suspend current, ROM behavior, clock, pin levels, PWM timing or mechanical response. Verify those on the first article.

### Cortex-M0 execution check

After the byte comparison passes, run `uv run tests/arm_smoke.py` with [uv](https://docs.astral.sh/uv/) installed. This optional test executes the released Thumb instructions using Unicorn's Cortex-M0 model. It starts from the reset vector, runs the real startup and TinyUSB initialization, checks the D+ pull-up request, GPIO modes, timer compare and prescaler writes, and exercises the main loop and SysTick handler. Each of the eight input bits must stop active PWM and relay commands. The test also injects power loss, 350 ticks of host silence and a DTR drop. The test also checks a rejected update, missing transmit completion, D+ detach, reset cause and retained request, MSP and vector handoff to a synthetic ROM entry, plus startup after DFU. It stops at the ROM entry point. CPU registers and RAM are emulated. Peripheral registers are memory-backed, clock readiness is immediate, USB CDC calls are mocked after initialization and interrupts are manually invoked. This does not simulate the electrical USB interface, real oscillators, watchdog expiry, pin waveforms or interrupt timing.
