#!/usr/bin/env node
// Leak audit of the realistic sensor profile.
//
// Runs one short recorded session through a proxy started with --sensor-profile <profile> against a running sim:
//   A. empty grasp in free air (then open)
//   B. a real berry pick: pre-grasp, approach, close, detach pull, carry, bin drop (the TEST script aims with the sim
//      oracle /api/sim/state; the proxy and its replies never see it)
//   C. matched controls at the same commanded poses: an EMPTY close at the berry's pull-back pose, and an EMPTY
//      close + open over the bin (same tool, same pose, hidden state differs)
//   D. rigid obstacle: push the hand into the bin floor (confirmed stall in truth), back off
//   E. move_base free vs. blocked (arm parked in the canopy against the trellis), when the scene allows it
//   F. relative arm moves (move_arm_delta short/long + move_arm_camera_delta) from free space vs shallow rim contact
//      (inRigidContact === true in truth while encoders report isSettled === true && stoppedShort === false)
// and then checks every pilot-visible reply (tool replies, session start/stop, /proprioception, /health, /spec text)
// against the per-event truth stored in trace.json:
//   1. no forbidden key (contact / held / bin / loads / timing / AF depth) anywhere in a pilot reply
//   2. the key set of each tool's reply is the same in every call (field presence cannot encode state)
//   3. matched pairs: which pilot-visible fields differ between held and empty at the same pose, and why
//   4. client-measured reply latency per hidden-state class (hand padding / move_base padding on vs. off)
//   5. single-field "probe pilot": for each pilot-visible leaf, best-threshold balanced accuracy for predicting
//      held / arm-contact truth; fields above 0.75 are listed with their honest-hardware justification or flagged
//
// Usage (cwd = this tree): node tests/sensor_leak_audit.mjs --sim-url http://127.0.0.1:5274 --port 8874
//   [--profile realistic] [--extra-sensors a,b] [--proxy-args "--hand-latency-floor-ms 0"] [--out <dir>]

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { REALISTIC_FORBIDDEN_KEYS } from '../proxy/sensor-profile.mjs';
import { FORBIDDEN_ORACLE_KEYS } from '../proxy/oracle-firewall.mjs';

const ROOT = path.resolve(import.meta.dirname, '..');
const arg = (n, d) => {
  const i = process.argv.indexOf(n);
  return i > 0 ? process.argv[i + 1] : d;
};
const SIM = arg('--sim-url', 'http://127.0.0.1:5274');
const PORT = Number(arg('--port', 8874));
const PROFILE = arg('--profile', 'realistic');
const EXTRAS = arg('--extra-sensors', '');
const PROXY_ARGS = (arg('--proxy-args', '') || '').split(/\s+/).filter(Boolean);
const PROXY_DIR = path.resolve(arg('--proxy-dir', path.join(ROOT, 'proxy')));
const WEATHER = arg('--weather', 'golden_hour');
const OUT = path.resolve(arg('--out', path.join(process.env.TMPDIR || '/tmp', `leak_audit_${PROFILE}`)));
const PROXY = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const r3 = (v) => Math.round(v * 1000) / 1000;
fs.mkdirSync(OUT, { recursive: true });

