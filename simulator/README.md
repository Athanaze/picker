# Raspberry harvest simulator

Drive an SO-101 arm and a four-finger Amazing Hand through a raspberry row on a wheeled rover or a quadruped. The browser runs the Three.js scene and Rapier physics locally. The built-in demo can harvest with both platforms. External pilots can use the three onboard cameras and the recording proxy.

[![Rover gripping a raspberry in the simulated canopy](media/rover-harvest.jpg)](media/rover-harvest.mp4)

[Watch the 17-second rover harvest at simulation speed (MP4)](media/rover-harvest.mp4). The built-in policy ran two pick cycles (`AutonomousDemo x2`) and binned three berries, because one grasp caught two adjacent berries together.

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
