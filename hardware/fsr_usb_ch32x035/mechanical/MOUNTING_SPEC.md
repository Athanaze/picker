# Mounting spec: CH32X035 FSR board on the Amazing Hand (rev 1)

Date: 2026-11-30. Scope: where and how the 4-channel FSR board (CH32X035F7P6) mounts on the Pollen Robotics **Amazing Hand** (right hand) on the **SO-101** wrist. It also covers the space kept for a hand-eye camera, the cable routing, and the binding PCB constraints.

Sketch: [`mounting_sketch.svg`](mounting_sketch.svg) / [`mounting_sketch.png`](mounting_sketch.png). It shows a top view, a side view, the PCB drawing and the cable lengths. Scripts: [`scripts/`](scripts/), see §9.

**Finger order (fixed): F1 = thumb, F2 = index, F3 = middle, F4 = ring.** They are on PA0, PA1, PA4 and PA5.

---

## 0. Decisions in one screen

| Item | Decision |
|---|---|
| Board location | **Back of the hand (dorsal)**, lying flat on a printed **dorsal saddle** that sits on the hand's top shell |
| Saddle fixing | **The 4 existing top-shell screws S1–S4**, replaced by **M2.5 × 20** screws (the originals are 2.5 × 8; *as built: 2.5 × 22, see the note below this table*). They go into the original Ø2.0 mm pilot holes in the rigid PLA wrist interface (S1, S2) and hand plate (S3, S4). There are **4 printed pegs Ø4.8 mm**, one in each of the top shell's Ø5.0 mm screw wells. Each peg bottoms out on its well floor at Z = 18.5. No tape, no glue. |
| Board fixing | **3 × M2 × 5 screws** (board holes H1–H3) into M2 brass heat-set inserts in the saddle. The board's flat bottom side rests fully on the saddle's flat seat at Z = 35.0. |
| PCB | **24.0 × 32.0 mm** rectangle (26 × 34 at most), 1.6 mm thick. All parts on the top side, **≤ 5.0 mm tall**. Bottom side: no parts. |
| FSR connectors | **JST GH 1.25 mm, 2-pin, SMD side-entry (right-angle), latching.** One part type for all 4. **F1 thumb + F2 index on the left (radial) edge, F3 middle + F4 ring on the right (ulnar) edge.** Plugs go in from outside the edge. |
| USB-C | Rear edge (towards the arm), centred. The cable runs back along the saddle to a zip-tie anchor at Y = −93, then a service loop crosses the wrist-roll joint. |
| BOOT / LED | Both on the top side. The BOOT button is in the rear half, pressed from above. The LED is at the rear-left corner, visible from above and from behind. |
| Camera | Space and an interface are kept for a **32 × 32 mm UVC module** over the knuckles. It is centred on the wrist-roll plane, with the lens at **(24.5, +2, 50)** in the hand frame, pitched **25° down**. It bolts with 2 × M3 heat-set inserts C1/C2 on the saddle's front pad. Keep-outs K1 and K2 are in §3. |
| FSR cables | Buy pre-crimped GH 2-pin single-ended cables, **300 mm**. Cut them to **F1 250, F2 200, F3 200, F4 195 mm** (connector face to solder joint). Route them dorsally, with slack loops of ≥ 22 mm over each MCP joint and ≥ 20 mm over each PIP joint. |

