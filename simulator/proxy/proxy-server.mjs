#!/usr/bin/env node
// Recording Proxy Gateway for the Three.js Raspberry-Harvesting Robotics Simulator.
// Sits between an LLM Pilot (via MCP or robot-cli) and the live simulator Vite bridge.
//
// Guarantees:
// 1. STRICT ZERO-CHEATING SENSOR FIREWALL: Never exposes ground-truth berry 3D positions,
//    berry IDs, or oracle harvest quality during active piloting.
// 2. TIMED SESSION RECORDING: Captures exact wall-clock thinkGapMs, tool durationMs,
//    simTimeStart/End, optical PNG frames under public/traces/<traceId>/frames/,
//    and continuous ~8Hz 3D keyframes drained from /api/sim/keyframes.
// 3. CONCURRENCY-SAFE PERSISTENCE: Multiple proxy instances (e.g. 8787/8788/8789) can record
//    in parallel and safely upsert public/traces/index.json without clobbering each other.

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import {
  ROBOT_TOOL_MAP,
  buildRobotSpec,
} from './tools-spec.mjs';
import { redactTraceForPilot, stripOracleFields } from './oracle-firewall.mjs';
import {
  SENSOR_MODEL_VERSION,
  SensorSession,
  computeArmLatencyFloorMs,
  computeEngineHash,
  decodeWristDepth,
  defaultNoiseSeed,
  resolveSensorConfig,
  stripRealisticFields,
} from './sensor-profile.mjs';

const PROJECT_ROOT = path.resolve(import.meta.dirname, '..');
const DEFAULT_TRACES_DIR = path.join(PROJECT_ROOT, 'public', 'traces');

const VALID_CAMERAS = new Set(['wrist', 'mast', 'front']);
const VALID_PRESETS = new Set(['open', 'spread', 'pinch', 'tripod', 'harvest_cup', 'curl']);
const VALID_JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll'];
const VALID_FINGERS = ['index', 'middle', 'ring', 'thumb'];
const VALID_WEATHERS = new Set([
  'golden_hour',
  'midday_sun',
  'overcast',
  'light_rain',
  'gusty_wind',
  'dusk',
]);
const VALID_PLANTATION_PRESETS = new Set(['sparse', 'standard', 'lush', 'jungle']);

function parseCliArgs(argv) {
  const opts = {
    port: Number(process.env.PROXY_PORT || 8787),
    simUrl: process.env.SIM_URL || 'http://127.0.0.1:5180',
    tracesDir: process.env.TRACES_DIR || DEFAULT_TRACES_DIR,
    sensorProfile: process.env.SENSOR_PROFILE || 'full',
    extraSensors: process.env.EXTRA_SENSORS || '',
    noiseSeed: process.env.NOISE_SEED,
    tofRoiDiagDeg: undefined,
    handLatencyFloorMs: undefined,
    armLatencyFloorMs: undefined,
    baseLatencyPad: undefined,
    denyTraceReads: process.env.DENY_TRACE_READS === '1',
  };
  const valueOf = (a, i, name) => (a === name ? [argv[i + 1], 1] : a.startsWith(`${name}=`) ? [a.slice(name.length + 1), 0] : null);
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    let v;
    if ((v = valueOf(a, i, '--sensor-profile'))) {
      opts.sensorProfile = v[0];
      i += v[1];
      continue;
    }
    if ((v = valueOf(a, i, '--extra-sensors'))) {
      opts.extraSensors = v[0];
      i += v[1];
      continue;
    }
    if ((v = valueOf(a, i, '--noise-seed'))) {
      opts.noiseSeed = v[0];
      i += v[1];
      continue;
    }
    if ((v = valueOf(a, i, '--tof-roi'))) {
      opts.tofRoiDiagDeg = Number(v[0]);
      i += v[1];
      continue;
    }
    if ((v = valueOf(a, i, '--hand-latency-floor-ms'))) {
      opts.handLatencyFloorMs = Number(v[0]);
      i += v[1];
      continue;
    }
    if ((v = valueOf(a, i, '--arm-latency-floor-ms'))) {
      opts.armLatencyFloorMs = Number(v[0]);
      i += v[1];
      continue;
    }
    if (a === '--no-base-latency-pad') {
      opts.baseLatencyPad = false;
      continue;
    }
    if (a === '--deny-trace-reads') {
      opts.denyTraceReads = true;
      continue;
    }
    if (a === '--port' || a === '-p') {
      opts.port = Number(argv[++i]);
    } else if (a.startsWith('--port=')) {
      opts.port = Number(a.slice('--port='.length));
    } else if (a === '--sim-url') {
      opts.simUrl = argv[++i];
    } else if (a.startsWith('--sim-url=')) {
      opts.simUrl = a.slice('--sim-url='.length);
    } else if (a === '--traces-dir') {
      opts.tracesDir = path.resolve(argv[++i]);
    } else if (a.startsWith('--traces-dir=')) {
      opts.tracesDir = path.resolve(a.slice('--traces-dir='.length));
    } else if (a === '--help' || a === '-h') {
      console.log(
        [
          'Usage: node proxy/proxy-server.mjs [options]',
          '',
          'Options:',
          '  --port <port>        Proxy HTTP listen port (default: 8787 or $PROXY_PORT)',
          '  --sim-url <url>      Simulator Vite bridge URL (default: http://127.0.0.1:5180 or $SIM_URL)',
          '  --traces-dir <dir>   Trace storage directory (default: public/traces)',
          '',
          'Sensor profile (what the PILOT sees; the physics never changes):',
          '  --sensor-profile <p>       full (default: historical rich view, byte-identical) | realistic | realistic-registers',
          '                             (or $SENSOR_PROFILE). See proxy/README.md "Sensor profiles".',
          '  --extra-sensors <a,b,...>  add-ons for the realistic profiles: bin-load-cell, bin-beam, fingertip-fsr,',
          '                             tof-vl53l4cd, tof-ideal, rover-motor-current, hand-supply-current (or $EXTRA_SENSORS)',
          '  --noise-seed <n>           seed of every sensor-noise draw (default per session: hash(seed, replicate); or $NOISE_SEED)',
          '  --tof-roi <27|20|15>       VL53L1X diagonal field of view in degrees (default 27)',
          '  --hand-latency-floor-ms <n> realistic: hand-tool replies take at least n ms of wall time (default 1600; 0 = off),',
          '                             so the release wait for a held berry cannot be timed',
          '  --arm-latency-floor-ms <n> realistic: arm-tool replies take at least n ms of wall time (default 1500; 0 = off),',
          '                             scaled for long move_arm_delta calls so stall exits and contact lines cannot be timed',
          '  --no-base-latency-pad      realistic: do not pad move_base replies to the commanded duration',
          '  --deny-trace-reads         refuse GET /traces and /traces/<id> (pilot runs that must not read earlier traces)',
        ].join('\n'),
      );
      process.exit(0);
    }
  }
  opts.simUrl = opts.simUrl.replace(/\/+$/, '');
  return opts;
}

const SENSOR_META_KEYS = ['sensorProfile', 'extraSensors', 'noiseSeed', 'specHash', 'engineHash', 'sensorConfig'];

function round3(n) {
  return Number.isFinite(n) ? Math.round(n * 1000) / 1000 : 0;
}

function round4(n) {
  return Number.isFinite(n) ? Math.round(n * 10000) / 10000 : 0;
}

function toVec3(v, fallback = [0, 0, 0]) {
  if (Array.isArray(v) && v.length >= 3) {
    return [round4(Number(v[0])), round4(Number(v[1])), round4(Number(v[2]))];
  }
  return fallback;
}

function slugify(str) {
  const s = String(str || 'session')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 36);
  return s || 'session';
}

function validateTraceId(id) {
  const clean = String(id || '').trim();
  if (!clean || clean.length > 96 || !/^[a-zA-Z0-9._-]+$/.test(clean) || clean.includes('..')) {
    throw new Error(`Invalid traceId "${id}": only [a-zA-Z0-9._-] allowed`);
  }
  return clean;
}

function generateTraceId(title) {
  const now = new Date();
  const stamp = [
    now.getUTCFullYear(),
    String(now.getUTCMonth() + 1).padStart(2, '0'),
    String(now.getUTCDate()).padStart(2, '0'),
    '_',
    String(now.getUTCHours()).padStart(2, '0'),
    String(now.getUTCMinutes()).padStart(2, '0'),
    String(now.getUTCSeconds()).padStart(2, '0'),
  ].join('');
  const rand = Math.random().toString(36).slice(2, 6);
  return `${stamp}_${slugify(title)}_${rand}`;
}

// Rigid-contact CATEGORIES a pilot may see. Obstacle ids or coordinates never pass: unknown roles collapse to
// the generic "obstacle" category.
const RIGID_CONTACT_ROLES = new Set(['bin', 'base', 'ground', 'post', 'wire', 'pot', 'pedestal']);
// The robot's OWN colliding part (arm link, wrist camera, hand pad, or platform part such as a wheel/leg/mast),
// never the id of the obstacle that was hit.
const ROBOT_PART_ID_RE = /^(so101|wrist|hand|platform)_[a-z0-9_]{1,40}$/;

function sanitizeContactRole(v) {
  if (typeof v !== 'string') return null;
  const role = v.trim().toLowerCase();
  if (!role) return null;
  return RIGID_CONTACT_ROLES.has(role) ? role : 'obstacle';
}

function sanitizeContactLink(v) {
  if (typeof v !== 'string') return null;
  const id = v.trim();
  return ROBOT_PART_ID_RE.test(id) ? id : null;
}

/**
 * Rigid-contact summary for arm tool results: blockedByCollision is the CONFIRMED stall (blocked, no progress
 * for >= 0.15 s sim), inRigidContact means the arm/fingers are touching or sliding along a rigid obstacle
 * while still progressing. Prefers the command result, falls back to post-command proprioception.
 */
function armCollisionSummary(res, postProprio) {
  const blockedByCollision = Boolean(res?.blockedByCollision ?? postProprio.arm.collisionStalled);
  const inRigidContact = Boolean(res?.inRigidContact ?? postProprio.arm.inRigidContact);
  const touching = blockedByCollision || inRigidContact;
  const contactRole = touching ? (sanitizeContactRole(res?.contactRole) ?? postProprio.arm.contactRole) : null;
  const contactLink = touching ? sanitizeContactLink(res?.contactLink) : null;
  return {
    collisionStalled: postProprio.arm.collisionStalled,
    blockedByCollision,
    inRigidContact,
    contactRole,
    ...(contactLink ? { contactLink } : {}),
  };
}

/**
 * Rigid-contact summary for HAND tool results. blockedByCollision / inRigidContact / contactRole / contactLink are
 * the FINGERS' own state (a finger stopped by a rigid wire / rim / post; confirmed stall = no finger progress for
 * >= 0.15 s sim), so closing the hand freely while the arm happens to rest on an obstacle is not reported as a
 * blocked grasp. The arm + hand state the arm tools report is carried separately as armBlockedByCollision /
 * armInRigidContact / armContactRole (/ armContactLink).
 */
function handCollisionSummary(res, postProprio) {
  const blockedByCollision = Boolean(res?.blockedByCollision);
  const inRigidContact = Boolean(res?.inRigidContact);
  const touching = blockedByCollision || inRigidContact;
  const contactRole = touching ? (sanitizeContactRole(res?.contactRole) ?? 'obstacle') : null;
  const contactLink = touching ? sanitizeContactLink(res?.contactLink) : null;
  const armBlockedByCollision = Boolean(res?.armBlockedByCollision ?? postProprio.arm.collisionStalled);
  const armInRigidContact = Boolean(res?.armInRigidContact ?? postProprio.arm.inRigidContact);
  const armTouching = armBlockedByCollision || armInRigidContact;
  const armContactRole = armTouching
    ? (sanitizeContactRole(res?.armContactRole) ?? postProprio.arm.contactRole ?? 'obstacle')
    : null;
  const armContactLink = armTouching ? sanitizeContactLink(res?.armContactLink) : null;
  return {
    blockedByCollision,
    inRigidContact,
    contactRole,
    ...(contactLink ? { contactLink } : {}),
    armBlockedByCollision,
    armInRigidContact,
    armContactRole,
    ...(armContactLink ? { armContactLink } : {}),
  };
}

/**
 * Strict allowlist builder matching RobotProprioception in src/types/trace.ts.
 * Guarantees zero ground-truth berry coordinates or oracle IDs can ever pass through.
 */
