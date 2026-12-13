# Camera arm USB controller · Rev D

**[Camera Rev E · power review and renders](../rev_e/README.md)** · [12 V budget](../rev_e/sim/README.md) · [Temperature study](../rev_e/sim/thermal.md) · [Ranked costs](../rev_e/sourcing/budget.md)

**Hold fabrication for the two red S2000ML servos.** Rev C and D supply 6 V. Rev E uses separate 6.99 V converters and buffered PWM. Simultaneous peak current, braking voltage and temperature still need measurement before any full-torque claim. The 12 V adapter is rated for 5 A total.

**Cost prototype for the two red S2000ML servos.** Two assembled boards are estimated at **$57.42 before shipping**, $6.84 below [Rev C](../README.md). The WCH chip provides native USB, two hardware PWM channels, eight switch inputs, two relay outputs, a status LED and a power monitor. It needs no external PWM chip, USB bridge or separate programmer.

[Cost by part](sourcing/budget.md#cost-by-component-for-two-assemblies) · [Schematic PDF](design/production/schematic.pdf) · [KiCad board](design/cam_io.kicad_pcb) · [STEP assembly](design/production/cam_io.step) · [USB updater](update/README.md) · [Factory review](sourcing/README.md)

| USB-C and BOOT | 12 V entry and relay outputs |
|:---:|:---:|
| [![Assembled Rev D from the USB edge](media/assembled.png)](media/assembled.png) | [![Assembled Rev D with barrel jack and two terminal blocks](media/ports.png)](media/ports.png) |
| [![Top view with all components](media/top.png)](media/top.png) | [![Bottom with wiring legend](media/back.png)](media/back.png) |

**Order on hold for J1 confirmation.** The new socket has four 1.35 mm shell tabs on a 1.60 mm board. Before payment, JLCPCB must confirm it can solder and inspect all four recessed tabs. The [assembly note](sourcing/order-note.txt) includes this question. The [prototype package](design/production/cam_io_D_JLCPCB.zip) is for factory review. No board has been built or physically qualified. Keep the two revisions' fabrication files and firmware separate.

## Cost decisions

| Part | Rev C | Rev D | Savings per board before assembly |
|---|---:|---:|---:|
| MCU | STM32F072C8T6 · $2.7560 | [CH32X035G8R6](https://jlcpcb.com/partdetail/WCH_Jiangsu_Qin_Heng-CH32X035G8R6/C49118551) · $0.5408 | $2.2152 |
| Vertical USB-C | GCT USB4145 · $1.3135 | [HRO TYPE-C-31-D-06A](https://jlcpcb.com/partdetail/Korean_HropartsElec-Type_C/C22464422) · $0.2301 | $1.0834 |

The two-assembly bill includes $17.52 in parts, $15.35 in Extended feeders and $24.55 in fabrication and remaining assembly charges. The [35-code catalog snapshot](sourcing/catalog.json) shows Economic eligibility at the recorded stock levels. Five finished boards are estimated at $77.54. See [delivery to Switzerland](sourcing/README.md#switzerland) for freight, discount and exchange-rate sensitivity. The [connector comparison](sourcing/README.md#why-this-usb-c-part) explains why the lowest sticker prices did not win.

## Wiring and updates

The mounting pattern, headers, relays, fuse protection, reverse-polarity circuit and two separate servo regulators follow Rev C. See the [connector map](../README.md#what-plugs-in), [A4 mounting template](media/mounting.svg) and [mechanical clearance report](design/production/fit.txt). J1 is now at X 31.5, Y 5.6 mm measured from the lower left. Its body rises 6.8 mm above the PCB. Secure the cable independently of the socket.

* J1 powers logic from USB. J2 takes regulated 12 V, center positive, up to 5 A, through a 5.5 × 2.1 mm plug. Turn the adapter off before connecting. Insulate Q1's live tab. Grounds are shared.
* J5 and J6 each have ground, their own 6 V supply and buffered PWM in that order. Keep the supplies separate. J3 and J4 switch powered 12 V DC for resistive loads up to 0.5 A each. Disconnecting USB can leave both servo rails live.
* The eight optional inputs accept a dry contact across G and S. For the [measured changeover switch](../BRINGUP.md#measured-switch-cable), use white on S, black on G and insulate red separately for normally closed operation. Check every cable. Enable only the switches fitted and test that unplugging one trips the configured channel.

**Routine updates are designed to run without pressing a button.** With a working application, the [Linux updater](update/README.md) stops motion, asks the MCU to enter its built-in USB loader, checks the paired device, writes and verifies the image, then checks that the same board returns idle. After initial pairing the intended command from this directory is `./update/update-remote.sh pi@picker-pi`. Use the actual SSH destination. The [firmware](firmware/README.md) uses the existing [CAM1 protocol](../firmware/README.md#wire-protocol-cam1).

For first installation hold BOOT while attaching USB and release it for programming. Leave SW1 accessible. If power is lost mid-write or the application cannot run, manual BOOT entry may be needed. There is no reset button, external programmer requirement or automatic rollback. The real chip's ROM and hands-free return to the application remain untested.

## Evidence and limits

| Check | Result |
|---|---|
| [KiCad ERC](design/erc.txt) and [DRC](design/drc.txt) | Zero violations, open pins or schematic mismatches reported. No waivers. |
| [Manufacturing review](design/production/artwork-audit.txt) | Independent Gerber and drill reconstruction found no opens or shorts on 87 nets. Both USB orientations, four shell slots, two locators, paste and mask checks passed. |
| [Catalog and placement](sourcing/README.md) | 126 placements and 338 schematic pins reconciled. All nominal component bodies clear the edge by at least 2.69 mm. |
| [USB routing](fields/README.md) | 89.4 and 90.0 Ω means on the two main sections. Short high-impedance necks and the rear crossover still need a cable test. |
| [Power, GPIO and heat](sim/README.md) | Twelve interface simulations plus new DC and thermal extractions. At 30 °C, sustained 1.5 A per servo with both lights on can exceed the regulator limit under adverse cooling or losses. |
| [Firmware](firmware/README.md) and [updater](update/README.md) | Native controller and USB tests, RISC-V image execution, failed boot-mode readbacks, simulated USB transfers and SSH staging exercised. Hardware verification is outstanding. |

## First article

1. Complete the [assembly review](sourcing/README.md#before-payment). Inspect both connector rows, anchors, polarity and rail isolation with power disconnected.
2. Leave 12 V, servos and loads disconnected. Follow the [Rev D first installation](update/README.md#first-installation-on-an-isolated-board). Check both plug orientations, two successive hands-free updates, an interrupted transfer and BOOT recovery. Confirm disabled PWM and relays on a scope throughout reset and programming.
3. Test all eight inputs, watch the power monitor and check stopping on switch trips, host silence and link loss. Scope the 50 Hz pulses and actual widths. Keep mechanical limits inside the measured range.
4. Follow the shared [controlled 12 V tests](../BRINGUP.md#2-controlled-12-v-tests) with dummy loads. Measure each rail, startup, hot relay pickup and temperature at progressively higher loads. Keep airflow across both faces. Do not assume 1.5 A per servo continuously is qualified. Perform [motion checks](../BRINGUP.md#3-motion-and-acceptance) with one unloaded servo first.

## Reproduce the checks

Use the full repository. The [KiCad project](design/cam_io.kicad_pro) reuses common STEP models, controller code and power analysis from the previous designs. The [board generator](design/scripts/layout.py) and [schematic source](design/scripts/design.py) are specific to Rev D. Use KiCad CLI 10.0.6, FreeCAD's Python module, ngspice, uv and the [firmware build tools](firmware/README.md#build-and-test). Set `FREECAD_LIB` and `FREECAD_PYTHON` for local installations.

```sh
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install shapely==2.2.0 gerbonara==1.6.3 cairosvg
bash design/scripts/verify.sh
(cd firmware && uv run --no-project --python 3.12 --with unicorn==2.1.4 python tests/execute.py)
```

The verifier rechecks saved fabrication files, placement, DRC, ERC, STEP, ngspice, simulation provenance, firmware and updater. It makes no connection to a physical board. To regenerate CAD in a clean worktree run `bash scripts/sch.sh`, `bash scripts/pcb.sh --route`, `bash scripts/export.sh` and `python3 scripts/package.py > production/artwork-audit.txt` from `design/`. Review changes to the [plugging map](sourcing/via_map.py), rerun the FreeCAD fit report, [fields](fields/README.md#repeat-after-changing-copper) and [thermal runs](sim/README.md#repeat), then regenerate the renders with `bash scripts/render.sh`.