> **As built.** This spec is the design brief; the printed parts in [`README.md`](README.md) follow it except where the README's table ["Differences from the mounting spec"](README.md#differences-from-the-mounting-spec) says otherwise. The differences that change what you buy or do:
> - **Saddle screws: 4 × 2.5 × 22** (not M2.5 × 20), with the head seat (counterbore floor, Ø 6.2 instead of Ø 5.0) at **Z 31.2** instead of 29.0. At Z 29.0 the saddle body would hang on its front pegs through a ring less than one layer thick, because the counterbore is wider than the peg. 5.5 mm of thread, tip 1.7 mm above the end of the Ø 2.0 pilot's cylindrical part. A 20 mm screw also fits, with 3.5 mm of thread.
> - **Board screws: 3 × M2 × 4** (not M2 × 5), into M2 inserts without the extra 1 mm relief.
> - **Camera inserts C1 (24.5, −23), C2 (24.5, −7)** (1 mm forward), and two camera brackets: the 25° one of §3 and a 45° one (lens at (24.5, 8, 44)) that centres the fingertips at 30 % closure and keeps the backs of the fingers in view to half closure.
> - **FSR cut lengths F1 280, F2 210, F3 210, F4 205 mm** (the real grooves and the thumb arm are longer than the routes below).
> - **USB-C:** any overmold length up to 12.5 × 8.9 mm in section fits (the anchor zone behind the channel is lowered as well); the seat has a 0.8 mm relief under the receptacle's through-hole legs.

---

## 1. Hand frame and measured reference geometry

All numbers are in mm, in the **hand frame**:
- **Origin:** centre of the index finger's MCP gimbal.
- **+X:** across the knuckles, towards the ring finger.
- **+Y:** along the fingers, towards the tips.
- **+Z:** dorsal, out of the back of the hand.

This is the native frame of Pollen's `R-Hand_Plate`, `R-Top_Shell`, `R-Palm_Shell` and `R-Wrist_Interface` STEP files. It was measured with FreeCAD from the CAD files (§8), not from a physical hand.

| Feature | Value |
|---|---|
| SO-101 wrist-roll axis (servo horn axis) | line X = 24.5, Z = −11.5, parallel to Y. The hand's wrist interface and the SO-ARM interface are both centred on it. |
| SO-ARM interface plate (Pollen `SO-ARM_Interface.step`) | **Hand side face at Y = −102.2**, horn side face at Y = −114.2 (12 mm). 6 screws on a Ø42 mm circle into the wrist interface; 4 screws on a 9.9 mm square into the STS3215 horn. The STL of the same name in the repo is only 6 mm thick, so the versions differ: measure yours. |
| Top shell (rigid PLA) | X −19.0..82.6, Y −97.5..+7.9, Z 1.7..30.2. The dorsal crown is gentle: Z 26.8–30.1 over X 5..50 and Y −95..−20. The highest point is Z = 30.1 at X ≈ 25, Y −60..−85. |
| Top-shell screws (Pollen: "4 × thermoplastic screw 2.5 × 8") | **S1 (4.00, −91.00), S2 (46.00, −91.00)**, into R-Wrist_Interface. **S3 (16.13, −11.65), S4 (47.54, −20.08)**, into R-Hand_Plate. Screw axis Z. |
| Top-shell screw wells | Ø5.0 mm counterbore. Floor at **Z = 18.4–18.6**. Rim at Z = 26.9 (S1), 27.6 (S2), 28.1 (S3), 28.45 (S4). Under the floor: 3 mm shell boss with a Ø2.7 hole (Z 15.5..18.5), then the **Ø2.0 pilot hole in the rigid part, Z 15.5 → 7.5 (8 mm deep)**. |
| Index finger | gimbal (0, 0, 0), axis +Y |
| Middle finger | gimbal (32.80, −6.04, 0), axis 6.0° towards +X |
| Ring finger | gimbal (65.00, −17.06, 0), axis 13.5° towards +X |
| Thumb | gimbal (0, −72.5, −39.6), axis (−0.342, 0, −0.940), i.e. pointing out of the palm. Its dorsal side faces −Y (the wrist); it flexes towards +Y (the fingers). |
| Finger joints | MCP axis at the gimbal; PIP 52 mm out. Finger tip 93.4 mm from the gimbal. Dorsal shell surface 14.5 mm above the joint axes; palmar pad 10 mm below. |
| Fingertip FSR pad (centre, open) | index (0, 82, −10); middle (41.4, 75.5, −10); ring (84.1, 62.7, −10); thumb (−28.0, −62.5, −116.7) |
| Fingertip pad (fully closed, MCP 86°, PIP 80°) | index (0, −27.9, −49.4); middle (29.9, −33.8, −49.4); ring (58.5, −44.2, −49.4). In reality the palm stops them earlier. |

