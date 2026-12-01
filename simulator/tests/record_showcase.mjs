#!/usr/bin/env node
/**
 * Reusable GPU Visual Showcase Recorder for Raspberry Harvest Simulator
 *
 * Captures 4 expressive, true-1.00x 30 fps GPU-rendered showcase clips (1280x720, full Post-FX,
 * zero HUD clutter) and encodes README-ready MP4s, inline-playable GIFs, hero JPG posters,
 * and 4x3 visual QA contact sheets:
 *   1. hand-play-and-flex     - Macro sunlit cluster: playful finger poke, cane-flexing tug & rebound, ripe pick
 *   2. wind-simulation        - Lush sunlit hedgerow: calm -> breeze -> rolling gust waves -> elastic rebound
 *   3. field-and-engine       - Wide cinematic orbit across multi-row farm + AgriPup-Q12 quadruped walk & harvest
 *   4. rover-and-bin-harvest  - LeRover-4WD rolling in, picking & dropping berries into cushioned harvest bin
 *
 * Usage:
 *   node tests/record_showcase.mjs [--clip all|<name>]
 *     [--sim-dir <path-to-simulator>] [--outdir <dir>] [--preview-dir <dir>]
 *     [--port 5398] [--cdp-port 9598]
 */

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_SIM_DIR = path.resolve(__dirname, '..');
const DEFAULT_OUT_DIR = path.join(DEFAULT_SIM_DIR, 'media');
const FFMPEG_BIN = process.env.FFMPEG_BIN || 'ffmpeg';
const FFPROBE_BIN = process.env.FFPROBE_BIN || 'ffprobe';
const VIEWPORT = { width: 1280, height: 720 };
const VIDEO_FPS = 30;
const CAPTURE_STEPS = 2; // 2 x 1/60s = exact 1/30s sim per captured frame (true 1.00x)

const ALL_CLIPS = [
  'hand-play-and-flex',
  'wind-simulation',
  'field-and-engine',
  'rover-and-bin-harvest',
];

const FONT_CANDIDATES = [
  '/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf',
  '/usr/share/fonts/TTF/DejaVuSansMono.ttf',
  '/usr/share/fonts/liberation/LiberationMono-Bold.ttf',
  '/usr/share/fonts/noto/NotoSansMono-Regular.ttf',
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const round = (n, d = 3) => (Number.isFinite(Number(n)) ? Number(Number(n).toFixed(d)) : null);

function parseArgs(argv) {
  const opts = {
    clip: 'all',
    simDir: process.env.SIM_DIR || DEFAULT_SIM_DIR,
    outdir: process.env.SHOWCASE_OUTDIR || DEFAULT_OUT_DIR,
    previewDir: process.env.SHOWCASE_PREVIEW_DIR || null,
    port: Number(process.env.SIM_PORT || 5398),
    cdpPort: Number(process.env.CDP_PORT || 9598),
    help: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const v = argv[i + 1];
    if (k === '--clip' && v) { opts.clip = v; i++; }
    else if (k === '--sim-dir' && v) { opts.simDir = v; i++; }
    else if (k === '--outdir' && v) { opts.outdir = v; i++; }
    else if (k === '--preview-dir' && v) { opts.previewDir = v; i++; }
    else if (k === '--port' && v) { opts.port = Number(v); i++; }
    else if (k === '--cdp-port' && v) { opts.cdpPort = Number(v); i++; }
    else if (k === '-h' || k === '--help') { opts.help = true; }
    else { throw new Error(`Unknown flag: ${k}`); }
  }
  if (!opts.help && opts.clip !== 'all' && !ALL_CLIPS.includes(opts.clip)) {
    throw new Error(`Invalid --clip "${opts.clip}". Expected: all, ${ALL_CLIPS.join(', ')}`);
  }
  return opts;
}

async function waitForHttp(url, timeoutMs = 30000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return true;
    } catch {}
    await sleep(200);
  }
  throw new Error(`Timed out waiting for Vite server at ${url}`);
}

function startViteServer(simDir, port) {
  const proc = spawn(
    process.execPath,
    [path.join(simDir, 'proxy', 'vite-frozen.mjs'), '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: simDir,
      stdio: ['ignore', 'pipe', 'pipe'],
      env: { ...process.env, FORCE_COLOR: '0' },
    },
  );
  const logs = [];
  proc.stdout.on('data', (d) => logs.push(d.toString()));
  proc.stderr.on('data', (d) => logs.push(d.toString()));
  return { proc, logs };
}

async function stopProcess(proc) {
  if (!proc || proc.exitCode !== null || proc.killed) return;
  try { proc.kill('SIGTERM'); } catch {}
  const start = Date.now();
  while (proc.exitCode === null && Date.now() - start < 2000) await sleep(100);
  if (proc.exitCode === null) {
    try { proc.kill('SIGKILL'); } catch {}
  }
}

function runFfmpeg(args, label) {
  const res = spawnSync(FFMPEG_BIN, args, { encoding: 'utf8' });
  if (res.status !== 0) {
    throw new Error(`ffmpeg failed (${label}): ${res.stderr || res.stdout}`);
  }
}

function probeVideo(filePath) {
  const res = spawnSync(
    FFPROBE_BIN,
    ['-v', 'error', '-show_entries', 'format=duration,size:stream=width,height,r_frame_rate,codec_name,pix_fmt', '-of', 'json', filePath],
    { encoding: 'utf8' },
  );
  if (res.status !== 0) return null;
  try {
    const j = JSON.parse(res.stdout);
    return {
      durationSec: Number.parseFloat(j.format?.duration || '0'),
      sizeBytes: Number.parseInt(j.format?.size || '0', 10),
      width: j.streams?.[0]?.width ?? null,
      height: j.streams?.[0]?.height ?? null,
      fps: j.streams?.[0]?.r_frame_rate ?? null,
      codec: j.streams?.[0]?.codec_name ?? null,
      pixFmt: j.streams?.[0]?.pix_fmt ?? null,
    };
  } catch {
    return null;
  }
}

function captureStats(frames) {
  if (!frames || frames.length < 2) {
    return { captures: frames ? frames.length : 0, distinct: 0, spanSec: 0, distinctHz: 0, maxGapSec: 0 };
  }
  const t0 = frames[0].simTimeSec;
  const span = frames[frames.length - 1].simTimeSec - t0;
  let distinct = 1;
  let maxGap = 0;
  for (let i = 1; i < frames.length; i++) {
    const dt = frames[i].simTimeSec - frames[i - 1].simTimeSec;
    if (dt > 1e-6) distinct++;
    if (dt > maxGap) maxGap = dt;
  }
  return {
    captures: frames.length,
    distinct,
    spanSec: round(span, 4),
    distinctHz: span > 0 ? round((distinct - 1) / span, 2) : 0,
    maxGapSec: round(maxGap, 4),
  };
}

/**
 * Encodes clean full-bleed true-1.00x MP4 + compact GitHub-ready animated GIF + hero JPG poster
 * + 4x3 (12-frame) Visual QA contact sheet with per-tile sim timestamps.
 */
