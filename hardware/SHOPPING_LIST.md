# Hardware Shopping List & Sensor Connection Guide

Everything you need to buy, print, and assemble to put 4-channel fingertip touch sensing (and an optional hand-eye camera) onto one Pollen **Amazing Hand** using the **CH32X035F7P6 Rev-A** board ([`fsr_usb_ch32x035/`](fsr_usb_ch32x035/README.md)).

> **Quick navigation:** [1. JLCPCB assembled board](#1-jlcpcb-assembled-board-fsr_usb_ch32x035-rev-a) · [2. FSR sensors & exact mating cables](#2-pressure-sensors--exact-mating-cables-order-asap) · [3. How to connect FSR400B safely (no-melt guide)](#3-how-to-connect-fsr400b-sensors-to-the-gh125-cables-safely) · [4. Wiring & connection supplies](#4-wiring--connection-supplies) · [5. Printed mount fasteners, inserts & USB cable](#5-printed-mount-fasteners-inserts--usb-cable) · [6. Bench-test & calibration kit (optional)](#6-bench-test-calibration--tuning-kit-optional-strongly-recommended)

---

## Order overview (at a glance)

| Bucket | Where | Key items | Approx. cost |
|---|---|---|---:|
| **1. Assembled PCB** | JLCPCB Economic PCBA | 5 × assembled `fsr_usb_ch32x035` Rev-A boards (all 30 parts placed by JLC) | ~$29 (+ shipping/VAT) |
| **2. Sensors & board cables** | AliExpress / LCSC / drone shop | 6 × `FSR400B Short Tail` + 10 × **JST GH 1.25 mm 2-pin** single-ended 300 mm 28 AWG cables (**locking latch!**) | ~$12–16 |
| **3. Sensor connection supplies** | AliExpress / local electronics | 2.54 mm female Dupont pigtails (solderless-on-sensor method), plain non-adhesive heat-shrink, Kapton + thin double-sided tape, low-temp/leaded solder | ~$8–15 |
| **4. Mount fasteners & USB cable** | AliExpress / hardware store | `2.5 × 22` plastic screws, `M2 × 4` & `M3 × 8` screws, M2/M3 heat-set inserts, mini zip ties, flexible silicone USB-C **data** cable, ~30 g PETG | ~$12–20 |
| **5. Bench test & calibration** *(optional)* | AliExpress / electronics | 1/4 W 1% resistor kit (`1k/15k/22k/100k`), kitchen scale (0.1–1 g), digital multimeter | ~$10–25 |

---

## 1. JLCPCB assembled board (`fsr_usb_ch32x035` Rev A)

Every component on the 24 × 32 mm board is top-side SMD and placed by JLCPCB — you do **not** solder anything on the PCB.

- **Production files:** [`fsr_usb_ch32x035/hardware/production/`](fsr_usb_ch32x035/hardware/production/)
  - `fsr_usb_ch32x035_jlcpcb_gerbers.zip`
  - `bom_jlcpcb.csv` (14 BOM lines, 30 parts)
  - `cpl_jlcpcb.csv` (rotations already in JLCPCB convention)
- **Recommended order quantity:** **5 assembled boards** (~$28.82 + $0.45 placement check, vs ~$26.50 for 2 boards — fixed setup/stencil/Extended fees are ~$20.92, so 3 extra assembled spares cost under $3).
- **Mandatory checkout settings** (full walkthrough in [`fsr_usb_ch32x035/README.md`](fsr_usb_ch32x035/README.md#ordering-at-jlcpcb-step-by-step)):
  - **PCB:** 2 layers, 24 × 32 mm, 1.6 mm FR-4, green solder mask, HASL, 1 oz copper, single PCB (do **not** V-cut panelize).
  - **PCBA:** **Economic**, **Top side**, **Tooling Holes: `Added by Customer`** (board has `TH1–TH3` in three corners).
  - **Confirm parts placement:** **Yes ($0.45)** — visually check `U1`, `D1`, `U2`, `J1–J4`, `J5`, `D2/D3`, and `SW1` orientation in JLCPCB's 2D/3D viewer before paying.
  - **Order remark:** `J5 (USB-C): please keep the solder paste on the 4 shell-leg slots (pin-in-paste) so the shell legs are soldered in reflow.`
  - **Stock check:** Check live stock of `U1` (`CH32X035F7P6`, LCSC `C56121189`) and `J1–J4` (`HC-GH1.25-2PWT`, LCSC `C53151897`; drop-in alternates listed in [`fsr_usb_ch32x035/README.md`](fsr_usb_ch32x035/README.md#fsr-connectors-and-cables)). Consider pre-ordering 10–25 pcs of `C56121189` into your private JLCPCB parts library if shared stock is low.

---

## 2. Pressure sensors & exact mating cables (order ASAP)

Order the cables at the same time as the PCB so they arrive together.

| Qty | Item | Exact spec | Search terms / part numbers | Notes |
|---:|---|---|---|---|
| **6** | **Fingertip pressure sensor** (`FSR400B Short Tail`) | **15.8 mm** total length, **Ø 7.62 mm** head, Ø 5.6 mm active area, 0.30 mm thin; **with crimped 2.54 mm metal solder-tab pins** | `FSR400B Short Tail 15.8mm 7.62mm` (Interlink FSR 400 Short Tail `34-00004` equivalent) | 4 for the hand + 2 spares. Fits the 10 mm Amazing Hand fingertip under the TPU shell and matches Rev-A's `22 kΩ + 100 nF` front end. **Do NOT buy `FSR402`** (18 mm head — too wide) or **`FSR406`** (40 mm square). |
| **10** | **Pre-wired board cables** (**JST GH 1.25 mm, 2-pin, locking latch**) | **Single-ended** (GH 2P plug on one end, free stripped/tinned leads on the other), **300 mm (30 cm)**, **28 AWG** (silicone jacket preferred; UL1571/UL1007 PVC fine) | `GH1.25 2P single head cable 300mm 28AWG` · `JST GH 1.25mm 2 pin cable with lock buckle 30cm` · `Pixhawk GH1.25 2 pin silicone cable 30cm` | **4** for fingers (`F1` 280 mm, `F2` 210 mm, `F3` 210 mm, `F4` 205 mm) + **2** spares + **4** for Rev-1 fixed-resistor bench test plugs. *Alternative:* buy **5 × double-ended 600 mm** GH1.25 2P cables and cut each in half (= 10 × 300 mm). Do **not** cut 150–200 mm double-ended cables in half — they will be too short! |

### Critical connector mating warning (`J1–J4`)

The board headers (`J1–J4`) are **Hong Cheng `HC-GH1.25-2PWT`** (LCSC `C53151897`), a **JST GH 1.25 mm 2-pin SMD right-angle latching** receptacle (mates with JST `GHR-02V-S` and compatibles).

**Do NOT accidentally buy `MX1.25` / "Micro JST 1.25 mm" / Molex PicoBlade!** On AliExpress, most listings returned by `"JST 1.25mm 2 pin cable"` are actually `MX1.25` (Molex PicoBlade), which has the same 1.25 mm pin pitch and white housing color **but a different shell shape and no latch — it will NOT plug into this board.**

| Connector family | Pitch | Visual check in product photos | Mates with `J1–J4`? |
|---|---:|---|---|
| **JST GH (`GH1.25`, `GHR-02V-S`)** | **1.25 mm** | **Raised top locking latch tab** (press with fingernail to unclip, like a tiny Ethernet plug) + guide ribs on sides; often sold for Pixhawk / flight controllers | **YES — buy this** |
| `MX1.25` / "Micro JST 1.25" / Molex PicoBlade | 1.25 mm | Smooth flat top, **no locking latch**, only tiny side friction bumps/ears | **NO — will NOT fit** |
| `JST SH` (`SH1.0`) | 1.00 mm | Smaller pitch, no latch (Qwiic / STEMMA QT style) | **NO** |
| `JST ZH` (`ZH1.5`) / `JST PH` (`PH2.0`) | 1.50 / 2.00 mm | Larger pitch, no top latch | **NO** |

### Polarity & finger cut lengths

- **Polarity:** Resistive FSRs have **no polarity** — either wire of a 2-pin GH cable can connect to either pin of the FSR400B. (For multimeter probing, `+` on the PCB silkscreen marks `+3V3`: `J1` pin 1, `J2` pin 2, `J3` pin 1, `J4` pin 2; the other pin is `F1_IN..F4_IN`.)
- **Cut lengths** (connector face to sensor joint, including 41.3 mm MCP+PIP joint-flex allowance + 15 mm margin; do the final trim on the hand with each finger fully closed):

| Channel | Finger | Board edge (top view) | Cut length |
|---|---|---|---:|
| `F1` (`J1`) | Thumb | Left, rear | **280 mm** |
| `F2` (`J2`) | Index | Left, front | **210 mm** |
| `F3` (`J3`) | Middle | Right, front | **210 mm** |
| `F4` (`J4`) | Ring | Right, rear | **205 mm** |

---

## 3. How to connect `FSR400B` sensors to the `GH1.25` cables safely

### Why soldering directly to FSRs is risky

An FSR is printed silver-carbon ink on a **0.30 mm thin PET polyester film**. PET softens around **120–150 °C**, and Interlink's integration guide warns that substrate damage occurs above **215 °C**. Standard lead-free solder (`SAC305`) melts at **217 °C** (with irons running at 330–370 °C):

- **Bare PET tails:** Never touch a soldering iron to printed silver traces — the plastic melts instantly and the trace lifts.
- **Crimped metal solder-tab pins** (standard on `FSR400B Short Tail` with two 2.54 mm metal pins crimped onto the tail): Heat conducts straight up the metal pin into the crimp zone. Holding an iron on the pin for more than 1–2 seconds melts the PET right behind the crimp and permanently ruins (opens or shorts) the sensor.

**First step when your sensors arrive:** Look closely at the end of the tail. Most `FSR400B Short Tail` units ship with **two crimped 2.54 mm pitch flat metal pins** (use Method 1 or Method 2 below). If a batch ever ships with **bare plastic traces and no metal pins**, skip straight to Method 3.

---

### Method 1 (Recommended): Zero-heat plug-in using 2.54 mm female Dupont contacts

**Best for beginners, zero risk of melting an FSR, and lets you swap a worn sensor in 30 seconds without touching a soldering iron.**

Because the crimped pins on `FSR400B Short Tail` are spaced on a standard **2.54 mm (0.1")** pitch, a 2-pin 2.54 mm female Dupont socket slides right onto them.

**Two ways to build the adapter lead:**
- **Option 1A (cleanest & exact length — recommended):** Cut a **2-pin female Dupont pigtail** (~2–3 cm long) off a cheap 10 cm female-to-female 2.54 mm jumper ribbon, and join its two wires to your cut **GH1.25 2-pin cable** *on the workbench with the FSR nowhere near the heat* (either solder wire-to-wire + Ø 1.5 mm heat-shrink, or use white 26–24 AWG low-temp solder-seal butt sleeves).
- **Option 1B (zero soldering at all):** Buy pre-made **`GH1.25 2-pin` to `2.54 mm 2-pin Female Dupont`** adapter cables (`30 cm`, 28 AWG — check photos for the GH top locking latch!). Note: pre-made cables come untwisted and at fixed length, so twist the pair (~1 turn/cm) and take up excess slack neatly on the saddle/finger.

**Step-by-step (sensor end):**
1. **Twist the GH cable** (~1 turn per cm) over its length to reject servo PWM noise before making the splice.
2. **Optional low-profile slim mod** (recommended on compact fingertips): A black plastic 2-pin Dupont housing is ~14 × 5.1 × 2.5 mm. If you want an even slimmer joint (~9 × 4 × 1.6 mm), gently lift the tiny plastic retaining tab on the black housing with a needle, slide out the **two bare metal female barrels**, and cover each barrel individually with **Ø 1.5 mm plain heat-shrink** so the two barrels can never short together.
3. **Check spring grip on the flat FSR pin:** Crimped FSR solder tabs are flat stamped metal (~0.25–0.40 mm thick), slightly thinner than a 0.64 mm square Arduino header pin. Test-fit one female contact on one FSR pin; if it feels loose, gently press the female contact's inner spring leaf ~0.2 mm inward with tweezers or a needle tip before sliding it on.
4. **Slide both female contacts onto the two FSR pins** (either wire to either pin — non-polarized). Gently tug and test with a multimeter while wiggling (`> 1 MΩ` untouched, drops smoothly to a few `kΩ` when pressed, zero jumps).
5. **Insulate & lock mechanically:** Wrap the joint cleanly with narrow **Kapton tape** or shrink **Ø 4 mm plain (non-adhesive) heat-shrink** over both contacts — **stop at least 1 mm short of the PET tail edge** so the air vent stays open.
6. **Strain-relieve right behind the joint:** Fix the cable to the dorsal/lateral side of the distal phalanx with a `2.5 mm` zip tie or waxed lacing cord so finger motion never pulls on the pins.

---

### Method 2 (Slimmest & permanent): Quick heat-sinked soldering onto the crimped metal pins

Use this **only** if your sensors have the crimped metal pins and you want the absolute thinnest permanent joint (practice care — remember you have 2 spares):

1. **Use low-temperature solder `Sn42/Bi58` (melts at 138 °C, iron at 220–240 °C)** or **leaded `Sn63/Pb37` (melts at 183 °C, iron at 280–300 °C)**. **Never use lead-free `SAC305` (217 °C)** on FSR tabs.
2. **Pre-cut, twist (~1 turn/cm), strip 2 mm, and pre-tin** the free ends of the GH1.25 cable; slide Ø 1.5 mm (×2) and Ø 4 mm (×1) plain heat-shrink onto the wires first.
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
4. **Leave zero bare metal exposed:** One FSR wire sits directly on the board's unprotected `+3V3` MCU/ADC rail. A bare wire touching ground or a servo body resets the board and drops USB. Cover every contact completely.
5. **Mount flat on a tiny rigid backing disc:** The Amazing Hand fingertip shell is soft TPU. Stick a small rigid **Ø 8 mm flat disc** (thin 0.5–1 mm PET/PLA) onto the palmar pad first, then mount the FSR flat onto the disc with thin non-foam double-sided tape (no grit or trapped air bubbles, which preload the sensor). Check with a multimeter (`> 1 MΩ` untouched, few `kΩ` pressed) **before** plugging into the PCB.

Full finger routing, knuckle flat-U slack loops, and `fsr-hand` channel checks: [`docs/fsr_wiring.md`](docs/fsr_wiring.md).

---

## 4. Wiring & connection supplies

Order these alongside the GH1.25 cables if you don't already have them on your bench:

| Qty | Item | Exact spec | Needed for |
|---:|---|---|---|
| 1 pack (10–20 pcs) | **2.54 mm female Dupont jumper wires** (F-F, 10 cm, 28 AWG) | Standard 0.1" (2.54 mm) female crimp sockets (2-pin housings handy) | **Method 1** solderless-on-sensor adapter leads (or buy pre-made `GH1.25 2P to Dupont 2P Female` 30 cm cables) |
| 1 assortment | **Heat-shrink tubing (plain, NON-adhesive)** | Must include **Ø 1.5 mm** (individual pins/wires) and **Ø 3.5–4.0 mm** (pair over-sleeve) | Insulating both pins/joints without sealing the FSR air vent |
| 1 roll | **Kapton (polyimide) tape** | 5–10 mm narrow width | Securing the sensor joint and insulating tight spots cleanly |
| 1 roll / sheet | **Thin double-sided adhesive tape** | Thin film/laminating tape (e.g., 3M 467MP, ≤ 0.1 mm; **NOT thick foam tape**) | Mounting each FSR flat onto its Ø 8 mm rigid fingertip backing disc |
| 1 spool *(if soldering)* | **Low-temp solder (`Sn42/Bi58`, 138 °C)** OR **leaded solder (`Sn63/Pb37`, 183 °C)** | 0.5–0.8 mm rosin-core wire | Method 2 tab soldering (or clean wire-to-wire splices in Method 1); **avoid lead-free SAC305 on FSR tabs** |
| 2 pcs *(if soldering)* | **Small alligator/crocodile clips** or reverse-action metal tweezers | Smooth/flat metal jaws | Clamped on metal pin between PET and solder joint as a heat sink |
| ~20 cm *(optional)* | **PTFE or silicone tubing** | 2–3 mm ID | Keeps each finger's flat U-shaped knuckle slack loop tidy on the back of the proximal phalanx |
| 1 spool *(optional)* | **Thin waxed lacing cord** | ~0.5–1 mm | Alternative to 2.5 mm zip ties for tying cables cleanly onto soft TPU finger shells |

---

## 5. Printed mount fasteners, inserts & USB cable

Exact mechanical hardware for one Amazing Hand dorsal saddle + hand-eye camera bracket (matching [`fsr_usb_ch32x035/mechanical/README.md`](fsr_usb_ch32x035/mechanical/README.md#fasteners-and-parts) — lengths are critical, see notes):

| Qty | Item | Exact spec | Where | Critical fit note |
|---:|---|---|---|---|
| **4** | **Plastic thread-forming screws** | **2.5 × 22 mm**, pan head (head Ø ≤ 5.0 mm, height ≤ 3.5 mm; PT / WN 1411 "K25×22") — or `M2.5 × 22` pan-head machine screw | Saddle → Amazing Hand top shell (`S1–S4`) | Replaces Pollen's four `2.5 × 8` screws. **`2.5 × 20` also fits** (slightly less thread); **25 mm bottoms out**. Hand-tighten gently into PLA. |
| **3** | **M2 brass heat-set inserts** | Length **≤ 3.2 mm**, outer Ø **3.5–3.6 mm** (e.g., `M2 × 3 × 3.5 mm`) | Saddle PCB seat (`H1–H3`) | Printed hole is Ø 3.2 × 3.2 mm. If using narrower Ø 3.2 mm OD inserts, set `INSERT_M2_HOLE_D = 2.9` in `mechanical/src/params.py`. |
| **3** | **M2 × 4 mm screws** | Pan, cheese, or socket head (head Ø ≤ 4.0 mm) | PCB → saddle | **Exact length `M2 × 4` only** — `M2 × 5` bottoms out in the 3.2 mm blind insert hole! |
| **2** | **M3 brass heat-set inserts** | Length **≤ 4.5 mm**, outer Ø **4.2–4.6 mm** (e.g., `M3 × 4 × 4.5 mm`) | Saddle camera pad (`C1, C2`) | Only needed if mounting a hand-eye camera bracket. |
| **2** | **M3 × 8 mm screws** | Socket head cap screw (ISO 4762) | Camera bracket → saddle | Install `C2` (front) before mounting the camera module. |
| **4** | **M2 × 6 mm self-tapping screws** | Small servo-style self-tapping screws | Camera module → bracket | Fits Ø 1.8 mm printed pilots in bracket standoffs. |
| **~20** | **Mini nylon zip ties** | **2.5 × 100 mm** | Saddle cable grooves (7), thumb arm (2), bracket (1), fingers (~8) | Order a 50- or 100-pack; super glue does not hold on TPU fingers. |
| **2** | **Medium nylon zip ties** | **3.6 × 150 mm**, thickness ≤ 1.3 mm | Rear USB-C + camera cable anchor | Holds both cables behind the board so pulls never load the USB-C socket. |
| **1** | **USB-C data cable** | **Flexible silicone jacket**, straight plug, overmold **≤ 12.5 mm wide × 8.9 mm thick**, ~1.5–2.0 m | CH32X035 board → Linux PC | Must be a **data** cable (not charge-only). Needs ~120 mm wrist-roll service loop + run down the SO-101 arm. |
| **~30 g** | **PETG filament** *(3D print)* | 1.75 mm PETG (preferred over PLA near warm servos & for thumb-arm strength) | Saddle (~22 g) + 25° or 45° camera bracket (~6 g) | **Check your hand version first:** wrist interface depth **17.2 mm = Original** (`fsr_saddle_original.stl`), **22.2 mm = Enhanced** (`fsr_saddle_enhanced.stl`). Print saddle with **supports OFF**. |
| **1** *(optional)* | **32 × 32 mm UVC hand-eye camera** | Bare 32 × 32 mm USB camera module (e.g., SO-ARM101 hand-eye kit) | 25° or 45° printed bracket | **Check two things on arrival:** (1) M2 mounting-hole square — default bracket is **27 mm** (set `CAM_HOLE_SQ = 28` if yours is 28 mm); (2) USB cable length — add a **USB-A extension cable** if the included lead is too short to reach down the SO-101 arm to the PC. |

---

## 6. Bench-test, calibration & tuning kit (optional, strongly recommended)

| Qty | Item | Exact spec | Why it helps |
|---:|---|---|---|
| 1 kit | **1/4 W 1% metal-film resistor assortment** | Must include **`1 kΩ`**, **`15 kΩ`**, **`22 kΩ`**, **`100 kΩ`** | Solder 4 fixed resistors onto 4 spare `GH1.25` cables to build Rev-1 bench validation plugs: verifies ADC accuracy (`22 kΩ → ~32 760` raw), cable-length noise immunity, and inter-channel crosstalk before touching any FSR. |
| 1 | **Digital kitchen scale + small weights** | 0.1 g or 1 g resolution; test loads **20 g, 50 g, 100 g, 200 g, 500 g** (coins or small weights) | Required for per-finger force calibration (`fsr-hand calibrate`) because every FSR400B clone + TPU shell preload differs. |
| 1 | **Digital multimeter** | Basic continuity + resistance (to 20 MΩ) + DC voltage | Checks each FSR before/after mounting (untouched / 50 g / 500 g / hard press), catches shorts before plugging into the board, and confirms `TP5 (3V3)` vs `TP6 (GND)` = `3.23–3.37 V`. |
| 1 book *(wait until after calibration)* | **0603 1% SMD resistor assortment** | Values `10 kΩ, 15 kΩ, 18 kΩ, 33 kΩ, 47 kΩ` | `R7–R10` (`22 kΩ`) are intentionally 0603 for easy hand-swapping *only if* real mounted `FSR400B` clones sit too high or too low on the ADC curve (`fsr_hand.calib.best_pulldown()`). Do not swap before measuring your real sensors. |
