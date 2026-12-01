import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  CollisionGroups,
  DefaultCollisionMasks,
  makeCollisionGroups,
  SCENE_LAYOUT,
  type BinInteriorBounds,
  type IMobilePlatformModule,
  type IPhysicsWorld,
  type MobileBaseState,
  type PlatformMode,
  type PlatformSpecs,
  type SolidCollisionPrimitive,
  type Vec3Tuple,
  type VelocityCommand,
  type WorldPose,
} from '../types/sim';
import { createPlatformTexturePack, type PlatformTexturePack } from './PlatformTextures';
import { HarvestBin, type BinFrameDelta } from './HarvestBin';
import {
  AGRIPUP_Q12_SPECS,
  MAST_CAM_LOCAL_OFFSET,
  MAST_CAM_LOOK_TARGET,
  QuadrupedBase,
  trotFrequencyHz,
} from './QuadrupedBase';
import { LEROVER_4WD_SPECS, WheeledBase } from './WheeledBase';

export { HarvestBin, type BinFrameDelta } from './HarvestBin';
export { BASE_RIGID_CONTACT_TOL_M, BaseMotionGuard, type BaseMotionGuardHost } from './BaseMotionGuard';
export {
  QuadrupedBase,
  AGRIPUP_Q12_SPECS,
  MAST_CAM_LOCAL_OFFSET,
  MAST_CAM_LOOK_TARGET,
} from './QuadrupedBase';
export { WheeledBase, LEROVER_4WD_SPECS } from './WheeledBase';
export { createPlatformTexturePack, type PlatformTexturePack, type PBRTextureSet } from './PlatformTextures';

export const ALL_PLATFORM_SPECS: Record<PlatformMode, PlatformSpecs> = {
  quadruped: AGRIPUP_Q12_SPECS,
  rover: LEROVER_4WD_SPECS,
};

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function wrapPi(a: number): number {
  let r = a;
  while (r > Math.PI) r -= Math.PI * 2;
  while (r < -Math.PI) r += Math.PI * 2;
  return r;
}

/** Shortest signed gait-phase difference in (-0.5, 0.5] (phase wraps at 1) */
function wrapHalf(d: number): number {
  let r = d - Math.round(d);
  if (r <= -0.5) r += 1;
  return r;
}

// Platform motion snapshot layout (Float64Array slots; see captureMotionState)
const SNAP_MODE = 0; // 0 = quadruped, 1 = rover
const SNAP_POS_X = 1;
const SNAP_POS_Z = 2;
const SNAP_YAW = 3;
const SNAP_BODY_H = 4;
const SNAP_BODY_P = 5;
const SNAP_BODY_R = 6;
const SNAP_VEL_X = 7;
const SNAP_VEL_Y = 8;
const SNAP_VEL_YAW = 9;
const SNAP_GAIT_PHASE = 10;
const SNAP_GAIT_BLEND = 11;
const SNAP_STRIDE_X = 12;
const SNAP_STRIDE_Y = 13;
const SNAP_STRIDE_YAW = 14;
const SNAP_DRIVE = 15; // WheeledBase.DRIVE_STATE_LEN (8) floats
/** Applied quadruped trot body oscillation: heave (m) and roll (rad) (QuadrupedBase.oscBob / oscRoll) */
const SNAP_OSC_BOB = SNAP_DRIVE + WheeledBase.DRIVE_STATE_LEN;
const SNAP_OSC_ROLL = SNAP_OSC_BOB + 1;
/** Quadruped planted-paw state: root-frame x/z per leg (QuadrupedBase.FOOT_STATE_LEN = 8 floats) */
const SNAP_FEET = SNAP_OSC_ROLL + 1;
/** Float64 slots in a platform motion snapshot */
export const PLATFORM_MOTION_SNAPSHOT_LEN = SNAP_FEET + QuadrupedBase.FOOT_STATE_LEN;
/** Snapshot slots that are angles (wrap at 2 pi) / gait phases (wrap at 1), for trace replay interpolation */
export const PLATFORM_MOTION_YAW_SLOT = SNAP_YAW;
export const PLATFORM_MOTION_PHASE_SLOT = SNAP_GAIT_PHASE;
/** Quadruped leg collider ids -> paw slot (FL, FR, RL, RR order of QuadrupedBase's legs / foot state) */
const QUAD_LEG_INDEX_BY_LINK = new Map<string, number>();
(['FL', 'FR', 'RL', 'RR'] as const).forEach((id, i) => {
  for (const part of ['hip', 'thigh', 'shin']) QUAD_LEG_INDEX_BY_LINK.set(`platform_leg_${id}_${part}`, i);
});
/** Rover drive-state offsets inside SNAP_DRIVE (see WheeledBase.getDriveState) */
const DRIVE_DIST = 1;
const DRIVE_SQUAT = 2;
const DRIVE_ROLLING = 3;
/**
 * Conservative max distance (m) from the platform origin / body pivot to ANY platform-carried point
 * (extended SO-101 + Amazing Hand fingertips ~0.8 m, mast pod ~0.5 m): bounds yaw/pitch/roll sweep arcs.
 */
const PLATFORM_SWEEP_RADIUS_M = 0.9;
/** Below this, residual posture/gait/drive filter motion is sub-micrometre and needs no collision guard */
const PENDING_MOTION_EPS = 1e-9;
/**
 * Quadruped posture profile (body height / pitch / roll). The target is approached by a rate-limited ramp that is
 * smoothed by two first-order stages (time constant POSTURE_TAU_SEC), so the body's velocity AND acceleration are
 * continuous (bounded jerk): a height change starts and ends gently instead of with a velocity step (the old
 * first-order lag jumped to 6.5 x delta per second at once, e.g. 0.26 m/s for 0.36 -> 0.40 m, and launched a
 * binned berry ~4 mm off the bin floor). Peak acceleration ~ rate / (e * tau): 0.6-0.9 m/s^2 for height, far below
 * g; jerk <= ~21 m/s^3 (was ~925 m/s^3 at the step). 0.36 -> 0.40 m takes ~0.63 s, the full 0.24 -> 0.44 m ~2.2 s.
 */
const POSTURE_TAU_SEC = 0.06;
const POSTURE_MAX_HEIGHT_RATE_MPS = 0.1;
const POSTURE_MAX_ANGLE_RATE_RADPS = 0.4;

function approach(current: number, target: number, maxStep: number): number {
  const diff = target - current;
  if (Math.abs(diff) <= maxStep) return target;
  return current + Math.sign(diff) * maxStep;
}

/**
 * Unified Mobile Field Platform + HarvestBin module implementing IMobilePlatformModule.
 * Supports seamless live switching between the default AgriPup-Q12 compact 12-DOF quadruped
 * and the budget LeRover-4WD agricultural mini-rover while preserving the exact same
 * SO-101 arm mount, rear HarvestBin physics crate, carrier-frame berry stability helpers,
 * and elevated Mast/Front camera mounts.
 */
