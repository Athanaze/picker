#!/usr/bin/env node
/**
 * Self-Viewing RTX 3070 Physics Focus Lab Video QA Harness
 *
 * Boots a dedicated Vite server on an isolated port (default 5189) + native
 * RTX 3070 Vulkan headless Chromium (1280x720) navigated directly to /?mode=focus,
 * runs Physics Focus Lab scenarios on the engine's CAPTURE CLOCK (every captured frame = exactly 2 physics steps,
 * one distinct sim state per 1/30 s: no stop-motion holds), with rich per-frame physics metrics, and encodes:
 *   - iter_<N>_<scenario>[_debug].mp4       (H.264 yuv420p, true 1.00x 30 fps, sim clock burned in, CRF 20)
 *   - iter_<N>_<scenario>[_debug]_sheet.jpg (2x3 macro keyframe contact sheet)
 *   - iter_<N>_metrics.json                 (per-scenario summary & error audit)
 *
 * CLI flags:
 *   --scenario <gentle_pick|side_poke|squish_release|hard_crush|unripe_tug|all> (default: all)
 *   --iter <N>           Iteration number (default: 1)
 *   --debug <0|1>        Force PhysicsDebug overlay ON for requested scenarios (default: 0;
 *                        when --scenario all and --debug 0, also records 1 extra debug clip
 *                        of gentle_pick with PhysicsDebug ON)
 *   --port <5189>        Isolated Vite port (default: 5189)
 *   --cdp-port <N>       Headless Chromium remote-debugging port (default: --port + 4200, e.g. 5241 -> 9441)
 *   --fps <30>           Ignored (kept for old command lines): capture is always 30 fps of sim time
 *   --outdir <path>      Output folder for MP4s, sheets, and metrics JSON (default: $PHYSICS_VIDEO_DIR, else a
 *                        fresh mkdtemp folder under os.tmpdir(), printed at start; never a shared/brain folder)
 *   --url <http://...>   Attach to an already running dev server instead of spawning Vite
 *   --max-sec <28>       Per-scenario SIM-time limit in seconds (default: 28)
 *   -h, --help           Print this help and exit (unknown flags are an error, exit 2)
 */

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { launchHeadlessBrowser } from './cdp.mjs';
import { captureStats, encodeTrueSpeedMp4 } from './video_util.mjs';

const PROJECT_ROOT = path.resolve(import.meta.dirname, '..');
const FFMPEG_BIN = '/usr/bin/ffmpeg';
const VIEWPORT = { width: 1280, height: 720 };
const ALL_SCENARIOS = [
  'gentle_pick',
  'side_poke',
  'squish_release',
  'hard_crush',
  'unripe_tug',
];
/** Fallback berry radius when the engine does not report BerryInfo.radiusM */
const BERRY_NOMINAL_RADIUS_M = 0.0102;
/** Physics steps per captured frame on the capture clock (2 x 1/60 s = 30 fps of sim time) */
const CAPTURE_STEPS = 2;
const CAPTURE_FPS = 30;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const round = (n, d = 4) => (Number.isFinite(Number(n)) ? Number(Number(n).toFixed(d)) : null);

function parseArgs(argv) {
  const opts = {
    scenario: 'all',
    iter: 1,
    debug: 0,
    port: Number(process.env.SIM_PORT || 5189),
    fps: 15,
    outdir: process.env.PHYSICS_VIDEO_DIR || '',
    url: process.env.SIM_URL || '',
    maxSec: 28,
    cdpPort: process.env.CDP_PORT ? Number(process.env.CDP_PORT) : null,
  };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const v = argv[i + 1];
    if (k === '--scenario' && v) {
      opts.scenario = v;
      i++;
    } else if (k === '--iter' && v) {
      opts.iter = Math.max(1, Number(v) || 1);
      i++;
    } else if (k === '--debug' && v !== undefined) {
      opts.debug = Number(v) ? 1 : 0;
      i++;
    } else if (k === '--port' && v) {
      opts.port = Number(v) || 5189;
      i++;
    } else if (k === '--fps' && v) {
      opts.fps = Math.max(5, Math.min(30, Number(v) || 15));
      i++;
    } else if (k === '--outdir' && v) {
      opts.outdir = v;
      i++;
    } else if (k === '--url' && v) {
      opts.url = v;
      i++;
    } else if (k === '--max-sec' && v) {
      opts.maxSec = Math.max(8, Number(v) || 28);
      i++;
    } else if (k === '--cdp-port' && v) {
      opts.cdpPort = Number(v) || null;
      i++;
    } else if (k === '-h' || k === '--help') {
      opts.help = true;
    } else {
      // Unknown flags used to be ignored silently (`--help` ran the whole 7-clip suite on default ports, QS-5)
      opts.unknown = (opts.unknown || []).concat(k);
    }
  }
  if (opts.help || opts.unknown) return opts;
  if (opts.scenario !== 'all' && !ALL_SCENARIOS.includes(opts.scenario)) {
    throw new Error(
      `Invalid --scenario "${opts.scenario}". Expected one of: ${ALL_SCENARIOS.join(', ')}, all`
    );
  }
  return opts;
}

async function waitForHttp(url, timeoutMs = 30000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return true;
    } catch {
      // retry
    }
    await sleep(250);
  }
  throw new Error(`Timed out waiting for Vite server at ${url}`);
}

function startViteServer(port) {
  // Frozen server (HMR + file watcher off, proxy/vite-frozen.mjs): a src/ edit mid-recording must not reload the page
  const proc = spawn(
    process.execPath,
    [path.join(PROJECT_ROOT, 'proxy', 'vite-frozen.mjs'), '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: PROJECT_ROOT,
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, FORCE_COLOR: '0' },
    }
  );
  const logs = [];
  proc.stdout.on('data', (d) => logs.push(d.toString()));
  proc.stderr.on('data', (d) => logs.push(d.toString()));
  return { proc, logs };
}

async function stopProcess(proc) {
  if (!proc || proc.exitCode !== null || proc.killed) return;
  try {
    proc.kill('SIGTERM');
  } catch {}
  const start = Date.now();
  while (proc.exitCode === null && Date.now() - start < 2000) {
    await sleep(100);
  }
  if (proc.exitCode === null) {
    try {
      proc.kill('SIGKILL');
    } catch {}
  }
}

async function waitFrames(browser, count = 2, maxWallMs = 10000) {
  await browser.evaluate(`new Promise((resolve) => {
    let rem = ${count};
    const deadline = performance.now() + ${maxWallMs};
    const step = () => {
      rem -= 1;
      if (rem <= 0 || performance.now() >= deadline) resolve(true);
      else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  })`);
}

