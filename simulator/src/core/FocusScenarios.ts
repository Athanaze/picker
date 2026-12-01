import type {
  AmazingHandState,
  BerryInfo,
  FocusScenarioId,
  GraspPreset,
  HandFingerTargets,
  IKTarget,
  Vec3Tuple,
} from '../types/sim';

export interface FocusScenarioHost {
  getBerries(): BerryInfo[];
  getBerryById(id: string): BerryInfo | undefined;
  getHandState(): AmazingHandState;
  getCatchTrayDropTarget(): Vec3Tuple;
  moveArmIK(target: IKTarget): { reachable: boolean; errorM: number };
  setHandPreset(preset: GraspPreset, closure?: number, compliance?: number): void;
  setHandFingers(targets: HandFingerTargets): void;
  isArmSettled(): boolean;
  isHandSettled(): boolean;
  waitSimSettle(
    checkDone: () => boolean,
    maxSimSec: number,
    maxWallMs?: number,
    minSimSec?: number,
  ): Promise<void>;
  waitSimDuration(simSec: number, isCancelled: () => boolean): Promise<void>;
}

function dist3(a: Vec3Tuple, b: Vec3Tuple): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

/** Count how many other attached berries lie directly in front (-X approach corridor) of `b`. */
function frontApproachOcclusionPenalty(b: BerryInfo, allAttached: BerryInfo[]): number {
  let pen = 0;
  for (const o of allAttached) {
    if (o.id === b.id) continue;
    const dx = b.worldPos[0] - o.worldPos[0]; // positive if `o` is in front of `b` (smaller X)
    if (dx > 0.006 && dx < 0.095) {
      const yzDist = Math.hypot(b.worldPos[1] - o.worldPos[1], b.worldPos[2] - o.worldPos[2]);
      if (yzDist < 0.036) {
        pen += (0.036 - yzDist) * 18.0 + 0.35;
      }
    }
  }
  return pen;
}

/** Pick front-most, unobstructed, comfortably reachable ripe crimson berry on the single focus plant. */
function selectRipeTargetBerry(berries: BerryInfo[]): BerryInfo | null {
  const attached = berries.filter((b) => b.state === 'attached');
  if (attached.length === 0) return null;

  const ripePool = attached.filter((b) => b.ripeness >= 0.72);
  const pool = ripePool.length > 0 ? ripePool : attached.filter((b) => b.ripeness >= 0.55);
  const candidates = pool.length > 0 ? pool : attached;

  let best = candidates[0];
  let bestScore = Infinity;
  for (const b of candidates) {
    const [x, y, z] = b.worldPos;
    const occPenalty = frontApproachOcclusionPenalty(b, attached);
    // Prefer front-most unobstructed berries squarely inside SO-101 mid-workspace
    const reachPenalty =
      occPenalty +
      Math.max(0, x - 0.355) * 3.5 +
      Math.max(0, 0.22 - x) * 2.5 +
      Math.abs(y - 0.58) * 1.2 +
      Math.abs(z + 0.02) * 0.9 +
      x * 0.75;
    if (reachPenalty < bestScore) {
      bestScore = reachPenalty;
      best = b;
    }
  }
  return best;
}

