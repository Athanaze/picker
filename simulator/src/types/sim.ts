import type * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import type {
  PlantReplaySnapshot,
  RecordedTrace,
  ReplayState,
  RobotProprioception,
  TactileGripTelemetry,
  TraceKeyframe,
} from './trace';

export type {
  PlantReplaySnapshot,
  RecordedTrace,
  ReplayState,
  RobotProprioception,
  TactileGripTelemetry,
  TraceBerrySnapshot,
  TraceIndexEntry,
  TraceIndexFile,
  TraceKeyframe,
  TraceMetadata,
  TraceToolEvent,
  WristOpticalBasis,
} from './trace';
export { INITIAL_REPLAY_STATE } from './trace';

// ============================================================================
// Primitive Math & Transform Tuples
// ============================================================================

export type Vec3Tuple = [number, number, number];
export type QuatTuple = [number, number, number, number]; // [x, y, z, w]
export type Quat4Tuple = QuatTuple;

export type SceneMode = 'orchard' | 'focus';

export type FocusScenarioId =
  | 'gentle_pick'
  | 'side_poke'
  | 'squish_release'
  | 'hard_crush'
  | 'unripe_tug';

export interface DebugContactPoint {
  pos: Vec3Tuple;
  normal: Vec3Tuple;
  forceN: number;
  fingerIndex: number;
  berryId: string;
}

export interface FingerContactFeedback {
  forcesN: [number, number, number, number];
  /** Per-finger penetration depth into a berry (meters, >= 0) so AmazingHand stops flexing right at the compressed berry surface instead of slicing through! */
  contactDepthM: [number, number, number, number];
  anyRuptured: boolean;
  fingerStains: [boolean, boolean, boolean, boolean];
  /** Optional live debug contact points & normal forces for PhysicsDebugOverlay */
  debugContacts?: DebugContactPoint[];
}

export interface SolidCollisionPrimitive {
  id: string;
  kind: 'capsule' | 'box';
  role:
    | 'finger_pad'
    | 'palm'
    | 'arm'
    | 'wrist_cam'
    | 'bin'
    | 'base'
    | 'wire'
    | 'ground'
    | 'post'
    | 'pot';
  /** True for rigid non-yielding obstacles (bin walls/floor, chassis, mast, ground, trellis posts, Focus tray/pedestal/pot) that physically block robot arm/hand motion */
  rigid?: boolean;
  /** 0=index, 1=middle, 2=ring, 3=thumb (for role === 'finger_pad') */
  fingerIndex?: 0 | 1 | 2 | 3;
  // For capsule:
  a?: Vec3Tuple;
  b?: Vec3Tuple;
  radius?: number;
  /** Inward grasp normal for finger pads (unit vector pointing into grasp pocket) */
  padNormal?: Vec3Tuple;
  // For oriented box (e.g. HarvestBin, chassis):
  center?: Vec3Tuple;
  halfExtents?: Vec3Tuple;
  quat?: Quat4Tuple;
}

export interface RigidCollisionState {
  /**
   * CONFIRMED stall: a robot link is in rigid contact AND the arm/fingers made no meaningful progress toward the
   * commanded target for >= RIGID_STALL_CONFIRM_SEC (0.15 s) of sim time. Cleared immediately by a new arm/finger command.
   */
  stalled: boolean;
  /** A rigid contact limited arm or finger motion this frame (a joint/finger was blocked or diverted into a slide) */
  contact: boolean;
  /** In rigid contact this frame but the arm/fingers still made meaningful progress (per-joint slide / escape) */
  sliding: boolean;
  /** Accumulated sim seconds in rigid contact without meaningful progress (stall confirmation timer) */
  noProgressSec: number;
  contactRole: string | null;
  contactLink: string | null;
  maxPenetrationM: number;
  /**
   * FINGER-only view (hand tools): a rigid obstacle stopped a finger this frame (`fingersContact`), and that finger
   * stop persisted with no finger progress toward its commanded flex/abduct for RIGID_STALL_CONFIRM_SEC
   * (`fingersStalled`). Independent of the arm: an arm resting on an obstacle while the fingers close freely
   * reports `stalled`/`contact` but not these.
   */
  fingersContact?: boolean;
  fingersStalled?: boolean;
  fingerContactRole?: string | null;
  fingerContactLink?: string | null;
}

/** Result of `IRobotAssemblyModule.probeRigidPenetration()` (reused object, zero allocation) */
export interface RigidPenetrationProbe {
  /** Max robot-vs-rigid-obstacle penetration depth (m) of the current pose / mount / obstacle set */
  maxPenM: number;
  /** Obstacle role of the deepest pair ("bin", "base", "post", "wire", "ground", ...) or null */
  role: string | null;
  /** Robot collider id of the deepest pair or null */
  link: string | null;
  /** Obstacle primitive id of the deepest pair or null */
  obstacleId: string | null;
}

export interface WorldPose {
  position: THREE.Vector3;
  quaternion: THREE.Quaternion;
}

export interface SerializablePose {
  position: Vec3Tuple;
  quaternion: QuatTuple;
}

// ============================================================================
// Shared Spatial Layout Constants (Right-handed Y-up, meters)
// ============================================================================
// - Ground walking lane surface: y = 0.0
// - Robot walks along Z axis (local -Z is forward, +X is robot-right facing hero bush row)
// - Hero raspberry row bed center: x = +0.54 m, raised bed top y = 0.08 m
// - Fruiting canes arch toward aisle into x = +0.26..+0.42 m, y = 0.46..0.78 m
//   putting prime ripe berries squarely in SO-101 + Amazing Hand reach (~0.20..0.44 m from base)
// - Rear Harvest Bin sits at local (0, +0.03, +0.14) from body center (~0.24 m behind SO-101 base)

export const SCENE_LAYOUT = {
  robotStartPos: [0.0, 0.0, 0.0] as Vec3Tuple,
  robotStartYaw: 0.0, // facing -Z, right side (+X) faces hero berry row
  defaultBodyHeight: 0.36,

  // Mount offsets in mobile base body local frame (origin = body center at y = bodyHeight)
  armMountLocalOffset: [0.0, 0.045, -0.10] as Vec3Tuple,
  binMountLocalOffset: [0.0, 0.025, 0.145] as Vec3Tuple,
  mastCameraLocalOffset: [-0.08, 0.44, 0.04] as Vec3Tuple,
  frontCameraLocalOffset: [0.0, 0.015, -0.265] as Vec3Tuple,

  // Harvest bin internal dimensions (meters)
  binInnerSize: [0.21, 0.105, 0.155] as Vec3Tuple,

  // Hero raspberry row (to robot's right, +X)
  heroRowX: 0.54,
  heroBedWidth: 0.46,
  heroBedHeight: 0.08,
  heroBushPositions: [
    [0.54, 0.08, -0.12] as Vec3Tuple, // Hero Bush 1 — directly beside robot start
    [0.54, 0.08, -1.12] as Vec3Tuple, // Hero Bush 2 — one step forward along -Z
    [0.54, 0.08, 0.88] as Vec3Tuple,  // Hero Bush 3 — behind robot start
  ],
  // Trellis posts placed cleanly between hero bushes so arm never collides with posts
  trellisPostZ: [-4.8, -2.55, -1.68, 0.42, 2.55, 4.8] as number[],
  trellisWireHeights: [0.55, 0.96] as number[],
  trellisCrossbarHalfWidth: 0.14,

  // Flanking background rows for realistic farm depth & parallax
  flankingRowX: [-1.48, 2.28, 4.05, -3.25] as number[],
  rowHalfLength: 9.0,
} as const;

// ============================================================================
// Rapier3D Collision Groups (16-bit membership << 16 | 16-bit filter)
// ============================================================================

export const CollisionGroups = {
  TERRAIN: 1 << 0,
  ROBOT_BASE: 1 << 1,
  ROBOT_ARM: 1 << 2,
  HAND_FINGERS: 1 << 3,
  PLANT_CANES: 1 << 4,
  PLANT_LEAVES: 1 << 5,
  BERRIES: 1 << 6,
  HARVEST_BIN: 1 << 7,
  ALL: 0xffff,
} as const;