export class MobilePlatformModule implements IMobilePlatformModule {
  public readonly group = new THREE.Group();

  private readonly physicsWorld: IPhysicsWorld;
  private readonly textures: PlatformTexturePack;
  private readonly quadruped: QuadrupedBase;
  private readonly rover: WheeledBase;
  private readonly harvestBin: HarvestBin;

  private mode: PlatformMode = 'quadruped';
  private position = new THREE.Vector3(...SCENE_LAYOUT.robotStartPos);
  private yaw: number = SCENE_LAYOUT.robotStartYaw;

  // Target & smoothed body posture (active on quadruped; rover maintains fixed chassis height)
  private targetBodyHeight: number = SCENE_LAYOUT.defaultBodyHeight;
  private targetBodyPitch = 0;
  private targetBodyRoll = 0;
  private currentBodyHeight: number = SCENE_LAYOUT.defaultBodyHeight;
  private currentBodyPitch = 0;
  private currentBodyRoll = 0;
  /** Posture profile internals [height, pitch, roll]: rate-limited ramp and first smoothing stage */
  private readonly postureRamp = [SCENE_LAYOUT.defaultBodyHeight, 0, 0];
  private readonly postureStage = [SCENE_LAYOUT.defaultBodyHeight, 0, 0];

  // Target & acceleration-limited velocity so starting/stopping never jolts binned berries
  private velCmd: VelocityCommand = { vx: 0, vy: 0, yawRate: 0 };
  private smoothedVel: VelocityCommand = { vx: 0, vy: 0, yawRate: 0 };
  private gaitPhase = 0;
  /** dt of the last `update()` (HarvestBin carrier velocity when a guard re-poses within the step) */
  private lastUpdateDt = 1 / 60;
  /** Scratch for `applyReplayMotion` */
  private replayMotionBuf: Float64Array | null = null;

  // Kinematic Rapier3D chassis body so dropped berries/canes collide cleanly with the robot body
  private chassisBody: RAPIER.RigidBody | null = null;
  private chassisCollider: RAPIER.Collider | null = null;
  /** Berries-only deck slab whose top is the visible deck surface (the hull above sits ~20 mm lower) */
  private deckCollider: RAPIER.Collider | null = null;
  private physicsEnabled = true;

  private readonly tmpBinPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly tmpBodyPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly tmpKinTranslation = { x: 0, y: 0, z: 0 };
  private readonly tmpKinRotation = { x: 0, y: 0, z: 0, w: 1 };
  /** Pre-allocated reusable output array for zero-GC per-frame solid collider queries. */
  private readonly solidCollidersBuf: SolidCollisionPrimitive[] = [];

  // Safe walking-lane bounds so robot stays in farm corridor beside hero berry row
  private readonly laneMinX = -0.78;
  private readonly laneMaxX = 0.16;
  private readonly laneMinZ = -4.2;
  private readonly laneMaxZ = 4.2;

  // Physical acceleration limits (brisk 0.42 m/s cruising response while keeping binned berries calm)
  private readonly linearAccelLimit = 2.6; // m/s^2
  private readonly yawAccelLimit = 4.2;    // rad/s^2

  constructor(physicsWorld: IPhysicsWorld, initialMode: PlatformMode = 'quadruped') {
    this.physicsWorld = physicsWorld;
    this.group.name = 'MobilePlatformModule';

    this.textures = createPlatformTexturePack();
    this.quadruped = new QuadrupedBase(this.textures);
    this.rover = new WheeledBase(this.textures);
    this.harvestBin = new HarvestBin(this.physicsWorld, this.textures);

    this.group.add(this.quadruped.rootGroup);
    this.group.add(this.rover.rootGroup);
    this.group.add(this.harvestBin.group);

    this.setMode(initialMode);
    this.syncRootAndAttachments(true);
  }

  private ensureChassisPhysics(): void {
    if (this.chassisBody || !this.physicsWorld.ready) return;

    const R = this.physicsWorld.rapier;
    const world = this.physicsWorld.world;

    const bodyDesc = R.RigidBodyDesc.kinematicPositionBased().setTranslation(
      this.position.x,
      this.currentBodyHeight,
      this.position.z,
    );
    this.chassisBody = world.createRigidBody(bodyDesc);
    this.chassisBody.setEnabled(this.physicsEnabled);

    // Lower torso hull collider strictly below bin floor (y = -0.042..+0.020) so it never overlaps bin cavity
    const colDesc = R.ColliderDesc.cuboid(0.105, 0.031, 0.23)
      .setTranslation(0, -0.011, 0)
      .setFriction(0.65)
      .setRestitution(0.06)
      .setCollisionGroups(DefaultCollisionMasks.robotBase);

    this.chassisCollider = world.createCollider(colDesc, this.chassisBody);
    this.chassisCollider.setEnabled(this.physicsEnabled);
    this.physicsWorld.registerColliderTag(this.chassisCollider.handle, {
      kind: 'robot_base',
      id: 'mobile_platform_chassis',
    });

    // A berry dropped onto the deck must rest ON it: berries-only slab matching the rigid platform_chassis_deck
    // prims (quadruped top +39.5 mm, rover +39.0 mm above the body origin; union footprint). Its top stays below
    // the HarvestBin floor top (+43 mm), so it never reaches into the bin cavity.
    const deckDesc = R.ColliderDesc.cuboid(0.115, 0.0105, 0.245)
      .setTranslation(0, 0.029, 0)
      .setFriction(0.65)
      .setRestitution(0.06)
      .setContactSkin(0.0015)
      .setCollisionGroups(makeCollisionGroups(CollisionGroups.ROBOT_BASE, CollisionGroups.BERRIES));
    this.deckCollider = world.createCollider(deckDesc, this.chassisBody);
    this.deckCollider.setEnabled(this.physicsEnabled);
    this.physicsWorld.registerColliderTag(this.deckCollider.handle, {
      kind: 'robot_base',
      id: 'mobile_platform_deck',
    });
  }

  private getActiveBase(): QuadrupedBase | WheeledBase {
    return this.mode === 'quadruped' ? this.quadruped : this.rover;
  }

  /** Next kinematic target of the Rapier chassis body = live body pose (reused scratch objects, zero alloc) */
  private pushChassisKinematicTarget(activeBase: QuadrupedBase | WheeledBase): void {
    if (!this.chassisBody) return;
    activeBase.getBodyWorldPose(this.tmpBodyPose);
    const t = this.tmpKinTranslation;
    t.x = this.tmpBodyPose.position.x;
    t.y = this.tmpBodyPose.position.y;
    t.z = this.tmpBodyPose.position.z;
    const r = this.tmpKinRotation;
    r.x = this.tmpBodyPose.quaternion.x;
    r.y = this.tmpBodyPose.quaternion.y;
    r.z = this.tmpBodyPose.quaternion.z;
    r.w = this.tmpBodyPose.quaternion.w;
    this.chassisBody.setNextKinematicTranslation(t);
    this.chassisBody.setNextKinematicRotation(r);
  }

