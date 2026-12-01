# Raspberry harvest simulator

Drive an SO-101 arm and a four-finger Amazing Hand through a procedural raspberry row on a wheeled rover (`LeRover-4WD`) or a quadruped (`AgriPup-Q12`). The browser runs the Three.js scene and Rapier physics locally with flexible multi-segment canes, viscoelastic berries, 3D turbulent wind gusts, and hardware-realistic sensor profiles. External LLM pilots can drive from the three onboard cameras through the recording proxy and MCP server.

> **Quick links:** [Physics & engine showcase](#physics--engine-showcase) · [Run locally](#run-locally) · [Cameras, proxy & sensor profiles](proxy/README.md) · [Neural renderer](neural-server/README.md) · [Back to picker root README](../README.md)

## Physics & engine showcase

All four showcase clips below were recorded on the engine's deterministic capture clock (**true 1.00× simulation speed**, 30 fps, WebGL 2 with AgX tone mapping, GTAO, and background depth of field). **Click any animation to open the full 960×540 30 fps MP4.**

| Tactile hand play, berry slip-off & cane flex | 3D wind-field gusts & foliage rebound |
| :---: | :---: |
| [![Amazing Hand nudging berries, picking a ripe raspberry off its white receptacle, and flexing an arching cane](media/hand-play-and-flex.gif)](media/hand-play-and-flex.mp4)<br/><sub>Index-finger cluster poke, compliant ripe pick revealing the white conical receptacle, and unripe-berry tug bending the cane 5.4 cm before elastic rebound ([MP4, 12.3 s](media/hand-play-and-flex.mp4)).</sub> | [![Lush raspberry hedgerow swaying in rolling simulated wind gusts](media/wind-simulation.gif)](media/wind-simulation.mp4)<br/><sub>Smooth wind sweep (`0.2 → 8.0 → 0.25 m/s`): up to 29 cm coherent cane bending, fluttering leaves, and pendulum-swaying clusters ([MP4, 11.5 s](media/wind-simulation.mp4)).</sub> |

| Multi-row farm field & quadruped harvest | Wheeled rover approach & harvest bin physics |
| :---: | :---: |
| [![Wide view of the sunlit raspberry farm with the quadruped walking down the row to harvest](media/field-and-engine.gif)](media/field-and-engine.mp4)<br/><sub>Procedural multi-row trellises, rolling countryside, sky dome, and the AgriPup-Q12 trotting down the grass aisle to bin a berry ([MP4, 9.8 s](media/field-and-engine.mp4)).</sub> | [![LeRover-4WD rolling into the row, picking berries into the rear harvest crate, and driving forward](media/rover-and-bin-harvest.gif)](media/rover-and-bin-harvest.mp4)<br/><sub>LeRover-4WD rolling in, grasping two adjacent crimson berries into the EVA-lined harvest crate (3 binned total), and rolling down the row ([MP4, 9.8 s](media/rover-and-bin-harvest.mp4)).</sub> |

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

The proxy records camera frames, actions and simulated time for replay. The default `full` profile exposes simulated contact and load telemetry. Select `--sensor-profile realistic` for a pilot with restricted sensor observations. In this release, tool response timing and the target reported after a relative arm move can still reveal light contact. Record with the same engine and profile when comparing pilots. [Proxy setup and sensor profiles](proxy/README.md)

The neural image filter runs in a separate optional Python service. [Neural renderer setup](neural-server/README.md)

## Release measurements

The December 2026 release ran 188 comparison cases against the previous engine. The 60 failed measurements had identical values in both engines. Fifty-eight measure twig stretching or compression, and two measure whether a specific cluster berry reaches the bin.

| Measurement | Previous engine | This release |
| --- | ---: | ---: |
| Maximum plant pose error in the older replay fixture | 10.33 mm | 0.92 mm |
| Six-pick rover re-grasp, maximum held/loose berry overlap | 4.94 mm | 4.94 mm |
| Overall frame CPU time, median of three paired release/baseline ratios | 1.00× | 0.79× |
| Crowded-pile frame CPU time, same paired comparison | 1.00× | 0.96× |

The NVIDIA RTX 3070 browser checks binned three berries in the rover demo and two in the quadruped demo. The moving-bin test retained 24 of 24 berries.

## Physics limits

The engine reproduces the original loose-berry behavior. A crowded moving bin can let fruit penetrate its floor, and neighboring fruit can overlap during a grasp. The 188-case release comparison also tracks inherited twig stretching and two unsuccessful click-to-pick scenarios. Use the simulator to compare policies and camera views. Physical grasp-force limits require measurements on fruit and hardware.

The robot models retain their upstream licences. [CAD credits and licences](licenses/README.md)
