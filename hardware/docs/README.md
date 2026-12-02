# Hardware Documentation Index

Reference guides and design records for the **picker** robot hardware. Start with [`../README.md`](../README.md) for the complete visual hardware overview and quick start.

## Architecture & Assembly Guides

| Document | What it covers |
|---|---|
| [`decisions.md`](decisions.md) | Final hardware architecture & engineering decisions across the Rev-B2 `STM32G431` PCB, multiphysics fixes, dorsal saddle, CF rover cage, camera mast, AprilTags & corridor buggy |
| [`fsr_wiring.md`](fsr_wiring.md) | Connecting `FSR400B` Short Tail sensors to `JST GH 1.25 mm` cables, mandatory `1 turn/cm` twisting, dorsal knuckle slack loops, Rev-B2 `220 Ω` short protection & bench verification |
| [`../SHOPPING_LIST.md`](../SHOPPING_LIST.md) | Remaining unbought parts (`JST GH 1.25 mm` locking cables, zero-heat Dupont/mounting supplies, optional upgrades) & no-melt FSR connection methods *(Rev-B2 PCB already ordered)* |
| [`../fsr_usb_stm32g431/README.md`](../fsr_usb_stm32g431/README.md) | Rev-B2 `STM32G431CBT6` 4-tier sensor PCB: schematic, pinout, AN2606 Pattern 15 DFU flashing, live JLCPCB `PT=0` BOM/cost & placement checklist |
| [`../fsr_usb_stm32g431/sim/em_spice/README.md`](../fsr_usb_stm32g431/sim/em_spice/README.md) | Full-board CUDA 3D FDTD, 3D MoM/PEEC cable EMI, `ngspice-47` & DSP co-simulation report |
| [`../fsr_usb_stm32g431/sim/mech_crash/README.md`](../fsr_usb_stm32g431/sim/mech_crash/README.md) | Q9-SRI Mindlin PCB/saddle FEA, loose-screw modal shifts & 32 kHz SO-101 arm crash multiphysics animations & report |
| [`../mechanical/README.md`](../mechanical/README.md) | 3D-printable PETG CAD kits: [`hand_saddle/`](../mechanical/hand_saddle/README.md), [`rover_cage/`](../mechanical/rover_cage/README.md) & [`camera_mast/`](../mechanical/camera_mast/README.md) |
| [`../apriltags/README.md`](../apriltags/README.md) | Print-once 5-page A4 AprilTag PDF (`27` tags: robot + FRONT/REAR corridor end-stops) & multi-tag PnP guide |
| [`../corridor_buggy/README.md`](../corridor_buggy/README.md) | Absima "Hot Shot" 1:10 corridor buggy + dual `ESP32-CAM` (`OV2640`) end-stop, watchdog & crawler-motor guide |
| [`../host/README.md`](../host/README.md) | Shared `fsr_hand` Python library, `fsr-hand` CLI, udev rules, calibration & clock sync |
| [`../THIRD_PARTY.md`](../THIRD_PARTY.md) | Third-party hardware CAD, KiCad library & test-vector licences |

## Reference Plots (`media/`)

| Figure | Files | Source Script |
|---|---|---|
| Interlink `FSR 400` resistance vs force & `22 kΩ` ratiometric ADC response | [`media/fsr_force_curve.svg`](media/fsr_force_curve.svg) / [`-dark.svg`](media/fsr_force_curve-dark.svg) / [`.png`](media/fsr_force_curve.png) | [`media/src/fig_fsr_curve.py`](media/src/fig_fsr_curve.py) + [`fsr400_data.py`](media/src/fsr400_data.py) |
