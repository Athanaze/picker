# Third-party material in `hardware/`

The picker project's own files are MIT-licensed (see [`LICENSE`](../LICENSE) at the repository root). This page lists every file in `hardware/` that comes from, or is derived from, someone else's work, with its source and licence, plus the third-party code that the build scripts download and that ends up inside the prebuilt firmware files. Those files keep their own licences; the MIT licence does not replace them.

Inventory date: 2026-11-30. Status keys: **OK** = redistributable as committed, with the attribution on this page; **FLAG** = needs a decision before or soon after publishing.

## Summary

| What | Where | Licence | Status |
|---|---|---|---|
| KiCad 3D models (11 STEP files) | `fsr_usb_rp2040/hardware/lib/3dmodels/` | CC BY-SA 4.0 (KiCad libraries) | OK: keep the notices; these files stay CC BY-SA, not MIT |
| KiCad footprints and symbols, modified | `fsr_usb_rp2040/hardware/lib/fsr_usb_rp2040.pretty/`, `lib/fsr_usb_rp2040.kicad_sym` | CC BY-SA 4.0 (KiCad libraries) | OK: same as above |
| RP2040 footprint and core copper from Raspberry Pi's minimal design | `lib/fsr_usb_rp2040.pretty/RP2040_QFN-56_7x7mm_RPi_EPvias.kicad_mod`, `fsr_usb_rp2040.kicad_pcb` | MIT, © Raspberry Pi Ltd | OK: notice below |
| **EasyEDA/LCSC 3D models (2 STEP files)** | `fsr_usb_rp2040/hardware/lib/3dmodels/*_EasyEDA.step` | **no licence stated** | **FLAG**: replace (see below) |
| EasyEDA footprint pad geometry (data) | `fsr_usb_rp2040/hardware/scripts/generator/easyeda_pads_cache.json` | no licence stated; pad coordinates only | OK in practice (facts), noted |
| `pico_sdk_import.cmake` | `fsr_usb_rp2040/firmware/` | BSD-3-Clause, © Raspberry Pi (Trading) Ltd | OK: header kept in the file |
| Prebuilt RP2040 firmware | `fsr_usb_rp2040/firmware/fsr_usb.uf2`, `fsr_usb.elf` | contains pico-sdk (BSD-3-Clause) and TinyUSB (MIT) | OK with the notices below |
| KiCad 3D models, footprints and symbols, CH32X035 board | `fsr_usb_ch32x035/hardware/lib/` | CC BY-SA 4.0 (KiCad libraries), plus own parts (MIT) | OK: same terms as the RP2040 library; list in §1 |
| Prebuilt CH32X035 firmware | `fsr_usb_ch32x035/firmware/fsr_usb_ch32x035.{elf,bin,hex}` | contains TinyUSB (MIT) and the toolchain's C runtime (newlib-nano, libgcc); **no WCH code** (own register header and start-up code) | OK with the notices below |
| WCH datasheets, reference manual, EVT schematics | `docs/ch32x035/` (local only) | © Nanjing Qinheng Microelectronics (WCH) | OK: **not committed** (git-ignored); linked instead |
| Interlink FSR 400 curve values | `docs/media/src/fsr400_data.py`, `docs/media/fsr_force_curve*`; also the scripted grasp input of `docs/media/src/grasp_profile.py` and `docs/media/data/emu_grasp*` | digitized data points, cited | OK (facts, with source) |
| Board renders, schematic export and 3D model of the CH32X035 board | `docs/media/board/` (PNG, GIF, MP4, `schematic.svg/.png`, `board.stl`) | generated from the board design, which uses KiCad library symbols, footprints and 3D models | OK: files generated from a design are covered by KiCad's library exception (§1); MIT like the rest of the project |
| Amazing Hand CAD (Pollen Robotics) | read by `fsr_usb_ch32x035/mechanical/scripts/` and `mechanical/src/`; the saddle STL/STEP and the mount renders are derived from it | CC BY 4.0 (mechanical design), Apache-2.0 (code) | OK: not stored here; derived files carry the attribution (§6) |
| SO-ARM100 (TheRobotStudio) | URDF meshes read by `fsr_usb_ch32x035/mechanical/src/` (checks, renders) | Apache-2.0 | OK: not stored here (§6) |
| WCH bootloader session logs | `host/tests/data/wchisp_logged_sessions.txt` | USB packet traces posted in [wchisp](https://github.com/ch32-rs/wchisp) GitHub issues #38, #43 and #68 (GitHub terms of service) | OK: factual protocol traces, used as test vectors, source cited per session (§5) |

## 1. KiCad libraries (CC BY-SA 4.0)

**Source:** the official KiCad libraries, https://gitlab.com/kicad/libraries (kicad-symbols, kicad-footprints, kicad-packages3D), version 10, copied into the project by `fsr_usb_rp2040/hardware/scripts/generator/build_lib.py` so that the project opens without any library setup.

**Licence:** [Creative Commons CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode), with KiCad's exception: *"To the extent that the creation of electronic designs that use 'Licensed Material' can be considered to be 'Adapted Material', then the copyright holder waives article 3 of the license with respect to these designs and any generated files which use data provided as part of the 'Licensed Material'."* ([KiCad library licence](https://www.kicad.org/libraries/license/))

What this means here:

- The **schematic, board, gerbers and other generated files** use library data and fall under the exception: they can be MIT like the rest of the project.
- The **library files themselves** in `lib/` are a redistributed (and partly modified) collection of KiCad library parts. For these, the exception does not apply (the STEP headers say so explicitly), so they remain under **CC BY-SA 4.0**: keep the attribution, and share modified versions of these files under CC BY-SA 4.0.

| File(s) in `fsr_usb_rp2040/hardware/lib/` | KiCad origin | Changes made |
|---|---|---|
| `3dmodels/C_0402_1005Metric.step`, `C_0603_1608Metric.step`, `C_0805_2012Metric.step`, `R_0402_1005Metric.step`, `R_0603_1608Metric.step`, `LED_0603_1608Metric.step`, `Crystal_SMD_3225-4Pin_3.2x2.5mm.step`, `QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm.step`, `SOIC-8_5.3x5.3mm_P1.27mm.step`, `SOT-23-3.step`, `SOT-23-6.step` | kicad-packages3D (© kicad StepUp / KiCad, notice in each file header) | none |
| `fsr_usb_rp2040.pretty/C_*`, `R_*`, `LED_0603_1608Metric` | kicad-footprints | courtyard tightened to the pads + 0.15 mm, silkscreen lines widened to 0.15 mm, 3D model path |
| `fsr_usb_rp2040.pretty/Crystal_SMD_3225-4Pin_3.2x2.5mm`, `SOIC-8_5.3x5.3mm_P1.27mm`, `SOT-23-3`, `SOT-23-6`, `TestPoint_Pad_D1.0mm` | kicad-footprints | silkscreen width, 3D model path |
| `fsr_usb_rp2040.pretty/MountingHole_2.2mm_M2` | kicad-footprints | added a copper keep-out zone (r = 2.8 mm) and courtyard |
| `fsr_usb_rp2040.pretty/SW_Push_1P1T_XKB_TS-1187A` | kicad-footprints | pads marked as internally connected, 3D model path |
| `fsr_usb_rp2040.kicad_sym` | kicad-symbols (RP2040, Crystal_GND24, R, C, LED, SRV05-4, USB_C_Receptacle_USB2.0_16P, SW_Push, TestPoint, MountingHole, Conn_01x02, power symbols, W25Q128JVS, XC6206PxxxMR) | derived symbols flattened into one file; a `+3V3A` power symbol made from `+3V3` |

The CH32X035 board's library (`fsr_usb_ch32x035/hardware/lib/`) is built by `fsr_usb_ch32x035/hardware/scripts/generator/build_lib.py`, from the RP2040 library above and from KiCad 10.0.8 library files fetched by `fetch_upstream.sh`. The same terms apply: KiCad-derived files stay CC BY-SA 4.0, the project's own parts are MIT.

| File(s) in `fsr_usb_ch32x035/hardware/lib/` | Origin | Changes made |
|---|---|---|
| `3dmodels/C_0402_1005Metric.step`, `C_0603_1608Metric.step`, `R_0402_1005Metric.step`, `R_0603_1608Metric.step`, `LED_0603_1608Metric.step`, `SOT-23-3.step`, `SOT-23-6.step`, `TSSOP-20_4.4x6.5mm_P0.65mm.step`, `JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal.step`, `USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step` | kicad-packages3D (CC BY-SA 4.0, notice in each file header) | none (the GCT USB4105 model stands in for the ShouHan USB-C, which has the same body and pad pattern) |
| `3dmodels/SW_XKB_TS-1187A.step` | own work, generated by `scripts/generator/make_models.py` (MIT) | replaces the EasyEDA model of the RP2040 library (§3) |
| `fsr_usb_ch32x035.pretty/C_*`, `R_*`, `LED_0603_1608Metric`, `SOT-23-3`, `SOT-23-6`, `TestPoint_Pad_D1.0mm`, `MountingHole_2.2mm_M2`, `SW_Push_1P1T_XKB_TS-1187A` | the RP2040 library's adapted copies of kicad-footprints (table above) | 3D model path |
| `fsr_usb_ch32x035.pretty/TSSOP-20_4.4x6.5mm_P0.65mm` | kicad-footprints | courtyard replaced (pads and body + 0.1 mm), silkscreen lines widened from 0.12 to 0.15 mm, 3D model path |
| `fsr_usb_ch32x035.pretty/JST_GH_SM02B-GHS-TB_1x02_P1.25mm_Horizontal_JLC` | kicad-footprints (`JST_GH_SM02B-GHS-TB_1x02-1MP_P1.25mm_Horizontal`) | origin moved 0.25 mm to match JLC's footprint of C53151897, silkscreen lines widened from 0.12 to 0.15 mm, description rewritten, renamed, 3D model offset |
| `fsr_usb_ch32x035.pretty/USB_C_Receptacle_ShouHan_TYPE-C-16PIN-2MD-073` | the project's own footprint (MIT), from the RP2040 library | 3D model: KiCad's GCT USB4105 instead of the EasyEDA model |
| `fsr_usb_ch32x035.pretty/ToolingHole_JLC_1.152mm_NPTH` | the project's own footprint (MIT), generated by `scripts/generator/tooling_hole.py` from JLC's rules | none |
| `fsr_usb_ch32x035.kicad_sym` | kicad-symbols via the RP2040 library (R, C, LED, SRV05-4, USB_C_Receptacle_USB2.0_16P, SW_Push, TestPoint, MountingHole, Conn_01x02, XC6206PxxxMR, power symbols, PWR_FLAG), plus the CH32X035F7P6 symbol drawn by `build_lib.py` (own work, MIT) | flattened into one file |

Re-checked against `fsr_usb_ch32x035/hardware/lib/` on 2026-12-01: every symbol, footprint and 3D model file in it is listed above; the two other files there are the licence notices themselves (`KICAD_LIBRARY_LICENSE.md`, `3dmodels/LICENSES.md`).

## 2. Raspberry Pi RP2040 minimal design (MIT)

**Source:** Raspberry Pi, "RP2040 Minimal Design Example" KiCad files (`RPI-RP2040-MINIMAL_R3-S1`), from the RP2040 hardware design guide: https://datasheets.raspberrypi.com/rp2040/hardware-design-with-rp2040.pdf

**Used in:** `fsr_usb_rp2040/hardware/lib/fsr_usb_rp2040.pretty/RP2040_QFN-56_7x7mm_RPi_EPvias.kicad_mod` (the RP2040 footprint with its exposed-pad vias, copied), and in `fsr_usb_rp2040.kicad_pcb` (the copper inside the RP2040 pin ring and the crystal layout, copied, as described in the board README).

```
This design is provided under the MIT license included at the end of this file. The design may
incorporate individual elements that have been provided by third parties with permission to
redistribute. No additional license terms are imposed by this use of third party provided elements,
where applicable.

MIT License
Copyright (c) 2026 Raspberry Pi Ltd

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction,
including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

(The year is as printed in the `LICENSE.txt` of the downloaded design files.)

## 3. EasyEDA / LCSC 3D models: FLAG

| File | Origin | Used for |
|---|---|---|
| `fsr_usb_rp2040/hardware/lib/3dmodels/SW_XKB_TS-1187A_EasyEDA.step` | LCSC/EasyEDA model `SW-SMD_4P-L5.1-W5.1-P3.70-LS6.5-TL_H1.5` (part C318884), fetched with easyeda2kicad 1.0.1 | 3D render of the BOOT/RESET buttons |
| `fsr_usb_rp2040/hardware/lib/3dmodels/USB_C_ShouHan_TYPE-C-16PIN-2MD-073_EasyEDA.step` | LCSC/EasyEDA model `USB-C-SMD_TYPE-C-6PIN-2MD-073` (for part C2765186), fetched with easyeda2kicad 1.0.1 | 3D render of the USB-C receptacle |

**Status: kept out of the public repository** (listed in `.gitignore`). KiCad opens the RP2040 board without these two 3D bodies; the committed renders were made with them. To reproduce the renders, fetch them with `easyeda2kicad --3d --lcsc_id C318884` and `--lcsc_id C2765186` into `fsr_usb_rp2040/hardware/lib/3dmodels/` under the file names above.

**Problem:** neither the files nor EasyEDA/LCSC state a licence that allows redistribution. Using them in a design is common practice, but publishing the STEP files in a public repository is not clearly permitted.

**Proposed fix** (for the hardware owner; not done here because this task does not change the RP2040 design):

1. Switch: use KiCad's own `SW_Push_1P1T_XKB_TS-1187A.step` from kicad-packages3D (CC BY-SA 4.0), which exists for exactly this footprint.
2. USB-C: either generate a simple box model of the receptacle with a script (own work, MIT), or use a KiCad USB-C receptacle model of the same size (CC BY-SA 4.0), or keep the EasyEDA model out of git and fetch it with a script before rendering.
3. The CH32X035 board already does this: its library uses its own TS-1187A model and KiCad's GCT USB4105 model for the USB-C (§1), and contains no EasyEDA model.

The pad-geometry cache `fsr_usb_rp2040/hardware/scripts/generator/easyeda_pads_cache.json` holds only pad numbers, positions and sizes taken from JLC's footprints, used to check CPL rotations. Those are facts about the parts rather than creative content, so it is kept; delete it if you want no EasyEDA-derived data in the repository at all (the CPL check then needs a fresh download).

## 4. Firmware

### RP2040 board

| Item | Source | Licence | How it is used |
|---|---|---|---|
| `firmware/pico_sdk_import.cmake` | [pico-sdk](https://github.com/raspberrypi/pico-sdk) 2.3.1 | BSD-3-Clause, © 2020 Raspberry Pi (Trading) Ltd | vendored, licence header kept in the file |
| pico-sdk 2.3.1 | https://github.com/raspberrypi/pico-sdk | BSD-3-Clause | downloaded by `build.sh` (pinned commit); compiled into `fsr_usb.uf2` / `fsr_usb.elf` |
| TinyUSB 0.18.0 (pico-sdk submodule) | https://github.com/hathach/tinyusb | MIT, © 2018 hathach (tinyusb.org) | downloaded by `build.sh`; compiled into the firmware |
| Arm GNU Toolchain 14.2.rel1 (newlib C library, libgcc) | https://developer.arm.com | GPL with the GCC Runtime Library Exception (libgcc); BSD-style licences (newlib) | downloaded by `build.sh`; runtime parts linked into the firmware |
| rp2040js v1.4.3 | https://github.com/wokwi/rp2040js | MIT | downloaded by `test/run_emulator_smoke.sh` for the emulator test; not distributed |

### CH32X035 board

| Item | Source | Licence | How it is used |
|---|---|---|---|
| TinyUSB, master commit `befe85e0e07a` (2026-11-29), pinned in `firmware/build.sh` | https://github.com/hathach/tinyusb | MIT, © 2012-2026 Ha Thach (tinyusb.org) | downloaded by `build.sh`; compiled into the firmware |
| WCH CH32X035 EVT SDK (commit `c6253942b29f`, the one TinyUSB pins) | https://github.com/openwch/ch32x035 | WCH notice in each file: *"Copyright (c) 2021 Nanjing Qinheng Microelectronics Co., Ltd. Attention: This software (modified or not) and binary are used for microcontroller manufactured by Nanjing Qinheng Microelectronics."* No licence file in the repository. | downloaded by `build.sh`, **not compiled into the firmware**: only `make regcheck` reads WCH's `ch32x035.h`/`core_riscv.h` to check that the firmware's own register header gives a byte-identical image. Also compiled into TinyUSB's unmodified `cdc_msc` example, which the emulator test builds locally (`test/emu/build_tinyusb_example.sh`, not distributed). |
| xPack RISC-V GCC 15.2.0-1 (newlib-nano, libgcc) | https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack | GPL with the GCC Runtime Library Exception (libgcc); BSD-style licences (newlib) | downloaded by `build.sh`; runtime parts (`memcpy`, `memset`, `strlen`, 64-bit division, ...) linked into the firmware |
| Unicorn engine 2.1.4 | https://www.unicorn-engine.org | GPL-2.0 | the CPU core of the firmware emulator (`firmware/test/emu/ch32emu/`, which imports it as an unmodified library); installed with pip, hash-pinned (`test/emu/requirements.txt`), into a private virtual environment by `test/emu/run_emulator_smoke.sh`; not distributed |

**The WCH notice.** It is not an open-source licence: it permits use only with WCH microcontrollers. The firmware therefore keeps WCH code out of the image: the register header (`src/port_ch32x035/regs/ch32x035.h`) and the start-up code are the project's own, written from the reference manual, and `make regcheck` proves that the header matches WCH's for everything the firmware uses. The prebuilt `fsr_usb_ch32x035.bin/.hex/.elf` contain the project's MIT code, TinyUSB (MIT) and the toolchain's runtime libraries. WCH source files are downloaded by the build, never committed.

### Notices for the prebuilt firmware files

The prebuilt firmware files contain compiled code under these licences, whose conditions require the notices to accompany binary distributions:

**pico-sdk** (in `fsr_usb.uf2` / `fsr_usb.elf`):

```
Copyright 2020 (c) 2020 Raspberry Pi (Trading) Ltd.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following
   disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following
   disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products
   derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES,
INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF
THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

**TinyUSB** (in both boards' firmware; RP2040: © 2018 hathach (tinyusb.org); CH32X035: © 2012-2026 Ha Thach (tinyusb.org)):

```
The MIT License (MIT)

Copyright (c) 2012-2026, Ha Thach (tinyusb.org)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

**libgcc** (in both boards' firmware: integer division and bit-count helpers): GPL-3.0 with the GCC Runtime Library Exception 3.1, which places no conditions on firmware compiled with GCC.

**newlib-nano, CH32X035 firmware** (`fsr_usb_ch32x035.bin/.hex/.elf`). The link map lists exactly five newlib members, all from `newlib/libc/machine/riscv/` of newlib 4.5.0 (xPack RISC-V GCC 15.2.0-1): `memcpy` (`memcpy-asm.S`, © 2019 SiFive), `memmove` (`memmove.S`, © 2019 SiFive), `memset` (`memset.S`, © 2017 SiFive), `strcmp` (`strcmp.S`, © 2017 SiFive) and `strlen` (`strlen.c`, © 2017 SiFive). Each source file carries the notice below (checked at the `newlib-4.5.0` tag); the "FreeBSD License" it names is the 2-clause BSD licence, reproduced after it. (libgcc members: `__ctzsi2`, `__clz_tab`, `__udivdi3`, `__umoddi3`.)

```
Copyright (c) 2017, 2019  SiFive Inc. All rights reserved.

This copyrighted material is made available to anyone wishing to use,
modify, copy, or redistribute it subject to the terms and conditions
of the FreeBSD License.   This program is distributed in the hope that
it will be useful, but WITHOUT ANY WARRANTY expressed or implied,
including the implied warranties of MERCHANTABILITY or FITNESS FOR
A PARTICULAR PURPOSE.  A copy of this license is available at
http://www.opensource.org/licenses.
```

```
FreeBSD License (BSD-2-Clause), for the SiFive files above:

Copyright (c) 2017, 2019 SiFive Inc. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

**newlib, RP2040 firmware** (`fsr_usb.uf2` / `fsr_usb.elf`, Arm GNU Toolchain 14.2.rel1). The pico-sdk build links a larger part of newlib (about 70 members: string and memory functions, `strtol`/`sscanf`, `malloc`, stdio internals, locale and time-zone helpers), whose files fall under several of newlib's notices (Red Hat, University of California Berkeley, FreeBSD, Arm and others). Their full texts, as Arm ships them with that toolchain, are in [`licenses/newlib_arm-gnu-toolchain-14.2.rel1.txt`](licenses/newlib_arm-gnu-toolchain-14.2.rel1.txt).

## 5. Host package (`host/`)

No third-party code is vendored. The run-time dependencies are installed by pip: pyserial (BSD-3-Clause), matplotlib (optional, matplotlib licence, PSF-based), pyusb (optional `[flash]` extra, BSD-3-Clause), pytest (tests, MIT).

`host/fsr_hand/ch32isp.py` (the WCH USB bootloader client used by `fsr-hand flash`) is an independent implementation. Its docstring names where the protocol knowledge comes from: wagiminator's [MCU-Flash-Tools](https://github.com/wagiminator/MCU-Flash-Tools) `chprog.py` (MIT, © 2023 Stefan Wagner) and [ch32-rs/wchisp](https://github.com/ch32-rs/wchisp) (GPL-2.0), read only for protocol facts, plus the USB session logs published in wchisp issues #38, #43 and #68, which its tests replay. No code was copied from either tool.

`host/tests/data/rp2040js_stream.bin` and `host/tests/data/ch32emu_stream.bin` are captures of this project's own firmware output in the emulators.

`host/tests/data/wchisp_logged_sessions.txt` holds USB packet logs of real WCH ROM bootloader sessions with CH32X035 chips, copied without changes from the text of wchisp GitHub issues [#38](https://github.com/ch32-rs/wchisp/issues/38), [#43](https://github.com/ch32-rs/wchisp/issues/43) and [#68](https://github.com/ch32-rs/wchisp/issues/68), which their authors posted publicly under GitHub's terms of service. They are factual protocol traces (hex packets, chip IDs and the chips' factory unique IDs, no personal data), used as test vectors by `tests/test_ch32isp.py`. Each session in the file names its issue and date. The program and verify packets of the issue #68 session carry, XOR-encoded with that chip's ISP key, the compiled `blink` example of [ch32fun](https://github.com/cnlohr/ch32fun) (MIT licence, © CNLohr et al., see its [LICENSE](https://github.com/cnlohr/ch32fun/blob/master/LICENSE)); the file reproduces those 1024 bytes only as they appear in the log.

## 6. Mechanical: Pollen Robotics Amazing Hand (CC BY 4.0)

The mounting design measures and draws on Pollen Robotics' Amazing Hand CAD (https://github.com/pollen-robotics/AmazingHand, commit 3e82410): **mechanical design [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), code Apache-2.0**. Pollen's STEP/STL files are **not** stored in this repository; `fsr_usb_ch32x035/mechanical/scripts/export_hand_meshes.py` reads them from your own clone.

Files derived from that CAD, such as the hand silhouettes in `fsr_usb_ch32x035/mechanical/mounting_sketch.svg/.png` and any printed part shaped to fit the hand's shell, must credit: *"Based on the Amazing Hand by Pollen Robotics, https://github.com/pollen-robotics/AmazingHand, licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); changes were made"*. The licence link is part of the required notice (CC BY 4.0 §3(a)(1)(C)). CC BY 4.0 allows the derived files to be published under MIT as long as that attribution stays.

The SO-ARM100 repository (https://github.com/TheRobotStudio/SO-ARM100, Apache-2.0) was used for measurements (wrist-camera hole pattern) and, through its SO-101 URDF meshes, for the wrist-clearance checks and as context in the renders; none of its files is stored here.
`mounting_sketch.svg/.png` carry this attribution in their footer.
Printable and CAD files in `fsr_usb_ch32x035/mechanical/` and what they owe to it (checked 2026-11-30):

| File | Derived from the Amazing Hand CAD? | Attribution |
|---|---|---|
| `fsr_saddle_original.stl/.step`, `fsr_saddle_enhanced.stl/.step` | yes: the underside is computed from `R-Top_Shell` (main @ 3e82410, and branch `Amazing-Hand-Enhanced` @ 31bfc54), the pegs follow its screw wells | in the STEP `FILE_DESCRIPTION` (with the licence link), the STL header (80 bytes: name and licence only) and `mechanical/README.md` |
| `assembly/fsr_mount_*_handframe.step` | contains the saddle (and the populated board, whose KiCad 3D models are CC BY-SA 4.0, §1) | STEP `FILE_DESCRIPTION`, `mechanical/README.md` |
| `camera_bracket_32mm_25deg.stl/.step`, `camera_bracket_32mm_45deg.stl/.step` | no (own geometry; only their position comes from the hand frame) | MIT, none needed |
| `docs/media/mechanical/*` (renders, turntable) | they show Pollen's hand and the SO-101 wrist | in the image captions wherever they are shown (`mechanical/README.md`, the board README, the hardware and repository READMEs, `docs/decisions.md`, `docs/fsr_wiring.md`), with the licence link |

The scripts in `mechanical/src/` fetch Pollen's STEP files and the SO-ARM100 URDF (Apache-2.0, https://github.com/TheRobotStudio/SO-ARM100 @ 141aea7) with `fetch_cad.sh` at pinned commits; none of those files is committed.

## 7. Documents and figures

- The WCH datasheet, reference manual and evaluation-board schematics/KiCad files are © WCH. They are git-ignored in `docs/ch32x035/` and linked by their official URLs in [docs/ch32x035_evaluation.md](docs/ch32x035_evaluation.md). Do not commit them.
- All figures in `docs/media/` are generated by this project's scripts in `docs/media/src/` (MIT). The FSR curve uses values digitized from Interlink's FSR 400 Series Data Sheet (PDS-10004-C), cited in the figure and in `fsr400_data.py`; the datasheet itself is not stored here.
- The board renders, the turntable, `schematic.svg/.png` and `board.stl` in `docs/media/board/` are generated from the board design by `render_board.sh` (kicad-cli). They contain KiCad library data (3D models, symbol graphics), which KiCad's library exception (§1) allows in files generated from a design.
- The terminal recordings `docs/media/data/fsr_hand_*.gif` are drawn by `term_demo.py` with matplotlib's copy of DejaVu Sans Mono (Bitstream Vera / DejaVu licence, which allows this); the font file itself is not stored here.
- Online viewers linked from the READMEs (3dviewer.net, KiCanvas) are third-party services; they load the files from this repository and are not part of it.
- Product names (Interlink, FSR, JST, WCH, Raspberry Pi, STM32, ESP32, Pollen Robotics, Amazing Hand, SO-101) are trademarks of their owners and are used only to identify the parts.
