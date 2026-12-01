import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  SCENE_LAYOUT,
  type IPhysicsWorld,
  type IWindField,
  type SolidCollisionPrimitive,
} from '../types/sim';

export interface ObstacleSphere {
  center: THREE.Vector3;
  radius: number;
  velocity?: THREE.Vector3;
}

export interface SolidHitResult {
  penetrating: boolean;
  /** Positive when overlapping (radius_sphere - signedSurfaceDist), negative when separated */
  penetration: number;
  /** Signed distance from solid surface to sphere center (negative inside solid) */
  signedDist: number;
  /** Unit normal pointing OUTWARD from the solid toward the query point */
  normal: THREE.Vector3;
  /** Closest point on the solid's surface (or interior spine for capsule) */
  closestOnSolid: THREE.Vector3;
}

const _segA = new THREE.Vector3();
const _segB = new THREE.Vector3();
const _segAB = new THREE.Vector3();
const _segAP = new THREE.Vector3();
const _segQ = new THREE.Vector3();
const _boxCenter = new THREE.Vector3();
const _boxQuat = new THREE.Quaternion();
const _boxQuatInv = new THREE.Quaternion();
const _boxLocalP = new THREE.Vector3();
const _boxClamped = new THREE.Vector3();
const _boxLocalDiff = new THREE.Vector3();

/**
 * Analytic sphere-vs-capsule distance & penetration test (zero allocations).
 */
export function evalSphereVsCapsule(
  point: THREE.Vector3,
  sphereRadius: number,
  solid: SolidCollisionPrimitive,
  out: SolidHitResult,
): boolean {
  if (!solid.a || !solid.b) {
    out.penetrating = false;
    out.penetration = -1e6;
    out.signedDist = 1e6;
    return false;
  }
  const capR = solid.radius ?? 0.01;
  _segA.set(solid.a[0], solid.a[1], solid.a[2]);
  _segB.set(solid.b[0], solid.b[1], solid.b[2]);
  _segAB.copy(_segB).sub(_segA);
  _segAP.copy(point).sub(_segA);

  const abLenSq = _segAB.lengthSq();
  const t = abLenSq > 1e-10 ? THREE.MathUtils.clamp(_segAP.dot(_segAB) / abLenSq, 0, 1) : 0;
  _segQ.copy(_segA).addScaledVector(_segAB, t);

  out.normal.copy(point).sub(_segQ);
  const dist = out.normal.length();
  if (dist > 1e-7) {
    out.normal.divideScalar(dist);
  } else if (solid.padNormal) {
    out.normal.set(solid.padNormal[0], solid.padNormal[1], solid.padNormal[2]).normalize();
  } else {
    out.normal.set(0, 1, 0);
  }

  out.signedDist = dist - capR;
  out.penetration = sphereRadius - out.signedDist;
  out.penetrating = out.penetration > 0;
  out.closestOnSolid.copy(_segQ).addScaledVector(out.normal, capR);
  return out.penetrating;
}

/**
 * Analytic sphere-vs-oriented-box (OBB) distance & penetration test (zero allocations).
 */
export function evalSphereVsOBB(
  point: THREE.Vector3,
  sphereRadius: number,
  solid: SolidCollisionPrimitive,
  out: SolidHitResult,
): boolean {
  if (!solid.center || !solid.halfExtents) {
    out.penetrating = false;
    out.penetration = -1e6;
    out.signedDist = 1e6;
    return false;
  }
  _boxCenter.set(solid.center[0], solid.center[1], solid.center[2]);
  const hx = solid.halfExtents[0];
  const hy = solid.halfExtents[1];
  const hz = solid.halfExtents[2];

  if (solid.quat) {
    _boxQuat.set(solid.quat[0], solid.quat[1], solid.quat[2], solid.quat[3]).normalize();
  } else {
    _boxQuat.identity();
  }
  _boxQuatInv.copy(_boxQuat).invert();

  _boxLocalP.copy(point).sub(_boxCenter).applyQuaternion(_boxQuatInv);
  _boxClamped.set(
    THREE.MathUtils.clamp(_boxLocalP.x, -hx, hx),
    THREE.MathUtils.clamp(_boxLocalP.y, -hy, hy),
    THREE.MathUtils.clamp(_boxLocalP.z, -hz, hz),
  );

  _boxLocalDiff.copy(_boxLocalP).sub(_boxClamped);
  const outsideDistSq = _boxLocalDiff.lengthSq();

  if (outsideDistSq > 1e-12) {
    // Query center is outside box
    const outsideDist = Math.sqrt(outsideDistSq);
    out.signedDist = outsideDist;
    out.penetration = sphereRadius - outsideDist;
    out.penetrating = out.penetration > 0;
    out.normal.copy(_boxLocalDiff).divideScalar(outsideDist).applyQuaternion(_boxQuat).normalize();
    out.closestOnSolid.copy(_boxClamped).applyQuaternion(_boxQuat).add(_boxCenter);
    return out.penetrating;
  }

  // Query center is INSIDE box: push strictly outward along closest face normal!
  const dx = hx - Math.abs(_boxLocalP.x);
  const dy = hy - Math.abs(_boxLocalP.y);
  const dz = hz - Math.abs(_boxLocalP.z);

  if (dx <= dy && dx <= dz) {
    const sx = _boxLocalP.x >= 0 ? 1 : -1;
    out.normal.set(sx, 0, 0).applyQuaternion(_boxQuat).normalize();
    _boxClamped.set(sx * hx, _boxLocalP.y, _boxLocalP.z);
    out.signedDist = -dx;
  } else if (dy <= dz) {
    const sy = _boxLocalP.y >= 0 ? 1 : -1;
    out.normal.set(0, sy, 0).applyQuaternion(_boxQuat).normalize();
    _boxClamped.set(_boxLocalP.x, sy * hy, _boxLocalP.z);
    out.signedDist = -dy;
  } else {
    const sz = _boxLocalP.z >= 0 ? 1 : -1;
    out.normal.set(0, 0, sz).applyQuaternion(_boxQuat).normalize();
    _boxClamped.set(_boxLocalP.x, _boxLocalP.y, sz * hz);
    out.signedDist = -dz;
  }

  out.penetration = sphereRadius - out.signedDist;
  out.penetrating = out.penetration > 0;
  out.closestOnSolid.copy(_boxClamped).applyQuaternion(_boxQuat).add(_boxCenter);
  return out.penetrating;
}

/**
 * Unified sphere-vs-SolidCollisionPrimitive query (supports both capsules and oriented boxes).
 */
export function evalSphereVsSolid(
  point: THREE.Vector3,
  sphereRadius: number,
  solid: SolidCollisionPrimitive,
  out: SolidHitResult,
): boolean {
  if (solid.kind === 'box') {
    return evalSphereVsOBB(point, sphereRadius, solid, out);
  }
  return evalSphereVsCapsule(point, sphereRadius, solid, out);
}

/**
 * Fast broadphase bounding sphere for a SolidCollisionPrimitive so leaf/cane loops skip distant solids in O(1).
 */
