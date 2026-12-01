import type {
  PlantReplaySnapshot,
  TraceBerrySnapshot,
  TraceKeyframe,
} from '../types/trace';
import type {
  AmazingHandState,
  HarvestStats,
  MobileBaseState,
  QuatTuple,
  SO101JointState,
  Vec3Tuple,
} from '../types/sim';
import { FINGER_NAMES, SO101_JOINT_NAMES } from '../types/sim';

function r4(v: number): number {
  return Math.round(v * 10000) / 10000;
}

/** 1e-5 rad joint precision: r4 rounding alone adds ~0.02 mm of replay penetration at the 0.5 m lever. */
function r5(v: number): number {
  return Math.round(v * 100000) / 100000;
}

function r3(v: number): number {
  return Math.round(v * 1000) / 1000;
}

function roundVec3(v: Vec3Tuple, precision: 3 | 4 = 4): Vec3Tuple {
  const fn = precision === 3 ? r3 : r4;
  return [fn(v[0]), fn(v[1]), fn(v[2])];
}

/** 1e-6 (m / rad) keeps the replayed mount within ~1 um of the live one at the 0.9 m lever */
function roundMotion(m: Float64Array): number[] {
  const out = new Array<number>(m.length);
  for (let i = 0; i < m.length; i++) out[i] = Math.round(m[i] * 1e6) / 1e6;
  return out;
}

function roundQuat(q: QuatTuple): QuatTuple {
  return [r4(q[0]), r4(q[1]), r4(q[2]), r4(q[3])];
}

/**
 * Structural view of the live rigid-collision state the recorder needs
 * (`RobotAssembly.getRigidCollisionState()`). `contact` is the per-frame
 * "a rigid obstacle limited arm/finger motion" flag; robot builds without it
 * fall back to `stalled`. `maxPenetrationM > 0` (touching, still inside the
 * 0.8 mm tolerance) also counts as contact.
 */
export interface KeyframeRigidContactSource {
  stalled: boolean;
  contact?: boolean;
  maxPenetrationM?: number;
}

export interface KeyframeSampleSource {
  simTimeSec: number;
  base: MobileBaseState;
  arm: SO101JointState;
  hand: AmazingHandState;
  harvestStats: HarvestStats;
  plantSnapshot: PlantReplaySnapshot;
  /** Live arm/hand rigid-contact state; enables contact-edge + contact-dense sampling (INT-5). */
  rigidCollision?: KeyframeRigidContactSource | null;
  /**
   * True on a frame whose base step was cut at a rigid contact or moved while touching one
   * (`BaseMotionGuard.isContactStep`) — NOT the latched blocked hold that follows a contact stop.
   */
  baseContact?: boolean;
  /** Exact live platform motion snapshot (`captureMotionState`), stored as `TraceKeyframe.base.motion` */
  platformMotion?: Float64Array | null;
  /** True while any detached berry is in free fall (dense in-flight sampling, `TraceKeyframe.berryInFlight`) */
  berryInFlight?: boolean;
}

/**
 * Keyframe as emitted by the recorder (`TraceKeyframe.rigidContact` marks keyframes sampled on a rigid-contact
 * frame or a contact start/end edge: they are spaced one sim frame apart on purpose, so trace compaction must
 * not drop them for "too little motion" or replay cuts the corner again).
 */
export type RecordedKeyframe = TraceKeyframe;

/** Touching a rigid obstacle at >= 0.1 mm depth counts as contact even when no joint was blocked. */
const CONTACT_TOUCH_PEN_M = 1e-4;
/**
 * Max sim-time gap between keyframes on frames with rigid contact: every 60 Hz frame. The live
 * sweep validates the joint-space path between consecutive frames, so lerping per-frame keyframes
 * replays (nearly) that validated path: rim slide-off 1.00 mm worst vs 1.20 mm for a 2-frame chord
 * and 3.4 mm for the old ~0.1 s spacing.
 */
const CONTACT_MAX_GAP_SEC = 1 / 60;
/** Max sim-time gap during the linger window right after contact (arm still hugging the obstacle): >= 30 Hz. */
const LINGER_MAX_GAP_SEC = 1 / 30;
/** Dense sampling continues this long after the last contact frame (contact flickers while sliding). */
const CONTACT_LINGER_SEC = 0.3;
/** Pose change below which a contact-dense sample is skipped (arm pinned / resting on an obstacle). */
const DENSE_MOTION_EPS = 2e-4;

