import * as THREE from 'three';
import {
  INITIAL_REPLAY_STATE,
  TRACE_MOTION_MODE_SLOT,
  TRACE_MOTION_PHASE_SLOT,
  TRACE_MOTION_YAW_SLOT,
  type RecordedTrace,
  type ReplayState,
  type TraceBerrySnapshot,
  type TraceKeyframe,
} from '../types/trace';
import {
  LEGACY_TRACE_PLANT_CONFIG,
  type PlantPhysicsConfig,
  type Vec3Tuple,
} from '../types/sim';
import type { RecordedKeyframe } from './TraceRecorder';

/** Longest sim gap between two rigid-contact keyframes that is still replayed frame-by-frame. */
const CONTACT_SNAP_MAX_GAP_SEC = 0.25;

interface ThinkGapInterval {
  startMs: number;
  endMs: number;
  durationMs: number;
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function lerpAngle(a: number, b: number, t: number): number {
  let diff = ((b - a + Math.PI) % (Math.PI * 2)) - Math.PI;
  if (diff < -Math.PI) diff += Math.PI * 2;
  return a + diff * t;
}

function lerpPhase(a: number, b: number, t: number): number {
  let diff = b - a;
  if (diff < -0.5) diff += 1;
  if (diff > 0.5) diff -= 1;
  let res = a + diff * t;
  res = ((res % 1) + 1) % 1;
  return res;
}

/** Interpolated platform motion snapshot (`TraceKeyframe.base.motion`), or the nearer one across a mode switch */
function lerpMotion(a: number[] | undefined, b: number[] | undefined, t: number): number[] | undefined {
  if (!a || !b) return t < 0.5 ? a : b;
  if (a.length !== b.length || a[TRACE_MOTION_MODE_SLOT] !== b[TRACE_MOTION_MODE_SLOT]) return t < 0.5 ? a : b;
  const out = new Array<number>(a.length);
  for (let i = 0; i < a.length; i++) {
    if (i === TRACE_MOTION_MODE_SLOT) out[i] = a[i];
    else if (i === TRACE_MOTION_YAW_SLOT) out[i] = lerpAngle(a[i], b[i], t);
    else if (i === TRACE_MOTION_PHASE_SLOT) out[i] = lerpPhase(a[i], b[i], t);
    else out[i] = lerp(a[i], b[i], t);
  }
  return out;
}

const _qa = new THREE.Quaternion();
const _qb = new THREE.Quaternion();
const _qOut = new THREE.Quaternion();

/**
 * Read-Only Trace Replay engine supporting true 1.00x sim-time playback of all motion,
 * accelerated playback (1x..16x), Skip-Think-Gaps compression, arbitrary timeline
 * scrubbing, and smooth interpolation of mobile base, 5-DOF arm, 8-DOF hand,
 * berries (including detachment & bin landing), and flexing canes.
 */
/** Largest wall-time step one rendered frame may advance the replay playhead (s) */
const REPLAY_MAX_FRAME_ADVANCE_SEC = 0.5;
/**
 * Visible-motion thresholds per keyframe interval: a quantity "moves" when it changes faster than its rate threshold
 * (per sim second) or by more than its step threshold. Settle tails after a tool (>= ~0.03 rad/s) are motion;
 * the arm's idle servo creep during LLM think gaps (median ~0.0025 rad/s) and binned-berry micro-jitter are not.
 */
const MOVE_RATE_RAD_S = 0.01;
const MOVE_STEP_RAD = 0.02;
const MOVE_RATE_M_S = 0.001;
const MOVE_STEP_M = 0.003;
const MOVE_STEP_STRAIN = 0.01;

/**
 * True when the scene visibly MOVES between two keyframes: the robot (arm joints, fingers, LED, base pose /
 * posture / gait), a berry changing state, bruise or strain, a detached (not binned) berry moving, a harvest count,
 * or a keyframe the recorder flagged as rigid contact / berry in flight. Wind sway of attached berries and canes
 * alone is not motion here (it would make every think gap play its full sim length).
 */
function keyframeIntervalMoves(a: TraceKeyframe, b: TraceKeyframe): boolean {
  const ra = a as RecordedKeyframe & { berryInFlight?: boolean };
  const rb = b as RecordedKeyframe & { berryInFlight?: boolean };
  if (ra.rigidContact === true || rb.rigidContact === true) return true;
  if (ra.berryInFlight === true || rb.berryInFlight === true) return true;
  const dt = b.simTimeSec - a.simTimeSec;
  const dtOk = Number.isFinite(dt) && dt > 1e-6;
  const movedAngle = (d: number) => Math.abs(d) > MOVE_STEP_RAD || (dtOk && Math.abs(d) / dt > MOVE_RATE_RAD_S);
  const movedLen = (d: number) => Math.abs(d) > MOVE_STEP_M || (dtOk && Math.abs(d) / dt > MOVE_RATE_M_S);
  for (let j = 0; j < 5; j++) {
    if (movedAngle((b.armJoints?.[j] ?? 0) - (a.armJoints?.[j] ?? 0))) return true;
  }
  const fa = a.handFingers ?? [];
  const fb = b.handFingers ?? [];
  if (fa.length !== fb.length) return true;
  for (let f = 0; f < fa.length; f++) {
    if (movedAngle(fb[f].flex - fa[f].flex) || movedAngle(fb[f].abduct - fa[f].abduct)) return true;
  }
  if (Boolean(a.wristLedOn) !== Boolean(b.wristLedOn)) return true;
  const ba = a.base;
  const bb = b.base;
  if (ba && bb) {
    if (ba.mode !== bb.mode) return true;
    const dPos = Math.hypot(
      (bb.pos?.[0] ?? 0) - (ba.pos?.[0] ?? 0),
      (bb.pos?.[1] ?? 0) - (ba.pos?.[1] ?? 0),
      (bb.pos?.[2] ?? 0) - (ba.pos?.[2] ?? 0),
    );
    if (movedLen(dPos) || movedLen(bb.bodyHeight - ba.bodyHeight)) return true;
    let dYaw = bb.yaw - ba.yaw;
    dYaw -= Math.round(dYaw / (Math.PI * 2)) * Math.PI * 2;
    if (movedAngle(dYaw) || movedAngle(bb.bodyPitch - ba.bodyPitch) || movedAngle(bb.bodyRoll - ba.bodyRoll)) {
      return true;
    }
    let dPhase = bb.gaitPhase - ba.gaitPhase;
    dPhase -= Math.round(dPhase);
    if (movedAngle(dPhase)) return true;
  }
  const ha = a.harvestStats;
  const hb = b.harvestStats;
  if (
    ha &&
    hb &&
    (ha.binnedCount !== hb.binnedCount ||
      ha.pickedCount !== hb.pickedCount ||
      ha.droppedCount !== hb.droppedCount ||
      ha.bruisedCount !== hb.bruisedCount)
  ) {
    return true;
  }
  const bera = a.berries ?? [];
  const berb = b.berries ?? [];
  if (bera.length !== berb.length) return true;
  for (let i = 0; i < berb.length; i++) {
    const x = bera[i];
    const y = berb[i];
    if (!x || x.id !== y.id || x.state !== y.state || Boolean(x.squished) !== Boolean(y.squished)) return true;
    if (
      Math.abs((y.bruise ?? 0) - (x.bruise ?? 0)) > MOVE_STEP_STRAIN ||
      Math.abs((y.elasticStrain ?? 0) - (x.elasticStrain ?? 0)) > MOVE_STEP_STRAIN ||
      Math.abs((y.plasticStrain ?? 0) - (x.plasticStrain ?? 0)) > MOVE_STEP_STRAIN
    ) {
      return true;
    }
    if (y.state !== 'attached' && y.state !== 'binned') {
      if (movedLen(Math.hypot(y.pos[0] - x.pos[0], y.pos[1] - x.pos[1], y.pos[2] - x.pos[2]))) return true;
    }
  }
  return false;
}

export class TraceReplayer {
  private trace: RecordedTrace | null = null;
  private state: ReplayState = { ...INITIAL_REPLAY_STATE };
  private thinkGaps: ThinkGapInterval[] = [];
  /**
   * Playback rate per keyframe interval i (kf i -> i+1), in timeline ms per real ms at 1x: the timeline (playheadMs,
   * events, seek) stays the recorded playback clock (wallTimeMs), but Play advances it so that every interval in
   * which the scene moves takes exactly its SIM duration (1.00x sim time), and motionless intervals keep their
   * recorded timeline duration (think gaps, observe latency). Traces whose keyframes have no usable sim time play
   * on the timeline clock as before.
   */
  private intervalRate: Float64Array = new Float64Array(0);
  private intervalMoves: Uint8Array = new Uint8Array(0);
  private intervalCursor = 0;

