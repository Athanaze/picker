# Modular Carbon-Fiber Camera Mast Kit (`14 × 12 mm` 3K Tubes)

3D-printable modular connector kit for building a rigid, vibration-free overhead **pole-camera mast** out of standard **`Ø 14.0 mm OD × Ø 12.0 mm ID × 500 mm` 3K roll-wrapped carbon-fiber tubes** (`1.0 mm` wall, 6 tubes = `3.0 m` stock).

Every clamping joint uses a **full-circumference split pinch collar** (never a bare set screw, which crushes thin-walled carbon fiber) printed vertically so continuous XY perimeters carry 100 % of the clamping hoop load. Every part is generated parametrically in FreeCAD from [`src/params.py`](src/params.py) and verified watertight, interference-free, and zero-support printable with `trimesh`/`manifold3d` and PrusaSlicer.

<p align="center">
  <img src="media/mast_assembly_hero.png" width="49%" alt="Assembled 1-tube deck mast (~535 mm) and 2-tube coupled mast (1,012 mm top, camera positioned at 935 mm) with 3K carbon-fiber tubes, printed PETG clamps, webcam stand-ins, and routed USB cables.">
  <img src="media/mast_parts_closeup.png" width="49%" alt="Close-up studio lineup of the printed mast kit: gusseted base, dual-clamp inline coupler, rigid 48.4 deg camera head, labeled OD/ID fit gauge, optional axial spigot, and snap-on cable clip.">
</p>
<p align="center"><sub><b>Blender Cycles renders (not photos):</b> 1-tube deck mast vs. 2-tube coupled floor/high mast (left), and the core printed PETG kit parts (right).</sub></p>

---

## Target Tube Stock & Simulator Mast Height Math

### Carbon-fiber tube specifications

| Parameter | Value | Notes |
|---|---:|---|
| Tube spec | **`14 × 12 × 500 mm`** | 3K roll-wrapped full carbon-fiber tube |
| Outer diameter (OD) | **`14.0 mm`** | Nominal (real 3K tubes vary ~`±0.15 mm`; test first with `cf_mast_fit_gauge.stl`) |
| Inner diameter (ID) | **`12.0 mm`** | `1.0 mm` wall thickness |
| Section length | **`500 mm`** | `0.50 m` per tube |
| Stock on hand | **`6 tubes`** | `3,000 mm` (`3.0 m`) total — plenty for a 1-, 2-, or 3-tube mast plus spares |

### Matching the simulator's pole-camera geometry

In the raspberry-harvest simulator (`QuadrupedBase.ts` & `WheeledBase.ts`), the overhead mast camera sits at:

- **Body local offset:** `MAST_CAM_LOCAL_OFFSET = [-0.132, 0.575, 0.072] m` (rear-left of the SO-101 arm, clear of elbow sweep)
- **Look target:** `MAST_CAM_LOOK_TARGET = [0.200, 0.180, -0.040] m` (framing the arm, Amazing Hand, hero raspberry bush, and rear harvest bin)
- **Downward camera pitch:** **`48.43°`** below horizontal (`atan2(0.395, 0.3504)`), `64°` VFOV (`~80°` HFOV)
- **Target camera heights:**
  - **Above rover / quadruped deck top:** **`535.5 mm`** (`530.0 mm` above the SO-101 arm base plane)
  - **Above ground (`y = 0`):** **`915 mm`** on `LeRover-4WD` (`0.34 m` deck) · **`935 mm`** on `AgriPup-Q12` default (`0.36 m` stand; up to **`1,015 mm`** at max `0.44 m` stand, clearing the `960 mm` upper trellis wire)

### Modular stack math (zero tube cutting required)

Each inline coupler (`cf_mast_coupler.stl`, `84.0 mm` tall) grips **`40.0 mm`** of each tube around a **`4.0 mm`** central axial stop hub, and `cf_mast_base.stl` seats the bottom tube at **`Z = 8.0 mm`** above the mounting surface (`50.0 mm` socket engagement). Because both camera heads use a **pass-through split clamp**, you can slide the camera anywhere along the upper tube without cutting any carbon fiber:

| Configuration | Tubes × 500 mm | Couplers | Tube top height | Free upper-tube clamp zone | Camera lens height range | Spare tubes left | Best use case |
|---|---:|---:|---:|---|---|---:|---|
| **1-tube deck / bench mast** | **1** | 0 | **508 mm** | `58 – 508 mm` | **`510 – 540 mm`** (top-clamped) | **5** | Mounted directly on rover deck or bench alongside the SO-101 arm (**matches simulator `530–535.5 mm` deck height!**) |
| **2-tube coupled mast** *(recommended)* | **2** | 1 | **1,012 mm** | `552 – 1,012 mm` | **`590 – 1,040 mm`** continuously adjustable | **4** | Floor-standing field/bench rig (**hits exact `915 mm` rover & `935–1,015 mm` quadruped ground heights** or high wide-FOV tabletop view!) |
| **3-tube floor-next-to-desk mast** | **3** | 2 | **1,516 mm** | `1,056 – 1,516 mm` | **`1,090 – 1,545 mm`** continuously adjustable | **3** | Standing on the floor beside a standard `750 mm` workbench (**hits `750 + 535 = 1,285 mm`** with zero cutting!) |

> **Coupler exclusion zone:** On a 2-tube mast, the coupler spans `Z = 468 – 552 mm` (`Z = 972 – 1,056 mm` for the second coupler on a 3-tube mast). Leave `≥ 5 mm` between a coupler and any cable clip or camera clamp.

---

## Parts Inventory & Verified Dimensions

All parts are exported in **print orientation (`ZMin = 0`)** as both watertight binary `.stl` and reproducible B-rep `.step`, plus a full 2-tube assembly in [`assembly/cf_mast_assembly_2tube.step`](assembly/cf_mast_assembly_2tube.step). Every number below comes from [`checks/verify_results.json`](checks/verify_results.json) (PrusaSlicer 2.9 conservative PETG profile: `0.4 mm` nozzle, `0.2 mm` layers, `4` perimeters, `25 %` gyroid, **supports OFF**).

| Part (`.stl` / `.step`) | Bounding box (mm) | Key verified features | Overhang `> 45°` | PETG mass & time¹ | Qty (2-tube mast) |
|---|---|---|---:|---:|---:|
| [`cf_mast_fit_gauge.stl`](cf_mast_fit_gauge.stl) / [`.step`](cf_mast_fit_gauge.step) | `116.0 × 24.0 × 11.0` | **Print first!** 4 labeled OD test bores (`+0.05, +0.15, +0.25, +0.35 mm` → `Ø 14.05–14.35 mm`) + 2 hollow ID spigot pegs (`-0.35, -0.20 mm` → `Ø 11.65, 11.80 mm`) | `0.0 mm²` | `10.9 g` · `~15–20 min` fast (`1h 06m` slow) | **1** |
| [`cf_mast_base.stl`](cf_mast_base.stl) / [`.step`](cf_mast_base.step) | `62.0 × 62.0 × 58.0` | `62 × 62 × 6 mm` flanged baseplate (`4× Ø 4.4` holes on `44 × 44 mm` square + `2×` Y-centerline holes for `2020` extrusion!), 3 heavy back gussets, `50 mm` deep `Ø 14.20 mm` socket (`3.7 mm` wall), dual M3 split clamp, `Ø 6 mm` drain/wire hole | `0.0 mm²` | `39.9 g` · `3h 25m` | **1** |
| [`cf_mast_coupler.stl`](cf_mast_coupler.stl) / [`.step`](cf_mast_coupler.step) | `29.8 × 20.6 × 84.0` | Inline dual split-pinch joiner: **`40 mm` engagement per side**, `Ø 14.20 mm` bore (`3.2 mm` wall), `240°` back-arc `4 mm` axial stop (`Ø 12.00 mm` center pass-through), `45°` V-chevron ear-decoupling notch, `4× M3` captive hex traps | `0.0 mm²` | `29.3 g` · `2h 22m` | **1** *(2 for 3-tube)* |
| [`cf_mast_spigot.stl`](cf_mast_spigot.stl) / [`.step`](cf_mast_spigot.step) | `64.0 × 11.7 × 9.8` | **Optional cross-ply internal alignment core:** `Ø 11.65 × 64 mm` (`30 mm` into each tube + `4 mm` hub), hollow `Ø 5 mm` teardrop bore, printed **horizontally** for axial fiber bending stiffness | `0.0 mm²` | `6.1 g` · `26m` | **1** *(optional)* |
| [`cf_mast_camera_head.stl`](cf_mast_camera_head.stl) / [`.step`](cf_mast_camera_head.step) | `75.0 × 38.0 × 40.0` | **Rigid `48.4°` simulator-matched head:** pass-through `Ø 14.20 mm` dual-M3 clamp, `38 × 53 mm` sloped pad (`48.42°` verified), `1/4"-20` (`6.8 × 14 mm`) chevron slot + `29 mm` open underside thumbscrew bay + `27 mm` M2 square (`32 × 32 mm` UVC) + USB zip-tie slot | `14.1 mm²` *(M2 rims)* | `36.8 g` · `2h 57m` | **1** *(or tilt clevis)* |
| [`cf_mast_camera_tilt_clamp.stl`](cf_mast_camera_tilt_clamp.stl) / [`.step`](cf_mast_camera_tilt_clamp.step) | `56.1 × 23.0 × 36.0` | **Adjustable `0°–60°` clevis clamp** *(ideal for upright `0°` PIXY 2K gimbal or tunable framing)*: dual-M3 below-pivot arc lock (`14 mm` lever arm, zero droop!), `48.4°` visual index tick | `88.1 mm²` *(3.5 mm arc ceiling)* | `23.8 g` · `1h 59m` | **1** *(optional alt)* |
| [`cf_mast_camera_tilt_plate.stl`](cf_mast_camera_tilt_plate.stl) / [`.step`](cf_mast_camera_tilt_plate.step) | `55.0 × 38.0 × 31.3` | Matching clevis camera platform (`55 × 38 × 5 mm`, `1/4"-20` slot + `27 mm` M2 square), prints flat upside-down with zero supports; verified `0.0 mm³` collision across `0°–60°` even with a `Ø 20 × 16 mm` thumbscrew knob | `0.0 mm²` | `11.9 g` · `1h 08m` | **1** *(optional alt)* |
| [`cf_mast_cable_clip.stl`](cf_mast_cable_clip.stl) / [`.step`](cf_mast_cable_clip.step) | `26.5 × 19.0 × 12.0` | Snap-on `245°` `Ø 13.90 mm` spring C-clip with flared scratch-free lips, `Ø 5.2 mm` side-entry USB cable gate + `3.0 × 1.8 mm` zip-tie slot | `0.0 mm²` | `2.4 g` · `16m` | **3–4** |

