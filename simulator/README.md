# Raspberry harvest simulator

Drive an SO-101 arm and a four-finger Amazing Hand through a procedural raspberry row on a wheeled rover (`LeRover-4WD`) or a quadruped (`AgriPup-Q12`). The browser runs the Three.js scene and Rapier physics locally with flexible multi-segment canes, viscoelastic berries, 3D turbulent wind gusts, and hardware-realistic sensor profiles. External LLM pilots can drive from the three onboard cameras through the recording proxy and MCP server.

> **Quick links:** [Physics & engine showcase](#physics--engine-showcase) · [Run locally](#run-locally) · [Cameras, proxy & sensor profiles](proxy/README.md) · [Neural renderer](neural-server/README.md) · [Back to picker root README](../README.md)

## Physics & engine showcase

All four showcase clips below were recorded on the engine's deterministic capture clock (**true 1.00× simulation speed**, 30 fps, WebGL 2 with AgX tone mapping, GTAO, and background depth of field). **Click any animation to open the full 960×540 30 fps MP4.**

| Tactile hand play, berry slip-off & cane flex | 3D wind-field gusts & foliage rebound |
| :---: | :---: |
| [![Amazing Hand nudging berries, picking a ripe raspberry off its white receptacle, and flexing an arching cane](media/hand-play-and-flex.gif)](media/hand-play-and-flex.mp4)<br/><sub>Index-finger cluster poke, compliant ripe pick revealing the white conical receptacle, and unripe-berry tug bending the cane 5.4 cm before elastic rebound ([MP4, 12.3 s](media/hand-play-and-flex.mp4)).</sub> | [![Lush raspberry hedgerow swaying in rolling simulated wind gusts](media/wind-simulation.gif)](media/wind-simulation.mp4)<br/><sub>Smooth wind sweep (`0.2 → 8.0 → 0.25 m/s`): up to 38 cm coherent cane bending, fluttering leaves, and pendulum-swaying clusters ([MP4, 11.5 s](media/wind-simulation.mp4)).</sub> |

| Multi-row farm field & quadruped harvest | Wheeled rover approach & harvest bin physics |
| :---: | :---: |
| [![Wide view of the sunlit raspberry farm with the quadruped walking down the row to harvest](media/field-and-engine.gif)](media/field-and-engine.mp4)<br/><sub>Procedural multi-row trellises, rolling countryside, sky dome, and the AgriPup-Q12 trotting down the grass aisle to bin a berry ([MP4, 9.8 s](media/field-and-engine.mp4)).</sub> | [![LeRover-4WD rolling into the row, picking berries into the rear harvest crate, and driving forward](media/rover-and-bin-harvest.gif)](media/rover-and-bin-harvest.mp4)<br/><sub>LeRover-4WD rolling in, picking a ripe crimson berry into the EVA-lined harvest crate (2 binned total, crisp foam seating with zero sink or spill), and rolling down the row ([MP4, 9.8 s](media/rover-and-bin-harvest.mp4)).</sub> |

Also available: the earlier 17-second `AutonomousDemo x2` capture ([`rover-harvest.mp4`](media/rover-harvest.mp4)). To re-shoot all four showcase clips locally (requires Chromium + `ffmpeg`), run `node tests/record_showcase.mjs` from `simulator/`.

## Run locally

From the repository root, with Node.js 22.12 or newer and a WebGL 2 browser, run

```sh
cd simulator
npm ci
npm run dev
```

Open the local URL Vite prints. Under the harness controls, select **Run Demo Policy** to watch a harvest. The rover and quadruped have different reach and bin positions.

To type-check the simulator, build the static app and test the sensor profiles, run

```sh
npm run typecheck
npm run build
node tests/sensor_profile_unit.mjs
```

## Cameras, sensors and recordings

The proxy records camera frames, actions and simulated time for replay. The default `full` profile exposes simulated contact and load telemetry. Select `--sensor-profile realistic` (or `realistic-registers`) for a pilot with hardware-realistic observations: relative arm moves anchor solely on encoder/IK state and apply command-derived reply latency padding (`--arm-latency-floor-ms`), eliminating the contact-leak channel (`0.00–0.03 mm` target shift and `≤ 2 ms` timing difference between free space and shallow rim contact) while keeping physical motion identical across profiles (`41/41` sensor profile unit tests passing). Record with the same engine and profile when comparing pilots. [Proxy setup and sensor profiles](proxy/README.md)

The neural image filter runs in a separate optional Python service. [Neural renderer setup](neural-server/README.md)

## Release measurements

The integrated December 2026 physics release ran the full 188-case comparison gate, 20 paired adversarial contact probes, zero-contention paired CPU benchmarks, and live RTX 3070 GPU sensor-leak and showcase checks against the baseline engine:

- **188-case physics gate:** **1,941 PASS** (`+240` vs baseline), reducing all **60/60** inherited hard-gate failures (`58/58` cluster twig length-ratio checks and both click-to-pick cluster targets `bush_0_c39` and `bush_0_c44`) to **0**.
- **Moving-bin containment:** `≤ 0.80 mm` net EVA foam penetration (down from `12.27–16.10 mm`), `≤ 0.81 mm` berry-to-berry overlap, and **0** spilled berries across all 24-berry moving rover/quadruped bin rides and 48-berry pour tests (`nearMiss` and `throw` probes remain 100% bit-identical to baseline).
- **Cluster twig & canopy physics:** Inextensible 2-link PBD cluster twigs (`58/58` length ratio `[1.000, 1.000]`) cut index-finger twig overlap from `13.76 mm` (`55` frames) to `5.63 mm` (`1` frame) and eliminated spurious unripe knock-offs (`4 → 0` on six-pick lush runs).
- **Sensor realism & zero contact leaks:** `41/41` unit tests pass (`node tests/sensor_profile_unit.mjs`); live GPU `sensor_leak_audit.mjs` reports `0` forbidden keys, `0.00–0.03 mm` target shift, and `≤ 2 ms` reply-timing delta across free-space vs shallow rim contact; `sensor_golden_full.mjs` confirms byte-identical `--sensor-profile full` parity.

| Measurement | Baseline engine | Integrated release |
| --- | ---: | ---: |
| 188-case gate passing metrics | 1,701 | **1,941** (`+240`) |
| Inherited hard-gate failures (`h.*`: twigs + click-to-pick) | 60 | **0** |
| Moving-bin net foam penetration (`binRide`, 24 berries) | 12.27–16.10 mm | **0.61–0.80 mm** (`0` spills) |
| Cluster twig finger penetration (`demoCap:q42l`) | 13.76 mm (`55` f) | **5.63 mm** (`1` f) |
| Six-pick rover re-grasp, max held/loose berry overlap | 4.94 mm | **4.68 mm** (`0` f > 5 mm) |
| Maximum plant pose error in older replay fixture (`trace_01`) | 10.33 mm | **0.92 mm** |
| Relative-arm-move contact leak (`realistic`, free vs rim) | 1.65–1.85 mm | **0.00–0.03 mm / ≤ 2 ms** |
| Paired CPU frame cost (idle / gusty / median / crowded pile) | 1.00× | **0.745× – 0.974×** (all faster) |

Live NVIDIA RTX 3070 GPU verification confirmed `0` console/page/WebGL errors across smoke tests, 24-berry moving bin rides (`24/24` retained, `0` spills), and all four `30.00 Hz` (`1.00×`) showcase clips above.

## Physics limits

Use the simulator to compare policies, sensor ablations, and camera views. While moving-bin containment, inextensible cluster twigs, on-demand cluster click-to-pick, and encoder-anchored realistic arm moves are all verified in simulation, real-world grasp-force thresholds, bruising limits, and optical surface properties still require validation on physical fruit and hardware.

The robot models retain their upstream licences. [CAD credits and licences](licenses/README.md)
