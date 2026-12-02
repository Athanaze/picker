# JLCPCB Order & Day-1 Bench Bring-Up Checklist (`fsr_usb_stm32g431` Rev-B2)

One-stop, beginner-friendly walkthrough from clicking **Order** at JLCPCB to a verified, kitchen-scale-calibrated **`STM32G431CBT6` Rev-B2** sensor board on your workbench — **zero hand soldering** and **zero external programmer** required.

> **Quick navigation:** [1. Before Clicking Pay at JLCPCB](#1-before-clicking-pay-at-jlcpcb) · [2. When the Boards Arrive (Before Plugging USB)](#2-when-the-boards-arrive-before-plugging-usb) · [3. Automated Day-1 Bring-Up (`bringup_check.py`)](#3-automated-day-1-bring-up-bringup_checkpy) · [LED Blink Codes](#led-blink-codes-d2-green-stat--d3-red-fault) · [Troubleshooting Failure Verdicts](#troubleshooting-failure-verdicts)

---

## 1. Before Clicking Pay at JLCPCB

### 1.1 Upload the 3 Production Files & Lock Settings

Upload all 3 files from [`hardware/production/`](hardware/production/) to **JLCPCB Economic PCBA** (`100%` top-side SMD, **58 placed parts, 0 DNP, `PT=0`, `xrayFlag=False`**):

| Upload Slot | File | Notes |
|---|---|---|
| **Gerber** | [`fsr_usb_stm32g431_jlcpcb_gerbers.zip`](hardware/production/fsr_usb_stm32g431_jlcpcb_gerbers.zip) | `2 layers`, `28.0 × 34.0 mm`, `1.6 mm` FR-4, **Green**, **HASL (lead-free)**, `1 oz` copper, single PCB (**do NOT V-cut panelize**) |
| **BOM** | [`bom_jlcpcb.csv`](hardware/production/bom_jlcpcb.csv) | 23 BOM lines, 58 placed parts, 6 Extended, **0 DNP** (includes populated `J6` Qwiic `C53055320`) |
| **CPL** | [`cpl_jlcpcb.csv`](hardware/production/cpl_jlcpcb.csv) | All 58 parts verified `< 0.10 mm` pad match in JLCPCB rotation convention |

**Checkout options:**
- **PCBA Type:** **Economic** · **Assembly Side:** **Top side**
- **Quantity:** **2 pcs** *(recommended for Swiss import: `$53.75` JLC / `~54.2–56.1 CHF` landed — safely below the `CHF 61.73` VAT cliff!)* or **5 pcs** (`$81.94` JLC)
- **Tooling Holes:** **`Added by Customer`** (`TH1–TH3` are already in the Gerbers)
- **Confirm Parts Placement:** **`Yes ($0.45)`** — mandatory so you can visually check orientation in step 1.3 before paying!

*(Full cost breakdown & drop-in budget IMU alternative `LSM6DSVQTR` `C17496470`: see [`README.md` §7](README.md#7-live-jlcpcb-economic-pcba-pt0-bom--cost-breakdown). Remaining cables & sensor supplies to buy: [`../SHOPPING_LIST.md`](../SHOPPING_LIST.md).)*

#### Future Reorder Notes (JLCPCB Economic PCBA — Docs Only)

> [!IMPORTANT]
> The repository's [`hardware/production/`](hardware/production/) Gerber/BOM/CPL files stay locked to the ordered board. Keep these two JLCPCB Economic PCBA tips handy for any future reorder:
> 1. **JLCPCB `Surface Finish: OSP` default trap:** JLCPCB now auto-defaults 2-layer FR-4 orders to **`OSP`**, which grays out **`Economic PCBA`**. Switch **`Surface Finish`** to **`LeadFree HASL`** or **`HASL(with lead)`** to unlock `Economic PCBA`.
> 2. **`MK1` Economic drop-in note:** `ZTS6216` (`C481302`) has `needAuditFlag=True` on JLCPCB Economic PCBA. For any future Economic reorder, **`C50275774`** (`Gettop NA-FFA381-A10-1`, `$0.50`, `PT=0`, `needAuditFlag=False`, `64 dBA`, `1.6–3.6 V`) is a verified **`0°`-rotation** drop-in top-port analog MEMS mic. *(If `MK1` was left unpopulated on the first Economic order, Tiers 1, 2 & 4 — 4× FSR, `LSM6DSVETR` IMU crash stop, USB-C, and `J6` Qwiic — still run 100% cleanly.)*

### 1.2 Copy-Paste JLCPCB Checkout Remark (Verbatim)

Paste **both** factory instructions together into JLCPCB's **"Remark"** box before checkout:

```text
1) J5 (TYPE-C-16PIN-2MD-073, LCSC C2765186): please confirm paste-in-hole reflow or wave-solder on all 4 through-hole shell mounting legs (paste apertures are included on the 4 shell slots).
2) MK1 (ZTS6216, LCSC C481302, top-port analog MEMS microphone): NO aqueous wash and NO ultrasonic cleaning — use no-clean solder paste only; please offset the pick-and-place vacuum nozzle off the top acoustic port hole so the MEMS diaphragm is not damaged.
```

### 1.3 6-Point `$0.45` JLCPCB Placement Preview Visual Checklist (60 Seconds)

Open JLCPCB's 3D Placement Preview and verify these **6 items** side-by-side against the annotated component guide below (full pad coordinates in [`media/board_map.png`](media/board_map.png)):

<p align="center">
  <img src="media/top_annotated.png" width="96%" alt="Annotated top view of fsr_usb_stm32g431 Rev-B2 showing U1, U3, MK1, D1, D2, D3, U2, J1-J6, and SW1">
</p>

- [ ] **1. `U1` (`STM32G431CBT6`, LQFP-48) pin-1 dot:** Pin-1 circle is at the **front-right corner** (nearest `C9` / `J6`), aligned with the silkscreen dot.
- [ ] **2. `U3` (`LSM6DSVETR`, LGA-14L) pin-1 dot:** Pin-1 dot is at the **bottom-right corner** (facing `U1` / `C4`), aligned with the silkscreen dot.
- [ ] **3. `MK1` (`ZTS6216`, top-port MEMS mic) port & orientation:** Circular acoustic port on the **top metal lid** faces upward cleanly, pin-1 corner toward `R23`/`C21`/`C19` (top-right of `MK1`).
- [ ] **4. `D1`, `D2`, `D3` polarity:**
  - `D1` (`SRV05-4`, SOT-23-6): pin-1 dot at **top-left** (toward `SW1` / `USB_DM`), `VBUS` pin 5 at **middle-right**.
  - `D2` (Green `STAT`, 0805) & `D3` (Red `FAULT`, 0603): cathode band faces **left** (board outer edge, `GND`), anode faces right toward `R5`/`R6`.
- [ ] **5. `J1–J4`, `J5`, `J6` openings facing outward:** `J1–J4` (`GH1.25`) mouths face **outward** off the left/right edges; `J5` USB-C mouth overhangs the **rear edge** (`y = 0`); `J6` Qwiic 4-pin JST-SH mouth faces the **front edge** (`+Y` toward fingers) with pin 1 (`GND`) at the rear-right pad.
- [ ] **6. `U2` (`XC6206P332MR-G`, SOT-23-3) pins:** Single pin 3 (`VIN` / `VBUS`) faces **right** (toward `C1`); pins 1 (`GND`) and 2 (`VOUT` / `+3V3`) face **left**.

Once all 6 boxes match, click **Pay**!

---

## 2. When the Boards Arrive (Before Plugging USB)

Take **2 minutes** on an **unpowered** board before ever plugging in USB-C.

### 2.1 30-Second Multimeter Continuity Check (Unpowered!)

Set your multimeter to **Continuity / Resistance (`Ω`)** (board unplugged, no FSR or Qwiic cables attached):

| Rail Pair | Where to Probe | Healthy Reading | Stop & Inspect If... |
|---|---|---|---|
| **`+3V3` to `GND`** | Bottom test pads **`TP5` (`3V3`)** and **`TP6` (`GND`)** (clearly labeled on the underside silkscreen — see [`media/bottom.png`](media/bottom.png)) | Brief cap-charge beep is normal, then steady **`> 1 kΩ`** (climbing into tens of `kΩ`) | Continuous beep / steady **`< 20 Ω`** (dead short — do **not** plug USB!) |
| **`VBUS` to `GND`** | Top side **`U2` pin 3** (the single right-hand pin of `U2`, facing `C1`) or **`C1`** top pad vs **`J5` metal USB-C shell** (or `TP6` `GND`) | Steady **`~20 kΩ`** (through `R15 + R16` `VBUS/2` divider; never shorted) | Continuous beep / steady **`< 20 Ω`** (shorted `VBUS` — check `J5`, `D1`, `C1`, `U2`) |

Also glance over the board under good light: confirm all 4 `J5` through-hole USB-C shell legs have clean solder fillets, `U1` legs have zero solder bridges, and `MK1`'s circular top acoustic port is clean and open.

### 2.2 Critical `MK1` MEMS Microphone Warning

> **DO NOT wash the board, rinse with IPA/flux remover, or blow compressed air into `MK1` (`ZTS6216`)!**
>
> - Liquid solvent or water wicks straight down the top acoustic port hole and permanently clogs/corrodes the MEMS diaphragm.
> - Compressed air blasts exceed the diaphragm's acoustic overload limit and rupture it instantly.
> - Leave the factory no-clean flux untouched. If you ever need to wipe a fingerprint elsewhere on the PCB, use a barely damp cotton swab well away from `MK1`.

### 2.3 Mechanical Mounting & Harness Preparation (Verified in FEA & 3D EM)

Follow these 4 rules when installing the board onto the dorsal PETG saddle ([`../mechanical/hand_saddle/README.md`](../mechanical/hand_saddle/README.md)):

- [ ] **Seat PCB flat & snug `3 × M2 × 4 mm` screws gently by hand:** Confirm `J5`'s 4 through-hole shell legs drop cleanly into the saddle's `USB_LEG_RELIEF` pockets, then tighten the `3 × M2 × 4 mm` screws at `H1–H3` gently by hand (**`M2 × 4 mm` only** — `M2 × 5 mm` bottoms out in the brass insert! Do not over-torque or leave loose; loose M2 screws show up in the `460–750 Hz` IMU FFT band).
- [ ] **Always zip-tie the USB-C cable into `USB_ANCHOR`:** Use a properly **braided shielded USB-C cable** and lock it with a `3.6 mm` zip tie at the dorsal saddle's rear **`USB_ANCHOR`**. Proven in coupled FEA ([`sim/mech_crash/README.md`](sim/mech_crash/README.md)): this prevents **`742 µε`** (`742.2 µε`) cable-peel PCB strain under a `15 N` tug — cutting strain **`8.3×`** down to **`89.1 µε`** (safely under the `500 µε` IPC-9704 limit!).
- [ ] **Twist all 4× `28 AWG` FSR pairs (`~1 twist/cm`):** Before clicking the latching **JST GH 1.25 mm** plugs (`NOT MX1.25`) into `J1–J4`, twist every pair at **`~1 twist/cm`** (`1 turn/cm`). Proven in 3D EM ([`sim/em_spice/README.md`](sim/em_spice/README.md)): cuts coplanar `SCS0009` servo PWM & brush-arc magnetic pickup by **`-40.3 to -42.2 dB`**, dropping false contact alarms from `14.1%` to **`0.00%`**.
- [ ] **Zero-heat FSR400B sensor wiring:** Connect the four `FSR400B Short Tail` sensors using the no-melt `2.54 mm` female Dupont method (and keep each tail's cut-edge air vent open!) — step-by-step in [`../SHOPPING_LIST.md` §3](../SHOPPING_LIST.md#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) and [`../docs/fsr_wiring.md`](../docs/fsr_wiring.md).

---

## 3. Automated Day-1 Bring-Up (`bringup_check.py`)

[`bringup_check.py`](bringup_check.py) automates DFU flashing, full rail/sensor Power-On Self-Test (`POST`), interactive finger checks, and 60-second kitchen-scale calibration.

### 3.1 One-Time Linux Prerequisites & Offline Dry-Run

```bash
# Install dfu-util + pyserial (pick your distro):
sudo apt install dfu-util usbutils python3-serial          # Debian / Ubuntu
# sudo pacman -S dfu-util usbutils python-pyserial         # Arch / Manjaro

# Optional udev rule (non-root USB access + stops ModemManager grabbing /dev/ttyACM0):
sudo cp hardware/host/70-fsr-hand.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger

# Offline dry-run (zero hardware required — verifies script, parsers & LUT math):
python3 hardware/fsr_usb_stm32g431/bringup_check.py --smoke-test-demo
```

*(Need to build `picker_revb.bin` first? Run `make` inside [`firmware/`](firmware/README.md) — see [`firmware/README.md`](firmware/README.md), [`firmware/board_pins.h`](firmware/board_pins.h), and [`README.md` §3](README.md#3-crystal-less-rom-usb-dfu-flashing-zero-programmer-needed).)*

### 3.2 Three Copy-Paste Day-1 Commands

#### Step 1 — Enter USB-DFU & Flash Firmware (Hold `SW1`!)

> **ST AN2606 Pattern 15 reminder:** A brand-new blank `STM32G431CBT6` has **no** automatic blank-flash DFU mode. **Hold `SW1` (`BOOT`) while plugging USB-C into a 5 V port**, then release `SW1` once plugged in.

```bash
python3 hardware/fsr_usb_stm32g431/bringup_check.py \
  --check-dfu --flash hardware/fsr_usb_stm32g431/firmware/build/picker_revb.bin
```

*What it does:* Verifies `0483:df11` in `lsusb` / `dfu-util -l`, validates the Cortex-M4F vector table inside `picker_revb.bin`, and runs `dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D ...`. The `:leave` modifier immediately resets the board into application firmware and enumerates `/dev/ttyACM0` (no unplug needed!).

#### Step 2 — Automated Full Rail, Sensor & Finger Self-Test

Set the board **stationary on your flat bench** with all 4 fingertips resting untouched, then run:

```bash
python3 hardware/fsr_usb_stm32g431/bringup_check.py \
  --selftest --port /dev/ttyACM0
```

*(Pass `--no-interactive` to skip the interactive finger-press step in automated bench scripts.)*

**Automatic PASS/FAIL checks performed:**
1. **`+3V3` rail (`VREFINT`-derived):** `3.15–3.45 V`
2. **`VBUS` USB rail (`PB11` `ADC1_IN14`):** `4.60–5.35 V` nominal (**warns** on `< 4.70 V` cable sag or **`> 5.40 V`** approaching `U2 XC6206`'s `6.0 V` absolute max; **fails** `< 4.60 V` or `>= 5.75 V`)
3. **`U3 LSM6DSVETR` 6-axis IMU (`SPI1`):** `WHO_AM_I == 0x70`, stationary gravity `|a| = 1.00 ± 0.10 g`, stationary gyro bias `< 5.0 dps`
4. **`MK1 ZTS6216` acoustic floor (`OPAMP3` → `ADC2`):** RMS `> 0` (alive) and `< 1500 LSB` (not saturated/railed)
5. **`J1–J4` all 4× `FSR400B` channels:** `< 100 LSB` idle when untouched, `0` `FAULT_FSR_SHORT` (`> 4000 LSB`), plus a live interactive press check confirming `F1 (Thumb)` → `F4 (Ring)` each rise cleanly without crosstalk or shorts
6. **`J6` Qwiic `I2C1` bus (`PA15`/`PB7`):** clean idle `4.7 kΩ` pull-ups (`SCL=1`, `SDA=1`) + lists any optional attached Qwiic device addresses

#### Step 3 — 60-Second Kitchen-Scale Calibration (`fsr_cal.json`)

Place a tareable digital kitchen scale next to the hand, tare to `0 g`, and run:

```bash
python3 hardware/fsr_usb_stm32g431/bringup_check.py \
  --calibrate-scale --port /dev/ttyACM0 --out fsr_cal.json
```

*What it does:* Walks you through `0 g, 20 g, 50 g, 100 g, 300 g` (customizable via `--weights`) per finger, fits a **monotone piecewise-linear lookup table (LUT)** via isotonic regression (PAVA), runs a mid-range repeatability check (`<= 10% FS` Interlink FSR400B target), and saves `fsr_cal.json` with both grams and Newtons! *(You can also stream & log calibrated forces with [`../host/README.md`](../host/README.md).)*

---

## LED Blink Codes (`D2` Green `STAT` / `D3` Red `FAULT`)

Both LEDs sit at the rear-left corner near `U2` (clearly visible from above and behind on the dorsal saddle; matches [`firmware/README.md` §3](firmware/README.md#3-led-blink-codes-d2-green-stat--d3-red-fault)):

| `D2` Green (`STAT`, `PB13`) | `D3` Red (`FAULT`, `PB12`) | Board State | Action |
|---|---|---|---|
| **Off** | **Off** | Unpowered, blank Flash (no firmware yet), or inside **ST ROM USB-DFU** (`0483:df11`) | Normal while holding `SW1` for DFU — run Step 1 (`--check-dfu --flash`) |
| **3 fast flashes** on boot, then **1 Hz slow heartbeat** | **Off** | **POST PASS** — healthy idle, USB CDC ready (`/dev/ttyACM0`) | Ready for `--selftest`, `--calibrate-scale`, or streaming |
| **5 Hz fast flicker** | **Off** | **Active telemetry streaming** (`CSV`, `BIN`, or `FULL`) over USB CDC | Normal high-rate grasp / logging transmission |
| **1 Hz heartbeat** | **Solid ON** (latched in `< 5 µs`) | **`< 1 ms` Hardware IMU Crash Latch** (`U3 INT1 >= 4.0 g`, `DUR = 2`) or **`FAULT_FSR_SHORT`** (`> 4000 LSB`) | Inspect hand/arm or finger cable; run `--selftest` and send `CLEAR` over USB CDC to reset latch |
| **Off** | **1 blink** on boot | **POST FAIL — Supply rail** (`+3V3` outside `3.15–3.45 V` or `VBUS` outside `4.60–5.40 V`) | Check USB port/cable voltage and `U2` (`XC6206`) |
| **Off** | **2 blinks** on boot | **POST FAIL — IMU** (`U3` `WHO_AM_I != 0x70`, `|a|` outside `0.9–1.1 g`, or board moved during 1 s cal) | Keep board still during boot or inspect `U3` `SPI1` solder joints |
| **Off** | **3 blinks** on boot | **POST FAIL — FSR short** (`raw12 > 4000` on `J1–J4`) | Unplug finger cables one by one to isolate pinched wire |
| **Off** | **4 blinks** on boot | **POST FAIL — Mic / `OPAMP3`** (`MK1 ZTS6216` dead or railed) | Check `MK1` port & `R19`–`R20` bias (`PB0 ≈ 1.65 V`) |
| **Off** | **5 blinks** on boot | **POST FAIL — `J6` Qwiic `I2C1` bus stuck LOW** | Unplug external Qwiic device and check `R21`/`R22` (`4.7 kΩ`) pull-ups |

---

## Troubleshooting Failure Verdicts

| `bringup_check.py` Verdict | Likely Cause | Fix |
|---|---|---|
| **`DFU 0483:df11` FAIL (not detected)** | Plugged in without holding `SW1`, or using a charge-only USB-C cable | Unplug USB-C, **hold `SW1` (`BOOT`)**, plug into a 5 V port with a **data** USB-C cable, then release `SW1`. On Linux permission error (`LIBUSB_ERROR_ACCESS`), install `hardware/host/70-fsr-hand.rules` or re-run with `sudo`. |
| **`+3V3 Rail` FAIL (`< 3.15 V` or `> 3.45 V`)** | Shorted external load on `J6`/`J1–J4`, or `U2` LDO fault | Unplug `J6` Qwiic and `J1–J4` cables and re-test bare board. Re-check `U2` (`XC6206`) orientation and `C2`/`C3` solder joints. |
| **`VBUS` WARN (`< 4.70 V`) or FAIL (`< 4.60 V`)** | Long/thin high-resistance USB-C cable or unpowered USB hub drooping under load | Switch to a shorter, thicker braided 5 V USB-C cable or a direct motherboard / powered hub port. |
| **`VBUS` WARN (`> 5.40 V`) or FAIL (`>= 5.75 V`)** | Non-standard/over-voltage charger or misbehaving USB port approaching **`U2 XC6206`'s `6.0 V` abs-max** | **Unplug immediately** if `>= 5.75 V` and move to a standard regulated `5.0 V` PC USB port. |
| **`U3 IMU WHO_AM_I` FAIL (`!= 0x70`)** | `U3` rotated/unsoldered or `SPI1` CS `R17` issue | Inspect `U3` pin-1 corner (bottom-right facing `U1`/`C4`) and `R17` (`10 kΩ`) under magnification. |
| **`U3 IMU |a|` or `Gyro Bias` FAIL** | Board moved/vibrated during boot POST | Place board flat and completely still on desk, reset or re-run `POST` via `--selftest`. |
| **`MK1 Mic Acoustic Floor` FAIL (`0` or `>= 1500 LSB` / saturated)** | `MK1` intentionally unpopulated on first Economic order, damaged by aqueous wash/compressed air, or `OPAMP3` `1.65 V` bias (`R19/R20/C20`) fault | If `MK1` was left unpopulated on the first Economic order, this Tier 3 check is expected to report unpopulated while **Tiers 1, 2 & 4 (4× FSR, IMU crash stop, USB-C, Qwiic) run 100% cleanly** (see [Future Reorder Notes](#future-reorder-notes-jlcpcb-economic-pcba--docs-only) for `C50275774`). Otherwise verify `MK1` port is clean and was not washed; check `PB0` (`MIC_BIAS ≈ 1.65 V`) and `R23`/`C21`/`C19`. If only elevated ambient (`WARN`), re-test in a quieter room or switch firmware mic gain to `-15×`. |
| **`J1–J4` `FAULT_FSR_SHORT` (`> 4000 LSB`)** | Pinched finger cable or touching bare Dupont contacts (`220 Ω` `R11–R14` keeps the board 100% safe at `15 mA`) | Unplug the named connector (`J1`–`J4`) to confirm the fault clears, then insulate the Dupont pins with Ø 1.5 mm heat-shrink / Kapton tape. |
| **`J1–J4` Idle `>= 100 LSB` (untouched)** | Preload on fingertip sensor (trapped tape grit, bent tail, or tight TPU sleeve) | Ensure the FSR lies flat on its rigid Ø 8 mm backing disc with zero grit/bubbles and an open tail air vent. |
| **Interactive Touch Check FAIL (no rise or wrong finger)** | Unseated `GH1.25` latch, swapped `J1–J4` plugs, or open FSR tail | Verify each plug clicked until its top latch locked (`J1=Thumb`, `J2=Index`, `J3=Middle`, `J4=Ring`), and check the FSR with a multimeter (`> 1 MΩ` untouched → few `kΩ` pressed). |
| **`J6 Qwiic I2C1` FAIL (bus stuck low)** | Miswired external Qwiic device or solder bridge on `J6` / `R21` / `R22` | Unplug external Qwiic cable and re-run `--selftest`; inspect `J6` pins (`1=GND, 2=+3V3, 3=SDA, 4=SCL`) and `R21`/`R22` (`4.7 kΩ`). |
| **Calibration Repeatability `WARN`/`FAIL` (`> 10–15% FS`)** | Off-center fingertip press, sealed FSR air vent, or soft/uneven backing | Press dead-center on the Ø 5.08 mm active circle, verify the tail cut edge is not glued/sealed, and re-run `--calibrate-scale` for that finger (`--fingers <N>`). |

---

## Automated Unit Tests

Run the full offline test suite for `bringup_check.py`:

```bash
pytest -q hardware/fsr_usb_stm32g431/tests/test_bringup_check.py
```