export function computeSolidBounds(
  solid: SolidCollisionPrimitive,
  outCenter: THREE.Vector3,
): number {
  if (solid.kind === 'box' && solid.center && solid.halfExtents) {
    outCenter.set(solid.center[0], solid.center[1], solid.center[2]);
    const hx = solid.halfExtents[0];
    const hy = solid.halfExtents[1];
    const hz = solid.halfExtents[2];
    return Math.sqrt(hx * hx + hy * hy + hz * hz);
  }
  if (solid.a && solid.b) {
    outCenter.set(
      (solid.a[0] + solid.b[0]) * 0.5,
      (solid.a[1] + solid.b[1]) * 0.5,
      (solid.a[2] + solid.b[2]) * 0.5,
    );
    const dx = solid.b[0] - solid.a[0];
    const dy = solid.b[1] - solid.a[1];
    const dz = solid.b[2] - solid.a[2];
    return Math.sqrt(dx * dx + dy * dy + dz * dz) * 0.5 + (solid.radius ?? 0.01);
  }
  outCenter.set(0, -100, 0);
  return 0;
}

/**
 * Per-solid world AABBs (6 floats: min xyz, max xyz) for the cane step's exact broadphase: a sphere whose center
 * lies outside a solid's AABB grown by its radius cannot touch the solid, so `evalSphereVsSolid` is skipped with
 * bit-identical results (the long trellis wire capsules and far robot parts dominate the per-node solid loops).
 */
let _solidAabbs = new Float64Array(64 * 6);
const _aabbQuat = new THREE.Quaternion();
const _aabbMat = new THREE.Matrix4();
/** Extra AABB margin (m) on top of the sphere radius: keeps the skip strictly conservative under float rounding */
const SOLID_AABB_PAD_M = 1e-4;

/**
 * The AABBs in `_solidAabbs` were filled for this array in this epoch: every chain of a plant update steps against
 * the same solids, so they are computed once per plant update instead of once per chain (with the raised bed now 9
 * rotated boxes per row, refilling them for each of ~200 chains cost ~1 ms per frame, review)
 */
let _solidAabbsFor: SolidCollisionPrimitive[] | null = null;
let _solidAabbsLen = -1;
let _solidAabbsEpoch = -1;
let _solidAabbEpoch = 0;
/** Starts a new solid-AABB epoch (call once per plant update: robot prims move in place between frames) */
export function beginSolidAabbEpoch(): void {
  _solidAabbEpoch++;
}

function fillSolidAabbs(solids: SolidCollisionPrimitive[]): void {
  if (solids === _solidAabbsFor && solids.length === _solidAabbsLen && _solidAabbsEpoch === _solidAabbEpoch) return;
  _solidAabbsFor = solids;
  _solidAabbsLen = solids.length;
  _solidAabbsEpoch = _solidAabbEpoch;
  if (_solidAabbs.length < solids.length * 6) _solidAabbs = new Float64Array(solids.length * 12);
  const out = _solidAabbs;
  for (let s = 0; s < solids.length; s++) {
    const sol = solids[s];
    const o = s * 6;
    if (sol.kind === 'box') {
      if (!sol.center || !sol.halfExtents) {
        // evalSphereVsOBB never hits a box without geometry: empty AABB
        out[o] = out[o + 1] = out[o + 2] = Infinity;
        out[o + 3] = out[o + 4] = out[o + 5] = -Infinity;
        continue;
      }
      let ex = sol.halfExtents[0];
      let ey = sol.halfExtents[1];
      let ez = sol.halfExtents[2];
      if (sol.quat) {
        _aabbQuat.set(sol.quat[0], sol.quat[1], sol.quat[2], sol.quat[3]).normalize();
        const m = _aabbMat.makeRotationFromQuaternion(_aabbQuat).elements;
        const hx = ex;
        const hy = ey;
        const hz = ez;
        ex = Math.abs(m[0]) * hx + Math.abs(m[4]) * hy + Math.abs(m[8]) * hz;
        ey = Math.abs(m[1]) * hx + Math.abs(m[5]) * hy + Math.abs(m[9]) * hz;
        ez = Math.abs(m[2]) * hx + Math.abs(m[6]) * hy + Math.abs(m[10]) * hz;
      }
      out[o] = sol.center[0] - ex;
      out[o + 1] = sol.center[1] - ey;
      out[o + 2] = sol.center[2] - ez;
      out[o + 3] = sol.center[0] + ex;
      out[o + 4] = sol.center[1] + ey;
      out[o + 5] = sol.center[2] + ez;
      continue;
    }
    if (!sol.a || !sol.b) {
      out[o] = out[o + 1] = out[o + 2] = Infinity;
      out[o + 3] = out[o + 4] = out[o + 5] = -Infinity;
      continue;
    }
    const r = sol.radius ?? 0.01;
    out[o] = Math.min(sol.a[0], sol.b[0]) - r;
    out[o + 1] = Math.min(sol.a[1], sol.b[1]) - r;
    out[o + 2] = Math.min(sol.a[2], sol.b[2]) - r;
    out[o + 3] = Math.max(sol.a[0], sol.b[0]) + r;
    out[o + 4] = Math.max(sol.a[1], sol.b[1]) + r;
    out[o + 5] = Math.max(sol.a[2], sol.b[2]) + r;
  }
}

/** True when a sphere (center p, radius r) provably cannot touch solid `s` (see `fillSolidAabbs`) */
function sphereOutsideSolidAabb(p: THREE.Vector3, r: number, s: number): boolean {
  const a = _solidAabbs;
  const o = s * 6;
  const pad = r + SOLID_AABB_PAD_M;
  return (
    p.x < a[o] - pad ||
    p.y < a[o + 1] - pad ||
    p.z < a[o + 2] - pad ||
    p.x > a[o + 3] + pad ||
    p.y > a[o + 4] + pad ||
    p.z > a[o + 5] + pad
  );
}

export interface CaneChainConfig {
  id: string;
  /** World-space rest node positions from base (index 0, anchored) to tip (index N-1). */
  restPoints: THREE.Vector3[];
  /** Base radius (m) at node 0 and tip radius (m) at node N-1. */
  baseRadius: number;
  tipRadius: number;
  /** Base bending stiffness (N/m equivalent in local hierarchical frame). */
  baseStiffness: number;
  /** Viscous velocity damping coefficient (1/s). */
  baseDamping: number;
  /** Aerodynamic wind responsiveness scale (higher for leafy upper shoots). */
  windAreaScale: number;
  /** Whether to register Rapier3D kinematic segment colliders for two-way robot contact. */
  enableRapierColliders: boolean;
  /** Whether to apply trellis wire support forces along the hero row. */
  useTrellisSupport: boolean;
}

interface RapierSegmentBinding {
  segIndex: number;
  body: RAPIER.RigidBody;
  collider: RAPIER.Collider;
}

