import type {
  BaseCollisionState,
  IMobilePlatformModule,
  RigidPenetrationProbe,
  SolidCollisionPrimitive,
} from '../types/sim';
import { RIGID_ARM_CONTACT_TOL_M } from '../robot';
import { evalPrimitivePairPenetration, RigidColliderPool } from '../robot/RigidCollision';

/** Hard rigid-contact tolerance, identical to the arm/hand sweep's (0.8 mm, strictly <= 1 mm) */
export const BASE_RIGID_CONTACT_TOL_M = RIGID_ARM_CONTACT_TOL_M;
/** Non-deepening tolerance (0.1 µm): absorbs float noise without allowing measurable creep (same as the arm) */
const BASE_MONOTONIC_EPS_M = 1e-7;
/** Max displacement of any platform-carried point between two collision samples (arm sweep budget: 7.5 mm) */
const BASE_MAX_SWEEP_STEP_M = 0.0075;
/** Hard cap on samples per platform step (24 x 7.5 mm = 180 mm, a full-range 50 ms body pitch slew) */
const BASE_MAX_SWEEP_SAMPLES = 24;
/** Bisection iterations inside the blocked sample interval (7.5 mm / 2^6 ≈ 0.12 mm) */
const BASE_BISECT_ITERS = 6;
/** Environment `ground` boxes whose top is at/below this height are the ground plane (raised beds are higher) */
const GROUND_PLANE_TOP_MAX_Y = 0.002;
/**
 * Escape window (m of carried-point travel) opened when a new base motion command starts while something is
 * resting in contact. A rejected step is always first retried with only the body oscillation held (trot
 * heave/roll, rover suspension; legs keep stepping, wheels keep rolling: no skid, see
 * `holdOscillationState`). Only inside this short window, and only for the quadruped, a step whose leg STEPPING
 * would push a touching leg deeper is then retried with the whole gait held (legs ride rigidly with the body, so
 * the stance paws slide by at most this much) so the base can back a leg out of a contact instead of re-blocking
 * on its first sample forever. Every retried sample passes the same non-deepening rule, so a genuine push into
 * the obstacle still blocks. Not re-armed by a new command that starts in the same contact a previous window was
 * used up in (no repeated paw sliding against the same obstacle).
 */
const BASE_ESCAPE_MAX_TRAVEL_M = 0.03;
/** A gait-held step may overrun the remaining escape window by at most this much */
const BASE_ESCAPE_SLACK_M = 0.005;
/** Contact retry kinds (`tryHeldStep`) */
const HOLD_OSCILLATION = 0;
const HOLD_TOUCHING_LEG = 1;
const HOLD_WHOLE_GAIT = 2;
/** Depth (m) above which a pre-step sample counts as "resting in contact" for opening the escape window */
const BASE_ESCAPE_CONTACT_M = 0.0002;
/** Depth (m) at which a MOVING step counts as a contact step for the trace recorder (matches its 0.1 mm touch) */
const BASE_CONTACT_STEP_PEN_M = 1e-4;

/**
 * SimEngine-side services the guard needs. All calls must be zero-allocation (they run per guarded step).
 */
export interface BaseMotionGuardHost {
  /**
   * Re-mounts the arm on the platform's CURRENT arm mount, re-collects the world-space rigid obstacles
   * (platform-owned prims first, then environment prims) into `getSyncedRigidPrims()`, reloads them into
   * the robot and returns the robot's `probeRigidPenetration()` (null without a robot / probe support).
   */
  syncWorld(): RigidPenetrationProbe | null;
  /** Probes the robot with its CURRENT mount + rigid obstacle cache (no re-mount / re-collection) */
  probeRobot(): RigidPenetrationProbe | null;
  /** Rigid obstacle list gathered by the last `syncWorld()` */
  getSyncedRigidPrims(): readonly SolidCollisionPrimitive[];
  /** Number of leading platform-owned (role bin/base) prims in `getSyncedRigidPrims()` */
  getSyncedPlatformPrimCount(): number;
}

