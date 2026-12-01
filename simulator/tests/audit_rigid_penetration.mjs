#!/usr/bin/env node
/**
 * Rigid-Obstacle Penetration Audit & Adversarial Collision Verification Harness
 *
 * Modes:
 *   --mode baseline      Audit every trace in /traces/index.json (or --trace <id>) in Read-Only Replay with
 *                        exact analytic robot-vs-rigid penetration (per link, per obstacle id/role, worst time):
 *                        at every unique motion keyframe AND at --interp N evenly spaced interpolated poses inside
 *                        every moving keyframe interval (the replayer lerps joints, which can cut corners through
 *                        obstacles the live arm slid around, INT-5). Keyframe-only and interpolated maxima are
 *                        reported separately, plus platform-vs-environment penetration. Exit 1 if any trace
 *                        exceeds 1.0 mm (the user's rule).
 *   --mode adversarial   Live verification in Orchard (AgriPup-Q12 & LeRover-4WD) and Focus Lab: slam the arm/hand
 *                        into every rigid obstacle class (bin wall/rim/floor, chassis, mast, mast brace, raised
 *                        bed/ground, trellis post, guide wire, Focus tray/pedestal/pot), drive the base into the
 *                        trellis with the arm extended and the rover into a post, check the tool-path slide-off
 *                        (F2/INT-1), and run the normal Focus / Orchard picks with zero stray contacts (case 13).
 *                        Every case records the per-frame set of contacted obstacle IDs and can require specific
 *                        IDs. The recorded window runs on the engine CAPTURE CLOCK: every sample advances exactly
 *                        2 physics steps (1/30 s) and renders the frame its screenshot shows, so clips are true 1.00x
 *                        with one distinct sim state per video frame (sim clock burned in); penetration is checked on
 *                        EVERY physics step through the engine post-step hook and gated at 1.0 mm.
 *
 * CLI flags:
 *   --mode <baseline|adversarial>  (default: baseline)
 *   --trace <id>                   baseline: audit one trace only
 *   --interp <N>                   baseline: sub-samples per moving keyframe interval (default 8; 0/1 = keyframes only)
 *   --traces-dir <dir>             baseline: audit every <dir>/<id>/trace.json (e.g. a proxy --traces-dir scratch dir)
 *                                  instead of the page's /traces/index.json (public/traces)
 *   --trace-file <file>            baseline: audit one trace.json from disk
 *   --cases <list>                 adversarial: comma-separated case numbers and/or names (default: all)
 *   --iter <N>                     iteration tag used in output file names (default: 20)
 *   --outdir <dir>                 output folder (default: a fresh mkdtemp folder under os.tmpdir(), printed)
 *   --port <N>                     dedicated Vite port this script spawns (default 5189, --strictPort)
 *   --url <http://host:port>       reuse an already running sim dev server instead of spawning Vite
 *   --cdp-port <N>                 headless Chromium remote-debugging port (default 9695)
 *   --no-video                     adversarial: skip JPEG capture + MP4 encoding (less CPU)
 *   --allow-software-gl            run even if WebGL fell back to a CPU rasteriser (default: abort, CPU hog)
 *
 * Contract fields used (tolerated when absent, reported as explicit FAIL reasons instead of crashing):
 *   getRigidCollisionState().{stalled,contact,sliding,noProgressSec}, getBaseCollisionState(),
 *   tool results .isSettled/.blockedByCollision/.inRigidContact/.trackingErrorM, proprioception
 *   arm.inRigidContact / base.blockedByCollision.
 */

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { launchHeadlessBrowser } from './cdp.mjs';
import { captureStats, encodeTrueSpeedMp4, VIDEO_FPS } from './video_util.mjs';

const PROJECT_ROOT = path.resolve(import.meta.dirname, '..');
const FFMPEG_BIN = '/usr/bin/ffmpeg';
const FFPROBE_BIN = '/usr/bin/ffprobe';
const DEFAULT_PORT = 5189;
const DEFAULT_CDP_PORT = 9695;
/** The user's own interactive dev server: never the default target (hot-reloads on every src edit) */
const USER_DEV_PORT = 5173;

/**
 * Acceptance limit: the user's 1.0 mm rule (robot contact tolerance 0.8 mm), checked on EVERY physics step through the
 * engine post-step hook (QS-2 / V5 / E2E-10; it was 1.2 mm, checked only at the ~5 Hz samples)
 */
const PEN_LIMIT_M = 0.0010;
/** Robot inside a non-grasped berry / calyx / cane (soft tissue: elastic contact dent allowance) */
const PLANT_PEN_LIMIT_M = 0.002;
/** Leaf blade points (the engine reports leaf penetration > 2 mm only) */
const PLANT_LEAF_PEN_LIMIT_M = 0.003;
/** Physics steps per captured video frame on the capture clock: 2 x 1/60 s = one distinct sim state per 1/30 s */
const CAPTURE_STEPS = 2;
/** A clip with fewer distinct sim states per second of sim than this is a slideshow and FAILs (QS-1 / V1) */
const MIN_DISTINCT_CAPTURE_HZ = 25;
/** Hides every HUD / panel overlay (selected-berry card, LLM harness, camera deck) so clips show only the 3D view */
const HIDE_HUD_EXPR = `(() => {
  if (!document.getElementById('qa-hide-hud')) {
    const st = document.createElement('style');
    st.id = 'qa-hide-hud';
    st.textContent = '.sim-app-root > :not(.sim-viewport) { display: none !important; }';
    document.head.appendChild(st);
  }
  return true;
})()`;
/** Overlap >= 0.01 mm counts as touching an obstacle */
const CONTACT_EPS_M = 1e-5;
/** Max per-case contact-frame records kept in the JSON report */
const MAX_CONTACT_FRAME_RECORDS = 600;
const SOFTWARE_GL_RE = /swiftshader|llvmpipe|lavapipe|softpipe|software/i;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const round = (n, d = 4) => (Number.isFinite(Number(n)) ? Number(Number(n).toFixed(d)) : null);
const mm = (m) => round((m || 0) * 1000, 3);

function parseArgs(argv) {
  const opts = {
    mode: 'baseline',
    trace: '',
    tracesDir: '',
    traceFile: '',
    interp: 8,
    cases: '',
    port: Number(process.env.SIM_PORT || DEFAULT_PORT),
    url: process.env.SIM_URL || '',
    cdpPort: DEFAULT_CDP_PORT,
    outdir: '',
    iter: 20,
    video: true,
    allowSoftwareGl: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const v = argv[i + 1];
    if (k === '--mode' && v) {
      opts.mode = v;
      i++;
    } else if (k === '--trace' && v) {
      opts.trace = v;
      i++;
    } else if (k === '--traces-dir' && v) {
      opts.tracesDir = path.resolve(v);
      i++;
    } else if (k === '--trace-file' && v) {
      opts.traceFile = path.resolve(v);
      i++;
    } else if (k === '--interp' && v !== undefined) {
      opts.interp = Math.max(0, Math.min(64, Math.round(Number(v) || 0)));
      i++;
    } else if (k === '--cases' && v) {
      opts.cases = v;
      i++;
    } else if (k === '--port' && v) {
      opts.port = Number(v) || DEFAULT_PORT;
      i++;
    } else if (k === '--url' && v) {
      opts.url = v;
      i++;
    } else if (k === '--cdp-port' && v) {
      opts.cdpPort = Number(v) || DEFAULT_CDP_PORT;
      i++;
    } else if (k === '--outdir' && v) {
      opts.outdir = v;
      i++;
    } else if (k === '--iter' && v) {
      opts.iter = Number(v) || 20;
      i++;
    } else if (k === '--no-video') {
      opts.video = false;
    } else if (k === '--allow-software-gl') {
      opts.allowSoftwareGl = true;
    } else if (k === '--help' || k === '-h') {
      opts.help = true;
    } else {
      opts.unknown = (opts.unknown || []).concat(k);
    }
  }
  return opts;
}

async function isHttpUp(url) {
  try {
    const res = await fetch(url);
    return res.ok;
  } catch {
    return false;
  }
}

/** Spawn a private Vite on a dedicated port (--strictPort: a busy port is an error, never a silent reuse) */
function startOwnVite(port) {
  // Frozen server (HMR + file watcher off, proxy/vite-frozen.mjs): a src/ edit mid-audit must not hot-reload the page
  const proc = spawn(process.execPath, [path.join(PROJECT_ROOT, 'proxy', 'vite-frozen.mjs'), '--host', '127.0.0.1', '--port', String(port)], {
    cwd: PROJECT_ROOT,
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, FORCE_COLOR: '0' },
  });
  const logs = [];
  proc.stdout.on('data', (d) => logs.push(String(d)));
  proc.stderr.on('data', (d) => logs.push(String(d)));
  return { proc, logs };
}

async function waitForOwnVite(vite, url, timeoutMs = 30000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (vite.proc.exitCode !== null) {
      throw new Error(
        `Vite exited (code ${vite.proc.exitCode}) before serving ${url}. Port busy? Pass --port <free port> ` +
          `or --url <running sim server>.\n${vite.logs.join('').slice(-2000)}`
      );
    }
    if (await isHttpUp(url)) return true;
    await sleep(200);
  }
  throw new Error(`Timed out waiting for Vite server at ${url}`);
}

async function stopOwnVite(vite) {
  if (!vite || vite.proc.exitCode !== null) return;
  try {
    vite.proc.kill('SIGTERM');
  } catch {}
  const start = Date.now();
  while (vite.proc.exitCode === null && Date.now() - start < 2000) await sleep(100);
  if (vite.proc.exitCode === null) {
    try {
      vite.proc.kill('SIGKILL');
    } catch {}
  }
}

async function waitRaf(browser, count = 3) {
  await browser.evaluate(`new Promise((resolve) => {
    let rem = ${count};
    const step = () => { if (--rem <= 0) resolve(true); else requestAnimationFrame(step); };
    requestAnimationFrame(step);
  })`);
}

async function waitSimAdvance(browser, deltaSimSec, maxWallMs = 15000) {
  const tStart = await browser.evaluate(`window.__SIM__.getState().simTimeSec`);
  const wallStart = Date.now();
  while (Date.now() - wallStart < maxWallMs) {
    const tNow = await browser.evaluate(`window.__SIM__.getState().simTimeSec`);
    if (tNow - tStart >= deltaSimSec) return tNow;
    await sleep(40);
  }
  return browser.evaluate(`window.__SIM__.getState().simTimeSec`);
}

/** WebGL renderer of the sim's own canvas context (fallback: a fresh probe context in the same GPU process) */
async function queryGpuInfo(browser) {
  return browser.evaluate(`(() => {
    const out = { renderer: 'unknown', vendor: 'unknown', glVersion: 'unknown', source: 'none', canvasWidth: 0, canvasHeight: 0 };
    const read = (gl, source) => {
      if (!gl) return false;
      out.glVersion = gl.getParameter(gl.VERSION) || out.glVersion;
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      out.renderer = (dbg && gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) || gl.getParameter(gl.RENDERER) || out.renderer;
      out.vendor = (dbg && gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL)) || gl.getParameter(gl.VENDOR) || out.vendor;
      out.source = source;
      return true;
    };
    try {
      const canvas = document.querySelector('canvas');
      if (canvas) {
        out.canvasWidth = canvas.width;
        out.canvasHeight = canvas.height;
        // Returns the existing context when the sim already created a webgl2 context on this canvas
        if (read(canvas.getContext('webgl2'), 'sim-canvas')) return out;
      }
      const probe = document.createElement('canvas');
      read(probe.getContext('webgl2') || probe.getContext('webgl'), 'probe-canvas');
    } catch (e) {
      out.error = String(e);
    }
    return out;
  })()`);
}

/** One output frame (1/30 s) of tail after the last capture */
const MP4_TAIL_SEC = 1 / VIDEO_FPS;

/** True-1.00x mp4 from the capture-clock frames ({ frameIdx, simTimeSec }) written as frame_NNNN.jpg in tmpDir */
function encodeRealTimeMp4(tmpDir, frames, outPath, label) {
  const enc = encodeTrueSpeedMp4({
    tmpDir,
    outPath,
    label,
    frames: frames.map((f) => ({ simTimeSec: f.simTimeSec, file: path.join(tmpDir, `frame_${String(f.frameIdx).padStart(4, '0')}.jpg`) })),
  });
  return enc.durationSec;
}

/**
 * Obstacle-id pattern matching for requiredObstacleIds / forbidContactsExcept:
 *   'platform_mast_brace'  exact id
 *   'platform_bin_*'       prefix
 *   ['a', 'b_*']           any-of group
 */
export function matchesIdPattern(id, pattern) {
  if (Array.isArray(pattern)) return pattern.some((p) => matchesIdPattern(id, p));
  if (typeof pattern !== 'string' || typeof id !== 'string') return false;
  return pattern.endsWith('*') ? id.startsWith(pattern.slice(0, -1)) : id === pattern;
}

const describePattern = (p) => (Array.isArray(p) ? `any of [${p.join(', ')}]` : p);

/**
 * In-page analytic 3D penetration kernel injected once into window.__RIGID_AUDIT__.
 * Exact capsule-vs-capsule, capsule-vs-OBB (including deep interior penetration) and OBB-vs-OBB (15-axis SAT),
 * with a conservative bounding-sphere reject, plus the modelled HarvestBin 4-wall/rim/floor fallback for pre-fix
 * baseline traces where HarvestBin emitted only 1 coarse foliage box.
 *   measureNow()          robot arm/hand links vs every rigid obstacle (so101_base vs its own mount excluded)
 *   measurePlatformNow()  platform_* parts (chassis, wheels, legs, mast, bin) vs environment obstacles
 *                         (posts, crossbars, wires, raised beds); the flat ground plane the wheels/feet stand on
 *                         is excluded
 * Both return the per-obstacle-id maximum (byObstacle) so callers can record every touched obstacle.
 */
