import * as THREE from 'three';
import {
  DEFAULT_PLANT_PHYSICS_CONFIG,
  isLegacyTracePlantConfig,
  PLANTATION_PRESETS,
  SCENE_LAYOUT,
  type BerryInfo,
  type DebugContactPoint,
  type FingerContactFeedback,
  type FingerName,
  type HarvestStats,
  type IPhysicsWorld,
  type IPlantSystemModule,
  type IWindField,
  type PlantPenetrationStats,
  type PlantPhysicsConfig,
  type SolidCollisionPrimitive,
  type WorldPose,
} from '../types/sim';
import type { PlantReplaySnapshot } from '../types/trace';
import { createRng } from './FoliageTextures';
import { type ObstacleSphere } from './CanePhysics';
import {
  getSharedPlantAssets,
  RaspberryPlant,
  setSharedPlantWetness,
} from './RaspberryPlant';
import {
  RaspberryFruit,
  updateSharedFruitAmbientScale,
  updateSharedFruitSunLighting,
} from './RaspberryFruit';

// ============================================================================
// Animated Crimson Raspberry Juice Droplet Burst System (On Berry Rupture!)
// ============================================================================

interface JuiceDroplet {
  active: boolean;
  pos: THREE.Vector3;
  vel: THREE.Vector3;
  age: number;
  maxAge: number;
  scale: number;
}

const _jM4 = new THREE.Matrix4();
const _jQ = new THREE.Quaternion();
const _jS = new THREE.Vector3();
const _jUp = new THREE.Vector3(0, 1, 0);
const _jDir = new THREE.Vector3();
const _jOrthoA = new THREE.Vector3();
const _jOrthoB = new THREE.Vector3();

class JuiceDropletBurstSystem {
  public readonly mesh: THREE.InstancedMesh;
  private readonly geo: THREE.BufferGeometry;
  private readonly mat: THREE.MeshPhysicalMaterial;
  private readonly droplets: JuiceDroplet[] = [];
  private readonly maxDroplets = 96;
  private cursor = 0;

  constructor() {
    this.geo = new THREE.SphereGeometry(0.0022, 6, 5);
    this.mat = new THREE.MeshPhysicalMaterial({
      color: 0x8c031c,
      roughness: 0.14,
      metalness: 0.0,
      clearcoat: 0.65,
      clearcoatRoughness: 0.12,
      envMapIntensity: 0.35,
    });
    this.mesh = new THREE.InstancedMesh(this.geo, this.mat, this.maxDroplets);
    this.mesh.castShadow = false;
    this.mesh.receiveShadow = false;
    this.mesh.frustumCulled = false;

    const zeroM = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < this.maxDroplets; i++) {
      this.droplets.push({
        active: false,
        pos: new THREE.Vector3(0, -10, 0),
        vel: new THREE.Vector3(),
        age: 0,
        maxAge: 2.5,
        scale: 1,
      });
      this.mesh.setMatrixAt(i, zeroM);
    }
    this.mesh.instanceMatrix.needsUpdate = true;
  }

  /**
   * Emits 18 glossy dark-crimson raspberry juice droplets bursting outward perpendicular
   * to the finger crush axis!
   */
  public emitBurst(worldPos: THREE.Vector3, pinchAxis: THREE.Vector3): void {
    _jDir.copy(pinchAxis);
    if (_jDir.lengthSq() < 1e-4) _jDir.set(1, 0, 0);
    _jDir.normalize();

    // Orthonormal plane perpendicular to the finger pinch axis (where squeezed juice jets out!)
    const ref = Math.abs(_jDir.y) < 0.9 ? _jUp : new THREE.Vector3(1, 0, 0);
    _jOrthoA.crossVectors(_jDir, ref).normalize();
    _jOrthoB.crossVectors(_jDir, _jOrthoA).normalize();

    const burstCount = 18;
    for (let i = 0; i < burstCount; i++) {
      const d = this.droplets[this.cursor];
      this.cursor = (this.cursor + 1) % this.maxDroplets;

      const ang = (i / burstCount) * Math.PI * 2 + Math.random() * 0.45;
      const radialSpeed = 0.28 + Math.random() * 0.52;
      const axialSpread = (Math.random() - 0.5) * 0.14;

      d.active = true;
      d.age = 0;
      d.maxAge = 2.4 + Math.random() * 1.4;
      d.scale = 0.65 + Math.random() * 0.85;
      d.pos.copy(worldPos)
        .addScaledVector(_jOrthoA, Math.cos(ang) * 0.006)
        .addScaledVector(_jOrthoB, Math.sin(ang) * 0.006);
      d.vel
        .set(0, 0.14 + Math.random() * 0.16, 0)
        .addScaledVector(_jOrthoA, Math.cos(ang) * radialSpeed)
        .addScaledVector(_jOrthoB, Math.sin(ang) * radialSpeed)
        .addScaledVector(_jDir, axialSpread);
    }
  }

  /** Static support boxes (ground / raised beds, role 'ground') juice drops land on */
  private supports: readonly SolidCollisionPrimitive[] = [];

  public setSupports(prims: readonly SolidCollisionPrimitive[]): void {
    this.supports = prims;
  }

  /** Highest axis-aligned support top under (x, z) (0 = ground plane) */
  private supportTopY(x: number, z: number): number {
    let top = 0;
    for (let i = 0; i < this.supports.length; i++) {
      const p = this.supports[i];
      if (!p.center || !p.halfExtents) continue;
      if (Math.abs(x - p.center[0]) <= p.halfExtents[0] && Math.abs(z - p.center[2]) <= p.halfExtents[2]) {
        const t = p.center[1] + p.halfExtents[1];
        if (t > top) top = t;
      }
    }
    return top;
  }

  public clear(): void {
    const zeroM = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < this.maxDroplets; i++) {
      this.droplets[i].active = false;
      this.mesh.setMatrixAt(i, zeroM);
    }
    this.mesh.instanceMatrix.needsUpdate = true;
  }

  public update(dt: number): void {
    let anyDirty = false;
    for (let i = 0; i < this.maxDroplets; i++) {
      const d = this.droplets[i];
      if (!d.active) continue;
      anyDirty = true;

      d.age += dt;
      if (d.age >= d.maxAge) {
        d.active = false;
        _jM4.makeScale(0, 0, 0);
        this.mesh.setMatrixAt(i, _jM4);
        continue;
      }

      const floorY = this.supportTopY(d.pos.x, d.pos.z) + 0.004;
      if (d.vel.lengthSq() > 0 || d.pos.y > floorY) {
        d.vel.y -= 9.81 * dt;
        d.vel.multiplyScalar(Math.exp(-1.8 * dt));
        d.pos.addScaledVector(d.vel, dt);
        // Lands on the ground or the raised-bed top it falls onto (it used to sink through the beds to y = 0)
        const landY = this.supportTopY(d.pos.x, d.pos.z) + 0.004;
        if (d.pos.y <= landY) {
          d.pos.y = landY;
          d.vel.set(0, 0, 0);
        }
      }

      const fade = d.age > d.maxAge * 0.72 ? 1 - (d.age - d.maxAge * 0.72) / (d.maxAge * 0.28) : 1;
      const sc = d.scale * Math.max(0.05, fade);

      _jQ.identity();
      if (d.vel.lengthSq() > 0) {
        // In flight: a ~2-4 mm juice drop is held round by surface tension (no velocity-stretched pills, V8)
        _jS.set(sc, sc, sc);
      } else {
        // Flattened tiny crimson splatter drop on ground/surface
        _jS.set(sc * 1.4, sc * 0.3, sc * 1.4);
      }

      _jM4.compose(d.pos, _jQ, _jS);
      this.mesh.setMatrixAt(i, _jM4);
    }

    if (anyDirty) {
      this.mesh.instanceMatrix.needsUpdate = true;
    }
  }

  public dispose(): void {
    this.mesh.removeFromParent();
    this.mesh.dispose();
    this.geo.dispose();
    this.mat.dispose();
  }
}

