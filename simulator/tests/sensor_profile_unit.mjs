#!/usr/bin/env node
// Unit checks of the proxy sensor-profile models (no simulator needed):
//   node tests/sensor_profile_unit.mjs [--base-spec <path to a compatible reference tools-spec.mjs>]
// Exit code 1 on any failed check.

import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { decodePng, encodePng } from '../proxy/png-decode.mjs';
import {
  REALISTIC_FORBIDDEN_KEYS,
  SensorSession,
  computeArmLatencyFloorMs,
  defaultNoiseSeed,
  resolveSensorConfig,
  stripRealisticFields,
  tofConeFromDepth,
} from '../proxy/sensor-profile.mjs';
import { buildRobotSpec, formatSpecText, ROBOT_HARDWARE_SPEC, ROBOT_MCP_TOOLS } from '../proxy/tools-spec.mjs';
import { redactTraceForPilot, FORBIDDEN_ORACLE_KEYS } from '../proxy/oracle-firewall.mjs';

const ROOT = path.resolve(import.meta.dirname, '..');
let failed = 0;
const results = [];
function check(name, cond, detail = '') {
  results.push({ name, ok: Boolean(cond), detail });
  if (!cond) failed++;
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${detail ? `  (${detail})` : ''}`);
}

// ---------- PNG ----------
{
  const w = 37;
  const h = 23;
  const data = new Uint8Array(w * h * 4);
  for (let i = 0; i < data.length; i++) data[i] = (i * 31 + (i >> 3)) & 0xff;
  const dec = decodePng(encodePng({ width: w, height: h, channels: 4, data }));
  check('png round trip RGBA', dec.width === w && dec.height === h && Buffer.from(dec.data).equals(Buffer.from(data)));
}

// ---------- synthetic wrist depth maps (same encoding + lens distortion as the sim's depth export) ----------
const LN = Math.log2(0.1);
const LF = Math.log2(2.58);
function distort(u, v, k1, aspect) {
  const cx = u * 2 - 1;
  const cy = v * 2 - 1;
  const mx = cx * aspect;
  const r2 = (mx * mx + cy * cy) / (aspect * aspect + 1);
  const kEff = -k1 * 1.45;
  const k2 = kEff * 0.25;
  const f = 1 + kEff * r2 + k2 * r2 * r2;
  const zoom = 1 / Math.max(1, 1 + kEff + k2);
  return [(cx * f * zoom) * 0.5 + 0.5, (cy * f * zoom) * 0.5 + 0.5];
}
/** zOf(tx, ty) -> view-space z depth (m) of the pinhole ray (tan x, tan y), or Infinity */
function synthDepth(zOf, { w = 512, h = 384, vfovDeg = 64, k1 = -0.1 } = {}) {
  const aspect = w / h;
  const tanV = Math.tan((vfovDeg * Math.PI) / 360);
  const tanH = tanV * aspect;
  const data = new Uint8Array(w * h * 4);
  for (let py = 0; py < h; py++) {
    for (let px = 0; px < w; px++) {
      const [su, sv] = distort((px + 0.5) / w, (py + 0.5) / h, k1, aspect);
      let val = 0;
      if (su >= 0 && su <= 1 && sv >= 0 && sv <= 1) {
        const z = zOf((2 * su - 1) * tanH, (2 * sv - 1) * tanV);
        if (Number.isFinite(z)) {
          const norm = Math.min(1, Math.max(0, (Math.log2(z + 0.08) - LN) / (LF - LN)));
          val = Math.round((1 - norm) * 255);
        }
      }
      const o = (py * w + px) * 4;
      data[o] = data[o + 1] = data[o + 2] = val;
      data[o + 3] = 255;
    }
  }
  return decodePng(encodePng({ width: w, height: h, channels: 4, data }));
}
const coneOpts = { vfovDeg: 64, k1: -0.1, halfAxisDeg: (Math.atan(Math.tan(13.5 * Math.PI / 180) / Math.SQRT2) * 180) / Math.PI, sigmaDeg: 6.75, maxRangeM: 1.3 };
{
  const img = synthDepth(() => 0.12);
  const c = tofConeFromDepth(img, coneOpts);
  // radial distance over the cone is slightly longer than the 0.12 m plane depth; 8-bit log steps ~1.3 % of (d+0.08)
  check('tof: flat wall at 0.12 m', c.meanM > 0.118 && c.meanM < 0.127 && c.spreadM < 0.005 && c.coverage > 0.99, `mean ${c.meanM.toFixed(4)} spread ${c.spreadM.toFixed(4)} px ${c.pixels}`);
  // +-9.6 deg = +-52 px of the pinhole image at 64 deg vfov; the export's distortion zoom compensation (1/0.847 at
  // k1 = -0.1) magnifies the centre, so the ROI covers ~(2 * 61)^2 output pixels
  check('tof: ROI half-axis ~9.6 deg (~61 px half width in the 512x384 export)', c.pixels > 12500 && c.pixels < 17000, `${c.pixels} px`);
}
{
  // a 20 mm berry at 0.10 m in front of leaves at 0.20 m: the cone blends both (pilot spec: reads long)
  const r = 0.01;
  const img = synthDepth((tx, ty) => {
    const z = 0.1;
    return Math.hypot(tx * z, ty * z) <= r ? 0.1 : 0.2;
  });
  const c = tofConeFromDepth(img, coneOpts);
  check('tof: small berry on leaves reads between berry and background', c.meanM > 0.105 && c.meanM < 0.19, `mean ${c.meanM.toFixed(4)} spread ${c.spreadM.toFixed(4)}`);
}
{
  const img = synthDepth(() => Infinity);
  const c = tofConeFromDepth(img, coneOpts);
  check('tof: sky -> no return', c.meanM === null && c.coverage === 0);
}
{
  const img = synthDepth((tx) => (tx > 0 ? 0.15 : 1.9));
  const c = tofConeFromDepth(img, coneOpts);
  check('tof: half beyond max range -> partial coverage, near half wins', c.coverage > 0.4 && c.coverage < 0.6 && Math.abs(c.meanM - 0.152) < 0.01, `cov ${c.coverage.toFixed(3)} mean ${c.meanM?.toFixed(4)}`);
}

// ---------- config validation ----------
{
  let threw = 0;
  for (const bad of [
    { profile: 'nope' },
    { profile: 'full', extraSensors: 'bin-beam' },
    { profile: 'realistic', extraSensors: 'tof-ideal,tof-vl53l4cd' },
    { profile: 'realistic', extraSensors: 'xray' },
    { profile: 'realistic', tofRoiDiagDeg: 33 },
  ]) {
    try {
      resolveSensorConfig(bad);
    } catch {
      threw++;
    }
  }
  check('config: invalid combinations rejected', threw === 5, `${threw}/5`);
  const ok = resolveSensorConfig({ profile: 'realistic-registers', extraSensors: 'bin-beam, bin-load-cell', noiseSeed: '7' });
  check('config: parse', ok.profile === 'realistic-registers' && ok.extraSensors.join() === 'bin-beam,bin-load-cell' && ok.noiseSeed === 7 && ok.armLatencyFloorMs === 1500);
  const armOff = resolveSensorConfig({ profile: 'realistic', armLatencyFloorMs: 0 });
  check('config: armLatencyFloorMs=0 disables arm floor', armOff.armLatencyFloorMs === 0 && computeArmLatencyFloorMs('move_arm_delta', { dy: 0.08 }, armOff.armLatencyFloorMs) === 0);
  check(
    'arm latency floor: non-arm=0, short=base, >2cm/slow scaled & capped',
    computeArmLatencyFloorMs('observe', {}, 1500) === 0 &&
      computeArmLatencyFloorMs('set_hand_grasp', { preset: 'open' }, 1500) === 0 &&
      computeArmLatencyFloorMs('move_arm_ik', { x: 0.2, y: 0.6, z: 0 }, 1500) === 1500 &&
      computeArmLatencyFloorMs('set_arm_joints', { shoulder_pan: 0 }, 1500) === 1500 &&
      computeArmLatencyFloorMs('move_arm_camera_delta', { up_m: 0.08 }, 1500) === 1500 &&
      computeArmLatencyFloorMs('move_arm_delta', { dy: 0.01 }, 1500) === 1500 &&
      computeArmLatencyFloorMs('move_arm_delta', { dy: 0.08 }, 1500) === 1770 &&
      computeArmLatencyFloorMs('move_arm_delta', { dy: 0.25 }, 1500) === 3500 &&
      computeArmLatencyFloorMs('move_arm_delta', { dy: 0.08, speed: 0.5 }, 1500) === 3090 &&
      computeArmLatencyFloorMs('move_arm_delta', { dy: 0.35, speed: 0.2 }, 1500) === 3500,
    `dy0.08=${computeArmLatencyFloorMs('move_arm_delta', { dy: 0.08 }, 1500)} slow=${computeArmLatencyFloorMs('move_arm_delta', { dy: 0.08, speed: 0.5 }, 1500)}`,
  );
}

// ---------- synthetic readings ----------
function baseProprio(o = {}) {
  const joints = { shoulder_pan: 0.1, shoulder_lift: -0.4, elbow_flex: 0.9, wrist_flex: -0.3, wrist_roll: 0 };
  return {
    simTimeSec: o.simTimeSec ?? 10,
    timestampMs: 1,
    wristRangefinderM: 0.12,
    arm: {
      jointsRad: joints,
      jointLoads: {},
      eePosRobotFrame: [0.25, 0.6, -0.1],
      targetPosRobotFrame: [0.25, 0.6, -0.1],
      eePitchRad: 0,
      eeRollRad: 0,
      wristCamAxesRobotFrame: { origin: [0, 0, 0], forward: [1, 0, 0], right: [0, 0, 1], up: [0, 1, 0] },
      eeOffsetInWristCam: { forwardM: 0.055, rightM: 0, upM: -0.085 },
      ikReachable: true,
      ikErrorM: 0.001,
      trackingErrorM: o.trackingErrorM ?? 0.002,
      isSettled: true,
      collisionStalled: false,
      inRigidContact: false,
      contactRole: null,
      wristLedOn: false,
    },
    hand: {
      preset: 'harvest_cup',
      compliance: 0.88,
      fingers: Object.fromEntries(['index', 'middle', 'ring', 'thumb'].map((f) => [f, { flex: 0.5, abduct: 0, servoLoads: [0.3, 0.3], contact: true }])),
      fingerContacts: [true, false, false, true],
      maxFingerLoad: 0.5,
      isHoldingObject: true,
      gripSqueezeForceN: 0.4,
    },
    base: {
      mode: 'quadruped',
      odometryPos: o.pos ?? [1.0, 0, 2.0],
      yawRad: o.yaw ?? 0.3,
      bodyHeightM: 0.36,
      bodyPitchRad: 0,
      bodyRollRad: 0,
      isMoving: false,
      blockedByCollision: false,
      contactRole: null,
    },
    harvestBin: { dropTargetRobotFrame: [0, 0.58, 0.145], binnedCount: o.binned ?? 0, estimatedBinWeightG: 0 },
    cameras: {
      wrist: { fStop: 6.3, focusDistanceM: 0.137, autofocus: true, fovDeg: 64, focalLengthMm: 24, exposureEv: 0 },
      mast: { fStop: 2.8, focusDistanceM: 0.75, autofocus: false, fovDeg: 64, focalLengthMm: 24, exposureEv: 0 },
      front: { fStop: 2.8, focusDistanceM: 1.4, autofocus: false, fovDeg: 82, focalLengthMm: 16, exposureEv: 0 },
    },
  };
}
function tele(o = {}) {
  const t = o.targets ?? {};
  const v = o.vel ?? {};
  const joints = {};
  for (const [j, q] of Object.entries(baseProprio().arm.jointsRad)) {
    joints[j] = { name: j, actual: q, target: t[j] ?? q, velocity: v[j] ?? 0 };
  }
  const fingers = {};
  for (const f of ['index', 'middle', 'ring', 'thumb']) {
    fingers[f] = { flex: o.flex ?? 0.5, abduct: 0, targetFlex: o.goalFlex ?? 0.5, targetAbduct: 0, contactForceN: o.force ?? 0, heldBerryIdShouldNotLeak: 'x' };
  }
  return { arm: { joints }, hand: { fingers, heldBerryId: o.held ? 'bush_0_berry_3' : null }, base: {}, harvest: {} };
}
function newSession(profile = 'realistic', extras = [], seed = 123, platform = 'quadruped') {
  const s = new SensorSession({ config: resolveSensorConfig({ profile, extraSensors: extras }), noiseSeed: seed, weather: 'overcast', platform });
  s.init({ proprio: baseProprio(), simSec: 10 });
  return s;
}
function deepKeys(o, out = new Set()) {
  if (o && typeof o === 'object') {
    for (const [k, v] of Object.entries(o)) {
      out.add(k);
      deepKeys(v, out);
    }
  }
  return out;
}
const flatImg = synthDepth(() => 0.12);
{
  const s = newSession('realistic-registers', ['bin-load-cell', 'bin-beam', 'fingertip-fsr', 'hand-supply-current']);
  const p = baseProprio();
  const v = s.read({ proprio: p, tele: tele(), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'observe', args: {}, ok: true });
  const keys = deepKeys(v.proprioception);
  const leaked = [...keys].filter((k) => REALISTIC_FORBIDDEN_KEYS.has(k) || FORBIDDEN_ORACLE_KEYS.has(k));
  check('view: no forbidden keys (registers + add-ons)', leaked.length === 0, leaked.join(','));
  check('view: no hidden-name strings', !JSON.stringify(v.proprioception).includes('bush_0_berry') && !JSON.stringify(v).includes('heldBerryIdShouldNotLeak'));
  const q = v.proprioception.arm.jointsRad.shoulder_lift / ((2 * Math.PI) / 4096);
  check('arm: joints quantized to 4096 counts/turn', Math.abs(q - Math.round(q)) < 1e-3, `${q.toFixed(4)} counts`);
  check('arm: settled at goal', v.proprioception.arm.isSettled === true && v.proprioception.arm.stoppedShort === false);
  check('wrist AF: focusDistanceM = last manual value, not the AF depth', v.proprioception.cameras.wrist.focusDistanceM === 0.22);
  check('tof: valid reading near 0.12 m (+-20 mm bias)', v.proprioception.wristRangefinderStatus === 'valid' && Math.abs(v.proprioception.wristRangefinderM - 0.122) < 0.03, `${v.proprioception.wristRangefinderM}`);
  check('registers: servo fields present', typeof v.proprioception.arm.servos.elbow_flex.loadPermille === 'number' && v.proprioception.hand.fingers.index.servos.length === 2);
  check('add-ons: bin + fsr + supply fields', 'binWeightG' in v.proprioception.harvestBin && 'binBeamBreaks' in v.proprioception.harvestBin && 'tipForceN' in v.proprioception.hand.fingers.thumb && 'supplyCurrentMa' in v.proprioception.hand);
}
{
  // held vs empty with identical servo state -> identical pilot view (the held bit must not matter)
  const a = newSession('realistic-registers', ['bin-load-cell', 'bin-beam', 'hand-supply-current']);
  const b = newSession('realistic-registers', ['bin-load-cell', 'bin-beam', 'hand-supply-current']);
  const p = baseProprio();
  const pHeldTruth = { ...baseProprio(), hand: { ...baseProprio().hand, isHoldingObject: true, maxFingerLoad: 0.9, gripSqueezeForceN: 1.2 } };
  const pEmptyTruth = { ...baseProprio(), hand: { ...baseProprio().hand, isHoldingObject: false, maxFingerLoad: 0.1, gripSqueezeForceN: 0, fingerContacts: [false, false, false, false] } };
  const va = a.read({ proprio: pHeldTruth, tele: tele({ held: true }), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'set_hand_grasp', args: {}, ok: true });
  const vb = b.read({ proprio: pEmptyTruth, tele: tele({ held: false }), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'set_hand_grasp', args: {}, ok: true });
  check('view: held bit / contact truth / squeeze do not change the pilot view', JSON.stringify(va.proprioception) === JSON.stringify(vb.proprioception));
}
{
  // finger held short of its goal and not moving -> stoppedShort; same error while moving -> not
  const s = newSession();
  const p = baseProprio();
  const v = s.read({ proprio: p, tele: tele({ flex: 0.55, goalFlex: 0.84 }), depthImg: flatImg, toolEndProprio: { ...p, hand: { ...p.hand, fingers: Object.fromEntries(['index', 'middle', 'ring', 'thumb'].map((f) => [f, { flex: 0.55 }])) } }, simSec: 10, tool: 'set_hand_grasp', args: {}, ok: true });
  check('hand: stoppedShort when >= 8 deg short and still', v.fingerStoppedShort.index === true && v.fingerFlexError.index > 0.25, `err ${v.fingerFlexError.index}`);
  const v2 = s.read({ proprio: p, tele: tele({ flex: 0.55, goalFlex: 0.84 }), depthImg: flatImg, toolEndProprio: { ...p, hand: { ...p.hand, fingers: Object.fromEntries(['index', 'middle', 'ring', 'thumb'].map((f) => [f, { flex: 0.45 }])) } }, simSec: 10, tool: 'set_hand_grasp', args: {}, ok: true });
  check('hand: not stoppedShort while the finger is still moving', v2.fingerStoppedShort.index === false);
  const v3 = s.read({ proprio: p, tele: tele({ flex: 0.84, goalFlex: 0.84 }), depthImg: flatImg, toolEndProprio: { ...p, hand: { ...p.hand, fingers: Object.fromEntries(['index', 'middle', 'ring', 'thumb'].map((f) => [f, { flex: 0.84 }])) } }, simSec: 10, tool: 'set_hand_grasp', args: {}, ok: true });
  check('hand: at goal -> not stoppedShort', v3.fingerStoppedShort.index === false && Math.abs(v3.fingerFlexError.index) < 0.01);
}
{
  // arm blocked: joint short of goal, velocity 0 -> stoppedShort, not settled; same while moving -> neither
  const s = newSession();
  const p = baseProprio({ trackingErrorM: 0.03 });
  const v = s.read({ proprio: p, tele: tele({ targets: { elbow_flex: 1.0 } }), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'move_arm_ik', args: {}, ok: true });
  check('arm: blocked -> stoppedShort', v.proprioception.arm.isSettled === false && v.proprioception.arm.stoppedShort === true && v.proprioception.arm.jointErrorRad.elbow_flex > 0.09);
  const v2 = s.read({ proprio: p, tele: tele({ targets: { elbow_flex: 1.0 }, vel: { elbow_flex: 0.5 } }), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'move_arm_ik', args: {}, ok: true });
  check('arm: still moving -> not settled, not stoppedShort', v2.proprioception.arm.isSettled === false && v2.proprioception.arm.stoppedShort === false);
}
{
  // seeding: same seed -> same calibration and same readings; different replicate -> different draws
  const a = newSession('realistic', [], defaultNoiseSeed(42, 0));
  const b = newSession('realistic', [], defaultNoiseSeed(42, 0));
  const c = newSession('realistic', [], defaultNoiseSeed(42, 1));
  check('seed: same (seed, replicate) -> identical calibration', JSON.stringify(a.cal) === JSON.stringify(b.cal));
  check('seed: other replicate -> different calibration', JSON.stringify(a.cal) !== JSON.stringify(c.cal));
  const extrasOn = newSession('realistic', ['bin-load-cell', 'fingertip-fsr'], defaultNoiseSeed(42, 0));
  check('seed: add-ons do not shift other calibration draws', extrasOn.cal.tofBiasM === a.cal.tofBiasM && JSON.stringify(extrasOn.cal.eeOffsetErr) === JSON.stringify(a.cal.eeOffsetErr));
  const p = baseProprio();
  const ra = a.read({ proprio: p, tele: tele(), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'observe', args: {}, ok: true });
  const rb = b.read({ proprio: p, tele: tele(), depthImg: flatImg, toolEndProprio: p, simSec: 10, tool: 'observe', args: {}, ok: true });
  check('seed: identical readings', JSON.stringify(ra.proprioception) === JSON.stringify(rb.proprioception));
}
{
  // odometry: drive 1 m forward in 4 moves; relative to the start pose, scale error ~5 %, no world coordinates
  const s = newSession('realistic', [], 99);
  let pos = [1.0, 0, 2.0];
  const yaw = 0.3;
  let v;
  for (let i = 0; i < 4; i++) {
    // forward = -z in the robot frame: world delta = R(yaw) * (0, -0.25)
    pos = [pos[0] + -0.25 * Math.sin(yaw), 0, pos[2] + -0.25 * Math.cos(yaw)];
    const p = baseProprio({ pos, yaw });
    v = s.read({ proprio: p, tele: tele(), depthImg: flatImg, toolEndProprio: p, simSec: 10 + i, tool: 'move_base', args: { vx: 0.25, durationMs: 1000 }, toolRes: { blockedByCollision: false }, ok: true });
  }
  const o = v.proprioception.base.odometryPos;
  check('odometry: relative to session start, forward = -z', Math.abs(o[0]) < 0.12 && o[2] < -0.85 && o[2] > -1.15 && o[1] === 0, JSON.stringify(o));
  // blocked: true pose does not move, odometry still advances (wheel slip), no flag anywhere
  const p = baseProprio({ pos, yaw });
  const vb = s.read({ proprio: p, tele: tele(), depthImg: flatImg, toolEndProprio: p, simSec: 20, tool: 'move_base', args: { vx: 0.3, durationMs: 1000 }, toolRes: { blockedByCollision: true }, ok: true });
  check('odometry: blocked drive still advances (slip), no blocked flag', vb.proprioception.base.odometryPos[2] < o[2] - 0.05 && !('blockedByCollision' in vb.proprioception.base), `${o[2]} -> ${vb.proprioception.base.odometryPos[2]}`);
}
{
  const s = newSession('realistic', ['bin-load-cell', 'bin-beam'], 5);
  const p0 = baseProprio({ binned: 0 });
  s.read({ proprio: p0, tele: tele(), depthImg: flatImg, toolEndProprio: p0, simSec: 10, tool: 'observe', args: {}, ok: true });
  const p1 = baseProprio({ binned: 1 });
  const v1 = s.read({ proprio: p1, tele: tele(), depthImg: flatImg, toolEndProprio: p1, simSec: 11, tool: 'set_hand_grasp', args: {}, ok: true });
  const v2 = s.read({ proprio: p1, tele: tele(), depthImg: flatImg, toolEndProprio: p1, simSec: 30, tool: 'observe', args: {}, ok: true });
  check('bin add-ons: beam counts the drop, load cell unstable right after it, then ~3-6 g', v1.proprioception.harvestBin.binBeamBreaks === 1 && v1.proprioception.harvestBin.binWeightStable === false && v2.proprioception.harvestBin.binWeightStable === true && v2.proprioception.harvestBin.binWeightG > -1 && v2.proprioception.harvestBin.binWeightG < 11, JSON.stringify(v2.proprioception.harvestBin));
}
{
  const t = { meta: { id: 'x' }, events: [{ seq: 1, proprioception: {}, truth: { readout: { heldObject: true } } }, { seq: 2 }], keyframes: [] };
  const r = redactTraceForPilot(t);
  check('redaction: event.truth stripped for pilots', !JSON.stringify(r).includes('truth') && r.events.length === 2);
  const full = { meta: { id: 'y' }, events: [{ seq: 1, proprioception: { a: 1 } }], keyframes: [] };
  check('redaction: traces without truth unchanged in shape', JSON.stringify(redactTraceForPilot(full).events) === JSON.stringify(full.events));
  check('second fence strips nested forbidden keys', JSON.stringify(stripRealisticFields({ a: { isHoldingObject: true, b: [{ binnedCount: 1, ok: 2 }] } })) === '{"a":{"b":[{"ok":2}]}}');
}

// ---------- spec ----------
{
  // Pin the published full-profile contract, including the current motion descriptions.
  // These checks also run in copied simulator installs without a Git history.
  const digest = (value) => createHash('sha256').update(value).digest('hex');
  const refArg = process.argv.indexOf('--base-spec');
  const ref = refArg < 0 ? null : await import(path.resolve(process.argv[refArg + 1]));
  const hardware = JSON.stringify(ROBOT_HARDWARE_SPEC);
  const tools = JSON.stringify(ROBOT_MCP_TOOLS);
  check('spec: full hardware matches reference', ref
    ? hardware === JSON.stringify(ref.ROBOT_HARDWARE_SPEC)
    : digest(hardware) === 'a6908a9e9f82ad04e667a13c7eb8629bc688842915490ae10a4d7e919b792edb');
  check('spec: full tools match reference', ref
    ? tools === JSON.stringify(ref.ROBOT_MCP_TOOLS)
    : digest(tools) === '4c0d8f24fa4e8013ba8ab6709c78c6c46769191cbc87bf3c72c73d0442e1ae60');
  check('spec: full text matches reference', ref
    ? formatSpecText() === ref.formatSpecText()
    : digest(formatSpecText()) === '9046734d1a434d6ee18c61b52861db7906b6af28e6424b200af6b809a0e4a819');
  const full = buildRobotSpec({ profile: 'full' });
  const real = buildRobotSpec({ profile: 'realistic' });
  check('spec: same template hash, different spec hash', full.specTemplateHash === real.specTemplateHash && full.specHash !== real.specHash);
  check('spec: same tool names + input schemas in every profile', JSON.stringify(full.tools.map((t) => [t.name, t.inputSchema])) === JSON.stringify(real.tools.map((t) => [t.name, t.inputSchema])));
  const banned = ['isHoldingObject', 'fingerContacts', 'maxFingerLoad', 'binnedCount', 'collisionStalled', 'inRigidContact', 'gripSqueezeForceN', 'contactLink', 'blockedByCollision', 'backOffLine', 'requestedTargetRobotFrame'];
  const hits = banned.filter((k) => real.text.includes(k));
  check('spec: realistic text never names a removed field', hits.length === 0, hits.join(','));
  // only sensor sentences differ: the playbooks / frame / optics lines shared
  const lf = new Set(full.text.split('\n'));
  const lr = real.text.split('\n');
  const shared = lr.filter((l) => lf.has(l)).length;
  check('spec: most lines shared (only sensor sentences differ)', shared >= 18, `${shared} shared lines of ${lr.length}`);
}

const out = path.join(ROOT, 'tests', 'sensor_profile_unit_report.json');
fs.writeFileSync(out, JSON.stringify({ failed, results }, null, 2) + '\n');
console.log(`\n${results.length - failed}/${results.length} passed  -> ${out}`);
process.exit(failed ? 1 : 0);