function encodeShowcaseBundle({
  name,
  frames,
  tmpDir,
  outdir,
  previewDir = null,
  heroFrameIdx,
  mp4Width = 960,
  mp4MaxBytes = 3.8 * 1024 * 1024,
  gifMaxBytes = 4.6 * 1024 * 1024,
}) {
  const t0 = frames[0].simTimeSec;
  const span = Math.max(0, frames[frames.length - 1].simTimeSec - t0);
  const nOut = Math.max(1, Math.round(span * VIDEO_FPS) + 1);
  const seqDir = fs.mkdtempSync(path.join(tmpDir, 'cfr_'));

  let j = 0;
  for (let k = 0; k < nOut; k++) {
    const t = t0 + k / VIDEO_FPS;
    while (j + 1 < frames.length && frames[j + 1].simTimeSec <= t + 1e-6) j++;
    fs.symlinkSync(frames[j].file, path.join(seqDir, `seq_${String(k).padStart(5, '0')}.jpg`));
  }

  const mp4Path = path.join(outdir, `${name}.mp4`);
  const gifPath = path.join(outdir, `${name}.gif`);
  const webpPath = path.join(outdir, `${name}.webp`);
  const posterPath = path.join(outdir, `${name}.jpg`);
  const sheetPath = path.join(outdir, `${name}_sheet.jpg`);
  const previewPosterPath = previewDir ? path.join(previewDir, `${name}_poster.jpg`) : null;
  const previewSheetPath = previewDir ? path.join(previewDir, `${name}_sheet.jpg`) : null;

  // 1. High-quality H.264 MP4 (960x540 crisp 16:9, strict TV-range yuv420p, faststart, adaptive CRF <= 3.8 MB)
  let mp4Info = null;
  for (const [w, crf] of [[mp4Width, 24], [mp4Width, 27], [mp4Width, 29], [854, 29], [854, 31]]) {
    runFfmpeg(
      [
        '-y', '-loglevel', 'error',
        '-framerate', String(VIDEO_FPS),
        '-i', path.join(seqDir, 'seq_%05d.jpg'),
        '-vf', `scale=${w}:-2:flags=lanczos:in_range=full:out_range=tv,format=yuv420p`,
        '-r', String(VIDEO_FPS),
        '-c:v', 'libx264',
        '-preset', 'slow',
        '-pix_fmt', 'yuv420p',
        '-color_range', 'tv',
        '-crf', String(crf),
        '-movflags', '+faststart',
        mp4Path,
      ],
      `${name}.mp4 (${w}w crf=${crf})`,
    );
    mp4Info = probeVideo(mp4Path);
    if (mp4Info && mp4Info.sizeBytes <= mp4MaxBytes) break;
  }

  // 1b. Crisp 24-bit 640px 15 fps animated WebP (auto-plays natively in GitHub Markdown at half GIF size!)
  runFfmpeg(
    [
      '-y', '-loglevel', 'error',
      '-i', mp4Path,
      '-vf', 'fps=15,scale=640:-2:flags=lanczos',
      '-c:v', 'libwebp_anim',
      '-lossless', '0',
      '-q:v', '72',
      '-compression_level', '4',
      '-loop', '0',
      webpPath,
    ],
    `${name}.webp`,
  );
  const webpSize = fs.statSync(webpPath).size;

  // 2. Smooth compact GitHub-ready animated GIF (2-pass palettegen/paletteuse, adaptive ladder targeting 2.0-4.6 MB)
  const palettePath = path.join(tmpDir, `${name}_palette.png`);
  const makeGif = (w, fps, maxColors, bayerScale) => {
    runFfmpeg(
      [
        '-y', '-loglevel', 'error',
        '-i', mp4Path,
        '-vf', `fps=${fps},scale=${w}:-1:flags=lanczos,palettegen=max_colors=${maxColors}:stats_mode=diff`,
        palettePath,
      ],
      `${name} palettegen`,
    );
    runFfmpeg(
      [
        '-y', '-loglevel', 'error',
        '-i', mp4Path,
        '-i', palettePath,
        '-lavfi', `fps=${fps},scale=${w}:-1:flags=lanczos [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=${bayerScale}:diff_mode=rectangle`,
        '-loop', '0',
        gifPath,
      ],
      `${name}.gif (${w}w ${fps}fps ${maxColors}c)`,
    );
    return fs.statSync(gifPath).size;
  };

  let gifSize = 0;
  let gifConfig = null;
  const gifLadder = [
    [560, 14, 160, 4],
    [520, 12, 128, 4],
    [480, 12, 112, 5],
    [440, 10, 96, 5],
    [400, 10, 80, 5],
  ];
  for (const [w, fps, colors, bayer] of gifLadder) {
    gifSize = makeGif(w, fps, colors, bayer);
    gifConfig = { width: w, fps, maxColors: colors };
    if (gifSize <= gifMaxBytes) break;
  }

  // 3. Crisp full-res 1280x720 hero poster JPG
  const clampedHero = Math.max(0, Math.min(frames.length - 1, heroFrameIdx));
  runFfmpeg(
    ['-y', '-loglevel', 'error', '-i', frames[clampedHero].file, '-q:v', '2', posterPath],
    `${name}.jpg`,
  );
  if (previewPosterPath) fs.copyFileSync(posterPath, previewPosterPath);

  // 4. 4x3 (12-frame) Visual QA contact sheet with per-tile sim time overlay
  const font = FONT_CANDIDATES.find((f) => fs.existsSync(f));
  const tileDir = path.join(tmpDir, 'tiles');
  fs.mkdirSync(tileDir, { recursive: true });
  const tileIndices = [];
  for (let i = 0; i < 12; i++) {
    const frac = i / 11;
    const idx = Math.max(0, Math.min(frames.length - 1, Math.round(frac * (frames.length - 1))));
    tileIndices.push(idx);
    const f = frames[idx];
    const relSec = (f.simTimeSec - t0).toFixed(2);
    const labelText = `#${i + 1}  t=${relSec}s${f.tag ? '  ' + f.tag : ''}`
      .replace(/\\/g, '\\\\')
      .replace(/:/g, '\\:')
      .replace(/'/g, '\u2019');
    const dstTile = path.join(tileDir, `tile_${String(i + 1).padStart(2, '0')}.jpg`);
    const vf = font
      ? `scale=480:270:flags=lanczos,drawtext=fontfile=${font}:text='${labelText}':x=8:y=h-24:fontsize=14:fontcolor=white:box=1:boxcolor=black@0.62:boxborderw=4`
      : 'scale=480:270:flags=lanczos';
    runFfmpeg(['-y', '-loglevel', 'error', '-i', f.file, '-vf', vf, '-q:v', '3', dstTile], `${name} tile ${i + 1}`);
  }
  runFfmpeg(
    [
      '-y', '-loglevel', 'error',
      '-i', path.join(tileDir, 'tile_%02d.jpg'),
      '-vf', 'tile=4x3:padding=4:margin=4:color=0x0f1419',
      '-frames:v', '1',
      '-q:v', '2',
      sheetPath,
    ],
    `${name}_sheet.jpg`,
  );
  if (previewSheetPath) fs.copyFileSync(sheetPath, previewSheetPath);

  fs.rmSync(seqDir, { recursive: true, force: true });

  return {
    mp4Path,
    gifPath,
    webpPath,
    posterPath,
    sheetPath,
    ...(previewPosterPath ? { previewPosterPath } : {}),
    ...(previewSheetPath ? { previewSheetPath } : {}),
    mp4: mp4Info,
    gifSizeBytes: gifSize,
    gifConfig,
    webpSizeBytes: webpSize,
    posterSizeBytes: fs.statSync(posterPath).size,
    sheetSizeBytes: fs.statSync(sheetPath).size,
    heroFrameIdx: clampedHero,
    heroSimTimeRelSec: round(frames[clampedHero].simTimeSec - t0, 2),
    tileIndices,
    expectedDurationSec: round(span + 1 / VIDEO_FPS, 3),
    trueSpeedOk: mp4Info ? Math.abs(mp4Info.durationSec - (span + 1 / VIDEO_FPS)) <= 0.04 : false,
  };
}

/**
 * Helper to capture N frames at exact 30 fps capture-clock cadence, running an optional
 * per-frame JS callback inside the page right before rendering.
 */
async function recordSegment(browser, { tmpDir, frames, count, onFrameExpr = 'null', tag = '' }) {
  for (let i = 0; i < count; i++) {
    const localT = count > 1 ? i / (count - 1) : 1;
    const stepInfo = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const cb = ${onFrameExpr};
      const res = sim.captureStep(${CAPTURE_STEPS}, () => {
        if (typeof cb === 'function') cb(${i}, ${count}, ${localT});
      });
      const st = sim.getState();
      return {
        simTimeSec: st.simTimeSec,
        caneMaxDeflectionM: st.caneMaxDeflectionM ?? 0,
        heldBerryId: st.hand?.heldBerryId ?? null,
        binnedCount: st.harvest?.binnedCount ?? 0,
        pickedCount: st.harvest?.pickedCount ?? 0,
        windSpeedMs: st.weather?.windSpeedMs ?? 0,
        basePos: st.base?.position ?? [0,0,0],
      };
    })()`);
    const shot = await browser.cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 93 });
    const frameIdx = frames.length;
    const frameFile = path.join(tmpDir, `frame_${String(frameIdx).padStart(5, '0')}.jpg`);
    fs.writeFileSync(frameFile, Buffer.from(shot.data, 'base64'));
    frames.push({ frameIdx, file: frameFile, tag, ...stepInfo });
  }
}

// ============================================================================
// CLIP 1: hand-play-and-flex (~12.6 s)
// Macro sunlit orchard: playful finger poke across cluster & leaves ->
// grab unripe berry & flex whole cane outward + elastic spring-back ->
// gently pick ripe crimson berry revealing creamy-white conical receptacle!
// ============================================================================
async function recordClip1HandPlayAndFlex(browser, { outdir, previewDir }) {
  const name = 'hand-play-and-flex';
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), `showcase_${name}_`));
  const frames = [];
  console.log(`\n[showcase] === Recording Clip 1: ${name} ===`);

  try {
    // Setup sunlit lush orchard, seed 42 (cluster around bush_0_berry_6 ripe + bush_0_berry_10 unripe at y~0.725, x~0.28, z~-0.22!)
    // Move quadruped slightly forward (z ~ -0.10) & raise bodyHeight=0.40 so SO-101 arm sits directly beside the cluster with full clearance!
    const setup = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setSceneMode('orchard');
      sim.setPlatformMode('quadruped');
      sim.setPlantationPreset('lush');
      sim.setPlantConfig({ seed: 42, plantationPreset: 'lush', caneStiffness: 0.92, caneDamping: 0.92 });
      sim.resetSim();
      sim.setWeatherPreset('golden_hour');
      sim.setWeather({
        sunElevationDeg: 32,
        sunAzimuthDeg: 242,
        cloudCover: 0.24,
        windSpeedMs: 0.30,
        windGustiness: 0.14,
        fogDensity: 0.0026,
      });
      sim.setPostFX({ enabled: true, viewportDof: true, viewportDofStrength: 0.42 });
      sim.setCaptureClock(true);

      // Step base smoothly forward ~14 cm and raise posture slightly so cluster at z=-0.22, y=0.725 is dead-center in workspace
      sim.setBasePose({ bodyHeight: 0.41, bodyPitch: 0.0, bodyRoll: 0.0 });
      sim.setBaseVelocity({ vx: 0.28, vy: 0, yawRate: 0 }, 500);
      for (let i = 0; i < 45; i++) sim.captureStep(2);
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      for (let i = 0; i < 15; i++) sim.captureStep(2);

      const st = sim.getState();
      const b0 = st.berries.filter(b => b.bushId === 'bush_0' && b.state === 'attached');
      const ripe = b0.find(b => b.id === 'bush_0_berry_6') || b0.filter(b => b.ripeness >= 0.70).sort((a,b) => a.worldPos[0] - b.worldPos[0])[0];
      const unripe = b0.find(b => b.id === 'bush_0_berry_10') || b0.filter(b => b.ripeness <= 0.35).sort((a,b) =>
        Math.hypot(a.worldPos[0]-ripe.worldPos[0], a.worldPos[1]-ripe.worldPos[1], a.worldPos[2]-ripe.worldPos[2]) -
        Math.hypot(b.worldPos[0]-ripe.worldPos[0], b.worldPos[1]-ripe.worldPos[1], b.worldPos[2]-ripe.worldPos[2])
      )[0];

      const rp = ripe.worldPos;
      const up = unripe.worldPos;
      const cx = (rp[0] + up[0]) * 0.5;
      const cy = (rp[1] + up[1]) * 0.5;
      const cz = (rp[2] + up[2]) * 0.5;

      // Park hand cleanly at left pre-approach standoff with open relaxed fingers
      sim.setHandPreset('spread', 0.12, 0.85);
      sim.moveArmIK({ x: rp[0] - 0.105, y: rp[1] - 0.012, z: rp[2] + 0.015, pitch: 0.04, roll: 0.0, speed: 1.4, frame: 'world' });
      for (let i = 0; i < 55; i++) sim.captureStep(2);

      // Save scene anchor for smooth macro camera choreography
      // Positioned front-side (+Z slightly right/below-level) so Amazing Hand enters from left
      // and fingertips + crimson/green berries + flexing arching cane are 100% unobstructed!
      window.__SC1__ = {
        ripeId: ripe.id,
        unripeId: unripe.id,
        rp: [...rp],
        up: [...up],
        center: [cx, cy, cz],
        camBase: [cx - 0.19, cy + 0.015, cz + 0.28],
        tgtBase: [cx - 0.035, cy - 0.012, cz - 0.005],
        globalFrame: 0,
      };
      sim.setViewportCamera({ position: window.__SC1__.camBase, target: window.__SC1__.tgtBase });
      sim.captureStep(2);

      return {
        ripeId: ripe.id, ripePos: rp.map(v => Number(v.toFixed(3))), ripeRipeness: Number(ripe.ripeness.toFixed(2)),
        unripeId: unripe.id, unripePos: up.map(v => Number(v.toFixed(3))), unripeRipeness: Number(unripe.ripeness.toFixed(2)),
        basePos: st.base.position.map(v => Number(v.toFixed(3))),
        eePos: sim.getState().arm.endEffectorPos.map(v => Number(v.toFixed(3))),
      };
    })()`);
    console.log('[showcase] Clip 1 setup:', JSON.stringify(setup));

    // Gentle living macro camera helper (subtle cinematic drift around the cluster so it breathes organically)
    const camExpr = `(i, n, t) => {
      const c = window.__SC1__;
      c.globalFrame++;
      const ph = c.globalFrame / 380;
      const sx = Math.sin(ph * Math.PI * 2) * 0.018;
      const sy = Math.cos(ph * Math.PI * 1.5) * 0.012;
      const sz = Math.sin(ph * Math.PI * 1.2) * 0.022;
      window.__SIM__.setViewportCamera({
        position: [c.camBase[0] + sx, c.camBase[1] + sy, c.camBase[2] + sz],
        target: [c.tgtBase[0] + sx * 0.25, c.tgtBase[1], c.tgtBase[2]],
      });
    }`;

    // ACT 0 (0.0 - 0.7 s): Establish sunlit raspberry cluster & approaching Amazing Hand
    await recordSegment(browser, { tmpDir, frames, count: 21, onFrameExpr: camExpr, tag: 'establish' });

    // ACT 1 (0.7 - 4.3 s): Playful finger exploration! Extend index finger & nudge/brush berries + leaves
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      sim.setHandFingers({
        index: { flex: 0.05, abduct: 0.0, compliance: 0.75 },
        middle: { flex: 0.66, abduct: -0.22, compliance: 0.65 },
        ring: { flex: 0.72, abduct: -0.32, compliance: 0.65 },
        thumb: { flex: 0.18, abduct: -0.78, compliance: 0.68 },
        compliance: 0.72,
      });
      // Aim extended index tip right across the cluster front face
      const st = sim.getState();
      const tip = st.hand.fingers.index.tipWorldPos;
      const gc = st.hand.graspCenterWorldPos;
      c.tipOff = [tip[0] - gc[0], tip[1] - gc[1], tip[2] - gc[2]];
      // Move to right side of cluster at berry equator
      sim.moveArmIK({
        x: c.rp[0] - 0.004 - c.tipOff[0],
        y: c.rp[1] - 0.004 - c.tipOff[1],
        z: c.rp[2] - 0.042 - c.tipOff[2],
        pitch: 0.03, roll: 0.0, speed: 0.85, frame: 'world',
      });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 28, onFrameExpr: camExpr, tag: 'poke-enter' });

    // Playful sweep 1 across ripe + unripe berries (+Z direction) -> wobbles berries & parts leaves!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      sim.moveArmIK({
        x: c.rp[0] + 0.006 - c.tipOff[0],
        y: c.rp[1] - 0.002 - c.tipOff[1],
        z: c.up[2] + 0.036 - c.tipOff[2],
        pitch: 0.03, roll: 0.0, speed: 0.48, frame: 'world',
      });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 34, onFrameExpr: camExpr, tag: 'poke-sweep1' });

    // Playful return sweep nudging berries & upper leaves slightly upward
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      sim.moveArmIK({
        x: c.rp[0] + 0.002 - c.tipOff[0],
        y: c.rp[1] + 0.012 - c.tipOff[1],
        z: c.rp[2] - 0.030 - c.tipOff[2],
        pitch: 0.04, roll: 0.0, speed: 0.55, frame: 'world',
      });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 28, onFrameExpr: camExpr, tag: 'poke-sweep2' });

    // Pull slightly back & watch cluster oscillate playfully while opening hand
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      sim.setHandPreset('open', 0.08, 0.88);
      sim.moveArmIK({ x: c.rp[0] - 0.075, y: c.rp[1] - 0.004, z: c.rp[2], pitch: 0.04, roll: 0.0, speed: 0.95, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 18, onFrameExpr: camExpr, tag: 'poke-rebound' });

    // ACT 2 (4.3 - 8.2 s): Gentle compliant pick of ripe crimson berry (bush_0_berry_6) ->
    // cane flexes visibly + berry slides off creamy-white conical receptacle + clean POP off!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const b = sim.getState().berries.find(x => x.id === c.ripeId && x.state === 'attached');
      const p = b ? b.worldPos : c.rp;
      c.liveRp = [...p];
      sim.moveArmIK({ x: p[0], y: p[1] - 0.002, z: p[2], pitch: 0.04, roll: 0.0, speed: 0.82, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 22, onFrameExpr: camExpr, tag: 'ripe-envelop' });

    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setHandPreset('harvest_cup', 0.86, 0.88);
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 16, onFrameExpr: camExpr, tag: 'ripe-cup' });

    // Slow controlled tension pull: cane bends slightly + berry reveals creamy-white receptacle!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const p = c.liveRp || c.rp;
      sim.moveArmIK({ x: p[0] - 0.036, y: p[1] - 0.015, z: p[2] - 0.004, pitch: 0.03, roll: 0.0, speed: 0.36, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 26, onFrameExpr: camExpr, tag: 'ripe-pull' });

    // Complete pop-off & pull cleanly clear showing detached crimson berry in soft fingers beside exposed white receptacle
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const p = c.liveRp || c.rp;
      sim.moveArmIK({ x: p[0] - 0.092, y: p[1] - 0.020, z: p[2] + 0.008, pitch: 0.03, roll: 0.0, speed: 0.50, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 28, onFrameExpr: camExpr, tag: 'ripe-detach' });

    // Open hand cleanly to drop the detached berry out of the pocket before gripping the firm green unripe berry!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setHandPreset('open', 0.06, 0.90);
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 18, onFrameExpr: camExpr, tag: 'ripe-release' });

    // ACT 3 (8.0 - 12.6 s): Grab the firm green unripe neighbor (bush_0_berry_10, still attached!) &
    // TUG strongly outward -> whole leafy cane bows dramatically under tension, then SNAPS BACK elastically!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const b = sim.getState().berries.find(x => x.id === c.unripeId && x.state === 'attached');
      const p = b ? b.worldPos : c.up;
      c.liveUp = [...p];
      sim.moveArmIK({ x: p[0], y: p[1] - 0.003, z: p[2], pitch: 0.04, roll: 0.0, speed: 0.85, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 24, onFrameExpr: camExpr, tag: 'tug-envelop' });

    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setHandPreset('harvest_cup', 0.88, 0.80);
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 16, onFrameExpr: camExpr, tag: 'tug-grip' });

    // Strong deliberate tug outward (-X) & slightly down -> bends entire cane & cluster 6-9 cm across the frame!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const p = c.liveUp || c.up;
      sim.moveArmIK({ x: p[0] - 0.068, y: p[1] - 0.024, z: p[2] + 0.010, pitch: 0.04, roll: 0.0, speed: 0.40, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 40, onFrameExpr: camExpr, tag: 'cane-flex' });

    // Brief hold at peak elastic bow, then release cleanly -> watch entire cane & remaining cluster spring back!
    await recordSegment(browser, { tmpDir, frames, count: 12, onFrameExpr: camExpr, tag: 'cane-peak' });
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      const c = window.__SC1__;
      const p = c.liveUp || c.up;
      sim.setHandPreset('open', 0.06, 0.90);
      sim.moveArmIK({ x: p[0] - 0.115, y: p[1] - 0.006, z: p[2] + 0.016, pitch: 0.04, roll: 0.0, speed: 0.95, frame: 'world' });
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 38, onFrameExpr: camExpr, tag: 'cane-rebound' });

    await browser.evaluate(`window.__SIM__.setCaptureClock(false)`);

    // Pick peak ripe-detach frame (showing soft fingers cupping crimson berry + creamy-white receptacle!)
    const detachIdx = frames.findIndex((f) => f.heldBerryId !== null);
    let peakCaneIdx = Math.round(frames.length * 0.80);
    let maxCane = 0;
    frames.forEach((f, idx) => {
      if (f.caneMaxDeflectionM > maxCane) { maxCane = f.caneMaxDeflectionM; peakCaneIdx = idx; }
    });
    const heroFrameIdx = detachIdx > 10 ? Math.min(frames.length - 1, detachIdx + 4) : peakCaneIdx;

    const enc = encodeShowcaseBundle({ name, frames, tmpDir, outdir, previewDir, heroFrameIdx });
    const stats = captureStats(frames);
    console.log(`[showcase] Clip 1 done: ${frames.length} frames, ${stats.distinctHz} Hz, mp4=${enc.mp4?.durationSec?.toFixed(2)}s (${(enc.mp4?.sizeBytes/1e6).toFixed(2)} MB), gif=${(enc.gifSizeBytes/1e6).toFixed(2)} MB, peakCane=${(maxCane*100).toFixed(1)}cm, detached=${detachIdx >= 0}`);
    return { name, setup, stats, enc, peakCaneDeflectionCm: round(maxCane * 100, 2), detached: detachIdx >= 0 };
  } finally {
    await browser.evaluate(`window.__SIM__?.setCaptureClock?.(false)`).catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

// ============================================================================
// CLIP 2: wind-simulation (~11.5 s)
// Sunlit lush raspberry hedgerow: calm morning -> rising breeze ->
// rolling double wind gust waves (canes arch, leaves flutter, berries swing) -> rebound!
// ============================================================================
async function recordClip2WindSimulation(browser, { outdir, previewDir }) {
  const name = 'wind-simulation';
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), `showcase_${name}_`));
  const frames = [];
  console.log(`\n[showcase] === Recording Clip 2: ${name} ===`);

  try {
    const setup = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setSceneMode('orchard');
      sim.setPlatformMode('quadruped');
      sim.setPlantationPreset('lush');
      sim.setPlantConfig({ seed: 42, plantationPreset: 'lush', caneStiffness: 0.85, caneDamping: 0.82 });
      sim.resetSim();
      sim.setWeatherPreset('golden_hour');
      sim.setWeather({
        sunElevationDeg: 35,
        sunAzimuthDeg: 244,
        cloudCover: 0.30,
        windSpeedMs: 0.25,
        windGustiness: 0.12,
        fogDensity: 0.0025,
      });
      sim.setPostFX({ enabled: true, viewportDof: true, viewportDofStrength: 0.45 });
      sim.setCaptureClock(true);

      // Drive robot cleanly back down the aisle out of foreground so this shot is pure botanical wind cinema
      sim.setBaseVelocity({ vx: -0.65, vy: 0, yawRate: 0 }, 3000);
      for (let i = 0; i < 105; i++) sim.captureStep(2);
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      for (let i = 0; i < 20; i++) sim.captureStep(2);

      // Frame Hero Bushes 0 & 1 cleanly from aisle side looking slightly upward across lush canes,
      // 62-drupelet crimson/peach clusters, white blossoms, cedar trellis, and blue sky with clouds above!
      // Camera stays rock-steady (only subtle 2cm breathe) so cedar post & wires act as fixed visual
      // references, making every centimeter of wind-driven cane bend & fruit swing unmistakable!
      window.__SC2__ = {
        totalFrames: 345,
        frame: 0,
      };
      sim.setViewportCamera({ position: [-0.48, 0.72, 0.34], target: [0.54, 0.85, -0.36] });
      sim.captureStep(2);
      return { basePos: sim.getState().base.position.map(v => Number(v.toFixed(2))) };
    })()`);
    console.log('[showcase] Clip 2 setup:', JSON.stringify(setup));

    // Smooth dynamic wind wave + rock-steady tripod camera (only subtle 2cm breathe)
    const windFrameExpr = `(i, n, t) => {
      const sim = window.__SIM__;
      const c = window.__SC2__;
      const f = c.frame++;
      const sec = f / 30.0;
      const smooth = (a, b, x) => {
        const u = Math.max(0, Math.min(1, (x - a) / (b - a)));
        return u * u * (3 - 2 * u);
      };

      // Wind speed profile (m/s):
      //  0.0..1.4s: calm morning (0.20 m/s)
      //  1.4..3.5s: rising breeze -> 4.2 m/s
      //  3.5..5.4s: first strong gust surge -> 7.4 m/s
      //  5.4..6.4s: brief lull -> 3.4 m/s
      //  6.4..8.0s: second peak gust -> 8.0 m/s
      //  8.0..11.5s: dies down -> 0.25 m/s so canes rebound gracefully!
      let ws = 0.20;
      let g = 0.10;
      if (sec < 1.4) {
        ws = 0.20; g = 0.10;
      } else if (sec < 3.5) {
        const u = smooth(1.4, 3.5, sec);
        ws = 0.20 + u * 4.0;
        g = 0.10 + u * 0.50;
      } else if (sec < 5.4) {
        const u = smooth(3.5, 5.4, sec);
        ws = 4.2 + u * 3.2;
        g = 0.60 + u * 0.30;
      } else if (sec < 6.4) {
        const u = smooth(5.4, 6.4, sec);
        ws = 7.4 - u * 4.0;
        g = 0.90 - u * 0.30;
      } else if (sec < 8.0) {
        const u = smooth(6.4, 8.0, sec);
        ws = 3.4 + u * 4.6;
        g = 0.60 + u * 0.38;
      } else {
        const u = smooth(8.0, 10.6, sec);
        ws = 8.0 * (1 - u) + 0.25 * u;
        g = 0.98 * (1 - u) + 0.12 * u;
      }
      if (f % 2 === 0) {
        sim.setWeather({ windSpeedMs: ws, windGustiness: g });
      }

      // Rock-steady framing with only 2cm organic drift so fixed trellis posts/wires highlight cane bend!
      const p = f / Math.max(1, c.totalFrames - 1);
      const camPos = [
        -0.48 - Math.sin(p * Math.PI) * 0.025,
        0.72 + Math.sin(p * Math.PI * 2) * 0.012,
        0.34 - p * 0.035,
      ];
      const camTgt = [0.54, 0.85, -0.36 - p * 0.02];
      sim.setViewportCamera({ position: camPos, target: camTgt });
    }`;

    await recordSegment(browser, { tmpDir, frames, count: 42, onFrameExpr: windFrameExpr, tag: 'calm' });
    await recordSegment(browser, { tmpDir, frames, count: 63, onFrameExpr: windFrameExpr, tag: 'breeze' });
    await recordSegment(browser, { tmpDir, frames, count: 135, onFrameExpr: windFrameExpr, tag: 'gust' });
    await recordSegment(browser, { tmpDir, frames, count: 105, onFrameExpr: windFrameExpr, tag: 'rebound' });

    await browser.evaluate(`window.__SIM__.setCaptureClock(false)`);

    // Pick peak wind-gust deflection frame as hero poster
    let peakIdx = Math.round(frames.length * 0.65);
    let maxCane = 0;
    frames.forEach((f, idx) => {
      if (f.caneMaxDeflectionM > maxCane) { maxCane = f.caneMaxDeflectionM; peakIdx = idx; }
    });

    const enc = encodeShowcaseBundle({ name, frames, tmpDir, outdir, previewDir, heroFrameIdx: peakIdx });
    const stats = captureStats(frames);
    console.log(`[showcase] Clip 2 done: ${frames.length} frames, ${stats.distinctHz} Hz, mp4=${enc.mp4?.durationSec?.toFixed(2)}s (${(enc.mp4?.sizeBytes/1e6).toFixed(2)} MB), gif=${(enc.gifSizeBytes/1e6).toFixed(2)} MB, peakCane=${(maxCane*100).toFixed(1)}cm`);
    return { name, setup, stats, enc, peakCaneDeflectionCm: round(maxCane * 100, 2) };
  } finally {
    await browser.evaluate(`window.__SIM__?.setCaptureClock?.(false)`).catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

// ============================================================================
// CLIP 3: field-and-engine (~12.8 s)
// Wide sweeping cinematic orbit of the sunlit 3D raspberry farm engine:
// multi-row trellises, rolling hills, procedural sky & clouds -> swooping down
// to AgriPup-Q12 quadruped walking down the aisle & harvesting a ripe berry!
// ============================================================================
async function recordClip3FieldAndEngine(browser, { outdir, previewDir }) {
  const name = 'field-and-engine';
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), `showcase_${name}_`));
  const frames = [];
  console.log(`\n[showcase] === Recording Clip 3: ${name} ===`);

  try {
    const setup = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setSceneMode('orchard');
      sim.setPlatformMode('quadruped');
      sim.setPlantationPreset('lush');
      sim.setPlantConfig({ seed: 42, plantationPreset: 'lush' });
      sim.resetSim();
      sim.setWeatherPreset('golden_hour');
      sim.setWeather({
        sunElevationDeg: 25,
        sunAzimuthDeg: 236,
        cloudCover: 0.28,
        windSpeedMs: 1.05,
        windGustiness: 0.28,
        fogDensity: 0.0024,
      });
      sim.setPostFX({ enabled: true, viewportDof: true, viewportDofStrength: 0.42 });
      sim.setCaptureClock(true);

      // Start quadruped slightly further back in the aisle (z ~ +1.05) so we watch a full sweeping
      // farm-engine orbit showing sunlit sky, cumulus clouds, hills, multi-row trellises & quadruped trot!
      sim.setBaseVelocity({ vx: -0.50, vy: 0, yawRate: 0 }, 2100);
      for (let i = 0; i < 75; i++) sim.captureStep(2);
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      for (let i = 0; i < 15; i++) sim.captureStep(2);

      // Kick off smooth forward trot along the sunlit grass lane!
      sim.setBaseVelocity({ vx: 0.29, vy: 0, yawRate: 0 }, 3650);

      window.__SC3__ = {
        frame: 0,
        demoDone: false,
        demoErr: null,
      };
      sim.setViewportCamera({ position: [-0.94, 1.12, 3.60], target: [0.30, 0.94, -1.80] });
      sim.captureStep(2);
      return { startBasePos: sim.getState().base.position.map(v => Number(v.toFixed(3))) };
    })()`);
    console.log('[showcase] Clip 3 setup:', JSON.stringify(setup));

    // Continuous smooth cinematic camera path:
    // Phase A (frames 0..135): Wide scenic farm overview showing blue sky, cumulus clouds, hills,
    //   trellised rows & AgriPup-Q12 trotting down the grass aisle -> swooping down & closer
    // Phase B (frames 135..260): Clean 3/4 aisle hero view watching arm reach & detach berry
    // Phase C (frames 260..340): Gently rises into 3/4 bin-drop angle watching berry land in green crate!
    const fieldCamExpr = `(i, n, t) => {
      const sim = window.__SIM__;
      const c = window.__SC3__;
      const f = c.frame++;
      const st = sim.getState();
      const bz = st.base.position[2];
      const bx = st.base.position[0];
      const smooth = (a, b, x) => {
        const u = Math.max(0, Math.min(1, (x - a) / (b - a)));
        return u * u * (3 - 2 * u);
      };
      const lerp = (a, b, u) => a + (b - a) * u;

      const u1 = smooth(0, 145, f);     // wide farm field + sky -> robot approach
      const u2 = smooth(165, 315, f);   // hero harvest -> gentle arc toward bin & canopy

      // Wide scenic establishing shot shows blue sky + clouds + hills + multi-row farm + quadruped walking!
      const p0 = [-0.92, 1.12, bz + 2.55];
      const t0 = [0.28, 0.96, bz - 2.35];

      // Mid-shot beside quadruped as it reaches into the sunlit lush cluster (mast stays clear to left!)
      const p1 = [bx - 0.68, 0.86, bz + 0.92];
      const t1 = [bx + 0.24, 0.54, bz - 0.08];

      // Subtle rise & side arc showing carry + drop into rear green HarvestBin
      const p2 = [bx - 0.52, 0.96, bz + 0.74];
      const t2 = [bx + 0.14, 0.50, bz + 0.04];

      let cx = lerp(p0[0], p1[0], u1);
      let cy = lerp(p0[1], p1[1], u1);
      let cz = lerp(p0[2], p1[2], u1);
      let tx = lerp(t0[0], t1[0], u1);
      let ty = lerp(t0[1], t1[1], u1);
      let tz = lerp(t0[2], t1[2], u1);

      cx = lerp(cx, p2[0], u2);
      cy = lerp(cy, p2[1], u2);
      cz = lerp(cz, p2[2], u2);
      tx = lerp(tx, t2[0], u2);
      ty = lerp(ty, t2[1], u2);
      tz = lerp(tz, t2[2], u2);

      sim.setViewportCamera({ position: [cx, cy, cz], target: [tx, ty, tz] });
    }`;

    // 0.0 - 3.6 s (108 frames): Quadruped trots down the sunlit orchard alley
    await recordSegment(browser, { tmpDir, frames, count: 108, onFrameExpr: fieldCamExpr, tag: 'walk-in' });

    // Trigger built-in AutonomousDemo for 1 crisp harvest cycle right beside Hero Bush 1!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      window.__SC3__.demoDone = false;
      window.__SC3__.demoErr = null;
      Promise.resolve(sim.runAutonomousDemo(1))
        .then(() => { window.__SC3__.demoDone = true; })
        .catch((e) => { window.__SC3__.demoErr = String(e); window.__SC3__.demoDone = true; });
    })()`);

    // Capture until demo finishes (+28 post-roll frames) or up to ~315 more frames
    let postRoll = -1;
    for (let k = 0; k < 315; k++) {
      await recordSegment(browser, { tmpDir, frames, count: 1, onFrameExpr: fieldCamExpr, tag: postRoll >= 0 ? 'binned' : 'harvest' });
      const st = await browser.evaluate(`({ done: Boolean(window.__SC3__.demoDone), err: window.__SC3__.demoErr, binned: window.__SIM__.getState().harvest.binnedCount })`);
      if (postRoll < 0 && st.done) postRoll = 28;
      else if (postRoll > 0) {
        postRoll--;
        if (postRoll === 0) break;
      }
    }

    await browser.evaluate(`(() => { window.__SIM__.stopHarness?.(); window.__SIM__.setCaptureClock(false); })()`);

    // Hero poster: crisp early sweeping scenic field view showing sky + clouds + rows + quadruped (~frame 45)
    const heroFrameIdx = Math.min(frames.length - 1, 45);
    const enc = encodeShowcaseBundle({ name, frames, tmpDir, outdir, previewDir, heroFrameIdx });
    const stats = captureStats(frames);
    const finalBinned = frames[frames.length - 1]?.binnedCount ?? 0;
    console.log(`[showcase] Clip 3 done: ${frames.length} frames, ${stats.distinctHz} Hz, mp4=${enc.mp4?.durationSec?.toFixed(2)}s (${(enc.mp4?.sizeBytes/1e6).toFixed(2)} MB), gif=${(enc.gifSizeBytes/1e6).toFixed(2)} MB, binned=${finalBinned}`);
    return { name, setup, stats, enc, finalBinned };
  } finally {
    await browser.evaluate(`(() => { window.__SIM__?.stopHarness?.(); window.__SIM__?.setCaptureClock?.(false); })()`).catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

// ============================================================================
// CLIP 4: rover-and-bin-harvest (~12.5 s)
// Crisp midday LeRover-4WD rolling into the row, picking a ripe crimson berry
// from the flexing canopy, dropping it cleanly into the cushioned green crate
// (alongside freshly picked fruit!) with realistic Rapier bounce, then rolling on!
// ============================================================================
async function recordClip4RoverAndBin(browser, { outdir, previewDir }) {
  const name = 'rover-and-bin-harvest';
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), `showcase_${name}_`));
  const frames = [];
  console.log(`\n[showcase] === Recording Clip 4: ${name} ===`);

  try {
    // Setup midday sun + LeRover-4WD + seed 42 lush.
    // Pre-harvest 1 berry silently during pre-roll so the harvest crate ALREADY has a bright crimson raspberry
    // sitting on the dark EVA foam liner when the rover rolls up for the showcase pick!
    const setup = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setSceneMode('orchard');
      sim.setPlatformMode('rover');
      sim.setPlantationPreset('lush');
      sim.setPlantConfig({ seed: 42, plantationPreset: 'lush' });
      sim.resetSim();
      sim.setWeatherPreset('midday_sun');
      sim.setWeather({
        sunElevationDeg: 52,
        sunAzimuthDeg: 192,
        cloudCover: 0.16,
        windSpeedMs: 0.70,
        windGustiness: 0.22,
        fogDensity: 0.0022,
      });
      sim.setPostFX({ enabled: true, viewportDof: true, viewportDofStrength: 0.38 });
      sim.setCaptureClock(true);

      // Run 1 quick silent pre-roll harvest so 1-2 crimson berries are already resting inside the green bin!
      window.__SC4__ = { preDone: false, demoDone: false, frame: 0 };
      Promise.resolve(sim.runAutonomousDemo(1)).then(() => { window.__SC4__.preDone = true; }).catch(() => { window.__SC4__.preDone = true; });
      return true;
    })()`);

    // Step capture clock fast without taking screenshots until pre-roll harvest finishes (max ~360 frames = 12s sim)
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      // Need microtask yields so async AutonomousDemo progresses between steps!
    })()`);
    for (let k = 0; k < 280; k++) {
      const st = await browser.evaluate(`(() => {
        const sim = window.__SIM__;
        sim.captureStep(3);
        return { preDone: Boolean(window.__SC4__.preDone), binned: sim.getState().harvest.binnedCount };
      })()`);
      if (st.preDone) break;
    }

    // Now roll rover slightly back ~35 cm and settle arm before recording Frame 0, then roll forward on camera!
    const preInfo = await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.stopHarness?.();
      sim.setBaseVelocity({ vx: -0.32, vy: 0, yawRate: 0 }, 1000);
      for (let i = 0; i < 40; i++) sim.captureStep(2);
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      for (let i = 0; i < 12; i++) sim.captureStep(2);

      // Start smooth rover roll-in along the sunlit row!
      sim.setBaseVelocity({ vx: 0.26, vy: 0, yawRate: 0 }, 1350);
      const st = sim.getState();
      window.__SC4__.frame = 0;
      return {
        preBinned: st.harvest.binnedCount,
        startBasePos: st.base.position.map(v => Number(v.toFixed(3))),
      };
    })()`);
    console.log('[showcase] Clip 4 pre-roll:', JSON.stringify(preInfo));

    // Elevated rear-right-of-aisle tracking camera:
    // Keeps camera mast completely out of the way (off to left), clearly frames the LeRover-4WD wheels,
    // SO-101 arm, lush berry clusters, AND looks right down into the green HarvestBin so every berry drop is unmistakable!
    const roverCamExpr = `(i, n, t) => {
      const sim = window.__SIM__;
      const c = window.__SC4__;
      const f = c.frame++;
      const st = sim.getState();
      const bx = st.base.position[0];
      const bz = st.base.position[2];
      const held = Boolean(st.hand?.heldBerryId);
      const smooth = (a, b, x) => {
        const u = Math.max(0, Math.min(1, (x - a) / (b - a)));
        return u * u * (3 - 2 * u);
      };
      const lerp = (a, b, u) => a + (b - a) * u;

      // Smoothly move camera closer & slightly more overhead when carrying/dropping into the bin!
      const uCarry = smooth(130, 235, f);
      const uDriveOut = smooth(300, 360, f);

      let camX = lerp(bx - 0.50, bx - 0.34, uCarry);
      let camY = lerp(0.88, 1.00, uCarry);
      let camZ = lerp(bz + 0.86, bz + 0.62, uCarry);

      let tgtX = lerp(bx + 0.22, bx + 0.05, uCarry);
      let tgtY = lerp(0.50, 0.48, uCarry);
      let tgtZ = lerp(bz - 0.06, bz + 0.12, uCarry);

      // Pull back slightly for the final drive-off showing the rover & full bin rolling smoothly down the row
      camX = lerp(camX, bx - 0.64, uDriveOut);
      camY = lerp(camY, 0.90, uDriveOut);
      camZ = lerp(camZ, bz + 0.94, uDriveOut);
      tgtX = lerp(tgtX, bx + 0.14, uDriveOut);
      tgtY = lerp(tgtY, 0.48, uDriveOut);
      tgtZ = lerp(tgtZ, bz + 0.04, uDriveOut);

      sim.setViewportCamera({ position: [camX, camY, camZ], target: [tgtX, tgtY, tgtZ] });
    }`;

    // 0.0 - 1.6 s (48 frames): Rover rolls forward smoothly along the row
    await recordSegment(browser, { tmpDir, frames, count: 48, onFrameExpr: roverCamExpr, tag: 'roll-in' });

    // Trigger AutonomousDemo(1) to pick & drop into the bin
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 });
      window.__SC4__.demoDone = false;
      Promise.resolve(sim.runAutonomousDemo(1))
        .then(() => { window.__SC4__.demoDone = true; })
        .catch(() => { window.__SC4__.demoDone = true; });
    })()`);

    let dropDone = false;
    for (let k = 0; k < 285; k++) {
      await recordSegment(browser, { tmpDir, frames, count: 1, onFrameExpr: roverCamExpr, tag: 'pick-and-bin' });
      const st = await browser.evaluate(`({ done: Boolean(window.__SC4__.demoDone), binned: window.__SIM__.getState().harvest.binnedCount })`);
      if (st.done) { dropDone = true; break; }
    }

    // Final ~2.0 s (60 frames): Rover rolls smoothly forward down the farm alley carrying the berries safely in the crate!
    await browser.evaluate(`(() => {
      const sim = window.__SIM__;
      sim.stopHarness?.();
      sim.setBaseVelocity({ vx: 0.28, vy: 0, yawRate: 0 }, 2200);
    })()`);
    await recordSegment(browser, { tmpDir, frames, count: 60, onFrameExpr: roverCamExpr, tag: 'roll-out' });

    await browser.evaluate(`(() => { window.__SIM__.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 }); window.__SIM__.setCaptureClock(false); })()`);

    // Hero poster: pick moment right as arm lowers over the green HarvestBin or holds crimson berry over the crate
    const firstHeld = frames.findIndex((f) => f.heldBerryId !== null);
    const heroFrameIdx = firstHeld > 0 ? Math.min(frames.length - 1, firstHeld + 45) : Math.round(frames.length * 0.62);

    const enc = encodeShowcaseBundle({ name, frames, tmpDir, outdir, previewDir, heroFrameIdx });
    const stats = captureStats(frames);
    const finalBinned = frames[frames.length - 1]?.binnedCount ?? 0;
    console.log(`[showcase] Clip 4 done: ${frames.length} frames, ${stats.distinctHz} Hz, mp4=${enc.mp4?.durationSec?.toFixed(2)}s (${(enc.mp4?.sizeBytes/1e6).toFixed(2)} MB), gif=${(enc.gifSizeBytes/1e6).toFixed(2)} MB, preBinned=${preInfo.preBinned} -> finalBinned=${finalBinned}, dropDone=${dropDone}`);
    return { name, preInfo, stats, enc, finalBinned, dropDone };
  } finally {
    await browser.evaluate(`(() => { window.__SIM__?.stopHarness?.(); window.__SIM__?.setCaptureClock?.(false); })()`).catch(() => {});
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    console.log('Usage: node tests/record_showcase.mjs [--clip all|hand-play-and-flex|wind-simulation|field-and-engine|rover-and-bin-harvest] [--sim-dir ...] [--outdir ...] [--preview-dir ...] [--port 5398] [--cdp-port 9598]');
    process.exit(0);
  }

  fs.mkdirSync(opts.outdir, { recursive: true });
  if (opts.previewDir) fs.mkdirSync(opts.previewDir, { recursive: true });

  const cdpMod = await import(pathToFileURL(path.join(opts.simDir, 'tests', 'cdp.mjs')).href);
  const { launchHeadlessBrowser } = cdpMod;

  const baseUrl = `http://127.0.0.1:${opts.port}`;
  let vite = null;
  let browser = null;

  try {
    console.log(`[showcase] Starting isolated frozen Vite server on ${baseUrl} (simDir=${opts.simDir})`);
    vite = startViteServer(opts.simDir, opts.port);
    await waitForHttp(baseUrl, 30000);

    console.log(`[showcase] Launching headless Chromium (${VIEWPORT.width}x${VIEWPORT.height}, CDP=${opts.cdpPort})`);
    browser = await launchHeadlessBrowser({
      width: VIEWPORT.width,
      height: VIEWPORT.height,
      port: opts.cdpPort,
    });
    await browser.navigate(baseUrl, 1200);
    await browser.waitForCondition(
      `Boolean(window.__SIM__ && window.__SIM__.getState()?.physicsReady && window.__SIM__.getState()?.arm?.cadLoaded)`,
      60000,
      250,
    );

    // Hide all UI HUD panels cleanly for full-bleed cinematic visuals
    await browser.evaluate(`(() => {
      if (!document.getElementById('showcase-hide-hud')) {
        const st = document.createElement('style');
        st.id = 'showcase-hide-hud';
        st.textContent = '.sim-app-root > :not(.sim-viewport) { display: none !important; }';
        document.head.appendChild(st);
      }
      return true;
    })()`);

    // Strictly verify hardware GPU rendering (zero software fallback!)
    const gpu = await browser.evaluate(`(() => {
      const c = document.createElement('canvas');
      const gl = c.getContext('webgl2') || c.getContext('webgl');
      const dbg = gl?.getExtension('WEBGL_debug_renderer_info');
      return {
        renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : 'unknown',
        vendor: dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : 'unknown',
        glVersion: gl ? gl.getParameter(gl.VERSION) : 'unknown',
      };
    })()`);
    console.log(`[showcase] GPU backend=${browser.gpuBackend} | renderer="${gpu.renderer}"`);
    if (/SwiftShader|llvmpipe|Software/i.test(gpu.renderer)) {
      throw new Error(`GPU check failed — refusing software fallback! renderer="${gpu.renderer}"`);
    }

    const wanted = opts.clip === 'all' ? ALL_CLIPS : [opts.clip];
    const results = {};

    // Preserve previous clip metrics when re-shooting a single clip
    const metricsPath = path.join(opts.outdir, 'showcase_metrics.json');
    if (opts.clip !== 'all' && fs.existsSync(metricsPath)) {
      try {
        const prev = JSON.parse(fs.readFileSync(metricsPath, 'utf8'));
        if (prev?.clips) Object.assign(results, prev.clips);
      } catch {}
    }

    for (const clipName of wanted) {
      if (clipName === 'hand-play-and-flex') {
        results[clipName] = await recordClip1HandPlayAndFlex(browser, opts);
      } else if (clipName === 'wind-simulation') {
        results[clipName] = await recordClip2WindSimulation(browser, opts);
      } else if (clipName === 'field-and-engine') {
        results[clipName] = await recordClip3FieldAndEngine(browser, opts);
      } else if (clipName === 'rover-and-bin-harvest') {
        results[clipName] = await recordClip4RoverAndBin(browser, opts);
      }
    }

    const report = {
      generatedAt: new Date().toISOString(),
      simDir: opts.simDir,
      viewport: VIEWPORT,
      fps: VIDEO_FPS,
      gpuBackend: browser.gpuBackend,
      gpu,
      errors: {
        consoleErrors: browser.consoleMessages.filter((m) => m.type === 'error').length,
        pageErrors: browser.pageErrors.length,
        webglErrors: browser.webglErrors.length,
        networkFailures: browser.networkFailures.length,
      },
      clips: results,
    };

    fs.writeFileSync(metricsPath, JSON.stringify(report, null, 2));
    console.log(`\n[showcase] Saved metrics -> ${metricsPath}`);
    console.log(`[showcase] Errors: ${JSON.stringify(report.errors)}`);
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (vite) await stopProcess(vite.proc);
  }
}

main().catch((err) => {
  console.error('[showcase] FATAL:', err);
  process.exit(1);
});
