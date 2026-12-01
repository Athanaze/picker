import * as THREE from 'three';
import {
  SO101_JOINT_LIMITS,
  SO101_JOINT_NAMES,
  type AmazingHandState,
  type DebugContactPoint,
  type FingerName,
  type GraspPreset,
  type HandFingerTargets,
  type IKTarget,
  type IPhysicsWorld,
  type IRobotAssemblyModule,
  type JointAxisState,
  type RigidCollisionState,
  type RigidPenetrationProbe,
  type SO101JointName,
  type SO101JointState,
  type SO101JointTargets,
  type SolidCollisionPrimitive,
  type TactileGripTelemetry,
  type WorldPose,
} from '../types/sim';
import { AmazingHand } from './AmazingHand';
import {
  createRigidContactHit,
  evalRobotPoolVsRigidObstacles,
  RigidColliderPool,
  RigidPairGuard,
  type RigidContactHit,
} from './RigidCollision';
import { GRASP_CENTER_IN_WRIST_ROLL, RobotKinematics, STS3215_NO_LOAD_SPEED_RAD_S } from './RobotKinematics';
import { createRobotMaterialLibrary, type RobotMaterialLibrary } from './RobotTextures';
import { SO101Arm } from './SO101Arm';
import { WristAdapter } from './WristAdapter';

export { AmazingHand } from './AmazingHand';
export { CAD_PATHS, attachStlWithFallback, loadStlGeometry } from './cadLoader';
export {
  boxVsBoxPenetration,
  capsuleVsBoxPenetration,
  capsuleVsCapsulePenetration,
  createRigidContactHit,
  evalPrimitivePairPenetration,
  evalRobotPoolVsRigidObstacles,
  RigidColliderPool,
  RigidPairGuard,
} from './RigidCollision';
export type { RigidContactHit, RigidPrimitiveSlot } from './RigidCollision';
export { GRASP_CENTER_IN_WRIST_ROLL, RobotKinematics, SO101_URDF_JOINTS, STS3215_NO_LOAD_SPEED_RAD_S } from './RobotKinematics';
export { createLeRobotStickerTexture, createRobotMaterialLibrary } from './RobotTextures';
export type { RobotMaterialLibrary } from './RobotTextures';
export { SO101Arm } from './SO101Arm';
export { WRIST_ADAPTER_LENGTH_M, WristAdapter } from './WristAdapter';
export type { OpticalBasis } from './WristAdapter';

/**
 * Clean pre-inspection ready-to-harvest joint posture:
 * - Facing `+X` toward the hero raspberry row (`shoulder_pan = 0`)
 * - Pulled back cleanly to a foliage-free inspection standoff (`eePos ≈ [0.248, 0.577, -0.11]`,
 *   ~12–15 cm clear of canopy leaves, zero `t=0` finger contact!)
 * - Graceful elbow-back silhouette showcasing the LeRobot sticker cleanly while giving
 *   Wrist Cam a panoramic unobstructed view of the ripe berry clusters ahead!
 */
const DEFAULT_READY_JOINTS: Record<SO101JointName, number> = {
  shoulder_pan: 0.0,
  shoulder_lift: -1.40,
  elbow_flex: 0.55,
  wrist_flex: 1.05,
  wrist_roll: 0.0,
};

/** Hard rigid-contact stopping tolerance for arm links & hand (0.8 mm — strictly <= 1 mm!) */
export const RIGID_ARM_CONTACT_TOL_M = 0.0008;
/**
 * Sim time (s) a rigid contact must persist WITHOUT meaningful progress toward the commanded target before
 * `RigidCollisionState.stalled` is confirmed (a per-joint slide off a rim is `contact`/`sliding`, never `stalled`).
 */
export const RIGID_STALL_CONFIRM_SEC = 0.15;
/**
 * "Meaningful progress" = lever-weighted joint/finger travel toward the commanded target of >= 12 mm/s
 * (0.2 mm per 60 FPS frame, scaled by dt so the stall timer is frame-rate independent), or an arm step that
 * achieved >= half of its own proposed servo step (slow precise moves near a target are not mistaken for stalls),
 * measured both toward the target and as plain servo travel (a free joint overshooting / swinging back to its
 * target while another link rests on a rim is moving, not stalled).
 */
const RIGID_PROGRESS_MIN_SPEED_MPS = 0.012;
const RIGID_PROGRESS_MIN_FRACTION = 0.5;
/** Maximum swept distance of ANY robot collider core point per anti-tunneling sub-step (7.5 mm << 2 × 10.8 mm pad) */
const MAX_SWEEP_ARC_M = 0.0075;
/**
 * Hard cap on sweep sub-steps. The worst reachable single-frame slew (all 5 joints at vLim = 3.2 × 2.2 rad/s for
 * dt = 0.05 s) sweeps sum(lever) × 0.352 rad = 0.672 m -> 90 sub-steps, so 96 keeps EVERY check <= 7.5 mm.
 */
const MAX_SWEEP_SUBSTEPS = 96;
/**
 * Per-joint lever arms (m): max distance from each joint axis to any downstream collider core point (capsule
 * endpoints / palm box corners), measured over 6000 random joint + finger poses (0.553, 0.523, 0.408, 0.273,
 * 0.115) plus margin. Summing |dq_i| * lever_i upper-bounds any point's swept arc for a simultaneous 5-joint slew,
 * so coupled multi-joint moves can never under-sample the sweep.
 */
const JOINT_LEVER_M: readonly number[] = [0.56, 0.53, 0.42, 0.28, 0.12];
/** Non-deepening tolerance (0.1 µm): absorbs float noise without allowing measurable cross-frame creep */
const RIGID_MONOTONIC_EPS_M = 1e-7;
/**
 * Velcro escape (resting contact whose only way out first bumps a few µm deeper): absolute penetration cap a
 * resting contact may reach while traversing a lookahead-validated escape path (0.95 mm, strictly < 1 mm).
 */
