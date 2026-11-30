# Sources and licences of `hardware/lib/`

Everything in `lib/` is built by `scripts/generator/build_lib.py` (`rebuild.sh --lib`). The KiCad library files it uses are downloaded by `scripts/generator/fetch_upstream.sh`, pinned to the **KiCad 10.0.8 library tags** and checked by sha256. Checked on 2026-11-30.

## Licences

| Licence | Applies to |
|---|---|
| **CC BY-SA 4.0 with the KiCad library exception** ([`../KICAD_LIBRARY_LICENSE.md`](../KICAD_LIBRARY_LICENSE.md), the `LICENSE.md` of kicad-symbols, kicad-footprints and kicad-packages3D at 10.0.8) | every file below marked "KiCad" (unchanged or modified). Modified versions of these library files stay CC BY-SA 4.0. The exception means that the schematic, the board and the files generated from them (gerbers, BOM, CPL, STEP, renders) are not "adapted material", so they are MIT like the rest of the project. |
| **MIT** (this project, see the repository's `LICENSE`) | files marked "own work" |

No EasyEDA/LCSC 3D model is used on this board. (`scripts/generator/easyeda_pads_cache.json` holds only pad numbers, positions and sizes of JLC's library footprints, used to check the CPL rotations: facts, not models.)

## 3D models (`lib/3dmodels/`)

| File | Source | Changes | sha256 (first 16) |
|---|---|---|---|
| `C_0402_1005Metric.step`, `C_0603_1608Metric.step` | KiCad: kicad-packages3D 10.0.8, `Capacitor_SMD.3dshapes/` (© 2017 kicad StepUp) | none | `03e44c4b2b727b8d`, `4857b3dc717675bf` |
| `R_0402_1005Metric.step`, `R_0603_1608Metric.step` | KiCad: kicad-packages3D 10.0.8, `Resistor_SMD.3dshapes/` (© 2018 kicad StepUp) | none | `91507e5af4251cb4`, `1875571c326d0d9e` |
| `LED_0603_1608Metric.step` | KiCad: kicad-packages3D 10.0.8, `LED_SMD.3dshapes/` (© 2018 kicad StepUp) | none | `98343205ec260ec1` |
| `SOT-23-3.step`, `SOT-23-6.step` | KiCad: kicad-packages3D 10.0.8, `Package_TO_SOT_SMD.3dshapes/` (© 2025 KiCad) | none | `16964b14f93e6c77`, `c9fe686b4d1b5692` |
| `TSSOP-20_4.4x6.5mm_P0.65mm.step` | KiCad: kicad-packages3D 10.0.8, `Package_SO.3dshapes/` (© 2025 KiCad) | none | `97339947f3a71964` |
| `JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.step` | KiCad: kicad-packages3D 10.0.8, `Connector_JST.3dshapes/` (© 2018 Frank Severinsen) | none (the footprint applies a 0.25 mm offset, see below) | `5a6b7dc9f24b3e12` |
| `USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step` | KiCad: kicad-packages3D 10.0.8, `Connector_USB.3dshapes/` | none. Used as a stand-in for the SHOU HAN TYPE-C 16PIN 2MD(073): same pad pattern and the same 8.94 × 7.35 mm body; the footprint applies a −1.30 mm offset because the GCT footprint's origin is 1.30 mm further back | `6338ce740fa231c2` |
| `SW_XKB_TS-1187A.step` | **own work** (MIT): drawn by `scripts/generator/make_models.py` with FreeCAD from the TS-1187A envelope (5.1 × 5.1 × 1.5 mm, legs at ±1.85 mm, 6.5 mm lead span). KiCad's footprint names a model that kicad-packages3D does not ship. | n/a | `07919fc8e2f17e92` |

The models of R, C, LED and SOT-23 are byte-identical to the copies in `fsr_usb_rp2040/hardware/lib/3dmodels/` (that board's `build_lib.py` took them from kicad-packages3D as well; the hashes above match the 10.0.8 tag). The RP2040 board's two `*_EasyEDA.step` models (switch and USB-C) are **not** used here; this board uses the GCT model and its own switch model instead.

## Footprints (`lib/fsr_usb_ch32x035.pretty/`)

| Footprint | Source | Changes |
|---|---|---|
| `R_0402_1005Metric`, `R_0603_1608Metric`, `C_0402_1005Metric`, `C_0603_1608Metric`, `LED_0603_1608Metric`, `SOT-23-3`, `TestPoint_Pad_D1.0mm`, `MountingHole_2.2mm_M2`, `SW_Push_1P1T_XKB_TS-1187A` | KiCad (kicad-footprints), as adapted in `fsr_usb_rp2040/hardware/lib/` | as on the RP2040 board: courtyard of R/C/LED = pads + 0.15 mm, silkscreen ≥ 0.15 mm, mounting hole with a 2.8 mm copper keep-out, switch pads marked as internally connected; here also: SOT-23 and switch courtyard = pads and body + 0.1 mm, switch 3D model path |
| `SOT-23-6` | KiCad, via the RP2040 library | as above, plus: silkscreen outline replaced by a pin-1 dot (the part sits right behind the BOOT button) |
| `TSSOP-20_4.4x6.5mm_P0.65mm` | KiCad: kicad-footprints 10.0.8 `Package_SO.pretty/` | courtyard replaced by pads and body + 0.1 mm, silkscreen lines widened from 0.12 to 0.15 mm (JLC legend minimum), 3D model path |
| `JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC` | KiCad: kicad-footprints 10.0.8 `Connector_JST.pretty/JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal` | every item moved +0.25 mm in y so the origin is the centre between the contact and mounting-pad rows, which is the origin of JLC's footprint for HC-GH1.25-2PWT (C53151897); 3D model offset −0.25 mm to match; silkscreen lines widened from 0.12 to 0.15 mm; description rewritten (pinout on this board); `KiLib_Generator` property removed; renamed |
| `USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073` | **own work** (MIT), from the RP2040 board: drawn from SHOU HAN's drawing on JLC's origin, pin-in-paste shell legs | 3D model changed to the KiCad GCT model (see above) |
| `ToolingHole_JLC_1.152mm_NPTH` | **own work** (MIT), generated by `scripts/generator/tooling_hole.py` from JLC's tooling-hole rules | n/a |

## Symbols (`lib/fsr_usb_ch32x035.kicad_sym`)

| Symbol | Source |
|---|---|
| `R`, `C`, `LED`, `SRV05-4`, `USB_C_Receptacle_USB2.0_16P`, `SW_Push`, `TestPoint`, `MountingHole`, `Conn_01x02`, `XC6206PxxxMR`, `GND`, `+3V3`, `VBUS`, `PWR_FLAG` | KiCad (kicad-symbols), copied from `fsr_usb_rp2040/hardware/lib/` (flattened there, otherwise unchanged) |
| `CH32X035F7P6` | **own work** (MIT): drawn by `build_lib.py` from the pinout in the WCH CH32X035 datasheet V2.3 (p. 11 and Table 2-1). KiCad 10.0.8 has a CH32X035G8U6 symbol but none for the TSSOP-20 F7P6. |