// ============================================================================
// Lush Sunlit Wind-Swaying Background Bushes Continuing Down the Hero Row
// ============================================================================

interface BackgroundBushCluster {
  rootPos: THREE.Vector3;
  phase: number;
  baseMatricesLeaf: THREE.Matrix4[];
  baseMatricesCane: THREE.Matrix4[];
  baseMatricesBerry: THREE.Matrix4[];
  baseMatricesBlossom: THREE.Matrix4[];
}

interface BackgroundRowOptions {
  seed: number;
  heroMinZ: number;
  heroMaxZ: number;
  plantationDensity: number;
  foliageDensity: number;
  clusterAbundance: number;
  clusterTightness: number;
  ripeRatio: number;
  legacyMode: boolean;
}

const _bgM4 = new THREE.Matrix4();
const _bgPivot = new THREE.Matrix4();
const _bgPivotInv = new THREE.Matrix4();
const _bgSway = new THREE.Matrix4();
const _bgWind = new THREE.Vector3();
const _bgEuler = new THREE.Euler();

class BackgroundRowFoliage {
  public readonly group: THREE.Group;
  private readonly caneMesh: THREE.InstancedMesh;
  private readonly leafMesh: THREE.InstancedMesh;
  private readonly berryMesh: THREE.InstancedMesh;
  private readonly blossomMesh: THREE.InstancedMesh;
  private readonly caneGeo: THREE.BufferGeometry;
  private readonly berryGeo: THREE.BufferGeometry;
  private readonly berryMat: THREE.MeshStandardMaterial;
  private readonly clusters: BackgroundBushCluster[] = [];