type GuardedPlatform = IMobilePlatformModule &
  Required<
    Pick<
      IMobilePlatformModule,
      | 'createMotionSnapshot'
      | 'captureMotionState'
      | 'applyMotionState'
      | 'getMotionSweepBoundM'
      | 'hasPendingMotion'
      | 'haltMotion'
    >
  > &
  Pick<IMobilePlatformModule, 'holdLocomotionState' | 'holdOscillationState'>;

function supportsMotionSnapshots(p: IMobilePlatformModule): p is GuardedPlatform {
  return (
    typeof p.createMotionSnapshot === 'function' &&
    typeof p.captureMotionState === 'function' &&
    typeof p.applyMotionState === 'function' &&
    typeof p.getMotionSweepBoundM === 'function' &&
    typeof p.hasPendingMotion === 'function' &&
    typeof p.haltMotion === 'function'
  );
}

/** Wheels and legs rest on the ground plane by design: they are only checked against raised beds/posts/wires */
function isGroundContactPart(id: string): boolean {
  return id.startsWith('platform_wheel_') || id.startsWith('platform_leg_');
}

function snapshotsEqual(a: Float64Array, b: Float64Array): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

/** Loads prims[from, to) into `pool` exactly like `RigidColliderPool.loadFromSolidPrimitives` (zero alloc) */
function loadPoolSlice(
  pool: RigidColliderPool,
  prims: readonly SolidCollisionPrimitive[],
  from: number,
  to: number,
): void {
  pool.clear();
  for (let i = from; i < to; i++) {
    const p = prims[i];
    if (p.rigid === false) continue;
    if (p.kind === 'box' && p.center && p.halfExtents) {
      const q = p.quat;
      pool.pushBox(
        p.id,
        p.role,
        -1,
        p.center[0],
        p.center[1],
        p.center[2],
        p.halfExtents[0],
        p.halfExtents[1],
        p.halfExtents[2],
        q ? q[0] : 0,
        q ? q[1] : 0,
        q ? q[2] : 0,
        q ? q[3] : 1,
      );
    } else if (p.kind === 'capsule' && p.a && p.b && p.radius !== undefined && p.radius > 0) {
      pool.pushCapsule(p.id, p.role, -1, p.a[0], p.a[1], p.a[2], p.b[0], p.b[1], p.b[2], p.radius);
    }
  }
}

/**
 * Rigid-contact guard for mobile-base motion (INT-4 / F3).
 *
 * Wraps every `platform.update()` that can move anything: the step's start and end platform states are
 * snapshotted, the motion is re-sampled so no carried point moves more than 7.5 mm between checks, and at
 * every sample the arm + hand are probed against ALL rigid obstacles (re-mounted, obstacles reloaded) and
 * the platform's own chassis/mast/bin/wheels/legs against the environment (posts, crossbars, wires, raised
 * beds; the ground plane only for non-contact parts). Acceptance is NON-DEEPENING exactly like the arm sweep:
 * a sample is rejected when its depth exceeds 0.8 mm AND exceeds max(0.8 mm, depth before the step) or the
 * previous accepted sample. On rejection the step is bisected to the contact, the platform is posed there,
 * stopped dead (`haltMotion`) and held still until the next base motion command (`release()`). Before that, a
 * rejected step is retried with only the body oscillation held (trot heave/roll, rover suspension: legs keep
 * stepping, wheels keep rolling), so a hand resting on a wire is not bobbed into it and a touching part can slide
 * along / back out of a contact without any foot or wheel skidding; and, for the first BASE_ESCAPE_MAX_TRAVEL_M of
 * a command that starts in a resting contact, with the whole quadruped gait held (see `tryHeldStep`).
 */
