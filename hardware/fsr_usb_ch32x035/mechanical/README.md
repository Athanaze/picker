# Mechanical: FSR-board saddle and hand-eye camera brackets

Printed parts that hold the CH32X035 FSR board on the back of the Pollen **Amazing Hand** (right hand) on the **SO-101** arm, and keep a hand-eye camera over the knuckles:

- **The saddle** sits on the hand's top shell. Four pegs locate it in the shell's four screw wells, and the four original top-shell screws, replaced by 22 mm ones, clamp it down into the hand's rigid frame. The board screws onto its flat top with 3 × M2 into heat-set inserts. Cable grooves, zip-tie anchors and a thumb-cable channel are part of it.
- **A camera bracket** bolts onto the saddle's front pad with 2 × M3 and carries a 32 × 32 mm UVC module over the knuckles, looking along the fingers. There are two, for the same pad: **25°** (looks far ahead; the fingertips reach the bottom edge of the image at about 30 % closure) and **45°** (fingertips near the image centre at 30 % closure, the backs of the fingers still in view when the hand is half closed). See [Camera](#camera).

No glue, no tape, and no new holes in Pollen's parts. Everything is generated from [`src/params.py`](src/params.py), and every fit claim below was computed against Pollen's and the SO-101's CAD; see the [fit report](checks/fit_report.md). **Nothing has been printed and tried on a real hand yet.**

![Saddle, FSR board, cables and camera on the Amazing Hand](../../docs/media/mechanical/mount_hero.png)

*Render of the assembly with the 25° camera bracket. Hand and fingers from Pollen's Amazing Hand CAD ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), SO-101 wrist from the SO-ARM100 URDF (Apache-2.0); the camera is a generic 32 × 32 mm stand-in. More views: [close-up](../../docs/media/mechanical/mount_closeup.png), [front](../../docs/media/mechanical/mount_front.png), [exploded](../../docs/media/mechanical/mount_exploded.png), [turntable MP4](../../docs/media/mechanical/mount_turntable.mp4) / [GIF](../../docs/media/mechanical/mount_turntable.gif).*

## Files