export type CollisionGroupBit = (typeof CollisionGroups)[keyof typeof CollisionGroups];

/** Pack Rapier interaction groups: upper 16 bits = membership, lower 16 bits = filter. */
export function makeCollisionGroups(membership: number, filter: number): number {
  return (((membership & 0xffff) << 16) | (filter & 0xffff)) >>> 0;
}

export const DefaultCollisionMasks = {
  terrain: makeCollisionGroups(
    CollisionGroups.TERRAIN,
    CollisionGroups.ROBOT_BASE |
      CollisionGroups.ROBOT_ARM |
      CollisionGroups.HAND_FINGERS |
      CollisionGroups.BERRIES |
      CollisionGroups.HARVEST_BIN,
  ),
  robotBase: makeCollisionGroups(
    CollisionGroups.ROBOT_BASE,
    CollisionGroups.TERRAIN | CollisionGroups.PLANT_CANES | CollisionGroups.BERRIES,
  ),
  robotArm: makeCollisionGroups(
    CollisionGroups.ROBOT_ARM,
    CollisionGroups.TERRAIN |
      CollisionGroups.PLANT_CANES |
      CollisionGroups.PLANT_LEAVES |
      CollisionGroups.BERRIES |
      CollisionGroups.HARVEST_BIN,
  ),
  handFingers: makeCollisionGroups(
    CollisionGroups.HAND_FINGERS,
    CollisionGroups.TERRAIN |
      CollisionGroups.PLANT_CANES |
      CollisionGroups.PLANT_LEAVES |
      CollisionGroups.BERRIES |
      CollisionGroups.HARVEST_BIN,
  ),
  plantCanes: makeCollisionGroups(
    CollisionGroups.PLANT_CANES,
    CollisionGroups.ROBOT_BASE | CollisionGroups.ROBOT_ARM | CollisionGroups.HAND_FINGERS,
  ),
  plantLeaves: makeCollisionGroups(
    CollisionGroups.PLANT_LEAVES,
    CollisionGroups.ROBOT_ARM | CollisionGroups.HAND_FINGERS,
  ),
  berries: makeCollisionGroups(
    CollisionGroups.BERRIES,
    CollisionGroups.TERRAIN |
      CollisionGroups.ROBOT_BASE |
      CollisionGroups.ROBOT_ARM |
      CollisionGroups.HAND_FINGERS |
      CollisionGroups.HARVEST_BIN |
      CollisionGroups.BERRIES,
  ),
  harvestBin: makeCollisionGroups(
    CollisionGroups.HARVEST_BIN,
    CollisionGroups.BERRIES | CollisionGroups.ROBOT_ARM | CollisionGroups.HAND_FINGERS | CollisionGroups.TERRAIN,
  ),
} as const;

// ============================================================================
// Physics Contact & Force Types
// ============================================================================

export interface ColliderTag {
  kind: 'terrain' | 'robot_base' | 'robot_arm' | 'hand_finger' | 'cane' | 'leaf' | 'berry' | 'harvest_bin';
  id: string;
  subId?: string;
}

export interface ContactInfo {
  colliderA: number;
  colliderB: number;
  tagA?: ColliderTag;
  tagB?: ColliderTag;
  point: Vec3Tuple;
  normal: Vec3Tuple;
  penetration: number;
  estimatedForceN: number;
}

export interface IPhysicsWorld {
  readonly ready: boolean;
  readonly rapier: typeof RAPIER;
  readonly world: RAPIER.World;
  readonly fixedDt: number;
  init(): Promise<void>;
  step(dtSec: number): void;
  registerColliderTag(handle: number, tag: ColliderTag): void;
  unregisterColliderTag(handle: number): void;
  getColliderTag(handle: number): ColliderTag | undefined;
  getContactsForCollider(handle: number): ContactInfo[];
  getContactsBetweenKinds(kindA: ColliderTag['kind'], kindB: ColliderTag['kind']): ContactInfo[];
  getAllContacts(): ContactInfo[];
  removeRigidBody(body: RAPIER.RigidBody): void;
  removeCollider(collider: RAPIER.Collider): void;
  dispose(): void;
}

// ============================================================================
// SO-101 5-DOF Follower Arm State & Commands
// ============================================================================

export type SO101JointName =
  | 'shoulder_pan'
  | 'shoulder_lift'
  | 'elbow_flex'
  | 'wrist_flex'
  | 'wrist_roll';

export const SO101_JOINT_NAMES: readonly SO101JointName[] = [
  'shoulder_pan',
  'shoulder_lift',
  'elbow_flex',
  'wrist_flex',
  'wrist_roll',
] as const;

export const SO101_JOINT_LIMITS: Record<SO101JointName, { min: number; max: number }> = {
  shoulder_pan: { min: -Math.PI, max: Math.PI },
  shoulder_lift: { min: -1.75, max: 1.75 },
  elbow_flex: { min: -1.85, max: 1.85 },
  wrist_flex: { min: -1.85, max: 1.85 },
  wrist_roll: { min: -Math.PI, max: Math.PI },
};

export interface JointAxisState {
  name: SO101JointName;
  target: number; // radians
  actual: number; // radians
  velocity: number; // rad/s
  load: number; // 0..1 normalized servo load
  min: number;
  max: number;
}

export type SO101JointTargets = Partial<Record<SO101JointName, number>>;

export interface IKTarget {
  x: number;
  y: number;
  z: number;
  pitch?: number; // radians (0 = level horizontal, negative = pitched down)
  roll?: number;  // radians
  frame?: 'world' | 'robot';
  speed?: number; // 0.1..2.0 multiplier
}

export interface SO101JointState {
  joints: Record<SO101JointName, JointAxisState>;
  endEffectorPos: Vec3Tuple;
  endEffectorQuat: QuatTuple;
  ikTarget: IKTarget | null;
  ikReachable: boolean;
  ikErrorM: number;
  wristLedOn: boolean;
  cadLoaded: boolean;
}

// ============================================================================
// Pollen Robotics Amazing Hand (8-DOF, 4 Fingers) State & Commands
// ============================================================================

export type FingerName = 'index' | 'middle' | 'ring' | 'thumb';

export const FINGER_NAMES: readonly FingerName[] = ['index', 'middle', 'ring', 'thumb'] as const;

export type GraspPreset = 'open' | 'spread' | 'pinch' | 'tripod' | 'harvest_cup' | 'curl';

export interface FingerControlTarget {
  flex?: number;       // 0 (extended) .. 1 (fully flexed)
  abduct?: number;     // -1 .. +1
  compliance?: number; // 0 (stiff) .. 1 (very soft compliant)
}

export type HandFingerTargets = Partial<Record<FingerName, FingerControlTarget>> & {
  compliance?: number;
};

export interface FingerState {
  name: FingerName;
  flex: number;               // actual 0..1
  abduct: number;             // actual -1..1
  targetFlex: number;
  targetAbduct: number;
  servoLoads: [number, number]; // [s0, s1] differential Feetech SCS0009 loads (0..1)
  compliance: number;         // 0..1
  contactForceN: number;
  tipWorldPos: Vec3Tuple;
}

export interface AmazingHandState {
  fingers: Record<FingerName, FingerState>;
  preset: GraspPreset | 'custom';
  compliance: number;
  graspCenterWorldPos: Vec3Tuple;
  heldBerryId: string | null;
  totalContactForceN: number;
  gripSqueezeForceN: number;
}

// ============================================================================
// Mobile Base (AgriPup-Q12 Quadruped / LeRover-4WD) State & Specs
// ============================================================================

export type PlatformMode = 'quadruped' | 'rover';

export interface VelocityCommand {
  vx: number;      // forward m/s (along robot local -Z, positive = forward)
  vy: number;      // lateral strafe m/s (quadruped only, positive = right +X)
  yawRate: number; // rad/s (positive = counter-clockwise / turn left)
}