async function queryGpuInfo(browser) {
  return browser.evaluate(`(() => {
    const canvas = document.querySelector('canvas');
    let renderer = 'unknown';
    let vendor = 'unknown';
    let glVersion = 'unknown';
    try {
      const testCanvas = document.createElement('canvas');
      const gl = testCanvas.getContext('webgl2') || testCanvas.getContext('webgl');
      if (gl) {
        glVersion = gl.getParameter(gl.VERSION) || 'unknown';
        const dbg = gl.getExtension('WEBGL_debug_renderer_info');
        if (dbg) {
          renderer = gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || renderer;
          vendor = gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) || vendor;
        }
      }
    } catch {}
    return {
      canvasWidth: canvas?.width ?? 0,
      canvasHeight: canvas?.height ?? 0,
      glVersion,
      vendor,
      renderer,
    };
  })()`);
}

/**
 * Compute and apply a crisp macro camera pose tightly framing the target berry cluster
 * AND the Amazing Hand fingertips, positioned slightly front-below-side so the teal palm
 * shell never occludes the pinch pocket or white conical receptacle.
 */
async function setupMacroCamera(browser, scenario, cameraAngle = 'macro') {
  return browser.evaluate(`(() => {
    const sim = window.__SIM__;
    const st = sim.getState();
    const attached = (st.berries || []).filter(b => b.state === 'attached');

    let target = null;
    let focusCenter = null;
    const scenarioName = ${JSON.stringify(scenario)};
    const camAngle = ${JSON.stringify(cameraAngle)};

    const frontOccPenalty = (b) => {
      let pen = 0;
      for (const o of attached) {
        if (o.id === b.id) continue;
        const dx = b.worldPos[0] - o.worldPos[0];
        if (dx > 0.006 && dx < 0.095) {
          const yzDist = Math.hypot(b.worldPos[1] - o.worldPos[1], b.worldPos[2] - o.worldPos[2]);
          if (yzDist < 0.036) pen += (0.036 - yzDist) * 18.0 + 0.35;
        }
      }
      return pen;
    };

    // Match FocusScenarios.ts target selection 1:1 so our macro lens ALWAYS locks
    // onto the exact berry/cluster the SO-101 arm actually interacts with!
    if (scenarioName === 'unripe_tug') {
      const greenPool = attached.filter(b => b.ripeness <= 0.38);
      const candidates = greenPool.length > 0
        ? greenPool
        : [...attached].sort((a, b) => a.ripeness - b.ripeness).slice(0, 3);
      let best = candidates[0] || null;
      let bestScore = Infinity;
      for (const b of candidates) {
        const [x, y, z] = b.worldPos;
        const score =
          frontOccPenalty(b) +
          b.ripeness * 1.8 +
          Math.max(0, x - 0.37) * 3.5 +
          Math.abs(y - 0.58) * 1.1 +
          Math.abs(z + 0.02) * 0.9 +
          x * 0.6;
        if (score < bestScore) { bestScore = score; best = b; }
      }
      target = best;
    } else if (scenarioName === 'side_poke') {
      let bestBerry = attached[0] || null;
      let bestNeighbors = bestBerry ? [bestBerry] : [];
      let bestScore = -Infinity;
      for (const b of attached) {
        const neighbors = attached.filter(o => Math.hypot(
          b.worldPos[0] - o.worldPos[0],
          b.worldPos[1] - o.worldPos[1],
          b.worldPos[2] - o.worldPos[2]
        ) <= 0.068);
        const ripeCount = neighbors.filter(m => m.ripeness >= 0.55).length;
        const unripeCount = neighbors.filter(m => m.ripeness <= 0.35).length;
        let nMinX = Infinity, nMaxX = -Infinity;
        for (const m of neighbors) {
          if (m.worldPos[0] < nMinX) nMinX = m.worldPos[0];
          if (m.worldPos[0] > nMaxX) nMaxX = m.worldPos[0];
        }
        const xSpan = neighbors.length > 1 ? (nMaxX - nMinX) : 0;
        const [x, y, z] = b.worldPos;
        const reachBonus =
          -Math.max(0, x - 0.38) * 5.0 -
          Math.abs(y - 0.58) * 1.4 -
          Math.abs(z + 0.08) * 0.5 -
          xSpan * 45.0;
        const score =
          neighbors.length * 3.2 +
          (ripeCount >= 2 ? 4.5 : ripeCount * 1.2) -
          unripeCount * 1.6 +
          reachBonus;
        if (score > bestScore) {
          bestScore = score;
          bestBerry = b;
          bestNeighbors = neighbors;
        }
      }
      target = bestBerry;
      if (bestNeighbors.length > 0) {
        let sy = 0, sz = 0, minX = Infinity;
        for (const m of bestNeighbors) {
          sy += m.worldPos[1]; sz += m.worldPos[2];
          if (m.worldPos[0] < minX) minX = m.worldPos[0];
        }
        const n = bestNeighbors.length;
        focusCenter = [minX, sy / n, sz / n];
      }
    } else {
      // gentle_pick, squish_release, hard_crush: exact selectRipeTargetBerry() match
      const ripePool = attached.filter(b => b.ripeness >= 0.72);
      const pool = ripePool.length > 0 ? ripePool : attached.filter(b => b.ripeness >= 0.55);
      const candidates = pool.length > 0 ? pool : attached;
      let best = candidates[0] || null;
      let bestScore = Infinity;
      for (const b of candidates) {
        const [x, y, z] = b.worldPos;
        const reachPenalty =
          frontOccPenalty(b) +
          Math.max(0, x - 0.355) * 3.5 +
          Math.max(0, 0.22 - x) * 2.5 +
          Math.abs(y - 0.58) * 1.2 +
          Math.abs(z + 0.02) * 0.9 +
          x * 0.75;
        if (reachPenalty < bestScore) { bestScore = reachPenalty; best = b; }
      }
      target = best;
    }

    const p = focusCenter || (target ? target.worldPos : [0.33, 0.56, -0.04]);

    // Slightly front-left-below-side 3/4 macro framing shifted slightly left in target
    // so the berry cluster + Amazing Hand fingertips sit cleanly right-of-center (100% clear
    // of the left-hand Focus Lab panel) and unobstructed by the teal palm shell.
    let camPos;
    let camTarget;
    if (camAngle === 'overhead') {
      // Top-down overhead inspection angle (~81 deg looking down onto the fruiting spur,
      // connecting twigs, starry calyxes, Cluster 1 berries, and sweeping extended index finger)
      // shifted cleanly right-of-panel (+X right of center, arm entering from left).
      camPos = [p[0] - 0.085, p[1] + 0.34, p[2] + 0.05];
      camTarget = [p[0] - 0.070, p[1] - 0.005, p[2] - 0.005];
    } else if (scenarioName === 'gentle_pick') {
      // Tight enough to inspect fingertip squish & white conical receptacle slip-off
      camPos = [p[0] - 0.19, p[1] + 0.015, p[2] + 0.25];
      camTarget = [p[0] - 0.065, p[1] - 0.015, p[2] + 0.005];
    } else if (scenarioName === 'side_poke') {
      // Angle from front-right (-Z side looking toward +Z) so the extended index fingertip
      // sweeping across Cluster 1 is 100% unobstructed by the teal palm shell!
      camPos = [p[0] - 0.14, p[1] + 0.045, p[2] - 0.215];
      camTarget = [p[0] - 0.015, p[1] - 0.008, p[2] + 0.015];
    } else if (scenarioName === 'unripe_tug') {
      // Wide enough to see the entire fruiting spur & arching cane flexing + springing back
      camPos = [p[0] - 0.22, p[1] + 0.03, p[2] + 0.30];
      camTarget = [p[0] - 0.055, p[1] - 0.015, p[2]];
    } else {
      // squish_release & hard_crush: ultra-tight macro on fingertip pads + drupelet surface
      camPos = [p[0] - 0.145, p[1] - 0.010, p[2] + 0.205];
      camTarget = [p[0] - 0.042, p[1] - 0.006, p[2]];
    }

    sim.setViewportCamera({ position: camPos, target: camTarget });

    // Snapshot initial positions & pedicel angles of all berries so we can track
    // neighbor displacement, attached berry speed (m/s), and pedicel angular velocity (rad/s)
    const initialBerryPos = {};
    const prevBerryPedicelRad = {};
    for (const b of (st.berries || [])) {
      initialBerryPos[b.id] = [...b.worldPos];
      prevBerryPedicelRad[b.id] = b.pedicelDeflectionRad || 0;
    }
    // Per-frame camera (runs inside SimEngine.captureStep right before each captured frame renders). gentle_pick
    // eases toward the catch tray as the held berry is carried (exponential smoothing per 1/30 s frame), and holds
    // perfectly still from release until the berry has landed, so its free fall can be measured in the image (V6).
    window.__QA_FOLLOW__ = scenarioName !== 'gentle_pick' || camAngle !== 'macro' ? null : () => {
      const c = window.__QA_VIDEO_CTX__;
      const s2 = sim.getState();
      const tb = (s2.hand?.heldBerryId && s2.berries.find((b) => b.id === s2.hand.heldBerryId)) || s2.berries.find((b) => b.id === c.targetBerryId);
      if (!tb) return;
      if (tb.state === 'falling') return;
      let wantPos = c.baseCamPos, wantTgt = c.baseCamTarget;
      if (tb.state === 'held' || tb.state === 'binned' || tb.state === 'dropped') {
        const bp = tb.worldPos;
        const tray = s2.binWorldPos || [0.0, 0.36, 0.16];
        const progress = Math.max(0, Math.min(1, (c.targetInitPos[0] - bp[0]) / Math.max(0.08, c.targetInitPos[0] - tray[0])));
        const L = (a, b2) => a * (1 - progress) + b2 * progress;
        wantTgt = [L(c.baseCamTarget[0], bp[0] * 0.65 + tray[0] * 0.35), L(c.baseCamTarget[1], bp[1] * 0.55 + (tray[1] + 0.04) * 0.45), L(c.baseCamTarget[2], bp[2] * 0.65 + tray[2] * 0.35)];
        wantPos = [L(c.baseCamPos[0], tray[0] - 0.12), L(c.baseCamPos[1], tray[1] + 0.24), L(c.baseCamPos[2], tray[2] + 0.34)];
        if (tb.state !== 'held') return; // landed: keep the last (still) framing
      }
      const k = 0.12;
      c.camPos = c.camPos || [...c.baseCamPos];
      c.camTgt = c.camTgt || [...c.baseCamTarget];
      for (let i = 0; i < 3; i++) { c.camPos[i] += (wantPos[i] - c.camPos[i]) * k; c.camTgt[i] += (wantTgt[i] - c.camTgt[i]) * k; }
      sim.setViewportCamera({ position: c.camPos, target: c.camTgt });
    };
    window.__QA_VIDEO_CTX__ = {
      scenario: scenarioName,
      targetBerryId: target ? target.id : null,
      targetInitPos: target ? [...target.worldPos] : [...p],
      initialBerryPos,
      baseCamPos: camPos,
      baseCamTarget: camTarget,
      prevBerryPos: { ...initialBerryPos },
      prevBerryPedicelRad,
      prevSimTimeSec: st.simTimeSec ?? null,
    };

    return {
      targetBerryId: target ? target.id : null,
      targetRipeness: target ? Number(target.ripeness.toFixed(3)) : null,
      targetWorldPos: target ? target.worldPos.map(v => Number(v.toFixed(4))) : null,
      totalBerries: (st.berries || []).length,
      camPos: camPos.map(v => Number(v.toFixed(4))),
      camTarget: camTarget.map(v => Number(v.toFixed(4))),
      cameraAngle: camAngle,
      sceneMode: st.sceneMode,
      physicsDebug: st.physicsDebug,
    };
  })()`);
}