export const IN_PAGE_AUDIT_KERNEL = `(() => {
  if (window.__RIGID_AUDIT__) return true;

  const ROBOT_ROLES = new Set(['arm', 'wrist_cam', 'palm', 'finger_pad']);
  const FLAT_GROUND_IDS = new Set(['orchard_ground_plane', 'sim-ground-plane', 'audit_ground_plane']);

  function quatToMat3(q) {
    const [x, y, z, w] = q || [0, 0, 0, 1];
    const x2 = x + x, y2 = y + y, z2 = z + z;
    const xx = x * x2, xy = x * y2, xz = x * z2;
    const yy = y * y2, yz = y * z2, zz = z * z2;
    const wx = w * x2, wy = w * y2, wz = w * z2;
    // Columns are local X, Y, Z axes in world space
    return [
      [1 - (yy + zz), xy + wz, xz - wy],
      [xy - wz, 1 - (xx + zz), yz + wx],
      [xz + wy, yz - wx, 1 - (xx + yy)],
    ];
  }

  function dot3(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  function sub3(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
  function cross3(a, b) {
    return [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0],
    ];
  }
  function worldToBoxLocal(pt, center, axes) {
    const d = sub3(pt, center);
    return [dot3(d, axes[0]), dot3(d, axes[1]), dot3(d, axes[2])];
  }
  function boxLocalToWorld(lp, center, axes) {
    return [
      center[0] + axes[0][0] * lp[0] + axes[1][0] * lp[1] + axes[2][0] * lp[2],
      center[1] + axes[0][1] * lp[0] + axes[1][1] * lp[1] + axes[2][1] * lp[2],
      center[2] + axes[0][2] * lp[0] + axes[1][2] * lp[1] + axes[2][2] * lp[2],
    ];
  }

  function segSegDist(p1, q1, p2, q2) {
    const d1 = sub3(q1, p1), d2 = sub3(q2, p2), r = sub3(p1, p2);
    const a = dot3(d1, d1), e = dot3(d2, d2), f = dot3(d2, r);
    let s = 0, t = 0;
    if (a <= 1e-10 && e <= 1e-10) return Math.hypot(r[0], r[1], r[2]);
    if (a <= 1e-10) {
      t = Math.max(0, Math.min(1, f / e));
    } else {
      const c = dot3(d1, r);
      if (e <= 1e-10) {
        s = Math.max(0, Math.min(1, -c / a));
      } else {
        const b = dot3(d1, d2);
        const denom = a * e - b * b;
        s = denom > 1e-10 ? Math.max(0, Math.min(1, (b * f - c * e) / denom)) : 0;
        t = (b * s + f) / e;
        if (t < 0) { t = 0; s = Math.max(0, Math.min(1, -c / a)); }
        else if (t > 1) { t = 1; s = Math.max(0, Math.min(1, (b - c) / a)); }
      }
    }
    const c1 = [p1[0] + d1[0] * s, p1[1] + d1[1] * s, p1[2] + d1[2] * s];
    const c2 = [p2[0] + d2[0] * t, p2[1] + d2[1] * t, p2[2] + d2[2] * t];
    return Math.hypot(c1[0] - c2[0], c1[1] - c2[1], c1[2] - c2[2]);
  }

  function pointToAabbSignedDist(p, he) {
    const dx = Math.abs(p[0]) - he[0];
    const dy = Math.abs(p[1]) - he[1];
    const dz = Math.abs(p[2]) - he[2];
    const ox = Math.max(dx, 0), oy = Math.max(dy, 0), oz = Math.max(dz, 0);
    const outDist = Math.hypot(ox, oy, oz);
    if (outDist > 0) return outDist;
    return Math.max(dx, dy, dz); // <= 0 when inside OBB
  }

  function capsuleVsBoxPen(cap, box) {
    const axes = quatToMat3(box.quat);
    const aL = worldToBoxLocal(cap.a, box.center, axes);
    const bL = worldToBoxLocal(cap.b, box.center, axes);
    const he = box.halfExtents;
    const evalT = (t) => pointToAabbSignedDist(
      [aL[0] + (bL[0] - aL[0]) * t, aL[1] + (bL[1] - aL[1]) * t, aL[2] + (bL[2] - aL[2]) * t],
      he
    );
    // Coarse 13-point scan + golden-section refinement around best interval
    let bestT = 0, bestS = evalT(0);
    const N = 12;
    for (let i = 1; i <= N; i++) {
      const t = i / N;
      const s = evalT(t);
      if (s < bestS) { bestS = s; bestT = t; }
    }
    let lo = Math.max(0, bestT - 1 / N);
    let hi = Math.min(1, bestT + 1 / N);
    const phi = 0.6180339887498949;
    let x1 = hi - phi * (hi - lo), x2 = lo + phi * (hi - lo);
    let f1 = evalT(x1), f2 = evalT(x2);
    for (let it = 0; it < 12; it++) {
      if (f1 < f2) {
        hi = x2; x2 = x1; f2 = f1; x1 = hi - phi * (hi - lo); f1 = evalT(x1);
      } else {
        lo = x1; x1 = x2; f1 = f2; x2 = lo + phi * (hi - lo); f2 = evalT(x2);
      }
    }
    const minSigned = Math.min(bestS, f1, f2);
    const pen = (cap.radius || 0) - minSigned;
    return pen > 0 ? pen : 0;
  }

  function obbVsObbPen(boxA, boxB) {
    const A = quatToMat3(boxA.quat);
    const B = quatToMat3(boxB.quat);
    const heA = boxA.halfExtents, heB = boxB.halfExtents;
    const T = sub3(boxB.center, boxA.center);
    let minOverlap = Infinity;
    const testAxis = (axis) => {
      const lenSq = dot3(axis, axis);
      if (lenSq < 1e-10) return true;
      const invLen = 1 / Math.sqrt(lenSq);
      const ax = axis[0] * invLen, ay = axis[1] * invLen, az = axis[2] * invLen;
      const n = [ax, ay, az];
      const dist = Math.abs(dot3(T, n));
      const rA =
        heA[0] * Math.abs(dot3(A[0], n)) +
        heA[1] * Math.abs(dot3(A[1], n)) +
        heA[2] * Math.abs(dot3(A[2], n));
      const rB =
        heB[0] * Math.abs(dot3(B[0], n)) +
        heB[1] * Math.abs(dot3(B[1], n)) +
        heB[2] * Math.abs(dot3(B[2], n));
      const overlap = rA + rB - dist;
      if (overlap <= 0) return false;
      if (overlap < minOverlap) minOverlap = overlap;
      return true;
    };
    for (let i = 0; i < 3; i++) if (!testAxis(A[i])) return 0;
    for (let j = 0; j < 3; j++) if (!testAxis(B[j])) return 0;
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) {
        if (!testAxis(cross3(A[i], B[j]))) return 0;
      }
    }
    return Number.isFinite(minOverlap) ? minOverlap : 0;
  }

  // Conservative bounding sphere [cx, cy, cz, r] (exact containment: capsule half-length + radius, box |he|)
  function boundSphere(p) {
    if (p.kind === 'capsule' && p.a && p.b) {
      const hx = (p.b[0] - p.a[0]) * 0.5, hy = (p.b[1] - p.a[1]) * 0.5, hz = (p.b[2] - p.a[2]) * 0.5;
      return [p.a[0] + hx, p.a[1] + hy, p.a[2] + hz, Math.hypot(hx, hy, hz) + (p.radius || 0)];
    }
    if (p.kind === 'box' && p.center && p.halfExtents) {
      const he = p.halfExtents;
      return [p.center[0], p.center[1], p.center[2], Math.hypot(he[0], he[1], he[2])];
    }
    return [0, -1e6, 0, 0];
  }

  function computePairPenetration(rPrim, oPrim, rS, oS) {
    if (rS && oS) {
      const dx = rS[0] - oS[0], dy = rS[1] - oS[1], dz = rS[2] - oS[2];
      const rr = rS[3] + oS[3];
      if (dx * dx + dy * dy + dz * dz > rr * rr) return 0;
    }
    if (rPrim.kind === 'capsule' && oPrim.kind === 'capsule') {
      const d = segSegDist(rPrim.a, rPrim.b, oPrim.a, oPrim.b);
      const pen = (rPrim.radius || 0) + (oPrim.radius || 0) - d;
      return pen > 0 ? pen : 0;
    }
    if (rPrim.kind === 'capsule' && oPrim.kind === 'box') {
      return capsuleVsBoxPen(rPrim, oPrim);
    }
    if (rPrim.kind === 'box' && oPrim.kind === 'capsule') {
      return capsuleVsBoxPen(oPrim, rPrim);
    }
    if (rPrim.kind === 'box' && oPrim.kind === 'box') {
      return obbVsObbPen(rPrim, oPrim);
    }
    return 0;
  }

  /**
   * Build exact modelled 4-wall + floor + rim OBBs from the legacy coarse HarvestBin box
   * (only used when HarvestBin has NOT yet been upgraded to emit individual rigid walls).
   */
  function expandLegacyHarvestBin(binBox) {
    const axes = quatToMat3(binBox.quat);
    // In HarvestBin.ts: innerW=0.21, innerH=0.105, innerD=0.155, wallT=0.008, baseT=0.010, foamT=0.008
    // wallTopY = 0.115, centerLocalY of coarse box = (0.115 + 0.020)*0.5 = 0.0675
    const originWorld = boxLocalToWorld([0, -0.0675, 0], binBox.center, axes);
    const makeBox = (id, lx, ly, lz, hx, hy, hz) => ({
      id,
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: boxLocalToWorld([lx, ly, lz], originWorld, axes),
      halfExtents: [hx, hy, hz],
      quat: binBox.quat,
    });
    return [
      makeBox('bin_floor', 0, 0.009, 0, 0.113, 0.009, 0.0855),
      makeBox('bin_wall_front_negZ', 0, 0.0575, -0.0815, 0.113, 0.0575, 0.004),
      makeBox('bin_wall_back_posZ', 0, 0.0575, 0.0815, 0.113, 0.0575, 0.004),
      makeBox('bin_wall_left_negX', -0.109, 0.0575, 0, 0.004, 0.0575, 0.0855),
      makeBox('bin_wall_right_posX', 0.109, 0.0575, 0, 0.004, 0.0575, 0.0855),
      // Beveled anti-spill collar rim around top opening (y = 0.115..0.127)
      makeBox('bin_rim_front_negZ', 0, 0.120, -0.083, 0.117, 0.006, 0.007),
      makeBox('bin_rim_back_posZ', 0, 0.120, 0.083, 0.117, 0.006, 0.007),
      makeBox('bin_rim_left_negX', -0.111, 0.120, 0, 0.007, 0.006, 0.089),
      makeBox('bin_rim_right_posX', 0.111, 0.120, 0, 0.007, 0.006, 0.089),
    ];
  }

  function isExcludedMountPair(rId, oId, oRole) {
    if (rId === 'so101_base') {
      if (oId === 'platform_chassis' || oId === 'focus_pedestal_plate' || oId === 'focus_pedestal_column' || oId.includes('chassis') || oId.includes('pedestal')) {
        return true;
      }
      if (oRole === 'base') return true;
    }
    return false;
  }

  function collectRigidObstacles(sim, allSolids) {
    // If SimEngine exposes getRigidObstacles() directly post-fix, use it verbatim!
    if (typeof sim.getRigidObstacles === 'function') {
      const direct = sim.getRigidObstacles();
      if (Array.isArray(direct) && direct.length > 0) return direct;
    }
    // If primitives carry rigid:true tags post-fix, use those directly!
    const taggedRigid = allSolids.filter((p) => !ROBOT_ROLES.has(p.role) && p.rigid === true);
    if (taggedRigid.length > 0) return taggedRigid;

    // Pre-fix baseline construction: expand single coarse HarvestBin box into exact 4 walls + floor + rim,
    // keep platform base/mast/legs/wheels, exclude non-rigid trellis wires, and add y=0 ground slab.
    const out = [];
    const binPrims = allSolids.filter((p) => p.role === 'bin');
    if (binPrims.length === 1 && binPrims[0].kind === 'box' && binPrims[0].id === 'platform_harvest_bin') {
      out.push(...expandLegacyHarvestBin(binPrims[0]));
    } else {
      out.push(...binPrims);
    }
    for (const p of allSolids) {
      if (ROBOT_ROLES.has(p.role) || p.role === 'bin' || p.role === 'wire') continue;
      out.push(p);
    }
    // Always include y=0 ground plane slab
    out.push({
      id: 'audit_ground_plane',
      kind: 'box',
      role: 'ground',
      rigid: true,
      center: [0, -0.25, 0],
      halfExtents: [25, 0.25, 25],
      quat: [0, 0, 0, 1],
    });
    return out;
  }

  function pairSweep(aPrims, bPrims, skipPair) {
    const aS = aPrims.map(boundSphere);
    const bS = bPrims.map(boundSphere);
    let maxPenM = 0;
    let worstLink = null;
    let worstLinkRole = null;
    let worstObstacleId = null;
    let worstObstacleRole = null;
    const byRole = {};
    const byLink = {};
    const byObstacle = {};
    const obstacleRole = {};
    for (let i = 0; i < aPrims.length; i++) {
      const rp = aPrims[i];
      for (let j = 0; j < bPrims.length; j++) {
        const op = bPrims[j];
        if (skipPair && skipPair(rp, op)) continue;
        const pen = computePairPenetration(rp, op, aS[i], bS[j]);
        if (pen > 0) {
          if (pen > (byRole[op.role] || 0)) byRole[op.role] = pen;
          if (pen > (byLink[rp.id] || 0)) byLink[rp.id] = pen;
          if (pen > (byObstacle[op.id] || 0)) {
            byObstacle[op.id] = pen;
            obstacleRole[op.id] = op.role;
          }
          if (pen > maxPenM) {
            maxPenM = pen;
            worstLink = rp.id;
            worstLinkRole = rp.role;
            worstObstacleId = op.id;
            worstObstacleRole = op.role;
          }
        }
      }
    }
    return { maxPenM, worstLink, worstLinkRole, worstObstacleId, worstObstacleRole, byRole, byLink, byObstacle, obstacleRole };
  }

  window.__RIGID_AUDIT__ = {
    measureNow() {
      const sim = window.__SIM__;
      const allSolids = typeof sim.getSolidColliders === 'function' ? sim.getSolidColliders() : [];
      const robotPrims = allSolids.filter((p) => ROBOT_ROLES.has(p.role));
      const rigidPrims = collectRigidObstacles(sim, allSolids);
      const res = pairSweep(robotPrims, rigidPrims, (rp, op) => isExcludedMountPair(rp.id, op.id, op.role));
      res.robotPrimCount = robotPrims.length;
      res.rigidPrimCount = rigidPrims.length;
      return res;
    },
    measurePlatformNow() {
      const sim = window.__SIM__;
      const rigid = typeof sim.getRigidObstacles === 'function' ? sim.getRigidObstacles() : [];
      const plat = [];
      const env = [];
      for (const p of rigid) {
        if (!p || typeof p.id !== 'string') continue;
        if (p.id.startsWith('platform_')) plat.push(p);
        else if (!FLAT_GROUND_IDS.has(p.id)) env.push(p);
      }
      const res = pairSweep(plat, env, null);
      res.platformPrimCount = plat.length;
      res.envPrimCount = env.length;
      return res;
    },
  };
  return true;
})()`;

/**
 * In-page helpers for case setup (window.__ADV__): robot/world frame conversion (same convention as
 * SimEngine.robotBaseToWorld), live rigid-collider lookup, synchronous IK reachability probing and
 * closed-loop base driving through the real move_base tool.
 */
export const IN_PAGE_ADV_HELPERS = `(() => {
  if (window.__ADV__) return true;
  const sim = () => window.__SIM__;
  const wrapPi = (a) => {
    while (a > Math.PI) a -= 2 * Math.PI;
    while (a < -Math.PI) a += 2 * Math.PI;
    return a;
  };
  const PICK_KEYS = ['ok', 'reachable', 'errorM', 'isSettled', 'blockedByCollision', 'inRigidContact', 'contactRole',
    'contactLink', 'trackingErrorM', 'endEffectorPos', 'targetRobotFrame', 'error', 'started', 'chosen', 'tried', 'info'];
  const A = {
    wrapPi,
    base() {
      const b = sim().getState().base;
      return { x: b.position[0], y: b.position[1], z: b.position[2], yaw: b.yaw, bodyHeight: b.bodyHeight, isMoving: b.isMoving };
    },
    isFocus() { return sim().getState().sceneMode === 'focus'; },
    robotToWorld(p) {
      if (A.isFocus()) return [p[0], p[1], p[2]];
      const b = A.base();
      const c = Math.cos(b.yaw), s = Math.sin(b.yaw);
      return [b.x + p[0] * c + p[2] * s, p[1], b.z - p[0] * s + p[2] * c];
    },
    worldToRobot(p) {
      if (A.isFocus()) return [p[0], p[1], p[2]];
      const b = A.base();
      const c = Math.cos(b.yaw), s = Math.sin(b.yaw);
      const dx = p[0] - b.x, dz = p[2] - b.z;
      return [dx * c - dz * s, p[1], dx * s + dz * c];
    },
    rigid(id) { return sim().getRigidObstacles().find((o) => o.id === id) || null; },
    rigidByPrefix(prefix) { return sim().getRigidObstacles().filter((o) => typeof o.id === 'string' && o.id.startsWith(prefix)); },
    graspRobot() {
      const ee = sim().getState().arm.endEffectorPos;
      return ee ? A.worldToRobot(ee) : null;
    },
    /**
     * IK-probes candidate targets synchronously (no sim frame runs between the solves) and keeps the first one
     * the solver reaches within maxErrM as the live arm target, so a slam case provably aims INTO the obstacle
     * instead of at an unreachable point (iter_19: ground 0.308 m, pot 0.060 m IK error = no contact at all).
     */
    chooseReachable(cands, opts) {
      const o = opts || {};
      const maxErrM = o.maxErrM ?? 0.008;
      const speed = o.speed ?? 1.6;
      // Optional: among reachable candidates keep the one whose IK solution moves the joints least (lever-weighted),
      // so the solver does not flip elbow/wrist branches and swing the hand through unrelated obstacles on the way
      const LEVER = [0.55, 0.53, 0.41, 0.28, 0.12];
      const JN = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll'];
      const startJoints = sim().getState().arm.joints;
      const sweepOf = () => {
        const j = sim().getState().arm.joints;
        let m = 0;
        for (let i = 0; i < JN.length; i++) if (j[JN[i]] && startJoints[JN[i]]) m += Math.abs(j[JN[i]].target - startJoints[JN[i]].actual) * LEVER[i];
        return m;
      };
      let best = null;
      let tried = 0;
      let okHit = false;
      for (const c of cands) {
        tried++;
        const r = sim().moveArmIK({ frame: c.frame || 'world', x: c.x, y: c.y, z: c.z, pitch: c.pitch, speed });
        const rec = { frame: c.frame || 'world', x: c.x, y: c.y, z: c.z, pitch: c.pitch, reachable: Boolean(r && r.reachable), errorM: r ? r.errorM : 1, tag: c.tag || null };
        rec.jointSweepM = sweepOf();
        const ok = rec.reachable && rec.errorM <= maxErrM;
        if (ok && !o.preferSmallJointMove) { best = rec; okHit = true; break; }
        if (ok && (!okHit || rec.jointSweepM < best.jointSweepM)) { best = rec; okHit = true; continue; }
        if (!okHit && (!best || rec.errorM < best.errorM)) best = rec;
      }
      if (!best) return { ok: false, reachable: false, errorM: 1, tried, error: 'no candidates' };
      if (o.preferSmallJointMove && !o.probeOnly) {
        // The last solve may not be the chosen one: re-issue the winner as the live target
        sim().moveArmIK({ frame: best.frame, x: best.x, y: best.y, z: best.z, pitch: best.pitch, speed });
      }
      if (o.probeOnly) {
        // Probe only: hold the arm exactly where it is (joint targets = actual angles); a later tool call moves it
        const joints = sim().getState().arm.joints;
        const hold = {};
        for (const k of Object.keys(joints)) hold[k] = joints[k].actual;
        sim().setArmJoints(hold);
      } else if (!okHit) {
        // Leave the least-bad candidate as the live target (the case then FAILS on requireReachable)
        sim().moveArmIK({ frame: best.frame, x: best.x, y: best.y, z: best.z, pitch: best.pitch, speed });
      }
      return { ok: okHit, reachable: best.reachable, errorM: best.errorM, chosen: best, tried };
    },
    async moveBase(payload) {
      return sim().executeCommand({ type: 'move_base', payload: Object.assign({ vx: 0, vy: 0, yawRate: 0, durationMs: 400 }, payload, { waitSettle: true }) });
    },
    /** Closed-loop in-place turn through move_base (platform accel limits make one open-loop pulse undershoot) */
    async turnTo(yawTarget, rate) {
      const w = rate || 0.9;
      let blocked = false;
      for (let i = 0; i < 4; i++) {
        const d = wrapPi(yawTarget - A.base().yaw);
        if (Math.abs(d) < 0.015) break;
        const r = await A.moveBase({ yawRate: Math.sign(d) * w, durationMs: Math.max(80, Math.round((Math.abs(d) / w) * 1000)) });
        if (r && r.blockedByCollision) { blocked = true; break; }
      }
      return { yaw: A.base().yaw, yawErr: wrapPi(yawTarget - A.base().yaw), blocked };
    },
    /** Closed-loop straight drive along the current heading (robot-local -Z; negative = reverse) */
    async driveForward(distM, speed) {
      const v = speed || 0.4;
      const b0 = A.base();
      const fx = -Math.sin(b0.yaw), fz = -Math.cos(b0.yaw);
      let blocked = false;
      for (let i = 0; i < 4; i++) {
        const b = A.base();
        const rem = distM - ((b.x - b0.x) * fx + (b.z - b0.z) * fz);
        if (Math.abs(rem) < 0.015) break;
        const r = await A.moveBase({ vx: Math.sign(rem) * v, durationMs: Math.max(80, Math.round((Math.abs(rem) / v) * 1000)) });
        if (r && r.blockedByCollision) { blocked = true; break; }
      }
      const b = A.base();
      return { travelled: (b.x - b0.x) * fx + (b.z - b0.z) * fz, base: [b.x, b.z, b.yaw], blocked };
    },
    pick(r) {
      if (!r || typeof r !== 'object') return r === undefined ? null : r;
      const out = { keys: Object.keys(r).slice(0, 48) };
      for (const k of PICK_KEYS) if (k in r) out[k] = r[k];
      if (r.base && typeof r.base === 'object') {
        out.base = { position: r.base.position, yaw: r.base.yaw, isMoving: r.base.isMoving };
      }
      return JSON.parse(JSON.stringify(out));
    },
  };
  window.__ADV__ = A;
  return true;
})()`;

