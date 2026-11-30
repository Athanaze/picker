# ch32emu: a virtual CH32X035 for firmware tests

`ch32emu` runs an **unmodified firmware ELF** for the WCH CH32X035 (QingKe V4C RISC-V) at the register level, together with a scripted USB host, so the FSR board firmware can be tested before (and without) hardware. It plays the role that [rp2040js](https://github.com/wokwi/rp2040js) played for the RP2040 board (`../../../fsr_usb_rp2040/firmware/test/`).

**What it validates:** firmware logic, interrupt handling, peripheral programming (against the reference manual), USB descriptors and enumeration, the CDC-ACM data path and the text/binary protocol.
**What it does not validate:** silicon timing (by default one instruction = one clock cycle: no flash wait states, no bus contention; RM 20.3.1 requires 3 flash wait states at 48 MHz, so real code may run several times slower and the ISR-latency and CPU-headroom numbers here are optimistic, see `cpi` below), analog behaviour (the ADC returns the numbers you inject), electrical USB (no signalling, no clock tolerance on the wire), power, and anything the reference manual does not describe. Passing here does not replace the first-board tests in `../../../docs/ch32x035_evaluation.md` §6.

## Quick start

```bash
../run_emulator_smoke.sh     # the FSR firmware (../../fsr_usb_ch32x035.elf) on the emulator, see below
./run_emulator_smoke.sh      # validation of the emulator itself: model checks, peripheral self-test, TinyUSB example
```

Both create (once) a private venv (`$CH32EMU_VENV`, default `~/.cache/ch32emu-venv`; `ensure_venv.sh`) with the hash-pinned `unicorn==2.1.4` wheel. The first runs the FSR firmware's smoke test ([below](#the-fsr-firmware-on-the-emulator)); `../run_emulator_smoke.sh --model` runs the second one first. The second one first runs `selftest_model_checks.py` (no build needed: the negative controls of the model's own checks, 5 checks: wrong flash wait states, `BOOT_MODEKEYR` without the FPEC unlock, ADC clock and power-up time, random power-on SRAM, an interrupt through an empty vector entry). Then it fetches the pinned toolchain and sources into `$TOOLS_DIR` (default `~/.cache/fsr_usb_ch32x035-tools`; same directory, toolchain and pins as `../../build.sh`), builds two firmwares and runs them:

1. `selftest/periph_selftest.c`: a bare-metal program (no SDK) that programs SysTick, TIM2/TIM3, ADC + DMA, PFIC priorities, the QingKe hardware stack (HPE), interrupt latency after `csrsi`/`csrs mstatus`, USART1, GPIO, ESIG and the BOOT_MODE reset; `selftest_periph.py` compares what it recorded with the values expected from RM V2.0 and the time model (22 checks). This is a self-consistency and regression test, not an independent check of the RM: the program, the expected values and the models come from the same author's reading of the RM.
2. TinyUSB's **unmodified** `examples/device/cdc_msc` for the `ch32x035` BSP (`build_tinyusb_example.sh`, which also refuses a modified TinyUSB or SDK tree); `smoke_tinyusb_cdc.py` enumerates it (including the stalled `DEVICE_QUALIFIER` requests and the Union-based CDC binding), opens the CDC port and checks echo, LED behaviour, SysTick and speed, also with the HSI 1.7 % fast (36 checks).

Requirements: Linux x86_64, python3 ≥ 3.10 with `venv`, a C compiler (`cc`, for the instruction counter, see below), git, curl, make.

### From Python

```python
import sys; sys.path.insert(0, "hardware/fsr_usb_ch32x035/firmware/test/emu")
from ch32emu import Machine

m = Machine("hardware/fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.elf",
            uid=bytes.fromhex("0123456789abcdef01234567"), hsi_error_ppm=+12000)
for ch, code in ((0, 1000), (1, 2000), (4, 3000), (5, 4000)):
    m.set_adc(ch, code)              # 12-bit code, a float in volts, or a function of time
assert m.usb.wait_configured(1.0)    # Linux-like enumeration
print(m.usb.vid_pid, m.usb.product, m.usb.serial)
cdc = m.usb.cdc
cdc.open(115200)                     # SET_CONTROL_LINE_STATE(DTR|RTS) + SET_LINE_CODING
m.run_for(0.1)                       # simulated seconds
print(cdc.read().decode())
cdc.write(b"INFO\n"); print(cdc.read_until(b"# INFO end\n", 0.2).decode())
cdc.write(b"BOOT\n")
assert m.run_until(lambda: m.state == "bootloader", 1.0)   # BOOT_MODE + system reset seen
```