export interface PlatformSpecs {
  id: PlatformMode;
  name: string;
  tagline: string;
  estimatedCostUsd: string;
  payloadKg: number;
  massKg: number;
  footprintM: Vec3Tuple; // [length, width, height]
  pros: string[];
  cons: string[];
}

export interface MobileBaseState {
  mode: PlatformMode;
  position: Vec3Tuple;
  yaw: number;
  bodyHeight: number;
  bodyPitch: number;
  bodyRoll: number;
  velCmd: VelocityCommand;
  gaitPhase: number;
  isMoving: boolean;
  specs: PlatformSpecs;
}

/**
 * Live mobile-base rigid-contact state (`SimController.getBaseCollisionState()`).
 * Every platform motion step (drive / strafe / yaw, quadruped posture & gait heave, rover suspension,
 * platform-mode switch) is swept against the rigid world: the arm + hand vs ALL rigid obstacles, and the
 * platform's own chassis / mast / bin / wheels / legs vs environment obstacles (trellis posts, crossbars,
 * wires, raised beds; the ground plane only for non-contact parts). A step that would push anything deeper
 * than max(0.8 mm, depth before the step) is cut at the contact, the base stops dead (velocity command
 * cancelled) and holds still until the next base MOTION command (non-zero setBaseVelocity / move_base
 * velocity, setBasePose posture change, platform-mode switch, reset), which clears this state.
 * A zero-velocity stop command keeps the hold and this state.
 */
export interface BaseCollisionState {
  /** True while base motion is stopped by a rigid contact (until the next base motion command) */
  blocked: boolean;
  /** Obstacle role that stopped the base ('post' incl. crossbars, 'wire', 'ground' incl. raised beds, 'bin', 'base') or null */
  contactRole: string | null;
  /** Robot link or platform part that made the blocking contact (e.g. 'hand_index_pad', 'platform_wheel_1') or null */
  contactLink: string | null;
  /** Deepest rigid penetration (m) at the held base pose (<= max(0.8 mm, depth before the step)) */
  maxPenetrationM: number;
  /** Sim time (s) at which the base was stopped (0 when not blocked) */
  simTimeSec: number;
}

// ============================================================================
// Raspberry Fruit, Canes & Harvest Telemetry
// ============================================================================

export type BerryState = 'attached' | 'held' | 'falling' | 'binned' | 'dropped';

export interface BerryInfo {
  id: string;
  ripeness: number; // 0 (green) .. 0.5 (coral) .. 0.85 (ripe ruby) .. 1.0 (overripe dark)
  state: BerryState;
  bruiseLevel: number; // 0 (pristine) .. 1 (crushed)
  qualityScore: number; // 0..100
  worldPos: Vec3Tuple;
  receptacleWorldPos: Vec3Tuple;
  detachmentForceN: number;
  appliedPullForceN: number;
  caneId: string;
  bushId: string;
  /** Current reversible viscoelastic compression strain (0..1) */
  elasticStrain?: number;
  /** Permanent plastic bruising/flattening strain (0..1) */
  plasticStrain?: number;
  /** True if catastrophic crush/rupture occurred (quality=0, juice splash) */
  squished?: boolean;
  /** Number of Amazing Hand finger pads/palm currently in physical contact with this berry */
  contactFingerCount?: number;
  /** Current 2-DOF flexible pedicel swing deflection angle (radians) */
  pedicelDeflectionRad?: number;
  /** Axial slip distance along creamy-white conical receptacle during harvest pull (meters, 0..0.009) */
  pullOffsetM?: number;
  /** This berry's physical (collision) radius, m (berries vary ~8-12 mm; QA metrics use it, not a nominal size) */
  radiusM?: number;
}

export interface HarvestStats {
  ripeTotal: number;
  totalBerries: number;
  pickedCount: number;
  binnedCount: number;
  bruisedCount: number;
  squishedCount?: number;
  droppedCount: number;
  averageQuality: number; // 0..100
}

export type PlantationPreset = 'sparse' | 'standard' | 'lush' | 'jungle';

export interface PlantPhysicsConfig {
  seed: number;
  caneStiffness: number;     // 0.2 .. 2.0 (default 1.0)
  caneDamping: number;       // 0.2 .. 2.0 (default 1.0)
  leafDensity: number;       // legacy alias kept synced with foliageDensity
  plantationPreset?: PlantationPreset;
  plantationDensity: number; // 0.5 .. 2.5 (default 1.45 — bush spacing + canes/bush + flanking rows)
  foliageDensity: number;    // 0.5 .. 2.2 (default 1.35 — overlapping 3/5-leaflet canopy wall)
  clusterAbundance: number;  // 0.5 .. 2.5 (default 1.65 — berries/buds per panicle & clusters/cane)
  clusterTightness: number;  // 0.15 .. 1.0 (default 0.82 — tight drooping "grape" bunching)
  ripeRatio: number;         // 0.20 .. 0.90 (default 0.55 — crimson ripe vs peach/green mix)
  /** Single-plant Physics Focus Lab mode (100% interactive soft-body berries, zero ghost companion berries) */
  focusMode?: boolean;
}

export interface PlantationPresetSpec {
  id: PlantationPreset;
  label: string;
  description: string;
  plantationDensity: number;
  foliageDensity: number;
  clusterAbundance: number;
  clusterTightness: number;
  ripeRatio: number;
}

export const PLANTATION_PRESETS: Record<PlantationPreset, PlantationPresetSpec> = {
  sparse: {
    id: 'sparse',
    label: 'Sparse',
    description: 'Open canes & light fruit clusters for easy line-of-sight testing',
    plantationDensity: 0.65,
    foliageDensity: 0.70,
    clusterAbundance: 0.75,
    clusterTightness: 0.35,
    ripeRatio: 0.50,
  },
  standard: {
    id: 'standard',
    label: 'Standard',
    description: 'Balanced training row matching recorded showcase traces',
    plantationDensity: 1.0,
    foliageDensity: 1.0,
    clusterAbundance: 1.0,
    clusterTightness: 0.45,
    ripeRatio: 0.55,
  },
  lush: {
    id: 'lush',
    label: 'Lush',
    description: 'Dense commercial hedgerow with heavy drooping raspberry bunches',
    plantationDensity: 1.45,
    foliageDensity: 1.35,
    clusterAbundance: 1.65,
    clusterTightness: 0.82,
    ripeRatio: 0.55,
  },
  jungle: {
    id: 'jungle',
    label: 'Jungle',
    description: 'Ultra-dense overlapping plantation wall packed with grape-like clusters',
    plantationDensity: 2.25,
    foliageDensity: 2.0,
    clusterAbundance: 2.35,
    clusterTightness: 0.96,
    ripeRatio: 0.62,
  },
};

export const LEGACY_TRACE_PLANT_CONFIG: Omit<PlantPhysicsConfig, 'seed'> = {
  caneStiffness: 1.0,
  caneDamping: 1.0,
  leafDensity: 1.0,
  plantationPreset: 'standard',
  plantationDensity: 1.0,
  foliageDensity: 1.0,
  clusterAbundance: 1.0,
  clusterTightness: 0.45,
  ripeRatio: 0.55,
  focusMode: false,
};

export const DEFAULT_PLANT_PHYSICS_CONFIG: PlantPhysicsConfig = {
  seed: 42,
  caneStiffness: 1.0,
  caneDamping: 1.0,
  leafDensity: PLANTATION_PRESETS.lush.foliageDensity,
  plantationPreset: 'lush',
  plantationDensity: PLANTATION_PRESETS.lush.plantationDensity,
  foliageDensity: PLANTATION_PRESETS.lush.foliageDensity,
  clusterAbundance: PLANTATION_PRESETS.lush.clusterAbundance,
  clusterTightness: PLANTATION_PRESETS.lush.clusterTightness,
  ripeRatio: PLANTATION_PRESETS.lush.ripeRatio,
  focusMode: false,
};