const _up = new THREE.Vector3(0, 1, 0);
const _vA = new THREE.Vector3();
const _vB = new THREE.Vector3();
const _vC = new THREE.Vector3();
const _vMid = new THREE.Vector3();
const _vEscNode = new THREE.Vector3();
const _vEscMid = new THREE.Vector3();
/** Robot collider roles a cane / spur is never left inside (the polish passes below) */
function isRobotSolid(sol: SolidCollisionPrimitive): boolean {
  return sol.role === 'finger_pad' || sol.role === 'palm' || sol.role === 'wrist_cam' || sol.role === 'arm';
}
/** Jacobi robot-clearance polish passes per sub-step (stops as soon as the chain is clear) */
const ROBOT_POLISH_PASSES = 6;
const _vWind = new THREE.Vector3();
const _vDir = new THREE.Vector3();
const _vDesired = new THREE.Vector3();
const _qStep = new THREE.Quaternion();
const _qFrame = new THREE.Quaternion();
const _qAlign = new THREE.Quaternion();
const _hitScratch: SolidHitResult = {
  penetrating: false,
  penetration: 0,
  signedDist: 1,
  normal: new THREE.Vector3(),
  closestOnSolid: new THREE.Vector3(),
};
const _hitRestScratch: SolidHitResult = {
  penetrating: false,
  penetration: 0,
  signedDist: 1,
  normal: new THREE.Vector3(),
  closestOnSolid: new THREE.Vector3(),
};

/**
 * Multi-segment elastic Cosserat/XPBD rod solver for flexing raspberry canes and fruiting laterals.
 *
 * Features:
 * - Hierarchical local-frame rotational bending springs + exact segment length projection (60fps stable).
 * - Full analytic collision against SolidCollisionPrimitive[] (hand fingers, palm, arm, HarvestBin, wires)
 *   plus two-way Rapier3D kinematic segment collider coupling.
 * - Calm natural aerodynamic wind drag (0.5-2cm in Golden Hour, 4-7cm in Light Rain, 10-18cm in Gusty Wind, 0cm at wind=0).
 * - Direct external force injection (berry pull tugs propagate smoothly down the entire cane!).
 * - Zero-twist Bishop (parallel-transport) frame sampling.
 */
export class ElasticCaneChain {
  public readonly id: string;
  public readonly nodeCount: number;
  /** Per-node aerodynamic drag scratch (step-local values, preallocated once) */
  private readonly windForcesX: Float32Array;
  private readonly windForcesY: Float32Array;
  private readonly windForcesZ: Float32Array;
  public readonly baseRadius: number;
  public readonly tipRadius: number;

  public readonly positions: THREE.Vector3[];
  public readonly prevPositions: THREE.Vector3[];
  public readonly velocities: THREE.Vector3[];
  public readonly restPositions: THREE.Vector3[];
  public readonly segmentLengths: number[];
  public readonly restLocalDeltas: THREE.Vector3[];
  public readonly restSegmentDirs: THREE.Vector3[];
  public readonly nodeMasses: number[];
  public readonly nodeStiffness: number[];
  public readonly nodeRadii: number[];

  private readonly extForces: THREE.Vector3[];
  public readonly nodeFrames: THREE.Quaternion[];
  public readonly restFrames: THREE.Quaternion[];

  private readonly baseStiffness: number;
  private readonly baseDamping: number;
  private readonly windAreaScale: number;
  private readonly useTrellisSupport: boolean;
  private readonly physicsWorld: IPhysicsWorld | null;

  private readonly rapierSegments: RapierSegmentBinding[] = [];

  private readonly rootRestPos: THREE.Vector3;
  private readonly rootRestQuat: THREE.Quaternion;
  private readonly rootCurrPos: THREE.Vector3;
  private readonly rootCurrQuat: THREE.Quaternion;

  private maxDeflectionM = 0;

  constructor(config: CaneChainConfig, physicsWorld: IPhysicsWorld | null) {
    this.id = config.id;
    this.nodeCount = config.restPoints.length;
    this.windForcesX = new Float32Array(this.nodeCount);
    this.windForcesY = new Float32Array(this.nodeCount);
    this.windForcesZ = new Float32Array(this.nodeCount);
    this.baseRadius = config.baseRadius;
    this.tipRadius = config.tipRadius;
    this.baseStiffness = config.baseStiffness;
    this.baseDamping = config.baseDamping;
    this.windAreaScale = config.windAreaScale;
    this.useTrellisSupport = config.useTrellisSupport;
    this.physicsWorld = physicsWorld;

    this.positions = [];
    this.prevPositions = [];
    this.velocities = [];
    this.restPositions = [];
    this.segmentLengths = [];
    this.restLocalDeltas = [];
    this.restSegmentDirs = [];
    this.nodeMasses = [];
    this.nodeStiffness = [];
    this.nodeRadii = [];
    this.extForces = [];
    this.nodeFrames = [];
    this.restFrames = [];

    for (let i = 0; i < this.nodeCount; i++) {
      const p = config.restPoints[i].clone();
      const frac = i / Math.max(1, this.nodeCount - 1);
      this.positions.push(p.clone());
      this.prevPositions.push(p.clone());
      this.velocities.push(new THREE.Vector3());
      this.restPositions.push(p.clone());
      this.extForces.push(new THREE.Vector3());

      const r = THREE.MathUtils.lerp(this.baseRadius, this.tipRadius, Math.pow(frac, 0.85));
      this.nodeRadii.push(r);
      // Realistic leafy/fruiting botanical mass distribution -> natural stem frequency ~1.1-1.6 Hz (never steel-wire buzzing!)
      const isMainCane = this.baseRadius >= 0.004;
      this.nodeMasses.push(
        isMainCane
          ? THREE.MathUtils.lerp(0.095, 0.036, frac)
          : THREE.MathUtils.lerp(0.068, 0.030, frac),
      );

      const stiffFactor = Math.pow(1.0 - frac * 0.68, 2.2);
      this.nodeStiffness.push(this.baseStiffness * stiffFactor);
    }

    this.rootRestPos = this.restPositions[0].clone();
    this.rootCurrPos = this.restPositions[0].clone();

    const firstDir = this.restPositions[1].clone().sub(this.restPositions[0]).normalize();
    this.rootRestQuat = new THREE.Quaternion().setFromUnitVectors(_up, firstDir);
    this.rootCurrQuat = this.rootRestQuat.clone();

    let runningFrame = this.rootRestQuat.clone();
    this.restFrames.push(runningFrame.clone());
    this.nodeFrames.push(runningFrame.clone());

    for (let i = 1; i < this.nodeCount; i++) {
      const deltaWorld = this.restPositions[i].clone().sub(this.restPositions[i - 1]);
      const segLen = Math.max(0.005, deltaWorld.length());
      const segDir = deltaWorld.clone().divideScalar(segLen);
      this.segmentLengths.push(segLen);
      this.restSegmentDirs.push(segDir);

      const invPrevFrame = runningFrame.clone().invert();
      const localDelta = deltaWorld.clone().applyQuaternion(invPrevFrame);
      this.restLocalDeltas.push(localDelta);

      const prevAxis = _up.clone().applyQuaternion(runningFrame);
      const qTransport = new THREE.Quaternion().setFromUnitVectors(prevAxis, segDir);
      runningFrame = qTransport.multiply(runningFrame).normalize();

      this.restFrames.push(runningFrame.clone());
      this.nodeFrames.push(runningFrame.clone());
    }

    if (config.enableRapierColliders && physicsWorld && physicsWorld.ready) {
      this.initRapierSegmentColliders(physicsWorld);
    }
  }

