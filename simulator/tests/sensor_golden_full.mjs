#!/usr/bin/env node
// Golden test: `--sensor-profile full` must give BYTE-IDENTICAL pilot replies and trace content to a reference
// pre-sensor-profile proxy checkout, apart from the additive sensor stamp in trace meta.
//
// 1. record: the historical proxy drives a scripted session (every tool, a bin collision, error paths, /spec,
//    /proprioception, stop, /traces) against the live sim THROUGH a recording tap (TAP_PORT -> SIM_URL).
// 2. replay: the recorded sim traffic is served back by a mock sim on TAP_PORT; the same script runs through
//    (a) the historical proxy again (control: shows the normalisation removes only wall-clock jitter) and
//    (b) this tree's proxy with --sensor-profile full. The mock checks every non-keyframe sim request matches the
//    recording exactly (so full mode also makes the same sim requests, no extra readouts).
// 3. diff replies, trace.json and frame PNGs after replacing wall-clock fields (tStartMs/tEndMs/durationMs/
//    thinkGapMs/rawWallDurationMs/wallTimeMs/total*Ms/elapsedWallMs) and the traces-dir prefix.
//
// Usage (cwd = this tree): node tests/sensor_golden_full.mjs --base-proxy-dir <dir with the historical proxy/>
//   [--sim-url http://127.0.0.1:5274] [--tap-port 5270] [--base-port 8870] [--new-port 8874] [--out <dir>]
//   [--replay-only <recording.json>]

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';

const ROOT = path.resolve(import.meta.dirname, '..');
const arg = (name, def) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : def;
};
const SIM_URL = arg('--sim-url', 'http://127.0.0.1:5274');
const TAP_PORT = Number(arg('--tap-port', 5270));
const BASE_PORT = Number(arg('--base-port', 8870));
const NEW_PORT = Number(arg('--new-port', 8874));
const BASE_DIR = path.resolve(arg('--base-proxy-dir', ''));
const OUT = path.resolve(arg('--out', path.join(process.env.TMPDIR || '/tmp', 'golden_full')));
const REPLAY_ONLY = arg('--replay-only', null);
const GAP_MS = 350;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });

function readBody(req) {
  return new Promise((resolve) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
  });
}

// ---- recording tap ----
function startTap(recording) {
  const server = http.createServer(async (req, res) => {
    const body = await readBody(req);
    const r = await fetch(`${SIM_URL}${req.url}`, {
      method: req.method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body || undefined,
    });
    const text = await r.text();
    recording.push({ method: req.method, url: req.url, body, status: r.status, resBody: text });
    res.statusCode = r.status;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.end(text);
  });
  return new Promise((resolve) => server.listen(TAP_PORT, '127.0.0.1', () => resolve(server)));
}

// ---- replay mock ----
function startMock(recording, log) {
  let cursor = 0;
  const isKf = (e) => e.method === 'GET' && e.url.startsWith('/api/sim/keyframes');
  const takeKfRun = (acc) => {
    while (cursor < recording.length && isKf(recording[cursor])) {
      const j = JSON.parse(recording[cursor].resBody);
      acc.keyframes.push(...(j.keyframes || []));
      acc.recording = j.recording;
      cursor++;
    }
  };
  let pending = { keyframes: [], recording: undefined };
  const server = http.createServer(async (req, res) => {
    const body = await readBody(req);
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    if (req.method === 'GET' && req.url.startsWith('/api/sim/keyframes')) {
      const acc = { keyframes: pending.keyframes, recording: pending.recording };
      pending = { keyframes: [], recording: undefined };
      takeKfRun(acc);
      log.push({ kf: acc.keyframes.length });
      res.end(JSON.stringify({ ok: true, keyframes: acc.keyframes, ...(acc.recording !== undefined ? { recording: acc.recording } : { recording: true }) }));
      return;
    }
    // non-keyframe request: keyframe drains recorded before it are handed to the next drain
    takeKfRun(pending);
    const exp = recording[cursor];
    if (!exp || exp.method !== req.method || exp.url !== req.url || exp.body !== body) {
      log.push({ mismatch: true, got: { method: req.method, url: req.url, body: body.slice(0, 300) }, expected: exp ? { method: exp.method, url: exp.url, body: exp.body.slice(0, 300) } : null });
      res.statusCode = 500;
      res.end(JSON.stringify({ ok: false, error: 'golden mock: unexpected sim request' }));
      return;
    }
    cursor++;
    log.push({ ok: `${req.method} ${req.url}` });
    res.statusCode = exp.status;
    res.end(exp.resBody);
  });
  return new Promise((resolve) => server.listen(TAP_PORT, '127.0.0.1', () => resolve({ server, remaining: () => recording.length - cursor })));
}

