import {
  SCENE_LAYOUT,
  type BerryInfo,
  type HarnessTraceEntry,
  type OpticalCameraId,
  type SimController,
  type SimSnapshot,
  type ToolCallRecord,
  type Vec3Tuple,
} from '../types/sim';
import {
  computeArmBaseWorldPos,
  moveArmLinear,
  ToolExecutor,
  waitForArmSettle,
  waitSimSeconds,
} from './ToolExecutor';

export interface AutonomousDemoHooks {
  onTraceEntry: (entry: HarnessTraceEntry) => void;
  onStatus: (statusText: string, stepCount: number) => void;
}

/**
 * Speed multiplier for the canopy -> HarvestBin shoulder_pan slew. The STS3215 servo model
 * (RobotKinematics.stepJointAxis) overshoots once a joint exceeds 2*aLim/kp ~= 2.67 rad/s; speed 0.8 caps the
 * joint at 2.56 rad/s so the ~1.8 rad pan overshoots < 0.01 rad (speed 1.35 overshot 0.21 rad and swung the
 * hand knuckles into the -X camera mast).
 */
const BIN_PAN_SPEED = 0.8;
/** The hover point above the bin sits this far toward robot-right (+X, canopy side), away from the -X camera mast */
const BIN_HOVER_RIGHT_OFFSET_M = 0.03;
/**
 * Waypoint spacing for straight-line (MoveL) approach, detach pull and pre-lift moves. Every waypoint re-seeds IK
 * from the live joints, so the arm follows the line on its current elbow/wrist branch: a single joint-space
 * pre-lift could swing elbow_flex 0.82 -> -1.29 rad and dip the hand ~60 mm into the bin rim, and a joint-space
 * pull from a low berry could flip wrist_flex -1.0 -> +0.9 rad and sweep the fingers up through a trellis wire.
 */
const LINEAR_STEP_M = 0.03;
/**
 * Hand pitch at the canopy pre-lift point. Slightly tilted up keeps wrist_flex well inside its 1.85 rad limit
 * close to the arm base; at -0.05 the high pre-lift sat on the wrist limit and the IK path bowed downward.
 */
const PRE_LIFT_PITCH = 0.15;
/** Clear transit altitude above the bin drop target: grasp center ~14 cm above the raised rim while panning */
const TRANSIT_CLEAR_ABOVE_DROP_M = 0.08;
/**
 * Berries more than this far toward the bin (robot-frame +Z from the arm base) get a base re-alignment first,
 * so the detach pull and pre-lift never run beside or below the raised bin rim.
 */
const BIN_SIDE_REALIGN_DZ_M = 0.1;
/** Trellis guide wires hang this far above SCENE_LAYOUT.trellisWireHeights (FarmEnvironment wire capsules) */
const TRELLIS_WIRE_Y_OFFSET_M = 0.018;

/**
 * Clearance (m) the grasp centre keeps above the robot's own chassis top while it is within the chassis footprint:
 * the finger pads hang ~5 cm below the grasp centre, so a detach pull to deck height dragged hand_index_pad along
 * platform_chassis_deck (E2E-3).
 */
const CHASSIS_PULL_CLEARANCE_M = 0.075;
/** Footprint margin (m) around the chassis inside which the clearance applies (hand half-width + slack) */
const CHASSIS_FOOTPRINT_MARGIN_M = 0.1;

function r3(v: number): number {
  return Math.round(v * 1000) / 1000;
}

/**
 * Top y and world AABB (x/z) of the platform's own chassis bodies (deck, nose/tail/battery boxes), from the live
 * rigid obstacles; null without that API.
 */
function chassisTop(controller: SimController): { topY: number; minX: number; maxX: number; minZ: number; maxZ: number } | null {
  const prims = controller.getRigidObstacles?.();
  if (!prims) return null;
  let found = false;
  let topY = -Infinity;
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  for (const p of prims) {
    if (!p.id.startsWith('platform_') || p.kind !== 'box' || !p.center || !p.halfExtents) continue;
    if (!/(chassis|deck|nose|tail|battery|bumper|cam_box)/.test(p.id)) continue;
    const r = Math.hypot(p.halfExtents[0], p.halfExtents[2]);
    found = true;
    topY = Math.max(topY, p.center[1] + p.halfExtents[1]);
    minX = Math.min(minX, p.center[0] - r);
    maxX = Math.max(maxX, p.center[0] + r);
    minZ = Math.min(minZ, p.center[2] - r);
    maxZ = Math.max(maxZ, p.center[2] + r);
  }
  return found ? { topY, minX, maxX, minZ, maxZ } : null;
}

