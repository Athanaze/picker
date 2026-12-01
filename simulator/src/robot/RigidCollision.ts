import type { RigidCollisionState, SolidCollisionPrimitive } from '../types/sim';

export type { RigidCollisionState };

export interface RigidPrimitiveSlot {
  id: string;
  role: string;
  isBox: boolean;
  fingerIndex: number; // -1 if not a finger phalanx
  // Broadphase world AABB
  minX: number;
  minY: number;
  minZ: number;
  maxX: number;
  maxY: number;
  maxZ: number;
  // Capsule fields (world space)
  ax: number;
  ay: number;
  az: number;
  bx: number;
  by: number;
  bz: number;
  radius: number;
  // OBB fields (world space): center, half-extents, and orthonormal local axes (u0, u1, u2)
  cx: number;
  cy: number;
  cz: number;
  hx: number;
  hy: number;
  hz: number;
  u0x: number;
  u0y: number;
  u0z: number;
  u1x: number;
  u1y: number;
  u1z: number;
  u2x: number;
  u2y: number;
  u2z: number;
}

export interface RigidContactHit {
  maxPenetrationM: number;
  contactRole: string | null;
  contactLink: string | null;
  /** Obstacle primitive id of the deepest (or blocking) robot/obstacle pair */
  contactObstacleId: string | null;
}

export function createRigidContactHit(): RigidContactHit {
  return { maxPenetrationM: 0, contactRole: null, contactLink: null, contactObstacleId: null };
}

function createEmptySlot(): RigidPrimitiveSlot {
  return {
    id: '',
    role: '',
    isBox: false,
    fingerIndex: -1,
    minX: 0,
    minY: 0,
    minZ: 0,
    maxX: 0,
    maxY: 0,
    maxZ: 0,
    ax: 0,
    ay: 0,
    az: 0,
    bx: 0,
    by: 0,
    bz: 0,
    radius: 0,
    cx: 0,
    cy: 0,
    cz: 0,
    hx: 0,
    hy: 0,
    hz: 0,
    u0x: 1,
    u0y: 0,
    u0z: 0,
    u1x: 0,
    u1y: 1,
    u1z: 0,
    u2x: 0,
    u2y: 0,
    u2z: 1,
  };
}

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

/** Pre-allocated scratch buffer for exact piecewise-quadratic segment-vs-AABB critical parameters */
const _slabTs = new Float64Array(8);

/** Quaternion scratch (x, y, z, w) handed to orientBoxSlot without boxing double arguments */
const _boxQuat = new Float64Array(4);

/** Fills an OBB slot's orthonormal axes (from `_boxQuat`) and tight world AABB (centre/half-extents already set) */
function orientBoxSlot(s: RigidPrimitiveSlot): void {
  const qx = _boxQuat[0];
  const qy = _boxQuat[1];
  const qz = _boxQuat[2];
  const qw = _boxQuat[3];
  // Normalize quaternion cleanly in scalar math (zero allocations)
  const qLenSq = qx * qx + qy * qy + qz * qz + qw * qw;
  let x = 0;
  let y = 0;
  let z = 0;
  let w = 1;
  if (qLenSq > 1e-12) {
    const invLen = 1 / Math.sqrt(qLenSq);
    x = qx * invLen;
    y = qy * invLen;
    z = qz * invLen;
    w = qw * invLen;
  }

  const x2 = x + x;
  const y2 = y + y;
  const z2 = z + z;
  const xx = x * x2;
  const xy = x * y2;
  const xz = x * z2;
  const yy = y * y2;
  const yz = y * z2;
  const zz = z * z2;
  const wx = w * x2;
  const wy = w * y2;
  const wz = w * z2;

  // Orthonormal columns of rotation matrix R(q)
  const u0x = 1 - (yy + zz);
  const u0y = xy + wz;
  const u0z = xz - wy;
  const u1x = xy - wz;
  const u1y = 1 - (xx + zz);
  const u1z = yz + wx;
  const u2x = xz + wy;
  const u2y = yz - wx;
  const u2z = 1 - (xx + yy);

  s.u0x = u0x;
  s.u0y = u0y;
  s.u0z = u0z;
  s.u1x = u1x;
  s.u1y = u1y;
  s.u1z = u1z;
  s.u2x = u2x;
  s.u2y = u2y;
  s.u2z = u2z;

  // Tight world-space AABB around OBB
  const hx = s.hx;
  const hy = s.hy;
  const hz = s.hz;
  const ex = Math.abs(u0x) * hx + Math.abs(u1x) * hy + Math.abs(u2x) * hz;
  const ey = Math.abs(u0y) * hx + Math.abs(u1y) * hy + Math.abs(u2y) * hz;
  const ez = Math.abs(u0z) * hx + Math.abs(u1z) * hy + Math.abs(u2z) * hz;
  s.minX = s.cx - ex;
  s.minY = s.cy - ey;
  s.minZ = s.cz - ez;
  s.maxX = s.cx + ex;
  s.maxY = s.cy + ey;
  s.maxZ = s.cz + ez;
}

/** Reusable zero-allocation pool of rigid primitives */
export class RigidColliderPool {
  public readonly items: RigidPrimitiveSlot[] = [];
  public count = 0;

