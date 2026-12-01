// Opt-in hardware-realistic sensor profiles for the Recording Proxy (what the PILOT sees; never the physics).
//
//   full                 default: the historical pilot view, byte-identical (this module is not used at all)
//   realistic            what the planned hardware + a standard driver report, plus honest host-side derivations
//   realistic-registers  realistic + emulated Feetech servo registers a custom driver could read (no extra hardware)
//   --extra-sensors      add-ons with a hardware cost: bin-load-cell, bin-beam, fingertip-fsr, tof-vl53l4cd, tof-ideal,
//                        rover-motor-current, hand-supply-current
//
// Models and parameters follow the hardware datasheet and empirical sensor specs documented in proxy/README.md. Every draw comes from named,
// seeded streams (noise seed default = hash(plantSeed, replicate)), so per-episode calibration draws are identical
// across A/B arms of the same (scenario, replicate) and adding an add-on never shifts another sensor's draws.
//
// Inputs (proxy-internal only, never forwarded): the sanitized full proprioception, one wrist readout per tool
// (`GET /api/sim/cameras?ids=wrist&includeDepth=1`: wrist depth PNG + `telemetry` {arm, hand, base, harvest} from the
// same sim frame), the tool's own command result. The pilot view is built field by field (allowlist), then passed
// through stripRealisticFields() as a second fence.

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { decodePngDataUrl } from './png-decode.mjs';

export const SENSOR_PROFILES = ['full', 'realistic', 'realistic-registers'];
export const EXTRA_SENSORS = [
  'bin-load-cell',
  'bin-beam',
  'fingertip-fsr',
  'tof-vl53l4cd',
  'tof-ideal',
  'rover-motor-current',
  'hand-supply-current',
];
export const SENSOR_MODEL_VERSION = 1;

const JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll'];
const FINGERS = ['index', 'middle', 'ring', 'thumb'];
const DEG = Math.PI / 180;

// ---- servo / sensor constants -------------------------------------------------------------------------------
const STS_COUNT_RAD = (2 * Math.PI) / 4096; // STS3215 Present_Position: 12-bit per turn
const STS_JITTER_P = 0.1; // probability of a +-1 count read
const SCS_COUNT_RAD = (300 * DEG) / 1024; // SCS0009: 1024 counts over 300 deg
const SCS_JITTER_P = 0.3;
const FINGER_FLEX_GAIN = 1.45; // AmazingHand.ts: s0/s1 = (flex - 0.5) * 1.45 +- abduct * 0.65
const FINGER_ABDUCT_GAIN = 0.65;
const ARM_GOAL_TOL_RAD = 0.014; // SimEngine.isArmSettled joint tolerance
const ARM_SETTLE_VEL = 0.12; // SimEngine.isArmSettled velocity tolerance (rad/s)
const ARM_STILL_VEL = 0.03; // "position flat" for stoppedShort (rad/s); blocked joints read 0 in the sim
const FINGER_STOP_RAD = 0.14; // AmazingHandControl: >= 8 deg of goal error while not moving
// A finger counts as moving when it changed by more than 3 SCS0009 counts between the tool-end read and the readout
// (one sim frame apart). A finger pressed on a soft berry jitters by up to ~0.006 flex (~2 counts) per frame.
const FINGER_MOVING_FLEX = (3 * ((300 * Math.PI) / 180 / 1024)) / 1.45;
const STS_SPEED_STEP = 50 * (0.088 * DEG); // Present_Speed: 50 steps/s resolution
const STS_CURRENT_STEP_MA = 6.5;

// Wrist depth export (src/cameras/OpticalShaders.ts DEPTH_EXPORT + OpticalCameraRig: wrist near 0.015, vis max 2.5 m)
const WRIST_DEPTH_LOG_NEAR = Math.log2(Math.max(0.015, 0.02) + 0.08);
const WRIST_DEPTH_LOG_FAR = Math.log2(2.5 + 0.08);

const DEFAULT_MANUAL_FOCUS = { wrist: 0.22, mast: 0.75, front: 1.4 };

// ---- config -----------------------------------------------------------------------------------------------------

export function parseExtraSensorsArg(v) {
  if (v === undefined || v === null || v === '' || v === true) return [];
  const list = (Array.isArray(v) ? v : String(v).split(','))
    .map((s) => String(s).trim())
    .filter(Boolean);
  for (const e of list) {
    if (!EXTRA_SENSORS.includes(e)) {
      throw new Error(`Unknown --extra-sensors entry "${e}" (valid: ${EXTRA_SENSORS.join(', ')})`);
    }
  }
  return Array.from(new Set(list)).sort();
}

/**
 * Validated sensor config: { profile, extraSensors, noiseSeed (number|null), tofRoiDiagDeg, handLatencyFloorMs,
 * armLatencyFloorMs, baseLatencyPad }. Throws on invalid combinations.
 */
export function resolveSensorConfig(raw = {}) {
  const profile = raw.profile ?? 'full';
  if (!SENSOR_PROFILES.includes(profile)) {
    throw new Error(`Invalid --sensor-profile "${profile}" (valid: ${SENSOR_PROFILES.join(', ')})`);
  }
  const extraSensors = parseExtraSensorsArg(raw.extraSensors);
  if (profile === 'full' && extraSensors.length > 0) {
    throw new Error('--extra-sensors needs --sensor-profile realistic or realistic-registers (full already exposes every sim channel)');
  }
  if (extraSensors.includes('tof-ideal') && extraSensors.includes('tof-vl53l4cd')) {
    throw new Error('--extra-sensors: tof-ideal and tof-vl53l4cd both replace the wrist ToF; pick one');
  }
  let noiseSeed = null;
  if (raw.noiseSeed !== undefined && raw.noiseSeed !== null && raw.noiseSeed !== '') {
    const n = Number(raw.noiseSeed);
    if (!Number.isFinite(n)) throw new Error(`Invalid --noise-seed "${raw.noiseSeed}"`);
    noiseSeed = Math.trunc(n) >>> 0;
  }
  const tofRoiDiagDeg = raw.tofRoiDiagDeg === undefined ? 27 : Number(raw.tofRoiDiagDeg);
  if (![27, 20, 15].includes(tofRoiDiagDeg)) throw new Error('--tof-roi must be 27, 20 or 15 (VL53L1X diagonal FoV, deg)');
  const handLatencyFloorMs = raw.handLatencyFloorMs === undefined ? 1600 : Math.max(0, Number(raw.handLatencyFloorMs) || 0);
  const armLatencyFloorMs = raw.armLatencyFloorMs === undefined ? 1500 : Math.max(0, Number(raw.armLatencyFloorMs) || 0);
  const baseLatencyPad = raw.baseLatencyPad === undefined ? true : Boolean(raw.baseLatencyPad);
  return { profile, extraSensors, noiseSeed, tofRoiDiagDeg, handLatencyFloorMs, armLatencyFloorMs, baseLatencyPad };
}