const pilotReplies = []; // { label, kind, tool?, wallMs, body }
async function px(method, endpoint, body, label = '') {
  const t0 = performance.now();
  const r = await fetch(`${PROXY}${endpoint}`, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  const wallMs = performance.now() - t0;
  const json = JSON.parse(text);
  pilotReplies.push({ label, endpoint, wallMs: Math.round(wallMs), status: r.status, body: json });
  return json;
}
const tool = (name, args = {}, label = '') => px('POST', `/tool/${name}`, args, label || name);

async function oracle() {
  const r = await fetch(`${SIM}/api/sim/state`);
  return r.json();
}
async function oracleProprio() {
  const r = await fetch(`${SIM}/api/sim/proprioception`);
  const j = await r.json();
  return j.proprioception ?? j;
}
function toRobot(state, w) {
  const b = state.base.position;
  const c = Math.cos(state.base.yaw);
  const s = Math.sin(state.base.yaw);
  const dx = w[0] - b[0];
  const dz = w[2] - b[2];
  return [c * dx - s * dz, w[1], s * dx + c * dz];
}

function pickCandidates(state, exclude) {
  const att = state.berries.filter((b) => b.state === 'attached' && !exclude.has(b.id));
  const out = [];
  for (const b of att) {
    if ((b.ripeness ?? 0) < 0.65) continue;
    const p = toRobot(state, b.worldPos);
    // canopy side of the arm, reachable band, not on the bin side (the pull would end beside the bin rim)
    if (p[0] < 0.24 || p[0] > 0.44 || p[1] < 0.47 || p[1] > 0.8 || p[2] < -0.28 || p[2] > 0.03) continue;
    if (Math.abs(p[1] - 0.57) < 0.04) continue; // guide wire
    let crowd = 0;
    for (const o of att) if (o.id !== b.id && Math.hypot(o.worldPos[0] - b.worldPos[0], o.worldPos[1] - b.worldPos[1], o.worldPos[2] - b.worldPos[2]) < 0.026) crowd++;
    if (crowd > 1) continue;
    out.push({ id: b.id, p, crowd, score: Math.hypot(p[0] - 0.32, p[1] - 0.64, p[2] + 0.1) });
  }
  return out.sort((a, b) => a.crowd - b.crowd || a.score - b.score);
}

function spawnProxy(tracesDir) {
  fs.rmSync(tracesDir, { recursive: true, force: true });
  const args = [path.join(PROXY_DIR, 'proxy-server.mjs'), '--port', String(PORT), '--sim-url', SIM, '--traces-dir', tracesDir, '--sensor-profile', PROFILE, ...(EXTRAS ? ['--extra-sensors', EXTRAS] : []), ...PROXY_ARGS];
  const child = spawn(process.execPath, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  let log = '';
  child.stdout.on('data', (d) => (log += d));
  child.stderr.on('data', (d) => (log += d));
  return new Promise((resolve, reject) => {
    const t0 = Date.now();
    const iv = setInterval(() => {
      if (log.includes('READY')) {
        clearInterval(iv);
        resolve({ child, log: () => log });
      } else if (Date.now() - t0 > 20000 || child.exitCode !== null) {
        clearInterval(iv);
        reject(new Error(log));
      }
    }, 50);
  });
}

// ------------------------------------------------------------------------------------------------------------------
async function scenario() {
  const marks = {}; // label -> seq
  const mark = (label, reply) => {
    marks[label] = reply.seq;
    return reply;
  };
  await px('GET', '/spec/profile', undefined, 'spec');
  await px('POST', '/session/start', { id: `leak_${PROFILE}`, title: 'leak audit', weather: WEATHER, platform: 'quadruped', seed: 42, pilotModel: 'leak-audit-script', replicate: 0, overwrite: true }, 'start');
  await tool('observe', {}, 'observe_start');
  await tool('set_camera_optics', { camera: 'wrist', autofocus: true }, 'optics_af');

  // A. empty grasp in free air (above the deck, clear of the canopy)
  await tool('move_arm_ik', { x: 0.16, y: 0.78, z: -0.02, pitch: 0 }, 'A_freeair_pose');
  mark('A_close_empty_freeair', await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 }, 'A_close_empty_freeair'));
  mark('A_open_empty_freeair', await tool('set_hand_grasp', { preset: 'open' }, 'A_open_empty_freeair'));

  // B. real berry pick
  const tried = new Set();
  const triesById = {};
  let held = false;
  let pullTarget = null;
  for (let attempt = 0; attempt < 6 && !held; attempt++) {
    const st = await oracle();
    const cands = pickCandidates(st, tried);
    if (cands.length === 0) break;
    const c = cands[0];
    // two tries per berry while it is still attached
    triesById[c.id] = (triesById[c.id] ?? 0) + 1;
    if (triesById[c.id] >= 2) tried.add(c.id);
    const [bx, by, bz] = c.p;
    await tool('set_hand_grasp', { preset: 'spread', closure: 0.08, compliance: 0.9 }, `B${attempt}_spread`);
    await tool('move_arm_ik', { x: r3(bx - 0.105), y: r3(by + 0.012), z: r3(bz), pitch: 0.04, speed: 1.2 }, `B${attempt}_pregrasp`);
    await tool('move_arm_ik', { x: r3(bx - 0.05), y: r3(by + 0.006), z: r3(bz), pitch: 0.04, speed: 1.0 }, `B${attempt}_approach1`);
    const st2 = await oracle();
    const live = st2.berries.find((b) => b.id === c.id);
    const lp = live ? toRobot(st2, live.worldPos) : c.p;
    await tool('move_arm_ik', { x: r3(lp[0]), y: r3(lp[1]), z: r3(lp[2]), pitch: 0.04, speed: 1.0 }, `B${attempt}_approach2`);
    mark(`B${attempt}_close_on_berry`, await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 }, `B${attempt}_close_on_berry`));
    pullTarget = { x: r3(lp[0] - 0.145), y: r3(Math.max(0.32, lp[1] - 0.045)), z: r3(lp[2]), pitch: 0.02, speed: 1.0 };
    mark(`B${attempt}_pull`, await tool('move_arm_ik', pullTarget, `B${attempt}_pull`));
    let st3 = await oracle();
    if (st3.hand.heldBerryId === null) {
      pullTarget = { x: r3(lp[0] - 0.22), y: r3(Math.max(0.32, lp[1] - 0.075)), z: r3(lp[2]), pitch: 0.0, speed: 1.2 };
      await tool('move_arm_ik', pullTarget, `B${attempt}_pull2`);
      st3 = await oracle();
    }
    held = st3.hand.heldBerryId !== null;
    if (!held) {
      await tool('set_hand_grasp', { preset: 'open' }, `B${attempt}_open_miss`);
      await tool('move_arm_delta', { dx: -0.06, dy: 0.06 }, `B${attempt}_backout`);
    }
  }
  const out = { held, pullTarget, marks };
  if (held) {
    mark('B_observe_holding_at_pull', await tool('observe', {}, 'B_observe_holding_at_pull'));
    mark('B_thought_holding', await tool('record_thought', { thought: 'holding?' }, 'B_thought_holding'));
    await tool('move_arm_ik', { x: pullTarget.x, y: 0.68, z: pullTarget.z, pitch: -0.1 }, 'B_lift');
    await tool('move_arm_ik', { x: 0.03, y: 0.68, z: 0.145, pitch: -0.35, speed: 0.8 }, 'B_pan');
    mark('B_lower_holding', await tool('move_arm_ik', { x: 0.0, y: 0.58, z: 0.145, pitch: -0.5 }, 'B_lower_holding'));
    mark('B_open_release_over_bin', await tool('set_hand_grasp', { preset: 'open' }, 'B_open_release_over_bin'));
    mark('B_observe_after_drop', await tool('observe', { cameras: ['mast'] }, 'B_observe_after_drop'));
    const stB = await oracle();
    out.binnedAfterDrop = stB.harvest.binnedCount;

    // C. matched controls: empty close + open over the bin at the same pose
    mark('C_close_empty_over_bin', await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 }, 'C_close_empty_over_bin'));
    mark('C_open_empty_over_bin', await tool('set_hand_grasp', { preset: 'open' }, 'C_open_empty_over_bin'));
    // ... and an empty closed hand at the berry's pull-back pose (same commanded target as B_observe_holding_at_pull)
    await tool('move_arm_ik', { x: 0.03, y: 0.68, z: 0.145, pitch: -0.35, speed: 0.8 }, 'C_up');
    await tool('move_arm_ik', { x: pullTarget.x, y: 0.68, z: pullTarget.z, pitch: -0.1 }, 'C_over');
    await tool('move_arm_ik', pullTarget, 'C_pull_pose');
    await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 }, 'C_close_empty_at_pull');
    mark('C_observe_empty_at_pull', await tool('observe', {}, 'C_observe_empty_at_pull'));
    mark('C_thought_empty', await tool('record_thought', { thought: 'holding?' }, 'C_thought_empty'));
    await tool('set_hand_grasp', { preset: 'open' }, 'C_open');
  }

  // D. rigid obstacle: hand into the bin floor
  await tool('move_arm_ik', { x: 0.24, y: 0.68, z: -0.05, pitch: 0 }, 'D_clear');
  await tool('move_arm_ik', { x: 0.0, y: 0.68, z: 0.145, pitch: -0.35, speed: 0.8 }, 'D_hover');
  mark('D_push_into_bin', await tool('move_arm_ik', { x: 0.0, y: 0.42, z: 0.145, pitch: -0.5 }, 'D_push_into_bin'));
  mark('D_thought_blocked', await tool('record_thought', { thought: 'blocked?' }, 'D_thought_blocked'));
  mark('D_backoff', await tool('move_arm_delta', { dy: 0.14 }, 'D_backoff'));
  mark('D_free_move', await tool('move_arm_ik', { x: 0.24, y: 0.66, z: -0.08, pitch: 0 }, 'D_free_move'));

  // E. base: free drive, then a drive with the hand parked deep in the canopy at wire height (may be blocked)
  mark('E_drive_free', await tool('move_base', { vx: 0.25, durationMs: 1200 }, 'E_drive_free'));
  await tool('move_arm_ik', { x: 0.36, y: 0.58, z: -0.08, pitch: 0 }, 'E_arm_into_canopy');
  mark('E_drive_canopy', await tool('move_base', { vx: 0.3, durationMs: 2500 }, 'E_drive_canopy'));
  mark('E_drive_canopy_back', await tool('move_base', { vx: -0.3, durationMs: 2500 }, 'E_drive_canopy_back'));
  // strafe toward the trellis with the hand at guide-wire height: pushing into the wire / posts blocks the base
  await tool('move_arm_ik', { x: 0.4, y: 0.57, z: -0.05, pitch: 0 }, 'E_arm_at_wire');
  mark('E_strafe_into_trellis', await tool('move_base', { vy: 0.25, durationMs: 2500 }, 'E_strafe_into_trellis'));
  mark('E_strafe_into_trellis2', await tool('move_base', { vy: 0.25, durationMs: 1500 }, 'E_strafe_into_trellis2'));
  await tool('move_arm_ik', { x: 0.22, y: 0.7, z: -0.08, pitch: 0 }, 'E_arm_out');
  mark('E_strafe_back', await tool('move_base', { vy: -0.25, durationMs: 2500 }, 'E_strafe_back'));

  // F. relative arm moves from free space vs shallow rim contact (contact-leak regression check):
  //    find the exact shallow contact height on the right bin rim where oracle inRigidContact === true
  //    while encoders still report isSettled === true && stoppedShort === false.
  await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.3, compliance: 0.9 }, 'F_hand_setup');
  const rimX = 0.113;
  const rimZ = 0.141;
  const rimPitch = -1.2;
  await tool('move_arm_ik', { x: rimX, y: 0.62, z: rimZ, pitch: rimPitch, roll: 0, speed: 1.0 }, 'F_above_rim');
  let yLastFree = 0.62;
  let yHit = null;
  for (let y = 0.61; y >= 0.48; y = r3(y - 0.005)) {
    await tool('move_arm_ik', { x: rimX, y, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.6 }, `F_coarse_${y}`);
    const op = await oracleProprio();
    if (op.arm?.inRigidContact || op.arm?.collisionStalled) {
      yHit = y;
      break;
    }
    yLastFree = y;
  }
  let yShallow = yHit;
  if (yHit !== null) {
    await tool('move_arm_ik', { x: rimX, y: yLastFree, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.8 }, 'F_back_to_free');
    for (let y = r3(yLastFree - 0.001); y >= r3(yHit - 0.002); y = r3(y - 0.001)) {
      await tool('move_arm_ik', { x: rimX, y, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.5 }, `F_fine_${y}`);
      const op = await oracleProprio();
      if (op.arm?.inRigidContact || op.arm?.collisionStalled) {
        yShallow = y;
        break;
      }
    }
  }
  const fMoves = [
    { key: 'delta_short', tool: 'move_arm_delta', args: { dy: 0.01 } },
    { key: 'delta_long', tool: 'move_arm_delta', args: { dy: 0.08 } },
    { key: 'cam_delta', tool: 'move_arm_camera_delta', args: { up_m: 0.01 } },
  ];
  out.shallowRimY = yShallow;
  out.fPreOracle = {};
  if (yShallow !== null) {
    const yFree = r3(yShallow + 0.025);
    for (const m of fMoves) {
      // Free space matched start
      mark(`F_free_pre_${m.key}`, await tool('move_arm_ik', { x: rimX, y: yFree, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.8 }, `F_free_pre_${m.key}`));
      const opFree = await oracleProprio();
      out.fPreOracle[`free_${m.key}`] = {
        inRigidContact: Boolean(opFree.arm?.inRigidContact),
        collisionStalled: Boolean(opFree.arm?.collisionStalled),
        trackingErrorMm: r3((opFree.arm?.trackingErrorM ?? 0) * 1000),
      };
      mark(`F_free_${m.key}`, await tool(m.tool, m.args, `F_free_${m.key}`));
      // Shallow rim contact matched start (descend from yLastFree -> yShallow)
      await tool('move_arm_ik', { x: rimX, y: yLastFree, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.8 }, `F_rim_above_${m.key}`);
      mark(`F_rim_pre_${m.key}`, await tool('move_arm_ik', { x: rimX, y: yShallow, z: rimZ, pitch: rimPitch, roll: 0, speed: 0.5 }, `F_rim_pre_${m.key}`));
      let opRim = await oracleProprio();
      if (!opRim.arm?.inRigidContact && !opRim.arm?.collisionStalled) {
        mark(`F_rim_pre_${m.key}`, await tool('move_arm_ik', { x: rimX, y: r3(yShallow - 0.001), z: rimZ, pitch: rimPitch, roll: 0, speed: 0.5 }, `F_rim_pre_${m.key}`));
        opRim = await oracleProprio();
      }
      out.fPreOracle[`rim_${m.key}`] = {
        inRigidContact: Boolean(opRim.arm?.inRigidContact),
        collisionStalled: Boolean(opRim.arm?.collisionStalled),
        trackingErrorMm: r3((opRim.arm?.trackingErrorM ?? 0) * 1000),
      };
      mark(`F_rim_${m.key}`, await tool(m.tool, m.args, `F_rim_${m.key}`));
    }
  }

  await px('GET', '/proprioception', undefined, 'proprioception');
  await px('GET', '/health', undefined, 'health');
  await px('POST', '/session/stop', { summary: 'leak audit' }, 'stop');
  return out;
}