/**
 * Per-sample page probe: kernel measurements + live sim/robot/base contact state (one CDP round trip).
 * getProprioception() refreshes the wrist ToF rangefinder (a wrist-camera render every >= 180 ms), so it is only
 * read on every PROP_SAMPLE_EVERY-th sample to keep the GPU/CPU load of the audit itself low.
 */
const PROP_SAMPLE_EVERY = 6;

/**
 * Per-physics-step penetration accumulator (QS-2 / V5): installs a SimEngine post-step hook that runs the analytic
 * kernel on EVERY physics step (incl. catch-up steps) and keeps the max since the last sample, per obstacle id. The
 * sample read resets it. Absent hook API (node stubs): the sampled values are used alone.
 */
export const IN_PAGE_STEP_ACC = `(() => {
  const sim = window.__SIM__;
  const K = window.__RIGID_AUDIT__;
  const fresh = () => ({ steps: 0, max: 0, worst: null, pmax: 0, pworst: null, byObs: {}, roles: {}, pbyObs: {}, proles: {}, pbyLink: {}, plantBerry: 0, plantCalyx: 0, plantCane: 0, plantLeaf: 0, plantT: null, over1: 0, over095: 0, pover1: 0, pover095: 0, pawSlip: 0, pawSlipLeg: null, pawSlipT: null, pawSteps: 0, err: null });
  // Quadruped stance-paw skating (cases with trackPaws): paw = Leg_*_KneePitch * (0, -0.225, 0); a paw within 3 mm of
  // its stance height on two consecutive steps is planted, and its horizontal motion between them is skating
  const knees = [];
  if (window.__TRACK_PAWS__ && sim.scene) sim.scene.traverse((o) => { if (/^Leg_.*_KneePitch$/.test(o.name || '') && o.visible !== false) knees.push(o); });
  const pawV = knees.length ? new knees[0].position.constructor() : null;
  let prevPaws = null;
  window.__STEP_ACC__ = fresh();
  window.__STEP_ACC_FRESH__ = fresh;
  if (typeof sim.setPostStepHook !== 'function') return false;
  sim.setPostStepHook((t) => {
    const acc = window.__STEP_ACC__;
    try {
      acc.steps++;
      const m = K.measureNow();
      if (m.maxPenM > acc.max) { acc.max = m.maxPenM; acc.worst = { link: m.worstLink, obstacleId: m.worstObstacleId, obstacleRole: m.worstObstacleRole, t }; }
      if (m.maxPenM > 0.001) acc.over1++;
      if (m.maxPenM > 0.00095) acc.over095++;
      for (const id in m.byObstacle) { const v = m.byObstacle[id]; if (v > (acc.byObs[id] || 0)) { acc.byObs[id] = v; acc.roles[id] = m.obstacleRole ? m.obstacleRole[id] : null; } }
      if (sim.sceneMode === 'orchard') {
        const pm = K.measurePlatformNow();
        if (pm.maxPenM > acc.pmax) { acc.pmax = pm.maxPenM; acc.pworst = { part: pm.worstLink, obstacleId: pm.worstObstacleId, obstacleRole: pm.worstObstacleRole, t }; }
        if (pm.maxPenM > 0.001) acc.pover1++;
        if (pm.maxPenM > 0.00095) acc.pover095++;
        for (const id in pm.byObstacle) { const v = pm.byObstacle[id]; if (v > (acc.pbyObs[id] || 0)) { acc.pbyObs[id] = v; acc.proles[id] = pm.obstacleRole ? pm.obstacleRole[id] : null; } }
        for (const id in pm.byLink) { const v = pm.byLink[id]; if (v > (acc.pbyLink[id] || 0)) acc.pbyLink[id] = v; }
      }
      // Robot vs plants (V9 / E2E-2): non-grasped berries, calyxes, canes / spurs, leaves (engine's own measure)
      const pp = typeof sim.getPlantPenetrationStats === 'function' ? sim.getPlantPenetrationStats() : null;
      if (pp) {
        const worstPlant = Math.max(pp.maxNonGraspedBerryPenetrationM || 0, pp.maxCalyxPenetrationM || 0, pp.maxCanePenetrationM || 0);
        if (worstPlant > Math.max(acc.plantBerry, acc.plantCalyx, acc.plantCane)) acc.plantT = t;
        acc.plantBerry = Math.max(acc.plantBerry, pp.maxNonGraspedBerryPenetrationM || 0);
        acc.plantCalyx = Math.max(acc.plantCalyx, pp.maxCalyxPenetrationM || 0);
        acc.plantCane = Math.max(acc.plantCane, pp.maxCanePenetrationM || 0);
        acc.plantLeaf = Math.max(acc.plantLeaf, pp.maxLeafPenetrationM || 0);
      }
      if (knees.length && sim.platform && sim.platform.getState().mode === 'quadruped') {
        const paws = [];
        for (const k of knees) {
          let vis = true;
          for (let o = k; o; o = o.parent) if (o.visible === false) { vis = false; break; }
          if (!vis) continue;
          k.updateWorldMatrix(true, false);
          pawV.set(0, -0.225, 0);
          k.localToWorld(pawV);
          paws.push([pawV.x, pawV.y, pawV.z, k.name]);
        }
        if (prevPaws && prevPaws.length === paws.length) {
          acc.pawSteps++;
          for (let i = 0; i < paws.length; i++) {
            const a = prevPaws[i], b = paws[i];
            if (a[1] < 0.0255 && b[1] < 0.0255) {
              const d = Math.hypot(b[0] - a[0], b[2] - a[2]);
              if (d > acc.pawSlip) { acc.pawSlip = d; acc.pawSlipLeg = b[3]; acc.pawSlipT = t; }
            }
          }
        }
        prevPaws = paws;
      }
    } catch (e) { acc.err = String(e && e.message || e); }
  });
  return true;
})()`;

/**
 * Per-sample page probe (one CDP round trip). On the capture clock it first advances exactly `captureSteps` physics
 * steps and renders the frame the following screenshot captures (`followExpr`: optional per-frame camera update).
 */
export const sampleExpr = (withProp, captureSteps = 0, followExpr = '') => `(() => {
  const sim = window.__SIM__;
  const clock = ${captureSteps} > 0 && typeof sim.captureStep === 'function' && typeof sim.isCaptureClock === 'function' && sim.isCaptureClock();
  if (clock) sim.captureStep(${captureSteps}, ${followExpr ? `() => { try { ${followExpr} } catch (e) {} }` : 'undefined'});
  const stepAcc = window.__STEP_ACC__ || null;
  if (stepAcc && window.__STEP_ACC_FRESH__) window.__STEP_ACC__ = window.__STEP_ACC_FRESH__();
  const st = sim.getState();
  const audit = window.__RIGID_AUDIT__.measureNow();
  const platformAudit = st.sceneMode === 'orchard' ? window.__RIGID_AUDIT__.measurePlatformNow() : null;
  const prop = ${withProp ? "typeof sim.getProprioception === 'function' ? sim.getProprioception() : null" : 'null'};
  const rc = typeof sim.getRigidCollisionState === 'function' ? sim.getRigidCollisionState() : null;
  const bc = typeof sim.getBaseCollisionState === 'function' ? sim.getBaseCollisionState() : null;
  const loads = Object.values(st.arm?.joints || {}).map((j) => j.load || 0);
  const armProp = prop && prop.arm ? prop.arm : null;
  const baseProp = prop && prop.base ? prop.base : null;
  return {
    simTimeSec: st.simTimeSec,
    audit,
    platformAudit,
    stalled: Boolean(rc?.stalled || armProp?.collisionStalled || st.arm?.collisionStalled),
    contact: rc && 'contact' in rc ? Boolean(rc.contact) : null,
    sliding: rc && 'sliding' in rc ? Boolean(rc.sliding) : null,
    noProgressSec: rc && typeof rc.noProgressSec === 'number' ? rc.noProgressSec : null,
    inRigidContact: armProp && 'inRigidContact' in armProp ? Boolean(armProp.inRigidContact) : null,
    contactRole: rc?.contactRole ?? armProp?.contactRole ?? st.arm?.contactRole ?? null,
    contactLink: rc?.contactLink ?? null,
    simMaxPenM: rc?.maxPenetrationM ?? 0,
    baseApi: Boolean(bc),
    base: bc ? { blocked: Boolean(bc.blocked), contactRole: bc.contactRole ?? null, contactLink: bc.contactLink ?? null, maxPenM: bc.maxPenetrationM ?? 0 } : null,
    propBaseBlocked: baseProp && 'blockedByCollision' in baseProp ? Boolean(baseProp.blockedByCollision) : null,
    basePos: st.base ? st.base.position : null,
    baseYaw: st.base ? st.base.yaw : null,
    maxLoad: loads.length ? Math.max(...loads) : 0,
    binnedCount: st.harvest?.binnedCount ?? 0,
    clock,
    stepAcc,
  };
})()`;

// ============================================================================================
// Baseline (Read-Only Replay) audit
// ============================================================================================

/**
 * In-page audit of ONE trace in Read-Only Replay (exported so node dry runs can execute it against a stub sim):
 * every unique motion keyframe, plus interpN-1 interpolated poses inside every moving keyframe interval.
 */
export function buildBaselineTraceExpr(traceUrl, interpN) {
  // traceUrl null: the trace was pushed into the page by pushTraceToPage (--traces-dir / --trace-file)
  const load = traceUrl
    ? `const res = await fetch(${JSON.stringify(traceUrl)}, { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const trace = await res.json();`
    : `const trace = JSON.parse(window.__AUDIT_TRACE_CHUNKS__.join(''));
    window.__AUDIT_TRACE_CHUNKS__ = null;`;
  return `(async () => {
    ${load}
    const sim = window.__SIM__;
    sim.enterReplayMode(trace);
    sim.setReplayPlaying(false);
    const INTERP = ${interpN};
    const PEN_LIMIT_M = ${PEN_LIMIT_M};

    const kfs = trace.keyframes || [];
    const kTime = (k) => k.wallTimeMs ?? k.tMs ?? 0;
    const basePosOf = (k) => (k.base && (k.base.pos || k.base.position)) || [0, 0, 0];

    // Deduplicate stationary LLM-thinking keyframes so we audit 100% of unique robot motion poses fast!
    const activeIdx = [];
    let prev = null;
    for (let i = 0; i < kfs.length; i++) {
      const k = kfs[i];
      if (!prev || i === 0 || i === kfs.length - 1) {
        activeIdx.push(i);
        prev = k;
        continue;
      }
      let moved = false;
      for (let j = 0; j < 5; j++) {
        if (Math.abs((k.armJoints[j] || 0) - (prev.armJoints[j] || 0)) > 0.006) { moved = true; break; }
      }
      if (!moved && k.handFingers && prev.handFingers) {
        for (let f = 0; f < k.handFingers.length; f++) {
          if (
            Math.abs((k.handFingers[f].flex || 0) - (prev.handFingers[f].flex || 0)) > 0.02 ||
            Math.abs((k.handFingers[f].abduct || 0) - (prev.handFingers[f].abduct || 0)) > 0.02
          ) { moved = true; break; }
        }
      }
      if (!moved && k.base && prev.base) {
        const bp = basePosOf(k), pp = basePosOf(prev);
        if (Math.hypot(bp[0]-pp[0], bp[1]-pp[1], bp[2]-pp[2]) > 0.004) moved = true;
      }
      if (moved) {
        activeIdx.push(i);
        prev = k;
      }
    }

    // Any pose change between two consecutive keyframes (the replayer interpolates across it)
    const intervalMoves = (a, b) => {
      for (let j = 0; j < 5; j++) if (Math.abs((a.armJoints[j] || 0) - (b.armJoints[j] || 0)) > 1e-4) return true;
      const fa = a.handFingers || [], fb = b.handFingers || [];
      for (let f = 0; f < Math.min(fa.length, fb.length); f++) {
        if (Math.abs((fa[f].flex || 0) - (fb[f].flex || 0)) > 1e-3 || Math.abs((fa[f].abduct || 0) - (fb[f].abduct || 0)) > 1e-3) return true;
      }
      if (a.base && b.base) {
        const pa = basePosOf(a), pb = basePosOf(b);
        if (Math.hypot(pa[0]-pb[0], pa[1]-pb[1], pa[2]-pb[2]) > 1e-4) return true;
        if (Math.abs((a.base.yaw || 0) - (b.base.yaw || 0)) > 1e-4) return true;
        if (Math.abs((a.base.bodyHeight || 0) - (b.base.bodyHeight || 0)) > 1e-4) return true;
      }
      return false;
    };

    const newAcc = () => ({
      samples: 0, maxPenM: 0, worstTimeMs: 0, worstLink: null, worstObstacleRole: null, worstObstacleId: null,
      worstEventSeq: null, framesOver1mm: 0, framesOver5mm: 0, framesOver10mm: 0, maxByRole: {}, maxByLink: {},
      maxByObstacle: {}, topEvents: [], platMaxPenM: 0, platWorst: null, platByObstacle: {},
    });
    const mmStr = (t) => String(Math.floor(t / 60000)).padStart(2, '0') + ':' + String(Math.floor((t % 60000) / 1000)).padStart(2, '0');
    let sampleRobotPrims = 0;
    let sampleRigidPrims = 0;
    const accumulate = (acc, t) => {
      const m = window.__RIGID_AUDIT__.measureNow();
      const pm = window.__RIGID_AUDIT__.measurePlatformNow();
      acc.samples++;
      if (m.robotPrimCount > sampleRobotPrims) sampleRobotPrims = m.robotPrimCount;
      if (m.rigidPrimCount > sampleRigidPrims) sampleRigidPrims = m.rigidPrimCount;
      if (m.maxPenM > 0.001) acc.framesOver1mm++;
      if (m.maxPenM > 0.005) acc.framesOver5mm++;
      if (m.maxPenM > 0.010) acc.framesOver10mm++;
      for (const [role, v] of Object.entries(m.byRole)) if (v > (acc.maxByRole[role] || 0)) acc.maxByRole[role] = v;
      for (const [link, v] of Object.entries(m.byLink)) if (v > (acc.maxByLink[link] || 0)) acc.maxByLink[link] = v;
      for (const [id, v] of Object.entries(m.byObstacle)) if (v > (acc.maxByObstacle[id] || 0)) acc.maxByObstacle[id] = v;
      if (m.maxPenM > acc.maxPenM) {
        acc.maxPenM = m.maxPenM;
        acc.worstTimeMs = t;
        acc.worstLink = m.worstLink;
        acc.worstObstacleRole = m.worstObstacleRole;
        acc.worstObstacleId = m.worstObstacleId;
        const st = sim.getState();
        acc.worstEventSeq = st.replay?.activeEventSeq ?? null;
      }
      if (m.maxPenM > 0.005 && (acc.topEvents.length === 0 || Math.abs(t - acc.topEvents[acc.topEvents.length - 1].tMs) > 1500)) {
        acc.topEvents.push({
          tMs: Math.round(t),
          timeStr: mmStr(t),
          penMm: Number((m.maxPenM * 1000).toFixed(1)),
          link: m.worstLink,
          obstacleRole: m.worstObstacleRole,
          obstacleId: m.worstObstacleId,
        });
      }
      for (const [id, v] of Object.entries(pm.byObstacle)) if (v > (acc.platByObstacle[id] || 0)) acc.platByObstacle[id] = v;
      if (pm.maxPenM > acc.platMaxPenM) {
        acc.platMaxPenM = pm.maxPenM;
        acc.platWorst = { tMs: Math.round(t), timeStr: mmStr(t), part: pm.worstLink, obstacleId: pm.worstObstacleId, obstacleRole: pm.worstObstacleRole };
      }
    };
    const toMm = (obj) => Object.fromEntries(Object.entries(obj).map(([k, v]) => [k, Number((v * 1000).toFixed(2))]));
    const summarize = (acc) => ({
      samples: acc.samples,
      maxPenMm: Number((acc.maxPenM * 1000).toFixed(2)),
      worstTimeMs: Math.round(acc.worstTimeMs),
      worstTimeStr: mmStr(acc.worstTimeMs),
      worstEventSeq: acc.worstEventSeq,
      worstLink: acc.worstLink,
      worstObstacleRole: acc.worstObstacleRole,
      worstObstacleId: acc.worstObstacleId,
      framesOver1mm: acc.framesOver1mm,
      framesOver5mm: acc.framesOver5mm,
      framesOver10mm: acc.framesOver10mm,
      maxByRoleMm: toMm(acc.maxByRole),
      maxByLinkMm: toMm(acc.maxByLink),
      contactedObstaclesMm: toMm(acc.maxByObstacle),
      sampleSpikes: acc.topEvents.slice(0, 12),
      platformMaxPenMm: Number((acc.platMaxPenM * 1000).toFixed(2)),
      platformWorst: acc.platWorst,
      platformContactedObstaclesMm: toMm(acc.platByObstacle),
    });

    // 1. Keyframe poses (exactly what the trace stores)
    const kfAcc = newAcc();
    for (const idx of activeIdx) {
      const kt = kTime(kfs[idx]);
      sim.seekReplay(kt);
      accumulate(kfAcc, kt);
    }

    // 2. Interpolated replay poses inside every moving keyframe interval (what the viewer actually shows)
    const inAcc = newAcc();
    let intervals = 0;
    if (INTERP > 1) {
      for (let i = 1; i < kfs.length; i++) {
        const a = kfs[i - 1], b = kfs[i];
        const ta = kTime(a), tb = kTime(b);
        if (!(tb > ta) || !intervalMoves(a, b)) continue;
        intervals++;
        for (let s = 1; s < INTERP; s++) {
          const t = ta + ((tb - ta) * s) / INTERP;
          sim.seekReplay(t);
          accumulate(inAcc, t);
        }
      }
    }

    const keyframe = summarize(kfAcc);
    const interpolated = summarize(inAcc);
    const worst = kfAcc.maxPenM >= inAcc.maxPenM ? 'keyframe' : 'interpolated';
    const maxPenM = Math.max(kfAcc.maxPenM, inAcc.maxPenM);
    const platMaxPenM = Math.max(kfAcc.platMaxPenM, inAcc.platMaxPenM);
    return {
      id: trace.meta.id,
      platformMode: trace.meta.platformMode,
      totalKeyframes: kfs.length,
      auditedMotionKeyframes: activeIdx.length,
      interpolation: { perInterval: INTERP, movingIntervals: intervals, samples: inAcc.samples },
      robotPrimCount: sampleRobotPrims,
      rigidPrimCount: sampleRigidPrims,
      maxPenMm: Number((maxPenM * 1000).toFixed(2)),
      maxPenSource: worst,
      platformMaxPenMm: Number((platMaxPenM * 1000).toFixed(2)),
      pass: maxPenM <= PEN_LIMIT_M && platMaxPenM <= PEN_LIMIT_M,
      keyframe,
      interpolated,
    };
  })()`;
}