/** Pick a tight multi-berry crimson/peach grape cluster inside SO-101 reach for single-finger side-poke testing. */
function selectClusterTarget(berries: BerryInfo[]): {
  target: BerryInfo;
  frontX: number;
  centerY: number;
  centerZ: number;
  minZ: number;
  maxZ: number;
  clusterMembers: BerryInfo[];
} | null {
  const attached = berries.filter((b) => b.state === 'attached');
  if (attached.length === 0) return null;

  let bestBerry = attached[0];
  let bestNeighbors: BerryInfo[] = [attached[0]];
  let bestScore = -Infinity;

  for (const b of attached) {
    const tightNeighbors = attached.filter((other) => dist3(b.worldPos, other.worldPos) <= 0.068);
    const ripeCount = tightNeighbors.filter((m) => m.ripeness >= 0.55).length;
    const unripeCount = tightNeighbors.filter((m) => m.ripeness <= 0.35).length;
    let nMinX = Infinity;
    let nMaxX = -Infinity;
    for (const m of tightNeighbors) {
      if (m.worldPos[0] < nMinX) nMinX = m.worldPos[0];
      if (m.worldPos[0] > nMaxX) nMaxX = m.worldPos[0];
    }
    const xSpan = tightNeighbors.length > 1 ? nMaxX - nMinX : 0.08;
    const [x, y, z] = b.worldPos;
    const reachBonus =
      -Math.max(0, x - 0.38) * 5.0 -
      Math.abs(y - 0.58) * 1.4 -
      Math.abs(z + 0.08) * 0.5;
    // Strongly favor tight flat-fronted shoulder-to-shoulder grape clusters (Cluster 1: xSpan ~0.025 m)
    // over protruding-king-berry clusters (Cluster 0/2: xSpan ~0.076 m)
    const score =
      tightNeighbors.length * 3.2 +
      (ripeCount >= 2 ? 4.5 : ripeCount * 1.2) -
      unripeCount * 1.6 -
      xSpan * 45.0 +
      reachBonus;
    if (score > bestScore) {
      bestScore = score;
      bestBerry = b;
      bestNeighbors = tightNeighbors;
    }
  }

  let sy = 0;
  let sz = 0;
  let minX = Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  for (const m of bestNeighbors) {
    sy += m.worldPos[1];
    sz += m.worldPos[2];
    if (m.worldPos[0] < minX) minX = m.worldPos[0];
    if (m.worldPos[2] < minZ) minZ = m.worldPos[2];
    if (m.worldPos[2] > maxZ) maxZ = m.worldPos[2];
  }
  const n = Math.max(1, bestNeighbors.length);
  return {
    target: bestBerry,
    frontX: minX,
    centerY: sy / n,
    centerZ: sz / n,
    minZ,
    maxZ,
    clusterMembers: bestNeighbors,
  };
}

/** Pick an unobstructed, reachable green unripe berry (high ~3.2 N detachment threshold) for cane-tug test. */
function selectUnripeTargetBerry(berries: BerryInfo[]): BerryInfo | null {
  const attached = berries.filter((b) => b.state === 'attached');
  if (attached.length === 0) return null;

  const greenPool = attached.filter((b) => b.ripeness <= 0.38);
  const candidates =
    greenPool.length > 0
      ? greenPool
      : [...attached].sort((a, b) => a.ripeness - b.ripeness).slice(0, 3);

  let best = candidates[0];
  let bestScore = Infinity;
  for (const b of candidates) {
    const [x, y, z] = b.worldPos;
    const occPenalty = frontApproachOcclusionPenalty(b, attached);
    const score =
      b.ripeness * 1.8 +
      occPenalty +
      Math.max(0, x - 0.37) * 3.5 +
      Math.max(0, y - 0.68) * 4.0 +
      Math.abs(y - 0.58) * 1.2 +
      Math.abs(z + 0.02) * 0.9 +
      x * 0.55;
    if (score < bestScore) {
      bestScore = score;
      best = b;
    }
  }
  return best;
}

/**
 * Deterministic, physics-authentic choreography for the 5 Focus Lab verification scenarios.
 * Strictly drives ONLY real SO-101 IK + Amazing Hand grasp commands (ZERO berry teleportation!).
 */