**Amazing Hand "Enhanced" variant** (branch `Amazing-Hand-Enhanced`, checked from its STEP files): the frame is the same, and S1/S2 are identical.
- **S3 = (16.32, −11.69), S4 = (48.29, −20.35)**, which is 0.2 / 0.8 mm off. The saddle's front pegs must use these numbers, so the mount takes a hand-version parameter.
- The wrist interface is 5 mm deeper: the hand's wrist face is at Y = −107.2, and the top shell reaches Y = −102.5.
- The board position does not change. **Check which version you built**: the original wrist interface is 17.2 mm deep, the Enhanced one 22.2 mm.

---

## 2. Where the board mounts: the dorsal saddle

### Why the back of the hand

- **Rigid anchors already exist.** Four screws pass through the rigid PLA top shell into the hand's rigid PLA internals. The saddle reuses them and adds no new holes in Pollen's parts.
- **Flat enough.** The crown varies by only about 1.7 mm across the 24 mm board width, and the saddle's underside follows it.
- **Out of the way.** The back of the hand is outside the grasp zone (palm, fingertips, thumb sweep), so it does not touch berries or canes when picking.
- **Short cables.** The FSR runs are 195–250 mm, and the cable to every finger runs dorsally, which is where finger flexion stretches it least.
- **Accessible.** The board faces up: BOOT, the LED and the 4 latches can be reached without taking anything apart.
- **It shares the camera mount**, so one printed part does both jobs.

### Rejected locations

| Location | Why not |
|---|---|
| A collar between the SO-ARM interface and the hand | It lengthens the load path of the 6 wrist screws. It is crowded by the wrist-roll servo and the hand's servo bus cable. The FSR runs would be 60–100 mm longer, and the collar would block a wrist camera. |
| Palm | It is the contact surface. The thumb sweeps over it, and the soft TPU shell has no rigid anchor. |
| Radial side | Inside the thumb's motion envelope. |
| Ulnar side | It takes knocks from canes, and the walls are soft TPU. |
| Inside the hand | No room: 8 servos plus the linkages are in there. |

### Saddle requirements (for the mount track)

- **Footprint:**
  - It stays on the top shell, inside the polygon (−1, −97.5), (51, −97.5), (51, −60), (52.5, −26), (52.5, −14), (45, +2), (0, +2), (−1, −40).
  - Plus the thumb-cable guide arm (below).
  - It must not cover the shell's rear wall or its servo-cable aperture.
- **Underside:** the top-shell surface offset by +0.4 mm, so it does not rock. It is located only by the 4 pegs.
- **Pegs:**
  - Ø4.8 mm (tune to the printer so they slide into the Ø5.0 wells), with a Ø2.7 mm through-hole.
  - Each peg bottoms out on its well floor (Z = 18.5).
  - Peg lengths from the well rim down to the floor: S1 8.4, S2 9.1, S3 9.6, S4 9.95 mm. Add the 0.4 mm underside gap to get the length below the saddle underside.
- **Screws:**
  - 4 × **M2.5 × 20** pan or cheese head, or 2.5 × 20 thermoplastic (PT / WN 1411) screws. They self-tap into the original Ø2.0 pilot holes.
  - Head seat (counterbore floor, Ø5.0 counterbore) at **Z = 29.0**. That gives **6.5 mm of thread engagement**, which must stay below the 8.0 mm pilot depth.
  - Do not use M2.5 × 22 or longer: the screw would bottom out.
  - *As built: head seat at Z 31.2 in a Ø 6.2 counterbore, so that at least 1.7 mm of saddle material joins each peg to the body (at Z 29.0 the front pegs' "neck" was under 0.3 mm). The screw is then 2.5 × 22: 5.5 mm of thread, and a 25 mm one would bottom out. See the README.*
  - Tighten by hand to snug only: these are PLA threads.
- **Board seat:**
  - Flat, at **Z = 35.0**, at least X 10..39 and Y −66..−30.
  - The plate is 4.9–6.6 mm thick there, over a crown at Z ≤ 30.1.
  - 3 × M2 heat-set inserts (OD 3.2, length 3.0) at the board holes, in hand coordinates: **H1 (15.5, −35.0), H2 (33.5, −35.0), H3 (33.5, −61.0)**.
  - Each insert hole continues 1.0 mm deeper (Ø2.2), because an M2 × 5 screw through the 1.6 mm board pokes 0.4 mm past a 3 mm insert.
  - *As built: M2 × 4 screws, no deeper hole; and a 0.8 mm deep relief under the USB-C receptacle's through-hole shell legs (pin-in-paste fillets on the board's bottom face).*