  constructor(initialCapacity = 32) {
    for (let i = 0; i < initialCapacity; i++) {
      this.items.push(createEmptySlot());
    }
  }

  public clear(): void {
    this.count = 0;
  }

  private allocSlot(): RigidPrimitiveSlot {
    if (this.count >= this.items.length) {
      this.items.push(createEmptySlot());
    }
    return this.items[this.count++];
  }

  public pushCapsule(
    id: string,
    role: string,
    fingerIndex: number,
    ax: number,
    ay: number,
    az: number,
    bx: number,
    by: number,
    bz: number,
    radius: number,
  ): void {
    const s = this.allocSlot();
    s.id = id;
    s.role = role;
    s.isBox = false;
    s.fingerIndex = fingerIndex;
    s.ax = ax;
    s.ay = ay;
    s.az = az;
    s.bx = bx;
    s.by = by;
    s.bz = bz;
    s.radius = radius;
    s.minX = (ax < bx ? ax : bx) - radius;
    s.minY = (ay < by ? ay : by) - radius;
    s.minZ = (az < bz ? az : bz) - radius;
    s.maxX = (ax > bx ? ax : bx) + radius;
    s.maxY = (ay > by ? ay : by) + radius;
    s.maxZ = (az > bz ? az : bz) + radius;
  }

  /**
   * Capsule between the translations of two column-major 4×4 world matrices (`Matrix4.elements`).
   * Passing the element arrays instead of 6 scalar doubles avoids per-call HeapNumber boxing in the
   * per-sub-step robot collider refresh (zero garbage).
   */
  public pushCapsuleElems(
    id: string,
    role: string,
    fingerIndex: number,
    ea: ArrayLike<number>,
    eb: ArrayLike<number>,
    radius: number,
  ): void {
    this.pushCapsuleAt(id, role, fingerIndex, ea, 12, eb, 12, radius);
  }

  /** Capsule from endpoints stored at integer offsets `ia` / `ib` of two number arrays (no double arguments) */
  private pushCapsuleAt(
    id: string,
    role: string,
    fingerIndex: number,
    ea: ArrayLike<number>,
    ia: number,
    eb: ArrayLike<number>,
    ib: number,
    radius: number,
  ): void {
    const s = this.allocSlot();
    s.id = id;
    s.role = role;
    s.isBox = false;
    s.fingerIndex = fingerIndex;
    s.ax = ea[ia];
    s.ay = ea[ia + 1];
    s.az = ea[ia + 2];
    s.bx = eb[ib];
    s.by = eb[ib + 1];
    s.bz = eb[ib + 2];
    s.radius = radius;
    s.minX = (s.ax < s.bx ? s.ax : s.bx) - radius;
    s.minY = (s.ay < s.by ? s.ay : s.by) - radius;
    s.minZ = (s.az < s.bz ? s.az : s.bz) - radius;
    s.maxX = (s.ax > s.bx ? s.ax : s.bx) + radius;
    s.maxY = (s.ay > s.by ? s.ay : s.by) + radius;
    s.maxZ = (s.az > s.bz ? s.az : s.bz) + radius;
  }

  /** OBB centred at the translation of world matrix `e` with orientation `q` (zero-garbage variant of pushBox) */
  public pushBoxElems(
    id: string,
    role: string,
    fingerIndex: number,
    e: ArrayLike<number>,
    hx: number,
    hy: number,
    hz: number,
    q: { readonly x: number; readonly y: number; readonly z: number; readonly w: number },
  ): void {
    const s = this.allocSlot();
    s.id = id;
    s.role = role;
    s.isBox = true;
    s.fingerIndex = fingerIndex;
    s.cx = e[12];
    s.cy = e[13];
    s.cz = e[14];
    s.hx = hx;
    s.hy = hy;
    s.hz = hz;
    _boxQuat[0] = q.x;
    _boxQuat[1] = q.y;
    _boxQuat[2] = q.z;
    _boxQuat[3] = q.w;
    orientBoxSlot(s);
  }

  public pushBox(
    id: string,
    role: string,
    fingerIndex: number,
    cx: number,
    cy: number,
    cz: number,
    hx: number,
    hy: number,
    hz: number,
    qx: number,
    qy: number,
    qz: number,
    qw: number,
  ): void {
    const s = this.allocSlot();
    s.id = id;
    s.role = role;
    s.isBox = true;
    s.fingerIndex = fingerIndex;
    s.cx = cx;
    s.cy = cy;
    s.cz = cz;
    s.hx = hx;
    s.hy = hy;
    s.hz = hz;
    _boxQuat[0] = qx;
    _boxQuat[1] = qy;
    _boxQuat[2] = qz;
    _boxQuat[3] = qw;
    orientBoxSlot(s);
  }