  private initRapierSegmentColliders(physicsWorld: IPhysicsWorld): void {
    const RAPIER = physicsWorld.rapier;
    const world = physicsWorld.world;

    for (let seg = 0; seg < this.nodeCount - 1; seg++) {
      const p0 = this.positions[seg];
      const p1 = this.positions[seg + 1];
      const mid = _vA.copy(p0).add(p1).multiplyScalar(0.5);
      const dir = _vB.copy(p1).sub(p0);
      const len = dir.length();
      if (len < 0.015) continue;
      dir.divideScalar(len);

      const quat = _qAlign.setFromUnitVectors(_up, dir);
      const bodyDesc = RAPIER.RigidBodyDesc.kinematicPositionBased()
        .setTranslation(mid.x, mid.y, mid.z)
        .setRotation({ x: quat.x, y: quat.y, z: quat.z, w: quat.w });
      const body = world.createRigidBody(bodyDesc);

      const radius = Math.max(0.008, (this.nodeRadii[seg] + this.nodeRadii[seg + 1]) * 0.5 + 0.005);
      const halfHeight = Math.max(0.005, len * 0.45);
      const colDesc = RAPIER.ColliderDesc.capsule(halfHeight, radius)
        .setCollisionGroups(DefaultCollisionMasks.plantCanes)
        .setActiveCollisionTypes(
          RAPIER.ActiveCollisionTypes.DEFAULT |
            RAPIER.ActiveCollisionTypes.KINEMATIC_KINEMATIC |
            RAPIER.ActiveCollisionTypes.KINEMATIC_FIXED,
        )
        .setActiveEvents(RAPIER.ActiveEvents.COLLISION_EVENTS);

      const collider = world.createCollider(colDesc, body);
      physicsWorld.registerColliderTag(collider.handle, {
        kind: 'cane',
        id: this.id,
        subId: String(seg),
      });

      this.rapierSegments.push({ segIndex: seg, body, collider });
    }
  }

  public setRootAnchor(worldPos: THREE.Vector3, worldQuat: THREE.Quaternion): void {
    this.rootCurrPos.copy(worldPos);
    this.rootCurrQuat.copy(worldQuat);
    this.positions[0].copy(worldPos);
    this.prevPositions[0].copy(worldPos);
  }

  public applyForceAtNode(nodeIndex: number, forceWorld: THREE.Vector3): void {
    const idx = Math.max(1, Math.min(this.nodeCount - 1, nodeIndex));
    this.extForces[idx].add(forceWorld);
  }

  public applyForceAtParam(t: number, forceWorld: THREE.Vector3): void {
    const scaled = THREE.MathUtils.clamp(t, 0, 1) * (this.nodeCount - 1);
    const i0 = Math.floor(scaled);
    const i1 = Math.min(this.nodeCount - 1, i0 + 1);
    const frac = scaled - i0;
    if (i0 >= 1) this.extForces[i0].addScaledVector(forceWorld, 1 - frac);
    if (i1 >= 1) this.extForces[i1].addScaledVector(forceWorld, frac);
  }

  public getMaxDeflectionM(): number {
    return this.maxDeflectionM;
  }

  public exportDisplacements(): [number, number, number][] {
    const out: [number, number, number][] = [];
    for (let i = 0; i < this.nodeCount; i++) {
      const p = this.positions[i];
      const r = this.restPositions[i];
      out.push([
        Math.round((p.x - r.x) * 1000) / 1000,
        Math.round((p.y - r.y) * 1000) / 1000,
        Math.round((p.z - r.z) * 1000) / 1000,
      ]);
    }
    return out;
  }

  public applyReplayDisplacements(displacements?: [number, number, number][]): void {
    const rdx = this.rootCurrPos.x - this.rootRestPos.x;
    const rdy = this.rootCurrPos.y - this.rootRestPos.y;
    const rdz = this.rootCurrPos.z - this.rootRestPos.z;
    for (let i = 0; i < this.nodeCount; i++) {
      const r = this.restPositions[i];
      const d = displacements && i < displacements.length ? displacements[i] : null;
      if (d) {
        this.positions[i].set(r.x + d[0], r.y + d[1], r.z + d[2]);
      } else {
        this.positions[i].set(r.x + rdx, r.y + rdy, r.z + rdz);
      }
      this.prevPositions[i].copy(this.positions[i]);
      this.velocities[i].set(0, 0, 0);
      this.extForces[i].set(0, 0, 0);
    }
    this.updateFramesAndColliders();
  }

  private harvestRapierContacts(): void {
    if (!this.physicsWorld || !this.physicsWorld.ready || this.rapierSegments.length === 0) return;

    for (let i = 0; i < this.rapierSegments.length; i++) {
      const seg = this.rapierSegments[i];
      const contacts = this.physicsWorld.getContactsForCollider(seg.collider.handle);
      if (contacts.length === 0) continue;

      for (let c = 0; c < contacts.length; c++) {
        const ct = contacts[c];
        const isA = ct.colliderA === seg.collider.handle;
        const otherTag = isA ? ct.tagB : ct.tagA;
        if (!otherTag) continue;
        if (
          otherTag.kind !== 'robot_arm' &&
          otherTag.kind !== 'hand_finger' &&
          otherTag.kind !== 'robot_base'
        ) {
          continue;
        }

        const sign = isA ? -1 : 1;
        const depth = Math.max(0.003, Math.min(0.06, Math.abs(ct.penetration) + 0.005));
        const pushStrength = Math.min(10.0, depth * 110.0);

        _vA.set(ct.normal[0] * sign, ct.normal[1] * sign, ct.normal[2] * sign).multiplyScalar(pushStrength);

        const n0 = seg.segIndex;
        const n1 = seg.segIndex + 1;
        if (n0 >= 1) this.extForces[n0].addScaledVector(_vA, 0.45);
        if (n1 >= 1) this.extForces[n1].addScaledVector(_vA, 0.55);
      }
    }
  }