- **USB plug channel:** the saddle top is lowered to **Z ≤ 32.5** over X 17..32 and Y −92..−64, so a plug overmold up to 8 mm thick (centred about Z 38) clears it. *As built: the receptacle's centre is at Z 38.25; behind the channel the anchor zone is lowered to Z 33.8 up to the rear edge, so a long overmold (up to 8.9 mm thick) passes over the tie anchor.*
- **Zip-tie anchor:** a bridge with a slot for a ≤ 3.6 mm zip tie, at X 19.5..29.5, Y −94.5..−91.5.
- **Cable channels:**
  - Open grooves or hooks on the saddle, about 4 mm wide.
  - Left: X 0..4.5, from Y −45 to +2.
  - Right: X 44.5..49, from Y −45 to −2.
  - Ring exit: from (48, −48) towards (60, −22).
- **Camera pad:**
  - X 6.5..42.5, Y −28.0..+2.0, top at Z = 35.0.
  - **2 × M3 heat-set inserts (OD 4.0–4.5, length 4–5 mm): C1 (24.5, −24.0), C2 (24.5, −8.0)**. *As built: C1 (24.5, −23.0), C2 (24.5, −7.0).*
- **Thumb-cable guide arm:**
  - From the saddle's left-rear edge (Y −86..−72) over the radial edge of the shell, then down the radial side wall (X ≈ −21..−23).
  - It ends at **Z = −25, Y = −82**, with a tie slot at its end and another at Z ≈ 0.
  - Section 10 × 2.5 mm, 0.5 mm clear of the wall.
  - It stays above Z = −25, more than 14 mm clear of the thumb's base and sweep.
- **Print:**
  - PETG or PLA, flat seat face down on the bed, so no supports are needed except under the guide-arm tip.
  - 3 walls, 25–40 % infill.
  - Target mass < 20 g. The 400 g hand is already heavy for the SO-101.

Assembly order:
1. Remove the 4 top-shell screws. The shell stays in place.
2. Seat the saddle and drive in the 4 × M2.5 × 20 screws (*as built: 2.5 × 22*). This clamps the saddle and the shell together.
3. Fit the PCB with 3 × M2 × 5 screws (*as built: M2 × 4*).
4. Plug in the FSR cables and the USB cable. Route the cables and tie them.
5. Fit the camera bracket, if used, with 2 × M3 × 8 screws.

---

## 3. Hand-eye camera: position and keep-outs

The Amazing Hand replaces the SO-101 gripper, so **the standard SO-101 wrist-camera interface is gone**. It used the hex-nut recesses in `Wrist_Roll_Follower`, which is removed. The saddle therefore provides the camera interface (C1/C2 above), and a separate printed bracket holds the camera.

- **Camera:** a 32 × 32 mm UVC module, as used by the SO-ARM100 wrist mounts.
  - The SO-ARM100 `SO101_Wrist_Cam_Hex-Nut_Mount` STEP has its **4 × M2 holes on a 27.0 mm square**. Many modules use 28 mm, so measure yours: the bracket is cheap to reprint.