  private readonly compressThresholdMs = 1200;
  private readonly compressedGapDurationMs = 700;

  /**
   * Resolves the exact PlantPhysicsConfig for replaying a recorded trace.
   * Saved traces without `meta.plantConfig` (including all 4 verified `showcase_01..04` traces)
   * automatically use `LEGACY_TRACE_PLANT_CONFIG` so berry IDs and positions match 100%.
   */
  public static resolvePlantConfigForTrace(trace: RecordedTrace): PlantPhysicsConfig {
    const base: PlantPhysicsConfig = {
      ...LEGACY_TRACE_PLANT_CONFIG,
      seed: trace.meta.plantSeed,
    };
    if (!trace.meta.plantConfig) {
      return base;
    }
    const merged: PlantPhysicsConfig = {
      ...base,
      ...trace.meta.plantConfig,
      seed: trace.meta.plantSeed,
    };
    merged.leafDensity = merged.foliageDensity;
    return merged;
  }

  public getState(): ReplayState {
    return { ...this.state };
  }

  public getTrace(): RecordedTrace | null {
    return this.trace;
  }

  public isActive(): boolean {
    return this.state.active;
  }

  public enter(trace: RecordedTrace): ReplayState {
    this.trace = trace;

    const lastKfMs =
      trace.keyframes.length > 0 ? trace.keyframes[trace.keyframes.length - 1].wallTimeMs : 0;
    const lastEvMs =
      trace.events.length > 0 ? trace.events[trace.events.length - 1].tEndMs : 0;
    const totalDurationMs = Math.max(
      trace.meta.totalWallDurationMs || 0,
      lastKfMs,
      lastEvMs,
      500,
    );

    // Precompute idle LLM think-gap intervals for pulsing badge & optional compression
    const gaps: ThinkGapInterval[] = [];
    for (const ev of trace.events) {
      if (ev.thinkGapMs >= 300) {
        const endMs = Math.max(0, ev.tStartMs);
        const startMs = Math.max(0, endMs - ev.thinkGapMs);
        if (endMs > startMs) {
          gaps.push({ startMs, endMs, durationMs: endMs - startMs });
        }
      }
    }
    gaps.sort((a, b) => a.startMs - b.startMs);
    this.thinkGaps = gaps;

    // Sim-time playback rate per keyframe interval (see intervalRate)
    const kfs = trace.keyframes;
    const nInt = Math.max(0, kfs.length - 1);
    this.intervalRate = new Float64Array(nInt);
    this.intervalMoves = new Uint8Array(nInt);
    for (let i = 0; i < nInt; i++) {
      const a = kfs[i];
      const b = kfs[i + 1];
      const dWall = b.wallTimeMs - a.wallTimeMs;
      const dSimMs = (b.simTimeSec - a.simTimeSec) * 1000;
      const moves = keyframeIntervalMoves(a, b);
      this.intervalMoves[i] = moves ? 1 : 0;
      this.intervalRate[i] =
        moves && dWall > 0 && Number.isFinite(dSimMs) && dSimMs > 1e-3 ? dWall / dSimMs : 1;
    }
    this.intervalCursor = 0;

    this.state = {
      active: true,
      traceId: trace.meta.id,
      traceTitle: trace.meta.title,
      playing: true,
      speed: 1,
      compressThinkGaps: this.state.compressThinkGaps,
      playheadMs: 0,
      totalDurationMs,
      activeEventSeq: trace.events.length > 0 ? trace.events[0].seq : null,
      currentThinkGap: false,
    };

    this.updateEventIndicators();
    return this.getState();
  }