/**
 * Traces from a scratch dir / file on disk (--traces-dir / --trace-file), read in node: the page's Vite only serves
 * public/traces, and test recordings must stay out of it.
 */
function listDiskTraces(opts) {
  if (opts.traceFile) {
    return [{ id: path.basename(path.dirname(opts.traceFile)), file: opts.traceFile }];
  }
  const dir = opts.tracesDir;
  const out = [];
  for (const name of fs.readdirSync(dir).sort()) {
    const file = path.join(dir, name, 'trace.json');
    if (fs.existsSync(file)) out.push({ id: name, file });
  }
  return out;
}

/** Ships a trace JSON into the page in chunks (CDP message size), as window.__AUDIT_TRACE_CHUNKS__ */
async function pushTraceToPage(browser, file) {
  const text = fs.readFileSync(file, 'utf8');
  await browser.evaluate(`(() => { window.__AUDIT_TRACE_CHUNKS__ = []; return true; })()`);
  const CHUNK = 4 * 1024 * 1024;
  for (let i = 0; i < text.length; i += CHUNK) {
    await browser.evaluate(`(() => { window.__AUDIT_TRACE_CHUNKS__.push(${JSON.stringify(text.slice(i, i + CHUNK))}); return true; })()`);
  }
}

async function runBaselineAudit(browser, opts) {
  const fromDisk = Boolean(opts.tracesDir || opts.traceFile);
  let entries;
  if (fromDisk) {
    entries = listDiskTraces(opts);
  } else {
    const indexData = await browser.evaluate(`(async () => {
      const res = await fetch('/traces/index.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status + ' loading /traces/index.json');
      return await res.json();
    })()`);
    entries = indexData.traces || [];
  }
  if (opts.trace) {
    entries = entries.filter((e) => e.id === opts.trace);
    if (entries.length === 0) {
      throw new Error(`Trace "${opts.trace}" not found in ${fromDisk ? opts.tracesDir || opts.traceFile : '/traces/index.json'}`);
    }
  }

  const interpN = opts.interp > 1 ? opts.interp : 0;
  console.log(
    `[audit] Baseline rigid-penetration audit across ${entries.length} trace(s): every unique motion keyframe` +
      (interpN ? ` + ${interpN - 1} interpolated poses per moving keyframe interval` : ' (keyframes only)')
  );
  const results = [];

  for (const entry of entries) {
    const wall0 = Date.now();
    if (entry.file) await pushTraceToPage(browser, entry.file);
    const traceAudit = await browser.evaluate(buildBaselineTraceExpr(entry.file ? null : entry.traceUrl, interpN));

    traceAudit.auditWallSec = round((Date.now() - wall0) / 1000, 1);
    results.push(traceAudit);
    const k = traceAudit.keyframe;
    const it = traceAudit.interpolated;
    console.log(
      `[audit] [${traceAudit.pass ? 'PASS' : 'FAIL'}] ${traceAudit.id} (${traceAudit.platformMode}) ` +
        `keyframes(${k.samples}): max=${k.maxPenMm} mm @ ${k.worstTimeStr} (ev#${k.worstEventSeq}) [${k.worstLink} -> ${k.worstObstacleRole}:${k.worstObstacleId}] ` +
        `>1mm:${k.framesOver1mm} >5mm:${k.framesOver5mm} >10mm:${k.framesOver10mm} | ` +
        `interpolated(${it.samples} in ${traceAudit.interpolation.movingIntervals} intervals): max=${it.maxPenMm} mm @ ${it.worstTimeStr} [${it.worstLink} -> ${it.worstObstacleRole}:${it.worstObstacleId}] ` +
        `>1mm:${it.framesOver1mm} | platform max=${traceAudit.platformMaxPenMm} mm | ${traceAudit.auditWallSec}s`
    );
  }

  await browser.evaluate(`window.__SIM__.exitReplayMode()`);
  const reportPath = path.join(opts.outdir, `iter_${opts.iter}_baseline_rigid_penetration_report.json`);
  fs.writeFileSync(
    reportPath,
    JSON.stringify(
      {
        generatedAt: new Date().toISOString(),
        mode: 'baseline',
        iter: opts.iter,
        penLimitMm: PEN_LIMIT_M * 1000,
        interpolationPerInterval: interpN,
        gpu: opts.gpu ?? null,
        summary: {
          traces: results.length,
          failed: results.filter((r) => !r.pass).map((r) => r.id),
          keyframeMaxPenMm: Math.max(0, ...results.map((r) => r.keyframe.maxPenMm)),
          interpolatedMaxPenMm: Math.max(0, ...results.map((r) => r.interpolated.maxPenMm)),
          platformMaxPenMm: Math.max(0, ...results.map((r) => r.platformMaxPenMm)),
        },
        results,
      },
      null,
      2
    )
  );
  console.log(`[audit] Saved baseline report -> ${reportPath}`);
  return results;
}

// ============================================================================================
// Adversarial live cases
// ============================================================================================

/** Normalize optional result fields into explicit FAIL reasons instead of crashes */
function resultField(res, key) {
  return res && typeof res === 'object' && key in res ? res[key] : undefined;
}

