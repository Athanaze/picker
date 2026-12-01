import type {
  BerryState,
  HarvestStats,
  OpticalCameraId,
  PlantPhysicsConfig,
  PlatformMode,
  QuatTuple,
  Vec3Tuple,
  WeatherConfig,
  WeatherPreset,
} from './sim';

export type {
  BerryState,
  HarvestStats,
  OpticalCameraId,
  PlatformMode,
  QuatTuple,
  Vec3Tuple,
  WeatherConfig,
  WeatherPreset,
};

// ============================================================================
// Blind Zero-Cheat Hardware Sensor & Tactile Telemetry Types
// (STRICTLY NO ground-truth berry coordinates, berry IDs, or oracle positions!)
// ============================================================================

export interface WristOpticalBasis {
  origin: Vec3Tuple;
  forward: Vec3Tuple;
  right: Vec3Tuple;
  up: Vec3Tuple;
}

export interface TactileGripTelemetry {
  /** [index, middle, ring, thumb] contact flags derived purely from SCS0009 servo current/force */
  fingerContacts: [boolean, boolean, boolean, boolean];
  /** Highest normalized servo load across all 8 SCS0009 micro-servos (0..1) */
  maxFingerLoad: number;
  /** True when opposing finger contacts/loads indicate an object is held between fingertips */
  isHoldingObject: boolean;
}

export interface RobotProprioception {
  simTimeSec: number;
  timestampMs: number;
  arm: {
    /** Joint angles in radians */
    jointsRad: {
      shoulder_pan: number;
      shoulder_lift: number;
      elbow_flex: number;
      wrist_flex: number;
      wrist_roll: number;
    };
    /** Normalized Feetech STS3215 servo loads (0..1) */
    jointLoads: {
      shoulder_pan: number;
      shoulder_lift: number;
      elbow_flex: number;
      wrist_flex: number;
      wrist_roll: number;
    };
    /** End-effector fingertip grasp center in ROBOT BASE LOCAL frame (x=into bush, y=up, z=rear toward bin) */
    eePosRobotFrame: Vec3Tuple;
    /** Active commanded IK target in ROBOT BASE LOCAL frame (null if joint-mode / cleared) */
    targetPosRobotFrame: Vec3Tuple | null;
    /** Live Euclidean distance (meters) between actual EE grasp center and active target */
    trackingErrorM: number;
    /**
     * True when all 5 joints have converged to target with low residual velocity & tracking error < 10mm,
     * or when the arm is CONFIRMED stalled against a rigid obstacle (`collisionStalled`: it cannot get closer)
     */
    isSettled: boolean;
    /** Approximate EE pitch & roll (radians) in robot base frame */
    eePitchRad: number;
    eeRollRad: number;
    /** Wrist camera optical axes expressed in ROBOT BASE LOCAL frame */
    wristCamAxesRobotFrame: WristOpticalBasis;
    /** Exact offset from wrist camera lens center to fingertip grasp pocket in wrist camera optical axes */
    eeOffsetInWristCam: { forwardM: number; rightM: number; upM: number };
    ikReachable: boolean;
    ikErrorM: number;
    wristLedOn: boolean;
    /**
     * CONFIRMED rigid stall (realistic servo stall sensing): a link is in rigid contact AND the arm/fingers made
     * no meaningful progress toward the commanded target for >= 0.15 s sim. Cleared by the next arm/hand command.
     * A tool result's `blockedByCollision` mirrors this flag.
     */
    collisionStalled: boolean;
    /**
     * A rigid obstacle limited arm/finger motion this frame (touching, or sliding along it while still making
     * progress). True while `collisionStalled` is false means "keep waiting / the arm is working around it".
     */
    inRigidContact: boolean;
    /** Rigid obstacle role of the current contact/stall (e.g. 'bin', 'base', 'ground', 'post', 'wire', 'pot'), or null if clear */
    contactRole: string | null;
  };
  /** Simulated $4 VL53L1X center-spot ToF laser rangefinder reading along wrist camera optical axis (0.03..1.50m, ±2mm noise, or null if out-of-range) */
  wristRangefinderM: number | null;
  hand: {
    preset: string;
    compliance: number;
    fingers: {
      index: { flex: number; abduct: number; servoLoads: [number, number]; contact: boolean };
      middle: { flex: number; abduct: number; servoLoads: [number, number]; contact: boolean };
      ring: { flex: number; abduct: number; servoLoads: [number, number]; contact: boolean };
      thumb: { flex: number; abduct: number; servoLoads: [number, number]; contact: boolean };
    };
    fingerContacts: [boolean, boolean, boolean, boolean];
    maxFingerLoad: number;
    isHoldingObject: boolean;
    gripSqueezeForceN: number;
  };
  base: {
    mode: PlatformMode;
    /** Odometry [x, y, z] in meters (robot walks along -Z; +X is toward berry row) */
    odometryPos: Vec3Tuple;
    yawRad: number;
    bodyHeightM: number;
    bodyPitchRad: number;
    bodyRollRad: number;
    isMoving: boolean;
    /**
     * True while base motion (drive / strafe / yaw / posture / gait heave / mode switch) is stopped because it would
     * have carried the arm/hand or the platform's own chassis/mast/bin/wheels/legs deeper than 0.8 mm into a rigid
     * obstacle. The base holds still at the contact until the next base motion command clears it.
     */
    blockedByCollision: boolean;
    /** Obstacle role that stopped the base ('post', 'wire', 'ground', 'bin', 'base', ...), or null */
    contactRole: string | null;
  };
  harvestBin: {
    /** Bolted rigid drop mouth target in ROBOT BASE LOCAL frame (AgriPup-Q12 [0, 0.58, 0.145]; LeRover-4WD [0, 0.56, 0.145]; clears rim by >= 3.5 cm) */
    dropTargetRobotFrame: Vec3Tuple;
    /** Load-cell scale estimate under the rear harvest bin */
    binnedCount: number;
    estimatedBinWeightG: number;
  };
  cameras: Record<
    OpticalCameraId,
    {
      fStop: number;
      focusDistanceM: number;
      autofocus: boolean;
      fovDeg: number;
      focalLengthMm: number;
      exposureEv: number;
    }
  >;
}