  public exit(): ReplayState {
    this.trace = null;
    this.thinkGaps = [];
    this.intervalRate = new Float64Array(0);
    this.intervalMoves = new Uint8Array(0);
    this.intervalCursor = 0;
    this.state = {
      ...INITIAL_REPLAY_STATE,
      compressThinkGaps: this.state.compressThinkGaps,
    };
    return this.getState();
  }

  public setPlaying(playing: boolean): ReplayState {
    if (!this.state.active) return this.getState();
    // Restart from 0 if pressing Play right at the end
    if (playing && this.state.playheadMs >= this.state.totalDurationMs - 5) {
      this.state.playheadMs = 0;
    }
    this.state.playing = playing;
    this.updateEventIndicators();
    return this.getState();
  }

  public seek(playheadMs: number): ReplayState {
    if (!this.state.active) return this.getState();
    this.state.playheadMs = Math.max(0, Math.min(this.state.totalDurationMs, playheadMs));
    this.updateEventIndicators();
    return this.getState();
  }

  public setSpeed(speed: number): ReplayState {
    const clamped = Math.max(0.25, Math.min(32, Number.isFinite(speed) ? speed : 1));
    this.state.speed = clamped;
    return this.getState();
  }

  public setCompressThinkGaps(compress: boolean): ReplayState {
    this.state.compressThinkGaps = Boolean(compress);
    return this.getState();
  }

