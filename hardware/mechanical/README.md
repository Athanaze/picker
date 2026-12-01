# Mechanical CAD

3D-printable structural and mounting parts for the picker robot, generated parametrically in FreeCAD (`freecadcmd`) and verified with `trimesh` / `manifold3d` and PrusaSlicer.

| Subfolder | Purpose | Key parts |
|---|---|---|
| [`rover_cage/`](rover_cage/README.md) | **3K carbon-fiber elevated SO-101 rover cage** (`Ø 14 × 12 × 500 mm` tubes) for the Absima "Hot Shot" 1:10 4WD RC buggy (`~373 mm` arm base height, dual-braced rear camera mast) | Symmetric corner feet &amp; captive-nut corner tops, ribbed 4-way SO-101 top deck with integrated rear mast pinch collar, universal Absima lower deck with dual `ESP32-CAM` tabs, zero-support axial CF strut clevises, mid-pillar brace clips |
| [`camera_mast/`](camera_mast/README.md) | **Modular 3K carbon-fiber camera mast kit** (`Ø 14 × 12 × 500 mm` tubes) matching the simulator's pole-camera height and `48.4°` downward pitch | Inline dual-pinch coupler, optional axial spigot, gusseted base mount, rigid `48.4°` head & adjustable `0°–60°` tilt clevis (`1/4"-20` + `27 mm` M2), fit gauge, USB cable clip |
| [`../fsr_usb_ch32x035/mechanical/`](../fsr_usb_ch32x035/mechanical/README.md) | **Amazing Hand FSR-board saddle & hand-eye camera brackets** | Saddle (`original` / `enhanced`), `25°` & `45°` `32 × 32 mm` hand-eye camera brackets |