  public setMode(mode: PlatformMode): void {
    this.mode = mode;
    this.quadruped.rootGroup.visible = mode === 'quadruped';
    this.rover.rootGroup.visible = mode === 'rover';
    if (mode === 'rover') {
      this.velCmd.vy = 0;
      this.smoothedVel.vy = 0;
    }
    this.setPhysicsEnabled(this.physicsEnabled);
    this.syncRootAndAttachments(true);
  }

  /**
   * Enables or disables all Rapier3D rigid bodies & colliders (chassis + HarvestBin)
   * and solid-obstacle emission across quadruped and rover bases (e.g. disabled in Focus Lab mode).
   */
  public setPhysicsEnabled(enabled: boolean): void {
    this.physicsEnabled = enabled;
    if (this.chassisBody) {
      this.chassisBody.setEnabled(enabled);
    }
    if (this.chassisCollider) {
      this.chassisCollider.setEnabled(enabled);
    }
    if (this.deckCollider) {
      this.deckCollider.setEnabled(enabled);
    }
    this.harvestBin.setPhysicsEnabled(enabled);
    this.quadruped.setPhysicsEnabled(enabled);
    this.rover.setPhysicsEnabled(enabled);
  }

  public getMode(): PlatformMode {
    return this.mode;
  }

  public setVelocityCommand(cmd: Partial<VelocityCommand>): void {
    if (cmd.vx !== undefined) {
      this.velCmd.vx = clamp(cmd.vx, -0.9, 0.9);
    }
    if (cmd.vy !== undefined) {
      this.velCmd.vy = this.mode === 'quadruped' ? clamp(cmd.vy, -0.55, 0.55) : 0;
    }
    if (cmd.yawRate !== undefined) {
      this.velCmd.yawRate = clamp(cmd.yawRate, -1.6, 1.6);
    }
  }

  public setBodyPose(opts: { bodyHeight?: number; bodyPitch?: number; bodyRoll?: number }): void {
    if (opts.bodyHeight !== undefined) {
      this.targetBodyHeight = clamp(
        opts.bodyHeight,
        this.quadruped.minBodyHeight,
        this.quadruped.maxBodyHeight,
      );
    }
    if (opts.bodyPitch !== undefined) {
      this.targetBodyPitch = clamp(
        opts.bodyPitch,
        -this.quadruped.maxBodyPitch,
        this.quadruped.maxBodyPitch,
      );
    }
    if (opts.bodyRoll !== undefined) {
      this.targetBodyRoll = clamp(
        opts.bodyRoll,
        -this.quadruped.maxBodyRoll,
        this.quadruped.maxBodyRoll,
      );
    }
  }

  public teleport(position: Vec3Tuple, yaw?: number): void {
    this.position.set(
      clamp(position[0], this.laneMinX, this.laneMaxX),
      0,
      clamp(position[2], this.laneMinZ, this.laneMaxZ),
    );
    if (yaw !== undefined) {
      this.yaw = yaw;
    }
    this.smoothedVel = { vx: 0, vy: 0, yawRate: 0 };
    this.syncRootAndAttachments(true);
  }

  /**
   * Direct instantaneous pose setter for Read-Only Trace Replay scrubbing.
   * Updates mode, position, yaw, body height/pitch/roll, and gait phase cleanly
   * with direction-accurate leg/wheel visual motion and immediate HarvestBin sync.
   */
  public setReplayPose(pose: {
    pos: Vec3Tuple;
    yaw: number;
    bodyHeight: number;
    bodyPitch: number;
    bodyRoll: number;
    mode: PlatformMode;
    gaitPhase: number;
  }): void {
    if (pose.mode !== this.mode) {
      this.mode = pose.mode;
      this.quadruped.rootGroup.visible = pose.mode === 'quadruped';
      this.rover.rootGroup.visible = pose.mode === 'rover';
    }

    const prevX = this.position.x;
    const prevZ = this.position.z;
    const prevYaw = this.yaw;
    const prevGait = this.gaitPhase;

    this.position.set(
      clamp(pose.pos[0], this.laneMinX, this.laneMaxX),
      0,
      clamp(pose.pos[2], this.laneMinZ, this.laneMaxZ),
    );
    this.yaw = pose.yaw;

    const clampedH = clamp(
      pose.bodyHeight,
      this.quadruped.minBodyHeight,
      this.quadruped.maxBodyHeight,
    );
    const clampedPitch = clamp(
      pose.bodyPitch,
      -this.quadruped.maxBodyPitch,
      this.quadruped.maxBodyPitch,
    );
    const clampedRoll = clamp(
      pose.bodyRoll,
      -this.quadruped.maxBodyRoll,
      this.quadruped.maxBodyRoll,
    );

    this.targetBodyHeight = clampedH;
    this.currentBodyHeight = clampedH;
    this.targetBodyPitch = clampedPitch;
    this.currentBodyPitch = clampedPitch;
    this.targetBodyRoll = clampedRoll;
    this.currentBodyRoll = clampedRoll;
    this.syncPostureProfileToCurrent();
    this.gaitPhase = ((pose.gaitPhase % 1) + 1) % 1;

    // Infer visual stride direction when scrubbing across moving replay keyframes
    const dx = this.position.x - prevX;
    const dz = this.position.z - prevZ;
    let dYaw = this.yaw - prevYaw;
    while (dYaw > Math.PI) dYaw -= Math.PI * 2;
    while (dYaw < -Math.PI) dYaw += Math.PI * 2;
    const dGait = Math.min(Math.abs(this.gaitPhase - prevGait), 1 - Math.abs(this.gaitPhase - prevGait));

    const movedDist = Math.hypot(dx, dz);
    if (movedDist > 1e-4 || Math.abs(dYaw) > 1e-4 || dGait > 1e-3) {
      const sinY = Math.sin(this.yaw);
      const cosY = Math.cos(this.yaw);
      // Project world delta onto local forward (-Z) and local right (+X)
      const localFwd = -sinY * dx - cosY * dz;
      const localRight = cosY * dx - sinY * dz;
      const scale = movedDist > 1e-4 ? clamp(0.36 / Math.max(movedDist, 0.008), 0, 28) : 0;
      const vx = movedDist > 1e-4 ? clamp(localFwd * scale, -0.5, 0.5) : dGait > 1e-3 ? 0.25 : 0;
      const vy =
        this.mode === 'quadruped' && movedDist > 1e-4
          ? clamp(localRight * scale, -0.35, 0.35)
          : 0;
      const yawRate = Math.abs(dYaw) > 1e-4 ? clamp(dYaw * 8, -1.2, 1.2) : 0;
      this.smoothedVel = { vx, vy, yawRate };
      this.velCmd = { vx, vy, yawRate };
    } else {
      this.smoothedVel = { vx: 0, vy: 0, yawRate: 0 };
      this.velCmd = { vx: 0, vy: 0, yawRate: 0 };
    }

    this.syncRootAndAttachments(true);
    // For wheeled rover, advance wheel spin proportionally to replay forward distance
    if (this.mode === 'rover' && movedDist > 1e-4) {
      this.rover.updateDriveAndSuspension(this.smoothedVel, 0.02);
    }
  }

