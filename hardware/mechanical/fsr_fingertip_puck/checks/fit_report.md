# Automated CAD, Fit & Printability Verification Report

- **Slicer:** `PrusaSlicer-2.9.6+arch5 based on Slic3r (with GUI support)` (TPU `85A–95A` `0.20 mm` & PETG `0.20 mm`, **supports OFF** + `45°` auto-support check)
- **Reference Amazing Hand CAD:** `pollen-robotics/AmazingHand` @ `3e8241074d` (`Amazing Hand Parts - Distal_Shell.step` & `Distal.step`, CC BY 4.0)
- **Overall Verdict:** **ALL CHECKS PASS**

## 1. Mesh Integrity, Print Orientation (`ZMin = 0.000 mm`) & PrusaSlicer 2.9 Stats

| Part | Profile | Size `X × Y × Z` (`mm`) | `ZMin` (`mm`) | Watertight / Repaired | Overhang `> 45°` / Ceilings (`mm²`) | Auto-Support `45°` (`mm`) | Mass (`g`) | Print Time | Verdict |
|---|---|---|---:|---|---:|---:|---:|---:|---|
| `fsr400b_dome_puck.stl` | TPU `0.20 mm` | `9.0 × 9.0 × 3.5` | `0.000` | Yes / `0` | `0.0` / `0.0` | `0.0` | `0.18` | `2m 5s` | **PASS** |
| `fingertip_fsr_sleeve.stl` | TPU `0.20 mm` | `26.8 × 27.4 × 30.8` | `0.000` | Yes / `0` | `0.0` / `0.0` | `0.0` | `4.33` | `37m 35s` | **PASS** |
| `fingertip_fsr_sleeve_mirror.stl` | TPU `0.20 mm` | `26.8 × 27.4 × 30.8` | `0.000` | Yes / `0` | `0.0` / `0.0` | `0.0` | `4.32` | `38m 27s` | **PASS** |
| `fsr400b_silicone_mold.stl` | PETG `0.20 mm` | `46.0 × 50.0 × 9.2` | `0.000` | Yes / `0` | `0.0` / `0.0` | `0.0` | `9.42` | `50m 26s` | **PASS** |
| `fsr400b_backing_shim.stl` | PETG `0.20 mm` | `8.4 × 8.4 × 1.3` | `0.000` | Yes / `0` | `0.0` / `0.0` | `0.0` | `0.06` | `42s` | **PASS** |

## 2. Exact 3D Boolean Interference & Clearance Audit (`trimesh` + `manifold3d`)

| Assembled Pair | Intersection Volume (`mm³`) | Min Clearance (`mm`) | Verdict |
|---|---:|---:|---|
| `sleeve_vs_distal_shell` | **`0.000`** | `0.016` | **PASS** |
| `sleeve_vs_distal_bone` | **`0.000`** | `1.312` | **PASS** |
| `sleeve_vs_fsr400b_full` | **`0.000`** | `0.050` | **PASS** |
| `sleeve_vs_backing_shim` | **`0.000`** | `0.084` | **PASS** |
| `sleeve_mirror_vs_distal_shell` | **`0.000`** | `0.016` | **PASS** |
| `sleeve_mirror_vs_distal_bone` | **`0.000`** | `1.310` | **PASS** |
| `sleeve_mirror_vs_fsr400b_mirror` | **`0.000`** | `0.050` | **PASS** |
| `sleeve_mirror_vs_backing_shim` | **`0.000`** | `0.084` | **PASS** |
| `backing_shim_vs_distal_shell` | **`0.000`** | `0.065` | **PASS** |
| `backing_shim_vs_fsr400b` | **`0.000`** | `0.039` | **PASS** |
| `fsr400b_vs_distal_shell` | **`0.000`** | `0.294` | **PASS** |
| `puck_a_vs_fsr400b_full` | **`0.000`** | `0.050` | **PASS** |
| `puck_a_vs_backing_shim` | **`0.000`** | `0.050` | **PASS** |
| `mold_base_vs_lid_mated` | **`0.000`** | `0.050` | **PASS** |

## 3. Actuator Boss Concentricity, Spacer-Ring Margin & Flex-Tail Bend Radius

| Criterion | Requirement | Part A (`fsr400b_dome_puck`) | Part B (`fingertip_fsr_sleeve`) | Part B-Mirror (`fingertip_fsr_sleeve_mirror`) | Verdict |
|---|---|---|---|---|---|
| Flat inner contact boss diameter | `Ø 4.40 mm` (`< Ø 5.08 mm` active) | **`Ø 4.400 mm`** | **`Ø 4.400 mm`** (root `Ø 5.040 mm`) | **`Ø 4.400 mm`** (root `Ø 5.040 mm`) | **PASS** |
| Concentricity error vs `FSR400B` active center | `< 0.02 mm` | **`0.0000 mm`** | **`0.0005 mm`** | **`0.0005 mm`** | **PASS** |
| Radial margin from boss to `Ø 5.08–7.62 mm` spacer ring | `≥ 0.30 mm` | **`0.340 mm`** | **`0.340 mm`** | **`0.340 mm`** | **PASS** |
| Axial air relief above outer spacer ring | `≥ 0.30 mm` (no load bridging) | **`0.350 mm`** | **`0.370 mm`** | **`0.370 mm`** | **PASS** |
| Self-centering alignment skirt / sleeve preload clearance | `Ø 7.90 mm` ID × `0.35 mm` / `0.05 mm` CAD datum | `Ø 7.900 mm` × `0.350 mm` | `0.050 mm` CAD datum (`~26 g` preload w/ tape) | `0.050 mm` CAD datum (`~26 g` preload w/ tape) | **PASS** |
| Minimum flex-tail cylindrical bend radius | `R ≥ 4.00 mm` (zero creasing) | Open `4.80 mm` tail exit notch | **`R = 7.20 mm`** (`+80%` margin, `+X` exit) | **`R = 7.20 mm`** (`+80%` margin, `-X` exit) | **PASS** |