// ============================================================================
// Compact Plant & Full-Scene Trace Recording / Replay Schema (v1)
// ============================================================================

export interface TraceBerrySnapshot {
  id: string;
  state: BerryState;
  pos: Vec3Tuple;
  quat: QuatTuple;
  bruise: number;
  elasticStrain?: number;
  plasticStrain?: number;
  squished?: boolean;
  squeezeAxis?: Vec3Tuple;
  /**
   * Attached berry pushed / pulled on its stem: pedicel swing angles [x, z] (rad) and receptacle slip (m). Replay
   * poses the hanging berry from them exactly (traces without them: solved from `pos`).
   */
  stemSwing?: [number, number];
  stemSlip?: number;
  /**
   * Attached berry: offset (m) of its stem anchor from its spur attach point (a push that bent the spur less than it
   * moved the stem); replay re-applies it so the recorded pose is reproduced exactly (absent: anchor on the spur)
   */
  stemAnchorOffset?: [number, number, number];
}

export interface PlantReplaySnapshot {
  berries: TraceBerrySnapshot[];
  /** Per-cane world-space node displacements relative to rest pose (compact 3-decimal tuples) */
  caneDisplacements?: Record<string, Vec3Tuple[]>;
}

export interface TraceKeyframe {
  /** Wall-clock milliseconds elapsed since session start (0 = session start) */
  wallTimeMs: number;
  /** Simulation time in seconds */
  simTimeSec: number;
  base: {
    pos: Vec3Tuple;
    yaw: number;
    bodyHeight: number;
    bodyPitch: number;
    bodyRoll: number;
    mode: PlatformMode;
    gaitPhase: number;
    /**
     * Exact live platform motion state (MobilePlatformModule.captureMotionState layout: pose, posture, gait /
     * planted-paw / trot-oscillation or rover drive + suspension state). Replay poses the platform from it, so the
     * replayed arm mount, legs, wheels and bin are exactly the live ones (the 7 fields above only drive a heuristic
     * re-derivation, kept for traces recorded before this field existed). Slot TRACE_MOTION_YAW_SLOT wraps at 2 pi,
     * TRACE_MOTION_PHASE_SLOT at 1, slot TRACE_MOTION_MODE_SLOT is the mode (0 quadruped, 1 rover).
     */
    motion?: number[];
  };
  /** [shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll] in radians */
  armJoints: [number, number, number, number, number];
  /** [index, middle, ring, thumb] */
  handFingers: Array<{ flex: number; abduct: number }>;
  wristLedOn: boolean;
  berries: TraceBerrySnapshot[];
  caneDisplacements?: Record<string, Vec3Tuple[]>;
  harvestStats: HarvestStats;
  /**
   * Set by TraceRecorder on rigid-contact keyframes (contact start/end edges and every in-contact frame the pose
   * moved). They are one sim frame apart on purpose: replay shows the nearest of two such keyframes instead of
   * lerping through the obstacle, and trace compaction keeps every one of them.
   */
  rigidContact?: true;
  /**
   * Set by TraceRecorder on keyframes sampled while a detached berry is in free fall (>= 30 Hz sim). Replay lerps
   * berry poses between keyframes, which only follows a ballistic fall at that density (at the normal ~8-10 Hz the
   * replayed berry moved at constant speed, then decelerated in mid-air, E2E-V2): compaction keeps every one.
   */
  berryInFlight?: true;
}