  public applyReplayMotion(motion: ArrayLike<number>): boolean {
    if (motion.length !== PLATFORM_MOTION_SNAPSHOT_LEN) return false;
    const m = motion[SNAP_MODE];
    if (m !== 0 && m !== 1) return false;
    const buf = (this.replayMotionBuf ??= new Float64Array(PLATFORM_MOTION_SNAPSHOT_LEN));
    for (let i = 0; i < PLATFORM_MOTION_SNAPSHOT_LEN; i++) buf[i] = motion[i];
    this.applyMotionState(buf);
    // Nothing integrates during replay; leaving it must not start the platform moving toward stale targets
    this.targetBodyHeight = this.currentBodyHeight;
    this.targetBodyPitch = this.currentBodyPitch;
    this.targetBodyRoll = this.currentBodyRoll;
    this.syncPostureProfileToCurrent();
    this.velCmd.vx = 0;
    this.velCmd.vy = 0;
    this.velCmd.yawRate = 0;
    // applyMotionState refreshes only the active base's collider/mount nodes; replay also shows every visual mesh
    this.group.updateMatrixWorld(true);
    return true;
  }

  public reset(): void {
    this.position.set(...SCENE_LAYOUT.robotStartPos);
    this.yaw = SCENE_LAYOUT.robotStartYaw;
    this.targetBodyHeight = SCENE_LAYOUT.defaultBodyHeight;
    this.targetBodyPitch = 0;
    this.targetBodyRoll = 0;
    this.currentBodyHeight = SCENE_LAYOUT.defaultBodyHeight;
    this.currentBodyPitch = 0;
    this.currentBodyRoll = 0;
    this.syncPostureProfileToCurrent();
    this.velCmd = { vx: 0, vy: 0, yawRate: 0 };
    this.smoothedVel = { vx: 0, vy: 0, yawRate: 0 };
    this.gaitPhase = 0;
    this.harvestBin.clearBinnedBerries();
    this.syncRootAndAttachments(true);
  }

  private syncRootAndAttachments(instant: boolean, dt = 1 / 60): void {
    this.ensureChassisPhysics();

    this.quadruped.rootGroup.position.copy(this.position);
    this.quadruped.rootGroup.rotation.set(0, this.yaw, 0);
    this.rover.rootGroup.position.copy(this.position);
    this.rover.rootGroup.rotation.set(0, this.yaw, 0);

    if (this.mode === 'quadruped') {
      this.quadruped.updatePostureAndGait(
        this.currentBodyHeight,
        this.currentBodyPitch,
        this.currentBodyRoll,
        this.smoothedVel,
        this.gaitPhase,
        0,
      );
    } else {
      this.rover.updateDriveAndSuspension(this.smoothedVel, 0);
    }

    this.group.updateMatrixWorld(true);

    const activeBase = this.getActiveBase();
    activeBase.getBinMountTransform(this.tmpBinPose);
    this.harvestBin.syncWorldTransform(this.tmpBinPose, instant, dt);

    if (this.chassisBody) {
      activeBase.getBodyWorldPose(this.tmpBodyPose);
      const t = {
        x: this.tmpBodyPose.position.x,
        y: this.tmpBodyPose.position.y,
        z: this.tmpBodyPose.position.z,
      };
      const r = {
        x: this.tmpBodyPose.quaternion.x,
        y: this.tmpBodyPose.quaternion.y,
        z: this.tmpBodyPose.quaternion.z,
        w: this.tmpBodyPose.quaternion.w,
      };
      if (instant) {
        this.chassisBody.setTranslation(t, true);
        this.chassisBody.setRotation(r, true);
      }
      this.chassisBody.setNextKinematicTranslation(t);
      this.chassisBody.setNextKinematicRotation(r);
    }
  }

  /**
   * Puts the posture profile at rest on the current posture (no residual velocity): after a direct pose set, a
   * rigid-contact halt or replay. `snapToTarget` first moves the current posture exactly onto its target.
   */
  private syncPostureProfileToCurrent(snapToTarget = false): void {
    if (snapToTarget) {
      this.currentBodyHeight = this.targetBodyHeight;
      this.currentBodyPitch = this.targetBodyPitch;
      this.currentBodyRoll = this.targetBodyRoll;
    }
    this.postureRamp[0] = this.postureStage[0] = this.currentBodyHeight;
    this.postureRamp[1] = this.postureStage[1] = this.currentBodyPitch;
    this.postureRamp[2] = this.postureStage[2] = this.currentBodyRoll;
  }

  public getPostureSettleEtaSec(): number {
    if (this.mode !== 'quadruped') return 0;
    // Within 0.1 mm / 0.5 mrad of the target counts as settled (the exponential tail is snapped later)
    const lagH = Math.abs(this.postureStage[0] - this.currentBodyHeight) + Math.abs(this.postureRamp[0] - this.currentBodyHeight);
    const lagA =
      Math.abs(this.postureStage[1] - this.currentBodyPitch) +
      Math.abs(this.postureRamp[1] - this.currentBodyPitch) +
      Math.abs(this.postureStage[2] - this.currentBodyRoll) +
      Math.abs(this.postureRamp[2] - this.currentBodyRoll);
    const rampSec = Math.max(
      Math.abs(this.targetBodyHeight - this.postureRamp[0]) / POSTURE_MAX_HEIGHT_RATE_MPS,
      Math.abs(this.targetBodyPitch - this.postureRamp[1]) / POSTURE_MAX_ANGLE_RATE_RADPS,
      Math.abs(this.targetBodyRoll - this.postureRamp[2]) / POSTURE_MAX_ANGLE_RATE_RADPS,
    );
    if (rampSec === 0 && lagH < 1e-4 && lagA < 5e-4) return 0;
    // Ramp time + the two smoothing stages (~5 tau to within 0.1 mm of a 4 cm step)
    return rampSec + 5 * POSTURE_TAU_SEC;
  }