/** Exact legacy-trace layout guard so saved showcase_01..04 traces replay with 100% identical berry IDs & poses. */
export function isLegacyTracePlantConfig(cfg: Partial<PlantPhysicsConfig>): boolean {
  const pd = cfg.plantationDensity ?? 1.0;
  const fd = cfg.foliageDensity ?? cfg.leafDensity ?? 1.0;
  const ca = cfg.clusterAbundance ?? 1.0;
  const ct = cfg.clusterTightness ?? 0.45;
  const rr = cfg.ripeRatio ?? 0.55;
  return (
    Math.abs(pd - 1.0) < 0.01 &&
    Math.abs(fd - 1.0) < 0.01 &&
    Math.abs(ca - 1.0) < 0.01 &&
    Math.abs(ct - 0.45) < 0.01 &&
    Math.abs(rr - 0.55) < 0.01
  );
}

// ============================================================================
// Optical Camera Simulation Types
// ============================================================================

export type OpticalCameraId = 'wrist' | 'mast' | 'front';

export const OPTICAL_CAMERA_IDS: readonly OpticalCameraId[] = ['wrist', 'mast', 'front'] as const;

export interface OpticalParams {
  id: OpticalCameraId;
  label: string;
  focalLengthMm: number;       // 10..120 mm equivalent (OPTICAL_PARAM_LIMITS)
  fovDeg: number;              // vertical FOV degrees (opticalFovFromFocalMm)
  fStop: number;               // 1.4..16
  focusDistanceM: number;      // 0.08..5.0 meters
  autofocus: boolean;
  exposureEv: number;          // -3..+3 EV
  iso: number;                 // 100..6400
  distortionK1: number;        // -0.35..+0.35 Brown-Conrady radial k1
  chromaticAberration: number; // 0..1
  vignette: number;            // 0..1
  sensorNoise: number;         // 0..1 multiplier
  resolution: { w: number; h: number };
}

/**
 * Focal-length equivalence of the onboard cameras: the VERTICAL field of view follows from the equivalent focal
 * length as fovDeg = 2 * atan(H / (2 * f)) with H = 30 mm (24 mm <-> 64.0 deg vertical). Images are 4:3
 * (512 x 384), so the focal length in pixels is 192 / tan(fovDeg / 2) (307.2 px at 64 deg) and the horizontal FOV is
 * 2 * atan(4/3 * tan(fovDeg / 2)).
 */
export const OPTICAL_SENSOR_HEIGHT_MM_EQUIV = 30;

/** Vertical FOV (deg, 0.1 deg resolution) of an equivalent focal length (mm) */
export function opticalFovFromFocalMm(focalMm: number): number {
  return Math.round(2 * Math.atan(OPTICAL_SENSOR_HEIGHT_MM_EQUIV / (2 * focalMm)) * (180 / Math.PI) * 10) / 10;
}

/** Equivalent focal length (mm, 0.1 mm resolution) of a vertical FOV (deg) */
export function opticalFocalMmFromFov(fovDeg: number): number {
  return Math.round((OPTICAL_SENSOR_HEIGHT_MM_EQUIV / (2 * Math.tan((fovDeg * Math.PI) / 360))) * 10) / 10;
}

/** Valid ranges of the pilot-settable optics (values outside are clamped; set_camera_optics reports it) */
export const OPTICAL_PARAM_LIMITS = {
  focalLengthMm: { min: 10, max: 120 },
  /** Derived from the focal-length range: 120 mm -> 14.3 deg, 10 mm -> 112.6 deg (vertical) */
  fovDeg: { min: opticalFovFromFocalMm(120), max: opticalFovFromFocalMm(10) },
  fStop: { min: 1.4, max: 16 },
  focusDistanceM: { min: 0.06, max: 8.0 },
  exposureEv: { min: -3, max: 3 },
} as const;

export interface OpticalParamAdjustment {
  param: 'focalLengthMm' | 'fovDeg' | 'fStop' | 'focusDistanceM' | 'exposureEv';
  requested: number;
  applied: number;
  min: number;
  max: number;
}

/**
 * Clamps a pilot optics request to OPTICAL_PARAM_LIMITS and lists every value that was changed (so the caller can
 * report the applied value instead of clamping silently). Non-finite numbers are dropped. A focal length without a
 * FOV (or vice versa) gets its paired value from the 30 mm equivalence.
 */
export function clampOpticalRequest(next: Partial<OpticalParams>): {
  request: Partial<OpticalParams>;
  adjustments: OpticalParamAdjustment[];
} {
  const request: Partial<OpticalParams> = { ...next };
  const adjustments: OpticalParamAdjustment[] = [];
  for (const param of ['focalLengthMm', 'fovDeg', 'fStop', 'focusDistanceM', 'exposureEv'] as const) {
    const v = next[param];
    if (v === undefined) continue;
    if (typeof v !== 'number' || !Number.isFinite(v)) {
      delete request[param];
      continue;
    }
    const { min, max } = OPTICAL_PARAM_LIMITS[param];
    const applied = Math.min(max, Math.max(min, v));
    request[param] = applied;
    if (applied !== v) adjustments.push({ param, requested: v, applied, min, max });
  }
  // Focal length and vertical FOV are one setting: complete the pair so every consumer applies the same optics
  if (request.focalLengthMm !== undefined && request.fovDeg === undefined) {
    request.fovDeg = opticalFovFromFocalMm(request.focalLengthMm);
  } else if (request.fovDeg !== undefined && request.focalLengthMm === undefined) {
    request.focalLengthMm = opticalFocalMmFromFov(request.fovDeg);
  }
  return { request, adjustments };
}

export const DEFAULT_OPTICAL_PARAMS: Record<OpticalCameraId, OpticalParams> = {
  wrist: {
    id: 'wrist',
    label: 'Wrist Cam (Eye-in-Hand)',
    focalLengthMm: 24,
    fovDeg: 64,
    fStop: 6.3,
    focusDistanceM: 0.22,
    autofocus: true,
    exposureEv: 0.0,
    iso: 400,
    distortionK1: -0.10,
    chromaticAberration: 0.16,
    vignette: 0.24,
    sensorNoise: 0.22,
    resolution: { w: 512, h: 384 },
  },
  mast: {
    id: 'mast',
    label: 'Mast Cam (Workspace)',
    focalLengthMm: 24,
    fovDeg: 64,
    fStop: 2.8,
    focusDistanceM: 0.75,
    autofocus: false,
    exposureEv: 0.0,
    iso: 200,
    distortionK1: -0.08,
    chromaticAberration: 0.12,
    vignette: 0.22,
    sensorNoise: 0.18,
    resolution: { w: 512, h: 384 },
  },
  front: {
    id: 'front',
    label: 'Front Cam (Nav Wide)',
    // 17.3 mm <-> 81.8 deg vertical with the 30 mm equivalence (was labelled 16 mm, which maps to 86.3 deg)
    focalLengthMm: 17.3,
    fovDeg: 81.8,
    fStop: 2.8,
    focusDistanceM: 1.4,
    autofocus: false,
    exposureEv: 0.0,
    iso: 250,
    distortionK1: -0.22,
    chromaticAberration: 0.22,
    vignette: 0.34,
    sensorNoise: 0.2,
    resolution: { w: 512, h: 384 },
  },
};

export interface CameraCaptureResult {
  id: OpticalCameraId;
  dataUrl: string;
  depthDataUrl?: string;
  /** Vertical field of view (deg) the depth map was rendered with (>= the camera's own when a minimum was asked) */
  depthVfovDeg?: number;
  width: number;
  height: number;
  timestampMs: number;
  effectiveFocusM: number;
}

// ============================================================================
// GPU Photorealism Post-FX & AI Neural Sim-to-Real Filter Configs
// ============================================================================

export type ToneMappingMode = 'agx' | 'aces';

