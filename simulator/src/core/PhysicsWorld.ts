import RAPIER from '@dimforge/rapier3d-compat';
import type { ColliderTag, ContactInfo, IPhysicsWorld, Vec3Tuple } from '../types/sim';

// Singleton module-level init promise: prevents concurrent RAPIER.init() calls
// (e.g. React 19 StrictMode double-mount) from instantiating two WASM instances
// and overwriting global Rapier WASM memory pointers mid-flight!
let rapierInitPromise: Promise<void> | null = null;

/**
 * Rapier3D WASM wrapper providing deterministic fixed-timestep stepping,
 * collision group helpers, collider metadata tagging, and contact/force queries.
 */
export class PhysicsWorld implements IPhysicsWorld {
  private _ready = false;
  private _world: RAPIER.World | null = null;
  private _isStepping = false;
  private _accumulator = 0;
  private readonly _fixedDt = 1 / 120; // 120 Hz for thin berry/finger/bin stability
  private readonly _maxSubSteps = 6;   // 6/120 = 0.05s exact match to clampedDt under software WebGL
  private readonly _colliderTags = new Map<number, ColliderTag>();
  private readonly _removedBodies = new Set<number>();
  private readonly _removedColliders = new Set<number>();

  public get ready(): boolean {
    return this._ready;
  }

  public get rapier(): typeof RAPIER {
    return RAPIER;
  }

  public get world(): RAPIER.World {
    if (!this._world) {
      throw new Error('PhysicsWorld accessed before init() completed');
    }
    return this._world;
  }

  public get fixedDt(): number {
    return this._fixedDt;
  }

  public async init(): Promise<void> {
    if (this._ready && this._world) return;
    if (!rapierInitPromise) {
      rapierInitPromise = RAPIER.init();
    }
    await rapierInitPromise;
    if (this._ready && this._world) return;
    this._world = new RAPIER.World({ x: 0.0, y: -9.81, z: 0.0 });
    this._world.timestep = this._fixedDt;
    // Boost solver iterations slightly for crisp small-object bin stacking
    if (this._world.integrationParameters) {
      this._world.integrationParameters.numSolverIterations = 8;
      this._world.integrationParameters.numAdditionalFrictionIterations = 4;
    }
    this._ready = true;
  }

  public step(dtSec: number): void {
    if (!this._ready || !this._world || this._isStepping) return;
    const clampedDt = Math.min(Math.max(dtSec, 0), 0.05);
    this._accumulator += clampedDt;

    this._isStepping = true;
    try {
      let steps = 0;
      while (this._accumulator >= this._fixedDt && steps < this._maxSubSteps) {
        this._world.step();
        this._accumulator -= this._fixedDt;
        steps++;
      }
      // Avoid spiral of death if frame paused or tab throttled
      if (this._accumulator > this._fixedDt * this._maxSubSteps) {
        this._accumulator = 0;
      }
    } finally {
      this._isStepping = false;
    }
  }

  public registerColliderTag(handle: number, tag: ColliderTag): void {
    this._colliderTags.set(handle, tag);
    this._removedColliders.delete(handle);
  }

  public unregisterColliderTag(handle: number): void {
    this._colliderTags.delete(handle);
  }

  public getColliderTag(handle: number): ColliderTag | undefined {
    return this._colliderTags.get(handle);
  }

  public getContactsForCollider(handle: number): ContactInfo[] {
    if (!this._ready || !this._world || this._isStepping) return [];
    const collider = this._world.getCollider(handle);
    if (!collider) return [];

    // Collect partner handles first so we never nest contactPair() inside contactPairsWith()
    // (nested wasm-bindgen borrows trigger Rust RefCell aliasing errors!)
    const partnerHandles: number[] = [];
    this._world.contactPairsWith(collider, (otherCollider) => {
      partnerHandles.push(otherCollider.handle);
    });

    const results: ContactInfo[] = [];
    for (let i = 0; i < partnerHandles.length; i++) {
      const otherCollider = this._world.getCollider(partnerHandles[i]);
      if (otherCollider) {
        this.extractContactInfos(collider, otherCollider, results);
      }
    }
    return results;
  }