/** Slots of `TraceKeyframe.base.motion` that the replay interpolates specially (see platform/index.ts) */
export const TRACE_MOTION_MODE_SLOT = 0;
export const TRACE_MOTION_YAW_SLOT = 3;
export const TRACE_MOTION_PHASE_SLOT = 10;

export interface TraceToolEvent {
  seq: number;
  tool: string;
  args: Record<string, unknown>;
  resultSummary: Record<string, unknown>;
  proprioception?: RobotProprioception;
  thought?: string;
  intent?: string;
  /** Wall-clock ms since session start when tool call began */
  tStartMs: number;
  /** Wall-clock ms since session start when tool call completed */
  tEndMs: number;
  /** Tool execution duration in ms */
  durationMs: number;
  /** Wall-clock ms elapsed between previous event's tEndMs and this event's tStartMs (LLM thinking time) */
  thinkGapMs: number;
  simTimeStart: number;
  simTimeEnd: number;
  /** Public relative URLs (e.g. "/traces/<traceId>/frames/step_001_wrist.png") */
  images?: Partial<Record<OpticalCameraId, string>>;
  ok: boolean;
  error?: string;
}

export interface TraceMetadata {
  id: string;
  title: string;
  description: string;
  createdAt: string;
  pilotModel: string;
  taskPrompt: string;
  weatherPreset: WeatherPreset;
  weatherConfig?: WeatherConfig;
  platformMode: PlatformMode;
  plantSeed: number;
  /** Optional recorded plantation density config; omitted on legacy showcase_01..04 traces (replays with LEGACY_TRACE_PLANT_CONFIG) */
  plantConfig?: Partial<PlantPhysicsConfig>;
  totalWallDurationMs: number;
  totalSimDurationSec: number;
  totalThinkMs: number;
  totalActionMs: number;
  toolCallCount: number;
  finalHarvestStats: HarvestStats;
  status: 'completed' | 'aborted' | 'in_progress';
  summary?: string;
}

export interface RecordedTrace {
  version: 1;
  meta: TraceMetadata;
  events: TraceToolEvent[];
  keyframes: TraceKeyframe[];
}

export interface TraceIndexEntry {
  id: string;
  title: string;
  description: string;
  createdAt: string;
  pilotModel: string;
  weatherPreset: WeatherPreset;
  platformMode: PlatformMode;
  plantSeed: number;
  /** Optional recorded plantation density config; omitted on legacy showcase_01..04 traces (replays with LEGACY_TRACE_PLANT_CONFIG) */
  plantConfig?: Partial<PlantPhysicsConfig>;
  totalWallDurationMs: number;
  totalThinkMs: number;
  totalActionMs: number;
  toolCallCount: number;
  finalHarvestStats: HarvestStats;
  status: 'completed' | 'aborted' | 'in_progress';
  traceUrl: string;
  thumbnailUrl?: string;
}

export interface TraceIndexFile {
  version: 1;
  updatedAt: string;
  traces: TraceIndexEntry[];
}

export interface ReplayState {
  active: boolean;
  traceId: string | null;
  traceTitle: string | null;
  playing: boolean;
  speed: number;
  compressThinkGaps: boolean;
  playheadMs: number;
  totalDurationMs: number;
  activeEventSeq: number | null;
  currentThinkGap: boolean;
  /** Recorded simulation time (s) at the playhead (Play advances motion at 1.00x of this clock) */
  playheadSimSec?: number;
}

export const INITIAL_REPLAY_STATE: ReplayState = {
  active: false,
  traceId: null,
  traceTitle: null,
  playing: false,
  speed: 1,
  compressThinkGaps: false,
  playheadMs: 0,
  totalDurationMs: 0,
  activeEventSeq: null,
  currentThinkGap: false,
};
