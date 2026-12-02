# Printable AprilTag Pack, Corridor End-Stops & Pole-Camera Calibration Guide

Ready-to-print **6-page print-once A4 pure-vector PDF** containing **27 authentic OpenCV 5 AprilTags** (`21× tag36h11` and `6× tag25h9`, zero overlapping IDs) on **Pages 1–5** plus a **true-scale `9×6` (`25.0 mm`) camera calibration checkerboard** on **Page 6/6** — combining all robot/bin/hand/mast-camera tags, **both** workbench corridor end-stops (FRONT & REAR), and camera calibration in **one single PDF**.

Sized and verified directly against the picker robot's pole-camera geometry ([`../mechanical/camera_mast/`](../mechanical/camera_mast/README.md)), live simulator optics ([`../../simulator/`](../../simulator/README.md)), and the [Absima 1:10 workbench-corridor buggy + dual `ESP32-CAM` (`OV2640`) end-stop & calibration rig](../corridor_buggy/README.md).

> **Download & Print Once:** [**`apriltag_sheet_a4.pdf`**](apriltag_sheet_a4.pdf) (`210.0 × 297.0 mm` exact Portrait A4 **6-page** pure-vector PDF, `75 KB`, **27/27** AprilTags round-trip decoded at 300 DPI with OpenCV `ArucoDetector`, `0` false positives, max width error `0.057 mm`, max `2×2` pitch error `0.038 mm` on Page 1 and `0.011 mm` on Pages 3 & 5, plus **Page 6/6 `9×6` checkerboard** verified at 300 DPI: `54/54` corners detected, mean pitch `25.008 × 24.994 mm`, `100.0 mm` ruler `99.991 mm`).
>
> **Already printed the earlier 5-page version?** You do **not** need to reprint! Use your already-printed **Page 3 (FRONT `2×2`)** or **Page 5 (REAR `2×2`)** directly with [`../corridor_buggy/calibrate_esp32cam.py`](../corridor_buggy/calibrate_esp32cam.py) `--calibrate-from-2x2` (zero extra printing), or print only the standalone 1-page [`../corridor_buggy/checkerboard_a4_25mm.pdf`](../corridor_buggy/checkerboard_a4_25mm.pdf).

<p align="center">
  <a href="apriltag_sheet_a4.pdf">
    <img src="apriltag_sheet_a4_preview.png" width="44%" alt="Preview of Page 1/5 of the printable A4 AprilTag pack containing a rigid 2x2 multi-tag mini-board, 60 mm down to 20 mm tag36h11 and tag25h9 markers, a 100 mm verification ruler, and 10 mm aspect check bar.">
  </a>
  <img src="pole_cam_pov_annotated.png" width="52%" alt="Live simulator pole-camera view with green OpenCV 5 AprilTag decode overlays across the chassis deck, harvest bin, and rigid 2x2 mini-board.">
</p>
<p align="center"><sub>Left: Page 1/6 of <a href="apriltag_sheet_a4.pdf"><code>apriltag_sheet_a4.pdf</code></a> (17 robot, bin, hand &amp; mast-camera tags). Right: live pole-camera POV verified with OpenCV 5 <code>ArucoDetector</code> (8 simultaneous decodes at 1280×960).</sub></p>

<p align="center">
  <a href="apriltag_sheet_a4.pdf">
    <img src="apriltag_corridor_pages_preview.png" width="98%" alt="Four-page overview of Pages 2/6 to 5/6 of apriltag_sheet_a4.pdf: FRONT 136 mm single tag36h11 ID 20, FRONT rigid 2x2 56 mm board IDs 21-24 (72 mm pitch), REAR 136 mm single tag36h11 ID 30, and REAR rigid 2x2 56 mm board IDs 31-34 (72 mm pitch).">
  </a>
</p>
<p align="center"><sub>Pages 2/6–5/6 of <a href="apriltag_sheet_a4.pdf"><code>apriltag_sheet_a4.pdf</code></a>: Workbench Corridor <b>FRONT</b> end-stop (navy: Page 2 giant <code>136 mm</code> ID <code>20</code> + Page 3 rigid <code>2×2</code> <code>56 mm</code> IDs <code>21–24</code>) and <b>REAR</b> end-stop (burgundy: Page 4 giant <code>136 mm</code> ID <code>30</code> + Page 5 rigid <code>2×2</code> <code>56 mm</code> IDs <code>31–34</code>). <b>Page 6/6</b> adds the true-scale <code>9×6</code> (<code>25.0 mm</code>) OpenCV camera calibration checkerboard.</sub></p>

