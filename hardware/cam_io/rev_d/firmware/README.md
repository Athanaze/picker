# Cam IO Rev D firmware

The CH32X035G8R6 drives pan and tilt directly with TIM2. The Linux computer uses the existing [CAM1 commands](../../firmware/README.md#wire-protocol-cam1) over USB CDC. The controller, parser and interlocks come from [the shared controller source](../../firmware/src/controller.c). **Use the [Rev D updater](../update/README.md) for this board.** The STM32 image and DFU installer are incompatible.

**Status** · Software prototype. The host tests and emulated image pass. The first assembled board still needs USB, ISP, signal, timing and fault tests before unattended use.

## Build and test

Run these commands here on Linux. Use GNU make, a host C compiler, Python 3.10+, curl, and Clang with RISC-V support, compiler-rt sanitizers, LLD and LLVM tools. The tested compiler and linker version is 23.1.1.

```sh
make check
make check-pins
python3 -BI ../update/flash.py --check-image
```

* `make` builds `build/cam_io_d.bin` and `build/SHA256SUMS`. The shared freestanding runtime and controller build with a local startup file, linker script and polled USBFS controller driver. [fetch.py](fetch.py) downloads the pinned TinyUSB source archive, checks SHA-256 before extracting, and keeps it in the ignored build directory. Preserve [third-party notices](THIRD_PARTY.txt) with redistributed binaries.
* `make check` also runs the existing controller suite, checks the image header and USB descriptor, and runs the application, CDC stack and device driver together under AddressSanitizer and UndefinedBehaviorSanitizer. The fixture supplies synthetic register events and packets. It checks enumeration and UID, the eight GPIO inputs, both PWM registers, relays, loss of power, timeout, suspend, reset, DTR loss, missed samples and acknowledged versus unacknowledged ISP requests.
* `make check-pins` requires KiCad CLI. It exports the current schematic and compares all 28 MCU pins with the fixture's expected package mapping.
* For a separate test of the **compiled image** use [Unicorn](https://www.unicorn-engine.org/) in a disposable Python environment.

```sh
python3 -m venv build/emu
build/emu/bin/python -m pip install unicorn==2.1.4
build/emu/bin/python tests/execute.py
```

This runs the linked RV32 code from reset through USB configuration, motion commands, a switch trip and the software reset request. The harness supplies clock ticks, packet bytes and peripheral flags. It checks the exact flash register writes, then denies each handover readback in turn and verifies that the firmware stays disarmed without retrying or resetting. It does not model the analog PHY, timer waveforms, USB host timing, power transients, WCH loader or physical chip.

## Board connections

| Function | U1 package pins | GPIO and behavior |
|---|---|---|
| USB FS D− and D+ | 2, 3 | PC16, PC17. Internal 1.5 kΩ D+ pull-up at 3.3 V |
| Pan and tilt | 9, 10 | PA0 and PA1, TIM2 CH1 and CH2 |
| LIM1 through LIM4 | 13, 14, 15, 16 | PA6, PB0, PA4, PA5 |
| LIM5 through LIM8 | 17, 18, 19, 21 | PA7, PB3, PB4, PB6 |
| Relay 1 and 2 | 22, 23 | PB7, PB8 active high |
| LED | 24 | PB9 active high |
| SENSE_N | 27 | PB12 active low, pull-up enabled |

Unused shared pins stay at reset defaults, including PC10 and PC11 bonded to the USB pins. The timer divides the nominal 48 MHz HSI by 48 for 1 µs increments. A 20,000-count frame gives 50 Hz. Both compare values latch together. A trip forces an immediate update with both compares zero and both relay commands off. The 6 V supply can remain live. Support the mechanism and isolate actuator power during maintenance.

Each loop checks the free-running system counter, services at most one USB transaction and parses at most one command byte. Inputs are active low. Set the NC mask for white/common and black/NC wiring. Set only the enabled and trip bits for installed switches. Arming requires 100 ms of detected power. An active trip or loss of power stops motion. A 350 ms command lease, missed sampling interval or lost link also disarms. The watchdog has a nominal 400 ms period and shares the HSI source. Hardware pull-downs must keep the outputs off during reset and ISP.

## Allow for clock error when setting servo limits

The [WCH datasheet, table 3-9](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035DS0.PDF#page=28) specifies a calibrated HSI frequency error of **−1.7% to +1.6% from 0 to 70 °C**. The firmware uses factory calibration without runtime compensation. A faster clock shortens the pulse. At these limits a nominal 1,500 µs pulse can last about **1,476 to 1,526 µs**, and the 20 ms frame can last 19.69 to 20.35 ms. Sample, lease and watchdog durations also scale with this clock.

For a measured safe interval from L to H microseconds, set each axis's lower command limit at least to `ceil(1.016 × L)` and its upper limit at most to `floor(0.983 × H)`. As a calculation example, 1,000 to 2,000 µs becomes 1,016 to 1,966 timer counts before adding any further margin for servo variation, load or mechanical clearance. Establish actual limits with the mechanism supported and measure the pulses before loading the arm. Use the wider datasheet tolerances outside this temperature range.

## USB and first-board checks

The prototype uses development VID/PID `cafe:4001`, product `Picker Cam IO`, bcdDevice 2.00 and the three ascending ESIG words as 24 uppercase hex digits. Obtain allocated USB IDs for distribution. CDC uses EP1 IN for notifications, EP2 OUT and EP3 IN for data. The local [device driver](src/usbfs.c) implements these endpoints and EP0 using the X035 combined control registers and separate 64-byte DMA buffers.

1. With 12 V disconnected, follow [first installation](../update/README.md#first-installation-on-an-isolated-board). Hold SW1 during USB power-up to request the factory loader. Keep SW1 accessible for recovery. Avoid changing boot configuration, boot flash or protection options.
2. Verify USB enumeration with both cable orientations. Verify serial number, idle state and disabled outputs. Perform repeated software updates and verify that Linux observes ISP, verifies the image and sees the same application UID return idle.
3. The idle-only `DFU` command requests WCH ISP. The firmware waits up to 100 ms for the last reply's USB IN completion, drops the pull-up for 100 ms, then follows the [WCH SystemReset_StartMode sequence](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/SRC/Peripheral/src/ch32x035_flash.c#L751-L764). It unlocks FLASH_KEYR and BOOT_MODEKEYR in order, selects BOOT_MODE, locks the controller again and checks both LOCK and BOOT_MODE before requesting software reset. This sequence leaves option bytes untouched. If either readback fails, USB stays detached and outputs stay off. The MCU feeds its watchdog and waits for a power cycle. Use SW1 for local recovery. Qualification must show that the shipped loader actually enters USB ISP with SW1 released. A broken application or failed update may require physical recovery.
4. With loads disconnected, scope PWM and relay control during power-up, reset, ISP, command timeout, DTR drop and loss of USB or servo power. Check both pulse widths and period against a calibrated timebase. Exercise each switch including contact bounce and open NC wiring. Confirm physical outputs and interlock timing before adding servos.

See the [WCH datasheet, package and bonding notes](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035DS0.PDF#page=14), [reference manual, especially chapters 12 and 18–20](https://ch32-riscv-ug.github.io/CH32X035/datasheet_en/CH32X035RM.PDF), [WCH CDC example](https://github.com/openwch/ch32x035/blob/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM/USB/USBFS/DEVICE/SimulateCDC/User/ch32x035_usbfs_device.c) and [ch32fun boot sequence](https://github.com/cnlohr/ch32fun/blob/63a99bd407bb51a5a2e85b45a86ba0e3ea867eca/ch32fun/ch32fun.c#L2314-L2322).
