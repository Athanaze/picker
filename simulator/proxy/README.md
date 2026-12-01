# Recording Proxy Gateway, MCP Server & Trace Tooling

This directory provides the **zero-cheating Vision-Only Robotic Control Harness** and **Timed Trace Recorder** for the Three.js + Rapier3D Raspberry-Harvesting Robotics Simulator.

An external Vision-LLM pilot controls the robot **strictly via onboard optical camera PNGs (`wrist`, `mast`, `front`) and realistic hardware proprioception** — ground-truth berry 3D coordinates and oracle IDs are never exposed. Every tool call, visual reasoning note, captured optical image, wall-clock LLM think gap, and continuous ~8 Hz 3D scene keyframe is recorded into `public/traces/<traceId>/trace.json` for faithful **Read-Only Trace Replay** inside the simulator UI.

---

## Components

| File | Role |
| :--- | :--- |
| `proxy/sim-runner.mjs` | Boots a dedicated headless Vite dev server + Chromium WebGL2 simulator instance on `--sim-port <port>`. |
| `proxy/proxy-server.mjs` | HTTP Recording Proxy Gateway enforcing the zero-cheat sensor firewall, saving PNG optical frames, draining 3D keyframes, and atomically persisting `trace.json` + `public/traces/index.json`. |
| `proxy/mcp-server.mjs` | Standard MCP JSON-RPC 2.0 server over stdio exposing all **11 robotic harness tools** and forwarding calls to `proxy-server.mjs`. |
| `proxy/robot-cli.mjs` | Ergonomic CLI client (`spec`, `health`, `start`, `tool`, `stop`, `list`, `inspect`, `delete`) for agents and humans. |
| `proxy/tools-spec.mjs` | Shared schema & hardware/coordinate-frame specification for the 11 MCP tools (incl. rigid-contact semantics and the bin-drop playbook). |
| `proxy/oracle-firewall.mjs` | Shared zero-cheat firewall: forbidden oracle keys, recursive stripper, and the pilot-safe trace redaction used by the proxy's `/traces` endpoints and `robot-cli list/inspect` (also strips `event.truth`). |
| `proxy/sensor-profile.mjs` | Opt-in hardware-realistic sensor profiles (`--sensor-profile`, `--extra-sensors`): servo quantisation, position-only settle/stall, VL53L1X cone ToF, drifting odometry, IMU, servo registers, add-ons, seeded noise. See [Sensor profiles](#sensor-profiles-what-the-pilot-sees). |
| `proxy/png-decode.mjs` | Dependency-free PNG decoder (node:zlib) for the wrist depth map the ToF model reads. |

---

## Quickstart

### 1. Start a Headless Simulator + Recording Proxy Pair

Terminal 1 — headless simulator on port `5180` (defaults to fast `640×400` viewport with main-viewport `PostFX` disabled while keeping all 3 onboard `512×384` optical cameras and 120 Hz physics 100% lossless):
```bash
node proxy/sim-runner.mjs --sim-port 5180
# Waits until physicsReady && arm.cadLoaded, then prints:
# [sim-runner] READY simPort=5180 url=http://127.0.0.1:5180 cdpPort=9580 viewport=640x400 postFx=off ...
```
The headless Chromium CDP port defaults to `9200 + (simPort % 800)` (e.g. `5180 -> 9580`, `5181 -> 9581`); override with `--cdp-port <port>` or `$CDP_PORT`.

Runner options that matter for recordings:
- **Frozen dev server (default):** the runner serves the page through `proxy/vite-frozen.mjs` (Vite with HMR and the file watcher **off**), so editing `src/` while a pilot records can never hot-reload / reset that pilot's scene. Code changes reach a pilot only when its runner is restarted. `--live-reload` (or `SIM_LIVE_RELOAD=1`) restores the plain Vite CLI for development. The browser test scripts (`tests/audit_rigid_penetration.mjs`, `tests/record_physics_video.mjs`) use the same frozen server.
- **Frame pacing:** `--pacing pilot` (default) runs physics at a fixed 60 Hz (1/60 s steps, sim time = wall time), renders the unused main viewport at 2 Hz (`--main-view-hz <n>` to change) and hides the HUD (`--show-hud` keeps it); optical camera captures (`observe`, rangefinder) always render fresh on demand. `--pacing interactive` keeps a 60 fps main view. With pilot pacing the `fps` in the READY line / snapshots is the main-view render rate (about 2), not the physics rate.
- **Pilot binding:** the runner's page registers on the sim bridge as the pilot page (`bridge=pilot`), so opening the same port in another browser tab to watch never hijacks the pilot's commands or recording.
- **Sim resets are detected:** if the page is reloaded mid-session (sim time going backwards, recorder found off), the proxy adds a `warning` to every following tool result and stores the trace with `status: "aborted"`, `discontinuous: true`.
- `POST /session/start` refuses an `id` whose trace dir already holds a trace or frames (HTTP 409) unless `overwrite: true` is passed (which clears the old frames).

Terminal 2 — Recording Proxy Gateway on port `8787`:
```bash
node proxy/proxy-server.mjs --port 8787 --sim-url http://127.0.0.1:5180
# [proxy-server] READY url=http://127.0.0.1:8787 simUrl=http://127.0.0.1:5180 ...
```

> **Parallel Pilots:** Run multiple independent sim + proxy pairs simultaneously on separate ports (e.g., `5180/8787`, `5181/8788`, `5182/8789`, `5183/8790`). On `POST /session/stop`, `proxy-server.mjs` synthesizes a true-to-life `1× Real-Time` playback timeline (preserving real wall-clock LLM `thinkGapMs` + physical sim execution durations) and runs `rebuildTraceIndex()` (scanning all `public/traces/*/trace.json` directories + atomic temp-file rename under lock) so concurrent pilots never clobber `public/traces/index.json`. Index entries are cached in `<tracesDir>/.index-cache.json` (keyed by trace.json mtime + size) and new traces are parsed before the lock is taken, so the lock is held for milliseconds; if the index update still fails, the stop reply carries a `warning` (the trace itself is saved and the session is closed).

---

### Hardware Sensors & Optics Reference (Zero-Cheat Proprioception)

This section describes the default `full` sensor profile (the historical, rich pilot view). For the opt-in
hardware-realistic view see [Sensor profiles](#sensor-profiles-what-the-pilot-sees).

Every tool response includes hardware-accurate proprioception with **zero oracle berry coordinates**:
- **`wristRangefinderM`**: Simulated VL53L1X center-spot ToF laser rangefinder co-aligned with the wrist camera (`0.03..1.50 m`, `±0.002 m` noise, `null` when facing sky/out-of-range).
- **`arm`**: `jointsRad`, `jointLoads`, `eePosRobotFrame`, `targetPosRobotFrame`, `trackingErrorM`, `isSettled`, `collisionStalled`, `inRigidContact`, `contactRole` (`"bin" | "base" | "ground" | "post" | "wire" | "pot" | "obstacle" | null`; a category only, never an obstacle id), `wristCamAxesRobotFrame`, and `eeOffsetInWristCam` (`{ forwardM, rightM, upM }` offset from the wrist lens to the Amazing Hand grasp pocket).
- **Rigid contact vs sliding vs stall** (arm tools return `isSettled`, `blockedByCollision`, `inRigidContact`, `contactRole`, optional `contactLink` = the robot's own colliding link):
  - `inRigidContact: true`: a rigid obstacle limited the arm/fingers this frame (touching at <= 1 mm). With `blockedByCollision: false` the arm is still **sliding** along it toward the target (e.g. lifting off the bin rim). Arm tools wait for settle at most 2.8 s of sim time (`move_arm_ik`), 2.6 s (`set_arm_joints`), or up to 0.8 s for a still-moving arm to finish plus 2.6 s for the nudge (`move_arm_delta` / `move_arm_camera_delta`): `isSettled: false` together with `inRigidContact: true` means the arm was still sliding when the call returned, so `observe` and re-issue the move (or nudge with `move_arm_delta`).
  - `blockedByCollision: true` (= `arm.collisionStalled`): **confirmed stall**: in contact AND no meaningful progress for >= 0.15 s of sim time. The move ended at the obstacle: back off (e.g. `move_arm_delta({ dy: 0.08 })` off the bin/chassis/ground, or retract from a post/wire), `observe`, re-plan. A `move_arm_delta` that starts in rigid contact (blocked or touching) and is longer than 2 cm starts from the measured tool point and follows a straight Cartesian line out in <= 1.5 cm waypoints: the next waypoint is commanded once the hand is within 6 mm of the current one or after 0.6 s, and the line stops at a confirmed stall (the base engine's back-off; `targetPosRobotFrame` / `targetRobotFrame` are the requested target). `move_arm_camera_delta` is always a single IK move. Measured after a bin-rim slam at speed 1 (`dy` sweep, both platforms): `dy` 0.04, 0.06, 0.08 and 0.15 (and 0.25 on the quadruped) lift (within 4 mm of) the full distance in 2.3-5.5 s of sim time; 0.10, 0.12, 0.20 and 0.30 (and 0.25 on the rover) end blocked after -1 to 26 mm, the hand having slid along the rim: lift again, or `move_arm_ik` straight to the hover above the bin centre. The hardware-realistic profiles use this same arm motion path (only pilot observations change; see "Residual channels" below).
  - Rigid obstacles: bin walls/rim/floor (`"bin"`), chassis, legs/wheels and camera mast (`"base"`), `"ground"`, trellis posts, crossbars & crossbar-end wire staples (`"post"`), **trellis guide wires** (`"wire"`, at y ~0.57 m and ~0.98 m, ~0.14 m in front of the posts), Focus Lab `"pot"`. Canes and leaves are soft.
- **`base`**: `mode`, `odometryPos`, `yawRad`, body posture, `isMoving`, `blockedByCollision`, `contactRole`. Base motion is collision-checked: when the carried arm/hand or the platform would hit a rigid obstacle, the base stops dead and `move_base` returns `blockedByCollision: true` + `contactRole` (+ `contactLink`, the robot/platform part that touched). It holds there until the next `move_base` that actually moves (non-zero `vx` / `yawRate`, `vy` on the quadruped, or a posture change). A zero-velocity call (or `durationMs` only) keeps the hold and returns the same block. The rover cannot strafe: its `vy` is ignored (the result carries a `note`) and does not release the hold. Touching is not blocking: the base keeps moving along or away from an obstacle while the motion does not push deeper (a hand resting on a guide wire slides along it as the base drives; the trot / suspension bob pauses meanwhile, legs keep stepping and wheels keep rolling, nothing skids). **Recovery:** if `contactLink` is a hand/arm part, move the arm off the obstacle first (`move_arm_delta` / retract), then drive; for a platform part (`platform_leg_*`, `platform_wheel_*`, chassis) back the base away (reverse / strafe away / turn away; a touching quadruped leg may slide up to ~3 cm while it is backed out). A back-off can itself be blocked (e.g. a turn that swings the rear into the bed): try another direction. Pull the arm out of the canopy before driving along the row.
- **Hand tools** (`set_hand_grasp`, `set_hand_fingers`): fingers stop on rigid obstacles (a wire, the bin rim). Their `blockedByCollision` / `inRigidContact` / `contactRole` / `contactLink` describe the **fingers only** (a finger stopped by a rigid obstacle; blocked = no finger progress for >= 0.15 s sim), so closing freely while the arm rests on the rim is not a blocked grasp. `armBlockedByCollision` / `armInRigidContact` / `armContactRole` carry the arm + hand state the arm tools report.
- **`trackingErrorM` / `isSettled`** are measured at the IK tool point (the anatomical grasp pocket the IK drives onto the target): settled = every joint within 0.014 rad of its target and the tool point within max(10 mm, `ikErrorM` + 6 mm) of a reachable target. `eePosRobotFrame` is the grasp-centre estimate, which with a closed hand sits up to ~11 mm from the tool point. `move_arm_delta` / `move_arm_camera_delta` are relative to the current IK target while the arm tracks it (zero or repeated deltas never creep).
- **`hand`**: 4-finger `flex`/`abduct`/`servoLoads`, `fingerContacts`, `maxFingerLoad`, `isHoldingObject`, `gripSqueezeForceN`.
  - `fingerContacts` / `fingers.*.contact`: the physical contact force on that finger is >= 0.08 N (low-passed over ~50 ms): a berry, a cane pressed against it, a rigid obstacle stopping it, or a loose fallen berry. It does not say what is touched; lightly brushing a flexible cane stays below the threshold, a finger pressed into a cane reads ~0.1-0.4 N.
  - `servoLoads` / `maxFingerLoad`: normalized SCS0009 load 0..1 = ~0.05-0.2 from posture and servo tracking effort + that finger's contact force (~0.24-0.34 per N); >= 0.92 while a rigid obstacle stops the finger. An empty closed hand reads ~0.2.
  - `gripSqueezeForceN`: force squeezing one berry between the thumb and the opposing fingers (min of the thumb's force and the index + middle + ring force on the same berry, low-passed). 0 when nothing is squeezed (empty close, one-sided push, a finger on a cane). A soft `harvest_cup` grasp (closure 0.84, compliance 0.88) squeezes ~0.3-0.7 N (measured 0.34-0.68 N).
  - `isHoldingObject`: a detached berry is carried in the hand, or a berry is squeezed between the thumb and an opposing finger with `gripSqueezeForceN` >= 0.1 N.
- **`harvestBin`**: Live `dropTargetRobotFrame` (raised drop targets: `[0.0, 0.580, 0.145]` on AgriPup-Q12 clearing the `0.5175 m` rim by `>= 3.5 cm`; `[0.0, 0.560, 0.145]` on LeRover-4WD clearing the `0.4975 m` rim by `>= 3.5 cm`) + scale load-cell `binnedCount` & `estimatedBinWeightG`.
- **Default Wrist Camera Optics**: `24 mm` (`64°` FOV), **`f/6.3`**, `focusDistanceM: 0.22 m`, macro autofocus clamped `[0.10..0.55 m]`.
- **Pilot-Verified Dusk Optics**: Enable wrist LED (`set_wrist_led({ on: true })`), keep **wrist `exposureEv` at `-0.2..0.0`** (avoid `+0.4..+0.65 EV` which overexposes close leaves under LED), and boost **mast `exposureEv` to `+0.6..+0.8`** (`f/4.0`) for clear workspace & HarvestBin visibility.

---

### 2. Record a Trace via `robot-cli.mjs`

```bash
# Read the full 11-tool hardware specification & coordinate system
node proxy/robot-cli.mjs spec

# Start a timed recording session (optional --plantation sparse|standard|lush|jungle)
node proxy/robot-cli.mjs start \
  --title "Golden Hour Quadruped Harvest" \
  --weather golden_hour \
  --platform quadruped \
  --plantation lush \
  --seed 42 \
  --pilot "Gemini 4 Neon" \
  --prompt "Visually locate and harvest ripe crimson raspberries into the rear HarvestBin."

# Capture fresh wrist/mast/front optical PNGs + hardware proprioception
node proxy/robot-cli.mjs tool observe

# Log visual reasoning directly into the trace timeline
node proxy/robot-cli.mjs tool record_thought '{"thought":"Spotted ripe crimson cluster right of center in wrist cam.","intent":"approach"}'

# Eye-in-hand camera-aligned visual servoing nudge
node proxy/robot-cli.mjs tool move_arm_camera_delta '{"forward_m":0.06,"right_m":0.02,"up_m":0.01,"speed":0.8}'

# True opposing-pad soft-body grasp with Amazing Hand (center berry <= 1.5 cm inside finger pocket;
# closure 0.82..0.88 + high compliance 0.85..0.92 gives ~8-10% elastic squish & zero bruising;
# stiff grasps with compliance < 0.35 permanently bruise or rupture drupelets!)
node proxy/robot-cli.mjs tool set_hand_grasp '{"preset":"harvest_cup","closure":0.84,"compliance":0.88}'

# Bin-drop playbook (read live harvestBin.dropTargetRobotFrame: [0.0, 0.580, 0.145] on AgriPup-Q12 /
# [0.0, 0.560, 0.145] on LeRover-4WD):
# 1. lift on the canopy side first until eePosRobotFrame.y >= dropY + 0.04 (never pan below the rim height)
node proxy/robot-cli.mjs tool move_arm_delta '{"dy":0.1}'
# 2. pan over the bin at that height, moderately (speed <= 0.8 so shoulder_pan cannot overshoot into the mast)
node proxy/robot-cli.mjs tool move_arm_ik '{"x":0.03,"y":0.66,"z":0.145,"pitch":-0.35,"speed":0.8}'
# 3. lower onto the live drop target; check isSettled === true && blockedByCollision === false
#    (if blocked: move_arm_delta {"dy":0.08} and repeat from step 2)
node proxy/robot-cli.mjs tool move_arm_ik '{"x":0.0,"y":0.58,"z":0.145,"pitch":-0.5}'
# 4. open and confirm harvestBin.binnedCount increased
node proxy/robot-cli.mjs tool set_hand_grasp '{"preset":"open"}'

# Stop recording, write trace.json + update public/traces/index.json
node proxy/robot-cli.mjs stop --summary "Harvested ripe berries cleanly with zero bruising."

# List, inspect, or delete saved traces (list/inspect are oracle-free by default)
node proxy/robot-cli.mjs list
node proxy/robot-cli.mjs inspect <traceId> [--json]
node proxy/robot-cli.mjs delete <traceId>
```

> **Oracle guard:** recorded keyframes contain the hidden ground truth of the scene (every berry pose/state, cane deformation, pick/bruise/quality stats); a trace recorded with the same seed would reveal exactly where the berries are. `list`, `inspect` and `inspect --json` (and the proxy's `GET /traces`, `GET /traces/<id>`) therefore return a redacted copy: robot pose/joint keyframes and the bin count only. The full data needs an explicit `--oracle` flag (or `ROBOT_CLI_ORACLE=1`; proxy: `?oracle=1`) and is for offline analysis only, never for pilots.

For parallel proxies, pass `--proxy http://127.0.0.1:8788` or export `ROBOT_PROXY_URL=http://127.0.0.1:8788`.

---

### 3. Connect Any MCP Client (`proxy/mcp-server.mjs`)

Configure your MCP host (Claude Desktop, Cursor, Gemini CLI, etc.) to launch:
```json
{
  "mcpServers": {
    "raspberry-harvest-robot": {
      "command": "node",
      "args": ["/absolute/path/to/picker/simulator/proxy/mcp-server.mjs"],
      "env": {
        "ROBOT_PROXY_URL": "http://127.0.0.1:8787"
      }
    }
  }
}
```

The MCP server exposes 11 tools over JSON-RPC 2.0 stdio (`initialize`, `tools/list`, `tools/call`):
1. `observe`
2. `move_arm_camera_delta`
3. `move_arm_delta`
4. `move_arm_ik`
5. `set_arm_joints`
6. `set_hand_grasp`
7. `set_hand_fingers`
8. `move_base`
9. `set_camera_optics`
10. `set_wrist_led`
11. `record_thought`

When `observe` runs via MCP, `mcp-server.mjs` returns both the JSON proprioception/paths and native MCP inline `image/png` blocks for every captured camera.

---

### 4. Replay Recorded Traces in the Simulator

Open the simulator in a browser (`npm run dev`, default `http://127.0.0.1:5173`) and click **`Replay Traces`** in the top bar:
- Traces saved to `public/traces/index.json` appear immediately (no rebuild needed).
- Scrub any timestamp, toggle **`1×`–`16×` speed**, or toggle **`Skip Think Gaps`** to inspect true wall-clock LLM visual-reasoning latency vs fast-forward robot motion while freely orbiting the 3D scene.
- Traces recorded with `proxy-server.mjs --traces-dir <dir>` (outside `public/traces`) load through the Replay **Load** button; for their captured camera tiles to show, start the dev server with that folder as an extra read-only trace root: `SIM_EXTRA_TRACES_DIRS=<dir> npm run dev` (several folders: `:`-separated). `public/traces/index.json` is never read from or written to those folders.

---

## Sensor profiles (what the pilot sees)

The simulator still simulates everything; the **proxy** decides what reaches the pilot. The physics never changes.

| Flag (proxy-server) | Meaning |
| :--- | :--- |
| `--sensor-profile full` | **Default.** The historical rich view, pilot replies and trace content byte-identical to the proxy without sensor profiles (contact flags, `isHoldingObject`, finger loads, bin count, centre-spot ToF, exact odometry, timing). Keeps the existing "cheating" traces comparable. |
| `--sensor-profile realistic` | What the planned hardware and a standard driver report, plus honest host-side derivations: servo positions and goals, position-only `isSettled` / `stoppedShort`, a VL53L1X cone rangefinder, relative drifting odometry, IMU posture. No contact, collision, touch, force, holding, load or bin sensing; no sim timing in replies. |
| `--sensor-profile realistic-registers` | `realistic` plus emulated Feetech servo registers a custom driver can read (no extra hardware): arm `servos.<joint>` `{ loadPermille, currentMa, speedRadS, temperatureC, voltageV, overload }`, hand `fingers.<f>.servos[2]` `{ loadPermille, overload }`. |
| `--extra-sensors a,b,...` | Add-ons for the realistic profiles (each is a part you could buy; ablations answer "is it worth it"): `bin-load-cell`, `bin-beam`, `fingertip-fsr`, `tof-vl53l4cd`, `tof-ideal`, `rover-motor-current`, `hand-supply-current`. `full` + add-ons is rejected (full already exposes every channel); `tof-ideal` + `tof-vl53l4cd` is rejected. |
| `--noise-seed <n>` | Seeds every sensor-noise draw. Default per session: `hash(seed, replicate)` with `replicate` (and optionally `noiseSeed`) from `POST /session/start` (`robot-cli start --replicate <n> [--noise-seed <n>]`). Calibration draws come from named streams, so replicate *i* gets the same calibration in every A/B arm, and enabling an add-on never shifts another sensor's draws. |
| `--tof-roi 27\|20\|15` | VL53L1X diagonal field of view (deg), default 27 (≈ ±9.6 deg per image axis). |
| `--hand-latency-floor-ms <n>` | Realistic only. Hand-tool replies take at least `n` ms of wall time (default 1600; 0 = off). The sim ends the "open" wait as soon as a released berry lands in the bin and the "close" wait when the fingers settle, so without the floor the reply latency reveals a held berry. |
| `--arm-latency-floor-ms <n>` | Realistic only. Arm-tool replies (`move_arm_delta`, `move_arm_camera_delta`, `move_arm_ik`, `set_arm_joints`) take at least `n` ms of wall time (default 1500; 0 = off), scaled by commanded distance and speed for `move_arm_delta > 2 cm` (capped at 3500 ms) so early stall exits and contact-started waypoint lines cannot be timed. |
| `--no-base-latency-pad` | Realistic only. By default a `move_base` reply takes at least the commanded `durationMs` + 300 ms, because the sim ends the wait the moment the base is blocked (no blocked flag would otherwise be needed to tell). |
| `--deny-trace-reads` | `GET /traces` and `GET /traces/<id>` return 403 (`robot-cli list` / `inspect` fail): use for A/B pilots that must not read earlier runs. |

Environment equivalents: `SENSOR_PROFILE`, `EXTRA_SENSORS`, `NOISE_SEED`, `DENY_TRACE_READS=1`. The profile is a proxy start-up
option only (a pilot calling `start` cannot switch to `full`).

```bash
# realistic arm of an A/B (own traces dir, no access to earlier traces)
node proxy/proxy-server.mjs --port 8790 --sim-url http://127.0.0.1:5183 \
  --sensor-profile realistic --traces-dir /data/ab_realistic --deny-trace-reads
node proxy/robot-cli.mjs --proxy http://127.0.0.1:8790 start --seed 42 --replicate 0 --weather overcast ...
# a hardware ablation: realistic + a $20 bin load cell
node proxy/proxy-server.mjs ... --sensor-profile realistic --extra-sensors bin-load-cell
```

### Realistic pilot view

Removed from `proprioception`, every `resultSummary` and the top-level reply: `jointLoads`, `collisionStalled`,
`inRigidContact`, `contactRole`, `contactLink`, `blockedByCollision` (arm, finger, base, top level), `arm*` contact
fields of hand tools, finger `servoLoads` / `contact`, `fingerContacts`, `maxFingerLoad`, `isHoldingObject`,
`gripSqueezeForceN`, `binnedCount`, `estimatedBinWeightG` (also in hand/base results and the stop reply),
`cameraMeta.effectiveFocusM`, and the timing fields `simTimeSec`, `timestampMs`, `simTimeStart`, `simTimeEnd`,
`durationMs`, `tStartMs`, `tEndMs` (the trace keeps them; `thinkGapMs` stays). `/health` hides the live keyframe count
and the stop reply its `keyframeCount` (keyframes are kept at 60 Hz while a berry falls). A second fence
(`stripRealisticFields`) strips these keys recursively from every realistic reply.

Kept: `targetPosRobotFrame`, `eePitchRad`, `eeRollRad`, `ikReachable`, `ikErrorM` / `reachable`, `wristLedOn`,
`hand.preset`, `hand.compliance`, `base.mode`, `base.isMoving`, `harvestBin.dropTargetRobotFrame`, camera optics
echoes and the `set_camera_optics` clamp `warnings` (a function of the request only; the autofocus note says
`focusDistanceM` is the stored manual value), images, camera width / height / format / bytes, the rover `note`.

| Field | Realistic model (hardware datasheet and empirical parameters in `proxy/sensor-profile.mjs`) |
| :--- | :--- |
| `arm.jointsRad` | STS3215 `Present_Position`: 4096 counts/turn, p = 0.1 of ±1 count |
| `arm.jointGoalRad`, `arm.jointErrorRad` (new) | commanded goal in counts; goal − present |
| `arm.isSettled` | position only: all joint errors ≤ 0.014 rad, all speeds ≤ 0.12 rad/s, tool point within max(10 mm, ikErrorM + 6 mm) of a reachable IK target. No contact input |
| `arm.stoppedShort` (new) | not settled and every joint speed ≤ 0.03 rad/s (blocked joints read 0 in the sim) |
| `arm.trackingErrorM` | model-space FK as before, 1 mm steps |
| `arm.eeOffsetInWristCam` | as before + per-episode calibration error N(0, 2 mm) per axis, clipped ±5 mm |
| `wristRangefinderM` + `wristRangefinderStatus` (new) | VL53L1X: photon-weighted mean over a square 27 deg-diagonal ROI of the wrist depth map (`/api/sim/cameras?ids=wrist&includeDepth=1`, 8-bit log-encoded, lens distortion inverted with the sim's wrist `distortionK1`, read at session start; 0 since the wrist image is rectified), weights exp(−θ²/2(6.75°)²)/d², short mode max 1.3 m. Bias N(0, 7 mm) clipped ±20 mm per episode, noise 1 mm + 0.5 %·d, 1 mm steps. Status `valid`; `sigmaFail` (weighted spread > 40 mm, value kept); `signalFail` (< 20 % of the cone returns, value null; midday_sun: p = 0.3 beyond 0.3 m); `minRangeClipped` (< 4 cm, + N(0, 10 mm)) |
| `hand.fingers.<f>.flex`, `abduct` | from the two SCS0009 positions (1024 counts / 300 deg, p = 0.3 of ±1 count): s0/s1 = (flex − 0.5)·1.45 ± abduct·0.65, quantised, mapped back |
| `hand.fingers.<f>.goalFlex`, `goalAbduct`, `flexError`, `stoppedShort` (new) | commanded goal; goal − present; either servo ≥ 8 deg (0.14 rad) from its goal while the finger moved ≤ 3 counts between the tool-end read and the readout (one sim frame) |
| hand-tool `resultSummary` | `preset`, `compliance`, `fingerStoppedShort`, `fingerFlexError`, `armStoppedShort` (+ add-on fields) |
| `base.odometryPos`, `base.yawRad` | dead reckoning from the session-start pose (origin [0, 0, 0], yaw 0, robot axes at start, 1 cm steps): per-episode scale error N(0, 3 %) rover / N(0, 5 %) quadruped, N(0, 1 %·Δs) noise (+ N(0, 2 %·Δs) lateral on the quadruped), heading drift 0.5 deg/min while driving + N(0, 0.2 deg) per move. A blocked drive still advances U(0.5, 1) (rover) / U(0.3, 1) (quadruped) × the commanded remainder (wheel slip / legs stepping). No flag |
| `base.bodyPitchRad`, `bodyRollRad`, `bodyHeightM` | per-episode bias N(0, 1 deg) + N(0, 0.3 deg) per read; quadruped height + N(0, 5 mm), rover height exact |
| `cameras.<id>.focusDistanceM` | with autofocus on: the last manual focus value (the AF depth is not reported) |

`realistic-registers` (est. models, documented in `sensor-profile.mjs`): arm `loadPermille` = 64 ‰/count × (goal − present) + the sim's gravity bias (lift / elbow / wrist flex; 0 on pan / roll) + N(0, 15 ‰); `currentMa` = 0.8 mA/‰ × |load| × (1 − |ω|/4.7), unsigned, 6.5 mA steps; speed in 50 steps/s; temperature 27 °C + 12 °C × |load| (τ = 90 s); voltage 7.4 V − sag; `overload` after |load| ≥ 80 % for ≥ 2 s of sim time, cleared by the next goal. Hand `loadPermille` = effort (40 ‰/count × error, capped at the compliance torque limit 1 − 0.75·compliance) + a per-servo mechanical preload U(±900 ‰) + N(0, 20 ‰); `overload` follows the effort. The SCS0009 has no current register.

| Add-on | Pilot fields | Model |
| :--- | :--- | :--- |
| `bin-load-cell` (HX711 + 5 kg TAL220B, ≈ $20) | `harvestBin.binWeightG`, `binWeightStable` (also in hand / base results) | tared at start; each binned berry N(4.6, 0.9) g clipped 2.7..6.3; W·cos(tilt) + N(0, 1.25 g) + U(±2.5 g) + creep 0.1 %/3 min; unstable while moving and for 1 s after a change. A single berry is only ~2σ above the noise (the spec's verdict: a 1 kg cell fits better) |
| `bin-beam` ($2.95) | `harvestBin.binBeamBreaks` | +1 per binned berry; p = 0.02 to miss one of two falling together |
| `fingertip-fsr` (4 × $3.95) | `hand.fingers.<f>.tipForceN`, `tipContact`; hand results `fingerTipContact` | sim finger contact force × (1 + N(0, 0.2)) per finger + N(0, 5 %), 0.05 N steps, contact ≥ 0.3 N, saturates at 10 N; any object, not "detached" |
| `tof-vl53l4cd` ($14.95) | replaces the ToF | 18 deg diagonal, max 0.55 m, bias N(0, 3 mm) clipped ±7 mm, noise 1 mm + 0.3 %, no minimum range |
| `tof-ideal` (ablation, D405-class) | replaces the ToF | the sim's centre-ray reading (±2 mm), status `valid` / `signalFail` |
| `rover-motor-current` | `base.motorCurrentMa[4]`, `lastMovePeakCurrentMa[4]`, `wheelStall` (rover only) | 10 mA steps; peak 180 + 520·v/0.55 + 200·ω/0.9 mA, stalled U(1.5, 2.2) A when the base was held ≥ 0.3 s; p = 0.02 of a 0 reading |
| `hand-supply-current` (INA219, $9.95) | `hand.supplyCurrentMa` | 25 mA + Σ 8 servos (12 mA + 650 mA × effort), 0.8 mA steps |

### Spec, MCP and robot-cli

`proxy/tools-spec.mjs` is ONE template: every sensor sentence is written `full ? <historical text> : <realistic text>`,
everything else (coordinate frame, playbooks, optics tips, tool schemas) is shared. `full` reproduces the historical
spec byte for byte. The proxy serves the active profile at `GET /spec` (`{ hardware, tools }`) and `GET /spec/profile`
(`{ sensorProfile, extraSensors, specHash, specTemplateHash, text, hardware, tools }`); `robot-cli spec [--json]` and
`mcp-server.mjs` (`initialize` instructions, `tools/list`) read it from the proxy, so a pilot always gets the
documentation of the fields it receives. `initialize` waits up to `$ROBOT_PROXY_WAIT_MS` (default 15000) for a proxy
that is still starting; only when none answers does it fall back to `$ROBOT_SENSOR_PROFILE` / `$ROBOT_EXTRA_SENSORS`
(default `full`, with a stderr warning). If a proxy answering later runs another profile, `mcp-server.mjs` sends
`notifications/tools/list_changed` (`tools/list` then returns the proxy's tools) and prepends the proxy's documentation
to the next tool result, once. `robot-cli spec --profile realistic [--extra-sensors a,b]` prints any profile
locally.

### Trace layout and stamps

- `event.proprioception` / `event.resultSummary` = exactly what the pilot saw.
- `event.truth` (realistic profiles only) = the full sanitized view at tool end (`proprioception`, the full-profile
  `resultSummary`, top-level `blockedByCollision` / `contactRole`) plus `readout` truth at the sensor-readout frame:
  `heldObject`, `isHoldingObject`, `fingerContacts`, `fingerContactForceN`, `gripSqueezeForceN`, arm / base contact,
  `binnedCount`, the centre-ray range, the ToF cone mean / spread / coverage, the true base pose, true focus distances,
  and the finger-motion values behind `stoppedShort`. `robot-cli list/inspect` and `GET /traces/<id>` strip `truth`
  unless `--oracle` / `?oracle=1`.
- `meta` gains `sensorProfile`, `extraSensors`, `noiseSeed` (null in `full`), `specHash` (this profile's generated spec),
  `engineHash` (sha256 of `src/`, `server/`, `proxy/` at proxy start) and `sensorConfig` `{ replicate, specTemplateHash,
  sensorModelVersion, tofRoiDiagDeg, handLatencyFloorMs, baseLatencyPad }`. Both A/B arms share `engineHash` and
  `specTemplateHash`. Index entries carry `sensorProfile` only when it is not `full`. These stamps are never sent to the
  pilot (the stop reply omits them).

### Tests

```bash
node tests/sensor_profile_unit.mjs                    # models, seeding, and full-profile contract checks (no sim)
# golden: full == a reference pre-sensor-profile proxy checkout (replies + trace + frames + sim request sequence)
node tests/sensor_golden_full.mjs --base-proxy-dir <path/to/reference/proxy> --sim-url http://127.0.0.1:<sim> \
  --tap-port <free> --base-port <free> --new-port <free>
# leak audit: empty grasp, real berry pick + bin drop, matched held/empty pairs, rigid stall, blocked base
node tests/sensor_leak_audit.mjs --sim-url http://127.0.0.1:<sim> --port <free> [--profile realistic-registers --extra-sensors ...]
```

### Residual channels (measured by `tests/sensor_leak_audit.mjs`) and known gaps

- **Arm reply latency and relative-move anchors:** `move_arm_delta` and `move_arm_camera_delta` anchor purely on encoder/IK state (whether any joint is `> 0.016 rad` from goal or the FK tool point is beyond `max(12 mm, ikErrorM + 6 mm)`) rather than hidden rigid-contact flags, while keeping physical motion identical across `full` and realistic profiles and preserving the straight 1.5 cm Cartesian waypoint back-off line when the arm starts in rigid contact or stopped short. Under realistic profiles, `--arm-latency-floor-ms` (default 1500 ms, scaled up to 3500 ms for `move_arm_delta > 2 cm`) pads arm replies as a pure function of the pilot's arguments (`sensor_leak_audit.mjs` measures `0.00–0.03 mm` target shift and `≤ 2 ms` timing delta between free space and shallow rim contact). As with hand/base padding, a sim running slower than real time can exceed the floor.
- Hand and base latency: padded (measured 1601–1607 ms for every hand call, berry or not, vs sim waits 0.37–0.77 s;
  blocked drives 2803 / 1804 ms vs free 2802 ms for the same commanded duration). A sim slower than real time can
  exceed the floor and re-open the channel.
- `stoppedShort` / `flexError` / the FK grasp-centre (`eePosRobotFrame`, `eeOffsetInWristCam`) do reveal "something
  between the pads" and "arm held back": that is what the servos of the real robot report.
- Not modelled (sim-side): joint calibration offsets, gravity sag, backlash, the overload torque
  drop, the load cell seeing the hand pressing on the bin, fixed-focus wide-angle cameras. `maxPenetrationM` is not in
  `truth` (no sim accessor exposes it per call). Trace files on disk and `?oracle=1` remain reachable to anything with
  shell or HTTP access: keep them out of the pilot's permissions.