/**
 * Fast in-page per-frame physics sampler + gentle follow-pan for gentle_pick transit/drop.
 */
async function sampleFrameMetrics(browser, scenario, captureSteps = 0) {
  return browser.evaluate(`(() => {
    const sim = window.__SIM__;
    // Capture clock: advance exactly ${captureSteps} physics steps and render this frame (camera follow first)
    if (${captureSteps} > 0 && typeof sim.captureStep === 'function' && sim.isCaptureClock && sim.isCaptureClock()) {
      sim.captureStep(${captureSteps}, () => { if (window.__QA_FOLLOW__) { try { window.__QA_FOLLOW__(); } catch (e) {} } });
    }
    const st = sim.getState();
    const ctx = window.__QA_VIDEO_CTX__ || {};
    const solids = typeof sim.getSolidColliders === 'function' ? sim.getSolidColliders() : [];
    const pads = solids.filter(c => c.role === 'finger_pad' && c.a && c.b);
    const plantPen = typeof sim.getPlantPenetrationStats === 'function'
      ? sim.getPlantPenetrationStats()
      : null;
    const leaves = plantPen || (typeof sim.getLeafPenetrationStats === 'function'
      ? sim.getLeafPenetrationStats()
      : null);

    const ptSegDist = (pt, a, b) => {
      const abx = b[0] - a[0], aby = b[1] - a[1], abz = b[2] - a[2];
      const apx = pt[0] - a[0], apy = pt[1] - a[1], apz = pt[2] - a[2];
      const ab2 = abx * abx + aby * aby + abz * abz;
      const t = ab2 > 1e-10 ? Math.max(0, Math.min(1, (apx * abx + apy * aby + apz * abz) / ab2)) : 0;
      const cx = a[0] + abx * t, cy = a[1] + aby * t, cz = a[2] + abz * t;
      return {
        dist: Math.hypot(pt[0] - cx, pt[1] - cy, pt[2] - cz),
        closest: [cx, cy, cz],
      };
    };

    const berries = st.berries || [];
    const rNominal = ${BERRY_NOMINAL_RADIUS_M};
    const heldId = st.hand?.heldBerryId || null;

    // Identify active target berry (held berry takes priority, else scenario's initial target)
    let targetBerry = (heldId && berries.find(b => b.id === heldId))
      || berries.find(b => b.id === ctx.targetBerryId)
      || null;

    let minPadSurfaceDistAnyM = 999;
    let maxPenetrationAnyM = 0;
    let worstPenBerryId = null;
    let worstPenFingerIdx = null;
    let targetMinPadDistM = 999;
    let targetMaxPenM = 0;
    let heldCentroidGapM = null;

    let maxElasticStrain = 0;
    let maxPlasticStrain = 0;
    let anySquished = false;
    let maxPedicelDeflectionRad = 0;
    let maxPullOffsetM = 0;
    let maxNeighborDispM = 0;
    let maxFrameJumpM = 0;
    let maxAttachedBerrySpeedMs = 0;
    let maxPedicelAngVelRadS = 0;
    let activeContactBerries = 0;

    const dtSim =
      ctx.prevSimTimeSec !== null && ctx.prevSimTimeSec !== undefined
        ? (st.simTimeSec - ctx.prevSimTimeSec)
        : 0;
    const validDt = dtSim >= 0.015 && dtSim <= 0.5;

    for (const b of berries) {
      const p = b.worldPos;
      if ((b.elasticStrain || 0) > maxElasticStrain) maxElasticStrain = b.elasticStrain || 0;
      if ((b.plasticStrain || 0) > maxPlasticStrain) maxPlasticStrain = b.plasticStrain || 0;
      if (b.squished) anySquished = true;
      if ((b.pedicelDeflectionRad || 0) > maxPedicelDeflectionRad) {
        maxPedicelDeflectionRad = b.pedicelDeflectionRad || 0;
      }
      if ((b.pullOffsetM || 0) > maxPullOffsetM) maxPullOffsetM = b.pullOffsetM || 0;
      if ((b.contactFingerCount || 0) > 0) activeContactBerries++;

      // Displacement from initial position (for non-target neighbor jostle measurement)
      const initP = ctx.initialBerryPos?.[b.id];
      if (initP && b.id !== ctx.targetBerryId && b.state === 'attached') {
        const dInit = Math.hypot(p[0] - initP[0], p[1] - initP[1], p[2] - initP[2]);
        if (dInit > maxNeighborDispM) maxNeighborDispM = dInit;
      }

      // Per-frame discontinuity / speed / pedicel angular velocity check (only while attached or held)
      const prevP = ctx.prevBerryPos?.[b.id];
      if (prevP && (b.state === 'attached' || b.state === 'held')) {
        const jump = Math.hypot(p[0] - prevP[0], p[1] - prevP[1], p[2] - prevP[2]);
        if (jump > maxFrameJumpM) maxFrameJumpM = jump;
        if (validDt && b.state === 'attached') {
          const speedMs = jump / dtSim;
          if (speedMs > maxAttachedBerrySpeedMs) maxAttachedBerrySpeedMs = speedMs;
        }
      }
      if (validDt && b.state === 'attached' && ctx.prevBerryPedicelRad) {
        const prevAng = ctx.prevBerryPedicelRad[b.id] ?? (b.pedicelDeflectionRad || 0);
        const angVel = Math.abs((b.pedicelDeflectionRad || 0) - prevAng) / dtSim;
        if (angVel > maxPedicelAngVelRadS) maxPedicelAngVelRadS = angVel;
      }
      if (ctx.prevBerryPos) ctx.prevBerryPos[b.id] = [p[0], p[1], p[2]];
      if (ctx.prevBerryPedicelRad) ctx.prevBerryPedicelRad[b.id] = b.pedicelDeflectionRad || 0;

      // Capsule surface distance from every finger pad to this berry
      let bMinSurf = 999;
      let bMaxPen = 0;
      const contactClosest = [];
      for (const pad of pads) {
        const { dist, closest } = ptSegDist(p, pad.a, pad.b);
        const padR = pad.radius || 0.008;
        const surfDist = dist - padR; // distance from pad outer surface to berry center
        // >0: the pad surface is inside THIS berry's own sphere (each berry's real radius, QS-6: a nominal 10.2 mm
        // counted ~2 mm of phantom depth into small unripe berries)
        const rB = b.radiusM || rNominal;
        const pen = Math.max(0, rB - surfDist);
        if (surfDist < bMinSurf) bMinSurf = surfDist;
        if (pen > bMaxPen) bMaxPen = pen;
        if (surfDist <= (b.radiusM || rNominal) + 0.006) contactClosest.push(closest);
        if (surfDist < minPadSurfaceDistAnyM) minPadSurfaceDistAnyM = surfDist;
        if (pen > maxPenetrationAnyM) {
          maxPenetrationAnyM = pen;
          worstPenBerryId = b.id;
          worstPenFingerIdx = pad.fingerIndex ?? null;
        }
      }

      if (targetBerry && b.id === targetBerry.id) {
        targetMinPadDistM = bMinSurf;
        targetMaxPenM = bMaxPen;
      }
      if (heldId && b.id === heldId) {
        if (contactClosest.length >= 2) {
          let cx = 0, cy = 0, cz = 0;
          for (const c of contactClosest) { cx += c[0]; cy += c[1]; cz += c[2]; }
          cx /= contactClosest.length; cy /= contactClosest.length; cz /= contactClosest.length;
          heldCentroidGapM = Math.hypot(p[0] - cx, p[1] - cy, p[2] - cz);
        } else if (st.hand?.graspCenterWorldPos) {
          const gc = st.hand.graspCenterWorldPos;
          heldCentroidGapM = Math.hypot(p[0] - gc[0], p[1] - gc[1], p[2] - gc[2]);
        }
      }
    }

    ctx.prevSimTimeSec = st.simTimeSec ?? null;

    const fingers = st.hand?.fingers || {};
    const avgFlex = ['index', 'middle', 'ring', 'thumb'].reduce(
      (sum, k) => sum + (fingers[k]?.flex ?? 0), 0
    ) / 4;
    const fcb = st.fingerContactFeedback || (typeof sim.getFingerContactFeedback === 'function' ? sim.getFingerContactFeedback() : null);
    const engineMaxContactDepthM = fcb?.contactDepthM ? Math.max(...fcb.contactDepthM) : 0;
    const engineAnyStained = fcb?.fingerStains ? fcb.fingerStains.some(Boolean) : false;
    const engineDebugContactCount = fcb?.debugContacts ? fcb.debugContacts.length : 0;

    return {
      simTimeSec: st.simTimeSec,
      fps: st.fps,
      focusScenarioRunning: st.focusScenarioRunning ?? null,
      doneFlag: Boolean(window.__FOCUS_DONE__),
      errFlag: window.__FOCUS_ERR__ || null,
      heldBerryId: heldId,
      targetBerryId: targetBerry?.id ?? null,
      targetState: targetBerry?.state ?? null,
      targetPos: targetBerry ? targetBerry.worldPos : null,
      targetElasticStrain: targetBerry?.elasticStrain ?? 0,
      targetPlasticStrain: targetBerry?.plasticStrain ?? 0,
      targetBruiseLevel: targetBerry?.bruiseLevel ?? 0,
      targetQuality: targetBerry?.qualityScore ?? null,
      targetSquished: Boolean(targetBerry?.squished),
      targetPedicelRad: targetBerry?.pedicelDeflectionRad ?? 0,
      targetPullOffsetM: targetBerry?.pullOffsetM ?? 0,
      targetContactFingers: targetBerry?.contactFingerCount ?? 0,
      minPadDistAnyM: minPadSurfaceDistAnyM < 100 ? minPadSurfaceDistAnyM : null,
      targetMinPadDistM: targetMinPadDistM < 100 ? targetMinPadDistM : null,
      maxPenetrationAnyM,
      targetMaxPenM,
      engineMaxContactDepthM,
      engineAnyStained,
      engineDebugContactCount,
      worstPenBerryId,
      worstPenFingerIdx,
      heldCentroidGapM,
      maxElasticStrain,
      maxPlasticStrain,
      anySquished,
      maxPedicelDeflectionRad,
      maxPullOffsetM,
      maxNeighborDispM,
      maxFrameJumpM,
      maxAttachedBerrySpeedMs,
      maxPedicelAngVelRadS,
      activeContactBerries,
      avgFingerFlex: avgFlex,
      handPreset: st.hand?.preset ?? null,
      handCompliance: st.hand?.compliance ?? null,
      totalContactForceN: st.hand?.totalContactForceN ?? 0,
      gripSqueezeForceN: st.hand?.gripSqueezeForceN ?? 0,
      caneMaxDeflectionM: st.caneMaxDeflectionM ?? 0,
      leafChecked: leaves?.checkedLeaves ?? 0,
      leafPenetratingHand: leaves?.penetratingHand ?? 0,
      leafPenetratingBin: leaves?.penetratingBin ?? 0,
      leafMaxPenM: plantPen?.maxLeafPenetrationM ?? leaves?.maxPenetrationM ?? 0,
      canePenM: plantPen?.maxCanePenetrationM ?? 0,
      calyxPenM: plantPen?.maxCalyxPenetrationM ?? 0,
      nonGraspedBerryPenM: plantPen?.maxNonGraspedBerryPenetrationM ?? 0,
      harvest: st.harvest,
    };
  })()`);
}

