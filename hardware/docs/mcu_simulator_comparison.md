# MCU choice vs. simulator support for the FSR-USB board

Date: 2026-11-30. This compares the current choice, the CH32X035F7P6, with the chips that have some kind of PC simulator.

The questions:

1. Is there a chip about as cheap as the CH32X035 that has a **full simulator for our application**?
2. Is the CH32 really cheaper than the STM32?

**Method.** The work covered three research areas, and a second agent checked each one independently:

- browser and JavaScript simulators: rp2040js, Wokwi, Velxio, simavr and similar;
- system emulators: Renode, QEMU and its forks, Proteus, PICSimLab and similar;
- whole-board cost of the CH32 against every STM32 that qualifies.

Every board total below was recomputed by the checking agent from freshly fetched JLC parts-API data (2026-11-30) and reproduced to the cent. LCSC prices agree within 1 %.

**Fee model.** This is JLC's "PCB Assembly Cost" page, updated Oct 22, 2026:

| Item | Cost |
|---|---|
| PCB (5 pcs, 2-layer) | $2.00 |
| Setup | $8.18 |
| Stencil | $1.53 |
| Each Extended part type (Basic and Preferred are exempt) | $3.07 |
| Each solder joint | $0.0016 |
| X-ray, for QFN and other leadless parts | $1.64 per board |

- Every CH32 and STM32 board pays the same fixed **$17.85**: PCB, setup, stencil and 2 Extended fees (the MCU and the USB-C C2765186).
- All totals leave out the optional $0.45 placement confirmation. The $22.89 / $25.13 in [`ch32x035_evaluation.md`](ch32x035_evaluation.md) is $22.44 / $24.68 plus that $0.45.

**What "full simulator for our application" means here.** The simulator has to meet all four of these:

- **(a)** It runs the unmodified firmware binary of that chip on a PC.
- **(b)** It emulates the chip's USB device controller well enough that CDC-ACM enumerates and exchanges data with a scripted host or the real Linux host.
- **(c)** A test can inject ADC readings on several channels.
- **(d)** It is free and runs headless on Linux.

The reference is what the RP2040 rev 1.0 firmware already passes in rp2040js ([`../fsr_usb_rp2040/firmware/test/rp2040js_smoke.mts`](../fsr_usb_rp2040/firmware/test/rp2040js_smoke.mts)). There the real .uf2 runs, CDC enumerates, ADC values are injected, the CSV stream and the commands are checked, and reboot-to-bootloader is exercised.

---

## 1. Short answers

**Q1: Is there a chip about as cheap as the CH32X035 with a full simulator?** No.

- **The only full simulator found is RP2040 + rp2040js.** It is free, MIT-licensed and already proven on our exact firmware. Its cheapest board is **$29.25 / $34.32** (2 / 5 boards), which is **+$6.80 / +$9.51** over the CH32. If JLC X-rays the QFN it becomes **+$10.08 / +$17.71**. That cheapest variant also needs a crystal that is outside Raspberry Pi's spec.
- **The cheapest chip with a credible path to a full simulator is the STM32F042F6P6TR** (or an STM32F072) in Renode 1.17.1. It costs **+$2.6 to +$3.0** per 2-board order and **+$6.4 to +$6.9** per 5-board order.
  - Every piece exists upstream in Renode, but nobody has yet connected Renode's new STM32 USB model to the F0 chips. That makes it **unproven**: it is a 17-line overlay that has not been run.
  - Even if it works, it cannot exercise reboot into the ROM DFU bootloader.
- **Everything else** either has USB only through Wokwi's closed cloud Serial Monitor (ESP32-C3/S2, RP2354), or costs far more (ATmega32U4, STM32L552, nRF52840).

**Q2: Is the CH32 really cheaper than the STM32?** Yes, at both order sizes. No STM32 that meets the requirements (crystal-less USB plus a ROM USB bootloader) comes out cheaper.

