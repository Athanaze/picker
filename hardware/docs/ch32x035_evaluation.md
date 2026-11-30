# CH32X035F7P6 for the FSR-USB board: evaluation

Date: 2026-11-30. Question: is the WCH **CH32X035F7P6** (TSSOP-20, QingKe RISC-V) good enough for the 4-channel FSR → USB board, with USB flashing (no programmer ever) and full JLCPCB Economic assembly?

This report replaces the RP2040 ([`../fsr_usb_rp2040/`](../fsr_usb_rp2040/README.md), rev 1.0, finished, not built) and the STM32F072C8T6 alternative.

Confidence tags: **[H]** = read in an official WCH document, WCH source code or JLC/LCSC API data, and cross-checked. **[M]** = one good source or a consistent set of community reports. **[L]** = single community report, inference, or general knowledge not re-checked in this run. "Unverified" is listed in §8.

**Status after this report (2026-11-30):** the CH32X035F7P6 was chosen; the board's design files live in [`../fsr_usb_ch32x035/`](../fsr_usb_ch32x035/README.md). This report is kept as the dated record of the evaluation. Things that changed after it, and that the body below does not reflect:

- **FSR connection:** the solder pads became one plug-in JST GH connector per finger (one more Extended fee; see [decisions.md §5](decisions.md#5-fsr-connectors-instead-of-solder-pads)).
- **Outline and mounting:** the board is 24 × 32 mm on a printed saddle on the back of the hand ([mounting spec](../fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md)), so §4.2 "Mechanics" (keep the 33 × 35 mm outline, hole positions and pad pairs) no longer applies.
- **Designators:** the schematic numbers the parts differently from the BOM sketch in §5.1 (for example J1–J4 are the FSR connectors and J5 is the USB-C).
- **USB ID:** fixed at `1a86:fe0c` plus the product string (§7.4).
- **udev rule:** shipped as [`host/70-fsr-hand.rules`](../host/70-fsr-hand.rules) for both boards and both bootloader IDs, not as lines in `99-fsr-hand.rules` (§3.1). The file must sort before systemd's `73-seat-late.rules` for `TAG+="uaccess"` to work; delete an old `99-fsr-hand.rules`.
- **Host changes (§7.4) are implemented** in [`host/`](../host/README.md) (fsr_hand 2.0.0: `boards.py`, the board-aware `boot`/`list`/`info`, and `fsr-hand flash`). The ISP client `host/fsr_hand/ch32isp.py` is an independent implementation that uses chprog.py and wchisp only as protocol references, not a port of chprog.py (§3.1).
- **Firmware:** unlike the plan in §7.1 ("Chip support: the WCH EVT SDK"), the firmware uses its own start-up code and a register header written from the reference manual, so no WCH EVT code is compiled into the image. WCH's header is only used by a build check (`make regcheck`) that must produce a byte-identical image.
- **Emulator:** there is one now, so §1 item 3, the "Testing before hardware" row in §2 and risk M5 are out of date. `ch32emu` ([`../fsr_usb_ch32x035/firmware/test/emu/`](../fsr_usb_ch32x035/firmware/test/emu/README.md)) is a register-level CH32X035 model on Unicorn with a Linux-like USB host. The real firmware image passes its 77-check smoke test, and TinyUSB's unmodified CDC example runs on it. It checks firmware logic, descriptors and the protocol. Risk M5 stays open for silicon timing, analog behaviour, the ROM ISP bootloader and electrical USB.

The summary of all part choices is in [decisions.md](decisions.md).

The official documents used here are WCH's copyrighted files, so they are **not in this repository**. Download them from the links below; for local design work, keep copies in `docs/ch32x035/`, which git ignores.

| Document | File name | Where to get it |
|---|---|---|
| CH32X035 datasheet, English V2.3 (2026-09-15), 47 pages. Printed page = PDF page − 2. | `CH32X035DS0_EN_V2.3.PDF` | https://www.wch-ic.com/download/file?id=381 |
| CH32X035 reference manual, English V2.0 (2026-11-18), 260 pages | `CH32X035RM_EN_V2.0.PDF` | https://www.wch-ic.com/download/file?id=382 |
| Chinese datasheet V2.3 (LCSC copy). Its product table, errata, HSI, ADC and BOOT notes match the English version. | | LCSC product page of C56121189: https://www.lcsc.com/product-detail/C56121189.html |
| WCH evaluation board schematics. **Page 5 is the CH32X035F7P6 board.** | `EVT/PUB/CH32X035SCH.pdf` | https://github.com/openwch/ch32x035/tree/main/EVT/PUB (repo state 2026-11-02) |
| The same F7P6 board as a KiCad project | `EVT/PUB/SCHPCB/CH32X035F7P-R0/` | https://github.com/openwch/ch32x035/tree/main/EVT/PUB/SCHPCB/CH32X035F7P-R0 |
| Evaluation board manual. §5 (p.12) is the download procedure. | `EVT/PUB/CH32x035 Evaluation Board Reference-EN.pdf` | https://github.com/openwch/ch32x035/tree/main/EVT/PUB |

---

## 1. Verdict: **yes, with caveats**

I agree that the CH32X035F7P6 is sufficient for this board. In plain words:

**Why it is enough**

- **The ADC has plenty of headroom.** It has 11 external 12-bit channels on this package, at up to about 250 kS/s with a 6 MHz ADC clock [H].
  - 4 fingers × 200 Hz × 16× oversampling is 12.8 kS/s. Even 4 × 1 kHz × 16 is 64 kS/s, which is a quarter of capacity.
  - The reference is VDD itself. The FSR dividers sit on the same 3.3 V, so the measurement is ratiometric, exactly as on the RP2040 board.
  - Typical INL is ±4 LSB (±20 LSB maximum), which is far tighter than the FSRs' own spread: ±6 % part to part within a batch (Interlink datasheet), and about ±6 % to ±50 % force accuracy depending on the mechanics (Interlink Integration Guide §7) [H].
  - The 22 kΩ + 100 nF front end can stay as it is: the 100 nF supplies the ADC's 21 pF sample charge [H, calculation].
- **USB is fine.** The chip has a USB full-speed device with an internal 1.5 kΩ D+ pull-up and needs no series resistors and no crystal [H]. CDC-ACM is a standard class on Linux (`cdc_acm`, `/dev/ttyACM*`), so the existing text/binary protocol can run unchanged.
- **USB flashing needs no programmer, ever.** A factory ROM bootloader (USB ID `4348:55e0` or `1a86:55e0`) runs at every power-up. Holding PC17 = D+ high at power-up keeps it in ISP mode [H]. User code and USB ISP cannot erase it [H].
  - Recovery: hold the BOOT button and re-plug.
  - Updates: the firmware can jump into the bootloader on a USB command (FLASH_STATR.BOOT_MODE + software reset), so no button is needed [H for the register, M for real-hardware proof].
  - Linux tools exist (wchisp, chprog.py).
- **It suits JLCPCB well.** TSSOP-20 has leads, so there is no X-ray fee [H]. There is no crystal and no external flash. The part is JLC/LCSC **C56121189**, Extended, "Economic and Standard" PCBA, 748 in stock [H].
  - Only 2 Extended fees: the MCU and the USB-C. JLC has no Basic or Preferred USB-C [H].
  - **About $22.9 for 2 assembled boards and $25.1 for 5** (§5). That is the cheapest of the three designs.

**The caveats (none is a blocker)**

1. **No crystal, so the timing is about 1 % off.** USB and every timer run from the internal 48 MHz RC oscillator: ±0.8 % typical, −1.7/+1.6 % worst case at 0–70 °C [H].
   - That is outside the USB full-speed ±0.25 % on paper. Every WCH and community board works this way, though, and no failures are reported [M].
   - Device timestamps (`t_us`) will be off in scale by about 1–2 %. PROTOCOL.md's "crystal-paced, exact 5000 µs" stops being true.
   - The host's clock sync clamps drift at 500 ppm ([`../host/fsr_hand/timesync.py`](../host/fsr_hand/timesync.py), `max_drift_ppm=500.0` at the time of this report), so **it must be changed** (§6, risk M1).
2. **Flashing is not drag-and-drop.** It needs a small libusb tool (wchisp, chprog, or an `fsr-hand flash` command) plus a udev rule.
   - The bootloader returns to the application after about 3–5 s of idle, so the tool must already be waiting [M].
   - A factory chip may arrive read-protected. Unprotecting it over USB erases the chip and needs one re-plug [M].
3. **The firmware ecosystem is young, and there is no emulator.** TinyUSB's CH32X035 port was merged on 2026-09-27 and is not in a release [H]. Nothing emulates the X035 with USB (at the time of this report; the project has since written `ch32emu`, see the status note).
   - The RP2040 firmware's protocol layer ports over, but the sampler, USB glue and boot path are new code.
   - The first real test happens on the first boards.
4. **Stock is thin.** Only 748 pieces sit in one shared JLC/LCSC pool, for a part newly listed on 2026-09-22 [H]. Pre-ordering 10–20 pieces into the JLC parts library is cheap insurance.

**Whole-project view.** Switching costs engineering time, not hardware risk: a new schematic and layout, a firmware port, and host-side changes (VID:PID, flasher, clock sync). In return, every 2-board iteration is about $15 cheaper than the RP2040 and about $5 cheaper than the STM32F072, with no QFN, no crystal and no flash chip on the board. If exact device timestamps were critical, the STM32F072 (USB clock locked to the host's SOF) would be the better chip. For fingertip forces at 200 Hz, with the host doing the time mapping, the CH32X035 is good enough.

---

## 2. Functional comparison for this application

| | RP2040 rev 1.0 (done) | STM32F072C8T6 (estimate) | **CH32X035F7P6** |
|---|---|---|---|
| ADC | 12-bit, 500 kS/s, separate ADC_AVDD pin. Known DNL spikes (RP2040-E11), ENOB about 9. | 12-bit, 1 MS/s, VDDA pin; the best-characterised ADC of the three [L, not re-checked here] | 12-bit, about 250 kS/s at fADC 6 MHz (470 kS/s maximum at ≥ 3.2 V). Reference = VDD (no VREF pin). INL ±4 typ / ±20 max LSB, specified only at VDD = 5 V; no ENOB [H]. Lot erratum on channels 3/7/11/15 [H]. |
| Enough for 4 FSR at 200 Hz–1 kHz | yes | yes | **yes** (5–26 % of capacity) |
| USB clock | 12 MHz crystal: exact | HSI48 locked to the USB SOF by CRS, crystal-less [L] | Internal 48 MHz RC with no SOF lock: ±0.8 % typ, −1.7/+1.6 % at 0–70 °C [H] |
| Device timestamps | crystal-exact (tens of ppm) | about host-locked | **1–2 % scale error.** The host must fit the drift. |
| Flashing without a programmer | ROM UF2 drive, drag and drop; a blank chip boots into it | ROM DFU via the BOOT0 pin, `dfu-util` [L] | ROM USB ISP (vendor protocol): wchisp / chprog / own tool. BOOT button on D+. About 3–5 s window. |
| Button-free update | yes (`BOOT` command, 1200 baud) | yes (jump to system memory) [L] | yes: BOOT_MODE + software reset. One hardware report [M]; confirm on the first board. |
| Firmware ecosystem | Pico SDK + TinyUSB; fw 1.1.0 finished | mature (TinyUSB, Cube, libopencm3) | young: TinyUSB port (unreleased master), WCH EVT SDK (WCH licence), ch32fun (open X035 USB bug) |
| Testing before hardware | rp2040js emulator, 36 checks pass | partial STM32F0 emulation exists, USB unlikely [L] | **no emulator** (since then: our own `ch32emu`, see the status note). Host-side tests of a portable core plus a pty (§7). |
| JLC assembly | QFN-56 (X-ray), crystal, QSPI flash: 3 Extended fees | LQFP-48, 2 Extended fees | TSSOP-20, no X-ray, 2 Extended fees |
| Cost, 2 / 5 boards | $35–38 / $46–54 | ~$27–28 / ~$38 | **~$22.9 / ~$25.1** |
| MCU stock at JLC | large | 4,963 | **748** |
| Main risk | none big; firmware ready | firmware not written | young stack, clock accuracy, stock |

---

## 3. Flashing story (exact)

**A programmer is never needed**: not for the first flash, not for updates, not to recover from bad firmware, and not to remove read protection. This holds as long as the firmware **never writes option bytes** (see "What could break this" at the end of this section).

### 3.1 One-time PC setup (Linux)

Add these lines to `99-fsr-hand.rules` (both bootloader VIDs occur in the field: BTVER 2.40 uses `4348`, 2.60 uses `1a86` [H]). *Since done differently: the project ships them in [`host/70-fsr-hand.rules`](../host/70-fsr-hand.rules), see the status note at the top.*

```
# WCH CH32X035 ROM USB bootloader (ISP), both VIDs seen in the field
SUBSYSTEM=="usb", ATTR{idVendor}=="4348", ATTR{idProduct}=="55e0", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="55e0", MODE="0666"
# FSR Hand Sensor, CH32X035 firmware (VID:PID 1a86:fe0c, see §7.4)
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="fe0c", ATTRS{product}=="FSR Hand Sensor", \
  SYMLINK+="fsr_hand fsr_hand_$attr{serial}", MODE="0666", ENV{ID_MM_DEVICE_IGNORE}="1"
```

Flasher options:

- **Planned:** `fsr-hand flash <fw.bin>`, an ISP client ported from wagiminator's `chprog.py`. chprog.py is MIT licensed, about 470 lines, and needs only pyusb (PyPI chprog 2.7.0, 2026-11-03) [H]. pyusb would be an optional extra, `fsr_hand[flash]`.
- **Fallback:** `wchisp` (Rust, GPL-2.0). Install it with `cargo install wchisp` into `~/.cargo` (v0.3.0 lists the F7P6 as chip 0x2357) or from the AUR [H].
- No kernel driver claims `55e0` on this PC (checked the ch341 aliases) [H].

### 3.2 First flash of a factory-new board

1. Start the flasher **first**, in its wait-for-device mode. The bootloader times out after about 3–5 s, and wchisp has no wait mode (wchisp issue #114), so `fsr-hand flash` must poll for `55e0` every ~50 ms [M].
2. **Hold BOOT, plug in the USB cable, and release BOOT** about 1 s later. WCH's board manual §5 says to release it before flashing.
   - PC17 (D+) reads high at power-up, so the ROM stays in ISP and enumerates as `55e0` [H, DS note 8 p.19].
3. The tool identifies the chip (expects `0x2357`) and reads the config.
   - **If the chip is read-protected** (some X035 parts ship with a WCH test firmware and RDPR = 0xFF [M, seen on F8U6 parts, no F7P6 data]), the tool unprotects it, which mass-erases it, and ends the session.
   - Re-plug (hold BOOT again; a blank chip may enter ISP by itself [L]). Then flash.
   - With wchisp, the same steps are `wchisp config reset`, re-plug with BOOT, then `wchisp flash fsr_usb_ch32x035.bin`.
   - chprog's "unprotect and flash in one session" path is unproven. The datasheet says protection changes take effect after a reset (RM §20.3.7) [M].
4. The tool erases, writes, verifies and resets. The board comes up as `FSR Hand Sensor` on `/dev/ttyACM*` (or `/dev/fsr_hand`).

### 3.3 Later updates: no button, no unplugging

`fsr-hand flash fw.bin` does the following:

1. Sends `BOOT` over the CDC port (or a 1200-baud touch).
2. The firmware sets FLASH_STATR.BOOT_MODE (keys `0x45670123`, `0xCDEF89AB` into BOOT_MODEKEYR; WCH's `SystemReset_StartMode(Start_Mode_BOOT)`), then calls `NVIC_SystemReset()` [H, RM §20.3.4/§20.3.10, EVT `ch32x035_flash.c`].
3. The ROM ISP enumerates as `55e0`, and the tool flashes it at once.

This exact path was confirmed on real CH32X035 hardware: phyx-be/BLOOPPAD-MAXX PR #1, merged 2026-10-01, "with nothing held and nothing unplugged" [M]. The package and bootloader version were not stated, so **confirm it on our first board**. The BOOT button stays on the board either way.

### 3.4 Recovery from bad firmware

Hold BOOT and **re-plug**. Two facts make this safe:

- The ROM checks PC17 at power-up, **before any user code runs**. It therefore does not matter if the firmware crashes, kills USB or reconfigures the pins [H].
- The 3328-byte BOOT area cannot be erased by user code or by USB ISP. Only WCH-LinkUtility, which needs a programmer, can overwrite it [H].

There is no reset button. The bootloader is entered only on power-on (or on a software reset with BOOT_MODE set), so "hold BOOT and press RESET" would not work anyway [H for BOOT_MODE; M for "not on NRST", from wch-web-isp].

### 3.5 What could break this (avoid in firmware)

- **Never write option bytes.** In particular, IWDG_SW = 0 would make the watchdog always on, including inside the bootloader.
- Never configure PC10/PC11 as outputs. They are bonded to D+/D− inside the F7P6 [H, DS note 4 p.18].
- Never put an FSR or any pull-down on **PC3**. It can be the RST pin, depending on the factory option byte [H].

Read protection, if present, is removable over USB [M].

---

## 4. Board changes compared with the RP2040 rev 1.0

### 4.1 Pin assignment (F7P6, TSSOP-20) [H: DS p.11, Table 2-1 p.15–17, notes p.18–19, Table 2-3 p.22]

| Pin | Port | Use on this board | Why |
|---:|---|---|---|
| 1 | PB12 | **Status LED** (active high, 1 kΩ) | no ADC function; keeps PA6/PB1 free as spare ADC inputs |
| 2 | PC14 / CC1 | not connected (firmware: pull-down input) | CC handled by external Rd; the PD block is unused |
| 3 | PC15 / CC2 | not connected (firmware: pull-down input) | same |
| 4 | PC3 / RST / A13 | **10 kΩ to 3V3 + 100 nF to GND**, nothing else | it is RST if the option byte RST_MODE = 00. Factory state varies: 11 by default [H], 00 on WCH-programmed parts [M]. |
| 5 | PC1 / A11 | spare GPIO | ADC channel 11 is in the lot erratum |
| 6 | PA0 / A0 | **FSR F1** | clean ADC channel |
| 7 | PA1 / A1 | **FSR F2** | clean ADC channel |
| 8 | PA2 / TX2 | test pad `TX` (debug UART) | UART ISP pin of the ROM; keep free of FSRs |
| 9 | PA3 / RX2 / A3 | test pad `RX` | UART ISP pin; ADC channel 3 is in the erratum |
| 10 | PA4 / A4 | **FSR F3** | clean ADC channel (leave OPA2 disabled) |
| 11 | PA5 / A5 | **FSR F4** | clean ADC channel |
| 12 | PA6 / A6 | spare ADC (optional unpopulated 5th pad pair) | clean |
| 13 | PA7 / A7 | spare GPIO | ADC channel 7 is in the erratum |
| 14 | PB1 / A9 | spare ADC (optional 6th pad pair) | clean |
| 15 | GND | GND | the only GND pin |
| 16 | VDD | 3V3: 100 nF at the pin + 10 µF (LDO output) close by | the only supply pin; it is also the ADC reference |
| 17 | PC16 / UDM (bonded to PC11) | **USB D−**, direct | never pull D− up. The ROM also wants it low at boot [M]. |
| 18 | PC17 / UDP (bonded to PC10) | **USB D+**, direct, **and the BOOT detect pin** | DS note 8, p.19 |
| 19 | PC18 / SWDIO | test pad `DIO` | SDI debug; harmless to keep |
| 20 | PC19 / SWCLK | test pad `DCK` | same |

Lot erratum [H, DS §1.4.12 p.6, note 3 p.18, Table 2-3 note 1 p.22]: "ADC's channel 3, channel 7, channel 11, and channel 15 functions are not applicable to products whose lot number ends with 0 as the fifth-to-last digit." Channel 15 is Vrefint, which is not needed for a ratiometric measurement. The chosen pins avoid all of them.

### 4.2 Circuit changes, item by item

- **Remove:**
  - RP2040, W25Q128 flash, 12 MHz crystal with its 2 × 15 pF and 1 kΩ.
  - The 1.1 V core decoupling (8 × 100 nF, 2 × 1 µF).
  - The 27 Ω D+/D− series resistors.
  - The 33 Ω + 4.7 µF ADC-supply filter.
  - The RESET button and its 10 kΩ RUN pull-up. The 10 kΩ part moves to PC3.
  - Net effect: about 20 fewer placements and one fewer Extended fee (crystal).
- **USB D+/D−:** connect them directly from the receptacle (through the SRV05-4) to pins 18/17.
  - No series resistors and no crystal. WCH's F7P6 board, wagiminator's F7P6 board and WeAct's board all have none [H].
  - The internal 1.5 kΩ pull-up is enabled in firmware: AFIO_CTLR `USB_PHY_V33 = 1`, `UDP_PUE = 11`, `USB_IOEN = 1` [H, RM §8.3.2.4 p.74–76].
- **CC:** **a separate 5.1 kΩ from CC1 to GND and another from CC2 to GND** (same as the RP2040 board).
  - This is mandatory. The chip has **no internal Rd** (WCH EVT USBPD code: "There is no integrated 5.1K pull-down inside the chip") [H].
  - Without it, C-to-C cables give no VBUS.
- **BOOT button:** SW1 from 3V3 to a **5.1 kΩ** resistor whose other end lands right on the D+ trace near pin 18. The resistor sits at D+ so that the open switch leaves only a tiny stub.
  - Pressed, D+ = 3.3 V × 15k/(15k + 5.1k) ≈ **2.46 V** against the host's 15 kΩ pull-down (2.43–2.75 V over the 14.25–24.8 kΩ tolerance). VIH min is 1.8 V [H, DS Table 3-13].
  - WCH uses 4.7 kΩ (current EVT), wagiminator uses 1 kΩ and WeAct uses 5.1 kΩ: all work in the field. **5.1 kΩ reuses the CC resistor line**, so it costs nothing extra.
- **Reset:** no RESET button. Re-plugging, or the `REBOOT` command, is the reset.
  - PC3 gets 10 kΩ to 3V3 + 100 nF to GND, so it is safe whether RST is enabled or not (DS: 0.1 µF when RST is used).
  - POR/PDR is always on (1.8 V rising), so no external reset circuit is needed [H].
- **Power:** keep the **XC6206P332MR LDO** (Basic) from VBUS to 3V3, with 10 µF in and 10 µF out, rather than running VDD from 5 V:
  - USB at 3.3 V is WCH's default PHY mode, and every reference board does it.
  - VBUS (4.4–5.25 V) would sit close to the 5.3 V USB limit [H, DS Table 3-2].
  - A clean regulated rail is a better ADC reference.
  - XC6206 tolerance is ±2 %, so VDD ≥ 3.234 V. USB needs ≥ 3.0 V. Use an **ADC clock of 48/8 = 6 MHz**, which is valid at any VDD (8 MHz would need ≥ 3.2 V) [H, DS Table 3-23].
- **Decoupling:** the datasheet asks for 4.7 µF + 0.1 µF on VDD (Fig 3-1) [H]. Use 100 nF ≤ 2 mm from pin 16, plus the LDO's 10 µF output capacitor placed next to it. Return the FSR pull-downs and 100 nF caps to GND near pin 15.
- **FSR front end:** unchanged: FSR from 3V3 to IN, then **22 kΩ 1 % + 100 nF X7R** from IN to GND, per channel. The ADC specs do not argue for a change.
  - The datasheet's no-capacitor source-impedance limit is 8.4 kΩ at 6 MHz with 11-cycle sampling. That does not apply here, because the 100 nF delivers the sample charge: about 2.1e-4 × ΔV per sample, under 1 LSB [H formula, M calculation].
  - **Difference from the RP2040 board:** the FSR "3V3" pads must connect to the **VDD rail itself**, because VDD is the ADC reference (no separate AVDD pin). Do **not** copy the shared 33 Ω filter: its voltage drop would depend on the other fingers.
  - A short of an FSR 3V3 pad to GND then pulls down the whole rail. The board resets and USB drops until the short is removed. The XC6206 current-limits; no part should burn [L, from the Torex datasheet's current limiter, not re-checked].
  - Optional hardening: 220 Ω in series with each 3V3 pad. It only adds to that finger's FSR resistance, so it is absorbed by calibration and causes no cross-coupling. It is one more Basic line, and the LCSC number is not yet chosen.
- **ESD:** keep the **SRV05-4** (Preferred, no fee) on D+, D− and VBUS, as on the RP2040 board. WCH uses a CH412K instead.
- **LEDs:** keep both. PWR on 3V3 through 1 kΩ, and status on PB12 through 1 kΩ (about 1.3 mA each). The second LED costs only joints.
- **Test pads (not in BOM/CPL, free):** DIO/PC18, DCK/PC19, TX/PA2, RX/PA3, GND, 3V3.
  - The UART pads allow debug printf during bring-up.
  - With a USB-UART adapter they also give a second recovery path through the ROM's UART ISP [M, board manual §5].
- **Mechanics:**
  - Keep the **3 × 1.152 mm NPTH tooling holes**, generated by `scripts/generator/tooling_hole.py`. Economic PCBA requires them.
  - Keep the M2 holes with the 2.8 mm copper keep-out, and the FSR pad pairs with their labels.
  - Keeping the 33 × 35 mm outline and hole positions lets the hand mount be reused.
  - *Superseded after this report:* connectors instead of pad pairs, and a 24 × 32 mm board on the dorsal saddle (status note at the top).
  - The USB-C stays C2765186 with the pin-in-paste shell legs and the order remark.
- **CPL:** the JLC footprint of C56121189 needs a **+270°** rotation against KiCad's `TSSOP-20_4.4x6.5mm_P0.65mm`, the same as SOIC-8/SOT-23-6 in the existing `jlc_rotation_table.csv` [M, derived from the EasyEDA footprint]. Run the project's CPL check before ordering, and buy the $0.45 placement confirmation on the first order.
- **USB pair:** full speed, short pair. The same reasoning as on the RP2040 board applies (impedance is not critical over about 12 mm).

---

## 5. BOM and cost

### 5.1 BOM sketch (12 lines, 25 placements, 93 solder joints per board)

Classes and prices are from JLC's parts API on 2026-11-30 [H].

| Ref | Part | LCSC | JLC class | Qty/board | $ @1 |
|---|---|---|---|---:|---:|
| U1 | CH32X035F7P6, TSSOP-20 | **C56121189** | **Extended** | 1 | 0.5054 |
| U2 | XC6206P332MR-G, 3.3 V LDO, SOT-23 | C5446 | Basic | 1 | 0.132 |
| J1 | USB-C 16P, ShouHan TYPE-C 16PIN 2MD(073) | C2765186 | **Extended** | 1 | 0.0726 |
| D1 | SRV05-4 ESD, SOT-23-6 | C7420376 | Preferred (no fee) | 1 | 0.0854 |
| SW1 | TS-1187A-B-A-B (BOOT) | C318884 | Basic | 1 | 0.0197 |
| D2, D3 | KT-0603R red LED | C2286 | Basic | 2 | 0.0077 |
| C1, C2 | 10 µF 0603 (LDO in/out) | C19702 | Basic | 2 | 0.0111 |
| C3–C8 | 100 nF 0603 X7R (4 × FSR, VDD pin, PC3) | C14663 | Basic | 6 | 0.0055 |
| R1–R4 | 22 kΩ 1 % 0603 (FSR pull-downs) | C31850 | Basic | 4 | 0.0039 |
| R5–R7 | 5.1 kΩ 0402 (CC1, CC2, BOOT) | C25905 | Basic | 3 | 0.0008 |
| R8, R9 | 1 kΩ 0402 (LEDs) | C11702 | Basic | 2 | 0.0011 |
| R10 | 10 kΩ 0402 (PC3 pull-up) | C25744 | Basic | 1 | 0.0010 |

- Not in the BOM: FSR pad pairs, test pads, tooling and mounting holes.
- **Do not use** C9900114354 ("JLCPCB Assembly CH32X035F7P6"). It is a non-buyable placeholder [H].
- JLC's **Basic and Preferred** libraries (351 + 1,235 parts, fully enumerated) contain **no connector at all** and no USB-bootloader MCU. Two Extended fees is therefore the floor for any design that meets the requirements [H].
- The STM32F072C8T6 (C80488) is $2.77 at qty 1, which explains most of the gap to the STM32 design [H].

### 5.2 Cost (fees: JLC "PCB Assembly Cost" page, updated Oct 22, 2026)

Model: buy = max(qty × boards, JLC minimum) + JLC attrition, priced at that quantity's tier. The same model reproduces the RP2040 README within $0.14.

| Item | 2 boards | 5 boards |
|---|---:|---:|
| PCB, 5 pcs, 2 layers | 2.00 | 2.00 |
| Economic PCBA setup | 8.18 | 8.18 |
| Stencil | 1.53 | 1.53 |
| Extended fees, 2 × 3.07 (MCU, USB-C) | 6.14 | 6.14 |
| Components (breakdown below) | 4.29 | 6.09 |
| Joints: 93 × boards × 0.0016 | 0.30 | 0.74 |
| X-ray (TSSOP/SOT/USB-C all leaded; API `xrayFlag = false`) | 0.00 | 0.00 |
| **Subtotal** | **22.44** | **24.68** |
| + confirm parts placement (recommended on the first order) | **22.89** | **25.13** |
| per assembled board | 11.45 | 5.03 |

Components line (buy qty × unit price):

| Part | 2 boards | 5 boards |
|---|---|---|
| U1 | 2 × 0.5054 = 1.01 | 5 × 0.5054 = 2.53 |
| U2 | 7 × 0.132 = 0.92 | same |
| J1 | 5 × 0.0726 = 0.36 | 8 × 0.0726 = 0.58 |
| D1 | 9 × 0.0854 = 0.77 | same |
| SW1 | 13 × 0.0197 = 0.26 | same |
| LED | 30 × 0.0077 = 0.23 | same |
| 10 µF | 30 × 0.0111 = 0.33 | same |
| 100 nF | 35 × 0.0055 = 0.19 | 45 × 0.0055 = 0.25 |
| 22 kΩ | 30 × 0.0039 = 0.12 | same |
| 5.1 kΩ | 35 × 0.0008 = 0.03 | same |
| 1 kΩ | 30 × 0.0011 = 0.03 | same |
| 10 kΩ | 35 × 0.0010 = 0.04 | same |
| **Total** | **4.29** | **6.09** |

If JLC counts the spares toward the minimum order, the totals are $22.00 and $24.90.

| Design | 2 boards | 5 boards |
|---|---:|---:|
| RP2040 rev 1.0 (README; X-ray and placement check included) | $38.22 (35–38) | $54.12 (46–54) |
| STM32F072C8T6 (earlier estimate) | ~$27–28 | ~$38 |
| **CH32X035F7P6** | **$22.89** | **$25.13** |

- **Savings per order:** about $15 (2 boards) and $29 (5 boards) against the RP2040; about $5 and $13 against the STM32F072.
- **Fixed cost per order** is $17.85, so 3 extra assembled boards cost only about $2.24. **Ordering 5 assembled is the better deal** unless the boards are throw-away iterations.
- **Not included:** shipping and import VAT/duty, which the quote shows before payment.
- **Optional one-off: MCU pre-order into the JLC private parts library.** 10 pcs = $3.97, 20 pcs = $7.94. The API shows `preMinPurchaseNum = 23`, which would be about $9.13; check at checkout. JLC does not say whether the $3.07 Extended fee still applies to library parts, so assume it does [M].

---

## 6. Risks, ranked

**Blocker:** none found for the chip or for JLC assembly. Two design rules are blockers *if ignored*:

- **(B1) Fit the 5.1 kΩ Rd on CC1 and CC2.** Without them, C-to-C hosts give no VBUS.
- **(B2) Never use PC3 for an FSR or a pull-down.** If RST is enabled, the 22 kΩ pull-down would hold the chip in reset, including the bootloader.

Both are handled by §4.

**Major**

| # | Risk | Mitigation |
|---|---|---|
| M1 | **Crystal-less clock: device time is off by 0.8 % typ, up to −1.7/+1.6 % (0–70 °C).** `fsr_hand.timesync.ClockSync` clamps drift at **500 ppm** (`max_drift_ppm=500.0`, clamp at line ~145). With a 1 % error, `t_host` would be off by up to about 0.3 s over the 30 s window, and the 0.25 s step detector could keep firing. | Raise `max_drift_ppm` to about 30,000 for this board (choose it from the `board` field in `INFO`). Add a test with a simulated 1–2 % clock error. Reword PROTOCOL.md: "jitter-free spacing, scale uncalibrated by up to 2 %". Optionally trim HSITRIM (about 0.23 % per step) from the host-measured drift. |
| M2 | **First-flash details.** The bootloader stays only about 3–5 s, and wchisp does not wait for the device. Factory chips may be read-protected or carry test firmware. Unprotecting needs a re-plug. | An `fsr-hand flash` tool that polls for `55e0`, handles unprotect → re-plug → flash, and is unit-tested against the logged sessions in wchisp issues #38/#43/#68. wchisp as fallback. BOOT button always fitted. |
| M3 | **Young firmware stack.** TinyUSB's X035 port: merged 2026-09-27, not released, tested only by its author on hardware, refactored 2026-11-15/16. Its `make flash` needs a WCH-Link, and `board_reset_to_bootloader()` is empty. | Pin a commit. Run a CDC soak test (200 Hz streaming plus command bursts, check `seq` gaps) on the first boards. Avoid EP4. Write our own boot jump and ISP flash target. Fallbacks: WCH EVT SimulateCDC cut down to a CDC device, or ch32fun `fsusb`. |
| M4 | **MCU stock: 748 pcs in one shared JLC/LCSC pool**, newly listed. | Pre-order 10–23 pcs into the private parts library (about $4–9). Fallbacks need re-work: CH32X035G8U6 (QFN-28, 7,333 in stock, +$1.64/board X-ray, new footprint) or CH32X033F8P6 (same TSSOP-20 footprint but a **completely different pinout**, so a new layout). |
| M5 | **No emulator.** The first time the firmware runs on silicon is on the first boards. (Partly mitigated since: `ch32emu`, see the status note; still open for silicon timing, analog behaviour, the ROM ISP and electrical USB.) | Portable protocol core plus a host pty build that runs the existing pytest suite (§7.3). Optionally a cheap CH32X035 dev board for early bring-up; it flashes over USB (price not checked). |

**Minor**

- **USB enumeration on the user's PC or hub with ±1–2 % clock:** works on every reference board [M].
  - Test 50+ replugs on the real robot PC, including through any hub. Keep the board away from temperature extremes.
- **ADC crosstalk between channels** (21 pF sampling capacitor): about 4–6 LSB (0.15 % FS) at the default 16× / 200 Hz, and 15–24 LSB (0.4–0.6 % FS) at 64×, depending on what the neighbouring finger does [M, calculation].
  - Keep 16× as the default. For higher oversampling, use a grouped regular sequence (for example A0, A0, A0, A0, A1, …). The regular group holds up to 16 conversions [H, RM ch.10], so grouping by 4 cuts this error by 4.
- **ADC accuracy is specified only at VDD = 5 V** (INL ±20 LSB maximum). Pin leakage (±2 µA maximum × 22 kΩ) is a worst-case 44 mV static offset.
  - Both are far below FSR spread. The per-finger tare and calibration on the host absorb them.
- **Flash 48 vs 62 KB:**
  - The datasheet table says 62K; the naming rule, wchisp and chprog say 48K.
  - One real F7P6 read 62 KB from ESIG_FLACAP (ch32fun PR #960).
  - Link for 48 KB (the firmware is expected at 15–25 KB). Report ESIG_FLACAP in `INFO`.
- **RAM is 20 KB.** The RP2040 firmware uses about 15 KB of static RAM (DMA buffer 4 KB, reply buffer 3 KB, CDC about 2.3 KB).
  - Trim: maximum oversampling 64, or accumulate in the DMA half/full interrupts; reply buffer about 1.5 KB.
- **Factory RST_MODE varies.** wchisp cannot write it (only `config reset`, which disables RST).
  - The PC3 pull-up and capacitor make the board indifferent to it.
- **IWDG and the BOOT jump:** the RM says a software-started IWDG is off after a system reset, but one community report says it survives a software reset.
  - Test on the first board. If it survives, set the watchdog timeout longer than an ISP session, or skip the IWDG in v1. BOOT + re-plug always works.
- **Licences:** the TinyUSB BSP compiles WCH EVT SDK files, which carry the WCH licence ("used for microcontroller manufactured by Nanjing Qinheng"). That is fine on a WCH chip, but the project is not MIT-only.
  - Do not copy wagiminator's CC BY-SA code into the firmware; use it as reference only.
- **CPL rotation of a new part:** +270° derived from the footprint, with no JLC reports yet.
  - Run the CPL check. Buy the $0.45 placement confirmation.
- **PC10/PC11 are bonded to D+/D−.** Never drive them; no peripheral remap onto them.

**Open questions** (only answerable on the first boards or at checkout):

1. Do JLC-supplied F7P6 parts arrive blank, read-protected, or with WCH test firmware? What are their RST_MODE, bootloader version (2.40/2.60/newer) and ESIG_FLACAP? Run `wchisp info` on board 1.
2. Does the software BOOT jump reach the ROM USB ISP without PC17 high on this package and bootloader version?
3. How long exactly is the ISP idle window? Does holding BOOT, or a periodic READ_CONFIG, extend it?
4. Does the IWDG survive a software reset?
5. Does crystal-less USB enumerate reliably on the robot PC's ports and hub? What is the actual HSI error? `fsr-hand` will show it as drift_ppm once M1 is fixed.
6. Is the TinyUSB X035 CDC path stable under continuous 200 Hz–1 kHz streaming?
7. Does the JLC quote show exactly 2 Extended fees and no X-ray line? Does a pre-ordered library part still pay $3.07? Is the pre-order minimum 23?
8. Is the stocked lot affected by the ADC erratum? This does not matter with the chosen pins.

---

## 7. Recommended firmware stack, toolchain and host changes

### 7.1 Firmware

- **USB:** TinyUSB (MIT), **pinned to a specific master commit** after PR #3703 and the Nov 2026 refactor. Record it in `VERSIONS.txt`, as the RP2040 build does.
  - The RP2040 firmware already uses the TinyUSB CDC API (`tud_cdc_line_state_cb`, `tud_cdc_write_clear`, …), so `main.c`'s protocol layer ports almost unchanged.
  - Use CDC on EP1–EP3 and never EP4, which has no DMA on the X035 [H].
- **Chip support:** the WCH EVT SDK (startup, system, peripheral drivers), at the commit TinyUSB's `get_deps.py` pins (openwch/ch32x035 @c6253942). The WCH licence applies.
- **Own code:**
  - A sampler: a timer-triggered regular scan of A0/A1/A4/A5 with circular DMA and half/full-transfer interrupts summing each frame.
    - ADC clock 48/8 = 6 MHz, 11-cycle sampling.
    - Keep the 0..65520 scale.
  - The `BOOT` command and the 1200-baud touch → `SystemReset_StartMode(Start_Mode_BOOT)` + `NVIC_SystemReset()`. Call it from the main loop, after `tud_disconnect()`, not inside the USB interrupt.
  - USB serial number from the 96-bit ESIG UID (0x1FFFF7E8/EC/F0) [H].
  - **Hard-code the 3.3 V USB PHY setting** instead of auto-detecting. ch32fun master gets this wrong today (issue #977).
  - Set the system clock to 48 MHz (reset default is HSI/6 = 8 MHz).
  - Set unused pins as pull-up or pull-down inputs.
  - Leave PC10/PC11 and the option bytes alone.
- **Toolchain:** a stock RISC-V GCC with `-march=rv32imac_zicsr_zifencei -mabi=ilp32`. ISRs use `__attribute__((interrupt))` (as TinyUSB's BSP does), not MounRiver's `"WCH-Interrupt-fast"`.
  - Either the xpack `riscv-none-elf-gcc`, pinned with sha256 into `~/.cache` like the existing `build.sh`, or Manjaro's `extra/riscv64-elf-gcc` 16.2.0 + `riscv64-elf-newlib` (pacman, if a system package is acceptable).
  - Add a CI grep that fails on "WCH-Interrupt-fast", and a size check (< 48 KB).
- **Fallbacks:** WCH EVT `SimulateCDC` reduced to a plain CDC device (WCH licence, MounRiver-style code), or ch32fun `fsusb` once PR #969 is merged. The protocol core stays the same in both.
- **Later, optional:** TinyUF2 for the X035 (adafruit/tinyuf2 PR #640, open). It would give RP2040-style drag-and-drop, but costs 16 KB of flash and is unmerged.

### 7.2 Flasher

`fsr-hand flash`: a Python ISP client derived from `chprog.py` (MIT, keep the attribution), with pyusb as an optional extra.

1. Sends `BOOT`, then polls for `4348/1a86:55e0`.
2. Identifies the chip (0x2357).
3. Reads the config. If RDPR ≠ 0xA5: unprotect → `isp_end` → "re-plug now" → wait.
4. Erases, writes, verifies, resets.
5. Waits for `/dev/ttyACM*` and checks `INFO fw_version`.

Only one board may be in ISP mode at a time: the bootloader has no USB serial number. wchisp is the documented fallback.

### 7.3 Testing before the boards arrive

1. Split the firmware into a portable core (parser, CSV/BIN framing, CRC-16, rate and oversampling math, reply overflow) and a platform layer. Unit-test the core with host gcc.
2. Build the core as a host program that serves a pty with a fake ADC, and run the existing [`../host/tests`](../host/tests) suite against it (`test_pty.py`). This proves PROTOCOL.md compatibility.
3. Cross-build in CI: size, map and attribute checks.
4. Test the ISP client against a mock device, using the published wchisp session logs as test vectors. chprog's XOR key derivation already matches the issue #68 log [H].
5. Add a timesync test with a 1–2 % device-clock error (M1).

### 7.4 Host and protocol changes (outside the board)

*Status: implemented in [`host/`](../host/README.md) (fsr_hand 2.0.0); see the status note at the top. The list below is the plan as written.*

- **`device.py`:** accept a list of (VID, PID) identities. Today it hard-codes `2E8A:000A` (lines 30–31). Reusing Raspberry Pi's VID on WCH silicon is not appropriate.
- **VID:PID choice** (the user's decision; **decided: `1a86:fe0c` + the product string**, documented as private use):
  - WCH's own CDC example ID `1a86:fe0c`, plus the product string "FSR Hand Sensor". This is the analogue of the RP2040's generic Pico ID; fine for a private lab, and the host also matches the product string.
  - Or a free pid.codes `1209:xxxx` if the project is published as open hardware.
- **udev rule:** as in §3.1.
- **`cli.py` `boot`:** the help text currently describes UF2/RPI-RP2. Map it to BOOT + ISP.
- **PROTOCOL.md (new board variant):**
  - new `usb_id`, `board` and `pins` values;
  - no Raspberry Pi reset interface;
  - the `t_us` wording (M1);
  - `BOOT` → ROM USB ISP instead of the UF2 drive;
  - recovery = BOOT + re-plug, with no RESET button;
  - drop "a blank board always starts in the bootloader";
  - an ADC rate limit of about 250 kS/s instead of 500 kS/s in the `RATE`/`OS` auto-adjust.
- **Unchanged:** the `fsr_hand` protocol parser, calibration and full-scale value.

---

## 8. Claims that stayed unverified or rest on weak evidence

- **ROM ISP idle timeout of about 3–5.5 s:** community reports only; WCH gives no figure [M]. That a READ_CONFIG ping extends it is untested [L].
- **What arrives from JLC:** whether a factory-blank F7P6 enters ISP by itself ([L], secondary source wch-web-isp), and whether JLC parts arrive read-protected or with RST enabled (only F8U6/WeAct cases are known): no data.
- **`wchisp config reset` clearing X035 protection:** confirmed only at code level; no user reported success [M/L]. chprog's single-session unprotect-and-flash is unproven.
- **Software BOOT entry to USB ISP:** one hardware report (BLOOPPAD-MAXX PR #1), package and bootloader version unknown [M].
- **IWDG after a software reset:** the RM and a community report contradict each other. Unresolved.
- **Crystal-less USB on the user's PC and hub:** cannot be known before testing.
- **TinyUSB X035 CDC under sustained streaming:** only the port author tested it on hardware.
- **ADC performance at 3.3 V and ENOB:** not specified by WCH.
- **JLC fees and stock:** whether the Extended fee applies to pre-ordered private-library parts is not stated by JLC. The pre-order minimum (23 pcs) is an API field, not a published rule. Stock changes daily.
- **CPL rotation (+270°):** derived from the EasyEDA footprint drawing; not yet run through the project's CPL check.
- **General knowledge, not re-checked in this run:** STM32F072 facts (CRS crystal-less USB, ROM DFU, ADC quality); the XC6206 current-limit behaviour on a shorted FSR pad; the absence of any third-party X035 emulator (a negative claim; the project has since written its own, `ch32emu`).

Key sources:

- DS V2.3: p.2 product table, p.6 §1.4.12, p.11 pinout, p.15–19 Table 2-1 and notes 3/4/8, p.22 Table 2-3 note 2, p.24 Tables 3-2/3-4/3-5, p.26 Table 3-9 (HSI), p.34–35 Tables 3-23/3-24/3-25 (ADC), p.42 §4.6, p.44 naming rule.
- RM V2.0: §8.3.2.4 AFIO_CTLR p.74–76, ch.10 ADC, ch.18 USBFS, ch.19 ESIG, §20.3.4 FLASH_STATR p.239, §20.3.10 p.243, Table 20-4 option bytes p.247–248, §21.2.15/16 CC p.255–256.
- WCH EVT: F7P6 schematic page 5; Board Reference V1.3 §5.
- Tools and firmware: wchisp (`devices/0x23-CH32X03x.yaml`, `src/transport/usb.rs`, issues #38/#43/#68/#114); wagiminator MCU-Flash-Tools `chprog.py` and Development-Boards `CH32X035F7P6_DevBoard`; hathach/tinyusb PR #3703 and `hw/bsp/ch32x035`; cnlohr/ch32fun issue #977, PRs #960/#969; phyx-be/BLOOPPAD-MAXX PR #1.
- JLC/LCSC:
  - https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035F7P6/C56121189
  - https://www.lcsc.com/product-detail/C56121189.html
  - https://jlcpcb.com/help/article/pcb-assembly-price (Oct 22, 2026)
  - https://jlcpcb.com/capabilities/pcb-assembly-capabilities
  - https://jlcpcb.com/help/article/pcb-assembly-faqs
- The working notes, raw JLC API responses and cost scripts behind this report were kept outside the repository.