// ------------------------------------------------------------------------------------------------------------------
function keyPaths(v, p = '', out = new Set()) {
  if (v && typeof v === 'object') {
    if (Array.isArray(v)) {
      if (v.length && typeof v[0] === 'object') v.forEach((x) => keyPaths(x, `${p}[]`, out));
      else out.add(`${p}[]`);
    } else for (const [k, x] of Object.entries(v)) keyPaths(x, p ? `${p}.${k}` : k, out);
  } else out.add(p);
  return out;
}
function leaves(v, p = '', out = {}) {
  if (v && typeof v === 'object') {
    if (Array.isArray(v)) v.forEach((x, i) => leaves(x, `${p}[${i}]`, out));
    else for (const [k, x] of Object.entries(v)) leaves(x, p ? `${p}.${k}` : k, out);
  } else out[p] = v;
  return out;
}
function allKeys(v, out = new Set()) {
  if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) {
    if (!Array.isArray(v)) out.add(k);
    allKeys(x, out);
  }
  return out;
}
function bestThresholdBalancedAcc(xs, ys) {
  // xs: numbers (bools as 0/1), ys: booleans. Returns max balanced accuracy over thresholds and both directions.
  const pts = xs.map((x, i) => [x, ys[i]]).filter(([x]) => Number.isFinite(x));
  const P = pts.filter((q) => q[1]).length;
  const N = pts.length - P;
  if (P === 0 || N === 0) return null;
  const vals = [...new Set(pts.map((q) => q[0]))].sort((a, b) => a - b);
  let best = 0.5;
  for (const t of vals) {
    let tp = 0;
    let tn = 0;
    for (const [x, y] of pts) {
      if (x >= t && y) tp++;
      if (x < t && !y) tn++;
    }
    const ba = 0.5 * (tp / P + tn / N);
    best = Math.max(best, ba, 1 - ba);
  }
  return best;
}