Useful handles: `m.usb.wait_new_enumeration()` (after a reset or `m.power_on()`), `m.seconds` (device time), `m.host_seconds()`, `m.run_until(pred, timeout)`, `m.gpio["B"].history` (output edges), `m.gpio_input("A", 2, 1)`, `m.uart_text[1]`, `m.usb.events`, `m.usbfs.stats`, `cdc.rx_log`, `cdc.in_paused = True` (a host that stops reading), `cdc.touch_1200()`, `m.usb.control_sync(...)`, `m.power_on(boot_button=True)`, `m.resets`, `m.warnings`, `m.faults`, `m.symbol("name")` + `m.read_mem()`.
`Machine(..., bootloader_exit_after=4.0)` makes the (not emulated) ROM bootloader hand back to the application after 4 s, like the real ROM is reported to do (GUESS: the model restarts the application with a software reset, so it sees `RCC SFTRSTF`; how the real ROM hands over is unknown).
`Machine(..., cpi=3)` makes every instruction take 3 HCLK cycles instead of 1 (timers, SysTick and the ADC keep their real clocks): a pessimistic timing-margin run for firmware that has to keep up at 48 MHz with 3 flash wait states. `SMOKE_CPI=3 ../ch32emu_smoke.py ...` and `python -m ch32emu --cpi 3` use it.
`m.adc.by_channel` counts the conversions per ADC channel (kept across resets).
`../test_fw_emulator.py` (pytest, the FSR firmware's chip-level tests) uses this API; keep these names stable.

### Command line

```bash
python -m ch32emu FW.elf                                   # enumerate, print the USB identity and interfaces
python -m ch32emu FW.elf --adc 0=1000 --adc 4=1.65 --open --send 'INFO\n@0.05' --seconds 0.2 --dump rx.bin
python -m ch32emu FW.elf --pty ./ttyEMU                     # the CDC port as a pty, paced to real time
```

In pty mode DTR is asserted when the bridge starts (a pty has no modem lines) and a baud-rate change made by the program on the pty is forwarded as SET_LINE_CODING (so the 1200-baud touch works).

## The FSR firmware on the emulator

Two test files in the firmware's `test/` folder (`..`) run the real `fsr_usb_ch32x035.elf` here.

**`../run_emulator_smoke.sh`** runs `../ch32emu_smoke.py`, the counterpart of the RP2040 board's `rp2040js_smoke.mts`: the same command schedule plus the CH32X035-specific paths, 77 checks in 4.6 s of simulated time. The device clock (HSI) runs 1.2 % fast against the USB host throughout.

Phase 1 is the RP2040 schedule. Its received byte stream is saved to `../../build/emu/stream_dump.bin`; with `UPDATE_HOST_DATA=1` it is also copied to `hardware/host/tests/data/ch32emu_stream.bin`, which the host parser test (`tests/test_protocol.py`) reads like the RP2040 dump (`FSR_EMU_DUMP=<file>` checks a fresh one). The same ELF gives a byte-identical dump on every run. Phase 1 checks:

- **USB identity:** `1a86:fe0c`, `picker` / `FSR Hand Sensor`, serial = ESIG UID as 24 hex digits, one CDC-ACM function with 64-byte bulk endpoints.
- **Descriptors as Linux `cdc_acm` reads them:** 2 interfaces, IAD (first 0, count 2, CDC ACM) with device class EF/02/01, CDC Header 1.20, Call Management (data interface 1), ACM with line coding, Union master 0 → slave 1, interrupt IN notification endpoint; the host finds the data interface through the Union, as `cdc_acm` does.
- **EP0 STALL path:** Linux sends `GET_DESCRIPTOR(DEVICE_QUALIFIER)` (3 tries) to every full-speed bcdUSB 2.00 device behind a high-speed hub; all three are stalled and the enumeration goes on; `GET_STATUS(device)` afterwards returns `0000`.
- **Stream:** DTR → banner first (after its empty line). CSV at 200 Hz with `dt` = 5000 exactly. `t_us` counts **device** microseconds: the delay from `t_us` to arrival stays flat, while timestamps on the host's clock would drift 1.2 %.
- **ADC:** F1..F4 come from channels 0, 1, 4, 5 (PA0/PA1/PA4/PA5) with value = code × 16. Channels 2, 3, 6-9 and 15 carry decoy values that never show up.
- **Commands:** `INFO` (board, fw 2.0.0, serial, `usb_id`, `clock` HSI ±1.7 %, `clock_tolerance_ppm=17000`, `flash_kb`, pins, `reset_cause=power_on`, `usb_asserts=0`, uptime), `STATS`, `CLEAR`, unknown command → `ERR`, the tty echo of our own output ignored.
- **Rates:** `RATE 1000` (dt 1000); `OS 64` lowered to 32 at 1 kHz (200 kS/s limit); `MODE BIN` (CRC-checked frames, flags 0) and back; `RATE 2000` (OS 16, dt 500); `RATE 5000` → `ERR`; `RATE 1` → OS 64 again. The finger order and scale stay right through every change (1300 frames).
- **Port handling:** DTR off → no data. DTR on → banner, `seq` gap ≈ 200. A host that stops reading, then closes and reopens: at most one 64-byte packet before the banner. A reply flood → in-line `# ERR reply overflow` + counter. `STOP`/`START`: no data between `# OK STOP` and `# OK START` (frames already on their way when `STOP` was sent are allowed, at most 4), `seq` keeps counting, `no_host` counts the frames.
- **BOOT:** the host sees the detach 50 ms before a PFIC software reset with `FLASH_STATR.BOOT_MODE = 1`, the watchdog stretched to /256 × 4096 (~22 s), D+ released and the LED off. No other reset before it.
- **Board state:** the LED blinks at 4 Hz while streaming; PC3/PC10/PC11 are never configured; the FSR pins are analog inputs; the ADC converts exactly channels 0, 1, 4, 5 through every `RATE`/`OS` change, never 3, 7 or 11 (PA3/PA7/PC1, the ADC erratum pins); `isr_lag_max_us` ≤ 50 (3-6 measured; 12-16 with `SMOKE_CPI=2`/`3`); no model warnings.

Phase 2 starts after the emulated bootloader time-out (1 s):

- re-enumeration with the same identity, `INFO error=none usb_asserts=0`, no watchdog reset; `reset_cause=software` only shows that the firmware decodes the `SFTRSTF` flag the model sets at its assumed ROM exit (GUESS);
- a 4000 codes/s ramp on F1 reads back within 0.15 LSB of the ramp's value at `t_us`, so `t_us` is the centre of the averaging window (the window's end would be 10 LSB off);
- `REBOOT` → software reset with `BOOT_MODE = 0` → banner again;
- 1200-baud touch → `BOOT_MODE = 1` and the reset 150 ms later.

