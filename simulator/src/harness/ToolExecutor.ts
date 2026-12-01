import {
  FINGER_NAMES,
  OPTICAL_CAMERA_IDS,
  SCENE_LAYOUT,
  SO101_JOINT_NAMES,
  type BaseCollisionState,
  type FingerName,
  type GraspPreset,
  type HandFingerTargets,
  type IKTarget,
  type OpticalCameraId,
  type RigidCollisionState,
  type SimController,
  type SimSnapshot,
  type SO101JointName,
  type SO101JointTargets,
  type Vec3Tuple,
} from '../types/sim';

export interface ExecutedToolResult {
  ok: boolean;
  result: Record<string, unknown>;
  capturedImages: Array<{ cameraId: OpticalCameraId; dataUrl: string }>;
  durationMs: number;
  finished?: boolean;
  finishSummary?: string;
}

const VALID_PRESETS = new Set<GraspPreset>([
  'open',
  'spread',
  'pinch',
  'tripod',
  'harvest_cup',
  'curl',
]);

export function sleepAbortable(ms: number, signal?: AbortSignal): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function dist3(a: Vec3Tuple, b: Vec3Tuple): number {
  const dx = a[0] - b[0];
  const dy = a[1] - b[1];
  const dz = a[2] - b[2];
  return Math.sqrt(dx * dx + dy * dy + dz * dz);
}

function round3(n: number): number {
  return Math.round(n * 1000) / 1000;
}

function roundVec3(v: Vec3Tuple): Vec3Tuple {
  return [round3(v[0]), round3(v[1]), round3(v[2])];
}

export function computeArmBaseWorldPos(snap: SimSnapshot): Vec3Tuple {
  const [bx, by, bz] = snap.base.position;
  const yaw = snap.base.yaw;
  const [lx, ly, lz] = SCENE_LAYOUT.armMountLocalOffset;
  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);
  return [
    bx + lx * cosY + lz * sinY,
    by + snap.base.bodyHeight + ly,
    bz - lx * sinY + lz * cosY,
  ];
}

/**
 * Waits until simulation time advances by `simSec` seconds (framerate-independent across
 * both 60fps GPUs and 2-4fps software WebGL), bounded by `maxWallMs` and abortable.
 */
export async function waitSimSeconds(
  controller: SimController,
  simSec: number,
  maxWallMs = 75000,
  signal?: AbortSignal,
  earlyExit?: (snap: SimSnapshot, elapsedSimSec: number) => boolean,
): Promise<number> {
  if (simSec <= 0) return 0;
  const startSim = controller.getState().simTimeSec;
  const startWall = performance.now();

  while (performance.now() - startWall < maxWallMs) {
    const snap = controller.getState();
    const elapsedSim = snap.simTimeSec - startSim;
    if (elapsedSim >= simSec) return elapsedSim;
    if (earlyExit && earlyExit(snap, elapsedSim)) return elapsedSim;
    await sleepAbortable(45, signal);
  }
  return controller.getState().simTimeSec - startSim;
}

/**
 * How a {@link waitForArmSettle} wait ended:
 * - `reached`: the end-effector arrived within tolerance of the world target;
 * - `settled`: motion stopped (no target given, or the target is out of reach);
 * - `stalled`: the robot reported a CONFIRMED rigid stall (blocked, no progress for >= 0.15 s);
 * - `timeout`: the sim-time or wall-clock budget ran out while the arm was still moving.
 */
export type ArmSettleOutcome = 'reached' | 'settled' | 'stalled' | 'timeout';

/** End-effector travel (m) between two sim-advanced polls below which a confirmed stall really is stuck */
const STALL_NO_PROGRESS_M = 0.0015;
/**
 * Sim seconds a wait keeps polling after the arm stopped short IN rigid contact, so the robot's stall
 * confirmation (RIGID_STALL_CONFIRM_SEC = 0.15 s without progress) can land and the result says blocked.
 */
const CONTACT_CONFIRM_WAIT_SEC = 0.3;

/**
 * Waits in SIM TIME until the SO-101 end-effector reaches close to targetWorldPos or
 * settles over consecutive real simulation ticks. Works reliably at both 60fps and 2-4fps.
 *
 * Only a CONFIRMED rigid stall (`getRigidCollisionState().stalled`, i.e. blocked with no progress for
 * >= RIGID_STALL_CONFIRM_SEC) ends the wait early. Frames that are merely in contact or sliding along an
 * obstacle (`contact` / `sliding`) keep waiting, so a back-off that slides off the bin rim runs to completion:
 * sim time spent sliding extends the budget (up to 2x maxSimSec), and an arm that stops short in contact gets
 * the stall-confirmation window before the wait reports it as merely settled.
 */
