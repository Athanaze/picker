# FSR wiring guide: from the fingertip to the board

This guide covers the only hand work in the project: connecting the four **FSR400B Short Tail** force sensors to the CH32X035 board. Each sensor gets a short pre-crimped 2-wire cable. One end of the cable is a small latching plug that goes into the board; you join the free wire ends to the sensor's tail once.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/fsr_signal_chain-dark.svg">
  <img src="media/fsr_signal_chain.svg" alt="One FSR channel: FSR on the fingertip, joint at the tail, pre-crimped 2-wire cable, 2-pin latching connector on the board, 22 kOhm and 100 nF to ground, ADC pin.">
</picture>

<p align="center"><img src="media/board/board_connectors.png" width="70%" alt="Render of the board seen low from the rear-right: the USB-C opening and the openings of the two right-hand side-entry JST GH connectors, where the cable plugs go in."></p>
<p align="center"><sub>Render, not a photo: the board's side-entry GH connectors (here F3 and F4 on the right edge) take the plug end of each cable. No cable has been made yet; photos of a finished joint and a routed finger will replace the renders once they exist.</sub></p>

## What you need

| Item | Notes |
|---|---|
| 4 × FSR400B Short Tail (+ spares) | The project bought 6 (CHF ~2 each); 4 are used. |
| 5 × pre-crimped **JST GH 1.25 mm** 2-pin cables, single-ended, 300 mm, 28 AWG, with latch (one spare) | The board's FSR connectors are JST GH 1.25 mm, 2-pin, side entry ([mounting spec §4](../fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md#4-cables)). Search for "GH1.25 2-pin single head pre-crimped cable 300 mm". **Do not buy cables sold as "Micro JST 1.25 mm"**: that is usually Molex PicoBlade, which neither mates with GH nor latches. |
| Heat-shrink tubing | Ø 1.5 mm for single wires, Ø 3–4 mm over the whole joint. Use tubing **without** an adhesive liner at the tail end (see "Keep the vent open"). |
| Solder | **Leaded Sn63/Pb37 (melts at 183 °C) or low-temperature Sn42/Bi58 (138 °C).** Avoid lead-free SAC solder (about 217 °C): it melts above the 215 °C at which Interlink says the sensor's substrate is damaged. |
| Fine soldering tip, tweezers or a small crocodile clip as a heat sink | |
| Multimeter | to check each sensor and joint |
| Thin double-sided tape (e.g. laminating adhesive), a small rigid backing disc (printed or PET) | to mount the sensor flat on the soft fingertip shell |
| 2.5 mm zip ties or thin waxed lacing cord | to anchor the cable on the fingers; super glue does not hold on the TPU shells (and must not touch the sensor) |

Not needed: a crimping tool. The board end of each cable comes crimped and housed.

## 1. Look at your sensor's tail first