  public loadFromSolidPrimitives(prims: readonly SolidCollisionPrimitive[]): void {
    this.count = 0;
    for (let i = 0; i < prims.length; i++) {
      const p = prims[i] as SolidCollisionPrimitive & { rigid?: boolean };
      // Skip primitives explicitly flagged non-rigid (soft/compliant scene parts)
      if (p.rigid === false) continue;

      if (p.kind === 'box' && p.center && p.halfExtents) {
        // Direct array -> slot writes (no per-primitive double boxing on the per-frame obstacle reload)
        const s = this.allocSlot();
        s.id = p.id;
        s.role = p.role;
        s.isBox = true;
        s.fingerIndex = p.fingerIndex ?? -1;
        s.cx = p.center[0];
        s.cy = p.center[1];
        s.cz = p.center[2];
        s.hx = p.halfExtents[0];
        s.hy = p.halfExtents[1];
        s.hz = p.halfExtents[2];
        const q = p.quat;
        _boxQuat[0] = q ? q[0] : 0;
        _boxQuat[1] = q ? q[1] : 0;
        _boxQuat[2] = q ? q[2] : 0;
        _boxQuat[3] = q ? q[3] : 1;
        orientBoxSlot(s);
      } else if (p.kind === 'capsule' && p.a && p.b && p.radius !== undefined && p.radius > 0) {
        this.pushCapsuleAt(p.id, p.role, p.fingerIndex ?? -1, p.a, 0, p.b, 0, p.radius);
      }
    }
  }
}

/**
 * Exact squared distance between the core segments of two capsule slots (zero allocations; reads the slot fields
 * directly so no double arguments are boxed when the helper is not inlined)
 */
function segmentSegmentDistSqSlots(c1: RigidPrimitiveSlot, c2: RigidPrimitiveSlot): number {
  const p1x = c1.ax;
  const p1y = c1.ay;
  const p1z = c1.az;
  const q1x = c1.bx;
  const q1y = c1.by;
  const q1z = c1.bz;
  const p2x = c2.ax;
  const p2y = c2.ay;
  const p2z = c2.az;
  const q2x = c2.bx;
  const q2y = c2.by;
  const q2z = c2.bz;
  const d1x = q1x - p1x;
  const d1y = q1y - p1y;
  const d1z = q1z - p1z;
  const d2x = q2x - p2x;
  const d2y = q2y - p2y;
  const d2z = q2z - p2z;
  const rx = p1x - p2x;
  const ry = p1y - p2y;
  const rz = p1z - p2z;

  const a = d1x * d1x + d1y * d1y + d1z * d1z;
  const e = d2x * d2x + d2y * d2y + d2z * d2z;
  const f = d2x * rx + d2y * ry + d2z * rz;

  let s = 0;
  let t = 0;
  if (a <= 1e-10 && e <= 1e-10) {
    return rx * rx + ry * ry + rz * rz;
  }
  if (a <= 1e-10) {
    t = clamp(f / e, 0, 1);
  } else {
    const c = d1x * rx + d1y * ry + d1z * rz;
    if (e <= 1e-10) {
      s = clamp(-c / a, 0, 1);
    } else {
      const b = d1x * d2x + d1y * d2y + d1z * d2z;
      const denom = a * e - b * b;
      s = denom > 1e-10 ? clamp((b * f - c * e) / denom, 0, 1) : 0;
      t = (b * s + f) / e;
      if (t < 0) {
        t = 0;
        s = clamp(-c / a, 0, 1);
      } else if (t > 1) {
        t = 1;
        s = clamp((b - c) / a, 0, 1);
      }
    }
  }

  const dx = rx + d1x * s - d2x * t;
  const dy = ry + d1y * s - d2y * t;
  const dz = rz + d1z * s - d2z * t;
  return dx * dx + dy * dy + dz * dz;
}

/**
 * Point-vs-box scratch (module-level, zero allocation): [0..2] box-local point, [3..5] half extents, [6] result.
 * The point/box helpers below take no double arguments and return nothing, so they never box HeapNumbers even
 * when V8 does not inline them into the (large) capsule-vs-box routine.
 */
const _pb = new Float64Array(7);

/** `_pb[6]` = squared distance from the box-local point `_pb[0..2]` to the box `±_pb[3..5]` */
function pointBoxDistSqLocal(): void {
  const px = _pb[0];
  const py = _pb[1];
  const pz = _pb[2];
  const hx = _pb[3];
  const hy = _pb[4];
  const hz = _pb[5];
  const dx = px < -hx ? -hx - px : px > hx ? px - hx : 0;
  const dy = py < -hy ? -hy - py : py > hy ? py - hy : 0;
  const dz = pz < -hz ? -hz - pz : pz > hz ? pz - hz : 0;
  _pb[6] = dx * dx + dy * dy + dz * dz;
}

/** `_pb[6]` = interior depth (>= 0) of the box-local point `_pb[0..2]` inside the box `±_pb[3..5]` */
function pointBoxInteriorDepthLocal(): void {
  const dx = _pb[3] - Math.abs(_pb[0]);
  const dy = _pb[4] - Math.abs(_pb[1]);
  const dz = _pb[5] - Math.abs(_pb[2]);
  const m = dx < dy ? dx : dy;
  const d = m < dz ? m : dz;
  _pb[6] = d > 0 ? d : 0;
}