/**
 * Max sim-time gap between keyframes while a detached berry is still moving (falling / landing): every 60 Hz frame.
 * Replay lerps berry positions between keyframes; over a 1/60 s chord a ballistic fall deviates <= g dt^2 / 8 =
 * 0.34 mm from the true parabola and the landing impact is bracketed within one frame (at the old ~0.1 s spacing the
 * replayed berry fell at constant speed, decelerated in mid-air and landed ~0.1 s late, ~30 mm off, E2E-V2).
 */
const FLIGHT_MAX_GAP_SEC = 1 / 60;

const SAMPLE_SKIP = 0;
const SAMPLE_INTERVAL = 1;
const SAMPLE_CONTACT_EDGE = 2;
const SAMPLE_CONTACT_DENSE = 3;
const SAMPLE_FLIGHT = 4;

function isRigidContact(
  rigid: KeyframeRigidContactSource | null | undefined,
  baseContact: boolean | undefined,
): boolean {
  if (baseContact) return true;
  if (!rigid) return false;
  if (rigid.contact ?? rigid.stalled) return true;
  return (rigid.maxPenetrationM ?? 0) > CONTACT_TOUCH_PEN_M;
}

/**
 * Compact continuous 3D keyframe recorder (~8 Hz wall / active motion) for
 * faithful Read-Only Trace Replay of robot locomotion, 5-DOF arm motion,
 * 8-DOF Amazing Hand fingers, cane flexing, and berry detachment/bin landing.
 *
 * Replay lerps joints between keyframes, which cuts corners through rigid
 * obstacles the live arm slid around (INT-5). So a keyframe is forced on every
 * rigid-contact start/end edge, every in-contact frame is sampled (<= 1/60 s
 * sim apart) and the CONTACT_LINGER_SEC after it at >= 30 Hz, whenever the
 * pose actually moved; free motion keeps the ~8 Hz cadence.
 */
export class TraceRecorder {
  private active = false;
  private startWallMs = 0;
  private lastSampleWallMs = -1;
  private lastSampleSimSec = -1;
  private buffer: TraceKeyframe[] = [];
  private totalRecorded = 0;

  // Rigid-contact sampling state (see class doc)
  private lastInContact = false;
  private lastContactSimSec = -Infinity;
  private lastSeenSimSec = -1;
  private gateSimSec = NaN;
  private gateReason = SAMPLE_SKIP;
  private contactKeyframe = false;
  /** In-flight state at the last gate (release / landing edges are sampled exactly) */
  private lastInFlight = false;
  private flightKeyframe = false;
  /** Raw pose at the last capture: 5 arm joints, 4x(flex, abduct), base x/y/z/yaw/height/pitch/roll. */
  private readonly lastPose = new Float64Array(5 + 8 + 7);
  private readonly curPose = new Float64Array(5 + 8 + 7);

  private readonly minWallIntervalMs = 120; // ~8.3 Hz
  private readonly minSimIntervalSec = 0.095;
  private readonly maxBufferSize = 6000;

  public isRecording(): boolean {
    return this.active;
  }

  public getStartWallMs(): number {
    return this.startWallMs;
  }

  public getTotalRecorded(): number {
    return this.totalRecorded;
  }

  public start(initialSource?: KeyframeSampleSource): { startedAtMs: number } {
    this.active = true;
    this.startWallMs = Date.now();
    this.lastSampleWallMs = -1;
    this.lastSampleSimSec = -1;
    this.buffer = [];
    this.totalRecorded = 0;
    this.lastInContact = false;
    this.lastContactSimSec = -Infinity;
    this.lastSeenSimSec = -1;
    this.gateSimSec = NaN;
    this.gateReason = SAMPLE_SKIP;
    this.lastInFlight = false;
    this.flightKeyframe = false;

    if (initialSource) {
      this.capture(initialSource, true);
    }

    return { startedAtMs: this.startWallMs };
  }

  /**
   * Zero-allocation per-frame gate. Call once per sim step (before building a
   * KeyframeSampleSource); returns false when maybeSample() would certainly skip
   * this frame, so the caller can avoid building the source. maybeSample() reuses
   * the decision made here for the same simTimeSec.
   */
  public frameNeedsSample(
    simTimeSec: number,
    rigid?: KeyframeRigidContactSource | null,
    baseContact?: boolean,
    berryInFlight?: boolean,
  ): boolean {
    if (!this.active) return false;
    return this.gate(simTimeSec, isRigidContact(rigid, baseContact), berryInFlight === true) !== SAMPLE_SKIP;
  }