const RIGID_ESCAPE_CAP_M = 0.00095;
/** Pairs deeper than this (0.75 mm) count as the resting contact that may use escape slack */
const RIGID_ESCAPE_REST_FLOOR_M = RIGID_ARM_CONTACT_TOL_M - 0.00005;
/**
 * Lookahead horizon & spacing (lever-weighted m of travel toward the target) for escape validation. A bump of
 * the full 0.15 mm slack on a 0.3–0.5 m lever returns to its start depth within ~20–30 mm, hence 32 mm.
 */
const RIGID_ESCAPE_LOOKAHEAD_M = 0.032;
const RIGID_ESCAPE_SAMPLE_M = 0.001;
/** Max travel of one escape episode; afterwards slack is locked out until the contact is back at tolerance */
const RIGID_ESCAPE_MAX_TRAVEL_M = 0.064;
/** Cool-down (sim s) after a failed escape lookahead (genuine blocks cost ~1 probe burst per 0.1 s, not per frame) */
const RIGID_ESCAPE_RETRY_SEC = 0.1;
/** Nominal servo velocity (rad/s) at speed 1.0 — mirrors RobotKinematics.stepJointAxis' default maxVel */
const STS_MAX_VEL_RAD_S = 3.2;
/** Per-joint sliding order when the coupled sweep stalls: lift/retreat joints first, then pan & roll */
const SLIDE_JOINT_ORDER: readonly number[] = [1, 2, 3, 0, 4];
/** Coupled-sweep progress below which the per-joint unblocked-DOF sliding pass runs */
const SLIDE_TRIGGER_FRACTION = 0.05;

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

/**
 * Complete Integrated Robotics Assembly:
 *   SO-101 5-DOF Follower Arm + Flanged Wrist Adapter (with Wrist Cam & LED) +
 *   Pollen Robotics 8-DOF 4-Finger Amazing Hand + DLS IK + Rapier3D Physics Sync.
 */
export class RobotAssembly implements IRobotAssemblyModule {
  public readonly group: THREE.Group;
  public readonly arm: SO101Arm;
  public readonly wristAdapter: WristAdapter;
  public readonly hand: AmazingHand;
  public readonly kinematics: RobotKinematics;

  private readonly materials: RobotMaterialLibrary;
  private readonly joints: Record<SO101JointName, JointAxisState>;

  private ikTarget: IKTarget | null = null;
  private ikReachable = true;
  private ikErrorM = 0;
  private moveSpeedMultiplier = 1.0;

  private readonly prevGraspPos = new THREE.Vector3();
  private readonly currGraspPos = new THREE.Vector3();
  private readonly smoothedHandVel = new THREE.Vector3();
  private hasPrevGraspPos = false;

  private readonly _invBaseMat = new THREE.Matrix4();
  private readonly _localTarget = new THREE.Vector3();
  private readonly _eePos = new THREE.Vector3();
  private readonly _eeQuat = new THREE.Quaternion();

  // Zero-allocation rigid-contact motion blocking pools & scratch buffers
  // (96 slots: Orchard + AgriPup-Q12 emits 54–55 rigid obstacles + rigid trellis wires, so the pool never grows mid-run)
  private readonly rigidObstacles = new RigidColliderPool(96);
  private readonly robotRigidPool = new RigidColliderPool(24);
  /** Per-(robot collider, obstacle) non-deepening rule (24 robot rows × 96 obstacle columns) */
  private readonly rigidGuard = new RigidPairGuard(
    RIGID_ARM_CONTACT_TOL_M,
    RIGID_MONOTONIC_EPS_M,
    RIGID_ESCAPE_CAP_M,
    RIGID_ESCAPE_REST_FLOOR_M,
    24,
    96,
  );
  private readonly rigidCollisionState: RigidCollisionState = {
    stalled: false,
    contact: false,
    sliding: false,
    noProgressSec: 0,
    contactRole: null,
    contactLink: null,
    maxPenetrationM: 0,
    fingersContact: false,
    fingersStalled: false,
    fingerContactRole: null,
    fingerContactLink: null,
  };
  /** Finger-only stall timer (s): fingers stopped by a rigid obstacle with no finger progress */
  private fingerNoProgressSec = 0;
  private readonly _penProbe: RigidPenetrationProbe = { maxPenM: 0, role: null, link: null, obstacleId: null };
  private readonly _penProbeHit: RigidContactHit = createRigidContactHit();
  /** Internal sim clock (s) for escape cool-downs (independent of the caller's elapsedSec) */
  private _simClockSec = 0;
  /** Escape episode: slack used since the last frame that started at/below tolerance */
  private _escActive = false;
  /** Escape slack locked out (command changed mid-escape or travel budget spent) until back at tolerance */
  private _escLocked = false;
  private _escTravelM = 0;
  private _escRetryAtSec = 0;
  private readonly _escDir = new Float64Array(5);
  private readonly _prevJoints = new Float64Array(5);
  private readonly _nextJoints = new Float64Array(5);
  private readonly _nextVels = new Float64Array(5);
  private readonly _evalJointRecord: Record<SO101JointName, number> = {
    shoulder_pan: 0,
    shoulder_lift: 0,
    elbow_flex: 0,
    wrist_flex: 0,
    wrist_roll: 0,
  };
  private readonly _probeHit: RigidContactHit = createRigidContactHit();
  private readonly _bestHit: RigidContactHit = createRigidContactHit();
  private readonly _sweepFrom = new Float64Array(5);
  private readonly _sweepTo = new Float64Array(5);
  private readonly _committed = new Float64Array(5);
  private readonly _jointBlocked = new Uint8Array(5);
  private _sweepBlocked = false;
  private _sweepEndPen = 0;