/** Exact Capsule-vs-Capsule penetration depth (m, >= 0) */
export function capsuleVsCapsulePenetration(
  a: RigidPrimitiveSlot,
  b: RigidPrimitiveSlot,
): number {
  const sumR = a.radius + b.radius;
  const dSq = segmentSegmentDistSqSlots(a, b);
  if (dSq >= sumR * sumR) return 0;
  return sumR - Math.sqrt(Math.max(0, dSq));
}

/**
 * Exact Capsule-vs-OBB penetration depth (m, >= 0).
 * Handles both deep/thin-wall segment intersection (Liang-Barsky clip) and exact exterior
 * segment-vs-AABB closest distance via piecewise-quadratic slab-interval minimization.
 */
export function capsuleVsBoxPenetration(
  cap: RigidPrimitiveSlot,
  box: RigidPrimitiveSlot,
): number {
  // Transform segment endpoints into box local frame
  const dax = cap.ax - box.cx;
  const day = cap.ay - box.cy;
  const daz = cap.az - box.cz;
  const lax = dax * box.u0x + day * box.u0y + daz * box.u0z;
  const lay = dax * box.u1x + day * box.u1y + daz * box.u1z;
  const laz = dax * box.u2x + day * box.u2y + daz * box.u2z;

  const dbx = cap.bx - box.cx;
  const dby = cap.by - box.cy;
  const dbz = cap.bz - box.cz;
  const lbx = dbx * box.u0x + dby * box.u0y + dbz * box.u0z;
  const lby = dbx * box.u1x + dby * box.u1y + dbz * box.u1z;
  const lbz = dbx * box.u2x + dby * box.u2y + dbz * box.u2z;

  const dx = lbx - lax;
  const dy = lby - lay;
  const dz = lbz - laz;
  const hx = box.hx;
  const hy = box.hy;
  const hz = box.hz;
  const r = cap.radius;
  _pb[3] = hx;
  _pb[4] = hy;
  _pb[5] = hz;

  // Step 1: Exact 3-slab Liang-Barsky clip — checks if segment axis intersects box interior/surface
  let tEnter = 0;
  let tExit = 1;
  let intersects = true;

  // X slab
  if (Math.abs(dx) <= 1e-10) {
    if (lax < -hx || lax > hx) intersects = false;
  } else {
    const inv = 1 / dx;
    let t0 = (-hx - lax) * inv;
    let t1 = (hx - lax) * inv;
    if (t0 > t1) {
      const tmp = t0;
      t0 = t1;
      t1 = tmp;
    }
    if (t0 > tEnter) tEnter = t0;
    if (t1 < tExit) tExit = t1;
    if (tEnter > tExit) intersects = false;
  }

  // Y slab
  if (intersects) {
    if (Math.abs(dy) <= 1e-10) {
      if (lay < -hy || lay > hy) intersects = false;
    } else {
      const inv = 1 / dy;
      let t0 = (-hy - lay) * inv;
      let t1 = (hy - lay) * inv;
      if (t0 > t1) {
        const tmp = t0;
        t0 = t1;
        t1 = tmp;
      }
      if (t0 > tEnter) tEnter = t0;
      if (t1 < tExit) tExit = t1;
      if (tEnter > tExit) intersects = false;
    }
  }

  // Z slab
  if (intersects) {
    if (Math.abs(dz) <= 1e-10) {
      if (laz < -hz || laz > hz) intersects = false;
    } else {
      const inv = 1 / dz;
      let t0 = (-hz - laz) * inv;
      let t1 = (hz - laz) * inv;
      if (t0 > t1) {
        const tmp = t0;
        t0 = t1;
        t1 = tmp;
      }
      if (t0 > tEnter) tEnter = t0;
      if (t1 < tExit) tExit = t1;
      if (tEnter > tExit) intersects = false;
    }
  }

  if (intersects) {
    // Segment axis passes into/through box: evaluate exact peak interior depth on [tEnter, tExit]
    const tMid = 0.5 * (tEnter + tExit);
    _pb[0] = lax + dx * tMid;
    _pb[1] = lay + dy * tMid;
    _pb[2] = laz + dz * tMid;
    pointBoxInteriorDepthLocal();
    let maxIn = _pb[6];
    _pb[0] = lax + dx * tEnter;
    _pb[1] = lay + dy * tEnter;
    _pb[2] = laz + dz * tEnter;
    pointBoxInteriorDepthLocal();
    if (_pb[6] > maxIn) maxIn = _pb[6];
    _pb[0] = lax + dx * tExit;
    _pb[1] = lay + dy * tExit;
    _pb[2] = laz + dz * tExit;
    pointBoxInteriorDepthLocal();
    if (_pb[6] > maxIn) maxIn = _pb[6];

    // Also probe center-plane crossings inside [tEnter, tExit] for deepest point
    if (Math.abs(dx) > 1e-10) {
      const tz0 = clamp(-lax / dx, tEnter, tExit);
      _pb[0] = lax + dx * tz0;
      _pb[1] = lay + dy * tz0;
      _pb[2] = laz + dz * tz0;
      pointBoxInteriorDepthLocal();
      if (_pb[6] > maxIn) maxIn = _pb[6];
    }
    if (Math.abs(dy) > 1e-10) {
      const tz0 = clamp(-lay / dy, tEnter, tExit);
      _pb[0] = lax + dx * tz0;
      _pb[1] = lay + dy * tz0;
      _pb[2] = laz + dz * tz0;
      pointBoxInteriorDepthLocal();
      if (_pb[6] > maxIn) maxIn = _pb[6];
    }
    if (Math.abs(dz) > 1e-10) {
      const tz0 = clamp(-laz / dz, tEnter, tExit);
      _pb[0] = lax + dx * tz0;
      _pb[1] = lay + dy * tz0;
      _pb[2] = laz + dz * tz0;
      pointBoxInteriorDepthLocal();
      if (_pb[6] > maxIn) maxIn = _pb[6];
    }
    return r + maxIn;
  }

  // Step 2: Segment is outside box — exact piecewise-quadratic minimization over slab-split intervals
  let n = 0;
  _slabTs[n++] = 0;
  _slabTs[n++] = 1;

  if (Math.abs(dx) > 1e-10) {
    const t0 = (-hx - lax) / dx;
    if (t0 > 0 && t0 < 1) _slabTs[n++] = t0;
    const t1 = (hx - lax) / dx;
    if (t1 > 0 && t1 < 1) _slabTs[n++] = t1;
  }
  if (Math.abs(dy) > 1e-10) {
    const t0 = (-hy - lay) / dy;
    if (t0 > 0 && t0 < 1) _slabTs[n++] = t0;
    const t1 = (hy - lay) / dy;
    if (t1 > 0 && t1 < 1) _slabTs[n++] = t1;
  }
  if (Math.abs(dz) > 1e-10) {
    const t0 = (-hz - laz) / dz;
    if (t0 > 0 && t0 < 1) _slabTs[n++] = t0;
    const t1 = (hz - laz) / dz;
    if (t1 > 0 && t1 < 1) _slabTs[n++] = t1;
  }

  // In-place insertion sort on n <= 8 critical points
  for (let i = 1; i < n; i++) {
    const key = _slabTs[i];
    let j = i - 1;
    while (j >= 0 && _slabTs[j] > key) {
      _slabTs[j + 1] = _slabTs[j];
      j--;
    }
    _slabTs[j + 1] = key;
  }

  _pb[0] = lax;
  _pb[1] = lay;
  _pb[2] = laz;
  pointBoxDistSqLocal();
  let bestDistSq = _pb[6];
  _pb[0] = lbx;
  _pb[1] = lby;
  _pb[2] = lbz;
  pointBoxDistSqLocal();
  if (_pb[6] < bestDistSq) bestDistSq = _pb[6];

  for (let i = 0; i < n - 1; i++) {
    const tA = _slabTs[i];
    const tB = _slabTs[i + 1];
    if (tB - tA <= 1e-9) continue;

    const tMid = 0.5 * (tA + tB);
    const mx = lax + dx * tMid;
    const my = lay + dy * tMid;
    const mz = laz + dz * tMid;

    let quadA = 0;
    let quadB = 0;
    if (mx < -hx) {
      quadA += dx * dx;
      quadB += dx * (lax + hx);
    } else if (mx > hx) {
      quadA += dx * dx;
      quadB += dx * (lax - hx);
    }
    if (my < -hy) {
      quadA += dy * dy;
      quadB += dy * (lay + hy);
    } else if (my > hy) {
      quadA += dy * dy;
      quadB += dy * (lay - hy);
    }
    if (mz < -hz) {
      quadA += dz * dz;
      quadB += dz * (laz + hz);
    } else if (mz > hz) {
      quadA += dz * dz;
      quadB += dz * (laz - hz);
    }

    const tStar = quadA > 1e-12 ? clamp(-quadB / quadA, tA, tB) : tMid;
    _pb[0] = lax + dx * tStar;
    _pb[1] = lay + dy * tStar;
    _pb[2] = laz + dz * tStar;
    pointBoxDistSqLocal();
    if (_pb[6] < bestDistSq) bestDistSq = _pb[6];
  }

  if (bestDistSq >= r * r) return 0;
  return r - Math.sqrt(Math.max(0, bestDistSq));
}