| Board | 2 boards | 5 boards | Δ vs CH32 (2 / 5) |
|---|---|---|---|
| **CH32X035F7P6** (TSSOP-20) | **$22.45** | **$24.81** | baseline |
| STM32F072VBT6 (LQFP-100). Cheapest STM32 overall, but an unusually cheap listing | $24.64–24.94 | $30.07–30.53 | +$2.2–2.5 / +$5.3–5.7 |
| STM32F042F6P6TR (TSSOP-20). Cheapest small-package STM32 | $25.01–25.43 | $31.20–31.66 | +$2.6–3.0 / +$6.4–6.9 |
| STM32F072C8T6 (LQFP-48). The earlier alternative | $27.08–27.50 | $36.45–36.88 | +$4.6–5.1 / +$11.6–12.1 |

The ranges come from three independently written cost scripts whose passive parts differ slightly.

The whole difference is the chip price times the number of boards, plus a few capacitors and joints:

- about **$1.1 per board** against the cheapest STM32;
- about **$2.3 per board** against the F072C8T6.

**Recommendation: stay with the CH32X035F7P6.** The reasons and the numbers are in §5.

---

## 2. Ranked table: chips with a simulator

**How the table is ranked:** first by how close the simulator comes to the full bar, then by board cost. The CH32 is listed first as the reference.

**Column meanings:**

- **Δ** is measured against the CH32 at **$22.45 / $24.81**. The F072VBT6 row is the exception: its source scripts compared against their own CH32 BOMs ($22.37 / $24.55 or $22.45 / $24.81).
- **"X-ray?":** JLC's per-part `xrayFlag` is *false* for every QFN that was checked, yet the fee page says QFN parts are X-rayed. So "uncertain" rows show both totals.
- **Prices:** chip prices are for quantity 1 (JLC, 2026-11-30). "Ext" means Extended, which costs one $3.07 fee per order.

