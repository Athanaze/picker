# `fsr_usb_stm32g431` (Rev-B) Bare-Metal Bring-Up & Production Firmware

Zero-SDK, freestanding C11 bare-metal firmware for the **`STM32G431CBT6`** (`LQFP-48`, 170 MHz Cortex-M4F, 128 KB Flash, 32 KB SRAM) implementing all 4 multiphysics-verified sensor tiers, automatic Day-1 Power-On Self-Test (POST), `< 1 ms` hardware crash stop latching, crystal-less USB 2.0 FS CDC-ACM (`HSI48 + CRS`), and full wire compatibility with [`hardware/host/fsr_hand`](../../host/README.md).

Every pin, peripheral base address, register offset, DMAMUX channel, and bitfield is built directly on [`board_pins.h`](board_pins.h) and verified against ST **`RM0440` Rev 9**, **`DS12589` Rev 6**, and **`DS13476` Rev 5** (`LSM6DSVETR` / drop-in `LSM6DSVQTR`).

---

## 1. Quick Start (`make`, `make test`, `make flash`)

No vendor HAL, CubeMX, or external SDK is required. By default the `Makefile` cross-compiles with `clang` + `ld.lld` + `llvm-objcopy` (`TOOLCHAIN=gcc` is also supported for `arm-none-eabi-gcc`).

```bash
cd hardware/fsr_usb_stm32g431/firmware

# 1. Cross-compile Cortex-M4F ELF + raw .bin (clang + ld.lld, -Wall -Wextra -Werror)
make

#    Or build with arm-none-eabi-gcc:
#    make TOOLCHAIN=gcc

# 2. Verify Cortex-M4F vector table, MSP stack top, and 128 KB Flash bounds
make check-elf

# 3. Compile & run host C11 unit tests (gcc -std=c11 -Wall -Wextra -Werror)
make test
```

### Flashing Over Crystal-Less USB-DFU (`dfu-util`, No Programmer Needed)

Per ST `AN2606` Rev 71 Pattern 15, `STM32G431` has no automatic blank-flash `EMPTY` bit:

1. **Hold `SW1` (`BOOT`)** while plugging the board's USB-C cable into a 5 V USB port (`PB8-BOOT0 = 3.00 V > V_IH`), then release `SW1`.
   - Confirm `0483:df11` (`STM32 BOOTLOADER`) appears in `lsusb` or `dfu-util -l`.
   - *(On a board already running this firmware, you can also send `DFU` over the USB CDC terminal — the firmware cleanly reboots into ST's ROM USB-DFU at `0x1FFF0000` without touching `SW1`!)*
2. Flash and auto-boot the firmware:
   ```bash
   make flash
   # Runs: dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D build/picker_revb.bin
   ```

### Verified Footprint (`clang 23.1.1` + `ld.lld`, `-Os`)

| Memory Region | Used | STM32G431CBT6 Capacity | Utilization |
|---|---:|---:|---:|
| **Flash (`.isr_vector` + `.text` + `.rodata` + `.data`)** | `22,560 B` (`22.0 KB`) | `131,072 B` (`128 KB`) | `17.2%` |
| **Static SRAM (`.data` + `.bss` + `.noinit`)** | `2,928 B` (`2.86 KB`) | `32,768 B` (`32 KB`) | `8.9%` (`> 29 KB` stack headroom) |

---

## 2. 4-Tier Hardware Architecture

| Subsystem | Source Files | Verified Hardware Configuration |
|---|---|---|
| **Startup & Register Map** | [`stm32g431cb.ld`](stm32g431cb.ld), [`inc/stm32g431_regs.h`](inc/stm32g431_regs.h), [`src/startup_stm32g431.c`](src/startup_stm32g431.c) | `FLASH 128K @ 0x08000000`, `SRAM 32K @ 0x20000000` (`_estack = 0x20008000`), FPU `CPACR CP10/CP11` enabled before `main()`, `.noinit` clean DFU magic jump, `EXTI0`/`EXTI1`/`DMA1_CH1`/`DMA1_CH4`/`USB_LP` vectors |
| **Clocks & Timebase** | [`inc/clocks.h`](inc/clocks.h), [`src/clocks.c`](src/clocks.c) | `HSI16 -> PLL 170 MHz` (Range 1 Boost `PWR_CR5.R1MODE = 0`, 4 Flash wait states, RM0440 §6.1.5 two-step `HPRE` ramp), crystal-less `HSI48 + CRS` USB SOF sync (`RELOAD = 47999`), `TIM2` 32-bit `1 MHz` (`1 µs`) shared clock |
| **Tier 1 & 4 — 4× FSR + Rails** | [`inc/adc_fsr.h`](inc/adc_fsr.h), [`src/adc_fsr.c`](src/adc_fsr.c) | `ADC1` (`42.5 MHz`) + `DMA1_CH1` (`DMAMUX1 = 5`) + `TIM3_TRGO` (`500 Hz` default, `1–1000 Hz`), `247.5`-cycle sample time on `IN1..IN4` (`F3, F4, F1, F2` remapped to `[F1..F4]`), `IN14` (`VBUS/2`), `IN18` (`VREFINT`), `IN16` (`V_TS`); `4×` HW OSR default (`OVSR=4×, OVSS=2`, switchable to `16×`); `FAULT_FSR_SHORT (>4000)` / `FAULT_FSR_OPEN`; per-finger 8-point piecewise-linear force LUT |
| **Tier 2 — 6-Axis `LSM6DSVETR`** | [`inc/imu_lsm6dsv.h`](inc/imu_lsm6dsv.h), [`src/imu_lsm6dsv.c`](src/imu_lsm6dsv.c) | `SPI1` @ `10.625 MHz` (`170 MHz / 16`) with mandatory `GPIO_SPEED_MEDIUM` (`0b01`) on `PA4–PA7`, `DMA1_CH2/CH3` (`DMAMUX1 = 10/11`), checks `WHO_AM_I == 0x70`, `±16 g` / `±4000 dps` @ `3840 Hz`, `INT1` (`PF0 EXTI0`, `SYSCFG_EXTICR1 = 0x0055`) `4.0 g` (`WU_INACT_THS_W = 125 mg/LSB`, `WK_THS = 32`), `DUR = 2` (`0.52 ms < 1 ms` latch), `< 0.3 µs` `EXTI0_IRQHandler` emergency latch, 1-second stationary startup bias calibration, `460–750 Hz` screw-PdM Goertzel monitor |
| **Tier 3 — Top-Port `ZTS6216` Mic** | [`inc/mic_audio.h`](inc/mic_audio.h), [`src/mic_audio.c`](src/mic_audio.c) | `OPAMP3` Inverting PGA (`VP_SEL = 00 PB0`, `VM_SEL = 10`, `OPAINTOEN = 1 -> ADC2_IN18`, live `-15×` / `-31×` / `-63×`), `ADC2` `256 kSPS` (`TIM6_TRGO`) circular ping-pong `DMA1_CH4` (`DMAMUX1 = 36`), folded 129-tap `12 kHz` Blackman `8×` decimation FIR -> `32 kHz` (`< 0.10 dB` ripple `0–8 kHz`, `-94.1 dB @ 21 kHz` servo PWM), real-time RMS floor & `1–6 kHz` PdM band RMS |
| **Tier 4 — USB CDC-ACM & Qwiic** | [`inc/usb_cdc.h`](inc/usb_cdc.h), [`src/usb_cdc.c`](src/usb_cdc.c), [`inc/i2c_qwiic.h`](inc/i2c_qwiic.h), [`src/i2c_qwiic.c`](src/i2c_qwiic.c), [`src/post.c`](src/post.c), [`src/protocol.c`](src/protocol.c) | Native STM32G4 USB 2.0 FS CDC-ACM (`0483:5740`, product `"FSR Hand Sensor"`, 16-bit packed PMA @ `0x40006000`, internal D+ pull-up via `BCDR.DPPU`), `PA9`/`PA10` strictly untouched, `I2C1` on `PA15/PB7` (`AF4`, `100 kHz`), automatic boot POST & interactive CLI |

---

## 3. LED Blink Codes (`D2` Green `STAT` / `D3` Red `FAULT`)

| LED Pattern | Meaning | Action |
|---|---|---|
| **`D2` Green: 3 fast flashes** on boot, then **1 Hz slow heartbeat** | **POST PASS** (idle, ready for commands) | Board healthy — connect via USB CDC (`/dev/ttyACM0`). |
| **`D2` Green: 5 Hz fast flicker** | **Streaming active** (`CSV`, `BIN`, or `FULL`) | Normal high-rate telemetry transmission. |
| **`D3` Red: SOLID ON** (latched in `< 5 µs`) | **Emergency crash impact latch (`INT1` `>= 4.0 g`)** or `FAULT_FSR_SHORT` (`> 4000`) | Inspect robot / finger cable; send `CLEAR` over USB CDC to reset latch. |
| **`D3` Red: 1 blink** on boot | **POST FAIL — Supply rail** (`+3V3` outside `3.15–3.45 V` or `VBUS` outside `4.60–5.40 V`) | Check USB port/cable voltage and `U2` (`XC6206`). |
| **`D3` Red: 2 blinks** on boot | **POST FAIL — IMU** (`LSM6DSVETR` `WHO_AM_I != 0x70`, `|a|` out of `0.9–1.1 g`, or board moved during 1 s startup cal) | Keep board still during boot or inspect `U3` SPI1 solder joints. |
| **`D3` Red: 3 blinks** on boot | **POST FAIL — FSR short** (`raw12 > 4000` on `J1–J4`) | Unplug finger cables one by one to isolate pinched wire. |
| **`D3` Red: 4 blinks** on boot | **POST FAIL — Mic / `OPAMP3`** (`ZTS6216` dead or railed) | Check `MK1` / `R19`–`R20` bias (`PB0 ≈ 1.65 V`). |
| **`D3` Red: 5 blinks** on boot | **POST FAIL — `J6` Qwiic `I2C1` bus stuck LOW** | Unplug external Qwiic device and check `R21`/`R22` pull-ups. |

---

## 4. USB CDC-ACM CLI & Telemetry Protocol

Open `/dev/ttyACM0` (115200 8N1, LF or CRLF line endings; baud rate is ignored by USB CDC except `1200` baud + DTR drop which triggers DFU reboot).

### Diagnostic & Control Commands

| Command | Response / Behavior |
|---|---|
| `POST` | Re-runs full 6-gate hardware self-test and returns one JSON line (`"cmd":"POST"`). |
| `STATUS` | Returns live 4-tier telemetry snapshot JSON (`"cmd":"STATUS"`). |
| `STREAM [ON\|OFF\|CSV\|BIN\|FULL]` | Starts/stops telemetry streaming (`CSV` = `seq,t_us,f1,f2,f3,f4`; `BIN` = 24-byte `0xA5 0x5A` CRC-16 frame compatible with `fsr_hand`; `FULL` = 42-byte `0x03` 4-tier FSR+IMU+Mic+Rails frame). |
| `MODE CSV\|BIN\|FULL` | Selects framing mode without toggling streaming (`fsr_hand` compatible). |
| `START` / `STOP` | Starts / stops streaming (`fsr_hand` compatible). |
| `RATE <1..1000>` | Sets `TIM3` `ADC1` scan frequency in Hz (default `500`, EM-verified range `200–1000 Hz`). |
| `OS <1..256>` | Sets `ADC1` hardware oversampling ratio (`4` default, `16` for ultra-low-noise weak-signal mode). |
| `GAIN 15\|31\|63` | Switches `OPAMP3` inverting PGA gain live (`-15×` crash mode, `-31×` PdM mode, `-63×` high gain). |
| `CAL [SHOW\|RESET\|IMU\|SET <ch> <idx> <raw12> <force_mn>]` | Shows/resets per-finger 8-point piecewise-linear FSR LUT, updates a single calibration point (`ch=0..3, idx=0..7`), or re-runs 1-second stationary IMU bias calibration. |
| `I2C_SCAN` | Probes `J6` Qwiic `I2C1` (`0x08..0x77`) and returns `{"cmd":"I2C_SCAN","bus_ok":...,"count":...,"addrs":[...]}`. |
| `INFO` / `STATS` | Emits `fsr_hand`-compatible `# INFO begin ... # INFO end` and `# STATS ...` lines. |
| `CLEAR` | Clears `EXTI0` crash latch, turns off `D3` Red `FAULT` LED, and clears restart flag. |
| `DFU` (or `BOOT`) | Flushes USB TX, disconnects D+ pull-up, and reboots cleanly into ST ROM USB-DFU (`0483:df11`). |
| `HELP` | Prints command list. |

### Example `POST` / `STATUS` JSON Payload

```json
{"cmd":"POST","pass":true,"vdda_mv":3302,"vbus_mv":5012,"temp_c_x10":312,"imu_ok":true,"imu_who_am_i":112,"imu_who_am_i_hex":"0x70","imu_accel_mg":[2,-5,1001],"imu_accel_norm_mg":1001,"imu_gyro_bias_mdps":[120,-80,45],"imu_crash_latched":false,"mic_ok":true,"mic_gain_x":-15,"mic_rms_lsb":18,"mic_band_rms":12,"fsr_raw12":[4,3,5,2],"fsr_force_mn":[0,0,0,0],"fsr_short_mask":0,"fsr_open_mask":0,"i2c_ok":true,"i2c_addrs":[],"uptime_us":1254300}
```

---

## 5. Host Unit Tests (`tests/test_firmware.c`)

`make test` compiles the **actual firmware driver modules** (`clocks.c`, `adc_fsr.c`, `imu_lsm6dsv.c`, `mic_audio.c`, `i2c_qwiic.c`, `usb_cdc.c`, `post.c`, `protocol.c`) with `-DHOST_TEST` against an in-RAM mock STM32G431 register block and verifies **196 assertions**:

1. **RM0440 Rev 9 Registers & Driver Inits:** Base addresses, struct offsets (`PWR_CR5 = 0x80`, `USB_BCDR = 0x58`, etc.), Range 1 Boost (`R1MODE = 0`), `FLASH_ACR = 4WS`, `170 MHz` PLL, `HSI48 + CRS` USB SOF, `OPAMP3_CSR` (`-15×`/`-31×`, `OPAINTOEN = 1`), `DMAMUX1` (`5/10/11/36`), `SYSCFG_EXTICR1 = 0x0055`, `ADC1` `247.5`-cycle SMP + `4×`/`16×` OSR, `SPI1` `MEDIUM` speed (`0b01`), and `PA9`/`PA10` untouched.
2. **129-Tap `12 kHz` Blackman `8×` FIR:** Symmetry, unity DC gain, passband `< 0.5 dB` (`0–8 kHz`), stopband `> 60 dB` (`18–128 kHz`), `21 kHz` servo PWM `> 90 dB` (`-94.1 dB`), and end-to-end time-domain `256 -> 32 kSPS` decimation tone recovery.
3. **FSR400B Calibration, Rails & Faults:** 8-point piecewise-linear LUT interpolation + live host updates, `IN1..IN4 -> [F1..F4]` rank remapping (`0..65520`), ratiometric `VREFINT`/`VBUS`/`V_TS` scaling, `FAULT_FSR_SHORT`, and `FAULT_FSR_OPEN`.
4. **IMU Calibration & Crash Latch:** 1-second stationary bias calibration + motion rejection, `±16 g` saturation logging, and `< 5 µs` `EXTI0_IRQHandler` `D3` Red `FAULT` LED latch + `CLEAR`.
5. **USB Descriptors, Framing & POST:** Exact 18 B device + 67 B CDC-ACM configuration descriptor walk, CRC-16/CCITT-FALSE (`"123456789" == 0x29B1`), `0x01`/`0x03`/CSV encoders, all 6 POST pass/fail gates, and CLI command handling.