/**
 * SAT scratch (module-level, zero allocation): [0..2] centre offset B - A, [3..5] candidate axis, [6] running min
 * overlap. Axes travel through this Float64Array instead of double arguments/returns, so the 15 per-pair axis tests
 * never box HeapNumbers when the helper is not inlined.
 */
const _sat = new Float64Array(7);
/** Face axes of A (u0, u1, u2) then B (u0, u1, u2), 18 components */
const _satAxes = new Float64Array(18);

/** Tests the axis in `_sat[3..5]`: true if it separates A and B, else folds its overlap into `_sat[6]` */
function satAxisSeparated(a: RigidPrimitiveSlot, b: RigidPrimitiveSlot, alreadyUnit: boolean): boolean {
  let nx = _sat[3];
  let ny = _sat[4];
  let nz = _sat[5];
  if (!alreadyUnit) {
    const lenSq = nx * nx + ny * ny + nz * nz;
    if (lenSq < 1e-8) return false; // Near-parallel edges; skip degenerate axis
    const invLen = 1 / Math.sqrt(lenSq);
    nx *= invLen;
    ny *= invLen;
    nz *= invLen;
  }

  const rA =
    a.hx * Math.abs(a.u0x * nx + a.u0y * ny + a.u0z * nz) +
    a.hy * Math.abs(a.u1x * nx + a.u1y * ny + a.u1z * nz) +
    a.hz * Math.abs(a.u2x * nx + a.u2y * ny + a.u2z * nz);
  const rB =
    b.hx * Math.abs(b.u0x * nx + b.u0y * ny + b.u0z * nz) +
    b.hy * Math.abs(b.u1x * nx + b.u1y * ny + b.u1z * nz) +
    b.hz * Math.abs(b.u2x * nx + b.u2y * ny + b.u2z * nz);
  const dist = Math.abs(_sat[0] * nx + _sat[1] * ny + _sat[2] * nz);
  const ov = rA + rB - dist;
  if (ov <= 0) return true;
  if (ov < _sat[6]) _sat[6] = ov;
  return false;
}