| # | Chip (LCSC) | Simulator, cost | Sim grade: what is missing | Chip $ / JLC class | Extra parts vs CH32 board | X-ray? | USB flash, no programmer | Board 2 / 5 | Δ vs CH32 (2 / 5) |
|---|---|---|---|---|---|---|---|---|---|
| ref | **CH32X035F7P6** (C56121189) | qemu-ch32v (lintel; QEMU 10.2.2 overlay) | **None for our app.** It has no X035 machine (use `ch32v103`, which has "significant peripheral differences"), USB device mode is a stub, the ADC is a stub that returns 0x123, and the licence is unclear | $0.505 / Ext (748 in stock) | none | No (TSSOP) | Yes: WCH ROM USB ISP (wchisp) | **$22.45 / $24.81** | 0 |
| 1 | **RP2040** (C2040) | **rp2040js** (MIT, free, Node). Also Wokwi Pico (cloud) | **Full, proven on our .uf2** (36 checks). The test works around three gaps: the ADC round-robin mask bug (`adc.ts:151`), DMA CHAN_ABORT, and a watchdog that only logs instead of resetting. Single core only | $1.089 / Ext | 12 MHz crystal and QSPI flash, plus caps. Cheapest variant: Basic C9002 crystal (out of RPi spec) and Ext P25Q16H flash | Uncertain (QFN) | Yes: ROM UF2 (BOOTSEL) | Cheapest: $29.25 / $34.32 (+X-ray $32.53 / $42.52). Rev 1.0 in spec: $34.58 / $45.61 (+X-ray $37.86 / $53.81) | **+$6.80 / +$9.51** (with X-ray +$10.08 / +$17.71). Rev 1.0: +$12.13 / +$20.80, up to +$15.41 / +$29.00 |
| 2 | **STM32F042F6P6TR** (C2969989) | **Renode 1.17.1** (MIT, free, headless, Robot Framework) | **Partial today; might reach full.** The STM32_USB model (same USB FS block and 1 KB packet memory) and the in-simulator CDC host USB_UART are upstream and proven on the STM32L552. On F0 the USB is only a placeholder, so it needs our overlay plus an RCC HSI48RDY read hook, which is **unrun**. ADC injection works (`adc SetVoltage µV ch`). Reboot into the ROM DFU cannot be simulated (no system-memory image) | $1.785 / Ext (2,794) | VDDA 1 µF + 100 nF, NRST 100 nF, BOOT0 button + 10 k. No crystal (HSI48 + CRS) | No (TSSOP) | Yes: ROM USB DFU (AN2606, V10.1 supports the PA11/12 remap on TSSOP-20). BOOT0 needed: user code cannot jump to the bootloader (empty check) | $25.01–25.43 / $31.20–31.66 | **+$2.56–2.98 / +$6.39–6.85** |
| 3 | **STM32F072** VBT6 (C713240) / C8T6 (C80488) | Renode 1.17.1 (upstream `stm32f072.repl`, upstream ADC test `STM32F072b.robot`) | Same as #2 (same USB overlay, unrun) | VBT6 $1.396 (6,977; anomalously cheap) / C8T6 $2.766; Ext | 5–6 × 100 nF, 1 µF, BOOT0. No crystal | No (LQFP) | Yes: ROM USB DFU. Firmware can jump to it (no empty-check limit) | VBT6 $24.64–24.94 / $30.07–30.53. C8T6 $27.08–27.50 / $36.45–36.88 | VBT6 +$2.2–2.5 / +$5.3–5.7. C8T6 +$4.6–5.1 / +$11.6–12.1 |
| 4 | FCM32F042F6P6 (C5160546), Flashchip clone of the STM32F042 | Renode, same as #2 (it models the *STM32*, not the clone) | Partial and unproven. Clone fidelity is unknown, and the docs are in Chinese only | $0.791 / Ext (1,624) | same as #2 | No | **Unknown**: the datasheet says only "Boot loader in System Memory" | $23.44 / $26.69 | +$0.99 / +$1.88 |
| 5 | ESP32-C3-WROOM-02-N4 module (C2934560) | **Wokwi** (closed source, cloud only via wokwi-cli). Free tier 50 sim-min / 30 days with 5-min sessions; Hobby €7, Hobby+ €12, Pro €25 per month | **Partial.** USB Serial/JTAG is simulated only as a serial data path (wait-serial / write-serial, or RFC2217 to the PC), with no USB-level checks. ADC injection through potentiometer `set-control`. Fails (d) because it is not local | $3.048 / Ext | 3.3 V LDO, EN RC, BOOT button, antenna keep-out. Divider must be rescaled (C3 ADC saturates near 2.5 V) | Flag false, but the bottom GND pad may draw it (+$3.28 / +$8.20) | Yes: ROM download over USB Serial/JTAG | $27.44 / $38.00 | +$4.99 / +$13.19 |
| 6 | ESP32-S2FH4 (C2840995) | Wokwi (cloud, as #5) | Partial. Real OTG CDC (TinyUSB) runs: Wokwi's own CI test `test_usb_otg` passed on 2026-11-30. Visible only through the serial monitor | $2.458 / Ext | 40 MHz crystal C9010 (Ext), LDO, RF pins | Uncertain (QFN-56) | Yes: ROM USB-OTG download | $30.86 / $40.06 (+X-ray $34.14 / $48.26) | +$8.41 / +$15.25 |
| 7 | RP2354A (C41378174), RP2350 + 2 MB flash | Wokwi Pico 2 (cloud); rp2350js (c1570 fork, experimental) | Partial. Wokwi gives USB CDC to the serial monitor only. rp2350js runs `hello_usb.c`, but XOSC, PLL_USB, WATCHDOG and POWMAN are missing. rp2040js itself does not support RP2350 (issue #142) | $1.254 / Ext | 12 MHz crystal and Ext 3.3 µH core-regulator inductor C42411119 | Uncertain (QFN-60) | Yes: ROM UF2 | $31.13 / $36.18 (+X-ray $34.41 / $44.38) | +$8.68 / +$11.37 |
| 8 | ATmega32U4-AU (C44854) | simavr (GPL-3, free, headless) | Partial: close on paper. The USB device-controller model dates from 2012 and was reworked for xxU4 in Nov 2026. The scripted host is C code that only enumerates; there is no CDC host. Double-banked endpoints are not simulated, and Arduino CDC uses them. Reaching the real host needs the unmaintained usb-vhci. ADC injection via IRQ | $6.861 / Ext | 16 MHz Basic crystal (5 V) or 8 MHz at 3.3 V, UCAP, 2 × 22 Ω, HWB | No (TQFP) | Probably: factory DFU (some reports of blank chips) | $35.66–36.51 / $57.31–58.08 | +$13.2–14.1 / +$32.5–33.3 |
| 9 | GD32F303CBT6 (C3013779) | qemu-gd32 fork (YADRO, GPL, build from source) | Partial: the USB is **scripted**. It injects a hard-coded SET_ADDRESS(12) and SET_CONFIGURATION(1), presents its own descriptors (0403:6004) and always sends OUT data to EP3, so it never reads our descriptors. ADC injection over QMP works | $1.272 / Ext | LQFP-48 decoupling, BOOT0 | No | **No**: USART-only ROM ISP (community source), so the first flash needs USB-UART or SWD | $24.51 / $29.41 | +$2.06 / +$4.60 |
| 10 | STM32L552CCT6 (C1236645) | Renode, upstream (RAMN CDC tests) | **Full upstream** (CDC enumerates and exchanges data; ADC driven in tests). Not tried with our firmware | $15.44 / Ext, **5 in stock** | LQFP-48, VDDUSB/SMPS pins | No | Yes: ROM DFU | rough ~$52 / ~$100 | ~+$30 / ~+$75 |
| 11 | nRF52840-QIAA (C190794) | Renode | Partial: the NRF_USBD model exists but is not wired into the platform, and there is no SAADC model | $6.707 / Ext | 32 MHz crystal, DC/DC inductors | Yes (aQFN-73) | **No** ROM bootloader | rough ~$39 / ~$65 | ~+$17 / ~+$40 |
| 12 | STM32F103C8T6 (C8734, Preferred) + CP2102-GMR (C6568, Preferred) | Wokwi Blue Pill (cloud) | Partial, no USB (USB is in the bridge chip). UART ✔, ADC1 basic only, no DMA. Shows up as `/dev/ttyUSB`, not CDC-ACM | $1.478 + $2.262 / Preferred | bridge, 2 × MMBT3904 auto-boot, 8 MHz crystal | Uncertain (CP2102 QFN-28) | Yes, via the USART ROM bootloader with DTR/RTS | $26.58 / $38.90 (+X-ray $29.86 / $47.10) | +$4.13 / +$14.09 |

**Simulators that were checked and have no usable USB device path:**

- **QEMU mainline and xPack QEMU.** USB OTG is listed under "missing devices", and `hw/usb` contains no MCU device controller.
- **Espressif QEMU.** The ESP32-C3 USB Serial/JTAG (`esp32c3_jtag.c`) is a stub that reads 0, and there is no ESP ADC model.
- **Velxio.** It uses rp2040js but lists the "USB device stack" as not emulated and redirects `Serial` to UART0.
- **picoem.** Peripherals are stubs.
- **PICSimLab, MPLAB X and Keil µVision simulators.** No USB.
- **MINI404 (STM32F407, Prusa boards only).** Device mode follows a fixed scripted host sequence.
- **Renode SAMD21, GD32, EFM32HG and Renesas RA, and the community Renode_RP2040.** USB is only a placeholder or a stub.
- **Proteus VSM.** It does simulate USB CDC, HID and MSD devices, but only in a commercial Windows GUI (licences from £150, plus a USB Transaction licence). Its USB parts (PIC18F2550 $12.63, AT90USB1286 $14.25) are expensive, and the PIC18 parts need a programmer.

---

## 3. What each serious option would really involve

### RP2040 + rp2040js (proven, +$6.8 to +$15 per 2-board order)

- **Already done.** The rev 1.0 design ([`../fsr_usb_rp2040/`](../fsr_usb_rp2040/README.md)) and the smoke test exist and pass, so the simulator side needs no new work.
- **To get the cheapest variant ($29.25 / $34.32)**, two changes are needed:
  - **Crystal:** replace the Extended ABM8-272-T3 with the **Basic C9002** (12 MHz, 20 pF, 80 Ω). Raspberry Pi specifies 10 pF and at most 50 Ω, and says any deviation "will require extensive testing". Expect about 27–33 pF load caps and a smaller series resistor.
  - **Flash:** replace W25Q128 (Basic, $2.15) with **P25Q16H** (Extended, $0.16). This needs a new boot2, a check of the 0x4B unique-ID command, and a rerun of the smoke test.
- **Both changes are hardware risks.** Either one could cost an extra iteration. Keeping only the C9002 swap gives $30.15 / $41.18.
- **X-ray:** if JLC charges it for the QFN, add $3.28 per 2-board order and $8.20 per 5-board order.
- **The test-side workarounds must stay** in any future rp2040js test: the ADC round-robin channel-mask bug, DMA CHAN_ABORT reads, and the watchdog that does not reset. A CDC interrupt storm on empty OUT packets was fixed in rp2040js v1.4.3 (PR #163, merged 2026-11-27).

### STM32F042F6P6TR or STM32F072 + Renode 1.17.1 (unproven, about +$2.6–3.0 / +$6.4–6.9)

- **The pieces upstream** (release of 2026-11-23):
  - The **STM32_USB** model has the same register map and 1 KB packet memory with 8-byte BTABLE entries as the F04x/F07x. Double-buffered and isochronous endpoints are not modelled, which CDC does not need.
  - **USB_UART** is an in-simulator host. It finds the CDC interfaces, sets DTR and exposes the device as a UART, so `Wait For Line On Uart` works, or the device can be bridged to a Linux PTY.
  - A **USB/IP server** can attach the device to the real Linux host. That needs a one-time sudo setup for the udev rules (ArduPilot's documented flow).
  - The **STM32F0 ADC model** works with `adc SetVoltage <µV> <ch>` or RESD files, and an upstream F072 test injects values. Calibration and ADRDY do not hang.
- **What is missing:**
  - The F0 platform files only mark USB as a placeholder. A ~17-line overlay adds `usb`, `usb_sram` and `usb_uart` and wires IRQ 31; Renode ORs that IRQ with EXTI 18 automatically.
  - Renode's RCC model has no HSI48RDY bit, so one read hook is needed. See the appendix.
  - Nobody has run this yet. It was not tried during this comparison because the work machine was short of free disk space at the time; the Renode portable tarball is 73 MB, about 300 MB unpacked.
- **Risks:**
  - The model is a 16-bit-register peripheral, so a USB stack that uses 32-bit register access (e.g. libopencm3) may not work. ST HAL or TinyUSB should be used; the checking agent read this from the source and did not test it.
  - USB_UART's enumeration has a 1 s initial delay and 3 retries.
- **Hardware caveats:**
  - AN2606 Rev 71 documents that the F04x/F072 ROM DFU write fails on some high-speed host controllers. The workaround is a USB hub.
  - The F042 cannot be sent into its bootloader from firmware unless the first flash word is erased, so a BOOT0 button is needed.
  - The F072VBT6 price ($1.40 versus $2.77 for the LQFP-48 version of the same die) looks like a listing anomaly. Its 14 × 14 mm package is also large for a wrist board.

### ESP32-C3 module + Wokwi (cloud only, +$5.0 / +$13.2)

- **Firmware:** this would mean a new firmware in ESP-IDF or Arduino.
- **What Wokwi covers:** the data path the firmware uses (fixed-function USB Serial/JTAG) plus ADC.
- **Limits:**
  - It is closed source and runs in Wokwi's cloud: it needs a token and has a minute quota.
  - It cannot see USB at the protocol level.
  - It cannot run offline in local CI.
- **Hardware:** the C3 ADC is nonlinear and saturates near 2.5 V, so the FSR divider would have to be redesigned.

---

## 4. CH32 vs STM32: why the gap is small but always there

- **Every option pays the same $17.85 fixed cost.** JLC has no Basic or Preferred STM32 with a USB ROM bootloader. Its only Preferred STM32, the F103C8T6, has a USART-only ROM bootloader.
- **The F103 exception.** An F103 board ($21.94 / $27.65, only 1 Extended fee) would be $0.43 cheaper at 2 boards. It fails the no-programmer rule. JLC's factory programming is offered only with Standard PCBA ($25.56 setup), so it is not an Economic option.
- **Other STM32s are no cheaper.** None qualifies for less money:
  - STM32C071K8T6: $25.12 / $31.37, with only 32 in stock.
  - STM32F070: needs a crystal for DFU.
  - STM32G0B1: $29.16 / $41.55.
  - STM32L052: no DFU.
  - STM32L072: DFU only on some silicon.
- **Two possible exceptions, both too thin in stock.** The STM32F070RBT6TR ($1.26, C132683, +$2.24 / +$5.19) has only 5 in stock. The C071K8T6 has only 32.
- **The CH32 lead does not depend on the thin F7P6 stock** (748 pieces). The CH32X035G8R6 (QSOP-28, C49118551) gives $22.48 / $24.80. The G8U6 (QFN-28, C7437027, 7,333 in stock) gives $22.47 / $24.79 without X-ray, or $25.75 / $32.99 with it. Either needs a pinout respin.
- **Not cheaper either:**
  - AT32F415CBT7: $23.70 / $27.70, with its USB DFU not verified.
  - APM32F072CBT6: $1.82 for the chip.
  - CH552G: $22.63 / $25.19, but only an 8-bit ADC.
  - None of the three has a simulator.

---

## 5. Recommendation: stay with the CH32X035F7P6

**Cost per program.** Take a realistic program of four 2-board iterations plus one 5-board order. The CH32 costs **$114.61** in total. The alternatives cost extra:

| Option | Extra over the CH32 for that program |
|---|---|
| STM32F042F6P6TR (simulator unproven) | +$16.6 to +$18.8 |
| ESP32-C3 module (cloud partial simulator) | about +$33 |
| RP2040, cheapest variant (C9002 + P25Q16H, two unproven hardware changes) | +$36.7, or +$58.0 if the QFN is X-rayed |
| RP2040, rev 1.0 as designed (in spec, proven simulator) | +$69.3, or +$90.6 with X-ray |

**Why a simulator is worth less here than it looks:**

1. **Firmware bugs do not cost boards.** The CH32's ROM USB bootloader cannot be erased by user code or USB ISP, and BOOT + re-plug always recovers. A firmware bug costs a reflash, not an iteration. Board iterations are driven by hardware problems (analog front end, USB-C, layout, assembly), and none of these simulators would catch those.
2. **The cheap paths to a simulator are themselves unproven.**
   - The RP2040 savings rely on an out-of-spec crystal and a flash change.
   - The STM32F042 path relies on a Renode overlay nobody has run.
   - Either could cost exactly the iteration a simulator is supposed to save.
3. **The value of the simulator can mostly be had without one.** Follow [`ch32x035_evaluation.md` §7.3](ch32x035_evaluation.md):
   - build the portable firmware core on the host with a fake ADC behind a PTY;
   - run the existing [`../host/tests`](../host/tests) against it;
   - test the ISP client against a mock device.
   - That covers the protocol, the commands and the timing math. Only the CH32 USB glue and the ADC driver remain hardware-only, and they can be checked with a hardware-in-the-loop script on the first $11 board.

**When to switch instead:**

- **If automated USB-level CI is a hard requirement**, the cheapest *credible* route is the **STM32F042F6P6TR + Renode** (about +$3 per 2-board order, +$7 per 5-board order).
  - First run the one-off Renode experiment: about 300 MB of free disk, a TinyUSB or ST HAL CDC build for the F042, and the overlay in the appendix.
  - Switch only if the CDC device enumerates and the ADC values come through.
  - The F042 is also a TSSOP-20 crystal-less part, so the board barely changes.
- **If you want a simulator that is already proven, with no further work**, go back to the RP2040 rev 1.0, which is already designed and tested in rp2040js. That costs +$12–15 per 2-board order and +$21–29 per 5-board order.

---

## 6. Unverified or open points

- **X-ray on QFN parts.** JLC's `xrayFlag` is false on every QFN checked (RP2040, RP2354A, ESP32 chips, CH32X035G8U6, CP2102), but the fee page says QFN and leadless parts are X-rayed. Only a real quote settles it. This changes the QFN rows by $3.28 / $8.20, and it might also apply to the 3225 crystal and to the WROOM-02's bottom pad.
- **Extended fee for parts held in the JLC private library.** Whether it is charged again on every order is not stated anywhere, so it is assumed to be charged every order. The CH32 vs STM32 ordering does not change either way.
- **Renode STM32F0 USB overlay.** It was not run; only a static review against the Renode source was done.
- **rp2040js smoke test.** It was not rerun for this comparison (no free disk space at the time). The earlier pass (36 checks, v1.4.3) is the evidence.
- **FCM32F042F6P6.** Whether its ROM has USB DFU, and how close it is to the STM32F042, are both unknown.
- **GD32F303 without a ROM USB bootloader.** This rests on a community statement only (ArduinoCore-GD32 issue #27). It does not matter, because its simulator is scripted anyway.
- **C9002 crystal on the RP2040/RP2354.** Its startup margin is untested. The P25Q16H flash with boot2 and the unique ID is also untested.
- **STM32F072VBT6 at $1.40.** This price may be a temporary listing anomaly.
- **rp2350js.** It was not tried with an RP2350 build of our firmware.
- **ATmega32U4 from LCSC stock.** Whether it ships with the DFU bootloader is not verified.
- **qemu-ch32v licence.** The file headers say CC BY-NC-SA 4.0 but the README says CC0. This does not matter, because it has no USB device or ADC support.

---

## 7. Sources (primary)

- **rp2040js:** https://github.com/wokwi/rp2040js (`src/peripherals/usb.ts`, `src/usb/cdc.ts`, `src/peripherals/adc.ts`; issues #112, #142; PR #163)
- **RP2350 simulators:**
  - rp2350js: https://github.com/c1570/rp2350js
  - picoem: https://github.com/0x4D44/picoem
- **Velxio:** https://github.com/davidmonterocrespo24/velxio (`docs/RP2040_EMULATION.md`, `RISCV_EMULATION.md`)
- **Wokwi:**
  - docs: https://github.com/wokwi/wokwi-docs (`parts/wokwi-pi-pico.md`, `board-pi-pico-2.md`, `guides/esp32.md`, `board-stm32-bluepill.md`, `wokwi-ci/getting-started.md`)
  - CLI: https://github.com/wokwi/wokwi-cli
  - pricing: https://wokwi.com/pricing
  - ESP32 CI tests: `wokwi/esp32-test-binaries` (`test/test_usb_otg.py`, CI run 46472505250)
- **Renode:**
  - https://github.com/renode/renode (`CHANGELOG.md` 1.17.1; `platforms/cpus/stm32f0.repl`, `stm32f042.repl`, `stm32f072.repl`, `stm32l552.repl`; `tests/platforms/ramn-terminal.robot`, `STM32F072b.robot`)
  - https://github.com/renode/renode-infrastructure (`Peripherals/USB/STM32_USB.cs`, `USB_UART.cs`, `Miscellaneous/STM32F0_RCC.cs`)
  - USB/IP tutorial: https://renode.readthedocs.io/en/latest/tutorials/usbip.html
  - ArduPilot's Renode setup: https://ardupilot.org/dev/docs/renode-emulation.html
- **simavr:** https://github.com/buserror/simavr (`doc/USB.html`, `simavr/sim/avr_usb.h`, `tests/test_atmegaxu4_usb.c`; commits 61f67ad5, 5e2cb472)
- **QEMU:**
  - mainline: https://github.com/qemu/qemu/blob/master/docs/system/arm/stm32.rst
  - Espressif: https://github.com/espressif/qemu/blob/esp-develop/hw/misc/esp32c3_jtag.c
  - CH32 fork: https://github.com/lintel/qemu-ch32v
  - GD32 fork: https://gitflic.ru/project/maquefel/qemu.git (gd32/v10.1.0), https://gitflic.ru/project/maquefel/qemu-gd32-playground, https://habr.com/ru/articles/976132
  - MINI404: https://github.com/vintagepc/MINI404
- **Proteus USB:** https://labcenter.com/usb
- **ST documents:**
  - AN2606 (Rev 61 and Rev 71): https://www.st.com/resource/en/application_note/an2606-introduction-to-system-memory-boot-mode-on-stm32-mcus-stmicroelectronics.pdf
  - STM32C071 datasheet (DS14693): https://www.st.com/resource/en/datasheet/stm32c071g8.pdf
  - RM0490 reference manual: https://www.st.com/resource/en/reference_manual/rm0490-stm32c0-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf
- **GD32 bootloader:** https://github.com/CommunityGD32Cores/ArduinoCore-GD32/issues/27
- **JLC:**
  - fees: https://jlcpcb.com/help/article/pcb-assembly-price
  - FAQ (Preferred parts exempt): https://jlcpcb.com/help/article/98-PCB-Assembly-FAQs
  - parts API: `jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList` and `getComponentDetail`
- **LCSC:** FCM32x030/031/042 datasheet: https://datasheet.lcsc.com/datasheet/pdf/ae4204f0fa1bd6e0c349abf8bfaf5475.pdf?productCode=C5261037
- **RP2040 hardware design guide**, §2.3 (crystal).

---

## Appendix: Renode overlay sketch for STM32F042 (untested)

This needs Renode 1.17.1 or later. It has not been run; treat it as the starting point for the one-off experiment in §5.

```
// stm32f042_usb.repl
using "platforms/cpus/stm32f042.repl"

usb: USB.STM32_USB @ sysbus 0x40005C00
    usbSRAM: usb_sram
    IRQ -> nvic@31            // shared with EXTI 18; Renode ORs the sources

usb_sram: Memory.ArrayMemory @ sysbus 0x40006000
    size: 1024

usb_uart: USB.USB_UART @ sysbus   // in-simulator CDC-ACM host, exposed as a UART
```

```
# stm32f042_usb.resc
mach create "fsr_f042"
machine LoadPlatformDescription $ORIGIN/stm32f042_usb.repl
# STM32F0_RCC has no HSI48RDY (RCC_CR2 bit 17): report it ready
sysbus SetHookAfterPeripheralRead sysbus.rcc "value = (value | (1 << 17)) if offset == 0x34 else value"
sysbus LoadELF $ORIGIN/fsr_usb_f042.elf
usb_uart Register usb 0
# optional PTY for host tools:
#   emulation CreateUartPtyTerminal "acm" "$ORIGIN/fsr_acm"; connector Connect usb_uart acm
adc SetVoltage 0 0
adc SetVoltage 1650000 1
adc SetVoltage 2500000 2
adc SetVoltage 3000000 3
```