export class BaseMotionGuard {
  private readonly host: BaseMotionGuardHost;
  private snapPlatform: IMobilePlatformModule | null = null;
  private snapA: Float64Array | null = null;
  private snapB: Float64Array | null = null;
  /** Step a -> b with the body oscillation / whole gait held at a (contact retries) */
  private snapHeld: Float64Array | null = null;
  /** Remaining escape-window travel (m) (0 = no gait-held escape retries) */
  private escapeBudgetM = 0;
  /** Set by `release()`: the next guarded step opens the escape window if it starts in a resting contact */
  private escapeArmed = false;
  /** Contact link the current escape window was opened in */
  private escapeLink: string | null = null;
  /** Contact link a previous escape window was used up in (no re-arm while still resting in it) */
  private escapeSpentLink: string | null = null;
  /**
   * Platform state at the guard's last full sample. While the platform is bit-identical to it, the robot's mount
   * and obstacle cache still match (SimEngine re-syncs at the same pose) and the platform-vs-environment depth is
   * unchanged, so the next step's pre-step check is a plain robot probe.
   */
  private snapSynced: Float64Array | null = null;
  private syncedValid = false;
  private syncedPlatPen = 0;
  private frozen = false;
  /** Sim time of the last step that MOVED the platform while touching (or was cut at) a rigid contact */
  private lastContactStepSimSec = -1;
  private readonly state: BaseCollisionState = {
    blocked: false,
    contactRole: null,
    contactLink: null,
    maxPenetrationM: 0,
    simTimeSec: 0,
  };

  // Zero-allocation platform-vs-environment narrowphase pools
  private readonly platformPool = new RigidColliderPool(32);
  private readonly envPool = new RigidColliderPool(48);
  private platformContactPart = new Uint8Array(32);

  // Last sample (values copied out of the reused robot probe object)
  private robotPen = 0;
  private robotRole: string | null = null;
  private robotLink: string | null = null;
  private platPen = 0;
  private platRole: string | null = null;
  private platLink: string | null = null;
  // Contact that rejected the most recent blocked sample
  private blockRole: string | null = null;
  private blockLink: string | null = null;

  constructor(host: BaseMotionGuardHost) {
    this.host = host;
  }

  /** Live (reused) base collision state */
  public getState(): BaseCollisionState {
    return this.state;
  }

  public isBlocked(): boolean {
    return this.state.blocked;
  }

  /**
   * True only on a frame whose guarded step was cut at a rigid contact, or moved the platform while the arm/hand
   * or platform body touched one (>= 0.1 mm). A contact HOLD (base parked at the contact) is not a contact step,
   * so free arm motion during the hold is not mistaken for rigid contact (trace recorder density / flags).
   */
  public isContactStep(simTimeSec: number): boolean {
    return this.lastContactStepSimSec === simTimeSec;
  }

  /**
   * New base MOTION command (non-zero velocity / posture change): releases the contact hold like `clear()` and
   * arms the escape window, which opens on the next guarded step if the platform/arm starts resting in contact.
   */
  public release(): void {
    this.clear();
    this.escapeArmed = true;
  }

  /** Reset / scene or mode change: release the contact hold and clear the state (no escape window) */
  public clear(): void {
    this.frozen = false;
    this.escapeBudgetM = 0;
    this.escapeArmed = false;
    this.escapeLink = null;
    this.escapeSpentLink = null;
    this.lastContactStepSimSec = -1;
    this.syncedValid = false;
    this.state.blocked = false;
    this.state.contactRole = null;
    this.state.contactLink = null;
    this.state.maxPenetrationM = 0;
    this.state.simTimeSec = 0;
  }