- **Target pose:**
  - Lens centre **C = (24.5, +2, 50)**, ± 6 mm. That is in the wrist-roll plane, over the knuckles, and **61.5 mm dorsal of the roll axis**.
  - Optical axis pitched **25° below +Y**; 15–35° is allowed by reprinting the bracket.
  - *As built: this 25° bracket, plus a 45° bracket with the lens at (24.5, +8, 44) (within the ± 6 mm). At 25° the fingertips reach the bottom edge of the image at about 30 % closure; at 45° they are near its centre then, and the backs of the fingers stay in view to half closure, at the cost of a shorter view ahead. By half closure the fingertips hide under the backs of the fingers for any camera above the knuckles. A steeper pitch with the lens at (24.5, +2, 50) would put the bracket's base over the board.*
  - From there the open fingertips are 10–27° below the axis, and the berry is ahead of them.
  - When the fingers close, the camera sees the backs of the fingers wrapped round the berry. The FSRs report the contact itself.
- **Keep-out K1 (camera + bracket):** box X 4.5..44.5, Y −28.0..+12.0, Z 35.0..70.0. No board, connector, plug, cable or saddle feature other than the pad itself.
- **Keep-out K2 (optical field):** a pyramid from C along the optical axis, with half-angles ±50° horizontal and ±40° vertical, enough for modules up to about 110° DFOV.
  - Nothing of ours may enter it.
  - The finger cables are visible further out on the backs of the fingers. That is unavoidable for a dorsal camera; keep them on the dorsal midline.
  - Where the middle cable crosses under the lens at the knuckle (Y 0..8, Z 15..27), it stays below the lower K2 ray: Y < 2 + (50 − Z)/tan 65°.
- **Camera USB cable:** runs back along the saddle next to the FSR board's USB cable, through the same tie anchor and the same service loop.
- **Simulator parity** (for the simulator maintainers; the simulator is not part of this repository):
  - The simulator's `WristAdapter.ts` puts its wrist camera 51 mm dorsal of the roll axis, about 98 mm out from the hand's wrist face, pitched 23.5°. That is about (24.5, −4, 39.5) in this frame.
  - **A 32 × 32 module cannot sit there**: its lower edge would be about 3.5 mm inside the top shell.
  - The simulator's wrist adapter is 26 mm long, while the real SO-ARM interface is 12 mm (STEP).
  - Update the simulator to the as-built pose once the bracket is printed.
- **Left free on purpose:** the palm side, the wrist ring and the radial side below Z = −25. A palm or thumb-side camera could be added later without touching the board.

---

## 4. Cables

### FSR cables

- **Connector family: JST GH 1.25 mm, 2-pin.** It is chosen over JST SH 1.0 for three reasons:
  - GH has a **positive latch**; SH only has friction retention, which is not enough on a vibrating, moving hand.
  - GH takes 26–28 AWG leads, which are sturdier to solder to the FSR tabs.
  - Pre-crimped GH cables are everywhere (drone and Pixhawk wiring).
- **What to buy:** "GH1.25 2-pin single-head pre-crimped cable, 300 mm, 28 AWG, with latch". Buy 5, one spare.
  - Do **not** buy cables sold as "Micro JST 1.25 mm". That is usually Molex PicoBlade, which neither mates with GH nor latches.
- **Cut lengths**, from connector face to solder joint. Each is the route length (computed in `make_sketch.py`) + 41.3 mm flex allowance + 15 mm margin, rounded up to 5 mm. Do the final trim on the robot with the finger **fully closed**.

| Ch | Finger | Board edge | Route (open) | Cut to |
|---|---|---|---|---|
| F1 | thumb | left, rear | 189 mm | **250 mm** |
| F2 | index | left, front | 141 mm | **200 mm** |
| F3 | middle | right, front | 142 mm | **200 mm** |
| F4 | ring | right, rear | 137 mm | **195 mm** |