  constructor(physics?: IPhysicsWorld) {
    this.group = new THREE.Group();
    this.group.name = 'RobotAssembly_SO101_AmazingHand';

    this.materials = createRobotMaterialLibrary();
    this.kinematics = new RobotKinematics();

    // 1. SO-101 5-DOF Follower Arm (no default gripper)
    this.arm = new SO101Arm(this.materials, physics);
    this.group.add(this.arm.group);

    // 2. SO-101-to-Amazing-Hand Flanged Wrist Adapter + Wrist Cam + LED Work-Light
    this.wristAdapter = new WristAdapter(this.materials);
    this.arm.getWristMountGroup().add(this.wristAdapter.group);

    // 3. Pollen Robotics 8-DOF 4-Finger Amazing Hand bolted to Wrist Adapter socket
    this.hand = new AmazingHand(this.materials, physics);
    this.wristAdapter.getHandMountGroup().add(this.hand.group);

    // 4. Initialize joint axis states at poised harvest-ready posture
    const joints = {} as Record<SO101JointName, JointAxisState>;
    for (const name of SO101_JOINT_NAMES) {
      const lim = SO101_JOINT_LIMITS[name];
      const initVal = DEFAULT_READY_JOINTS[name];
      joints[name] = {
        name,
        target: initVal,
        actual: initVal,
        velocity: 0,
        load: 0.08,
        min: lim.min,
        max: lim.max,
      };
    }
    this.joints = joints;

    this.applyCurrentJoints();
    this.syncAllPhysics();
  }

  private getCurrentJointRecord(): Record<SO101JointName, number> {
    return {
      shoulder_pan: this.joints.shoulder_pan.actual,
      shoulder_lift: this.joints.shoulder_lift.actual,
      elbow_flex: this.joints.elbow_flex.actual,
      wrist_flex: this.joints.wrist_flex.actual,
      wrist_roll: this.joints.wrist_roll.actual,
    };
  }

  private applyCurrentJoints(): void {
    this._evalJointRecord.shoulder_pan = this.joints.shoulder_pan.actual;
    this._evalJointRecord.shoulder_lift = this.joints.shoulder_lift.actual;
    this._evalJointRecord.elbow_flex = this.joints.elbow_flex.actual;
    this._evalJointRecord.wrist_flex = this.joints.wrist_flex.actual;
    this._evalJointRecord.wrist_roll = this.joints.wrist_roll.actual;
    this.arm.setJointAngles(this._evalJointRecord);
  }

  /** Apply interpolated joint fraction between _sweepFrom and _sweepTo with zero allocations */
  private applySweepFraction(frac: number): void {
    const f = this._sweepFrom;
    const t = this._sweepTo;
    const r = this._evalJointRecord;
    r.shoulder_pan = f[0] + (t[0] - f[0]) * frac;
    r.shoulder_lift = f[1] + (t[1] - f[1]) * frac;
    r.elbow_flex = f[2] + (t[2] - f[2]) * frac;
    r.wrist_flex = f[3] + (t[3] - f[3]) * frac;
    r.wrist_roll = f[4] + (t[4] - f[4]) * frac;
    this.arm.setJointAngles(r);
  }

  /**
   * Continuous anti-tunneling sweep `_sweepFrom -> _sweepTo` against cached rigid obstacles.
   *
   * Sub-steps are budgeted from the 5-joint lever-arm sum (every robot collider core point moves <= 7.5 mm per
   * check), and acceptance is the per-pair NON-DEEPENING rule of `rigidGuard` (begun/rebased by the caller at the
   * sweep's start pose): a (robot collider, obstacle) pair that started at/below the 0.8 mm tolerance is blocked as
   * soon as it exceeds it; a pair already deeper (e.g. after a platform heave) may only stay level or get shallower;
   * in escape mode a resting-contact pair may rise to RIGID_ESCAPE_CAP_M. The accepted pose therefore never ends
   * deeper than its pair limit (zero cross-frame creep), poses already in contact can always lift/slide out, and a
   * deep contact on one link never licenses another link to sink into a different obstacle.
   * Returns the largest accepted fraction in [0, 1]; sets `_sweepBlocked`, `_sweepEndPen` (global max penetration at
   * the accepted pose) and `_bestHit` (the blocking pair's link/role/obstacle).
   */
  private sweepRigidPath(startPen: number, bisectIters: number): number {
    let arcM = 0;
    for (let i = 0; i < 5; i++) {
      arcM += Math.abs(this._sweepTo[i] - this._sweepFrom[i]) * JOINT_LEVER_M[i];
    }
    this._sweepBlocked = false;
    this._sweepEndPen = startPen;
    if (arcM < 1e-7) return 1;

    const guard = this.rigidGuard;
    const numSweep = Math.max(1, Math.min(MAX_SWEEP_SUBSTEPS, Math.ceil(arcM / MAX_SWEEP_ARC_M)));
    let lastPen = startPen;
    let tLo = 0;
    let tHi = 1;

    for (let s = 1; s <= numSweep; s++) {
      const frac = s / numSweep;
      this.applySweepFraction(frac);
      const pen = this.evalGuardedPose();
      if (guard.violated) {
        this._sweepBlocked = true;
        tLo = (s - 1) / numSweep;
        tHi = frac;
        this.copyBlockingHit();
        break;
      }
      guard.accept();
      lastPen = pen;
    }

    if (!this._sweepBlocked) {
      this._sweepEndPen = lastPen;
      return 1;
    }

    // Bisection on [tLo, tHi] (8 iterations ≈ 0.03 mm precision at the 7.5 mm sub-step budget)
    let penLo = lastPen;
    for (let iter = 0; iter < bisectIters; iter++) {
      const tMid = 0.5 * (tLo + tHi);
      this.applySweepFraction(tMid);
      const penMid = this.evalGuardedPose();
      if (guard.violated) {
        tHi = tMid;
        this.copyBlockingHit();
      } else {
        guard.accept();
        tLo = tMid;
        penLo = penMid;
      }
    }
    this._sweepEndPen = penLo;
    return tLo;
  }

  private copyBlockingHit(): void {
    const v = this.rigidGuard.violHit;
    this._bestHit.maxPenetrationM = v.maxPenetrationM;
    this._bestHit.contactRole = v.contactRole;
    this._bestHit.contactLink = v.contactLink;
    this._bestHit.contactObstacleId = v.contactObstacleId;
  }