export interface PostFXConfig {
  enabled: boolean;
  toneMapping: ToneMappingMode;
  exposure: number;         // 0.6 .. 2.0 (default ~1.22 airy daylight)
  aoStrength: number;       // 0 .. 1.0 (depth GTAO contact occlusion)
  bloomStrength: number;    // 0 .. 0.6 (sunlit HDR bloom / foliage halation)
  casSharpness: number;     // 0 .. 1.0 (AMD FidelityFX CAS)
  viewportDof: boolean;     // subtle background orchard bokeh on main viewport
  viewportDofStrength: number; // 0 .. 1.0
}

export const DEFAULT_POST_FX_CONFIG: PostFXConfig = {
  enabled: true,
  toneMapping: 'agx',
  exposure: 1.20,
  aoStrength: 0.54,
  bloomStrength: 0.12,
  casSharpness: 0.48,
  viewportDof: true,
  viewportDofStrength: 0.48,
};

export type NeuralFilterBackend = 'streamdiffusion' | 'comfyui' | 'fal' | 'cosmos' | 'custom';
export type NeuralFilterMode = 'fast' | 'quality';

export interface NeuralFilterConfig {
  enabled: boolean;
  backend: NeuralFilterBackend;
  endpointUrl: string;
  apiKey: string;
  prompt: string;
  negativePrompt?: string;
  mode: NeuralFilterMode;   // 'fast' (4 LCM steps ~200ms) | 'quality' (7 steps ~380ms)
  seed: number;             // fixed deterministic seed for zero temporal flicker
  guidanceScale: number;    // LCM CFG scale (~1.2..2.2)
  strength: number;         // 0.1 .. 0.85 denoising strength
  controlnetWeight: number; // 0.3 .. 1.2 depth controlnet conditioning weight
  sendDepth: boolean;       // include linearized depth PNG alongside RGB
  applyToLLM: boolean;      // filter camera frames before sending to VLM
  autoRefresh?: boolean;    // auto-enhance in Optical Inspector on view/pose update
}

export const DEFAULT_NEURAL_FILTER_CONFIG: NeuralFilterConfig = {
  enabled: false,
  backend: 'streamdiffusion',
  endpointUrl: 'http://127.0.0.1:8188/api/sim2real',
  apiKey: '',
  prompt:
    'RAW candid DSLR macro photograph of a sunlit organic raspberry farm, dense clustered velvety crimson and peach drupelet raspberries, deeply veined matte green Rubus leaves, matte 3D-printed black robotic arm and teal compliant fingertips, natural dappled daylight, realistic depth of field',
  negativePrompt:
    'cgi, 3d render, plastic, glossy, cartoon, painting, extra berries, distorted fingers, blurry, oversaturated, neon, artifacts',
  mode: 'fast',
  seed: 42,
  guidanceScale: 1.5,
  strength: 0.36,
  controlnetWeight: 0.88,
  sendDepth: true,
  applyToLLM: false,
  autoRefresh: false,
};

// ============================================================================
// Environment & Weather Types
// ============================================================================

export type WeatherPreset =
  | 'golden_hour'
  | 'midday_sun'
  | 'overcast'
  | 'light_rain'
  | 'gusty_wind'
  | 'dusk';

export interface WeatherConfig {
  preset: WeatherPreset;
  sunElevationDeg: number; // -2 .. 85
  sunAzimuthDeg: number;   // 0 .. 360
  windSpeedMs: number;     // 0 .. 15 m/s
  windGustiness: number;   // 0 .. 1
  cloudCover: number;      // 0 .. 1
  rainIntensity: number;   // 0 .. 1
  fogDensity: number;      // 0 .. 0.08
  wristLedOn: boolean;
}

export const WEATHER_PRESETS: Record<WeatherPreset, WeatherConfig> = {
  golden_hour: {
    preset: 'golden_hour',
    sunElevationDeg: 18,
    sunAzimuthDeg: 235,
    windSpeedMs: 0.45,
    windGustiness: 0.12,
    cloudCover: 0.22,
    rainIntensity: 0.0,
    fogDensity: 0.008,
    wristLedOn: false,
  },
  midday_sun: {
    preset: 'midday_sun',
    sunElevationDeg: 66,
    sunAzimuthDeg: 175,
    windSpeedMs: 0.55,
    windGustiness: 0.15,
    cloudCover: 0.12,
    rainIntensity: 0.0,
    fogDensity: 0.003,
    wristLedOn: false,
  },
  overcast: {
    preset: 'overcast',
    sunElevationDeg: 38,
    sunAzimuthDeg: 200,
    windSpeedMs: 0.95,
    windGustiness: 0.22,
    cloudCover: 0.88,
    rainIntensity: 0.0,
    fogDensity: 0.016,
    wristLedOn: false,
  },
  light_rain: {
    preset: 'light_rain',
    sunElevationDeg: 28,
    sunAzimuthDeg: 210,
    windSpeedMs: 1.75,
    windGustiness: 0.30,
    cloudCover: 0.94,
    rainIntensity: 0.72,
    fogDensity: 0.024,
    wristLedOn: true,
  },
  gusty_wind: {
    preset: 'gusty_wind',
    sunElevationDeg: 34,
    sunAzimuthDeg: 245,
    windSpeedMs: 3.80,
    windGustiness: 0.55,
    cloudCover: 0.45,
    rainIntensity: 0.0,
    fogDensity: 0.009,
    wristLedOn: false,
  },
  dusk: {
    preset: 'dusk',
    sunElevationDeg: 2,
    sunAzimuthDeg: 268,
    windSpeedMs: 0.30,
    windGustiness: 0.10,
    cloudCover: 0.35,
    rainIntensity: 0.0,
    fogDensity: 0.018,
    wristLedOn: true,
  },
};

export interface IWindField {
  setParams(windSpeedMs: number, gustiness: number, directionDeg?: number): void;
  sampleWind(x: number, y: number, z: number, timeSec: number, out?: THREE.Vector3): THREE.Vector3;
}

// ============================================================================
// LLM Harness & External Bridge Types
// ============================================================================

export type LLMProvider = 'openai' | 'gemini' | 'anthropic';

export interface LLMConfig {
  provider: LLMProvider;
  baseUrl: string;
  model: string;
  apiKey: string;
  systemPrompt: string;
  taskPrompt: string;
  maxSteps: number;
  stepDelayMs: number;
  camerasToSend: OpticalCameraId[];
}

export interface ToolCallRecord {
  name: string;
  args: Record<string, unknown>;
  result: Record<string, unknown>;
  ok: boolean;
  durationMs: number;
}

export interface HarnessTraceEntry {
  id: string;
  step: number;
  timestampMs: number;
  source: 'llm' | 'demo' | 'bridge' | 'manual';
  thought: string;
  images?: Array<{ cameraId: OpticalCameraId; dataUrl: string }>;
  toolCalls: ToolCallRecord[];
  status: 'running' | 'ok' | 'error';
}

export interface HarnessStatus {
  running: boolean;
  mode: 'idle' | 'llm' | 'demo';
  stepCount: number;
  lastError: string | null;
  statusText: string;
}

export interface PlantPenetrationStats {
  checkedLeaves: number;
  penetratingBin: number;
  penetratingHand: number;
  maxLeafPenetrationM: number;
  maxCanePenetrationM: number;
  maxCalyxPenetrationM: number;
  maxNonGraspedBerryPenetrationM: number;
}

export type ViewportCameraPreset =
  | 'hero'
  | 'arm_closeup'
  | 'berry_closeup'
  | 'bin_view'
  | 'behind_robot'
  | 'overhead'
  | 'focus_lab'
  | 'focus_macro'
  | 'focus_overhead';

export interface ViewportCameraPose {
  position: Vec3Tuple;
  target: Vec3Tuple;
}