/** Exact 15-axis SAT OBB-vs-OBB penetration depth (m, >= 0; strictly zero heap allocations) */
export function boxVsBoxPenetration(
  a: RigidPrimitiveSlot,
  b: RigidPrimitiveSlot,
): number {
  _sat[0] = b.cx - a.cx;
  _sat[1] = b.cy - a.cy;
  _sat[2] = b.cz - a.cz;
  _sat[6] = Infinity;
  const ax = _satAxes;
  ax[0] = a.u0x;
  ax[1] = a.u0y;
  ax[2] = a.u0z;
  ax[3] = a.u1x;
  ax[4] = a.u1y;
  ax[5] = a.u1z;
  ax[6] = a.u2x;
  ax[7] = a.u2y;
  ax[8] = a.u2z;
  ax[9] = b.u0x;
  ax[10] = b.u0y;
  ax[11] = b.u0z;
  ax[12] = b.u1x;
  ax[13] = b.u1y;
  ax[14] = b.u1z;
  ax[15] = b.u2x;
  ax[16] = b.u2y;
  ax[17] = b.u2z;

  // 3 face normals of A, then 3 face normals of B
  for (let k = 0; k < 18; k += 3) {
    _sat[3] = ax[k];
    _sat[4] = ax[k + 1];
    _sat[5] = ax[k + 2];
    if (satAxisSeparated(a, b, true)) return 0;
  }

  // 9 edge-cross axes Ai × Bj
  for (let i = 0; i < 9; i += 3) {
    for (let j = 9; j < 18; j += 3) {
      _sat[3] = ax[i + 1] * ax[j + 2] - ax[i + 2] * ax[j + 1];
      _sat[4] = ax[i + 2] * ax[j] - ax[i] * ax[j + 2];
      _sat[5] = ax[i] * ax[j + 1] - ax[i + 1] * ax[j];
      if (satAxisSeparated(a, b, false)) return 0;
    }
  }

  const minOverlap = _sat[6];
  return Number.isFinite(minOverlap) ? minOverlap : 0;
}

/** Exact primitive-vs-primitive penetration depth with O(1) AABB broadphase rejection */
export function evalPrimitivePairPenetration(
  a: RigidPrimitiveSlot,
  b: RigidPrimitiveSlot,
): number {
  if (
    a.maxX < b.minX ||
    a.minX > b.maxX ||
    a.maxY < b.minY ||
    a.minY > b.maxY ||
    a.maxZ < b.minZ ||
    a.minZ > b.maxZ
  ) {
    return 0;
  }

  if (a.isBox) {
    return b.isBox ? boxVsBoxPenetration(a, b) : capsuleVsBoxPenetration(b, a);
  }
  return b.isBox ? capsuleVsBoxPenetration(a, b) : capsuleVsCapsulePenetration(a, b);
}

/**
 * Evaluates maximum penetration across all robot links against all rigid obstacles (zero allocations).
 * Automatically excludes `so101_base` against the chassis / pedestal plate it is bolted to.
 * With a `guard`, every (robot collider, obstacle) pair is additionally checked against its own
 * non-deepening limit (see {@link RigidPairGuard}) and `guard.violated` reports the result.
 */
export function evalRobotPoolVsRigidObstacles(
  robotPool: RigidColliderPool,
  obstaclePool: RigidColliderPool,
  outHit: RigidContactHit,
  guard?: RigidPairGuard | null,
): number {
  if (guard) return guard.evaluate(robotPool, obstaclePool, outHit);
  outHit.maxPenetrationM = 0;
  outHit.contactRole = null;
  outHit.contactLink = null;
  outHit.contactObstacleId = null;

  const rCount = robotPool.count;
  const oCount = obstaclePool.count;
  if (rCount === 0 || oCount === 0) return 0;

  const rItems = robotPool.items;
  const oItems = obstaclePool.items;

  for (let i = 0; i < rCount; i++) {
    const r = rItems[i];
    const isArmBase = r.id === 'so101_base';

    for (let j = 0; j < oCount; j++) {
      const o = oItems[j];
      // Exclude arm's own fixed base link against the chassis/pedestal it is bolted to
      if (isArmBase && (o.role === 'base' || o.role === 'pedestal')) continue;

      const pen = evalPrimitivePairPenetration(r, o);
      if (pen > outHit.maxPenetrationM) {
        outHit.maxPenetrationM = pen;
        outHit.contactRole = o.role;
        outHit.contactLink = r.id;
        outHit.contactObstacleId = o.id;
      }
    }
  }

  return outHit.maxPenetrationM;
}