  /** Clears stale stall telemetry when a fresh joint/IK (`armCommand`) or finger command is issued */
  private clearRigidStall(armCommand: boolean): void {
    const st = this.rigidCollisionState;
    st.stalled = false;
    st.sliding = false;
    st.noProgressSec = 0;
    st.contactRole = null;
    st.contactLink = null;
    if (!armCommand) {
      st.fingersStalled = false;
      st.fingerContactRole = null;
      st.fingerContactLink = null;
      this.fingerNoProgressSec = 0;
    }
    if (armCommand) {
      // A new arm command mid-escape may not re-use the slack (no ratcheting); a failed lookahead may retry at once
      if (this._escActive) this._escLocked = true;
      this._escRetryAtSec = 0;
    }
  }

  /** Full reset of stall + escape bookkeeping (reset / replay scrubbing) */
  private resetRigidState(): void {
    const st = this.rigidCollisionState;
    st.stalled = false;
    st.contact = false;
    st.sliding = false;
    st.noProgressSec = 0;
    st.contactRole = null;
    st.contactLink = null;
    st.maxPenetrationM = 0;
    st.fingersContact = false;
    st.fingersStalled = false;
    st.fingerContactRole = null;
    st.fingerContactLink = null;
    this.fingerNoProgressSec = 0;
    this._escActive = false;
    this._escLocked = false;
    this._escTravelM = 0;
    this._escRetryAtSec = 0;
  }

  /** Refreshes all 20 robot solid primitives into `robotRigidPool` via fast spine-only matrices (zero alloc) */
  private refreshRobotRigidPool(): void {
    this.group.updateWorldMatrix(true, false);
    this.arm.updateColliderMatrices();
    this.wristAdapter.updateColliderMatrices();
    this.hand.updateColliderMatrices();
    this.robotRigidPool.clear();
    this.arm.fillRigidPrimitives(this.robotRigidPool, true);
    this.wristAdapter.fillRigidPrimitives(this.robotRigidPool, true);
    this.hand.fillRigidPrimitives(this.robotRigidPool, true);
  }

  /** Evaluates all 20 robot solid primitives against cached rigid obstacles (global max, zero alloc) */
  private evalCurrentPoseRigidPenetration(outHit: RigidContactHit): number {
    this.refreshRobotRigidPool();
    return evalRobotPoolVsRigidObstacles(this.robotRigidPool, this.rigidObstacles, outHit);
  }

  /** Begins the per-pair guard at the current (start) pose; returns the global max penetration */
  private beginRigidGuard(slackMode: boolean): number {
    this.refreshRobotRigidPool();
    return this.rigidGuard.begin(this.robotRigidPool, this.rigidObstacles, this._probeHit, slackMode);
  }

  /** Guarded sample of the current pose (sets `rigidGuard.violated`); returns the global max penetration */
  private evalGuardedPose(): number {
    this.refreshRobotRigidPool();
    return this.rigidGuard.evaluate(this.robotRigidPool, this.rigidObstacles, this._probeHit);
  }

  public setRigidObstacles(prims: SolidCollisionPrimitive[]): void {
    this.rigidObstacles.loadFromSolidPrimitives(prims);
  }

  public getRigidCollisionState(): RigidCollisionState {
    const st = this.rigidCollisionState;
    return {
      stalled: st.stalled,
      contact: st.contact,
      sliding: st.sliding,
      noProgressSec: st.noProgressSec,
      contactRole: st.contactRole,
      contactLink: st.contactLink,
      maxPenetrationM: st.maxPenetrationM,
      fingersContact: st.fingersContact,
      fingersStalled: st.fingersStalled,
      fingerContactRole: st.fingerContactRole,
      fingerContactLink: st.fingerContactLink,
    };
  }

  /** Zero-allocation view of the live rigid-collision telemetry (read immediately; changes every update) */
  public peekRigidCollisionState(): Readonly<RigidCollisionState> {
    return this.rigidCollisionState;
  }

  /**
   * Evaluates the CURRENT joint/finger pose with the CURRENT mount transform against the CURRENT rigid obstacle
   * set (callers call setBaseMountTransform + setRigidObstacles first), e.g. to collision-check a base/platform
   * step before committing it. Returns a reused object (zero allocation); does not touch stall telemetry.
   */
  public probeRigidPenetration(): RigidPenetrationProbe {
    const out = this._penProbe;
    out.maxPenM = 0;
    out.role = null;
    out.link = null;
    out.obstacleId = null;
    if (this.rigidObstacles.count === 0) return out;
    this.applyCurrentJoints();
    const hit = this._penProbeHit;
    out.maxPenM = this.evalCurrentPoseRigidPenetration(hit);
    out.role = hit.contactRole;
    out.link = hit.contactLink;
    out.obstacleId = hit.contactObstacleId;
    return out;
  }

  private syncAllPhysics(): void {
    this.arm.syncPhysics();
    this.hand.syncPhysics();
  }

  public setBaseMountTransform(pose: WorldPose): void {
    this.group.position.copy(pose.position);
    this.group.quaternion.copy(pose.quaternion);
    // Own world matrix only: every collision / kinematics reader refreshes the spine it needs
    // (refreshRobotRigidPool, hand.update, getSolidColliders, syncPhysics) and the renderer refreshes the visuals
    this.group.updateWorldMatrix(true, false);
  }

  public setJointTargets(targets: SO101JointTargets): void {
    this.ikTarget = null;
    this.moveSpeedMultiplier = 1.0;
    this.clearRigidStall(true);
    for (const name of SO101_JOINT_NAMES) {
      const val = targets[name];
      if (val === undefined || !Number.isFinite(val)) continue;
      const j = this.joints[name];
      j.target = clamp(val, j.min, j.max);
    }
  }