export interface SimCommand {
  type:
    | 'capture_cameras'
    | 'move_arm_ik'
    | 'move_arm_delta'
    | 'move_arm_camera_delta'
    | 'set_arm_joints'
    | 'set_hand_fingers'
    | 'hand_grasp_preset'
    | 'move_base'
    | 'set_platform_mode'
    | 'set_wrist_led'
    | 'set_weather'
    | 'set_post_fx'
    | 'set_camera_params'
    | 'set_camera_optics'
    | 'set_plant_config'
    | 'regenerate_plants'
    | 'set_scene_mode'
    | 'set_physics_debug'
    | 'run_focus_scenario'
    | 'start_recording'
    | 'stop_recording'
    | 'reset_session'
    | 'run_demo'
    | 'stop_demo'
    | 'pick_berry'
    | 'reset_sim'
    | 'set_viewport_camera'
    | 'finish_task';
  payload?: Record<string, unknown>;
}

// ============================================================================
// Complete Simulation Snapshot & Module Integration Interfaces
// ============================================================================

export interface SimSnapshot {
  simTimeSec: number;
  fps: number;
  paused: boolean;
  physicsReady: boolean;
  sceneMode: SceneMode;
  physicsDebug: boolean;
  focusScenarioRunning: FocusScenarioId | null;
  fingerContactFeedback?: FingerContactFeedback;
  arm: SO101JointState;
  hand: AmazingHandState;
  base: MobileBaseState;
  harvest: HarvestStats;
  berries: BerryInfo[];
  selectedBerryId: string | null;
  weather: WeatherConfig;
  postFx: PostFXConfig;
  plantConfig: PlantPhysicsConfig;
  plantStats?: {
    caneCount: number;
    interactiveBerryCount: number;
    visualBerryCount: number;
  };
  cameras: Record<OpticalCameraId, OpticalParams>;
  caneMaxDeflectionM: number;
  binWorldPos: Vec3Tuple;
  harnessStatus: HarnessStatus;
  recording: boolean;
  replay: ReplayState;
  loadedModules: {
    environment: boolean;
    platform: boolean;
    robot: boolean;
    plants: boolean;
    cameras: boolean;
  };
}

// ---- Worker Module Contracts (implemented by specialists, wired by SimEngine) ----

export interface IEnvironmentModule {
  readonly group: THREE.Group;
  readonly windField: IWindField;
  readonly sunLight: THREE.DirectionalLight;
  setWeather(config: Partial<WeatherConfig>): void;
  getWeather(): WeatherConfig;
  getWetness(): number; // 0..1 for specular/roughness adjustment on plants/robot
  getAmbientLightScale?(): number; // 0..1 normalized daylight scalar (~0.06 dusk, ~1.0 sunny)
  /** Dynamically thickens/thins flanking farm rows & background berry flecks to match plantationDensity (0.5..2.5) */
  setPlantationDensity?(density: number): void;
  /** Emits world-space solid collision primitives (trellis wires & posts) for zero-clipping foliage parting */
  getSolidColliders?(): SolidCollisionPrimitive[];
  /** Enable/disable orchard Rapier3D static colliders (disabled in Focus Lab mode so invisible beds/posts never interfere) */
  setPhysicsEnabled?(enabled: boolean): void;
  update(dt: number, elapsedSec: number, renderer: THREE.WebGLRenderer, scene: THREE.Scene): void;
  dispose(): void;
}

/** Exact local-space interior cavity geometry of the HarvestBin (single source of truth for Rapier & containment). */
export interface BinInteriorBounds {
  innerHalfX: number;
  innerHalfZ: number;
  floorTopY: number;
  wallTopY: number;
  rimTopY: number;
  foamSinkM: number;
}

export interface IMobilePlatformModule {
  readonly group: THREE.Group;
  setMode(mode: PlatformMode): void;
  getMode(): PlatformMode;
  setVelocityCommand(cmd: Partial<VelocityCommand>): void;
  setBodyPose(opts: { bodyHeight?: number; bodyPitch?: number; bodyRoll?: number }): void;
  teleport(position: Vec3Tuple, yaw?: number): void;
  getState(): MobileBaseState;
  getAllPlatformSpecs(): Record<PlatformMode, PlatformSpecs>;
  getArmMountTransform(out?: WorldPose): WorldPose;
  getBinMountTransform(out?: WorldPose): WorldPose;
  getBinDropTargetWorldPos(out?: THREE.Vector3): THREE.Vector3;
  getBinInteriorBounds?(): BinInteriorBounds;
  getMastCameraTransform(out?: WorldPose): WorldPose;
  getFrontCameraTransform(out?: WorldPose): WorldPose;
  containsBerryInBin(worldPos: THREE.Vector3 | Vec3Tuple): boolean;
  getBinnedBerryIds(): string[];
  registerBinnedBerry(berryId: string): void;
  unregisterBinnedBerry(berryId: string): void;
  /** Emits world-space solid colliders (HarvestBin OBB with foliage buffer, chassis, mast, legs) */
  getSolidColliders?(): SolidCollisionPrimitive[];
  /** Enable/disable mobile base & HarvestBin Rapier3D colliders (disabled in Focus Lab mode) */
  setPhysicsEnabled?(enabled: boolean): void;
  /** Optional direct pose setter for smooth Read-Only Trace Replay */
  setReplayPose?(pose: {
    pos: Vec3Tuple;
    yaw: number;
    bodyHeight: number;
    bodyPitch: number;
    bodyRoll: number;
    mode: PlatformMode;
    gaitPhase: number;
  }): void;
  /**
   * Read-Only Replay: poses the platform exactly at a recorded motion snapshot (`TraceKeyframe.base.motion`,
   * `captureMotionState` layout). Returns false (nothing changed) when the snapshot does not match this build's
   * layout, so the caller falls back to `setReplayPose`.
   */
  applyReplayMotion?(motion: ArrayLike<number>): boolean;
  // ---- Optional exact motion snapshots for SimEngine's rigid-contact base-motion guard (zero alloc) ----
  /** Allocates an opaque motion snapshot buffer (once) */
  createMotionSnapshot?(): Float64Array;
  /** Copies pose, posture, smoothed velocity and gait / drive filter state (not the velocity command) */
  captureMotionState?(out: Float64Array): void;
  /** Poses the platform exactly at `a`, or at the blend a -> b at fraction t, without integrating velocity */
  applyMotionState?(a: Float64Array, b?: Float64Array | null, t?: number): void;
  /** Upper bound (m) on the displacement of any platform-carried point (arm, mast, bin, ...) between two snapshots */
  getMotionSweepBoundM?(a: Float64Array, b: Float64Array): number;
  /** True when the next update() can still move any platform-carried part */
  hasPendingMotion?(): boolean;
  /**
   * Sim seconds the quadruped posture (body height / pitch / roll) still needs to reach its targets with its
   * bounded-jerk profile (0 when settled or on the rover)
   */
  getPostureSettleEtaSec?(): number;
  /** Rigid-contact stop: zero commanded + smoothed velocity and freeze posture targets at the current posture */
  haltMotion?(): void;
  /**
   * out = step a -> b with only the body oscillation (quadruped trot heave/roll, rover suspension heave/squat)
   * held at `a`; legs keep stepping / wheels keep rolling with the body (no skid)
   */
  holdOscillationState?(a: Float64Array, b: Float64Array, out: Float64Array, contactLink?: string | null): void;
  /**
   * out = step a -> b with the whole gait (and body oscillation) held at `a`: legs ride rigidly, stance paws slide.
   * Returns false when the platform has no such state (rover). Base guard escape window only.
   */
  holdLocomotionState?(a: Float64Array, b: Float64Array, out: Float64Array): boolean;
  reset(): void;
  update(dt: number, elapsedSec: number): void;
  dispose(): void;
}