---

## 1. Printing Instructions (Print Once, Read Before Cutting)

1. **Print all 6 pages at `100%` / `Actual Size`** on **Portrait A4 (`210 × 297 mm`)** paper. Turn **OFF** *"Fit to page"*, *"Shrink to fit"*, or *"Auto-scale"*. (All 6 pages share uniform Portrait A4 dimensions so no mixed-orientation scaling occurs.)
2. **Use matte uncoated paper** (never glossy photo paper or shiny lamination — specular glare and highlight blooming shrink thin black tag borders by `0.5–1.0 px`).
3. **Verify the scale immediately after printing** using the calibration bar at the top of every page:
   - Measure the **`0–100 mm` horizontal ruler** (`100.0 ± 0.3 mm`, with `50 mm` callout exact).
   - Measure the **`10.0 mm` vertical aspect parity bar** to confirm zero X/Y stretch.
4. **Keep every white quiet zone intact:** Every tag includes a `≥ 1.5`-cell pure white border inside the dashed cut box (`1.50c = 25.5 mm` on the `136 mm` singles; `2.00c = 14.0 mm` outer / `2.29c = 16.0 mm` inner on the `56 mm` corridor boards). Cutting inside the white margin breaks detection.
5. **Tape corridor sheets uncut or mount rigid `2×2` boards & Page 6 checkerboard whole:**
   - **Pages 2–5 (corridor end-stops):** You can tape each uncut A4 page straight onto the FRONT/REAR workbench end-stop wall (keep tape strictly outside the white quiet zone!), or cut along the dashed outer border and spray-mount flat onto rigid foamcore/cardboard.
   - **Never cut apart any `2×2` board** — Page 1 (`83.6 × 91.0 mm`, `38.00 mm` pitch, IDs `10–13`), Page 3 (`156.0 × 187.0 mm`, `72.00 mm` pitch, FRONT IDs `21–24`), and Page 5 (`156.0 × 187.0 mm`, `72.00 mm` pitch, REAR IDs `31–34`). Printer-locked `< 0.05 mm` inter-tag spacing eliminates `±1.5 mm` hand-measurement ruler bias in multi-tag PnP — and also lets you calibrate `ESP32-CAM` intrinsics directly from Page 3 or Page 5 via `--calibrate-from-2x2`!
   - **Page 6/6 (`9×6` calibration checkerboard):** Tape flat onto stiff cardboard/clipboard before running [`../corridor_buggy/calibrate_esp32cam.py`](../corridor_buggy/calibrate_esp32cam.py) `--calibrate` ([step-by-step camera calibration guide](../corridor_buggy/README.md#gotcha-4--2-minute-opencv-checkerboard-calibration)).

---

## 2. Complete 6-Page Inventory (`27 / 27` Tags + `9×6` Checkerboard Verified at 300 DPI)

### Page 1/6 — Picker Robot: Deck, Bin, Hand & Mast-Camera Tags (`17` tags)

| Group | Family | ID(s) | Black Size | Quiet Zone | 300 DPI Measured | Pole Cam `512px` (`0.58 m` / `0.45 m`) | Pole Cam `1280px` (`0.58 m` / `0.45 m`) | Recommended Placement |
|---|---|---:|---:|---:|---:|---|---|---|
| **Rigid `2×2` Board** | `tag36h11` | **10–13** | **28.0 mm** | `8.8 mm` (`2.5c`) | `27.98–28.02 mm` (pitch `37.96×38.01 mm`) | `14.8 / 19.1 px` | **`37.1 / 47.8 px`** | Uncut deck/bin/calibration card (`±19.00 mm` from center `+`) |
| Large | `tag36h11` | **0** | **60.0 mm** | `11.5 mm` (`1.5c`) | `60.02 mm` | **`31.8 / 41.0 px`** | **`79.5 / 102.4 px`** | Trellis post / raised bed / bin side (`512px f/2.8` safe) |
| Large-Med | `tag36h11` | **1** | **50.0 mm** | `9.5 mm` (`1.5c`) | `49.99 mm` | **`26.5 / 34.1 px`** | **`66.2 / 85.4 px`** | Harvest bin inner wall / deck (`512px f/2.8` safe) |
| Medium | `tag36h11` | **2** | **40.0 mm** | `7.7 mm` (`1.5c`) | `40.00 mm` | **`21.2 / 27.3 px`** | **`53.0 / 68.3 px`** | Chassis deck anchor (`512px f/8` & HD) |
| Medium (thick bits) | `tag25h9` | **0** | **40.0 mm** | `8.7 mm` (`1.5c`) | `39.96 mm` | **`21.2 / 27.3 px`** | **`53.0 / 68.3 px`** | Chassis deck / bin (head-to-head comparison vs `36h11 #2`) |
| Compact | `tag36h11` | **3, 4** | **30.0 mm** | `6.0 mm` (`1.6c`) | `29.97 mm` | `15.9 / 20.5 px` | **`39.7 / 51.2 px`** | Compact deck / bin rim pair (HD pole cam) |
| Compact (thick bits) | `tag25h9` | **1, 2** | **30.0 mm** | `6.6 mm` (`1.5c`) | `29.97–30.01 mm` | `15.9 / 20.5 px` | **`39.7 / 51.2 px`** | Bin front rim (`512px f/8` @ `0.45 m` & HD) |
| Small Wrist | `tag36h11` | **5, 6** | **25.0 mm** | `5.0 mm` (`1.6c`) | `25.02 mm` | `13.2 / 17.1 px` | **`33.1 / 42.7 px`** | Amazing Hand dorsal / wrist link pair (HD) |
| Small Wrist (thick) | `tag25h9` | **3, 4** | **25.0 mm** | `5.5 mm` (`1.5c`) | `25.02–25.06 mm` | `13.2 / 17.1 px` | **`33.1 / 42.7 px`** | [Amazing Hand dorsal saddle](../mechanical/hand_saddle/README.md) (HD) |
| Micro Wrist | `tag25h9` | **5** | **20.0 mm** | `4.5 mm` (`1.6c`) | `20.02 mm` | `10.6 / 13.7 px` | **`26.5 / 34.1 px`** | Ultra-compact saddle test (`1080p` / PIXY 2K webcam) |

### Pages 2/6–5/6 — Workbench Corridor FRONT & REAR End-Stops (`10` tags, `tag36h11`)

| Page | Corridor End | Target Type | Family | ID(s) | Black Size | Pitch / Quiet Zone | 300 DPI Measured | Recommended Role |
|---:|---|---|---|---:|---:|---|---:|---|
| **2/6** | **FRONT** | Single Giant | `tag36h11` | **20** | **136.0 mm** | Quiet `25.5 mm` (`1.50c`), cell `17.0 mm` | `135.95 mm` | Far acquisition (`0.3–3.0+ m`), uncut wall sheet or `187×215.5 mm` card |
| **3/6** | **FRONT** | **Rigid `2×2` Board** | `tag36h11` | **21, 22, 23, 24** | **56.0 mm** | Pitch **`72.00 mm`** (`±36.00 mm` from `+`), gap `16.0 mm` (`2.29c`), quiet `14.0 mm` (`2.00c`) | `55.96–56.04 mm` (pitch `71.99×72.01 mm`) | Close-range sub-mm 6-DOF docking PnP (`0.25–2.0 m`) + **zero-reprint camera calibration (`--calibrate-from-2x2`)** |
| **4/6** | **REAR** | Single Giant | `tag36h11` | **30** | **136.0 mm** | Quiet `25.5 mm` (`1.50c`), cell `17.0 mm` | `135.95 mm` | Far acquisition (`0.3–3.0+ m`), exact twin of Page 2 with distinct ID |
| **5/6** | **REAR** | **Rigid `2×2` Board** | `tag36h11` | **31, 32, 33, 34** | **56.0 mm** | Pitch **`72.00 mm`** (`±36.00 mm` from `+`), gap `16.0 mm` (`2.29c`), quiet `14.0 mm` (`2.00c`) | `55.96–56.04 mm` (pitch `71.99×72.01 mm`) | Close-range sub-mm 6-DOF docking PnP (`0.25–2.0 m`) + **zero-reprint camera calibration (`--calibrate-from-2x2`)** |

### Page 6/6 — OpenCV Camera Calibration Checkerboard (`9×6` Inner Corners, `25.0 mm`)

| Page | Pattern | Squares | Square Size | Total Grid | Scale Checks | 300 DPI Measured | Recommended Role |
|---:|---|---|---:|---|---|---|---|
| **6/6** | **`9×6` inner corners** | `10×7` (`7×10` Portrait A4) | **`25.00 mm`** | `175.0 × 250.0 mm` | `0–100 mm` ruler + `10.0 mm` Y-check | `54/54` corners (`25.008 × 24.994 mm` mean pitch; ruler `99.991 mm`) | Full `ESP32-CAM` & webcam intrinsic + lens-distortion calibration (`calibrate_esp32cam.py --calibrate`; standalone 1-page copy in [`../corridor_buggy/checkerboard_a4_25mm.pdf`](../corridor_buggy/checkerboard_a4_25mm.pdf)) |

**Family choice (`tag36h11` vs `tag25h9`):**
- **`tag36h11`** (`8×8` cells incl. border, 587 IDs, Hamming distance 11): Default choice across the robot and **mandatory** for both workbench corridor end-stops (`IDs 20–24` FRONT, `30–34` REAR); near-zero false positives in cluttered shop or foliage scenes.
- **`tag25h9`** (`7×7` cells incl. border, 35 IDs, Hamming distance 9): **14.3% wider bits** at the same physical size — consistently unlocks one size tier smaller on tight robot links (`30 mm` vs `40 mm` at `0.45 m`; `20 mm` on the hand saddle) while maintaining strong false-positive rejection (much safer than `tag16h5`).

---

## 3. Workbench Corridor Viewing Range (`0.3 m → 3.0 m`)

Apparent tag pixel width (and pixels per cell, `px / 8`) for `tag36h11` mounted squarely on the FRONT and REAR workbench end-stops, computed for:
- **AI-Thinker `ESP32-CAM` (`OV2640` standard `66°` DFOV / `54.9°` HFOV lens, 4:3):** `640×480` VGA (`fx = 615.9 px`) and `800×600` SVGA (`fx = 769.9 px`)
- **Standard USB Webcams (`78°` DFOV / `70.4°` HFOV, 16:9, e.g. C920 / C960):** `1280×720` (`fx = 906.8 px`) and `1920×1080` (`fx = 1360.2 px`)

> Reliable OpenCV 5 `tag36h11` decoding starts around **`~22–25 px` (`2.8–3.1 px/cell`)** in real-world lighting (down to `~18 px` under clean contrast / gamma linearization). **Bold** cells are comfortably above `22 px`.

| Target (Pages 2–5) | Distance | `ESP32-CAM` VGA `640×480` (`66°` lens) | `ESP32-CAM` SVGA `800×600` (`66°` lens) | Webcam `720p` (`1280×720`) | Webcam `1080p` (`1920×1080`) | Recommended Operating Zone |
|---|---:|---|---|---|---|---|
| **`136.0 mm` Single** (`ID 20` / `30`) | `0.3 m` | **`279.2 px`** (`34.9c`) | **`349.0 px`** (`43.6c`) | **`411.1 px`** (`51.4c`) | **`616.6 px`** (`77.1c`) | Close stop (fits inside `480 px` VGA height) |
| **`136.0 mm` Single** (`ID 20` / `30`) | `1.0 m` | **`83.8 px`** (`10.5c`) | **`104.7 px`** (`13.1c`) | **`123.3 px`** (`15.4c`) | **`185.0 px`** (`23.1c`) | Mid-corridor cruise |
| **`136.0 mm` Single** (`ID 20` / `30`) | `2.0 m` | **`41.9 px`** (`5.2c`) | **`52.4 px`** (`6.5c`) | **`61.7 px`** (`7.7c`) | **`92.5 px`** (`11.6c`) | Far corridor approach |
| **`136.0 mm` Single** (`ID 20` / `30`) | `3.0 m` | **`27.9 px`** (`3.5c`) | **`34.9 px`** (`4.4c`) | **`41.1 px`** (`5.1c`) | **`61.7 px`** (`7.7c`) | **Full 3 m end-to-end lock (even on VGA!)** |
| **`2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `0.3 m` | **`115.0 px`** (`14.4c`) | **`143.7 px`** (`18.0c`) | **`169.3 px`** (`21.2c`) | **`253.9 px`** (`31.7c`) | **Sub-mm 6-DOF docking** (all 4 tags fit cleanly in VGA!) |
| **`2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `1.0 m` | **`34.5 px`** (`4.3c`) | **`43.1 px`** (`5.4c`) | **`50.8 px`** (`6.3c`) | **`76.2 px`** (`9.5c`) | **High-precision 4-tag PnP lock** |
| **`2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `2.0 m` | `17.2 px` (`2.2c`) | `21.6 px` (`2.7c`) | **`25.4 px`** (`3.2c`) | **`38.1 px`** (`4.8c`) | Handoff band (SVGA/720p/1080p decode; VGA uses `136 mm`) |
| **`2×2 × 56.0 mm` Board** (`21–24` / `31–34`) | `3.0 m` | `11.5 px` (`1.4c`) | `14.4 px` (`1.8c`) | `16.9 px` (`2.1c`) | **`25.4 px`** (`3.2c`) | Use `136 mm` single on VGA/SVGA/720p; `1080p` still locks |

**Why pair BOTH targets on each end-wall?**
- **Far range (`1.5–3.0+ m`):** The **`136.0 mm` single tag (`ID 20` / `ID 30`)** keeps `28–35 px` even at `3.0 m` on an `ESP32-CAM OV2640`, giving immediate corridor heading and wall-distance lock from the opposite end of the workbench.
- **Close range (`0.25–2.0 m`):** As the buggy approaches the end-stop, the uncut **rigid `2×2 × 56.0 mm` board (`72.00 mm` pitch, `±36.00 mm` from `+`)** locks all 4 tags simultaneously — slashing translation RMSE ~20× vs single-tag PnP and eliminating single-tag planar flip ambiguity right where stopping accuracy matters most.
- **OpenCV `GridBoard` / `solvePnP` parameters for Pages 3 & 5:** `markerLength = 0.056 m`, `markerSeparation = 0.016 m` (`pitch = 0.072 m`), row-major IDs `TL, TR, BL, BR` = `[21, 22, 23, 24]` (FRONT) and `[31, 32, 33, 34]` (REAR), centers relative to `+`: `TL (-0.036, +0.036)`, `TR (+0.036, +0.036)`, `BL (-0.036, -0.036)`, `BR (+0.036, -0.036) m`.
- **Full rover & camera setup:** See [`../corridor_buggy/README.md`](../corridor_buggy/README.md) for the complete Absima "Hot Shot" 1:10 corridor architecture, dual `ESP32-CAM` (`OV2640`) MJPEG streaming & 4 critical gotchas, lateral/yaw steering trim, `150–200 ms` dead-man watchdog, safe GPIOs, crawler motor swap, and clamped physical end-chocks.

---

## 4. Pole-Camera Sweet Spot & Real-World Detection Thresholds

Measured through the picker pole-camera rig (`[-0.132, +0.575, +0.072] m` base offset, `~48.4°` downward pitch, `79.6° H × 64.0° V` FOV) and decoded with OpenCV 5 `cv::aruco::ArucoDetector` (`CORNER_REFINE_APRILTAG`):

| Mounting Surface & Distance | Camera Resolution / DoF | `tag36h11` Min Size (Raw / Gamma-Lin) | `tag25h9` Min Size (Raw / Gamma-Lin) | Min Pixels / Tag |
|---|---|---|---|---|
| **Harvest bin / wrist (`0.45 m`)** | `512×384 f/2.8` (sim default) | `60 mm` / `60 mm` | `60 mm` / **`45 mm`** | `41 px` / `31 px` |
| **Harvest bin / wrist (`0.45 m`)** | `512×384 f/8` (deep DoF) | `45 mm` / **`40 mm`** | `35 mm` / **`30 mm`** | `27 px` / `21 px` |
| **Harvest bin / wrist (`0.45 m`)** | `1280×960 f/8` (HD webcam) | `20 mm` / **`15 mm`** | `15 mm` / **`15 mm`** | `26 px` (`3.2–3.7 px/cell`) |
| **Chassis deck (`0.58 m`)** | `512×384 f/2.8` (sim default) | `80 mm` / **`50 mm`** | `50 mm` / **`50 mm`** | `27 px` (`3.3–3.8 px/cell`) |
| **Chassis deck (`0.58 m`)** | `1280×960 f/8` (HD webcam) | `20 mm` / **`20 mm`** | `20 mm` / **`20 mm`** | `27 px` (`3.3–3.8 px/cell`) |
| **Hero bush (`0.78 m`)** | `1280×960 f/8` (HD webcam) | `30 mm` / **`25 mm`** | `30 mm` / **`20 mm`** | `25 px` / `20 px` |
| **Trellis post (`1.10 m`, shaded)** | `1280×960 f/8` (HD webcam) | `35 mm` / **`20 mm`** | `30 mm` / **`25 mm`** | `14–18 px` (`2.0–2.5 px/cell`) |

**Sunlight / Blooming Tip:** Real USB M12 webcams (EMEET C960 / PIXY 2K) and `OV2640` modules have deep physical DoF (closest to the `f/8` rows above). Under harsh glare or direct sunlight, set exposure slightly under (`-0.3 to -0.5 EV`) and run AprilTag detection on **gamma-linearized grayscale** (`I_lin = (I_srgb / 255)^1.8 * 255`) with OpenCV `perspectiveRemovePixelPerCell = 8`, `perspectiveRemoveIgnoredMarginPerCell = 0.25`, and `minMarkerDistanceRate = 0.02` — this gains `20–35%` in reliable decode range.

---

## 5. How Many Tags? Multi-Tag Scaling & Avoiding PnP Pollution

<p align="center">
  <img src="apriltag_analysis_charts.png" width="96%" alt="Four-panel quantitative study showing minimum decodable tag size vs distance, pose RMSE diminishing returns from N=1 to N=16 tags, fixed 90x90 mm deck area subdivision trade-off, and weighted RANSAC-Huber vs unweighted solvePnP pollution resistance.">
</p>

### Sweet Spot: `3–6` Well-Spaced Tags on the Robot
- Going from **`N = 1 → 4`** visible tags slashes 3D translation RMSE by **19.6×** (`10.92 mm → 0.56 mm` at `512×384`; `4.35 mm → 0.23 mm` at `1280×960`) and rotation RMSE by **13.2×** (`2.66° → 0.20°`), eliminating single-tag planar flip ambiguity.
- Beyond **`N = 4–6`**, accuracy plateaus (`N = 4 → 6 → 8`: `0.56 → 0.47 → 0.46 mm`). Placing the uncut **`2×2` mini-board** on the deck plus `1–2` tags on the harvest bin rim keeps sub-millimeter 6-DOF lock even when the SO-101 arm occludes part of the chassis.

### 4 Pollution Traps (and How to Prevent Them Completely)

| Failure Mode | What Goes Wrong (Measured in OpenCV 5 PnP) | Fix (Zero Pollution) |
|---|---|---|
| **1. Unweighted PnP + blurry/grazing tags** | Adding just `1` small/grazing tag (`σ = 1.8 px`) to `2` clean `40 mm` anchors degrades unweighted `solvePnP` by **+48%** (`2.67 → 3.95 mm`). | Gate out tags `< 22 px` (`< 2.8 px/cell`) or incidence `> 60°`, and weight corners by area / `1/σ²` with Huber loss (`2.67 → 1.71 mm`, **−36%**). |
| **2. One bumped / shifted outlier tag** | A single sticker bumped by `18 mm` among `4` clean tags blows up unweighted `solvePnP` **11.5×** (`0.61 → 6.99 mm`, `3.70°`). | Run **`solvePnPRansac` + weighted Huber IRLS** (`0.55 mm`, `0.20°` — complete outlier rejection). |
| **3. Hand-measured loose stickers** | Measuring separate taped tags with a ruler (`±1.5 mm` tolerance) creates an irreducible **bias floor** (`4.18 mm` at `N = 4`, still `2.03 mm` at `N = 16` — **7.5× worse**). | Mount the printed **`2×2` boards uncut** (`< 0.05 mm` printer precision) or jointly self-calibrate inter-tag transforms. |
| **4. Over-subdividing a small patch** | On a `90×90 mm` deck patch, `2×2 × 30 mm` wins (`100%` HD decode, `1.57 mm` RMSE), whereas `3×3 × 20 mm` degrades **2.8×** (`78%` HD decode) and `4×4 × 14 mm` collapses (`6%` HD decode). | Never shrink tags below `25–30 mm` just to pack more in; always preserve the `≥ 1`-cell white quiet zone around every tag. |

**Checklist for your detector pipeline:**
1. Allowlist only your printed families and IDs:
   - **Robot / Bin / Hand (Page 1):** `tag36h11` `{0–6, 10–13}` and/or `tag25h9` `{0–5}`
   - **Corridor FRONT end-stop (Pages 2–3):** `tag36h11` `{20, 21, 22, 23, 24}`
   - **Corridor REAR end-stop (Pages 4–5):** `tag36h11` `{30, 31, 32, 33, 34}`
2. Drop detections with `minSidePx < 22 px` or incidence `> 60°`.
3. Solve pose with **`solvePnPRansac` + area-weighted Huber IRLS**.
4. Anchor your coordinate frames to the uncut rigid `2×2` mini-boards (`38.00 mm` pitch on Page 1; `72.00 mm` pitch on Pages 3 & 5).