  public setIKTarget(
    target: IKTarget,
  ): { reachable: boolean; errorM: number; solution: Record<SO101JointName, number> } {
    this.group.updateWorldMatrix(true, false);

    if (target.frame === 'robot') {
      this._localTarget.set(target.x, target.y, target.z);
    } else {
      // Default frame: 'world' -> convert world target into SO-101 arm-base local space
      this._invBaseMat.copy(this.group.matrixWorld).invert();
      this._localTarget.set(target.x, target.y, target.z).applyMatrix4(this._invBaseMat);
    }

    const res = this.kinematics.solveIKLocal({
      targetPos: this._localTarget,
      targetPitch: target.pitch,
      targetRoll: target.roll,
      currentJoints: this.getCurrentJointRecord(),
      graspLocalOffset: GRASP_CENTER_IN_WRIST_ROLL,
    });

    this.ikTarget = { ...target };
    this.ikReachable = res.reachable;
    this.ikErrorM = res.errorM;
    this.moveSpeedMultiplier = clamp(target.speed ?? 1.0, 0.15, 2.2);
    this.clearRigidStall(true);

    for (const name of SO101_JOINT_NAMES) {
      const j = this.joints[name];
      j.target = clamp(res.solution[name], j.min, j.max);
    }

    return {
      reachable: res.reachable,
      errorM: res.errorM,
      solution: res.solution,
    };
  }

  public clearIKTarget(): void {
    this.ikTarget = null;
  }

  public setHandFingers(targets: HandFingerTargets): void {
    this.clearRigidStall(false);
    this.hand.setFingers(targets);
  }

  public setHandPreset(preset: GraspPreset, closure?: number, compliance?: number): void {
    this.clearRigidStall(false);
    this.hand.setPreset(preset, closure, compliance);
  }

  public setWristLed(on: boolean): void {
    this.wristAdapter.setLedOn(on);
  }

  public setHeldBerry(berryId: string | null): void {
    this.hand.setHeldBerry(berryId);
  }

  public getWristCameraTransform(out?: WorldPose): WorldPose {
    return this.wristAdapter.getWristCameraWorldPose(out);
  }

  /** World-space orthonormal optical basis of Wrist Cam for eye-in-hand visual servoing */
  public getWristOpticalBasis(): {
    origin: THREE.Vector3;
    forward: THREE.Vector3;
    right: THREE.Vector3;
    up: THREE.Vector3;
  } {
    return this.wristAdapter.getWristOpticalBasis();
  }

  /** Realistic sensor-only Feetech SCS0009 tactile contact & grasp telemetry (ZERO oracle IDs) */
  public getTactileGripTelemetry(): TactileGripTelemetry {
    return this.hand.getTactileTelemetry();
  }

  /**
   * Emits exact world-space solid collision capsules for all 5 SO-101 arm links,
   * wrist adapter + low-profile camera pod, Amazing Hand palm, and all 8 finger phalanges
   * (with fingerIndex & inward padNormal on distal rubber pads) for true soft-body contact & leaf parting.
   */
  public getSolidColliders(): SolidCollisionPrimitive[] {
    this.group.updateWorldMatrix(true, true);
    return [
      ...this.arm.getSolidColliders(),
      ...this.wristAdapter.getSolidColliders(),
      ...this.hand.getSolidColliders(),
    ];
  }

  /**
   * Routes real per-finger viscoelastic berry reaction forces (N) & contact penetration depths (m)
   * from @plant-physics into Amazing Hand hard non-penetration surface stops, compliant servo
   * yielding, and optional crimson raspberry-juice pad staining.
   */
  public setExternalFingerContacts(
    forcesN: [number, number, number, number],
    stainRupture?: boolean,
    fingerStains?: [boolean, boolean, boolean, boolean],
    contactDepthM?: [number, number, number, number],
    contacts?: ReadonlyArray<DebugContactPoint>,
  ): void {
    this.hand.setExternalFingerContacts(forcesN, stainRupture, fingerStains, contactDepthM, contacts);
  }

  /** Instantaneously pose SO-101 arm + Amazing Hand + LED for Read-Only Trace Replay scrubbing */
  public setReplayPose(
    armJoints: [number, number, number, number, number],
    handFingers: Array<{ flex: number; abduct: number }>,
    wristLedOn: boolean,
  ): void {
    this.ikTarget = null;
    for (let i = 0; i < SO101_JOINT_NAMES.length && i < armJoints.length; i++) {
      const name = SO101_JOINT_NAMES[i];
      const j = this.joints[name];
      const v = clamp(armJoints[i], j.min, j.max);
      j.actual = v;
      j.target = v;
      j.velocity = 0;
    }
    this.applyCurrentJoints();
    this.hand.setImmediateFingers(handFingers);
    this.wristAdapter.setLedOn(wristLedOn);
    this.group.updateWorldMatrix(true, true);
    this.resetRigidState();
  }

  public getGraspCenterWorldPos(out?: THREE.Vector3): THREE.Vector3 {
    return this.hand.getGraspCenterWorldPos(out);
  }

  /** World position of the IK tool point (anatomical grasp pocket, closure-independent) */
  public getIKToolWorldPos(out: THREE.Vector3): THREE.Vector3 {
    return this.hand.getIKPocketWorldPos(out);
  }

  public getFingertipPositions(): Record<FingerName, THREE.Vector3> {
    return this.hand.getFingertipPositions();
  }

  public getGripInteraction(): {
    graspCenter: THREE.Vector3;
    closure: number;
    squeezeForceN: number;
    compliance: number;
    handVelocity: THREE.Vector3;
  } {
    const graspCenter = this.hand.getGraspCenterWorldPos(new THREE.Vector3());
    return {
      graspCenter,
      closure: this.hand.getMeanGraspClosure(),
      squeezeForceN: this.hand.getSqueezeForceN(),
      compliance: this.hand.getCompliance(),
      handVelocity: this.smoothedHandVel.clone(),
    };
  }

  public getArmState(): SO101JointState {
    this.getGraspCenterWorldPos(this._eePos);
    const wristPose = this.arm.getWristMountWorldPose({
      position: new THREE.Vector3(),
      quaternion: this._eeQuat,
    });

    const clonedJoints = {} as Record<SO101JointName, JointAxisState>;
    for (const name of SO101_JOINT_NAMES) {
      const j = this.joints[name];
      clonedJoints[name] = { ...j };
    }

    return {
      joints: clonedJoints,
      endEffectorPos: [this._eePos.x, this._eePos.y, this._eePos.z],
      endEffectorQuat: [
        wristPose.quaternion.x,
        wristPose.quaternion.y,
        wristPose.quaternion.z,
        wristPose.quaternion.w,
      ],
      ikTarget: this.ikTarget ? { ...this.ikTarget } : null,
      ikReachable: this.ikReachable,
      ikErrorM: this.ikErrorM,
      wristLedOn: this.wristAdapter.isLedOn(),
      cadLoaded: this.arm.isCadLoaded() || this.hand.isCadLoaded(),
    };
  }