  /**
   * Guarded replacement for `platform.update(stepDt, elapsedSec)`.
   * Returns true when the step was cut short by a rigid contact (base now held at the contact).
   */
  public step(platform: IMobilePlatformModule, stepDt: number, elapsedSec: number, simTimeSec: number): boolean {
    // Rigidly held at the contact until the next base command
    if (this.frozen) return false;
    if (!this.ensureSnapshots(platform) || !platform.hasPendingMotion()) {
      platform.update(stepDt, elapsedSec);
      return false;
    }
    const a = this.snapA!;
    const b = this.snapB!;

    platform.captureMotionState(a);
    if (this.syncedValid && snapshotsEqual(a, this.snapSynced!)) {
      this.probeRobotOnly();
      this.platPen = this.syncedPlatPen;
    } else {
      this.sample();
    }
    const preRobot = this.robotPen;
    const prePlat = this.platPen;
    const preInContact = preRobot > BASE_ESCAPE_CONTACT_M || prePlat > BASE_ESCAPE_CONTACT_M;
    const preLink = preInContact ? (preRobot >= prePlat ? this.robotLink : this.platLink) : null;
    if (preRobot <= 0 && prePlat <= 0) {
      // Fully separated: a later command may use a fresh escape window again
      this.escapeSpentLink = null;
    }
    if (this.escapeArmed) {
      this.escapeArmed = false;
      if (preInContact && preLink !== this.escapeSpentLink) {
        this.escapeBudgetM = BASE_ESCAPE_MAX_TRAVEL_M;
        this.escapeLink = preLink;
      }
    }

    platform.update(stepDt, elapsedSec);
    platform.captureMotionState(b);

    const sweepM = platform.getMotionSweepBoundM(a, b);
    const n =
      sweepM > BASE_MAX_SWEEP_STEP_M
        ? Math.min(BASE_MAX_SWEEP_SAMPLES, Math.ceil(sweepM / BASE_MAX_SWEEP_STEP_M))
        : 1;

    let lastRobot = preRobot;
    let lastPlat = prePlat;
    let tLo = 0;
    let tHi = 1;
    let blocked = false;
    for (let s = 1; s <= n; s++) {
      if (s < n) {
        platform.applyMotionState(a, b, s / n);
      } else if (n > 1) {
        platform.applyMotionState(b);
      }
      this.sample();
      if (this.rejectsSample(preRobot, lastRobot, prePlat, lastPlat)) {
        blocked = true;
        tLo = (s - 1) / n;
        tHi = s / n;
        break;
      }
      lastRobot = this.robotPen;
      lastPlat = this.platPen;
    }
    // Unblocked: the platform is at the full step and the robot mount/obstacle cache matches it
    if (!blocked) {
      this.markContactStep(simTimeSec);
      this.markSynced(platform);
      return false;
    }

    // In contact: retry the same step with only the body oscillation held (legs step, wheels roll: no skid)
    if (this.tryHeldStep(platform, a, b, preRobot, prePlat, HOLD_OSCILLATION)) {
      // A held oscillation that cannot re-join its target without pressing into the obstacle, base otherwise at
      // rest: nothing moved, so this is not a (recorded) contact-motion step
      if (!snapshotsEqual(this.snapHeld!, a)) this.markContactStep(simTimeSec);
      return false;
    }
    // Backing a leg out of a resting contact (escape window, quadruped): first pause only the touching leg's paw
    // (no skid), then hold the whole gait (stance paws slide, spends the window)
    if (
      this.escapeBudgetM > 0 &&
      (this.tryHeldStep(platform, a, b, preRobot, prePlat, HOLD_TOUCHING_LEG) ||
        this.tryHeldStep(platform, a, b, preRobot, prePlat, HOLD_WHOLE_GAIT))
    ) {
      this.markContactStep(simTimeSec);
      if (this.escapeBudgetM <= 0) {
        this.escapeSpentLink = this.escapeLink;
      }
      return false;
    }

    for (let iter = 0; iter < BASE_BISECT_ITERS; iter++) {
      const tMid = 0.5 * (tLo + tHi);
      platform.applyMotionState(a, b, tMid);
      this.sample();
      if (this.rejectsSample(preRobot, lastRobot, prePlat, lastPlat)) {
        tHi = tMid;
      } else {
        tLo = tMid;
        lastRobot = this.robotPen;
        lastPlat = this.platPen;
      }
    }

    // Commit the deepest accepted fraction (exact start pose if nothing was accepted) and re-sync the robot
    if (tLo > 0) {
      platform.applyMotionState(a, b, tLo);
    } else {
      platform.applyMotionState(a);
    }
    this.sample();
    this.holdAtContact(platform, simTimeSec);
    this.lastContactStepSimSec = simTimeSec;
    // After the halt (velocity zeroed, pose unchanged) so an un-held restart reuses this sample
    this.markSynced(platform);
    return true;
  }

  /** Flags this frame as a contact step when the accepted (moving) step ended touching a rigid obstacle */
  private markContactStep(simTimeSec: number): void {
    if (this.robotPen > BASE_CONTACT_STEP_PEN_M || this.platPen > BASE_CONTACT_STEP_PEN_M) {
      this.lastContactStepSimSec = simTimeSec;
    }
  }

