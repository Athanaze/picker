/**
 * Frame pacing for SimEngine's requestAnimationFrame loop (CPU owner).
 *
 * Physics: fixed timestep with an accumulator. Every `stepSimulation()` call advances exactly `stepSec`
 * (default 1/60 s), whatever the display or headless frame rate, so a run is deterministic in its step size and
 * frame-rate independent. Sim time tracks wall time 1:1; a frame runs 0..`maxStepsPerFrame` (6) steps. Wall time beyond
 * the catch-up cap (a long main-thread stall, a hidden tab) is dropped instead of being simulated with a giant or
 * spiralling step, and counted in `droppedSimSec`. The physics rate never goes below 60 Hz: the step is never coarser
 * than the 16.7 ms an unloaded 60 fps page used, and finer than the ~21 ms a loaded headless page used to take.
 *
 * Rendering: the main canvas renders at most `mainViewHz` times per second, and only when something changed (a
 * physics step, replay, pause/UI edits or an orbit-camera move). The default 60 Hz cap renders at display rate up to
 * 60 fps. Headless pilot pages (`?pacing=pilot`, set by proxy/sim-runner.mjs) render it at 2 Hz: pilots only see the
 * optical cameras, which render fresh on demand (observe / captureCamera / rangefinder).
 *
 * URL parameters (read once at engine construction):
 *   pacing=pilot      headless pilot preset: mainViewHz 2, uiHz 2, no loop-driven camera-tile previews
 *   physicsHz=<n>     fixed physics rate, clamped to [60, 240] (default 60)
 *   mainViewHz=<n>    main-canvas render cap in Hz, clamped to [0.5, 60] (default 60, pilot 2)
 *   uiHz=<n>          React UI snapshot rate, clamped to [0.5, 30] (default 12.5, pilot 2)
 */

export type FramePacingProfile = 'interactive' | 'pilot';

export interface FramePacerConfig {
  profile: FramePacingProfile;
  /** Fixed physics rate (Hz): each stepSimulation() call advances exactly 1 / physicsHz seconds */
  physicsHz: number;
  /** Catch-up cap: at most this many fixed steps per animation frame */
  maxStepsPerFrame: number;
  /** Main-canvas render cap (Hz) */
  mainViewHz: number;
  /** React UI snapshot rate (Hz) */
  uiHz: number;
  /** HTTP bridge state-push rate (Hz) */
  bridgeHz: number;
  /** Loop-driven optical camera previews for CameraDeck tiles (captures always render fresh on demand) */
  livePreviews: boolean;
}

export interface FramePacerStats {
  profile: FramePacingProfile;
  physicsHz: number;
  stepMs: number;
  maxStepsPerFrame: number;
  mainViewHz: number;
  uiHz: number;
  livePreviews: boolean;
  /** Rates over the last completed ~1 s window */
  rafPerSec: number;
  stepsPerSec: number;
  mainViewRendersPerSec: number;
  /** Sim seconds advanced per wall second over that window (1.00 = real time) */
  simWallRatio: number;
  /** Totals since the loop started */
  totalSteps: number;
  totalMainViewRenders: number;
  /** Wall time dropped by the catch-up cap (sim time stood still for it) */
  droppedSimSec: number;
  /** Frames that hit the catch-up cap */
  capHits: number;
}

export const PHYSICS_HZ_DEFAULT = 60;
/** Accuracy floor: never step coarser than 1/60 s */
export const PHYSICS_HZ_MIN = 60;
export const PHYSICS_HZ_MAX = 240;
/**
 * 6 steps at 60 Hz = 100 ms of catch-up per frame (the old variable-dt loop clamped a frame to 50 ms), so a 3-camera
 * observe / capture stall (~35-90 ms, longer while the GPU sits in its idle clock state) costs no sim time.
 */
export const MAX_STEPS_PER_FRAME = 6;
export const MAIN_VIEW_HZ_DEFAULT = 60;
export const MAIN_VIEW_HZ_PILOT = 2;
/** 80 ms period, the old loop's ~12 Hz UI snapshot cadence */
export const UI_HZ_DEFAULT = 12.5;
export const UI_HZ_PILOT = 2;
export const BRIDGE_HZ = 2;