| File | What it is |
|---|---|
| [`fsr_saddle_original.stl`](fsr_saddle_original.stl) / [`.step`](fsr_saddle_original.step) | Saddle for the **original** Amazing Hand (main branch), in print orientation |
| [`fsr_saddle_enhanced.stl`](fsr_saddle_enhanced.stl) / [`.step`](fsr_saddle_enhanced.step) | Saddle for the **Amazing Hand Enhanced** (branch `Amazing-Hand-Enhanced`), in print orientation |
| [`camera_bracket_32mm_25deg.stl`](camera_bracket_32mm_25deg.stl) / [`.step`](camera_bracket_32mm_25deg.step) | Camera bracket, lens pitched 25° (the mounting spec's pose), both hand versions, in print orientation |
| [`camera_bracket_32mm_45deg.stl`](camera_bracket_32mm_45deg.stl) / [`.step`](camera_bracket_32mm_45deg.step) | Camera bracket, lens pitched 45° and 6 mm further forward and lower, both hand versions, in print orientation |
| [`assembly/`](assembly/) | Saddle + 25° bracket + populated board + camera stand-in + fasteners, in the hand frame, one STEP per hand version (for checking in your own CAD) |
| [`checks/fit_report.md`](checks/fit_report.md) | All fit and printability numbers; raw data in [`checks/check_results.json`](checks/check_results.json) |
| [`src/`](src/) | The parametric source and the checks (see [Regenerating](#regenerating)) |
| [`MOUNTING_SPEC.md`](MOUNTING_SPEC.md), [`mounting_sketch.svg`](mounting_sketch.svg) | The mounting spec this design implements, and its dimensioned sketch |

**Which hand do you have?** Measure the wrist interface (the part the SO-ARM interface plate screws onto) along the arm axis: **17.2 mm deep = original**, **22.2 mm = Enhanced**. The two saddles differ in the front two pegs (up to 0.8 mm) and in the shape of the underside.

## How it mounts

![Exploded view](../../docs/media/mechanical/mount_exploded.png)

*Exploded view: hand, saddle with its heat-set inserts and 4 shell screws, board with 3 M2 screws, camera bracket with 2 M3 screws, camera module with 4 M2 screws. Render of Pollen's Amazing Hand CAD (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/).*

**Saddle on the hand.** The saddle covers the back of the hand from the wrist to the knuckles.
- Its underside follows the top shell 0.4 mm away.
- It is located only by **four pegs** (Ø 4.8) that drop into the shell's four Ø 5.0 screw wells and stand on the well floors (Z 18.5).
- **Four 2.5 × 22 mm screws** replace Pollen's 2.5 × 8 screws. They pass through the pegs and the shell into the same Ø 2.0 pilot holes in the rigid wrist interface (rear two) and hand plate (front two): 5.5 mm of thread, and the tip stops 1.7 mm above the end of the pilot's cylindrical part.
- **How the clamp holds the saddle.** Each screw head sits on a counterbore floor at Z 31.2. The head presses the peg onto the well floor, so the shell is squeezed between peg and frame, as Pollen's own screw heads squeezed it. The counterbore (Ø 6.2) is wider than the peg, so the rest of the saddle is joined to each peg by the ring of material between the counterbore floor and the saddle's underside. That ring is **at least 1.7 mm** thick all round every peg (checked by ray casts; the criterion is 1.5 mm). The first design had its floor at Z 29.0, where this ring was under 0.3 mm at the front pegs.
- Only the thumb arm's foot comes near the soft palm shell (0.4 mm gap, see [Printing](#printing)). Nothing else touches the TPU parts.

**Board on the saddle.**
- The board lies on the saddle's flat top (Z 35.0), held by **3 × M2 × 4** screws in brass heat-set inserts at its holes H1–H3. In the CAD, the M2 holes read back from the board's STEP file sit exactly on the insert axes (0.00 mm offset).
- Under the USB-C receptacle the seat has two 0.8 mm deep reliefs. The receptacle's shell legs are through-hole parts soldered by pin-in-paste, so their tips and solder fillets stand proud of the board's bottom face; the reliefs keep the board flat on the seat.
- The four GH plugs go in from the sides, 2 mm above the saddle top.
- The USB-C plug sits in a lowered channel behind the board (floor Z 32.5). Behind the channel, the anchor zone is lowered as well (Z 33.8, open at the rear edge), so a plug overmold up to **12.5 mm wide and 8.9 mm thick fits, of any length**. The check uses a 12.5 × 8 × 30 mm overmold centred on the receptacle: it clears the saddle by 0.45 mm.
- BOOT, the status LED and all four latches stay reachable from above with either camera bracket fitted.
- The hardware README suggests an optional lip over the board's left edge. It is not used: a lip above the seat cannot be printed seat-down without supports, and the three screws hold the board on their own (hardware README, "Fastening").

**Cables and strain relief.**
- Every FSR cable lies in a groove 1.8 mm deep, flush with the top.
- Each cable is tied at a zip-tie anchor 10–25 mm from its plug: two slots joined by a tunnel under the groove. Pulling a cable or moving a finger therefore never loads a GH latch or the USB receptacle.
- F2 (index) runs along the left edge, F3 (middle) and F4 (ring) along the right edge.
- F1 (thumb) goes over the left-rear edge and down a **U-channel arm** on the radial side of the hand to Z −25. The arm keeps the thumb cable away from the thumb's sweep (8.8 mm minimum clearance over flexion and ±30° abduction). It ties at two points.
- The USB cable is tied at the rear anchor, then forms a service loop across the wrist-roll joint.
- **The camera cable is held on the saddle all the way.** It is tied to the bracket's right leg just above the base, comes down onto the saddle to the right of the bracket, crosses over the F3 cable (lying flush in its groove) in front of the F3 tie, and runs in its own 4.4 mm groove to the F4 exit. From there to the F4 anchor it lies on top of the F4 cable, and **one zip tie holds both**. Then it runs in its own groove to the camera anchor and on to the USB anchor, where it is tied together with the USB cable. It stays at least 2.5 mm away from the space over every GH plug and latch and from BOOT.

**What stays free.** The palm, the thumb's whole sweep, and the radial and ulnar sides below the arm are left untouched for a later palm or thumb-side camera. Nothing of ours enters the camera's field of view (keep-out K2). The SO-101 wrist rolls through 360° without the mount coming closer than 14.9 mm to the wrist link. Over the URDF's whole wrist-flex range and every roll angle, the mount adds no contact with the forearm that the bare hand does not already have.

### Camera

![What the hand-eye camera sees with each bracket, fingers open, 30 % and 50 % closed](../../docs/media/mechanical/camera_view.png)

*Simulated views from the camera (86° horizontal field of view, 4:3), top row 25° bracket, bottom row 45° bracket; fingers open, 30 % and 50 % closed (the finger cables are drawn in the open pose only). Render of Pollen's Amazing Hand CAD (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/); the camera is a generic 32 × 32 mm module.*

Both brackets stand on the saddle's front pad, in front of the board, and bolt to the same two M3 inserts. Print the one that suits the job, or both; swapping takes two screws.

| | 25° bracket | 45° bracket |
|---|---|---|
| Lens centre (hand frame) | (24.5, 2, 50), 61.5 mm above the wrist-roll axis | (24.5, 8, 44): 6 mm forward and 6 mm down |
| Optical axis | 25° below the finger direction | 45° below |
| Fingertips of index, middle and ring seen (backs of the distal phalanges, 86° × 70° image) | open: 3/3 (v −6…0°); 30 % closed: 3/3, at the bottom edge (v −32…−24°); half closed: 0/3 | open: 2/3 (v +20…+22°; the ring fingertip is 2° past the right edge of an 86° image); 30 % closed: 3/3, near the centre (v −14…−4°); half closed: 0/3 |
| Backs of the fingers (middle knuckles) seen at half closure | 1/3 (v −34°; the others are below the image) | 3/3 (v −28…−15°) |
| A berry 12 / 20 cm ahead of the knuckles, at fingertip height | +2° / +11° | +24° / +32° |
| Use | approach: finding and lining up on the berry | grasp: watching the fingers close round it |

- "Seen" means inside the image and not hidden behind another part (ray casts against the hand, [report §6 and §10](checks/fit_report.md)). Angles are below (−) or above (+) the image centre; the image reaches ±35° vertically.
- **No camera above the knuckles sees the fingertips by the time the hand is half closed**: they curl under the backs of their own fingers, at any pitch (both brackets still see them at 30 % closure). The camera then sees the backs of the fingers and the FSRs report the contact. The 45° bracket keeps those finger backs in the image to half closure; at 25° they drop out of the bottom.
- At 45° the berry ahead is in the upper part of the image; at 25° it is near the centre, and the camera sees further ahead.
- A steeper pitch with the 25° lens position would put the bracket's base over the board, which is why the 45° lens sits 6 mm further forward and lower (within the ± 6 mm the mounting spec allows).
- Nothing of the mount is in either camera's field of view. The finger cables are, on the backs of the fingers, as for any camera above the hand. **Lay each knuckle slack loop flat** on the back of the finger (see [Assembly](#assembly), step 8): a loop left standing up rises about 17–19 mm and reaches into the bottom of the image ([report §7](checks/fit_report.md)).
- A different module or lens means reprinting only the bracket: `CAM_HOLE_SQ`, `CAMERAS` (lens position and pitch) and `CAM_LENS_L` in `params.py`.

## Fasteners and parts

For one hand. All are standard parts; the lengths matter (see the notes).

| Qty | Part | Where | Notes |
|---:|---|---|---|
| 4 | **2.5 × 22 mm thread-forming screw for plastics, pan head** (head Ø ≤ 5.0, head height ≤ 3.5; PT / WN 1411 type, "K25 × 22"), or an **M2.5 × 22** pan-head machine screw (a less common length) | saddle → hand (S1–S4) | Replaces Pollen's four 2.5 × 8 top-shell screws. 5.5 mm of thread; the tip stops 1.7 mm above the end of the pilot's cylindrical part. **2.5 × 20 also fits** (3.5 mm of thread, a little less than Pollen's original 4.2 mm); **25 mm would bottom out**. Snug by hand, as these are PLA threads. |
| 3 | **M2 heat-set insert**, length ≤ 3.2 mm, outer Ø 3.5–3.6 mm | saddle seat (H1–H3) | Hole Ø 3.2 × 3.2 deep. For Ø 3.2 inserts set `INSERT_M2_HOLE_D = 2.9`. |
| 3 | **M2 × 4** screw, head Ø ≤ 4.0 mm (pan, cheese or socket) | board → saddle | **M2 × 4 only**: 4 − 1.6 = 2.4 mm in the insert; an M2 × 5 would bottom out in the 3.2 mm hole. |
| 2 | **M3 heat-set insert**, length ≤ 4.5 mm, outer Ø 4.2–4.6 mm | saddle camera pad (C1, C2) | Hole Ø 4.0 × 4.5 deep |
| 2 | **M3 × 8** socket head (ISO 4762) | bracket → saddle (either bracket) | 4 mm into the insert. C2 sits under the module: fit it before the module. |
| 4 | **M2 × 6** self-tapping (the small screws that come with Feetech servos) | camera module → bracket | Ø 1.8 pilots in the standoffs |
| ~16 | **zip tie 2.5 × 100 mm** | 7 saddle anchors (the F4 one holds the camera cable too), 2 arm slots, 1 bracket tie point, finger fixings | Pass down one slot, through the tunnel, up the other slot, round the cable |
| 1 | **zip tie 3.6 × 150 mm, ≤ 1.3 mm thick** | USB anchor (board + camera USB cables together) | |
| 5 | **JST GH 1.25 mm 2-pin pre-crimped cable, single-ended, 28 AWG, 300 mm** (one spare) | FSRs → board | Cut lengths below; see the [board README](../README.md) and the [FSR wiring guide](../../docs/fsr_wiring.md) |
| – | heat-shrink 2.4 mm, spiral wrap (optional) | FSR solder joints; service loop | |
| 1 | 32 × 32 mm UVC camera module, M2 holes on a 27 mm square (optional) | bracket | For a 28 mm square set `CAM_HOLE_SQ = 28` and reprint the bracket |
| 1 | USB-C cable, flexible (silicone) jacket, straight plug | board → PC | Overmold up to 12.5 mm wide and 8.9 mm thick, any length |

**FSR cable cut lengths** (connector face to solder joint, fingers open route + 41.3 mm flex allowance + 15 mm margin; [report §9](checks/fit_report.md)):

| F1 thumb | F2 index | F3 middle | F4 ring |
|---:|---:|---:|---:|
| 280 mm | 210 mm | 210 mm | 205 mm |

Do the final trim on the robot with each finger fully closed. These are longer than the mounting spec's first estimate, because the routes now follow the real grooves and the thumb arm; 300 mm cables still cover all four.

## Printing

![The parts in print orientation](../../docs/media/mechanical/print_layout.png)

*The saddle (original hand) and the 25° and 45° brackets in print orientation.*

| | Saddle (original / Enhanced) | 25° bracket | 45° bracket |
|---|---|---|---|
| Orientation | as in the STL: **seat face down**, pegs and thumb arm pointing up | as in the STL: **plate back face down**, standoffs up | as in the STL: **plate back face down** |
| Material | **PETG** (preferred: tougher, does not creep next to warm servos); PLA works indoors | PETG or PLA | PETG or PLA |
| Settings | 0.4 mm nozzle, **0.2 mm layers**, **3 perimeters**, 5 top / 4 bottom layers, **20 % gyroid** | same | same |
| Supports | **off** | **off** | **on** (automatic), or off if your printer prints 45° overhangs cleanly |
| Filament (PETG), time | 22.22 / 22.07 g, 3h 2m 27s / 3h 0m 58s | 5.99 g, 39m 43s | 6.21 g, 41m 5s |

Times are PrusaSlicer 2.9 estimates with its default machine limits; a faster printer will be quicker.

Notes for a good print:
- **Brackets.** The 25° bracket needs no support: PrusaSlicer adds nothing even with automatic supports on, because its screw holes have pointed (teardrop) roofs and its back face lies on the bed. On the 45° bracket, the top of the base (where the M3 heads sit) faces the bed at exactly 45°. PrusaSlicer's automatic supports put 0.2 g under it; many printers print a 45° overhang without support, but supports on is the safe choice for this part.
- **Saddle ceilings.** With automatic supports switched on, PrusaSlicer would add about 0.9 g of support to the saddle, all within 4 mm of the bed. Each of those spots is a short ceiling anchored on both sides, so it prints as a bridge:
  - the cable-groove floors (2.8 and 4.4 mm wide);
  - the zip-tie tunnels (3 mm);
  - the four Ø 6.2 counterbores. These are built as two-layer "sacrificial bridges", a slot and then a square, and the screw passes straight through afterwards;
  - the 15 mm wide USB-plug channel and the lowered anchor zone behind it, and the two 3.4 mm wide reliefs under the USB-C legs.

  Support inside a 3 mm groove would only be hard to get out, so **turn supports off** for the saddle. PrusaSlicer then warns *"Detected print stability issues: Floating bridge anchors, Long bridging extrusions. Consider enabling supports."* It does not say which features it means; the only bridges in the saddle are the short ceilings listed above, so the warning is expected and can be ignored. If one of them sags on your printer, it is in a groove floor or a tunnel and does not affect the fit. The STL itself has 0 mm² of facets facing down more than 45°, and 83 mm² at exactly 45° (the roofs of the thumb arm's tie slots, its root gusset and the foot's chamfer). The details are in [report: Printability](checks/fit_report.md#printability-prusaslicer-29-command-line).
- **Thumb arm.** Printed seat-down, the arm stands 60 mm tall, so its layers run across its length: it is weakest when bent. It is a U channel with a 2.4 mm web, 4.0 × 1.4 mm flanges and an 11 mm root gusset, and its tip has a foot that stops 0.3 mm short of the palm shell: a push towards the hand (a cane, a bump) closes the gap and is taken by the hand, not by the arm's root. A pull away from the hand still bends it. Use PETG (better layer bonding than PLA), and do not hang anything else on the arm.
- **Peg fit.** The pegs are Ø 4.8 for Ø 5.0 wells. If they do not slide in, sand them or set `PEG_D` 0.1 mm smaller. If they rattle, set it 0.1 mm larger. The saddle should sit without rocking.
- **Heat-set inserts.** Use a soldering iron at about 230 °C (PETG) or 200 °C (PLA). Press each insert straight down until it is flush with the top: the board and the bracket rest on that face.
- **Mass** of the saddle in PETG: 22.2 / 22.1 g, plus about 6 g for a bracket. This is over the mounting spec's 20 g target: the first design was 21 g, and the deeper screw-head seats, the stiffer thumb arm and its foot added about 1 g. Most of it is a 1.2 mm skin with ribs and four screw bosses. The hand itself weighs about 400 g.

## Assembly

1. **Inserts.** Melt the 3 M2 inserts into the seat and the 2 M3 inserts into the camera pad, flush.
2. **Remove the 4 top-shell screws** of the hand (two near the wrist, two near the knuckles). The shell stays in place.
3. **Seat the saddle.** The pegs drop into the four screw wells. Check that it sits flat and does not rock.
4. **Screw it down** with the 4 × 2.5 × 22 screws through the counterbores. Turn until snug, no more.
5. **Solder the FSR cables** (cut to the lengths above) to the sensor tails and heat-shrink the joints, following the [FSR wiring guide](../../docs/fsr_wiring.md).
6. **Fit the board** with 3 × M2 × 4. USB-C faces the arm. The connectors marked F1/F2 go on the thumb side (left, seen from above with the fingers pointing away).
7. **Plug in and route the FSR cables.** Each cable:
   - Plug it until the latch clicks, then press it into its groove.
   - Leave 2–3 mm of slack between the plug and the first tie, so the tie, not the latch, takes any pull.
   - Tie it at each anchor: thread a 2.5 mm zip tie down one slot, through the tunnel under the groove and up the other slot, round the cable. Tighten until snug, not until it crushes the cable, then cut the tail flush.
   - **F2 index**: left groove, two ties, then off the front-left corner onto the index finger.
   - **F3 middle**: right groove, two ties, then off the front onto the middle finger. Keep it low where it passes under the lens.
   - **F4 ring**: short right-rear groove, one tie, then off the right edge onto the ring finger. If you fit the camera later, this tie is redone round both cables (step 10).
   - **F1 thumb**: left-rear groove (one tie), over the edge and down the U-channel arm. Tie at both arm slots; the tie passes behind the arm, in the 2.2 mm gap to the hand. Then go to the thumb's dorsal face, which faces the wrist.
8. **Fix the cables on the fingers** at the proximal and the distal phalanx, with a 2.5 mm tie or 3 turns of waxed lacing cord round the shell. Glue does not hold on TPU.
   - Leave a slack loop of **≥ 22 mm over each knuckle (MCP)** and **≥ 20 mm over each middle joint (PIP)**.
   - **Lay the knuckle loop flat**: between the saddle's front edge and the proximal tie, fold the spare length into a U lying on the back of the proximal phalanx (about 7 mm wide), not a loop standing up. When the finger closes the U straightens. A standing loop rises about 17–19 mm above the knuckles, right under the camera, and shows at the bottom of its image (and can catch on canes). A short PTFE sleeve that the cable slides through, tied to the proximal phalanx, keeps the U in place.
   - Put the solder joint on the dorsal or lateral side of the fingertip, never on the contact face.
9. **USB cable.** Plug it in and lay it in the channel. Tie it at the rear anchor with the 3.6 mm tie (through both slots, under the cable). Leave a **service loop of about 120 mm** across the wrist-roll joint before its first tie on the SO-101 wrist, bundled with the hand's own servo cable.
10. **Camera (optional).**
    - Choose the bracket (25° or 45°, see [Camera](#camera)). Screw it onto the pad with 2 × M3 × 8, **C2 (front) first**, then C1 through the gap between the legs.
    - Then screw the module on from the front with 4 × M2 × 6.
    - Route its cable out of the plate's window, down the back of the right leg, and tie it through the two slots near the bottom of the leg.
    - Lead it off the leg to the right, down onto the saddle, over the F3 cable (in front of the F3 tie) and into the camera groove that runs back towards the right edge.
    - Where the groove ends, lay it on top of the F4 cable. Cut the F4 tie and tie **both** cables at the F4 anchor with one 2.5 mm tie.
    - Then into the rear camera groove, tie it at the camera anchor, and on to the rear anchor, where the 3.6 mm tie holds it together with the board's USB cable.
    - Check that it lies on the saddle everywhere between the bracket and the rear anchor, and that it does not press on a GH plug or latch.
11. **Check.**
    - Close each finger fully, slowly, and watch the cables: no loop may pull tight or catch.
    - Roll the wrist through its range and check the service loop.
    - The status LED must be visible from above and from behind, and BOOT must click.

To take the saddle off later, remove the camera module (4 × M2) and the bracket (2 × M3) first: the front-left shell screw S3 is under the camera.

**Left hand.** Not generated. Pollen's left-hand parts are mirror images, so mirroring the saddle and a bracket in the slicer should work. This has not been checked. Then remap the channels on the host, as in [MOUNTING_SPEC §6](MOUNTING_SPEC.md#6-left-hand).

## Checks (summary)

From [`checks/fit_report.md`](checks/fit_report.md), both hand versions and both camera brackets; distances in mm.

| Check | Result |
|---|---|
| Saddle, brackets, cameras, board, plugs, fixed cables vs. the hand (all parts, fingers open and closed) | no intersection; contact only at the peg bottoms; the thumb-arm foot 0.4 from the palm shell by design; next nearest: saddle ↔ Hand Plate 3.0 mm |
| Pegs in the screw wells | bottoms on the well floors (Z 18.50), 0.10 mm radial play |
| Peg necks (saddle material between underside and counterbore floor, all round each peg) | ≥ 1.7 mm (criterion ≥ 1.5) |
| 2.5 × 22 screws in the Ø 2.0 pilots | 5.5 mm of thread, tip 1.7 mm above the end of the pilot's cylindrical part |
| Board on the seat | M2 holes from the board STEP on the insert axes (0.00 mm), seat flat, 90 % of the outline supported (the rest: insert holes, plug-side grooves, USB-leg reliefs) |
| Plugs | GH plugs 2.0 mm above the saddle; a 12.5 × 8 × 30 mm USB-C overmold 0.45 mm above the anchor zone |
| Finger sweep: flexion 0→86°/80°, 10° extension, ±30° abduction at 0/30/60/100 % flexion | index/middle/ring ≥ 6.9 from the saddle, ≥ 19.7 from everything else; thumb ≥ 8.8 from the thumb arm |
| Tool / finger access from above | all screws, BOOT and the 4 latches free with either bracket, except S3 and C2, which are under the camera by design |
| Camera and USB cables vs. the space over each GH plug/latch and BOOT | no intersection, ≥ 2.5 clear |
| Camera keep-outs K1 / K2 | nothing of ours inside K2 for either bracket (only the FSR cables on the fingers, as expected) |
| Camera view | see [Camera](#camera) |
| SO-101 wrist roll (360°) / flex (−95..95°) | mount ≥ 14.9 from the wrist link; free flex range −95…90° with and without the mount, both brackets |
| Printing (PETG) | saddle 22.2 / 22.1 g, supports off; brackets 6.0 / 6.2 g; all manifold |

## Differences from the mounting spec

| [MOUNTING_SPEC.md](MOUNTING_SPEC.md) | As built | Why |
|---|---|---|
| Screw counterbores Ø 5.0, head seat at Z 29.0, M2.5 × 20 screws | **Ø 6.2** with a stepped "sacrificial bridge" floor, **head seat at Z 31.2, 2.5 × 22 screws** | A Ø 5.0 pan head plus driver play does not fit in Ø 5.0, and the floor prints as a bridge. With the wider counterbore, a seat at Z 29.0 left the saddle hanging on its front pegs by a ring less than one layer thick; at Z 31.2 that ring is ≥ 1.7 mm. |
| M2 × 5 board screws, insert hole + 1 mm relief | **M2 × 4**, no relief; 0.8 mm reliefs under the USB-C legs | A plain blind hole bridges cleanly, and 2.4 mm of thread is plenty for a 4 g board. The USB-C shell legs are through-hole and stand proud of the bottom face. |
| USB channel to Y −92, tie anchor bridge at seat level | Channel to Y −90.5, then an **anchor zone lowered to Z 33.8** up to the rear edge | Overmolds longer than 26 mm would have hit the anchor; now any length fits. |
| Camera inserts C1 (24.5, −24), C2 (24.5, −8) | **C1 (24.5, −23), C2 (24.5, −7)** | The C1 head sits fully on the bracket base, whose rear edge is the print bed's slanted cut. |
| One camera pose: lens (24.5, 2, 50), 25° | **Two brackets**: that one, and lens (24.5, 8, 44) at **45°** | At 25° the fingertips reach the bottom edge of the image at about 30 % closure and the fingers leave it before half closure. |
| Thumb-cable arm: a 10 × 2.5 strip, 0.5 mm off the wall | **U channel**: 2.4 mm strip with 4.0 × 1.4 flanges, 11 mm wide, **2.2 mm off the hand**, with a foot at the tip 0.3 mm off the palm shell | A tie must pass behind the strip. The channel holds the cable and is stiff enough to print 60 mm tall without supports; the foot takes pushes towards the hand. |
| Cable channels at X 0..4.5 and X 44.5..49 | Grooves: F2 at X 4, **F3 at X 42**, F4 at X 47 (rear); a camera-cable groove from the bracket to the F4 exit and from the F4 anchor to the rear | X 44.5..49 runs over S4's counterbore at X 47.5. The camera cable needed its own path on the saddle, clear of the GH plugs, latches, BOOT and C1. |
| FSR cut lengths 250 / 200 / 200 / 195 mm | **280 / 210 / 210 / 205 mm** | Measured along the real grooves and arm. |
| K1 box up to Z 70 | Camera + bracket up to **Z 73.9** | A 12 mm-lens module puts the plate higher. Nothing else is up there. |
| Saddle < 20 g | **22.2 g** (PETG) | It is a 1.2 mm skin with ribs and two lightening windows; the deeper screw seats and the stiffer thumb arm added about 1 g. |

## Regenerating

```bash
cd hardware/fsr_usb_ch32x035/mechanical
PYTHON=~/.cache/picker-mech/bin/python src/make_all.sh      # parts, checks, slicer, report
PYTHON=~/.cache/picker-mech/bin/python ../../docs/media/src/render_mount.sh   # renders, turntable
```

- `src/fetch_cad.sh` fetches the third-party CAD, pinned to exact commits: Pollen's Amazing Hand at `3e82410` (main) and `31bfc54` (branch `Amazing-Hand-Enhanced`), and the SO-ARM100 at `141aea7` (the URDF only). It uses sparse checkouts, about 45 MB, into `~/.cache/picker-cad`. None of it is stored in this repository.
- **Tools.**
  - FreeCAD 1.x (`freecadcmd`) builds the parts and runs the exact probes.
  - The mesh checks need a Python with `numpy scipy trimesh manifold3d rtree`. For example: `python3 -m venv ~/.cache/picker-mech && ~/.cache/picker-mech/bin/pip install numpy scipy trimesh manifold3d rtree`.
  - PrusaSlicer 2.6 or later runs the print check. The renders need Blender, kicad-cli, ffmpeg and ImageMagick.
- **What each script does.**

| Script | Job |
|---|---|
| `params.py` | Every number. Change it here, then rerun `make_all.sh`. |
| `build_mount.py` | Builds both saddles and both brackets, writes the STEP/STL files and the hand-frame meshes. |
| `check_fit.py` | Exact B-rep probes: pegs, pilot depths, PCB holes from the board STEP, section thicknesses. |
| `check_mesh.py` | Peg necks, intersections, clearances, finger sweep (flexion, extension, abduction), access, latch zones, keep-outs, camera view, knuckle loops, SO-101 wrist sweeps; the camera-dependent ones for each bracket. |
| `slice_check.py` | PrusaSlicer `--info`, slicing with and without automatic supports, and an overhang count. |
| `report.py` | Writes `checks/`. |

- **Parameters you may want to change** (in `params.py`):
  - `PEG_D`: peg fit.
  - `INSERT_M2_HOLE_D`, `INSERT_M3_HOLE_D`: your inserts.
  - `CAM_HOLE_SQ`, `CAMERAS` (lens position and pitch of each bracket), `CAM_LENS_L`: your camera.
  - `GROOVE_W`, `GROOVE_D`: your cable.
  - `ARM["z_tip"]`: thumb-arm length.
  - `WINDOWS`, `SKIN`, `RIB`: mass.
- Rebuilds are reproducible. The STEP headers carry a fixed date, and `build_mount.py` writes the same geometry for the same `params.py`.
- `make_all.sh` takes about 25 minutes, most of it the SO-101 wrist sweeps (4 runs: 2 hand versions × 2 brackets).

## Not verified

- **Nothing has been printed or fitted on a real hand.** The fit numbers come from Pollen's CAD at the pinned commits, not from a measured hand. Real prints differ by a few tenths of a millimetre: peg fit, insert holes.
- That 2.5 × 22 thread-forming screws hold well in the Ø 2.0 PLA pilots at Pollen's print settings. Pollen uses the same screw type, 8 mm long. Whether a 22 mm length is easy to buy where you are (a 20 mm one also fits, with less thread).
- **Strength is not computed** (no FEA). The peg necks are checked for thickness only. For the thumb arm, a rough beam estimate (not a check): a 5 N sideways pull at its tip loads the layer bonds just under the root gusset to roughly 9 MPa; a push towards the hand closes the foot's 0.3 mm gap at about 1.5 N and is then carried by the palm shell.
- The camera is a generic stand-in: a 32 × 32 × 1.6 board, a 15 mm M12 holder and a lens 12 mm in front of the board. Real modules differ in lens length, connector position and back-side parts. The bracket leaves 4.5 mm behind the module and an 18 mm window.
- The JST GH plug is modelled as a 4.6 × 3.4 × 5.0 mm envelope outside the mating face, and the USB-C overmold as 12.5 × 8 × 30 mm. Real cables may differ.
- The cable routes are polylines through chosen points; a real cable takes its own curve between ties. The camera cable is checked as a 3.6 mm tube along its route.
- The fingers are swept with ideal joint angles (MCP −10…86°, PIP 0–80°, abduction ±30° about the gimbal's dorsal axis) and Pollen's original finger parts, also for the Enhanced hand (its finger frame differs slightly). How far Pollen's servos really abduct the fingers is not known here.
- The knuckle slack loops are modelled only as a loop standing up (to show why it must lie flat); a flat U loop is not simulated through the finger's motion.
- The camera field-of-view check uses a 100° × 80° pyramid (K2), an 86° × 70° image for "in the image", and an 86° rendering. The real module's field of view decides what it sees.
- The 45° bracket's base is a 45° overhang in its print orientation; whether it prints cleanly without supports depends on the printer.
- The wrist sweeps use the SO-101 URDF's visual meshes, sampled every 1.2 mm. The cables' service loop is not simulated.

## Licence

The parametric source in `src/`, the camera brackets and the reports are the picker project's own work, under the project's MIT licence ([`LICENSE`](../../../LICENSE)).

**The saddle is derived from the Amazing Hand CAD.** Its underside is computed from Pollen Robotics' `R-Top_Shell` STEP, and its pegs and screws follow that part's screw wells. So `fsr_saddle_*.stl/.step` and `assembly/*.step` must keep this attribution:

> Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, licensed CC BY 4.0, https://creativecommons.org/licenses/by/4.0/; changes were made.

- The attribution, with the licence link, is written into each saddle STEP file's `FILE_DESCRIPTION`. The STL header has room for 80 characters only, so it names the source and the licence; this README and [`THIRD_PARTY.md`](../../THIRD_PARTY.md) §6 carry the full notice. Keep it with any copy you share. CC BY 4.0 allows sharing and adapting, including commercially, as long as the credit and the licence link stay.
- `assembly/*.step` also contain the populated board from `../hardware/production/fsr_usb_ch32x035.step`. Its component models are KiCad library models (CC BY-SA 4.0); see [`THIRD_PARTY.md`](../../THIRD_PARTY.md) §1.
- **Pollen's and the SO-ARM100's files are not stored here.**
  - `src/fetch_cad.sh` downloads them from their repositories at pinned commits. The Amazing Hand mechanical design is CC BY 4.0 and its code Apache-2.0. SO-ARM100 is Apache-2.0, © TheRobotStudio.
  - The SO-101 URDF meshes are used only by the checks and as context in the renders.
  - The camera's 27 mm M2 hole square was measured from the SO-ARM100 wrist-camera mount, as in the mounting spec.
- The renders in `docs/media/mechanical/` show Pollen's hand and the SO-101 wrist and carry the same credits, with the licence link, in their captions.