  /**
   * Steps elastic cane physics with calm realistic wind drag and full solid-primitive obstacle parting!
   */
  public step(
    dt: number,
    elapsedSec: number,
    stiffnessScale: number,
    dampingScale: number,
    windField?: IWindField,
    obstacles?: ObstacleSphere[],
    solidObstacles?: SolidCollisionPrimitive[],
  ): void {
    const clampedDt = Math.min(0.033, Math.max(1 / 240, dt));
    const hasSolids = solidObstacles !== undefined && solidObstacles.length > 0;
    if (hasSolids) fillSolidAabbs(solidObstacles!);
    // Avoid double-counting Rapier cane-vs-finger shove when exact analytic solidObstacles are active!
    if (!hasSolids) {
      this.harvestRapierContacts();
    }

    const subSteps = 3;
    const subDt = clampedDt / subSteps;
    const stiffMult = THREE.MathUtils.clamp(stiffnessScale, 0.2, 2.5);
    const dampMult = THREE.MathUtils.clamp(dampingScale, 0.2, 2.5);

    // Calm calibrated natural aerodynamic wind drag:
    //  - windSpeed === 0     -> 0.000 m (100% still!)
    //  - golden_hour (0.45)  -> ~0.8 - 2.0 cm gentle breathing (< 0.035 m)
    //  - light_rain (1.75)   -> ~3.5 - 6.8 cm natural breeze (< 0.09 m)
    //  - gusty_wind (3.80)   -> ~10 - 19 cm rolling gusts (0.07 - 0.22 m)
    // Reused per-chain buffers (were 3 Float32Array allocations per cane per frame), zeroed like a fresh array
    const windForcesX = this.windForcesX;
    const windForcesY = this.windForcesY;
    const windForcesZ = this.windForcesZ;
    windForcesX.fill(0);
    windForcesY.fill(0);
    windForcesZ.fill(0);

    if (windField) {
      for (let i = 1; i < this.nodeCount; i++) {
        const p = this.positions[i];
        const frac = i / (this.nodeCount - 1);
        windField.sampleWind(p.x, p.y, p.z, elapsedSec, _vWind);
        const speed = _vWind.length();
        if (speed < 1e-4) continue;
        const area = this.windAreaScale * (0.24 + 0.85 * frac);
        // Calibrated quadratic aerodynamic drag (synced with calm WindField 0.48x velocity):
        // zero_wind -> 0.000m | golden_hour -> ~0.5-1.7cm (<3.5cm) | light_rain -> ~2.7-7.4cm (<9cm) | gusty_wind -> ~10-17cm (7-22cm)
        const dragScalar = area * (0.0052 + 0.0055 * speed);
        windForcesX[i] = _vWind.x * dragScalar;
        windForcesY[i] = _vWind.y * dragScalar * 0.35;
        windForcesZ[i] = _vWind.z * dragScalar;
      }
    }

    const rowX = SCENE_LAYOUT.heroRowX;
    const wireHalfW = SCENE_LAYOUT.trellisCrossbarHalfWidth;
    const wireLowY = SCENE_LAYOUT.trellisWireHeights[0];
    const wireHighY = SCENE_LAYOUT.trellisWireHeights[1];

    for (let s = 0; s < subSteps; s++) {
      this.positions[0].copy(this.rootCurrPos);
      this.velocities[0].set(0, 0, 0);
      // Any robot-part contact this sub-step (gates the Jacobi polish below, so free motion costs nothing extra)
      let robotHit = false;

      _qFrame.copy(this.rootCurrQuat);

      for (let i = 1; i < this.nodeCount; i++) {
        this.prevPositions[i].copy(this.positions[i]);

        _vDesired.copy(this.restLocalDeltas[i - 1]).applyQuaternion(_qFrame).add(this.positions[i - 1]);

        const kBend = this.nodeStiffness[i] * stiffMult;
        const mass = this.nodeMasses[i];
        const vel = this.velocities[i];

        _vA.copy(_vDesired).sub(this.positions[i]).multiplyScalar(kBend);
        _vA.x += windForcesX[i] + this.extForces[i].x;
        _vA.y += windForcesY[i] + this.extForces[i].y;
        _vA.z += windForcesZ[i] + this.extForces[i].z;

        if (this.useTrellisSupport) {
          const py = this.positions[i].y;
          const nearLow = Math.abs(py - wireLowY) < 0.14;
          const nearHigh = Math.abs(py - wireHighY) < 0.14;
          if (nearLow || nearHigh) {
            const dxFromRow = this.positions[i].x - rowX;
            // Never pull naturally arching rest-pose canes inward at zero wind;
            // only catch dynamic excess sway >5cm beyond this node's rest overhang!
            const restDx = Math.abs(this.restPositions[i].x - rowX);
            const limit = Math.max(wireHalfW + 0.08, restDx + 0.05);
            if (Math.abs(dxFromRow) > limit) {
              const overshoot = Math.abs(dxFromRow) - limit;
              _vA.x -= Math.sign(dxFromRow) * overshoot * 6.5;
            }
          }
        }

        if (i >= 2) {
          const parentInvMass = 1 / this.nodeMasses[i - 1];
          this.velocities[i - 1].addScaledVector(this.extForces[i], 0.42 * parentInvMass * subDt);
        }

        vel.addScaledVector(_vA, subDt / mass);
        // Per-node proportional critical viscoelastic plant damping (zeta ~ 0.84 -> graceful botanical settle, zero tuning-fork buzz!)
        const omegaN = Math.sqrt(Math.max(0.1, kBend) / mass);
        const zeta = THREE.MathUtils.clamp(0.84 * dampMult, 0.25, 1.35);
        const cNode = Math.max(this.baseDamping * dampMult, 2.0 * zeta * omegaN);
        vel.multiplyScalar(Math.exp(-cNode * subDt));

        // Physical branch speed ceiling (0.65 m/s -> zero wild whipping!)
        const speedSq = vel.lengthSq();
        if (speedSq > 0.65 * 0.65) {
          vel.multiplyScalar(0.65 / Math.sqrt(speedSq));
        }

        this.positions[i].addScaledVector(vel, subDt);

        if (this.positions[i].y < 0.085) {
          this.positions[i].y = 0.085;
          if (vel.y < 0) vel.y *= -0.15;
        }

        // Resolve smooth critically-damped XPBD non-penetration against ALL SolidCollisionPrimitives
        // (finger_pad, palm, wrist_cam, arm, HarvestBin, base, non-rest-overlapping trellis wires)
        // at BOTH node `positions[i]` AND segment midpoint `0.5*(positions[i-1] + positions[i])`!
        if (hasSolids) {
          const baseNodeR = this.nodeRadii[i];
          const midR = 0.5 * (this.nodeRadii[i - 1] + baseNodeR);
          for (let o = 0; o < solidObstacles!.length; o++) {
            const sol = solidObstacles![o];
            // Skip trellis wires on root segment so canes rooted near wires don't jitter
            if (sol.role === 'wire' && i <= 1) continue;

            const isRobotPart =
              sol.role === 'finger_pad' ||
              sol.role === 'palm' ||
              sol.role === 'wrist_cam' ||
              sol.role === 'arm';
            const padSkin = isRobotPart ? 0.0015 : sol.role === 'bin' || sol.role === 'base' ? 0.005 : 0.004;
            const nodeR = baseNodeR + padSkin;

            // 1. Node collision projection
            if (
              !sphereOutsideSolidAabb(this.positions[i], nodeR, o) &&
              evalSphereVsSolid(this.positions[i], nodeR, sol, _hitScratch)
            ) {
              if (
                sol.role === 'wire' &&
                evalSphereVsSolid(this.restPositions[i], nodeR + 0.025, sol, _hitRestScratch)
              ) {
                continue;
              }
              if (isRobotPart) robotHit = true;
              const pushFrac = isRobotPart ? 0.94 : sol.role === 'bin' || sol.role === 'base' ? 0.88 : 0.68;
              this.positions[i].addScaledVector(_hitScratch.normal, _hitScratch.penetration * pushFrac);
              // Kill inward normal velocity smoothly without adding spring bounce (zero whipping!)
              const vn = vel.dot(_hitScratch.normal);
              if (vn < 0) {
                vel.addScaledVector(_hitScratch.normal, -vn);
              }
            }

            // 2. Segment midpoint collision projection (prevents slender fingers slicing between cane/spur nodes!)
            if (isRobotPart) {
              _vMid.copy(this.positions[i - 1]).add(this.positions[i]).multiplyScalar(0.5);
              if (
                !sphereOutsideSolidAabb(_vMid, midR + 0.0015, o) &&
                evalSphereVsSolid(_vMid, midR + 0.0015, sol, _hitScratch)
              ) {
                robotHit = true;
                const pushDist = _hitScratch.penetration * 0.94;
                if (i - 1 >= 1) {
                  this.positions[i - 1].addScaledVector(_hitScratch.normal, pushDist * 0.45);
                  this.positions[i].addScaledVector(_hitScratch.normal, pushDist * 0.55);
                  const vnPrev = this.velocities[i - 1].dot(_hitScratch.normal);
                  if (vnPrev < 0) this.velocities[i - 1].addScaledVector(_hitScratch.normal, -vnPrev);
                } else {
                  this.positions[i].addScaledVector(_hitScratch.normal, pushDist);
                }
                const vnCurr = vel.dot(_hitScratch.normal);
                if (vnCurr < 0) vel.addScaledVector(_hitScratch.normal, -vnCurr);
              }
            }
          }
        } else if (obstacles && obstacles.length > 0) {
          // Legacy sphere fallback if no SolidCollisionPrimitives supplied
          const nodeR = this.nodeRadii[i];
          for (let o = 0; o < obstacles.length; o++) {
            const obs = obstacles[o];
            _vB.copy(this.positions[i]).sub(obs.center);
            const distSq = _vB.lengthSq();
            const minDist = obs.radius + nodeR;
            if (distSq < minDist * minDist && distSq > 1e-8) {
              const dist = Math.sqrt(distSq);
              const push = (minDist - dist) * 0.72;
              _vB.divideScalar(dist);
              this.positions[i].addScaledVector(_vB, push);
              vel.addScaledVector(_vB, (push / Math.max(0.004, subDt)) * 0.25);
              if (obs.velocity) {
                vel.addScaledVector(obs.velocity, 0.12);
              }
            }
          }
        }

        _vDir.copy(this.positions[i]).sub(this.positions[i - 1]);
        const segLenNow = _vDir.length();
        if (segLenNow > 1e-5) {
          _vDir.divideScalar(segLenNow);
          const prevAxis = _vC.copy(_up).applyQuaternion(_qFrame);
          _qStep.setFromUnitVectors(prevAxis, _vDir);
          _qFrame.premultiply(_qStep).normalize();
        }
      }

      // Exact inextensible segment-length projection (3 Gauss-Seidel passes + final robot non-penetration polish!)
      for (let iter = 0; iter < 3; iter++) {
        this.positions[0].copy(this.rootCurrPos);
        for (let i = 1; i < this.nodeCount; i++) {
          const pPrev = this.positions[i - 1];
          const pCurr = this.positions[i];
          _vA.copy(pCurr).sub(pPrev);
          const dist = _vA.length();
          if (dist < 1e-6) continue;
          const targetLen = this.segmentLengths[i - 1];
          const diff = (dist - targetLen) / dist;

          if (i === 1) {
            pCurr.addScaledVector(_vA, -diff);
          } else {
            const w0 = 1 / this.nodeMasses[i - 1];
            const w1 = 1 / this.nodeMasses[i];
            const wSum = w0 + w1;
            pPrev.addScaledVector(_vA, diff * (w0 / wSum) * 0.45);
            pCurr.addScaledVector(_vA, -diff * (w1 / wSum + (w0 / wSum) * 0.55));
          }
        }

        // Re-enforce robot solid clearance after length projection so segments never pull back into fingers!
        if (hasSolids && iter >= 1) {
          for (let i = 1; i < this.nodeCount; i++) {
            const nodeR = this.nodeRadii[i] + 0.0015;
            const midR = 0.5 * (this.nodeRadii[i - 1] + this.nodeRadii[i]) + 0.0015;
            for (let o = 0; o < solidObstacles!.length; o++) {
              const sol = solidObstacles![o];
              if (
                sol.role !== 'finger_pad' &&
                sol.role !== 'palm' &&
                sol.role !== 'wrist_cam' &&
                sol.role !== 'arm'
              ) {
                continue;
              }
              if (
                !sphereOutsideSolidAabb(this.positions[i], nodeR, o) &&
                evalSphereVsSolid(this.positions[i], nodeR, sol, _hitScratch)
              ) {
                this.positions[i].addScaledVector(_hitScratch.normal, _hitScratch.penetration * 0.96);
                robotHit = true;
              }
              _vMid.copy(this.positions[i - 1]).add(this.positions[i]).multiplyScalar(0.5);
              if (
                !sphereOutsideSolidAabb(_vMid, midR, o) &&
                evalSphereVsSolid(_vMid, midR, sol, _hitScratch)
              ) {
                robotHit = true;
                const pushDist = _hitScratch.penetration * 0.96;
                if (i - 1 >= 1) {
                  this.positions[i - 1].addScaledVector(_hitScratch.normal, pushDist * 0.45);
                  this.positions[i].addScaledVector(_hitScratch.normal, pushDist * 0.55);
                } else {
                  this.positions[i].addScaledVector(_hitScratch.normal, pushDist);
                }
              }
            }
          }
        }
      }

      // Robot non-penetration polish (Jacobi: each node / segment midpoint moves by the SUM of its escape vectors).
      // The sequential per-solid pushes above cannot leave a wedge: a cane node caught in the corner between the
      // wrist camera bridge and the palm shell was pushed out of one into the other, ending 2-12 mm inside and finally
      // popping through the wrist (E2E-2). Only acts on chains touching the robot (free motion is bit-identical).
      if (hasSolids && robotHit) {
        this.polishRobotClearance(solidObstacles!, true);
      }

      const postProjDamp = Math.exp(-3.5 * subDt);
      for (let i = 1; i < this.nodeCount; i++) {
        _vA.copy(this.positions[i]).sub(this.prevPositions[i]).divideScalar(subDt);
        this.velocities[i].lerp(_vA, 0.35).multiplyScalar(postProjDamp);
        const vSq = this.velocities[i].lengthSq();
        if (vSq > 0.65 * 0.65) {
          this.velocities[i].multiplyScalar(0.65 / Math.sqrt(vSq));
        }
      }
    }

    for (let i = 0; i < this.nodeCount; i++) {
      this.extForces[i].set(0, 0, 0);
    }

    this.updateFramesAndColliders();
  }