¹ Times are conservative PrusaSlicer 2.9 estimates at `25 mm/s` external perimeter / `1250 mm/s²` acceleration; modern input-shaper printers (MK4 / Bambu / Voron / Klipper) print roughly `2.5–3.5×` faster (e.g., `cf_mast_fit_gauge.stl` prints in `~15–20 min` at normal Klipper/Bambu speeds).

---

## Mechanical Details & Visual Previews

### Inline coupler + cross-ply spigot (zero tube crushing)

<p align="center">
  <img src="media/mast_exploded_coupler.png" width="52%" alt="Exploded view of the inline carbon-fiber coupler showing upper and lower 3K carbon tubes, the split pinch coupler with 45 deg V-chevron notch, 4 M3x16 socket screws, 4 captive M3 hex nuts, and the optional internal alignment spigot.">
</p>

- **Why a split pinch collar instead of set screws:** Thin `1.0 mm`-wall carbon fiber has high axial stiffness but crushes immediately under point-loaded set screws. Wrapping `40 mm` of smooth cylindrical bore around each tube distributes the clamping force across `~1,700 mm²` of tube wall.
- **Independent upper/lower clamping:** A pure `45°` V-chevron notch at `Z = 42 mm` decouples the lower and upper pinch ear pairs (with `0.0 mm²` overhang) so even two carbon tubes with slightly different manufacturing ODs (`±0.15 mm`) clamp tightly and independently.
- **Cross-ply stiffness option:** The outer coupler prints vertically (hoop fibers in XY take 100 % of clamp bolt tension); the optional internal `cf_mast_spigot.stl` prints horizontally (axial fibers along the mast take bending shear right across the `4 mm` joint gap). The coupler works with or without the spigot (without it, the `Ø 12.0 mm` center bore acts as an internal wire pass-through).

### Choosing between the rigid `48.4°` head and the adjustable `0°–60°` tilt clevis

<p align="center">
  <img src="media/mast_camera_heads.png" width="66%" alt="Side-by-side detail of the rigid 48.4 deg camera head (left) and the adjustable 0 to 60 deg dual-M3 locking tilt clevis pitched at 48.4 deg (right), both mounted on 14 mm 3K carbon fiber tubes.">