  public update(dt: number, _elapsedSec: number): void {
    const safeDt = Math.min(Math.max(dt, 0), 0.05);
    this.lastUpdateDt = Math.max(safeDt, 1e-3);
    this.ensureChassisPhysics();

    // 1. Ramp velocity smoothly to eliminate impulsive acceleration shocks on binned berries
    const targetVy = this.mode === 'quadruped' ? this.velCmd.vy : 0;
    const linStep = this.linearAccelLimit * safeDt;
    const yawStep = this.yawAccelLimit * safeDt;
    this.smoothedVel.vx = approach(this.smoothedVel.vx, this.velCmd.vx, linStep);
    this.smoothedVel.vy = approach(this.smoothedVel.vy, targetVy, linStep);
    this.smoothedVel.yawRate = approach(this.smoothedVel.yawRate, this.velCmd.yawRate, yawStep);

    // 2. Integrate planar motion in world frame (robot local -Z is forward, +X is right)
    this.yaw += this.smoothedVel.yawRate * safeDt;
    while (this.yaw > Math.PI) this.yaw -= Math.PI * 2;
    while (this.yaw < -Math.PI) this.yaw += Math.PI * 2;

    const sinY = Math.sin(this.yaw);
    const cosY = Math.cos(this.yaw);
    const worldVx = -sinY * this.smoothedVel.vx + cosY * this.smoothedVel.vy;
    const worldVz = -cosY * this.smoothedVel.vx - sinY * this.smoothedVel.vy;

    const freeX = this.position.x + worldVx * safeDt;
    const freeZ = this.position.z + worldVz * safeDt;
    const newX = clamp(freeX, this.laneMinX, this.laneMaxX);
    const newZ = clamp(freeZ, this.laneMinZ, this.laneMaxZ);
    if ((newX !== freeX || newZ !== freeZ) && safeDt > 0) {
      // At the lane edge the body stops in that direction: keep the body velocity (and with it the gait stride /
      // wheel roll) equal to the motion actually made, so legs/wheels never keep stepping/rolling on the spot
      const actX = (newX - this.position.x) / safeDt;
      const actZ = (newZ - this.position.z) / safeDt;
      this.smoothedVel.vx = -sinY * actX - cosY * actZ;
      this.smoothedVel.vy = this.mode === 'quadruped' ? cosY * actX - sinY * actZ : 0;
    }
    this.position.x = newX;
    this.position.z = newZ;

    // 3. Quadruped posture (height, pitch, roll): bounded-jerk profile toward the targets (POSTURE_TAU_SEC)
    const k = safeDt > 0 ? 1 - Math.exp(-safeDt / POSTURE_TAU_SEC) : 0;
    const ramp = this.postureRamp;
    const stage = this.postureStage;
    ramp[0] = approach(ramp[0], this.targetBodyHeight, POSTURE_MAX_HEIGHT_RATE_MPS * safeDt);
    ramp[1] = approach(ramp[1], this.targetBodyPitch, POSTURE_MAX_ANGLE_RATE_RADPS * safeDt);
    ramp[2] = approach(ramp[2], this.targetBodyRoll, POSTURE_MAX_ANGLE_RATE_RADPS * safeDt);
    for (let i = 0; i < 3; i++) stage[i] += (ramp[i] - stage[i]) * k;
    this.currentBodyHeight += (stage[0] - this.currentBodyHeight) * k;
    this.currentBodyPitch += (stage[1] - this.currentBodyPitch) * k;
    this.currentBodyRoll += (stage[2] - this.currentBodyRoll) * k;
    // Converged: snap exactly (no endless sub-micron tail keeping hasPendingMotion() true)
    if (
      ramp[0] === this.targetBodyHeight &&
      ramp[1] === this.targetBodyPitch &&
      ramp[2] === this.targetBodyRoll &&
      Math.abs(stage[0] - this.currentBodyHeight) + Math.abs(this.targetBodyHeight - this.currentBodyHeight) < 1e-7 &&
      Math.abs(stage[1] - this.currentBodyPitch) + Math.abs(this.targetBodyPitch - this.currentBodyPitch) < 1e-7 &&
      Math.abs(stage[2] - this.currentBodyRoll) + Math.abs(this.targetBodyRoll - this.currentBodyRoll) < 1e-7
    ) {
      this.syncPostureProfileToCurrent(true);
    }

    // 4. Advance locomotion gait or wheel rotation
    const speedMag =
      Math.hypot(this.smoothedVel.vx, this.smoothedVel.vy) + Math.abs(this.smoothedVel.yawRate) * 0.25;
    if (speedMag > 0.005) {
      const freq = trotFrequencyHz(this.smoothedVel.vx, this.smoothedVel.vy, this.smoothedVel.yawRate);
      this.gaitPhase = (this.gaitPhase + safeDt * freq) % 1.0;
    }

    this.quadruped.rootGroup.position.copy(this.position);
    this.quadruped.rootGroup.rotation.set(0, this.yaw, 0);
    this.rover.rootGroup.position.copy(this.position);
    this.rover.rootGroup.rotation.set(0, this.yaw, 0);

    if (this.mode === 'quadruped') {
      this.quadruped.updatePostureAndGait(
        this.currentBodyHeight,
        this.currentBodyPitch,
        this.currentBodyRoll,
        this.smoothedVel,
        this.gaitPhase,
        safeDt,
      );
    } else {
      this.rover.updateDriveAndSuspension(this.smoothedVel, safeDt);
    }

    this.group.updateMatrixWorld(true);

    // 5. Sync HarvestBin (including carrier-frame delta transform) and chassis kinematic Rapier3D bodies
    const activeBase = this.getActiveBase();
    activeBase.getBinMountTransform(this.tmpBinPose);
    this.harvestBin.syncWorldTransform(this.tmpBinPose, false, safeDt);

    this.pushChassisKinematicTarget(activeBase);
  }

  public getState(): MobileBaseState {
    const effectiveVy = this.mode === 'quadruped' ? this.smoothedVel.vy : 0;
    const isMoving =
      Math.hypot(this.smoothedVel.vx, effectiveVy) > 0.005 ||
      Math.abs(this.smoothedVel.yawRate) > 0.005 ||
      Math.hypot(this.velCmd.vx, this.mode === 'quadruped' ? this.velCmd.vy : 0) > 0.005 ||
      Math.abs(this.velCmd.yawRate) > 0.005;

    return {
      mode: this.mode,
      position: [this.position.x, this.position.y, this.position.z],
      yaw: this.yaw,
      bodyHeight: this.mode === 'quadruped' ? this.currentBodyHeight : this.rover.fixedBodyHeight,
      bodyPitch: this.mode === 'quadruped' ? this.currentBodyPitch : 0,
      bodyRoll: this.mode === 'quadruped' ? this.currentBodyRoll : 0,
      velCmd: { vx: this.smoothedVel.vx, vy: effectiveVy, yawRate: this.smoothedVel.yawRate },
      gaitPhase: this.gaitPhase,
      isMoving,
      specs: ALL_PLATFORM_SPECS[this.mode],
    };
  }

  public getAllPlatformSpecs(): Record<PlatformMode, PlatformSpecs> {
    return ALL_PLATFORM_SPECS;
  }