  /**
   * Advances the playhead by a real wall delta (s) times the speed. Within keyframe intervals where the scene moves
   * the playhead runs at the interval's sim-time rate (motion replays at exactly 1.00x sim time, whatever the
   * recorded timeline spacing); motionless stretches advance on the timeline clock, and with Skip-Think-Gaps a long
   * motionless think gap is compressed to ~0.7 s. Returns true if the playhead moved.
   */
  public advance(realDtSec: number): boolean {
    if (!this.state.active || !this.state.playing || !this.trace) return false;
    // Advance by the true wall delta so playback stays 1.00x on slow frames (the old 0.1 s clamp silently dropped
    // to 0.11-0.78x whenever frames took > 100 ms, E2E-V6); only a >0.5 s stall (hidden tab, debugger) is clamped
    const clampedRealDt = Math.min(Math.max(realDtSec, 0), REPLAY_MAX_FRAME_ADVANCE_SEC);
    let budgetMs = clampedRealDt * 1000 * this.state.speed;
    const total = this.state.totalDurationMs;
    const kfs = this.trace.keyframes;
    const firstMs = kfs.length > 0 ? kfs[0].wallTimeMs : 0;
    const lastMs = kfs.length > 0 ? kfs[kfs.length - 1].wallTimeMs : 0;
    let ms = this.state.playheadMs;
    for (let guard = 0; budgetMs > 1e-9 && ms < total && guard < 100000; guard++) {
      // Piece of the timeline with one constant rate: a keyframe interval, or before the first / after the last
      let pieceEnd = total;
      let rate = 1;
      let moves = false;
      if (kfs.length > 1 && ms >= firstMs && ms < lastMs) {
        const i = this.findInterval(ms);
        pieceEnd = kfs[i + 1].wallTimeMs;
        rate = this.intervalRate[i];
        moves = this.intervalMoves[i] === 1;
      } else if (kfs.length > 0 && ms < firstMs) {
        pieceEnd = firstMs;
      }
      if (this.state.compressThinkGaps && !moves) {
        const gap = this.findGapContaining(ms);
        if (gap && gap.durationMs > this.compressThresholdMs) {
          // Compress a long motionless LLM think pause down to ~700 ms at 1x speed
          rate *= gap.durationMs / this.compressedGapDurationMs;
          if (gap.endMs < pieceEnd) pieceEnd = gap.endMs;
        }
      }
      const pieceMs = pieceEnd - ms;
      if (pieceMs <= 0) {
        // Zero-length piece (duplicate keyframe times): step onto the next one
        ms = Math.min(total, Math.max(ms, pieceEnd) + 1e-6);
        continue;
      }
      const realNeeded = pieceMs / rate;
      if (budgetMs >= realNeeded) {
        ms = pieceEnd;
        budgetMs -= realNeeded;
      } else {
        ms += budgetMs * rate;
        budgetMs = 0;
      }
    }

    if (ms >= total) {
      this.state.playheadMs = total;
      this.state.playing = false;
    } else {
      this.state.playheadMs = ms;
    }

    this.updateEventIndicators();
    return true;
  }