  private updateFramesAndColliders(): void {
    this.nodeFrames[0].copy(this.rootCurrQuat);
    let runningFrame = this.nodeFrames[0];
    let maxDefl = 0;

    const rootDeltaX = this.rootCurrPos.x - this.rootRestPos.x;
    const rootDeltaY = this.rootCurrPos.y - this.rootRestPos.y;
    const rootDeltaZ = this.rootCurrPos.z - this.rootRestPos.z;

    for (let i = 1; i < this.nodeCount; i++) {
      _vDir.copy(this.positions[i]).sub(this.positions[i - 1]);
      const len = _vDir.length();
      if (len > 1e-5) {
        _vDir.divideScalar(len);
        const prevAxis = _vC.copy(_up).applyQuaternion(runningFrame);
        _qStep.setFromUnitVectors(prevAxis, _vDir);
        this.nodeFrames[i].copy(runningFrame).premultiply(_qStep).normalize();
        runningFrame = this.nodeFrames[i];
      } else {
        this.nodeFrames[i].copy(runningFrame);
      }

      const dx = this.positions[i].x - (this.restPositions[i].x + rootDeltaX);
      const dy = this.positions[i].y - (this.restPositions[i].y + rootDeltaY);
      const dz = this.positions[i].z - (this.restPositions[i].z + rootDeltaZ);
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
      if (d > maxDefl) maxDefl = d;
    }
    this.maxDeflectionM = maxDefl;

    if (this.rapierSegments.length > 0 && this.physicsWorld?.ready) {
      for (let i = 0; i < this.rapierSegments.length; i++) {
        const seg = this.rapierSegments[i];
        const p0 = this.positions[seg.segIndex];
        const p1 = this.positions[seg.segIndex + 1];
        _vA.copy(p0).add(p1).multiplyScalar(0.5);
        _vDir.copy(p1).sub(p0);
        const len = _vDir.length();
        if (len > 1e-5) {
          _vDir.divideScalar(len);
          _qAlign.setFromUnitVectors(_up, _vDir);
          seg.body.setNextKinematicTranslation({ x: _vA.x, y: _vA.y, z: _vA.z });
          seg.body.setNextKinematicRotation({
            x: _qAlign.x,
            y: _qAlign.y,
            z: _qAlign.z,
            w: _qAlign.w,
          });
        }
      }
    }
  }