  // ==========================================================================
  // Exact kinematic motion snapshots for SimEngine's rigid-contact base-motion guard
  // (pose, posture, gait / drive filter phase; zero allocation after createMotionSnapshot)
  // ==========================================================================

  public createMotionSnapshot(): Float64Array {
    return new Float64Array(PLATFORM_MOTION_SNAPSHOT_LEN);
  }

  /** Copies everything `update()` integrates (except the velocity COMMAND) into `out` */
  public captureMotionState(out: Float64Array): void {
    out[SNAP_MODE] = this.mode === 'quadruped' ? 0 : 1;
    out[SNAP_POS_X] = this.position.x;
    out[SNAP_POS_Z] = this.position.z;
    out[SNAP_YAW] = this.yaw;
    out[SNAP_BODY_H] = this.currentBodyHeight;
    out[SNAP_BODY_P] = this.currentBodyPitch;
    out[SNAP_BODY_R] = this.currentBodyRoll;
    out[SNAP_VEL_X] = this.smoothedVel.vx;
    out[SNAP_VEL_Y] = this.smoothedVel.vy;
    out[SNAP_VEL_YAW] = this.smoothedVel.yawRate;
    out[SNAP_GAIT_PHASE] = this.gaitPhase;
    out[SNAP_GAIT_BLEND] = this.quadruped.getGaitBlend();
    out[SNAP_STRIDE_X] = this.quadruped.getStrideVx();
    out[SNAP_STRIDE_Y] = this.quadruped.getStrideVy();
    out[SNAP_STRIDE_YAW] = this.quadruped.getStrideYawRate();
    this.rover.getDriveState(out, SNAP_DRIVE);
    out[SNAP_OSC_BOB] = this.quadruped.getOscBob();
    out[SNAP_OSC_ROLL] = this.quadruped.getOscRoll();
    this.quadruped.getFootState(out, SNAP_FEET);
  }

  /**
   * Poses the platform exactly at snapshot `a` (b omitted) or at the blend a -> b at fraction t
   * (shortest-arc yaw, wrapped gait phase), WITHOUT integrating any velocity, then re-syncs legs/wheels,
   * HarvestBin (carrier delta still measured from the start of the current step) and the chassis body.
   */
  public applyMotionState(a: Float64Array, b?: Float64Array | null, t = 1): void {
    const useB = b !== undefined && b !== null && b[SNAP_MODE] === a[SNAP_MODE];
    const w = useB ? clamp(t, 0, 1) : 0;
    const s = useB ? b! : a;
    const targetMode: PlatformMode = a[SNAP_MODE] === 0 ? 'quadruped' : 'rover';
    if (targetMode !== this.mode) {
      this.setMode(targetMode);
    }

    this.position.x = a[SNAP_POS_X] + (s[SNAP_POS_X] - a[SNAP_POS_X]) * w;
    this.position.z = a[SNAP_POS_Z] + (s[SNAP_POS_Z] - a[SNAP_POS_Z]) * w;
    this.yaw = wrapPi(a[SNAP_YAW] + wrapPi(s[SNAP_YAW] - a[SNAP_YAW]) * w);
    this.currentBodyHeight = a[SNAP_BODY_H] + (s[SNAP_BODY_H] - a[SNAP_BODY_H]) * w;
    this.currentBodyPitch = a[SNAP_BODY_P] + (s[SNAP_BODY_P] - a[SNAP_BODY_P]) * w;
    this.currentBodyRoll = a[SNAP_BODY_R] + (s[SNAP_BODY_R] - a[SNAP_BODY_R]) * w;
    this.smoothedVel.vx = a[SNAP_VEL_X] + (s[SNAP_VEL_X] - a[SNAP_VEL_X]) * w;
    this.smoothedVel.vy = a[SNAP_VEL_Y] + (s[SNAP_VEL_Y] - a[SNAP_VEL_Y]) * w;
    this.smoothedVel.yawRate = a[SNAP_VEL_YAW] + (s[SNAP_VEL_YAW] - a[SNAP_VEL_YAW]) * w;
    const phase = a[SNAP_GAIT_PHASE] + wrapHalf(s[SNAP_GAIT_PHASE] - a[SNAP_GAIT_PHASE]) * w;
    this.gaitPhase = ((phase % 1) + 1) % 1;
    this.quadruped.setGaitFilterState(
      a[SNAP_GAIT_BLEND] + (s[SNAP_GAIT_BLEND] - a[SNAP_GAIT_BLEND]) * w,
      a[SNAP_STRIDE_X] + (s[SNAP_STRIDE_X] - a[SNAP_STRIDE_X]) * w,
      a[SNAP_STRIDE_Y] + (s[SNAP_STRIDE_Y] - a[SNAP_STRIDE_Y]) * w,
      a[SNAP_STRIDE_YAW] + (s[SNAP_STRIDE_YAW] - a[SNAP_STRIDE_YAW]) * w,
      a[SNAP_OSC_BOB] + (s[SNAP_OSC_BOB] - a[SNAP_OSC_BOB]) * w,
      a[SNAP_OSC_ROLL] + (s[SNAP_OSC_ROLL] - a[SNAP_OSC_ROLL]) * w,
    );
    this.quadruped.setFootState(a, SNAP_FEET, useB ? b! : null, SNAP_FEET, w);
    this.rover.setDriveState(a, SNAP_DRIVE, useB ? b! : null, SNAP_DRIVE, w);

    this.quadruped.rootGroup.position.copy(this.position);
    this.quadruped.rootGroup.rotation.set(0, this.yaw, 0);
    this.rover.rootGroup.position.copy(this.position);
    this.rover.rootGroup.rotation.set(0, this.yaw, 0);
    if (this.mode === 'quadruped') {
      this.quadruped.updatePostureAndGait(
        this.currentBodyHeight,
        this.currentBodyPitch,
        this.currentBodyRoll,
        this.smoothedVel,
        this.gaitPhase,
        0,
        true,
      );
    }

    // Only the collider/mount nodes of the active base + the bin group are refreshed here (cheap); the hidden
    // base and all visual meshes are re-synced by the next update() / the renderer's scene matrix pass
    const activeBase = this.getActiveBase();
    activeBase.updateColliderMatrices();
    activeBase.getBinMountTransform(this.tmpBinPose);
    this.harvestBin.syncWorldTransform(this.tmpBinPose, false, this.lastUpdateDt, true);

    this.pushChassisKinematicTarget(activeBase);
  }