  constructor(opts: BackgroundRowOptions) {
    this.group = new THREE.Group();
    this.group.name = 'hero_row_background_bushes';

    const rng = createRng(opts.seed + 4049);
    const assets = getSharedPlantAssets();

    let bgZPositions: number[];
    if (opts.legacyMode) {
      bgZPositions = [-8.1, -6.9, -5.7, -4.5, -3.4, -2.25, 2.0, 3.15, 4.3, 5.5, 6.7, 7.9];
    } else {
      bgZPositions = [];
      const bgStep = THREE.MathUtils.clamp(1.12 / opts.plantationDensity, 0.50, 1.48);
      for (let z = opts.heroMinZ - bgStep * 0.92; z >= -8.4; z -= bgStep) {
        bgZPositions.push(z);
      }
      for (let z = opts.heroMaxZ + bgStep * 0.92; z <= 8.4; z += bgStep) {
        bgZPositions.push(z);
      }
      bgZPositions.sort((a, b) => a - b);
    }

    this.caneGeo = new THREE.CylinderGeometry(0.0022, 0.0058, 1.24, 5, 6);
    this.caneGeo.translate(0, 0.62, 0);
    const posAttr = this.caneGeo.getAttribute('position') as THREE.BufferAttribute;
    for (let i = 0; i < posAttr.count; i++) {
      const y = posAttr.getY(i);
      const frac = THREE.MathUtils.clamp(y / 1.24, 0, 1);
      const arch = -Math.pow(frac, 1.55) * 0.24 + Math.sin(frac * Math.PI * 1.8) * 0.04;
      const droop = frac > 0.65 ? Math.pow((frac - 0.65) / 0.35, 2) * 0.14 : 0;
      posAttr.setX(i, posAttr.getX(i) + arch);
      posAttr.setY(i, y - droop);
    }
    this.caneGeo.computeVertexNormals();

    const cCount = posAttr.count;
    const cols = new Float32Array(cCount * 3);
    const cWood = new THREE.Color(0x886c4d);
    const cSage = new THREE.Color(0x6d9944);
    const cLime = new THREE.Color(0x8cbe54);
    const cTmp = new THREE.Color();
    for (let i = 0; i < cCount; i++) {
      const frac = THREE.MathUtils.clamp(posAttr.getY(i) / 1.15, 0, 1);
      if (frac < 0.28) {
        cTmp.copy(cWood).lerp(cSage, frac / 0.28);
      } else {
        cTmp.copy(cSage).lerp(cLime, (frac - 0.28) / 0.72);
      }
      cols[i * 3] = cTmp.r;
      cols[i * 3 + 1] = cTmp.g;
      cols[i * 3 + 2] = cTmp.b;
    }
    this.caneGeo.setAttribute('color', new THREE.BufferAttribute(cols, 3));

    this.berryGeo = new THREE.DodecahedronGeometry(0.0112, 0);
    this.berryGeo.scale(0.96, 1.06, 0.96);
    this.berryMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      roughness: 0.64,
      envMapIntensity: 0.04,
      metalness: 0.0,
    });

    const totalBushes = Math.max(1, bgZPositions.length);
    const canesPerBush = opts.legacyMode
      ? 7
      : Math.round(THREE.MathUtils.clamp(4 + opts.plantationDensity * 3.0, 5, 11));
    const rawLeavesPerBush = opts.legacyMode
      ? 110
      : Math.round(THREE.MathUtils.clamp(82 * opts.foliageDensity, 44, 150));
    const leavesPerBush = Math.min(rawLeavesPerBush, Math.max(40, Math.floor(2400 / totalBushes)));

    const bunchesPerBush = opts.legacyMode
      ? 12
      : Math.round(THREE.MathUtils.clamp(2 + opts.clusterAbundance * 2.4, 2, 7));
    const berriesPerBunch = opts.legacyMode
      ? 1
      : Math.round(THREE.MathUtils.clamp(2 + opts.clusterAbundance * 2.0, 2, 6));
    const berriesPerBush = bunchesPerBush * berriesPerBunch;
    const blossomsPerBush = opts.legacyMode
      ? 5
      : Math.round(THREE.MathUtils.clamp(3 + opts.clusterAbundance * 2, 3, 7));

    this.caneMesh = new THREE.InstancedMesh(this.caneGeo, assets.caneBarkMat, totalBushes * canesPerBush);
    this.caneMesh.castShadow = false;
    this.caneMesh.receiveShadow = true;

    this.leafMesh = new THREE.InstancedMesh(assets.leafletGeo, assets.leafMat, totalBushes * leavesPerBush);
    this.leafMesh.castShadow = false;
    this.leafMesh.receiveShadow = true;

    this.berryMesh = new THREE.InstancedMesh(this.berryGeo, this.berryMat, totalBushes * berriesPerBush);
    this.berryMesh.castShadow = false;
    this.berryMesh.receiveShadow = true;

    this.blossomMesh = new THREE.InstancedMesh(
      assets.blossomGeo,
      assets.blossomMat,
      totalBushes * blossomsPerBush,
    );
    this.blossomMesh.castShadow = false;
    this.blossomMesh.receiveShadow = true;

    let caneIdx = 0;
    let leafIdx = 0;
    let berryIdx = 0;
    let blossomIdx = 0;

    const p = new THREE.Vector3();
    const q = new THREE.Quaternion();
    const s = new THREE.Vector3();
    const color = new THREE.Color();
    const cEmerald = new THREE.Color(0x3a7042);
    const cMidLeaf = new THREE.Color(0x88ba6c);
    const cLimeTop = new THREE.Color(0xd2ee58);
    const leafScaleMult = opts.legacyMode
      ? 1.0
      : THREE.MathUtils.lerp(0.88, 1.15, THREE.MathUtils.clamp((opts.foliageDensity - 0.5) / 1.7, 0, 1));
    const tightSpread = THREE.MathUtils.lerp(0.055, 0.017, opts.clusterTightness);
    const ripeRatio = opts.ripeRatio;

    for (const zCenter of bgZPositions) {
      const rootPos = new THREE.Vector3(SCENE_LAYOUT.heroRowX, SCENE_LAYOUT.heroBedHeight, zCenter);
      const cluster: BackgroundBushCluster = {
        rootPos,
        phase: rng() * Math.PI * 2,
        baseMatricesCane: [],
        baseMatricesLeaf: [],
        baseMatricesBerry: [],
        baseMatricesBlossom: [],
      };

      for (let c = 0; c < canesPerBush; c++) {
        p.set(
          rootPos.x + (rng() - 0.5) * 0.24,
          rootPos.y,
          rootPos.z + (rng() - 0.5) * 0.58,
        );
        q.setFromEuler(
          new THREE.Euler((rng() - 0.5) * 0.42, rng() * Math.PI * 2, (rng() - 0.5) * 0.36),
        );
        s.set(1, 0.82 + rng() * 0.36, 1);
        const m = new THREE.Matrix4().compose(p, q, s);
        cluster.baseMatricesCane.push(m);
        this.caneMesh.setMatrixAt(caneIdx++, m);
      }

      for (let l = 0; l < leavesPerBush; l++) {
        const hFrac = rng();
        const h = 0.14 + hFrac * 1.12;
        p.set(
          rootPos.x + (rng() - 0.5) * 0.58,
          rootPos.y + h,
          rootPos.z + (rng() - 0.5) * 1.10,
        );
        q.setFromEuler(
          new THREE.Euler(
            0.18 + (rng() - 0.5) * 0.95,
            rng() * Math.PI * 2,
            (rng() - 0.5) * 0.72,
          ),
        );
        const sc = (0.095 + rng() * 0.048) * leafScaleMult;
        s.set(sc, sc, sc * 1.12);
        const m = new THREE.Matrix4().compose(p, q, s);
        cluster.baseMatricesLeaf.push(m);
        this.leafMesh.setMatrixAt(leafIdx, m);

        if (hFrac < 0.55) {
          color.copy(cEmerald).lerp(cMidLeaf, hFrac / 0.55);
        } else {
          color.copy(cMidLeaf).lerp(cLimeTop, (hFrac - 0.55) / 0.45);
        }
        color.multiplyScalar(0.86 + rng() * 0.24);
        this.leafMesh.setColorAt(leafIdx, color);
        leafIdx++;
      }

      for (let bn = 0; bn < bunchesPerBush; bn++) {
        const bx = rootPos.x - 0.10 - rng() * 0.20;
        const by = rootPos.y + 0.36 + rng() * 0.58;
        const bz = rootPos.z + (rng() - 0.5) * 0.86;

        for (let bi = 0; bi < berriesPerBunch; bi++) {
          const ang = bi * 2.39996 + bn;
          const r = bi === 0 ? 0 : tightSpread * (0.65 + rng() * 0.5);
          const dy = -bi * THREE.MathUtils.lerp(0.018, 0.011, opts.clusterTightness);
          p.set(bx + Math.cos(ang) * r * 0.7, by + dy, bz + Math.sin(ang) * r);
          q.setFromEuler(new THREE.Euler((rng() - 0.5) * 0.4, rng() * Math.PI * 2, 0));
          const sc = 0.86 + rng() * 0.34;
          s.set(sc, sc, sc);
          const m = new THREE.Matrix4().compose(p, q, s);
          cluster.baseMatricesBerry.push(m);
          this.berryMesh.setMatrixAt(berryIdx, m);
          const roll = rng();
          if (roll < ripeRatio) {
            color.setHex(rng() < 0.82 ? 0xd40634 : 0x860424);
          } else if (roll < ripeRatio + (1 - ripeRatio) * 0.55) {
            color.setHex(0xe49474);
          } else {
            color.setHex(0x769258);
          }
          this.berryMesh.setColorAt(berryIdx, color);
          berryIdx++;
        }
      }

      for (let fl = 0; fl < blossomsPerBush; fl++) {
        p.set(
          rootPos.x - 0.06 - rng() * 0.20,
          rootPos.y + 0.55 + rng() * 0.55,
          rootPos.z + (rng() - 0.5) * 0.88,
        );
        q.setFromEuler(new THREE.Euler(0.3 + rng() * 0.5, rng() * Math.PI * 2, 0));
        const sc = 0.95 + rng() * 0.4;
        s.set(sc, sc, sc);
        const m = new THREE.Matrix4().compose(p, q, s);
        cluster.baseMatricesBlossom.push(m);
        this.blossomMesh.setMatrixAt(blossomIdx++, m);
      }

      this.clusters.push(cluster);
    }

    if (this.leafMesh.instanceColor) this.leafMesh.instanceColor.needsUpdate = true;
    if (this.berryMesh.instanceColor) this.berryMesh.instanceColor.needsUpdate = true;

    this.group.add(this.caneMesh, this.leafMesh, this.berryMesh, this.blossomMesh);
  }

  public updateWind(elapsedSec: number, windField?: IWindField): void {
    let caneIdx = 0;
    let leafIdx = 0;
    let berryIdx = 0;
    let blossomIdx = 0;

    for (let c = 0; c < this.clusters.length; c++) {
      const cl = this.clusters[c];
      if (windField) {
        windField.sampleWind(cl.rootPos.x, cl.rootPos.y + 0.8, cl.rootPos.z, elapsedSec, _bgWind);
      } else {
        _bgWind.set(0, 0, 0);
      }

      // Calm wind scaling matching hero canes (strictly 0 tilt when windSpeed === 0!)
      const tiltZ = THREE.MathUtils.clamp(-_bgWind.x * 0.014, -0.14, 0.14);
      const tiltX = THREE.MathUtils.clamp(_bgWind.z * 0.014, -0.14, 0.14);
      _bgEuler.set(tiltX, 0, tiltZ);
      _bgSway.makeRotationFromEuler(_bgEuler);
      _bgPivot.makeTranslation(cl.rootPos.x, cl.rootPos.y, cl.rootPos.z);
      _bgPivotInv.makeTranslation(-cl.rootPos.x, -cl.rootPos.y, -cl.rootPos.z);
      _bgSway.premultiply(_bgPivot).multiply(_bgPivotInv);

      for (let i = 0; i < cl.baseMatricesCane.length; i++) {
        _bgM4.multiplyMatrices(_bgSway, cl.baseMatricesCane[i]);
        this.caneMesh.setMatrixAt(caneIdx++, _bgM4);
      }
      for (let i = 0; i < cl.baseMatricesLeaf.length; i++) {
        _bgM4.multiplyMatrices(_bgSway, cl.baseMatricesLeaf[i]);
        this.leafMesh.setMatrixAt(leafIdx++, _bgM4);
      }
      for (let i = 0; i < cl.baseMatricesBerry.length; i++) {
        _bgM4.multiplyMatrices(_bgSway, cl.baseMatricesBerry[i]);
        this.berryMesh.setMatrixAt(berryIdx++, _bgM4);
      }
      for (let i = 0; i < cl.baseMatricesBlossom.length; i++) {
        _bgM4.multiplyMatrices(_bgSway, cl.baseMatricesBlossom[i]);
        this.blossomMesh.setMatrixAt(blossomIdx++, _bgM4);
      }
    }

    this.caneMesh.instanceMatrix.needsUpdate = true;
    this.leafMesh.instanceMatrix.needsUpdate = true;
    this.berryMesh.instanceMatrix.needsUpdate = true;
    this.blossomMesh.instanceMatrix.needsUpdate = true;
  }

  public dispose(): void {
    this.caneMesh.removeFromParent();
    this.leafMesh.removeFromParent();
    this.berryMesh.removeFromParent();
    this.blossomMesh.removeFromParent();
    this.caneMesh.dispose();
    this.leafMesh.dispose();
    this.berryMesh.dispose();
    this.blossomMesh.dispose();
    this.caneGeo.dispose();
    this.berryGeo.dispose();
    this.berryMat.dispose();
    this.group.removeFromParent();
  }
}