function clampNum(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

function readNum(params: URLSearchParams, key: string): number | null {
  const raw = params.get(key);
  if (raw === null || raw.trim() === '') return null;
  const v = Number(raw);
  return Number.isFinite(v) ? v : null;
}

/** Pacing config from a location.search string (missing / invalid values fall back to the defaults) */
export function resolveFramePacerConfig(search: string | null | undefined): FramePacerConfig {
  const params = new URLSearchParams(search ?? '');
  const pilot = params.get('pacing') === 'pilot';
  const physicsHz = readNum(params, 'physicsHz');
  const mainViewHz = readNum(params, 'mainViewHz');
  const uiHz = readNum(params, 'uiHz');
  return {
    profile: pilot ? 'pilot' : 'interactive',
    physicsHz: clampNum(physicsHz ?? PHYSICS_HZ_DEFAULT, PHYSICS_HZ_MIN, PHYSICS_HZ_MAX),
    maxStepsPerFrame: MAX_STEPS_PER_FRAME,
    mainViewHz: clampNum(mainViewHz ?? (pilot ? MAIN_VIEW_HZ_PILOT : MAIN_VIEW_HZ_DEFAULT), 0.5, 60),
    uiHz: clampNum(uiHz ?? (pilot ? UI_HZ_PILOT : UI_HZ_DEFAULT), 0.5, 30),
    bridgeHz: BRIDGE_HZ,
    livePreviews: !pilot,
  };
}

export class FramePacer {
  public readonly config: FramePacerConfig;
  /** Fixed physics step (s) */
  public readonly stepSec: number;

  private readonly mainViewIntervalMs: number;
  /** Early-render tolerance so a 60 Hz display (16.67 ms frames) is never skipped by timestamp jitter */
  private readonly mainViewSlackMs: number;
  private readonly uiIntervalMs: number;
  private readonly bridgeIntervalMs: number;

  private lastFrameMs: number | null = null;
  /**
   * Wall time owed to physics (s). Starts half a step in. With vsync lock it stays in (-0.25, 1.25) steps, so sim
   * time leads wall time by at most a quarter step (4 ms) and lags it by at most 1.25 steps (21 ms).
   */
  private accumulatorSec: number;
  /** A frame within this of k whole steps is display-locked (60 / 30 Hz display, 59.94 Hz panel, rAF jitter) */
  private readonly lockToleranceSec: number;
  /** Debt band a display-locked frame may run k steps in before the drift is paid back with one extra/skipped step */
  private readonly lockSlackSec: number;
  private nextMainViewMs = Number.NEGATIVE_INFINITY;
  private lastUiMs = Number.NEGATIVE_INFINITY;
  private lastBridgeMs = Number.NEGATIVE_INFINITY;

  private totalSteps = 0;
  private totalRenders = 0;
  private droppedSimSec = 0;
  private capHits = 0;
  private winStartMs: number | null = null;
  private winFrames = 0;
  private winSteps = 0;
  private winRenders = 0;
  private rates = { raf: 0, steps: 0, renders: 0, simWall: 0 };

  constructor(config: FramePacerConfig) {
    this.config = config;
    this.stepSec = 1 / config.physicsHz;
    this.accumulatorSec = this.stepSec * 0.5;
    this.lockToleranceSec = this.stepSec * 0.12;
    this.lockSlackSec = this.stepSec * 0.25;
    this.mainViewIntervalMs = 1000 / config.mainViewHz;
    this.mainViewSlackMs = Math.min(2, this.mainViewIntervalMs * 0.15);
    this.uiIntervalMs = 1000 / config.uiHz;
    this.bridgeIntervalMs = 1000 / config.bridgeHz;
  }

  /** Starts a frame; returns its wall duration (s, >= 0; 0 on the first frame) */
  public beginFrame(nowMs: number): number {
    const prev = this.lastFrameMs;
    this.lastFrameMs = nowMs;
    if (this.winStartMs === null) this.winStartMs = nowMs;
    this.winFrames++;
    if (nowMs - this.winStartMs >= 1000) {
      const spanSec = (nowMs - this.winStartMs) / 1000;
      this.rates.raf = this.winFrames / spanSec;
      this.rates.steps = this.winSteps / spanSec;
      this.rates.renders = this.winRenders / spanSec;
      this.rates.simWall = (this.winSteps * this.stepSec) / spanSec;
      this.winStartMs = nowMs;
      this.winFrames = 0;
      this.winSteps = 0;
      this.winRenders = 0;
    }
    if (prev === null) return 0;
    const sec = (nowMs - prev) / 1000;
    return Number.isFinite(sec) && sec > 0 ? sec : 0;
  }

  /**
   * Adds this frame's wall time to the physics clock; returns how many fixed steps to run now.
   * Vsync lock (hysteresis): a frame lasting ~k whole steps runs exactly k steps while the owed time stays inside a
   * +-0.25-step band, instead of the plain floor() count. Without it, rAF timestamp jitter on a panel that is not
   * exactly 60.00 Hz (59.94 Hz) makes the count flicker 0/2/0/2 around every drift crossing (visible double
   * frames); with it the drift is paid back by one single extra or skipped step, and the long-run sim/wall rate stays
   * exactly 1.
   */
  public takePhysicsSteps(frameSec: number): number {
    this.accumulatorSec += frameSec;
    let n = Math.floor(this.accumulatorSec / this.stepSec);
    const k = Math.round(frameSec / this.stepSec);
    if (k >= 1 && n !== k && Math.abs(frameSec - k * this.stepSec) <= this.lockToleranceSec) {
      const rest = this.accumulatorSec - k * this.stepSec;
      if (rest > -this.lockSlackSec && rest < this.stepSec + this.lockSlackSec) n = k;
    }
    if (n <= 0) return 0;
    if (n > this.config.maxStepsPerFrame) {
      this.droppedSimSec += (n - this.config.maxStepsPerFrame) * this.stepSec;
      this.accumulatorSec -= (n - this.config.maxStepsPerFrame) * this.stepSec;
      this.capHits++;
      n = this.config.maxStepsPerFrame;
    }
    this.accumulatorSec -= n * this.stepSec;
    this.totalSteps += n;
    this.winSteps += n;
    return n;
  }

  /** Physics not stepping (paused, read-only replay): owe nothing, so resuming never bursts catch-up steps */
  public holdPhysicsClock(): void {
    this.accumulatorSec = this.stepSec * 0.5;
  }

  /** True when the main canvas may render this frame (render cap) */
  public mainViewDue(nowMs: number): boolean {
    return nowMs >= this.nextMainViewMs - this.mainViewSlackMs;
  }

  public markMainViewRendered(nowMs: number): void {
    // Keep a steady cadence; after a long gap restart it from now instead of rendering a burst
    const next = this.nextMainViewMs + this.mainViewIntervalMs;
    this.nextMainViewMs = next < nowMs ? nowMs + this.mainViewIntervalMs : next;
    this.totalRenders++;
    this.winRenders++;
  }

  /** True (and consumed) when a UI snapshot is due */
  public takeUiTick(nowMs: number): boolean {
    if (nowMs - this.lastUiMs < this.uiIntervalMs) return false;
    this.lastUiMs = nowMs;
    return true;
  }

  /** True (and consumed) when an HTTP bridge state push is due */
  public takeBridgeTick(nowMs: number): boolean {
    if (nowMs - this.lastBridgeMs < this.bridgeIntervalMs) return false;
    this.lastBridgeMs = nowMs;
    return true;
  }

  public getStats(): FramePacerStats {
    const r2 = (v: number) => Math.round(v * 100) / 100;
    return {
      profile: this.config.profile,
      physicsHz: this.config.physicsHz,
      stepMs: r2(this.stepSec * 1000),
      maxStepsPerFrame: this.config.maxStepsPerFrame,
      mainViewHz: this.config.mainViewHz,
      uiHz: this.config.uiHz,
      livePreviews: this.config.livePreviews,
      rafPerSec: r2(this.rates.raf),
      stepsPerSec: r2(this.rates.steps),
      mainViewRendersPerSec: r2(this.rates.renders),
      simWallRatio: Math.round(this.rates.simWall * 1000) / 1000,
      totalSteps: this.totalSteps,
      totalMainViewRenders: this.totalRenders,
      droppedSimSec: Math.round(this.droppedSimSec * 1000) / 1000,
      capHits: this.capHits,
    };
  }
}
