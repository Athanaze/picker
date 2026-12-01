# Printable AprilTag Sheet & Pole-Camera Calibration Guide

Ready-to-print A4 calibration sheet with **17 authentic OpenCV AprilTags** (`tag36h11` and `tag25h9`), sized and verified directly against the picker robot's pole-camera geometry ([`../mechanical/camera_mast/`](../mechanical/camera_mast/README.md)) and live simulator optics ([`../../simulator/`](../../simulator/README.md)).

> **Download & Print:** [**`apriltag_sheet_a4.pdf`**](apriltag_sheet_a4.pdf) (`210.0 × 297.0 mm` exact A4 pure-vector PDF, `24 KB`, 17/17 round-trip decoded at 300 DPI with OpenCV 5 `ArucoDetector`, max dimensional error `0.061 mm`).

<p align="center">
  <a href="apriltag_sheet_a4.pdf">
    <img src="apriltag_sheet_a4_preview.png" width="44%" alt="Preview of the printable A4 AprilTag sheet containing a rigid 2x2 multi-tag mini-board, 60 mm down to 20 mm tag36h11 and tag25h9 markers, a 100 mm verification ruler, and 10 mm aspect check bar.">
  </a>
  <img src="pole_cam_pov_annotated.png" width="52%" alt="Live simulator pole-camera view with green OpenCV 5 AprilTag decode overlays across the chassis deck, harvest bin, and rigid 2x2 mini-board.">
</p>
<p align="center"><sub>Left: clickable preview of <a href="apriltag_sheet_a4.pdf"><code>apriltag_sheet_a4.pdf</code></a>. Right: live pole-camera POV verified with OpenCV 5 <code>ArucoDetector</code> (8 simultaneous decodes at 1280×960).</sub></p>

---

## 1. Printing Instructions (Read Before Cutting)

1. **Print at `100%` / `Actual Size`** on **A4 (`210 × 297 mm`)** paper. Turn **OFF** *"Fit to page"*, *"Shrink to fit"*, or *"Auto-scale"*.
2. **Use matte uncoated paper** (never glossy photo paper or shiny lamination outdoors — sunlight specular glare and highlight blooming shrink thin black tag borders by `0.5–1.0 px`).
3. **Verify the scale immediately after printing:**
   - Measure the **`0–100 mm` horizontal ruler** at the top of the sheet (must read `100.0 ± 0.3 mm`, with the `50 mm` callout exact).
   - Measure the **`10.0 mm` vertical aspect parity bar** to confirm your printer has zero X/Y stretch.
4. **Keep the white quiet zone intact:** Cut along the thin light-gray dashed borders — every tag has a built-in `≥ 1.5`-cell pure white margin. Cutting inside the white border breaks detection.
5. **Keep the `2×2` mini-board uncut as one rigid card:** Glue the intact `83.6 × 91.0 mm` `2×2` block (`tag36h11` IDs `10, 11, 12, 13`, exact `38.00 mm` center-to-center pitch) onto stiff cardboard, thin FR-4, or a flat 3D-printed backing plate. Its printer-locked `< 0.05 mm` inter-tag spacing eliminates `±1.5 mm` hand-measurement ruler bias in multi-tag PnP.

---

## 2. Complete A4 Sheet Tag Inventory (`17 / 17` Verified at 300 DPI)