// ============================================================================
// BerryRowBuilder: Master Soft-Body Plant System Implementing IPlantSystemModule
// ============================================================================

const _vBerryPos = new THREE.Vector3();
const _qPrevInv = new THREE.Quaternion();
const _qCarrierDelta = new THREE.Quaternion();
const _vCarrierDelta = new THREE.Vector3();
const _vPadMid = new THREE.Vector3();

function normalizePlantConfig(
  base: PlantPhysicsConfig,
  patch?: Partial<PlantPhysicsConfig>,
): PlantPhysicsConfig {
  const merged: PlantPhysicsConfig = { ...base };

  if (patch) {
    if (patch.plantationPreset && PLANTATION_PRESETS[patch.plantationPreset]) {
      const spec = PLANTATION_PRESETS[patch.plantationPreset];
      merged.plantationPreset = spec.id;
      merged.plantationDensity = spec.plantationDensity;
      merged.foliageDensity = spec.foliageDensity;
      merged.leafDensity = spec.foliageDensity;
      merged.clusterAbundance = spec.clusterAbundance;
      merged.clusterTightness = spec.clusterTightness;
      merged.ripeRatio = spec.ripeRatio;
    }

    if (typeof patch.seed === 'number') merged.seed = patch.seed;
    if (typeof patch.caneStiffness === 'number') merged.caneStiffness = patch.caneStiffness;
    if (typeof patch.caneDamping === 'number') merged.caneDamping = patch.caneDamping;
    if (typeof patch.plantationDensity === 'number') merged.plantationDensity = patch.plantationDensity;
    if (typeof patch.foliageDensity === 'number') {
      merged.foliageDensity = patch.foliageDensity;
      merged.leafDensity = patch.foliageDensity;
    } else if (typeof patch.leafDensity === 'number') {
      merged.leafDensity = patch.leafDensity;
      merged.foliageDensity = patch.leafDensity;
    }
    if (typeof patch.clusterAbundance === 'number') merged.clusterAbundance = patch.clusterAbundance;
    if (typeof patch.clusterTightness === 'number') merged.clusterTightness = patch.clusterTightness;
    if (typeof patch.ripeRatio === 'number') merged.ripeRatio = patch.ripeRatio;
    if (typeof patch.focusMode === 'boolean') merged.focusMode = patch.focusMode;
    if (
      patch.plantationPreset === undefined &&
      (patch.plantationDensity !== undefined ||
        patch.foliageDensity !== undefined ||
        patch.clusterAbundance !== undefined ||
        patch.clusterTightness !== undefined ||
        patch.ripeRatio !== undefined)
    ) {
      const matched = Object.values(PLANTATION_PRESETS).find(
        (p) =>
          Math.abs(p.plantationDensity - merged.plantationDensity) < 0.02 &&
          Math.abs(p.foliageDensity - merged.foliageDensity) < 0.02 &&
          Math.abs(p.clusterAbundance - merged.clusterAbundance) < 0.02 &&
          Math.abs(p.clusterTightness - merged.clusterTightness) < 0.02 &&
          Math.abs(p.ripeRatio - merged.ripeRatio) < 0.02,
      );
      merged.plantationPreset = matched?.id;
    }
  }

  merged.caneStiffness = THREE.MathUtils.clamp(merged.caneStiffness, 0.2, 2.5);
  merged.caneDamping = THREE.MathUtils.clamp(merged.caneDamping, 0.2, 2.5);
  merged.plantationDensity = THREE.MathUtils.clamp(merged.plantationDensity, 0.5, 2.5);
  merged.foliageDensity = THREE.MathUtils.clamp(merged.foliageDensity, 0.5, 2.2);
  merged.leafDensity = merged.foliageDensity;
  merged.clusterAbundance = THREE.MathUtils.clamp(merged.clusterAbundance, 0.5, 2.5);
  merged.clusterTightness = THREE.MathUtils.clamp(merged.clusterTightness, 0.15, 1.0);
  merged.ripeRatio = THREE.MathUtils.clamp(merged.ripeRatio, 0.2, 0.9);
  return merged;
}

/**
 * Sway allowance (m) when picking the rigid trellis prims a hanging berry must be kept out of: wind / cane motion
 * moves a hanging berry a few cm, so prims farther than this from its rest pose can never reach it.
 */