/** Pair classes tracked by {@link RigidPairGuard} */
const PAIR_FREE = 0;
const PAIR_DEEP = 1;
const PAIR_SLACK = 2;

/**
 * Zero-allocation per-(robot collider, obstacle) non-deepening rule for rigid motion sweeps.
 *
 * `begin()` evaluates the START pose and classifies every pair:
 * - FREE  (start <= tolerance): blocked as soon as it exceeds the 0.8 mm tolerance (approach contacts settle <= tol);
 * - DEEP  (start > tolerance, e.g. after a platform heave): may only stay level or get shallower — never deeper than
 *   its own start and never deeper than its previous accepted sample (+0.1 µm float noise);
 * - SLACK (escape mode only, resting contact in (slackFloor, slackCap]): may rise to the absolute `slackCapM` while the
 *   caller traverses a lookahead-validated escape path.
 * Because the rule is per pair, one deep contact can never "license" another link to sink into a different
 * obstacle (no global-max masking). Only pairs above the floor are tracked, so the per-sample cost is one
 * byte lookup per pair. `accept()` commits the last evaluation, `rebase()` makes the last accepted pose the new
 * start (per-joint slide legs) and `restore()` rewinds a lookahead to the start.
 */
export class RigidPairGuard {
  public readonly tolM: number;
  public readonly epsM: number;
  /** Absolute penetration cap for SLACK pairs (escape mode) */
  public slackCapM: number;
  /** Resting-contact floor: pairs deeper than this become SLACK in escape mode */
  public slackFloorM: number;
  /** Last evaluate(): true if any pair broke its limit */
  public violated = false;
  /** Last evaluate(): the pair that broke its limit by the largest margin */
  public readonly violHit: RigidContactHit = createRigidContactHit();
  /** Last evaluate(): number of SLACK pairs still deeper than min(start, tolerance) */
  public slackAboveRef = 0;
  /** Last begin(): number of pairs classified SLACK */
  public slackCount = 0;

  private stride = 0;
  private rows = 0;
  private flags = new Uint8Array(0);
  private startPen = new Float64Array(0);
  private lastPen = new Float64Array(0);
  private curPen = new Float64Array(0);
  private list = new Int32Array(0);
  private listCount = 0;

  constructor(tolM: number, epsM: number, slackCapM = tolM, slackFloorM = tolM, rows = 24, stride = 64) {
    this.tolM = tolM;
    this.epsM = epsM;
    this.slackCapM = slackCapM;
    this.slackFloorM = slackFloorM;
    this.allocate(rows, stride);
  }

  private allocate(rows: number, stride: number): void {
    this.rows = rows;
    this.stride = stride;
    const n = rows * stride;
    this.flags = new Uint8Array(n);
    this.startPen = new Float64Array(n);
    this.lastPen = new Float64Array(n);
    this.curPen = new Float64Array(n);
    this.list = new Int32Array(n);
    this.listCount = 0;
  }

  /** Number of pairs currently tracked (DEEP or SLACK) */
  public get trackedCount(): number {
    return this.listCount;
  }

  /** Full evaluation of the start pose + pair classification. Returns the global max penetration. */
  public begin(
    robotPool: RigidColliderPool,
    obstaclePool: RigidColliderPool,
    outHit: RigidContactHit,
    slackMode: boolean,
  ): number {
    for (let k = 0; k < this.listCount; k++) this.flags[this.list[k]] = PAIR_FREE;
    this.listCount = 0;
    this.slackCount = 0;
    this.violated = false;
    outHit.maxPenetrationM = 0;
    outHit.contactRole = null;
    outHit.contactLink = null;
    outHit.contactObstacleId = null;

    const rCount = robotPool.count;
    const oCount = obstaclePool.count;
    if (rCount === 0 || oCount === 0) return 0;
    if (rCount > this.rows || oCount > this.stride) {
      // One-off growth (pool sizes are fixed after scene load)
      this.allocate(Math.max(rCount, this.rows), Math.max(oCount, this.stride));
    }

    const floor = slackMode ? this.slackFloorM : this.tolM;
    const rItems = robotPool.items;
    const oItems = obstaclePool.items;
    const stride = this.stride;
    for (let i = 0; i < rCount; i++) {
      const r = rItems[i];
      const isArmBase = r.id === 'so101_base';
      const row = i * stride;
      for (let j = 0; j < oCount; j++) {
        const o = oItems[j];
        if (isArmBase && (o.role === 'base' || o.role === 'pedestal')) continue;
        const pen = evalPrimitivePairPenetration(r, o);
        if (pen > outHit.maxPenetrationM) {
          outHit.maxPenetrationM = pen;
          outHit.contactRole = o.role;
          outHit.contactLink = r.id;
          outHit.contactObstacleId = o.id;
        }
        if (pen > floor) {
          const idx = row + j;
          const slack = slackMode && pen <= this.slackCapM;
          this.flags[idx] = slack ? PAIR_SLACK : PAIR_DEEP;
          if (slack) this.slackCount++;
          this.startPen[idx] = pen;
          this.lastPen[idx] = pen;
          this.curPen[idx] = pen;
          this.list[this.listCount++] = idx;
        }
      }
    }
    return outHit.maxPenetrationM;
  }