  /**
   * Upper bound (m) on how far ANY platform-carried point (arm, hand, mast, bin, chassis, rover swing arms)
   * moves between two snapshots of the same mode: planar translation + yaw/pitch/roll arcs + the applied trot
   * heave/roll or rover suspension heave/squat/jitter and swing-arm bump. Leg/wheel feet relative motion is
   * excluded: every pair involving a leg or wheel capsule is >= 60 mm thick, far above the ~35 mm max per-step
   * foot travel.
   */
  public getMotionSweepBoundM(a: Float64Array, b: Float64Array): number {
    if (a[SNAP_MODE] !== b[SNAP_MODE]) return Infinity;
    const R = PLATFORM_SWEEP_RADIUS_M;
    let d =
      Math.hypot(b[SNAP_POS_X] - a[SNAP_POS_X], b[SNAP_POS_Z] - a[SNAP_POS_Z]) +
      Math.abs(wrapPi(b[SNAP_YAW] - a[SNAP_YAW])) * R;
    if (a[SNAP_MODE] === 0) {
      d +=
        Math.abs(b[SNAP_BODY_H] - a[SNAP_BODY_H]) +
        (Math.abs(b[SNAP_BODY_P] - a[SNAP_BODY_P]) + Math.abs(b[SNAP_BODY_R] - a[SNAP_BODY_R])) * R;
      // Applied trot heave + roll (linearly blended between snapshots, see applyMotionState)
      d +=
        Math.abs(b[SNAP_OSC_BOB] - a[SNAP_OSC_BOB]) + Math.abs(b[SNAP_OSC_ROLL] - a[SNAP_OSC_ROLL]) * R;
    } else {
      // Rover heave 0.0025*sin(19*dist) + roll jitter 0.006*cos(13*dist) (x rolling factor) + accel squat pitch,
      // plus the platform_suspension_* swing-arm bump 0.005*sin(21*dist + ...) (x rolling factor)
      const dist0 = SNAP_DRIVE + DRIVE_DIST;
      const squat = SNAP_DRIVE + DRIVE_SQUAT;
      const rolling = SNAP_DRIVE + DRIVE_ROLLING;
      const rfMax = Math.max(a[rolling], b[rolling]);
      d +=
        Math.abs(b[dist0] - a[dist0]) * (0.0025 * 19 + 0.006 * 13 * R + 0.005 * 21) * rfMax +
        Math.abs(b[rolling] - a[rolling]) * (0.0025 + 0.006 * R + 0.005) +
        Math.abs(b[squat] - a[squat]) * R;
    }
    return d;
  }

  /**
   * True when the next `update()` can still move any platform-carried part: a velocity command or residual
   * smoothed velocity, quadruped posture still converging / gait still blending out, or rover drive filters.
   */
  public hasPendingMotion(): boolean {
    const quad = this.mode === 'quadruped';
    if (this.velCmd.vx !== 0 || this.velCmd.yawRate !== 0 || (quad && this.velCmd.vy !== 0)) return true;
    if (
      Math.abs(this.smoothedVel.vx) + Math.abs(this.smoothedVel.vy) + Math.abs(this.smoothedVel.yawRate) >
      PENDING_MOTION_EPS
    ) {
      return true;
    }
    if (quad) {
      if (
        Math.abs(this.targetBodyHeight - this.currentBodyHeight) +
          Math.abs(this.targetBodyPitch - this.currentBodyPitch) +
          Math.abs(this.targetBodyRoll - this.currentBodyRoll) +
          Math.abs(this.postureStage[0] - this.currentBodyHeight) +
          Math.abs(this.postureStage[1] - this.currentBodyPitch) +
          Math.abs(this.postureStage[2] - this.currentBodyRoll) >
        PENDING_MOTION_EPS
      ) {
        return true;
      }
      return (
        this.quadruped.getGaitBlend() > PENDING_MOTION_EPS ||
        // A guard-held trot oscillation still re-joining its (zero) target moves the body
        Math.abs(this.quadruped.getOscBob()) + Math.abs(this.quadruped.getOscRoll()) > PENDING_MOTION_EPS ||
        Math.abs(this.quadruped.getStrideVx()) +
          Math.abs(this.quadruped.getStrideVy()) +
          Math.abs(this.quadruped.getStrideYawRate()) >
          PENDING_MOTION_EPS
      );
    }
    return this.rover.hasDriveMotion(PENDING_MOTION_EPS);
  }

  /**
   * Rigid-contact stop: zeroes the velocity command AND the smoothed body velocity (the base stops dead
   * at contact) and freezes posture targets at the current posture so nothing keeps pushing.
   */
  public haltMotion(): void {
    this.velCmd.vx = 0;
    this.velCmd.vy = 0;
    this.velCmd.yawRate = 0;
    this.smoothedVel.vx = 0;
    this.smoothedVel.vy = 0;
    this.smoothedVel.yawRate = 0;
    this.targetBodyHeight = this.currentBodyHeight;
    this.targetBodyPitch = this.currentBodyPitch;
    this.targetBodyRoll = this.currentBodyRoll;
    this.syncPostureProfileToCurrent();
    // The rover's chassis velocity filter stops with the body (pose unchanged; squat/rolling slew from here on)
    this.rover.haltDrive();
  }

  /**
   * Writes into `out` the step a -> b with only the BODY OSCILLATION held at `a`: the quadruped's trot heave/roll
   * or the rover's suspension (heave/roll jitter phase = distance, squat pitch, rolling amplitude). Everything that
   * is kinematically tied to the ground keeps advancing exactly as in b: the body translates/turns/re-postures, the
   * quadruped keeps stepping (gait phase/blend/stride, stance paws planted) and the rover's wheels keep rolling
   * with the body (wheel spin from b). Physically: the body's sprung/bobbing motion pauses for this step while a
   * touching hand/leg/wheel would otherwise be bobbed into a rigid obstacle; nothing skids. The held state
   * re-joins its natural motion smoothly afterwards (trot slew limits; the rover's distance phase simply resumes).
   */
  public holdOscillationState(
    a: Float64Array,
    b: Float64Array,
    out: Float64Array,
    contactLink: string | null = null,
  ): void {
    for (let i = 0; i < PLATFORM_MOTION_SNAPSHOT_LEN; i++) out[i] = b[i];
    if (a[SNAP_MODE] !== b[SNAP_MODE]) return;
    if (a[SNAP_MODE] === 0) {
      out[SNAP_OSC_BOB] = a[SNAP_OSC_BOB];
      out[SNAP_OSC_ROLL] = a[SNAP_OSC_ROLL];
      // The touching leg's paw stays where it is on/over the ground (a stance paw already is planted; a swing paw
      // pauses its travel toward the next foothold for this step) while the other three legs keep stepping
      const leg = contactLink !== null ? QUAD_LEG_INDEX_BY_LINK.get(contactLink) : undefined;
      if (leg !== undefined) {
        const fx = SNAP_FEET + leg * 2;
        // World position of the paw at a, expressed in b's root frame
        const ya = a[SNAP_YAW];
        const yb = b[SNAP_YAW];
        const ax = a[fx];
        const az = a[fx + 1];
        const wx = ax * Math.cos(ya) + az * Math.sin(ya) + a[SNAP_POS_X] - b[SNAP_POS_X];
        const wz = -ax * Math.sin(ya) + az * Math.cos(ya) + a[SNAP_POS_Z] - b[SNAP_POS_Z];
        out[fx] = wx * Math.cos(yb) - wz * Math.sin(yb);
        out[fx + 1] = wx * Math.sin(yb) + wz * Math.cos(yb);
      }
    } else {
      out[SNAP_DRIVE + DRIVE_DIST] = a[SNAP_DRIVE + DRIVE_DIST];
      out[SNAP_DRIVE + DRIVE_SQUAT] = a[SNAP_DRIVE + DRIVE_SQUAT];
      out[SNAP_DRIVE + DRIVE_ROLLING] = a[SNAP_DRIVE + DRIVE_ROLLING];
    }
  }