function runFfmpeg(args, label) {
  const res = spawnSync(FFMPEG_BIN, args, { encoding: 'utf8' });
  if (res.status !== 0) {
    throw new Error(`ffmpeg failed (${label}): ${res.stderr || res.stdout}`);
  }
}

function pickSixKeyframeIndices(frames, scenario) {
  const n = frames.length;
  if (n === 0) return [];
  if (n <= 6) {
    const out = [];
    for (let i = 0; i < 6; i++) out.push(Math.min(n - 1, Math.floor((i * n) / 6)));
    return out;
  }

  // Default 6 evenly spaced slots across the clip
  const pcts = [0.06, 0.24, 0.42, 0.60, 0.78, 0.94];
  const idxs = pcts.map((p) => Math.max(0, Math.min(n - 1, Math.round(p * (n - 1)))));

  // Snap one interior slot to the scenario's peak action frame so the contact sheet
  // ALWAYS shows the exact climax (peak squish, rupture, detach, neighbor jostle, cane flex)!
  let climaxIdx = -1;
  if (scenario === 'gentle_pick') {
    // First frame where berry detaches into 'held' (shows white receptacle emerging!)
    climaxIdx = frames.findIndex((f) => f.targetState === 'held' || f.heldBerryId !== null);
  } else if (scenario === 'side_poke') {
    let best = -1;
    frames.forEach((f, i) => {
      const s = (f.maxNeighborDispM || 0) + (f.maxPedicelDeflectionRad || 0) * 0.05;
      if (s > best) { best = s; climaxIdx = i; }
    });
  } else if (scenario === 'squish_release') {
    let best = -1;
    frames.forEach((f, i) => {
      if ((f.maxElasticStrain || 0) > best) { best = f.maxElasticStrain; climaxIdx = i; }
    });
  } else if (scenario === 'hard_crush') {
    climaxIdx = frames.findIndex((f) => f.anySquished);
    if (climaxIdx < 0) {
      let best = -1;
      frames.forEach((f, i) => {
        if ((f.maxPlasticStrain || 0) > best) { best = f.maxPlasticStrain; climaxIdx = i; }
      });
    }
  } else if (scenario === 'unripe_tug') {
    let best = -1;
    frames.forEach((f, i) => {
      if ((f.caneMaxDeflectionM || 0) > best) { best = f.caneMaxDeflectionM; climaxIdx = i; }
    });
  }

  if (climaxIdx > 0 && climaxIdx < n - 1) {
    // Replace the nearest interior slot (indices 1..4) so ordering stays strictly monotonic
    let nearestSlot = 2;
    let nearestDist = Infinity;
    for (let s = 1; s <= 4; s++) {
      const d = Math.abs(idxs[s] - climaxIdx);
      if (d < nearestDist) { nearestDist = d; nearestSlot = s; }
    }
    idxs[nearestSlot] = climaxIdx;
    idxs.sort((a, b) => a - b);
  }
  return idxs;
}