The Interlink FSR 400 Short Tail is 15.8 mm long in total: a round head (Ø 7.6 mm, active area Ø 5.6 mm) and a short tail 6.35 mm wide with two printed silver traces ([datasheet](https://www.interlinkelectronics.com/fsr-400-short), model 400 Short Tail). Interlink sells it with four kinds of tail end, and the AliExpress "FSR400B" clones follow the same pattern. We could not find a datasheet for the "B" version, so check your parts:

| What you see at the end of the tail | Interlink equivalent | Go to |
|---|---|---|
| **Two small tinned metal tabs or pins** crimped through the plastic, 2.54 mm apart | "with solder tabs" (P/N 34-00004, tabs TE 1-88997-2) | [Option A](#option-a-the-tail-has-metal-tabs-solder-quickly) |
| **Bare tail**: only the two grey/silver printed traces on clear or white plastic | "no contacts or solder tabs" (P/N 34-47021) | [Option B](#option-b-bare-tail-no-heat) |
| **Two loose female crimp contacts** on the traces, no plastic housing | "with female contacts" (P/N 34-00005) | Push a 2-pin 2.54 mm male header (or two single header pins) into the contacts, solder the cable to the header pins, away from the sensor, and cover each contact with heat-shrink so the two cannot touch. |
| A black 2-pin plastic housing | "with female contacts and housing" (P/N 34-00006) | Plug a 2-pin 2.54 mm male header into it and solder the cable to the header pins, away from the sensor. |

**Never solder directly onto the printed silver traces.** Interlink's integration guide: *"With flexible substrates, the solder joint will not hold and the substrate can easily melt and distort during the soldering."* ([FSR Integration Guide](https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf), §9 Do's and Don'ts)

The FSR has **no polarity**: either wire can go to either tab.

## 2. Prepare the cable

1. Check that the plug fits the board, and plug and unplug it once so you know how the latch releases (press the latch; never pull on the wires).
2. Cut the cable to length, measured from the connector face to the solder joint:

   | Channel | Finger | Board edge (top view) | Cut to |
   |---|---|---|---|
   | F1 | thumb | left, rear | 280 mm |
   | F2 | index | left, front | 210 mm |
   | F3 | middle | right, front | 210 mm |
   | F4 | ring | right, rear | 205 mm |

   These are the lengths along the printed saddle's grooves and thumb arm ([mount README](../fsr_usb_ch32x035/mechanical/README.md#fasteners-and-parts)) plus the slack the joints need plus 15 mm margin. Cut a little long, and do the final trim on the robot with the finger **fully closed**.
3. Strip 2 mm of each wire, twist the strands, and tin them lightly.
4. Twist the two wires around each other, about one turn per centimetre, over the whole length. A twisted pair picks up much less noise from the servo motors, and the sensor nodes are high-impedance (22 kΩ).
5. Slide the heat-shrink on now: one thin piece per wire, and one larger piece over both.
6. Mark the plug end with its finger (F1 thumb, F2 index, F3 middle, F4 ring) using a tape flag or a dot of paint.

## 3. Make the joint at the tail

### Option A: the tail has metal tabs, solder quickly

1. Clamp the tail in a "third hand", head down, tabs up. Clip tweezers or a small crocodile clip onto the tab **between the joint and the plastic**: it soaks up the heat before it reaches the tail.
2. Iron at about 280–300 °C, a small blob of leaded or low-temperature solder on the tip.
3. Lay the tinned wire along the tab and touch both for **one to two seconds**, no longer. Let it cool completely before doing the second tab.
4. Check that the two joints do not touch each other (2.54 mm is close).
5. Shrink the thin tubes over each joint, then the larger tube over both joints and the last few millimetres of the tail. Use a hot-air gun at low heat or the side of the iron, never the tip on the sensor.
6. Do not bend the tabs at the plastic. If the cable has to turn, bend the **wires** after the heat-shrink.

### Option B: bare tail, no heat

Pick one:

| Method | How | Good to know |
|---|---|---|
| **Crimp clincher** (Amphenol FCI "Clincher", 2 position, 2.54 mm, e.g. SparkFun COM-14194) | Slide the tail fully into the clincher and squeeze it shut with flat pliers: its teeth pierce the traces. Then solder the cable to the clincher's pins, which are far from the plastic. | It cannot be reopened. The Short Tail is short, so push it in all the way and check both traces are bitten (measure). Female and male versions exist. |
| **Conductive epoxy** (silver-filled, two-part) | Clamp each wire end flat onto its trace, cover it with a small dot of epoxy, let it cure fully, then add a dab of plain epoxy or heat-shrink for strength. | No heat at all, but the joint has little strength on its own: the strain relief in section 4 is essential. |
| **Small adapter PCB** | A tiny PCB with a ZIF/FFC socket or spring contacts, glued next to the fingertip. | The cleanest result, but one more part to design and order. |

Whatever you do, **do not use cyanoacrylate glue** ("super glue") or flux removers on the sensor: Interlink warns that they degrade the substrate and make it crack.

### Keep the vent open

The FSR has a tiny air vent that runs from the active area down the tail and out at its end. If it is sealed, the sensor responds in a non-repeatable way (Integration Guide §9). So:

- leave the very end of the tail open: no epoxy or glue blob over the edge, and no adhesive-lined heat-shrink sealing it shut;
- plain heat-shrink that ends a millimetre short of the tail edge, or one that is open at that end, is fine.

## 4. Mount the sensor and route the cable

The board sits flat on the **back of the hand**, on a printed saddle; its connectors face sideways: **F1 thumb and F2 index on the left (thumb-side) edge, F3 middle and F4 ring on the right edge** (right hand, top view). The cables run along the **back (dorsal side) of each finger**. The numbers below come from the [mounting spec](../fsr_usb_ch32x035/mechanical/MOUNTING_SPEC.md), which also has the dimensioned [sketch](../fsr_usb_ch32x035/mechanical/mounting_sketch.svg).

<p align="center">
  <img src="media/mechanical/mount_closeup.png" width="48%" alt="Render, close-up: the four GH plugs in the board's side connectors, each cable in a groove of the printed saddle and held by a zip tie a little behind the plug; the thumb cable goes over the rear-left edge and down an arm on the side of the hand; the USB cable in its channel at the rear.">
  <img src="media/mechanical/mount_front.png" width="48%" alt="Render from the front: the cables run from the saddle along the backs of the index, middle and ring fingers to the fingertips, and down the thumb.">
</p>
<p align="center"><sub>Renders, not photos: the cable routes as designed on the printed saddle (<a href="../fsr_usb_ch32x035/mechanical/README.md">mechanical README</a>). Amazing Hand CAD by Pollen Robotics, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Lay each knuckle loop flat, as described below and in the mechanical README.</sub></p>

### On the fingertip

- The FSR head goes on the palm-side pad of the fingertip shell, about 11 mm from the tip.
- Give it a **firm, flat, smooth backing**: the distal shell is soft, so glue a small printed or PET disc under the sensor, then stick the sensor on it with thin double-sided tape that covers the whole sensor. Trapped dirt or an air bubble makes the sensor read "pressed" with nothing touching it.
- Keep force on the active area, not on the glued rim around it, and keep sharp edges away from it.
- A curved or tight shell **preloads** the sensor: it reads something even when nothing touches it. That is expected; the calibration measures it and subtracts it. A looser fit leaves more range.
- The tail must not be **folded or kinked**: Interlink's minimum bend radius is about 2.5 mm, and no more than 90°. Bend it gently, never right next to the head (that also preloads the sensor).
- Put the joint on the **back or the side of the distal phalanx**, never on the palm-side contact face.

### Strain relief: the cable carries the load, never the tail

- **Right behind the joint:** tie the cable down (2.5 mm zip tie, or three turns of waxed lacing cord round the shell), so a pull on the cable stops there and the tabs or traces carry no load.
- **On each phalanx:** tie the cable on the rigid middle part of the proximal phalanx (about 30 mm from the knuckle) and of the distal phalanx (about 70 mm). Never fix it across a joint.
- **At the board:** the saddle has cable channels and hooks along both sides. Lay the cable in them; the connector's latch keeps the plug in, but it is not a strain relief.

### Routing so the finger can bend

A cable on the back of a finger runs about 14 mm above the joint axes, so it gets longer when the finger closes: about **22 mm over the knuckle (MCP, 86°)** and **20 mm over the middle joint (PIP, 80°)**. Spreading the fingers adds almost nothing, because the cable crosses that axis.

- Run F2, F3 and F4 from the connector sideways into the saddle's side channel, forward to the knuckle, then along the **dorsal midline** of the finger.
- Leave a **slack loop of at least 22 mm over the knuckle and at least 20 mm over the middle joint**, between the tie points. **Lay the knuckle loop flat** on the back of the proximal phalanx, as a U about 7 mm wide: a loop left standing up rises well above the knuckles and shows at the bottom of the hand-eye camera's image ([mount README](../fsr_usb_ch32x035/mechanical/README.md#assembly), step 8). A short PTFE or silicone sleeve that the cable can slide in keeps the U in place.
- **F1 (thumb)** goes from the left-rear connector over the thumb-side edge, down the saddle's guide arm, then to the back of the thumb (which faces the wrist), with the same tie points and loops.
- Keep the cables on the dorsal midline: off-centre loops show up in the hand-eye camera's view and can catch on canes. Keep them away from the servo cables where you can.
- Close every finger fully and spread it with the cables in place: nothing may pull tight, and nothing may be pinched on the palm side.

### Plug in

Plug each cable into its connector until the latch clicks: **F1 THUMB, F2 INDEX, F3 MIDDLE, F4 RING**, as printed on the board (`F1`–`F4` on the top, each with an arrow head pointing at its connector; the finger names on the bottom). On a left hand the saddle is mirrored and the thumb and index sit on the right edge; keep the channel-to-finger mapping in the robot's configuration rather than re-wiring.

## 5. Insulation and safety

On each connector, one pin is the board's 3.3 V supply (which is also the ADC reference) and the other is the sensor input. A short between a bare 3.3 V wire and ground (the robot frame, a servo case, the other finger's cable) pulls the whole 3.3 V rail down: the board resets and USB drops until the short is removed. Nothing should burn, but every joint must be covered by heat-shrink.

## 6. Test each channel

**Before plugging in**, with a multimeter on the two contacts at the back of the plug (or on the tabs):

- untouched: more than 1 MΩ (the datasheet says over 10 MΩ; many meters show "OL");
- pressed with a fingertip: a few kΩ;
- wiggle the joint and the cable: the reading must not jump.

**On the board**, with the host package installed ([quick start](../README.md#quick-start)):

```bash
fsr-hand list                         # the board is found
fsr-hand stream --units kohm          # one line per sample: press each fingertip in turn
fsr-hand plot                         # or watch all four at once
```

1. **Mapping:** press each fingertip in turn: thumb → f1, index → f2, middle → f3, ring → f4. Only that channel should move. If the wrong channel moves, two plugs are in the wrong sockets.
2. **Range** (raw counts, 0–65520; `fsr-hand stream` without `--units`): untouched about 0–1 500 (more with a preloaded shell), a light touch of about 50 g roughly 24 000–29 000, a firm 500 g roughly 49 000–55 000. These are typical values from the datasheet curve ([figure](decisions.md#3-the-front-end-22-kω-pull-down-and-100-nf)); your sensors will differ.
3. **Motion test:** with nothing touching the fingertips, move every finger through its whole range (open, close, spread). The readings must stay close to their resting values. If a reading rises when a finger bends, the tail is being bent or the cable pulls on it: re-route or add slack.
4. **Wiggle test:** gently move each cable near the plug and near the joint while streaming. Jumps or dropouts mean a bad joint or a contact that is not fully seated.
5. **Calibrate** each finger as mounted: `fsr-hand calibrate --channel 1 --out cal.json`, then `--channel 2 --update`, and so on ([Calibration](../fsr_usb_rp2040/README.md#calibration)).

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| A channel stays near 0 when pressed | open joint, plug not latched or in the wrong socket, or a broken silver trace (tail kinked) |
| A channel reads 65520 all the time | solder bridge between the two tabs, or a damaged (shorted) sensor |
| High reading with nothing touching | preload: tight or curved shell, tail bent near the head, dirt or an air bubble under the sensor, or the cable pulling on the tail |
| Reading changes when a finger moves, with no touch | cable too short across a joint (slack loop missing), or tied across a joint |
| Noisy reading | wires not twisted, run alongside servo cables, or a poor joint |
| Board disconnects when a cable is touched | bare 3.3 V wire touching ground: insulate the joint |
| Readings drift slowly under a constant press | normal FSR creep (a few % per decade of time); re-zero with the hand open |

## Sources

- Interlink Electronics, FSR 400 Series Data Sheet (PDS-10004-C): https://www.interlinkelectronics.com/fsr-400-short
- Interlink Electronics, FSR Integration Guide (§9 "FSR Usage: The Do's and Don'ts", FAQ on temperatures and folding): https://www.pololu.com/file/0J749/FSR400-Series-Integration-Guide-13.pdf
- SparkFun, Force Sensitive Resistor Hookup Guide (clincher connectors): https://learn.sparkfun.com/tutorials/force-sensitive-resistor-hookup-guide