const BERRY_KEEP_OUT_REACH_M = 0.1;

export class BerryRowBuilder implements IPlantSystemModule {
  public readonly group: THREE.Group;

  private readonly physicsWorld: IPhysicsWorld;
  private readonly detachedBerriesGroup: THREE.Group;
  private readonly juiceSystem: JuiceDropletBurstSystem;

  private config: PlantPhysicsConfig;
  private wetness = 0;
  private heroPlants: RaspberryPlant[] = [];
  private backgroundRow: BackgroundRowFoliage | null = null;
  private allBerries: RaspberryFruit[] = [];
  private berryMap = new Map<string, RaspberryFruit>();

  private activeHeldBerry: RaspberryFruit | null = null;
  private latestObstacles: ObstacleSphere[] = [];
  private solidObstacles: SolidCollisionPrimitive[] = [];
  /** Source array + staleness of the per-berry static keep-out candidates (`setStaticBerryKeepOut`) */
  private keepOutSource: readonly SolidCollisionPrimitive[] | null = null;
  private keepOutDirty = true;
  private maxCaneDeflectionM = 0;

  // Per-pad previous midpoints for exact pad velocities & static friction carry deltas
  private readonly prevPadCenters = new Map<string, THREE.Vector3>();
  private readonly padDeltas = new Map<string, THREE.Vector3>();
  private readonly padVelocities = new Map<string, THREE.Vector3>();

  // Live viscoelastic reaction forces, surface contact depths, rupture stains & debug contact vectors routed back to AmazingHand & PhysicsDebugOverlay!
  private fingerFeedbackForcesN: [number, number, number, number] = [0, 0, 0, 0];
  private fingerFeedbackDepthM: [number, number, number, number] = [0, 0, 0, 0];
  private fingerFeedbackAnyRuptured = false;
  private fingerFeedbackStains: [boolean, boolean, boolean, boolean] = [false, false, false, false];
  private fingerFeedbackDebugContacts: DebugContactPoint[] = [];

  constructor(physicsWorld: IPhysicsWorld, initialConfig?: Partial<PlantPhysicsConfig>) {
    this.physicsWorld = physicsWorld;
    this.config = normalizePlantConfig(DEFAULT_PLANT_PHYSICS_CONFIG, initialConfig);
    this.group = new THREE.Group();
    this.group.name = 'raspberry_plant_system';

    this.detachedBerriesGroup = new THREE.Group();
    this.detachedBerriesGroup.name = 'detached_raspberries';
    this.group.add(this.detachedBerriesGroup);

    this.juiceSystem = new JuiceDropletBurstSystem();
    this.group.add(this.juiceSystem.mesh);

    this.buildRow();
  }

  private clearRow(): void {
    this.activeHeldBerry = null;
    this.latestObstacles = [];
    this.prevPadCenters.clear();
    this.padDeltas.clear();
    this.padVelocities.clear();
    this.fingerFeedbackForcesN = [0, 0, 0, 0];
    this.fingerFeedbackDepthM = [0, 0, 0, 0];
    this.fingerFeedbackAnyRuptured = false;
    this.fingerFeedbackStains = [false, false, false, false];
    this.fingerFeedbackDebugContacts = [];
    this.juiceSystem.clear();

    for (const plant of this.heroPlants) {
      plant.dispose();
    }
    this.heroPlants = [];
    this.allBerries = [];
    this.berryMap.clear();

    if (this.backgroundRow) {
      this.backgroundRow.dispose();
      this.backgroundRow = null;
    }
  }

  private buildRow(): void {
    this.clearRow();
    this.keepOutDirty = true;

    if (this.config.focusMode === true) {
      // Single-Plant Physics Focus Lab Mode: 1 clean hero plant in a lab pot at [0.38, 0.0, -0.04],
      // 2 canes, 3 tight 100%-interactive clusters (15 berries, 0 ghost companion berries), NO background row!
      const plant = new RaspberryPlant({
        bushId: 'bush_0',
        bushIndex: 0,
        basePosition: new THREE.Vector3(0.38, 0.0, -0.04),
        seed: this.config.seed,
        leafDensity: 1.0,
        plantationDensity: 1.0,
        foliageDensity: 1.0,
        clusterAbundance: 1.0,
        clusterTightness: 0.9,
        ripeRatio: 0.65,
        legacyMode: false,
        focusMode: true,
        onBerryRuptured: (_berry, worldPos, pinchAxis) => {
          this.juiceSystem.emitBurst(worldPos, pinchAxis);
        },
        physicsWorld: this.physicsWorld,
        detachedBerriesGroup: this.detachedBerriesGroup,
        isPrimaryHero: true,
      });

      this.heroPlants.push(plant);
      this.group.add(plant.group);
      for (const fruit of plant.getBerries()) {
        this.allBerries.push(fruit);
        this.berryMap.set(fruit.id, fruit);
      }
      this.setWetness(this.wetness);
      return;
    }

    const legacyMode = isLegacyTracePlantConfig(this.config);

    const heroSpacing = legacyMode
      ? 1.0
      : THREE.MathUtils.clamp(1.0 / Math.pow(this.config.plantationDensity, 0.52), 0.62, 1.32);

    const heroPositions: THREE.Vector3[] = legacyMode
      ? SCENE_LAYOUT.heroBushPositions.map((t) => new THREE.Vector3(t[0], t[1], t[2]))
      : [
          new THREE.Vector3(SCENE_LAYOUT.heroRowX, SCENE_LAYOUT.heroBedHeight, -0.12),
          new THREE.Vector3(SCENE_LAYOUT.heroRowX, SCENE_LAYOUT.heroBedHeight, -0.12 - heroSpacing),
          new THREE.Vector3(SCENE_LAYOUT.heroRowX, SCENE_LAYOUT.heroBedHeight, -0.12 + heroSpacing),
        ];

    let heroMinZ = Infinity;
    let heroMaxZ = -Infinity;

    heroPositions.forEach((basePos, idx) => {
      if (basePos.z < heroMinZ) heroMinZ = basePos.z;
      if (basePos.z > heroMaxZ) heroMaxZ = basePos.z;

      const bushId = `bush_${idx}`;
      const plant = new RaspberryPlant({
        bushId,
        bushIndex: idx,
        basePosition: basePos,
        seed: this.config.seed + idx * 1307,
        leafDensity: this.config.foliageDensity,
        plantationDensity: this.config.plantationDensity,
        foliageDensity: this.config.foliageDensity,
        clusterAbundance: this.config.clusterAbundance,
        clusterTightness: this.config.clusterTightness,
        ripeRatio: this.config.ripeRatio,
        legacyMode,
        focusMode: false,
        onBerryRuptured: (_berry, worldPos, pinchAxis) => {
          this.juiceSystem.emitBurst(worldPos, pinchAxis);
        },
        physicsWorld: this.physicsWorld,
        detachedBerriesGroup: this.detachedBerriesGroup,
        isPrimaryHero: idx === 0,
      });

      this.heroPlants.push(plant);
      this.group.add(plant.group);

      for (const fruit of plant.getBerries()) {
        this.allBerries.push(fruit);
        this.berryMap.set(fruit.id, fruit);
      }
    });

    this.backgroundRow = new BackgroundRowFoliage({
      seed: this.config.seed,
      heroMinZ,
      heroMaxZ,
      plantationDensity: this.config.plantationDensity,
      foliageDensity: this.config.foliageDensity,
      clusterAbundance: this.config.clusterAbundance,
      clusterTightness: this.config.clusterTightness,
      ripeRatio: this.config.ripeRatio,
      legacyMode,
    });
    this.group.add(this.backgroundRow.group);

    this.setWetness(this.wetness);
  }