</p>

- **Rigid `48.4°` head (`cf_mast_camera_head.stl`):** Single-piece, zero-droop mount locked to the simulator's exact `48.43°` pitch. Best for a fixed webcam (**EMEET C960** via `1/4"-20` thumbscrew or a **`32 × 32 mm` UVC module** via the `27 mm` M2 pilot square). The `29 mm` open underside bay clears thumbscrew knobs up to `Ø 24 mm`.
- **Adjustable `0°–60°` tilt clevis (`cf_mast_camera_tilt_clamp.stl` + `cf_mast_camera_tilt_plate.stl`):** Best for a motorized gimbal webcam (**PIXY 2K**, which wants `0°` level or gentle `15°–30°` tilt) or dialing in benchtop framing. Uses **two M3 × 25 bolts** (pivot + below-pivot `14 mm`-radius arc lock) so it never droops under rover vibration, with an engraved `48.4°` alignment tick on both clevis ears.

---

## Fasteners & Hardware (for one 2-tube mast)

All clamping fasteners are standard **M3** (matching the M3 hardware already on hand for the hand mount).

| Qty | Fastener | Where | Notes |
|---:|---|---|---|
| **8** | **M3 × 16 mm** socket-head cap screw (ISO 4762) | `2×` base + `4×` coupler + `2×` camera head | `M3 × 14 mm` sits flush; `M3 × 16 mm` gives ~2 mm engagement margin (add `4×` more per extra coupler) |
| **8** | **M3 hex nut** (DIN 934, `5.5 mm` AF) | Captive hex pockets in all split pinch ears | Self-locking in the recessed hex traps — tighten with one `2.5 mm` hex key |
| **2** *(tilt clevis only)* | **M3 × 25 mm** SHCS + **2× M3 hex nut** (+ optional M3 washers) | Tilt clevis pivot & below-pivot arc-lock slot | `23 mm` ear-to-ear span; nyloc nuts also work great on the arc lock |
| **1** | **`1/4"-20 UNC` camera thumbscrew** (`10–14 mm` threaded shank) | Camera head slot → EMEET C960 / PIXY 2K | Standard tripod screw (`Ø 6.8 mm` slot); or `4× M2 × 6 mm` self-tapping screws for a `32 × 32 mm` UVC module |
| **2–4** | **M4** (or **M3 + washer**) bolts / wood screws | `cf_mast_base.stl` flange (`Ø 4.4 mm` holes) | Use `4×` corners (`44 × 44 mm` square) on a deck/bench, or `2×` centerline holes (`44 mm` pitch) with T-nuts on `2020` extrusion |

---

## Print Settings & Zero-Support Bed Layout

<p align="center">
  <img src="media/mast_print_layout.png" width="62%" alt="All 8 STL parts laid out in exact zero-support print orientation on a 250x210 mm PEI print bed.">
</p>

- **Material:** **PETG strongly recommended** (elastic clamp flex without brittle cracking, better Z-layer bonding, and resists outdoor sun/heat better than PLA; ASA/ABS also works well — adjust fit clearance via `cf_mast_fit_gauge.stl`).
- **Nozzle / layers:** `0.4 mm` nozzle, **`0.20 mm` layer height**.
- **Strength:** **`4` perimeters** (`1.6 mm` outer skin — makes the `3.2 mm` clamp sleeve 100 % solid concentric walls!), `5` top / `4` bottom solid layers, **`25 %` gyroid infill**.
- **Supports:** **OFF** for every part. Every horizontal M3 bore has a `45°` teardrop roof, the coupler's internal stop tapers at `48.2°`, the rigid head's sloped pad underside sits at `41.6°` from vertical (`< 45°`), and the spigot's bottom chord is clipped at `43°`. Only the tiny `3.3 mm` flat tops of the hex nut pockets and the `3.5 mm` curved arc slot in the tilt clamp print as short self-supporting bridges.
- **Orientation:** Print every `.stl` **exactly as exported** (`ZMin = 0` already placed on the bed). Keep `cf_mast_coupler.stl` and `cf_mast_base.stl` upright (with a `5 mm` brim if your bed adhesion is marginal on tall narrow parts).

---

## Step-by-Step Assembly

