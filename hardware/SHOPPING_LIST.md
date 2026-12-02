# Hardware Shopping List & Sensor Connection Guide

Remaining parts to order — plus the safe no-melt sensor connection guide — for putting **4-tier fingertip touch, `< 1 ms` IMU crash detection, `32 kHz` acoustic predictive maintenance, and per-finger short protection** onto one Pollen **Amazing Hand** using the **`STM32G431CBT6` Rev-B2** board ([`fsr_usb_stm32g431/`](fsr_usb_stm32g431/README.md)).

*Excludes items already ordered/on hand (FSR400B sensors, cameras, M2/M3/M4 fasteners & brass heat-set inserts, zip ties, USB-C cable, PETG filament, carbon-fiber tubes, resistor kit, kitchen scale, multimeter — see [`mechanical/hand_saddle/README.md`](mechanical/hand_saddle/README.md#fasteners-cables--hardware-bom-one-hand) for print and fastener specs).*

> **Quick navigation:** [Order overview](#order-overview-at-a-glance) · [1. JLCPCB assembled board (`fsr_usb_stm32g431` Rev-B2)](#1-jlcpcb-assembled-board-fsr_usb_stm32g431-rev-b2) · [JLCPCB remark & 6-point check](#jlcpcb-checkout-remark-copy-paste-verbatim) · [2.1 JST GH 1.25 mm cables](#21-pre-wired-jst-gh-125-mm-2-pin-cables) · [2.2 No-melt connection supplies](#22-no-melt-fsr400b-connection-and-fingertip-mounting-supplies) · [3. How to connect FSR400B safely (no-melt guide)](#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) · [Day-1 Order & Bring-Up Checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)

---

## Order overview (at a glance)

| Bucket | Where | Key items | Approx. cost |
|---|---|---|---:|
| **1. Assembled PCB (Rev-B2)** | JLCPCB Economic PCBA (`PT=0`, `xrayFlag=False`) | **2 boards** (`$53.75` JLC / `~$63.75` landed = **`~54.2–56.1 CHF`**, safely below `CHF 61.73` Swiss VAT cliff!) or **5 boards** (`$81.94` JLC / `~$91.94` landed = **`~78.2–80.9 CHF`**) — `fsr_usb_stm32g431` Rev-B2 (`STM32G431CBT6` + `LSM6DSVETR` + `ZTS6216` + `R23 1 kΩ / C21 10 nF` AA filter + populated `J6` Qwiic I2C), all **58 parts (0 DNP)** placed by JLC (6 Extended) incl. `$0.45` placement check | **`$53.75` (2 pcs)** / `$81.94` (5 pcs) *(+ ~$10 shipping)* |
| **2. Board cables** | AliExpress / drone shop | `10 ×` **JST GH 1.25 mm 2-pin** single-ended `300 mm` `28 AWG` cables (**raised top locking latch — NOT `MX1.25`!**) | `~$3–6` |
| **3. No-melt connection & mounting supplies** | AliExpress / local electronics | `2.54 mm` female Dupont jumper wires (or pre-made GH1.25-to-Dupont 30 cm), plain non-adhesive `Ø 1.5 mm` & `Ø 3.5–4.0 mm` heat-shrink, Kapton tape, thin `≤ 0.1 mm` non-foam double-sided film tape *(optional Method 2 only: low-temp/leaded solder & alligator clips)* | `~$6–12` |

---

## 1. JLCPCB assembled board (`fsr_usb_stm32g431` Rev-B2)

Every component on the `28.0 × 34.0 × 1.6 mm` board (`STM32G431CBT6` 170 MHz MCU, `LSM6DSVETR` 7.68 kHz 6-axis IMU, `ZTS6216` top-port analog MEMS mic + `R23 1.0 kΩ / C21 10 nF` anti-aliasing filter, 4× `220 Ω` per-finger short limiters, 4× `JST GH` connectors, populated `J6` `SH1.0mm-4P-WT` Qwiic I2C connector, `USB-C`) is **top-side SMD only** and placed by JLCPCB (`100%` Economic PCBA `PT=0`, `xrayFlag=False`, **0 DNP**) — you do **not** solder anything on the PCB.

- **Production files to upload:** [`fsr_usb_stm32g431/hardware/production/`](fsr_usb_stm32g431/hardware/production/)
  - `fsr_usb_stm32g431_jlcpcb_gerbers.zip`
  - `bom_jlcpcb.csv` (23 BOM lines, 58 placed parts, 6 Extended, 0 DNP — including populated `J6` Qwiic `C53055320`)
  - `cpl_jlcpcb.csv` (all 58 parts `< 0.10 mm` pad match in JLCPCB rotation convention)
- **Order quantity & Swiss VAT threshold (`CHF 61.73`):**
  - **2 assembled boards** *(recommended for Swiss import — zero VAT/customs handling fee!)*: **`$53.75`** JLC subtotal (`~$63.75` landed w/ ~$10 Global Standard shipping = **`~54.2–56.1 CHF`** at 0.85–0.88 CHF/USD, safely below `CHF 61.73`).
  - **5 assembled boards:** **`$81.94`** JLC subtotal (`~$91.94` landed = **`~78.2–80.9 CHF`**).
  - *Drop-in budget IMU alternative:* swapping `U3` `C41785564` (`LSM6DSVETR`) → `C17496470` (`LSM6DSVQTR`, exact same `2.5 × 3.0 mm` LGA-14L footprint & rotation) lowers 2 boards to **`$50.59` JLC (`~51.5–53.3 CHF` landed)** and 5 boards to **`$74.06` JLC**.
- **Mandatory JLCPCB checkout settings** (step-by-step order & Day-1 bench bring-up guide: [`fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md`](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)):
  - **PCB:** 2 layers, `28.0 × 34.0 mm`, `1.6 mm` FR-4, Green solder mask, HASL lead-free, 1 oz copper, single PCB (do **not** V-cut panelize).
  - **PCBA:** **Economic**, **Top side**, **2 pcs** (or 5 pcs), **Tooling Holes: `Added by Customer`** (`TH1–TH3` already in board).
  - **Confirm parts placement:** **Yes (`$0.45`)** — verify the 6 items in the visual checklist below before paying!
  - **Order remark:** Paste the exact remark block below into JLCPCB's **"Remark"** box before checkout (covers **both** `J5` shell-leg soldering AND `MK1` top-port MEMS mic protection!).

### JLCPCB Checkout Remark (Copy-Paste Verbatim)

```text
1) J5 (TYPE-C-16PIN-2MD-073, LCSC C2765186): please confirm paste-in-hole reflow or wave-solder on all 4 through-hole shell mounting legs (paste apertures are included on the 4 shell slots).
2) MK1 (ZTS6216, LCSC C481302, top-port analog MEMS microphone): NO aqueous wash and NO ultrasonic cleaning — use no-clean solder paste only; please offset the pick-and-place vacuum nozzle off the top acoustic port hole so the MEMS diaphragm is not damaged.
```

> **Why both remarks are critical:** `J5`'s 4 through-hole shell legs carry 100% of USB-C plug shear and 360° cable-shield EMI grounding, while aqueous wash, ultrasonic cleaning, or vacuum suction directly over `MK1`'s open top acoustic port will permanently destroy the `ZTS6216` MEMS diaphragm.

### 6-Point `$0.45` JLCPCB Placement Preview Visual Checklist (60 Seconds Before Paying)

Open JLCPCB's **3D Placement Preview** (compare side-by-side against [`fsr_usb_stm32g431/media/top_annotated.png`](fsr_usb_stm32g431/media/top_annotated.png) and [`fsr_usb_stm32g431/media/board_map.png`](fsr_usb_stm32g431/media/board_map.png)):

- [ ] **1. `U1` (`STM32G431CBT6`, LQFP-48) pin-1 dot:** Pin-1 circle sits at the **front-right corner** (nearest `C9` / `J6`), aligned with the white silkscreen dot.
- [ ] **2. `U3` (`LSM6DSVETR`, LGA-14L) pin-1 dot:** Pin-1 mark sits at the **bottom-right corner** (facing `U1` / `C4`), aligned with the silkscreen dot.
- [ ] **3. `MK1` (`ZTS6216`, top-port MEMS mic) port & orientation:** Circular acoustic port on the **top metal lid** faces upward (unobstructed), with pin-1 corner toward `R23`/`C21`/`C19` (top-right of `MK1`).
- [ ] **4. `D1`, `D2`, `D3` polarity:**
  - `D1` (`SRV05-4`, SOT-23-6): pin-1 dot at **top-left** (toward `SW1` / `USB_DM`), `VBUS` pin 5 at **middle-right**.
  - `D2` (Green `STAT`, 0805) & `D3` (Red `FAULT`, 0603): cathode band/mark faces **left** (outer board edge, `GND`), anode faces right toward `R5`/`R6`.
- [ ] **5. `J1–J4`, `J5`, `J6` openings facing outward:** `J1–J4` (GH1.25) cable mouths face **outward** off the left/right edges; `J5` USB-C mouth overhangs the **rear edge** (`y = 0`); `J6` Qwiic 4-pin JST-SH mouth faces the **front edge** (`+Y`, toward fingers) with pin 1 (`GND`) at the rear-right pad.
- [ ] **6. `U2` (`XC6206P332MR-G`, SOT-23-3) pins:** Single pin 3 (`VIN` / `VBUS`) faces **right** (toward `C1`), while pins 1 (`GND`) and 2 (`VOUT` / `+3V3`) face **left**.

> **First-flash DFU note (ST AN2606 Pattern 15 — zero programmer needed):** Unlike STM32G0/L4, a brand-new blank `STM32G431CBT6` has **no automatic blank-flash `EMPTY` bootloader**. For **both first bring-up and subsequent reflashes**, **hold `SW1` (`BOOT`) while plugging in USB-C**, release once `0483:df11` appears in `lsusb`, and run [`bringup_check.py`](fsr_usb_stm32g431/bringup_check.py) (`--check-dfu --flash`) or `dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D <fw.bin>` ([details](fsr_usb_stm32g431/README.md#3-crystal-less-rom-usb-dfu-flashing-zero-programmer-needed) · [one-stop Day-1 checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)).

### Three Mandatory Multiphysics Assembly Rules (Proven in 3D EM & FEA)

1. **Twist all 4× `28 AWG` FSR pairs at `1 turn/cm`:** Cuts coplanar `SCS0009` servo PWM & brush-arc magnetic pickup by **`-40.3 to -42.2 dB`** (`M_eff: 49.5 → 0.39 nH`), dropping false contact alarms from `14.1%` to **`0.00%`** ([`em_spice` report](fsr_usb_stm32g431/sim/em_spice/README.md)).
2. **Use a properly braided shielded USB-C cable** (bonded 360° to `J5`'s 4 THT shell legs): Achieves **`+11.4 dB` FCC Part 15 Class B / CISPR 32 radiated-EMI margin** (`34.6 dBµV/m @ 480 MHz`) vs **`-8.5 dB` FAIL** (`48.5 dBµV/m @ 85 MHz`) with an unshielded cable (an optional clip-on NiZn ferrite adds `+4.0 dB` → `+15.4 dB` margin).
3. **Always zip-tie the USB-C cable into the dorsal saddle `USB_ANCHOR`:** Cuts `15 N` upward cable-peel PCB strain **`8.3×`** (`742.2 → 89.1 µε`), keeping continuous board & solder-joint strain safely below the `500 µε` IPC-9704 limit (`SF = 160×`, [`mech_crash` report](fsr_usb_stm32g431/sim/mech_crash/README.md)).

---

## 2. AliExpress order: board cables and no-melt connection supplies

Order these at the same time as the PCB so everything arrives together.

### 2.1 Pre-wired JST GH 1.25 mm 2-pin cables

| Qty | Item | Exact spec | Search terms / part numbers | Notes |
|---:|---|---|---|---|
| **10** | **Pre-wired board cables** (**JST GH 1.25 mm, 2-pin, locking latch**) | **Single-ended** (GH 2P plug on one end, free stripped/tinned leads on the other), **300 mm (30 cm)**, **28 AWG** (silicone jacket preferred; UL1571/UL1007 PVC fine) | `GH1.25 2P single head cable 300mm 28AWG` · `JST GH 1.25mm 2 pin cable with lock buckle 30cm` · `Pixhawk GH1.25 2 pin silicone cable 30cm` | **4** for fingers (`F1` 280 mm, `F2` 205 mm, `F3` 210 mm, `F4` 205 mm) + **2** spares + **4** for fixed-resistor bench test plugs. *Alternative:* buy **5 × double-ended 600 mm** GH1.25 2P cables and cut each in half (= 10 × 300 mm). Do **not** cut 150–200 mm double-ended cables in half — they will be too short! |

#### Critical connector mating warning (`J1–J4`)

The board headers (`J1–J4`) are **Hong Cheng `HC-GH1.25-2PWT`** (LCSC `C53151897`), a **JST GH 1.25 mm 2-pin SMD right-angle latching** receptacle (mates with JST `GHR-02V-S` and compatibles).

**Do NOT accidentally buy `MX1.25` / "Micro JST 1.25 mm" / Molex PicoBlade!** On AliExpress, most listings returned by `"JST 1.25mm 2 pin cable"` are actually `MX1.25` (Molex PicoBlade), which has the same 1.25 mm pin pitch and white housing color **but a different shell shape and no latch — it will NOT plug into this board.**

| Connector family | Pitch | Visual check in product photos | Mates with `J1–J4`? |
|---|---:|---|---|
| **JST GH (`GH1.25`, `GHR-02V-S`)** | **1.25 mm** | **Raised top locking latch tab** (press with fingernail to unclip, like a tiny Ethernet plug) + guide ribs on sides; often sold for Pixhawk / flight controllers | **YES — buy this** |
| `MX1.25` / "Micro JST 1.25" / Molex PicoBlade | 1.25 mm | Smooth flat top, **no locking latch**, only tiny side friction bumps/ears | **NO — will NOT fit** |
| `JST SH` (`SH1.0`) | 1.00 mm | Smaller pitch, no latch (Qwiic / STEMMA QT style; matches populated `J6`) | **NO** |
| `JST ZH` (`ZH1.5`) / `JST PH` (`PH2.0`) | 1.50 / 2.00 mm | Larger pitch, no top latch | **NO** |

#### Polarity & finger cut lengths

- **Polarity:** Resistive FSRs have **no polarity** — either wire of a 2-pin GH cable can connect to either pin of the FSR400B. (For multimeter probing, each channel's `+3V3` supply pin feeds through its `220 Ω` short-limiter `R11–R14`: `J1` pin 1, `J2` pin 2, `J3` pin 1, `J4` pin 2; the other pin is `F1_IN..F4_IN`.)
- **Verified Rev-B2 dorsal saddle cut lengths** (connector face to sensor joint, including `41.3 mm` MCP+PIP joint-flex allowance + `15 mm` margin; do the final trim on the hand with each finger fully closed):

| Channel | Finger | Board edge (top view) | Cut length |
|---|---|---|---:|
| `F1` (`J1`) | Thumb | Left, rear | **280 mm** |
| `F2` (`J2`) | Index | Left, front | **205 mm** |
| `F3` (`J3`) | Middle | Right, front | **210 mm** |
| `F4` (`J4`) | Ring | Right, rear | **205 mm** |

### 2.2 No-melt FSR400B connection and fingertip mounting supplies

| Qty | Item | Exact spec | Needed for |
|---:|---|---|---|
| 1 pack (10–20 pcs) | **2.54 mm female Dupont jumper wires** (F-F, 10 cm, 28 AWG) | Standard 0.1" (2.54 mm) female crimp sockets (2-pin housings handy) | **Method 1** solderless-on-sensor adapter leads *(or buy pre-made `GH1.25 2P to Dupont 2P Female` 30 cm cables with the GH top locking latch)* |
| 1 assortment | **Heat-shrink tubing (plain, NON-adhesive)** | Must include **Ø 1.5 mm** (individual pins/wires) and **Ø 3.5–4.0 mm** (pair over-sleeve) | Insulating both pins/joints without sealing the FSR air vent |
| 1 roll | **Kapton (polyimide) tape** | 5–10 mm narrow width | Securing the sensor joint and insulating tight spots cleanly |
| 1 roll / sheet | **Thin double-sided adhesive film tape** | Thin film/laminating tape (e.g., 3M 467MP, **≤ 0.1 mm**; **NOT thick foam tape**) | Mounting each FSR flat onto its Ø 8 mm rigid fingertip backing disc |
| 1 spool *(optional — Method 2 soldering only)* | **Low-temp solder (`Sn42/Bi58`, 138 °C)** OR **leaded solder (`Sn63/Pb37`, 183 °C)** | 0.5–0.8 mm rosin-core wire | Only needed if choosing Method 2 tab soldering (or wire-to-wire splices in Method 1); **never use lead-free SAC305 on FSR tabs** |
| 2 pcs *(optional — Method 2 soldering only)* | **Small alligator/crocodile clips** or reverse-action metal tweezers | Smooth/flat metal jaws | Only needed if choosing Method 2 — clamped on the metal pin between the PET film and solder spot as a heat sink |

---

## 3. How to connect `FSR400B` sensors to the `GH1.25` cables safely

### Why soldering directly to FSRs is risky

An FSR is printed silver-carbon ink on a **0.30 mm thin PET polyester film**. PET softens around **120–150 °C**, and Interlink's integration guide warns that substrate damage occurs above **215 °C**. Standard lead-free solder (`SAC305`) melts at **217 °C** (with irons running at 330–370 °C):

- **Bare PET tails:** Never touch a soldering iron to printed silver traces — the plastic melts instantly and the trace lifts.
- **Crimped metal solder-tab pins** (standard on `FSR400B Short Tail` with two 2.54 mm metal pins crimped onto the tail): Heat conducts straight up the metal pin into the crimp zone. Holding an iron on the pin for more than 1–2 seconds melts the PET right behind the crimp and permanently ruins (opens or shorts) the sensor.

**First step before connecting:** Look closely at the end of the tail. Most `FSR400B Short Tail` units ship with **two crimped 2.54 mm pitch flat metal pins** (use Method 1 or Method 2 below). If a batch ever ships with **bare plastic traces and no metal pins**, skip straight to Method 3.

---

### Method 1 (Recommended): Zero-heat plug-in using 2.54 mm female Dupont contacts

**Best for beginners, zero risk of melting an FSR, and lets you swap a worn sensor in 30 seconds without touching a soldering iron.**

Because the crimped pins on `FSR400B Short Tail` are spaced on a standard **2.54 mm (0.1")** pitch, a 2-pin 2.54 mm female Dupont socket slides right onto them.

**Two ways to build the adapter lead:**
- **Option 1A (cleanest & exact length — recommended):** Cut a **2-pin female Dupont pigtail** (~2–3 cm long) off a cheap 10 cm female-to-female 2.54 mm jumper ribbon, and join its two wires to your cut **GH1.25 2-pin cable** *on the workbench with the FSR nowhere near the heat* (either solder wire-to-wire + Ø 1.5 mm heat-shrink, or use white 26–24 AWG low-temp solder-seal butt sleeves).
- **Option 1B (zero soldering at all):** Buy pre-made **`GH1.25 2-pin` to `2.54 mm 2-pin Female Dupont`** adapter cables (`30 cm`, 28 AWG — check photos for the GH top locking latch!). Note: pre-made cables come untwisted and at fixed length, so twist the pair (`1 turn/cm`) and take up excess slack neatly on the saddle/finger.

**Step-by-step (sensor end):**
1. **Twist the GH cable (`1 turn/cm`)** over its entire length to cut servo PWM & brush-arc magnetic pickup by **`-40 to -42 dB`** before making the splice.
2. **Optional low-profile slim mod** (recommended on compact fingertips): A black plastic 2-pin Dupont housing is ~14 × 5.1 × 2.5 mm. If you want an even slimmer joint (~9 × 4 × 1.6 mm), gently lift the tiny plastic retaining tab on the black housing with a needle, slide out the **two bare metal female barrels**, and cover each barrel individually with **Ø 1.5 mm plain heat-shrink** so the two barrels can never short together.
3. **Check spring grip on the flat FSR pin:** Crimped FSR solder tabs are flat stamped metal (~0.25–0.40 mm thick), slightly thinner than a 0.64 mm square Arduino header pin. Test-fit one female contact on one FSR pin; if it feels loose, gently press the female contact's inner spring leaf ~0.2 mm inward with tweezers or a needle tip before sliding it on.
4. **Slide both female contacts onto the two FSR pins** (either wire to either pin — non-polarized). Gently tug and test with a multimeter while wiggling (`> 1 MΩ` untouched, drops smoothly to a few `kΩ` when pressed, zero jumps).
5. **Insulate & lock mechanically:** Wrap the joint cleanly with narrow **Kapton tape** or shrink **Ø 4 mm plain (non-adhesive) heat-shrink** over both contacts — **stop at least 1 mm short of the PET tail edge** so the air vent stays open.
6. **Strain-relieve right behind the joint:** Fix the cable to the dorsal/lateral side of the distal phalanx with a `2.5 mm` zip tie so finger motion never pulls on the pins.

---

### Method 2 (Slimmest & permanent): Quick heat-sinked soldering onto the crimped metal pins

Use this **only** if your sensors have the crimped metal pins and you want the absolute thinnest permanent joint (practice care — test on a spare first if available):

1. **Use low-temperature solder `Sn42/Bi58` (melts at 138 °C, iron at 220–240 °C)** or **leaded `Sn63/Pb37` (melts at 183 °C, iron at 280–300 °C)**. **Never use lead-free `SAC305` (217 °C)** on FSR tabs.
2. **Pre-cut, twist (`1 turn/cm`), strip 2 mm, and pre-tin** the free ends of the GH1.25 cable; slide Ø 1.5 mm (×2) and Ø 4 mm (×1) plain heat-shrink onto the wires first.
3. **Clamp a thermal heat sink:** Clip a small metal **alligator/crocodile clip** or **reverse-action metal tweezers** tightly onto the metal tab **between the plastic PET film and the solder spot** so heat is absorbed before it reaches the plastic.
4. **Solder at the very outer tip of the pin:** Lay the pre-tinned wire along the outer end of the tab (as far from the PET as possible) and touch the iron for **1 to 2 seconds maximum**. Wait 10 seconds to cool completely before repeating on the second pin.
5. **Inspect & insulate:** Verify the two pins have zero solder bridge (2.54 mm is close), shrink Ø 1.5 mm plain tubing over each pin individually, then shrink Ø 4 mm plain tubing over both (**stopping 1 mm short of the PET tail edge**). Use a low-heat air gun or the side of the iron — never touch the hot tip to the sensor.

---

### Method 3 (Fallback only if sensors arrive with bare PET tails — no metal pins)

If your sensors arrive with only flat silver ink printed on clear/white plastic and no crimped metal pins:

- **Amphenol FCI 2-pin 2.54 mm "Clincher" crimp connector** (e.g., SparkFun `COM-14194`, male or female): push the bare tail fully into the clincher and squeeze it shut with flat-jaw pliers so the piercing teeth bite both silver traces, then plug or solder your GH1.25 cable to the clincher's metal pins away from the plastic.
- **Alternative:** Two-part **silver-filled conductive epoxy** (zero heat; clamp wires flat while curing and add strong mechanical strain relief right behind the joint).

---

### Five non-negotiable FSR survival rules (all methods)

1. **Keep the tail air vent open:** A microscopic vent runs down the tail to its cut edge. Never seal that edge with epoxy, glue, or adhesive-lined heat-shrink (it causes non-repeatable readings; Interlink Integration Guide §9).
2. **Never use super glue (cyanoacrylate) or flux-remover solvents** near the sensor — they attack and crack the PET substrate.
3. **Never crease or bend sharply at the head or crimp:** Keep tail bend radius **≥ 2.5 mm**; bend the flexible 28 AWG cable wires *behind* the heat-shrink, never the metal pins.
4. **Leave zero bare metal exposed:** Even though Rev-B2's per-finger `220 Ω` limiters (`R11–R14`) cap dead shorts to `15.0 mA` and prevent USB brownout, an uninsulated wire touching ground or a servo body will still blind that finger (`0` counts) or trigger `FAULT_FSR_SHORT`. Cover every contact cleanly.
5. **Mount flat on a tiny rigid backing disc:** The Amazing Hand fingertip shell is soft TPU. Stick a small rigid **Ø 8 mm flat disc** (thin 0.5–1 mm PET/PLA) onto the palmar pad first, then mount the FSR flat onto the disc with thin non-foam double-sided tape (no grit or trapped air bubbles, which preload the sensor). Check with a multimeter (`> 1 MΩ` untouched, few `kΩ` pressed) **before** plugging into the PCB.

Full finger routing, knuckle flat-U slack loops, and `fsr-hand` channel checks: [`docs/fsr_wiring.md`](docs/fsr_wiring.md).