  public setFocusMode(enabled: boolean): void {
    const next = Boolean(enabled);
    if (Boolean(this.config.focusMode) === next) return;
    this.config = { ...this.config, focusMode: next };
    this.buildRow();
  }

  public regenerate(config?: Partial<PlantPhysicsConfig>): void {
    if (config) {
      this.config = normalizePlantConfig(this.config, config);
    }
    this.buildRow();
  }

  public setConfig(config: Partial<PlantPhysicsConfig>): void {
    const prev = this.config;
    const next = normalizePlantConfig(prev, config);
    this.config = next;

    const structuralChange =
      next.seed !== prev.seed ||
      Boolean(next.focusMode) !== Boolean(prev.focusMode) ||
      Math.abs(next.plantationDensity - prev.plantationDensity) > 0.005 ||
      Math.abs(next.foliageDensity - prev.foliageDensity) > 0.005 ||
      Math.abs(next.clusterAbundance - prev.clusterAbundance) > 0.005 ||
      Math.abs(next.clusterTightness - prev.clusterTightness) > 0.005 ||
      Math.abs(next.ripeRatio - prev.ripeRatio) > 0.005;

    if (structuralChange) {
      this.buildRow();
    }
  }

  public getConfig(): PlantPhysicsConfig {
    return { ...this.config };
  }

  public getPlantStats(): {
    caneCount: number;
    interactiveBerryCount: number;
    visualBerryCount: number;
  } {
    let caneCount = 0;
    let interactiveBerryCount = 0;
    let visualBerryCount = 0;
    for (let i = 0; i < this.heroPlants.length; i++) {
      const c = this.heroPlants[i].getVisualCounts();
      caneCount += c.canes;
      interactiveBerryCount += c.interactiveBerries;
      visualBerryCount += c.totalVisualBerries;
    }
    return { caneCount, interactiveBerryCount, visualBerryCount };
  }

  /**
   * Receives live world-space SolidCollisionPrimitive[] from robot, HarvestBin, platform, and trellis wires!
   */
  public setSolidObstacles(obs: SolidCollisionPrimitive[]): void {
    this.solidObstacles = obs;
  }

  /**
   * Static rigid environment prims hanging berries must stay out of (steel guide wires, posts, crossbars, staples).
   * Cheap to call every step: per-berry candidate lists are rebuilt only for a new prim array or a rebuilt row,
   * and a berry generated through a wire is moved out of it at once (before it is ever shown or detached).
   */
  public setStaticBerryKeepOut(prims: readonly SolidCollisionPrimitive[]): void {
    if (prims === this.keepOutSource && !this.keepOutDirty) return;
    this.keepOutSource = prims;
    this.keepOutDirty = false;
    const rigid: SolidCollisionPrimitive[] = [];
    const supports: SolidCollisionPrimitive[] = [];
    for (let i = 0; i < prims.length; i++) {
      const p = prims[i];
      if (p.rigid === true && (p.role === 'wire' || p.role === 'post')) rigid.push(p);
      // Axis-aligned ground / raised-bed boxes: juice drops land on their tops
      if (p.role === 'ground' && p.kind === 'box' && p.center && p.halfExtents && (!p.quat || Math.abs(p.quat[3]) > 0.9999)) {
        supports.push(p);
      }
    }
    this.juiceSystem.setSupports(supports);
    for (let b = 0; b < this.allBerries.length; b++) {
      this.allBerries[b].setStaticKeepOut(rigid, BERRY_KEEP_OUT_REACH_M);
    }
  }

  /**
   * Returns real per-finger viscoelastic berry reaction forces [index, middle, ring, thumb],
   * per-finger surface contact penetration depths (m), rupture stains, and live debug contact vectors.
   */
  public getFingerContactFeedback(): FingerContactFeedback {
    return {
      forcesN: [...this.fingerFeedbackForcesN] as [number, number, number, number],
      contactDepthM: [...this.fingerFeedbackDepthM] as [number, number, number, number],
      anyRuptured: this.fingerFeedbackAnyRuptured,
      fingerStains: [...this.fingerFeedbackStains] as [boolean, boolean, boolean, boolean],
      debugContacts: this.fingerFeedbackDebugContacts.map((c) => ({
        pos: [...c.pos] as [number, number, number],
        normal: [...c.normal] as [number, number, number],
        forceN: c.forceN,
        fingerIndex: c.fingerIndex,
        berryId: c.berryId,
      })),
    };
  }

  /**
   * Diagnostic check measuring rendered hero leaflet blade penetration against HarvestBin & Amazing Hand solids.
   */
  public getLeafPenetrationStats(): {
    checkedLeaves: number;
    penetratingBin: number;
    penetratingHand: number;
    maxPenetrationM: number;
  } {
    let checkedLeaves = 0;
    let penetratingBin = 0;
    let penetratingHand = 0;
    let maxPenetrationM = 0;
    for (let i = 0; i < this.heroPlants.length; i++) {
      const st = this.heroPlants[i].measureLeafPenetration(this.solidObstacles);
      checkedLeaves += st.checkedLeaves;
      penetratingBin += st.penetratingBin;
      penetratingHand += st.penetratingHand;
      if (st.maxPenetrationM > maxPenetrationM) maxPenetrationM = st.maxPenetrationM;
    }
    return {
      checkedLeaves,
      penetratingBin,
      penetratingHand,
      maxPenetrationM: Number(maxPenetrationM.toFixed(4)),
    };
  }