export async function runAdversarialTest(browser, tc, opts) {
  const {
    caseNo,
    name,
    sceneMode,
    platformMode,
    camera,
    setupFn,
    commands,
    expectedRoles,
    requiredRoles,
    requiredObstacleIds,
    expectNoStall,
    minBinned,
    requireBaseBlocked,
    forbidContactsExcept,
    skipLoadCheck,
    follow,
  } = tc;
  const recordVideo = opts.video;
  const outdir = opts.outdir;
  const iter = opts.iter;
  console.log(`\n[adv] === case ${caseNo}: ${name} (scene=${sceneMode}, platform=${platformMode || 'n/a'}) ===`);
  const tmpDir = recordVideo ? fs.mkdtempSync(path.join(os.tmpdir(), `qa_adv_${name}_`)) : null;
  const frames = [];
  let frameIdx = 0;
  const failures = [];

  try {
    const appliedMode = await browser.evaluate(`(async () => {
      const sim = window.__SIM__;
      if (sim.getState().sceneMode !== ${JSON.stringify(sceneMode)}) {
        sim.setSceneMode(${JSON.stringify(sceneMode)});
      }
      const wanted = ${JSON.stringify(sceneMode === 'orchard' ? platformMode || '' : '')};
      if (wanted) {
        sim.setPlatformMode(wanted);
      }
      sim.resetSim();
      sim.setPhysicsDebug(false);
      // The orchard platform switch is collision-guarded: from the previous case's end pose it can be rejected,
      // so retry from the freshly reset ready pose and report what is actually running
      const modeNow = () => sim.getState().base?.mode ?? null;
      if (wanted && modeNow() !== wanted) {
        sim.setPlatformMode(wanted);
        sim.resetSim();
      }
      return modeNow();
    })()`);
    if (sceneMode === 'orchard' && platformMode && appliedMode !== platformMode) {
      failures.push(`setup: requested platform ${platformMode} but ${appliedMode} is running`);
    }
    await waitSimAdvance(browser, 0.3);

    let setupResult = null;
    if (setupFn) {
      setupResult = await browser.evaluate(`Promise.resolve(${setupFn}).then((r) => window.__ADV__.pick(r))`);
      if (setupResult && setupResult.error) failures.push(`setup: ${setupResult.error}`);
      await waitSimAdvance(browser, 0.35);
    }
    // Case camera: a fixed pose, or `cameraExpr` (JS returning a pose, evaluated after setup, e.g. aimed at a live
    // collider). Commands may switch it (`camera` / `cameraExpr`) and set a per-frame `follow` expression.
    const applyCamera = async (cam, camExpr) => {
      if (camExpr) {
        await browser.evaluate(`(() => { const pose = (${camExpr}); if (pose) window.__SIM__.setViewportCamera(pose); return true; })()`);
      } else if (cam) {
        await browser.evaluate(`window.__SIM__.setViewportCamera(${JSON.stringify(cam)})`);
      }
    };
    if (camera || tc.cameraExpr) {
      await applyCamera(camera, tc.cameraExpr);
      await waitRaf(browser, 3);
    }
    let followExpr = follow || '';
    // Recorded window: per-step penetration accumulator + capture clock (every sample = exactly CAPTURE_STEPS physics
    // steps, one distinct 30 fps video frame; tool promises keep running in the page between samples)
    await browser.evaluate(`window.__TRACK_PAWS__ = ${tc.trackPaws ? 'true' : 'false'}`);
    const stepHook = await browser.evaluate(IN_PAGE_STEP_ACC);
    const clockOn = await browser.evaluate(
      `(() => { const s = window.__SIM__; if (typeof s.setCaptureClock !== 'function') return false; s.setCaptureClock(true); return s.isCaptureClock(); })()`
    );

    let peakPenM = 0;
    let worstPair = null;
    let peakPlatPenM = 0;
    let worstPlatPair = null;
    let sawStall = false;
    let sawContactFlag = false;
    let sawSliding = false;
    let sawBlockedResult = false;
    let sawBaseBlocked = false;
    let baseApiSeen = false;
    let contactFlagApiSeen = false;
    let peakLoad = 0;
    const sawContactRoles = new Set();
    const sawContactLinks = new Set();
    const baseContactRoles = new Set();
    /** id -> { role, maxPenMm, frames, firstSimSec } for arm/hand contacts (kernel, pen > CONTACT_EPS_M) */
    const contacted = new Map();
    /** same for platform parts vs environment */
    const platContacted = new Map();
    /** platform part id (platform_wheel_0, platform_leg_RR_shin, ...) -> max depth (m), for requirePlatformContactIds */
    const platPartsTouched = new Map();
    const contactFrames = [];
    let contactFrameCount = 0;
    let forbiddenContactFrames = 0;
    const forbiddenOffenders = new Map();
    const commandResults = [];
    let simT0 = null;
    // Per-physics-step peaks (engine post-step hook): the pass gate; the sampled peaks are kept for comparison
    const stepStats = { steps: 0, peakPenM: 0, worst: null, peakPlatPenM: 0, worstPlat: null, over1: 0, over095: 0, pover1: 0, pover095: 0, err: null, t0: null, t1: null, pawSlip: 0, pawSlipLeg: null, pawSlipSimSec: null, pawSteps: 0, plantBerry: 0, plantCalyx: 0, plantCane: 0, plantLeaf: 0, plantSimSec: null };

    const noteContacts = (map, byObstacle, roles, t) => {
      const ids = {};
      let any = false;
      for (const [id, pen] of Object.entries(byObstacle || {})) {
        if (pen <= CONTACT_EPS_M) continue;
        any = true;
        ids[id] = mm(pen);
        const rec = map.get(id) || { role: roles?.[id] ?? null, maxPenMm: 0, frames: 0, firstSimSec: t };
        rec.frames++;
        if (mm(pen) > rec.maxPenMm) rec.maxPenMm = mm(pen);
        map.set(id, rec);
      }
      return any ? ids : null;
    };

    let sampleIdx = 0;
    const sampleNow = async (captureJpg = false) => {
      // Capture clock: step + render in the evaluate, THEN the screenshot of exactly that frame
      const m = await browser.evaluate(sampleExpr(sampleIdx++ % PROP_SAMPLE_EVERY === 0, clockOn ? CAPTURE_STEPS : 0, followExpr));
      const shot = captureJpg ? await browser.cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 90 }) : null;
      if (simT0 === null) simT0 = m.simTimeSec;
      const sa = m.stepAcc;
      if (sa && sa.steps > 0) {
        if (stepStats.t0 === null) stepStats.t0 = m.simTimeSec;
        stepStats.t1 = m.simTimeSec;
        stepStats.steps += sa.steps;
        stepStats.over1 += sa.over1;
        stepStats.over095 += sa.over095;
        stepStats.pover1 += sa.pover1;
        stepStats.pover095 += sa.pover095;
        if (sa.err) stepStats.err = sa.err;
        stepStats.pawSteps += sa.pawSteps || 0;
        const prevPlant = Math.max(stepStats.plantBerry, stepStats.plantCalyx, stepStats.plantCane);
        stepStats.plantBerry = Math.max(stepStats.plantBerry, sa.plantBerry || 0);
        stepStats.plantCalyx = Math.max(stepStats.plantCalyx, sa.plantCalyx || 0);
        stepStats.plantCane = Math.max(stepStats.plantCane, sa.plantCane || 0);
        stepStats.plantLeaf = Math.max(stepStats.plantLeaf, sa.plantLeaf || 0);
        if (Math.max(stepStats.plantBerry, stepStats.plantCalyx, stepStats.plantCane) > prevPlant && sa.plantT !== null) {
          stepStats.plantSimSec = round(sa.plantT - simT0, 3);
        }
        if ((sa.pawSlip || 0) > stepStats.pawSlip) {
          stepStats.pawSlip = sa.pawSlip;
          stepStats.pawSlipLeg = sa.pawSlipLeg;
          stepStats.pawSlipSimSec = round((sa.pawSlipT ?? 0) - simT0, 3);
        }
        if (sa.max > stepStats.peakPenM) {
          stepStats.peakPenM = sa.max;
          stepStats.worst = sa.worst ? { ...sa.worst, penMm: mm(sa.max), simSec: round(sa.worst.t - simT0, 3), t: undefined } : null;
        }
        if (sa.pmax > stepStats.peakPlatPenM) {
          stepStats.peakPlatPenM = sa.pmax;
          stepStats.worstPlat = sa.pworst ? { ...sa.pworst, penMm: mm(sa.pmax), simSec: round(sa.pworst.t - simT0, 3), t: undefined } : null;
        }
        // Contacts seen on any step since the last sample count as touched obstacles too
        for (const [id, v] of Object.entries(sa.byObs || {})) {
          if (v > (m.audit.byObstacle[id] || 0)) m.audit.byObstacle[id] = v;
          if (m.audit.obstacleRole && !(id in m.audit.obstacleRole)) m.audit.obstacleRole[id] = sa.roles?.[id] ?? null;
        }
        if (m.platformAudit) {
          for (const [id, v] of Object.entries(sa.pbyObs || {})) {
            if (v > (m.platformAudit.byObstacle[id] || 0)) m.platformAudit.byObstacle[id] = v;
            if (m.platformAudit.obstacleRole && !(id in m.platformAudit.obstacleRole)) m.platformAudit.obstacleRole[id] = sa.proles?.[id] ?? null;
          }
        }
      }
      if (m.audit.maxPenM > peakPenM) {
        peakPenM = m.audit.maxPenM;
        worstPair = {
          link: m.audit.worstLink,
          obstacleRole: m.audit.worstObstacleRole,
          obstacleId: m.audit.worstObstacleId,
          penMm: mm(m.audit.maxPenM),
          simSec: round(m.simTimeSec - simT0, 3),
        };
      }
      const armIds = noteContacts(contacted, m.audit.byObstacle, m.audit.obstacleRole, m.simTimeSec);
      let platIds = null;
      if (m.platformAudit) {
        if (m.platformAudit.maxPenM > peakPlatPenM) {
          peakPlatPenM = m.platformAudit.maxPenM;
          worstPlatPair = {
            part: m.platformAudit.worstLink,
            obstacleRole: m.platformAudit.worstObstacleRole,
            obstacleId: m.platformAudit.worstObstacleId,
            penMm: mm(m.platformAudit.maxPenM),
            simSec: round(m.simTimeSec - simT0, 3),
          };
        }
        platIds = noteContacts(platContacted, m.platformAudit.byObstacle, m.platformAudit.obstacleRole, m.simTimeSec);
        const links = { ...(m.platformAudit.byLink || {}) };
        for (const [id, v] of Object.entries(sa?.pbyLink || {})) if (v > (links[id] || 0)) links[id] = v;
        for (const [id, v] of Object.entries(links)) if (v > CONTACT_EPS_M && v > (platPartsTouched.get(id) || 0)) platPartsTouched.set(id, v);
      }
      if (armIds || platIds) {
        contactFrameCount++;
        if (contactFrames.length < MAX_CONTACT_FRAME_RECORDS) {
          contactFrames.push({ simSec: round(m.simTimeSec - simT0, 3), arm: armIds, platform: platIds });
        }
        if (forbidContactsExcept) {
          let bad = false;
          for (const id of [...Object.keys(armIds || {}), ...Object.keys(platIds || {})]) {
            if (matchesIdPattern(id, forbidContactsExcept)) continue;
            bad = true;
            forbiddenOffenders.set(id, (forbiddenOffenders.get(id) || 0) + 1);
          }
          if (bad) forbiddenContactFrames++;
        }
      }
      if (m.stalled) sawStall = true;
      if (m.contact !== null || m.inRigidContact !== null) contactFlagApiSeen = true;
      if (m.contact || m.inRigidContact) sawContactFlag = true;
      if (m.sliding) sawSliding = true;
      if (m.contactRole) sawContactRoles.add(m.contactRole);
      if (m.contactLink) sawContactLinks.add(m.contactLink);
      if (m.baseApi) baseApiSeen = true;
      if (m.base?.blocked || m.propBaseBlocked) sawBaseBlocked = true;
      if (m.base?.contactRole) {
        baseContactRoles.add(m.base.contactRole);
        sawContactRoles.add(m.base.contactRole);
      }
      if (m.maxLoad > peakLoad) peakLoad = m.maxLoad;

      if (shot && tmpDir) {
        fs.writeFileSync(
          path.join(tmpDir, `frame_${String(frameIdx).padStart(4, '0')}.jpg`),
          Buffer.from(shot.data, 'base64')
        );
        frames.push({ frameIdx, simTimeSec: m.simTimeSec });
        frameIdx++;
      }
      return m;
    };

    for (let p = 0; p < 3; p++) {
      await sampleNow(recordVideo);
      if (!clockOn) await waitSimAdvance(browser, 0.06);
    }

    for (const cmd of commands) {
      if (cmd.camera || cmd.cameraExpr) await applyCamera(cmd.camera, cmd.cameraExpr);
      if (cmd.follow !== undefined) followExpr = cmd.follow || '';
      const cmdFailures = [];
      let cmdStall = false;
      let cmdContact = false;
      let cmdBaseBlocked = false;
      const cmdRoles = new Set();
      let cmdPeakPenM = 0;
      let cmdPeakPlatPenM = 0;
      let cmdPeakLoad = 0;
      let cmdRes = null;
      let completed = null;
      let basePos0 = null;
      let basePos1 = null;
      const track = (m) => {
        if (!basePos0 && m.basePos) basePos0 = m.basePos;
        if (m.basePos) basePos1 = m.basePos;
        if (m.stalled) cmdStall = true;
        if (m.contact || m.inRigidContact) cmdContact = true;
        if (m.base?.blocked || m.propBaseBlocked) cmdBaseBlocked = true;
        if (m.contactRole) cmdRoles.add(m.contactRole);
        if (m.audit.maxPenM > cmdPeakPenM) cmdPeakPenM = m.audit.maxPenM;
        if (m.platformAudit && m.platformAudit.maxPenM > cmdPeakPlatPenM) cmdPeakPlatPenM = m.platformAudit.maxPenM;
        if (m.maxLoad > cmdPeakLoad) cmdPeakLoad = m.maxLoad;
      };

      const pre = await browser.evaluate(`(() => { const st = window.__SIM__.getState(); return { t: st.simTimeSec, base: st.base ? st.base.position : null }; })()`);
      const tStart = pre.t;
      if (pre.base) basePos0 = pre.base;
      let tEnd = tStart;
      if (cmd.asyncTool) {
        // Kick off executeCommand asynchronously so we keep capturing frames at real-time while it settles!
        await browser.evaluate(`(() => {
          window.__ADV_CMD_DONE__ = false;
          window.__ADV_CMD_RES__ = null;
          Promise.resolve(${cmd.expr})
            .then((r) => { window.__ADV_CMD_RES__ = r; })
            .catch((e) => { window.__ADV_CMD_RES__ = { error: String(e) }; })
            .finally(() => { window.__ADV_CMD_DONE__ = true; });
        })()`);
        const duration = cmd.durationSimSec ?? 1.8;
        const maxWallMs = (cmd.maxWallMs ?? 20000) * (clockOn ? 4 : 1);
        const wall0 = Date.now();
        let done = false;
        while (Date.now() - wall0 < maxWallMs) {
          const m = await sampleNow(recordVideo);
          track(m);
          tEnd = m.simTimeSec;
          done = await browser.evaluate(`Boolean(window.__ADV_CMD_DONE__)`);
          if (done && m.simTimeSec - tStart >= Math.min(0.45, duration)) break;
          if (!clockOn) await sleep(55);
        }
        completed = done;
        if (done) {
          // One more sample AFTER the tool returned: a tool that ends on a contact stop (move_base blocked, arm
          // stall) returns within a poll of the stop, so the last in-loop sample may predate the contact pose
          if (!clockOn) await sleep(55);
          const mEnd = await sampleNow(recordVideo);
          track(mEnd);
          tEnd = mEnd.simTimeSec;
        }
        if (!done) cmdFailures.push(`${cmd.label}: tool call did not return within ${maxWallMs / 1000}s wall`);
        cmdRes = await browser.evaluate(`window.__ADV__.pick(window.__ADV_CMD_RES__)`);
      } else {
        cmdRes = await browser.evaluate(`Promise.resolve(${cmd.expr}).then((r) => window.__ADV__.pick(r))`);
        const t0 = await browser.evaluate(`window.__SIM__.getState().simTimeSec`);
        const wall0 = Date.now();
        if (cmd.waitForDone) {
          // Wait for the scenario/demo promise itself (window flag set in cmd.expr), not a fixed sim slice
          const maxSimSec = cmd.maxSimSec ?? 30;
          const maxWallMs = (cmd.maxWallMs ?? 60000) * (clockOn ? 4 : 1);
          const settleSimSec = cmd.settleSimSec ?? 0.4;
          let doneAt = null;
          let done = false;
          while (Date.now() - wall0 < maxWallMs) {
            const m = await sampleNow(recordVideo);
            track(m);
            tEnd = m.simTimeSec;
            if (!done) {
              done = Boolean(await browser.evaluate(cmd.doneExpr));
              if (done) doneAt = m.simTimeSec;
            }
            if (done && m.simTimeSec - doneAt >= settleSimSec) break;
            if (m.simTimeSec - t0 >= maxSimSec) break;
            if (!clockOn) await sleep(55);
          }
          completed = done;
          if (!done) {
            cmdFailures.push(
              `${cmd.label}: did not complete within ${maxSimSec}s sim / ${maxWallMs / 1000}s wall ` +
                `(ran ${round(tEnd - t0, 2)}s sim, ${round((Date.now() - wall0) / 1000, 1)}s wall)`
            );
          }
        } else {
          const duration = cmd.durationSimSec ?? 1.1;
          while (Date.now() - wall0 < (cmd.maxWallMs ?? 25000) * (clockOn ? 4 : 1)) {
            const m = await sampleNow(recordVideo);
            track(m);
            tEnd = m.simTimeSec;
            if (m.simTimeSec - t0 >= duration) break;
            if (!clockOn) await sleep(55);
          }
        }
      }

      if (resultField(cmdRes, 'blockedByCollision') === true) {
        // move_base / set_base_pose report the BASE contact stop; arm tools report a confirmed arm stall
        if (cmd.kind === 'base') {
          cmdBaseBlocked = true;
        } else {
          sawBlockedResult = true;
          cmdStall = true;
        }
      }
      if (resultField(cmdRes, 'inRigidContact') === true) cmdContact = true;
      const resBase = resultField(cmdRes, 'base');
      if (resBase && Array.isArray(resBase.position)) basePos1 = resBase.position;
      const resRole = resultField(cmdRes, 'contactRole');
      if (resRole) {
        sawContactRoles.add(resRole);
        cmdRoles.add(resRole);
      }
      if (cmdContact) sawContactFlag = true;

      const endState = await browser.evaluate(`(() => {
        const sim = window.__SIM__;
        const rc = typeof sim.getRigidCollisionState === 'function' ? sim.getRigidCollisionState() : null;
        const bc = typeof sim.getBaseCollisionState === 'function' ? sim.getBaseCollisionState() : null;
        return {
          endStalled: Boolean(rc?.stalled),
          endContact: rc && 'contact' in rc ? Boolean(rc.contact) : null,
          endRole: rc?.contactRole ?? null,
          endLink: rc?.contactLink ?? null,
          endBaseBlocked: bc ? Boolean(bc.blocked) : null,
          endBaseRole: bc?.contactRole ?? null,
          endBaseLink: bc?.contactLink ?? null,
        };
      })()`);
      if (endState.endBaseBlocked) cmdBaseBlocked = true;

      // Per-command assertions (explicit messages, never a crash on a missing contract field)
      if (cmd.requireReachable) {
        const ok = resultField(cmdRes, 'ok');
        const reachable = resultField(cmdRes, 'reachable');
        const err = resultField(cmdRes, 'errorM');
        if (ok === false || reachable === false || !(typeof err === 'number' && err <= 0.01)) {
          cmdFailures.push(
            `${cmd.label}: target not IK-reachable (reachable=${reachable}, errorM=${round(err, 4)}): the case would not test contact`
          );
        }
      }
      if (cmd.expectEndClear && endState.endStalled) {
        cmdFailures.push(`${cmd.label}: ended still stalled on ${endState.endRole}/${endState.endLink} (velcro-lock)`);
      }
      if (cmd.expectConfirmedStall && !cmdStall) {
        cmdFailures.push(`${cmd.label}: no confirmed stall although the target lies inside the obstacle`);
      }
      if (cmd.expectBaseBlocked) {
        const resBlocked = resultField(cmdRes, 'blockedByCollision');
        if (!baseApiSeen && resBlocked === undefined) {
          cmdFailures.push(
            `${cmd.label}: neither getBaseCollisionState() nor move_base result.blockedByCollision exist (contract item 2 missing)`
          );
        } else {
          if (!baseApiSeen) cmdFailures.push(`${cmd.label}: window.__SIM__.getBaseCollisionState() missing (contract item 2)`);
          else if (!cmdBaseBlocked) cmdFailures.push(`${cmd.label}: getBaseCollisionState().blocked never became true`);
          if (resBlocked === undefined) cmdFailures.push(`${cmd.label}: move_base result has no blockedByCollision field (contract item 2)`);
          else if (resBlocked !== true) cmdFailures.push(`${cmd.label}: move_base result.blockedByCollision=${resBlocked}, expected true`);
        }
      }
      if (typeof cmd.resultChecks === 'function') {
        for (const msg of cmd.resultChecks(cmdRes, { endState }) || []) cmdFailures.push(`${cmd.label}: ${msg}`);
      }
      failures.push(...cmdFailures);

      const baseTravelM =
        basePos0 && basePos1 ? round(Math.hypot(basePos1[0] - basePos0[0], basePos1[2] - basePos0[2]), 4) : null;
      commandResults.push({
        label: cmd.label,
        res: cmdRes,
        simElapsedSec: round(tEnd - tStart, 3),
        completed,
        cmdPeakPenMm: mm(cmdPeakPenM),
        cmdPeakPlatformPenMm: mm(cmdPeakPlatPenM),
        cmdStall,
        cmdContact,
        cmdBaseBlocked,
        baseTravelM,
        cmdRoles: Array.from(cmdRoles),
        cmdPeakLoad: round(cmdPeakLoad, 3),
        expectEndClear: Boolean(cmd.expectEndClear),
        ...endState,
        failures: cmdFailures,
      });
    }

    // Recorded window over: back to the real-time loop (no catch-up burst) and no per-step hook
    await browser.evaluate(`(() => { const s = window.__SIM__; s.setPostStepHook?.(null); s.setCaptureClock?.(false); return true; })()`);

    let mp4Path = null;
    let mp4Dur = null;
    let simDur = null;
    const capture = captureStats(frames);
    capture.captureClock = Boolean(clockOn);
    if (recordVideo && frames.length >= 4) {
      mp4Path = path.join(outdir, `iter_${iter}_adv_${String(caseNo).padStart(2, '0')}_${name}.mp4`);
      mp4Dur = round(encodeRealTimeMp4(tmpDir, frames, mp4Path, `case ${caseNo} ${name}`), 3);
      simDur = round(frames[frames.length - 1].simTimeSec - frames[0].simTimeSec, 3);
      // True-speed check: the clip is the sim span + one 1/30 s tail frame (round-to-grid frame count)
      if (mp4Dur !== null && Math.abs(mp4Dur - (simDur + MP4_TAIL_SEC)) > MP4_TAIL_SEC * 0.5 + 0.005) {
        failures.push(`video not true 1.00x: mp4 ${mp4Dur} s vs sim ${simDur} s (+${round(MP4_TAIL_SEC, 3)} s tail)`);
      }
      // Distinct sim states per second: a slideshow cannot show skating, jitter or a pass-through
      if (capture.distinctHz < MIN_DISTINCT_CAPTURE_HZ) {
        failures.push(`video is a slideshow: ${capture.distinctHz} distinct captures per sim second (< ${MIN_DISTINCT_CAPTURE_HZ}), longest hold ${capture.maxGapSec} s`);
      }
    }

    const finalState = await browser.evaluate(`(() => {
      const st = window.__SIM__.getState();
      return {
        harvest: st.harvest,
        binnedYs: st.berries.filter(b => b.state === 'binned').map(b => Number(b.worldPos[1].toFixed(4))),
        base: st.base ? { position: st.base.position, yaw: st.base.yaw } : null,
      };
    })()`);

    // ---- Case-level checks ----
    const rolesArr = Array.from(sawContactRoles);
    const linksArr = Array.from(sawContactLinks);
    const reqList = requiredRoles && requiredRoles.length > 0 ? requiredRoles : null;
    const expectsContact = Boolean(reqList) || Boolean(expectedRoles && expectedRoles.length > 0);
    const contactedIds = [...contacted.keys(), ...platContacted.keys()];

    // Gate on the per-physics-step peaks (every step the engine ran during the case), plus the sampled peaks
    const gatePenM = Math.max(peakPenM, stepStats.peakPenM);
    const gatePlatPenM = Math.max(peakPlatPenM, stepStats.peakPlatPenM);
    const penOk = gatePenM <= PEN_LIMIT_M;
    if (!penOk) {
      failures.push(
        `arm/hand penetration ${mm(gatePenM)} mm > ${PEN_LIMIT_M * 1000} mm (per-step ${JSON.stringify(stepStats.worst)}, sampled ${JSON.stringify(worstPair)})`
      );
    }
    const platformPenOk = gatePlatPenM <= PEN_LIMIT_M;
    if (!platformPenOk) {
      failures.push(
        `platform penetration ${mm(gatePlatPenM)} mm > ${PEN_LIMIT_M * 1000} mm (per-step ${JSON.stringify(stepStats.worstPlat)}, sampled ${JSON.stringify(worstPlatPair)})`
      );
    }
    const expectedSteps = stepStats.t0 !== null ? Math.round((stepStats.t1 - stepStats.t0) * 60) : null;
    if (stepHook && stepStats.err) failures.push(`per-step kernel error: ${stepStats.err}`);
    const roleOk = reqList
      ? reqList.every((r) => rolesArr.includes(r))
      : !expectedRoles || expectedRoles.length === 0
        ? true
        : expectedRoles.some((r) => rolesArr.includes(r));
    if (!roleOk) failures.push(`sim never reported contact role(s) ${JSON.stringify(reqList || expectedRoles)} (saw ${JSON.stringify(rolesArr)})`);
    // A slam must be noticed by the sim: confirmed stall, a blocked tool result, or the per-frame contact flag
    let stallOk = true;
    if (expectNoStall) {
      stallOk = !sawStall && !sawBlockedResult;
      if (!stallOk) failures.push('normal operation produced a confirmed stall / blockedByCollision');
    } else if (expectsContact) {
      stallOk = sawStall || sawBlockedResult || sawContactFlag || sawBaseBlocked;
      if (!stallOk) failures.push('sim never flagged the rigid contact (no stall, contact, blocked result or base block)');
    }
    const missingIds = (requiredObstacleIds || []).filter((p) => !contactedIds.some((id) => matchesIdPattern(id, p)));
    const obstacleOk = missingIds.length === 0;
    if (!obstacleOk) {
      failures.push(
        `required obstacle(s) never touched: ${missingIds.map(describePattern).join('; ')} (touched: ${contactedIds.join(', ') || 'none'})`
      );
    }
    // Contacts that must be made by a PLATFORM part (wheel / leg / chassis), not the arm
    const platIds = [...platPartsTouched.keys()];
    const missingPlat = (tc.requirePlatformContactIds || []).filter((pat) => !platIds.some((id) => matchesIdPattern(id, pat)));
    const platformContactOk = missingPlat.length === 0;
    if (!platformContactOk) {
      failures.push(`platform part never touched: ${missingPlat.map(describePattern).join('; ')} (platform touched: ${platIds.join(', ') || 'none'})`);
    }
    // Stance-paw skating (trackPaws cases): no planted paw may slide
    const pawSlipOk = !tc.trackPaws || stepStats.pawSteps === 0 || stepStats.pawSlip * 1000 <= (tc.pawSlipLimitMm ?? 1.5);
    if (tc.trackPaws && stepStats.pawSteps === 0) failures.push('paw tracking found no Leg_*_KneePitch nodes');
    if (!pawSlipOk) {
      failures.push(`stance paw skating ${mm(stepStats.pawSlip)} mm in one step (${stepStats.pawSlipLeg} at ${stepStats.pawSlipSimSec} s) > ${tc.pawSlipLimitMm ?? 1.5} mm`);
    }
    // Plants are soft: an attached berry / calyx / cane may carry a small elastic contact dent, never more than
    // PLANT_PEN_LIMIT_M of robot inside it; leaves (thin blades, measured > 2 mm only) <= PLANT_LEAF_PEN_LIMIT_M
    const plantWorst = Math.max(stepStats.plantBerry, stepStats.plantCalyx, stepStats.plantCane);
    const plantPenOk = plantWorst <= PLANT_PEN_LIMIT_M && stepStats.plantLeaf <= PLANT_LEAF_PEN_LIMIT_M;
    if (!plantPenOk) {
      failures.push(
        `robot inside a plant: berry ${mm(stepStats.plantBerry)} / calyx ${mm(stepStats.plantCalyx)} / cane ${mm(stepStats.plantCane)} / leaf ${mm(stepStats.plantLeaf)} mm (at ${stepStats.plantSimSec} s)`
      );
    }
    const endClearOk = commandResults.every((c) => !c.expectEndClear || !c.endStalled);
    const loadOk = !expectsContact || skipLoadCheck ? true : peakLoad >= 0.7;
    if (!loadOk) failures.push(`peak joint load ${round(peakLoad, 3)} < 0.70 although contact was expected`);
    const harvest = finalState.harvest || {};
    const binOk = minBinned
      ? (harvest.binnedCount ?? 0) >= minBinned &&
        (tc.allowDropped || ((harvest.bruisedCount ?? 0) === 0 && (harvest.droppedCount ?? 0) === 0))
      : true;
    if (!binOk) {
      failures.push(
        `harvest binned=${harvest.binnedCount ?? 0} (need >= ${minBinned}) bruised=${harvest.bruisedCount ?? 0} dropped=${harvest.droppedCount ?? 0}`
      );
    }
    let baseBlockedOk = true;
    if (requireBaseBlocked) {
      baseBlockedOk = baseApiSeen && sawBaseBlocked;
      if (!baseApiSeen) failures.push('window.__SIM__.getBaseCollisionState() missing (contract item 2)');
      else if (!sawBaseBlocked) failures.push('base was never blocked by a rigid contact');
    }
    const cleanContactOk = forbidContactsExcept ? forbiddenContactFrames === 0 : true;
    if (!cleanContactOk) {
      failures.push(
        `case 13: ${forbiddenContactFrames} frame(s) with contact on non-target rigid obstacles: ` +
          JSON.stringify(Object.fromEntries(forbiddenOffenders))
      );
    }
    const doneOk = commandResults.every((c) => c.completed !== false);
    const resultOk = commandResults.every((c) => c.failures.length === 0);

    const toObj = (map) => Object.fromEntries([...map.entries()].map(([id, r]) => [id, { ...r, firstSimSec: round(r.firstSimSec - (simT0 ?? 0), 3) }]));
    const summary = {
      caseNo,
      name,
      sceneMode,
      platformMode: platformMode || null,
      setupResult,
      peakPenMm: mm(gatePenM),
      worstPair,
      peakPlatformPenMm: mm(gatePlatPenM),
      worstPlatformPair: worstPlatPair,
      sampledPeakPenMm: mm(peakPenM),
      sampledPeakPlatformPenMm: mm(peakPlatPenM),
      perStep: {
        hook: Boolean(stepHook),
        stepsChecked: stepStats.steps,
        expectedSteps60Hz: expectedSteps,
        peakPenMm: mm(stepStats.peakPenM),
        worst: stepStats.worst,
        peakPlatformPenMm: mm(stepStats.peakPlatPenM),
        worstPlatform: stepStats.worstPlat,
        stepsOver095mm: stepStats.over095,
        stepsOver1mm: stepStats.over1,
        platformStepsOver095mm: stepStats.pover095,
        platformStepsOver1mm: stepStats.pover1,
      },
      capture,
      sawStall,
      sawContactFlag,
      sawSliding,
      sawBlockedResult,
      sawBaseBlocked,
      contactApis: { contactFlag: contactFlagApiSeen, baseCollisionState: baseApiSeen },
      contactRoles: rolesArr,
      baseContactRoles: Array.from(baseContactRoles),
      contactLinks: linksArr,
      expectedRoles: reqList || expectedRoles || [],
      requiredObstacleIds: requiredObstacleIds || [],
      contactedObstacles: toObj(contacted),
      platformContactedObstacles: toObj(platContacted),
      platformPartsTouchedMm: Object.fromEntries([...platPartsTouched.entries()].map(([k, v]) => [k, mm(v)])),
      contactFrameCount,
      contactFrames,
      case13: forbidContactsExcept
        ? { allowed: forbidContactsExcept, forbiddenContactFrames, offenders: Object.fromEntries(forbiddenOffenders) }
        : undefined,
      peakJointLoad: round(peakLoad, 3),
      checks: { penOk, platformPenOk, plantPenOk, stallOk, roleOk, obstacleOk, platformContactOk, pawSlipOk, endClearOk, loadOk, binOk, baseBlockedOk, cleanContactOk, doneOk, resultOk },
      plantPenetrationMm: { nonGraspedBerry: mm(stepStats.plantBerry), calyx: mm(stepStats.plantCalyx), cane: mm(stepStats.plantCane), leaf: mm(stepStats.plantLeaf), worstAtSimSec: stepStats.plantSimSec },
      pawSlip: tc.trackPaws ? { maxStancePawSlipMm: mm(stepStats.pawSlip), leg: stepStats.pawSlipLeg, simSec: stepStats.pawSlipSimSec, stepsTracked: stepStats.pawSteps } : undefined,
      failures,
      commandResults,
      finalState,
      mp4Path,
      simDurationSec: simDur,
      mp4DurationSec: mp4Dur,
    };
    summary.pass = Object.values(summary.checks).every(Boolean) && failures.length === 0;
    console.log(
      `[adv] [${summary.pass ? 'PASS' : 'FAIL'}] ${caseNo} ${name} | pen=${summary.peakPenMm} mm per-step (${stepStats.steps}/${expectedSteps} steps, ` +
        `sampled ${mm(peakPenM)} mm ${JSON.stringify(worstPair)}) capture ${capture.distinctHz} Hz ` +
        `plants(berry/calyx/cane/leaf) ${mm(stepStats.plantBerry)}/${mm(stepStats.plantCalyx)}/${mm(stepStats.plantCane)}/${mm(stepStats.plantLeaf)} mm ` +
        `platformPen=${summary.peakPlatformPenMm} mm | stall=${sawStall} contact=${sawContactFlag} baseBlocked=${sawBaseBlocked} ` +
        `roles=${JSON.stringify(rolesArr)} touched=${JSON.stringify(contactedIds)} load=${summary.peakJointLoad} ` +
        `binned=${harvest.binnedCount ?? 0}` +
        (mp4Path ? ` | mp4=${mp4Dur}s/${simDur}s` : '')
    );
    if (tc.trackPaws) console.log(`[adv]     paw skating: max ${mm(stepStats.pawSlip)} mm per step (${stepStats.pawSlipLeg} @ ${stepStats.pawSlipSimSec} s, ${stepStats.pawSteps} steps tracked)`);
    for (const f of failures) console.log(`[adv]     FAIL: ${f}`);
    return summary;
  } finally {
    await browser
      .evaluate(`(() => { const s = window.__SIM__; s.setPostStepHook?.(null); s.setCaptureClock?.(false); window.__TRACK_PAWS__ = false; return true; })()`)
      .catch(() => {});
    if (tmpDir) fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

/** Tool-result assertion for the F2/INT-1 slide-off regression (case 12) */
function checkSettledClearWithin(maxErrM) {
  return (res) => {
    const out = [];
    if (!res || typeof res !== 'object') return ['no tool result'];
    if (res.error) out.push(`tool error ${res.error}`);
    if (res.isSettled !== true) out.push(`isSettled=${res.isSettled}, expected true`);
    if (res.blockedByCollision === undefined) out.push('result has no blockedByCollision field');
    else if (res.blockedByCollision !== false) out.push(`blockedByCollision=${res.blockedByCollision}, expected false (arm slid off and reached the target)`);
    if (typeof res.trackingErrorM !== 'number') out.push('result has no trackingErrorM');
    else if (!(res.trackingErrorM < maxErrM)) out.push(`position error ${round(res.trackingErrorM * 1000, 1)} mm >= ${maxErrM * 1000} mm`);
    return out;
  };
}

/** Builds the adversarial case list (in-page expressions only; exported so node dry-runs can replay the geometry) */
export function buildAdversarialCases() {
  const cases = [];

  // 1. Orchard AgriPup-Q12: fast speed=2.0 slam into the HarvestBin front wall (trace_01 @02:25), clean back-off over
  //    the rim (must end unstalled), then plunge toward the bin floor + finger curl. The open/curled hand (~20 cm) cannot
  //    fit down the 155 mm-deep bin: every plunge pitch/z from the back-off pose pins it on the rim (node dry run), so the
  //    plunge asserts a CONFIRMED stall on the bin, not floor contact
  cases.push({
    caseNo: 1,
    name: 'orchard_quad_bin_wall_rim_floor',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.62, 0.72, 0.52], target: [0.02, 0.48, 0.10] },
    requiredRoles: ['bin'],
    requiredObstacleIds: ['platform_bin_*'],
    commands: [
      {
        label: 'fast_slam_bin_front_wall_tool',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.0, y: 0.48, z: 0.145, pitch: -0.55, speed: 2.0, waitSettle: true } })`,
        durationSimSec: 1.8,
      },
      {
        label: 'backoff_over_rim',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.0, y: 0.68, z: 0.145, pitch: -0.35, speed: 1.5 })`,
        durationSimSec: 1.1,
      },
      {
        label: 'plunge_bin_floor_and_curl_fingers',
        expectConfirmedStall: true,
        expr: `(() => {
          const r = window.__SIM__.moveArmIK({ frame: 'robot', x: 0.0, y: 0.39, z: 0.145, pitch: -0.85, speed: 1.8 });
          window.__SIM__.setHandPreset('curl', 1.0, 0.20);
          return r;
        })()`,
        durationSimSec: 1.3,
      },
    ],
  });

  // 2. Orchard AgriPup-Q12: simultaneous multi-joint fast slew (speed=2.0) into the 9 mm-radius camera mast (thinnest
  //    REACHABLE platform part) AND through the HarvestBin rim (anti-tunnelling #359/#360): the mast itself must be touched.
  //    The 7 mm mast brace is shielded: it sits behind the mast seen from the back route and beyond the shoulder_pan +-PI
  //    limit seen from the front. Node search: 3903/60000 random arm poses touch it, 493 cleanly, but 0/320 slews (joint
  //    and IK at speed 2.0) from the ready pose toward those poses ever reach it (mast/bin/chassis always stop the arm).
  //    Brace contact is still recorded (contactedObstacles) if it ever happens.
  //    The mast slew runs at y 0.70 (hand >= 0.1 m above the 0.517 m rim): the old y 0.52 / pitch -0.40 path dipped the
  //    fingers onto the right/front bin rim first at some frame rates (30 fps: rim only), so the mast was not reliably
  //    reached. Engine-harness check at 20/30/46/60/144 fps: the mast is the first and only obstacle touched.
  cases.push({
    caseNo: 2,
    name: 'orchard_fast_multijoint_slew_mast_brace_rim',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.66, 0.72, 0.54], target: [-0.04, 0.52, 0.06] },
    requiredRoles: ['base', 'bin'],
    requiredObstacleIds: ['platform_camera_mast', 'platform_bin_*'],
    commands: [
      {
        label: 'cock_arm_canopy_right',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.25, y: 0.70, z: -0.05, pitch: 0.0, speed: 1.6 })`,
        durationSimSec: 0.9,
      },
      {
        label: 'fast_multijoint_slew_into_camera_mast',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: -0.22, y: 0.70, z: 0.07, pitch: 0.0, speed: 2.0, waitSettle: true } })`,
        durationSimSec: 1.6,
      },
      {
        label: 'lift_clear_after_mast',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.22, y: 0.66, z: -0.12, pitch: -0.15, speed: 1.6 })`,
        durationSimSec: 1.0,
      },
      {
        label: 'fast_multijoint_slew_through_bin_rim',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: -0.04, y: 0.46, z: 0.15, pitch: -0.55, speed: 2.0, waitSettle: true } })`,
        durationSimSec: 1.6,
      },
    ],
  });

  // 3. Orchard AgriPup-Q12: slam the chassis deck and the camera mast, then crouch (bodyHeight 0.22) and plunge into the
  //    hero raised bed / ground at a target computed from the LIVE bed collider and IK-probed for reachability
  cases.push({
    caseNo: 3,
    name: 'orchard_quad_chassis_mast_ground',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.74, 0.62, 0.58], target: [0.06, 0.32, 0.00] },
    requiredRoles: ['base', 'ground'],
    requiredObstacleIds: [
      ['platform_chassis_deck', 'platform_nose_box', 'platform_battery_compute_box', 'platform_tail_power_box', 'platform_leg_*'],
      ['platform_camera_mast', 'platform_mast_brace', 'platform_mast_cam_pod'],
      ['orchard_raised_bed_hero', 'orchard_ground_plane'],
    ],
    commands: [
      {
        label: 'slam_chassis_deck',
        // Front-left (aisle side), above the deck: the hand coming down onto the deck in front of the arm base
        camera: { position: [-0.62, 0.74, -0.82], target: [0.03, 0.38, -0.12] },
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.06, y: 0.33, z: -0.16, pitch: -0.75, speed: 1.8 })`,
        durationSimSec: 1.2,
      },
      {
        label: 'slam_camera_mast',
        // From the robot's left (-x), where the mast stands: the hand meeting the mast is not hidden by the bin
        camera: { position: [-0.86, 0.84, -0.34], target: [-0.10, 0.62, 0.02] },
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: -0.11, y: 0.66, z: 0.03, pitch: 0.0, speed: 1.8 })`,
        durationSimSec: 1.2,
      },
      {
        // Lift clear of the mast/bin first: a direct joint-space move forward from the mast pose snags the bin rim
        // (or, lower, the aisle guide wire) in the node dry run
        label: 'lift_clear_of_mast',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.15, y: 0.74, z: -0.15, pitch: -0.3, speed: 1.6 })`,
        durationSimSec: 1.0,
      },
      {
        // Hand pointing down beside the bed edge, below the aisle guide wire (y 0.568): after the crouch the plunge
        // IK solution stays on the same elbow branch and goes straight down (no swing up through the wire)
        label: 'clear_forward_before_ground_plunge',
        // Low front view from the lane: the hand, the bed edge / ground and the (crouching) legs together
        camera: { position: [-0.26, 0.42, -1.05], target: [0.25, 0.14, -0.12] },
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.26, y: 0.46, z: -0.12, pitch: -1.3, speed: 1.6 })`,
        durationSimSec: 1.0,
      },
      {
        // Crouch first and let the posture settle: an IK target solved before the body lowers is wrong afterwards.
        // The posture follows a bounded-jerk profile (<= 0.10 m/s): 0.36 -> 0.24 m takes ~1.5 s
        label: 'crouch_body_height_0_22',
        expr: `(() => { window.__SIM__.setBasePose({ bodyHeight: 0.22 }); return { started: true }; })()`,
        durationSimSec: 1.8,
      },
      {
        label: 'plunge_into_raised_bed_or_ground',
        requireReachable: true,
        expectConfirmedStall: true,
        expr: `(() => {
          const A = window.__ADV__;
          const b = A.base();
          const cands = [];
          const bed = A.rigid('orchard_raised_bed_hero');
          if (bed && bed.center && bed.halfExtents) {
            const topY = bed.center[1] + bed.halfExtents[1];
            const minX = bed.center[0] - bed.halfExtents[0];
            for (const dx of [0.03, 0.06, 0.10, 0.14]) {
              for (const dz of [0.0, -0.08, 0.08]) {
                for (const pitch of [-1.1, -1.3, -0.9, -1.45]) {
                  cands.push({ frame: 'world', x: minX + dx, y: topY - 0.02, z: b.z - 0.10 + dz, pitch, tag: 'bed' });
                }
              }
            }
          }
          // Bare lane ground between the legs and the bed edge (top surface y = 0)
          for (const lx of [0.24, 0.28]) {
            for (const pitch of [-1.3, -1.45, -1.1]) {
              const w = A.robotToWorld([lx, 0, -0.10]);
              cands.push({ frame: 'world', x: w[0], y: -0.02, z: w[2], pitch, tag: 'ground' });
            }
          }
          return A.chooseReachable(cands, { speed: 1.8, maxErrM: 0.008, preferSmallJointMove: true });
        })()`,
        // The arm first slides along the bed top toward the target (contact + progress = sliding, not a stall) and
        // only confirms the stall at the end of the slide (~1.8-2.0 s): a 1.6 s window ended mid-slide (RH-3)
        durationSimSec: 3.0,
      },
    ],
  });

  // 4. Orchard LeRover-4WD: slam bin wall/rim, chassis, mast, then lift high and do a clean raised bin drop (end unstalled)
  cases.push({
    caseNo: 4,
    name: 'orchard_rover_bin_chassis_mast_drop',
    sceneMode: 'orchard',
    platformMode: 'rover',
    camera: { position: [-0.62, 0.70, 0.52], target: [0.02, 0.46, 0.10] },
    requiredRoles: ['bin', 'base'],
    requiredObstacleIds: [
      'platform_bin_*',
      ['platform_chassis_deck', 'platform_chassis_frame', 'platform_battery_box', 'platform_front_cam_box', 'platform_front_bumper'],
      ['platform_camera_mast', 'platform_mast_brace', 'platform_mast_cam_pod'],
    ],
    commands: [
      {
        label: 'rover_fast_slam_bin_wall',
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.0, y: 0.46, z: 0.145, pitch: -0.55, speed: 2.0 })`,
        durationSimSec: 1.2,
      },
      {
        label: 'rover_slam_chassis',
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.05, y: 0.28, z: -0.16, pitch: -0.75, speed: 1.8 })`,
        durationSimSec: 1.2,
      },
      {
        label: 'rover_slam_mast',
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: -0.11, y: 0.62, z: 0.03, pitch: 0.0, speed: 1.8 })`,
        durationSimSec: 1.2,
      },
      {
        label: 'rover_lift_high_over_bin',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.0, y: 0.67, z: 0.145, pitch: -0.35, speed: 1.5 })`,
        durationSimSec: 1.1,
      },
      {
        label: 'rover_normal_raised_drop_clear',
        asyncTool: true,
        expectEndClear: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.0, y: 0.560, z: 0.145, pitch: -0.45, speed: 1.2, waitSettle: true } })`,
        durationSimSec: 1.6,
      },
    ],
  });

  // 5. Orchard AgriPup-Q12: walk beside the cedar trellis post nearest z=-1.68 (arm raised out of the canopy first), then
  //    slam the hand into the post BETWEEN the crossbar/wire levels (y ~ 0.70) so the post itself is hit, not the
  //    crossbar or the guide wire in front of it. The strafe toward the row also checks the legs vs the raised bed.
  cases.push({
    caseNo: 5,
    name: 'orchard_trellis_post',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.55, 0.82, 1.02], target: [0.40, 0.62, 0.42] },
    // Aisle-side view from ahead of the robot, under the canopy: the post + crossbar (hand slam at y ~0.70), the robot
    // body and its legs against the raised-bed edge after the strafe
    cameraExpr: `(() => { const P = window.__ADV_POST__; return P ? { position: [P.x - 0.99, 0.78, P.z - 0.74], target: [P.x - 0.14, 0.50, P.z + 0.06] } : null; })()`,
    requiredRoles: ['post'],
    requiredObstacleIds: ['trellis_post_*'],
    setupFn: `(async () => {
      const A = window.__ADV__;
      const posts = A.rigidByPrefix('trellis_post_').filter((p) => p.kind === 'capsule');
      // trellis_post_2 (z -1.68): beside the hero row's gap between bush_1 and the next bushes, so the slam is not
      // hidden in foliage (trellis_post_3 at z 0.42 stands inside bush_2's canopy)
      posts.sort((a, b) => Math.abs(a.a[2] + 1.68) - Math.abs(b.a[2] + 1.68));
      const p = posts[0];
      if (!p) return { error: 'no trellis_post_* rigid capsule' };
      // Raise the arm high and close first so walking/strafing never sweeps the hand through crossbars or wires
      const stow = await window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.12, y: 0.72, z: -0.10, pitch: 0.0, speed: 1.4, waitSettle: true } });
      const b0 = A.base();
      // Forward (vx > 0) moves along -Z at yaw 0: drive so the arm mount (robot z = -0.10) is abreast of the post
      const drive = await A.driveForward(-(p.a[2] + 0.10 - b0.z), 0.35);
      // Strafe toward the row (+X) as far as the lane / raised bed allow
      const strafe = await window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0, vy: 0.25, durationMs: 900, waitSettle: true } });
      window.__ADV_POST__ = { id: p.id, x: p.a[0], z: p.a[2], r: p.radius };
      return { info: { post: p.id, stowBlocked: stow && stow.blockedByCollision, drive, strafeBlocked: strafe && strafe.blockedByCollision, base: A.base() } };
    })()`,
    commands: [
      {
        label: 'hand_up_in_front_of_post_above_crossbar',
        expectEndClear: true,
        requireReachable: true,
        expr: `(() => {
          const P = window.__ADV_POST__;
          return window.__SIM__.moveArmIK({ frame: 'world', x: P.x - 0.24, y: 0.70, z: P.z, pitch: 0.0, speed: 1.4 });
        })()`,
        durationSimSec: 1.4,
      },
      {
        label: 'aim_post_between_wire_levels',
        requireReachable: true,
        expr: `(() => {
          const A = window.__ADV__;
          const P = window.__ADV_POST__;
          const cands = [];
          for (const y of [0.70, 0.68, 0.74, 0.66]) {
            for (const pitch of [0.0, -0.2, 0.15]) cands.push({ frame: 'world', x: P.x, y, z: P.z, pitch, tag: 'post' });
          }
          // Probe only (arm held in place); the tool-path slam below re-issues the chosen target at speed 1.8
          const r = A.chooseReachable(cands, { maxErrM: 0.008, probeOnly: true });
          window.__ADV_POST_TARGET__ = r.chosen;
          return r;
        })()`,
        durationSimSec: 0.1,
      },
      {
        label: 'slam_cedar_trellis_post',
        asyncTool: true,
        expr: `(() => {
          const t = window.__ADV_POST_TARGET__;
          return window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'world', x: t.x, y: t.y, z: t.z, pitch: t.pitch, speed: 1.8, waitSettle: true } });
        })()`,
        durationSimSec: 1.8,
      },
    ],
  });

  // 6. Focus Lab: fast speed=2.0 slam into the catch-tray wall, floor + finger curl, then the pedestal and the terracotta
  //    pot at targets computed from the LIVE colliders and IK-probed (iter_19: pot target 0.060 m out of reach)
  cases.push({
    caseNo: 6,
    name: 'focus_lab_tray_pedestal_pot',
    sceneMode: 'focus',
    platformMode: null,
    camera: { position: [-0.46, 0.56, 0.36], target: [0.10, 0.30, 0.02] },
    requiredRoles: ['bin', 'base', 'pot'],
    requiredObstacleIds: ['focus-tray-*', 'focus-pedestal-*', 'focus-plant-pot'],
    commands: [
      {
        label: 'focus_fast_slam_tray_wall_tool',
        camera: { position: [-0.44, 0.66, 0.52], target: [0.0, 0.38, 0.14] },
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'world', x: 0.0, y: 0.38, z: 0.16, pitch: -0.45, speed: 2.0, waitSettle: true } })`,
        durationSimSec: 1.6,
      },
      {
        label: 'focus_plunge_tray_floor_and_curl',
        expr: `(() => {
          const r = window.__SIM__.moveArmIK({ frame: 'world', x: 0.0, y: 0.33, z: 0.16, pitch: -0.85, speed: 1.8 });
          window.__SIM__.setHandPreset('curl', 1.0, 0.20);
          return r;
        })()`,
        durationSimSec: 1.3,
      },
      {
        label: 'focus_lift_clear_of_tray',
        expectEndClear: true,
        expr: `(() => {
          window.__SIM__.setHandPreset('open', 1.0, 0.5);
          return window.__SIM__.moveArmIK({ frame: 'world', x: 0.18, y: 0.52, z: -0.06, pitch: -0.25, speed: 1.6 });
        })()`,
        durationSimSec: 1.0,
      },
      {
        label: 'focus_slam_pedestal',
        // Side view of the pedestal column top / plate under the tray (the wrist used to hide it)
        camera: { position: [-0.50, 0.44, -0.48], target: [0.02, 0.28, 0.0] },
        requireReachable: true,
        expr: `(() => {
          const A = window.__ADV__;
          const col = A.rigid('focus-pedestal-column');
          const plate = A.rigid('focus-pedestal-plate');
          const base = A.rigid('focus-pedestal-base');
          const cands = [];
          if (col && col.a && col.b) {
            // 12 mm inside the column surface, on the arm's working side (-Z front, +X toward the pot)
            const r = col.radius - 0.012;
            for (const y of [0.26, 0.22, 0.18, 0.14]) {
              for (const [ux, uz] of [[0, -1], [0.7071, -0.7071], [1, 0]]) {
                for (const pitch of [-1.3, -1.5, -1.1]) cands.push({ frame: 'world', x: col.a[0] + ux * r, y, z: col.a[2] + uz * r, pitch, tag: 'column' });
              }
            }
          }
          if (base && base.center && base.halfExtents) {
            const topY = base.center[1] + base.halfExtents[1];
            for (const [px, pz] of [[0.085, -0.06], [0.09, 0.0], [0.06, -0.085]]) {
              for (const pitch of [-1.3, -1.5]) cands.push({ frame: 'world', x: base.center[0] + px, y: topY - 0.012, z: base.center[2] + pz, pitch, tag: 'flange' });
            }
          }
          if (plate && plate.center && plate.halfExtents) {
            const topY = plate.center[1] + plate.halfExtents[1];
            for (const [px, pz] of [[0.05, -0.05], [0.055, 0.0]]) {
              for (const pitch of [-1.3, -1.5]) cands.push({ frame: 'world', x: plate.center[0] + px, y: topY - 0.008, z: plate.center[2] + pz, pitch, tag: 'plate' });
            }
          }
          return A.chooseReachable(cands, { speed: 1.8, maxErrM: 0.008 });
        })()`,
        durationSimSec: 1.4,
      },
      {
        label: 'focus_lift_clear_of_pedestal',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'world', x: 0.20, y: 0.50, z: -0.08, pitch: -0.45, speed: 1.6 })`,
        durationSimSec: 1.0,
      },
      {
        label: 'focus_slam_pot',
        // Front view of the terracotta pot rim (it was never in frame)
        camera: { position: [0.16, 0.44, -0.62], target: [0.36, 0.13, -0.04] },
        requireReachable: true,
        expr: `(() => {
          const A = window.__ADV__;
          const pot = A.rigid('focus-plant-pot');
          if (!pot || !pot.center || !pot.halfExtents) return { ok: false, error: 'no focus-plant-pot rigid box' };
          const topY = pot.center[1] + pot.halfExtents[1];
          const nearX = pot.center[0] - pot.halfExtents[0];
          const cands = [];
          // 15 mm into the pot rim top, on the near (arm-facing) side first
          for (const dx of [0.012, 0.03, 0.05, 0.08]) {
            for (const dz of [0.0, -0.05, 0.05]) {
              for (const pitch of [-0.9, -1.1, -1.3, -0.65, -1.5]) cands.push({ frame: 'world', x: nearX + dx, y: topY - 0.015, z: pot.center[2] + dz, pitch, tag: 'pot_top' });
            }
          }
          // Near side face, 15 mm inside
          for (const y of [topY - 0.04, topY - 0.07]) {
            for (const pitch of [-0.4, -0.65, -0.9]) cands.push({ frame: 'world', x: nearX + 0.015, y, z: pot.center[2], pitch, tag: 'pot_side' });
          }
          return A.chooseReachable(cands, { speed: 1.8, maxErrM: 0.008 });
        })()`,
        durationSimSec: 1.4,
      },
    ],
  });

  // 7. Focus Lab normal pick (gentle_pick), waited to COMPLETION: no stall, berry binned, and (case 13) zero frames
  //    with arm/hand contact on any rigid obstacle except the intended catch-tray floor
  cases.push({
    caseNo: 7,
    name: 'focus_lab_normal_gentle_pick_drop',
    sceneMode: 'focus',
    platformMode: null,
    camera: { position: [-0.46, 0.56, 0.36], target: [0.10, 0.42, 0.06] },
    expectNoStall: true,
    minBinned: 1,
    forbidContactsExcept: ['focus-tray-floor'],
    commands: [
      {
        label: 'focus_gentle_pick_and_bin',
        waitForDone: true,
        expr: `(() => {
          window.__ADV_FOCUS_DONE__ = false;
          Promise.resolve(window.__SIM__.runFocusScenario('gentle_pick')).finally(() => { window.__ADV_FOCUS_DONE__ = true; });
          return { started: true };
        })()`,
        doneExpr: `Boolean(window.__ADV_FOCUS_DONE__)`,
        maxSimSec: 30,
        maxWallMs: 60000,
      },
    ],
  });

  // 8. Orchard AgriPup-Q12 normal autonomous pick, waited to COMPLETION (runAutonomousDemo promise): rim cleared, berry
  //    binned, 0 dropped/bruised, and (case 13) zero frames with contact on anything but the bin floor
  cases.push({
    caseNo: 8,
    name: 'orchard_normal_bin_drop_clear_rim',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    // High rear-left view: the pick in the canopy, the carry, and the berry landing INSIDE the bin (not hidden by
    // the bin walls)
    camera: { position: [-0.46, 1.08, 0.62], target: [0.10, 0.46, 0.02] },
    expectNoStall: true,
    minBinned: 1,
    forbidContactsExcept: ['platform_bin_floor'],
    commands: [
      {
        label: 'autonomous_1_berry_pick_and_bin',
        waitForDone: true,
        expr: `(() => {
          window.__ADV_DEMO_DONE__ = false;
          Promise.resolve(window.__SIM__.runAutonomousDemo(1)).finally(() => { window.__ADV_DEMO_DONE__ = true; });
          return { started: true };
        })()`,
        doneExpr: `Boolean(window.__ADV_DEMO_DONE__)`,
        maxSimSec: 30,
        maxWallMs: 60000,
      },
    ],
  });

  // 9. Orchard AgriPup-Q12 (INT-4): hand extended past the trellis crossbar inner end (robot EE [0.36, 0.48, -0.10]),
  //    then move_base vx 0.55 for 3 s toward the next post/crossbar: the base must be stopped at the contact
  cases.push({
    caseNo: 9,
    name: 'orchard_quad_walk_arm_out_into_crossbar',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.70, 0.95, -0.40], target: [0.40, 0.52, -1.50] },
    // From ahead-left of the walking robot, above the lane, travelling with the base: the extended hand meeting the
    // crossbar's inner end plus the front legs (the full side view of the legs is case 14)
    follow: `(() => { const b = window.__ADV__.base(); window.__SIM__.setViewportCamera({ position: [b.x - 0.42, 0.92, b.z - 1.08], target: [b.x + 0.34, 0.50, b.z - 0.30] }); })()`,
    requiredObstacleIds: [['trellis_crossbar_*', 'trellis_post_*', 'trellis_wire_steel_*']],
    requireBaseBlocked: true,
    skipLoadCheck: true,
    setupFn: `(async () => {
      const A = window.__ADV__;
      const b0 = A.base();
      // Nearest wire-level crossbar ahead (forward = -Z at yaw 0)
      const bars = A.rigidByPrefix('trellis_crossbar_').filter((o) => o.center && o.center[2] < b0.z - 0.6);
      bars.sort((p, q) => q.center[2] - p.center[2]);
      const bar = bars[0];
      if (!bar) return { error: 'no trellis_crossbar_* ahead of the base' };
      // Park with the extended hand (robot z = -0.10, ~6 cm half-depth) ~0.40 m before the crossbar face
      const wantZ = bar.center[2] + bar.halfExtents[2] + 0.10 + 0.06 + 0.40;
      const drive = await A.driveForward(b0.z - wantZ, 0.4);
      window.__ADV_BAR__ = { id: bar.id, z: bar.center[2] };
      return { info: { crossbar: bar.id, crossbarZ: bar.center[2], drive, base: A.base() } };
    })()`,
    commands: [
      {
        label: 'extend_hand_past_crossbar_inner_end',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.36, y: 0.48, z: -0.10, pitch: 0.0, speed: 1.2 })`,
        durationSimSec: 1.4,
        resultChecks: (res) => (res && res.reachable === false ? [`arm pose unreachable (errorM=${res.errorM})`] : []),
      },
      {
        label: 'walk_vx_0_55_3s_into_crossbar',
        kind: 'base',
        asyncTool: true,
        expectBaseBlocked: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0.55, vy: 0, yawRate: 0, durationMs: 3000, waitSettle: true } })`,
        durationSimSec: 3.4,
      },
    ],
  });

  // 10. Orchard LeRover-4WD driven straight at the hero row (yawed to face it, 3 s at 0.55 m/s): its wheels must stop
  //     at the 84 mm raised-bed side face, not climb or sink into it. (Renamed from ..._into_trellis_post, QS-3 / V10:
  //     the posts stand ON the bed, centre x 0.54 with their faces at x 0.498, and with the front wheels against the
  //     bed edge at x 0.31 the rover's furthest part, the 0.29 m bumper, reaches x 0.35, so NO rover body part can ever
  //     reach a post. Rover-vs-post contact happens through the arm: case 16.)
  cases.push({
    caseNo: 10,
    name: 'orchard_rover_drive_into_raised_bed',
    sceneMode: 'orchard',
    platformMode: 'rover',
    camera: { position: [-0.55, 0.85, 1.25], target: [0.30, 0.20, 0.42] },
    // Low side view of the front wheels meeting the bed edge, travelling with the rover
    follow: `(() => { const b = window.__ADV__.base(); window.__SIM__.setViewportCamera({ position: [b.x - 0.05, 0.34, b.z + 0.95], target: [b.x + 0.22, 0.09, b.z] }); })()`,
    requiredObstacleIds: ['orchard_raised_bed_hero'],
    requirePlatformContactIds: [['platform_wheel_*', 'platform_front_bumper', 'platform_suspension_*', 'platform_chassis_*']],
    requireBaseBlocked: true,
    skipLoadCheck: true,
    setupFn: `(async () => {
      const A = window.__ADV__;
      // Get clear of the bed first: small left turn, short drive (wheel corners never sweep into the bed edge)
      const t1 = await A.turnTo(0.3);
      const d1 = await A.driveForward(0.6, 0.4);
      const b1 = A.base();
      const posts = A.rigidByPrefix('trellis_post_').filter((p) => p.kind === 'capsule');
      posts.sort((p, q) => Math.abs(p.a[2] - b1.z) - Math.abs(q.a[2] - b1.z));
      const post = posts[0];
      if (!post) return { error: 'no trellis_post_* rigid capsule' };
      // Face +Z/-Z, drive abreast of the post, then face the row (+X: yaw = -PI/2)
      const dz = post.a[2] - b1.z;
      const t2 = await A.turnTo(dz >= 0 ? Math.PI : 0);
      const d2 = await A.driveForward(Math.abs(dz), 0.4);
      const t3 = await A.turnTo(-Math.PI / 2);
      // Back away from the bed edge so the recorded drive covers ~0.3 m of open lane before the wheels meet it
      const back = await A.driveForward(-0.25, 0.3);
      window.__ADV_POST__ = { id: post.id, x: post.a[0], z: post.a[2], back };
      return { info: { post: post.id, turns: [t1, t2, t3], drives: [d1, d2], base: A.base() } };
    })()`,
    commands: [
      {
        label: 'rover_drive_vx_0_55_3s_at_raised_bed',
        kind: 'base',
        asyncTool: true,
        expectBaseBlocked: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0.55, vy: 0, yawRate: 0, durationMs: 3000, waitSettle: true } })`,
        durationSimSec: 3.4,
      },
    ],
  });

  // 11. Orchard AgriPup-Q12: hand pushed at speed 1.5 into the tensioned aisle-side guide wire (role 'wire', rigid,
  //     2.2 mm radius 1:1 with the visible wire): the fingers must stop on it, not slice through
  cases.push({
    caseNo: 11,
    name: 'orchard_quad_hand_into_guide_wire',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.30, 0.78, 0.30], target: [0.40, 0.56, -0.30] },
    // Perpendicular to the push (+x), from above and in front: the fingers meeting the wire are not hidden behind the
    // wrist (the old camera looked along the arm)
    cameraExpr: `(() => { const W = window.__ADV_WIRE__; return W ? { position: [W.x - 0.32, W.y + 0.12, W.z - 0.50], target: [W.x - 0.03, W.y, W.z] } : null; })()`,
    requiredRoles: ['wire'],
    requiredObstacleIds: ['trellis_wire_steel_0_aisle'],
    setupFn: `(() => {
      const A = window.__ADV__;
      const w = A.rigid('trellis_wire_steel_0_aisle');
      if (!w || !w.a) return { error: 'no rigid trellis_wire_steel_0_aisle (contract item 4 missing)' };
      // Between hero bush 1 (z=-0.12) and bush 2 (z=-1.12), >= 0.7 m from the nearest crossbar
      const z = A.base().z - 0.30;
      window.__ADV_WIRE__ = { x: w.a[0], y: w.a[1], z, r: w.radius };
      return { info: { wire: w.id, x: w.a[0], y: w.a[1], z, radius: w.radius, rigid: w.rigid } };
    })()`,
    commands: [
      {
        label: 'pre_pose_in_front_of_wire',
        expectEndClear: true,
        expr: `(() => {
          const W = window.__ADV_WIRE__;
          return window.__SIM__.moveArmIK({ frame: 'world', x: W.x - 0.12, y: W.y, z: W.z, pitch: 0.0, speed: 1.0 });
        })()`,
        durationSimSec: 1.6,
      },
      {
        label: 'push_hand_through_wire_speed_1_5',
        asyncTool: true,
        expectConfirmedStall: true,
        expr: `(() => {
          const W = window.__ADV_WIRE__;
          return window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'world', x: W.x + 0.07, y: W.y, z: W.z, pitch: 0.0, speed: 1.5, waitSettle: true } });
        })()`,
        durationSimSec: 1.6,
      },
    ],
  });

  // 12. F2/INT-1 regression through the REAL tool path: slam the bin rim at speed 2.0, then executeCommand move_arm_ik
  //     lift to y=0.68: the arm slides off the rim, so the tool must come back settled, NOT blocked, within 1 cm
  cases.push({
    caseNo: 12,
    name: 'orchard_quad_rim_slam_tool_slide_off_lift',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.62, 0.72, 0.52], target: [0.02, 0.52, 0.10] },
    requiredRoles: ['bin'],
    requiredObstacleIds: ['platform_bin_*'],
    setupFn: `(() => {
      const prop = window.__SIM__.getProprioception();
      const d = prop && prop.harvestBin ? prop.harvestBin.dropTargetRobotFrame : null;
      if (!d) return { error: 'proprioception.harvestBin.dropTargetRobotFrame missing' };
      window.__ADV_DROP__ = d;
      return { info: { dropTargetRobotFrame: d } };
    })()`,
    commands: [
      {
        label: 'slam_bin_rim_speed_2',
        asyncTool: true,
        expr: `(() => {
          const d = window.__ADV_DROP__;
          return window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: d[0], y: d[1] - 0.12, z: d[2], pitch: -0.55, speed: 2.0, waitSettle: true } });
        })()`,
        durationSimSec: 1.5,
      },
      {
        label: 'tool_lift_y_0_68_slide_off',
        asyncTool: true,
        expectEndClear: true,
        resultChecks: checkSettledClearWithin(0.01),
        expr: `(() => {
          const d = window.__ADV_DROP__;
          return window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: d[0], y: 0.68, z: d[2] - 0.02, pitch: -0.30, speed: 1.2, waitSettle: true } });
        })()`,
        durationSimSec: 2.0,
      },
    ],
  });

  // 14. Orchard AgriPup-Q12 gait seen from the side (QS-4 / E2E-V4): walk forward 0.4 m/s, then reverse at 0.35 m/s,
  //     arm stowed, a low camera travelling with the base so all four legs are in frame. No rigid contact allowed, and
  //     no planted paw may slide (per physics step, incl. the forward -> reverse switch).
  cases.push({
    caseNo: 14,
    name: 'orchard_quad_gait_side_view_walk_reverse',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-1.2, 0.32, -0.1], target: [0.0, 0.2, -0.1] },
    follow: `(() => { const b = window.__ADV__.base(); window.__SIM__.setViewportCamera({ position: [b.x - 1.15, 0.30, b.z - 0.12], target: [b.x, 0.19, b.z - 0.12] }); })()`,
    trackPaws: true,
    pawSlipLimitMm: 1.5,
    expectNoStall: true,
    forbidContactsExcept: ['__no_rigid_contact_allowed__'],
    setupFn: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.12, y: 0.72, z: -0.10, pitch: 0.0, speed: 1.2, waitSettle: true } })`,
    commands: [
      {
        label: 'walk_forward_0_4_for_1_6s',
        kind: 'base',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0.4, vy: 0, yawRate: 0, durationMs: 1600, waitSettle: true } })`,
        durationSimSec: 1.9,
        resultChecks: (res) => (res && res.blockedByCollision === true ? ['forward walk was blocked'] : []),
      },
      {
        label: 'walk_reverse_0_35_for_1_2s',
        kind: 'base',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: -0.35, vy: 0, yawRate: 0, durationMs: 1200, waitSettle: true } })`,
        durationSimSec: 1.6,
        resultChecks: (res) => (res && res.blockedByCollision === true ? ['reverse walk was blocked'] : []),
      },
    ],
  });

  // 15. Orchard AgriPup-Q12 reverse right after a blocked walk (V4): strafe into the hero raised bed until a leg is
  //     stopped by its edge, then strafe straight back out. Foot-level camera at the bed edge; no planted paw may
  //     slide while backing out (the base guard's escape window keeps every paw planted).
  cases.push({
    caseNo: 15,
    name: 'orchard_quad_strafe_into_bed_then_back_out',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [0.10, 0.24, -0.95], target: [0.24, 0.07, -0.05] },
    follow: `(() => { const b = window.__ADV__.base(); window.__SIM__.setViewportCamera({ position: [b.x + 0.02, 0.24, b.z - 0.92], target: [b.x + 0.22, 0.07, b.z - 0.02] }); })()`,
    trackPaws: true,
    pawSlipLimitMm: 1.5,
    requiredObstacleIds: ['orchard_raised_bed_hero'],
    requirePlatformContactIds: ['platform_leg_*'],
    requireBaseBlocked: true,
    skipLoadCheck: true,
    setupFn: `window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.12, y: 0.72, z: -0.10, pitch: 0.0, speed: 1.2, waitSettle: true } })`,
    commands: [
      {
        label: 'strafe_vy_0_3_into_raised_bed',
        kind: 'base',
        asyncTool: true,
        expectBaseBlocked: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0, vy: 0.3, yawRate: 0, durationMs: 3000, waitSettle: true } })`,
        durationSimSec: 3.2,
      },
      {
        label: 'strafe_back_out_vy_minus_0_3',
        kind: 'base',
        asyncTool: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0, vy: -0.3, yawRate: 0, durationMs: 1000, waitSettle: true } })`,
        durationSimSec: 1.4,
        resultChecks: (res) => {
          const out = [];
          if (res && res.blockedByCollision === true) out.push('backing out of the bed contact was blocked (deadlock)');
          return out;
        },
      },
    ],
  });

  // 16. Orchard LeRover-4WD with the arm held out toward the row at y 0.70 (between the guide-wire levels), driving
  //     along the lane at 0.4 m/s: the hand meets trellis_post_2 and the base must stop at that contact (rover
  //     counterpart of case 9; rover body parts cannot reach a post, see case 10)
  cases.push({
    caseNo: 16,
    name: 'orchard_rover_drive_arm_out_into_trellis_post',
    sceneMode: 'orchard',
    platformMode: 'rover',
    // From the lane ahead of the rover, aimed at trellis_post_2 at hand height: the fingers meeting the post
    camera: { position: [-0.18, 0.84, -2.18], target: [0.46, 0.62, -1.62] },
    requiredObstacleIds: [['trellis_post_*', 'trellis_crossbar_*', 'trellis_staple_*']],
    requireBaseBlocked: true,
    skipLoadCheck: true,
    setupFn: `(async () => {
      const A = window.__ADV__;
      // Arm up first, then shift ~0.1 m toward the row (turn, drive, turn back): the wheels stay clear of the bed edge
      const stow = await window.__SIM__.executeCommand({ type: 'move_arm_ik', payload: { frame: 'robot', x: 0.12, y: 0.74, z: -0.10, pitch: 0.0, speed: 1.2, waitSettle: true } });
      const t1 = await A.turnTo(-0.35);
      const d1 = await A.driveForward(0.30, 0.3);
      const t2 = await A.turnTo(0);
      return { info: { stowBlocked: stow && stow.blockedByCollision, turns: [t1, t2], drive: d1, base: A.base() } };
    })()`,
    commands: [
      {
        label: 'arm_out_toward_row_y_0_70',
        expectEndClear: true,
        expr: `window.__SIM__.moveArmIK({ frame: 'robot', x: 0.40, y: 0.70, z: -0.10, pitch: 0.0, speed: 1.0 })`,
        durationSimSec: 1.5,
        resultChecks: (res) => (res && res.reachable === false ? [`arm pose unreachable (errorM=${res.errorM})`] : []),
      },
      {
        label: 'rover_drive_vx_0_4_4s_arm_into_post',
        kind: 'base',
        asyncTool: true,
        expectBaseBlocked: true,
        expr: `window.__SIM__.executeCommand({ type: 'move_base', payload: { vx: 0.4, vy: 0, yawRate: 0, durationMs: 4000, waitSettle: true } })`,
        durationSimSec: 4.3,
      },
    ],
  });

  // 17. Orchard AgriPup-Q12 Run Harvest Demo with 2 berries (E2E-3): base re-alignment walks, detach pulls that
  //     stay clear of the robot's own chassis deck, a grasp check that never carries an empty hand, and every drop
  //     inside the bin. Zero frames with contact on anything but the bin floor.
  cases.push({
    caseNo: 17,
    name: 'orchard_demo_two_berries_clean',
    sceneMode: 'orchard',
    platformMode: 'quadruped',
    camera: { position: [-0.46, 1.08, 0.62], target: [0.10, 0.46, 0.02] },
    // Travels with the base (the demo re-aligns it along the row between picks)
    follow: `(() => { const b = window.__ADV__.base(); window.__SIM__.setViewportCamera({ position: [b.x - 0.46, 1.08, b.z + 0.62], target: [b.x + 0.10, 0.46, b.z + 0.02] }); })()`,
    expectNoStall: true,
    minBinned: 2,
    // Every ripe berry here hangs 33-38 mm from a neighbour, so a pinch can take two berries at once and a two-berry
    // grasp may slip; such a drop is a physical outcome the demo now reports (it never narrates an empty carry), so
    // this case checks binned >= 2 with clean contacts and records dropped / bruised instead of failing on them
    allowDropped: true,
    forbidContactsExcept: ['platform_bin_floor'],
    commands: [
      {
        label: 'autonomous_2_berries_pick_and_bin',
        waitForDone: true,
        expr: `(() => {
          window.__ADV_DEMO_DONE__ = false;
          Promise.resolve(window.__SIM__.runAutonomousDemo(2)).finally(() => { window.__ADV_DEMO_DONE__ = true; });
          return { started: true };
        })()`,
        doneExpr: `Boolean(window.__ADV_DEMO_DONE__)`,
        maxSimSec: 45,
        maxWallMs: 90000,
      },
    ],
  });

  return cases;
}

export async function runAdversarialSuite(browser, opts) {
  const all = buildAdversarialCases();
  const wanted = opts.cases
    ? new Set(opts.cases.split(',').map((s) => s.trim()).filter(Boolean))
    : null;
  const selected = wanted ? all.filter((c) => wanted.has(String(c.caseNo)) || wanted.has(c.name)) : all;
  if (selected.length === 0) throw new Error(`--cases "${opts.cases}" matched no case`);
  console.log(`[adv] Running ${selected.length}/${all.length} adversarial case(s): ${selected.map((c) => c.caseNo).join(', ')}`);

  const results = [];
  for (const tc of selected) {
    const wall0 = Date.now();
    try {
      const r = await runAdversarialTest(browser, tc, opts);
      r.wallSec = round((Date.now() - wall0) / 1000, 1);
      results.push(r);
    } catch (err) {
      // One broken case (page exception, missing API) must not hide the others
      console.log(`[adv] [FAIL] ${tc.caseNo} ${tc.name} | ERROR: ${err?.stack || err}`);
      results.push({ caseNo: tc.caseNo, name: tc.name, pass: false, failures: [`harness error: ${String(err?.message || err)}`], wallSec: round((Date.now() - wall0) / 1000, 1) });
    }
  }

  // Case 13 = the clean-contact check on the two normal picks (cases 7 and 8)
  const c13 = results.filter((r) => r.case13);
  const case13 = {
    description: 'Focus Lab gentle_pick + Orchard normal drop: 0 frames with contact on non-target rigid obstacles',
    ran: c13.map((r) => r.caseNo),
    pass: c13.length > 0 ? c13.every((r) => r.checks?.cleanContactOk) : null,
    forbiddenContactFrames: Object.fromEntries(c13.map((r) => [r.name, r.case13.forbiddenContactFrames])),
  };
  if (c13.length > 0) {
    console.log(`\n[adv] [${case13.pass ? 'PASS' : 'FAIL'}] 13 clean normal picks | forbidden contact frames ${JSON.stringify(case13.forbiddenContactFrames)}`);
  }

  const reportPath = path.join(opts.outdir, `iter_${opts.iter}_adversarial_rigid_report.json`);
  fs.writeFileSync(
    reportPath,
    JSON.stringify(
      {
        generatedAt: new Date().toISOString(),
        mode: 'adversarial',
        iter: opts.iter,
        penLimitMm: PEN_LIMIT_M * 1000,
        gpu: opts.gpu ?? null,
        summary: {
          cases: results.length,
          passed: results.filter((r) => r.pass).map((r) => r.caseNo),
          failed: results.filter((r) => !r.pass).map((r) => r.caseNo),
          case13,
        },
        results,
      },
      null,
      2
    )
  );
  console.log(`\n[adv] Saved adversarial report -> ${reportPath}`);
  results.case13 = case13;
  return results;
}

function printHelp() {
  const src = fs.readFileSync(new URL(import.meta.url), 'utf8');
  const m = src.match(/\/\*\*([\s\S]*?)\*\//);
  console.log(m ? m[1].replace(/^ \* ?/gm, '') : 'see file header');
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    printHelp();
    return;
  }
  if (opts.unknown) {
    console.error(`[audit] Unknown flag(s): ${opts.unknown.join(' ')} (see --help)`);
    process.exit(2);
  }
  if (opts.mode !== 'baseline' && opts.mode !== 'adversarial') {
    throw new Error(`Unknown --mode "${opts.mode}". Expected baseline or adversarial.`);
  }
  // Never write into a shared/brain folder by default: a fresh private temp folder per run
  if (!opts.outdir) opts.outdir = fs.mkdtempSync(path.join(os.tmpdir(), `rigid_audit_iter${opts.iter}_${opts.mode}_`));
  fs.mkdirSync(opts.outdir, { recursive: true });
  console.log(`[audit] Output folder: ${opts.outdir}`);

  let vite = null;
  let browser = null;
  let exitCode = 0;

  try {
    let baseUrl;
    if (opts.url) {
      baseUrl = opts.url.replace(/\/+$/, '');
      const u = new URL(baseUrl);
      if (Number(u.port) === USER_DEV_PORT) {
        console.warn(
          `[audit] WARNING: --url targets port ${USER_DEV_PORT} (the interactive dev server): any src/ edit hot-reloads ` +
            'the page mid-run. Prefer the default private Vite on --port.'
        );
      }
      if (!(await isHttpUp(baseUrl))) throw new Error(`--url ${baseUrl} is not serving (HTTP check failed)`);
      console.log(`[audit] Reusing running sim server ${baseUrl}`);
    } else {
      baseUrl = `http://127.0.0.1:${opts.port}`;
      if (await isHttpUp(baseUrl)) {
        throw new Error(
          `Port ${opts.port} is already serving. Pass --url ${baseUrl} to reuse that server explicitly, or --port <free port>.`
        );
      }
      console.log(`[audit] Starting private Vite on port ${opts.port}...`);
      vite = startOwnVite(opts.port);
      await waitForOwnVite(vite, baseUrl, 30000);
    }

    browser = await launchHeadlessBrowser({ width: 1280, height: 720, port: opts.cdpPort });
    const errors = { consoleErrors: [], pageErrors: [], webglErrors: [], failedRequests: [] };
    browser.cdp.on('Runtime.consoleAPICalled', (ev) => {
      if (ev.type === 'error') {
        const txt = (ev.args || []).map((a) => a.value ?? a.description ?? '').join(' ');
        errors.consoleErrors.push(txt);
        if (/webgl|gl_invalid|context lost/i.test(txt)) errors.webglErrors.push(txt);
      }
    });
    browser.cdp.on('Runtime.exceptionThrown', (ev) => {
      errors.pageErrors.push(ev.exceptionDetails?.exception?.description || ev.exceptionDetails?.text || 'exception');
    });
    browser.cdp.on('Network.loadingFailed', (ev) => {
      if (!ev.canceled) errors.failedRequests.push(ev.errorText || 'failed');
    });
    await browser.navigate(baseUrl);
    await browser.waitForCondition(
      `Boolean(window.__SIM__ && window.__SIM__.getState && window.__SIM__.getState().physicsReady && window.__SIM__.getState().berries.length > 0)`,
      35000
    );
    await waitRaf(browser, 5);

    // Prove GPU rendering (a CPU rasteriser pins every core and makes sim time crawl -> false failures)
    const gl = await queryGpuInfo(browser);
    opts.gpu = { backend: browser.gpuBackend, ...gl, software: SOFTWARE_GL_RE.test(String(gl.renderer)) };
    console.log(`[audit] WebGL: backend=${browser.gpuBackend} renderer="${gl.renderer}" vendor="${gl.vendor}" (${gl.source})`);
    if (opts.gpu.software && !opts.allowSoftwareGl) {
      throw new Error(`WebGL renderer "${gl.renderer}" is a CPU rasteriser; refusing to run (pass --allow-software-gl to override)`);
    }

    await browser.evaluate(IN_PAGE_AUDIT_KERNEL);
    await browser.evaluate(IN_PAGE_ADV_HELPERS);
    // Clips show the 3D view only: no HUD panel / selected-berry card / LLM panel covering the contacts (V2 / QS-4)
    await browser.evaluate(HIDE_HUD_EXPR);

    if (opts.mode === 'baseline') {
      const res = await runBaselineAudit(browser, opts);
      if (res.some((r) => !r.pass)) exitCode = 1;
    } else {
      const res = await runAdversarialSuite(browser, opts);
      const failed = res.filter((r) => !r.pass).map((r) => r.caseNo);
      console.log(`[adv] Summary: ${res.length - failed.length}/${res.length} PASS${failed.length ? ` | FAILED: ${failed.join(', ')}` : ''}`);
      if (failed.length > 0) exitCode = 1;
    }
    console.log(
      `[audit] Errors: console=${errors.consoleErrors.length} page=${errors.pageErrors.length} webgl=${errors.webglErrors.length} net=${errors.failedRequests.length}`
    );
    for (const e of [...errors.pageErrors, ...errors.consoleErrors].slice(0, 8)) console.log(`[audit]     ${String(e).slice(0, 300)}`);
    if (errors.consoleErrors.length + errors.pageErrors.length + errors.webglErrors.length + errors.failedRequests.length > 0) {
      exitCode = 1;
    }
  } catch (err) {
    console.error('[audit] ERROR:', err);
    exitCode = 1;
  } finally {
    if (browser) await browser.close().catch(() => {});
    await stopOwnVite(vite);
    await sleep(200);
    process.exit(exitCode);
  }
}

const isMain = Boolean(process.argv[1]) && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (isMain) {
  main().catch((err) => {
    console.error('[audit] FATAL:', err);
    process.exit(1);
  });
}