/**
 * Smallest robot-frame +X (toward the canopy) a detach pull may bring the grasp centre to: the wrist / camera pod sit
 * ~0.1 m behind it, and the camera mast + brace stand at robot x -0.10..-0.14 (a pull to x 0.06 grazed the brace)
 */
const PULL_MIN_ROBOT_X_M = 0.15;

/** World x/z of a pull target with its robot-frame X raised to at least PULL_MIN_ROBOT_X_M (rest unchanged) */
function keepPullOutboard(controller: SimController, x: number, z: number): [number, number] {
  const st = controller.getState();
  const yaw = st.base.yaw;
  const c = Math.cos(yaw);
  const s = Math.sin(yaw);
  const dx = x - st.base.position[0];
  const dz = z - st.base.position[2];
  // Robot frame: +X right (toward the hero row at yaw 0), +Z rear
  const rx = dx * c - dz * s;
  const rz = dx * s + dz * c;
  if (rx >= PULL_MIN_ROBOT_X_M) return [x, z];
  const nx = PULL_MIN_ROBOT_X_M;
  return [st.base.position[0] + nx * c + rz * s, st.base.position[2] - nx * s + rz * c];
}

/** Raises `y` to clear the chassis top when (x, z) lies within its footprint (+ margin) */
function clearOfChassis(controller: SimController, x: number, y: number, z: number): number {
  const c = chassisTop(controller);
  if (!c) return y;
  const m = CHASSIS_FOOTPRINT_MARGIN_M;
  if (x < c.minX - m || x > c.maxX + m || z < c.minZ - m || z > c.maxZ + m) return y;
  return Math.max(y, c.topY + CHASSIS_PULL_CLEARANCE_M);
}

/**
 * True when enclosing this berry would put the finger pads on a rigid aisle-side trellis guide wire: the berry
 * hangs at or just below a wire and less than a finger length in front of it (the spread fingers reach ~12 cm
 * above the grasp center, so berries right at the wire plane are crowded even further below it).
 */
function berryCrowdsTrellisWire(worldPos: Vec3Tuple): boolean {
  const inFrontM = SCENE_LAYOUT.heroRowX - SCENE_LAYOUT.trellisCrossbarHalfWidth - worldPos[0];
  if (inFrontM > 0.075) return false;
  for (const h of SCENE_LAYOUT.trellisWireHeights) {
    const dy = worldPos[1] - (h + TRELLIS_WIRE_Y_OFFSET_M);
    if (dy < 0.012 && (dy > -0.065 || (dy > -0.125 && inFrontM < 0.05))) return true;
  }
  return false;
}

function dist3(a: Vec3Tuple, b: Vec3Tuple): number {
  const dx = a[0] - b[0];
  const dy = a[1] - b[1];
  const dz = a[2] - b[2];
  return Math.sqrt(dx * dx + dy * dy + dz * dz);
}

/**
 * Built-in Zero-API-Key Closed-Loop Autonomous Harvest Demo.
 *
 * Drives the exact same ToolExecutor actions as an external Vision-LLM
 * (capture_cameras, set_wrist_led, move_base, hand_grasp_preset, move_arm_ik, finish_task)
 * and captures live optically-rendered wrist & mast camera thumbnails across a streamlined
 * 5-step cycle per berry:
 *   1. Inspect & spread Amazing Hand at pre-grasp standoff (re-aligning the mobile base if the berry is far
 *      along the row or on the HarvestBin side of the arm)
 *   2. Advance straight into flexing foliage & close gentle compliant harvest_cup grip (zero bruising)
 *   3. Straight-line outward/downward detach pull cleanly separating hollow berry from white receptacle
 *   4. Straight-line lift clear of the canopy, slow pan to a hover above the bin (no shoulder_pan overshoot
 *      into the camera mast), lower onto the drop point (verified < 6.2cm error)
 *   5. Open Amazing Hand & wait >= 0.9s sim time for foam-liner settle, verifying binnedCount!
 * Every arm move stops at rigid contact (<= 0.8 mm); trellis guide wires are rigid, so berries crowding a wire
 * are de-prioritized.
 */
/** Ripeness from which a berry counts as ripe (same as the harvest stats' ripe count) */
const RIPE_BERRY_RIPENESS = 0.64;