  /**
   * Honest plant-wide non-penetration audit covering leaves, canes/spurs, calyxes/pedicels, and non-grasped berries!
   */
  public getPlantPenetrationStats(): PlantPenetrationStats {
    let checkedLeaves = 0;
    let penetratingBin = 0;
    let penetratingHand = 0;
    let maxLeafPenetrationM = 0;
    let maxCanePenetrationM = 0;
    let maxCalyxPenetrationM = 0;
    let maxNonGraspedBerryPenetrationM = 0;
    for (let i = 0; i < this.heroPlants.length; i++) {
      const st = this.heroPlants[i].measurePlantPenetration(this.solidObstacles);
      checkedLeaves += st.checkedLeaves;
      penetratingBin += st.penetratingBin;
      penetratingHand += st.penetratingHand;
      if (st.maxLeafPenetrationM > maxLeafPenetrationM) maxLeafPenetrationM = st.maxLeafPenetrationM;
      if (st.maxCanePenetrationM > maxCanePenetrationM) maxCanePenetrationM = st.maxCanePenetrationM;
      if (st.maxCalyxPenetrationM > maxCalyxPenetrationM) maxCalyxPenetrationM = st.maxCalyxPenetrationM;
      if (st.maxNonGraspedBerryPenetrationM > maxNonGraspedBerryPenetrationM) {
        maxNonGraspedBerryPenetrationM = st.maxNonGraspedBerryPenetrationM;
      }
    }
    return {
      checkedLeaves,
      penetratingBin,
      penetratingHand,
      maxLeafPenetrationM: Number(maxLeafPenetrationM.toFixed(4)),
      maxCanePenetrationM: Number(maxCanePenetrationM.toFixed(4)),
      maxCalyxPenetrationM: Number(maxCalyxPenetrationM.toFixed(4)),
      maxNonGraspedBerryPenetrationM: Number(maxNonGraspedBerryPenetrationM.toFixed(4)),
    };
  }

  public setWetness(wetness: number): void {
    this.wetness = THREE.MathUtils.clamp(wetness, 0, 1);
    setSharedPlantWetness(this.wetness);
    for (let i = 0; i < this.heroPlants.length; i++) {
      this.heroPlants[i].setWetness(this.wetness);
    }
  }

  public setAmbientLightScale(scale: number): void {
    updateSharedFruitAmbientScale(scale);
  }

  public setSunLighting(sunDir: THREE.Vector3, sunIntensity: number, ambientScale: number): void {
    updateSharedFruitSunLighting(sunDir, sunIntensity, ambientScale);
  }

  public applyBinCarrierTransform(prevBinPose: WorldPose, currBinPose: WorldPose, _dt: number): void {
    _vCarrierDelta.copy(currBinPose.position).sub(prevBinPose.position);
    _qPrevInv.copy(prevBinPose.quaternion).invert();
    _qCarrierDelta.copy(currBinPose.quaternion).multiply(_qPrevInv).normalize();

    for (let i = 0; i < this.allBerries.length; i++) {
      const b = this.allBerries[i];
      if (b.getState() === 'binned') {
        b.applyCarrierDelta(_vCarrierDelta, _qCarrierDelta, prevBinPose.position);
      }
    }
  }

  public getBerries(): BerryInfo[] {
    return this.allBerries.map((b) => b.toBerryInfo());
  }

  public getRipeBerries(): BerryInfo[] {
    return this.allBerries.filter((b) => b.isRipe() && b.isAttached()).map((b) => b.toBerryInfo());
  }

  public getBerryById(id: string): BerryInfo | undefined {
    const found = this.berryMap.get(id);
    return found ? found.toBerryInfo() : undefined;
  }

  public getHarvestStats(): HarvestStats {
    let ripeTotal = 0;
    let pickedCount = 0;
    let binnedCount = 0;
    let bruisedCount = 0;
    let squishedCount = 0;
    let droppedCount = 0;
    let qualitySum = 0;
    let qualityCount = 0;

    for (let i = 0; i < this.allBerries.length; i++) {
      const b = this.allBerries[i];
      if (b.isRipe()) ripeTotal++;
      const st = b.getState();
      if (st !== 'attached') {
        pickedCount++;
        qualitySum += b.getQualityScore();
        qualityCount++;
      }
      if (st === 'binned') binnedCount++;
      if (st === 'dropped') droppedCount++;
      if (b.getBruiseLevel() > 0.12) bruisedCount++;
      if (b.isSquished()) squishedCount++;
    }

    return {
      ripeTotal,
      totalBerries: this.allBerries.length,
      pickedCount,
      binnedCount,
      bruisedCount,
      squishedCount,
      droppedCount,
      averageQuality: qualityCount > 0 ? Math.round(qualitySum / qualityCount) : 100,
    };
  }

  public getMaxCaneDeflectionM(): number {
    return this.maxCaneDeflectionM;
  }

  public exportReplaySnapshot(): PlantReplaySnapshot {
    const berries = this.allBerries.map((b) => b.exportReplayState());
    const caneDisplacements: Record<string, [number, number, number][]> = {};
    for (let i = 0; i < this.heroPlants.length; i++) {
      this.heroPlants[i].collectCaneDisplacements(caneDisplacements);
    }
    return {
      berries,
      caneDisplacements: Object.keys(caneDisplacements).length > 0 ? caneDisplacements : undefined,
    };
  }

  public applyReplaySnapshot(snapshot: PlantReplaySnapshot): void {
    this.activeHeldBerry = null;
    this.latestObstacles = [];

    let maxDefl = 0;
    for (let i = 0; i < this.heroPlants.length; i++) {
      this.heroPlants[i].applyReplayCaneDisplacements(
        snapshot.caneDisplacements,
        0,
        this.solidObstacles,
      );
      const d = this.heroPlants[i].getMaxDeflectionM();
      if (d > maxDefl) maxDefl = d;
    }
    this.maxCaneDeflectionM = maxDefl;

    for (let i = 0; i < snapshot.berries.length; i++) {
      const bSnap = snapshot.berries[i];
      const fruit = this.berryMap.get(bSnap.id);
      if (fruit) {
        fruit.applyReplayState(bSnap);
      }
    }
  }

  public applyGripForce(berryId: string, forceVec: THREE.Vector3, squeezeForceN: number): boolean {
    const berry = this.berryMap.get(berryId);
    if (!berry) return false;
    return berry.applyGripForce(forceVec, squeezeForceN, 1 / 60);
  }