function summarizeScenario(scenario, debugOn, frames, setupInfo, errDelta, wallDurationSec) {
  const safeMax = (fn) => frames.reduce((m, f) => Math.max(m, fn(f) ?? 0), 0);
  const safeMin = (fn) => {
    let m = Infinity;
    for (const f of frames) {
      const v = fn(f);
      if (v !== null && v !== undefined && Number.isFinite(v) && v < m) m = v;
    }
    return Number.isFinite(m) ? m : null;
  };

  // Analyze held continuity & unexpected drops
  let everHeld = false;
  let heldFrameCount = 0;
  let unexpectedDropCount = 0;
  let maxHeldCentroidGapM = 0;
  let prevState = null;
  const stateTransitions = [];

  for (const f of frames) {
    const st = f.targetState;
    if (st && st !== prevState) {
      stateTransitions.push({ simTimeSec: round(f.simTimeSec, 2), state: st });
      if (
        prevState === 'held' &&
        (st === 'falling' || st === 'dropped') &&
        f.handPreset !== 'open' &&
        (f.avgFingerFlex ?? 0) >= 0.45
      ) {
        unexpectedDropCount++;
      }
      prevState = st;
    }
    if (f.heldBerryId || st === 'held') {
      everHeld = true;
      heldFrameCount++;
      if (f.heldCentroidGapM !== null && f.heldCentroidGapM > maxHeldCentroidGapM) {
        maxHeldCentroidGapM = f.heldCentroidGapM;
      }
    }
  }

  let worstPenFrame = null;
  for (const f of frames) {
    if (!worstPenFrame || f.maxPenetrationAnyM > worstPenFrame.maxPenetrationAnyM) {
      worstPenFrame = f;
    }
  }

  const last = frames[frames.length - 1] || {};
  const first = frames[0] || {};
  const avgFps =
    frames.length > 0
      ? frames.reduce((s, f) => s + (f.fps || 0), 0) / frames.length
      : 0;

  return {
    scenario,
    debugOverlay: debugOn,
    framesCaptured: frames.length,
    wallDurationSec: round(wallDurationSec, 2),
    simDurationSec: round((last.simTimeSec ?? 0) - (first.simTimeSec ?? 0), 2),
    avgSimFps: round(avgFps, 1),
    setup: setupInfo,
    scenarioError: frames.find((f) => f.errFlag)?.errFlag || null,
    metrics: {
      minPadDistAnyM: round(safeMin((f) => f.minPadDistAnyM), 4),
      targetMinPadDistM: round(safeMin((f) => f.targetMinPadDistM), 4),
      maxPenetrationIntoBerryM: round(safeMax((f) => f.maxPenetrationAnyM), 4),
      maxPenetrationIntoTargetM: round(safeMax((f) => f.targetMaxPenM), 4),
      peakEngineContactDepthM: round(safeMax((f) => f.engineMaxContactDepthM), 4),
      anyFingerStained: frames.some((f) => f.engineAnyStained),
      peakDebugContactArrows: safeMax((f) => f.engineDebugContactCount),
      worstPenetrationContext: worstPenFrame
        ? {
            simTimeSec: round(worstPenFrame.simTimeSec, 2),
            berryId: worstPenFrame.worstPenBerryId,
            fingerIndex: worstPenFrame.worstPenFingerIdx,
            penetrationM: round(worstPenFrame.maxPenetrationAnyM, 4),
          }
        : null,
      peakElasticStrain: round(safeMax((f) => f.maxElasticStrain), 4),
      finalTargetElasticStrain: round(last.targetElasticStrain ?? 0, 4),
      peakPlasticStrain: round(safeMax((f) => f.maxPlasticStrain), 4),
      finalTargetPlasticStrain: round(last.targetPlasticStrain ?? 0, 4),
      squished: frames.some((f) => f.anySquished),
      peakPedicelDeflectionRad: round(safeMax((f) => f.maxPedicelDeflectionRad), 4),
      peakPullOffsetM: round(safeMax((f) => f.maxPullOffsetM), 4),
      peakNeighborDisplacementM: round(safeMax((f) => f.maxNeighborDispM), 4),
      peakCaneDeflectionM: round(safeMax((f) => f.caneMaxDeflectionM), 4),
      peakContactForceN: round(safeMax((f) => f.totalContactForceN), 3),
      peakSqueezeForceN: round(safeMax((f) => f.gripSqueezeForceN), 3),
      maxFrameJumpM: round(safeMax((f) => f.maxFrameJumpM), 4),
      peakBerrySpeedMs: round(safeMax((f) => f.maxAttachedBerrySpeedMs), 4),
      peakPedicelAngVelRadS: round(safeMax((f) => f.maxPedicelAngVelRadS), 4),
      heldContinuity: {
        everHeld,
        heldFrameCount,
        unexpectedDropCount,
        maxHeldCentroidGapM: round(maxHeldCentroidGapM, 4),
        stateTransitions,
      },
      leafClipping: {
        checkedLeaves: last.leafChecked ?? 0,
        peakPenetratingHand: safeMax((f) => f.leafPenetratingHand),
        peakPenetratingBin: safeMax((f) => f.leafPenetratingBin),
        peakLeafPenetrationM: round(safeMax((f) => f.leafMaxPenM), 4),
      },
      plantPenetration: {
        maxCanePenetrationM: round(safeMax((f) => f.canePenM), 4),
        maxCalyxPenetrationM: round(safeMax((f) => f.calyxPenM), 4),
        maxNonGraspedBerryPenetrationM: round(safeMax((f) => f.nonGraspedBerryPenM), 4),
        maxLeafPenetrationM: round(safeMax((f) => f.leafMaxPenM), 4),
      },
      maxCanePenetrationM: round(safeMax((f) => f.canePenM), 4),
      maxCalyxPenetrationM: round(safeMax((f) => f.calyxPenM), 4),
      maxNonGraspedBerryPenetrationM: round(safeMax((f) => f.nonGraspedBerryPenM), 4),
      finalTargetState: last.targetState ?? null,
      finalTargetQuality: last.targetQuality ?? null,
      finalHarvest: last.harvest ?? null,
    },
    errors: errDelta,
  };
}