/** Binned berries of a snapshot: total and ripe */
function binnedTally(snap: SimSnapshot): { total: number; ripe: number } {
  let total = 0;
  let ripe = 0;
  for (const b of snap.berries) {
    if (b.state !== 'binned') continue;
    total++;
    if (b.ripeness >= RIPE_BERRY_RIPENESS) ripe++;
  }
  return { total, ripe };
}

export class AutonomousDemo {
  private readonly controller: SimController;
  private readonly executor: ToolExecutor;

  constructor(controller: SimController, executor?: ToolExecutor) {
    this.controller = controller;
    this.executor = executor ?? new ToolExecutor(controller);
  }

  private pickBestRipeBerry(excludeIds: Set<string>): BerryInfo | null {
    const snap = this.controller.getState();
    const armBase = computeArmBaseWorldPos(snap);
    const attached = snap.berries.filter(
      (b) => b.state === 'attached' && !excludeIds.has(b.id),
    );
    if (attached.length === 0) return null;

    const ripePool = attached.filter((b) => b.ripeness >= 0.65);
    const candidates = ripePool.length > 0 ? ripePool : attached;

    let best: BerryInfo | null = null;
    let bestScore = Infinity;

    for (const b of candidates) {
      const d = dist3(b.worldPos, armBase);
      const zPenalty = Math.abs(b.worldPos[2] - armBase[2]) * 1.15;
      const xPenalty = Math.max(0, b.worldPos[0] - (snap.base.position[0] + 0.44)) * 2.5;
      const yPenalty =
        b.worldPos[1] < 0.40 || b.worldPos[1] > 0.80
          ? Math.abs(b.worldPos[1] - 0.60) * 1.8
          : 0;
      const ripenessBonus = (1 - b.ripeness) * 0.35;
      // Guide wires are rigid: prefer berries the fingers can enclose without landing on a wire
      const wirePenalty = berryCrowdsTrellisWire(b.worldPos) ? 0.6 : 0;
      // Berries hanging near the robot's own deck height: the detach pull toward the lane would end over the
      // chassis (the pull is then raised, a weak pull angle); prefer higher fruit
      const deck = chassisTop(this.controller);
      const lowPenalty = deck && b.worldPos[1] < deck.topY + 0.06 ? 0.5 : 0;
      // Touching neighbours end up in the closing pocket too (two berries in one grasp slip out together)
      let crowdPenalty = 0;
      for (const o of attached) {
        if (o.id !== b.id && dist3(o.worldPos, b.worldPos) < 0.024) crowdPenalty += 0.25;
      }
      const score = d + zPenalty + xPenalty + yPenalty + ripenessBonus + wirePenalty + lowPenalty + crowdPenalty;

      if (score < bestScore) {
        bestScore = score;
        best = b;
      }
    }

    return best;
  }