  /**
   * Rigidly translates the root anchor AND every node of this chain to follow an immediate parent-cane
   * displacement (preserves exact segment lengths with ZERO axial compression lock and ZERO velocity whip!).
   */
  public shiftRootImmediate(newRootPos: THREE.Vector3, newRootQuat: THREE.Quaternion): void {
    _vA.copy(newRootPos).sub(this.rootCurrPos);
    this.rootCurrPos.copy(newRootPos);
    this.rootCurrQuat.copy(newRootQuat);
    if (_vA.lengthSq() > 1e-12) {
      for (let i = 0; i < this.nodeCount; i++) {
        this.positions[i].add(_vA);
        this.prevPositions[i].add(_vA);
      }
    }
    this.updateFramesAndColliders();
  }

  /**
   * Direct smooth positional displacement at parameter t in [0, 1] (used when a finger hits a calyx/pedicel
   * or maxes out a berry's 55 deg pedicel swing, bending the entire parent spur & branch cleanly out of the way!).
   */
  public displaceAtParam(t: number, deltaWorld: THREE.Vector3): void {
    const lenSq = deltaWorld.lengthSq();
    if (lenSq < 1e-10) return;
    const clampedT = Math.max(0.05, Math.min(1, t));
    const segF = clampedT * (this.nodeCount - 1);
    const i0 = Math.max(1, Math.min(this.nodeCount - 1, Math.floor(segF)));
    const i1 = Math.min(this.nodeCount - 1, i0 + 1);
    const alpha = segF - Math.floor(segF);

    if (i0 === i1) {
      this.positions[i0].add(deltaWorld);
    } else {
      this.positions[i0].addScaledVector(deltaWorld, Math.max(0.25, 1 - alpha));
      this.positions[i1].addScaledVector(deltaWorld, Math.max(0.25, alpha));
    }

    // Preserve exact inextensible segment lengths cleanly without adding velocity whip!
    for (let iter = 0; iter < 2; iter++) {
      this.positions[0].copy(this.rootCurrPos);
      for (let i = 1; i < this.nodeCount; i++) {
        const pPrev = this.positions[i - 1];
        const pCurr = this.positions[i];
        _vA.copy(pCurr).sub(pPrev);
        const dist = _vA.length();
        if (dist < 1e-6) continue;
        const diff = (dist - this.segmentLengths[i - 1]) / dist;
        if (i === 1) {
          pCurr.addScaledVector(_vA, -diff);
        } else {
          pPrev.addScaledVector(_vA, diff * 0.35);
          pCurr.addScaledVector(_vA, -diff * 0.65);
        }
      }
    }
    this.updateFramesAndColliders();
  }

  /**
   * Lightweight post-displacement robot-solid clearance projection so flexing a spur for a berry/calyx
   * never nudges another node or midpoint of that spur back into a finger capsule!
   */
  public enforceSolidClearance(solidObstacles: SolidCollisionPrimitive[]): void {
    if (this.polishRobotClearance(solidObstacles, false)) {
      this.updateFramesAndColliders();
    }
  }

