/**
 * Shared true-1.00x video encoding for the QA harnesses (tests/audit_rigid_penetration.mjs,
 * tests/record_physics_video.mjs).
 *
 * Frames are captured on the engine's capture clock (SimEngine.captureStep): every capture is a DISTINCT sim state
 * exactly 1/30 s of sim time after the previous one, so the 30 fps output shows one new sim frame per video frame
 * (no stop-motion holds, QS-1 / V1). Output frame k shows the latest capture taken at or before sim time t0 + k/30
 * (a symlinked constant-rate image sequence), so the clip is true 1.00x even if a capture were missing. The sim clock
 * of every output frame is burned into the image (V7), so the playback speed can be checked from the picture itself.
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

export const VIDEO_FPS = 30;
const FFMPEG_BIN = '/usr/bin/ffmpeg';
const FFPROBE_BIN = '/usr/bin/ffprobe';
const FONT_CANDIDATES = [
  '/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf',
  '/usr/share/fonts/TTF/DejaVuSansMono.ttf',
  '/usr/share/fonts/liberation/LiberationMono-Bold.ttf',
  '/usr/share/fonts/noto/NotoSansMono-Regular.ttf',
];

export function probeDurationSec(filePath) {
  const res = spawnSync(FFPROBE_BIN, ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', filePath], {
    encoding: 'utf8',
  });
  if (res.status !== 0) return null;
  const val = Number.parseFloat((res.stdout || '').trim());
  return Number.isFinite(val) ? val : null;
}

/**
 * Capture-cadence statistics over [{ simTimeSec }]: distinct sim states per second of sim, longest hold (sim gap
 * between two distinct captures) and the span. A slideshow (few distinct captures, long holds) is visible here.
 */
export function captureStats(frames) {
  if (!frames || frames.length < 2) return { captures: frames ? frames.length : 0, distinct: 0, spanSec: 0, distinctHz: 0, maxGapSec: 0 };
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
    spanSec: Number(span.toFixed(4)),
    // distinct states per second of sim (30.0 for one capture per 2 physics steps at 60 Hz)
    distinctHz: span > 0 ? Number(((distinct - 1) / span).toFixed(2)) : 0,
    maxGapSec: Number(maxGap.toFixed(4)),
  };
}

/**
 * Encodes `frames` ([{ file, simTimeSec }], sorted by sim time) into a true-speed 30 fps H.264 mp4 at `outPath`.
 * Output frame count = round(span * 30) + 1, so the clip is the sim span plus at most one frame. Burns in
 * "sim <t> s" (the sim time that frame shows) plus an optional label. Returns { durationSec, nOut, spanSec }.
 */
export function encodeTrueSpeedMp4({ frames, outPath, tmpDir, label = '', burnClock = true }) {
  if (!frames || frames.length === 0) throw new Error('encodeTrueSpeedMp4: no frames');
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
  const font = FONT_CANDIDATES.find((f) => fs.existsSync(f));
  const filters = [];
  if (burnClock && font) {
    // t = output time (k / 30); the frame shows sim time t0 + t. Integer + zero-padded millisecond parts via eif.
    const T0 = t0.toFixed(4);
    const esc = (s) => s.replace(/\\/g, '\\\\').replace(/:/g, '\\:').replace(/'/g, "\u2019").replace(/%/g, '\\%');
    const clock =
      `sim %{eif\\:trunc(t+${T0})\\:d}.%{eif\\:mod(trunc((t+${T0})*1000+0.5)\\,1000)\\:d\\:3} s  ` +
      `video %{eif\\:trunc(t)\\:d}.%{eif\\:mod(trunc(t*1000+0.5)\\,1000)\\:d\\:3} s  1.00x`;
    filters.push(
      `drawtext=fontfile=${font}:text='${clock}':x=14:y=h-34:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=6`,
    );
    if (label) {
      filters.push(
        `drawtext=fontfile=${font}:text='${esc(label)}':x=14:y=12:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=6`,
      );
    }
  }
  const args = ['-y', '-loglevel', 'error', '-framerate', String(VIDEO_FPS), '-i', path.join(seqDir, 'seq_%05d.jpg')];
  if (filters.length) args.push('-vf', filters.join(','));
  args.push('-r', String(VIDEO_FPS), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-movflags', '+faststart', outPath);
  const res = spawnSync(FFMPEG_BIN, args, { encoding: 'utf8' });
  fs.rmSync(seqDir, { recursive: true, force: true });
  if (res.status !== 0) throw new Error(`ffmpeg failed (${outPath}): ${res.stderr || res.stdout}`);
  return { durationSec: probeDurationSec(outPath), nOut, spanSec: span };
}