  public async run(
    hooks: AutonomousDemoHooks,
    signal: AbortSignal,
    targetPickCount = 2,
    specificBerryId?: string,
  ): Promise<void> {
    let step = 0;
    const attemptedIds = new Set<string>();
    const effectiveTargetCount = specificBerryId ? 1 : Math.max(1, targetPickCount);
    // A click / tool may target a cluster berry: it becomes a full interactive berry before the pick starts
    if (specificBerryId && !this.controller.getState().berries.some((b) => b.id === specificBerryId)) {
      this.controller.promoteClusterBerry?.(specificBerryId);
    }

    const runStep = async (
      statusText: string,
      thought: string,
      calls: Array<{ name: string; args: Record<string, unknown> }>,
      alsoCapture?: OpticalCameraId[],
    ): Promise<ToolCallRecord[]> => {
      step += 1;
      hooks.onStatus(statusText, step);

      const records: ToolCallRecord[] = [];
      const images: Array<{ cameraId: OpticalCameraId; dataUrl: string }> = [];

      for (const call of calls) {
        const res = await this.executor.execute(call.name, call.args, signal);
        records.push({
          name: call.name,
          args: call.args,
          result: res.result,
          ok: res.ok,
          durationMs: res.durationMs,
        });
        if (res.capturedImages.length > 0) {
          images.push(...res.capturedImages);
        }
      }

      if (alsoCapture && alsoCapture.length > 0 && images.length === 0) {
        for (const camId of alsoCapture) {
          const shot = this.controller.captureCamera(camId, 'image/jpeg');
          images.push({ cameraId: camId, dataUrl: shot.dataUrl });
        }
      }

      hooks.onTraceEntry({
        id: `demo-${Date.now()}-${step}`,
        step,
        timestampMs: Date.now(),
        source: 'demo',
        thought,
        images: images.length > 0 ? images : undefined,
        toolCalls: records,
        status: records.every((r) => r.ok) ? 'ok' : 'error',
      });

      return records;
    };

    // Initial low-light check before berry loop
    const initSnap = this.controller.getState();
    const needsLed =
      initSnap.weather.preset === 'dusk' ||
      initSnap.weather.sunElevationDeg < 12 ||
      initSnap.weather.rainIntensity > 0.3;

    if (needsLed && !initSnap.arm.wristLedOn) {
      this.controller.setWristLed(true);
    }

    const startTally = binnedTally(initSnap);
    let successfulPicks = 0;
    let finished = false;
    // A specifically targeted cluster berry may hang from an angled twig that interferes with a flat-wrist thumb
    // sweep; if attempt 0 misses, retry with rotated wrist rolls (-46 deg / +46 deg) so the thumb clears the stem.
    const SPECIFIC_RETRY_ROLLS = [0, -0.8, 0.8];
    const maxAttempts = specificBerryId ? SPECIFIC_RETRY_ROLLS.length : effectiveTargetCount + 2;

    for (let attempt = 0; attempt < maxAttempts && successfulPicks < effectiveTargetCount; attempt++) {
      if (signal.aborted) break;
      const approachRoll = specificBerryId ? (SPECIFIC_RETRY_ROLLS[attempt] ?? 0) : 0;

      const candidate = specificBerryId
        ? this.controller
            .getState()
            .berries.find((b) => b.id === specificBerryId && b.state === 'attached') ?? null
        : this.pickBestRipeBerry(attemptedIds);
      if (!candidate) break;
      attemptedIds.add(candidate.id);
      this.controller.setSelectedBerryId(candidate.id);

      // Mobile base alignment if the target berry is out of the lateral Z sweet spot, or on the HarvestBin side
      // of the arm (the pull-back and pre-lift would otherwise pass right beside / below the rigid bin rim)
      const preSnap = this.controller.getState();
      const armBase = computeArmBaseWorldPos(preSnap);
      const cosY = Math.cos(preSnap.base.yaw);
      const sinY = Math.sin(preSnap.base.yaw);
      const dx = candidate.worldPos[0] - armBase[0];
      const dzWorld = candidate.worldPos[2] - armBase[2];
      // Robot-frame +Z offset (rear, toward the bin) of the berry from the arm base
      const dz = dx * sinY + dzWorld * cosY;
      const needsZMove = Math.abs(dz) > 0.22 || dz > BIN_SIDE_REALIGN_DZ_M;

      const step1Calls: Array<{ name: string; args: Record<string, unknown> }> = [];
      if (attempt === 0) {
        step1Calls.push({
          name: 'capture_cameras',
          args: { cameras: ['mast', 'wrist'] },
        });
      }
      if (needsZMove) {
        const forwardErr = -dz;
        const speed = 0.34;
        const durationMs = Math.max(
          180,
          Math.min(2600, Math.round((Math.abs(forwardErr) / speed) * 1000)),
        );
        step1Calls.push({
          name: 'move_base',
          args: {
            vx: r3(Math.sign(forwardErr) * speed),
            vy: 0,
            yawRate: 0,
            durationMs,
          },
        });
      }

      const preGrasp: Vec3Tuple = [
        r3(candidate.worldPos[0] - 0.105),
        r3(candidate.worldPos[1] + 0.012),
        r3(candidate.worldPos[2]),
      ];
      step1Calls.push(
        {
          name: 'hand_grasp_preset',
          args: { preset: 'spread', closure: 0.08, compliance: 0.9 },
        },
        {
          name: 'move_arm_ik',
          args: {
            x: preGrasp[0],
            y: preGrasp[1],
            z: preGrasp[2],
            pitch: 0.04,
            roll: approachRoll,
            speed: 1.45,
          },
        },
      );

      // STEP 1/5: Inspect & spread fingers at pre-grasp standoff
      await runStep(
        `[${successfulPicks + 1}/${effectiveTargetCount}] Pre-grasp ${candidate.id}...`,
        `Selected ripe raspberry ${candidate.id} (${Math.round(candidate.ripeness * 100)}% ripe). Spreading Amazing Hand TPU fingers open and positioning wrist camera at pre-grasp standoff.`,
        step1Calls,
        ['wrist'],
      );

      // STEP 2/5: Advance into flexing foliage onto exact berry center (with cane-flex micro-tracking)
      // and enclose with gentle compliant harvest_cup so opposing pads seat symmetrically on the berry
      const liveBerry =
        this.controller.getState().berries.find((b) => b.id === candidate.id) ?? candidate;
      const [gx, gy, gz] = liveBerry.worldPos;

      // Approach berry center first (straight in along the line of sight) and micro-track if flexing cane
      // shifted it > 12mm before closing fingers
      await moveArmLinear(
        this.controller,
        { x: r3(gx), y: r3(gy), z: r3(gz), pitch: 0.04, roll: approachRoll, speed: 1.15, frame: 'world' },
        LINEAR_STEP_M,
        signal,
        1.5,
        0.014,
      );

      const postApproachBerry =
        this.controller.getState().berries.find((b) => b.id === candidate.id) ?? liveBerry;
      const [tx, ty, tz] = postApproachBerry.worldPos;

      await runStep(
        `[${successfulPicks + 1}/${effectiveTargetCount}] Enclosing ${candidate.id} with compliant fingertips...`,
        `Centered Amazing Hand opposing-pad pocket squarely over ${candidate.id} [${r3(tx)}, ${r3(ty)}, ${r3(tz)}] and closing soft TPU harvest_cup grip (closure 0.84, compliance 0.88) for elastic, zero-bruise contact.`,
        [
          {
            name: 'move_arm_ik',
            args: {
              x: r3(tx),
              y: r3(ty),
              z: r3(tz),
              pitch: 0.04,
              roll: approachRoll,
              speed: 1.05,
              linearStepM: LINEAR_STEP_M,
            },
          },
          {
            name: 'hand_grasp_preset',
            args: { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 },
          },
        ],
        ['wrist'],
      );

      // STEP 3/5: Smooth outward/downward detachment pull off white conical receptacle
      const pullOrigin =
        this.controller.getState().berries.find((b) => b.id === candidate.id)?.worldPos ?? [
          gx,
          gy,
          gz,
        ];

      // The pull heads toward the lane, i.e. over the robot's own chassis: keep the hand above the deck there
      const [pullX, pullZ] = keepPullOutboard(this.controller, pullOrigin[0] - 0.145, pullOrigin[2]);
      const pullY = clearOfChassis(this.controller, pullX, Math.max(0.32, pullOrigin[1] - 0.045), pullZ);
      await runStep(
        `[${successfulPicks + 1}/${effectiveTargetCount}] Detaching ${candidate.id} from receptacle...`,
        `Applying a smooth outward pull (~0.5 N) to separate hollow drupelet berry ${candidate.id} off its white conical receptacle on the stem.`,
        [
          {
            name: 'move_arm_ik',
            args: {
              x: r3(pullX),
              y: r3(pullY),
              z: r3(pullZ),
              pitch: 0.02,
              roll: approachRoll,
              speed: 1.0,
              linearStepM: LINEAR_STEP_M,
            },
          },
        ],
        ['wrist', 'mast'],
      );

      // Complete pull if elastic cane flexed with the hand and berry hasn't separated yet
      const afterPullSnap = this.controller.getState();
      const postBerry = afterPullSnap.berries.find((b) => b.id === candidate.id);
      if (postBerry && postBerry.state === 'attached' && !afterPullSnap.hand.heldBerryId) {
        const [extraX, extraZ] = keepPullOutboard(this.controller, pullOrigin[0] - 0.22, pullOrigin[2]);
        const extraPull: Vec3Tuple = [
          r3(extraX),
          r3(clearOfChassis(this.controller, extraX, Math.max(0.32, pullOrigin[1] - 0.075), extraZ)),
          r3(extraZ),
        ];
        await moveArmLinear(
          this.controller,
          { x: extraPull[0], y: extraPull[1], z: extraPull[2], pitch: 0.0, roll: approachRoll, speed: 1.2, frame: 'world' },
          LINEAR_STEP_M,
          signal,
          1.2,
        );
      }

      // Grasp check: carry only a berry that is actually held. An empty hand is opened and backed out of the canopy,
      // the berry is reported as missed, and the next candidate is tried (E2E-3: the demo used to carry an empty
      // hand to the bin and narrate a drop that never happened).
      const heldCheck = this.controller.getState();
      const candidateNow = heldCheck.berries.find((b) => b.id === candidate.id);
      // Something is in the hand (the target, or a neighbour that came off with it): carry it; the bin check reports
      // what actually landed. Only an EMPTY hand is a miss.
      if (heldCheck.hand.heldBerryId === null && candidateNow?.state !== 'held') {
        const missed = heldCheck.berries.find((b) => b.id === candidate.id);
        const ee = heldCheck.arm.endEffectorPos;
        await runStep(
          `[${successfulPicks + 1}/${effectiveTargetCount}] Missed ${candidate.id}, backing out...`,
          `Grasp check failed: the hand is not holding ${candidate.id} (berry state "${missed?.state ?? 'unknown'}", ` +
            `held ${heldCheck.hand.heldBerryId ?? 'nothing'}). Opening the fingers and backing out of the canopy before ` +
            `trying another berry; nothing is carried to the bin.`,
          [
            { name: 'hand_grasp_preset', args: { preset: 'open', closure: 0.0, compliance: 0.92 } },
            {
              // Straight up, no sideways move: the pull already brought the hand out of the canopy, and moving it
              // further toward the robot swings the wrist into the camera mast / brace
              name: 'move_arm_ik',
              args: {
                x: r3(ee[0]),
                y: r3(clearOfChassis(this.controller, ee[0], Math.max(ee[1] + 0.08, heldCheck.binWorldPos[1] + TRANSIT_CLEAR_ABOVE_DROP_M), ee[2])),
                z: r3(ee[2]),
                pitch: 0.04,
                roll: 0,
                speed: 1.0,
                linearStepM: LINEAR_STEP_M,
              },
            },
          ],
          ['wrist'],
        );
        continue;
      }

      // The berry actually in the hand: the target, or a neighbour that the pads closed on instead (it is off its
      // stem, so it is carried to the bin, but it is NOT reported as the target: the demo used to narrate and count
      // a neighbour as the picked target, review)
      const carriedId = heldCheck.hand.heldBerryId ?? (candidateNow?.state === 'held' ? candidate.id : candidate.id);
      if (carriedId !== candidate.id) {
        const carried = heldCheck.berries.find((b) => b.id === carriedId);
        hooks.onTraceEntry({
          id: `demo-${Date.now()}-${step}-neighbour`,
          step,
          timestampMs: Date.now(),
          source: 'demo',
          thought:
            `Grasp check: the hand holds ${carriedId} (${carried ? Math.round(carried.ripeness * 100) : '?'}% ripe), a neighbour, ` +
            `not the target ${candidate.id} (target state "${candidateNow?.state ?? 'unknown'}"). It is off its stem, so it is carried ` +
            `to the HarvestBin; ${candidate.id} is not picked.`,
          toolCalls: [],
          status: 'error',
        });
      }

      // STEP 4/5: Canopy-side pre-lift BEFORE panning so the hand never sweeps beside or below the HarvestBin rim
      const binSnap = this.controller.getState();
      const [binX, binY, binZ] = binSnap.binWorldPos;
      const [curEeX, curEeY, curEeZ] = binSnap.arm.endEffectorPos;
      // Never lower the hand on the way out of the canopy: transit at clear altitude or the current height
      const clearY = r3(Math.max(binY + TRANSIT_CLEAR_ABOVE_DROP_M, curEeY));
      const dropTarget: Vec3Tuple = [r3(binX), r3(binY + 0.008), r3(binZ)];
      const prevBinnedCount = binSnap.harvest.binnedCount;
      // Hover above the bin, offset toward robot-right (+X) so any residual pan overshoot moves away from the mast
      const binHover: Vec3Tuple = [
        r3(binX + Math.cos(binSnap.base.yaw) * BIN_HOVER_RIGHT_OFFSET_M),
        clearY,
        r3(binZ - Math.sin(binSnap.base.yaw) * BIN_HOVER_RIGHT_OFFSET_M),
      ];

      // Lift on the current +X canopy-retreat side first (minimal shoulder_pan change)
      // so the grasp center clears the raised HarvestBin rim (y ≈ 0.5175 m) by ~14 cm before panning.
      const transitArmBase = computeArmBaseWorldPos(binSnap);
      let preDx = curEeX - transitArmBase[0];
      let preDz = curEeZ - transitArmBase[2];
      const preHoriz = Math.hypot(preDx, preDz);
      if (preHoriz < 0.02) {
        // Fallback: robot-right (+X in robot frame)
        preDx = Math.cos(binSnap.base.yaw) * 0.20;
        preDz = -Math.sin(binSnap.base.yaw) * 0.20;
      } else if (preHoriz > 0.23) {
        const s = 0.22 / preHoriz;
        preDx *= s;
        preDz *= s;
      } else if (preHoriz < 0.15) {
        const s = 0.17 / preHoriz;
        preDx *= s;
        preDz *= s;
      }
      const canopyPreLift: Vec3Tuple = [
        r3(transitArmBase[0] + preDx),
        clearY,
        r3(transitArmBase[2] + preDz),
      ];

      // Straight-line Cartesian pre-lift from the live end-effector to canopyPreLift (waypoints <= 3 cm apart):
      // IK stays on the current elbow branch, so the hand rises monotonically instead of first dipping toward the rim
      const liftLenM = Math.hypot(canopyPreLift[0] - curEeX, clearY - curEeY, canopyPreLift[2] - curEeZ);
      const transitCalls: Array<{ name: string; args: Record<string, unknown> }> = [
        {
          name: 'move_arm_ik',
          args: {
            x: canopyPreLift[0],
            y: canopyPreLift[1],
            z: canopyPreLift[2],
            pitch: PRE_LIFT_PITCH,
            roll: 0,
            speed: 1.2,
            linearStepM: LINEAR_STEP_M,
          },
        },
        {
          // Pan over the bin at clear altitude slowly enough that shoulder_pan cannot overshoot into the mast
          name: 'move_arm_ik',
          args: {
            x: binHover[0],
            y: binHover[1],
            z: binHover[2],
            pitch: -0.35,
            roll: 0,
            speed: BIN_PAN_SPEED,
          },
        },
        {
          name: 'move_arm_ik',
          args: {
            x: dropTarget[0],
            y: dropTarget[1],
            z: dropTarget[2],
            pitch: -0.50,
            roll: 0,
            speed: 1.25,
          },
        },
      ];

      await runStep(
        `[${successfulPicks + 1}/${effectiveTargetCount}] Carrying over rear HarvestBin...`,
        `Lifted ${carriedId} ${Math.round(liftLenM * 100)} cm along a straight Cartesian line to clear aisle altitude [${canopyPreLift.join(', ')}] above the HarvestBin rim, panned slowly to hover [${binHover.join(', ')}], then lowered squarely over HarvestBin center [${dropTarget.join(', ')}].`,
        transitCalls,
        ['mast'],
      );

      // Strict pre-drop gate: confirm end-effector is squarely centered (< 6.2cm) over HarvestBin.
      // If not (e.g. a transit move stopped at a rigid contact), climb back to the hover first and descend again
      // from above instead of dragging the hand sideways across the rim.
      const alignSnap = this.controller.getState();
      if (dist3(alignSnap.arm.endEffectorPos, dropTarget) > 0.062) {
        this.controller.moveArmIK({
          x: binHover[0],
          y: binHover[1],
          z: binHover[2],
          pitch: -0.35,
          roll: 0,
          speed: BIN_PAN_SPEED,
        });
        await waitForArmSettle(this.controller, binHover, 1.8, signal, 90000, 0.03);
        this.controller.moveArmIK({
          x: dropTarget[0],
          y: dropTarget[1],
          z: dropTarget[2],
          pitch: -0.50,
          roll: 0,
          speed: 1.25,
        });
        await waitForArmSettle(this.controller, dropTarget, 1.8, signal, 90000, 0.032);
      }

      // Release from rest: let the hand finish settling onto the drop point before the fingers open
      await waitForArmSettle(this.controller, dropTarget, 0.5, signal, 30000, 0.012);

      // STEP 5/5: Open Amazing Hand & settle >= 0.9s sim time on foam liner -> verify binnedCount
      const dropErrCm = (
        dist3(this.controller.getState().arm.endEffectorPos, dropTarget) * 100
      ).toFixed(1);

      await runStep(
        `[${successfulPicks + 1}/${effectiveTargetCount}] Releasing into HarvestBin...`,
        `Hand centered over HarvestBin (${dropErrCm} cm error) — opening Amazing Hand fingers cleanly so ${carriedId} drops onto the cushioned EVA foam liner.`,
        [
          {
            name: 'hand_grasp_preset',
            args: { preset: 'open', closure: 0.0, compliance: 0.92 },
          },
        ],
      );

      // hand_grasp_preset already elapsed ~0.44s sim time; wait additional ~0.58s (total ~1.02s sim time)
      await waitSimSeconds(
        this.controller,
        0.58,
        75000,
        signal,
        (s, elapsedSim) => elapsedSim >= 0.48 && s.harvest.binnedCount > prevBinnedCount,
      );

      // Clear lift straight back up to the hover so Mast cam & any subsequent pick pan cleanly without rim contact
      this.controller.moveArmIK({
        x: binHover[0],
        y: binHover[1],
        z: binHover[2],
        pitch: -0.18,
        roll: 0,
        speed: 1.4,
      });
      await waitForArmSettle(this.controller, binHover, 0.85, signal, 65000, 0.035);

      const verifySnap = this.controller.getState();
      const carriedNow = verifySnap.berries.find((x) => x.id === carriedId);
      const landed = carriedNow?.state === 'binned';
      // A pick succeeds only for what actually landed: the target itself (click-to-pick), else ripe berries binned
      const tally = binnedTally(verifySnap);
      const ripeGained = tally.ripe - startTally.ripe;
      if (specificBerryId) {
        successfulPicks = landed && carriedId === candidate.id ? 1 : 0;
      } else if (ripeGained > successfulPicks) {
        successfulPicks = ripeGained;
      }
      if (!landed) {
        hooks.onTraceEntry({
          id: `demo-${Date.now()}-${step}-verify`,
          step,
          timestampMs: Date.now(),
          source: 'demo',
          thought: `Bin check: ${carriedId} did NOT land in the HarvestBin (berry state "${carriedNow?.state ?? 'unknown'}"); binned count ${verifySnap.harvest.binnedCount}.`,
          toolCalls: [],
          status: 'error',
        });
      }

      // If harvesting another berry, pan back to high aisle clearance BEFORE descending toward next pre-grasp
      if (successfulPicks < effectiveTargetCount && attempt < maxAttempts - 1) {
        this.controller.moveArmIK({
          x: canopyPreLift[0],
          y: clearY,
          z: canopyPreLift[2],
          pitch: PRE_LIFT_PITCH,
          roll: 0,
          speed: 1.4,
        });
        await waitForArmSettle(this.controller, canopyPreLift, 0.95, signal, 65000, 0.035);
      }

      // Attach verified Mast screenshot directly onto the release trace status if last berry
      if (successfulPicks >= effectiveTargetCount || attempt === maxAttempts - 1) {
        const finalSummary = `Autonomous harvest complete: ${tally.total - startTally.total} raspberry(s) deposited in HarvestBin this run (${tally.ripe - startTally.ripe} ripe, ${tally.total - startTally.total - (tally.ripe - startTally.ripe)} unripe; ${tally.total} in the bin), ${verifySnap.harvest.bruisedCount} bruised, average fruit quality ${Math.round(verifySnap.harvest.averageQuality)}%.${specificBerryId ? ` Target ${candidate.id}: ${successfulPicks > 0 ? 'binned' : 'not picked'}.` : ''}`;
        await runStep(
          'Harvest demo completed',
          finalSummary,
          [{ name: 'finish_task', args: { summary: finalSummary } }],
          ['mast', 'wrist'],
        );
        finished = true;
      }
    }

    // A run whose last attempt was a missed grasp still reports its measured result
    if (!finished && step > 0 && !signal.aborted) {
      const s = this.controller.getState();
      const t = binnedTally(s);
      const finalSummary = `Autonomous harvest finished: ${successfulPicks} of ${effectiveTargetCount} target raspberry(s) picked; ${t.total - startTally.total} deposited in HarvestBin this run (${t.ripe - startTally.ripe} ripe; ${s.harvest.binnedCount} in total), ${s.harvest.bruisedCount} bruised.`;
      await runStep('Harvest demo finished', finalSummary, [{ name: 'finish_task', args: { summary: finalSummary } }], ['mast', 'wrist']);
    }

    // Fallback finish if loop terminated early with no remaining candidates
    if (step > 0 && !signal.aborted) {
      const s = this.controller.getState();
      hooks.onStatus(
        `Demo done — ${s.harvest.binnedCount} berry(s) binned (${Math.round(s.harvest.averageQuality)}% quality)`,
        step,
      );
    }
  }
}