export interface IRobotAssemblyModule {
  readonly group: THREE.Group;
  setBaseMountTransform(pose: WorldPose): void;
  setJointTargets(targets: SO101JointTargets): void;
  setIKTarget(target: IKTarget): { reachable: boolean; errorM: number; solution: Record<SO101JointName, number> };
  clearIKTarget(): void;
  setHandFingers(targets: HandFingerTargets): void;
  setHandPreset(preset: GraspPreset, closure?: number, compliance?: number): void;
  setWristLed(on: boolean): void;
  setHeldBerry(berryId: string | null): void;
  getArmState(): SO101JointState;
  getHandState(): AmazingHandState;
  getWristCameraTransform(out?: WorldPose): WorldPose;
  /** Returns live wrist camera optical basis in world coordinates for eye-in-hand visual servoing */
  getWristOpticalBasis?(): {
    origin: THREE.Vector3;
    forward: THREE.Vector3;
    right: THREE.Vector3;
    up: THREE.Vector3;
  };
  /** Realistic SCS0009 sensor-only contact/hold telemetry (ZERO oracle berry IDs) */
  getTactileGripTelemetry?(): TactileGripTelemetry;
  /** Emits world-space solid collision capsules for SO-101 links, wrist cam, palm, and all 8 finger phalanges */
  getSolidColliders?(): SolidCollisionPrimitive[];
  /** Supplies live world-space rigid obstacles (bin walls/rim/floor, chassis, mast, ground, trellis posts, Focus tray/pedestal/pot) that block arm/hand motion */
  setRigidObstacles?(prims: SolidCollisionPrimitive[]): void;
  /** Reports live rigid-contact stall telemetry (servo stall detection, <=1 mm penetration stop) */
  getRigidCollisionState?(): RigidCollisionState;
  /**
   * Same telemetry as `getRigidCollisionState()` but returns the robot's LIVE internal object (zero allocation,
   * for per-frame / settle-poll readers). Read it immediately; it changes on the next update and must not be kept.
   */
  peekRigidCollisionState?(): Readonly<RigidCollisionState>;
  /**
   * Evaluates the CURRENT joint/finger pose with the CURRENT mount transform against the CURRENT rigid obstacle set
   * (call setBaseMountTransform + setRigidObstacles first). Returns a reused object (zero allocation).
   */
  probeRigidPenetration?(): RigidPenetrationProbe;
  /**
   * Receives real per-finger viscoelastic berry reaction forces (N), surface contact penetration depth (m), optional
   * rupture stain, and optionally the per-berry pad contacts (grip squeeze / hold are evaluated per berry from them)
   */
  setExternalFingerContacts?(
    forcesN: [number, number, number, number],
    stainRupture?: boolean,
    fingerStains?: [boolean, boolean, boolean, boolean],
    contactDepthM?: [number, number, number, number],
    contacts?: ReadonlyArray<DebugContactPoint>,
  ): void;
  /** Optional direct pose setter for smooth Read-Only Trace Replay */
  setReplayPose?(
    joints: [number, number, number, number, number],
    fingers: Array<{ flex: number; abduct: number }>,
    wristLedOn: boolean,
  ): void;
  getGraspCenterWorldPos(out?: THREE.Vector3): THREE.Vector3;
  /**
   * World position of the IK tool point (the hand's anatomical grasp pocket). Unlike `getGraspCenterWorldPos`
   * it does not blend toward the closed index/thumb tips, so it is what converges onto an IK target.
   */
  getIKToolWorldPos?(out: THREE.Vector3): THREE.Vector3;
  getFingertipPositions(): Record<FingerName, THREE.Vector3>;
  /** Returns approximate squeeze force (N) and pull vector for delicate berry grasping */
  getGripInteraction(): {
    graspCenter: THREE.Vector3;
    closure: number;
    squeezeForceN: number;
    compliance: number;
    handVelocity: THREE.Vector3;
  };
  reset(): void;
  update(dt: number, elapsedSec: number): void;
  dispose(): void;
}

export interface IPlantSystemModule {
  readonly group: THREE.Group;
  regenerate(config?: Partial<PlantPhysicsConfig>): void;
  setConfig(config: Partial<PlantPhysicsConfig>): void;
  getConfig(): PlantPhysicsConfig;
  setWetness(wetness: number): void;
  /** Modulates subtle subsurface warmth by daylight brightness (0..1; ~0 in Dusk so berries never glow) */
  setAmbientLightScale?(scale: number): void;
  /** Supplies live sun direction, sun intensity, and normalized daylight scale (0..1) for backlit leaf/berry SSS shaders */
  setSunLighting?(sunDir: THREE.Vector3, sunIntensity: number, ambientScale: number): void;
  getBerries(): BerryInfo[];
  getRipeBerries(): BerryInfo[];
  getBerryById(id: string): BerryInfo | undefined;
  /**
   * Makes the cluster berry `id` (`bush_<b>_c<k>`, drawn by the instanced cluster meshes) a full interactive berry (a
   * click / tool targets it). True when `id` is a full berry afterwards.
   */
  promoteClusterBerry?(id: string): boolean;
  /** Cluster berries not promoted yet (click selection): id, ripeness, drawn body centre */
  getUnpromotedClusterBerries?(): Array<{ id: string; ripeness: number; worldPos: Vec3Tuple }>;
  getHarvestStats(): HarvestStats;
  getMaxCaneDeflectionM(): number;
  /** Optional live botanical counts for UI density readout */
  getPlantStats?(): { caneCount: number; interactiveBerryCount: number; visualBerryCount: number };
  /** Optional direct toggle for single-plant Physics Focus Lab mode */
  setFocusMode?(enabled: boolean): void;
  /** Supplies live world-space solid primitives (hand fingers/palm, arm, HarvestBin, base, trellis wires) for true contact & leaf parting */
  setSolidObstacles?(obs: SolidCollisionPrimitive[]): void;
  /**
   * Static rigid environment prims (steel wires / posts / crossbars) that hanging berries must stay out of. Cheap to
   * call every step with the same array (candidate lists are cached per berry until the row is rebuilt).
   */
  setStaticBerryKeepOut?(prims: readonly SolidCollisionPrimitive[]): void;
  /** Returns real viscoelastic reaction forces, per-finger contact penetration depths, rupture stains & debug contact vectors */
  getFingerContactFeedback?(): FingerContactFeedback;
  /** Diagnostic leaf-vs-solid penetration check for automated zero-clipping QA */
  getLeafPenetrationStats?(): {
    checkedLeaves: number;
    penetratingBin: number;
    penetratingHand: number;
    maxPenetrationM: number;
  };
  /** Plant-wide non-penetration audit covering leaves, canes/spurs, calyxes, and non-grasped berries */
  getPlantPenetrationStats?(): PlantPenetrationStats;
  /** True while any detached berry is in free fall (trace recorder dense sampling) */
  hasFallingBerry?(): boolean;
  /** Couple Amazing Hand grasp with closest berry inside fingertip envelope */
  updateHandInteraction(
    interaction: {
      graspCenter: THREE.Vector3;
      closure: number;
      squeezeForceN: number;
      compliance: number;
      handVelocity: THREE.Vector3;
      fingertipPositions: Record<FingerName, THREE.Vector3>;
    },
    dt: number,
  ): { heldBerryId: string | null; contactForceN: number };
  /**
   * Check falling/detached berries against HarvestBin containment. `dt` = this step's sim time (s), which drives the
   * in-bin settle and the at-rest "dropped" confirmation timers (default 1/60 for older callers).
   */
  syncBinContainment(isInsideBin: (pos: THREE.Vector3) => boolean, dt?: number): void;
  /**
   * Post-step in-bin containment & berry-pair separation (runs after Rapier step, before `syncBinContainment`):
   * keeps loose berries inside the HarvestBin cavity from penetrating the bin floor/walls or overlapping each other
   * beyond physical allowance without affecting loose berries outside the bin.
   */
  constrainBinnedBerries?(
    binPose: WorldPose,
    bounds: BinInteriorBounds,
    isInsideBin: (pos: THREE.Vector3) => boolean,
    dt: number,
    robotSolids?: readonly SolidCollisionPrimitive[],
  ): void;
  /** Gently advects resting binned berries with HarvestBin carrier frame motion so walking never spills fruit */
  applyBinCarrierTransform?(prevBinPose: WorldPose, currBinPose: WorldPose, dt: number): void;
  /** Direct API for applying pull/squeeze force to a specific berry */
  applyGripForce(berryId: string, forceVec: THREE.Vector3, squeezeForceN: number): boolean;
  /** Compact replay snapshot export/apply for smooth cane flexing & berry state animation during Trace Replay */
  exportReplaySnapshot?(): PlantReplaySnapshot;
  applyReplaySnapshot?(snapshot: PlantReplaySnapshot): void;
  update(dt: number, elapsedSec: number, windField?: IWindField): void;
  dispose(): void;
}