  /**
   * TRUE CONTACT-DRIVEN SOFT-BODY BERRY GRASPING (ZERO MAGNETIC SNAPPING!):
   * - Evaluates exact analytic capsule-vs-berry contacts against all `finger_pad` & `palm` SolidCollisionPrimitives.
   * - Berries are held ONLY when physically compressed between opposing pads or a gravity-supporting multi-pad cradle.
   * - Feeds real Kelvin-Voigt viscoelastic reaction forces & rupture stains back via `getFingerContactFeedback()`.
   */
  public updateHandInteraction(
    interaction: {
      graspCenter: THREE.Vector3;
      closure: number;
      squeezeForceN: number;
      compliance: number;
      handVelocity: THREE.Vector3;
      fingertipPositions: Record<FingerName, THREE.Vector3>;
    },
    dt: number,
  ): { heldBerryId: string | null; contactForceN: number } {
    const safeDt = Math.max(1 / 240, Math.min(0.05, dt));

    // Legacy sphere fallback array (used only if solidObstacles is empty)
    this.latestObstacles = [
      {
        center: interaction.graspCenter.clone(),
        radius: 0.036,
        velocity: interaction.handVelocity.clone(),
      },
      { center: interaction.fingertipPositions.index.clone(), radius: 0.015 },
      { center: interaction.fingertipPositions.middle.clone(), radius: 0.015 },
      { center: interaction.fingertipPositions.ring.clone(), radius: 0.015 },
      { center: interaction.fingertipPositions.thumb.clone(), radius: 0.016 },
    ];

    // Extract ALL robot manipulator solids (finger_pad, palm OBBs/capsules, wrist_cam, arm) so fingers,
    // palm shells, and arm links NEVER pass through berries (grasp + side-poke pedicel deflection!).
    const robotSolids: SolidCollisionPrimitive[] = [];
    for (let i = 0; i < this.solidObstacles.length; i++) {
      const sol = this.solidObstacles[i];
      const isRobotSolid =
        sol.role === 'finger_pad' ||
        sol.role === 'palm' ||
        sol.role === 'wrist_cam' ||
        sol.role === 'arm';
      if (!isRobotSolid) continue;

      robotSolids.push(sol);

      if (sol.role === 'finger_pad' || sol.role === 'palm') {
        if (sol.kind === 'capsule' && sol.a && sol.b) {
          _vPadMid.set(
            (sol.a[0] + sol.b[0]) * 0.5,
            (sol.a[1] + sol.b[1]) * 0.5,
            (sol.a[2] + sol.b[2]) * 0.5,
          );
        } else if (sol.kind === 'box' && sol.center) {
          _vPadMid.set(sol.center[0], sol.center[1], sol.center[2]);
        } else {
          continue;
        }
        const prev = this.prevPadCenters.get(sol.id);
        let delta = this.padDeltas.get(sol.id);
        let vel = this.padVelocities.get(sol.id);
        if (!delta) {
          delta = new THREE.Vector3();
          this.padDeltas.set(sol.id, delta);
        }
        if (!vel) {
          vel = new THREE.Vector3();
          this.padVelocities.set(sol.id, vel);
        }

        if (prev) {
          delta.copy(_vPadMid).sub(prev);
          vel.copy(delta).divideScalar(safeDt);
          prev.copy(_vPadMid);
        } else {
          delta.set(0, 0, 0);
          vel.copy(interaction.handVelocity);
          this.prevPadCenters.set(sol.id, _vPadMid.clone());
        }
      }
    }

    // Reset per-frame finger reaction forces, depths & debug contacts (rupture stains persist until reset!)
    this.fingerFeedbackForcesN[0] = 0;
    this.fingerFeedbackForcesN[1] = 0;
    this.fingerFeedbackForcesN[2] = 0;
    this.fingerFeedbackForcesN[3] = 0;
    this.fingerFeedbackDepthM[0] = 0;
    this.fingerFeedbackDepthM[1] = 0;
    this.fingerFeedbackDepthM[2] = 0;
    this.fingerFeedbackDepthM[3] = 0;
    this.fingerFeedbackDebugContacts.length = 0;
    let totalContactForceN = 0;
    let currentHeld: RaspberryFruit | null = null;

    if (robotSolids.length > 0) {
      for (let i = 0; i < this.allBerries.length; i++) {
        const berry = this.allBerries[i];
        berry.getWorldPosition(_vBerryPos);
        const distSq = _vBerryPos.distanceToSquared(interaction.graspCenter);

        // Broadphase filter: test berries within 30 cm of hand (all berries in Focus Lab!), held, or recovering strain
        if (
          !this.config.focusMode &&
          distSq > 0.30 * 0.30 &&
          berry.getState() !== 'held' &&
          berry.getElasticStrain() <= 0.001
        ) {
          continue;
        }

        const res = berry.solveSoftBodyContacts(
          robotSolids,
          this.padVelocities,
          this.padDeltas,
          interaction.compliance,
          interaction.closure,
          safeDt,
          interaction.handVelocity,
        );

        for (let f = 0; f < 4; f++) {
          if (res.perFingerForcesN[f] > this.fingerFeedbackForcesN[f]) {
            this.fingerFeedbackForcesN[f] = res.perFingerForcesN[f];
          }
          if (res.perFingerDepthM[f] > this.fingerFeedbackDepthM[f]) {
            this.fingerFeedbackDepthM[f] = res.perFingerDepthM[f];
          }
          if (res.rupturingFingers[f]) {
            this.fingerFeedbackStains[f] = true;
            this.fingerFeedbackAnyRuptured = true;
          }
        }
        if (res.debugContacts.length > 0) {
          for (let dc = 0; dc < res.debugContacts.length; dc++) {
            this.fingerFeedbackDebugContacts.push(res.debugContacts[dc]);
          }
        }
        if (res.rupturedNow) {
          this.fingerFeedbackAnyRuptured = true;
        }
        totalContactForceN += res.totalNormalForceN;

        if (berry.getState() === 'held') {
          currentHeld = berry;
        }
      }

      // 2-pass berry-to-berry cluster collision repulsion right after finger-poke contact solves!
      for (let p = 0; p < this.heroPlants.length; p++) {
        this.heroPlants[p].solveClusterBerryCollisions(safeDt);
      }
    }

    this.activeHeldBerry = currentHeld;
    return {
      heldBerryId: this.activeHeldBerry ? this.activeHeldBerry.id : null,
      contactForceN: totalContactForceN,
    };
  }

  /** True while any detached berry is still moving freely (falling, or landing in the bin / on the ground) */
  public hasFallingBerry(): boolean {
    for (let i = 0; i < this.allBerries.length; i++) {
      if (this.allBerries[i].isInFlight()) return true;
    }
    return false;
  }

  public syncBinContainment(isInsideBin: (pos: THREE.Vector3) => boolean, dt = 1 / 60): void {
    // Real step time (not a constant 1/60): the bin-settle and at-rest timers must be frame-rate independent
    const stepDt = Number.isFinite(dt) ? Math.min(Math.max(dt, 0), 0.05) : 1 / 60;
    for (let i = 0; i < this.allBerries.length; i++) {
      this.allBerries[i].syncBinStatus(isInsideBin, stepDt);
    }
  }

  public update(dt: number, elapsedSec: number, windField?: IWindField): void {
    const safeDt = Math.min(0.033, Math.max(1 / 240, dt));
    let maxDefl = 0;

    for (let i = 0; i < this.heroPlants.length; i++) {
      const plant = this.heroPlants[i];
      plant.update(
        safeDt,
        elapsedSec,
        this.config.caneStiffness,
        this.config.caneDamping,
        windField,
        this.latestObstacles,
        this.solidObstacles,
      );
      const d = plant.getMaxDeflectionM();
      if (d > maxDefl) maxDefl = d;
    }

    this.maxCaneDeflectionM = maxDefl;
    this.juiceSystem.update(safeDt);

    if (this.backgroundRow) {
      this.backgroundRow.updateWind(elapsedSec, windField);
    }
  }

  public dispose(): void {
    this.clearRow();
    this.juiceSystem.dispose();
    this.detachedBerriesGroup.removeFromParent();
    this.group.removeFromParent();
  }
}