  /**
   * Jacobi robot-clearance polish: up to ROBOT_POLISH_PASSES passes; every node (and segment midpoint) touching a
   * robot part moves by the sum of its escape vectors (+1.5 mm skin), so wedges between two robot parts resolve
   * along their combined normal. `useStepAabbs`: inside step(), where `_solidAabbs` holds this frame's AABBs of
   * exactly `solidObstacles` (a cheap exact reject); outside step() a chain-AABB test is used instead.
   * Returns true if any node moved.
   */
  private polishRobotClearance(solidObstacles: SolidCollisionPrimitive[], useStepAabbs: boolean): boolean {
    let movedAny = false;
    // Chain AABB (+ max node radius + skin) for the reject outside step()
    let cMinX = Infinity, cMinY = Infinity, cMinZ = Infinity, cMaxX = -Infinity, cMaxY = -Infinity, cMaxZ = -Infinity;
    if (!useStepAabbs) {
      let rMax = 0;
      for (let i = 0; i < this.nodeCount; i++) {
        const p = this.positions[i];
        if (p.x < cMinX) cMinX = p.x;
        if (p.y < cMinY) cMinY = p.y;
        if (p.z < cMinZ) cMinZ = p.z;
        if (p.x > cMaxX) cMaxX = p.x;
        if (p.y > cMaxY) cMaxY = p.y;
        if (p.z > cMaxZ) cMaxZ = p.z;
        if (this.nodeRadii[i] > rMax) rMax = this.nodeRadii[i];
      }
      const pad = rMax + 0.0015 + 0.02;
      cMinX -= pad; cMinY -= pad; cMinZ -= pad; cMaxX += pad; cMaxY += pad; cMaxZ += pad;
    }
    for (let pass = 0; pass < ROBOT_POLISH_PASSES; pass++) {
      let moved = false;
      for (let i = 1; i < this.nodeCount; i++) {
        const nodeR = this.nodeRadii[i] + 0.0015;
        const midR = 0.5 * (this.nodeRadii[i - 1] + this.nodeRadii[i]) + 0.0015;
        _vMid.copy(this.positions[i - 1]).add(this.positions[i]).multiplyScalar(0.5);
        _vEscNode.set(0, 0, 0);
        _vEscMid.set(0, 0, 0);
        let hitNode = false;
        let hitMid = false;
        for (let o = 0; o < solidObstacles.length; o++) {
          const sol = solidObstacles[o];
          if (!isRobotSolid(sol)) continue;
          if (!useStepAabbs) {
            // capsule / box centre-extent reject against the chain AABB
            if (sol.kind === 'box' && sol.center && sol.halfExtents) {
              const e = Math.max(sol.halfExtents[0], sol.halfExtents[1], sol.halfExtents[2]) * 1.7321;
              if (sol.center[0] + e < cMinX || sol.center[0] - e > cMaxX || sol.center[1] + e < cMinY ||
                  sol.center[1] - e > cMaxY || sol.center[2] + e < cMinZ || sol.center[2] - e > cMaxZ) continue;
            } else if (sol.a && sol.b) {
              const r = sol.radius ?? 0.01;
              if (Math.max(sol.a[0], sol.b[0]) + r < cMinX || Math.min(sol.a[0], sol.b[0]) - r > cMaxX ||
                  Math.max(sol.a[1], sol.b[1]) + r < cMinY || Math.min(sol.a[1], sol.b[1]) - r > cMaxY ||
                  Math.max(sol.a[2], sol.b[2]) + r < cMinZ || Math.min(sol.a[2], sol.b[2]) - r > cMaxZ) continue;
            }
          }
          if (
            (!useStepAabbs || !sphereOutsideSolidAabb(this.positions[i], nodeR, o)) &&
            evalSphereVsSolid(this.positions[i], nodeR, sol, _hitScratch) &&
            _hitScratch.penetration > 1e-5
          ) {
            _vEscNode.addScaledVector(_hitScratch.normal, _hitScratch.penetration);
            hitNode = true;
          }
          if (
            (!useStepAabbs || !sphereOutsideSolidAabb(_vMid, midR, o)) &&
            evalSphereVsSolid(_vMid, midR, sol, _hitScratch) &&
            _hitScratch.penetration > 1e-5
          ) {
            _vEscMid.addScaledVector(_hitScratch.normal, _hitScratch.penetration);
            hitMid = true;
          }
        }
        if (hitNode) {
          this.positions[i].add(_vEscNode);
          moved = true;
        }
        if (hitMid) {
          if (i - 1 >= 1) {
            // Both ends move by the full escape: the midpoint leaves by the full amount (root node 0 stays fixed)
            this.positions[i - 1].add(_vEscMid);
            this.positions[i].add(_vEscMid);
          } else {
            this.positions[i].addScaledVector(_vEscMid, 2);
          }
          moved = true;
        }
      }
      if (!moved) break;
      movedAny = true;
    }
    return movedAny;
  }

  /**
   * Honest diagnostic check measuring exact millimeter penetration of every cane/spur node AND segment midpoint
   * (i = 1..nodeCount-1) against robot solids (finger_pad, palm, wrist_cam, arm).
   */
  public measureSolidPenetration(solidObstacles: SolidCollisionPrimitive[]): number {
    let maxPen = 0;
    for (let o = 0; o < solidObstacles.length; o++) {
      const sol = solidObstacles[o];
      if (
        sol.role !== 'finger_pad' &&
        sol.role !== 'palm' &&
        sol.role !== 'wrist_cam' &&
        sol.role !== 'arm'
      ) {
        continue;
      }
      for (let i = 1; i < this.nodeCount; i++) {
        if (evalSphereVsSolid(this.positions[i], this.nodeRadii[i], sol, _hitScratch)) {
          if (_hitScratch.penetration > maxPen) maxPen = _hitScratch.penetration;
        }
        _vMid.copy(this.positions[i - 1]).add(this.positions[i]).multiplyScalar(0.5);
        const midR = 0.5 * (this.nodeRadii[i - 1] + this.nodeRadii[i]);
        if (evalSphereVsSolid(_vMid, midR, sol, _hitScratch)) {
          if (_hitScratch.penetration > maxPen) maxPen = _hitScratch.penetration;
        }
      }
    }
    return maxPen;
  }

  public sampleAt(
    t: number,
    outPos: THREE.Vector3,
    outQuat?: THREE.Quaternion,
  ): number {
    const clampedT = THREE.MathUtils.clamp(t, 0, 1);
    const maxSeg = this.nodeCount - 1;
    const f = clampedT * maxSeg;
    const i1 = Math.min(maxSeg - 1, Math.floor(f));
    const u = f - i1;

    const p0 = this.positions[Math.max(0, i1 - 1)];
    const p1 = this.positions[i1];
    const p2 = this.positions[Math.min(maxSeg, i1 + 1)];
    const p3 = this.positions[Math.min(maxSeg, i1 + 2)];

    const u2 = u * u;
    const u3 = u2 * u;

    outPos.set(
      0.5 *
        (2 * p1.x +
          (-p0.x + p2.x) * u +
          (2 * p0.x - 5 * p1.x + 4 * p2.x - p3.x) * u2 +
          (-p0.x + 3 * p1.x - 3 * p2.x + p3.x) * u3),
      0.5 *
        (2 * p1.y +
          (-p0.y + p2.y) * u +
          (2 * p0.y - 5 * p1.y + 4 * p2.y - p3.y) * u2 +
          (-p0.y + 3 * p1.y - 3 * p2.y + p3.y) * u3),
      0.5 *
        (2 * p1.z +
          (-p0.z + p2.z) * u +
          (2 * p0.z - 5 * p1.z + 4 * p2.z - p3.z) * u2 +
          (-p0.z + 3 * p1.z - 3 * p2.z + p3.z) * u3),
    );

    if (outQuat) {
      outQuat.copy(this.nodeFrames[i1]).slerp(this.nodeFrames[Math.min(maxSeg, i1 + 1)], u);
    }

    return THREE.MathUtils.lerp(
      this.nodeRadii[i1],
      this.nodeRadii[Math.min(maxSeg, i1 + 1)],
      u,
    );
  }

  public dispose(): void {
    if (this.physicsWorld) {
      for (let i = 0; i < this.rapierSegments.length; i++) {
        const seg = this.rapierSegments[i];
        this.physicsWorld.unregisterColliderTag(seg.collider.handle);
        this.physicsWorld.removeRigidBody(seg.body);
      }
    }
    this.rapierSegments.length = 0;
  }
}