async function recordSingleScenario(
  browser,
  { scenario, debugOn, cameraAngle = 'macro', iter, fps, outdir, maxSec }
) {
  const angleSuffix = cameraAngle !== 'macro' ? `_${cameraAngle}` : '';
  const tag = `${scenario}${angleSuffix}${debugOn ? '_debug' : ''}`;
  const stem = `iter_${iter}_${tag}`;
  const mp4Path = path.join(outdir, `${stem}.mp4`);
  const sheetPath = path.join(outdir, `${stem}_sheet.jpg`);
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), `qa_phys_${stem}_`));

  const errBefore = {
    consoleErrors: browser.consoleMessages.filter((m) => m.type === 'error').length,
    pageErrors: browser.pageErrors.length,
    webglErrors: browser.webglErrors.length,
    networkFailures: browser.networkFailures.length,
  };

  try {
    console.log(
      `\n[video] === Recording ${stem} (angle=${cameraAngle}, debug=${debugOn ? 'ON' : 'OFF'}) ===`
    );

    // 1. Clean Focus Lab reset + debug overlay toggle
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      if (typeof sim.setSceneMode === 'function' && sim.getState().sceneMode !== 'focus') {
        sim.setSceneMode('focus');
      }
      sim.resetSim();
      if (typeof sim.setPhysicsDebug === 'function') {
        sim.setPhysicsDebug(${debugOn ? 'true' : 'false'});
      }
      window.__FOCUS_DONE__ = false;
      window.__FOCUS_ERR__ = null;
    })()`);
    await waitFrames(browser, 8, 8000);
    await sleep(260);

    // 2. Crisp close-up macro or overhead camera framing
    const setupInfo = await setupMacroCamera(browser, scenario, cameraAngle);
    await waitFrames(browser, 3, 6000);

    console.log(
      `[video] Target=${setupInfo.targetBerryId} (ripeness=${setupInfo.targetRipeness}, berries=${setupInfo.totalBerries}) cam=${JSON.stringify(setupInfo.camPos)}`
    );

    const frames = [];
    let frameIdx = 0;

    // Capture clock on: from here on physics advances ONLY through captureStep (2 steps per captured frame), so
    // every frame is a distinct sim state exactly 1/30 s after the previous one (QS-1 / V1: the old ~10 Hz wall-clock
    // screenshots held each state for 3 video frames). The scenario's own sim-time waits keep running in the page.
    const clockOn = await browser.evaluate(
      `(() => { const s = window.__SIM__; if (typeof s.setCaptureClock !== 'function') return false; s.setCaptureClock(true); return s.isCaptureClock(); })()`
    );
    if (!clockOn) console.warn('[video] WARNING: no SimEngine capture clock: falling back to wall-clock captures');
    const framePeriodMs = Math.round(1000 / CAPTURE_FPS);

    const captureOneFrame = async () => {
      const t0 = Date.now();
      // Step + render in the evaluate, THEN the screenshot of exactly that frame
      const metrics = await sampleFrameMetrics(browser, scenario, clockOn ? CAPTURE_STEPS : 0);
      const shot = await browser.cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 92 });
      const frameFile = path.join(tmpDir, `frame_${String(frameIdx).padStart(4, '0')}.jpg`);
      fs.writeFileSync(frameFile, Buffer.from(shot.data, 'base64'));
      frames.push({ frameIdx, ...metrics });
      frameIdx++;
      const elapsed = Date.now() - t0;
      if (!clockOn && elapsed < framePeriodMs) {
        await sleep(framePeriodMs - elapsed);
      }
      return metrics;
    };

    const startWall = Date.now();
    let simStart = null;

    // 3. Brief 4-frame pre-roll showing untouched cluster + open hand
    for (let i = 0; i < 4; i++) {
      await captureOneFrame();
    }

    // 4. Trigger Focus Lab scenario asynchronously inside page
    await browser.evaluate(`(() => {
      window.__FOCUS_DONE__ = false;
      window.__FOCUS_ERR__ = null;
      const p = window.__SIM__.runFocusScenario(${JSON.stringify(scenario)});
      Promise.resolve(p)
        .then(() => { window.__FOCUS_DONE__ = true; })
        .catch((err) => {
          window.__FOCUS_ERR__ = err?.message || String(err);
          window.__FOCUS_DONE__ = true;
        });
    })()`);

    // 5. Continuous capture loop until the scenario completes (+0.67 s post-roll) or maxSec of SIM time
    let postRollRemaining = -1;
    const wallLimitMs = maxSec * 1000 * (clockOn ? 8 : 1);
    while (Date.now() - startWall < wallLimitMs) {
      const m = await captureOneFrame();
      if (simStart === null) simStart = m.simTimeSec;
      if (clockOn && m.simTimeSec - simStart > maxSec) break;
      if (postRollRemaining < 0 && m.doneFlag) {
        postRollRemaining = 20; // ~0.67 s settle/rebound/drop post-roll
      } else if (postRollRemaining > 0) {
        postRollRemaining--;
        if (postRollRemaining === 0) break;
      }
    }
    await browser.evaluate(`(() => { const s = window.__SIM__; s.setCaptureClock?.(false); return true; })()`);

    const wallDurationSec = (Date.now() - startWall) / 1000;

    // 6. Encode true 1.00x real-time H.264 MP4 (sim clock burned in) from the capture-clock frames
    const capture = captureStats(frames);
    capture.captureClock = Boolean(clockOn);
    const enc = encodeTrueSpeedMp4({
      tmpDir,
      outPath: mp4Path,
      label: `${stem}`,
      frames: frames.map((f) => ({ simTimeSec: f.simTimeSec, file: path.join(tmpDir, `frame_${String(f.frameIdx).padStart(4, '0')}.jpg`) })),
    });
    const mp4DurationSec = enc.durationSec;

    // 7. Build 2x3 macro keyframe contact sheet
    const keyIdxs = pickSixKeyframeIndices(frames, scenario);
    const keyDir = path.join(tmpDir, 'keys');
    fs.mkdirSync(keyDir, { recursive: true });
    keyIdxs.forEach((fIdx, slot) => {
      const src = path.join(tmpDir, `frame_${String(fIdx).padStart(4, '0')}.jpg`);
      const dst = path.join(keyDir, `key_${String(slot + 1).padStart(2, '0')}.jpg`);
      fs.copyFileSync(src, dst);
    });
    runFfmpeg(
      [
        '-y',
        '-i',
        path.join(keyDir, 'key_%02d.jpg'),
        '-vf',
        'scale=640:360,tile=3x2:padding=4:margin=4:color=0x11161c',
        '-frames:v',
        '1',
        '-q:v',
        '3',
        sheetPath,
      ],
      `${stem}_sheet.jpg`
    );

    const errDelta = {
      consoleErrors:
        browser.consoleMessages.filter((m) => m.type === 'error').length - errBefore.consoleErrors,
      pageErrors: browser.pageErrors.length - errBefore.pageErrors,
      webglErrors: browser.webglErrors.length - errBefore.webglErrors,
      networkFailures: browser.networkFailures.length - errBefore.networkFailures,
    };

    const summary = summarizeScenario(scenario, debugOn, frames, setupInfo, errDelta, wallDurationSec);
    summary.cameraAngle = cameraAngle;
    summary.mp4DurationSec = mp4DurationSec !== null ? round(mp4DurationSec, 3) : null;
    summary.realtimeRatio =
      mp4DurationSec !== null && summary.simDurationSec > 0
        ? round(mp4DurationSec / summary.simDurationSec, 3)
        : null;
    summary.realtimeDriftSec =
      mp4DurationSec !== null ? round(Math.abs(mp4DurationSec - summary.simDurationSec), 3) : null;
    summary.mp4Path = mp4Path;
    summary.sheetPath = sheetPath;
    summary.keyframeIndices = keyIdxs;
    summary.capture = capture;
    // True-speed (clip = sim span + one 1/30 s frame) and no slideshow (distinct sim states per second)
    summary.trueSpeedOk = mp4DurationSec !== null && Math.abs(mp4DurationSec - (enc.spanSec + 1 / CAPTURE_FPS)) <= 0.5 / CAPTURE_FPS + 0.005;
    summary.captureRateOk = capture.distinctHz >= 25;

    const mm = summary.metrics;
    console.log(
      `[video] Done ${stem}: ${frames.length} frames, ${capture.distinctHz} distinct/s (sim=${summary.simDurationSec}s, mp4=${summary.mp4DurationSec}s, ratio=${summary.realtimeRatio}x, trueSpeed=${summary.trueSpeedOk}) | ` +
        `maxPen=${mm.maxPenetrationIntoBerryM}m | canePen=${mm.maxCanePenetrationM}m | calyxPen=${mm.maxCalyxPenetrationM}m | ngBerryPen=${mm.maxNonGraspedBerryPenetrationM}m | ` +
        `elastic=${mm.peakElasticStrain} | plastic=${mm.peakPlasticStrain} | squish=${mm.squished} | pedicel=${mm.peakPedicelDeflectionRad}rad | ` +
        `berrySpd=${mm.peakBerrySpeedMs}m/s | pedVel=${mm.peakPedicelAngVelRadS}rad/s | pull=${mm.peakPullOffsetM}m | ` +
        `neighDisp=${mm.peakNeighborDisplacementM}m | drops=${mm.heldContinuity.unexpectedDropCount} | ` +
        `leafClip=${mm.leafClipping.peakPenetratingHand}/${mm.leafClipping.checkedLeaves}`
    );

    return summary;
  } finally {
    await browser.evaluate(`(() => { const s = window.__SIM__; s.setCaptureClock?.(false); return true; })()`).catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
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
    process.exit(0);
  }
  if (opts.unknown) {
    console.error(`[video] Unknown flag(s): ${opts.unknown.join(' ')} (see --help)`);
    process.exit(2);
  }
  // Default: a fresh private temp folder per run
  if (!opts.outdir) opts.outdir = fs.mkdtempSync(path.join(os.tmpdir(), `physics_videos_iter${opts.iter}_`));
  fs.mkdirSync(opts.outdir, { recursive: true });
  console.log(`[video] Output folder: ${opts.outdir}`);

  const baseUrl = opts.url || `http://127.0.0.1:${opts.port}`;
  const focusUrl = baseUrl.includes('?') ? `${baseUrl}&mode=focus` : `${baseUrl}/?mode=focus`;

  let vite = null;
  let browser = null;

  try {
    if (!opts.url) {
      console.log(`[video] Starting isolated Vite dev server on port ${opts.port}...`);
      vite = startViteServer(opts.port);
      await waitForHttp(baseUrl, 30000);
    }

    // Default CDP port = Vite port + 4200 (5241 -> 9441), matching the per-runner port assignments (QS-5)
    const cdpPort = opts.cdpPort ?? opts.port + 4200;
    console.log(`[video] Launching headless Chromium (${VIEWPORT.width}x${VIEWPORT.height}) -> ${focusUrl}`);
    browser = await launchHeadlessBrowser({
      width: VIEWPORT.width,
      height: VIEWPORT.height,
      port: cdpPort,
    });

    await browser.navigate(focusUrl);
    await browser.waitForCondition(
      `Boolean(window.__SIM__ && window.__SIM__.getState && window.__SIM__.getState().physicsReady)`,
      35000
    );
    await waitFrames(browser, 4, 8000);
    // Clips show the 3D view only (no HUD / Focus panel / selected-berry card over the action, V2)
    await browser.evaluate(`(() => {
      if (!document.getElementById('qa-hide-hud')) {
        const st = document.createElement('style');
        st.id = 'qa-hide-hud';
        st.textContent = '.sim-app-root > :not(.sim-viewport) { display: none !important; }';
        document.head.appendChild(st);
      }
      return true;
    })()`);

    const gpu = await queryGpuInfo(browser);
    const hasFocusApi = await browser.evaluate(
      `Boolean(typeof window.__SIM__.runFocusScenario === 'function' && typeof window.__SIM__.setSceneMode === 'function')`
    );
    console.log(
      `[video] GPU backend=${browser.gpuBackend} | renderer="${gpu.renderer}" | focusAPI=${hasFocusApi}`
    );
    if (!hasFocusApi) {
      throw new Error('window.__SIM__.runFocusScenario / setSceneMode missing — Focus Lab build not ready');
    }

    // Build scenario run queue
    const runs = [];
    if (opts.scenario === 'all') {
      for (const s of ALL_SCENARIOS) {
        runs.push({ scenario: s, debugOn: Boolean(opts.debug), cameraAngle: 'macro' });
        if (s === 'side_poke') {
          // Dedicated top-down overhead angle to audit branch/twig/calyx/berry non-penetration
          runs.push({ scenario: s, debugOn: Boolean(opts.debug), cameraAngle: 'overhead' });
        }
      }
      if (!opts.debug) {
        // Always include one PhysicsDebug clip to inspect exact collider hulls + contact force vectors
        runs.push({ scenario: 'gentle_pick', debugOn: true, cameraAngle: 'macro' });
      }
    } else {
      runs.push({ scenario: opts.scenario, debugOn: Boolean(opts.debug), cameraAngle: 'macro' });
      if (opts.scenario === 'side_poke') {
        runs.push({ scenario: opts.scenario, debugOn: Boolean(opts.debug), cameraAngle: 'overhead' });
      }
    }

    const results = [];
    for (const r of runs) {
      const summary = await recordSingleScenario(browser, {
        scenario: r.scenario,
        debugOn: r.debugOn,
        cameraAngle: r.cameraAngle,
        iter: opts.iter,
        fps: opts.fps,
        outdir: opts.outdir,
        maxSec: opts.maxSec,
      });
      results.push(summary);
    }

    const report = {
      generatedAt: new Date().toISOString(),
      iter: opts.iter,
      fps: opts.fps,
      viewport: VIEWPORT,
      gpuBackend: browser.gpuBackend,
      gpu,
      totalErrors: {
        consoleErrors: browser.consoleMessages.filter((m) => m.type === 'error').length,
        pageErrors: browser.pageErrors.length,
        webglErrors: browser.webglErrors.length,
        networkFailures: browser.networkFailures.length,
      },
      consoleErrorSamples: browser.consoleMessages
        .filter((m) => m.type === 'error')
        .slice(0, 10),
      pageErrorSamples: browser.pageErrors.slice(0, 10),
      webglErrorSamples: browser.webglErrors.slice(0, 10),
      results,
    };

    const reportPath = path.join(opts.outdir, `iter_${opts.iter}_metrics.json`);
    fs.writeFileSync(reportPath, JSON.stringify(report, null, 2));
    console.log(`\n[video] Saved metrics report -> ${reportPath}`);
    console.log(`[video] Total errors: ${JSON.stringify(report.totalErrors)}`);

    if (
      report.totalErrors.pageErrors > 0 ||
      report.totalErrors.webglErrors > 0 ||
      report.results.some((r) => r.scenarioError || !r.trueSpeedOk || !r.captureRateOk)
    ) {
      process.exitCode = 1;
    }
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
    if (vite) {
      await stopProcess(vite.proc);
    }
  }
}

main().catch((err) => {
  console.error('[video] FATAL:', err);
  process.exit(1);
});