export async function waitForArmSettle(
  controller: SimController,
  targetWorldPos: Vec3Tuple | null,
  maxSimSec = 1.8,
  signal?: AbortSignal,
  maxWallMs = 90000,
  toleranceM = 0.025,
): Promise<ArmSettleOutcome> {
  const initSnap = controller.getState();
  const startSim = initSnap.simTimeSec;
  const startWall = performance.now();
  let lastSim = startSim;
  let lastPos = initSnap.arm.endEffectorPos;
  let stableSimTicks = 0;
  let slideExtraSec = 0;
  let contactWaitSec = 0;

  while (performance.now() - startWall < maxWallMs) {
    await sleepAbortable(45, signal);
    const snap = controller.getState();
    const elapsedSim = snap.simTimeSec - startSim;
    if (elapsedSim >= maxSimSec + slideExtraSec) return 'timeout';

    // Only measure motion progress when simulation time actually advanced
    const dSim = snap.simTimeSec - lastSim;
    if (dSim < 0.008) continue;
    lastSim = snap.simTimeSec;

    const curPos = snap.arm.endEffectorPos;
    const stepMove = dist3(curPos, lastPos);
    lastPos = curPos;

    const rigid = controller.getRigidCollisionState?.();
    if (rigid?.sliding) slideExtraSec = Math.min(maxSimSec, slideExtraSec + dSim);

    // Exit promptly on a confirmed rigid stall (and only if the hand really stopped since the last poll)
    if (stepMove < STALL_NO_PROGRESS_M && rigid?.stalled) {
      return 'stalled';
    }

    if (targetWorldPos) {
      const err = dist3(curPos, targetWorldPos);
      if (err <= toleranceM && stepMove < 0.01 && elapsedSim >= 0.08) {
        stableSimTicks++;
        if (stableSimTicks >= 1 && err <= toleranceM * 0.75) return 'reached';
        if (stableSimTicks >= 2) return 'reached';
      } else if (elapsedSim >= 0.42 && stepMove < 0.0022) {
        // Slow slide along a rigid obstacle (contact + real progress): still moving, keep waiting (the budget
        // is extended by the slide time above) instead of reporting a pose that is still converging
        if (rigid?.sliding) {
          stableSimTicks = 0;
          continue;
        }
        // Stopped short while touching a rigid obstacle: let the robot confirm (or clear) the stall first
        if (rigid?.contact && contactWaitSec < CONTACT_CONFIRM_WAIT_SEC) {
          contactWaitSec += dSim;
          continue;
        }
        stableSimTicks++;
        if (stableSimTicks >= 2) return 'settled';
      } else {
        stableSimTicks = 0;
      }
    } else if (stepMove < 0.0035 && elapsedSim >= 0.2) {
      if (rigid?.sliding) {
        stableSimTicks = 0;
        continue;
      }
      if (rigid?.contact && contactWaitSec < CONTACT_CONFIRM_WAIT_SEC) {
        contactWaitSec += dSim;
        continue;
      }
      stableSimTicks++;
      if (stableSimTicks >= 2) return 'settled';
    } else {
      stableSimTicks = 0;
    }
  }
  return 'timeout';
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/**
 * Straight-line (MoveL) Cartesian arm move in WORLD frame: the end-effector follows the line from its live
 * position to `target` through waypoints <= `stepM` apart (pitch/roll blend from the last commanded values).
 * Every waypoint re-seeds IK from the live joints, so the arm keeps its elbow/wrist branch and the hand cannot
 * bow away from the line. A single long joint-space move can flip elbow/wrist and swing the hand down onto the
 * bin rim or up through a trellis wire on the way. Intermediate waypoints are handed over as soon as the hand is
 * close (no stop-and-go); only the final target is settled with {@link waitForArmSettle}. A confirmed rigid stall
 * aborts the path.
 */
export async function moveArmLinear(
  controller: SimController,
  target: IKTarget,
  stepM: number,
  signal?: AbortSignal,
  maxSimSec = 1.8,
  toleranceM = 0.025,
): Promise<{ outcome: ArmSettleOutcome; reachable: boolean; errorM: number; waypoints: number }> {
  const snap = controller.getState();
  const from = snap.arm.endEffectorPos;
  const to: Vec3Tuple = [target.x, target.y, target.z];
  const fromPitch = snap.arm.ikTarget?.pitch;
  const fromRoll = snap.arm.ikTarget?.roll;
  const step = Math.max(0.005, stepM);
  const waypoints = Math.max(1, Math.ceil(dist3(from, to) / step));
  const handoverM = Math.max(0.008, step * 0.6);
  const pathStartSim = snap.simTimeSec;

  for (let i = 1; i < waypoints; i++) {
    // Path budget spent (waypoints keep falling short): finish with the final target directly
    if (controller.getState().simTimeSec - pathStartSim >= maxSimSec * 1.5) break;
    const f = i / waypoints;
    const wp: Vec3Tuple = [lerp(from[0], to[0], f), lerp(from[1], to[1], f), lerp(from[2], to[2], f)];
    controller.moveArmIK({
      ...target,
      frame: 'world',
      x: wp[0],
      y: wp[1],
      z: wp[2],
      ...(target.pitch !== undefined && fromPitch !== undefined ? { pitch: lerp(fromPitch, target.pitch, f) } : {}),
      ...(target.roll !== undefined && fromRoll !== undefined ? { roll: lerp(fromRoll, target.roll, f) } : {}),
    });
    const startSim = controller.getState().simTimeSec;
    const startWall = performance.now();
    while (performance.now() - startWall < 30000) {
      await sleepAbortable(45, signal);
      const s = controller.getState();
      if (dist3(s.arm.endEffectorPos, wp) <= handoverM) break;
      if (controller.getRigidCollisionState?.()?.stalled) {
        return { outcome: 'stalled', reachable: s.arm.ikReachable, errorM: s.arm.ikErrorM, waypoints: i };
      }
      // Waypoint not reachable exactly (IK residual): move on rather than idle
      if (s.simTimeSec - startSim >= 0.6) break;
    }
  }

  const res = controller.moveArmIK({ ...target, frame: 'world' });
  const outcome = await waitForArmSettle(controller, to, maxSimSec, signal, 90000, toleranceM);
  return { outcome, reachable: res.reachable, errorM: res.errorM, waypoints };
}

/** Rigid-contact fields shared by every arm tool result (blockedByCollision === confirmed stall only). */
function armCollisionFields(controller: SimController): Record<string, unknown> {
  const rigid = controller.getRigidCollisionState?.();
  const blocked = Boolean(rigid?.stalled);
  const inContact = Boolean(rigid?.contact);
  return {
    blockedByCollision: blocked,
    inRigidContact: inContact,
    contactRole: blocked || inContact ? (rigid?.contactRole ?? null) : null,
    contactLink: blocked || inContact ? (rigid?.contactLink ?? null) : null,
  };
}

/**
 * Builds a concise, LLM-friendly telemetry summary from the live SimSnapshot.
 * Optional live rigid-contact states add arm.collisionStalled / arm.inRigidContact / arm.contactRole and
 * base.blockedByCollision / base.contactRole.
 */
export function buildTelemetryPayload(
  snap: SimSnapshot,
  collision?: { arm?: RigidCollisionState | null; base?: BaseCollisionState | null },
): Record<string, unknown> {
  const eePos = snap.arm.endEffectorPos;
  const armBase = computeArmBaseWorldPos(snap);

  const jointAngles: Record<string, number> = {};
  for (const j of SO101_JOINT_NAMES) {
    jointAngles[j] = round3(snap.arm.joints[j].actual);
  }

  const fingers: Record<string, unknown> = {};
  for (const f of FINGER_NAMES) {
    const fs = snap.hand.fingers[f];
    fingers[f] = {
      flex: round3(fs.flex),
      abduct: round3(fs.abduct),
      contactForceN: round3(fs.contactForceN),
      load: round3(Math.max(fs.servoLoads[0], fs.servoLoads[1])),
    };
  }

  const nearbyBerries = snap.berries
    .filter((b) => b.state === 'attached' || b.state === 'held')
    .map((b) => ({
      id: b.id,
      state: b.state,
      ripeness: round3(b.ripeness),
      ripe: b.ripeness >= 0.65,
      bruiseLevel: round3(b.bruiseLevel),
      worldPos: roundVec3(b.worldPos),
      distFromArmBaseM: round3(dist3(b.worldPos, armBase)),
      distFromHandM: round3(dist3(b.worldPos, eePos)),
    }))
    .sort((a, b) => {
      // Prioritize ripe attached/held berries closest to the arm
      const aScore = (a.ripe ? 0 : 1) + a.distFromArmBaseM;
      const bScore = (b.ripe ? 0 : 1) + b.distFromArmBaseM;
      return aScore - bScore;
    })
    .slice(0, 8);

  const armRigid = collision?.arm ?? null;
  const armInContact = Boolean(armRigid?.stalled || armRigid?.contact);
  const baseRigid = collision?.base ?? null;

  return {
    simTimeSec: round3(snap.simTimeSec),
    arm: {
      jointsRad: jointAngles,
      endEffectorWorldPos: roundVec3(eePos),
      armBaseWorldPos: roundVec3(armBase),
      ikReachable: snap.arm.ikReachable,
      wristLedOn: snap.arm.wristLedOn,
      collisionStalled: Boolean(armRigid?.stalled),
      inRigidContact: Boolean(armRigid?.contact),
      contactRole: armInContact ? (armRigid?.contactRole ?? null) : null,
    },
    hand: {
      preset: snap.hand.preset,
      compliance: round3(snap.hand.compliance),
      heldBerryId: snap.hand.heldBerryId,
      gripSqueezeForceN: round3(snap.hand.gripSqueezeForceN),
      totalContactForceN: round3(snap.hand.totalContactForceN),
      fingers,
    },
    base: {
      mode: snap.base.mode,
      position: roundVec3(snap.base.position),
      yawRad: round3(snap.base.yaw),
      bodyHeightM: round3(snap.base.bodyHeight),
      bodyPitchRad: round3(snap.base.bodyPitch),
      blockedByCollision: Boolean(baseRigid?.blocked),
      contactRole: baseRigid?.blocked ? (baseRigid.contactRole ?? null) : null,
    },
    binDropPos: roundVec3(snap.binWorldPos),
    harvestStats: snap.harvest,
    caneMaxDeflectionM: round3(snap.caneMaxDeflectionM),
    weather: {
      preset: snap.weather.preset,
      windSpeedMs: round3(snap.weather.windSpeedMs),
      rainIntensity: round3(snap.weather.rainIntensity),
      sunElevationDeg: Math.round(snap.weather.sunElevationDeg),
    },
    nearbyBerries,
  };
}

/**
 * Executes structured Vision-LLM tool calls cleanly against SimController.
 * Shared by both the real Vision-LLM inference loop and the built-in Autonomous Demo.
 */
export class ToolExecutor {
  private readonly controller: SimController;

  constructor(controller: SimController) {
    this.controller = controller;
  }

  public async execute(
    name: string,
    rawArgs: Record<string, unknown> | undefined,
    signal?: AbortSignal,
  ): Promise<ExecutedToolResult> {
    const startMs = performance.now();
    const args = rawArgs ?? {};
    const capturedImages: Array<{ cameraId: OpticalCameraId; dataUrl: string }> = [];

    try {
      switch (name) {
        case 'capture_cameras': {
          const requested = Array.isArray(args.cameras)
            ? (args.cameras as unknown[]).filter(
                (c): c is OpticalCameraId =>
                  typeof c === 'string' &&
                  (OPTICAL_CAMERA_IDS as readonly string[]).includes(c),
              )
            : [];
          const camIds: OpticalCameraId[] =
            requested.length > 0 ? requested : ['wrist', 'mast'];

          const cameraMeta: Record<string, unknown> = {};
          for (const id of camIds) {
            const shot = this.controller.captureCamera(id, 'image/jpeg');
            capturedImages.push({ cameraId: id, dataUrl: shot.dataUrl });
            cameraMeta[id] = {
              width: shot.width,
              height: shot.height,
              effectiveFocusM: shot.effectiveFocusM,
            };
          }

          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              camerasCaptured: camIds,
              cameraMeta,
              telemetry: buildTelemetryPayload(snap, {
                arm: this.controller.getRigidCollisionState?.() ?? null,
                base: this.controller.getBaseCollisionState?.() ?? null,
              }),
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'move_arm_ik': {
          const x = Number(args.x);
          const y = Number(args.y);
          const z = Number(args.z);
          if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
            throw new Error('move_arm_ik requires finite numeric x, y, z');
          }
          const frame: 'world' | 'robot' = args.frame === 'robot' ? 'robot' : 'world';
          const speed = Number.isFinite(Number(args.speed))
            ? Math.max(0.15, Math.min(2.0, Number(args.speed)))
            : 1.0;

          const ikTarget: IKTarget = {
            x,
            y,
            z,
            frame,
            speed,
            ...(Number.isFinite(Number(args.pitch)) ? { pitch: Number(args.pitch) } : {}),
            ...(Number.isFinite(Number(args.roll)) ? { roll: Number(args.roll) } : {}),
          };

          const simBudget = Math.max(0.85, Math.min(2.1, 1.55 / Math.max(0.6, speed)));
          // Optional straight-line Cartesian path (world frame only) that keeps the IK branch
          const linearStepM = Number(args.linearStepM);
          let ikRes: { reachable: boolean; errorM: number };
          let outcome: ArmSettleOutcome;
          if (frame === 'world' && Number.isFinite(linearStepM) && linearStepM > 0) {
            const lin = await moveArmLinear(
              this.controller,
              ikTarget,
              Math.max(0.01, Math.min(0.05, linearStepM)),
              signal,
              simBudget,
            );
            ikRes = lin;
            outcome = lin.outcome;
          } else {
            ikRes = this.controller.moveArmIK(ikTarget);
            outcome = await waitForArmSettle(
              this.controller,
              frame === 'world' ? [x, y, z] : null,
              simBudget,
              signal,
              90000,
            );
          }

          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              reachable: ikRes.reachable,
              ikErrorM: round3(ikRes.errorM),
              endEffectorWorldPos: roundVec3(snap.arm.endEffectorPos),
              heldBerryId: snap.hand.heldBerryId,
              caneMaxDeflectionM: round3(snap.caneMaxDeflectionM),
              isSettled: outcome !== 'timeout',
              ...armCollisionFields(this.controller),
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'set_arm_joints': {
          const targets: SO101JointTargets = {};
          for (const j of SO101_JOINT_NAMES) {
            if (args[j] !== undefined && Number.isFinite(Number(args[j]))) {
              targets[j as SO101JointName] = Number(args[j]);
            }
          }
          this.controller.setArmJoints(targets);
          const outcome = await waitForArmSettle(this.controller, null, 1.8, signal, 80000);

          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              commanded: targets,
              endEffectorWorldPos: roundVec3(snap.arm.endEffectorPos),
              heldBerryId: snap.hand.heldBerryId,
              isSettled: outcome !== 'timeout',
              ...armCollisionFields(this.controller),
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'set_hand_fingers': {
          const targets: HandFingerTargets = {};
          const globalCompliance = Number.isFinite(Number(args.compliance))
            ? Math.max(0, Math.min(1, Number(args.compliance)))
            : undefined;
          if (globalCompliance !== undefined) {
            targets.compliance = globalCompliance;
          }

          for (const f of FINGER_NAMES) {
            const val = args[f];
            if (typeof val === 'number' && Number.isFinite(val)) {
              targets[f as FingerName] = {
                flex: Math.max(0, Math.min(1, val)),
                ...(globalCompliance !== undefined ? { compliance: globalCompliance } : {}),
              };
            } else if (val && typeof val === 'object') {
              const obj = val as Record<string, unknown>;
              targets[f as FingerName] = {
                ...(Number.isFinite(Number(obj.flex))
                  ? { flex: Math.max(0, Math.min(1, Number(obj.flex))) }
                  : {}),
                ...(Number.isFinite(Number(obj.abduct))
                  ? { abduct: Math.max(-1, Math.min(1, Number(obj.abduct))) }
                  : {}),
                ...(Number.isFinite(Number(obj.compliance))
                  ? { compliance: Math.max(0, Math.min(1, Number(obj.compliance))) }
                  : {}),
              };
            }
          }

          this.controller.setHandFingers(targets);
          await waitSimSeconds(this.controller, 0.38, 65000, signal);

          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              preset: snap.hand.preset,
              compliance: round3(snap.hand.compliance),
              heldBerryId: snap.hand.heldBerryId,
              gripSqueezeForceN: round3(snap.hand.gripSqueezeForceN),
              totalContactForceN: round3(snap.hand.totalContactForceN),
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'hand_grasp_preset': {
          const rawPreset = String(args.preset ?? 'open') as GraspPreset;
          const preset: GraspPreset = VALID_PRESETS.has(rawPreset) ? rawPreset : 'open';
          const closure = Number.isFinite(Number(args.closure))
            ? Math.max(0, Math.min(1, Number(args.closure)))
            : undefined;
          const compliance = Number.isFinite(Number(args.compliance))
            ? Math.max(0, Math.min(1, Number(args.compliance)))
            : 0.85;

          this.controller.setHandPreset(preset, closure, compliance);
          await waitSimSeconds(this.controller, 0.44, 65000, signal);

          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              preset,
              closure: closure ?? null,
              compliance,
              heldBerryId: snap.hand.heldBerryId,
              gripSqueezeForceN: round3(snap.hand.gripSqueezeForceN),
              harvestStats: snap.harvest,
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'move_base': {
          const bodyHeight = Number.isFinite(Number(args.bodyHeight))
            ? Math.max(0.24, Math.min(0.44, Number(args.bodyHeight)))
            : undefined;
          const bodyPitch = Number.isFinite(Number(args.bodyPitch))
            ? Math.max(-0.25, Math.min(0.25, Number(args.bodyPitch)))
            : undefined;
          const bodyRoll = Number.isFinite(Number(args.bodyRoll))
            ? Math.max(-0.22, Math.min(0.22, Number(args.bodyRoll)))
            : undefined;

          if (bodyHeight !== undefined || bodyPitch !== undefined || bodyRoll !== undefined) {
            this.controller.setBasePose({ bodyHeight, bodyPitch, bodyRoll });
          }

          const vx = Number.isFinite(Number(args.vx))
            ? Math.max(-0.55, Math.min(0.55, Number(args.vx)))
            : 0;
          const vy = Number.isFinite(Number(args.vy))
            ? Math.max(-0.35, Math.min(0.35, Number(args.vy)))
            : 0;
          const yawRate = Number.isFinite(Number(args.yawRate))
            ? Math.max(-0.9, Math.min(0.9, Number(args.yawRate)))
            : 0;
          const durationMs = Number.isFinite(Number(args.durationMs))
            ? Math.max(100, Math.min(3000, Math.round(Number(args.durationMs))))
            : 600;

          // The engine stops the base dead when the carried arm/hand or the platform would penetrate a rigid
          // obstacle (post, crossbar, wire, raised bed); stop waiting as soon as that happens.
          const baseBlocked = () => Boolean(this.controller.getBaseCollisionState?.()?.blocked);
          let baseCol: BaseCollisionState | null = null;
          if (Math.abs(vx) > 0.005 || Math.abs(vy) > 0.005 || Math.abs(yawRate) > 0.005) {
            // Drive in simulation time (not wall clock) so software WebGL travels the exact distance
            this.controller.setBaseVelocity({ vx, vy, yawRate });
            try {
              await waitSimSeconds(
                this.controller,
                durationMs / 1000,
                Math.max(75000, durationMs * 40),
                signal,
                (_s, elapsedSim) => elapsedSim >= 0.05 && baseBlocked(),
              );
              // Read before the stop command below (a new base command clears the blocked latch)
              baseCol = this.controller.getBaseCollisionState?.() ?? null;
            } finally {
              this.controller.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 }, 0);
            }
          } else {
            await waitSimSeconds(this.controller, 0.35, 65000, signal);
            baseCol = this.controller.getBaseCollisionState?.() ?? null;
          }

          const snap = this.controller.getState();
          const blocked = Boolean(baseCol?.blocked);
          return {
            ok: true,
            capturedImages,
            result: {
              position: roundVec3(snap.base.position),
              yawRad: round3(snap.base.yaw),
              bodyHeightM: round3(snap.base.bodyHeight),
              binDropPos: roundVec3(snap.binWorldPos),
              blockedByCollision: blocked,
              contactRole: blocked ? (baseCol?.contactRole ?? null) : null,
              contactLink: blocked ? (baseCol?.contactLink ?? null) : null,
            },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'set_wrist_led': {
          const on = Boolean(args.on);
          this.controller.setWristLed(on);
          await sleepAbortable(120, signal);
          return {
            ok: true,
            capturedImages,
            result: { wristLedOn: on },
            durationMs: Math.round(performance.now() - startMs),
          };
        }

        case 'finish_task': {
          const summary =
            typeof args.summary === 'string' && args.summary.trim().length > 0
              ? args.summary.trim()
              : 'Harvesting mission finished.';
          const snap = this.controller.getState();
          return {
            ok: true,
            capturedImages,
            result: {
              finished: true,
              summary,
              harvestStats: snap.harvest,
            },
            durationMs: Math.round(performance.now() - startMs),
            finished: true,
            finishSummary: summary,
          };
        }

        default:
          return {
            ok: false,
            capturedImages,
            result: { error: `Unknown tool: ${name}` },
            durationMs: Math.round(performance.now() - startMs),
          };
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw err;
      }
      return {
        ok: false,
        capturedImages,
        result: { error: err instanceof Error ? err.message : String(err) },
        durationMs: Math.round(performance.now() - startMs),
      };
    }
  }
}