export interface IOpticalCameraRig {
  setCameraPose(id: OpticalCameraId, pose: WorldPose): void;
  setParams(id: OpticalCameraId, params: Partial<OpticalParams>): void;
  getParams(id: OpticalCameraId): OpticalParams;
  getAllParams(): Record<OpticalCameraId, OpticalParams>;
  markAllDirty?(): void;
  markDirty?(id: OpticalCameraId): void;
  renderCamera(id: OpticalCameraId, renderer: THREE.WebGLRenderer, scene: THREE.Scene, elapsedSec: number): void;
  renderAll(renderer: THREE.WebGLRenderer, scene: THREE.Scene, elapsedSec: number): void;
  captureCameraBase64(id: OpticalCameraId, format?: 'image/jpeg' | 'image/png', quality?: number): CameraCaptureResult;
  /**
   * Linearized depth PNG of a camera. `minVfovDeg`: render the depth at least this wide (vertical field of view,
   * degrees) when the camera is zoomed in narrower (a co-mounted sensor whose cone does not follow the zoom); the
   * field of view actually used is returned as `vfovDeg`.
   */
  captureCameraDepthBase64?(
    id: OpticalCameraId,
    minVfovDeg?: number,
  ): { id: OpticalCameraId; depthDataUrl: string; width: number; height: number; near: number; far: number; vfovDeg: number };
  /** Simulated center-spot ToF laser rangefinder reading (meters, 0.03..1.50m, or null if sky/out-of-range) */
  getCenterRangefinderM?(id: OpticalCameraId): number | null;
  blitToCanvas(id: OpticalCameraId, targetCanvas: HTMLCanvasElement): void;
  dispose(): void;
}

// ============================================================================
// Master SimController Interface (used by UI, LLMHarness, Bridge, Verifier)
// ============================================================================

export interface SimController {
  // State queries
  getState(): SimSnapshot;
  subscribe(listener: (snapshot: SimSnapshot) => void): () => void;
  getSolidColliders?(): SolidCollisionPrimitive[];
  getRigidObstacles?(): SolidCollisionPrimitive[];
  getRigidCollisionState?(): RigidCollisionState;
  /** Mobile-base rigid-contact state: whether base/platform motion is currently stopped by a rigid contact */
  getBaseCollisionState(): BaseCollisionState;
  getLeafPenetrationStats?(): {
    checkedLeaves: number;
    penetratingBin: number;
    penetratingHand: number;
    maxPenetrationM: number;
  } | null;
  getPlantPenetrationStats?(): PlantPenetrationStats | null;

  // Arm & Hand control
  setArmJoints(targets: SO101JointTargets): void;
  moveArmIK(target: IKTarget): { reachable: boolean; errorM: number };
  moveArmDelta(opts: {
    dx?: number;
    dy?: number;
    dz?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>>;
  moveArmCameraDelta(opts: {
    forward_m?: number;
    right_m?: number;
    up_m?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>>;
  setHandFingers(targets: HandFingerTargets): void;
  setHandPreset(preset: GraspPreset, closure?: number, compliance?: number): void;
  setWristLed(on: boolean): void;

  // Blind Zero-Cheat Sensor Proprioception (NO oracle berry positions!)
  getProprioception(): RobotProprioception;

  // Recording & Read-Only Trace Replay
  startRecording(): { startedAtMs: number };
  drainKeyframes(): TraceKeyframe[];
  stopRecording(): { keyframes: TraceKeyframe[]; finalHarvestStats: HarvestStats };
  enterReplayMode(trace: RecordedTrace): void;
  exitReplayMode(): void;
  setReplayPlaying(playing: boolean): void;
  seekReplay(playheadMs: number): void;
  setReplaySpeed(speed: number): void;
  setReplayCompressThinkGaps(compress: boolean): void;
  getReplayState(): ReplayState;
  getLoadedTrace(): RecordedTrace | null;
  /** Read-Only Replay: advance Play by exactly realDtSec of viewer time (1.00x sim-time motion) and render once */
  stepReplay?(realDtSec: number, beforeRender?: () => void): { playheadMs: number; playheadSimSec: number | null };

  // Mobile platform control
  setPlatformMode(mode: PlatformMode): void;
  setBaseVelocity(cmd: Partial<VelocityCommand>, durationMs?: number): void;
  setBasePose(opts: { bodyHeight?: number; bodyPitch?: number; bodyRoll?: number }): void;
  getAllPlatformSpecs(): Record<PlatformMode, PlatformSpecs>;

  // Weather, Post-FX & Plants
  setWeatherPreset(preset: WeatherPreset): void;
  setWeather(config: Partial<WeatherConfig>): void;
  setPostFX(config: Partial<PostFXConfig>): void;
  getPostFX(): PostFXConfig;
  setPlantConfig(config: Partial<PlantPhysicsConfig>): void;
  setPlantationPreset(preset: PlantationPreset): void;
  regeneratePlants(seed?: number): void;

  // Interactive click-to-pick berry selection
  selectBerryAtNDC(ndcX: number, ndcY: number): BerryInfo | null;
  getSelectedBerryId(): string | null;
  setSelectedBerryId(berryId: string | null): void;
  pickBerryById(berryId: string): Promise<void>;
  /** Makes a targeted cluster berry (`bush_<b>_c<k>`) a full interactive berry; true when it is one afterwards */
  promoteClusterBerry?(berryId: string): boolean;
  projectWorldToScreen(worldPos: Vec3Tuple): { x: number; y: number; visible: boolean };

  // Optical Cameras
  setCameraParams(id: OpticalCameraId, params: Partial<OpticalParams>): void;
  captureCamera(
    id: OpticalCameraId,
    format?: 'image/jpeg' | 'image/png',
    includeDepth?: boolean,
    depthMinVfovDeg?: number,
  ): CameraCaptureResult;
  captureCameraDepth?(id: OpticalCameraId): { id: OpticalCameraId; depthDataUrl: string; width: number; height: number; near: number; far: number } | null;
  captureAllCameras(ids?: OpticalCameraId[], includeDepth?: boolean): Record<string, CameraCaptureResult>;
  blitCameraToCanvas(id: OpticalCameraId, canvas: HTMLCanvasElement): void;

  // Viewport camera, Physics Focus Lab & simulation lifecycle
  setSceneMode(mode: SceneMode): void;
  setPhysicsDebug(enabled: boolean): void;
  runFocusScenario(id: FocusScenarioId): Promise<void>;
  stopFocusScenario?(): void;
  getFingerContactFeedback?(): FingerContactFeedback | null;
  setViewportCamera(presetOrPose: ViewportCameraPreset | ViewportCameraPose): void;
  setPaused(paused: boolean): void;
  resetSim(): void;

  // LLM Harness & Autonomous Demo hooks (registered by UI/Harness)
  getHarnessStatus(): HarnessStatus;
  getHarnessTrace(): HarnessTraceEntry[];
  setHarnessCallbacks?(callbacks: {
    runDemo: (targetPickCount?: number) => Promise<void>;
    pickBerryById?: (berryId: string) => Promise<void>;
    stop: () => void;
    getStatus: () => HarnessStatus;
    getTrace: () => HarnessTraceEntry[];
  }): void;
  runAutonomousDemo(targetPickCount?: number): Promise<void>;
  stopHarness(): void;

  // Generic command dispatcher (used by HTTP bridge & ToolExecutor)
  executeCommand(cmd: SimCommand): Promise<Record<string, unknown>>;
}

declare global {
  interface Window {
    __SIM__?: SimController;
  }
}