  /** Index i of the keyframe interval [kf i, kf i+1) containing timeline ms (first <= ms < last) */
  private findInterval(ms: number): number {
    const kfs = this.trace!.keyframes;
    const n = kfs.length - 1;
    let i = Math.min(Math.max(this.intervalCursor, 0), n - 1);
    if (kfs[i].wallTimeMs <= ms && ms < kfs[i + 1].wallTimeMs) return i;
    if (i + 1 < n && kfs[i + 1].wallTimeMs <= ms && ms < kfs[i + 2].wallTimeMs) {
      this.intervalCursor = i + 1;
      return i + 1;
    }
    let lo = 0;
    let hi = n;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (kfs[mid].wallTimeMs <= ms) lo = mid;
      else hi = mid;
    }
    this.intervalCursor = lo;
    return lo;
  }

  private findGapContaining(ms: number): ThinkGapInterval | null {
    for (let i = 0; i < this.thinkGaps.length; i++) {
      const g = this.thinkGaps[i];
      if (ms >= g.startMs && ms < g.endMs) {
        return g;
      }
    }
    return null;
  }

  /** Recorded sim time (s) at timeline ms (linear between keyframes; clamped to the first / last keyframe) */
  private simTimeAt(ms: number): number | undefined {
    const kfs = this.trace?.keyframes;
    if (!kfs || kfs.length === 0) return undefined;
    if (ms <= kfs[0].wallTimeMs || kfs.length === 1) return kfs[0].simTimeSec;
    const last = kfs[kfs.length - 1];
    if (ms >= last.wallTimeMs) return last.simTimeSec;
    const i = this.findInterval(ms);
    const a = kfs[i];
    const b = kfs[i + 1];
    const span = b.wallTimeMs - a.wallTimeMs;
    return span > 0 ? lerp(a.simTimeSec, b.simTimeSec, (ms - a.wallTimeMs) / span) : b.simTimeSec;
  }

  private updateEventIndicators(): void {
    if (!this.trace) return;
    const ms = this.state.playheadMs;
    const sim = this.simTimeAt(ms);
    if (sim !== undefined && Number.isFinite(sim)) this.state.playheadSimSec = sim;

    const gap = this.findGapContaining(ms);
    this.state.currentThinkGap = gap !== null;

    const events = this.trace.events;
    if (events.length === 0) {
      this.state.activeEventSeq = null;
      return;
    }

    // Active event: exact event spanning playheadMs, or latest started event, or first event
    let activeSeq = events[0].seq;
    for (let i = 0; i < events.length; i++) {
      const ev = events[i];
      if (ms >= ev.tStartMs && ms <= ev.tEndMs) {
        activeSeq = ev.seq;
        break;
      }
      if (ev.tStartMs <= ms) {
        activeSeq = ev.seq;
      } else {
        break;
      }
    }
    this.state.activeEventSeq = activeSeq;
  }

  /**
   * Samples & smoothly interpolates the full 3D scene keyframe at the current playheadMs.
   */
  public sampleCurrentKeyframe(): TraceKeyframe | null {
    if (!this.trace || this.trace.keyframes.length === 0) return null;
    const kfs = this.trace.keyframes;
    const tMs = this.state.playheadMs;

    if (kfs.length === 1 || tMs <= kfs[0].wallTimeMs) {
      return kfs[0];
    }
    const lastIdx = kfs.length - 1;
    if (tMs >= kfs[lastIdx].wallTimeMs) {
      return kfs[lastIdx];
    }

    // Binary search bracketing keyframes [lo, hi]
    let lo = 0;
    let hi = lastIdx;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (kfs[mid].wallTimeMs <= tMs) {
        lo = mid;
      } else {
        hi = mid;
      }
    }

    const a = kfs[lo];
    const b = kfs[hi];
    const span = Math.max(1e-4, b.wallTimeMs - a.wallTimeMs);
    const alpha = Math.max(0, Math.min(1, (tMs - a.wallTimeMs) / span));