| Group | Family | ID(s) | Black Size | Quiet Zone | 300 DPI Measured | Pole Cam `512px` (`0.58 m` / `0.45 m`) | Pole Cam `1280px` (`0.58 m` / `0.45 m`) | Recommended Placement |
|---|---|---:|---:|---:|---:|---|---|---|
| **Rigid `2×2` Board** | `tag36h11` | **10–13** | **28.0 mm** | `8.8 mm` (`2.5c`) | `27.98–28.02 mm` (pitch `37.97×38.02 mm`) | `14.8 / 19.1 px` | **`37.1 / 47.8 px`** | Uncut deck/bin/calibration card (`±19.00 mm` from center `+`) |
| Large | `tag36h11` | **0** | **60.0 mm** | `11.5 mm` (`1.5c`) | `60.03 mm` | **`31.8 / 41.0 px`** | **`79.5 / 102.4 px`** | Trellis post / raised bed / bin side (`512px f/2.8` safe) |
| Large-Med | `tag36h11` | **1** | **50.0 mm** | `9.5 mm` (`1.5c`) | `50.00 mm` | **`26.5 / 34.1 px`** | **`66.2 / 85.4 px`** | Harvest bin inner wall / deck (`512px f/2.8` safe) |
| Medium | `tag36h11` | **2** | **40.0 mm** | `7.7 mm` (`1.5c`) | `40.00 mm` | **`21.2 / 27.3 px`** | **`53.0 / 68.3 px`** | Chassis deck anchor (`512px f/8` & HD) |
| Medium (thick bits) | `tag25h9` | **0** | **40.0 mm** | `8.7 mm` (`1.5c`) | `39.96 mm` | **`21.2 / 27.3 px`** | **`53.0 / 68.3 px`** | Chassis deck / bin (head-to-head comparison vs `36h11 #2`) |
| Compact | `tag36h11` | **3, 4** | **30.0 mm** | `6.0 mm` (`1.6c`) | `29.97 mm` | `15.9 / 20.5 px` | **`39.7 / 51.2 px`** | Compact deck / bin rim pair (HD pole cam) |
| Compact (thick bits) | `tag25h9` | **1, 2** | **30.0 mm** | `6.6 mm` (`1.5c`) | `29.97–30.01 mm` | `15.9 / 20.5 px` | **`39.7 / 51.2 px`** | Bin front rim (`512px f/8` @ `0.45 m` & HD) |
| Small Wrist | `tag36h11` | **5, 6** | **25.0 mm** | `5.0 mm` (`1.6c`) | `25.02 mm` | `13.2 / 17.1 px` | **`33.1 / 42.7 px`** | Amazing Hand dorsal / wrist link pair (HD) |
| Small Wrist (thick) | `tag25h9` | **3, 4** | **25.0 mm** | `5.5 mm` (`1.5c`) | `25.02–25.06 mm` | `13.2 / 17.1 px` | **`33.1 / 42.7 px`** | [Amazing Hand dorsal saddle](../fsr_usb_ch32x035/mechanical/README.md) (HD) |
| Micro Wrist | `tag25h9` | **5** | **20.0 mm** | `4.5 mm` (`1.6c`) | `20.02 mm` | `10.6 / 13.7 px` | **`26.5 / 34.1 px`** | Ultra-compact saddle test (`1080p` / PIXY 2K webcam) |

**Family choice (`tag36h11` vs `tag25h9`):**
- **`tag36h11`** (`8×8` cells incl. border, 587 IDs, Hamming distance 11): Default choice whenever space allows (`≥ 28–30 mm` on HD webcams, `≥ 45–50 mm` at `512×384`); near-zero false positives in foliage.
- **`tag25h9`** (`7×7` cells incl. border, 35 IDs, Hamming distance 9): **14.3% wider bits** at the same physical size — consistently unlocks one size tier smaller (`30 mm` vs `40 mm` at `0.45 m`; `20 mm` on the hand saddle) while maintaining strong false-positive rejection (much safer than `tag16h5`).

---

## 3. Pole-Camera Sweet Spot & Real-World Detection Thresholds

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

**Sunlight / Blooming Tip:** Real USB M12 webcams (EMEET C960 / PIXY 2K) have deep physical DoF (closest to the `f/8` rows above). In direct sunlight, set exposure slightly under (`-0.3 to -0.5 EV`) and run AprilTag detection on **gamma-linearized grayscale** (`I_lin = (I_srgb / 255)^1.8 * 255`) with OpenCV `perspectiveRemovePixelPerCell = 8`, `perspectiveRemoveIgnoredMarginPerCell = 0.25`, and `minMarkerDistanceRate = 0.02` — this gains `20–35%` in reliable decode range.

---

## 4. How Many Tags? Multi-Tag Scaling & Avoiding PnP Pollution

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
| **3. Hand-measured loose stickers** | Measuring separate taped tags with a ruler (`±1.5 mm` tolerance) creates an irreducible **bias floor** (`4.18 mm` at `N = 4`, still `2.03 mm` at `N = 16` — **7.5× worse**). | Mount the printed **`2×2` mini-board uncut** (`< 0.05 mm` printer precision) or jointly self-calibrate inter-tag transforms. |
| **4. Over-subdividing a small patch** | On a `90×90 mm` deck patch, `2×2 × 30 mm` wins (`100%` HD decode, `1.57 mm` RMSE), whereas `3×3 × 20 mm` degrades **2.8×** (`78%` HD decode) and `4×4 × 14 mm` collapses (`6%` HD decode). | Never shrink tags below `25–30 mm` just to pack more in; always preserve the `≥ 1`-cell white quiet zone around every tag. |

**Checklist for your detector pipeline:**
1. Allowlist only your printed family and IDs (`tag36h11` IDs `0–6, 10–13` and/or `tag25h9` IDs `0–5`).
2. Drop detections with `minSidePx < 22 px` or incidence `> 60°`.
3. Solve pose with **`solvePnPRansac` + area-weighted Huber IRLS**.
4. Anchor your coordinate frame to the uncut rigid `2×2` mini-board.