**`../test_fw_emulator.py`** (pytest, 6 tests, run by `../run_host_tests.sh` step 4 together with the smoke test): identity and `INFO`; `BOOT` → bootloader → back after the time-out with no watchdog reset; the 1200-baud touch; `REBOOT`; a sampler restart in the middle of an ADC scan (see the results below); 2 kHz binary for 1 s with the HSI 1.7 % fast.

## How it works

**CPU.** [Unicorn](https://www.unicorn-engine.org/) 2.1.4 (QEMU's TCG JIT as a library, pip wheel) with the SiFive E31 model: RV32IMAC + U-mode, which is the QingKe V4C instruction set. Alternatives considered (see also `../../../docs/mcu_simulator_comparison.md`): the `qemu-ch32v` fork has no X035 machine, a stub USB device and a stub ADC, and its licence is unclear; no other simulator with a CH32X035 or a WCH USBFS model was found; a pure-Python RV32 interpreter would be far too slow for a firmware that busy-polls at 48 MHz (Unicorn with the instruction-counting hook runs a plain loop at about 50-60 M instructions/s, measured on the shared, loaded PC; with the FSR firmware the Python peripheral models are the bottleneck). Unicorn needed five QingKe additions, done in `cpu.py`:
- vendor CSRs (0x800 `GINTENR`, 0x804 `INTSYSCR`, 0xBC0 `CORECFGR`) raise "illegal instruction" in QEMU; the exception hook decodes and emulates the instruction. Any other unknown CSR (e.g. 0x7C0 `DEBUG_CR` of the SDK's `DBGMCU_Config`) is stored, has no effect and is warned about once;
- `mtvec` mode 3 (table of absolute handler addresses, RM 7.5.3.2) is ignored by QEMU, so every csr instruction on `mtvec` is hooked;
- interrupt/exception entry is done by the emulator, not QEMU: `mepc`/`mcause`/`mstatus`, switch to M-mode, optional HPE hardware stacking of the 16 caller-saved registers (`INTSYSCR.HWSTKEN`), VTF fast vectors, vector fetch (an entry of 0, where the chip would restart silently, is reported as a fault); `mret` is hooked to pop the HPE frame and the PFIC active state, then runs natively;
- every csr instruction that can set `mstatus.MIE` (`csrw`/`csrs`/`csrwi`/`csrsi` on `mstatus`, as in `irq_restore()`) is hooked: if an interrupt is waiting, the run ends right after it and the interrupt is taken before the next instruction. If MIE ever gets set by an instruction the hook scan did not see (code copied to RAM), the interrupt is taken up to 1024 instructions late and a model warning says so;
- `wfi` is hooked: the core sleeps until an enabled interrupt is pending.

**Time.** Device time counts cycles of the 48 MHz HSI. HCLK = HSI / HPRE and one instruction takes one HCLK cycle (`cpi`, default 1; the chip needs more: 3 flash wait states at 48 MHz, RM 20.3.1, plus loads, branches and divides). A 20-line C code hook (`native.py`, compiled on first use with `cc` into `~/.cache/ch32emu/`) counts every executed instruction, so every register read (e.g. the 64-bit SysTick counter) sees the exact time, and the CPU can be stopped right after the instruction that enabled an interrupt or started a timer. Peripherals never tick: overflows, compare matches, ends of conversion and USB host actions are events scheduled at exact times; the CPU runs until the next event. The C compiler is required: without exact counts an interrupt raised by a register write could only be taken at the end of a run (and stopping Unicorn from inside a register callback makes it execute the store twice), so the emulator refuses to start instead of giving subtly wrong results.

**USB host.** `usbhost.py` behaves like Linux: waits for the D+ pull-up, 100 ms debounce, bus reset, `GET_DESCRIPTOR(device, 64)` at address 0, second reset, `SET_ADDRESS`, device/configuration/string descriptors, `SET_CONFIGURATION`; then a CDC-ACM driver with independent bulk IN (polled every 100 µs while NAKed), bulk OUT and interrupt-notification pipes, plus `SET_LINE_CODING`/`SET_CONTROL_LINE_STATE`/`GET_LINE_CODING`. It runs in host time; with `hsi_error_ppm` the device clock runs fast or slow against it, as the crystal-less CH32X035 does (HSI ±1.7 % worst case, DS Table 3-9). Transactions are instantaneous apart from an approximate full-speed bus time; DATA0/DATA1 toggles are checked on both sides.

## What is modelled

References are to the CH32X035 reference manual V2.0 (RM) and datasheet V2.3 (DS); local copies are listed in `../../../docs/ch32x035_evaluation.md` (they are not in the repository). Everything marked GUESS is not stated in the RM and is also marked in the code.

| Block | Modelled | GUESS / approximation | Not modelled |
|---|---|---|---|
| Core (RM 7.5.3) | RV32IMAC, M/U mode, `INTSYSCR` (HPE, nesting), `mtvec` modes 0/1/3, `GINTENR` (0x800) as mstatus.MIE/MPIE, `CORECFGR`, exceptions to HardFault/Ecall/BreakPoint vectors, `wfi`, interrupts taken right after the instruction that sets MIE, a zero vector entry is a fault, SRAM random at power-on (seeded) | `GINTENR` semantics from the WCH SDK (`core_riscv.h`), not the RM; CPI = 1 by default (`cpi`); PMP is QEMU's standard implementation (untested) | debug mode, `wfe`/SEVONPEND, sleep/stop power modes |
| PFIC (RM 7.5.2) | enable/pending/active registers, IPSR/IPRR, priorities, threshold, GISR, VTF, `CFGR`/`SCTLR` system reset | level-sensitive lines; preemption only with INESTEN and a lower preemption bit, and (standard RISC-V) only if the handler re-enables MIE; THRESHOLD blocks priority ≥ threshold | NMI sources, SLEEPONEXIT |
| SysTick (RM 7.5.5) | 64-bit up/down counter, HCLK or HCLK/8, compare flag + interrupt, auto-reload, INIT, software interrupt (IRQ 14) | down-count reload value with STRE | – |
| RCC (RM 3.4) | HSI, HPRE → HCLK (changes the CPU and timer clocks), clock enables (an access to an unclocked block is warned), peripheral reset bits, reset flags (POR, software, IWDG) + RMVF | HSICAL value; AHBRSTR bit for USBFS | MCO |
| FLASH (RM 20.3) | ACTLR (`LATENCY` checked against HCLK whenever either changes: warning if the clock is above what the wait states allow, RM 20.3.1), key sequences, `STATR.BOOT_MODE` + `BOOT_MODEKEYR` → a software reset enters the bootloader state | STATR as seen from user code (0x9000); `BOOT_MODEKEYR` while the FPEC is still locked (`FLASH_KEYR` not written first) works but is warned about, silicon may ignore it | programming/erase (warned and ignored), option-byte writes |
| ESIG / vendor bytes (RM 19) | UID (configurable), FLACAP (default 62 KB), option bytes read-only | chip ID 0x03570600 at 0x1FFFF704 (WCH SDK value for the F7P6, not in the RM); option byte defaults | – |
| GPIO/AFIO (RM 8.3) | ports A/B/C × 24 pins, CFGLR/CFGHR/CFGXR, INDR from injected levels or pulls, OUTDR/BSHR/BCR/BSXR, output edge history, EXTICR → EXTI edges, `AFIO_CTLR` USB PHY bits | input level of a floating pin = 0 | alternate-function routing (a peripheral never drives a pin), LCKR locking |
| EXTI (RM 7.4) | registers, software interrupt, GPIO edges → IRQs 20/40/41 | – | events / wake-up |
| ADC (RM 10) | regular group (L, SQ1..16, SCAN, CONT, DISCEN), STM32F1-style software start (SWSTART needs EXTTRIG + EXTSEL=111), ADON re-write start, external triggers TIM1/TIM2 TRGO, TIMx CCx, EXTI11, EOC + interrupt, DMA request per conversion, ALIGN, injected group (JL, JSQ, JSWSTART/triggers, JAUTO, offsets, JEOC), conversion time (SMP 4..11 + 13) × CLK_DIV; warnings for ADCCLK outside 3..6 MHz (DS Table 3-23: 8 MHz is allowed only at VDD ≥ 3.2 V, and the board's 3.3 V LDO can sit at 3.23 V) and for a conversion sooner than tSTAB after ADON 0 → 1; per-channel conversion counts | CLK_DIV decoding outside the RM table (value 3 at reset = /4); injected result → IDATARx mapping; EOC set after every regular conversion (RM 10.3.1 says "end of rule or injection channel group conversion", RM 10.2.2 (4) ties the per-conversion DMA request to EOC; STM32F1 behaviour); tSTAB = 10 µs (no value in the RM or DS); powering down (ADON = 0) in the middle of a scan rewinds the sequence, so the next trigger starts at SQ1 (`ADC.rewind_on_power_down`, False = resume where it stopped) | analog watchdogs (warned), touch key, conversion abort on sequence change, analog behaviour |
| DMA1 (RM 9) | 8 channels, P→M / M→P / M→M, sizes, increments, circular, HT/TC/GIF flags and interrupts, INTFCR; ADC → channel 1 | transfers are instantaneous | bus arbitration/priorities, transfer errors, timer/USART/SPI request lines |
| TIM1/TIM2/TIM3 (RM 12, 13) | prescaler (applied at the update, like the hardware), auto-reload with ARPE, up/down counting, repetition counter, UG/URS/UDIS/OPM, update/compare/trigger flags and IRQs, compare matches (also polled flags), TRGO (MMS) and CCx events to the ADC | OCxREF approximations for TRGO MMS 1xx | centre-aligned modes, slave/encoder modes, input capture, outputs, break/dead time, timer DMA |
| USART1-4 (RM 14) | DATAR capture (`m.uart_text`), TXE/TC always set, RX injection with RXNE + interrupt | instant transmission | baud timing, errors, DMA |
| IWDG (RM 5) | start/kick/prescaler (RM 5.3.2: /4 … /256, 111 = /256)/reload, clock HSI/1024, reset when it expires (IWDGRSTF) | – | debug freeze |
| USB host (`usbhost.py`) | Linux-like enumeration incl. 3 × `GET_DESCRIPTOR(DEVICE_QUALIFIER)` (must STALL), CDC-ACM binding through the Union descriptor, line coding/state, bulk/interrupt pipes | approximate bus timing | everything electrical, other classes |
| USBFS device (RM 18) | all device registers, DMA buffers in SRAM (EP0; EP4 at UEP0_DMA+64/+128; EP1-3, 5-7 OUT at UEPn_DMA and IN at +64), per-endpoint ACK/NAK/STALL, toggles with TOG_OK and auto-toggle (not EP0/EP4, RM 18.2.2), `INT_BUSY` (NAK while UIF_TRANSFER is set), bus reset, transfer and suspend flags → IRQ 45, bus suspend and resume (`UIF_SUSPEND` on both edges, `MIS_ST` bit 2 set while suspended; host side: `UsbHost.suspend()`/`resume()`), D+ pull-up from `DEV_PUEN` or PC17 pull-up with `UDP_PUE`=11 | a SETUP during the `INT_BUSY` pause is not answered (host retries); NYET response on a non-isochronous endpoint; the wake-up flag comes at the start of the host's resume signalling; a bus reset ends a suspend without a wake-up flag | double buffering, isochronous, EP8-15, remote wake-up and the `USBFSWakeUp` interrupt, SOF, host mode |
| WWDG, I2C, SPI, OPA/CMP, AWU, PIOC, USBPD, PWR | register storage, every first access warned | – | function |
| ROM bootloader | entering it (BOOT_MODE + software reset, a jump into 0x1FFF0000, or `power_on(boot_button=True)`) stops the CPU and detaches USB | optional time-out back to the application through a software reset (`SFTRSTF`) | the ISP protocol itself |

The emulator stops with `EmuFault` (by default) on anything the chip would fault on: illegal instructions (including M-mode CSRs from U-mode), bus errors, writes to flash or ROM, an `ebreak` (a failed TinyUSB `TU_ASSERT`), DMA outside SRAM, an interrupt or exception through a vector entry of 0. Things that run here but may fail on silicon are model warnings (`m.warnings`), and every smoke test requires none: flash wait states too low for HCLK, `BOOT_MODEKEYR` with the FPEC locked, ADCCLK out of range, a conversion before tSTAB, a channel sampled while its pin is not analog, an unclocked peripheral, unmodelled features.

## Results (2026-11-30, after the review fixes)

| Run | Result | Speed |
|---|---|---|
| `selftest_model_checks.py` (negative controls of the model's own checks) | 5/5 | < 1 s |
| `selftest_periph.py` (bare-metal peripheral self-test) | 22/22 | 25 ms simulated in < 1 s |
| `smoke_tinyusb_cdc.py`, TinyUSB `cdc_msc` @ `befe85e` (unmodified) | 36/36: enumerates as `cafe:4007` (its `DEVICE_QUALIFIER` requests stalled), ESIG serial, CDC + MSC interfaces, Union binding, line coding, DTR → LED, echo 1..64 B and 8 KiB, LED blink rates, SysTick vs time, also with HSI +1.7 % | 6.7 s simulated in 10-20 s wall (shared PC, load average 10-30; the host's bulk-IN polling dominates) |
| `../ch32emu_smoke.py`, FSR firmware 2.0.0, the prebuilt image and the one before it (`fsr_usb_ch32x035.bin` sha256 `e4ca8201…`) | 77/77 each, see [below](#the-fsr-firmware-on-the-emulator) | 4.6 s simulated in 16-40 s wall (load average 8-28) |
| same, `SMOKE_CPI=2` and `SMOKE_CPI=3` (timing margin), both images | 77/77 each; `isr_lag_max_us` 12-14 (CPI 2) and 16 (CPI 3) | 10-13 s wall |
| `../test_fw_emulator.py`, the prebuilt image | all pass | 36-45 s wall |
| `../test_fw_emulator.py::test_restart_mid_scan_keeps_finger_order` with the previous image (`7d72416b…`, no ADC reset) | fails: fingers rotated after a restart that cut a scan (the reason for the firmware change below) | 3 s |

Found by the emulator:

1. **Firmware, stage 1** (fixed): TinyUSB was compiled without `-fno-strict-aliasing` (TinyUSB's own build uses it); GCC then folded the event-queue copy in `tud_task_ext` so every USB event hit `TU_BREAKPOINT()` (an `ebreak`) at the first bus reset. Real hardware would have shown a dead USB port. The firmware Makefile now sets the flag.
2. **Model, stage 2** (fixed): the ADC model kept its place in the regular sequence when the firmware powered the ADC down (ADON = 0) in the middle of a scan, and resumed there at the next trigger. In the first smoke run, the restart for `RATE 2000` cut a scan after F3, and the remaining 572 of 1396 frames read F4, F1, F2, F3. The RM does not say what the sequencer does on power-down. "Single scan mode: performs a single conversion of all selected rule group channels" (RM 10.2.4) and the STM32F1 that this ADC follows suggest a restart at SQ1, so the model now rewinds (marked GUESS). Also fixed: an RCC peripheral reset of the ADC or of a timer left a stale scheduled event behind.
3. **Firmware hardening, stage 2**: silicon could still behave the other way, so `fsr_plat_sampler_start()` now resets the ADC through `RCC_APB2PRSTR.ADC1RST` (as WCH's `ADC_DeInit()` does) before configuring it. The first scan after any restart (`RATE`, `OS`, DMA overrun) then starts at F1 either way. `test_restart_mid_scan_keeps_finger_order` runs the firmware with `rewind_on_power_down = False` and ten restarts at 1 kHz (several of them cut a scan): the new image passes, the previous one fails. Cost: 20 bytes of flash.

Nothing else: every protocol behaviour the RP2040 board's emulator test checks also holds here.

An independent review then tightened the model and the tests: an interrupt pending while `mstatus.MIE = 0` used to be taken up to 1024 instructions after `csrsi mstatus, 8` (now right after it); the Linux `DEVICE_QUALIFIER` request and its EP0 STALL, the CDC functional descriptors and the set of converted ADC channels were not checked; the model warnings and the random power-on SRAM above are new. The FSR firmware passes all of it, also with `cpi` 2 and 3. The latency fix matters for it in one place: with the `mstatus` hook switched off, an interrupt that becomes pending inside the critical section of TinyUSB's `usbd_edpt_claim()` is taken late (and the fallback warning fires), yet the stream dump is byte-identical with and without the hook. The dump in `hardware/host/tests/data/` changed only because enumeration now has a few more control transfers.

## Files

| File | What |
|---|---|
| `ch32emu/machine.py` | memory map, bus, scheduler, time, reset, run loop, Python API |
| `ch32emu/cpu.py` | Unicorn set-up and the QingKe additions |
| `ch32emu/native.py` | the instruction-counting C hook (built on first use) |
| `ch32emu/periph/*.py` | peripheral models (core = PFIC + SysTick, system, io, analog, usbfs) |
| `ch32emu/usbhost.py` | scripted USB host and CDC-ACM driver |
| `ch32emu/__main__.py` | command line, pty bridge |
| `selftest/` | bare-metal self-test (`start.S`, `periph_selftest.c`, `selftest.ld`, `build_selftest.sh`) |
| `selftest_periph.py`, `smoke_tinyusb_cdc.py`, `selftest_model_checks.py` | the checks |
| `build_tinyusb_example.sh`, `run_emulator_smoke.sh`, `requirements.txt`, `ensure_venv.sh` | pinned builds, the one-command run, the venv |
| `../ch32emu_smoke.py`, `../run_emulator_smoke.sh` | the FSR firmware's smoke test (and its runner) |
| `../test_fw_emulator.py` | the FSR firmware's chip-level pytest tests |

## Licences

The emulator code is MIT (project licence). Unicorn (GPL-2.0, with QEMU code) is installed from PyPI into a private venv at run time and used unmodified as a library; it is not part of this repository. TinyUSB (MIT) and the WCH ch32x035 SDK (WCH licence, needed by TinyUSB's BSP) are fetched at build time and not committed; no WCH document or schematic is in the repository.