function spawnProxy(proxyDir, port, tracesDir, extra = []) {
  fs.rmSync(tracesDir, { recursive: true, force: true });
  fs.mkdirSync(tracesDir, { recursive: true });
  const child = spawn(process.execPath, [path.join(proxyDir, 'proxy-server.mjs'), '--port', String(port), '--sim-url', `http://127.0.0.1:${TAP_PORT}`, '--traces-dir', tracesDir, ...extra], {
    stdio: ['ignore', 'pipe', 'pipe'],
  });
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
        reject(new Error(`proxy did not start: ${log}`));
      }
    }, 50);
  });
}

async function call(proxyUrl, method, endpoint, body) {
  const r = await fetch(`${proxyUrl}${endpoint}`, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  return { endpoint, status: r.status, body: await r.text() };
}

/** The scripted session (fixed think gaps so wall timing is comparable). */
async function runScript(proxyUrl) {
  const out = [];
  const step = async (method, endpoint, body) => {
    out.push(await call(proxyUrl, method, endpoint, body));
    await sleep(GAP_MS);
  };
  const tool = (name, args = {}) => step('POST', `/tool/${name}`, args);
  await step('GET', '/spec');
  await step('POST', '/session/start', {
    id: 'golden_full',
    title: 'Golden full-profile session',
    weather: 'overcast',
    platform: 'quadruped',
    seed: 42,
    pilotModel: 'golden-script',
    taskPrompt: 'golden',
  });
  await tool('observe');
  await tool('record_thought', { thought: 'golden test start', intent: 'scan' });
  await tool('set_wrist_led', { on: true });
  await tool('set_camera_optics', { camera: 'wrist', focusDistanceM: 0.18, autofocus: false });
  await tool('set_camera_optics', { camera: 'wrist', autofocus: true });
  await tool('move_arm_ik', { x: 0.24, y: 0.6, z: -0.1, pitch: 0 });
  await tool('move_arm_camera_delta', { forward_m: 0.03, right_m: 0.01 });
  await tool('move_arm_delta', { dy: 0.03 });
  await tool('set_hand_grasp', { preset: 'harvest_cup', closure: 0.84, compliance: 0.88 });
  await tool('set_hand_fingers', { index: 0.2, thumb: { flex: 0.3, abduct: 0.1 } });
  await tool('set_hand_grasp', { preset: 'open' });
  await tool('set_arm_joints', { shoulder_pan: 0.2, wrist_roll: 0.1 });
  // bin collision: hover above the bin, then push down into its floor (confirmed stall), back off
  await tool('move_arm_ik', { x: 0.0, y: 0.68, z: 0.145, pitch: -0.35, speed: 0.8 });
  await tool('move_arm_ik', { x: 0.0, y: 0.42, z: 0.145, pitch: -0.5 });
  await tool('move_arm_delta', { dy: 0.12 });
  await tool('move_arm_ik', { x: 0.24, y: 0.62, z: -0.1, pitch: 0 });
  await tool('move_base', { vx: 0.2, durationMs: 800 });
  await tool('move_base', { yawRate: 0.3, durationMs: 500 });
  await tool('set_hand_grasp', { preset: 'bogus' });
  await tool('move_arm_ik', { x: 'a', y: 0.6, z: 0 });
  await step('GET', '/proprioception');
  await tool('observe', { cameras: ['wrist'] });
  await step('POST', '/session/stop', { summary: 'golden' });
  await step('GET', '/traces');
  await step('GET', '/traces/golden_full');
  await step('GET', '/traces/golden_full?oracle=1');
  return out;
}

const TIMING_KEYS = new Set(['tStartMs', 'tEndMs', 'durationMs', 'thinkGapMs', 'rawWallDurationMs', 'wallTimeMs', 'totalWallDurationMs', 'totalThinkMs', 'totalActionMs', 'elapsedWallMs', 'updatedAt']);
const STAMP_KEYS = new Set(['sensorProfile', 'extraSensors', 'noiseSeed', 'specHash', 'engineHash', 'sensorConfig']);
function normalize(val, tracesDir, timing, dropStamps, keyPath = '') {
  if (typeof val === 'string') return val.split(tracesDir).join('<TRACES>');
  if (val === null || typeof val !== 'object') return val;
  if (Array.isArray(val)) return val.map((v) => normalize(v, tracesDir, timing, dropStamps, keyPath));
  const out = {};
  for (const [k, v] of Object.entries(val)) {
    if (TIMING_KEYS.has(k) && (typeof v === 'number' || k === 'updatedAt')) {
      if (typeof v === 'number') timing.push({ k: `${keyPath}.${k}`, v });
      out[k] = '<t>';
    } else if (dropStamps && (keyPath === '.meta' || keyPath === '.body.trace.meta') && STAMP_KEYS.has(k)) {
      continue;
    } else {
      out[k] = normalize(v, tracesDir, timing, dropStamps, `${keyPath}.${k}`.replace(/\.\d+$/, ''));
    }
  }
  return out;
}

async function replay(recording, label, proxyDir, port, extra) {
  const tracesDir = path.join(OUT, `traces_${label}`);
  const log = [];
  const mock = await startMock(JSON.parse(JSON.stringify(recording)), log);
  const p = await spawnProxy(proxyDir, port, tracesDir, extra);
  const replies = await runScript(`http://127.0.0.1:${port}`);
  p.child.kill('SIGTERM');
  await sleep(300);
  mock.server.close();
  const trace = fs.readFileSync(path.join(tracesDir, 'golden_full', 'trace.json'), 'utf8');
  const frames = fs.readdirSync(path.join(tracesDir, 'golden_full', 'frames')).sort();
  const frameBytes = Object.fromEntries(frames.map((f) => [f, fs.readFileSync(path.join(tracesDir, 'golden_full', 'frames', f)).toString('base64')]));
  fs.writeFileSync(path.join(OUT, `replies_${label}.json`), JSON.stringify(replies, null, 1));
  return { label, tracesDir, replies, trace, frameBytes, mismatches: log.filter((l) => l.mismatch), remaining: mock.remaining(), proxyLog: p.log() };
}

function compare(a, b) {
  const ta = [];
  const tb = [];
  const report = { replies: [], trace: null, frames: null, timingMaxAbsDiffMs: 0 };
  for (let i = 0; i < Math.max(a.replies.length, b.replies.length); i++) {
    const ra = a.replies[i];
    const rb = b.replies[i];
    // Trace downloads (GET /traces/<id>) carry the trace meta, so they differ by the additive sensor stamp only;
    // every other reply (incl. the session-stop meta) is compared with nothing dropped.
    const isTraceDownload = /^\/traces\/[^/]+/.test(ra?.endpoint ?? '');
    const rawSame = ra?.body === rb?.body;
    const na = JSON.stringify(normalize({ status: ra?.status, body: JSON.parse(ra?.body ?? 'null') }, a.tracesDir, ta, isTraceDownload));
    const nb = JSON.stringify(normalize({ status: rb?.status, body: JSON.parse(rb?.body ?? 'null') }, b.tracesDir, tb, isTraceDownload));
    report.replies.push({ i, endpoint: ra?.endpoint, identical: na === nb, rawBytesIdentical: rawSame, ...(isTraceDownload ? { stampDropped: true } : {}), ...(na !== nb ? { a: na.slice(0, 400), b: nb.slice(0, 400) } : {}) });
  }
  const trA = JSON.parse(a.trace);
  const trB = JSON.parse(b.trace);
  const stampsB = Object.fromEntries(Object.entries(trB.meta).filter(([k]) => STAMP_KEYS.has(k)));
  const nA = JSON.stringify(normalize(trA, a.tracesDir, ta, true));
  const nB = JSON.stringify(normalize(trB, b.tracesDir, tb, true));
  let firstDiff = -1;
  if (nA !== nB) for (let i = 0; i < Math.max(nA.length, nB.length); i++) if (nA[i] !== nB[i]) { firstDiff = i; break; }
  report.trace = {
    identicalAfterNormalisation: nA === nB,
    bytesA: a.trace.length,
    bytesB: b.trace.length,
    events: trA.events.length,
    keyframes: [trA.keyframes.length, trB.keyframes.length],
    stampAddedByB: stampsB,
    ...(firstDiff >= 0 ? { firstDiffAt: firstDiff, a: nA.slice(Math.max(0, firstDiff - 200), firstDiff + 200), b: nB.slice(Math.max(0, firstDiff - 200), firstDiff + 200) } : {}),
  };
  const fa = Object.keys(a.frameBytes);
  const fb = Object.keys(b.frameBytes);
  report.frames = { count: fa.length, identical: fa.length === fb.length && fa.every((f) => a.frameBytes[f] === b.frameBytes[f]) };
  if (ta.length === tb.length) {
    // Reply tStartMs/tEndMs are "now - startedAtMs" where startedAtMs comes from the RECORDED sim reply, so they
    // carry a constant offset (time between the two replays); report that offset and the jitter around it.
    const offs = [];
    for (let i = 0; i < ta.length; i++) {
      const d = tb[i].v - ta[i].v;
      if (/^\.body\.t(Start|End)Ms$/.test(ta[i].k)) offs.push(d);
      else report.timingMaxAbsDiffMs = Math.max(report.timingMaxAbsDiffMs, Math.abs(d));
    }
    if (offs.length) {
      report.replyClockOffsetMs = Math.round(offs.reduce((a2, v) => a2 + v, 0) / offs.length);
      report.replyClockJitterMs = Math.max(...offs) - Math.min(...offs);
    }
  } else {
    report.timingMaxAbsDiffMs = `field count differs ${ta.length} vs ${tb.length}`;
  }
  report.repliesIdentical = report.replies.every((r) => r.identical);
  return report;
}

async function main() {
  if (!fs.existsSync(path.join(BASE_DIR, 'proxy-server.mjs'))) throw new Error(`--base-proxy-dir ${BASE_DIR} has no proxy-server.mjs`);
  let recording;
  let liveReplies = null;
  if (REPLAY_ONLY) {
    recording = JSON.parse(fs.readFileSync(REPLAY_ONLY, 'utf8'));
  } else {
    recording = [];
    const tap = await startTap(recording);
    const tracesDir = path.join(OUT, 'traces_record');
    const p = await spawnProxy(BASE_DIR, BASE_PORT, tracesDir);
    liveReplies = await runScript(`http://127.0.0.1:${BASE_PORT}`);
    p.child.kill('SIGTERM');
    await sleep(300);
    tap.close();
    fs.writeFileSync(path.join(OUT, 'recording.json'), JSON.stringify(recording));
  }
  const control = await replay(recording, 'base_replay', BASE_DIR, BASE_PORT, []);
  const candidate = await replay(recording, 'new_full', path.join(ROOT, 'proxy'), NEW_PORT, ['--sensor-profile', 'full']);
  const report = {
    simUrl: SIM_URL,
    recordedSimRequests: recording.length,
    liveRecordReplies: liveReplies ? liveReplies.map((r) => ({ endpoint: r.endpoint, status: r.status })) : null,
    control: { mismatches: control.mismatches, unconsumed: control.remaining },
    candidate: { mismatches: candidate.mismatches, unconsumed: candidate.remaining },
    baseReplayVsNewFull: compare(control, candidate),
  };
  // Show that the content really exercised the contact / grasp / error paths
  const tr = JSON.parse(candidate.trace);
  report.coverage = {
    tools: [...new Set(tr.events.map((e) => e.tool))],
    blockedEvents: tr.events.filter((e) => e.resultSummary?.blockedByCollision).map((e) => e.seq),
    inContactEvents: tr.events.filter((e) => e.resultSummary?.inRigidContact).map((e) => e.seq),
    errorEvents: tr.events.filter((e) => !e.ok).map((e) => e.seq),
  };
  fs.writeFileSync(path.join(OUT, 'golden_report.json'), JSON.stringify(report, null, 2) + '\n');
  const b = report.baseReplayVsNewFull;
  console.log(JSON.stringify({ out: OUT, recordedSimRequests: recording.length, controlMismatches: control.mismatches.length, candidateMismatches: candidate.mismatches.length, candidateUnconsumed: candidate.remaining, repliesIdentical: b.repliesIdentical, replies: b.replies.length, traceIdentical: b.trace.identicalAfterNormalisation, framesIdentical: b.frames.identical, frames: b.frames.count, timingMaxAbsDiffMs: b.timingMaxAbsDiffMs, replyClockOffsetMs: b.replyClockOffsetMs, replyClockJitterMs: b.replyClockJitterMs, stamp: b.trace.stampAddedByB, coverage: report.coverage }, null, 2));
  const pass = b.repliesIdentical && b.trace.identicalAfterNormalisation && b.frames.identical && candidate.mismatches.length === 0 && control.mismatches.length === 0;
  process.exit(pass ? 0 : 1);
}

main().catch((err) => {
  console.error(err);
  process.exit(2);
});