  /**
   * Contact retry: samples a -> h under the same non-deepening rule, where h = b with the body oscillation
   * (`wholeGait` false) or the whole gait (`wholeGait` true, escape window: spends its budget) held at a.
   * Commits it (true) only when every sample passes; otherwise leaves the blocking contact of the full step
   * reported.
   */
  private tryHeldStep(
    platform: GuardedPlatform,
    a: Float64Array,
    b: Float64Array,
    preRobot: number,
    prePlat: number,
    hold: number,
  ): boolean {
    const h = this.snapHeld!;
    const wholeGait = hold === HOLD_WHOLE_GAIT;
    if (wholeGait) {
      if (typeof platform.holdLocomotionState !== 'function') return false;
      if (!platform.holdLocomotionState(a, b, h)) return false;
    } else {
      if (typeof platform.holdOscillationState !== 'function') return false;
      const pinLink = hold === HOLD_TOUCHING_LEG ? this.blockLink : null;
      if (hold === HOLD_TOUCHING_LEG && (pinLink === null || !pinLink.startsWith('platform_leg_'))) return false;
      platform.holdOscillationState(a, b, h, pinLink);
      // Nothing held differs from the full step: the retry would be rejected identically
      if (snapshotsEqual(h, b)) return false;
    }
    const sweepM = platform.getMotionSweepBoundM(a, h);
    // A gait-held (sliding-paw) step must fit in what is left of the escape window
    if (wholeGait && sweepM > this.escapeBudgetM + BASE_ESCAPE_SLACK_M) return false;
    const n =
      sweepM > BASE_MAX_SWEEP_STEP_M
        ? Math.min(BASE_MAX_SWEEP_SAMPLES, Math.ceil(sweepM / BASE_MAX_SWEEP_STEP_M))
        : 1;
    const fullRole = this.blockRole;
    const fullLink = this.blockLink;
    let lastRobot = preRobot;
    let lastPlat = prePlat;
    for (let s = 1; s <= n; s++) {
      if (s < n) platform.applyMotionState(a, h, s / n);
      else platform.applyMotionState(h);
      this.sample();
      if (this.rejectsSample(preRobot, lastRobot, prePlat, lastPlat)) {
        this.blockRole = fullRole;
        this.blockLink = fullLink;
        return false;
      }
      lastRobot = this.robotPen;
      lastPlat = this.platPen;
    }
    if (wholeGait) this.escapeBudgetM -= sweepM;
    this.markSynced(platform);
    return true;
  }

  /**
   * Guarded instantaneous platform change (e.g. quadruped <-> rover switch, which moves the arm mount and
   * swaps the chassis colliders). `revert` undoes `apply` when the change would push anything deeper.
   * Returns true when the change was kept.
   */
  public applyGuardedChange(
    platform: IMobilePlatformModule,
    apply: () => void,
    revert: () => void,
    simTimeSec: number,
  ): boolean {
    this.sample();
    const preRobot = this.robotPen;
    const prePlat = this.platPen;
    apply();
    this.sample();
    if (!this.rejectsSample(preRobot, preRobot, prePlat, prePlat)) return true;
    revert();
    this.sample();
    this.holdAtContact(platform, simTimeSec);
    return false;
  }

  /** Records the current platform state as the one the robot cache + platform depth were last sampled at */
  private markSynced(platform: GuardedPlatform): void {
    platform.captureMotionState(this.snapSynced!);
    this.syncedPlatPen = this.platPen;
    this.syncedValid = true;
  }

  private holdAtContact(platform: IMobilePlatformModule, simTimeSec: number): void {
    platform.haltMotion?.();
    this.frozen = true;
    this.escapeBudgetM = 0;
    this.state.blocked = true;
    this.state.contactRole = this.blockRole;
    this.state.contactLink = this.blockLink;
    this.state.maxPenetrationM = this.robotPen > this.platPen ? this.robotPen : this.platPen;
    this.state.simTimeSec = simTimeSec;
  }