    // Rigid-contact segments (the recorder keyframes every moving contact frame): replay the recorded ROBOT
    // (and base) frames themselves instead of lerping them. Between frames the live arm slides around the obstacle
    // (per-joint slide pass), so the straight joint-space chord between two contact frames cuts ~1.0 mm (60 fps) /
    // 2.0 mm (30 fps) into it, while every recorded frame is <= 0.8 mm. Everything else (falling / swaying berries,
    // canes) keeps being interpolated: snapping it would turn a berry falling at g into 10-60 Hz stop-motion.
    const snapRobot =
      (a as RecordedKeyframe).rigidContact === true &&
      (b as RecordedKeyframe).rigidContact === true &&
      b.simTimeSec - a.simTimeSec <= CONTACT_SNAP_MAX_GAP_SEC;
    const near = alpha < 0.5 ? a : b;

    const armJoints: [number, number, number, number, number] = snapRobot
      ? near.armJoints
      : [
          lerp(a.armJoints[0], b.armJoints[0], alpha),
          lerp(a.armJoints[1], b.armJoints[1], alpha),
          lerp(a.armJoints[2], b.armJoints[2], alpha),
          lerp(a.armJoints[3], b.armJoints[3], alpha),
          lerp(a.armJoints[4], b.armJoints[4], alpha),
        ];

    const handFingers = snapRobot
      ? near.handFingers
      : a.handFingers.map((fa, i) => {
          const fb = b.handFingers[i] ?? fa;
          return {
            flex: lerp(fa.flex, fb.flex, alpha),
            abduct: lerp(fa.abduct, fb.abduct, alpha),
          };
        });

    // Interpolate berries by id
    const bMap = new Map<string, TraceBerrySnapshot>();
    for (let i = 0; i < b.berries.length; i++) {
      bMap.set(b.berries[i].id, b.berries[i]);
    }
    const berries: TraceBerrySnapshot[] = a.berries.map((ba) => {
      const bb = bMap.get(ba.id);
      if (!bb) return ba;
      // A berry held in the hand follows the (snapped) hand frames
      if (snapRobot && (ba.state === 'held' || bb.state === 'held')) return alpha < 0.5 ? ba : bb;
      _qa.set(ba.quat[0], ba.quat[1], ba.quat[2], ba.quat[3]);
      _qb.set(bb.quat[0], bb.quat[1], bb.quat[2], bb.quat[3]);
      _qOut.copy(_qa).slerp(_qb, alpha);
      const out: TraceBerrySnapshot = {
        id: ba.id,
        state: alpha < 0.5 ? ba.state : bb.state,
        pos: [
          lerp(ba.pos[0], bb.pos[0], alpha),
          lerp(ba.pos[1], bb.pos[1], alpha),
          lerp(ba.pos[2], bb.pos[2], alpha),
        ],
        quat: [_qOut.x, _qOut.y, _qOut.z, _qOut.w],
        bruise: lerp(ba.bruise, bb.bruise, alpha),
      };
      if (ba.elasticStrain !== undefined || bb.elasticStrain !== undefined) {
        out.elasticStrain = lerp(ba.elasticStrain ?? 0, bb.elasticStrain ?? 0, alpha);
      }
      if (ba.plasticStrain !== undefined || bb.plasticStrain !== undefined) {
        out.plasticStrain = lerp(ba.plasticStrain ?? 0, bb.plasticStrain ?? 0, alpha);
      }
      if (ba.squished !== undefined || bb.squished !== undefined) {
        out.squished = alpha < 0.5 ? Boolean(ba.squished) : Boolean(bb.squished);
      }
      if (ba.stemSwing || bb.stemSwing) {
        const sa = ba.stemSwing ?? [0, 0];
        const sb = bb.stemSwing ?? [0, 0];
        out.stemSwing = [lerp(sa[0], sb[0], alpha), lerp(sa[1], sb[1], alpha)];
      }
      if (ba.stemSlip !== undefined || bb.stemSlip !== undefined) {
        out.stemSlip = lerp(ba.stemSlip ?? 0, bb.stemSlip ?? 0, alpha);
      }
      if (ba.stemAnchorOffset || bb.stemAnchorOffset) {
        const oa = ba.stemAnchorOffset ?? [0, 0, 0];
        const ob = bb.stemAnchorOffset ?? [0, 0, 0];
        out.stemAnchorOffset = [lerp(oa[0], ob[0], alpha), lerp(oa[1], ob[1], alpha), lerp(oa[2], ob[2], alpha)];
      }
      if (ba.squeezeAxis || bb.squeezeAxis) {
        const axA = ba.squeezeAxis ?? bb.squeezeAxis!;
        const axB = bb.squeezeAxis ?? ba.squeezeAxis!;
        let sx = lerp(axA[0], axB[0], alpha);
        let sy = lerp(axA[1], axB[1], alpha);
        let sz = lerp(axA[2], axB[2], alpha);
        const len = Math.hypot(sx, sy, sz);
        if (len > 1e-5) {
          sx /= len;
          sy /= len;
          sz /= len;
          out.squeezeAxis = [sx, sy, sz];
        } else {
          out.squeezeAxis = [axA[0], axA[1], axA[2]];
        }
      }
      return out;
    });
    // A cluster berry promoted to a full fruit between the two keyframes (a click / tool targeted it; it hung untouched
    // until then) is shown as a fruit from the start of the interval instead of popping in at its end
    if (b.berries.length > a.berries.length) {
      const aIds = new Set<string>();
      for (let i = 0; i < a.berries.length; i++) aIds.add(a.berries[i].id);
      for (let i = 0; i < b.berries.length; i++) if (!aIds.has(b.berries[i].id)) berries.push(b.berries[i]);
    }

