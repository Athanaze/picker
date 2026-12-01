// Zero-cheat sensor firewall shared by proxy-server.mjs and robot-cli.mjs.
// Pilot-facing output must never contain ground-truth berry poses/ids or oracle harvest quality.

// Forbidden oracle keys that MUST NEVER appear in any pilot-facing response or proprioception
export const FORBIDDEN_ORACLE_KEYS = new Set([
  'berries',
  'nearbyBerries',
  'heldBerryId',
  'berryId',
  'selectedBerryId',
  'worldPos',
  'receptacleWorldPos',
  'detachmentForceN',
  'appliedPullForceN',
  'bruiseLevel',
  'bruisedCount',
  'squishedCount',
  'averageQuality',
  'ripeTotal',
  'totalBerries',
  'pickedCount',
  'droppedCount',
  'binWorldPos',
  'endEffectorWorldPos',
  'armBaseWorldPos',
  'graspCenterWorldPos',
  'tipWorldPos',
  // Recorded hanging-berry stem state (trace keyframe berries): plant ground truth like the berry poses
  'stemSwing',
  'stemSlip',
  'stemAnchorOffset',
]);

/**
 * Recursive deep sanitizer that strips any forbidden oracle fields before data
 * can ever reach an LLM pilot or get stored in pilot-facing event payloads.
 */
export function stripOracleFields(val) {
  if (val === null || val === undefined || typeof val !== 'object') return val;
  if (Array.isArray(val)) return val.map(stripOracleFields);
  const out = {};
  for (const [k, v] of Object.entries(val)) {
    if (FORBIDDEN_ORACLE_KEYS.has(k)) continue;
    out[k] = stripOracleFields(v);
  }
  return out;
}

/** Harvest stats a pilot can observe on the real robot: only the bin load-cell count */
function pilotHarvestStats(stats) {
  if (!stats || typeof stats !== 'object') return undefined;
  return { binnedCount: Math.max(0, Math.round(Number(stats.binnedCount ?? 0))) };
}

/**
 * Pilot-safe copy of a recorded trace (or trace index entry). Recorded 3D keyframes carry the hidden ground
 * truth of the scene: every berry's pose/state (`berries`), cane deformation (`caneDisplacements`) and oracle
 * harvest stats. A trace recorded with the same seed would reveal exactly where the berries are, so keyframes
 * keep only the robot's own pose/joint data and harvest stats keep only the bin load-cell count.
 */
export function redactTraceForPilot(trace) {
  if (!trace || typeof trace !== 'object') return trace;
  const meta = trace.meta && typeof trace.meta === 'object' ? trace.meta : undefined;
  const keyframes = Array.isArray(trace.keyframes)
    ? trace.keyframes.map((kf) => ({
        wallTimeMs: kf?.wallTimeMs,
        simTimeSec: kf?.simTimeSec,
        base: kf?.base,
        armJoints: kf?.armJoints,
        handFingers: kf?.handFingers,
        wristLedOn: kf?.wristLedOn,
        ...(kf?.harvestStats ? { harvestStats: pilotHarvestStats(kf.harvestStats) } : {}),
      }))
    : undefined;
  // Realistic sensor-profile traces keep the full sim view of every tool call in event.truth (contact flags, the
  // held-berry bit, bin counts, the centre-ray range): offline analysis only, never for a pilot.
  const events =
    Array.isArray(trace.events) && trace.events.some((ev) => ev && typeof ev === 'object' && 'truth' in ev)
      ? trace.events.map((ev) => {
          if (!ev || typeof ev !== 'object' || !('truth' in ev)) return ev;
          const { truth: _truth, ...rest } = ev;
          return rest;
        })
      : undefined;
  return stripOracleFields({
    ...trace,
    ...(meta
      ? { meta: { ...meta, ...(meta.finalHarvestStats ? { finalHarvestStats: pilotHarvestStats(meta.finalHarvestStats) } : {}) } }
      : {}),
    ...(trace.finalHarvestStats ? { finalHarvestStats: pilotHarvestStats(trace.finalHarvestStats) } : {}),
    ...(events ? { events } : {}),
    ...(keyframes ? { keyframes } : {}),
    oracleRedacted: true,
  });
}