  private ensureSnapshots(platform: IMobilePlatformModule): platform is GuardedPlatform {
    if (!supportsMotionSnapshots(platform)) return false;
    if (this.snapPlatform !== platform || !this.snapA || !this.snapB || !this.snapSynced || !this.snapHeld) {
      this.snapA = platform.createMotionSnapshot();
      this.snapB = platform.createMotionSnapshot();
      this.snapSynced = platform.createMotionSnapshot();
      this.snapHeld = platform.createMotionSnapshot();
      this.syncedValid = false;
      this.snapPlatform = platform;
    }
    return true;
  }

  /** Non-deepening test for the current sample against the step's start and the last accepted sample */
  private rejectsSample(preRobot: number, lastRobot: number, prePlat: number, lastPlat: number): boolean {
    const tol = BASE_RIGID_CONTACT_TOL_M;
    const r = this.robotPen;
    if (r > tol && (r > (preRobot > tol ? preRobot : tol) + BASE_MONOTONIC_EPS_M || r > lastRobot + BASE_MONOTONIC_EPS_M)) {
      this.blockRole = this.robotRole;
      this.blockLink = this.robotLink;
      return true;
    }
    const p = this.platPen;
    if (p > tol && (p > (prePlat > tol ? prePlat : tol) + BASE_MONOTONIC_EPS_M || p > lastPlat + BASE_MONOTONIC_EPS_M)) {
      this.blockRole = this.platRole;
      this.blockLink = this.platLink;
      return true;
    }
    return false;
  }

  /** Robot-only probe with the robot's current mount + obstacle cache */
  private probeRobotOnly(): void {
    this.copyRobotProbe(this.host.probeRobot());
  }

  /** One collision sample at the platform's current pose: robot probe + platform-vs-environment */
  private sample(): void {
    this.copyRobotProbe(this.host.syncWorld());
    this.evalPlatformVsEnvironment();
  }

  private copyRobotProbe(probe: RigidPenetrationProbe | null): void {
    if (probe) {
      this.robotPen = probe.maxPenM;
      this.robotRole = probe.role;
      this.robotLink = probe.link;
    } else {
      this.robotPen = 0;
      this.robotRole = null;
      this.robotLink = null;
    }
  }

  private evalPlatformVsEnvironment(): void {
    const prims = this.host.getSyncedRigidPrims();
    const split = Math.min(this.host.getSyncedPlatformPrimCount(), prims.length);
    loadPoolSlice(this.platformPool, prims, 0, split);
    loadPoolSlice(this.envPool, prims, split, prims.length);

    const pCount = this.platformPool.count;
    if (this.platformContactPart.length < pCount) {
      this.platformContactPart = new Uint8Array(pCount * 2);
    }
    const pItems = this.platformPool.items;
    // Union AABB of the whole platform: environment prims outside it are rejected with one test each
    let minX = Infinity;
    let minY = Infinity;
    let minZ = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    let maxZ = -Infinity;
    for (let i = 0; i < pCount; i++) {
      const p = pItems[i];
      this.platformContactPart[i] = isGroundContactPart(p.id) ? 1 : 0;
      if (p.minX < minX) minX = p.minX;
      if (p.minY < minY) minY = p.minY;
      if (p.minZ < minZ) minZ = p.minZ;
      if (p.maxX > maxX) maxX = p.maxX;
      if (p.maxY > maxY) maxY = p.maxY;
      if (p.maxZ > maxZ) maxZ = p.maxZ;
    }

    let maxPen = 0;
    let role: string | null = null;
    let link: string | null = null;
    const eCount = this.envPool.count;
    const eItems = this.envPool.items;
    for (let j = 0; j < eCount; j++) {
      const e = eItems[j];
      if (e.maxX < minX || e.minX > maxX || e.maxY < minY || e.minY > maxY || e.maxZ < minZ || e.minZ > maxZ) {
        continue;
      }
      const isGroundPlane = e.role === 'ground' && e.maxY <= GROUND_PLANE_TOP_MAX_Y;
      for (let i = 0; i < pCount; i++) {
        if (isGroundPlane && this.platformContactPart[i] === 1) continue;
        const p = pItems[i];
        const pen = evalPrimitivePairPenetration(p, e);
        if (pen > maxPen) {
          maxPen = pen;
          role = e.role;
          link = p.id;
        }
      }
    }
    this.platPen = maxPen;
    this.platRole = role;
    this.platLink = link;
  }
}