  public getHandState(): AmazingHandState {
    return this.hand.getState();
  }

  public reset(): void {
    this.ikTarget = null;
    this.ikReachable = true;
    this.ikErrorM = 0;
    this.moveSpeedMultiplier = 1.0;
    this.hasPrevGraspPos = false;
    this.smoothedHandVel.set(0, 0, 0);

    for (const name of SO101_JOINT_NAMES) {
      const j = this.joints[name];
      j.target = DEFAULT_READY_JOINTS[name];
      j.actual = DEFAULT_READY_JOINTS[name];
      j.velocity = 0;
      j.load = 0.08;
    }

    this.wristAdapter.setLedOn(false);
    this.hand.reset();
    this.resetRigidState();
    this.applyCurrentJoints();
    this.syncAllPhysics();
  }

  /**
   * Velcro escape for a resting contact (~0.8 mm) whose only way out first bumps a few µm deeper.
   *
   * Runs only when the coupled sweep AND the per-joint slide pass made no meaningful progress. Re-classifies the
   * stuck pose in slack mode (pairs in (0.75, 0.95] mm become SLACK), then probes ahead along the straight joint
   * line toward the commanded target — coupled first, then each joint alone in slide order. A line qualifies only
   * if, within RIGID_ESCAPE_LOOKAHEAD_M of travel, no FREE/DEEP pair breaks its normal rule, the resting contacts
   * never exceed RIGID_ESCAPE_CAP_M, and they come back to a depth the normal rule accepts. This frame's servo
   * step is then committed along that line (never past the validated point, exactly capped by bisection).
   * Genuine blocks (path >= ~1 mm deep) fail every lookahead and stay blocked. Returns true if the arm moved;
   * `_committed` / `_sweepEndPen` then hold the new pose and its global max penetration.
   */
  private tryRigidEscape(safeDt: number): boolean {
    const guard = this.rigidGuard;
    // Never drive any servo faster than its STS3215 velocity limit along the escape line
    const maxJointStep =
      Math.min(STS3215_NO_LOAD_SPEED_RAD_S, STS_MAX_VEL_RAD_S * clamp(this.moveSpeedMultiplier, 0.1, 2.5)) * safeDt;
    for (let i = 0; i < 5; i++) {
      this._sweepFrom[i] = this._committed[i];
      this._sweepTo[i] = this._committed[i];
    }
    this.applySweepFraction(0);
    const pen0 = this.beginRigidGuard(true);
    if (guard.slackCount === 0) {
      this._escRetryAtSec = this._simClockSec + RIGID_ESCAPE_RETRY_SEC;
      return false;
    }

    for (let c = 0; c <= SLIDE_JOINT_ORDER.length; c++) {
      const only = c === 0 ? -1 : SLIDE_JOINT_ORDER[c - 1];
      let lineM = 0;
      let stepM = 0;
      for (let i = 0; i < 5; i++) {
        const use = only < 0 || i === only;
        const d = use ? this.joints[SO101_JOINT_NAMES[i]].target - this._committed[i] : 0;
        this._escDir[i] = d;
        lineM += Math.abs(d) * JOINT_LEVER_M[i];
        if (use) stepM += Math.abs(this._nextJoints[i] - this._prevJoints[i]) * JOINT_LEVER_M[i];
      }
      if (lineM < 1e-6 || stepM < 1e-9) continue;

      // Lookahead along committed -> target (fractions of the full line)
      for (let i = 0; i < 5; i++) this._sweepTo[i] = this._committed[i] + this._escDir[i];
      const horizonM = lineM < RIGID_ESCAPE_LOOKAHEAD_M ? lineM : RIGID_ESCAPE_LOOKAHEAD_M;
      const n = Math.max(1, Math.ceil(horizonM / RIGID_ESCAPE_SAMPLE_M));
      let validFrac = 0;
      for (let k = 1; k <= n; k++) {
        const frac = (k / n) * (horizonM / lineM);
        this.applySweepFraction(frac);
        this.evalGuardedPose();
        if (guard.violated) break;
        guard.accept();
        if (guard.slackAboveRef === 0) {
          validFrac = frac;
          break;
        }
      }
      guard.restore();
      if (validFrac <= 0) continue;

      // Commit this frame's servo step along the validated line (never past the validated point)
      const stepFrac = stepM / lineM;
      let commitFrac = stepFrac < validFrac ? stepFrac : validFrac;
      for (let i = 0; i < 5; i++) {
        const ad = Math.abs(this._escDir[i]);
        if (ad * commitFrac > maxJointStep) commitFrac = maxJointStep / ad;
      }
      for (let i = 0; i < 5; i++) this._sweepTo[i] = this._committed[i] + this._escDir[i] * commitFrac;
      const f = this.sweepRigidPath(pen0, 6);
      if (f <= 0) continue;
      for (let i = 0; i < 5; i++) {
        this._committed[i] = this._sweepFrom[i] + (this._sweepTo[i] - this._sweepFrom[i]) * f;
      }
      this._escActive = true;
      this._escTravelM += stepM * (commitFrac / stepFrac) * f;
      if (this._escTravelM > RIGID_ESCAPE_MAX_TRAVEL_M) this._escLocked = true;
      return true;
    }
    this._escRetryAtSec = this._simClockSec + RIGID_ESCAPE_RETRY_SEC;
    return false;
  }

  /** Lever-weighted joint-space travel (m) from `_prevJoints` to `q`, in any direction */
  private armTravelM(q: Float64Array): number {
    let m = 0;
    for (let i = 0; i < 5; i++) m += Math.abs(q[i] - this._prevJoints[i]) * JOINT_LEVER_M[i];
    return m;
  }

