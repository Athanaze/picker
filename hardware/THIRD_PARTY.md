# Third-party material in `hardware/`

The picker project's own files are MIT-licensed (see [`LICENSE`](../LICENSE) at the repository root). This page lists every file in `hardware/` that comes from, or is derived from, someone else's work, with its source and licence. Those files keep their own licences; the MIT licence does not replace them.

## Summary

| What | Where | Licence | Status |
|---|---|---|---|
| KiCad 3D models, footprints & symbols (`STM32G431` Rev-B2 board) | [`fsr_usb_stm32g431/hardware/lib/`](fsr_usb_stm32g431/hardware/lib/3dmodels/LICENSES.md) | CC BY-SA 4.0 (KiCad 10.0.8 libraries, with KiCad library exception), plus own parts (MIT) | OK: library files stay CC BY-SA 4.0; generated board/gerbers/renders are MIT |
| EasyEDA footprint pad geometry (data) | `fsr_usb_stm32g431/hardware/scripts/generator/easyeda_pads_cache.json` | pad numbers, positions & sizes only (factual data) | OK |
| Interlink FSR 400 curve values | `docs/media/src/fsr400_data.py`, `docs/media/fsr_force_curve*` | digitized datasheet values, cited | OK (facts, with source) |
| Amazing Hand CAD (Pollen Robotics) | read by `mechanical/hand_saddle/src/`; saddle STL/STEP & renders are derived from it | CC BY 4.0 (mechanical design), Apache-2.0 (code) | OK: upstream STEP/STL not stored here; derived files carry attribution (§2) |
| SO-ARM100 / SO-101 URDF meshes (TheRobotStudio) | read by `mechanical/hand_saddle/src/` & `mechanical/rover_cage/src/` for fit checks and renders | Apache-2.0 | OK: upstream meshes not stored here (§2) |
| WCH bootloader session logs (unit-test vectors) | `host/tests/data/wchisp_logged_sessions.txt` | USB packet traces posted in [wchisp](https://github.com/ch32-rs/wchisp) GitHub issues #38, #43 and #68 | OK: factual protocol traces used as test vectors (§3) |

---

## 1. KiCad libraries (CC BY-SA 4.0 with KiCad library exception)

**Source:** the official KiCad libraries, https://gitlab.com/kicad/libraries (`kicad-symbols`, `kicad-footprints`, `kicad-packages3D`), version 10.0.8.

**Licence:** [Creative Commons CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode), with KiCad's exception ([`fsr_usb_stm32g431/hardware/lib/KICAD_LIBRARY_LICENSE.md`](fsr_usb_stm32g431/hardware/lib/KICAD_LIBRARY_LICENSE.md)): *"To the extent that the creation of electronic designs that use 'Licensed Material' can be considered to be 'Adapted Material', then the copyright holder waives article 3 of the license with respect to these designs and any generated files which use data provided as part of the 'Licensed Material'."*

- **Schematic, PCB, gerbers, BOM/CPL, STEP and renders** fall under KiCad's exception and are MIT like the rest of the project.
- **Library files in `fsr_usb_stm32g431/hardware/lib/`** derived from KiCad remain under **CC BY-SA 4.0**. Full per-file breakdown: [`fsr_usb_stm32g431/hardware/lib/3dmodels/LICENSES.md`](fsr_usb_stm32g431/hardware/lib/3dmodels/LICENSES.md).

---

## 2. Mechanical CAD references (Amazing Hand & SO-ARM100)

### Pollen Robotics Amazing Hand (CC BY 4.0)
The dorsal saddle mount in [`mechanical/hand_saddle/`](mechanical/hand_saddle/README.md) measures and conforms to Pollen Robotics' Amazing Hand CAD (https://github.com/pollen-robotics/AmazingHand, commits `3e82410` / `31bfc54`): **mechanical design [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), code Apache-2.0**. Pollen's STEP/STL files are **not** stored in this repository (`mechanical/hand_saddle/src/fetch_cad.sh` fetches them into `~/.cache/picker-cad`).

Derived geometry (`fsr_saddle_original.{stl,step}`, `fsr_saddle_enhanced.{stl,step}`, `assembly/*.step`, and Blender renders under `mechanical/hand_saddle/media/`) carries the required notice:

> *Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); changes were made.*

### TheRobotStudio SO-ARM100 / SO-101 (Apache-2.0)
Clearance sweeps and bolt-pattern verification in [`mechanical/hand_saddle/`](mechanical/hand_saddle/README.md) and [`mechanical/rover_cage/`](mechanical/rover_cage/README.md) reference TheRobotStudio's SO-ARM100 URDF meshes (https://github.com/TheRobotStudio/SO-ARM100, Apache-2.0), which are fetched locally when regenerating CAD and not redistributed here.

---

## 3. Host test vectors

- `host/tests/data/wchisp_logged_sessions.txt` stores raw USB transfer traces from [wchisp](https://github.com/ch32-rs/wchisp) GitHub issues #38, #43 and #68 as regression test vectors for `host/fsr_hand/ch32isp.py`. `ch32isp.py` itself is an independent clean-room MIT implementation.
- `docs/media/src/fsr400_data.py` records digitized force-vs-resistance points from Interlink Electronics' FSR 400 Series Data Sheet (`PDS-10004-C`) to render `docs/media/fsr_force_curve*`.