1. **Print and test `cf_mast_fit_gauge.stl` first (~15–20 min):**
   - Slide your real `14 × 12 mm` carbon tube through the four labeled bores (`+05`, `+15`, `+25`, `+35`).
   - Ideal pre-clamp fit is a **smooth sliding fit with slight slip** (no hammering required; the split clamp closes up to `~0.8 mm` cleanly). Default parts use **`+0.20 mm` (`Ø 14.20 mm`)**.
   - Test the two pegs (`-35` = `11.65 mm`, `-20` = `11.80 mm`) inside your tube's `Ø 12 mm` bore if you plan to use the optional `cf_mast_spigot.stl`.
   - If your tubes or printer run tighter/looser, edit `CLAMP_BORE_CLEARANCE` / `SPIGOT_CLEARANCE` in [`src/params.py`](src/params.py) and re-run `src/make_all.sh`.
2. **Seat captive M3 hex nuts:** Press M3 hex nuts into the recessed hex pockets on `cf_mast_base`, `cf_mast_coupler`, and your chosen camera head. Thread `M3 × 16` screws in loosely (`2–3` turns) without closing the split slot yet.
3. **Mount the base:** Bolt `cf_mast_base` onto your rover deck, `2020` extrusion, or wooden test rig (if mounting on a workbench without drilling holes, bolt it to a scrap plywood plate and C-clamp the plate to the bench).
4. **Assemble the carbon tubes:**
   - Wipe tube ends clean with isopropyl alcohol (removes glossy mold-release wax so the PETG clamps grip with zero slip!).
   - Insert Tube 1 all the way into `cf_mast_base` (`50 mm` deep until it bottoms on the `Z = 8 mm` seat) and tighten the two base M3 screws **alternating evenly** until snug (never crank until the split closes completely — stop once the tube cannot twist by hand!).
   - *(For 2- or 3-tube masts):* Slide `cf_mast_coupler` `40 mm` onto the top of Tube 1 until it seats against the internal stop lip, drop the optional `cf_mast_spigot` halfway into Tube 1 (`30 mm` exposed), slide Tube 2 over the spigot into the upper `40 mm` socket until it seats squarely on the stop lip, and tighten all four coupler M3 screws alternating evenly.
5. **Mount & aim the camera head:**
   - Slide `cf_mast_camera_head` (or the assembled tilt clevis) down onto the top carbon tube to your desired height (`~535 mm` on a 1-tube deck mast; `915–935 mm` on a 2-tube mast to match the simulator's ground height), aim it across the arm/bush workspace, and snug the two rear M3 clamp bolts.
   - Attach your **EMEET C960** / **PIXY 2K** with a `1/4"-20` thumbscrew from underneath (or a `32 × 32 mm` UVC module with `4× M2 × 6` screws).
6. **Route the USB cable:** Snap `3–4 × cf_mast_cable_clip` along the carbon tube and click the webcam's USB cable into the side cable channels (add a small slack loop behind the camera head so cable tension never twists the mount).

---

## Automated Verification Summary

From [`checks/verify_results.json`](checks/verify_results.json):

- **Manifold & watertightness:** `8 / 8` parts pass `trimesh.is_watertight == True`, `is_volume == True`, `body_count == 1`, and `prusa-slicer --info` `manifold = yes` (`0` repaired facets).
- **Measured STL bores vs. nominal:** Coupler lower/upper `14.195 mm`, coupler stop `11.996 mm`, base `14.197 mm`, rigid head `14.195 mm`, tilt clamp `14.195 mm`, fit gauge `14.045 / 14.145 / 14.245 / 14.345 mm` (all within `0.005 mm`).
- **Measured camera head pitch:** **`48.42°`** vs. `48.43°` simulator target (`0.01°` error).
- **3D boolean interference (`manifold3d`):** **`0.0 mm³`** across every tube/socket/spigot/thumbscrew check AND across the full **`0°, 15°, 30°, 48.43°, 60°`** tilt-clevis kinematic sweep with a `Ø 20 × 16 mm` `1/4"-20` thumbscrew knob installed.

---

## Regenerating from Source

```bash
cd hardware/mechanical/camera_mast
./src/make_all.sh
```

Requires FreeCAD 1.x (`freecadcmd`), Python with `numpy trimesh manifold3d`, `prusa-slicer`, and optionally `blender` (set `SKIP_RENDER=1` to skip Blender renders). All tuneable dimensions live in [`src/params.py`](src/params.py).