function sanitizeProprioception(raw) {
  const p = raw && typeof raw === 'object' ? raw : {};
  const arm = p.arm || {};
  const hand = p.hand || {};
  const base = p.base || {};
  const bin = p.harvestBin || {};
  const cams = p.cameras || {};
  const axes = arm.wristCamAxesRobotFrame || {};

  const jointsRad = {};
  const jointLoads = {};
  for (const j of VALID_JOINTS) {
    jointsRad[j] = round4(Number(arm.jointsRad?.[j] ?? 0));
    jointLoads[j] = round3(Number(arm.jointLoads?.[j] ?? 0));
  }

  const fingers = {};
  for (const f of VALID_FINGERS) {
    const fd = hand.fingers?.[f] || {};
    const loads = Array.isArray(fd.servoLoads) ? fd.servoLoads : [0, 0];
    fingers[f] = {
      flex: round4(Number(fd.flex ?? 0)),
      abduct: round4(Number(fd.abduct ?? 0)),
      servoLoads: [round3(Number(loads[0] ?? 0)), round3(Number(loads[1] ?? 0))],
      contact: Boolean(fd.contact),
    };
  }

  const rawContacts = Array.isArray(hand.fingerContacts) ? hand.fingerContacts : [];
  const fingerContacts = [
    Boolean(rawContacts[0] ?? fingers.index.contact),
    Boolean(rawContacts[1] ?? fingers.middle.contact),
    Boolean(rawContacts[2] ?? fingers.ring.contact),
    Boolean(rawContacts[3] ?? fingers.thumb.contact),
  ];

  const cameras = {};
  for (const cid of ['wrist', 'mast', 'front']) {
    const c = cams[cid] || {};
    cameras[cid] = {
      fStop: round3(Number(c.fStop ?? 2.0)),
      focusDistanceM: round3(Number(c.focusDistanceM ?? 0.25)),
      autofocus: Boolean(c.autofocus),
      fovDeg: round3(Number(c.fovDeg ?? 60)),
      focalLengthMm: round3(Number(c.focalLengthMm ?? 24)),
      exposureEv: round3(Number(c.exposureEv ?? 0)),
    };
  }

  const binnedCount = Math.max(0, Math.round(Number(bin.binnedCount ?? 0)));
  const estimatedBinWeightG =
    Number.isFinite(Number(bin.estimatedBinWeightG))
      ? round3(Number(bin.estimatedBinWeightG))
      : round3(binnedCount * 4.6);

  const eePosRobotFrame = toVec3(arm.eePosRobotFrame);
  const targetPosRobotFrame = Array.isArray(arm.targetPosRobotFrame)
    ? toVec3(arm.targetPosRobotFrame)
    : null;
  const rawEeOffset = arm.eeOffsetInWristCam || {};
  const eeOffsetInWristCam = {
    forwardM: round4(Number(rawEeOffset.forwardM ?? 0.055)),
    rightM: round4(Number(rawEeOffset.rightM ?? 0)),
    upM: round4(Number(rawEeOffset.upM ?? -0.085)),
  };

  const rawRf = p.wristRangefinderM !== undefined ? p.wristRangefinderM : arm.wristRangefinderM;
  const wristRangefinderM =
    rawRf !== null && rawRf !== undefined && Number.isFinite(Number(rawRf))
      ? round4(Number(rawRf))
      : null;

  return {
    simTimeSec: round4(Number(p.simTimeSec ?? 0)),
    timestampMs: Number(p.timestampMs ?? Date.now()),
    wristRangefinderM,
    arm: {
      jointsRad,
      jointLoads,
      eePosRobotFrame,
      targetPosRobotFrame,
      eePitchRad: round4(Number(arm.eePitchRad ?? 0)),
      eeRollRad: round4(Number(arm.eeRollRad ?? 0)),
      wristCamAxesRobotFrame: {
        origin: toVec3(axes.origin),
        forward: toVec3(axes.forward, [1, 0, 0]),
        right: toVec3(axes.right, [0, 0, 1]),
        up: toVec3(axes.up, [0, 1, 0]),
      },
      eeOffsetInWristCam,
      ikReachable: Boolean(arm.ikReachable ?? true),
      ikErrorM: round4(Number(arm.ikErrorM ?? 0)),
      trackingErrorM: round4(Number(arm.trackingErrorM ?? 0)),
      isSettled: Boolean(arm.isSettled ?? true),
      collisionStalled: Boolean(arm.collisionStalled),
      inRigidContact: Boolean(arm.inRigidContact),
      contactRole:
        arm.collisionStalled || arm.inRigidContact ? sanitizeContactRole(arm.contactRole) : null,
      wristLedOn: Boolean(arm.wristLedOn),
    },
    hand: {
      preset: String(hand.preset ?? 'open'),
      compliance: round3(Number(hand.compliance ?? 0.7)),
      fingers,
      fingerContacts,
      maxFingerLoad: round3(Number(hand.maxFingerLoad ?? 0)),
      isHoldingObject: Boolean(hand.isHoldingObject),
      gripSqueezeForceN: round3(Number(hand.gripSqueezeForceN ?? 0)),
    },
    base: {
      mode: base.mode === 'rover' ? 'rover' : 'quadruped',
      odometryPos: toVec3(base.odometryPos),
      yawRad: round4(Number(base.yawRad ?? 0)),
      bodyHeightM: round4(Number(base.bodyHeightM ?? 0.36)),
      bodyPitchRad: round4(Number(base.bodyPitchRad ?? 0)),
      bodyRollRad: round4(Number(base.bodyRollRad ?? 0)),
      isMoving: Boolean(base.isMoving),
      blockedByCollision: Boolean(base.blockedByCollision),
      contactRole: base.blockedByCollision ? sanitizeContactRole(base.contactRole) : null,
    },
    harvestBin: {
      dropTargetRobotFrame: toVec3(bin.dropTargetRobotFrame, [0, 0.58, 0.145]),
      binnedCount,
      estimatedBinWeightG,
    },
    cameras,
  };
}

function decodeDataUrl(dataUrl) {
  const match = /^data:image\/(png|jpeg|jpg|webp);base64,(.+)$/i.exec(String(dataUrl || ''));
  if (!match) return null;
  const format = match[1].toLowerCase() === 'jpg' ? 'jpeg' : match[1].toLowerCase();
  return {
    format,
    buffer: Buffer.from(match[2], 'base64'),
  };
}

// ============================================================================
// Concurrency-safe public/traces/index.json management
// ============================================================================