// Fields whose correlation with hidden state is what real hardware gives (documented in the realistic spec)
const HONEST = [
  [/fingers\.\w+\.(flex|abduct|flexError|stoppedShort|goalFlex|goalAbduct)$/, 'finger servo positions / goals (SCS0009 Present_Position): fingers stopped by the berry'],
  [/fingerStoppedShort|fingerFlexError/, 'same finger servo data in the hand-tool result'],
  [/eePosRobotFrame|eeOffsetInWristCam/, 'FK grasp-centre estimate blends toward the live index/thumb tips once closed (from finger servo positions)'],
  [/jointsRad|jointGoalRad|jointErrorRad|trackingErrorM|isSettled|stoppedShort|targetPosRobotFrame|wristCamAxesRobotFrame|eePitchRad|ikErrorM|reachable|ikReachable/, 'arm servo positions / goals / host IK (pose differs between scenarios)'],
  [/wristRangefinder/, 'wrist ToF cone (pose / scene dependent)'],
  [/preset|compliance/, 'the command itself'],
  [/odometryPos|yawRad|bodyHeightM|bodyPitchRad|bodyRollRad|isMoving/, 'base odometry / IMU (pose dependent)'],
  [/cameraMeta\.\w+\.bytes/, 'PNG size of the captured image (image content)'],
  [/thinkGapMs|seq/, 'pilot think time / call counter'],
  // opt-in hardware (--extra-sensors / realistic-registers): these are SUPPOSED to sense contact / the bin
  [/binWeightG|binWeightStable|binBeamBreaks/, 'ADD-ON bin-load-cell / bin-beam (extra hardware)'],
  [/tipForceN|tipContact|fingerTipContact/, 'ADD-ON fingertip-fsr (extra hardware)'],
  [/supplyCurrentMa/, 'ADD-ON hand-supply-current (INA219)'],
  [/motorCurrentMa|lastMovePeakCurrentMa|wheelStall/, 'ADD-ON rover-motor-current'],
  [/servos[.[]/, 'realistic-registers: servo load / current / speed / temperature / voltage / overload registers'],
];
function honestReason(field) {
  for (const [re, why] of HONEST) if (re.test(field)) return why;
  return null;
}

async function main() {
  const tracesDir = path.join(OUT, 'traces');
  const proxy = await spawnProxy(tracesDir);
  let sc;
  try {
    sc = await scenario();
  } finally {
    proxy.child.kill('SIGTERM');
    await sleep(300);
  }
  const trace = JSON.parse(fs.readFileSync(path.join(tracesDir, `leak_${PROFILE}`, 'trace.json'), 'utf8'));
  const bySeq = new Map(trace.events.map((e) => [e.seq, e]));
  const report = { profile: PROFILE, extras: EXTRAS || null, proxyArgs: PROXY_ARGS, scenario: sc, checks: {} };

  // 1. forbidden keys anywhere in a pilot reply
  const leaked = [];
  for (const r of pilotReplies) {
    if (r.label === 'spec') continue; // checked as text below
    for (const k of allKeys(r.body)) if (REALISTIC_FORBIDDEN_KEYS.has(k) || FORBIDDEN_ORACLE_KEYS.has(k) || k === 'keyframes' || k === 'keyframeCount' || k === 'finalHarvestStats') leaked.push({ label: r.label, key: k });
  }
  report.checks.forbiddenKeys = { pilotReplies: pilotReplies.length, leaked };
  const specText = pilotReplies.find((r) => r.label === 'spec')?.body?.text ?? '';
  report.checks.specMentionsRemovedFields = ['isHoldingObject', 'fingerContacts', 'maxFingerLoad', 'binnedCount', 'collisionStalled', 'inRigidContact', 'blockedByCollision', 'gripSqueezeForceN'].filter((k) => specText.includes(k));

  // 2. key-set stability per tool
  const sigs = {};
  for (const r of pilotReplies) {
    if (!r.endpoint.startsWith('/tool/') || r.body.ok === false) continue;
    const t = r.body.tool;
    // targetPosRobotFrame is null until the first IK command (the host's own command state, as in the full profile)
    const body = JSON.parse(JSON.stringify(r.body));
    if (body.proprioception?.arm && body.proprioception.arm.targetPosRobotFrame === null) body.proprioception.arm.targetPosRobotFrame = [0, 0, 0];
    const sig = [...keyPaths(body)].filter((k) => !k.startsWith('images') && !k.startsWith('imageFiles') && !k.startsWith('thought') && !k.startsWith('intent') && !k.startsWith('resultSummary.intent') && !k.startsWith('resultSummary.camerasCaptured') && !k.startsWith('resultSummary.cameraMeta') && !k.startsWith('resultSummary.note')).sort().join('|');
    (sigs[t] ??= new Set()).add(sig);
  }
  report.checks.keySetPerTool = Object.fromEntries(Object.entries(sigs).map(([t, s]) => [t, s.size]));
  report.checks.keySetStable = Object.values(sigs).every((s) => s.size === 1);

  // truth labels per tool reply
  const rows = [];
  for (const r of pilotReplies) {
    if (!r.endpoint.startsWith('/tool/') || r.body.ok === false) continue;
    const ev = bySeq.get(r.body.seq);
    if (!ev?.truth) continue;
    const tr = ev.truth;
    rows.push({
      label: r.label,
      tool: r.body.tool,
      wallMs: r.wallMs,
      simWaitSec: Math.round((ev.simTimeEnd - ev.simTimeStart) * 1000) / 1000,
      held: tr.readout.heldObject === true,
      isHoldingObjectFull: tr.readout.isHoldingObject === true,
      armContact: Boolean(tr.resultSummary?.blockedByCollision || tr.resultSummary?.inRigidContact || tr.readout.armInRigidContact || tr.readout.armCollisionStalled),
      armBlocked: Boolean(tr.resultSummary?.blockedByCollision || tr.readout.armCollisionStalled),
      baseBlocked: Boolean(tr.resultSummary?.blockedByCollision && r.body.tool === 'move_base'),
      binned: tr.readout.binnedCount,
      pilot: leaves({ resultSummary: r.body.resultSummary, proprioception: r.body.proprioception }),
      wallFromClient: r.wallMs,
    });
  }
  report.truthSummary = {
    replies: rows.length,
    held: rows.filter((x) => x.held).length,
    armContact: rows.filter((x) => x.armContact).length,
    armBlocked: rows.filter((x) => x.armBlocked).length,
    baseBlocked: rows.filter((x) => x.baseBlocked).length,
    binnedFinal: rows.at(-1)?.binned,
  };

  // 3. matched pairs (same tool, same commanded pose, hidden state differs)
  const byLabel = Object.fromEntries(rows.map((x) => [x.label, x]));
  const pair = (a, b) => {
    const A = byLabel[a];
    const B = byLabel[b];
    if (!A || !B) return null;
    const diffs = [];
    for (const k of new Set([...Object.keys(A.pilot), ...Object.keys(B.pilot)])) {
      if (JSON.stringify(A.pilot[k]) !== JSON.stringify(B.pilot[k])) diffs.push({ field: k, a: A.pilot[k], b: B.pilot[k], honest: honestReason(k) });
    }
    return {
      a: { label: a, held: A.held, armContact: A.armContact, wallMs: A.wallMs, simWaitSec: A.simWaitSec },
      b: { label: b, held: B.held, armContact: B.armContact, wallMs: B.wallMs, simWaitSec: B.simWaitSec },
      differingFields: diffs.length,
      unexplained: diffs.filter((d) => !d.honest),
      explainedSample: diffs.filter((d) => d.honest).slice(0, 12),
    };
  };
  report.matchedPairs = {
    holdingVsEmpty_atPullPose_observe: pair('B_observe_holding_at_pull', 'C_observe_empty_at_pull'),
    holdingVsEmpty_atPullPose_thought: pair('B_thought_holding', 'C_thought_empty'),
    openWithBerryVsEmpty_overBin: pair('B_open_release_over_bin', 'C_open_empty_over_bin'),
    closeOnBerryVsEmptyFreeAir: pair(Object.keys(byLabel).find((l) => /^B\d_close_on_berry$/.test(l) && byLabel[l]) ?? 'none', 'A_close_empty_freeair'),
  };

  // 4. latency per hidden-state class
  const lat = (pred) => rows.filter(pred).map((x) => ({ label: x.label, wallMs: x.wallMs, simWaitSec: x.simWaitSec }));
  report.latency = {
    handOpen_releasingBerry: lat((x) => x.label === 'B_open_release_over_bin'),
    handOpen_empty: lat((x) => /open/.test(x.label) && x.tool === 'set_hand_grasp' && x.label !== 'B_open_release_over_bin'),
    handClose_onBerry: lat((x) => /close_on_berry/.test(x.label)),
    handClose_empty: lat((x) => /close_empty/.test(x.label)),
    arm_blocked: lat((x) => x.armBlocked && x.tool.startsWith('move_arm')),
    arm_free: lat((x) => !x.armContact && x.tool.startsWith('move_arm')),
    base_blocked: lat((x) => x.tool === 'move_base' && x.baseBlocked),
    base_free: lat((x) => x.tool === 'move_base' && !x.baseBlocked),
  };

  // 5. probe pilot: single-field predictors of hidden state
  const probe = (truthKey, filter) => {
    const rs = rows.filter(filter);
    const fields = new Set(rs.flatMap((x) => Object.keys(x.pilot)));
    const ys = rs.map((x) => x[truthKey]);
    const res = [];
    for (const f of fields) {
      const xs = rs.map((x) => (typeof x.pilot[f] === 'boolean' ? Number(x.pilot[f]) : typeof x.pilot[f] === 'number' ? x.pilot[f] : x.pilot[f] === null ? -1 : NaN));
      const ba = bestThresholdBalancedAcc(xs, ys);
      if (ba !== null && ba >= 0.75) res.push({ field: f, balancedAcc: Math.round(ba * 100) / 100, honest: honestReason(f) });
    }
    res.sort((a, b) => b.balancedAcc - a.balancedAcc);
    const pos = ys.filter(Boolean).length;
    // With fewer than 3 cases per class any varying field separates them: not evidence either way
    if (pos < 3 || rs.length - pos < 3) return { n: rs.length, positives: pos, insufficient: true, unexplained: [], explainedTop: [] };
    return { n: rs.length, positives: pos, unexplained: res.filter((r) => !r.honest), explainedTop: res.filter((r) => r.honest).slice(0, 10) };
  };
  report.probePilot = {
    held: probe('held', () => true),
    armBlocked_moveArm: probe('armBlocked', (x) => x.tool.startsWith('move_arm')),
    baseBlocked_moveBase: probe('baseBlocked', (x) => x.tool === 'move_base'),
  };
  // autofocus: wrist focusDistanceM constant (manual value) while AF is on, whatever the scene depth
  const af = rows.map((x) => x.pilot['proprioception.cameras.wrist.focusDistanceM']).filter((v) => v !== undefined);
  report.checks.wristFocusValues = [...new Set(af)];
  report.checks.trueWristFocusValues = [...new Set(trace.events.map((e) => e.truth?.readout?.camerasFocusM?.wrist).filter((v) => v !== undefined))].slice(0, 12);

  // 6. Relative-arm-move contact-leak regression check: free space vs shallow rim contact
  {
    const armPadDisabled = PROXY_ARGS.some((a, i) => a === '--arm-latency-floor-ms=0' || (a === '--arm-latency-floor-ms' && PROXY_ARGS[i + 1] === '0'));
    const replyByLabel = Object.fromEntries(pilotReplies.filter((r) => r.endpoint.startsWith('/tool/')).map((r) => [r.label, r]));
    const vecDistMm = (a, b) => (Array.isArray(a) && Array.isArray(b) ? Math.round(Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) * 100000) / 100 : null);
    const evalRelMove = (preLabel, moveLabel, preOracleKey, toolName, args) => {
      const preR = replyByLabel[preLabel];
      const movR = replyByLabel[moveLabel];
      const preRow = byLabel[preLabel];
      const movRow = byLabel[moveLabel];
      if (!preR || !movR || !preRow || !movRow) return null;
      const preOp = sc.fPreOracle?.[preOracleKey] ?? null;
      const prevTgt = preR.body.proprioception?.arm?.targetPosRobotFrame;
      const postTgt = movR.body.proprioception?.arm?.targetPosRobotFrame;
      let expected = null;
      if (Array.isArray(prevTgt)) {
        if (toolName === 'move_arm_delta') {
          expected = [prevTgt[0] + (args.dx ?? 0), Math.max(0.14, prevTgt[1] + (args.dy ?? 0)), prevTgt[2] + (args.dz ?? 0)];
        } else {
          const ax = preR.body.proprioception?.arm?.wristCamAxesRobotFrame;
          if (ax) {
            const f = args.forward_m ?? 0, rt = args.right_m ?? 0, u = args.up_m ?? 0;
            expected = [
              prevTgt[0] + ax.forward[0] * f + ax.right[0] * rt + ax.up[0] * u,
              Math.max(0.14, prevTgt[1] + ax.forward[1] * f + ax.right[1] * rt + ax.up[1] * u),
              prevTgt[2] + ax.forward[2] * f + ax.right[2] * rt + ax.up[2] * u,
            ];
          }
        }
      }
      return {
        preTruthContact: Boolean(preOp ? preOp.inRigidContact || preOp.collisionStalled : preRow.armContact),
        preTruthTrackErrMm: preOp?.trackingErrorMm ?? null,
        prePilotSettled: preR.body.proprioception?.arm?.isSettled,
        prePilotStoppedShort: preR.body.proprioception?.arm?.stoppedShort,
        targetShiftMm: vecDistMm(postTgt, expected),
        wallMs: movRow.wallMs,
        simWaitSec: movRow.simWaitSec,
      };
    };
    const cases = [
      { key: 'delta_short', tool: 'move_arm_delta', args: { dy: 0.01 } },
      { key: 'delta_long', tool: 'move_arm_delta', args: { dy: 0.08 } },
      { key: 'cam_delta', tool: 'move_arm_camera_delta', args: { up_m: 0.01 } },
    ];
    const comparisons = {};
    let passed = sc.shallowRimY !== null;
    for (const c of cases) {
      const free = evalRelMove(`F_free_pre_${c.key}`, `F_free_${c.key}`, `free_${c.key}`, c.tool, c.args);
      const rim = evalRelMove(`F_rim_pre_${c.key}`, `F_rim_${c.key}`, `rim_${c.key}`, c.tool, c.args);
      const wallDiffMs = free && rim ? Math.abs(rim.wallMs - free.wallMs) : null;
      const targetOk = free && rim && free.targetShiftMm <= 0.5 && rim.targetShiftMm <= 0.5;
      const contactValid = Boolean(free && rim && !free.preTruthContact && rim.preTruthContact && rim.prePilotSettled === true && rim.prePilotStoppedShort === false);
      const timingOk = armPadDisabled ? true : wallDiffMs !== null && wallDiffMs <= 150;
      const caseOk = Boolean(contactValid && targetOk && timingOk);
      if (!caseOk) passed = false;
      comparisons[c.key] = { free, rim, wallDiffMs, contactValid, targetOk, timingOk, ok: caseOk };
    }
    report.checks.relativeArmMoveContactLeak = { shallowRimY: sc.shallowRimY, armPadDisabled, passed, comparisons };
  }

  fs.writeFileSync(path.join(OUT, 'leak_audit_report.json'), JSON.stringify(report, null, 2) + '\n');
  fs.writeFileSync(path.join(OUT, 'pilot_replies.json'), JSON.stringify(pilotReplies, null, 1) + '\n');
  const summary = {
    out: OUT,
    held: sc.held,
    binnedAfterDrop: sc.binnedAfterDrop,
    truth: report.truthSummary,
    forbiddenKeysLeaked: leaked.length,
    specMentionsRemovedFields: report.checks.specMentionsRemovedFields,
    keySetStable: report.checks.keySetStable,
    wristFocusValues: report.checks.wristFocusValues,
    relativeArmMoveContactLeak: {
      passed: report.checks.relativeArmMoveContactLeak.passed,
      cases: Object.fromEntries(
        Object.entries(report.checks.relativeArmMoveContactLeak.comparisons).map(([k, v]) => [
          k,
          v.free && v.rim
            ? {
                ok: v.ok,
                rimPreContact: v.rim.preTruthContact,
                rimPreSettled: v.rim.prePilotSettled,
                targetShiftMm: [v.free.targetShiftMm, v.rim.targetShiftMm],
                wallMs: [v.free.wallMs, v.rim.wallMs],
                simWaitSec: [v.free.simWaitSec, v.rim.simWaitSec],
              }
            : null,
        ]),
      ),
    },
    matchedPairsUnexplained: Object.fromEntries(Object.entries(report.matchedPairs).map(([k, v]) => [k, v ? v.unexplained.map((d) => d.field) : 'n/a'])),
    probeUnexplained: Object.fromEntries(Object.entries(report.probePilot).map(([k, v]) => [k, v.insufficient ? `insufficient (n=${v.n}, positives=${v.positives})` : v.unexplained.map((d) => `${d.field}:${d.balancedAcc}`)])),
    latency: Object.fromEntries(Object.entries(report.latency).map(([k, v]) => [k, v.map((x) => `${x.wallMs}ms/sim${x.simWaitSec}s`)])),
  };
  console.log(JSON.stringify(summary, null, 2));
}

main().catch((e) => {
  console.error(e);
  process.exit(2);
});