    // Interpolate cane node displacements across union of active canes
    let caneDisplacements: Record<string, Vec3Tuple[]> | undefined;
    if (a.caneDisplacements || b.caneDisplacements) {
      const merged: Record<string, Vec3Tuple[]> = {};
      const keys = new Set<string>([
        ...Object.keys(a.caneDisplacements ?? {}),
        ...Object.keys(b.caneDisplacements ?? {}),
      ]);
      for (const caneId of keys) {
        const na = a.caneDisplacements?.[caneId];
        const nb = b.caneDisplacements?.[caneId];
        const len = Math.max(na?.length ?? 0, nb?.length ?? 0);
        const nodes: Vec3Tuple[] = [];
        for (let i = 0; i < len; i++) {
          const va = na?.[i] ?? [0, 0, 0];
          const vb = nb?.[i] ?? [0, 0, 0];
          nodes.push([
            lerp(va[0], vb[0], alpha),
            lerp(va[1], vb[1], alpha),
            lerp(va[2], vb[2], alpha),
          ]);
        }
        merged[caneId] = nodes;
      }
      caneDisplacements = merged;
    }

    const motion = snapRobot ? near.base.motion : lerpMotion(a.base.motion, b.base.motion, alpha);
    return {
      wallTimeMs: tMs,
      simTimeSec: lerp(a.simTimeSec, b.simTimeSec, alpha),
      base: snapRobot
        ? near.base
        : {
            pos: [
              lerp(a.base.pos[0], b.base.pos[0], alpha),
              lerp(a.base.pos[1], b.base.pos[1], alpha),
              lerp(a.base.pos[2], b.base.pos[2], alpha),
            ],
            yaw: lerpAngle(a.base.yaw, b.base.yaw, alpha),
            bodyHeight: lerp(a.base.bodyHeight, b.base.bodyHeight, alpha),
            bodyPitch: lerp(a.base.bodyPitch, b.base.bodyPitch, alpha),
            bodyRoll: lerp(a.base.bodyRoll, b.base.bodyRoll, alpha),
            mode: alpha < 0.5 ? a.base.mode : b.base.mode,
            gaitPhase: lerpPhase(a.base.gaitPhase, b.base.gaitPhase, alpha),
            ...(motion ? { motion } : {}),
          },
      armJoints,
      handFingers,
      wristLedOn: alpha < 0.5 ? a.wristLedOn : b.wristLedOn,
      berries,
      ...(caneDisplacements ? { caneDisplacements } : {}),
      harvestStats: alpha < 0.5 ? a.harvestStats : b.harvestStats,
    };
  }
}