/**
 * Wall-clock reply latency floor (ms) for an arm tool under realistic profiles.
 * Pure function of the configured floor and the pilot's own tool arguments (never hidden sim state),
 * so neither an early rigid-stall exit (`isArmSettled`) nor a contact-started Cartesian waypoint line
 * (`move_arm_delta > 2 cm`) leaks contact via reply timing relative to free space.
 */
export function computeArmLatencyFloorMs(toolName, args, armLatencyFloorMs) {
  const baseFloor = Math.max(0, Number(armLatencyFloorMs) || 0);
  if (baseFloor <= 0) return 0;
  if (
    toolName !== 'move_arm_delta' &&
    toolName !== 'move_arm_camera_delta' &&
    toolName !== 'move_arm_ik' &&
    toolName !== 'set_arm_joints'
  ) {
    return 0;
  }
  if (toolName === 'move_arm_delta') {
    const dx = Number.isFinite(Number(args?.dx)) ? Number(args.dx) : 0;
    const dy = Number.isFinite(Number(args?.dy)) ? Number(args.dy) : 0;
    const dz = Number.isFinite(Number(args?.dz)) ? Number(args.dz) : 0;
    const lineM = Math.hypot(dx, dy, dz);
    if (lineM > 0.02) {
      const speed = clip(Number.isFinite(Number(args?.speed)) ? Number(args.speed) : 1.0, 0.15, 1.5);
      const steps = Math.ceil(lineM / 0.015);
      const lineFloor = Math.round((steps * 220) / speed + 450);
      return Math.max(baseFloor, Math.min(3500, lineFloor));
    }
  }
  return baseFloor;
}

// ---- hashing / seeded noise -------------------------------------------------------------------------------------

export function hash32(...parts) {
  return crypto.createHash('sha256').update(parts.map((p) => String(p)).join('|')).digest().readUInt32BE(0);
}

/** Default noise seed of a session: hash(plantSeed, replicate). */
export function defaultNoiseSeed(plantSeed, replicate) {
  return hash32('sensor-noise', Math.round(Number(plantSeed) || 0), Math.round(Number(replicate) || 0));
}