> **As built** (printed-part design, [README](README.md#fasteners-and-parts), [fit report §9](checks/fit_report.md)): the real routes along the saddle's grooves and down the thumb arm are longer. Cut **F1 280, F2 210, F3 210, F4 205 mm**; 300 mm cables still cover all four. All other as-built differences are summarised under §0 and listed in the README.

- **Flex allowance:**
  - The dorsal path grows by 14.5 × 1.50 rad = **21.8 mm** at the MCP (86°) and 14 × 1.40 rad = **19.5 mm** at the PIP (80°).
  - Abduction (±20° about the gimbal's dorsal axis) adds about 0 mm, because the cable crosses the abduction axis.
- **Routing:**
  - **F2/F3/F4:** from the connector, sideways (≤ 8 mm of plug and bend), then forward in the saddle's side channels, then down onto the finger's dorsal midline at the knuckle.
    - Fix the cable at the proximal phalanx (y_f ≈ 30) and the distal phalanx (y_f ≈ 70).
    - Use a 2.5 mm zip tie or 3 turns of thin waxed lacing cord round the soft shell. Cyanoacrylate glue does not hold on TPU.
    - Leave a **≥ 22 mm slack loop over the MCP** and a **≥ 20 mm loop over the PIP**, between fixings. A short PTFE or silicone sleeve that the cable slides in is an alternative to a loop.
    - *As built: lay the MCP loop flat on the back of the proximal phalanx (a U lying on the shell), not standing up: a loop left standing rises about 18 mm and reaches into the bottom of the camera image ([fit report §7](checks/fit_report.md)).*
  - **F1 (thumb):** from the left-rear connector over the radial edge, down the guide arm to its end (Z = −25), then to the thumb's dorsal face, which faces the wrist (Y ≈ −87).
    - Fix it at the thumb's proximal and distal phalanges, with the same loops.
- **Solder joint and FSR:**
  - The FSR head goes on the palmar pad of the distal shell, at finger-frame y ≈ 82 mm (about 11 mm from the tip).
  - Route the short tail so the solder joint sits on the **dorsal or lateral** side of the distal phalanx, **never on the palmar contact face**. Bend the tail gently and never crease it next to the head.
  - Use heat-shrink over the joint and tie it down right behind the joint, so the solder tabs carry no cable load.
  - The FSR needs a firm, flat backing on the soft distal shell (a small printed or PET disc). That belongs to the fingertip holder, not to this board.

### USB cable

- **Cable:** a flexible (silicone-jacket) USB-C to USB-A cable.
- **Plug envelope behind the board:** X 18..31, Y −90..−64, Z 33..42. A straight overmold up to 26 mm long, 12.5 mm wide and 8 mm thick fits; a 90° plug also fits.
- **Route:** tie the cable at the saddle anchor (Y = −93). It leaves over the rear edge of the shell towards the arm, then forms a **service loop across the wrist-roll joint** before its first tie on the SO-101 wrist link.
- **Loop size:**
  - The anchor is r ≈ 45.5 mm from the roll axis.
  - Loop ≥ 2·r·sin(φmax/2) + 20 mm: about **84 mm for ±90° of roll, about 110 mm for ±150°**. Use 120 mm.
  - Bundle it with the hand's own servo bus cable (which needs the same loop) and the camera's USB cable, using spiral wrap.

---

## 5. PCB constraints (binding for the PCB designer)

The board-local frame is the **KiCad top view**:
- Origin at the **rear-left corner**; x to the right, y up.
- **Top edge = FRONT** (towards the fingers). **Bottom edge = REAR** (towards the arm, USB).
- **Left edge = radial** (thumb side of the right hand). **Right edge = ulnar.**
- The origin sits at hand (12.5, −64.0, 35.0). The board is centred on the wrist-roll plane X = 24.5.

| # | Constraint |
|---|---|
| P1 | Outline: **24.0 × 32.0 mm** rectangle, corner radius 0.5–1.0 mm. If the layout really needs more: **at most 26.0 × 34.0**, with the same edge assignment. Tell the mount track the final numbers, because the saddle insert positions follow the board holes. |
| P2 | 1.6 mm FR-4, 2 layers (same as the RP2040 board). |
| P3 | **Bottom side: no components.** It must be flat: only SWD/UART test pads, silkscreen and tented vias. The whole bottom face rests on the printed seat. |
| P4 | **Top side: component height ≤ 5.0 mm.** The GH connectors are about 4.25 mm; everything else should be ≤ 3.5 mm. No part may overhang the side or front edges, except the connector mating faces (P5) and the USB-C face (P6), each by ≤ 0.5 mm. |
| P5 | **FSR connectors J1–J4: JST GH 1.25 mm 2-pin, SMD, side entry (right-angle), latching**, all the same part.<br>Mating face flush with the board edge (0 to +0.5 mm overhang); the plug enters from outside, parallel to the board; latch on top.<br>Envelope including pads: ≤ 7.2 mm along the edge × ≤ 6.0 mm deep × ≤ 4.4 mm tall.<br>**Centres:** **F1 thumb: left edge, y = 10.5. F2 index: left edge, y = 21.5. F3 middle: right edge, y = 21.5. F4 ring: right edge, y = 10.5** (± 1.0 mm). Keep ≥ 3.5 mm between bodies on the same edge.<br>Silkscreen: `F1 THUMB`, `F2 INDEX`, `F3 MIDDLE`, `F4 RING`.<br>The FSR is non-polar, so either pin can be 3V3 (VDD) or IN; label the pins anyway. |
| P6 | **USB-C:** rear edge, centred at x = 12.0 (± 1.5), receptacle face flush with the edge (≤ 0.3–0.5 mm overhang, as on the RP2040 board). Top-mount or mid-mount. Nothing on the board behind the receptacle. |
| P7 | **Mounting holes: 3 × Ø2.2 mm NPTH (M2)**, with no copper within r = 2.8 mm on either layer (same rule as the RP2040 board). **H1 (3.0, 29.0), H2 (21.0, 29.0), H3 (21.0, 3.0)** (± 0.0: the saddle inserts are placed from these). Screw heads ≤ Ø4.0 mm. |
| P8 | **Tooling holes:** 3 × 1.152 mm NPTH for JLC Economic, with a copper keep-out of r = 1.0. Suggested: TH1 (12.0, 30.4), TH2 (1.6, 16.0), TH3 (22.4, 16.0), i.e. between the connectors on each side and at the front centre. Anywhere else is fine if no connector body covers them; the mount does not use them. |
| P9 | **BOOT button:** top-actuated tact switch on the top side (e.g. the 5.1 × 5.1 × 1.5 mm TS-1187A already used on the RP2040 board). Centre in the rear half, suggested **(12.0, 13.0)** ± 3. At least 3 mm from any GH body and from the USB-C body, so a fingertip can press it from above with the board mounted. |
| P10 | **Status LED:** top side, suggested **(4.0, 3.5)** at the rear-left corner. It is seen from above and from behind (the arm side). Keep it out from under the plug overmold. |
| P11 | The board stays entirely behind the camera pad: its front edge is at hand Y = −32, and K1 starts at Y = −28. **Nothing on the board may rise into K1 or K2.** |
| P12 | No conductive part near the mounting screws: the copper keep-out of P7 keeps the M2 screws (and the brass inserts) isolated from GND. |

> **As built (board revision A).** Outline, M2 holes, connector centres and USB-C position are as specified. The differences, explained in the board README's ["Known limitations and risks"](../README.md#known-limitations-and-risks) and ["Mounting interface"](../README.md#mounting-interface-for-the-printed-saddle): **P5** GH mating faces 0.525 mm *inside* the left and right edges (x 0.525 / 23.475); **P8** tooling holes in the corners, TH1 (1.3, 30.7), TH2 (22.7, 30.7), TH3 (22.7, 1.3), as JLC asks; **P9** BOOT button at (12.0, 14.8); **P10** status LED at (2.4, 1.0), power LED at (6.6, 15.4). The sketch ([`mounting_sketch.svg`](mounting_sketch.svg)) still shows the suggested tooling-hole positions.

Connector candidates (JLC parts API, 2026-11-30; all Extended; the PCB designer checks footprint and pinout against the JLC library before choosing):

| Part | Maker | LCSC | Stock | Unit price |
|---|---|---|---|---|
| SM02B-GHS-TB(LF)(SN) (genuine JST) | JST | C189893 | 4 | $0.43 |
| XY-SM02B-GHS-TB | XYECONN | C54582897 | 6,763 | $0.040 |
| HC-GH1.25-2PWT | Hong Cheng | C53151897 | 8,091 | $0.042 |
| LQ-GH1.25-2PWT | Lingqiang | C54618741 | 3,895 | $0.039 |
| SH-GH1.25-2PWB | SHOU HAN | C42372468 | 8,435 | $0.043 |

Top-entry GH parts (e.g. genuine JST BM02B-GHS-TBT, C161690, 58,839 in stock) were **rejected**. A vertical plug plus the cable bend needs about 15 mm of height above the board. It would stick up next to the camera's lower field and catch canes. Side entry keeps plugs and cables flat, ≤ 6 mm above the board.

---

## 6. Left hand

Build the saddle mirror-imaged; the board is unchanged. The thumb and index are then on the board's **right** edge:
- **Right-rear = thumb, right-front = index, left-front = middle, left-rear = ring.**
- The silkscreen labels F1..F4 then no longer name the fingers.
- Remap the channels on the host (e.g. a `fingers=` mapping in the calibration file) rather than making a second board.

---

## 7. Mass budget

| Part | Mass |
|---|---|
| Board | about 4 g |
| Saddle | < 20 g |
| Camera module + bracket | about 15 g |
| Total added | **about 40 g** |

The hand itself is about 400 g. Keep the saddle light, and do not add a cover over the board.

---

## 8. What is verified and what is not

**Verified, by running FreeCAD and Python on the CAD files:**
- Pollen Amazing Hand, `main` @ 3e82410: CC BY 4.0 mechanical design, Apache-2.0 code.
- The SO-ARM100 repo, Apache-2.0.
- What was measured:
  - all screw, well, pilot-hole and peg numbers;
  - the finger mounts (from the 3-screw patterns);
  - the wrist-roll axis (the SO-ARM interface's 6-hole Ø42 circle matches the wrist interface exactly);
  - the top-shell height map;
  - the 27 mm camera hole square;
  - fingertip positions with ideal joint rotations of 86° and 80°;
  - the cable route lengths;
  - Enhanced-variant S1–S4 and the wrist depth.
- JLC stock and prices for the connectors: JLC parts API, 2026-11-30.

**Not verified:**
- No part has been printed or test-fitted on a real hand.
- Which hand version the user built (original or Enhanced; see §1).
- That M2.5 × 20 screws hold well in the 2.0 mm PLA pilots at the original print settings. Pollen uses 2.5 mm thermoplastic screws there, so this is likely.
- The real finger range: the palm stops the closed pose earlier than 86°/80°.
- The FSR400B clone's tail length.
- That the camera bracket can reach the exact lens pose.
- The real wrist-roll range, which sets the USB loop size.
- The camera field of view (module dependent).
- Clone GH footprints match JST's; the PCB designer must check.

---

## 9. Files and how to regenerate

- `scripts/export_hand_meshes.py` (run with FreeCAD's `freecadcmd`). With `STEPDIR=<AmazingHand clone>/cad/step OUTDIR=<dir>` it builds the right hand in the hand frame and writes STL meshes, open and closed, plus `fingertips.json`. Pollen's CAD is not stored here; clone github.com/pollen-robotics/AmazingHand yourself (CC BY 4.0, Pollen Robotics).
- `scripts/make_sketch.py <mesh dir> <out dir>` (run with `python3 -I`; needs numpy and matplotlib) writes `mounting_sketch.svg` and `mounting_sketch.png`, and prints the cable lengths. It holds this spec's numbers as constants: change both together.
- `mounting_sketch.svg` / `.png`: the dimensioned top view, side view (open and closed fingers, camera pose and field of view), PCB drawing and cable table. The hand silhouettes are derived from Pollen's CC BY 4.0 CAD. The full STEP files are in Pollen's repository.
