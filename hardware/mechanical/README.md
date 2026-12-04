# Mechanical CAD

3D-printable structural and mounting parts for the picker robot, generated parametrically in FreeCAD (`freecadcmd`) and verified with `trimesh` / `manifold3d` and PrusaSlicer.

> **Ready to print?** See [`WEEKEND_PRINT_GUIDE.md`](WEEKEND_PRINT_GUIDE.md) for the complete **`23 / 23` verified native `.step`** (with `.stl` fallback) drag-and-drop weekend print queue (grouped by **TPU `85A–95A`** vs **PETG**, exact quantities, slicer settings, bed-fit checks, and filament/time budgets).
>
> **Target Printer Baseline:** **Creality K2 Plus** (`350 × 350 mm`, standard `0.4 mm` nozzle, **PETG** `240 °C / 70 °C` Textured PEI + **TPU `85A–95A`**, sliced in `Creality Print V7.2.0.5226` with Supports OFF — all `23 / 23` `.step` parts fit with zero splitting).

| Subfolder | Purpose | Key parts |
|---|---|---|
| [`rover_cage/`](rover_cage/README.md) | **3K carbon-fiber elevated SO-101 rover cage** (`Ø 14 × 12 × 500 mm` tubes) for the Absima "Hot Shot" 1:10 4WD RC buggy (`~373 mm` arm base height, dual-braced rear camera mast) | Symmetric corner feet &amp; captive-nut corner tops, ribbed 4-way SO-101 top deck with integrated rear mast pinch collar, universal Absima lower deck with dual `ESP32-CAM` tabs, zero-support axial CF strut clevises, mid-pillar brace clips |
| [`camera_mast/`](camera_mast/README.md) | **Modular 3K carbon-fiber camera mast kit** (`Ø 14 × 12 × 500 mm` tubes) matching the simulator's pole-camera height and `48.4°` downward pitch | Inline dual-pinch coupler, optional axial spigot, gusseted base mount, rigid `48.4°` head &amp; adjustable `0°–60°` tilt clevis (`1/4"-20` + `27 mm` M2), fit gauge, USB cable clip |
| [`hand_saddle/`](hand_saddle/README.md) | **Amazing Hand dorsal saddle &amp; hand-eye camera brackets (`STM32G431` Rev-B2 `28.0 × 34.0 mm` PCB)** | Saddle (`original` `17.2 mm` / `enhanced` `22.2 mm`, `-1.0 mm` USB-C leg reliefs, open `MK1` top-port mic &amp; `SW1` DFU access), `25°` &amp; K1-trimmed `45°` `32 × 32 mm` hand-eye camera brackets |
| [`fsr_fingertip_puck/`](fsr_fingertip_puck/README.md) | **TPU Amazing Hand fingertip `FSR400B` actuator puck, paired `+X`/`-X` strain-relief sleeves &amp; silicone mold** (`5/5` watertight zero-support STLs, `14/14` pairs `0.000 mm³` interference) | Standalone TPU dome puck (`Ø 4.40 mm` concentric boss, `Ø 7.90 mm` skirt), standard (`+X`) &amp; mirrored (`-X`) slip-on Amazing Hand TPU fingertip caps (`R = 7.20 mm` flex-tail channel &amp; `28°`-gabled zip-tie anchor), 2-cavity PETG silicone mold (`Shore 00-30 / 10A`), contoured rigid PETG backing shim |