  public maybeSample(source: KeyframeSampleSource, force = false): void {
    if (!this.active) return;
    const reason =
      this.gateSimSec === source.simTimeSec
        ? this.gateReason
        : this.gate(
            source.simTimeSec,
            isRigidContact(source.rigidCollision, source.baseContact),
            source.berryInFlight === true,
          );
    this.gateSimSec = NaN;
    let moved: boolean | null = null;
    if (!force) {
      if (reason === SAMPLE_SKIP) return;
      if (reason === SAMPLE_CONTACT_DENSE) {
        moved = this.poseMovedSinceCapture(source);
        if (!moved) return;
      }
    }
    // Contact keyframes (kept by compaction, replayed frame-by-frame): contact edges and in-contact frames where
    // the robot actually MOVED. A ~10 Hz interval sample of an arm pinned / a hand resting on an obstacle is not
    // one: it is a plain keyframe, so compaction can thin a motionless contact hold like any idle span and replay
    // keeps interpolating the rest of the scene (falling berries, canes) through it.
    const inContactFrame = this.lastContactSimSec === source.simTimeSec;
    this.contactKeyframe =
      reason === SAMPLE_CONTACT_EDGE ||
      (inContactFrame && (moved ?? this.poseMovedSinceCapture(source)));
    // Flight keyframes (release + landing edges and every 60 Hz frame in between) are kept by compaction
    this.flightKeyframe = source.berryInFlight === true || reason === SAMPLE_FLIGHT;
    this.capture(source, force);
  }

  private gate(simTimeSec: number, inContact: boolean, inFlight = false): number {
    if (this.gateSimSec === simTimeSec) return this.gateReason;
    const frameDt = this.lastSeenSimSec >= 0 ? Math.max(0, simTimeSec - this.lastSeenSimSec) : 0;
    this.lastSeenSimSec = simTimeSec;
    const edge = inContact !== this.lastInContact;
    this.lastInContact = inContact;
    if (inContact) this.lastContactSimSec = simTimeSec;
    const flightEdge = inFlight !== this.lastInFlight;
    this.lastInFlight = inFlight;

    let reason = SAMPLE_SKIP;
    if (this.lastSampleWallMs < 0) {
      reason = SAMPLE_INTERVAL;
    } else if (edge) {
      // Bracket the exact frame the arm reached / left the obstacle
      reason = SAMPLE_CONTACT_EDGE;
    } else if (flightEdge) {
      // Release (fall starts) / landing (fall ends) frame
      reason = SAMPLE_FLIGHT;
    } else if (inFlight && simTimeSec - this.lastSampleSimSec + 0.75 * frameDt > FLIGHT_MAX_GAP_SEC) {
      reason = SAMPLE_FLIGHT;
    } else {
      const dWall = Math.max(0, Date.now() - this.startWallMs) - this.lastSampleWallMs;
      const dSim = simTimeSec - this.lastSampleSimSec;
      if (dWall >= this.minWallIntervalMs || dSim >= this.minSimIntervalSec) {
        reason = SAMPLE_INTERVAL;
      } else if (simTimeSec - this.lastContactSimSec <= CONTACT_LINGER_SEC) {
        // Sample when waiting one more frame would overshoot the contact gap by > 1/4 frame
        const maxGap = inContact ? CONTACT_MAX_GAP_SEC : LINGER_MAX_GAP_SEC;
        if (dSim + 0.75 * frameDt > maxGap) reason = SAMPLE_CONTACT_DENSE;
      }
    }
    this.gateSimSec = simTimeSec;
    this.gateReason = reason;
    return reason;
  }

  private static readPose(source: KeyframeSampleSource, out: Float64Array): void {
    for (let i = 0; i < 5; i++) {
      out[i] = source.arm.joints[SO101_JOINT_NAMES[i]].actual;
    }
    for (let i = 0; i < 4; i++) {
      const f = source.hand.fingers[FINGER_NAMES[i]];
      out[5 + i * 2] = f.flex;
      out[6 + i * 2] = f.abduct;
    }
    const b = source.base;
    out[13] = b.position[0];
    out[14] = b.position[1];
    out[15] = b.position[2];
    out[16] = b.yaw;
    out[17] = b.bodyHeight;
    out[18] = b.bodyPitch;
    out[19] = b.bodyRoll;
  }

  private poseMovedSinceCapture(source: KeyframeSampleSource): boolean {
    const cur = this.curPose;
    TraceRecorder.readPose(source, cur);
    const last = this.lastPose;
    for (let i = 0; i < cur.length; i++) {
      if (Math.abs(cur[i] - last[i]) > DENSE_MOTION_EPS) return true;
    }
    return false;
  }

