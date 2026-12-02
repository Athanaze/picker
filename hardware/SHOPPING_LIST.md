# Hardware Shopping List & Sensor Connection Guide

Remaining unbought parts — plus the safe no-melt sensor connection guide — for putting **4-tier fingertip touch, `< 1 ms` IMU crash detection, `32 kHz` acoustic predictive maintenance, and per-finger short protection** onto one Pollen **Amazing Hand** using the **`STM32G431CBT6` Rev-B2** board ([`fsr_usb_stm32g431/`](fsr_usb_stm32g431/README.md)).

> **Already owned / ordered (not listed below):**
> - **Ordered at JLCPCB:** Assembled **`fsr_usb_stm32g431` Rev-B2** sensor PCB (`STM32G431CBT6` + `LSM6DSVETR` + `J1–J6`). When the boards arrive, follow the one-stop **[Day-1 Bring-Up & Order Checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)** and run **[`bringup_check.py`](fsr_usb_stm32g431/bringup_check.py)** (pre-power multimeter check, DFU flash, automated rail/sensor self-test, and 60-second kitchen-scale calibration).
> - **Already on hand:** `FSR400B` sensors, cameras, `ESP32-CAM` modules, `M2`/`M3`/`M4` fasteners & brass heat-set inserts, zip ties, `USB-C` cable, `PETG` filament, `3K` carbon-fiber tubes, resistor kit, kitchen scale, and digital multimeter (see [`mechanical/hand_saddle/README.md`](mechanical/hand_saddle/README.md#fasteners-cables--hardware-bom-one-hand) for print and fastener specs).

> **Quick navigation:** [Remaining order overview](#remaining-order-overview-at-a-glance) · [1.1 JST GH 1.25 mm cables](#11-pre-wired-jst-gh-125-mm-2-pin-cables) · [1.2 No-melt connection supplies](#12-no-melt-fsr400b-connection-and-fingertip-mounting-supplies) · [2. Optional upgrades](#2-optional-upgrades-skip-if-already-owned) · [3. How to connect FSR400B safely (no-melt guide)](#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) · [Day-1 Bring-Up Checklist](fsr_usb_stm32g431/BRINGUP_AND_ORDER_CHECKLIST.md)

---

## Remaining order overview (at a glance)

| Priority & Bucket | Where | Remaining unbought items | Approx. cost (USD / CHF) |
|---|---|---|---:|
| **1.1 Required — Board cables** | AliExpress / drone shop | `10 ×` **JST GH 1.25 mm 2-pin** single-ended `300 mm` `28 AWG` cables (**raised top locking latch — NOT `MX1.25`!**) | `~$3–6` (`~CHF 3–5`) |
| **1.2 Required — No-melt FSR supplies** | AliExpress / local electronics | `2.54 mm` female Dupont jumper wires (or pre-made GH1.25-to-Dupont 30 cm), plain non-adhesive `Ø 1.5 mm` & `Ø 3.5–4.0 mm` heat-shrink, narrow `5–10 mm` Kapton tape, thin `≤ 0.1 mm` non-foam double-sided film tape *(optional Method 2 only: low-temp/leaded solder & smooth-jaw alligator clips)* | `~$6–12` (`~CHF 5–11`) |
| **Required subtotal (hand bring-up)** | — | **Everything still needed to wire & test the ordered PCB** | **`~$9–18` (`~CHF 8–16`)** |
| **2.1 Optional — Rover crawler motor** | AliExpress / RC shop | `1 ×` **540-size `55T` or `80T` brushed crawler motor** for Absima Hot Shot *(confirm 2-wire brushed stock motor first; optional smaller steel pinion `~CHF 2–3`)* | `~$5–10` (`~CHF 4.50–8.50`) |
| **2.2 Optional — Fingertip puck elastomer** | 3D-print / silicone shop *(skip if TPU owned)* | **Option A:** `TPU 85A–95A` (`1.75 mm`, only `~18 g` needed for 4 fingers) for [`fsr_fingertip_puck/`](mechanical/fsr_fingertip_puck/README.md) sleeves/pucks — **OR Option B:** two-part platinum-cure **`Shore 00-30 / 10A` silicone** trial kit for the PETG cast mold | `~$17–28` (`~CHF 15–25`, TPU) *or* `~$22–40` (`~CHF 20–35`, silicone) |

*Totals at `~0.85–0.88 CHF/USD`: **Required only = `~CHF 8–16`** · **Required + `55T/80T` crawler motor = `~CHF 12.50–24.50`** · **Required + crawler motor + `TPU` spool = `~CHF 27.50–49.50`** (all well under the `CHF 61.73` Swiss import VAT cliff).*

---

## 1. Required now: AliExpress board cables & no-melt FSR supplies

Order these while the JLCPCB boards are in transit so you can plug in and calibrate all four fingers on Day 1.

### 1.1 Pre-wired JST GH 1.25 mm 2-pin cables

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

### 1.2 No-melt FSR400B connection and fingertip mounting supplies

| Qty | Item | Exact spec | Needed for |
|---:|---|---|---|
| 1 pack (10–20 pcs) | **2.54 mm female Dupont jumper wires** (F-F, 10 cm, 28 AWG) | Standard 0.1" (2.54 mm) female crimp sockets (2-pin housings handy) | **Method 1** solderless-on-sensor adapter leads *(or buy pre-made `GH1.25 2P to Dupont 2P Female` 30 cm cables with the GH top locking latch)* |
| 1 assortment | **Heat-shrink tubing (plain, NON-adhesive)** | Must include **Ø 1.5 mm** (individual pins/wires) and **Ø 3.5–4.0 mm** (pair over-sleeve) | Insulating both pins/joints without sealing the FSR air vent |
| 1 roll | **Kapton (polyimide) tape** | 5–10 mm narrow width | Securing the sensor joint and insulating tight spots cleanly |
| 1 roll / sheet | **Thin double-sided adhesive film tape** | Thin film/laminating tape (e.g., 3M 467MP, **≤ 0.1 mm**; **NOT thick foam tape**) | Mounting each FSR flat onto its Ø 8 mm rigid fingertip backing disc / PETG shim |
| 1 spool *(optional — Method 2 soldering only)* | **Low-temp solder (`Sn42/Bi58`, 138 °C)** OR **leaded solder (`Sn63/Pb37`, 183 °C)** | 0.5–0.8 mm rosin-core wire | Only needed if choosing Method 2 tab soldering (or wire-to-wire splices in Method 1); **never use lead-free SAC305 on FSR tabs** |
| 2 pcs *(optional — Method 2 soldering only)* | **Small alligator/crocodile clips** or reverse-action metal tweezers | Smooth/flat metal jaws | Only needed if choosing Method 2 — clamped on the metal pin between the PET film and solder spot as a heat sink |

---

## 2. Optional upgrades (skip if already owned)

None of these block Day-1 PCB bring-up; buy only what you do not already have on hand.

### 2.1 Absima Hot Shot `55T` / `80T` brushed crawler motor swap

| Qty | Item | Exact spec | Approx. cost | Notes |
|---:|---|---|---:|---|
| 1 *(optional)* | **540-size brushed crawler motor (`55T` or `80T`)** | Standard 540 can, 3.175 mm shaft, 2-wire brushed (`55T` or `80T` winding) | `~CHF 4.50–8.50` (`~$5–10`) | **Check motor wires first** (2 wires = brushed `40A` ESC; 3 wires = brushless). Replaces the fast stock `15T` motor on the existing `40A` brushed ESC for `~4–5×` slower crawl & `~4–5×` higher torque per amp under SO-101 arm payload ([`corridor_buggy/README.md` §3](corridor_buggy/README.md#cheapest-upgrade-path-confirm-motor-type-then-swap-to-a-55t-or-80t-crawler-motor)). |
| 1 *(optional)* | **Smaller steel pinion gear** | `3.175 mm` bore; **verify stock spur pitch (`48DP` vs `Mod 0.6`) before buying** | `~CHF 2–3` | Optional extra mechanical gear reduction alongside the `55T/80T` motor. |

### 2.2 Fingertip actuator puck elastomer (`TPU 85A–95A` or `Shore 00-30 / 10A` silicone)

For the zero-support Amazing Hand fingertip actuator pucks & strain-relief sleeves in [`mechanical/fsr_fingertip_puck/`](mechanical/fsr_fingertip_puck/README.md) (eliminates the bare `~20 g` `FSR400B` dead-zone → `0.016 g` preloaded touch resolution). **Pick Option A or Option B only if not already owned** — the companion backing shims and 2-cavity mold print in PETG (already owned).

| Option | Item | Exact spec | Approx. cost | Notes |
|---|---|---|---:|---|
| **Option A** *(easiest)* | **Soft `TPU 85A–95A` filament** | `1.75 mm`, Shore `85A` (extra berry-gentle) or `95A` (easiest on direct-drive), `250 g`–`1 kg` spool | `~CHF 15–25` (`~$17–28`) | Prints all 4× `fingertip_fsr_sleeve.stl` caps + `fsr400b_dome_puck.stl` pucks (`~18 g` total for 4 fingers; supports OFF). Skip if you already own TPU! |
| **Option B** *(cast silicone)* | **Two-part platinum-cure silicone (`Shore 00-30` or `10A`) + mold release** | Trial kit (e.g., Smooth-On Ecoflex `00-30` or Dragon Skin `10A`) | `~CHF 20–35` (`~$22–40`) | Casts ultra-soft berry-gentle domes in the PETG 2-cavity mold [`fsr400b_silicone_mold.stl`](mechanical/fsr_fingertip_puck/README.md#casting-ultra-soft-shore-00-30--10a-silicone-pucks-part-c-mold). |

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
5. **Mount flat on a tiny rigid backing disc:** The Amazing Hand fingertip shell is soft TPU. Stick a small rigid **Ø 8 mm flat disc** (thin 0.5–1 mm PET/PLA, or the contoured PETG [`fsr400b_backing_shim.stl`](mechanical/fsr_fingertip_puck/README.md)) onto the palmar pad first, then mount the FSR flat onto the disc with thin non-foam double-sided tape (no grit or trapped air bubbles, which preload the sensor). Check with a multimeter (`> 1 MΩ` untouched, few `kΩ` pressed) **before** plugging into the PCB.

### Three mandatory multiphysics harness & mounting rules

1. **Twist all 4× `28 AWG` FSR pairs at `1 turn/cm`:** Cuts coplanar `SCS0009` servo PWM & brush-arc magnetic pickup by **`-40.3 to -42.2 dB`** (`M_eff: 49.5 → 0.39 nH`), dropping false contact alarms from `14.1%` to **`0.00%`** ([`em_spice` report](fsr_usb_stm32g431/sim/em_spice/README.md)).
2. **Use a properly braided shielded USB-C cable** (bonded 360° to `J5`'s 4 THT shell legs): Achieves **`+11.4 dB` FCC Part 15 Class B / CISPR 32 radiated-EMI margin** (`34.6 dBµV/m @ 480 MHz`) vs **`-8.5 dB` FAIL** (`48.5 dBµV/m @ 85 MHz`) with an unshielded cable (an optional clip-on NiZn ferrite adds `+4.0 dB` → `+15.4 dB` margin).
3. **Always zip-tie the USB-C cable into the dorsal saddle `USB_ANCHOR`:** Cuts `15 N` upward cable-peel PCB strain **`8.3×`** (`742.2 → 89.1 µε`), keeping continuous board & solder-joint strain safely below the `500 µε` IPC-9704 limit (`SF = 160×`, [`mech_crash` report](fsr_usb_stm32g431/sim/mech_crash/README.md)).

Full finger routing, knuckle flat-U slack loops, and `fsr-hand` channel checks: [`docs/fsr_wiring.md`](docs/fsr_wiring.md).