export async function executeFocusScenario(
  id: FocusScenarioId,
  host: FocusScenarioHost,
  isCancelled: () => boolean,
): Promise<void> {
  const moveAndSettle = async (target: IKTarget, maxSimSec = 1.8, minSimSec = 0.08) => {
    if (isCancelled()) return;
    host.moveArmIK({ frame: 'world', pitch: 0.04, roll: 0.0, speed: 0.9, ...target });
    await host.waitSimSettle(() => isCancelled() || host.isArmSettled(), maxSimSec, 22000, minSimSec);
  };

  const holdSim = async (simSec: number) => {
    if (isCancelled()) return;
    await host.waitSimDuration(simSec, isCancelled);
  };

  const getLivePos = (berryId: string, fallback: Vec3Tuple): Vec3Tuple => {
    const b = host.getBerryById(berryId);
    return b ? b.worldPos : fallback;
  };

  switch (id) {
    case 'gentle_pick': {
      const target = selectRipeTargetBerry(host.getBerries());
      if (!target) return;

      const tray = host.getCatchTrayDropTarget();
      host.setHandPreset('open', 0.08, 0.90);
      await holdSim(0.18);
      if (isCancelled()) return;

      // 1. Pre-approach open-handed in front of ripe crimson berry & let pedicel settle cleanly
      const p0 = getLivePos(target.id, target.worldPos);
      await moveAndSettle({ x: p0[0] - 0.095, y: p0[1] + 0.008, z: p0[2], speed: 1.1 }, 1.8);
      await holdSim(0.30);
      if (isCancelled()) return;

      // 2. Smoothly envelop the live berry centered right on its equator inside the opposing pad pinch pocket
      const p1 = getLivePos(target.id, p0);
      await moveAndSettle({ x: p1[0], y: p1[1] - 0.002, z: p1[2], speed: 0.72 }, 1.6);
      await holdSim(0.15);
      if (isCancelled()) return;

      // 3. Gentle compliant harvest_cup close -> showcase soft local drupelet dimpling
      host.setHandPreset('harvest_cup', 0.86, 0.88);
      await holdSim(0.45);
      if (isCancelled()) return;

      // 4a. Controlled axial pull downward/outward -> visibly slide berry 0..9 mm off creamy-white conical receptacle
      await moveAndSettle({ x: p1[0] - 0.028, y: p1[1] - 0.016, z: p1[2], speed: 0.36 }, 1.4, 0.14);
      await holdSim(0.22);
      if (isCancelled()) return;

      // 4b. Smooth detach & pull clear of cane
      await moveAndSettle({ x: p1[0] - 0.105, y: p1[1] - 0.024, z: p1[2], speed: 0.48 }, 1.6, 0.14);
      if (isCancelled()) return;

      // 5. Pause in clear view holding the pristine detached berry between opposing pads
      await holdSim(0.55);
      if (isCancelled()) return;

      // 6. Smooth curved transit over the catch tray
      await moveAndSettle(
        { x: 0.14, y: Math.max(0.56, p1[1]), z: 0.08, pitch: 0.02, speed: 0.78 },
        1.6,
      );
      if (isCancelled()) return;

      await moveAndSettle(
        { x: tray[0], y: tray[1], z: tray[2], pitch: -0.18, speed: 0.75 },
        1.8,
      );
      await holdSim(0.22);
      if (isCancelled()) return;

      // 7. Open hand -> smooth realistic gravity drop into catch tray with soft damped landing
      host.setHandPreset('open', 0.08, 0.88);
      await holdSim(0.95);
      return;
    }

    case 'side_poke': {
      const cluster = selectClusterTarget(host.getBerries());
      if (!cluster) return;
      const { frontX, centerY, centerZ, minZ, maxZ } = cluster;

      // Single extended index-finger probe: thumb opened wide & abducted far away while middle/ring
      // stay relaxed-tucked so NO opposing pinch pocket can ever form (0 trapping, 0 picking, 0 bruising!)
      host.setHandFingers({
        index: { flex: 0.06, abduct: 0.0, compliance: 0.72 },
        middle: { flex: 0.68, abduct: -0.22, compliance: 0.65 },
        ring: { flex: 0.72, abduct: -0.32, compliance: 0.65 },
        thumb: { flex: 0.20, abduct: -0.80, compliance: 0.65 },
        compliance: 0.70,
      });

      // Move safely in front of cluster center while fingers finish assuming single-finger poke pose
      await moveAndSettle(
        { x: frontX - 0.125, y: centerY, z: centerZ, pitch: 0.02, speed: 1.15 },
        1.4,
      );
      await holdSim(0.22);
      if (isCancelled()) return;

      // Measure live exact vector from graspCenter -> extended index fingertip in world space
      const hand = host.getHandState();
      const tip = hand.fingers.index.tipWorldPos;
      const gc = hand.graspCenterWorldPos;
      const tipOffX = tip[0] - gc[0];
      const tipOffY = tip[1] - gc[1];
      const tipOffZ = tip[2] - gc[2];

      const moveIndexTipTo = async (
        tx: number,
        ty: number,
        tz: number,
        speed: number,
        minSimSec = 0.08,
      ) => {
        await moveAndSettle(
          {
            x: tx - tipOffX,
            y: ty - tipOffY,
            z: tz - tipOffZ,
            pitch: 0.02,
            roll: 0.0,
            speed,
          },
          1.6,
          minSimSec,
        );
      };

      // Span across front face of the tight multi-berry cluster (±4.8 cm or cluster width + 2.2 cm margin)
      const zStart = Math.min(minZ - 0.024, centerZ - 0.048);
      const zEnd = Math.max(maxZ + 0.024, centerZ + 0.048);
      const zMid = (zStart + zEnd) * 0.5;
      // Aim cleanly at the berry equators (just below the upper calyx/spur crown) so the extended index
      // sweeps squarely across the berries, pedicels & spur cleanly aside with ZERO clipping!
      const equatorY = centerY - 0.002;
      const pokeX = frontX - 0.008;

      // 5 calm, deliberate sweep waypoints + 0.85 s damped settle hold
      await moveIndexTipTo(pokeX, equatorY, zStart, 0.72, 0.08);
      if (isCancelled()) return;
      await moveIndexTipTo(pokeX + 0.002, equatorY, zMid, 0.36, 0.12);
      await moveIndexTipTo(pokeX, equatorY, zEnd, 0.36, 0.12);
      await holdSim(0.18);
      if (isCancelled()) return;

      await moveIndexTipTo(pokeX + 0.002, equatorY, zMid, 0.36, 0.12);
      await moveIndexTipTo(pokeX, equatorY, zStart, 0.36, 0.12);
      if (isCancelled()) return;

      // Retract cleanly and show softly damped berries & fruiting spur drifting back to rest
      await moveIndexTipTo(frontX - 0.075, equatorY, centerZ, 0.72, 0.08);
      await holdSim(0.85);
      return;
    }

    case 'squish_release': {
      const target = selectRipeTargetBerry(host.getBerries());
      if (!target) return;

      host.setHandPreset('open', 0.08, 0.90);
      await holdSim(0.18);
      if (isCancelled()) return;

      const p0 = getLivePos(target.id, target.worldPos);
      await moveAndSettle({ x: p0[0] - 0.088, y: p0[1] + 0.005, z: p0[2], speed: 1.05 }, 1.8);
      await holdSim(0.30);
      if (isCancelled()) return;

      const p1 = getLivePos(target.id, p0);
      await moveAndSettle({ x: p1[0], y: p1[1] - 0.002, z: p1[2], speed: 0.72 }, 1.6);
      await holdSim(0.15);
      if (isCancelled()) return;

      // Gentle compliant squeeze -> visible local fingertip dimpling with zero bruising
      host.setHandPreset('harvest_cup', 0.86, 0.86);
      await holdSim(0.75);
      if (isCancelled()) return;

      // Release -> full elastic drupelet rebound!
      host.setHandPreset('open', 0.06, 0.90);
      await holdSim(0.22);
      await moveAndSettle({ x: p1[0] - 0.042, y: p1[1] + 0.006, z: p1[2], speed: 0.65 }, 1.2);
      await holdSim(0.70);
      return;
    }

    case 'hard_crush': {
      const target = selectRipeTargetBerry(host.getBerries());
      if (!target) return;

      host.setHandPreset('open', 0.08, 0.85);
      await holdSim(0.18);
      if (isCancelled()) return;

      const p0 = getLivePos(target.id, target.worldPos);
      await moveAndSettle({ x: p0[0] - 0.088, y: p0[1] + 0.005, z: p0[2], speed: 1.05 }, 1.8);
      await holdSim(0.30);
      if (isCancelled()) return;

      const p1 = getLivePos(target.id, p0);
      await moveAndSettle({ x: p1[0], y: p1[1] - 0.002, z: p1[2], speed: 0.72 }, 1.6);
      await holdSim(0.15);
      if (isCancelled()) return;

      // Stage 0: soft centered capture (locks berry dead-center between opposing pads)
      host.setHandPreset('harvest_cup', 0.86, 0.86);
      await holdSim(0.25);
      if (isCancelled()) return;

      // Stage 1: firm bruise denting -> Stage 2: stiff curl rupture + juice droplet burst + stained pads!
      host.setHandPreset('harvest_cup', 0.96, 0.20);
      await holdSim(0.22);
      if (isCancelled()) return;

      host.setHandPreset('curl', 1.0, 0.05);
      await holdSim(0.72);
      if (isCancelled()) return;

      // Open hand & pull slightly back so ruptured berry + stained teal pads are in plain sight
      host.setHandPreset('open', 0.06, 0.85);
      await holdSim(0.22);
      await moveAndSettle({ x: p1[0] - 0.082, y: p1[1] + 0.01, z: p1[2], speed: 0.70 }, 1.4);
      await holdSim(0.65);
      return;
    }

    case 'unripe_tug': {
      const target = selectUnripeTargetBerry(host.getBerries());
      if (!target) return;

      host.setHandPreset('open', 0.08, 0.90);
      await holdSim(0.18);
      if (isCancelled()) return;

      const p0 = getLivePos(target.id, target.worldPos);
      // Pan first at safe standoff x = 0.16 m so arm arrives cleanly in front of Cluster 2 without brushing Cluster 0
      await moveAndSettle({ x: 0.16, y: p0[1] + 0.015, z: p0[2], speed: 1.15 }, 1.6);
      if (isCancelled()) return;

      await moveAndSettle({ x: p0[0] - 0.088, y: p0[1] + 0.005, z: p0[2], speed: 1.05 }, 1.5);
      await holdSim(0.30);
      if (isCancelled()) return;

      const p1 = getLivePos(target.id, p0);
      await moveAndSettle({ x: p1[0], y: p1[1] - 0.006, z: p1[2], speed: 0.72 }, 1.6);
      await holdSim(0.15);
      if (isCancelled()) return;

      // Close gently around green unripe berry equator and wait until BOTH opposing pads lock firmly
      host.setHandPreset('harvest_cup', 0.86, 0.82);
      await holdSim(0.48);
      if (isCancelled()) return;

      // Tug 4.2 cm outward -> unripe berry (~3.4 N break force) refuses to detach & bends Cane 1 cleanly while staying snugly inside pads!
      await moveAndSettle({ x: p1[0] - 0.022, y: p1[1] - 0.010, z: p1[2], speed: 0.40 }, 1.3, 0.14);
      await moveAndSettle({ x: p1[0] - 0.042, y: p1[1] - 0.014, z: p1[2], speed: 0.38 }, 1.4, 0.14);
      await holdSim(0.60);
      if (isCancelled()) return;

      // Release -> watch fruiting spur & cane spring right back with unripe berry still attached!
      host.setHandPreset('open', 0.06, 0.90);
      await holdSim(0.20);
      await moveAndSettle({ x: p1[0] - 0.115, y: p1[1], z: p1[2], speed: 0.80 }, 1.4);
      await holdSim(0.80);
      return;
    }
  }
}