class Rng {
  constructor(seed) {
    this.s = seed >>> 0 || 0x9e3779b9;
    this.spare = null;
  }
  next() {
    // mulberry32
    let t = (this.s = (this.s + 0x6d2b79f5) >>> 0);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  uniform(a, b) {
    return a + (b - a) * this.next();
  }
  normal(mean = 0, sd = 1) {
    if (this.spare !== null) {
      const v = this.spare;
      this.spare = null;
      return mean + sd * v;
    }
    let u = 0;
    while (u <= 1e-12) u = this.next();
    const v = this.next();
    const r = Math.sqrt(-2 * Math.log(u));
    this.spare = r * Math.sin(2 * Math.PI * v);
    return mean + sd * r * Math.cos(2 * Math.PI * v);
  }
  sign() {
    return this.next() < 0.5 ? -1 : 1;
  }
}

function clip(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}
function roundTo(v, step) {
  return Math.round(v / step) * step;
}
function rN(v, dp) {
  const f = 10 ** dp;
  return Number.isFinite(v) ? Math.round(v * f) / f : 0;
}
function wrapPi(a) {
  let x = a;
  while (x > Math.PI) x -= 2 * Math.PI;
  while (x < -Math.PI) x += 2 * Math.PI;
  return x;
}

// ---- engine hash ------------------------------------------------------------------------------------------------

/** sha256 (first 16 hex) over every file under src/, server/ and proxy/ (sorted relative paths + contents). */
export function computeEngineHash(projectRoot, dirs = ['src', 'server', 'proxy']) {
  const h = crypto.createHash('sha256');
  const files = [];
  const walk = (abs, rel) => {
    let ents = [];
    try {
      ents = fs.readdirSync(abs, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of ents) {
      if (e.name.startsWith('.') || e.name === 'node_modules') continue;
      const a = path.join(abs, e.name);
      const r = `${rel}/${e.name}`;
      if (e.isDirectory()) walk(a, r);
      else if (e.isFile()) files.push([r, a]);
    }
  };
  for (const d of dirs) walk(path.join(projectRoot, d), d);
  files.sort((x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0));
  for (const [r, a] of files) {
    h.update(r);
    h.update('\0');
    h.update(fs.readFileSync(a));
    h.update('\0');
  }
  return h.digest('hex').slice(0, 16);
}

// ---- second fence: keys a realistic pilot reply must never carry --------------------------------------------------

export const REALISTIC_FORBIDDEN_KEYS = new Set([
  // contact / collision truth
  'collisionStalled',
  'inRigidContact',
  'contactRole',
  'contactLink',
  'blockedByCollision',
  'armBlockedByCollision',
  'armInRigidContact',
  'armContactRole',
  'armContactLink',
  // contact back-off line fields of an older sim's move_arm_delta / move_arm_camera_delta (its stopReason said whether
  // the touching hand stalled)
  'backOffLine',
  'requestedTargetRobotFrame',
  // hand truth
  'servoLoads',
  'contact',
  'fingerContacts',
  'maxFingerLoad',
  'isHoldingObject',
  'gripSqueezeForceN',
  'contactForceN',
  // arm loads (sim heuristic incl. contact)
  'jointLoads',
  // bin oracle
  'binnedCount',
  'estimatedBinWeightG',
  // autofocus depth
  'effectiveFocusM',
  // sim timing
  'simTimeSec',
  'simTimeStart',
  'simTimeEnd',
  'durationMs',
  'tStartMs',
  'tEndMs',
  'timestampMs',
  'rawWallDurationMs',
  // trace-only
  'truth',
]);

export function stripRealisticFields(val) {
  if (val === null || val === undefined || typeof val !== 'object') return val;
  if (Array.isArray(val)) return val.map(stripRealisticFields);
  const out = {};
  for (const [k, v] of Object.entries(val)) {
    if (REALISTIC_FORBIDDEN_KEYS.has(k)) continue;
    out[k] = stripRealisticFields(v);
  }
  return out;
}

// ---- wrist ToF cone over the depth map ---------------------------------------------------------------------------

function distortUv(u, v, k1, aspect) {
  // == OpticalShaders.ts applyLensDistortion (output pixel -> source pinhole uv)
  const cx = u * 2 - 1;
  const cy = v * 2 - 1;
  const mx = cx * aspect;
  const r2 = (mx * mx + cy * cy) / (aspect * aspect + 1);
  const kEff = -k1 * 1.45;
  const k2 = kEff * 0.25;
  const factor = 1 + kEff * r2 + k2 * r2 * r2;
  const cornerFactor = 1 + kEff + k2;
  const zoom = 1 / Math.max(1, cornerFactor);
  return [(cx * factor * zoom) * 0.5 + 0.5, (cy * factor * zoom) * 0.5 + 0.5];
}

/**
 * Photon-weighted ToF return over a square ROI of a decoded wrist depth PNG. Returns
 * { meanM, spreadM, coverage, pixels } or { meanM: null, ... } when nothing in range returned.
 * halfAxisDeg: ROI half angle per image axis; sigmaDeg: illumination roll-off; maxRangeM: no return beyond.
 */
export function tofConeFromDepth(img, { vfovDeg, k1 = -0.1, halfAxisDeg, sigmaDeg, maxRangeM }) {
  const { width: w, height: h, channels: ch, data } = img;
  const aspect = w / h;
  const tanV = Math.tan((vfovDeg * DEG) / 2);
  const tanH = tanV * aspect;
  const tanRoi = Math.tan(halfAxisDeg * DEG);
  const sig2 = 2 * (sigmaDeg * DEG) ** 2;
  // Pixel box generously around the ROI (distortion is mild at the centre)
  const halfPxX = Math.min(w / 2, Math.ceil((tanRoi / tanH) * (w / 2) * 1.35) + 2);
  const halfPxY = Math.min(h / 2, Math.ceil((tanRoi / tanV) * (h / 2) * 1.35) + 2);
  const x0 = Math.max(0, Math.floor(w / 2 - halfPxX));
  const x1 = Math.min(w - 1, Math.ceil(w / 2 + halfPxX));
  const y0 = Math.max(0, Math.floor(h / 2 - halfPxY));
  const y1 = Math.min(h - 1, Math.ceil(h / 2 + halfPxY));
  const span = WRIST_DEPTH_LOG_FAR - WRIST_DEPTH_LOG_NEAR;
  let illumTotal = 0;
  let illumInRange = 0;
  let sw = 0;
  let swr = 0;
  let swr2 = 0;
  let pixels = 0;
  for (let py = y0; py <= y1; py++) {
    const v = (py + 0.5) / h;
    for (let px = x0; px <= x1; px++) {
      const u = (px + 0.5) / w;
      const [su, sv] = distortUv(u, v, k1, aspect);
      if (su < 0 || su > 1 || sv < 0 || sv > 1) continue;
      const tx = (2 * su - 1) * tanH;
      const ty = (2 * sv - 1) * tanV;
      if (Math.abs(tx) > tanRoi || Math.abs(ty) > tanRoi) continue;
      pixels++;
      const t2 = tx * tx + ty * ty;
      const theta = Math.atan(Math.sqrt(t2));
      const illum = Math.exp(-(theta * theta) / sig2);
      illumTotal += illum;
      const val = data[(py * w + px) * ch] / 255;
      if (val <= 0) continue; // >= 2.5 m, sky or outside the lens circle: no return
      const z = 2 ** (WRIST_DEPTH_LOG_NEAR + (1 - val) * span) - 0.08;
      const r = z * Math.sqrt(1 + t2);
      if (r > maxRangeM) continue;
      illumInRange += illum;
      const wgt = illum / Math.max(r, 0.01) ** 2;
      sw += wgt;
      swr += wgt * r;
      swr2 += wgt * r * r;
    }
  }
  const coverage = illumTotal > 0 ? illumInRange / illumTotal : 0;
  if (sw <= 0) return { meanM: null, spreadM: null, coverage, pixels };
  const meanM = swr / sw;
  const spreadM = Math.sqrt(Math.max(0, swr2 / sw - meanM * meanM));
  return { meanM, spreadM, coverage, pixels };
}

// ---- the per-session sensor model -------------------------------------------------------------------------------

/**
 * One recording session's sensor state (calibration draws, odometry integrator, bin model, overload timers).
 * @param {object} o { config, noiseSeed, replicate, plantSeed, weather, platform, wristK1 }
 */
export class SensorSession {
  constructor(o) {
    this.config = o.config;
    this.extras = new Set(o.config.extraSensors);
    this.registers = o.config.profile === 'realistic-registers';
    this.noiseSeed = o.noiseSeed >>> 0;
    this.weather = o.weather;
    this.platform = o.platform === 'rover' ? 'rover' : 'quadruped';
    this.wristK1 = Number.isFinite(o.wristK1) ? o.wristK1 : -0.1;
    this.streams = new Map();
    const cal = (name) => this.stream(`cal.${name}`);
    const tofCal = cal('tof');
    const tof4Cal = cal('tof4cd');
    const eeCal = cal('eeoffset');
    const imuCal = cal('imu');
    const odoCal = cal('odo');
    const fsrCal = cal('fsr');
    const binCal = cal('bin');
    const preCal = cal('handpreload');
    this.cal = {
      tofBiasM: clip(tofCal.normal(0, 0.007), -0.02, 0.02),
      tof4cdBiasM: clip(tof4Cal.normal(0, 0.003), -0.007, 0.007),
      eeOffsetErr: {
        forwardM: clip(eeCal.normal(0, 0.002), -0.005, 0.005),
        rightM: clip(eeCal.normal(0, 0.002), -0.005, 0.005),
        upM: clip(eeCal.normal(0, 0.002), -0.005, 0.005),
      },
      imuPitchBiasRad: imuCal.normal(0, 1 * DEG),
      imuRollBiasRad: imuCal.normal(0, 1 * DEG),
      yawDriftSign: imuCal.sign(),
      odoScaleErr: odoCal.normal(0, this.platform === 'rover' ? 0.03 : 0.05),
      fsrGainErr: FINGERS.map(() => fsrCal.normal(0, 0.2)),
      binCreepSign: binCal.sign(),
      handPreloadPermille: FINGERS.map(() => [preCal.uniform(-900, 900), preCal.uniform(-900, 900)]),
    };
    this.odo = null; // set by init()
    this.bin = { lastTrueCount: 0, massesG: [], lastChangeSimSec: -Infinity, beamBreaks: 0 };
    this.manualFocus = { ...DEFAULT_MANUAL_FOCUS };
    this.overload = { arm: {}, hand: {} };
    this.armTempC = Object.fromEntries(JOINTS.map((j) => [j, 27]));
    this.lastRead = null;
    this.lastMove = null;
    this.reads = 0;
  }

  stream(name) {
    let s = this.streams.get(name);
    if (!s) {
      s = new Rng(hash32(this.noiseSeed, name));
      this.streams.set(name, s);
    }
    return s;
  }

  /** Session-start reading: odometry origin, bin tare, manual focus values. */
  init({ proprio, simSec }) {
    const p = proprio.base.odometryPos;
    this.odo = {
      lastX: p[0],
      lastZ: p[2],
      lastYaw: proprio.base.yawRad,
      estX: 0,
      estZ: 0,
      estYaw: 0,
      lastSimSec: simSec,
    };
    this.bin.lastTrueCount = proprio.harvestBin.binnedCount;
    for (const cid of ['wrist', 'mast', 'front']) {
      const c = proprio.cameras[cid];
      if (c && !c.autofocus && Number.isFinite(c.focusDistanceM)) this.manualFocus[cid] = c.focusDistanceM;
    }
  }

  /** A tool's args that change what the host knows (manual focus commands). */
  noteCommand(tool, args) {
    if (tool === 'set_camera_optics' && args && Number.isFinite(Number(args.focusDistanceM))) {
      const cam = String(args.camera ?? '');
      if (cam in this.manualFocus) this.manualFocus[cam] = clip(Number(args.focusDistanceM), 0.06, 8.0);
    }
    if (['move_arm_camera_delta', 'move_arm_delta', 'move_arm_ik', 'set_arm_joints'].includes(tool)) {
      this.overload.arm = {}; // a new goal clears the overload status
    }
    if (tool === 'set_hand_grasp' || tool === 'set_hand_fingers') this.overload.hand = {};
  }

  // -- arm --------------------------------------------------------------------------------------------------------
  readArm(proprio, tele) {
    const rng = this.stream('read.joints');
    const tj = tele?.arm?.joints;
    const jointsRad = {};
    const jointGoalRad = {};
    const jointErrorRad = {};
    const counts = {};
    let allSettleStill = true;
    let allFlat = true;
    let atGoal = true;
    for (const j of JOINTS) {
      const actual = Number.isFinite(tj?.[j]?.actual) ? tj[j].actual : proprio.arm.jointsRad[j];
      const target = Number.isFinite(tj?.[j]?.target) ? tj[j].target : actual;
      const vel = Number.isFinite(tj?.[j]?.velocity) ? tj[j].velocity : 0;
      let c = Math.round(actual / STS_COUNT_RAD);
      if (rng.next() < STS_JITTER_P) c += rng.sign();
      const g = Math.round(target / STS_COUNT_RAD);
      counts[j] = { present: c, goal: g, vel };
      jointsRad[j] = rN(c * STS_COUNT_RAD, 5);
      jointGoalRad[j] = rN(g * STS_COUNT_RAD, 5);
      jointErrorRad[j] = rN((g - c) * STS_COUNT_RAD, 5);
      if (Math.abs((g - c) * STS_COUNT_RAD) > ARM_GOAL_TOL_RAD) atGoal = false;
      if (Math.abs(vel) > ARM_SETTLE_VEL) allSettleStill = false;
      if (Math.abs(vel) > ARM_STILL_VEL) allFlat = false;
    }
    const trackingErrorM = rN(proprio.arm.trackingErrorM, 3);
    const hasTarget = Array.isArray(proprio.arm.targetPosRobotFrame);
    const tol = Math.max(0.01, proprio.arm.ikErrorM + 0.006);
    const trackOk = !hasTarget || !proprio.arm.ikReachable || proprio.arm.trackingErrorM <= tol;
    const isSettled = allSettleStill && atGoal && trackOk;
    const stoppedShort = !isSettled && allFlat;
    const off = proprio.arm.eeOffsetInWristCam;
    const e = this.cal.eeOffsetErr;
    return {
      counts,
      arm: {
        jointsRad,
        jointGoalRad,
        jointErrorRad,
        eePosRobotFrame: proprio.arm.eePosRobotFrame,
        targetPosRobotFrame: proprio.arm.targetPosRobotFrame,
        eePitchRad: proprio.arm.eePitchRad,
        eeRollRad: proprio.arm.eeRollRad,
        wristCamAxesRobotFrame: proprio.arm.wristCamAxesRobotFrame,
        eeOffsetInWristCam: {
          forwardM: rN(off.forwardM + e.forwardM, 4),
          rightM: rN(off.rightM + e.rightM, 4),
          upM: rN(off.upM + e.upM, 4),
        },
        ikReachable: proprio.arm.ikReachable,
        ikErrorM: proprio.arm.ikErrorM,
        trackingErrorM,
        isSettled,
        stoppedShort,
        wristLedOn: proprio.arm.wristLedOn,
      },
    };
  }

  // -- hand -------------------------------------------------------------------------------------------------------
  readHand(proprio, tele, toolEndProprio) {
    const rng = this.stream('read.fingers');
    const tf = tele?.hand?.fingers;
    const fingers = {};
    const servoErr = {};
    const motion = {};
    for (const f of FINGERS) {
      const flexT = Number.isFinite(tf?.[f]?.flex) ? tf[f].flex : proprio.hand.fingers[f].flex;
      const abdT = Number.isFinite(tf?.[f]?.abduct) ? tf[f].abduct : proprio.hand.fingers[f].abduct;
      const gFlex = Number.isFinite(tf?.[f]?.targetFlex) ? tf[f].targetFlex : flexT;
      const gAbd = Number.isFinite(tf?.[f]?.targetAbduct) ? tf[f].targetAbduct : abdT;
      const toServo = (fl, ab) => [
        (fl - 0.5) * FINGER_FLEX_GAIN + ab * FINGER_ABDUCT_GAIN,
        (fl - 0.5) * FINGER_FLEX_GAIN - ab * FINGER_ABDUCT_GAIN,
      ];
      const [s0, s1] = toServo(flexT, abdT);
      const [g0, g1] = toServo(gFlex, gAbd);
      let c0 = Math.round(s0 / SCS_COUNT_RAD);
      let c1 = Math.round(s1 / SCS_COUNT_RAD);
      if (rng.next() < SCS_JITTER_P) c0 += rng.sign();
      if (rng.next() < SCS_JITTER_P) c1 += rng.sign();
      const gc0 = Math.round(g0 / SCS_COUNT_RAD);
      const gc1 = Math.round(g1 / SCS_COUNT_RAD);
      const fromServo = (a, b) => [
        (a + b) / (2 * FINGER_FLEX_GAIN) + 0.5,
        (a - b) / (2 * FINGER_ABDUCT_GAIN),
      ];
      const [flex, abduct] = fromServo(c0 * SCS_COUNT_RAD, c1 * SCS_COUNT_RAD);
      const [goalFlex, goalAbduct] = fromServo(gc0 * SCS_COUNT_RAD, gc1 * SCS_COUNT_RAD);
      const e0 = (gc0 - c0) * SCS_COUNT_RAD;
      const e1 = (gc1 - c1) * SCS_COUNT_RAD;
      // Moving: the finger changed between the tool-end read and this read (two servo polls of the same tool)
      const endFlex = toolEndProprio?.hand?.fingers?.[f]?.flex;
      const dFlex = Number.isFinite(endFlex) ? flexT - endFlex : null;
      const moving = dFlex !== null && Math.abs(dFlex) > FINGER_MOVING_FLEX;
      motion[f] = { dFlex: dFlex === null ? null : rN(dFlex, 4), goalErrRad: rN(Math.max(Math.abs((g0 - s0)), Math.abs(g1 - s1)), 4) };
      const stoppedShort = (Math.abs(e0) >= FINGER_STOP_RAD || Math.abs(e1) >= FINGER_STOP_RAD) && !moving;
      servoErr[f] = { e0c: gc0 - c0, e1c: gc1 - c1 };
      fingers[f] = {
        flex: rN(flex, 4),
        abduct: rN(abduct, 4),
        goalFlex: rN(goalFlex, 4),
        goalAbduct: rN(goalAbduct, 4),
        flexError: rN(goalFlex - flex, 4),
        stoppedShort,
      };
    }
    return { fingers, servoErr, motion };
  }

  // -- wrist ToF --------------------------------------------------------------------------------------------------
  /** ToF ROI half angle per image axis (deg) of the configured sensor */
  tofHalfAxisDeg() {
    const diag = this.extras.has('tof-vl53l4cd') ? 18 : this.config.tofRoiDiagDeg;
    return Math.atan(Math.tan((diag / 2) * DEG) / Math.SQRT2) / DEG;
  }

  /**
   * Minimum vertical FOV (deg) of the depth map the ToF cone needs (its pixel box, 1.35x the ROI, plus the lens'
   * barrel-distortion crop): the sensor is fixed to the wrist and does not zoom with the camera, so the readout asks
   * the sim for a depth map at least this wide (a zoomed-in camera used to clip the ROI, review)
   */
  tofDepthMinVfovDeg() {
    return Math.ceil((2 * Math.atan(1.7 * Math.tan(this.tofHalfAxisDeg() * DEG))) / DEG);
  }

  readTof(proprio, depthImg) {
    if (this.extras.has('tof-ideal')) {
      const v = proprio.wristRangefinderM;
      return v === null || v === undefined ? { m: null, status: 'signalFail' } : { m: v, status: 'valid' };
    }
    const rng = this.stream('read.tof');
    const l4 = this.extras.has('tof-vl53l4cd');
    const diag = l4 ? 18 : this.config.tofRoiDiagDeg;
    const halfAxisDeg = this.tofHalfAxisDeg();
    const sigmaDeg = 6.75 * (diag / 27);
    const maxRangeM = l4 ? 0.55 : 1.3;
    if (!depthImg) return { m: null, status: 'signalFail' };
    const cone = tofConeFromDepth(depthImg, {
      // The FOV the depth map was rendered with (>= tofDepthMinVfovDeg even when the camera is zoomed in)
      vfovDeg: Number.isFinite(depthImg.vfovDeg) ? depthImg.vfovDeg : proprio.cameras.wrist.fovDeg,
      k1: this.wristK1,
      halfAxisDeg,
      sigmaDeg,
      maxRangeM,
    });
    if (cone.meanM === null || cone.coverage < 0.2) return { m: null, status: 'signalFail', cone };
    let d = cone.meanM + (l4 ? this.cal.tof4cdBiasM : this.cal.tofBiasM);
    d += rng.normal(0, 0.001 + (l4 ? 0.003 : 0.005) * cone.meanM);
    if (this.weather === 'midday_sun' && d > 0.3 && rng.next() < 0.3) return { m: null, status: 'signalFail', cone };
    let status = 'valid';
    if (!l4 && d < 0.04) {
      status = 'minRangeClipped';
      d = Math.max(0, d + rng.normal(0, 0.01));
    } else if (cone.spreadM > 0.04) {
      status = 'sigmaFail';
    }
    if (d > maxRangeM) return { m: null, status: 'signalFail', cone };
    return { m: rN(Math.max(0, d), 3), status, cone };
  }

  // -- base odometry + IMU -----------------------------------------------------------------------------------------
  readBase(proprio, ctx) {
    const rng = this.stream('read.odo');
    const imu = this.stream('read.imu');
    const b = proprio.base;
    const o = this.odo;
    const x = b.odometryPos[0];
    const z = b.odometryPos[2];
    const yaw = b.yawRad;
    const dxW = x - o.lastX;
    const dzW = z - o.lastZ;
    const dYaw = wrapPi(yaw - o.lastYaw);
    const yawMid = o.lastYaw + dYaw / 2;
    const c = Math.cos(yawMid);
    const s = Math.sin(yawMid);
    // world delta -> body frame (inverse of SimEngine.robotBaseToWorld)
    let lx = c * dxW - s * dzW;
    let lz = s * dxW + c * dzW;
    let dYawO = dYaw;
    const ds = Math.hypot(lx, lz);
    const isMoveBase = ctx.tool === 'move_base' && ctx.ok;
    let moveSec = 0;
    if (isMoveBase) {
      const a = ctx.args || {};
      const dur = clip(Number.isFinite(Number(a.durationMs)) ? Number(a.durationMs) : 600, 100, 3000) / 1000;
      moveSec = dur;
      // Base held by an obstacle (true pose stopped while commanded): wheels slip / legs step, the odometry still
      // advances a fraction of the commanded remainder. No flag reaches the pilot.
      if (ctx.toolRes?.blockedByCollision) {
        const vx = Number(a.vx) || 0;
        const vy = this.platform === 'rover' ? 0 : Number(a.vy) || 0;
        const wr = Number(a.yawRate) || 0;
        const cmdLx = vy * dur;
        const cmdLz = -vx * dur;
        const cmdS = Math.hypot(cmdLx, cmdLz);
        const slip = this.platform === 'rover' ? rng.uniform(0.5, 1.0) : rng.uniform(0.3, 1.0);
        if (cmdS > 1e-6) {
          const rem = Math.max(0, 1 - ds / cmdS);
          lx += slip * rem * cmdLx;
          lz += slip * rem * cmdLz;
        }
        const cmdYaw = wr * dur;
        if (Math.abs(cmdYaw) > Math.abs(dYaw)) dYawO += slip * (Math.abs(cmdYaw) - Math.abs(dYaw)) * Math.sign(cmdYaw);
      }
      this.lastMove = { blocked: Boolean(ctx.toolRes?.blockedByCollision), args: ctx.args || {}, trueS: ds, dur };
    }
    const moved = isMoveBase || ds > 0.0005 || Math.abs(dYaw) > 0.0005;
    if (moved) {
      const sOdo = Math.hypot(lx, lz);
      const scale = 1 + this.cal.odoScaleErr;
      lx = lx * scale + rng.normal(0, 0.01 * sOdo) + (this.platform === 'quadruped' ? rng.normal(0, 0.02 * sOdo) : 0);
      lz = lz * scale + rng.normal(0, 0.01 * sOdo);
      const drift = this.cal.yawDriftSign * ((0.5 * DEG) / 60) * moveSec;
      const yawNoise = rng.normal(0, 0.2 * DEG);
      const dPsi = dYawO + drift + yawNoise;
      const psiMid = o.estYaw + dPsi / 2;
      const cc = Math.cos(psiMid);
      const ss = Math.sin(psiMid);
      o.estX += lx * cc + lz * ss;
      o.estZ += -lx * ss + lz * cc;
      o.estYaw = wrapPi(o.estYaw + dPsi);
    }
    o.lastX = x;
    o.lastZ = z;
    o.lastYaw = yaw;
    const base = {
      mode: b.mode,
      odometryPos: [rN(roundTo(o.estX, 0.01), 2), 0, rN(roundTo(o.estZ, 0.01), 2)],
      yawRad: rN(o.estYaw, 4),
      bodyHeightM: rN(this.platform === 'quadruped' ? b.bodyHeightM + imu.normal(0, 0.005) : b.bodyHeightM, 4),
      bodyPitchRad: rN(b.bodyPitchRad + this.cal.imuPitchBiasRad + imu.normal(0, 0.3 * DEG), 4),
      bodyRollRad: rN(b.bodyRollRad + this.cal.imuRollBiasRad + imu.normal(0, 0.3 * DEG), 4),
      isMoving: b.isMoving,
    };
    return base;
  }

  // -- add-ons ----------------------------------------------------------------------------------------------------
  readBinAddons(proprio, simSec) {
    const out = {};
    const trueCount = proprio.harvestBin.binnedCount;
    const delta = trueCount - this.bin.lastTrueCount;
    if (delta > 0) {
      const mass = this.stream('read.binmass');
      const beam = this.stream('read.binbeam');
      for (let i = 0; i < delta; i++) {
        this.bin.massesG.push(clip(mass.normal(4.6, 0.9), 2.7, 6.3));
        if (i === 0 || beam.next() >= 0.02) this.bin.beamBreaks += 1;
      }
      this.bin.lastChangeSimSec = simSec;
    }
    if (trueCount !== this.bin.lastTrueCount) this.bin.lastTrueCount = trueCount;
    if (this.extras.has('bin-load-cell')) {
      const rng = this.stream('read.bin');
      const W = this.bin.massesG.reduce((a, m) => a + m, 0);
      const tilt = Math.cos(proprio.base.bodyPitchRad) * Math.cos(proprio.base.bodyRollRad);
      const sinceChange = simSec - this.bin.lastChangeSimSec;
      const creep = this.cal.binCreepSign * W * 0.001 * clip(Number.isFinite(sinceChange) ? sinceChange / 180 : 1, 0, 1);
      const reading = W * tilt + creep + rng.normal(0, 1.25) + rng.uniform(-2.5, 2.5);
      out.binWeightG = rN(roundTo(reading, 0.1), 1);
      out.binWeightStable = !proprio.base.isMoving && !(sinceChange < 1.0);
    }
    if (this.extras.has('bin-beam')) out.binBeamBreaks = this.bin.beamBreaks;
    return out;
  }

  readFsr(tele, proprio) {
    const rng = this.stream('read.fsr');
    const out = {};
    for (let i = 0; i < FINGERS.length; i++) {
      const f = FINGERS[i];
      const F = Math.max(0, Number(tele?.hand?.fingers?.[f]?.contactForceN) || 0);
      let r = F * (1 + this.cal.fsrGainErr[i]) + rng.normal(0, 0.05 * F);
      r = clip(roundTo(r, 0.05), 0, 10);
      const contact = r >= 0.3;
      out[f] = { tipForceN: contact ? rN(r, 2) : 0, tipContact: contact };
    }
    void proprio;
    return out;
  }

  fingerDuty(errCounts, compliance) {
    // SCS0009 P control: duty ~ P * |error| (40 per mille per count), capped at the torque limit that realizes the
    // commanded compliance (Max_Torque, addr 16; the sim's finger force cushion): 1 - 0.75 * compliance (est.)
    const torqueLimit = 1 - 0.75 * clip(compliance, 0, 1);
    return Math.min(torqueLimit, (40 * Math.abs(errCounts)) / 1000);
  }

  readHandSupply(proprio, servoErr) {
    const rng = this.stream('read.handcurrent');
    let ma = 25; // controller board
    for (const f of FINGERS) {
      const e = servoErr[f];
      ma += 12 + 650 * this.fingerDuty(e.e0c, proprio.hand.compliance);
      ma += 12 + 650 * this.fingerDuty(e.e1c, proprio.hand.compliance);
    }
    ma += rng.normal(0, 3);
    return rN(roundTo(Math.max(0, ma), 0.8), 1);
  }

  readRoverCurrent(proprio) {
    if (this.platform !== 'rover') return null;
    const rng = this.stream('read.rovercurrent');
    const motorCurrentMa = [0, 0, 0, 0].map(() => (proprio.base.isMoving ? 250 : 0) + Math.max(0, rng.normal(0, 8)));
    let lastMovePeakCurrentMa = [0, 0, 0, 0];
    let wheelStall = false;
    if (this.lastMove) {
      const a = this.lastMove.args;
      const vx = Math.abs(Number(a.vx) || 0);
      const wr = Math.abs(Number(a.yawRate) || 0);
      const cmdS = vx * this.lastMove.dur;
      const free = 180 + 520 * (vx / 0.55) + 200 * (wr / 0.9);
      const remSec = cmdS > 1e-6 ? Math.max(0, 1 - this.lastMove.trueS / cmdS) * this.lastMove.dur : 0;
      const stalled = this.lastMove.blocked && remSec >= 0.3;
      lastMovePeakCurrentMa = [0, 0, 0, 0].map(() => (vx > 0 || wr > 0 ? (stalled ? rng.uniform(1500, 2200) : free + rng.normal(0, 30)) : 0));
      wheelStall = stalled;
    }
    const q = (v) => (rng.next() < 0.02 ? 0 : rN(roundTo(Math.max(0, v), 10), 0)); // occasional 0 readings
    return { motorCurrentMa: motorCurrentMa.map(q), lastMovePeakCurrentMa: lastMovePeakCurrentMa.map(q), wheelStall };
  }

  readArmRegisters(armCounts, proprio, simSec) {
    const rng = this.stream('read.regs.arm');
    const servos = {};
    for (const j of JOINTS) {
      const c = armCounts[j];
      const q = c.present * STS_COUNT_RAD;
      const grav =
        j === 'shoulder_lift'
          ? 0.22 + 0.16 * Math.abs(Math.sin(q))
          : j === 'elbow_flex'
            ? 0.16 + 0.12 * Math.abs(Math.cos(q))
            : j === 'wrist_flex'
              ? 0.07
              : 0;
      const e = c.goal - c.present;
      // k * P * e_counts (P = 16 as LeRobot writes, k = 4 per mille per P-unit per count) + gravity bias + noise
      const load = clip(4 * 16 * e + 1000 * grav + rng.normal(0, 15), -1000, 1000);
      const loadPermille = Math.round(load);
      const vel = c.vel;
      const currentMa = rN(roundTo(Math.abs(0.8 * loadPermille) * Math.max(0, 1 - Math.abs(vel) / 4.7) + Math.abs(rng.normal(0, 2)), STS_CURRENT_STEP_MA), 1);
      const ov = this.overload.arm[j] ?? { since: null, on: false };
      if (Math.abs(loadPermille) >= 800) {
        if (ov.since === null) ov.since = simSec;
        if (simSec - ov.since >= 2.0) ov.on = true;
      } else if (!ov.on) {
        ov.since = null;
      }
      this.overload.arm[j] = ov;
      const prevT = this.armTempC[j];
      const dt = this.lastRead ? Math.max(0, simSec - this.lastRead.simSec) : 0;
      const targetT = 27 + 12 * (Math.abs(loadPermille) / 1000);
      const T = prevT + (targetT - prevT) * (1 - Math.exp(-dt / 90));
      this.armTempC[j] = T;
      servos[j] = {
        loadPermille,
        currentMa,
        speedRadS: rN(roundTo(vel, STS_SPEED_STEP), 4),
        temperatureC: Math.round(T),
        voltageV: 0,
        overload: ov.on,
      };
    }
    const totalLoad = JOINTS.reduce((a, j) => a + Math.abs(servos[j].loadPermille), 0);
    const v = rN(roundTo(7.4 - 0.3 * (totalLoad / 5000) + rng.normal(0, 0.03), 0.1), 1);
    for (const j of JOINTS) servos[j].voltageV = v;
    void proprio;
    return servos;
  }

  readHandRegisters(servoErr, proprio, simSec) {
    const rng = this.stream('read.regs.hand');
    const out = {};
    for (let i = 0; i < FINGERS.length; i++) {
      const f = FINGERS[i];
      const errs = [servoErr[f].e0c, servoErr[f].e1c];
      out[f] = errs.map((e, k) => {
        // Reading = effort (signed duty) + per-servo mechanical preload offset + noise; the overload bit follows the
        // effort only (an idle hand with a large preload reading does not trip it)
        const effort = Math.sign(e) * this.fingerDuty(e, proprio.hand.compliance) * 1000;
        const load = Math.round(clip(effort + this.cal.handPreloadPermille[i][k] + rng.normal(0, 20), -1000, 1000));
        const key = `${f}.${k}`;
        const ov = this.overload.hand[key] ?? { since: null, on: false };
        if (Math.abs(effort) >= 800) {
          if (ov.since === null) ov.since = simSec;
          if (simSec - ov.since >= 2.0) ov.on = true;
        } else if (!ov.on) {
          ov.since = null;
        }
        this.overload.hand[key] = ov;
        return { loadPermille: load, overload: ov.on };
      });
    }
    return out;
  }

  /**
   * Builds the pilot view of one reading.
   * @param {object} r { proprio (sanitized full view at the readout), tele (readout telemetry or null),
   *   depthImg (decoded wrist depth PNG or null), toolEndProprio (sanitized view at tool end), simSec,
   *   tool, args, toolRes (raw sim command result), ok }
   * @returns {{ proprioception: object, rangefinder: {m, status}, fingerStoppedShort, fingerFlexError, armStoppedShort, base, bin }}
   */
  read(r) {
    this.reads++;
    const { proprio, tele, depthImg, toolEndProprio, simSec } = r;
    const armR = this.readArm(proprio, tele);
    const handR = this.readHand(proprio, tele, toolEndProprio);
    const tof = this.readTof(proprio, depthImg);
    const base = this.readBase(proprio, { tool: r.tool, args: r.args, toolRes: r.toolRes, ok: r.ok });
    const binAdd = this.readBinAddons(proprio, simSec);
    const fsr = this.extras.has('fingertip-fsr') ? this.readFsr(tele, proprio) : null;
    const cameras = {};
    for (const cid of ['wrist', 'mast', 'front']) {
      const c = proprio.cameras[cid];
      cameras[cid] = {
        fStop: c.fStop,
        focusDistanceM: c.autofocus ? rN(this.manualFocus[cid], 3) : c.focusDistanceM,
        autofocus: c.autofocus,
        fovDeg: c.fovDeg,
        focalLengthMm: c.focalLengthMm,
        exposureEv: c.exposureEv,
      };
    }
    const fingers = {};
    for (const f of FINGERS) {
      fingers[f] = { ...handR.fingers[f], ...(fsr ? fsr[f] : {}) };
    }
    if (this.registers) {
      const regs = this.readHandRegisters(handR.servoErr, proprio, simSec);
      for (const f of FINGERS) fingers[f].servos = regs[f];
    }
    const hand = {
      preset: proprio.hand.preset,
      compliance: proprio.hand.compliance,
      fingers,
      ...(this.extras.has('hand-supply-current') ? { supplyCurrentMa: this.readHandSupply(proprio, handR.servoErr) } : {}),
    };
    const arm = { ...armR.arm };
    if (this.registers) arm.servos = this.readArmRegisters(armR.counts, proprio, simSec);
    if (this.extras.has('rover-motor-current')) {
      const rc = this.readRoverCurrent(proprio);
      if (rc) Object.assign(base, rc);
    }
    const harvestBin = { dropTargetRobotFrame: proprio.harvestBin.dropTargetRobotFrame, ...binAdd };
    const proprioception = {
      wristRangefinderM: tof.m,
      wristRangefinderStatus: tof.status,
      arm,
      hand,
      base,
      harvestBin,
      cameras,
    };
    this.lastRead = { simSec };
    const fingerStoppedShort = {};
    const fingerFlexError = {};
    for (const f of FINGERS) {
      fingerStoppedShort[f] = handR.fingers[f].stoppedShort;
      fingerFlexError[f] = handR.fingers[f].flexError;
    }
    return {
      proprioception: stripRealisticFields(proprioception),
      rangefinder: { m: tof.m, status: tof.status },
      tofCone: tof.cone ? { meanM: tof.cone.meanM, spreadM: tof.cone.spreadM, coverage: tof.cone.coverage } : null,
      fingerStoppedShort,
      fingerFlexError,
      armStoppedShort: arm.stoppedShort,
      fingerMotion: handR.motion,
      readoutDtSec: toolEndProprio && Number.isFinite(toolEndProprio.simTimeSec) ? rN(simSec - toolEndProprio.simTimeSec, 4) : null,
    };
  }

  /** The pilot resultSummary of a tool (same key set every call of that tool, independent of hidden state). */
  summarize(tool, ok, view, ctx) {
    if (!ok) return { error: ctx.errorMsg };
    const p = view.proprioception;
    const rf = { wristRangefinderM: p.wristRangefinderM, wristRangefinderStatus: p.wristRangefinderStatus };
    switch (tool) {
      case 'observe':
        return { camerasCaptured: ctx.camerasCaptured, cameraMeta: ctx.cameraMeta, ...rf };
      case 'move_arm_camera_delta':
      case 'move_arm_delta':
      case 'move_arm_ik':
        return {
          reachable: ctx.reachable,
          ikErrorM: ctx.ikErrorM,
          isSettled: p.arm.isSettled,
          stoppedShort: p.arm.stoppedShort,
          trackingErrorM: p.arm.trackingErrorM,
          jointErrorRad: p.arm.jointErrorRad,
          targetPosRobotFrame: p.arm.targetPosRobotFrame,
          eePosRobotFrame: p.arm.eePosRobotFrame,
          ...rf,
        };
      case 'set_arm_joints':
        return {
          jointsRad: p.arm.jointsRad,
          jointGoalRad: p.arm.jointGoalRad,
          jointErrorRad: p.arm.jointErrorRad,
          isSettled: p.arm.isSettled,
          stoppedShort: p.arm.stoppedShort,
          trackingErrorM: p.arm.trackingErrorM,
          eePosRobotFrame: p.arm.eePosRobotFrame,
        };
      case 'set_hand_grasp':
      case 'set_hand_fingers': {
        const out = {
          preset: p.hand.preset,
          compliance: p.hand.compliance,
          fingerStoppedShort: view.fingerStoppedShort,
          fingerFlexError: view.fingerFlexError,
          armStoppedShort: view.armStoppedShort,
        };
        if (this.extras.has('fingertip-fsr')) {
          out.fingerTipContact = Object.fromEntries(FINGERS.map((f) => [f, p.hand.fingers[f].tipContact]));
        }
        if (this.extras.has('bin-load-cell')) {
          out.binWeightG = p.harvestBin.binWeightG;
          out.binWeightStable = p.harvestBin.binWeightStable;
        }
        if (this.extras.has('bin-beam')) out.binBeamBreaks = p.harvestBin.binBeamBreaks;
        return out;
      }
      case 'move_base': {
        const out = {
          mode: p.base.mode,
          odometryPos: p.base.odometryPos,
          yawRad: p.base.yawRad,
          bodyHeightM: p.base.bodyHeightM,
          bodyPitchRad: p.base.bodyPitchRad,
          ...(ctx.note ? { note: ctx.note } : {}),
        };
        if (p.base.lastMovePeakCurrentMa) {
          out.lastMovePeakCurrentMa = p.base.lastMovePeakCurrentMa;
          out.wheelStall = p.base.wheelStall;
        }
        if (this.extras.has('bin-load-cell')) {
          out.binWeightG = p.harvestBin.binWeightG;
          out.binWeightStable = p.harvestBin.binWeightStable;
        }
        if (this.extras.has('bin-beam')) out.binBeamBreaks = p.harvestBin.binBeamBreaks;
        return out;
      }
      case 'set_camera_optics': {
        // The clamp warnings are a pure function of the request and the fixed optics limits (a driver knows them).
        // Only the autofocus note is reworded: in this profile optics.focusDistanceM is the stored manual value.
        const warnings = Array.isArray(ctx.warnings)
          ? ctx.warnings.map((w) =>
              String(w).replace(
                /optics\.focusDistanceM shows the autofocus result/,
                'optics.focusDistanceM shows this stored manual value; the autofocus lens position is not reported',
              ),
            )
          : [];
        return { camera: ctx.camera, optics: p.cameras[ctx.camera], ...(warnings.length > 0 ? { warnings } : {}) };
      }
      case 'set_wrist_led':
        return { wristLedOn: p.arm.wristLedOn };
      case 'record_thought':
        return { recorded: true, ...(ctx.intent ? { intent: ctx.intent } : {}) };
      default:
        return {};
    }
  }
}

/** Decodes the wrist depth map of a readout (`/api/sim/cameras?ids=wrist&includeDepth=1`) or returns null. */
export function decodeWristDepth(captureRes) {
  const wrist = captureRes?.cameras?.wrist ?? captureRes?.result?.cameras?.wrist;
  const url = wrist?.depthDataUrl;
  if (!url) return null;
  try {
    const img = decodePngDataUrl(url);
    // Vertical FOV the depth map was rendered with (absent from older sims: the camera's own, see readTof)
    if (Number.isFinite(Number(wrist.depthVfovDeg))) img.vfovDeg = Number(wrist.depthVfovDeg);
    return img;
  } catch {
    return null;
  }
}