function sleepSync(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function withIndexLock(tracesDir, fn) {
  fs.mkdirSync(tracesDir, { recursive: true });
  const lockPath = path.join(tracesDir, '.index.lock');
  // The lock is held only for stat()s + small cache reads (no trace.json parsing, see rebuildTraceIndex), so
  // waiters normally get it within milliseconds; 30 s covers many proxies stopping at once on a slow disk.
  const deadline = Date.now() + 30000;
  let fd = null;

  while (Date.now() < deadline) {
    try {
      fd = fs.openSync(lockPath, 'wx');
      fs.writeSync(fd, `${process.pid} ${Date.now()}\n`);
      break;
    } catch (err) {
      if (err && err.code === 'EEXIST') {
        // Reclaim stale lock older than 15 seconds
        try {
          const stat = fs.statSync(lockPath);
          if (Date.now() - stat.mtimeMs > 15000) {
            fs.unlinkSync(lockPath);
            continue;
          }
        } catch {
          // Lock vanished concurrently
        }
        sleepSync(25);
        continue;
      }
      throw err;
    }
  }

  if (fd === null) {
    throw new Error(`Timed out acquiring lock ${lockPath}`);
  }

  try {
    return fn();
  } finally {
    try {
      fs.closeSync(fd);
    } catch {}
    try {
      fs.unlinkSync(lockPath);
    } catch {}
  }
}

function readIndexFileUnlocked(tracesDir) {
  const indexPath = path.join(tracesDir, 'index.json');
  if (!fs.existsSync(indexPath)) {
    return {
      version: 1,
      updatedAt: new Date().toISOString(),
      traces: [],
    };
  }
  try {
    const raw = JSON.parse(fs.readFileSync(indexPath, 'utf8'));
    const traces = Array.isArray(raw?.traces) ? raw.traces : Array.isArray(raw) ? raw : [];
    return {
      version: 1,
      updatedAt: typeof raw?.updatedAt === 'string' ? raw.updatedAt : new Date().toISOString(),
      traces,
    };
  } catch {
    return {
      version: 1,
      updatedAt: new Date().toISOString(),
      traces: [],
    };
  }
}

function writeIndexFileUnlocked(tracesDir, traces) {
  const indexPath = path.join(tracesDir, 'index.json');
  const payload = {
    version: 1,
    updatedAt: new Date().toISOString(),
    traces,
  };
  const rand = Math.random().toString(36).slice(2, 8);
  const tmpPath = path.join(tracesDir, `.index.json.tmp.${process.pid}.${Date.now()}.${rand}`);
  fs.writeFileSync(tmpPath, JSON.stringify(payload, null, 2) + '\n', 'utf8');
  fs.renameSync(tmpPath, indexPath);
  return payload;
}

function sanitizePlantConfig(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const out = {};
  if (Number.isFinite(Number(raw.seed))) out.seed = Math.round(Number(raw.seed));
  if (Number.isFinite(Number(raw.caneStiffness))) out.caneStiffness = round3(Number(raw.caneStiffness));
  if (Number.isFinite(Number(raw.caneDamping))) out.caneDamping = round3(Number(raw.caneDamping));
  if (Number.isFinite(Number(raw.leafDensity))) out.leafDensity = round3(Number(raw.leafDensity));
  if (typeof raw.plantationPreset === 'string' && VALID_PLANTATION_PRESETS.has(raw.plantationPreset)) {
    out.plantationPreset = raw.plantationPreset;
  }
  if (Number.isFinite(Number(raw.plantationDensity))) out.plantationDensity = round3(Number(raw.plantationDensity));
  if (Number.isFinite(Number(raw.foliageDensity))) out.foliageDensity = round3(Number(raw.foliageDensity));
  if (Number.isFinite(Number(raw.clusterAbundance))) out.clusterAbundance = round3(Number(raw.clusterAbundance));
  if (Number.isFinite(Number(raw.clusterTightness))) out.clusterTightness = round3(Number(raw.clusterTightness));
  if (Number.isFinite(Number(raw.ripeRatio))) out.ripeRatio = round3(Number(raw.ripeRatio));
  return Object.keys(out).length > 0 ? out : null;
}

function buildIndexEntryFromTrace(dirName, trace) {
  const meta = trace?.meta;
  if (!meta || typeof meta !== 'object') return null;
  const id = typeof meta.id === 'string' && meta.id.trim() ? meta.id.trim() : dirName;

  let thumbnailUrl;
  if (Array.isArray(trace.events)) {
    for (const ev of trace.events) {
      const imgs = ev?.images;
      if (imgs && typeof imgs === 'object') {
        thumbnailUrl = imgs.mast || imgs.wrist || imgs.front;
        if (thumbnailUrl) break;
      }
    }
  }

  const plantConfig = sanitizePlantConfig(meta.plantConfig);

  return {
    id,
    title: String(meta.title ?? id),
    description: String(meta.description ?? ''),
    createdAt: String(meta.createdAt ?? new Date(0).toISOString()),
    pilotModel: String(meta.pilotModel ?? 'Vision-Only MCP Pilot'),
    weatherPreset: meta.weatherPreset ?? 'golden_hour',
    platformMode: meta.platformMode === 'rover' ? 'rover' : 'quadruped',
    plantSeed: Number.isFinite(Number(meta.plantSeed)) ? Number(meta.plantSeed) : 42,
    ...(plantConfig ? { plantConfig } : {}),
    totalWallDurationMs: Math.max(0, Math.round(Number(meta.totalWallDurationMs ?? 0))),
    totalThinkMs: Math.max(0, Math.round(Number(meta.totalThinkMs ?? 0))),
    totalActionMs: Math.max(0, Math.round(Number(meta.totalActionMs ?? 0))),
    toolCallCount: Math.max(0, Math.round(Number(meta.toolCallCount ?? (Array.isArray(trace.events) ? trace.events.length : 0)))),
    finalHarvestStats: meta.finalHarvestStats ?? {
      ripeTotal: 0,
      totalBerries: 0,
      pickedCount: 0,
      binnedCount: 0,
      bruisedCount: 0,
      droppedCount: 0,
      averageQuality: 100,
    },
    status: meta.status === 'aborted' || meta.status === 'in_progress' ? meta.status : 'completed',
    traceUrl: `/traces/${dirName}/trace.json`,
    ...(thumbnailUrl ? { thumbnailUrl } : {}),
    // Absent = the historical full sensor view (every trace recorded before sensor profiles existed)
    ...(typeof meta.sensorProfile === 'string' && meta.sensorProfile !== 'full' ? { sensorProfile: meta.sensorProfile } : {}),
  };
}

const INDEX_CACHE_FILE = '.index-cache.json';

function listTraceDirs(tracesDir) {
  const out = [];
  let dirents = [];
  try {
    dirents = fs.readdirSync(tracesDir, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const d of dirents) {
    if (!d.isDirectory()) continue;
    if (d.name.startsWith('.') || d.name === '_live_scratch') continue;
    const traceFile = path.join(tracesDir, d.name, 'trace.json');
    let st;
    try {
      st = fs.statSync(traceFile);
    } catch {
      continue;
    }
    if (!st.isFile()) continue;
    out.push({ dirName: d.name, traceFile, mtimeMs: st.mtimeMs, size: st.size });
  }
  return out;
}

function readIndexCache(tracesDir) {
  try {
    const raw = JSON.parse(fs.readFileSync(path.join(tracesDir, INDEX_CACHE_FILE), 'utf8'));
    return raw && typeof raw === 'object' && raw.entries && typeof raw.entries === 'object' ? raw.entries : {};
  } catch {
    return {};
  }
}

function cacheHit(cached, d) {
  return Boolean(cached && cached.mtimeMs === d.mtimeMs && cached.size === d.size && cached.entry);
}

function parseIndexEntry(d) {
  try {
    const parsed = JSON.parse(fs.readFileSync(d.traceFile, 'utf8'));
    return buildIndexEntryFromTrace(d.dirName, parsed);
  } catch (err) {
    console.error(`[proxy-server] Warning: skipping unreadable trace ${d.traceFile}: ${err.message}`);
    return null;
  }
}

/**
 * Scans every `public/traces/<id>/trace.json` directory on disk and atomically rewrites
 * `public/traces/index.json` via temp file + fs.renameSync under a lockfile.
 * Guarantees 2-4+ parallel proxy instances finishing simultaneously NEVER clobber each other.
 *
 * Index entries are cached per trace dir in `<tracesDir>/.index-cache.json` keyed by trace.json mtime + size, and
 * traces whose cache entry is missing / stale are parsed BEFORE taking the lock, so the lock is held only for a
 * re-stat + cache merge (a few ms even with GBs of traces). `known` = { [dirName]: indexEntry } for traces the caller
 * just wrote (no re-parse of a big fresh trace).
 */
export function rebuildTraceIndex(tracesDir = DEFAULT_TRACES_DIR, known = null) {
  fs.mkdirSync(tracesDir, { recursive: true });
  // 1. Outside the lock: bring the cache up to date for every trace on disk (the slow part)
  const fresh = {};
  const cached0 = readIndexCache(tracesDir);
  for (const d of listTraceDirs(tracesDir)) {
    if (known && known[d.dirName]) {
      fresh[d.dirName] = { mtimeMs: d.mtimeMs, size: d.size, entry: known[d.dirName] };
      continue;
    }
    if (cacheHit(cached0[d.dirName], d)) continue;
    const entry = parseIndexEntry(d);
    if (entry) fresh[d.dirName] = { mtimeMs: d.mtimeMs, size: d.size, entry };
  }
  // 2. Under the lock: re-stat (other proxies may have written traces meanwhile), merge, write cache + index
  return withIndexLock(tracesDir, () => {
    const cached = readIndexCache(tracesDir);
    const nextCache = {};
    const entries = [];
    for (const d of listTraceDirs(tracesDir)) {
      let c = fresh[d.dirName];
      if (!cacheHit(c, d)) c = cached[d.dirName];
      if (!cacheHit(c, d)) {
        const entry = parseIndexEntry(d);
        c = entry ? { mtimeMs: d.mtimeMs, size: d.size, entry } : null;
      }
      if (!c) continue;
      nextCache[d.dirName] = c;
      entries.push(c.entry);
    }
    entries.sort((a, b) => String(b.createdAt || '').localeCompare(String(a.createdAt || '')));
    try {
      const rand = Math.random().toString(36).slice(2, 8);
      const tmp = path.join(tracesDir, `.index-cache.json.tmp.${process.pid}.${Date.now()}.${rand}`);
      fs.writeFileSync(tmp, JSON.stringify({ version: 1, entries: nextCache }) + '\n', 'utf8');
      fs.renameSync(tmp, path.join(tracesDir, INDEX_CACHE_FILE));
    } catch (err) {
      console.error(`[proxy-server] Warning: could not write ${INDEX_CACHE_FILE}: ${err.message}`);
    }
    return writeIndexFileUnlocked(tracesDir, entries);
  });
}

function ensureIndexExists(tracesDir) {
  try {
    rebuildTraceIndex(tracesDir);
  } catch (err) {
    // Another proxy holding the lock for long must not stop this one from starting; the next stop rebuilds it
    console.error(`[proxy-server] Warning: could not rebuild ${path.join(tracesDir, 'index.json')} at startup: ${err.message}`);
  }
}

// ============================================================================
// HTTP Server & Recording Gateway Core
// ============================================================================

const MAX_THINK_GAP_MS = 60000;
const NON_PHYSICAL_TOOL_MAX_MS = {
  observe: 450,
  record_thought: 250,
  set_camera_optics: 300,
  set_wrist_led: 250,
};

function sanitizeKeyframeCaneDisplacements(caneDisplacements) {
  if (!caneDisplacements || typeof caneDisplacements !== 'object') return undefined;
  const cleaned = {};
  let kept = 0;
  for (const [caneId, nodes] of Object.entries(caneDisplacements)) {
    if (!Array.isArray(nodes) || nodes.length === 0) continue;
    let maxSq = 0;
    const roundedNodes = new Array(nodes.length);
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      const x = round3(Number(n?.[0] ?? 0));
      const y = round3(Number(n?.[1] ?? 0));
      const z = round3(Number(n?.[2] ?? 0));
      const sq = x * x + y * y + z * z;
      if (sq > maxSq) maxSq = sq;
      roundedNodes[i] = [x, y, z];
    }
    if (maxSq > 4e-6) {
      cleaned[caneId] = roundedNodes;
      kept++;
    }
  }
  return kept > 0 ? cleaned : undefined;
}

function cleanKeyframeForStorage(kf) {
  const caneDisplacements = sanitizeKeyframeCaneDisplacements(kf.caneDisplacements);
  const out = { ...kf };
  if (caneDisplacements) {
    out.caneDisplacements = caneDisplacements;
  } else {
    delete out.caneDisplacements;
  }
  return out;
}

function keyframesHaveStateOrMotionChange(prev, curr) {
  if (!prev || !curr) return true;

  // 1. Harvest stats count changes
  const hsA = prev.harvestStats || {};
  const hsB = curr.harvestStats || {};
  if (
    hsA.binnedCount !== hsB.binnedCount ||
    hsA.pickedCount !== hsB.pickedCount ||
    hsA.bruisedCount !== hsB.bruisedCount ||
    hsA.squishedCount !== hsB.squishedCount ||
    hsA.droppedCount !== hsB.droppedCount ||
    hsA.averageQuality !== hsB.averageQuality
  ) {
    return true;
  }

  // 2. LED or platform mode change
  if (Boolean(prev.wristLedOn) !== Boolean(curr.wristLedOn)) return true;
  if (prev.base?.mode !== curr.base?.mode) return true;

  // 3. Arm joint movement (> 0.008 rad)
  const jA = prev.armJoints || [];
  const jB = curr.armJoints || [];
  for (let j = 0; j < 5; j++) {
    if (Math.abs((jB[j] ?? 0) - (jA[j] ?? 0)) > 0.008) return true;
  }

  // 4. Hand finger movement (flex > 0.015 or abduct > 0.025)
  const fA = prev.handFingers || [];
  const fB = curr.handFingers || [];
  for (let f = 0; f < Math.max(fA.length, fB.length); f++) {
    if (Math.abs((fB[f]?.flex ?? 0) - (fA[f]?.flex ?? 0)) > 0.015) return true;
    if (Math.abs((fB[f]?.abduct ?? 0) - (fA[f]?.abduct ?? 0)) > 0.025) return true;
  }

  // 5. Base locomotion or posture movement (> 0.003 m or > 0.005 rad)
  const pA = prev.base?.pos || [0, 0, 0];
  const pB = curr.base?.pos || [0, 0, 0];
  if (
    Math.hypot((pB[0] ?? 0) - (pA[0] ?? 0), (pB[1] ?? 0) - (pA[1] ?? 0), (pB[2] ?? 0) - (pA[2] ?? 0)) > 0.003 ||
    Math.abs((curr.base?.yaw ?? 0) - (prev.base?.yaw ?? 0)) > 0.005 ||
    Math.abs((curr.base?.bodyHeight ?? 0) - (prev.base?.bodyHeight ?? 0)) > 0.003 ||
    Math.abs((curr.base?.bodyPitch ?? 0) - (prev.base?.bodyPitch ?? 0)) > 0.005 ||
    Math.abs((curr.base?.bodyRoll ?? 0) - (prev.base?.bodyRoll ?? 0)) > 0.005
  ) {
    return true;
  }

  // 6. Berry state / bruise / soft-body strain changes or non-attached berry motion (> 0.003 m)
  const bA = prev.berries || [];
  const bB = curr.berries || [];
  if (bA.length !== bB.length) return true;
  for (let b = 0; b < bB.length; b++) {
    const a = bA[b];
    const c = bB[b];
    if (!a || a.id !== c.id) return true;
    if (a.state !== c.state) return true;
    if (Boolean(a.squished) !== Boolean(c.squished)) return true;
    if (Math.abs((c.bruise ?? 0) - (a.bruise ?? 0)) > 0.01) return true;
    if (Math.abs((c.elasticStrain ?? 0) - (a.elasticStrain ?? 0)) > 0.02) return true;
    if (Math.abs((c.plasticStrain ?? 0) - (a.plasticStrain ?? 0)) > 0.02) return true;
    if (c.state !== 'attached') {
      const bpA = a.pos || [0, 0, 0];
      const bpB = c.pos || [0, 0, 0];
      if (
        Math.hypot((bpB[0] ?? 0) - (bpA[0] ?? 0), (bpB[1] ?? 0) - (bpA[1] ?? 0), (bpB[2] ?? 0) - (bpA[2] ?? 0)) > 0.003
      ) {
        return true;
      }
    }
  }

  return false;
}

/**
 * Compacts dense high-FPS keyframe streams (e.g. 5,000-7,200 RTX 3070 60fps keyframes)
 * down to lean, browser-friendly replay traces while preserving 100% of active robot,
 * finger, berry-detachment/falling, and state-transition fidelity plus 2.5s idle anchors.
 */
export function compactKeyframes(keyframes) {
  if (!Array.isArray(keyframes) || keyframes.length <= 2) {
    return Array.isArray(keyframes) ? keyframes.map(cleanKeyframeForStorage) : [];
  }

  const kept = [];
  let lastKeptIdx = 0;
  let lastKept = keyframes[0];
  kept.push(cleanKeyframeForStorage(lastKept));

  for (let i = 1; i < keyframes.length - 1; i++) {
    const kf = keyframes[i];
    // Rigid-contact keyframes (TraceRecorder `rigidContact`: contact edges + every in-contact frame the pose
    // moved) are spaced one sim frame apart on purpose: replay snaps the robot between them instead of lerping
    // through the obstacle, so dropping any of them would turn a contact slide into stop-motion. A motionless
    // contact hold is not flagged and compacts like any idle span.
    // Free-fall keyframes (TraceRecorder `berryInFlight`, every 60 Hz frame while a berry drops / lands) are kept: replay lerps
    // berries between keyframes, and only that density follows the ballistic arc (E2E-V2)
    const changed =
      kf.rigidContact === true || kf.berryInFlight === true || keyframesHaveStateOrMotionChange(lastKept, kf);
    const dtWallMs = Number(kf.wallTimeMs ?? 0) - Number(lastKept.wallTimeMs ?? 0);

    if (changed) {
      // Anchor the exact frame immediately before motion resumes after a dropped (motionless) span, so replay
      // never creeps through the pause and never snaps a contact slide's first frame early (any span length:
      // a robot pinned at a contact for 0.1-0.2 s between two contact keyframes is such a span)
      if (i - 1 > lastKeptIdx) {
        kept.push(cleanKeyframeForStorage(keyframes[i - 1]));
      }
      kept.push(cleanKeyframeForStorage(kf));
      lastKept = kf;
      lastKeptIdx = i;
    } else if (dtWallMs >= 2500) {
      kept.push(cleanKeyframeForStorage(kf));
      lastKept = kf;
      lastKeptIdx = i;
    }
  }

  // Always preserve the final keyframe
  const finalKf = keyframes[keyframes.length - 1];
  if (lastKeptIdx !== keyframes.length - 1) {
    kept.push(cleanKeyframeForStorage(finalKf));
  }

  return kept;
}

/**
 * Synthesizes a true-to-life 1x Real-Time playback clock combining:
 * - Authentic wall-clock LLM thinking latency (`thinkGapMs`, clamped <= 60s), PLUS
 * - Authentic physical robot execution duration derived from simulation time
 *   (`Math.max(80, Math.round((simTimeEnd - simTimeStart) * 1000))`) for motion/grasp/walk tools
 *   (and capped small capture latency <= 450ms for observe/record_thought/optics/LED),
 * remapping every event and 3D keyframe monotonically onto the realistic playback timeline
 * while preserving `rawWallDurationMs` on each event for diagnostics.
 */
export function synthesizeRealisticTimeline(rawEvents, rawKeyframes, rawTotalWallMs, rawTrailingGapMs, finalSimTimeSec) {
  const sortedKfs = [...rawKeyframes].sort((a, b) => a.wallTimeMs - b.wallTimeMs);
  const dedupedKfs = [];
  for (const kf of sortedKfs) {
    const prev = dedupedKfs[dedupedKfs.length - 1];
    if (prev && prev.wallTimeMs === kf.wallTimeMs && prev.simTimeSec === kf.simTimeSec) {
      dedupedKfs[dedupedKfs.length - 1] = kf;
    } else {
      dedupedKfs.push(kf);
    }
  }

  // Raw segments: the LLM think gap before each event, the event itself, and the trailing gap before stop.
  // Each: { kind, rawStart, rawEnd, basePlayMs, isPhysicalAction, simStart, simEnd, ev? }
  const rawSegs = [];
  let cursorRawMs = 0;
  let prevSimEnd = dedupedKfs.length > 0 ? Number(dedupedKfs[0].simTimeSec ?? 0) : 0;

  for (let i = 0; i < rawEvents.length; i++) {
    const ev = rawEvents[i];
    const rawEvStart = Math.max(cursorRawMs, Math.round(Number(ev.tStartMs ?? cursorRawMs)));
    const rawEvEnd = Math.max(rawEvStart, Math.round(Number(ev.tEndMs ?? rawEvStart)));
    const rawEvDur = Math.max(0, Math.round(Number(ev.durationMs ?? (rawEvEnd - rawEvStart))));
    const clampedThinkMs = Math.min(MAX_THINK_GAP_MS, Math.max(0, Math.round(Number(ev.thinkGapMs ?? 0))));
    const simStart = Number(ev.simTimeStart ?? 0);
    const simEnd = Number(ev.simTimeEnd ?? simStart);

    // 1. Pre-event LLM thinking segment
    rawSegs.push({
      kind: 'think',
      rawStart: cursorRawMs,
      rawEnd: rawEvStart,
      basePlayMs: clampedThinkMs,
      isPhysicalAction: false,
      simStart: prevSimEnd,
      simEnd: simStart,
    });

    // 2. Event execution segment (physical sim time for robot motion; realistic capture latency for observe/thought)
    const simDeltaMs = Math.round(Math.max(0, simEnd - simStart) * 1000);
    const nonPhysCap = NON_PHYSICAL_TOOL_MAX_MS[ev.tool];
    let playDurMs;
    let isPhysicalAction = false;
    if (nonPhysCap !== undefined) {
      const floorMs = ev.tool === 'observe' ? 80 : 40;
      playDurMs = Math.max(floorMs, Math.min(rawEvDur, nonPhysCap));
    } else {
      isPhysicalAction = simDeltaMs > 0;
      playDurMs = Math.max(80, simDeltaMs > 0 ? simDeltaMs : Math.min(rawEvDur, 500));
    }
    rawSegs.push({
      kind: 'event',
      ev,
      rawEvDur,
      rawStart: rawEvStart,
      rawEnd: rawEvEnd,
      basePlayMs: playDurMs,
      isPhysicalAction,
      simStart,
      simEnd,
    });

    cursorRawMs = rawEvEnd;
    prevSimEnd = simEnd;
  }

  // 3. Trailing segment between last tool call and session stop
  const lastEventSimEnd =
    rawEvents.length > 0 ? Number(rawEvents[rawEvents.length - 1].simTimeEnd ?? 0) : prevSimEnd;
  const trailingSimMs = Math.round(Math.max(0, finalSimTimeSec - lastEventSimEnd) * 1000);
  const clampedTrailingThinkMs = Math.min(MAX_THINK_GAP_MS, Math.max(0, Math.round(rawTrailingGapMs)));
  const trailingPlayMs = Math.min(MAX_THINK_GAP_MS, Math.max(clampedTrailingThinkMs, trailingSimMs));
  const finalRawMs = Math.max(
    cursorRawMs,
    Math.round(rawTotalWallMs),
    dedupedKfs.length > 0 ? dedupedKfs[dedupedKfs.length - 1].wallTimeMs : 0,
  );
  rawSegs.push({
    kind: 'trail',
    rawStart: cursorRawMs,
    rawEnd: finalRawMs,
    basePlayMs: trailingPlayMs,
    isPhysicalAction: false,
    simStart: lastEventSimEnd,
    simEnd: finalSimTimeSec,
  });

  // Keyframes per segment by SIM time (first segment whose simEnd >= the keyframe's sim time). By raw wall clock,
  // motion recorded after a tool returned but before its HTTP reply / keyframe drain (~0.1 s) was pinned to the
  // event's end and then squeezed into the short think gap that follows (~1.9x, E2E-5). Keyframes without a sim
  // time fall back to the raw wall clock.
  const kfSeg = new Array(dedupedKfs.length);
  {
    let si = 0;
    let siRaw = 0;
    for (let k = 0; k < dedupedKfs.length; k++) {
      const simT = Number(dedupedKfs[k].simTimeSec);
      if (Number.isFinite(simT)) {
        while (si < rawSegs.length - 1 && simT > rawSegs[si].simEnd + 1e-6) si++;
        kfSeg[k] = si;
      } else {
        const rawT = Math.max(0, Number(dedupedKfs[k].wallTimeMs ?? 0));
        while (siRaw < rawSegs.length - 1 && rawT > rawSegs[siRaw].rawEnd) siRaw++;
        kfSeg[k] = Math.max(siRaw, si);
        si = kfSeg[k];
      }
    }
  }

  // Compressed (non-physical) spans stay TRUE 1.00x wherever the scene moves: a berry dropping, the arm still
  // sliding after a tool returned, anything keyframes record as motion / state change plays out 1:1 in sim time.
  // Only the motionless stretches of the span are compressed (think gaps > 60 s, observe / record_thought / optics
  // latency caps), proportionally. A span never plays longer than it really took.
  const segKfs = rawSegs.map(() => []);
  for (let k = 0; k < dedupedKfs.length; k++) segKfs[kfSeg[k]].push(k);
  const kfSim = (k, fallback) => {
    const v = Number(dedupedKfs[k].simTimeSec);
    return Number.isFinite(v) ? v : fallback;
  };
  for (let si = 0; si < rawSegs.length; si++) {
    const seg = rawSegs[si];
    seg.movingMs = 0;
    seg.staticMs = 0;
    seg.kfMoving = [];
    if (seg.isPhysicalAction) continue;
    let prevSim = seg.simStart;
    let lastK = -1;
    for (const k of segKfs[si]) {
      const t = kfSim(k, prevSim);
      const d = Math.max(0, (t - prevSim) * 1000);
      // Interval (previous keyframe -> this one) is motion when this keyframe changed vs the one before it. The
      // first keyframe of a span compares with the last one before the span (motion carrying over from the
      // previous tool), which the old per-span reset counted as static and pinned (E2E-5).
      const moving = k > 0 ? keyframesHaveStateOrMotionChange(dedupedKfs[k - 1], dedupedKfs[k]) : false;
      seg.kfMoving.push(moving);
      if (moving) seg.movingMs += d;
      else seg.staticMs += d;
      prevSim = Math.max(prevSim, t);
      lastK = k;
    }
    // Tail (last keyframe -> span end): motion when the next keyframe (in a later span) still differs
    const tailMs = Math.max(0, (seg.simEnd - prevSim) * 1000);
    const kBefore = lastK >= 0 ? lastK : (segKfs.slice(0, si).flat().at(-1) ?? -1);
    const tailMoving =
      kBefore >= 0 && kBefore + 1 < dedupedKfs.length
        ? keyframesHaveStateOrMotionChange(dedupedKfs[kBefore], dedupedKfs[kBefore + 1])
        : false;
    if (tailMoving) seg.movingMs += tailMs;
    else seg.staticMs += tailMs;
    // No cap at the raw wall duration: the sim really ran that long (tool-return drain + HTTP + think), so the
    // motion inside the span plays 1:1 (the cap squeezed post-return motion into the think gap, E2E-5)
  }

  // Lay the segments out on the playback clock
  const segments = [];
  const remappedEvents = [];
  let cursorPlayMs = 0;
  let sumThinkMs = 0;
  let sumActionMs = 0;
  let pendingThinkMs = 0;
  for (const seg of rawSegs) {
    const playDur = seg.isPhysicalAction ? seg.basePlayMs : Math.round(Math.max(seg.basePlayMs, seg.movingMs));
    const out = { ...seg, playStart: cursorPlayMs, playEnd: cursorPlayMs + playDur };
    segments.push(out);
    cursorPlayMs = out.playEnd;
    if (seg.kind === 'think') {
      sumThinkMs += playDur;
      pendingThinkMs = playDur;
    } else if (seg.kind === 'trail') {
      sumThinkMs += clampedTrailingThinkMs;
    } else {
      sumActionMs += playDur;
      remappedEvents.push({
        ...seg.ev,
        tStartMs: out.playStart,
        tEndMs: out.playEnd,
        durationMs: playDur,
        thinkGapMs: pendingThinkMs,
        rawWallDurationMs: seg.rawEvDur,
      });
    }
  }
  const totalPlaybackMs = cursorPlayMs;

  // Remap every 3D keyframe smoothly & monotonically onto the realistic playback clock
  const mapped = new Array(dedupedKfs.length);
  for (let si = 0; si < segments.length; si++) {
    const seg = segments[si];
    const ks = segKfs[si];
    if (ks.length === 0) continue;
    if (seg.isPhysicalAction && seg.simEnd - seg.simStart > 1e-4) {
      // Interpolate by physical simulation time inside motion actions so 1x playback is butter-smooth
      // even when headless software WebGL had uneven frame stalls!
      for (const k of ks) {
        const frac = Math.max(0, Math.min(1, (kfSim(k, seg.simStart) - seg.simStart) / (seg.simEnd - seg.simStart)));
        mapped[k] = seg.playStart + frac * (seg.playEnd - seg.playStart);
      }
      continue;
    }
    const playDur = seg.playEnd - seg.playStart;
    if (seg.movingMs + seg.staticMs <= 1e-6) {
      // No sim time inside the span (paused): spread by raw wall clock
      for (const k of ks) {
        const rawT = Math.max(0, Number(dedupedKfs[k].wallTimeMs ?? 0));
        const frac = seg.rawEnd > seg.rawStart ? Math.max(0, Math.min(1, (rawT - seg.rawStart) / (seg.rawEnd - seg.rawStart))) : 1;
        mapped[k] = seg.playStart + frac * playDur;
      }
      continue;
    }
    const staticScale = seg.staticMs > 1e-6 ? Math.max(0, playDur - seg.movingMs) / seg.staticMs : 0;
    let cur = seg.playStart;
    let prevSim = seg.simStart;
    for (let j = 0; j < ks.length; j++) {
      const t = kfSim(ks[j], prevSim);
      const d = Math.max(0, (t - prevSim) * 1000);
      cur += seg.kfMoving[j] ? d : d * staticScale;
      mapped[ks[j]] = Math.min(seg.playEnd, cur);
      prevSim = Math.max(prevSim, t);
    }
  }
  let lastMappedWallMs = -1;
  const remappedKeyframes = dedupedKfs.map((kf, k) => {
    let mappedMs = Math.round(Number.isFinite(mapped[k]) ? mapped[k] : lastMappedWallMs);
    if (mappedMs < lastMappedWallMs) {
      mappedMs = lastMappedWallMs;
    }
    lastMappedWallMs = mappedMs;

    return {
      ...kf,
      wallTimeMs: mappedMs,
    };
  });

  const compactedKeyframes = compactKeyframes(remappedKeyframes);

  const totalWallDurationMs = Math.max(
    totalPlaybackMs,
    remappedEvents.length > 0 ? remappedEvents[remappedEvents.length - 1].tEndMs : 0,
    compactedKeyframes.length > 0 ? compactedKeyframes[compactedKeyframes.length - 1].wallTimeMs : 0,
  );
  const totalThinkMs = Math.min(totalWallDurationMs, sumThinkMs);

  return {
    events: remappedEvents,
    keyframes: compactedKeyframes,
    totalWallDurationMs,
    totalThinkMs,
    totalActionMs: sumActionMs,
  };
}

function setCors(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
}

function sendJson(res, status, body) {
  setCors(res);
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(JSON.stringify(body));
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    const MAX_BYTES = 16 * 1024 * 1024;
    req.on('data', (chunk) => {
      total += chunk.length;
      if (total > MAX_BYTES) {
        reject(new Error('Request payload too large'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (chunks.length === 0) {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      } catch (err) {
        reject(new Error(`Invalid JSON body: ${err instanceof Error ? err.message : String(err)}`));
      }
    });
    req.on('error', reject);
  });
}

export async function startProxyServer({
  port = 8787,
  simUrl = 'http://127.0.0.1:5180',
  tracesDir = DEFAULT_TRACES_DIR,
  sensorProfile = 'full',
  extraSensors = [],
  noiseSeed = undefined,
  tofRoiDiagDeg = undefined,
  handLatencyFloorMs = undefined,
  armLatencyFloorMs = undefined,
  baseLatencyPad = undefined,
  denyTraceReads = false,
} = {}) {
  const cleanSimUrl = simUrl.replace(/\/+$/, '');
  // Sensor profile = what the pilot sees (proxy/sensor-profile.mjs). 'full' never touches the realistic code path.
  const sensorCfg = resolveSensorConfig({
    profile: sensorProfile,
    extraSensors,
    noiseSeed,
    tofRoiDiagDeg,
    handLatencyFloorMs,
    armLatencyFloorMs,
    baseLatencyPad,
  });
  const realisticSensors = sensorCfg.profile !== 'full';
  const pilotSpec = buildRobotSpec({ profile: sensorCfg.profile, extraSensors: sensorCfg.extraSensors });
  const engineHash = computeEngineHash(PROJECT_ROOT);
  fs.mkdirSync(tracesDir, { recursive: true });
  ensureIndexExists(tracesDir);

  let activeSession = null;
  /** Sensor state for realistic-profile tool calls made outside a recording session */
  let looseSensor = null;
  let drainTimer = null;
  let opQueue = Promise.resolve();
  let busy = false;

  function enqueue(fn) {
    const next = opQueue.then(async () => {
      busy = true;
      try {
        return await fn();
      } finally {
        busy = false;
      }
    });
    // Prevent unhandled rejection breaking future queue items
    opQueue = next.catch(() => {});
    return next;
  }

  // ---- Simulator HTTP Bridge Helpers ----

  async function simFetchJson(endpoint, options = {}, timeoutMs = 75000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(`${cleanSimUrl}${endpoint}`, {
        ...options,
        signal: controller.signal,
      });
      const text = await res.text();
      let data;
      try {
        data = text ? JSON.parse(text) : {};
      } catch {
        throw new Error(`Non-JSON response from simulator ${endpoint} (HTTP ${res.status}): ${text.slice(0, 200)}`);
      }
      if (!res.ok || data?.ok === false) {
        throw new Error(data?.error || `Simulator bridge error HTTP ${res.status} on ${endpoint}`);
      }
      return data;
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error(`Simulator request timed out after ${timeoutMs}ms: ${endpoint}`);
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  async function simCommand(type, payload = {}, timeoutMs = 75000) {
    const res = await simFetchJson(
      '/api/sim/command',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type, payload }),
      },
      timeoutMs,
    );
    return res.result ?? res;
  }

  async function fetchProprioception() {
    const res = await simFetchJson('/api/sim/proprioception', { method: 'GET' }, 30000);
    return sanitizeProprioception(res.proprioception ?? res);
  }

  // ---- Realistic sensor profiles (never used with --sensor-profile full) ----

  /**
   * One sensor readout for the realistic pilot view: the wrist depth map (ToF cone) plus a telemetry snapshot of the
   * SAME sim frame (servo goals / velocities, finger goals, true base pose, bin count). Proxy-internal only.
   * Falls back to the tool-end proprioception (no depth -> ToF signalFail) if the capture fails.
   */
  async function sensorReadout(sensor, { tool, args, simRes, ok, toolEndProprio }) {
    if (ok) sensor.noteCommand(tool, args);
    let cap = null;
    try {
      const minVfov = typeof sensor.tofDepthMinVfovDeg === 'function' ? sensor.tofDepthMinVfovDeg() : null;
      cap = await simFetchJson(
        `/api/sim/cameras?ids=wrist&includeDepth=1${minVfov ? `&depthMinVfovDeg=${minVfov}` : ''}`,
        { method: 'GET' },
        65000,
      );
    } catch (err) {
      console.error(`[proxy-server] Warning: sensor readout failed (${err.message}); realistic view from tool-end state`);
    }
    const readProprio = cap?.proprioception ? sanitizeProprioception(cap.proprioception) : toolEndProprio;
    const tele = cap?.telemetry && typeof cap.telemetry === 'object' ? cap.telemetry : null;
    const depthImg = cap ? decodeWristDepth(cap) : null;
    const view = sensor.read({
      proprio: readProprio,
      tele,
      depthImg,
      toolEndProprio,
      simSec: readProprio.simTimeSec,
      tool,
      args,
      toolRes: simRes,
      ok,
    });
    return { view, readProprio, tele };
  }

  /** Ground truth stored next to the pilot view in realistic traces (event.truth; never sent to a pilot). */
  function buildTruth({ postProprio, fullSummary, readProprio, tele, view }) {
    const tf = tele?.hand?.fingers;
    return {
      proprioception: postProprio,
      resultSummary: stripOracleFields(fullSummary),
      ...(fullSummary?.blockedByCollision
        ? { blockedByCollision: true, contactRole: fullSummary.contactRole ?? null }
        : {}),
      readout: {
        simTimeSec: readProprio.simTimeSec,
        heldObject: tele?.hand ? tele.hand.heldBerryId !== null && tele.hand.heldBerryId !== undefined : null,
        isHoldingObject: readProprio.hand.isHoldingObject,
        fingerContacts: readProprio.hand.fingerContacts,
        fingerContactForceN: ['index', 'middle', 'ring', 'thumb'].map((f) => round3(Number(tf?.[f]?.contactForceN ?? 0))),
        gripSqueezeForceN: readProprio.hand.gripSqueezeForceN,
        armCollisionStalled: readProprio.arm.collisionStalled,
        armInRigidContact: readProprio.arm.inRigidContact,
        armContactRole: readProprio.arm.contactRole,
        baseBlockedByCollision: readProprio.base.blockedByCollision,
        binnedCount: readProprio.harvestBin.binnedCount,
        wristRangefinderCenterM: readProprio.wristRangefinderM,
        tofCone: view.tofCone
          ? {
              meanM: view.tofCone.meanM === null ? null : round4(view.tofCone.meanM),
              spreadM: view.tofCone.spreadM === null ? null : round4(view.tofCone.spreadM),
              coverage: round3(view.tofCone.coverage),
            }
          : null,
        basePose: { pos: readProprio.base.odometryPos, yawRad: readProprio.base.yawRad },
        // finger change between the tool-end read and this readout (the pilot view's "finger moving" test)
        fingerMotion: view.fingerMotion,
        readoutDtSec: view.readoutDtSec,
        camerasFocusM: {
          wrist: readProprio.cameras.wrist.focusDistanceM,
          mast: readProprio.cameras.mast.focusDistanceM,
          front: readProprio.cameras.front.focusDistanceM,
        },
      },
    };
  }

  /** Builds a SensorSession for a recording (or a transient one for an out-of-session /proprioception read). */
  async function createSensorSession({ plantSeed, replicate, noiseSeedBody, weather, platform }) {
    const noiseSeedUsed =
      sensorCfg.noiseSeed ??
      (Number.isFinite(Number(noiseSeedBody)) && noiseSeedBody !== null && noiseSeedBody !== ''
        ? Math.trunc(Number(noiseSeedBody)) >>> 0
        : defaultNoiseSeed(plantSeed, replicate));
    let wristK1 = -0.1;
    try {
      const st = await simFetchJson('/api/sim/state', { method: 'GET' }, 30000);
      const k = Number(st?.cameras?.wrist?.distortionK1);
      if (Number.isFinite(k)) wristK1 = k;
    } catch {}
    return new SensorSession({
      config: sensorCfg,
      noiseSeed: noiseSeedUsed,
      replicate,
      plantSeed,
      weather,
      platform,
      wristK1,
    });
  }

  function sleepMs(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  /** Recorder state reported by the last keyframe drain (false = the page's recorder is off; undefined = unknown) */
  let lastDrainRecording;

  /**
   * A recording session saw the simulator restart under it (page reload / Vite HMR / crash: sim time going backwards
   * or the page's recorder switched off): everything after it is a different scene, so the trace is marked aborted
   * + discontinuous at stop instead of 'completed'. Logged once per session.
   */
  function markSimDiscontinuity(session, reason, detail) {
    if (!session) return;
    session.discontinuities ??= [];
    if (session.discontinuities.length < 20) session.discontinuities.push({ reason, ...detail });
    if (session.discontinuities.length === 1) {
      console.error(
        `[proxy-server] WARNING: simulator reset detected during recording "${session.id}" (${reason} ${JSON.stringify(detail)}); the trace will be stored as aborted/discontinuous.`,
      );
    }
  }

  async function drainKeyframesFromSim() {
    try {
      const res = await simFetchJson('/api/sim/keyframes', { method: 'GET' }, 30000);
      const rec = res?.recording ?? res?.result?.recording;
      lastDrainRecording = typeof rec === 'boolean' ? rec : undefined;
      // (not while the session is being stopped: the recorder is switched off on purpose then)
      if (activeSession && !activeSession.stopping && lastDrainRecording === false) {
        markSimDiscontinuity(activeSession, 'recorder_inactive', { atWallMs: Date.now() - activeSession.startWallMs });
      }
      const list = Array.isArray(res)
        ? res
        : Array.isArray(res.keyframes)
          ? res.keyframes
          : Array.isArray(res.result?.keyframes)
            ? res.result.keyframes
            : [];
      return list;
    } catch (err) {
      console.error(`[proxy-server] Warning: failed to drain keyframes: ${err.message}`);
      return [];
    }
  }

  function normalizeHarvestStats(raw) {
    if (!raw || typeof raw !== 'object') return null;
    return {
      ripeTotal: Math.max(0, Math.round(Number(raw.ripeTotal ?? 0))),
      totalBerries: Math.max(0, Math.round(Number(raw.totalBerries ?? 0))),
      pickedCount: Math.max(0, Math.round(Number(raw.pickedCount ?? 0))),
      binnedCount: Math.max(0, Math.round(Number(raw.binnedCount ?? 0))),
      bruisedCount: Math.max(0, Math.round(Number(raw.bruisedCount ?? 0))),
      ...(raw.squishedCount !== undefined
        ? { squishedCount: Math.max(0, Math.round(Number(raw.squishedCount ?? 0))) }
        : {}),
      droppedCount: Math.max(0, Math.round(Number(raw.droppedCount ?? 0))),
      averageQuality: round3(Number(raw.averageQuality ?? 100)),
    };
  }

  function updateCachedSessionMetrics(session, simTimeSec, harvestStats, binnedCountFromProprio) {
    if (!session) return;
    if (Number.isFinite(simTimeSec) && simTimeSec > session.lastValidSimTimeSec) {
      session.lastValidSimTimeSec = simTimeSec;
    }
    if (Number.isFinite(binnedCountFromProprio) && binnedCountFromProprio > session.maxObservedBinnedCount) {
      session.maxObservedBinnedCount = Math.round(binnedCountFromProprio);
    }
    const norm = normalizeHarvestStats(harvestStats);
    if (norm && (norm.totalBerries > 0 || norm.binnedCount > 0 || norm.pickedCount > 0)) {
      const prev = session.lastValidHarvestStats;
      const nonRegressingBinned = !prev || norm.binnedCount >= prev.binnedCount;
      const advancingTime = !Number.isFinite(simTimeSec) || simTimeSec >= session.lastValidHarvestSimTimeSec - 0.05;
      if (nonRegressingBinned && advancingTime) {
        session.lastValidHarvestStats = norm;
        if (Number.isFinite(simTimeSec)) {
          session.lastValidHarvestSimTimeSec = Math.max(session.lastValidHarvestSimTimeSec, simTimeSec);
        }
        if (norm.binnedCount > session.maxObservedBinnedCount) {
          session.maxObservedBinnedCount = norm.binnedCount;
        }
      }
    }
  }

  function appendKeyframes(session, kfs) {
    if (!session || !Array.isArray(kfs) || kfs.length === 0) return 0;
    let added = 0;
    for (const kf of kfs) {
      if (!kf || typeof kf !== 'object') continue;
      // Ensure wallTimeMs is non-negative and finite
      const wallTimeMs = Math.max(0, Math.round(Number(kf.wallTimeMs ?? 0)));
      const simSec = Number(kf.simTimeSec);
      updateCachedSessionMetrics(session, simSec, kf.harvestStats, kf.harvestStats?.binnedCount);
      session.keyframes.push({
        ...kf,
        wallTimeMs,
      });
      added++;
    }
    return added;
  }

  function startBackgroundKeyframeDrain() {
    stopBackgroundKeyframeDrain();
    drainTimer = setInterval(() => {
      if (!activeSession || busy) return;
      void enqueue(async () => {
        if (!activeSession) return;
        const kfs = await drainKeyframesFromSim();
        appendKeyframes(activeSession, kfs);
      });
    }, 2500);
    drainTimer.unref?.();
  }

  function stopBackgroundKeyframeDrain() {
    if (drainTimer) {
      clearInterval(drainTimer);
      drainTimer = null;
    }
  }

  // ---- Session Start / Tool Execution / Session Stop ----

  async function handleSessionStart(body) {
    if (activeSession && !body.force) {
      const err = new Error(
        `Session "${activeSession.id}" is already active. Call POST /session/stop first (or pass force: true).`,
      );
      err.status = 409;
      throw err;
    }
    if (activeSession && body.force) {
      stopBackgroundKeyframeDrain();
      try {
        await simCommand('stop_recording', {});
      } catch {}
      activeSession = null;
    }

    const title = String(body.title || 'Raspberry Harvest Trace').trim();
    const traceId = body.id ? validateTraceId(body.id) : generateTraceId(title);
    const description = String(body.description || '').trim();
    const weatherPreset = VALID_WEATHERS.has(String(body.weather || 'golden_hour'))
      ? String(body.weather || 'golden_hour')
      : 'golden_hour';
    const platformMode = body.platform === 'rover' ? 'rover' : 'quadruped';
    const plantSeed = Number.isFinite(Number(body.seed)) ? Math.round(Number(body.seed)) : 42;
    const pilotModel = String(body.pilotModel || 'Vision-Only MCP Pilot').trim();
    const taskPrompt = String(
      body.taskPrompt || 'Harvest ripe crimson raspberries using only onboard optical cameras and proprioception.',
    ).trim();

    const traceDir = path.join(tracesDir, traceId);
    const framesDir = path.join(traceDir, 'frames');
    // Never mix two recordings in one trace dir (stale PNGs of an earlier take, or two proxies given the same id)
    if (fs.existsSync(path.join(traceDir, 'trace.json')) || (fs.existsSync(framesDir) && fs.readdirSync(framesDir).length > 0)) {
      if (body.overwrite !== true) {
        const err = new Error(
          `Trace "${traceId}" already exists in ${tracesDir}. Pick another id, delete it first, or pass overwrite: true to replace it.`,
        );
        err.status = 409;
        throw err;
      }
      fs.rmSync(framesDir, { recursive: true, force: true });
      fs.rmSync(path.join(traceDir, 'trace.json'), { force: true });
    }
    fs.mkdirSync(framesDir, { recursive: true });

    // Reset simulator deterministically to requested scenario
    const resetRes = await simCommand('reset_session', {
      weather: weatherPreset,
      platform: platformMode,
      seed: plantSeed,
    });

    // Apply optional plantationPreset and/or custom plantConfig overrides cleanly after reset_session
    const requestedPreset =
      typeof body.plantationPreset === 'string' && VALID_PLANTATION_PRESETS.has(body.plantationPreset)
        ? body.plantationPreset
        : typeof body.plantConfig?.plantationPreset === 'string' &&
            VALID_PLANTATION_PRESETS.has(body.plantConfig.plantationPreset)
          ? body.plantConfig.plantationPreset
          : null;
    const requestedPlantOverrides = sanitizePlantConfig(body.plantConfig);
    if (requestedPlantOverrides) {
      delete requestedPlantOverrides.plantationPreset;
    }

    let activePlantConfig = sanitizePlantConfig(resetRes?.plantConfig);
    if (requestedPreset) {
      const presetRes = await simCommand('set_plant_config', { plantationPreset: requestedPreset });
      activePlantConfig = sanitizePlantConfig(presetRes?.plantConfig) ?? activePlantConfig;
    }
    if (requestedPlantOverrides && Object.keys(requestedPlantOverrides).length > 0) {
      const cfgRes = await simCommand('set_plant_config', requestedPlantOverrides);
      activePlantConfig = sanitizePlantConfig(cfgRes?.plantConfig) ?? activePlantConfig;
    }
    // Capture live plantConfig from simulator state (kept internal to trace metadata — zero oracle leak!)
    if (!activePlantConfig) {
      try {
        const initState = await simFetchJson('/api/sim/state', { method: 'GET' }, 30000);
        activePlantConfig = sanitizePlantConfig(initState?.plantConfig);
      } catch (err) {
        console.error(`[proxy-server] Warning: could not read initial plantConfig: ${err.message}`);
      }
    }

    // Start continuous 3D keyframe recorder in browser SimEngine
    const recStart = await simCommand('start_recording', { sessionId: traceId });
    const startWallMs = Number.isFinite(Number(recStart?.startedAtMs))
      ? Number(recStart.startedAtMs)
      : Date.now();

    const initProprio = await fetchProprioception();
    const replicate = Number.isFinite(Number(body.replicate)) ? Math.max(0, Math.round(Number(body.replicate))) : 0;
    let sensor = null;
    let initPilotProprio = initProprio;
    if (realisticSensors) {
      sensor = await createSensorSession({
        plantSeed,
        replicate,
        noiseSeedBody: body.noiseSeed,
        weather: weatherPreset,
        platform: platformMode,
      });
      sensor.init({ proprio: initProprio, simSec: initProprio.simTimeSec });
      const r0 = await sensorReadout(sensor, {
        tool: 'session_start',
        args: {},
        simRes: null,
        ok: true,
        toolEndProprio: initProprio,
      });
      initPilotProprio = r0.view.proprioception;
    }
    const initKeyframes = await drainKeyframesFromSim();
    const readyWallMs = Date.now();

    activeSession = {
      id: traceId,
      title,
      description,
      createdAt: new Date(startWallMs).toISOString(),
      pilotModel,
      taskPrompt,
      weatherPreset,
      platformMode,
      plantSeed,
      plantConfig: activePlantConfig,
      startWallMs,
      startSimTimeSec: initProprio.simTimeSec,
      lastValidSimTimeSec: initProprio.simTimeSec,
      lastValidHarvestSimTimeSec: initProprio.simTimeSec,
      lastValidHarvestStats: null,
      maxObservedBinnedCount: initProprio.harvestBin.binnedCount,
      lastEventEndWallMs: readyWallMs,
      seqCounter: 0,
      traceDir,
      framesDir,
      events: [],
      keyframes: [],
      firstThumbnailUrl: undefined,
      replicate,
      sensor,
    };

    appendKeyframes(activeSession, initKeyframes);
    startBackgroundKeyframeDrain();

    return {
      ok: true,
      traceId,
      traceDir,
      framesDir,
      traceUrl: `/traces/${traceId}/trace.json`,
      startedAtMs: startWallMs,
      scenario: {
        weatherPreset,
        platformMode,
        plantSeed,
        ...(activePlantConfig ? { plantConfig: activePlantConfig } : {}),
      },
      proprioception: initPilotProprio,
    };
  }

  async function executeRoboticTool(toolName, rawArgs) {
    if (!ROBOT_TOOL_MAP.has(toolName)) {
      const err = new Error(`Unknown tool "${toolName}". Valid tools: ${Array.from(ROBOT_TOOL_MAP.keys()).join(', ')}`);
      err.status = 400;
      throw err;
    }

    const args = rawArgs && typeof rawArgs === 'object' && !Array.isArray(rawArgs) ? rawArgs : {};
    const session = activeSession;
    const seq = session ? ++session.seqCounter : 0;

    const nowStart = Date.now();
    const tStartMs = session ? Math.max(0, nowStart - session.startWallMs) : 0;
    const thinkGapMs = session
      ? session.lastEventEndWallMs !== null
        ? Math.max(0, nowStart - session.lastEventEndWallMs)
        : Math.max(0, nowStart - session.startWallMs)
      : 0;

    const preProprio = await fetchProprioception();
    const simTimeStart = preProprio.simTimeSec;
    if (session && Number.isFinite(simTimeStart) && session.lastToolSimEndSec !== undefined) {
      if (simTimeStart < session.lastToolSimEndSec - 0.25) {
        markSimDiscontinuity(session, 'sim_time_backwards', { seq, prevSimTimeEnd: session.lastToolSimEndSec, simTimeStart });
      }
    }

    let ok = true;
    let errorMsg;
    let resultSummary = {};
    let images;
    let imageFiles;
    let postProprio = preProprio;
    let thought;
    let intent;
    let simRes = null;

    try {
      switch (toolName) {
        case 'observe': {
          const requested = Array.isArray(args.cameras)
            ? args.cameras.filter((c) => typeof c === 'string' && VALID_CAMERAS.has(c))
            : [];
          const cameras = requested.length > 0 ? requested : ['wrist', 'mast', 'front'];

          const camRes = await simFetchJson(
            `/api/sim/cameras?ids=${encodeURIComponent(cameras.join(','))}&format=png`,
            { method: 'GET' },
            65000,
          );
          const captured = camRes.cameras ?? camRes.result?.cameras ?? {};

          const targetFramesDir = session
            ? session.framesDir
            : path.join(tracesDir, '_live_scratch', 'frames');
          fs.mkdirSync(targetFramesDir, { recursive: true });

          const stepTag = session ? `step_${String(seq).padStart(3, '0')}` : `live_${Date.now()}`;
          images = {};
          imageFiles = {};
          const cameraMeta = {};

          for (const camId of cameras) {
            const shot = captured[camId];
            if (!shot?.dataUrl) continue;
            const decoded = decodeDataUrl(shot.dataUrl);
            if (!decoded) continue;

            // Always save with .png extension (bridge captures image/png when format=png)
            const fileName = `${stepTag}_${camId}.png`;
            const absPath = path.join(targetFramesDir, fileName);
            fs.writeFileSync(absPath, decoded.buffer);

            const publicUrl = session
              ? `/traces/${session.id}/frames/${fileName}`
              : `/traces/_live_scratch/frames/${fileName}`;

            images[camId] = publicUrl;
            imageFiles[camId] = absPath;
            cameraMeta[camId] = {
              width: shot.width ?? null,
              height: shot.height ?? null,
              effectiveFocusM: round3(Number(shot.effectiveFocusM ?? 0)),
              format: decoded.format,
              bytes: decoded.buffer.length,
            };
          }

          if (session && !session.firstThumbnailUrl) {
            session.firstThumbnailUrl = images.mast || images.wrist || images.front;
          }

          postProprio = camRes.proprioception
            ? sanitizeProprioception(camRes.proprioception)
            : await fetchProprioception();
          resultSummary = {
            camerasCaptured: Object.keys(images),
            cameraMeta,
            wristRangefinderM: postProprio.wristRangefinderM,
          };
          break;
        }

        case 'move_arm_camera_delta': {
          const payload = {
            ...(Number.isFinite(Number(args.forward_m)) ? { forward_m: Number(args.forward_m) } : {}),
            ...(Number.isFinite(Number(args.right_m)) ? { right_m: Number(args.right_m) } : {}),
            ...(Number.isFinite(Number(args.up_m)) ? { up_m: Number(args.up_m) } : {}),
            ...(Number.isFinite(Number(args.dpitch)) ? { dpitch: Number(args.dpitch) } : {}),
            ...(Number.isFinite(Number(args.droll)) ? { droll: Number(args.droll) } : {}),
            ...(Number.isFinite(Number(args.speed)) ? { speed: Number(args.speed) } : {}),
            waitSettle: true,
          };
          const res = await simCommand('move_arm_camera_delta', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = stripOracleFields({
            reachable: res?.reachable ?? postProprio.arm.ikReachable,
            ikErrorM: round4(Number(res?.ikErrorM ?? res?.errorM ?? postProprio.arm.ikErrorM)),
            isSettled: postProprio.arm.isSettled,
            trackingErrorM: postProprio.arm.trackingErrorM,
            ...armCollisionSummary(res, postProprio),
            targetPosRobotFrame: postProprio.arm.targetPosRobotFrame,
            eePosRobotFrame: postProprio.arm.eePosRobotFrame,
            wristRangefinderM: postProprio.wristRangefinderM,
            isHoldingObject: postProprio.hand.isHoldingObject,
            fingerContacts: postProprio.hand.fingerContacts,
          });
          break;
        }

        case 'move_arm_delta': {
          const payload = {
            ...(Number.isFinite(Number(args.dx)) ? { dx: Number(args.dx) } : {}),
            ...(Number.isFinite(Number(args.dy)) ? { dy: Number(args.dy) } : {}),
            ...(Number.isFinite(Number(args.dz)) ? { dz: Number(args.dz) } : {}),
            ...(Number.isFinite(Number(args.dpitch)) ? { dpitch: Number(args.dpitch) } : {}),
            ...(Number.isFinite(Number(args.droll)) ? { droll: Number(args.droll) } : {}),
            ...(Number.isFinite(Number(args.speed)) ? { speed: Number(args.speed) } : {}),
            waitSettle: true,
          };
          const res = await simCommand('move_arm_delta', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = stripOracleFields({
            reachable: res?.reachable ?? postProprio.arm.ikReachable,
            ikErrorM: round4(Number(res?.ikErrorM ?? res?.errorM ?? postProprio.arm.ikErrorM)),
            isSettled: postProprio.arm.isSettled,
            trackingErrorM: postProprio.arm.trackingErrorM,
            ...armCollisionSummary(res, postProprio),
            targetPosRobotFrame: postProprio.arm.targetPosRobotFrame,
            eePosRobotFrame: postProprio.arm.eePosRobotFrame,
            wristRangefinderM: postProprio.wristRangefinderM,
            isHoldingObject: postProprio.hand.isHoldingObject,
            fingerContacts: postProprio.hand.fingerContacts,
          });
          break;
        }

        case 'move_arm_ik': {
          const x = Number(args.x);
          const y = Number(args.y);
          const z = Number(args.z);
          if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
            throw new Error('move_arm_ik requires finite numeric x, y, z in robot-base frame');
          }
          const payload = {
            x,
            y,
            z,
            frame: 'robot',
            ...(Number.isFinite(Number(args.pitch)) ? { pitch: Number(args.pitch) } : {}),
            ...(Number.isFinite(Number(args.roll)) ? { roll: Number(args.roll) } : {}),
            ...(Number.isFinite(Number(args.speed)) ? { speed: Number(args.speed) } : {}),
            waitSettle: true,
          };
          const res = await simCommand('move_arm_ik', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = stripOracleFields({
            reachable: res?.reachable ?? postProprio.arm.ikReachable,
            ikErrorM: round4(Number(res?.ikErrorM ?? res?.errorM ?? postProprio.arm.ikErrorM)),
            isSettled: postProprio.arm.isSettled,
            trackingErrorM: postProprio.arm.trackingErrorM,
            ...armCollisionSummary(res, postProprio),
            targetPosRobotFrame: postProprio.arm.targetPosRobotFrame,
            eePosRobotFrame: postProprio.arm.eePosRobotFrame,
            wristRangefinderM: postProprio.wristRangefinderM,
            isHoldingObject: postProprio.hand.isHoldingObject,
            fingerContacts: postProprio.hand.fingerContacts,
          });
          break;
        }

        case 'set_arm_joints': {
          const payload = { waitSettle: true };
          let count = 0;
          for (const j of VALID_JOINTS) {
            if (args[j] !== undefined && Number.isFinite(Number(args[j]))) {
              payload[j] = Number(args[j]);
              count++;
            }
          }
          if (count === 0) {
            throw new Error(`set_arm_joints requires at least one joint angle (${VALID_JOINTS.join(', ')})`);
          }
          const res = await simCommand('set_arm_joints', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = {
            jointsRad: postProprio.arm.jointsRad,
            isSettled: postProprio.arm.isSettled,
            trackingErrorM: postProprio.arm.trackingErrorM,
            ...armCollisionSummary(res, postProprio),
            eePosRobotFrame: postProprio.arm.eePosRobotFrame,
            isHoldingObject: postProprio.hand.isHoldingObject,
          };
          break;
        }

        case 'set_hand_grasp': {
          const preset = String(args.preset ?? '').trim();
          if (!VALID_PRESETS.has(preset)) {
            throw new Error(`Invalid preset "${preset}". Must be one of: ${Array.from(VALID_PRESETS).join(', ')}`);
          }
          const payload = {
            preset,
            ...(Number.isFinite(Number(args.closure)) ? { closure: Number(args.closure) } : {}),
            ...(Number.isFinite(Number(args.compliance)) ? { compliance: Number(args.compliance) } : {}),
            waitSettle: true,
          };
          const res = await simCommand('hand_grasp_preset', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = {
            preset: postProprio.hand.preset,
            compliance: postProprio.hand.compliance,
            isHoldingObject: postProprio.hand.isHoldingObject,
            fingerContacts: postProprio.hand.fingerContacts,
            maxFingerLoad: postProprio.hand.maxFingerLoad,
            gripSqueezeForceN: postProprio.hand.gripSqueezeForceN,
            binnedCount: postProprio.harvestBin.binnedCount,
            // Fingers closing onto a rigid wire/rim stop there (finger-only confirmed stall; arm state as arm*)
            ...handCollisionSummary(res, postProprio),
          };
          break;
        }

        case 'set_hand_fingers': {
          const payload = { waitSettle: true };
          if (Number.isFinite(Number(args.compliance))) {
            payload.compliance = Number(args.compliance);
          }
          for (const f of VALID_FINGERS) {
            const val = args[f];
            if (typeof val === 'number' && Number.isFinite(val)) {
              payload[f] = val;
            } else if (val && typeof val === 'object') {
              payload[f] = {
                ...(Number.isFinite(Number(val.flex)) ? { flex: Number(val.flex) } : {}),
                ...(Number.isFinite(Number(val.abduct)) ? { abduct: Number(val.abduct) } : {}),
                ...(Number.isFinite(Number(val.compliance)) ? { compliance: Number(val.compliance) } : {}),
              };
            }
          }
          const res = await simCommand('set_hand_fingers', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = {
            preset: postProprio.hand.preset,
            compliance: postProprio.hand.compliance,
            isHoldingObject: postProprio.hand.isHoldingObject,
            fingerContacts: postProprio.hand.fingerContacts,
            maxFingerLoad: postProprio.hand.maxFingerLoad,
            gripSqueezeForceN: postProprio.hand.gripSqueezeForceN,
            ...handCollisionSummary(res, postProprio),
          };
          break;
        }

        case 'move_base': {
          const payload = {
            ...(Number.isFinite(Number(args.vx)) ? { vx: Number(args.vx) } : {}),
            ...(Number.isFinite(Number(args.vy)) ? { vy: Number(args.vy) } : {}),
            ...(Number.isFinite(Number(args.yawRate)) ? { yawRate: Number(args.yawRate) } : {}),
            ...(Number.isFinite(Number(args.durationMs)) ? { durationMs: Number(args.durationMs) } : {}),
            ...(Number.isFinite(Number(args.bodyHeight)) ? { bodyHeight: Number(args.bodyHeight) } : {}),
            ...(Number.isFinite(Number(args.bodyPitch)) ? { bodyPitch: Number(args.bodyPitch) } : {}),
            waitSettle: true,
            // Realistic profiles (no bump sensor): the sim waits the full commanded duration whether or not the base
            // is held at a contact (sim-time pad; the wall-clock floor below only covers the reply itself)
            ...(realisticSensors && sensorCfg.baseLatencyPad !== false ? { fixedWait: true } : {}),
          };
          const res = await simCommand('move_base', payload, 75000);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          // Base motion (drive / strafe / yaw / posture) stops dead at rigid contact of the carried arm/hand or the
          // platform itself; surface it so the pilot backs off instead of re-driving into the post/wire.
          const baseBlocked = Boolean(res?.blockedByCollision ?? postProprio.base.blockedByCollision);
          const baseContactLink = baseBlocked ? sanitizeContactLink(res?.contactLink) : null;
          resultSummary = {
            mode: postProprio.base.mode,
            odometryPos: postProprio.base.odometryPos,
            yawRad: postProprio.base.yawRad,
            bodyHeightM: postProprio.base.bodyHeightM,
            bodyPitchRad: postProprio.base.bodyPitchRad,
            binnedCount: postProprio.harvestBin.binnedCount,
            blockedByCollision: baseBlocked,
            contactRole: baseBlocked
              ? (sanitizeContactRole(res?.contactRole) ?? postProprio.base.contactRole ?? 'obstacle')
              : null,
            ...(baseContactLink ? { contactLink: baseContactLink } : {}),
            // The rover cannot strafe: a vy request is ignored (the sim returns a fixed note string)
            ...(postProprio.base.mode === 'rover' && Number.isFinite(Number(args.vy)) && Math.abs(Number(args.vy)) > 1e-9
              ? { note: 'vy ignored: the rover cannot strafe (use yawRate + vx)' }
              : {}),
          };
          break;
        }

        case 'set_camera_optics': {
          const camera = String(args.camera ?? '').trim();
          if (!VALID_CAMERAS.has(camera)) {
            throw new Error(`Invalid camera "${camera}". Must be one of: wrist, mast, front`);
          }
          const payload = {
            camera,
            id: camera,
            ...(Number.isFinite(Number(args.fStop)) ? { fStop: Number(args.fStop) } : {}),
            ...(Number.isFinite(Number(args.focusDistanceM)) ? { focusDistanceM: Number(args.focusDistanceM) } : {}),
            ...(typeof args.autofocus === 'boolean' ? { autofocus: args.autofocus } : {}),
            ...(Number.isFinite(Number(args.exposureEv)) ? { exposureEv: Number(args.exposureEv) } : {}),
            ...(Number.isFinite(Number(args.focalLengthMm)) ? { focalLengthMm: Number(args.focalLengthMm) } : {}),
          };
          const res = await simCommand('set_camera_optics', payload);
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = {
            camera,
            optics: postProprio.cameras[camera],
            // Out-of-range values are clamped by the camera: say so with the applied value (never silently)
            ...(Array.isArray(res?.warnings) && res.warnings.length > 0 ? { warnings: res.warnings.map(String) } : {}),
          };
          break;
        }

        case 'set_wrist_led': {
          const on = Boolean(args.on);
          const res = await simCommand('set_wrist_led', { on });
          simRes = res;
          postProprio = res?.proprioception
            ? sanitizeProprioception(res.proprioception)
            : await fetchProprioception();
          resultSummary = {
            wristLedOn: postProprio.arm.wristLedOn,
          };
          break;
        }

        case 'record_thought': {
          const text = String(args.thought ?? '').trim();
          if (!text) {
            throw new Error('record_thought requires a non-empty "thought" string');
          }
          thought = text;
          intent = typeof args.intent === 'string' && args.intent.trim() ? args.intent.trim() : undefined;
          postProprio = preProprio;
          resultSummary = {
            recorded: true,
            ...(intent ? { intent } : {}),
          };
          break;
        }

        default:
          throw new Error(`Unhandled tool: ${toolName}`);
      }
    } catch (err) {
      ok = false;
      errorMsg = err instanceof Error ? err.message : String(err);
      resultSummary = { error: errorMsg };
    }

    // Realistic sensor profiles: one readout (wrist depth + telemetry) -> the pilot view; the full view becomes truth
    let pilot = null;
    if (realisticSensors) {
      // Outside a recording session one persistent sensor state serves every call (odometry origin = first call)
      const sensor =
        session?.sensor ??
        (looseSensor ??= await createSensorSession({
          plantSeed: 0,
          replicate: 0,
          noiseSeedBody: null,
          weather: 'golden_hour',
          platform: postProprio.base.mode,
        }));
      if (!sensor.odo) sensor.init({ proprio: postProprio, simSec: postProprio.simTimeSec });
      const { view, readProprio, tele } = await sensorReadout(sensor, {
        tool: toolName,
        args,
        simRes,
        ok,
        toolEndProprio: postProprio,
      });
      const fullCameraMeta = resultSummary?.cameraMeta;
      const summary = sensor.summarize(toolName, ok, view, {
        errorMsg,
        camerasCaptured: resultSummary?.camerasCaptured,
        cameraMeta: fullCameraMeta
          ? Object.fromEntries(
              Object.entries(fullCameraMeta).map(([cid, m]) => [
                cid,
                { width: m.width, height: m.height, format: m.format, bytes: m.bytes },
              ]),
            )
          : undefined,
        reachable: resultSummary?.reachable,
        ikErrorM: resultSummary?.ikErrorM,
        note: resultSummary?.note,
        camera: resultSummary?.camera,
        warnings: resultSummary?.warnings,
        intent,
      });
      pilot = {
        summary: stripRealisticFields(stripOracleFields(summary)),
        proprioception: stripRealisticFields(stripOracleFields(view.proprioception)),
        truth: buildTruth({ postProprio, fullSummary: resultSummary, readProprio, tele, view }),
      };
      // Reply latency must not reveal hidden state: the sim ends a hand wait as soon as a released berry lands in
      // the bin (and a closing wait when the fingers settle), an arm wait early on a confirmed stall (or extends
      // move_arm_delta > 2 cm into 1.5 cm waypoints on rigid contact), and a move_base wait when the base is blocked.
      // Pad to a fixed/command-derived floor like a host with a fixed command period would.
      let floorMs = 0;
      if (toolName === 'set_hand_grasp' || toolName === 'set_hand_fingers') floorMs = sensorCfg.handLatencyFloorMs;
      const armFloorMs = computeArmLatencyFloorMs(toolName, args, sensorCfg.armLatencyFloorMs);
      if (armFloorMs > floorMs) floorMs = armFloorMs;
      if (toolName === 'move_base' && sensorCfg.baseLatencyPad) {
        const d = Number(args.durationMs);
        floorMs = Math.max(100, Math.min(3000, Number.isFinite(d) ? d : 600)) + 300;
      }
      // The keyframe drain runs INSIDE the padded window: its size grows with scene activity (a squeezed berry, a
      // berry falling at 60 Hz), so draining after the pad would add a ~15-20 ms state-dependent delay
      if (session) {
        const drained = await drainKeyframesFromSim();
        appendKeyframes(session, drained);
      }
      const elapsed = Date.now() - nowStart;
      if (floorMs > elapsed) await sleepMs(floorMs - elapsed);
    }

    // Drain newly buffered continuous 3D keyframes after executing the tool (realistic profiles drained above)
    if (session && !pilot) {
      const drained = await drainKeyframesFromSim();
      appendKeyframes(session, drained);
    }

    const nowEnd = Date.now();
    const tEndMs = session ? Math.max(tStartMs, nowEnd - session.startWallMs) : 0;
    const durationMs = Math.max(0, tEndMs - tStartMs);
    const simTimeEnd = postProprio.simTimeSec;

    if (session) {
      if (Number.isFinite(simTimeEnd) && Number.isFinite(simTimeStart) && simTimeEnd < simTimeStart - 0.25) {
        markSimDiscontinuity(session, 'sim_time_backwards', { seq, simTimeStart, simTimeEnd });
      }
      if (Number.isFinite(simTimeEnd)) session.lastToolSimEndSec = simTimeEnd;
      session.lastEventEndWallMs = nowEnd;
      updateCachedSessionMetrics(
        session,
        Math.max(simTimeStart, simTimeEnd),
        null,
        postProprio.harvestBin?.binnedCount,
      );
      const event = {
        seq,
        tool: toolName,
        args: stripOracleFields(args),
        // Realistic profiles: resultSummary / proprioception = exactly what the pilot saw; truth = the full view
        resultSummary: pilot ? pilot.summary : stripOracleFields(resultSummary),
        proprioception: pilot ? pilot.proprioception : postProprio,
        ...(pilot ? { truth: pilot.truth } : {}),
        ...(thought ? { thought } : {}),
        ...(intent ? { intent } : {}),
        tStartMs,
        tEndMs,
        durationMs,
        thinkGapMs,
        simTimeStart,
        simTimeEnd,
        ...(images && Object.keys(images).length > 0 ? { images } : {}),
        ok,
        ...(errorMsg ? { error: errorMsg } : {}),
      };
      session.events.push(event);
    }

    if (pilot) {
      // Realistic reply: no contact flags, no timing fields (the trace keeps them), pilot view only
      return stripRealisticFields(
        stripOracleFields({
          ok,
          ...(errorMsg ? { error: errorMsg } : {}),
          ...(session?.discontinuities?.length
            ? {
                warning:
                  'The simulator restarted during this recording (scene reset); the trace will be stored as aborted. Stop the session and start a new one.',
              }
            : {}),
          recording: Boolean(session),
          traceId: session?.id ?? null,
          seq,
          tool: toolName,
          thinkGapMs,
          ...(thought ? { thought } : {}),
          ...(intent ? { intent } : {}),
          ...(images && Object.keys(images).length > 0 ? { images, imageFiles } : {}),
          resultSummary: pilot.summary,
          proprioception: pilot.proprioception,
        }),
      );
    }

    return stripOracleFields({
      ok,
      ...(errorMsg ? { error: errorMsg } : {}),
      ...(resultSummary?.blockedByCollision
        ? { blockedByCollision: true, contactRole: resultSummary.contactRole ?? null }
        : {}),
      ...(session?.discontinuities?.length
        ? {
            warning:
              'The simulator restarted during this recording (scene reset); the trace will be stored as aborted. Stop the session and start a new one.',
          }
        : {}),
      recording: Boolean(session),
      traceId: session?.id ?? null,
      seq,
      tool: toolName,
      tStartMs,
      tEndMs,
      durationMs,
      thinkGapMs,
      simTimeStart,
      simTimeEnd,
      ...(thought ? { thought } : {}),
      ...(intent ? { intent } : {}),
      ...(images && Object.keys(images).length > 0 ? { images, imageFiles } : {}),
      resultSummary,
      proprioception: postProprio,
    });
  }

  function pilotStopMeta(meta) {
    const m = { ...redactTraceForPilot({ meta }).meta };
    for (const k of SENSOR_META_KEYS) delete m[k];
    if (realisticSensors) {
      delete m.finalHarvestStats;
      return stripRealisticFields(m);
    }
    return m;
  }

  async function handleSessionStop(body) {
    if (!activeSession) {
      const err = new Error('No active recording session to stop.');
      err.status = 409;
      throw err;
    }

    const session = activeSession;
    stopBackgroundKeyframeDrain();

    // Stop browser TraceRecorder & collect all remaining buffered keyframes (pre-stop drain first: it tells whether
    // the page was still recording, i.e. whether it was reset under the session)
    let stopHarvestFallback = null;
    let stopRecordingWasInactive = false;
    try {
      // Was the page still recording? (a reload / HMR reset turns the recorder off and stop returns nothing)
      try {
        const st = await simFetchJson('/api/sim/keyframes', { method: 'GET' }, 30000);
        const rec = st?.recording ?? st?.result?.recording;
        const kfs = Array.isArray(st?.keyframes) ? st.keyframes : Array.isArray(st?.result?.keyframes) ? st.result.keyframes : [];
        appendKeyframes(session, kfs);
        if (rec === false) stopRecordingWasInactive = true;
      } catch {}
      session.stopping = true;
      const stopRes = await simCommand('stop_recording', {});
      const stopKfs = Array.isArray(stopRes?.keyframes) ? stopRes.keyframes : [];
      appendKeyframes(session, stopKfs);
      if (stopRes?.finalHarvestStats) {
        stopHarvestFallback = stopRes.finalHarvestStats;
      }
    } catch (err) {
      console.error(`[proxy-server] Warning: stop_recording failed: ${err.message}`);
    }
    const finalDrained = await drainKeyframesFromSim();
    appendKeyframes(session, finalDrained);

    // Fetch full ground-truth audit snapshot ONLY at session stop for trace metadata card
    let auditState = null;
    try {
      auditState = await simFetchJson('/api/sim/state', { method: 'GET' }, 30000);
    } catch (err) {
      console.error(`[proxy-server] Warning: could not fetch final audit state: ${err.message}`);
    }

    const nowStop = Date.now();
    const rawTotalWallMs = Math.max(
      0,
      nowStop - session.startWallMs,
      session.events.length > 0 ? session.events[session.events.length - 1].tEndMs : 0,
      session.keyframes.length > 0 ? session.keyframes[session.keyframes.length - 1].wallTimeMs : 0,
    );
    const rawTrailingGapMs =
      session.lastEventEndWallMs !== null ? Math.max(0, nowStop - session.lastEventEndWallMs) : rawTotalWallMs;

    const maxKfSimSec = session.keyframes.reduce(
      (m, kf) => (Number.isFinite(Number(kf?.simTimeSec)) ? Math.max(m, Number(kf.simTimeSec)) : m),
      session.startSimTimeSec,
    );
    const maxEventSimSec = session.events.reduce(
      (m, ev) =>
        Math.max(
          m,
          Number.isFinite(Number(ev?.simTimeEnd)) ? Number(ev.simTimeEnd) : m,
          Number.isFinite(Number(ev?.simTimeStart)) ? Number(ev.simTimeStart) : m,
        ),
      session.startSimTimeSec,
    );
    const auditSimSec = Number.isFinite(Number(auditState?.simTimeSec)) ? Number(auditState.simTimeSec) : 0;
    const finalSimTimeSec = Math.max(
      auditSimSec,
      session.lastValidSimTimeSec,
      maxKfSimSec,
      maxEventSimSec,
      session.startSimTimeSec,
    );
    const totalSimDurationSec = round3(Math.max(0, finalSimTimeSec - session.startSimTimeSec));

    const {
      events: playbackEvents,
      keyframes: playbackKeyframes,
      totalWallDurationMs,
      totalThinkMs,
      totalActionMs,
    } = synthesizeRealisticTimeline(
      session.events,
      session.keyframes,
      rawTotalWallMs,
      rawTrailingGapMs,
      finalSimTimeSec,
    );

    const normAuditHarvest = normalizeHarvestStats(auditState?.harvest);
    const normStopHarvest = normalizeHarvestStats(stopHarvestFallback);
    const latestKfHarvest = normalizeHarvestStats(
      playbackKeyframes[playbackKeyframes.length - 1]?.harvestStats,
    );
    const auditIsConsistent =
      Boolean(normAuditHarvest) &&
      auditSimSec >= session.lastValidSimTimeSec - 0.5 &&
      normAuditHarvest.binnedCount >= session.maxObservedBinnedCount;
    const stopIsConsistent =
      Boolean(normStopHarvest) && normStopHarvest.binnedCount >= session.maxObservedBinnedCount;

    const chosenHarvest =
      (auditIsConsistent ? normAuditHarvest : null) ??
      (stopIsConsistent ? normStopHarvest : null) ??
      session.lastValidHarvestStats ??
      latestKfHarvest ??
      normStopHarvest ??
      normAuditHarvest ?? {
        ripeTotal: 0,
        totalBerries: 0,
        pickedCount: 0,
        binnedCount: 0,
        bruisedCount: 0,
        droppedCount: 0,
        averageQuality: 100,
      };

    const finalHarvestStats = {
      ...chosenHarvest,
      binnedCount: Math.max(chosenHarvest.binnedCount, session.maxObservedBinnedCount),
      pickedCount: Math.max(chosenHarvest.pickedCount, chosenHarvest.binnedCount, session.maxObservedBinnedCount),
    };

    const discontinuities = Array.isArray(session.discontinuities) ? session.discontinuities : [];
    if (stopRecordingWasInactive) {
      discontinuities.push({ reason: 'recorder_inactive_at_stop' });
    }
    const status = body.status === 'aborted' || discontinuities.length > 0 ? 'aborted' : 'completed';
    const summary = typeof body.summary === 'string' && body.summary.trim() ? body.summary.trim() : undefined;

    const finalPlantConfig = session.plantConfig ?? sanitizePlantConfig(auditState?.plantConfig);
    const meta = {
      id: session.id,
      title: session.title,
      description: session.description,
      createdAt: session.createdAt,
      pilotModel: session.pilotModel,
      taskPrompt: session.taskPrompt,
      weatherPreset: session.weatherPreset,
      ...(auditState?.weather ? { weatherConfig: auditState.weather } : {}),
      platformMode: session.platformMode,
      plantSeed: session.plantSeed,
      ...(finalPlantConfig ? { plantConfig: finalPlantConfig } : {}),
      totalWallDurationMs,
      totalSimDurationSec,
      totalThinkMs,
      totalActionMs,
      toolCallCount: playbackEvents.length,
      finalHarvestStats,
      status,
      ...(discontinuities.length > 0
        ? {
            discontinuous: true,
            warnings: [
              `simulator reset during recording (${discontinuities.map((d) => d.reason).join(', ')}): events/keyframes after it belong to a different scene`,
            ],
          }
        : {}),
      ...(summary ? { summary } : {}),
      // Sensor-profile stamp (A/B pairing): same engineHash + specTemplateHash across arms, specHash per profile
      sensorProfile: sensorCfg.profile,
      extraSensors: sensorCfg.extraSensors,
      noiseSeed: session.sensor ? session.sensor.noiseSeed : null,
      specHash: pilotSpec.specHash,
      engineHash,
      sensorConfig: {
        replicate: session.replicate ?? 0,
        specTemplateHash: pilotSpec.specTemplateHash,
        sensorModelVersion: SENSOR_MODEL_VERSION,
        ...(realisticSensors
          ? {
              tofRoiDiagDeg: sensorCfg.tofRoiDiagDeg,
              handLatencyFloorMs: sensorCfg.handLatencyFloorMs,
              armLatencyFloorMs: sensorCfg.armLatencyFloorMs,
              baseLatencyPad: sensorCfg.baseLatencyPad,
            }
          : {}),
      },
    };

    const recordedTrace = {
      version: 1,
      meta,
      events: playbackEvents,
      keyframes: playbackKeyframes,
    };

    const tracePath = path.join(session.traceDir, 'trace.json');
    const rand = Math.random().toString(36).slice(2, 8);
    const tmpTracePath = path.join(session.traceDir, `.trace.json.tmp.${process.pid}.${Date.now()}.${rand}`);
    fs.writeFileSync(tmpTracePath, JSON.stringify(recordedTrace) + '\n', 'utf8');
    fs.renameSync(tmpTracePath, tracePath);

    const traceUrl = `/traces/${session.id}/trace.json`;
    // The trace is safely on disk: the session is over even if the shared index update below fails
    activeSession = null;
    let indexWarning;
    try {
      rebuildTraceIndex(tracesDir, { [path.basename(session.traceDir)]: buildIndexEntryFromTrace(path.basename(session.traceDir), recordedTrace) });
    } catch (err) {
      indexWarning = `trace saved, but index.json was not updated (${err.message}); it is rebuilt on the next stop / proxy start`;
      console.error(`[proxy-server] Warning: ${indexWarning}`);
    }

    return {
      ok: true,
      traceId: meta.id,
      tracePath,
      traceUrl,
      indexPath: path.join(tracesDir, 'index.json'),
      eventCount: recordedTrace.events.length,
      ...(realisticSensors ? {} : { keyframeCount: recordedTrace.keyframes.length }),
      ...(indexWarning ? { warning: indexWarning } : {}),
      ...(meta.discontinuous ? { discontinuous: true, status: meta.status } : {}),
      // The stop reply goes back to the pilot: trace.json keeps full stats, the reply only the bin count (none in the
      // realistic profiles: the real robot has no bin counter). The sensor stamp stays in trace.json only.
      meta: pilotStopMeta(meta),
    };
  }

  // ---- HTTP Request Router ----

  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url || '/', `http://127.0.0.1:${port}`);
      const pathname = url.pathname;
      const method = req.method || 'GET';

      if (method === 'OPTIONS') {
        setCors(res);
        res.statusCode = 204;
        res.end();
        return;
      }

      if (pathname === '/health' && method === 'GET') {
        let simHealth = null;
        try {
          simHealth = await simFetchJson('/api/sim/health', { method: 'GET' }, 4000);
        } catch (err) {
          simHealth = { ok: false, error: err instanceof Error ? err.message : String(err) };
        }
        sendJson(res, 200, {
          ok: true,
          proxyPort: port,
          simUrl: cleanSimUrl,
          ...(realisticSensors ? { sensorProfile: sensorCfg.profile, extraSensors: sensorCfg.extraSensors } : {}),
          simHealth,
          activeSession: activeSession
            ? {
                id: activeSession.id,
                title: activeSession.title,
                events: activeSession.events.length,
                // The keyframe count grows at 60 Hz while a berry falls: hidden from realistic-profile pilots
                ...(realisticSensors ? {} : { keyframes: activeSession.keyframes.length }),
                elapsedWallMs: Math.max(0, Date.now() - activeSession.startWallMs),
              }
            : null,
        });
        return;
      }

      if (pathname === '/spec' && method === 'GET') {
        sendJson(res, 200, {
          ok: true,
          hardware: pilotSpec.hardware,
          tools: pilotSpec.tools,
        });
        return;
      }

      // The active sensor profile and its pilot spec (robot-cli spec / mcp-server read it, so the documentation a
      // pilot gets always matches what this proxy returns)
      if (pathname === '/spec/profile' && method === 'GET') {
        sendJson(res, 200, {
          ok: true,
          sensorProfile: pilotSpec.profile,
          extraSensors: pilotSpec.extraSensors,
          specHash: pilotSpec.specHash,
          specTemplateHash: pilotSpec.specTemplateHash,
          text: pilotSpec.text,
          hardware: pilotSpec.hardware,
          tools: pilotSpec.tools,
        });
        return;
      }

      if (pathname === '/proprioception' && method === 'GET') {
        if (realisticSensors) {
          const proprioception = await enqueue(async () => {
            const postProprio = await fetchProprioception();
            const sensor =
              activeSession?.sensor ??
              (looseSensor ??= await createSensorSession({
                plantSeed: 0,
                replicate: 0,
                noiseSeedBody: null,
                weather: 'golden_hour',
                platform: postProprio.base.mode,
              }));
            if (!sensor.odo) sensor.init({ proprio: postProprio, simSec: postProprio.simTimeSec });
            const { view } = await sensorReadout(sensor, {
              tool: 'proprioception',
              args: {},
              simRes: null,
              ok: true,
              toolEndProprio: postProprio,
            });
            return stripRealisticFields(stripOracleFields(view.proprioception));
          });
          sendJson(res, 200, { ok: true, proprioception });
          return;
        }
        const proprioception = await enqueue(() => fetchProprioception());
        sendJson(res, 200, { ok: true, proprioception });
        return;
      }

      if (pathname === '/session/start' && method === 'POST') {
        const body = await readJsonBody(req);
        const result = await enqueue(() => handleSessionStart(body));
        sendJson(res, 200, result);
        return;
      }

      if (pathname === '/session/stop' && method === 'POST') {
        const body = await readJsonBody(req);
        const result = await enqueue(() => handleSessionStop(body));
        sendJson(res, 200, result);
        return;
      }

      if (pathname.startsWith('/tool/') && method === 'POST') {
        const toolName = decodeURIComponent(pathname.slice('/tool/'.length)).replace(/\/+$/, '');
        const body = await readJsonBody(req);
        const result = await enqueue(() => executeRoboticTool(toolName, body));
        sendJson(res, result.ok ? 200 : 400, result);
        return;
      }

      // Trace listings/downloads are pilot-reachable: oracle ground truth (berry poses, cane deformation,
      // pick/bruise/quality stats) is redacted unless explicitly requested with ?oracle=1 (offline analysis only).
      const wantOracle = url.searchParams.get('oracle') === '1';
      if (denyTraceReads && pathname.startsWith('/traces') && method === 'GET') {
        sendJson(res, 403, { ok: false, error: 'Trace reads are disabled on this proxy (--deny-trace-reads)' });
        return;
      }

      if (pathname === '/traces' && method === 'GET') {
        const index = withIndexLock(tracesDir, () => readIndexFileUnlocked(tracesDir));
        const traces = wantOracle ? index.traces : index.traces.map((t) => redactTraceForPilot(t));
        sendJson(res, 200, { ok: true, ...index, traces });
        return;
      }

      if (pathname.startsWith('/traces/') && method === 'GET') {
        const traceId = validateTraceId(decodeURIComponent(pathname.slice('/traces/'.length)).replace(/\/+$/, ''));
        const traceFile = path.join(tracesDir, traceId, 'trace.json');
        if (!fs.existsSync(traceFile)) {
          sendJson(res, 404, { ok: false, error: `Trace "${traceId}" not found` });
          return;
        }
        const trace = JSON.parse(fs.readFileSync(traceFile, 'utf8'));
        sendJson(res, 200, { ok: true, trace: wantOracle ? trace : redactTraceForPilot(trace) });
        return;
      }

      if (pathname.startsWith('/traces/') && method === 'DELETE') {
        const traceId = validateTraceId(decodeURIComponent(pathname.slice('/traces/'.length)).replace(/\/+$/, ''));
        if (activeSession?.id === traceId) {
          sendJson(res, 409, { ok: false, error: `Cannot delete active session "${traceId}" while recording` });
          return;
        }
        const dir = path.join(tracesDir, traceId);
        const existedDir = fs.existsSync(dir);
        if (existedDir) {
          fs.rmSync(dir, { recursive: true, force: true });
        }
        const before = withIndexLock(tracesDir, () => readIndexFileUnlocked(tracesDir).traces.some((t) => t?.id === traceId));
        rebuildTraceIndex(tracesDir);
        if (!existedDir && !before) {
          sendJson(res, 404, { ok: false, error: `Trace "${traceId}" not found` });
          return;
        }
        sendJson(res, 200, { ok: true, deleted: traceId });
        return;
      }

      sendJson(res, 404, { ok: false, error: `Not found: ${method} ${pathname}` });
    } catch (err) {
      const status = Number(err?.status) || 500;
      sendJson(res, status, {
        ok: false,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  });

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => {
      server.off('error', reject);
      resolve();
    });
  });

  const stop = async () => {
    stopBackgroundKeyframeDrain();
    await new Promise((resolve) => server.close(() => resolve()));
  };

  return {
    port,
    url: `http://127.0.0.1:${port}`,
    simUrl: cleanSimUrl,
    tracesDir,
    sensorProfile: sensorCfg.profile,
    extraSensors: sensorCfg.extraSensors,
    specHash: pilotSpec.specHash,
    engineHash,
    server,
    stop,
  };
}

async function main() {
  const opts = parseCliArgs(process.argv.slice(2));
  const proxy = await startProxyServer(opts);
  console.log(
    `[proxy-server] READY url=${proxy.url} simUrl=${proxy.simUrl} tracesDir=${proxy.tracesDir}` +
      (proxy.sensorProfile !== 'full'
        ? ` sensorProfile=${proxy.sensorProfile} extraSensors=${proxy.extraSensors.join(',') || '-'} specHash=${proxy.specHash}`
        : ''),
  );

  let closing = false;
  const shutdown = async (signal) => {
    if (closing) return;
    closing = true;
    console.error(`[proxy-server] Shutting down (${signal}) on port ${proxy.port}...`);
    await proxy.stop();
    process.exit(0);
  };

  process.on('SIGINT', () => void shutdown('SIGINT'));
  process.on('SIGTERM', () => void shutdown('SIGTERM'));
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main().catch((err) => {
    console.error(`[proxy-server] FATAL: ${err instanceof Error ? err.stack || err.message : String(err)}`);
    process.exit(1);
  });
}