  public capture(source: KeyframeSampleSource, _force = false): void {
    if (!this.active) return;
    const wallTimeMs = Math.max(0, Date.now() - this.startWallMs);
    this.lastSampleWallMs = wallTimeMs;
    this.lastSampleSimSec = source.simTimeSec;
    TraceRecorder.readPose(source, this.lastPose);

    const armJoints: [number, number, number, number, number] = [
      r5(source.arm.joints[SO101_JOINT_NAMES[0]].actual),
      r5(source.arm.joints[SO101_JOINT_NAMES[1]].actual),
      r5(source.arm.joints[SO101_JOINT_NAMES[2]].actual),
      r5(source.arm.joints[SO101_JOINT_NAMES[3]].actual),
      r5(source.arm.joints[SO101_JOINT_NAMES[4]].actual),
    ];

    const handFingers = FINGER_NAMES.map((fn) => ({
      flex: r5(source.hand.fingers[fn].flex),
      abduct: r5(source.hand.fingers[fn].abduct),
    }));

    const berries: TraceBerrySnapshot[] = source.plantSnapshot.berries.map((b) => {
      const snap: TraceBerrySnapshot = {
        id: b.id,
        state: b.state,
        pos: roundVec3(b.pos, 4),
        quat: roundQuat(b.quat),
        bruise: r3(b.bruise),
      };
      if (b.elasticStrain !== undefined && b.elasticStrain > 0.001) {
        snap.elasticStrain = r3(b.elasticStrain);
      }
      if (b.plasticStrain !== undefined && b.plasticStrain > 0.001) {
        snap.plasticStrain = r3(b.plasticStrain);
      }
      if (b.squished) {
        snap.squished = true;
      }
      if (b.squeezeAxis) {
        snap.squeezeAxis = roundVec3(b.squeezeAxis, 3);
      }
      if (b.stemSwing) {
        snap.stemSwing = [r4(b.stemSwing[0]), r4(b.stemSwing[1])];
      }
      if (b.stemSlip !== undefined && b.stemSlip > 2e-5) {
        snap.stemSlip = Math.round(b.stemSlip * 100000) / 100000;
      }
      if (b.stemAnchorOffset) {
        snap.stemAnchorOffset = roundVec3(b.stemAnchorOffset, 4);
      }
      return snap;
    });

    // Compact cane displacements: omit nearly stationary canes (<2mm) to keep traces lean
    let caneDisplacements: Record<string, Vec3Tuple[]> | undefined;
    if (source.plantSnapshot.caneDisplacements) {
      const filtered: Record<string, Vec3Tuple[]> = {};
      let count = 0;
      for (const [caneId, nodes] of Object.entries(source.plantSnapshot.caneDisplacements)) {
        let maxSq = 0;
        for (let i = 0; i < nodes.length; i++) {
          const n = nodes[i];
          const sq = n[0] * n[0] + n[1] * n[1] + n[2] * n[2];
          if (sq > maxSq) maxSq = sq;
        }
        if (maxSq > 4e-6) {
          filtered[caneId] = nodes.map((n) => roundVec3(n, 3));
          count++;
        }
      }
      if (count > 0) {
        caneDisplacements = filtered;
      }
    }

    const kf: RecordedKeyframe = {
      wallTimeMs,
      simTimeSec: r4(source.simTimeSec),
      base: {
        pos: roundVec3(source.base.position, 4),
        yaw: r4(source.base.yaw),
        bodyHeight: r4(source.base.bodyHeight),
        bodyPitch: r4(source.base.bodyPitch),
        bodyRoll: r4(source.base.bodyRoll),
        mode: source.base.mode,
        gaitPhase: r4(source.base.gaitPhase),
        ...(source.platformMotion ? { motion: roundMotion(source.platformMotion) } : {}),
      },
      armJoints,
      handFingers,
      wristLedOn: source.arm.wristLedOn,
      berries,
      ...(caneDisplacements ? { caneDisplacements } : {}),
      harvestStats: { ...source.harvestStats },
    };
    if (this.contactKeyframe) {
      // Contact / contact-edge keyframe: trace compaction must keep it (see RecordedKeyframe)
      kf.rigidContact = true;
      this.contactKeyframe = false;
    }
    if (this.flightKeyframe) {
      kf.berryInFlight = true;
      this.flightKeyframe = false;
    }

    if (this.buffer.length >= this.maxBufferSize) {
      this.buffer.shift();
    }
    this.buffer.push(kf);
    this.totalRecorded++;
  }

  public drain(): TraceKeyframe[] {
    if (this.buffer.length === 0) return [];
    const out = this.buffer;
    this.buffer = [];
    return out;
  }

  public stop(finalSource?: KeyframeSampleSource): TraceKeyframe[] {
    if (this.active && finalSource) {
      this.capture(finalSource, true);
    }
    this.active = false;
    return this.drain();
  }
}