  public getContactsBetweenKinds(
    kindA: ColliderTag['kind'],
    kindB: ColliderTag['kind'],
  ): ContactInfo[] {
    if (!this._ready || !this._world || this._isStepping) return [];
    const pairs: Array<[number, number]> = [];
    const visitedPairs = new Set<string>();

    for (const [handle, tag] of this._colliderTags.entries()) {
      if (tag.kind !== kindA) continue;
      const col = this._world.getCollider(handle);
      if (!col) continue;
      this._world.contactPairsWith(col, (other) => {
        const otherTag = this._colliderTags.get(other.handle);
        if (!otherTag || otherTag.kind !== kindB) return;
        const key =
          handle < other.handle ? `${handle}:${other.handle}` : `${other.handle}:${handle}`;
        if (visitedPairs.has(key)) return;
        visitedPairs.add(key);
        pairs.push([handle, other.handle]);
      });
    }

    const results: ContactInfo[] = [];
    for (let i = 0; i < pairs.length; i++) {
      const colA = this._world.getCollider(pairs[i][0]);
      const colB = this._world.getCollider(pairs[i][1]);
      if (colA && colB) {
        this.extractContactInfos(colA, colB, results);
      }
    }
    return results;
  }

  public getAllContacts(): ContactInfo[] {
    if (!this._ready || !this._world || this._isStepping) return [];
    const pairs: Array<[number, number]> = [];
    const visitedPairs = new Set<string>();

    for (const handle of this._colliderTags.keys()) {
      const col = this._world.getCollider(handle);
      if (!col) continue;
      this._world.contactPairsWith(col, (other) => {
        const key =
          handle < other.handle ? `${handle}:${other.handle}` : `${other.handle}:${handle}`;
        if (visitedPairs.has(key)) return;
        visitedPairs.add(key);
        pairs.push([handle, other.handle]);
      });
    }

    const results: ContactInfo[] = [];
    for (let i = 0; i < pairs.length; i++) {
      const colA = this._world.getCollider(pairs[i][0]);
      const colB = this._world.getCollider(pairs[i][1]);
      if (colA && colB) {
        this.extractContactInfos(colA, colB, results);
      }
    }
    return results;
  }

  private extractContactInfos(
    colA: RAPIER.Collider,
    colB: RAPIER.Collider,
    out: ContactInfo[],
  ): void {
    if (!this._world) return;
    this._world.contactPair(colA, colB, (manifold, flipped) => {
      const count = manifold.numContacts();
      if (count <= 0) return;

      const normalVec = manifold.normal();
      const sign = flipped ? -1 : 1;
      const normal: Vec3Tuple = [normalVec.x * sign, normalVec.y * sign, normalVec.z * sign];
      const tagA = this._colliderTags.get(colA.handle);
      const tagB = this._colliderTags.get(colB.handle);

      const posA = colA.translation();
      const posB = colB.translation();

      for (let i = 0; i < count; i++) {
        const dist = manifold.contactDist(i);
        if (dist > 0.008) continue; // ignore separated speculative pairs
        const localPt = manifold.localContactPoint1(i);
        const pt: Vec3Tuple = localPt
          ? [posA.x + localPt.x, posA.y + localPt.y, posA.z + localPt.z]
          : [(posA.x + posB.x) * 0.5, (posA.y + posB.y) * 0.5, (posA.z + posB.z) * 0.5];

        const penetration = Math.max(0, -dist);
        let impulseForce = 0;
        try {
          const impulse = manifold.contactImpulse(i);
          if (Number.isFinite(impulse) && impulse > 0) {
            impulseForce = impulse / this._fixedDt;
          }
        } catch {
          // Some Rapier builds return 0 or throw for kinematic-kinematic manifolds
        }
        // Fallback penalty estimate for kinematic-kinematic or low-impulse contacts
        const penaltyForce = penetration * 450.0;
        const estimatedForceN = Math.max(impulseForce, penaltyForce);

        out.push({
          colliderA: colA.handle,
          colliderB: colB.handle,
          tagA,
          tagB,
          point: pt,
          normal,
          penetration,
          estimatedForceN,
        });
      }
    });
  }

  public removeRigidBody(body: RAPIER.RigidBody): void {
    if (!this._world || this._removedBodies.has(body.handle)) return;
    const numCols = body.numColliders();
    for (let i = 0; i < numCols; i++) {
      const col = body.collider(i);
      if (col) {
        this._colliderTags.delete(col.handle);
        this._removedColliders.add(col.handle);
      }
    }
    this._removedBodies.add(body.handle);
    try {
      this._world.removeRigidBody(body);
    } catch {
      // Ignore if already freed
    }
  }

  public removeCollider(collider: RAPIER.Collider): void {
    if (!this._world || this._removedColliders.has(collider.handle)) return;
    this._colliderTags.delete(collider.handle);
    this._removedColliders.add(collider.handle);
    try {
      this._world.removeCollider(collider, true);
    } catch {
      // Ignore if already freed
    }
  }

  public dispose(): void {
    this._colliderTags.clear();
    this._removedBodies.clear();
    this._removedColliders.clear();
    if (this._world) {
      this._world.free();
      this._world = null;
    }
    this._ready = false;
  }
}