  /** Guarded evaluation of the current pose: global max into `outHit`, per-pair limits into `violated`/`violHit` */
  public evaluate(robotPool: RigidColliderPool, obstaclePool: RigidColliderPool, outHit: RigidContactHit): number {
    outHit.maxPenetrationM = 0;
    outHit.contactRole = null;
    outHit.contactLink = null;
    outHit.contactObstacleId = null;
    this.violated = false;
    this.slackAboveRef = 0;
    let worstExcess = -1;

    const rCount = robotPool.count;
    const oCount = obstaclePool.count;
    if (rCount === 0 || oCount === 0) return 0;
    const tol = this.tolM;
    const flags = this.flags;
    const stride = this.stride;
    const canIndex = rCount <= this.rows && oCount <= stride;
    const rItems = robotPool.items;
    const oItems = obstaclePool.items;

    if (this.listCount === 0 || !canIndex) {
      // Fast path (common case): every pair is FREE, so the rule is simply "nothing deeper than tolerance"
      for (let i = 0; i < rCount; i++) {
        const r = rItems[i];
        const isArmBase = r.id === 'so101_base';
        for (let j = 0; j < oCount; j++) {
          const o = oItems[j];
          if (isArmBase && (o.role === 'base' || o.role === 'pedestal')) continue;
          const pen = evalPrimitivePairPenetration(r, o);
          if (pen > outHit.maxPenetrationM) {
            outHit.maxPenetrationM = pen;
            outHit.contactRole = o.role;
            outHit.contactLink = r.id;
            outHit.contactObstacleId = o.id;
          }
          if (pen > tol && pen - tol > worstExcess) {
            worstExcess = pen - tol;
            this.violated = true;
            this.violHit.maxPenetrationM = pen;
            this.violHit.contactRole = o.role;
            this.violHit.contactLink = r.id;
            this.violHit.contactObstacleId = o.id;
          }
        }
      }
      return outHit.maxPenetrationM;
    }

    for (let i = 0; i < rCount; i++) {
      const r = rItems[i];
      const isArmBase = r.id === 'so101_base';
      const row = i * stride;
      for (let j = 0; j < oCount; j++) {
        const o = oItems[j];
        if (isArmBase && (o.role === 'base' || o.role === 'pedestal')) continue;
        const pen = evalPrimitivePairPenetration(r, o);
        if (pen > outHit.maxPenetrationM) {
          outHit.maxPenetrationM = pen;
          outHit.contactRole = o.role;
          outHit.contactLink = r.id;
          outHit.contactObstacleId = o.id;
        }
        const idx = row + j;
        const fl = flags[idx];
        let excess = -1;
        if (fl === PAIR_FREE) {
          if (pen > tol) excess = pen - tol;
        } else {
          this.curPen[idx] = pen;
          if (fl === PAIR_DEEP) {
            if (pen > tol) {
              const ref = this.startPen[idx];
              const last = this.lastPen[idx] + this.epsM;
              if (pen > ref) excess = pen - ref;
              else if (pen > last) excess = pen - last;
            }
          } else {
            const ref = this.startPen[idx] < tol ? this.startPen[idx] : tol;
            if (pen > ref + this.epsM) this.slackAboveRef++;
            if (pen > this.slackCapM) excess = pen - this.slackCapM;
          }
        }
        if (excess >= 0) {
          this.violated = true;
          if (excess > worstExcess) {
            worstExcess = excess;
            this.violHit.maxPenetrationM = pen;
            this.violHit.contactRole = o.role;
            this.violHit.contactLink = r.id;
            this.violHit.contactObstacleId = o.id;
          }
        }
      }
    }
    return outHit.maxPenetrationM;
  }

  /** Commit the last evaluate() as the newest accepted sample */
  public accept(): void {
    for (let k = 0; k < this.listCount; k++) {
      const idx = this.list[k];
      this.lastPen[idx] = this.curPen[idx];
    }
  }

  /** Re-anchor at the last accepted pose: DEEP pairs that came back to tolerance become FREE */
  public rebase(): void {
    let w = 0;
    for (let k = 0; k < this.listCount; k++) {
      const idx = this.list[k];
      const pen = this.lastPen[idx];
      this.startPen[idx] = pen;
      this.curPen[idx] = pen;
      if (this.flags[idx] === PAIR_DEEP && pen <= this.tolM) {
        this.flags[idx] = PAIR_FREE;
        continue;
      }
      this.list[w++] = idx;
    }
    this.listCount = w;
  }

  /** Rewind accepted samples to the start pose (after a lookahead probe) */
  public restore(): void {
    for (let k = 0; k < this.listCount; k++) {
      const idx = this.list[k];
      this.lastPen[idx] = this.startPen[idx];
      this.curPen[idx] = this.startPen[idx];
    }
  }
}