  /**
   * Last-resort escape step (quadruped only): `out` = step a -> b with the WHOLE gait (phase/blend/stride) and the
   * body oscillation held at `a`, and EVERY paw kept where it is in the world: the body sways over its four planted
   * (or paused swing) paws while the leg IK re-poses the legs, so no stance paw slides. (It used to keep the paws
   * fixed in the root frame, i.e. the legs rode rigidly with the body and all stance paws skated up to 3.8-6.6 mm per
   * step, V4.) Used by the base guard only inside its short escape window (a few cm, within leg reach) when even the
   * stepping legs would push a touching leg deeper. The rover never needs it: its wheels/suspension geometry is fully
   * covered by `holdOscillationState` (wheel spin moves no collider), so this returns false there.
   */
  public holdLocomotionState(a: Float64Array, b: Float64Array, out: Float64Array): boolean {
    if (a[SNAP_MODE] !== 0 || b[SNAP_MODE] !== 0) return false;
    this.holdOscillationState(a, b, out);
    out[SNAP_GAIT_PHASE] = a[SNAP_GAIT_PHASE];
    out[SNAP_GAIT_BLEND] = a[SNAP_GAIT_BLEND];
    out[SNAP_STRIDE_X] = a[SNAP_STRIDE_X];
    out[SNAP_STRIDE_Y] = a[SNAP_STRIDE_Y];
    out[SNAP_STRIDE_YAW] = a[SNAP_STRIDE_YAW];
    // World position of each paw at a, expressed in b's root frame (same transform as the touching-leg pin)
    const ya = a[SNAP_YAW];
    const yb = b[SNAP_YAW];
    const ca = Math.cos(ya);
    const sa = Math.sin(ya);
    const cb = Math.cos(yb);
    const sb = Math.sin(yb);
    for (let leg = 0; leg < QuadrupedBase.FOOT_STATE_LEN / 2; leg++) {
      const fx = SNAP_FEET + leg * 2;
      const ax = a[fx];
      const az = a[fx + 1];
      const wx = ax * ca + az * sa + a[SNAP_POS_X] - b[SNAP_POS_X];
      const wz = -ax * sa + az * ca + a[SNAP_POS_Z] - b[SNAP_POS_Z];
      out[fx] = wx * cb - wz * sb;
      out[fx + 1] = wx * sb + wz * cb;
    }
    return true;
  }

  public getArmMountTransform(out?: WorldPose): WorldPose {
    return this.getActiveBase().getArmMountTransform(out);
  }

  public getBinMountTransform(out?: WorldPose): WorldPose {
    return this.getActiveBase().getBinMountTransform(out);
  }

  public getBinDropTargetWorldPos(out?: THREE.Vector3): THREE.Vector3 {
    return this.harvestBin.getDropTargetWorldPos(out);
  }

  public getBinInteriorBounds(): BinInteriorBounds {
    return this.harvestBin.getInteriorBounds();
  }

  public getMastCameraTransform(out?: WorldPose): WorldPose {
    return this.getActiveBase().getMastCameraTransform(out);
  }

  public getFrontCameraTransform(out?: WorldPose): WorldPose {
    return this.getActiveBase().getFrontCameraTransform(out);
  }

  /**
   * Emits zero-allocation world-space solid collision primitives covering HarvestBin
   * (9 rigid hollow walls/rim/floor OBBs + 1 non-rigid foliage guard OBB), active platform
   * chassis deck, battery/power boxes, elevated camera mast + pod, and legs/wheels.
   */
  public getSolidColliders(): SolidCollisionPrimitive[] {
    const out = this.solidCollidersBuf;
    out.length = 0;
    if (!this.physicsEnabled) return out;
    this.harvestBin.appendSolidColliders(out);
    this.getActiveBase().getSolidColliders(out);
    return out;
  }

  public containsBerryInBin(worldPos: THREE.Vector3 | Vec3Tuple): boolean {
    return this.harvestBin.containsBerry(worldPos);
  }

  /** Carrier-frame delta transform for the current step so SimEngine/plants can advect binned berries smoothly. */
  public getBinFrameDelta(out?: BinFrameDelta): BinFrameDelta {
    return this.harvestBin.getFrameDelta(out);
  }

  /** Advects a resting berry's world position by this frame's bin carrier motion, clamped inside the cushioned bin. */
  public advectBinnedPoint(
    worldPos: THREE.Vector3,
    out?: THREE.Vector3,
    berryRadius = 0.011,
  ): THREE.Vector3 {
    return this.harvestBin.advectBinnedPoint(worldPos, out, berryRadius);
  }

  /** Clamps a world position cleanly inside the HarvestBin's cushioned interior volume. */
  public clampPointInsideBin(
    worldPos: THREE.Vector3,
    berryRadius = 0.011,
    out?: THREE.Vector3,
  ): THREE.Vector3 {
    return this.harvestBin.clampPointInsideBin(worldPos, berryRadius, out);
  }

  public getBinnedBerryIds(): string[] {
    return this.harvestBin.getBinnedBerryIds();
  }

  public registerBinnedBerry(berryId: string): void {
    this.harvestBin.registerBinnedBerry(berryId);
  }

  public unregisterBinnedBerry(berryId: string): void {
    this.harvestBin.unregisterBinnedBerry(berryId);
  }

  public dispose(): void {
    if (this.physicsWorld.ready) {
      if (this.chassisCollider) {
        this.physicsWorld.unregisterColliderTag(this.chassisCollider.handle);
      }
      if (this.deckCollider) {
        this.physicsWorld.unregisterColliderTag(this.deckCollider.handle);
      }
      if (this.chassisBody) {
        this.physicsWorld.removeRigidBody(this.chassisBody);
      }
    }
    this.chassisCollider = null;
    this.deckCollider = null;
    this.chassisBody = null;

    this.harvestBin.dispose();
    this.quadruped.dispose();
    this.rover.dispose();
  }
}

export function createMobilePlatformModule(
  physicsWorld: IPhysicsWorld,
  initialMode: PlatformMode = 'quadruped',
): IMobilePlatformModule {
  return new MobilePlatformModule(physicsWorld, initialMode);
}