  /** Lever-weighted joint-space travel (m) toward the joint targets from `_prevJoints` to `q` */
  private armProgressTowardTargetM(q: Float64Array): number {
    let m = 0;
    for (let i = 0; i < 5; i++) {
      const t = this.joints[SO101_JOINT_NAMES[i]].target;
      m += (Math.abs(t - this._prevJoints[i]) - Math.abs(t - q[i])) * JOINT_LEVER_M[i];
    }
    return m;
  }

  public update(dt: number, _elapsedSec: number): void {
    const safeDt = Math.min(Math.max(dt, 0.0005), 0.05);
    this._simClockSec += safeDt;
    const minProgressM = RIGID_PROGRESS_MIN_SPEED_MPS * safeDt;

    // 1. Compute proposed STS3215 joint step for all 5 SO-101 axes
    let anyJointMotion = false;
    for (let i = 0; i < SO101_JOINT_NAMES.length; i++) {
      const name = SO101_JOINT_NAMES[i];
      const j = this.joints[name];
      this._prevJoints[i] = j.actual;
      const stepped = RobotKinematics.stepJointAxis(
        j.actual,
        j.velocity,
        j.target,
        safeDt,
        this.moveSpeedMultiplier,
      );
      const nextVal = clamp(stepped.actual, j.min, j.max);
      this._nextJoints[i] = nextVal;
      this._nextVels[i] = stepped.velocity;
      if (Math.abs(nextVal - j.actual) > 1e-9) anyJointMotion = true;
    }
    const armProposedM = this.armProgressTowardTargetM(this._nextJoints);
    const armProposedTravelM = this.armTravelM(this._nextJoints);

    // 2. Rigid-obstacle anti-tunneling sweep + bisection (stops at <= 0.8 mm penetration, per collider/obstacle pair),
    //    followed by a per-joint unblocked-DOF sliding pass so a link resting on a rim never
    //    "velcro-locks" the whole arm: each servo that can still move without pushing deeper keeps moving,
    //    and a lookahead-validated escape when the only way out first bumps a few µm deeper.
    let armContact = false;
    let contactRole: string | null = null;
    let contactLink: string | null = null;
    let finalArmPenM = 0;
    this._jointBlocked.fill(0);

    if (this.rigidObstacles.count > 0) {
      for (let i = 0; i < 5; i++) {
        this._sweepFrom[i] = this._prevJoints[i];
        this._sweepTo[i] = this._nextJoints[i];
      }
      this.applySweepFraction(0);
      const startPen = this.beginRigidGuard(false);
      if (startPen <= RIGID_ARM_CONTACT_TOL_M) {
        // Back at tolerance: any escape episode is over
        this._escActive = false;
        this._escLocked = false;
        this._escTravelM = 0;
      }

      if (anyJointMotion) {
        this._bestHit.maxPenetrationM = 0;
        this._bestHit.contactRole = null;
        this._bestHit.contactLink = null;
        this._bestHit.contactObstacleId = null;
        const tCoupled = this.sweepRigidPath(startPen, 8);

        if (!this._sweepBlocked) {
          // Unblocked coupled sweep: commit the full STS3215 step on all 5 joints
          for (let i = 0; i < 5; i++) {
            const j = this.joints[SO101_JOINT_NAMES[i]];
            j.actual = this._nextJoints[i];
            j.velocity = this._nextVels[i];
          }
          finalArmPenM = this._sweepEndPen;
        } else {
          armContact = true;
          for (let i = 0; i < 5; i++) {
            this._committed[i] =
              this._prevJoints[i] + (this._nextJoints[i] - this._prevJoints[i]) * tCoupled;
          }
          let curPen = this._sweepEndPen;
          let role = this._bestHit.contactRole;
          let link = this._bestHit.contactLink;
          let escaped = false;

          if (tCoupled < SLIDE_TRIGGER_FRACTION) {
            // Per-joint unblocked-DOF sliding pass (lift/retreat joints first)
            for (let k = 0; k < SLIDE_JOINT_ORDER.length; k++) {
              const ji = SLIDE_JOINT_ORDER[k];
              const remaining = this._nextJoints[ji] - this._committed[ji];
              if (Math.abs(remaining) < 1e-9) continue;
              for (let i = 0; i < 5; i++) {
                this._sweepFrom[i] = this._committed[i];
                this._sweepTo[i] = this._committed[i];
              }
              this._sweepTo[ji] = this._nextJoints[ji];
              this.rigidGuard.rebase();
              const f = this.sweepRigidPath(curPen, 6);
              this._committed[ji] = this._sweepFrom[ji] + remaining * f;
              curPen = this._sweepEndPen;
              if (this._sweepBlocked) {
                this._jointBlocked[ji] = 1;
                role = this._bestHit.contactRole;
                link = this._bestHit.contactLink;
              }
            }
            // Still no meaningful progress: try the lookahead-validated velcro escape (cooled down after a miss)
            if (
              this.armProgressTowardTargetM(this._committed) < minProgressM &&
              !this._escLocked &&
              this._simClockSec >= this._escRetryAtSec &&
              this.tryRigidEscape(safeDt)
            ) {
              escaped = true;
              curPen = this._sweepEndPen;
            }
          } else {
            // Coupled sweep made real progress this frame: hold at contact; slide next frame if still pushing
            for (let i = 0; i < 5; i++) {
              if (Math.abs(this._nextJoints[i] - this._prevJoints[i]) > 1e-9) this._jointBlocked[i] = 1;
            }
          }

          const invDt = 1 / safeDt;
          for (let i = 0; i < 5; i++) {
            const j = this.joints[SO101_JOINT_NAMES[i]];
            j.actual = clamp(this._committed[i], j.min, j.max);
            if (escaped && Math.abs(this._committed[i] - this._prevJoints[i]) > 1e-9) {
              // Escaping servo keeps its realistic rate so the next frame's STS step continues the escape
              this._jointBlocked[i] = 0;
              j.velocity = (this._committed[i] - this._prevJoints[i]) * invDt;
              continue;
            }
            const reachedStep = !this._jointBlocked[i] && Math.abs(this._committed[i] - this._nextJoints[i]) < 1e-9;
            j.velocity = reachedStep ? this._nextVels[i] : 0;
          }
          finalArmPenM = curPen;
          contactRole = role;
          contactLink = link;
        }
      } else {
        // Stationary joints (already at target)
        finalArmPenM = startPen;
      }
      this.applyCurrentJoints();
    } else {
      // No rigid obstacles registered: commit unconstrained step directly
      for (let i = 0; i < SO101_JOINT_NAMES.length; i++) {
        const j = this.joints[SO101_JOINT_NAMES[i]];
        j.actual = this._nextJoints[i];
        j.velocity = this._nextVels[i];
      }
      this.applyCurrentJoints();
    }
    for (let i = 0; i < 5; i++) this._committed[i] = this.joints[SO101_JOINT_NAMES[i]].actual;
    const armProgressM = this.armProgressTowardTargetM(this._committed);
    const armTravelM = this.armTravelM(this._committed);

    // 3. Update realistic STS3215 servo loads (spike to 0.88–0.98 on driving joints when collision-stalled!)
    const armContactLoad = this.arm.queryArmContactLoad();
    for (let i = 0; i < SO101_JOINT_NAMES.length; i++) {
      const name = SO101_JOINT_NAMES[i];
      const j = this.joints[name];
      const gravityBias =
        name === 'shoulder_lift'
          ? 0.22 + 0.16 * Math.abs(Math.sin(j.actual))
          : name === 'elbow_flex'
            ? 0.16 + 0.12 * Math.abs(Math.cos(j.actual))
            : 0.07;
      const targetDemand = Math.abs(j.target - j.actual);
      const motionLoad = targetDemand * 0.45 + Math.abs(j.velocity) * 0.08;
      let load = clamp(gravityBias + motionLoad + armContactLoad * 0.4, 0, 1);
      if (this._jointBlocked[i]) {
        // This servo is driving into a rigid obstacle: realistic stall-current spike
        const drivingSpike = 0.90 + clamp(targetDemand * 0.4, 0, 0.08);
        if (drivingSpike > load) load = drivingSpike;
      }
      j.load = load;
    }

    // 4. Advance Amazing Hand 8-DOF fingers (soft-body berry compliance untouched + rigid surface stop!)
    this.hand.update(safeDt, this.rigidObstacles.count > 0 ? this.rigidObstacles : undefined);

    // Record live rigid collision telemetry across both arm & finger contacts.
    // `contact` = a rigid contact limited motion this frame; `stalled` only once that contact persisted for
    // RIGID_STALL_CONFIRM_SEC with no meaningful progress of the arm AND fingers toward their commanded targets
    // (a per-joint slide or escape off a rim is contact/sliding, never a stall).
    const fingerHit = this.hand.getLastFingerRigidHit();
    const fingerMotion = this.hand.getLastFingerRigidMotion();
    const st = this.rigidCollisionState;
    const contact = armContact || fingerMotion.contact;
    const madeProgress =
      armProgressM + fingerMotion.progressM >= minProgressM ||
      (armProposedM > 1e-6 && armProgressM >= RIGID_PROGRESS_MIN_FRACTION * armProposedM) ||
      (armTravelM >= minProgressM && armTravelM >= RIGID_PROGRESS_MIN_FRACTION * armProposedTravelM);
    if (contact && !madeProgress) st.noProgressSec += safeDt;
    else st.noProgressSec = 0;
    st.contact = contact;
    st.sliding = contact && madeProgress;
    st.stalled = contact && st.noProgressSec >= RIGID_STALL_CONFIRM_SEC - 1e-6;
    st.contactRole = armContact ? contactRole : fingerMotion.contact ? fingerHit.contactRole : null;
    st.contactLink = armContact ? contactLink : fingerMotion.contact ? fingerHit.contactLink : null;
    st.maxPenetrationM = Math.max(finalArmPenM, fingerHit.maxPenetrationM);
    // Finger-only stall (hand tools): a finger stopped by a rigid obstacle that makes no net progress
    if (fingerMotion.contact && fingerMotion.progressM < minProgressM) this.fingerNoProgressSec += safeDt;
    else this.fingerNoProgressSec = 0;
    st.fingersContact = fingerMotion.contact;
    st.fingersStalled = fingerMotion.contact && this.fingerNoProgressSec >= RIGID_STALL_CONFIRM_SEC - 1e-6;
    if (fingerMotion.contact) {
      st.fingerContactRole = fingerHit.contactRole;
      st.fingerContactLink = fingerHit.contactLink;
    } else {
      st.fingerContactRole = null;
      st.fingerContactLink = null;
    }

    // 5. Sync all kinematic Rapier3D bodies (arm links + palm + 8 finger phalanges)
    this.syncAllPhysics();

    // 6. Track smooth end-effector grasp velocity for realistic berry pull/detachment mechanics
    this.hand.getGraspCenterWorldPos(this.currGraspPos);
    if (this.hasPrevGraspPos) {
      const invDt = 1 / safeDt;
      const vx = (this.currGraspPos.x - this.prevGraspPos.x) * invDt;
      const vy = (this.currGraspPos.y - this.prevGraspPos.y) * invDt;
      const vz = (this.currGraspPos.z - this.prevGraspPos.z) * invDt;
      const alpha = Math.min(1, safeDt * 18);
      this.smoothedHandVel.x += (vx - this.smoothedHandVel.x) * alpha;
      this.smoothedHandVel.y += (vy - this.smoothedHandVel.y) * alpha;
      this.smoothedHandVel.z += (vz - this.smoothedHandVel.z) * alpha;
    } else {
      this.smoothedHandVel.set(0, 0, 0);
      this.hasPrevGraspPos = true;
    }
    this.prevGraspPos.copy(this.currGraspPos);
  }

  public dispose(): void {
    this.hand.dispose();
    this.wristAdapter.dispose();
    this.arm.dispose();
    this.materials.dispose();
  }
}

export function createRobotAssembly(physics?: IPhysicsWorld): IRobotAssemblyModule {
  return new RobotAssembly(physics);
}
